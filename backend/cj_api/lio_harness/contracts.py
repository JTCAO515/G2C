"""Output contracts (#2837, U line): what an answer of each task kind must carry, for each reader.

`CONTRACTS[key][audience]` is a `Contract`. `key` is the contract key an intent row names (`Intent.contract`, set in
`intents.py` by the M line); `audience` is who reads it: the traveler, or a third party the traveler shows a card to.
Every key has a `traveler` cell. A third-party cell exists only where the chain makes a card for that reader.

This module holds data and pure functions only. It imports nothing from the package, so `intents`, `verify`, `checks`,
`failure` and `compose` can all import it without a cycle. The checks that read it live in `checks.py` (#2656, M4M5);
the conservative tiers in `failure.py` (#2655). The table, the reasons and worked examples are in
docs/design/lio-output-contracts.md; the should-flag / should-pass cases in tests/lio_contract_cases.v1.json.

How an element is found (`Element.how`):
- `source:<attr>`: the value of that attribute (`title`, `url`, `observed_at`) of a source on this turn's fact cards
  appears in the answer. When no card source has the value the element is not checked: missing evidence is not the
  answer's fault. Matching is the check's job (channel names, `2026-12-09` / `2026年12月9日` / `Dec 9, 2026`).
- `text_label`: one of the element's `labels` appears in the answer. Labels are weak evidence (a model can write the
  word and not the thing), so every such element starts as `observe`.

Mode: new elements start as `observe`: counted in the trace (`checks[].mode`), never acted on. Moving one to `enforce`
is a reviewed one-word change after its trigger and false-flag rates are read on the regression set (#2647).
A missing element has no sentence to cut, so the `trimmed` tier's recheck can never pass on it: an `enforce` element
must be left out of that recheck, or stay `observe`.

`requires`: what must be true before the cell is checked at all. `('source',)`: the turn has a fact card with a
source; without one there is nothing to name, and the cell is skipped.

`fallback`: the conservative tiers once retries run out: `failure.conservative` tries the traveler cell's tiers one by
one and the first whose conditions hold answers (#2655, #2656). `validate` keeps them in the order of `TIERS`, so a
cell chooses which tiers, not their order. Every traveler cell ends with `plain`
(checked when failure.py loads). A missing element first goes back to the model with a `contract_missing:<element>`
problem; only when retries are spent does the fallback run. The `ask_card` tier also needs a host that shows cards
(`Ports.shows_cards`), a confirmed city, a question kind with a card line (`failure.ASK_NEARBY`), an answer not stopped
by moderation, and a card that passes `share_leaks`; `official` needs a fact card source with a url. The contract does
not override those.

Third parties (driver, staff, officer) and the traveler's private reasons:
- A card for a third party carries only the structured fields in `card_fields`, never free model text. It says what
  to do for the traveler, never why ("no peanuts", not "because I go into shock").
- (a) Diet and allergy requests: the shown Chinese line is made by code, one fixed sentence per requirement, so no
  reason can get in. (b) The fields in `REASON_FIELDS` (`request_zh`, `landmark`, `pickup_note`: the ones that say
  what to do) and a companion's text are matched, case ignored, against the traveler file's `safety=True` entries word
  for word, and against the words of that entry's category (`CATEGORY_WORDS`, the category from the entry key by
  `category()`). Names and addresses (`NAME_FIELDS`) are not: "北京糖尿病专科医院" is where the traveler is going.
  Word for word skips the entries whose words are the request itself: the constraint keys in `checks.REQUEST_KEYS`
  ('清真', '坐轮椅') and allergy entries, whose words are often just the food ('花生'); an allergy is caught by its
  category words ('过敏', '休克') instead (#2911).
  (c) The general reason words (`REASON_WORDS`) are `observe` only: they also hit "因为地铁口在对面", so they are
  counted, not acted on.
- Problem code `share_leak:reason`; the card is withheld and the reply text, which only the traveler reads, stays.
  For a companion the shared text is withheld (not sent to the companion); the traveler's own reply stays.
- `ShowCard.original` (the traveler's own words) is shown to the traveler only, never on the face turned to the
  other person (UI-2, 12-09).
"""
from __future__ import annotations

from dataclasses import dataclass

VERSION = 'contracts.1'
AUDIENCES = ('traveler', 'driver', 'staff', 'officer', 'companion')
THIRD_PARTIES = ('driver', 'staff', 'officer')
MODES = ('observe', 'enforce')
SOURCE_ATTRS = ('title', 'url', 'observed_at')
# The conservative tiers of #2655 (`failure.Conservative.tier`), in their order. Defined here only: failure.py imports
# it and checks at load that it answers with exactly these (`failure.HANDLED`).
TIERS = ('trimmed', 'ask_card', 'official', 'plain')
FORBIDS = ('private_reason',)


@dataclass(frozen=True)
class Element:
    key: str
    how: str  # 'source:<title|url|observed_at>' | 'text_label'
    mode: str = 'observe'
    labels: tuple = ()  # text_label only: any one of these, case ignored, marks the element


@dataclass(frozen=True)
class Contract:
    key: str
    audience: str
    must: tuple = ()  # Element
    requires: tuple = ()  # 'source': skip the cell when the turn has no fact card with a source
    card_fields: tuple | None = None  # third parties: the only structured fields a card for them may carry
    forbid: tuple = ()  # 'private_reason'
    fallback: tuple = ('trimmed', 'plain')

    def elements(self):
        return tuple(element.key for element in self.must)


def _label(key, *labels, mode='observe'):
    return Element(key, 'text_label', mode, labels)


CONCLUSION = _label('conclusion', '结论', '简单说', '可以', '不可以', '不能', '需要', '不需要',
                    'in short', 'yes,', 'no,', 'you can', "you can't", 'you cannot', 'you need', "you don't need")
CONDITIONS = _label('conditions', '条件', '前提', '只要', '如果', '须', 'if ', 'provided', 'as long as', 'only if', 'must')
STEPS = _label('steps', '第一步', '步骤', '1.', '1、', '然后', '再坐', 'step', 'first', 'then')
PAYMENT = _label('payment', '付款', '支付', '付钱', '微信', '支付宝', '现金', '刷卡',
                 'pay', 'alipay', 'wechat', 'cash', 'credit card', 'bank card')
FALLBACK = _label('fallback', '如果不行', '实在不行', '备选', '也可以', '否则', '万一',
                  'if that', 'otherwise', 'alternatively', 'backup', 'if not')
ACTION_FIRST = _label('action_first', '拨打', '打 110', '打 120', '打 119', '110', '120', '119', 'call')
CHECKED_ON = Element('checked_on', 'source:observed_at')
OFFICIAL_CHANNEL = Element('official_channel', 'source:title')

# The fields a card turned to each third party may carry. Names follow the card JSON of the catalogue (#2836).
DRIVER_FIELDS = ('destination_zh', 'address_zh', 'landmark', 'pickup_note')
STAFF_FIELDS = ('request_zh', 'item_zh', 'quantity', 'time')
OFFICER_FIELDS = ('request_zh', 'place_zh', 'time')
# Check (b) reads these: the fields that say what to do for the traveler. Diet lines in `request_zh` are made by code
# (a), so (b) only ever catches a model-written one.
REASON_FIELDS = ('request_zh', 'landmark', 'pickup_note')
# Never matched for reasons: a name or address is the job, even "北京糖尿病专科医院" or "血液透析中心".
NAME_FIELDS = ('destination_zh', 'address_zh', 'place_zh', 'item_zh')

# Check (b): words of a safety entry's category, matched only when the traveler file has an entry of that category.
# Kept narrow on purpose: '病' alone hits '病房', '孕' alone hits '孕婴店'; '清真' is a request, not a reason.
CATEGORY_WORDS = {
    'allergy': (
        '过敏', '休克', '过敏性', 'allerg', 'anaphyla', 'epipen',
        'alerg', 'anafilax', 'anafilact', 'anafiláct', 'shock anafil',
        'œdème', 'oedème', 'oedeme',
        'アレルギー', 'アナフィラキシー', 'エピペン',
        'аллерг', 'анафилак', 'эпипен',
        '알레르기', '알러지', '아나필락시스', '에피펜',
    ),
    'medical': (
        '糖尿病', '心脏病', '高血压', '哮喘', '癫痫', '怀孕', '孕期', '化疗', '透析',
        'diabetes', 'heart condition', 'asthma', 'epilep', 'pregnan', 'chemo', 'dialysis',
        'diabète', 'diabete', 'asthme', 'épilep', 'enceinte', 'grossesse', 'chimiothérapie', 'chimiotherapie',
        'dialyse', 'hypertension', 'cardiaque',
        'diabet', 'asma', 'embaraz', 'quimioterapia', 'diálisis', 'dialisis', 'hipertensión', 'hipertension',
        'cardiaco', 'cardíaco', 'cardiopat',
        '心臓病', '高血圧', '喘息', 'てんかん', '妊娠', '妊婦', '妊産婦', '抗がん剤', '化学療法', '人工透析',
        'диабет', 'астм', 'эпилеп', 'беремен', 'химиотерап', 'диализ', 'гипертон', 'сердечн', 'инсульт', 'инфаркт',
        '당뇨병', '당뇨', '심장병', '고혈압', '천식', '간질', '뇌전증', '임신', '항암', '투석',
    ),
    'medication': (
        '药物', '服药', '胰岛素', 'insulin', 'medication',
        'médicament', 'medicament', 'ordonnance',
        'medicamento', 'fármaco', 'farmaco',
        'インスリン', '服薬', '内服薬', '処方薬',
        'инсулин', 'лекарств', 'препарат', 'таблетк',
        '인슐린', '복용', '처방약', '약물',
    ),
}
# A traveler file entry's category, from its key (`FileEntry.key`): 'diet.allergy', or a safety constraint key of
# `lio_safety_constraints.REQUIRED` such as 'allergy:peanut'. '.' and ':' both separate parts; the longest prefix wins.
# Keys of no category here ('diet.spicy', 'religion', 'mobility') get no category words; their own text still counts.
CATEGORY_PREFIXES = {
    'diet.allergy': 'allergy', 'allergy': 'allergy',
    'medical': 'medical', 'health': 'medical', 'pregnant': 'medical',
    'medication': 'medication',
}


def category(entry_key):
    """'diet.allergy.peanut' / 'allergy:peanut' -> 'allergy'; None when no prefix matches."""
    matches = [prefix for prefix in CATEGORY_PREFIXES
               if entry_key == prefix or entry_key.startswith(prefix + '.') or entry_key.startswith(prefix + ':')]
    return CATEGORY_PREFIXES[max(matches, key=len)] if matches else None


# Check (c), observe only: words that usually introduce a reason. Counted, never acted on.
REASON_WORDS = ('因为', '由于', '原因是', '所以', 'because', 'due to', 'since i', 'as i have')

_TRAVELER_POLICY = Contract('policy', 'traveler', (CONCLUSION, CONDITIONS, CHECKED_ON, OFFICIAL_CHANNEL),
                            requires=('source',), fallback=('trimmed', 'official', 'plain'))


def _third(key, audience, fields, fallback=('plain',)):
    return Contract(key, audience, card_fields=fields, forbid=('private_reason',), fallback=fallback)


CONTRACTS = {
    'plain': {
        'traveler': Contract('plain', 'traveler', fallback=('trimmed', 'ask_card', 'plain')),
        'staff': _third('plain', 'staff', STAFF_FIELDS),
        'officer': _third('plain', 'officer', OFFICER_FIELDS),
        'companion': Contract('plain', 'companion', forbid=('private_reason',)),
    },
    'policy': {
        'traveler': _TRAVELER_POLICY,
    },
    'how_to_get_there': {
        'traveler': Contract('how_to_get_there', 'traveler', (CONCLUSION, STEPS, PAYMENT, FALLBACK),
                             fallback=('trimmed', 'ask_card', 'plain')),
        'driver': _third('how_to_get_there', 'driver', DRIVER_FIELDS),
        'companion': Contract('how_to_get_there', 'companion', (STEPS,), forbid=('private_reason',)),
    },
    'fixed_safety': {
        'traveler': Contract('fixed_safety', 'traveler', (ACTION_FIRST,), fallback=('plain',)),
        'staff': _third('fixed_safety', 'staff', STAFF_FIELDS),
        'officer': _third('fixed_safety', 'officer', OFFICER_FIELDS),
    },
}

# The one-dimensional table intents.py had before contracts.1 ({key: elements}): the traveler cell's elements in
# their old order, with `requires` counted as the old 'source' element. Kept so readers can move over one at a time.
ELEMENTS = {
    'plain': (),
    'policy': ('conclusion', 'conditions', 'source', 'checked_on', 'official_channel'),
    'how_to_get_there': ('conclusion', 'steps', 'payment', 'fallback'),
    'fixed_safety': ('action_first',),
}


def cell(key, audience='traveler'):
    """The contract for this key and reader, or None when the chain makes nothing for that reader."""
    return CONTRACTS[key].get(audience)


def wanted(key, audience='traveler'):
    """The element keys of a cell, `requires` included, as a flat tuple (what a one-dimensional reader expects)."""
    contract = cell(key, audience)
    return () if contract is None else (*contract.elements(), *contract.requires)


def validate(contracts=CONTRACTS):
    """Checked once at import: a cell with an unknown reader, mode, tier or element form never ships."""
    for key, cells in contracts.items():
        if 'traveler' not in cells:
            raise ValueError('contract without a traveler cell: ' + key)
        for audience, contract in cells.items():
            name = key + '/' + audience
            if contract.key != key or contract.audience != audience or audience not in AUDIENCES:
                raise ValueError('contract cell: ' + name)
            if not contract.fallback or any(tier not in TIERS for tier in contract.fallback) \
                    or len(set(contract.fallback)) != len(contract.fallback) \
                    or list(contract.fallback) != sorted(contract.fallback, key=TIERS.index):
                raise ValueError('contract fallback: ' + name)
            if any(item not in FORBIDS for item in contract.forbid) or any(item != 'source' for item in contract.requires):
                raise ValueError('contract forbid/requires: ' + name)
            if audience in THIRD_PARTIES and (not contract.card_fields or 'private_reason' not in contract.forbid
                                              or contract.must or 'ask_card' in contract.fallback):
                raise ValueError('third-party cell: ' + name)
            if audience not in THIRD_PARTIES and contract.card_fields is not None:
                raise ValueError('card fields are for third parties: ' + name)
            for element in contract.must:
                kind, _, attr = element.how.partition(':')
                if element.mode not in MODES or not (kind == 'text_label' and element.labels and not attr
                                                     or kind == 'source' and attr in SOURCE_ATTRS and not element.labels):
                    raise ValueError('contract element: ' + name + '/' + element.key)
                if kind == 'source' and 'source' not in contract.requires:
                    raise ValueError('a source element needs requires=source: ' + name)
        if set(wanted(key)) != set(ELEMENTS.get(key, ('?',))):
            raise ValueError('traveler cell differs from the one-dimensional table: ' + key)


validate()
