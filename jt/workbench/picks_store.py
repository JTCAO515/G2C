"""Staff curation, fact verification, correction ticket, and dual-review store for Lio's Picks.

Supports both:
- In-memory storage (for unit tests and explicit local rehearsals)
- Atomic PostgreSQL persistence via `PostgresStore` (production, migration 007)

Holds NO Ed25519 private keys and performs NO signing; exports strictly validated unsigned
`g2c-picks-overlay.1` bytes for offline signing via `picks_protocol.py`.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from hashlib import sha256
from threading import RLock
from typing import TYPE_CHECKING
from uuid import uuid4

from psycopg.types.json import Jsonb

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
from .rbac import PICKS_EXPORT_ROLES, PICKS_READ_ROLES, PICKS_WRITE_ROLES
from .store import AuditAction, AuditEvent, AuditResult, Role

if TYPE_CHECKING:
    from .postgres import PostgresStore


CORE_CATEGORIES: tuple[str, ...] = ("hotel", "food", "attraction")
EXPIRING_SOON_DAYS = 7


class PicksError(ValueError):
    """Fixed validation error code for Picks CMS operations."""


class PicksNotFound(LookupError):
    """Raised when a place_id, request_id, ticket_id, or city overlay does not exist."""


class PicksConflict(PicksError):
    """Raised on stale revision, digest mismatch, or invalid state transition."""


def _iso(value) -> str | None:
    if value is None:
        return None
    return value.isoformat() if hasattr(value, "isoformat") else str(value)


def _safe_ref(ref: str) -> str:
    cleaned = "".join(ch for ch in ref if ch.isascii() and (ch.isalnum() or ch in "_-:/.>"))[:200]
    return cleaned or "picks"


def _safe_reason(text: str | None) -> str | None:
    if text is None:
        return None
    cleaned = " ".join(text.split()).strip()[:280]
    return cleaned or None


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
        verified = parse_iso_day(self.verified_on)
        due = parse_iso_day(self.review_due_on)
        if due < verified or verified > today:
            return False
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


def _row_to_request(row) -> ChangeRequest:
    return ChangeRequest(
        request_id=row[0],
        city=row[1],
        place_id=row[2],
        kind=row[3],
        expected_revision=row[4],
        author=row[5],
        created_at=row[6],
        summary=row[7],
        data=dict(row[8]),
        digest=row[9],
        state=row[10],
        reviewer=row[11],
        reviewed_at=row[12],
        published_revision=row[13],
        correction_ticket_id=row[14],
        revoked_reason=row[15],
        resolution_note=row[16],
    )


def _row_to_ticket(row) -> CorrectionTicket:
    return CorrectionTicket(
        ticket_id=row[0],
        city=row[1],
        place_id=row[2],
        fact_key=row[3],
        summary=row[4],
        source_url=row[5],
        author=row[6],
        created_at=row[7],
        state=row[8],
        linked_request_id=row[9],
        reviewer=row[10],
        resolved_at=row[11],
        resolved_revision=row[12],
        resolution_note=row[13],
    )


def _row_to_snapshot(row) -> PublishedSnapshot:
    return PublishedSnapshot(
        city=row[0],
        revision=row[1],
        generated_on=_iso(row[2]) or "",
        payload_sha256=row[3],
        overlay_bytes=bytes(row[4]),
        author=row[5],
        reviewer=row[6],
        published_at=row[7],
        kind=row[8],
        place_id=row[9],
        correction_ticket_id=row[10],
    )


class PicksStore:
    """Thread- and process-safe curation store indexed strictly by stable `LioPlace.id`."""

    def __init__(self, *, pg: PostgresStore | None = None) -> None:
        self._lock = RLock()
        self._pg = pg
        self._catalog = load_places_catalog()
        self._city_names = available_cities(self._catalog)
        self._cities: dict[str, _CityState] = {city: _CityState(city) for city in self._city_names}
        self._requests: dict[str, ChangeRequest] = {}
        self._tickets: dict[str, CorrectionTicket] = {}
        self._audit_log: list[PicksAuditEntry] = []

    @property
    def is_persistent(self) -> bool:
        return self._pg is not None

    @property
    def cities(self) -> tuple[str, ...]:
        return self._city_names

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

    # --- Storage helpers (atomic with auth.store.locked() when PostgreSQL-backed) ---

    def _pg_db(self):
        assert self._pg is not None
        return self._pg.picks_connection()

    def _ensure_city_row(self, city: str, now: int) -> None:
        if self._pg is None:
            return
        self._pg_db().execute("""
            INSERT INTO jt_workbench.picks_city_state (city, revision, updated_at)
            VALUES (%s, 0, %s)
            ON CONFLICT (city) DO NOTHING
        """, (city, now))

    def _city_revision(self, city: str) -> int:
        if self._pg is None:
            return self._cities[city].revision
        row = self._pg_db().execute(
            "SELECT revision FROM jt_workbench.picks_city_state WHERE city = %s", (city,),
        ).fetchone()
        return int(row[0]) if row else 0

    def _all_city_revisions(self) -> dict[str, int]:
        if self._pg is None:
            return {city: cs.revision for city, cs in self._cities.items()}
        revisions = {city: 0 for city in self._city_names}
        for city, revision in self._pg_db().execute("SELECT city, revision FROM jt_workbench.picks_city_state"):
            if city in revisions:
                revisions[city] = int(revision)
        return revisions

    def _load_city_entries(self, city: str) -> dict[str, PlaceState]:
        if self._pg is None:
            return dict(self._cities[city].entries)
        db = self._pg_db()
        place_rows = db.execute("""
            SELECT place_id, editorial_recommended, editorial_reason,
                   editorial_author, editorial_reviewer, editorial_updated_at
            FROM jt_workbench.picks_places WHERE city = %s
        """, (city,)).fetchall()
        facts_by_place: dict[str, list[tuple[str, FactRecord]]] = {}
        if place_rows:
            ids = [row[0] for row in place_rows]
            for frow in db.execute("""
                SELECT place_id, fact_key, status, hours, reason, verified_on, review_due_on,
                       source_url, verifier, reviewer, correction_ticket_id, revoked_reason, updated_at
                FROM jt_workbench.picks_facts WHERE place_id = ANY(%s) ORDER BY fact_key
            """, (ids,)):
                facts_by_place.setdefault(frow[0], []).append((
                    frow[1],
                    FactRecord(
                        status=frow[2],
                        hours=frow[3],
                        reason=frow[4],
                        verified_on=_iso(frow[5]),
                        review_due_on=_iso(frow[6]),
                        source_url=frow[7],
                        verifier=frow[8],
                        reviewer=frow[9],
                        correction_ticket_id=frow[10],
                        revoked_reason=frow[11],
                        updated_at=frow[12],
                    ),
                ))
        return {
            row[0]: PlaceState(
                editorial_recommended=bool(row[1]),
                editorial_reason=row[2],
                editorial_author=row[3],
                editorial_reviewer=row[4],
                editorial_updated_at=row[5],
                facts=tuple(facts_by_place.get(row[0], ())),
            )
            for row in place_rows
        }

    def _load_place_state(self, city: str, place_id: str) -> PlaceState:
        if self._pg is None:
            return self._cities[city].entries.get(place_id, PlaceState())
        db = self._pg_db()
        row = db.execute("""
            SELECT editorial_recommended, editorial_reason, editorial_author,
                   editorial_reviewer, editorial_updated_at
            FROM jt_workbench.picks_places WHERE place_id = %s
        """, (place_id,)).fetchone()
        if row is None:
            return PlaceState()
        facts = [
            (
                frow[0],
                FactRecord(
                    status=frow[1],
                    hours=frow[2],
                    reason=frow[3],
                    verified_on=_iso(frow[4]),
                    review_due_on=_iso(frow[5]),
                    source_url=frow[6],
                    verifier=frow[7],
                    reviewer=frow[8],
                    correction_ticket_id=frow[9],
                    revoked_reason=frow[10],
                    updated_at=frow[11],
                ),
            )
            for frow in db.execute("""
                SELECT fact_key, status, hours, reason, verified_on, review_due_on,
                       source_url, verifier, reviewer, correction_ticket_id, revoked_reason, updated_at
                FROM jt_workbench.picks_facts WHERE place_id = %s ORDER BY fact_key
            """, (place_id,))
        ]
        return PlaceState(
            editorial_recommended=bool(row[0]),
            editorial_reason=row[1],
            editorial_author=row[2],
            editorial_reviewer=row[3],
            editorial_updated_at=row[4],
            facts=tuple(facts),
        )

    def _pending_counts_by_place(self) -> dict[str, int]:
        if self._pg is None:
            counts: dict[str, int] = {}
            for req in self._requests.values():
                if req.state == "pending":
                    counts[req.place_id] = counts.get(req.place_id, 0) + 1
            return counts
        return {
            place_id: int(count)
            for place_id, count in self._pg_db().execute("""
                SELECT place_id, count(*) FROM jt_workbench.picks_change_requests
                WHERE state = 'pending' GROUP BY place_id
            """)
        }

    def _get_request(self, request_id: str) -> ChangeRequest | None:
        if self._pg is None:
            return self._requests.get(request_id)
        if len(request_id) != 32 or not all(ch in "0123456789abcdef" for ch in request_id):
            return None
        row = self._pg_db().execute("""
            SELECT request_id, city, place_id, kind, expected_revision, author, created_at,
                   summary, data, digest, state, reviewer, reviewed_at, published_revision,
                   correction_ticket_id, revoked_reason, resolution_note
            FROM jt_workbench.picks_change_requests WHERE request_id = %s
        """, (request_id,)).fetchone()
        return _row_to_request(row) if row else None

    def _save_request(self, req: ChangeRequest) -> None:
        if self._pg is None:
            self._requests[req.request_id] = req
            return
        self._ensure_city_row(req.city, req.created_at)
        self._pg_db().execute("""
            INSERT INTO jt_workbench.picks_change_requests (
                request_id, city, place_id, kind, expected_revision, author, created_at,
                summary, data, digest, state, reviewer, reviewed_at, published_revision,
                correction_ticket_id, revoked_reason, resolution_note
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (request_id) DO UPDATE SET
                state = EXCLUDED.state,
                reviewer = EXCLUDED.reviewer,
                reviewed_at = EXCLUDED.reviewed_at,
                published_revision = EXCLUDED.published_revision,
                resolution_note = EXCLUDED.resolution_note
        """, (
            req.request_id, req.city, req.place_id, req.kind, req.expected_revision, req.author,
            req.created_at, req.summary, Jsonb(req.data), req.digest, req.state, req.reviewer,
            req.reviewed_at, req.published_revision, req.correction_ticket_id, req.revoked_reason,
            req.resolution_note,
        ))

    def _get_ticket(self, ticket_id: str) -> CorrectionTicket | None:
        if self._pg is None:
            return self._tickets.get(ticket_id)
        if len(ticket_id) != 16 or not all(ch in "0123456789abcdef" for ch in ticket_id):
            return None
        row = self._pg_db().execute("""
            SELECT ticket_id, city, place_id, fact_key, summary, source_url, author, created_at,
                   state, linked_request_id, reviewer, resolved_at, resolved_revision, resolution_note
            FROM jt_workbench.picks_correction_tickets WHERE ticket_id = %s
        """, (ticket_id,)).fetchone()
        return _row_to_ticket(row) if row else None

    def _save_ticket(self, ticket: CorrectionTicket) -> None:
        if self._pg is None:
            self._tickets[ticket.ticket_id] = ticket
            return
        self._ensure_city_row(ticket.city, ticket.created_at)
        self._pg_db().execute("""
            INSERT INTO jt_workbench.picks_correction_tickets (
                ticket_id, city, place_id, fact_key, summary, source_url, author, created_at,
                state, linked_request_id, reviewer, resolved_at, resolved_revision, resolution_note
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (ticket_id) DO UPDATE SET
                state = EXCLUDED.state,
                linked_request_id = EXCLUDED.linked_request_id,
                reviewer = EXCLUDED.reviewer,
                resolved_at = EXCLUDED.resolved_at,
                resolved_revision = EXCLUDED.resolved_revision,
                resolution_note = EXCLUDED.resolution_note
        """, (
            ticket.ticket_id, ticket.city, ticket.place_id, ticket.fact_key, ticket.summary,
            ticket.source_url, ticket.author, ticket.created_at, ticket.state,
            ticket.linked_request_id, ticket.reviewer, ticket.resolved_at,
            ticket.resolved_revision, ticket.resolution_note,
        ))

    def _latest_snapshot(self, city: str) -> PublishedSnapshot | None:
        if self._pg is None:
            cs = self._cities[city]
            return cs.history[-1] if cs.history else None
        row = self._pg_db().execute("""
            SELECT city, revision, generated_on, payload_sha256, overlay_bytes,
                   author, reviewer, published_at, kind, place_id, correction_ticket_id
            FROM jt_workbench.picks_snapshots WHERE city = %s ORDER BY revision DESC LIMIT 1
        """, (city,)).fetchone()
        return _row_to_snapshot(row) if row else None

    def _all_snapshots_desc(self, city: str) -> tuple[PublishedSnapshot, ...]:
        if self._pg is None:
            return tuple(reversed(self._cities[city].history))
        rows = self._pg_db().execute("""
            SELECT city, revision, generated_on, payload_sha256, overlay_bytes,
                   author, reviewer, published_at, kind, place_id, correction_ticket_id
            FROM jt_workbench.picks_snapshots WHERE city = %s ORDER BY revision DESC
        """, (city,)).fetchall()
        return tuple(_row_to_snapshot(row) for row in rows)

    def _requests_for_place(self, place_id: str) -> tuple[ChangeRequest, ...]:
        if self._pg is None:
            return tuple(r for r in reversed(self._requests.values()) if r.place_id == place_id)
        rows = self._pg_db().execute("""
            SELECT request_id, city, place_id, kind, expected_revision, author, created_at,
                   summary, data, digest, state, reviewer, reviewed_at, published_revision,
                   correction_ticket_id, revoked_reason, resolution_note
            FROM jt_workbench.picks_change_requests
            WHERE place_id = %s ORDER BY created_at DESC, request_id DESC
        """, (place_id,)).fetchall()
        return tuple(_row_to_request(row) for row in rows)

    def _tickets_for_place(self, place_id: str) -> tuple[CorrectionTicket, ...]:
        if self._pg is None:
            return tuple(t for t in reversed(self._tickets.values()) if t.place_id == place_id)
        rows = self._pg_db().execute("""
            SELECT ticket_id, city, place_id, fact_key, summary, source_url, author, created_at,
                   state, linked_request_id, reviewer, resolved_at, resolved_revision, resolution_note
            FROM jt_workbench.picks_correction_tickets
            WHERE place_id = %s ORDER BY created_at DESC, ticket_id DESC
        """, (place_id,)).fetchall()
        return tuple(_row_to_ticket(row) for row in rows)

    def _audits_for_place(self, place_id: str) -> tuple[PicksAuditEntry, ...]:
        if self._pg is None:
            return tuple(a for a in reversed(self._audit_log) if a.place_id == place_id)
        rows = self._pg_db().execute("""
            SELECT timestamp, actor, action, city, place_id, fact_key, revision,
                   request_id, ticket_id, note
            FROM jt_workbench.picks_audit WHERE place_id = %s ORDER BY id DESC LIMIT 100
        """, (place_id,)).fetchall()
        return tuple(PicksAuditEntry(*row) for row in rows)

    def _persist_publish(
        self,
        *,
        city: str,
        place_id: str,
        next_place: PlaceState,
        fact_key: str | None,
        snapshot: PublishedSnapshot,
    ) -> None:
        if self._pg is None:
            cs = self._cities[city]
            cs.entries[place_id] = next_place
            cs.revision = snapshot.revision
            cs.history.append(snapshot)
            return
        db = self._pg_db()
        db.execute("""
            INSERT INTO jt_workbench.picks_city_state (city, revision, updated_at)
            VALUES (%s, %s, %s)
            ON CONFLICT (city) DO UPDATE SET revision = EXCLUDED.revision, updated_at = EXCLUDED.updated_at
        """, (city, snapshot.revision, snapshot.published_at))
        db.execute("""
            INSERT INTO jt_workbench.picks_places (
                place_id, city, editorial_recommended, editorial_reason,
                editorial_author, editorial_reviewer, editorial_updated_at
            ) VALUES (%s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (place_id) DO UPDATE SET
                editorial_recommended = EXCLUDED.editorial_recommended,
                editorial_reason = EXCLUDED.editorial_reason,
                editorial_author = EXCLUDED.editorial_author,
                editorial_reviewer = EXCLUDED.editorial_reviewer,
                editorial_updated_at = EXCLUDED.editorial_updated_at
        """, (
            place_id, city, next_place.editorial_recommended, next_place.editorial_reason,
            next_place.editorial_author, next_place.editorial_reviewer, next_place.editorial_updated_at,
        ))
        if fact_key is not None:
            rec = next_place.fact_map()[fact_key]
            db.execute("""
                INSERT INTO jt_workbench.picks_facts (
                    place_id, fact_key, status, hours, reason, verified_on, review_due_on,
                    source_url, verifier, reviewer, correction_ticket_id, revoked_reason, updated_at
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (place_id, fact_key) DO UPDATE SET
                    status = EXCLUDED.status,
                    hours = EXCLUDED.hours,
                    reason = EXCLUDED.reason,
                    verified_on = EXCLUDED.verified_on,
                    review_due_on = EXCLUDED.review_due_on,
                    source_url = EXCLUDED.source_url,
                    verifier = EXCLUDED.verifier,
                    reviewer = EXCLUDED.reviewer,
                    correction_ticket_id = EXCLUDED.correction_ticket_id,
                    revoked_reason = EXCLUDED.revoked_reason,
                    updated_at = EXCLUDED.updated_at
            """, (
                place_id, fact_key, rec.status, rec.hours, rec.reason, rec.verified_on,
                rec.review_due_on, rec.source_url, rec.verifier, rec.reviewer,
                rec.correction_ticket_id, rec.revoked_reason, rec.updated_at or snapshot.published_at,
            ))
        db.execute("""
            INSERT INTO jt_workbench.picks_snapshots (
                city, revision, generated_on, payload_sha256, overlay_bytes,
                author, reviewer, published_at, kind, place_id, correction_ticket_id
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        """, (
            snapshot.city, snapshot.revision, snapshot.generated_on, snapshot.payload_sha256,
            snapshot.overlay_bytes, snapshot.author, snapshot.reviewer, snapshot.published_at,
            snapshot.kind, snapshot.place_id, snapshot.correction_ticket_id,
        ))

    # --- RBAC & audit helpers ---

    def _require_role(
        self,
        auth: Auth,
        token: str,
        allowed: frozenset[Role],
        *,
        csrf: str | None = None,
        action: AuditAction | None = None,
    ) -> str:
        if action is not None and type(csrf) is not str:
            raise AccessDenied
        session = auth.require_session(token, roles=allowed, csrf=csrf, touch=False)
        account = auth.store.account(session.username)
        if account is None or not account.enabled or account.role not in allowed:
            if action is not None:
                self._append_wb_audit(auth, session.username, action, "denied_inactive_account", denied=True)
            raise AccessDenied
        return session.username

    def _require_active_writer(self, auth: Auth, username: str) -> bool:
        account = auth.store.account(username)
        return account is not None and account.enabled and account.role in PICKS_WRITE_ROLES

    def _append_wb_audit(
        self,
        auth: Auth,
        actor: str,
        action: AuditAction,
        ref: str | None = None,
        *,
        reason: str | None = None,
        denied: bool = False,
    ) -> None:
        if action is AuditAction.VIEW:
            auth.store.append_audit(
                AuditEvent(
                    auth.clock(),
                    AuditAction.VIEW,
                    actor,
                    result=AuditResult.DENIED if denied else AuditResult.SUCCESS,
                )
            )
            return
        safe_reason = _safe_reason(reason)
        auth.store.append_audit(
            AuditEvent(
                auth.clock(),
                action,
                actor,
                result=AuditResult.DENIED if denied else AuditResult.SUCCESS,
                picks_ref=_safe_ref(ref or "picks"),
                picks_reason=safe_reason,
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
        clean_note = note[:280] if note is not None else None
        if self._pg is None:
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
                    note=clean_note,
                )
            )
            return
        self._pg_db().execute("""
            INSERT INTO jt_workbench.picks_audit (
                timestamp, actor, action, city, place_id, fact_key, revision,
                request_id, ticket_id, note
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        """, (now, actor, action, city, place_id, fact_key, revision, request_id, ticket_id, clean_note))

    def _build_place_view(
        self,
        place_id: str,
        as_of: str,
        *,
        city_revision: int,
        state: PlaceState,
        pending_count: int,
    ) -> PlaceView:
        row = self._catalog[place_id]
        fact_keys = CATEGORY_FACT_KEYS.get(row["category"], ())
        facts = state.fact_map()
        has_verified = any(f.evaluated_status(as_of=as_of) != "unknown" for f in facts.values())
        has_expired = any(f.is_expired(as_of=as_of) for f in facts.values())
        has_expiring = any(f.is_expiring_soon(as_of=as_of) for f in facts.values())
        return PlaceView(
            place_id=place_id,
            city=row["city"],
            category=row["category"],
            name_zh=row["name_zh"],
            name_en=row["name_en"],
            city_revision=city_revision,
            state=state,
            fact_keys=fact_keys,
            has_verified=has_verified,
            has_expired=has_expired,
            has_expiring=has_expiring,
            pending_count=pending_count,
        )

    # --- Read APIs ---

    def city_summaries(self, auth: Auth, token: str, *, cities: tuple[str, ...] | None = None) -> tuple[CitySummary, ...]:
        with auth.store.locked(), self._lock:
            self._require_role(auth, token, PICKS_READ_ROLES)
            as_of = china_today(auth.clock())
            chosen = PILOT_CITIES if cities is None else cities
            revisions = self._all_city_revisions()
            summaries = []
            for city in chosen:
                if city not in revisions:
                    continue
                entries = self._load_city_entries(city)
                rec = ver = exp = soon = 0
                for pstate in entries.values():
                    if pstate.editorial_recommended:
                        rec += 1
                    facts = pstate.fact_map().values()
                    if any(f.evaluated_status(as_of=as_of) != "unknown" for f in facts):
                        ver += 1
                    if any(f.is_expired(as_of=as_of) for f in facts):
                        exp += 1
                    if any(f.is_expiring_soon(as_of=as_of) for f in facts):
                        soon += 1
                if self._pg is None:
                    pending = sum(1 for r in self._requests.values() if r.city == city and r.state == "pending")
                    open_tickets = sum(
                        1 for t in self._tickets.values() if t.city == city and t.state in ("open", "pending_review")
                    )
                else:
                    pending, = self._pg_db().execute(
                        "SELECT count(*) FROM jt_workbench.picks_change_requests WHERE city = %s AND state = 'pending'",
                        (city,),
                    ).fetchone()
                    open_tickets, = self._pg_db().execute("""
                        SELECT count(*) FROM jt_workbench.picks_correction_tickets
                        WHERE city = %s AND state IN ('open', 'pending_review')
                    """, (city,)).fetchone()
                latest = self._latest_snapshot(city)
                summaries.append(
                    CitySummary(
                        city=city,
                        revision=revisions[city],
                        recommended_count=rec,
                        verified_count=ver,
                        expired_count=exp,
                        expiring_count=soon,
                        pending_count=int(pending),
                        open_ticket_count=int(open_tickets),
                        latest_sha256=latest.payload_sha256 if latest else None,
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
            actor = self._require_role(auth, token, PICKS_READ_ROLES)
            as_of = china_today(auth.clock())
            if city == "":
                target_cities = set(PILOT_CITIES)
            elif city == "all":
                target_cities = set(self._city_names)
            elif city in self._city_names:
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

            revisions = self._all_city_revisions()
            entries_by_city = {c: self._load_city_entries(c) for c in target_cities}
            pending_counts = self._pending_counts_by_place()
            views = []
            for place_id, row in self._catalog.items():
                if row["city"] not in target_cities or row["category"] not in target_categories:
                    continue
                city_name = row["city"]
                view = self._build_place_view(
                    place_id,
                    as_of,
                    city_revision=revisions[city_name],
                    state=entries_by_city[city_name].get(place_id, PlaceState()),
                    pending_count=pending_counts.get(place_id, 0),
                )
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
            self._append_wb_audit(auth, actor, AuditAction.VIEW)
            return tuple(views)

    def get_place_detail(self, auth: Auth, token: str, place_id: str) -> dict:
        with auth.store.locked(), self._lock:
            actor = self._require_role(auth, token, PICKS_READ_ROLES)
            row = self._catalog.get(place_id)
            if row is None:
                raise PicksNotFound("unknown_place")
            as_of = china_today(auth.clock())
            city = row["city"]
            state = self._load_place_state(city, place_id)
            city_rev = self._city_revision(city)
            requests = self._requests_for_place(place_id)
            tickets = self._tickets_for_place(place_id)
            audits = self._audits_for_place(place_id)
            pending_count = sum(1 for r in requests if r.state == "pending")
            view = self._build_place_view(
                place_id, as_of, city_revision=city_rev, state=state, pending_count=pending_count,
            )
            self._append_wb_audit(auth, actor, AuditAction.VIEW)
            return {
                "view": view,
                "as_of": as_of,
                "requests": requests,
                "tickets": tickets,
                "audits": audits,
            }

    def list_corrections(self, auth: Auth, token: str) -> dict:
        with auth.store.locked(), self._lock:
            actor = self._require_role(auth, token, PICKS_READ_ROLES)
            as_of = china_today(auth.clock())
            if self._pg is None:
                tickets = tuple(reversed(self._tickets.values()))
                pending = tuple(r for r in reversed(self._requests.values()) if r.state == "pending")
                recent_requests = tuple(r for r in reversed(self._requests.values()) if r.state != "pending")[:20]
            else:
                db = self._pg_db()
                tickets = tuple(_row_to_ticket(row) for row in db.execute("""
                    SELECT ticket_id, city, place_id, fact_key, summary, source_url, author, created_at,
                           state, linked_request_id, reviewer, resolved_at, resolved_revision, resolution_note
                    FROM jt_workbench.picks_correction_tickets ORDER BY created_at DESC, ticket_id DESC
                """))
                pending = tuple(_row_to_request(row) for row in db.execute("""
                    SELECT request_id, city, place_id, kind, expected_revision, author, created_at,
                           summary, data, digest, state, reviewer, reviewed_at, published_revision,
                           correction_ticket_id, revoked_reason, resolution_note
                    FROM jt_workbench.picks_change_requests
                    WHERE state = 'pending' ORDER BY created_at DESC, request_id DESC
                """))
                recent_requests = tuple(_row_to_request(row) for row in db.execute("""
                    SELECT request_id, city, place_id, kind, expected_revision, author, created_at,
                           summary, data, digest, state, reviewer, reviewed_at, published_revision,
                           correction_ticket_id, revoked_reason, resolution_note
                    FROM jt_workbench.picks_change_requests
                    WHERE state <> 'pending' ORDER BY reviewed_at DESC NULLS LAST, created_at DESC LIMIT 20
                """))
            revisions = self._all_city_revisions()
            self._append_wb_audit(auth, actor, AuditAction.VIEW)
            return {
                "as_of": as_of,
                "tickets": tickets,
                "pending_requests": pending,
                "recent_requests": recent_requests,
                "revisions": revisions,
            }

    # --- Write APIs (author/reviewer separation + committed denied audits) ---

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
        current_rev = self._city_revision(city)
        if type(expected_revision) is not int or expected_revision != current_rev:
            self._append_wb_audit(
                auth, actor, AuditAction.PICKS_PROPOSE, f"{city}:{place_id}:stale", denied=True,
            )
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
        audit_reason = revoked_reason or data.get("editorial_reason") or data.get("reason") or summary
        self._append_wb_audit(
            auth,
            actor,
            AuditAction.PICKS_PROPOSE,
            f"{city}:{place_id}:{request_id}:{digest[:12]}",
            reason=audit_reason,
        )
        self._save_request(req)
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
        rejection: Exception | None = None
        result: ChangeRequest | None = None
        with auth.store.locked(), self._lock:
            try:
                actor = self._require_role(auth, token, PICKS_WRITE_ROLES, csrf=csrf, action=AuditAction.PICKS_PROPOSE)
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
                result = self._create_request(
                    auth,
                    actor,
                    place_id=place_id,
                    expected_revision=expected_revision,
                    kind="editorial",
                    summary=summary,
                    data={"editorial_recommended": editorial_recommended, "editorial_reason": reason},
                )
            except (AccessDenied, PicksError, PicksNotFound) as error:
                rejection = error
        if rejection is not None:
            raise rejection
        assert result is not None
        return result

    def _validate_place_fact_key(self, place_id: str, fact_key: str) -> dict:
        row = self._catalog.get(place_id)
        if row is None:
            raise PicksNotFound("unknown_place")
        if fact_key not in FACT_KEY_SET:
            raise PicksError("invalid_fact_key")
        allowed_keys = CATEGORY_FACT_KEYS.get(row["category"], ())
        if not allowed_keys:
            raise PicksError("category_has_no_facts")
        if fact_key not in allowed_keys:
            raise PicksError("fact_key_category_mismatch")
        return row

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
        rejection: Exception | None = None
        result: ChangeRequest | None = None
        with auth.store.locked(), self._lock:
            try:
                actor = self._require_role(auth, token, PICKS_WRITE_ROLES, csrf=csrf, action=AuditAction.PICKS_PROPOSE)
                self._validate_place_fact_key(place_id, fact_key)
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
                result = self._create_request(
                    auth,
                    actor,
                    place_id=place_id,
                    expected_revision=expected_revision,
                    kind="fact",
                    summary=summary,
                    data=data,
                )
            except (AccessDenied, PicksError, PicksNotFound) as error:
                rejection = error
        if rejection is not None:
            raise rejection
        assert result is not None
        return result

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
        rejection: Exception | None = None
        result: ChangeRequest | None = None
        with auth.store.locked(), self._lock:
            try:
                actor = self._require_role(auth, token, PICKS_WRITE_ROLES, csrf=csrf, action=AuditAction.PICKS_PROPOSE)
                self._validate_place_fact_key(place_id, fact_key)
                try:
                    clean_reason = validate_optional_text(revoked_reason, strip=True)
                except PicksProtocolError as error:
                    raise PicksError(str(error)) from None
                if clean_reason is None:
                    raise PicksError("revoked_reason_required")
                ticket: CorrectionTicket | None = None
                if correction_ticket_id is not None:
                    ticket = self._get_ticket(correction_ticket_id)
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
                    self._save_ticket(replace(ticket, state="pending_review", linked_request_id=req.request_id))
                result = req
            except (AccessDenied, PicksError, PicksNotFound) as error:
                rejection = error
        if rejection is not None:
            raise rejection
        assert result is not None
        return result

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
        rejection: Exception | None = None
        result: ChangeRequest | None = None
        with auth.store.locked(), self._lock:
            try:
                actor = self._require_role(auth, token, PICKS_WRITE_ROLES, csrf=csrf, action=AuditAction.PICKS_PROPOSE)
                ticket = self._get_ticket(ticket_id)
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
                self._save_ticket(replace(ticket, state="pending_review", linked_request_id=req.request_id))
                result = req
            except (AccessDenied, PicksError, PicksNotFound) as error:
                rejection = error
        if rejection is not None:
            raise rejection
        assert result is not None
        return result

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
        rejection: Exception | None = None
        result: CorrectionTicket | None = None
        with auth.store.locked(), self._lock:
            try:
                actor = self._require_role(
                    auth, token, PICKS_WRITE_ROLES, csrf=csrf, action=AuditAction.PICKS_TICKET_CREATE,
                )
                row = self._validate_place_fact_key(place_id, fact_key)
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
                self._append_wb_audit(
                    auth,
                    actor,
                    AuditAction.PICKS_TICKET_CREATE,
                    f"{row['city']}:{place_id}:{ticket_id}",
                    reason=clean_summary,
                )
                self._save_ticket(ticket)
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
                result = ticket
            except (AccessDenied, PicksError, PicksNotFound) as error:
                rejection = error
        if rejection is not None:
            raise rejection
        assert result is not None
        return result

    def dismiss_correction_ticket(
        self,
        auth: Auth,
        token: str,
        csrf: str,
        *,
        ticket_id: str,
        note: str,
    ) -> CorrectionTicket:
        rejection: Exception | None = None
        result: CorrectionTicket | None = None
        with auth.store.locked(), self._lock:
            try:
                actor = self._require_role(
                    auth, token, PICKS_WRITE_ROLES, csrf=csrf, action=AuditAction.PICKS_TICKET_DISMISS,
                )
                ticket = self._get_ticket(ticket_id)
                if ticket is None:
                    raise PicksNotFound("unknown_ticket")
                if ticket.state != "open":
                    raise PicksConflict("ticket_not_open")
                if actor == ticket.author:
                    self._append_wb_audit(
                        auth, actor, AuditAction.PICKS_TICKET_DISMISS, f"{ticket_id}:same_actor", denied=True,
                    )
                    raise AccessDenied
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
                self._append_wb_audit(
                    auth,
                    actor,
                    AuditAction.PICKS_TICKET_DISMISS,
                    f"{ticket.city}:{ticket.place_id}:{ticket_id}",
                    reason=clean_note,
                )
                self._save_ticket(updated)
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
                result = updated
            except (AccessDenied, PicksError, PicksNotFound) as error:
                rejection = error
        if rejection is not None:
            raise rejection
        assert result is not None
        return result

    def approve_request(
        self,
        auth: Auth,
        token: str,
        csrf: str,
        *,
        request_id: str,
        digest: str,
    ) -> PublishedSnapshot:
        rejection: Exception | None = None
        result: PublishedSnapshot | None = None
        with auth.store.locked(), self._lock:
            try:
                actor = self._require_role(
                    auth, token, PICKS_WRITE_ROLES, csrf=csrf, action=AuditAction.PICKS_PUBLISH,
                )
                req = self._get_request(request_id)
                if req is None:
                    raise PicksNotFound("unknown_request")
                action = AuditAction.PICKS_REVOKE if req.kind == "revoke_fact" else AuditAction.PICKS_PUBLISH
                if req.state != "pending":
                    self._append_wb_audit(auth, actor, action, f"{request_id}:not_pending", denied=True)
                    raise PicksConflict("not_pending")
                if digest != req.digest:
                    self._append_wb_audit(auth, actor, action, f"{request_id}:digest", denied=True)
                    raise PicksConflict("digest_mismatch")
                # Hard dual-review invariant: author != reviewer and both MUST remain active writer accounts.
                if actor == req.author or not self._require_active_writer(auth, req.author):
                    self._append_wb_audit(auth, actor, action, f"{request_id}:dual_review", denied=True)
                    raise AccessDenied
                current_rev = self._city_revision(req.city)
                if req.expected_revision != current_rev:
                    self._append_wb_audit(auth, actor, action, f"{request_id}:stale", denied=True)
                    raise PicksConflict("revision_changed")

                now = int(auth.clock())
                today = china_today(now)
                next_revision = current_rev + 1
                entries = self._load_city_entries(req.city)
                prior_place = entries.get(req.place_id, PlaceState())
                fact_key: str | None = None
                if req.kind == "editorial":
                    next_place = replace(
                        prior_place,
                        editorial_recommended=req.data["editorial_recommended"],
                        editorial_reason=req.data["editorial_reason"],
                        editorial_author=req.author,
                        editorial_reviewer=actor,
                        editorial_updated_at=now,
                    )
                    audit_reason = req.data.get("editorial_reason") or req.summary
                elif req.kind == "fact":
                    fact_key = req.data["fact_key"]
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
                    next_place = prior_place.with_fact(fact_key, rec)
                    audit_reason = req.data.get("reason") or req.summary
                elif req.kind == "revoke_fact":
                    fact_key = req.data["fact_key"]
                    prev_fact = prior_place.fact_map().get(fact_key)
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
                    next_place = prior_place.with_fact(fact_key, rec)
                    audit_reason = req.revoked_reason or req.summary
                else:
                    raise PicksError("invalid_kind")

                candidate_entries = dict(entries)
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
                    action,
                    f"{req.city}:{req.place_id}:{current_rev}->{next_revision}:{payload_sha[:12]}",
                    reason=audit_reason,
                )
                self._persist_publish(
                    city=req.city,
                    place_id=req.place_id,
                    next_place=next_place,
                    fact_key=fact_key,
                    snapshot=snapshot,
                )
                self._save_request(
                    replace(
                        req,
                        state="approved",
                        reviewer=actor,
                        reviewed_at=now,
                        published_revision=next_revision,
                    )
                )
                if req.correction_ticket_id:
                    ticket = self._get_ticket(req.correction_ticket_id)
                    if ticket is not None:
                        self._save_ticket(
                            replace(
                                ticket,
                                state="confirmed",
                                reviewer=actor,
                                resolved_at=now,
                                resolved_revision=next_revision,
                                resolution_note=req.revoked_reason,
                            )
                        )
                self._record_local_audit(
                    now,
                    actor,
                    "publish_" + req.kind,
                    req.city,
                    place_id=req.place_id,
                    fact_key=fact_key,
                    revision=next_revision,
                    request_id=request_id,
                    ticket_id=req.correction_ticket_id,
                    note=req.revoked_reason or req.summary,
                )
                result = snapshot
            except (AccessDenied, PicksError, PicksNotFound) as error:
                rejection = error
        if rejection is not None:
            raise rejection
        assert result is not None
        return result

    def reject_request(
        self,
        auth: Auth,
        token: str,
        csrf: str,
        *,
        request_id: str,
        digest: str,
        note: str,
    ) -> ChangeRequest:
        rejection: Exception | None = None
        result: ChangeRequest | None = None
        with auth.store.locked(), self._lock:
            try:
                actor = self._require_role(
                    auth, token, PICKS_WRITE_ROLES, csrf=csrf, action=AuditAction.PICKS_REJECT,
                )
                req = self._get_request(request_id)
                if req is None:
                    raise PicksNotFound("unknown_request")
                if req.state != "pending":
                    raise PicksConflict("not_pending")
                if digest != req.digest:
                    raise PicksConflict("digest_mismatch")
                if actor == req.author:
                    self._append_wb_audit(
                        auth, actor, AuditAction.PICKS_REJECT, f"{request_id}:same_actor", denied=True,
                    )
                    raise AccessDenied
                try:
                    clean_note = validate_optional_text(note, strip=True)
                except PicksProtocolError as error:
                    raise PicksError(str(error)) from None
                if clean_note is None:
                    raise PicksError("resolution_note_required")
                now = int(auth.clock())
                updated = replace(
                    req,
                    state="rejected",
                    reviewer=actor,
                    reviewed_at=now,
                    resolution_note=clean_note,
                )
                self._append_wb_audit(
                    auth,
                    actor,
                    AuditAction.PICKS_REJECT,
                    f"{req.city}:{req.place_id}:{request_id}",
                    reason=clean_note,
                )
                self._save_request(updated)
                if req.correction_ticket_id:
                    ticket = self._get_ticket(req.correction_ticket_id)
                    if ticket is not None and ticket.state == "pending_review":
                        self._save_ticket(replace(ticket, state="open", linked_request_id=None))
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
                result = updated
            except (AccessDenied, PicksError, PicksNotFound) as error:
                rejection = error
        if rejection is not None:
            raise rejection
        assert result is not None
        return result

    def cancel_request(
        self,
        auth: Auth,
        token: str,
        csrf: str,
        *,
        request_id: str,
        digest: str,
    ) -> ChangeRequest:
        rejection: Exception | None = None
        result: ChangeRequest | None = None
        with auth.store.locked(), self._lock:
            try:
                actor = self._require_role(
                    auth, token, PICKS_WRITE_ROLES, csrf=csrf, action=AuditAction.PICKS_CANCEL,
                )
                req = self._get_request(request_id)
                if req is None:
                    raise PicksNotFound("unknown_request")
                if req.state != "pending":
                    raise PicksConflict("not_pending")
                if digest != req.digest:
                    raise PicksConflict("digest_mismatch")
                if actor != req.author:
                    self._append_wb_audit(
                        auth, actor, AuditAction.PICKS_CANCEL, f"{request_id}:not_author", denied=True,
                    )
                    raise AccessDenied
                now = int(auth.clock())
                updated = replace(req, state="cancelled", reviewed_at=now)
                self._append_wb_audit(
                    auth, actor, AuditAction.PICKS_CANCEL, f"{req.city}:{req.place_id}:{request_id}",
                )
                self._save_request(updated)
                if req.correction_ticket_id:
                    ticket = self._get_ticket(req.correction_ticket_id)
                    if ticket is not None and ticket.state == "pending_review":
                        self._save_ticket(replace(ticket, state="open", linked_request_id=None))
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
                result = updated
            except (AccessDenied, PicksError, PicksNotFound) as error:
                rejection = error
        if rejection is not None:
            raise rejection
        assert result is not None
        return result

    def export_unsigned(self, auth: Auth, token: str, city: str) -> PublishedSnapshot:
        with auth.store.locked(), self._lock:
            actor = self._require_role(auth, token, PICKS_EXPORT_ROLES)
            if city not in self._city_names:
                raise PicksNotFound("unknown_city")
            snapshot = self._latest_snapshot(city)
            if snapshot is None:
                raise PicksNotFound("no_published_revision")
            self._append_wb_audit(
                auth,
                actor,
                AuditAction.PICKS_EXPORT,
                f"{city}:r{snapshot.revision}:{snapshot.payload_sha256[:12]}",
            )
            return snapshot

    def current_day(self, auth: Auth, token: str) -> str:
        with auth.store.locked(), self._lock:
            self._require_role(auth, token, PICKS_READ_ROLES)
            return china_today(auth.clock())

    def city_history(self, auth: Auth, token: str, city: str) -> tuple[PublishedSnapshot, ...]:
        with auth.store.locked(), self._lock:
            self._require_role(auth, token, PICKS_READ_ROLES)
            if city not in self._city_names:
                raise PicksNotFound("unknown_city")
            return self._all_snapshots_desc(city)

    def dashboard_pending_counts(self) -> tuple[int, int]:
        """Read-only `(pending_requests, open_tickets)` count for `/` dashboard (caller holds locked())."""
        with self._lock:
            if self._pg is None:
                pending = sum(1 for r in self._requests.values() if r.state == "pending")
                open_tickets = sum(1 for t in self._tickets.values() if t.state in ("open", "pending_review"))
                return pending, open_tickets
            db = self._pg_db()
            pending, = db.execute(
                "SELECT count(*) FROM jt_workbench.picks_change_requests WHERE state = 'pending'"
            ).fetchone()
            open_tickets, = db.execute(
                "SELECT count(*) FROM jt_workbench.picks_correction_tickets WHERE state IN ('open', 'pending_review')"
            ).fetchone()
            return int(pending), int(open_tickets)
