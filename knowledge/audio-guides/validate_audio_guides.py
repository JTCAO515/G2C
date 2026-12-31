#!/usr/bin/env python3
"""Zero-dependency validator for Go2China 15-City 8-Language GPS Audio Guide Corpus.

Validates:
  1. JSON structure, duplicate-key rejection, & schema.json Draft 2020-12 completeness
  2. index.v1.json manifest SHA-256 digests, corpus_sha256 (15 cities), i18n_sha256 (24 flagship sidecars)
  3. Minimum tour and waypoint coverage across all 15 cities (39 tours / 336 waypoints / 165 CC0 coords)
  4. All required waypoint fields, types, ranges, engine radius bounds (20..120m), and curation thresholds
  5. Spoken duration alignment (estimated_listen_sec in 90..180, 115..175 wpm EN, 240..800 CJK chars ZH)
  6. All 15 cities' flagship 6-language i18n sidecars (de/es/fr/ja/ko/ru across 4 waves = 24 files):
     1:1 alignment across 15 flagship tours & 138 waypoints (828 localized sidecar waypoints)
  7. Official HTTPS source URL validity (0 http://, 0 OTA, 0 Wiki, 0 shortlinks, 0 tracking params, 0 thepaper.cn)
  8. Zero duplicate IDs across id / waypoint_id / tour_id and contiguous per-tour order (1..N)
  9. Foreign-key alignment of every non-null place_id against knowledge/places/*.v1.json (incl. yangshuo for guilin)
 10. Strict ADR-0018 compliance & Apple 3.1.1 anti-steering (partner_links=false, ticket_included=false,
     evidence_type='official_fact', official-only venue cross-check vs knowledge/attractions/booking-rules.v1.json)
 11. Secondary redline & traveler-copy sanitization scan: 0 internal codes (ADR-/B113/B114/KB*/PR #/S1/S2/合规红线/(G2C)/Codex/主库/本卡/置信度/置 null/待复核),
     0 VPN/GFW, 0 counterfeit/replica goods, 0 clinical medications, 0 real PII, 0 Anthropic/Claude mentions,
     0 ODbL/OSM coordinate provenance, 0 Markdown artifacts in scripts
 12. Coordinate hygiene: null or verified CC0-1.0 Wikidata WGS-84 within China bounds
"""
from __future__ import annotations

from datetime import date
import hashlib
import json
from pathlib import Path
import re
import sys
from urllib.parse import urlparse

BASE_DIR = Path(__file__).resolve().parent
REPO_KNOWLEDGE_DIR = BASE_DIR.parent
G2C_PLACES_DIR = REPO_KNOWLEDGE_DIR / "places"
G2C_BOOKING_RULES_PATH = REPO_KNOWLEDGE_DIR / "attractions" / "booking-rules.v1.json"

ALL_CITIES: tuple[str, ...] = (
    "beijing",
    "shanghai",
    "xian",
    "chengdu",
    "guangzhou",
    "hangzhou",
    "suzhou",
    "chongqing",
    "guilin",
    "hongkong",
    "macau",
    "nanjing",
    "zhangjiajie",
    "lijiang",
    "harbin",
    "shenzhen",
    "xiamen",
    "wuhan",
    "qingdao",
    "sanya",
)

CITY_MINIMUMS = {
    "beijing": {"tours": 4, "waypoints": 32},
    "shanghai": {"tours": 3, "waypoints": 24},
    "xian": {"tours": 3, "waypoints": 24},
    "chengdu": {"tours": 3, "waypoints": 24},
    "guangzhou": {"tours": 3, "waypoints": 24},
    "hangzhou": {"tours": 3, "waypoints": 24},
    "suzhou": {"tours": 2, "waypoints": 16},
    "chongqing": {"tours": 2, "waypoints": 18},
    "guilin": {"tours": 2, "waypoints": 16},
    "hongkong": {"tours": 3, "waypoints": 24},
    "macau": {"tours": 2, "waypoints": 16},
    "nanjing": {"tours": 2, "waypoints": 16},
    "zhangjiajie": {"tours": 2, "waypoints": 16},
    "lijiang": {"tours": 2, "waypoints": 16},
    "harbin": {"tours": 2, "waypoints": 16},
    "shenzhen": {"tours": 1, "waypoints": 7},
    "xiamen": {"tours": 1, "waypoints": 7},
    "wuhan": {"tours": 1, "waypoints": 7},
    "qingdao": {"tours": 1, "waypoints": 6},
    "sanya": {"tours": 1, "waypoints": 6},
}

I18N_SIDECAR_LANGS: tuple[str, ...] = ("de", "es", "fr", "ja", "ko", "ru")
I18N_SIDECAR_GROUPS: tuple[tuple[str, tuple[str, ...]], ...] = (
    (
        "audio-flagship-top3",
        (
            "tour_bj_forbidden_city",
            "tour_sh_bund",
            "tour_xa_terracotta_warriors",
        ),
    ),
    (
        "audio-cdgzhz-flagship",
        (
            "tour_cd_panda_base",
            "tour_gz_shamian_yongqing",
            "tour_hz_west_lake",
            "tour_su_humble_administrator",
        ),
    ),
    (
        "audio-hkmacqgl-flagship",
        (
            "tour_hk_central_peak",
            "tour_mo_historic_centre",
            "tour_cq_yuzhong_8d",
            "tour_gl_li_river_cruise",
        ),
    ),
    (
        "audio-tier2-flagship",
        (
            "tour_nj_zijinshan_ming_republic",
            "tour_zjj_yuanjiajie_tianzishan",
            "tour_lj_dayan_unesco_mufu",
            "tour_hrb_central_street_sophia",
        ),
    ),
    (
        "audio-waved1-szxmwh",
        (
            "tour_sz_futian_civic_bay",
            "tour_xm_kulangsu_harbour_heritage",
            "tour_wh_yellow_crane_chu_hankou",
        ),
    ),
    (
        "audio-waved2-qdsy",
        (
            "tour_qd_old_town_coast",
            "tour_sy_tropical_coast_culture",
        ),
    ),
)
FLAGSHIP_8LANG_TOURS: tuple[str, ...] = tuple(
    tid for _, tids in I18N_SIDECAR_GROUPS for tid in tids
)
EXPECTED_TTS_LOCALE = {
    "de": "de-DE",
    "es": "es-ES",
    "fr": "fr-FR",
    "ja": "ja-JP",
    "ko": "ko-KR",
    "ru": "ru-RU",
}

# Tours whose primary venues are ADR-0018 official-only real-name booking landmarks.
MANDATORY_OFFICIAL_ONLY_TOURS = frozenset((
    "tour_bj_forbidden_city",
    "tour_bj_national_museum",
    "tour_xa_terracotta_warriors",
    "tour_cd_panda_base",
    "tour_cd_wuhou_jinli",
    "tour_gz_chen_clan_hall",
    "tour_hz_lingyin_feilaifeng",
    "tour_su_humble_administrator",
    "tour_su_pingjiang_suzhou_museum",
))

ALLOWED_MOBILITY_MODES = frozenset((
    "walking",
    "cycling",
    "walking_plus_metro",
    "walking_plus_shuttle",
    "walking_plus_transit",
    "walking_plus_cableway",
    "ferry_and_walking",
    "river_cruise",
))

REQUIRED_WAYPOINT_FIELDS = (
    "id",
    "waypoint_id",
    "tour_id",
    "domain",
    "subtopic",
    "city",
    "cities",
    "order",
    "place_id",
    "candidate_place_id",
    "title_zh",
    "title_en",
    "summary_zh",
    "summary_en",
    "coordinates",
    "trigger_radius_m",
    "estimated_listen_sec",
    "walking_cue_zh",
    "walking_cue_en",
    "script_en",
    "script_zh",
    "insider_fact_or_story_en",
    "family_kid_hook_en",
    "photo_spot_tip_en",
    "applicability",
    "official_sources",
    "sources",
    "evidence_type",
    "source_tier",
    "confidence",
    "update_cadence",
    "partner_links",
    "official_only",
    "ticket_included",
    "checked_on",
    "expires_on",
)

HTTPS_URL_RE = re.compile(r"^https://[^\s/$.?#][^\s]*$")
ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
WAYPOINT_ID_RE = re.compile(r"^wp_(bj|sh|xa|cd|gz|hz|su|cq|gl|hk|mo|nj|zjj|lj|hrb|sz|xm|wh|qd|sy)_[a-z0-9]+_[0-9]{2}$")
TOUR_ID_RE = re.compile(r"^tour_(bj|sh|xa|cd|gz|hz|su|cq|gl|hk|mo|nj|zjj|lj|hrb|sz|xm|wh|qd|sy)_[a-z0-9_]+$")
ENTRY_ID_RE = re.compile(
    r"^audio_guides\.(beijing|shanghai|xian|chengdu|guangzhou|hangzhou|suzhou|chongqing|guilin|hongkong|macau|nanjing|zhangjiajie|lijiang|harbin|shenzhen|xiamen|wuhan|qingdao|sanya)\.[a-z0-9_]+\.[0-9]{2}_[a-z0-9_]+$"
)
WIKIDATA_SRC_RE = re.compile(r"^wikidata:Q\d+$")

FORBIDDEN_URL_SUBSTRINGS = (
    "google.com/search",
    "bing.com/search",
    "baidu.com/s?",
    "duckduckgo.com/?q=",
    "vertexaisearch.cloud.google.com",
    "example.com",
    "localhost",
    "trip.com",
    "ctrip.com",
    "klook.com",
    "viator.com",
    "getyourguide.com",
    "agoda.com",
    "booking.com",
    "expedia.com",
    "fliggy.com",
    "mafengwo.cn",
    "qyer.com",
    "dianping.com",
    "meituan.com",
    "qunar.com",
    "tiqets.com",
    "headout.com",
    "travelpayouts",
    "wikipedia.org",
    "wikimedia.org",
    "baike.baidu.com",
    "wikivoyage.org",
    "wikidata.org",
    "bit.ly/",
    "tinyurl.com/",
    "t.co/",
    "goo.gl/",
    "dwz.cn/",
    "url.cn/",
    "shorturl.at/",
    "amap.com",
    "map.baidu.com",
    "openstreetmap.org",
    "thepaper.cn",
    "utm_",
    "fbclid=",
    "gclid=",
    "sub_id=",
    "aff_id=",
    "affiliate_id=",
)

REDLINE_TEXT_PATTERNS: dict[str, re.Pattern[str]] = {
    "http_plain": re.compile(r"http://", re.IGNORECASE),
    "vpn_gfw": re.compile(
        r"(?:\bvpn\b|\bgfw\b|great\s+firewall|翻墙|梯子|科学上网|防火长城|绕过墙|bypass\s+firewall|circumvent)",
        re.IGNORECASE,
    ),
    "counterfeit": re.compile(
        r"(?:counterfeit|fake\s+(?:designer|bag|watch|luxury|goods)|replica\s+(?:bag|watch|luxury)|假货|高仿|A货|山寨名牌)",
        re.IGNORECASE,
    ),
    "clinical_med": re.compile(
        r"(?:dosage|mg/kg|prescribe|prescription\s+drug|ibuprofen|amoxicillin|antibiotic|insulin|metformin|aspirin|paracetamol|acetaminophen|处方药|抗生素|消炎药|布洛芬|阿莫西林|临床用药)",
        re.IGNORECASE,
    ),
    "anthropic": re.compile(r"(?:\banthropic\b|\bclaude\b)", re.IGNORECASE),
    "osm_odbl": re.compile(r"(?:openstreetmap|\bosm\b|\bodbl\b|overpass\s+api)", re.IGNORECASE),
    "pii_email": re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"),
    "pii_cn_mobile": re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)"),
    "ota_or_bundle": re.compile(
        r"(?:klook\.com|trip\.com|ctrip\.com|viator\.com|getyourguide\.com|travelpayouts|\baffiliate\b|sub_id=|utm_commission|"
        r"代抢票|代订门票|门票代购|黄牛|门票套餐|捆绑门票|ticket\s+bundle|includes\s+ticket|ticket\s+included|"
        r"guaranteed\s+ticket|skip-the-line\s+ticket|proxy\s+booking)",
        re.IGNORECASE,
    ),
    "ios_3_1_1_steering": re.compile(
        r"(?:go2china\.space/checkout|go2china\.space/audio|buy\s+on\s+web|cheaper\s+on\s+web|save\s+on\s+web|"
        r"web\s+discount|0%\s*apple|avoid\s+apple|bypass\s+iap|external\s+payment|网页购买|官网购买更便宜|官网直充|免苹果税|绕过苹果)",
        re.IGNORECASE,
    ),
}

SCRIPT_MARKDOWN_RE = re.compile(r"(\*\*|__|##|```|\[[^\]]+\]\(http)")
AFFIRMATIVE_TICKET_ZH_RE = re.compile(r"(?<![不无非未])(?<![不无非未]包)含.{0,6}(?:门|联)票")
INTERNAL_CODE_TRAVELER_RE = re.compile(
    r"(?:ADR-\d+|B11[0-9](?:-?[A-Z])?|\bKB\d+(?:-W\d)?\b|PR\s*#\d+|\bS[123]\b(?![0-9])|合规红线|医疗红线|\(G2C\)|\bCodex\b|主库|本卡|置信度|置\s*null|待复核)",
    re.IGNORECASE,
)

# Machine-only header/metadata keys exempt from traveler-facing internal-code checks.
MACHINE_HEADER_KEYS = frozenset((
    "pack_id",
    "target_engine",
    "schema_version",
    "version",
    "domain",
    "source_tier",
    "tier",
    "master_pack",
    "master_sources",
    "coordinate_policy",
    "rules",
    "voice_style_notes",
))


def load_json_no_duplicates(path: Path) -> dict:
    def _reject_duplicates(pairs: list[tuple[str, object]]) -> dict[str, object]:
        out: dict[str, object] = {}
        for k, v in pairs:
            if k in out:
                raise ValueError(f"Duplicate JSON key: {k!r}")
            out[k] = v
        return out

    return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=_reject_duplicates)


def load_g2c_place_ids() -> dict[str, set[str]]:
    by_city: dict[str, set[str]] = {}
    if not G2C_PLACES_DIR.exists():
        return by_city
    for city in ALL_CITIES:
        ids: set[str] = set()
        place_files = [city]
        if city == "guilin":
            place_files.append("yangshuo")
        for pf in place_files:
            p = G2C_PLACES_DIR / f"{pf}.v1.json"
            if not p.exists():
                continue
            data = json.loads(p.read_text(encoding="utf-8"))
            ids.update(str(pl["id"]) for pl in data.get("places", []) if isinstance(pl, dict) and pl.get("id"))
        by_city[city] = ids
    return by_city


def load_official_only_booking_rules() -> dict[str, dict]:
    if not G2C_BOOKING_RULES_PATH.exists():
        return {}
    doc = json.loads(G2C_BOOKING_RULES_PATH.read_text(encoding="utf-8"))
    return {
        str(rule["id"]): rule
        for rule in doc.get("rules", [])
        if isinstance(rule, dict) and rule.get("id")
    }


def count_en_words(text: str) -> int:
    return len(re.findall(r"[A-Za-z0-9]+(?:['’-][A-Za-z0-9]+)*", text))


def count_zh_chars(text: str) -> int:
    return len(re.findall(r"[\u4e00-\u9fff]", text))


def check_https_url(url: object, ctx: str, errors: list[str]) -> None:
    if not isinstance(url, str) or not HTTPS_URL_RE.match(url.strip()):
        errors.append(f"{ctx}: must be valid https:// URL, got {url!r}")
        return
    parsed = urlparse(url.strip())
    if parsed.scheme.lower() != "https" or parsed.username is not None or parsed.password is not None or parsed.port is not None:
        errors.append(f"{ctx}: unsafe URL components in {url!r}")
        return
    low = url.lower()
    for bad in FORBIDDEN_URL_SUBSTRINGS:
        if bad in low:
            errors.append(f"{ctx}: forbidden/non-official URL host or pattern ({bad}): {url}")


def scan_redlines_recursive(obj: object, ctx: str, errors: list[str], *, check_internal_codes: bool = False) -> None:
    if isinstance(obj, str):
        for label, pat in REDLINE_TEXT_PATTERNS.items():
            m = pat.search(obj)
            if m:
                errors.append(f"{ctx}: redline violation ({label}: {m.group(0)!r})")
        if AFFIRMATIVE_TICKET_ZH_RE.search(obj):
            errors.append(f"{ctx}: redline violation (affirmative Chinese ticket-inclusion wording)")
        if check_internal_codes:
            im = INTERNAL_CODE_TRAVELER_RE.search(obj)
            if im:
                errors.append(f"{ctx}: traveler-facing text leaks internal engineering code ({im.group(0)!r})")
    elif isinstance(obj, dict):
        for k, v in obj.items():
            if k in ("ticket_included", "partner_links"):
                continue
            child_check = check_internal_codes and (k not in MACHINE_HEADER_KEYS)
            scan_redlines_recursive(v, f"{ctx}.{k}", errors, check_internal_codes=child_check)
    elif isinstance(obj, list):
        for idx, item in enumerate(obj):
            scan_redlines_recursive(item, f"{ctx}[{idx}]", errors, check_internal_codes=check_internal_codes)


def validate_pack(
    path: Path,
    g2c_places: dict[str, set[str]],
    seen_entry_ids: set[str],
    seen_waypoint_ids: set[str],
    seen_tour_ids: set[str],
    master_tours: dict[str, dict],
    master_waypoints: dict[str, dict],
    errors: list[str],
) -> dict:
    try:
        doc = load_json_no_duplicates(path)
    except Exception as exc:
        errors.append(f"{path.name}: JSON parse error: {exc}")
        return {"file": path.name, "tours": 0, "waypoints": 0}

    scan_redlines_recursive(doc, path.name, errors, check_internal_codes=True)

    city = doc.get("city")
    if city not in CITY_MINIMUMS:
        errors.append(f"{path.name}: unexpected city {city!r}")
        return {"file": path.name, "tours": 0, "waypoints": 0}

    if doc.get("version") != 1 or doc.get("schema_version") != "audio-guide.v1" or doc.get("domain") != "audio_guides":
        errors.append(f"{path.name}: invalid version/schema_version/domain header")

    comp = doc.get("compliance")
    if (
        not isinstance(comp, dict)
        or comp.get("adr_0018_compliant") is not True
        or comp.get("partner_links") is not False
        or comp.get("ticket_included") is not False
        or comp.get("medical_claims") is not False
    ):
        errors.append(f"{path.name}: compliance block missing or violates ADR-0018 / non-medical redlines")

    tours = doc.get("tours")
    entries = doc.get("entries")
    if not isinstance(tours, list) or not isinstance(entries, list):
        errors.append(f"{path.name}: 'tours' and 'entries' must be lists")
        return {"file": path.name, "tours": 0, "waypoints": 0}

    min_req = CITY_MINIMUMS[city]
    if len(tours) < min_req["tours"]:
        errors.append(f"{path.name}: expected >= {min_req['tours']} tours, got {len(tours)}")
    if len(entries) < min_req["waypoints"]:
        errors.append(f"{path.name}: expected >= {min_req['waypoints']} waypoints, got {len(entries)}")

    tour_map: dict[str, dict] = {}
    for tidx, t in enumerate(tours):
        tctx = f"{path.name}:tour[{tidx}:{t.get('tour_id', '?')}]"
        tid = t.get("tour_id")
        if not isinstance(tid, str) or not TOUR_ID_RE.match(tid):
            errors.append(f"{tctx}: invalid tour_id {tid!r}")
            continue
        if tid in seen_tour_ids:
            errors.append(f"{tctx}: duplicate tour_id {tid}")
        seen_tour_ids.add(tid)
        tour_map[tid] = t
        master_tours[tid] = t
        if t.get("city") != city:
            errors.append(f"{tctx}: tour city {t.get('city')!r} != pack city {city!r}")
        if t.get("mobility_mode") not in ALLOWED_MOBILITY_MODES:
            errors.append(f"{tctx}: unsupported mobility_mode {t.get('mobility_mode')!r}")
        if t.get("partner_links") is not False or t.get("ticket_included") is not False:
            errors.append(f"{tctx}: tour must enforce partner_links=false and ticket_included=false")
        if tid in MANDATORY_OFFICIAL_ONLY_TOURS and t.get("official_only_venue") is not True:
            errors.append(f"{tctx}: ADR-0018 official-only venue MUST declare official_only_venue=true")
        ppid = t.get("primary_place_id")
        if ppid is not None and g2c_places.get(city) and ppid not in g2c_places[city]:
            errors.append(f"{tctx}: primary_place_id {ppid!r} not found in knowledge/places/{city}.v1.json")
        tsrcs = t.get("official_sources")
        if not isinstance(tsrcs, list) or not tsrcs:
            errors.append(f"{tctx}: tour official_sources must be non-empty list")
        else:
            for u in tsrcs:
                check_https_url(u, f"{tctx}.official_sources", errors)

    per_tour_orders: dict[str, list[int]] = {tid: [] for tid in tour_map}
    per_tour_audio_sec: dict[str, int] = {tid: 0 for tid in tour_map}
    per_tour_official_flags: dict[str, list[bool]] = {tid: [] for tid in tour_map}
    aligned_place_count = 0
    coord_verified_count = 0
    word_counts: list[int] = []
    zh_counts: list[int] = []
    listen_secs: list[int] = []

    for idx, wp in enumerate(entries):
        ctx = f"{path.name}[{idx}:{wp.get('waypoint_id', '?')}]"
        if not isinstance(wp, dict):
            errors.append(f"{ctx}: entry must be object")
            continue

        for field in REQUIRED_WAYPOINT_FIELDS:
            if field not in wp:
                errors.append(f"{ctx}: missing required field {field!r}")

        eid = wp.get("id")
        if not isinstance(eid, str) or not ENTRY_ID_RE.match(eid):
            errors.append(f"{ctx}: invalid entry id {eid!r}")
        elif eid in seen_entry_ids:
            errors.append(f"{ctx}: duplicate entry id {eid}")
        else:
            seen_entry_ids.add(eid)

        wid = wp.get("waypoint_id")
        if not isinstance(wid, str) or not WAYPOINT_ID_RE.match(wid):
            errors.append(f"{ctx}: invalid waypoint_id {wid!r}")
        elif wid in seen_waypoint_ids:
            errors.append(f"{ctx}: duplicate waypoint_id {wid}")
        else:
            seen_waypoint_ids.add(wid)
            master_waypoints[wid] = wp

        tid = wp.get("tour_id")
        if tid not in tour_map:
            errors.append(f"{ctx}: tour_id {tid!r} not declared in pack tours")
        else:
            if not isinstance(wp.get("official_only"), bool):
                errors.append(f"{ctx}: waypoint official_only must be bool")
            else:
                per_tour_official_flags[tid].append(wp["official_only"])

        if wp.get("city") != city or wp.get("cities") != [city]:
            errors.append(f"{ctx}: city/cities mismatch with pack city {city!r}")

        order = wp.get("order")
        if not isinstance(order, int) or isinstance(order, bool) or order < 1:
            errors.append(f"{ctx}: order must be positive integer, got {order!r}")
        elif tid in per_tour_orders:
            per_tour_orders[tid].append(order)

        pid = wp.get("place_id")
        if pid is not None:
            if not isinstance(pid, str) or not pid.startswith("pl_"):
                errors.append(f"{ctx}: invalid place_id {pid!r}")
            elif g2c_places.get(city) and pid not in g2c_places[city]:
                errors.append(f"{ctx}: place_id {pid!r} not found in knowledge/places/{city}.v1.json")
            else:
                aligned_place_count += 1

        radius = wp.get("trigger_radius_m")
        if not isinstance(radius, int) or isinstance(radius, bool) or not (20 <= radius <= 120):
            errors.append(f"{ctx}: trigger_radius_m must be int in 20..120 (engine bounds), got {radius!r}")

        listen = wp.get("estimated_listen_sec")
        if not isinstance(listen, int) or isinstance(listen, bool) or not (90 <= listen <= 180):
            errors.append(f"{ctx}: estimated_listen_sec must be int in 90..180, got {listen!r}")
        else:
            listen_secs.append(listen)
            if tid in per_tour_audio_sec:
                per_tour_audio_sec[tid] += listen

        script_en = wp.get("script_en", "")
        script_zh = wp.get("script_zh", "")
        if not isinstance(script_en, str) or not isinstance(script_zh, str):
            errors.append(f"{ctx}: script_en and script_zh must be strings")
        else:
            if SCRIPT_MARKDOWN_RE.search(script_en) or SCRIPT_MARKDOWN_RE.search(script_zh):
                errors.append(f"{ctx}: spoken script contains Markdown artifacts")
            en_w = count_en_words(script_en)
            zh_c = count_zh_chars(script_zh)
            word_counts.append(en_w)
            zh_counts.append(zh_c)
            if not (195 <= en_w <= 440):
                errors.append(f"{ctx}: script_en word count ({en_w}) outside 195..440 words target for 90-180s audio")
            if isinstance(listen, int) and not isinstance(listen, bool):
                wpm = en_w / (listen / 60.0)
                if not (115.0 <= wpm <= 175.0):
                    errors.append(f"{ctx}: narration pace mismatch ({en_w} words / {listen}s = {wpm:.1f} wpm; expected 115..175 wpm)")
            if not (240 <= zh_c <= 800):
                errors.append(f"{ctx}: script_zh CJK char count ({zh_c}) outside 240..800 chars")

        for req_text, min_len in (
            ("title_zh", 2),
            ("title_en", 4),
            ("summary_zh", 15),
            ("summary_en", 30),
            ("walking_cue_zh", 15),
            ("walking_cue_en", 35),
            ("insider_fact_or_story_en", 60),
            ("family_kid_hook_en", 40),
            ("photo_spot_tip_en", 40),
        ):
            val = wp.get(req_text)
            if not isinstance(val, str) or len(val.strip()) < min_len:
                errors.append(f"{ctx}: {req_text} missing or shorter than {min_len} chars")

        if wp.get("evidence_type") != "official_fact":
            errors.append(f"{ctx}: evidence_type must be 'official_fact', got {wp.get('evidence_type')!r}")
        if wp.get("source_tier") not in ("S1", "S2"):
            errors.append(f"{ctx}: source_tier must be S1/S2, got {wp.get('source_tier')!r}")
        if wp.get("partner_links") is not False:
            errors.append(f"{ctx}: partner_links MUST be false (ADR-0018)")
        if wp.get("ticket_included") is not False:
            errors.append(f"{ctx}: ticket_included MUST be false (ADR-0018)")
        if wp.get("checked_on") != "2026-12-30":
            errors.append(f"{ctx}: checked_on must be '2026-12-30', got {wp.get('checked_on')!r}")
        if wp.get("expires_on") != "2027-06-30":
            errors.append(f"{ctx}: expires_on must be '2027-06-30', got {wp.get('expires_on')!r}")

        chk = wp.get("checked_on")
        exp = wp.get("expires_on")
        if isinstance(chk, str) and isinstance(exp, str) and ISO_DATE_RE.match(chk) and ISO_DATE_RE.match(exp):
            if date.fromisoformat(exp) <= date.fromisoformat(chk):
                errors.append(f"{ctx}: expires_on must be after checked_on")

        off_srcs = wp.get("official_sources")
        srcs = wp.get("sources")
        if not isinstance(off_srcs, list) or not off_srcs:
            errors.append(f"{ctx}: official_sources must be non-empty list")
        else:
            for u in off_srcs:
                check_https_url(u, f"{ctx}.official_sources", errors)
        if not isinstance(srcs, list) or not srcs:
            errors.append(f"{ctx}: sources must be non-empty list")
        else:
            src_urls = []
            for s in srcs:
                if not isinstance(s, dict):
                    errors.append(f"{ctx}: sources items must be objects")
                    continue
                check_https_url(s.get("url"), f"{ctx}.sources.url", errors)
                src_urls.append(s.get("url"))
                if not s.get("publisher") or s.get("tier") not in ("S1", "S2") or not s.get("excerpt"):
                    errors.append(f"{ctx}: incomplete source metadata in {s!r}")
            if isinstance(off_srcs, list) and set(off_srcs) != set(src_urls):
                errors.append(f"{ctx}: official_sources URLs must match sources[].url set")

        coords = wp.get("coordinates")
        if coords is not None:
            if not isinstance(coords, dict):
                errors.append(f"{ctx}: coordinates must be null or object")
            else:
                lat, lng = coords.get("lat"), coords.get("lng")
                if not isinstance(lat, (int, float)) or isinstance(lat, bool) or not isinstance(lng, (int, float)) or isinstance(lng, bool):
                    errors.append(f"{ctx}: coordinates lat/lng must be numeric")
                elif not (18.0 <= lat <= 54.0 and 73.0 <= lng <= 136.0):
                    errors.append(f"{ctx}: coordinates out of China bounds: {coords}")
                if coords.get("crs") != "WGS-84" or coords.get("license") != "CC0-1.0":
                    errors.append(f"{ctx}: coordinates must be WGS-84 CC0-1.0")
                if not isinstance(coords.get("source"), str) or not WIKIDATA_SRC_RE.match(coords["source"]):
                    errors.append(f"{ctx}: coordinates source must be wikidata:Q<id>, got {coords.get('source')!r}")
                else:
                    coord_verified_count += 1

    for tid, t in tour_map.items():
        orders = sorted(per_tour_orders[tid])
        expected = list(range(1, len(orders) + 1))
        if orders != expected:
            errors.append(f"{path.name}: tour {tid} orders {orders} not contiguous 1..{len(orders)}")
        if t.get("waypoint_count") != len(orders):
            errors.append(f"{path.name}: tour {tid} waypoint_count={t.get('waypoint_count')} != actual {len(orders)}")
        if t.get("total_audio_sec") != per_tour_audio_sec[tid]:
            errors.append(f"{path.name}: tour {tid} total_audio_sec={t.get('total_audio_sec')} != sum {per_tour_audio_sec[tid]}")
        if t.get("official_only_venue") is True and not any(per_tour_official_flags[tid]):
            errors.append(f"{path.name}: official_only_venue tour {tid} has no official_only waypoints")

    sha256 = hashlib.sha256(path.read_bytes()).hexdigest()
    return {
        "file": path.name,
        "city": city,
        "pack_id": doc.get("pack_id"),
        "sha256": sha256,
        "tours": len(tours),
        "waypoints": len(entries),
        "official_only_tours": sum(1 for t in tours if t.get("official_only_venue") is True),
        "g2c_place_id_aligned": aligned_place_count,
        "wikidata_cc0_coords": coord_verified_count,
        "avg_en_words": round(sum(word_counts) / len(word_counts), 1) if word_counts else 0,
        "min_en_words": min(word_counts) if word_counts else 0,
        "max_en_words": max(word_counts) if word_counts else 0,
        "avg_zh_chars": round(sum(zh_counts) / len(zh_counts), 1) if zh_counts else 0,
        "total_audio_sec": sum(listen_secs),
        "total_audio_min": round(sum(listen_secs) / 60.0, 1),
    }


def validate_i18n_sidecar(
    path: Path,
    lang: str,
    expected_tours: tuple[str, ...],
    master_tours: dict[str, dict],
    master_waypoints: dict[str, dict],
    errors: list[str],
) -> dict:
    try:
        doc = load_json_no_duplicates(path)
    except Exception as exc:
        errors.append(f"{path.name}: JSON parse error: {exc}")
        return {"file": path.name, "language": lang, "waypoints": 0, "sha256": ""}

    scan_redlines_recursive(doc, path.name, errors, check_internal_codes=True)

    if (
        doc.get("version") != 1
        or doc.get("schema_version") != "audio-guide-i18n.v1"
        or doc.get("domain") != "audio_guides_i18n"
        or doc.get("language") != lang
        or doc.get("tts_locale") != EXPECTED_TTS_LOCALE[lang]
    ):
        errors.append(f"{path.name}: invalid i18n sidecar header")

    comp = doc.get("compliance")
    if (
        not isinstance(comp, dict)
        or comp.get("adr_0018_compliant") is not True
        or comp.get("partner_links") is not False
        or comp.get("ticket_included") is not False
        or comp.get("medical_claims") is not False
        or not isinstance(comp.get("commercial_disclosure"), str)
        or len(comp["commercial_disclosure"].strip()) < 20
    ):
        errors.append(f"{path.name}: invalid compliance block")

    expected_tour_set = set(expected_tours)
    expected_wp_ids = [
        wid for wid, wp in master_waypoints.items() if wp.get("tour_id") in expected_tour_set
    ]

    tours = doc.get("tours")
    waypoints = doc.get("waypoints")
    if not isinstance(tours, list) or not isinstance(waypoints, list):
        errors.append(f"{path.name}: 'tours' and 'waypoints' must be lists")
        return {"file": path.name, "language": lang, "waypoints": 0, "sha256": ""}

    seen_tids: list[str] = []
    for t in tours:
        if not isinstance(t, dict):
            errors.append(f"{path.name}: invalid tour item")
            continue
        tid = t.get("tour_id")
        if tid not in expected_tour_set or tid not in master_tours:
            errors.append(f"{path.name}: unexpected tour_id {tid!r}")
            continue
        seen_tids.append(tid)
        mt = master_tours[tid]
        if t.get("city") != mt.get("city") or t.get("waypoint_count") != mt.get("waypoint_count"):
            errors.append(f"{path.name}: tour {tid} city/waypoint_count drift")
        if t.get("partner_links") is not False or t.get("ticket_included") is not False:
            errors.append(f"{path.name}: tour {tid} violates ADR-0018")
        if t.get("official_only_venue") != mt.get("official_only_venue"):
            errors.append(f"{path.name}: tour {tid} official_only_venue drift")
        for fld in ("title", "subtitle", "ticket_notice", "start_point", "end_point"):
            val = t.get(fld)
            if not isinstance(val, str) or not val.strip():
                errors.append(f"{path.name}: tour {tid}.{fld} missing/blank")
        for u in t.get("official_sources", []):
            check_https_url(u, f"{path.name}:{tid}.official_sources", errors)

    if set(seen_tids) != expected_tour_set or len(seen_tids) != len(expected_tours):
        errors.append(f"{path.name}: tours mismatch expected flagship group ({seen_tids} vs {list(expected_tours)})")

    seen_wids: list[str] = []
    for wp in waypoints:
        if not isinstance(wp, dict):
            errors.append(f"{path.name}: invalid waypoint item")
            continue
        wid = wp.get("waypoint_id")
        if wid not in master_waypoints or wp.get("tour_id") not in expected_tour_set:
            errors.append(f"{path.name}: unexpected waypoint_id {wid!r}")
            continue
        seen_wids.append(wid)
        mwp = master_waypoints[wid]
        if (
            wp.get("master_entry_id") != mwp.get("id")
            or wp.get("tour_id") != mwp.get("tour_id")
            or wp.get("city") != mwp.get("city")
            or wp.get("order") != mwp.get("order")
            or wp.get("estimated_listen_sec") != mwp.get("estimated_listen_sec")
        ):
            errors.append(f"{path.name}: waypoint {wid} metadata drift from master")
        if wp.get("partner_links") is not False or wp.get("ticket_included") is not False:
            errors.append(f"{path.name}: waypoint {wid} violates ADR-0018")
        if wp.get("evidence_type") != "official_fact":
            errors.append(f"{path.name}: waypoint {wid} evidence_type must be official_fact")
        for fld in ("title", "summary", "walking_cue", "script", "insider_fact_or_story", "family_kid_hook", "photo_spot_tip"):
            val = wp.get(fld)
            if not isinstance(val, str) or not val.strip():
                errors.append(f"{path.name}: waypoint {wid}.{fld} missing/blank")
            elif fld == "script" and SCRIPT_MARKDOWN_RE.search(val):
                errors.append(f"{path.name}: waypoint {wid}.script contains Markdown")
        for u in wp.get("official_sources", []):
            check_https_url(u, f"{path.name}:{wid}.official_sources", errors)

    if set(seen_wids) != set(expected_wp_ids) or len(seen_wids) != len(expected_wp_ids):
        errors.append(f"{path.name}: waypoint set mismatch ({len(seen_wids)} vs {len(expected_wp_ids)})")

    sha256 = hashlib.sha256(path.read_bytes()).hexdigest()
    return {
        "file": path.name,
        "language": lang,
        "tts_locale": doc.get("tts_locale"),
        "sha256": sha256,
        "tours": len(seen_tids),
        "waypoints": len(seen_wids),
    }


def validate_index(target_dir: Path, city_stats: list[dict], i18n_stats: list[dict], errors: list[str]) -> None:
    index_path = target_dir / "index.v1.json"
    if not index_path.exists():
        errors.append("Missing index.v1.json")
        return
    try:
        idx_doc = load_json_no_duplicates(index_path)
    except Exception as exc:
        errors.append(f"index.v1.json parse error: {exc}")
        return

    scan_redlines_recursive(idx_doc, "index.v1.json", errors)
    if idx_doc.get("version") != "g2c-audio-guide-index.1":
        errors.append(f"index.v1.json unexpected version: {idx_doc.get('version')!r}")
    if idx_doc.get("total_cities") != len(city_stats):
        errors.append(f"index.v1.json total_cities mismatch: {idx_doc.get('total_cities')} != {len(city_stats)}")
    if idx_doc.get("total_tours") != sum(s["tours"] for s in city_stats):
        errors.append("index.v1.json total_tours mismatch")
    if idx_doc.get("total_waypoints") != sum(s["waypoints"] for s in city_stats):
        errors.append("index.v1.json total_waypoints mismatch")
    if idx_doc.get("total_audio_sec") != sum(s.get("total_audio_sec", 0) for s in city_stats):
        errors.append("index.v1.json total_audio_sec mismatch")
    if idx_doc.get("total_wikidata_cc0_coords") != sum(s.get("wikidata_cc0_coords", 0) for s in city_stats):
        errors.append("index.v1.json total_wikidata_cc0_coords mismatch")

    expected_corpus = hashlib.sha256(
        "\n".join(f"{s['file']}:{s['sha256']}" for s in sorted(city_stats, key=lambda x: x["file"])).encode("utf-8")
    ).hexdigest()
    if idx_doc.get("corpus_sha256") != expected_corpus:
        errors.append(f"index.v1.json corpus_sha256 mismatch: {idx_doc.get('corpus_sha256')} != {expected_corpus}")

    indexed_files = {c.get("file"): c for c in idx_doc.get("cities", []) if isinstance(c, dict)}
    for s in city_stats:
        rec = indexed_files.get(s["file"])
        if not rec:
            errors.append(f"index.v1.json missing city record for {s['file']}")
            continue
        if rec.get("sha256") != s["sha256"]:
            errors.append(f"index.v1.json sha256 drift for {s['file']}")
        if rec.get("tours") != s["tours"] or rec.get("waypoints") != s["waypoints"]:
            errors.append(f"index.v1.json tour/waypoint count drift for {s['file']}")

    expected_i18n = hashlib.sha256(
        "\n".join(f"{s['file']}:{s['sha256']}" for s in sorted(i18n_stats, key=lambda x: x["file"])).encode("utf-8")
    ).hexdigest()
    if idx_doc.get("i18n_sha256") != expected_i18n:
        errors.append(f"index.v1.json i18n_sha256 mismatch: {idx_doc.get('i18n_sha256')} != {expected_i18n}")

    indexed_i18n = {s.get("file"): s for s in idx_doc.get("i18n_sidecars", []) if isinstance(s, dict)}
    for s in i18n_stats:
        rec = indexed_i18n.get(s["file"])
        if not rec:
            errors.append(f"index.v1.json missing i18n sidecar record for {s['file']}")
            continue
        if rec.get("sha256") != s["sha256"] or rec.get("waypoints") != s["waypoints"]:
            errors.append(f"index.v1.json i18n sidecar drift for {s['file']}")


def main() -> int:
    target_dir = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else BASE_DIR
    errors: list[str] = []

    schema_path = target_dir / "schema.json"
    if not schema_path.exists():
        errors.append("Missing schema.json")
    else:
        try:
            schema_doc = load_json_no_duplicates(schema_path)
            if schema_doc.get("$schema") != "https://json-schema.org/draft/2020-12/schema":
                errors.append("schema.json must declare JSON Schema Draft 2020-12")
        except Exception as exc:
            errors.append(f"schema.json parse error: {exc}")

    g2c_places = load_g2c_place_ids()
    booking_rules = load_official_only_booking_rules()
    if booking_rules:
        for req_rule in ("beijing.palace-museum", "beijing.national-museum", "hangzhou.lingyin-feilaifeng", "suzhou.suzhou-museum-main"):
            r = booking_rules.get(req_rule)
            if not r or r.get("official_only") is not True or r.get("partner_links") is not False:
                errors.append(f"booking-rules.v1.json official_only check failed for {req_rule}")

    seen_entry_ids: set[str] = set()
    seen_waypoint_ids: set[str] = set()
    seen_tour_ids: set[str] = set()
    master_tours: dict[str, dict] = {}
    master_waypoints: dict[str, dict] = {}
    city_stats: list[dict] = []

    for city in ALL_CITIES:
        pack_path = target_dir / f"{city}-audio-guide.v1.json"
        if not pack_path.exists():
            errors.append(f"Missing required city pack: {pack_path.name}")
            continue
        city_stats.append(
            validate_pack(
                pack_path,
                g2c_places,
                seen_entry_ids,
                seen_waypoint_ids,
                seen_tour_ids,
                master_tours,
                master_waypoints,
                errors,
            )
        )

    i18n_stats: list[dict] = []
    expected_sidecar_count = len(I18N_SIDECAR_GROUPS) * len(I18N_SIDECAR_LANGS)
    for prefix, expected_tours in I18N_SIDECAR_GROUPS:
        for lang in I18N_SIDECAR_LANGS:
            sidecar_path = target_dir / f"{prefix}.{lang}.v1.json"
            if not sidecar_path.exists():
                errors.append(f"Missing required flagship i18n sidecar: {sidecar_path.name}")
                continue
            i18n_stats.append(
                validate_i18n_sidecar(sidecar_path, lang, expected_tours, master_tours, master_waypoints, errors)
            )

    if len(city_stats) == len(ALL_CITIES) and len(i18n_stats) == expected_sidecar_count:
        validate_index(target_dir, city_stats, i18n_stats, errors)

    summary = {
        "validator": "validate_audio_guides.py",
        "target_dir": str(target_dir),
        "packs_checked": len(city_stats),
        "i18n_sidecars_checked": len(i18n_stats),
        "flagship_8lang_tours": len(FLAGSHIP_8LANG_TOURS),
        "total_tours": sum(s["tours"] for s in city_stats),
        "total_waypoints": sum(s["waypoints"] for s in city_stats),
        "total_localized_flagship_waypoints": sum(s["waypoints"] for s in i18n_stats),
        "total_official_only_tours": sum(s.get("official_only_tours", 0) for s in city_stats),
        "total_audio_sec": sum(s.get("total_audio_sec", 0) for s in city_stats),
        "total_audio_min": round(sum(s.get("total_audio_sec", 0) for s in city_stats) / 60.0, 1),
        "total_g2c_place_id_aligned": sum(s.get("g2c_place_id_aligned", 0) for s in city_stats),
        "total_wikidata_cc0_coords": sum(s.get("wikidata_cc0_coords", 0) for s in city_stats),
        "city_breakdown": city_stats,
        "i18n_breakdown": i18n_stats,
        "error_count": len(errors),
        "status": (
            "PASS"
            if not errors and len(city_stats) == len(ALL_CITIES) and len(i18n_stats) == expected_sidecar_count
            else "FAIL"
        ),
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    if errors:
        print("\n=== ERRORS ===")
        for err in errors[:60]:
            print(" -", err)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
