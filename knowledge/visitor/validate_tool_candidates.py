"""Validate unverified app/tool candidate records at the file boundary; no network IO."""
from datetime import date
from pathlib import Path
import re

from candidate_fields import source_url, text_array, validate_cities, validate_notes, validate_sources
from validate import calendar_date, load_records, nonblank, validation_cli

VERSION = "visitor-tool-candidate.1"
STATUS = "待核实"
CATEGORIES = frozenset({
    "payment", "map", "taxi", "rail", "city_transport",
    "translation", "communication", "booking", "other",
})
LINK_TYPES = frozenset({"official_site", "official_store", "official_help"})
SOURCE_TYPES = frozenset({
    "official_government", "official_operator", "official_tool",
    "official_store", "official_media", "commercial_platform", "other_public",
})
FIELDS = frozenset({
    "format_version", "id", "name_zh", "name_en", "category", "purpose_zh",
    "cities", "languages", "preparation", "official_links", "sources",
    "collected_on", "status", "missing", "notes", "conflicts", "related_entries",
})
LINK_FIELDS = frozenset({"name", "url", "type"})
CANDIDATE_ID = re.compile(r"tool-candidate\.([0-9]{4}-[0-9]{2}-[0-9]{2})\.[a-z0-9][a-z0-9.-]*")
MAX_PURPOSE = 600


def validate_link(value: object) -> None:
    if not isinstance(value, dict) or value.keys() != LINK_FIELDS:
        raise ValueError("official link must have exactly name/url/type")
    if not nonblank(value["name"]):
        raise ValueError("official link name must be nonblank")
    if not isinstance(value["type"], str) or value["type"] not in LINK_TYPES:
        raise ValueError("invalid official link type")
    if not source_url(value["url"]):
        raise ValueError("invalid official link URL")


def validate_candidate(entry: object, *, as_of: date) -> None:
    if not isinstance(entry, dict) or entry.keys() != FIELDS:
        raise ValueError("tool candidate must have exactly the documented fields")
    if entry["format_version"] != VERSION:
        raise ValueError("unsupported tool candidate format_version")
    collected = calendar_date(entry["collected_on"])
    if collected > as_of:
        raise ValueError("collected_on is in the future")
    match = CANDIDATE_ID.fullmatch(entry["id"]) if isinstance(entry["id"], str) else None
    if match is None:
        raise ValueError("invalid tool candidate id")
    if match.group(1) != entry["collected_on"]:
        raise ValueError("tool candidate id date must equal collected_on")
    for field in ("name_zh", "name_en"):
        if not nonblank(entry[field]):
            raise ValueError(f"{field} must be nonblank")
    if not isinstance(entry["category"], str) or entry["category"] not in CATEGORIES:
        raise ValueError("invalid category")
    purpose = entry["purpose_zh"]
    if not nonblank(purpose):
        raise ValueError("purpose_zh must be nonblank")
    if len(purpose) > MAX_PURPOSE:
        raise ValueError("purpose_zh must stay a short summary")
    validate_cities(entry["cities"])
    text_array(entry["languages"], field="languages")
    text_array(entry["preparation"], field="preparation")
    links = entry["official_links"]
    if not isinstance(links, list):
        raise ValueError("official_links must be an array")
    for link in links:
        validate_link(link)
    urls = [link["url"] for link in links]
    if len(urls) != len(set(urls)):
        raise ValueError("duplicate official link URL")
    validate_sources(entry["sources"], collected=collected, source_types=SOURCE_TYPES)
    if entry["status"] != STATUS:
        raise ValueError("tool candidate status must stay 待核实")
    validate_notes(entry)


def load_tool_candidates(paths: list[Path], *, as_of: date) -> list[dict]:
    return load_records(paths, validate_record=lambda entry: validate_candidate(entry, as_of=as_of))


def main() -> int:
    return validation_cli(load_tool_candidates, description=__doc__,
                          label="tool candidate records")


if __name__ == "__main__":
    raise SystemExit(main())
