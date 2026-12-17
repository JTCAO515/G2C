"""The Me timestamp describes the whole visible set, never an individual item."""
import json
from pathlib import Path
import unittest

from jsonschema import Draft202012Validator, FormatChecker

from cj_memory.typed import parse_manual, packed
from cj_memory_management.typed import TypedEdit


SCHEMA = Path(__file__).resolve().parents[3] / 'contracts/me/me-memory-updates-schema.1.json'
VALIDATOR = Draft202012Validator(json.loads(SCHEMA.read_text()), format_checker=FormatChecker())


class MeUpdatesContract(unittest.TestCase):
    def test_only_nullable_utc_microseconds_and_no_item_metadata(self):
        data = dict(version='ME-MEMORY-UPDATES.1', request_id='00000000-0000-4000-8000-000000000001',
                    memory_updated_at='2026-12-17T00:00:00.123456+00:00')
        VALIDATOR.validate(data)
        VALIDATOR.validate(dict(data, memory_updated_at=None))
        invalid = [dict(data, version='MEMORY-result.3'), dict(data, item_id='example'),
                   dict(data, count=1), dict(data, request_id='invalid')]
        invalid.extend({k: v for k, v in data.items() if k != key} for key in data)
        invalid.extend(dict(data, memory_updated_at=value) for value in (
            0, '2026-12-17T00:00:00Z', '2026-12-17T00:00:00.123+00:00',
            '2026-12-17T00:00:00.123456+08:00', '2026-02-31T00:00:00.123456+00:00'))
        for body in invalid:
            with self.subTest(body=body):
                self.assertFalse(VALIDATOR.is_valid(body))

    def test_accepted_v2_text_must_remain_editable(self):
        for text in ('Parks\x00', 'Parks\x01A', r'Parks\u0000'):
            with self.subTest(text=text):
                original = parse_manual(packed(dict(version='MEMORY-manual.2', operation_id='save',
                    item_id='place', subject='self', slot='travel.interests', kind='preference',
                    text=text, extent='long_term', context=None, occurred_at='unknown')))
                self.assertEqual(original.text, text)
                edit = TypedEdit.parse(packed(dict(version='MEMORY-management.2', action_id='change',
                    operation='edit', item_id='place', expected_version=1, expected_source_version=1,
                    context=None, text='I like museums.')))
                self.assertEqual(edit.command(original).text, 'I like museums.')
