"""Single-process, synthetic-only publisher. No production stores, control endpoints or persistent keys."""
from collections.abc import Callable
from dataclasses import dataclass, replace
from hashlib import sha256
import json
from uuid import uuid4

from cj_strict_json import compact
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from fastapi import FastAPI, Request, Response

from .auth import AccessDenied, Auth
from .content_release_protocol import (
    BUILD, CITY, MAX_REVISION, ContentError, beijing_hotels, beijing_tile, build_payload,
    envelope, integer, require, validate,
)
from .store import AuditAction, AuditEvent, AuditResult, MemoryStore, OperationsAuditDetail, Role

__all__ = ["ContentRelease", "ContentError", "Conflict", "create_public_app", "build_payload", "beijing_tile"]
REVIEW_SECONDS = 900
OBSERVATION_SECONDS = 300


class Conflict(ContentError):
    """Refresh the original request; do not retry the operation with a new identity."""


@dataclass(frozen=True)
class _Request:
    request_id: str
    author: str
    expected_revision: int
    baseline_state: str
    digest: str
    raw: bytes
    png: bytes | None
    created_at: int
    reason: str
    rollback_of: int | None
    valid_before: int
    state: str = "draft"
    reviewer: str | None = None
    published_at: int | None = None
    signed: bytes | None = None
    observed: str = "unknown"
    observed_at: int | None = None

    @property
    def revision(self):
        return self.expected_revision + 1


class ContentRelease:
    """One local release series per test installation. The memory store lock also protects the release pointer."""

    def __init__(self, auth: Auth, *, allowed: Callable[[str, str], bool] = lambda user, action: False,
                 observer_key: Ed25519PublicKey | None = None):
        if type(auth.store) is not MemoryStore:
            raise AccessDenied
        self._auth = auth
        self._allowed = allowed
        self._observer = observer_key
        self._signer = Ed25519PrivateKey.generate()
        self._ids = beijing_hotels()
        self._requests: dict[str, _Request] = {}
        self._published: dict[int, str] = {}
        self._last_time = 0

    @property
    def public_key(self) -> bytes:
        return self._signer.public_key().public_bytes_raw()

    def _now(self):
        now = int(self._auth.clock())
        if now < self._last_time:
            raise Conflict("clock_regressed")
        self._last_time = now
        return now

    def _audit(self, actor, action, ref, *, denied=False):
        self._auth.store.append_audit(AuditEvent(
            self._auth.clock(), AuditAction.VIEW if action == "preview" else AuditAction.DECIDE,
            actor, result=AuditResult.DENIED if denied else AuditResult.SUCCESS,
            operations_detail=OperationsAuditDetail("content_" + action, ref)))

    def _require_grant(self, user, action):
        account = self._auth.store.account(user)
        if (not account or not account.enabled or account.role != Role.ADMIN
                or action and self._allowed(user, action) is not True):
            raise AccessDenied

    def _actor(self, token, action="", csrf=None):
        if action and type(csrf) is not str:
            raise AccessDenied
        session = self._auth.require_session(token, role=Role.ADMIN, csrf=csrf, touch=False)
        try:
            self._require_grant(session.username, action)
        except AccessDenied:
            self._audit(session.username, action or "view", "denied", denied=True)
            raise
        return session.username

    def _get(self, request_id):
        if type(request_id) is not str or request_id not in self._requests:
            raise Conflict("unknown_request")
        return self._requests[request_id]

    def _version(self, revision):
        return self._get(self._published[revision]) if revision else None

    def _baseline(self, expected, now):
        if not integer(expected, 0, MAX_REVISION - 1) or expected != len(self._published):
            raise Conflict("revision_changed")
        prior = self._version(expected)
        if prior and prior.state == "published" and now >= prior.valid_before:
            return "expired"
        return prior.state if prior else "bundled"

    def _available(self, row, now):
        return (row.state == "published" and row.revision == len(self._published)
                and now < row.valid_before)

    def _view(self, row, now):
        prior = self._version(row.expected_revision)
        available = self._available(row, now)
        fresh = available and row.observed_at is not None and now - row.observed_at < OBSERVATION_SECONDS
        payload = json.loads(row.raw)
        before = json.loads(prior.raw) if prior else None
        baseline = before or {"metro_tile": None, "hotels": [], "stay_order": []}
        changes = [field for field in ("metro_tile", "hotels", "stay_order") if baseline[field] != payload[field]]
        return dict(request_id=row.request_id, author=row.author, reviewer=row.reviewer,
                    digest=row.digest, state=row.state, reason=row.reason, rollback_of=row.rollback_of,
                    expected_revision=row.expected_revision, revision=row.revision,
                    created_at=row.created_at, review_until=row.created_at + REVIEW_SECONDS,
                    published_at=row.published_at, payload=payload, before=before, changes=changes,
                    baseline_state=row.baseline_state, valid_before=row.valid_before,
                    available=available, device=row.observed if fresh else "unknown",
                    observed_at=row.observed_at, evidence="local_synthetic")

    def catalog(self, token):
        with self._auth.store.locked():
            self._actor(token)
            return dict(city=CITY, hotel_ids=list(self._ids), revision=len(self._published),
                        environment="local", channel="internal", build=BUILD)

    def history(self, token):
        with self._auth.store.locked():
            self._actor(token)
            now = self._now()
            return [self._view(row, now) for row in reversed(self._requests.values())]

    def status(self, token, request_id):
        with self._auth.store.locked():
            self._actor(token)
            return self._view(self._get(request_id), self._now())

    def preview(self, token, request_id):
        with self._auth.store.locked():
            actor = self._actor(token)
            row = self._get(request_id)
            result = self._view(row, self._now())
            self._audit(actor, "preview", row.request_id)
            return result

    def preview_tile(self, token, request_id) -> bytes | None:
        """Only for an authenticated, no-store preview. Never expose drafts on the public origin."""
        with self._auth.store.locked():
            actor = self._actor(token)
            row = self._get(request_id)
            if row.state in ("withdrawn", "cancelled") or self._now() >= row.valid_before:
                raise Conflict("preview_unavailable")
            self._audit(actor, "preview", request_id)
            return row.png

    def _save(self, row, actor, action, now):
        # Never advance the pointer if audit fails. No submitted text or key material in audit.
        ref = f"{row.request_id} {row.expected_revision}->{row.revision} {row.reason} {row.digest}"
        self._audit(actor, action, ref)
        self._requests[row.request_id] = row
        if row.state == "published":
            self._published[row.revision] = row.request_id
        return self._view(row, now)

    def _draft(self, actor, expected, raw, png, reason, target, now):
        baseline = self._baseline(expected, now)
        data = validate(raw, png, self._ids, now)
        if data["revision"] != expected + 1:
            raise Conflict("next_revision_required")
        valid_before = min([data["expires_at"], *(hotel["valid_until"] for hotel in data["hotels"])])
        row = _Request(uuid4().hex, actor, expected, baseline, sha256(raw).hexdigest(), raw, png, now,
                       reason, target, valid_before)
        return self._save(row, actor, "draft", now)

    def draft(self, token, csrf, *, expected_revision, payload: bytes, png: bytes | None = None, reason="update"):
        with self._auth.store.locked():
            actor = self._actor(token, "draft", csrf)
            require(reason in ("update", "correction"), "reason")
            return self._draft(actor, expected_revision, payload, png, reason, None, self._now())

    def rollback(self, token, csrf, *, expected_revision, target_revision):
        """Reissue a still-valid, previously approved snapshot, or explicitly restore bundled content."""
        with self._auth.store.locked():
            actor = self._actor(token, "draft", csrf)
            now = self._now()
            self._baseline(expected_revision, now)
            require(integer(target_revision, 0, expected_revision - 1), "rollback_revision")
            prior = self._version(target_revision)
            rollout = json.loads(self._version(expected_revision).raw)["rollout_bps"]
            png = None
            if prior:
                if prior.state != "published":
                    raise Conflict("withdrawn_version")
                old = validate(prior.raw, prior.png, self._ids, now)
                if old["rollout_bps"] < rollout:
                    raise Conflict("wider_audience")
                png = prior.png
                expires, hotels, order = old["expires_at"], old["hotels"], old["stay_order"]
            else:
                expires, hotels, order = now + 86400, [], []
            raw = build_payload(revision=expected_revision + 1, issued_at=now, expires_at=expires,
                                rollout_bps=rollout, hotels=hotels, stay_order=order, png=png)
            return self._draft(actor, expected_revision, raw, png, "rollback", target_revision, now)

    def _decision(self, token, csrf, request_id, digest, action):
        with self._auth.store.locked():
            actor = self._actor(token, "draft" if action == "cancel" else action, csrf)
            row = self._get(request_id)
            now = self._now()
            try:
                if digest != row.digest:
                    raise Conflict("review_changed")
                if action == "cancel":
                    if actor != row.author:
                        raise AccessDenied
                    if row.state not in ("draft", "approved"):
                        raise Conflict("not_pending")
                    changed = replace(row, state="cancelled")
                elif action == "withdraw":
                    if row.state != "published" or row.revision != len(self._published):
                        raise Conflict("not_current")
                    changed = replace(row, state="withdrawn")
                else:
                    if self._baseline(row.expected_revision, now) != row.baseline_state:
                        raise Conflict("baseline_changed")
                    if now >= row.created_at + REVIEW_SECONDS:
                        raise Conflict("review_expired")
                    if now >= row.valid_before:
                        raise Conflict("content_expired")
                    self._require_grant(row.author, "draft")
                    if action == "approve":
                        if actor == row.author:
                            raise AccessDenied
                        if row.state != "draft":
                            raise Conflict("not_draft")
                        changed = replace(row, state="approved", reviewer=actor)
                    else:
                        if row.state != "approved":
                            raise Conflict("not_approved")
                        if actor == row.reviewer:
                            raise AccessDenied
                        self._require_grant(row.reviewer, "approve")
                        signed = envelope(row.raw, self._signer.sign(row.raw))
                        changed = replace(row, state="published", published_at=now, signed=signed)
            except (Conflict, AccessDenied):
                self._audit(actor, action, row.request_id, denied=True)
                raise
            return self._save(changed, actor, action, now)

    def approve(self, token, csrf, request_id, *, digest):
        return self._decision(token, csrf, request_id, digest, "approve")

    def publish(self, token, csrf, request_id, *, digest):
        return self._decision(token, csrf, request_id, digest, "publish")

    def cancel(self, token, csrf, request_id, *, digest):
        return self._decision(token, csrf, request_id, digest, "cancel")

    def withdraw(self, token, csrf, request_id, *, digest):
        return self._decision(token, csrf, request_id, digest, "withdraw")

    def observe(self, request_id, *, phase, at, signature: bytes):
        """Offline test harness only. A single trusted observer, no device/account identifiers."""
        with self._auth.store.locked():
            row = self._get(request_id)
            now = self._now()
            if self._observer is None or type(signature) is not bytes or len(signature) != 64:
                raise AccessDenied
            if (not self._available(row, now) or not integer(at, row.published_at, now)
                    or now - at >= OBSERVATION_SECONDS or row.observed_at is not None and at < row.observed_at):
                raise Conflict("stale_evidence")
            if (row.observed, phase) not in (("unknown", "synced"), ("synced", "applied")):
                raise Conflict("observation_order")
            raw = compact(["g2c.content.observation.1", request_id, row.digest, phase, at])
            try:
                self._observer.verify(signature, raw)
            except InvalidSignature:
                raise AccessDenied from None
            self._requests[request_id] = replace(row, observed=phase, observed_at=at)

    def resource(self, path: str) -> bytes | None:
        with self._auth.store.locked():
            row = self._version(len(self._published))
            if row is None or not self._available(row, self._now()):
                return None
            if path == f"/v1/app-content/{CITY}.json":
                return row.signed
            tile = json.loads(row.raw)["metro_tile"]
            if tile and path == f"/v1/app-content/assets/{tile['sha256']}.png":
                return row.png
            return None


def create_public_app(service: ContentRelease) -> FastAPI:
    """Serve on a separate local test origin. No admin, key discovery, redirects or receipt ingress."""
    app = FastAPI(openapi_url=None, docs_url=None, redoc_url=None, redirect_slashes=False)

    @app.get(f"/v1/app-content/{CITY}.json")
    @app.get("/v1/app-content/assets/{digest}.png")
    def get_content(request: Request):
        path = request.url.path
        if request.scope["query_string"] or request.scope["raw_path"] != path.encode():
            return Response(status_code=404)
        try:
            raw = service.resource(path)
        except Conflict:
            return Response(status_code=503, headers={"Cache-Control": "no-store"})
        if raw is None:
            return Response(status_code=404, headers={"Cache-Control": "no-store"})
        kind = "application/json" if path.endswith(".json") else "image/png"
        return Response(raw, media_type=kind, headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})

    return app
