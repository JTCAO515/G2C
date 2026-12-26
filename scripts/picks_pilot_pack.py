#!/usr/bin/env python3
"""Validate, verify candidate gaps, and offline-sign Shanghai + Beijing pilot Lio's Picks overlays.

Keeps `LioPlaces.v1.json` strictly read-only and frozen. Holds zero Ed25519 private keys;
signing reads a raw 32-byte seed solely from an already-open 0600 FD via `picks_protocol.sign_overlay_with_fd`.

Usage (from repository root):
  python3 -B scripts/picks_pilot_pack.py validate
  python3 -B scripts/picks_pilot_pack.py check-candidates
  python3 -B scripts/picks_pilot_pack.py pack --city shanghai --revision 1 --issued-at ... --expires-at ... --out ... --key-fd 3
  python3 -B scripts/picks_pilot_pack.py verify --city shanghai --envelope ... --public-key-b64 ... [--now ...] [--min-revision 1]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import stat
import sys
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(ROOT / "knowledge/places") not in sys.path:
    sys.path.insert(0, str(ROOT / "knowledge/places"))

import placelib  # noqa: E402
from cj_strict_json import compact  # noqa: E402
from jt.workbench import picks_protocol as proto  # noqa: E402

PICKS_DIR = ROOT / "knowledge/places/picks"
CANDIDATES_DIR = ROOT / "knowledge/places/candidates"
IMAGE_MANIFEST_PATH = ROOT / "knowledge/places/images/manifest.v1.json"
CANDIDATES_MANIFEST_PATH = PICKS_DIR / "pilot-sh-bj-candidates.v1.json"
PILOT_CITIES: tuple[str, ...] = ("shanghai", "beijing")
EXPECTED_FROZEN_PLACES_SHA256 = "7308b34ee6d3605841141ccaf73a48642c86b0fb1ec807d62b3ccf988ce4c159"
DEFAULT_OVERLAY_GENERATED_ON = "2026-12-23"

# Mirrors LioCopyTests.swift banned vocabulary so overlay editorial copy stays traveler-safe.
BANNED_COPY_RE = re.compile(
    r"原|运行|投递|上下文|回执|候选|版本号|核实|对账|读取|查询|确认结果|待\s*#\d+"
    r"|(?<![A-Za-z])(?:run|needs|unknown|scope|receipt|delivery|context|candidate|query"
    r"|reconcil(?:e|iation)|backend|payload|idempotenc(?:y|e)"
    r"|(?:version|request)\s+(?:number|id)|original\s+(?:request|action|operation)"
    r"|(?:check|read|verify)\s+(?:the\s+)?result|pending\s+#\d+)(?![A-Za-z])",
    re.IGNORECASE,
)


def overlay_path(city: str, picks_dir: Path = PICKS_DIR) -> Path:
    if city not in PILOT_CITIES:
        raise proto.PicksProtocolError("unsupported_pilot_city")
    return picks_dir / f"{city}.overlay.v1.json"


def _read_regular(path: Path, limit: int) -> bytes:
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(fd)
        if not (stat.S_ISREG(info.st_mode) and 0 < info.st_size <= limit):
            raise proto.PicksProtocolError("input_file")
        raw = stream.read(limit + 1)
    if len(raw) != info.st_size:
        raise proto.PicksProtocolError("input_file")
    return raw


def _ensure_output_absent(path: Path) -> None:
    try:
        os.lstat(path)
    except FileNotFoundError:
        return
    raise proto.PicksProtocolError("output_exists")


def validate_pilot_overlay_bytes(
    raw: bytes,
    *,
    city: str,
    strict_honesty: bool = True,
    catalog: dict[str, dict] | None = None,
) -> dict[str, Any]:
    """Validate canonical bytes, schema, city isolation, copy hygiene, and v1 pilot fact honesty."""
    if city not in PILOT_CITIES:
        raise proto.PicksProtocolError("unsupported_pilot_city")
    source_catalog = proto.load_places_catalog() if catalog is None else catalog
    doc = proto.validate_overlay(raw, city=city, catalog=source_catalog)
    canonical = proto.build_overlay(
        city=city,
        generated_on=doc["generated_on"],
        entries=doc["entries"],
        catalog=source_catalog,
    )
    if raw != canonical:
        raise proto.PicksProtocolError("non_canonical_overlay")

    recommended_count = 0
    unrecommended_count = 0
    fact_slot_count = 0
    for place_id, entry in doc["entries"].items():
        row = source_catalog[place_id]
        expected_keys = set(proto.CATEGORY_FACT_KEYS.get(row["category"], ()))
        if not expected_keys:
            raise proto.PicksProtocolError("non_core_place_in_overlay")
        actual_keys = set(entry["facts"].keys())
        if actual_keys != expected_keys:
            raise proto.PicksProtocolError("fact_keys_mismatch")

        reason = entry["editorial_reason"]
        if entry["editorial_recommended"]:
            recommended_count += 1
            if not reason or "Trade-off:" not in reason:
                raise proto.PicksProtocolError("editorial_tradeoff_required")
            if BANNED_COPY_RE.search(reason) is not None:
                raise proto.PicksProtocolError("banned_copy_term")
        else:
            unrecommended_count += 1
            if reason is not None:
                raise proto.PicksProtocolError("unrecommended_must_have_null_reason")

        for fact in entry["facts"].values():
            fact_slot_count += 1
            if strict_honesty:
                if (
                    fact.get("status") != "unknown"
                    or fact.get("verified_on") is not None
                    or fact.get("review_due_on") is not None
                    or fact.get("hours") is not None
                    or fact.get("reason") is not None
                    or fact.get("source_url") is not None
                ):
                    raise proto.PicksProtocolError("unverified_fact_must_be_unknown")

    return {
        "city": city,
        "schema": doc["schema"],
        "generated_on": doc["generated_on"],
        "entries": len(doc["entries"]),
        "recommended": recommended_count,
        "unrecommended": unrecommended_count,
        "fact_slots": fact_slot_count,
        "payload_sha256": hashlib.sha256(raw).hexdigest(),
        "bytes": len(raw),
    }


def _load_image_ids(image_manifest_path: Path = IMAGE_MANIFEST_PATH) -> frozenset[str]:
    doc = json.loads(image_manifest_path.read_text(encoding="utf-8"))
    return frozenset(item["id"] for item in doc["images"])


def check_candidates_manifest(
    manifest_path: Path = CANDIDATES_MANIFEST_PATH,
    *,
    places_path: Path = proto.PLACES_PATH,
    candidates_dir: Path = CANDIDATES_DIR,
    image_manifest_path: Path = IMAGE_MANIFEST_PATH,
) -> dict[str, Any]:
    """Cross-check `pilot-sh-bj-candidates.v1.json` against repo sources of truth."""
    places_bytes = places_path.read_bytes()
    actual_sha = hashlib.sha256(places_bytes).hexdigest()
    if actual_sha != EXPECTED_FROZEN_PLACES_SHA256:
        raise proto.PicksProtocolError("places_hash_changed")

    catalog = proto.load_places_catalog(places_path)
    image_ids = _load_image_ids(image_manifest_path)
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("schema") != "g2c-picks-pilot-candidates.1":
        raise proto.PicksProtocolError("unsupported_candidates_schema")
    if manifest.get("base_places_sha256") != actual_sha:
        raise proto.PicksProtocolError("candidates_base_sha_mismatch")
    if manifest.get("base_places_total") != len(catalog):
        raise proto.PicksProtocolError("candidates_base_total_mismatch")

    summary: dict[str, Any] = {}
    for city in PILOT_CITIES:
        city_block = manifest["cities"][city]
        cand_doc = json.loads((candidates_dir / f"{city}.cand.json").read_text(encoding="utf-8"))
        cands_by_id = {c["id"]: c for c in cand_doc["candidates"]}

        accepted_core = [r for r in catalog.values() if r["city"] == city and r["category"] in ("hotel", "food", "attraction")]
        accepted_counts = {
            cat: sum(1 for r in accepted_core if r["category"] == cat)
            for cat in ("hotel", "food", "attraction")
        }
        if city_block["accepted_counts"] != accepted_counts:
            raise proto.PicksProtocolError(f"accepted_counts_mismatch:{city}")

        accepted_with_manifest_img = sorted(r["id"] for r in accepted_core if r["id"] in image_ids)
        accepted_missing_img = sorted(r["id"] for r in accepted_core if r["id"] not in image_ids)
        if city_block["images"]["manifest_registered_ids"] != accepted_with_manifest_img:
            raise proto.PicksProtocolError(f"image_manifest_ids_mismatch:{city}")
        if city_block["images"]["missing_count"] != len(accepted_missing_img):
            raise proto.PicksProtocolError(f"image_missing_count_mismatch:{city}")

        seen_ids: set[str] = set()
        for category, key in (("hotel", "priority_hotels"), ("food", "priority_food")):
            items = city_block[key]
            for item in items:
                pid = item["id"]
                if pid in seen_ids or pid in catalog or pid not in cands_by_id:
                    raise proto.PicksProtocolError(f"invalid_candidate_ref:{pid}")
                seen_ids.add(pid)
                cand = cands_by_id[pid]
                draft = cand["draft"]
                if cand["status"] != "pending" or draft["category"] != category:
                    raise proto.PicksProtocolError(f"candidate_state_mismatch:{pid}")
                if item["name_zh"] != draft["name_zh"] or item["name_en"] != draft["name_en"]:
                    raise proto.PicksProtocolError(f"candidate_name_mismatch:{pid}")
                if item["price_band"] != draft.get("price_band"):
                    raise proto.PicksProtocolError(f"candidate_price_band_mismatch:{pid}")
                if item["source_count"] != len(draft.get("sources", [])):
                    raise proto.PicksProtocolError(f"candidate_source_count_mismatch:{pid}")
                has_door = placelib.has_door_number(draft.get("address_zh"))
                if item["has_door_number"] != has_door:
                    raise proto.PicksProtocolError(f"candidate_door_flag_mismatch:{pid}")
                if item["amap_status"] != cand["amap"]["status"]:
                    raise proto.PicksProtocolError(f"candidate_amap_mismatch:{pid}")
                if item["has_image"] != (pid in image_ids):
                    raise proto.PicksProtocolError(f"candidate_image_flag_mismatch:{pid}")
                if has_door and not draft.get("address_source") and "missing_address_source" not in item["blockers"]:
                    raise proto.PicksProtocolError(f"candidate_blocker_missing:{pid}")
                if cand["location"] is None and "missing_amap_location" not in item["blockers"]:
                    raise proto.PicksProtocolError(f"candidate_location_blocker_missing:{pid}")
                if pid not in image_ids and "missing_images" not in item["blockers"]:
                    raise proto.PicksProtocolError(f"candidate_image_blocker_missing:{pid}")

        summary[city] = {
            "accepted": accepted_counts,
            "priority_hotels": len(city_block["priority_hotels"]),
            "priority_food": len(city_block["priority_food"]),
            "images_registered": len(accepted_with_manifest_img),
            "images_missing": len(accepted_missing_img),
        }
    return {
        "schema": manifest["schema"],
        "base_places_sha256": actual_sha,
        "base_places_total": len(catalog),
        "image_manifest_total": len(image_ids),
        "cities": summary,
    }


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="SH+BJ pilot Lio's Picks packager", allow_abbrev=False)
    sub = parser.add_subparsers(dest="command", required=True)

    p_val = sub.add_parser("validate", allow_abbrev=False)
    p_val.add_argument("--picks-dir", type=Path, default=PICKS_DIR)
    p_val.add_argument(
        "--allow-verified",
        action="store_true",
        help="Disable v1 all-unknown honesty check; use ONLY with real human verification records.",
    )

    p_cand = sub.add_parser("check-candidates", allow_abbrev=False)
    p_cand.add_argument("--manifest", type=Path, default=CANDIDATES_MANIFEST_PATH)

    p_pack = sub.add_parser("pack", allow_abbrev=False)
    p_pack.add_argument("--city", choices=PILOT_CITIES, required=True)
    p_pack.add_argument("--overlay", type=Path, default=None)
    p_pack.add_argument("--revision", type=int, required=True)
    p_pack.add_argument("--min-build", type=int, default=proto.MIN_BUILD)
    p_pack.add_argument("--issued-at", type=int, required=True)
    p_pack.add_argument("--expires-at", type=int, required=True)
    p_pack.add_argument("--out", type=Path, required=True)
    p_pack.add_argument("--key-fd", type=int, default=3)
    p_pack.add_argument(
        "--allow-verified",
        action="store_true",
        help="Disable v1 all-unknown honesty check; use ONLY with real human verification records.",
    )

    p_ver = sub.add_parser("verify", allow_abbrev=False)
    p_ver.add_argument("--city", choices=PILOT_CITIES, required=True)
    p_ver.add_argument("--envelope", type=Path, required=True)
    p_ver.add_argument("--public-key-b64", required=True)
    p_ver.add_argument("--now", type=int, default=None)
    p_ver.add_argument("--skip-expiry", action="store_true")
    p_ver.add_argument("--min-revision", type=int, default=1)

    args = parser.parse_args(argv)
    try:
        if args.command == "validate":
            reports = []
            for city in PILOT_CITIES:
                raw = _read_regular(overlay_path(city, args.picks_dir), proto.MAX_OVERLAY_BYTES)
                reports.append(
                    validate_pilot_overlay_bytes(
                        raw,
                        city=city,
                        strict_honesty=not args.allow_verified,
                    )
                )
            output: dict[str, Any] = {"ok": True, "cities": reports}
        elif args.command == "check-candidates":
            output = {"ok": True, **check_candidates_manifest(args.manifest)}
        elif args.command == "pack":
            src = args.overlay or overlay_path(args.city)
            _ensure_output_absent(args.out)
            raw = _read_regular(src, proto.MAX_OVERLAY_BYTES)
            validate_pilot_overlay_bytes(raw, city=args.city, strict_honesty=not args.allow_verified)
            env_bytes = proto.sign_overlay_with_fd(
                fd=args.key_fd,
                city=args.city,
                revision=args.revision,
                overlay_bytes=raw,
                issued_at=args.issued_at,
                expires_at=args.expires_at,
                min_build=args.min_build,
            )
            created = False
            try:
                with args.out.open("xb") as out:
                    created = True
                    out.write(env_bytes)
                    out.flush()
                    os.fsync(out.fileno())
            except BaseException:
                if created:
                    try:
                        args.out.unlink()
                    except OSError:
                        pass
                raise
            output = {
                "ok": True,
                "schema": proto.SCHEMA_FEED,
                "city": args.city,
                "revision": args.revision,
                "min_build": args.min_build,
                "payload_sha256": hashlib.sha256(raw).hexdigest(),
                "envelope_sha256": hashlib.sha256(env_bytes).hexdigest(),
                "envelope_bytes": len(env_bytes),
            }
        else:
            if args.min_revision < 1:
                raise proto.PicksProtocolError("invalid_min_revision")
            if args.skip_expiry and args.now is not None:
                raise proto.PicksProtocolError("conflicting_expiry_flags")
            check_now = None if args.skip_expiry else (int(time.time()) if args.now is None else args.now)
            env_bytes = _read_regular(args.envelope, proto.MAX_ENVELOPE_BYTES)
            pub_raw = proto._decode_b64_strict(args.public_key_b64)
            manifest, overlay = proto.verify_envelope(
                env_bytes,
                public_key=pub_raw,
                city=args.city,
                now=check_now,
                min_revision=args.min_revision,
            )
            output = {"ok": True, "manifest": manifest, "entries": len(overlay["entries"])}
    except (OSError, ValueError, KeyError, proto.PicksProtocolError) as error:
        code = str(error) if isinstance(error, proto.PicksProtocolError) else error.__class__.__name__
        parser.exit(1, code + "\n")
    sys.stdout.write(compact(output, sort_keys=True).decode("utf-8") + "\n")


if __name__ == "__main__":
    main()
