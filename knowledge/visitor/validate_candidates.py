"""Validate the unverified candidate pool at the deserialization boundary; no network IO."""
from datetime import date
from pathlib import Path
import re

from candidate_fields import text_array, validate_cities, validate_notes, validate_sources
from validate import calendar_date, load_records, nonblank, validation_cli

VERSION = "visitor-candidate.1"
STATUS = "待核实"
THEMES = frozenset({
    "payment", "internet", "transport", "rail", "passport_booking", "emergency",
    "arrival", "attraction", "trip_planning", "accessibility", "family",
    "visa_entry", "seasonal_holiday",
})
SOURCE_TYPES = frozenset({
    "official_government", "official_venue", "official_transport",
    "official_media", "intergovernmental", "commercial_platform",
    "map_platform", "other_public",
})
FIELDS = frozenset({
    "format_version", "id", "title_zh", "summary_zh", "cities", "place",
    "audience", "themes", "sources", "collected_on", "status", "missing",
    "notes", "conflicts", "related_entries",
})
PLACE_FIELDS = frozenset({"name_zh", "name_en", "address"})
CANDIDATE_ID = re.compile(r"candidate\.([0-9]{4}-[0-9]{2}-[0-9]{2})\.[a-z0-9][a-z0-9.-]*")
MAX_SUMMARY = 600


def validate_place(value: object) -> None:
    if value is None:
        return
    if not isinstance(value, dict) or value.keys() != PLACE_FIELDS:
        raise ValueError("place must be null or have exactly name_zh/name_en/address")
    if not nonblank(value["name_zh"]):
        raise ValueError("place.name_zh must be nonblank")
    for key in ("name_en", "address"):
        if value[key] is not None and not nonblank(value[key]):
            raise ValueError(f"place.{key} must be null or nonblank")


def validate_candidate(entry: object, *, as_of: date) -> None:
    if not isinstance(entry, dict) or entry.keys() != FIELDS:
        raise ValueError("candidate must have exactly the documented fields")
    if entry["format_version"] != VERSION:
        raise ValueError("unsupported candidate format_version")
    collected = calendar_date(entry["collected_on"])
    if collected > as_of:
        raise ValueError("collected_on is in the future")
    match = CANDIDATE_ID.fullmatch(entry["id"]) if isinstance(entry["id"], str) else None
    if match is None:
        raise ValueError("invalid candidate id")
    if match.group(1) != entry["collected_on"]:
        raise ValueError("candidate id date must equal collected_on")
    if not nonblank(entry["title_zh"]):
        raise ValueError("title_zh must be nonblank")
    summary = entry["summary_zh"]
    if not nonblank(summary):
        raise ValueError("summary_zh must be nonblank")
    if len(summary) > MAX_SUMMARY:
        raise ValueError("summary_zh must stay a short summary")
    validate_cities(entry["cities"])
    text_array(entry["audience"], field="audience")
    themes = text_array(entry["themes"], field="themes")
    if any(theme not in THEMES for theme in themes):
        raise ValueError("invalid theme")
    validate_place(entry["place"])
    validate_sources(entry["sources"], collected=collected, source_types=SOURCE_TYPES)
    if entry["status"] != STATUS:
        raise ValueError("candidate status must stay 待核实")
    validate_notes(entry)


def load_candidates(paths: list[Path], *, as_of: date) -> list[dict]:
    return load_records(paths, validate_record=lambda entry: validate_candidate(entry, as_of=as_of))


def main() -> int:
    return validation_cli(load_candidates, description=__doc__, label="candidate records")


if __name__ == "__main__":
    raise SystemExit(main())
