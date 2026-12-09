"""#2790: the account's separate consent to having its chats read to improve Lio (policy 1.3, E-4 #2649)."""
import json
import unittest
from datetime import datetime, timezone
from pathlib import Path

from cj_api import lio_chat_review_consent as consent

TEXT = 'chat-review-2026-12'


class Request(unittest.TestCase):
    def body(self, **change):
        value = dict(version='LIO-chat-review-consent.1', state='granted', consent_text_version=TEXT, request_id='r1')
        value.update(change)
        return json.dumps(value).encode()

    def test_a_strict_body_parses(self):
        self.assertEqual(consent.parse_request(self.body()), ('granted', TEXT, 'r1'))
        self.assertEqual(consent.parse_request(self.body(state='withdrawn'))[0], 'withdrawn')

    def test_everything_else_is_refused(self):
        for raw in (b'', b'null', b'[]', b'{}', b'not json', '\xff'.encode('latin-1'), self.body(extra=1),
                    self.body(version='LIO-memory-consent.1'),           # the memory consent body is not this consent
                    self.body(version='LIO-chat-review-consent.2'), self.body(state='GRANTED'), self.body(state=True),
                    self.body(consent_text_version=''), self.body(consent_text_version='x' * 65),
                    self.body(consent_text_version='a b'), self.body(consent_text_version=3),
                    self.body(request_id=''), self.body(request_id='x' * 129), self.body(request_id='a/b'),
                    self.body(request_id=None), b'{"version":"LIO-chat-review-consent.1","state":"granted",'
                    b'"state":"withdrawn","consent_text_version":"v","request_id":"r"}'):
            with self.subTest(raw=raw[:40]), self.assertRaises(ValueError):
                consent.parse_request(raw)

    def test_the_wire_shape(self):
        self.assertEqual(consent.wire(dict(recorded=False, state='withdrawn', consent_text_version=None, changed_at=None)),
                         dict(version='LIO-chat-review-consent.1', state='withdrawn', recorded=False,
                              consent_text_version=None, changed_at=None))
        shown = consent.wire(dict(recorded=True, state='granted', consent_text_version=TEXT,
                                  changed_at=datetime(2026, 12, 9, 1, 2, 3, 456789, tzinfo=timezone.utc)))
        self.assertEqual(shown['changed_at'], '2026-12-09T01:02:03.456+00:00')


class Cursor:
    """Answers the role check, then the export query; records what was asked."""
    def __init__(self, sees_every_scope, rows=()):
        self.sees, self.rows, self.asked = sees_every_scope, list(rows), []

    def execute(self, sql, params=None):
        self.asked.append((sql, params))
        return self

    def fetchone(self):
        return (self.sees,)

    def fetchall(self):
        return self.rows


class Export(unittest.TestCase):
    def test_returns_the_scopes_for_exactly_the_given_text_version(self):
        at = datetime(2026, 12, 9, tzinfo=timezone.utc)
        cur = Cursor(True, [('local:a', at), ('local:b', at)])
        self.assertEqual(consent.consented_scopes(cur, TEXT), {'local:a': at, 'local:b': at})
        self.assertEqual(cur.asked[-1], (consent.CONSENTED, (TEXT,)))
        self.assertIn("state='granted' AND consent_text_version=%s", consent.CONSENTED)
        self.assertIn('DISTINCT ON (scope)', consent.CONSENTED)          # only each account's last record counts

    def test_a_role_limited_by_row_security_is_refused_not_read_as_nobody(self):
        for answer in (False, None):
            cur = Cursor(answer, [('local:a',)])
            with self.subTest(answer=answer), self.assertRaises(RuntimeError):
                consent.consented_scopes(cur, TEXT)
            self.assertEqual(len(cur.asked), 1)                           # the consent table was never read

    def test_the_text_version_must_be_named(self):
        for version in (None, '', 'a b', 'x' * 65, 3):
            with self.subTest(version=version), self.assertRaises(ValueError):
                consent.consented_scopes(Cursor(True), version)


class Separate(unittest.TestCase):
    def test_no_other_route_reads_this_consent(self):
        root = Path(__file__).resolve().parents[1]
        readers = sorted(str(p.relative_to(root)) for p in root.rglob('*.py')
                         if 'tests' not in p.parts and p.name != 'lio_chat_review_consent.py'
                         and 'cj_lio_chat_review_consent' in p.read_text())
        self.assertEqual(readers, [])                                  # the table is named only by its own module


class Contract(unittest.TestCase):
    def test_the_examples_match_the_schema_and_the_servers_own_parser(self):
        import jsonschema
        root = Path(__file__).resolve().parents[3] / 'contracts/message'
        schema = json.loads((root / 'lio-chat-review-consent-schema.1.json').read_text())
        examples = json.loads((root / 'lio-chat-review-consent-examples.1.json').read_text())
        for kind in ('request', 'response'):
            definition = dict(schema, **{'$ref': '#/$defs/' + kind})
            validator = jsonschema.Draft202012Validator(definition, format_checker=jsonschema.FormatChecker())
            for value in examples['valid_' + kind]:
                validator.validate(value)
                if kind == 'request':
                    self.assertEqual(consent.parse_request(json.dumps(value).encode()),
                                     (value['state'], value['consent_text_version'], value['request_id']))
            for value in examples['invalid_' + kind]:
                self.assertFalse(validator.is_valid(value), value)
                if kind == 'request':
                    with self.assertRaises(ValueError):
                        consent.parse_request(json.dumps(value).encode())


if __name__ == '__main__':
    unittest.main()
