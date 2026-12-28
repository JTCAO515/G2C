"""Strict validator and graceful 7-locale loader for metro_lines_i18n.<lang>.v1.json sidecars.

Reads the frozen `metro_lines.v1.json` table strictly read-only. For `zh` and `en`, lookups read
directly from `metro_lines.v1.json`. For `fr`, `ja`, `ru`, `es`, and `ko`, lookups read the
matching `g2c-metro-lines-i18n.1` sidecar and fall back safely to `en` (never `zh`, never raising)
whenever a sidecar file is missing, corrupted, or missing a key.
"""
from datetime import date
import json
import logging
from pathlib import Path
import re

from cj_api.i18n_locales import FALLBACK_LOCALE, SUPPORTED_LOCALES, normalize_locale
from cj_strict_json import reject_duplicates

SCHEMA_VERSION = 'g2c-metro-lines-i18n.1'
SIDECAR_LANGS = ('fr', 'ja', 'ru', 'es', 'ko', 'de')
REVIEW_STATUSES = frozenset({'ai_draft', 'spot_checked', 'native_reviewed'})
MAX_BYTES = 80_000
MAX_TEXT_LEN = 240
MAX_DEPTH = 6  # root(0) -> cities(1) -> city_id(2) -> lines(3) -> line_id(4) -> str(5)

ROOT_KEYS = frozenset({'schema', 'lang', 'generated_on', 'review_status', 'cities'})
CITY_KEYS = frozenset({'name', 'operator', 'lines'})

BASE_TABLE_PATH = Path(__file__).with_name('metro_lines.v1.json')
SIDECAR_DIR = Path(__file__).resolve().parent

_ISO_DATE = re.compile(r'^\d{4}-\d{2}-\d{2}$')
_audit = logging.getLogger('cj_usage.audit')

_base_cache: dict[tuple[str, int, int], dict] = {}
_sidecar_cache: dict[tuple[str, int, int, str, int, int], tuple[dict[str, dict], bool]] = {}


class MetroLinesI18nError(ValueError):
    """Raised when a metro lines base table or sidecar fails strict validation."""


def sidecar_filename(lang: str) -> str:
    if lang not in SIDECAR_LANGS:
        raise MetroLinesI18nError(f'unsupported sidecar language {lang!r}')
    return f'metro_lines_i18n.{lang}.v1.json'


def sidecar_path(lang: str, sidecar_dir: Path | str = SIDECAR_DIR) -> Path:
    return Path(sidecar_dir) / sidecar_filename(lang)


def clear_cache() -> None:
    """Clear cached base tables and sidecar payloads."""
    _base_cache.clear()
    _sidecar_cache.clear()


def _has_control_chars(value: str) -> bool:
    return any(
        ord(ch) < 32 or ord(ch) == 127 or 0x80 <= ord(ch) <= 0x9F or ch in ('\u2028', '\u2029')
        for ch in value
    )


def _check_depth(value, depth: int = 0) -> None:
    if depth >= MAX_DEPTH:
        raise MetroLinesI18nError(f'JSON nesting depth exceeds maximum ({MAX_DEPTH})')
    if isinstance(value, dict):
        for child in value.values():
            _check_depth(child, depth + 1)
    elif isinstance(value, list):
        for child in value:
            _check_depth(child, depth + 1)


def _validate_iso_date(value) -> str:
    if type(value) is not str or not _ISO_DATE.fullmatch(value):
        raise MetroLinesI18nError(f'invalid generated_on date {value!r}')
    try:
        date.fromisoformat(value)
    except ValueError:
        raise MetroLinesI18nError(f'invalid calendar date {value!r}') from None
    return value


def _validate_text(value, where: str) -> str:
    if type(value) is not str:
        raise MetroLinesI18nError(f'{where}: must be a string')
    if _has_control_chars(value):
        raise MetroLinesI18nError(f'{where}: control characters are not allowed')
    trimmed = value.strip()
    if not trimmed or trimmed != value:
        raise MetroLinesI18nError(f'{where}: must be non-empty without outer whitespace')
    if len(trimmed) > MAX_TEXT_LEN:
        raise MetroLinesI18nError(f'{where}: longer than {MAX_TEXT_LEN} characters')
    return trimmed


def _validate_base_table_doc(doc, path: Path) -> dict:
    if type(doc) is not dict or not doc:
        raise MetroLinesI18nError(f'{path}: base table root must be a non-empty JSON object')
    for city_id, city in doc.items():
        if type(city_id) is not str or not city_id or type(city) is not dict:
            raise MetroLinesI18nError(f'{path}: invalid city entry {city_id!r}')
        for field in ('name_zh', 'name_en'):
            if type(city.get(field)) is not str or not city[field].strip():
                raise MetroLinesI18nError(f'{path}: {city_id}.{field} must be a non-empty string')
        source = city.get('source')
        if type(source) is not dict:
            raise MetroLinesI18nError(f'{path}: {city_id}.source must be an object')
        for field in ('operator_zh', 'operator_en'):
            if type(source.get(field)) is not str or not source[field].strip():
                raise MetroLinesI18nError(f'{path}: {city_id}.source.{field} must be a non-empty string')
        lines = city.get('lines')
        if type(lines) is not dict:
            raise MetroLinesI18nError(f'{path}: {city_id}.lines must be an object')
        for line_id, line in lines.items():
            if type(line_id) is not str or not line_id or type(line) is not dict:
                raise MetroLinesI18nError(f'{path}: invalid line {city_id}.{line_id!r}')
            for field in ('name_zh', 'name_en'):
                if type(line.get(field)) is not str or not line[field].strip():
                    raise MetroLinesI18nError(f'{path}: {city_id}.lines.{line_id}.{field} must be non-empty')
    return doc


def _load_base_entry(base_path: Path | str = BASE_TABLE_PATH) -> tuple[tuple[str, int, int], dict]:
    path = Path(base_path).resolve()
    try:
        st = path.stat()
    except OSError as exc:
        raise MetroLinesI18nError(f'base table unavailable: {path} ({exc})') from None
    key = (str(path), st.st_mtime_ns, st.st_size)
    cached = _base_cache.get(key)
    if cached is not None:
        return key, cached
    try:
        raw = path.read_bytes()
        if b'\x00' in raw:
            raise MetroLinesI18nError(f'{path}: base table contains NUL byte')
        doc = json.loads(
            raw.decode('utf-8'),
            object_pairs_hook=reject_duplicates(MetroLinesI18nError, 'duplicate JSON key in base table'),
        )
    except MetroLinesI18nError:
        raise
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        raise MetroLinesI18nError(f'{path}: invalid base JSON ({exc})') from None
    table = _validate_base_table_doc(doc, path)
    _base_cache[key] = table
    return key, table


def load_base_table(base_path: Path | str = BASE_TABLE_PATH) -> dict:
    """Read-only strict loader for `metro_lines.v1.json`."""
    _, table = _load_base_entry(base_path)
    return table


def _parse_sidecar_bytes(
    raw_bytes: bytes,
    base_table: dict,
    *,
    expected_lang: str | None = None,
    allow_partial: bool = False,
) -> tuple[dict, bool]:
    if not isinstance(raw_bytes, (bytes, bytearray)):
        raise MetroLinesI18nError('sidecar payload must be bytes')
    if len(raw_bytes) > MAX_BYTES:
        raise MetroLinesI18nError(f'sidecar payload exceeds {MAX_BYTES} bytes ({len(raw_bytes)})')
    if b'\x00' in raw_bytes:
        raise MetroLinesI18nError('sidecar payload contains NUL byte')
    try:
        text = raw_bytes.decode('utf-8')
    except UnicodeDecodeError:
        raise MetroLinesI18nError('sidecar payload is not valid UTF-8') from None
    try:
        doc = json.loads(
            text,
            object_pairs_hook=reject_duplicates(MetroLinesI18nError, 'duplicate JSON key in sidecar'),
        )
    except MetroLinesI18nError:
        raise
    except ValueError as exc:
        raise MetroLinesI18nError(f'invalid sidecar JSON: {exc}') from None
    if type(doc) is not dict:
        raise MetroLinesI18nError('sidecar root must be a JSON object')
    _check_depth(doc, 0)

    keys = set(doc.keys())
    missing = ROOT_KEYS - keys
    extra = keys - ROOT_KEYS
    if missing:
        raise MetroLinesI18nError(f'missing root fields: {sorted(missing)}')
    if extra:
        raise MetroLinesI18nError(f'unexpected root fields: {sorted(extra)}')
    if doc['schema'] != SCHEMA_VERSION:
        raise MetroLinesI18nError(f'unsupported schema {doc["schema"]!r}')
    lang = doc['lang']
    if type(lang) is not str or lang not in SIDECAR_LANGS:
        raise MetroLinesI18nError(f'unsupported sidecar lang {lang!r}')
    if expected_lang is not None and lang != expected_lang:
        raise MetroLinesI18nError(f'sidecar lang {lang!r} does not match expected {expected_lang!r}')
    _validate_iso_date(doc['generated_on'])
    if type(doc['review_status']) is not str or doc['review_status'] not in REVIEW_STATUSES:
        raise MetroLinesI18nError(f'invalid review_status {doc["review_status"]!r}')

    cities = doc['cities']
    if type(cities) is not dict:
        raise MetroLinesI18nError('cities must be a JSON object')

    base_city_ids = set(base_table.keys())
    sidecar_city_ids = set(cities.keys())
    had_gap = False
    if not allow_partial:
        missing_cities = sorted(base_city_ids - sidecar_city_ids)
        extra_cities = sorted(sidecar_city_ids - base_city_ids)
        if missing_cities:
            raise MetroLinesI18nError(f'missing {len(missing_cities)} cities (first: {missing_cities[0]!r})')
        if extra_cities:
            raise MetroLinesI18nError(f'unexpected {len(extra_cities)} cities (first: {extra_cities[0]!r})')
    elif sidecar_city_ids != base_city_ids:
        had_gap = True

    cleaned_cities: dict[str, dict] = {}
    for city_id, entry in cities.items():
        if city_id not in base_city_ids:
            if allow_partial:
                had_gap = True
                continue
            raise MetroLinesI18nError(f'unknown city_id {city_id!r}')
        if type(entry) is not dict:
            if allow_partial:
                had_gap = True
                continue
            raise MetroLinesI18nError(f'{city_id}: city entry must be a JSON object')

        entry_keys = set(entry.keys())
        if not allow_partial:
            missing_city_keys = CITY_KEYS - entry_keys
            extra_city_keys = entry_keys - CITY_KEYS
            if missing_city_keys:
                raise MetroLinesI18nError(f'{city_id}: missing fields {sorted(missing_city_keys)}')
            if extra_city_keys:
                raise MetroLinesI18nError(f'{city_id}: unexpected fields {sorted(extra_city_keys)}')
        elif entry_keys != CITY_KEYS:
            had_gap = True

        cleaned_entry: dict = {}
        for field in ('name', 'operator'):
            if field not in entry:
                if allow_partial:
                    had_gap = True
                    continue
                raise MetroLinesI18nError(f'{city_id}: missing {field}')
            try:
                cleaned_entry[field] = _validate_text(entry[field], f'{city_id}.{field}')
            except MetroLinesI18nError:
                if allow_partial:
                    had_gap = True
                    continue
                raise
        cleaned_entry['lines'] = {}

        lines = entry.get('lines')
        base_line_ids = set(base_table[city_id]['lines'].keys())
        if type(lines) is not dict:
            if allow_partial:
                had_gap = True
                cleaned_cities[city_id] = cleaned_entry
                continue
            raise MetroLinesI18nError(f'{city_id}.lines must be a JSON object')

        sidecar_line_ids = set(lines.keys())
        if not allow_partial:
            missing_lines = sorted(base_line_ids - sidecar_line_ids)
            extra_lines = sorted(sidecar_line_ids - base_line_ids)
            if missing_lines:
                raise MetroLinesI18nError(
                    f'{city_id}: missing {len(missing_lines)} lines (first: {missing_lines[0]!r})'
                )
            if extra_lines:
                raise MetroLinesI18nError(
                    f'{city_id}: unexpected {len(extra_lines)} lines (first: {extra_lines[0]!r})'
                )
        elif sidecar_line_ids != base_line_ids:
            had_gap = True

        for line_id, translated in lines.items():
            if line_id not in base_line_ids:
                if allow_partial:
                    had_gap = True
                    continue
                raise MetroLinesI18nError(f'{city_id}.lines: unknown line_id {line_id!r}')
            try:
                cleaned_entry['lines'][line_id] = _validate_text(
                    translated, f'{city_id}.lines.{line_id}'
                )
            except MetroLinesI18nError:
                if allow_partial:
                    had_gap = True
                    continue
                raise

        cleaned_cities[city_id] = cleaned_entry

    return {
        'schema': doc['schema'],
        'lang': lang,
        'generated_on': doc['generated_on'],
        'review_status': doc['review_status'],
        'cities': cleaned_cities,
    }, had_gap


def validate_sidecar_bytes(
    raw_bytes: bytes,
    base_table: dict,
    *,
    expected_lang: str | None = None,
    allow_partial: bool = False,
) -> dict:
    """Strictly validate one `g2c-metro-lines-i18n.1` sidecar payload."""
    doc, _ = _parse_sidecar_bytes(
        raw_bytes,
        base_table,
        expected_lang=expected_lang,
        allow_partial=allow_partial,
    )
    return doc


def load_sidecar(
    lang: str,
    *,
    base_path: Path | str = BASE_TABLE_PATH,
    sidecar_dir: Path | str = SIDECAR_DIR,
) -> dict:
    """Strictly load and validate one sidecar against `metro_lines.v1.json`."""
    path = sidecar_path(lang, sidecar_dir)
    if not path.is_file():
        raise MetroLinesI18nError(f'sidecar file not found: {path}')
    base_table = load_base_table(base_path)
    try:
        raw = path.read_bytes()
    except OSError as exc:
        raise MetroLinesI18nError(f'cannot read sidecar {path}: {exc}') from None
    return validate_sidecar_bytes(raw, base_table, expected_lang=lang, allow_partial=False)


def validate_all_sidecars(
    *,
    base_path: Path | str = BASE_TABLE_PATH,
    sidecar_dir: Path | str = SIDECAR_DIR,
) -> dict[str, dict]:
    """Strictly load and validate all 5 non-zh/en metro line sidecars."""
    return {
        lang: load_sidecar(lang, base_path=base_path, sidecar_dir=sidecar_dir)
        for lang in SIDECAR_LANGS
    }


def _runtime_sidecar_cities(
    lang: str,
    base_key: tuple[str, int, int],
    base_table: dict,
    sidecar_dir: Path | str,
) -> dict[str, dict] | None:
    try:
        path = sidecar_path(lang, sidecar_dir).resolve()
        st = path.stat()
    except (MetroLinesI18nError, OSError):
        _audit.warning('METRO_LINES_I18N_FALLBACK lang=%s reason=missing', lang)
        return None
    cache_key = (str(path), st.st_mtime_ns, st.st_size, base_key[0], base_key[1], base_key[2])
    cached = _sidecar_cache.get(cache_key)
    if cached is not None:
        return cached[0]
    try:
        raw = path.read_bytes()
        doc, had_gap = _parse_sidecar_bytes(
            raw,
            base_table,
            expected_lang=lang,
            allow_partial=True,
        )
    except (OSError, MetroLinesI18nError) as exc:
        _audit.warning('METRO_LINES_I18N_FALLBACK lang=%s reason=%s', lang, type(exc).__name__)
        return None
    if had_gap:
        _audit.warning('METRO_LINES_I18N_PARTIAL lang=%s', lang)
    cities = doc['cities']
    _sidecar_cache[cache_key] = (cities, had_gap)
    return cities


def _resolve_locale(locale) -> str:
    return normalize_locale(locale, enabled=SUPPORTED_LOCALES)


def city_name(
    city_id: str,
    locale: str = FALLBACK_LOCALE,
    *,
    base_path: Path | str = BASE_TABLE_PATH,
    sidecar_dir: Path | str = SIDECAR_DIR,
) -> str:
    """Return localized city name; `zh`/`en` from base table, sidecar languages fall back to `en`."""
    if type(city_id) is not str or not city_id:
        return ''
    try:
        base_key, base_table = _load_base_entry(base_path)
    except MetroLinesI18nError:
        return ''
    city = base_table.get(city_id)
    if city is None:
        return ''
    lang = _resolve_locale(locale)
    if lang == 'zh':
        return city['name_zh']
    if lang == 'en':
        return city['name_en']
    cities = _runtime_sidecar_cities(lang, base_key, base_table, sidecar_dir)
    entry = cities.get(city_id) if cities is not None else None
    translated = entry.get('name') if entry is not None else None
    return translated if type(translated) is str and translated else city['name_en']


def operator_name(
    city_id: str,
    locale: str = FALLBACK_LOCALE,
    *,
    base_path: Path | str = BASE_TABLE_PATH,
    sidecar_dir: Path | str = SIDECAR_DIR,
) -> str:
    """Return localized metro operator name; falls back safely to `en` (never `zh`)."""
    if type(city_id) is not str or not city_id:
        return ''
    try:
        base_key, base_table = _load_base_entry(base_path)
    except MetroLinesI18nError:
        return ''
    city = base_table.get(city_id)
    if city is None:
        return ''
    source = city['source']
    lang = _resolve_locale(locale)
    if lang == 'zh':
        return source['operator_zh']
    if lang == 'en':
        return source['operator_en']
    cities = _runtime_sidecar_cities(lang, base_key, base_table, sidecar_dir)
    entry = cities.get(city_id) if cities is not None else None
    translated = entry.get('operator') if entry is not None else None
    return translated if type(translated) is str and translated else source['operator_en']


def line_name(
    city_id: str,
    line_id: str,
    locale: str = FALLBACK_LOCALE,
    *,
    base_path: Path | str = BASE_TABLE_PATH,
    sidecar_dir: Path | str = SIDECAR_DIR,
) -> str:
    """Return localized metro line name; falls back safely to `en` (never `zh`)."""
    if type(city_id) is not str or not city_id or type(line_id) is not str or not line_id:
        return ''
    try:
        base_key, base_table = _load_base_entry(base_path)
    except MetroLinesI18nError:
        return ''
    city = base_table.get(city_id)
    if city is None:
        return ''
    line = city['lines'].get(line_id)
    if line is None:
        return ''
    lang = _resolve_locale(locale)
    if lang == 'zh':
        return line['name_zh']
    if lang == 'en':
        return line['name_en']
    cities = _runtime_sidecar_cities(lang, base_key, base_table, sidecar_dir)
    entry = cities.get(city_id) if cities is not None else None
    lines = entry.get('lines') if entry is not None else None
    translated = lines.get(line_id) if lines is not None else None
    return translated if type(translated) is str and translated else line['name_en']
