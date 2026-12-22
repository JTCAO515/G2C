"""Independent Build >= 105 city feed protocol (`g2c.content.picks.1`) and offline Ed25519 signer.

Public overlay payload bytes strictly conform to `LioPicksOverlay.decode` (`g2c-picks-overlay.1`)
in `ios/Modules/CJShell/Sources/CJLioUser/Picks/LioPicksModels.swift`.
Private key loading and signing functions are strictly offline helpers and MUST NOT be imported
by web routes or console modules.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import stat
import sys
import unicodedata
from base64 import b64decode, b64encode
from binascii import Error as Base64Error
from datetime import date, datetime, timedelta, timezone
from functools import lru_cache
from hashlib import sha256
from pathlib import Path
from urllib.parse import urlsplit

from cj_strict_json import compact, reject_duplicates
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey


class PicksProtocolError(ValueError):
    """Fixed validation or signature error code; never echoes raw payloads or key material."""


SCHEMA_OVERLAY = "g2c-picks-overlay.1"
SCHEMA_FEED = "g2c.content.picks.1"
MIN_BUILD = 105
PILOT_CITIES: tuple[str, ...] = ("beijing", "shanghai")
DEFAULT_REVIEW_DAYS = 30
MAX_OVERLAY_BYTES = 1_048_576
MAX_ENVELOPE_BYTES = 1_500_000
MAX_REVISION = 2**31 - 1
MAX_LIFETIME = 30 * 86400
MAX_TEXT_LENGTH = 280
MAX_URL_LENGTH = 2048
MAX_JSON_DEPTH = 6
CHINA_TZ = timezone(timedelta(hours=8))

# Build 103 public key from DEC-05 isolation boundary: Build >= 105 picks signing MUST use a new keypair.
FORBIDDEN_B103_PUBLIC_KEY = b64decode("KWF5UnEtWRD0n9z+ODL/1HuvmnT6tR9HxtqPQ/dvDV8=", validate=True)
RESOURCES = Path(__file__).resolve().parents[2] / "ios/Modules/CJShell/Sources/CJLioUser/Resources"
PLACES_PATH = RESOURCES / "LioPlaces.v1.json"

ROOT_KEYS = frozenset({"schema", "generated_on", "entries"})
ENTRY_KEYS = frozenset({"editorial_recommended", "editorial_reason", "facts"})
FACT_KEYS: tuple[str, ...] = (
    "english_front_desk",
    "english_menu",
    "human_ordering",
    "local_phone_required",
    "booking_rule",
    "noise_level",
)
FACT_KEY_SET = frozenset(FACT_KEYS)
CATEGORY_FACT_KEYS: dict[str, tuple[str, ...]] = {
    "hotel": ("english_front_desk", "noise_level"),
    "food": ("english_menu", "human_ordering", "local_phone_required"),
    "attraction": ("booking_rule",),
}
FACT_FIELDS = frozenset({"status", "hours", "reason", "verified_on", "review_due_on", "source_url"})
FACT_STATUSES: tuple[str, ...] = ("satisfied", "unsatisfied", "unknown")
FACT_STATUS_SET = frozenset(FACT_STATUSES)

ENVELOPE_KEYS = frozenset({"manifest", "payload", "signature"})
MANIFEST_KEYS = frozenset({
    "schema",
    "city",
    "revision",
    "min_build",
    "issued_at",
    "expires_at",
    "payload_sha256",
})

# Internal workbench audit metadata stripped automatically by build_overlay and rejected on wire validation.
INTERNAL_AUDIT_FIELDS = frozenset({
    "verifier",
    "reviewer",
    "author",
    "correction_ticket_id",
    "revoked_reason",
    "revoked_by",
    "revoked_at",
    "ticket_id",
    "notes",
    "internal_note",
    "updated_at",
    "updated_by",
    "verified_by",
    "editorial_author",
    "editorial_reviewer",
    "editorial_updated_at",
})

_ISO_DAY = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")
_HEX64 = re.compile(r"^[0-9a-f]{64}$")
_NEWLINES_AND_SEPARATORS = frozenset("\r\n\v\f\x1c\x1d\x1e\x85\u2028\u2029")


def _require(condition: object, code: str) -> None:
    if not condition:
        raise PicksProtocolError(code)


def _is_int(value: object, low: int, high: int) -> bool:
    return type(value) is int and low <= value <= high


def _has_control_or_newline(text: str) -> bool:
    for ch in text:
        if ch in _NEWLINES_AND_SEPARATORS or unicodedata.category(ch) in {"Cc", "Cf", "Cs", "Zl", "Zp"}:
            return True
    return False


def _reject_constant(_value: str):
    raise PicksProtocolError("invalid_json")


def _check_depth(value: object, depth: int) -> None:
    if isinstance(value, dict):
        _require(depth <= MAX_JSON_DEPTH, "invalid_json")
        for item in value.values():
            _check_depth(item, depth + 1)
    elif isinstance(value, list):
        _require(depth <= MAX_JSON_DEPTH, "invalid_json")
        for item in value:
            _check_depth(item, depth + 1)


def _decode_json(raw: bytes, *, max_bytes: int) -> dict:
    _require(type(raw) is bytes and 0 < len(raw) <= max_bytes, "too_large")
    try:
        obj = json.loads(
            raw.decode("utf-8"),
            object_pairs_hook=reject_duplicates(PicksProtocolError, "invalid_json"),
            parse_constant=_reject_constant,
        )
    except PicksProtocolError:
        raise
    except (ValueError, UnicodeDecodeError, RecursionError):
        raise PicksProtocolError("invalid_json") from None
    _require(type(obj) is dict, "invalid_json")
    _check_depth(obj, 1)
    return obj


@lru_cache(maxsize=1)
def _load_default_catalog() -> dict[str, dict]:
    return _read_places_catalog(PLACES_PATH)


def _read_places_catalog(path: Path) -> dict[str, dict]:
    raw = path.read_bytes()
    doc = json.loads(raw.decode("utf-8"), object_pairs_hook=reject_duplicates(PicksProtocolError, "catalog_duplicate"))
    _require(type(doc) is dict and doc.get("version") == "g2c-places-app.1", "places_catalog")
    places = doc.get("places")
    _require(type(places) is list and len(places) > 0, "places_catalog")
    by_id: dict[str, dict] = {}
    for row in places:
        _require(type(row) is dict and type(row.get("id")) is str and type(row.get("city")) is str, "places_catalog")
        place_id = row["id"]
        _require(place_id not in by_id, "catalog_duplicate")
        by_id[place_id] = row
    return by_id


def load_places_catalog(path: Path | None = None) -> dict[str, dict]:
    """Load read-only place metadata keyed strictly by stable `place.id`."""
    if path is None:
        return dict(_load_default_catalog())
    return _read_places_catalog(path)


def available_cities(catalog: dict[str, dict] | None = None) -> tuple[str, ...]:
    source = _load_default_catalog() if catalog is None else catalog
    return tuple(sorted({row["city"] for row in source.values()}))


def city_place_ids(city: str, catalog: dict[str, dict] | None = None) -> frozenset[str]:
    source = _load_default_catalog() if catalog is None else catalog
    ids = frozenset(place_id for place_id, row in source.items() if row["city"] == city)
    _require(bool(ids), "unknown_city")
    return ids


def china_today(timestamp: float | None = None) -> str:
    """Return `YYYY-MM-DD` evaluated in Asia/Shanghai (UTC+8) to match LioCalendarDay."""
    if timestamp is None:
        dt = datetime.now(CHINA_TZ)
    else:
        dt = datetime.fromtimestamp(timestamp, CHINA_TZ)
    return dt.date().isoformat()


def parse_iso_day(value: object) -> date:
    """Strict Gregorian calendar day matching LioCalendarDay(isoDate:)."""
    _require(type(value) is str and bool(_ISO_DAY.fullmatch(value)), "invalid_date")
    year, month, day = int(value[0:4]), int(value[5:7]), int(value[8:10])
    _require(1970 <= year <= 2100 and 1 <= month <= 12 and 1 <= day <= 31, "invalid_date")
    try:
        return date(year, month, day)
    except ValueError:
        raise PicksProtocolError("invalid_date") from None


def default_review_due_on(verified_on: str, *, days: int = DEFAULT_REVIEW_DAYS) -> str:
    """Compute default review due date (+30 days per DEC-04) from `verified_on`."""
    _require(_is_int(days, 0, 365), "invalid_date_range")
    return (parse_iso_day(verified_on) + timedelta(days=days)).isoformat()


def is_review_expired(review_due_on: str | None, *, as_of: str | None = None) -> bool:
    if review_due_on is None:
        return False
    today = parse_iso_day(china_today() if as_of is None else as_of)
    return parse_iso_day(review_due_on) < today


def validate_place_id(place_id: object) -> str:
    _require(type(place_id) is str and bool(place_id), "invalid_value")
    _require(place_id.strip() == place_id and not _has_control_or_newline(place_id), "invalid_value")
    return place_id


def validate_optional_text(value: object, *, strip: bool = False) -> str | None:
    if value is None:
        return None
    _require(type(value) is str, "invalid_value")
    text = value.strip() if strip else value
    if strip and not text:
        return None
    _require(
        bool(text)
        and text.strip() == text
        and len(text) <= MAX_TEXT_LENGTH
        and not _has_control_or_newline(text),
        "invalid_value",
    )
    return text


def validate_optional_https_url(value: object, *, strip: bool = False) -> str | None:
    if value is None:
        return None
    _require(type(value) is str, "invalid_source_url")
    text = value.strip() if strip else value
    if strip and not text:
        return None
    _require(
        bool(text)
        and len(text) <= MAX_URL_LENGTH
        and text.strip() == text
        and not any(ch.isspace() for ch in text)
        and not _has_control_or_newline(text),
        "invalid_source_url",
    )
    try:
        parts = urlsplit(text)
        _ = parts.port
    except ValueError:
        raise PicksProtocolError("invalid_source_url") from None
    _require(
        parts.scheme.lower() == "https"
        and bool(parts.hostname)
        and parts.username is None
        and parts.password is None
        and "@" not in parts.netloc,
        "invalid_source_url",
    )
    return text


def strip_audit_fields(record: dict) -> dict:
    """Return a shallow copy of an entry or fact dict with internal audit fields removed."""
    _require(type(record) is dict, "invalid_value")
    return {key: value for key, value in record.items() if key not in INTERNAL_AUDIT_FIELDS}


def _validate_fact(raw_fact: object, *, strip_audit: bool) -> dict:
    _require(type(raw_fact) is dict, "invalid_value")
    fact = strip_audit_fields(raw_fact) if strip_audit else raw_fact
    keys = set(fact.keys())
    _require("status" in keys, "missing_field")
    _require(keys.issubset(FACT_FIELDS), "unexpected_key")
    status = fact["status"]
    _require(type(status) is str and status in FACT_STATUS_SET, "invalid_value")
    hours = validate_optional_text(fact.get("hours"))
    reason = validate_optional_text(fact.get("reason"))
    raw_verified = fact.get("verified_on")
    raw_due = fact.get("review_due_on")
    verified_on = None if raw_verified is None else parse_iso_day(raw_verified).isoformat()
    review_due_on = None if raw_due is None else parse_iso_day(raw_due).isoformat()
    if verified_on is not None and review_due_on is not None:
        _require(review_due_on >= verified_on, "invalid_date_range")
    source_url = validate_optional_https_url(fact.get("source_url"))
    canonical: dict[str, str | None] = {"status": status}
    if hours is not None:
        canonical["hours"] = hours
    if reason is not None:
        canonical["reason"] = reason
    if "verified_on" in fact or verified_on is not None:
        canonical["verified_on"] = verified_on
    if "review_due_on" in fact or review_due_on is not None:
        canonical["review_due_on"] = review_due_on
    if source_url is not None:
        canonical["source_url"] = source_url
    return canonical


def _validate_entry(raw_entry: object, *, strip_audit: bool) -> dict:
    _require(type(raw_entry) is dict, "invalid_value")
    entry = strip_audit_fields(raw_entry) if strip_audit else raw_entry
    keys = set(entry.keys())
    _require(keys == ENTRY_KEYS, "unexpected_key" if ENTRY_KEYS.issubset(keys) else "missing_field")
    recommended = entry["editorial_recommended"]
    _require(type(recommended) is bool, "invalid_value")
    reason = validate_optional_text(entry["editorial_reason"])
    raw_facts = entry["facts"]
    _require(type(raw_facts) is dict, "invalid_value")
    facts: dict[str, dict] = {}
    for fact_key, raw_fact in raw_facts.items():
        _require(type(fact_key) is str and fact_key in FACT_KEY_SET, "unexpected_key")
        if raw_fact is None:
            continue
        facts[fact_key] = _validate_fact(raw_fact, strip_audit=strip_audit)
    return {
        "editorial_recommended": recommended,
        "editorial_reason": reason,
        "facts": facts,
    }


def build_overlay(
    *,
    city: str,
    generated_on: str,
    entries: dict[str, dict],
    catalog: dict[str, dict] | None = None,
) -> bytes:
    """Build canonical `g2c-picks-overlay.1` bytes, stripping internal audit metadata and validating strictly."""
    source = _load_default_catalog() if catalog is None else catalog
    valid_ids = city_place_ids(city, source)
    day = parse_iso_day(generated_on).isoformat()
    _require(type(entries) is dict, "invalid_value")
    clean_entries: dict[str, dict] = {}
    for raw_place_id, raw_entry in entries.items():
        place_id = validate_place_id(raw_place_id)
        _require(place_id in valid_ids, "unknown_place_for_city")
        clean_entries[place_id] = _validate_entry(raw_entry, strip_audit=True)
    document = {
        "schema": SCHEMA_OVERLAY,
        "generated_on": day,
        "entries": clean_entries,
    }
    raw = compact(document, sort_keys=True)
    _require(len(raw) <= MAX_OVERLAY_BYTES, "too_large")
    validate_overlay(raw, city=city, catalog=source)
    return raw


def validate_overlay(
    raw: bytes,
    *,
    city: str | None = None,
    catalog: dict[str, dict] | None = None,
) -> dict:
    """Strictly validate public `g2c-picks-overlay.1` wire bytes; rejects unknown keys including audit fields."""
    source = _load_default_catalog() if catalog is None else catalog
    root = _decode_json(raw, max_bytes=MAX_OVERLAY_BYTES)
    root_keys = set(root.keys())
    _require(root_keys == ROOT_KEYS, "unexpected_key" if ROOT_KEYS.issubset(root_keys) else "missing_field")
    _require(root["schema"] == SCHEMA_OVERLAY, "unsupported_schema")
    generated_on = parse_iso_day(root["generated_on"]).isoformat()
    raw_entries = root["entries"]
    _require(type(raw_entries) is dict, "invalid_value")
    valid_ids = city_place_ids(city, source) if city is not None else frozenset(source.keys())
    decoded_entries: dict[str, dict] = {}
    for raw_place_id, raw_entry in raw_entries.items():
        place_id = validate_place_id(raw_place_id)
        _require(place_id in valid_ids, "unknown_place_for_city")
        decoded_entries[place_id] = _validate_entry(raw_entry, strip_audit=False)
    return {
        "schema": SCHEMA_OVERLAY,
        "generated_on": generated_on,
        "entries": decoded_entries,
    }


def _decode_b64_strict(value: object) -> bytes:
    _require(type(value) is str, "invalid_base64")
    try:
        raw = b64decode(value, validate=True)
    except (Base64Error, ValueError):
        raise PicksProtocolError("invalid_base64") from None
    _require(b64encode(raw).decode("ascii") == value, "invalid_base64")
    return raw


def canonical_manifest_bytes(manifest: dict) -> bytes:
    """Canonical bytes signed by the Build >= 105 offline Ed25519 key."""
    return compact(manifest, sort_keys=True)


def _reject_b103_key(public_key: Ed25519PublicKey) -> None:
    _require(public_key.public_bytes_raw() != FORBIDDEN_B103_PUBLIC_KEY, "forbidden_b103_key")


def _validate_manifest(manifest: object, *, expected_city: str | None = None, catalog: dict[str, dict] | None = None) -> dict:
    _require(type(manifest) is dict, "invalid_manifest")
    keys = set(manifest.keys())
    _require(keys == MANIFEST_KEYS, "unexpected_key" if MANIFEST_KEYS.issubset(keys) else "missing_field")
    _require(manifest["schema"] == SCHEMA_FEED, "unsupported_schema")
    city = manifest["city"]
    _require(type(city) is str and bool(city), "unknown_city")
    city_place_ids(city, catalog)
    if expected_city is not None:
        _require(city == expected_city, "city_mismatch")
    _require(_is_int(manifest["revision"], 1, MAX_REVISION), "invalid_revision")
    _require(_is_int(manifest["min_build"], MIN_BUILD, MAX_REVISION), "invalid_min_build")
    issued_at, expires_at = manifest["issued_at"], manifest["expires_at"]
    _require(_is_int(issued_at, 1, 2**62), "invalid_lifetime")
    _require(_is_int(expires_at, issued_at + 1, issued_at + MAX_LIFETIME), "invalid_lifetime")
    digest = manifest["payload_sha256"]
    _require(type(digest) is str and bool(_HEX64.fullmatch(digest)), "invalid_digest")
    return {
        "schema": SCHEMA_FEED,
        "city": city,
        "revision": manifest["revision"],
        "min_build": manifest["min_build"],
        "issued_at": issued_at,
        "expires_at": expires_at,
        "payload_sha256": digest,
    }


def build_manifest(
    *,
    city: str,
    revision: int,
    overlay_bytes: bytes,
    issued_at: int,
    expires_at: int,
    min_build: int = MIN_BUILD,
    catalog: dict[str, dict] | None = None,
) -> dict:
    validate_overlay(overlay_bytes, city=city, catalog=catalog)
    manifest = {
        "schema": SCHEMA_FEED,
        "city": city,
        "revision": revision,
        "min_build": min_build,
        "issued_at": issued_at,
        "expires_at": expires_at,
        "payload_sha256": sha256(overlay_bytes).hexdigest(),
    }
    return _validate_manifest(manifest, expected_city=city, catalog=catalog)


def load_ed25519_private_key_from_fd(
    fd: int,
    *,
    expected_public_key: bytes | None = None,
) -> Ed25519PrivateKey:
    """Offline-only helper: read a raw 32-byte Ed25519 seed from an already-open 0600 FD."""
    info = os.fstat(fd)
    _require(
        stat.S_ISREG(info.st_mode)
        and info.st_uid == os.getuid()
        and info.st_nlink == 1
        and stat.S_IMODE(info.st_mode) == 0o600
        and info.st_size == 32,
        "private_key_file",
    )
    secret = os.pread(fd, 33, 0)
    _require(len(secret) == 32, "private_key_file")
    key = Ed25519PrivateKey.from_private_bytes(secret)
    pub = key.public_key()
    _reject_b103_key(pub)
    if expected_public_key is not None:
        _require(pub.public_bytes_raw() == expected_public_key, "wrong_key")
    return key


def sign_envelope(
    *,
    city: str,
    revision: int,
    overlay_bytes: bytes,
    private_key: Ed25519PrivateKey,
    issued_at: int,
    expires_at: int,
    min_build: int = MIN_BUILD,
    catalog: dict[str, dict] | None = None,
) -> bytes:
    """Offline-only helper: wrap canonical `g2c-picks-overlay.1` bytes in a signed `g2c.content.picks.1` envelope."""
    _require(isinstance(private_key, Ed25519PrivateKey), "invalid_key")
    pub = private_key.public_key()
    _reject_b103_key(pub)
    manifest = build_manifest(
        city=city,
        revision=revision,
        overlay_bytes=overlay_bytes,
        issued_at=issued_at,
        expires_at=expires_at,
        min_build=min_build,
        catalog=catalog,
    )
    signature = private_key.sign(canonical_manifest_bytes(manifest))
    envelope_bytes = compact(
        {
            "manifest": manifest,
            "payload": b64encode(overlay_bytes).decode("ascii"),
            "signature": b64encode(signature).decode("ascii"),
        },
        sort_keys=True,
    )
    _require(len(envelope_bytes) <= MAX_ENVELOPE_BYTES, "too_large")
    verify_envelope(envelope_bytes, public_key=pub, city=city, catalog=catalog)
    return envelope_bytes


def sign_overlay_with_fd(
    *,
    fd: int,
    city: str,
    revision: int,
    overlay_bytes: bytes,
    issued_at: int,
    expires_at: int,
    min_build: int = MIN_BUILD,
    expected_public_key: bytes | None = None,
    catalog: dict[str, dict] | None = None,
) -> bytes:
    """Offline-only helper: load Ed25519 private key from `fd` (never argv/env) and sign overlay envelope."""
    key = load_ed25519_private_key_from_fd(fd, expected_public_key=expected_public_key)
    return sign_envelope(
        city=city,
        revision=revision,
        overlay_bytes=overlay_bytes,
        private_key=key,
        issued_at=issued_at,
        expires_at=expires_at,
        min_build=min_build,
        catalog=catalog,
    )


def verify_envelope(
    envelope_bytes: bytes,
    *,
    public_key: bytes | Ed25519PublicKey,
    city: str | None = None,
    now: int | None = None,
    min_revision: int = 1,
    catalog: dict[str, dict] | None = None,
) -> tuple[dict, dict]:
    """Verify a signed `g2c.content.picks.1` envelope and return `(manifest, overlay)`."""
    if isinstance(public_key, bytes):
        _require(len(public_key) == 32, "invalid_key")
        pub = Ed25519PublicKey.from_public_bytes(public_key)
    elif isinstance(public_key, Ed25519PublicKey):
        pub = public_key
    else:
        raise PicksProtocolError("invalid_key")
    _reject_b103_key(pub)
    outer = _decode_json(envelope_bytes, max_bytes=MAX_ENVELOPE_BYTES)
    keys = set(outer.keys())
    _require(keys == ENVELOPE_KEYS, "unexpected_key" if ENVELOPE_KEYS.issubset(keys) else "missing_field")
    manifest = _validate_manifest(outer["manifest"], expected_city=city, catalog=catalog)
    _require(manifest["revision"] >= min_revision, "revision_rollback")
    if now is not None:
        _require(type(now) is int, "invalid_value")
        _require(manifest["issued_at"] <= now < manifest["expires_at"], "expired_or_not_yet_valid")
    payload_bytes = _decode_b64_strict(outer["payload"])
    signature = _decode_b64_strict(outer["signature"])
    _require(len(signature) == 64, "invalid_signature")
    _require(sha256(payload_bytes).hexdigest() == manifest["payload_sha256"], "digest_mismatch")
    try:
        pub.verify(signature, canonical_manifest_bytes(manifest))
    except InvalidSignature:
        raise PicksProtocolError("invalid_signature") from None
    overlay = validate_overlay(payload_bytes, city=manifest["city"], catalog=catalog)
    return manifest, overlay


def _read_regular_file(path: Path, limit: int) -> bytes:
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(fd)
        _require(stat.S_ISREG(info.st_mode) and 0 < info.st_size <= limit, "input_file")
        raw = stream.read(limit + 1)
    _require(len(raw) == info.st_size, "input_file")
    return raw


def main(argv: list[str] | None = None) -> None:
    """Offline CLI for validating overlays and signing/verifying Build >= 105 envelopes (private key via FD 3)."""
    parser = argparse.ArgumentParser(description="g2c.content.picks.1 offline signer", allow_abbrev=False)
    sub = parser.add_subparsers(dest="command", required=True)

    p_val = sub.add_parser("validate", allow_abbrev=False)
    p_val.add_argument("--city", required=True)
    p_val.add_argument("--overlay", type=Path, required=True)

    p_sign = sub.add_parser("sign", allow_abbrev=False)
    p_sign.add_argument("--city", required=True)
    p_sign.add_argument("--revision", type=int, required=True)
    p_sign.add_argument("--min-build", type=int, default=MIN_BUILD)
    p_sign.add_argument("--issued-at", type=int, required=True)
    p_sign.add_argument("--expires-at", type=int, required=True)
    p_sign.add_argument("--overlay", type=Path, required=True)
    p_sign.add_argument("--out", type=Path, required=True)
    p_sign.add_argument("--key-fd", type=int, default=3)

    p_ver = sub.add_parser("verify", allow_abbrev=False)
    p_ver.add_argument("--city", required=True)
    p_ver.add_argument("--envelope", type=Path, required=True)
    p_ver.add_argument("--public-key-b64", required=True)
    p_ver.add_argument("--now", type=int, default=None)

    args = parser.parse_args(argv)
    try:
        if args.command == "validate":
            raw = _read_regular_file(args.overlay, MAX_OVERLAY_BYTES)
            overlay = validate_overlay(raw, city=args.city)
            result = {
                "schema": overlay["schema"],
                "city": args.city,
                "generated_on": overlay["generated_on"],
                "entries": len(overlay["entries"]),
                "payload_sha256": sha256(raw).hexdigest(),
            }
        elif args.command == "sign":
            raw = _read_regular_file(args.overlay, MAX_OVERLAY_BYTES)
            env_bytes = sign_overlay_with_fd(
                fd=args.key_fd,
                city=args.city,
                revision=args.revision,
                overlay_bytes=raw,
                issued_at=args.issued_at,
                expires_at=args.expires_at,
                min_build=args.min_build,
            )
            with args.out.open("xb") as out:
                out.write(env_bytes)
                out.flush()
                os.fsync(out.fileno())
            result = {
                "schema": SCHEMA_FEED,
                "city": args.city,
                "revision": args.revision,
                "min_build": args.min_build,
                "payload_sha256": sha256(raw).hexdigest(),
                "envelope_sha256": sha256(env_bytes).hexdigest(),
            }
        else:
            env_bytes = _read_regular_file(args.envelope, MAX_ENVELOPE_BYTES)
            pub_raw = _decode_b64_strict(args.public_key_b64)
            manifest, overlay = verify_envelope(env_bytes, public_key=pub_raw, city=args.city, now=args.now)
            result = {"manifest": manifest, "entries": len(overlay["entries"])}
    except (OSError, PicksProtocolError) as error:
        code = str(error) if isinstance(error, PicksProtocolError) else "offline_io_error"
        parser.exit(1, code + "\n")
    sys.stdout.write(json.dumps(result, ensure_ascii=False, sort_keys=True) + "\n")


if __name__ == "__main__":
    main()
