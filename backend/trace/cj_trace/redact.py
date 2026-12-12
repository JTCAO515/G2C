"""De-identification applied to every trace value before it is stored (#2646).

Rules (version VERSION; changing a rule bumps it so stored rows say which rules masked them):

1. Private fields by key. A JSON object key naming a private field (KEY_CLASSES: e-mail, phone, ID/passport,
   date of birth, address, health, this-trip private details such as companions) has its whole value replaced
   by "[<class>]", whatever its type.
2. Coordinates. Keys lat/lng/latitude/longitude/lon with a number (or a numeric string) keep 2 decimals (about
   1 km), as do location/coordinates/center/position values that are a pair of numbers; a pair of decimals with 3
   or more places inside text ("lng,lat" or "lat, lng") is rounded the same way. Key names are matched in
   snake_case, camelCase or kebab-case (phoneNumber, date-of-birth).
3. Text, in this order: secrets ("sk-..." keys, bearer tokens) -> [secret]; e-mail -> [email];
   Chinese resident ID (17 digits + digit/X) and passport-shaped tokens (1-2 letters + 6-9 digits),
   and any value after a passport/ID label -> [id]; digit runs of 13-19 digits that pass the Luhn check (bank
   cards) -> [card]; other runs of 8-15 digits (with +, spaces or dashes between) -> [phone] and 16-19 -> [number]
   (longer runs: each space-separated number on its own, else [number]), except calendar dates (2026-12-09,
   20261209) and year/hour ranges (2025-2026, 0900-1730).
4. Sensitive sentences. A sentence (ended by '. ', ; ! ? newline or their full-width forms) that names a health
   matter (allergy, illness, medication, pregnancy, disability ...) becomes [health]. This is deliberately
   broad: public facts such as "wheelchair accessible" or "free for pregnant women" are masked too. A sentence in
   which someone says what they believe ("I am Muslim", "我们是穆斯林") or keeps a religious diet ("only eat halal",
   "keep kosher") becomes [religion]; places such as the Muslim Quarter, a mosque or a cathedral are kept.
   Whole sentences go, not just the word, so a list such as "peanuts, shellfish" after "allergic to" does not
   survive.

Every pattern is bounded, so a hostile or huge value (a megabyte of spaces) costs linear time on the writer
thread. NUL characters are dropped (PostgreSQL jsonb cannot hold them).

Not covered (documented in docs/quality/lio-trace.md): personal names, free-text home or hotel addresses, local
phone numbers shorter than 8 digits, and private details written in words the lists above do not contain.
Numbers inside JSON (not strings) are kept, except under a private or coordinate key.
"""
import json
import re

VERSION = 'lio-trace-redact.1'

KEY_CLASSES = {
    'email': ('email', 'e_mail', 'mail'),
    'phone': ('phone', 'phone_number', 'mobile', 'telephone', 'tel', 'wechat', 'whatsapp'),
    'id': ('passport', 'passport_number', 'passport_no', 'id_number', 'id_card', 'national_id', 'document_number',
           'visa_number', 'card_number', 'bank_card'),
    'birth': ('birthday', 'birth_date', 'date_of_birth', 'dob'),
    'address': ('home_address', 'street_address', 'residential_address'),
    'health': ('health', 'allergy', 'allergies', 'allergens', 'medical', 'medication', 'medications',
               'medical_conditions', 'health_conditions', 'disability', 'mobility', 'pregnancy', 'diet_restrictions',
               'dietary_restrictions', 'safety_critical', 'safety_profile'),
    'trip_private': ('companions', 'companion', 'travel_party', 'child_ages', 'travel_info', 'trip_info',
                     'trip_private', 'private_trip_info'),
}
_KEY_CLASS = {key: label for label, keys in KEY_CLASSES.items() for key in keys}
_COORDINATE_KEYS = frozenset({'lat', 'lng', 'lon', 'latitude', 'longitude'})
_POSITION_KEYS = frozenset({'location', 'coordinates', 'coordinate', 'center', 'position', 'lnglat', 'latlng'})
# Checks of the new chain against the traveler's constraints (lio_harness.verify, #2984): an entry that found
# something says which constraint holds (halal, an allergy, mobility), so the whole entry is masked.
_CONSTRAINT_CHECKS = frozenset({'halal', 'diet_allergy', 'mobility'})

HEALTH_TERMS = (
    '过敏', '哮喘', '糖尿病', '心脏病', '高血压', '低血糖', '癫痫', '怀孕', '孕期', '孕妇', '轮椅', '残疾', '残障',
    '药物', '服药', '吃药', '处方', '病史', '抑郁', '焦虑症', '癌', '透析', '胰岛素', '乳糖不耐', '麸质不耐', '乳糜泻',
    '行动不便', '拐杖', '助听', '失明', '视障', '听障', '晕车药', 'hiv', '艾滋',
    'allerg', 'anaphyla', 'epipen', 'asthma', 'diabet', 'insulin', 'epilep', 'seizure', 'pregnan', 'wheelchair',
    'disabilit', 'disabled', 'medication', 'prescription', 'hypertension', 'heart condition', 'heart disease',
    'cancer', 'chemo', 'dialysis', 'depression', 'anxiety disorder', 'celiac', 'coeliac', 'lactose intoleran',
    'gluten intoleran', 'mobility aid', 'crutches', 'hearing aid', 'blind', 'deaf',
)
# Someone saying what they believe, or a religious diet they keep. Places (Muslim Quarter, a mosque, a cathedral,
# the Jewish Refugees Museum, a halal food street) are sights and are kept.
_FAITHS_EN = r'(?:muslims?|jewish|jews|buddhists?|christians?|catholics?|hindus?|sikhs?|orthodox jews?)'
_FAITHS_ZH = r'(?:穆斯林|伊斯兰教徒?|犹太教徒?|犹太人|佛教徒?|基督教徒?|基督徒|天主教徒?|印度教徒?|锡克教徒?|回族)'
_RELIGION = re.compile(
    r"(?i)\b(?:i\s{0,2}am|i'm|im|we\s{0,2}are|we're|as\s{1,2}an?|(?:my|our)\s{1,2}[a-z]{2,12}(?:\s{1,2}[a-z]{2,12})?"
    r"\s{1,2}(?:is|are))\s{1,2}(?:(?:an?|practi[cs]ing|devout|observant|strict)\s{1,2}){0,2}" + _FAITHS_EN + r'\b'
    r'|(?:我|我们|我家|家人|全家|我太太|我先生|我丈夫|我妻子|我父母|孩子)(?:都|全)?(?:是|信|信仰)' + _FAITHS_ZH +
    r"|only\s{1,2}eat\s{1,2}halal|halal\s{1,2}only|(?:i|we)\s{1,2}(?:only\s{1,2})?eat\s{1,2}halal|keep\s{1,2}kosher"
    r'|eat\s{1,2}kosher|kosher\s{1,2}only|fasting\s{1,2}for\s{1,2}ramadan|(?:i|we)\s{1,2}(?:am|are)\s{1,2}fasting'
    r'|只吃清真|(?:我|我们)(?:只)?吃清真|斋戒|封斋|把斋')
# A sentence: up to . followed by a space or the end, or ; ! ? newline and their full-width forms.
_CLAUSE = re.compile(r'(?:[^.;!?\n。；！？]|\.(?=\S))+')
_SECRET = re.compile(r'(?<![A-Za-z0-9])(?:sk-[A-Za-z0-9_-]{16,512}|Bearer\s{1,3}[A-Za-z0-9._~+/-]{16,2048}=*)')
_EMAIL = re.compile(r'(?<![A-Za-z0-9._%+-])[A-Za-z0-9._%+-]{1,64}@[A-Za-z0-9-]{1,63}(?:\.[A-Za-z0-9-]{1,63})*\.[A-Za-z]{2,24}')
_RESIDENT_ID = re.compile(r'(?<![A-Za-z0-9])\d{17}[\dXx](?![A-Za-z0-9])')
_PASSPORT = re.compile(r'(?<![A-Za-z0-9])[A-Za-z]{1,2}\d{6,9}(?![A-Za-z0-9])')
_LABELLED_ID = re.compile(r'(?i)(passport|护照|身份证|证件|id card|id number|visa number|签证号)'
                          r'(\s{0,3}(?:号码|号|number|no\.?|#)?\s{0,3}[:：#]?\s{0,3})([A-Za-z0-9-]{5,20})')
_COORDINATE_PAIR = re.compile(r'(?<![\d.])(-?\d{1,3}\.\d{3,12})(\s{0,3},\s{0,3})(-?\d{1,3}\.\d{3,12})(?![\d.])')
# Not inside a word or a decimal number (3.14159265), but a sentence may end right after it ("call 13800138000.").
# ASCII boundaries only: Chinese text puts digits right next to characters ("电话13800138000").
_DIGITS = re.compile(r'(?<![A-Za-z0-9_])(?<!\d\.)\+?\d[\d -]{6,40}\d(?![A-Za-z0-9_]|\.\d)')
_ONE_DATE = r'(?:\d{4}-\d{1,2}-\d{1,2}|(?:19|20)\d{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01]))'
_DATE = re.compile(_ONE_DATE + r'(?: ?- ?' + _ONE_DATE + ')?')
_RANGE = re.compile(r'(\d{4}) ?- ?(\d{4})')


class Counts(dict):
    def add(self, label, n=1):
        if n:
            self[label] = self.get(label, 0) + n


def _round(value):
    return round(value, 2)


def _pair(match, counts):
    a, b = float(match.group(1)), float(match.group(3))
    if not (-180 <= a <= 180 and -90 <= b <= 90 or -90 <= a <= 90 and -180 <= b <= 180):
        return match.group(0)
    counts.add('coordinate')
    return f'{_round(a):.2f}{match.group(2)}{_round(b):.2f}'


def _range_like(text):
    match = _RANGE.fullmatch(text)
    if match is None:
        return False
    a, b = match.group(1), match.group(2)
    years = all(x[:2] in ('19', '20') for x in (a, b))
    hours = all(int(x[:2]) <= 24 and int(x[2:]) <= 59 for x in (a, b))
    return years or hours


def _luhn(text):
    digits = [int(c) for c in text if c.isdigit()][::-1]
    return sum(d if i % 2 == 0 else (d * 2 - 9 if d > 4 else d * 2) for i, d in enumerate(digits)) % 10 == 0


def _digits(match, counts):
    text = match.group(0)
    if _DATE.fullmatch(text) or _range_like(text):
        return text
    n = sum(c.isdigit() for c in text)
    if 13 <= n <= 19 and not text.startswith('+') and _luhn(text):
        counts.add('card')
        return '[card]'
    if 8 <= n <= 15:
        counts.add('phone')
        return '[phone]'
    if 16 <= n <= 19:
        counts.add('number')
        return '[number]'
    if n > 19:
        # Numbers side by side run together ("13800138000 13900139000"): mask each part when each is a number of
        # its own, otherwise the whole run (a grouped card next to a phone) rather than leave any of it.
        parts = text.split(' ')
        if len(parts) > 1 and all(sum(c.isdigit() for c in part) >= 8 for part in parts):
            return ' '.join(_DIGITS.sub(lambda m: _digits(m, counts), part) for part in parts)
        counts.add('number')
        return '[number]'
    return text


def _clauses(text, counts):
    def mask(match):
        clause = match.group(0)
        folded = clause.lower()
        lead = clause[:len(clause) - len(clause.lstrip())]
        if any(term in folded for term in HEALTH_TERMS):
            counts.add('health')
            return lead + '[health]'
        if _RELIGION.search(clause):
            counts.add('religion')
            return lead + '[religion]'
        return clause
    return _CLAUSE.sub(mask, text)


def redact_text(text, counts=None):
    """De-identify one string. `counts` (a Counts) collects how many of each kind were masked."""
    counts = Counts() if counts is None else counts
    text = text.replace('\x00', '')
    def sub(pattern, label, value):
        def replace(match):
            counts.add(label)
            return f'[{label}]'
        return pattern.sub(replace, value)
    text = sub(_SECRET, 'secret', text)
    text = sub(_EMAIL, 'email', text)
    def labelled(match):
        counts.add('id')
        return match.group(1) + match.group(2) + '[id]'
    text = _LABELLED_ID.sub(labelled, text)
    text = sub(_RESIDENT_ID, 'id', text)
    text = sub(_PASSPORT, 'id', text)
    text = _COORDINATE_PAIR.sub(lambda m: _pair(m, counts), text)
    text = _DIGITS.sub(lambda m: _digits(m, counts), text)
    return _clauses(text, counts)


def _folded(key):
    """phoneNumber, Phone-Number and phone_number all -> phone_number."""
    if not isinstance(key, str):
        return key
    return re.sub(r'(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])', '_', key[:64]).lower().replace('-', '_').replace(' ', '_')


def _number(value):
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str) and len(value) <= 24:
        try:
            return float(value)
        except ValueError:
            return None
    return None


def redact_value(value, counts=None):
    """De-identify a JSON value (dict/list/str/number/bool/None); returns a new value."""
    counts = Counts() if counts is None else counts
    if isinstance(value, str):
        return redact_text(value, counts)
    if isinstance(value, list):
        return [redact_value(item, counts) for item in value]
    if isinstance(value, dict):
        check = value.get('key')
        if isinstance(check, str) and check in _CONSTRAINT_CHECKS and value.get('codes'):
            counts.add('health')
            return dict(key='[health]', passed=False, codes=['[health]'])
        out = {}
        for key, item in value.items():
            if isinstance(key, str):
                key = key.replace('\x00', '')
            folded = _folded(key)
            label = _KEY_CLASS.get(folded)
            if label is not None and item not in (None, '', [], {}):
                counts.add(label)
                out[key] = f'[{label}]'
            elif folded in _COORDINATE_KEYS and _number(item) is not None:
                counts.add('coordinate')
                rounded = _round(_number(item))
                out[key] = f'{rounded:.2f}' if isinstance(item, str) else rounded
            elif (folded in _POSITION_KEYS and isinstance(item, list) and len(item) == 2
                    and all(_number(v) is not None and not isinstance(v, str) for v in item)):
                counts.add('coordinate')
                out[key] = [_round(float(v)) for v in item]
            else:
                out[key] = redact_value(item, counts)
        return out
    return value


def redact_bytes(raw, counts=None):
    """Bytes as sent (JSON when they parse, else UTF-8 text) -> de-identified JSON value."""
    counts = Counts() if counts is None else counts
    text = raw.decode('utf-8', errors='replace') if isinstance(raw, (bytes, bytearray)) else raw
    try:
        value = json.loads(text)
    except ValueError:
        return redact_text(text, counts)
    return redact_value(value, counts)
