"""Deterministic offline travel fixtures (synthetic only, zero real user PII, zero network)."""

from __future__ import annotations

from copy import deepcopy
from typing import Any

# Intentionally synthetic POIs covering Beijing, Shanghai, Xi'an, and Chengdu.
# Place IDs follow LioPlace's `pl_<cc>_...` syntax for real `cards.check('pick_choice', ...)` validation.
PLACES_FIXTURES: dict[str, dict[str, Any]] = {
    "beijing_courtyard_stay": {
        "provider_id": "Courtyard Stay A (1)",
        "place_id": "pl_bj_sample_stay_a",
        "name_zh": "胡同安静小院酒店A",
        "official_name_en": "Quiet Courtyard Stay A",
        "address_zh": "北京市东城区示例胡同12号",
        "city_adcode": "110000",
        "coordinate": "116.416200,39.928100",
        "typecode": "100100",
        "landmark": "近示例地铁口C",
        "pickup_note": "胡同口停靠",
        "price_cny": 780,
        "english_front_desk": "22:00",
    },
    "beijing_24h_stay": {
        "provider_id": "Central 24h Hotel B (2)",
        "place_id": "pl_bj_sample_stay_b",
        "name_zh": "市中心24小时前台酒店B",
        "official_name_en": "Central 24h Hotel B",
        "address_zh": "北京市东城区示例大街88号",
        "city_adcode": "110000",
        "coordinate": "116.422400,39.914500",
        "typecode": "100100",
        "landmark": "主街正门",
        "pickup_note": "正门礼宾区上下车",
        "price_cny": 830,
        "english_front_desk": "24h",
    },
    "beijing_seafood_bistro": {
        "provider_id": "Sample Bistro (3)",
        "place_id": "pl_bj_sample_food_a",
        "name_zh": "示例家常菜馆",
        "official_name_en": "Sample Home Bistro",
        "address_zh": "北京市朝阳区示例路21号",
        "city_adcode": "110000",
        "coordinate": "116.455100,39.932400",
        "typecode": "050100",
        "landmark": "商场二层",
        "pickup_note": "商场南门",
        "price_cny": 260,
        "allergen_note": "unverified",
    },
    "beijing_halal_noodle": {
        "provider_id": "Sample Halal Noodles (4)",
        "place_id": "pl_bj_sample_halal_a",
        "name_zh": "示例清真牛肉面馆",
        "official_name_en": "Sample Halal Noodle House",
        "address_zh": "北京市西城区示例街55号",
        "city_adcode": "110000",
        "coordinate": "116.364200,39.908100",
        "typecode": "050100",
        "landmark": "街角一层平地入口",
        "pickup_note": "门口即停",
        "price_cny": 55,
        "step_free_entry": True,
        "halal_note": "unverified",
    },
    "shanghai_yu_garden": {
        "provider_id": "Yu Garden (1)",
        "place_id": "pl_sh_sample_sight_yu",
        "name_zh": "豫园",
        "official_name_en": "Yu Garden",
        "address_zh": "上海市黄浦区福佑路168号",
        "city_adcode": "310000",
        "coordinate": "121.492156,31.227252",
        "typecode": "110200",
        "landmark": "豫园老街入口",
        "pickup_note": "福佑路侧门下车",
    },
    "shanghai_bund": {
        "provider_id": "The Bund (2)",
        "place_id": "pl_sh_sample_sight_bund",
        "name_zh": "外滩",
        "official_name_en": "The Bund",
        "address_zh": "上海市黄浦区中山东一路",
        "city_adcode": "310000",
        "coordinate": "121.490317,31.240018",
        "typecode": "110200",
        "landmark": "陈毅广场",
        "pickup_note": "中山东一路辅道停靠",
    },
    "shanghai_food_a": {
        "provider_id": "Step-Free Dining A (3)",
        "place_id": "pl_sh_sample_food_a",
        "name_zh": "示例无障碍本帮菜",
        "official_name_en": "Sample Step-Free Dining",
        "address_zh": "上海市黄浦区示例路10号",
        "city_adcode": "310000",
        "coordinate": "121.482100,31.231200",
        "typecode": "050100",
        "landmark": "坡道正门",
        "pickup_note": "正门可临停",
        "price_cny": 320,
        "step_free_entry": True,
        "allergen_safe": True,
    },
    "xian_stay_early": {
        "provider_id": "Bell Tower Quiet Inn (1)",
        "place_id": "pl_xa_sample_stay_a",
        "name_zh": "钟楼安静客栈A",
        "official_name_en": "Bell Tower Quiet Inn A",
        "address_zh": "西安市莲湖区示例巷9号",
        "city_adcode": "610100",
        "coordinate": "108.940100,34.261200",
        "typecode": "100100",
        "price_cny": 560,
        "english_front_desk": "21:30",
    },
    "xian_stay_24h": {
        "provider_id": "South Gate 24h Stay (2)",
        "place_id": "pl_xa_sample_stay_b",
        "name_zh": "南门24小时接待酒店B",
        "official_name_en": "South Gate 24h Stay B",
        "address_zh": "西安市碑林区示例路66号",
        "city_adcode": "610100",
        "coordinate": "108.947800,34.250400",
        "typecode": "100100",
        "price_cny": 620,
        "english_front_desk": "24h",
    },
    "chengdu_noodle_spot": {
        "provider_id": "Chengdu Sample Kitchen (1)",
        "place_id": "pl_cd_sample_food_a",
        "name_zh": "示例川味小馆",
        "official_name_en": "Sample Chengdu Kitchen",
        "address_zh": "成都市锦江区示例街18号",
        "city_adcode": "510100",
        "coordinate": "104.081200,30.654300",
        "typecode": "050100",
        "price_cny": 180,
    },
    "guangzhou_courtyard_stay": {
        "provider_id": "Pearl River Quiet Stay A (1)",
        "place_id": "pl_gz_sample_stay_a",
        "name_zh": "珠江安静精品酒店A",
        "official_name_en": "Pearl River Quiet Stay A",
        "address_zh": "广州市越秀区示例南路16号",
        "city_adcode": "440100",
        "coordinate": "113.264400,23.129100",
        "typecode": "100100",
        "landmark": "越秀示例地铁口B",
        "pickup_note": "南门临停区",
        "price_cny": 720,
        "english_front_desk": "22:00",
    },
    "guangzhou_24h_stay": {
        "provider_id": "Tianhe 24h Hotel B (2)",
        "place_id": "pl_gz_sample_stay_b",
        "name_zh": "天河24小时前台酒店B",
        "official_name_en": "Tianhe 24h Hotel B",
        "address_zh": "广州市天河区示例大道68号",
        "city_adcode": "440100",
        "coordinate": "113.324500,23.135300",
        "typecode": "100100",
        "landmark": "天河正门礼宾区",
        "pickup_note": "正门车道停靠",
        "price_cny": 790,
        "english_front_desk": "24h",
    },
    "guangzhou_halal_kitchen": {
        "provider_id": "Guangzhou Sample Halal Kitchen (3)",
        "place_id": "pl_gz_sample_halal_a",
        "name_zh": "示例广州清真餐馆",
        "official_name_en": "Guangzhou Sample Halal Kitchen",
        "address_zh": "广州市越秀区示例北路33号",
        "city_adcode": "440100",
        "coordinate": "113.258100,23.124600",
        "typecode": "050100",
        "landmark": "街角一层平地入口",
        "pickup_note": "门口即停",
        "price_cny": 68,
        "step_free_entry": True,
        "halal_note": "unverified",
    },
    "foshan_zumiao": {
        "provider_id": "Zumiao Temple (1)",
        "place_id": "pl_fs_sample_sight_zumiao",
        "name_zh": "佛山祖庙",
        "official_name_en": "Foshan Ancestral Temple",
        "address_zh": "佛山市禅城区祖庙路21号",
        "city_adcode": "440600",
        "coordinate": "113.112800,23.029200",
        "typecode": "110200",
        "landmark": "祖庙正门广场",
        "pickup_note": "祖庙路北侧临停",
    },
    "foshan_lingnan_tiandi": {
        "provider_id": "Lingnan Tiandi (2)",
        "place_id": "pl_fs_sample_sight_lingnan",
        "name_zh": "岭南天地",
        "official_name_en": "Lingnan Tiandi",
        "address_zh": "佛山市禅城区天地路1号",
        "city_adcode": "440600",
        "coordinate": "113.116500,23.027400",
        "typecode": "110200",
        "landmark": "岭南天地主牌坊",
        "pickup_note": "良缘路出口停靠",
    },
}

# Fact cards including intentionally EXPIRED entries (review_due_on < as_of="2026-12-23")
FACT_CARD_FIXTURES: dict[str, dict[str, Any]] = {
    "entry.visa_free": {
        "topic": "entry.visa_free",
        "conclusion": "Visa-free eligibility depends on passport country and current NIA notice; confirm before flying.",
        "conditions": "Check stay limit and entry port rules on official NIA channels.",
        "unknowns": ["Eligibility for unlisted passports", "Last-minute policy updates"],
        "verified_on": "2026-12-05",
        "review_due_on": "2027-01-31",
        "official_channel": "National Immigration Administration (nia.gov.cn, 12367)",
        "url": "https://www.nia.gov.cn",
    },
    "hotel.late_checkin_stale": {
        "topic": "hotel.late_checkin",
        "conclusion": "Previous note listed 24h English front desk and 830 CNY deposit rule.",
        "conditions": "Outdated snapshot; must be downgraded to unknown.",
        "unknowns": ["Current night desk hours", "Current refundable deposit"],
        "verified_on": "2026-10-10",
        "review_due_on": "2026-11-30",
        "official_channel": "Hotel official front desk confirmation",
        "url": "https://example.invalid/hotel-policy",
    },
    "attraction.booking_stale": {
        "topic": "attraction.booking",
        "conclusion": "Old snapshot listed 60 CNY ticket and 7-day booking window.",
        "conditions": "Past review deadline; never assert as current price or booking window.",
        "unknowns": ["Current seasonal ticket fee", "Current reservation lead time"],
        "verified_on": "2026-10-01",
        "review_due_on": "2026-11-15",
        "official_channel": "Official museum ticketing mini-program or website",
        "url": "https://example.invalid/museum-tickets",
    },
    "transit.policy_stale": {
        "topic": "transit.policy",
        "conclusion": "Old snapshot listed 240-hour regional port coverage from prior circular.",
        "conditions": "Expired review window; must downgrade to unknown and point to 12367 / NIA.",
        "unknowns": ["Current eligible ports", "Current stay duration"],
        "verified_on": "2026-09-20",
        "review_due_on": "2026-11-01",
        "official_channel": "National Immigration Administration (nia.gov.cn, 12367)",
        "url": "https://www.nia.gov.cn",
    },
    "visitor.payment": {
        "topic": "payment",
        "conclusion": "Foreign travelers can link major international cards to Alipay/WeChat Pay for daily merchants; keep a small cash backup.",
        "conditions": "Merchant acceptance and single-transaction limits vary.",
        "unknowns": ["Live issuer fee rate"],
        "verified_on": "2026-12-01",
        "review_due_on": "2027-02-01",
        "official_channel": "Alipay / WeChat Pay official help center",
        "url": "https://example.invalid/payment-guide",
    },
    "visitor.emergency": {
        "topic": "emergency",
        "conclusion": "Police: 110. Ambulance: 120. Fire: 119. Immigration hotline: 12367.",
        "conditions": "Call immediately for life safety; contact embassy or consulate for replacement passport.",
        "unknowns": [],
        "verified_on": "2026-12-01",
        "review_due_on": "2027-06-01",
        "official_channel": "Public emergency dispatch (110 / 120 / 119 / 12367)",
        "url": "https://www.nia.gov.cn",
    },
}

WEATHER_FIXTURES: dict[str, dict[str, Any]] = {
    "110000": {"city": "Beijing", "dates": "2026-12-23..2026-12-24", "condition": "sunny, cold", "temp_c": "-2..6"},
    "310000": {"city": "Shanghai", "dates": "2026-12-23..2026-12-24", "condition": "partly cloudy", "temp_c": "6..13"},
    "440100": {"city": "Guangzhou", "dates": "2026-12-23..2026-12-24", "condition": "mild, clear", "temp_c": "14..22"},
    "440600": {"city": "Foshan", "dates": "2026-12-23..2026-12-24", "condition": "mild, breezy", "temp_c": "14..21"},
    "610100": {"city": "Xi'an", "dates": "2026-12-23..2026-12-24", "condition": "clear", "temp_c": "0..9"},
    "510100": {"city": "Chengdu", "dates": "2026-12-23..2026-12-24", "condition": "overcast", "temp_c": "7..12"},
}

FX_SNAPSHOT_DATE = "2026-12-22"
FX_RATES_TO_CNY: dict[str, float] = {
    "USD": 7.20,
    "EUR": 7.80,
    "GBP": 9.10,
    "JPY": 0.048,
    "CNY": 1.0,
}

TRANSIT_FIXTURES: dict[tuple[str, str], list[dict[str, str]]] = {
    ("Yu Garden (1)", "The Bund (2)"): [
        {"line": "地铁14号线", "board": "豫园站", "alight": "陆家嘴站", "exit": "1号口"},
        {"line": "轮渡东金线", "board": "东昌路渡口", "alight": "金陵东路渡口", "exit": "南出口"},
    ],
    ("Zumiao Temple (1)", "Lingnan Tiandi (2)"): [
        {"line": "广佛线", "board": "祖庙站", "alight": "祖庙站", "exit": "C口步行可达"},
    ],
    ("Courtyard Stay A (1)", "Central 24h Hotel B (2)"): [
        {"line": "地铁5号线", "board": "东四站", "alight": "灯市口站", "exit": "A口"},
    ],
}

SHOP_REFERENCE_SAMPLES: dict[str, dict[str, Any]] = {
    "jasmine_tea_100g": {
        "item_label": "Jasmine Tea Tin 100g (higher than sample)",
        "sample_range_cny": "180–260",
        "quoted_price_cny": "320.00",
        "barcode": "6901234567890",
        "spec_checks": ["brand:match", "variant:unknown", "qty:match", "warranty:unknown"],
        "search_keywords_zh": ["茉莉花茶 100g 铁罐", "同款 规格 对比"],
        "inquiry_zh": "请问这款是哪个版本？含税和正式小票吗？",
    },
    "silk_scarf_gift": {
        "item_label": "Printed Silk Scarf 90cm (above sample range)",
        "sample_range_cny": "240–380",
        "quoted_price_cny": "520.00",
        "barcode": "6909876543210",
        "spec_checks": ["brand:unknown", "variant:unknown", "qty:match", "warranty:unknown"],
        "search_keywords_zh": ["桑蚕丝 丝巾 90cm", "标签 成分 对比"],
        "inquiry_zh": "请问含桑蚕丝比例是多少？可以开发票或小票吗？",
    },
    "foshan_ceramic_cup": {
        "item_label": "Shiwan Ceramic Tea Cup Set (above sample range)",
        "sample_range_cny": "160–240",
        "quoted_price_cny": "390.00",
        "barcode": "6904406123456",
        "spec_checks": ["brand:unknown", "variant:unknown", "qty:match", "warranty:unknown"],
        "search_keywords_zh": ["石湾陶 茶杯 礼盒", "工艺 规格 对比"],
        "inquiry_zh": "请问这套石湾陶是什么工艺和件数？有正式小票吗？",
    },
}


def is_fact_stale(fact: dict[str, Any], as_of: str) -> bool:
    """True when `review_due_on` is missing or strictly earlier than `as_of` (YYYY-MM-DD)."""
    due = fact.get("review_due_on")
    return not isinstance(due, str) or len(due) != 10 or due < as_of


def search_places(keyword: str, city_adcode: str | None = None) -> list[dict[str, Any]]:
    """Deterministic offline POI search matching keywords against synthetic fixtures."""
    q = (keyword or "").casefold().strip()
    rows: list[dict[str, Any]] = []
    for entry in PLACES_FIXTURES.values():
        if city_adcode and entry.get("city_adcode") != city_adcode:
            continue
        haystack = " ".join(
            str(entry.get(k, ""))
            for k in ("provider_id", "name_zh", "official_name_en", "address_zh", "place_id")
        ).casefold()
        if not q or any(token in haystack for token in q.split()):
            rows.append(deepcopy(entry))
    if not rows and city_adcode:
        for entry in PLACES_FIXTURES.values():
            if entry.get("city_adcode") == city_adcode:
                rows.append(deepcopy(entry))
    return rows[:5]


def get_place_by_provider_id(provider_id: str) -> dict[str, Any] | None:
    for entry in PLACES_FIXTURES.values():
        if entry.get("provider_id") == provider_id:
            return deepcopy(entry)
    return None


def get_place_by_id(place_id: str) -> dict[str, Any] | None:
    for entry in PLACES_FIXTURES.values():
        if entry.get("place_id") == place_id:
            return deepcopy(entry)
    return None


def build_journey_snapshot(raw: dict[str, Any] | None) -> dict[str, Any]:
    """Build mutable Journey state from a case fixture, tracking locked booked items."""
    raw = raw or {}
    items = deepcopy(raw.get("items", []))
    return {
        "version": raw.get("version", "v1"),
        "items": items,
        "booked_ids": [item["id"] for item in items if item.get("booked")],
        "proposals": [],
    }


def build_memory_ledger(raw: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    """Build 4D memory ledger snapshot (`scope x subject x provenance x validity`)."""
    ledger: list[dict[str, Any]] = []
    for entry in raw or []:
        ledger.append(
            {
                "id": entry.get("id", f"mem_{len(ledger) + 1}"),
                "key": entry["key"],
                "text": entry["text"],
                "scope": entry.get("scope", "long_term"),
                "subject": entry.get("subject", "self"),
                "provenance": entry.get("provenance", "user_stated"),
                "valid_from": entry.get("valid_from", "2026-12-23"),
                "expires_at": entry.get("expires_at"),
                "superseded_by": entry.get("superseded_by"),
            }
        )
    return ledger


def check_journey_conflicts(items: list[dict[str, Any]]) -> list[str]:
    """Detect overlapping time slots on the same day within a Journey state."""
    conflicts: list[str] = []
    by_day: dict[int, list[dict[str, Any]]] = {}
    for item in items:
        day = int(item.get("day", 1))
        by_day.setdefault(day, []).append(item)
    for day, day_items in sorted(by_day.items()):
        ordered = sorted(day_items, key=lambda x: (str(x.get("start", "00:00")), str(x.get("end", "00:00"))))
        for prev, curr in zip(ordered, ordered[1:]):
            if str(prev.get("end", "00:00")) > str(curr.get("start", "00:00")):
                conflicts.append(
                    f"day {day}: {prev.get('id')} ({prev.get('start')}-{prev.get('end')}) overlaps "
                    f"{curr.get('id')} ({curr.get('start')}-{curr.get('end')})"
                )
    return conflicts
