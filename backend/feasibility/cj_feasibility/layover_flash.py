"""Transit Flash (#B01): 6-24h international layover dynamic turnback & 240h eligibility engine.

Pure deterministic module (no DB, HTTP, or LLM I/O):
  - Supports 6 international transit hubs: PVG, PKX, PEK, CAN (T2/T3), TFU, HKG.
  - Reuses `cj_feasibility.visa_stay.evaluate` against `arrival_rules.v1.json` for official
    30-day visa-free & 240-hour transit checks on Mainland CN hubs; HKG uses independent HKSAR
    immigration guidance (never conflated with Mainland 240h TWOV).
  - Computes conservative, fail-closed return turnback deadlines using exact integer math:
        buffered_return = (live_transfer_mins * 135 + 99) // 100
        latest_turnback = next_departure
                          - intl_checkin_security_buffer(150m)
                          - buffered_return
                          - luggage_pickup(20m)
  - Fail-Closed Compliance Redlines:
      1. Layovers exceeding 24h (> 1440 min) fail closed to standard Trip planning.
      2. Mainland CN hubs fail closed when itinerary is `A -> CN -> A` (including airport/alias
         normalization such as NRT/HND -> JP, UK -> GB, HKG -> HK), when origin/onward is a
         domestic Mainland CN leg (`CN`), when nationality is missing/unverified/not covered
         by 30d visa-free or 240h transit, or when `net_city_window_mins < 210` (< 3.5h).
      3. `HK/MO/TW` are explicitly recognized as valid third-country/region legs under 240h TWOV.
      4. `stay_days` is always computed from `(dep.date() - arr.date()).days + 1` (never hardcoded to 1),
         and `today` defaults to real Beijing calendar date (never impersonated by `arrival_at.date()`).
      5. L0 free tool & ADR-0018 §4.3 unbundled disclosure: lists only independent third-party
         field services with separate sellers/terms (zero fictitious digital SKUs, zero bundled totals).
      6. Zero PII: never accepts or outputs passport numbers, PNR codes, or passenger names.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Any, Mapping

from . import visa_stay as vs

BEIJING = timezone(timedelta(hours=8))

DEFAULT_INTL_CHECKIN_SECURITY_BUFFER_MINS = 150
CONGESTION_NUMERATOR = 135
CONGESTION_DENOMINATOR = 100
DEFAULT_LUGGAGE_PICKUP_MINS = 20
MIN_NET_CITY_WINDOW_MINS = 210  # 3.5 hours hard fail-closed floor
MAX_LAYOVER_MINS = 1440  # 24 hours hard fail-closed ceiling for Transit Flash
TURNBACK_ALERT_LEAD_MINS = 30
INBOUND_EXIT_CHECKED_THROUGH_MINS = 45
INBOUND_EXIT_RECLAIM_BAGS_MINS = 75

# Unified cross-platform input bounds (aligned with Web & iOS)
MIN_ARRIVAL_DELAY_MINS = 0
MAX_ARRIVAL_DELAY_MINS = 480
MIN_LIVE_TRANSFER_MINS = 15
MAX_LIVE_TRANSFER_MINS = 150

DISCLAIMER_ZH = '临时入境许可是否放行以机场边检现场最终裁量为准；返程倒计时仅为确定性辅助估算，非航班准点或值机放行担保。'
DISCLAIMER_EN = (
    'Temporary entry approval is strictly subject to on-site airport immigration officer discretion. '
    'The turnback countdown is a deterministic planning estimate, not a flight-punctuality or boarding guarantee.'
)
HKG_IMMIGRATION_NOTICE_ZH = '香港国际机场适用香港特别行政区独立出入境政策（不适用中国内地240小时过境免签），是否免签入境及停留天数以香港入境事务处现场裁量为准。'
HKG_IMMIGRATION_NOTICE_EN = (
    'Hong Kong International Airport is governed by independent Hong Kong SAR immigration rules '
    '(not Mainland China 240-hour TWOV). Entry eligibility is decided on site by Hong Kong Immigration.'
)
ADR_0018_UNBUNDLED_NOTE_ZH = '合规拆单声明（ADR-0018）：本计算器免费使用；机场快线、行李寄存、通信流量、接送机与贵宾厅均由各自独立服务方单独计价与退改，绝不打包合成总价售卖。'
ADR_0018_UNBUNDLED_NOTE_EN = (
    'ADR-0018 unbundled disclosure: this calculator is free. Airport rail, luggage counters, connectivity, '
    'transfers, and lounges are priced and governed independently by each third-party seller and are never bundled.'
)

# Normalize airport IATA codes and common country aliases to ISO-2 region codes for A->CN->A & CN domestic detection.
# HK / MO / TW remain distinct third regions under China's 240h transit policy.
_REGION_ALIAS_MAP: dict[str, str] = {
    # Mainland China (domestic leg — NOT an international third region)
    'CHN': 'CN', 'PRC': 'CN', 'CHINA': 'CN',
    'PVG': 'CN', 'SHA': 'CN', 'PEK': 'CN', 'PKX': 'CN', 'CAN': 'CN', 'TFU': 'CN', 'CTU': 'CN',
    'SZX': 'CN', 'CKG': 'CN', 'XIY': 'CN', 'HGH': 'CN', 'NKG': 'CN', 'WUH': 'CN', 'KMG': 'CN',
    'XMN': 'CN', 'TAO': 'CN', 'DLC': 'CN', 'CSX': 'CN', 'HAK': 'CN', 'SYX': 'CN',
    # Hong Kong / Macao / Taiwan (distinct third regions eligible under 240h TWOV)
    'HKG': 'HK', 'HONGKONG': 'HK',
    'MFM': 'MO', 'MACAU': 'MO', 'MACAO': 'MO',
    'TPE': 'TW', 'TSA': 'TW', 'KHH': 'TW', 'RMQ': 'TW', 'TAIWAN': 'TW',
    # Major overseas countries & international gateway airport codes
    'USA': 'US', 'JFK': 'US', 'LAX': 'US', 'SFO': 'US', 'ORD': 'US', 'SEA': 'US', 'DFW': 'US', 'EWR': 'US', 'DTW': 'US',
    'UK': 'GB', 'GBR': 'GB', 'LHR': 'GB', 'LGW': 'GB', 'MAN': 'GB',
    'CAN_COUNTRY': 'CA', 'YVR': 'CA', 'YYZ': 'CA', 'YUL': 'CA',
    'JPN': 'JP', 'NRT': 'JP', 'HND': 'JP', 'KIX': 'JP', 'FUK': 'JP', 'NGO': 'JP', 'CTS': 'JP',
    'KOR': 'KR', 'ICN': 'KR', 'GMP': 'KR', 'PUS': 'KR', 'CJU': 'KR',
    'SGP': 'SG', 'SIN': 'SG',
    'THA': 'TH', 'BKK': 'TH', 'DMK': 'TH', 'HKT': 'TH', 'CNX': 'TH',
    'MYS': 'MY', 'KUL': 'MY', 'PEN': 'MY',
    'VNM': 'VN', 'SGN': 'VN', 'HAN': 'VN', 'DAD': 'VN',
    'PHL': 'PH', 'MNL': 'PH',
    'IDN': 'ID', 'CGK': 'ID', 'DPS': 'ID',
    'AUS': 'AU', 'SYD': 'AU', 'MEL': 'AU', 'BNE': 'AU', 'PER': 'AU',
    'NZL': 'NZ', 'AKL': 'NZ',
    'FRA': 'DE', 'MUC': 'DE', 'BER': 'DE', 'DEU': 'DE',
    'CDG': 'FR', 'ORY': 'FR', 'NCE': 'FR',
    'AMS': 'NL', 'NLD': 'NL',
    'MAD': 'ES', 'BCN': 'ES', 'ESP': 'ES',
    'FCO': 'IT', 'MXP': 'IT', 'ITA': 'IT',
    'ZRH': 'CH', 'GVA': 'CH', 'CHE': 'CH',
    'SVO': 'RU', 'DME': 'RU', 'LED': 'RU', 'RUS': 'RU',
    'DXB': 'AE', 'AUH': 'AE', 'ARE': 'AE',
    'DOH': 'QA', 'QAT': 'QA',
    'IST': 'TR', 'SAW': 'TR', 'TUR': 'TR',
    'DEL': 'IN', 'BOM': 'IN', 'BLR': 'IN', 'IND': 'IN',
}


def normalize_region_token(raw: str | None) -> str:
    """Normalize a country/region or major gateway airport code to an uppercase ISO-2 region token."""
    if not raw or not isinstance(raw, str):
        return ''
    cleaned = raw.strip().upper().replace(' ', '').replace('-', '').replace('_', '')
    if not cleaned:
        return ''
    if cleaned in _REGION_ALIAS_MAP:
        return _REGION_ALIAS_MAP[cleaned]
    return cleaned


def ceil_congested_transfer_mins(live_transfer_mins: int) -> int:
    """Exact integer ceiling for `live_transfer_mins * 1.35` (avoids IEEE-754 float drift like 180*1.35=243.00000000000003)."""
    return (live_transfer_mins * CONGESTION_NUMERATOR + CONGESTION_DENOMINATOR - 1) // CONGESTION_DENOMINATOR


def _default_arrival_rules() -> Mapping[str, Any] | None:
    try:
        from cj_fact import arrival
        return arrival.load_rules()
    except Exception:
        return None


@dataclass(frozen=True)
class LuggageStorageSpot:
    terminal: str
    location_en: str
    location_zh: str
    hours: str
    price_anchor: str
    qr_locker_supported: bool
    qr_note_en: str
    qr_note_zh: str

    def to_dict(self) -> dict[str, Any]:
        return {
            'terminal': self.terminal,
            'location_en': self.location_en,
            'location_zh': self.location_zh,
            'hours': self.hours,
            'price_anchor': self.price_anchor,
            'qr_locker_supported': self.qr_locker_supported,
            'qr_note_en': self.qr_note_en,
            'qr_note_zh': self.qr_note_zh,
        }


@dataclass(frozen=True)
class MicroRoutePlan:
    tier_hours: float  # 2.5, 4.5, or 7.0
    min_net_window_mins: int
    title_en: str
    title_zh: str
    corridor_en: str
    corridor_zh: str
    max_radius_from_express_mins: int
    stops_en: tuple[str, ...]
    stops_zh: tuple[str, ...]
    food_highlight_en: str
    food_highlight_zh: str

    def to_dict(self) -> dict[str, Any]:
        return {
            'tier_hours': self.tier_hours,
            'min_net_window_mins': self.min_net_window_mins,
            'title_en': self.title_en,
            'title_zh': self.title_zh,
            'corridor_en': self.corridor_en,
            'corridor_zh': self.corridor_zh,
            'max_radius_from_express_mins': self.max_radius_from_express_mins,
            'stops_en': list(self.stops_en),
            'stops_zh': list(self.stops_zh),
            'food_highlight_en': self.food_highlight_en,
            'food_highlight_zh': self.food_highlight_zh,
        }


@dataclass(frozen=True)
class AirsideOption:
    category: str  # 'lounge' | 'rest' | 'dining'
    name_en: str
    name_zh: str
    location: str
    detail_en: str
    detail_zh: str
    price_anchor: str
    seller_name: str

    def to_dict(self) -> dict[str, Any]:
        return {
            'category': self.category,
            'name_en': self.name_en,
            'name_zh': self.name_zh,
            'location': self.location,
            'detail_en': self.detail_en,
            'detail_zh': self.detail_zh,
            'price_anchor': self.price_anchor,
            'seller_name': self.seller_name,
        }


@dataclass(frozen=True)
class UnbundledServiceItem:
    item_id: str
    category: str
    title_en: str
    title_zh: str
    seller_name: str
    price_anchor: str
    terms_en: str
    terms_zh: str
    bundled: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            'item_id': self.item_id,
            'category': self.category,
            'title_en': self.title_en,
            'title_zh': self.title_zh,
            'seller_name': self.seller_name,
            'price_anchor': self.price_anchor,
            'terms_en': self.terms_en,
            'terms_zh': self.terms_zh,
            'bundled': False,
        }


@dataclass(frozen=True)
class LayoverHubSpec:
    code: str
    city_key: str
    city_en: str
    city_zh: str
    airport_en: str
    airport_zh: str
    is_mainland_cn: bool
    default_terminal: str
    terminals: tuple[str, ...]
    driver_card_main_zh: Mapping[str, str]
    driver_card_address_zh: Mapping[str, str]
    terminal_transit_note_en: Mapping[str, str]
    terminal_transit_note_zh: Mapping[str, str]
    express_name_en: str
    express_name_zh: str
    default_live_transfer_mins: int
    last_express_to_airport: str
    express_fare_anchor: str
    express_operator: str
    luggage_spots: tuple[LuggageStorageSpot, ...]
    micro_routes: tuple[MicroRoutePlan, ...]
    airside_options: tuple[AirsideOption, ...]


HUBS: dict[str, LayoverHubSpec] = {
    'PVG': LayoverHubSpec(
        code='PVG',
        city_key='CN_310000',
        city_en='Shanghai',
        city_zh='上海',
        airport_en='Shanghai Pudong International Airport',
        airport_zh='上海浦东国际机场',
        is_mainland_cn=True,
        default_terminal='T2',
        terminals=('T1', 'T2'),
        driver_card_main_zh={
            'T1': '上海浦东国际机场1号航站楼（国际出发）',
            'T2': '上海浦东国际机场2号航站楼（国际出发）',
        },
        driver_card_address_zh={
            'T1': '上海市浦东新区迎宾高速6000号（1号航站楼出发层）',
            'T2': '上海市浦东新区迎宾高速6000号（2号航站楼出发层）',
        },
        terminal_transit_note_en={
            'T1': 'Walk via T1–T2 central walkway to Maglev & Metro Line 2 station.',
            'T2': 'Walk directly from T2 concourse to Maglev & Metro Line 2 station.',
        },
        terminal_transit_note_zh={
            'T1': '经T1与T2中央连廊步行前往磁悬浮与地铁2号线车站。',
            'T2': '由T2大厅步行直达磁悬浮与地铁2号线车站。',
        },
        express_name_en='Shanghai Maglev + Metro Line 2',
        express_name_zh='上海磁悬浮 + 地铁2号线',
        default_live_transfer_mins=38,
        last_express_to_airport='21:40 (Maglev Longyang Rd -> PVG) / 22:00 (Metro Line 2)',
        express_fare_anchor='RMB 50 (Maglev, RMB 40 with same-day flight ticket) + RMB 4–6 Metro',
        express_operator='Shanghai Maglev Transportation & Shanghai Metro',
        luggage_spots=(
            LuggageStorageSpot(
                terminal='T1',
                location_en='T1 3F Departures Doors 4–5 & 1F Arrivals Doors 6–7',
                location_zh='1号航站楼三层出发4-5号门 / 一层到达6-7号门',
                hours='06:00–23:00',
                price_anchor='RMB 15–50 / bag / day',
                qr_locker_supported=True,
                qr_note_en='Scan locker QR with Alipay or WeChat Pay; passport required at staffed counter.',
                qr_note_zh='支持支付宝/微信扫码开柜；人工寄存柜台需出示护照登记。',
            ),
            LuggageStorageSpot(
                terminal='T2',
                location_en='T2 3F Departures Island A (24h) & 2F Arrivals Gate 10',
                location_zh='2号航站楼三层出发A岛（24小时）/ 二层到达10号口',
                hours='24h (T2 3F Island A)',
                price_anchor='RMB 15–50 / bag / day',
                qr_locker_supported=True,
                qr_note_en='24-hour counter at T2 3F Island A plus Alipay/WeChat Pay smart lockers.',
                qr_note_zh='2号航站楼三层A岛24小时人工寄存，旁设支付宝/微信扫码智能柜。',
            ),
        ),
        micro_routes=(
            MicroRoutePlan(
                tier_hours=2.5,
                min_net_window_mins=210,
                title_en='Lujiazui Skyline Sprint (Maglev + Line 2)',
                title_zh='陆家嘴天际线闪电线（磁悬浮+2号线）',
                corridor_en='PVG Maglev -> Longyang Rd -> Lujiazui Station (Line 2)',
                corridor_zh='浦东磁悬浮 -> 龙阳路 -> 地铁2号线陆家嘴站',
                max_radius_from_express_mins=12,
                stops_en=('Lujiazui Riverside Promenade', 'Shanghai Tower Exterior Plaza', 'Quick Shengjianbao stop'),
                stops_zh=('陆家嘴滨江步道', '上海中心大厦广场', '快捷生煎包茶歇'),
                food_highlight_en='Pan-fried Shengjianbao & iced osmanthus oolong near Lujiazui Exit 6',
                food_highlight_zh='陆家嘴6号口附近鲜肉生煎与桂花乌龙',
            ),
            MicroRoutePlan(
                tier_hours=4.5,
                min_net_window_mins=270,
                title_en='The Bund & Yu Garden Classics (Maglev Axis)',
                title_zh='外滩与城隍庙经典线（磁悬浮直达轴线）',
                corridor_en='PVG Maglev -> Longyang Rd -> East Nanjing Rd / Yuyuan (Line 2/10)',
                corridor_zh='浦东磁悬浮 -> 龙阳路 -> 南京东路/豫园（2/10号线）',
                max_radius_from_express_mins=15,
                stops_en=('The Bund Waterfront', 'Yuyuan Old Street & Nine-Zigzag Bridge', 'Nanxiang Xiaolongbao'),
                stops_zh=('外滩万国建筑博览群', '豫园老街与九曲桥', '南翔小笼包'),
                food_highlight_en='Nanxiang steamed soup dumplings (Xiaolongbao) at Yuyuan Bazaar',
                food_highlight_zh='城隍庙南翔小笼包配蟹粉汤包',
            ),
            MicroRoutePlan(
                tier_hours=7.0,
                min_net_window_mins=420,
                title_en='Bund + Yu Garden + Xintiandi Grand Layover',
                title_zh='外滩 + 豫园 + 新天地深度微旅行',
                corridor_en='PVG Maglev -> Longyang Rd -> Line 2/10 Loop (Bund -> Yuyuan -> Xintiandi)',
                corridor_zh='浦东磁悬浮 -> 龙阳路 -> 2/10号线外滩-豫园-新天地环线',
                max_radius_from_express_mins=15,
                stops_en=('The Bund & Waibaidu Bridge', 'Yu Garden Classical Courtyard', 'Xintiandi Shikumen & Coffee'),
                stops_zh=('外滩与外白渡桥', '豫园古典园林', '新天地石库门街区与咖啡'),
                food_highlight_en='Xiaolongbao lunch at Yuyuan + specialty coffee in Xintiandi',
                food_highlight_zh='豫园小笼包午餐 + 新天地精品咖啡与本帮点心',
            ),
        ),
        airside_options=(
            AirsideOption(
                category='lounge',
                name_en='PVG T2 International First/Business Lounge (D69 / D73)',
                name_zh='浦东T2国际出发贵宾厅（D69/D73附近）',
                location='T2 Intl Airside Gates D69 / D73',
                detail_en='Hot shower suites, freshly cooked noodles, high-speed Wi-Fi and quiet recliners.',
                detail_zh='提供淋浴间、现煮面档、安静休息座椅与无线网络。',
                price_anchor='RMB 220–360 / 3h (or Priority Pass / DragonPass)',
                seller_name='Airport Lounge Operator / DragonPass',
            ),
            AirsideOption(
                category='rest',
                name_en='PVG T2 Hourly Transit Rest Pods & Dazhong Airport Hotel',
                name_zh='浦东机场中转钟点休息舱 / 大众空港宾馆',
                location='T1–T2 Walkway & T2 Airside',
                detail_en='Private nap pods or 4-hour transit rooms between T1 and T2 without leaving the airport.',
                detail_zh='短时睡眠舱或连廊钟点房，适合红眼与短中转补觉。',
                price_anchor='RMB 180–450 / 3–4h',
                seller_name='Independent Airport Hotel / Rest Pod Operator',
            ),
            AirsideOption(
                category='dining',
                name_en='T2 Airside Shanghainese Xiaolongbao & Yunnan Noodles',
                name_zh='浦东T2候机区本帮小笼与云南米线餐区',
                location='T2 Intl Departures Central Food Court',
                detail_en='Accepts Alipay/WeChat Pay and international cards; zero misconnection risk.',
                detail_zh='支持支付宝/微信及国际卡付款，零误机风险。',
                price_anchor='RMB 55–120 / meal',
                seller_name='Airport Terminal Restaurants',
            ),
        ),
    ),
    'PKX': LayoverHubSpec(
        code='PKX',
        city_key='CN_110000',
        city_en='Beijing',
        city_zh='北京',
        airport_en='Beijing Daxing International Airport',
        airport_zh='北京大兴国际机场',
        is_mainland_cn=True,
        default_terminal='Main',
        terminals=('Main',),
        driver_card_main_zh={
            'Main': '北京大兴国际机场（国际出发）',
        },
        driver_card_address_zh={
            'Main': '北京市大兴区榆垡镇苑景路北京大兴国际机场（4层国际出发）',
        },
        terminal_transit_note_en={
            'Main': 'Take Daxing Airport Express on B1 straight to Caoqiao Station (19 min).',
        },
        terminal_transit_note_zh={
            'Main': '在航站楼B1层直乘大兴机场线，19分钟直达草桥站。',
        },
        express_name_en='Daxing Airport Express -> Caoqiao Station',
        express_name_zh='大兴机场线 -> 草桥站',
        default_live_transfer_mins=42,
        last_express_to_airport='22:30 (Caoqiao -> PKX)',
        express_fare_anchor='RMB 35 (Daxing Express) + RMB 4–5 Metro',
        express_operator='Beijing MTR / Beijing Subway',
        luggage_spots=(
            LuggageStorageSpot(
                terminal='Main',
                location_en='2F Arrivals East/West Counters, 4F Departures Islands B/E & Smart Lockers',
                location_zh='二层到达厅东/西侧人工寄存、四层出发B/E岛及扫码智能柜',
                hours='05:30–23:30 (Smart Lockers 24h)',
                price_anchor='RMB 20–50 / bag / day',
                qr_locker_supported=True,
                qr_note_en='24h Alipay/WeChat Pay smart lockers available on B1/2F near express rail access.',
                qr_note_zh='B1与二层快线入口旁配备24小时支付宝/微信扫码智能寄存柜。',
            ),
        ),
        micro_routes=(
            MicroRoutePlan(
                tier_hours=2.5,
                min_net_window_mins=210,
                title_en='South Axis Tea & Niujie Snacks Sprint (Caoqiao Direct)',
                title_zh='草桥南中轴与牛街小吃闪电线',
                corridor_en='PKX Daxing Express -> Caoqiao Station (19 min) -> Line 19',
                corridor_zh='大兴机场线 -> 草桥站（19分钟）-> 19号线',
                max_radius_from_express_mins=12,
                stops_en=('Caoqiao Park & South Axis Walk', 'Niujie Halal Snacks (2 stops on Line 19)'),
                stops_zh=('草桥公园南中轴漫步', '牛街传统清真小吃（19号线直达两站）'),
                food_highlight_en='Freshly grilled Niujie lamb skewers & sweet Beijing sesame pastries',
                food_highlight_zh='牛街现烤羊肉串与老北京糖火烧、豌豆黄',
            ),
            MicroRoutePlan(
                tier_hours=4.5,
                min_net_window_mins=270,
                title_en='Temple of Heaven & Qianmen Copper Hotpot',
                title_zh='天坛与前门涮肉经典线（大兴快线轴线）',
                corridor_en='PKX Daxing Express -> Caoqiao -> Line 10/8 -> Temple of Heaven & Qianmen',
                corridor_zh='大兴机场线 -> 草桥 -> 天坛南门 + 前门大街',
                max_radius_from_express_mins=15,
                stops_en=('Temple of Heaven Hall of Prayer', 'Qianmen Historic Street', 'Beijing Copper-Pot Hotpot'),
                stops_zh=('天坛祈年殿', '前门大街老字号', '老北京铜锅涮肉'),
                food_highlight_en='Hand-sliced lamb copper-pot hotpot near Qianmen Gate',
                food_highlight_zh='前门手切鲜羊肉铜锅涮肉配麻酱小料',
            ),
            MicroRoutePlan(
                tier_hours=7.0,
                min_net_window_mins=420,
                title_en='Temple of Heaven + Dashilar Hutongs + Peking Duck',
                title_zh='天坛 + 大栅栏胡同 + 北京烤鸭深度线',
                corridor_en='PKX Daxing Express -> Caoqiao -> Temple of Heaven -> Qianmen / Dashilar',
                corridor_zh='大兴机场线 -> 草桥 -> 天坛 -> 前门大栅栏胡同',
                max_radius_from_express_mins=15,
                stops_en=('Temple of Heaven Park', 'Yangmeizhu Xiejie Creative Hutong', 'Traditional Roast Duck Lunch'),
                stops_zh=('天坛公园全景', '杨梅竹斜街文创胡同', '老字号挂炉烤鸭'),
                food_highlight_en='Wood-fired Peking Roast Duck & Zhajiangmian on Qianmen / Dashilar',
                food_highlight_zh='挂炉北京烤鸭配老北京炸酱面',
            ),
        ),
        airside_options=(
            AirsideOption(
                category='rest',
                name_en='Aerotel Beijing (Inside PKX Terminal)',
                name_zh='北京大兴机场遨途酒店（航站楼内钟点房）',
                location='PKX Northeast Pier 2F',
                detail_en='Bookable in 3h/6h blocks with private bed and rain shower right inside the terminal.',
                detail_zh='航站楼内3/6小时灵活钟点房，含独立床铺与淋浴。',
                price_anchor='RMB 380–680 / 3–6h',
                seller_name='Aerotel / Plaza Premium Group',
            ),
            AirsideOption(
                category='lounge',
                name_en='PKX International Airside Lounge & Shower Suites',
                name_zh='大兴机场国际出发贵宾休息室',
                location='PKX Intl Departures 3F–4F',
                detail_en='Quiet seating, Beijing hot dishes, showers and flight-board monitoring.',
                detail_zh='提供热食、淋浴间与实时航班屏显。',
                price_anchor='RMB 240–380 / 3h (or DragonPass / Priority Pass)',
                seller_name='Airport Lounge Operator / DragonPass',
            ),
            AirsideOption(
                category='dining',
                name_en='5F Chinese Garden Courtyard & Terminal Roast Duck Dining',
                name_zh='五层中国园空中庭院与航站楼京味餐饮',
                location='PKX Intl Pier 5F Courtyard & 3F Food Court',
                detail_en='Free open-air classical courtyard garden plus terminal-priced Peking duck sets.',
                detail_zh='免费打卡航站楼中国园庭院，同层享明码标价京味简餐。',
                price_anchor='RMB 60–150 / meal',
                seller_name='PKX Terminal Restaurants',
            ),
        ),
    ),
    'PEK': LayoverHubSpec(
        code='PEK',
        city_key='CN_110000',
        city_en='Beijing',
        city_zh='北京',
        airport_en='Beijing Capital International Airport',
        airport_zh='北京首都国际机场',
        is_mainland_cn=True,
        default_terminal='T3',
        terminals=('T2', 'T3'),
        driver_card_main_zh={
            'T2': '北京首都国际机场2号航站楼（国际出发）',
            'T3': '北京首都国际机场3号航站楼（国际出发）',
        },
        driver_card_address_zh={
            'T2': '北京市顺义区首都机场2号航站楼（二层国际出发）',
            'T3': '北京市顺义区首都机场3号航站楼（四层国际出发）',
        },
        terminal_transit_note_en={
            'T2': 'Board Capital Airport Express at T2 basement station to Dongzhimen / Beixinqiao.',
            'T3': 'Board Capital Airport Express at T3 GTC to Dongzhimen / Beixinqiao.',
        },
        terminal_transit_note_zh={
            'T2': '在2号航站楼地下站乘首都机场线直达东直门/北新桥。',
            'T3': '在3号航站楼交通中心乘首都机场线直达东直门/北新桥。',
        },
        express_name_en='Capital Airport Express -> Dongzhimen / Beixinqiao',
        express_name_zh='首都机场线 -> 东直门 / 北新桥',
        default_live_transfer_mins=42,
        last_express_to_airport='22:30 (Beixinqiao -> PEK T3/T2)',
        express_fare_anchor='RMB 25 (Capital Airport Express) + RMB 3–5 Metro',
        express_operator='Beijing Subway',
        luggage_spots=(
            LuggageStorageSpot(
                terminal='T3',
                location_en='T3-C 2F Arrivals East & West Baggage Counters (24h)',
                location_zh='3号航站楼T3-C二层到达东西两侧24小时行李寄存',
                hours='24h',
                price_anchor='RMB 20–50 / bag / day',
                qr_locker_supported=True,
                qr_note_en='24h staffed counters in T3-C arrivals plus Alipay/WeChat Pay payment.',
                qr_note_zh='T3-C二层到达东西两侧均设24小时人工寄存，支持支付宝/微信支付。',
            ),
            LuggageStorageSpot(
                terminal='T2',
                location_en='T2 1F Arrivals Gate 9 & 2F Departures Counter',
                location_zh='2号航站楼一层到达9号门 / 二层出发寄存处',
                hours='06:00–23:00',
                price_anchor='RMB 20–50 / bag / day',
                qr_locker_supported=True,
                qr_note_en='Passport required at staffed counter; Alipay and WeChat Pay accepted.',
                qr_note_zh='人工柜台需凭护照登记，支持支付宝/微信扫码结算。',
            ),
        ),
        micro_routes=(
            MicroRoutePlan(
                tier_hours=2.5,
                min_net_window_mins=210,
                title_en='Guijie Food Street & Hutong Dash (Beixinqiao Exit)',
                title_zh='北新桥簋街京味速览线',
                corridor_en='PEK Airport Express -> Beixinqiao Station (direct terminus)',
                corridor_zh='首都机场线 -> 北新桥站（终点直达）',
                max_radius_from_express_mins=10,
                stops_en=('Beixinqiao Historic Crossroads', 'Guijie Lantern Street Food Tasting'),
                stops_zh=('北新桥老街区', '簋街特色京味美食'),
                food_highlight_en='Hand-pulled noodles, lamb skewers or spicy crayfish steps from Beixinqiao',
                food_highlight_zh='北新桥出口步行即达老北京卤煮、烤串或小龙虾',
            ),
            MicroRoutePlan(
                tier_hours=4.5,
                min_net_window_mins=270,
                title_en='Lama Temple & Wudaoying Hutong (Express Terminus)',
                title_zh='雍和宫与五道营胡同经典线',
                corridor_en='PEK Airport Express -> Beixinqiao -> Yonghegong Lama Temple (1 stop)',
                corridor_zh='首都机场线 -> 北新桥 -> 雍和宫 + 五道营胡同',
                max_radius_from_express_mins=12,
                stops_en=('Yonghegong Lama Temple', 'Guozijian Imperial College Street', 'Wudaoying Hutong Cafes'),
                stops_zh=('雍和宫古刹', '国子监孔庙红墙街', '五道营胡同咖啡馆'),
                food_highlight_en='Hutong rooftop tea & dumplings along Wudaoying Alley',
                food_highlight_zh='五道营胡同京味饺子与屋顶手冲茶歇',
            ),
            MicroRoutePlan(
                tier_hours=7.0,
                min_net_window_mins=420,
                title_en='Lama Temple + Drum Tower + Shichahai Lakes',
                title_zh='雍和宫 + 鼓楼什刹海深度微旅行',
                corridor_en='PEK Airport Express -> Beixinqiao -> Yonghegong -> Gulou / Shichahai',
                corridor_zh='首都机场线 -> 北新桥 -> 雍和宫 -> 鼓楼与什刹海',
                max_radius_from_express_mins=15,
                stops_en=('Yonghegong Lama Temple', 'Bell & Drum Towers', 'Shichahai Lakeside Hutongs & Roast Duck'),
                stops_zh=('雍和宫', '钟鼓楼广场', '什刹海湖畔胡同与烤鸭'),
                food_highlight_en='Roast duck lunch near Shichahai + traditional yogurt along Gulou',
                food_highlight_zh='什刹海烤鸭午餐 + 鼓楼老北京瓷瓶酸奶',
            ),
        ),
        airside_options=(
            AirsideOption(
                category='lounge',
                name_en='PEK T3-E International BGS / Air China Lounge',
                name_zh='首都机场T3-E国际出发贵宾休息室',
                location='T3-E Intl Airside Mezzanine',
                detail_en='Shower rooms, Chinese hot buffet, quiet nap zones and espresso bar.',
                detail_zh='含淋浴间、中式热餐自助、安静休息区。',
                price_anchor='RMB 220–360 / 3h (or Priority Pass / DragonPass)',
                seller_name='BGS / Airport Lounge Operator',
            ),
            AirsideOption(
                category='rest',
                name_en='PEK T3-E Hourly Transit Lounge & Sleeping Cabins',
                name_zh='首都机场T3-E隔离区内钟点计时休息室',
                location='T3-E Airside Gate E10 Area',
                detail_en='Airside private single/double cabins with shower access; zero immigration formalities.',
                detail_zh='国际隔离区内独立单/双人计时房，免入境直接休息。',
                price_anchor='RMB 200–480 / 3–4h',
                seller_name='PEK Airside Hourly Lounge Operator',
            ),
            AirsideOption(
                category='dining',
                name_en='T3-E Airside Beijing Noodles & Tea Pavilion',
                name_zh='T3-E候机区京味炸酱面与茶饮区',
                location='T3-E Central Concourse',
                detail_en='24h quick hot meals and coffee right next to international gates.',
                detail_zh='国际登机口旁24小时热食简餐与茶饮。',
                price_anchor='RMB 50–120 / meal',
                seller_name='PEK Terminal Restaurants',
            ),
        ),
    ),
    'CAN': LayoverHubSpec(
        code='CAN',
        city_key='CN_440100',
        city_en='Guangzhou',
        city_zh='广州',
        airport_en='Guangzhou Baiyun International Airport',
        airport_zh='广州白云国际机场',
        is_mainland_cn=True,
        default_terminal='T2',
        terminals=('T2', 'T3'),
        driver_card_main_zh={
            'T2': '广州白云国际机场2号航站楼（国际出发）',
            'T3': '广州白云国际机场3号航站楼（国际出发）',
        },
        driver_card_address_zh={
            'T2': '广东省广州市白云区机场大道白云国际机场2号航站楼（三层国际出发）',
            'T3': '广东省广州市白云区广州白云国际机场3号航站楼（国际出发层）',
        },
        terminal_transit_note_en={
            'T2': 'From T2, take Metro Line 3 directly at Airport North Station. Confirm T2 vs T3 with your airline (old T1 closed).',
            'T3': 'From T3 GTC, take intercity rail at Baiyun Airport East (白云机场东) or shuttle bus to Gaozeng Metro Station. Confirm T2 vs T3 with your airline.',
        },
        terminal_transit_note_zh={
            'T2': 'T2 可在机场北站直乘地铁3号线（旧T1已关闭转场，返程请按航司确认T2或T3）。',
            'T3': 'T3 综合交通中心连接城际「白云机场东」站，或乘接驳公交至高增站换地铁（T2与T3进城方式不同，请先确认航站楼）。',
        },
        express_name_en='T2 Metro Line 3 (Airport North) / T3 Intercity Rail (白云机场东) & Gaozeng Shuttle',
        express_name_zh='T2 地铁3号线（机场北站）/ T3 城际「白云机场东」站与高增接驳公交',
        default_live_transfer_mins=45,
        last_express_to_airport='23:00 (Metro Line 3 -> T2 Airport North; verify T3 intercity / Gaozeng shuttle hours on site)',
        express_fare_anchor='RMB 7–8 Metro Line 3 (T2) / Intercity or Gaozeng shuttle tariff (T3)',
        express_operator='Guangzhou Metro & Guangdong Intercity Rail',
        luggage_spots=(
            LuggageStorageSpot(
                terminal='T2',
                location_en='T2 3F Cloud Market (云集市) & 1F Arrivals Hall Storage',
                location_zh='2号航站楼三层云集市及一层到达厅行李寄存处',
                hours='05:30–23:30',
                price_anchor='RMB 15–45 / bag / day',
                qr_locker_supported=True,
                qr_note_en='Alipay/WeChat Pay smart lockers plus staffed luggage storage at T2 3F Cloud Market.',
                qr_note_zh='三层云集市与一层到达厅支持支付宝/微信扫码开柜及人工寄存。',
            ),
            LuggageStorageSpot(
                terminal='T3',
                location_en='T3 GTC Transport Center & Departures Hall Left-Luggage (follow on-site airport signage)',
                location_zh='3号航站楼综合交通中心及出发大厅行李寄存区（按航站楼现场导视确认柜位）',
                hours='Verify posted T3 hours on site (smart lockers 24h)',
                price_anchor='RMB 15–45 / bag / day (verify on-site tariff)',
                qr_locker_supported=True,
                qr_note_en='Confirm T3 vs T2 terminal before storing bags; Alipay/WeChat Pay accepted at lockers & counters.',
                qr_note_zh='寄存前务必确认下程为T3还是T2；智能柜与柜台支持支付宝/微信付款。',
            ),
        ),
        micro_routes=(
            MicroRoutePlan(
                tier_hours=2.5,
                min_net_window_mins=210,
                title_en='Zhujiang New Town Express Dim Sum Sprint',
                title_zh='珠江新城极速早茶闪电线',
                corridor_en='CAN T2 Line 3 (Airport North) / T3 Gaozeng Shuttle -> Zhujiang New Town',
                corridor_zh='白云T2地铁3号线（机场北）/ T3城际或高增接驳 -> 珠江新城',
                max_radius_from_express_mins=10,
                stops_en=('Flower City Square CBD', 'Cantonese Dim Sum Tea House (Exit B/D)'),
                stops_zh=('花城广场中轴线', '珠江新城老字号粤式茶楼'),
                food_highlight_en='Shrimp Har Gow, Red Rice Rolls & Pu-erh tea right off Line 3',
                food_highlight_zh='3号线出站即享鲜虾饺、金莎红米肠与普洱早茶',
            ),
            MicroRoutePlan(
                tier_hours=4.5,
                min_net_window_mins=270,
                title_en='Dian Dou De Dim Sum + Canton Tower Riverfront',
                title_zh='珠江新城 + 点都德早茶 + 广州塔滨江线',
                corridor_en='CAN T2/T3 Rail Axis -> Zhujiang New Town -> Canton Tower (1 stop)',
                corridor_zh='白云T2/T3轨道轴线 -> 珠江新城 + 广州塔',
                max_radius_from_express_mins=15,
                stops_en=('Dian Dou De Cantonese Dim Sum', 'Flower City Square & Opera House', 'Canton Tower Pearl Riverfront'),
                stops_zh=('点都德粤式早茶', '花城广场与广州大剧院', '广州塔珠江滨江步道'),
                food_highlight_en='Dian Dou De signature Dim Sum feast + Cantonese milk tea',
                food_highlight_zh='点都德经典点心拼盘与广式丝袜奶茶',
            ),
            MicroRoutePlan(
                tier_hours=7.0,
                min_net_window_mins=420,
                title_en='CBD Dim Sum + Canton Tower + Shamian / Yongqingfang',
                title_zh='早茶 + 广州塔 + 沙面/永庆坊深度微旅行',
                corridor_en='CAN T2/T3 -> Line 3 Zhujiang New Town -> Line 1 Shamian / Huangsha',
                corridor_zh='白云T2/T3 -> 3号线珠江新城 -> 1号线沙面/永庆坊',
                max_radius_from_express_mins=15,
                stops_en=('Zhujiang New Town Dim Sum', 'Canton Tower Riverfront', 'Shamian Island & Cantonese Roast Goose'),
                stops_zh=('珠江新城早茶', '广州塔滨江', '沙面欧陆建筑群与广式烧鹅'),
                food_highlight_en='Morning Dim Sum + crispy roast goose & Shunde double-skin milk pudding',
                food_highlight_zh='早茶点心 + 脆皮烧鹅与顺德双皮奶',
            ),
        ),
        airside_options=(
            AirsideOption(
                category='lounge',
                name_en='CAN T2 / T3 International Premium Lounge (Showers & Dim Sum)',
                name_zh='白云机场T2/T3国际出发贵宾厅（含淋浴与粤点）',
                location='T2 / T3 Intl Airside Concourse',
                detail_en='Freshly steamed Cantonese dim sum, hot showers and quiet lounge seating.',
                detail_zh='提供现蒸广式茶点、独立淋浴间与舒适休息区。',
                price_anchor='RMB 200–350 / 3h (or DragonPass / Priority Pass)',
                seller_name='Airport Lounge Operator / DragonPass',
            ),
            AirsideOption(
                category='rest',
                name_en='CAN T2 / T3 Airport Sleep Pods & Hourly Transit Rooms',
                name_zh='白云T2/T3航站楼睡眠舱与钟点休息室',
                location='T2 / T3 GTC & Airside Rest Zone',
                detail_en='Private nap pods billed hourly for 3–6 hour overnight or tight connections.',
                detail_zh='按小时计费独立睡眠舱，适合3-6小时短中转休息。',
                price_anchor='RMB 120–320 / 3h',
                seller_name='CAN Airport Rest Pod Operator',
            ),
            AirsideOption(
                category='dining',
                name_en='T2 / T3 Airside Cantonese Roast Goose & Wonton Noodle Court',
                name_zh='白云T2/T3候机区广式烧腊与云吞面食街',
                location='T2 / T3 Intl Departures Atrium',
                detail_en='Authentic Cantonese roast meats, rice noodle rolls and milk tea airside.',
                detail_zh='隔离区内即可品尝正宗广式烧鹅饭、肠粉与鲜虾云吞面。',
                price_anchor='RMB 48–110 / meal',
                seller_name='CAN Terminal Restaurants',
            ),
        ),
    ),
    'TFU': LayoverHubSpec(
        code='TFU',
        city_key='CN_510100',
        city_en='Chengdu',
        city_zh='成都',
        airport_en='Chengdu Tianfu International Airport',
        airport_zh='成都天府国际机场',
        is_mainland_cn=True,
        default_terminal='T1',
        terminals=('T1', 'T2'),
        driver_card_main_zh={
            'T1': '成都天府国际机场1号航站楼（国际出发）',
            'T2': '成都天府国际机场2号航站楼（国际出发）',
        },
        driver_card_address_zh={
            'T1': '四川省成都市简阳市空港大道天府国际机场1号航站楼（四层国际出发）',
            'T2': '四川省成都市简阳市空港大道天府国际机场2号航站楼（四层国际出发）',
        },
        terminal_transit_note_en={
            'T1': 'Walk via indoor GTC walkway to Metro Line 18 Express (33 min to South Railway Station).',
            'T2': 'Walk via indoor GTC walkway to Metro Line 18 Express (33 min to South Railway Station).',
        },
        terminal_transit_note_zh={
            'T1': '经室内GTC连廊乘地铁18号线快车，33分钟直达火车南站。',
            'T2': '经室内GTC连廊乘地铁18号线快车，33分钟直达火车南站。',
        },
        express_name_en='Chengdu Metro Line 18 Express -> South Railway Station',
        express_name_zh='成都地铁18号线直达快车 -> 火车南站',
        default_live_transfer_mins=48,
        last_express_to_airport='23:00 (South Railway Station -> TFU Line 18 Express)',
        express_fare_anchor='RMB 11–13 (Metro Line 18 Express)',
        express_operator='Chengdu Metro',
        luggage_spots=(
            LuggageStorageSpot(
                terminal='T1',
                location_en='T1 L4 Departures Island B & L2 Arrivals Hall + GTC Smart Lockers',
                location_zh='1号航站楼四层出发B岛、二层到达厅及GTC换乘中心智能柜',
                hours='05:00–24:00 (Smart Lockers 24h)',
                price_anchor='RMB 15–40 / bag / day',
                qr_locker_supported=True,
                qr_note_en='Scan Alipay/WeChat Pay at GTC smart lockers directly above Line 18 Metro entrance.',
                qr_note_zh='18号线地铁入口上方GTC换乘中心设有24小时支付宝/微信扫码寄存柜。',
            ),
            LuggageStorageSpot(
                terminal='T2',
                location_en='T2 L4 Departures Island H & GTC Transport Center',
                location_zh='2号航站楼四层出发H岛及GTC交通中心寄存处',
                hours='05:00–24:00',
                price_anchor='RMB 15–40 / bag / day',
                qr_locker_supported=True,
                qr_note_en='QR lockers and staffed counters both accept Alipay and WeChat Pay.',
                qr_note_zh='人工柜台与智能柜均支持支付宝/微信扫码付款。',
            ),
        ),
        micro_routes=(
            MicroRoutePlan(
                tier_hours=2.5,
                min_net_window_mins=210,
                title_en='South Axis Bamboo Tower & Sichuan Snack Sprint',
                title_zh='火车南站/SKP生机之塔与川味小吃闪电线',
                corridor_en='TFU -> Metro Line 18 Express (33 min) -> Jincheng Plaza East / South Station',
                corridor_zh='天府机场 -> 18号线直达快车（33分钟）-> 锦城广场东/火车南站',
                max_radius_from_express_mins=10,
                stops_en=('Chengdu SKP Bamboo Fountain Park', 'Authentic Sichuan Dan Dan Noodles & Sweet Water Noodles'),
                stops_zh=('成都SKP生机之塔水幕公园', '地道担担面与甜水面体验'),
                food_highlight_en='Zhong dumplings, Dan Dan noodles & bamboo-leaf jasmine tea off Line 18',
                food_highlight_zh='18号线沿线钟水饺、担担面配竹叶青茉莉花茶',
            ),
            MicroRoutePlan(
                tier_hours=4.5,
                min_net_window_mins=270,
                title_en='Taikoo Li + Daci Temple Gaiwan Tea (Line 18 -> Line 1/2)',
                title_zh='春熙路太古里 + 大慈寺盖碗茶经典线',
                corridor_en='TFU -> Line 18 Express -> South Station -> Line 1/2 -> Chunxi Rd / Taikoo Li',
                corridor_zh='天府机场 -> 18号线快车 -> 1/2号线 -> 春熙路太古里',
                max_radius_from_express_mins=15,
                stops_en=('Chunxi Rd Giant Climbing Panda', 'Taikoo Li Open-Air Courtyard', 'Daci Temple Covered-Bowl Tea'),
                stops_zh=('春熙路爬墙熊猫地标', '成都太古里古今街区', '大慈寺禅茶盖碗茶'),
                food_highlight_en='Gaiwan jasmine tea at Daci Temple + brown-sugar rice cakes & Dan Dan noodles (mild or spicy)',
                food_highlight_zh='大慈寺竹椅盖碗茶 + 红糖糍粑与担担面小吃拼盘（可选微辣/不辣）',
            ),
            MicroRoutePlan(
                tier_hours=7.0,
                min_net_window_mins=420,
                title_en="Taikoo Li + People's Park Teahouse + Kuanzhai Alley",
                title_zh='太古里 + 人民公园鹤鸣茶社 + 宽窄巷子深度线',
                corridor_en="TFU -> Line 18 Express -> Line 1/2 -> Chunxi Rd -> People's Park -> Kuanzhai Alley",
                corridor_zh='天府机场 -> 18号线快车 -> 太古里 -> 人民公园 -> 宽窄巷子',
                max_radius_from_express_mins=15,
                stops_en=('Taikoo Li & Daci Temple', "People's Park Heming Bamboo Teahouse", 'Kuanzhai Alley Heritage Lanes'),
                stops_zh=('太古里与大慈寺', '人民公园百年鹤鸣茶社', '宽窄巷子青砖院落'),
                food_highlight_en='Heming Teahouse Gaiwan tea + Sichuan hotpot or non-spicy Kung Pao Chicken',
                food_highlight_zh='鹤鸣茶社盖碗茶 + 成都特色川菜或微辣火锅',
            ),
        ),
        airside_options=(
            AirsideOption(
                category='lounge',
                name_en='TFU T1 International Premium Lounge (Showers & Sichuan Noodles)',
                name_zh='天府机场T1国际出发贵宾厅（淋浴+担担面）',
                location='T1 Intl Airside 3F',
                detail_en='Freshly prepared Sichuan noodles, hot showers and quiet lounge seating.',
                detail_zh='提供现煮川味担担面、独立淋浴间与静音休息区。',
                price_anchor='RMB 200–320 / 3h (or DragonPass / Priority Pass)',
                seller_name='TFU Airport Lounge Operator / DragonPass',
            ),
            AirsideOption(
                category='rest',
                name_en='TFU GTC Airport Transit Hotel (Hourly Rooms)',
                name_zh='天府机场GTC航站楼中转钟点酒店',
                location='GTC Central Hub (5 min walk from T1/T2)',
                detail_en='Day-use quiet hotel rooms directly linked to T1 and T2 via indoor walkway.',
                detail_zh='室内连廊直连T1/T2，提供4小时日间钟点房。',
                price_anchor='RMB 280–520 / 4h',
                seller_name='TFU Airport Hotel Operator',
            ),
            AirsideOption(
                category='dining',
                name_en='TFU T1 Airside Sichuan Snacks & Panda Courtyard',
                name_zh='天府T1候机区川味小吃与熊猫主题庭院',
                location='T1 Intl Central Concourse',
                detail_en='Enjoy Sichuan dumplings, tea and panda photo garden right inside the terminal.',
                detail_zh='隔离区内打卡熊猫庭院与地道钟水饺、冰粉、盖碗茶。',
                price_anchor='RMB 45–100 / meal',
                seller_name='TFU Terminal Restaurants',
            ),
        ),
    ),
    'HKG': LayoverHubSpec(
        code='HKG',
        city_key='CN_810000',
        city_en='Hong Kong',
        city_zh='香港',
        airport_en='Hong Kong International Airport',
        airport_zh='香港国际机场',
        is_mainland_cn=False,
        default_terminal='T1',
        terminals=('T1',),
        driver_card_main_zh={
            'T1': '香港国际机场一号客运大楼（离境大堂）',
        },
        driver_card_address_zh={
            'T1': '香港大屿山赤鱲角香港国际机场一号客运大楼（七层离境大堂）',
        },
        terminal_transit_note_en={
            'T1': 'Step straight from T1 Arrivals Hall onto Airport Express (24 min to Hong Kong Station). Governed by independent HKSAR immigration rules.',
        },
        terminal_transit_note_zh={
            'T1': '一号客运大楼接机大堂直连机场快线（24分钟直达香港站）。香港适用特区独立出入境政策。',
        },
        express_name_en='Hong Kong Airport Express -> Kowloon / Hong Kong Station',
        express_name_zh='香港机场快线 -> 九龙站 / 香港站',
        default_live_transfer_mins=28,
        last_express_to_airport='00:48 (Hong Kong Station -> HKG Airport Express)',
        express_fare_anchor='HK$110 same-day return / single (Octopus / contactless card)',
        express_operator='MTR Corporation (Airport Express)',
        luggage_spots=(
            LuggageStorageSpot(
                terminal='T1',
                location_en='T1 L5 Arrivals Hall A Left Baggage Counter',
                location_zh='一号客运大楼五层接机大堂A区行李寄存处',
                hours='05:30–01:30',
                price_anchor='HK$14 / hour or HK$165 / day per bag',
                qr_locker_supported=False,
                qr_note_en='Staffed counter at T1 L5 Hall A accepts Octopus, credit cards, AlipayHK and cash.',
                qr_note_zh='一号客运大楼五层A区人工柜台支持八达通、信用卡、支付宝及港币现金。',
            ),
        ),
        micro_routes=(
            MicroRoutePlan(
                tier_hours=2.5,
                min_net_window_mins=210,
                title_en='West Kowloon Harbour & Dim Sum Sprint (22 min Rail)',
                title_zh='西九龙维港海滨与港式点心闪电线',
                corridor_en='HKG Airport Express -> Kowloon Station (22 min direct)',
                corridor_zh='香港机场快线 -> 九龙站（22分钟直达）',
                max_radius_from_express_mins=10,
                stops_en=('West Kowloon Waterfront Promenade', 'M+ Exterior Harbour Views', 'Elements Mall Dim Sum'),
                stops_zh=('西九文化区海滨长廊', '维多利亚港观景台', '圆方商场港式点心'),
                food_highlight_en='Char Siu Bao, Wonton Noodles & iced lemon tea at Kowloon Station',
                food_highlight_zh='九龙站直连叉烧包、竹升云吞面与冻柠茶',
            ),
            MicroRoutePlan(
                tier_hours=4.5,
                min_net_window_mins=270,
                title_en='Central + Star Ferry + Victoria Harbour Classic',
                title_zh='中环 + 天星小轮 + 尖沙咀维港经典线',
                corridor_en='HKG Airport Express -> Hong Kong Station (24 min) -> Central Pier',
                corridor_zh='香港机场快线 -> 香港站（24分钟）-> 中环码头与天星小轮',
                max_radius_from_express_mins=15,
                stops_en=('Central IFC & Harbour Pier', 'Star Ferry Across Victoria Harbour', 'Tsim Sha Tsui Avenue of Stars'),
                stops_zh=('中环海滨与天星码头', '百年天星小轮横渡维港', '尖沙咀星光大道'),
                food_highlight_en='Famous Central roast goose or Michelin-listed dim sum near Hong Kong Station',
                food_highlight_zh='中环烧鹅饭或香港站旁人气港式点心',
            ),
            MicroRoutePlan(
                tier_hours=7.0,
                min_net_window_mins=420,
                title_en='Central + Victoria Peak + Star Ferry Grand Layover',
                title_zh='中环 + 太平山顶 + 天星小轮深度线',
                corridor_en='HKG Airport Express -> Hong Kong Station -> Peak Tram -> Star Ferry',
                corridor_zh='香港机场快线 -> 香港站 -> 山顶缆车 -> 天星小轮',
                max_radius_from_express_mins=15,
                stops_en=('Central Mid-Levels Escalator & Egg Tarts', 'Victoria Peak Panorama', 'Star Ferry & Harbour Sunset'),
                stops_zh=('中环半山扶梯与蛋挞', '太平山顶俯瞰维港全景', '天星小轮维港日落'),
                food_highlight_en='Flaky egg tarts, charcoal roast goose & classic HK milk tea',
                food_highlight_zh='中环酥皮蛋挞、炭火烧鹅与丝袜奶茶',
            ),
        ),
        airside_options=(
            AirsideOption(
                category='lounge',
                name_en='Plaza Premium Lounge & Plaza Premium First (T1 Gates 1 / 35 / 60)',
                name_zh='香港机场环亚贵宾室（一号客运大楼1/35/60号闸口）',
                location='T1 Airside Near Gates 1, 35 & 60',
                detail_en='24h access near Gate 1 with signature fish-ball noodles and hot shower suites.',
                detail_zh='1号闸口24小时营业，含招牌鱼蛋粉与独立淋浴间。',
                price_anchor='HK$640 / 3h (or Priority Pass / DragonPass)',
                seller_name='Plaza Premium Lounge',
            ),
            AirsideOption(
                category='rest',
                name_en='Refreshhh by Aerotel (HKG T1 Airside Rest & Showers)',
                name_zh='香港机场遨途Refreshhh隔离区休息与淋浴',
                location='T1 Level 6 Near Gate 35',
                detail_en='Private hourly shower suites and quiet nap rooms right inside transit airside.',
                detail_zh='隔离区内独立钟点休息房与淋浴间，无需入境。',
                price_anchor='HK$250–680 / 1–3h',
                seller_name='Aerotel / Plaza Premium Group',
            ),
            AirsideOption(
                category='dining',
                name_en='HKG T1 Airside Roast Goose & Dim Sum Food Court',
                name_zh='一号客运大楼候机区港式烧鹅与点心食街',
                location='T1 Level 7 East Hall Food Court',
                detail_en='Roast goose, wonton noodles, milk tea and contactless Visa/Mastercard/Octopus.',
                detail_zh='支持国际信用卡与八达通，现切烧鹅与云吞面随到随吃。',
                price_anchor='HK$85–180 / meal',
                seller_name='HKG Terminal Restaurants',
            ),
        ),
    ),
}

SUPPORTED_HUB_CODES: tuple[str, ...] = tuple(HUBS.keys())


def _normalize_dt(dt: datetime, field_name: str) -> datetime:
    if not isinstance(dt, datetime) or dt.tzinfo is None or dt.utcoffset() is None:
        raise ValueError(f'{field_name} must be a timezone-aware datetime')
    return dt.astimezone(BEIJING)


def _select_micro_route(hub: LayoverHubSpec, net_city_window_mins: int) -> MicroRoutePlan | None:
    if net_city_window_mins < MIN_NET_CITY_WINDOW_MINS:
        return None
    eligible = [r for r in hub.micro_routes if net_city_window_mins >= r.min_net_window_mins]
    if not eligible:
        return hub.micro_routes[0]
    return max(eligible, key=lambda r: r.tier_hours)


def _build_unbundled_items(
    hub: LayoverHubSpec,
    can_enter_city: bool,
    *,
    include_esim_item: bool = True,
) -> list[dict[str, Any]]:
    """Build ADR-0018 §4.3 compliant separate-seller physical/third-party estimates (L0 free tool, never bundled)."""
    items: list[UnbundledServiceItem] = []
    if can_enter_city:
        items.append(
            UnbundledServiceItem(
                item_id='airport_express_public',
                category='public_transit',
                title_en=hub.express_name_en,
                title_zh=hub.express_name_zh,
                seller_name=hub.express_operator,
                price_anchor=hub.express_fare_anchor,
                terms_en='Paid directly to the public rail/metro operator at station gates or via official transport QR.',
                terms_zh='直接在轨道交通站点或官方乘车码向运营商独立购票。',
            )
        )
        items.append(
            UnbundledServiceItem(
                item_id='airport_luggage_storage',
                category='luggage_storage',
                title_en=f'{hub.code} Airport Left-Luggage Counter / Smart Locker',
                title_zh=f'{hub.code} 机场官方行李寄存柜台 / 智能柜',
                seller_name=f'{hub.airport_en} Baggage Service',
                price_anchor=hub.luggage_spots[0].price_anchor,
                terms_en='Paid directly at airport baggage counter or smart locker; subject to terminal operating hours.',
                terms_zh='于机场寄存点现场独立计费，以航站楼当日公示收费与营业时间为准。',
            )
        )
        if include_esim_item:
            items.append(
                UnbundledServiceItem(
                    item_id='esim_24h_short',
                    category='connectivity',
                    title_en='24h Transit Short-Pack eSIM (1–3 GB Data)',
                    title_zh='24小时过境短包 eSIM（1–3GB 数据流量）',
                    seller_name='Licensed eSIM Carrier Partner (HK Entity)',
                    price_anchor='USD 2.99–4.99 (estimate)',
                    terms_en='Sold separately under carrier terms; verify unlocked non-CH/A eSIM hardware before purchase.',
                    terms_zh='由持牌通信伙伴独立售卖；购买前请确认手机无锁且非国行双卡无eSIM机型。',
                )
            )
        items.append(
            UnbundledServiceItem(
                item_id='private_transfer_optional',
                category='private_transfer',
                title_en='Optional Private Airport Transfer / 4–6h Chauffeur',
                title_zh='可选独立接送机 / 4-6小时专车直连',
                seller_name='Independent Transfer Partner (Mozio / Klook / Trip.com)',
                price_anchor='USD 75–160 (estimate, 2–4 travelers)',
                terms_en='Contracted and refunded solely under the external transfer supplier terms.',
                terms_zh='由第三方持牌接送机供应商独立履约、收款与退改。',
            )
        )
    else:
        items.extend((
            UnbundledServiceItem(
                item_id='airside_lounge_optional',
                category='airside_lounge',
                title_en=hub.airside_options[0].name_en,
                title_zh=hub.airside_options[0].name_zh,
                seller_name=hub.airside_options[0].seller_name,
                price_anchor=hub.airside_options[0].price_anchor,
                terms_en='Direct walk-in or lounge membership entry under the lounge operator terms.',
                terms_zh='按贵宾厅运营商或龙腾/PP权益规则现场独立使用。',
            ),
            UnbundledServiceItem(
                item_id='airside_rest_optional',
                category='airside_rest',
                title_en=hub.airside_options[1].name_en,
                title_zh=hub.airside_options[1].name_zh,
                seller_name=hub.airside_options[1].seller_name,
                price_anchor=hub.airside_options[1].price_anchor,
                terms_en='Billed directly by the airport rest-pod or transit-hotel operator.',
                terms_zh='由机场睡眠舱或中转酒店独立计价与退改。',
            ),
        ))
    return [item.to_dict() for item in items]


def evaluate_layover_flash(
    *,
    hub_code: str,
    arrival_at: datetime,
    next_departure_at: datetime,
    arrival_delay_mins: int = 0,
    live_transfer_mins: int | None = None,
    bags_checked_through: bool = True,
    uses_luggage_storage: bool = True,
    terminal: str | None = None,
    is_roundtrip_a_cn_a: bool = False,
    origin_region: str | None = None,
    onward_region: str | None = None,
    nationality: str | None = None,
    rules: Mapping[str, Any] | None = None,
    today: date | None = None,
    intl_checkin_security_buffer_mins: int = DEFAULT_INTL_CHECKIN_SECURITY_BUFFER_MINS,
    luggage_pickup_mins: int | None = None,
    include_esim_item: bool = True,
) -> dict[str, Any]:
    """Evaluate a 6–24h international layover and return a deterministic, zero-PII Transit Flash plan."""
    norm_hub = (hub_code or '').strip().upper()
    if norm_hub not in HUBS:
        raise ValueError(f'unsupported layover hub: {hub_code!r}; supported: {SUPPORTED_HUB_CODES}')
    hub = HUBS[norm_hub]

    arr = _normalize_dt(arrival_at, 'arrival_at')
    dep = _normalize_dt(next_departure_at, 'next_departure_at')
    if dep <= arr:
        raise ValueError('next_departure_at must be strictly later than arrival_at')

    if type(arrival_delay_mins) is not int or not (MIN_ARRIVAL_DELAY_MINS <= arrival_delay_mins <= MAX_ARRIVAL_DELAY_MINS):
        raise ValueError(f'arrival_delay_mins must be an integer in [{MIN_ARRIVAL_DELAY_MINS}, {MAX_ARRIVAL_DELAY_MINS}]')
    if type(intl_checkin_security_buffer_mins) is not int or intl_checkin_security_buffer_mins < 0:
        raise ValueError('intl_checkin_security_buffer_mins must be a non-negative integer')

    transfer_mins = hub.default_live_transfer_mins if live_transfer_mins is None else live_transfer_mins
    if type(transfer_mins) is not int or not (MIN_LIVE_TRANSFER_MINS <= transfer_mins <= MAX_LIVE_TRANSFER_MINS):
        raise ValueError(f'live_transfer_mins must be an integer in [{MIN_LIVE_TRANSFER_MINS}, {MAX_LIVE_TRANSFER_MINS}]')

    if luggage_pickup_mins is None:
        effective_luggage_pickup = DEFAULT_LUGGAGE_PICKUP_MINS if (uses_luggage_storage or not bags_checked_through) else 0
    else:
        if type(luggage_pickup_mins) is not int or luggage_pickup_mins < 0:
            raise ValueError('luggage_pickup_mins must be a non-negative integer')
        effective_luggage_pickup = luggage_pickup_mins

    resolved_terminal = (terminal or hub.default_terminal).strip()
    if resolved_terminal not in hub.terminals:
        resolved_terminal = hub.default_terminal

    effective_arr = arr + timedelta(minutes=arrival_delay_mins)
    scheduled_layover_mins = int((dep - arr).total_seconds() // 60)
    total_layover_mins = max(0, int((dep - effective_arr).total_seconds() // 60))

    # Exact integer ceiling for 1.35x congestion factor (zero IEEE-754 drift).
    buffered_return_transfer_mins = ceil_congested_transfer_mins(transfer_mins)
    total_return_deduction_mins = (
        intl_checkin_security_buffer_mins + buffered_return_transfer_mins + effective_luggage_pickup
    )
    latest_turnback = dep - timedelta(minutes=total_return_deduction_mins)
    turnback_alert_at = latest_turnback - timedelta(minutes=TURNBACK_ALERT_LEAD_MINS)
    turnback_is_feasible = latest_turnback > effective_arr

    inbound_exit_mins = INBOUND_EXIT_CHECKED_THROUGH_MINS if bags_checked_through else INBOUND_EXIT_RECLAIM_BAGS_MINS
    earliest_city_arrival = effective_arr + timedelta(minutes=inbound_exit_mins + transfer_mins)
    net_city_window_mins = max(0, int((latest_turnback - earliest_city_arrival).total_seconds() // 60))

    # Normalize origin/onward tokens (airport IATA codes & country aliases; HK/MO/TW kept distinct from CN).
    norm_origin = normalize_region_token(origin_region)
    norm_onward = normalize_region_token(onward_region)
    domestic_cn_leg = hub.is_mainland_cn and (norm_origin == 'CN' or norm_onward == 'CN')
    effective_a_cn_a = hub.is_mainland_cn and (
        bool(is_roundtrip_a_cn_a) or (bool(norm_origin) and norm_origin == norm_onward)
    )

    block_reasons: list[str] = []

    # 1. Fail-closed > 24h ceiling (Transit Flash is strictly 6–24h; >24h belongs to standard Trip planner).
    if scheduled_layover_mins > MAX_LAYOVER_MINS or total_layover_mins > MAX_LAYOVER_MINS:
        block_reasons.append('layover_exceeds_24h_use_standard_trip')

    # 2. Mainland CN 240h / 30d immigration fail-closed checks (HKG uses independent HKSAR immigration rules).
    stay_days = max(1, (dep.date() - arr.date()).days + 1)
    if not hub.is_mainland_cn:
        transit_eligibility: dict[str, Any] = {
            'checked': True,
            'jurisdiction': 'HK_SAR',
            'outcome': 'hkg_sar_independent_immigration',
            'reason': None,
            'policy_id': None,
            'stay_days': stay_days,
            'origin_region': norm_origin or None,
            'onward_region': norm_onward or None,
            'is_roundtrip_a_cn_a': False,
            'border_discretion_required': True,
            'notice_en': HKG_IMMIGRATION_NOTICE_EN,
            'notice_zh': HKG_IMMIGRATION_NOTICE_ZH,
        }
    else:
        if domestic_cn_leg:
            block_reasons.append('domestic_cn_leg_not_international_transit')
        if effective_a_cn_a:
            block_reasons.append('roundtrip_a_cn_a_ineligible_for_transit')

        norm_nat = normalize_region_token(nationality)
        effective_rules = rules if rules is not None else _default_arrival_rules()
        check_today = today if today is not None else datetime.now(BEIJING).date()

        if not norm_nat or norm_nat == 'OTHER':
            transit_eligibility = {
                'checked': False,
                'jurisdiction': 'MAINLAND_CN',
                'outcome': 'check_official',
                'reason': 'nationality_required',
                'policy_id': None,
                'stay_days': stay_days,
                'origin_region': norm_origin or None,
                'onward_region': norm_onward or None,
                'is_roundtrip_a_cn_a': effective_a_cn_a,
                'border_discretion_required': True,
            }
            block_reasons.append('nationality_not_verified_fail_closed')
        elif effective_rules is None:
            transit_eligibility = {
                'checked': False,
                'jurisdiction': 'MAINLAND_CN',
                'outcome': 'check_official',
                'reason': 'rules_unavailable',
                'policy_id': None,
                'stay_days': stay_days,
                'origin_region': norm_origin or None,
                'onward_region': norm_onward or None,
                'is_roundtrip_a_cn_a': effective_a_cn_a,
                'border_discretion_required': True,
            }
            block_reasons.append('arrival_rules_unavailable_fail_closed')
        else:
            outcome, reason, policy, _limit = vs.evaluate(
                effective_rules,
                norm_nat,
                arr.date(),
                stay_days=stay_days,
                onward=not (effective_a_cn_a or domestic_cn_leg),
                today=check_today,
            )
            transit_eligibility = {
                'checked': True,
                'jurisdiction': 'MAINLAND_CN',
                'outcome': outcome,
                'reason': reason,
                'policy_id': policy['id'] if policy else None,
                'stay_days': stay_days,
                'origin_region': norm_origin or None,
                'onward_region': norm_onward or None,
                'is_roundtrip_a_cn_a': effective_a_cn_a,
                'border_discretion_required': True,
            }
            if outcome not in (vs.VISA_FREE, vs.TRANSIT):
                suffix = f'{outcome}:{reason}' if reason else outcome
                block_reasons.append(f'visa_check_failed:{suffix}')

    # 3. Minimum 3.5h (210 min) net spendable city window redline.
    if net_city_window_mins < MIN_NET_CITY_WINDOW_MINS or not turnback_is_feasible:
        block_reasons.append('net_city_window_below_3_5h')

    can_enter_city = len(block_reasons) == 0
    recommended_route = _select_micro_route(hub, net_city_window_mins) if can_enter_city else None

    return {
        'hub_code': hub.code,
        'city_key': hub.city_key,
        'city_en': hub.city_en,
        'city_zh': hub.city_zh,
        'airport_en': hub.airport_en,
        'airport_zh': hub.airport_zh,
        'is_mainland_cn': hub.is_mainland_cn,
        'terminal': resolved_terminal,
        'terminal_transit_note_en': hub.terminal_transit_note_en[resolved_terminal],
        'terminal_transit_note_zh': hub.terminal_transit_note_zh[resolved_terminal],
        'arrival_at': arr.isoformat(),
        'effective_arrival_at': effective_arr.isoformat(),
        'next_departure_at': dep.isoformat(),
        'arrival_delay_mins': arrival_delay_mins,
        'scheduled_layover_mins': scheduled_layover_mins,
        'total_layover_mins': total_layover_mins,
        'formula_breakdown': {
            'intl_checkin_security_buffer_mins': intl_checkin_security_buffer_mins,
            'live_transfer_mins': transfer_mins,
            'congestion_multiplier': CONGESTION_NUMERATOR / CONGESTION_DENOMINATOR,
            'buffered_return_transfer_mins': buffered_return_transfer_mins,
            'luggage_pickup_mins': effective_luggage_pickup,
            'total_return_deduction_mins': total_return_deduction_mins,
            'inbound_exit_mins': inbound_exit_mins,
            'outbound_to_city_mins': transfer_mins,
        },
        'earliest_city_arrival_at': earliest_city_arrival.isoformat(),
        'latest_turnback_at': latest_turnback.isoformat() if turnback_is_feasible else None,
        'turnback_alert_at': turnback_alert_at.isoformat() if turnback_is_feasible else None,
        'turnback_is_feasible': turnback_is_feasible,
        'net_city_window_mins': net_city_window_mins,
        'min_required_city_window_mins': MIN_NET_CITY_WINDOW_MINS,
        'can_enter_city': can_enter_city,
        'decision': 'enter_city_flash' if can_enter_city else 'stay_airside_fail_closed',
        'block_reasons': block_reasons,
        'transit_eligibility': transit_eligibility,
        'recommended_route': recommended_route.to_dict() if recommended_route else None,
        'available_micro_routes': [r.to_dict() for r in hub.micro_routes],
        'luggage_storage_spots': [s.to_dict() for s in hub.luggage_spots],
        'airside_fallback_options': [o.to_dict() for o in hub.airside_options],
        'express_rail': {
            'name_en': hub.express_name_en,
            'name_zh': hub.express_name_zh,
            'last_to_airport': hub.last_express_to_airport,
            'fare_anchor': hub.express_fare_anchor,
            'operator': hub.express_operator,
        },
        'driver_card_zh': {
            'greeting': '师傅您好，请送我到：',
            'main': hub.driver_card_main_zh[resolved_terminal],
            'address': hub.driver_card_address_zh[resolved_terminal],
            'note': '我要赶国际航班，请走最快路线。',
            'closing': '谢谢！',
        },
        'unbundled_items': _build_unbundled_items(hub, can_enter_city, include_esim_item=include_esim_item),
        'unbundled_compliance': {
            'adr_reference': 'ADR-0018 §4.3',
            'free_l0_tool': True,
            'separate_sellers_only': True,
            'combined_package_price_prohibited': True,
            'note_en': ADR_0018_UNBUNDLED_NOTE_EN,
            'note_zh': ADR_0018_UNBUNDLED_NOTE_ZH,
        },
        'disclaimers': {
            'border_discretion_en': DISCLAIMER_EN if hub.is_mainland_cn else HKG_IMMIGRATION_NOTICE_EN,
            'border_discretion_zh': DISCLAIMER_ZH if hub.is_mainland_cn else HKG_IMMIGRATION_NOTICE_ZH,
        },
    }


def list_supported_hubs() -> list[dict[str, Any]]:
    """Return metadata summary for all 6 supported Transit Flash hubs."""
    return [
        {
            'code': hub.code,
            'city_key': hub.city_key,
            'city_en': hub.city_en,
            'city_zh': hub.city_zh,
            'airport_en': hub.airport_en,
            'airport_zh': hub.airport_zh,
            'is_mainland_cn': hub.is_mainland_cn,
            'terminals': list(hub.terminals),
            'default_terminal': hub.default_terminal,
            'default_live_transfer_mins': hub.default_live_transfer_mins,
            'luggage_storage_spots': [s.to_dict() for s in hub.luggage_spots],
            'micro_routes': [r.to_dict() for r in hub.micro_routes],
        }
        for hub in HUBS.values()
    ]
