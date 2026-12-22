"""Build 103 data bounds. Local callers cannot opt into the offline Hong Kong profile."""
from base64 import b64encode
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re
import unicodedata

from cj_strict_json import compact, reject_duplicates
from PIL import Image


class ContentError(ValueError):
    """A fixed rejection code, never a payload or a parser's raw input."""


CITY = "beijing"
BUILD = 103
MAX_BYTES = 65536
MAX_REVISION = 2**31 - 1
MAX_LIFETIME = 30 * 86400
RESOURCES = Path(__file__).resolve().parents[2] / "ios/Modules/CJShell/Sources/CJLioUser/Resources"
FIXED = dict(schema="g2c.content.1", environment="local", channel="internal",
             min_build=BUILD, max_build=BUILD, city=CITY,
             capabilities=["metro_tile", "hotel_intro", "stay_order"])
FIELDS = FIXED.keys() | {"revision", "issued_at", "expires_at", "rollout_bps", "metro_tile", "hotels", "stay_order"}
HOTEL_FIELDS = {"id", "intro_short_zh", "intro_short_en", "source", "verified_at", "valid_until"}
LINK = re.compile(r"(?i)://|www\.|(?:javascript|data|file|mailto|tel|https?|ftp|vbscript):|"
                  r"(?:[a-z0-9-]+\.)+[a-z]{2,}\b|//|[<>]")


def require(condition, code):
    if not condition:
        raise ContentError(code)


def integer(value, low, high):
    return type(value) is int and low <= value <= high


def decode(raw: bytes) -> dict:
    require(type(raw) is bytes and 0 < len(raw) <= MAX_BYTES, "json_size")
    try:
        obj = json.loads(raw.decode("utf-8"), object_pairs_hook=reject_duplicates(ValueError, "duplicate"))
    except (ValueError, RecursionError):
        raise ContentError("invalid_json") from None
    require(type(obj) is dict, "object_required")
    return obj


def beijing_hotel_rows() -> tuple[dict, ...]:
    metro = json.loads((RESOURCES / "Metro/LioMetroMap.beijing.v1.json").read_bytes(),
                       object_pairs_hook=reject_duplicates(ContentError, "catalog_duplicate"))
    require(metro["schema"] == "lio.metro.v1" and metro["city"] == CITY, "metro_catalog")
    places = json.loads((RESOURCES / "LioPlaces.v1.json").read_bytes(),
                        object_pairs_hook=reject_duplicates(ContentError, "catalog_duplicate"))
    require(places["version"] == "g2c-places-app.1", "places_catalog")
    rows = tuple(p for p in places["places"] if p["city"] == CITY and p["category"] == "hotel")
    ids = tuple(p["id"] for p in rows)
    require(ids and len(set(ids)) == len(ids), "hotel_catalog")
    return rows


def beijing_hotels() -> tuple[str, ...]:
    return tuple(row["id"] for row in beijing_hotel_rows())


def beijing_tile() -> bytes:
    return (RESOURCES / "LioAssets.xcassets/MetroTile-beijing.imageset/tile@2x.png").read_bytes()


def check_png(raw: bytes) -> None:
    require(type(raw) is bytes and 1 <= len(raw) <= 2097152, "png_size")
    require(raw.endswith(b"\0\0\0\0IEND\xaeB\x60\x82"), "png_end")
    # Reject concatenated files, animation and arbitrary embedded text before Pillow opens the stream.
    offset = 8
    while offset < len(raw):
        kind = raw[offset + 4:offset + 8]
        require(kind in {b"IHDR", b"PLTE", b"IDAT", b"tRNS", b"gAMA", b"sRGB", b"pHYs", b"cHRM", b"IEND"},
                "png_chunk")
        offset += 12 + int.from_bytes(raw[offset:offset + 4], "big")
        require(offset <= len(raw) and (kind == b"IEND") == (offset == len(raw)), "png_structure")
    try:
        with Image.open(BytesIO(raw), formats=["PNG"]) as image:
            require(1 <= image.width <= 2048 and 1 <= image.height <= 2048, "png_dimensions")
            image.verify()
        with Image.open(BytesIO(raw), formats=["PNG"]) as image:
            image.load()
    except (OSError, SyntaxError, Image.DecompressionBombError, ValueError, OverflowError):
        raise ContentError("invalid_png") from None


def check_intro(value):
    require(type(value) is str and value.strip() and len(value) <= 280, "intro_length")
    require(not any(unicodedata.category(c) in {"Cc", "Cf", "Cs", "Zl", "Zp"} for c in value)
            and not LINK.search(unicodedata.normalize("NFKC", value)), "intro_plain_text")


def validate(raw: bytes, png: bytes | None, ids: tuple[str, ...], now: int) -> dict:
    return _validate(raw, png, ids, now, FIXED)


def validate_hk(raw: bytes, png: bytes, ids: tuple[str, ...], now: int) -> dict:
    return _validate(raw, png, ids, now, dict(FIXED, environment="hk-beta"))


def _validate(raw, png, ids, now, target):
    data = decode(raw)
    require(data.keys() == FIELDS and all(data[k] == v for k, v in target.items())
            and type(data["min_build"]) is int and type(data["max_build"]) is int, "target")
    require(integer(data["revision"], 1, MAX_REVISION) and integer(data["rollout_bps"], 1, 10000), "range")
    issued, expires = data["issued_at"], data["expires_at"]
    require(integer(issued, 1, now) and integer(expires, now + 1, issued + MAX_LIFETIME), "lifetime")
    tile = data["metro_tile"]
    if png is None:
        require(tile is None, "missing_png")
    else:
        check_png(png)
        require(type(tile) is dict and type(tile.get("bytes")) is int
                and tile == {"bytes": len(png), "sha256": sha256(png).hexdigest()}, "png_binding")
    hotels, order = data["hotels"], data["stay_order"]
    require(type(order) is list and (not order or (len(order) == len(ids)
            and all(type(i) is str for i in order) and set(order) == set(ids))), "stay_order")
    require(type(hotels) is list and len(hotels) <= len(ids), "hotel_count")
    seen = set()
    for item in hotels:
        require(type(item) is dict and item.keys() == HOTEL_FIELDS, "hotel_fields")
        key = item["id"]
        require(key in ids and key not in seen, "hotel_id")
        seen.add(key)
        for field in ("intro_short_zh", "intro_short_en"):
            check_intro(item[field])
        require(type(item["source"]) is str and re.fullmatch(r"[a-z0-9_-]{1,64}", item["source"]), "source")
        require(integer(item["verified_at"], 1, issued) and integer(item["valid_until"], now + 1, expires),
                "hotel_time")
    require(len(envelope(raw, bytes(64))) <= MAX_BYTES, "envelope_size")
    return data


def envelope(raw: bytes, signature: bytes) -> bytes:
    return compact({"payload": b64encode(raw).decode("ascii"), "signature": b64encode(signature).decode("ascii")})


def build_payload(*, revision: int, issued_at: int, expires_at: int, rollout_bps: int,
                  hotels: list, stay_order: list, png: bytes | None = None) -> bytes:
    """Encode a candidate. The draft boundary validates these exact bytes before review."""
    tile = None if png is None else {"bytes": len(png), "sha256": sha256(png).hexdigest()}
    return compact(dict(FIXED, revision=revision, issued_at=issued_at, expires_at=expires_at,
                        rollout_bps=rollout_bps, metro_tile=tile, hotels=hotels, stay_order=stay_order),
                   sort_keys=True)
