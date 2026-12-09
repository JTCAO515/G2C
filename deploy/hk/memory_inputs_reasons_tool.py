"""Read-only: why the deployed memory-erasure comparison would refuse the stuck scopes' model inputs (R lane, P0).

Runs inside g2c-beta-postgres-1 with the operator connection of /local-pg/local-db.env, like
memory_erasure_readback_tool.py. deploy/release-tools/memory-inputs-reasons.py sends it on stdin to `python -B -`
behind a prelude it builds on the host: WORKER_IMAGE (the image id of g2c-beta-worker-1) and SOURCES, the exact text
of cj_strict_json/__init__.py and cj_cleanup/memory_inputs.py read out of that running worker. So the comparison judged
here is the one the deployed worker runs, not a copy kept in this repository. Only imports made while the sources
load are checked: a cj_ import deferred into a function body would resolve to this (operator) image's copy unnoticed;
the current sources have none. cj_cleanup.core is replaced by a module
holding only `Denied` (the real one imports cj_auth); memory_inputs uses nothing else from it.

One REPEATABLE READ READ ONLY transaction as the superuser operator (FORCE RLS), statement_timeout 20s per statement and
a 90 s limit on the whole read. Holds AccessShareLock while it runs. No input: every statement is fixed here.

For the scopes named in cj_memory_erasure_manifest (the erasures stuck at business/message), each stored original
model input -- cj_run_record.usage_input_bytes, cj_run_step_usage.input_bytes and cj_run_metered_operation.input_bytes,
with a command whose kind is 'model' (metered: the row's kind) -- is put through the deployed
memory_inputs.consumes_sources with no selected source, and classed:

  accepted  consumes_sources returns (it would compare the input instead of refusing the erasure)
  keys      the top-level key set is not one memory_inputs registers (unknown or missing keys)
  model     (endpoint, model) is not in REGISTERED_MODELS
  profile   native_turn_profile not in the registered four, or answer_format_profile not 'lio-user.1'
  slot      the envelope passes but a memory slot (the text after PREFIX) is not {version, items} as registered
  other:*   not_json, not_object, optional_value, synthetic_only, system, native_tools, external_tools_disabled,
            messages, message_shape (a slot message with other fields, or non-text content quoting the prefix),
            unexplained (refused and none of the above found)
  other:error:<class>  the deployed comparison itself raised something other than Denied (e.g. TypeError on an
            endpoint that is a list): the real erasure would crash on this row instead of refusing it
  mismatch  this diagnosis found a reason but consumes_sources accepted (a tool error; expected 0)

The first failing check wins, in the order memory_inputs applies them. Traveler originals are not loaded: a traveler
message that quotes the prefix would be judged as a slot here (the deployed comparison skips it); such a row lands in
'slot' or 'accepted'. Every refusal class is an upper bound, not only 'slot': memory_payload_plan.read_plan never
compares some rows at all (a run already related through message references, trip derivation or an earlier row of
the same run, and a payload equal to the message's own raw bytes), and this tool judges every row. '<oversize>' (over
1 MiB, not fetched) is itself a refusal in the real flow. Printed besides counts: for 'keys' the unknown and missing key
names, for 'model' the model names and endpoint hosts, for 'profile' the profile values -- each only when it looks like
a field or model name, else '<other>'; plus sha256 of each source text and the worker image id. Never printed:
account, scope, run or operation identifiers, digests of data, message text or any other JSON value.
"""
from hashlib import sha256
import json
from pathlib import Path
import re
import sys
import time
import types

import psycopg

MAX_INPUT = 1024 * 1024
BATCH = 20
DEADLINE = 90
NAME = re.compile(r'[A-Za-z_][A-Za-z0-9_]{0,39}')
MODULE = re.compile(r'[a-z_][a-z0-9_.]{0,60}')
VALUE = re.compile(r'[A-Za-z0-9][A-Za-z0-9_.@:/-]{0,63}')
HOST = re.compile(r'https://([a-z0-9.-]{1,80})(/[A-Za-z0-9/_.-]{0,80})?')
HEXLIKE = re.compile(r'[0-9A-Fa-f_-]{16,}|.*[0-9]{6,}.*')   # digests, UUIDs and long numbers are never shown
AT = re.compile(r'[^@]*@[0-9]{1,3}')   # '@' only as a version suffix (MODEL-TOOL-TURN-STREAM@2), never an address
SOURCE_NAMES = ('cj_strict_json', 'cj_cleanup.memory_inputs')
LEGACY_PROBE = b'{"messages":[],"system":null}'

INPUTS = (('cj_run_record', 'usage_input_bytes', 'usage_command_bytes', 'NULL'),
          ('cj_run_step_usage', 'input_bytes', 'command_bytes', 'NULL'),
          ('cj_run_metered_operation', 'input_bytes', 'command_bytes', 't.kind'))
INPUT_ROWS = """
SELECT {kind}, t.{command},
       CASE WHEN t.{column} IS NULL THEN 'erased' WHEN octet_length(t.{column})>%s THEN 'oversize' ELSE 'read' END,
       CASE WHEN octet_length(t.{column})<=%s THEN t.{column} END
FROM {table} t
WHERE t.{command} IS NOT NULL AND t.scope IN (SELECT DISTINCT scope FROM cj_memory_erasure_manifest)
"""
MANIFEST = "SELECT count(*), count(DISTINCT scope) FROM cj_memory_erasure_manifest"


def operator():
    for line in Path('/local-pg/local-db.env').read_text().splitlines():
        name, _, value = line.partition('=')
        if name == 'CJ_SUPABASE_OPERATOR_URI':
            return psycopg.connect(value, autocommit=True)
    raise RuntimeError('local database operator unavailable')


def load(sources):
    """The deployed memory_inputs module, built from the worker's source text."""
    if not isinstance(sources, dict) or set(sources) != set(SOURCE_NAMES):
        raise RuntimeError('worker sources missing')
    package = types.ModuleType('cj_cleanup')
    package.__path__ = []
    core = types.ModuleType('cj_cleanup.core')
    core.Denied = type('Denied', (Exception,), {})
    names = ('cj_cleanup', 'cj_cleanup.core') + SOURCE_NAMES
    saved = {name: sys.modules[name] for name in names if name in sys.modules}
    before = {name for name in sys.modules if name.startswith('cj_')}
    loaded = {}
    try:   # the imports inside the sources resolve to these modules only while they load
        sys.modules.update({'cj_cleanup': package, 'cj_cleanup.core': core})
        for name in SOURCE_NAMES:
            module = types.ModuleType(name)
            module.__file__ = '<worker:%s>' % name
            module.__package__ = name.rpartition('.')[0] if '.' in name else name
            sys.modules[name] = module
            exec(compile(sources[name], module.__file__, 'exec'), module.__dict__)
            loaded[name] = module
        # Any other cj_ import would come from this (operator) image, not from the worker: refuse rather than mix.
        extra = sorted({name for name in sys.modules if name.startswith('cj_')} - before - set(names))
        if extra:
            raise RuntimeError('worker sources import other modules: ' + ','.join(_shown(n, MODULE) for n in extra))
    finally:
        for name in names:
            sys.modules.pop(name, None)
        sys.modules.update(saved)
    mi = loaded['cj_cleanup.memory_inputs']
    # The deployed comparison must still be callable the way judge() calls it, and accept the legacy envelope: a
    # renamed function or a changed signature fails the whole read instead of turning every row into an 'error'.
    try:
        if mi.consumes_sources(LEGACY_PROBE, '', []) is not False:
            raise RuntimeError('deployed comparison answers the probe unexpectedly')
    except (AttributeError, TypeError, core.Denied) as error:
        raise RuntimeError('deployed comparison not callable as expected: ' + type(error).__name__) from None
    return mi, core.Denied



def _shown(value, pattern):
    ok = (isinstance(value, str) and pattern.fullmatch(value) and not HEXLIKE.fullmatch(value)
          and ('@' not in value or AT.fullmatch(value)))
    return value if ok else '<other>'


def _host(endpoint):
    found = HOST.fullmatch(endpoint) if isinstance(endpoint, str) else None
    return found.group(1) if found else '<other>'


def diagnose(mi, value):
    """(class, detail labels) for one decoded object, following memory_inputs' own checks in order."""
    fields = set(value)
    if fields == mi._LEGACY_FIELDS:
        return None, ()
    optional = fields - mi._HK_LIO_FIELDS
    unknown = optional - set(mi._OPTIONAL)
    missing = mi._HK_FIELDS - fields
    if missing or unknown:
        return 'keys', tuple('+' + _shown(k, NAME) for k in sorted(unknown)) + tuple(
            '-' + k for k in sorted(missing))
    if not all(mi._OPTIONAL[k](value[k]) for k in optional):
        return 'other:optional_value', ()
    core = fields - optional   # always within _HK_LIO_FIELDS and holding _HK_FIELDS here
    if core not in (mi._HK_FIELDS, mi._HK_NATIVE_FIELDS, mi._HK_LIO_FIELDS):
        nearest = mi._HK_NATIVE_FIELDS if core <= mi._HK_NATIVE_FIELDS else mi._HK_LIO_FIELDS
        return 'keys', tuple('-' + k for k in sorted(nearest - core))
    if (value['endpoint'], value['model']) not in mi.REGISTERED_MODELS:
        return 'model', (_shown(value['model'], VALUE) + '@' + _host(value['endpoint']),)
    if value['synthetic_only'] is not True:
        return 'other:synthetic_only', ()
    if value['system'] is not None and type(value['system']) is not str:
        return 'other:system', ()
    if core == mi._HK_FIELDS:
        return (None, ()) if value['native_tools'] is None else ('other:native_tools', ())
    if type(value['native_tools']) is not list or not value['native_tools']:
        return 'other:native_tools', ()
    if value['native_turn_profile'] not in mi._HK_NATIVE_PROFILES:
        return 'profile', ('native_turn_profile=' + _shown(value['native_turn_profile'], VALUE),)
    if type(value['external_tools_disabled']) is not bool:
        return 'other:external_tools_disabled', ()
    if core == mi._HK_LIO_FIELDS and value['answer_format_profile'] != 'lio-user.1':
        return 'profile', ('answer_format_profile=' + _shown(value['answer_format_profile'], VALUE),)
    return None, ()


def messages(mi, Denied, value):
    if type(value['messages']) is not list:
        return 'other:messages'
    for message in value['messages']:
        if type(message) is not dict or message.get('role') != 'user':
            continue
        content = message.get('content')
        if type(content) is not str:
            if content is not None and mi.PREFIX.strip() in json.dumps(content, ensure_ascii=False):
                return 'other:message_shape'
            continue
        if not content.startswith(mi.PREFIX):
            continue
        if set(message) != {'role', 'content'}:
            return 'other:message_shape'
        try:
            mi._slot_items(content)
        except Denied:
            return 'slot'
    return None


def judge(mi, Denied, raw):
    """(class, detail labels) of one stored input."""
    try:
        mi.consumes_sources(raw, '', [])
        refused = False
    except Denied:
        refused = True
    except Exception as error:
        # Counted only when it was raised inside the deployed source (the real erasure would crash on this row);
        # anything raised in this tool's own frames is a tool fault and fails the whole read.
        last = error.__traceback__
        while last.tb_next is not None:
            last = last.tb_next
        if not last.tb_frame.f_code.co_filename.startswith('<worker:'):
            raise
        return 'other:error:' + _shown(type(error).__name__, NAME), ()
    try:
        value = mi.decode(raw)
    except Denied:
        return ('other:not_json', ()) if refused else ('mismatch', ())
    if type(value) is not dict:
        found = ('other:not_object', ())
    else:
        found = diagnose(mi, value)
        if found[0] is None:
            found = (messages(mi, Denied, value), ())
    if found[0] is None:
        return ('other:unexplained', ()) if refused else ('accepted', ())
    return found if refused else ('mismatch', ())


def _add(counts, key, n=1):
    counts[key] = counts.get(key, 0) + n


def _is_model(kind, raw_command):
    if kind is not None:
        return kind == 'model'
    try:
        command = json.loads(bytes(raw_command).decode('utf-8'))
    except (ValueError, UnicodeError, RecursionError):
        return False
    return type(command) is dict and command.get('kind') == 'model'


def classify(db, mi, Denied, deadline):
    classes, details = {}, {}
    for table, column, command, kind in INPUTS:
        counts = {}
        with db.cursor(name='c9_reasons_' + table) as rows:
            rows.execute(INPUT_ROWS.format(table=table, column=column, command=command, kind=kind),
                         (MAX_INPUT, MAX_INPUT))
            while True:
                if time.monotonic() > deadline:
                    raise RuntimeError('read took longer than %d s' % DEADLINE)
                batch = rows.fetchmany(BATCH)
                if not batch:
                    break
                for operation, raw_command, state, raw in batch:
                    if not _is_model(operation, raw_command):
                        continue
                    if state != 'read':
                        _add(counts, '<' + state + '>')
                        continue
                    label, detail = judge(mi, Denied, bytes(raw))
                    _add(counts, label)
                    for item in detail:
                        _add(details.setdefault(label, {}), item)
        classes[table] = dict(sorted(counts.items()))
    return classes, {k: dict(sorted(v.items())) for k, v in sorted(details.items())}


def readback(db, mi, Denied):
    deadline = time.monotonic() + DEADLINE
    with db.transaction():
        db.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
        db.execute("SET LOCAL statement_timeout='20s'")
        if db.execute("SELECT current_setting('transaction_read_only')='on'").fetchone()[0] is not True:
            raise RuntimeError('read-only transaction required')
        if db.execute("SELECT current_setting('is_superuser')='on'").fetchone()[0] is not True:
            raise RuntimeError('local PostgreSQL operator required')
        manifest, scopes = db.execute(MANIFEST).fetchone()
        classes, details = classify(db, mi, Denied, deadline)
    return dict(manifest=manifest, manifest_scopes=scopes, classes=classes, details=details)


def main():
    sources, image = globals().get('SOURCES'), globals().get('WORKER_IMAGE')
    try:
        if not isinstance(image, str) or not re.fullmatch(r'sha256:[0-9a-f]{64}', image):
            raise RuntimeError('worker image id missing')
        mi, Denied = load(sources)
        with operator() as db:
            if db.execute("SELECT current_database()='postgres'").fetchone()[0] is not True:
                raise RuntimeError('local PostgreSQL database required')
            found = readback(db, mi, Denied)
        hashes = {name: sha256(sources[name].encode('utf-8')).hexdigest() for name in SOURCE_NAMES}
        print(json.dumps(dict(result='MEMORY_INPUTS_REASONS', worker_image=image, sources_sha256=hashes, **found),
                         separators=(',', ':'), sort_keys=True))
    except (psycopg.Error, OSError, ValueError, RuntimeError, KeyError, SyntaxError) as error:
        detail = type(error).__name__ if isinstance(error, psycopg.Error) else str(error)
        print(json.dumps(dict(result='MEMORY_INPUTS_REASONS_FAILED', detail=detail)), file=sys.stderr)
        raise SystemExit(2)
    except Exception as error:   # anything else: its class only, never its text
        detail = type(error).__name__
        print(json.dumps(dict(result='MEMORY_INPUTS_REASONS_FAILED', detail=detail)), file=sys.stderr)
        raise SystemExit(2)


if __name__ == '__main__':
    main()
