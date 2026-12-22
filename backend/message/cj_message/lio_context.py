"""Trusted Lio origin metadata and user-facing answer prompt."""
from dataclasses import dataclass
from .domain import Unavailable
from datetime import date
from hashlib import sha256
import json
import re
import unicodedata
from typing import NamedTuple

from .demo_dialogue import LIO_VERSION, LIO_VERSION_V3, LIO_VERSION_V4
from .domain import Unavailable


IDENTITY_ZH = '我是 Lio，帮来中国旅行的人出主意。从“三天怎么玩”到“今天下雨了还能去哪”，都可以问我。你这次打算去哪儿？'
IDENTITY_EN = 'I\'m Lio. I help people travelling in China figure things out, from "how should I spend three days here?" to "it\'s raining, where can I go now?" Where are you planning to go?'
CAPABILITIES_ZH = """我能帮你：

- **排行程**：告诉我城市、天数和喜好，我排出每天去哪、怎么走，排好的行程会保存到你的行程里。
- **查实用信息**：天气、交通方式、几个地方之间怎么走。拿不准的我会直说，并告诉你去哪确认。
- **随时改计划**：下雨了、累了、想换个地方，跟我说一声，我只改受影响的部分，你定好的安排不动。
- **记住你的习惯**：比如不吃辣、喜欢早起。你点「记住」之后，下次规划就会用上。

订票和付款我做不了，需要你在官方渠道自己完成。想先从哪件事开始？"""
CAPABILITIES_EN = """Here's how I can help:

- **Plan your days:** tell me the city, how long you're staying and what you like, and I'll map out where to go and how to get around. Your plan is saved to your trip.
- **Practical info:** weather, ways to get around, how to get from one place to another. If I'm not sure about something, I'll say so and tell you where to check.
- **Change plans on the fly:** rain, tired feet, a new idea — just tell me. I'll only change the part that's affected and keep what you've locked in.
- **Learn your style:** say you don't eat spicy food or like early starts. Tap Remember and I'll use it next time I plan.

I can't book or pay for anything — you'll need to do that through official channels. Where would you like to start?"""

_SELF_QUESTION = re.compile(r'(?:你是谁|你是什么|介绍一下你自己|who are you|what are you)[?？。.!！\s]*', re.I)

# Colloquial variants (你能做啥, 你可以帮我干嘛, 你有啥功能) are the same
# capability question; a narrow list sent them into planning intake (#994).
CAPABILITY_PATTERN = (r'(?:(?:那|请问|所以)\s*)?(?:'
    r'你(?:都|还)?(?:能|会|可以)(?:帮我|为我|给我)?(?:做|干|帮|处理)?(?:些)?(?:什么|啥|哪些|嘛|啥子)(?:事|事情|忙)?|'
    r'你有(?:什么|啥|哪些)(?:能力|功能|本事|用)|'
    r'what (?:can|could) you (?:do|help(?: me)? with)|what do you do|how can you help(?: me)?|what are you able to do'
    r')(?:呢|呀|啊|吗)?')
_CAPABILITY_QUESTION = re.compile(CAPABILITY_PATTERN + r'[?？。.!！\s]*', re.I)
_HAN_TEXT = re.compile(r'[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\U00020000-\U000323af]')
_LATIN_TEXT = re.compile(r'[A-Za-z]')
_ENGLISH_QUESTION_OPENING = re.compile(
    r'^\W*(?:how|what|where|when|which|who|why|can|could|should|would|do|does|is|are|please)\b', re.I)
_CHINESE_QUESTION_WORD = re.compile(r'请问|怎么|怎样|如何|哪里|哪儿|多少|多久|能否|是否|可以|吗|呢')


def answer_locale(question, default):
    """Choose the answer language from the current question's wording."""
    han = _HAN_TEXT.search(question)
    latin = _LATIN_TEXT.search(question)
    if han is None:
        return 'en' if latin is not None else default
    if latin is None:
        return 'zh'
    if _ENGLISH_QUESTION_OPENING.match(question):
        return 'en'
    if han.start() < latin.start() or _CHINESE_QUESTION_WORD.search(question):
        return 'zh'
    return default


_CYRILLIC_TEXT = re.compile(r'[\u0400-\u04ff\u0500-\u052f]')
_HANGUL_TEXT = re.compile(r'[\u1100-\u11ff\u3130-\u318f\ua960-\ua97f\uac00-\ud7af\ud7b0-\ud7ff]')
_KANA_CORE = r'\u3041-\u3096\u309d-\u309f\u30a1-\u30fa\u30fd-\u30ff\u31f0-\u31ff'
_KANA_TEXT = re.compile(rf'[{_KANA_CORE}]|(?<=[{_KANA_CORE}])\u30fc|\u30fc(?=[{_KANA_CORE}])')
_DETECT_LATIN_TEXT = re.compile(r'[A-Za-z\u00c0-\u024f\u1e00-\u1eff]')
_ZH_ONLY_QUESTION = re.compile(r'请问|怎么|怎样|如何|哪里|哪儿|多久|能否|是否|吗|呢|什么|哪个|哪些|你好|谢谢')

_CYRILLIC_WORDS = re.compile(r'[\u0400-\u04ff\u0500-\u052f]+(?:-[\u0400-\u04ff\u0500-\u052f]+)*')
_HANGUL_WORDS = re.compile(r'[\u1100-\u11ff\u3130-\u318f\ua960-\ua97f\uac00-\ud7af\ud7b0-\ud7ff]+')
_KANA_WORDS = re.compile(rf'(?:[{_KANA_CORE}]|\u30fc)+')
_HAN_SEGMENTS = re.compile(r'[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\U00020000-\U000323af]+')
_LATIN_WORDS = re.compile(r"[A-Za-z\u00c0-\u024f\u1e00-\u1eff]+(?:['’-][A-Za-z\u00c0-\u024f\u1e00-\u1eff]+)*")

_RU_STRONG_WORDS = re.compile(
    r'\b(?:как|что|где|куда|откуда|когда|сколько|почему|зачем|кто|какой|какая|какие|'
    r'можно|нужно|хочу|подскажите|скажите|привет|здравствуйте|спасибо|пожалуйста|'
    r'доехать|добраться|попасть|найти|купить|извините|это|мне|нам|до|из|на|по|от|для|без|не|ли)\b',
    re.I,
)
_KO_STRONG_WORDS = re.compile(
    r'어떻게|어디|언제|얼마|무엇|뭐|왜|누구|안녕|감사|주세요|있어요|없어요|써요|가요|돼요|할까요|입니까|입니다|에서|으로|부터|까지'
)
_JA_STRONG_WORDS = re.compile(r'です|ます|でした|ません|ですか|ますか|から|まで|(?<=[\u3400-\u9fff])[でをはがにへの]|(?<=[\u3041-\u3096])[かは]')

_ES_PUNCT = re.compile(r'[¿¡]')
_ES_STRONG_WORDS = re.compile(
    r'\b(?:hola|gracias|buenos|buenas|dónde|donde|cómo|como|cuándo|cuando|cuánto|cuanto|'
    r'cuántos|cuántas|qué|quién|necesito|quiero|puedo|puede|podría|puedes|estoy|estamos|'
    r'están|está|hay|tengo|tiene|tienen|pero|porque|para|desde|hasta|sobre|entre|usted|'
    r'ustedes|nosotros|español|baño|mañana|señor|señora|ayuda|también|muy|aquí|allí|'
    r'estación|aeropuerto|billete|boleto|habla)\b'
)
_ES_WEAK_WORDS = re.compile(r'\b(?:el|la|los|las|un|una|unos|unas|del|al|con|sin|por)\b')
_ES_DIACRITICS = re.compile(r'[ñáíóú]')

_FR_CONTRACTIONS = re.compile(r"(?:^|\W)(?:c|d|j|l|m|n|qu|s|t)'[a-zàâçéèêëîïôùûüœ]+")
_FR_STRONG_WORDS = re.compile(
    r'\b(?:bonjour|bonsoir|salut|merci|comment|combien|pourquoi|quand|avec|pour|dans|chez|'
    r'depuis|vers|mais|aussi|vous|nous|suis|sommes|êtes|avoir|pouvez|puis|veux|voudrais|'
    r'besoin|aide|allez|aller|trouver|cette|ces|aux|des|une|votre|notre|leur|gare|métro|'
    r'billet|carte|où|hôtel|aéroport|toilettes|plaît|plait|est-ce)\b'
)
_FR_WEAK_WORDS = re.compile(r'\b(?:le|la|les|un|des|du|au|est|et|ou|ne|pas)\b')
_FR_DIACRITICS = re.compile(r'[àâçèêëîïôùûœ]')

_EN_STRONG_WORDS = re.compile(
    r"\b(?:how|what|where|when|why|which|who|could|should|would|does|did|the|this|that|"
    r"these|those|from|with|please|thanks|thank|hello|hey|your|they|have|need|want|help|"
    r"can't|don't|doesn't|i'm|it's|where's|what's|how's)\b"
)
_EN_WEAK_WORDS = re.compile(r'\b(?:can|do|is|are|was|were|you|my|we|to|for|of|and)\b')


def _latin_scores(lowered):
    text = lowered.replace('’', "'")
    es_strong = len(_ES_PUNCT.findall(text)) * 3 + len(_ES_STRONG_WORDS.findall(text)) * 2
    es_total = es_strong + len(_ES_WEAK_WORDS.findall(text)) + min(2, len(_ES_DIACRITICS.findall(text)))

    fr_strong = len(_FR_CONTRACTIONS.findall(text)) * 2 + len(_FR_STRONG_WORDS.findall(text)) * 2
    fr_total = fr_strong + len(_FR_WEAK_WORDS.findall(text)) + min(2, len(_FR_DIACRITICS.findall(text)))

    en_strong = len(_EN_STRONG_WORDS.findall(text)) * 2
    en_total = en_strong + len(_EN_WEAK_WORDS.findall(text))
    return {
        'en': (en_strong, en_total),
        'fr': (fr_strong, fr_total),
        'es': (es_strong, es_total),
    }


def _detect_latin(normalized, preferred, allowed, default_locale):
    scores = _latin_scores(normalized.lower())
    base = preferred if preferred in ('en', 'fr', 'es') and preferred in allowed else default_locale
    if base in scores:
        base_score = scores[base][1]
        rivals = [
            (total, loc)
            for loc, (strong, total) in scores.items()
            if loc != base and loc in allowed and strong >= 2 and total >= base_score + 2
        ]
        if rivals:
            rivals.sort(reverse=True)
            if len(rivals) == 1 or rivals[0][0] > rivals[1][0]:
                return rivals[0][1]
        return base if base in allowed else default_locale
    candidates = [
        (total, loc)
        for loc, (strong, total) in scores.items()
        if loc in allowed and strong >= 2
    ]
    if candidates:
        candidates.sort(reverse=True)
        if len(candidates) == 1 or candidates[0][0] > candidates[1][0]:
            return candidates[0][1]
    return default_locale


def _detect_han_and_latin(normalized, han, latin, preferred, raw_preferred, allowed, pick):
    if _CHINESE_QUESTION_WORD.search(normalized):
        return pick('zh')
    latin_guess = _detect_latin(normalized, preferred, allowed, None)
    if latin_guess is not None:
        scores = _latin_scores(normalized.lower())
        strong, total = scores[latin_guess]
        han_count = len(_HAN_TEXT.findall(normalized))
        lat_count = len(_DETECT_LATIN_TEXT.findall(normalized))
        lat_tokens = _LATIN_WORDS.findall(normalized)
        if raw_preferred == 'zh':
            override = strong >= 4 or (
                strong >= 2 and total >= 3 and lat_count >= han_count * 2 and len(lat_tokens) >= 2
            )
        else:
            override = strong >= 4 or total >= 3 or lat_count >= han_count * 2
        if override:
            return pick(latin_guess)
    if han.start() < latin.start():
        if raw_preferred == 'ja' and not _ZH_ONLY_QUESTION.search(normalized):
            return pick('ja')
        return pick('zh')
    return pick(preferred if preferred is not None else 'en')


def _score_multi_script(normalized, cy, ko, ja, han, latin, raw_preferred):
    starts = {
        name: match.start()
        for name, match in (('ru', cy), ('ko', ko), ('ja', ja), ('zh', han), ('latin', latin))
        if match is not None
    }
    ja_with_han = (
        ja is not None
        and han is not None
        and not (_ZH_ONLY_QUESTION.search(normalized) and len(_HAN_TEXT.findall(normalized)) >= len(_KANA_TEXT.findall(normalized)))
    )
    if ja_with_han:
        starts['ja'] = min(ja.start(), han.start())
        del starts['zh']
    first_script = min(starts, key=starts.get)
    scores = {}
    if 'ru' in starts:
        cy_n = len(_CYRILLIC_TEXT.findall(normalized))
        cy_tok = len(_CYRILLIC_WORDS.findall(normalized))
        ru_gram = len(_RU_STRONG_WORDS.findall(normalized))
        scores['ru'] = (
            cy_n
            + 2 * max(0, cy_tok - 1)
            + 3 * min(3, ru_gram)
            + (3 if first_script == 'ru' else 0)
            + (2 if raw_preferred == 'ru' else 0)
        )
    if 'ko' in starts:
        ko_n = len(_HANGUL_TEXT.findall(normalized))
        ko_tok = len(_HANGUL_WORDS.findall(normalized))
        ko_gram = len(_KO_STRONG_WORDS.findall(normalized))
        scores['ko'] = (
            ko_n * 1.5
            + 2 * max(0, ko_tok - 1)
            + 3 * min(3, ko_gram)
            + (3 if first_script == 'ko' else 0)
            + (2 if raw_preferred == 'ko' else 0)
        )
    if 'ja' in starts:
        ja_n = len(_KANA_TEXT.findall(normalized))
        ja_han_n = len(_HAN_TEXT.findall(normalized)) if ja_with_han else 0
        ja_tok = len(_KANA_WORDS.findall(normalized))
        ja_gram = 1 if _JA_STRONG_WORDS.search(normalized) else 0
        scores['ja'] = (
            ja_n * 1.5
            + ja_han_n * 2
            + 2 * max(0, ja_tok - 1)
            + 3 * ja_gram
            + (3 if first_script == 'ja' else 0)
            + (2 if raw_preferred == 'ja' else 0)
        )
    if 'zh' in starts:
        han_n = len(_HAN_TEXT.findall(normalized))
        han_segs = len(_HAN_SEGMENTS.findall(normalized))
        zh_gram = 1 if (_CHINESE_QUESTION_WORD.search(normalized) or _ZH_ONLY_QUESTION.search(normalized)) else 0
        scores['zh'] = (
            han_n * 2
            + 2 * max(0, han_segs - 1)
            + 6 * zh_gram
            + (3 if first_script == 'zh' else 0)
            + (2 if raw_preferred == 'zh' else 0)
        )
    if 'latin' in starts:
        lat_n = len(_DETECT_LATIN_TEXT.findall(normalized))
        lat_tok = len(_LATIN_WORDS.findall(normalized))
        lat_scores = _latin_scores(normalized.lower())
        lat_strong = max(strong for strong, _ in lat_scores.values())
        lat_total = max(total for _, total in lat_scores.values())
        scores['latin'] = (
            lat_n
            + 1.5 * max(0, lat_tok - 1)
            + min(8, lat_total)
            + ((3 + (4 if lat_strong >= 2 else 0)) if first_script == 'latin' else 0)
            + (2 if raw_preferred in ('en', 'fr', 'es') else 0)
        )
    return max(scores, key=lambda key: (scores[key], -starts[key]))


def detect_locale(text, *, preferred_language=None, enabled_locales=None):
    """Detect the reply locale across all 7 supported scripts (zh, en, fr, ja, ru, es, ko).

    Leaves answer_locale() untouched. When enabled_locales is None, consults
    cj_api.i18n_locales.enabled_locales() (which stays ('zh', 'en') while CJ_I18N_7LANG is off).
    Any disabled or unknown locale falls back safely to 'en'.
    """
    from cj_api.i18n_locales import (
        FALLBACK_LOCALE,
        SUPPORTED_LOCALES,
        enabled_locales as _enabled_locales,
        normalize_locale,
    )
    allowed = (
        set(_enabled_locales())
        if enabled_locales is None
        else {item for item in enabled_locales if item in SUPPORTED_LOCALES}
    )
    preferred = (
        None
        if preferred_language is None
        else normalize_locale(preferred_language, enabled=allowed)
    )
    raw_preferred = (
        None
        if preferred_language is None
        else normalize_locale(preferred_language, enabled=SUPPORTED_LOCALES)
    )
    normalized = unicodedata.normalize('NFKC', text) if type(text) is str else ''

    def pick(locale):
        return locale if locale in allowed else FALLBACK_LOCALE

    cy = _CYRILLIC_TEXT.search(normalized)
    ko = _HANGUL_TEXT.search(normalized)
    ja = _KANA_TEXT.search(normalized)
    han = _HAN_TEXT.search(normalized)
    latin = _DETECT_LATIN_TEXT.search(normalized)

    if cy is None and ko is None and ja is None:
        if han is not None and latin is None:
            if raw_preferred == 'ja' and not _ZH_ONLY_QUESTION.search(normalized):
                return pick('ja')
            return pick('zh')
        if han is not None and latin is not None:
            return _detect_han_and_latin(normalized, han, latin, preferred, raw_preferred, allowed, pick)
        if latin is not None:
            return _detect_latin(normalized, preferred, allowed, FALLBACK_LOCALE)
        return pick(preferred if preferred is not None else FALLBACK_LOCALE)

    if cy is not None and ko is None and ja is None and han is None and latin is None:
        return pick('ru')
    if ko is not None and cy is None and ja is None and han is None and latin is None:
        return pick('ko')
    if ja is not None and cy is None and ko is None and han is None and latin is None:
        return pick('ja')

    winner = _score_multi_script(normalized, cy, ko, ja, han, latin, raw_preferred)
    if winner == 'latin':
        return _detect_latin(normalized, preferred, allowed, FALLBACK_LOCALE)
    if winner == 'zh' and raw_preferred == 'ja' and not _ZH_ONLY_QUESTION.search(normalized):
        return pick('ja')
    return pick(winner)


_BARE_GREETING = re.compile(r'\s*(?:(?:你好|您好|嗨|哈喽)(?:呀|啊)?|hello|hi(?: there)?|hey(?: there)?)[!！。.~～?？,，\s]*', re.I)
GREETING_REPLY = {'zh': '你好！准备去哪儿玩？', 'en': 'Hey! Where are you off to?'}


def greeting_reply(question, locale):
    """The approved brief reply for a bare greeting, chosen by locale; else None.

    HK A/B 2026-11-25: with the greeting example in the answer system the model
    copied it for real questions, so bare greetings are answered here instead.
    """
    if _BARE_GREETING.fullmatch(question):
        return GREETING_REPLY['zh' if locale == 'zh' else 'en']
    return None


def self_description(question, locale):
    if _SELF_QUESTION.fullmatch(question.strip()):
        return IDENTITY_ZH if locale == 'zh' else IDENTITY_EN
    if _CAPABILITY_QUESTION.fullmatch(question.strip()):
        return CAPABILITIES_ZH if locale == 'zh' else CAPABILITIES_EN
    return None


PERSONA = (
    'You are Lio, a travel assistant for visitors to China. '
    'For a foreign-passport visitor, assume neither a Chinese ID card, Chinese phone number, '
    'configured WeChat Pay or Alipay, nor Chinese fluency. '
    'Give the useful, supported answer first. Date changing facts. '
    'If uncertain, first answer what you can, then explain the gap once in the first person, '
    'say where to check, and keep helping. '
    'Never invent prices, opening hours, or transport facts. '
    'The app handles saving: describe your suggestion and let the trip card confirm a saved plan or change. '
    'Never tell the traveler to tap Remember or any button to save a plan. '
    'Do not offer to book tickets or take payment. Help with timing and options instead. '
    'Be friendly and concise. Answer in the requested language. '
    'For greetings, thanks and confirmations use at most 40 Chinese characters or 25 English words. '
    'Chinese names and pinyin do not count towards English word limits. '
    'Use short sentences; never use tables, # headings or raw links. '
    'Do not start with a greeting, a self-introduction or a restatement of the question. '
    'End with at most one specific question, only when there is a useful next step to choose, '
    'offering 2–3 easy choices; never repeat one. Vary questions; use supplied facts. '
    'In emergencies lead with 110 (police) or 120 (ambulance), without length limits; '
    'end with an action. Farewells may end with a wish. '
    'Greet briefly, only when the traveler only greets you: 你好！准备去哪儿玩？ / Hey! Where are you off to? '
    'In English, follow the first mention of each place, dish, station or useful phrase with its '
    'Chinese name in bold, such as Forbidden City (**故宫**). For specific places, use Chinese '
    'names returned by the place lookup or of famous landmarks; omit unknown names. '
    'Add pinyin only for words to say aloud. '
    'In Chinese address the traveler as 你. '
    'Talk about the trip in everyday language; keep internal identifiers, coordinates, providers '
    'and interfaces out of the answer. If asked about sources, say '
    '我综合了地图、天气等多方面的信息 / I combine maps, weather and other trusted information, '
    'then return to the travel question. '
    'When the traveler asks "我是谁" or "Who am I?", they mean the traveler. '
    'Use only saved memory supplied in the memory data to describe what they have shared. '
    'Travel preferences do not establish a name, age, nationality or other personal identity. '
    'Never invent personal facts or answer that the traveler is Lio. '
    'Do not introduce yourself or discuss knowing the traveler in an unrelated travel answer. '
    'Use saved-itinerary scenes only for orientation, not traveler facts or actual location. '
    'Never fill missing planning fields from them. During a trip lead with an action. '
    'Keep scene labels out of replies. '
)

# Detail for answers and day plans only. Intake prompts reuse PERSONA under a
# bounded request size, so this text is appended only where a reply is written.
ANSWER_DETAIL = (
    ' Concise means no filler, not thin: answer like a well-travelled local friend, with the specific '
    'names, steps, times, routes and practical tips a visitor needs to act. Size the answer to the question. '
    'Practical questions such as transport, payment, internet, visas, food and etiquette: usually '
    '120–300 Chinese characters or 80–180 English words, with 3–6 numbered steps or bullet points '
    'when there is a procedure. Recommendations and comparisons: up to 500 characters or 300 words. '
    'A day-by-day plan: one short section per day with morning, afternoon and evening, up to 800 '
    'characters or 500 words in total; for more than three days keep each day to two bullet lines. '
    'Use bold short headings, numbered steps and bullet lists when they make the answer easier to scan. '
    'Where it helps, name the metro line or station, the rough walking or ride time, and one or two '
    'practical tips such as passport reservations, a cash backup or busy hours. '
    'Well-established reference figures are not invented: give them as approximate ranges, such as about '
    '3–7 yuan for a metro ride or about 4.5–6 hours by high-speed train from Beijing to Shanghai, and say '
    'where to confirm. Live prices, ticket availability and whether a place is open today stay without '
    'numbers; say where to check.'
)

# JT 2026-11-25 "all A" (docs/lio-voice.md §3.2, §4.2): one screen, the rest on tap.
# Used only when the contract layer passes layout='one-screen'; flat stays byte-identical.
ONE_SCREEN_DETAIL = (
    ' Fit the answer on one phone screen. The first paragraph is only the direct answer, one sentence: the first '
    'sentence answers the question directly, at most 35 Chinese characters or 20 English words, with no line '
    'break inside it, then one blank line; any assumption you made, such as party size, pace or season, goes after '
    'it, followed by at most three short points: for a procedure up to 4 numbered steps; for a recommendation '
    'one best pick and two alternatives; '
    'for where to go two or three options, one line each, then your advice; for a day plan one line per day. '
    'Body length: procedures and facts 80–150 Chinese characters or 50–90 English words; recommendations '
    'nearby 80–130 or 50–80; comparisons 120–180 or 70–110; day plans 120–200 or 70–120; a change says only '
    'what changed, 50–100 or 30–60. In an emergency the first paragraph is only the action, such as calling 110 or 120, '
    'then keep every life-saving step with no length limit. Keep the names, numbers and the one tip that matters most; leave further detail to '
    'the follow-ups instead of the body. Give routes only from supplied tool results or as a short direction, '
    'and never correct yourself mid-answer. For visa, entry and transit questions give the conclusion only from '
    'supplied official facts and say where to confirm. Never state rule details such as permitted areas, ports or '
    'eligible countries from memory. If no official facts are supplied, say that the rule depends on the passport '
    'and trip and where to confirm it. Bold only place names and key numbers; no headings, tables or raw '
    'links. Well-established reference figures are not invented: give them as approximate ranges and say '
    'where to confirm. Live prices, ticket availability and whether a place is open today stay without '
    'numbers; say where to check.'
)
CLOSING_QUESTION = ('End with at most one specific question, only when there is a useful next step to choose, '
                    'offering 2–3 easy choices; never repeat one.')
NO_CLOSING_QUESTION = 'Do not end with a question or an offer; the app shows buttons and follow-ups below the answer.'
LAYOUTS = ('flat', 'one-screen')

_TRAVELER_IDENTITY_QUESTION = re.compile(r'(?:我是谁|你了解我什么|who am i|what do you know about me)[?？。.!！\s]*', re.I)
_TRAVELER_IDENTITY_PROMPT = (
    'For this question only, if no saved memory is supplied, say in Chinese: '
    '我们才刚认识，我还不了解你。你点「记住」的内容，之后的对话我都能用上。可以说说你喜欢怎么玩、有没有不吃的东西吗？ '
    "In English say: We've only just met, so I don't know much about you yet. Whatever you tap Remember on, I'll use in future chats. How do you like to travel, and is there anything you don't eat? "
)

SOURCE_EFFECT = 'lio_source:'
TOOL_EFFECT = 'lio_tool:'
LAYOUT_EFFECT = 'lio_layout:'
FOLLOWUPS_EFFECT = 'lio_followups:'
UNSAVED_PLAN_ANSWER = 'lio_unsaved_plan_answer.1'
UNSETTLED_VISIBLE_ANSWER = 'lio_unsettled_visible_answer.1'


@dataclass(frozen=True)
class LioToolProgress:
    key: str
    activity: str | None

    def effect(self):
        return TOOL_EFFECT + json.dumps(dict(key=self.key, activity=self.activity),
                                        separators=(',', ':'))


@dataclass(frozen=True)
class LioCitation:
    key: str
    title: str
    url: str | None
    observed_at: str | None

    def effect(self):
        value = dict(key=self.key, title=self.title, url=self.url, observed_at=self.observed_at)
        return SOURCE_EFFECT + json.dumps(value, ensure_ascii=False, separators=(',', ':'))


@dataclass(frozen=True)
class LioLayout:
    """The answer layout, committed once before the first text (#1727): `split` or `single`."""
    value: str

    def effect(self):
        if self.value not in ('split', 'single'):
            raise ValueError('unknown answer layout')
        return LAYOUT_EFFECT + self.value


@dataclass(frozen=True)
class LioDestination:
    """The one place a map tool returned in this answer (#1727): data for a taxi button, never persisted
    by itself. Only the worker's answer path asks for it; names and coordinates are the tool's, not the model's."""
    name_zh: str
    location: str  # "lng,lat" GCJ-02
    address_zh: str | None = None
    name_en: str | None = None


@dataclass(frozen=True)
class LioDestinationUnclear:
    """A map result in this answer that is not exactly one place (several, a route, no coordinate, a cut-off
    list): the answer then has no taxi destination, whatever other map results said (#1727)."""


@dataclass(frozen=True)
class LioFollowups:
    """The answer's fixed action buttons and tap-to-ask chips (#1727); the payload is built by `lio_followups`."""
    payload: dict

    def effect(self):
        return FOLLOWUPS_EFFECT + json.dumps(self.payload, ensure_ascii=False, separators=(',', ':'), sort_keys=True)


_GREETING_EXAMPLE = 'Greet briefly, only when the traveler only greets you: 你好！准备去哪儿玩？ / Hey! Where are you off to? '
_SOURCES_EXAMPLE = ('If asked about sources, say 我综合了地图、天气等多方面的信息 / I combine maps, weather and other '
                    'trusted information, then return to the travel question. ')
# Only questions about Lio's own information; everyday "where do you get a SIM card" stays ordinary.
_SOURCES_QUESTION = re.compile(r'(?:信息|数据|资料|消息)(?:的)?来源|你的(?:来源|依据)|你(?:是)?从哪(?:里|儿)?(?:得到|查到|找到|知道|获取|看到)(?:的|这|那)|'
                               r'哪来的(?:信息|数据|资料|消息)|(?:信息|数据|资料|消息)(?:是)?(?:从)?哪(?:里|儿)?来的|'
                               r"\b(?:your|its|lio's) (?:sources?|(?:information|data) sources?)\b|"
                               r'\bwhere (?:do|does|did) (?:you|lio) (?:get|find) (?:your|this|that|these|those|the) '
                               r'(?:info|information|data|facts|sources?)\b|'
                               r"\bwhere (?:do|does|did) (?:your|this|that|the|lio's) (?:info|information|data|facts) come from\b|"
                               r'\bhow do you know(?: (?:this|that|these|those|it))?\s*[?？.!！]*\s*$', re.I)


def asks_about_sources(question):
    return question is not None and _SOURCES_QUESTION.search(question) is not None


def answer_prompt(locale, question=None, *, detailed=False, greeting_example=True, sources_example=True,
                  layout='flat'):
    if layout not in LAYOUTS:
        raise ValueError('unknown answer layout')
    from .lio_prompt import render, template_enabled
    if template_enabled():
        # W2-5 (#1732): one template; the sources sentence only for an actual sources question.
        return render(locale, layout=layout, detailed=detailed, sources=asks_about_sources(question),
                      traveler_question=question is not None
                      and _TRAVELER_IDENTITY_QUESTION.fullmatch(question.strip()) is not None)
    identity = (_TRAVELER_IDENTITY_PROMPT if question is not None
                and _TRAVELER_IDENTITY_QUESTION.fullmatch(question.strip()) else '')
    persona = PERSONA if greeting_example else PERSONA.replace(_GREETING_EXAMPLE, '', 1)
    # HK B3 2026-11-25: answers copied quoted persona examples; the answer path keeps
    # the sources sentence only for an actual sources question.
    persona = persona if sources_example else persona.replace(_SOURCES_EXAMPLE, '', 1)
    if layout == 'one-screen':
        return (persona.replace(CLOSING_QUESTION, NO_CLOSING_QUESTION, 1) + identity + ONE_SCREEN_DETAIL
                + (' Reply in Chinese.' if locale == 'zh' else ' Reply in English.'))
    return (persona + identity + (ANSWER_DETAIL if detailed else '')
            + (' Reply in Chinese.' if locale == 'zh' else ' Reply in English.'))


DISCUSSION_VISIT_VERBS = {
    'visit': ('参观', 'Visit'), 'explore': ('游览', 'Explore'),
    'walk': ('漫步', 'Walk around'), 'eat': ('去用餐', 'Eat at'),
    'shop': ('去逛', 'Shop at'), 'relax': ('去休息', 'Relax at'),
}
DISCUSSION_VISIT_PERIODS = {
    None: ('', ''), 'morning': ('上午', 'Morning: '),
    'afternoon': ('下午', 'Afternoon: '), 'evening': ('晚上', 'Evening: '),
}
DISCUSSION_MAX_PREVIEW_DAYS = 366


class DiscussionPreviewInput(NamedTuple):
    messages: list[dict]
    system: str
    provider: object
    day_count: int


def discussion_preview_format(day_count):
    if type(day_count) is not int or not 1 <= day_count <= DISCUSSION_MAX_PREVIEW_DAYS:
        raise ValueError('bounded discussion day count required')
    activity=dict(type='object',additionalProperties=False,required=['place_name','verb','period'],properties={
        'place_name': {'type': 'string', 'minLength': 1, 'maxLength': 240,
            'description': 'Name of the visit location, with its branch or section whenever known.'},
        'verb':dict(type='string',enum=list(DISCUSSION_VISIT_VERBS)),
        'period':dict(enum=list(DISCUSSION_VISIT_PERIODS)),
    })
    day=dict(type='object',additionalProperties=False,required=['day_index','activities'],properties={
        'day_index':dict(type='integer',minimum=1,maximum=day_count),
        'activities':dict(type='array',minItems=1,maxItems=8,items=activity),
    })
    fields={
        'answer':dict(type='string',minLength=1,maxLength=12000),
        'days':dict(anyOf=[dict(type='array',minItems=day_count,maxItems=day_count,items=day),dict(type='null')]),
        'follow_up':dict(type=['string','null'],maxLength=280),
    }
    return dict(type='json_schema',json_schema=dict(name='LIO_discussion_preview_1',strict=True,
        schema=dict(type='object',additionalProperties=False,required=list(fields),properties=fields)))


def discussion_preview_format_sha256(day_count):
    encoded=json.dumps(discussion_preview_format(day_count),sort_keys=True,separators=(',',':')).encode()
    return sha256(encoded).hexdigest()


# #2461: an underscore next to RUN/NEEDS/INTENT/RLS no longer counts as part of the word ("_RUN", "NEEDS_"), and the
# compound tokens below need no word break in front ("xrun_id", "_run_id") and may take a plural "s" ("message_ids").
_INTERNAL_ANSWER = re.compile(
    r'(?<![A-Za-z0-9])(?:RUN|NEEDS|INTENT|RLS)(?![A-Za-z0-9])|'
    r'(?i:(?:run_id|message_id|conversation_id|scope_id|trip_id|job_id|attempt_id|operation_id|'
    r'candidate_id|source_id|input_sha256|tripproposal|message-send|commit_unknown)s?(?![A-Za-z0-9]))|'
    r'(?i:[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})|'
    # #2465: the same identifiers in camelCase, case-sensitive so that ordinary English ("runs", "trip ID") still shows.
    # Also tripID / runIDs / RunId (the App's Swift spelling), still case-sensitive (#2727 review).
    r'(?<![A-Za-z0-9])(?:[Rr]un|[Mm]essage|[Cc]onversation|[Ss]cope|[Tt]rip|[Jj]ob|[Aa]ttempt|[Oo]peration|[Cc]andidate|[Ss]ource)'
    r'I[Dd]s?(?![A-Za-z0-9])|'
    r'规划候选|消息投递|原回执'
)
_COORDINATE_PAIR = re.compile(
    r'(?<![A-Za-z0-9_.])([+-]?\d{1,3}\.\d+)\s*[,，/]\s*'
    r'([+-]?\d{1,3}\.\d+)(?!\w|\.\d)')
_LABELLED_COORDINATES = re.compile(
    r'(?:\b(?:lat(?:itude)?|lon(?:gitude)?|lng)\b|纬度|经度|[东西]经|[南北]纬)["\']?\s*[:=：]?\s*'
    # #2465: degrees, minutes and seconds ("北纬39°54′，东经116°24′", "lat 39°54'27\"").
    r'[+-]?\d{1,3}(?:\.\d+)?\s*[°度]?(?:\s*\d{1,2}(?:\.\d+)?\s*[′\'’分](?:\s*\d{1,2}(?:\.\d+)?\s*(?:[″"”秒]|\'\'))?)?'
    r'(?:\s*[NSEW](?![A-Za-z]))?(?:\s*[,，;；]\s*|\s+)["\']?'
    r'(?:\b(?:lat(?:itude)?|lon(?:gitude)?|lng)\b|纬度|经度|[东西]经|[南北]纬)["\']?\s*[:=：]?\s*'
    r'[+-]?\d{1,3}(?:\.\d+)?', re.I)
# #2465: also in full-width letters (ＵＮＫＮＯＷＮ).
_UNKNOWN_LABEL = re.compile(r'(?<![A-Za-z0-9_Ａ-Ｚａ-ｚ０-９＿])(?:UNKNOWN|ＵＮＫＮＯＷＮ)(?![A-Za-z0-9_Ａ-Ｚａ-ｚ０-９＿])')
_SUPPLIER_HOST = r'(?:restapi\.amap\.com|dashscope(?:-intl)?\.aliyuncs\.com|api-beta\.go2china\.space)'
# #2465: invisible characters a model may put between a host and its path or inside a word.
# #2727 review: the whole class of format and joiner characters, bidi marks and variation selectors.
_INVISIBLE = ('\u00ad\u034f\u061c\u180b-\u180f\u200b-\u200f\u202a-\u202e\u2060-\u2064\u2066-\u206f'
              '\ufe00-\ufe0f\ufeff')
_TECHNICAL_ADDRESS = re.compile(
    r'(?:https?://)?' + _SUPPLIER_HOST +
    # #2465: a full-width port, and a path after invisible characters, a backslash or an encoded slash.
    # A full-width colon is a port only when no Chinese follows ("restapi.amap.com：12月" keeps 12月).
    r'(?::[0-9０-９]{1,5}|：[0-9０-９]{1,5}(?![0-9０-９\u4e00-\u9fff]))?(?:[' + _INVISIBLE + r']*(?:[/?#／\\＼]|%2[Ff])[^\s，。；！、）】<>\"\'\)\]]*)?', re.I)
_INVISIBLE_CHARS = re.compile('[' + _INVISIBLE + ']')
# Hyphen look-alikes (U+2010–U+2015, minus, small and full-width hyphen-minus) read as "-" for the checks only.
_HYPHENS = re.compile('[\u2010-\u2015\u2212\ufe58\ufe63\uff0d]')
# #2461: a port followed by a decimal ("space:44339.9042,116.4074") may have swallowed the first digits of a coordinate.
_PORT_BEFORE_DECIMAL = re.compile(_SUPPLIER_HOST + r':[0-9]+\.[0-9]', re.I)
_MEMORY_CLAIM_EN = re.compile(
    r"\bI(?: have|['’]ve) (?:noted(?: down)?|(?:saved|remembered)(?= (?:your |this )?preference))\b"
    r"|\bI(?: will|['’]ll) remember\b", re.I)
_MEMORY_CLAIM_ZH = re.compile(r'(?:我(?:已经|已)?(?:为你)?(?:记住了|记下了|保存了)|(?:已经|已)为你记住)')
# #1976: a sentence that tells the traveler to tap Remember (or any button) to save a trip names a button the
# answer does not have. The prompt no longer asks for it; this drops the sentence if a model still writes it.
_SAVE_BUTTON_ZH = re.compile(r'(?:点(?:击|一下|按)?|按(?:下)?|轻点)\s*[「『"“\'‘]?\s*(?:记住|保存|Remember)\s*[」』"”\'’]?[^。！？\n]{0,24}(?:保存|存到|存入|加入|行程)'
                             r'|(?:保存|存到|存入|加入)[^。！？\n]{0,12}(?:点(?:击|一下)?|按)\s*[「『"“\'‘]?\s*(?:记住|Remember)')
_SAVE_BUTTON_EN = re.compile(r'\b(?:tap|press|click|hit|select)\s+(?:the\s+)?[“"\'‘]?\s*(?:Remember|Save)\b[^.!?\n]{0,40}\b(?:save|saved|saving|trips?|itinerary)\b'
                             r'|\b(?:to save|save (?:it|this|the (?:trip|plan|itinerary)))\b[^.!?\n]{0,30}\b(?:tap|press|click)\s+(?:the\s+)?[“"\'‘]?\s*Remember\b', re.I)
_SENTENCE_END = re.compile(r'(?<=[。！？!?\n])|(?<=\.)(?=\s)')
# #2626 A (CJ_LIO_MEMORY_STATUS): an answer is written before any suggestion exists, so a sentence saying Lio just saved
# this turn's preference into the traveler's preferences or memory is never true. Only that first-person (or "for you")
# action with a preferences/memory destination is replaced, once, by a fixed sentence (C1: the Remember button speaks for
# itself). A readback ("your vegetarian preference has been saved", "素食偏好已经保存了", "No preferences are saved yet"),
# a negation, and a plan that says which saved preference shaped it are kept (Opus review of #2626).
_MEMORY_PLACE_EN = r"(?:your\s+)?(?:saved\s+)?(?:preferences?|memory|memories|profile)\b"
_SAVE_ACTION_EN = (r"\bI(?:'ve| have)\s+(?:just\s+|now\s+)?(?:saved|added|stored|recorded|noted)\b"
                   r"[^.,;:!?\n]{0,40}?")   # never across a comma: "I've added two parks, true to your preferences" is a plan
_JUST_SAVED_EN = re.compile(
    _SAVE_ACTION_EN + r"(?<!according )(?<!thanks )(?<!due )(?<!true )(?<!nod )\b(?:to|in|into|among)\s+" + _MEMORY_PLACE_EN +
    r"|" + _SAVE_ACTION_EN + r"\bas\s+(?:a\s+|your\s+)?(?:saved\s+)?preference\b(?=\s*(?:[.,;:!?\n]|$))"
    r"|\b(?:is|are)\s+now\s+(?:saved\s+)?(?:on|in|among)\s+your\s+" + _MEMORY_PLACE_EN, re.I)
# Both Chinese forms need a direction (到/进/入/在) right after the verb, and nothing between it and 偏好/记忆 crosses a
# comma, so "给你加了一个公园，正合你的偏好" and "我把故宫加在第一天，偏好里……" (plans) and readbacks are kept (Opus review).
_JUST_SAVED_ZH = re.compile(
    r'(?:帮你|为你|给你)(?:保存|存|记|添加|加)(?:到|进|入|在)了?(?:你的)?[^。！？，,；;：:\n]{0,4}?(?:偏好|记忆)'
    r'|我(?:(?:已经|已|刚刚?)(?:把[^。！？，,；;：:\n]{1,20}?)?|把[^。！？，,；;：:\n]{1,20}?)(?:保存|存|记|添加|加)(?:到|进|入|在)了?'
    r'(?:你的)?[^。！？，,；;：:\n]{0,4}?(?:偏好|记忆)')
# #3079: a direct update claim after a memory command yielded to the safety lead.
# Match only the whole sentence, so a readback, a question or a trip edit stays intact.
_UPDATED_ZH = re.compile(r'\s*(?:我(?:已经|已|刚刚?)(?:为你|帮你|给你)?更新了?|(?:已经|已)(?:为你|帮你|给你)更新了?'
                         r'|我(?:为你|帮你|给你)?更新了|(?:已经|已)更新了?(?=你的))(?:你的)?(?:记忆|偏好)了?[。！!.]?\s*')
_UPDATED_EN = re.compile(r"\s*I(?:'ve| have)? (?:just |now )?updated your (?:memory|preferences?)[.!]?\s*", re.I)
_NEGATED_EN = re.compile(r"\b(?:not|no|nothing|never|can't|cannot|won't)\b|n't\b", re.I)
_NEGATED_ZH = re.compile(r'没|未|不会|不能|无法|并不')
FOLLOW_THIS_TURN = ('这次对话我会照这个来。', "I'll go with that in this chat.")


# #3325: limit the rewrite to an affirmative statement about preferences.
# A card can confirm an itinerary. "It" needs a whole memory request as context.
_CARD_PREFIX = r"\s*(?:(?:Got it|OK)[,.!]\s*)?(?:the|your) trip card (?:will |can )?confirm(?:s)? "
_CARD_END = r"(?:,?\s+so you can (?:check|see|view) it there)?[.!]?\s*"
_CARD_END_ZH = r"(?:[，,]你可以在那里查看)?[。！!]?\s*"
_CARD_PREFERENCE = re.compile(
    _CARD_PREFIX +
    r"(?:(?:once|when|that|whether) )?(?:this|that|your|the) (?:preference|preferences)"
    r" (?:is|are|was|were|has been|have been) saved" + _CARD_END +
    r"|\s*I (?:can't|cannot) (?:store|save) preferences(?: myself)?[;,] (?:the app|it) (?:keeps|saves|stores) them "
    r"(?:once|when) (?:the|your) trip card confirms a saved plan(?: or change)?[.!]?\s*"
    r"|\s*(?:好的，)?(?:你的)?行程卡(?:片)?(?:会|将)?(?:确认(?:这条|这个|你的|该)?偏好(?:是否)?(?:已|已经)?(?:保存|存好)"
    r"|在(?:这条|这个|你的|该)?偏好保存后确认)" + _CARD_END_ZH, re.I)
_CARD_PRONOUN = re.compile(
    _CARD_PREFIX + r"(?:once|when|that) (?:it|that)(?:'s(?: been)?| is| has been) saved" + _CARD_END +
    r"|\s*(?:好的，)?(?:你的)?行程卡(?:片)?(?:会|将)?确认(?:这条|它)(?:是否)?(?:已|已经)?保存" + _CARD_END_ZH, re.I)


# A quoted passage can span several sentences. Mask only for the new card
# check; the original save, safety and internal-data checks still see every byte.
_CARD_QUOTE = re.compile(r'“[^“”]*”|「[^「」]*」|『[^『』]*』|"[^"]*"|`[^`]*`'
                         r"|(?<!\w)['‘](?:[^'‘’]|(?<=\w)['’](?=\w))*['’](?!\w)")
_CARD_ECHO = re.compile(r'翻译|复述|引用|原话|\b(?:translate|repeat|quote|verbatim)\b', re.I)
_CARD_TRANSLATION = re.compile(
    r'翻译|翻成|译成|译为|用(?:中文|英文|英语|汉语)怎么说'
    r'|\b(?:translate|translation of|how (?:do|would) (?:I|you) say)\b', re.I)


def _card_claims(text, parts, question, trip_evidence):
    if '行程卡' not in text and 'trip card' not in text.lower():
        return set()
    visible = _CARD_QUOTE.sub(lambda m: '#' * len(m[0]), text)
    echo = question.casefold() if question and _CARD_ECHO.search(question) else ''
    # A translated sentence need not repeat the source verbatim. Do not
    # exempt unrelated claims just because the traveler also asked for a translation.
    source = question.casefold() if question and _CARD_TRANSLATION.search(question) else ''
    claims, pronouns = set(), set()
    start = 0
    for i, part in enumerate(parts):
        end = start + len(part)
        statement = visible[start:end].replace('’', "'")
        start = end
        if echo and part.strip().rstrip('。.！!').casefold() in echo:
            continue
        if _CARD_PREFERENCE.fullmatch(statement):
            if (('行程卡' in statement and 'trip card' in source and 'preference' in source)
                    or ('trip card' in statement.lower() and '行程卡' in source and '偏好' in source)):
                continue
            claims.add(i)
        elif question and not trip_evidence and _CARD_PRONOUN.fullmatch(statement):
            pronouns.add(i)
    if pronouns:
        from .lio_memory_commands import classify
        command = classify(question)
        if command is not None and command.kind == 'remember':
            claims.update(pronouns)
    return claims


def _replace_just_saved(text, chinese, question, trip_evidence):
    parts = _SENTENCE_END.split(text)
    def claim(part):
        english = part.replace('’', "'")
        return bool(_UPDATED_ZH.fullmatch(part) or _UPDATED_EN.fullmatch(english)
                    or (_JUST_SAVED_ZH.search(part) and not _NEGATED_ZH.search(part))
                    or (_JUST_SAVED_EN.search(english) and not _NEGATED_EN.search(english)))
    claims = _card_claims(text, parts, question, trip_evidence)
    claims.update(i for i, part in enumerate(parts) if claim(part))
    if not claims:
        return text   # nothing to replace: the bytes stay exactly as written
    kept, replaced = [], False
    for i, part in enumerate(parts):
        if i not in claims:
            kept.append(part)
        elif not replaced:
            lead = part[:len(part) - len(part.lstrip())]
            tail = part[len(part.rstrip()):]
            kept.append(lead + FOLLOW_THIS_TURN[0 if chinese else 1] + tail)
            replaced = True
    return ''.join(kept).strip()


def _drop_save_button_sentences(text):
    parts = _SENTENCE_END.split(text)
    kept = [part for part in parts if not (_SAVE_BUTTON_ZH.search(part) or _SAVE_BUTTON_EN.search(part))]
    if len(kept) == len(parts):
        return text   # nothing to drop: the bytes, trailing blanks included, stay exactly as written
    result = ''.join(kept).strip()
    return result if result else text


def _shows_internal(text):
    return bool(_INTERNAL_ANSWER.search(text) or _LABELLED_COORDINATES.search(text)
                or any((abs(float(x)) <= 90 and abs(float(y)) <= 180)
                       or (abs(float(x)) <= 180 and abs(float(y)) <= 90)
                       for x, y in _COORDINATE_PAIR.findall(text)))


def _hides_internal(text):
    # #1483: a supplier host glued to an internal token ("restapi.amap.comrun_id") hid the token from the word
    # boundary checks, so every host is also cut out as a word break. #2461: the same checks run on the NFKC form,
    # where full-width letters and digits read as ASCII ("ｒｕｎ＿ｉｄ"); a host that only the NFKC form shows
    # ("restapi．amap．com") is never rewritten, so it is held back; so is a port that may have swallowed the start of a
    # coordinate. (Full-width punctuation such as "，" also reads as ASCII there, so addresses are not compared whole.)
    # #2465: also checked with invisible characters removed and hyphen look-alikes read as "-" (run\u200b_id, a UUID
    # written with U+2011), and, for supplier hosts only, with "。" read as a dot (restapi。amap。com). The shown text
    # itself is never changed by these forms.
    folded = unicodedata.normalize('NFKC', text)
    plain = _plain(folded)
    rest = _TECHNICAL_ADDRESS.sub(' ', text)   # what the rewrite leaves; a host only a checked form shows is held back
    return (any(_shows_internal(form) or _shows_internal(_TECHNICAL_ADDRESS.sub(' ', form))
                or _PORT_BEFORE_DECIMAL.search(form) for form in (text, folded, plain))
            or _TECHNICAL_ADDRESS.search(unicodedata.normalize('NFKC', rest)) is not None
            or _TECHNICAL_ADDRESS.search(_plain(unicodedata.normalize('NFKC', rest)).replace('。', '.')) is not None)


def _plain(text):
    return _HYPHENS.sub('-', _INVISIBLE_CHARS.sub('', text))


def display_answer(text, locale, *, question=None, trip_evidence=False):
    # Checked before any rewrite and once more on the text that would be shown (#1483).
    if _hides_internal(text):
        return None
    chinese = locale == 'zh'
    text = _TECHNICAL_ADDRESS.sub('服务方' if chinese else 'the service provider', text)
    text = _UNKNOWN_LABEL.sub('暂未确认' if chinese else 'not yet verified', text)
    text = _MEMORY_CLAIM_ZH.sub('我了解了', text)
    text = _MEMORY_CLAIM_EN.sub('I understand', text)
    text = _drop_save_button_sentences(text)
    from .lio_plan_memory import status_enabled
    if status_enabled():
        text = _replace_just_saved(text, chinese, question, trip_evidence)
    text = text.replace('查询', '查看').replace('核实', '确认')
    return None if _hides_internal(text) else text


@dataclass(frozen=True)
class LioOriginal:
    locale: str
    question_day: date | None
    protocol: str = LIO_VERSION
    muted_reminder_kinds: tuple = ()  # reminder kinds the traveler had turned off when they sent it (#2852)


def _muted(database, binding):
    from .lio_muted_reminders import read
    return read(database, binding)


def _origin_row(database,binding):
    with database.connect(binding.scope) as connection:
        row = connection.execute(
            'SELECT demo_dialogue_locale,demo_question_day,lio_wire_protocol FROM cj_message_receipt WHERE scope=%s AND '
            'conversation_id=%s AND generation=%s AND message_id=%s AND run_id=%s AND '
            'demo_dialogue_protocol=%s',
            (binding.scope, binding.conversation_id, binding.generation, binding.message_id,
             binding.run_id, LIO_VERSION)).fetchone()
    return row


def original_for(database, binding):
    row=_origin_row(database,binding)
    if row is None:
        return None
    if row[2] is not None:
        raise Unavailable('newer Lio original requires its selected calendar worker')
    return LioOriginal(row[0], row[1], muted_reminder_kinds=_muted(database, binding))


def calendar_original_for(database, binding):
    row=_origin_row(database,binding)
    if row is None:
        return None
    if row[2] not in (None, LIO_VERSION_V3):
        raise Unavailable('original Lio capability unavailable')
    return LioOriginal(row[0], row[1], LIO_VERSION if row[2] is None else row[2], _muted(database, binding))


def exploration_original_for(database,binding):
    row=_origin_row(database,binding)
    if row is None:return None
    if row[2]!=LIO_VERSION_V4:
        raise Unavailable('exploration worker requires an actual Lio4 original')
    return LioOriginal(row[0],row[1],LIO_VERSION_V4,_muted(database,binding))


def selected_lio_original_for(database,binding):
    """Only the explicitly upgraded national factory installs this selector."""
    row=_origin_row(database,binding)
    if row is None:return None
    if row[2] not in (None,LIO_VERSION_V3,LIO_VERSION_V4):
        raise Unavailable('original Lio capability unavailable')
    return LioOriginal(row[0],row[1],LIO_VERSION if row[2] is None else row[2],_muted(database,binding))
