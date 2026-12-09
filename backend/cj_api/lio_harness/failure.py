"""What happens when a draft does not pass (#2655).

1. Retry: the specific errors go back to the model, at most MAX_RETRIES times; an empty answer goes one thinking level
   down. A `block` problem is never retried.
2. Still failing: a conservative answer, in three tiers, chosen by code (the model is the part that just failed):
   - trimmed: every problem left names a sentence that can go (an unsourced detail, an absolute claim). Those sentences
     are cut, the rest is checked again, and the answer says some details were left out.
   - ask_card: the traveler is somewhere with people to ask (a confirmed city, a question staff or passers-by can
     answer). The answer says it is not sure and adds a card in Chinese the traveler can show (`ShowCard`).
   - official: only an official channel can settle it (entry rules). The answer says it is not sure and names the
     official channels of this turn's fact cards. No phone number or address is written here: official channels come
     from reviewed data only.
   - plain: anything else (no city confirmed, weather, no card to point to): the answer says it is not sure and asks
     the traveler to put the question another way.
The turn is never thrown away and the RUN never fails because of a draft.
"""
from dataclasses import dataclass

from .data import ShowCard

MAX_RETRIES = 1
# One level down from the effort the failed attempt used; 'low' is the floor.
LOWER = {'max': 'high', 'high': 'low', 'low': 'low'}
# Problems whose quoted sentence can simply be left out of the answer.
TRIMMABLE = frozenset({'unsourced_fact', 'absolute_claim'})
# Questions that staff or someone nearby can usually answer, once the traveler is in a confirmed city.
ASK_NEARBY = frozenset({'city_transport', 'payment', 'food', 'general'})
# Questions only an official channel can settle; the channels named are the sources of this turn's fact cards.
ASK_OFFICIAL = frozenset({'entry_policy'})

CONSERVATIVE = {
    'zh': '这个问题我现在给不出可靠的回答。可以换个说法再问一次，或者告诉我你最想先解决哪一步。',
    'en': 'I can’t give you a reliable answer to this right now. Try asking it another way, or tell me which step '
          'you want to sort out first.',
}
TRIMMED_NOTE = {
    'zh': '有些细节我没能核实，先略去了。',
    'en': 'I left out some details I could not confirm.',
}
ASK_LEAD = {
    'zh': '这个问题我现在给不出可靠的回答。下面这张卡可以直接给工作人员或身边的人看，请他们帮你。',
    'en': 'I can’t give you a reliable answer to this right now. You can show the card below to staff or someone '
          'nearby: it asks them in Chinese to help with your question.',
}
OFFICIAL_LEAD = {
    'zh': '这个问题我现在给不出可靠的回答，请以官方渠道为准：',
    'en': 'I can’t give you a reliable answer to this right now. Please check the official channel:',
}
# The card's Chinese, one fixed line per kind of question; the traveler's own message follows it on the card.
CARD_ZH = {
    'city_transport': '您好！我是外国游客，中文不太好。我想问怎么去一个地方、怎么坐车，问题写在下面。能请您帮我看一下吗？谢谢！',
    'payment': '您好！我是外国游客，中文不太好。我想问付款的事，问题写在下面。能请您帮我看一下吗？谢谢！',
    'food': '您好！我是外国游客，中文不太好。我想问吃饭、点菜的事，问题写在下面。能请您帮我看一下吗？谢谢！',
    'general': '您好！我是外国游客，中文不太好。我有一个问题想请教，写在下面。能请您帮我看一下吗？谢谢！',
}
CARD_GLOSS = {
    'zh': '把这张卡给工作人员或身边的人看。',
    'en': 'Show this card to staff or someone nearby. It asks them, in Chinese, to help with your question below.',
}


@dataclass(frozen=True)
class Retry:
    feedback: str
    effort: str | None = None


@dataclass(frozen=True)
class GiveConservative:
    pass


@dataclass(frozen=True)
class Conservative:
    text: str
    tier: str  # 'trimmed' | 'ask_card' | 'official' | 'plain'
    cards: tuple = ()  # ShowCard
    sources: tuple = ()  # Source kept from the trimmed draft


def decide(attempt, problems, *, max_retries=MAX_RETRIES, effort='low'):
    """`effort` is the level the failed attempt ran at. A problem asking for 'down' gets one level lower; one naming
    a level gets that level."""
    if attempt >= max_retries or any(problem.severity == 'block' for problem in problems):
        return GiveConservative()
    wanted = [problem.effort for problem in problems if problem.effort]
    level = (LOWER.get(effort, 'low') if 'down' in wanted else wanted[0]) if wanted else None
    return Retry(' '.join(problem.message for problem in problems), level)


def _language(request):
    return 'zh' if request.locale == 'zh' else 'en'


def conservative_text(request):
    return CONSERVATIVE[_language(request)]


def trim(text, problems):
    """The draft without the quoted sentences, or None when a problem cannot be cut out (not trimmable, no quote, or
    the quote is not in the text)."""
    if not problems or any(p.code not in TRIMMABLE or not p.quote or p.quote not in text for p in problems):
        return None
    for problem in problems:
        text = text.replace(problem.quote, '')
    lines = [' '.join(line.split()) for line in text.splitlines()]
    return '\n'.join(lines).strip()


def ask_card(request, route):
    return ShowCard('ask', CARD_ZH[route.intent.key], CARD_GLOSS[_language(request)], request.text.strip())


def conservative(request, state, route, draft, problems, fact_cards, *, recheck):
    """The conservative answer for a turn whose retries ran out. `recheck(text)` runs the enforced checks on a trimmed
    text and returns its problems."""
    language = _language(request)
    trimmed = trim(draft.text, problems)
    if trimmed and not recheck(trimmed):
        return Conservative(trimmed + '\n\n' + TRIMMED_NOTE[language], 'trimmed', sources=draft.sources)
    if route.intent.key in ASK_NEARBY and state.city is not None:
        from .checks import share_leaks
        card = ask_card(request, route)
        # The card is read by someone else: a card that would carry private details is not offered (#2656 share_safe).
        if not share_leaks(card, request, state):
            return Conservative(ASK_LEAD[language], 'ask_card', cards=(card,))
    seen, channels = set(), []
    for source in (source for card in fact_cards if route.intent.key in ASK_OFFICIAL for source in card.sources):
        if source.url and source.url not in seen:
            seen.add(source.url)
            channels.append(f'{source.title} {source.url}')
    if channels:
        return Conservative(OFFICIAL_LEAD[language] + '\n' + '\n'.join('- ' + line for line in channels), 'official')
    return Conservative(CONSERVATIVE[language], 'plain')
