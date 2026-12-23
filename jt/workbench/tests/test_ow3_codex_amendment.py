"""Unit & contract tests for JT Workbench 2.0 OW3 Codex Amendment P0 + P1 items (Refs #3567).

Covers:
  1. [P0] 30-day review retention redline (`review_retention_max_days = 30`, `expires_at` enforcement,
     expire-refuse read, cleanup hook, `saved_memory` exclusion, no-AI-training policy declaration).
  2. [P0] Fictionalized Case Schema (`g2c-liolab-fictionalized-case.1`): exact 9-key shape, fail-closed
     rejection of legacy raw export, forbidden raw/transcript/saved_memory fields, missing attestation
     or entity-replacement checklist, unredacted PII/secrets/IDs/coords, verbatim source overlap,
     source identifier leakage, and >30d expiry.
  3. [P1] Daily Three Questions: Q1 direct reuse of `scripts/fact_cards_due.py` & `scripts/nia_watch.py`
     with graceful degradation, Q2 zero-division-safe `recovery_rate` & `cost_per_successful_task_usd`,
     Q3 distinct-traveler deduplication vs raw retry noise, and HTML + JSON API routes on `/` & `/admin/feedback`.
  4. [P1] Hot Switch 4-state lifecycle (`config_written`, `service_loaded`, `target_hit`, `client_reflected`)
     in `HOT-SWITCH-AGENT.1`, `HotSwitchClient`, `/admin/server-switches`, and `/admin/server-switches/live/status.json`.
"""
from __future__ import annotations

import base64
from contextlib import contextmanager
from datetime import UTC, date, datetime, timedelta
import hashlib
import json
from pathlib import Path
import re
import shutil
from socketserver import StreamRequestHandler, UnixStreamServer
import tempfile
import threading

from fastapi.testclient import TestClient
import pytest

from deploy.hk import hot_switch_agent, ops_feedback_socket, ops_metrics_socket
from jt.workbench import daily_questions, feedback_client, feedback_console, hot_switch_client, server_switches
from jt.workbench.app import SESSION_COOKIE, create_app
from jt.workbench.auth import Auth
from jt.workbench.feedback_client import (
    FICTIONALIZED_EXPORT_KEYS,
    FICTIONALIZED_SCHEMA_VERSION,
    REVIEW_RETENTION_MAX_DAYS,
    FeedbackAuditStore,
    FeedbackClient,
    FeedbackExportRejected,
    FeedbackReviewExpired,
    FeedbackUnavailable,
)
from jt.workbench.hot_switch_client import HotSwitchClient, HotSwitchStore
from jt.workbench.ops_metrics import OpsMetricsClient
from jt.workbench.security import new_token, token_digest
from jt.workbench.store import Account, AuditAction, AuditResult, MemoryStore, Role, Session

ORIGIN = "https://127.0.0.1:8443"
NOW = datetime(2026, 12, 23, 9, 0, 0, tzinfo=UTC)


class _FakeCursor:
    def __init__(self, handler):
        self._handler = handler
        self._rows = []

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        return False

    def execute(self, sql, params=None):
        self._rows = self._handler(sql, params)
        return self

    def fetchone(self):
        return self._rows[0] if self._rows else None

    def fetchall(self):
        return list(self._rows)


class _FakeConn:
    def __init__(self, handler):
        self._handler = handler

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        return False

    def cursor(self):
        return _FakeCursor(self._handler)


@contextmanager
def _serving_socket(name: str, handler_fn):
    root = Path(tempfile.mkdtemp(prefix="ow3c-", dir="/tmp"))
    root.chmod(0o750)
    sock = root / name

    class Handler(StreamRequestHandler):
        def handle(self):
            raw = self.rfile.readline(32768)
            out = handler_fn(raw)
            self.wfile.write(out if isinstance(out, bytes) else json.dumps(out).encode("ascii") + b"\n")

    try:
        with UnixStreamServer(str(sock), Handler) as server:
            sock.chmod(0o660)
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                yield sock
            finally:
                server.shutdown()
                thread.join()
    finally:
        shutil.rmtree(root)


def _make_clients(app, store: MemoryStore) -> dict[Role, tuple[TestClient, str]]:
    out: dict[Role, tuple[TestClient, str]] = {}
    for role in Role:
        username = f"u-{role.value}"
        store.save_account(Account(username, role))
        tok, csrf = new_token(), new_token()
        store.save_session(
            token_digest(tok),
            Session(username, role, csrf, NOW.timestamp() + 7200, NOW.timestamp() + 900),
        )
        client = TestClient(app, base_url=ORIGIN, headers={"Origin": ORIGIN}, follow_redirects=False)
        client.cookies.set(SESSION_COOKIE, tok)
        out[role] = (client, csrf)
    return out


def _retention_dataset():
    fresh_scope = "local:https://local.g2c.invalid:m4-synthetic-demo-fresh000001"
    expired_scope = "local:https://local.g2c.invalid:m4-synthetic-demo-expired0001"
    fresh_submitted = NOW - timedelta(days=5)
    expired_submitted = NOW - timedelta(days=30)  # exact 30d boundary => expired!
    rows = [
        (
            fresh_scope,
            "act-fresh-1",
            json.dumps({
                "action_id": "act-fresh-1",
                "problem": "The noodle restaurant near Dongshankou said open late but closed at nine pm.",
                "expectation": "Check closing time before recommending a late dinner.",
                "saved_memory": {"diet": "DO_NOT_LEAK_MEMORY"},
            }).encode("utf-8"),
            json.dumps({"run_id": "run-fresh-1", "run_status_at_read": "completed"}),
            fresh_submitted,
        ),
        (
            expired_scope,
            "act-exp-1",
            json.dumps({
                "action_id": "act-exp-1",
                "problem": "EXPIRED_RAW_TEXT_MUST_NEVER_BE_READ",
                "expectation": "EXPIRED_EXPECTATION_MUST_NEVER_BE_READ",
            }).encode("utf-8"),
            json.dumps({"run_id": "run-exp-1", "run_status_at_read": "completed"}),
            expired_submitted,
        ),
    ]
    consent_state = {
        fresh_scope: ("granted", "v2026.12"),
        expired_scope: ("granted", "v2026.12"),
    }
    trace_rows = {
        (fresh_scope, "run-fresh-1"): [
            (
                "model", "model.tool_turn", "ok", 310, 200, 90,
                {"messages": [{"role": "user", "content": "Can I eat late at the Dongshankou noodle shop tonight?"}]},
                {"text": "Sure, it stays open past midnight."},
            )
        ],
        (expired_scope, "run-exp-1"): [
            ("model", "model.tool_turn", "ok", 100, 10, 10, {"messages": [{"role": "user", "content": "EXPIRED_TRACE"}]}, {"text": "EXPIRED_TRACE"})
        ],
    }
    return rows, consent_state, trace_rows, fresh_submitted, expired_submitted


def _make_fb_handler(rows, consent_state, trace_rows):
    def handle(sql, params=None):
        low = " ".join(sql.lower().split())
        if "set transaction" in low or "set local" in low:
            return []
        if "to_regclass" in low:
            return [(True,)]
        if "from public.cj_feedback_action" in low and "sha256" in low:
            fid = params[0]
            return [r for r in rows if ops_feedback_socket.feedback_id_for(r[0], r[1]) == fid]
        if "from public.cj_feedback_action" in low:
            if "left join lateral" in low:
                out = []
                for scope, aid, orig, sref, sub in rows:
                    entry = consent_state.get(scope)
                    granted = bool(entry and entry[0] == "granted")
                    out.append((scope, aid, orig if granted else None, sref, sub, granted, entry[1] if granted else None))
                return out
            return [(scope, aid, None, sref, sub, False, None) for scope, aid, _orig, sref, sub in rows]
        if "from public.cj_lio_chat_review_consent" in low:
            entry = consent_state.get(params[0])
            return [entry] if entry else []
        if "from public.cj_lio_turn_trace" in low:
            return list(trace_rows.get((params[0], params[1]), []))
        raise AssertionError(f"Unexpected SQL: {sql}")

    return handle


def _valid_fictionalized_form(csrf: str, **overrides) -> dict[str, str]:
    base = {
        "cluster_id": "late_night_dining_hours",
        "failure_mechanism": "outdated_fact",
        "minimal_premise": "A fictional traveler arrives in a coastal district late at night looking for dinner.",
        "turn_inputs": "Which casual eatery is open past 22:00 tonight?\nShould I call ahead to verify?",
        "expected_assertions": "Mark unverified closing hours honestly.\nAvoid promising midnight service without current evidence.",
        "confirm_people": "1",
        "confirm_dates": "1",
        "confirm_venues": "1",
        "confirm_family": "1",
        "confirm": "1",
        "note": "codex amendment test",
        "csrf": csrf,
    }
    base.update(overrides)
    return base


def test_p0_30_day_retention_expiry_refusal_cleanup_and_policy_guards():
    rows, consent_state, trace_rows, fresh_sub, expired_sub = _retention_dataset()
    fid_fresh = ops_feedback_socket.feedback_id_for(rows[0][0], rows[0][1])
    fid_exp = ops_feedback_socket.feedback_id_for(rows[1][0], rows[1][1])
    cleaned_refs: list[tuple[str, ...]] = []
    reader = ops_feedback_socket.OpsFeedbackReader(
        lambda: _FakeConn(_make_fb_handler(rows, consent_state, trace_rows)),
        clock=lambda: NOW,
        on_expired=lambda refs: cleaned_refs.append(refs),
    )

    with _serving_socket("feedback.sock", lambda raw: ops_feedback_socket.answer(reader, raw)) as sock:
        fb_client = FeedbackClient(sock, clock=lambda: NOW)
        listed = fb_client.list_items("u-admin")
        assert listed.review_retention_max_days == REVIEW_RETENTION_MAX_DAYS == 30
        assert listed.saved_memory_included is False
        assert listed.ai_training_allowed is False
        assert listed.expired_count == 1

        by_id = {it.feedback_id: it for it in listed.items}
        fresh = by_id[fid_fresh]
        assert fresh.review_expired is False and fresh.can_export is True
        assert fresh.expires_at == fresh_sub + timedelta(days=30)
        assert fresh.saved_memory_included is False and fresh.ai_training_allowed is False
        assert "DO_NOT_LEAK_MEMORY" not in (fresh.redacted_problem or "")

        expired = by_id[fid_exp]
        assert expired.review_expired is True and expired.can_export is False
        assert expired.expires_at == expired_sub + timedelta(days=30)
        assert expired.redacted_problem is None and expired.redacted_expectation is None and expired.trace_summary is None

        # Detail refuses content for expired copy.
        exp_detail = fb_client.detail("u-admin", fid_exp)
        assert exp_detail is not None and exp_detail.review_expired is True
        assert exp_detail.redacted_problem is None and exp_detail.trace_summary is None

        # Direct socket export_fictionalized rejects expired copy.
        assert ops_feedback_socket.answer(
            reader,
            json.dumps({
                "version": ops_feedback_socket.VERSION,
                "op": "export_fictionalized",
                "staff": "u-admin",
                "feedback_id": fid_exp,
                "fictionalized": {"schema_version": FICTIONALIZED_SCHEMA_VERSION},
            }).encode("ascii") + b"\n",
        ) == {"outcome": "review_expired"}

        # Workbench HTTP flow: expired detail hides export form, POST export returns 410 + DENIED audit,
        # cleanup-expired invokes host hook and records audit.
        store = MemoryStore()
        auth = Auth(store, clock=lambda: NOW.timestamp(), monotonic=lambda: NOW.timestamp())
        fb_audit = FeedbackAuditStore()
        app = create_app(auth, feedback_client=fb_client, feedback_audit_store=fb_audit, demo_routes=False)
        clients = _make_clients(app, store)
        try:
            listing_page = clients[Role.ADMIN][0].get(feedback_console.PATH)
            assert listing_page.status_code == 200
            assert "最长保留 <strong>30 天</strong>" in listing_page.text
            assert "saved_memory" in listing_page.text and "绝不用于 AI 训练" in listing_page.text
            assert "EXPIRED_RAW_TEXT_MUST_NEVER_BE_READ" not in listing_page.text
            assert "DO_NOT_LEAK_MEMORY" not in listing_page.text
            assert "已过期（&gt;30d）· 拒读" in listing_page.text

            exp_html = clients[Role.ADMIN][0].get(f"{feedback_console.PATH}/{fid_exp}")
            assert exp_html.status_code == 200 and "已超过最长 30 天审阅留存期限" in exp_html.text
            assert "/export" not in exp_html.text

            exp_post = clients[Role.OPS][0].post(
                f"{feedback_console.PATH}/{fid_exp}/export",
                data=_valid_fictionalized_form(clients[Role.OPS][1]),
            )
            assert exp_post.status_code == 410
            assert any(
                e.action is AuditAction.FEEDBACK_EXPORT and e.result is AuditResult.DENIED
                and e.feedback_reason == "review_expired"
                for e in store.audit_events()
            )

            # Cleanup hook RBAC: auditor denied, ops succeeds.
            assert clients[Role.AUDITOR][0].post(
                feedback_console.CLEANUP_PATH, data={"csrf": clients[Role.AUDITOR][1]},
            ).status_code == 403
            clean_res = clients[Role.OPS][0].post(
                feedback_console.CLEANUP_PATH, data={"csrf": clients[Role.OPS][1]},
            )
            assert clean_res.status_code == 200
            body = clean_res.json()
            assert body["expired_count"] == 1 and body["cleanup_mode"] == "hook_invoked"
            assert body["expired_refs"] == [fid_exp]
            assert cleaned_refs == [(fid_exp,)]
        finally:
            for c, _ in clients.values():
                c.close()

    # Workbench-layer double fail-closed against buggy socket claiming >30d or saved_memory_included=True.
    def _bad_retention_socket(override: dict):
        def handler(_raw):
            return {
                "outcome": "ok",
                "item": {
                    "feedback_id": fid_fresh,
                    "account_digest": "0123456789ab",
                    "submitted_at": fresh_sub.strftime("%Y-%m-%dT%H:%M:%SZ"),
                    "consented": True,
                    "consent_text_version": "v2026.12",
                    "category": "general",
                    "has_source_ref": False,
                    "run_status": "completed",
                    "redacted_problem": "SHOULD_FAIL",
                    "redacted_expectation": "",
                    "trace_summary": None,
                    "redaction_version": "v1",
                    "can_export": True,
                    "review_retention_max_days": 30,
                    "expires_at": (fresh_sub + timedelta(days=30)).strftime("%Y-%m-%dT%H:%M:%SZ"),
                    "review_expired": False,
                    "saved_memory_included": False,
                    "ai_training_allowed": False,
                    **override,
                },
            }
        return handler

    for bad_override, match_msg in (
        ({"expires_at": (fresh_sub + timedelta(days=31)).strftime("%Y-%m-%dT%H:%M:%SZ")}, "retention_limit_exceeded"),
        ({"saved_memory_included": True}, "saved_memory_forbidden"),
        ({"ai_training_allowed": True}, "ai_training_forbidden"),
    ):
        with _serving_socket("feedback.sock", _bad_retention_socket(bad_override)) as sock:
            with pytest.raises(FeedbackUnavailable, match=match_msg):
                FeedbackClient(sock, clock=lambda: NOW).detail("u-admin", fid_fresh)


def test_p0_fictionalized_export_fail_closed_matrix():
    rows, consent_state, trace_rows, fresh_sub, _expired_sub = _retention_dataset()
    fid_fresh = ops_feedback_socket.feedback_id_for(rows[0][0], rows[0][1])
    acct_digest = ops_feedback_socket.account_digest(rows[0][0])
    reader = ops_feedback_socket.OpsFeedbackReader(
        lambda: _FakeConn(_make_fb_handler(rows, consent_state, trace_rows)),
        clock=lambda: NOW,
    )

    with _serving_socket("feedback.sock", lambda raw: ops_feedback_socket.answer(reader, raw)) as sock:
        fb_client = FeedbackClient(sock, clock=lambda: NOW)
        store = MemoryStore()
        auth = Auth(store, clock=lambda: NOW.timestamp(), monotonic=lambda: NOW.timestamp())
        fb_audit = FeedbackAuditStore()
        app = create_app(auth, feedback_client=fb_client, feedback_audit_store=fb_audit, demo_routes=False)
        clients = _make_clients(app, store)
        ops, csrf = clients[Role.OPS]
        try:
            # 1. Legacy failure_tag field refused with 422 + audit.
            r_legacy = ops.post(
                f"{feedback_console.PATH}/{fid_fresh}/export",
                data={"failure_tag": "outdated_fact", "note": "", "confirm": "1", "csrf": csrf},
            )
            assert r_legacy.status_code == 422

            # 2. Forbidden raw/transcript/saved_memory fields refused with 422 + audit.
            for forbidden_key in ("raw_transcript", "transcript", "question", "saved_memory", "original_input"):
                form = _valid_fictionalized_form(csrf)
                form[forbidden_key] = "sneaky raw content"
                res = ops.post(f"{feedback_console.PATH}/{fid_fresh}/export", data=form)
                assert res.status_code == 422, f"{forbidden_key} should be rejected"

            # 3. Missing any entity-replacement attestation checkbox refused with 422.
            for missing_cb in ("confirm_people", "confirm_dates", "confirm_venues", "confirm_family", "confirm"):
                form = _valid_fictionalized_form(csrf)
                form.pop(missing_cb)
                res = ops.post(f"{feedback_console.PATH}/{fid_fresh}/export", data=form)
                assert res.status_code == 422, f"missing {missing_cb} should be rejected"

            # 4. Verbatim source overlap (from feedback text OR 0069 trace question!) refused with 422.
            r_overlap_fb = ops.post(
                f"{feedback_console.PATH}/{fid_fresh}/export",
                data=_valid_fictionalized_form(
                    csrf,
                    minimal_premise="The noodle restaurant near Dongshankou said open late but closed at nine pm.",
                ),
            )
            assert r_overlap_fb.status_code == 422
            assert any(e.feedback_reason == "verbatim_source_overlap" for e in store.audit_events())

            r_overlap_trace = ops.post(
                f"{feedback_console.PATH}/{fid_fresh}/export",
                data=_valid_fictionalized_form(
                    csrf,
                    turn_inputs="Can I eat late at the Dongshankou noodle shop tonight?",
                ),
            )
            assert r_overlap_trace.status_code == 422

            # 5. Unredacted PII (email, phone, CN ID, passport, secret, precise coords) refused with 422.
            for bad_turn in (
                "Email me at traveler@example.com for details",
                "My number is +86 13800138000",
                "ID card is 110101199001011234",
                "Passport number E12345678",
                "Use token sk-supersecretkey12345",
                "Meet at 39.9042, 116.4074 tonight",
                f"Account digest is {acct_digest}",
            ):
                res = ops.post(
                    f"{feedback_console.PATH}/{fid_fresh}/export",
                    data=_valid_fictionalized_form(csrf, turn_inputs=bad_turn),
                )
                assert res.status_code == 422, f"PII/leak should be rejected: {bad_turn}"

            # 6. Pure validator rejects nested forbidden keys and >30d source_review_expires_at.
            base_doc = {
                "schema_version": FICTIONALIZED_SCHEMA_VERSION,
                "case_id": "fc_0123456789abcdef",
                "cluster_id": "late_dining",
                "failure_mechanism": "outdated_fact",
                "minimal_premise": "A fictional traveler checks late dining hours.",
                "turn_inputs": ["Is this café open past midnight?"],
                "expected_assertions": ["State unverified hours honestly."],
                "fictionalized_attestation": {
                    "attested": True,
                    "replaced_entities": {"people": True, "dates": True, "venues": True, "family_composition": True},
                },
                "source_review_expires_at": (fresh_sub + timedelta(days=30)).strftime("%Y-%m-%dT%H:%M:%SZ"),
            }
            with pytest.raises(FeedbackExportRejected, match="forbidden_field"):
                feedback_client.validate_fictionalized_case_payload(
                    {**base_doc, "saved_memory": ["no"]}, expected_feedback_id=fid_fresh, now=NOW,
                )
            with pytest.raises(FeedbackExportRejected, match="retention_limit_exceeded"):
                feedback_client.validate_fictionalized_case_payload(
                    {**base_doc, "source_review_expires_at": (NOW + timedelta(days=35)).strftime("%Y-%m-%dT%H:%M:%SZ")},
                    expected_feedback_id=fid_fresh, now=NOW,
                )
            with pytest.raises(FeedbackReviewExpired):
                feedback_client.validate_fictionalized_case_payload(
                    {**base_doc, "source_review_expires_at": (NOW - timedelta(seconds=1)).strftime("%Y-%m-%dT%H:%M:%SZ")},
                    expected_feedback_id=fid_fresh, now=NOW,
                )

            # 7. Happy path returns exact 9-key g2c-liolab-fictionalized-case.1 payload.
            ok_res = ops.post(
                f"{feedback_console.PATH}/{fid_fresh}/export",
                data=_valid_fictionalized_form(csrf),
            )
            assert ok_res.status_code == 200
            exported = ok_res.json()
            assert set(exported) == FICTIONALIZED_EXPORT_KEYS
            assert exported["schema_version"] == FICTIONALIZED_SCHEMA_VERSION
            assert exported["fictionalized_attestation"] == {
                "attested": True,
                "replaced_entities": {"people": True, "dates": True, "venues": True, "family_composition": True},
            }
            assert "liolab-fictionalized-" in ok_res.headers["content-disposition"]
            assert any(
                e.action is AuditAction.FEEDBACK_EXPORT and e.result is AuditResult.SUCCESS and e.feedback_ref == fid_fresh
                for e in store.audit_events()
            )
        finally:
            for c, _ in clients.values():
                c.close()


def test_p1_daily_three_questions_logic_degradation_and_apis(tmp_path):
    # Q1: real fact_cards_due + nia_watch reuse with valid report snapshot and missing-file graceful degradation.
    rep_file = tmp_path / "nia-report.json"
    rep_file.write_text(json.dumps({
        "new": [{"column": "n741542", "id": "c9999999", "title": "示例政策公告更新", "date": "2026-12-23"}],
        "unread": [],
    }), encoding="utf-8")
    q1_live = daily_questions.load_fact_reliability(date(2026, 12, 23), nia_report_path=rep_file)
    assert q1_live.fact_cards_status == "ok" and (q1_live.total_cards or 0) > 0
    assert q1_live.nia_watch.live_status == "ok" and len(q1_live.nia_watch.new_notices) == 1
    assert q1_live.nia_watch.seen_count and q1_live.nia_watch.seen_count > 0

    q1_missing = daily_questions.load_fact_reliability(
        date(2026, 12, 23),
        nia_seen_path=tmp_path / "does-not-exist.json",
        nia_report_path=tmp_path / "missing-report.json",
    )
    assert q1_missing.nia_watch.source_status == "degraded_missing_file"
    assert q1_missing.nia_watch.live_status == "degraded_missing_file"
    assert q1_missing.source_status == "partial"
    assert "nia_seen_file_missing" in q1_missing.degraded_reasons

    # Q2: zero-division protection for cost_per_successful_task_usd & recovery_rate.
    q2 = daily_questions.compute_failing_scenarios([
        {
            "scenario": "hotel_midnight_checkin",
            "total_attempts": 5,
            "completed_count": 0,
            "refused_count": 2,
            "recoverable_errors": 0,
            "recovered_count": 0,
            "followup_turns_sum": 15,
            "total_cost_usd": 0.42,
        },
        {
            "scenario": "museum_ticket_booking",
            "total_attempts": 4,
            "completed_count": 2,
            "refused_count": 1,
            "recoverable_errors": 2,
            "recovered_count": 1,
            "followup_turns_sum": 6,
            "total_cost_usd": 0.50,
        },
    ])
    by_sc = {it.scenario: it for it in q2.items}
    assert q2.items[0].scenario == "hotel_midnight_checkin"  # 0% completion sorted first
    assert by_sc["hotel_midnight_checkin"].cost_per_successful_task_usd is None
    assert by_sc["hotel_midnight_checkin"].recovery_rate is None
    assert by_sc["hotel_midnight_checkin"].avg_followup_turns == 3.0
    assert by_sc["museum_ticket_booking"].cost_per_successful_task_usd == pytest.approx(0.25, abs=1e-6)
    assert by_sc["museum_ticket_booking"].recovery_rate == pytest.approx(0.5, abs=1e-6)

    # Q3: strict distinct-traveler deduplication (1 noisy user x20 retries < 3 distinct users x1 each).
    noisy_events = [{"traveler_key": "acct_noisy01", "topic": "taxi_retry_loop", "satisfied": False} for _ in range(20)]
    broad_events = [
        {"traveler_key": f"acct_user00{i}", "topic": "halal_late_food", "satisfied": False}
        for i in range(3)
    ]
    satisfied_event = [{"traveler_key": "acct_ok00001", "topic": "halal_late_food", "satisfied": True}]
    q3 = daily_questions.compute_unmet_needs(noisy_events + broad_events + satisfied_event)
    assert q3.total_raw_events == 23
    assert q3.total_distinct_travelers == 4
    assert q3.dedup_noise_removed == 19
    assert q3.items[0].topic == "halal_late_food"
    assert q3.items[0].distinct_traveler_count == 3 and q3.items[0].rank_by_distinct == 1 and q3.items[0].rank_by_raw == 2
    assert q3.items[1].topic == "taxi_retry_loop"
    assert q3.items[1].distinct_traveler_count == 1 and q3.items[1].raw_event_count == 20
    assert q3.items[1].dedup_noise_removed == 19
    assert "raw #1 → 去重 #2" in q3.items[1].explanation

    # End-to-end dashboard `/` and `/admin/feedback` + JSON APIs with OPS-METRICS.1 rollup file.
    dq_file = tmp_path / "daily-questions.json"
    dq_file.write_text(json.dumps({
        "failing_scenarios": {
            "source_status": "ok",
            "items": [
                {
                    "scenario": "hotel_midnight_checkin",
                    "total_attempts": 3,
                    "completed_count": 0,
                    "refused_count": 1,
                    "recoverable_errors": 1,
                    "recovered_count": 0,
                    "followup_turns_sum": 9,
                    "total_cost_usd": 0.30,
                }
            ],
        },
        "unmet_needs": {
            "source_status": "ok",
            "source_kind": "metrics",
            "total_distinct_travelers": 4,
            "total_raw_events": 23,
            "items": [
                {"topic": "halal_late_food", "distinct_traveler_count": 3, "raw_event_count": 3},
                {"topic": "taxi_retry_loop", "distinct_traveler_count": 1, "raw_event_count": 20},
            ],
        },
    }), encoding="utf-8")

    def fake_metrics_db(sql, _params=None):
        low = " ".join(sql.lower().split())
        if "set transaction" in low or "set local" in low:
            return []
        if "to_regclass" in low:
            return [(False,)]
        raise AssertionError(f"Unexpected SQL: {sql}")

    m_reader = ops_metrics_socket.OpsMetricsReader(
        lambda: _FakeConn(fake_metrics_db),
        daily_questions_file=dq_file,
        clock=lambda: NOW,
    )
    with _serving_socket("metrics.sock", lambda raw: ops_metrics_socket.answer(m_reader, raw)) as m_sock:
        store = MemoryStore()
        auth = Auth(store, clock=lambda: NOW.timestamp(), monotonic=lambda: NOW.timestamp())
        fb_audit = FeedbackAuditStore()
        app = create_app(
            auth,
            ops_metrics=OpsMetricsClient(m_sock),
            feedback_audit_store=fb_audit,
            demo_routes=False,
        )
        clients = _make_clients(app, store)
        try:
            for path in ("/", feedback_console.PATH):
                page = clients[Role.ADMIN][0].get(path)
                assert page.status_code == 200
                assert "每日三问运维视图" in page.text
                assert "hotel_midnight_checkin" in page.text
                assert "halal_late_food" in page.text
                assert "过滤重试噪音" in page.text
                assert "style=" not in page.text and "<script" not in page.text
                style = re.search(r"<style>(.*?)</style>", page.text, re.S).group(1)
                expected_hash = base64.b64encode(hashlib.sha256(style.encode()).digest()).decode()
                assert f"style-src 'sha256-{expected_hash}'" in page.headers["content-security-policy"]

            # JSON APIs match schema and enforce RBAC.
            for api_path in ("/admin/daily-questions.json", feedback_console.DAILY_QUESTIONS_JSON_PATH):
                res = clients[Role.ADMIN][0].get(api_path)
                assert res.status_code == 200
                doc = res.json()
                assert doc["schema_version"] == "g2c-daily-three-questions.1"
                assert doc["q2_failing_scenarios"]["items"][0]["cost_per_successful_task_usd"] is None
                assert doc["q3_unmet_needs"]["items"][0]["topic"] == "halal_late_food"
                assert doc["q3_unmet_needs"]["dedup_noise_removed"] == 19
            assert clients[Role.CONTENT][0].get(feedback_console.DAILY_QUESTIONS_JSON_PATH).status_code == 403
        finally:
            for c, _ in clients.values():
                c.close()


def test_p1_hot_switch_four_state_lifecycle_honest_reporting(tmp_path):
    sw_file = tmp_path / "switches.env"
    sw_file.write_text("CJ_LIO_CARDS=on\n")
    sw_file.chmod(0o644)
    # Force file mtime strictly after container loaded_at so service_loaded honestly reports 'pending'.
    future_mtime = (NOW + timedelta(minutes=10)).timestamp()
    import os
    os.utime(sw_file, (future_mtime, future_mtime))

    agent = hot_switch_agent.HotSwitchAgent(
        sw_file,
        reload_enabled=True,
        reload_fn=lambda roles: {r: {"signaled": True, "ok": True, "detail": "ok"} for r in roles},
        status_fn=lambda: {
            "api": {"name": "api-t", "loaded_at": NOW.strftime("%Y-%m-%dT%H:%M:%SZ")},
            "worker": {"name": "wrk-t", "loaded_at": NOW.strftime("%Y-%m-%dT%H:%M:%SZ")},
        },
        clock=lambda: NOW + timedelta(minutes=15),
    )

    with _serving_socket("agent.sock", lambda raw: hot_switch_agent.answer(agent, raw)) as sock:
        client = HotSwitchClient(sock)
        snap = client.read_live("admin-a")
        lc = snap.lifecycle_by_key["CJ_LIO_CARDS"]
        assert lc.config_written.state == "confirmed"
        assert lc.service_loaded.state == "pending"  # loaded before write!
        assert lc.target_hit.state == "unobserved" and lc.target_hit.observed is False
        assert lc.client_reflected.state == "unobserved" and lc.client_reflected.observed is False

        # apply_approved with send_sighup=False keeps service_loaded honestly 'pending'.
        applied_no_hup = client.apply_approved(
            staff="admin-b", request_id="1" * 32, author="admin-a", reviewer="admin-b",
            key="CJ_LIO_CARDS", value="off", expected_sha256=snap.sha256,
            reason="write only", send_sighup=False,
        )
        assert applied_no_hup.lifecycle is not None
        assert applied_no_hup.lifecycle.config_written.state == "confirmed"
        assert applied_no_hup.lifecycle.service_loaded.state == "pending"
        assert applied_no_hup.lifecycle.target_hit.state == "unobserved"
        assert applied_no_hup.lifecycle.client_reflected.state == "unobserved"

        # apply_approved with send_sighup=True confirms config_written & service_loaded while leaving hit/client unobserved.
        applied_hup = client.apply_approved(
            staff="admin-b", request_id="2" * 32, author="admin-a", reviewer="admin-b",
            key="CJ_LIO_CARDS", value="on", expected_sha256=applied_no_hup.after_sha256,
            reason="apply and reload", send_sighup=True,
        )
        assert applied_hup.lifecycle is not None
        assert applied_hup.lifecycle.config_written.state == "confirmed"
        assert applied_hup.lifecycle.service_loaded.state == "confirmed"
        assert applied_hup.lifecycle.target_hit.state == "unobserved"
        assert applied_hup.lifecycle.client_reflected.state == "unobserved"

        # Workbench UI & status JSON API expose the 4 states honestly with RBAC.
        store = MemoryStore()
        auth = Auth(store, clock=lambda: NOW.timestamp(), monotonic=lambda: NOW.timestamp())
        sw_store = HotSwitchStore()
        app = create_app(auth, hot_switch_client=client, hot_switch_store=sw_store, demo_routes=False)
        clients = _make_clients(app, store)
        try:
            html_page = clients[Role.ADMIN][0].get(server_switches.PATH, params={"key": "CJ_LIO_CARDS"})
            assert html_page.status_code == 200
            for label in ("① 配置已写入", "② 服务已载入", "③ 目标请求命中", "④ 客户端体现", "未观测（unobserved）"):
                assert label in html_page.text
            json_res = clients[Role.AUDITOR][0].get(server_switches.LIVE_STATUS_JSON)
            assert json_res.status_code == 200
            j = json_res.json()
            assert j["status"] == "ok"
            card_lc = j["lifecycle_by_key"]["CJ_LIO_CARDS"]
            assert card_lc["config_written"]["state"] == "confirmed"
            assert card_lc["target_hit"]["state"] == "unobserved"
            assert card_lc["client_reflected"]["state"] == "unobserved"
            assert clients[Role.CONTENT][0].get(server_switches.LIVE_STATUS_JSON).status_code == 403
        finally:
            for c, _ in clients.values():
                c.close()

    # Optional telemetry_fn populates real target_hit & client_reflected; malformed data stays unobserved.
    agent_tel = hot_switch_agent.HotSwitchAgent(
        sw_file,
        telemetry_fn=lambda: {
            "CJ_LIO_CARDS": {
                "target_hit": {"count": 7, "last_hit_at": "2026-12-23T09:05:00Z"},
                "client_reflected": {"last_reflected_at": "2026-12-23T09:06:00Z", "client_version": "iOS 106"},
            },
            "CJ_JOURNEY": {
                "target_hit": {"count": -5},  # invalid -> unobserved
            },
        },
        clock=lambda: NOW,
    )
    live_tel = agent_tel.read_live("admin-a")
    assert live_tel["lifecycle_by_key"]["CJ_LIO_CARDS"]["target_hit"]["state"] == "confirmed"
    assert live_tel["lifecycle_by_key"]["CJ_LIO_CARDS"]["target_hit"]["count"] == 7
    assert live_tel["lifecycle_by_key"]["CJ_LIO_CARDS"]["client_reflected"]["state"] == "confirmed"
    assert live_tel["lifecycle_by_key"]["CJ_LIO_CARDS"]["client_reflected"]["client_version"] == "iOS 106"
    assert live_tel["lifecycle_by_key"]["CJ_JOURNEY"]["target_hit"]["state"] == "unobserved"
