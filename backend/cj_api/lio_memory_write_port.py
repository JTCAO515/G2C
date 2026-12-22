"""#2690: the memory_write and memory_delete WritePort for one authenticated turn, outside the database-free harness.

The host supplies its scope-bound memory services for `request.account`:
- `memory`: `cj_memory.domain.Service` (or compatible `save_manual(raw)` / `query(operation_id)` with `repository.scope`)
- `management`: optional `cj_memory_management.service.Service` (`apply(raw)` / `query(action_id)` with `repository.scope`)
  for `memory_write` edits (`MEMORY-MANAGEMENT-EDIT@1`) and `memory_delete` stop-use (`MEMORY-STOP-USE@1`)
- `erasure`: optional single-item erasure adapter (`scope`, `delete(raw) -> bytes`, `progress(action_id) -> bytes | None`)
  for `memory_delete` (`MEMORY-ERASURE@1`). `progress(action_id)` may return `None` only when the lookup succeeded and
  confirmed no fence row exists; raising `Unavailable` is treated as `submitted_unknown` and never authorizes a write.
  Real `ErasureService.progress()` queries `cj_memory_erasure_fence` (which has no `item_id` column) and returns
  `{action_id, operation_id, item_version, scope_epoch, stop_use, online_status, steps}` without `item_id`. Adapters may
  either project `item_id` from `cj_memory_erasure_manifest` or pass through raw `progress()` bytes: pure queries
  (`expected_erasure is None`) validate `action_id`, `operation_id`, `item_version`, `scope_epoch`,
  `stop_use == 'stopped'`, and `steps` (accepting omitted `item_id`), while `delete()` requires `item_id` and
  post-write readback checks `operation_id`, `item_version`, `scope_epoch` (plus `item_id` whenever returned).

Outcome mapping onto `lio_harness.data.WRITE_STATES` (docs/design/lio-harness-interfaces.md §3):
- done (active write / edit, or erasure `online_status == 'complete'`) -> `done`
- proposed (`candidate` write waiting for traveler confirmation) -> `proposed`
- stopping (stop-use `withdrawn`, or erasure stopped with cleanup not yet `complete`) -> `stopping`
- refused / not_saved (invalid format, conflict without winning receipt, unavailable policy/source) -> `failed` + reason
- unknown (lost reply, timeout, uncertain OperationalError, `CommitUnknown` / `RuntimeUnknown`, any `commit_possible=True`) -> `submitted_unknown`

Authorization and programming errors (without `commit_possible=True`) propagate unchanged. Neither `action.label`,
`action.target`, `action.key`, `action_id`, `item_id`, `payload` nor raw exception text ever enters `WriteStatus`.
"""
from dataclasses import dataclass
import hashlib
import json
import re

from psycopg import OperationalError

from cj_cleanup.postgres import (
    CommitUnknown as CleanupCommitUnknown,
    Unavailable as CleanupUnavailable,
)
from cj_memory.domain import (
    CommitUnknown as MemoryCommitUnknown,
    Conflict as MemoryConflict,
    InvalidInput as MemoryInvalidInput,
    Unavailable as MemoryUnavailable,
    strict_object,
    unique_fields,
)
from cj_memory.manual import parse_manual
from cj_memory.runtime import RuntimeUnknown
from cj_memory_jobs.codec import (
    CommitUnknown as JobCommitUnknown,
    Conflict as JobConflict,
    InvalidInput as JobInvalidInput,
    Unavailable as JobUnavailable,
)
from cj_memory_management.edit import Edit
from cj_memory_management.typed_guarded import NotApplied
from cj_memory_withdrawal.erasure_command import ErasureCommand
from cj_memory_withdrawal.stop_use import StopUse
from cj_message.domain import CommitUnknown as MessageCommitUnknown
from cj_strict_json import compact
from cj_trip.domain import CommitUnknown as TripCommitUnknown, Denied

from .lio_harness.data import TurnRequest, WriteAction, WriteStatus, write_action

_MEMORY_KINDS = ('memory_write', 'memory_delete')
_TARGET_PREFIX = 'memory:'
_MAX_ID_LEN = 4096
_MAX_PAYLOAD_BYTES = 32768

_WRITE_LABEL = '这条记忆'
_PROPOSED_LABEL = '记忆保存建议'
_DISABLED_LABEL = '这条已停用的记忆'
_DELETE_LABEL = '这条记忆'

_REASON_FORMAT = '这条记忆的格式不正确。'
_REASON_CONFLICT = '这条记忆已被更新，请先确认最新内容。'
_REASON_UNAVAILABLE = '当前无法操作这条记忆，请稍后在「记忆」页处理。'
_REASON_UNSUPPORTED_WRITE = '当前暂无法从对话保存记忆，请到「记忆」页操作。'
_REASON_UNSUPPORTED_EDIT = '当前暂无法从对话修改记忆，请到「记忆」页操作。'
_REASON_UNSUPPORTED_DELETE = '当前暂无法从对话删除记忆，请到「记忆」页操作。'

_STOPPING_CLEANUP_STATUSES = frozenset({
    'pending',
    'awaiting_revocation',
    'in_progress',
    'unknown',
    'blocked',
    'failed',
})
_MANUAL_SERVER_FIELDS = frozenset({'operation_id', 'action_id', 'source_id', 'source_version'})
_ACTION_ID_FIELDS = frozenset({'operation_id', 'action_id'})

_CONFLICT_ERRORS = (MemoryConflict, JobConflict)
_INVALID_ERRORS = (MemoryInvalidInput, JobInvalidInput)
_UNAVAILABLE_ERRORS = (MemoryUnavailable, JobUnavailable, CleanupUnavailable)
_COMMIT_UNKNOWN_ERRORS = (
    MemoryCommitUnknown,
    JobCommitUnknown,
    MessageCommitUnknown,
    TripCommitUnknown,
    CleanupCommitUnknown,
    RuntimeUnknown,
)
_UNCERTAIN_SQLSTATES = frozenset({'55P03', '57014', '57P01', '57P02'})
_SHA256_HEX = re.compile(r'[0-9a-f]{64}\Z')
_UNSET = object()


def _unknown(kind: str) -> WriteStatus:
    return WriteStatus(kind, _WRITE_LABEL if kind == 'memory_write' else _DELETE_LABEL, 'submitted_unknown')


def _failed(kind: str, reason: str) -> WriteStatus:
    return WriteStatus(kind, _WRITE_LABEL if kind == 'memory_write' else _DELETE_LABEL, 'failed', reason)


def _uncertain(error: BaseException) -> bool:
    if getattr(error, 'commit_possible', False):
        return True
    if isinstance(error, (*_COMMIT_UNKNOWN_ERRORS, TimeoutError, ConnectionError)):
        return True
    if isinstance(error, OperationalError):
        return (error.sqlstate is None or error.sqlstate.startswith('08')
                or error.sqlstate in _UNCERTAIN_SQLSTATES)
    return False


def _is_id_conflict(error: BaseException) -> bool:
    return 'bytes differ' in ' '.join(str(arg) for arg in error.args).lower()


def _scope_of(service, *, prefer_repository: bool) -> str:
    if prefer_repository:
        repository = getattr(service, 'repository', None)
        scope = getattr(repository, 'scope', None)
    else:
        scope = getattr(service, 'scope', None)
    if type(scope) is not str or not scope.strip():
        raise Denied('memory scope mismatch')
    return scope


def _valid_receipt(receipt, action_id: str, expected_receipt=None, *, expected_sha256: str | None = None) -> bool:
    if receipt is None:
        return False
    operation_id = getattr(receipt, 'operation_id', None)
    item_id = getattr(receipt, 'item_id', None)
    version = getattr(receipt, 'version', None)
    status = getattr(receipt, 'status', None)
    input_sha256 = getattr(receipt, 'input_sha256', None)
    if (operation_id != action_id
            or type(item_id) is not str or not item_id.strip()
            or type(version) is not int or version < 1
            or type(status) is not str
            or type(input_sha256) is not str or _SHA256_HEX.fullmatch(input_sha256) is None):
        return False
    if expected_sha256 is not None and input_sha256 != expected_sha256:
        return False
    if expected_receipt is not None and (
        item_id != expected_receipt.item_id
        or version != expected_receipt.version
        or status != expected_receipt.status
        or input_sha256 != expected_receipt.input_sha256
    ):
        return False
    return True


def _decode_write_receipt(receipt, action_id: str, *, allow_disabled: bool, expected_receipt=None) -> WriteStatus:
    if not _valid_receipt(receipt, action_id, expected_receipt):
        return _unknown('memory_write')
    if receipt.status == 'active':
        return WriteStatus('memory_write', _WRITE_LABEL, 'done')
    if receipt.status == 'candidate':
        return WriteStatus('memory_write', _PROPOSED_LABEL, 'proposed')
    if allow_disabled and receipt.status == 'disabled':
        return WriteStatus('memory_write', _DISABLED_LABEL, 'done')
    return _unknown('memory_write')


def _decode_stop_use_receipt(receipt, action_id: str, *, expected_receipt=None) -> WriteStatus:
    if not _valid_receipt(receipt, action_id, expected_receipt):
        return _unknown('memory_delete')
    if receipt.status == 'withdrawn':
        return WriteStatus('memory_delete', _DELETE_LABEL, 'stopping')
    return _unknown('memory_delete')


def _valid_erasure_steps(online_status, steps, *, has_steps: bool) -> bool:
    if online_status != 'complete' or not has_steps:
        return True
    if type(steps) is not list:
        return False
    return all(type(step) is dict and step.get('state') == 'confirmed' for step in steps)


def _parse_erasure_doc(raw: bytes, action_id: str, expected_doc: dict | None = None, *, require_item_id: bool = False):
    try:
        doc = strict_object(raw)
    except (MemoryInvalidInput, ValueError, TypeError, RecursionError):
        return None
    if type(doc) is not dict:
        return None
    operation_id = doc.get('operation_id')
    item_version = doc.get('item_version')
    scope_epoch = doc.get('scope_epoch')
    if (doc.get('action_id') != action_id
            or type(operation_id) is not str or not operation_id.strip()
            or type(item_version) is not int or item_version < 1
            or type(scope_epoch) is not int or scope_epoch < 0
            or doc.get('stop_use') != 'stopped'):
        return None
    has_item_id = 'item_id' in doc
    item_id = doc.get('item_id')
    if (has_item_id or require_item_id) and (type(item_id) is not str or not item_id.strip()):
        return None
    if expected_doc is not None:
        if (operation_id != expected_doc['operation_id']
                or item_version != expected_doc['item_version']
                or scope_epoch != expected_doc['scope_epoch']):
            return None
        if has_item_id and item_id != expected_doc['item_id']:
            return None
    if not _valid_erasure_steps(doc.get('online_status'), doc.get('steps'), has_steps='steps' in doc):
        return None
    return doc


def _decode_erasure_response(raw: bytes, action_id: str, expected_doc: dict | None = None) -> WriteStatus:
    doc = _parse_erasure_doc(raw, action_id, expected_doc)
    if doc is None:
        return _unknown('memory_delete')
    online_status = doc.get('online_status')
    if online_status == 'complete':
        return WriteStatus('memory_delete', _DELETE_LABEL, 'done')
    if online_status in _STOPPING_CLEANUP_STATUSES:
        return WriteStatus('memory_delete', _DELETE_LABEL, 'stopping')
    return _unknown('memory_delete')


def _prepare_write(payload_text: str, action_id: str):
    """Returns `(mode, raw)` where mode is `'manual'` or `'edit'`; raises `ValueError` on invalid shape."""
    if type(payload_text) is not str:
        raise ValueError('payload text required')
    encoded = payload_text.encode('utf-8')
    if not 0 < len(encoded) <= _MAX_PAYLOAD_BYTES:
        raise ValueError('payload size out of bounds')
    try:
        value = json.loads(encoded.decode('utf-8'), object_pairs_hook=unique_fields)
    except (ValueError, UnicodeError, RecursionError) as error:
        raise ValueError('invalid payload JSON') from error
    if type(value) is not dict:
        raise ValueError('payload object required')
    if value.get('operation') == 'edit':
        if _ACTION_ID_FIELDS & value.keys():
            raise ValueError('server-owned field supplied')
        if value.get('version') != 'MEMORY-MANAGEMENT-EDIT@1':
            raise ValueError('edit version required')
        value['action_id'] = action_id
        raw = compact(value)
        Edit.parse(raw)
        return 'edit', raw
    if _MANUAL_SERVER_FIELDS & value.keys():
        raise ValueError('server-owned field supplied')
    if 'operation' in value or 'version' in value:
        raise ValueError('unsupported write payload')
    value['operation_id'] = action_id
    raw = compact(value)
    parse_manual(raw)
    return 'manual', raw


def _prepare_delete(payload_text: str, action_id: str):
    """Returns `(mode, raw)` where mode is `'erasure'` or `'stop_use'`; raises `ValueError` on invalid shape."""
    if type(payload_text) is not str:
        raise ValueError('payload text required')
    encoded = payload_text.encode('utf-8')
    if not 0 < len(encoded) <= _MAX_PAYLOAD_BYTES:
        raise ValueError('payload size out of bounds')
    try:
        value = json.loads(encoded.decode('utf-8'), object_pairs_hook=unique_fields)
    except (ValueError, UnicodeError, RecursionError) as error:
        raise ValueError('invalid payload JSON') from error
    if type(value) is not dict:
        raise ValueError('payload object required')
    if _ACTION_ID_FIELDS & value.keys():
        raise ValueError('server-owned field supplied')
    version = value.get('version')
    if version == 'MEMORY-ERASURE@1' or 'derived_range' in value:
        value['action_id'] = action_id
        raw = compact(value)
        ErasureCommand.parse(raw)
        return 'erasure', raw
    if version == 'MEMORY-STOP-USE@1' or value.get('operation') == 'withdraw':
        value['action_id'] = action_id
        raw = compact(value)
        StopUse.parse(raw)
        return 'stop_use', raw
    raise ValueError('unsupported delete payload')


@dataclass(frozen=True)
class MemoryWritePort:
    request: TurnRequest
    memory: object = None
    management: object = None
    erasure: object = None

    def __post_init__(self):
        owner = self.request.account
        message_id = self.request.message_id
        if type(owner) is not str or not owner.strip():
            raise Denied('memory scope mismatch')
        if type(message_id) is not str or not message_id.strip():
            raise Denied('memory message_id required')
        for backend, name, prefer_repository in (
            (self.memory, 'memory_write', True),
            (self.management, 'memory_manage', True),
            (self.erasure, 'memory_delete', False),
        ):
            if backend is not None and _scope_of(backend, prefer_repository=prefer_repository) != owner:
                raise Denied(f'{name} scope mismatch')

    def _action_id(self, action: WriteAction) -> str:
        # WriteAction carries no principal. Bind both reads and writes to the original account and message.
        if (action.kind not in _MEMORY_KINDS
                or type(action.target) is not str
                or not action.target.startswith(_TARGET_PREFIX)
                or not action.target[len(_TARGET_PREFIX):].strip()
                or '\0' in action.target
                or len(action.target) > _MAX_ID_LEN
                or action.key != write_action(self.request, action.kind, '', action.target, {}).key):
            raise Denied('not a memory action for this turn')
        prefix = 'mem-write-' if action.kind == 'memory_write' else 'mem-del-'
        return prefix + action.key[:32]

    def existing(self, action: WriteAction) -> WriteStatus | None:
        """None only if the original key is known to have no receipt."""
        return self._read(action.kind, self._action_id(action), missing=None)

    def query(self, action: WriteAction) -> WriteStatus:
        return self._read(action.kind, self._action_id(action), missing=_unknown(action.kind))

    def submit(self, action: WriteAction) -> WriteStatus:
        action_id = self._action_id(action)
        # Only a successful lookup confirming no record permits a first submission.
        existing = self._read(action.kind, action_id, missing=None)
        if existing is not None:
            return existing
        if action.kind == 'memory_write':
            return self._submit_write(action, action_id)
        return self._submit_delete(action, action_id)

    def _submit_write(self, action: WriteAction, action_id: str) -> WriteStatus:
        if self.memory is None and self.management is None:
            return _failed('memory_write', _REASON_UNSUPPORTED_WRITE)
        try:
            mode, raw = _prepare_write(action.payload, action_id)
        except (ValueError, MemoryInvalidInput, UnicodeError, RecursionError):
            return _failed('memory_write', _REASON_FORMAT)
        if mode == 'manual':
            if self.memory is None:
                return _failed('memory_write', _REASON_UNSUPPORTED_WRITE)
            writer = self.memory.save_manual
        else:
            if self.management is None:
                return _failed('memory_write', _REASON_UNSUPPORTED_EDIT)
            writer = self.management.apply
        try:
            receipt = writer(raw)
        except Exception as error:
            return self._handle_write_error('memory_write', action_id, error)
        if not _valid_receipt(receipt, action_id, expected_sha256=hashlib.sha256(raw).hexdigest()):
            return _unknown('memory_write')
        return self._read('memory_write', action_id, expected_receipt=receipt)

    def _submit_delete(self, action: WriteAction, action_id: str) -> WriteStatus:
        if self.erasure is None and self.management is None:
            return _failed('memory_delete', _REASON_UNSUPPORTED_DELETE)
        try:
            mode, raw = _prepare_delete(action.payload, action_id)
        except (ValueError, MemoryInvalidInput, UnicodeError, RecursionError):
            return _failed('memory_delete', _REASON_FORMAT)
        if mode == 'erasure':
            if self.erasure is None:
                return _failed('memory_delete', _REASON_UNSUPPORTED_DELETE)
            try:
                response = self.erasure.delete(raw)
            except Exception as error:
                return self._handle_write_error('memory_delete', action_id, error)
            doc = _parse_erasure_doc(response, action_id, require_item_id=True)
            if doc is None:
                return _unknown('memory_delete')
            return self._read('memory_delete', action_id, expected_erasure=doc)
        if self.management is None:
            return _failed('memory_delete', _REASON_UNSUPPORTED_DELETE)
        try:
            receipt = self.management.apply(raw)
        except Exception as error:
            return self._handle_write_error('memory_delete', action_id, error)
        if not _valid_receipt(receipt, action_id, expected_sha256=hashlib.sha256(raw).hexdigest()):
            return _unknown('memory_delete')
        return self._read('memory_delete', action_id, expected_receipt=receipt)

    def _handle_write_error(self, kind: str, action_id: str, error: Exception) -> WriteStatus:
        if _uncertain(error):
            return _unknown(kind)
        if isinstance(error, NotApplied):
            return self._handle_not_applied(kind, action_id, error)
        if isinstance(error, _CONFLICT_ERRORS):
            fallback = _unknown(kind) if _is_id_conflict(error) else _failed(kind, _REASON_CONFLICT)
            return self._read(kind, action_id, missing=fallback)
        if isinstance(error, _INVALID_ERRORS):
            return self._read(kind, action_id, missing=_failed(kind, _REASON_FORMAT))
        if isinstance(error, _UNAVAILABLE_ERRORS):
            return self._read(kind, action_id, missing=_failed(kind, _REASON_UNAVAILABLE))
        raise error

    def _handle_not_applied(self, kind: str, action_id: str, error: NotApplied) -> WriteStatus:
        cause = error.cause
        if _uncertain(cause):
            return _unknown(kind)
        if isinstance(cause, _CONFLICT_ERRORS):
            fallback = _unknown(kind) if _is_id_conflict(cause) else _failed(kind, _REASON_CONFLICT)
            return self._read(kind, action_id, missing=fallback)
        if isinstance(cause, _INVALID_ERRORS):
            return self._read(kind, action_id, missing=_failed(kind, _REASON_FORMAT))
        if isinstance(cause, _UNAVAILABLE_ERRORS):
            return self._read(kind, action_id, missing=_failed(kind, _REASON_UNAVAILABLE))
        raise cause

    def _read(self, kind: str, action_id: str, expected_receipt=None, expected_erasure: dict | None = None,
              *, missing=_UNSET) -> WriteStatus | None:
        fallback = _unknown(kind) if missing is _UNSET else missing
        if kind == 'memory_write':
            if self.memory is not None:
                try:
                    found = self.memory.query(action_id)
                except Exception as error:
                    if _uncertain(error) or isinstance(error, _UNAVAILABLE_ERRORS):
                        return _unknown(kind)
                    raise
                if found is not None:
                    return _decode_write_receipt(found, action_id, allow_disabled=False,
                                                 expected_receipt=expected_receipt)
            if self.management is not None:
                try:
                    found = self.management.query(action_id)
                except Exception as error:
                    if _uncertain(error) or isinstance(error, _UNAVAILABLE_ERRORS):
                        return _unknown(kind)
                    raise
                if found is not None:
                    return _decode_write_receipt(found, action_id, allow_disabled=True,
                                                 expected_receipt=expected_receipt)
            return fallback
        if self.erasure is not None:
            try:
                found = self.erasure.progress(action_id)
            except Exception as error:
                if _uncertain(error) or isinstance(error, _UNAVAILABLE_ERRORS):
                    return _unknown(kind)
                raise
            if found is not None:
                return _decode_erasure_response(found, action_id, expected_doc=expected_erasure)
        if self.management is not None:
            try:
                found = self.management.query(action_id)
            except Exception as error:
                if _uncertain(error) or isinstance(error, _UNAVAILABLE_ERRORS):
                    return _unknown(kind)
                raise
            if found is not None:
                return _decode_stop_use_receipt(found, action_id, expected_receipt=expected_receipt)
        return fallback
