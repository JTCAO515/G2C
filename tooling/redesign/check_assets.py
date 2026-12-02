"""Validate the R1 image registry and measure a bundled image's average sRGB color."""

import argparse
import json
from pathlib import Path
import re
import sys

from PIL import Image, ImageStat
from pillow_heif import register_heif_opener

ROOT = Path(__file__).resolve().parents[2]
if not __package__:
    sys.path.insert(0, str(ROOT))
from backend.strict_json.cj_strict_json import compact, reject_duplicates

RESOURCES = ROOT / "ios/Modules/CJShell/Sources/CJLioUser/Resources/Redesign"
CATALOG = "RedesignAssets.xcassets"
SUPPORT_FILES = {"assets.v1.json", "LioHowTo.v1.json", "NOTICE.md"}
FONT_SUFFIXES = {".otf", ".txt", ".md"}
BUDGET = 6_000_000
LIMITS = {"cover": 220_000, "idea": 70_000, "option": 30_000, "howto": 45_000,
          "sticker": 90_000, "launch": 90_000}
SIZE = {"idea": (1024, 768), "option": (512, 512), "howto": (768, 768),
        "sticker": (1024, 1024)}
FIXTURE_ID = "fixture.ra1.placeholder"
REQUIRED_FIELDS = {"id", "kind", "city", "asset", "width", "height", "dominant",
                   "alt_zh", "alt_en", "hook_zh", "hook_en", "prompt", "tool",
                   "generated_at", "approved_by"}
TEXT_FIELDS = ("id", "kind", "asset", "dominant", "alt_zh", "alt_en", "prompt", "tool", "generated_at")
register_heif_opener()


def read_json(path):
    def reject_constant(_):
        raise ValueError("non-finite artwork JSON number")

    value = json.loads(
        path.read_text(encoding="utf-8"),
        object_pairs_hook=reject_duplicates(ValueError, "duplicate artwork JSON key"),
        parse_constant=reject_constant,
    )
    try:
        compact(value)
    except ValueError as error:
        raise ValueError("invalid artwork JSON scalar") from error
    return value


def dimensions_for(row):
    if row["id"] == FIXTURE_ID:
        return (48, 48)
    if row["kind"] == "cover":
        return (1080, 1920) if row["id"].endswith(".tall") else (1536, 1024)
    if row["kind"] == "launch":
        return (228, 228)
    return SIZE[row["kind"]]


def validate_entry(row):
    if not isinstance(row, dict):
        raise ValueError("manifest entries must be objects")
    if missing := REQUIRED_FIELDS - row.keys():
        raise ValueError(f"{row.get('id', 'entry')}: missing fields {', '.join(sorted(missing))}")
    for key in TEXT_FIELDS:
        if not isinstance(row[key], str) or not row[key].strip():
            raise ValueError(f"{key} must be a non-empty string")
    asset_id = row["id"]
    kind = row["kind"]
    if kind not in LIMITS:
        raise ValueError(f"{asset_id}: unknown kind {kind}")
    if not re.fullmatch(r"RD[A-Za-z0-9]+", row["asset"]):
        raise ValueError(f"{asset_id}: invalid asset name")
    if not re.fullmatch(r"#[0-9a-fA-F]{6}", row["dominant"]):
        raise ValueError(f"{asset_id}: invalid dominant color")
    for key in ("city", "hook_zh", "hook_en", "approved_by"):
        if row[key] is not None and (not isinstance(row[key], str) or not row[key].strip()):
            raise ValueError(f"{asset_id}: {key} must be null or non-empty text")
    if kind in {"idea", "cover"} and not row["city"]:
        raise ValueError(f"{asset_id}: missing city")
    if kind == "idea" and (not row["hook_zh"] or not row["hook_en"]):
        raise ValueError(f"{asset_id}: missing bilingual hook")
    if asset_id.startswith("lio.") and not re.fullmatch(r"JT \d{4}-\d{2}-\d{2}", row["approved_by"] or ""):
        raise ValueError(f"{asset_id}: missing JT approval")

    width, height = row["width"], row["height"]
    max_width, max_height = dimensions_for(row)
    if (type(width) is not int or type(height) is not int
            or not 0 < width <= max_width or not 0 < height <= max_height
            or width * max_height != height * max_width):
        raise ValueError(f"{asset_id}: dimensions must fit {max_width}×{max_height} at that aspect ratio")


def validate_image(imageset, row):
    asset_id = row["id"]
    entries = read_json(imageset / "Contents.json")["images"]
    if len(entries) != 1 or entries[0].get("scale") != "3x" or entries[0].get("idiom") != "universal":
        raise ValueError(f"{asset_id}: expected one universal @3x image")
    filename = entries[0]["filename"]
    if Path(filename).name != filename:
        raise ValueError(f"{asset_id}: invalid image filename")
    image_path = imageset / filename
    if not image_path.is_file():
        raise ValueError(f"{asset_id}: missing image file {filename}")
    if {path.name for path in imageset.iterdir()} != {"Contents.json", filename}:
        raise ValueError(f"{asset_id}: unregistered resource in {imageset.name}")
    size_bytes = image_path.stat().st_size
    if size_bytes > LIMITS[row["kind"]]:
        raise ValueError(f"{asset_id}: exceeds {LIMITS[row['kind']]} bytes ({size_bytes})")

    is_png = row["kind"] in {"sticker", "launch"}
    extension, image_format = (".png", "PNG") if is_png else (".heic", "HEIF")
    with Image.open(image_path) as image:
        if image_path.suffix.lower() != extension or image.format != image_format:
            raise ValueError(f"{asset_id}: expected {extension}")
        if image.size != (row["width"], row["height"]):
            raise ValueError(f"{asset_id}: manifest and image dimensions differ")
        image.load()
        if row["kind"] == "sticker" and ("A" not in image.getbands() or image.getchannel("A").getextrema()[0] == 255):
            raise ValueError(f"{asset_id}: sticker needs transparency")
    return image_path, size_bytes


def is_support_file(path, resources):
    relative = path.relative_to(resources)
    if len(relative.parts) == 1:
        expected = relative.name in SUPPORT_FILES
    elif relative.parts[0] == CATALOG:
        expected = relative.name == "Contents.json"
    else:
        expected = relative.parts[0] == "Fonts" and relative.suffix.lower() in FONT_SUFFIXES
    if not expected:
        return False

    try:
        if relative.suffix == ".json":
            value = read_json(path)
        elif relative.suffix == ".otf":
            with path.open("rb") as font:
                return font.read(4) == b"OTTO"
        else:
            return "\0" not in path.read_text(encoding="utf-8")
    except ValueError:
        return False

    if relative.parts[0] == CATALOG and isinstance(value, dict):
        properties = value.get("properties", {})
        if isinstance(properties, dict) and properties.get("provides-namespace", False) is not False:
            raise ValueError(f"namespaced asset catalog group: {relative.parent}")
    return isinstance(value, (dict, list))


def validate(resources=RESOURCES, *, budget=BUDGET):
    rows = read_json(resources / "assets.v1.json")
    if not isinstance(rows, list):
        raise ValueError("manifest must be an array")
    catalog = resources / CATALOG
    assets = {}
    for imageset in catalog.rglob("*.imageset"):
        if imageset.stem in assets:
            raise ValueError(f"duplicate asset catalog name {imageset.stem}")
        assets[imageset.stem] = imageset

    ids = set()
    registered = set()
    total = 0
    for row in rows:
        validate_entry(row)
        if row["id"] in ids:
            raise ValueError(f"duplicate manifest ID {row['id']}")
        ids.add(row["id"])
        if (imageset := assets.pop(row["asset"], None)) is None:
            raise ValueError(f"{row['id']}: missing or duplicate catalog asset {row['asset']}")
        image_path, size_bytes = validate_image(imageset, row)
        registered.update((image_path, imageset / "Contents.json"))
        total += size_bytes
    if assets:
        raise ValueError(f"unregistered catalog assets: {', '.join(sorted(assets))}")
    unregistered = sorted(
        str(path.relative_to(resources)) for path in resources.rglob("*")
        if path.is_file() and path not in registered and not is_support_file(path, resources)
    )
    if unregistered:
        raise ValueError(f"unregistered resource files: {', '.join(unregistered)}")
    if total > budget:
        raise ValueError(f"bitmap budget exceeded: {total} > {budget} bytes")
    return len(rows), total


def dominant(path):
    with Image.open(path) as image:
        channels = ImageStat.Stat(image.convert("RGB")).mean
    return "#" + "".join(f"{round(channel):02X}" for channel in channels)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dominant", type=Path, metavar="IMAGE", help="print the average RGB hex of an image")
    args = parser.parse_args()
    try:
        if args.dominant:
            print(dominant(args.dominant))
        else:
            count, size = validate()
            print(f"PASS: {count} assets, {size:,}/{BUDGET:,} bytes")
    except (OSError, ValueError, KeyError, TypeError) as error:
        print(f"FAIL: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
