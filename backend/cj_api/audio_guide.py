"""Build 113-E (#2969): 8-language GPS-geofenced deep city audio guide engine MVP.

Delivers a 100% ticket-independent, ADR-0018 compliant cultural audio narration catalog and
deterministic geofence trigger engine for 6 flagship official-channel landmarks across
Beijing, Shanghai, and Xi'an in all 8 runtime languages (`en/zh/fr/ja/ru/es/ko/de`):

1. **ADR-0018 Strict Separation**:
   - Cultural audio commentary is 100% independent digital editorial content.
   - NEVER bundles admission tickets, NEVER resells or proxy-books official venues, and NEVER
     attaches OTA affiliate or commission links (`official_only=True, partner_links=False,
     includes_ticket=False`). Every pack directs visitors straight to verified official booking
     channels.
2. **Apple 3.1.1 / StoreKit 2 Compliance**:
   - `assert_no_ios_audio_steering()` rejects any Web checkout or external discount steering on
     iOS surfaces. Controlled free preview chapters + `is_unlocked` entitlement gate without
     unconfigured fake SKUs.
3. **Offline-First & Zero Location Privacy Leakage**:
   - Pure deterministic Haversine distance + entry/exit hysteresis + cooldown anti-bounce engine.
   - Validates coordinate finiteness (`math.isfinite`), lat/lng range, horizontal accuracy, and
     geofence radius bounds; NEVER stores, logs, echoes, or uploads user GPS coordinates.
4. **Fail-Closed Feature Switch**:
   - `CJ_AUDIO_GUIDE_ENABLED` defaults strictly to `'off'` (not yet registered in
     `jt/workbench/server_switches.tsv` per zero-conflict parallel boundary).
"""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from functools import lru_cache
import hashlib
import json
import math
import os
from pathlib import Path
import re
import stat
import sys
from types import MappingProxyType
from typing import Any, Iterable, Literal, Mapping
import unicodedata
from urllib.parse import unquote_plus, urlparse

from .taxi_geography import in_mainland as _in_mainland_china, wgs_to_gcj as _taxi_wgs_to_gcj

AUDIO_GUIDE_SCHEMA_VERSION = 'g2c-audio-guide.1'

# Fail-closed feature switch (default off; invalid values fail closed).
SWITCH_AUDIO_GUIDE_ENABLED = 'CJ_AUDIO_GUIDE_ENABLED'
_MODES_OFF_ON = frozenset(('off', 'on'))

SUPPORTED_AUDIO_GUIDE_LOCALES: tuple[str, ...] = ('en', 'zh', 'fr', 'ja', 'ru', 'es', 'ko', 'de')
_SUPPORTED_LOCALE_SET: frozenset[str] = frozenset(SUPPORTED_AUDIO_GUIDE_LOCALES)

AUDIO_GUIDE_CITIES: tuple[str, ...] = (
    'beijing',
    'shanghai',
    'xian',
    'chengdu',
    'guangzhou',
    'hangzhou',
    'suzhou',
    'chongqing',
    'guilin',
    'hongkong',
    'macau',
    'nanjing',
    'zhangjiajie',
    'lijiang',
    'harbin',
    'shenzhen',
    'xiamen',
    'wuhan',
    'qingdao',
    'sanya',
)
AUDIO_GUIDE_CITY_ADCODES: Mapping[str, str] = MappingProxyType({
    'beijing': '110000',
    'shanghai': '310000',
    'xian': '610100',
    'chengdu': '510100',
    'guangzhou': '440100',
    'hangzhou': '330100',
    'suzhou': '320500',
    'chongqing': '500000',
    'guilin': '450300',
    'hongkong': '810000',
    'macau': '820000',
    'nanjing': '320100',
    'zhangjiajie': '430800',
    'lijiang': '530700',
    'harbin': '230100',
    'shenzhen': '440300',
    'xiamen': '350200',
    'wuhan': '420100',
    'qingdao': '370200',
    'sanya': '460200',
})

EARTH_RADIUS_METERS = 6_371_000.0
MIN_GEOFENCE_RADIUS_METERS = 20.0
MAX_GEOFENCE_RADIUS_METERS = 500.0
MIN_HYSTERESIS_METERS = 20.0
MAX_HYSTERESIS_METERS = 250.0
DEFAULT_COOLDOWN_SECONDS = 180.0
MAX_GPS_ACCURACY_METERS = 150.0

AudioGuideCity = Literal[
    'beijing',
    'shanghai',
    'xian',
    'chengdu',
    'guangzhou',
    'hangzhou',
    'suzhou',
    'chongqing',
    'guilin',
    'hongkong',
    'macau',
    'nanjing',
    'zhangjiajie',
    'lijiang',
    'harbin',
    'shenzhen',
    'xiamen',
    'wuhan',
    'qingdao',
    'sanya',
]
CoordinateSystem = Literal['gcj02', 'wgs84']
TriggerStatus = Literal[
    'triggered',
    'inside_debounced',
    'cooldown_suppressed',
    'outside',
    'locked_preview_only',
    'low_accuracy',
]


class AudioGuideError(ValueError):
    """Base validation error for GPS audio guide operations."""


class AudioGuideDisabledError(RuntimeError):
    """Raised fail-closed when `CJ_AUDIO_GUIDE_ENABLED` is not `'on'`."""


class AudioGuideComplianceError(AudioGuideError):
    """Raised fail-closed on ADR-0018 ticket/OTA violations or Apple 3.1.1 steering violations."""


def normalize_audio_guide_locale(raw: str | None) -> str:
    """Map an arbitrary locale tag into the 8-language closed set, defaulting safely to `'en'`."""
    if not isinstance(raw, str) or not raw.strip():
        return 'en'
    code = raw.strip().replace('_', '-').lower()
    subtags = code.split('-')
    primary = subtags[0]
    if primary == 'zh':
        if len(subtags) == 1 or subtags[1] in {'hans', 'cn', 'sg'}:
            return 'zh'
        return 'en'
    return primary if primary in _SUPPORTED_LOCALE_SET else 'en'


def is_audio_guide_enabled(env: Mapping[str, str] | None = None) -> bool:
    """Return True only when `CJ_AUDIO_GUIDE_ENABLED=on` (strictly fail-closed)."""
    source = os.environ if env is None else env
    raw = source.get(SWITCH_AUDIO_GUIDE_ENABLED, 'off')
    if not isinstance(raw, str):
        return False
    normalized = raw.strip().lower()
    if normalized not in _MODES_OFF_ON:
        return False
    return normalized == 'on'


def require_audio_guide_enabled(env: Mapping[str, str] | None = None) -> None:
    """Raise `AudioGuideDisabledError` when the audio guide feature switch is off or invalid."""
    if not is_audio_guide_enabled(env):
        raise AudioGuideDisabledError('audio_guide_disabled_fail_closed')


# ---------------------------------------------------------------------------
# 1. ADR-0018 Compliance, Apple 3.1.1 Anti-Steering & Zero-Location Attestation
# ---------------------------------------------------------------------------

ADR_0018_AUDIO_ATTESTATION: Mapping[str, object] = MappingProxyType({
    'independent_cultural_content': True,
    'includes_admission_ticket': False,
    'bundles_with_tickets': False,
    'ticket_resale_or_proxy_booking': False,
    'official_only': True,
    'partner_links': False,
    'ticket_commission_rate': 0.0,
    'on_device_geofence_only': True,
    'user_location_uploaded': False,
    'user_location_persisted': False,
})

INDEPENDENT_AUDIO_NOTICE_I18N: Mapping[str, str] = MappingProxyType({
    'en': (
        'Independent cultural audio commentary only — admission tickets are NOT included and zero third-party '
        'commission links are attached. Book entry directly through the official venue channel.'
    ),
    'zh': (
        '本语音导览为独立历史文化讲解，不含入园门票且零第三方返佣链接，请直接通过官方渠道预约入馆。'
    ),
    'fr': (
        'Commentaire culturel audio indépendant uniquement — les billets d’entrée ne sont PAS inclus et aucun '
        'lien affilié tiers n’est présent. Réservez directement via le canal officiel.'
    ),
    'ja': (
        '本音声ガイドは独立した歴史・文化解説のみであり、入場券は含まれず第三者手数料リンクも一切ありません。'
        '入場予約は公式サイトから直接お手続きください。'
    ),
    'ru': (
        'Это независимый культурный аудиогид — входные билеты НЕ включены и сторонних партнёрских ссылок нет. '
        'Бронируйте посещение напрямую на официальном сайте.'
    ),
    'es': (
        'Solo audioguía cultural independiente: las entradas NO están incluidas y no contiene enlaces con comisión '
        'de terceros. Reserva tu acceso directamente en el canal oficial.'
    ),
    'ko': (
        '본 음성 가이드는 독립 역사·문화 해설만 제공하며 입장권은 포함되지 않고 제3자 수수료 링크가 전혀 없습니다. '
        '입장 예약은 공식 채널에서 직접 진행하세요.'
    ),
    'de': (
        'Unabhängiger kultureller Audioguide — Eintrittskarten sind NICHT enthalten und es gibt keinerlei '
        'Provisionslinks Dritter. Buche deinen Eintritt direkt über den offiziellen Kanal.'
    ),
})

PRIVACY_ON_DEVICE_NOTICE_I18N: Mapping[str, str] = MappingProxyType({
    'en': 'GPS geofence triggers compute 100% locally on your device. Live location is never uploaded or logged.',
    'zh': 'GPS 电子围栏 100% 在本机端侧计算，您的实时位置绝不上传服务器或写入日志。',
    'fr': 'Le géorepérage GPS est calculé à 100 % sur votre appareil. Votre position n’est jamais envoyée ni enregistrée.',
    'ja': 'GPSジオフェンス判定は端末内で100%完結します。現在地が送信・保存されることはありません。',
    'ru': 'GPS-геозоны вычисляются на 100% локально на устройстве. Геопозиция не отправляется и не сохраняется в журналы.',
    'es': 'Las geocercas GPS se calculan al 100 % en tu dispositivo. Tu ubicación en vivo nunca se sube ni se guarda.',
    'ko': 'GPS 지오펜스 감지는 기기 내에서 100% 로컬 계산되며 실시간 위치는 절대 서버로 전송되거나 기록되지 않습니다.',
    'de': 'GPS-Geofences werden zu 100 % lokal auf deinem Gerät berechnet. Dein Standort wird nie hochgeladen oder protokolliert.',
})

PREVIEW_UNLOCK_NOTICE_I18N: Mapping[str, str] = MappingProxyType({
    'en': 'Chapter 1 is open as a free offline preview. Additional in-depth chapters unlock when Audio Guide access is enabled.',
    'zh': '第 1 章开放免费离线试听；启用深度语音导览权限后即可解锁全部完整章节。',
    'fr': 'Le chapitre 1 est ouvert en aperçu hors ligne gratuit. Les autres chapitres se débloquent avec l’accès Audioguide.',
    'ja': '第1章は無料のオフライン試聴として開放されています。追加の深掘り章は音声ガイド権限が有効になると解放されます。',
    'ru': 'Глава 1 доступна как бесплатное офлайн-превью. Остальные главы открываются при активном доступе к аудиогиду.',
    'es': 'El capítulo 1 está abierto como vista previa gratuita sin conexión. Los demás capítulos se desbloquean al activar la audioguía.',
    'ko': '1장은 무료 오프라인 미리듣기로 열려 있습니다. 추가 심화 챕터는 음성 가이드 권한이 활성화되면 열립니다.',
    'de': 'Kapitel 1 ist als kostenlose Offline-Vorschau offen. Weitere Tiefenkapitel werden mit aktiviertem Audioguide-Zugang freigeschaltet.',
})

IOS_AUDIO_STEERING_TERMS: tuple[str, ...] = (
    'go2china.space/checkout',
    'go2china.space/audio',
    'buy on web',
    'cheaper on web',
    'save on web',
    'web discount',
    '0% apple',
    'avoid apple',
    'bypass iap',
    'external payment',
    '网页购买',
    '官网购买更便宜',
    '官网直充',
    '免苹果税',
    '绕过苹果',
)

_IOS_STEERING_SURFACES: frozenset[str] = frozenset((
    'ios', 'iosnative', 'iosapp', 'storekit', 'appstore',
))

FORBIDDEN_OTA_AND_TICKET_BUNDLE_TERMS: tuple[str, ...] = (
    'klook.com',
    'trip.com',
    'ctrip.com',
    'viator.com',
    'getyourguide.com',
    'travelpayouts',
    'affiliate',
    'sub_id=',
    'utm_commission',
    '代抢票',
    '代订门票',
    '门票代购',
    '黄牛',
    '门票套餐',
    '捆绑门票',
    'ticket bundle',
    'includes ticket',
    'ticket included',
    'guaranteed ticket',
    'skip-the-line ticket',
    'proxy booking',
)

_MAX_UNQUOTE_ROUNDS = 8
_PERCENT_ESCAPE_RE = re.compile(r'%[0-9a-fA-F]{2}')
_SEPARATOR_FOLD_RE = re.compile(r'[\s\-_–—‑−/+.]+')
_COMPACT_STRIP_RE = re.compile(r'[\s\-_–—‑−]+')
_URL_DISALLOWED_CHARS_RE = re.compile(r'[\s\\]')
_STOP_ID_RE = re.compile(r'^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$')
_AFFIRMATIVE_INCLUDES_TICKET_ZH_RE = re.compile(r'(?<![不无非未])(?<![不无非未]包)含.{0,6}(?:门|联)票')

_APOSTROPHE_FOLD_TABLE = str.maketrans({
    '\u2018': "'",
    '\u2019': "'",
    '\u02bc': "'",
    '\uff07': "'",
    '`': "'",
})
_TRAD_TO_SIMP_TABLE = str.maketrans({
    '購': '购', '買': '买', '訂': '订', '搶': '抢', '門': '门', '綁': '绑', '網': '网', '頁': '页',
    '蘋': '苹', '稅': '税', '繞': '绕', '過': '过', '黃': '黄', '聯': '联', '無': '无', '賣': '卖',
    '區': '区', '園': '园', '館': '馆', '宮': '宫', '場': '场', '預': '预', '約': '约', '覽': '览',
    '證': '证', '請': '请', '進': '进', '運': '运', '為': '为', '與': '与', '來': '来', '從': '从',
    '後': '后', '內': '内', '觀': '观', '書': '书', '畫': '画', '廳': '厅', '專': '专', '會': '会',
    '長': '长', '開': '开', '關': '关', '體': '体', '實': '实', '鐵': '铁', '務': '务', '經': '经',
    '線': '线', '價': '价', '優': '优', '惠': '惠', '陝': '陕', '歷': '历', '歴': '历', '東': '东',
    '廣': '广', '広': '广', '國': '国', '華': '华', '萬': '万', '壽': '寿', '臺': '台', '藝': '艺',
    '術': '术', '號': '号',
})

_ALLOWED_OFFICIAL_URL_HOSTS: frozenset[str] = frozenset((
    # Wave D-1 (Shenzhen, Xiamen, Wuhan)
    'www.sz.gov.cn',
    'www.shenzhenmuseum.com',
    'www.xm.gov.cn',
    'www.hubei.gov.cn',
    'www.hbww.org.cn',
    'whc.unesco.org',
    # Wave 1 (Beijing, Shanghai, Xi'an)
    'ticket.dpm.org.cn',
    'bookingticket.dpm.org.cn',
    'intl.dpm.org.cn',
    'www.chnmuseum.cn',
    'www.bjgyol.com.cn',
    'www.summerpalace-china.com',
    'reservation.shanghaimuseum.net',
    'www.shanghaimuseum.net',
    'www.shanghaimuseum.cn',
    'www.bmy.com.cn',
    'www.sxhm.com',
    'english.beijing.gov.cn',
    'www.mutianyugreatwall.com',
    'english.shanghai.gov.cn',
    'www.yugarden.com.cn',
    'www.meet-in-shanghai.net',
    'en.xa.gov.cn',
    # Wave 2 (Chengdu, Guangzhou, Hangzhou, Suzhou)
    'www.panda.org.cn',
    'www.wuhouci.net.cn',
    'www.gochengdu.cn',
    'www.lw.gov.cn',
    'www.gzcjc.com.cn',
    'www.gz.gov.cn',
    'westlake.hangzhou.gov.cn',
    'www.hzzx.gov.cn',
    'www.ehangzhou.gov.cn',
    'ylj.suzhou.gov.cn',
    'www.szmuseum.com',
    # Wave 3 (Chongqing, Guilin, Hong Kong, Macau)
    'www.cq.gov.cn',
    'www.3gmuseum.cn',
    'www.liriver.com.cn',
    'www.ysylh.cn',
    'www.thepeak.com.hk',
    'www.starferry.com.hk',
    'www.gohk.gov.hk',
    'www.wh.mo',
    'www.macaotourism.gov.mo',
    # Wave 4 (Nanjing, Zhangjiajie, Lijiang, Harbin)
    'zschina.nanjing.gov.cn',
    'www.njiemuseum.com',
    'www.zhangjiajieuggp.org.cn',
    'www.zjjtms.com',
    'www.ljgc517.com',
    'www.lijiang.gov.cn',
    'wlt.hlj.gov.cn',
    'www.hrbicesnow.com',
    'www.qingdao.gov.cn',
    'www.visitsanya.com',
))

_ALLOWED_KB33_OFFICIAL_SOURCE_HOSTS: frozenset[str] = _ALLOWED_OFFICIAL_URL_HOSTS | frozenset((
    # UNESCO & Academic
    'whc.unesco.org',
    'ich.unesco.org',
    'www.nature.com',
    # Wave D-1 S1 hosts (Shenzhen, Xiamen, Wuhan)
    'www.sz.gov.cn',
    'www.shenzhenmuseum.com',
    'www.xm.gov.cn',
    'www.hubei.gov.cn',
    'www.hbww.org.cn',
    # Wave 1 additional S1 hosts
    'www.dpm.org.cn',
    'en.chnmuseum.cn',
    'www.beijing.gov.cn',
    'whlyj.beijing.gov.cn',
    'whlyj.sh.gov.cn',
    'wlj.xa.gov.cn',
    'qjxq.xa.gov.cn',
    # Wave 2 additional S1 hosts
    'www.cdjinli.com',
    'cdjinli.com',
    'wlt.sc.gov.cn',
    'www.sctyzx.gov.cn',
    'wglj.gz.gov.cn',
    'ghzyj.gz.gov.cn',
    'swj.gz.gov.cn',
    'www.gdmuseum.org.cn',
    'www.gzdjy.org',
    'www.haizhu.gov.cn',
    'www.lingyinsi.org',
    'www.hzsc.com.cn',
    'www.hzarchives.org.cn',
    'ywhz.hangzhou.com.cn',
    'wglj.suzhou.gov.cn',
    'www.suzhou.gov.cn',
    'english.suzhou.gov.cn',
    'www.gusu.gov.cn',
    # Wave 3 additional S1/S2 official hosts
    'admin.cq.gov.cn',
    'wap.cq.gov.cn',
    'dfz.cq.gov.cn',
    'whlyw.cq.gov.cn',
    'www.cqyz.gov.cn',
    'zfcxjw.cq.gov.cn',
    'www.cqartmuseum.cn',
    'www.cqdlt.cn',
    'www.ichongqing.info',
    'www.capitaland.com',
    'www.ljjq.com',
    'www.glljsh.com',
    'www.guilin.gov.cn',
    'wglj.guilin.gov.cn',
    'www.forestry.gov.cn',
    'www.gxzx.gov.cn',
    'www.gxrd.gov.cn',
    'www.amo.gov.hk',
    'www.lcsd.gov.hk',
    'www.avenueofstars.com.hk',
    'www.centralmarket.hk',
    'www.k11musea.com',
    'www.peninsula.com',
    'www.taikwun.hk',
    'www.culturalheritage.mo',
    'www.macaumuseum.gov.mo',
    'www.taipavillagemacau.com',
    'antoniomacau.com',
    'lordstow.com',
    # Wave 4 additional S1/S2 official hosts
    'english.nanjing.gov.cn',
    'jw.nanjing.gov.cn',
    'shuiwu.nanjing.gov.cn',
    'wlj.nanjing.gov.cn',
    'www.nanjing.gov.cn',
    'www.njlyw.cn',
    'www.enghunan.gov.cn',
    'www.hunan.gov.cn',
    'www.zjj.gov.cn',
    'travel.cnr.cn',
    'www.lijiang.cn',
    'www.yn.gov.cn',
    'ice.hrbicesnow.com',
    'www.harbin.gov.cn',
    'www.hlj.gov.cn',
    'www.news.cn',
    'www.tsingtaomuseum.com',
    'www.syluhuitou.com',
    'park.ylwpark.com',
    'www.wuzhizhou.com',
    'www.nanshan.com',
))


@lru_cache(maxsize=1)
def _unicode_strip_tables() -> tuple[dict[int, None], dict[int, None]]:
    """Lazily build C-speed `str.translate` deletion maps for Unicode `Cf` and `Mn` categories."""
    cf_map: dict[int, None] = {}
    mn_map: dict[int, None] = {}
    cat = unicodedata.category
    for cp in range(0x00A0, sys.maxunicode + 1):
        c = cat(chr(cp))
        if c == 'Cf':
            cf_map[cp] = None
        elif c == 'Mn':
            mn_map[cp] = None
    return cf_map, mn_map


def _strip_cf_and_canonicalize(value: str) -> str:
    if value.isascii():
        return value.replace('`', "'") if '`' in value else value
    cf_map, mn_map = _unicode_strip_tables()
    cleaned = value.translate(cf_map)
    folded = unicodedata.normalize('NFKC', cleaned).translate(_APOSTROPHE_FOLD_TABLE).translate(_TRAD_TO_SIMP_TABLE)
    decomposed = unicodedata.normalize('NFKD', folded)
    without_mn = decomposed.translate(mn_map)
    return unicodedata.normalize('NFKC', without_mn)


def _decode_to_fixed_point(value: str) -> str:
    if '%' not in value and '+' not in value:
        return value
    current = value
    for _ in range(_MAX_UNQUOTE_ROUNDS):
        decoded = unquote_plus(current)
        if decoded == current:
            return current
        current = decoded
    if _PERCENT_ESCAPE_RE.search(current):
        raise AudioGuideComplianceError('excessively_encoded_compliance_input')
    return current


def _compliance_forms(value: str) -> tuple[str, str, str]:
    """Return `(base, folded, compact)` normalized forms defeating Cf/NFKC/Trad/percent/separator bypasses."""
    first_pass = _strip_cf_and_canonicalize(value)
    decoded = _decode_to_fixed_point(first_pass)
    canonical = first_pass if decoded == first_pass else _strip_cf_and_canonicalize(decoded)
    base = canonical.casefold()
    folded = _SEPARATOR_FOLD_RE.sub(' ', base).strip()
    compact = _COMPACT_STRIP_RE.sub('', base)
    return base, folded, compact


@lru_cache(maxsize=64)
def _normalize_surface(surface: str) -> str:
    if not isinstance(surface, str):
        return ''
    base = _strip_cf_and_canonicalize(surface).casefold()
    return _COMPACT_STRIP_RE.sub('', base)


_NORMALIZED_STEERING_PATTERNS: tuple[tuple[str, str, str], ...] = tuple(
    (term, _compliance_forms(term)[1], _compliance_forms(term)[2])
    for term in IOS_AUDIO_STEERING_TERMS
)
_NORMALIZED_OTA_BUNDLE_PATTERNS: tuple[tuple[str, str, str], ...] = tuple(
    (term, _compliance_forms(term)[1], _compliance_forms(term)[2])
    for term in FORBIDDEN_OTA_AND_TICKET_BUNDLE_TERMS
)


def assert_no_ios_audio_steering(surface: str, text_or_url: str) -> None:
    """Enforce Apple 3.1.1: iOS surfaces must never steer audio guide unlock to Web checkout."""
    normalized_surface = _normalize_surface(surface)
    if normalized_surface not in _IOS_STEERING_SURFACES:
        return
    if not isinstance(text_or_url, str) or not text_or_url:
        return
    _, folded, compact = _compliance_forms(text_or_url)
    for raw_term, term_folded, term_compact in _NORMALIZED_STEERING_PATTERNS:
        if (term_folded and term_folded in folded) or (term_compact and term_compact in compact):
            raise AudioGuideComplianceError(f'apple_3_1_1_steering_prohibited: {raw_term!r}')


def _extract_https_host(url: str) -> str:
    if not isinstance(url, str):
        raise AudioGuideComplianceError('official_ticket_url_must_be_str')
    if any(unicodedata.category(ch) == 'Cf' for ch in url):
        raise AudioGuideComplianceError('official_ticket_url_contains_invisible_chars')
    stripped = url.strip()
    if not stripped or _URL_DISALLOWED_CHARS_RE.search(stripped):
        raise AudioGuideComplianceError(f'official_ticket_url_must_be_https: {url!r}')
    try:
        parsed = urlparse(stripped)
    except ValueError as exc:
        raise AudioGuideComplianceError(f'official_ticket_url_invalid: {url!r}') from exc
    if parsed.scheme.lower() != 'https':
        raise AudioGuideComplianceError(f'official_ticket_url_must_be_https: {url!r}')
    if parsed.username is not None or parsed.password is not None or '@' in parsed.netloc:
        raise AudioGuideComplianceError('official_ticket_url_userinfo_prohibited')
    if parsed.port is not None:
        raise AudioGuideComplianceError('official_ticket_url_custom_port_prohibited')
    host = (parsed.hostname or '').lower()
    if not host or not host.isascii() or parsed.netloc.lower() != host:
        raise AudioGuideComplianceError(f'official_ticket_url_invalid_host: {url!r}')
    # Validate path/query/fragment do not hide excessively percent-encoded payloads.
    _decode_to_fixed_point(parsed.path or '')
    _decode_to_fixed_point(parsed.query or '')
    _decode_to_fixed_point(parsed.fragment or '')
    return host


_SCHEMA_ALLOWED_KEYS: frozenset[str] = frozenset((
    'includes_ticket',
    'includes_admission_ticket',
    'bundles_with_tickets',
    'ticket_resale_or_proxy_booking',
    'ticket_commission_rate',
    'official_ticket_url',
    'ticket_included',
    'partner_links',
))


def _collect_strings_recursive(obj: Any, out: list[str], *, _depth: int = 0) -> None:
    if _depth > 16:
        raise AudioGuideComplianceError('compliance_payload_nesting_too_deep')
    if isinstance(obj, str):
        out.append(obj)
    elif isinstance(obj, Mapping):
        for k, v in obj.items():
            if isinstance(k, str) and k not in _SCHEMA_ALLOWED_KEYS:
                out.append(k)
            _collect_strings_recursive(v, out, _depth=_depth + 1)
    elif isinstance(obj, (list, tuple, set, frozenset)):
        for item in obj:
            _collect_strings_recursive(item, out, _depth=_depth + 1)
    elif isinstance(obj, AudioGuideStop):
        out.extend((obj.stop_id, obj.pack_id, obj.place_id))
        _collect_strings_recursive(obj.titles, out, _depth=_depth + 1)
        _collect_strings_recursive(obj.summaries, out, _depth=_depth + 1)
        _collect_strings_recursive(obj.scripts, out, _depth=_depth + 1)


def _check_text_blobs_for_adr_0018(text_blobs: Iterable[str]) -> None:
    for blob in text_blobs:
        if not blob:
            continue
        base, folded, compact = _compliance_forms(blob)
        for raw_term, term_folded, term_compact in _NORMALIZED_OTA_BUNDLE_PATTERNS:
            if (term_folded and term_folded in folded) or (term_compact and term_compact in compact):
                raise AudioGuideComplianceError(f'adr_0018_forbidden_ticket_or_ota_term: {raw_term!r}')
        if _AFFIRMATIVE_INCLUDES_TICKET_ZH_RE.search(base) or _AFFIRMATIVE_INCLUDES_TICKET_ZH_RE.search(compact):
            raise AudioGuideComplianceError("adr_0018_forbidden_ticket_or_ota_term: '含门票'")


def assert_adr_0018_audio_guide_compliance(pack: 'AudioGuidePack | Mapping[str, Any]') -> None:
    """Fail-closed check ensuring zero ticket bundling, zero OTA links, preview validity, and official-only routing."""
    text_blobs: list[str] = []
    if isinstance(pack, AudioGuidePack):
        official_only = pack.official_only
        partner_links = pack.partner_links
        includes_ticket = pack.includes_ticket
        official_url = pack.official_ticket_url
        stops: Any = pack.stops
        text_blobs.extend((pack.pack_id, pack.booking_rule_id, pack.place_id, official_url))
        for mapping in (
            pack.city_names,
            pack.titles,
            pack.subtitles,
            pack.venue_names,
            pack.official_channel_names,
            pack.official_booking_notes,
        ):
            _collect_strings_recursive(mapping, text_blobs)
        for stop in pack.stops:
            _collect_strings_recursive(stop, text_blobs)
    elif isinstance(pack, Mapping):
        official_only = pack.get('official_only')
        partner_links = pack.get('partner_links')
        includes_ticket = pack.get('includes_ticket')
        raw_url = pack.get('official_ticket_url')
        if not isinstance(raw_url, str):
            raise AudioGuideComplianceError('official_ticket_url_must_be_str')
        official_url = raw_url
        stops = pack.get('stops')
        _collect_strings_recursive(pack, text_blobs)
    else:
        raise AudioGuideComplianceError('invalid_audio_guide_pack_type')

    if official_only is not True:
        raise AudioGuideComplianceError('adr_0018_requires_official_only_true')
    if partner_links is not False:
        raise AudioGuideComplianceError('adr_0018_requires_partner_links_false')
    if includes_ticket is not False:
        raise AudioGuideComplianceError('adr_0018_requires_includes_ticket_false')

    if not isinstance(stops, Sequence) or isinstance(stops, (str, bytes, bytearray)) or len(stops) == 0:
        raise AudioGuideComplianceError('adr_0018_requires_non_empty_stops')
    has_preview = False
    for stop in stops:
        if isinstance(stop, AudioGuideStop):
            if stop.is_preview is True:
                has_preview = True
        elif isinstance(stop, Mapping):
            if stop.get('is_preview') is True:
                has_preview = True
        else:
            raise AudioGuideComplianceError('adr_0018_invalid_stop_entry')
    if not has_preview:
        raise AudioGuideComplianceError('adr_0018_requires_preview_stop')

    host = _extract_https_host(official_url)
    if host not in _ALLOWED_OFFICIAL_URL_HOSTS:
        raise AudioGuideComplianceError(f'unverified_official_ticket_host: {host!r}')

    _check_text_blobs_for_adr_0018(text_blobs)


# ---------------------------------------------------------------------------
# 2. Coordinate Validation, Haversine & Deterministic Geofence Engine
# ---------------------------------------------------------------------------


def _validate_finite_float(value: Any, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise AudioGuideError(f'{name}_must_be_finite_number')
    fval = float(value)
    if not math.isfinite(fval):
        raise AudioGuideError(f'{name}_must_be_finite')
    return fval


def _validate_bool_flag(value: Any, name: str) -> bool:
    if not isinstance(value, bool):
        raise AudioGuideError(f'{name}_must_be_bool')
    return value


def validate_coordinate(lat: Any, lng: Any) -> tuple[float, float]:
    """Validate finite geographic latitude [-90, 90] and longitude [-180, 180]."""
    lat_f = _validate_finite_float(lat, 'latitude')
    lng_f = _validate_finite_float(lng, 'longitude')
    if not (-90.0 <= lat_f <= 90.0):
        raise AudioGuideError('latitude_out_of_range')
    if not (-180.0 <= lng_f <= 180.0):
        raise AudioGuideError('longitude_out_of_range')
    return lat_f, lng_f


def wgs84_to_gcj02(lat: float, lng: float) -> tuple[float, float]:
    """Convert WGS-84 coordinates into GCJ-02 inside Mainland China via exact CHN polygon; unchanged outside."""
    lat_f, lng_f = validate_coordinate(lat, lng)
    if not _in_mainland_china(lng_f, lat_f):
        return lat_f, lng_f
    gcj_lng, gcj_lat = _taxi_wgs_to_gcj(lng_f, lat_f)
    return gcj_lat, gcj_lng


def haversine_meters(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Deterministic great-circle Haversine distance in meters with strict coordinate validation."""
    a_lat, a_lng = validate_coordinate(lat1, lng1)
    b_lat, b_lng = validate_coordinate(lat2, lng2)
    phi1 = math.radians(a_lat)
    phi2 = math.radians(b_lat)
    d_phi = phi2 - phi1
    d_lam = math.radians(b_lng - a_lng)
    h = math.sin(d_phi / 2.0) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(d_lam / 2.0) ** 2
    return 2.0 * EARTH_RADIUS_METERS * math.asin(min(1.0, math.sqrt(max(0.0, h))))


def _validate_i18n_map(mapping: Mapping[str, str], field_name: str) -> None:
    missing = [loc for loc in SUPPORTED_AUDIO_GUIDE_LOCALES if loc not in mapping]
    if missing:
        raise AudioGuideError(f'{field_name}_missing_locales: {missing}')
    for loc in SUPPORTED_AUDIO_GUIDE_LOCALES:
        val = mapping[loc]
        if not isinstance(val, str) or not val.strip():
            raise AudioGuideError(f'{field_name}_blank_for_{loc}')


@dataclass(frozen=True)
class AudioGuideStop:
    stop_id: str
    pack_id: str
    place_id: str
    order: int
    is_preview: bool
    geofence_enabled: bool
    latitude: float
    longitude: float
    trigger_radius_meters: float
    exit_hysteresis_meters: float
    duration_seconds: int
    titles: Mapping[str, str]
    summaries: Mapping[str, str]
    scripts: Mapping[str, str]
    coordinate_system: Literal['gcj02'] = 'gcj02'

    def __post_init__(self) -> None:
        if not isinstance(self.stop_id, str) or not isinstance(self.pack_id, str) or not isinstance(self.place_id, str):
            raise AudioGuideError('stop_identifiers_must_be_str')
        if not self.stop_id or not self.pack_id or not self.place_id:
            raise AudioGuideError('stop_identifiers_required')
        if '..' in self.stop_id or not _STOP_ID_RE.fullmatch(self.stop_id):
            raise AudioGuideError('invalid_stop_id_format')
        if type(self.order) is not int or self.order < 1:
            raise AudioGuideError('stop_order_must_be_positive_int')
        _validate_bool_flag(self.is_preview, 'is_preview')
        _validate_bool_flag(self.geofence_enabled, 'geofence_enabled')
        if self.coordinate_system != 'gcj02':
            raise AudioGuideError('stop_coordinate_system_must_be_gcj02')
        validate_coordinate(self.latitude, self.longitude)
        rad = _validate_finite_float(self.trigger_radius_meters, 'trigger_radius_meters')
        hyst = _validate_finite_float(self.exit_hysteresis_meters, 'exit_hysteresis_meters')
        if not (MIN_GEOFENCE_RADIUS_METERS <= rad <= MAX_GEOFENCE_RADIUS_METERS):
            raise AudioGuideError('trigger_radius_out_of_bounds')
        if not (MIN_HYSTERESIS_METERS <= hyst <= MAX_HYSTERESIS_METERS):
            raise AudioGuideError('exit_hysteresis_out_of_bounds')
        if type(self.duration_seconds) is not int or self.duration_seconds <= 0:
            raise AudioGuideError('duration_seconds_must_be_positive_int')
        _validate_i18n_map(self.titles, f'{self.stop_id}.titles')
        _validate_i18n_map(self.summaries, f'{self.stop_id}.summaries')
        _validate_i18n_map(self.scripts, f'{self.stop_id}.scripts')

    @property
    def exit_radius_meters(self) -> float:
        return self.trigger_radius_meters + self.exit_hysteresis_meters


@dataclass(frozen=True)
class AudioGuidePack:
    pack_id: str
    booking_rule_id: str
    place_id: str
    city: AudioGuideCity
    city_adcode: str
    city_names: Mapping[str, str]
    titles: Mapping[str, str]
    subtitles: Mapping[str, str]
    venue_names: Mapping[str, str]
    official_ticket_url: str
    official_channel_names: Mapping[str, str]
    official_booking_notes: Mapping[str, str]
    stops: tuple[AudioGuideStop, ...]
    official_only: bool = True
    partner_links: bool = False
    includes_ticket: bool = False

    def __post_init__(self) -> None:
        if self.city not in AUDIO_GUIDE_CITY_ADCODES:
            raise AudioGuideError(f'unsupported_audio_guide_city: {self.city!r}')
        if self.city_adcode != AUDIO_GUIDE_CITY_ADCODES[self.city]:
            raise AudioGuideError('city_adcode_mismatch')
        if not self.stops:
            raise AudioGuideError('audio_guide_pack_requires_stops')
        if not any(s.is_preview for s in self.stops):
            raise AudioGuideError('audio_guide_pack_requires_preview_stop')
        _validate_i18n_map(self.city_names, f'{self.pack_id}.city_names')
        _validate_i18n_map(self.titles, f'{self.pack_id}.titles')
        _validate_i18n_map(self.subtitles, f'{self.pack_id}.subtitles')
        _validate_i18n_map(self.venue_names, f'{self.pack_id}.venue_names')
        _validate_i18n_map(self.official_channel_names, f'{self.pack_id}.official_channel_names')
        _validate_i18n_map(self.official_booking_notes, f'{self.pack_id}.official_booking_notes')
        assert_adr_0018_audio_guide_compliance(self)


@dataclass
class GeofenceSessionState:
    """Ephemeral in-memory geofence state — stores ONLY stop IDs and timestamps, NEVER user coordinates."""
    active_stop_ids: set[str] = field(default_factory=set)
    last_triggered_at: dict[str, float] = field(default_factory=dict)

    def reset(self) -> None:
        self.active_stop_ids.clear()
        self.last_triggered_at.clear()


@dataclass(frozen=True)
class GeofenceTriggerResult:
    """Deterministic geofence output; strictly excludes any raw user latitude or longitude."""
    status: TriggerStatus
    triggered_stop_id: str | None
    pack_id: str | None
    distance_meters: float | None
    requires_unlock: bool
    active_stop_ids: tuple[str, ...]
    user_location_retained: Literal[False] = False
    user_location_uploaded: Literal[False] = False

    def to_dict(self) -> dict[str, Any]:
        return {
            'status': self.status,
            'triggered_stop_id': self.triggered_stop_id,
            'pack_id': self.pack_id,
            'distance_meters': self.distance_meters,
            'requires_unlock': self.requires_unlock,
            'active_stop_ids': list(self.active_stop_ids),
            'user_location_retained': self.user_location_retained,
            'user_location_uploaded': self.user_location_uploaded,
        }


def evaluate_geofence_trigger(
    user_lat: float,
    user_lng: float,
    *,
    stops: Iterable[AudioGuideStop],
    state: GeofenceSessionState,
    now_seconds: float,
    is_unlocked: bool = False,
    cooldown_seconds: float = DEFAULT_COOLDOWN_SECONDS,
    horizontal_accuracy_meters: float | None = None,
    input_crs: CoordinateSystem = 'gcj02',
) -> GeofenceTriggerResult:
    """Evaluate a local GPS fix against audio-guide geofences with hysteresis and cooldown anti-bounce.

    User coordinates are consumed transiently in RAM to compute Haversine distances and are NEVER
    stored in `state`, NEVER returned in `GeofenceTriggerResult`, and NEVER logged.
    """
    lat_f, lng_f = validate_coordinate(user_lat, user_lng)
    now_f = _validate_finite_float(now_seconds, 'now_seconds')
    cd_f = _validate_finite_float(cooldown_seconds, 'cooldown_seconds')
    unlocked = _validate_bool_flag(is_unlocked, 'is_unlocked')
    if cd_f < 0.0:
        raise AudioGuideError('cooldown_seconds_must_be_non_negative')
    if input_crs not in ('gcj02', 'wgs84'):
        raise AudioGuideError(f'unsupported_input_crs: {input_crs!r}')

    if horizontal_accuracy_meters is not None:
        acc_f = _validate_finite_float(horizontal_accuracy_meters, 'horizontal_accuracy_meters')
        if acc_f < 0.0 or acc_f > MAX_GPS_ACCURACY_METERS:
            return GeofenceTriggerResult(
                status='low_accuracy',
                triggered_stop_id=None,
                pack_id=None,
                distance_meters=None,
                requires_unlock=False,
                active_stop_ids=tuple(sorted(state.active_stop_ids)),
            )

    eval_lat, eval_lng = wgs84_to_gcj02(lat_f, lng_f) if input_crs == 'wgs84' else (lat_f, lng_f)

    fenced_stops = [stop for stop in stops if stop.geofence_enabled]
    fenced_ids = {stop.stop_id for stop in fenced_stops}
    # Prune stale active_stop_ids that do not belong to the active stop set.
    state.active_stop_ids.intersection_update(fenced_ids)

    if not fenced_stops:
        return GeofenceTriggerResult(
            status='outside',
            triggered_stop_id=None,
            pack_id=None,
            distance_meters=None,
            requires_unlock=False,
            active_stop_ids=(),
        )

    distances: list[tuple[float, AudioGuideStop]] = []
    for stop in fenced_stops:
        dist = haversine_meters(eval_lat, eval_lng, stop.latitude, stop.longitude)
        distances.append((dist, stop))

    # 1. Hysteresis exit check: release stops only when strictly outside trigger_radius + exit_hysteresis.
    for dist, stop in distances:
        if stop.stop_id in state.active_stop_ids and dist > stop.exit_radius_meters:
            state.active_stop_ids.discard(stop.stop_id)

    # 2. Deterministic ordering by (distance_meters, stop.order, stop.stop_id).
    distances.sort(key=lambda pair: (pair[0], pair[1].order, pair[1].stop_id))

    # 3. Check stops newly entering their trigger zone.
    newly_entered: list[tuple[float, AudioGuideStop]] = [
        (dist, stop)
        for dist, stop in distances
        if dist <= stop.trigger_radius_meters and stop.stop_id not in state.active_stop_ids
    ]

    if newly_entered:
        dist, best = newly_entered[0]
        # Check entitlement BEFORE adding to active_stop_ids so unlocking in place triggers immediately.
        if not best.is_preview and not unlocked:
            return GeofenceTriggerResult(
                status='locked_preview_only',
                triggered_stop_id=best.stop_id,
                pack_id=best.pack_id,
                distance_meters=round(dist, 2),
                requires_unlock=True,
                active_stop_ids=tuple(sorted(state.active_stop_ids)),
            )

        state.active_stop_ids.add(best.stop_id)
        last_ts = state.last_triggered_at.get(best.stop_id)
        if last_ts is not None and now_f < last_ts:
            # Clock moved backwards: reset stale timestamp instead of permanently suppressing triggers.
            state.last_triggered_at.pop(best.stop_id, None)
            last_ts = None
        if last_ts is not None and (now_f - last_ts) < cd_f:
            return GeofenceTriggerResult(
                status='cooldown_suppressed',
                triggered_stop_id=best.stop_id,
                pack_id=best.pack_id,
                distance_meters=round(dist, 2),
                requires_unlock=False,
                active_stop_ids=tuple(sorted(state.active_stop_ids)),
            )
        state.last_triggered_at[best.stop_id] = now_f
        return GeofenceTriggerResult(
            status='triggered',
            triggered_stop_id=best.stop_id,
            pack_id=best.pack_id,
            distance_meters=round(dist, 2),
            requires_unlock=False,
            active_stop_ids=tuple(sorted(state.active_stop_ids)),
        )

    # 4. Still inside an active geofence (including hysteresis band): debounce cleanly.
    active_matches = [(dist, stop) for dist, stop in distances if stop.stop_id in state.active_stop_ids]
    if active_matches:
        dist, current = active_matches[0]
        return GeofenceTriggerResult(
            status='inside_debounced',
            triggered_stop_id=current.stop_id,
            pack_id=current.pack_id,
            distance_meters=round(dist, 2),
            requires_unlock=False,
            active_stop_ids=tuple(sorted(state.active_stop_ids)),
        )

    nearest_dist, _ = distances[0]
    return GeofenceTriggerResult(
        status='outside',
        triggered_stop_id=None,
        pack_id=None,
        distance_meters=round(nearest_dist, 2),
        requires_unlock=False,
        active_stop_ids=tuple(sorted(state.active_stop_ids)),
    )


# ---------------------------------------------------------------------------
# 3. 3-City × 6-Landmark 8-Language S1 Cultural Audio Catalog
#    Coordinates strictly from knowledge/places/{beijing,shanghai,xian}.v1.json (GCJ-02)
#    Official URLs strictly from knowledge/attractions/booking-rules.v1.json
# ---------------------------------------------------------------------------

_CITY_NAMES_BEIJING = MappingProxyType({
    'en': 'Beijing', 'zh': '北京', 'fr': 'Pékin', 'ja': '北京',
    'ru': 'Пекин', 'es': 'Pekín', 'ko': '베이징', 'de': 'Peking',
})
_CITY_NAMES_SHANGHAI = MappingProxyType({
    'en': 'Shanghai', 'zh': '上海', 'fr': 'Shanghai', 'ja': '上海',
    'ru': 'Шанхай', 'es': 'Shanghái', 'ko': '상하이', 'de': 'Shanghai',
})
_CITY_NAMES_XIAN = MappingProxyType({
    'en': "Xi'an", 'zh': '西安', 'fr': "Xi'an", 'ja': '西安',
    'ru': 'Сиань', 'es': "Xi'an", 'ko': '시안', 'de': "Xi'an",
})
_CITY_NAMES_CHENGDU = MappingProxyType({
    'en': 'Chengdu', 'zh': '成都', 'fr': 'Chengdu', 'ja': '成都',
    'ru': 'Чэнду', 'es': 'Chengdu', 'ko': '청두', 'de': 'Chengdu',
})
_CITY_NAMES_GUANGZHOU = MappingProxyType({
    'en': 'Guangzhou', 'zh': '广州', 'fr': 'Canton', 'ja': '広州',
    'ru': 'Гуанчжоу', 'es': 'Cantón', 'ko': '광저우', 'de': 'Guangzhou',
})
_CITY_NAMES_HANGZHOU = MappingProxyType({
    'en': 'Hangzhou', 'zh': '杭州', 'fr': 'Hangzhou', 'ja': '杭州',
    'ru': 'Ханчжоу', 'es': 'Hangzhou', 'ko': '항저우', 'de': 'Hangzhou',
})
_CITY_NAMES_SUZHOU = MappingProxyType({
    'en': 'Suzhou', 'zh': '苏州', 'fr': 'Suzhou', 'ja': '蘇州',
    'ru': 'Сучжоу', 'es': 'Suzhou', 'ko': '쑤저우', 'de': 'Suzhou',
})
_CITY_NAMES_CHONGQING = MappingProxyType({
    'en': 'Chongqing', 'zh': '重庆', 'fr': 'Chongqing', 'ja': '重慶',
    'ru': 'Чунцин', 'es': 'Chongqing', 'ko': '충칭', 'de': 'Chongqing',
})
_CITY_NAMES_GUILIN = MappingProxyType({
    'en': 'Guilin', 'zh': '桂林', 'fr': 'Guilin', 'ja': '桂林',
    'ru': 'Гуйлинь', 'es': 'Guilin', 'ko': '구이린', 'de': 'Guilin',
})
_CITY_NAMES_HONGKONG = MappingProxyType({
    'en': 'Hong Kong', 'zh': '香港', 'fr': 'Hong Kong', 'ja': '香港',
    'ru': 'Гонконг', 'es': 'Hong Kong', 'ko': '홍콩', 'de': 'Hongkong',
})
_CITY_NAMES_MACAU = MappingProxyType({
    'en': 'Macau', 'zh': '澳门', 'fr': 'Macao', 'ja': 'マカオ',
    'ru': 'Макао', 'es': 'Macao', 'ko': '마카오', 'de': 'Macau',
})
_CITY_NAMES_NANJING = MappingProxyType({
    'en': 'Nanjing', 'zh': '南京', 'fr': 'Nankin', 'ja': '南京',
    'ru': 'Нанкин', 'es': 'Nankín', 'ko': '난징', 'de': 'Nanjing',
})
_CITY_NAMES_ZHANGJIAJIE = MappingProxyType({
    'en': 'Zhangjiajie', 'zh': '张家界', 'fr': 'Zhangjiajie', 'ja': '張家界',
    'ru': 'Чжанцзяцзе', 'es': 'Zhangjiajie', 'ko': '장자제', 'de': 'Zhangjiajie',
})
_CITY_NAMES_LIJIANG = MappingProxyType({
    'en': 'Lijiang', 'zh': '丽江', 'fr': 'Lijiang', 'ja': '麗江',
    'ru': 'Лицзян', 'es': 'Lijiang', 'ko': '리장', 'de': 'Lijiang',
})
_CITY_NAMES_HARBIN = MappingProxyType({
    'en': 'Harbin', 'zh': '哈尔滨', 'fr': 'Harbin', 'ja': 'ハルビン',
    'ru': 'Харбин', 'es': 'Harbin', 'ko': '하얼빈', 'de': 'Harbin',
})


AUDIO_GUIDE_PACKS: tuple[AudioGuidePack, ...] = (
    # 1. Beijing — The Palace Museum (Forbidden City Central Axis)
    AudioGuidePack(
        pack_id='beijing.palace-museum',
        booking_rule_id='beijing.palace-museum',
        place_id='pl_bj_gugong',
        city='beijing',
        city_adcode='110000',
        city_names=_CITY_NAMES_BEIJING,
        titles=MappingProxyType({
            'en': 'Forbidden City Central Axis Audio Walk',
            'zh': '故宫中轴线深度语音导览',
            'fr': 'Parcours audio de l’axe central de la Cité interdite',
            'ja': '故宮（紫禁城）中軸線ディープ音声ガイド',
            'ru': 'Аудиопрогулка по центральной оси Запретного города',
            'es': 'Audioguía del eje central de la Ciudad Prohibida',
            'ko': '자금성(고궁) 중축선 심층 음성 가이드',
            'de': 'Audioguide: Zentralachse der Verbotenen Stadt',
        }),
        subtitles=MappingProxyType({
            'en': 'From Meridian Gate through the Three Great Halls to Jingshan Hill panorama',
            'zh': '从午门穿行三大殿至景山俯瞰紫禁城金色殿顶',
            'fr': 'De la porte du Méridien aux trois grands palais jusqu’au panorama de Jingshan',
            'ja': '午門から三大殿を抜け、景山公園から金色屋根の全景を望む',
            'ru': 'От Полуденных ворот через три главных зала к панораме холма Цзиншань',
            'es': 'Desde la Puerta del Meridiano y los Tres Grandes Salones hasta la vista de Jingshan',
            'ko': '오문에서 삼대전을 지나 징산 공원 파노라마 전망까지',
            'de': 'Vom Mittagstor durch die Drei Großen Hallen bis zum Jingshan-Panorama',
        }),
        venue_names=MappingProxyType({
            'en': 'The Palace Museum',
            'zh': '故宫博物院',
            'fr': 'Cité interdite (Musée du Palais)',
            'ja': '故宮博物院（紫禁城）',
            'ru': 'Запретный город (Музей Гугун)',
            'es': 'Ciudad Prohibida (Museo del Palacio)',
            'ko': '자금성 (고궁박물원)',
            'de': 'Verbotene Stadt (Palastmuseum)',
        }),
        official_ticket_url='https://ticket.dpm.org.cn/',
        official_channel_names=MappingProxyType({
            'en': 'Palace Museum Official Ticketing',
            'zh': '故宫博物院官方购票',
            'fr': 'Billetterie officielle du Musée du Palais',
            'ja': '故宮博物院 公式チケット窓口',
            'ru': 'Официальная касса Музея Гугун',
            'es': 'Taquilla oficial del Museo del Palacio',
            'ko': '고궁박물원 공식 예매 채널',
            'de': 'Offizieller Ticketverkauf Palastmuseum',
        }),
        official_booking_notes=MappingProxyType({
            'en': 'Book 7 days ahead at 20:00 CST on ticket.dpm.org.cn with your passport. Closed Mondays except public holidays. Audio guide does not include admission.',
            'zh': '提前 7 天 20:00 在故宫官方渠道凭护照实名预约，周一闭馆（法定节假日除外）。本语音导览不含门票。',
            'fr': 'Réservez 7 jours à l’avance à 20 h (CST) sur ticket.dpm.org.cn avec votre passeport. Fermé le lundi hors jours fériés. Billet non inclus.',
            'ja': '7日前の20:00（中国時間）に公式サイトでパスポート実名予約が必要です。月曜休館（祝日除く）。入場券は別手配です。',
            'ru': 'Бронируйте за 7 дней в 20:00 (CST) на ticket.dpm.org.cn по паспорту. Выходной — понедельник (кроме праздников). Входной билет отдельно.',
            'es': 'Reserva 7 días antes a las 20:00 CST en ticket.dpm.org.cn con tu pasaporte. Cerrado los lunes salvo festivos. No incluye entrada.',
            'ko': '방문 7일 전 20:00(중국시간) 공식 사이트에서 여권 실명 예약이 필요합니다. 월요일 휴관(공휴일 제외). 입장권 별도.',
            'de': '7 Tage vorab um 20:00 CST auf ticket.dpm.org.cn mit Reisepass buchen. Montags außer an Feiertagen geschlossen. Eintritt nicht enthalten.',
        }),
        stops=(
            AudioGuideStop(
                stop_id='bj_gugong_01_axis_gate',
                pack_id='beijing.palace-museum',
                place_id='pl_bj_gugong',
                order=1,
                is_preview=True,
                geofence_enabled=True,
                latitude=39.917839,
                longitude=116.397029,
                trigger_radius_meters=180.0,
                exit_hysteresis_meters=60.0,
                duration_seconds=165,
                titles=MappingProxyType({
                    'en': 'Meridian Gate & Imperial Axis Geometry',
                    'zh': '午门入阙与紫禁城中轴秩序',
                    'fr': 'Porte du Méridien et géométrie de l’axe impérial',
                    'ja': '午門と紫禁城・中軸線の空間設計',
                    'ru': 'Полуденные ворота и геометрия императорской оси',
                    'es': 'Puerta del Meridiano y geometría del eje imperial',
                    'ko': '오문 입구와 자금성 중축선 건축 질서',
                    'de': 'Mittagstor und Geometrie der Kaiserachse',
                }),
                summaries=MappingProxyType({
                    'en': 'How five curved marble bridges, crimson walls, and golden tiles stage imperial ritual.',
                    'zh': '解码五座金水桥、红墙黄瓦与前朝礼制空间的层层递进。',
                    'fr': 'Cinq ponts de marbre, murs pourpres et tuiles vernissées dorées ouvrent la cour cérémonielle.',
                    'ja': '五つの金水橋、朱色の壁、瑠璃瓦が演出する儀礼空間の序章。',
                    'ru': 'Пять мраморных мостов, алые стены и золотая черепица открывают парадный двор.',
                    'es': 'Cinco puentes de mármol, muros carmesí y tejas doradas marcan el inicio del ceremonial.',
                    'ko': '다섯 금수교와 붉은 담장, 황금 유리기와가 여는 궁궐 의례의 서막.',
                    'de': 'Fünf Marmorbrücken, purpurrote Mauern und goldene Ziegel eröffnen den Zeremonialhof.',
                }),
                scripts=MappingProxyType({
                    'en': (
                        'Step past the towering U-shaped Meridian Gate and pause above the curved Inner Golden Water River. '
                        'Completed in 1420 during the Yongle reign of the Ming dynasty, the Forbidden City aligns strictly along Beijing’s north-south central axis. '
                        'Notice how yellow glazed roof tiles and vermilion columns reflect sunlight onto white marble terraces, separating public court ceremony here in the Outer Court from private family life further north.'
                    ),
                    'zh': (
                        '跨过巍峨的凹字形午门，缓步停驻在内金水桥畔。紫禁城建于明永乐年间、公元1420年落成，整座宫城严格沿着北京南北中轴线展开对称格局。'
                        '抬头看明黄琉璃瓦、朱红殿柱与三层汉白玉须弥座交相辉映，脚下这座广阔广场正是前朝大典的序幕，与北侧肃静的内廷生活院落泾渭分明。'
                    ),
                    'fr': (
                        'Franchissez la monumentale porte du Méridien en forme de U et faites une pause près des cinq ponts de la rivière d’Eau d’Or intérieure. '
                        'Achevée en 1420 sous l’empereur Yongle des Ming, la Cité interdite s’aligne rigoureusement sur l’axe nord-sud de Pékin. '
                        'Observez les tuiles jaunes vernissées, les colonnes vermillon et les terrasses de marbre blanc qui distinguent ici la Cour extérieure cérémonielle des quartiers privés situés plus au nord.'
                    ),
                    'ja': (
                        'コの字型にそびえる午門をくぐり、弓なりに流れる内金水河の石橋で足を止めてみてください。'
                        '明の永楽帝の時代に1420年に完成した紫禁城は、北京を南北に貫く中軸線に沿って厳格な左右対称で築かれています。'
                        '黄色い瑠璃瓦と朱色の柱、白い大理石の基壇が織りなす壮麗な前朝広場は、奥に続く皇帝の私的空間である内廷とは明確に区切られています。'
                    ),
                    'ru': (
                        'Пройдите через величественные П-образные Полуденные ворота и остановитесь у пяти мраморных мостов Внутренней реки Золотой Воды. '
                        'Завершённый в 1420 году при минском императоре Юнлэ, Запретный город строго выстроен вдоль главной оси Пекина с юга на север. '
                        'Обратите внимание на золотистую глазурованную черепицу, алые колонны и беломраморные террасы: этот Внешний двор предназначался для государственных церемоний, в отличие от уединённого Внутреннего двора севернее.'
                    ),
                    'es': (
                        'Cruza la imponente Puerta del Meridiano en forma de U y detente junto a los cinco puentes curvos del Río del Agua Dorada Interior. '
                        'Terminada en 1420 bajo el emperador Yongle de la dinastía Ming, la Ciudad Prohibida sigue con precisión el eje norte-sur de Pekín. '
                        'Fíjate en las tejas amarillas vidriadas, las columnas bermellón y las terrazas de mármol blanco: aquí comienza la Corte Exterior ceremonial, separada de los patios privados del norte.'
                    ),
                    'ko': (
                        '웅장한 ㄷ자형 오문을 지나 완만하게 굽이치는 내금수교 위에서 잠시 걸음을 멈춰 보세요. '
                        '명나라 영락제 시기인 1420년에 완공된 자금성은 베이징의 남북 중축선을 따라 엄격한 좌우 대칭으로 배치되었습니다. '
                        '황금빛 유리기와와 붉은 기둥, 하얀 대리석 기단이 어우러진 이곳 외조 광장은 북쪽 내정의 사적인 생활 공간과 뚜렷이 구분되는 국가 의례의 무대였습니다.'
                    ),
                    'de': (
                        'Durchschreite das mächtige U-förmige Mittagstor und halte kurz an den fünf geschwungenen Marmorbrücken über den Inneren Goldwasserfluss inne. '
                        'Die 1420 unter Ming-Kaiser Yongle vollendete Verbotene Stadt folgt exakt der Nord-Süd-Zentralachse Pekings. '
                        'Gelb glasierte Dachziegel, zinnoberrote Säulen und weiße Marmorterrassen inszenieren hier den zeremoniellen Äußeren Hof, klar getrennt von den privaten Gemächern weiter nördlich.'
                    ),
                }),
            ),
            AudioGuideStop(
                stop_id='bj_gugong_02_three_halls',
                pack_id='beijing.palace-museum',
                place_id='pl_bj_gugong',
                order=2,
                is_preview=False,
                geofence_enabled=False,
                latitude=39.917839,
                longitude=116.397029,
                trigger_radius_meters=180.0,
                exit_hysteresis_meters=60.0,
                duration_seconds=195,
                titles=MappingProxyType({
                    'en': 'The Three Great Halls & Roof-Ridge Symbols',
                    'zh': '太和三大殿与檐角瑞兽礼制',
                    'fr': 'Les Trois Grands Palais et les figures faîtières',
                    'ja': '太和殿など三大殿と屋根の瑞獣彫刻',
                    'ru': 'Три великих зала и символика фигурок на крышах',
                    'es': 'Los Tres Grandes Salones y las figuras del tejado',
                    'ko': '태화전 삼대전과 지붕 잡상의 상징',
                    'de': 'Die Drei Großen Hallen und Dachreiter-Symbole',
                }),
                summaries=MappingProxyType({
                    'en': 'Read the Hall of Supreme Harmony’s ten roof beasts, cloud-dragon slab, and ceremonial acoustics.',
                    'zh': '细看太和殿十只屋脊走兽、丹陛云龙石雕与明清大朝礼仪格局。',
                    'fr': 'Décryptez les dix créatures faîtières du palais de l’Harmonie suprême et la rampe de marbre aux dragons.',
                    'ja': '太和殿だけの十体の屋根飾りと、皇帝の儀礼を支えた大理石の龍彫刻を読み解きます。',
                    'ru': 'Разберите значение десяти фигурок на коньке Зала Высшей Гармонии и мраморного рельефа с драконами.',
                    'es': 'Descubre las diez figuras del tejado del Salón de la Armonía Suprema y la rampa de dragones de mármol.',
                    'ko': '태화전 지붕의 열 마리 잡상과 대리석 운룡 조각에 담긴 황실 의례를 살펴봅니다.',
                    'de': 'Entdecke die zehn Dachfiguren der Halle der Höchsten Harmonie und die kaiserliche Drachenrampe.',
                }),
                scripts=MappingProxyType({
                    'en': (
                        'Rising on a triple-tiered marble platform shaped like the Chinese character for soil, the Hall of Supreme Harmony is the grandest surviving timber hall in China. '
                        'Look up at the corner eaves: you can count ten miniature glazed beasts trailing an immortal riding a phoenix—an unmatched rank reserved solely for this hall. '
                        'Behind it, the compact Hall of Central Harmony offered the emperor a quiet preparation pause, while the Hall of Preserving Harmony hosted the highest-level imperial civil examinations.'
                    ),
                    'zh': (
                        '巍然矗立于三层“土”字形汉白玉台基上的太和殿，是中国现存规模最宏大的木构宫殿。'
                        '举目望向垂脊檐角，仙人骑凤之后整整排列着十只琉璃走兽，这是中国古建中独一无二的最高等级规制。'
                        '太和殿之后的方亭式中和殿供皇帝大典前小憩演礼，而北侧保和殿在清代乾隆以后更是举行全国最高级别殿试的考场。'
                    ),
                    'fr': (
                        'Érigé sur une triple terrasse de marbre, le palais de l’Harmonie suprême est le plus vaste édifice en bois conservé en Chine. '
                        'Levez les yeux vers les arêtes du toit : dix figurines vernissées suivent un immortel chevauchant un phénix, un rang unique réservé à ce seul pavillon. '
                        'Juste derrière, le pavillon de l’Harmonie centrale offrait une halte avant les audiences, tandis que celui de la Préservation de l’Harmonie accueillait les examens impériaux du palais.'
                    ),
                    'ja': (
                        '三層の白大理石基壇にそびえる太和殿は、中国に現存する最大級の木造宮殿です。'
                        '屋根の四隅を見上げると、鳳凰に乗る仙人の後ろに十体の瑞獣が並んでおり、この数は太和殿だけに許された最高格式を示しています。'
                        '奥の中和殿は皇帝が儀式の前に休息した場所であり、さらに北の保和殿では科挙の最終試験である殿試が執り行われました。'
                    ),
                    'ru': (
                        'Возвышающийся на трёхъярусной мраморной террасе Зал Высшей Гармонии — крупнейшее сохранившееся деревянное дворцовое здание Китая. '
                        'Взгляните на углы крыши: вслед за бессмертным на фениксе выстроились десять глазурованных фигурок — высший статус, принадлежавший лишь этому залу. '
                        'За ним Зал Полной Гармонии служил для передышки императора перед церемонией, а в Зале Сохранения Гармонии проводился финальный дворцовый экзамен кэцзюй.'
                    ),
                    'es': (
                        'Alzado sobre una triple terraza de mármol blanco, el Salón de la Armonía Suprema es el mayor pabellón imperial de madera conservado en China. '
                        'Mira las esquinas del tejado: tras un inmortal sobre un fénix se alinean diez figuras vidriadas, una jerarquía única reservada solo a este edificio. '
                        'Detrás, el Salón de la Armonía Central servía de antesala imperial y el Salón de la Preservación de la Armonía acogía los exámenes imperiales superiores.'
                    ),
                    'ko': (
                        '삼단 백대리석 기단 위에 우뚝 선 태화전은 중국에 현존하는 가장 웅장한 목조 궁전입니다. '
                        '지붕 추녀 끝을 올려다보면 봉황을 탄 신선 뒤로 열 마리의 유리기와 잡상이 줄지어 있는데, 이는 오직 태화전만 지닌 최고 품격의 상징입니다. '
                        '뒤편 중화전은 황제가 의식 직전 숨을 고르던 공간이었고, 보화전에서는 청대 최고 단계 과거 시험인 전시가 치러졌습니다.'
                    ),
                    'de': (
                        'Auf einer dreistufigen Marmorterrasse erhebt sich die Halle der Höchsten Harmonie als größte erhaltene Holzhalle Chinas. '
                        'An den Dachgraten folgen einem Unsterblichen auf einem Phönix genau zehn glasierte Fabelwesen — ein Rang, der ausschließlich dieser Halle zustand. '
                        'Dahinter diente die Halle der Mittleren Harmonie als kaiserlicher Ruheraum, während in der Halle der Wahrung der Harmonie die höchsten Beamtenprüfungen stattfanden.'
                    ),
                }),
            ),
            AudioGuideStop(
                stop_id='bj_gugong_03_jingshan_axis',
                pack_id='beijing.palace-museum',
                place_id='pl_bj_jingshan',
                order=3,
                is_preview=False,
                geofence_enabled=True,
                latitude=39.925875,
                longitude=116.396551,
                trigger_radius_meters=180.0,
                exit_hysteresis_meters=60.0,
                duration_seconds=150,
                titles=MappingProxyType({
                    'en': 'Jingshan Hill Panorama Over the Golden Roofs',
                    'zh': '出神武门登景山：紫禁城全景收官',
                    'fr': 'Panorama de la colline Jingshan sur les toits d’or',
                    'ja': '景山公園から見渡す紫禁城の黄金パノラマ',
                    'ru': 'Панорама золотых крыш с холма Цзиншань',
                    'es': 'Panorámica de los tejados dorados desde Jingshan',
                    'ko': '징산 공원 정상에서 내려다보는 자금성 파노라마',
                    'de': 'Jingshan-Hügel: Panoramablick über die goldenen Dächer',
                }),
                summaries=MappingProxyType({
                    'en': 'Why earth dug from the palace moat became Beijing’s classic central-axis viewpoint.',
                    'zh': '护城河泥土堆筑的煤山如何成为读懂北京中轴对称格局的绝佳制高点。',
                    'fr': 'Comment la terre des douves du palais forma le meilleur belvédère sur l’axe central.',
                    'ja': '堀の土を積み上げて築かれた景山が、なぜ中軸線を見渡す特等席なのかを解説します。',
                    'ru': 'Как искусственный холм из земли дворцового рва стал лучшей смотровой точкой оси.',
                    'es': 'Cómo la tierra excavada del foso imperial creó el mirador clásico del eje central.',
                    'ko': '궁궐 해자 흙으로 쌓은 징산이 베이징 중축선 최고의 전망대가 된 이야기.',
                    'de': 'Wie der Aushub des Palastgrabens zum klassischen Aussichtspunkt der Zentralachse wurde.',
                }),
                scripts=MappingProxyType({
                    'en': (
                        'Right across the moat from the Forbidden City’s north exit stands Jingshan Hill, sculpted from earth excavated when digging the palace moat and lakes. '
                        'In traditional Chinese siting principles, a protective hill to the north shields the palace from winter winds while anchoring the urban skyline. '
                        'From the Pavilion of Everlasting Spring at the summit, look due south to see the unbroken golden river of palace roofs marching straight down Beijing’s central axis.'
                    ),
                    'zh': (
                        '走出故宫北侧神武门，隔街相望的景山便是由当年开凿护城河与南海的泥土堆筑而成。'
                        '在中国传统营城理念中，宫城北侧背山面水既可屏障冬日寒风，又为中轴天际线定下视觉锚点。'
                        '登上山顶万春亭向正南远眺，层叠起伏的金色宫殿屋脊笔直绵延，整条北京中轴线的恢宏秩序尽收眼底。'
                    ),
                    'fr': (
                        'Juste en face de la sortie nord de la Cité interdite s’élève la colline Jingshan, façonnée avec la terre extraite lors du creusement des douves. '
                        'Selon les principes classiques d’urbanisme chinois, une colline au nord protège le palais des vents d’hiver et ancre la perspective impériale. '
                        'Depuis le pavillon du Printemps éternel au sommet, regardez plein sud : les toits dorés défilent en ligne droite le long de l’axe central de Pékin.'
                    ),
                    'ja': (
                        '故宮北側の神武門を出て通りを渡ると、堀を掘った土を積み上げて築かれた景山が目の前に現れます。'
                        '中国の伝統的な都城設計では、北に山を背負うことで冬の寒風を防ぎ、都市全体の重心を整えるとされました。'
                        '山頂の万春亭から真南を見下ろせば、黄金色の瓦屋根が一直線に連なる北京中軸線の美しさを一望できます。'
                    ),
                    'ru': (
                        'Прямо через ров от северного выхода из Запретного города возвышается холм Цзиншань, насыпанный из грунта, вынутого при строительстве дворцовых рвов. '
                        'По классическим правилам градостроительства холм на севере защищал дворец от зимних ветров и задавал силуэт столицы. '
                        'С вершины у Павильона Вечной Весны откроется прямой вид на юг — на бесконечную золотую линию дворцовых крыш вдоль центральной оси Пекина.'
                    ),
                    'es': (
                        'Frente a la salida norte de la Ciudad Prohibida se eleva la colina Jingshan, moldeada con la tierra excavada al abrir el foso y los lagos del palacio. '
                        'Según el diseño urbano tradicional chino, una colina al norte resguarda el palacio de los vientos invernales y equilibra el horizonte. '
                        'Desde el Pabellón de la Primavera Eterna en la cima, mira hacia el sur para contemplar la línea dorada de tejados sobre el eje central de Pekín.'
                    ),
                    'ko': (
                        '자금성 북쪽 신무문을 나와 해자를 건너면 궁궐 해자를 파낸 흙으로 쌓아 올린 징산이 마주하고 있습니다. '
                        '중국 전통 도성 배치에서 북쪽의 언덕은 겨울 찬바람을 막아 주고 도시 스카이라인의 중심을 잡아 주는 역할을 했습니다. '
                        '정상 만춘정에서 정남쪽을 바라보면 황금빛 궁궐 지붕들이 베이징 중축선을 따라 일직선으로 펼쳐지는 장관을 한눈에 담을 수 있습니다.'
                    ),
                    'de': (
                        'Direkt gegenüber dem Nordausgang der Verbotenen Stadt erhebt sich der Jingshan-Hügel, aufgeschüttet aus dem Aushub des Palastgrabens. '
                        'Nach klassischer chinesischer Stadtplanung schützt ein Hügel im Norden den Palast vor Winterwinden und verankert die Skyline. '
                        'Vom Pavillon des Ewigen Frühlings auf dem Gipfel blickst du genau nach Süden auf das goldene Dächermeer entlang der Pekinger Zentralachse.'
                    ),
                }),
            ),
        ),
    ),
    # 2. Beijing — National Museum of China
    AudioGuidePack(
        pack_id='beijing.national-museum',
        booking_rule_id='beijing.national-museum',
        place_id='pl_bj_guojia_bowuguan',
        city='beijing',
        city_adcode='110000',
        city_names=_CITY_NAMES_BEIJING,
        titles=MappingProxyType({
            'en': 'National Museum of China Highlights Audio Guide',
            'zh': '中国国家博物馆「古代中国」语音精讲',
            'fr': 'Audioguide des chefs-d’œuvre du Musée national de Chine',
            'ja': '中国国家博物館「古代中国」ハイライト音声ガイド',
            'ru': 'Аудиогид по залам Национального музея Китая',
            'es': 'Audioguía destacada del Museo Nacional de China',
            'ko': '중국 국가박물관 고대중국 핵심 음성 가이드',
            'de': 'Audioguide: Höhepunkte im Chinesischen Nationalmuseum',
        }),
        subtitles=MappingProxyType({
            'en': 'Navigate 5,000 years of bronzes, jade, Silk Road relics, and imperial porcelain',
            'zh': '高效串联青铜礼器、玉雕纹饰、丝路文物与历代瓷艺精华',
            'fr': 'Cinq millénaires de bronzes rituels, jades, trésors de la Route de la soie et porcelaines',
            'ja': '青銅礼器・玉器・シルクロード文物・歴代陶磁器を時代順にたどる',
            'ru': 'Пять тысячелетий бронзы, нефрита, находок Шёлкового пути и фарфора',
            'es': 'Recorre cinco milenios de bronces rituales, jade, Ruta de la Seda y porcelana',
            'ko': '청동 예기, 옥기, 실크로드 유물, 역대 도자기를 시대순으로 감상',
            'de': 'Fünf Jahrtausende Ritualbronzen, Jade, Seidenstraßenfunde und Porzellan',
        }),
        venue_names=MappingProxyType({
            'en': 'National Museum of China',
            'zh': '中国国家博物馆',
            'fr': 'Musée national de Chine',
            'ja': '中国国家博物館',
            'ru': 'Национальный музей Китая',
            'es': 'Museo Nacional de China',
            'ko': '중국 국가박물관',
            'de': 'Chinesisches Nationalmuseum',
        }),
        official_ticket_url='https://www.chnmuseum.cn/',
        official_channel_names=MappingProxyType({
            'en': 'National Museum of China Official Site',
            'zh': '中国国家博物馆官网',
            'fr': 'Site officiel du Musée national de Chine',
            'ja': '中国国家博物館 公式サイト',
            'ru': 'Официальный сайт Национального музея Китая',
            'es': 'Sitio oficial del Museo Nacional de China',
            'ko': '중국 국가박물관 공식 사이트',
            'de': 'Offizielle Website Chinesisches Nationalmuseum',
        }),
        official_booking_notes=MappingProxyType({
            'en': 'Free real-name reservation opens 7 days ahead at 17:00 CST on chnmuseum.cn (passport accepted). Closed Mondays except public holidays. Audio guide is separate.',
            'zh': '免费实名预约，提前 7 天每日 17:00 在官网放票，支持护照，周一闭馆（法定节假日除外）。语音导览与入馆预约完全独立。',
            'fr': 'Réservation nominative gratuite 7 jours avant à 17 h (CST) sur chnmuseum.cn (passeport accepté). Fermé le lundi hors jours fériés.',
            'ja': '無料実名予約は7日前の17:00（中国時間）に公式サイトで開始（パスポート対応）。月曜休館（祝日除く）。',
            'ru': 'Бесплатная именная бронь открывается за 7 дней в 17:00 (CST) на chnmuseum.cn по паспорту. Понедельник — выходной.',
            'es': 'Reserva nominal gratuita 7 días antes a las 17:00 CST en chnmuseum.cn con pasaporte. Cerrado los lunes salvo festivos.',
            'ko': '무료 실명 예약은 7일 전 17:00(중국시간) 공식 사이트에서 여권으로 신청합니다. 월요일 휴관(공휴일 제외).',
            'de': 'Kostenlose namentliche Reservierung 7 Tage vorab um 17:00 CST auf chnmuseum.cn (Reisepass akzeptiert). Montags geschlossen.',
        }),
        stops=(
            AudioGuideStop(
                stop_id='bj_nmc_01_ancient_bronze',
                pack_id='beijing.national-museum',
                place_id='pl_bj_guojia_bowuguan',
                order=1,
                is_preview=True,
                geofence_enabled=True,
                latitude=39.905374,
                longitude=116.401304,
                trigger_radius_meters=160.0,
                exit_hysteresis_meters=60.0,
                duration_seconds=175,
                titles=MappingProxyType({
                    'en': 'Ancient China Gallery: Bronze & Jade Foundations',
                    'zh': '古代中国序厅：玉礼与商周青铜重器',
                    'fr': 'Galerie Chine ancienne : fondations de bronze et de jade',
                    'ja': '古代中国展示室：玉器と商周青銅礼器の誕生',
                    'ru': 'Галерея Древнего Китая: нефрит и ритуальная бронза',
                    'es': 'Galería China Antigua: fundamentos de jade y bronce',
                    'ko': '고대중국 전시실: 옥기와 상·주 청동 예기',
                    'de': 'Galerie Altes China: Bronze- und Jade-Fundamente',
                }),
                summaries=MappingProxyType({
                    'en': 'How piece-mold bronze vessels like Houmuwu Ding encoded lineage, ritual, and state authority.',
                    'zh': '从后母戊鼎与四羊方尊看商周范铸工艺如何承载礼制与铭文记忆。',
                    'fr': 'Comment les bronzes moulés comme le tripode Houmuwu incarnaient rites et pouvoir royal.',
                    'ja': '后母戊鼎や四羊方尊など、古代青銅器に刻まれた礼制と鋳造技術を読み解きます。',
                    'ru': 'Как ритуальные бронзовые сосуды вроде треножника Хоумуу передавали власть и летопись.',
                    'es': 'Cómo los bronces ceremoniales como el caldero Houmuwu expresaban linaje y autoridad estatal.',
                    'ko': '후모무정 등 상·주 청동 예기가 어떻게 의례와 왕권을 담았는지 살펴봅니다.',
                    'de': 'Wie Ritualbronzen wie der Houmuwu-Dreifuß Ahnenkult, Schrift und Herrschaft verbanden.',
                }),
                scripts=MappingProxyType({
                    'en': (
                        'Head straight down to the underground Ancient China exhibition, which arranges artifacts strictly along a chronological arc. '
                        'In the Shang and Zhou halls, stand beside the colossal Houmuwu rectangular bronze ding—cast over 3,000 years ago using multi-section clay molds. '
                        'Rather than everyday cookware, heavy ritual bronzes and inscribed tripods functioned as enduring legal and ancestral documents of early Chinese states.'
                    ),
                    'zh': (
                        '走进地下一层“古代中国”基本陈列，展线依照历史纪年清晰铺展，最适合海外访客系统读懂中华文明脉络。'
                        '在商周展区驻足于重达八百余公斤的后母戊鼎前：三千多年前工匠采用多块陶范分铸合铸，才成就这件雄浑巨器。'
                        '这些厚重青铜礼器并非日常炊具，其上铸刻的铭文正是早期王朝记录宗族血脉、册命与盟约的立体史书。'
                    ),
                    'fr': (
                        'Descendez directement vers l’exposition permanente Chine ancienne, organisée selon une chronologie limpide. '
                        'Dans les salles Shang et Zhou, arrêtez-vous devant le monumental tripode en bronze Houmuwu, fondu il y a plus de trois mille ans grâce à des moules en argile assemblés. '
                        'Loin d’être des ustensiles ordinaires, ces bronzes lourds et leurs inscriptions gravées faisaient office d’archives rituelles et politiques des premiers États chinois.'
                    ),
                    'ja': (
                        '地下1階の常設展「古代中国」は時代順に構成されており、中国史の大きな流れを掴むのに最適です。'
                        '商・周の展示室では、3000年以上前に複数の土型を組み合わせて鋳造された巨大な青銅器「后母戊鼎」に注目してください。'
                        '重厚な青銅礼器は日常の鍋ではなく、内側に刻まれた銘文とともに王朝の正統性と祭祀を伝える歴史資料でした。'
                    ),
                    'ru': (
                        'Спуститесь прямо в постоянную экспозицию «Древний Китай», выстроенную в строгом хронологическом порядке. '
                        'В залах эпох Шан и Чжоу остановитесь у массивного бронзового треножника Хоумуу, отлитого более трёх тысяч лет назад в составных глиняных формах. '
                        'Тяжёлые ритуальные сосуды служили не бытовой утварью, а монументальными летописями власти, обрядов и родовой памяти.'
                    ),
                    'es': (
                        'Baja directamente a la exposición permanente China Antigua, ordenada en un recorrido cronológico muy claro. '
                        'En las salas Shang y Zhou, contempla el colosal caldero de bronce Houmuwu, fundido hace más de tres mil años mediante moldes de arcilla por secciones. '
                        'Más que utensilios cotidianos, estos bronces rituales y sus inscripciones actuaban como documentos perdurables de linaje y autoridad.'
                    ),
                    'ko': (
                        '지하 1층 상설전 ‘고대중국’은 시대순으로 명쾌하게 배치되어 중국 역사의 흐름을 한눈에 익히기 좋습니다. '
                        '상·주 시대 전시실에서는 3천 년 전 분할 토범 주조 기술로 완성된 거대한 청동 솥 후모무정 앞에 서 보세요. '
                        '묵직한 청동 예기와 내부 명문은 일상 조리 도구가 아니라 초기 왕조의 권위와 제례 기록을 남긴 역사서였습니다.'
                    ),
                    'de': (
                        'Geh direkt hinunter in die Dauerausstellung Altes China, die streng chronologisch durch die Dynastien führt. '
                        'In den Shang- und Zhou-Sälen steht der gewaltige Bronze-Dreifuß Houmuwu, vor über 3.000 Jahren in mehrteiligen Tonformen gegossen. '
                        'Diese schweren Ritualgefäße und ihre Inschriften waren kein Kochgeschirr, sondern dauerhafte Staats- und Ahnenurkunden früher Reiche.'
                    ),
                }),
            ),
            AudioGuideStop(
                stop_id='bj_nmc_02_silk_porcelain',
                pack_id='beijing.national-museum',
                place_id='pl_bj_guojia_bowuguan',
                order=2,
                is_preview=False,
                geofence_enabled=False,
                latitude=39.905374,
                longitude=116.401304,
                trigger_radius_meters=160.0,
                exit_hysteresis_meters=60.0,
                duration_seconds=180,
                titles=MappingProxyType({
                    'en': 'Silk Road Cosmopolitanism & Dynastic Porcelain',
                    'zh': '汉唐丝路交流与宋明官窑瓷艺',
                    'fr': 'Cosmopolitisme de la Route de la soie et porcelaines impériales',
                    'ja': '漢唐シルクロードの国際交流と宋明の陶磁芸術',
                    'ru': 'Космополитизм Шёлкового пути и династический фарфор',
                    'es': 'Cosmopolitismo de la Ruta de la Seda y porcelana dinástica',
                    'ko': '한·당 실크로드 교류와 송·명 황실 도자기',
                    'de': 'Seidenstraßen-Kosmopolitismus und kaiserliches Porzellan',
                }),
                summaries=MappingProxyType({
                    'en': 'Spot Central Asian motifs on Tang tri-color camels and cobalt blue pigment from Persia on Ming vases.',
                    'zh': '在唐三彩驼队与青花瓷器间看见欧亚商道与美学交融。',
                    'fr': 'Repérez les musiciens d’Asie centrale sur les chameaux Tang et le bleu de cobalt sur la porcelaine Ming.',
                    'ja': '唐三彩のラクダ楽団や青花磁器のコバルト顔料に息づくユーラシア交流を見つめます。',
                    'ru': 'Рассмотрите среднеазиатских музыкантов на верблюдах Тан и кобальтовую роспись фарфора Мин.',
                    'es': 'Observa músicos de Asia Central en camellos Tang y el azul cobalto en las porcelanas Ming.',
                    'ko': '당삼채 낙타 악단과 명대 청화백자에 스며든 동서 문명 교류를 읽어 봅니다.',
                    'de': 'Entdecke zentralasiatische Musiker auf Tang-Kamelen und Kobaltblau auf Ming-Porzellan.',
                }),
                scripts=MappingProxyType({
                    'en': (
                        'As you move from the Han into the Tang and Song galleries, watch how objects open outward toward Eurasia. '
                        'Glazed Tang tri-color camels carry Central Asian musicians and silk bundles, capturing an era when overland caravans linked Chang’an with Samarkand and Baghdad. '
                        'By the Ming and Qing halls, delicate blue-and-white porcelain blends fine Jingdezhen kaolin clay with imported cobalt pigment, turning Chinese ceramics into a global visual language.'
                    ),
                    'zh': (
                        '顺着展厅从两汉步入盛唐与宋元明清，你会清晰看见器物气质向欧亚大陆敞开。'
                        '釉色明丽的唐三彩载乐骆驼定格了西域乐师与丝绸商队的身影，映照出长安通往中亚与西亚的繁盛交流。'
                        '行至明清展区，景德镇高岭土坯体遇上远道而来的钴料绘就青花瓷，令中国陶瓷成为跨越海洋的世界美学语言。'
                    ),
                    'fr': (
                        'En passant des salles Han aux galeries Tang et Song, observez l’ouverture vers l’Eurasie. '
                        'Les chameaux Tang en céramique sancai portent des musiciens d’Asie centrale et des ballots de soie, témoignant des caravanes reliant Chang’an à Samarcande. '
                        'Plus loin, les porcelaines bleu et blanc Ming marient le kaolin de Jingdezhen au cobalt importé, forgeant un langage esthétique mondial.'
                    ),
                    'ja': (
                        '漢から唐・宋の展示室へ進むと、器物にユーラシア世界との活発な交流が色濃く表れます。'
                        '鮮やかな唐三彩のラクダに乗る楽隊像は、長安と中央アジアを結んだ隊商の賑わいを生き生きと伝えます。'
                        '明・清のコーナーでは、景徳鎮の白磁と西方由来のコバルト顔料が融合した青花磁器が、世界へ広がった美意識を物語ります。'
                    ),
                    'ru': (
                        'Переходя из залов Хань к эпохам Тан и Сун, вы увидите, как искусство раскрывается навстречу всей Евразии. '
                        'Глазурованные верблюды саньцай эпохи Тан везут музыкантов из Центральной Азии и тюки шёлка — живой отпечаток караванной эпохи. '
                        'А в залах Мин и Цин бело-синий фарфор соединяет каолин Цзиндэчжэня с привозным кобальтом, став общим языком искусства по всему миру.'
                    ),
                    'es': (
                        'Al avanzar de las salas Han a las galerías Tang y Song, observa cómo las piezas se abren hacia Eurasia. '
                        'Los camellos Tang vidriados en tres colores llevan músicos de Asia Central y fardos de seda, reflejando el auge de las caravanas hacia Samarcanda. '
                        'En las salas Ming y Qing, la porcelana azul y blanca une el caolín de Jingdezhen con pigmento cobalto importado en un lenguaje estético universal.'
                    ),
                    'ko': (
                        '한나라에서 당·송 전시실로 이동하면 유물 속에 유라시아 대륙과의 활발한 교류가 선명하게 드러납니다. '
                        '화려한 당삼채 낙타 위 서역 악사들은 장안과 중앙아시아를 잇던 대상들의 활기를 생생히 전합니다. '
                        '명·청 전시실의 청화백자는 징더전의 고령토와 서역에서 전해진 코발트 안료가 만나 세계인의 미적 언어로 자리 잡았습니다.'
                    ),
                    'de': (
                        'Beim Übergang von den Han- in die Tang- und Song-Säle öffnet sich die Formenwelt sichtbar nach Eurasien. '
                        'Dreifarbig glasierte Tang-Kamele tragen zentralasiatische Musiker und Seidenballen — ein lebendiges Echo der Karawanen nach Samarkand. '
                        'In den Ming- und Qing-Sälen verbindet Blau-Weiß-Porzellan feines Kaolin aus Jingdezhen mit importiertem Kobalt zu einer weltweiten Kunstsprache.'
                    ),
                }),
            ),
        ),
    ),
    # 3. Beijing — Summer Palace & Long Corridor
    AudioGuidePack(
        pack_id='beijing.summer-palace',
        booking_rule_id='beijing.summer-palace',
        place_id='pl_bj_yiheyuan',
        city='beijing',
        city_adcode='110000',
        city_names=_CITY_NAMES_BEIJING,
        titles=MappingProxyType({
            'en': 'Summer Palace & Long Corridor Garden Walk',
            'zh': '颐和园山水与长廊彩画语音导览',
            'fr': 'Balade audio du Palais d’Été et du Long Corridor',
            'ja': '頤和園・昆明湖と長廊の庭園音声ガイド',
            'ru': 'Аудиопрогулка по Летнему дворцу и Длинному коридору',
            'es': 'Audioguía del Palacio de Verano y el Gran Corredor',
            'ko': '이화원 쿤밍호와 장랑 정원 음성 가이드',
            'de': 'Audioguide: Sommerpalast und Langer Wandelgang',
        }),
        subtitles=MappingProxyType({
            'en': 'Borrowed mountain scenery, Kunming Lake hydraulics, and 728 meters of painted beams',
            'zh': '赏借景西山、昆明湖水利布局与七百余米苏式彩画长廊',
            'fr': 'Paysage emprunté des collines de l’Ouest, lac Kunming et 728 mètres de poutres peintes',
            'ja': '西山の借景、昆明湖の造園構造、全長728mの彩画長廊を歩く',
            'ru': 'Заимствованный пейзаж Западных гор, озеро Куньмин и 728 метров расписных балок',
            'es': 'Paisaje prestado de las Colinas del Oeste, lago Kunming y 728 metros de vigas pintadas',
            'ko': '서산 차경 미학, 쿤밍호 수경 배치, 728m 채화 장랑 산책',
            'de': 'Geliehene Bergkulisse, Kunming-See und 728 Meter bemalte Holzbalken',
        }),
        venue_names=MappingProxyType({
            'en': 'Summer Palace',
            'zh': '颐和园',
            'fr': 'Palais d’Été',
            'ja': '頤和園',
            'ru': 'Летний дворец Ихэюань',
            'es': 'Palacio de Verano',
            'ko': '이화원',
            'de': 'Sommerpalast',
        }),
        official_ticket_url='https://www.bjgyol.com.cn/',
        official_channel_names=MappingProxyType({
            'en': 'Beijing Municipal Parks Official Platform (bjgyol.com.cn)',
            'zh': '北京公园官方平台「畅游公园」',
            'fr': 'Plateforme officielle des parcs de Pékin (bjgyol.com.cn)',
            'ja': '北京市公園公式予約「暢遊公園」(bjgyol.com.cn)',
            'ru': 'Официальная платформа парков Пекина (bjgyol.com.cn)',
            'es': 'Plataforma oficial de parques de Pekín (bjgyol.com.cn)',
            'ko': '베이징 시립공원 공식 예매 (bjgyol.com.cn)',
            'de': 'Offizielle Plattform Pekinger Parks (bjgyol.com.cn)',
        }),
        official_booking_notes=MappingProxyType({
            'en': 'Book park or combo tickets 1–7 days ahead (21:00 CST drop) on bjgyol.com.cn with passport. Inner garden halls close Mondays except holidays. Audio guide excludes tickets.',
            'zh': '可提前 1–7 天（每日 21:00 放票）在官方平台凭护照预约大门票或联票；园中园逢周一闭馆（法定节假日除外）。本导览不含门票。',
            'fr': 'Réservez 1 à 7 jours avant (21 h CST) sur bjgyol.com.cn avec passeport. Pavillons intérieurs fermés le lundi hors jours fériés. Billet non inclus.',
            'ja': '1〜7日前（毎日21:00販売）に公式予約サイトでパスポート購入可能。園内一部施設は月曜休館。入場券は含まれません。',
            'ru': 'Билеты бронируются за 1–7 дней (в 21:00 CST) на bjgyol.com.cn по паспорту. Внутренние павильоны закрыты по понедельникам.',
            'es': 'Reserva entradas 1–7 días antes (21:00 CST) en bjgyol.com.cn con pasaporte. Pabellones internos cerrados los lunes salvo festivos.',
            'ko': '1~7일 전(매일 21:00) 공식 플랫폼에서 여권으로 예매하세요. 원중원 내부 전각은 월요일 휴관(공휴일 제외). 입장권 별도.',
            'de': 'Tickets 1–7 Tage vorab (21:00 CST) auf bjgyol.com.cn mit Pass buchen. Innere Hallen montags außer an Feiertagen geschlossen.',
        }),
        stops=(
            AudioGuideStop(
                stop_id='bj_yiheyuan_01_kunming_lake',
                pack_id='beijing.summer-palace',
                place_id='pl_bj_yiheyuan',
                order=1,
                is_preview=True,
                geofence_enabled=True,
                latitude=39.999617,
                longitude=116.275179,
                trigger_radius_meters=200.0,
                exit_hysteresis_meters=60.0,
                duration_seconds=160,
                titles=MappingProxyType({
                    'en': 'East Palace Gate & Kunming Lake Borrowed Scenery',
                    'zh': '东宫门入园与昆明湖借景造园',
                    'fr': 'Porte Est et paysage emprunté du lac Kunming',
                    'ja': '東宮門と昆明湖の「借景」デザイン',
                    'ru': 'Восточные ворота и «заимствованный пейзаж» озера Куньмин',
                    'es': 'Puerta Este y paisaje prestado del lago Kunming',
                    'ko': '동궁문 입구와 쿤밍호 차경 조경',
                    'de': 'Ostpalasttor und geliehene Landschaft am Kunming-See',
                }),
                summaries=MappingProxyType({
                    'en': 'How Qing designers brought Hangzhou’s West Lake poetry to Beijing’s western water reservoir.',
                    'zh': '清代造园师如何把江南西湖长堤与玉泉山远塔收入京西山水画卷。',
                    'fr': 'Comment les jardiniers Qing ont recréé l’esprit du lac de l’Ouest au pied des collines de l’Ouest.',
                    'ja': '杭州・西湖の情景を北京西郊の貯水池へと昇華させた清代造園の妙。',
                    'ru': 'Как мастера эпохи Цин перенесли поэтику ханчжоуского озера Сиху в Пекин.',
                    'es': 'Cómo los diseñadores Qing trajeron la estética del Lago del Oeste de Hangzhou a Pekín.',
                    'ko': '청대 조경가들이 항저우 서호의 운치를 베이징 서쪽 호수로 옮겨 놓은 비밀.',
                    'de': 'Wie Qing-Gartenmeister die Poetik von Hangzhous Westsee nach Peking holten.',
                }),
                scripts=MappingProxyType({
                    'en': (
                        'Enter through East Palace Gate and walk west until the vast surface of Kunming Lake suddenly opens before you. '
                        'Modeled after Hangzhou’s West Lake, the lake occupies three quarters of the imperial garden and originally regulated Beijing’s vital western water supply. '
                        'Notice the classical technique of borrowed scenery: the distant Jade Spring Pagoda and Western Hills beyond the garden wall frame the horizon as if painted onto the same scroll.'
                    ),
                    'zh': (
                        '从东宫门步入仁寿殿院落，绕过殿宇向西而行，豁然开朗的昆明湖水面便铺陈在眼前。'
                        '整座园林四分之三为水面，乾隆时期仿照杭州西湖修筑西堤与石桥，同时兼具调蓄京城西部水源的实用功能。'
                        '向西南远眺，园外玉泉山古塔与西山叠翠被巧妙纳入视线之中，这正是中国古典园林最见功力的“借景”手法。'
                    ),
                    'fr': (
                        'Entrez par la porte du Palais de l’Est et marchez vers l’ouest jusqu’à l’ouverture soudaine du vaste lac Kunming. '
                        'Inspiré du lac de l’Ouest à Hangzhou, ce plan d’eau couvre les trois quarts du domaine tout en ayant jadis régulé l’approvisionnement hydrique de Pékin. '
                        'Admirez l’art du « paysage emprunté » : la pagode de la Source de Jade et les collines de l’Ouest au loin prolongent le jardin au-delà de ses murs.'
                    ),
                    'ja': (
                        '東宮門から仁寿殿を抜け西へ歩くと、視界いっぱいに広大な昆明湖が開けます。'
                        '敷地の約4分の3を占めるこの湖は杭州・西湖を模して造られ、北京西部の水利調整という実用面も担っていました。'
                        '園外の玉泉山の塔や西山の稜線をそのまま庭園の背景に取り込む、中国庭園の伝統技法「借景」をぜひ味わってください。'
                    ),
                    'ru': (
                        'Войдите через Восточные дворцовые ворота и пройдите на запад, пока перед вами внезапно не раскроется гладь озера Куньмин. '
                        'Созданное по образцу ханчжоуского озера Сиху, оно занимает три четверти парка и исторически служило водохранилищем Пекина. '
                        'Обратите внимание на приём «заимствованного пейзажа»: далёкая пагода на Нефритовом холме и Западные горы за стеной кажутся частью единого свитка.'
                    ),
                    'es': (
                        'Entra por la Puerta del Palacio Este y camina hacia el oeste hasta que se abra ante ti la inmensa superficie del lago Kunming. '
                        'Inspirado en el Lago del Oeste de Hangzhou, ocupa tres cuartas partes del jardín imperial y además regulaba el agua de Pekín. '
                        'Aprecia la técnica del paisaje prestado: la pagoda lejana y las Colinas del Oeste se integran al fondo como si pertenecieran al propio parque.'
                    ),
                    'ko': (
                        '동궁문을 지나 서쪽으로 걸어 나오면 드넓은 쿤밍호 수면이 눈앞에 시원하게 펼쳐집니다. '
                        '항저우 서호를 본떠 조성된 이 호수는 정원 면적의 4분의 3을 차지하며 베이징 서쪽 수자원을 조절하는 역할도 맡았습니다. '
                        '담장 너머 옥천산 탑과 서산 능선을 정원 풍경 속으로 끌어들이는 전통 ‘차경’ 기법을 눈여겨보세요.'
                    ),
                    'de': (
                        'Tritt durch das Ostpalasttor ein und gehe westwärts, bis sich die weite Fläche des Kunming-Sees plötzlich vor dir öffnet. '
                        'Nach dem Vorbild von Hangzhous Westsee angelegt, nimmt das Wasser drei Viertel des Parks ein und diente einst auch als Wasserreservoir Pekings. '
                        'Achte auf die klassische Kunst der geliehenen Landschaft: Die ferne Pagode und die Westberge hinter der Mauer verschmelzen optisch mit dem Garten.'
                    ),
                }),
            ),
            AudioGuideStop(
                stop_id='bj_yiheyuan_02_long_corridor',
                pack_id='beijing.summer-palace',
                place_id='pl_bj_yiheyuan',
                order=2,
                is_preview=False,
                geofence_enabled=False,
                latitude=39.999617,
                longitude=116.275179,
                trigger_radius_meters=200.0,
                exit_hysteresis_meters=60.0,
                duration_seconds=175,
                titles=MappingProxyType({
                    'en': 'The Long Corridor & Tower of Buddhist Incense',
                    'zh': '长廊彩画长卷与万寿山佛香阁',
                    'fr': 'Le Long Corridor et la Tour de l’Encens bouddhique',
                    'ja': '長廊の彩画ギャラリーと万寿山・仏香閣',
                    'ru': 'Длинный коридор и Башня благовоний Будды',
                    'es': 'El Gran Corredor y la Torre de la Fragancia de Buda',
                    'ko': '장랑 채화 회랑과 만수산 불향각',
                    'de': 'Der Lange Wandelgang und der Turm des Buddha-Weihrauchs',
                }),
                summaries=MappingProxyType({
                    'en': 'Walk beneath thousands of Suzhou-style paintings narrating classics, flowers, and landscapes.',
                    'zh': '漫步 728 米彩画画廊，仰望万寿山南坡层叠而上的佛香阁中轴。',
                    'fr': 'Marchez sous des milliers de peintures de style Suzhou au pied de la colline de la Longévité.',
                    'ja': '古典物語や花鳥画が並ぶ728mの回廊を歩き、万寿山にそびえる仏香閣を見上げます。',
                    'ru': 'Пройдите под тысячами сучжоуских росписей у подножия холма Долголетия.',
                    'es': 'Camina bajo miles de pinturas al estilo de Suzhou al pie de la Colina de la Longevidad.',
                    'ko': '고전 서사와 산수화가 그려진 728m 장랑을 걸으며 만수산 불향각을 올려다봅니다.',
                    'de': 'Spaziere unter tausenden Malereien im Suzhou-Stil am Fuß des Hügels der Langlebigkeit.',
                }),
                scripts=MappingProxyType({
                    'en': (
                        'Stretching 728 meters along the northern shoreline of Kunming Lake, the Long Corridor shelters visitors from summer sun and autumn rain while framing ever-changing views of water and hill. '
                        'Look overhead at the beams: over 14,000 Suzhou-style polychrome vignettes depict scenes from Journey to the West, Romance of the Three Kingdoms, and Jiangnan gardens. '
                        'Midway along the gallery, look straight up Longevity Hill to the octagonal Tower of Buddhist Incense—the vertical crown that unifies the entire lakeside composition.'
                    ),
                    'zh': (
                        '蜿蜒于昆明湖北岸的长廊全长 728 米，既能在盛夏遮荫、秋雨避湿，又将湖光山色切割成移步换景的天然画框。'
                        '抬头细看每一道梁枋，一万四千余幅苏式彩画绘满《西游记》《三国演义》典故与江南山水花鸟，宛如一部悬浮头顶的露天绘本。'
                        '行至排云门中段仰望万寿山半坡，八面三层四重檐的佛香阁拔地而起，成为统领全园山水构图的视觉巅峰。'
                    ),
                    'fr': (
                        'Long de 728 mètres le long de la rive nord du lac Kunming, le Long Corridor protège du soleil et de la pluie tout en cadrant le paysage à chaque pas. '
                        'Levez la tête vers les poutres : plus de 14 000 scènes peintes dans le style de Suzhou illustrent La Pérégrination vers l’Ouest, Les Trois Royaumes et des jardins du Sud. '
                        'À mi-parcours, la tour octogonale de l’Encens bouddhique couronne la colline de la Longévité et unifie toute la perspective.'
                    ),
                    'ja': (
                        '昆明湖の北岸に沿って全長728メートル続く長廊は、日差しや雨を避けながら歩くたびに変わる湖畔の風景を切り取ります。'
                        '頭上の梁には1万4千点以上の蘇州式彩画が描かれ、『西遊記』や『三国志』の名場面、江南の花鳥風月が連なります。'
                        '中ほどから万寿山を見上げれば、八角形の仏香閣が庭園全体の視線を一つにまとめる象徴としてそびえています。'
                    ),
                    'ru': (
                        'Длинный коридор протяжённостью 728 метров тянется вдоль северного берега озера Куньмин, укрывая от солнца и дождя и с каждым шагом меняя ракурс на воду. '
                        'Поднимите взгляд к балкам: более четырнадцати тысяч полихромных росписей в стиле Сучжоу иллюстрируют «Путешествие на Запад», «Троецарствие» и пейзажи юга. '
                        'В центре маршрута над холмом Долголетия возвышается восьмигранная Башня благовоний Будды — высотная доминанта всего ансамбля.'
                    ),
                    'es': (
                        'Con 728 metros a lo largo de la orilla norte del lago Kunming, el Gran Corredor protege del sol y la lluvia mientras enmarca vistas cambiantes del agua. '
                        'Mira hacia las vigas: más de 14.000 pinturas policromadas al estilo de Suzhou narran Viaje al Oeste, El Romance de los Tres Reinos y flores del sur. '
                        'A mitad de camino, alza la vista hacia la Colina de la Longevidad: la torre octogonal de la Fragancia de Buda corona y unifica todo el conjunto.'
                    ),
                    'ko': (
                        '쿤밍호 북쪽 기슭을 따라 728m 이어지는 장랑은 여름 햇볕과 비를 막아 주면서 걸음마다 달라지는 호수 풍경을 액자처럼 담아냅니다. '
                        '머리 위 들보를 올려다보면 서유기, 삼국지, 강남의 산수와 화조를 그린 1만 4천여 점의 소주식 채화가 펼쳐집니다. '
                        '회랑 중간에서 만수산을 올려다보면 팔각형 불향각이 호수와 산의 구도를 하나로 묶는 정점으로 솟아 있습니다.'
                    ),
                    'de': (
                        'Über 728 Meter zieht sich der Lange Wandelgang am Nordufer des Kunming-Sees entlang, spendet Schatten und rahmt bei jedem Schritt neue Seeblicke ein. '
                        'Auf den Deckenbalken erzählen über 14.000 Malereien im Suzhou-Stil Szenen aus der Reise nach Westen, den Drei Reichen und südchinesischen Gärten. '
                        'Auf halbem Weg krönt der achteckige Turm des Buddha-Weihrauchs den Hügel der Langlebigkeit als Mittelpunkt der gesamten Anlage.'
                    ),
                }),
            ),
        ),
    ),
    # 4. Shanghai — Shanghai Museum (East & People's Square dual verified geofences)
    AudioGuidePack(
        pack_id='shanghai.museum',
        booking_rule_id='shanghai.museum-east',
        place_id='pl_sh_shangbo_dongguan',
        city='shanghai',
        city_adcode='310000',
        city_names=_CITY_NAMES_SHANGHAI,
        titles=MappingProxyType({
            'en': "Shanghai Museum Dual-Campus Audio Guide (East & People's Square)",
            'zh': '上海博物馆双馆语音导览（东馆与人民广场馆）',
            'fr': 'Audioguide double site du Musée de Shanghai (Est & Place du Peuple)',
            'ja': '上海博物館 2館めぐり音声ガイド（東館・人民広場館）',
            'ru': 'Аудиогид по двум корпусам Шанхайского музея (Восток и Народная площадь)',
            'es': 'Audioguía de las dos sedes del Museo de Shanghái (Este y Plaza del Pueblo)',
            'ko': '상하이 박물관 동관·인민광장관 음성 가이드',
            'de': 'Audioguide: Shanghai-Museum (Ost- & Volksplatz-Standort)',
        }),
        subtitles=MappingProxyType({
            'en': 'Explore world-class ancient bronzes in Pudong East and iconic ding architecture at People’s Square',
            'zh': '覆盖浦东东馆青铜雕塑常设精华与人民广场馆“天圆地方”地标建筑',
            'fr': 'Bronzes antiques à Pudong Est et architecture emblématique en forme de ding à la Place du Peuple',
            'ja': '浦東・東館の青銅器・彫刻ギャラリーと人民広場館「天円地方」建築を案内',
            'ru': 'Шедевры древней бронзы в Восточном корпусе и архитектура сосуда дин на Народной площади',
            'es': 'Bronces milenarios en Pudong Este y la emblemática arquitectura en la Plaza del Pueblo',
            'ko': '푸둥 동관의 청동기·조각 명품과 인민광장관 ‘천원지방’ 건축 이야기',
            'de': 'Antike Bronzen im Ost-Campus Pudong und die ikonische Architektur am Volksplatz',
        }),
        venue_names=MappingProxyType({
            'en': "Shanghai Museum (East & People's Square)",
            'zh': '上海博物馆（东馆 / 人民广场馆）',
            'fr': 'Musée de Shanghai (Est & Place du Peuple)',
            'ja': '上海博物館（東館・人民広場館）',
            'ru': 'Шанхайский музей (Восток / Народная площадь)',
            'es': 'Museo de Shanghái (Este y Plaza del Pueblo)',
            'ko': '상하이 박물관 (동관 / 인민광장관)',
            'de': 'Shanghai-Museum (Ost & Volksplatz)',
        }),
        official_ticket_url='https://reservation.shanghaimuseum.net/',
        official_channel_names=MappingProxyType({
            'en': 'Shanghai Museum Official Reservation Portal',
            'zh': '上海博物馆官方预约入口',
            'fr': 'Portail officiel de réservation du Musée de Shanghai',
            'ja': '上海博物館 公式予約ポータル',
            'ru': 'Официальный портал бронирования Шанхайского музея',
            'es': 'Portal oficial de reservas del Museo de Shanghái',
            'ko': '상하이 박물관 공식 예약 포털',
            'de': 'Offizielles Reservierungsportal Shanghai-Museum',
        }),
        official_booking_notes=MappingProxyType({
            'en': 'East Campus (closed Tuesdays) allows walk-in entry with original ID for regular galleries; People’s Square (closed Mondays) follows exhibition ticket notices on reservation.shanghaimuseum.net. Audio guide excludes tickets.',
            'zh': '东馆常设展常规周二闭馆、持有效证件入馆（探索宫/数字馆需预约）；人民广场馆常规周一闭馆，特展以官方公告为准。本语音导览不含门票。',
            'fr': 'Site Est fermé le mardi (entrée avec pièce d’identité pour les galeries permanentes) ; Place du Peuple fermé le lundi. Consultez reservation.shanghaimuseum.net. Billet non inclus.',
            'ja': '東館は火曜休館（常設展は本人確認書類で入場、一部特別エリアは要予約）、人民広場館は月曜休館。入場手配は公式窓口にて。',
            'ru': 'Восточный корпус закрыт по вторникам (вход по оригиналу действующего удостоверения личности, часть залов по записи), Народная площадь — по понедельникам. Билет отдельно.',
            'es': 'Sede Este cerrada los martes (acceso con documento de identidad oficial original para salas permanentes); Plaza del Pueblo cerrada los lunes. Consulta reservation.shanghaimuseum.net.',
            'ko': '동관은 화요일 휴관(상설전 유효한 신분증 원본 지참 입장, 일부 체험관 예약 필요), 인민광장관은 월요일 휴관입니다. 입장권은 공식 사이트를 확인하세요.',
            'de': 'Ost-Standort dienstags geschlossen (Ausweis/Reisepass mitbringen), Volksplatz montags geschlossen. Offizielle Hinweise unter reservation.shanghaimuseum.net.',
        }),
        stops=(
            AudioGuideStop(
                stop_id='sh_museum_01_east_bronzes',
                pack_id='shanghai.museum',
                place_id='pl_sh_shangbo_dongguan',
                order=1,
                is_preview=True,
                geofence_enabled=True,
                latitude=31.219913,
                longitude=121.538745,
                trigger_radius_meters=160.0,
                exit_hysteresis_meters=60.0,
                duration_seconds=170,
                titles=MappingProxyType({
                    'en': 'Shanghai Museum East: Ancient Bronzes & Sculpture',
                    'zh': '上博东馆：青铜馆与古代雕塑精华',
                    'fr': 'Musée de Shanghai Est : bronzes antiques et sculptures',
                    'ja': '上海博物館東館：古代青銅器と彫刻コレクション',
                    'ru': 'Восточный корпус: залы древней бронзы и скульптуры',
                    'es': 'Museo de Shanghái Este: bronces antiguos y escultura',
                    'ko': '상하이 박물관 동관: 고대 청동기·조각 명품관',
                    'de': 'Shanghai-Museum Ost: Antike Bronzen und Skulpturen',
                }),
                summaries=MappingProxyType({
                    'en': 'Trace Da Ke Ding’s 290-character Western Zhou inscription and luminous bronze casting mastery.',
                    'zh': '在浦东世纪大道新馆细赏大克鼎 290 字西周铭文与历代佛教石刻。',
                    'fr': 'Découvrez l’inscription de 290 caractères du tripode Da Ke et les sculptures anciennes à Pudong.',
                    'ja': '大克鼎に刻まれた290字の西周銘文と、東館の開放的な展示空間を味わいます。',
                    'ru': 'Изучите 290 иероглифов на треножнике Да Кэ и каменную скульптуру в новом корпусе Пудуна.',
                    'es': 'Explora los 290 caracteres inscritos en el caldero Da Ke y la escultura clásica en Pudong.',
                    'ko': '대극정에 새겨진 290자 서주 명문과 푸둥 동관의 조각 컬렉션을 감상합니다.',
                    'de': 'Entdecke die 290 Zeichen lange Inschrift des Da-Ke-Dreifußes und alte Skulpturen in Pudong.',
                }),
                scripts=MappingProxyType({
                    'en': (
                        'Welcome to Shanghai Museum East on Century Avenue in Pudong, designed as the flagship home for the museum’s renowned permanent collections of ancient Chinese art. '
                        'Start in the Bronze Gallery with the Western Zhou Da Ke Ding: inside its bowl runs a 290-character inscription recording land grants, honors, and ancestral devotion. '
                        'Unlike dimly lit vaults of the past, the East Campus pairs climate-controlled glass cases with daylight-filled sculpture halls so you can inspect stone carving chisel marks up close.'
                    ),
                    'zh': (
                        '欢迎来到浦东世纪大道旁的上海博物馆东馆，这里集中呈现上博久负盛名的中国古代艺术常设通史展陈。'
                        '首推一楼青铜馆的镇馆之宝“大克鼎”：鼎腹内壁铸有 290 字工整西周铭文，详述贵族受赏田土与缅怀祖德的礼制细节。'
                        '与传统封闭展厅不同，东馆将恒湿低反光展柜与自然采光雕塑空间巧妙结合，让你近距离欣赏古代金石铸造与雕刻刀法。'
                    ),
                    'fr': (
                        'Bienvenue au Musée de Shanghai Est, sur l’avenue du Siècle à Pudong, nouvel écrin des collections permanentes d’art chinois ancien. '
                        'Commencez dans la galerie des bronzes devant le grand tripode Da Ke des Zhou occidentaux, dont la paroi interne porte 290 caractères gravés relatant donations et hommages ancestraux. '
                        'Grâce aux vitrines antireflets et aux galeries de sculpture baignées de lumière naturelle, chaque détail de ciselure devient parfaitement lisible.'
                    ),
                    'ja': (
                        '浦東・世紀大道沿いに誕生した上海博物館東館へようこそ。ここは中国古代美術の常設コレクションを網羅する拠点です。'
                        'まず青銅館で西周時代の名宝「大克鼎」をご覧ください。内壁に鋳込まれた290文字の銘文が、当時の封土授与と祖先祭祀を克明に伝えます。'
                        '低反射ガラスと自然光を取り入れた彫刻展示室により、石仏や青銅文様の繊細な細工まで間近に鑑賞できます。'
                    ),
                    'ru': (
                        'Добро пожаловать в Восточный корпус Шанхайского музея на проспекте Века в Пудуне — главный дом постоянной коллекции древнего китайского искусства. '
                        'Начните в зале бронзы у западночжоуского треножника Да Кэ: на его внутренней стенке отлита надпись из 290 иероглифов о пожалованиях и почитании предков. '
                        'Антибликовые витрины и светлые залы скульптуры позволяют рассмотреть тончайшую резьбу и литьё на расстоянии вытянутой руки.'
                    ),
                    'es': (
                        'Bienvenido al Museo de Shanghái Este, en la Avenida del Siglo de Pudong, sede principal de las colecciones permanentes de arte antiguo chino. '
                        'Comienza en la galería de bronces ante el caldero Da Ke de la dinastía Zhou Occidental: su interior conserva 290 caracteres sobre tierras concedidas y memoria familiar. '
                        'Sus vitrinas antirreflejo y salas de escultura iluminadas con luz natural permiten observar de cerca cada trazo del cincel antiguo.'
                    ),
                    'ko': (
                        '푸둥 세기대로에 자리한 상하이 박물관 동관에 오신 것을 환영합니다. 이곳은 중국 고대 미술 상설 컬렉션의 핵심 공간입니다. '
                        '청동관에서 서주 시대의 보물 ‘대극정’부터 살펴보세요. 그릇 안쪽에 새겨진 290자의 정갈한 명문이 토지 하사와 조상 제례의 기록을 생생히 전합니다. '
                        '저반사 유리 진열장과 자연광이 스며드는 조각실 덕분에 세밀한 주조 문양과 조각 솜씨를 가까이서 감상할 수 있습니다.'
                    ),
                    'de': (
                        'Willkommen im Shanghai-Museum Ost an der Century Avenue in Pudong, der Hauptbühne für die weltberühmten Sammlungen alter chinesischer Kunst. '
                        'Beginne in der Bronzegalerie beim West-Zhou-Dreifuß Da Ke: Im Inneren berichten 290 gegossene Schriftzeichen von Landvergaben und Ahnenverehrung. '
                        'Entspiegelte Vitrinen und lichtdurchflutete Skulpturensäle lassen selbst feinste Meißelspuren aus nächster Nähe erkennen.'
                    ),
                }),
            ),
            AudioGuideStop(
                stop_id='sh_museum_02_peoples_square',
                pack_id='shanghai.museum',
                place_id='pl_sh_shangbo_renmin',
                order=2,
                is_preview=False,
                geofence_enabled=True,
                latitude=31.228231,
                longitude=121.475480,
                trigger_radius_meters=160.0,
                exit_hysteresis_meters=60.0,
                duration_seconds=155,
                titles=MappingProxyType({
                    'en': "People's Square Campus: Round Heaven, Square Earth",
                    'zh': '人民广场馆：“天圆地方”建筑与特展地标',
                    'fr': 'Site de la Place du Peuple : ciel rond et terre carrée',
                    'ja': '人民広場館：「天円地方」建築と国際特別展の舞台',
                    'ru': 'Корпус на Народной площади: круглое небо и квадратная земля',
                    'es': 'Sede Plaza del Pueblo: cielo redondo y tierra cuadrada',
                    'ko': '인민광장관: ‘천원지방’ 건축과 특별전 명소',
                    'de': 'Standort Volksplatz: Runder Himmel, quadratische Erde',
                }),
                summaries=MappingProxyType({
                    'en': 'Why the 1996 landmark echoes an ancient bronze tripod and anchors downtown Shanghai’s special exhibitions.',
                    'zh': '解读 1996 年落成的青铜鼎形现代地标及其“对话世界”国际大展定位。',
                    'fr': 'Pourquoi l’édifice de 1996 évoque un bronze ding et accueille les grandes expositions internationales.',
                    'ja': '古代青銅器「鼎」を模した建築意匠と、世界の文明をつなぐ特別展の役割を紹介。',
                    'ru': 'Как здание 1996 года повторяет форму бронзового сосуда дин и принимает мировые выставки.',
                    'es': 'Por qué el edificio de 1996 evoca un bronce ding y alberga grandes exposiciones internacionales.',
                    'ko': '청동 솥 ‘정’을 형상화한 1996년 건축미와 세계 문명 특별전의 무대를 소개합니다.',
                    'de': 'Wie der Bau von 1996 ein Bronzegefäß zitiert und internationale Sonderausstellungen beherbergt.',
                }),
                scripts=MappingProxyType({
                    'en': (
                        'Standing in the green heart of People’s Square, Shanghai Museum’s classic downtown building was conceived as a modern monument to Chinese cosmology: a circular dome over a square base, expressing “round heaven and square earth.” '
                        'From across the plaza, the arched roof handles echo the silhouette of an ancient bronze ding vessel. '
                        'With major permanent antiquities now showcased in Pudong East, this People’s Square landmark focuses on flagship global civilization exhibitions right beside Nanjing Road.'
                    ),
                    'zh': (
                        '矗立于人民广场绿荫核心的上海博物馆人民广场馆，建筑外观巧妙化用中国传统宇宙观“天圆地方”：方正基座之上托起圆形穹顶。'
                        '从广场远看，屋顶四道弧形拱耳宛如一座巍然屹立的古代青铜巨鼎。'
                        '随着常设通史展陈主阵地迁往浦东东馆，这座紧邻南京路的经典地标如今聚焦“对话世界”国际文明大展与专题艺术特展。'
                    ),
                    'fr': (
                        'Au cœur verdoyant de la Place du Peuple, le bâtiment historique du Musée de Shanghai traduit la cosmologie chinoise classique : un dôme circulaire posé sur une base carrée, image du « ciel rond et de la terre carrée ». '
                        'Depuis l’esplanade, les arches du toit rappellent les anses d’un antique récipient en bronze ding. '
                        'Alors que le site Est accueille les grandes galeries permanentes, ce repère central se consacre aux expositions internationales majeures.'
                    ),
                    'ja': (
                        '緑豊かな人民広場の中央に立つ上海博物館・人民広場館は、四角い基壇に円形の屋根を載せた中国古来の宇宙観「天円地方」を現代建築で表現しています。'
                        '広場から眺めると、屋上のアーチが古代青銅器「鼎（かなえ）」のシルエットを思わせます。'
                        '常設の中国古代美術は東館が主軸となり、南京路に近いこちらは世界文明をテーマとする大型特別展の舞台として親しまれています。'
                    ),
                    'ru': (
                        'В зелёном центре Народной площади классическое здание Шанхайского музея воплощает древнюю китайскую космологию: круглый купол на квадратном основании — образ «круглого неба и квадратной земли». '
                        'Издали арки на крыше напоминают ручки ритуального бронзового сосуда дин. '
                        'После открытия Восточного корпуса этот центральный музей рядом с Нанкинской улицей стал площадкой для крупных международных выставок.'
                    ),
                    'es': (
                        'En el corazón verde de la Plaza del Pueblo, el edificio clásico del Museo de Shanghái encarna la cosmología tradicional china: cúpula circular sobre base cuadrada, símbolo de «cielo redondo y tierra cuadrada». '
                        'Desde la plaza, los arcos del tejado evocan las asas de un antiguo caldero de bronce ding. '
                        'Con las grandes salas permanentes en Pudong Este, esta sede céntrica brilla ahora con exposiciones internacionales junto a Nanjing Road.'
                    ),
                    'ko': (
                        '인민광장 녹지 한가운데 자리한 상하이 박물관 인민광장관은 네모난 기단 위에 둥근 지붕을 얹어 ‘하늘은 둥글고 땅은 네모나다’는 천원지방의 우주관을 구현했습니다. '
                        '광장에서 바라보면 지붕의 아치 구조가 고대 청동 솥 ‘정’의 윤곽을 떠올리게 합니다. '
                        '주요 상설전은 푸둥 동관이 맡고, 난징루와 가까운 이곳은 세계 문명 대형 특별전의 중심 무대로 운영됩니다.'
                    ),
                    'de': (
                        'Im grünen Herzen des Volksplatzes übersetzt der klassische Bau des Shanghai-Museums traditionelle Kosmologie in moderne Architektur: eine runde Kuppel über quadratischem Sockel für „runder Himmel, quadratische Erde“. '
                        'Vom Platz aus erinnern die Dachbögen an die Henkel eines antiken Bronzegefäßes. '
                        'Während der Ost-Campus die großen Dauerausstellungen zeigt, widmet sich dieses Haus nahe der Nanjing Road hochkarätigen Sonderausstellungen.'
                    ),
                }),
            ),
        ),
    ),
    # 5. Xi'an — Emperor Qinshihuang's Mausoleum Site Museum (Terracotta Warriors)
    AudioGuidePack(
        pack_id='xian.qin-mausoleum-museum',
        booking_rule_id='xian.qin-mausoleum-museum',
        place_id='pl_xa_qinshihuang_diling',
        city='xian',
        city_adcode='610100',
        city_names=_CITY_NAMES_XIAN,
        titles=MappingProxyType({
            'en': 'Terracotta Warriors & Qin Mausoleum Audio Guide',
            'zh': '秦始皇兵马俑军阵与工匠语音导览',
            'fr': 'Audioguide de l’Armée de terre cuite et du mausolée Qin',
            'ja': '秦始皇帝陵・兵馬俑 軍陣と職人技の音声ガイド',
            'ru': 'Аудиогид по Терракотовой армии и мавзолею Цинь Шихуанди',
            'es': 'Audioguía de los Guerreros de Terracota y el Mausoleo Qin',
            'ko': '진시황 병마용 군진과 장인 공방 음성 가이드',
            'de': 'Audioguide: Terrakotta-Armee und Qin-Mausoleum',
        }),
        subtitles=MappingProxyType({
            'en': 'Decode Pit 1’s battle array, individualized faces, and Qin modular bronze workshops',
            'zh': '读懂一号坑东方军阵、千人千面陶塑与秦代标准化兵器作坊',
            'fr': 'Décryptez la formation de la fosse 1, les visages uniques et les ateliers modulaires des Qin',
            'ja': '1号坑の戦闘隊形、一人ひとり異なる表情、秦の標準化工房を読み解く',
            'ru': 'Боевой строй ямы №1, индивидуальные лица и стандартизированные мастерские Цинь',
            'es': 'Descifra la formación del foso 1, rostros únicos y talleres estandarizados Qin',
            'ko': '1호갱 전투 진형, 각기 다른 표정, 진나라 표준화 병기 공방 해설',
            'de': 'Gefechtsordnung in Grube 1, individuelle Gesichter und standardisierte Qin-Werkstätten',
        }),
        venue_names=MappingProxyType({
            'en': "Emperor Qinshihuang's Mausoleum Site Museum",
            'zh': '秦始皇帝陵博物院（兵马俑）',
            'fr': 'Armée de terre cuite (Musée du mausolée Qin)',
            'ja': '秦始皇帝陵博物院（兵馬俑）',
            'ru': 'Музей мавзолея Цинь Шихуанди (Терракотовая армия)',
            'es': 'Museo del Mausoleo del Emperador Qinshihuang (Guerreros de Terracota)',
            'ko': '진시황 병마용 박물관',
            'de': 'Terrakotta-Armee (Mausoleum des Kaisers Qin Shihuang)',
        }),
        official_ticket_url='https://www.bmy.com.cn/guide.html',
        official_channel_names=MappingProxyType({
            'en': "Emperor Qinshihuang's Mausoleum Site Museum Official Guide",
            'zh': '秦始皇帝陵博物院官网',
            'fr': 'Site officiel du Musée du mausolée de Qin Shi Huang',
            'ja': '秦始皇帝陵博物院 公式サイト',
            'ru': 'Официальный сайт музея Терракотовой армии',
            'es': 'Sitio oficial del Museo del Mausoleo Qin',
            'ko': '진시황제릉박물원 공식 사이트',
            'de': 'Offizielle Website Museum der Terrakotta-Armee',
        }),
        official_booking_notes=MappingProxyType({
            'en': 'Real-name booking required via official site bmy.com.cn or official WeChat with passport (daily cap 65,000). Check same-day hours at entrance. Audio guide excludes tickets.',
            'zh': '须通过秦始皇帝陵博物院官网或官方微信公众号凭护照实名预约（日限流 6.5 万人）。本语音导览不含门票，无第三方代理链。',
            'fr': 'Réservation nominative obligatoire sur bmy.com.cn ou WeChat officiel avec passeport (plafond 65 000 visiteurs/jour). Billet non inclus.',
            'ja': '公式サイトまたは公式WeChatでパスポート実名予約が必要です（1日上限6.5万人）。本音声ガイドに入場券は含まれません。',
            'ru': 'Обязательно именное бронирование по паспорту на bmy.com.cn (лимит 65 000 человек в день). Входной билет не включён.',
            'es': 'Reserva nominal obligatoria con pasaporte en bmy.com.cn o WeChat oficial (límite diario 65.000). La audioguía no incluye entrada.',
            'ko': '공식 사이트(bmy.com.cn) 또는 공식 위챗에서 여권 실명 예약이 필수입니다(일일 6.5만 명 제한). 입장권 별도.',
            'de': 'Namentliche Buchung mit Pass über bmy.com.cn oder offizielles WeChat erforderlich (Tageslimit 65.000). Eintrittskarte nicht enthalten.',
        }),
        stops=(
            AudioGuideStop(
                stop_id='xa_qin_01_pit1_vanguard',
                pack_id='xian.qin-mausoleum-museum',
                place_id='pl_xa_qinshihuang_diling',
                order=1,
                is_preview=True,
                geofence_enabled=True,
                latitude=34.386299,
                longitude=109.282057,
                trigger_radius_meters=200.0,
                exit_hysteresis_meters=60.0,
                duration_seconds=185,
                titles=MappingProxyType({
                    'en': 'Pit 1 Vanguard & East-Facing Qin Battle Order',
                    'zh': '一号坑东方先锋军阵与千人千面',
                    'fr': 'Avant-garde de la fosse 1 et ordre de bataille vers l’est',
                    'ja': '1号坑の前衛軍陣と東を向く秦軍の陣形',
                    'ru': 'Авангард ямы №1 и обращённый на восток строй Цинь',
                    'es': 'Vanguardia del foso 1 y orden de batalla hacia el este',
                    'ko': '1호갱 선봉 진형과 동쪽을 향한 진나라 군단',
                    'de': 'Vorhut in Grube 1 und ostwärts gerichtete Qin-Formation',
                }),
                summaries=MappingProxyType({
                    'en': 'Why thousands of life-size infantry face east and how armor plates reveal military rank.',
                    'zh': '为何数千真人比例陶俑面朝东方？看发髻、甲片与手势如何区分兵种军阶。',
                    'fr': 'Pourquoi l’infanterie grandeur nature fait face à l’est et comment l’armure révèle chaque grade.',
                    'ja': '等身大の兵士がすべて東を向く理由と、髪型・鎧・姿勢から読み解く階級差。',
                    'ru': 'Почему тысячи воинов в натуральную величину смотрят на восток и как доспехи выдают ранг.',
                    'es': 'Por qué miles de soldados miran al este y cómo las armaduras revelan el rango militar.',
                    'ko': '실물 크기 병마용이 동쪽을 향한 이유와 갑옷·상투로 읽는 계급 체계.',
                    'de': 'Warum tausende lebensgroße Krieger nach Osten blicken und Rüstungen den Rang verraten.',
                }),
                scripts=MappingProxyType({
                    'en': (
                        'As you step onto the viewing gallery of Pit 1, notice that the entire subterranean infantry regiment faces due east—toward the six rival kingdoms conquered by China’s First Emperor in 221 BCE. '
                        'Three rows of unarmored crossbowmen form a swift vanguard ahead of armored pikemen and horse-drawn chariots sheltered between rammed-earth corridors. '
                        'Zoom your gaze onto individual faces: modular clay bodies were hand-finished with distinct mustaches, topknots, ear shapes, and expressions so no two warriors look alike.'
                    ),
                    'zh': (
                        '踏入一号坑观景回廊，你会立即发现整支地下步兵主力整齐面朝正东——那正是公元前 221 年秦始皇统一天下的东方六国方向。'
                        '最前排三列轻装弩兵担当机动先锋，身后夯土隔墙之间整齐列阵着身披札甲的长矛步兵与战车方阵。'
                        '细看陶俑眉眼胡须与发髻：工匠在标准化模制躯干之上逐一手工精修面部神态，造就了两千多年前“千人千面”的震撼雕塑群像。'
                    ),
                    'fr': (
                        'En entrant sur la galerie de la fosse 1, remarquez que toute l’infanterie souterraine fait face à l’est, en direction des six royaumes rivaux unifiés par le Premier Empereur en 221 av. J.-C. '
                        'Trois rangées d’arbalétriers légers forment l’avant-garde devant les fantassins cuirassés et les chars répartis entre des murs de terre battue. '
                        'Observez chaque visage : sur des corps assemblés par modules, les artisans modelaient à la main moustaches, chignons et expressions uniques.'
                    ),
                    'ja': (
                        '1号坑の観覧デッキに立つと、地下に整列する数千の兵士が一斉に東を向いていることに気づきます。紀元前221年に始皇帝が統一した東方六国の方向です。'
                        '最前列の軽装弩兵が機動的な先鋒を担い、背後の版築壁の間には鎧をまとった歩兵と戦車隊が続きます。'
                        'パーツを組み合わせた体の上に、職人が髭や髪型、表情を手仕事で仕上げたため、同じ顔は二つとありません。'
                    ),
                    'ru': (
                        'Выйдя на смотровую галерею ямы №1, обратите внимание, что всё подземное войско обращено строго на восток — в сторону шести царств, объединённых Первым императором в 221 году до н. э. '
                        'Три шеренги лёгких арбалетчиков идут в авангарде перед тяжеловооружённой пехотой и колесницами в коридорах из утрамбованной земли. '
                        'Вглядитесь в лица: на собранных по модулям фигурах мастера вручную лепили усы, причёски и мимику, делая каждого воина неповторимым.'
                    ),
                    'es': (
                        'Al asomarte a la galería del foso 1, observa que todo el regimiento subterráneo mira hacia el este, hacia los seis reinos unificados por el Primer Emperador en el 221 a. C. '
                        'Tres filas de ballesteros sin armadura forman la vanguardia delante de la infantería acorazada y los carros alineados entre muros de tierra compactada. '
                        'Fíjate en los rostros: sobre cuerpos modulares, los artesanos moldeaban a mano bigotes, moños y expresiones para que ningún guerrero sea igual.'
                    ),
                    'ko': (
                        '1호갱 관람 회랑에 들어서면 수천 명의 지하 군단이 모두 정동쪽을 향하고 있음을 알 수 있습니다. 기원전 221년 진시황이 통일한 동쪽 여섯 나라 방향입니다. '
                        '맨 앞 세 줄의 경장 노병이 기동 선봉을 맡고, 그 뒤 판축 벽 사이로 갑옷 입은 보병과 전차 부대가 질서 정연하게 배치되었습니다. '
                        '표준 틀로 빚은 몸체에 장인들이 수염·상투·표정을 일일이 손으로 다듬어 똑같은 얼굴이 하나도 없습니다.'
                    ),
                    'de': (
                        'Beim Betreten der Galerie von Grube 1 fällt sofort auf, dass das gesamte unterirdische Heer streng nach Osten blickt — dorthin, wo der Erste Kaiser 221 v. Chr. die sechs Rivalenreiche vereinte. '
                        'Drei Reihen ungepanzerter Armbrustschützen bilden die schnelle Vorhut vor gepanzerter Infanterie und Streitwagen zwischen Stampflehmwänden. '
                        'Schau genau in die Gesichter: Auf modular gefertigten Körpern formten Handwerker Bärte, Haarknoten und Mimik einzeln von Hand.'
                    ),
                }),
            ),
            AudioGuideStop(
                stop_id='xa_qin_02_workshops_pigment',
                pack_id='xian.qin-mausoleum-museum',
                place_id='pl_xa_qinshihuang_diling',
                order=2,
                is_preview=False,
                geofence_enabled=False,
                latitude=34.386299,
                longitude=109.282057,
                trigger_radius_meters=200.0,
                exit_hysteresis_meters=60.0,
                duration_seconds=175,
                titles=MappingProxyType({
                    'en': 'Pits 2 & 3: Kneeling Archers, Color & Artisan Stamps',
                    'zh': '二三号坑：跪射俑、彩绘遗痕与物勒工名',
                    'fr': 'Fosses 2 et 3 : archers agenouillés, pigments et sceaux d’artisans',
                    'ja': '2・3号坑：跪射俑・鮮やかな彩色痕跡・職人の刻印',
                    'ru': 'Ямы №2 и №3: коленопреклонённые лучники, краски и клейма мастеров',
                    'es': 'Fosos 2 y 3: arqueros arrodillados, pigmentos y sellos de artesanos',
                    'ko': '2·3호갱: 궤사병, 채색 흔적과 장인 실명 각인',
                    'de': 'Gruben 2 & 3: Kniende Bogenschützen, Pigmente & Meisterstempel',
                }),
                summaries=MappingProxyType({
                    'en': 'Discover once-vivid mineral paints, purple lacquer chemistry, and Qin quality-control inscriptions.',
                    'zh': '走近保存最完整的绿面跪射俑，探寻秦代矿物彩绘与工匠责任刻名制度。',
                    'fr': 'Découvrez les pigments minéraux disparus et le système de contrôle qualité signé par chaque potier.',
                    'ja': 'かつて極彩色だった顔料の科学と、職人の名を刻む秦の品質管理制度を解説します。',
                    'ru': 'Узнайте о некогда ярких минеральных красках и системе именного контроля качества мастеров Цинь.',
                    'es': 'Descubre los pigmentos minerales perdidos y las firmas de control de calidad de los alfareros Qin.',
                    'ko': '본래 화려했던 광물 채색과 장인 이름을 새긴 진나라 품질 책임제를 살펴봅니다.',
                    'de': 'Entdecke einst leuchtende Mineralfarben und das gestempelte Qualitätswesen der Qin-Töpfer.',
                }),
                scripts=MappingProxyType({
                    'en': (
                        'Continue to Pit 2’s close-up glass cases to meet the celebrated Kneeling Archer—the most intact figure discovered, complete with intricate shoe-sole tread patterns. '
                        'Today the warriors appear earth-gray, yet every figure was once painted over raw lacquer in vivid vermilion, malachite green, and synthetic Han purple before rapid humidity loss curled the lacquer upon exposure. '
                        'Hidden beneath armor hems and arms, master potters stamped their own names—an early quality-control rule holding every workshop accountable to the imperial court.'
                    ),
                    'zh': (
                        '步入二号坑精品展柜，近距离端详出土时最为完好的跪射俑——甚至连他鞋底细密针脚纹路都清晰可见。'
                        '如今我们看到的陶俑多呈青灰色，但两千年前每一尊都曾以生漆打底、施以朱砂红、石绿与“中国紫”等明艳彩绘，只是出土后漆层失水卷曲才令色彩迅速褪去。'
                        '更令人惊叹的是，陶俑衣摆隐蔽处常刻有制陶工匠姓名，这是秦代“物勒工名”质量溯源制度的真实物证。'
                    ),
                    'fr': (
                        'Poursuivez vers les vitrines de la fosse 2 devant le célèbre archer agenouillé, la statue la mieux préservée, jusqu’aux coutures gravées sous sa semelle. '
                        'S’ils paraissent aujourd’hui gris terre, tous les guerriers étaient jadis peints sur laque en vermillon, vert malachite et pourpre synthétique avant que l’air sec n’écaille la couche picturale. '
                        'Sous les pans d’armure, les potiers gravaient leur nom : un système impérial de traçabilité rendant chaque atelier responsable de sa qualité.'
                    ),
                    'ja': (
                        '2号坑の展示ケースでは、ほぼ完全な姿で出土した「跪射俑」を間近に見ることができます。靴底の縫い目模様まで精巧に刻まれています。'
                        '現在は素焼きの色に見えますが、本来は漆の下地に朱色・緑・紫などの顔料で鮮やかに彩色されており、発掘直後の乾燥で漆層が剥がれ落ちました。'
                        '鎧の裾など目立たない場所には職人の名が刻まれ、秦王朝の厳格な品質責任制度「物勒工名」を物語っています。'
                    ),
                    'ru': (
                        'В витринах ямы №2 рассмотрите знаменитого коленопреклонённого лучника — самую сохранную статую, вплоть до узора протектора на подошве его обуви. '
                        'Сегодня воины выглядят серо-глиняными, но некогда каждый был покрыт лаком и расписан киноварью, малахитовой зеленью и древним синтетическим пурпуром. '
                        'В скрытых местах под доспехами гончары ставили именные клейма — ранняя система контроля качества, делавшая каждую мастерскую лично ответственной.'
                    ),
                    'es': (
                        'Avanza a las vitrinas del foso 2 para ver al célebre arquero arrodillado, la figura mejor conservada, incluso con las puntadas talladas en la suela. '
                        'Aunque hoy parecen de barro gris, todos estuvieron pintados sobre laca con bermellón, verde malaquita y púrpura mineral antes de desprenderse al secarse el aire. '
                        'Bajo los bordes de la armadura, cada alfarero estampaba su nombre como estricto control de calidad imperial.'
                    ),
                    'ko': (
                        '2호갱 단독 진열장에서는 신발 밑창의 바느질 무늬까지 온전히 남은 유명한 궤사병을 가까이서 볼 수 있습니다. '
                        '지금은 흙빛으로 보이지만 본래는 옻칠 바탕 위에 주홍·공작석 녹색·보라색 광물 안료로 화려하게 채색되어 있었고, 발굴 직후 건조로 칠이 벗겨졌습니다. '
                        '갑옷 자락 안쪽에는 도공의 이름이 새겨져 있어, 제작 책임을 끝까지 묻던 진나라의 품질 관리 제도를 생생히 증명합니다.'
                    ),
                    'de': (
                        'In den Vitrinen von Grube 2 begegnest du dem berühmten Knienden Bogenschützen — der am vollständigsten erhaltenen Figur bis hin zum Sohlenprofil. '
                        'Heute erscheinen die Krieger tonfarben, doch einst leuchteten sie auf Lackschichten in Zinnoberrot, Malachitgrün und synthetischem Purpur, bevor trockene Luft den Lack ablöste. '
                        'Versteckt unter Rüstungssäumen stempelten Töpfermeister ihre Namen als frühes kaiserliches Qualitäts- und Haftungssystem.'
                    ),
                }),
            ),
        ),
    ),
    # 6. Xi'an — Shaanxi History Museum
    AudioGuidePack(
        pack_id='xian.shaanxi-history-museum',
        booking_rule_id='xian.shaanxi-history-museum',
        place_id='pl_xa_shaanxi_lishi_bowuguan',
        city='xian',
        city_adcode='610100',
        city_names=_CITY_NAMES_XIAN,
        titles=MappingProxyType({
            'en': 'Shaanxi History Museum: Thirteen Dynasties Audio Guide',
            'zh': '陕西历史博物馆：周秦汉唐十三朝语音导览',
            'fr': 'Musée d’histoire du Shaanxi : audioguide des treize dynasties',
            'ja': '陝西歴史博物館：周・秦・漢・唐 十三王朝の音声ガイド',
            'ru': 'Исторический музей Шэньси: аудиогид по тринадцати династиям',
            'es': 'Museo de Historia de Shaanxi: audioguía de trece dinastías',
            'ko': '산시 역사박물관: 주·진·한·당 13왕조 음성 가이드',
            'de': 'Historisches Museum Shaanxi: Audioguide der 13 Dynastien',
        }),
        subtitles=MappingProxyType({
            'en': 'From Western Zhou bronzes to cosmopolitan Tang gold, silver, and Silk Road treasures',
            'zh': '由西周礼乐青铜一路行至盛唐何家村金银器与长安丝路瑰宝',
            'fr': 'Des bronzes Zhou occidentaux aux trésors d’or et d’argent de la Chang’an des Tang',
            'ja': '西周青銅器から盛唐・何家村の金銀器と国際都市長安の至宝へ',
            'ru': 'От бронзы Западной Чжоу к золоту, серебру и шёлковой роскоши танской Чанъани',
            'es': 'De los bronces Zhou Occidentales al oro, la plata y los tesoros Tang de Chang’an',
            'ko': '서주 청동기에서 성당 시기 허자춘 금은기와 장안 실크로드 보물까지',
            'de': 'Von West-Zhou-Bronzen bis zu Gold-, Silber- und Seidenstraßenschätzen der Tang-Zeit',
        }),
        venue_names=MappingProxyType({
            'en': 'Shaanxi History Museum',
            'zh': '陕西历史博物馆',
            'fr': 'Musée d’histoire du Shaanxi (Xiaozhai)',
            'ja': '陝西歴史博物館（小寨館）',
            'ru': 'Исторический музей провинции Шэньси',
            'es': 'Museo de Historia de Shaanxi',
            'ko': '산시 역사박물관',
            'de': 'Historisches Museum Shaanxi',
        }),
        official_ticket_url='https://www.sxhm.com/guide.html',
        official_channel_names=MappingProxyType({
            'en': 'Shaanxi History Museum Official Guide',
            'zh': '陕西历史博物馆官网',
            'fr': 'Site officiel du Musée d’histoire du Shaanxi',
            'ja': '陝西歴史博物館 公式サイト',
            'ru': 'Официальный сайт Исторического музея Шэньси',
            'es': 'Sitio oficial del Museo de Historia de Shaanxi',
            'ko': '산시 역사박물관 공식 사이트',
            'de': 'Offizielle Website Historisches Museum Shaanxi',
        }),
        official_booking_notes=MappingProxyType({
            'en': 'Xiaozhai main museum requires free booking 5 days ahead at 17:00 CST via official WeChat (passport accepted; closed Mondays). Separate Qinhan Gallery accepts walk-in ID entry (closed Tuesdays). Audio guide excludes tickets.',
            'zh': '小寨本馆需提前 5 天 17:00 通过官方微信公众号凭护照实名预约（周一闭馆）；秦汉馆散客可持有效证件免预约入馆（周二闭馆）。本导览不含门票。',
            'fr': 'Le site principal de Xiaozhai exige une réservation gratuite 5 jours avant à 17 h (CST) sur WeChat officiel (fermé lundi). L’annexe Qinhan accepte l’entrée sans réservation avec passeport (fermée mardi).',
            'ja': '小寨本館は5日前の17:00に公式WeChatでパスポート無料予約が必要（月曜休館）。秦漢館は個人ならパスポート提示で予約不要（火曜休館）。',
            'ru': 'Основное здание Сяочжай требует бесплатной брони за 5 дней в 17:00 (CST) через официальный WeChat (выходной — понедельник). Корпус Циньхань принимает по паспорту без записи (выходной — вторник).',
            'es': 'La sede principal Xiaozhai requiere reserva gratuita 5 días antes a las 17:00 CST en WeChat oficial (cerrado lunes). La galería Qinhan permite entrada con pasaporte sin reserva (cerrada martes).',
            'ko': '샤오자이 본관은 5일 전 17:00 공식 위챗에서 여권 무료 예약이 필요합니다(월요일 휴관). 친한관은 개인 여권 현장 입장 가능(화요일 휴관).',
            'de': 'Hauptbau Xiaozhai: kostenlose Buchung 5 Tage vorab um 17:00 CST im offiziellen WeChat (montags zu). Qinhan-Galerie: Direkteintritt mit Reisepass (dienstags zu).',
        }),
        stops=(
            AudioGuideStop(
                stop_id='xa_sxhm_01_zhou_qin_han',
                pack_id='xian.shaanxi-history-museum',
                place_id='pl_xa_shaanxi_lishi_bowuguan',
                order=1,
                is_preview=True,
                geofence_enabled=True,
                latitude=34.224199,
                longitude=108.955044,
                trigger_radius_meters=160.0,
                exit_hysteresis_meters=60.0,
                duration_seconds=170,
                titles=MappingProxyType({
                    'en': "Zhou, Qin & Han: Blueprint of Imperial Chang'an",
                    'zh': '周秦汉文明：关中帝都的制度源流',
                    'fr': 'Zhou, Qin et Han : les fondations de Chang’an',
                    'ja': '周・秦・漢：古都長安の制度と文化の礎',
                    'ru': 'Чжоу, Цинь и Хань: фундамент императорской Чанъани',
                    'es': 'Zhou, Qin y Han: cimientos imperiales de Chang’an',
                    'ko': '주·진·한 문명: 제국 장안의 제도적 뿌리',
                    'de': 'Zhou, Qin & Han: Das Fundament des kaiserlichen Chang’an',
                }),
                summaries=MappingProxyType({
                    'en': 'See how Guanzhong’s fertile river basin birthed ritual bronzes, unified script, and Silk Road envoys.',
                    'zh': '从西周礼乐重器、秦代度量衡与书同文，看汉长安如何开启丝绸之路。',
                    'fr': 'Comment le bassin du Guanzhong vit naître bronzes rituels, écriture unifiée et émissaires de la Route de la soie.',
                    'ja': '関中盆地で花開いた西周の礼制、秦の統一規格、漢のシルクロード使節をたどります。',
                    'ru': 'Как долина Гуаньчжун подарила ритуальную бронзу, единую письменность и дипломатию Шёлкового пути.',
                    'es': 'Cómo la cuenca de Guanzhong dio origen a bronces rituales, escritura unificada y enviados de la Ruta de la Seda.',
                    'ko': '관중 분지에서 탄생한 서주 예기, 진의 통일 문자, 한나라 실크로드 사절의 여정.',
                    'de': 'Wie das Guanzhong-Becken Ritualbronzen, Einheitsschrift und Seidenstraßen-Gesandte hervorbrachte.',
                }),
                scripts=MappingProxyType({
                    'en': (
                        'Set inside a Tang-inspired courtyard complex near Giant Wild Goose Pagoda, Shaanxi History Museum tells why the Guanzhong basin served as imperial capital for thirteen dynasties. '
                        'Begin with Western Zhou bronzes that established China’s enduring ideals of ritual harmony, then compare Qin bronze weights and axle measures that standardized a continental empire. '
                        'In the Han rooms, bronze galloping horses and official seals mark Zhang Qian’s diplomatic missions west, opening the overland Silk Road from Chang’an.'
                    ),
                    'zh': (
                        '大雁塔西侧这座仿唐四合院建筑群，正是读懂关中盆地何以成为十三朝古都的绝佳课堂。'
                        '先从西周青铜礼器感受“制礼作乐”的秩序雏形，再对比秦展厅里统一度量衡的铜权、诏版与标准车轨。'
                        '步入汉代展区，矫健的青铜车马与西域官印见证了张骞凿空西域，正式从汉长安推开联通欧亚的丝绸之路大门。'
                    ),
                    'fr': (
                        'Abrité dans un complexe inspiré de l’architecture Tang près de la Grande Pagode de l’Oie sauvage, le musée explique pourquoi le bassin du Guanzhong fut capitale de treize dynasties. '
                        'Commencez par les bronzes des Zhou occidentaux, puis observez les poids et mesures Qin qui unifièrent l’empire. '
                        'Dans les salles Han, chevaux en bronze et sceaux officiels célèbrent les missions diplomatiques de Zhang Qian ouvrant la Route de la soie depuis Chang’an.'
                    ),
                    'ja': (
                        '大雁塔のほど近く、唐代建築の意匠を取り入れた陝西歴史博物館では、関中盆地が13王朝の都となった理由が鮮やかに見えてきます。'
                        '西周の青銅礼器から始まり、秦の度量衡統一を示す分銅や詔版へと進むと、国家統一の歩みが実感できます。'
                        '続く漢の展示室では、張騫の西域遠征とシルクロード開通を物語る青銅馬や官印が目を引きます。'
                    ),
                    'ru': (
                        'Расположенный в павильонах в духе династии Тан неподалёку от Большой пагоды диких гусей, музей раскрывает, почему долина Гуаньчжун стала столицей тринадцати династий. '
                        'Начните с бронзы Западной Чжоу, затем сравните эталоны мер и весов Цинь, объединившие огромную державу. '
                        'В залах Хань бронзовые кони и печати напоминают о посольстве Чжан Цяня, открывшем Великий шёлковый путь из Чанъани.'
                    ),
                    'es': (
                        'Ubicado en un conjunto de inspiración Tang cerca de la Gran Pagoda del Ganso Salvaje, este museo revela por qué la cuenca de Guanzhong fue capital de trece dinastías. '
                        'Empieza con los bronces Zhou Occidentales y compáralos con las pesas y medidas Qin que unificaron el imperio. '
                        'En las salas Han, caballos de bronce y sellos oficiales recuerdan las misiones de Zhang Qian que abrieron la Ruta de la Seda desde Chang’an.'
                    ),
                    'ko': (
                        '대안탑 서쪽 당나라 양식 전각에 자리한 산시 역사박물관은 관중 분지가 13개 왕조의 수도가 된 이유를 들려줍니다. '
                        '서주 청동 예기에서 질서의 출발을 보고, 진나라 도량형 표준 추와 조판에서 제국 통일의 기틀을 확인하세요. '
                        '한나라 전시실의 청동 준마와 관인은 장건의 서역 개척과 장안에서 시작된 실크로드의 서막을 보여 줍니다.'
                    ),
                    'de': (
                        'In einer im Tang-Stil gestalteten Hofanlage nahe der Großen Wildganspagode zeigt das Museum, warum das Guanzhong-Becken Hauptstadt von dreizehn Dynastien war. '
                        'Beginne bei den West-Zhou-Bronzen und vergleiche danach Qin-Gewichte und Maße, mit denen ein ganzes Reich vereinheitlicht wurde. '
                        'In den Han-Sälen erinnern Bronzepferde und Siegel an Zhang Qians Gesandtschaften, die von Chang’an aus die Seidenstraße öffneten.'
                    ),
                }),
            ),
            AudioGuideStop(
                stop_id='xa_sxhm_02_tang_treasures',
                pack_id='xian.shaanxi-history-museum',
                place_id='pl_xa_shaanxi_lishi_bowuguan',
                order=2,
                is_preview=False,
                geofence_enabled=False,
                latitude=34.224199,
                longitude=108.955044,
                trigger_radius_meters=160.0,
                exit_hysteresis_meters=60.0,
                duration_seconds=185,
                titles=MappingProxyType({
                    'en': "Cosmopolitan Tang Chang'an & Hejiacun Hoard",
                    'zh': '盛唐气象：何家村遗宝与鎏金舞马衔杯',
                    'fr': 'Chang’an cosmopolite des Tang et trésor de Hejiacun',
                    'ja': '国際都市・唐長安と何家村の金銀至宝',
                    'ru': 'Космополитичная Чанъань эпохи Тан и клад Хэцзяцунь',
                    'es': 'La cosmopolita Chang’an Tang y el tesoro de Hejiacun',
                    'ko': '국제도시 당 장안과 허자춘 금은 보물',
                    'de': 'Weltoffenes Tang-Chang’an und der Schatz von Hejiacun',
                }),
                summaries=MappingProxyType({
                    'en': 'Admire the agate beast-head rhyton, dancing-horse silver flask, and Sogdian goldwork.',
                    'zh': '聚焦镶金兽首玛瑙杯、鎏金舞马衔杯纹银壶与丝路胡风金银细工。',
                    'fr': 'Admirez le rhyton en agate à tête d’animal, la gourde d’argent au cheval dansant et l’orfèvrerie sogdienne.',
                    'ja': '獣首瑪瑙杯や舞馬銀壺に宿るペルシャ・ソグド美術と盛唐工芸の融合を解説します。',
                    'ru': 'Полюбуйтесь агатовым ритоном, серебряной флягой с танцующим конём и согдийской чеканкой.',
                    'es': 'Admira el ritón de ágata con cabeza animal, la cantimplora del caballo danzante y la orfebrería sogdiana.',
                    'ko': '수수마노배와 무마은호에 담긴 페르시아·소그드 양식과 당대 세공 예술.',
                    'de': 'Bewundere das Achat-Trinkhorn, die Silberflasche mit tanzendem Pferd und sogdische Goldschmiedekunst.',
                }),
                scripts=MappingProxyType({
                    'en': (
                        'Step into the Tang dynasty galleries and the Hejiacun Hoard to experience eighth-century Chang’an—then the world’s largest cosmopolitan metropolis of over one million residents. '
                        'Look closely at the carved banded-agate beast-head drinking horn tipped with gold: its rhyton form traces back to Persian and Mediterranean banquets, reimagined by Tang lapidaries. '
                        'Beside it, a gilt-silver leather-shaped flask portrays an imperial horse kneeling with a wine cup in its mouth—fusing steppe nomadic motifs with Tang court celebration.'
                    ),
                    'zh': (
                        '走进盛唐展厅与何家村窖藏珍宝馆，仿佛重回八世纪人口逾百万的世界大都会长安。'
                        '细赏俏色巧雕的镶金兽首玛瑙杯：这种角形来通杯造型流行于西亚与地中海宴饮文化，经由丝路传入长安后被唐代玉工赋予极致华彩。'
                        '一旁的鎏金舞马衔杯纹银壶仿照游牧皮囊轮廓，壶身骏马口衔酒杯屈膝祝寿，将塞外风尚与宫廷雅乐完美融为一体。'
                    ),
                    'fr': (
                        'Entrez dans les salles Tang et le trésor de Hejiacun pour ressentir la Chang’an du VIIIe siècle, métropole cosmopolite de plus d’un million d’habitants. '
                        'Observez le rhyton en agate veinée terminé par une tête animale dorée : cette coupe venue des banquets perses et méditerranéens fut réinventée par les artisans Tang. '
                        'À ses côtés, une gourde en argent doré figure un cheval impérial tenant une coupe entre ses dents, mêlant héritage nomade et faste de cour.'
                    ),
                    'ja': (
                        '唐代展示室と何家村遺宝コーナーでは、8世紀に人口100万人を超えた国際都市・長安の華やぎを体感できます。'
                        '金細工を施した「鑲金獣首瑪瑙杯」は、ペルシャや地中海世界の角杯リュトンの造形に唐の職人が高度な彫刻技を重ねた名品です。'
                        '隣の「鎏金舞馬銜杯紋銀壺」は遊牧民の革袋を模した銀器に杯を咥えて舞う馬を刻み、東西文化が溶け合う盛唐の美意識を映します。'
                    ),
                    'ru': (
                        'В залах эпохи Тан и сокровищнице клада Хэцзяцунь оживает Чанъань VIII века — крупнейший мегаполис мира с населением свыше миллиона жителей. '
                        'Присмотритесь к агатовому ритону с золотой звериной головой: форма этого пиршественного сосуда пришла из Персии и Средиземноморья и заиграла по-новому в руках танских мастеров. '
                        'Рядом серебряная фляга в форме кочевого бурдюка изображает императорского коня с чашей вина — сплав степных традиций и придворного блеска.'
                    ),
                    'es': (
                        'Entra en las salas Tang y en el tesoro de Hejiacun para sentir la Chang’an del siglo VIII, metrópoli cosmopolita de más de un millón de habitantes. '
                        'Observa el ritón de ágata veteada rematado en oro: su forma de copa de banquete llegó desde Persia y el Mediterráneo para cobrar nueva vida en los talleres Tang. '
                        'Junto a él, una cantimplora de plata dorada muestra un caballo imperial con una copa de vino, fundiendo estética nómada y esplendor cortesano.'
                    ),
                    'ko': (
                        '당나라 전시실과 허자춘 보물실에 들어서면 8세기 인구 100만 명이 넘던 세계 최대 국제도시 장안의 활기가 되살아납니다. '
                        '금을 입힌 수수마노배를 자세히 보세요. 페르시아와 지중해 연회 문화에서 전해진 뿔잔 양식이 당대 장인의 솜씨로 새롭게 피어났습니다. '
                        '옆의 유금 무마은호는 유목민의 가죽 물병 형태에 술잔을 물고 춤추는 말을 새겨 초원 문화와 궁정 예술의 조화를 보여 줍니다.'
                    ),
                    'de': (
                        'In den Tang-Sälen und beim Schatz von Hejiacun wird das Chang’an des 8. Jahrhunderts lebendig — damals die weltoffenste Millionenmetropole der Erde. '
                        'Betrachte das geschnitzte Achat-Trinkhorn mit goldener Tierkopfspitze: Diese persisch-mediterrane Rhyton-Form erhielt in Tang-Werkstätten neuen Glanz. '
                        'Daneben zeigt eine vergoldete Silberflasche in Gestalt eines Nomadenschlauchs ein tanzendes Kaiserpferd mit Weinbecher — Steppenmotiv und Hofkultur in Vollendung.'
                    ),
                }),
            ),
        ),
    ),
)

_PACKS_BY_ID: Mapping[str, AudioGuidePack] = MappingProxyType({
    pack.pack_id: pack for pack in AUDIO_GUIDE_PACKS
})


def get_all_geofence_stops(
    *,
    city: str | None = None,
    pack_id: str | None = None,
) -> tuple[AudioGuideStop, ...]:
    """Return immutable tuple of geofence-enabled stops, optionally filtered by city or pack_id."""
    selected: list[AudioGuideStop] = []
    if pack_id is not None:
        pack = _PACKS_BY_ID.get(pack_id)
        if pack is None:
            raise AudioGuideError(f'unknown_audio_guide_pack: {pack_id!r}')
        packs: Iterable[AudioGuidePack] = (pack,)
    elif city is not None:
        norm_city = city.strip().lower()
        if norm_city not in AUDIO_GUIDE_CITY_ADCODES:
            raise AudioGuideError(f'unsupported_audio_guide_city: {city!r}')
        packs = tuple(p for p in AUDIO_GUIDE_PACKS if p.city == norm_city)
    else:
        packs = AUDIO_GUIDE_PACKS

    for p in packs:
        for stop in p.stops:
            if stop.geofence_enabled:
                selected.append(stop)
    return tuple(selected)


def _serialize_stop(stop: AudioGuideStop, locale: str, *, is_unlocked: bool) -> dict[str, Any]:
    accessible = stop.is_preview or is_unlocked
    return {
        'stop_id': stop.stop_id,
        'pack_id': stop.pack_id,
        'place_id': stop.place_id,
        'order': stop.order,
        'is_preview': stop.is_preview,
        'locked': not accessible,
        'geofence_enabled': stop.geofence_enabled,
        'coordinate': {
            'latitude': stop.latitude,
            'longitude': stop.longitude,
            'system': stop.coordinate_system,
        },
        'trigger_radius_meters': stop.trigger_radius_meters,
        'exit_hysteresis_meters': stop.exit_hysteresis_meters,
        'exit_radius_meters': stop.exit_radius_meters,
        'duration_seconds': stop.duration_seconds,
        'title': stop.titles[locale],
        'summary': stop.summaries[locale],
        'script': stop.scripts[locale] if accessible else None,
    }


def _serialize_pack(pack: AudioGuidePack, locale: str, *, is_unlocked: bool) -> dict[str, Any]:
    payload = {
        'schema': AUDIO_GUIDE_SCHEMA_VERSION,
        'locale': locale,
        'pack_id': pack.pack_id,
        'booking_rule_id': pack.booking_rule_id,
        'place_id': pack.place_id,
        'city': pack.city,
        'city_adcode': pack.city_adcode,
        'city_name': pack.city_names[locale],
        'title': pack.titles[locale],
        'subtitle': pack.subtitles[locale],
        'venue_name': pack.venue_names[locale],
        'official_only': pack.official_only,
        'partner_links': pack.partner_links,
        'includes_ticket': pack.includes_ticket,
        'official_ticket_url': pack.official_ticket_url,
        'official_channel_name': pack.official_channel_names[locale],
        'official_booking_note': pack.official_booking_notes[locale],
        'independent_notice': INDEPENDENT_AUDIO_NOTICE_I18N[locale],
        'privacy_notice': PRIVACY_ON_DEVICE_NOTICE_I18N[locale],
        'preview_unlock_notice': PREVIEW_UNLOCK_NOTICE_I18N[locale],
        'adr_0018_attestation': dict(ADR_0018_AUDIO_ATTESTATION),
        'is_unlocked': is_unlocked,
        'stop_count': len(pack.stops),
        'preview_stop_count': sum(1 for s in pack.stops if s.is_preview),
        'stops': [_serialize_stop(s, locale, is_unlocked=is_unlocked) for s in pack.stops],
    }
    assert_adr_0018_audio_guide_compliance(payload)
    return payload


def list_audio_guide_packs(
    *,
    city: str | None = None,
    locale: str = 'en',
    is_unlocked: bool = False,
    enforce_switch: bool = False,
    env: Mapping[str, str] | None = None,
) -> list[dict[str, Any]]:
    """Return localized audio guide packs (optionally filtered by city). Fails closed when switch enforced."""
    unlocked = _validate_bool_flag(is_unlocked, 'is_unlocked')
    if enforce_switch:
        require_audio_guide_enabled(env)
    loc = normalize_audio_guide_locale(locale)
    packs: Iterable[AudioGuidePack]
    if city is not None:
        norm_city = city.strip().lower()
        if norm_city not in AUDIO_GUIDE_CITY_ADCODES:
            raise AudioGuideError(f'unsupported_audio_guide_city: {city!r}')
        packs = tuple(p for p in AUDIO_GUIDE_PACKS if p.city == norm_city)
    else:
        packs = AUDIO_GUIDE_PACKS
    return [_serialize_pack(p, loc, is_unlocked=unlocked) for p in packs]


def get_audio_guide_pack(
    pack_id: str,
    *,
    locale: str = 'en',
    is_unlocked: bool = False,
    enforce_switch: bool = False,
    env: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """Return one localized audio guide pack by ID. Fails closed when switch enforced or ID missing."""
    unlocked = _validate_bool_flag(is_unlocked, 'is_unlocked')
    if enforce_switch:
        require_audio_guide_enabled(env)
    pack = _PACKS_BY_ID.get((pack_id or '').strip())
    if pack is None:
        raise AudioGuideError(f'unknown_audio_guide_pack: {pack_id!r}')
    loc = normalize_audio_guide_locale(locale)
    return _serialize_pack(pack, loc, is_unlocked=unlocked)


# ---------------------------------------------------------------------------
# 4. Curated Museum-Grade 15-City Corpus (39 Tours · 336 Waypoints) +
#    15-City Flagship True 8-Language Broadcast Sidecars (138 Waypoints × 6 Langs)
#    Read-only loader from `knowledge/audio-guides/` + offline bundle builder
# ---------------------------------------------------------------------------

KB33_AUDIO_GUIDE_SCHEMA_VERSION = 'audio-guide.v1'
KB33_I18N_SIDECAR_SCHEMA_VERSION = 'audio-guide-i18n.v1'
KB33_OFFLINE_PACK_SCHEMA_VERSION = 'g2c-audio-guide-offline-pack.1'
DEFAULT_KB33_AUDIO_GUIDES_ROOT = Path(__file__).resolve().parents[2] / 'knowledge' / 'audio-guides'
KB33_DEFAULT_EXIT_HYSTERESIS_METERS = 35.0

FLAGSHIP_I18N_SIDECAR_LOCALES: tuple[str, ...] = ('de', 'es', 'fr', 'ja', 'ko', 'ru')
FLAGSHIP_I18N_SIDECAR_GROUPS: tuple[tuple[str, frozenset[str]], ...] = (
    ('audio-flagship-top3', frozenset((
        'tour_bj_forbidden_city',
        'tour_sh_bund',
        'tour_xa_terracotta_warriors',
    ))),
    ('audio-cdgzhz-flagship', frozenset((
        'tour_cd_panda_base',
        'tour_gz_shamian_yongqing',
        'tour_hz_west_lake',
        'tour_su_humble_administrator',
    ))),
    ('audio-hkmacqgl-flagship', frozenset((
        'tour_hk_central_peak',
        'tour_mo_historic_centre',
        'tour_cq_yuzhong_8d',
        'tour_gl_li_river_cruise',
    ))),
    ('audio-tier2-flagship', frozenset((
        'tour_nj_zijinshan_ming_republic',
        'tour_zjj_yuanjiajie_tianzishan',
        'tour_lj_dayan_unesco_mufu',
        'tour_hrb_central_street_sophia',
    ))),
    ('audio-waved1-szxmwh', frozenset((
        'tour_sz_futian_civic_bay',
        'tour_xm_kulangsu_harbour_heritage',
        'tour_wh_yellow_crane_chu_hankou',
    ))),
    ('audio-waved2-qdsy', frozenset((
        'tour_qd_old_town_coast',
        'tour_sy_tropical_coast_culture',
    ))),
)
FLAGSHIP_8LANG_TOUR_IDS: frozenset[str] = frozenset(
    tid for _, group_tours in FLAGSHIP_I18N_SIDECAR_GROUPS for tid in group_tours
)
TTS_LOCALE_BY_LANGUAGE: Mapping[str, str] = MappingProxyType({
    'en': 'en-US',
    'zh': 'zh-CN',
    'fr': 'fr-FR',
    'ja': 'ja-JP',
    'ru': 'ru-RU',
    'es': 'es-ES',
    'ko': 'ko-KR',
    'de': 'de-DE',
})

_KB33_WIKIDATA_SOURCE_RE = re.compile(r'^wikidata:Q\d+$')
_KB33_TOUR_ID_RE = re.compile(r'^tour_(bj|sh|xa|cd|gz|hz|su|cq|gl|hk|mo|nj|zjj|lj|hrb|sz|xm|wh|qd|sy)_[a-z0-9_]+$')
_KB33_WAYPOINT_ID_RE = re.compile(r'^wp_(bj|sh|xa|cd|gz|hz|su|cq|gl|hk|mo|nj|zjj|lj|hrb|sz|xm|wh|qd|sy)_[a-z0-9]+_[0-9]{2}$')
_INTERNAL_CODE_TRAVELER_RE = re.compile(
    r'(?:ADR-\d+|B11[0-9](?:-?[A-Z])?|\bKB\d+(?:-W\d)?\b|PR\s*#\d+|\bS[123]\b(?![0-9])|合规红线|医疗红线|\(G2C\)|\bCodex\b|主库|本卡|置信度|置\s*null|待复核)',
    re.IGNORECASE,
)
_KB33_MACHINE_HEADER_KEYS: frozenset[str] = frozenset((
    'pack_id',
    'target_engine',
    'schema_version',
    'version',
    'domain',
    'source_tier',
    'tier',
    'master_pack',
    'master_sources',
    'coordinate_policy',
    'rules',
    'voice_style_notes',
    'id',
    'entry_id',
    'booking_rule_id',
    'stop_id',
    'waypoint_id',
    'tour_id',
    'master_entry_id',
    'place_id',
    'candidate_place_id',
    'subtopic',
    'source',
    'corpus_sha256',
    'i18n_sha256',
    'pack_sha256',
    'sha256',
))

_KB33_MANDATORY_OFFICIAL_ONLY_TOURS: frozenset[str] = frozenset((
    'tour_bj_forbidden_city',
    'tour_bj_national_museum',
    'tour_xa_terracotta_warriors',
    'tour_cd_panda_base',
    'tour_cd_wuhou_jinli',
    'tour_gz_chen_clan_hall',
    'tour_hz_lingyin_feilaifeng',
    'tour_su_humble_administrator',
    'tour_su_pingjiang_suzhou_museum',
))

KB33_TOUR_OFFICIAL_PORTALS: Mapping[str, str] = MappingProxyType({
    'tour_bj_forbidden_city': 'https://ticket.dpm.org.cn/',
    'tour_bj_temple_of_heaven': 'https://english.beijing.gov.cn/specials/parktours/guidevisitors/templeofheaven/',
    'tour_bj_summer_palace': 'https://www.bjgyol.com.cn/',
    'tour_bj_mutianyu': 'https://www.mutianyugreatwall.com/',
    'tour_bj_national_museum': 'https://www.chnmuseum.cn/',
    'tour_sh_bund': 'https://english.shanghai.gov.cn/en-ScenicSpots/20231205/584672cc6d044eabb5f7f6fc9049a19f.html',
    'tour_sh_yuyuan_old_city': 'https://www.yugarden.com.cn/',
    'tour_sh_wukang_anfu': 'https://www.meet-in-shanghai.net/en/guide/roaming-and-savoring-the-leisurely-atmosphere-of-wukang-road-city-walk-974379/',
    'tour_xa_terracotta_warriors': 'https://www.bmy.com.cn/guide.html',
    'tour_xa_city_wall_cycling': 'https://en.xa.gov.cn/CultureTravel/Attractions/1.html',
    'tour_xa_muslim_quarter_dayanta': 'https://en.xa.gov.cn/CultureTravel/Attractions/1.html',
    'tour_cd_panda_base': 'https://www.panda.org.cn/',
    'tour_cd_wuhou_jinli': 'https://www.wuhouci.net.cn/',
    'tour_cd_kuanzhai_renmin': 'https://www.gochengdu.cn/en/article/column_164618479376578/980',
    'tour_gz_shamian_yongqing': 'https://www.lw.gov.cn/yshj/sdpt/wslhlq/ptfc/content/post_9053218.html',
    'tour_gz_chen_clan_hall': 'https://www.gzcjc.com.cn/',
    'tour_gz_zhujiang_canton_tower': 'https://www.gz.gov.cn/guangzhouinternational/index.html',
    'tour_hz_west_lake': 'https://westlake.hangzhou.gov.cn/',
    'tour_hz_lingyin_feilaifeng': 'https://www.hzzx.gov.cn/cshz/content/2025-11/20/content_9127903.htm',
    'tour_hz_hefang_imperial_street': 'https://www.ehangzhou.gov.cn/2023-12/01/c_287967.htm',
    'tour_su_humble_administrator': 'https://ylj.suzhou.gov.cn/szsylj/mpjg/wztt.shtml',
    'tour_su_pingjiang_suzhou_museum': 'https://www.szmuseum.com/',
    'tour_cq_yuzhong_8d': 'https://www.cq.gov.cn/zjcq/cycq/jplyxl/dsy/dsjp/202608/t20260826_15982337.html',
    'tour_cq_liziba_eling': 'https://www.3gmuseum.cn/',
    'tour_gl_li_river_cruise': 'https://www.liriver.com.cn/',
    'tour_gl_yangshuo_yulong': 'https://www.ysylh.cn/',
    'tour_hk_central_peak': 'https://www.thepeak.com.hk/en',
    'tour_hk_harbour_tst': 'https://www.starferry.com.hk/en/service',
    'tour_hk_temple_yaumatei': 'https://www.gohk.gov.hk/en/spots/spot_detail.php?spot=Temple+Street+Night+Market',
    'tour_mo_historic_centre': 'https://www.wh.mo/en/content/visitor/',
    'tour_mo_taipa_coloane': 'https://www.macaotourism.gov.mo/en/sightseeing/museums-and-galleries/taipa-houses',
    'tour_nj_zijinshan_ming_republic': 'https://zschina.nanjing.gov.cn/zszx/dtxx/202506/t20250626_5593899.html',
    'tour_nj_fuzimiao_qinhuai_keju': 'https://www.njiemuseum.com/',
    'tour_zjj_yuanjiajie_tianzishan': 'https://www.zhangjiajieuggp.org.cn/',
    'tour_zjj_tianmen_skyway_999': 'https://www.zjjtms.com/',
    'tour_lj_dayan_unesco_mufu': 'https://www.ljgc517.com/',
    'tour_lj_shuhe_tea_horse_road': 'https://www.lijiang.gov.cn/',
    'tour_hrb_central_street_sophia': 'https://wlt.hlj.gov.cn/wlt/c114254/202412/c00_31796109.shtml',
    'tour_hrb_songhua_ice_world': 'https://www.hrbicesnow.com/',
    'tour_qd_old_town_coast': 'https://www.qingdao.gov.cn/yfqd/',
    'tour_sy_tropical_coast_culture': 'https://www.visitsanya.com/zh/19676.html',
})

_CITY_NAMES_QINGDAO: Mapping[str, str] = MappingProxyType({
    'en': 'Qingdao',
    'zh': '青岛',
    'fr': 'Qingdao',
    'ja': '青島',
    'ru': 'Циндао',
    'es': 'Qingdao',
    'ko': '칭다오',
    'de': 'Qingdao',
})

_CITY_NAMES_SANYA: Mapping[str, str] = MappingProxyType({
    'en': 'Sanya',
    'zh': '三亚',
    'fr': 'Sanya',
    'ja': '三亜',
    'ru': 'Санья',
    'es': 'Sanya',
    'ko': '싼야',
    'de': 'Sanya',
})

_CITY_NAMES_BY_CITY: Mapping[str, Mapping[str, str]] = MappingProxyType({
    'beijing': _CITY_NAMES_BEIJING,
    'shanghai': _CITY_NAMES_SHANGHAI,
    'xian': _CITY_NAMES_XIAN,
    'chengdu': _CITY_NAMES_CHENGDU,
    'guangzhou': _CITY_NAMES_GUANGZHOU,
    'hangzhou': _CITY_NAMES_HANGZHOU,
    'suzhou': _CITY_NAMES_SUZHOU,
    'chongqing': _CITY_NAMES_CHONGQING,
    'guilin': _CITY_NAMES_GUILIN,
    'hongkong': _CITY_NAMES_HONGKONG,
    'macau': _CITY_NAMES_MACAU,
    'nanjing': _CITY_NAMES_NANJING,
    'zhangjiajie': _CITY_NAMES_ZHANGJIAJIE,
    'lijiang': _CITY_NAMES_LIJIANG,
    'harbin': _CITY_NAMES_HARBIN,
    'shenzhen': MappingProxyType({
        'en': 'Shenzhen',
        'zh': '深圳',
        'fr': 'Shenzhen',
        'ja': '深圳',
        'ru': 'Шэньчжэнь',
        'es': 'Shenzhen',
        'ko': '선전',
        'de': 'Shenzhen',
    }),
    'xiamen': MappingProxyType({
        'en': 'Xiamen',
        'zh': '厦门',
        'fr': 'Xiamen',
        'ja': '厦門',
        'ru': 'Сямэнь',
        'es': 'Xiamen',
        'ko': '샤먼',
        'de': 'Xiamen',
    }),
    'wuhan': MappingProxyType({
        'en': 'Wuhan',
        'zh': '武汉',
        'fr': 'Wuhan',
        'ja': '武漢',
        'ru': 'Ухань',
        'es': 'Wuhan',
        'ko': '우한',
        'de': 'Wuhan',
    }),
    'qingdao': _CITY_NAMES_QINGDAO,
    'sanya': _CITY_NAMES_SANYA,
})

KB33_SCRIPT_FALLBACK_NOTICE_I18N: Mapping[str, str] = MappingProxyType({
    'en': 'Curated museum-grade narration script in English (Chinese master edition also bundled).',
    'zh': '博物馆级中文精选讲解母稿（同时内置英文原声讲解版本）。',
    'fr': 'Interface en français · Narration muséale approfondie diffusée en anglais (version chinoise également incluse).',
    'ja': '日本語インターフェース対応・博物館級の深掘り音声脚本は英語で再生されます（中国語原本も収録）。',
    'ru': 'Интерфейс на русском · Подробный музейный аудиосценарий звучит на английском (китайская версия также включена).',
    'es': 'Interfaz en español · La narración curatorial de museo se reproduce en inglés (versión china también incluida).',
    'ko': '한국어 인터페이스 지원 · 박물관급 심화 음성 대본은 영어로 재생됩니다(중국어 마스터본 함께 수록).',
    'de': 'Oberfläche auf Deutsch · Der kuratierte Museums-Audiotext wird auf Englisch gesprochen (chinesische Fassung ebenfalls enthalten).',
})

KB33_OFFICIAL_ONLY_BADGE_I18N: Mapping[str, str] = MappingProxyType({
    'en': 'Official-Only Venue · 0% Commission',
    'zh': '官方独家实名预约场馆 · 零返佣',
    'fr': 'Site à réservation officielle exclusive · 0 % commission',
    'ja': '公式窓口限定予約施設・手数料0%',
    'ru': 'Только официальная бронь · 0% комиссии',
    'es': 'Recinto de reserva oficial exclusiva · 0 % comisión',
    'ko': '공식 채널 단독 예약 시설 · 수수료 0%',
    'de': 'Nur offizielle Buchung · 0 % Provision',
})

KB33_TICKET_SEPARATE_BADGE_I18N: Mapping[str, str] = MappingProxyType({
    'en': 'Independent Audio · Tickets Excluded',
    'zh': '独立语音讲解 · 不含门票',
    'fr': 'Audio indépendant · Billets non inclus',
    'ja': '独立音声ガイド・入場券別',
    'ru': 'Только аудиогид · Билеты отдельно',
    'es': 'Solo audioguía · Entradas no incluidas',
    'ko': '독립 음성 해설 · 입장권 별도',
    'de': 'Nur Audioguide · Ohne Eintrittskarte',
})

KB33_MOBILITY_MODE_LABELS_I18N: Mapping[str, Mapping[str, str]] = MappingProxyType({
    'walking': MappingProxyType({
        'en': 'Walking Tour',
        'zh': '步行深度游',
        'fr': 'Parcours à pied',
        'ja': '徒歩ツアー',
        'ru': 'Пеший маршрут',
        'es': 'Recorrido a pie',
        'ko': '도보 투어',
        'de': 'Rundgang zu Fuß',
    }),
    'cycling': MappingProxyType({
        'en': 'Heritage Cycling',
        'zh': '古城骑行线',
        'fr': 'Circuit à vélo',
        'ja': 'サイクリングコース',
        'ru': 'Веломаршрут',
        'es': 'Ruta en bicicleta',
        'ko': '자전거 투어',
        'de': 'Radtour',
    }),
    'walking_plus_metro': MappingProxyType({
        'en': 'Walking + Metro',
        'zh': '步行 + 地铁衔接',
        'fr': 'Marche + métro',
        'ja': '徒歩＋地下鉄',
        'ru': 'Пешком + метро',
        'es': 'A pie + metro',
        'ko': '도보 + 지하철',
        'de': 'Zu Fuß + U-Bahn',
    }),
    'walking_plus_shuttle': MappingProxyType({
        'en': 'Walking + Shuttle',
        'zh': '步行 + 园区观光车',
        'fr': 'Marche + navette',
        'ja': '徒歩＋園内シャトル',
        'ru': 'Пешком + шаттл',
        'es': 'A pie + lanzadera',
        'ko': '도보 + 원내 셔틀',
        'de': 'Zu Fuß + Shuttle',
    }),
    'walking_plus_transit': MappingProxyType({
        'en': 'Walking + Transit',
        'zh': '步行 + 公共交通',
        'fr': 'Marche + transports',
        'ja': '徒歩＋公共交通',
        'ru': 'Пешком + транспорт',
        'es': 'A pie + transporte',
        'ko': '도보 + 대중교통',
        'de': 'Zu Fuß + ÖPNV',
    }),
    'walking_plus_cableway': MappingProxyType({
        'en': 'Walking + Cableway',
        'zh': '步行 + 高山索道',
        'fr': 'Marche + téléphérique',
        'ja': '徒歩＋ロープウェイ',
        'ru': 'Пешком + канатная дорога',
        'es': 'A pie + teleférico',
        'ko': '도보 + 케이블카',
        'de': 'Zu Fuß + Seilbahn',
    }),
    'ferry_and_walking': MappingProxyType({
        'en': 'Ferry + Walking',
        'zh': '渡轮 + 滨水步行',
        'fr': 'Ferry + marche',
        'ja': 'フェリー＋徒歩',
        'ru': 'Паром + пешком',
        'es': 'Ferri + a pie',
        'ko': '페리 + 도보',
        'de': 'Fähre + zu Fuß',
    }),
    'river_cruise': MappingProxyType({
        'en': 'River Cruise',
        'zh': '江上漫游游船',
        'fr': 'Croisière fluviale',
        'ja': '川下りクルーズ',
        'ru': 'Речной круиз',
        'es': 'Crucero fluvial',
        'ko': '강 유람선 투어',
        'de': 'Flusskreuzfahrt',
    }),
})

KB33_DIFFICULTY_LABELS_I18N: Mapping[str, Mapping[str, str]] = MappingProxyType({
    'easy': MappingProxyType({
        'en': 'Easy Pace',
        'zh': '轻松漫步',
        'fr': 'Facile',
        'ja': 'ゆったり',
        'ru': 'Лёгкий темп',
        'es': 'Suave',
        'ko': '여유 코스',
        'de': 'Leicht',
    }),
    'moderate': MappingProxyType({
        'en': 'Moderate Walk',
        'zh': '适中步行',
        'fr': 'Modéré',
        'ja': '標準ペース',
        'ru': 'Средний темп',
        'es': 'Moderado',
        'ko': '보통 난이도',
        'de': 'Mittel',
    }),
    'challenging': MappingProxyType({
        'en': 'Active Climb',
        'zh': '登高进阶',
        'fr': 'Soutenu',
        'ja': '健脚向け',
        'ru': 'Активный маршрут',
        'es': 'Exigente',
        'ko': '활동 코스',
        'de': 'Anspruchsvoll',
    }),
})


@dataclass(frozen=True)
class KB33Coordinate:
    """Verified CC0-1.0 WGS-84 coordinate from Wikidata with locally projected GCJ-02 geofence anchor."""
    lat: float
    lng: float
    crs: Literal['WGS-84']
    license: Literal['CC0-1.0']
    source: str
    gcj02_lat: float
    gcj02_lng: float

    def __post_init__(self) -> None:
        lat_f, lng_f = validate_coordinate(self.lat, self.lng)
        if not (18.0 <= lat_f <= 54.0 and 73.0 <= lng_f <= 136.0):
            raise AudioGuideError('kb33_coordinate_out_of_china_bounds')
        if self.crs != 'WGS-84':
            raise AudioGuideComplianceError(f'kb33_coordinate_crs_must_be_wgs84: {self.crs!r}')
        if self.license != 'CC0-1.0':
            raise AudioGuideComplianceError(f'kb33_coordinate_license_must_be_cc0: {self.license!r}')
        if not isinstance(self.source, str) or not _KB33_WIKIDATA_SOURCE_RE.fullmatch(self.source):
            raise AudioGuideComplianceError(f'kb33_coordinate_source_must_be_wikidata_qid: {self.source!r}')
        validate_coordinate(self.gcj02_lat, self.gcj02_lng)


@dataclass(frozen=True)
class KB33SourceRecord:
    """Verified S1/S2 authoritative source entry."""
    url: str
    publisher: str
    tier: str
    excerpt: str

    def __post_init__(self) -> None:
        host = _extract_https_host(self.url)
        if host not in _ALLOWED_KB33_OFFICIAL_SOURCE_HOSTS:
            raise AudioGuideComplianceError(f'kb33_unverified_source_host: {host!r}')
        if self.tier not in ('S1', 'S2'):
            raise AudioGuideComplianceError(f'kb33_invalid_source_tier: {self.tier!r}')
        if not isinstance(self.publisher, str) or not self.publisher.strip():
            raise AudioGuideError('kb33_source_publisher_required')
        if not isinstance(self.excerpt, str) or not self.excerpt.strip():
            raise AudioGuideError('kb33_source_excerpt_required')


@dataclass(frozen=True)
class KB33Waypoint:
    """Single museum-grade bilingual GPS waypoint from `#KB33`."""
    entry_id: str
    waypoint_id: str
    tour_id: str
    subtopic: str
    city: AudioGuideCity
    order: int
    place_id: str | None
    candidate_place_id: str | None
    title_en: str
    title_zh: str
    summary_en: str
    summary_zh: str
    coordinates: KB33Coordinate | None
    trigger_radius_m: int
    estimated_listen_sec: int
    walking_cue_en: str
    walking_cue_zh: str
    script_en: str
    script_zh: str
    insider_fact_or_story_en: str
    family_kid_hook_en: str
    photo_spot_tip_en: str
    applicability: Mapping[str, Any]
    official_sources: tuple[str, ...]
    sources: tuple[KB33SourceRecord, ...]
    evidence_type: Literal['official_fact']
    source_tier: str
    confidence: str
    update_cadence: str
    partner_links: Literal[False]
    official_only: bool
    ticket_included: Literal[False]
    checked_on: str
    expires_on: str

    @property
    def is_preview(self) -> bool:
        return self.order == 1

    @property
    def geofence_enabled(self) -> bool:
        return self.coordinates is not None

    def to_geofence_stop(
        self,
        *,
        i18n_overlays: Mapping[str, 'KB33I18nWaypointOverlay'] | None = None,
    ) -> AudioGuideStop | None:
        """Convert verified-coordinate waypoint into an `AudioGuideStop` for `evaluate_geofence_trigger`."""
        if self.coordinates is None:
            return None
        overlays = i18n_overlays or {}
        titles = MappingProxyType({
            loc: (
                self.title_zh if loc == 'zh'
                else (overlays[loc].title if loc in overlays else self.title_en)
            )
            for loc in SUPPORTED_AUDIO_GUIDE_LOCALES
        })
        summaries = MappingProxyType({
            loc: (
                self.summary_zh if loc == 'zh'
                else (overlays[loc].summary if loc in overlays else self.summary_en)
            )
            for loc in SUPPORTED_AUDIO_GUIDE_LOCALES
        })
        scripts = MappingProxyType({
            loc: (
                self.script_zh if loc == 'zh'
                else (overlays[loc].script if loc in overlays else self.script_en)
            )
            for loc in SUPPORTED_AUDIO_GUIDE_LOCALES
        })
        return AudioGuideStop(
            stop_id=self.waypoint_id,
            pack_id=self.tour_id,
            place_id=self.place_id or self.candidate_place_id or self.waypoint_id,
            order=self.order,
            is_preview=self.is_preview,
            geofence_enabled=True,
            latitude=self.coordinates.gcj02_lat,
            longitude=self.coordinates.gcj02_lng,
            trigger_radius_meters=float(self.trigger_radius_m),
            exit_hysteresis_meters=KB33_DEFAULT_EXIT_HYSTERESIS_METERS,
            duration_seconds=self.estimated_listen_sec,
            titles=titles,
            summaries=summaries,
            scripts=scripts,
            coordinate_system='gcj02',
        )


@dataclass(frozen=True)
class KB33Tour:
    """One thematic walking/cycling deep audio tour from `#KB33`."""
    tour_id: str
    city: AudioGuideCity
    city_adcode: str
    title_en: str
    title_zh: str
    subtitle_en: str
    subtitle_zh: str
    primary_place_id: str | None
    official_only_venue: bool
    partner_links: Literal[False]
    ticket_included: Literal[False]
    ticket_notice_en: str
    ticket_notice_zh: str
    recommended_duration_min: int
    walking_distance_km: float
    mobility_mode: str
    difficulty: str
    waypoint_count: int
    total_audio_sec: int
    start_point_en: str
    start_point_zh: str
    end_point_en: str
    end_point_zh: str
    official_portal_url: str
    official_sources: tuple[str, ...]
    waypoints: tuple[KB33Waypoint, ...]

    @property
    def verified_coord_count(self) -> int:
        return sum(1 for wp in self.waypoints if wp.coordinates is not None)


@dataclass(frozen=True)
class KB33I18nWaypointOverlay:
    """Localized broadcast-grade waypoint narration overlay from an i18n sidecar."""
    waypoint_id: str
    tour_id: str
    language: str
    title: str
    summary: str
    walking_cue: str
    script: str
    insider_fact_or_story: str
    family_kid_hook: str
    photo_spot_tip: str


@dataclass(frozen=True)
class KB33I18nTourOverlay:
    """Localized tour metadata overlay from an i18n sidecar."""
    tour_id: str
    language: str
    title: str
    subtitle: str
    ticket_notice: str
    start_point: str
    end_point: str
    commercial_disclosure: str


@dataclass(frozen=True)
class KB33I18nSidecar:
    """Validated broadcast-grade localization sidecar covering all 15 cities' flagship tours."""
    language: str
    tts_locale: str
    pack_id: str
    sha256: str
    commercial_disclosure: str
    tours_by_id: Mapping[str, KB33I18nTourOverlay]
    waypoints_by_id: Mapping[str, KB33I18nWaypointOverlay]
    pack_ids: tuple[str, ...] = ()
    file_digests: Mapping[str, str] = field(default_factory=lambda: MappingProxyType({}))


@dataclass(frozen=True)
class KB33CityPack:
    """One validated city pack from `knowledge/audio-guides/`."""
    pack_id: str
    city: AudioGuideCity
    city_adcode: str
    city_en: str
    city_zh: str
    checked_on: str
    expires_on: str
    sha256: str
    compliance: Mapping[str, Any]
    tours: tuple[KB33Tour, ...]
    waypoints: tuple[KB33Waypoint, ...]


@dataclass(frozen=True)
class KB33AudioGuideCorpus:
    """Immutable, fail-closed process-cached 15-city + 15-flagship true 8-language audio guide corpus."""
    root: Path
    corpus_sha256: str
    i18n_sha256: str
    checked_on: str
    expires_on: str
    city_packs: Mapping[str, KB33CityPack]
    tours: tuple[KB33Tour, ...]
    tours_by_id: Mapping[str, KB33Tour]
    waypoints_by_id: Mapping[str, KB33Waypoint]
    geofence_stops: tuple[AudioGuideStop, ...]
    i18n_sidecars: Mapping[str, KB33I18nSidecar]


def _load_json_no_duplicates_bytes(raw_bytes: bytes, source_name: str) -> dict[str, Any]:
    def _pairs(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        out: dict[str, Any] = {}
        for k, v in pairs:
            if k in out:
                raise AudioGuideError(f'duplicate_json_key: {k!r} in {source_name}')
            out[k] = v
        return out

    try:
        raw_text = raw_bytes.decode('utf-8')
        doc = json.loads(raw_text, object_pairs_hook=_pairs)
    except AudioGuideError:
        raise
    except Exception as exc:
        raise AudioGuideError(f'kb33_json_load_failed: {source_name}: {exc}') from exc
    if not isinstance(doc, dict):
        raise AudioGuideError(f'kb33_json_root_must_be_object: {source_name}')
    return doc


def _read_regular_kb33_file_bytes(root: Path, resolved_root: Path, filename: str) -> bytes:
    """Read a regular file strictly inside `root` in a single atomic pass, rejecting symlinks & escapes."""
    if '/' in filename or '\\' in filename or '..' in filename:
        raise AudioGuideError(f'kb33_invalid_filename: {filename!r}')
    candidate = root / filename
    if candidate.is_symlink():
        raise AudioGuideError(f'kb33_symlink_not_allowed: {filename}')
    resolved = candidate.resolve()
    if not resolved.is_relative_to(resolved_root):
        raise AudioGuideError(f'kb33_path_traversal_blocked: {filename}')
    if not candidate.exists():
        raise AudioGuideError(f'kb33_missing_file: {filename}')
    flags = os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0)
    try:
        fd = os.open(candidate, flags)
    except OSError as exc:
        raise AudioGuideError(f'kb33_file_open_rejected: {filename}: {exc}') from exc
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            raise AudioGuideError(f'kb33_non_regular_file_rejected: {filename}')
        with os.fdopen(fd, 'rb', closefd=False) as fh:
            return fh.read()
    finally:
        os.close(fd)


def _validate_city_param(city: Any) -> AudioGuideCity:
    if not isinstance(city, str) or not city.strip():
        raise AudioGuideError(f'unsupported_audio_guide_city: {city!r}')
    norm_city = city.strip().lower()
    if norm_city not in AUDIO_GUIDE_CITY_ADCODES:
        raise AudioGuideError(f'unsupported_audio_guide_city: {city!r}')
    return norm_city  # type: ignore[return-value]


def _validate_tour_id_param(tour_id: Any) -> str:
    if not isinstance(tour_id, str) or not tour_id.strip():
        raise AudioGuideError(f'unknown_kb33_audio_tour: {tour_id!r}')
    return tour_id.strip()


def _freeze_kb33_value(value: Any) -> Any:
    if isinstance(value, dict):
        return MappingProxyType({k: _freeze_kb33_value(v) for k, v in value.items()})
    if isinstance(value, list):
        return tuple(_freeze_kb33_value(v) for v in value)
    return value


def _thaw_kb33_value(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {k: _thaw_kb33_value(v) for k, v in value.items()}
    if isinstance(value, tuple):
        return [_thaw_kb33_value(v) for v in value]
    return value


def _assert_no_internal_codes_traveler_text(obj: Any, *, _depth: int = 0) -> None:
    if _depth > 16:
        raise AudioGuideComplianceError('compliance_payload_nesting_too_deep')
    if isinstance(obj, str):
        match = _INTERNAL_CODE_TRAVELER_RE.search(obj)
        if match is not None:
            raise AudioGuideComplianceError(f'traveler_facing_internal_code_leak: {match.group(0)!r}')
    elif isinstance(obj, Mapping):
        for k, v in obj.items():
            if isinstance(k, str) and (k in _KB33_MACHINE_HEADER_KEYS or k == 'sources'):
                continue
            _assert_no_internal_codes_traveler_text(v, _depth=_depth + 1)
    elif isinstance(obj, (list, tuple, set, frozenset)):
        for item in obj:
            _assert_no_internal_codes_traveler_text(item, _depth=_depth + 1)


def _validate_kb33_text_compliance(obj: Any) -> None:
    blobs: list[str] = []
    _collect_strings_recursive(obj, blobs)
    for blob in set(blobs):
        if not blob:
            continue
        base, folded, compact = _compliance_forms(blob)
        for raw_term, term_folded, term_compact in _NORMALIZED_OTA_BUNDLE_PATTERNS:
            if (term_folded and term_folded in folded) or (term_compact and term_compact in compact):
                raise AudioGuideComplianceError(f'adr_0018_forbidden_ticket_or_ota_term: {raw_term!r}')
        if '票' in base and (
            _AFFIRMATIVE_INCLUDES_TICKET_ZH_RE.search(base) or _AFFIRMATIVE_INCLUDES_TICKET_ZH_RE.search(compact)
        ):
            raise AudioGuideComplianceError("adr_0018_forbidden_ticket_or_ota_term: '含门票'")
        for raw_term, term_folded, term_compact in _NORMALIZED_STEERING_PATTERNS:
            if (term_folded and term_folded in folded) or (term_compact and term_compact in compact):
                raise AudioGuideComplianceError(f'apple_3_1_1_steering_prohibited: {raw_term!r}')
    _assert_no_internal_codes_traveler_text(obj)


def _parse_kb33_city_pack(raw_bytes: bytes, source_name: str, expected_city: AudioGuideCity) -> KB33CityPack:
    sha256 = hashlib.sha256(raw_bytes).hexdigest()
    doc = _load_json_no_duplicates_bytes(raw_bytes, source_name)

    if doc.get('version') != 1 or doc.get('schema_version') != KB33_AUDIO_GUIDE_SCHEMA_VERSION or doc.get('domain') != 'audio_guides':
        raise AudioGuideError(f'kb33_invalid_pack_header: {source_name}')
    if doc.get('city') != expected_city:
        raise AudioGuideError(f'kb33_city_mismatch: {source_name}')

    comp = doc.get('compliance')
    if (
        not isinstance(comp, Mapping)
        or comp.get('adr_0018_compliant') is not True
        or comp.get('partner_links') is not False
        or comp.get('ticket_included') is not False
        or comp.get('medical_claims') is not False
    ):
        raise AudioGuideComplianceError(f'kb33_compliance_block_violation: {source_name}')

    _validate_kb33_text_compliance(doc)

    raw_tours = doc.get('tours')
    raw_entries = doc.get('entries')
    if not isinstance(raw_tours, list) or not raw_tours or not isinstance(raw_entries, list) or not raw_entries:
        raise AudioGuideError(f'kb33_missing_tours_or_entries: {source_name}')

    waypoints_by_tour: dict[str, list[KB33Waypoint]] = {}
    seen_wp_ids: set[str] = set()
    all_waypoints: list[KB33Waypoint] = []

    for entry in raw_entries:
        if not isinstance(entry, Mapping):
            raise AudioGuideError(f'kb33_invalid_waypoint_object: {source_name}')
        wp_id = entry.get('waypoint_id')
        tour_id = entry.get('tour_id')
        if not isinstance(wp_id, str) or not _KB33_WAYPOINT_ID_RE.fullmatch(wp_id) or wp_id in seen_wp_ids:
            raise AudioGuideError(f'kb33_invalid_or_duplicate_waypoint_id: {wp_id!r}')
        seen_wp_ids.add(wp_id)
        if not isinstance(tour_id, str) or not _KB33_TOUR_ID_RE.fullmatch(tour_id):
            raise AudioGuideError(f'kb33_invalid_tour_id: {tour_id!r}')
        if entry.get('city') != expected_city:
            raise AudioGuideError(f'kb33_waypoint_city_mismatch: {wp_id}')
        if entry.get('partner_links') is not False or entry.get('ticket_included') is not False:
            raise AudioGuideComplianceError(f'kb33_waypoint_adr0018_violation: {wp_id}')
        if entry.get('evidence_type') != 'official_fact':
            raise AudioGuideComplianceError(f'kb33_waypoint_evidence_type_violation: {wp_id}')
        order = entry.get('order')
        radius = entry.get('trigger_radius_m')
        listen_sec = entry.get('estimated_listen_sec')
        if type(order) is not int or order < 1:
            raise AudioGuideError(f'kb33_invalid_order: {wp_id}')
        if type(radius) is not int or not (int(MIN_GEOFENCE_RADIUS_METERS) <= radius <= int(MAX_GEOFENCE_RADIUS_METERS)):
            raise AudioGuideError(f'kb33_invalid_trigger_radius: {wp_id}')
        if type(listen_sec) is not int or listen_sec <= 0:
            raise AudioGuideError(f'kb33_invalid_listen_sec: {wp_id}')
        official_only = _validate_bool_flag(entry.get('official_only'), f'{wp_id}.official_only')

        raw_coords = entry.get('coordinates')
        coord_obj: KB33Coordinate | None = None
        if raw_coords is not None:
            if not isinstance(raw_coords, Mapping):
                raise AudioGuideError(f'kb33_invalid_coordinates: {wp_id}')
            lat_f, lng_f = validate_coordinate(raw_coords.get('lat'), raw_coords.get('lng'))
            gcj_lat, gcj_lng = wgs84_to_gcj02(lat_f, lng_f)
            coord_obj = KB33Coordinate(
                lat=lat_f,
                lng=lng_f,
                crs=raw_coords.get('crs'),  # type: ignore[arg-type]
                license=raw_coords.get('license'),  # type: ignore[arg-type]
                source=str(raw_coords.get('source', '')),
                gcj02_lat=gcj_lat,
                gcj02_lng=gcj_lng,
            )

        raw_off_srcs = entry.get('official_sources')
        if not isinstance(raw_off_srcs, list) or not raw_off_srcs:
            raise AudioGuideComplianceError(f'kb33_missing_official_sources: {wp_id}')
        off_srcs: list[str] = []
        for u in raw_off_srcs:
            host = _extract_https_host(u)
            if host not in _ALLOWED_KB33_OFFICIAL_SOURCE_HOSTS:
                raise AudioGuideComplianceError(f'kb33_unverified_official_source_host: {host!r}')
            off_srcs.append(u.strip())

        raw_srcs = entry.get('sources')
        if not isinstance(raw_srcs, list) or not raw_srcs:
            raise AudioGuideComplianceError(f'kb33_missing_sources: {wp_id}')
        src_records = tuple(
            KB33SourceRecord(
                url=str(s.get('url', '')).strip(),
                publisher=str(s.get('publisher', '')).strip(),
                tier=str(s.get('tier', '')).strip(),
                excerpt=str(s.get('excerpt', '')).strip(),
            )
            for s in raw_srcs
            if isinstance(s, Mapping)
        )
        if len(src_records) != len(raw_srcs) or set(off_srcs) != {s.url for s in src_records}:
            raise AudioGuideComplianceError(f'kb33_sources_mismatch: {wp_id}')

        wp = KB33Waypoint(
            entry_id=str(entry.get('id', '')),
            waypoint_id=wp_id,
            tour_id=tour_id,
            subtopic=str(entry.get('subtopic', '')),
            city=expected_city,
            order=order,
            place_id=entry.get('place_id') if isinstance(entry.get('place_id'), str) else None,
            candidate_place_id=(
                entry.get('candidate_place_id') if isinstance(entry.get('candidate_place_id'), str) else None
            ),
            title_en=str(entry.get('title_en', '')).strip(),
            title_zh=str(entry.get('title_zh', '')).strip(),
            summary_en=str(entry.get('summary_en', '')).strip(),
            summary_zh=str(entry.get('summary_zh', '')).strip(),
            coordinates=coord_obj,
            trigger_radius_m=radius,
            estimated_listen_sec=listen_sec,
            walking_cue_en=str(entry.get('walking_cue_en', '')).strip(),
            walking_cue_zh=str(entry.get('walking_cue_zh', '')).strip(),
            script_en=str(entry.get('script_en', '')).strip(),
            script_zh=str(entry.get('script_zh', '')).strip(),
            insider_fact_or_story_en=str(entry.get('insider_fact_or_story_en', '')).strip(),
            family_kid_hook_en=str(entry.get('family_kid_hook_en', '')).strip(),
            photo_spot_tip_en=str(entry.get('photo_spot_tip_en', '')).strip(),
            applicability=_freeze_kb33_value(entry.get('applicability', {})),
            official_sources=tuple(off_srcs),
            sources=src_records,
            evidence_type='official_fact',
            source_tier=str(entry.get('source_tier', '')),
            confidence=str(entry.get('confidence', '')),
            update_cadence=str(entry.get('update_cadence', '')),
            partner_links=False,
            official_only=official_only,
            ticket_included=False,
            checked_on=str(entry.get('checked_on', '')),
            expires_on=str(entry.get('expires_on', '')),
        )
        if not wp.title_en or not wp.title_zh or not wp.script_en or not wp.script_zh:
            raise AudioGuideError(f'kb33_blank_bilingual_script: {wp_id}')
        waypoints_by_tour.setdefault(tour_id, []).append(wp)
        all_waypoints.append(wp)

    parsed_tours: list[KB33Tour] = []
    seen_tour_ids: set[str] = set()
    for t in raw_tours:
        if not isinstance(t, Mapping):
            raise AudioGuideError(f'kb33_invalid_tour_object: {source_name}')
        tid = t.get('tour_id')
        if not isinstance(tid, str) or not _KB33_TOUR_ID_RE.fullmatch(tid) or tid in seen_tour_ids:
            raise AudioGuideError(f'kb33_invalid_or_duplicate_tour_id: {tid!r}')
        seen_tour_ids.add(tid)
        if t.get('city') != expected_city:
            raise AudioGuideError(f'kb33_tour_city_mismatch: {tid}')
        if t.get('partner_links') is not False or t.get('ticket_included') is not False:
            raise AudioGuideComplianceError(f'kb33_tour_adr0018_violation: {tid}')
        official_only_venue = _validate_bool_flag(t.get('official_only_venue'), f'{tid}.official_only_venue')
        if tid in _KB33_MANDATORY_OFFICIAL_ONLY_TOURS and not official_only_venue:
            raise AudioGuideComplianceError(f'kb33_mandatory_official_only_venue_violation: {tid}')

        raw_t_srcs = t.get('official_sources')
        if not isinstance(raw_t_srcs, list) or not raw_t_srcs:
            raise AudioGuideComplianceError(f'kb33_tour_missing_official_sources: {tid}')
        t_srcs: list[str] = []
        for u in raw_t_srcs:
            host = _extract_https_host(u)
            if host not in _ALLOWED_KB33_OFFICIAL_SOURCE_HOSTS:
                raise AudioGuideComplianceError(f'kb33_tour_unverified_source_host: {host!r}')
            t_srcs.append(u.strip())

        portal_url = KB33_TOUR_OFFICIAL_PORTALS.get(tid, t_srcs[0])
        portal_host = _extract_https_host(portal_url)
        if portal_host not in _ALLOWED_OFFICIAL_URL_HOSTS:
            raise AudioGuideComplianceError(f'kb33_tour_unverified_portal_host: {portal_host!r}')

        tour_wps = sorted(waypoints_by_tour.get(tid, ()), key=lambda w: w.order)
        if not tour_wps:
            raise AudioGuideError(f'kb33_tour_has_no_waypoints: {tid}')
        if [w.order for w in tour_wps] != list(range(1, len(tour_wps) + 1)):
            raise AudioGuideError(f'kb33_tour_non_contiguous_orders: {tid}')
        if official_only_venue and not any(w.official_only for w in tour_wps):
            raise AudioGuideComplianceError(f'kb33_tour_waypoint_official_only_mismatch: {tid}')
        if t.get('waypoint_count') != len(tour_wps):
            raise AudioGuideError(f'kb33_tour_waypoint_count_mismatch: {tid}')
        actual_audio_sec = sum(w.estimated_listen_sec for w in tour_wps)
        if t.get('total_audio_sec') != actual_audio_sec:
            raise AudioGuideError(f'kb33_tour_audio_sec_mismatch: {tid}')

        mobility = str(t.get('mobility_mode', ''))
        difficulty = str(t.get('difficulty', ''))
        if mobility not in KB33_MOBILITY_MODE_LABELS_I18N:
            raise AudioGuideError(f'kb33_unsupported_mobility_mode: {mobility!r}')
        if difficulty not in KB33_DIFFICULTY_LABELS_I18N:
            raise AudioGuideError(f'kb33_unsupported_difficulty: {difficulty!r}')

        rec_duration = t.get('recommended_duration_min')
        if type(rec_duration) is not int or rec_duration <= 0:
            raise AudioGuideError(f'kb33_invalid_recommended_duration_min: {tid}')
        walk_km = _validate_finite_float(t.get('walking_distance_km'), f'{tid}.walking_distance_km')
        if walk_km < 0.0:
            raise AudioGuideError(f'kb33_negative_walking_distance_km: {tid}')

        parsed_tours.append(KB33Tour(
            tour_id=tid,
            city=expected_city,
            city_adcode=AUDIO_GUIDE_CITY_ADCODES[expected_city],
            title_en=str(t.get('title_en', '')).strip(),
            title_zh=str(t.get('title_zh', '')).strip(),
            subtitle_en=str(t.get('subtitle_en', '')).strip(),
            subtitle_zh=str(t.get('subtitle_zh', '')).strip(),
            primary_place_id=t.get('primary_place_id') if isinstance(t.get('primary_place_id'), str) else None,
            official_only_venue=official_only_venue,
            partner_links=False,
            ticket_included=False,
            ticket_notice_en=str(t.get('ticket_notice_en', '')).strip(),
            ticket_notice_zh=str(t.get('ticket_notice_zh', '')).strip(),
            recommended_duration_min=rec_duration,
            walking_distance_km=walk_km,
            mobility_mode=mobility,
            difficulty=difficulty,
            waypoint_count=len(tour_wps),
            total_audio_sec=actual_audio_sec,
            start_point_en=str(t.get('start_point_en', '')).strip(),
            start_point_zh=str(t.get('start_point_zh', '')).strip(),
            end_point_en=str(t.get('end_point_en', '')).strip(),
            end_point_zh=str(t.get('end_point_zh', '')).strip(),
            official_portal_url=portal_url,
            official_sources=tuple(t_srcs),
            waypoints=tuple(tour_wps),
        ))

    if set(waypoints_by_tour.keys()) != seen_tour_ids:
        raise AudioGuideError(f'kb33_orphan_waypoints_in_pack: {source_name}')

    return KB33CityPack(
        pack_id=str(doc.get('pack_id', '')),
        city=expected_city,
        city_adcode=AUDIO_GUIDE_CITY_ADCODES[expected_city],
        city_en=str(doc.get('city_en', '')),
        city_zh=str(doc.get('city_zh', '')),
        checked_on=str(doc.get('checked_on', '')),
        expires_on=str(doc.get('expires_on', '')),
        sha256=sha256,
        compliance=_freeze_kb33_value(comp),
        tours=tuple(parsed_tours),
        waypoints=tuple(all_waypoints),
    )


def _parse_kb33_i18n_sidecar(
    raw_bytes: bytes,
    source_name: str,
    expected_lang: str,
    expected_tour_ids: frozenset[str],
    tours_by_id: Mapping[str, KB33Tour],
    waypoints_by_id: Mapping[str, KB33Waypoint],
) -> KB33I18nSidecar:
    sha256 = hashlib.sha256(raw_bytes).hexdigest()
    doc = _load_json_no_duplicates_bytes(raw_bytes, source_name)

    if (
        doc.get('version') != 1
        or doc.get('schema_version') != KB33_I18N_SIDECAR_SCHEMA_VERSION
        or doc.get('domain') != 'audio_guides_i18n'
        or doc.get('language') != expected_lang
    ):
        raise AudioGuideError(f'kb33_i18n_invalid_header: {source_name}')

    tts_locale = str(doc.get('tts_locale', '')).strip()
    if tts_locale != TTS_LOCALE_BY_LANGUAGE[expected_lang]:
        raise AudioGuideError(f'kb33_i18n_tts_locale_mismatch: {source_name}: {tts_locale!r}')

    comp = doc.get('compliance')
    if (
        not isinstance(comp, Mapping)
        or comp.get('adr_0018_compliant') is not True
        or comp.get('partner_links') is not False
        or comp.get('ticket_included') is not False
        or comp.get('medical_claims') is not False
    ):
        raise AudioGuideComplianceError(f'kb33_i18n_compliance_violation: {source_name}')
    disclosure = str(comp.get('commercial_disclosure', '')).strip()
    if not disclosure:
        raise AudioGuideComplianceError(f'kb33_i18n_blank_disclosure: {source_name}')

    _validate_kb33_text_compliance(doc)

    raw_tours = doc.get('tours')
    raw_wps = doc.get('waypoints')
    if not isinstance(raw_tours, list) or not isinstance(raw_wps, list):
        raise AudioGuideError(f'kb33_i18n_missing_tours_or_waypoints: {source_name}')

    parsed_tours: dict[str, KB33I18nTourOverlay] = {}
    for t in raw_tours:
        if not isinstance(t, Mapping):
            raise AudioGuideError(f'kb33_i18n_invalid_tour: {source_name}')
        tid = t.get('tour_id')
        if not isinstance(tid, str) or tid not in expected_tour_ids or tid in parsed_tours:
            raise AudioGuideError(f'kb33_i18n_unexpected_or_duplicate_tour: {tid!r}')
        master_tour = tours_by_id.get(tid)
        if master_tour is None or t.get('city') != master_tour.city or t.get('waypoint_count') != master_tour.waypoint_count:
            raise AudioGuideError(f'kb33_i18n_tour_master_mismatch: {tid}')
        if t.get('partner_links') is not False or t.get('ticket_included') is not False:
            raise AudioGuideComplianceError(f'kb33_i18n_tour_adr0018_violation: {tid}')
        if t.get('official_only_venue') != master_tour.official_only_venue:
            raise AudioGuideComplianceError(f'kb33_i18n_tour_official_only_mismatch: {tid}')
        raw_srcs = t.get('official_sources')
        if not isinstance(raw_srcs, list) or not raw_srcs:
            raise AudioGuideComplianceError(f'kb33_i18n_tour_missing_sources: {tid}')
        for u in raw_srcs:
            host = _extract_https_host(u)
            if host not in _ALLOWED_KB33_OFFICIAL_SOURCE_HOSTS:
                raise AudioGuideComplianceError(f'kb33_i18n_unverified_source_host: {host!r}')
        overlay = KB33I18nTourOverlay(
            tour_id=tid,
            language=expected_lang,
            title=str(t.get('title', '')).strip(),
            subtitle=str(t.get('subtitle', '')).strip(),
            ticket_notice=str(t.get('ticket_notice', '')).strip(),
            start_point=str(t.get('start_point', '')).strip(),
            end_point=str(t.get('end_point', '')).strip(),
            commercial_disclosure=disclosure,
        )
        if not all((overlay.title, overlay.subtitle, overlay.ticket_notice, overlay.start_point, overlay.end_point)):
            raise AudioGuideError(f'kb33_i18n_blank_tour_field: {tid}')
        parsed_tours[tid] = overlay

    if set(parsed_tours.keys()) != set(expected_tour_ids):
        raise AudioGuideError(f'kb33_i18n_incomplete_flagship_tours: {source_name}')

    expected_wp_ids = {
        wid for wid, wp in waypoints_by_id.items() if wp.tour_id in expected_tour_ids
    }
    parsed_wps: dict[str, KB33I18nWaypointOverlay] = {}
    for wp in raw_wps:
        if not isinstance(wp, Mapping):
            raise AudioGuideError(f'kb33_i18n_invalid_waypoint: {source_name}')
        wid = wp.get('waypoint_id')
        if not isinstance(wid, str) or wid not in expected_wp_ids or wid in parsed_wps:
            raise AudioGuideError(f'kb33_i18n_unexpected_or_duplicate_waypoint: {wid!r}')
        master_wp = waypoints_by_id[wid]
        if (
            wp.get('master_entry_id') != master_wp.entry_id
            or wp.get('tour_id') != master_wp.tour_id
            or wp.get('city') != master_wp.city
            or wp.get('order') != master_wp.order
            or wp.get('estimated_listen_sec') != master_wp.estimated_listen_sec
        ):
            raise AudioGuideError(f'kb33_i18n_waypoint_master_mismatch: {wid}')
        if wp.get('partner_links') is not False or wp.get('ticket_included') is not False:
            raise AudioGuideComplianceError(f'kb33_i18n_waypoint_adr0018_violation: {wid}')
        if wp.get('evidence_type') != 'official_fact':
            raise AudioGuideComplianceError(f'kb33_i18n_waypoint_evidence_violation: {wid}')
        raw_wp_srcs = wp.get('official_sources')
        if not isinstance(raw_wp_srcs, list) or not raw_wp_srcs:
            raise AudioGuideComplianceError(f'kb33_i18n_waypoint_missing_sources: {wid}')
        for u in raw_wp_srcs:
            host = _extract_https_host(u)
            if host not in _ALLOWED_KB33_OFFICIAL_SOURCE_HOSTS:
                raise AudioGuideComplianceError(f'kb33_i18n_unverified_source_host: {host!r}')
        wp_overlay = KB33I18nWaypointOverlay(
            waypoint_id=wid,
            tour_id=master_wp.tour_id,
            language=expected_lang,
            title=str(wp.get('title', '')).strip(),
            summary=str(wp.get('summary', '')).strip(),
            walking_cue=str(wp.get('walking_cue', '')).strip(),
            script=str(wp.get('script', '')).strip(),
            insider_fact_or_story=str(wp.get('insider_fact_or_story', '')).strip(),
            family_kid_hook=str(wp.get('family_kid_hook', '')).strip(),
            photo_spot_tip=str(wp.get('photo_spot_tip', '')).strip(),
        )
        if not all((
            wp_overlay.title,
            wp_overlay.summary,
            wp_overlay.walking_cue,
            wp_overlay.script,
            wp_overlay.insider_fact_or_story,
            wp_overlay.family_kid_hook,
            wp_overlay.photo_spot_tip,
        )):
            raise AudioGuideError(f'kb33_i18n_blank_waypoint_field: {wid}')
        parsed_wps[wid] = wp_overlay

    if set(parsed_wps.keys()) != expected_wp_ids:
        raise AudioGuideError(f'kb33_i18n_incomplete_flagship_waypoints: {source_name}')

    pack_id = str(doc.get('pack_id', ''))
    return KB33I18nSidecar(
        language=expected_lang,
        tts_locale=tts_locale,
        pack_id=pack_id,
        sha256=sha256,
        commercial_disclosure=disclosure,
        tours_by_id=MappingProxyType(parsed_tours),
        waypoints_by_id=MappingProxyType(parsed_wps),
        pack_ids=(pack_id,),
        file_digests=MappingProxyType({source_name: sha256}),
    )


def _load_kb33_corpus_uncached(root: Path, *, require_index: bool = True) -> KB33AudioGuideCorpus:
    if root.is_symlink():
        raise AudioGuideError(f'kb33_symlink_not_allowed: {root}')
    resolved_root = root.resolve()
    if not resolved_root.is_dir():
        raise AudioGuideError(f'kb33_audio_guides_root_not_found: {root}')

    city_packs: dict[str, KB33CityPack] = {}
    all_tours: list[KB33Tour] = []
    tours_by_id: dict[str, KB33Tour] = {}
    waypoints_by_id: dict[str, KB33Waypoint] = {}

    for city in AUDIO_GUIDE_CITIES:
        filename = f'{city}-audio-guide.v1.json'
        raw_bytes = _read_regular_kb33_file_bytes(root, resolved_root, filename)
        pack = _parse_kb33_city_pack(raw_bytes, filename, city)
        city_packs[city] = pack
        for tour in pack.tours:
            if tour.tour_id in tours_by_id:
                raise AudioGuideError(f'kb33_duplicate_tour_id_across_cities: {tour.tour_id}')
            tours_by_id[tour.tour_id] = tour
            all_tours.append(tour)
            for wp in tour.waypoints:
                if wp.waypoint_id in waypoints_by_id:
                    raise AudioGuideError(f'kb33_duplicate_waypoint_id_across_cities: {wp.waypoint_id}')
                waypoints_by_id[wp.waypoint_id] = wp

    # Load and strictly verify all 24 flagship broadcast i18n sidecars (4 waves × 6 languages) via O_RDONLY | O_NOFOLLOW.
    i18n_sidecars: dict[str, KB33I18nSidecar] = {}
    sidecar_records_by_file: dict[str, tuple[str, int]] = {}
    for lang in FLAGSHIP_I18N_SIDECAR_LOCALES:
        merged_tours: dict[str, KB33I18nTourOverlay] = {}
        merged_wps: dict[str, KB33I18nWaypointOverlay] = {}
        lang_pack_ids: list[str] = []
        lang_file_digests: dict[str, str] = {}
        primary_disclosure = ''
        for prefix, expected_tour_ids in FLAGSHIP_I18N_SIDECAR_GROUPS:
            sidecar_filename = f'{prefix}.{lang}.v1.json'
            sidecar_bytes = _read_regular_kb33_file_bytes(root, resolved_root, sidecar_filename)
            parsed = _parse_kb33_i18n_sidecar(
                sidecar_bytes, sidecar_filename, lang, expected_tour_ids, tours_by_id, waypoints_by_id
            )
            if not primary_disclosure:
                primary_disclosure = parsed.commercial_disclosure
            lang_pack_ids.append(parsed.pack_id)
            lang_file_digests[sidecar_filename] = parsed.sha256
            sidecar_records_by_file[sidecar_filename] = (parsed.sha256, len(parsed.waypoints_by_id))
            for tid, tov in parsed.tours_by_id.items():
                if tid in merged_tours:
                    raise AudioGuideError(f'kb33_i18n_duplicate_tour_across_waves: {tid}')
                merged_tours[tid] = tov
            for wid, wov in parsed.waypoints_by_id.items():
                if wid in merged_wps:
                    raise AudioGuideError(f'kb33_i18n_duplicate_waypoint_across_waves: {wid}')
                merged_wps[wid] = wov
        lang_combined_sha = hashlib.sha256(
            '\n'.join(f'{fn}:{lang_file_digests[fn]}' for fn in sorted(lang_file_digests)).encode('utf-8')
        ).hexdigest()
        i18n_sidecars[lang] = KB33I18nSidecar(
            language=lang,
            tts_locale=TTS_LOCALE_BY_LANGUAGE[lang],
            pack_id=lang_pack_ids[0],
            sha256=lang_combined_sha,
            commercial_disclosure=primary_disclosure,
            tours_by_id=MappingProxyType(merged_tours),
            waypoints_by_id=MappingProxyType(merged_wps),
            pack_ids=tuple(lang_pack_ids),
            file_digests=MappingProxyType(lang_file_digests),
        )

    geofence_stops: list[AudioGuideStop] = []
    for tour in all_tours:
        for wp in tour.waypoints:
            overlays = {
                lang: sidecar.waypoints_by_id[wp.waypoint_id]
                for lang, sidecar in i18n_sidecars.items()
                if wp.waypoint_id in sidecar.waypoints_by_id
            }
            stop = wp.to_geofence_stop(i18n_overlays=overlays)
            if stop is not None:
                geofence_stops.append(stop)

    corpus_sha256 = hashlib.sha256(
        '\n'.join(
            f'{city}-audio-guide.v1.json:{city_packs[city].sha256}'
            for city in sorted(AUDIO_GUIDE_CITIES)
        ).encode('utf-8')
    ).hexdigest()
    i18n_sha256 = hashlib.sha256(
        '\n'.join(
            f'{fname}:{sidecar_records_by_file[fname][0]}'
            for fname in sorted(sidecar_records_by_file)
        ).encode('utf-8')
    ).hexdigest()

    # Fail-closed integrity check against index.v1.json (mandatory by default; always validated if present).
    index_candidate = root / 'index.v1.json'
    if index_candidate.is_symlink():
        raise AudioGuideError('kb33_symlink_not_allowed: index.v1.json')
    if index_candidate.exists():
        idx_bytes = _read_regular_kb33_file_bytes(root, resolved_root, 'index.v1.json')
        idx_doc = _load_json_no_duplicates_bytes(idx_bytes, 'index.v1.json')
        if idx_doc.get('corpus_sha256') != corpus_sha256:
            raise AudioGuideError('kb33_index_corpus_sha256_mismatch')
        if idx_doc.get('i18n_sha256') != i18n_sha256:
            raise AudioGuideError('kb33_index_i18n_sha256_mismatch')
        if idx_doc.get('total_tours') != len(all_tours) or idx_doc.get('total_waypoints') != len(waypoints_by_id):
            raise AudioGuideError('kb33_index_count_mismatch')
        idx_cities = idx_doc.get('cities')
        if not isinstance(idx_cities, list) or len(idx_cities) != len(AUDIO_GUIDE_CITIES):
            raise AudioGuideError('kb33_index_cities_mismatch')
        by_file = {c.get('file'): c for c in idx_cities if isinstance(c, Mapping)}
        for city in AUDIO_GUIDE_CITIES:
            rec = by_file.get(f'{city}-audio-guide.v1.json')
            if (
                not isinstance(rec, Mapping)
                or rec.get('sha256') != city_packs[city].sha256
                or rec.get('tours') != len(city_packs[city].tours)
                or rec.get('waypoints') != len(city_packs[city].waypoints)
            ):
                raise AudioGuideError(f'kb33_index_city_entry_mismatch: {city}')
        idx_sidecars = idx_doc.get('i18n_sidecars')
        if not isinstance(idx_sidecars, list) or len(idx_sidecars) != len(sidecar_records_by_file):
            raise AudioGuideError('kb33_index_i18n_sidecars_mismatch')
        sidecars_by_file = {s.get('file'): s for s in idx_sidecars if isinstance(s, Mapping)}
        for fname, (expected_sha, expected_wps) in sidecar_records_by_file.items():
            srec = sidecars_by_file.get(fname)
            if (
                not isinstance(srec, Mapping)
                or srec.get('sha256') != expected_sha
                or srec.get('waypoints') != expected_wps
            ):
                raise AudioGuideError(f'kb33_index_i18n_entry_mismatch: {fname}')
    elif require_index:
        raise AudioGuideError('kb33_missing_index_manifest')

    return KB33AudioGuideCorpus(
        root=resolved_root,
        corpus_sha256=corpus_sha256,
        i18n_sha256=i18n_sha256,
        checked_on=city_packs['beijing'].checked_on,
        expires_on=city_packs['beijing'].expires_on,
        city_packs=MappingProxyType(city_packs),
        tours=tuple(all_tours),
        tours_by_id=MappingProxyType(tours_by_id),
        waypoints_by_id=MappingProxyType(waypoints_by_id),
        geofence_stops=tuple(geofence_stops),
        i18n_sidecars=MappingProxyType(i18n_sidecars),
    )


@lru_cache(maxsize=1)
def _load_default_kb33_corpus_cached() -> KB33AudioGuideCorpus:
    """Process-level cache strictly scoped to the trusted default production corpus root."""
    return _load_kb33_corpus_uncached(DEFAULT_KB33_AUDIO_GUIDES_ROOT, require_index=True)


def load_kb33_audio_guide_corpus(
    *,
    root: Path | None = None,
    require_index: bool = True,
) -> KB33AudioGuideCorpus:
    """Load and verify the frozen 15-city + 15-flagship true 8-language audio guide corpus (zero network, fail-closed).

    Only the default trusted production root uses the process-level cache; any custom `root` bypasses
    the global cache to prevent cache poisoning or eviction.
    """
    req_idx = _validate_bool_flag(require_index, 'require_index')
    if root is None and req_idx:
        return _load_default_kb33_corpus_cached()
    target = DEFAULT_KB33_AUDIO_GUIDES_ROOT if root is None else Path(root)
    if target.is_symlink():
        raise AudioGuideError(f'kb33_symlink_not_allowed: {target}')
    if req_idx and target.resolve() == DEFAULT_KB33_AUDIO_GUIDES_ROOT.resolve():
        return _load_default_kb33_corpus_cached()
    return _load_kb33_corpus_uncached(target, require_index=req_idx)


def _resolve_kb33_script_locale(
    ui_locale: str,
    *,
    tour_id: str | None = None,
    i18n_sidecars: Mapping[str, KB33I18nSidecar] | None = None,
) -> tuple[str, bool]:
    if ui_locale == 'zh':
        return 'zh', False
    if ui_locale == 'en':
        return 'en', False
    if tour_id is not None and i18n_sidecars is not None:
        sidecar = i18n_sidecars.get(ui_locale)
        if sidecar is not None and tour_id in sidecar.tours_by_id:
            return ui_locale, False
    return 'en', True


def _serialize_kb33_waypoint(
    wp: KB33Waypoint,
    ui_locale: str,
    *,
    is_unlocked: bool,
    i18n_sidecars: Mapping[str, KB33I18nSidecar] | None = None,
) -> dict[str, Any]:
    script_locale, is_script_fallback = _resolve_kb33_script_locale(
        ui_locale, tour_id=wp.tour_id, i18n_sidecars=i18n_sidecars
    )
    overlay: KB33I18nWaypointOverlay | None = None
    if script_locale not in ('en', 'zh') and i18n_sidecars is not None:
        sidecar = i18n_sidecars.get(script_locale)
        if sidecar is not None:
            overlay = sidecar.waypoints_by_id.get(wp.waypoint_id)
        if overlay is None:
            script_locale, is_script_fallback = 'en', True

    accessible = wp.is_preview or is_unlocked
    is_zh = script_locale == 'zh'
    coord_payload: dict[str, Any] | None = None
    if wp.coordinates is not None:
        coord_payload = {
            'wgs84': {
                'latitude': wp.coordinates.lat,
                'longitude': wp.coordinates.lng,
                'crs': wp.coordinates.crs,
                'license': wp.coordinates.license,
                'source': wp.coordinates.source,
            },
            'gcj02': {
                'latitude': wp.coordinates.gcj02_lat,
                'longitude': wp.coordinates.gcj02_lng,
                'system': 'gcj02',
            },
        }

    resolved_title = overlay.title if overlay is not None else (wp.title_zh if is_zh else wp.title_en)
    resolved_summary = overlay.summary if overlay is not None else (wp.summary_zh if is_zh else wp.summary_en)
    resolved_cue = overlay.walking_cue if overlay is not None else (wp.walking_cue_zh if is_zh else wp.walking_cue_en)
    resolved_script = overlay.script if overlay is not None else (wp.script_zh if is_zh else wp.script_en)
    resolved_insider = overlay.insider_fact_or_story if overlay is not None else wp.insider_fact_or_story_en
    resolved_family = overlay.family_kid_hook if overlay is not None else wp.family_kid_hook_en
    resolved_photo = overlay.photo_spot_tip if overlay is not None else wp.photo_spot_tip_en

    available_locales = (
        list(SUPPORTED_AUDIO_GUIDE_LOCALES)
        if (i18n_sidecars is not None and wp.tour_id in FLAGSHIP_8LANG_TOUR_IDS and all(
            loc in i18n_sidecars and wp.waypoint_id in i18n_sidecars[loc].waypoints_by_id
            for loc in FLAGSHIP_I18N_SIDECAR_LOCALES
        ))
        else ['en', 'zh']
    )

    return {
        'entry_id': wp.entry_id,
        'waypoint_id': wp.waypoint_id,
        'tour_id': wp.tour_id,
        'city': wp.city,
        'order': wp.order,
        'place_id': wp.place_id,
        'candidate_place_id': wp.candidate_place_id,
        'is_preview': wp.is_preview,
        'locked': not accessible,
        'geofence_enabled': wp.geofence_enabled,
        'coordinates': coord_payload,
        'trigger_radius_meters': float(wp.trigger_radius_m),
        'exit_hysteresis_meters': KB33_DEFAULT_EXIT_HYSTERESIS_METERS,
        'duration_seconds': wp.estimated_listen_sec,
        'ui_locale': ui_locale,
        'script_locale': script_locale,
        'tts_locale': TTS_LOCALE_BY_LANGUAGE[script_locale],
        'available_script_locales': available_locales,
        'is_script_fallback': is_script_fallback,
        'title': resolved_title,
        'title_en': wp.title_en,
        'title_zh': wp.title_zh,
        'summary': resolved_summary,
        'summary_en': wp.summary_en,
        'summary_zh': wp.summary_zh,
        'walking_cue': resolved_cue,
        'walking_cue_en': wp.walking_cue_en,
        'walking_cue_zh': wp.walking_cue_zh,
        'script': resolved_script if accessible else None,
        'bilingual_scripts': {'en': wp.script_en, 'zh': wp.script_zh} if accessible else None,
        'insider_fact_or_story': resolved_insider if accessible else None,
        'family_kid_hook': resolved_family if accessible else None,
        'photo_spot_tip': resolved_photo if accessible else None,
        'insider_fact_or_story_en': wp.insider_fact_or_story_en if accessible else None,
        'family_kid_hook_en': wp.family_kid_hook_en if accessible else None,
        'photo_spot_tip_en': wp.photo_spot_tip_en if accessible else None,
        'applicability': _thaw_kb33_value(wp.applicability),
        'official_sources': list(wp.official_sources),
        'sources': [
            {
                'url': s.url,
                'publisher': s.publisher,
                'tier': s.tier,
                'excerpt': s.excerpt,
            }
            for s in wp.sources
        ],
        'evidence_type': wp.evidence_type,
        'source_tier': wp.source_tier,
        'confidence': wp.confidence,
        'official_only': wp.official_only,
        'partner_links': wp.partner_links,
        'ticket_included': wp.ticket_included,
        'checked_on': wp.checked_on,
        'expires_on': wp.expires_on,
    }


def _serialize_kb33_tour(
    tour: KB33Tour,
    city_pack: KB33CityPack,
    ui_locale: str,
    *,
    is_unlocked: bool,
    include_waypoints: bool,
    i18n_sidecars: Mapping[str, KB33I18nSidecar] | None = None,
) -> dict[str, Any]:
    script_locale, is_script_fallback = _resolve_kb33_script_locale(
        ui_locale, tour_id=tour.tour_id, i18n_sidecars=i18n_sidecars
    )
    sidecar: KB33I18nSidecar | None = None
    tour_overlay: KB33I18nTourOverlay | None = None
    if script_locale not in ('en', 'zh') and i18n_sidecars is not None:
        sidecar = i18n_sidecars.get(script_locale)
        if sidecar is not None:
            tour_overlay = sidecar.tours_by_id.get(tour.tour_id)
        if tour_overlay is None:
            script_locale, is_script_fallback = 'en', True
            sidecar = None

    is_zh = script_locale == 'zh'
    available_locales = (
        list(SUPPORTED_AUDIO_GUIDE_LOCALES)
        if (i18n_sidecars is not None and tour.tour_id in FLAGSHIP_8LANG_TOUR_IDS and all(
            loc in i18n_sidecars and tour.tour_id in i18n_sidecars[loc].tours_by_id
            for loc in FLAGSHIP_I18N_SIDECAR_LOCALES
        ))
        else ['en', 'zh']
    )

    payload: dict[str, Any] = {
        'schema': KB33_AUDIO_GUIDE_SCHEMA_VERSION,
        'tour_id': tour.tour_id,
        'pack_id': city_pack.pack_id,
        'city': tour.city,
        'city_adcode': tour.city_adcode,
        'city_name': _CITY_NAMES_BY_CITY[tour.city][ui_locale],
        'ui_locale': ui_locale,
        'script_locale': script_locale,
        'tts_locale': TTS_LOCALE_BY_LANGUAGE[script_locale],
        'available_script_locales': available_locales,
        'is_script_fallback': is_script_fallback,
        'script_fallback_notice': KB33_SCRIPT_FALLBACK_NOTICE_I18N[ui_locale] if is_script_fallback else None,
        'title': tour_overlay.title if tour_overlay is not None else (tour.title_zh if is_zh else tour.title_en),
        'title_en': tour.title_en,
        'title_zh': tour.title_zh,
        'subtitle': tour_overlay.subtitle if tour_overlay is not None else (tour.subtitle_zh if is_zh else tour.subtitle_en),
        'subtitle_en': tour.subtitle_en,
        'subtitle_zh': tour.subtitle_zh,
        'primary_place_id': tour.primary_place_id,
        'official_only_venue': tour.official_only_venue,
        'official_only': True,
        'partner_links': tour.partner_links,
        'ticket_included': tour.ticket_included,
        'includes_ticket': False,
        'official_ticket_url': tour.official_portal_url,
        'official_sources': list(tour.official_sources),
        'ticket_notice': (
            tour_overlay.ticket_notice
            if tour_overlay is not None
            else (tour.ticket_notice_zh if is_zh else tour.ticket_notice_en)
        ),
        'ticket_notice_en': tour.ticket_notice_en,
        'ticket_notice_zh': tour.ticket_notice_zh,
        'commercial_disclosure': (
            tour_overlay.commercial_disclosure
            if tour_overlay is not None
            else (
                city_pack.compliance['commercial_disclosure_zh']
                if is_zh
                else city_pack.compliance['commercial_disclosure_en']
            )
        ),
        'independent_notice': INDEPENDENT_AUDIO_NOTICE_I18N[ui_locale],
        'privacy_notice': PRIVACY_ON_DEVICE_NOTICE_I18N[ui_locale],
        'preview_unlock_notice': PREVIEW_UNLOCK_NOTICE_I18N[ui_locale],
        'official_only_badge': (
            KB33_OFFICIAL_ONLY_BADGE_I18N[ui_locale]
            if tour.official_only_venue
            else KB33_TICKET_SEPARATE_BADGE_I18N[ui_locale]
        ),
        'recommended_duration_min': tour.recommended_duration_min,
        'walking_distance_km': tour.walking_distance_km,
        'mobility_mode': tour.mobility_mode,
        'mobility_label': KB33_MOBILITY_MODE_LABELS_I18N[tour.mobility_mode][ui_locale],
        'difficulty': tour.difficulty,
        'difficulty_label': KB33_DIFFICULTY_LABELS_I18N[tour.difficulty][ui_locale],
        'start_point': tour_overlay.start_point if tour_overlay is not None else (tour.start_point_zh if is_zh else tour.start_point_en),
        'end_point': tour_overlay.end_point if tour_overlay is not None else (tour.end_point_zh if is_zh else tour.end_point_en),
        'waypoint_count': tour.waypoint_count,
        'preview_waypoint_count': sum(1 for wp in tour.waypoints if wp.is_preview),
        'verified_coord_count': tour.verified_coord_count,
        'total_audio_sec': tour.total_audio_sec,
        'is_unlocked': is_unlocked,
        'adr_0018_attestation': dict(ADR_0018_AUDIO_ATTESTATION),
        'checked_on': city_pack.checked_on,
        'expires_on': city_pack.expires_on,
    }
    if include_waypoints:
        payload['waypoints'] = [
            _serialize_kb33_waypoint(
                wp,
                ui_locale,
                is_unlocked=is_unlocked,
                i18n_sidecars=i18n_sidecars,
            )
            for wp in tour.waypoints
        ]
    _validate_kb33_text_compliance(payload)
    return payload


def list_kb33_audio_tours(
    *,
    city: str | None = None,
    locale: str = 'en',
    is_unlocked: bool = False,
    include_waypoints: bool = False,
    enforce_switch: bool = False,
    env: Mapping[str, str] | None = None,
    root: Path | None = None,
) -> list[dict[str, Any]]:
    """List curated deep tours (39 tours across 15 cities; true 8-lang on all 15 city flagship routes). Fails closed when switch enforced."""
    unlocked = _validate_bool_flag(is_unlocked, 'is_unlocked')
    with_waypoints = _validate_bool_flag(include_waypoints, 'include_waypoints')
    if enforce_switch:
        require_audio_guide_enabled(env)
    corpus = load_kb33_audio_guide_corpus(root=root)
    ui_loc = normalize_audio_guide_locale(locale)

    if city is not None:
        norm_city = _validate_city_param(city)
        selected = corpus.city_packs[norm_city].tours
    else:
        selected = corpus.tours

    return [
        _serialize_kb33_tour(
            tour,
            corpus.city_packs[tour.city],
            ui_loc,
            is_unlocked=unlocked,
            include_waypoints=with_waypoints,
            i18n_sidecars=corpus.i18n_sidecars,
        )
        for tour in selected
    ]


def get_kb33_audio_tour(
    tour_id: str,
    *,
    locale: str = 'en',
    is_unlocked: bool = False,
    enforce_switch: bool = False,
    env: Mapping[str, str] | None = None,
    root: Path | None = None,
) -> dict[str, Any]:
    """Return one curated deep tour with all waypoints by `tour_id` (true 8-lang on all 15 flagship routes, safe EN fallback elsewhere)."""
    unlocked = _validate_bool_flag(is_unlocked, 'is_unlocked')
    if enforce_switch:
        require_audio_guide_enabled(env)
    norm_tour_id = _validate_tour_id_param(tour_id)
    corpus = load_kb33_audio_guide_corpus(root=root)
    tour = corpus.tours_by_id.get(norm_tour_id)
    if tour is None:
        raise AudioGuideError(f'unknown_kb33_audio_tour: {tour_id!r}')
    ui_loc = normalize_audio_guide_locale(locale)
    return _serialize_kb33_tour(
        tour,
        corpus.city_packs[tour.city],
        ui_loc,
        is_unlocked=unlocked,
        include_waypoints=True,
        i18n_sidecars=corpus.i18n_sidecars,
    )


def get_kb33_geofence_stops(
    *,
    city: str | None = None,
    tour_id: str | None = None,
    root: Path | None = None,
) -> tuple[AudioGuideStop, ...]:
    """Return immutable tuple of geofence-enabled waypoints projected locally (165 across 15 cities; HK/MO unshifted WGS-84)."""
    norm_city = _validate_city_param(city) if city is not None else None
    norm_tour_id = _validate_tour_id_param(tour_id) if tour_id is not None else None
    corpus = load_kb33_audio_guide_corpus(root=root)
    if norm_tour_id is not None:
        tour = corpus.tours_by_id.get(norm_tour_id)
        if tour is None:
            raise AudioGuideError(f'unknown_kb33_audio_tour: {tour_id!r}')
        if norm_city is not None and tour.city != norm_city:
            raise AudioGuideError(f'kb33_city_tour_conflict: city={norm_city!r} tour_id={tour.tour_id!r}')
        return tuple(
            stop
            for wp in tour.waypoints
            if (stop := wp.to_geofence_stop(
                i18n_overlays={
                    lang: sidecar.waypoints_by_id[wp.waypoint_id]
                    for lang, sidecar in corpus.i18n_sidecars.items()
                    if wp.waypoint_id in sidecar.waypoints_by_id
                }
            )) is not None
        )
    if norm_city is not None:
        return tuple(
            stop
            for wp in corpus.city_packs[norm_city].waypoints
            if (stop := wp.to_geofence_stop(
                i18n_overlays={
                    lang: sidecar.waypoints_by_id[wp.waypoint_id]
                    for lang, sidecar in corpus.i18n_sidecars.items()
                    if wp.waypoint_id in sidecar.waypoints_by_id
                }
            )) is not None
        )
    return corpus.geofence_stops


def build_audio_guide_offline_pack(
    city: str,
    *,
    locale: str = 'en',
    is_unlocked: bool = False,
    include_flagship_packs: bool = True,
    enforce_switch: bool = False,
    env: Mapping[str, str] | None = None,
    root: Path | None = None,
) -> dict[str, Any]:
    """Build a deterministic, checksummed offline city audio guide pack across any of the 15 cities."""
    unlocked = _validate_bool_flag(is_unlocked, 'is_unlocked')
    with_flagship = _validate_bool_flag(include_flagship_packs, 'include_flagship_packs')
    if enforce_switch:
        require_audio_guide_enabled(env)
    norm_city = _validate_city_param(city)

    ui_loc = normalize_audio_guide_locale(locale)
    corpus = load_kb33_audio_guide_corpus(root=root)
    city_pack = corpus.city_packs[norm_city]

    flagship = (
        list_audio_guide_packs(city=norm_city, locale=ui_loc, is_unlocked=unlocked)
        if with_flagship
        else []
    )
    tours = [
        _serialize_kb33_tour(
            tour,
            city_pack,
            ui_loc,
            is_unlocked=unlocked,
            include_waypoints=True,
            i18n_sidecars=corpus.i18n_sidecars,
        )
        for tour in city_pack.tours
    ]
    is_script_fallback = any(t['is_script_fallback'] for t in tours)
    script_loc = ui_loc if not is_script_fallback else ('zh' if ui_loc == 'zh' else 'en')

    geofence_anchors: list[dict[str, Any]] = []
    if with_flagship:
        for stop in get_all_geofence_stops(city=norm_city):
            geofence_anchors.append({
                'source': 'flagship',
                'stop_id': stop.stop_id,
                'pack_id': stop.pack_id,
                'place_id': stop.place_id,
                'is_preview': stop.is_preview,
                'gcj02': {'latitude': stop.latitude, 'longitude': stop.longitude, 'system': 'gcj02'},
                'wgs84': None,
                'trigger_radius_meters': stop.trigger_radius_meters,
                'exit_hysteresis_meters': stop.exit_hysteresis_meters,
            })
    for wp in city_pack.waypoints:
        if wp.coordinates is not None:
            geofence_anchors.append({
                'source': 'kb33',
                'stop_id': wp.waypoint_id,
                'pack_id': wp.tour_id,
                'place_id': wp.place_id,
                'candidate_place_id': wp.candidate_place_id,
                'is_preview': wp.is_preview,
                'gcj02': {
                    'latitude': wp.coordinates.gcj02_lat,
                    'longitude': wp.coordinates.gcj02_lng,
                    'system': 'gcj02',
                },
                'wgs84': {
                    'latitude': wp.coordinates.lat,
                    'longitude': wp.coordinates.lng,
                    'crs': wp.coordinates.crs,
                    'license': wp.coordinates.license,
                    'source': wp.coordinates.source,
                },
                'trigger_radius_meters': float(wp.trigger_radius_m),
                'exit_hysteresis_meters': KB33_DEFAULT_EXIT_HYSTERESIS_METERS,
            })

    bundle: dict[str, Any] = {
        'schema': KB33_OFFLINE_PACK_SCHEMA_VERSION,
        'city': norm_city,
        'city_adcode': AUDIO_GUIDE_CITY_ADCODES[norm_city],
        'city_name': _CITY_NAMES_BY_CITY[norm_city][ui_loc],
        'ui_locale': ui_loc,
        'script_locale': script_loc,
        'is_script_fallback': is_script_fallback,
        'is_unlocked': unlocked,
        'corpus_sha256': corpus.corpus_sha256,
        'i18n_sha256': corpus.i18n_sha256,
        'city_pack_sha256': city_pack.sha256,
        'checked_on': city_pack.checked_on,
        'expires_on': city_pack.expires_on,
        'compliance': _thaw_kb33_value(city_pack.compliance),
        'adr_0018_attestation': {
            **dict(ADR_0018_AUDIO_ATTESTATION),
            'official_only_tours': [t.tour_id for t in city_pack.tours if t.official_only_venue],
        },
        'notices': {
            'independent_notice': INDEPENDENT_AUDIO_NOTICE_I18N[ui_loc],
            'privacy_notice': PRIVACY_ON_DEVICE_NOTICE_I18N[ui_loc],
            'preview_unlock_notice': PREVIEW_UNLOCK_NOTICE_I18N[ui_loc],
            'official_only_badge': KB33_OFFICIAL_ONLY_BADGE_I18N[ui_loc],
            'ticket_separate_badge': KB33_TICKET_SEPARATE_BADGE_I18N[ui_loc],
            'script_fallback_notice': KB33_SCRIPT_FALLBACK_NOTICE_I18N[ui_loc] if is_script_fallback else None,
        },
        'summary': {
            'flagship_pack_count': len(flagship),
            'tour_count': len(tours),
            'flagship_8lang_tour_count': sum(1 for t in tours if t['tour_id'] in FLAGSHIP_8LANG_TOUR_IDS),
            'waypoint_count': len(city_pack.waypoints),
            'preview_waypoint_count': sum(1 for wp in city_pack.waypoints if wp.is_preview),
            'kb33_geofence_waypoint_count': sum(1 for wp in city_pack.waypoints if wp.coordinates is not None),
            'total_geofence_anchor_count': len(geofence_anchors),
            'total_kb33_audio_sec': sum(wp.estimated_listen_sec for wp in city_pack.waypoints),
        },
        'flagship_packs': flagship,
        'tours': tours,
        'geofence_anchors': geofence_anchors,
    }
    _validate_kb33_text_compliance(bundle)
    canonical = json.dumps(bundle, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode('utf-8')
    bundle['pack_sha256'] = hashlib.sha256(canonical).hexdigest()
    return bundle
