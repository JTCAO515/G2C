"""MEMORY internal candidate; trusted composition is the only entry authority."""
from dataclasses import dataclass
from datetime import datetime
import json
from cj_strict_json import reject_duplicates

class InvalidInput(ValueError): pass


unique_fields = reject_duplicates(InvalidInput, 'duplicate field')


def strict_object(raw):
    if type(raw) is not bytes or len(raw) > 32768: raise InvalidInput('bytes required')
    try: return json.loads(raw.decode('utf-8'), object_pairs_hook=unique_fields)
    except (ValueError, UnicodeError): raise InvalidInput('invalid JSON') from None
class Conflict(Exception): pass
class Unavailable(Exception): pass
class CommitUnknown(Exception): pass


class StoredMemoryUnusable(Exception):
    """#2622: a stored item row cannot be read back (its bytes do not parse, or its projection columns disagree with them).
    A data fault, never a configuration or identity fault. The two concrete classes keep the type each case had before
    (InvalidInput, Unavailable), so every existing handler sees exactly what it saw; only a runtime capture that opts in
    (`cj_memory.runtime`, CJ_LIO_MEMORY_FENCE_ONLY) tells them apart."""


class StoredItemUnreadable(StoredMemoryUnusable, InvalidInput): pass


class StoredProjectionMismatch(StoredMemoryUnusable, Unavailable): pass

@dataclass(frozen=True)
class Command:
    operation_id: str
    item_id: str
    subject: str
    slot: str
    kind: str
    text: str
    extent: str
    context_id: str | None
    source_id: str
    source_version: int
    occurred_at: str
    raw: bytes

    @property
    def context_kind(self):
        return 'legacy'

    @property
    def schema_version(self):
        return 1

    @classmethod
    def parse(cls, raw):
        obj = strict_object(raw)
        fields = set(cls.__dataclass_fields__) - {'raw'}
        if type(obj) is not dict or set(obj) != fields: raise InvalidInput('unsupported fields')
        for k in fields - {'source_version', 'context_id'}:
            if type(obj[k]) is not str or not obj[k].strip() or len(obj[k]) > 4096:
                raise InvalidInput('invalid field')
        if obj['kind'] not in ('fact', 'experience', 'preference', 'inference'): raise InvalidInput('kind')
        if obj['extent'] not in ('long_term', 'current'): raise InvalidInput('extent')
        if obj['extent'] == 'long_term' and obj['context_id'] is not None: raise InvalidInput('context')
        if obj['extent'] == 'current' and (type(obj['context_id']) is not str or not obj['context_id'].strip()): raise InvalidInput('context')
        if type(obj['source_version']) is not int or obj['source_version'] < 1: raise InvalidInput('version')
        # Approximate time is a display value, explicitly supplied; never invent a date.
        return cls(**obj, raw=raw)

@dataclass(frozen=True)
class Receipt:
    operation_id: str
    item_id: str
    version: int
    status: str
    input_sha256: str

@dataclass(frozen=True)
class Item:
    command: Command
    version: int
    status: str
    recorded_at: datetime

@dataclass(frozen=True)
class Context:
    items: tuple[Item, ...]
    # Entire scope epoch must be rechecked by RUN before publishing results.
    epoch: int

def current_context(tx, subject, context_id=None):
    """Canonical selection shared by read, validation and held-lock consumption."""
    epoch = tx.lock_scope()
    rows = tx.effective(subject, context_id)
    selected = {i.command.slot: i for i in rows if i.command.extent == 'long_term'}
    selected.update({i.command.slot: i for i in rows if i.command.extent == 'current'})
    return Context(tuple(selected[k] for k in sorted(selected)), epoch)


class Service:
    def __init__(self, repository, *, manual_policy=None, lifecycle_adapter=None):
        self.repository = repository
        self.manual_policy = manual_policy
        self.lifecycle_adapter = lifecycle_adapter

    def with_operation(self, guard, operation):
        """Trusted request entry: guard and JSON projection stay in one lifetime."""
        from .operation import with_operation
        return with_operation(self, guard, operation)

    def save(self, raw):
        c = Command.parse(raw)
        with self.repository.transaction() as tx:
            tx.lock_scope()
            old = tx.operation(c.operation_id)
            if old:
                if old[0] != raw: raise Conflict('operation bytes differ')
                result = old[1]
            else:
                # Authority row is installed by trusted composition, never by this service.
                confirmed = tx.source(c)
                status = 'active' if confirmed and c.kind != 'inference' else 'candidate'
                result = tx.insert(c, status)
        return result

    def save_manual(self, raw):
        from .manual import ManualPolicy, parse_manual
        c = parse_manual(raw)
        with self.repository.transaction() as tx:
            tx.lock_scope()
            old = tx.operation(c.operation_id)
            if old:
                if old[0] != raw: raise Conflict('operation bytes differ')
                result = old[1]  # Historical receipt; do not renew source or its expiry.
            else:
                if type(self.manual_policy) is not ManualPolicy:
                    raise Unavailable('manual policy unavailable')
                resolved = self.manual_policy.evaluate(c, raw)
                tx.create_manual_source(c, resolved, self.manual_policy.expires_at)
                confirmed = tx.source(c)
                status = 'active' if confirmed and c.kind != 'inference' else 'candidate'
                result = tx.insert(c, status, operation_raw=raw)
        return result

    def save_manual_typed(self, raw, authority, principal, *, mark_write=None):
        from .typed import save_manual
        return save_manual(self, raw, authority, principal, mark_write=mark_write)

    def query(self, operation_id):
        with self.repository.transaction() as tx:
            tx.lock_scope()
            old = tx.operation(operation_id)
        return old[1] if old else None  # Absence is not permission to resend an unknown action.

    def detail(self, item_id):
        with self.repository.transaction() as tx:
            tx.lock_scope()
            item = tx.legacy_detail(item_id)
        return item

    def groups(self):
        with self.repository.transaction() as tx:
            tx.lock_scope()
            result = tx.legacy_groups()
        return result

    def list_items(self, after=None, limit=50):
        if type(limit) is not int or not 1 <= limit <= 100: raise InvalidInput("limit")
        if after is not None and (type(after) is not str or not after): raise InvalidInput("after")
        with self.repository.transaction() as tx:
            tx.lock_scope()
            result = tx.legacy_list_items(after, limit)
        return result  # Live keyset page, not an immutable snapshot.

    def effective(self, subject, context_id=None):
        if type(subject) is not str or not subject: raise InvalidInput('subject')
        with self.repository.transaction() as tx:
            result = current_context(tx, subject, context_id)
        return result

    def check_fence(self, epoch):
        with self.repository.transaction() as tx:
            if tx.lock_scope() != epoch: raise Conflict('context changed')
        # RUN must hold this same scope lock through publication; a prior check alone is insufficient.
