"""Which Memory items an answer really handed the model, all of them (P-3 #2643, CJ_LIO_MEMORY_MASK; off by default).

`lio_memory_used` (`titles.py`) keeps at most three ids for the answer's "used" line. This record covers every item, so
the answer context can withhold exactly the earlier replies that may repeat an item the traveler stopped since
(`cj_api.lio_memory_mask`). It holds no id, title, text or slot: only `sha256(item_id)` (lowercase hex), the same digest
the erasure fence keeps for an erased item (`cj_memory_erasure_fence` kind `item`). Item ids are random (App UUID v4) or
digests (`history-item-v1:<sha256>`), never a sequence or text. An empty list means the run gave no Memory.

Retention: the record is a `cj_run_event` effect of the answer's RUN. It stays with that RUN until the account is deleted
(account cleanup deletes every RUN event of the scope). Erasing one item does not remove it: a RUN's events cannot be
removed one by one (the event sequence must stay contiguous), and after the item is gone the digest matches nothing but
the erasure fence's own digest. There is no traveler-facing export; this is described in docs/memory.md.
"""
from hashlib import sha256
import json
import logging
import os
import re

SWITCH = 'CJ_LIO_MEMORY_MASK'
GIVEN_EFFECT = 'lio_memory_given:'
MAX_GIVEN = 200
MAX_EFFECT_BYTES = 1800  # stay safely under Postgres B-Tree v4 2,704 B max on cj_run_one_effect (scope + run_id + value)
INCOMPLETE_EFFECT = GIVEN_EFFECT + '{"complete":false,"item_sha256":[]}'
_ITEM_ID = re.compile(r'[A-Za-z0-9][A-Za-z0-9_.:-]{0,255}')
_DIGEST = re.compile(r'[0-9a-f]{64}')


def item_digest(item_id):
    """The one digest used to record and to compare: sha256 of the item id's UTF-8 bytes, lowercase hex."""
    return sha256(item_id.encode('utf-8')).hexdigest()


def mask_enabled():
    """Exactly `on` turns it on; `off` (the default) and anything else are off, an unknown value with one audit line."""
    value = os.environ.get(SWITCH, 'off')
    if value not in ('off', 'on'):
        logging.getLogger('cj_usage.audit').warning('LIO_MEMORY_MASK_INVALID value_length=%d mode=off', len(value))
        return False
    return value == 'on'


def given_item_ids(run, keep=None):
    """Ids of the items `run.payload` carried, in payload order, mapped through the run's own snapshot; `keep` filters the
    snapshot commands (the guard's filter: an item it removed was not given). None when the payload cannot be read, or
    one of its items is not in the snapshot or has an id outside the item id form: nothing is then recorded, and that
    reply keeps the old rule."""
    try:
        payload = json.loads(bytes(run.payload).decode('utf-8'))
        sources = [item['source_id'] for item in payload['items']]
        commands = {item.command.source_id: item.command for item in run.snapshot.items}
    except Exception:
        return None
    ids = []
    for source in sources:
        command = commands.get(source)
        if command is None or type(command.item_id) is not str or not _ITEM_ID.fullmatch(command.item_id):
            return None
        if (keep is None or keep(command)) and command.item_id not in ids:
            ids.append(command.item_id)
    return ids


def given_effect(run, keep=None, *, given=True):
    """The effect for a completed answer, or None (switch off, no run, unreadable payload). `given=False`: the guard gave
    the model no Memory, recorded as an empty list."""
    if run is None or not mask_enabled():
        return None
    ids = [] if not given else given_item_ids(run, keep)
    if ids is None:
        return None
    value = dict(item_sha256=[item_digest(i) for i in ids[:MAX_GIVEN]], complete=len(ids) <= MAX_GIVEN)
    return GIVEN_EFFECT + json.dumps(value, separators=(',', ':'), sort_keys=True)


def _dump(digests, complete):
    return GIVEN_EFFECT + json.dumps(dict(item_sha256=digests, complete=complete), separators=(',', ':'), sort_keys=True)


def split_effects(value, *, max_bytes=MAX_EFFECT_BYTES):
    """Split a `lio_memory_given:` effect into disjoint index-safe chunks (each <= `max_bytes` UTF-8 bytes).
    Single records that already fit and non-matching strings are returned unchanged as `(value,)`.
    Incomplete records past `max_bytes` collapse to `INCOMPLETE_EFFECT` because readers ignore their entries anyway."""
    if type(value) is not str or not value.startswith(GIVEN_EFFECT) or len(value.encode('utf-8')) <= max_bytes:
        return (value,)
    try:
        record = json.loads(value.removeprefix(GIVEN_EFFECT))
    except ValueError:
        return (value,)
    if (type(record) is not dict or set(record) != {'item_sha256', 'complete'}
            or type(record['complete']) is not bool or type(record['item_sha256']) is not list):
        return (value,)
    if record['complete'] is not True:
        return (INCOMPLETE_EFFECT,)
    chunks, bucket = [], []
    for digest in record['item_sha256']:
        bucket.append(digest)
        if len(_dump(bucket, True).encode('utf-8')) <= max_bytes:
            continue
        bucket.pop()
        if not bucket:
            return (INCOMPLETE_EFFECT,)
        chunks.append(_dump(bucket, True))
        bucket = [digest]
        if len(_dump(bucket, True).encode('utf-8')) > max_bytes:
            return (INCOMPLETE_EFFECT,)
    if bucket:
        chunks.append(_dump(bucket, True))
    return tuple(chunks) if chunks else (INCOMPLETE_EFFECT,)


def parse_given(value):
    """The recorded item digests, or None for anything that is not exactly a complete record."""
    try:
        if not value.startswith(GIVEN_EFFECT):
            return None
        record = json.loads(value.removeprefix(GIVEN_EFFECT))
        digests = record['item_sha256']
        if (set(record) != {'item_sha256', 'complete'} or record['complete'] is not True or type(digests) is not list
                or len(digests) > MAX_GIVEN or any(type(d) is not str or _DIGEST.fullmatch(d) is None for d in digests)):
            return None
        return digests
    except Exception:
        return None


