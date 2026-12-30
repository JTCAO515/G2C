"""Comprehensive tests for `/admin/commerce/margin` Five-Dimensional Net Margin Cockpit (jtadmin 3.0 Refs #2969)."""
from __future__ import annotations

import base64
from datetime import date, datetime
import hashlib
import json
from pathlib import Path
import re
import socket
import tempfile
import threading
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from jt.workbench import margin_console
from jt.workbench.app import SESSION_COOKIE, create_app
from jt.workbench.auth import Auth
from jt.workbench.margin_console import (
    DEFAULT_FEE_SCHEDULES,
    REVENUE_LINES,
    MarginClient,
    MarginStore,
    compute_margin_report,
    validate_margin_snapshot_batch,
)
from jt.workbench.rbac import MARGIN_READ_ROLES, MARGIN_SCHEDULE_ADMIN_ROLES, MARGIN_WRITE_ROLES
from jt.workbench.security import new_token, token_digest
from jt.workbench.store import Account, AuditAction, AuditResult, MemoryStore, Role, Session


ORIGIN = "https://127.0.0.1:8443"
TODAY = date(2026, 12, 30)
NOW = int(datetime(2026, 12, 30, 14, 0, tzinfo=ZoneInfo("Asia/Shanghai")).timestamp())


def _setup_app(*, client: MarginClient | None = None):
    store = MemoryStore()
    auth = Auth(store, clock=lambda: NOW, monotonic=lambda: NOW)
    mg_store = MarginStore()
    app = create_app(auth, margin_client=client, margin_store=mg_store, demo_routes=False)
    clients: dict[Role, tuple[TestClient, str]] = {}
    for role in Role:
        username = f"mg-{role.value}"
        store.save_account(Account(username, role))
        tok, csrf = new_token(), new_token()
        store.save_session(token_digest(tok), Session(username, role, csrf, NOW + 7200, NOW + 900))
        tc = TestClient(app, base_url=ORIGIN, headers={"Origin": ORIGIN}, follow_redirects=False)
        tc.cookies.set(SESSION_COOKIE, tok)
        clients[role] = (tc, csrf)
    return app, store, mg_store, clients


def _assert_strict_csp(res) -> None:
    csp = res.headers["content-security-policy"]
    assert "default-src 'none'" in csp
    assert "'unsafe-inline'" not in csp
    assert "<script" not in res.text.lower()
    assert re.search(r"\sstyle\s*=", res.text, re.IGNORECASE) is None
    m = re.search(r"<style>(.*?)</style>", res.text, re.DOTALL)
    assert m is not None
    expected = base64.b64encode(hashlib.sha256(m.group(1).encode("utf-8")).digest()).decode()
    assert f"style-src 'sha256-{expected}'" in csp


def _base_row(**overrides) -> dict:
    row = {
        "period_day": "2026-12-30",
        "legal_entity": "HK",
        "revenue_line": "trip_pass",
        "rail_code": "web_airwallex_hk",
        "mode": "L3",
        "currency": "USD",
        "orders_count": 10,
        "gross_amount_minor": 19990,
        "refund_amount_minor": 0,
        "indirect_tax_minor": 0,
        "channel_fee_minor": 880,
        "fulfillment_cogs_minor": 1100,
        "fx_bank_fee_minor": 0,
        "promo_subsidy_minor": 0,
        "non_withdrawable_credit_minor": 0,
        "bank_net_received_minor": 19110,
        "reconciled_batches_count": 1,
        "cost_basis": "actual",
        "reconciliation_state": "reconciled",
        "overdue_receivable_days": 0,
        "medical_commission_minor": 0,
        "sub_category": "",
        "source_label": "airwallex-hk-20261230",
    }
    row.update(overrides)
    return row


def test_unconfigured_empty_state_never_fabricates_revenue():
    rep = compute_margin_report((), today=TODAY)
    assert rep.status == "unconfigured"
    assert rep.total_orders == 0
    assert rep.line_rail_groups == ()
    assert len(REVENUE_LINES) == 5
    assert {"trip_pass_apple_sbp", "trip_pass_web_airwallex_hk", "esim_web_hk", "hotel_liteapi_hk", "remote_concierge_hk", "audio_guide_apple_sbp"} <= set(DEFAULT_FEE_SCHEDULES)

    app, _store, _mg, clients = _setup_app()
    try:
        admin, _ = clients[Role.ADMIN]
        res = admin.get(margin_console.PATH)
        assert res.status_code == 200
        _assert_strict_csp(res)
        assert "Unconfigured Empty State" in res.text
        assert "五维费率基线参考表" in res.text
        sj = admin.get(margin_console.SUMMARY_JSON_PATH)
        assert sj.status_code == 200
        assert sj.json()["status"] == "unconfigured"
        assert sj.json()["total_orders"] == 0
    finally:
        for tc, _ in clients.values():
            tc.close()


def test_rbac_blocks_support_and_content_and_limits_schedule_updates_to_admin():
    app, store, _mg, clients = _setup_app()
    anon = TestClient(app, base_url=ORIGIN, follow_redirects=False)
    try:
        assert anon.get(margin_console.PATH).status_code == 401
        assert anon.get(margin_console.SUMMARY_JSON_PATH).status_code == 401

        for role, (tc, csrf) in clients.items():
            expected_read = 200 if role in MARGIN_READ_ROLES else 403
            assert tc.get(margin_console.PATH).status_code == expected_read, role
            assert tc.get(margin_console.SUMMARY_JSON_PATH).status_code == expected_read, role

            payload = json.dumps({"schema_version": "g2c-margin-snapshot.1", "rows": [_base_row()]})
            imp = tc.post(margin_console.IMPORT_PATH, data={"payload": payload, "reason": "daily sync", "csrf": csrf})
            assert imp.status_code == (303 if role in MARGIN_WRITE_ROLES else 403), role

            sched = tc.post(margin_console.SCHEDULES_PATH, data={
                "rail_code": "web_airwallex_hk",
                "legal_entity": "HK",
                "currency": "USD",
                "fee_bps": "285",
                "fixed_fee_minor": "30",
                "fx_spread_bps": "0",
                "unit_cogs_minor": "105",
                "effective_from": "2027-01-01",
                "reason": "negotiated tier",
                "csrf": csrf,
            })
            assert sched.status_code == (303 if role in MARGIN_SCHEDULE_ADMIN_ROLES else 403), role

        # Specifically verify SUPPORT is hard-excluded from P&L & bank data.
        assert Role.SUPPORT not in MARGIN_READ_ROLES
        assert Role.CONTENT not in MARGIN_READ_ROLES
        assert any(
            ev.action is AuditAction.MARGIN_SCHEDULE_UPDATE and ev.result is AuditResult.DENIED and ev.actor == "mg-ops"
            for ev in store.audit_events()
        )
    finally:
        anon.close()
        for tc, _ in clients.values():
            tc.close()


def test_five_lines_exact_minor_arithmetic_and_all_nine_anomalies():
    # Build rows covering all 5 revenue lines AND triggering all 9 anomaly rules cleanly!
    rows_raw = [
        # 1. trip_pass Apple SBP 15% healthy vs SBP breach (30% fee -> sbp_rate_breach + pending_external_reconciliation + cost_basis_estimated_only)
        _base_row(
            legal_entity="CN_GZ", revenue_line="trip_pass", rail_code="apple_iap_sbp",
            gross_amount_minor=10000, channel_fee_minor=3000, fulfillment_cogs_minor=1100,
            bank_net_received_minor=0, reconciled_batches_count=0,
            cost_basis="estimated", reconciliation_state="pending_settlement",
            source_label="asc-sbp-breach",
        ),
        # 2. trip_pass Web Airwallex HK clean reconciled (for SBP vs Web comparison)
        _base_row(
            legal_entity="HK", revenue_line="trip_pass", rail_code="web_airwallex_hk",
            gross_amount_minor=12000, channel_fee_minor=588, fulfillment_cogs_minor=880,
            bank_net_received_minor=11412, reconciled_batches_count=1,
            cost_basis="actual", reconciliation_state="reconciled",
            source_label="airwallex-hk-clean",
        ),
        # 3. esim HK: negative net margin + non_withdrawable_credit (credit_commingling_guard + negative_net_margin)
        _base_row(
            legal_entity="HK", revenue_line="esim", rail_code="web_airwallex_hk",
            gross_amount_minor=1999, refund_amount_minor=500, channel_fee_minor=120,
            fulfillment_cogs_minor=1200, promo_subsidy_minor=500,
            non_withdrawable_credit_minor=800,
            bank_net_received_minor=879, reconciled_batches_count=1,
            cost_basis="actual", reconciliation_state="reconciled",
            source_label="esim-promo-loss",
        ),
        # 4. hotel_commission US_NM L2 + overdue 65d -> us_nm_sot_boundary_breach + overdue_payout_receivable (critical)
        _base_row(
            legal_entity="US_NM", revenue_line="hotel_commission", rail_code="l2_supplier_sdk", mode="L2",
            gross_amount_minor=5000, channel_fee_minor=0, fulfillment_cogs_minor=0, fx_bank_fee_minor=100,
            bank_net_received_minor=0, reconciled_batches_count=0,
            overdue_receivable_days=65,
            cost_basis="actual", reconciliation_state="pending_settlement",
            source_label="us-hotel-sot-breach",
        ),
        # 5. remote_concierge CN_GZ cn_medical_escort with non-zero medical commission -> medical_commission_breach
        _base_row(
            legal_entity="CN_GZ", revenue_line="remote_concierge", rail_code="cn_alipay_wechat", mode="L4",
            currency="CNY", gross_amount_minor=30000, channel_fee_minor=180, fulfillment_cogs_minor=10000,
            bank_net_received_minor=29820, reconciled_batches_count=1,
            medical_commission_minor=500, sub_category="cn_medical_escort",
            cost_basis="actual", reconciliation_state="reconciled",
            source_label="cn-med-breach",
        ),
        # 6. audio_guide HK with settlement variance ($5.00 short -> settlement_variance)
        _base_row(
            legal_entity="HK", revenue_line="audio_guide", rail_code="web_airwallex_hk",
            gross_amount_minor=12990, channel_fee_minor=407, fulfillment_cogs_minor=50,
            bank_net_received_minor=12083, reconciled_batches_count=1,  # expected 12583 -> variance -500
            cost_basis="actual", reconciliation_state="reconciled",
            source_label="audio-hk-var",
        ),
    ]

    app, _store, _mg, clients = _setup_app()
    try:
        admin, csrf = clients[Role.ADMIN]
        payload = json.dumps({"schema_version": "g2c-margin-snapshot.1", "rows": rows_raw})
        res_imp = admin.post(margin_console.IMPORT_PATH, data={"payload": payload, "reason": "full 5-line audit", "csrf": csrf})
        assert res_imp.status_code == 303

        page = admin.get(margin_console.PATH)
        assert page.status_code == 200
        _assert_strict_csp(page)
        assert "mg-row-anomaly" in page.text
        assert "Trip Pass 通道净留存对比" in page.text
        assert "严禁直接将 CNY/HKD/USD 相加" in page.text

        summary = admin.get(margin_console.SUMMARY_JSON_PATH).json()
        assert summary["status"] == "snapshots"
        assert set(summary["currencies"]) == {"CNY", "USD"}
        found_codes = {a["anomaly_code"] for a in summary["anomalies"]}
        expected_all_9 = {
            "sbp_rate_breach",
            "us_nm_sot_boundary_breach",
            "medical_commission_breach",
            "negative_net_margin",
            "settlement_variance",
            "pending_external_reconciliation",
            "overdue_payout_receivable",
            "credit_commingling_guard",
            "cost_basis_estimated_only",
        }
        assert found_codes == expected_all_9

        # Verify exact integer math for Trip Pass HK Airwallex row: 12000 - 588 - 880 = 10532 (87.77%)
        # Verify non_withdrawable_credit_minor (800) is NOT added into USD net_margin_minor!
        usd_tot = summary["currency_totals"]["USD"]
        assert usd_tot["non_withdrawable_credit_minor"] == 800
        expected_usd_margin = (
            (10000 - 3000 - 1100)
            + (12000 - 588 - 880)
            + (1999 - 500 - 120 - 1200 - 500)
            + (5000 - 100)
            + (12990 - 407 - 50)
        )
        assert usd_tot["net_margin_minor"] == expected_usd_margin

        # Verify strict query filter allowlist and anomaly_only filter
        assert admin.get(margin_console.PATH, params={"entity": "HK", "anomaly_only": "1"}).status_code == 200
        assert admin.get(margin_console.PATH, params={"bogus": "1"}).status_code == 400
        assert admin.get(margin_console.PATH, params={"period": "999d"}).status_code == 400
        assert admin.get(margin_console.SUMMARY_JSON_PATH, params={"x": "1"}).status_code == 400
    finally:
        for tc, _ in clients.values():
            tc.close()


def test_illegal_entity_rail_and_pii_import_rejected_with_denied_audit():
    app, store, _mg, clients = _setup_app()
    try:
        admin, csrf = clients[Role.ADMIN]
        for bad_row in (
            _base_row(legal_entity="CN_GZ", rail_code="web_airwallex_hk"),
            _base_row(legal_entity="US_NM", rail_code="apple_iap_sbp"),
            _base_row(source_label="user@example.com"),
            _base_row(refund_amount_minor=999999),
            _base_row(gross_amount_minor=True),
        ):
            payload = json.dumps({"schema_version": "g2c-margin-snapshot.1", "rows": [bad_row]})
            res = admin.post(margin_console.IMPORT_PATH, data={"payload": payload, "reason": "bad batch", "csrf": csrf})
            assert res.status_code == 400
        denied = [
            ev for ev in store.audit_events()
            if ev.action is AuditAction.MARGIN_SNAPSHOT_IMPORT and ev.result is AuditResult.DENIED
        ]
        assert len(denied) == 5
    finally:
        for tc, _ in clients.values():
            tc.close()


def test_live_ops_margin_unix_socket_and_fail_closed_fallback():
    with tempfile.TemporaryDirectory(prefix="jt-mg-sock-", dir="/tmp") as tmp:
        sock_path = Path(tmp) / "margin.sock"
        srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        srv.bind(str(sock_path))
        srv.listen(2)

        def _serve_once():
            conn, _ = srv.accept()
            with conn:
                conn.recv(4096)
                resp = json.dumps({"outcome": "ok", "rows": [_base_row(orders_count=7)]}) + "\n"
                conn.sendall(resp.encode("utf-8"))

        t = threading.Thread(target=_serve_once, daemon=True)
        t.start()
        client = MarginClient(sock_path)
        app, _store, _mg, clients = _setup_app(client=client)
        try:
            admin, _ = clients[Role.ADMIN]
            sj = admin.get(margin_console.SUMMARY_JSON_PATH).json()
            assert sj["status"] == "live"
            assert sj["total_orders"] == 7
        finally:
            t.join(timeout=2)
            srv.close()
            # After configured socket closes, degrades cleanly without 500 to unavailable (distinct from unconfigured)!
            sj2 = clients[Role.ADMIN][0].get(margin_console.SUMMARY_JSON_PATH).json()
            assert sj2["status"] == "unavailable"
            html_down = clients[Role.ADMIN][0].get(margin_console.PATH)
            assert html_down.status_code == 200
            assert "实时通道暂不可用 (Unavailable)" in html_down.text
            for tc, _ in clients.values():
                tc.close()


def test_r2_p1_usd_fx_memo_currency_exponents_and_reconciled_batches_cap():
    # Verify ISO-4217 exponent scaling (0-decimal JPY/KRW, 2-decimal CNY/USD, 3-decimal KWD) in USD Equivalent Memo.
    raw_rows = [
        _base_row(currency="JPY", gross_amount_minor=10000, channel_fee_minor=0, fulfillment_cogs_minor=0,
                  bank_net_received_minor=10000, source_label="jpy-fx"),
        _base_row(currency="KRW", gross_amount_minor=100000, channel_fee_minor=0, fulfillment_cogs_minor=0,
                  bank_net_received_minor=100000, source_label="krw-fx"),
        _base_row(currency="KWD", gross_amount_minor=10000, channel_fee_minor=0, fulfillment_cogs_minor=0,
                  bank_net_received_minor=10000, source_label="kwd-fx"),
        _base_row(currency="CNY", gross_amount_minor=10000, channel_fee_minor=0, fulfillment_cogs_minor=0,
                  bank_net_received_minor=10000, source_label="cny-fx"),
    ]
    payload = json.dumps({
        "schema_version": "g2c-margin-snapshot.1",
        "fx_rates": {"JPY": "0.0067", "KRW": "0.00075", "KWD": "3.25", "CNY": "0.14"},
        "fx_as_of_date": "2026-12-30",
        "rows": raw_rows,
    })
    rows, fx_rates, fx_date = margin_console.validate_margin_snapshot_batch(payload)
    rep = margin_console.compute_margin_report(rows, fx_rates=fx_rates, fx_as_of_date=fx_date)
    assert rep.usd_equivalent_memo is not None
    # JPY 10,000 * 0.0067 = $67.00 (6700)
    # KRW 100,000 * 0.00075 = $75.00 (7500)
    # KWD 10.000 * 3.25 = $32.50 (3250)
    # CNY 100.00 * 0.14 = $14.00 (1400)
    # Total = $188.50 = 18850 USD cents!
    assert rep.usd_equivalent_memo["net_revenue_usd_minor"] == 18850
    assert rep.usd_equivalent_memo["net_margin_usd_minor"] == 18850

    # reconciled_batches_count cap matches 011_up.sql CHECK (<= 1_000_000) -> 1_000_001 returns 400!
    ok_batch = json.dumps({"schema_version": "g2c-margin-snapshot.1", "rows": [_base_row(reconciled_batches_count=1_000_000)]})
    assert len(margin_console.validate_margin_snapshot_batch(ok_batch)[0]) == 1
    bad_batch = json.dumps({"schema_version": "g2c-margin-snapshot.1", "rows": [_base_row(reconciled_batches_count=1_000_001)]})
    with pytest.raises(margin_console.MarginError, match="amount_out_of_range:reconciled_batches_count"):
        margin_console.validate_margin_snapshot_batch(bad_batch)


def test_r2_p2_margin_client_strict_rows_fx_memo_retention_and_mode_conflict():
    # 1. MarginClient.fetch_rows rejects null / non-list rows instead of treating as empty!
    with tempfile.TemporaryDirectory(prefix="jt-mg-null-", dir="/tmp") as tmp:
        sock_path = Path(tmp) / "margin.sock"
        srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        srv.bind(str(sock_path))
        srv.listen(2)

        def _serve_bad():
            for body in ({"outcome": "ok", "rows": None}, {"outcome": "ok"}):
                conn, _ = srv.accept()
                with conn:
                    conn.recv(4096)
                    conn.sendall((json.dumps(body) + "\n").encode("utf-8"))

        t = threading.Thread(target=_serve_bad, daemon=True)
        t.start()
        client = MarginClient(sock_path)
        try:
            with pytest.raises(margin_console.MarginUnavailable, match="malformed_rows"):
                client.fetch_rows("admin")
            with pytest.raises(margin_console.MarginUnavailable, match="malformed_rows"):
                client.fetch_rows("admin")
        finally:
            t.join(timeout=2)
            srv.close()

    # 2. Imported fx_rates retained for USD Equivalent Memo + mode conflict returns 409 with denied audit!
    app, store, _mg, clients = _setup_app()
    try:
        admin, csrf = clients[Role.ADMIN]
        imp_fx = json.dumps({
            "schema_version": "g2c-margin-snapshot.1",
            "fx_rates": {"JPY": "0.0067"},
            "fx_as_of_date": "2026-12-30",
            "rows": [
                _base_row(currency="JPY", gross_amount_minor=10000, channel_fee_minor=0,
                          fulfillment_cogs_minor=0, bank_net_received_minor=10000, mode="L3", source_label="jpy-live"),
            ],
        })
        assert admin.post(margin_console.IMPORT_PATH, data={"payload": imp_fx, "reason": "jpy close", "csrf": csrf}).status_code == 303
        sj = admin.get(margin_console.SUMMARY_JSON_PATH).json()
        assert sj["usd_equivalent_memo"]["net_margin_usd_minor"] == 6700
        assert "USD Equivalent Memo" in admin.get(margin_console.PATH).text

        # Same natural key with DIFFERENT mode ('L2' vs 'L3') -> 409 Conflict + DENIED audit!
        conflict_mode = json.dumps({
            "schema_version": "g2c-margin-snapshot.1",
            "rows": [
                _base_row(currency="JPY", gross_amount_minor=10000, channel_fee_minor=0,
                          fulfillment_cogs_minor=0, bank_net_received_minor=10000, mode="L2", source_label="jpy-live"),
            ],
        })
        assert admin.post(margin_console.IMPORT_PATH, data={"payload": conflict_mode, "reason": "bad mode", "csrf": csrf}).status_code == 409
        assert any(
            ev.action is AuditAction.MARGIN_SNAPSHOT_IMPORT and ev.result is AuditResult.DENIED
            and ev.margin_reason == "mode_immutable_on_upsert"
            for ev in store.audit_events()
        )
    finally:
        for tc, _ in clients.values():
            tc.close()
