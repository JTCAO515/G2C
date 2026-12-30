"""Workstation-only storage. The interface owns the atomic operation boundary."""

from collections import deque
from contextlib import AbstractContextManager
from dataclasses import dataclass, field
from enum import StrEnum
from threading import RLock
from typing import Protocol

from .security import PasswordHash


class Role(StrEnum):
    ADMIN = "admin"
    OPS = "ops"
    CONTENT = "content"
    SUPPORT = "support"
    AUDITOR = "auditor"
    # Legacy roles retained for backward compatibility with existing accounts and rehearsal tests.
    OPERATOR = "operator"
    REVIEWER = "reviewer"


class AuditAction(StrEnum):
    LOGIN = "login"
    LOGIN_FAILED = "login_failed"
    LOGOUT = "logout"
    ACCOUNT_CREATED = "account_created"
    ACCOUNT_DISABLED = "account_disabled"
    ACCOUNT_UNLOCKED = "account_unlocked"
    ACCOUNT_ENABLED = "account_enabled"
    ACCOUNT_DELETED = "account_deleted"
    PASSWORD_RESET = "password_reset"
    ROLE_CHANGED = "role_changed"
    # Historical rows only: the second factor was removed on 2026-11-27 (#1886).
    TOTP_BOUND = "totp_bound"
    TOTP_REBIND_AUTHORIZED = "totp_rebind_authorized"
    VIEW = "view"
    ANNOTATE = "annotate"
    EXPORT = "export"
    REVEAL = "reveal"
    DECIDE = "decide"
    # Download of an external beta enrollment list (#1883); kept apart from evaluation exports.
    BETA_ROSTER_EXPORT = "beta_roster_export"
    # Formal sign-in user admin (#1883 P2/P3): the target is a pool account number only, never an email.
    SIGNIN_USER_LOOKUP = "signin_user_lookup"
    SIGNIN_SESSIONS_REVOKED = "signin_sessions_revoked"
    SIGNIN_ACCOUNT_SUSPENDED = "signin_account_suspended"
    SIGNIN_ACCOUNT_RESUMED = "signin_account_resumed"
    # Lio's Picks branch verification CMS (OW1 #3565, migration 007).
    PICKS_PROPOSE = "picks_propose"
    PICKS_PUBLISH = "picks_publish"
    PICKS_REVOKE = "picks_revoke"
    PICKS_REJECT = "picks_reject"
    PICKS_CANCEL = "picks_cancel"
    PICKS_TICKET_CREATE = "picks_ticket_create"
    PICKS_TICKET_DISMISS = "picks_ticket_dismiss"
    PICKS_EXPORT = "picks_export"
    # Early Access approval queue (OW2 #3566, migration 008): never contains plaintext email.
    EARLY_ACCESS_ENQUEUE = "early_access_enqueue"
    EARLY_ACCESS_IMPORT = "early_access_import"
    EARLY_ACCESS_APPROVE = "early_access_approve"
    EARLY_ACCESS_REJECT = "early_access_reject"
    EARLY_ACCESS_LOOKUP = "early_access_lookup"
    # Feedback & Lio Lab 2.0 bad-case export + live hot switches / kill switch (OW3 #3567, migration 009).
    FEEDBACK_VIEW = "feedback_view"
    FEEDBACK_EXPORT = "feedback_export"
    SWITCH_REQUEST_CREATE = "switch_request_create"
    SWITCH_REQUEST_APPROVE = "switch_request_approve"
    SWITCH_REQUEST_REJECT = "switch_request_reject"
    SWITCH_REQUEST_CANCEL = "switch_request_cancel"
    SWITCH_APPLY = "switch_apply"
    SWITCH_KILL = "switch_kill"
    # Concierge fulfillment, growth attribution & Apple IAP billing/support (OW4 #3568, migration 010).
    CONCIERGE_VIEW = "concierge_view"
    CONCIERGE_ADVANCE = "concierge_advance"
    CONCIERGE_CLEAR_NOTE = "concierge_clear_note"
    GROWTH_SNAPSHOT_IMPORT = "growth_snapshot_import"
    BILLING_QUERY = "billing_query"
    BILLING_PROMO_CREATE = "billing_promo_create"
    BILLING_PROMO_DISABLE = "billing_promo_disable"
    BILLING_REFUND_CREATE = "billing_refund_create"
    BILLING_REFUND_APPROVE = "billing_refund_approve"
    BILLING_REFUND_REJECT = "billing_refund_reject"
    # jtadmin 3.0 (Refs #2969, migration 011): net margin cockpit, ADR-0018 A/B experiments, KB triage workflow.
    MARGIN_SNAPSHOT_IMPORT = "margin_snapshot_import"
    MARGIN_SCHEDULE_UPDATE = "margin_schedule_update"
    EXPERIMENT_PROPOSE = "experiment_propose"
    EXPERIMENT_GUARD_BLOCKED = "experiment_guard_blocked"
    EXPERIMENT_APPROVE = "experiment_approve"
    EXPERIMENT_REJECT = "experiment_reject"
    EXPERIMENT_CANCEL = "experiment_cancel"
    EXPERIMENT_ACTIVATE = "experiment_activate"
    EXPERIMENT_KILL = "experiment_kill"
    EXPERIMENT_METRICS_IMPORT = "experiment_metrics_import"
    KB_TRIAGE_CREATE = "kb_triage_create"
    KB_TRIAGE_TRANSITION = "kb_triage_transition"


class AuditResult(StrEnum):
    SUCCESS = "success"
    DENIED = "denied"


@dataclass(frozen=True)
class Account:
    username: str
    role: Role
    password: PasswordHash | None = field(default=None, repr=False)
    enabled: bool = True


@dataclass(frozen=True)
class Session:
    username: str
    role: Role
    csrf: str = field(repr=False)
    expires_at: float
    idle_until: float


@dataclass(frozen=True)
class CaseAuditDetail:
    action: str
    step_id: str | None = None
    revision: int | None = None
    reason: str | None = None


@dataclass(frozen=True)
class OperationsAuditDetail:
    action: str
    reference: str


@dataclass(frozen=True)
class AuditEvent:
    timestamp: float
    action: AuditAction
    actor: str | None = None
    case_id: str | None = None
    result: AuditResult = AuditResult.SUCCESS
    staff_target: str | None = None
    signal_reference: str | None = field(default=None, repr=False)
    case_detail: CaseAuditDetail | None = None
    operations_detail: OperationsAuditDetail | None = None
    signin_account: str | None = None
    signin_reason: str | None = None
    picks_ref: str | None = None
    picks_reason: str | None = None
    early_access_ref: str | None = None
    early_access_reason: str | None = None
    feedback_ref: str | None = None
    feedback_reason: str | None = None
    switch_key: str | None = None
    switch_reason: str | None = None
    concierge_ref: str | None = None
    concierge_reason: str | None = None
    growth_ref: str | None = None
    billing_ref: str | None = None
    billing_reason: str | None = None
    margin_ref: str | None = None
    margin_reason: str | None = None
    experiment_ref: str | None = None
    experiment_reason: str | None = None
    kb_triage_ref: str | None = None
    kb_triage_reason: str | None = None


@dataclass(frozen=True)
class Failures:
    count: int = 0
    until: float = 0


class Store(Protocol):
    def locked(self) -> AbstractContextManager: ...
    def account(self, username: str) -> Account | None: ...
    def accounts(self) -> tuple[Account, ...]: ...
    def save_account(self, account: Account) -> None: ...
    def failures(self, username: str, now: float) -> Failures: ...
    def save_failures(self, username: str, failures: Failures) -> None: ...
    def allow_login_attempt(self, now: float, *, window: float, limit: int) -> bool: ...
    def session(self, digest: bytes) -> Session | None: ...
    def save_session(self, digest: bytes, session: Session) -> None: ...
    def revoke_session(self, digest: bytes) -> None: ...
    def prune_sessions(self, now: float) -> None: ...
    def revoke_staff_sessions(self, username: str) -> None: ...
    def append_audit(self, event: AuditEvent) -> None: ...
    def audit_events(self) -> tuple[AuditEvent, ...]: ...


class MemoryStore:
    def __init__(self) -> None:
        self._lock = RLock()
        self._accounts: dict[str, Account] = {}
        self._failures: dict[str, Failures] = {}
        self._attempts: deque[float] = deque()
        self._sessions: dict[bytes, Session] = {}
        self._audit: list[AuditEvent] = []

    def locked(self) -> AbstractContextManager:
        return self._lock

    def account(self, username: str) -> Account | None:
        return self._accounts.get(username)

    def accounts(self) -> tuple[Account, ...]:
        return tuple(self._accounts.values())

    def save_account(self, account: Account) -> None:
        self._accounts[account.username] = account

    def failures(self, username: str, now: float) -> Failures:
        state = self._failures.get(username, Failures())
        return state if now < state.until else Failures()

    def save_failures(self, username: str, failures: Failures) -> None:
        self._failures[username] = failures

    def allow_login_attempt(self, now: float, *, window: float, limit: int) -> bool:
        while self._attempts and self._attempts[0] <= now - window:
            self._attempts.popleft()
        if len(self._attempts) >= limit:
            return False
        self._attempts.append(now)
        return True

    def session(self, digest: bytes) -> Session | None:
        return self._sessions.get(digest)

    def save_session(self, digest: bytes, session: Session) -> None:
        self._sessions[digest] = session

    def revoke_session(self, digest: bytes) -> None:
        self._sessions.pop(digest, None)

    def prune_sessions(self, now: float) -> None:
        for digest, session in tuple(self._sessions.items()):
            if now >= min(session.expires_at, session.idle_until):
                self.revoke_session(digest)

    def revoke_staff_sessions(self, username: str) -> None:
        for digest, session in tuple(self._sessions.items()):
            if session.username == username:
                self.revoke_session(digest)

    def append_audit(self, event: AuditEvent) -> None:
        with self._lock:
            self._audit.append(event)

    def audit_events(self) -> tuple[AuditEvent, ...]:
        with self._lock:
            return tuple(self._audit)
