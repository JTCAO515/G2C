"""Trip Readiness Kit save-to-gap derivation engine (Build 110 / B110-3).

Zero external paid API calls, zero LLM calls, 100% deterministic, zero PII.
Derives immediately when a traveler saves a trip:
  1. `trip_days + 1` buffered eSIM tier recommendation + silent CH/A mainland & carrier-lock
     detection with zero-churn fallback to airport physical tourist SIM & compliant +86 SMS
     secondary number guidance.
  2. All 10 official-exclusive (`partner_links: false`) venues from `cj_fact` SSOT with free
     ticket-release countdown & Beijing-time reminder schedules (strict ADR-0018 0% commission
     trust anchor; zero commercial/affiliate cards).
  3. Deterministic 240h transit visa-free `A -> China -> A` boarding-denial guard (explicitly
     treating HK / MO / TW as valid distinct third regions).
  4. Domestic-flight CAAC 3C (CCC) power-bank alert (effective 2025-06-28).
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
import json
from pathlib import Path
from typing import Any, Literal, Mapping, Sequence

from .orders.pii_guard import assert_no_sensitive_data
from .suppliers.esim.base import assert_neutral_esim_copy, utc_now

BEIJING_TZ = timezone(timedelta(hours=8))
ESIM_TIER_DAYS: tuple[int, ...] = (3, 5, 7, 10, 15, 30, 60)
ESIM_DATA_TIERS_GB: tuple[int, ...] = (3, 5, 10, 15, 20, 30, 50)
OFFICIAL_REMINDER_LEAD_MINUTES = 10
OFFICIAL_MORNING_HOUR = 9
SUPPORTED_READINESS_LOCALES: frozenset[str] = frozenset(('zh', 'en', 'fr', 'ja', 'ru', 'es', 'ko', 'de'))

_MAINLAND_REGION_MARKERS: tuple[str, ...] = (
    'ch/a',
    'cn_mainland',
    'cn-mainland',
    'mainland_china',
    'china_mainland',
    '国行',
    'dual_physical_sim',
)
# Known mainland-only iPhone CH/A dual physical SIM identifiers / explicit tags.
_MAINLAND_MODEL_MARKERS: tuple[str, ...] = (
    'ch/a',
    'a2104',
    'a2108',
    'a2220',
    'a2223',
    'a2404',
    'a2408',
    'a2412',
    'a2635',
    'a2640',
    'a2645',
    'a2884',
    'a2888',
    'a2892',
    'a2896',
    'a3092',
    'a3096',
    'a3104',
    'a3108',
    'a3288',
    'a3291',
    'a3294',
    'a3297',
)
_MAINLAND_CHINA_CODES: frozenset[str] = frozenset(('CN', 'CHN', 'CHINA', 'MAINLAND', 'MAINLAND_CHINA'))
_VALID_THIRD_REGIONS: frozenset[str] = frozenset(('HK', 'MO', 'TW'))
_REGION_ALIAS_MAP: Mapping[str, str] = {
    'HONG KONG': 'HK',
    'HONGKONG': 'HK',
    'HKG': 'HK',
    '香港': 'HK',
    'MACAO': 'MO',
    'MACAU': 'MO',
    'MFM': 'MO',
    '澳门': 'MO',
    '澳門': 'MO',
    'TAIWAN': 'TW',
    'TPE': 'TW',
    '台湾': 'TW',
    '台灣': 'TW',
    'USA': 'US',
    'UNITED STATES': 'US',
    'AMERICA': 'US',
    '美国': 'US',
    'UK': 'GB',
    'GBR': 'GB',
    'UNITED KINGDOM': 'GB',
    '英国': 'GB',
    'JAPAN': 'JP',
    'JPN': 'JP',
    '日本': 'JP',
    'SOUTH KOREA': 'KR',
    'KOREA': 'KR',
    'KOR': 'KR',
    '韩国': 'KR',
    'SINGAPORE': 'SG',
    'SGP': 'SG',
    '新加坡': 'SG',
    'FRANCE': 'FR',
    'FRA': 'FR',
    '法国': 'FR',
    'GERMANY': 'DE',
    'DEU': 'DE',
    '德国': 'DE',
    'SPAIN': 'ES',
    'ESP': 'ES',
    '西班牙': 'ES',
    'RUSSIA': 'RU',
    'RUS': 'RU',
    '俄罗斯': 'RU',
    'AUSTRALIA': 'AU',
    'AUS': 'AU',
    '澳大利亚': 'AU',
    'CANADA': 'CA',
    'CAN': 'CA',
    '加拿大': 'CA',
    'THAILAND': 'TH',
    'THA': 'TH',
    '泰国': 'TH',
    'CHINA': 'CN',
    'CHN': 'CN',
    'MAINLAND CHINA': 'CN',
    '中国': 'CN',
    '中国大陆': 'CN',
}

DeviceEligibility = Literal[
    'esim_ready',
    'mainland_china_dual_sim',
    'carrier_locked',
    'hardware_unsupported',
]
TransitVerdict = Literal[
    'valid_third_region',
    'blocked_same_origin_return',
    'invalid_mainland_endpoint',
    'incomplete',
]


@dataclass(frozen=True)
class TripStopInput:
    name_zh: str = ''
    name_en: str = ''
    visit_date: date | None = None

    def __post_init__(self) -> None:
        assert_no_sensitive_data(
            {'name_zh': self.name_zh, 'name_en': self.name_en},
            context='readiness.trip_stop',
        )


@dataclass(frozen=True)
class DeviceCompatibilityInput:
    device_region: str | None = None
    device_model: str | None = None
    carrier_locked: bool = False
    hardware_supports_esim: bool = True
    ios_version_major: int | None = None
    ios_version_minor: int | None = None

    def __post_init__(self) -> None:
        assert_no_sensitive_data(
            {'device_region': self.device_region or '', 'device_model': self.device_model or ''},
            context='readiness.device_compatibility',
        )


def _normalize_locale(raw: str | None) -> str:
    code = (raw or 'en').strip().lower()
    if code.startswith('zh'):
        return 'zh'
    short = code.split('-')[0].split('_')[0]
    return short if short in SUPPORTED_READINESS_LOCALES else 'en'


def _pick_8lang(locale: str, table: Mapping[str, str]) -> str:
    return table.get(locale) or table['en']


_pick_7lang = _pick_8lang


def _load_attraction_rules_doc() -> dict[str, Any]:
    """Load the canonical attraction booking rules SSOT (zero network)."""
    try:
        from cj_fact.attraction import load_rules as load_booking_rules
        return load_booking_rules()
    except Exception:
        fallback = Path(__file__).resolve().parents[2] / 'fact/cj_fact/attraction_booking_rules.v1.json'
        return json.loads(fallback.read_text(encoding='utf-8'))


def _norm_venue_key(value: str) -> str:
    cleaned = value.strip().lower()
    if cleaned.startswith('the '):
        cleaned = cleaned[4:]
    return cleaned.replace('\u2019', "'")


def detect_device_eligibility(device: DeviceCompatibilityInput) -> dict[str, Any]:
    """Silently detect CH/A mainland dual-SIM and carrier-locked phones and build non-churn fallbacks."""
    region_norm = (device.device_region or '').strip().lower()
    model_norm = (device.device_model or '').strip().lower()
    is_mainland_ch_a = any(marker in region_norm for marker in _MAINLAND_REGION_MARKERS) or any(
        marker in model_norm for marker in _MAINLAND_MODEL_MARKERS
    )
    if is_mainland_ch_a:
        eligibility: DeviceEligibility = 'mainland_china_dual_sim'
    elif device.carrier_locked:
        eligibility = 'carrier_locked'
    elif not device.hardware_supports_esim:
        eligibility = 'hardware_unsupported'
    else:
        eligibility = 'esim_ready'

    one_tap_supported = False
    if eligibility == 'esim_ready' and device.ios_version_major is not None:
        minor = device.ios_version_minor or 0
        one_tap_supported = (device.ios_version_major > 17) or (
            device.ios_version_major == 17 and minor >= 4
        )

    fallback_options: list[dict[str, Any]] = []
    if eligibility != 'esim_ready':
        fallback_options = [
            {
                'option_id': 'airport_physical_tourist_sim',
                'title_en': 'Airport Physical Tourist SIM Counter',
                'title_zh': '机场到达厅实体旅游 SIM 卡柜台',
                'summary_en': (
                    'Pick up a short-term physical tourist SIM with a +86 local number and data '
                    'at arrival counters (PVG, PEK, PKX, CAN, SZX, TFU) using your passport.'
                ),
                'summary_zh': (
                    '可在浦东/首都/大兴/白云/宝安/天府机场到达厅持护照办理短期实体旅游 SIM 卡'
                    '（含 +86 本地号与国内流量）。'
                ),
                'real_name_handled_by_carrier': True,
                'affiliate_active': False,
            },
            {
                'option_id': 'compliant_plus86_sms_secondary',
                'title_en': 'Compliant +86 SMS Secondary Number Guide',
                'title_zh': '合规 +86 短信副号指引',
                'summary_en': (
                    'Need +86 verification texts for lockers, transit, or queues? Use a licensed '
                    'carrier virtual secondary number (e.g., eSender / CMLink). Real-name passport '
                    'verification happens exclusively on the licensed carrier site — never in Go2China.'
                ),
                'summary_zh': (
                    '如需接收景区/寄存柜/打车 +86 短信验证码，可使用持牌运营商合规副号'
                    '（如易博通 eSender / CMLink）。实名核验 100% 在持牌方官网完成，Go2China 绝不触碰证件照。'
                ),
                'real_name_handled_by_carrier': True,
                'affiliate_active': False,
            },
            {
                'option_id': 'airport_pocket_wifi',
                'title_en': 'Airport Pocket Wi-Fi Rental Counter',
                'title_zh': '机场随身 4G/5G Wi-Fi 租借柜台',
                'summary_en': (
                    'Ideal for carrier-locked phones or multi-person trips: pick up and return at '
                    'major international arrival halls without changing SIM settings.'
                ),
                'summary_zh': '适合运营商锁网机或多人同行：国际到达厅即取即还，无需更换卡槽或解锁手机。',
                'real_name_handled_by_carrier': False,
                'affiliate_active': False,
            },
        ]

    result = {
        'eligibility': eligibility,
        'esim_supported': eligibility == 'esim_ready',
        'is_mainland_ch_a': is_mainland_ch_a,
        'carrier_locked': bool(device.carrier_locked),
        'one_tap_ios_install_supported': one_tap_supported,
        'recommended_channel': 'native_esim' if eligibility == 'esim_ready' else 'physical_sim_and_plus86_fallback',
        'fallback_options': fallback_options,
    }
    for opt in fallback_options:
        assert_neutral_esim_copy(opt['summary_en'], context='readiness.fallback_en')
        assert_neutral_esim_copy(opt['summary_zh'], context='readiness.fallback_zh')
    return result


def derive_esim_plan_recommendation(
    trip_days: int,
    *,
    device: DeviceCompatibilityInput | None = None,
) -> dict[str, Any]:
    """Derive `trip_days + 1` buffered eSIM tier and non-churn fallback plan."""
    if type(trip_days) is not int or not (1 <= trip_days <= 180):
        raise ValueError('trip_days must be an integer between 1 and 180')
    coverage_days = trip_days + 1
    tier_days = next((tier for tier in ESIM_TIER_DAYS if tier >= coverage_days), ESIM_TIER_DAYS[-1])
    # Conservative 1.5 GB/day map + translation + photo allowance.
    needed_gb = max(3, int((coverage_days * 3 + 1) // 2))
    suggested_gb = next((gb for gb in ESIM_DATA_TIERS_GB if gb >= needed_gb), ESIM_DATA_TIERS_GB[-1])
    compat = detect_device_eligibility(device or DeviceCompatibilityInput())

    note_en = (
        f'Calculated from {trip_days} trip day(s) + 1 arrival/departure buffer day = {coverage_days} days; '
        f'standard international roaming exit (HK / SG).'
    )
    note_zh = (
        f'按 {trip_days} 天行程 + 1 天抵达/离境缓冲自动推导 {coverage_days} 天覆盖档位（标准国际漫游 HK / SG 出口）。'
    )
    assert_neutral_esim_copy(note_en, context='readiness.esim_note_en')
    assert_neutral_esim_copy(note_zh, context='readiness.esim_note_zh')

    return {
        'trip_days': trip_days,
        'recommended_coverage_days': coverage_days,
        'recommended_tier_days': tier_days,
        'suggested_data_gb': suggested_gb,
        'recommended_exit_regions': ['HK', 'SG'],
        'device_compatibility': compat,
        'note_en': note_en,
        'note_zh': note_zh,
    }


def _compute_venue_countdown(
    rule: Mapping[str, Any],
    *,
    visit_date: date | None,
    now_utc: datetime,
    review_days: int,
) -> dict[str, Any]:
    now_bj = now_utc.astimezone(BEIJING_TZ)
    today_bj = now_bj.date()
    checked_on = date.fromisoformat(str(rule['checked_on']))
    review_due = checked_on + timedelta(days=review_days)
    is_stale = today_bj >= review_due

    window_days = rule.get('window_days')
    release_time_raw = rule.get('release_time')
    requirement = str(rule.get('requirement') or 'unknown')

    status = 'official_guide_only'
    opens_at_bj: datetime | None = None
    reminder_fire_bj: datetime | None = None
    days_until_release: int | None = None

    if is_stale:
        status = 'stale_check_official'
    elif requirement == 'not_required':
        status = 'regular_entry_no_booking'
    elif visit_date is None:
        status = 'no_visit_date'
    elif visit_date < today_bj:
        status = 'past_visit'
    elif isinstance(window_days, int) and window_days > 0:
        first_day = visit_date - timedelta(days=window_days)
        if isinstance(release_time_raw, str) and ':' in release_time_raw:
            hh, mm = (int(part) for part in release_time_raw.split(':', 1))
            opens_at_bj = datetime.combine(first_day, time(hour=hh, minute=mm), tzinfo=BEIJING_TZ)
            reminder_fire_bj = opens_at_bj - timedelta(minutes=OFFICIAL_REMINDER_LEAD_MINUTES)
            if opens_at_bj <= now_bj:
                status = 'open_now'
                days_until_release = 0
            elif reminder_fire_bj <= now_bj:
                status = 'opens_soon'
                days_until_release = 0
            else:
                status = 'upcoming'
                days_until_release = max(0, (first_day - today_bj).days)
        else:
            opens_at_bj = datetime.combine(first_day, time(hour=OFFICIAL_MORNING_HOUR, minute=0), tzinfo=BEIJING_TZ)
            reminder_fire_bj = opens_at_bj
            if opens_at_bj <= now_bj:
                status = 'open_now'
                days_until_release = 0
            else:
                status = 'upcoming_first_day'
                days_until_release = max(0, (first_day - today_bj).days)
    else:
        status = 'window_not_published'

    official = rule.get('official_channel') or {}
    return {
        'venue_id': str(rule['id']),
        'name_en': str(rule['name']['en']),
        'name_zh': str(rule['name']['zh']),
        'city_en': str(rule['city']['en']),
        'city_zh': str(rule['city']['zh']),
        'requirement': requirement,
        'window_days': None if is_stale else window_days,
        'release_time_beijing': None if is_stale else release_time_raw,
        'visit_date': visit_date.isoformat() if visit_date else None,
        'status': status,
        'opens_at_beijing': opens_at_bj.isoformat() if opens_at_bj else None,
        'reminder_fire_at_beijing': reminder_fire_bj.isoformat() if reminder_fire_bj else None,
        'days_until_release': days_until_release,
        'official_url': str(official.get('url') or ''),
        'official_channel_name_en': str((official.get('name') or {}).get('en') or ''),
        'official_channel_name_zh': str((official.get('name') or {}).get('zh') or ''),
        'checked_on': str(rule['checked_on']),
        # Hard ADR-0018 zero-commission trust anchor invariants:
        'official_only': True,
        'commission_rate': 0,
        'affiliate_active': False,
        'commercial_cards': [],
    }


def derive_official_exclusive_venues(
    stops: Sequence[TripStopInput] = (),
    *,
    include_all_ten: bool = True,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Match itinerary stops against ALL 10 official-exclusive venues (`partner_links: false`)."""
    now_utc = utc_now() if now is None else now.astimezone(timezone.utc)
    doc = _load_attraction_rules_doc()
    review_days = int(doc.get('review_days') or 30)
    official_rules = [r for r in doc.get('rules', []) if r.get('partner_links') is False]

    alias_to_rule: dict[str, Mapping[str, Any]] = {}
    for rule in official_rules:
        candidates = (rule['name']['zh'], rule['name']['en'], *(rule.get('aliases') or ()))
        for cand in candidates:
            key = _norm_venue_key(str(cand))
            if key:
                alias_to_rule[key] = rule

    matched: list[dict[str, Any]] = []
    seen_match_keys: set[tuple[str, str]] = set()
    for stop in stops:
        found_rule: Mapping[str, Any] | None = None
        for raw_name in (stop.name_zh, stop.name_en):
            key = _norm_venue_key(raw_name)
            if key and key in alias_to_rule:
                found_rule = alias_to_rule[key]
                break
        if found_rule is None:
            continue
        dedup_key = (str(found_rule['id']), stop.visit_date.isoformat() if stop.visit_date else '')
        if dedup_key in seen_match_keys:
            continue
        seen_match_keys.add(dedup_key)
        matched.append(
            _compute_venue_countdown(
                found_rule,
                visit_date=stop.visit_date,
                now_utc=now_utc,
                review_days=review_days,
            )
        )

    all_anchors = (
        [
            _compute_venue_countdown(rule, visit_date=None, now_utc=now_utc, review_days=review_days)
            for rule in official_rules
        ]
        if include_all_ten
        else []
    )
    return {
        'official_exclusive_count': len(official_rules),
        'zero_commission_anchor': True,
        'matched_trip_venues': matched,
        'all_official_exclusive_venues': all_anchors,
    }


def _normalize_region_code(raw: str | None) -> str | None:
    if not raw or not raw.strip():
        return None
    upper = ' '.join(raw.strip().upper().split())
    if upper in _REGION_ALIAS_MAP:
        return _REGION_ALIAS_MAP[upper]
    if len(upper) == 2 and upper.isalpha():
        return upper
    return upper


def validate_transit_240h_route(
    origin_region: str | None,
    next_region: str | None,
    *,
    locale: str = 'en',
) -> dict[str, Any]:
    """Deterministic A -> China -> B check to prevent airline boarding denial on A -> China -> A."""
    loc = _normalize_locale(locale)
    origin = _normalize_region_code(origin_region)
    nxt = _normalize_region_code(next_region)
    disclaimer = _pick_7lang(
        loc,
        {
            'en': 'Rules change; final eligibility is confirmed by your airline and China NIA (12367).',
            'zh': '政策可能调整，最终是否准予登机与入境以航司及中国国家移民管理局（12367）为准。',
            'fr': "Les règles changent ; l'éligibilité finale dépend de la compagnie aérienne et de la NIA (12367).",
            'ja': '制度は変更される場合があります。最終判断は航空会社と中国国家移民管理局（12367）に従ってください。',
            'ru': 'Правила могут меняться; окончательное решение принимает авиакомпания и NIA Китая (12367).',
            'es': 'Las normas cambian; la elegibilidad final depende de la aerolínea y la NIA de China (12367).',
            'ko': '규정은 변경될 수 있으며 최종 탑승·입국 여부는 항공사 및 중국 국가이민관리국(12367) 기준에 따릅니다.',
            'de': 'Regeln können sich ändern; maßgeblich sind die Bestätigung deiner Airline und der chinesischen Einwanderungsbehörde NIA (12367).',
        },
    )
    if not origin or not nxt:
        return {
            'verdict': 'incomplete',
            'eligible_route_pattern': False,
            'origin_region': origin,
            'next_region': nxt,
            'third_region_note_hk_mo_tw': True,
            'headline': _pick_7lang(
                loc,
                {
                    'en': 'Enter both departure and onward countries/regions to check 240h transit.',
                    'zh': '请输入出发地与离境下一站国家/地区，以校验 240 小时过境路线。',
                    'fr': 'Indiquez les pays/régions de départ et de destination pour vérifier le transit 240 h.',
                    'ja': '240時間トランジットを確認するには出発地と次の渡航先を入力してください。',
                    'ru': 'Укажите страну вылета и следующую страну/регион для проверки транзита 240 ч.',
                    'es': 'Indica el país/región de origen y el destino posterior para verificar el tránsito de 240 h.',
                    'ko': '240시간 환승 확인을 위해 출발지와 다음 목적지 국가/지역을 입력하세요.',
                    'de': 'Gib Abflug- und Weiterreiseland/-region an, um den 240-Stunden-Transit zu prüfen.',
                },
            ),
            'disclaimer': disclaimer,
        }

    if origin in _MAINLAND_CHINA_CODES or nxt in _MAINLAND_CHINA_CODES:
        return {
            'verdict': 'invalid_mainland_endpoint',
            'eligible_route_pattern': False,
            'origin_region': origin,
            'next_region': nxt,
            'third_region_note_hk_mo_tw': True,
            'headline': _pick_7lang(
                loc,
                {
                    'en': 'Both endpoints must be outside Mainland China (Hong Kong, Macao & Taiwan count as valid third regions).',
                    'zh': '出发地与下一站均须在中国大陆以外（中国香港、澳门、台湾可作为有效第三地区）。',
                    'fr': 'Le départ et la suite doivent être hors Chine continentale (Hong Kong, Macao et Taïwan comptent comme régions tierces).',
                    'ja': '出発地と次の渡航先は中国本土外である必要があります（香港・マカオ・台湾は有効な第三地域です）。',
                    'ru': 'Обе точки должны быть вне материкового Китая (Гонконг, Макао и Тайвань считаются третьими регионами).',
                    'es': 'Origen y destino deben estar fuera de China continental (Hong Kong, Macao y Taiwán cuentan como terceras regiones).',
                    'ko': '출발지와 다음 목적지 모두 중국 본토 외 지역이어야 합니다(홍콩·마카오·대만은 유효한 제3지역입니다).',
                    'de': 'Abflug- und Weiterreiseziel müssen außerhalb Festlandchinas liegen (Hongkong, Macau und Taiwan gelten als Drittregionen).',
                },
            ),
            'disclaimer': disclaimer,
        }

    if origin == nxt:
        return {
            'verdict': 'blocked_same_origin_return',
            'eligible_route_pattern': False,
            'origin_region': origin,
            'next_region': nxt,
            'third_region_note_hk_mo_tw': True,
            'headline': _pick_7lang(
                loc,
                {
                    'en': f'Boarding denial risk: {origin} → China → {nxt} is a round trip, NOT transit to a third country/region.',
                    'zh': f'拒载高风险：{origin} → 中国 → {nxt} 属于同地往返，不符合 240 小时过境第三国（地区）条件！',
                    'fr': f'Risque de refus d’embarquement : {origin} → Chine → {nxt} est un aller-retour, pas un transit vers un pays tiers.',
                    'ja': f'搭乗拒否リスク：{origin} → 中国 → {nxt} は往復旅程であり、240時間第三国トランジット対象外です。',
                    'ru': f'Риск отказа в посадке: {origin} → Китай → {nxt} — это возврат в страну вылета, а не транзит в третью страну.',
                    'es': f'Riesgo de denegación de embarque: {origin} → China → {nxt} es ida y vuelta, no tránsito a un tercer país/región.',
                    'ko': f'탑승 거부 위험: {origin} → 중국 → {nxt}는 동일 지역 왕복으로 240시간 제3국 환승 요건에 맞지 않습니다.',
                    'de': f'Risiko der Beförderungsverweigerung: {origin} → China → {nxt} ist Hin- und Rückflug, kein Transit in ein Drittland bzw. eine Drittregion.',
                },
            ),
            'disclaimer': disclaimer,
        }

    return {
        'verdict': 'valid_third_region',
        'eligible_route_pattern': True,
        'origin_region': origin,
        'next_region': nxt,
        'uses_hk_mo_tw_third_region': (origin in _VALID_THIRD_REGIONS or nxt in _VALID_THIRD_REGIONS),
        'third_region_note_hk_mo_tw': True,
        'headline': _pick_7lang(
            loc,
            {
                'en': f'Valid A → China → B pattern ({origin} → China → {nxt}). Confirm your passport, entry port & confirmed onward ticket.',
                'zh': f'符合 A → 中国 → B 过境路线（{origin} → 中国 → {nxt}）。请同时核对护照国籍、口岸名单与已确认联程离境票。',
                'fr': f'Schéma A → Chine → B valide ({origin} → Chine → {nxt}). Vérifiez votre passeport, le port d’entrée et le billet de continuation.',
                'ja': f'A → 中国 → B の第三国経路に適合（{origin} → 中国 → {nxt}）。パスポート・入国口岸・確定済み出国航空券もご確認ください。',
                'ru': f'Маршрут A → Китай → B подходит ({origin} → Китай → {nxt}). Проверьте гражданство, порт въезда и подтверждённый билет далее.',
                'es': f'Ruta A → China → B válida ({origin} → China → {nxt}). Confirma tu pasaporte, puerto de entrada y billete de salida confirmado.',
                'ko': f'A → 중국 → B 제3국 경로 충족({origin} → 중국 → {nxt}). 여권 국적, 입국 항구, 확정된 출국 항공권도 확인하세요.',
                'de': f'Gültiges A → China → B-Muster ({origin} → China → {nxt}). Prüfe zusätzlich Reisepass, Einreisehafen und bestätigtes Weiterflugticket.',
            },
        ),
        'disclaimer': disclaimer,
    }


def derive_trip_readiness_kit(
    *,
    trip_days: int,
    stops: Sequence[TripStopInput] = (),
    device: DeviceCompatibilityInput | None = None,
    origin_region: str | None = None,
    next_region: str | None = None,
    has_domestic_flight: bool = False,
    include_all_official_anchors: bool = True,
    locale: str = 'en',
    now: datetime | None = None,
) -> dict[str, Any]:
    """Compose the full save-to-gap Trip Readiness Kit payload (zero PII, zero paid external APIs)."""
    loc = _normalize_locale(locale)
    esim_plan = derive_esim_plan_recommendation(trip_days, device=device)
    official_venues = derive_official_exclusive_venues(
        stops,
        include_all_ten=include_all_official_anchors,
        now=now,
    )
    transit_check = (
        validate_transit_240h_route(origin_region, next_region, locale=loc)
        if (origin_region is not None or next_region is not None)
        else None
    )

    alerts: list[dict[str, Any]] = []
    if has_domestic_flight:
        alerts.append({
            'code': 'CAAC_3C_POWERBANK_CHECK',
            'severity': 'high',
            'effective_since': '2025-06-28',
            'title_en': 'China domestic flight: 3C (CCC) power bank check required',
            'title_zh': '中国国内航班必检：充电宝须带清晰 3C 标识',
            'detail_en': (
                'Since 2025-06-28, power banks without a clear CCC (3C) mark face high confiscation '
                'risk at China domestic airport security. Scan your label before flying.'
            ),
            'detail_zh': '自 2025-06-28 起，无清晰 3C（CCC）标识充电宝在境内航班安检面临没收风险，出发前请先用 3C 秒扫仪核验。',
        })
    if transit_check is not None and transit_check['verdict'] == 'blocked_same_origin_return':
        alerts.append({
            'code': 'TRANSIT_240H_SAME_ORIGIN_BLOCKED',
            'severity': 'critical',
            'title_en': '240h transit route alert: round trip not eligible',
            'title_zh': '240 小时过境拦截提醒：同地往返不符过境条件',
            'detail_en': validate_transit_240h_route(origin_region, next_region, locale='en')['headline'],
            'detail_zh': validate_transit_240h_route(origin_region, next_region, locale='zh')['headline'],
        })

    return {
        'schema_version': 'g2c-trip-readiness-kit.v1',
        'locale': loc,
        'generated_at': (utc_now() if now is None else now.astimezone(timezone.utc)).isoformat(),
        'esim_plan': esim_plan,
        'official_exclusive_venues': official_venues,
        'transit_240h_check': transit_check,
        'survival_alerts': alerts,
        'nia_official_arrival_card': {
            'official_domain': 's.nia.gov.cn',
            'official_url': 'https://s.nia.gov.cn/ArrivalCardFillingPC/',
            'is_free': True,
            'collects_passport_on_g2c': False,
        },
    }
