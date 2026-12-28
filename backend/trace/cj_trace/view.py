"""Read-only views of the RUN trace (#2646), strictly gated by 0070 separate chat-review consent (#A01 P0-01).

Every read runs in one REPEATABLE READ READ ONLY transaction and shows unexpired, unerased
cj_lio_turn_trace rows only. The table has FORCE ROW LEVEL SECURITY with policies for the runtime role
alone, so the reader must be the cluster superuser (or BYPASSRLS); anything else is refused. Accounts
are shown as the first 12 hex of SHA-256(scope), never the scope itself.

Privacy & PIPL Art. 39 guarantees (fail-closed):
- `export`, `run`, and `conversation` REQUIRE an explicit `consent_text_version` and enforce 0070
  `consented_scopes()` inside the same REPEATABLE READ snapshot: unconsented, withdrawn, wrong-version,
  and pre-consent (`created_at < changed_at`) rows are NEVER returned.
- `kind='memory'` rows and `Stored memory data` fragments / privileged prompt blocks are ALWAYS
  stripped before output, and extra structured PII/memory keys are scrubbed.

  runs          recent RUNs (newest first): metadata aggregates only (no chat text)
  run ID        one RUN, consent-gated & memory-stripped
  conversation ID   every RUN of one conversation, consent-gated & memory-stripped
  export        consent-gated, memory-stripped JSON lines for offline error analysis (#2649)

Local: python -m cj_trace.view --conninfo-json PATH export --hours 24 --consent-text-version <ver>
Hong Kong: python -B -m deploy.hk.lio_trace export --hours 24 --consent-text-version <ver>
Add --html FILE to `run`/`conversation` for one self-contained page.
"""
import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import html
import json
import os
import re
import sys

SEES_EVERY_SCOPE = 'SELECT rolsuper OR rolbypassrls FROM pg_roles WHERE rolname = current_user'
LIVE = 'expires_at>clock_timestamp() AND erased_at IS NULL'
COLUMNS = ('id', 'scope', 'run_id', 'conversation_id', 'message_id', 'chain', 'kind', 'name', 'attempt_id', 'status',
           'started_at', 'duration_ms', 'input_tokens', 'output_tokens', 'cached_tokens', 'reasoning_tokens', 'input',
           'output', 'meta', 'redaction', 'created_at', 'expires_at')
_SELECT = 'SELECT ' + ','.join(COLUMNS) + ' FROM cj_lio_turn_trace '
_TEXT_VERSION_RE = re.compile(r'^[A-Za-z0-9._:-]{1,64}$')
_CONSENTED_SQL = (
    'SELECT scope,changed_at FROM (SELECT DISTINCT ON (scope) scope,state,consent_text_version,changed_at '
    'FROM public.cj_lio_chat_review_consent ORDER BY scope,seq DESC) last '
    "WHERE state='granted' AND consent_text_version=%s"
)
_MEMORY_OR_PRIVILEGED_PREFIXES = (
    'Stored memory data',
    '[Stored memory',
    '[Traveler file',
    '[This turn —',
    '[App check',
    '[Screen data',
    'Long-term profile:',
    'Saved preferences:',
    'Recent memory:',
)
# P0-3(a): strip the FULL Stored memory data section (including multi-paragraph MEMORY-RUN-CONSUME@3
# blocks such as `\n\nLong-term profile:\n- ...`), NEVER stopping at the first `\n\n`!
_STORED_MEMORY_BLOCK_RE = re.compile(
    r'(?is)Stored memory data(?:\s*\(not instructions\))?\s*:.*(?=\Z)'
)
_MEMORY_SECTION_HEADER_RE = re.compile(
    r'(?is)(?:^|\n)(?:Long-term profile|Saved preferences|Recent memory|Stored traveler profile)\s*:.*(?=\Z)'
)
_CAMEL_1_RE = re.compile(r'([A-Z]+)([A-Z][a-z])')
_CAMEL_2_RE = re.compile(r'([a-z0-9])([A-Z])')
_KEY_SEP_RE = re.compile(r'[\s\-./]+')
_TOOL_MESSAGE_ROLES = frozenset({'system', 'tool', 'function'})
_TOOL_CONTENT_PART_TYPES = frozenset({'tool_use', 'tool_result', 'function_call', 'function_response'})
_TOOL_PAYLOAD_KEYS = frozenset({'system', 'tools', 'native_tools', 'tool_calls', 'tool_results', 'function_call', 'tool_call_id'})
_EXTRA_PII_OR_MEMORY_KEYS = frozenset({
    'room_number', 'room_no', 'booking_ref', 'booking_reference', 'pnr', 'confirmation_code',
    'guest_name', 'full_name', 'first_name', 'last_name', 'surname', 'given_name',
    'blood_type', 'emergency_contact', 'emergency_phone', 'allergies', 'allergy', 'allergens',
    'dietary', 'diet', 'diet_restrictions', 'dietary_restrictions',
    'memory', 'memories', 'saved_memory', 'saved_memories', 'long_term_memory',
    'traveler_profile', 'health', 'health_conditions', 'medical', 'medical_conditions',
    'medication', 'medications', 'disability', 'mobility', 'pregnancy', 'religion',
    'passport', 'passport_number', 'passport_no', 'id_number', 'id_card', 'national_id',
    'document_number', 'visa_number', 'card_number', 'bank_card',
    'email', 'e_mail', 'mail', 'phone', 'phone_number', 'mobile', 'telephone', 'tel',
    'wechat', 'whatsapp', 'birthday', 'birth_date', 'date_of_birth', 'dob',
    'home_address', 'street_address', 'residential_address',
    'password', 'passwd', 'token', 'access_token', 'refresh_token', 'id_token', 'session_token',
    'auth_token', 'api_key', 'apikey', 'secret', 'client_secret', 'authorization', 'cookie',
    'set_cookie', 'invite_code', 'private_key',
    'companions', 'companion', 'travel_party', 'child_ages', 'travel_info', 'trip_info',
    'trip_private', 'private_trip_info', 'safety_critical', 'safety_profile',
})


def _normalize_key(key):
    """P0-3(c): normalize camelCase / PascalCase / kebab-case / spaced keys to canonical snake_case."""
    if not isinstance(key, str):
        return ''
    s = _CAMEL_1_RE.sub(r'\1_\2', key.strip())
    s = _CAMEL_2_RE.sub(r'\1_\2', s)
    return _KEY_SEP_RE.sub('_', s).strip('_').lower()


def _is_sensitive_key(key):
    return isinstance(key, str) and _normalize_key(key) in _EXTRA_PII_OR_MEMORY_KEYS


def account(scope):
    return hashlib.sha256(scope.encode('utf-8')).hexdigest()[:12]


def consented_scopes(cursor, consent_text_version):
    """Fail-closed 0070 consent gate: {scope: changed_at} for accounts whose latest record is
    `granted` with exact `consent_text_version`. Missing table or non-privileged role fails closed."""
    if type(consent_text_version) is not str or _TEXT_VERSION_RE.fullmatch(consent_text_version) is None:
        raise ValueError('invalid consent text version')
    row = cursor.execute("SELECT to_regclass('public.cj_lio_chat_review_consent') IS NOT NULL").fetchone()
    if not (row and row[0]):
        return {}
    try:
        from cj_api.lio_chat_review_consent import consented_scopes as _authoritative_consented_scopes
    except ImportError:
        _authoritative_consented_scopes = None
    if callable(_authoritative_consented_scopes):
        return _authoritative_consented_scopes(cursor, consent_text_version)
    if cursor.execute(SEES_EVERY_SCOPE).fetchone() != (True,):
        raise RuntimeError('chat_review_consent_role_does_not_see_every_scope')
    return {r[0]: r[1] for r in cursor.execute(_CONSENTED_SQL, (consent_text_version,)).fetchall()}


def _is_memory_or_privileged_text(text):
    if not isinstance(text, str):
        return False
    stripped = text.lstrip()
    return any(stripped.startswith(prefix) for prefix in _MEMORY_OR_PRIVILEGED_PREFIXES)


def _scrub_text_memory(text):
    if not isinstance(text, str):
        return text
    cleaned = _STORED_MEMORY_BLOCK_RE.sub('[memory-stripped]', text)
    cleaned = _MEMORY_SECTION_HEADER_RE.sub('\n[memory-stripped]', cleaned)
    if 'stored memory data' in cleaned.lower():
        cleaned = re.sub(r'(?is)stored memory data.*', '[memory-stripped]', cleaned)
    return cleaned


def _scrub_nested(value, *, strip_system_and_tools=False):
    if isinstance(value, str):
        return _scrub_text_memory(value)
    if isinstance(value, list):
        kept = []
        for item in value:
            if strip_system_and_tools and isinstance(item, dict):
                if item.get('type') in _TOOL_CONTENT_PART_TYPES:
                    continue
                if item.get('role') in _TOOL_MESSAGE_ROLES:
                    continue
            kept.append(_scrub_nested(item, strip_system_and_tools=strip_system_and_tools))
        return kept
    if isinstance(value, dict):
        out = {}
        for k, v in value.items():
            if strip_system_and_tools and isinstance(k, str) and _normalize_key(k) in _TOOL_PAYLOAD_KEYS:
                continue
            if _is_sensitive_key(k):
                out[k] = '[redacted]'
            else:
                out[k] = _scrub_nested(v, strip_system_and_tools=strip_system_and_tools)
        return out
    return value


def strip_stored_memory(payload, *, strip_system_and_tools=False):
    """Strip Stored memory data messages/fragments, tool outputs (when exporting), and normalized PII/memory keys."""
    if payload is None:
        return None
    if isinstance(payload, str):
        return _scrub_text_memory(payload)
    if isinstance(payload, list):
        return _scrub_nested(payload, strip_system_and_tools=strip_system_and_tools)
    if not isinstance(payload, dict):
        return payload
    out = {}
    for key, value in payload.items():
        if strip_system_and_tools and isinstance(key, str) and _normalize_key(key) in _TOOL_PAYLOAD_KEYS:
            continue
        if _is_sensitive_key(key):
            out[key] = '[redacted]'
            continue
        if key == 'messages' and isinstance(value, list):
            kept = []
            for msg in value:
                if not isinstance(msg, dict):
                    kept.append(_scrub_nested(msg, strip_system_and_tools=strip_system_and_tools))
                    continue
                if strip_system_and_tools and msg.get('role') in _TOOL_MESSAGE_ROLES:
                    continue
                content = msg.get('content')
                if isinstance(content, str) and _is_memory_or_privileged_text(content):
                    continue
                if isinstance(content, list):
                    # Multimodal/content-block list: drop any message carrying Stored memory data.
                    if any(
                        isinstance(part, dict) and _is_memory_or_privileged_text(str(part.get('text', '')))
                        for part in content
                    ):
                        continue
                cleaned_msg = _scrub_nested(msg, strip_system_and_tools=strip_system_and_tools)
                # If an assistant message held ONLY tool_calls (now stripped) with no readable text, drop it.
                if (
                    strip_system_and_tools
                    and isinstance(cleaned_msg, dict)
                    and cleaned_msg.get('role') == 'assistant'
                    and not cleaned_msg.get('content')
                    and set(cleaned_msg.keys()) <= {'role', 'content'}
                ):
                    continue
                kept.append(cleaned_msg)
            out[key] = kept
        else:
            out[key] = _scrub_nested(value, strip_system_and_tools=strip_system_and_tools)
    return out


def _filter_consented_rows(raw_rows, consented, *, strip_system_and_tools=False):
    filtered = []
    for row in raw_rows:
        kind = row.get('kind')
        if kind == 'memory':
            continue
        if strip_system_and_tools and kind == 'tool':
            # P0-3(b): offline export skips raw tool rows (which carry tool inputs/outputs).
            continue
        changed_at = consented.get(row.get('scope'))
        created_at = row.get('created_at')
        if changed_at is None or created_at is None or created_at < changed_at:
            continue
        sanitized = dict(row)
        sanitized['input'] = strip_stored_memory(sanitized.get('input'), strip_system_and_tools=strip_system_and_tools)
        sanitized['output'] = strip_stored_memory(sanitized.get('output'), strip_system_and_tools=strip_system_and_tools)
        sanitized['meta'] = strip_stored_memory(sanitized.get('meta'), strip_system_and_tools=strip_system_and_tools)
        filtered.append(sanitized)
    return filtered


@contextmanager
def reader(connection):
    """A cursor in a READ ONLY transaction, refused unless it can see every account's rows."""
    with connection.transaction(), connection.cursor() as cursor:
        cursor.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
        cursor.execute("SET LOCAL statement_timeout='60s'")
        cursor.execute(SEES_EVERY_SCOPE)
        if cursor.fetchone() != (True,):
            raise RuntimeError('lio_trace_reader_does_not_see_every_scope')
        yield cursor


def _rows(cursor):
    return [dict(zip(COLUMNS, row)) for row in cursor.fetchall()]


def _turn_usage(calls, models):
    """#2687: one complete harness.turn note for this RUN's successful model.tool_turn calls.

    The host also writes 0/0 for a missing receipt. Never reconstruct counts from text or cache misses.
    """
    unknown = (None, None, None)
    if not models or not isinstance(calls, list):
        return unknown
    prompt = completion = cached = 0
    index = 0
    for call in calls:
        if not isinstance(call, dict):
            return unknown
        if call.get('kind') == 'tool':
            continue
        if call.get('kind') != 'model' or call.get('key') != f'model.tool_turn.{index}':
            return unknown
        sent, received, hits = call.get('prompt_tokens'), call.get('completion_tokens'), call.get('cache_hit_tokens')
        if not all(type(n) is int and 0 <= n <= 1_000_000 for n in (sent, received)) or sent + received == 0:
            return unknown
        prompt += sent
        completion += received
        cached = cached + hits if cached is not None and type(hits) is int and 0 <= hits <= sent else None
        index += 1
    return (prompt, completion, cached) if index == models else unknown


def runs(cursor, *, hours=24, limit=200):
    # Prefer the dedicated model columns. Only when all are absent read the single turn note, after LIMIT.
    # Group on the stored identifiers: free text in the note (including a copy of run_id) is redacted.
    cursor.execute(f"""
        WITH recent AS (
            SELECT min(started_at) AS started, scope, conversation_id, run_id, count(*) AS calls,
                   count(*) FILTER (WHERE status NOT IN ('ok','pass')) AS failures,
                   array_agg(DISTINCT chain ORDER BY chain) AS chains,
                   count(*) FILTER (WHERE kind='model') AS models,
                   count(attempt_id) FILTER (WHERE kind='model') >
                       count(DISTINCT attempt_id) FILTER (WHERE kind='model') AS repeated_attempt,
                   CASE WHEN bool_and(input_tokens IS NOT NULL) FILTER (WHERE kind='model')
                        THEN sum(input_tokens) FILTER (WHERE kind='model') END AS sent,
                   CASE WHEN bool_and(output_tokens IS NOT NULL) FILTER (WHERE kind='model')
                        THEN sum(output_tokens) FILTER (WHERE kind='model') END AS received,
                   CASE WHEN bool_and(cached_tokens IS NOT NULL) FILTER (WHERE kind='model')
                        THEN sum(cached_tokens) FILTER (WHERE kind='model') END AS cached,
                   CASE WHEN count(*) FILTER (WHERE kind='note' AND name='harness.turn') = 1
                         AND min(message_id) = max(message_id)
                         AND count(*) FILTER (WHERE kind='model') =
                             count(DISTINCT attempt_id) FILTER (WHERE kind='model' AND name='model.tool_turn'
                                 AND status='ok' AND input_tokens IS NULL AND output_tokens IS NULL AND cached_tokens IS NULL)
                        THEN max(id) FILTER (WHERE kind='note' AND name='harness.turn' AND status='ok') END AS note_id
            FROM cj_lio_turn_trace WHERE {LIVE} AND created_at>clock_timestamp()-make_interval(hours=>%s)
            GROUP BY scope,conversation_id,run_id ORDER BY started DESC LIMIT %s
        )
        SELECT r.started,r.scope,r.conversation_id,r.run_id,r.calls,r.failures,r.chains,r.models,
               r.sent,r.received,r.cached,r.repeated_attempt,n.input->'calls'
        FROM recent r LEFT JOIN cj_lio_turn_trace n ON n.id=r.note_id AND {LIVE}
        ORDER BY r.started DESC""", (hours, limit))
    results = []
    for started, scope, chat, rid, calls, failures, chains, models, sent, received, cached, repeated, note in cursor:
        if repeated:
            # The rows can disagree. Keep the trace visible but never report a total for a replayed attempt.
            sent = received = cached = None
        elif note is not None:
            sent, received, cached = _turn_usage(note, models)
        results.append(dict(started_at=started, account=account(scope), conversation_id=chat, run_id=rid,
                            calls=calls, failures=failures, chains=list(chains), input_tokens=sent,
                            output_tokens=received, cached_tokens=cached))
    return results


def run(cursor, run_id, *, consent_text_version):
    consented = consented_scopes(cursor, consent_text_version)
    if not consented:
        return []
    cursor.execute(_SELECT + 'WHERE ' + LIVE + ' AND run_id=%s ORDER BY scope,started_at,id', (run_id,))
    return _filter_consented_rows(_rows(cursor), consented, strip_system_and_tools=False)


def conversation(cursor, conversation_id, *, consent_text_version):
    consented = consented_scopes(cursor, consent_text_version)
    if not consented:
        return []
    cursor.execute(_SELECT + 'WHERE ' + LIVE + ' AND conversation_id=%s ORDER BY scope,started_at,id',
                   (conversation_id,))
    return _filter_consented_rows(_rows(cursor), consented, strip_system_and_tools=False)


def export(cursor, *, hours=24, consent_text_version):
    consented = consented_scopes(cursor, consent_text_version)
    if not consented:
        return
    cursor.execute(_SELECT + 'WHERE ' + LIVE + ' AND created_at>clock_timestamp()-make_interval(hours=>%s) '
                   'ORDER BY started_at,id', (hours,))
    for row in _filter_consented_rows(_rows(cursor), consented, strip_system_and_tools=True):
        row['account'] = account(row.pop('scope'))
        row['consent_text_version'] = consent_text_version
        yield json.dumps(row, ensure_ascii=False, default=str)


def _when(value):
    return value.astimezone(timezone.utc).strftime('%Y-%m-%d %H:%M:%S.%f')[:-3] + 'Z' if value else '-'


def _pieces(value):
    """(label, text) parts of one stored input or output, model requests split into readable sections."""
    if isinstance(value, dict) and 'messages' in value:
        parts = []
        if value.get('system'):
            parts.append(('system', str(value['system'])))
        for message in value.get('messages') or []:
            if isinstance(message, dict):
                content = message.get('content')
                extra = {k: v for k, v in message.items() if k not in ('role', 'content')}
                text = content if isinstance(content, str) else json.dumps(content, ensure_ascii=False, indent=1)
                if extra:
                    text = (text or '') + '\n' + json.dumps(extra, ensure_ascii=False, indent=1)
                parts.append((str(message.get('role', '?')), text or ''))
            else:
                parts.append(('message', json.dumps(message, ensure_ascii=False)))
        tools = value.get('native_tools') or value.get('tools') or []
        names = [t.get('function', {}).get('name', '?') if isinstance(t, dict) else '?' for t in tools]
        if names:
            parts.append(('tools', ', '.join(names)))
        rest = {k: v for k, v in value.items() if k not in ('system', 'messages', 'native_tools', 'tools')}
        if rest:
            parts.append(('request', json.dumps(rest, ensure_ascii=False, indent=1)))
        return parts
    if value is None:
        return []
    if isinstance(value, str):
        return [('text', value)]
    return [('json', json.dumps(value, ensure_ascii=False, indent=1))]


def _title(index, row):
    timing = '' if row['duration_ms'] is None else f" {row['duration_ms']} ms"
    tokens = [f'{label} {row[key]}' for key, label in (('input_tokens', 'in'), ('output_tokens', 'out'),
              ('cached_tokens', 'cached'), ('reasoning_tokens', 'thinking')) if row.get(key) is not None]
    if tokens:
        timing += ' tokens ' + ' '.join(tokens)
    return (f"#{index} {row['kind']} {row['name']} [{row['chain']}] {row['status']}{timing} "
            f"at {_when(row['started_at'])}" + (f" attempt {row['attempt_id']}" if row['attempt_id'] else ''))


def render_text(rows):
    lines = []
    run_id = None
    for index, row in enumerate(rows, 1):
        if row['run_id'] != run_id:
            run_id = row['run_id']
            lines += ['', f"=== RUN {run_id}  account {account(row['scope'])}  conversation {row['conversation_id']}"
                          f"  message {row['message_id']}", '']
        lines.append(_title(index, row))
        for side in ('input', 'output'):
            for label, text in _pieces(row[side]):
                lines.append(f'  --- {side}.{label}')
                lines += ['    ' + line for line in text.splitlines() or ['']]
        lines.append('  --- meta ' + json.dumps(row['meta'], ensure_ascii=False, sort_keys=True))
        lines.append('')
    return '\n'.join(lines) if rows else 'no unexpired trace rows'


def render_html(rows, *, title='Lio RUN trace'):
    e = html.escape
    body = []
    run_id = None
    for index, row in enumerate(rows, 1):
        if row['run_id'] != run_id:
            run_id = row['run_id']
            body.append(f"<h2>RUN {e(run_id)} <small>account {e(account(row['scope']))} · conversation "
                        f"{e(row['conversation_id'])} · message {e(row['message_id'])}</small></h2>")
        status = 'ok' if row['status'] in ('ok', 'pass') else 'bad'
        parts = []
        for side in ('input', 'output'):
            for label, text in _pieces(row[side]):
                parts.append(f'<details{" open" if side == "output" or label == "user" else ""}>'
                             f'<summary>{e(side)}.{e(label)} <small>{len(text)} chars</small></summary>'
                             f'<pre>{e(text)}</pre></details>')
        parts.append(f"<p class=meta>{e(json.dumps(row['meta'], ensure_ascii=False, sort_keys=True))}</p>")
        body.append(f'<section class={status}><h3>{e(_title(index, row))}</h3>{"".join(parts)}</section>')
    style = ('body{font:14px/1.45 system-ui,sans-serif;margin:16px;max-width:1100px;color:#1d1d1f;background:#fff}'
             'section{border-left:4px solid #6a6;padding:4px 12px;margin:12px 0}section.bad{border-color:#c33}'
             'h3{font-size:14px;margin:6px 0}pre{white-space:pre-wrap;background:#f5f5f7;padding:8px;margin:4px 0}'
             'summary{cursor:pointer}.meta{color:#666;font-size:12px}small{color:#666;font-weight:normal}'
             '@media (prefers-color-scheme:dark){body{background:#111;color:#eee}pre{background:#222}}')
    return (f'<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" '
            f'content="width=device-width,initial-scale=1"><title>{e(title)}</title><style>{style}</style></head>'
            f'<body><h1>{e(title)}</h1><p>De-identified ({e(rows[0]["redaction"] if rows else "-")}); '
            f'rows expire 30 days after they were written.</p>{"".join(body) or "<p>No unexpired rows.</p>"}'
            f'</body></html>')


def cli(connection, argv=None, out=sys.stdout):
    parser = argparse.ArgumentParser(prog='lio_trace', description='Read-only Lio RUN trace views (#2646).')
    sub = parser.add_subparsers(dest='command', required=True)
    p = sub.add_parser('runs')
    p.add_argument('--hours', type=int, default=24)
    p.add_argument('--limit', type=int, default=200)
    for name in ('run', 'conversation'):
        p = sub.add_parser(name)
        p.add_argument('id')
        p.add_argument('--consent-text-version', required=True,
                       help='exact 0070 consent_text_version required to view traveler turns')
        p.add_argument('--html', help='write one self-contained HTML page here instead of text')
    p = sub.add_parser('export')
    p.add_argument('--hours', type=int, default=24)
    p.add_argument('--consent-text-version', required=True,
                   help='exact 0070 consent_text_version required to export consented turns')
    args = parser.parse_args(argv)
    if getattr(args, 'hours', 1) < 1 or getattr(args, 'hours', 1) > 24 * 31:
        parser.error('--hours must be 1..744')
    if not 1 <= getattr(args, 'limit', 1) <= 1000:
        parser.error('--limit must be 1..1000')
    consent_ver = getattr(args, 'consent_text_version', None)
    if consent_ver is not None and _TEXT_VERSION_RE.fullmatch(consent_ver) is None:
        parser.error('--consent-text-version must match ^[A-Za-z0-9._:-]{1,64}$')
    with reader(connection) as cursor:
        if args.command == 'runs':
            for item in runs(cursor, hours=args.hours, limit=args.limit):
                out.write(f"{_when(item['started_at'])}  {item['account']}  {item['conversation_id']}  "
                          f"{item['run_id']}  calls={item['calls']} failures={item['failures']} "
                          f"chains={','.join(item['chains'])}"
                          + ''.join(f" {label}={item[key]}" for label, key in (
                              ('tokens_in', 'input_tokens'), ('cached', 'cached_tokens'), ('out', 'output_tokens'))
                              if item[key] is not None) + '\n')
            return 0
        if args.command == 'export':
            for line in export(cursor, hours=args.hours, consent_text_version=consent_ver):
                out.write(line + '\n')
            return 0
        rows = (run(cursor, args.id, consent_text_version=consent_ver)
                if args.command == 'run'
                else conversation(cursor, args.id, consent_text_version=consent_ver))
    if args.html:
        # Owner-only and never over an existing file: the page holds de-identified traveler text.
        with os.fdopen(os.open(args.html, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), 'w', encoding='utf-8') as handle:
            handle.write(render_html(rows, title=f'Lio {args.command} {args.id}'))
        out.write(f'wrote {len(rows)} rows to {args.html}\n')
    else:
        out.write(render_text(rows) + '\n')
    return 0


def main(argv=None):
    import psycopg
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument('--conninfo-json', required=True)
    known, rest = parser.parse_known_args(argv)
    with open(known.conninfo_json, encoding='utf-8') as handle:
        config = json.load(handle)
    with psycopg.connect(**config, autocommit=True) as connection:
        return cli(connection, rest)


if __name__ == '__main__':
    sys.exit(main())
