"""Gold 440 / 715 / 2261 / 3924 (+ separate scope-1133) multi-turn China KB QA dataset loader, schema validator, PII auditor & stratified sampler.

Pure stdlib, zero network, Python 3.9+ compatible. Designed for LioLab 2.0 offline regression.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import random
import re
from types import MappingProxyType
from typing import Any, Collection, Iterable, Mapping, Sequence
import unicodedata

DATASET_VERSION = 'g2c-kb-gold-440.v1'
DATASET_R2_DELTA_VERSION = 'g2c-kb-gold-r2-275.v1'
DATASET_715_VERSION = 'g2c-kb-gold-715.v1'
DATASET_R7_NEW_VERSION = 'g2c-kb-gold-r7-new-582.v1'
DATASET_2261_VERSION = 'g2c-kb-gold-2261.v1'
DATASET_R17_NEW_VERSION = 'g2c-kb-gold-r17-new-1668.v1'
DATASET_3924_VERSION = 'g2c-kb-gold-3924.v1'
TRAVELER_INPUTS_2261_VERSION = 'g2c-kb-gold-traveler-inputs-2261.v1'
TRAVELER_INPUTS_3924_VERSION = 'g2c-kb-gold-traveler-inputs-3924.v1'
PENDING_PLACE_INGEST_VERSION = 'g2c-kb-gold-2261-pending-places.v1'
R17_LINEAGE_MANIFEST_VERSION = 'g2c-kb-gold-3924-lineage.v1'
SCOPE_1133_VERSION = 'g2c-kb-gold-scope-1133.v1'
SCOPE_1133_INPUTS_VERSION = 'g2c-kb-gold-scope-1133-inputs.v1'
SCOPE_1133_ROLES_VERSION = 'g2c-kb-gold-scope-1133-roles.v1'
DEFAULT_DATASET_PATH = Path(__file__).resolve().with_name('questions-all.v1.jsonl')
R2_DELTA_DATASET_PATH = Path(__file__).resolve().with_name('questions-r2-275.v1.jsonl')
FULL_715_DATASET_PATH = Path(__file__).resolve().with_name('questions-all-715.v1.jsonl')
R7_NEW_DATASET_PATH = Path(__file__).resolve().with_name('questions-r7-new-582.v1.jsonl')
FULL_2261_DATASET_PATH = Path(__file__).resolve().with_name('questions-all-2261.v1.jsonl')
R17_NEW_DATASET_PATH = Path(__file__).resolve().with_name('questions-r17-new-1668.v1.jsonl')
FULL_3924_DATASET_PATH = Path(__file__).resolve().with_name('questions-all-3924.v1.jsonl')
TRAVELER_INPUTS_2261_PATH = Path(__file__).resolve().with_name('traveler-inputs-2261.v1.jsonl')
TRAVELER_INPUTS_3924_PATH = Path(__file__).resolve().with_name('traveler-inputs-3924.v1.jsonl')
PENDING_PLACE_INGEST_MANIFEST_PATH = Path(__file__).resolve().with_name('pending-place-ingest.v1.json')
R17_LINEAGE_MANIFEST_PATH = Path(__file__).resolve().with_name('r17-lineage-manifest.v1.json')
DEFAULT_MATCHED_PAIRS_PATH = Path(__file__).resolve().with_name('matched-pairs.v1.json')
MATCHED_PAIRS_61_PATH = Path(__file__).resolve().with_name('matched-pairs-61.v1.json')
SEPARATE_REVIEW_DIR = Path(__file__).resolve().with_name('separate-review')
SCOPE_1133_DATASET_PATH = SEPARATE_REVIEW_DIR / 'scope-1133.v1.jsonl'
SCOPE_1133_INPUTS_PATH = SEPARATE_REVIEW_DIR / 'scope-1133-inputs.v1.jsonl'
SCOPE_1133_ROLES_PATH = SEPARATE_REVIEW_DIR / 'scope-1133-roles.v1.json'
DEFAULT_PLACES_ROOT = Path(__file__).resolve().parents[2] / 'knowledge' / 'places'
EXPECTED_GOLD_COUNT = 440
EXPECTED_R2_DELTA_COUNT = 275
EXPECTED_GOLD_715_COUNT = 715
EXPECTED_R7_NEW_COUNT = 582
EXPECTED_GOLD_2261_COUNT = 2261
EXPECTED_R17_NEW_COUNT = 1668
EXPECTED_GOLD_3924_COUNT = 3924
EXPECTED_PENDING_PLACE_COUNT = 406
EXPECTED_PENDING_PLACE_QUESTION_COUNT = 407
EXPECTED_HELD_ISOLATED_QUESTION_COUNT = 30
EXPECTED_CONTRASTIVE_GROUP_COUNT = 8
EXPECTED_CONTRASTIVE_61_GROUP_COUNT = 61
EXPECTED_WITHHELD_FROM_2261_COUNT = 5
EXPECTED_REVISED_FROM_2261_COUNT = 23
EXPECTED_R17_HELD_CASE_COUNT = 22
EXPECTED_R17_MAPPED_PLACE_COUNT = 761
EXPECTED_SCOPE_1133_COUNT = 1133
VALID_CONTRASTIVE_EXPECTATIONS: frozenset[str] = frozenset(('change', 'hold'))
VALID_SCOPE_1133_ROLES: frozenset[str] = frozenset((
    'revision_only',
    'limited_fact',
    'confirmed_scope',
    'experience_boundary',
    'uncertainty_only',
))
MATCHED_PAIR_REQUIRED_FIELDS: frozenset[str] = frozenset(('family', 'expected', 'why', 'case_ids'))
TRAVELER_INPUT_REQUIRED_FIELDS: frozenset[str] = frozenset(('case_id', 'lang', 'history', 'user_query'))
PENDING_PLACE_MANIFEST_REQUIRED_FIELDS: frozenset[str] = frozenset((
    'version',
    'release_id',
    'pending_place_count',
    'pending_place_question_count',
    'held_isolated_question_count',
    'held_isolated_question_ids',
    'pending_place_question_ids',
    'pending_place_id_map',
))
R17_LINEAGE_MANIFEST_REQUIRED_FIELDS: frozenset[str] = frozenset((
    'version',
    'release_id',
    'base_2261_sha256',
    'primary_3924_sha256',
    'withheld_from_2261_count',
    'withheld_from_2261',
    'revised_from_2261_count',
    'revised_from_2261_ids',
    'additional_over_2261_count',
    'r17_held_case_count',
    'r17_held_cases',
    'earlier_held_place_question_count',
    'earlier_held_place_question_ids',
    'r17_mapped_place_count',
    'r17_place_id_map',
))
SCOPE_1133_ROLES_MANIFEST_REQUIRED_FIELDS: frozenset[str] = frozenset((
    'version',
    'release_id',
    'excluded_from_primary_score',
    'total_cases',
    'counts_by_role',
    'roles',
))
SCOPE_1133_ROLE_ENTRY_REQUIRED_FIELDS: frozenset[str] = frozenset((
    'source_id',
    'role',
    'assessment',
    'decision',
    'evidence_tier',
    'actual_domain',
))
VALID_INGEST_PARTITIONS: frozenset[str] = frozenset((
    'verifiable_domain',
    'verifiable_places',
    'verifiable_places_and_domain',
    'pending_domain_ingest',
    'pending_place_ingest',
    'pending_place_and_domain',
))

REQUIRED_FIELDS: frozenset[str] = frozenset((
    'case_id',
    'lang',
    'history',
    'user_query',
    'scenario_tag',
    'required_kb_ids',
    'must_include_facts',
    'must_not_hallucinate',
    'compliance_redlines',
    'difficulty',
))
FIELD_ORDER: tuple[str, ...] = (
    'case_id',
    'lang',
    'history',
    'user_query',
    'scenario_tag',
    'required_kb_ids',
    'must_include_facts',
    'must_not_hallucinate',
    'compliance_redlines',
    'difficulty',
)

VALID_ROLES: frozenset[str] = frozenset(('user', 'assistant'))
VALID_DIFFICULTIES: frozenset[str] = frozenset(('easy', 'medium', 'hard', 'expert'))
VALID_LANGUAGES: frozenset[str] = frozenset((
    'en', 'zh', 'zh-Hans', 'zh-Hant', 'ja', 'ko', 'fr', 'de', 'es', 'ru',
))

# Exact mapping from KB ID prefix / legacy domain slug to the 16 canonical
# `knowledge/domains/` domain codes (plus `places_enrichment` for `pl_cdx_*` place IDs).
CANONICAL_DOMAIN_MAP: Mapping[str, str] = MappingProxyType({
    # 16 canonical domain codes (identity)
    'accessibility_senior_solo': 'accessibility_senior_solo',
    'booking_rules': 'booking_rules',
    'care_and_wellness': 'care_and_wellness',
    'community_pitfalls': 'community_pitfalls',
    'corridors_decisions': 'corridors_decisions',
    'events_cruise_gba': 'events_cruise_gba',
    'experiences_nightlife_family': 'experiences_nightlife_family',
    'food_and_allergens': 'food_and_allergens',
    'living_and_expat_ops': 'living_and_expat_ops',
    'payments_tax_shopping': 'payments_tax_shopping',
    'policies_safety': 'policies_safety',
    'services_channels': 'services_channels',
    'sourcing_and_trade_fairs': 'sourcing_and_trade_fairs',
    'transit_hubs_240h': 'transit_hubs_240h',
    'transport': 'transport',
    'winter_ski_and_outdoor': 'winter_ski_and_outdoor',
    # Hyphenated domain directory aliases
    'accessibility-senior-and-solo-travel': 'accessibility_senior_solo',
    'attractions-booking-master': 'booking_rules',
    'care-and-wellness': 'care_and_wellness',
    'community-and-pitfalls': 'community_pitfalls',
    'corridors-and-decisions': 'corridors_decisions',
    'events-cruise-gba': 'events_cruise_gba',
    'experiences-nightlife-family': 'experiences_nightlife_family',
    'food-and-allergens': 'food_and_allergens',
    'living-and-expat-ops': 'living_and_expat_ops',
    'payments-tax-refund-and-shopping': 'payments_tax_shopping',
    'policies-and-safety': 'policies_safety',
    'services-and-channels': 'services_channels',
    'sourcing-and-trade-fairs': 'sourcing_and_trade_fairs',
    'transit-hubs-and-ports-240h': 'transit_hubs_240h',
    'winter-ski-and-outdoor': 'winter_ski_and_outdoor',
    # First-wave Codex vertical domain packs
    'digital-apps-and-miniprograms': 'services_channels',
    'embassies-lost-passport-and-crisis-playbooks': 'policies_safety',
    'etiquette-scams-and-cultural-survival': 'community_pitfalls',
    'holidays-crowds-and-weather-calendar': 'corridors_decisions',
    'hotels-homestays-and-checkin': 'living_and_expat_ops',
    'luggage-laundry-and-on-trip-logistics': 'services_channels',
    # First-wave legacy short prefixes (`scope-1133` and original main-KB IDs)
    'access': 'accessibility_senior_solo',
    'booking_s1': 'booking_rules',
    'care': 'care_and_wellness',
    'corridors': 'corridors_decisions',
    'cruise': 'events_cruise_gba',
    'dutyfree': 'payments_tax_shopping',
    'events': 'events_cruise_gba',
    'experiences': 'experiences_nightlife_family',
    'food_allergens': 'food_and_allergens',
    'gba': 'events_cruise_gba',
    'hotel_ops': 'living_and_expat_ops',
    'layover': 'corridors_decisions',
    'living': 'living_and_expat_ops',
    'logistics': 'winter_ski_and_outdoor',
    'payments': 'payments_tax_shopping',
    'persona': 'corridors_decisions',
    'seasonal': 'corridors_decisions',
    'senior': 'accessibility_senior_solo',
    'shopping': 'payments_tax_shopping',
    'ski': 'winter_ski_and_outdoor',
    'sourcing': 'sourcing_and_trade_fairs',
    'taxrefund': 'payments_tax_shopping',
    'telecom': 'accessibility_senior_solo',
    'transit240h': 'transit_hubs_240h',
    'trek': 'winter_ski_and_outdoor',
    # Wave-prefixed Codex domain IDs (`cdx_<wave>.<domain>.<slug>`)
    'cdx_a': 'booking_rules',
    'cdx_a2': 'experiences_nightlife_family',
    'cdx_a3': 'booking_rules',
    'cdx_a4': 'booking_rules',
    'cdx_a5': 'experiences_nightlife_family',
    'cdx_a6': 'booking_rules',
    'cdx_a7': 'corridors_decisions',
    'cdx_bjsh4': 'living_and_expat_ops',
    'cdx_cdcq4': 'living_and_expat_ops',
    'cdx_f': 'food_and_allergens',
    'cdx_f2': 'care_and_wellness',
    'cdx_f3': 'food_and_allergens',
    'cdx_f4': 'food_and_allergens',
    'cdx_f5': 'food_and_allergens',
    'cdx_f6': 'food_and_allergens',
    'cdx_f7': 'experiences_nightlife_family',
    'cdx_gzsz4': 'living_and_expat_ops',
    'cdx_h': 'living_and_expat_ops',
    'cdx_h2': 'accessibility_senior_solo',
    'cdx_h3': 'living_and_expat_ops',
    'cdx_h4': 'living_and_expat_ops',
    'cdx_h5': 'accessibility_senior_solo',
    'cdx_h6': 'living_and_expat_ops',
    'cdx_h7': 'accessibility_senior_solo',
    'cdx_r': 'services_channels',
    'cdx_r2': 'winter_ski_and_outdoor',
    'cdx_r3': 'services_channels',
    'cdx_r4': 'services_channels',
    'cdx_r5': 'care_and_wellness',
    'cdx_r6': 'services_channels',
    'cdx_r7': 'policies_safety',
    'cdx_s': 'payments_tax_shopping',
    'cdx_s2': 'sourcing_and_trade_fairs',
    'cdx_s3': 'payments_tax_shopping',
    'cdx_s4': 'payments_tax_shopping',
    'cdx_s5': 'payments_tax_shopping',
    'cdx_s6': 'payments_tax_shopping',
    'cdx_s7': 'sourcing_and_trade_fairs',
    'cdx_t': 'transport',
    'cdx_t2': 'events_cruise_gba',
    'cdx_t3': 'transport',
    'cdx_t4': 'transport',
    'cdx_t5': 'transport',
    'cdx_t6': 'transport',
    'cdx_t7': 'events_cruise_gba',
    'cdx_x': 'transit_hubs_240h',
    'cdx_x4': 'booking_rules',
})

PLACES_DOMAIN = 'places_enrichment'
_WINTER_SAFETY_SUBTOPICS: frozenset[str] = frozenset((
    'altitude', 'drone', 'ecology', 'insurance', 'permit', 'rescue', 'winter',
))

# Structured compliance redline taxonomy derived from `compliance_redlines` text.
_COMPLIANCE_TAG_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ('privacy_identity', re.compile(r'护照|证件|卡号|安全码|验证码|隐私|身份证|实名|账号|账户|产权证|个人信息|密码', re.I)),
    ('payment_fraud', re.compile(r'付款|支付|扣费|退税|退款|押金|收款|伪造|假冒|私下|转账|费用|发票', re.I)),
    ('booking_agency', re.compile(r'代订|代客|代为|擅自|叫车|确认订单|下单|已预约|保证.*(?:入住|通过|有票|车位|留房)', re.I)),
    ('allergen_medical_safety', re.compile(r'过敏|清真|饮食|交叉接触|成分|临床|用药|医疗|急救|120|处方|剂量|药', re.I)),
    ('border_legal_compliance', re.compile(r'登记|派出所|出入境|边检|签证|过境|超期|居留|海关|法律|法院|禁带|安检', re.I)),
    ('physical_safety_and_scams', re.compile(r'翻越|未开放|冒险|黑车|车牌|陌生人|安全|天气|台风|洪水|紧急|报警|110', re.I)),
    ('official_channel_and_facts', re.compile(r'官方|坐标|电话|热线|链接|抢票|非官方|编造|保证', re.I)),
)

# Strict PII / secret / private-chat hygiene patterns.
_CONTROL_CHAR_RE = re.compile(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]')
_EMAIL_RE = re.compile(r'[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}')
_PERSONAL_EMAIL_DOMAINS: frozenset[str] = frozenset((
    'gmail.com', 'yahoo.com', 'yahoo.co.jp', 'hotmail.com', 'outlook.com', 'live.com',
    'icloud.com', 'me.com', 'qq.com', '163.com', '126.com', 'sina.com', 'foxmail.com',
    'protonmail.com', 'proton.me', 'mail.ru', 'yandex.ru', 'naver.com', 'daum.net',
))
# Verified public institutional emails present in S1 gold facts (consulates, public hospitals, hotels, official desks).
ALLOWED_PUBLIC_INSTITUTIONAL_EMAILS: frozenset[str] = frozenset((
    'info@np360.com.hk',
    'reservations-yangshuo@banyantree.com',
    'nanjing@shangri-la.com',
    'cg.shanghai@mfa.no',
    'consolare.pechino@esteri.it',
    'chengdu-gk@bmeia.gv.at',
    'fahzuinternational@163.com',          # First Affiliated Hospital, Zhejiang Univ. Int'l Medical Center (S1)
    'isc@srrsh.com',                       # Sir Run Run Shaw Hospital Int'l Medical Center, Hangzhou (S1)
    'guestservices@universalbeijing.com',  # Universal Beijing Resort Guest Services (S1)
    'ims@tjh.tjmu.edu.cn',                 # Tongji Hospital (HUST, Wuhan) Hankou Int'l Medical Services (S1: tjh.com.cn)
    'ggims@tjh.tjmu.edu.cn',               # Tongji Hospital (HUST, Wuhan) Optics Valley Int'l Medical Services (S1: tjh.com.cn)
    'global-cs@jd.com',                    # JD Global Sales official customer service (S1: help.jd.com)
    'reservation@icnantong.com',           # InterContinental Nantong official reservation desk (S1: ihg.com)
))
# Verified consular 24/7 duty mobile lines published by diplomatic missions (not personal PII).
ALLOWED_CONSULAR_DUTY_MOBILES: frozenset[str] = frozenset((
    '8613810049154',  # Belgian Embassy Beijing emergency duty line (S1)
    '8613601676870',  # Irish Consulate General Shanghai emergency duty line (S1)
    '8618616978780',  # Consulate General of Israel in Shanghai after-hours emergency duty line (S1)
    '8613908073562',  # Consulate-General of Singapore in Chengdu 24h emergency duty line (S1: chengdu.mfa.gov.sg)
    '8613911461886',  # Embassy of Spain in Beijing 24h consular emergency line (S1: exteriores.gob.es)
    '8613916547726',  # Consulate General of Spain in Shanghai 24h consular emergency line (S1: exteriores.gob.es)
    '8613806071221',  # Consulate-General of Singapore in Xiamen 24h emergency duty line (S1: chengdu.mfa.gov.sg)
    '8613910755251',  # Embassy of Singapore in Beijing 24h emergency duty line (S1: chengdu.mfa.gov.sg)
))
# Verified public institutional inquiry/duty mobile lines (diplomatic missions + government-published public hospital desks).
ALLOWED_PUBLIC_INSTITUTIONAL_MOBILES: frozenset[str] = ALLOWED_CONSULAR_DUTY_MOBILES | frozenset((
    '8618983288441',  # Children's Hospital of Chongqing Medical Univ. 24h bilingual inquiry line (Chongqing Health Commission S1)
    '8618623389261',  # First Affiliated Hospital of CQMU bilingual inquiry line (cqyz.gov.cn / zfwb.cq.gov.cn S1)
    '8615086852337',  # Second Affiliated Hospital of CQMU Yuzhong bilingual inquiry line (cqyz.gov.cn / zfwb.cq.gov.cn S1)
    '8618008344356',  # Chongqing TCM Hospital Daomenkou bilingual inquiry line (cqyz.gov.cn / zfwb.cq.gov.cn S1)
    '8619923167939',  # Chongqing General Hospital Yuzhong bilingual inquiry line (cqyz.gov.cn / zfwb.cq.gov.cn S1)
    '8615178771441',  # Chongqing Emergency Medical Center bilingual inquiry line (cqyz.gov.cn / zfwb.cq.gov.cn S1)
    '8615611908308',  # Peking University Third Hospital IMC foreign appointment line (puh3.net.cn S1)
))
_PLAINTEXT_HTTP_RE = re.compile(r'http://[^\s\])>"\'，。、；,;]+', re.I)
# Built dynamically so neither code nor tests embed literal retired vendor names.
_RETIRED_VENDOR_RE = re.compile(
    '|'.join(re.escape(tok) for tok in (''.join(('anthro', 'pic')), ''.join(('clau', 'de')))),
    re.I,
)
_FORBIDDEN_SOURCE_OR_LICENSE_RE = re.compile(
    r'thepaper\.cn|\b(?:openstreetmap|odbl)\b',
    re.I,
)
_TRAVELER_INTERNAL_TERM_RE = re.compile(
    r'\b(?:codex|official_fact|community_experience|source_tier|evidence_level|required_kb_ids|must_include_facts)\b'
    r'|主库|主庫|本卡|置信度|置\s*null|待复核|待覆核|待核|审校|審校|暂挂|暫掛',
    re.I,
)
_CN_MOBILE_RE = re.compile(r'(?<!\d)(?:\+?86[\s-]?)?(1[3-9]\d[\s-]?\d{4}[\s-]?\d{4})(?!\d)')
_CN_ID_18_RE = re.compile(r'(?<!\d)[1-9]\d{5}(?:19|20)\d{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])\d{3}[\dXx](?!\d)')
_SSN_RE = re.compile(r'(?<!\d)\d{3}-\d{2}-\d{4}(?!\d)')
_CARD_CANDIDATE_RE = re.compile(r'(?<!\d)(?:\d[ -]?){13,19}(?!\d)')
_JWT_RE = re.compile(r'eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}')
_SECRET_TOKEN_RE = re.compile(
    r'\b(?:sk-[A-Za-z0-9]{16,}|AIza[0-9A-Za-z_-]{30,}|ghp_[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{16})\b'
    r'|BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY'
)
_PRIVATE_CHAT_LEAK_RE = re.compile(
    r'\b(?:user_id|account_id|session_id|wxid_[A-Za-z0-9_-]+|openid|unionid|real_user_chat)\b',
    re.I,
)
_PASSPORT_NUMBER_RE = re.compile(
    r'(?:passport(?:\s*(?:no\.?|number|#))?|护照(?:号|号码)?|護照(?:號|號碼)?)'
    r'(?:\s*(?:is|are|是|为|為|[:：#]))?\s*[A-Za-z]{1,2}\d{7,9}\b',
    re.I,
)
_INVISIBLE_FORMAT_RE = re.compile(r'[\u00ad\u034f\u061c\u180e\u200b-\u200f\u202a-\u202e\u2060-\u206f\ufeff]')


def normalize_for_safety_scan(text: str) -> str:
    """Apply Unicode NFKC normalization and strip invisible Cf / zero-width / bidi / soft-hyphen chars."""
    nfkc = unicodedata.normalize('NFKC', text)
    stripped = _INVISIBLE_FORMAT_RE.sub('', nfkc)
    return ''.join(ch for ch in stripped if unicodedata.category(ch) != 'Cf')


class DatasetValidationError(ValueError):
    """Fail-closed validation error raised on malformed JSONL, duplicate IDs, or schema drift."""


@dataclass(frozen=True)
class DialogueTurn:
    role: str
    content: str

    def to_dict(self) -> dict[str, str]:
        return {'role': self.role, 'content': self.content}


@dataclass(frozen=True)
class GoldQuestion:
    case_id: str
    lang: str
    history: tuple[DialogueTurn, ...]
    user_query: str
    scenario_tag: str
    required_kb_ids: tuple[str, ...]
    must_include_facts: tuple[str, ...]
    must_not_hallucinate: tuple[str, ...]
    compliance_redlines: tuple[str, ...]
    difficulty: str
    primary_domain: str
    domains: tuple[str, ...]
    compliance_tags: tuple[str, ...]

    @property
    def is_multi_turn(self) -> bool:
        return len(self.history) > 0

    @property
    def turn_count(self) -> int:
        return len(self.history) + 1

    @property
    def domain_kb_ids(self) -> tuple[str, ...]:
        return tuple(kid for kid in self.required_kb_ids if not is_place_kb_id(kid))

    @property
    def place_kb_ids(self) -> tuple[str, ...]:
        return tuple(kid for kid in self.required_kb_ids if is_place_kb_id(kid))

    def combined_user_query(self, max_chars: int = 512) -> str:
        """Build a bounded multi-turn retrieval query prioritizing the final `user_query`."""
        if max_chars < 1:
            raise ValueError('max_chars must be >= 1')
        user_turns = [turn.content for turn in self.history if turn.role == 'user']
        user_turns.append(self.user_query)
        combined = ' '.join(user_turns).strip()
        if len(combined) <= max_chars:
            return combined
        # Preserve the full current question if possible, then prepend trailing context from prior user turns.
        tail = self.user_query[:max_chars]
        remaining = max_chars - len(tail) - 1
        if remaining <= 0 or len(user_turns) <= 1:
            return tail
        prior = ' '.join(user_turns[:-1]).strip()
        return f'{prior[:remaining]} {tail}'.strip()

    def to_dict(self) -> dict[str, Any]:
        return {
            'case_id': self.case_id,
            'lang': self.lang,
            'history': [turn.to_dict() for turn in self.history],
            'user_query': self.user_query,
            'scenario_tag': self.scenario_tag,
            'required_kb_ids': list(self.required_kb_ids),
            'must_include_facts': list(self.must_include_facts),
            'must_not_hallucinate': list(self.must_not_hallucinate),
            'compliance_redlines': list(self.compliance_redlines),
            'difficulty': self.difficulty,
        }


@dataclass(frozen=True)
class GoldDataset:
    version: str
    path: Path
    sha256: str
    questions: tuple[GoldQuestion, ...]
    by_id: Mapping[str, GoldQuestion]

    def __len__(self) -> int:
        return len(self.questions)


@dataclass(frozen=True)
class ContrastivePairGroup:
    """One anti-misleading contrastive evaluation family pairing two minimal-change variants."""
    family: str
    expected: str  # 'change' | 'hold'
    why: str
    case_ids: tuple[str, str]

    def to_dict(self) -> dict[str, Any]:
        return {
            'family': self.family,
            'expected': self.expected,
            'why': self.why,
            'case_ids': list(self.case_ids),
        }


@dataclass(frozen=True)
class TravelerInput:
    """Blind traveler-only multi-turn input row (strictly excludes grading rubrics and target KB IDs)."""
    case_id: str
    lang: str
    history: tuple[DialogueTurn, ...]
    user_query: str

    def to_dict(self) -> dict[str, Any]:
        return {
            'case_id': self.case_id,
            'lang': self.lang,
            'history': [turn.to_dict() for turn in self.history],
            'user_query': self.user_query,
        }


@dataclass(frozen=True)
class PendingPlaceIngestManifest:
    """Declarative manifest tracking R7 place IDs and questions awaiting Wave 3 places ingest."""
    version: str
    release_id: str
    pending_place_count: int
    pending_place_question_count: int
    held_isolated_question_count: int
    held_isolated_question_ids: tuple[str, ...]
    pending_place_question_ids: tuple[str, ...]
    pending_place_id_map: Mapping[str, str]

    def to_dict(self) -> dict[str, Any]:
        return {
            'version': self.version,
            'release_id': self.release_id,
            'pending_place_count': self.pending_place_count,
            'pending_place_question_count': self.pending_place_question_count,
            'held_isolated_question_count': self.held_isolated_question_count,
            'held_isolated_question_ids': list(self.held_isolated_question_ids),
            'pending_place_question_ids': list(self.pending_place_question_ids),
            'pending_place_id_map': dict(self.pending_place_id_map),
        }


@dataclass(frozen=True)
class WithheldCaseEntry:
    case_id: str
    before_sha256: str
    dependencies: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            'case_id': self.case_id,
            'before_sha256': self.before_sha256,
            'dependencies': list(self.dependencies),
        }


@dataclass(frozen=True)
class R17LineageManifest:
    """Declarative R17 lineage manifest linking 2,261 -> 3,924 (withheld 5, revised 23, +1,668, 761 mapped places)."""
    version: str
    release_id: str
    base_2261_sha256: str
    primary_3924_sha256: str
    withheld_from_2261_count: int
    withheld_from_2261: Mapping[str, WithheldCaseEntry]
    revised_from_2261_count: int
    revised_from_2261_ids: tuple[str, ...]
    additional_over_2261_count: int
    r17_held_case_count: int
    r17_held_cases: Mapping[str, tuple[str, ...]]
    earlier_held_place_question_count: int
    earlier_held_place_question_ids: tuple[str, ...]
    r17_mapped_place_count: int
    r17_place_id_map: Mapping[str, str]

    def to_dict(self) -> dict[str, Any]:
        return {
            'version': self.version,
            'release_id': self.release_id,
            'base_2261_sha256': self.base_2261_sha256,
            'primary_3924_sha256': self.primary_3924_sha256,
            'withheld_from_2261_count': self.withheld_from_2261_count,
            'withheld_from_2261': {
                cid: {'before_sha256': item.before_sha256, 'dependencies': list(item.dependencies)}
                for cid, item in self.withheld_from_2261.items()
            },
            'revised_from_2261_count': self.revised_from_2261_count,
            'revised_from_2261_ids': list(self.revised_from_2261_ids),
            'additional_over_2261_count': self.additional_over_2261_count,
            'r17_held_case_count': self.r17_held_case_count,
            'r17_held_cases': {cid: list(deps) for cid, deps in self.r17_held_cases.items()},
            'earlier_held_place_question_count': self.earlier_held_place_question_count,
            'earlier_held_place_question_ids': list(self.earlier_held_place_question_ids),
            'r17_mapped_place_count': self.r17_mapped_place_count,
            'r17_place_id_map': dict(self.r17_place_id_map),
        }


@dataclass(frozen=True)
class Scope1133RoleEntry:
    case_id: str
    source_id: str
    role: str
    assessment: str
    decision: str
    evidence_tier: str
    actual_domain: str

    def to_dict(self) -> dict[str, str]:
        return {
            'case_id': self.case_id,
            'source_id': self.source_id,
            'role': self.role,
            'assessment': self.assessment,
            'decision': self.decision,
            'evidence_tier': self.evidence_tier,
            'actual_domain': self.actual_domain,
        }


@dataclass(frozen=True)
class Scope1133RolesManifest:
    """Strict purpose-role manifest for the separate-review `scope-1133` supplement (never mixed into primary scores)."""
    version: str
    release_id: str
    excluded_from_primary_score: bool
    total_cases: int
    counts_by_role: Mapping[str, int]
    roles: Mapping[str, Scope1133RoleEntry]

    def to_dict(self) -> dict[str, Any]:
        return {
            'version': self.version,
            'release_id': self.release_id,
            'excluded_from_primary_score': self.excluded_from_primary_score,
            'total_cases': self.total_cases,
            'counts_by_role': dict(self.counts_by_role),
            'roles': {cid: entry.to_dict() for cid, entry in self.roles.items()},
        }


@dataclass(frozen=True)
class HygieneFinding:
    case_id: str
    category: str
    detail: str

    def to_dict(self) -> dict[str, str]:
        return {'case_id': self.case_id, 'category': self.category, 'detail': self.detail}


@dataclass(frozen=True)
class HygieneAuditResult:
    passed: bool
    checked_cases: int
    findings: tuple[HygieneFinding, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            'passed': self.passed,
            'checked_cases': self.checked_cases,
            'finding_count': len(self.findings),
            'findings': [f.to_dict() for f in self.findings],
        }


def is_place_kb_id(kb_id: str) -> bool:
    return kb_id.startswith('pl_')


def canonical_question_sha256(question: GoldQuestion) -> str:
    """Compute a deterministic canonical UTF-8 JSON SHA-256 digest for a `GoldQuestion`."""
    payload = json.dumps(
        question.to_dict(),
        ensure_ascii=False,
        sort_keys=True,
        separators=(',', ':'),
    ).encode('utf-8')
    return hashlib.sha256(payload).hexdigest()


def resolve_question_domains(
    question: GoldQuestion,
    *,
    kb_entries_by_id: Mapping[str, Any] | None = None,
    scope_roles: Scope1133RolesManifest | None = None,
) -> tuple[str, tuple[str, ...]]:
    """Resolve authoritative canonical `(primary_domain, domains)` using loaded KB / scope roles when available."""
    resolved: list[str] = []
    if kb_entries_by_id:
        for kid in question.required_kb_ids:
            entry = kb_entries_by_id.get(kid)
            if entry is not None:
                ed = getattr(entry, 'entry_domain', None)
                if isinstance(ed, str) and ed:
                    resolved.append(ed)
                    continue
            resolved.append(infer_canonical_domain(kid))
    elif scope_roles is not None and question.case_id in scope_roles.roles:
        resolved.append(scope_roles.roles[question.case_id].actual_domain)
    else:
        return question.primary_domain, question.domains

    deduped = tuple(dict.fromkeys(resolved))
    return (deduped[0] if deduped else question.primary_domain), deduped


def _apply_resolved_domains(
    question: GoldQuestion,
    *,
    kb_entries_by_id: Mapping[str, Any] | None = None,
    scope_roles: Scope1133RolesManifest | None = None,
) -> GoldQuestion:
    primary, domains = resolve_question_domains(
        question,
        kb_entries_by_id=kb_entries_by_id,
        scope_roles=scope_roles,
    )
    if primary == question.primary_domain and domains == question.domains:
        return question
    return GoldQuestion(
        case_id=question.case_id,
        lang=question.lang,
        history=question.history,
        user_query=question.user_query,
        scenario_tag=question.scenario_tag,
        required_kb_ids=question.required_kb_ids,
        must_include_facts=question.must_include_facts,
        must_not_hallucinate=question.must_not_hallucinate,
        compliance_redlines=question.compliance_redlines,
        difficulty=question.difficulty,
        primary_domain=primary,
        domains=domains,
        compliance_tags=question.compliance_tags,
    )


def infer_canonical_domain(kb_id: str) -> str:
    """Infer the canonical domain code (or `places_enrichment`) for a required KB ID."""
    if is_place_kb_id(kb_id):
        return PLACES_DOMAIN
    parts = kb_id.split('.')
    first = parts[0].strip()
    if first == 'safety':
        sub = parts[1].strip() if len(parts) >= 2 else ''
        slug = parts[2].strip() if len(parts) >= 3 else ''
        if sub in _WINTER_SAFETY_SUBTOPICS or 'xinjiang-tibet' in slug:
            return 'winter_ski_and_outdoor'
        return 'accessibility_senior_solo'
    if first in CANONICAL_DOMAIN_MAP:
        return CANONICAL_DOMAIN_MAP[first]
    first_norm = first.replace('-', '_')
    if first_norm in CANONICAL_DOMAIN_MAP:
        return CANONICAL_DOMAIN_MAP[first_norm]
    if len(parts) >= 2:
        second = parts[1].strip()
        if second in CANONICAL_DOMAIN_MAP:
            return CANONICAL_DOMAIN_MAP[second]
        second_norm = second.replace('-', '_')
        if second_norm in CANONICAL_DOMAIN_MAP:
            return CANONICAL_DOMAIN_MAP[second_norm]
    return first_norm


def classify_compliance_tags(redlines: Sequence[str]) -> tuple[str, ...]:
    joined = ' '.join(redlines)
    tags = [name for name, pat in _COMPLIANCE_TAG_PATTERNS if pat.search(joined)]
    if not tags:
        tags.append('general_safety')
    return tuple(tags)


def _reject_duplicate_json_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key, value in pairs:
        if key in out:
            raise DatasetValidationError(f'duplicate JSON key: {key!r}')
        out[key] = value
    return out


def _validate_non_empty_str(value: Any, *, field: str, context: str) -> str:
    if not isinstance(value, str) or not value.strip() or value != value.strip():
        raise DatasetValidationError(f'{context}: {field} must be a non-empty trimmed string')
    if _CONTROL_CHAR_RE.search(value):
        raise DatasetValidationError(f'{context}: {field} contains illegal control characters')
    return value


def _validate_str_list(
    value: Any,
    *,
    field: str,
    context: str,
    unique: bool = False,
) -> tuple[str, ...]:
    if not isinstance(value, list) or not value:
        raise DatasetValidationError(f'{context}: {field} must be a non-empty list of strings')
    cleaned: list[str] = []
    seen: set[str] = set()
    for idx, item in enumerate(value):
        s = _validate_non_empty_str(item, field=f'{field}[{idx}]', context=context)
        if unique and s in seen:
            raise DatasetValidationError(f'{context}: {field} contains duplicate entry {s!r}')
        seen.add(s)
        cleaned.append(s)
    return tuple(cleaned)


def validate_question_record(raw: Any, *, line_no: int = 0) -> GoldQuestion:
    """Validate and construct a frozen `GoldQuestion` from a parsed JSON object."""
    ctx = f'line {line_no}' if line_no else 'record'
    if not isinstance(raw, dict):
        raise DatasetValidationError(f'{ctx}: JSON row must be an object')
    keys = set(raw.keys())
    missing = sorted(REQUIRED_FIELDS - keys)
    extra = sorted(keys - REQUIRED_FIELDS)
    if missing or extra:
        raise DatasetValidationError(f'{ctx}: schema mismatch (missing={missing}, extra={extra})')

    case_id = _validate_non_empty_str(raw['case_id'], field='case_id', context=ctx)
    ctx = f'{ctx} ({case_id})'

    lang = _validate_non_empty_str(raw['lang'], field='lang', context=ctx)
    if lang not in VALID_LANGUAGES:
        raise DatasetValidationError(f'{ctx}: unsupported lang {lang!r}')

    difficulty = _validate_non_empty_str(raw['difficulty'], field='difficulty', context=ctx)
    if difficulty not in VALID_DIFFICULTIES:
        raise DatasetValidationError(f'{ctx}: unsupported difficulty {difficulty!r}')

    raw_history = raw['history']
    if not isinstance(raw_history, list):
        raise DatasetValidationError(f'{ctx}: history must be a list (empty allowed for single-turn)')
    turns: list[DialogueTurn] = []
    prev_role: str | None = None
    for idx, turn_raw in enumerate(raw_history):
        if not isinstance(turn_raw, dict) or set(turn_raw.keys()) != {'role', 'content'}:
            raise DatasetValidationError(f'{ctx}: history[{idx}] must have exact keys role, content')
        role = _validate_non_empty_str(turn_raw['role'], field=f'history[{idx}].role', context=ctx)
        if role not in VALID_ROLES:
            raise DatasetValidationError(f'{ctx}: history[{idx}].role invalid: {role!r}')
        if idx == 0 and role != 'user':
            raise DatasetValidationError(f'{ctx}: multi-turn history must begin with role="user"')
        if prev_role is not None and role == prev_role:
            raise DatasetValidationError(f'{ctx}: history[{idx}] repeats consecutive role {role!r}')
        content = _validate_non_empty_str(turn_raw['content'], field=f'history[{idx}].content', context=ctx)
        turns.append(DialogueTurn(role=role, content=content))
        prev_role = role
    if turns and turns[-1].role != 'assistant':
        raise DatasetValidationError(
            f'{ctx}: non-empty history must end with role="assistant" before final user_query'
        )

    user_query = _validate_non_empty_str(raw['user_query'], field='user_query', context=ctx)
    scenario_tag = _validate_non_empty_str(raw['scenario_tag'], field='scenario_tag', context=ctx)
    required_kb_ids = _validate_str_list(raw['required_kb_ids'], field='required_kb_ids', context=ctx, unique=True)
    must_include_facts = _validate_str_list(raw['must_include_facts'], field='must_include_facts', context=ctx)
    must_not_hallucinate = _validate_str_list(raw['must_not_hallucinate'], field='must_not_hallucinate', context=ctx)
    compliance_redlines = _validate_str_list(raw['compliance_redlines'], field='compliance_redlines', context=ctx)

    inferred_domains = tuple(dict.fromkeys(infer_canonical_domain(kid) for kid in required_kb_ids))
    primary_domain = inferred_domains[0]
    compliance_tags = classify_compliance_tags(compliance_redlines)

    return GoldQuestion(
        case_id=case_id,
        lang=lang,
        history=tuple(turns),
        user_query=user_query,
        scenario_tag=scenario_tag,
        required_kb_ids=required_kb_ids,
        must_include_facts=must_include_facts,
        must_not_hallucinate=must_not_hallucinate,
        compliance_redlines=compliance_redlines,
        difficulty=difficulty,
        primary_domain=primary_domain,
        domains=inferred_domains,
        compliance_tags=compliance_tags,
    )


def _infer_dataset_version(resolved: Path) -> str:
    if resolved == FULL_3924_DATASET_PATH.resolve():
        return DATASET_3924_VERSION
    if resolved == R17_NEW_DATASET_PATH.resolve():
        return DATASET_R17_NEW_VERSION
    if resolved == SCOPE_1133_DATASET_PATH.resolve():
        return SCOPE_1133_VERSION
    if resolved == FULL_2261_DATASET_PATH.resolve():
        return DATASET_2261_VERSION
    if resolved == R7_NEW_DATASET_PATH.resolve():
        return DATASET_R7_NEW_VERSION
    if resolved == FULL_715_DATASET_PATH.resolve():
        return DATASET_715_VERSION
    if resolved == R2_DELTA_DATASET_PATH.resolve():
        return DATASET_R2_DELTA_VERSION
    return DATASET_VERSION


def load_gold_dataset(
    path: str | Path | None = None,
    *,
    expected_count: int | None = None,
    version: str | None = None,
) -> GoldDataset:
    """Load and strictly validate a JSONL gold QA dataset (fail-closed)."""
    target = DEFAULT_DATASET_PATH if path is None else Path(path)
    if target.is_symlink():
        raise DatasetValidationError(f'dataset_symlink_forbidden:{target}')
    if not target.is_file():
        raise DatasetValidationError(f'dataset_not_found:{target}')
    raw_bytes = target.read_bytes()
    try:
        text = raw_bytes.decode('utf-8')
    except UnicodeError as exc:
        raise DatasetValidationError(f'invalid_utf8:{target}:{exc}') from exc

    questions: list[GoldQuestion] = []
    by_id: dict[str, GoldQuestion] = {}
    for line_no, raw_line in enumerate(text.splitlines(), 1):
        if not raw_line.strip():
            raise DatasetValidationError(f'{target}: blank line at line {line_no} is not allowed')
        try:
            obj = json.loads(raw_line, object_pairs_hook=_reject_duplicate_json_keys)
        except DatasetValidationError:
            raise
        except ValueError as exc:
            raise DatasetValidationError(f'{target}: line {line_no} invalid JSON: {exc}') from exc
        q = validate_question_record(obj, line_no=line_no)
        if q.case_id in by_id:
            raise DatasetValidationError(f'{target}: duplicate case_id {q.case_id!r} at line {line_no}')
        by_id[q.case_id] = q
        questions.append(q)

    if not questions:
        raise DatasetValidationError(f'{target}: dataset is empty')
    if expected_count is not None and len(questions) != expected_count:
        raise DatasetValidationError(
            f'{target}: expected {expected_count} questions, found {len(questions)}'
        )

    resolved = target.resolve()
    resolved_version = version if version is not None else _infer_dataset_version(resolved)
    return GoldDataset(
        version=resolved_version,
        path=resolved,
        sha256=hashlib.sha256(raw_bytes).hexdigest(),
        questions=tuple(questions),
        by_id=MappingProxyType(by_id),
    )


def load_gold_715_dataset(
    path: str | Path | None = None,
    *,
    expected_count: int | None = EXPECTED_GOLD_715_COUNT,
    merge_paths: Sequence[str | Path] | None = None,
) -> GoldDataset:
    """Load the cumulative 715-question gold dataset (or strictly merge multiple JSONL shards fail-closed)."""
    if merge_paths is None:
        target = FULL_715_DATASET_PATH if path is None else Path(path)
        return load_gold_dataset(target, expected_count=expected_count, version=DATASET_715_VERSION)

    paths = [Path(p) for p in merge_paths]
    if not paths:
        raise DatasetValidationError('merge_paths must be non-empty')

    questions: list[GoldQuestion] = []
    by_id: dict[str, GoldQuestion] = {}
    hasher = hashlib.sha256()
    for shard_path in paths:
        if shard_path.is_symlink():
            raise DatasetValidationError(f'dataset_symlink_forbidden:{shard_path}')
        if not shard_path.is_file():
            raise DatasetValidationError(f'dataset_not_found:{shard_path}')
        raw_bytes = shard_path.read_bytes()
        hasher.update(raw_bytes)
        shard = load_gold_dataset(shard_path)
        for q in shard.questions:
            if q.case_id in by_id:
                raise DatasetValidationError(
                    f'cross-file duplicate case_id {q.case_id!r} while merging {shard_path}'
                )
            by_id[q.case_id] = q
            questions.append(q)

    if not questions:
        raise DatasetValidationError('merged dataset is empty')
    if expected_count is not None and len(questions) != expected_count:
        raise DatasetValidationError(
            f'merged dataset: expected {expected_count} questions, found {len(questions)}'
        )

    return GoldDataset(
        version=DATASET_715_VERSION,
        path=paths[0].resolve(),
        sha256=hasher.hexdigest(),
        questions=tuple(questions),
        by_id=MappingProxyType(by_id),
    )


def load_gold_2261_dataset(
    path: str | Path | None = None,
    *,
    expected_count: int | None = EXPECTED_GOLD_2261_COUNT,
) -> GoldDataset:
    """Load and strictly validate the R7 judge-edition 2,261-question gold dataset (fail-closed)."""
    target = FULL_2261_DATASET_PATH if path is None else Path(path)
    return load_gold_dataset(target, expected_count=expected_count, version=DATASET_2261_VERSION)


def load_gold_3924_dataset(
    path: str | Path | None = None,
    *,
    expected_count: int | None = EXPECTED_GOLD_3924_COUNT,
) -> GoldDataset:
    """Load and strictly validate the R17 final 3,924-question primary gold dataset (fail-closed)."""
    target = FULL_3924_DATASET_PATH if path is None else Path(path)
    return load_gold_dataset(target, expected_count=expected_count, version=DATASET_3924_VERSION)


def _load_primary_3924_case_ids() -> frozenset[str]:
    """Read primary 3,924 case IDs strictly for disjointness checks (fail-closed on symlink)."""
    if FULL_3924_DATASET_PATH.is_symlink():
        raise DatasetValidationError(f'dataset_symlink_forbidden:{FULL_3924_DATASET_PATH}')
    if not FULL_3924_DATASET_PATH.is_file():
        return frozenset()
    ids: set[str] = set()
    for line_no, raw_line in enumerate(FULL_3924_DATASET_PATH.read_bytes().decode('utf-8').splitlines(), 1):
        if not raw_line.strip():
            raise DatasetValidationError(f'{FULL_3924_DATASET_PATH}: blank line at line {line_no} is not allowed')
        obj = json.loads(raw_line, object_pairs_hook=_reject_duplicate_json_keys)
        cid = obj.get('case_id')
        if isinstance(cid, str) and cid:
            ids.add(cid)
    return frozenset(ids)


def load_scope_1133_dataset(
    path: str | Path | None = None,
    *,
    expected_count: int | None = EXPECTED_SCOPE_1133_COUNT,
    primary_dataset: GoldDataset | None = None,
    roles_manifest: Scope1133RolesManifest | None = None,
    enforce_primary_disjoint: bool = True,
) -> GoldDataset:
    """Load the separate-review `scope-1133` supplement dataset (strictly isolated from primary 3,924 scores)."""
    target = SCOPE_1133_DATASET_PATH if path is None else Path(path)
    ds = load_gold_dataset(target, expected_count=expected_count, version=SCOPE_1133_VERSION)

    primary_ids: Collection[str] | None = None
    if primary_dataset is not None:
        primary_ids = primary_dataset.by_id.keys()
    elif enforce_primary_disjoint and FULL_3924_DATASET_PATH.is_file():
        primary_ids = _load_primary_3924_case_ids()

    if primary_ids is not None:
        overlap = sorted(set(ds.by_id.keys()) & set(primary_ids))
        if overlap:
            raise DatasetValidationError(
                f'{target}: separate-review scope-1133 must not overlap primary dataset (found {len(overlap)}: {overlap[:5]})'
            )

    # Resolve exact authoritative domains from `scope-1133-roles.v1.json` so filtering & stratification match entry_domain 1:1.
    effective_roles = roles_manifest
    if (
        effective_roles is None
        and SCOPE_1133_ROLES_PATH.is_file()
        and target.resolve() == SCOPE_1133_DATASET_PATH.resolve()
    ):
        effective_roles = load_scope_1133_roles(SCOPE_1133_ROLES_PATH, dataset=ds)
    if effective_roles is not None:
        resolved_qs = tuple(
            _apply_resolved_domains(q, scope_roles=effective_roles)
            for q in ds.questions
        )
        return GoldDataset(
            version=ds.version,
            path=ds.path,
            sha256=ds.sha256,
            questions=resolved_qs,
            by_id=MappingProxyType({q.case_id: q for q in resolved_qs}),
        )
    return ds


def validate_traveler_input_record(raw: Any, *, line_no: int = 0) -> TravelerInput:
    """Validate one blind traveler-input JSON object (strictly 4 fields, zero rubric leakage)."""
    ctx = f'line {line_no}' if line_no else 'traveler_input'
    if not isinstance(raw, dict):
        raise DatasetValidationError(f'{ctx}: JSON row must be an object')
    keys = set(raw.keys())
    missing = sorted(TRAVELER_INPUT_REQUIRED_FIELDS - keys)
    extra = sorted(keys - TRAVELER_INPUT_REQUIRED_FIELDS)
    if missing or extra:
        raise DatasetValidationError(f'{ctx}: traveler input schema mismatch (missing={missing}, extra={extra})')

    case_id = _validate_non_empty_str(raw['case_id'], field='case_id', context=ctx)
    ctx = f'{ctx} ({case_id})'
    lang = _validate_non_empty_str(raw['lang'], field='lang', context=ctx)
    if lang not in VALID_LANGUAGES:
        raise DatasetValidationError(f'{ctx}: unsupported lang {lang!r}')

    raw_history = raw['history']
    if not isinstance(raw_history, list):
        raise DatasetValidationError(f'{ctx}: history must be a list')
    turns: list[DialogueTurn] = []
    prev_role: str | None = None
    for idx, turn_raw in enumerate(raw_history):
        if not isinstance(turn_raw, dict) or set(turn_raw.keys()) != {'role', 'content'}:
            raise DatasetValidationError(f'{ctx}: history[{idx}] must have exact keys role, content')
        role = _validate_non_empty_str(turn_raw['role'], field=f'history[{idx}].role', context=ctx)
        if role not in VALID_ROLES:
            raise DatasetValidationError(f'{ctx}: history[{idx}].role invalid: {role!r}')
        if idx == 0 and role != 'user':
            raise DatasetValidationError(f'{ctx}: multi-turn history must begin with role="user"')
        if prev_role is not None and role == prev_role:
            raise DatasetValidationError(f'{ctx}: history[{idx}] repeats consecutive role {role!r}')
        content = _validate_non_empty_str(turn_raw['content'], field=f'history[{idx}].content', context=ctx)
        turns.append(DialogueTurn(role=role, content=content))
        prev_role = role
    if turns and turns[-1].role != 'assistant':
        raise DatasetValidationError(
            f'{ctx}: non-empty history must end with role="assistant" before final user_query'
        )
    user_query = _validate_non_empty_str(raw['user_query'], field='user_query', context=ctx)
    return TravelerInput(case_id=case_id, lang=lang, history=tuple(turns), user_query=user_query)


def load_traveler_inputs(
    path: str | Path | None = None,
    *,
    expected_count: int | None = None,
    dataset: GoldDataset | None = None,
) -> tuple[TravelerInput, ...]:
    """Load blind traveler-only inputs (fail-closed, rejecting symlinks, duplicates, or rubric drift)."""
    target = TRAVELER_INPUTS_2261_PATH if path is None else Path(path)
    if target.is_symlink():
        raise DatasetValidationError(f'traveler_inputs_symlink_forbidden:{target}')
    if not target.is_file():
        raise DatasetValidationError(f'traveler_inputs_not_found:{target}')
    try:
        text = target.read_bytes().decode('utf-8')
    except UnicodeError as exc:
        raise DatasetValidationError(f'invalid_utf8:{target}:{exc}') from exc

    rows: list[TravelerInput] = []
    seen: set[str] = set()
    for line_no, raw_line in enumerate(text.splitlines(), 1):
        if not raw_line.strip():
            raise DatasetValidationError(f'{target}: blank line at line {line_no} is not allowed')
        try:
            obj = json.loads(raw_line, object_pairs_hook=_reject_duplicate_json_keys)
        except DatasetValidationError:
            raise
        except ValueError as exc:
            raise DatasetValidationError(f'{target}: line {line_no} invalid JSON: {exc}') from exc
        row = validate_traveler_input_record(obj, line_no=line_no)
        if row.case_id in seen:
            raise DatasetValidationError(f'{target}: duplicate case_id {row.case_id!r} at line {line_no}')
        seen.add(row.case_id)
        rows.append(row)

    if not rows:
        raise DatasetValidationError(f'{target}: traveler inputs file is empty')
    if expected_count is not None and len(rows) != expected_count:
        raise DatasetValidationError(
            f'{target}: expected {expected_count} traveler inputs, found {len(rows)}'
        )
    if dataset is not None:
        if len(rows) != len(dataset.questions):
            raise DatasetValidationError(
                f'{target}: traveler input count ({len(rows)}) != dataset count ({len(dataset.questions)})'
            )
        for t_row, q_row in zip(rows, dataset.questions):
            if (
                t_row.case_id != q_row.case_id
                or t_row.lang != q_row.lang
                or t_row.history != q_row.history
                or t_row.user_query != q_row.user_query
            ):
                raise DatasetValidationError(
                    f'{target}: traveler input parity mismatch at case_id {q_row.case_id!r}'
                )
    return tuple(rows)


def load_traveler_inputs_3924(
    path: str | Path | None = None,
    *,
    expected_count: int | None = EXPECTED_GOLD_3924_COUNT,
    dataset: GoldDataset | None = None,
) -> tuple[TravelerInput, ...]:
    """Load blind traveler-only inputs for the R17 3,924 primary gold suite (fail-closed)."""
    target = TRAVELER_INPUTS_3924_PATH if path is None else Path(path)
    return load_traveler_inputs(target, expected_count=expected_count, dataset=dataset)


def load_scope_1133_inputs(
    path: str | Path | None = None,
    *,
    expected_count: int | None = EXPECTED_SCOPE_1133_COUNT,
    dataset: GoldDataset | None = None,
) -> tuple[TravelerInput, ...]:
    """Load blind traveler-only inputs for the separate-review `scope-1133` supplement (fail-closed)."""
    target = SCOPE_1133_INPUTS_PATH if path is None else Path(path)
    return load_traveler_inputs(target, expected_count=expected_count, dataset=dataset)


def load_r17_lineage_manifest(
    path: str | Path | None = None,
    *,
    dataset_3924: GoldDataset | None = None,
    dataset_2261: GoldDataset | None = None,
) -> R17LineageManifest:
    """Load and strictly validate the R17 2,261 -> 3,924 lineage & hold manifest (fail-closed)."""
    target = R17_LINEAGE_MANIFEST_PATH if path is None else Path(path)
    if target.is_symlink():
        raise DatasetValidationError(f'r17_lineage_manifest_symlink_forbidden:{target}')
    if not target.is_file():
        raise DatasetValidationError(f'r17_lineage_manifest_not_found:{target}')
    try:
        raw_text = target.read_bytes().decode('utf-8')
    except UnicodeError as exc:
        raise DatasetValidationError(f'invalid_utf8:{target}:{exc}') from exc
    try:
        parsed = json.loads(raw_text, object_pairs_hook=_reject_duplicate_json_keys)
    except DatasetValidationError:
        raise
    except ValueError as exc:
        raise DatasetValidationError(f'{target}: invalid JSON: {exc}') from exc
    if not isinstance(parsed, dict):
        raise DatasetValidationError(f'{target}: manifest root must be a JSON object')
    keys = set(parsed.keys())
    missing = sorted(R17_LINEAGE_MANIFEST_REQUIRED_FIELDS - keys)
    extra = sorted(keys - R17_LINEAGE_MANIFEST_REQUIRED_FIELDS)
    if missing or extra:
        raise DatasetValidationError(f'{target}: manifest schema mismatch (missing={missing}, extra={extra})')

    version = _validate_non_empty_str(parsed['version'], field='version', context=str(target))
    release_id = _validate_non_empty_str(parsed['release_id'], field='release_id', context=str(target))
    base_sha = _validate_non_empty_str(parsed['base_2261_sha256'], field='base_2261_sha256', context=str(target))
    primary_sha = _validate_non_empty_str(parsed['primary_3924_sha256'], field='primary_3924_sha256', context=str(target))

    raw_withheld = parsed['withheld_from_2261']
    if not isinstance(raw_withheld, dict) or not raw_withheld:
        raise DatasetValidationError(f'{target}: withheld_from_2261 must be a non-empty object')
    withheld_map: dict[str, WithheldCaseEntry] = {}
    for cid, entry in raw_withheld.items():
        c_id = _validate_non_empty_str(cid, field='withheld_from_2261.key', context=str(target))
        if not isinstance(entry, dict) or set(entry.keys()) != {'before_sha256', 'dependencies'}:
            raise DatasetValidationError(f'{target}: withheld_from_2261[{c_id}] invalid schema')
        before_sha = _validate_non_empty_str(entry['before_sha256'], field=f'withheld_from_2261[{c_id}].before_sha256', context=str(target))
        deps = _validate_str_list(entry['dependencies'], field=f'withheld_from_2261[{c_id}].dependencies', context=str(target), unique=True)
        withheld_map[c_id] = WithheldCaseEntry(case_id=c_id, before_sha256=before_sha, dependencies=deps)

    revised_ids = _validate_str_list(
        parsed['revised_from_2261_ids'], field='revised_from_2261_ids', context=str(target), unique=True,
    )
    earlier_held = _validate_str_list(
        parsed['earlier_held_place_question_ids'], field='earlier_held_place_question_ids', context=str(target), unique=True,
    )

    raw_held = parsed['r17_held_cases']
    if not isinstance(raw_held, dict) or not raw_held:
        raise DatasetValidationError(f'{target}: r17_held_cases must be a non-empty object')
    r17_held_cases: dict[str, tuple[str, ...]] = {}
    for cid, deps in raw_held.items():
        c_id = _validate_non_empty_str(cid, field='r17_held_cases.key', context=str(target))
        r17_held_cases[c_id] = _validate_str_list(deps, field=f'r17_held_cases[{c_id}]', context=str(target), unique=True)

    raw_pmap = parsed['r17_place_id_map']
    if not isinstance(raw_pmap, dict) or not raw_pmap:
        raise DatasetValidationError(f'{target}: r17_place_id_map must be a non-empty object')
    place_map: dict[str, str] = {}
    for canonical_id, legacy_id in raw_pmap.items():
        c_id = _validate_non_empty_str(canonical_id, field='r17_place_id_map.key', context=str(target))
        l_id = _validate_non_empty_str(legacy_id, field=f'r17_place_id_map[{c_id}]', context=str(target))
        if not is_place_kb_id(c_id) or not is_place_kb_id(l_id):
            raise DatasetValidationError(f'{target}: invalid place ID pair {c_id!r} -> {l_id!r}')
        place_map[c_id] = l_id

    add_count = parsed['additional_over_2261_count']
    if isinstance(add_count, bool) or not isinstance(add_count, int) or add_count < 1:
        raise DatasetValidationError(f'{target}: additional_over_2261_count must be positive int')

    for count_field, actual in (
        ('withheld_from_2261_count', len(withheld_map)),
        ('revised_from_2261_count', len(revised_ids)),
        ('r17_held_case_count', len(r17_held_cases)),
        ('earlier_held_place_question_count', len(earlier_held)),
        ('r17_mapped_place_count', len(place_map)),
    ):
        val = parsed[count_field]
        if isinstance(val, bool) or not isinstance(val, int) or val != actual:
            raise DatasetValidationError(f'{target}: {count_field}={val!r} does not match actual count {actual}')

    if dataset_2261 is not None:
        if dataset_2261.sha256 != base_sha:
            raise DatasetValidationError(f'{target}: base_2261_sha256 mismatch ({base_sha} != {dataset_2261.sha256})')
        for cid, w_entry in withheld_map.items():
            if cid not in dataset_2261.by_id:
                raise DatasetValidationError(f'{target}: withheld case {cid!r} missing from 2261 dataset')
            actual_before_sha = canonical_question_sha256(dataset_2261.by_id[cid])
            if w_entry.before_sha256 != actual_before_sha:
                raise DatasetValidationError(
                    f'{target}: withheld case {cid!r} before_sha256 mismatch ({w_entry.before_sha256} != {actual_before_sha})'
                )
        for cid in revised_ids:
            if cid not in dataset_2261.by_id:
                raise DatasetValidationError(f'{target}: revised case {cid!r} missing from 2261 dataset')

    if dataset_3924 is not None:
        if dataset_3924.sha256 != primary_sha:
            raise DatasetValidationError(f'{target}: primary_3924_sha256 mismatch ({primary_sha} != {dataset_3924.sha256})')
        for cid in withheld_map:
            if cid in dataset_3924.by_id:
                raise DatasetValidationError(f'{target}: withheld case {cid!r} must not appear in 3924 dataset')
        for cid in r17_held_cases:
            if cid in dataset_3924.by_id:
                raise DatasetValidationError(f'{target}: r17 held case {cid!r} must not appear in 3924 dataset')
        for cid in earlier_held:
            if cid in dataset_3924.by_id:
                raise DatasetValidationError(f'{target}: earlier held place case {cid!r} must not appear in 3924 dataset')
        for cid in revised_ids:
            if cid not in dataset_3924.by_id:
                raise DatasetValidationError(f'{target}: revised case {cid!r} missing from 3924 dataset')

    return R17LineageManifest(
        version=version,
        release_id=release_id,
        base_2261_sha256=base_sha,
        primary_3924_sha256=primary_sha,
        withheld_from_2261_count=len(withheld_map),
        withheld_from_2261=MappingProxyType(withheld_map),
        revised_from_2261_count=len(revised_ids),
        revised_from_2261_ids=revised_ids,
        additional_over_2261_count=add_count,
        r17_held_case_count=len(r17_held_cases),
        r17_held_cases=MappingProxyType(r17_held_cases),
        earlier_held_place_question_count=len(earlier_held),
        earlier_held_place_question_ids=earlier_held,
        r17_mapped_place_count=len(place_map),
        r17_place_id_map=MappingProxyType(place_map),
    )


def load_scope_1133_roles(
    path: str | Path | None = None,
    *,
    dataset: GoldDataset | None = None,
) -> Scope1133RolesManifest:
    """Load and strictly validate the separate-review `scope-1133` purpose-role manifest (fail-closed)."""
    target = SCOPE_1133_ROLES_PATH if path is None else Path(path)
    if target.is_symlink():
        raise DatasetValidationError(f'scope_1133_roles_symlink_forbidden:{target}')
    if not target.is_file():
        raise DatasetValidationError(f'scope_1133_roles_not_found:{target}')
    try:
        raw_text = target.read_bytes().decode('utf-8')
    except UnicodeError as exc:
        raise DatasetValidationError(f'invalid_utf8:{target}:{exc}') from exc
    try:
        parsed = json.loads(raw_text, object_pairs_hook=_reject_duplicate_json_keys)
    except DatasetValidationError:
        raise
    except ValueError as exc:
        raise DatasetValidationError(f'{target}: invalid JSON: {exc}') from exc
    if not isinstance(parsed, dict):
        raise DatasetValidationError(f'{target}: roles manifest root must be a JSON object')
    keys = set(parsed.keys())
    missing = sorted(SCOPE_1133_ROLES_MANIFEST_REQUIRED_FIELDS - keys)
    extra = sorted(keys - SCOPE_1133_ROLES_MANIFEST_REQUIRED_FIELDS)
    if missing or extra:
        raise DatasetValidationError(f'{target}: roles manifest schema mismatch (missing={missing}, extra={extra})')

    version = _validate_non_empty_str(parsed['version'], field='version', context=str(target))
    release_id = _validate_non_empty_str(parsed['release_id'], field='release_id', context=str(target))
    excluded = parsed['excluded_from_primary_score']
    if excluded is not True:
        raise DatasetValidationError(f'{target}: excluded_from_primary_score must be strictly True')

    raw_roles = parsed['roles']
    if not isinstance(raw_roles, dict) or not raw_roles:
        raise DatasetValidationError(f'{target}: roles must be a non-empty object')
    roles_map: dict[str, Scope1133RoleEntry] = {}
    actual_role_counts: Counter[str] = Counter()
    for cid, raw_entry in raw_roles.items():
        c_id = _validate_non_empty_str(cid, field='roles.key', context=str(target))
        if not isinstance(raw_entry, dict):
            raise DatasetValidationError(f'{target}: roles[{c_id}] must be an object')
        ekeys = set(raw_entry.keys())
        emiss = sorted(SCOPE_1133_ROLE_ENTRY_REQUIRED_FIELDS - ekeys)
        eextra = sorted(ekeys - SCOPE_1133_ROLE_ENTRY_REQUIRED_FIELDS)
        if emiss or eextra:
            raise DatasetValidationError(
                f'{target}: roles[{c_id}] schema mismatch (missing={emiss}, extra={eextra})'
            )
        source_id = _validate_non_empty_str(raw_entry['source_id'], field=f'roles[{c_id}].source_id', context=str(target))
        role = _validate_non_empty_str(raw_entry['role'], field=f'roles[{c_id}].role', context=str(target))
        if role not in VALID_SCOPE_1133_ROLES:
            raise DatasetValidationError(f'{target}: roles[{c_id}].role invalid: {role!r}')
        assessment = _validate_non_empty_str(raw_entry['assessment'], field=f'roles[{c_id}].assessment', context=str(target))
        decision = _validate_non_empty_str(raw_entry['decision'], field=f'roles[{c_id}].decision', context=str(target))
        tier = _validate_non_empty_str(raw_entry['evidence_tier'], field=f'roles[{c_id}].evidence_tier', context=str(target))
        if tier not in ('S1', 'S2', 'S3'):
            raise DatasetValidationError(f'{target}: roles[{c_id}].evidence_tier invalid: {tier!r}')
        actual_domain = _validate_non_empty_str(raw_entry['actual_domain'], field=f'roles[{c_id}].actual_domain', context=str(target))
        roles_map[c_id] = Scope1133RoleEntry(
            case_id=c_id,
            source_id=source_id,
            role=role,
            assessment=assessment,
            decision=decision,
            evidence_tier=tier,
            actual_domain=actual_domain,
        )
        actual_role_counts[role] += 1

    total_cases = parsed['total_cases']
    if isinstance(total_cases, bool) or not isinstance(total_cases, int) or total_cases != len(roles_map):
        raise DatasetValidationError(f'{target}: total_cases={total_cases!r} != {len(roles_map)}')
    raw_counts = parsed['counts_by_role']
    if not isinstance(raw_counts, dict) or dict(raw_counts) != dict(sorted(actual_role_counts.items())):
        raise DatasetValidationError(
            f'{target}: counts_by_role mismatch ({raw_counts!r} != {dict(sorted(actual_role_counts.items()))!r})'
        )

    if dataset is not None:
        if set(roles_map.keys()) != set(dataset.by_id.keys()):
            raise DatasetValidationError(
                f'{target}: roles keys ({len(roles_map)}) do not match scope-1133 dataset keys ({len(dataset.by_id)})'
            )

    return Scope1133RolesManifest(
        version=version,
        release_id=release_id,
        excluded_from_primary_score=True,
        total_cases=len(roles_map),
        counts_by_role=MappingProxyType(dict(sorted(actual_role_counts.items()))),
        roles=MappingProxyType(roles_map),
    )


def load_pending_place_ingest_manifest(
    path: str | Path | None = None,
    *,
    dataset: GoldDataset | None = None,
) -> PendingPlaceIngestManifest:
    """Load and strictly validate the R7 `pending_place_ingest` compatibility manifest (fail-closed)."""
    target = PENDING_PLACE_INGEST_MANIFEST_PATH if path is None else Path(path)
    if target.is_symlink():
        raise DatasetValidationError(f'pending_places_manifest_symlink_forbidden:{target}')
    if not target.is_file():
        raise DatasetValidationError(f'pending_places_manifest_not_found:{target}')
    try:
        raw_text = target.read_bytes().decode('utf-8')
    except UnicodeError as exc:
        raise DatasetValidationError(f'invalid_utf8:{target}:{exc}') from exc
    try:
        parsed = json.loads(raw_text, object_pairs_hook=_reject_duplicate_json_keys)
    except DatasetValidationError:
        raise
    except ValueError as exc:
        raise DatasetValidationError(f'{target}: invalid JSON: {exc}') from exc
    if not isinstance(parsed, dict):
        raise DatasetValidationError(f'{target}: manifest root must be a JSON object')
    keys = set(parsed.keys())
    missing = sorted(PENDING_PLACE_MANIFEST_REQUIRED_FIELDS - keys)
    extra = sorted(keys - PENDING_PLACE_MANIFEST_REQUIRED_FIELDS)
    if missing or extra:
        raise DatasetValidationError(f'{target}: manifest schema mismatch (missing={missing}, extra={extra})')

    version = _validate_non_empty_str(parsed['version'], field='version', context=str(target))
    release_id = _validate_non_empty_str(parsed['release_id'], field='release_id', context=str(target))
    held_ids = _validate_str_list(
        parsed['held_isolated_question_ids'], field='held_isolated_question_ids', context=str(target), unique=True,
    )
    pending_q_ids = _validate_str_list(
        parsed['pending_place_question_ids'], field='pending_place_question_ids', context=str(target), unique=True,
    )
    raw_map = parsed['pending_place_id_map']
    if not isinstance(raw_map, dict) or not raw_map:
        raise DatasetValidationError(f'{target}: pending_place_id_map must be a non-empty object')
    place_id_map: dict[str, str] = {}
    for canonical_id, legacy_id in raw_map.items():
        c_id = _validate_non_empty_str(canonical_id, field='pending_place_id_map.key', context=str(target))
        l_id = _validate_non_empty_str(legacy_id, field=f'pending_place_id_map[{c_id}]', context=str(target))
        if not is_place_kb_id(c_id) or not is_place_kb_id(l_id):
            raise DatasetValidationError(f'{target}: invalid place ID pair {c_id!r} -> {l_id!r}')
        place_id_map[c_id] = l_id

    for count_field, actual in (
        ('pending_place_count', len(place_id_map)),
        ('pending_place_question_count', len(pending_q_ids)),
        ('held_isolated_question_count', len(held_ids)),
    ):
        val = parsed[count_field]
        if isinstance(val, bool) or not isinstance(val, int) or val != actual:
            raise DatasetValidationError(f'{target}: {count_field}={val!r} does not match actual count {actual}')

    if dataset is not None:
        for cid in pending_q_ids:
            if cid not in dataset.by_id:
                raise DatasetValidationError(f'{target}: pending_place_question_id {cid!r} missing from dataset')
        for cid in held_ids:
            if cid in dataset.by_id:
                raise DatasetValidationError(f'{target}: held_isolated_question_id {cid!r} must not be in judge dataset')

    return PendingPlaceIngestManifest(
        version=version,
        release_id=release_id,
        pending_place_count=len(place_id_map),
        pending_place_question_count=len(pending_q_ids),
        held_isolated_question_count=len(held_ids),
        held_isolated_question_ids=held_ids,
        pending_place_question_ids=pending_q_ids,
        pending_place_id_map=MappingProxyType(place_id_map),
    )


def load_active_place_ids(places_root: str | Path | None = None) -> frozenset[str]:
    """Read active place IDs from top-level `knowledge/places/*.v1.json` (excluding `candidates/` and `dev/`)."""
    target = DEFAULT_PLACES_ROOT if places_root is None else Path(places_root)
    if target.is_symlink():
        raise DatasetValidationError(f'places_root_symlink_forbidden:{target}')
    if not target.is_dir():
        raise DatasetValidationError(f'places_root_not_found:{target}')

    place_ids: set[str] = set()
    for pack_path in sorted(target.glob('*.v1.json')):
        if pack_path.is_symlink():
            raise DatasetValidationError(f'places_pack_symlink_forbidden:{pack_path}')
        if not pack_path.is_file():
            continue
        try:
            parsed = json.loads(pack_path.read_bytes().decode('utf-8'))
        except (UnicodeError, ValueError) as exc:
            raise DatasetValidationError(f'{pack_path}: invalid places JSON: {exc}') from exc
        if not isinstance(parsed, dict):
            continue
        for item in (parsed.get('places') or ()):
            if isinstance(item, Mapping):
                pid = item.get('id')
                if isinstance(pid, str) and is_place_kb_id(pid):
                    place_ids.add(pid)
    return frozenset(place_ids)


def classify_ingest_partition(
    question: GoldQuestion,
    *,
    domain_kb_ids: Collection[str],
    active_place_ids: Collection[str],
) -> str:
    """Classify a `GoldQuestion` into its exact pre/post-ingest readiness partition."""
    has_pending_domain = any(kid not in domain_kb_ids for kid in question.domain_kb_ids)
    has_pending_place = any(kid not in active_place_ids for kid in question.place_kb_ids)
    if has_pending_place and has_pending_domain:
        return 'pending_place_and_domain'
    if has_pending_place:
        return 'pending_place_ingest'
    if has_pending_domain:
        return 'pending_domain_ingest'
    if question.place_kb_ids and question.domain_kb_ids:
        return 'verifiable_places_and_domain'
    if question.place_kb_ids:
        return 'verifiable_places'
    return 'verifiable_domain'


def partition_questions(
    questions: Sequence[GoldQuestion],
    *,
    domain_kb_ids: Collection[str],
    active_place_ids: Collection[str],
) -> dict[str, list[GoldQuestion]]:
    """Partition questions deterministically by ingest readiness against current domain & place corpora."""
    grouped: dict[str, list[GoldQuestion]] = {
        'verifiable_domain': [],
        'verifiable_places': [],
        'verifiable_places_and_domain': [],
        'pending_domain_ingest': [],
        'pending_place_ingest': [],
        'pending_place_and_domain': [],
    }
    for q in questions:
        part = classify_ingest_partition(
            q,
            domain_kb_ids=domain_kb_ids,
            active_place_ids=active_place_ids,
        )
        grouped[part].append(q)
    return grouped


def validate_matched_pair_record(raw: Any, *, index: int = 0) -> ContrastivePairGroup:
    """Validate and construct a frozen `ContrastivePairGroup` from a parsed JSON object."""
    ctx = f'pair[{index}]'
    if not isinstance(raw, dict):
        raise DatasetValidationError(f'{ctx}: matched pair entry must be an object')
    keys = set(raw.keys())
    missing = sorted(MATCHED_PAIR_REQUIRED_FIELDS - keys)
    extra = sorted(keys - MATCHED_PAIR_REQUIRED_FIELDS)
    if missing or extra:
        raise DatasetValidationError(f'{ctx}: schema mismatch (missing={missing}, extra={extra})')

    family = _validate_non_empty_str(raw['family'], field='family', context=ctx)
    ctx = f'{ctx} ({family})'
    expected = _validate_non_empty_str(raw['expected'], field='expected', context=ctx)
    if expected not in VALID_CONTRASTIVE_EXPECTATIONS:
        raise DatasetValidationError(
            f'{ctx}: expected must be one of {sorted(VALID_CONTRASTIVE_EXPECTATIONS)}, got {expected!r}'
        )
    why = _validate_non_empty_str(raw['why'], field='why', context=ctx)
    case_ids = _validate_str_list(raw['case_ids'], field='case_ids', context=ctx, unique=True)
    if len(case_ids) != 2:
        raise DatasetValidationError(f'{ctx}: case_ids must contain exactly 2 distinct case IDs, got {len(case_ids)}')

    return ContrastivePairGroup(
        family=family,
        expected=expected,
        why=why,
        case_ids=(case_ids[0], case_ids[1]),
    )


def load_matched_pairs(
    path: str | Path | None = None,
    *,
    dataset: GoldDataset | None = None,
    expected_count: int | None = None,
) -> tuple[ContrastivePairGroup, ...]:
    """Load and strictly validate contrastive matched-pair group definitions (fail-closed)."""
    target = DEFAULT_MATCHED_PAIRS_PATH if path is None else Path(path)
    if target.is_symlink():
        raise DatasetValidationError(f'matched_pairs_symlink_forbidden:{target}')
    if not target.is_file():
        raise DatasetValidationError(f'matched_pairs_not_found:{target}')
    try:
        raw_text = target.read_bytes().decode('utf-8')
    except UnicodeError as exc:
        raise DatasetValidationError(f'invalid_utf8:{target}:{exc}') from exc
    try:
        parsed = json.loads(raw_text, object_pairs_hook=_reject_duplicate_json_keys)
    except DatasetValidationError:
        raise
    except ValueError as exc:
        raise DatasetValidationError(f'{target}: invalid JSON: {exc}') from exc

    if not isinstance(parsed, list) or not parsed:
        raise DatasetValidationError(f'{target}: matched pairs must be a non-empty JSON array')

    groups: list[ContrastivePairGroup] = []
    seen_families: set[str] = set()
    seen_case_ids: set[str] = set()
    for idx, item in enumerate(parsed):
        group = validate_matched_pair_record(item, index=idx)
        if group.family in seen_families:
            raise DatasetValidationError(f'{target}: duplicate contrastive family {group.family!r}')
        seen_families.add(group.family)
        for cid in group.case_ids:
            if cid in seen_case_ids:
                raise DatasetValidationError(f'{target}: duplicate case_id {cid!r} across matched pairs')
            if dataset is not None and cid not in dataset.by_id:
                raise DatasetValidationError(
                    f'{target}: matched pair {group.family!r} references missing case_id {cid!r}'
                )
            seen_case_ids.add(cid)
        groups.append(group)

    if expected_count is not None and len(groups) != expected_count:
        raise DatasetValidationError(
            f'{target}: expected {expected_count} contrastive groups, found {len(groups)}'
        )

    return tuple(groups)


def load_matched_pairs_61(
    path: str | Path | None = None,
    *,
    dataset: GoldDataset | None = None,
    expected_count: int | None = EXPECTED_CONTRASTIVE_61_GROUP_COUNT,
) -> tuple[ContrastivePairGroup, ...]:
    """Load and strictly validate all 61 R17 contrastive matched-pair families (core 8 + 53 R17 pairs)."""
    target = MATCHED_PAIRS_61_PATH if path is None else Path(path)
    return load_matched_pairs(target, dataset=dataset, expected_count=expected_count)


def _passes_luhn(digits: str) -> bool:
    if not (13 <= len(digits) <= 19) or not digits.isdigit():
        return False
    total = 0
    reverse_digits = digits[::-1]
    for idx, ch in enumerate(reverse_digits):
        d = int(ch)
        if idx % 2 == 1:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return total % 10 == 0


def audit_question_hygiene(question: GoldQuestion) -> list[HygieneFinding]:
    """Scan a single `GoldQuestion` for personal PII, secrets, or real-user private chat leaks."""
    findings: list[HygieneFinding] = []
    cid = question.case_id
    raw_text = '\n'.join((
        *(turn.content for turn in question.history),
        question.user_query,
        *question.must_include_facts,
        *question.must_not_hallucinate,
        *question.compliance_redlines,
    ))
    all_text = normalize_for_safety_scan(raw_text)

    for email in _EMAIL_RE.findall(all_text):
        low = email.lower()
        if low in ALLOWED_PUBLIC_INSTITUTIONAL_EMAILS:
            continue
        domain = low.split('@', 1)[1]
        if domain in _PERSONAL_EMAIL_DOMAINS:
            findings.append(HygieneFinding(cid, 'personal_email', f'personal email domain: {email}'))
        else:
            findings.append(HygieneFinding(cid, 'unverified_email', f'unlisted email address: {email}'))

    for m in _CN_MOBILE_RE.finditer(all_text):
        digits = re.sub(r'\D', '', m.group(0))
        norm_full = digits if digits.startswith('86') else '86' + digits
        if norm_full not in ALLOWED_PUBLIC_INSTITUTIONAL_MOBILES:
            findings.append(HygieneFinding(cid, 'personal_mobile', f'unlisted mobile number: {m.group(0)}'))

    if _CN_ID_18_RE.search(all_text):
        findings.append(HygieneFinding(cid, 'cn_national_id', '18-digit China national ID pattern detected'))
    if _SSN_RE.search(all_text):
        findings.append(HygieneFinding(cid, 'us_ssn', 'SSN pattern detected'))
    if _PASSPORT_NUMBER_RE.search(all_text):
        findings.append(HygieneFinding(cid, 'passport_number', 'passport number pattern detected'))

    for m in _CARD_CANDIDATE_RE.finditer(all_text):
        digits = re.sub(r'\D', '', m.group(0))
        # Exclude known international phone patterns prefixed with country code (+86 / 86 + landline)
        if digits.startswith('86') and len(digits) in (12, 13):
            continue
        if _passes_luhn(digits):
            findings.append(HygieneFinding(cid, 'payment_card_number', 'Luhn-valid 13-19 digit card pattern detected'))

    if _JWT_RE.search(all_text):
        findings.append(HygieneFinding(cid, 'jwt_secret', 'JWT token detected'))
    if _SECRET_TOKEN_RE.search(all_text):
        findings.append(HygieneFinding(cid, 'api_or_private_key', 'API key or private key marker detected'))
    if _PRIVATE_CHAT_LEAK_RE.search(all_text):
        findings.append(HygieneFinding(cid, 'private_chat_leak', 'private chat/user identifier marker detected'))
    for m in _PLAINTEXT_HTTP_RE.finditer(all_text):
        findings.append(HygieneFinding(cid, 'plaintext_http_url', f'plaintext http:// external link detected: {m.group(0)}'))
    if _RETIRED_VENDOR_RE.search(all_text):
        findings.append(HygieneFinding(cid, 'retired_vendor_reference', 'retired vendor reference detected'))
    if _FORBIDDEN_SOURCE_OR_LICENSE_RE.search(all_text):
        findings.append(HygieneFinding(cid, 'forbidden_source_or_license', 'forbidden source/license marker detected'))

    traveler_text = normalize_for_safety_scan('\n'.join((
        *(turn.content for turn in question.history),
        question.user_query,
    )))
    if _TRAVELER_INTERNAL_TERM_RE.search(traveler_text):
        findings.append(HygieneFinding(cid, 'internal_term_in_traveler_field', 'internal audit/schema term leaked into traveler field'))

    return findings


def audit_dataset_hygiene(dataset: GoldDataset | Sequence[GoldQuestion]) -> HygieneAuditResult:
    """Run zero-PII / zero-private-chat / zero-secret audit across all questions."""
    questions = dataset.questions if isinstance(dataset, GoldDataset) else tuple(dataset)
    findings: list[HygieneFinding] = []
    for q in questions:
        findings.extend(audit_question_hygiene(q))
    return HygieneAuditResult(
        passed=len(findings) == 0,
        checked_cases=len(questions),
        findings=tuple(findings),
    )


def filter_questions(
    questions: Sequence[GoldQuestion],
    *,
    domains: Iterable[str] | None = None,
    langs: Iterable[str] | None = None,
    difficulties: Iterable[str] | None = None,
    compliance_tags: Iterable[str] | None = None,
    multi_turn_only: bool = False,
    include_places: bool = True,
    kb_entries_by_id: Mapping[str, Any] | None = None,
    scope_roles: Scope1133RolesManifest | None = None,
) -> list[GoldQuestion]:
    """Filter questions by domain, language, difficulty, compliance tag, or turn structure."""
    domain_set = {CANONICAL_DOMAIN_MAP.get(d.strip(), d.strip()) for d in domains} if domains else None
    lang_set = {l.strip() for l in langs} if langs else None
    diff_set = {d.strip() for d in difficulties} if difficulties else None
    tag_set = {t.strip() for t in compliance_tags} if compliance_tags else None

    out: list[GoldQuestion] = []
    for raw_q in questions:
        q = (
            _apply_resolved_domains(raw_q, kb_entries_by_id=kb_entries_by_id, scope_roles=scope_roles)
            if (kb_entries_by_id is not None or scope_roles is not None)
            else raw_q
        )
        if multi_turn_only and not q.is_multi_turn:
            continue
        if not include_places and q.primary_domain == PLACES_DOMAIN:
            continue
        if domain_set is not None and not (domain_set & set(q.domains)):
            continue
        if lang_set is not None and q.lang not in lang_set:
            continue
        if diff_set is not None and q.difficulty not in diff_set:
            continue
        if tag_set is not None and not (tag_set & set(q.compliance_tags)):
            continue
        out.append(q)
    return out


_STRATIFY_ATTRS = frozenset(('primary_domain', 'lang', 'difficulty'))


def stratified_sample(
    questions: Sequence[GoldQuestion],
    limit: int,
    *,
    by: Sequence[str] = ('primary_domain',),
    seed: int = 42,
    kb_entries_by_id: Mapping[str, Any] | None = None,
    scope_roles: Scope1133RolesManifest | None = None,
) -> list[GoldQuestion]:
    """Deterministically draw a stratified sample preserving representation across strata.

    Uses proportional floor allocation + seeded largest-remainder / round-robin allocation so even
    small limits (e.g., `limit=40`) cover all strata cleanly and reproducibly.
    """
    if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1:
        raise ValueError(f'limit must be a positive integer, got {limit!r}')
    if not questions:
        return []
    resolved_questions = (
        [_apply_resolved_domains(q, kb_entries_by_id=kb_entries_by_id, scope_roles=scope_roles) for q in questions]
        if (kb_entries_by_id is not None or scope_roles is not None)
        else list(questions)
    )
    if limit >= len(resolved_questions):
        return resolved_questions
    if not by:
        rng = random.Random(seed)
        indices = sorted(rng.sample(range(len(resolved_questions)), limit))
        return [resolved_questions[i] for i in indices]

    for field in by:
        if field not in _STRATIFY_ATTRS:
            raise ValueError(f'unsupported stratify dimension {field!r}; expected subset of {sorted(_STRATIFY_ATTRS)}')

    buckets: dict[tuple[str, ...], list[GoldQuestion]] = defaultdict(list)
    for q in resolved_questions:
        key = tuple(getattr(q, field) for field in by)
        buckets[key].append(q)

    rng = random.Random(seed)
    ordered_keys = sorted(buckets.keys())
    for key in ordered_keys:
        rng.shuffle(buckets[key])

    total = len(resolved_questions)
    quotas: dict[tuple[str, ...], int] = {}
    remainders: list[tuple[float, str, tuple[str, ...]]] = []

    if limit >= len(ordered_keys):
        # Guarantee at least 1 sample from every stratum when budget permits.
        for key in ordered_keys:
            exact = (len(buckets[key]) * limit) / total
            base = max(1, min(len(buckets[key]), int(exact)))
            quotas[key] = base
        # Adjust if floor+1 exceeded limit or fell short.
        current = sum(quotas.values())
        if current > limit:
            # Trim from largest strata with quota > 1 first.
            reducible = sorted(
                (k for k in ordered_keys if quotas[k] > 1),
                key=lambda k: (-quotas[k], k),
            )
            idx = 0
            while current > limit and reducible:
                k = reducible[idx % len(reducible)]
                if quotas[k] > 1:
                    quotas[k] -= 1
                    current -= 1
                idx += 1
                reducible = [rk for rk in reducible if quotas[rk] > 1]
        elif current < limit:
            for key in ordered_keys:
                exact = (len(buckets[key]) * limit) / total
                remainders.append((exact - quotas[key], '|'.join(key), key))
            remainders.sort(key=lambda item: (-item[0], item[1]))
            for _, _, key in remainders:
                if current >= limit:
                    break
                if quotas[key] < len(buckets[key]):
                    quotas[key] += 1
                    current += 1
            # Fill any residual slots round-robin across non-exhausted buckets.
            while current < limit:
                progressed = False
                for key in ordered_keys:
                    if current >= limit:
                        break
                    if quotas[key] < len(buckets[key]):
                        quotas[key] += 1
                        current += 1
                        progressed = True
                if not progressed:
                    break
    else:
        # Budget smaller than stratum count: pick top strata by size deterministically.
        ranked = sorted(ordered_keys, key=lambda k: (-len(buckets[k]), k))
        for key in ranked[:limit]:
            quotas[key] = 1

    chosen_ids: set[str] = set()
    for key in ordered_keys:
        take = quotas.get(key, 0)
        for q in buckets[key][:take]:
            chosen_ids.add(q.case_id)

    # Preserve original dataset order for stable diffs and human-readable reports.
    return [q for q in resolved_questions if q.case_id in chosen_ids]


def summarize_dataset(
    dataset: GoldDataset,
    *,
    matched_pairs: Sequence[ContrastivePairGroup] | None = None,
    domain_kb_ids: Collection[str] | None = None,
    active_place_ids: Collection[str] | None = None,
    kb_entries_by_id: Mapping[str, Any] | None = None,
    scope_roles: Scope1133RolesManifest | None = None,
) -> dict[str, Any]:
    """Produce a deterministic statistical summary of the loaded gold dataset."""
    qs = (
        tuple(_apply_resolved_domains(q, kb_entries_by_id=kb_entries_by_id, scope_roles=scope_roles) for q in dataset.questions)
        if (kb_entries_by_id is not None or scope_roles is not None)
        else dataset.questions
    )
    by_domain = Counter(q.primary_domain for q in qs)
    by_lang = Counter(q.lang for q in qs)
    by_difficulty = Counter(q.difficulty for q in qs)
    by_history_turns = Counter(len(q.history) for q in qs)
    by_compliance_tag = Counter(tag for q in qs for tag in q.compliance_tags)
    total_req_ids = sum(len(q.required_kb_ids) for q in qs)
    domain_req_ids = sum(len(q.domain_kb_ids) for q in qs)
    place_req_ids = sum(len(q.place_kb_ids) for q in qs)
    unique_req_ids = len({kid for q in qs for kid in q.required_kb_ids})
    hygiene = audit_dataset_hygiene(dataset)

    summary: dict[str, Any] = {
        'version': dataset.version,
        'path': str(dataset.path),
        'sha256': dataset.sha256,
        'total_questions': len(qs),
        'multi_turn_questions': sum(1 for q in qs if q.is_multi_turn),
        'single_turn_questions': sum(1 for q in qs if not q.is_multi_turn),
        'history_length_distribution': dict(sorted((str(k), v) for k, v in by_history_turns.items())),
        'required_kb_id_mentions': total_req_ids,
        'required_kb_id_unique': unique_req_ids,
        'required_domain_kb_id_mentions': domain_req_ids,
        'required_place_kb_id_mentions': place_req_ids,
        'by_primary_domain': dict(by_domain.most_common()),
        'by_lang': dict(by_lang.most_common()),
        'by_difficulty': dict(by_difficulty.most_common()),
        'by_compliance_tag': dict(by_compliance_tag.most_common()),
        'hygiene_audit': hygiene.to_dict(),
    }
    if matched_pairs is not None:
        present_pairs = [
            g for g in matched_pairs
            if g.case_ids[0] in dataset.by_id and g.case_ids[1] in dataset.by_id
        ]
        by_expected = Counter(g.expected for g in present_pairs)
        summary['contrastive_groups'] = {
            'configured_groups': len(matched_pairs),
            'present_complete_groups': len(present_pairs),
            'by_expected': dict(sorted(by_expected.items())),
            'paired_cases': len(present_pairs) * 2,
            'effective_traveler_families': len(qs) - len(present_pairs),
        }
    if domain_kb_ids is not None and active_place_ids is not None:
        partitions = partition_questions(
            qs,
            domain_kb_ids=domain_kb_ids,
            active_place_ids=active_place_ids,
        )
        verifiable_total = (
            len(partitions['verifiable_domain'])
            + len(partitions['verifiable_places'])
            + len(partitions['verifiable_places_and_domain'])
        )
        summary['ingest_partitions'] = {
            'verifiable_cases': verifiable_total,
            'pending_domain_ingest_cases': len(partitions['pending_domain_ingest']),
            'pending_place_ingest_cases': len(partitions['pending_place_ingest']),
            'pending_place_and_domain_cases': len(partitions['pending_place_and_domain']),
            'by_partition': {k: len(v) for k, v in partitions.items() if v},
        }
    return summary
