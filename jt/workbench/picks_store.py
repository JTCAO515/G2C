"""In-process staff curation, fact verification, correction ticket, and dual-review store for Lio's Picks.

Holds NO Ed25519 private keys and performs NO signing; exports strictly validated unsigned
`g2c-picks-overlay.1` bytes for offline signing via `picks_protocol.py`.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from hashlib import sha256
from threading import RLock
from uuid import uuid4

from cj_strict_json import compact

from .auth import AccessDenied, Auth
from .picks_protocol import (
    CATEGORY_FACT_KEYS,
    FACT_KEY_SET,
    FACT_STATUS_SET,
    PILOT_CITIES,
    PicksProtocolError,
    available_cities,
    build_overlay,
    china_today,
    default_review_due_on,
    is_review_expired,
    load_places_catalog,
    parse_iso_day,
    validate_optional_https_url,
    validate_optional_text,
)
from .store import AuditAction, AuditEvent, AuditResult, OperationsAuditDetail, Role


CORE_CATEGORIES: tuple[str, ...] = ("hotel", "food", "attraction")
EXPIRING_SOON_DAYS = 7


class PicksError(ValueError):
    """Fixed validation error code for Picks CMS operations."""


class PicksNotFound(LookupError):
    """Raised when a place_id, request_id, ticket_id, or city overlay does not exist."""


class PicksConflict(PicksError):
    """Raised on stale revision, digest mismatch, or invalid state transition."""


@dataclass(frozen=True)
class FactRecord:
    status: str
    hours: str | None = None
    reason: str | None = None
    verified_on: str | None = None
    review_due_on: str | None = None
    source_url: str | None = None
    # Internal audit metadata — strictly excluded from public `g2c-picks-overlay.1` exports.
    verifier: str | None = None
    reviewer: str | None = None
    correction_ticket_id: str | None = None
    revoked_reason: str | None = None
    updated_at: int | None = None

    def evaluated_status(self, *, as_of: str | None = None) -> str:
        """Mirror LioFactRecord.state(asOf:): missing dates or expired records downgrade to `unknown`."""
        if self.status == "unknown" or not self.verified_on or not self.review_due_on:
            return "unknown"
        today = china_today() if as_of is None else as_of
        if self.review_due_on < self.verified_on:
            return "unknown"
        if self.verified_on > today or self.review_due_on < today:
            return "unknown"
        return self.status

    def is_expired(self, *, as_of: str | None = None) -> bool:
        if not self.verified_on or not self.review_due_on:
            return False
        return is_review_expired(self.review_due_on, as_of=as_of)

    def is_expiring_soon(self, *, as_of: str | None = None, within_days: int = EXPIRING_SOON_DAYS) -> bool:
        if self.status == "unknown" or not self.verified_on or not self.review_due_on:
            return False
        today = parse_iso_day(china_today() if as_of is None else as_of)
        due = parse_iso_day(self.review_due_on)
        return today <= due and (due - today).days <= within_days

    def to_overlay_dict(self) -> dict:
        return {
            "status": self.status,
            "hours": self.hours,
            "reason": self.reason,
            "verified_on": self.verified_on,
            "review_due_on": self.review_due_on,
            "source_url": self.source_url,
            # Deliberately also safe if passed through build_overlay (which strips audit fields).
            "verifier": self.verifier,
            "reviewer": self.reviewer,
            "correction_ticket_id": self.correction_ticket_id,
            "revoked_reason": self.revoked_reason,
        }


@dataclass(frozen=True)
class PlaceState:
    editorial_recommended: bool = False
    editorial_reason: str | None = None
    editorial_author: str | None = None
    editorial_reviewer: str | None = None
    editorial_updated_at: int | None = None
    facts: tuple[tuple[str, FactRecord], ...] = ()

    def fact_map(self) -> dict[str, FactRecord]:
        return dict(self.facts)

    def with_fact(self, fact_key: str, record: FactRecord) -> PlaceState:
        merged = dict(self.facts)
        merged[fact_key] = record
        return replace(self, facts=tuple(sorted(merged.items())))

    def to_overlay_dict(self) -> dict:
        return {
            "editorial_recommended": self.editorial_recommended,
            "editorial_reason": self.editorial_reason,
            "editorial_author": self.editorial_author,
            "editorial_reviewer": self.editorial_reviewer,
            "editorial_updated_at": self.editorial_updated_at,
            "facts": {k: v.to_overlay_dict() for k, v in self.facts},
        }


@dataclass(frozen=True)
class PublishedSnapshot:
    city: str
    revision: int
    generated_on: str
    payload_sha256: str
    overlay_bytes: bytes
    author: str
    reviewer: str
    published_at: int
    kind: str
    place_id: str
    correction_ticket_id: str | None = None


@dataclass(frozen=True)
class ChangeRequest:
    request_id: str
    city: str
    place_id: str
    kind: str  # "editorial" | "fact" | "revoke_fact"
    expected_revision: int
    author: str
    created_at: int
    summary: str
    data: dict
    digest: str
    state: str = "pending"  # "pending" | "approved" | "rejected" | "cancelled"
    reviewer: str | None = None
    reviewed_at: int | None = None
    published_revision: int | None = None
    correction_ticket_id: str | None = None
    revoked_reason: str | None = None
    resolution_note: str | None = None


@dataclass(frozen=True)
class CorrectionTicket:
    ticket_id: str
    city: str
    place_id: str
    fact_key: str
    summary: str
    source_url: str | None
    author: str
    created_at: int
    state: str = "open"  # "open" | "pending_review" | "confirmed" | "dismissed"
    linked_request_id: str | None = None
    reviewer: str | None = None
    resolved_at: int | None = None
    resolved_revision: int | None = None
    resolution_note: str | None = None


@dataclass(frozen=True)
class PicksAuditEntry:
    timestamp: int
    actor: str
    action: str
    city: str
    place_id: str | None
    fact_key: str | None
    revision: int | None
    request_id: str | None
    ticket_id: str | None
    note: str | None


@dataclass(frozen=True)
class PlaceView:
    place_id: str
    city: str
    category: str
    name_zh: str
    name_en: str
    city_revision: int
    state: PlaceState
    fact_keys: tuple[str, ...]
    has_verified: bool
    has_expired: bool
    has_expiring: bool
    pending_count: int


@dataclass(frozen=True)
class CitySummary:
    city: str
    revision: int
    recommended_count: int
    verified_count: int
    expired_count: int
    expiring_count: int
    pending_count: int
    open_ticket_count: int
    latest_sha256: str | None


class _CityState:
    def __init__(self, city: str) -> None:
        self.city = city
        self.revision = 0
        self.entries: dict[str, PlaceState] = {}
        self.history: list[PublishedSnapshot] = []


def _digest_request(
    *,
    city: str,
    place_id: str,
    kind: str,
    expected_revision: int,
    data: dict,
    correction_ticket_id: str | None,
    revoked_reason: str | None,
) -> str:
    body = compact(
        {
            "city": city,
            "place_id": place_id,
            "kind": kind,
            "expected_revision": expected_revision,
            "data": data,
            "correction_ticket_id": correction_ticket_id,
            "revoked_reason": revoked_reason,
        },
        sort_keys=True,
    )
    return sha256(body).hexdigest()


class PicksStore:
    """Thread-safe in-memory curation store indexed strictly by stable `LioPlace.id`."""

    def __init__(self) -> None:
        self._lock = RLock()
        self._catalog = load_places_catalog()
        self._cities: dict[str, _CityState] = {city: _CityState(city) for city in available_cities(self._catalog)}
        self._requests: dict[str, ChangeRequest] = {}
        self._tickets: dict[str, CorrectionTicket] = {}
        self._audit_log: list[PicksAuditEntry] = []

    @property
    def cities(self) -> tuple[str, ...]:
        return tuple(self._cities.keys())

    def place_info(self, place_id: str) -> dict:
        row = self._catalog.get(place_id)
        if row is None:
            raise PicksNotFound("unknown_place")
        return row

    def all_places_options(self) -> tuple[dict, ...]:
        rows = [
            row for row in self._catalog.values()
            if row["category"] in CORE_CATEGORIES
        ]
        rows.sort(key=lambda r: (0 if r["city"] in PILOT_CITIES else 1, r["city"], r["category"], r["id"]))
        return tuple(rows)

    def _require_admin(self, auth: Auth, token: str, *, csrf: str | None = None, action: str = "view") -> str:
        if action != "view" and type(csrf) is not str:
            raise AccessDenied
        session = auth.require_session(token, role=Role.ADMIN, csrf=csrf, touch=False)
        account = auth.store.account(session.username)
        if account is None or not account.enabled or account.role != Role.ADMIN:
            self._append_wb_audit(auth, session.username, action, "denied_inactive_admin", denied=True)
            raise AccessDenied
        return session.username

    def _require_active_account(self, auth: Auth, username: str) -> bool:
        account = auth.store.account(username)
        return account is not None and account.enabled and account.role == Role.ADMIN

    def _append_wb_audit(
        self,
        auth: Auth,
        actor: str,
        action: str,
        ref: str,
        *,
        denied: bool = False,
        is_view: bool = False,
    ) -> None:
        safe_ref = "".join(ch for ch in ref if ch.isascii() and (ch.isalnum() or ch in "_-:/.>"))[:160]
        auth.store.append_audit(
            AuditEvent(
                auth.clock(),
                AuditAction.VIEW if is_view else AuditAction.DECIDE,
                actor,
                result=AuditResult.DENIED if denied else AuditResult.SUCCESS,
                operations_detail=OperationsAuditDetail("picks_" + action, safe_ref),
            )
        )

    def _record_local_audit(
        self,
        now: int,
        actor: str,
        action: str,
        city: str,
        *,
        place_id: str | None = None,
        fact_key: str | None = None,
        revision: int | None = None,
        request_id: str | None = None,
        ticket_id: str | None = None,
        note: str | None = None,
    ) -> None:
        self._audit_log.append(
            PicksAuditEntry(
                timestamp=now,
                actor=actor,
                action=action,
                city=city,
                place_id=place_id,
                fact_key=fact_key,
                revision=revision,
                request_id=request_id,
                ticket_id=ticket_id,
                note=note,
            )
        )

    def _build_place_view(self, place_id: str, as_of: str) -> PlaceView:
        row = self._catalog[place_id]
        city = row["city"]
        city_state = self._cities[city]
        state = city_state.entries.get(place_id, PlaceState())
        fact_keys = CATEGORY_FACT_KEYS.get(row["category"], ())
        facts = state.fact_map()
        has_verified = any(f.evaluated_status(as_of=as_of) != "unknown" for f in facts.values())
        has_expired = any(f.is_expired(as_of=as_of) for f in facts.values())
        has_expiring = any(f.is_expiring_soon(as_of=as_of) for f in facts.values())
        pending_count = sum(1 for r in self._requests.values() if r.place_id == place_id and r.state == "pending")
        return PlaceView(
            place_id=place_id,
            city=city,
            category=row["category"],
            name_zh=row["name_zh"],
            name_en=row["name_en"],
            city_revision=city_state.revision,
            state=state,
            fact_keys=fact_keys,
            has_verified=has_verified,
            has_expired=has_expired,
            has_expiring=has_expiring,
            pending_count=pending_count,
        )

    def city_summaries(self, auth: Auth, token: str, *, cities: tuple[str, ...] | None = None) -> tuple[CitySummary, ...]:
        with auth.store.locked(), self._lock:
            self._require_admin(auth, token)
            as_of = china_today(auth.clock())
            chosen = PILOT_CITIES if cities is None else cities
            summaries = []
            for city in chosen:
                cs = self._cities.get(city)
                if cs is None:
                    continue
                rec = ver = exp = soon = 0
                for pstate in cs.entries.values():
                    if pstate.editorial_recommended:
                        rec += 1
                    facts = pstate.fact_map().values()
                    if any(f.evaluated_status(as_of=as_of) != "unknown" for f in facts):
                        ver += 1
                    if any(f.is_expired(as_of=as_of) for f in facts):
                        exp += 1
                    if any(f.is_expiring_soon(as_of=as_of) for f in facts):
                        soon += 1
                pending = sum(1 for r in self._requests.values() if r.city == city and r.state == "pending")
                open_tickets = sum(
                    1 for t in self._tickets.values() if t.city == city and t.state in ("open", "pending_review")
                )
                latest_sha = cs.history[-1].payload_sha256 if cs.history else None
                summaries.append(
                    CitySummary(
                        city=city,
                        revision=cs.revision,
                        recommended_count=rec,
                        verified_count=ver,
                        expired_count=exp,
                        expiring_count=soon,
                        pending_count=pending,
                        open_ticket_count=open_tickets,
                        latest_sha256=latest_sha,
                    )
                )
            return tuple(summaries)

    def list_places(
        self,
        auth: Auth,
        token: str,
        *,
        city: str = "",
        category: str = "",
        status: str = "",
    ) -> tuple[PlaceView, ...]:
        with auth.store.locked(), self._lock:
            actor = self._require_admin(auth, token)
            as_of = china_today(auth.clock())
            if city == "":
                target_cities = set(PILOT_CITIES)
            elif city == "all":
                target_cities = set(self._cities.keys())
            elif city in self._cities:
                target_cities = {city}
            else:
                raise PicksError("unknown_city")

            if category == "":
                target_categories = set(CORE_CATEGORIES)
            elif category == "all":
                target_categories = {"hotel", "food", "attraction", "shopping", "hub"}
            elif category in {"hotel", "food", "attraction", "shopping", "hub"}:
                target_categories = {category}
            else:
                raise PicksError("invalid_category")

            if status not in {"", "recommended", "verified", "expiring", "expired", "unverified", "pending"}:
                raise PicksError("invalid_status")

            views = []
            for place_id, row in self._catalog.items():
                if row["city"] not in target_cities or row["category"] not in target_categories:
                    continue
                view = self._build_place_view(place_id, as_of)
                if status == "recommended" and not view.state.editorial_recommended:
                    continue
                if status == "verified" and not view.has_verified:
                    continue
                if status == "expiring" and not view.has_expiring:
                    continue
                if status == "expired" and not view.has_expired:
                    continue
                if status == "unverified" and view.has_verified:
                    continue
                if status == "pending" and view.pending_count == 0:
                    continue
                views.append(view)
            views.sort(key=lambda v: (0 if v.city in PILOT_CITIES else 1, v.city, v.category, v.place_id))
            self._append_wb_audit(auth, actor, "list", city or "pilot", is_view=True)
            return tuple(views)

    def get_place_detail(self, auth: Auth, token: str, place_id: str) -> dict:
        with auth.store.locked(), self._lock:
            actor = self._require_admin(auth, token)
            if place_id not in self._catalog:
                raise PicksNotFound("unknown_place")
            as_of = china_today(auth.clock())
            view = self._build_place_view(place_id, as_of)
            requests = tuple(
                r for r in reversed(self._requests.values()) if r.place_id == place_id
            )
            tickets = tuple(
                t for t in reversed(self._tickets.values()) if t.place_id == place_id
            )
            audits = tuple(
                a for a in reversed(self._audit_log) if a.place_id == place_id
            )
            self._append_wb_audit(auth, actor, "view_place", place_id, is_view=True)
            return {
                "view": view,
                "as_of": as_of,
                "requests": requests,
                "tickets": tickets,
                "audits": audits,
            }

    def list_corrections(self, auth: Auth, token: str) -> dict:
        with auth.store.locked(), self._lock:
            actor = self._require_admin(auth, token)
            as_of = china_today(auth.clock())
            tickets = tuple(reversed(self._tickets.values()))
            pending = tuple(r for r in reversed(self._requests.values()) if r.state == "pending")
            recent_requests = tuple(r for r in reversed(self._requests.values()) if r.state != "pending")[:20]
            revisions = {city: cs.revision for city, cs in self._cities.items()}
            self._append_wb_audit(auth, actor, "view_corrections", "all", is_view=True)
            return {
                "as_of": as_of,
                "tickets": tickets,
                "pending_requests": pending,
                "recent_requests": recent_requests,
                "revisions": revisions,
            }

    def _create_request(
        self,
        auth: Auth,
        actor: str,
        *,
        place_id: str,
        expected_revision: int,
        kind: str,
        summary: str,
        data: dict,
        correction_ticket_id: str | None = None,
        revoked_reason: str | None = None,
    ) -> ChangeRequest:
        row = self._catalog.get(place_id)
        if row is None:
            raise PicksNotFound("unknown_place")
        city = row["city"]
        cs = self._cities[city]
        if type(expected_revision) is not int or expected_revision != cs.revision:
            self._append_wb_audit(auth, actor, f"propose_{kind}", f"{city}:{place_id}:stale", denied=True)
            raise PicksConflict("revision_changed")
        now = int(auth.clock())
        request_id = uuid4().hex
        digest = _digest_request(
            city=city,
            place_id=place_id,
            kind=kind,
            expected_revision=expected_revision,
            data=data,
            correction_ticket_id=correction_ticket_id,
            revoked_reason=revoked_reason,
        )
        req = ChangeRequest(
            request_id=request_id,
            city=city,
            place_id=place_id,
            kind=kind,
            expected_revision=expected_revision,
            author=actor,
            created_at=now,
            summary=summary,
            data=data,
            digest=digest,
            correction_ticket_id=correction_ticket_id,
            revoked_reason=revoked_reason,
        )
        self._append_wb_audit(auth, actor, f"propose_{kind}", f"{city}:{place_id}:{request_id}:{digest[:12]}")
        self._requests[request_id] = req
        self._record_local_audit(
            now,
            actor,
            f"propose_{kind}",
            city,
            place_id=place_id,
            fact_key=data.get("fact_key"),
            revision=expected_revision,
            request_id=request_id,
            ticket_id=correction_ticket_id,
            note=revoked_reason or summary,
        )
        return req

    def propose_editorial(
        self,
        auth: Auth,
        token: str,
        csrf: str,
        *,
        place_id: str,
        expected_revision: int,
        editorial_recommended: bool,
        editorial_reason: str | None,
    ) -> ChangeRequest:
        with auth.store.locked(), self._lock:
            actor = self._require_admin(auth, token, csrf=csrf, action="propose_editorial")
            if type(editorial_recommended) is not bool:
                raise PicksError("invalid_value")
            try:
                reason = validate_optional_text(editorial_reason, strip=True)
            except PicksProtocolError as error:
                raise PicksError(str(error)) from None
            if editorial_recommended and reason is None:
                raise PicksError("editorial_reason_required")
            if not editorial_recommended:
                reason = None
            summary = f"Lio Recommended → {'推荐' if editorial_recommended else '取消推荐'}"
            return self._create_request(
                auth,
                actor,
                place_id=place_id,
                expected_revision=expected_revision,
                kind="editorial",
                summary=summary,
                data={"editorial_recommended": editorial_recommended, "editorial_reason": reason},
            )

    def propose_fact(
        self,
        auth: Auth,
        token: str,
        csrf: str,
        *,
        place_id: str,
        expected_revision: int,
        fact_key: str,
        status: str,
        hours: str | None = None,
        reason: str | None = None,
        verified_on: str | None = None,
        review_due_on: str | None = None,
        source_url: str | None = None,
    ) -> ChangeRequest:
        with auth.store.locked(), self._lock:
            actor = self._require_admin(auth, token, csrf=csrf, action="propose_fact")
            row = self._catalog.get(place_id)
            if row is None:
                raise PicksNotFound("unknown_place")
            allowed_keys = CATEGORY_FACT_KEYS.get(row["category"], ())
            allowed_keys = CATEGORY_FACT_KEYS.get(row["category"], ())
            if fact_key not in FACT_KEY_SET:
                raise PicksError("invalid_fact_key")
            existing = self._cities[row["city"]].entries.get(place_id)
            has_existing = existing is not None and fact_key in existing.fact_map()
            if not has_existing and allowed_keys and fact_key not in allowed_keys:
                raise PicksError("fact_key_category_mismatch")
            if allowed_keys and fact_key not in allowed_keys:
                raise PicksError("fact_key_category_mismatch")
            if not allowed_keys:
                raise PicksError("category_has_no_facts")
            if status not in FACT_STATUS_SET:
                raise PicksError("invalid_value")
            try:
                if status == "unknown":
                    clean_hours = clean_reason = clean_verified = clean_due = clean_url = None
                else:
                    clean_hours = validate_optional_text(hours, strip=True)
                    clean_reason = validate_optional_text(reason, strip=True)
                    if not verified_on or not verified_on.strip():
                        raise PicksError("verified_on_required")
                    clean_verified = parse_iso_day(verified_on.strip()).isoformat()
                    if review_due_on and review_due_on.strip():
                        clean_due = parse_iso_day(review_due_on.strip()).isoformat()
                    else:
                        clean_due = default_review_due_on(clean_verified)
                    if clean_due < clean_verified:
                        raise PicksError("invalid_date_range")
                    clean_url = validate_optional_https_url(source_url, strip=True)
            except PicksProtocolError as error:
                raise PicksError(str(error)) from None
            data = {
                "fact_key": fact_key,
                "status": status,
                "hours": clean_hours,
                "reason": clean_reason,
                "verified_on": clean_verified,
                "review_due_on": clean_due,
                "source_url": clean_url,
            }
            summary = f"{fact_key} → {status}"
            return self._create_request(
                auth,
                actor,
                place_id=place_id,
                expected_revision=expected_revision,
                kind="fact",
                summary=summary,
                data=data,
            )

    def propose_revoke_fact(
        self,
        auth: Auth,
        token: str,
        csrf: str,
        *,
        place_id: str,
        expected_revision: int,
        fact_key: str,
        revoked_reason: str,
        correction_ticket_id: str | None = None,
    ) -> ChangeRequest:
        with auth.store.locked(), self._lock:
            actor = self._require_admin(auth, token, csrf=csrf, action="propose_revoke")
            row = self._catalog.get(place_id)
            if row is None:
                raise PicksNotFound("unknown_place")
            allowed_keys = CATEGORY_FACT_KEYS.get(row["category"], ())
            if fact_key not in FACT_KEY_SET:
                raise PicksError("invalid_fact_key")
            existing = self._cities[row["city"]].entries.get(place_id)
            has_existing = existing is not None and fact_key in existing.fact_map()
            if not has_existing and allowed_keys and fact_key not in allowed_keys:
                raise PicksError("fact_key_category_mismatch")
            try:
                clean_reason = validate_optional_text(revoked_reason, strip=True)
            except PicksProtocolError as error:
                raise PicksError(str(error)) from None
            if clean_reason is None:
                raise PicksError("revoked_reason_required")
            ticket: CorrectionTicket | None = None
            if correction_ticket_id is not None:
                ticket = self._tickets.get(correction_ticket_id)
                if ticket is None:
                    raise PicksNotFound("unknown_ticket")
                if ticket.place_id != place_id or ticket.fact_key != fact_key:
                    raise PicksConflict("ticket_mismatch")
                if ticket.state != "open":
                    raise PicksConflict("ticket_not_open")
            req = self._create_request(
                auth,
                actor,
                place_id=place_id,
                expected_revision=expected_revision,
                kind="revoke_fact",
                summary=f"撤下核实章 {fact_key} → unknown",
                data={"fact_key": fact_key, "status": "unknown"},
                correction_ticket_id=correction_ticket_id,
                revoked_reason=clean_reason,
            )
            if ticket is not None:
                self._tickets[ticket.ticket_id] = replace(
                    ticket,
                    state="pending_review",
                    linked_request_id=req.request_id,
                )
            return req

    def propose_revoke_ticket(
        self,
        auth: Auth,
        token: str,
        csrf: str,
        *,
        ticket_id: str,
        expected_revision: int,
        revoked_reason: str,
    ) -> ChangeRequest:
        with auth.store.locked(), self._lock:
            actor = self._require_admin(auth, token, csrf=csrf, action="propose_revoke")
            ticket = self._tickets.get(ticket_id)
            if ticket is None:
                raise PicksNotFound("unknown_ticket")
            if ticket.state != "open":
                raise PicksConflict("ticket_not_open")
            try:
                clean_reason = validate_optional_text(revoked_reason, strip=True)
            except PicksProtocolError as error:
                raise PicksError(str(error)) from None
            if clean_reason is None:
                raise PicksError("revoked_reason_required")
            req = self._create_request(
                auth,
                actor,
                place_id=ticket.place_id,
                expected_revision=expected_revision,
                kind="revoke_fact",
                summary=f"撤下核实章 {ticket.fact_key} → unknown",
                data={"fact_key": ticket.fact_key, "status": "unknown"},
                correction_ticket_id=ticket_id,
                revoked_reason=clean_reason,
            )
            self._tickets[ticket.ticket_id] = replace(
                ticket,
                state="pending_review",
                linked_request_id=req.request_id,
            )
            return req

    def create_correction_ticket(
        self,
        auth: Auth,
        token: str,
        csrf: str,
        *,
        place_id: str,
        fact_key: str,
        summary: str,
        source_url: str | None = None,
    ) -> CorrectionTicket:
        with auth.store.locked(), self._lock:
            actor = self._require_admin(auth, token, csrf=csrf, action="create_ticket")
            row = self._catalog.get(place_id)
            if row is None:
                raise PicksNotFound("unknown_place")
            allowed_keys = CATEGORY_FACT_KEYS.get(row["category"], ())
            if fact_key not in FACT_KEY_SET:
                raise PicksError("invalid_fact_key")
            existing = self._cities[row["city"]].entries.get(place_id)
            has_existing = existing is not None and fact_key in existing.fact_map()
            if not has_existing and allowed_keys and fact_key not in allowed_keys:
                raise PicksError("fact_key_category_mismatch")
            allowed_keys = CATEGORY_FACT_KEYS.get(row["category"], ())
            if allowed_keys and fact_key not in allowed_keys:
                raise PicksError("fact_key_category_mismatch")
            try:
                clean_summary = validate_optional_text(summary, strip=True)
                clean_url = validate_optional_https_url(source_url, strip=True)
            except PicksProtocolError as error:
                raise PicksError(str(error)) from None
            if clean_summary is None:
                raise PicksError("ticket_summary_required")
            now = int(auth.clock())
            ticket_id = uuid4().hex[:16]
            ticket = CorrectionTicket(
                ticket_id=ticket_id,
                city=row["city"],
                place_id=place_id,
                fact_key=fact_key,
                summary=clean_summary,
                source_url=clean_url,
                author=actor,
                created_at=now,
            )
            self._append_wb_audit(auth, actor, "create_ticket", f"{row['city']}:{place_id}:{ticket_id}")
            self._tickets[ticket_id] = ticket
            self._record_local_audit(
                now,
                actor,
                "create_ticket",
                row["city"],
                place_id=place_id,
                fact_key=fact_key,
                ticket_id=ticket_id,
                note=clean_summary,
            )
            return ticket

    def dismiss_correction_ticket(
        self,
        auth: Auth,
        token: str,
        csrf: str,
        *,
        ticket_id: str,
        note: str,
    ) -> CorrectionTicket:
        with auth.store.locked(), self._lock:
            actor = self._require_admin(auth, token, csrf=csrf, action="dismiss_ticket")
            ticket = self._tickets.get(ticket_id)
            if ticket is None:
                raise PicksNotFound("unknown_ticket")
            if ticket.state != "open":
                raise PicksConflict("ticket_not_open")
            try:
                clean_note = validate_optional_text(note, strip=True)
            except PicksProtocolError as error:
                raise PicksError(str(error)) from None
            if clean_note is None:
                raise PicksError("resolution_note_required")
            now = int(auth.clock())
            updated = replace(
                ticket,
                state="dismissed",
                reviewer=actor,
                resolved_at=now,
                resolution_note=clean_note,
            )
            self._append_wb_audit(auth, actor, "dismiss_ticket", f"{ticket.city}:{ticket.place_id}:{ticket_id}")
            self._tickets[ticket_id] = updated
            self._record_local_audit(
                now,
                actor,
                "dismiss_ticket",
                ticket.city,
                place_id=ticket.place_id,
                fact_key=ticket.fact_key,
                ticket_id=ticket_id,
                note=clean_note,
            )
            return updated

    def approve_request(
        self,
        auth: Auth,
        token: str,
        csrf: str,
        *,
        request_id: str,
        digest: str,
    ) -> PublishedSnapshot:
        with auth.store.locked(), self._lock:
            actor = self._require_admin(auth, token, csrf=csrf, action="approve")
            req = self._requests.get(request_id)
            if req is None:
                raise PicksNotFound("unknown_request")
            if req.state != "pending":
                self._append_wb_audit(auth, actor, "approve", f"{request_id}:not_pending", denied=True)
                raise PicksConflict("not_pending")
            if digest != req.digest:
                self._append_wb_audit(auth, actor, "approve", f"{request_id}:digest", denied=True)
                raise PicksConflict("digest_mismatch")
            # Hard dual-review invariant: author != reviewer and both MUST remain active ADMIN accounts.
            if actor == req.author or not self._require_active_account(auth, req.author):
                self._append_wb_audit(auth, actor, "approve", f"{request_id}:dual_review", denied=True)
                raise AccessDenied
            cs = self._cities[req.city]
            if req.expected_revision != cs.revision:
                self._append_wb_audit(auth, actor, "approve", f"{request_id}:stale", denied=True)
                raise PicksConflict("revision_changed")

            now = int(auth.clock())
            today = china_today(now)
            next_revision = cs.revision + 1
            prior_place = cs.entries.get(req.place_id, PlaceState())
            if req.kind == "editorial":
                next_place = replace(
                    prior_place,
                    editorial_recommended=req.data["editorial_recommended"],
                    editorial_reason=req.data["editorial_reason"],
                    editorial_author=req.author,
                    editorial_reviewer=actor,
                    editorial_updated_at=now,
                )
            elif req.kind == "fact":
                fk = req.data["fact_key"]
                rec = FactRecord(
                    status=req.data["status"],
                    hours=req.data["hours"],
                    reason=req.data["reason"],
                    verified_on=req.data["verified_on"],
                    review_due_on=req.data["review_due_on"],
                    source_url=req.data["source_url"],
                    verifier=req.author,
                    reviewer=actor,
                    updated_at=now,
                )
                next_place = prior_place.with_fact(fk, rec)
            elif req.kind == "revoke_fact":
                fk = req.data["fact_key"]
                prev_fact = prior_place.fact_map().get(fk)
                rec = FactRecord(
                    status="unknown",
                    hours=None,
                    reason=None,
                    verified_on=None,
                    review_due_on=None,
                    source_url=None,
                    verifier=prev_fact.verifier if prev_fact else req.author,
                    reviewer=actor,
                    correction_ticket_id=req.correction_ticket_id,
                    revoked_reason=req.revoked_reason,
                    updated_at=now,
                )
                next_place = prior_place.with_fact(fk, rec)
            else:
                raise PicksError("invalid_kind")

            candidate_entries = dict(cs.entries)
            candidate_entries[req.place_id] = next_place
            overlay_bytes = build_overlay(
                city=req.city,
                generated_on=today,
                entries={pid: ps.to_overlay_dict() for pid, ps in sorted(candidate_entries.items())},
                catalog=self._catalog,
            )
            payload_sha = sha256(overlay_bytes).hexdigest()
            snapshot = PublishedSnapshot(
                city=req.city,
                revision=next_revision,
                generated_on=today,
                payload_sha256=payload_sha,
                overlay_bytes=overlay_bytes,
                author=req.author,
                reviewer=actor,
                published_at=now,
                kind=req.kind,
                place_id=req.place_id,
                correction_ticket_id=req.correction_ticket_id,
            )
            self._append_wb_audit(
                auth,
                actor,
                "publish_" + req.kind,
                f"{req.city}:{req.place_id}:{cs.revision}->{next_revision}:{payload_sha[:12]}",
            )
            cs.entries = candidate_entries
            cs.revision = next_revision
            cs.history.append(snapshot)
            self._requests[request_id] = replace(
                req,
                state="approved",
                reviewer=actor,
                reviewed_at=now,
                published_revision=next_revision,
            )
            if req.correction_ticket_id and req.correction_ticket_id in self._tickets:
                ticket = self._tickets[req.correction_ticket_id]
                self._tickets[ticket.ticket_id] = replace(
                    ticket,
                    state="confirmed",
                    reviewer=actor,
                    resolved_at=now,
                    resolved_revision=next_revision,
                    resolution_note=req.revoked_reason,
                )
            self._record_local_audit(
                now,
                actor,
                "publish_" + req.kind,
                req.city,
                place_id=req.place_id,
                fact_key=req.data.get("fact_key"),
                revision=next_revision,
                request_id=request_id,
                ticket_id=req.correction_ticket_id,
                note=req.revoked_reason or req.summary,
            )
            return snapshot

    def reject_request(
        self,
        auth: Auth,
        token: str,
        csrf: str,
        *,
        request_id: str,
        digest: str,
        note: str = "",
    ) -> ChangeRequest:
        with auth.store.locked(), self._lock:
            actor = self._require_admin(auth, token, csrf=csrf, action="reject")
            req = self._requests.get(request_id)
            if req is None:
                raise PicksNotFound("unknown_request")
            if req.state != "pending":
                raise PicksConflict("not_pending")
            if digest != req.digest:
                raise PicksConflict("digest_mismatch")
            if actor == req.author:
                self._append_wb_audit(auth, actor, "reject", f"{request_id}:same_actor", denied=True)
                raise AccessDenied
            try:
                clean_note = validate_optional_text(note, strip=True)
            except PicksProtocolError as error:
                raise PicksError(str(error)) from None
            now = int(auth.clock())
            updated = replace(
                req,
                state="rejected",
                reviewer=actor,
                reviewed_at=now,
                resolution_note=clean_note,
            )
            self._append_wb_audit(auth, actor, "reject", f"{req.city}:{req.place_id}:{request_id}")
            self._requests[request_id] = updated
            if req.correction_ticket_id and req.correction_ticket_id in self._tickets:
                ticket = self._tickets[req.correction_ticket_id]
                if ticket.state == "pending_review":
                    self._tickets[ticket.ticket_id] = replace(ticket, state="open", linked_request_id=None)
            self._record_local_audit(
                now,
                actor,
                "reject_" + req.kind,
                req.city,
                place_id=req.place_id,
                fact_key=req.data.get("fact_key"),
                revision=req.expected_revision,
                request_id=request_id,
                ticket_id=req.correction_ticket_id,
                note=clean_note,
            )
            return updated

    def cancel_request(
        self,
        auth: Auth,
        token: str,
        csrf: str,
        *,
        request_id: str,
        digest: str,
    ) -> ChangeRequest:
        with auth.store.locked(), self._lock:
            actor = self._require_admin(auth, token, csrf=csrf, action="cancel")
            req = self._requests.get(request_id)
            if req is None:
                raise PicksNotFound("unknown_request")
            if req.state != "pending":
                raise PicksConflict("not_pending")
            if digest != req.digest:
                raise PicksConflict("digest_mismatch")
            if actor != req.author:
                self._append_wb_audit(auth, actor, "cancel", f"{request_id}:not_author", denied=True)
                raise AccessDenied
            now = int(auth.clock())
            updated = replace(req, state="cancelled", reviewed_at=now)
            self._append_wb_audit(auth, actor, "cancel", f"{req.city}:{req.place_id}:{request_id}")
            self._requests[request_id] = updated
            if req.correction_ticket_id and req.correction_ticket_id in self._tickets:
                ticket = self._tickets[req.correction_ticket_id]
                if ticket.state == "pending_review":
                    self._tickets[ticket.ticket_id] = replace(ticket, state="open", linked_request_id=None)
            self._record_local_audit(
                now,
                actor,
                "cancel_" + req.kind,
                req.city,
                place_id=req.place_id,
                fact_key=req.data.get("fact_key"),
                revision=req.expected_revision,
                request_id=request_id,
                ticket_id=req.correction_ticket_id,
            )
            return updated

    def export_unsigned(self, auth: Auth, token: str, city: str) -> PublishedSnapshot:
        with auth.store.locked(), self._lock:
            actor = self._require_admin(auth, token)
            cs = self._cities.get(city)
            if cs is None:
                raise PicksNotFound("unknown_city")
            if not cs.history:
                raise PicksNotFound("no_published_revision")
            snapshot = cs.history[-1]
            self._append_wb_audit(
                auth,
                actor,
                "export",
                f"{city}:r{snapshot.revision}:{snapshot.payload_sha256[:12]}",
                is_view=True,
            )
            return snapshot

    def current_day(self, auth: Auth, token: str) -> str:
        with auth.store.locked(), self._lock:
            self._require_admin(auth, token)
            return china_today(auth.clock())

    def city_history(self, auth: Auth, token: str, city: str) -> tuple[PublishedSnapshot, ...]:
        with auth.store.locked(), self._lock:
            self._require_admin(auth, token)
            cs = self._cities.get(city)
            if cs is None:
                raise PicksNotFound("unknown_city")
            return tuple(reversed(cs.history))
