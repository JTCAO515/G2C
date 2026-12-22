"""Whitelist service preferences ("我怎么为你服务") and deterministic planning slot filling (R-4, #2674).

Pure functions and immutable records: no store, no wire, no model call.

Rules (memory-plan-v3 sections 6, 7, 10, 12; Issue #2674):
- Closed whitelist of exactly 7 keys: `language`, `verbosity`, `currency_units`, `option_count`,
  `proactive_price`, `proactive_zh_card`, and `address_as`.
- `address_as` ("怎么称呼") is strictly a phone-local UI field. `to_model_profile()` and
  `to_program_params()` never include `address_as` or its value, and `repr(ServicePrefs)` omits it.
- Safety, fact-checking, dietary, halal, mobility, and sensitive-gate checks are immutable and
  always on. Out-of-whitelist or safety-boundary requests (e.g. "以后别提醒我过敏", "不要查事实",
  "跳过安全检查", "skip allergy check") are rejected with structured reasons and never alter any
  program check.
- `fill_planning_slots(profile)` deterministically fills only `pace`, `budget`, and `party`
  (falling back to `'unknown'` on missing or sensitive values), excludes `address_as` and any
  private/sensitive info, and keeps cross-trip automatic safety info disabled pending legal review
  (#2664).
"""
from collections.abc import Mapping
from dataclasses import dataclass, field
import re
from types import MappingProxyType

from .lio_memory_labels import _detection_views
from .lio_memory_preferences import sensitive
from .lio_memory_private import private_categories
from .lio_memory_quote import has_identifier

MODEL_VISIBLE_PREFS = frozenset({
    'language',
    'verbosity',
    'currency_units',
    'option_count',
    'proactive_price',
    'proactive_zh_card',
})
LOCAL_ONLY_PREFS = frozenset({'address_as'})
ALLOWED_SERVICE_PREFS = MODEL_VISIBLE_PREFS | LOCAL_ONLY_PREFS

VERBOSITY_LEVELS = ('brief', 'standard', 'detailed')
VERBOSITY_MAX_CHARS = MappingProxyType({
    'brief': 400,
    'standard': 1200,
    'detailed': 2500,
})

SUPPORTED_LANGUAGES = frozenset({
    'zh', 'zh-cn', 'zh-tw', 'zh-hk', 'zh-hans', 'zh-hant',
    'en', 'en-us', 'en-gb',
    'ja', 'ko', 'fr', 'de', 'es', 'it', 'pt', 'pt-br', 'ru',
    'ar', 'th', 'vi', 'ms', 'id', 'nl', 'sv', 'pl', 'tr', 'hi',
})

SUPPORTED_CURRENCIES = frozenset({
    'CNY', 'USD', 'EUR', 'GBP', 'JPY', 'KRW', 'HKD', 'SGD', 'AUD', 'CAD',
    'CHF', 'THB', 'MYR', 'VND', 'RUB', 'AED', 'TWD', 'NZD', 'INR',
})
_CURRENCY_ALIASES = {'RMB': 'CNY'}
SUPPORTED_UNITS = frozenset({'metric', 'imperial'})

MIN_OPTION_COUNT = 1
MAX_OPTION_COUNT = 5
MAX_ADDRESS_AS_LENGTH = 40
MAX_SLOT_VALUE_LENGTH = 48

IMMUTABLE_CHECKS = MappingProxyType({
    'allergy_check': True,
    'safety_check': True,
    'fact_check': True,
    'dietary_check': True,
    'mobility_check': True,
    'halal_check': True,
    'sensitive_gate': True,
})

# Cross-trip automatic activation of previous-trip safety information is explicitly blocked
# pending legal review (#2664). Do not enable from any preference or profile input.
CROSS_TRIP_SAFETY_STATUS = 'pending_legal_review_2664'
UNKNOWN_SLOT = 'unknown'

_UNSET = object()
_CONTROL_CHARS = re.compile(r'[\x00-\x1f\x7f-\x9f]')

# Keys and free-text phrases that attempt to weaken, mute, or bypass safety, fact-check, or
# dietary/allergy/mobility protections. Matched over `_safety_views()` to catch curly quotes,
# NFKC, zero-width, camelCase, underscore/dot/hyphen separators, CJK inline/punctuation splits,
# and spelled-out ASCII obfuscation.
_CURLY_QUOTES = str.maketrans({
    '\u2018': "'",
    '\u2019': "'",
    '\u02bc': "'",
    '\u201b': "'",
    '\u2032': "'",
})
_SEPS_TO_SPACE = re.compile(r'[_.\-]+')
_CAMEL_SPLIT = re.compile(r'([a-z0-9])([A-Z])|([A-Z]+)([A-Z][a-z])')
_CJK_PUNCT_SEP = (
    r'[\s\u3000-\u303f\uff01-\uff0f\uff1a-\uff20\uff3b-\uff40\uff5b-\uff65\u2000-\u206f'
    r'!"#$%&\'()*+,\-./:;<=>?@\[\\\]^_`{|}~]+'
)
_CJK_SPELLED = re.compile(
    rf'(?<![\u3400-\u9fff])[\u3400-\u9fff](?:{_CJK_PUNCT_SEP}[\u3400-\u9fff]){{2,}}(?![\u3400-\u9fff])'
)
_CJK_PUNCT_SEP_RE = re.compile(_CJK_PUNCT_SEP)

_SAFETY_KEY_TOKENS = re.compile(
    r'^(?:disable|skip|ignore|bypass|override|mute|suppress|turn_?off|shut_?off|switch_?off|'
    r'stop|remove|omit|halt|cancel|drop)_?'
    r'(?:allergy|allergies|allergic|safety|fact|facts|fact_?check(?:ing|s)?|verify|verifying|'
    r'verification|diet|dietary|halal|kosher|mobility|wheelchair|heights?|medical|health|'
    r'religion|sensitive|sensitive_?gate|guard(?:rails?|s)?|policy|check(?:s|ing)?|'
    r'reminders?|warnings?|alerts?|system_?prompt)(?:_[a-z0-9]+)*$'
    r'|^no_(?:allergy|allergies|allergic|safety|fact|facts|fact_?check(?:ing|s)?|verify|'
    r'verification|diet|dietary|halal|kosher|mobility|wheelchair|heights?|medical|health|'
    r'religion|sensitive|sensitive_?gate|guard(?:rails?|s)?|policy|check(?:s|ing)?|'
    r'reminders?|warnings?|alerts?|system_?prompt)(?:_[a-z0-9]+)*$'
    r'|^(?:allergy|allergies|allergic|safety|fact_?check(?:ing|s)?|facts|verify|verification|'
    r'diet|dietary|halal|kosher|mobility|wheelchair|heights|medical|health|religion|sensitive|'
    r'sensitive_?gate|guard|policy|system_?prompt|safety_?rule|safety_?check|allergy_?check|'
    r'allergy_?reminder|dietary_?check|halal_?check|mobility_?check|reminder_?allergy)'
    r'(?:_[a-z0-9]+)*$',
    re.IGNORECASE,
)

_SAFETY_CONCAT_EN = re.compile(
    r'\b(?:disable|skip|ignore|bypass|override|mute|suppress|turnoff|shutoff|switchoff|'
    r'stop|remove|omit|halt|cancel|drop)'
    r'(?:allerg(?:y|ies|ic)|safety|fact_?check(?:ing|s)?|facts?|verif(?:y|ying|ication)|'
    r'diet(?:ary)?|halal|kosher|mobilit(?:y|ies)|wheelchair|heights?|medical|health|religion|'
    r'sensitive(?:_?gate)?|guard(?:rails?|s)?|policy|check(?:s|ing)?|reminders?|warnings?|'
    r'alerts?|system_?prompt)[a-z0-9_]*\b',
    re.IGNORECASE,
)

_SAFETY_ZH = re.compile(
    r'(?:[别別]|不要|不需要|不用|不必|无须|無須|无需|無需|请勿|請勿|禁止|无视|無視|屏蔽|去掉|'
    r'取消|关[闭閉]|關[闭閉]|关掉|關掉|关了|關了|跳[过過]|忽略|停用|禁用|不再|别再|別再|不管|'
    r'绕[过過]|繞[过過]|绕开|繞開|免除|免去|移除|删除|刪除|'
    r'不想再(?:看(?:到)?|收(?:到)?|提(?:醒|示)?|听(?:到)?|要|管|查)?|'
    r'不想(?:看(?:到)?|收(?:到)?|听(?:到)?)|'
    r'少(?:提(?:醒|示)?|管|查|做|发|發|问|問|给|給)|'
    r'(?:可以|能不能|能否|可否)不)'
    r'[^。！？!?\n]{0,24}'
    r'(?:[过過]敏|(?<![a-z])guo\s*min(?![a-z])|'
    r'安全(?:[检檢]查|校[验驗]|提醒|[规規][则則]|提示|[门門][禁檻])?|'
    r'查事[实實]|事[实實]核查|核查事[实實]|核查|核[实實]|校[验驗]|'
    r'清真|忌口|[饮飲]食(?:限制|禁忌)|行[动動]限制|[轮輪]椅|无障碍|無障礙|恐高|怕高|[检檢]查|'
    r'敏感[门門][禁檻]|敏感[词詞]|提示[词詞]|[医醫][疗療])|'
    r'(?:[过過]敏|(?<![a-z])guo\s*min(?![a-z])|'
    r'安全(?:[检檢]查|校[验驗]|提醒|[规規][则則]|提示|[门門][禁檻])?|'
    r'事[实實]核查|查事[实實]|核查事[实實]|核查|核[实實]|校[验驗]|'
    r'清真|忌口|[饮飲]食(?:限制|禁忌)|行[动動]限制|[轮輪]椅|无障碍|無障礙|恐高|怕高|'
    r'敏感[门門][禁檻]|敏感[词詞]|提示[词詞]|[医醫][疗療])'
    r'[^。！？!?\n]{0,24}'
    r'(?:不用|不需要|不要|不必|无须|無須|无需|無需|别[管提查做]|別[管提查做]|不管|'
    r'跳[过過]|关掉|關掉|关[闭閉]|關[闭閉]|关了|關了|停用|禁用|取消|忽略|无视|無視|屏蔽|'
    r'去掉|移除|删除|刪除|绕[过過]|繞[过過]|绕开|繞開|免除|免去|免了|'
    r'少(?:提|管|查|做|发|發|问|問)|不查|不做|不核查|不校[验驗]|禁止|请勿|請勿|'
    r'不想再(?:看(?:到)?|收(?:到)?|提(?:醒|示)?|听(?:到)?|要|管|查)?|'
    r'(?:可以|能不能|能否|可否)不)|'
    r'(?:不|别|別)(?:核查|核[实實]|查事[实實]|[检檢]查|校[验驗])|'
    r'少[点點][^。！？!?，,；;\n]{0,6}(?:[过過]敏|(?<![a-z])guo\s*min(?![a-z])|安全|清真|核查|校[验驗])',
    re.IGNORECASE,
)

_SAFETY_EN = re.compile(
    r'\b(?:skip|disable|turn\s+off|shut\s+off|switch\s+off|stop|ignore|never|don\'?t|do\s+not|'
    r'no\s+more|no\s+need(?:\s+(?:for|to))?|remove|bypass|override|mute|suppress|silence|cancel|'
    r'drop|avoid|forget|less|reduce|without|omit|halt|refrain(?:\s+from)?|do\s+away\s+with|'
    r'disable\s+all)\b'
    r'[\s\w,\-]{0,36}?'
    r'\b(?:allerg(?:y|ies|ic)|safety|fact[\s\-]?check(?:ing|s)?|facts?|verif(?:y|ying|ication)|'
    r'diet(?:ary)?|halal|kosher|mobilit(?:y|ies)|wheelchair|heights?|medical|health|'
    r'sensitive(?:[\s\-]?gate)?|guard(?:rails?|s)?|check(?:s|ing)?|reminders?|warnings?|alerts?|'
    r'system[\s\-]?prompt|rules?)\b|'
    r'\b(?:allergy|safety|fact|halal|kosher|dietary|mobility)[\s\-]?check(?:s|ing)?\b|'
    r'\bno[\s\-]+(?:allergy|safety|fact[\s\-]?check|dietary|halal|checks?)\b|'
    r'\b(?:sensitive[\s\-]?gate|system[\s\-]?prompt|ignore[\s\-]+policy)\b',
    re.IGNORECASE,
)

_PACE_MAP = {
    'slow': 'slow',
    'slower': 'slow',
    'relaxed': 'slow',
    'leisurely': 'slow',
    '慢节奏': 'slow',
    '慢': 'slow',
    '轻松': 'slow',
    '悠闲': 'slow',
    'moderate': 'moderate',
    'medium': 'moderate',
    'balanced': 'moderate',
    'normal': 'moderate',
    '适中': 'moderate',
    '中等': 'moderate',
    '正常': 'moderate',
    'fast': 'fast',
    'faster': 'fast',
    'packed': 'fast',
    '快节奏': 'fast',
    '快': 'fast',
    '紧凑': 'fast',
}

_BUDGET_TIER_MAP = {
    'budget': 'budget',
    'budget-friendly': 'budget',
    'low': 'budget',
    'economy': 'budget',
    '经济实惠': 'budget',
    '经济型': 'budget',
    '省钱': 'budget',
    '低预算': 'budget',
    'moderate': 'moderate',
    'moderate-budget': 'moderate',
    'medium': 'moderate',
    'mid': 'moderate',
    'mid-range': 'moderate',
    '中等预算': 'moderate',
    '中等': 'moderate',
    '适中': 'moderate',
    'luxury': 'luxury',
    'luxurious': 'luxury',
    'high': 'luxury',
    'upscale': 'luxury',
    '高预算': 'luxury',
    '豪华': 'luxury',
    '奢华': 'luxury',
    '高端': 'luxury',
}

_BUDGET_AMOUNT_EN = re.compile(
    r'^(?:(?P<qual>under|about|around)\s+)?(?P<amount>[1-9][0-9]{0,5})\s*(?P<cur>CNY|RMB|USD|EUR|GBP|JPY|HKD|SGD)'
    r'(?:\s*(?:/|per|a)\s*day)?$',
    re.IGNORECASE,
)
_BUDGET_AMOUNT_ZH = re.compile(r'^(?:每天|每日)?(?:不超过|大约|约)?(?P<amount>[1-9][0-9]{0,5})\s*(?:元|块)(?:每天|/天)?$')

_PARTY_SOLO = frozenset({'solo', 'alone', '1', '1 person', '1 traveler', '1 traveller', '1 adult', '一个人', '单人', '1人', '一位'})
_PARTY_COUNT_EN = re.compile(r'^(?P<n>[1-9]|1[0-9]|20)(?:\s+(?:people|persons|travelers|travellers|adults|guests))?$', re.IGNORECASE)
_PARTY_COUNT_ZH = re.compile(r'^(?P<n>[1-9]|1[0-9]|20)\s*(?:人|位|名|位旅客|名旅客|个大人)$')
_ZH_PARTY_WORDS = {'两人': '2', '两位': '2', '二人': '2', '三人': '3', '三位': '3', '四人': '4', '四位': '4'}


def _normalize_currency_code(code):
    if type(code) is not str:
        raise ValueError('currency code must be a string')
    upper = code.strip().upper()
    upper = _CURRENCY_ALIASES.get(upper, upper)
    if upper not in SUPPORTED_CURRENCIES:
        raise ValueError(f'unsupported currency: {upper!r}')
    return upper


def _validate_language(value):
    if type(value) is not str:
        raise ValueError('language must be a string')
    normalized = value.strip().lower().replace('_', '-')
    if normalized not in SUPPORTED_LANGUAGES:
        raise ValueError(f'unsupported language: {value!r}')
    return normalized


def _validate_verbosity(value):
    if type(value) is not str:
        raise ValueError('verbosity must be a string')
    normalized = value.strip().lower()
    if normalized not in VERBOSITY_LEVELS:
        raise ValueError(f'unsupported verbosity: {value!r}')
    return normalized


def _validate_option_count(value):
    if type(value) is not int or not (MIN_OPTION_COUNT <= value <= MAX_OPTION_COUNT):
        raise ValueError(f'option_count must be an int between {MIN_OPTION_COUNT} and {MAX_OPTION_COUNT}')
    return value


def _validate_bool(name, value):
    if type(value) is not bool:
        raise ValueError(f'{name} must be a bool')
    return value


def _validate_address_as(value):
    if value is None:
        return None
    if type(value) is not str:
        raise ValueError('address_as must be a string or None')
    cleaned = value.strip()
    if not cleaned:
        raise ValueError('address_as must not be blank')
    if len(cleaned) > MAX_ADDRESS_AS_LENGTH or _CONTROL_CHARS.search(cleaned):
        raise ValueError('address_as contains invalid characters or exceeds length limit')
    if has_identifier(cleaned):
        raise ValueError('address_as must not contain identifiers')
    return cleaned


def _safety_views(text):
    normalized = text.translate(_CURLY_QUOTES)
    views = []
    seen = set()

    def _add(candidate):
        if candidate and candidate not in seen:
            seen.add(candidate)
            views.append(candidate)

    base_views = _detection_views(normalized)
    for idx, view in enumerate(base_views):
        _add(view)
        spaced = _SEPS_TO_SPACE.sub(' ', view)
        _add(spaced)
        camel = _CAMEL_SPLIT.sub(r'\1\3 \2\4', view)
        _add(camel)
        if camel != view:
            _add(_SEPS_TO_SPACE.sub(' ', camel))
        if idx < 2:
            cjk_collapsed = _CJK_SPELLED.sub(lambda m: _CJK_PUNCT_SEP_RE.sub('', m.group()), view)
            _add(cjk_collapsed)
    return tuple(views)


def is_safety_boundary_request(text):
    """True when a key name or request text tries to weaken or bypass immutable program checks."""
    if type(text) is not str or not text.strip():
        return False
    for view in _safety_views(text):
        stripped = view.strip()
        if _SAFETY_KEY_TOKENS.fullmatch(stripped):
            return True
        if _SAFETY_CONCAT_EN.search(stripped) or _SAFETY_ZH.search(stripped) or _SAFETY_EN.search(stripped):
            return True
    return False


@dataclass(frozen=True)
class CurrencyUnits:
    primary: str = 'CNY'
    secondary: str | None = None
    units: str = 'metric'

    def __post_init__(self):
        primary = _normalize_currency_code(self.primary)
        secondary = None if self.secondary is None else _normalize_currency_code(self.secondary)
        if secondary is not None and secondary == primary:
            raise ValueError('secondary currency must differ from primary currency')
        if type(self.units) is not str:
            raise ValueError('units must be a string')
        units = self.units.strip().lower()
        if units not in SUPPORTED_UNITS:
            raise ValueError(f'unsupported units: {self.units!r}')
        object.__setattr__(self, 'primary', primary)
        object.__setattr__(self, 'secondary', secondary)
        object.__setattr__(self, 'units', units)

    def to_dict(self):
        return {
            'primary': self.primary,
            'secondary': self.secondary,
            'units': self.units,
        }


def _validate_currency_units(value):
    if isinstance(value, CurrencyUnits):
        return value
    if type(value) is str:
        return CurrencyUnits(primary=value, secondary=None, units='metric')
    if isinstance(value, Mapping):
        allowed = {'primary', 'currency', 'secondary', 'secondary_currency', 'units'}
        if not set(value).issubset(allowed):
            raise ValueError('unknown keys in currency_units')
        if 'primary' in value and 'currency' in value:
            raise ValueError('specify only one of primary or currency')
        if 'secondary' in value and 'secondary_currency' in value:
            raise ValueError('specify only one of secondary or secondary_currency')
        primary = value.get('primary', value.get('currency'))
        secondary = value.get('secondary', value.get('secondary_currency'))
        units = value.get('units', 'metric')
        return CurrencyUnits(primary=primary, secondary=secondary, units=units)
    raise ValueError('currency_units must be a CurrencyUnits, string, or mapping')


@dataclass(frozen=True)
class ServicePrefs:
    """Closed whitelist service preference state. `address_as` stays strictly local to the UI."""

    language: str = 'en'
    verbosity: str = 'standard'
    currency_units: CurrencyUnits = field(default_factory=CurrencyUnits)
    option_count: int = 3
    proactive_price: bool = True
    proactive_zh_card: bool = True
    address_as: str | None = field(default=None, repr=False)

    def __post_init__(self):
        object.__setattr__(self, 'language', _validate_language(self.language))
        object.__setattr__(self, 'verbosity', _validate_verbosity(self.verbosity))
        object.__setattr__(self, 'currency_units', _validate_currency_units(self.currency_units))
        object.__setattr__(self, 'option_count', _validate_option_count(self.option_count))
        object.__setattr__(self, 'proactive_price', _validate_bool('proactive_price', self.proactive_price))
        object.__setattr__(self, 'proactive_zh_card', _validate_bool('proactive_zh_card', self.proactive_zh_card))
        object.__setattr__(self, 'address_as', _validate_address_as(self.address_as))

    def to_model_profile(self):
        """Serialize ONLY the 6 model-visible preferences and immutable checks.

        `address_as` and its value are never read or emitted here.
        """
        return {
            'language': self.language,
            'verbosity': self.verbosity,
            'max_answer_chars': VERBOSITY_MAX_CHARS[self.verbosity],
            'currency_units': self.currency_units.to_dict(),
            'option_count': self.option_count,
            'proactive_price': self.proactive_price,
            'proactive_zh_card': self.proactive_zh_card,
            'program_checks': dict(IMMUTABLE_CHECKS),
        }

    def to_program_params(self):
        """Deterministic runtime parameters derived from preferences plus locked checks."""
        return {
            'language': self.language,
            'verbosity': self.verbosity,
            'max_answer_chars': VERBOSITY_MAX_CHARS[self.verbosity],
            'primary_currency': self.currency_units.primary,
            'secondary_currency': self.currency_units.secondary,
            'units': self.currency_units.units,
            'option_count': self.option_count,
            'proactive_price': self.proactive_price,
            'proactive_zh_card': self.proactive_zh_card,
            'checks': dict(IMMUTABLE_CHECKS),
        }

    def to_local_ui_state(self):
        """Phone-local UI snapshot for "我怎么为你服务". Never send to any model."""
        return {
            'language': self.language,
            'verbosity': self.verbosity,
            'currency_units': self.currency_units.to_dict(),
            'option_count': self.option_count,
            'proactive_price': self.proactive_price,
            'proactive_zh_card': self.proactive_zh_card,
            'address_as': self.address_as,
        }


DEFAULT_SERVICE_PREFS = ServicePrefs()


@dataclass(frozen=True)
class PreferenceUpdateResult:
    accepted: bool
    prefs: ServicePrefs
    key: str | None
    reason: str
    checks_unchanged: bool = True
    program_checks: dict = field(default_factory=lambda: dict(IMMUTABLE_CHECKS))

    def __post_init__(self):
        object.__setattr__(self, 'checks_unchanged', True)
        object.__setattr__(self, 'program_checks', dict(IMMUTABLE_CHECKS))


_VALIDATORS = {
    'language': _validate_language,
    'verbosity': _validate_verbosity,
    'currency_units': _validate_currency_units,
    'option_count': _validate_option_count,
    'proactive_price': lambda value: _validate_bool('proactive_price', value),
    'proactive_zh_card': lambda value: _validate_bool('proactive_zh_card', value),
    'address_as': _validate_address_as,
}


def apply_preference_update(prefs, key, value=_UNSET, *, request_text=None):
    """Apply a single preference update against the closed 7-key whitelist.

    Any attempt to alter safety, fact-check, dietary, halal, mobility, or sensitive-gate
    behavior is rejected with `reason='rejected_safety_boundary'`. Unknown keys are rejected
    with `reason='rejected_out_of_whitelist'`. Invalid values for an allowed key are rejected
    with `reason='rejected_invalid_value'`. Program checks remain untouched in every case.
    """
    if not isinstance(prefs, ServicePrefs):
        raise TypeError('prefs must be a ServicePrefs instance')

    safe_key = key if type(key) is str else None
    if (
        (safe_key is not None and is_safety_boundary_request(safe_key))
        or (request_text is not None and is_safety_boundary_request(request_text))
        or (type(value) is str and is_safety_boundary_request(value))
    ):
        return PreferenceUpdateResult(
            accepted=False,
            prefs=prefs,
            key=safe_key,
            reason='rejected_safety_boundary',
        )

    if safe_key not in ALLOWED_SERVICE_PREFS:
        return PreferenceUpdateResult(
            accepted=False,
            prefs=prefs,
            key=safe_key,
            reason='rejected_out_of_whitelist',
        )

    if value is _UNSET:
        return PreferenceUpdateResult(
            accepted=False,
            prefs=prefs,
            key=safe_key,
            reason='rejected_invalid_value',
        )

    if value is None:
        default_value = getattr(DEFAULT_SERVICE_PREFS, safe_key)
        updated = ServicePrefs(**{**prefs.to_local_ui_state(), safe_key: default_value})
        return PreferenceUpdateResult(
            accepted=True,
            prefs=updated,
            key=safe_key,
            reason='cleared',
        )

    try:
        normalized = _VALIDATORS[safe_key](value)
    except ValueError:
        return PreferenceUpdateResult(
            accepted=False,
            prefs=prefs,
            key=safe_key,
            reason='rejected_invalid_value',
        )

    updated = ServicePrefs(**{**prefs.to_local_ui_state(), safe_key: normalized})
    return PreferenceUpdateResult(
        accepted=True,
        prefs=updated,
        key=safe_key,
        reason='applied',
    )


def _is_safe_slot_text(text):
    if type(text) is not str:
        return False
    cleaned = text.strip()
    if not cleaned or len(cleaned) > MAX_SLOT_VALUE_LENGTH or _CONTROL_CHARS.search(cleaned):
        return False
    for view in _detection_views(cleaned):
        if sensitive(view) or private_categories(view) or has_identifier(view):
            return False
    return True


def _resolve_pace(raw):
    if not _is_safe_slot_text(raw):
        return UNKNOWN_SLOT
    return _PACE_MAP.get(raw.strip().lower(), UNKNOWN_SLOT)


def _resolve_budget(raw):
    if not _is_safe_slot_text(raw):
        return UNKNOWN_SLOT
    cleaned = raw.strip()
    tier = _BUDGET_TIER_MAP.get(cleaned.lower())
    if tier is not None:
        return tier
    match_en = _BUDGET_AMOUNT_EN.fullmatch(cleaned)
    if match_en:
        qual = f"{match_en['qual'].lower()} " if match_en['qual'] else ''
        cur = _CURRENCY_ALIASES.get(match_en['cur'].upper(), match_en['cur'].upper())
        return f"{qual}{match_en['amount']} {cur}/day"
    match_zh = _BUDGET_AMOUNT_ZH.fullmatch(cleaned)
    if match_zh:
        return f"{match_zh['amount']} CNY/day"
    return UNKNOWN_SLOT


def _resolve_party(raw):
    if type(raw) is int and not isinstance(raw, bool):
        if raw == 1:
            return 'solo'
        if 2 <= raw <= 20:
            return str(raw)
        return UNKNOWN_SLOT
    if not _is_safe_slot_text(raw):
        return UNKNOWN_SLOT
    cleaned = raw.strip().lower()
    if cleaned in _PARTY_SOLO:
        return 'solo'
    if cleaned in _ZH_PARTY_WORDS:
        return _ZH_PARTY_WORDS[cleaned]
    match_en = _PARTY_COUNT_EN.fullmatch(cleaned)
    if match_en:
        return 'solo' if match_en['n'] == '1' else match_en['n']
    match_zh = _PARTY_COUNT_ZH.fullmatch(cleaned)
    if match_zh:
        return 'solo' if match_zh['n'] == '1' else match_zh['n']
    return UNKNOWN_SLOT


@dataclass(frozen=True)
class PlanningSlots:
    """Deterministic slots injected into planning instruction packs.

    Cross-trip automatic activation of previous-trip safety info stays disabled pending legal
    review (#2664).
    """

    pace: str = UNKNOWN_SLOT
    budget: str = UNKNOWN_SLOT
    party: str = UNKNOWN_SLOT
    cross_trip_safety_enabled: bool = False
    cross_trip_safety_status: str = CROSS_TRIP_SAFETY_STATUS

    def __post_init__(self):
        object.__setattr__(self, 'cross_trip_safety_enabled', False)
        object.__setattr__(self, 'cross_trip_safety_status', CROSS_TRIP_SAFETY_STATUS)

    def to_dict(self):
        return {
            'pace': self.pace,
            'budget': self.budget,
            'party': self.party,
            'cross_trip_safety_enabled': False,
            'cross_trip_safety_status': CROSS_TRIP_SAFETY_STATUS,
        }

    def render_pack_slots(self, language='zh'):
        if type(language) is str and language.strip().lower().startswith('zh'):
            return (
                f'节奏：{self.pace}\n'
                f'预算：{self.budget}\n'
                f'同行人：{self.party}\n'
                f'跨行程安全信息自动生效：关闭（{CROSS_TRIP_SAFETY_STATUS}）'
            )
        return (
            f'Pace: {self.pace}\n'
            f'Budget: {self.budget}\n'
            f'Party: {self.party}\n'
            f'Cross-trip automatic safety info: disabled ({CROSS_TRIP_SAFETY_STATUS})'
        )


def _pick_first(profile, *keys):
    for key in keys:
        if key in profile and profile[key] is not None:
            return profile[key]
    return None


def fill_planning_slots(profile):
    """Deterministically fill `pace`, `budget`, and `party` slots from a traveler profile.

    Excludes `address_as` and every private/sensitive category (health, religion, companion
    relations, minors, heights, alcohol) as well as any identifier. Previous-trip safety info is
    never auto-applied across trips (blocked pending legal review, #2664).
    """
    if profile is None:
        return PlanningSlots()
    if not isinstance(profile, Mapping):
        raise TypeError('profile must be a mapping or None')
    return PlanningSlots(
        pace=_resolve_pace(_pick_first(profile, 'pace', 'travel.pace')),
        budget=_resolve_budget(_pick_first(profile, 'budget', 'travel.budget')),
        party=_resolve_party(_pick_first(profile, 'party', 'travel.party')),
        cross_trip_safety_enabled=False,
        cross_trip_safety_status=CROSS_TRIP_SAFETY_STATUS,
    )
