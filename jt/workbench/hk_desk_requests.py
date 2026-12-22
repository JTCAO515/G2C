"""Internal 103 requests. The workbench only appends to its own audit, under Store.locked()."""

from dataclasses import dataclass
from hashlib import sha256
from uuid import uuid4

from fastapi import HTTPException

from . import hk_desk
from .hk_desk import RESULTS, VARIANTS, Snapshot
from .server_switch_review import TARGETS
from .store import AuditAction, AuditEvent, AuditResult, CaseAuditDetail, Store

REASONS = {"trial": "内部验证", "restore": "恢复展示"}
PREVIEW = ("key", "target", "reason", "sequence", "csrf")
SUBMIT = ("request_id", "preview_sha256", "csrf")
CHECKPOINT = "hk103:snapshot"


@dataclass(frozen=True)
class Change:
    key: str
    before: str
    target: str
    reason: str

    @property
    def step(self) -> str:
        return f"hk103:{self.key}:{self.before}:{self.target}:{self.reason}"

    def digest(self, status: Snapshot, identifier: str) -> str:
        # Bind the exact preview to the current controller bytes, including dependencies.
        return sha256(f"{identifier}\n{self.step}\n{status.digest}".encode()).hexdigest()


@dataclass(frozen=True)
class RequestRecord:
    identifier: str
    actor: str
    timestamp: float
    sequence: int
    digest: str
    change: Change

    def event(self, action: str) -> AuditEvent:
        return AuditEvent(self.timestamp, AuditAction.DECIDE, self.actor, self.identifier,
                          case_detail=CaseAuditDetail(action, self.change.step, self.sequence, self.digest))

    def outcome(self, status: Snapshot | None) -> tuple[str, bool]:
        """A terminal decision can release the target only after independent reconciliation."""
        if status is None or self.identifier not in status.requests:
            return "已申请 · 未读到总控回执", False
        digest, result = status.requests[self.identifier]
        if digest != self.digest or status.sequence <= self.sequence or status.observed_at < int(self.timestamp):
            return "回执与原申请不匹配", False
        if result not in ("applied", "rolled_back"):
            return RESULTS[result], result in ("rejected", "cancelled")
        expected = self.change.target if result == "applied" else self.change.before
        if self.change.key == "content":
            readback = status.content
            matched = ((readback.state == "published" and readback.variant == expected)
                       or (readback.state == "bundled" and expected == "bundled"))
        else:
            reading = status.switches.get(self.change.key)
            matched = reading is not None and reading.effective == expected
        if not matched:
            return RESULTS[result] + " · 实读未匹配", False
        return ("执行后实读一致" if result == "applied" else "回退后实读一致"), True


def _records(events: tuple[AuditEvent, ...], action: str) -> list[RequestRecord]:
    rows = []
    for event in events:
        detail = event.case_detail
        if (event.action != AuditAction.DECIDE or event.result != AuditResult.SUCCESS or not detail
                or detail.action != action or not detail.step_id or not detail.step_id.startswith("hk103:")
                or detail.step_id == CHECKPOINT):
            continue
        _, key, before, target, reason = detail.step_id.split(":")
        valid = ((key in TARGETS and (before, target) in (("on", "off"), ("off", "on")))
                 or (key == "content" and (before, target) in (("bundled", "A"), ("A", "B"), ("B", "C"))))
        if (not valid or reason not in REASONS or not event.actor or not event.case_id or not detail.revision
                or not detail.reason or not hk_desk.HEX.fullmatch(detail.reason)):
            raise ValueError("invalid release audit record")
        rows.append(RequestRecord(event.case_id, event.actor, event.timestamp, detail.revision, detail.reason,
                                  Change(key, before, target, reason)))
    return rows


@dataclass(frozen=True)
class Desk:
    status: Snapshot | None
    problem: str
    requests: list[RequestRecord]

    @classmethod
    def read(cls, store: Store, now: float, actor: str) -> "Desk":
        events = store.audit_events()
        try:
            requests = _records(events, "advance")
        except ValueError:
            return cls(None, "申请记录异常，等待总控核对", [])
        try:
            current = hk_desk.read_status(now)
        except hk_desk.Expired:
            return cls(None, "回执已过期", requests)
        except FileNotFoundError:
            return cls(None, "尚未读取回执", requests)
        except (OSError, ValueError):
            return cls(None, "回执不可用或未通过校验", requests)
        # Persist the high-water mark even when the view is served by a different worker.
        seen = next((event for event in reversed(events) if event.case_detail and
                     event.case_detail.step_id == CHECKPOINT), None)
        if seen:
            last = seen.case_detail
            if (now < seen.timestamp or current.sequence < last.revision
                    or (current.sequence == last.revision and last.reason != current.digest)):
                return cls(None, "回执版本回退或冲突", requests)
        if not seen or current.sequence > seen.case_detail.revision:
            detail = CaseAuditDetail("claim", CHECKPOINT, current.sequence, current.digest)
            store.append_audit(AuditEvent(now, AuditAction.DECIDE, actor, str(uuid4()), case_detail=detail))
        return cls(current, "", requests)

    def option(self, key: str) -> tuple[str, str] | None:
        status = self.status
        if not status:
            return None
        last = next((row for row in reversed(self.requests) if row.change.key == key), None)
        if last and not last.outcome(status)[1]:
            return None
        if key == "content":
            content = status.content
            if content.state not in ("bundled", "published") or content.revision >= len(VARIANTS):
                return None
            return content.variant or "bundled", VARIANTS[content.revision]
        if key not in TARGETS or key not in status.switches:
            return None
        before = status.switches[key].effective
        if before not in ("on", "off"):
            return None
        if key == "CJ_LIO_NO_TRAILING_QUESTION" and before == "off":
            template = status.switches.get("CJ_LIO_PROMPT_TEMPLATE")
            if not template or template.effective != "on":
                return None
        return before, "off" if before == "on" else "on"

    def preview(self, store: Store, actor: str, now: float, fields: dict[str, str]) -> RequestRecord:
        key, reason = fields["key"], fields["reason"]
        if (key not in TARGETS | {"content"} or reason not in REASONS or
                fields["target"] not in (VARIANTS if key == "content" else ("on", "off"))):
            raise HTTPException(400, "仅接受登记的申请。")
        option = self.option(key)
        if (not self.status or fields["sequence"] != str(self.status.sequence) or not option
                or option[1] != fields["target"]):
            raise HTTPException(409, "回执或申请状态已变化，请刷新。")
        identifier = str(uuid4())
        change = Change(key, *option, reason)
        draft = RequestRecord(identifier, actor, now, self.status.sequence,
                              change.digest(self.status, identifier), change)
        store.append_audit(draft.event("claim"))
        return draft

    def submit(self, store: Store, actor: str, now: float, fields: dict[str, str]) -> str:
        identifier, digest = fields["request_id"], fields["preview_sha256"]
        for row in reversed(self.requests):
            if row.identifier == identifier and row.actor == actor and row.digest == digest:
                return identifier  # Retry after a lost response: read the same case.
        events = store.audit_events()
        drafts = _records(events, "claim")
        draft = next((row for row in reversed(drafts) if row.actor == actor), None)
        if (not draft or not self.status or draft.identifier != identifier or draft.digest != digest
                or not 0 <= now - draft.timestamp < 300 or self.status.sequence != draft.sequence
                or draft.change.digest(self.status, identifier) != digest
                or self.option(draft.change.key) != (draft.change.before, draft.change.target)):
            raise HTTPException(409, "预览已失效或已有未完成申请，请核对原单。")
        store.append_audit(RequestRecord(identifier, actor, now, draft.sequence, digest, draft.change).event("advance"))
        return identifier
