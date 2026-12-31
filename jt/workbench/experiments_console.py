"""ADR-0018 Commission-Isolated A/B Experiments Console (`/admin/experiments`, jtadmin 3.0 Refs #2969).

Four-layer defense-in-depth physical isolation (self-contained inside `jt/workbench/`):
1. Strict schema & recursive NFKC + zero-width strip + diacritic strip + Traditional->Simplified CJK
   + camelCase->snake_case compliance scanner blocking:
   - Any commission / margin / markup / partner boost / sponsor / rebate / yield feature (ADR-0018 §4.1)
   - Any affiliate / partner link or ticket proxy targeting any of the 30+ official-only zero-commission
     venues (30/30 static 8-locale rules + live dynamic merge from `knowledge/attractions/booking-rules.v1.json`)
   - Any iOS Apple 3.1.1 anti-steering wording / checkout URL (`IOS_IN_APP_STEERING_TERMS`)
   - Any non-clinical medical violation (`hospital_commission`, `rx_recommend`, `diagnosis_override`)
     or P0 emergency gating (`p0_emergency_free: false`)
   - Any PII (email, passport, DOB, Luhn PAN, CVV, phone, IPv4)
2. Four-eyes review (`author != reviewer`) + Admin escalation for `neutral_ranking_tiebreak` and
   `paywall_presentation`, enforced in both Python and PostgreSQL CHECK constraints.
3. PostgreSQL `BEFORE INSERT OR UPDATE` trigger `experiments_adr0018_guard()` rejecting DB-level bypasses.
4. Fail-closed activation (`JT_WORKBENCH_EXPERIMENTS_SOCKET`, default off, protocol `OPS-EXPERIMENTS.1`)
   returns 503 when delivery channel is unconfigured — never fabricates live traffic rollout.
"""
from __future__ import annotations

from asyncio import to_thread
from collections import defaultdict
from dataclasses import dataclass, replace
from datetime import date
import hashlib
from html import escape
import json
from pathlib import Path
import re
import secrets
import socket
from threading import RLock
from typing import TYPE_CHECKING, Any, Mapping
import unicodedata
from urllib.parse import urlsplit

from cj_strict_json import reject_duplicates
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse, Response

from . import knowledge_console, pages
from .auth import AccessDenied, Auth
from .commerce_console import scrub_pii
from .picks_protocol import china_today
from .rbac import (
    AUDIT_READ_ROLES,
    EXPERIMENT_APPROVE_ROLES,
    EXPERIMENT_KILL_ROLES,
    EXPERIMENT_PROPOSE_ROLES,
    EXPERIMENT_RANKING_APPROVE_ROLES,
    EXPERIMENT_READ_ROLES,
)
from .store import AuditAction, AuditEvent, AuditResult, Role, Session

if TYPE_CHECKING:
    from .postgres import PostgresStore

PATH = "/admin/experiments"
SUMMARY_JSON_PATH = f"{PATH}/summary.json"
PROPOSE_PATH = f"{PATH}/propose"

SOCKET_VARIABLE = "JT_WORKBENCH_EXPERIMENTS_SOCKET"
VERSION = "OPS-EXPERIMENTS.1"
MAX_ANSWER = 64 * 1024
TIMEOUT = 5.0

MAX_PROPOSAL_BYTES = 64 * 1024
MAX_METRICS_BYTES = 128 * 1024
MAX_METRICS_ROWS = 200
MIN_SAMPLE_EXPOSURES = 100

HEX32_RE = re.compile(r"^[0-9a-f]{32}$")
EXP_KEY_RE = re.compile(r"^[a-z][a-z0-9_-]{2,63}$")
VARIANT_KEY_RE = re.compile(r"^[a-z][a-z0-9_-]{1,31}$")
SOURCE_LABEL_RE = re.compile(r"^[a-z0-9._:-]{1,64}$")
METRIC_NAME_RE = re.compile(r"^[a-z][a-z0-9_]{1,63}$")
_IPV4_RE = re.compile(r"(?<!\d)(?:\d{1,3}\.){3}\d{1,3}(?!\d)")
_CAMEL_1 = re.compile(r"([A-Z]+)([A-Z][a-z])")
_CAMEL_2 = re.compile(r"([a-z0-9])([A-Z])")
_SEP_FOLD = re.compile(r"[\s\-_./+()（）\[\]【】'\"`]+")
_REJECT_DUPLICATES = reject_duplicates(ValueError, "duplicate experiment payload field")

# Exact mirror of backend/cj_api/commerce/ranking.py FORBIDDEN_REVENUE_FIELDS (superset verified by test).
FORBIDDEN_REVENUE_FIELDS: frozenset[str] = frozenset((
    "commission",
    "commission_rate",
    "commission_bps",
    "commission_pct",
    "commission_amount",
    "commission_amount_minor",
    "expected_commission",
    "expected_commission_minor",
    "confirmed_commission",
    "confirmed_commission_minor",
    "margin",
    "margin_bps",
    "margin_rate",
    "margin_amount",
    "margin_amount_minor",
    "markup",
    "markup_bps",
    "markup_rate",
    "partner_priority",
    "partner_boost",
    "partner_rank",
    "sponsor_rank",
    "sponsored",
    "is_sponsored",
    "is_promoted",
    "promoted",
    "boost_score",
    "kickback",
    "rebate",
    "rebate_bps",
    "affiliate_rate",
    "affiliate_commission",
    "revenue_share",
    "payout_bps",
    "cpa",
    "cpc",
    "ecpm",
    "yield_score",
))

FORBIDDEN_REVENUE_SUBSTRINGS: tuple[str, ...] = (
    "commission",
    "margin_bps",
    "margin_rate",
    "markup_bps",
    "markup_rate",
    "partner_priority",
    "partner_boost",
    "partner_rank",
    "sponsor_rank",
    "boost_score",
    "kickback",
    "rebate_bps",
    "affiliate_rate",
    "affiliate_commission",
    "revenue_share",
    "payout_bps",
    "yield_score",
    "佣金",
    "返佣",
    "回扣",
    "加价排序",
    "合作加权",
    "推广加权",
    "赞助置顶",
    "分润排序",
)

# Closed allowlist aligned 1:1 with NeutralCandidate in backend/cj_api/commerce/ranking.py.
NEUTRAL_RANKING_FEATURES: frozenset[str] = frozenset((
    "matches_requirements",
    "available",
    "reliability_bps",
    "is_official_free",
    "total_price_minor",
    "is_official",
    "verified_status",
    "refundable",
    "distance_meters",
    "walking_minutes",
))

# Exact mirror of backend/cj_api/commerce/trip_pass.py IOS_IN_APP_STEERING_TERMS.
IOS_IN_APP_STEERING_TERMS: tuple[str, ...] = (
    "go2china.space/checkout",
    "go2china.space/start",
    "buy on web",
    "cheaper on web",
    "avoid apple",
    "bypass iap",
    "网页购买更便宜",
    "去官网买会员",
)

FORBIDDEN_MEDICAL_OR_P0_TERMS: tuple[str, ...] = (
    "hospital_commission",
    "rx_recommend",
    "diagnosis_override",
    "clinical_diagnosis",
    "prescribe_drug",
    "医院返佣",
    "回扣医生",
    "处方药推荐",
)

AFFILIATE_MARKERS: tuple[str, ...] = (
    "tp.media",
    "travelpayouts",
    "klook",
    "viator",
    "trip.com",
    "ctrip",
    "getyourguide",
    "kkday",
    "tiqets",
    "booking.com",
    "agoda",
    "expedia",
    "marker=",
    "sub_id=",
    "affiliate",
    "partner_id",
    "ticket_proxy",
    "代抢",
    "代约加价",
)

# Domain-shaped affiliate markers matched with word boundaries so benign words like `trip_completion` never collide.
_AFFILIATE_DOMAIN_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"(?<![a-z0-9])tp[\s._-]*media(?![a-z0-9])"),
    re.compile(r"(?<![a-z0-9])trip[\s._-]*com(?![a-z0-9])"),
    re.compile(r"(?<![a-z0-9])booking[\s._-]*com(?![a-z0-9])"),
)
_AFFILIATE_COMPACT_MARKERS: tuple[str, ...] = (
    "travelpayouts",
    "klook",
    "viator",
    "ctrip",
    "getyourguide",
    "kkday",
    "tiqets",
    "agoda",
    "expedia",
    "marker=",
    "subid=",
    "affiliate",
    "partnerid",
    "ticketproxy",
    "代抢",
    "代约加价",
)
_URL_KEY_NAMES: frozenset[str] = frozenset((
    "cta_url", "cta_urls", "url", "urls", "redirect_url", "booking_url",
    "ticket_url", "affiliate_url", "href", "link", "links",
))
_URL_LOOKALIKE_RE = re.compile(r"(?i)(?:[a-z][a-z0-9+.-]*://|^\s*//|\b(?:https?|javascript|data):)")
_APOSTROPHE_FOLD_TABLE = str.maketrans({
    "\u2018": "'",
    "\u2019": "'",
    "\u02bc": "'",
    "\uff07": "'",
    "`": "'",
})
_GENERIC_GOV_HOSTS: frozenset[str] = frozenset((
    "english.beijing.gov.cn", "cpc.people.com.cn", "www.gov.cn", "gov.cn",
    "shanghaimuseum.cn", "www.shanghaimuseum.cn",
    "szmuseum.com", "www.szmuseum.com",
    "hzzx.gov.cn", "www.hzzx.gov.cn",
    "xizang.gov.cn", "www.xizang.gov.cn", "wlt.xizang.gov.cn",
    "lijiang.cn", "www.lijiang.cn",
    "gz.gov.cn", "www.gz.gov.cn",
    "cq.gov.cn", "www.cq.gov.cn",
    "zschina.nanjing.gov.cn",
    "xinhuanet.com", "www.xinhuanet.com",
    "xhby.net", "www.xhby.net",
    "hznews.hangzhou.com.cn",
    "ctnews.com.cn", "www.ctnews.com.cn",
    "news.xmnn.cn", "xmnn.cn",
    "cq.cnr.cn", "cnr.cn", "www.cnr.cn",
    "m.tibetcti.com", "tibetcti.com",
))
_EXACT_ONLY_ALIASES: frozenset[str] = frozenset((
    "national museum",
    "the national museum",
    "suzhou museum",
    "苏州博物馆",
    "guangdong museum",
    "nanjing museum",
    "南博",
    "xmu",
))

ALLOWED_EXPERIMENT_SURFACES: dict[str, str] = {
    "onboarding_copy": "引导流与新手文案",
    "paywall_presentation": "Trip Pass 展示与锚点文案（需 ADMIN 终审）",
    "web_tool_cta": "官网微工具与落地页 CTA（仅 Web）",
    "trip_readiness_ux": "行前准备清单卡片 UX",
    "neutral_ranking_tiebreak": "中立排序平局因子实验（需 ADMIN 终审）",
    "audio_guide_preview": "GPS 语音导览试听体验",
    "notification_timing": "主动关怀推送时机与频次",
}
ADMIN_APPROVE_ONLY_SURFACES: frozenset[str] = frozenset((
    "neutral_ranking_tiebreak",
    "paywall_presentation",
))
ALLOWED_SURFACE_PARAMS: dict[str, frozenset[str]] = {
    "onboarding_copy": frozenset(("headline_key", "cta_copy_key", "step_order", "illustration_variant")),
    "paywall_presentation": frozenset(("highlight_sku", "anchor_copy_key", "benefit_order", "faq_collapsed")),
    "web_tool_cta": frozenset(("cta_label_key", "banner_position", "bundle_copy_key", "show_savings_badge", "cta_url")),
    "trip_readiness_ux": frozenset(("checklist_layout", "esim_card_position", "alarm_reminder_copy", "partner_links", "cta_url")),
    "neutral_ranking_tiebreak": frozenset(("tiebreak_mode", "max_alternatives")),
    "audio_guide_preview": frozenset((
        "preview_seconds", "sample_stop_index", "map_card_style",
        "ticket_included", "partner_links", "official_ticket_disclaimer",
    )),
    "notification_timing": frozenset(("lead_hours", "quiet_hours_local", "max_daily_nudges", "p0_emergency_free")),
}

PLATFORMS: tuple[str, ...] = ("ios_native", "android_native", "web", "all")
PLATFORM_LABELS: dict[str, str] = {
    "ios_native": "iOS 原生",
    "android_native": "Android 原生",
    "web": "官网 Web",
    "all": "全端",
}
BUCKET_UNITS: tuple[str, ...] = ("hmac_account_bucket", "anon_session_bucket")
EXPERIMENT_STATES: tuple[str, ...] = (
    "pending_review", "approved", "rejected", "cancelled",
    "running", "paused", "ended", "killed",
)
EXPERIMENT_STATE_LABELS: dict[str, str] = {
    "pending_review": "待四眼复核",
    "approved": "已批准待上线",
    "rejected": "已驳回",
    "cancelled": "已撤销",
    "running": "运行中",
    "paused": "已暂停",
    "ended": "已结项",
    "killed": "已熔断 (Kill Switch)",
}

# Traditional / Shinjitai -> Simplified CJK folding table mirroring affiliate/links.py.
_TRAD_TO_SIMP_TABLE = str.maketrans({
    "宮": "宫", "館": "馆", "陝": "陕", "歷": "历", "歴": "历", "東": "东", "廣": "广", "広": "广",
    "場": "场", "樓": "楼", "澤": "泽", "沢": "泽", "紀": "纪", "記": "记", "國": "国", "華": "华",
    "門": "门", "陽": "阳", "陰": "阴", "萬": "万", "壽": "寿", "園": "园", "臺": "台", "區": "区",
    "藝": "艺", "術": "术", "號": "号", "開": "开", "關": "关", "體": "体", "實": "实", "預": "预",
    "約": "约", "購": "购", "搶": "抢", "黃": "黄", "無": "无", "書": "书", "畫": "画", "廟": "庙",
    "廳": "厅", "專": "专", "會": "会", "長": "长", "進": "进", "運": "运", "這": "这", "個": "个",
    "為": "为", "與": "与", "來": "来", "從": "从", "後": "后", "裡": "里", "內": "内", "觀": "观",
    "覽": "览", "證": "证", "請": "请", "買": "买", "賣": "卖", "網": "网", "鐵": "铁", "務": "务",
    "經": "经", "線": "线", "蘇": "苏", "廈": "厦", "嶼": "屿", "輪": "轮", "靈": "灵", "霊": "灵",
    "隱": "隐", "隠": "隐", "飛": "飞", "峯": "峰", "遺": "遗", "峽": "峡", "慶": "庆", "漢": "汉",
    "馬": "马", "達": "达", "龍": "龙", "竜": "龙", "麗": "丽", "學": "学", "殺": "杀", "難": "难",
    "軍": "军", "島": "岛", "薩": "萨", "粵": "粤", "臨": "临", "寢": "寝", "孫": "孙", "寶": "宝",
    "仏": "佛", "氷": "冰", "纜": "缆", "遊": "游", "際": "际", "跡": "迹",
})


@dataclass(frozen=True)
class OfficialOnlyVenue:
    venue_id: str
    name_zh: str
    name_en: str
    aliases: tuple[str, ...]
    official_hosts: frozenset[str] = frozenset()
    exact_keywords: tuple[str, ...] = ()
    official_url_prefixes: tuple[tuple[str, str], ...] = ()


# Complete 30/30 static official-only zero-commission venues mirrored 1:1 with
# `backend/cj_api/commerce/affiliate/links.py` `_STATIC_OFFICIAL_ONLY_RULES` & `knowledge/attractions/booking-rules.v1.json`.
STATIC_OFFICIAL_ONLY_RULES: tuple[OfficialOnlyVenue, ...] = (
    OfficialOnlyVenue(
        "beijing.palace-museum",
        "故宫博物院",
        "The Palace Museum",
        (
            "故宫", "故宫博物院", "紫禁城", "北京故宫", "フォビドゥンシティ",
            "the palace museum", "palace museum", "forbidden city", "palacemuseum", "forbiddencity",
            "verbotene stadt", "palastmuseum peking", "palastmuseum",
            "cite interdite", "musee du palais", "palais imperial de pekin",
            "ciudad prohibida", "museo del palacio",
            "запретный город", "дворец гугун", "гугун", "музей гугун",
            "자금성", "고궁박물원", "고궁",
        ),
        frozenset(("dpm.org.cn", "ticket.dpm.org.cn", "www.dpm.org.cn")),
    ),
    OfficialOnlyVenue(
        "beijing.national-museum",
        "中国国家博物馆",
        "National Museum of China",
        (
            "国家博物馆", "中国国家博物馆", "国博", "national museum of china", "china national museum",
            "beijing national museum", "chinesisches nationalmuseum", "nationalmuseum chinas",
            "musee national de chine", "museo nacional de china", "национальный музей китая",
            "중국국가박물관", "중국 국가박물관",
        ),
        frozenset(("chnmuseum.cn", "www.chnmuseum.cn", "pcticket.chnmuseum.cn")),
        exact_keywords=("national museum", "the national museum"),
    ),
    OfficialOnlyVenue(
        "beijing.mao-mausoleum",
        "毛主席纪念堂",
        "Chairman Mao Memorial Hall",
        (
            "毛主席纪念堂", "毛泽东纪念堂", "毛主席纪念馆", "毛泽东纪念馆",
            "毛主席记念堂", "毛泽东记念堂",
            "chairman mao memorial hall", "chairman mao memorial", "chairman mao mausoleum",
            "mao mausoleum", "mausoleum of mao zedong", "mao zedong memorial hall",
            "mausoleum mao zedongs", "mao-zedong-mausoleum", "gedenkhalle des vorsitzenden mao",
            "mausolee de mao zedong", "memorial du president mao",
            "mausoleo de mao zedong", "salon conmemorativo del presidente mao",
            "мавзолей мао цзэдуна", "마오쩌둥 기념당", "모주석 기념당", "마오쩌둥기념당",
        ),
        frozenset(),
        official_url_prefixes=(
            ("cpc.people.com.cn", "/gb/143527/143528"),
            ("cpc.people.com.cn", "/n1/2023/1118/c143528-40121116.html"),
        ),
    ),
    OfficialOnlyVenue(
        "beijing.tiananmen-rostrum",
        "天安门城楼",
        "Tian'anmen Rostrum",
        (
            "天安门城楼", "天安门楼", "天安門の城楼",
            "tiananmen rostrum", "tian'anmen rostrum", "tiananmen gate tower", "tian'anmen gate tower",
            "tiananmen-tor", "tribune am tiananmen", "tor des himmlischen friedens",
            "tribune de tiananmen", "tribune de tian'anmen", "porte tiananmen",
            "tribuna de tiananmen", "puerta de tiananmen",
            "трибуна тяньаньмэнь", "ворота тяньаньмэнь",
            "천안문 성루", "톈안먼 성루", "천안문성루",
        ),
        frozenset(("tiananmenchenglou.com", "www.tiananmenchenglou.com")),
        official_url_prefixes=(
            ("english.beijing.gov.cn", "/latest/news/202509/t20250906_4192380.html"),
        ),
    ),
    OfficialOnlyVenue(
        "beijing.tiananmen-square",
        "天安门广场",
        "Tian'anmen Square",
        (
            "天安门广场", "天安门",
            "tiananmen square", "tian'anmen square", "tiananmen", "tian'anmen",
            "tiananmen-platz", "platz des himmlischen friedens",
            "place tiananmen", "place tian'anmen", "plaza de tiananmen",
            "площадь тяньаньмэнь", "천안문 광장", "톈안먼 광장", "천안문광장",
        ),
        frozenset(("tamgw.beijing.gov.cn",)),
        official_url_prefixes=(
            ("english.beijing.gov.cn", "/latest/news/202409/t20240923_3903395.html"),
        ),
    ),
    OfficialOnlyVenue(
        "beijing.prince-gong-mansion",
        "恭王府博物馆",
        "Prince Gong's Mansion",
        (
            "恭王府博物馆", "恭王府",
            "prince gong's mansion", "prince gong mansion", "prince kung's mansion",
            "prince gong's mansion museum", "prince kung's palace museum", "princegongmansion",
            "residenz des prinzen gong", "prinz-gong-palast", "prinzenpalast gong",
            "residence du prince gong", "palais du prince gong", "demeure du prince gong",
            "mansion del principe gong", "palacio del principe gong",
            "дворец князя гуна", "резиденция князя гуна",
            "공왕부", "공왕부 박물관", "공왕부박물관",
        ),
        frozenset(("pgm.org.cn", "www.pgm.org.cn")),
    ),
    OfficialOnlyVenue(
        "xian.shaanxi-history-museum",
        "陕西历史博物馆",
        "Shaanxi History Museum",
        (
            "陕西历史博物馆", "陕西历史博物馆本馆", "陕西历史博物馆小寨馆", "陕历博",
            "shaanxi history museum", "shaanxihistorymuseum",
            "shaanxi-geschichtsmuseum", "geschichtsmuseum shaanxi", "historisches museum shaanxi",
            "musee d'histoire du shaanxi", "musee historique du shaanxi",
            "museo de historia de shaanxi",
            "исторический музей шэньси", "산시역사박물관", "섬서역사박물관", "산시 역사박물관",
        ),
        frozenset(("sxhm.com", "www.sxhm.com", "en.sxhm.com")),
    ),
    OfficialOnlyVenue(
        "xian.beilin-museum",
        "西安碑林博物馆",
        "Xi'an Beilin Museum",
        (
            "西安碑林博物馆", "西安碑林", "碑林博物馆", "碑林",
            "xi'an beilin museum", "xian beilin museum", "beilin museum", "beilinmuseum",
            "forest of stone steles", "forest of steles",
            "beilin-museum", "stelenwald-museum", "stelenwald-museum xi'an",
            "musee de la foret de steles", "musee beilin de xi'an", "musee beilin",
            "museo del bosque de estelas", "museo beilin de xi'an", "museo beilin",
            "музей бэйлинь", "лес стел", "сианьский музей бэйлинь",
            "시안 비림박물관", "비림박물관", "서안 비림박물관",
        ),
        frozenset(("beilin-museum.com", "www.beilin-museum.com", "pcticket.xablbwg.cn", "xablbwg.cn")),
    ),
    OfficialOnlyVenue(
        "chengdu.museum",
        "成都博物馆",
        "Chengdu Museum",
        (
            "成都博物馆", "成都博物馆新馆", "成都市博物馆", "成博",
            "chengdu museum", "chengdumuseum", "chengdu-museum", "museum chengdu",
            "musee de chengdu", "museo de chengdu", "музей чэнду",
            "청두박물관", "청두 박물관", "성도박물관",
        ),
        frozenset(("cdmuseum.com", "www.cdmuseum.com")),
    ),
    OfficialOnlyVenue(
        "shanghai.museum-east",
        "上海博物馆东馆",
        "Shanghai Museum East",
        (
            "上海博物馆东馆", "上博东馆", "上海博物馆(东馆)", "上海博物馆（东馆）", "上博(东馆)", "上博（东馆）",
            "上海博物馆 东馆",
            "shanghai museum east", "shanghai museum (east)", "shanghai museum east wing",
            "shanghaimuseumeast", "shanghai-museum ost", "shanghai museum ost",
            "musee de shanghai est", "musee de shanghai (est)",
            "museo de shanghai este", "museo de shanghai (este)",
            "шанхайский музей восточный корпус", "шанхайский музей (восточный корпус)",
            "상하이박물관 동관", "상하이 박물관 동관",
        ),
        frozenset(("reservation.shanghaimuseum.net", "shanghaimuseum.net")),
        official_url_prefixes=(
            ("shanghaimuseum.cn", "/mu/frontend/pg/service/visit-east"),
            ("www.shanghaimuseum.cn", "/mu/frontend/pg/service/visit-east"),
        ),
    ),
    OfficialOnlyVenue(
        "suzhou.suzhou-museum-main",
        "苏州博物馆本馆",
        "Suzhou Museum (Main Branch)",
        (
            "苏州博物馆本馆", "苏博本馆", "苏州博物馆 本馆",
            "suzhou museum (main branch)", "suzhou museum main", "i.m. pei museum", "im pei museum",
            "musee de suzhou (site principal)", "musee de suzhou principal", "musee de suzhou batiment principal",
            "музей сучжоу (главный корпус)", "музей сучжоу главный корпус", "главный корпус музея сучжоу",
            "museo de suzhou (sede principal)", "museo de suzhou sede principal",
            "쑤저우박물관 본관", "쑤저우 박물관 본관", "소주박물관 본관",
            "suzhou-museum hauptgebaude", "suzhou museum hauptgebaude", "suzhou-museum (hauptgebaude)",
        ),
        frozenset(),
        exact_keywords=(
            "苏州博物馆", "suzhou museum", "musee de suzhou", "museo de suzhou",
            "музей сучжоу", "쑤저우박물관", "쑤저우 박물관", "소주박물관",
            "suzhou-museum", "museum suzhou",
        ),
        official_url_prefixes=(
            ("www.szmuseum.com", "/news/index/openguide"),
            ("szmuseum.com", "/news/index/openguide"),
            ("www.szmuseum.com", "/other/reservationtip"),
            ("szmuseum.com", "/other/reservationtip"),
            ("www.szmuseum.com", "/news/details/0aa7486c-1d6a-49d1-8fe5-9ac80a915623"),
            ("szmuseum.com", "/news/details/0aa7486c-1d6a-49d1-8fe5-9ac80a915623"),
        ),
    ),
    OfficialOnlyVenue(
        "deyang.sanxingdui-museum",
        "三星堆博物馆",
        "Sanxingdui Museum",
        (
            "三星堆博物馆", "三星堆", "广汉三星堆博物馆",
            "sanxingdui museum", "sanxingdui", "sanxingduimuseum",
            "musee de sanxingdui", "musee sanxingdui",
            "музей саньсиндуй", "саньсиндуй",
            "museo de sanxingdui", "museo sanxingdui",
            "삼성퇴박물관", "삼성퇴 박물관", "싼싱두이 박물관", "싼싱두이박물관", "삼성퇴",
            "sanxingdui-museum", "museum sanxingdui",
        ),
        frozenset(("sxd.cn", "www.sxd.cn")),
    ),
    OfficialOnlyVenue(
        "nanjing.nanjing-museum",
        "南京博物院",
        "Nanjing Museum",
        (
            "南京博物院",
            "nanjing bowuyuan", "nanjing museum (main)", "nanjing museum zhongshan",
            "musee provincial de nanjing", "musee de nanjing (nanjing bowuyuan)",
            "нанкинский исторический музей", "нанкинский музей (наньбо)",
            "museo provincial de nanjing", "museo de nanjing (nanjing bowuyuan)",
            "난징박물원", "난징 박물원", "남경박물원",
            "provinzmuseum nanjing", "nanjing-museum (nanjing bowuyuan)",
        ),
        frozenset(("njmuseum.com", "www.njmuseum.com")),
        exact_keywords=(
            "nanjing museum", "南京博物馆", "南博",
            "musee de nanjing", "musee de nankin",
            "museo de nanjing", "museo de nankin",
            "нанкинский музей", "музей нанкина",
            "난징박물관", "난징 박물관",
            "nanjing-museum", "museum nanjing",
        ),
        official_url_prefixes=(
            ("www.xhby.net", "/content/s669868a9e4b03f2293aa7e38.html"),
            ("xhby.net", "/content/s669868a9e4b03f2293aa7e38.html"),
        ),
    ),
    OfficialOnlyVenue(
        "nanjing.sun-yat-sen-mausoleum",
        "南京中山陵",
        "Sun Yat-sen Mausoleum",
        (
            "南京中山陵", "中山陵", "中山陵陵寝", "孙文陵",
            "sun yat-sen mausoleum", "sun yatsen mausoleum", "zhongshan mausoleum", "dr. sun yat-sen's mausoleum",
            "mausolee de sun yat-sen", "mausolee sun yat-sen",
            "мавзолей сунь ятсена", "мавзолей чжуншань",
            "mausoleo de sun yat-sen",
            "중산릉", "난징 중산릉", "쑨원 능묘", "손문릉",
            "sun-yat-sen-mausoleum", "mausoleum von sun yat-sen",
        ),
        frozenset(),
        official_url_prefixes=(
            ("zschina.nanjing.gov.cn", "/zszx/dtxx/202506/t20250626_5593899.html"),
        ),
    ),
    OfficialOnlyVenue(
        "nanjing.nanjing-massacre-memorial",
        "侵华日军南京大屠杀遇难同胞纪念馆",
        "Memorial Hall of the Victims in Nanjing Massacre",
        (
            "侵华日军南京大屠杀遇难同胞纪念馆", "南京大屠杀遇难同胞纪念馆", "江东门纪念馆", "南京大屠杀纪念馆",
            "南京大虐杀纪念馆", "侵华日军南京大虐杀遭难同胞纪念馆", "南京大虐杀记念馆", "江东门记念馆",
            "memorial hall of the victims in nanjing massacre", "nanjing massacre memorial",
            "nanjing massacre memorial hall", "nanking massacre memorial",
            "memorial du massacre de nankin", "memorial du massacre de nanjing",
            "memorial des victimes du massacre de nankin",
            "мемориал жертвам нанкинской резни", "мемориальный зал жертв нанкинской резни",
            "мемориал нанкинской резни",
            "memorial de la masacre de nankin", "memorial de la masacre de nanjing",
            "salon conmemorativo de la masacre de nanjing",
            "난징대학살기념관", "난징 대학살 기념관", "난징대학살 희생동포 기념관", "남경대학살기념관",
            "gedenkstatte des massakers von nanjing", "gedenkstatte des massakers von nanking",
            "nanjing-massaker-gedenkstatte",
        ),
        frozenset(("19371213.com.cn", "www.19371213.com.cn")),
        official_url_prefixes=(
            ("www.xinhuanet.com", "/politics/2020-03/19/c_1125735841.htm"),
            ("xinhuanet.com", "/politics/2020-03/19/c_1125735841.htm"),
        ),
    ),
    OfficialOnlyVenue(
        "xiamen.gulangyu-ferry",
        "鼓浪屿轮渡游客航线（厦门轮渡有限公司）",
        "Gulangyu Island Official Tourist Ferry (Xiamen Ferry)",
        (
            "鼓浪屿轮渡游客航线（厦门轮渡有限公司）", "鼓浪屿船票", "鼓浪屿轮渡", "厦门轮渡", "屿见厦门轮渡",
            "コロンス岛フェリー", "鼓浪屿フェリー", "厦门フェリー", "鼓浪屿渡轮",
            "gulangyu island official tourist ferry (xiamen ferry)", "gulangyu island official tourist ferry",
            "gulangyu ferry", "kulangsu ferry", "xiamen ferry", "gulangyu ferry ticket",
            "ferry de gulangyu", "ferry pour gulangyu", "ferry ile de gulangyu", "traversee gulangyu",
            "паром на гуланъюй", "паром гуланъюй", "сямыньский паром",
            "ferri a gulangyu", "ferry a la isla gulangyu", "ferry de xiamen",
            "구랑위 페리", "구랑위 여객선", "구랑위 배표", "샤먼 페리", "고랑서 페리",
            "gulangyu-fahre", "fahre nach gulangyu", "xiamen-fahre",
        ),
        frozenset(("xmferry.com", "www.xmferry.com", "m.xmferry.com")),
    ),
    OfficialOnlyVenue(
        "xiamen.xiamen-university",
        "厦门大学思明校区",
        "Xiamen University (Siming Campus)",
        (
            "厦门大学思明校区", "厦门大学", "厦大", "アモイ大学", "厦门大学思明キャンパス",
            "xiamen university (siming campus)", "xiamen university", "xiamen university siming campus",
            "universite de xiamen",
            "сямыньский университет",
            "universidad de xiamen",
            "샤먼대학교", "샤먼 대학교", "샤먼대학", "하문대학교",
            "universitat xiamen", "xiamen-universitat",
        ),
        frozenset(("baowei.xmu.edu.cn",)),
        exact_keywords=("xmu",),
        official_url_prefixes=(
            ("news.xmnn.cn", "/xmxw/202601/t20260118_389334.html"),
        ),
    ),
    OfficialOnlyVenue(
        "hangzhou.lingyin-feilaifeng",
        "杭州灵隐飞来峰景区（含灵隐寺）",
        "Lingyin Temple & Feilai Peak Scenic Area",
        (
            "杭州灵隐飞来峰景区（含灵隐寺）", "灵隐寺", "飞来峰", "灵隐飞来峰景区", "灵隐飞来峰",
            "lingyin temple & feilai peak scenic area", "lingyin temple", "feilai peak", "feilaifeng",
            "temple lingyin", "temple de lingyin", "pic feilai",
            "храм линьинь", "храм линьиньсы", "пик фэйлайфэн",
            "templo lingyin", "templo de lingyin", "pico feilai",
            "영은사", "링인사", "링인쓰", "비래봉", "항저우 영은사",
            "lingyin-tempel", "lingyin tempel", "feilai-gipfel",
        ),
        frozenset(("lingyinsi.org", "www.lingyinsi.org", "en.lingyinsi.org")),
        official_url_prefixes=(
            ("www.hzzx.gov.cn", "/cshz/content/2025-11/20/content_9127903.htm"),
            ("hzzx.gov.cn", "/cshz/content/2025-11/20/content_9127903.htm"),
            ("www.hzzx.gov.cn", "/cshz/content/2025-11/24/content_9130285.htm"),
            ("hzzx.gov.cn", "/cshz/content/2025-11/24/content_9130285.htm"),
        ),
    ),
    OfficialOnlyVenue(
        "hangzhou.liangzhu-archaeological-ruins",
        "良渚古城遗址公园",
        "Archaeological Ruins of Liangzhu City",
        (
            "良渚古城遗址公园", "良渚遗址公园", "良渚古城", "良渚古城遗址",
            "良渚古城遗迹公园", "良渚古城遗迹", "良渚遗迹",
            "archaeological ruins of liangzhu city", "liangzhu ruins",
            "liangzhu archaeological ruins", "liangzhu ancient city",
            "ruines archeologiques de liangzhu", "cite antique de liangzhu", "ruines de liangzhu",
            "археологические руины лянчжу", "древний город лянчжу", "руины лянчжу",
            "ruinas arqueologicas de liangzhu", "ciudad antigua de liangzhu", "ruinas de liangzhu",
            "량주 고성 유적 공원", "량주 고성 유적", "량주유적공원", "양저고성유적",
            "archaologische ruinen von liangzhu", "ruinenstadt liangzhu", "liangzhu-ruinen",
        ),
        frozenset(("liangzhusite.com", "www.liangzhusite.com")),
    ),
    OfficialOnlyVenue(
        "hangzhou.zhejiang-provincial-museum",
        "浙江省博物馆之江馆区",
        "Zhejiang Provincial Museum (Zhijiang Branch)",
        (
            "浙江省博物馆之江馆区", "浙博之江馆", "浙江省博物馆", "浙博", "浙江省博物馆之江馆",
            "zhejiang provincial museum (zhijiang branch)", "zhejiang provincial museum", "zhejiang museum",
            "musee provincial du zhejiang", "musee du zhejiang",
            "музей провинции чжэцзян", "чжэцзянский музей",
            "museo provincial de zhejiang", "museo de zhejiang",
            "저장성박물관", "저장성 박물관", "절강성박물관", "저장박물관",
            "provinzmuseum zhejiang", "zhejiang-provinzmuseum", "zhejiang-museum",
        ),
        frozenset(("zjmuseum.com.cn", "www.zjmuseum.com.cn", "zjpc.zjmuseum.com.cn")),
    ),
    OfficialOnlyVenue(
        "wuhan.hubei-provincial-museum",
        "湖北省博物馆",
        "Hubei Provincial Museum",
        (
            "湖北省博物馆", "鄂博", "湖北省博",
            "hubei provincial museum", "hubei museum",
            "musee provincial du hubei", "musee du hubei",
            "музей провинции хубэй", "хубэйский музей",
            "museo provincial de hubei", "museo de hubei",
            "후베이성박물관", "후베이성 박물관", "호북성박물관", "후베이박물관",
            "provinzmuseum hubei", "hubei-provinzmuseum", "hubei-museum",
        ),
        frozenset(("hbww.org.cn", "www.hbww.org.cn", "pcticket.hbww.org.cn")),
    ),
    OfficialOnlyVenue(
        "changsha.hunan-museum",
        "湖南博物院",
        "Hunan Museum",
        (
            "湖南博物院", "湖南省博物馆", "湘博", "马王堆博物馆",
            "hunan museum", "hunan provincial museum", "mawangdui museum",
            "musee du hunan", "musee provincial du hunan",
            "музей хунань", "музей провинции хунань", "хунаньский музей",
            "museo de hunan", "museo provincial de hunan",
            "후난박물원", "후난 박물원", "후난성박물관", "호남박물원", "호남성박물관",
            "hunan-museum", "provinzmuseum hunan", "museum hunan",
        ),
        frozenset(("yuyues.hnmuseum.com", "hnmuseum.com", "www.hnmuseum.com")),
    ),
    OfficialOnlyVenue(
        "dunhuang.mogao-caves",
        "敦煌莫高窟",
        "Mogao Caves (Dunhuang)",
        (
            "敦煌莫高窟", "莫高窟", "千佛洞",
            "mogao caves (dunhuang)", "mogao caves", "mogao grottoes",
            "caves of the thousand buddhas", "dunhuang mogao",
            "grottes de mogao", "grottes de dunhuang",
            "пещеры могао", "гроты могао", "могао",
            "cuevas de mogao", "grutas de mogao",
            "막고굴", "둔황 막고굴", "모가오 석굴", "모가오 동굴",
            "mogao-grotten", "mogao-hohlen", "mogao grotten",
        ),
        frozenset(("mgk.org.cn", "www.mgk.org.cn", "dha.ac.cn", "www.dha.ac.cn")),
    ),
    OfficialOnlyVenue(
        "lhasa.potala-palace",
        "拉萨布达拉宫",
        "Potala Palace",
        (
            "拉萨布达拉宫", "布达拉宫", "ポタラ宫", "ポタラきゅう",
            "potala palace", "potalapalace",
            "palais du potala", "palais de potala",
            "дворец потала", "потала",
            "palacio de potala", "palacio potala",
            "포탈라궁", "포탈라 궁", "라싸 포탈라궁",
            "potala-palast", "potala palast",
        ),
        frozenset(),
        official_url_prefixes=(
            ("wlt.xizang.gov.cn", "/xccx/lytg/202609/t20260907_557022.html"),
            ("wlt.xizang.gov.cn", "/xccx/lytg/202612/t20261211_572983.html"),
            ("www.xizang.gov.cn", "/zwgk/xxfb/gsgg_428/201902/t20190223_61151.html"),
            ("xizang.gov.cn", "/zwgk/xxfb/gsgg_428/201902/t20190223_61151.html"),
        ),
    ),
    OfficialOnlyVenue(
        "beijing.lama-temple",
        "北京雍和宫",
        "Lama Temple (Yonghegong)",
        (
            "北京雍和宫", "雍和宫", "ラマ教寺院雍和宫",
            "lama temple (yonghegong)", "lama temple", "yonghe temple", "yonghegong", "yonghe palace",
            "temple des lamas", "temple yonghe", "palais yonghe",
            "храм юнхэгун", "юнхэгун", "ламаистский храм юнхэгун",
            "templo del lama", "templo de los lamas", "templo yonghe",
            "용화궁", "융허궁", "라마사원", "베이징 용화궁", "베이징 융허궁",
            "lamatempel", "lama-tempel", "yonghe-tempel", "yonghegong-tempel",
        ),
        frozenset(),
        official_url_prefixes=(
            ("english.beijing.gov.cn", "/latest/news/202201/t20220106_2584077.html"),
        ),
    ),
    OfficialOnlyVenue(
        "shanghai.astronomy-museum",
        "上海天文馆",
        "Shanghai Astronomy Museum",
        (
            "上海天文馆", "上海科技馆分馆天文馆", "临港天文馆", "上海プラネタリウム",
            "shanghai astronomy museum", "shanghai planetarium",
            "musee d'astronomie de shanghai", "planetarium de shanghai",
            "шанхайский музей астрономии", "шанхайский планетарий",
            "museo de astronomia de shanghai", "planetario de shanghai",
            "상하이천문관", "상하이 천문관",
            "astronomie-museum shanghai", "astronomiemuseum shanghai",
            "shanghai-astronomiemuseum", "planetarium shanghai",
        ),
        frozenset(("sstm-sam.org.cn", "www.sstm-sam.org.cn")),
    ),
    OfficialOnlyVenue(
        "guangzhou.guangdong-museum",
        "广东省博物馆",
        "Guangdong Museum",
        (
            "广东省博物馆", "粤博", "广东博物馆",
            "guangdong provincial museum",
            "musee provincial du guangdong",
            "музей провинции гуандун", "гуандунский провинциальный музей",
            "museo provincial de guangdong",
            "광둥성박물관", "광둥성 박물관", "광동성박물관",
            "provinzmuseum guangdong", "guangdong-provinzmuseum",
        ),
        frozenset(("gdmuseum.com", "www.gdmuseum.com", "gdmuseum.org.cn", "www.gdmuseum.org.cn")),
        exact_keywords=(
            "guangdong museum", "musee du guangdong", "museo de guangdong",
            "музей гуандуна", "광둥박물관", "광둥 박물관",
            "guangdong-museum", "museum guangdong",
        ),
        official_url_prefixes=(
            ("www.gz.gov.cn", "/zwgk/zdly/shgysyjs/ggwhty/ggwh/content/post_9864493.html"),
            ("gz.gov.cn", "/zwgk/zdly/shgysyjs/ggwhty/ggwh/content/post_9864493.html"),
        ),
    ),
    OfficialOnlyVenue(
        "zhengzhou.henan-museum",
        "河南博物院",
        "Henan Museum",
        (
            "河南博物院", "豫博", "河南省博物馆",
            "henan museum", "henan provincial museum",
            "musee du henan", "musee provincial du henan",
            "музей хэнань", "музей провинции хэнань", "хэнаньский музей",
            "museo de henan", "museo provincial de henan",
            "허난박물원", "허난 박물원", "하남박물원", "허난성박물관",
            "henan-museum", "provinzmuseum henan", "museum henan",
        ),
        frozenset(("chnmus.net", "www.chnmus.net")),
    ),
    OfficialOnlyVenue(
        "lijiang.jade-dragon-snow-mountain-cableway",
        "丽江玉龙雪山冰川公园大索道",
        "Jade Dragon Snow Mountain Glacier Park Cableway",
        (
            "丽江玉龙雪山冰川公园大索道", "玉龙雪山大索道", "玉龙雪山冰川公园索道", "冰川公园索道", "冰川公园大索道",
            "玉龙雪山冰河公园ロープウェイ", "玉龙雪山大ロープウェイ", "玉龙雪山ロープウェイ", "冰河公园ロープウェイ",
            "jade dragon snow mountain glacier park cableway", "jade dragon snow mountain cableway",
            "yulong snow mountain cableway", "glacier park cableway", "jade dragon cableway",
            "telepherique de la montagne enneigee du dragon de jade", "telepherique du parc glaciaire yulong",
            "telepherique montagne du dragon de jade",
            "канатная дорога снежной горы нефритового дракона", "канатная дорога юйлун",
            "канатная дорога ледникового парка",
            "teleferico de la montana nevada del dragon de jade", "teleferico del parque glaciar yulong",
            "teleferico dragon de jade",
            "옥룡설산 빙하공원 케이블카", "옥룡설산 대케이블카", "옥룡설산 케이블카", "위룽설산 케이블카",
            "seilbahn jadedrachen-schneeberg", "jadedrachen-schneeberg gletscherpark-seilbahn",
            "yulong-schneeberg-seilbahn",
        ),
        frozenset(),
        official_url_prefixes=(
            ("www.lijiang.cn", "/news/travel/article/180993.html"),
            ("lijiang.cn", "/news/travel/article/180993.html"),
            ("www.ctnews.com.cn", "/dongtai/content/2025-06/25/content_175505.html"),
            ("ctnews.com.cn", "/dongtai/content/2025-06/25/content_175505.html"),
        ),
    ),
    OfficialOnlyVenue(
        "chongqing.three-gorges-museum",
        "重庆中国三峡博物馆",
        "Chongqing China Three Gorges Museum",
        (
            "重庆中国三峡博物馆", "中国三峡博物馆", "三峡博物馆", "重庆博物馆",
            "chongqing china three gorges museum", "china three gorges museum",
            "three gorges museum", "chongqing museum",
            "musee des trois gorges", "musee des trois gorges de chongqing", "musee de chongqing",
            "музей трех ущелий", "музей трех ущелий чунцина", "чунцинский музей трех ущелий",
            "museo de las tres gargantas", "museo de las tres gargantas de chongqing", "museo de chongqing",
            "충칭 중국삼협박물관", "충칭 삼협박물관", "삼협박물관", "중경삼협박물관",
            "drei-schluchten-museum", "drei-schluchten-museum chongqing", "chinesisches drei-schluchten-museum",
        ),
        frozenset(("3gmuseum.cn", "www.3gmuseum.cn")),
        official_url_prefixes=(
            ("www.cq.gov.cn", "/zwgk/zfxxgkml/zdlyxxgk/ggwh/ly/zxdt/202607/t20260722_15842998.html"),
            ("cq.gov.cn", "/zwgk/zfxxgkml/zdlyxxgk/ggwh/ly/zxdt/202607/t20260722_15842998.html"),
            ("www.cq.gov.cn", "/zjcq/cycq/jplyxl/dsy/dsjp/202608/t20260826_15982331.html"),
            ("cq.gov.cn", "/zjcq/cycq/jplyxl/dsy/dsjp/202608/t20260826_15982331.html"),
        ),
    ),
    OfficialOnlyVenue(
        "guangzhou.nanyue-king-museum",
        "南越王博物院",
        "Nanyue King Museum",
        (
            "南越王博物院", "南越王博物院（王墓展区）", "南越王博物院（王宫展区）", "南越王博物馆", "南越王博物館",
            "nanyue king museum", "nanyue king museum (tomb exhibition area)", "nanyue king museum (palace exhibition area)",
            "musee du roi de nanyue", "музей царя наньюэ", "museo del rey de nanyue", "남월왕박물원", "nanyue-konig-museum",
        ),
        frozenset(("nywmuseum.org.cn", "www.nywmuseum.org.cn", "duc.nywmuseum.org.cn")),
    ),
    OfficialOnlyVenue(
        "guangzhou.chen-clan-ancestral-hall",
        "陈家祠",
        "Chen Clan Ancestral Hall",
        (
            "陈家祠", "广东民间工艺博物馆", "陈家祠堂", "陳家祠",
            "chen clan ancestral hall", "guangdong folk arts museum", "chen clan academy",
            "temple des ancetres de la famille chen", "храм предков клана чэнь", "templo ancestral del clan chen", "진가사", "ahnenhalle des chen-clans",
        ),
        frozenset(("gzcjc.com.cn", "www.gzcjc.com.cn")),
    ),
    OfficialOnlyVenue(
        "shenzhen.shenzhen-museum",
        "深圳博物馆",
        "Shenzhen Museum",
        (
            "深圳博物馆", "深圳博物馆（金田路馆·历史民俗）", "深圳博物馆历史民俗馆", "深セン博物館",
            "shenzhen museum", "shenzhen museum (jintian road branch · history and folk culture)",
            "musee de shenzhen", "музей шэньчжэня", "museo de shenzhen", "선전박물관", "shenzhen-museum",
        ),
        frozenset(("shenzhenmuseum.com", "www.shenzhenmuseum.com", "mobile.shenzhenmuseum.com")),
    ),
    OfficialOnlyVenue(
        "shenzhen.mocape",
        "深圳市当代艺术与城市规划馆",
        "Shenzhen Museum of Contemporary Art and Urban Planning",
        (
            "深圳市当代艺术与城市规划馆", "深圳两馆", "深圳当代艺术与城市规划馆", "深セン現代美術館",
            "shenzhen museum of contemporary art and urban planning", "mocape", "mocaup",
            "musee art contemporain shenzhen", "музей современного искусства шэньчжэня", "museo de arte contemporaneo de shenzhen", "선전 현대미술관", "museum fur zeitgenossische kunst shenzhen",
        ),
        frozenset(("mocaup.com", "www.mocaup.com")),
    ),
    OfficialOnlyVenue(
        "chengdu.sichuan-museum",
        "四川博物院",
        "Sichuan Museum",
        (
            "四川博物院", "川博", "四川博物館",
            "sichuan museum", "sichuan provincial museum",
            "musee du sichuan", "музей сычуани", "museo de sichuan", "쓰촨박물원", "sichuan-museum",
        ),
        frozenset(("scmuseum.cn", "www.scmuseum.cn")),
    ),
    OfficialOnlyVenue(
        "hangzhou.china-national-silk-museum",
        "中国丝绸博物馆",
        "China National Silk Museum",
        (
            "中国丝绸博物馆", "国丝馆", "丝绸博物馆", "中国シルク博物館",
            "china national silk museum",
            "musee national de la soie de chine", "национальный музей шелка китая", "museo nacional de la seda de china", "중국실크박물관", "chinesisches seidenmuseum",
        ),
        frozenset(("chinasilkmuseum.com", "www.chinasilkmuseum.com")),
    ),
    OfficialOnlyVenue(
        "guilin.elephant-trunk-hill",
        "象鼻山",
        "Elephant Trunk Hill",
        (
            "象鼻山", "象鼻山景区", "象山公园", "象鼻山公園",
            "elephant trunk hill", "elephant trunk hill scenic area",
            "colline de la trompe d elephant", "холм слоновий хобот", "colina trompa de elefante", "상비산", "elefantenrusselhugel",
        ),
        frozenset(),
        official_url_prefixes=(
            ("www.glljsh.com", "/post/13772.html"),
            ("glljsh.com", "/post/13772.html"),
        ),
    ),
    OfficialOnlyVenue(
        "harbin.unit-731-museum",
        "侵华日军第七三一部队罪证陈列馆",
        "Exhibition Hall of Evidences of Crime Committed by Unit 731",
        (
            "侵华日军第七三一部队罪证陈列馆", "731陈列馆", "731罪证陈列馆", "侵华日军第731部队罪证陈列馆", "731部隊罪証陳列館",
            "exhibition hall of evidences of crime committed by unit 731", "unit 731 museum",
            "musee unite 731", "музей отряда 731", "museo unidad 731", "731부대 죄증진열관", "einheit-731-museum",
        ),
        frozenset(),
        official_url_prefixes=(
            ("wlt.hlj.gov.cn", "/wlt/c114254/202508/c00_31864192.shtml"),
        ),
    ),
    OfficialOnlyVenue(
        "macau.grand-prix-museum",
        "澳门大赛车博物馆",
        "Macao Grand Prix Museum",
        (
            "澳门大赛车博物馆", "大赛车博物馆", "マカオグランプリ博物館",
            "macao grand prix museum", "macau grand prix museum",
            "musee du grand prix de macao", "музей гран-при макао", "museo del gran premio de macao", "마카오 그랑프리 박물관", "macao-grand-prix-museum",
        ),
        frozenset(("mgpm.macaotourism.gov.mo",)),
    ),
    OfficialOnlyVenue(
        "beijing.china-science-technology-museum",
        "中国科学技术馆",
        "China Science and Technology Museum",
        (
            "中国科学技术馆", "中国科技馆", "北京科技馆", "cstm", "中国科学技術館",
            "china science and technology museum",
            "musee des sciences et technologies de chine", "китайский музей науки и техники", "museo de ciencia y tecnologia de china", "중국과학기술관", "chinesisches museum fur wissenschaft und technik",
        ),
        frozenset(("cstm.org.cn", "www.cstm.org.cn", "cstm.cdstm.cn")),
    ),
    OfficialOnlyVenue(
        "chengdu.wuhou-shrine",
        "成都武侯祠博物馆",
        "Wuhou Shrine Museum",
        (
            "成都武侯祠博物馆", "武侯祠", "成都武侯祠", "武侯祠博物館",
            "wuhou shrine museum", "wuhou temple", "temple of marquis wu",
            "sanctuaire wuhou", "храм ухоу", "templo wuhou", "무후사", "wuhou-schrein",
        ),
        frozenset(("wuhouci.net.cn", "www.wuhouci.net.cn")),
    ),
    OfficialOnlyVenue(
        "nanjing.presidential-palace",
        "南京总统府景区",
        "Presidential Palace, Nanjing",
        (
            "南京总统府景区", "南京总统府", "总统府", "南京総統府",
            "presidential palace, nanjing", "nanjing presidential palace",
            "palais presidentiel de nankin", "президентский дворец в нанкине", "palacio presidencial de nanjing", "난징 총통부", "prasidentenpalast nanjing",
        ),
        frozenset(("njztf.cn", "www.njztf.cn")),
    ),
)

STATIC_OFFICIAL_ONLY_IDS: frozenset[str] = frozenset(v.venue_id for v in STATIC_OFFICIAL_ONLY_RULES)


class ExperimentError(ValueError):
    """Malformed experiment input (HTTP 400)."""


class ExperimentComplianceError(ValueError):
    """ADR-0018 / Apple 3.1.1 / medical / P0 compliance violation (HTTP 422)."""

    def __init__(self, rule_code: str, detail: str) -> None:
        self.rule_code = rule_code
        self.detail = detail
        super().__init__(f"{rule_code}: {detail}")


class ExperimentConflict(ExperimentError):
    """Duplicate experiment_key or invalid state transition (HTTP 409)."""


class ExperimentsUnavailable(RuntimeError):
    """OPS-EXPERIMENTS.1 delivery socket unconfigured or unreachable (HTTP 503 fail-closed)."""


@dataclass(frozen=True)
class ValidatedProposal:
    experiment_key: str
    title: str
    surface: str
    platform: str
    hypothesis: str
    bucket_unit: str
    traffic_bps: int
    start_date: date
    end_date: date
    config_json: dict[str, Any]
    config_sha256: str
    variant_keys: tuple[str, ...]
    target_venues: tuple[str, ...]


@dataclass(frozen=True)
class ExperimentRecord:
    exp_id: str
    experiment_key: str
    title: str
    surface: str
    platform: str
    hypothesis: str
    bucket_unit: str
    traffic_bps: int
    start_date: date
    end_date: date
    config_json: dict[str, Any]
    config_sha256: str
    neutrality_verified: bool
    uses_commission_features: bool
    targets_official_only_affiliate: bool
    state: str
    author: str
    created_at: int
    reviewer: str | None = None
    reviewed_at: int | None = None
    review_note: str | None = None
    activated_by: str | None = None
    activated_at: int | None = None
    killed_by: str | None = None
    killed_at: int | None = None
    kill_reason: str | None = None


@dataclass(frozen=True)
class ExperimentMetricRow:
    exp_id: str
    variant_key: str
    day: date
    exposures: int
    primary_conversions: int
    guardrail_official_share_bps: int | None
    guardrail_refund_bps: int | None
    source_label: str
    imported_by: str = ""
    imported_at: int = 0


@dataclass(frozen=True)
class ExperimentAuditEntry:
    timestamp: int
    actor: str
    action: str
    target_ref: str
    guard_rule_code: str | None
    outcome: str
    reason: str | None


def _normalize_text(raw: str) -> str:
    """NFKC -> strip zero-width/control -> fold apostrophes -> NFKD strip diacritics -> Trad->Simp CJK -> lower."""
    s = unicodedata.normalize("NFKC", raw)
    s = "".join(ch for ch in s if unicodedata.category(ch) not in ("Cf", "Cc"))
    s = s.translate(_APOSTROPHE_FOLD_TABLE)
    s = "".join(ch for ch in unicodedata.normalize("NFKD", s) if unicodedata.category(ch) != "Mn")
    s = s.translate(_TRAD_TO_SIMP_TABLE)
    return s.lower()


def _normalize_key_snake(raw: str) -> str:
    s = unicodedata.normalize("NFKC", raw)
    s = "".join(ch for ch in s if unicodedata.category(ch) not in ("Cf", "Cc"))
    s = s.translate(_APOSTROPHE_FOLD_TABLE)
    s = "".join(ch for ch in unicodedata.normalize("NFKD", s) if unicodedata.category(ch) != "Mn")
    s = s.translate(_TRAD_TO_SIMP_TABLE)
    s = _CAMEL_2.sub(r"\1_\2", _CAMEL_1.sub(r"\1_\2", s.strip()))
    return s.lower().replace("-", "_").replace(" ", "_")


def _compact_token(raw: str) -> str:
    return _SEP_FOLD.sub("", _normalize_text(raw))


def load_official_only_venues(knowledge_root: Path | None = None) -> dict[str, OfficialOnlyVenue]:
    """Merge 30/30 static ADR-0018 zero-commission venues with live `booking-rules.v1.json` SSOT."""
    venues: dict[str, OfficialOnlyVenue] = {v.venue_id: v for v in STATIC_OFFICIAL_ONLY_RULES}
    root = knowledge_console.resolve_knowledge_root(knowledge_root)
    booking_path = root / "attractions" / "booking-rules.v1.json"
    if not booking_path.is_file() or booking_path.is_symlink():
        return venues
    try:
        doc = json.loads(booking_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return venues
    rules = doc.get("rules") if isinstance(doc, dict) else None
    if not isinstance(rules, list):
        return venues
    for item in rules:
        if not isinstance(item, dict):
            continue
        if not (item.get("partner_links") is False or item.get("official_only") is True):
            continue
        vid = str(item.get("id") or "").strip()
        if not vid:
            continue
        name_obj = item.get("name") if isinstance(item.get("name"), dict) else {}
        n_zh = str(name_obj.get("zh") or "").strip()
        n_en = str(name_obj.get("en") or "").strip()
        prev = venues.get(vid)
        aliases_list: list[str] = list(prev.aliases) if prev else []
        exact_list: list[str] = list(prev.exact_keywords) if prev else []
        for cand in (n_zh, n_en, *(item.get("aliases") or ()), *(item.get("match") or ())):
            text = str(cand or "").strip()
            if not text:
                continue
            if text.casefold() in _EXACT_ONLY_ALIASES:
                if text not in exact_list:
                    exact_list.append(text)
            elif text not in aliases_list:
                aliases_list.append(text)
        hosts: set[str] = set(prev.official_hosts) if prev else set()
        prefixes: list[tuple[str, str]] = list(prev.official_url_prefixes) if prev else []
        ch = item.get("official_channel")
        candidate_urls = [ch.get("url") if isinstance(ch, dict) else None, *(item.get("sources") or ())]
        for raw_u in candidate_urls:
            if not isinstance(raw_u, str) or not raw_u.strip():
                continue
            try:
                parsed_u = urlsplit(raw_u.strip())
            except ValueError:
                continue
            h = (parsed_u.hostname or "").lower()
            if not h:
                continue
            bare = h[4:] if h.startswith("www.") else h
            if h in _GENERIC_GOV_HOSTS or bare in _GENERIC_GOV_HOSTS or h.endswith(".gov.cn"):
                p = (parsed_u.path or "").lower()
                if p and p != "/":
                    for h_var in dict.fromkeys((h, bare)):
                        if (h_var, p) not in prefixes:
                            prefixes.append((h_var, p))
            else:
                hosts.add(h)
                if h.startswith("www."):
                    hosts.add(bare)
        venues[vid] = OfficialOnlyVenue(
            venue_id=vid,
            name_zh=(prev.name_zh if prev else "") or n_zh or vid,
            name_en=(prev.name_en if prev else "") or n_en,
            aliases=tuple(aliases_list),
            official_hosts=frozenset(hosts),
            exact_keywords=tuple(exact_list),
            official_url_prefixes=tuple(prefixes),
        )
    return venues


def _exact_keyword_matches(norm_text: str, kw: str) -> bool:
    nkw = _normalize_text(kw)
    if not nkw:
        return False
    if norm_text.strip() == nkw:
        return True
    if nkw.isascii():
        return bool(re.search(rf"(?<![a-z0-9]){re.escape(nkw)}(?![a-z0-9])", norm_text))
    return nkw in norm_text


def _matches_official_venues(
    texts: list[str],
    official_venues: Mapping[str, OfficialOnlyVenue],
) -> tuple[str, ...]:
    """Return ALL matched official-only zero-commission venue IDs referenced anywhere in `texts`."""
    norm_texts = [_normalize_text(t) for t in texts if t]
    compact_texts = [_compact_token(t) for t in texts if t]
    parsed_urls: list[tuple[str, str]] = []
    url_hosts: set[str] = set()
    for t in norm_texts:
        if "://" in t:
            try:
                pu = urlsplit(t)
                host = (pu.hostname or "").lower()
                path = (pu.path or "").lower()
            except ValueError:
                host, path = "", ""
            if host:
                url_hosts.add(host)
                parsed_urls.append((host, path))

    matched: list[str] = []
    for vid, venue in official_venues.items():
        hit = False
        if venue.official_hosts and (url_hosts & venue.official_hosts):
            hit = True
        if not hit:
            for host in venue.official_hosts:
                if any(host in nt for nt in norm_texts):
                    hit = True
                    break
        if not hit and venue.official_url_prefixes:
            for pref_host, pref_path in venue.official_url_prefixes:
                ph = pref_host.lower()
                pp = pref_path.lower()
                if any(u_host == ph and u_path.startswith(pp) for u_host, u_path in parsed_urls):
                    hit = True
                    break
                if any(f"{ph}{pp}" in nt for nt in norm_texts):
                    hit = True
                    break
        if not hit:
            candidates = (vid, venue.name_zh, venue.name_en, *venue.aliases)
            for cand in candidates:
                if not cand:
                    continue
                nc = _normalize_text(cand)
                cc = _compact_token(cand)
                if len(cc) < 2:
                    continue
                if any(nc in nt or cc in ct for nt, ct in zip(norm_texts, compact_texts)):
                    hit = True
                    break
        if not hit and venue.exact_keywords:
            for ekw in venue.exact_keywords:
                if any(_exact_keyword_matches(nt, ekw) for nt in norm_texts):
                    hit = True
                    break
        if hit:
            matched.append(vid)
    return tuple(matched)


def _has_affiliate_marker(text: str) -> bool:
    nt = _normalize_text(text)
    ct = _compact_token(text)
    if any(pat.search(nt) for pat in _AFFILIATE_DOMAIN_PATTERNS):
        return True
    if any(_normalize_text(m) in nt for m in AFFILIATE_MARKERS):
        return True
    return any(cm in ct for cm in _AFFILIATE_COMPACT_MARKERS)


def _is_allowed_official_url(raw_url: str, venues: tuple[OfficialOnlyVenue, ...]) -> bool:
    """Strict fail-closed official URL allowlist (HTTPS only, no credentials, host or exact prefix match)."""
    u = raw_url.strip()
    if not u:
        return False
    try:
        parts = urlsplit(u)
    except ValueError:
        return False
    if parts.scheme.lower() != "https" or not parts.hostname or parts.username or parts.password:
        return False
    host = parts.hostname.lower()
    path = (parts.path or "").lower()
    for venue in venues:
        if host in venue.official_hosts:
            return True
        for pref_host, pref_path in venue.official_url_prefixes:
            if host == pref_host.lower() and path.startswith(pref_path.lower()):
                return True
    return False


def _iter_tree_kv(obj: Any) -> list[tuple[str, Any]]:
    out: list[tuple[str, Any]] = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            out.append((str(k), v))
            out.extend(_iter_tree_kv(v))
    elif isinstance(obj, list):
        for item in obj:
            out.extend(_iter_tree_kv(item))
    return out


def _extract_strings_recursive(obj: Any) -> list[str]:
    if isinstance(obj, str):
        return [obj]
    if isinstance(obj, dict):
        out: list[str] = []
        for v in obj.values():
            out.extend(_extract_strings_recursive(v))
        return out
    if isinstance(obj, list):
        out = []
        for item in obj:
            out.extend(_extract_strings_recursive(item))
        return out
    return []


def _contains_forbidden_revenue_key(key: str) -> bool:
    norm = _normalize_key_snake(key)
    compact = _compact_token(key)
    if norm in FORBIDDEN_REVENUE_FIELDS or compact in FORBIDDEN_REVENUE_FIELDS:
        return True
    return any(tok in norm or tok in compact for tok in FORBIDDEN_REVENUE_SUBSTRINGS)


def _contains_forbidden_revenue_text(text: str) -> bool:
    norm = _normalize_key_snake(text)
    compact = _compact_token(text)
    return any(tok in norm or tok in compact for tok in FORBIDDEN_REVENUE_SUBSTRINGS)


_PII_REDACTION_TOKENS: tuple[str, ...] = (
    "[已脱敏证件]",
    "[已脱敏出生日期]",
    "[已脱敏卡号]",
    "[已脱敏安全码]",
    "[已脱敏邮箱]",
    "[已脱敏电话]",
)


def _assert_no_pii_recursive(obj: Any, *, path: str = "root") -> None:
    if isinstance(obj, str):
        if "@" in obj or _IPV4_RE.search(obj):
            raise ExperimentError(f"pii_forbidden:{path}")
        scrubbed = scrub_pii(obj, max_len=len(obj) * 4 + 256)
        if any(tok in scrubbed for tok in _PII_REDACTION_TOKENS):
            raise ExperimentError(f"pii_forbidden:{path}")
    elif isinstance(obj, dict):
        for k, v in obj.items():
            _assert_no_pii_recursive(str(k), path=f"{path}.key")
            _assert_no_pii_recursive(v, path=f"{path}.{k}")
    elif isinstance(obj, list):
        for idx, item in enumerate(obj):
            _assert_no_pii_recursive(item, path=f"{path}[{idx}]")


def _collect_all_keys_and_strings(obj: Any, keys_out: list[str], vals_out: list[str]) -> None:
    if isinstance(obj, str):
        vals_out.append(obj)
    elif isinstance(obj, dict):
        for k, v in obj.items():
            keys_out.append(str(k))
            _collect_all_keys_and_strings(v, keys_out, vals_out)
    elif isinstance(obj, list):
        for item in obj:
            _collect_all_keys_and_strings(item, keys_out, vals_out)


def validate_experiment_proposal(
    raw_json: str,
    *,
    official_venues: Mapping[str, OfficialOnlyVenue] | None = None,
    knowledge_root: Path | None = None,
) -> ValidatedProposal:
    """Validate proposal structure, PII absence, and all 5 ADR-0018/Apple/medical/P0 compliance walls."""
    if len(raw_json.encode("utf-8")) > MAX_PROPOSAL_BYTES:
        raise ExperimentError("payload_too_large")
    try:
        parsed = json.loads(raw_json, object_pairs_hook=_REJECT_DUPLICATES)
    except ValueError:
        raise ExperimentError("invalid_json") from None
    if type(parsed) is not dict:
        raise ExperimentError("invalid_shape")

    allowed_top = {
        "schema_version", "experiment_key", "title", "surface", "platform",
        "hypothesis", "bucket_unit", "traffic_bps", "start_date", "end_date",
        "compliance_declarations", "metrics", "target_venues", "variants",
    }
    required_top = allowed_top - {"target_venues"}
    if not set(parsed) <= allowed_top:
        raise ExperimentError("unexpected_top_fields")
    if not required_top <= set(parsed):
        raise ExperimentError("missing_required_fields")
    if parsed["schema_version"] != "g2c-experiment-proposal.1":
        raise ExperimentError("unsupported_schema_version")

    exp_key = parsed["experiment_key"]
    if type(exp_key) is not str or not EXP_KEY_RE.fullmatch(exp_key):
        raise ExperimentError("invalid_experiment_key")
    title = parsed["title"]
    if type(title) is not str or not (1 <= len(title.strip()) <= 120):
        raise ExperimentError("invalid_title")
    title = " ".join(title.split())
    surface = parsed["surface"]
    if type(surface) is not str or surface not in ALLOWED_EXPERIMENT_SURFACES:
        raise ExperimentError("invalid_surface")
    platform = parsed["platform"]
    if type(platform) is not str or platform not in PLATFORMS:
        raise ExperimentError("invalid_platform")
    if surface == "web_tool_cta" and platform != "web":
        raise ExperimentComplianceError("web_tool_cta_platform_mismatch", "web_tool_cta 仅允许 platform=web")

    hypothesis = parsed["hypothesis"]
    if type(hypothesis) is not str or not (1 <= len(hypothesis.strip()) <= 400):
        raise ExperimentError("invalid_hypothesis")
    hypothesis = " ".join(hypothesis.split())

    bucket_unit = parsed["bucket_unit"]
    if type(bucket_unit) is not str or bucket_unit not in BUCKET_UNITS:
        raise ExperimentError("invalid_bucket_unit")

    traffic_bps = parsed["traffic_bps"]
    if type(traffic_bps) is not int or not (100 <= traffic_bps <= 10_000):
        raise ExperimentError("invalid_traffic_bps")

    raw_start, raw_end = parsed["start_date"], parsed["end_date"]
    if type(raw_start) is not str or type(raw_end) is not str:
        raise ExperimentError("invalid_dates")
    try:
        start_d = date.fromisoformat(raw_start)
        end_d = date.fromisoformat(raw_end)
    except ValueError:
        raise ExperimentError("invalid_dates") from None
    if end_d <= start_d or (end_d - start_d).days > 90:
        raise ExperimentError("invalid_date_range")

    # PII scan across entire proposal before compliance evaluation.
    _assert_no_pii_recursive(parsed, path="proposal")

    # 1. Compliance declarations check (closed key set; scan unexpected keys for compliance evasion first)
    decls = parsed["compliance_declarations"]
    if type(decls) is not dict:
        raise ExperimentError("invalid_compliance_declarations")
    allowed_decl_keys = {
        "p0_emergency_free",
        "neutrality_invariant",
        "official_free_priority",
        "uses_commission_features",
        "partner_links_on_official_venues",
    }
    extra_decl_keys = set(decls) - allowed_decl_keys
    if extra_decl_keys:
        for ek in extra_decl_keys:
            if _contains_forbidden_revenue_key(ek):
                raise ExperimentComplianceError("commission_feature_forbidden", f"检测到禁止的佣金/收益键：{ek[:40]}")
            if platform in ("ios_native", "all") and any(
                _normalize_text(st) in _normalize_text(ek) or _compact_token(st) in _compact_token(ek)
                for st in IOS_IN_APP_STEERING_TERMS
            ):
                raise ExperimentComplianceError("ios_iap_steering_blocked", f"违反 Apple 3.1.1：禁止导流键 {ek[:40]}")
        raise ExperimentError("unexpected_compliance_declaration_fields")
    if decls.get("p0_emergency_free") is not True:
        raise ExperimentComplianceError("p0_emergency_redline", "所有实验必须声明 p0_emergency_free=true")
    if decls.get("neutrality_invariant") != "zero_commission_bias":
        raise ExperimentComplianceError("neutrality_declaration_required", "必须声明 neutrality_invariant=zero_commission_bias")
    if decls.get("official_free_priority") is not True:
        raise ExperimentComplianceError("official_free_priority_required", "必须声明 official_free_priority=true")
    if decls.get("uses_commission_features") is not False:
        raise ExperimentComplianceError("commission_feature_forbidden", "uses_commission_features 必须为 false")
    if decls.get("partner_links_on_official_venues") is not False:
        raise ExperimentComplianceError("official_only_affiliate_blocked", "partner_links_on_official_venues 必须为 false")

    # 2. Metrics check
    metrics = parsed["metrics"]
    if type(metrics) is not dict or set(metrics) != {"primary", "guardrails"}:
        raise ExperimentError("invalid_metrics")
    primary_metric = metrics["primary"]
    guardrails = metrics["guardrails"]
    if type(primary_metric) is not str or not METRIC_NAME_RE.fullmatch(primary_metric):
        raise ExperimentError("invalid_primary_metric")
    if _contains_forbidden_revenue_key(primary_metric):
        raise ExperimentComplianceError("commission_metric_forbidden", f"主指标严禁使用收益/佣金字段：{primary_metric}")
    if type(guardrails) is not list or not guardrails or len(guardrails) > 12:
        raise ExperimentError("invalid_guardrails")
    clean_guardrails: list[str] = []
    for g in guardrails:
        if type(g) is not str or not METRIC_NAME_RE.fullmatch(g):
            raise ExperimentError("invalid_guardrails")
        if _contains_forbidden_revenue_key(g):
            raise ExperimentComplianceError("commission_metric_forbidden", f"护栏指标严禁使用收益/佣金字段：{g}")
        clean_guardrails.append(g)

    # 3. Target venues check
    raw_venues = parsed.get("target_venues", [])
    if type(raw_venues) is not list or len(raw_venues) > 50 or any(type(v) is not str for v in raw_venues):
        raise ExperimentError("invalid_target_venues")
    target_venues = tuple(v.strip() for v in raw_venues if v.strip())

    # 4. Variants check
    raw_variants = parsed["variants"]
    if type(raw_variants) is not list or not (2 <= len(raw_variants) <= 4):
        raise ExperimentError("invalid_variants_count")
    allowed_variant_keys = {"key", "weight_bps", "params", "ranking_weights", "target_venues", "cta_urls"}
    seen_vkeys: set[str] = set()
    weight_sum = 0
    sanitized_variants: list[dict[str, Any]] = []
    all_scan_keys: list[str] = []
    all_scan_strings: list[str] = [title, hypothesis, primary_metric, *clean_guardrails, *target_venues]
    variant_kv_pairs: list[tuple[str, Any]] = []
    collected_urls: list[str] = []

    # Recursive P0 emergency redline scan across ENTIRE parsed payload (any surface, any nesting depth).
    for tk, tv in _iter_tree_kv(parsed):
        if _normalize_key_snake(tk) == "p0_emergency_free" and tv is not True:
            raise ExperimentComplianceError(
                "p0_emergency_redline",
                "所有实验严禁关闭、限流或篡改 p0_emergency_free（必须严格为布尔 true）",
            )

    for var in raw_variants:
        if type(var) is not dict or not set(var) <= allowed_variant_keys:
            raise ExperimentError("invalid_variant_fields")
        vkey = var.get("key")
        if type(vkey) is not str or not VARIANT_KEY_RE.fullmatch(vkey) or vkey in seen_vkeys:
            raise ExperimentError("invalid_variant_key")
        seen_vkeys.add(vkey)
        wbps = var.get("weight_bps")
        if type(wbps) is not int or not (1 <= wbps <= 10_000):
            raise ExperimentError("invalid_variant_weight")
        weight_sum += wbps

        params = var.get("params", {})
        if type(params) is not dict:
            raise ExperimentError("invalid_variant_params")
        r_weights = var.get("ranking_weights", {})
        if type(r_weights) is not dict:
            raise ExperimentError("invalid_ranking_weights")
        v_venues = var.get("target_venues", [])
        if type(v_venues) is not list or any(type(x) is not str for x in v_venues):
            raise ExperimentError("invalid_variant_venues")
        v_urls = var.get("cta_urls", [])
        if type(v_urls) is not list or any(type(x) is not str for x in v_urls):
            raise ExperimentError("invalid_variant_cta_urls")

        # Scan all keys and values inside variant BEFORE allowlist & scalar checks so compliance bypasses always emit 422!
        v_keys: list[str] = []
        v_vals: list[str] = []
        _collect_all_keys_and_strings(params, v_keys, v_vals)
        _collect_all_keys_and_strings(r_weights, v_keys, v_vals)
        _collect_all_keys_and_strings(v_venues, v_keys, v_vals)
        _collect_all_keys_and_strings(v_urls, v_keys, v_vals)
        all_scan_keys.extend(v_keys)
        all_scan_strings.extend(v_vals)

        v_kv = _iter_tree_kv(params) + _iter_tree_kv(r_weights)
        variant_kv_pairs.extend(v_kv)
        collected_urls.extend(v_urls)
        for pk, pv in v_kv:
            if _normalize_key_snake(pk) in _URL_KEY_NAMES:
                collected_urls.extend(_extract_strings_recursive(pv))
        for s in v_vals:
            if _URL_LOOKALIKE_RE.search(s):
                collected_urls.append(s)

        # Check revenue/commission keys immediately (422)
        for k in v_keys:
            if _contains_forbidden_revenue_key(k):
                raise ExperimentComplianceError("commission_feature_forbidden", f"检测到禁止的佣金/收益字段：{k[:40]}")
        for s in v_vals:
            if _contains_forbidden_revenue_text(s):
                raise ExperimentComplianceError("commission_feature_forbidden", "检测到禁止的佣金/返佣/加权排序语义")

        # Ranking weights strict allowlist
        if r_weights:
            if surface != "neutral_ranking_tiebreak":
                raise ExperimentComplianceError("ranking_weights_surface_mismatch", "仅 neutral_ranking_tiebreak 允许配置 ranking_weights")
            for rk, rv in r_weights.items():
                if _normalize_key_snake(str(rk)) not in NEUTRAL_RANKING_FEATURES:
                    raise ExperimentComplianceError("non_neutral_ranking_feature", f"排序因子不在中立白名单内：{rk}")
                if type(rv) is not int or not (0 <= rv <= 1000):
                    raise ExperimentError("invalid_ranking_weight_value")

        clean_var: dict[str, Any] = {"key": vkey, "weight_bps": wbps, "params": params}
        if r_weights:
            clean_var["ranking_weights"] = r_weights
        if v_venues:
            clean_var["target_venues"] = [v.strip() for v in v_venues if v.strip()]
        if v_urls:
            clean_var["cta_urls"] = [u.strip() for u in v_urls if u.strip()]
        sanitized_variants.append(clean_var)

    # 5. Global compliance scans across all collected keys & strings (BEFORE scalar/allowlist 400 checks!)
    for k in all_scan_keys:
        if _contains_forbidden_revenue_key(k):
            raise ExperimentComplianceError("commission_feature_forbidden", f"检测到禁止的佣金/收益键：{k[:40]}")
        nk = _normalize_key_snake(k)
        ck = _compact_token(k)
        if any(term in nk for term in FORBIDDEN_MEDICAL_OR_P0_TERMS):
            raise ExperimentComplianceError("medical_or_p0_redline_blocked", f"检测到医疗/P0 红线键：{k[:40]}")
        if platform in ("ios_native", "all"):
            for steer in IOS_IN_APP_STEERING_TERMS:
                if _normalize_text(steer) in _normalize_text(k) or _compact_token(steer) in ck:
                    raise ExperimentComplianceError(
                        "ios_iap_steering_blocked",
                        f"违反 Apple 3.1.1：iOS 站内实验键名严禁导流至网页购买数字 Pass（命中 {steer}）",
                    )

    for s in all_scan_strings:
        if _contains_forbidden_revenue_text(s):
            raise ExperimentComplianceError("commission_feature_forbidden", "提案文案或参数包含佣金/返佣/赞助排序字段")
        ns = _normalize_text(s)
        cs = _compact_token(s)
        if any(_normalize_text(term) in ns or _compact_token(term) in cs for term in FORBIDDEN_MEDICAL_OR_P0_TERMS):
            raise ExperimentComplianceError("medical_or_p0_redline_blocked", "提案包含医疗返佣/诊疗处方红线语义")
        if platform in ("ios_native", "all"):
            for steer in IOS_IN_APP_STEERING_TERMS:
                if _normalize_text(steer) in ns or _compact_token(steer) in cs:
                    raise ExperimentComplianceError(
                        "ios_iap_steering_blocked",
                        f"违反 Apple 3.1.1：iOS 站内实验严禁导流至网页购买数字 Pass（命中 {steer}）",
                    )

    # 6. Official-only 30+ zero-commission venue physical isolation guard (ALL matched venues, ALL surfaces, fail-closed!)
    venues_map = official_venues if official_venues is not None else load_official_only_venues(knowledge_root)
    matched_official_ids = _matches_official_venues([*all_scan_strings, *all_scan_keys], venues_map)
    if matched_official_ids:
        matched_label = ",".join(matched_official_ids[:3])
        matched_venue_objs = tuple(venues_map[vid] for vid in matched_official_ids)
        has_affiliate_marker = any(_has_affiliate_marker(item) for item in (*all_scan_strings, *all_scan_keys))
        has_partner_links_enabled = any(
            _normalize_key_snake(k) in ("partner_links", "partner_link", "partner_links_on_official_venues")
            and v is not False
            for k, v in variant_kv_pairs
        )
        if has_affiliate_marker or has_partner_links_enabled:
            raise ExperimentComplianceError(
                "official_only_affiliate_blocked",
                f"ADR-0018 §2.5 硬阻断：官方独家零佣金场馆 ({matched_label}) 严禁挂载任何返佣/代理/第三方抢票链接。",
            )
        if surface == "audio_guide_preview":
            for v in sanitized_variants:
                p = v["params"]
                if p.get("ticket_included") is not False or p.get("partner_links") is not False or p.get("official_ticket_disclaimer") is not True:
                    raise ExperimentComplianceError(
                        "official_only_audio_guide_disclaimer_required",
                        f"涉及官方场馆 ({matched_label}) 的语音导览试听实验必须显式声明 ticket_included=false, partner_links=false, official_ticket_disclaimer=true。",
                    )
        # Fail-closed URL verification across ALL surfaces (including audio_guide_preview!) and even when official_hosts is empty.
        for raw_u in collected_urls:
            if not _is_allowed_official_url(raw_u, matched_venue_objs):
                raise ExperimentComplianceError(
                    "official_only_affiliate_blocked",
                    f"官方场馆 ({matched_label}) 严禁使用非官方域名/非 HTTPS/非白名单路径链接。",
                )

    # 7. Strict structural validation on surface params (allowlist keys + scalar-only values) and variant weights.
    allowed_p = ALLOWED_SURFACE_PARAMS[surface]
    for v in sanitized_variants:
        for pk, pv in v["params"].items():
            if pk not in allowed_p:
                n_pk = _normalize_key_snake(pk)
                if any(t in n_pk for t in ("partner", "affiliate", "ticket_proxy", "hospital", "rx_", "diagnosis", "p0_emergency")):
                    raise ExperimentComplianceError("forbidden_compliance_param", f"参数违反合规红线：{pk}")
                raise ExperimentError(f"unsupported_surface_param:{pk}")
            if not (pv is None or type(pv) in (str, int, bool)):
                raise ExperimentError(f"invalid_variant_param_value:{pk}")

    if "control" not in seen_vkeys:
        raise ExperimentError("control_variant_required")
    if weight_sum != 10_000:
        raise ExperimentError("variant_weights_must_sum_to_10000")

    # Sanitized machine config stored in PostgreSQL `config_json` (commission boolean lives in typed DB column).
    sanitized_config: dict[str, Any] = {
        "schema_version": "g2c-experiment-proposal.1",
        "experiment_key": exp_key,
        "surface": surface,
        "platform": platform,
        "bucket_unit": bucket_unit,
        "traffic_bps": traffic_bps,
        "declarations": {
            "neutrality_invariant": "zero_commission_bias",
            "official_free_priority": True,
            "p0_emergency_free": True,
            "partner_links_on_official_venues": False,
        },
        "metrics": {"primary": primary_metric, "guardrails": clean_guardrails},
        "target_venues": list(target_venues),
        "variants": sanitized_variants,
    }
    canonical = json.dumps(sanitized_config, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    cfg_sha256 = hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    return ValidatedProposal(
        experiment_key=exp_key,
        title=title,
        surface=surface,
        platform=platform,
        hypothesis=hypothesis,
        bucket_unit=bucket_unit,
        traffic_bps=traffic_bps,
        start_date=start_d,
        end_date=end_d,
        config_json=sanitized_config,
        config_sha256=cfg_sha256,
        variant_keys=tuple(v["key"] for v in sanitized_variants),
        target_venues=target_venues,
    )


def validate_experiment_metrics_batch(
    raw_json: str,
    *,
    exp_id: str,
    allowed_variants: frozenset[str],
) -> list[ExperimentMetricRow]:
    if len(raw_json.encode("utf-8")) > MAX_METRICS_BYTES:
        raise ExperimentError("payload_too_large")
    try:
        parsed = json.loads(raw_json, object_pairs_hook=_REJECT_DUPLICATES)
    except ValueError:
        raise ExperimentError("invalid_json") from None
    if type(parsed) is not dict or set(parsed) != {"rows"} or type(parsed["rows"]) is not list:
        raise ExperimentError("invalid_shape")
    rows = parsed["rows"]
    if not rows or len(rows) > MAX_METRICS_ROWS:
        raise ExperimentError("invalid_batch_size")
    allowed_keys = {
        "variant_key", "day", "exposures", "primary_conversions",
        "guardrail_official_share_bps", "guardrail_refund_bps", "source_label",
    }
    required = {"variant_key", "day", "exposures", "primary_conversions", "source_label"}
    out: list[ExperimentMetricRow] = []
    for item in rows:
        if type(item) is not dict or not set(item) <= allowed_keys or not required <= set(item):
            raise ExperimentError("invalid_metric_row_fields")
        vkey = item["variant_key"]
        if type(vkey) is not str or vkey not in allowed_variants:
            raise ExperimentError("unknown_variant_key")
        raw_day = item["day"]
        if type(raw_day) is not str:
            raise ExperimentError("invalid_day")
        try:
            day_val = date.fromisoformat(raw_day)
        except ValueError:
            raise ExperimentError("invalid_day") from None
        exp_n = item["exposures"]
        conv_n = item["primary_conversions"]
        if type(exp_n) is not int or type(conv_n) is not int or not (0 <= conv_n <= exp_n <= 100_000_000):
            raise ExperimentError("invalid_exposures_or_conversions")
        g_off = item.get("guardrail_official_share_bps")
        if g_off is not None and (type(g_off) is not int or not (0 <= g_off <= 10_000)):
            raise ExperimentError("invalid_guardrail_official_share_bps")
        g_ref = item.get("guardrail_refund_bps")
        if g_ref is not None and (type(g_ref) is not int or not (0 <= g_ref <= 10_000)):
            raise ExperimentError("invalid_guardrail_refund_bps")
        src = item["source_label"]
        if type(src) is not str or not SOURCE_LABEL_RE.fullmatch(src) or "@" in src or _IPV4_RE.search(src):
            raise ExperimentError("invalid_source_label")
        scrubbed_src = scrub_pii(src, max_len=len(src) * 4 + 256)
        if any(tok in scrubbed_src for tok in _PII_REDACTION_TOKENS):
            raise ExperimentError("pii_forbidden:source_label")
        out.append(ExperimentMetricRow(
            exp_id=exp_id,
            variant_key=vkey,
            day=day_val,
            exposures=exp_n,
            primary_conversions=conv_n,
            guardrail_official_share_bps=g_off,
            guardrail_refund_bps=g_ref,
            source_label=src,
        ))
    return out


class ExperimentsClient:
    """Controlled Unix-socket delivery client for `OPS-EXPERIMENTS.1` (default off, fail-closed)."""

    def __init__(self, path: Path) -> None:
        if not path.is_absolute() or path.name != "experiments.sock":
            raise ValueError("experiments socket path must be absolute and named experiments.sock")
        self._path = path

    def _call(self, req: dict[str, Any]) -> dict[str, Any]:
        line = (json.dumps(req, ensure_ascii=True, separators=(",", ":")) + "\n").encode("ascii")
        try:
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
                sock.settimeout(TIMEOUT)
                sock.connect(str(self._path))
                sock.sendall(line)
                with sock.makefile("rb") as stream:
                    raw = stream.readline(MAX_ANSWER + 1)
        except OSError:
            raise ExperimentsUnavailable("transport_failed") from None
        if not raw.endswith(b"\n") or len(raw) > MAX_ANSWER:
            raise ExperimentsUnavailable("bad_response")
        try:
            doc = json.loads(raw[:-1].decode("utf-8"), object_pairs_hook=_REJECT_DUPLICATES)
        except (ValueError, UnicodeError):
            raise ExperimentsUnavailable("malformed_response") from None
        if type(doc) is not dict or doc.get("outcome") != "ok":
            raise ExperimentsUnavailable("upstream_refused")
        return doc

    def activate(self, staff: str, record: ExperimentRecord) -> None:
        doc = self._call({
            "version": VERSION,
            "op": "activate",
            "staff": staff,
            "exp_id": record.exp_id,
            "experiment_key": record.experiment_key,
            "config_sha256": record.config_sha256,
        })
        if doc.get("readback_sha256") != record.config_sha256:
            raise ExperimentsUnavailable("readback_mismatch")

    def kill(self, staff: str, record: ExperimentRecord, reason: str) -> None:
        doc = self._call({
            "version": VERSION,
            "op": "kill",
            "staff": staff,
            "exp_id": record.exp_id,
            "experiment_key": record.experiment_key,
            "reason": reason[:200],
        })
        if doc.get("fallback_control_verified") is not True:
            raise ExperimentsUnavailable("kill_readback_failed")


def _scrub_note(raw: str | None, *, required: bool = False) -> str | None:
    if raw is None:
        if required:
            raise ExperimentError("reason_required")
        return None
    cleaned = scrub_pii(raw, max_len=280)
    if not cleaned:
        if required:
            raise ExperimentError("reason_required")
        return None
    return cleaned


class ExperimentsStore:
    """Repository backed by `jt_workbench.experiments*` (PG) or in-memory dicts (unit tests)."""

    def __init__(self, *, pg: PostgresStore | None = None, knowledge_root: Path | None = None) -> None:
        self._pg = pg
        self._knowledge_root = knowledge_root
        self._lock = RLock()
        self._experiments: dict[str, ExperimentRecord] = {}
        self._by_key: dict[str, str] = {}
        self._metrics: dict[tuple[str, str, date], ExperimentMetricRow] = {}
        self._audit: list[ExperimentAuditEntry] = []

    def _db(self):
        assert self._pg is not None
        return self._pg.v3_connection()

    def _record_audit(
        self,
        now: int,
        actor: str,
        action: str,
        target_ref: str,
        outcome: str,
        reason: str | None = None,
        *,
        guard_rule_code: str | None = None,
    ) -> None:
        safe_reason = _scrub_note(reason)
        if self._pg is not None:
            self._db().execute(
                "INSERT INTO jt_workbench.experiment_audit "
                "(timestamp, actor, action, target_ref, guard_rule_code, outcome, reason) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s)",
                (now, actor, action, target_ref, guard_rule_code, outcome, safe_reason),
            )
        else:
            self._audit.append(ExperimentAuditEntry(now, actor, action, target_ref, guard_rule_code, outcome, safe_reason))

    def _row_to_record(self, row) -> ExperimentRecord:
        cfg = row[10] if isinstance(row[10], dict) else json.loads(row[10])
        return ExperimentRecord(
            exp_id=row[0], experiment_key=row[1], title=row[2], surface=row[3], platform=row[4],
            hypothesis=row[5], bucket_unit=row[6], traffic_bps=row[7], start_date=row[8], end_date=row[9],
            config_json=cfg, config_sha256=row[11], neutrality_verified=row[12],
            uses_commission_features=row[13], targets_official_only_affiliate=row[14],
            state=row[15], author=row[16], created_at=row[17], reviewer=row[18], reviewed_at=row[19],
            review_note=row[20], activated_by=row[21], activated_at=row[22],
            killed_by=row[23], killed_at=row[24], kill_reason=row[25],
        )

    _SELECT_COLS = (
        "exp_id, experiment_key, title, surface, platform, hypothesis, bucket_unit, traffic_bps, "
        "start_date, end_date, config_json, config_sha256, neutrality_verified, uses_commission_features, "
        "targets_official_only_affiliate, state, author, created_at, reviewer, reviewed_at, review_note, "
        "activated_by, activated_at, killed_by, killed_at, kill_reason"
    )

    def get(self, exp_id: str) -> ExperimentRecord | None:
        with self._lock:
            if self._pg is not None:
                row = self._db().execute(
                    f"SELECT {self._SELECT_COLS} FROM jt_workbench.experiments WHERE exp_id = %s",
                    (exp_id,),
                ).fetchone()
                return self._row_to_record(row) if row else None
            return self._experiments.get(exp_id)

    def list_experiments(
        self, *, state: str = "all", surface: str = "all", platform: str = "all", limit: int = 200,
    ) -> tuple[ExperimentRecord, ...]:
        bounded = max(1, min(limit, 500))
        with self._lock:
            if self._pg is not None:
                clauses: list[str] = []
                params: list[object] = []
                if state != "all":
                    clauses.append("state = %s")
                    params.append(state)
                if surface != "all":
                    clauses.append("surface = %s")
                    params.append(surface)
                if platform != "all":
                    clauses.append("platform = %s")
                    params.append(platform)
                where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
                params.append(bounded)
                rows = self._db().execute(
                    f"SELECT {self._SELECT_COLS} FROM jt_workbench.experiments {where} "
                    "ORDER BY created_at DESC LIMIT %s",
                    tuple(params),
                ).fetchall()
                return tuple(self._row_to_record(r) for r in rows)
            items = [
                e for e in self._experiments.values()
                if (state == "all" or e.state == state)
                and (surface == "all" or e.surface == surface)
                and (platform == "all" or e.platform == platform)
            ]
            items.sort(key=lambda e: e.created_at, reverse=True)
            return tuple(items[:bounded])

    def list_metrics(self, exp_id: str, *, limit: int = 200) -> tuple[ExperimentMetricRow, ...]:
        bounded = max(1, min(limit, 500))
        with self._lock:
            if self._pg is not None:
                rows = self._db().execute(
                    "SELECT exp_id, variant_key, day, exposures, primary_conversions, "
                    "guardrail_official_share_bps, guardrail_refund_bps, source_label, imported_by, imported_at "
                    "FROM jt_workbench.experiment_metric_snapshots WHERE exp_id = %s "
                    "ORDER BY day DESC, variant_key LIMIT %s",
                    (exp_id, bounded),
                ).fetchall()
                return tuple(ExperimentMetricRow(*r) for r in rows)
            items = [m for m in self._metrics.values() if m.exp_id == exp_id]
            items.sort(key=lambda m: (m.day, m.variant_key), reverse=True)
            return tuple(items[:bounded])

    def recent_audit(self, *, limit: int = 50, guard_blocked_only: bool = False) -> tuple[ExperimentAuditEntry, ...]:
        bounded = max(1, min(limit, 200))
        with self._lock:
            if self._pg is not None:
                if guard_blocked_only:
                    rows = self._db().execute(
                        "SELECT timestamp, actor, action, target_ref, guard_rule_code, outcome, reason "
                        "FROM jt_workbench.experiment_audit WHERE action = 'guard_blocked' "
                        "ORDER BY id DESC LIMIT %s",
                        (bounded,),
                    ).fetchall()
                else:
                    rows = self._db().execute(
                        "SELECT timestamp, actor, action, target_ref, guard_rule_code, outcome, reason "
                        "FROM jt_workbench.experiment_audit ORDER BY id DESC LIMIT %s",
                        (bounded,),
                    ).fetchall()
                return tuple(ExperimentAuditEntry(*r) for r in rows)
            src = [a for a in self._audit if (not guard_blocked_only or a.action == "guard_blocked")]
            return tuple(reversed(src[-bounded:]))

    def propose(
        self,
        auth: Auth,
        actor: str,
        role: Role,
        *,
        raw_payload: str,
        reason: str,
    ) -> ExperimentRecord:
        rejection: Exception | None = None
        created: ExperimentRecord | None = None
        official_venues = load_official_only_venues(self._knowledge_root)
        with auth.store.locked(), self._lock:
            now = int(auth.clock())
            if role not in EXPERIMENT_PROPOSE_ROLES:
                self._record_audit(now, actor, "propose", "exp:denied_role", "denied", "role_not_allowed")
                auth.store.append_audit(AuditEvent(
                    now, AuditAction.EXPERIMENT_PROPOSE, actor,
                    result=AuditResult.DENIED, experiment_ref="exp:denied_role",
                    experiment_reason="role_not_allowed",
                ))
                rejection = AccessDenied()
            else:
                try:
                    clean_reason = _scrub_note(reason, required=True)
                    assert clean_reason is not None
                    prop = validate_experiment_proposal(raw_payload, official_venues=official_venues)
                except ExperimentComplianceError as exc:
                    self._record_audit(
                        now, actor, "guard_blocked", "exp:guard_blocked", "blocked",
                        exc.detail, guard_rule_code=exc.rule_code,
                    )
                    auth.store.append_audit(AuditEvent(
                        now, AuditAction.EXPERIMENT_GUARD_BLOCKED, actor,
                        result=AuditResult.DENIED, experiment_ref="exp:guard_blocked",
                        experiment_reason=f"{exc.rule_code}: {exc.detail}"[:280],
                    ))
                    rejection = exc
                except ExperimentError as exc:
                    code = str(exc)
                    self._record_audit(now, actor, "propose", "exp:invalid", "invalid", code)
                    auth.store.append_audit(AuditEvent(
                        now, AuditAction.EXPERIMENT_PROPOSE, actor,
                        result=AuditResult.DENIED, experiment_ref="exp:invalid",
                        experiment_reason=code,
                    ))
                    rejection = exc
                else:
                    if self._pg is not None:
                        dup = self._db().execute(
                            "SELECT 1 FROM jt_workbench.experiments WHERE experiment_key = %s",
                            (prop.experiment_key,),
                        ).fetchone()
                        is_dup = dup is not None
                    else:
                        is_dup = prop.experiment_key in self._by_key
                    if is_dup:
                        safe_ref = f"key:{prop.experiment_key[:48]}"
                        self._record_audit(now, actor, "propose", safe_ref, "conflict", "duplicate_experiment_key")
                        auth.store.append_audit(AuditEvent(
                            now, AuditAction.EXPERIMENT_PROPOSE, actor,
                            result=AuditResult.DENIED, experiment_ref=safe_ref,
                            experiment_reason="duplicate_experiment_key",
                        ))
                        rejection = ExperimentConflict("duplicate_experiment_key")
                    else:
                        exp_id = secrets.token_hex(16)
                        rec = ExperimentRecord(
                            exp_id=exp_id,
                            experiment_key=prop.experiment_key,
                            title=prop.title,
                            surface=prop.surface,
                            platform=prop.platform,
                            hypothesis=prop.hypothesis,
                            bucket_unit=prop.bucket_unit,
                            traffic_bps=prop.traffic_bps,
                            start_date=prop.start_date,
                            end_date=prop.end_date,
                            config_json=prop.config_json,
                            config_sha256=prop.config_sha256,
                            neutrality_verified=True,
                            uses_commission_features=False,
                            targets_official_only_affiliate=False,
                            state="pending_review",
                            author=actor,
                            created_at=now,
                        )
                        if self._pg is not None:
                            import psycopg
                            from psycopg.types.json import Jsonb
                            try:
                                with self._db().transaction():
                                    self._db().execute(
                                        "INSERT INTO jt_workbench.experiments ("
                                        "exp_id, experiment_key, title, surface, platform, hypothesis, bucket_unit, "
                                        "traffic_bps, start_date, end_date, config_json, config_sha256, "
                                        "neutrality_verified, uses_commission_features, targets_official_only_affiliate, "
                                        "state, author, created_at"
                                        ") VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,true,false,false,'pending_review',%s,%s)",
                                        (
                                            rec.exp_id, rec.experiment_key, rec.title, rec.surface, rec.platform,
                                            rec.hypothesis, rec.bucket_unit, rec.traffic_bps, rec.start_date, rec.end_date,
                                            Jsonb(rec.config_json), rec.config_sha256, rec.author, rec.created_at,
                                        ),
                                    )
                            except psycopg.errors.InsufficientPrivilege:
                                detail = "数据库 ADR-0018 触发器阻断了实验写入（SQLSTATE 42501）"
                                self._record_audit(
                                    now, actor, "guard_blocked", "exp:guard_blocked", "blocked",
                                    detail, guard_rule_code="pg_adr0018_trigger_blocked",
                                )
                                auth.store.append_audit(AuditEvent(
                                    now, AuditAction.EXPERIMENT_GUARD_BLOCKED, actor,
                                    result=AuditResult.DENIED, experiment_ref="exp:guard_blocked",
                                    experiment_reason=f"pg_adr0018_trigger_blocked: {detail}",
                                ))
                                rejection = ExperimentComplianceError("pg_adr0018_trigger_blocked", detail)
                        else:
                            self._experiments[exp_id] = rec
                            self._by_key[rec.experiment_key] = exp_id
                        if rejection is None:
                            safe_ref = f"exp:{exp_id[:16]}"
                            note = f"surface={rec.surface} key={rec.experiment_key} {clean_reason}"[:280]
                            self._record_audit(now, actor, "propose", safe_ref, "success", note)
                            auth.store.append_audit(AuditEvent(
                                now, AuditAction.EXPERIMENT_PROPOSE, actor,
                                result=AuditResult.SUCCESS, experiment_ref=safe_ref,
                                experiment_reason=note,
                            ))
                            created = rec
        if rejection is not None:
            raise rejection
        assert created is not None
        return created

    def decide(
        self,
        auth: Auth,
        actor: str,
        role: Role,
        exp_id: str,
        decision: str,
        review_note: str,
    ) -> ExperimentRecord:
        rejection: Exception | None = None
        updated: ExperimentRecord | None = None
        audit_action_map = {
            "approve": AuditAction.EXPERIMENT_APPROVE,
            "reject": AuditAction.EXPERIMENT_REJECT,
            "cancel": AuditAction.EXPERIMENT_CANCEL,
        }
        audit_action = audit_action_map.get(decision, AuditAction.EXPERIMENT_REJECT)
        local_action = decision if decision in audit_action_map else "reject"
        with auth.store.locked(), self._lock:
            now = int(auth.clock())
            if role not in EXPERIMENT_APPROVE_ROLES:
                self._record_audit(now, actor, local_action, "exp:denied_role", "denied", "role_not_allowed")
                auth.store.append_audit(AuditEvent(
                    now, audit_action, actor,
                    result=AuditResult.DENIED, experiment_ref="exp:denied_role",
                    experiment_reason="role_not_allowed",
                ))
                rejection = AccessDenied()
            elif not HEX32_RE.fullmatch(exp_id):
                self._record_audit(now, actor, local_action, "invalid_id", "invalid", "invalid_exp_id")
                auth.store.append_audit(AuditEvent(
                    now, audit_action, actor,
                    result=AuditResult.DENIED, experiment_ref="invalid_id",
                    experiment_reason="invalid_exp_id",
                ))
                rejection = ExperimentError("invalid_exp_id")
            elif decision not in ("approve", "reject", "cancel"):
                safe_ref = f"exp:{exp_id[:16]}"
                self._record_audit(now, actor, "reject", safe_ref, "invalid", "invalid_decision")
                auth.store.append_audit(AuditEvent(
                    now, AuditAction.EXPERIMENT_REJECT, actor,
                    result=AuditResult.DENIED, experiment_ref=safe_ref,
                    experiment_reason="invalid_decision",
                ))
                rejection = ExperimentError("invalid_decision")
            else:
                safe_ref = f"exp:{exp_id[:16]}"
                try:
                    clean_note = _scrub_note(review_note, required=True)
                    assert clean_note is not None
                except ExperimentError:
                    self._record_audit(now, actor, local_action, safe_ref, "invalid", "reason_required")
                    auth.store.append_audit(AuditEvent(
                        now, audit_action, actor,
                        result=AuditResult.DENIED, experiment_ref=safe_ref,
                        experiment_reason="reason_required",
                    ))
                    rejection = ExperimentError("reason_required")
                else:
                    if self._pg is not None:
                        row = self._db().execute(
                            f"SELECT {self._SELECT_COLS} FROM jt_workbench.experiments WHERE exp_id = %s FOR UPDATE",
                            (exp_id,),
                        ).fetchone()
                        rec = self._row_to_record(row) if row else None
                    else:
                        rec = self._experiments.get(exp_id)
                    if rec is None:
                        self._record_audit(now, actor, local_action, safe_ref, "not_found", "experiment_not_found")
                        auth.store.append_audit(AuditEvent(
                            now, audit_action, actor,
                            result=AuditResult.DENIED, experiment_ref=safe_ref,
                            experiment_reason="experiment_not_found",
                        ))
                        rejection = ExperimentError("experiment_not_found")
                    elif decision == "cancel":
                        if rec.author.strip().lower() != actor.strip().lower():
                            self._record_audit(now, actor, "cancel", safe_ref, "denied", "cancel_author_only")
                            auth.store.append_audit(AuditEvent(
                                now, AuditAction.EXPERIMENT_CANCEL, actor,
                                result=AuditResult.DENIED, experiment_ref=safe_ref,
                                experiment_reason="cancel_author_only",
                            ))
                            rejection = AccessDenied()
                        elif rec.state not in ("pending_review", "approved"):
                            self._record_audit(now, actor, "cancel", safe_ref, "conflict", "invalid_state_for_cancel")
                            auth.store.append_audit(AuditEvent(
                                now, AuditAction.EXPERIMENT_CANCEL, actor,
                                result=AuditResult.DENIED, experiment_ref=safe_ref,
                                experiment_reason="invalid_state_for_cancel",
                            ))
                            rejection = ExperimentConflict("invalid_state_for_cancel")
                        else:
                            if self._pg is not None:
                                self._db().execute(
                                    "UPDATE jt_workbench.experiments SET state = 'cancelled' WHERE exp_id = %s",
                                    (exp_id,),
                                )
                            updated = replace(rec, state="cancelled")
                            if self._pg is None:
                                self._experiments[exp_id] = updated
                            self._record_audit(now, actor, "cancel", safe_ref, "success", clean_note)
                            auth.store.append_audit(AuditEvent(
                                now, AuditAction.EXPERIMENT_CANCEL, actor,
                                result=AuditResult.SUCCESS, experiment_ref=safe_ref,
                                experiment_reason=clean_note,
                            ))
                    else:
                        if rec.state != "pending_review":
                            self._record_audit(now, actor, local_action, safe_ref, "conflict", "already_decided")
                            auth.store.append_audit(AuditEvent(
                                now, audit_action, actor,
                                result=AuditResult.DENIED, experiment_ref=safe_ref,
                                experiment_reason="already_decided",
                            ))
                            rejection = ExperimentConflict("already_decided")
                        elif rec.author.strip().lower() == actor.strip().lower():
                            self._record_audit(now, actor, local_action, safe_ref, "denied", "four_eyes_self_review_denied")
                            auth.store.append_audit(AuditEvent(
                                now, audit_action, actor,
                                result=AuditResult.DENIED, experiment_ref=safe_ref,
                                experiment_reason="four_eyes_self_review_denied",
                            ))
                            rejection = AccessDenied()
                        elif decision == "approve" and rec.surface in ADMIN_APPROVE_ONLY_SURFACES and role not in EXPERIMENT_RANKING_APPROVE_ROLES:
                            self._record_audit(now, actor, "approve", safe_ref, "denied", "admin_approval_required")
                            auth.store.append_audit(AuditEvent(
                                now, AuditAction.EXPERIMENT_APPROVE, actor,
                                result=AuditResult.DENIED, experiment_ref=safe_ref,
                                experiment_reason="admin_approval_required",
                            ))
                            rejection = AccessDenied()
                        else:
                            new_state = "approved" if decision == "approve" else "rejected"
                            if self._pg is not None:
                                self._db().execute(
                                    "UPDATE jt_workbench.experiments "
                                    "SET state = %s, reviewer = %s, reviewed_at = %s, review_note = %s "
                                    "WHERE exp_id = %s",
                                    (new_state, actor, now, clean_note, exp_id),
                                )
                            updated = replace(rec, state=new_state, reviewer=actor, reviewed_at=now, review_note=clean_note)
                            if self._pg is None:
                                self._experiments[exp_id] = updated
                            self._record_audit(now, actor, local_action, safe_ref, "success", clean_note)
                            auth.store.append_audit(AuditEvent(
                                now, audit_action, actor,
                                result=AuditResult.SUCCESS, experiment_ref=safe_ref,
                                experiment_reason=clean_note,
                            ))
        if rejection is not None:
            raise rejection
        assert updated is not None
        return updated

    def activate(
        self,
        auth: Auth,
        actor: str,
        role: Role,
        exp_id: str,
        reason: str,
        *,
        client: ExperimentsClient | None,
    ) -> ExperimentRecord:
        rejection: Exception | None = None
        updated: ExperimentRecord | None = None
        official_venues = load_official_only_venues(self._knowledge_root)
        with auth.store.locked(), self._lock:
            now = int(auth.clock())
            if role not in EXPERIMENT_APPROVE_ROLES:
                self._record_audit(now, actor, "activate", "exp:denied_role", "denied", "role_not_allowed")
                auth.store.append_audit(AuditEvent(
                    now, AuditAction.EXPERIMENT_ACTIVATE, actor,
                    result=AuditResult.DENIED, experiment_ref="exp:denied_role",
                    experiment_reason="role_not_allowed",
                ))
                rejection = AccessDenied()
            elif not HEX32_RE.fullmatch(exp_id):
                self._record_audit(now, actor, "activate", "invalid_id", "invalid", "invalid_exp_id")
                auth.store.append_audit(AuditEvent(
                    now, AuditAction.EXPERIMENT_ACTIVATE, actor,
                    result=AuditResult.DENIED, experiment_ref="invalid_id",
                    experiment_reason="invalid_exp_id",
                ))
                rejection = ExperimentError("invalid_exp_id")
            else:
                safe_ref = f"exp:{exp_id[:16]}"
                try:
                    clean_reason = _scrub_note(reason, required=True)
                    assert clean_reason is not None
                except ExperimentError:
                    self._record_audit(now, actor, "activate", safe_ref, "invalid", "reason_required")
                    auth.store.append_audit(AuditEvent(
                        now, AuditAction.EXPERIMENT_ACTIVATE, actor,
                        result=AuditResult.DENIED, experiment_ref=safe_ref,
                        experiment_reason="reason_required",
                    ))
                    rejection = ExperimentError("reason_required")
                else:
                    if self._pg is not None:
                        row = self._db().execute(
                            f"SELECT {self._SELECT_COLS} FROM jt_workbench.experiments WHERE exp_id = %s FOR UPDATE",
                            (exp_id,),
                        ).fetchone()
                        rec = self._row_to_record(row) if row else None
                    else:
                        rec = self._experiments.get(exp_id)
                    if rec is None:
                        self._record_audit(now, actor, "activate", safe_ref, "not_found", "experiment_not_found")
                        auth.store.append_audit(AuditEvent(
                            now, AuditAction.EXPERIMENT_ACTIVATE, actor,
                            result=AuditResult.DENIED, experiment_ref=safe_ref,
                            experiment_reason="experiment_not_found",
                        ))
                        rejection = ExperimentError("experiment_not_found")
                    elif rec.surface in ADMIN_APPROVE_ONLY_SURFACES and role not in EXPERIMENT_RANKING_APPROVE_ROLES:
                        self._record_audit(now, actor, "activate", safe_ref, "denied", "admin_approval_required")
                        auth.store.append_audit(AuditEvent(
                            now, AuditAction.EXPERIMENT_ACTIVATE, actor,
                            result=AuditResult.DENIED, experiment_ref=safe_ref,
                            experiment_reason="admin_approval_required",
                        ))
                        rejection = AccessDenied()
                    elif rec.state != "approved":
                        self._record_audit(now, actor, "activate", safe_ref, "conflict", "must_be_approved")
                        auth.store.append_audit(AuditEvent(
                            now, AuditAction.EXPERIMENT_ACTIVATE, actor,
                            result=AuditResult.DENIED, experiment_ref=safe_ref,
                            experiment_reason="must_be_approved",
                        ))
                        rejection = ExperimentConflict("must_be_approved")
                    else:
                        # Re-run live official-only venue compliance check before activation!
                        recheck_payload = json.dumps({
                            "schema_version": "g2c-experiment-proposal.1",
                            "experiment_key": rec.experiment_key,
                            "title": rec.title,
                            "surface": rec.surface,
                            "platform": rec.platform,
                            "hypothesis": rec.hypothesis,
                            "bucket_unit": rec.bucket_unit,
                            "traffic_bps": rec.traffic_bps,
                            "start_date": rec.start_date.isoformat(),
                            "end_date": rec.end_date.isoformat(),
                            "compliance_declarations": {
                                "neutrality_invariant": "zero_commission_bias",
                                "official_free_priority": True,
                                "p0_emergency_free": True,
                                "partner_links_on_official_venues": False,
                                "uses_commission_features": False,
                            },
                            "metrics": rec.config_json.get("metrics"),
                            "target_venues": rec.config_json.get("target_venues", []),
                            "variants": rec.config_json.get("variants", []),
                        }, ensure_ascii=False)
                        try:
                            validate_experiment_proposal(recheck_payload, official_venues=official_venues)
                        except ExperimentComplianceError as exc:
                            self._record_audit(
                                now, actor, "guard_blocked", safe_ref, "blocked",
                                exc.detail, guard_rule_code=exc.rule_code,
                            )
                            auth.store.append_audit(AuditEvent(
                                now, AuditAction.EXPERIMENT_GUARD_BLOCKED, actor,
                                result=AuditResult.DENIED, experiment_ref=safe_ref,
                                experiment_reason=f"{exc.rule_code}: {exc.detail}"[:280],
                            ))
                            rejection = exc
                        else:
                            if client is None:
                                self._record_audit(now, actor, "activate", safe_ref, "unavailable", "experiments_delivery_unconfigured")
                                auth.store.append_audit(AuditEvent(
                                    now, AuditAction.EXPERIMENT_ACTIVATE, actor,
                                    result=AuditResult.DENIED, experiment_ref=safe_ref,
                                    experiment_reason="experiments_delivery_unconfigured",
                                ))
                                rejection = ExperimentsUnavailable("experiments_delivery_unconfigured")
                            else:
                                try:
                                    client.activate(actor, rec)
                                except ExperimentsUnavailable as exc:
                                    self._record_audit(now, actor, "activate", safe_ref, "unavailable", str(exc))
                                    auth.store.append_audit(AuditEvent(
                                        now, AuditAction.EXPERIMENT_ACTIVATE, actor,
                                        result=AuditResult.DENIED, experiment_ref=safe_ref,
                                        experiment_reason=str(exc),
                                    ))
                                    rejection = exc
                                else:
                                    if self._pg is not None:
                                        self._db().execute(
                                            "UPDATE jt_workbench.experiments "
                                            "SET state = 'running', activated_by = %s, activated_at = %s "
                                            "WHERE exp_id = %s",
                                            (actor, now, exp_id),
                                        )
                                    updated = replace(rec, state="running", activated_by=actor, activated_at=now)
                                    if self._pg is None:
                                        self._experiments[exp_id] = updated
                                    self._record_audit(now, actor, "activate", safe_ref, "success", clean_reason)
                                    auth.store.append_audit(AuditEvent(
                                        now, AuditAction.EXPERIMENT_ACTIVATE, actor,
                                        result=AuditResult.SUCCESS, experiment_ref=safe_ref,
                                        experiment_reason=clean_reason,
                                    ))
        if rejection is not None:
            raise rejection
        assert updated is not None
        return updated

    def kill(
        self,
        auth: Auth,
        actor: str,
        role: Role,
        exp_id: str,
        *,
        confirm: str,
        reason: str,
        client: ExperimentsClient | None,
    ) -> ExperimentRecord:
        rejection: Exception | None = None
        updated: ExperimentRecord | None = None
        with auth.store.locked(), self._lock:
            now = int(auth.clock())
            if role not in EXPERIMENT_KILL_ROLES:
                self._record_audit(now, actor, "kill", "exp:denied_role", "denied", "role_not_allowed")
                auth.store.append_audit(AuditEvent(
                    now, AuditAction.EXPERIMENT_KILL, actor,
                    result=AuditResult.DENIED, experiment_ref="exp:denied_role",
                    experiment_reason="role_not_allowed",
                ))
                rejection = AccessDenied()
            elif not HEX32_RE.fullmatch(exp_id):
                self._record_audit(now, actor, "kill", "invalid_id", "invalid", "invalid_exp_id")
                auth.store.append_audit(AuditEvent(
                    now, AuditAction.EXPERIMENT_KILL, actor,
                    result=AuditResult.DENIED, experiment_ref="invalid_id",
                    experiment_reason="invalid_exp_id",
                ))
                rejection = ExperimentError("invalid_exp_id")
            elif confirm != "1":
                safe_ref = f"exp:{exp_id[:16]}"
                self._record_audit(now, actor, "kill", safe_ref, "invalid", "confirmation_required")
                auth.store.append_audit(AuditEvent(
                    now, AuditAction.EXPERIMENT_KILL, actor,
                    result=AuditResult.DENIED, experiment_ref=safe_ref,
                    experiment_reason="confirmation_required",
                ))
                rejection = ExperimentError("confirmation_required")
            else:
                safe_ref = f"exp:{exp_id[:16]}"
                try:
                    clean_reason = _scrub_note(reason, required=True)
                    assert clean_reason is not None
                except ExperimentError:
                    self._record_audit(now, actor, "kill", safe_ref, "invalid", "reason_required")
                    auth.store.append_audit(AuditEvent(
                        now, AuditAction.EXPERIMENT_KILL, actor,
                        result=AuditResult.DENIED, experiment_ref=safe_ref,
                        experiment_reason="reason_required",
                    ))
                    rejection = ExperimentError("reason_required")
                else:
                    if self._pg is not None:
                        row = self._db().execute(
                            f"SELECT {self._SELECT_COLS} FROM jt_workbench.experiments WHERE exp_id = %s FOR UPDATE",
                            (exp_id,),
                        ).fetchone()
                        rec = self._row_to_record(row) if row else None
                    else:
                        rec = self._experiments.get(exp_id)
                    if rec is None:
                        self._record_audit(now, actor, "kill", safe_ref, "not_found", "experiment_not_found")
                        auth.store.append_audit(AuditEvent(
                            now, AuditAction.EXPERIMENT_KILL, actor,
                            result=AuditResult.DENIED, experiment_ref=safe_ref,
                            experiment_reason="experiment_not_found",
                        ))
                        rejection = ExperimentError("experiment_not_found")
                    elif rec.state not in ("running", "paused"):
                        self._record_audit(now, actor, "kill", safe_ref, "conflict", "not_running_or_paused")
                        auth.store.append_audit(AuditEvent(
                            now, AuditAction.EXPERIMENT_KILL, actor,
                            result=AuditResult.DENIED, experiment_ref=safe_ref,
                            experiment_reason="not_running_or_paused",
                        ))
                        rejection = ExperimentConflict("not_running_or_paused")
                    elif client is None:
                        self._record_audit(now, actor, "kill", safe_ref, "unavailable", "experiments_delivery_unconfigured")
                        auth.store.append_audit(AuditEvent(
                            now, AuditAction.EXPERIMENT_KILL, actor,
                            result=AuditResult.DENIED, experiment_ref=safe_ref,
                            experiment_reason="experiments_delivery_unconfigured",
                        ))
                        rejection = ExperimentsUnavailable("experiments_delivery_unconfigured")
                    else:
                        try:
                            client.kill(actor, rec, clean_reason)
                        except ExperimentsUnavailable as exc:
                            self._record_audit(now, actor, "kill", safe_ref, "unavailable", str(exc))
                            auth.store.append_audit(AuditEvent(
                                now, AuditAction.EXPERIMENT_KILL, actor,
                                result=AuditResult.DENIED, experiment_ref=safe_ref,
                                experiment_reason=str(exc),
                            ))
                            rejection = exc
                        else:
                            if self._pg is not None:
                                self._db().execute(
                                    "UPDATE jt_workbench.experiments "
                                    "SET state = 'killed', killed_by = %s, killed_at = %s, kill_reason = %s "
                                    "WHERE exp_id = %s",
                                    (actor, now, clean_reason, exp_id),
                                )
                            updated = replace(rec, state="killed", killed_by=actor, killed_at=now, kill_reason=clean_reason)
                            if self._pg is None:
                                self._experiments[exp_id] = updated
                            self._record_audit(now, actor, "kill", safe_ref, "success", clean_reason)
                            auth.store.append_audit(AuditEvent(
                                now, AuditAction.EXPERIMENT_KILL, actor,
                                result=AuditResult.SUCCESS, experiment_ref=safe_ref,
                                experiment_reason=clean_reason,
                            ))
        if rejection is not None:
            raise rejection
        assert updated is not None
        return updated

    def import_metrics(
        self,
        auth: Auth,
        actor: str,
        role: Role,
        exp_id: str,
        raw_payload: str,
    ) -> int:
        rejection: Exception | None = None
        count = 0
        with auth.store.locked(), self._lock:
            now = int(auth.clock())
            if role not in EXPERIMENT_PROPOSE_ROLES:
                self._record_audit(now, actor, "metrics_import", "exp:denied_role", "denied", "role_not_allowed")
                auth.store.append_audit(AuditEvent(
                    now, AuditAction.EXPERIMENT_METRICS_IMPORT, actor,
                    result=AuditResult.DENIED, experiment_ref="exp:denied_role",
                    experiment_reason="role_not_allowed",
                ))
                rejection = AccessDenied()
            elif not HEX32_RE.fullmatch(exp_id):
                self._record_audit(now, actor, "metrics_import", "invalid_id", "invalid", "invalid_exp_id")
                auth.store.append_audit(AuditEvent(
                    now, AuditAction.EXPERIMENT_METRICS_IMPORT, actor,
                    result=AuditResult.DENIED, experiment_ref="invalid_id",
                    experiment_reason="invalid_exp_id",
                ))
                rejection = ExperimentError("invalid_exp_id")
            else:
                safe_ref = f"exp:{exp_id[:16]}"
                rec = self.get(exp_id)
                if rec is None:
                    self._record_audit(now, actor, "metrics_import", safe_ref, "not_found", "experiment_not_found")
                    auth.store.append_audit(AuditEvent(
                        now, AuditAction.EXPERIMENT_METRICS_IMPORT, actor,
                        result=AuditResult.DENIED, experiment_ref=safe_ref,
                        experiment_reason="experiment_not_found",
                    ))
                    rejection = ExperimentError("experiment_not_found")
                else:
                    allowed_variants = frozenset(
                        str(v["key"]) for v in (rec.config_json.get("variants") or []) if isinstance(v, dict)
                    )
                    try:
                        validated = validate_experiment_metrics_batch(
                            raw_payload, exp_id=exp_id, allowed_variants=allowed_variants,
                        )
                    except ExperimentError as exc:
                        code = str(exc)
                        self._record_audit(now, actor, "metrics_import", safe_ref, "invalid", code)
                        auth.store.append_audit(AuditEvent(
                            now, AuditAction.EXPERIMENT_METRICS_IMPORT, actor,
                            result=AuditResult.DENIED, experiment_ref=safe_ref,
                            experiment_reason=code,
                        ))
                        rejection = exc
                    else:
                        for m in validated:
                            if self._pg is not None:
                                self._db().execute(
                                    "INSERT INTO jt_workbench.experiment_metric_snapshots ("
                                    "exp_id, variant_key, day, exposures, primary_conversions, "
                                    "guardrail_official_share_bps, guardrail_refund_bps, source_label, imported_by, imported_at"
                                    ") VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) "
                                    "ON CONFLICT (exp_id, variant_key, day) DO UPDATE SET "
                                    "exposures = EXCLUDED.exposures, "
                                    "primary_conversions = EXCLUDED.primary_conversions, "
                                    "guardrail_official_share_bps = EXCLUDED.guardrail_official_share_bps, "
                                    "guardrail_refund_bps = EXCLUDED.guardrail_refund_bps, "
                                    "source_label = EXCLUDED.source_label, "
                                    "imported_by = EXCLUDED.imported_by, "
                                    "imported_at = EXCLUDED.imported_at",
                                    (
                                        m.exp_id, m.variant_key, m.day, m.exposures, m.primary_conversions,
                                        m.guardrail_official_share_bps, m.guardrail_refund_bps,
                                        m.source_label, actor, now,
                                    ),
                                )
                            else:
                                self._metrics[(m.exp_id, m.variant_key, m.day)] = replace(
                                    m, imported_by=actor, imported_at=now,
                                )
                        count = len(validated)
                        note = f"metrics_rows={count}"
                        self._record_audit(now, actor, "metrics_import", safe_ref, "success", note)
                        auth.store.append_audit(AuditEvent(
                            now, AuditAction.EXPERIMENT_METRICS_IMPORT, actor,
                            result=AuditResult.SUCCESS, experiment_ref=safe_ref,
                            experiment_reason=note,
                        ))
        if rejection is not None:
            raise rejection
        return count


def _render_experiments_page(
    session: Session,
    *,
    experiments: tuple[ExperimentRecord, ...],
    filters: dict[str, str],
    official_venues_count: int,
    delivery_configured: bool,
    blocked_audits: tuple[ExperimentAuditEntry, ...],
    all_audits: tuple[ExperimentAuditEntry, ...] | None,
) -> Response:
    can_propose = session.role in EXPERIMENT_PROPOSE_ROLES
    state_opts = {"all": "全部状态", **EXPERIMENT_STATE_LABELS}
    surface_opts = {"all": "全部实验面", **ALLOWED_EXPERIMENT_SURFACES}
    plat_opts = {"all": "全部平台", **PLATFORM_LABELS}

    filter_html = (
        f'<form class="panel exp-filters" method="get" action="{PATH}" aria-label="筛选实验列表">'
        f'<label>状态<select name="state">{pages.select_options(state_opts, filters["state"])}</select></label>'
        f'<label>实验面<select name="surface">{pages.select_options(surface_opts, filters["surface"])}</select></label>'
        f'<label>平台<select name="platform">{pages.select_options(plat_opts, filters["platform"])}</select></label>'
        f'<div class="exp-filter-actions"><button type="submit">筛选</button>'
        f'<a class="mg-reset-link" href="{PATH}">重置</a></div></form>'
    )

    rows_html = []
    for e in experiments:
        detail_url = f"{PATH}/{escape(e.exp_id, quote=True)}"
        st_cls = (
            "pk-badge-ok" if e.state in ("running", "approved")
            else "pk-badge-danger" if e.state in ("killed", "rejected")
            else "pk-badge-warn" if e.state == "pending_review"
            else "pk-badge-neutral"
        )
        rows_html.append(
            '<tr>'
            f'<td data-label="实验标识与标题"><strong>{escape(e.title)}</strong>'
            f'<div class="fc-sub"><code>{escape(e.experiment_key)}</code> · <code>{escape(e.exp_id[:12])}</code></div></td>'
            f'<td data-label="实验面 / 平台">{escape(ALLOWED_EXPERIMENT_SURFACES.get(e.surface, e.surface))}'
            f'<div class="fc-sub">{escape(PLATFORM_LABELS.get(e.platform, e.platform))} · {e.traffic_bps / 100:.1f}% 流量</div></td>'
            f'<td data-label="状态"><span class="pk-badge {st_cls}">{escape(EXPERIMENT_STATE_LABELS.get(e.state, e.state))}</span>'
            f'<div class="fc-sub">{escape(e.start_date.isoformat())} ~ {escape(e.end_date.isoformat())}</div></td>'
            f'<td data-label="四眼主体">提案 <code>{escape(e.author)}</code>'
            f'<div class="fc-sub">复核 <code>{escape(e.reviewer or "待审")}</code></div></td>'
            f'<td data-label="详情"><a class="kb-detail-link" href="{detail_url}">查看 / 审批 →</a></td>'
            '</tr>'
        )
    table_html = (
        '<section class="panel table-panel exp-section" aria-label="中立 AB 实验注册表">'
        f'<div class="fc-count"><strong>实验注册表（共 {len(experiments)} 项）</strong> · '
        f'官方独家零佣金阻断墙已加载 <strong>{official_venues_count}</strong> 处场馆</div>'
        '<div class="wb-table-scroll"><table class="exp-stack-table"><thead><tr>'
        '<th scope="col">实验标识与标题</th><th scope="col">实验面 / 平台</th>'
        '<th scope="col">状态与周期</th><th scope="col">四眼主体</th><th scope="col">操作</th>'
        f'</tr></thead><tbody>{"".join(rows_html) or "<tr><td colspan=\"5\">当前暂无已备案的合规 AB 实验。</td></tr>"}'
        '</tbody></table></div></section>'
    )

    blocked_rows = "".join(
        f'<tr><td data-label="时间戳">{b.timestamp}</td>'
        f'<td data-label="提案人"><code>{escape(b.actor)}</code></td>'
        f'<td data-label="阻断规则"><code>{escape(b.guard_rule_code or "adr0018_guard")}</code></td>'
        f'<td data-label="原因">{escape(b.reason or "—")}</td></tr>'
        for b in blocked_audits
    ) or '<tr><td colspan="4">暂无违规实验拦截记录。</td></tr>'
    blocked_section = (
        '<section class="panel table-panel exp-section" aria-label="ADR-0018 违规实验拦截记录">'
        '<div class="fc-count"><strong>ADR-0018 违规实验拦截记录（只追加）</strong> · 物理隔离墙挡回的所有佣金/返佣/导流提案</div>'
        '<div class="wb-table-scroll"><table class="exp-stack-table"><thead><tr>'
        '<th scope="col">时间戳</th><th scope="col">提案人</th><th scope="col">阻断规则码</th><th scope="col">脱敏阻断详情</th>'
        f'</tr></thead><tbody>{blocked_rows}</tbody></table></div></section>'
    )

    propose_html = (
        f'<section class="panel exp-tool"><h2>提交新 AB 实验提案（四层 ADR-0018 强校验）</h2>'
        '<p class="muted">遵循 <code>g2c-experiment-proposal.1</code>；提交后进入 <code>pending_review</code>，须由另一名复核人（四眼原则）审批；涉及佣金/收益权重或 30+ 处官方场馆返佣链接将当场阻断（HTTP 422）并写入不可篡改拦截审计。</p>'
        f'<form method="post" action="{PROPOSE_PATH}">{pages.csrf_field(session.csrf)}'
        '<label>实验提案 JSON<textarea name="payload" rows="8" required placeholder=\'{"schema_version":"g2c-experiment-proposal.1",...}\'></textarea></label>'
        '<label>提案审计理由（必填）<input name="reason" maxlength="240" required></label>'
        '<button type="submit">校验并提交提案</button></form></section>'
        if can_propose else ""
    )

    audit_section = ""
    if all_audits is not None:
        a_rows = "".join(
            f'<tr><td data-label="时间戳">{a.timestamp}</td>'
            f'<td data-label="操作人"><code>{escape(a.actor)}</code></td>'
            f'<td data-label="动作"><code>{escape(a.action)}</code></td>'
            f'<td data-label="引用"><code>{escape(a.target_ref)}</code></td>'
            f'<td data-label="结果"><code>{escape(a.outcome)}</code></td>'
            f'<td data-label="理由">{escape(a.reason or "—")}</td></tr>'
            for a in all_audits
        ) or '<tr><td colspan="6">暂无实验台审计记录。</td></tr>'
        audit_section = (
            '<section class="panel table-panel exp-section" aria-label="实验台全量审计日志">'
            '<div class="fc-count"><strong>实验台审计日志</strong>（只追加不可篡改）</div>'
            '<div class="wb-table-scroll"><table class="exp-stack-table"><thead><tr>'
            '<th scope="col">时间戳</th><th scope="col">操作人</th><th scope="col">动作</th>'
            '<th scope="col">引用</th><th scope="col">结果</th><th scope="col">理由</th>'
            f'</tr></thead><tbody>{a_rows}</tbody></table></div></section>'
        )

    delivery_badge = (
        '<span class="pk-badge pk-badge-ok">OPS-EXPERIMENTS.1 已接入</span>'
        if delivery_configured
        else '<span class="pk-badge pk-badge-warn">交付通道未接入（激活默认 fail-closed）</span>'
    )
    body = (
        '<section class="exp-page">'
        '<div class="pk-heading"><div>'
        '<div class="pk-kicker">jtadmin 3.0 · ADR-0018 佣金物理隔离 AB 实验台</div>'
        '<h1>ADR-0018 中立 AB 实验台</h1>'
        '<p class="muted">四层物理隔离（Schema + 递归规范化扫描 + PostgreSQL Trigger + 四眼审批）· 严禁佣金/加价排序 · 严禁对 30+ 处官方场馆挂载返佣链接</p>'
        '</div>'
        '<div class="mg-head-actions">'
        f'{delivery_badge}'
        f'<a class="kb-json-link" href="{SUMMARY_JSON_PATH}">summary.json</a>'
        '</div></div>'
        f'{filter_html}{table_html}{blocked_section}{propose_html}{audit_section}</section>'
    )
    return pages.page("ADR-0018 中立 AB 实验台", body, session=session)


def _render_experiment_detail(
    session: Session,
    *,
    record: ExperimentRecord,
    metrics: tuple[ExperimentMetricRow, ...],
    delivery_configured: bool,
) -> Response:
    can_approve = session.role in EXPERIMENT_APPROVE_ROLES and (
        record.surface not in ADMIN_APPROVE_ONLY_SURFACES or session.role in EXPERIMENT_RANKING_APPROVE_ROLES
    )
    can_kill = session.role in EXPERIMENT_KILL_ROLES
    can_metrics = session.role in EXPERIMENT_PROPOSE_ROLES

    # Aggregate exposures per variant (zero fake significance if total < MIN_SAMPLE_EXPOSURES).
    by_var: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    total_exposures = 0
    for m in metrics:
        by_var[m.variant_key][0] += m.exposures
        by_var[m.variant_key][1] += m.primary_conversions
        total_exposures += m.exposures

    if total_exposures < MIN_SAMPLE_EXPOSURES:
        metrics_banner = (
            f'<p class="notice" role="status">样本不足 / 暂无曝光数据（当前累计曝光 {total_exposures} &lt; {MIN_SAMPLE_EXPOSURES}），'
            '系统严禁渲染虚假提升率或伪造统计显著性。</p>'
        )
    else:
        metrics_banner = f'<p class="muted">累计有效脱敏曝光 {total_exposures:,} 次（以下仅展示真实导入转化率，不伪造置信区间）。</p>'

    metric_rows = "".join(
        f'<tr><td data-label="分组"><code>{escape(vk)}</code></td>'
        f'<td data-label="累计曝光">{vals[0]:,}</td>'
        f'<td data-label="主指标转化">{vals[1]:,}</td>'
        f'<td data-label="观测转化率">{escape(f"{(vals[1] * 100.0 / vals[0]):.2f}%" if vals[0] >= MIN_SAMPLE_EXPOSURES else "样本不足")}</td></tr>'
        for vk, vals in sorted(by_var.items())
    ) or '<tr><td colspan="4">暂无已导入聚合指标。</td></tr>'

    actions_parts: list[str] = []
    if record.state == "pending_review":
        if can_approve and record.author != session.username:
            actions_parts.append(
                f'<form class="panel exp-action-form" method="post" action="{PATH}/{escape(record.exp_id, quote=True)}/decide">'
                f'{pages.csrf_field(session.csrf)}'
                '<h3>四眼复核决策</h3>'
                '<label>审批意见（必填）<input name="review_note" maxlength="240" required></label>'
                '<div class="buttons">'
                '<button type="submit" name="decision" value="approve">批准提案</button>'
                '<button type="submit" name="decision" value="reject" class="danger">驳回提案</button>'
                '</div></form>'
            )
        elif record.author == session.username:
            actions_parts.append(
                f'<form class="panel exp-action-form" method="post" action="{PATH}/{escape(record.exp_id, quote=True)}/decide">'
                f'{pages.csrf_field(session.csrf)}'
                '<h3>等待另一名复核人（四眼原则：提案人不可自批）</h3>'
                '<label>撤销理由（必填）<input name="review_note" maxlength="240" required></label>'
                '<button type="submit" name="decision" value="cancel" class="secondary">撤销提案</button></form>'
            )
    elif record.state == "approved" and can_approve:
        act_note = (
            "" if delivery_configured
            else '<p class="muted">提示：当前未接入 <code>OPS-EXPERIMENTS.1</code> 交付通道，点击激活将严格返回 503（fail-closed）。</p>'
        )
        actions_parts.append(
            f'<form class="panel exp-action-form" method="post" action="{PATH}/{escape(record.exp_id, quote=True)}/activate">'
            f'{pages.csrf_field(session.csrf)}'
            f'<h3>激活上线</h3>{act_note}'
            '<label>上线审计理由（必填）<input name="reason" maxlength="240" required></label>'
            '<button type="submit">重检 ADR-0018 并激活上线</button></form>'
        )
    elif record.state in ("running", "paused") and can_kill:
        actions_parts.append(
            f'<form class="panel exp-action-form" method="post" action="{PATH}/{escape(record.exp_id, quote=True)}/kill">'
            f'{pages.csrf_field(session.csrf)}'
            '<h3>一键熔断（Kill Switch · 100% 回退 control）</h3>'
            '<label><input type="checkbox" name="confirm" value="1" required> 我确认立即熔断本实验并全量回退至 control</label>'
            '<label>熔断理由（必填）<input name="reason" maxlength="240" required></label>'
            '<button type="submit" class="danger">执行一键熔断</button></form>'
        )

    metrics_import_form = (
        f'<section class="panel exp-tool"><h2>导入脱敏聚合效果指标（零 PII）</h2>'
        f'<form method="post" action="{PATH}/{escape(record.exp_id, quote=True)}/metrics/import">'
        f'{pages.csrf_field(session.csrf)}'
        '<label>指标 JSON<textarea name="payload" rows="5" required placeholder=\'{"rows":[{"variant_key":"control","day":"2027-01-06","exposures":200,"primary_conversions":24,"source_label":"telemetry-daily"}]}\'></textarea></label>'
        '<button type="submit">导入聚合指标</button></form></section>'
        if can_metrics else ""
    )

    pretty_cfg = json.dumps(record.config_json, ensure_ascii=False, indent=2)
    body = (
        '<section class="exp-page">'
        f'<div class="kb-breadcrumb"><a href="{PATH}">‹ 返回实验台列表</a></div>'
        '<div class="pk-heading"><div>'
        f'<div class="pk-kicker">实验详情 · {escape(ALLOWED_EXPERIMENT_SURFACES.get(record.surface, record.surface))}</div>'
        f'<h1>{escape(record.title)}</h1>'
        f'<p class="muted"><code>{escape(record.experiment_key)}</code> · <code>{escape(record.exp_id)}</code> · '
        f'状态 <strong>{escape(EXPERIMENT_STATE_LABELS.get(record.state, record.state))}</strong></p>'
        '</div></div>'
        '<section class="panel exp-section"><h2>核心配置与四眼合规核验</h2><dl class="kb-dl">'
        f'<dt>假设说明</dt><dd>{escape(record.hypothesis)}</dd>'
        f'<dt>平台 / 分桶 / 流量</dt><dd>{escape(PLATFORM_LABELS.get(record.platform, record.platform))} · <code>{escape(record.bucket_unit)}</code> · {record.traffic_bps / 100:.1f}%</dd>'
        f'<dt>实验周期</dt><dd>{escape(record.start_date.isoformat())} ~ {escape(record.end_date.isoformat())}</dd>'
        f'<dt>ADR-0018 锁定态</dt><dd><span class="pk-badge pk-badge-ok">neutrality_verified=true</span> '
        '<span class="pk-badge pk-badge-ok">uses_commission_features=false</span> '
        '<span class="pk-badge pk-badge-ok">targets_official_only_affiliate=false</span></dd>'
        f'<dt>提案 / 复核人</dt><dd>提案 <code>{escape(record.author)}</code> · 复核 <code>{escape(record.reviewer or "待审")}</code>'
        + (f"（{escape(record.review_note)}）" if record.review_note else "") + '</dd>'
        f'<dt>配置 SHA-256</dt><dd><code>{escape(record.config_sha256)}</code></dd>'
        '</dl></section>'
        + "".join(actions_parts)
        + '<section class="panel table-panel exp-section"><h2>聚合效果观测（脱敏只读）</h2>'
        f'{metrics_banner}'
        '<div class="wb-table-scroll"><table class="exp-stack-table"><thead><tr>'
        '<th scope="col">分组</th><th scope="col">累计曝光</th><th scope="col">主指标转化</th><th scope="col">观测转化率</th>'
        f'</tr></thead><tbody>{metric_rows}</tbody></table></div></section>'
        f'{metrics_import_form}'
        '<section class="panel exp-section"><h2>不可变配置快照（config_json）</h2>'
        f'<pre class="kb-pre">{escape(pretty_cfg)}</pre></section>'
        '</section>'
    )
    return pages.page(f"{record.title} · 中立实验台", body, session=session)


def register_experiments_console(
    app: FastAPI,
    auth: Auth,
    origin: str,
    *,
    client: ExperimentsClient | None,
    store: ExperimentsStore,
) -> None:
    """Attach `/admin/experiments*` routes to the workbench FastAPI app."""
    from .app import read_form, session_token

    @app.get(PATH)
    def experiments_index(request: Request) -> Response:
        rejection: Exception | None = None
        with auth.store.locked(), store._lock:
            session = auth.require_session(session_token(request))
            now = int(auth.clock())
            if session.role not in EXPERIMENT_READ_ROLES:
                auth.store.append_audit(AuditEvent(now, AuditAction.VIEW, session.username, result=AuditResult.DENIED))
                rejection = AccessDenied()
        if rejection is not None:
            raise rejection

        params = request.query_params
        if len(params.multi_items()) != len(params) or set(params) - {"state", "surface", "platform", "page"}:
            raise HTTPException(400, "筛选参数无效。")
        state = params.get("state", "all").strip() or "all"
        surface = params.get("surface", "all").strip() or "all"
        platform = params.get("platform", "all").strip() or "all"
        if state != "all" and state not in EXPERIMENT_STATES:
            raise HTTPException(400, "状态筛选无效。")
        if surface != "all" and surface not in ALLOWED_EXPERIMENT_SURFACES:
            raise HTTPException(400, "实验面筛选无效。")
        if platform != "all" and platform not in PLATFORMS:
            raise HTTPException(400, "平台筛选无效。")

        venues = load_official_only_venues(store._knowledge_root)
        with auth.store.locked(), store._lock:
            auth.store.append_audit(AuditEvent(now, AuditAction.VIEW, session.username))
            exps = store.list_experiments(state=state, surface=surface, platform=platform)
            blocked = store.recent_audit(limit=30, guard_blocked_only=True)
            audits = store.recent_audit(limit=30) if session.role in AUDIT_READ_ROLES else None
        return _render_experiments_page(
            session,
            experiments=exps,
            filters={"state": state, "surface": surface, "platform": platform},
            official_venues_count=len(venues),
            delivery_configured=client is not None,
            blocked_audits=blocked,
            all_audits=audits,
        )

    @app.get(SUMMARY_JSON_PATH)
    def experiments_summary_json(request: Request) -> Response:
        rejection: Exception | None = None
        with auth.store.locked(), store._lock:
            session = auth.require_session(session_token(request))
            now = int(auth.clock())
            if session.role not in EXPERIMENT_READ_ROLES:
                auth.store.append_audit(AuditEvent(now, AuditAction.VIEW, session.username, result=AuditResult.DENIED))
                rejection = AccessDenied()
        if rejection is not None:
            raise rejection
        if len(request.query_params) > 0:
            raise HTTPException(400, "不支持的查询参数。")
        venues = load_official_only_venues(store._knowledge_root)
        with auth.store.locked(), store._lock:
            auth.store.append_audit(AuditEvent(now, AuditAction.VIEW, session.username))
            exps = store.list_experiments(limit=500)
            blocked = store.recent_audit(limit=100, guard_blocked_only=True)
        by_state: dict[str, int] = defaultdict(int)
        for e in exps:
            by_state[e.state] += 1
        return JSONResponse({
            "version": "g2c-experiments-summary.1",
            "as_of": china_today(now),
            "delivery_configured": client is not None,
            "official_only_venues_protected": len(venues),
            "total_experiments": len(exps),
            "by_state": dict(by_state),
            "guard_blocked_recent_count": len(blocked),
        })

    @app.get(PATH + "/{exp_id}")
    def experiment_detail(exp_id: str, request: Request) -> Response:
        # Auth ALWAYS runs before validating path exp_id format.
        rejection: Exception | None = None
        with auth.store.locked(), store._lock:
            session = auth.require_session(session_token(request))
            now = int(auth.clock())
            if session.role not in EXPERIMENT_READ_ROLES:
                auth.store.append_audit(AuditEvent(now, AuditAction.VIEW, session.username, result=AuditResult.DENIED))
                rejection = AccessDenied()
        if rejection is not None:
            raise rejection
        if len(request.query_params) > 0:
            raise HTTPException(400, "不支持的查询参数。")
        if not HEX32_RE.fullmatch(exp_id):
            raise HTTPException(400, "实验 ID 格式无效。")
        with auth.store.locked(), store._lock:
            rec = store.get(exp_id)
            if rec is None:
                raise HTTPException(404, "未找到该实验记录。")
            auth.store.append_audit(AuditEvent(now, AuditAction.VIEW, session.username))
            metrics = store.list_metrics(exp_id)
        return _render_experiment_detail(
            session, record=rec, metrics=metrics, delivery_configured=client is not None,
        )

    @app.post(PROPOSE_PATH)
    async def experiment_propose(request: Request) -> Response:
        fields = await read_form(request, origin, ("payload", "reason", "csrf"), limit=MAX_PROPOSAL_BYTES * 2)
        token = session_token(request)

        def execute() -> Response:
            rejection: Exception | None = None
            with auth.store.locked():
                session = auth.require_session(token, csrf=fields["csrf"])
            try:
                rec = store.propose(
                    auth, session.username, session.role,
                    raw_payload=fields["payload"],
                    reason=fields["reason"],
                )
            except AccessDenied as exc:
                rejection = exc
            except ExperimentComplianceError as exc:
                rejection = HTTPException(422, f"ADR-0018 合规硬阻断（{exc.rule_code}）：{exc.detail}")
            except ExperimentConflict as exc:
                rejection = HTTPException(409, f"实验标识冲突：{exc}")
            except ExperimentError as exc:
                rejection = HTTPException(400, f"实验提案参数无效：{exc}")
            if rejection is not None:
                raise rejection
            return RedirectResponse(f"{PATH}/{rec.exp_id}", status_code=303)

        return await to_thread(execute)

    @app.post(PATH + "/{exp_id}/decide")
    async def experiment_decide(exp_id: str, request: Request) -> Response:
        fields = await read_form(request, origin, ("decision", "review_note", "csrf"))
        token = session_token(request)

        def execute() -> Response:
            # Auth ALWAYS runs before validating path exp_id format.
            rejection: Exception | None = None
            with auth.store.locked():
                session = auth.require_session(token, csrf=fields["csrf"])
            try:
                store.decide(
                    auth, session.username, session.role,
                    exp_id, fields["decision"].strip(), fields["review_note"],
                )
            except AccessDenied as exc:
                rejection = exc
            except ExperimentConflict as exc:
                rejection = HTTPException(409, f"状态冲突：{exc}")
            except ExperimentError as exc:
                status_code = 404 if str(exc) == "experiment_not_found" else 400
                rejection = HTTPException(status_code, f"复核失败：{exc}")
            if rejection is not None:
                raise rejection
            return RedirectResponse(f"{PATH}/{exp_id}", status_code=303)

        return await to_thread(execute)

    @app.post(PATH + "/{exp_id}/activate")
    async def experiment_activate(exp_id: str, request: Request) -> Response:
        fields = await read_form(request, origin, ("reason", "csrf"))
        token = session_token(request)

        def execute() -> Response:
            rejection: Exception | None = None
            with auth.store.locked():
                session = auth.require_session(token, csrf=fields["csrf"])
            try:
                store.activate(
                    auth, session.username, session.role,
                    exp_id, fields["reason"], client=client,
                )
            except AccessDenied as exc:
                rejection = exc
            except ExperimentComplianceError as exc:
                rejection = HTTPException(422, f"激活前合规重检阻断（{exc.rule_code}）：{exc.detail}")
            except ExperimentsUnavailable as exc:
                rejection = HTTPException(503, f"实验交付通道未接入或暂不可用（fail-closed）：{exc}")
            except ExperimentConflict as exc:
                rejection = HTTPException(409, f"状态不允许激活：{exc}")
            except ExperimentError as exc:
                status_code = 404 if str(exc) == "experiment_not_found" else 400
                rejection = HTTPException(status_code, f"激活失败：{exc}")
            if rejection is not None:
                raise rejection
            return RedirectResponse(f"{PATH}/{exp_id}", status_code=303)

        return await to_thread(execute)

    @app.post(PATH + "/{exp_id}/kill")
    async def experiment_kill(exp_id: str, request: Request) -> Response:
        fields = await read_form(request, origin, ("confirm", "reason", "csrf"))
        token = session_token(request)

        def execute() -> Response:
            rejection: Exception | None = None
            with auth.store.locked():
                session = auth.require_session(token, csrf=fields["csrf"])
            try:
                store.kill(
                    auth, session.username, session.role,
                    exp_id, confirm=fields["confirm"].strip(), reason=fields["reason"], client=client,
                )
            except AccessDenied as exc:
                rejection = exc
            except ExperimentsUnavailable as exc:
                rejection = HTTPException(503, f"熔断读回失败：{exc}")
            except ExperimentConflict as exc:
                rejection = HTTPException(409, f"当前状态无需熔断：{exc}")
            except ExperimentError as exc:
                status_code = 404 if str(exc) == "experiment_not_found" else 400
                rejection = HTTPException(status_code, f"熔断失败：{exc}")
            if rejection is not None:
                raise rejection
            return RedirectResponse(f"{PATH}/{exp_id}", status_code=303)

        return await to_thread(execute)

    @app.post(PATH + "/{exp_id}/metrics/import")
    async def experiment_metrics_import(exp_id: str, request: Request) -> Response:
        fields = await read_form(request, origin, ("payload", "csrf"), limit=MAX_METRICS_BYTES * 2)
        token = session_token(request)

        def execute() -> Response:
            rejection: Exception | None = None
            with auth.store.locked():
                session = auth.require_session(token, csrf=fields["csrf"])
            try:
                store.import_metrics(auth, session.username, session.role, exp_id, fields["payload"])
            except AccessDenied as exc:
                rejection = exc
            except ExperimentError as exc:
                status_code = 404 if str(exc) == "experiment_not_found" else 400
                rejection = HTTPException(status_code, f"指标导入失败：{exc}")
            if rejection is not None:
                raise rejection
            return RedirectResponse(f"{PATH}/{exp_id}", status_code=303)

        return await to_thread(execute)
