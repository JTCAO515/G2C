"""Local manual review inbox. No credentials, transport, or execution capability."""

from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from enum import StrEnum
from math import isfinite
from threading import Lock
from uuid import UUID, uuid4

from fastapi import HTTPException

from .auth import AccessDenied
from .security import token_digest
from .store import AuditAction, AuditEvent, AuditResult, MemoryStore, OperationsAuditDetail, Role, Session, Store


# The operator can only request a change to these presentation choices.
TARGETS = frozenset({"CJ_LIO_NO_TRAILING_QUESTION", "CJ_LIO_ARRIVAL_BUTTON"})
REASONS = {"trial": "核准范围内试验", "restore": "恢复先前表现", "incident": "处理显示异常"}
PREVIEW_FIELDS = ("key", "environment", "revision", "target", "reason", "csrf")
SUBMIT_FIELDS = ("preview", "csrf")
DECISION_FIELDS = ("key", "request_id", "revision", "action", "csrf")


class State(StrEnum):
    UNKNOWN = "未知"
    ON = "已开启"
    OFF = "已关闭"
    PARTIAL = "部分生效"
    UNSUPPORTED = "版本不支持"
    FAILED = "失败"
    ROLLED_BACK = "已回退"


@dataclass(frozen=True)
class Receipt:
    """Only an upstream, verified business readback may report ON or OFF."""

    key: str
    environment: str
    revision: int
    observed: float
    expires: float
    state: State

    def __post_init__(self):
        if (self.environment != "HK Beta" or self.key not in TARGETS or not isinstance(self.state, State)
                or type(self.revision) is not int or not 0 < self.revision < 2**63
                or not 0 < self.observed < self.expires or not isfinite(self.expires)
                or self.expires >= 253402300799):
            raise ValueError("invalid switch receipt")

    def current(self, now: float) -> State:
        return self.state if self.observed <= now < self.expires else State.UNKNOWN

    def evidence(self, now: float) -> str:
        if self.observed > now:
            return "回执时间异常"
        when = datetime.fromtimestamp(self.observed, UTC).strftime("%Y-%m-%d %H:%M UTC")
        expired = " · 已过期" if self.expires <= now else ""
        return f"合成回执 v{self.revision} · {when}{expired}"


class Decision(StrEnum):
    PENDING = "待人工核准"
    APPROVED = "已获人工核准"
    REJECTED = "已驳回"
    CANCELLED = "已撤销"


DECISIONS = {"approve": Decision.APPROVED, "reject": Decision.REJECTED, "cancel": Decision.CANCELLED}


def active_admin(store: Store, name: str) -> bool:
    account = store.account(name)
    return account is not None and account.enabled and account.role == Role.ADMIN


def four_eyes_admin(store: Store, author: str, reviewer: str) -> bool:
    """Shared OW3 four-eyes predicate: distinct active admins (`author != reviewer`)."""
    return bool(author) and bool(reviewer) and author != reviewer and active_admin(store, reviewer)


@dataclass(frozen=True)
class Application:
    identifier: UUID
    actor: str
    before: Receipt
    target: State
    reason: str
    timestamp: float
    decision: Decision = Decision.PENDING
    decided_by: str | None = None


class ReviewInbox:
    """Explicit local integration only. The host supplies grants and redacted receipts.

    Staff operations hold the workbench store lock before this inbox lock.
    The grant predicate must only read local policy, never reenter either store.
    """

    def __init__(self, allowed: Callable[[str, str], bool]):
        self._allowed = allowed
        self._lock = Lock()
        self._receipts: dict[str, Receipt] = {}
        self._drafts: dict[str, tuple[bytes, Application]] = {}
        self._latest: dict[str, Application] = {}
        self._history: list[Application] = []

    def record(self, receipt: Receipt) -> None:
        with self._lock:
            old = self._receipts.get(receipt.key)
            if old == receipt:
                return
            if old and (receipt.revision <= old.revision or receipt.observed < old.observed):
                raise ValueError("conflicting or older switch receipt")
            self._receipts[receipt.key] = receipt

    def approvable(self, item: Application, current: Receipt, now: float, store: Store) -> bool:
        return (item.before == current and item.timestamp <= now and current.current(now) in (State.ON, State.OFF)
                and active_admin(store, item.actor) and self.allowed(item.actor, item.before.key))

    def decide(self, session: Session, actors: tuple[str, str], fields: dict[str, str],
               now: float, store: MemoryStore) -> None:
        """Called with the staff store locked, after role, origin and CSRF checks."""
        editor, reviewer = actors
        action = fields["action"]
        result = DECISIONS.get(action)
        if result is None:
            raise HTTPException(400, "未知审批动作。")
        actor = session.username
        with self._lock:
            item = self._latest.get(fields["key"])
            try:
                expected = editor if result == Decision.CANCELLED else reviewer
                if actor != expected or editor == reviewer or not active_admin(store, actor):
                    raise AccessDenied
                if (not item or item.actor != editor or str(item.identifier) != fields["request_id"]
                        or str(item.before.revision) != fields["revision"] or item.decision != Decision.PENDING
                        or not isfinite(now) or now < item.timestamp):
                    raise HTTPException(409, "申请已变化，请刷新待办。")
                if result == Decision.APPROVED and not self.approvable(item, self._receipts[item.before.key], now, store):
                    raise HTTPException(409, "原授权或回执已失效，请驳回或撤销后重新申请。")
            except (AccessDenied, HTTPException):
                store.append_audit(AuditEvent(now, AuditAction.DECIDE, actor, result=AuditResult.DENIED,
                                              operations_detail=OperationsAuditDetail("switch_" + action, "denied")))
                raise
            updated = replace(item, decision=result, decided_by=actor, timestamp=now)
            store.append_audit(AuditEvent(now, AuditAction.DECIDE, actor,
                                          operations_detail=OperationsAuditDetail("switch_" + action, item.identifier.hex)))
            self._history.append(updated)
            self._latest[item.before.key] = updated

    def snapshot(self) -> tuple[dict[str, Receipt], dict[str, Application]]:
        with self._lock:
            return self._receipts.copy(), self._latest.copy()

    def history(self) -> tuple[Application, ...]:
        with self._lock:
            return tuple(self._history)

    def allowed(self, actor: str, key: str) -> bool:
        return key in TARGETS and self._allowed(actor, key) is True

    @staticmethod
    def waiting(previous: Application | None, receipt: Receipt) -> bool:
        return previous is not None and (
            previous.decision == Decision.PENDING or
            (previous.decision == Decision.APPROVED and receipt.observed <= previous.timestamp)
        )

    def _validate(self, actor: str, key: str, revision: str, now: float) -> Receipt:
        if not self.allowed(actor, key):
            raise AccessDenied
        before = self._receipts.get(key)
        if (not before or revision != str(before.revision) or before.current(now) not in (State.OFF, State.ON)
                or self.waiting(self._latest.get(key), before)):
            raise HTTPException(409, "证据已更新、不可用或已有申请，请刷新详情。")
        return before

    def preview(self, session: Session, fields: dict[str, str], now: float) -> Application:
        with self._lock:
            before = self._validate(session.username, fields["key"], fields["revision"], now)
            if fields["environment"] != before.environment:
                raise AccessDenied
            target = State.OFF if before.state is State.ON else State.ON
            if fields["target"] != target or fields["reason"] not in REASONS:
                raise HTTPException(400, "请选择已登记的操作与理由。")
            draft = Application(uuid4(), session.username, before, target, REASONS[fields["reason"]], now)
            # One current preview per staff account. A new one invalidates older tabs.
            self._drafts[session.username] = (token_digest(session.csrf), draft)
            return draft

    def submit(self, session: Session, preview: str, now: float, store: MemoryStore) -> Application:
        with self._lock:
            saved = self._drafts.get(session.username)
            if not saved or saved[0] != token_digest(session.csrf):
                raise HTTPException(409, "请使用当前会话重新预览。")
            draft = saved[1]
            if str(draft.identifier) != preview or not 0 <= now - draft.timestamp < 300:
                raise HTTPException(409, "预览已失效，请重新预览。")
            before = draft.before
            self._validate(session.username, before.key, str(before.revision), now)
            submitted = replace(draft, timestamp=now)
            store.append_audit(AuditEvent(now, AuditAction.DECIDE, session.username,
                                          operations_detail=OperationsAuditDetail("switch_submit", draft.identifier.hex)))
            self._history.append(submitted)
            self._latest[before.key] = submitted
            del self._drafts[session.username]
            return submitted
