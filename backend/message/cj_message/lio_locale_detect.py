"""Multi-script locale detection across all 7 supported locales."""
import re
import unicodedata

from .lio_context import _CHINESE_QUESTION_WORD, _HAN_TEXT


_CYRILLIC_TEXT = re.compile(r'[\u0400-\u04ff\u0500-\u052f]')
_HANGUL_TEXT = re.compile(r'[\u1100-\u11ff\u3130-\u318f\ua960-\ua97f\uac00-\ud7af\ud7b0-\ud7ff]')
_KANA_CORE = r'\u3041-\u3096\u309d-\u309f\u30a1-\u30fa\u30fd-\u30ff\u31f0-\u31ff'
_KANA_TEXT = re.compile(rf'[{_KANA_CORE}]|(?<=[{_KANA_CORE}])\u30fc|\u30fc(?=[{_KANA_CORE}])')
_DETECT_LATIN_TEXT = re.compile(r'[A-Za-z\u00c0-\u024f\u1e00-\u1eff]')
_ZH_ONLY_QUESTION = re.compile(r'请问|怎么|怎样|如何|哪里|哪儿|多久|能否|是否|吗|呢|什么|哪个|哪些|你好|谢谢')

_CYRILLIC_WORDS = re.compile(r'[\u0400-\u04ff\u0500-\u052f]+(?:-[\u0400-\u04ff\u0500-\u052f]+)*')
_HANGUL_WORDS = re.compile(r'[\u1100-\u11ff\u3130-\u318f\ua960-\ua97f\uac00-\ud7af\ud7b0-\ud7ff]+')
_KANA_WORDS = re.compile(rf'\u30fc*[{_KANA_CORE}](?:[{_KANA_CORE}]|\u30fc)*')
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

_DE_STRONG_WORDS = re.compile(
    r'\b(?:hallo|guten|danke|bitte|wie|wo|wann|warum|welche|welcher|welches|können|kann|möchte|'
    r'brauche|hilfe|reise|reiseplan|flughafen|bahnhof|u-bahn|bezahlen|karte|bargeld|essen|speisekarte|'
    r'wetter|morgen|heute|nicht|ich|wir|sie|mein|meine|unser|unsere|nach|von|mit|für|über|oder|aber|'
    r'auch|sehr|hier|dort|gibt|haben|sind|ist|zum|zur|beim|vom|ins|ans|bitte|entschuldigung|tschüss)\b'
)
_DE_WEAK_WORDS = re.compile(r'\b(?:der|die|das|ein|eine|einen|einem|einer|und|zu|im|am|auf|aus|bei|bis)\b')
_DE_DIACRITICS = re.compile(r'[äöüß]')


def _latin_scores(lowered):
    text = lowered.replace('’', "'")
    es_strong = len(_ES_PUNCT.findall(text)) * 3 + len(_ES_STRONG_WORDS.findall(text)) * 2
    es_total = es_strong + len(_ES_WEAK_WORDS.findall(text)) + min(2, len(_ES_DIACRITICS.findall(text)))

    fr_strong = len(_FR_CONTRACTIONS.findall(text)) * 2 + len(_FR_STRONG_WORDS.findall(text)) * 2
    fr_total = fr_strong + len(_FR_WEAK_WORDS.findall(text)) + min(2, len(_FR_DIACRITICS.findall(text)))

    de_strong = len(_DE_STRONG_WORDS.findall(text)) * 2
    de_total = de_strong + len(_DE_WEAK_WORDS.findall(text)) + min(2, len(_DE_DIACRITICS.findall(text)))

    en_strong = len(_EN_STRONG_WORDS.findall(text)) * 2
    en_total = en_strong + len(_EN_WEAK_WORDS.findall(text))
    return {
        'en': (en_strong, en_total),
        'fr': (fr_strong, fr_total),
        'es': (es_strong, es_total),
        'de': (de_strong, de_total),
    }


def _detect_latin(normalized, preferred, allowed, default_locale):
    scores = _latin_scores(normalized.lower())
    base = preferred if preferred in ('en', 'fr', 'es', 'de') and preferred in allowed else default_locale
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
            override = strong >= 4 or total >= 3 or (total >= 1 and lat_count >= han_count * 2)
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
        and not _ZH_ONLY_QUESTION.search(normalized)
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
            + (2 if raw_preferred in ('en', 'fr', 'es', 'de') else 0)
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
