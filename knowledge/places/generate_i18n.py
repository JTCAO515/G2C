"""Scaffold and strict validator for `g2c-places-i18n.1` place sidecars (I18N-P1-DATA-BASE).

Reads the frozen App place library `LioPlaces.v1.json` (`g2c-places-app.1`) strictly read-only,
and builds or validates per-language sidecar files `LioPlacesI18n.<lang>.v1.json` for the five
non-ZH/EN languages (`fr`, `ja`, `ru`, `es`, `ko`).

Usage (from the repository root):
  python3 -B knowledge/places/generate_i18n.py --check
  python3 -B knowledge/places/generate_i18n.py --check --sidecar-dir <dir> --require-all
  python3 -B knowledge/places/generate_i18n.py --write --sidecar-dir <dir> --generated-on YYYY-MM-DD
"""
import argparse
from datetime import date
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import placelib  # noqa: E402

SCHEMA_VERSION = 'g2c-places-i18n.1'
BASE_VERSION = placelib.APP_VERSION  # 'g2c-places-app.1'
CANONICAL_7_LANGS = ('zh', 'en', 'fr', 'ja', 'ru', 'es', 'ko')
CANONICAL_8_LANGS = ('zh', 'en', 'fr', 'ja', 'ru', 'es', 'ko', 'de')
SIDECAR_LANGS = ('fr', 'ja', 'ru', 'es', 'ko', 'de')
REVIEW_STATUSES = frozenset({'ai_draft', 'spot_checked', 'native_reviewed'})
MAX_BYTES = 1_048_576
MAX_DEPTH = 5  # root(0) -> entries(1) -> place_id(2) -> aliases(3) -> string(4); >=5 rejected
MAX_NAME_LEN = 240
MAX_INTRO_SHORT_LEN = 400
MAX_ALIASES_PER_ENTRY = 32

ROOT_KEYS = frozenset({'schema', 'base_version', 'lang', 'generated_on', 'entries'})
ENTRY_KEYS = frozenset({'name', 'aliases', 'intro_short', 'review_status'})

BASE_APP_PATH = placelib.ROOT / 'ios/Modules/CJShell/Sources/CJLioUser/Resources/LioPlaces.v1.json'
SIDECAR_DIR = placelib.PLACES_DIR / 'i18n'


def sidecar_filename(lang):
    placelib._require(lang in SIDECAR_LANGS, f'unsupported sidecar language {lang!r}')
    return f'LioPlacesI18n.{lang}.v1.json'


def sidecar_path(sidecar_dir, lang):
    return Path(sidecar_dir) / sidecar_filename(lang)


def _has_control_chars(value):
    return any(ord(ch) < 32 or ord(ch) == 127 or 0x80 <= ord(ch) <= 0x9F or ch in ('\u2028', '\u2029') for ch in value)


def _reject_duplicate_keys(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise placelib.Invalid(f'duplicate JSON key {key!r}')
        obj[key] = value
    return obj


def _check_depth(value, depth=0):
    placelib._require(depth < MAX_DEPTH, f'JSON nesting depth exceeds maximum ({MAX_DEPTH})')
    if isinstance(value, dict):
        for child in value.values():
            _check_depth(child, depth + 1)
    elif isinstance(value, list):
        for child in value:
            _check_depth(child, depth + 1)


def load_base_places(base_path=BASE_APP_PATH):
    """Read-only loader for the frozen `LioPlaces.v1.json` (`g2c-places-app.1`)."""
    path = Path(base_path)
    placelib._require(path.is_file(), f'base places file not found: {path}')
    try:
        doc = json.loads(path.read_text(encoding='utf-8'), object_pairs_hook=_reject_duplicate_keys)
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        raise placelib.Invalid(f'{path}: invalid base JSON ({exc})') from None
    placelib._require(isinstance(doc, dict) and doc.get('version') == BASE_VERSION,
                      f'{path}: expected version {BASE_VERSION!r}')
    places = doc.get('places')
    placelib._require(isinstance(places, list), f'{path}: places must be a list')
    seen = set()
    for index, place in enumerate(places):
        placelib._require(isinstance(place, dict), f'{path}: places[{index}] must be an object')
        place_id = place.get('id')
        placelib._require(isinstance(place_id, str) and place_id != '' and place_id.strip() == place_id
                          and not _has_control_chars(place_id),
                          f'{path}: places[{index}].id is invalid')
        placelib._require(place_id not in seen, f'{path}: duplicate place id {place_id!r}')
        seen.add(place_id)
        name_zh = place.get('name_zh')
        placelib._require(isinstance(name_zh, str) and name_zh.strip() != '',
                          f'{path}: {place_id} is missing name_zh')
    return doc['version'], places


def _normalize_optional_text(value, where, limit):
    if value is None:
        return None
    placelib._require(type(value) is str, f'{where}: must be string or null')
    placelib._require(not _has_control_chars(value), f'{where}: control characters are not allowed')
    trimmed = value.strip()
    if trimmed == '':
        return None
    placelib._require(len(trimmed) <= limit, f'{where}: longer than {limit} characters')
    return trimmed


def _normalize_aliases(value, where):
    placelib._require(type(value) is list, f'{where}: must be a list of strings')
    placelib._require(len(value) <= MAX_ALIASES_PER_ENTRY, f'{where}: more than {MAX_ALIASES_PER_ENTRY} aliases')
    seen = set()
    cleaned = []
    for index, item in enumerate(value):
        placelib._require(type(item) is str, f'{where}[{index}]: must be a string')
        placelib._require(not _has_control_chars(item), f'{where}[{index}]: control characters are not allowed')
        trimmed = item.strip()
        if not trimmed:
            continue
        placelib._require(len(trimmed) <= MAX_NAME_LEN, f'{where}[{index}]: longer than {MAX_NAME_LEN} characters')
        if trimmed not in seen:
            seen.add(trimmed)
            cleaned.append(trimmed)
    return cleaned


def validate_sidecar_bytes(raw_bytes, base_ids, expected_lang=None, allow_partial=False):
    """Strictly validate one `g2c-places-i18n.1` sidecar payload, matching CJStrictJSON rules."""
    placelib._require(isinstance(raw_bytes, (bytes, bytearray)), 'sidecar payload must be bytes')
    placelib._require(len(raw_bytes) <= MAX_BYTES, f'sidecar payload exceeds {MAX_BYTES} bytes ({len(raw_bytes)})')
    placelib._require(b'\x00' not in raw_bytes, 'sidecar payload contains NUL byte')
    try:
        text = raw_bytes.decode('utf-8')
    except UnicodeDecodeError:
        raise placelib.Invalid('sidecar payload is not valid UTF-8') from None
    try:
        doc = json.loads(text, object_pairs_hook=_reject_duplicate_keys)
    except ValueError as exc:
        raise placelib.Invalid(f'invalid JSON: {exc}') from None
    placelib._require(isinstance(doc, dict), 'root must be a JSON object')
    _check_depth(doc, 0)

    keys = set(doc.keys())
    missing = ROOT_KEYS - keys
    extra = keys - ROOT_KEYS
    placelib._require(not missing, f'missing root fields: {sorted(missing)}')
    placelib._require(not extra, f'unexpected root fields: {sorted(extra)}')

    placelib._require(doc['schema'] == SCHEMA_VERSION, f'unsupported schema {doc["schema"]!r}')
    placelib._require(doc['base_version'] == BASE_VERSION, f'unsupported base_version {doc["base_version"]!r}')
    placelib._require(type(doc['lang']) is str and doc['lang'] in SIDECAR_LANGS,
                      f'unsupported sidecar lang {doc["lang"]!r}')
    if expected_lang is not None:
        placelib._require(doc['lang'] == expected_lang,
                          f'sidecar lang {doc["lang"]!r} does not match expected {expected_lang!r}')
    placelib.day(doc['generated_on'], 'generated_on')

    entries = doc['entries']
    placelib._require(type(entries) is dict, 'entries must be a JSON object')

    base_id_set = set(base_ids)
    for place_id, entry in entries.items():
        placelib._require(isinstance(place_id, str) and place_id != '' and place_id.strip() == place_id
                          and not _has_control_chars(place_id),
                          f'invalid place_id {place_id!r}')
        placelib._require(place_id in base_id_set, f'unknown place_id {place_id!r} not in {BASE_VERSION}')
        placelib._require(type(entry) is dict, f'{place_id}: entry must be a JSON object')
        entry_keys = set(entry.keys())
        missing_entry = ENTRY_KEYS - entry_keys
        extra_entry = entry_keys - ENTRY_KEYS
        placelib._require(not missing_entry, f'{place_id}: missing fields {sorted(missing_entry)}')
        placelib._require(not extra_entry, f'{place_id}: unexpected fields {sorted(extra_entry)}')

        _normalize_optional_text(entry['name'], f'{place_id}.name', MAX_NAME_LEN)
        _normalize_aliases(entry['aliases'], f'{place_id}.aliases')
        _normalize_optional_text(entry['intro_short'], f'{place_id}.intro_short', MAX_INTRO_SHORT_LEN)
        placelib._require(type(entry['review_status']) is str and entry['review_status'] in REVIEW_STATUSES,
                          f'{place_id}.review_status: invalid {entry["review_status"]!r}')

    if not allow_partial:
        missing_places = sorted(base_id_set - set(entries.keys()))
        if missing_places:
            raise placelib.Invalid(
                f'missing {len(missing_places)} place entries (first: {missing_places[0]!r})'
            )

    return doc


def build_scaffold(base_places, lang, generated_on, translations=None):
    """Build a canonical `g2c-places-i18n.1` sidecar document from read-only `base_places`."""
    placelib._require(lang in SIDECAR_LANGS, f'unsupported sidecar lang {lang!r}')
    placelib.day(generated_on, 'generated_on')
    translations = translations or {}
    entries = {}
    for place in base_places:
        place_id = place['id']
        override = translations.get(place_id)
        if override is None:
            entries[place_id] = {
                'name': None,
                'aliases': [],
                'intro_short': None,
                'review_status': 'ai_draft',
            }
        else:
            placelib._require(isinstance(override, dict), f'{place_id}: translation override must be an object')
            status = override.get('review_status', 'ai_draft')
            placelib._require(type(status) is str and status in REVIEW_STATUSES,
                              f'{place_id}.review_status: invalid {status!r}')
            entries[place_id] = {
                'name': _normalize_optional_text(override.get('name'), f'{place_id}.name', MAX_NAME_LEN),
                'aliases': _normalize_aliases(override.get('aliases', []), f'{place_id}.aliases'),
                'intro_short': _normalize_optional_text(override.get('intro_short'), f'{place_id}.intro_short',
                                                       MAX_INTRO_SHORT_LEN),
                'review_status': status,
            }
    return {
        'schema': SCHEMA_VERSION,
        'base_version': BASE_VERSION,
        'lang': lang,
        'generated_on': generated_on,
        'entries': entries,
    }


def render_sidecar(doc):
    return json.dumps(doc, ensure_ascii=False, separators=(',', ':')) + '\n'


def _parse_langs(raw_langs):
    if not raw_langs:
        return list(SIDECAR_LANGS)
    langs = []
    for item in raw_langs:
        for part in item.split(','):
            code = part.strip()
            if not code:
                continue
            placelib._require(code in SIDECAR_LANGS, f'unsupported sidecar lang {code!r}')
            if code not in langs:
                langs.append(code)
    placelib._require(langs, 'no valid sidecar languages specified')
    return langs


def _load_translations_map(path, langs):
    if path is None:
        return {}
    raw = json.loads(Path(path).read_text(encoding='utf-8'), object_pairs_hook=_reject_duplicate_keys)
    placelib._require(isinstance(raw, dict), 'translations file must be a JSON object')
    if all(key in SIDECAR_LANGS for key in raw.keys()) and raw:
        return raw
    if len(langs) == 1:
        return {langs[0]: raw}
    raise placelib.Invalid('translations file for multiple languages must be keyed by language code')


def write_scaffolds(base_path=BASE_APP_PATH, sidecar_dir=SIDECAR_DIR, langs=SIDECAR_LANGS,
                    generated_on=None, translations_path=None):
    """Generate sidecar files from read-only `base_path` without ever modifying `base_path`."""
    _, places = load_base_places(base_path)
    base_ids = [p['id'] for p in places]
    day_str = generated_on or date.today().isoformat()
    placelib.day(day_str, 'generated_on')
    parsed_langs = _parse_langs(langs if isinstance(langs, list) else list(langs))
    translations_by_lang = _load_translations_map(translations_path, parsed_langs)

    out_dir = Path(sidecar_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    written = []
    for lang in parsed_langs:
        doc = build_scaffold(places, lang, day_str, translations=translations_by_lang.get(lang))
        payload = render_sidecar(doc).encode('utf-8')
        validate_sidecar_bytes(payload, base_ids, expected_lang=lang, allow_partial=False)
        target = sidecar_path(out_dir, lang)
        target.write_bytes(payload)
        written.append(target)
    return written


def check_sidecars(base_path=BASE_APP_PATH, sidecar_dir=SIDECAR_DIR, langs=SIDECAR_LANGS,
                   files=(), require_all=False, allow_partial=False):
    """Validate frozen `base_path` and any specified/discovered sidecar files."""
    _, places = load_base_places(base_path)
    base_ids = [p['id'] for p in places]
    parsed_langs = _parse_langs(langs if isinstance(langs, list) else list(langs))

    checked = []
    if files:
        for file_path in files:
            path = Path(file_path)
            placelib._require(path.is_file(), f'sidecar file not found: {path}')
            validate_sidecar_bytes(path.read_bytes(), base_ids, allow_partial=allow_partial)
            checked.append(path)
        return len(places), checked

    dir_path = Path(sidecar_dir)
    for lang in parsed_langs:
        target = sidecar_path(dir_path, lang)
        if not target.is_file():
            if require_all:
                raise placelib.Invalid(f'missing required sidecar: {target}')
            continue
        validate_sidecar_bytes(target.read_bytes(), base_ids, expected_lang=lang, allow_partial=allow_partial)
        checked.append(target)
    return len(places), checked


def main(argv=None):
    parser = argparse.ArgumentParser(description='Generate and strictly validate g2c-places-i18n.1 sidecars.')
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--check', action='store_true', help='Validate base LioPlaces.v1.json and sidecars (default).')
    mode.add_argument('--write', action='store_true', help='Write sidecar scaffold JSON files to --sidecar-dir.')
    parser.add_argument('--base', default=str(BASE_APP_PATH), help='Read-only path to LioPlaces.v1.json.')
    parser.add_argument('--sidecar-dir', default=str(SIDECAR_DIR), help='Directory holding LioPlacesI18n.<lang>.v1.json.')
    parser.add_argument('--lang', action='append', default=[], help='Sidecar language(s): fr,ja,ru,es,ko.')
    parser.add_argument('--generated-on', default=None, help='ISO calendar date YYYY-MM-DD (for --write).')
    parser.add_argument('--translations', default=None, help='Optional JSON translation mapping for --write.')
    parser.add_argument('--file', action='append', default=[], help='Explicit sidecar file(s) to check.')
    parser.add_argument('--require-all', action='store_true', help='Fail --check if any requested lang sidecar is missing.')
    parser.add_argument('--allow-partial', action='store_true', help='Allow subset of base place ids during --check.')
    args = parser.parse_args(argv)

    try:
        if args.write:
            written = write_scaffolds(
                base_path=args.base,
                sidecar_dir=args.sidecar_dir,
                langs=args.lang or list(SIDECAR_LANGS),
                generated_on=args.generated_on,
                translations_path=args.translations,
            )
            for path in written:
                print(f'wrote {path}')
            return 0

        place_count, checked = check_sidecars(
            base_path=args.base,
            sidecar_dir=args.sidecar_dir,
            langs=args.lang or list(SIDECAR_LANGS),
            files=args.file,
            require_all=args.require_all,
            allow_partial=args.allow_partial,
        )
        print(f'PASS: validated {place_count} base places and {len(checked)} i18n sidecar(s)')
        return 0
    except placelib.Invalid as error:
        print(f'FAIL: {error}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
