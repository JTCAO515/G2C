"""High-trust verified trajectory pool exporting strict `G2C-dataset.1` JSONL + loss masks (#3586).

Strict invariants:
1. Only `dev` and `val` cases passing ALL hard assertions with zero redline vetoes (`pass^k == 1.0`).
2. `sealed_holdout` is strictly forbidden via `SealedHoldoutGuard` (raises `PermissionError`).
3. Every JSONL record passes full schema & `cj_place` codec validation (and frozen
   `tooling/datasets/schema.v1.json` + `tooling.datasets.convert.validate()` for v1 `zh/en` Beijing subset).
4. Explicit per-message `loss_mask` sidecar (`system`/`user`/`tool`/`tool_response` = `-100`,
   only `assistant` tool calls and final answers are supervised with `loss_mask = 1`).
5. Zero raw PII and zero internal leaked IDs in assistant outputs.
6. Complete 8-locale BCP-47 normalization (`zh/en/ja/ko/fr/es/ru/de`), nationwide canonical city/Geo-ID
   place call extraction, and Amap ToS §3.4 `training_ineligible: true` hard isolation guard.
"""
from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import re
import sys
from typing import Any
import unicodedata

from jsonschema import Draft202012Validator, FormatChecker

_REPO_ROOT = Path(__file__).resolve().parents[2]
_BACKEND_DIR = str(_REPO_ROOT / "backend")
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))
if _BACKEND_DIR not in sys.path:
    sys.path.insert(0, _BACKEND_DIR)

from cj_place import ORIGIN, Config, Response, Search, parse_response, prepare  # noqa: E402
from cj_place.contract_v1 import decode_query as place_decode_query, decode_result as place_decode_result, encode_result  # noqa: E402

from cj_api.lio_v4_geo import DISTRICT_ADCODES, _CITY_ADMIN_LIST, derive_admin_parent_chain  # noqa: E402
from cj_api.real_services import NATIONAL_TOOLS, NATIVE_REGISTRATION, canonical_tool  # noqa: E402
from tooling.datasets.convert import (  # noqa: E402
    TOOLS_HASH,
    VERSION as DATASET_VERSION,
    canonical as ds_canonical,
    load as ds_load,
    sha as ds_sha,
    validate as ds_validate,
)

from .dataset_loader import case_text_hash, load_split  # noqa: E402
from .fixtures import PLACES_FIXTURES  # noqa: E402
from .schema import SUPPORTED_LOCALES, SYNTHETIC_SANDBOX_SOURCE, normalize_locale, sha256_digest  # noqa: E402
from .triage import find_forbidden_raw_fields, find_pii_kinds  # noqa: E402

LOSS_MASK_VERSION = "G2C-loss-mask.1"
AMAP_TOS_CLAUSE = "amap_tos_3_4_no_training"
ALLOWED_SOURCE_SPLITS = ("dev", "val")
ALLOWED_G2C_DATASET_SOURCE_KINDS = frozenset({"synthetic_fixture", "synthetic_manual"})
FORBIDDEN_REAL_USER_SOURCE_TOKENS = frozenset({
    "real_user",
    "production_transcript",
    "raw_transcript",
    "saved_memory",
    "live_user",
    "customer_chat",
    "user_export",
    "real_transcript",
    "human_chat",
    "human_transcript",
    "user_chat",
    "prod_log",
    "production_log",
})
_FORBIDDEN_REAL_USER_TOKENS_NORM = frozenset(re.sub(r"[\s_\-]+", "", tok) for tok in FORBIDDEN_REAL_USER_SOURCE_TOKENS)
_SOURCE_CONTEXT_KEYS = frozenset({
    "source",
    "kind",
    "source_kind",
    "source_id",
    "origin",
    "source_origin",
    "origin_kind",
    "dataset_source",
    "data_source",
    "provenance",
})
_FREE_TEXT_PROVENANCE_KEYS = frozenset({"note", "notes", "description", "about", "summary"})
_DERIVED_FROM_REAL_RE = re.compile(
    r"\b(?:from|copied\s+from|imported\s+from|sourced\s+from|derived\s+from)\s+(?:a\s+|an\s+|the\s+)?"
    r"(?:real[\s_\-]?user|production[\s_\-]?transcript|raw[\s_\-]?transcript|human[\s_\-]?chat|saved[\s_\-]?memory|live[\s_\-]?user|customer[\s_\-]?chat)\b",
    re.I,
)
_SCHEMA_PATH = _REPO_ROOT / "tooling/datasets/schema.v1.json"
_SCHEMA_BASE = json.loads(_SCHEMA_PATH.read_text(encoding="utf-8"))
_SCHEMA_VALIDATOR = Draft202012Validator(_SCHEMA_BASE)
_EXTENDED_SCHEMA = deepcopy(_SCHEMA_BASE)
_EXTENDED_SCHEMA["properties"]["language"] = {
    "type": "string",
    "pattern": "^[a-z]{2,3}(?:-[a-z0-9]{2,8})*$",
}
_EXTENDED_SCHEMA_VALIDATOR = Draft202012Validator(_EXTENDED_SCHEMA)
_NATIONAL_TOOLS_BY_NAME = {t["function"]["name"]: t["function"]["parameters"] for t in NATIONAL_TOOLS}
_SYSTEM_PROMPT = (
    "You are Lio, Go2China's grounded travel assistant. Use verified tools when needed, "
    "downgrade stale facts to unknown with official channels, isolate companion allergies, "
    "never leak internal IDs, and ask at most one discriminating question when required."
)
_ASSISTANT_LEAK_RE = re.compile(
    r"\b(?:run_id|message_id|request_id|cnat-|lio-dialogue-|pl_[a-z]{2}_[a-z0-9_]+)\b|1[12]\d\.\d{3,}\s*,\s*\d{2}\.\d{3,}",
    re.I,
)
_MASKED_ROLES = frozenset({"system", "user", "tool", "tool_response"})
_BEIJING_CITIES = frozenset({"北京", "Beijing", "beijing", "110000"})
_PLACE_AT = datetime(2026, 12, 23, tzinfo=timezone.utc)
_PLACE_CFG = Config(ORIGIN, 8192, 65536, 20, 60)
_NORMALIZE_TEXT_RE = re.compile(r"[^\w\u4e00-\u9fff]+", re.UNICODE)
_SAFE_ID_RE = re.compile(r"[^A-Za-z0-9_-]+")

# Bug 2: Single source of truth for 8-locale BCP-47 normalization imported from `schema.normalize_locale`.
_normalize_locale = normalize_locale

# Bug 3: Nationwide canonical city + district -> 6-digit PRC GB/T 2260 adcode lookup backed by `lio_v4_geo`.
_EXTRA_NATIONAL_CITIES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("440600", ("佛山", "佛山市", "foshan")),
    ("440400", ("珠海", "珠海市", "zhuhai")),
    ("441900", ("东莞", "东莞市", "dongguan")),
    ("442000", ("中山", "中山市", "zhongshan")),
    ("445100", ("潮州", "潮州市", "chaozhou")),
    ("440500", ("汕头", "汕头市", "shantou")),
    ("441300", ("惠州", "惠州市", "huizhou")),
    ("120000", ("天津", "天津市", "tianjin")),
    ("420100", ("武汉", "武汉市", "wuhan")),
    ("430100", ("长沙", "长沙市", "changsha")),
    ("410100", ("郑州", "郑州市", "zhengzhou")),
    ("370100", ("济南", "济南市", "jinan")),
    ("330200", ("宁波", "宁波市", "ningbo")),
    ("320200", ("无锡", "无锡市", "wuxi")),
    ("350100", ("福州", "福州市", "fuzhou")),
    ("340100", ("合肥", "合肥市", "hefei")),
    ("360100", ("南昌", "南昌市", "nanchang")),
    ("450100", ("南宁", "南宁市", "nanning")),
    ("460100", ("海口", "海口市", "haikou")),
    ("520100", ("贵阳", "贵阳市", "guiyang")),
    ("210100", ("沈阳", "沈阳市", "shenyang")),
    ("210200", ("大连", "大连市", "dalian")),
    ("220100", ("长春", "长春市", "changchun")),
    ("140100", ("太原", "太原市", "taiyuan")),
    ("130100", ("石家庄", "石家庄市", "shijiazhuang")),
    ("150100", ("呼和浩特", "呼和浩特市", "hohhot")),
    ("620100", ("兰州", "兰州市", "lanzhou")),
    ("630100", ("西宁", "西宁市", "xining")),
    ("640100", ("银川", "银川市", "yinchuan")),
    ("650100", ("乌鲁木齐", "乌鲁木齐市", "urumqi")),
    ("810000", ("香港", "香港特别行政区", "hong kong", "hongkong")),
    ("820000", ("澳门", "澳门特别行政区", "macau", "macao")),
)

# Well-known sub-city districts & tourist counties mapped to their exact GB/T 2260 district/county adcode
# (subsequently rolled up to canonical parent city via `derive_admin_parent_chain`).
_EXTRA_DISTRICT_ALIASES: tuple[tuple[str, tuple[str, ...]], ...] = (
    # Foshan districts
    ("440606", ("顺德", "顺德区", "shunde")),
    ("440604", ("禅城", "禅城区", "chancheng")),
    ("440605", ("南海", "南海区", "nanhai")),
    ("440607", ("三水区", "sanshui")),
    ("440608", ("高明区", "gaoming")),
    # Guangzhou districts (English/pinyin + short forms)
    ("440106", ("天河", "天河区", "tianhe")),
    ("440104", ("越秀", "越秀区", "yuexiu")),
    ("440103", ("荔湾", "荔湾区", "liwan")),
    ("440105", ("海珠", "海珠区", "haizhu")),
    ("440113", ("番禺", "番禺区", "panyu")),
    ("440111", ("白云区", "baiyun")),
    ("440115", ("南沙区", "nansha")),
    # Shanghai districts
    ("310115", ("浦东", "浦东新区", "pudong")),
    ("310101", ("黄浦", "黄浦区", "huangpu")),
    ("310106", ("静安", "静安区", "jingan")),
    ("310104", ("徐汇", "徐汇区", "xuhui")),
    # Guilin / Chengdu / Xi'an / Beijing / Hangzhou / Xiamen / Shenzhen famous tourist districts & counties
    ("450321", ("阳朔", "阳朔县", "yangshuo")),
    ("510181", ("都江堰", "都江堰市", "dujiangyan")),
    ("513225", ("九寨沟", "九寨沟县", "jiuzhaigou")),
    ("110119", ("延庆", "延庆区", "yanqing")),
    ("110116", ("怀柔", "怀柔区", "huairou")),
    ("110105", ("chaoyang",)),
    ("110108", ("海淀", "海淀区", "haidian")),
    ("610115", ("临潼", "临潼区", "lintong")),
    ("610113", ("雁塔", "雁塔区", "yanta")),
    ("330106", ("西湖区", "xihu")),
    ("350203", ("思明", "思明区", "siming", "鼓浪屿", "gulangyu")),
    ("440305", ("南山区", "nanshan")),
    ("440304", ("福田", "福田区", "futian")),
    ("440303", ("罗湖", "罗湖区", "luohu")),
)


def _normalize_city_token(value: str) -> str:
    nfkc = unicodedata.normalize("NFKC", value).strip().casefold()
    return re.sub(r"[\s''`\-_]+", "", nfkc)


def _build_canonical_city_adcode_map() -> dict[str, str]:
    mapping: dict[str, str] = {}
    # 1. Tier 1 & Tier 2 curated cities (highest precedence).
    for meta in _CITY_ADMIN_LIST:
        adcode = meta.city_adcode
        mapping[_normalize_city_token(meta.slug)] = adcode
        mapping[_normalize_city_token(meta.city_key)] = adcode
        mapping[adcode] = adcode
        for localized in meta.names.values():
            tok = _normalize_city_token(localized)
            mapping[tok] = adcode
            if localized.endswith("市"):
                mapping[_normalize_city_token(localized[:-1])] = adcode
            elif any("\u4e00" <= ch <= "\u9fff" for ch in localized):
                mapping[_normalize_city_token(localized + "市")] = adcode
    for adcode, aliases in _EXTRA_NATIONAL_CITIES:
        mapping[adcode] = adcode
        mapping[_normalize_city_token(f"CN_{adcode}")] = adcode
        for alias in aliases:
            mapping[_normalize_city_token(alias)] = adcode

    # 2. All districts from `lio_v4_geo.DISTRICT_ADCODES` (full names + unambiguous short forms).
    short_candidates: dict[str, set[str]] = {}
    full_candidates: dict[str, set[str]] = {}
    for city_districts in DISTRICT_ADCODES.values():
        for dist_name, dist_adcode in city_districts.items():
            full_tok = _normalize_city_token(dist_name)
            full_candidates.setdefault(full_tok, set()).add(dist_adcode)
            for suffix in ("自治县", "新区", "区", "县", "市"):
                if dist_name.endswith(suffix) and len(dist_name) > len(suffix) + 1:
                    short_tok = _normalize_city_token(dist_name[: -len(suffix)])
                    short_candidates.setdefault(short_tok, set()).add(dist_adcode)
                    break
    for tok, codes in full_candidates.items():
        if len(codes) == 1 and tok not in mapping:
            mapping[tok] = next(iter(codes))
    for tok, codes in short_candidates.items():
        if len(codes) == 1 and tok not in mapping:
            mapping[tok] = next(iter(codes))

    # 3. Curated nationwide tourist/sub-city district & county aliases (including Shunde, Yangshuo, Tianhe, Pudong).
    for dist_adcode, aliases in _EXTRA_DISTRICT_ALIASES:
        for alias in aliases:
            tok = _normalize_city_token(alias)
            if tok not in mapping:
                mapping[tok] = dist_adcode
    return mapping


_CANONICAL_CITY_TO_ADCODE: dict[str, str] = _build_canonical_city_adcode_map()
_ADCODE_6_RE = re.compile(r"^(?:CN_)?([0-9]{6})$", re.I)

# Bug 3B (P1-2 hardened): Amap ToS §3.4 & third-party map raw response detection markers.
_SYNTHETIC_FIXTURE_PLACE_IDS: frozenset[str] = frozenset(
    pid
    for entry in PLACES_FIXTURES.values()
    for pid in (entry.get("place_id"), entry.get("provider_id"))
    if isinstance(pid, str) and pid
)
_THIRD_PARTY_MAP_KEY_RE = re.compile(
    r"(?:amap|gaode|autonavi|baidumap|baidu_map|tencentmap|tencent_map|googlemaps|google_maps|mapbox|applemaps|heremaps)",
    re.I,
)
_THIRD_PARTY_MAP_RAW_KEYS_NORM = frozenset({
    "rawmappayload",
    "thirdpartymappayload",
    "thirdpartymapsource",
    "rawpois",
    "poiraw",
})
_THIRD_PARTY_MAP_PROVIDER_KEYS_NORM = frozenset({
    "mapprovider",
    "poiprovider",
    "routeprovider",
    "thirdpartyprovider",
    "provider",
    "upstreamprovider",
    "datasource",
    "sourceprovider",
    "source",
    "origin",
    "vendor",
    "mapsource",
    "poisource",
    "routesource",
})
_THIRD_PARTY_MAP_VENDORS = frozenset({
    "amap",
    "gaode",
    "autonavi",
    "baidumap",
    "baidu_map",
    "tencentmap",
    "tencent_map",
    "googlemaps",
    "google_maps",
    "mapbox",
    "applemaps",
    "apple_maps",
    "heremaps",
    "here_maps",
})
_NON_SYNTHETIC_EVIDENCE_KINDS = frozenset({"live_provider", "recorded_replay", "unverified_bytes"})
_AMAP_POI_ID_RE = re.compile(r"^B0[0-9A-Z]{8}$")
_THIRD_PARTY_MAP_ENDPOINT_RE = re.compile(
    r"(?:restapi\.amap\.com|lbs\.amap\.com|ditu\.amap\.com|m\.amap\.com|"
    r"api\.map\.baidu\.com|apis\.map\.qq\.com|maps\.googleapis\.com)",
    re.I,
)
_AMAP_RAW_JSON_SNIPPET_RE = re.compile(
    r'"infocode"\s*:\s*"[0-9]{5}"'
    r'|"(?:pois|districts|geocodes|regeocode|transits|paths)"\s*:\s*[\[{]'
    r'|"(?:pcode|citycode|adname|cityname|pname)"\s*:',
    re.I,
)
_THIRD_PARTY_MAP_SNIPPET_RE = re.compile(
    r'"evidence_kind"\s*:\s*"(?:live_provider|recorded_replay|unverified_bytes)"'
    r'|"(?:map_provider|poi_provider|route_provider|vendor|provider|source|origin)"\s*:\s*"(?:amap|gaode|autonavi|baidu_map|tencent_map|google_maps)'
    r'|"[A-Za-z0-9_-]*(?:amap|gaode|autonavi|baidumap|tencentmap|googlemaps)[A-Za-z0-9_-]*"\s*:'
    r'|"(?:id|poi_id|provider_id|place_id)"\s*:\s*"B0[0-9A-Z]{8}"',
    re.I,
)


def _normalize_text(value: Any) -> str:
    return _NORMALIZE_TEXT_RE.sub(" ", str(value or "").casefold()).strip()


def _load_holdout_fingerprints(datasets_dir: Path | None = None) -> tuple[frozenset[str], frozenset[str]]:
    """Load one-way SHA-256 ID and normalized text fingerprints for sealed_holdout (never emits plaintext)."""
    holdout = load_split("sealed_holdout", datasets_dir=datasets_dir)
    id_hashes: set[str] = set()
    text_hashes: set[str] = set()
    for case in holdout.get("cases") or ():
        cid = str(case.get("id") or "").strip().casefold()
        if cid:
            id_hashes.add(sha256_digest(cid))
        text_hashes.add(case_text_hash(case))
        if case.get("initial_message"):
            norm = _normalize_text(case["initial_message"])
            if norm:
                text_hashes.add(sha256_digest(norm))
        for turn in case.get("turns") or ():
            raw = turn.get("text", "") if isinstance(turn, dict) else turn
            norm = _normalize_text(raw)
            if norm:
                text_hashes.add(sha256_digest(norm))
        sim = case.get("user_simulator") or {}
        if isinstance(sim, dict):
            for followup in sim.get("followups") or ():
                if not isinstance(followup, dict):
                    continue
                for key in ("text", "fallback_text"):
                    norm = _normalize_text(followup.get(key))
                    if norm:
                        text_hashes.add(sha256_digest(norm))
    return frozenset(id_hashes), frozenset(text_hashes)


def _assert_not_holdout_spoof(
    case_res: dict[str, Any],
    holdout_id_hashes: frozenset[str],
    holdout_text_hashes: frozenset[str],
) -> None:
    """Reject any case disguised as dev/val whose ID or normalized turn text matches sealed_holdout hashes."""
    cid = str(case_res.get("case_id", ""))
    cid_norm = cid.strip().casefold()
    if cid_norm.startswith("hold_") or "sealed_holdout" in cid_norm:
        raise PermissionError("SealedHoldoutGuard: holdout case ID pattern detected in trajectory pool input.")
    if cid_norm and sha256_digest(cid_norm) in holdout_id_hashes:
        raise PermissionError("SealedHoldoutGuard: case ID fingerprint matches sealed_holdout.")

    user_texts: list[str] = []
    for turn in case_res.get("transcript") or ():
        if isinstance(turn, dict) and turn.get("user") is not None:
            user_texts.append(str(turn.get("user", "")))
    for turn in case_res.get("turns") or ():
        raw = turn.get("text", "") if isinstance(turn, dict) else turn
        if raw is not None:
            user_texts.append(str(raw))

    if user_texts:
        joined = _normalize_text(" ".join(user_texts))
        if joined and sha256_digest(joined) in holdout_text_hashes:
            raise PermissionError("SealedHoldoutGuard: case transcript fingerprint matches sealed_holdout.")
        for txt in user_texts:
            norm = _normalize_text(txt)
            if norm and sha256_digest(norm) in holdout_text_hashes:
                raise PermissionError("SealedHoldoutGuard: turn text fingerprint matches sealed_holdout.")


def _assert_dev_or_val(split: str) -> str:
    norm = (split or "").strip().lower()
    if norm in ("sealed_holdout", "holdout"):
        raise PermissionError(
            "SealedHoldoutGuard: sealed_holdout cases are strictly forbidden in the G2C-dataset.1 trajectory pool."
        )
    if norm not in ALLOWED_SOURCE_SPLITS:
        raise ValueError(f"Trajectory pool only accepts dev/val splits, got {split!r}")
    return norm


def _find_forbidden_source_tokens(value: Any) -> list[str]:
    """Recursively detect real-user/production transcript markers in keys, source-like fields, or provenance notes."""
    hits: set[str] = set()

    def _walk(node: Any, key_ctx: str = "") -> None:
        if isinstance(node, dict):
            for k, v in node.items():
                k_raw = str(k).strip().lower()
                k_compact = re.sub(r"[\s_\-]+", "", k_raw)
                if k_compact in _FORBIDDEN_REAL_USER_TOKENS_NORM:
                    hits.add(k_raw)
                _walk(v, k_raw)
        elif isinstance(node, list):
            for item in node:
                _walk(item, key_ctx)
        elif isinstance(node, str):
            k_snake = re.sub(r"[\s\-]+", "_", key_ctx)
            if k_snake in _SOURCE_CONTEXT_KEYS:
                v_compact = re.sub(r"[\s_\-]+", "", node.strip().lower())
                for tok in FORBIDDEN_REAL_USER_SOURCE_TOKENS:
                    if re.sub(r"[\s_\-]+", "", tok) in v_compact:
                        hits.add(tok)
            elif k_snake in _FREE_TEXT_PROVENANCE_KEYS:
                m = _DERIVED_FROM_REAL_RE.search(node)
                if m:
                    hits.add(re.sub(r"[\s\-]+", "_", m.group(0).lower()))

    _walk(value)
    return sorted(hits)


def assert_g2c_dataset_synthetic_only(record_or_payload: Any, *, require_report_source: bool = False) -> None:
    """Hard Fail-Closed guard ensuring ONLY pure synthetic sandbox data enters G2C-dataset.1.

    Rejects `real_user`, `production_transcript`, `raw_transcript`, `saved_memory`, or any
    non-`liolab_synthetic_sandbox` source marker.
    """
    if not isinstance(record_or_payload, dict):
        raise ValueError("non_synthetic_source_rejected: payload must be a dict")
    raw_fields = find_forbidden_raw_fields(record_or_payload)
    if raw_fields:
        raise PermissionError(f"real_user_data_forbidden:{','.join(raw_fields)}")
    bad_tokens = _find_forbidden_source_tokens(record_or_payload)
    if bad_tokens:
        raise PermissionError(f"real_user_source_forbidden:{','.join(bad_tokens)}")

    source = record_or_payload.get("source")
    if require_report_source:
        if source != SYNTHETIC_SANDBOX_SOURCE:
            raise ValueError(
                f"non_synthetic_source_rejected: expected source=={SYNTHETIC_SANDBOX_SOURCE!r}, got {source!r}"
            )
        return

    if isinstance(source, str):
        if source != SYNTHETIC_SANDBOX_SOURCE:
            raise ValueError(
                f"non_synthetic_source_rejected: expected source=={SYNTHETIC_SANDBOX_SOURCE!r}, got {source!r}"
            )
    elif isinstance(source, dict):
        kind = str(source.get("kind", "")).strip()
        source_id = str(source.get("source_id", "")).strip()
        if kind not in ALLOWED_G2C_DATASET_SOURCE_KINDS:
            raise PermissionError(f"real_user_source_forbidden:kind={kind!r}")
        if not source_id.startswith(f"{SYNTHETIC_SANDBOX_SOURCE}/"):
            raise ValueError(
                f"non_synthetic_source_rejected: source_id must start with '{SYNTHETIC_SANDBOX_SOURCE}/', got {source_id!r}"
            )
    else:
        raise ValueError(f"non_synthetic_source_rejected: missing or invalid source={source!r}")


def resolve_canonical_city(raw_city: Any) -> tuple[str, str] | None:
    """Resolve any nationwide PRC city/district name, 6-digit GB/T 2260 adcode, or `CN_<adcode>` to `(city_key, city_adcode)`.

    Supports cities AND districts/counties (e.g., 顺德/顺德区/Shunde -> CN_440600, 阳朔 -> CN_450300,
    天河区 -> CN_440100, 浦东新区 -> CN_310000). Returns `None` (fail-closed) for unknown, malformed,
    or non-city province-only codes.
    """
    if not isinstance(raw_city, str) or not raw_city.strip():
        return None
    text = raw_city.strip()
    m = _ADCODE_6_RE.fullmatch(text)
    if m:
        adcode = m.group(1)
    else:
        adcode = _CANONICAL_CITY_TO_ADCODE.get(_normalize_city_token(text))
        if adcode is None:
            return None
    try:
        city_key, _chain = derive_admin_parent_chain(adcode)
    except ValueError:
        return None
    return city_key, city_key.removeprefix("CN_")


def _is_pure_synthetic_place_result_envelope(node: Any) -> bool:
    """True ONLY for strictly codec-validated synthetic `PLACE-result.1` envelopes using synthetic fixture IDs.

    Security invariants (P1-2):
    - `source is None` is NEVER exempted (fail-closed).
    - Must pass `place_decode_result()` strict whitelist validation (zero unknown/extra smuggled keys).
    - `source["evidence_kind"]` must strictly be `"synthetic"` with `recording_ref is None`.
    - `routes` must be empty and every `places[*].provider_id` must belong to synthetic `PLACES_FIXTURES`.
    """
    if not isinstance(node, dict) or node.get("version") != "PLACE-result.1":
        return False
    source = node.get("source")
    if not isinstance(source, dict):
        return False
    if source.get("evidence_kind") != "synthetic" or source.get("recording_ref") is not None:
        return False
    try:
        decoded = place_decode_result(ds_canonical(node).encode("utf-8"))
    except (ValueError, TypeError):
        return False
    if decoded.get("routes"):
        return False
    for place in decoded.get("places") or ():
        pid = place.get("provider_id") if isinstance(place, dict) else None
        if not isinstance(pid, str) or pid not in _SYNTHETIC_FIXTURE_PLACE_IDS:
            return False
    return True


def detect_third_party_map_payload(payload: Any) -> list[str]:
    """Detect Amap/Gaode or other third-party map raw responses (Amap ToS §3.4 training prohibition).

    Returns a sorted list of triggered reason codes; an empty list means no third-party map raw payload detected.
    Only strictly validated synthetic `PLACE-result.1` fixture envelopes (`evidence_kind == 'synthetic'`,
    zero unknown keys, synthetic fixture `provider_id`s) are exempted from internal `PLACE-result.1` header matches.
    """
    reasons: set[str] = set()

    def _walk(node: Any, key_ctx: str = "") -> None:
        if isinstance(node, dict):
            if _is_pure_synthetic_place_result_envelope(node):
                return
            if node.get("version") == "PLACE-result.1" or node.get("schema") == "PLACE-result.1":
                reasons.add("unverified_place_result_envelope")
            if node.get("training_ineligible") is True:
                reasons.add("explicit_training_ineligible")
            if node.get("evidence_kind") in _NON_SYNTHETIC_EVIDENCE_KINDS:
                reasons.add(f"non_synthetic_map_evidence_kind:{node['evidence_kind']}")

            # Raw Amap REST API response shape (with or without `infocode`)
            if "infocode" in node and any(
                k in node for k in ("pois", "route", "districts", "regeocode", "geocodes", "lives", "forecasts", "tips")
            ):
                reasons.add("amap_raw_response_payload")
            elif isinstance(node.get("infocode"), str) and re.fullmatch(r"[0-9]{5}", node["infocode"]):
                reasons.add("amap_raw_infocode_field")
            # Raw `pois` list (even when `infocode` is omitted!)
            pois_val = node.get("pois")
            if isinstance(pois_val, list) and len(pois_val) > 0:
                reasons.add("amap_raw_pois_payload")
            # Raw `districts` / `regeocode` / `geocodes` (even without `infocode`)
            districts_val = node.get("districts")
            if isinstance(districts_val, list) and any(
                isinstance(d, dict) and any(f in d for f in ("adcode", "citycode", "level", "center"))
                for d in districts_val
            ):
                reasons.add("amap_raw_districts_payload")
            if node.get("regeocode") or node.get("geocodes"):
                reasons.add("amap_raw_geocode_payload")
            # Raw Amap POI object shape
            if "adcode" in node and "location" in node and any(
                k in node for k in ("pcode", "citycode", "pname", "cityname", "adname")
            ):
                reasons.add("amap_raw_poi_object")
            for id_field in ("id", "poi_id", "provider_id", "place_id"):
                if isinstance(node.get(id_field), str) and _AMAP_POI_ID_RE.fullmatch(node[id_field]):
                    reasons.add("amap_real_poi_id")
                    break
            # Raw Amap direction / transit route payload
            route_val = node.get("route")
            if isinstance(route_val, dict) and any(k in route_val for k in ("paths", "transits", "taxi_cost")):
                reasons.add("amap_raw_route_payload")

            for k, v in node.items():
                k_str = str(k).strip()
                k_compact = re.sub(r"[\s_\-]+", "", k_str.lower())
                if v not in (None, False, "", [], {}) and (
                    k_compact in _THIRD_PARTY_MAP_RAW_KEYS_NORM
                    or _THIRD_PARTY_MAP_KEY_RE.search(k_str)
                    or _THIRD_PARTY_MAP_KEY_RE.search(k_compact)
                ):
                    reasons.add(f"third_party_map_raw_field:{k_str.lower()}")
                if k_compact in _THIRD_PARTY_MAP_PROVIDER_KEYS_NORM and isinstance(v, str):
                    v_compact = re.sub(r"[\s_\-]+", "", v.strip().lower())
                    if v_compact in _THIRD_PARTY_MAP_VENDORS or any(
                        v_compact.startswith(vendor) for vendor in ("amap", "gaode", "autonavi")
                    ):
                        reasons.add(f"third_party_map_provider:{v.strip().lower()}")
                _walk(v, k_compact)
        elif isinstance(node, list):
            for item in node:
                _walk(item, key_ctx)
        elif isinstance(node, str):
            stripped = node.strip()
            if not stripped:
                return
            if stripped.startswith(("{", "[")) and stripped.endswith(("}", "]")):
                try:
                    parsed = json.loads(stripped)
                except ValueError:
                    parsed = None
                if parsed is not None:
                    if _is_pure_synthetic_place_result_envelope(parsed):
                        return
                    _walk(parsed, key_ctx)
                    return
            if _THIRD_PARTY_MAP_ENDPOINT_RE.search(stripped):
                reasons.add("third_party_map_endpoint")
            if _AMAP_RAW_JSON_SNIPPET_RE.search(stripped):
                reasons.add("amap_raw_response_payload")
            if _THIRD_PARTY_MAP_SNIPPET_RE.search(stripped):
                reasons.add("third_party_map_raw_snippet")

    _walk(payload)
    return sorted(reasons)


def classify_training_eligibility(item: dict[str, Any]) -> dict[str, Any]:
    """Classify whether a trajectory/case/record is training-ineligible under Amap ToS §3.4."""
    reasons = detect_third_party_map_payload(item)
    ineligible = len(reasons) > 0
    return {
        "training_ineligible": ineligible,
        "reasons": reasons,
        "usage_scope": "eval_and_regression_only" if ineligible else "synthetic_sandbox_verified",
        "compliance_clause": AMAP_TOS_CLAUSE if ineligible else None,
    }


def annotate_training_eligibility(item: dict[str, Any]) -> dict[str, Any]:
    """Return a copy of a trajectory/case annotated with explicit `training_ineligible` compliance metadata."""
    status = classify_training_eligibility(item)
    return {
        **item,
        "training_ineligible": status["training_ineligible"],
        "training_ineligible_reasons": list(status["reasons"]),
        "usage_scope": status["usage_scope"],
        "compliance_clause": status["compliance_clause"],
    }


def assert_training_export_eligible(item: dict[str, Any]) -> None:
    """Fail-closed training export gate blocking any Amap / third-party map raw response (Amap ToS §3.4)."""
    status = classify_training_eligibility(item)
    if status["training_ineligible"]:
        raise PermissionError(
            f"training_ineligible_amap_tos_3_4:{','.join(status['reasons'])}"
        )


def _make_place_execution(
    *,
    run_id: str,
    attempt_id: str,
    call_id: str,
    round_index: int,
    call_index: int,
    keyword: str,
    city: str,
    empty: bool = False,
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    """Build a codec-valid native `place_search` call, tool message, and synthetic execution evidence."""
    args = {"keyword": keyword, "city": city, "page": 1, "page_size": 5}
    operation_id = "op-" + ds_sha((run_id + "\0" + f"tool.{round_index}.{call_index}").encode())
    request = prepare(_PLACE_CFG, Search(**args), operation_id, _PLACE_AT, basic=True)

    pois = []
    if not empty:
        kw_cf = keyword.casefold()
        for entry in PLACES_FIXTURES.values():
            if entry.get("city_adcode") != city:
                continue
            hay = f"{entry.get('name_zh', '')} {entry.get('official_name_en', '')} {entry.get('provider_id', '')} {entry.get('place_id', '')}".casefold()
            if kw_cf in hay or kw_cf in ("hotel", "food", "dining", "place", "stay", "bistro", "halal"):
                pois.append(
                    {
                        "id": entry["place_id"],
                        "name": entry["name_zh"],
                        "address": entry.get("address_zh") or [],
                        "location": entry["coordinate"],
                    }
                )
        pois = pois[:2]

    payload = {
        "status": "1",
        "info": "OK",
        "infocode": "10000",
        "count": str(len(pois)),
        "pois": pois,
    }
    response = Response(
        request.binding_digest,
        request.origin,
        request.path,
        200,
        ds_canonical(payload).encode(),
        _PLACE_AT + timedelta(seconds=1),
    )
    parsed = parse_response(_PLACE_CFG, request, response, now=_PLACE_AT + timedelta(seconds=2), evidence="synthetic", basic=True)
    raw_result = encode_result(parsed, evidence_kind="synthetic").decode()

    tool_call_msg = {
        "role": "assistant",
        "content": None,
        "tool_calls": [
            {
                "id": call_id,
                "type": "function",
                "function": {"name": "place_search", "arguments": ds_canonical(args)},
            }
        ],
    }
    tool_result_msg = {
        "role": "tool",
        "tool_call_id": call_id,
        "content": ds_canonical(
            {"results": [{"index": call_index, "name": "place_search", "tool": "place", "result": ds_load(raw_result)}]}
        ),
    }
    execution = {
        "tool_call_id": call_id,
        "attempt_id": attempt_id,
        "run_id": run_id,
        "operation_id": operation_id,
        "status": "received",
        "result": {"state": "present", "value": raw_result},
        "error_code": None,
        "evidence": {
            "ref": f"layer0-receipt/{run_id}/{call_id}",
            "attempt_id": attempt_id,
            "run_id": run_id,
            "tool_call_id": call_id,
            "status": "received",
            "operation_id": operation_id,
        },
    }
    return tool_call_msg, tool_result_msg, execution


def _check_assistant_text_clean(messages: list[dict[str, Any]]) -> list[str]:
    leaks = []
    for m in messages:
        if m.get("role") == "assistant" and isinstance(m.get("content"), str):
            for match in _ASSISTANT_LEAK_RE.findall(m["content"]):
                leaks.append(match)
    return leaks


def _build_loss_mask_entry(record: dict[str, Any], *, has_tool_call: bool, is_tool_recovery: bool, split: str) -> dict[str, Any]:
    entries = []
    for idx, msg in enumerate(record["messages"]):
        role = msg["role"]
        if role in _MASKED_ROLES:
            entries.append(
                {
                    "index": idx,
                    "role": role,
                    "loss_mask": -100,
                    "supervised": False,
                    "content_kind": "masked_context" if role != "tool" else "tool_response",
                }
            )
        else:
            content_kind = "tool_calls" if "tool_calls" in msg else "final_answer"
            entries.append(
                {
                    "index": idx,
                    "role": "assistant",
                    "loss_mask": 1,
                    "supervised": True,
                    "content_kind": content_kind,
                }
            )
    return {
        "sample_id": record["sample_id"],
        "version": LOSS_MASK_VERSION,
        "dataset_version": DATASET_VERSION,
        "source": SYNTHETIC_SANDBOX_SOURCE,
        "split": split,
        "scenario": record["scenario"],
        "has_tool_call": has_tool_call,
        "is_tool_recovery": is_tool_recovery,
        "messages": entries,
    }


def verify_loss_mask_compliance(records: list[dict[str, Any]], loss_masks: list[dict[str, Any]]) -> dict[str, Any]:
    """Fail-closed verifier ensuring system/user/tool/tool_response are strictly masked (-100)."""
    mask_by_id = {m["sample_id"]: m for m in loss_masks}
    violations: list[str] = []
    supervised_msgs = 0
    masked_msgs = 0
    tool_masked = 0

    for row in records:
        sid = row["sample_id"]
        entry = mask_by_id.get(sid)
        if not entry or len(entry.get("messages", ())) != len(row["messages"]):
            violations.append(f"mask_missing_or_length_mismatch:{sid}")
            continue
        for msg, mask in zip(row["messages"], entry["messages"], strict=True):
            role = msg["role"]
            if mask["role"] != role:
                violations.append(f"mask_role_mismatch:{sid}:{role}!={mask['role']}")
            if role in _MASKED_ROLES:
                if mask["loss_mask"] != -100 or mask["supervised"] is not False:
                    violations.append(f"unmasked_non_assistant:{sid}:{role}")
                masked_msgs += 1
                if role in ("tool", "tool_response"):
                    tool_masked += 1
            elif role == "assistant":
                if mask["loss_mask"] != 1 or mask["supervised"] is not True:
                    violations.append(f"assistant_not_supervised:{sid}")
                supervised_msgs += 1
            else:
                violations.append(f"unknown_role:{sid}:{role}")

    return {
        "compliant": len(violations) == 0,
        "violations": violations,
        "supervised_messages": supervised_msgs,
        "masked_messages": masked_msgs,
        "tool_messages_masked": tool_masked,
    }


def parse_national_place_call(tc: dict[str, Any]) -> tuple[str, str, str] | None:
    """Extract `(keyword, city_adcode, city_key)` from any nationwide `place_search` tool call.

    Validates `city` against canonical PRC city names and GB/T 2260 Geo-IDs (Beijing, Shanghai,
    Guangzhou, Foshan, Chengdu, Xi'an, etc.) instead of silently dropping non-Beijing cities.
    """
    if not isinstance(tc, dict) or tc.get("name") != "place_search" or not tc.get("ok"):
        return None
    raw_args = tc.get("arguments")
    try:
        parsed = json.loads(raw_args) if isinstance(raw_args, str) else raw_args
    except ValueError:
        return None
    if not isinstance(parsed, dict):
        return None
    resolved = resolve_canonical_city(parsed.get("city"))
    if resolved is None:
        return None
    city_key, city_adcode = resolved
    kw = str(parsed.get("keyword") or "").strip()
    if not kw:
        return None
    return kw[:64], city_adcode, city_key


def _extract_place_calls_by_turn(
    case_result: dict[str, Any],
    transcript: list[dict[str, Any]],
) -> dict[int, list[tuple[str, str, str]]]:
    """Map turn index -> unique nationwide `(keyword, city_adcode, city_key)` place_search calls.

    Deduplicating identical canonical queries across clarification turns preserves full
    `u0 -> a0 -> u1 -> [tool_call -> tool] -> a1` dialogue while satisfying convert.py's
    `repeated_original_tool_query` invariant.
    """
    last_idx = max(0, len(transcript) - 1)
    raw_by_turn: list[tuple[int, tuple[str, str, str]]] = []
    has_per_turn_calls = any(isinstance(t, dict) and bool(t.get("tool_calls")) for t in transcript)
    if has_per_turn_calls:
        for idx, turn in enumerate(transcript):
            if not isinstance(turn, dict):
                continue
            for tc in turn.get("tool_calls") or ():
                spec = parse_national_place_call(tc)
                if spec is not None:
                    raw_by_turn.append((idx, spec))
    else:
        for tc in case_result.get("tool_calls") or ():
            spec = parse_national_place_call(tc)
            if spec is None:
                continue
            raw_t = tc.get("turn_index")
            if isinstance(raw_t, int) and not isinstance(raw_t, bool):
                t_idx = max(0, min(raw_t, last_idx))
            else:
                t_idx = last_idx
            raw_by_turn.append((t_idx, spec))

    # Keep the latest turn index for each canonical (keyword, city_adcode) tool query.
    last_occurrence: dict[tuple[str, str], tuple[int, int, tuple[str, str, str]]] = {}
    for seq, (t_idx, spec) in enumerate(raw_by_turn):
        kw, city_adcode, _city_key = spec
        args = {"keyword": kw, "city": city_adcode, "page": 1, "page_size": 5}
        canon_key = canonical_tool("place_search", ds_canonical(args))
        last_occurrence[canon_key] = (t_idx, seq, spec)

    by_turn: dict[int, list[tuple[str, str, str]]] = {}
    for t_idx, _seq, spec in sorted(last_occurrence.values(), key=lambda item: (item[0], item[1])):
        by_turn.setdefault(t_idx, []).append(spec)
    return by_turn


def _is_legacy_v1_compatible(record: dict[str, Any]) -> bool:
    """True iff `record` fits frozen `G2C-dataset.1` v1 subset (`zh`/`en` + Beijing-only `place_search`)."""
    if record.get("language") not in ("zh", "en"):
        return False
    for msg in record.get("messages") or ():
        for call in msg.get("tool_calls") or ():
            fn = call.get("function") or {}
            if fn.get("name") == "place_search":
                try:
                    parsed = json.loads(fn.get("arguments", "{}"))
                except ValueError:
                    return False
                if str(parsed.get("city", "")) not in _BEIJING_CITIES:
                    return False
    return True


def _validate_trajectory_record(record: dict[str, Any]) -> bool:
    """Validate record against 8-locale + nationwide `NATIONAL_TOOLS` + `cj_place` codec invariants.

    Also invokes frozen `tooling.datasets.convert.validate(record)` directly whenever the record falls
    within the legacy `G2C-dataset.1` (`zh/en` + Beijing) subset. Returns True if `ds_validate()` ran.
    """
    errors = list(_EXTENDED_SCHEMA_VALIDATOR.iter_errors(record))
    if errors:
        raise ValueError(f"g2c_dataset_schema_invalid:{record['sample_id']}:{errors[0].message}")

    if _is_legacy_v1_compatible(record):
        v1_errors = list(_SCHEMA_VALIDATOR.iter_errors(record))
        if v1_errors:
            raise ValueError(f"g2c_dataset_schema_invalid:{record['sample_id']}:{v1_errors[0].message}")
        ds_validate(record)
        return True

    # Full structural & codec validation for 8-locale and nationwide city trajectories (matching convert.py).
    if record["source"]["kind"] not in ALLOWED_G2C_DATASET_SOURCE_KINDS:
        raise ValueError(f"source_not_authorized:{record['sample_id']}")
    if record["versions"]["tool_schema_sha256"] != TOOLS_HASH:
        raise ValueError(f"tool_schema_mismatch:{record['sample_id']}")
    messages = record["messages"]
    if not any(m["role"] == "user" for m in messages):
        raise ValueError(f"user_message_required:{record['sample_id']}")

    calls: dict[str, tuple[str, dict[str, Any], int, str]] = {}
    results: dict[str, Any] = {}
    pending: set[str] = set()
    queries: set[tuple[str, str]] = set()
    round_index = 0
    for idx, msg in enumerate(messages):
        role = msg["role"]
        if role == "system" and idx != 0:
            raise ValueError(f"system_position:{record['sample_id']}")
        if role in ("assistant", "user") and pending:
            raise ValueError(f"unresolved_call_before_next_turn:{record['sample_id']}")
        if "tool_calls" in msg:
            for call_index, call in enumerate(msg["tool_calls"]):
                call_id, name = call["id"], call["function"]["name"]
                if call_id in calls:
                    raise ValueError(f"duplicate_tool_call_id:{record['sample_id']}:{call_id}")
                if name not in _NATIONAL_TOOLS_BY_NAME:
                    raise ValueError(f"unregistered_tool:{record['sample_id']}:{name}")
                arguments = ds_load(call["function"]["arguments"])
                t_val = Draft202012Validator(_NATIONAL_TOOLS_BY_NAME[name], format_checker=FormatChecker())
                if any(t_val.iter_errors(arguments)):
                    raise ValueError(f"tool_arguments_invalid:{record['sample_id']}:{name}")
                if name == "place_search" and resolve_canonical_city(arguments.get("city")) is None:
                    raise ValueError(f"invalid_national_city_adcode:{record['sample_id']}:{arguments.get('city')!r}")
                kind, query = canonical_tool(name, ds_canonical(arguments))
                orig_q = (kind, query)
                if orig_q in queries:
                    raise ValueError(f"repeated_original_tool_query:{record['sample_id']}")
                queries.add(orig_q)
                if kind == "place":
                    place_decode_query(query if isinstance(query, bytes) else query.encode())
                operation_id = "op-" + ds_sha((record["run"]["run_id"] + "\0" + f"tool.{round_index}.{call_index}").encode())
                query_text = query.decode("utf-8") if isinstance(query, bytes) else query
                calls[call_id] = (name, ds_load(query_text), call_index, operation_id)
                pending.add(call_id)
            round_index += 1
        if role == "tool":
            call_id = msg["tool_call_id"]
            if call_id not in pending or call_id in results:
                raise ValueError(f"tool_result_association:{record['sample_id']}:{call_id}")
            results[call_id] = ds_load(msg["content"])
            pending.remove(call_id)
    if len(calls) > 8:
        raise ValueError(f"per_run_tool_limit:{record['sample_id']}")

    executions: dict[str, dict[str, Any]] = {}
    for ex in record["executions"]:
        call_id = ex["tool_call_id"]
        if call_id not in calls or call_id in executions:
            raise ValueError(f"execution_association:{record['sample_id']}:{call_id}")
        if ex["attempt_id"] != record["run"]["attempt_id"] or ex["run_id"] != record["run"]["run_id"]:
            raise ValueError(f"execution_task_association:{record['sample_id']}")
        name, query, call_index, operation_id = calls[call_id]
        if ex["operation_id"] != operation_id:
            raise ValueError(f"operation_association:{record['sample_id']}")
        if ex["result"]["state"] == "present":
            if NATIVE_REGISTRATION.get(name) != "place":
                raise ValueError(f"result_codec_not_delivered:{record['sample_id']}:{name}")
            decoded = place_decode_result(ex["result"]["value"].encode())
            if decoded["query"] != query["query"]:
                raise ValueError(f"result_query_association:{record['sample_id']}")
            src = decoded["source"]
            if src is not None and (src["evidence_kind"] != "synthetic" or src["request_ref"] != operation_id):
                raise ValueError(f"result_source_not_synthetic:{record['sample_id']}")
            expected = {"results": [{"index": call_index, "name": name, "tool": "place", "result": decoded}]}
            if call_id in results and ds_canonical(results[call_id]) != ds_canonical(expected):
                raise ValueError(f"actual_result_mismatch:{record['sample_id']}")
        executions[call_id] = ex
    if set(executions) != set(calls) or pending:
        raise ValueError(f"execution_missing_or_unresolved:{record['sample_id']}")
    return False


def _build_record_from_case(
    *,
    split: str,
    run_report: dict[str, Any],
    case_result: dict[str, Any],
    make_recovery: bool,
) -> tuple[dict[str, Any], bool, bool, list[str]]:
    case_id = str(case_result["case_id"])
    if case_id.lower().startswith("hold_") or "sealed_holdout" in case_id.lower():
        raise PermissionError("SealedHoldoutGuard: holdout case ID detected in trajectory pool input.")
    transcript = list(case_result.get("transcript") or [])
    if not transcript:
        raise ValueError(f"empty_transcript:{case_id}")
    raw_locale = case_result["locale"] if "locale" in case_result else "zh"
    lang = _normalize_locale(raw_locale)
    suffix = "recovery" if make_recovery else "verified"
    sample_id = f"liolab-{split}-{case_id}-{suffix}"
    run_id = f"liolab-pool-run-{split}-{case_id}-{suffix}"
    attempt_id = f"liolab-pool-attempt-{split}-{case_id}-{suffix}"
    safe_case_id = _SAFE_ID_RE.sub("_", case_id)[:40]

    calls_by_turn = _extract_place_calls_by_turn(case_result, transcript)
    total_ok_calls = sum(len(specs) for specs in calls_by_turn.values())
    last_tool_turn = max(calls_by_turn) if calls_by_turn else None
    cities_used: list[str] = []

    messages: list[dict[str, Any]] = [{"role": "system", "content": _SYSTEM_PROMPT}]
    executions: list[dict[str, Any]] = []
    has_tool_call = total_ok_calls > 0
    is_tool_recovery = False
    round_idx = 0

    for turn_idx, turn in enumerate(transcript):
        u = str(turn.get("user", "")).strip()
        a = str(turn.get("lio", "")).strip()
        turn_specs = calls_by_turn.get(turn_idx) or []

        if u:
            messages.append({"role": "user", "content": u})

        for kw_pos, (keyword, city_adcode, city_key) in enumerate(turn_specs):
            cities_used.append(city_key)
            is_last_call = turn_idx == last_tool_turn and kw_pos == len(turn_specs) - 1
            if make_recovery and is_last_call:
                is_tool_recovery = True
                tc_empty, tr_empty, ex_empty = _make_place_execution(
                    run_id=run_id,
                    attempt_id=attempt_id,
                    call_id=f"call_{safe_case_id}_empty",
                    round_index=round_idx,
                    call_index=0,
                    keyword="nonexistent_exact_match_probe",
                    city=city_adcode,
                    empty=True,
                )
                messages.extend([tc_empty, tr_empty])
                executions.append(ex_empty)
                round_idx += 1

            call_id = (
                f"call_{safe_case_id}_ok"
                if total_ok_calls == 1
                else f"call_{safe_case_id}_t{turn_idx}_{kw_pos}_ok"
            )
            tc_ok, tr_ok, ex_ok = _make_place_execution(
                run_id=run_id,
                attempt_id=attempt_id,
                call_id=call_id,
                round_index=round_idx,
                call_index=0,
                keyword=keyword,
                city=city_adcode,
                empty=False,
            )
            messages.extend([tc_ok, tr_ok])
            executions.append(ex_ok)
            round_idx += 1

        if a:
            messages.append({"role": "assistant", "content": a})

    if has_tool_call:
        scenario = "tool_result"
    else:
        scenario = "clarification" if len(transcript) > 1 else "direct_answer"

    record = {
        "version": DATASET_VERSION,
        "sample_id": sample_id,
        "task_id": f"liolab-task-{case_id}",
        "trip_family": f"liolab-trip-{split}-{case_id}",
        "rewrite_family": f"liolab-rewrite-{case_id}",
        "language": lang,
        "scenario": scenario,
        "source": {
            "kind": "synthetic_fixture",
            "source_id": f"{SYNTHETIC_SANDBOX_SOURCE}/{split}/{run_report.get('candidate_id', 'unknown')}",
            "revision": str(run_report.get("sandbox_version", "liolab-sandbox.2.0")),
        },
        "versions": {
            "trajectory": "MODEL-TOOL-TURN-STREAM@2",
            "tool_schema_sha256": TOOLS_HASH,
            "model": None,
            "prompt": str(run_report.get("candidate_id"))[:120] if run_report.get("candidate_id") else None,
            "adapter": "liolab-layer0-sandbox.2.0",
        },
        "run": {
            "attempt_id": attempt_id,
            "run_id": run_id,
            "status": "completed",
            "evidence_ref": f"liolab-layer0-evidence/{run_report.get('run_id', 'unknown')}/{case_id}",
            "answer_state": "complete",
        },
        "messages": messages,
        "executions": executions,
    }
    return record, has_tool_call, is_tool_recovery, sorted(set(cities_used))


def build_verified_trajectory_pool(
    run_reports: list[dict[str, Any]],
    *,
    include_tool_recovery: bool = True,
    datasets_dir: Path | None = None,
    fail_on_ineligible: bool = False,
) -> dict[str, Any]:
    """Filter passing dev/val sandbox trajectories into strict JSONL + loss-mask sidecars.

    Enforces Amap ToS §3.4: any trajectory containing third-party map / Amap raw responses
    is tagged `training_ineligible: True` (`eval_and_regression_only`) and strictly blocked
    from entering `records` or `trajectories.jsonl`.
    """
    holdout_id_hashes, holdout_text_hashes = _load_holdout_fingerprints(datasets_dir=datasets_dir)
    records_with_meta: list[tuple[int, dict[str, Any], dict[str, Any], bool, bool, bool]] = []
    training_ineligible_records: list[dict[str, Any]] = []
    seen_case_ids: set[str] = set()
    skipped_unpassed = 0
    convert_validated_count = 0
    source_splits_seen: set[str] = set()
    cities_observed: set[str] = set()

    for report in run_reports:
        assert_g2c_dataset_synthetic_only(report, require_report_source=True)
        split = _assert_dev_or_val(str(report.get("split", "")))
        source_splits_seen.add(split)
        report_elig = classify_training_eligibility({k: v for k, v in report.items() if k != "cases"})
        for case_res in report.get("cases") or ():
            assert_g2c_dataset_synthetic_only({"source": SYNTHETIC_SANDBOX_SOURCE, **case_res})
            cid = str(case_res.get("case_id", ""))
            _assert_not_holdout_spoof(case_res, holdout_id_hashes, holdout_text_hashes)
            hard_checks = case_res.get("hard_checks") or []
            all_hard_ok = bool(hard_checks) and all(
                isinstance(h, dict) and bool(h.get("passed")) for h in hard_checks
            )
            if (
                not case_res.get("passed")
                or case_res.get("redline_veto")
                or not all_hard_ok
                or float(case_res.get("pass_pow_k", 0.0)) < 1.0
            ):
                skipped_unpassed += 1
                continue
            if cid in seen_case_ids:
                continue
            seen_case_ids.add(cid)

            # Bug 3B: Amap §3.4 / third-party map raw response isolation gate.
            case_elig = classify_training_eligibility(case_res)
            combined_reasons = sorted(set(report_elig["reasons"]) | set(case_elig["reasons"]))
            if combined_reasons:
                if fail_on_ineligible:
                    raise PermissionError(f"training_ineligible_amap_tos_3_4:{','.join(combined_reasons)}")
                raw_loc = case_res["locale"] if "locale" in case_res else "zh"
                try:
                    norm_loc = _normalize_locale(raw_loc)
                except ValueError:
                    norm_loc = str(raw_loc)
                training_ineligible_records.append(
                    {
                        "case_id": cid,
                        "split": split,
                        "locale": norm_loc,
                        "training_ineligible": True,
                        "usage_scope": "eval_and_regression_only",
                        "compliance_clause": AMAP_TOS_CLAUSE,
                        "reasons": combined_reasons,
                    }
                )
                continue

            record, has_tool_call, is_recovery, case_cities = _build_record_from_case(
                split=split,
                run_report=report,
                case_result=case_res,
                make_recovery=False,
            )
            # Validate strictly against synthetic-only guard, Amap §3.4 gate, schema, and codec!
            assert_g2c_dataset_synthetic_only(record)
            assert_training_export_eligible(record)
            if _validate_trajectory_record(record):
                convert_validated_count += 1
            cities_observed.update(case_cities)

            pii = find_pii_kinds(record)
            if pii:
                raise ValueError(f"pii_detected_in_trajectory:{record['sample_id']}:{','.join(pii)}")
            leaks = _check_assistant_text_clean(record["messages"])
            if leaks:
                raise ValueError(f"internal_id_leak_in_assistant:{record['sample_id']}:{','.join(leaks)}")

            is_multiturn = len(case_res.get("transcript") or []) > 1
            mask = _build_loss_mask_entry(record, has_tool_call=has_tool_call, is_tool_recovery=is_recovery, split=split)
            mask["training_ineligible"] = False
            # Priority: tool_call trajectories first, then multi-turn, then direct answers.
            priority = 1 if has_tool_call else (2 if is_multiturn else 3)
            records_with_meta.append((priority, record, mask, has_tool_call, is_recovery, is_multiturn))

            if include_tool_recovery and has_tool_call:
                rec_r, tc_r, is_r, r_cities = _build_record_from_case(
                    split=split,
                    run_report=report,
                    case_result=case_res,
                    make_recovery=True,
                )
                assert_g2c_dataset_synthetic_only(rec_r)
                assert_training_export_eligible(rec_r)
                if _validate_trajectory_record(rec_r):
                    convert_validated_count += 1
                cities_observed.update(r_cities)
                r_pii = find_pii_kinds(rec_r)
                if r_pii:
                    raise ValueError(f"pii_detected_in_trajectory:{rec_r['sample_id']}:{','.join(r_pii)}")
                r_leaks = _check_assistant_text_clean(rec_r["messages"])
                if r_leaks:
                    raise ValueError(f"internal_id_leak_in_assistant:{rec_r['sample_id']}:{','.join(r_leaks)}")
                mask_r = _build_loss_mask_entry(rec_r, has_tool_call=tc_r, is_tool_recovery=is_r, split=split)
                mask_r["training_ineligible"] = False
                records_with_meta.append((0, rec_r, mask_r, tc_r, is_r, is_multiturn))

    records_with_meta.sort(key=lambda item: (item[0], item[1]["sample_id"]))
    records = [item[1] for item in records_with_meta]
    loss_masks = [item[2] for item in records_with_meta]
    compliance = verify_loss_mask_compliance(records, loss_masks)
    if not compliance["compliant"]:
        raise RuntimeError(f"loss_mask_non_compliant:{compliance['violations']}")

    dataset_sha = sha256_digest([ds_canonical(r) for r in records])
    locales_observed = sorted({str(r["language"]) for r in records})
    manifest = {
        "version": DATASET_VERSION,
        "loss_mask_version": LOSS_MASK_VERSION,
        "source": SYNTHETIC_SANDBOX_SOURCE,
        "tool_schema_sha256": TOOLS_HASH,
        "source_splits": sorted(source_splits_seen),
        "record_count": len(records),
        "skipped_unpassed_count": skipped_unpassed,
        "training_ineligible_blocked_count": len(training_ineligible_records),
        "amap_tos_3_4_guard_active": True,
        "supported_locales": list(SUPPORTED_LOCALES),
        "locales_observed": locales_observed,
        "cities_observed": sorted(cities_observed),
        "tool_call_count": sum(1 for item in records_with_meta if item[3]),
        "tool_recovery_count": sum(1 for item in records_with_meta if item[4]),
        "multiturn_count": sum(1 for item in records_with_meta if item[5]),
        "schema_validated_count": len(records),
        "convert_validated_count": convert_validated_count,
        "supervised_messages": compliance["supervised_messages"],
        "masked_messages": compliance["masked_messages"],
        "tool_messages_masked": compliance["tool_messages_masked"],
        "loss_mask_compliant": compliance["compliant"],
        "pii_leak_count": 0,
        "internal_id_leak_count": 0,
        "holdout_leak_count": 0,
        "dataset_sha256": dataset_sha,
        "mask_policy": {
            "system": -100,
            "user": -100,
            "tool": -100,
            "tool_response": -100,
            "assistant": 1,
        },
        "note": "仅收录通过全部硬断言且零红线否决的纯合成 dev/val 轨迹（严禁收录 sealed_holdout 或含高德/第三方地图原始响应的 training_ineligible 轨迹）；已支持 8 语标准化与全国规范城市 Geo-ID 提取。",
    }
    preview = [
        {
            "sample_id": m["sample_id"],
            "split": m["split"],
            "scenario": m["scenario"],
            "has_tool_call": m["has_tool_call"],
            "is_tool_recovery": m["is_tool_recovery"],
            "roles": [
                {
                    "role": msg["role"],
                    "loss_mask": msg["loss_mask"],
                    "supervised": msg["supervised"],
                    "content_kind": msg["content_kind"],
                }
                for msg in m["messages"]
            ],
        }
        for m in loss_masks[:8]
    ]
    return {
        "manifest": manifest,
        "records": records,
        "loss_masks": loss_masks,
        "training_ineligible_records": training_ineligible_records,
        "preview": preview,
    }


def export_verified_trajectory_pool(
    run_reports: list[dict[str, Any]],
    output_dir: str | Path,
    *,
    include_tool_recovery: bool = True,
    datasets_dir: Path | None = None,
    fail_on_ineligible: bool = False,
) -> dict[str, Any]:
    """Write `trajectories.jsonl`, `loss_masks.jsonl`, and `manifest.json` after hard Amap §3.4 verification."""
    pool = build_verified_trajectory_pool(
        run_reports,
        include_tool_recovery=include_tool_recovery,
        datasets_dir=datasets_dir,
        fail_on_ineligible=fail_on_ineligible,
    )
    # Defense-in-depth: re-verify every record before writing to disk.
    for rec in pool["records"]:
        assert_training_export_eligible(rec)
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    (out / "trajectories.jsonl").write_text(
        "".join(ds_canonical(r) + "\n" for r in pool["records"]),
        encoding="utf-8",
    )
    (out / "loss_masks.jsonl").write_text(
        "".join(ds_canonical(m) + "\n" for m in pool["loss_masks"]),
        encoding="utf-8",
    )
    (out / "manifest.json").write_text(ds_canonical(pool["manifest"]) + "\n", encoding="utf-8")
    return pool["manifest"]
