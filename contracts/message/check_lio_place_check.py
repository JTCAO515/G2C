"""Offline LIO-place-check.1 checks: schema plus the rules JSON Schema cannot say.

    python3 -B contracts/message/check_lio_place_check.py              # runs the examples file
    from check_lio_place_check import check_effect, check_response    # raise ValueError / ValidationError

No network, no server, no provider. The server's writer (backend/cj_api/lio_place_check.py) and read route
(lio_place_check_route.py) are tested against these rules; this file is the contract's reference.
"""
import json
from pathlib import Path
import sys

from jsonschema import Draft202012Validator

HERE = Path(__file__).resolve().parent
SCHEMA = json.loads((HERE / 'lio-place-check-schema.1.json').read_text(encoding='utf-8'))
EXAMPLES_PATH = HERE / 'lio-place-check-examples.1.json'
PREFIX = 'lio_place_check.1:'
KEYS = ['version', 'trip_id', 'trip_version', 'checks']


def _validator(name):
    return Draft202012Validator(dict(SCHEMA, **{'$ref': '#/$defs/' + name}))


EFFECT_VALIDATOR, RESPONSE_VALIDATOR = _validator('Effect'), _validator('Response')


def _rules(value):
    seen = set()
    for row in value['checks']:
        if row['item_id'] in seen:
            raise ValueError('item_id appears twice')
        seen.add(row['item_id'])
        place = row['place_check']
        if place['state'] == 'matched':
            coordinate = place['coordinate']
            if coordinate['raw'] != coordinate['longitude'] + ',' + coordinate['latitude']:
                raise ValueError('coordinate parts differ from raw')
            if abs(float(coordinate['longitude'])) > 180 or abs(float(coordinate['latitude'])) > 90:
                raise ValueError('coordinate out of range')


def check_effect(stored):
    """One stored run effect: the prefix, then compact JSON with the fixed key order (the read route matches the trip by
    that prefix)."""
    if type(stored) is not str or not stored.startswith(PREFIX):
        raise ValueError('lio_place_check.1: prefix required')
    raw = stored.removeprefix(PREFIX)
    value = json.loads(raw)
    EFFECT_VALIDATOR.validate(value)
    if list(value) != KEYS or json.dumps(value, ensure_ascii=False, separators=(',', ':')) != raw:
        raise ValueError('compact JSON with the fixed key order required')
    _rules(value)
    return value


def check_response(value):
    """The merged read: one row per item_id (the newest), each with the trip version it was made for; the top-level
    trip_version is the newest of them (null with no rows)."""
    RESPONSE_VALIDATOR.validate(value)
    versions = [row['trip_version'] for row in value['checks']]
    if value['trip_version'] != (max(versions) if versions else None):
        raise ValueError('top-level trip_version must be the newest row version (null without rows)')
    _rules(value)
    return value


def run_examples(path=EXAMPLES_PATH):
    examples = json.loads(Path(path).read_text(encoding='utf-8'))

    def verify(example):
        if example['kind'] == 'effect':
            check_effect(example['value'])
        elif example['kind'] == 'response':
            check_response(example['value'])
        else:
            raise AssertionError('unknown example kind: ' + example['kind'])
    for example in examples['valid']:
        verify(example)
    for example in examples['invalid']:
        try:
            verify(example)
        except AssertionError:
            raise
        except Exception:   # a ValueError from the rules or a jsonschema ValidationError
            continue
        raise AssertionError('invalid example passed: ' + example['name'])
    return len(examples['valid']), len(examples['invalid'])


if __name__ == '__main__':
    valid, invalid = run_examples()
    print(f'LIO-place-check.1: {valid} valid and {invalid} invalid examples checked')
    sys.exit(0)
