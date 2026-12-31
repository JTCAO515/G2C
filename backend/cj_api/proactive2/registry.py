"""Structured Proactive 2.0 10-scenario registry (KB Factory Schema B) & 8-language copy catalog.

Covers S01..S10 with verified `https://` official sources, `checked_on`/`expires_on` freshness
metadata, explicit `None` (`null`) for unverified real-time rates/windows, strict ADR-0018
zero-commission official-only venue enforcement (49 rules / 30 `partner_links: false`), and
deterministic non-anthropomorphic 8-language (`zh/en/fr/ja/ru/es/ko/de`) templates.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from functools import lru_cache
import json
from pathlib import Path
from types import MappingProxyType
from typing import Any, Literal, Mapping

from ..i18n_locales import SUPPORTED_LOCALES
from .pii_guard import assert_compliant_copy, validate_deep_link

PROACTIVE2_SCHEMA_VERSION = 'PROACTIVE-PUSH.2'
PROACTIVE2_TOKENS_VERSION = 'PROACTIVE-TOKENS.2'
PROACTIVE2_LIVE_ACTIVITY_VERSION = 'APNS-LIVE-ACTIVITY.2'

ScenarioID = Literal['S01', 'S02', 'S03', 'S04', 'S05', 'S06', 'S07', 'S08', 'S09', 'S10']
PriorityLevel = Literal['P0', 'P1', 'P2', 'P3']
DeliveryTrack = Literal[
    'track_a_local_only',
    'track_a_local_first',
    'hybrid_b_primary',
    'hybrid_local_and_server',
    'hybrid_local_and_push_to_start',
    'dual_track_a_and_b',
    'track_b_with_offline_cache',
]
ReminderLevel = Literal['off', 'inApp', 'inAppAndNotify']

ALL_SCENARIO_IDS: tuple[ScenarioID, ...] = (
    'S01', 'S02', 'S03', 'S04', 'S05', 'S06', 'S07', 'S08', 'S09', 'S10',
)
PROACTIVE_SUPPORTED_LOCALES: tuple[str, ...] = SUPPORTED_LOCALES  # ('zh','en','fr','ja','ru','es','ko','de')

_ATTRACTION_RULES_PATH = Path(__file__).resolve().parents[2] / 'fact/cj_fact/attraction_booking_rules.v1.json'


def normalize_proactive_locale(raw: str | None) -> str:
    """Normalize any locale tag to the closed 8-language runtime set, defaulting safely to `'en'`."""
    if not isinstance(raw, str) or not raw.strip():
        return 'en'
    norm = raw.strip().replace('_', '-').lower()
    parts = norm.split('-')
    primary = parts[0]
    if primary == 'zh':
        if len(parts) == 1 or parts[1] in ('hans', 'cn', 'sg'):
            return 'zh'
        return 'en'
    return primary if primary in PROACTIVE_SUPPORTED_LOCALES else 'en'


@dataclass(frozen=True)
class SourceRef:
    url: str
    publisher: str
    tier: str
    excerpt: str


@dataclass(frozen=True)
class ScenarioDefinition:
    scenario_id: ScenarioID
    entry_id: str
    kind: str
    domain: str
    subtopic: str
    priority: PriorityLevel
    track: DeliveryTrack
    bypass_quiet_hours: bool
    default_level: ReminderLevel
    deep_link: str
    route_key: str
    checked_on: date
    expires_on: date
    offline_capable: bool
    official_only_required: bool
    title_i18n: Mapping[str, str]
    body_i18n: Mapping[str, str]
    primary_cta_i18n: Mapping[str, str]
    structured_facts: Mapping[str, Any]
    sources: tuple[SourceRef, ...]

    def localized_title(self, locale: str) -> str:
        loc = normalize_proactive_locale(locale)
        return self.title_i18n[loc]

    def localized_body(self, locale: str) -> str:
        loc = normalize_proactive_locale(locale)
        return self.body_i18n[loc]

    def localized_cta(self, locale: str) -> str:
        loc = normalize_proactive_locale(locale)
        return self.primary_cta_i18n[loc]

    def is_fresh(self, today: date) -> bool:
        return today < self.expires_on

    def to_schema_b_entry(self) -> dict[str, Any]:
        return {
            'id': self.entry_id,
            'domain': self.domain,
            'subtopic': self.subtopic,
            'evidence_type': 'official_fact',
            'source_tier': 'S1',
            'confidence': 'high',
            'checked_on': self.checked_on.isoformat(),
            'expires_on': self.expires_on.isoformat(),
            'title_zh': self.title_i18n['zh'],
            'title_en': self.title_i18n['en'],
            'summary_zh': self.body_i18n['zh'],
            'summary_en': self.body_i18n['en'],
            'structured_facts': dict(self.structured_facts),
            'sources': [
                {'url': s.url, 'publisher': s.publisher, 'tier': s.tier, 'excerpt': s.excerpt}
                for s in self.sources
            ],
        }


def _i18n(
    *,
    zh: str,
    en: str,
    fr: str,
    ja: str,
    ru: str,
    es: str,
    ko: str,
    de: str,
) -> Mapping[str, str]:
    mapping = {
        'zh': zh,
        'en': en,
        'fr': fr,
        'ja': ja,
        'ru': ru,
        'es': es,
        'ko': ko,
        'de': de,
    }
    for loc, text in mapping.items():
        if not text.strip():
            raise ValueError(f'empty translation for locale {loc}')
        assert_compliant_copy(text, context=f'scenario_i18n.{loc}')
    return MappingProxyType(mapping)


SCENARIO_REGISTRY: Mapping[ScenarioID, ScenarioDefinition] = MappingProxyType({
    'S01': ScenarioDefinition(
        scenario_id='S01',
        entry_id='proactive.s01.flight-delay-midnight-hotel-hold',
        kind='flight_delay_midnight',
        domain='transport',
        subtopic='flight_disruption',
        priority='P1',
        track='hybrid_b_primary',
        bypass_quiet_hours=True,
        default_level='inAppAndNotify',
        deep_link=validate_deep_link('go2china://proactive/late-hotel-card'),
        route_key='late_hotel',
        checked_on=date(2026, 12, 30),
        expires_on=date(2027, 3, 30),
        offline_capable=True,
        official_only_required=False,
        title_i18n=_i18n(
            zh='航班预计延误跨午夜 · 生成晚到留房沟通卡',
            en='Flight delayed past midnight · Late hotel hold card',
            fr='Vol retardé après minuit · Carte de maintien de chambre',
            ja='深夜到着の遅延を検知 · ホテル遅着連絡カード',
            ru='Рейс задерживается за полночь · Карточка сохранения номера',
            es='Vuelo retrasado pasada la medianoche · Tarjeta de reserva tardía',
            ko='자정 이후 지연 도착 감지 · 호텔 늦은 체크인 객실 유지 카드',
            de='Flug über Mitternacht verspätet · Karte für späten Check-in',
        ),
        body_i18n=_i18n(
            zh='航班预计落地跨午夜，建议立即向酒店说明晚到以免按未到取消。政策以酒店为准。',
            en='Estimated arrival crosses midnight. Notify your hotel promptly to help avoid a no-show cancellation. Hold terms depend on hotel policy.',
            fr='Arrivée estimée après minuit. Prévenez rapidement l’hôtel pour éviter une annulation no-show selon sa politique.',
            ja='到着予定が深夜0時を過ぎます。ノーショー扱いによる取消を防ぐため、ホテルへ早めにご連絡ください。',
            ru='Ожидаемое прибытие после полуночи. Сообщите отелю о позднем заезде, чтобы избежать отмены брони.',
            es='La llegada estimada pasa de medianoche. Avisa al hotel cuanto antes para evitar cancelación por no presentación.',
            ko='예상 도착 시각이 자정을 넘깁니다. 노쇼 취소를 방지하려면 호텔에 늦은 도착을 미리 알리세요.',
            de='Die voraussichtliche Ankunft liegt nach Mitternacht. Informiere das Hotel frühzeitig, um eine No-Show-Stornierung zu vermeiden.',
        ),
        primary_cta_i18n=_i18n(
            zh='生成中文留房卡',
            en='Create Chinese hold-room card',
            fr='Créer la carte en chinois',
            ja='中国語連絡カードを作成',
            ru='Создать карточку на китайском',
            es='Crear tarjeta en chino',
            ko='중국어 객실 유지 카드 만들기',
            de='Chinesische Check-in-Karte erstellen',
        ),
        structured_facts=MappingProxyType({
            'scenario_id': 'S01',
            'priority': 'P1',
            'midnight_cutoff_cst': '23:30',
            'airport_to_hotel_buffer_minutes': 75,
            'delay_threshold_minutes': 90,
            'free_late_hold_guaranteed': None,
        }),
        sources=(
            SourceRef(
                url='https://www.variflight.com/',
                publisher='VariFlight',
                tier='S1',
                excerpt='FLIGHTS.1 flight arrival status source',
            ),
        ),
    ),
    'S02': ScenarioDefinition(
        scenario_id='S02',
        entry_id='proactive.s02.weather-2h-indoor-swap',
        kind='weather_indoor_swap',
        domain='transport',
        subtopic='weather_disruption',
        priority='P2',
        track='track_b_with_offline_cache',
        bypass_quiet_hours=False,
        default_level='inAppAndNotify',
        deep_link=validate_deep_link('go2china://proactive/weather-swap'),
        route_key='weather_swap',
        checked_on=date(2026, 12, 30),
        expires_on=date(2027, 3, 30),
        offline_capable=True,
        official_only_required=False,
        title_i18n=_i18n(
            zh='未来 2 小时强降雨/高温 · 同商圈室内备选',
            en='Severe rain or heat in 2h · Same-district indoor backup',
            fr='Pluie forte ou chaleur sous 2 h · Alternative intérieure',
            ja='2時間以内の豪雨・猛暑警報 · 同エリア屋内代替案',
            ru='Ливень или жара в ближайшие 2 ч · Крытая замена рядом',
            es='Lluvia intensa o calor en 2 h · Opción interior cercana',
            ko='2시간 내 폭우·폭염 경보 · 같은 권역 실내 대체 일정',
            de='Starkregen oder Hitze in 2 Std. · Indoor-Alternative im Viertel',
        ),
        body_i18n=_i18n(
            zh='气象监测显示未来 2 小时存在极端天气，已按中立距离与开放状态备好同商圈室内替代点，替换前需你确认。',
            en='Objective weather data shows severe conditions within 2 hours. Neutral same-district indoor backups are ready for explicit TripDiffCard confirmation.',
            fr='Des conditions météo sévères sont prévues sous 2 h. Des alternatives intérieures neutres sont prêtes pour confirmation.',
            ja='2時間以内に悪天候の予報です。同エリアの屋内代替候補を中立基準で用意しました。変更前に確認が必要です。',
            ru='В ближайшие 2 часа ожидается неблагоприятная погода. Подготовлены нейтральные крытые варианты поблизости — замена только после подтверждения.',
            es='Se prevén condiciones severas en 2 horas. Hay alternativas interiores neutrales listas para tu confirmación explícita.',
            ko='2시간 내 악천후가 예보되었습니다. 같은 권역의 중립 실내 대체 장소를 준비했으며 확인 후에만 일정이 바뀝니다.',
            de='In den nächsten 2 Stunden droht Unwetter oder Hitze. Neutrale Indoor-Alternativen im Viertel stehen zur ausdrücklichen Bestätigung bereit.',
        ),
        primary_cta_i18n=_i18n(
            zh='预览室内替换',
            en='Preview indoor swap',
            fr='Aperçu du remplacement',
            ja='屋内代替案を確認',
            ru='Посмотреть замену',
            es='Ver cambio a interior',
            ko='실내 대체 미리보기',
            de='Indoor-Tausch ansehen',
        ),
        structured_facts=MappingProxyType({
            'scenario_id': 'S02',
            'priority': 'P2',
            'horizon_hours': 2,
            'hourly_precip_threshold_pct': 75,
            'hourly_temp_c_threshold': 37,
            'feels_like_c_threshold': 40,
            'monthly_qweather_cap': 40000,
            'commission_weight': 0.0,
        }),
        sources=(
            SourceRef(
                url='https://www.qweather.com/',
                publisher='QWeather',
                tier='S1',
                excerpt='Official weather alerts and hourly short-range forecast (WEATHER.1)',
            ),
        ),
    ),
    'S03': ScenarioDefinition(
        scenario_id='S03',
        entry_id='proactive.s03.official-venue-ticket-drop-alarmkit-15m',
        kind='official_venue_ticket_drop_15m',
        domain='booking_rules',
        subtopic='official_only_ticket_release',
        priority='P1',
        track='track_a_local_first',
        bypass_quiet_hours=True,
        default_level='inAppAndNotify',
        deep_link=validate_deep_link('go2china://proactive/ticket-drop'),
        route_key='ticket_drop',
        checked_on=date(2026, 12, 30),
        expires_on=date(2027, 1, 29),
        offline_capable=True,
        official_only_required=True,
        title_i18n=_i18n(
            zh='顶级场馆放票前 15 分钟 · 100% 免费官方直达闹钟',
            en='Venue ticket drop in 15m · 100% free official direct alert',
            fr='Ouverture des billets dans 15 min · Alerte officielle gratuite',
            ja='公式チケット発売15分前 · 無料・公式直結アラーム',
            ru='Продажа билетов через 15 мин · Бесплатная официальная ссылка',
            es='Venta de entradas en 15 min · Alerta oficial gratuita',
            ko='공식 티켓 오픈 15분 전 · 무료 공식 직통 알람',
            de='Ticketverkauf in 15 Min. · Kostenloser offizieller Alarm',
        ),
        body_i18n=_i18n(
            zh='按北京时间倒计时 15 分钟提醒，穿透静音并直达已核实官方渠道，零佣金、不代抢。',
            en='Beijing-time T-15m alarm with direct verified official booking channel link — 100% free, zero commission, no proxy resale.',
            fr='Alarme 15 min avant (heure de Pékin) vers le canal officiel vérifié — 100 % gratuit, sans commission.',
            ja='北京時間基準の15分前アラームで公式予約ページへ直結します。完全無料・手数料ゼロです。',
            ru='Будильник за 15 минут по пекинскому времени с прямой ссылкой на официальный канал — 100% бесплатно и без комиссии.',
            es='Alarma 15 min antes (hora de Pekín) con enlace oficial verificado — 100 % gratis y sin comisiones.',
            ko='베이징 시간 기준 15분 전 알람으로 검증된 공식 예매 채널에 바로 연결합니다. 완전 무료·수수료 없음.',
            de='Alarm 15 Min. vorher (Pekinger Zeit) mit direktem offiziellem Link — 100 % kostenlos, ohne Provision.',
        ),
        primary_cta_i18n=_i18n(
            zh='直达官方购票页',
            en='Open official booking page',
            fr='Ouvrir le site officiel',
            ja='公式予約ページを開く',
            ru='Открыть официальный сайт',
            es='Abrir canal oficial',
            ko='공식 예매 페이지 열기',
            de='Offizielle Buchungsseite öffnen',
        ),
        structured_facts=MappingProxyType({
            'scenario_id': 'S03',
            'priority': 'P1',
            'lead_minutes': 15,
            'verified_rules_count': 49,
            'official_only_venues_count': 30,
            'service_fee_cny': 0,
            'partner_links_allowed_for_official_only': False,
        }),
        sources=(
            SourceRef(url='https://ticket.dpm.org.cn/', publisher='Palace Museum', tier='S1', excerpt='7 days prior 20:00 official direct ticketing'),
            SourceRef(url='https://www.chnmuseum.cn/', publisher='National Museum of China', tier='S1', excerpt='7 days prior 17:00 official direct ticketing'),
            SourceRef(url='https://www.sxhm.com/guide.html', publisher='Shaanxi History Museum', tier='S1', excerpt='5 days prior 17:00 official ticketing'),
            SourceRef(url='https://www.szmuseum.com/News/Index/OpenGuide', publisher='Suzhou Museum', tier='S1', excerpt='7 days prior 08:00 official free booking'),
        ),
    ),
    'S04': ScenarioDefinition(
        scenario_id='S04',
        entry_id='proactive.s04.checkout-eve-2000-sf-luggage',
        kind='checkout_eve_luggage',
        domain='services_channels',
        subtopic='luggage_logistics',
        priority='P3',
        track='hybrid_local_and_server',
        bypass_quiet_hours=False,
        default_level='inApp',  # Apple Review 4.5.4 strict default in-app only
        deep_link=validate_deep_link('go2china://proactive/sf-luggage'),
        route_key='sf_luggage',
        checked_on=date(2026, 12, 30),
        expires_on=date(2027, 3, 30),
        offline_capable=True,
        official_only_required=False,
        title_i18n=_i18n(
            zh='明日退房行李攻略 · 顺丰寄送 / 12306 轻装行 / 前台寄存',
            en='Checkout tomorrow · Luggage transfer & front-desk guide',
            fr='Départ demain · Guide bagages SF Express / consigne',
            ja='明日チェックアウト · 荷物配送・フロント預け案内',
            ru='Выезд завтра · Доставка багажа и хранение на ресепшн',
            es='Check-out mañana · Guía de envío y consigna de equipaje',
            ko='내일 체크아웃 · 수하물 배송 및 프런트 보관 가이드',
            de='Morgen Check-out · Gepäckversand & Rezeptions-Guide',
        ),
        body_i18n=_i18n(
            zh='退房前夜 20:00 提示：备好实体护照、先不封死行李箱以便依法开箱验视，严禁写入房号或航空寄递充电宝。',
            en='20:00 CST checkout-eve checklist: keep your passport ready, leave bags unlocked for mandatory open-box inspection, never share room numbers, and keep power banks out of air parcels.',
            fr='Rappel à 20 h : gardez votre passeport, laissez la valise non scellée pour l’inspection obligatoire et n’indiquez jamais le numéro de chambre.',
            ja='20:00の案内：実物パスポートを準備し、法定開封検査のため荷物を施錠せずにお待ちください。部屋番号記載・モバイルバッテリー空輸は厳禁です。',
            ru='Напоминание в 20:00: подготовьте паспорт, не закрывайте чемодан на замок до обязательного досмотра и не указывайте номер комнаты.',
            es='Recordatorio a las 20:00: ten el pasaporte listo, no cierres la maleta antes de la inspección obligatoria y nunca incluyas el número de habitación.',
            ko='20:00 안내: 실물 여권을 준비하고 법정 개봉 검사를 위해 캐리어를 잠그지 마세요. 객실 번호 기재 및 보조배터리 항공 발송은 금지됩니다.',
            de='Hinweis um 20:00 Uhr: Reisepass bereithalten, Koffer für die Pflichtkontrolle nicht verschließen, niemals Zimmernummern angeben und keine Powerbanks per Luftfracht senden.',
        ),
        primary_cta_i18n=_i18n(
            zh='查看寄件与前台沟通卡',
            en='Open luggage & front-desk card',
            fr='Ouvrir la carte bagages',
            ja='荷物配送・フロントカードを開く',
            ru='Открыть карточку для ресепшн',
            es='Abrir tarjeta para recepción',
            ko='수하물·프런트 카드 열기',
            de='Gepäck- & Rezeptionskarte öffnen',
        ),
        structured_facts=MappingProxyType({
            'scenario_id': 'S04',
            'priority': 'P3',
            'trigger_clock_cst': '20:00',
            'mandatory_postal_checks': ('real_name_passport', 'open_box_inspection', 'xray_screening'),
            'domestic_luggage_flat_fee_cny': None,
            'qingzhuangxing_service_radius_km': 35,
            'qingzhuangxing_fee_cny': None,
        }),
        sources=(
            SourceRef(url='https://english.www.gov.cn/news/202305/15/content_WS6461936ac6d03ffcca6ed081.html', publisher='Gov.cn', tier='S1', excerpt='Mandatory real-name, open-box, and X-ray postal inspection'),
            SourceRef(url='https://english.shanghai.gov.cn/en-Latest-WhatsNew/20250701/d117d4dd1bef48aabeaa0fce8b51a28f.html', publisher='Shanghai Gov', tier='S1', excerpt='China Railway 12306 Qingzhuangxing 35km luggage service'),
            SourceRef(url='https://htm.sf-express.com/tw/en/dynamic_function/restricted_delivery/Prohibited_Items_Air/', publisher='SF Express', tier='S1', excerpt='Prohibited air cargo items including lithium batteries'),
        ),
    ),
    'S05': ScenarioDefinition(
        scenario_id='S05',
        entry_id='proactive.s05.transit-240h-exit-countdown',
        kind='transit_240h_exit',
        domain='policies_safety',
        subtopic='transit_240h_exit',
        priority='P1',
        track='track_a_local_only',
        bypass_quiet_hours=True,
        default_level='inAppAndNotify',
        deep_link=validate_deep_link('go2china://live-activity/visa-stay'),
        route_key='visa_exit',
        checked_on=date(2026, 12, 30),
        expires_on=date(2027, 1, 29),
        offline_capable=True,
        official_only_required=True,
        title_i18n=_i18n(
            zh='240h 过境免签离境倒计时 · 核对护照印章与口岸值机',
            en='240h transit exit countdown · Check passport stamp & port',
            fr='Compte à rebours transit 240 h · Vérifiez le tampon passeport',
            ja='240時間トランジット出国カウントダウン · 押印期限確認',
            ru='Обратный отсчёт транзита 240 ч · Проверьте штамп в паспорте',
            es='Cuenta atrás tránsito 240 h · Revisa el sello del pasaporte',
            ko='240시간 환승 무비자 출국 카운트다운 · 여권 도장 확인',
            de='240-Std.-Transit-Countdown · Passstempel & Ausreise prüfen',
        ),
        body_i18n=_i18n(
            zh='57 国 24 省 65 口岸 240h 过境免签纯本机倒计时（不上传国籍或入境日），一切以边检护照印章截止日为准。',
            en='On-device zero-upload 240h transit timer (57 countries, 65 ports across 24 provinces). Always follow the exact date stamped in your passport by immigration.',
            fr='Suivi local sans envoi (57 pays, 65 ports). Fiez-vous toujours à la date exacte tamponnée dans votre passeport.',
            ja='端末内完結の240時間カウントダウン（57か国・24省65口岸）。必ずパスポートの入国許可印の期限を優先してください。',
            ru='Локальный таймер без отправки данных (57 стран, 65 пунктов). Всегда ориентируйтесь на точную дату в штампе погранконтроля.',
            es='Temporizador local sin subida de datos (57 países, 65 puertos). Sigue siempre la fecha exacta del sello en tu pasaporte.',
            ko='기기 내 전용 240시간 타이머(57개국·24개 성 65개 출입국항). 반드시 여권 입국 심사 도장의 만료일을 기준으로 하세요.',
            de='Lokaler 240-Std.-Timer ohne Daten-Upload (57 Länder, 65 Übergänge). Maßgeblich ist immer das genaue Datum auf dem Einreisestempel im Pass.',
        ),
        primary_cta_i18n=_i18n(
            zh='核对离境清单与 NIA 12367',
            en='Review exit checklist & NIA 12367',
            fr='Vérifier la liste & NIA 12367',
            ja='出国チェックリストと NIA 12367 を開く',
            ru='Проверить чек-лист и NIA 12367',
            es='Revisar lista de salida y NIA 12367',
            ko='출국 체크리스트 및 NIA 12367 확인',
            de='Ausreise-Checkliste & NIA 12367 öffnen',
        ),
        structured_facts=MappingProxyType({
            'scenario_id': 'S05',
            'priority': 'P1',
            'eligible_countries_count': 57,
            'open_ports_count': 65,
            'provinces_count': 24,
            'alert_lead_hours': (24, 6),
            'max_stay_hours': 240,
            'entry_stamp_supersedes': True,
        }),
        sources=(
            SourceRef(url='https://www.nia.gov.cn/n741440/n741577/c1731205/content.html', publisher='NIA', tier='S1', excerpt='57-country 240h visa-free transit across 24 provinces and 65 ports'),
            SourceRef(url='https://en.nia.gov.cn/n147418/n147463/c183412/content.html', publisher='NIA (EN)', tier='S1', excerpt='Third-country onward ticket and 240h stay rules'),
        ),
    ),
    'S06': ScenarioDefinition(
        scenario_id='S06',
        entry_id='proactive.s06.hsr-t45-live-activity-5color-platform',
        kind='hsr_boarding_t45',
        domain='policies_safety',
        subtopic='hsr_boarding',
        priority='P1',
        track='hybrid_local_and_push_to_start',
        bypass_quiet_hours=True,
        default_level='inAppAndNotify',
        deep_link=validate_deep_link('go2china://live-activity/transit'),
        route_key='hsr_boarding',
        checked_on=date(2026, 12, 30),
        expires_on=date(2027, 3, 30),
        offline_capable=True,
        official_only_required=False,
        title_i18n=_i18n(
            zh='高铁发车前 45 分钟 · 5 色站台地标与停检倒计时',
            en='HSR boarding T-45m · 5-color platform marker & gate cutoff',
            fr='TGV départ J-45 min · Repère quai 5 couleurs & portique',
            ja='高速鉄道発車45分前 · 5色ホーム案内＆改札締切',
            ru='Поезд через 45 мин · 5-цветная разметка и закрытие выхода',
            es='Tren HSR en 45 min · Marca de andén 5 colores y cierre',
            ko='고속철 출발 45분 전 · 5색 승강장 표지 및 개찰 마감',
            de='HSR-Abfahrt in 45 Min. · 5-Farben-Bahnsteig & Gate-Schluss',
        ),
        body_i18n=_i18n(
            zh='发车前 5 分钟停止检票。刷实体护照原件过闸；若闸机未开请直接走最右侧人工通道，下站台核对电子屏色标。',
            en='Gates close 5m before departure. Scan your physical passport at the e-gate or take the rightmost Manual Channel; match your coach to the overhead LED color.',
            fr='Fermeture 5 min avant le départ. Passez votre passeport physique ou la voie manuelle à droite ; suivez la couleur sur l’écran du quai.',
            ja='発車5分前に改札締切。実物パスポートで通過するか右端の有人通路へ進み、ホーム電光掲示板の色に合わせてお並びください。',
            ru='Посадка закрывается за 5 мин. Сканируйте паспорт или идите в правый ручной проход; цвет разметки сверяйте с табло.',
            es='El acceso cierra 5 min antes. Escanea tu pasaporte físico o usa el carril manual a la derecha; comprueba el color en la pantalla del andén.',
            ko='출발 5분 전 개찰 마감. 실물 여권을 스캔하거나 맨 오른쪽 유인 통로로 이동하고, 승강장 전광판 색상에 맞춰 줄을 서세요.',
            de='Gate schließt 5 Min. vor Abfahrt. Physischen Pass scannen oder den manuellen Durchgang ganz rechts nutzen; Bahnsteigfarbe an der LED-Anzeige prüfen.',
        ),
        primary_cta_i18n=_i18n(
            zh='展开高铁登车卡与人工通道求助卡',
            en='Open HSR boarding & manual-lane card',
            fr='Ouvrir la carte d’embarquement HSR',
            ja='乗車カード・有人通路カードを開く',
            ru='Открыть карточку посадки HSR',
            es='Abrir tarjeta de embarque HSR',
            ko='고속철 탑승·유인통로 카드 열기',
            de='HSR-Einstiegs- & Schalterkarte öffnen',
        ),
        structured_facts=MappingProxyType({
            'scenario_id': 'S06',
            'priority': 'P1',
            'trigger_lead_minutes': 45,
            'gate_open_minutes_before': '15-20',
            'gate_close_minutes_before': '3-5',
            'conservative_cutoff_minutes': 5,
            'platform_colors': ('green', 'blue', 'yellow', 'purple', 'orange'),
            'paper_ticket_required': False,
        }),
        sources=(
            SourceRef(url='https://www.12306.cn/en/faq.html', publisher='China Railway 12306', tier='S1', excerpt='Foreign passport e-ticket, manual channel, and gate cutoff rules'),
            SourceRef(url='https://kyfw.12306.cn/otn/gonggao/checkIdentity.html', publisher='China Railway 12306', tier='S1', excerpt='Passport verification and physical passport travel rules'),
        ),
    ),
    'S07': ScenarioDefinition(
        scenario_id='S07',
        entry_id='proactive.s07.esim-low-data-and-1800ms-captive-fallback',
        kind='esim_low_data',
        domain='services_channels',
        subtopic='connectivity_survival',
        priority='P1',
        track='dual_track_a_and_b',
        bypass_quiet_hours=False,
        default_level='inAppAndNotify',
        deep_link=validate_deep_link('go2china://proactive/esim-survival'),
        route_key='esim_survival',
        checked_on=date(2026, 12, 30),
        expires_on=date(2027, 3, 30),
        offline_capable=True,
        official_only_required=False,
        title_i18n=_i18n(
            zh='eSIM 余量预警 / 1.8s 假联网离线生存包',
            en='eSIM low-data alert & 1.8s captive-portal offline pack',
            fr='Alerte data eSIM & mode survie hors ligne (1,8 s)',
            ja='eSIM残量アラート＆1.8秒オフライン生存パック切替',
            ru='Мало трафика eSIM и офлайн-пакет (1,8 с)',
            es='Alerta de datos eSIM y paquete sin conexión (1,8 s)',
            ko='eSIM 잔량 경고 및 1.8초 오프라인 생존 팩 전환',
            de='eSIM-Datenwarnung & 1,8-Sek.-Offline-Notfallpaket',
        ),
        body_i18n=_i18n(
            zh='流量告急或检测到机场/酒店认证门户网络时，自动切入加密离线生存包：随时调出酒店卡、地铁图与 eSIM 漫游设置指引。',
            en='When data runs low or a captive Wi-Fi portal is detected within 1.8s, switch straight into your encrypted offline survival vault for hotel cards, metro maps, and eSIM roaming steps.',
            fr='Si les données faiblissent ou qu’un portail Wi-Fi bloque sous 1,8 s, accédez instantanément à votre coffre hors ligne chiffré.',
            ja='残量低下や1.8秒以内の認証Wi-Fi検知時、暗号化オフラインパックへ即切替。ホテルカード・地下鉄図・eSIM設定を閲覧できます。',
            ru='При низком остатке трафика или портале Wi-Fi за 1,8 с включается зашифрованный офлайн-пакет с карточкой отеля и схемами метро.',
            es='Si quedan pocos datos o se detecta un portal Wi-Fi en 1,8 s, pasa al instante a tu bóveda sin conexión cifrada.',
            ko='데이터가 부족하거나 1.8초 내 인증 포털 Wi-Fi가 감지되면 암호화된 오프라인 생존 팩으로 즉시 전환합니다.',
            de='Bei wenig Datenvolumen oder einem Captive-Portal innerhalb von 1,8 Sek. wechselt die App sofort in den verschlüsselten Offline-Tresor.',
        ),
        primary_cta_i18n=_i18n(
            zh='打开离线生存包',
            en='Open offline survival pack',
            fr='Ouvrir le pack hors ligne',
            ja='オフライン生存パックを開く',
            ru='Открыть офлайн-пакет',
            es='Abrir paquete sin conexión',
            ko='오프라인 생존 팩 열기',
            de='Offline-Notfallpaket öffnen',
        ),
        structured_facts=MappingProxyType({
            'scenario_id': 'S07',
            'priority': 'P1',
            'captive_timeout_ms': 1800,
            'backoff_seconds_range': (5, 60),
            'esim_warn_mb': 300,
            'esim_critical_mb': 50,
            'esim_warn_pct': 20,
            'esim_critical_pct': 5,
            'airport_sim_flat_price_cny': None,
        }),
        sources=(
            SourceRef(url='https://support.apple.com/en-us/118227', publisher='Apple Support', tier='S1', excerpt='Using Dual SIM with an eSIM on iPhone'),
            SourceRef(url='https://english.beijing.gov.cn/latest/specials/essentialtipsfornewarrivals/getconnected/202408/t20240830_3785643.html', publisher='Beijing Gov', tier='S1', excerpt='Airport passport Wi-Fi kiosk without +86 phone number'),
        ),
    ),
    'S08': ScenarioDefinition(
        scenario_id='S08',
        entry_id='proactive.s08.venue-closure-crowd-conflict-48h',
        kind='venue_conflict_48h',
        domain='booking_rules',
        subtopic='closure_and_crowd_conflicts',
        priority='P2',
        track='hybrid_b_and_a_offline',
        bypass_quiet_hours=False,
        default_level='inAppAndNotify',
        deep_link=validate_deep_link('go2china://proactive/closure-conflict'),
        route_key='closure_conflict',
        checked_on=date(2026, 12, 30),
        expires_on=date(2027, 1, 29),
        offline_capable=True,
        official_only_required=True,
        title_i18n=_i18n(
            zh='提前 48h 行程标红 · 场馆闭馆或临时限流冲突',
            en='48h red-flag alert · Venue closure or capacity conflict',
            fr='Alerte 48 h · Fermeture de site ou jauge atteinte',
            ja='48時間前アラート · 休館日・入場制限の衝突を検知',
            ru='Предупреждение за 48 ч · Закрытие объекта или лимит входа',
            es='Alerta 48 h · Conflicto por cierre o aforo limitado',
            ko='48시간 전 일정 경고 · 휴관일 또는 임시 인원 제한 충돌',
            de='48-Std.-Warnung · Schließtag- oder Kapazitätskonflikt',
        ),
        body_i18n=_i18n(
            zh='检测到已排期场馆在参观日遇常规闭馆日或官方临时管控公告，可在行程中互换至开放日并确认修改。',
            en='A scheduled venue falls on its closed weekday or an active official closure/crowd advisory. Preview swapping to an open trip day via TripDiffCard.',
            fr='Un site prévu tombe un jour de fermeture ou sous avis officiel. Prévisualisez un échange vers un jour ouvert.',
            ja='予定された施設が休館日または公式の入場制限発表と重複しています。開館日への振替案を確認できます。',
            ru='Запланированный объект попадает на выходной день или официальное ограничение. Можно перенести визит на открытый день.',
            es='Un recinto previsto coincide con su día de cierre o un aviso oficial. Previsualiza el cambio a un día abierto.',
            ko='예정된 장소가 정기 휴관일 또는 공식 임시 통제 공지와 겹칩니다. 개관일로 일정 교환을 미리 볼 수 있습니다.',
            de='Ein geplantes Ziel fällt auf einen Schließtag oder eine offizielle Meldung. Prüfe einen Tausch auf einen offenen Reisetag.',
        ),
        primary_cta_i18n=_i18n(
            zh='预览互换开放日',
            en='Preview open-day swap',
            fr='Échanger vers un jour ouvert',
            ja='開館日への変更を確認',
            ru='Подобрать открытый день',
            es='Cambiar a día abierto',
            ko='개관일로 일정 교환 미리보기',
            de='Tausch auf offenen Tag ansehen',
        ),
        structured_facts=MappingProxyType({
            'scenario_id': 'S08',
            'priority': 'P2',
            'lead_hours': 48,
            'trigger_clock_cst': '09:00',
            'known_capacity_caps': MappingProxyType({
                'xian.qin-mausoleum-museum': 65000,
                'chengdu.panda-base': 80000,
                'chengdu.museum': 20000,
            }),
        }),
        sources=(
            SourceRef(url='https://www.dpm.org.cn/Visit.html', publisher='Palace Museum', tier='S1', excerpt='Monday closure excluding statutory public holidays'),
            SourceRef(url='https://www.bmy.com.cn/guide.html', publisher='Emperor Qinshihuang Mausoleum Site Museum', tier='S1', excerpt='Daily capacity limit 65,000'),
            SourceRef(url='https://www.panda.org.cn/cn/service/notice/', publisher='Chengdu Research Base of Giant Panda Breeding', tier='S1', excerpt='Daily limit 80,000'),
            SourceRef(url='https://www.shanghaimuseum.net/', publisher='Shanghai Museum', tier='S1', excerpt='People Square closed Monday; East Building closed Tuesday'),
        ),
    ),
    'S09': ScenarioDefinition(
        scenario_id='S09',
        entry_id='proactive.s09.departure-t12h-tax-refund-customs-checklist',
        kind='tax_refund_exit_12h',
        domain='policies_safety',
        subtopic='departure_tax_refund',
        priority='P1',
        track='track_a_local_first',
        bypass_quiet_hours=False,
        default_level='inAppAndNotify',
        deep_link=validate_deep_link('go2china://proactive/tax-refund-check'),
        route_key='tax_refund',
        checked_on=date(2026, 12, 30),
        expires_on=date(2027, 2, 28),
        offline_capable=True,
        official_only_required=False,
        title_i18n=_i18n(
            zh='离境前 12h 退税防坑 · 先海关核验，再托运行李！',
            en='Departure T-12h tax refund · Clear Customs BEFORE bag drop',
            fr='Détaxe J-12 h · Passez la douane AVANT d’enregistrer vos bagages',
            ja='出国12時間前免税チェック · 預け入れ前に税関確認を！',
            ru='Tax-Free за 12 ч · Сначала таможня, потом сдача багажа',
            es='Tax-Free 12 h antes · Pasa Aduanas ANTES de facturar',
            ko='출국 12시간 전 세금 환급 · 수하물 위탁 전 세관 확인 필수!',
            de='Abflug in 12 Std. · Zollprüfung VOR der Gepäckaufgabe!',
        ),
        body_i18n=_i18n(
            zh='含托运退税商品须先带未拆封货品至陆侧海关验核再办托运；单店同日满 ¥200 起退，即买即退须在 28 天内离境核销预授权。',
            en='Verify sealed tax-free items at landside Customs BEFORE checking luggage. Minimum ¥200 same-store same-day; instant-refund pre-authorizations require exit verification within 28 days.',
            fr='Faites tamponner les achats scellés à la douane avant l’enregistrement. Seuil 200 ¥ ; remboursement immédiat à valider sous 28 jours.',
            ja='未開封の免税品は必ず手荷物預け入れ前に出発ロビー税関で確認を受けてください。同店同日200元以上、即買即退は28日以内の出国消込が必要です。',
            ru='Сначала покажите запечатанные покупки таможне до сдачи багажа. Порог 200 ¥; для мгновенного возврата требуется подтверждение выезда за 28 дней.',
            es='Verifica los artículos sellados en Aduanas antes de facturar. Mínimo 200 ¥; el reembolso inmediato exige validación de salida en 28 días.',
            ko='미개봉 면세 물품은 수하물 위탁 전에 반드시 출국장 세관 확인을 받으세요. 동일 매장 당일 200위안 이상, 즉시 환급은 28일 내 출국 정산이 필요합니다.',
            de='Versiegelte Tax-Free-Waren VOR der Gepäckaufgabe beim Zoll prüfen lassen. Mindestbetrag 200 ¥; Soforterstattung erfordert Ausreisebestätigung binnen 28 Tagen.',
        ),
        primary_cta_i18n=_i18n(
            zh='打开退税清单与海关问路卡',
            en='Open tax-refund checklist & Customs card',
            fr='Ouvrir la liste détaxe & carte douane',
            ja='免税チェックリストと税関カードを開く',
            ru='Открыть чек-лист Tax-Free и карточку',
            es='Abrir lista Tax-Free y tarjeta Aduanas',
            ko='세금 환급 체크리스트·세관 카드 열기',
            de='Tax-Free-Checkliste & Zollkarte öffnen',
        ),
        structured_facts=MappingProxyType({
            'scenario_id': 'S09',
            'priority': 'P1',
            'trigger_lead_hours': 12,
            'quiet_shift_clock_cst': '20:30',
            'min_spend_cny': 200,
            'cash_ceiling_cny': 20000,
            'statutory_rates_pct': (11, 8),
            'agency_fee_est_pct': 2,
            'instant_refund_exit_window_days': 28,
            'random_spot_check_threshold_cny': 10000,
            'preauth_release_bank_days': None,
        }),
        sources=(
            SourceRef(url='https://fgk.chinatax.gov.cn/eng/c101269/c5250095/content.html', publisher='STA China', tier='S1', excerpt='¥200 threshold, 28-day instant refund, and tiered verification'),
            SourceRef(url='https://english.shanghai.gov.cn/en-TaxRefundandDutyFree/20240313/55aec996b80949bc818fb4486ea2f50f.html', publisher='Shanghai Gov', tier='S1', excerpt='Customs verification required before checked baggage drop'),
        ),
    ),
    'S10': ScenarioDefinition(
        scenario_id='S10',
        entry_id='proactive.s10.landing-first-hour-reg24h-and-pay200',
        kind='landing_first_hour_guide',
        domain='policies_safety',
        subtopic='arrival_first_hour_compliance',
        priority='P2',
        track='track_a_local_only',
        bypass_quiet_hours=False,
        default_level='inAppAndNotify',
        deep_link=validate_deep_link('go2china://proactive/arrival-first-hour'),
        route_key='arrival_first_hour',
        checked_on=date(2026, 12, 30),
        expires_on=date(2027, 2, 28),
        offline_capable=True,
        official_only_required=False,
        title_i18n=_i18n(
            zh='落地首小时速查 · 24h 住宿登记与外卡 ¥200 规则',
            en='First hour in China · 24h registration & ¥200 card rule',
            fr='1re heure en Chine · Enregistrement 24 h & règle des 200 ¥',
            ja='到着1時間ガイド · 24時間宿泊登記と海外カード200元ルール',
            ru='Первый час в Китае · Регистрация за 24 ч и правило 200 ¥',
            es='Primera hora en China · Registro 24 h y regla de 200 ¥',
            ko='도착 첫 1시간 가이드 · 24시간 숙박 등록 및 200위안 카드 규정',
            de='Erste Stunde in China · 24-Std.-Meldepflicht & 200-¥-Regel',
        ),
        body_i18n=_i18n(
            zh='住正规酒店由前台自动登记；住民宿/亲友家须 24 小时内免费经 s.nia.gov.cn 或移民局 12367 登记。支付宝/微信外卡单笔 ≤¥200 免 3% 手续费。',
            en='Hotels register your passport automatically; homestays/private homes require free registration within 24h via s.nia.gov.cn or NIA 12367. Alipay/WeChat foreign cards waive the 3% fee up to ¥200 per charge.',
            fr='Les hôtels vous enregistrent automatiquement ; chez l’habitant, inscrivez-vous gratuitement sous 24 h sur s.nia.gov.cn / NIA 12367. Cartes étrangères : 0 % de frais jusqu’à 200 ¥.',
            ja='ホテルはフロントで自動登記。民宿・親族宅は24時間以内に s.nia.gov.cn / 12367 で無料登録が必要です。Alipay/WeChat海外カードは1回200元以下で3%手数料無料。',
            ru='Отели регистрируют автоматически; в частном жилье нужна бесплатная регистрация за 24 ч через s.nia.gov.cn / NIA 12367. Комиссия 3% не берётся до 200 ¥.',
            es='Los hoteles registran tu pasaporte automáticamente; en casas o alojamientos privados regístrate gratis en 24 h en s.nia.gov.cn / NIA 12367. Sin comisión del 3 % hasta 200 ¥.',
            ko='호텔은 프런트에서 자동 등록되며 민박·지인 집은 24시간 내 s.nia.gov.cn 또는 12367로 무료 등록해야 합니다. 해외 카드는 건당 200위안 이하 3% 수수료 면제.',
            de='Hotels melden dich automatisch an; bei Privatunterkünften ist binnen 24 Std. eine kostenlose Meldung über s.nia.gov.cn / NIA 12367 Pflicht. Ausländische Karten: 0 % Gebühr bis 200 ¥.',
        ),
        primary_cta_i18n=_i18n(
            zh='打开首小时分流与 ¥200 试算',
            en='Open registration split & ¥200 calculator',
            fr='Ouvrir le guide & calculateur 200 ¥',
            ja='宿泊登記ガイド＆200元試算を開く',
            ru='Открыть гид и калькулятор 200 ¥',
            es='Abrir guía y calculadora de 200 ¥',
            ko='숙박 등록 분류 및 200위안 계산기 열기',
            de='Melde-Guide & 200-¥-Rechner öffnen',
        ),
        structured_facts=MappingProxyType({
            'scenario_id': 'S10',
            'priority': 'P2',
            'trigger_window_minutes_after_landing': (10, 60),
            'accommodation_registration_deadline_hours': 24,
            'accommodation_registration_fee_cny': 0,
            'statutory_max_fine_cny': 2000,
            'foreign_card_fee_free_threshold_cny': 200,
            'foreign_card_over_threshold_fee_pct': 3,
            'alipay_verified_single_limit_usd': 5000,
            'alipay_verified_annual_limit_usd': 50000,
            'wechat_first_time_promo_2027_confirmed': None,
        }),
        sources=(
            SourceRef(url='https://www.nia.gov.cn/n741440/n741547/c1013311/content.html', publisher='NIA', tier='S1', excerpt='Exit-Entry Administration Law Articles 39 & 76 (24h registration)'),
            SourceRef(url='https://www.nia.gov.cn/n741440/n741577/c1771613/content.html', publisher='NIA', tier='S1', excerpt='NIA 12367 online foreign accommodation registration'),
            SourceRef(url='https://english.shanghai.gov.cn/en-Individuals-BankingandPayments-Payments/20260921/c2c94d06a0454c8fa05386b80d0ae865.html', publisher='Shanghai Gov', tier='S1', excerpt='Alipay/WeChat foreign card ¥200 zero-fee threshold and 3% fee above ¥200'),
        ),
    ),
})


HSR_GATE_CLOSES_I18N: Mapping[str, str] = _i18n(
    zh='发车前5分钟停检',
    en='Gate closes -5m',
    fr='Fermeture -5 min',
    ja='発車5分前締切',
    ru='Закрытие -5 мин',
    es='Cierra -5 min',
    ko='출발 5분 전 마감',
    de='Gate zu -5 Min.',
)

HSR_GATE_LABEL_I18N: Mapping[str, str] = _i18n(
    zh='检票口',
    en='Gate',
    fr='Porte',
    ja='改札口',
    ru='Выход',
    es='Puerta',
    ko='개찰구',
    de='Gate',
)

HSR_PLATFORM_COLOR_I18N: Mapping[str, Mapping[str, str]] = MappingProxyType({
    'green': _i18n(zh='绿色地标', en='Green marker', fr='Repère vert', ja='緑の乗車位置', ru='Зелёная разметка', es='Marca verde', ko='초록색 표지', de='Grüne Markierung'),
    'blue': _i18n(zh='蓝色地标', en='Blue marker', fr='Repère bleu', ja='青の乗車位置', ru='Синяя разметка', es='Marca azul', ko='파란색 표지', de='Blaue Markierung'),
    'yellow': _i18n(zh='黄色地标', en='Yellow marker', fr='Repère jaune', ja='黄の乗車位置', ru='Жёлтая разметка', es='Marca amarilla', ko='노란색 표지', de='Gelbe Markierung'),
    'purple': _i18n(zh='紫色地标', en='Purple marker', fr='Repère violet', ja='紫の乗車位置', ru='Фиолетовая разметка', es='Marca morada', ko='보라색 표지', de='Violette Markierung'),
    'orange': _i18n(zh='橙色地标', en='Orange marker', fr='Repère orange', ja='橙の乗車位置', ru='Оранжевая разметка', es='Marca naranja', ko='주황색 표지', de='Orange Markierung'),
})

HSR_CHECK_LED_I18N: Mapping[str, str] = _i18n(
    zh='看站台LED色标',
    en='Check LED color',
    fr='Voir LED quai',
    ja='ホームLED色確認',
    ru='См. цвет на табло',
    es='Ver color LED',
    ko='승강장 LED 색상',
    de='LED-Farbe prüfen',
)

HSR_MANUAL_LANE_I18N: Mapping[str, str] = _i18n(
    zh='最右侧人工通道',
    en='Manual lane',
    fr='Voie manuelle',
    ja='右端有人通路',
    ru='Ручной проход',
    es='Carril manual',
    ko='유인 통로',
    de='Manueller Durchgang',
)


def format_hsr_live_activity_copy(
    *,
    train_code: str,
    gate_code: str | None,
    platform_color: str | None,
    locale: str,
) -> tuple[str, str]:
    """Return 8-language Zero-PII `(primaryTitle, secondarySubtitle)` for S06 Live Activity."""
    loc = normalize_proactive_locale(locale)
    primary = f'{train_code} · {HSR_GATE_CLOSES_I18N[loc]}'[:48]
    parts: list[str] = []
    if gate_code:
        parts.append(f'{HSR_GATE_LABEL_I18N[loc]} {gate_code}')
    if platform_color and platform_color in HSR_PLATFORM_COLOR_I18N:
        parts.append(HSR_PLATFORM_COLOR_I18N[platform_color][loc])
    else:
        parts.append(HSR_CHECK_LED_I18N[loc])
    parts.append(HSR_MANUAL_LANE_I18N[loc])
    secondary = ' · '.join(parts)[:64]
    return primary, secondary


@lru_cache(maxsize=1)
def load_verified_attraction_rules() -> tuple[dict[str, Any], ...]:
    """Load the 49 verified attraction booking rules from `cj_fact`."""
    raw = json.loads(_ATTRACTION_RULES_PATH.read_text(encoding='utf-8'))
    return tuple(raw.get('rules', ()))


def official_only_venue_ids() -> frozenset[str]:
    """Return all venue rule IDs locked to `partner_links: false` (ADR-0018 zero-commission redline)."""
    return frozenset(
        str(rule['id'])
        for rule in load_verified_attraction_rules()
        if rule.get('partner_links') is False
    )


def export_schema_b_pack() -> dict[str, Any]:
    """Export all 10 Proactive 2.0 scenario rules as a Schema B compliant JSON pack."""
    return {
        'version': 1,
        'domain': 'policies_safety',
        'pack_id': 'build114-proactive-2-0-scenarios',
        'generated_on': '2026-12-30',
        'entries': [SCENARIO_REGISTRY[sid].to_schema_b_entry() for sid in ALL_SCENARIO_IDS],
    }
