"""Checks shared by the two unverified candidate formats, separate from published entries."""
from datetime import date
import re
from urllib.parse import urlsplit

from validate import calendar_date, nonblank

CITIES = frozenset({
    "beijing", "shanghai", "guangzhou", "shenzhen", "chengdu", "xian",
    "hangzhou", "chongqing", "suzhou-jiangsu", "nanjing", "wuhan", "changsha",
    "guilin", "xiamen", "qingdao", "harbin", "kunming", "zhangjiajie",
    "luoyang", "sanya", "taizhou-zhejiang", "suzhou-anhui", "nationwide",
})
SOURCE_FIELDS = frozenset({"name", "url", "type", "language", "published_on", "valid_until"})
ENTRY_ID = re.compile(r"visitor\.[a-z0-9][a-z0-9.-]*")


def source_url(value: object) -> bool:
    """Candidates may cite an official page that is still HTTP-only; the URL is recorded as-is."""
    if not isinstance(value, str):
        return False
    if any(ch.isspace() or ord(ch) < 32 or ord(ch) == 127 for ch in value) or "\\" in value:
        return False
    try:
        parsed = urlsplit(value)
        return (parsed.scheme in ("http", "https") and bool(parsed.hostname)
                and parsed.username is None and parsed.password is None
                and not parsed.fragment and parsed.port in (None, 80, 443))
    except ValueError:
        return False


def text_array(value: object, *, field: str, allow_empty: bool = False) -> list[str]:
    if not isinstance(value, list) or (not value and not allow_empty):
        raise ValueError(f"{field} must be a text array")
    if any(not nonblank(item) for item in value):
        raise ValueError(f"{field} must contain nonblank text")
    if len(value) != len(set(value)):
        raise ValueError(f"duplicate {field}")
    return value


def validate_cities(value: object) -> None:
    if any(city not in CITIES for city in text_array(value, field="cities")):
        raise ValueError("invalid city")


def validate_source(value: object, *, collected: date, source_types: frozenset[str]) -> None:
    if not isinstance(value, dict) or value.keys() != SOURCE_FIELDS:
        raise ValueError("source must have exactly the documented fields")
    if not nonblank(value["name"]):
        raise ValueError("source.name must be nonblank")
    if not nonblank(value["language"]):
        raise ValueError("source.language must be nonblank")
    if not isinstance(value["type"], str) or value["type"] not in source_types:
        raise ValueError("invalid source type")
    if not source_url(value["url"]):
        raise ValueError("invalid source URL")
    published = None if value["published_on"] is None else calendar_date(value["published_on"])
    if value["valid_until"] is not None:
        calendar_date(value["valid_until"])
    if published is not None and published > collected:
        raise ValueError("source.published_on is after collected_on")


def validate_sources(sources: object, *, collected: date, source_types: frozenset[str]) -> None:
    if not isinstance(sources, list) or not sources:
        raise ValueError("sources must be a nonempty array")
    for source in sources:
        validate_source(source, collected=collected, source_types=source_types)
    urls = [source["url"] for source in sources]
    if len(urls) != len(set(urls)):
        raise ValueError("duplicate source URL")


def validate_notes(entry: dict) -> None:
    text_array(entry["missing"], field="missing", allow_empty=True)
    if entry["notes"] is not None and not nonblank(entry["notes"]):
        raise ValueError("notes must be null or nonblank")
    text_array(entry["conflicts"], field="conflicts", allow_empty=True)
    related = text_array(entry["related_entries"], field="related_entries", allow_empty=True)
    if any(ENTRY_ID.fullmatch(item) is None for item in related):
        raise ValueError("related_entries must be existing visitor entry ids")
