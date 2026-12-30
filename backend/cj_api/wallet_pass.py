"""Build 113-B (#2969): Zero-PII Apple Wallet (.pkpass) 4-Card Offline Survival Kit generator.

Hard privacy, safety & compliance invariants (fail-closed):
  1. Feature Switch (Fail-Closed):
     - `CJ_WALLET_PASS_ENABLED` defaults strictly to `'off'`. Any value other than `'on'` fails closed.
     - Reads `CJ_WALLET_PASS_TYPE_ID` / `CJ_WALLET_TEAM_ID` from env when provided.
  2. Lock-Screen Zero-PII Redline (`assert_zero_pii_pass_payload`):
     - Apple Wallet passes can be viewed on the iOS Lock Screen WITHOUT unlocking the device.
     - Unified normalization: NFKC + strip ALL Unicode `Cf` / CGJ (`U+034F`) / variation selectors
       (`U+FE00..U+FE0F`, `U+E0100..U+E01EF`) / Default_Ignorable code points + dash unification +
       Cyrillic/Greek homoglyph folding + whitespace-collapsed secondary scan.
     - Strictly blocks passports (unlabeled `[A-Z][0-9]{8}` / `[A-Z]{2}[0-9]{7}` / German alphanumeric,
       plus 8-lang labeled `Passport/Passeport/Reisepass/护照`), 18-digit PRC IDs, personal phones,
       emails, hotel room numbers (8 langs + reversed `"1208 Room"` + `"3楼5室"` / `"12楼A08室"`),
       guest full names, booking/order/PNR codes, bank card PANs (Luhn), CVV/CVC, IBANs, and DOB keys.
     - Key scanning uses strict snake_case token boundaries (never false-positives on `hotel_name`,
       `hotel_address_zh`, `panel_id`, `company`, `span_days`).
     - Apple 3.1.1 external commerce steering guard runs on normalized + homoglyph-folded text.
     - Exception messages NEVER echo detected raw PII.
  3. 4 Offline Survival Cards (Positive-Allowlist Pure Simplified Chinese BrightFace + Single Ack):
     - `arrival_transit`: Arrival port/airport express transfer & 240h transit visa-free guide.
     - `hotel_taxi`: Pure Simplified Chinese BrightFace taxi address card (ZERO room/guest/order PII).
     - `dietary_allergy`: Concise front allergen summary + 8-lang `120` warning + full back disclaimer.
     - `emergency_sos`: Physically partitioned Life/Safety Dispatch (`110/120/119/122`) vs Immigration/
       Consular Inquiry (`12367/12308` + Embassy switchboard) with non-dismissible 8-lang boundary notice;
       BrightFace life-emergency script never mixes `12367`.
  4. Hardened `.pkpass` Archive & Controlled PKCS#7 Signing:
     - Safe relative filename allowlist, zero duplicates (anti-Janus), zero directories/symlinks,
       2 MiB uncompressed ceiling (anti-ZIP-bomb), exact SHA-1 manifest parity (anti-smuggling).
     - `Pkcs7CertificatePassSigner` validates PEM integrity (zero key echo), cert/key public-key match,
       and cert validity window; `installable_in_apple_wallet=True` requires a valid WWDR chain.
"""
from __future__ import annotations

import binascii
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import hmac
import io
import json
import os
import re
import stat
import struct
from types import MappingProxyType
from typing import Any, Literal, Mapping, Protocol, Sequence
import unicodedata
import zipfile
import zlib

from cryptography import x509
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, padding, rsa
from cryptography.hazmat.primitives.serialization import pkcs7

from .commerce.orders.pii_guard import (
    find_sensitive_reason,
    generate_safe_opaque_id,
    is_dob_key,
    normalize_key_snake,
)
from .commerce.trip_pass import assert_no_ios_iap_steering
from .i18n_locales import SUPPORTED_LOCALES

SWITCH_WALLET_PASS_ENABLED = 'CJ_WALLET_PASS_ENABLED'
ENV_WALLET_PASS_CERT_PEM = 'CJ_WALLET_PASS_CERT_PEM'
ENV_WALLET_PASS_KEY_PEM = 'CJ_WALLET_PASS_KEY_PEM'
ENV_WALLET_PASS_WWDR_PEM = 'CJ_WALLET_PASS_WWDR_PEM'
ENV_WALLET_PASS_TYPE_ID = 'CJ_WALLET_PASS_TYPE_ID'
ENV_WALLET_TEAM_ID = 'CJ_WALLET_TEAM_ID'

DEFAULT_PASS_TYPE_ID = 'pass.space.go2china.survival'
DEFAULT_TEAM_ID = 'GO2CHINA00'
DEFAULT_ORG_NAME = 'Go2China'

MAX_PKPASS_UNCOMPRESSED_BYTES = 2 * 1024 * 1024  # 2 MiB ZIP-bomb ceiling
MAX_PKPASS_ENTRIES = 64

_MODES_OFF_ON = frozenset(('off', 'on'))
SUPPORTED_WALLET_LOCALES: tuple[str, ...] = SUPPORTED_LOCALES

WalletCardKind = Literal['arrival_transit', 'hotel_taxi', 'dietary_allergy', 'emergency_sos']
WALLET_CARD_ORDER: tuple[WalletCardKind, ...] = (
    'arrival_transit',
    'hotel_taxi',
    'dietary_allergy',
    'emergency_sos',
)

PKPASS_MIME_TYPE = 'application/vnd.apple.pkpass'
UNSIGNED_PREVIEW_MIME_TYPE = 'application/vnd.go2china.wallet-preview+zip'

# DER OID 1.2.840.113549.1.7.2 (PKCS#7 signedData)
_PKCS7_SIGNED_DATA_OID_DER = b'\x06\x09\x2a\x86\x48\x86\xf7\x0d\x01\x07\x02'


class WalletPassError(ValueError):
    """Base validation error for Apple Wallet survival pass generation and archive verification."""


class WalletPassDisabledError(RuntimeError):
    """Raised fail-closed when `CJ_WALLET_PASS_ENABLED` is not `'on'`."""


class WalletPassPIIViolationError(WalletPassError):
    """Raised fail-closed when forbidden PII is detected in a lock-screen Wallet pass."""


class WalletPassBrightFaceError(WalletPassError):
    """Raised fail-closed when a Pure-Chinese BrightFace show card fails positive allowlist or single-ack checks."""


class WalletPassSigningNotConfiguredError(RuntimeError):
    """Raised fail-closed when signed `.pkpass` output is required without configured certificates."""


def _normalize_locale(raw: str | None) -> str:
    code = (raw or 'en').strip().lower()
    if code.startswith('zh'):
        return 'zh'
    short = code.split('-')[0].split('_')[0]
    return short if short in SUPPORTED_WALLET_LOCALES else 'en'


def is_wallet_pass_enabled(env: Mapping[str, str] | None = None) -> bool:
    """Return True strictly when `CJ_WALLET_PASS_ENABLED=on` (default `'off'`, fail-closed)."""
    source = os.environ if env is None else env
    raw = source.get(SWITCH_WALLET_PASS_ENABLED, 'off')
    if not isinstance(raw, str):
        return False
    normalized = raw.strip().lower()
    if normalized not in _MODES_OFF_ON:
        return False
    return normalized == 'on'


def require_wallet_pass_enabled(env: Mapping[str, str] | None = None) -> None:
    if not is_wallet_pass_enabled(env):
        raise WalletPassDisabledError('wallet_pass_disabled_fail_closed')


def resolve_pass_identifiers(
    env: Mapping[str, str] | None = None,
    *,
    pass_type_identifier: str | None = None,
    team_identifier: str | None = None,
) -> tuple[str, str]:
    """Resolve Apple Pass Type ID and Team ID from explicit arguments or environment variables."""
    source = os.environ if env is None else env
    raw_type = (
        pass_type_identifier
        if pass_type_identifier is not None
        else (source.get(ENV_WALLET_PASS_TYPE_ID) or DEFAULT_PASS_TYPE_ID)
    )
    raw_team = (
        team_identifier
        if team_identifier is not None
        else (source.get(ENV_WALLET_TEAM_ID) or DEFAULT_TEAM_ID)
    )
    clean_type = str(raw_type).strip() or DEFAULT_PASS_TYPE_ID
    clean_team = str(raw_team).strip() or DEFAULT_TEAM_ID
    if not re.fullmatch(r'pass\.[A-Za-z0-9.-]{3,96}', clean_type):
        raise WalletPassError('invalid pass_type_identifier format')
    if not re.fullmatch(r'[A-Z0-9]{8,16}', clean_team):
        raise WalletPassError('invalid team_identifier format')
    return clean_type, clean_team


# ---------------------------------------------------------------------------
# 1. Verified Reference Catalogs (Zero Fabricated URLs, Phones, or Hubs)
# ---------------------------------------------------------------------------

# Physically partitioned Mainland China hotlines:
# Group A: Immediate Life / Safety Emergency Dispatch ONLY (110 / 120 / 119 / 122).
EMERGENCY_DISPATCH_HOTLINES: tuple[Mapping[str, str], ...] = (
    MappingProxyType({'number': '110', 'category': 'emergency_dispatch', 'zh': '报警（公安急救调度）', 'en': 'Police Emergency'}),
    MappingProxyType({'number': '120', 'category': 'emergency_dispatch', 'zh': '医疗急救（救护车）', 'en': 'Ambulance / Medical Emergency'}),
    MappingProxyType({'number': '119', 'category': 'emergency_dispatch', 'zh': '火警（消防救援）', 'en': 'Fire Rescue'}),
    MappingProxyType({'number': '122', 'category': 'emergency_dispatch', 'zh': '道路交通事故报警', 'en': 'Traffic Accident Police'}),
)

# Group B: Non-Emergency Immigration & Consular Inquiry ONLY (12367 / 12308) — NOT emergency dispatch.
IMMIGRATION_CONSULAR_HOTLINES: tuple[Mapping[str, str], ...] = (
    MappingProxyType({
        'number': '12367',
        'category': 'immigration_consular_inquiry',
        'zh': '国家移民管理局出入境政策与口岸咨询热线（非报警/急救）',
        'en': 'NIA Immigration & Port Policy Inquiry (NOT Police/Medical Dispatch)',
    }),
    MappingProxyType({
        'number': '12308',
        'category': 'immigration_consular_inquiry',
        'zh': '外交部全球领事保护与服务应急热线',
        'en': 'MFA Global Consular Protection Hotline',
    }),
)

PUBLIC_EMERGENCY_HOTLINES: tuple[Mapping[str, str], ...] = (
    *EMERGENCY_DISPATCH_HOTLINES,
    *IMMIGRATION_CONSULAR_HOTLINES,
)
PUBLIC_HOTLINE_NUMBERS: frozenset[str] = frozenset(item['number'] for item in PUBLIC_EMERGENCY_HOTLINES)

# Beijing embassy names, switchboards, and core street addresses are sourced from
# `ios/Modules/CJShell/Sources/CJLioUser/Resources/LocalSupportDirectory.v1.json`, with
# standardized Beijing municipality/district prefixes (`北京市朝阳区` / `北京市东城区`)
# prepended for unambiguous offline taxi/bystander display.
VERIFIED_EMBASSY_DIRECTORY: Mapping[str, Mapping[str, str]] = MappingProxyType({
    'US': MappingProxyType({
        'country_code': 'US',
        'name_zh': '美利坚合众国驻华大使馆',
        'name_en': 'Embassy of the United States of America',
        'address_zh': '北京市朝阳区安家楼路55号',
        'switchboard': '+861085313000',
    }),
    'GB': MappingProxyType({
        'country_code': 'GB',
        'name_zh': '大不列颠及北爱尔兰联合王国驻华大使馆',
        'name_en': 'Embassy of the United Kingdom',
        'address_zh': '北京市朝阳区光华路11号',
        'switchboard': '+861051924000',
    }),
    'DE': MappingProxyType({
        'country_code': 'DE',
        'name_zh': '德意志联邦共和国驻华大使馆',
        'name_en': 'Embassy of the Federal Republic of Germany',
        'address_zh': '北京市朝阳区东直门外大街17号',
        'switchboard': '+861085329000',
    }),
    'FR': MappingProxyType({
        'country_code': 'FR',
        'name_zh': '法兰西共和国驻华大使馆',
        'name_en': 'Embassy of the French Republic',
        'address_zh': '北京市朝阳区天泽路60号',
        'switchboard': '+861085312000',
    }),
    'JP': MappingProxyType({
        'country_code': 'JP',
        'name_zh': '日本国驻华大使馆',
        'name_en': 'Embassy of Japan',
        'address_zh': '北京市朝阳区亮马桥东街1号',
        'switchboard': '+861085319800',
    }),
    'KR': MappingProxyType({
        'country_code': 'KR',
        'name_zh': '大韩民国驻华大使馆',
        'name_en': 'Embassy of the Republic of Korea',
        'address_zh': '北京市朝阳区东方东路20号',
        'switchboard': '+861085310700',
    }),
    'ES': MappingProxyType({
        'country_code': 'ES',
        'name_zh': '西班牙驻华大使馆',
        'name_en': 'Embassy of Spain',
        'address_zh': '北京市朝阳区三里屯路9号',
        'switchboard': '+861065323629',
    }),
    'RU': MappingProxyType({
        'country_code': 'RU',
        'name_zh': '俄罗斯联邦驻华大使馆',
        'name_en': 'Embassy of the Russian Federation',
        'address_zh': '北京市东城区东直门北中街4号',
        'switchboard': '+861065321381',
    }),
    'AU': MappingProxyType({
        'country_code': 'AU',
        'name_zh': '澳大利亚驻华大使馆',
        'name_en': 'Embassy of Australia',
        'address_zh': '北京市朝阳区三里屯东直门外大街21号',
        'switchboard': '+861051404111',
    }),
    'CA': MappingProxyType({
        'country_code': 'CA',
        'name_zh': '加拿大驻华大使馆',
        'name_en': 'Embassy of Canada',
        'address_zh': '北京市朝阳区东直门外大街19号',
        'switchboard': '+861051394000',
    }),
})
VERIFIED_EMBASSY_SWITCHBOARDS: frozenset[str] = frozenset(
    entry['switchboard'] for entry in VERIFIED_EMBASSY_DIRECTORY.values()
)
_VERIFIED_EMBASSY_RE = re.compile(
    '|'.join(rf'(?<![0-9+]){re.escape(num)}(?!\d)' for num in sorted(VERIFIED_EMBASSY_SWITCHBOARDS, key=len, reverse=True))
)

# Verified arrival airport hubs aligned 1:1 with `web/src/lib/layover-flash.ts` and `LioTransportHubs.v1.json`.
# Guangzhou Baiyun (CAN) active terminals are T2 and T3 only (old T1 closed).
VERIFIED_ARRIVAL_HUBS: Mapping[str, Mapping[str, Any]] = MappingProxyType({
    'PVG': MappingProxyType({
        'code': 'PVG',
        'city_key': 'CN_310000',
        'is_mainland_cn': True,
        'name_zh': '上海浦东国际机场',
        'name_en': 'Shanghai Pudong International Airport',
        'default_terminal': 'T2',
        'terminals': ('T1', 'T2'),
        'terminal_zh': MappingProxyType({
            'T1': '上海浦东国际机场一号航站楼国际出发',
            'T2': '上海浦东国际机场二号航站楼国际出发',
        }),
        'address_zh': MappingProxyType({
            'T1': '上海市浦东新区迎宾高速六千号一号航站楼出发层',
            'T2': '上海市浦东新区迎宾高速六千号二号航站楼出发层',
        }),
        'express_line_en': 'Maglev / Metro Line 2',
        'express_line_zh': '磁悬浮 / 地铁2号线',
        'official_nia_url': 'https://s.nia.gov.cn',
    }),
    'PEK': MappingProxyType({
        'code': 'PEK',
        'city_key': 'CN_110000',
        'is_mainland_cn': True,
        'name_zh': '北京首都国际机场',
        'name_en': 'Beijing Capital International Airport',
        'default_terminal': 'T3',
        'terminals': ('T2', 'T3'),
        'terminal_zh': MappingProxyType({
            'T2': '北京首都国际机场二号航站楼国际出发',
            'T3': '北京首都国际机场三号航站楼国际出发',
        }),
        'address_zh': MappingProxyType({
            'T2': '北京市顺义区首都机场二号航站楼二层国际出发',
            'T3': '北京市顺义区首都机场三号航站楼四层国际出发',
        }),
        'express_line_en': 'Capital Airport Express (Sanyuanqiao / Dongzhimen / Beixinqiao)',
        'express_line_zh': '首都机场线（三元桥 / 东直门 / 北新桥）',
        'official_nia_url': 'https://s.nia.gov.cn',
    }),
    'PKX': MappingProxyType({
        'code': 'PKX',
        'city_key': 'CN_110000',
        'is_mainland_cn': True,
        'name_zh': '北京大兴国际机场',
        'name_en': 'Beijing Daxing International Airport',
        'default_terminal': 'Main',
        'terminals': ('Main',),
        'terminal_zh': MappingProxyType({
            'Main': '北京大兴国际机场国际出发',
        }),
        'address_zh': MappingProxyType({
            'Main': '北京市大兴区榆垡镇苑景路北京大兴国际机场四层国际出发',
        }),
        'express_line_en': 'Daxing Airport Express (Caoqiao)',
        'express_line_zh': '大兴机场线（草桥）',
        'official_nia_url': 'https://s.nia.gov.cn',
    }),
    'CAN': MappingProxyType({
        'code': 'CAN',
        'city_key': 'CN_440100',
        'is_mainland_cn': True,
        'name_zh': '广州白云国际机场',
        'name_en': 'Guangzhou Baiyun International Airport',
        'default_terminal': 'T2',
        'terminals': ('T2', 'T3'),
        'terminal_zh': MappingProxyType({
            'T2': '广州白云国际机场二号航站楼国际出发',
            'T3': '广州白云国际机场三号航站楼国际出发',
        }),
        'address_zh': MappingProxyType({
            'T2': '广东省广州市白云区机场大道白云国际机场二号航站楼三层国际出发',
            'T3': '广东省广州市白云区广州白云国际机场三号航站楼国际出发层',
        }),
        'express_line_en': 'Guangzhou Metro Line 3 (T2) / Intercity Rail or Shuttle (T3)',
        'express_line_zh': '广州地铁3号线（T2）/ 城际或接驳线（T3）',
        'official_nia_url': 'https://s.nia.gov.cn',
    }),
    'TFU': MappingProxyType({
        'code': 'TFU',
        'city_key': 'CN_510100',
        'is_mainland_cn': True,
        'name_zh': '成都天府国际机场',
        'name_en': 'Chengdu Tianfu International Airport',
        'default_terminal': 'T1',
        'terminals': ('T1', 'T2'),
        'terminal_zh': MappingProxyType({
            'T1': '成都天府国际机场一号航站楼国际出发',
            'T2': '成都天府国际机场二号航站楼国际出发',
        }),
        'address_zh': MappingProxyType({
            'T1': '四川省成都市简阳市空港大道天府国际机场一号航站楼四层国际出发',
            'T2': '四川省成都市简阳市空港大道天府国际机场二号航站楼四层国际出发',
        }),
        'express_line_en': 'Chengdu Metro Line 18 Express (South Station)',
        'express_line_zh': '成都地铁18号线快线（火车南站）',
        'official_nia_url': 'https://s.nia.gov.cn',
    }),
    'HKG': MappingProxyType({
        'code': 'HKG',
        'city_key': 'CN_810000',
        'is_mainland_cn': False,
        'name_zh': '香港国际机场',
        'name_en': 'Hong Kong International Airport',
        'default_terminal': 'T1',
        'terminals': ('T1',),
        'terminal_zh': MappingProxyType({
            'T1': '香港国际机场一号客运大楼离境大堂',
        }),
        'address_zh': MappingProxyType({
            'T1': '香港大屿山赤鱲角香港国际机场一号客运大楼七层离境大堂',
        }),
        'express_line_en': 'MTR Airport Express (Hong Kong / Kowloon / Tsing Yi)',
        'express_line_zh': '港铁机场快线（香港 / 九龙 / 青衣）',
        'official_nia_url': 'https://www.nia.gov.cn/',
    }),
})

CLOSED_ALLERGENS: Mapping[str, tuple[str, str]] = MappingProxyType({
    'peanut': ('花生', 'peanuts'),
    'tree_nut': ('坚果', 'tree nuts'),
    'shellfish': ('虾蟹贝类', 'shellfish'),
    'fish': ('鱼', 'fish'),
    'egg': ('鸡蛋', 'eggs'),
    'dairy': ('乳制品', 'dairy'),
    'wheat': ('麸质', 'gluten'),
    'soy': ('大豆', 'soy'),
    'sesame': ('芝麻', 'sesame'),
})

CLOSED_DIETARY_RULES: Mapping[str, tuple[str, str, str]] = MappingProxyType({
    'halal': ('我只吃清真食品，请不要放猪肉和酒，也请不要用猪油。', '清真', 'Halal only (no pork, lard, or alcohol)'),
    'no_pork': ('我不吃猪肉，也请不要用猪油。', '不吃猪肉', 'No pork or lard'),
    'vegetarian': ('我吃素，请不要放肉、鱼和海鲜，也不要用肉汤和猪油。', '素食', 'Vegetarian (no meat, fish, seafood, broth, or lard)'),
    'vegan': ('我吃纯素，请不要放肉、海鲜、蛋、奶、蜂蜜和动物油。', '纯素', 'Vegan (no animal products)'),
    'no_alcohol': ('请不要放料酒或酒精。', '不含酒', 'No alcohol / cooking wine'),
    'no_spicy': ('请不要放辣椒。', '不吃辣', 'No spicy / chili'),
    'no_coriander': ('请不要放香菜。', '不吃香菜', 'No coriander / cilantro'),
})

IMMUTABLE_ALLERGY_SENTENCE_ZH = (
    '我们这桌有人对{}过敏。请不要放，包括调料、酱汁和高汤，也请不要共用锅和油。不确定请告诉我们。'
)


# ---------------------------------------------------------------------------
# 2. Full 8-Language Metadata & Mandatory Disclaimers (`zh/en/fr/ja/ru/es/ko/de`)
# ---------------------------------------------------------------------------

CARD_TITLES_I18N: Mapping[WalletCardKind, Mapping[str, str]] = MappingProxyType({
    'arrival_transit': MappingProxyType({
        'zh': '抵华口岸与 240 小时过境卡',
        'en': 'China Arrival & 240h Transit Card',
        'fr': 'Carte Arrivée & Transit 240 h',
        'ja': '中国入国・240時間トランジットカード',
        'ru': 'Карта прилёта и транзита 240 ч',
        'es': 'Tarjeta de llegada y tránsito 240 h',
        'ko': '중국 입국 및 240시간 환승 카드',
        'de': 'China-Ankunfts- & 240-Std.-Transitkarte',
    }),
    'hotel_taxi': MappingProxyType({
        'zh': '酒店纯中文出租车地址卡',
        'en': 'Hotel Chinese Taxi Address Card',
        'fr': 'Carte taxi hôtel (chinois simplifié)',
        'ja': 'ホテル中国語タクシー提示カード',
        'ru': 'Карточка адреса отеля для такси',
        'es': 'Tarjeta de taxi del hotel (chino)',
        'ko': '호텔 중국어 택시 주소 카드',
        'de': 'Hotel-Taxi-Adresskarte (Chinesisch)',
    }),
    'dietary_allergy': MappingProxyType({
        'zh': '饮食过敏与忌口点餐警戒卡',
        'en': 'Allergy, Halal & Dietary Alert Card',
        'fr': 'Carte allergie, halal et régime',
        'ja': '食物アレルギー・食事制限カード',
        'ru': 'Карта аллергий, халяль и диеты',
        'es': 'Tarjeta de alergias, halal y dieta',
        'ko': '알레르기·할랄·식단 주의 카드',
        'de': 'Allergie-, Halal- & Ernährungskarte',
    }),
    'emergency_sos': MappingProxyType({
        'zh': '中国紧急救助与出入境联络卡',
        'en': 'China Emergency & Consular Card',
        'fr': 'Carte urgences et consulat en Chine',
        'ja': '中国緊急通報・領事連絡カード',
        'ru': 'Экстренные службы и консульство в Китае',
        'es': 'Tarjeta de emergencias y consulado',
        'ko': '중국 긴급신고 및 출입국·대사관 카드',
        'de': 'China-Notruf- & Konsulatskarte',
    }),
})

CARD_SUBTITLES_I18N: Mapping[WalletCardKind, Mapping[str, str]] = MappingProxyType({
    'arrival_transit': MappingProxyType({
        'zh': '断网可用 · 机场快轨与过境核对（零个人隐私）',
        'en': 'Offline ready · Airport express & 240h transit (Zero PII)',
        'fr': 'Hors ligne · Express aéroport et transit 240 h (zéro PII)',
        'ja': 'オフライン対応・空港アクセスと240時間乗継（個人情報ゼロ）',
        'ru': 'Офлайн · Аэроэкспресс и транзит 240 ч (без ПДн)',
        'es': 'Sin conexión · Tren aeropuerto y tránsito 240 h (cero PII)',
        'ko': '오프라인 지원 · 공항철도 및 240시간 환승 (개인정보 없음)',
        'de': 'Offline nutzbar · Flughafenexpress & 240-Std.-Transit (ohne PII)',
    }),
    'hotel_taxi': MappingProxyType({
        'zh': '断网可用 · 仅含酒店名称与街道地址，绝不含房号/姓名/订单号',
        'en': 'Offline ready · Public hotel address only — NO room, guest name, or order ID',
        'fr': 'Hors ligne · Adresse publique seule — sans chambre, nom ni réservation',
        'ja': 'オフライン対応・公開住所のみ（部屋番号・氏名・予約番号は非掲載）',
        'ru': 'Офлайн · Только адрес отеля — без номера комнаты, ФИО и брони',
        'es': 'Sin conexión · Solo dirección pública — sin habitación, nombre ni reserva',
        'ko': '오프라인 지원 · 공개 주소만 표시 (객실번호·성명·예약번호 제외)',
        'de': 'Offline nutzbar · Nur Hoteladresse — ohne Zimmer, Name oder Buchungsnr.',
    }),
    'dietary_allergy': MappingProxyType({
        'zh': '断网可用 · 餐厅点餐纯中文出示卡（含交叉污染免责声明）',
        'en': 'Offline ready · Restaurant alert card with cross-contamination disclaimer',
        'fr': 'Hors ligne · Carte restaurant avec avertissement de contamination croisée',
        'ja': 'オフライン対応・交差汚染に関する免責事項付き提示カード',
        'ru': 'Офлайн · Карта для ресторана с предупреждением о перекрёстном контакте',
        'es': 'Sin conexión · Tarjeta para restaurante con aviso de contaminación cruzada',
        'ko': '오프라인 지원 · 교차오염 면책 안내 포함 식당 제시 카드',
        'de': 'Offline nutzbar · Restaurantkarte mit Kreuzkontaminationshinweis',
    }),
    'emergency_sos': MappingProxyType({
        'zh': '断网可用 · 紧急救助（110/120/119/122）与出入境咨询（12367/使馆）分区展示',
        'en': 'Offline ready · Life emergencies (110/120/119/122) separated from 12367 & Embassy',
        'fr': 'Hors ligne · Urgences vitales (110/120/119/122) séparées du 12367 et de l’ambassade',
        'ja': 'オフライン対応・緊急通報（110/120/119/122）と出入国相談（12367・大使館）を分離表示',
        'ru': 'Офлайн · Экстренные службы (110/120/119/122) отдельно от 12367 и посольства',
        'es': 'Sin conexión · Emergencias (110/120/119/122) separadas de 12367 y embajada',
        'ko': '오프라인 지원 · 긴급신고(110/120/119/122)와 출입국 상담(12367·대사관) 분리 표시',
        'de': 'Offline nutzbar · Notrufe (110/120/119/122) getrennt von 12367 & Botschaft',
    }),
})

KITCHEN_SHORT_WARNING_I18N: Mapping[str, str] = MappingProxyType({
    'zh': '仅沟通辅助，不保证无交叉污染；急症请拨 120',
    'en': 'Communication aid only · Not allergen-free guaranteed · Call 120',
    'fr': 'Aide uniquement · Contamination croisée possible · Urgence 120',
    'ja': '補助表示のみ・交差汚染ゼロ非保証・緊急時は120',
    'ru': 'Только помощь · Возможен перекрёстный контакт · Скорая 120',
    'es': 'Solo apoyo · Sin garantía ante contaminación cruzada · Llama 120',
    'ko': '의사소통 보조용 · 교차오염 비보증 · 응급 120',
    'de': 'Nur Hilfe · Keine Allergenfrei-Garantie · Notruf 120',
})

KITCHEN_CROSS_CONTAMINATION_DISCLAIMER_I18N: Mapping[str, str] = MappingProxyType({
    'zh': (
        '重要安全提示：本卡仅为沟通辅助工具，不构成医疗诊断，也不保证餐食绝对无致敏成分或无后厨交叉污染。'
        '中国餐厅后厨可能共用炒锅、食用油、案板与高汤；如无法确认配料请勿食用，发生严重过敏反应请立即拨打中国急救电话 120。'
    ),
    'en': (
        'Safety disclaimer: Communication aid only — NOT medical advice and NOT an allergen-free or '
        'zero-cross-contamination guarantee. Restaurant kitchens may share woks, cooking oil, utensils, '
        'and broths. If ingredients cannot be confirmed, do not eat the dish. For severe reactions call 120.'
    ),
    'fr': (
        'Avertissement sécurité : Outil de communication uniquement — ne constitue pas un avis médical '
        'ni une garantie sans allergène ou sans contamination croisée en cuisine (woks, huiles, bouillons partagés). '
        'En cas de réaction grave en Chine, appelez le 120.'
    ),
    'ja': (
        '安全上の注意：本カードは意思疎通の補助のみであり、医療助言やアレルゲン完全除去・厨房内交差汚染ゼロの保証ではありません。'
        '中華厨房では鍋・油・出汁を共用する場合があります。重篤な症状時は中国救急 120 へ通報してください。'
    ),
    'ru': (
        'Важное предупреждение: только помощь в общении, не медицинская консультация и не гарантия '
        'отсутствия аллергенов или перекрёстного загрязнения на кухне (общие воки, масло, бульоны). '
        'При тяжёлой реакции в Китае немедленно звоните 120.'
    ),
    'es': (
        'Aviso de seguridad: solo apoyo de comunicación; NO es consejo médico ni garantiza ausencia total '
        'de alérgenos o contaminación cruzada en cocina (woks, aceites y caldos compartidos). '
        'Ante una reacción grave en China, llama al 120.'
    ),
    'ko': (
        '안전 유의사항: 본 카드는 의사소통 보조용이며 의학적 조언이나 알레르기 유발 물질 완전 제거 및 '
        '주방 교차오염 방지 보증이 아닙니다. 심각한 알레르기 반응 시 중국 응급전화 120으로 즉시 연락하세요.'
    ),
    'de': (
        'Sicherheitshinweis: Nur Kommunikationshilfe — keine medizinische Beratung und keine Garantie für '
        'Allergenfreiheit oder Ausschluss von Kreuzkontamination in der Küche (gemeinsame Woks, Öle, Brühen). '
        'Bei schwerer Reaktion in China sofort 120 rufen.'
    ),
})

# P0-3: Non-dismissible 8-language boundary notice separating 110/120/119/122 from 12367/12308.
EMERGENCY_BOUNDARY_DISCLAIMER_I18N: Mapping[str, str] = MappingProxyType({
    'zh': (
        '急救边界提示：110（报警）、120（医疗急救）、119（火警）、122（交通事故）用于生命与人身安全紧急调度。'
        '12367 仅为国家移民管理局出入境政策与口岸咨询热线，不提供报警或救护车调度。'
    ),
    'en': (
        'Emergency boundary notice: Call 110 (Police), 120 (Ambulance), 119 (Fire), or 122 (Traffic) '
        'for immediate life or safety dispatch. 12367 is ONLY the NIA immigration/entry-exit service '
        'inquiry line and does NOT dispatch police or ambulances.'
    ),
    'fr': (
        'Avertissement urgence : appelez le 110 (Police), 120 (Ambulance), 119 (Pompiers) ou 122 (Route) '
        'pour toute urgence vitale. Le 12367 est uniquement la ligne d’information immigration NIA et ne '
        'déclenche ni police ni secours médicaux.'
    ),
    'ja': (
        '緊急通報の区分：生命・安全の緊急時は 110（警察）・120（救急）・119（消防）・122（交通事故）へ通報してください。'
        '12367 は国家移民管理局の出入国相談専用窓口であり、警察・救急車の出動手配は行いません。'
    ),
    'ru': (
        'Разграничение служб: для экстренного вызова звоните 110 (полиция), 120 (скорая), 119 (пожарные) '
        'или 122 (ДТП). 12367 — справочная линия миграционной службы NIA; она НЕ вызывает полицию или скорую.'
    ),
    'es': (
        'Aviso de emergencias: llama al 110 (Policía), 120 (Ambulancia), 119 (Bomberos) o 122 (Tráfico) '
        'para despacho urgente. El 12367 es solo consulta de inmigración NIA y NO despacha policía ni ambulancias.'
    ),
    'ko': (
        '긴급신고 구분 안내: 생명·안전 긴급 출동은 110(경찰)·120(구급)·119(소방)·122(교통사고)로 신고하세요. '
        '12367은 국가이민관리국 출입국 정책 상담 번호이며 경찰이나 구급차를 출동시키지 않습니다.'
    ),
    'de': (
        'Notruf-Hinweis: Wähle 110 (Polizei), 120 (Notarzt), 119 (Feuerwehr) oder 122 (Verkehrsunfall) '
        'für akute Notfälle. 12367 ist ausschließlich die NIA-Einreiseberatung und entsendet weder Polizei noch Rettung.'
    ),
})

BORDER_AUTHORITY_DISCLAIMER_I18N: Mapping[str, str] = MappingProxyType({
    'zh': '入境及 240 小时过境免签资格最终以中国边检现场核验为准，A→中国→A 往返不适用过境免签。',
    'en': 'Final 240h transit / entry eligibility is determined by border officers on arrival; A->China->A roundtrips do not qualify for transit visa-free.',
    'fr': 'L’éligibilité finale au transit 240 h relève du contrôle frontalier à l’arrivée ; un aller-retour A->Chine->A n’est pas éligible.',
    'ja': '240時間トランジット免除・入国可否の最終判断は到着時の入国審査官によります（A→中国→A往復は対象外）。',
    'ru': 'Окончательное решение по транзиту 240 ч принимает пограничная служба; маршрут A->Китай->A не подходит.',
    'es': 'La elegibilidad final del tránsito 240 h la decide inmigración al llegar; ida y vuelta A->China->A no califica.',
    'ko': '240시간 환승 무비자 최종 허가는 입국 심사관 판단에 따르며 A→중국→A 왕복은 해당하지 않습니다.',
    'de': 'Über die 240-Std.-Transitberechtigung entscheiden die Grenzbehörden bei Einreise; Hin- und Rückflug A->China->A ist ausgeschlossen.',
})

LOCKSCREEN_PRIVACY_NOTE_I18N: Mapping[str, str] = MappingProxyType({
    'zh': '锁屏安全设计：不含护照号、身份证号、房间号、旅客全名、订单号、个人手机号或银行卡号。',
    'en': 'Lock-screen safe: excludes passport/ID numbers, room numbers, guest names, booking numbers, personal phones, and bank cards.',
    'fr': 'Sûr sur écran verrouillé : sans passeport, chambre, nom complet, réservation, téléphone personnel ni carte bancaire.',
    'ja': 'ロック画面安全設計：パスポート番号・部屋番号・氏名・予約番号・個人電話・カード番号は一切含みません。',
    'ru': 'Безопасно на экране блокировки: без паспорта, номера комнаты, ФИО, кода брони, личного телефона и карт.',
    'es': 'Seguro en pantalla bloqueada: sin pasaporte, habitación, nombre completo, reserva, teléfono personal ni tarjetas.',
    'ko': '잠금화면 안전 설계: 여권번호·객실번호·성명·예약번호·개인 전화번호·카드번호를 포함하지 않습니다.',
    'de': 'Sperrbildschirm-sicher: ohne Passnummer, Zimmernummer, vollen Namen, Buchungscode, private Telefonnummer oder Bankkarte.',
})


# ---------------------------------------------------------------------------
# 3. Unified Zero-PII Guard (`assert_zero_pii_pass_payload`) & BrightFace Allowlist
# ---------------------------------------------------------------------------

_FORBIDDEN_ASCII_KEY_RE = re.compile(
    r'(?i)(?:^|[_.\s-])(?:'
    r'passport(?:_(?:no|number|id))?|travel_document_no|id_card|id_number|national_id|resident_id|ssn|iban|'
    r'phone(?:_number)?|mobile(?:_number)?|tel(?:ephone)?|whatsapp|wechat|wxid|'
    r'email(?:_address)?|mail|'
    r'room(?:_(?:no|number))?|rm|suite|floor_room|'
    r'guest_name|traveler_name|traveller_name|passenger_name|holder_name|'
    r'full_name|first_name|last_name|surname|given_name|'
    r'pnr|booking_(?:ref|code|no|number)|confirmation_(?:code|no|number)|'
    r'reservation_(?:code|no|number)|record_locator|eticket|ticket_no|'
    r'order_(?:id|no|number)|'
    r'card_number|primary_account_number|credit_card|debit_card|pan|cvv2?|cvc2?|security_code|bank_account'
    r')(?:$|[_.\s-])'
)

_FORBIDDEN_CJK_KEY_TOKENS: tuple[str, ...] = (
    '护照', '身份证', '手机', '电话', '微信', '邮箱',
    '房号', '房间号', '客房号', '套房号', '入住人', '姓名',
    '订单号', '订单编号', '预订号', '预订确认号', '确认码',
)

_DASH_TRANSLATION = str.maketrans({
    '\u2010': '-', '\u2011': '-', '\u2012': '-', '\u2013': '-', '\u2014': '-',
    '\u2015': '-', '\u2212': '-', '\ufe58': '-', '\ufe63': '-', '\uff0d': '-',
})

# Cyrillic & Greek confusable homoglyphs folded to ASCII Latin for PII/steering detection ONLY.
_HOMOGLYPH_TRANSLATION = str.maketrans({
    # Cyrillic
    '\u0410': 'A', '\u0412': 'B', '\u0421': 'C', '\u0415': 'E', '\u041d': 'H',
    '\u0406': 'I', '\u0408': 'J', '\u041a': 'K', '\u041c': 'M', '\u041e': 'O',
    '\u0420': 'P', '\u0405': 'S', '\u0422': 'T', '\u0425': 'X', '\u0423': 'Y',
    '\u0430': 'a', '\u0441': 'c', '\u0435': 'e', '\u0456': 'i', '\u0458': 'j',
    '\u043a': 'k', '\u043c': 'm', '\u043e': 'o', '\u0440': 'p', '\u0455': 's',
    '\u0442': 't', '\u0445': 'x', '\u0443': 'y',
    # Greek
    '\u0391': 'A', '\u0392': 'B', '\u0395': 'E', '\u0396': 'Z', '\u0397': 'H',
    '\u0399': 'I', '\u039a': 'K', '\u039c': 'M', '\u039d': 'N', '\u039f': 'O',
    '\u03a1': 'P', '\u03a4': 'T', '\u03a5': 'Y', '\u03a7': 'X',
    '\u03b1': 'a', '\u03b5': 'e', '\u03b9': 'i', '\u03ba': 'k', '\u03bd': 'v',
    '\u03bf': 'o', '\u03c1': 'p', '\u03c4': 't', '\u03c5': 'u', '\u03c7': 'x',
})


def _is_default_ignorable(ch: str) -> bool:
    cp = ord(ch)
    if unicodedata.category(ch) == 'Cf':
        return True
    if cp in (0x00AD, 0x034F, 0x061C, 0x115F, 0x1160, 0x17B4, 0x17B5, 0x3164, 0xFEFF, 0xFFA0):
        return True
    if (0x180B <= cp <= 0x180F) or (0x200B <= cp <= 0x200F) or (0x202A <= cp <= 0x202E):
        return True
    if (0x2060 <= cp <= 0x206F) or (0xFE00 <= cp <= 0xFE0F) or (0xFFF0 <= cp <= 0xFFF8):
        return True
    if 0xE0000 <= cp <= 0xE0FFF:
        return True
    return False


def normalize_pii_scan_text(text: str) -> str:
    """Apply NFKC folding, strip ALL Unicode Cf / CGJ / variation selectors / Default_Ignorable, unify dashes."""
    nfkc = unicodedata.normalize('NFKC', text)
    cleaned = ''.join(ch for ch in nfkc if not _is_default_ignorable(ch))
    return cleaned.translate(_DASH_TRANSLATION)


def fold_homoglyphs_for_scan(norm_text: str) -> str:
    """Fold Cyrillic & Greek homoglyphs to ASCII Latin for adversarial PII/steering scanning."""
    return norm_text.translate(_HOMOGLYPH_TRANSLATION)


_EMAIL_RE = re.compile(r'[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}')
_CN_ID_RE = re.compile(
    r'(?<![0-9])[1-8][0-9]{5}(?:19|20)[0-9]{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12][0-9]|3[01])[0-9]{3}[0-9Xx](?![0-9A-Za-z])'
)
_CN_MOBILE_RE = re.compile(r'(?<!\d)(?:\+?86[\s.-]?)?1[3-9]\d(?:[\s.-]?\d{4}){2}(?!\d)')
_INTL_PHONE_RE = re.compile(
    r'(?:(?<!\+)\+\d{1,3}[\s.-]?\(?\d{1,4}\)?(?:[\s.-]?\d{2,4}){1,4}(?!\w)|'
    r'(?<!\+)\+[1-9]\d{6,}|'
    r'(?<!\w)00\d{1,3}[\s.-]?\(?\d{1,4}\)?(?:[\s.-]?\d{2,4}){1,4}(?!\w)|'
    r'(?<!\w)00[1-9]\d{6,14}(?!\d))'
)
_US_PHONE_RE = re.compile(r'(?<!\d)(?:\(\d{3}\)\s*|\d{3}[\s.-])\d{3}[\s.-]\d{4}(?!\d)')
_ROOM_RE = re.compile(
    r'(?i)(?:(?<![A-Za-z0-9])(?:room|rm|suite|ste|apt|apartment|unit|chambre|habitaci[oó]n|hab|cuarto|zimmer|wohnung)'
    r'(?:\b\.?\s*(?:no\b\.?|nr\b\.?|num(?:ber)?\b|#)?\s*[:=#：\-]?\s*[A-Z]?-?\d{1,5}(?:-\d{1,4})?[A-Z]?|'
    r'\d{1,5}(?:-\d{1,4})?[A-Z]?)(?![A-Za-z0-9])|'
    r'(?<![0-9A-Za-z])\d{1,5}[A-Z]?\s*(?:room|rm|suite|ste|zimmer|chambre)\b|'
    r'(?:房号|房间号|客房号|套房号|房间|客房|客室番号?|号室|객실\s*(?:번호)?|호실|комната|номер)\s*'
    r'(?:为|是|no\b\.?|nr\b\.?|#|号(?:码)?|番号|번호)?\s*[:=#：\-]?\s*[A-Z]?-?\d{1,5}[A-Z]?|'
    r'(?<![0-9A-Za-z])(?:[A-Z]?\d{1,3})\s*(?:(?:楼|层)\s*[-#]?\s*(?:[A-Z]?\d{1,5}[A-Z]?\s*(?:室|房|号房|号室)|\d{2,5}[A-Z]?)|F(?:\s+|[-#])[A-Z]?\d{1,5}[A-Z]?(?:\s*(?:室|房|号房|号室))?)(?![0-9A-Za-z])|'
    r'(?<![0-9A-Za-z])\d{2,5}[A-Z]?\s*(?:号房|房|室|号室|호실?)(?![0-9A-Za-z])|'
    r'(?<![A-Za-z0-9])#\s*\d{3,5}[A-Za-z]?(?![A-Za-z0-9]))'
)
_PNR_ORDER_RE = re.compile(
    r'(?:(?i:\b(?:pnr\b|record\s*locator\b|e-?ticket\b|'
    r'(?:booking|confirmation|reservation|order)\b(?:\s*(?:ref\b|code\b|no\b\.?|nr\b\.?|number\b|id\b|#))?)|'
    r'预订确认号|订单编号|订单号|预订编号|预订号|预定号|确认号|确认码))\s*'
    r'(?:(?:[:=#：]|(?:\s*-\s+)|(?:\s+#\s*))\s*(?:(?=[A-Za-z0-9-]*\d)[A-Za-z0-9-]{4,24}|[A-Z]{5,10}\b)|'
    r'(?:\s+)(?:(?=[A-Za-z0-9-]*\d)[A-Za-z0-9-]{4,24}|[A-Z]{6}\b))'
)
_PASSPORT_RE = re.compile(
    r'(?:(?i:(?:\b(?:passport|passeport|reisepass|passnummer|pasaporte)\b|护照(?:号|号码)?|パスポート|여권|паспорт)'
    r'\s*(?:no\.?|nr\.?|number|#)?\s*[:=#：\-]?\s*(?=[A-Za-z0-9]*\d)[A-Za-z0-9]{6,12})|'
    r'(?<![A-Za-z0-9])[A-Z][0-9]{8}(?![A-Za-z0-9])|'
    r'(?<![A-Za-z0-9])[A-Z]{2}[0-9]{7}(?![A-Za-z0-9])|'
    r'(?<![A-Za-z0-9])(?=[A-Z0-9]*[G-Z])(?=(?:[A-Z0-9]*\d){4})[A-Z][A-Z0-9]{7,8}(?![A-Za-z0-9]))'
)
_IBAN_RE = re.compile(
    r'(?i)(?<![A-Za-z0-9])[A-Z]{2}\d{2}(?=(?:[A-Z0-9]*\d){4})[A-Z0-9]{11,30}(?![A-Za-z0-9])'
)
_GUEST_NAME_RE = re.compile(
    r'(?:(?i:\b(?:guest|passenger|traveler|traveller|holder|booked\s+by|name)\s*[:：=]\s*[A-Za-z\u4e00-\u9fff]{2,32}(?:\s+[A-Za-z\u4e00-\u9fff]{1,32})?)|'
    r'(?:入住人|旅客姓名|乘客姓名|客人姓名|姓名)\s*[:：=]\s*[\u4e00-\u9fffA-Za-z\s]{2,24}|'
    r'\b(?:Mr|Mrs|Ms|Miss|Dr|MR|MRS|MS|MISS|DR)\.?\s+(?:[A-Z][a-z]{1,24}|[A-Z]{2,24})\s+(?:[A-Z][a-z]{1,24}|[A-Z]{2,24})\b)'
)

# P0-4: Strict Positive Character Allowlist for Pure Simplified Chinese BrightFace.
_HAN_RE = re.compile(r'[\u4e00-\u9fff]')
_BRIGHTFACE_ALLOWED_RE = re.compile(
    r'^[\u4e00-\u9fff0-9，。、：；！？（）《》「」『』【】“”‘’—…·～ \n\u3000]+$'
)


def _strip_verified_embassy_switchboards(text: str) -> str:
    """Replace ONLY digit-bounded verified embassy switchboards with a single space (never empty string)."""
    return _VERIFIED_EMBASSY_RE.sub(' ', text)


def _is_forbidden_pass_key(key: str) -> bool:
    norm = fold_homoglyphs_for_scan(normalize_pii_scan_text(str(key))).strip()
    lower = norm.lower()
    snake = normalize_key_snake(norm)
    if is_dob_key(lower) or is_dob_key(snake):
        return True
    if _FORBIDDEN_ASCII_KEY_RE.search(lower) or _FORBIDDEN_ASCII_KEY_RE.search(snake):
        return True
    return any(tok in norm for tok in _FORBIDDEN_CJK_KEY_TOKENS)


def _scan_single_variant(
    probe: str,
    *,
    allow_official_emergency_numbers: bool,
    forbidden_names: Sequence[str],
) -> str | None:
    if not probe:
        return None
    if _EMAIL_RE.search(probe):
        return 'email_detected'
    if _CN_ID_RE.search(probe):
        return 'cn_id_detected'
    phone_probe = _strip_verified_embassy_switchboards(probe) if allow_official_emergency_numbers else probe
    if _CN_MOBILE_RE.search(phone_probe) or _INTL_PHONE_RE.search(phone_probe) or _US_PHONE_RE.search(phone_probe):
        return 'phone_detected'
    if _ROOM_RE.search(probe):
        return 'room_number_detected'
    if _PNR_ORDER_RE.search(probe):
        return 'booking_or_order_ref_detected'
    if _GUEST_NAME_RE.search(probe):
        return 'guest_full_name_detected'
    if _IBAN_RE.search(probe):
        return 'iban_detected'
    if _PASSPORT_RE.search(probe):
        return 'passport_detected'
    base_reason = find_sensitive_reason(probe)
    if base_reason is not None:
        return base_reason
    if forbidden_names:
        lower_probe = probe.lower()
        for raw_name in forbidden_names:
            cleaned = fold_homoglyphs_for_scan(normalize_pii_scan_text(str(raw_name))).strip().lower()
            compact_name = re.sub(r'\s+', '', cleaned)
            if len(cleaned) >= 2 and cleaned in lower_probe:
                return 'guest_full_name_detected'
            if len(compact_name) >= 2 and compact_name in re.sub(r'\s+', '', lower_probe):
                return 'guest_full_name_detected'
    return None


def detect_wallet_pass_pii(
    text: str,
    *,
    allow_official_emergency_numbers: bool = False,
    forbidden_names: Sequence[str] = (),
) -> str | None:
    """Return a non-secret PII violation code across NFKC + ignorable-stripped + homoglyph + compact probes."""
    if not isinstance(text, str) or not text:
        return None
    norm = normalize_pii_scan_text(text)
    if not norm:
        return None
    folded = fold_homoglyphs_for_scan(norm)
    compact_norm = re.sub(r'\s+', '', norm)
    compact_folded = re.sub(r'\s+', '', folded)

    seen: set[str] = set()
    for probe in (norm, folded, compact_norm, compact_folded):
        if probe in seen:
            continue
        seen.add(probe)
        reason = _scan_single_variant(
            probe,
            allow_official_emergency_numbers=allow_official_emergency_numbers,
            forbidden_names=forbidden_names,
        )
        if reason is not None:
            return reason
    return None


def assert_zero_pii_pass_payload(
    payload: Any,
    *,
    context: str = 'wallet_pass',
    allow_official_emergency_numbers: bool = False,
    forbidden_names: Sequence[str] = (),
) -> None:
    """Recursively enforce zero-PII lock-screen safety and Apple 3.1.1 non-steering over a pass payload."""
    if isinstance(payload, str):
        reason = detect_wallet_pass_pii(
            payload,
            allow_official_emergency_numbers=allow_official_emergency_numbers,
            forbidden_names=forbidden_names,
        )
        if reason is not None:
            raise WalletPassPIIViolationError(f'PII forbidden in {context}: {reason}')
        # Enforce Apple 3.1.1 steering check on normalized + homoglyph-folded + compact text.
        norm = normalize_pii_scan_text(payload)
        folded = fold_homoglyphs_for_scan(norm)
        assert_no_ios_iap_steering('ios_native', norm)
        assert_no_ios_iap_steering('ios_native', folded)
        assert_no_ios_iap_steering('ios_native', re.sub(r'\s+', ' ', folded))
        return
    if isinstance(payload, (bytes, bytearray, memoryview)):
        decoded = bytes(payload).decode('utf-8', errors='replace')
        assert_zero_pii_pass_payload(
            decoded,
            context=context,
            allow_official_emergency_numbers=allow_official_emergency_numbers,
            forbidden_names=forbidden_names,
        )
        return
    if isinstance(payload, Mapping):
        for k, v in payload.items():
            key_str = str(k)
            if _is_forbidden_pass_key(key_str):
                raise WalletPassPIIViolationError(f'forbidden PII key in {context}: {key_str}')
            assert_zero_pii_pass_payload(
                key_str,
                context=f'{context}.<key>',
                allow_official_emergency_numbers=allow_official_emergency_numbers,
                forbidden_names=forbidden_names,
            )
            assert_zero_pii_pass_payload(
                v,
                context=f'{context}.{key_str}',
                allow_official_emergency_numbers=allow_official_emergency_numbers,
                forbidden_names=forbidden_names,
            )
        return
    if isinstance(payload, (list, tuple, set, frozenset)):
        for idx, item in enumerate(payload):
            assert_zero_pii_pass_payload(
                item,
                context=f'{context}[{idx}]',
                allow_official_emergency_numbers=allow_official_emergency_numbers,
                forbidden_names=forbidden_names,
            )


def validate_brightface_single_ack(text: str, *, context: str = 'brightface') -> None:
    """Validate Pure Simplified Chinese BrightFace via positive allowlist + exact single 您好 & single 谢谢."""
    if not isinstance(text, str) or not text.strip():
        raise WalletPassBrightFaceError(f'{context}: brightface text must be non-empty')
    # Use NFC (NOT NFKC) so genuine fullwidth Chinese punctuation (，：！) stays intact
    # while zero-width chars, Cf, fullwidth Latin, Arabic, Greek, Cyrillic, and accented Latin are rejected.
    nfc = unicodedata.normalize('NFC', text)
    if not _HAN_RE.search(nfc):
        raise WalletPassBrightFaceError(f'{context}: brightface text must contain Simplified Chinese')
    if not _BRIGHTFACE_ALLOWED_RE.fullmatch(nfc):
        raise WalletPassBrightFaceError(
            f'{context}: disallowed character outside Simplified Chinese BrightFace allowlist'
        )
    greeting_count = len(re.findall(r'您好', nfc))
    thanks_count = len(re.findall(r'谢谢', nfc))
    if greeting_count != 1:
        raise WalletPassBrightFaceError(
            f'{context}: BrightFace must contain exactly 1 greeting (您好), found {greeting_count}'
        )
    if thanks_count != 1:
        raise WalletPassBrightFaceError(
            f'{context}: BrightFace must contain exactly 1 closing thank-you (谢谢), found {thanks_count}'
        )


# ---------------------------------------------------------------------------
# 4. Four Offline Survival Card Builders
# ---------------------------------------------------------------------------

def _clean_required_text(
    raw: Any,
    *,
    field_name: str,
    max_len: int,
    allow_official_emergency_numbers: bool = False,
    forbidden_names: Sequence[str] = (),
) -> str:
    if not isinstance(raw, str):
        raise WalletPassError(f'{field_name} must be a string')
    full_norm = normalize_pii_scan_text(raw.replace('\x00', ''))
    pii = detect_wallet_pass_pii(
        full_norm,
        allow_official_emergency_numbers=allow_official_emergency_numbers,
        forbidden_names=forbidden_names,
    )
    if pii is not None:
        raise WalletPassPIIViolationError(f'PII forbidden in {field_name}: {pii}')
    cleaned = ' '.join(full_norm.split()).strip()
    if not cleaned:
        raise WalletPassError(f'{field_name} must not be blank')
    if len(cleaned) > max_len:
        cleaned = cleaned[:max_len].rstrip()
    return cleaned


def _reject_extra_forbidden_keys(raw_map: Mapping[str, Any], *, context: str) -> None:
    for k in raw_map.keys():
        if _is_forbidden_pass_key(str(k)):
            raise WalletPassPIIViolationError(f'forbidden PII key rejected in {context}: {k}')


def _generate_safe_pass_serial() -> str:
    for _ in range(32):
        candidate = generate_safe_opaque_id('wp', 12)
        if detect_wallet_pass_pii(candidate) is None:
            return candidate
    return 'wp_a1b2c3d4e5a6b7c8d9e0a1b2'


def _base_pkpass_skeleton(
    *,
    card_kind: WalletCardKind,
    locale: str,
    pass_type_identifier: str,
    team_identifier: str,
    serial_number: str,
    background_rgb: str,
    foreground_rgb: str,
    label_rgb: str,
    header_fields: list[dict[str, str]],
    primary_fields: list[dict[str, str]],
    secondary_fields: list[dict[str, str]],
    auxiliary_fields: list[dict[str, str]],
    back_fields: list[dict[str, str]],
) -> dict[str, Any]:
    title = CARD_TITLES_I18N[card_kind][locale]
    return {
        'formatVersion': 1,
        'passTypeIdentifier': pass_type_identifier,
        'serialNumber': serial_number,
        'teamIdentifier': team_identifier,
        'organizationName': DEFAULT_ORG_NAME,
        'description': title,
        'logoText': 'Go2China',
        'backgroundColor': background_rgb,
        'foregroundColor': foreground_rgb,
        'labelColor': label_rgb,
        'sharingProhibited': False,
        'generic': {
            'headerFields': header_fields,
            'primaryFields': primary_fields,
            'secondaryFields': secondary_fields,
            'auxiliaryFields': auxiliary_fields,
            'backFields': back_fields,
        },
        'userInfo': {
            'schema': 'G2C-wallet-survival-pass.1',
            'card_kind': card_kind,
            'locale': locale,
            'offline_ready': True,
            'zero_pii_lockscreen_safe': True,
            'supported_locales': list(SUPPORTED_WALLET_LOCALES),
        },
    }


def _metadata_envelope(
    *,
    card_kind: WalletCardKind,
    locale: str,
    brightface_zh: str,
    pass_json: dict[str, Any],
    disclaimer_zh: str | None = None,
    disclaimer_localized: str | None = None,
) -> dict[str, Any]:
    return {
        'schema': 'G2C-wallet-survival-card.1',
        'card_kind': card_kind,
        'locale': locale,
        'title': CARD_TITLES_I18N[card_kind][locale],
        'subtitle': CARD_SUBTITLES_I18N[card_kind][locale],
        'titles_i18n': dict(CARD_TITLES_I18N[card_kind]),
        'subtitles_i18n': dict(CARD_SUBTITLES_I18N[card_kind]),
        'lockscreen_privacy_note': LOCKSCREEN_PRIVACY_NOTE_I18N[locale],
        'brightface_zh': brightface_zh,
        'single_ack_verified': True,
        'offline_fallback_mode': 'brightface_show_card',
        'disclaimer_zh': disclaimer_zh,
        'disclaimer_localized': disclaimer_localized,
        'pass_json': pass_json,
    }


def build_arrival_transit_card(
    *,
    hub_code: str = 'PVG',
    terminal: str | None = None,
    transit_240h_mode: bool = True,
    locale: str = 'en',
    pass_type_identifier: str | None = None,
    team_identifier: str | None = None,
    env: Mapping[str, str] | None = None,
    extra_fields: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Card 1: Arrival port / airport express transfer & 240h transit visa-free survival card."""
    if extra_fields is not None:
        _reject_extra_forbidden_keys(extra_fields, context='arrival_transit.extra_fields')
    loc = _normalize_locale(locale)
    pass_type_id, team_id = resolve_pass_identifiers(
        env,
        pass_type_identifier=pass_type_identifier,
        team_identifier=team_identifier,
    )
    code = (hub_code or 'PVG').strip().upper()
    hub = VERIFIED_ARRIVAL_HUBS.get(code)
    if hub is None:
        raise WalletPassError(f'unsupported arrival hub_code: {hub_code!r}')
    selected_terminal = (terminal or hub['default_terminal']).strip()
    if selected_terminal not in hub['terminals']:
        raise WalletPassError(
            f'invalid terminal {selected_terminal!r} for {code}; valid: {hub["terminals"]}'
        )

    terminal_zh = hub['terminal_zh'][selected_terminal]
    address_zh = hub['address_zh'][selected_terminal]
    brightface_zh = f'师傅您好，请送我到{terminal_zh}，地址：{address_zh}。谢谢！'
    validate_brightface_single_ack(brightface_zh, context='arrival_transit.brightface_zh')

    transit_label = (
        '240h Transit Visa-Free (65 ports / 24 provinces)'
        if hub['is_mainland_cn'] and transit_240h_mode
        else ('HK SAR Independent Entry Rules' if not hub['is_mainland_cn'] else 'Standard Port Entry')
    )
    express_line = hub['express_line_zh'] if loc == 'zh' else hub['express_line_en']
    border_note_loc = BORDER_AUTHORITY_DISCLAIMER_I18N[loc]
    border_note_zh = BORDER_AUTHORITY_DISCLAIMER_I18N['zh']

    serial = _generate_safe_pass_serial()
    pass_json = _base_pkpass_skeleton(
        card_kind='arrival_transit',
        locale=loc,
        pass_type_identifier=pass_type_id,
        team_identifier=team_id,
        serial_number=serial,
        background_rgb='rgb(31, 58, 104)',
        foreground_rgb='rgb(255, 255, 255)',
        label_rgb='rgb(219, 232, 255)',
        header_fields=[
            {'key': 'hub', 'label': 'PORT', 'value': f'{code} {selected_terminal}'},
        ],
        primary_fields=[
            {'key': 'airport', 'label': 'ARRIVAL HUB', 'value': f'{hub["name_zh"]} ({code})'},
        ],
        secondary_fields=[
            {'key': 'express', 'label': 'CITY EXPRESS', 'value': express_line},
            {'key': 'transit', 'label': 'POLICY', 'value': transit_label},
        ],
        auxiliary_fields=[
            {'key': 'nia', 'label': 'OFFICIAL ARRIVAL CARD', 'value': hub['official_nia_url']},
        ],
        back_fields=[
            {'key': 'brightface_zh', 'label': 'SHOW DRIVER (ZH)', 'value': brightface_zh},
            {'key': 'transit_rule_zh', 'label': 'BORDER NOTICE (ZH)', 'value': border_note_zh},
            {'key': 'transit_rule_loc', 'label': 'BORDER NOTICE', 'value': border_note_loc},
            {'key': 'privacy', 'label': 'LOCKSCREEN PRIVACY', 'value': LOCKSCREEN_PRIVACY_NOTE_I18N[loc]},
        ],
    )
    result = _metadata_envelope(
        card_kind='arrival_transit',
        locale=loc,
        brightface_zh=brightface_zh,
        pass_json=pass_json,
        disclaimer_zh=border_note_zh,
        disclaimer_localized=border_note_loc,
    )
    assert_zero_pii_pass_payload(result, context='wallet_pass.arrival_transit')
    return result


def build_hotel_taxi_card(
    *,
    hotel_name_zh: str,
    hotel_address_zh: str,
    city_label: str | None = None,
    locale: str = 'en',
    pass_type_identifier: str | None = None,
    team_identifier: str | None = None,
    env: Mapping[str, str] | None = None,
    forbidden_names: Sequence[str] = (),
    extra_fields: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Card 2: Pure Simplified Chinese BrightFace hotel taxi card (ZERO room/guest/order PII)."""
    if extra_fields is not None:
        _reject_extra_forbidden_keys(extra_fields, context='hotel_taxi.extra_fields')
    loc = _normalize_locale(locale)
    pass_type_id, team_id = resolve_pass_identifiers(
        env,
        pass_type_identifier=pass_type_identifier,
        team_identifier=team_identifier,
    )
    clean_name = _clean_required_text(
        hotel_name_zh,
        field_name='hotel_name_zh',
        max_len=80,
        forbidden_names=forbidden_names,
    )
    clean_addr = _clean_required_text(
        hotel_address_zh,
        field_name='hotel_address_zh',
        max_len=140,
        forbidden_names=forbidden_names,
    )
    clean_city = (
        _clean_required_text(city_label, field_name='city_label', max_len=40, forbidden_names=forbidden_names)
        if city_label
        else '中国'
    )

    brightface_zh = f'师傅您好，请送我去这家酒店：{clean_name}，地址：{clean_addr}。谢谢！'
    validate_brightface_single_ack(brightface_zh, context='hotel_taxi.brightface_zh')

    serial = _generate_safe_pass_serial()
    pass_json = _base_pkpass_skeleton(
        card_kind='hotel_taxi',
        locale=loc,
        pass_type_identifier=pass_type_id,
        team_identifier=team_id,
        serial_number=serial,
        background_rgb='rgb(250, 246, 239)',
        foreground_rgb='rgb(31, 26, 21)',
        label_rgb='rgb(86, 78, 71)',
        header_fields=[
            {'key': 'city', 'label': 'TAXI CARD', 'value': clean_city},
        ],
        primary_fields=[
            {'key': 'hotel_zh', 'label': '请送我去这家酒店', 'value': clean_name},
        ],
        secondary_fields=[
            {'key': 'address_zh', 'label': '酒店地址（不含房号）', 'value': clean_addr},
        ],
        auxiliary_fields=[
            {'key': 'polite_zh', 'label': '纯中文出示', 'value': '请走正规计价路线，谢谢'},
        ],
        back_fields=[
            {'key': 'brightface_zh', 'label': 'BRIGHTFACE DRIVER CARD', 'value': brightface_zh},
            {'key': 'privacy', 'label': 'ZERO-PII NOTICE', 'value': LOCKSCREEN_PRIVACY_NOTE_I18N[loc]},
        ],
    )
    result = _metadata_envelope(
        card_kind='hotel_taxi',
        locale=loc,
        brightface_zh=brightface_zh,
        pass_json=pass_json,
    )
    assert_zero_pii_pass_payload(result, context='wallet_pass.hotel_taxi', forbidden_names=forbidden_names)
    return result


def build_dietary_allergy_card(
    *,
    allergens: Sequence[str] = (),
    dietary_rules: Sequence[str] = (),
    severe_mode: bool = False,
    locale: str = 'en',
    pass_type_identifier: str | None = None,
    team_identifier: str | None = None,
    env: Mapping[str, str] | None = None,
    extra_fields: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Card 3: Pure Simplified Chinese allergy / Halal / vegetarian alert card with mandatory disclaimer."""
    if extra_fields is not None:
        _reject_extra_forbidden_keys(extra_fields, context='dietary_allergy.extra_fields')
    loc = _normalize_locale(locale)
    pass_type_id, team_id = resolve_pass_identifiers(
        env,
        pass_type_identifier=pass_type_identifier,
        team_identifier=team_identifier,
    )

    norm_allergens: list[str] = []
    for item in allergens:
        key = str(item).strip().lower()
        if key not in CLOSED_ALLERGENS:
            raise WalletPassError(f'unsupported allergen key: {item!r}')
        if key not in norm_allergens:
            norm_allergens.append(key)

    norm_rules: list[str] = []
    for item in dietary_rules:
        key = str(item).strip().lower()
        if key not in CLOSED_DIETARY_RULES:
            raise WalletPassError(f'unsupported dietary rule key: {item!r}')
        if key not in norm_rules:
            norm_rules.append(key)

    if not norm_allergens and not norm_rules:
        raise WalletPassError('at least one allergen or dietary rule is required')

    zh_parts: list[str] = ['您好，点餐前请帮我们确认饮食要求：']
    concise_zh_tags: list[str] = []
    summary_en_parts: list[str] = []
    if norm_allergens:
        zh_names = '、'.join(CLOSED_ALLERGENS[k][0] for k in norm_allergens)
        en_names = ', '.join(CLOSED_ALLERGENS[k][1] for k in norm_allergens)
        zh_parts.append(IMMUTABLE_ALLERGY_SENTENCE_ZH.format(zh_names))
        concise_zh_tags.append(f'过敏：{zh_names}')
        summary_en_parts.append(f'Allergies: {en_names}')
    if norm_rules:
        zh_parts.extend(CLOSED_DIETARY_RULES[k][0] for k in norm_rules)
        concise_zh_tags.append('·'.join(CLOSED_DIETARY_RULES[k][1] for k in norm_rules))
        summary_en_parts.append('Dietary: ' + '; '.join(CLOSED_DIETARY_RULES[k][2] for k in norm_rules))
    if severe_mode:
        zh_parts.append('重要提醒：误食可能引起严重反应，如无法确认配料请勿上菜，紧急情况请拨打120。')
    zh_parts.append('谢谢！')

    brightface_zh = ''.join(zh_parts)
    validate_brightface_single_ack(brightface_zh, context='dietary_allergy.brightface_zh')

    # P2-1: Concise front field on Apple Wallet face; full BrightFace & full disclaimer live in backFields.
    concise_front_zh = ' · '.join(concise_zh_tags)
    disclaimer_zh = KITCHEN_CROSS_CONTAMINATION_DISCLAIMER_I18N['zh']
    disclaimer_loc = KITCHEN_CROSS_CONTAMINATION_DISCLAIMER_I18N[loc]
    short_warn_loc = KITCHEN_SHORT_WARNING_I18N[loc]

    serial = _generate_safe_pass_serial()
    pass_json = _base_pkpass_skeleton(
        card_kind='dietary_allergy',
        locale=loc,
        pass_type_identifier=pass_type_id,
        team_identifier=team_id,
        serial_number=serial,
        background_rgb='rgb(192, 53, 43)',
        foreground_rgb='rgb(255, 255, 255)',
        label_rgb='rgb(255, 224, 220)',
        header_fields=[
            {'key': 'alert', 'label': 'DINING ALERT', 'value': '120 EMERGENCY'},
        ],
        primary_fields=[
            {'key': 'diet_zh_summary', 'label': '请给餐厅工作人员看', 'value': concise_front_zh},
        ],
        secondary_fields=[
            {'key': 'summary', 'label': 'ITEMS', 'value': ' · '.join(summary_en_parts)},
        ],
        auxiliary_fields=[
            {'key': 'cross_contam_short', 'label': 'CROSS-CONTAMINATION', 'value': short_warn_loc},
        ],
        back_fields=[
            {'key': 'brightface_zh', 'label': '纯中文完整出示文案', 'value': brightface_zh},
            {'key': 'disclaimer_zh', 'label': '后厨交叉污染免责声明', 'value': disclaimer_zh},
            {'key': 'disclaimer_loc', 'label': 'SAFETY DISCLAIMER', 'value': disclaimer_loc},
            {'key': 'privacy', 'label': 'LOCKSCREEN PRIVACY', 'value': LOCKSCREEN_PRIVACY_NOTE_I18N[loc]},
        ],
    )
    result = _metadata_envelope(
        card_kind='dietary_allergy',
        locale=loc,
        brightface_zh=brightface_zh,
        pass_json=pass_json,
        disclaimer_zh=disclaimer_zh,
        disclaimer_localized=disclaimer_loc,
    )
    assert_zero_pii_pass_payload(result, context='wallet_pass.dietary_allergy')
    return result


def build_emergency_sos_card(
    *,
    embassy_country_code: str = 'US',
    locale: str = 'en',
    pass_type_identifier: str | None = None,
    team_identifier: str | None = None,
    env: Mapping[str, str] | None = None,
    extra_fields: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Card 4: Physically partitioned Emergency Dispatch (110/120/119/122) vs Immigration/Consular (12367/12308/Embassy)."""
    if extra_fields is not None:
        _reject_extra_forbidden_keys(extra_fields, context='emergency_sos.extra_fields')
    loc = _normalize_locale(locale)
    pass_type_id, team_id = resolve_pass_identifiers(
        env,
        pass_type_identifier=pass_type_identifier,
        team_identifier=team_identifier,
    )
    cc = (embassy_country_code or 'US').strip().upper()
    embassy = VERIFIED_EMBASSY_DIRECTORY.get(cc)
    if embassy is None:
        raise WalletPassError(
            f'unsupported embassy_country_code: {embassy_country_code!r}; '
            f'supported: {sorted(VERIFIED_EMBASSY_DIRECTORY)}'
        )

    # P0-3: BrightFace life-emergency script ONLY calls 110/120/119/122 + Embassy — NEVER mixes 12367!
    brightface_zh = (
        f'您好，我遇到紧急情况，需要立即救助。请帮我拨打报警电话110或医疗急救120，'
        f'并协助联系{embassy["name_zh"]}（地址：{embassy["address_zh"]}）。谢谢！'
    )
    validate_brightface_single_ack(brightface_zh, context='emergency_sos.brightface_zh')

    boundary_zh = EMERGENCY_BOUNDARY_DISCLAIMER_I18N['zh']
    boundary_loc = EMERGENCY_BOUNDARY_DISCLAIMER_I18N[loc]
    embassy_display = embassy['name_zh'] if loc == 'zh' else embassy['name_en']
    dispatch_line = '110 Police · 120 Ambulance · 119 Fire · 122 Traffic'

    serial = _generate_safe_pass_serial()
    pass_json = _base_pkpass_skeleton(
        card_kind='emergency_sos',
        locale=loc,
        pass_type_identifier=pass_type_id,
        team_identifier=team_id,
        serial_number=serial,
        background_rgb='rgb(20, 92, 66)',
        foreground_rgb='rgb(255, 255, 255)',
        label_rgb='rgb(205, 240, 226)',
        header_fields=[
            {'key': 'sos', 'label': 'EMERGENCY DISPATCH', 'value': '110 · 120 · 119 · 122'},
        ],
        primary_fields=[
            {'key': 'emergency_dispatch', 'label': 'LIFE & SAFETY EMERGENCY', 'value': dispatch_line},
        ],
        secondary_fields=[
            {'key': 'immigration_inquiry', 'label': 'IMMIGRATION POLICY (NON-SOS)', 'value': '12367 NIA · 12308 MFA'},
            {'key': 'embassy', 'label': f'EMBASSY ({cc})', 'value': embassy_display},
        ],
        auxiliary_fields=[
            {'key': 'consulate_switchboard', 'label': 'EMBASSY SWITCHBOARD', 'value': embassy['switchboard']},
        ],
        back_fields=[
            {'key': 'emergency_boundary_zh', 'label': '急救边界声明', 'value': boundary_zh},
            {'key': 'emergency_boundary_loc', 'label': 'EMERGENCY BOUNDARY NOTICE', 'value': boundary_loc},
            {'key': 'brightface_zh', 'label': 'SHOW BYSTANDER (ZH)', 'value': brightface_zh},
            {'key': 'embassy_addr_zh', 'label': 'EMBASSY ADDRESS (ZH)', 'value': embassy['address_zh']},
            {'key': 'privacy', 'label': 'LOCKSCREEN PRIVACY', 'value': LOCKSCREEN_PRIVACY_NOTE_I18N[loc]},
        ],
    )
    result = _metadata_envelope(
        card_kind='emergency_sos',
        locale=loc,
        brightface_zh=brightface_zh,
        pass_json=pass_json,
        disclaimer_zh=boundary_zh,
        disclaimer_localized=boundary_loc,
    )
    result['emergency_dispatch_hotlines'] = [dict(h) for h in EMERGENCY_DISPATCH_HOTLINES]
    result['immigration_consular_hotlines'] = [dict(h) for h in IMMIGRATION_CONSULAR_HOTLINES]
    result['official_hotlines'] = [dict(h) for h in PUBLIC_EMERGENCY_HOTLINES]
    result['emergency_boundary_notice_i18n'] = dict(EMERGENCY_BOUNDARY_DISCLAIMER_I18N)
    result['verified_embassy'] = dict(embassy)
    assert_zero_pii_pass_payload(
        result,
        context='wallet_pass.emergency_sos',
        allow_official_emergency_numbers=True,
    )
    return result


def build_survival_wallet_kit(
    *,
    hotel_name_zh: str,
    hotel_address_zh: str,
    hub_code: str = 'PVG',
    terminal: str | None = None,
    transit_240h_mode: bool = True,
    city_label: str | None = None,
    allergens: Sequence[str] = ('peanut',),
    dietary_rules: Sequence[str] = (),
    severe_allergy_mode: bool = False,
    embassy_country_code: str = 'US',
    locale: str = 'en',
    forbidden_names: Sequence[str] = (),
    pass_type_identifier: str | None = None,
    team_identifier: str | None = None,
    env: Mapping[str, str] | None = None,
    enforce_switch: bool = True,
) -> dict[str, Any]:
    """Build the complete 4-card offline zero-PII Wallet Survival Kit (fail-closed switch by default)."""
    if enforce_switch:
        require_wallet_pass_enabled(env)
    loc = _normalize_locale(locale)
    pass_type_id, team_id = resolve_pass_identifiers(
        env,
        pass_type_identifier=pass_type_identifier,
        team_identifier=team_identifier,
    )
    cards = [
        build_arrival_transit_card(
            hub_code=hub_code,
            terminal=terminal,
            transit_240h_mode=transit_240h_mode,
            locale=loc,
            pass_type_identifier=pass_type_id,
            team_identifier=team_id,
            env=env,
        ),
        build_hotel_taxi_card(
            hotel_name_zh=hotel_name_zh,
            hotel_address_zh=hotel_address_zh,
            city_label=city_label,
            locale=loc,
            pass_type_identifier=pass_type_id,
            team_identifier=team_id,
            env=env,
            forbidden_names=forbidden_names,
        ),
        build_dietary_allergy_card(
            allergens=allergens,
            dietary_rules=dietary_rules,
            severe_mode=severe_allergy_mode,
            locale=loc,
            pass_type_identifier=pass_type_id,
            team_identifier=team_id,
            env=env,
        ),
        build_emergency_sos_card(
            embassy_country_code=embassy_country_code,
            locale=loc,
            pass_type_identifier=pass_type_id,
            team_identifier=team_id,
            env=env,
        ),
    ]
    kit = {
        'schema': 'G2C-wallet-survival-kit.1',
        'locale': loc,
        'supported_locales': list(SUPPORTED_WALLET_LOCALES),
        'pass_type_identifier': pass_type_id,
        'team_identifier': team_id,
        'card_count': len(cards),
        'card_order': list(WALLET_CARD_ORDER),
        'zero_pii_verified': True,
        'offline_ready': True,
        'lockscreen_privacy_note': LOCKSCREEN_PRIVACY_NOTE_I18N[loc],
        'cards': cards,
    }
    assert_zero_pii_pass_payload(
        kit,
        context='wallet_pass.kit',
        allow_official_emergency_numbers=True,
        forbidden_names=forbidden_names,
    )
    return kit


# ---------------------------------------------------------------------------
# 5. Hardened Archive Validation, Deterministic PNG Assets & PKCS#7 Signing
# ---------------------------------------------------------------------------

_SAFE_ARCHIVE_FILENAME_RE = re.compile(r'^[A-Za-z0-9._@-]+(?:/[A-Za-z0-9._@-]+){0,2}$')
_SHA1_HEX_RE = re.compile(r'^[0-9a-f]{40}$')


def _validate_archive_filename(filename: str) -> None:
    """Enforce strict safe relative filename allowlist (no traversal, leading slash, backslash, or controls)."""
    if not isinstance(filename, str) or not filename or len(filename) > 128:
        raise WalletPassError('invalid archive filename')
    if filename.startswith('/') or '\\' in filename or '..' in filename.split('/'):
        raise WalletPassError('unsafe path traversal in archive filename')
    if any(ord(ch) < 0x20 or ord(ch) == 0x7F for ch in filename):
        raise WalletPassError('control character in archive filename')
    if not _SAFE_ARCHIVE_FILENAME_RE.fullmatch(filename):
        raise WalletPassError('disallowed characters in archive filename')


def _make_solid_png(width: int, height: int, rgb: tuple[int, int, int]) -> bytes:
    """Create a valid minimal RGB PNG without external image dependencies."""
    r, g, b = rgb
    raw_row = b'\x00' + bytes((r, g, b)) * width
    raw_data = raw_row * height
    compressed = zlib.compress(raw_data, level=9)

    def _chunk(chunk_type: bytes, data: bytes) -> bytes:
        crc = binascii.crc32(chunk_type + data) & 0xFFFFFFFF
        return struct.pack('>I', len(data)) + chunk_type + data + struct.pack('>I', crc)

    ihdr = struct.pack('>IIBBBBB', width, height, 8, 2, 0, 0, 0)
    return b'\x89PNG\r\n\x1a\n' + _chunk(b'IHDR', ihdr) + _chunk(b'IDAT', compressed) + _chunk(b'IEND', b'')


_CARD_ICON_RGB: Mapping[WalletCardKind, tuple[int, int, int]] = MappingProxyType({
    'arrival_transit': (31, 58, 104),
    'hotel_taxi': (192, 53, 43),
    'dietary_allergy': (192, 53, 43),
    'emergency_sos': (20, 92, 66),
})


class PassManifestSigner(Protocol):
    """Controlled signing boundary for Apple PassKit `manifest.json` detached PKCS#7 signatures."""

    @property
    def has_wwdr_chain(self) -> bool: ...

    def sign_manifest(self, manifest_bytes: bytes) -> bytes: ...


class Pkcs7CertificatePassSigner:
    """Detached DER PKCS#7 signer validating PEM integrity, cert/key match, and validity window."""

    def __init__(
        self,
        *,
        signer_cert_pem: bytes | str,
        signer_key_pem: bytes | str,
        wwdr_cert_pem: bytes | str | None = None,
        key_password: bytes | None = None,
        now: datetime | None = None,
    ) -> None:
        try:
            cert_bytes = signer_cert_pem.encode('utf-8') if isinstance(signer_cert_pem, str) else bytes(signer_cert_pem)
            key_bytes = signer_key_pem.encode('utf-8') if isinstance(signer_key_pem, str) else bytes(signer_key_pem)
            cert = x509.load_pem_x509_certificate(cert_bytes)
            key = serialization.load_pem_private_key(key_bytes, password=key_password)
        except Exception as exc:  # noqa: BLE001 - never echo raw key material
            raise WalletPassError('invalid signing certificate or private key PEM') from exc

        if not isinstance(key, (rsa.RSAPrivateKey, ec.EllipticCurvePrivateKey)):
            raise WalletPassError('signing key must be RSA or EC private key')

        # P1-2: Verify private key matches certificate public key.
        cert_pub_der = cert.public_key().public_bytes(
            serialization.Encoding.DER,
            serialization.PublicFormat.SubjectPublicKeyInfo,
        )
        key_pub_der = key.public_key().public_bytes(
            serialization.Encoding.DER,
            serialization.PublicFormat.SubjectPublicKeyInfo,
        )
        if cert_pub_der != key_pub_der:
            raise WalletPassError('signing private key does not match certificate public key')

        # P1-2: Verify certificate validity window.
        check_time = datetime.now(timezone.utc) if now is None else now.astimezone(timezone.utc)
        if check_time < cert.not_valid_before_utc or check_time > cert.not_valid_after_utc:
            raise WalletPassError('signing certificate expired or not yet valid')

        wwdr: x509.Certificate | None = None
        if wwdr_cert_pem is not None:
            try:
                wwdr_bytes = wwdr_cert_pem.encode('utf-8') if isinstance(wwdr_cert_pem, str) else bytes(wwdr_cert_pem)
                if wwdr_bytes.strip():
                    wwdr = x509.load_pem_x509_certificate(wwdr_bytes)
            except Exception as exc:  # noqa: BLE001
                raise WalletPassError('invalid WWDR intermediate certificate PEM') from exc
            if wwdr is not None:
                if check_time < wwdr.not_valid_before_utc or check_time > wwdr.not_valid_after_utc:
                    raise WalletPassError('WWDR intermediate certificate expired or not yet valid')
                if not _is_ca_certificate(wwdr):
                    raise WalletPassError('WWDR intermediate certificate is not a CA (BasicConstraints.ca != True)')
                if cert.fingerprint(hashes.SHA256()) == wwdr.fingerprint(hashes.SHA256()):
                    raise WalletPassError('signing certificate must be issued by WWDR CA, not the CA itself')
                if cert.issuer != wwdr.subject:
                    raise WalletPassError('signing certificate issuer does not match WWDR intermediate certificate')
                try:
                    cert.verify_directly_issued_by(wwdr)
                except Exception as exc:  # noqa: BLE001
                    raise WalletPassError('signing certificate failed WWDR issuer signature verification') from exc

        self._cert = cert
        self._key = key
        self._wwdr = wwdr

    @property
    def has_wwdr_chain(self) -> bool:
        return self._wwdr is not None

    @classmethod
    def from_env(
        cls,
        env: Mapping[str, str] | None = None,
        *,
        now: datetime | None = None,
    ) -> 'Pkcs7CertificatePassSigner | None':
        source = os.environ if env is None else env
        cert_raw = (source.get(ENV_WALLET_PASS_CERT_PEM) or '').strip()
        key_raw = (source.get(ENV_WALLET_PASS_KEY_PEM) or '').strip()
        if not cert_raw or not key_raw:
            return None
        wwdr_raw = (source.get(ENV_WALLET_PASS_WWDR_PEM) or '').strip() or None
        return cls(
            signer_cert_pem=cert_raw.replace('\\n', '\n'),
            signer_key_pem=key_raw.replace('\\n', '\n'),
            wwdr_cert_pem=wwdr_raw.replace('\\n', '\n') if wwdr_raw else None,
            now=now,
        )

    def sign_manifest(self, manifest_bytes: bytes) -> bytes:
        builder = pkcs7.PKCS7SignatureBuilder().set_data(manifest_bytes).add_signer(
            self._cert,
            self._key,
            hashes.SHA256(),
        )
        if self._wwdr is not None:
            builder = builder.add_certificate(self._wwdr)
        return builder.sign(
            serialization.Encoding.DER,
            [pkcs7.PKCS7Options.DetachedSignature, pkcs7.PKCS7Options.Binary],
        )


def build_pkpass_manifest(files: Mapping[str, bytes]) -> dict[str, str]:
    """Compute Apple PassKit SHA-1 hex manifest after validating every filename against safe relative allowlist."""
    manifest: dict[str, str] = {}
    for filename, content in sorted(files.items()):
        _validate_archive_filename(filename)
        if filename in ('manifest.json', 'signature'):
            raise WalletPassError(f'reserved file must not be listed in manifest: {filename}')
        if not isinstance(content, (bytes, bytearray)):
            raise WalletPassError(f'archive entry content must be bytes: {filename}')
        manifest[filename] = hashlib.sha1(content).hexdigest()  # noqa: S324 - Apple PassKit spec requires SHA-1
    return manifest


_MAX_DER_SIGNATURE_BYTES = 1024 * 1024  # 1 MiB ceiling against ASN.1 memory DoS
_MAX_DER_DEPTH = 16

_OID_PKCS7_DATA = '1.2.840.113549.1.7.1'
_OID_PKCS7_SIGNED_DATA = '1.2.840.113549.1.7.2'
_OID_ATTR_CONTENT_TYPE = '1.2.840.113549.1.9.3'
_OID_ATTR_MESSAGE_DIGEST = '1.2.840.113549.1.9.4'

_DIGEST_OID_TO_HASH: Mapping[str, tuple[type[hashes.HashAlgorithm], str]] = MappingProxyType({
    '2.16.840.1.101.3.4.2.1': (hashes.SHA256, 'sha256'),
    '2.16.840.1.101.3.4.2.2': (hashes.SHA384, 'sha384'),
    '2.16.840.1.101.3.4.2.3': (hashes.SHA512, 'sha512'),
})

_RSA_SIG_OID_TO_HASH: Mapping[str, str | None] = MappingProxyType({
    '1.2.840.113549.1.1.1': None,       # rsaEncryption (uses SignerInfo.digestAlgorithm)
    '1.2.840.113549.1.1.11': 'sha256',  # sha256WithRSAEncryption
    '1.2.840.113549.1.1.12': 'sha384',  # sha384WithRSAEncryption
    '1.2.840.113549.1.1.13': 'sha512',  # sha512WithRSAEncryption
})

_ECDSA_SIG_OID_TO_HASH: Mapping[str, str | None] = MappingProxyType({
    '1.2.840.10045.2.1': None,          # ecPublicKey (uses SignerInfo.digestAlgorithm)
    '1.2.840.10045.4.3.2': 'sha256',    # ecdsa-with-SHA256
    '1.2.840.10045.4.3.3': 'sha384',    # ecdsa-with-SHA384
    '1.2.840.10045.4.3.4': 'sha512',    # ecdsa-with-SHA512
})


@dataclass(frozen=True)
class _DerElement:
    tag: int
    raw: bytes
    value: bytes
    end: int


def _read_der_tlv(data: bytes, offset: int, end: int) -> _DerElement:
    if offset >= end:
        raise WalletPassError('truncated DER element in PKCS#7 signature')
    tag = data[offset]
    if (tag & 0x1F) == 0x1F:
        raise WalletPassError('unsupported multi-byte DER tag in PKCS#7 signature')
    pos = offset + 1
    if pos >= end:
        raise WalletPassError('truncated DER length in PKCS#7 signature')
    first_len = data[pos]
    pos += 1
    if first_len == 0x80:
        raise WalletPassError('indefinite-length BER encoding forbidden in DER PKCS#7 signature')
    if first_len < 0x80:
        length = first_len
    else:
        num_octets = first_len & 0x7F
        if num_octets == 0 or num_octets > 4 or pos + num_octets > end:
            raise WalletPassError('invalid DER length encoding in PKCS#7 signature')
        if data[pos] == 0x00:
            raise WalletPassError('non-canonical DER length (leading zero) in PKCS#7 signature')
        length = int.from_bytes(data[pos : pos + num_octets], 'big')
        if length < 0x80:
            raise WalletPassError('non-canonical DER length (overlong) in PKCS#7 signature')
        pos += num_octets
    val_end = pos + length
    if val_end > end:
        raise WalletPassError('DER element extends past container boundary in PKCS#7 signature')
    return _DerElement(tag=tag, raw=data[offset:val_end], value=data[pos:val_end], end=val_end)


def _read_der_children(value: bytes, *, depth: int = 0) -> list[_DerElement]:
    if depth > _MAX_DER_DEPTH:
        raise WalletPassError('DER nesting depth exceeded in PKCS#7 signature')
    items: list[_DerElement] = []
    pos = 0
    end = len(value)
    while pos < end:
        el = _read_der_tlv(value, pos, end)
        items.append(el)
        pos = el.end
    return items


def _decode_der_oid(value: bytes) -> str:
    """Decode DER OBJECT IDENTIFIER per ITU-T X.690 §8.19 (VLQ for all subidentifiers including first)."""
    if not value:
        raise WalletPassError('empty DER OID in PKCS#7 signature')
    subids: list[int] = []
    i = 0
    n = len(value)
    while i < n:
        if value[i] == 0x80:
            raise WalletPassError('non-canonical DER OID subidentifier in PKCS#7 signature')
        sub = 0
        while True:
            if i >= n:
                raise WalletPassError('truncated DER OID subidentifier in PKCS#7 signature')
            b = value[i]
            i += 1
            sub = (sub << 7) | (b & 0x7F)
            if not (b & 0x80):
                break
        subids.append(sub)
    first_sub = subids[0]
    if first_sub < 40:
        first_arc, second_arc = 0, first_sub
    elif first_sub < 80:
        first_arc, second_arc = 1, first_sub - 40
    else:
        first_arc, second_arc = 2, first_sub - 80
    arcs = [str(first_arc), str(second_arc), *(str(s) for s in subids[1:])]
    return '.'.join(arcs)


def _decode_der_integer(value: bytes) -> int:
    if not value:
        raise WalletPassError('empty DER integer in PKCS#7 signature')
    if len(value) > 1:
        if value[0] == 0x00 and (value[1] & 0x80) == 0:
            raise WalletPassError('non-canonical DER integer in PKCS#7 signature')
        if value[0] == 0xFF and (value[1] & 0x80) != 0:
            raise WalletPassError('non-canonical DER integer in PKCS#7 signature')
    return int.from_bytes(value, 'big', signed=True)


def _parse_algorithm_oid(el: _DerElement, *, depth: int) -> str:
    if el.tag != 0x30:
        raise WalletPassError('AlgorithmIdentifier must be DER SEQUENCE')
    parts = _read_der_children(el.value, depth=depth + 1)
    if not parts or parts[0].tag != 0x06 or len(parts) > 2:
        raise WalletPassError('malformed AlgorithmIdentifier in PKCS#7 signature')
    return _decode_der_oid(parts[0].value)


def _get_ca_constraints(cert: x509.Certificate) -> tuple[bool, int | None]:
    try:
        bc = cert.extensions.get_extension_for_class(x509.BasicConstraints).value
        return bool(bc.ca), bc.path_length
    except x509.ExtensionNotFound:
        return False, None


def _is_ca_certificate(cert: x509.Certificate) -> bool:
    is_ca, _ = _get_ca_constraints(cert)
    return is_ca


def _verify_cert_time_window(cert: x509.Certificate, check_time: datetime, label: str) -> None:
    if check_time < cert.not_valid_before_utc or check_time > cert.not_valid_after_utc:
        raise WalletPassError(f'{label} expired or not yet valid')


def _verify_signer_issuer_chain(
    signer_cert: x509.Certificate,
    embedded_certs: Sequence[x509.Certificate],
    *,
    trust_anchor: x509.Certificate | None,
    check_time: datetime,
) -> None:
    """Cryptographically verify signer certificate chain + BasicConstraints (ca + path_length)."""
    if trust_anchor is not None:
        _verify_cert_time_window(trust_anchor, check_time, 'trusted WWDR CA certificate')
        anchor_is_ca, anchor_path_len = _get_ca_constraints(trust_anchor)
        if not anchor_is_ca:
            raise WalletPassError('trusted WWDR anchor certificate is not a CA (BasicConstraints.ca != True)')
        if signer_cert.fingerprint(hashes.SHA256()) == trust_anchor.fingerprint(hashes.SHA256()):
            raise WalletPassError('PKCS#7 signer certificate must be issued by WWDR CA, not the CA itself')
        current = signer_cert
        visited_fps: set[bytes] = {current.fingerprint(hashes.SHA256())}
        intermediates_below = 0
        for _ in range(4):
            if current.issuer == trust_anchor.subject:
                if anchor_path_len is not None and intermediates_below > anchor_path_len:
                    raise WalletPassError(
                        f'PKCS#7 certificate chain violates WWDR CA path_length constraint '
                        f'({intermediates_below} > {anchor_path_len})'
                    )
                try:
                    current.verify_directly_issued_by(trust_anchor)
                except Exception as exc:  # noqa: BLE001
                    raise WalletPassError('PKCS#7 signer certificate chain failed WWDR CA signature verification') from exc
                return
            next_issuer: x509.Certificate | None = None
            for cand in embedded_certs:
                fp = cand.fingerprint(hashes.SHA256())
                if fp in visited_fps:
                    continue
                if cand.subject != current.issuer:
                    continue
                cand_is_ca, cand_path_len = _get_ca_constraints(cand)
                if not cand_is_ca:
                    continue
                if cand_path_len is not None and intermediates_below > cand_path_len:
                    raise WalletPassError(
                        f'PKCS#7 intermediate CA violates path_length constraint '
                        f'({intermediates_below} > {cand_path_len})'
                    )
                _verify_cert_time_window(cand, check_time, 'PKCS#7 intermediate CA certificate')
                try:
                    current.verify_directly_issued_by(cand)
                except Exception:  # noqa: BLE001
                    continue
                next_issuer = cand
                visited_fps.add(fp)
                intermediates_below += 1
                break
            if next_issuer is None:
                break
            current = next_issuer
        raise WalletPassError('PKCS#7 signer certificate does not chain to trusted WWDR CA')

    # Without an explicit WWDR anchor, if the signer is non-self-signed and its issuer is embedded,
    # enforce BasicConstraints.ca == True + validity window + direct issuer signature verification.
    if signer_cert.issuer != signer_cert.subject:
        signer_fp = signer_cert.fingerprint(hashes.SHA256())
        matching_issuers = [
            c for c in embedded_certs
            if c.subject == signer_cert.issuer and c.fingerprint(hashes.SHA256()) != signer_fp
        ]
        if matching_issuers:
            for issuer_cand in matching_issuers:
                if not _is_ca_certificate(issuer_cand):
                    continue
                try:
                    _verify_cert_time_window(issuer_cand, check_time, 'PKCS#7 embedded issuer certificate')
                    signer_cert.verify_directly_issued_by(issuer_cand)
                    return
                except Exception:  # noqa: BLE001
                    continue
            raise WalletPassError('PKCS#7 embedded issuer certificate failed CA constraint or signature verification')


def _match_signer_certificate(
    version: int,
    sid_el: _DerElement,
    certs: Sequence[x509.Certificate],
) -> x509.Certificate:
    matched: list[x509.Certificate] = []
    if version == 1:
        if sid_el.tag != 0x30:
            raise WalletPassError('PKCS#7 SignerInfo v1 sid must be IssuerAndSerialNumber SEQUENCE')
        sid_parts = _read_der_children(sid_el.value, depth=4)
        if len(sid_parts) != 2 or sid_parts[0].tag != 0x30 or sid_parts[1].tag != 0x02:
            raise WalletPassError('malformed PKCS#7 IssuerAndSerialNumber')
        issuer_der = sid_parts[0].raw
        serial_number = _decode_der_integer(sid_parts[1].value)
        for cert in certs:
            if (
                cert.serial_number == serial_number
                and cert.issuer.public_bytes(serialization.Encoding.DER) == issuer_der
            ):
                matched.append(cert)
    elif version == 3:
        if sid_el.tag != 0x80 or not sid_el.value:
            raise WalletPassError('PKCS#7 SignerInfo v3 sid must be SubjectKeyIdentifier [0] OCTET STRING')
        target_ski = sid_el.value
        for cert in certs:
            try:
                cert_ski = cert.extensions.get_extension_for_class(x509.SubjectKeyIdentifier).value.digest
            except x509.ExtensionNotFound:
                continue
            if hmac.compare_digest(cert_ski, target_ski):
                matched.append(cert)
    else:
        raise WalletPassError(f'unsupported PKCS#7 SignerInfo version: {version}')

    if not matched:
        raise WalletPassError('PKCS#7 SignerInfo references a certificate not embedded in SignedData')
    if len(matched) > 1:
        unique_fps = {c.fingerprint(hashes.SHA256()) for c in matched}
        if len(unique_fps) > 1:
            raise WalletPassError('ambiguous PKCS#7 SignerIdentifier matches multiple distinct certificates')
    return matched[0]


def _verify_public_key_signature(
    signer_cert: x509.Certificate,
    *,
    sig_alg_oid: str,
    digest_alg_cls: type[hashes.HashAlgorithm],
    digest_name: str,
    data_to_verify: bytes,
    signature_bytes: bytes,
) -> None:
    if not signature_bytes:
        raise WalletPassError('empty cryptographic signature in PKCS#7 SignerInfo')
    pub_key = signer_cert.public_key()
    try:
        if isinstance(pub_key, rsa.RSAPublicKey):
            if sig_alg_oid not in _RSA_SIG_OID_TO_HASH:
                raise WalletPassError(f'unsupported RSA signature algorithm OID in PKCS#7: {sig_alg_oid}')
            required_hash = _RSA_SIG_OID_TO_HASH[sig_alg_oid]
            if required_hash is not None and required_hash != digest_name:
                raise WalletPassError('PKCS#7 RSA signature algorithm hash does not match digestAlgorithm')
            pub_key.verify(signature_bytes, data_to_verify, padding.PKCS1v15(), digest_alg_cls())
        elif isinstance(pub_key, ec.EllipticCurvePublicKey):
            if sig_alg_oid not in _ECDSA_SIG_OID_TO_HASH:
                raise WalletPassError(f'unsupported ECDSA signature algorithm OID in PKCS#7: {sig_alg_oid}')
            required_hash = _ECDSA_SIG_OID_TO_HASH[sig_alg_oid]
            if required_hash is not None and required_hash != digest_name:
                raise WalletPassError('PKCS#7 ECDSA signature algorithm hash does not match digestAlgorithm')
            pub_key.verify(signature_bytes, data_to_verify, ec.ECDSA(digest_alg_cls()))
        else:
            raise WalletPassError('unsupported signer public key type in PKCS#7 certificate')
    except WalletPassError:
        raise
    except InvalidSignature as exc:
        raise WalletPassError('PKCS#7 cryptographic signature verification failed') from exc
    except Exception as exc:  # noqa: BLE001
        raise WalletPassError('PKCS#7 cryptographic signature verification error') from exc


def _validate_der_pkcs7_signature(
    sig_bytes: bytes,
    *,
    manifest_bytes: bytes,
    trusted_cert_pem: bytes | str | None = None,
    trusted_wwdr_pem: bytes | str | None = None,
    now: datetime | None = None,
) -> list[x509.Certificate]:
    """Perform real cryptographic detached CMS/PKCS#7 verification over exact `manifest.json` bytes.

    Verifies RFC 5652 / RFC 2315 SignedData structure, detached EncapsulatedContentInfo, embedded X.509
    certificates, SignerInfo `signedAttrs` (`contentType` + constant-time `messageDigest == hash(manifest_bytes)`),
    RSA/ECDSA cryptographic signature over DER-retagged `signedAttrs` (or raw `manifest_bytes`), signer
    certificate validity window, verified-signer match against `trusted_cert_pem` (blocking cert-bag stuffing),
    and cryptographic issuer chain verification against `trusted_wwdr_pem` (or embedded issuer).
    """
    if not isinstance(manifest_bytes, (bytes, bytearray)) or not manifest_bytes:
        raise WalletPassError('manifest_bytes must be non-empty bytes for PKCS#7 verification')
    manifest_raw = bytes(manifest_bytes)

    if not sig_bytes or len(sig_bytes) < 32 or len(sig_bytes) > _MAX_DER_SIGNATURE_BYTES:
        raise WalletPassError('invalid PKCS#7 DER signature length')
    if sig_bytes[0] != 0x30 or _PKCS7_SIGNED_DATA_OID_DER not in sig_bytes[:64]:
        raise WalletPassError('invalid PKCS#7 DER SignedData structure')

    # Strict DER ContentInfo -> SignedData parsing (zero trailing garbage, zero BER fallback).
    outer = _read_der_tlv(sig_bytes, 0, len(sig_bytes))
    if outer.tag != 0x30 or outer.end != len(sig_bytes):
        raise WalletPassError('invalid PKCS#7 outer ContentInfo or trailing bytes')
    ci_children = _read_der_children(outer.value, depth=1)
    if len(ci_children) != 2 or ci_children[0].tag != 0x06 or ci_children[1].tag != 0xA0:
        raise WalletPassError('malformed PKCS#7 ContentInfo')
    if _decode_der_oid(ci_children[0].value) != _OID_PKCS7_SIGNED_DATA:
        raise WalletPassError('PKCS#7 ContentInfo contentType is not signedData')

    sd_wrapper = _read_der_children(ci_children[1].value, depth=2)
    if len(sd_wrapper) != 1 or sd_wrapper[0].tag != 0x30:
        raise WalletPassError('malformed PKCS#7 SignedData wrapper')
    sd_fields = _read_der_children(sd_wrapper[0].value, depth=3)
    if len(sd_fields) < 4:
        raise WalletPassError('incomplete PKCS#7 SignedData structure')

    idx = 0
    if sd_fields[idx].tag != 0x02:
        raise WalletPassError('PKCS#7 SignedData missing version INTEGER')
    sd_version = _decode_der_integer(sd_fields[idx].value)
    if sd_version not in (1, 3, 4, 5):
        raise WalletPassError(f'unsupported PKCS#7 SignedData version: {sd_version}')
    idx += 1

    # digestAlgorithms SET OF AlgorithmIdentifier
    if sd_fields[idx].tag != 0x31:
        raise WalletPassError('PKCS#7 SignedData missing digestAlgorithms SET')
    declared_digest_oids = {
        _parse_algorithm_oid(alg_el, depth=4)
        for alg_el in _read_der_children(sd_fields[idx].value, depth=4)
    }
    idx += 1

    # encapContentInfo SEQUENCE { eContentType OID, eContent [0] OPTIONAL }
    if sd_fields[idx].tag != 0x30:
        raise WalletPassError('PKCS#7 SignedData missing encapContentInfo SEQUENCE')
    eci_parts = _read_der_children(sd_fields[idx].value, depth=4)
    if not eci_parts or eci_parts[0].tag != 0x06:
        raise WalletPassError('malformed PKCS#7 encapContentInfo')
    econtent_type = _decode_der_oid(eci_parts[0].value)
    if econtent_type != _OID_PKCS7_DATA:
        raise WalletPassError(f'unsupported PKCS#7 eContentType: {econtent_type}')
    if len(eci_parts) > 1:
        # Apple PassKit signatures MUST be detached; embedded eContent is rejected fail-closed.
        raise WalletPassError('attached eContent forbidden in detached PKCS#7 signature')
    idx += 1

    # Extract embedded X.509 certificates directly from DER `certificates [0] IMPLICIT CertificateSet`
    # (supports both CMS v1 IssuerAndSerialNumber and OpenSSL CMS v3 `-keyid` SKI without cryptography BER warnings).
    certs: list[x509.Certificate] = []
    if idx < len(sd_fields) and sd_fields[idx].tag == 0xA0:
        for cert_el in _read_der_children(sd_fields[idx].value, depth=4):
            if cert_el.tag != 0x30:
                raise WalletPassError('unsupported non-X.509 entry in PKCS#7 certificates set')
            try:
                certs.append(x509.load_der_x509_certificate(cert_el.raw))
            except Exception as exc:  # noqa: BLE001
                raise WalletPassError('corrupt X.509 certificate in PKCS#7 SignedData') from exc
        idx += 1
    if not certs:
        raise WalletPassError('PKCS#7 signature contains zero X.509 signer certificates')

    # Optional crls [1] IMPLICIT
    if idx < len(sd_fields) and sd_fields[idx].tag == 0xA1:
        idx += 1

    # signerInfos SET OF SignerInfo (Apple PassKit requires exactly 1 SignerInfo; blocks multi-signer piggybacking).
    if idx != len(sd_fields) - 1 or sd_fields[idx].tag != 0x31:
        raise WalletPassError('PKCS#7 SignedData missing valid signerInfos SET')
    signer_info_els = _read_der_children(sd_fields[idx].value, depth=4)
    if len(signer_info_els) != 1:
        raise WalletPassError(
            f'PKCS#7 SignedData for Apple PassKit must contain exactly one SignerInfo (found {len(signer_info_els)})'
        )

    expected_cert: x509.Certificate | None = None
    if trusted_cert_pem is not None:
        try:
            raw_trusted = trusted_cert_pem.encode('utf-8') if isinstance(trusted_cert_pem, str) else bytes(trusted_cert_pem)
            expected_cert = x509.load_pem_x509_certificate(raw_trusted)
        except Exception as exc:  # noqa: BLE001
            raise WalletPassError('invalid trusted_cert_pem') from exc

    wwdr_anchor: x509.Certificate | None = None
    if trusted_wwdr_pem is not None:
        try:
            raw_wwdr = trusted_wwdr_pem.encode('utf-8') if isinstance(trusted_wwdr_pem, str) else bytes(trusted_wwdr_pem)
            wwdr_anchor = x509.load_pem_x509_certificate(raw_wwdr)
        except Exception as exc:  # noqa: BLE001
            raise WalletPassError('invalid trusted_wwdr_pem') from exc

    check_time = datetime.now(timezone.utc) if now is None else now.astimezone(timezone.utc)
    verified_signers: list[x509.Certificate] = []

    for si_el in signer_info_els:
        if si_el.tag != 0x30:
            raise WalletPassError('PKCS#7 SignerInfo must be DER SEQUENCE')
        si_parts = _read_der_children(si_el.value, depth=5)
        if len(si_parts) < 5:
            raise WalletPassError('incomplete PKCS#7 SignerInfo')

        pos = 0
        if si_parts[pos].tag != 0x02:
            raise WalletPassError('PKCS#7 SignerInfo missing version INTEGER')
        si_version = _decode_der_integer(si_parts[pos].value)
        pos += 1

        sid_el = si_parts[pos]
        pos += 1
        signer_cert = _match_signer_certificate(si_version, sid_el, certs)
        _verify_cert_time_window(signer_cert, check_time, 'PKCS#7 signer certificate')

        digest_alg_oid = _parse_algorithm_oid(si_parts[pos], depth=5)
        pos += 1
        if digest_alg_oid not in _DIGEST_OID_TO_HASH:
            raise WalletPassError(f'unsupported or weak PKCS#7 digest algorithm OID: {digest_alg_oid}')
        if digest_alg_oid not in declared_digest_oids:
            raise WalletPassError('PKCS#7 SignerInfo digestAlgorithm absent from SignedData.digestAlgorithms')
        digest_alg_cls, digest_name = _DIGEST_OID_TO_HASH[digest_alg_oid]
        actual_manifest_digest = hashlib.new(digest_name, manifest_raw).digest()

        # Optional signedAttrs [0] IMPLICIT
        signed_attrs_el: _DerElement | None = None
        if pos < len(si_parts) and si_parts[pos].tag == 0xA0:
            signed_attrs_el = si_parts[pos]
            pos += 1

        if pos + 2 > len(si_parts):
            raise WalletPassError('PKCS#7 SignerInfo missing signatureAlgorithm or signature')
        sig_alg_oid = _parse_algorithm_oid(si_parts[pos], depth=5)
        pos += 1
        sig_val_el = si_parts[pos]
        pos += 1
        if sig_val_el.tag != 0x04:
            raise WalletPassError('PKCS#7 SignerInfo signature must be OCTET STRING')

        # Optional unsignedAttrs [1] IMPLICIT (no extra trailing elements allowed)
        if pos < len(si_parts):
            if pos != len(si_parts) - 1 or si_parts[pos].tag != 0xA1:
                raise WalletPassError('unexpected trailing fields in PKCS#7 SignerInfo')

        if signed_attrs_el is not None:
            attr_els = _read_der_children(signed_attrs_el.value, depth=6)
            if not attr_els:
                raise WalletPassError('PKCS#7 signedAttrs must not be empty')
            seen_attr_oids: set[str] = set()
            content_type_attr: str | None = None
            message_digest_attr: bytes | None = None
            for attr_el in attr_els:
                if attr_el.tag != 0x30:
                    raise WalletPassError('PKCS#7 Attribute must be DER SEQUENCE')
                attr_parts = _read_der_children(attr_el.value, depth=7)
                if len(attr_parts) != 2 or attr_parts[0].tag != 0x06 or attr_parts[1].tag != 0x31:
                    raise WalletPassError('malformed PKCS#7 Attribute')
                attr_oid = _decode_der_oid(attr_parts[0].value)
                if attr_oid in seen_attr_oids:
                    raise WalletPassError(f'duplicate attribute OID in PKCS#7 signedAttrs: {attr_oid}')
                seen_attr_oids.add(attr_oid)
                attr_vals = _read_der_children(attr_parts[1].value, depth=8)
                if not attr_vals:
                    raise WalletPassError('empty attribute values SET in PKCS#7 signedAttrs')
                if attr_oid == _OID_ATTR_CONTENT_TYPE:
                    if len(attr_vals) != 1 or attr_vals[0].tag != 0x06:
                        raise WalletPassError('invalid contentType attribute in PKCS#7 signedAttrs')
                    content_type_attr = _decode_der_oid(attr_vals[0].value)
                elif attr_oid == _OID_ATTR_MESSAGE_DIGEST:
                    if len(attr_vals) != 1 or attr_vals[0].tag != 0x04:
                        raise WalletPassError('invalid messageDigest attribute in PKCS#7 signedAttrs')
                    message_digest_attr = attr_vals[0].value

            if content_type_attr != econtent_type:
                raise WalletPassError('PKCS#7 signedAttrs contentType missing or mismatched')
            if message_digest_attr is None:
                raise WalletPassError('PKCS#7 signedAttrs missing required messageDigest attribute')
            if not hmac.compare_digest(message_digest_attr, actual_manifest_digest):
                raise WalletPassError('PKCS#7 messageDigest does not match manifest.json bytes (tampered archive)')

            # RFC 5652 §5.4: replace IMPLICIT [0] (0xA0) with EXPLICIT SET OF (0x31) for verification.
            data_to_verify = b'\x31' + signed_attrs_el.raw[1:]
        else:
            data_to_verify = manifest_raw

        _verify_public_key_signature(
            signer_cert,
            sig_alg_oid=sig_alg_oid,
            digest_alg_cls=digest_alg_cls,
            digest_name=digest_name,
            data_to_verify=data_to_verify,
            signature_bytes=sig_val_el.value,
        )
        _verify_signer_issuer_chain(
            signer_cert,
            certs,
            trust_anchor=wwdr_anchor,
            check_time=check_time,
        )
        verified_signers.append(signer_cert)

    if expected_cert is not None:
        expected_fp = expected_cert.fingerprint(hashes.SHA256())
        if not any(s.fingerprint(hashes.SHA256()) == expected_fp for s in verified_signers):
            raise WalletPassError('PKCS#7 verified signer certificate does not match trusted certificate')

    return certs


@dataclass(frozen=True)
class PackagedWalletPass:
    card_kind: WalletCardKind
    serial_number: str
    signed: bool
    has_wwdr_chain: bool
    installable_in_apple_wallet: bool
    bundle_format: Literal['pkpass', 'unsigned_preview_bundle']
    mime_type: str
    fallback_mode: Literal['apple_wallet', 'brightface_show_card']
    manifest: Mapping[str, str]
    archive_bytes: bytes

    def to_summary_dict(self) -> dict[str, Any]:
        return {
            'card_kind': self.card_kind,
            'serial_number': self.serial_number,
            'signed': self.signed,
            'has_wwdr_chain': self.has_wwdr_chain,
            'installable_in_apple_wallet': self.installable_in_apple_wallet,
            'bundle_format': self.bundle_format,
            'mime_type': self.mime_type,
            'fallback_mode': self.fallback_mode,
            'manifest_files': sorted(self.manifest.keys()),
            'archive_size_bytes': len(self.archive_bytes),
        }


def package_pkpass_bundle(
    card: Mapping[str, Any],
    *,
    signer: PassManifestSigner | None = None,
    env: Mapping[str, str] | None = None,
    enforce_switch: bool = True,
    allow_unsigned_preview: bool = True,
) -> PackagedWalletPass:
    """Package a sanitized survival card into a signed `.pkpass` or unsigned preview zip bundle."""
    if enforce_switch:
        require_wallet_pass_enabled(env)

    pass_json = card.get('pass_json')
    if not isinstance(pass_json, Mapping):
        raise WalletPassError('card missing pass_json object')

    card_kind_raw = card.get('card_kind') or pass_json.get('userInfo', {}).get('card_kind')
    if card_kind_raw not in WALLET_CARD_ORDER:
        raise WalletPassError(f'invalid card_kind: {card_kind_raw!r}')
    card_kind: WalletCardKind = card_kind_raw

    allow_emergency = card_kind == 'emergency_sos'
    assert_zero_pii_pass_payload(
        pass_json,
        context=f'wallet_pass.package.{card_kind}',
        allow_official_emergency_numbers=allow_emergency,
    )

    brightface = card.get('brightface_zh')
    if isinstance(brightface, str):
        validate_brightface_single_ack(brightface, context=f'wallet_pass.package.{card_kind}')

    canonical_pass_bytes = json.dumps(
        pass_json,
        ensure_ascii=False,
        sort_keys=True,
        separators=(',', ':'),
    ).encode('utf-8')
    rgb = _CARD_ICON_RGB[card_kind]
    archive_files: dict[str, bytes] = {
        'pass.json': canonical_pass_bytes,
        'icon.png': _make_solid_png(29, 29, rgb),
        'icon@2x.png': _make_solid_png(58, 58, rgb),
        'logo.png': _make_solid_png(40, 40, rgb),
    }

    manifest = build_pkpass_manifest(archive_files)
    manifest_bytes = json.dumps(manifest, sort_keys=True, separators=(',', ':')).encode('utf-8')

    signature_bytes: bytes | None = None
    has_wwdr = False
    if signer is not None:
        signature_bytes = signer.sign_manifest(manifest_bytes)
        if not isinstance(signature_bytes, (bytes, bytearray)) or not signature_bytes:
            raise WalletPassError('signer returned empty signature')
        _validate_der_pkcs7_signature(bytes(signature_bytes), manifest_bytes=manifest_bytes)
        has_wwdr = bool(getattr(signer, 'has_wwdr_chain', False))
    elif not allow_unsigned_preview:
        raise WalletPassSigningNotConfiguredError('wallet_pass_signing_cert_not_configured')

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, mode='w', compression=zipfile.ZIP_DEFLATED) as zf:
        for name, data in sorted(archive_files.items()):
            info = zipfile.ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            zf.writestr(info, data)
        m_info = zipfile.ZipInfo('manifest.json', date_time=(2026, 1, 1, 0, 0, 0))
        m_info.compress_type = zipfile.ZIP_DEFLATED
        zf.writestr(m_info, manifest_bytes)
        if signature_bytes is not None:
            s_info = zipfile.ZipInfo('signature', date_time=(2026, 1, 1, 0, 0, 0))
            s_info.compress_type = zipfile.ZIP_DEFLATED
            zf.writestr(s_info, bytes(signature_bytes))

    signed = signature_bytes is not None
    installable = signed and has_wwdr
    return PackagedWalletPass(
        card_kind=card_kind,
        serial_number=str(pass_json.get('serialNumber') or ''),
        signed=signed,
        has_wwdr_chain=has_wwdr,
        installable_in_apple_wallet=installable,
        bundle_format='pkpass' if signed else 'unsigned_preview_bundle',
        mime_type=PKPASS_MIME_TYPE if signed else UNSIGNED_PREVIEW_MIME_TYPE,
        fallback_mode='apple_wallet' if installable else 'brightface_show_card',
        manifest=MappingProxyType(manifest),
        archive_bytes=buf.getvalue(),
    )


def verify_pkpass_archive(
    archive_bytes: bytes,
    *,
    require_signature: bool = False,
    trusted_cert_pem: bytes | str | None = None,
    trusted_wwdr_pem: bytes | str | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Verify ZIP safety (anti-traversal/symlink/Janus/bomb/smuggling), SHA-1 manifest, real CMS/PKCS#7 & zero-PII."""
    if not isinstance(archive_bytes, (bytes, bytearray)) or not archive_bytes:
        raise WalletPassError('archive_bytes must be non-empty bytes')

    try:
        zf = zipfile.ZipFile(io.BytesIO(archive_bytes), mode='r')
    except Exception as exc:  # noqa: BLE001
        raise WalletPassError('malformed or unreadable ZIP archive') from exc

    entries: dict[str, bytes] = {}
    with zf:
        infos = zf.infolist()
        if not infos or len(infos) > MAX_PKPASS_ENTRIES:
            raise WalletPassError('archive entry count out of allowed bounds')

        total_declared = 0
        total_read = 0
        for info in infos:
            fname = info.filename
            if info.is_dir() or fname.endswith('/'):
                raise WalletPassError('directory entries forbidden in pkpass archive')
            unix_mode = info.external_attr >> 16
            if stat.S_ISLNK(unix_mode):
                raise WalletPassError('symbolic links forbidden in pkpass archive')
            _validate_archive_filename(fname)
            if fname in entries:
                raise WalletPassError(f'duplicate entry forbidden in pkpass archive: {fname}')
            total_declared += max(0, info.file_size)
            if total_declared > MAX_PKPASS_UNCOMPRESSED_BYTES:
                raise WalletPassError('archive exceeds maximum uncompressed size limit')
            try:
                with zf.open(info, 'r') as fp:
                    chunk = fp.read(MAX_PKPASS_UNCOMPRESSED_BYTES - total_read + 1)
            except Exception as exc:  # noqa: BLE001
                raise WalletPassError(f'failed reading archive entry: {fname}') from exc
            total_read += len(chunk)
            if total_read > MAX_PKPASS_UNCOMPRESSED_BYTES:
                raise WalletPassError('archive exceeds maximum uncompressed size limit')
            entries[fname] = chunk

    if 'pass.json' not in entries or 'manifest.json' not in entries:
        raise WalletPassError('archive missing pass.json or manifest.json')

    try:
        manifest = json.loads(entries['manifest.json'].decode('utf-8'))
    except Exception as exc:  # noqa: BLE001
        raise WalletPassError('manifest.json is not valid UTF-8 JSON') from exc

    if not isinstance(manifest, dict) or 'pass.json' not in manifest:
        raise WalletPassError('invalid manifest.json structure')

    for fname, expected_sha1 in manifest.items():
        _validate_archive_filename(fname)
        if fname in ('manifest.json', 'signature'):
            raise WalletPassError(f'reserved file forbidden inside manifest.json: {fname}')
        if not isinstance(expected_sha1, str) or not _SHA1_HEX_RE.fullmatch(expected_sha1):
            raise WalletPassError(f'invalid SHA-1 hex digest in manifest for {fname}')

    # Exact set equality blocks unhashed file smuggling.
    expected_entry_files = set(entries.keys()) - {'manifest.json', 'signature'}
    if expected_entry_files != set(manifest.keys()):
        raise WalletPassError('archive file set does not match manifest.json (smuggled or missing entries)')

    for fname, expected_sha1 in manifest.items():
        actual = hashlib.sha1(entries[fname]).hexdigest()  # noqa: S324
        if actual != expected_sha1:
            raise WalletPassError(f'SHA-1 manifest mismatch for {fname}')

    has_sig = 'signature' in entries
    cert_count = 0
    if has_sig:
        certs = _validate_der_pkcs7_signature(
            entries['signature'],
            manifest_bytes=entries['manifest.json'],
            trusted_cert_pem=trusted_cert_pem,
            trusted_wwdr_pem=trusted_wwdr_pem,
            now=now,
        )
        cert_count = len(certs)
    elif require_signature:
        raise WalletPassError('archive missing required PKCS#7 signature')

    try:
        pass_json = json.loads(entries['pass.json'].decode('utf-8'))
    except Exception as exc:  # noqa: BLE001
        raise WalletPassError('pass.json is not valid UTF-8 JSON') from exc
    if not isinstance(pass_json, dict):
        raise WalletPassError('pass.json must be a JSON object')

    card_kind = pass_json.get('userInfo', {}).get('card_kind') if isinstance(pass_json.get('userInfo'), dict) else None
    assert_zero_pii_pass_payload(
        pass_json,
        context='wallet_pass.verify',
        allow_official_emergency_numbers=(card_kind == 'emergency_sos'),
    )
    return {
        'card_kind': card_kind,
        'signed': has_sig,
        'signature_verified': has_sig,
        'wwdr_chain_verified': bool(has_sig and trusted_wwdr_pem is not None),
        'certificate_count': cert_count,
        'manifest_count': len(manifest),
        'pass_json': pass_json,
    }
