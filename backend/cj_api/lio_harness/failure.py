"""What happens when a draft does not pass (#2655).

1. Retry: the specific errors go back to the model, at most MAX_RETRIES times; an empty answer goes one thinking level
   down. A `block` problem is never retried.
2. Still failing: a conservative answer chosen by code (the model is the part that just failed). Which tiers are
   tried is the `fallback` of the turn's output contract (`contracts.cell(intent.contract).fallback`, #2837); they are
   tried in that order, which `contracts.validate` keeps equal to the order of `TIERS`, so a contract chooses tiers,
   not their order. The first tier whose own conditions hold answers. Every traveler cell ends with `plain`, so one
   always does (checked at import). The tiers (`TIERS`, defined once in contracts.py):
   - trimmed: every problem left names a sentence that can go (an unsourced detail, an absolute claim). Those sentences
     are cut, the rest is checked again, and the answer says some details were left out.
   - ask_card: the traveler is somewhere with people to ask. Needs a host that shows cards (`Ports.shows_cards`), a
     confirmed city, a kind of question with a fixed card line (`ASK_NEARBY`: weather has none), an answer moderation
     did not stop, and a card that passes `share_leaks`. The answer says it is not sure and adds a card in Chinese the
     traveler can show (`ShowCard`).
   - official: only an official channel can settle it (the `policy` contract: entry rules). Needs a source with a url
     on this turn's fact cards. The answer says it is not sure and names those channels. No phone number or address is
     written here: official channels come from reviewed data only.
   - plain: anything else: the answer says it is not sure and asks the traveler to put the question another way.
The turn is never thrown away and the RUN never fails because of a draft.
"""
from dataclasses import dataclass

from .contracts import CONTRACTS, TIERS, cell
from .data import ShowCard, pick_localized
from ..text_numbers import fold_numbers

MAX_RETRIES = 1
# One level down from the effort the failed attempt used. 'low' is the floor, and every row of intents.0 runs at 'low',
# so today a retry of an empty answer runs at the same level; giving that retry a larger output allowance is for the
# real model port (#2687).
LOWER = {'max': 'high', 'high': 'low', 'low': 'low'}
# Problems that step thinking effort down one level even if a caller omitted `effort='down'`.
DOWNGRADE_CODES = frozenset({'empty_answer', 'truncated'})
EMPTY_REASONS = frozenset({'thinking_exhausted', 'output_limit_empty', 'truncated', 'empty_answer'})
# Problems whose quoted sentence can simply be left out of the answer.
TRIMMABLE = frozenset({'unsourced_fact', 'absolute_claim'})
# Questions that staff or someone nearby can usually answer, once the traveler is in a confirmed city: the intents
# with a card line (`CARD_ZH`). Whether a turn may use the ask_card tier at all is its contract's fallback.
ASK_NEARBY = frozenset({'city_transport', 'payment', 'food', 'general'})
# The tiers this module answers with, in the order of `TIERS`.
HANDLED = ('trimmed', 'ask_card', 'official', 'plain')

CONSERVATIVE = {
    'zh': '这个问题我现在给不出可靠的回答。可以换个说法再问一次，或者说说你最想先解决哪一步。',
    'en': 'I can’t give you a reliable answer to this right now. Try asking it another way, or tell me which step '
          'you want to sort out first.',
}
TRIMMED_NOTE = {
    'zh': '有些细节我没能核实，先略去了。',
    'en': 'I left out some details I could not confirm.',
}
# Reads the same with or without the ask card under it: an older App does not read the card (`rich.show`, only
# LIO-answer-rich.2), and the reply text is written before it is known which App reads it. So it never points at the card;
# it says what the traveler can do themselves, and the card (when shown) only makes that easier.
ASK_LEAD = {
    'zh': '这个问题我现在给不出可靠的回答。建议直接问身边的工作人员或路人：说清楚要去的地方或要找的东西，用简单的词、手势或者指一指都可以。',
    'en': 'I can’t give you a reliable answer to this right now. Your best bet is to ask someone nearby or the staff '
          'there: name the place or the thing you need; a few simple words, gestures or pointing all work.',
}
OFFICIAL_LEAD = {
    'zh': '这个问题我现在给不出可靠的回答，请以官方渠道为准：',
    'en': 'I can’t give you a reliable answer to this right now. Please check the official channel:',
}
# The card's Chinese, one fixed line per kind of question: the only thing the other person sees (#2934). The traveler's
# own message (`original`) is shown to the traveler only (UI-2, 12-09), so the line never points at it ("below", "the
# question on my phone": the other person cannot see or read it) and promises nothing that is not on the card.
CARD_ZH = {
    'city_transport': '您好！我是外国游客，中文不太好。我想问怎么去一个地方、怎么坐车。能请您用简单的中文、手势或者指一指，帮帮我吗？谢谢！',
    'payment': '您好！我是外国游客，中文不太好。我想问付款的事。能请您用简单的中文、手势或者指一指，帮帮我吗？谢谢！',
    'food': '您好！我是外国游客，中文不太好。我想问吃饭、点菜的事。能请您用简单的中文、手势或者指一指，帮帮我吗？谢谢！',
    'general': '您好！我是外国游客，中文不太好，想请您帮个忙。能请您用简单的中文、手势或者指一指，帮帮我吗？谢谢！',
}
CARD_GLOSS = {
    'zh': '把这张卡给工作人员或身边的人看。',
    'en': 'Show this card to staff or someone nearby. It asks them, in Chinese, to help with your question below.',
}
# Per I18N-03, the 5 new-locale fallback templates carry explicit review status 'ai_draft'.
# Keep the base {'zh', 'en'} dicts untouched for existing contract/card assertions and binary off-mode parity.
FALLBACK_REVIEW_STATUS = {
    'zh': 'reviewed',
    'en': 'reviewed',
    'fr': 'ai_draft',
    'ja': 'ai_draft',
    'ru': 'ai_draft',
    'es': 'ai_draft',
    'ko': 'ai_draft',
    'de': 'ai_draft',
}
CONSERVATIVE_I18N = {
    'fr': 'Je ne peux pas vous donner de réponse fiable pour le moment. Essayez de reformuler la question ou '
          'indiquez-moi l’étape que vous souhaitez régler en premier.',
    'ja': '現在、この質問には確実な回答ができません。言い方を変えてもう一度尋ねるか、最初に解決したいことを教えてください。',
    'ru': 'Сейчас я не могу дать надёжный ответ на этот вопрос. Попробуйте переформулировать его или скажите, '
          'какой шаг вы хотите решить сначала.',
    'es': 'No puedo darte una respuesta fiable en este momento. Intenta plantearlo de otra manera o dime qué '
          'paso quieres resolver primero.',
    'ko': '지금은 이 질문에 신뢰할 수 있는 답변을 드릴 수 없습니다. 다른 표현으로 다시 묻거나 먼저 해결하고 싶은 단계를 알려 주세요.',
    'de': 'Dazu kann ich gerade keine verlässliche Antwort geben. Formulieren Sie die Frage anders oder nennen '
          'Sie den Schritt, den Sie zuerst lösen möchten.',
}
TRIMMED_NOTE_I18N = {
    'fr': 'J’ai omis certains détails que je n’ai pas pu vérifier.',
    'ja': '確認できなかった一部の詳細は省きました。',
    'ru': 'Я опустил некоторые детали, которые не удалось подтвердить.',
    'es': 'Omití algunos detalles que no pude confirmar.',
    'ko': '확인할 수 없는 일부 세부 정보는 생략했습니다.',
    'de': 'Einige nicht bestätigte Details habe ich weggelassen.',
}
ASK_LEAD_I18N = {
    'fr': 'Je ne peux pas vous donner de réponse fiable pour le moment. Le plus simple est de demander au personnel '
          'ou à une personne à proximité : nommez le lieu ou ce dont vous avez besoin ; quelques mots simples, '
          'des gestes ou montrer du doigt suffisent.',
    'ja': '現在、この質問には確実な回答ができません。近くのスタッフや周りの人に尋ねるのがいちばんです。行き先や探しているものを伝えれば、簡単な言葉や身振り、指差しでも通じます。',
    'ru': 'Сейчас я не могу дать надёжный ответ на этот вопрос. Лучше спросить у сотрудников или прохожих рядом: '
          'назовите место или то, что вам нужно; подойдут простые слова, жесты или можно просто показать.',
    'es': 'No puedo darte una respuesta fiable en este momento. Lo mejor es preguntar al personal o a alguien cercano: '
          'di el lugar o lo que necesitas; unas palabras sencillas, gestos o señalar funcionan.',
    'ko': '지금은 이 질문에 신뢰할 수 있는 답변을 드릴 수 없습니다. 가까운 직원이나 주변 사람에게 직접 물어보는 것이 가장 좋습니다. '
          '가려는 곳이나 필요한 것을 말하면 간단한 단어, 몸짓, 가리키기로도 충분합니다.',
    'de': 'Dazu kann ich gerade keine verlässliche Antwort geben. Am besten fragen Sie das Personal oder jemanden '
          'in der Nähe: Nennen Sie den Ort oder Ihr Anliegen; einfache Worte, Gesten oder Zeigen helfen weiter.',
}
OFFICIAL_LEAD_I18N = {
    'fr': 'Je ne peux pas vous donner de réponse fiable pour le moment. Veuillez consulter la source officielle :',
    'ja': '現在、この質問には確実な回答ができません。公式チャネルをご確認ください：',
    'ru': 'Сейчас я не могу дать надёжный ответ на этот вопрос. Пожалуйста, проверьте официальный канал:',
    'es': 'No puedo darte una respuesta fiable en este momento. Por favor, consulta el canal oficial:',
    'ko': '지금은 이 질문에 신뢰할 수 있는 답변을 드릴 수 없습니다. 공식 채널을 확인해 주세요:',
    'de': 'Dazu kann ich gerade keine verlässliche Antwort geben. Bitte prüfen Sie den offiziellen Kanal:',
}
CARD_GLOSS_I18N = {
    'fr': 'Montrez ceci au personnel ou à quelqu’un à proximité. Le texte en chinois demande de l’aide pour votre question.',
    'ja': 'これをスタッフや周りの人に見せてください。質問について中国語で助けをお願いする案内です。',
    'ru': 'Покажите это сотрудникам или людям рядом. Текст на китайском просит помочь с вашим вопросом.',
    'es': 'Muestra esto al personal o a alguien cercano. Pide en chino ayuda con tu pregunta.',
    'ko': '이 내용을 직원이나 주변 사람에게 보여 주세요. 질문에 대해 중국어로 도움을 요청하는 안내입니다.',
    'de': 'Zeigen Sie diese Karte dem Personal oder jemandem in der Nähe. Der chinesische Text bittet um Hilfe bei Ihrer Frage.',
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
    sources: tuple = ()  # Source kept from the trimmed draft (the fact cards' sources are added by the caller)


def has_reasoning_content(turn):
    """Whether a ModelTurn carries non-empty DeepSeek-style `reasoning_content`."""
    message = getattr(turn, 'message', None)
    if not isinstance(message, dict):
        return False
    reasoning = message.get('reasoning_content')
    return isinstance(reasoning, str) and bool(reasoning.strip())


def diagnose_model_turn(turn):
    """Classify an unusable or truncated ModelTurn for retry/trace diagnostics, or None when usable."""
    finish = getattr(turn, 'finish', 'stop')
    if finish == 'content_filter':
        return 'content_filter'
    if getattr(turn, 'tool_calls', ()):
        return None
    text = getattr(turn, 'text', '') or ''
    if not text.strip():
        usage = getattr(turn, 'usage', None)
        completion_tokens = getattr(usage, 'completion_tokens', 0) or 0
        if has_reasoning_content(turn) or (finish in ('length', 'stop') and completion_tokens > 0):
            return 'thinking_exhausted'
        if finish == 'length':
            return 'output_limit_empty'
        if finish == 'bad_arguments':
            return 'bad_arguments'
        if finish == 'step_limit':
            return 'step_limit'
        return 'empty_answer'
    if finish == 'length':
        return 'truncated'
    return None


def downgrade_reason(problems, effort='low'):
    """Explicit reason when retry lowers thinking effort (empty, truncated, or DeepSeek thinking exhaustion)."""
    wanted = [problem.effort for problem in problems if problem.effort]
    codes = [problem.code for problem in problems if problem.code in DOWNGRADE_CODES]
    if 'down' not in wanted and not (not wanted and codes):
        return None
    target = LOWER.get(effort, 'low')
    tag = codes[0] if codes else 'effort_down'
    if effort == 'low' and target == 'low':
        return f'{tag}:floor_low'
    return f'{tag}:{effort}->{target}'


def downgrade_reason_for_transition(prev_empty_reason, prev_effort, next_effort):
    """Trace label describing why a retry kept or lowered thinking effort relative to the previous model call."""
    if prev_empty_reason in EMPTY_REASONS:
        if prev_effort == 'low' and next_effort == 'low':
            return f'{prev_empty_reason}:floor_low'
        if prev_effort != next_effort:
            return f'{prev_empty_reason}:{prev_effort}->{next_effort}'
        return f'{prev_empty_reason}:stay_{next_effort}'
    if prev_effort != next_effort:
        return f'effort_change:{prev_effort}->{next_effort}'
    return None


def decide(attempt, problems, *, max_retries=MAX_RETRIES, effort='low'):
    """`effort` is the level the failed attempt ran at. A problem asking for 'down' (or an empty/truncated answer
    without an explicit effort) gets one level lower; one naming a valid level gets that level."""
    if attempt >= max_retries or any(problem.severity == 'block' for problem in problems):
        return GiveConservative()
    wanted = [problem.effort for problem in problems if problem.effort]
    if 'down' in wanted:
        level = LOWER.get(effort, 'low')
    elif wanted:
        level = next((item for item in wanted if item in LOWER), None)
    elif any(problem.code in DOWNGRADE_CODES for problem in problems):
        level = LOWER.get(effort, 'low')
    else:
        level = None
    return Retry(' '.join(problem.message for problem in problems if problem.message), level)


def _language(request):
    return 'zh' if request.locale == 'zh' else 'en'


HIGH_RISK_CONTRACTS = frozenset(('fixed_safety', 'policy'))


def is_high_risk_route(route):
    """Whether a route carries safety/policy obligations requiring reviewed fallback copy (I18N-03)."""
    intent = getattr(route, 'intent', None)
    if intent is None:
        return True
    contract = getattr(intent, 'contract', None)
    channel = getattr(intent, 'channel', None)
    if contract in HIGH_RISK_CONTRACTS or channel == 'fixed_only':
        return True
    if contract is None or channel is None:
        return True
    return False


def _pick_fallback(base, extra, locale, *, high_risk=False):
    if high_risk:
        from ..i18n_locales import i18n_7lang_enabled, normalize_locale
        if i18n_7lang_enabled():
            code = normalize_locale(locale)
            if FALLBACK_REVIEW_STATUS.get(code) != 'reviewed':
                return base['en']
    return pick_localized(base, extra, locale)


def conservative_text(request, *, high_risk=False):
    return _pick_fallback(CONSERVATIVE, CONSERVATIVE_I18N, request.locale, high_risk=high_risk)


SENTENCE_ENDS = '。！？!?.'


def _cut_once(text, quote):
    """`text` without the first `quote`, or None unless the quote stands as a whole sentence there: it starts the text,
    a line or follows a sentence end or a space, and it ends with a sentence end or at the end of a line. A phrase
    inside another sentence is never cut ("Not 24 hours on Mon." stays as it is)."""
    quote = quote.strip()
    at = text.find(quote) if quote else -1
    if at < 0:
        return None
    before, after = text[:at], text[at + len(quote):]
    # Starts a sentence: nothing but spaces since the last sentence end or line break ("is not open on Mondays." is
    # the end of a sentence, not one).
    head = before.rstrip(' \t')
    starts = not head or head[-1] == '\n' or head[-1] in SENTENCE_ENDS
    # Ends one: a Chinese end mark, an English one followed by a space or the end ("It takes 3." is not a sentence of
    # "It takes 3.5 hours."), or the end of a line.
    if quote[-1] in '。！？':
        ends = True
    elif quote[-1] in '.!?':
        ends = not after or after[0].isspace()
    else:
        ends = not after or after[0] == '\n'
    if not (starts and ends):
        return None
    if before.endswith('\n') and after.startswith('\n'):
        after = after[1:]  # the sentence was a line of its own: the line goes too
    return before + after


def trim(text, problems):
    """The draft without the quoted sentences (each cut once), or None when a problem cannot be cut out: not
    trimmable, no quote, or the quote is not a whole sentence of the text. '' when nothing worth reading is left."""
    if not problems or any(p.code not in TRIMMABLE or not p.quote for p in problems):
        return None
    for quote in dict.fromkeys(problem.quote.strip() for problem in problems):  # one sentence named twice is cut once
        text = _cut_once(text, quote)
        if text is None:
            return None
    text = '\n'.join(' '.join(line.split()) for line in text.splitlines()).strip()
    return text if any(ch.isalpha() for ch in text) else ''


_PHONE_CHARS = frozenset('0123456789 -+()/')
_TOKEN_CHARS = frozenset('@._-')
# Phone numbers written two other ways (#2889), hidden only when a cue word is near, because both shapes are common in
# ordinary text (amounts, lists, counting rhymes): Chinese numerals, and digits split by commas or middle dots.
# No patterns here: only intents.py and checks.py hold them (#2652).
_CUES_ZH = ('电话', '手机', '号码', '联系方式', '打给')
_CUES_EN = frozenset(('call', 'phone', 'telephone', 'cellphone', 'mobile', 'tel', 'number', 'numbers'))
_HANZI = frozenset('〇零一二三四五六七八九')
_SPLIT_MARKS = frozenset(',、·・')
_SPLIT_CHARS = frozenset('0123456789 -+') | _SPLIT_MARKS
_CLAUSE = '。！？!?；;\n,，'


def _spans(text, member, hide):
    """(start, end) of each maximal run of characters for which `member` holds, when `hide(run)` says so."""
    spans, start = [], None
    for index, ch in enumerate(text + '\0'):
        if index < len(text) and member(ch):
            start = index if start is None else start
        elif start is not None:
            if hide(text[start:index]):
                spans.append((start, index))
            start = None
    return spans


def _cued(norm, words, a, b):
    """A cue word within 12 characters of norm[a:b], or in the same clause (commas end a clause, but not those inside
    the run itself)."""
    left = a
    while left and norm[left - 1] not in _CLAUSE:
        left -= 1
    right = b
    while right < len(norm) and norm[right] not in _CLAUSE:
        right += 1
    for start, end in ((min(left, max(a - 12, 0)), a), (b, max(right, b + 12))):
        if any(cue in norm[start:end] for cue in _CUES_ZH) or any(s >= start and e <= end for s, e in words):
            return True
    return False


def _other_phones(norm):
    """Spans of mainland mobile numbers in Chinese numerals, or split by commas or middle dots, near a cue word."""
    words = _spans(norm.lower(), lambda ch: 'a' <= ch <= 'z', lambda run: run in _CUES_EN)  # whole: not hotel's tel

    def hanzi(run):
        return len(run) == 11 and run[0] == '一' and run[1] in '三四五六七八九'
    spans = [(a, b) for a, b in _spans(norm, lambda ch: ch in _HANZI, hanzi) if _cued(norm, words, a, b)]
    for a, b in _spans(norm, lambda ch: ch in _SPLIT_CHARS, _SPLIT_MARKS.intersection):
        run = norm[a:b]
        digits = [i for i, ch in enumerate(run) if ch.isdigit()]
        if not digits:
            continue
        start = digits[0] - 1 if digits[0] and run[digits[0] - 1] == '+' else digits[0]
        a, b = a + start, a + digits[-1] + 1
        number = ''.join(ch for ch in norm[a:b] if ch.isdigit())
        if norm[a] == '+' and number.startswith('86'):
            number = number[2:]
        elif number.startswith('0086'):
            number = number[4:]
        if len(number) == 11 and number[0] == '1' and number[1] in '3456789' \
                and _SPLIT_MARKS.intersection(norm[a:b]) and _cued(norm, words, a, b):
            spans.append((a, b))
    return spans


def masked(text):
    """`_mask_once` until nothing changes: hiding an address or a long number can bring a cue word within reach of a
    number it was too far from (#3002 review)."""
    while (hidden := _mask_once(text)) != text:
        text = hidden
    return text


def _mask_once(text):
    """The traveler's message as it may go on a card for a stranger: a word with five or more digits (passport, ID,
    booking numbers), an email address, and a phone-like run with seven or more digits (spaces, dashes, slashes or
    brackets between them) become ***; so does a mainland mobile number in Chinese numerals, or split by commas or
    middle dots, when a phone cue word is near (#2889). The search runs on `fold_numbers(text)` (#2881): full-width letters, any digit,
    any whitespace and any dash count as their plain forms, and what shows nothing (format characters, combining marks,
    Hangul fillers) inside a number does not split it. Everything that is not hidden is shown exactly as written, and
    masked(masked(text)) == masked(text)."""
    norm, origin = fold_numbers(text)

    def word(run):
        core = run.rstrip('.-_')  # a full stop after a number belongs to the sentence
        return sum(ch.isdigit() for ch in core) >= 5 or ('@' in core and '.' in core)

    def phone(run):
        return sum(ch.isdigit() for ch in run) >= 7
    hidden = [(a, a + len(norm[a:b].rstrip('.-_'))) for a, b in
              _spans(norm, lambda ch: ch.isascii() and (ch.isalnum() or ch in _TOKEN_CHARS), word)]
    for a, b in _spans(norm, lambda ch: ch in _PHONE_CHARS, phone):
        run = norm[a:b]
        hidden.append((a + len(run) - len(run.lstrip()), b - (len(run) - len(run.rstrip()))))
    hidden += _other_phones(norm)
    # Back to the original: a folded run [a, b) covers text[origin[a]:origin[b - 1] + 1], with anything dropped inside.
    hidden = [(origin[a], origin[b - 1] + 1) for a, b in hidden if b > a]
    out, at = [], 0
    for a, b in sorted(hidden):
        if a < at:  # inside a span already hidden
            if b > at:
                at = b
            continue
        out += [text[at:a], '***']
        at = b
    out.append(text[at:])
    return ''.join(out)


def _whole(text):
    """A lone surrogate (MESSAGE takes one) becomes U+FFFD: the card must be writable as UTF-8 (review of #3005)."""
    return ''.join('\ufffd' if 0xD800 <= ord(ch) <= 0xDFFF else ch for ch in text)


def ask_card(request, route):
    return ShowCard('ask', CARD_ZH[route.intent.key],
                    _pick_fallback(CARD_GLOSS, CARD_GLOSS_I18N, request.locale, high_risk=is_high_risk_route(route)),
                    masked(_whole(request.text).strip()))


def fallback(route):
    """The tiers this turn may use, in the order of `TIERS`: the traveler cell of the intent's contract."""
    return cell(route.intent.contract).fallback


def conservative(request, state, route, draft, problems, fact_cards, *, recheck, shows_cards=False):
    """The conservative answer for a turn whose retries ran out: the first tier of `fallback(route)` whose conditions
    hold. `recheck(text)` runs the enforced checks on a trimmed text and returns its problems. `shows_cards` is the
    host's `Ports.shows_cards`: without it the ask card tier is skipped."""
    high_risk = is_high_risk_route(route)
    for tier in fallback(route):
        if tier == 'trimmed':
            trimmed = trim(draft.text, problems)
            if trimmed and not recheck(trimmed):
                return Conservative(trimmed + '\n\n' + _pick_fallback(TRIMMED_NOTE, TRIMMED_NOTE_I18N, request.locale,
                                                                      high_risk=high_risk),
                                    'trimmed', sources=draft.sources)
        elif tier == 'ask_card':
            # A message the provider's moderation refused is not put on a card for someone else to read.
            refused = any(problem.code == 'content_filter' for problem in problems)
            if shows_cards and route.intent.key in ASK_NEARBY and state.city is not None and not refused:
                from .checks import share_leaks
                card = ask_card(request, route)
                # The card is read by someone else: one that would carry private details is not offered (#2656).
                if not share_leaks(card, request, state):
                    return Conservative(_pick_fallback(ASK_LEAD, ASK_LEAD_I18N, request.locale, high_risk=high_risk),
                                        'ask_card', cards=(card,))
        elif tier == 'official':
            seen, channels = set(), []
            for source in (source for card in fact_cards for source in card.sources):
                url = source.url.strip() if isinstance(source.url, str) else ''
                if url and url not in seen:
                    seen.add(url)
                    channels.append(f'{source.title} {url}'.strip())
            if channels:
                return Conservative(_pick_fallback(OFFICIAL_LEAD, OFFICIAL_LEAD_I18N, request.locale,
                                                   high_risk=high_risk)
                                    + '\n' + '\n'.join('- ' + line for line in channels), 'official')
        elif tier == 'plain':
            return Conservative(conservative_text(request, high_risk=high_risk), 'plain')
    raise AssertionError('a traveler fallback without plain: ' + route.intent.contract)  # ruled out at import


def _validate():
    """Checked once at import: every tier of the contracts is one this module answers with, every traveler cell
    ends with `plain`, and every fallback template covers all 7 locales by review status."""
    if HANDLED != TIERS:
        raise ValueError('failure.HANDLED differs from contracts.TIERS')
    for key, cells in CONTRACTS.items():
        if cells['traveler'].fallback[-1] != 'plain':
            raise ValueError('a traveler fallback must end with plain: ' + key)
    reviewed = {code for code, status in FALLBACK_REVIEW_STATUS.items() if status == 'reviewed'}
    ai_draft = {code for code, status in FALLBACK_REVIEW_STATUS.items() if status == 'ai_draft'}
    for name, base, extra in (
        ('CONSERVATIVE', CONSERVATIVE, CONSERVATIVE_I18N),
        ('TRIMMED_NOTE', TRIMMED_NOTE, TRIMMED_NOTE_I18N),
        ('ASK_LEAD', ASK_LEAD, ASK_LEAD_I18N),
        ('OFFICIAL_LEAD', OFFICIAL_LEAD, OFFICIAL_LEAD_I18N),
        ('CARD_GLOSS', CARD_GLOSS, CARD_GLOSS_I18N),
    ):
        for code in reviewed:
            if not isinstance(base.get(code), str) or not base[code].strip():
                raise ValueError(f'{name} missing reviewed locale: {code}')
        for code in ai_draft:
            if not isinstance(extra.get(code), str) or not extra[code].strip():
                raise ValueError(f'{name}_I18N missing ai_draft locale: {code}')


_validate()
