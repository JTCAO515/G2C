"""Closed taxonomy, canonical place allowlist (zero amap_id / zero coords), 8-lang display copy,
and ADR-0020 training-pool exclusion guards for Live Pulse (#2969 / #KB42).
"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from enum import Enum
import re
from typing import Any
from uuid import UUID, uuid5

SCHEMA_VERSION = 'live-pulse.1'
SUMMARY_VERSION = 'live-pulse-summary.1'
OVERLAY_VERSION = 'live-pulse-overlay.1'
PUBLIC_SNAPSHOT_VERSION = 'live-pulse-public-snapshot.1'
OPS_PROTOCOL_VERSION = 'OPS-LIVE-PULSE.1'
LIVE_PULSE_NO_TRAINING_CLAUSE = 'g2c_live_pulse_crowd_no_training'
MEDICAL_EMERGENCY_HOTLINE = '120'

# Shared RFC 4122 UUIDv5 namespace identical to `backend/cj_api/lio_v4/answer_block_v2.py`.
PLACE_REF_NAMESPACE: UUID = UUID('5e3d4c2b-1a0f-4e7d-8c6b-0f1e2d3c4b5a')

SUPPORTED_LOCALES: tuple[str, ...] = ('zh', 'en', 'fr', 'ja', 'ru', 'es', 'ko', 'de')

PLACE_ID_RE = re.compile(r'^pl_[a-z]{2,12}_[a-z0-9]+(_[a-z0-9]+)*$', re.ASCII)
FORBIDDEN_MAP_SOURCE_RE = re.compile(r'(?:amap|gaode|autonavi|osm|nominatim)', re.IGNORECASE)
EVENT_ID_RE = re.compile(r'^lpv_[0-9a-f]{32}$', re.ASCII)
ANOMALY_ID_RE = re.compile(r'^lpa_[0-9a-f]{32}$', re.ASCII)
CITY_SLUG_RE = re.compile(r'^[a-z]{2,24}$', re.ASCII)

PLACE_CATEGORIES: frozenset[str] = frozenset({
    'attraction',
    'food',
    'shopping',
    'hotel',
    'hub',
    'experience',
    'service',
})


class SignalType(str, Enum):
    FOREIGN_CARD_OK = 'foreign_card_ok'
    QUEUE_BAND = 'queue_band'
    PASSPORT_GATE_SMOOTH = 'passport_gate_smooth'
    ENGLISH_MENU_AVAILABLE = 'english_menu_available'
    VENUE_UNEXPECTEDLY_CLOSED = 'venue_unexpectedly_closed'
    WIFI_OR_SIGNAL_DEAD_ZONE = 'wifi_or_signal_dead_zone'


class SignalValue(str, Enum):
    CARD_OK = 'card_ok'
    ALIPAY_WECHAT_ONLY = 'alipay_wechat_only'
    CARD_FAILED = 'card_failed'
    LT_15M = 'lt_15m'
    M15_45M = '15_45m'
    GT_45M = 'gt_45m'
    DIRECT_SCAN_OK = 'direct_scan_ok'
    MANUAL_WINDOW_NEEDED = 'manual_window_needed'
    GATE_FRICTION = 'gate_friction'
    AVAILABLE = 'available'
    PICTURE_OR_QR_ONLY = 'picture_or_qr_only'
    CHINESE_ONLY = 'chinese_only'
    OPEN_CONFIRMED = 'open_confirmed'
    UNEXPECTEDLY_CLOSED = 'unexpectedly_closed'
    SIGNAL_OK = 'signal_ok'
    WEAK_OR_DEAD_ZONE = 'weak_or_dead_zone'


class TriggerSurface(str, Enum):
    SHOW_CARD_DISMISS = 'show_card_dismiss'
    MENU_ORDER_DISMISS = 'menu_order_dismiss'
    PLACE_PAGE_STRIP = 'place_page_strip'
    TRIPS_TODAY_CARD = 'trips_today_card'
    OFFLINE_OUTBOX_FLUSH = 'offline_outbox_flush'


class ProximityHint(str, Enum):
    AT_VENUE_LT_500M = 'at_venue_lt_500m'
    IN_CITY_SAME_DAY = 'in_city_same_day'
    UNKNOWN = 'unknown'


class BadgeState(str, Enum):
    INSUFFICIENT_DATA = 'insufficient_data'
    VERIFIED_CONSENSUS = 'verified_consensus'
    MIXED_SIGNAL = 'mixed_signal'
    ALERT_CAUTION = 'alert_caution'
    ADMIN_OVERRIDE_LOCKED = 'admin_override_locked'


class EventStatus(str, Enum):
    ACTIVE = 'active'
    UNDONE = 'undone'
    QUARANTINED = 'quarantined'


class AnomalyRuleCode(str, Enum):
    BURST_VOLUME_SPIKE = 'BURST_VOLUME_SPIKE'
    POLARITY_FLIP_SHOCK = 'POLARITY_FLIP_SHOCK'
    LOW_TRUST_COHORT_WAVE = 'LOW_TRUST_COHORT_WAVE'
    CRITICAL_CLOSURE_ALERT = 'CRITICAL_CLOSURE_ALERT'


class AnomalySeverity(str, Enum):
    P0 = 'P0'
    P1 = 'P1'
    P2 = 'P2'


class OpsAction(str, Enum):
    CONFIRM_ALERT = 'confirm_alert'
    DISMISS_AND_QUARANTINE = 'dismiss_and_quarantine'
    CLEAR_OVERRIDE = 'clear_override'
    LOCK_PLACE_COOLDOWN = 'lock_place_cooldown'


SIGNAL_VALUE_MATRIX: dict[SignalType, frozenset[SignalValue]] = {
    SignalType.FOREIGN_CARD_OK: frozenset({
        SignalValue.CARD_OK,
        SignalValue.ALIPAY_WECHAT_ONLY,
        SignalValue.CARD_FAILED,
    }),
    SignalType.QUEUE_BAND: frozenset({
        SignalValue.LT_15M,
        SignalValue.M15_45M,
        SignalValue.GT_45M,
    }),
    SignalType.PASSPORT_GATE_SMOOTH: frozenset({
        SignalValue.DIRECT_SCAN_OK,
        SignalValue.MANUAL_WINDOW_NEEDED,
        SignalValue.GATE_FRICTION,
    }),
    SignalType.ENGLISH_MENU_AVAILABLE: frozenset({
        SignalValue.AVAILABLE,
        SignalValue.PICTURE_OR_QR_ONLY,
        SignalValue.CHINESE_ONLY,
    }),
    SignalType.VENUE_UNEXPECTEDLY_CLOSED: frozenset({
        SignalValue.OPEN_CONFIRMED,
        SignalValue.UNEXPECTEDLY_CLOSED,
    }),
    SignalType.WIFI_OR_SIGNAL_DEAD_ZONE: frozenset({
        SignalValue.SIGNAL_OK,
        SignalValue.WEAK_OR_DEAD_ZONE,
    }),
}

SIGNAL_ALLOWED_CATEGORIES: dict[SignalType, frozenset[str]] = {
    SignalType.FOREIGN_CARD_OK: frozenset({'food', 'shopping', 'hotel', 'attraction', 'experience', 'service'}),
    SignalType.QUEUE_BAND: frozenset({'attraction', 'food', 'hub', 'experience', 'service'}),
    SignalType.PASSPORT_GATE_SMOOTH: frozenset({'attraction', 'hub', 'hotel', 'experience'}),
    SignalType.ENGLISH_MENU_AVAILABLE: frozenset({'food', 'experience', 'hotel', 'service'}),
    SignalType.VENUE_UNEXPECTEDLY_CLOSED: PLACE_CATEGORIES,
    SignalType.WIFI_OR_SIGNAL_DEAD_ZONE: PLACE_CATEGORIES,
}

# Overlay pill urgency order (higher urgency first).
SIGNAL_DISPLAY_PRIORITY: tuple[SignalType, ...] = (
    SignalType.VENUE_UNEXPECTEDLY_CLOSED,
    SignalType.QUEUE_BAND,
    SignalType.PASSPORT_GATE_SMOOTH,
    SignalType.FOREIGN_CARD_OK,
    SignalType.ENGLISH_MENU_AVAILABLE,
    SignalType.WIFI_OR_SIGNAL_DEAD_ZONE,
)


@dataclass(frozen=True)
class SignalSpec:
    signal_type: SignalType
    bucket_granularity: str
    half_life_seconds: int
    hard_ttl_seconds: int
    cooldown_seconds: int
    max_offline_age_seconds: int
    alert_values: frozenset[SignalValue] = frozenset()
    negative_values: frozenset[SignalValue] = frozenset()
    positive_values: frozenset[SignalValue] = frozenset()
    alert_half_life_seconds: int | None = None
    alert_ttl_seconds: int | None = None


SIGNAL_SPECS: dict[SignalType, SignalSpec] = {
    SignalType.FOREIGN_CARD_OK: SignalSpec(
        signal_type=SignalType.FOREIGN_CARD_OK,
        bucket_granularity='1d',
        half_life_seconds=30 * 86400,
        hard_ttl_seconds=90 * 86400,
        cooldown_seconds=30 * 86400,
        max_offline_age_seconds=86400,
        negative_values=frozenset({SignalValue.CARD_FAILED}),
        positive_values=frozenset({SignalValue.CARD_OK, SignalValue.ALIPAY_WECHAT_ONLY}),
    ),
    SignalType.QUEUE_BAND: SignalSpec(
        signal_type=SignalType.QUEUE_BAND,
        bucket_granularity='15m',
        half_life_seconds=90 * 60,        # 1.5h
        hard_ttl_seconds=3 * 3600,        # strict 3h hard expiry
        cooldown_seconds=3 * 3600,
        max_offline_age_seconds=1200,     # 20m offline queue TTL
        negative_values=frozenset({SignalValue.GT_45M}),
        positive_values=frozenset({SignalValue.LT_15M}),
    ),
    SignalType.PASSPORT_GATE_SMOOTH: SignalSpec(
        signal_type=SignalType.PASSPORT_GATE_SMOOTH,
        bucket_granularity='1h',
        half_life_seconds=14 * 86400,
        hard_ttl_seconds=45 * 86400,
        cooldown_seconds=7 * 86400,
        max_offline_age_seconds=86400,
        alert_values=frozenset({SignalValue.GATE_FRICTION}),
        negative_values=frozenset({SignalValue.GATE_FRICTION}),
        positive_values=frozenset({SignalValue.DIRECT_SCAN_OK, SignalValue.MANUAL_WINDOW_NEEDED}),
        alert_half_life_seconds=24 * 3600,
        alert_ttl_seconds=72 * 3600,
    ),
    SignalType.ENGLISH_MENU_AVAILABLE: SignalSpec(
        signal_type=SignalType.ENGLISH_MENU_AVAILABLE,
        bucket_granularity='1d',
        half_life_seconds=30 * 86400,
        hard_ttl_seconds=120 * 86400,
        cooldown_seconds=30 * 86400,
        max_offline_age_seconds=86400,
        negative_values=frozenset({SignalValue.CHINESE_ONLY}),
        positive_values=frozenset({SignalValue.AVAILABLE, SignalValue.PICTURE_OR_QR_ONLY}),
    ),
    SignalType.VENUE_UNEXPECTEDLY_CLOSED: SignalSpec(
        signal_type=SignalType.VENUE_UNEXPECTEDLY_CLOSED,
        bucket_granularity='15m',
        half_life_seconds=6 * 3600,       # 6h
        hard_ttl_seconds=24 * 3600,       # 24h
        cooldown_seconds=12 * 3600,
        max_offline_age_seconds=86400,
        alert_values=frozenset({SignalValue.UNEXPECTEDLY_CLOSED}),
        negative_values=frozenset({SignalValue.UNEXPECTEDLY_CLOSED}),
        positive_values=frozenset({SignalValue.OPEN_CONFIRMED}),
    ),
    SignalType.WIFI_OR_SIGNAL_DEAD_ZONE: SignalSpec(
        signal_type=SignalType.WIFI_OR_SIGNAL_DEAD_ZONE,
        bucket_granularity='1d',
        half_life_seconds=30 * 86400,
        hard_ttl_seconds=90 * 86400,
        cooldown_seconds=30 * 86400,
        max_offline_age_seconds=86400,
        negative_values=frozenset({SignalValue.WEAK_OR_DEAD_ZONE}),
        positive_values=frozenset({SignalValue.SIGNAL_OK}),
    ),
}


def validate_place_id(place_id: str) -> str:
    """Validate canonical G2C `pl_*` place_id and physically block map-vendor identifiers."""
    if not isinstance(place_id, str) or not (7 <= len(place_id) <= 96):
        raise ValueError('invalid_place_id')
    if FORBIDDEN_MAP_SOURCE_RE.search(place_id):
        raise ValueError('forbidden_map_vendor_identifier')
    if PLACE_ID_RE.fullmatch(place_id) is None:
        raise ValueError('invalid_place_id')
    return place_id


def place_ref_for(place_id: str) -> UUID:
    """Deterministic RFC 4122 UUIDv5 matching `AnswerBlock.v2` `place_ref`."""
    validate_place_id(place_id)
    return uuid5(PLACE_REF_NAMESPACE, f'g2c:place:{place_id}')


def validate_signal_pair(signal_type: str | SignalType, signal_value: str | SignalValue) -> tuple[SignalType, SignalValue]:
    """Parse and cross-validate a closed (signal_type, signal_value) pair (zero free text)."""
    try:
        st = signal_type if isinstance(signal_type, SignalType) else SignalType(signal_type)
    except ValueError as exc:
        raise ValueError('invalid_signal_type') from exc
    try:
        sv = signal_value if isinstance(signal_value, SignalValue) else SignalValue(signal_value)
    except ValueError as exc:
        raise ValueError('invalid_signal_value') from exc
    if sv not in SIGNAL_VALUE_MATRIX[st]:
        raise ValueError('signal_value_mismatch')
    return st, sv


@dataclass(frozen=True)
class CanonicalPlaceMeta:
    """Stripped canonical place record: ONLY id, city, category, and official_only flag.

    Explicitly omits `location`, `amap_id`, `gcj02`, and all third-party map payloads (ADR-0020 §3).
    """
    place_id: str
    city_slug: str
    category: str
    official_only: bool = False

    def __post_init__(self) -> None:
        validate_place_id(self.place_id)
        if CITY_SLUG_RE.fullmatch(self.city_slug) is None:
            raise ValueError('invalid_city_slug')
        if self.category not in PLACE_CATEGORIES:
            raise ValueError('invalid_place_category')

    @property
    def place_ref(self) -> UUID:
        return place_ref_for(self.place_id)


class CanonicalPlaceIndex:
    """Read-only allowlist of canonical G2C `pl_*` places (zero `amap_id` / zero coordinates loaded)."""

    def __init__(self, places: Mapping[str, CanonicalPlaceMeta]) -> None:
        self._by_id: dict[str, CanonicalPlaceMeta] = dict(places)
        self._by_ref: dict[UUID, CanonicalPlaceMeta] = {meta.place_ref: meta for meta in places.values()}

    def get(self, place_id: str) -> CanonicalPlaceMeta | None:
        return self._by_id.get(place_id)

    def get_by_ref(self, place_ref: UUID | str) -> CanonicalPlaceMeta | None:
        ref = place_ref if isinstance(place_ref, UUID) else UUID(str(place_ref))
        return self._by_ref.get(ref)

    def __len__(self) -> int:
        return len(self._by_id)

    def __contains__(self, place_id: object) -> bool:
        return isinstance(place_id, str) and place_id in self._by_id

    @classmethod
    def load_default(cls) -> CanonicalPlaceIndex:
        """Load the canonical 100-city place catalog, explicitly stripping `location` & `amap_id`."""
        from cj_fact import places as cj_places
        from ..commerce.affiliate.links import match_official_only

        entries: dict[str, CanonicalPlaceMeta] = {}
        for city_slug in sorted(cj_places.CITIES):
            try:
                doc = cj_places.load_city(city_slug)
            except Exception:
                continue
            for raw_place in doc.get('places', ()):
                pid = raw_place.get('id')
                cat = raw_place.get('category')
                if not isinstance(pid, str) or not isinstance(cat, str) or cat not in PLACE_CATEGORIES:
                    continue
                if FORBIDDEN_MAP_SOURCE_RE.search(pid) or PLACE_ID_RE.fullmatch(pid) is None:
                    continue
                # Check official-only status strictly for attraction venues against BOTH name_zh
                # and name_en without ever retaining `location` or `amap_id`.
                official = False
                if cat == 'attraction':
                    name_zh = raw_place.get('name_zh') or ''
                    name_en = raw_place.get('name_en') or ''
                    official = (
                        (bool(name_zh) and match_official_only(
                            venue_id=pid,
                            venue_name=name_zh,
                            destination_url='',
                        ) is not None)
                        or (bool(name_en) and match_official_only(
                            venue_id=pid,
                            venue_name=name_en,
                            destination_url='',
                        ) is not None)
                    )
                entries[pid] = CanonicalPlaceMeta(
                    place_id=pid,
                    city_slug=city_slug,
                    category=cat,
                    official_only=official,
                )
        return cls(entries)


_DEFAULT_INDEX_CACHE: CanonicalPlaceIndex | None = None


def default_place_index() -> CanonicalPlaceIndex:
    global _DEFAULT_INDEX_CACHE
    if _DEFAULT_INDEX_CACHE is None:
        _DEFAULT_INDEX_CACHE = CanonicalPlaceIndex.load_default()
    return _DEFAULT_INDEX_CACHE


# ---------------------------------------------------------------------------
# ADR-0020 Hard Training-Pool Exclusion Guard
# ---------------------------------------------------------------------------

_LIVE_PULSE_TRAINING_MARKERS: tuple[str, ...] = (
    'cj_live_pulse',
    'live_pulse_overlay',
    'live_pulse_badge',
    'live_pulse_summary',
    '<live_pulse_grounding>',
    'live-pulse.1',
    'live-pulse-overlay.1',
)
_LIVE_PULSE_ID_TOKEN_RE = re.compile(r'\b(?:lpv|lpa)_[0-9a-f]{32}\b', re.ASCII)


def contains_live_pulse_training_markers(payload: Any) -> list[str]:
    """Scan nested JSON-like payloads for any Live Pulse crowd data markers (ADR-0020 M3 guard)."""
    hits: set[str] = set()

    def _walk(node: Any) -> None:
        if isinstance(node, Mapping):
            for k, v in node.items():
                ks = str(k).lower()
                for marker in _LIVE_PULSE_TRAINING_MARKERS:
                    if marker in ks:
                        hits.add(f'key:{marker}')
                _walk(v)
        elif isinstance(node, (list, tuple, set)):
            for item in node:
                _walk(item)
        elif isinstance(node, str):
            low = node.lower()
            for marker in _LIVE_PULSE_TRAINING_MARKERS:
                if marker in low:
                    hits.add(f'value:{marker}')
            if _LIVE_PULSE_ID_TOKEN_RE.search(node):
                hits.add('value:live_pulse_id')

    _walk(payload)
    return sorted(hits)


def assert_not_training_payload(payload: Any) -> None:
    """Fail-closed training export barrier refusing any Live Pulse crowd data (ADR-0020)."""
    hits = contains_live_pulse_training_markers(payload)
    if hits:
        raise PermissionError(f'training_ineligible_{LIVE_PULSE_NO_TRAINING_CLAUSE}:{",".join(hits)}')


# ---------------------------------------------------------------------------
# 8-Language Neutral Objective Pill Copy (strictly all 8 locales incl. 'de')
# ---------------------------------------------------------------------------

VERIFIED_THIS_WEEK_COPY: dict[str, str] = {
    'en': 'Verified by travelers this week',
    'zh': '本周国际旅客实测',
    'fr': 'Vérifié par des voyageurs cette semaine',
    'ja': '今週の旅行者による実測',
    'ru': 'Проверено путешественниками на этой неделе',
    'es': 'Verificado por viajeros esta semana',
    'ko': '이번 주 여행자 실측 확인',
    'de': 'Diese Woche von Reisenden bestätigt',
}

SIGNAL_VALUE_COPY: dict[SignalValue, dict[str, str]] = {
    SignalValue.CARD_OK: {
        'en': 'Foreign cards verified OK',
        'zh': '外卡直刷顺畅',
        'fr': 'Cartes étrangères acceptées',
        'ja': '海外カード決済OK',
        'ru': 'Зарубежные карты принимаются',
        'es': 'Tarjetas extranjeras aceptadas',
        'ko': '해외 카드 결제 가능',
        'de': 'Ausländische Karten akzeptiert',
    },
    SignalValue.ALIPAY_WECHAT_ONLY: {
        'en': 'Alipay/WeChat OK (no physical card)',
        'zh': '可用支付宝/微信（实体外卡暂不可刷）',
        'fr': 'Alipay/WeChat OK (pas de carte physique)',
        'ja': 'Alipay/WeChat可（物理カード不可）',
        'ru': 'Alipay/WeChat работают (без физ. карты)',
        'es': 'Alipay/WeChat OK (sin tarjeta física)',
        'ko': '알리페이/위챗페이 가능 (실물카드 불가)',
        'de': 'Alipay/WeChat OK (keine physische Karte)',
    },
    SignalValue.CARD_FAILED: {
        'en': 'Foreign-card declines reported — prepare Alipay/WeChat',
        'zh': '近期有外卡刷卡受阻报告，请备好支付宝/微信',
        'fr': 'Refus de cartes étrangères signalés — préparez Alipay/WeChat',
        'ja': '海外カード決済不可の報告あり・Alipay/WeChatをご用意ください',
        'ru': 'Сообщалось об отказах зарубежных карт — подготовьте Alipay/WeChat',
        'es': 'Rechazos de tarjeta extranjera reportados — prepara Alipay/WeChat',
        'ko': '해외 카드 거절 제보 — 알리페이/위챗페이를 준비하세요',
        'de': 'Ablehnungen ausländischer Karten gemeldet — Alipay/WeChat bereithalten',
    },
    SignalValue.LT_15M: {
        'en': 'Queue <15m',
        'zh': '排队 <15 分钟',
        'fr': 'File <15 min',
        'ja': '待ち時間 15分未満',
        'ru': 'Очередь <15 мин',
        'es': 'Fila <15 min',
        'ko': '대기 15분 미만',
        'de': 'Wartezeit <15 Min.',
    },
    SignalValue.M15_45M: {
        'en': 'Queue 15–45m',
        'zh': '排队 15–45 分钟',
        'fr': 'File 15–45 min',
        'ja': '待ち時間 15〜45分',
        'ru': 'Очередь 15–45 мин',
        'es': 'Fila 15–45 min',
        'ko': '대기 15–45분',
        'de': 'Wartezeit 15–45 Min.',
    },
    SignalValue.GT_45M: {
        'en': 'Queue >45m',
        'zh': '排队 >45 分钟',
        'fr': 'File >45 min',
        'ja': '待ち時間 45分超',
        'ru': 'Очередь >45 мин',
        'es': 'Fila >45 min',
        'ko': '대기 45분 초과',
        'de': 'Wartezeit >45 Min.',
    },
    SignalValue.DIRECT_SCAN_OK: {
        'en': 'Passport direct scan OK',
        'zh': '护照直刷闸机顺畅',
        'fr': 'Scan direct du passeport OK',
        'ja': 'パスポート直接スキャンOK',
        'ru': 'Прямое сканирование паспорта работает',
        'es': 'Escaneo directo de pasaporte OK',
        'ko': '여권 직접 스캔 원활',
        'de': 'Direkter Pass-Scan funktioniert',
    },
    SignalValue.MANUAL_WINDOW_NEEDED: {
        'en': 'Use manual passport lane',
        'zh': '需走人工护照查验通道',
        'fr': 'Utilisez le guichet passeport manuel',
        'ja': '有人パスポート窓口をご利用ください',
        'ru': 'Используйте ручную стойку для паспортов',
        'es': 'Usa la ventanilla manual de pasaporte',
        'ko': '유인 여권 확인 창구 이용 필요',
        'de': 'Manuellen Passschalter nutzen',
    },
    SignalValue.GATE_FRICTION: {
        'en': 'Passport-lane friction reported — allow extra buffer',
        'zh': '近期有护照核验排队/异常报告，建议预留余量',
        'fr': 'Ralentissements au contrôle passeport signalés — prévoyez une marge',
        'ja': 'パスポート確認窓口の混雑報告あり・余裕を持ってお越しください',
        'ru': 'Сообщалось о задержках на проверке паспортов — заложите запас времени',
        'es': 'Demoras en control de pasaporte reportadas — deja margen extra',
        'ko': '여권 확인 지연 제보 — 여유 시간을 두고 방문하세요',
        'de': 'Verzögerungen bei der Passkontrolle gemeldet — Puffer einplanen',
    },
    SignalValue.AVAILABLE: {
        'en': 'English menu available',
        'zh': '提供英文菜单',
        'fr': 'Menu en anglais disponible',
        'ja': '英語メニューあり',
        'ru': 'Есть меню на английском',
        'es': 'Menú en inglés disponible',
        'ko': '영문 메뉴 있음',
        'de': 'Englische Speisekarte verfügbar',
    },
    SignalValue.PICTURE_OR_QR_ONLY: {
        'en': 'Picture or QR menu only',
        'zh': '提供图文或扫码图册菜单',
        'fr': 'Menu illustré ou QR uniquement',
        'ja': '写真・QRメニューのみ',
        'ru': 'Только меню с фото или QR',
        'es': 'Solo menú con fotos o QR',
        'ko': '사진/QR 메뉴만 제공',
        'de': 'Nur Bild- oder QR-Speisekarte',
    },
    SignalValue.CHINESE_ONLY: {
        'en': 'Chinese-only menu — use Lio Menu Scan',
        'zh': '纯中文菜单，建议使用 Lio 拍菜单',
        'fr': 'Menu en chinois uniquement — utilisez le scan Lio',
        'ja': '中国語メニューのみ・Lioメニュースキャンをご利用ください',
        'ru': 'Меню только на китайском — используйте скан Lio',
        'es': 'Solo menú en chino — usa el escáner de menú de Lio',
        'ko': '중국어 메뉴만 있음 — Lio 메뉴 스캔을 사용하세요',
        'de': 'Nur chinesische Karte — Lio-Menü-Scan nutzen',
    },
    SignalValue.OPEN_CONFIRMED: {
        'en': 'Open confirmed by travelers',
        'zh': '旅客现场确认正常开放',
        'fr': 'Ouverture confirmée sur place',
        'ja': '通常営業を確認済み',
        'ru': 'Открытие подтверждено на месте',
        'es': 'Apertura confirmada en el lugar',
        'ko': '정상 운영 현장 확인됨',
        'de': 'Öffnung vor Ort bestätigt',
    },
    SignalValue.UNEXPECTEDLY_CLOSED: {
        'en': 'Unexpected closure reported — verify official status',
        'zh': '近期有临时闭馆报告，出发前请核对官方公告',
        'fr': 'Fermeture imprévue signalée — vérifiez le statut officiel',
        'ja': '臨時休業の報告あり・公式情報をご確認ください',
        'ru': 'Сообщалось о внезапном закрытии — проверьте официальный статус',
        'es': 'Cierre inesperado reportado — verifica el estado oficial',
        'ko': '임시 휴관 제보 — 출발 전 공식 안내를 확인하세요',
        'de': 'Unerwartete Schließung gemeldet — offiziellen Status prüfen',
    },
    SignalValue.SIGNAL_OK: {
        'en': 'Mobile/Wi-Fi signal OK',
        'zh': '现场信号正常',
        'fr': 'Réseau mobile/Wi-Fi correct',
        'ja': '通信・Wi-Fi状態良好',
        'ru': 'Связь и Wi-Fi в норме',
        'es': 'Señal móvil/Wi-Fi normal',
        'ko': '모바일/Wi-Fi 신호 양호',
        'de': 'Mobilfunk-/WLAN-Signal OK',
    },
    SignalValue.WEAK_OR_DEAD_ZONE: {
        'en': 'Weak signal reported — save ShowCard offline',
        'zh': '现场信号较弱，建议提前离线保存出示卡',
        'fr': 'Signal faible signalé — enregistrez la ShowCard hors ligne',
        'ja': '電波が弱い報告あり・ShowCardをオフライン保存推奨',
        'ru': 'Сообщалось о слабой связи — сохраните ShowCard офлайн',
        'es': 'Señal débil reportada — guarda la ShowCard sin conexión',
        'ko': '신호 약함 제보 — ShowCard를 오프라인 저장하세요',
        'de': 'Schwaches Signal gemeldet — ShowCard offline speichern',
    },
}


def localized_pill_label(signal_value: SignalValue, locale: str = 'en') -> str:
    """Return neutral, non-defamatory localized display copy across all 8 languages."""
    norm = locale.split('-', 1)[0].lower() if isinstance(locale, str) else 'en'
    lang = norm if norm in SUPPORTED_LOCALES else 'en'
    table = SIGNAL_VALUE_COPY[signal_value]
    return table.get(lang, table['en'])
