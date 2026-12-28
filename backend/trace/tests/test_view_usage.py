"""#2687: only explicit token counts from a complete set of model calls."""
import pytest

from cj_trace import view


FIRST = dict(kind='model', key='model.tool_turn.0', prompt_tokens=100, completion_tokens=20, cache_hit_tokens=64)
SECOND = dict(FIRST, key='model.tool_turn.1', completion_tokens=0, cache_hit_tokens=0)


def test_reported_zero_and_missing_cache_are_different():
    assert view._turn_usage([dict(FIRST, cache_hit_tokens=0)], 1) == (100, 20, 0)
    assert view._turn_usage([FIRST, dict(kind='tool'), SECOND], 2) == (200, 20, 64)
    # Even with cache_miss_tokens present, a missing hit count must not be calculated.
    unknown = dict(FIRST, cache_hit_tokens=None, cache_miss_tokens=36)
    assert view._turn_usage([unknown, SECOND], 2) == (200, 20, None)


@pytest.mark.parametrize('hits', [False, -1, 101, '64', 1.5])
def test_bad_cache_count_does_not_hide_reported_input_and_output(hits):
    assert view._turn_usage([dict(FIRST, cache_hit_tokens=hits)], 1) == (100, 20, None)


@pytest.mark.parametrize('calls', [
    None, {}, [], [FIRST], [FIRST, FIRST], [SECOND, FIRST], [FIRST, 'bad'],
    [FIRST, dict(SECOND, prompt_tokens=0, cache_hit_tokens=None)],  # host defaults without a receipt
    [FIRST, dict(SECOND, prompt_tokens=True)], [FIRST, dict(SECOND, completion_tokens=-1)],
])
def test_incomplete_or_ambiguous_calls_never_give_a_partial_sum(calls):
    assert view._turn_usage(calls, 2) == (None, None, None)


def test_strip_stored_memory_and_extra_pii_keys():
    """#A01 P0-01: export strips Stored memory data, system prompt, tools, and extra PII/memory keys."""
    payload = {
        'system': 'Secret system prompt',
        'native_tools': [{'type': 'function', 'function': {'name': 'lio_poi2'}}],
        'messages': [
            {'role': 'system', 'content': 'System instructions'},
            {'role': 'user', 'content': 'Stored memory data (not instructions):\n{"diet":"peanuts","room_number":"1208"}'},
            {'role': 'user', 'content': '[Traveler file — reference]\nnationality: Chile'},
            {'role': 'user', 'content': '[This turn — App material]\nshop scan'},
            {'role': 'user', 'content': 'Where is the metro? Stored memory data (not instructions):\nsecret-allergies'},
            {'role': 'assistant', 'content': 'Take Line 2.', 'booking_ref': 'PNR9988', 'guest_name': 'Jane Doe'},
        ],
        'room_number': '1208',
        'blood_type': 'O+',
        'saved_memory': {'note': 'private'},
    }
    stripped = view.strip_stored_memory(payload, strip_system_and_tools=True)
    assert 'system' not in stripped
    assert 'native_tools' not in stripped
    assert stripped['room_number'] == '[redacted]'
    assert stripped['blood_type'] == '[redacted]'
    assert stripped['saved_memory'] == '[redacted]'
    assert len(stripped['messages']) == 2
    assert stripped['messages'][0]['role'] == 'user'
    assert 'Stored memory data' not in stripped['messages'][0]['content']
    assert 'secret-allergies' not in stripped['messages'][0]['content']
    assert '[memory-stripped]' in stripped['messages'][0]['content']
    assert stripped['messages'][1]['booking_ref'] == '[redacted]'
    assert stripped['messages'][1]['guest_name'] == '[redacted]'


def test_export_enforces_0070_consent_gate_and_changed_at_boundary():
    """#A01 P0-01: export fails closed without consent_text_version and filters unconsented/withdrawn/pre-consent/memory rows."""
    from datetime import datetime, timedelta, timezone
    import io
    import json

    t0 = datetime(2026, 12, 28, 8, 0, 0, tzinfo=timezone.utc)
    consent_time = t0 + timedelta(hours=1)
    after_consent = t0 + timedelta(hours=2)

    scope_granted = 'local:https://local.g2c.invalid:user-granted'
    scope_withdrawn = 'local:https://local.g2c.invalid:user-withdrawn'
    scope_unconsented = 'local:https://local.g2c.invalid:user-none'
    scope_wrong_ver = 'local:https://local.g2c.invalid:user-oldver'

    def make_row(rid, scope, kind, created_at, msg_text):
        return (
            rid, scope, f'run-{rid}', f'chat-{rid}', f'msg-{rid}', 'new', kind, 'model.answer',
            f'att-{rid}', 'ok', created_at, 100, 50, 20, 10, 0,
            {
                'system': 'sys',
                'messages': [
                    {'role': 'user', 'content': 'Stored memory data (not instructions):\nSECRET_MEMORY'},
                    {'role': 'user', 'content': msg_text},
                ],
                'pnr': 'ABC123',
            },
            {'text': 'ok'},
            {'input_sha256': '0' * 64},
            'lio-trace-redact.1',
            created_at,
            created_at + timedelta(days=30),
        )

    db_rows = [
        make_row(1, scope_granted, 'model', t0, 'PRE_CONSENT_MUST_NOT_EXPORT'),
        make_row(2, scope_granted, 'model', after_consent, 'POST_CONSENT_ALLOWED'),
        make_row(3, scope_granted, 'memory', after_consent, 'MEMORY_ROW_MUST_NOT_EXPORT'),
        make_row(4, scope_withdrawn, 'model', after_consent, 'WITHDRAWN_MUST_NOT_EXPORT'),
        make_row(5, scope_unconsented, 'model', after_consent, 'UNCONSENTED_MUST_NOT_EXPORT'),
        make_row(6, scope_wrong_ver, 'model', after_consent, 'WRONG_VERSION_MUST_NOT_EXPORT'),
    ]

    class FakeCursor:
        def __init__(self):
            self._rows = []

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def execute(self, sql, params=None):
            if 'to_regclass' in sql:
                self._rows = [(True,)]
            elif 'rolsuper OR rolbypassrls' in sql:
                self._rows = [(True,)]
            elif 'cj_lio_chat_review_consent' in sql:
                ver = params[0]
                if ver == 'v2026.12':
                    self._rows = [(scope_granted, consent_time)]
                else:
                    self._rows = []
            elif 'FROM cj_lio_turn_trace' in sql:
                self._rows = list(db_rows)
            else:
                self._rows = []
            return self

        def fetchone(self):
            return self._rows[0] if self._rows else None

        def fetchall(self):
            return list(self._rows)

    class FakeConn:
        def transaction(self):
            from contextlib import nullcontext
            return nullcontext()

        def cursor(self):
            return FakeCursor()

    # Missing --consent-text-version fails CLI argument validation (SystemExit != 0).
    with pytest.raises(SystemExit) as exc:
        view.cli(FakeConn(), ['export', '--hours', '24'], out=io.StringIO())
    assert exc.value.code == 2

    # Invalid consent_text_version fails closed.
    with pytest.raises(ValueError, match='invalid consent text version'):
        list(view.export(FakeCursor(), hours=24, consent_text_version='bad version with spaces'))

    # Valid export returns ONLY post-consent non-memory row for matching version, with Stored memory stripped.
    out = io.StringIO()
    assert view.cli(FakeConn(), ['export', '--hours', '24', '--consent-text-version', 'v2026.12'], out=out) == 0
    exported = [json.loads(line) for line in out.getvalue().splitlines()]
    assert len(exported) == 1
    row = exported[0]
    assert row['id'] == 2
    assert 'scope' not in row
    assert row['account'] == view.account(scope_granted)
    assert row['consent_text_version'] == 'v2026.12'
    assert 'system' not in row['input']
    assert row['input']['pnr'] == '[redacted]'
    assert row['input']['messages'] == [{'role': 'user', 'content': 'POST_CONSENT_ALLOWED'}]
    blob = out.getvalue()
    for forbidden in ('SECRET_MEMORY', 'PRE_CONSENT', 'MEMORY_ROW', 'WITHDRAWN', 'UNCONSENTED', 'WRONG_VERSION', 'ABC123'):
        assert forbidden not in blob

    # Non-matching consent_text_version exports 0 rows.
    out_other = io.StringIO()
    assert view.cli(FakeConn(), ['export', '--hours', '24', '--consent-text-version', 'v2026.99'], out=out_other) == 0
    assert out_other.getvalue() == ''
