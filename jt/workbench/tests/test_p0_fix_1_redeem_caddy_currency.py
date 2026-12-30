"""Regression & reproduction tests for P0-FIX-1 in jt-workbench & Caddyfile (#A01 P0-05, P0-06, P0-07)."""
from __future__ import annotations

from pathlib import Path
import re

from fastapi.testclient import TestClient

from jt.workbench import commerce_console, redeem_pages
from jt.workbench.app import ProxyEntry, create_app
from jt.workbench.auth import Auth
from jt.workbench.commerce_console import (
    CommerceOrderView,
    CommerceStore,
    _format_minor,
)
from jt.workbench.redeem_pages import (
    MerchantCredential,
    RedeemRateLimiter,
    RedeemStore,
    UNATTRIBUTED_CLIENT,
    VoucherRecord,
)
from jt.workbench.store import MemoryStore

FAST_ITERS = 100
ORIGIN = "https://jtadmin.go2china.space"
NOW = 1_798_500_000


def _extract_csrf(html_text: str) -> str:
    match = re.search(r'name="csrf"\s+value="([^"]+)"', html_text)
    assert match is not None, "missing csrf hidden field"
    return match.group(1)


def _make_proxy_app(redeem_store: RedeemStore, commerce_store: CommerceStore):
    app = create_app(
        Auth(MemoryStore()),
        proxy=ProxyEntry("jtadmin.go2china.space", lambda: None),
        demo_routes=False,
        commerce_store=commerce_store,
        redeem_store=redeem_store,
    )

    async def _unix_socket_wrapper(scope, receive, send):
        if scope["type"] == "http":
            scope = {**scope, "client": None, "scheme": "http"}
        await app(scope, receive, send)

    return _unix_socket_wrapper


def test_caddyfile_overwrites_x_real_ip_and_strips_spoofable_forwarded_headers():
    repo_root = Path(__file__).resolve().parents[3]
    caddyfile = (repo_root / "deploy" / "hk" / "Caddyfile").read_text(encoding="utf-8")
    match = re.search(r"jtadmin\.go2china\.space\s*\{(.*?)\n\}", caddyfile, flags=re.DOTALL)
    assert match is not None, "jtadmin.go2china.space block missing in Caddyfile"
    block = match.group(1)
    assert re.search(r"header_up\s+X-Real-IP\s+\{(?:remote_host|http\.request\.remote\.host)\}", block), block
    assert "header_up Host jtadmin.go2china.space" in block
    assert "header_up X-Forwarded-Proto https" in block
    assert "header_up -X-Forwarded-For" in block
    assert "header_up -X-Forwarded-Host" in block
    assert "header_up -Forwarded" in block


def test_caddyfile_production_api_go2china_space_site_block():
    """Audit #1 / §1.1: production api.go2china.space block with TLS, security headers, body limit, and timeouts."""
    repo_root = Path(__file__).resolve().parents[3]
    caddyfile = (repo_root / "deploy" / "hk" / "Caddyfile").read_text(encoding="utf-8")

    # Balanced braces across the whole Caddyfile.
    depth = 0
    for ch in caddyfile:
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            assert depth >= 0, "unmatched closing brace in Caddyfile"
    assert depth == 0, "unclosed brace in Caddyfile"

    # Ordering: api-beta -> api -> jtadmin (keeps jtadmin final for install.sh append-only contract).
    idx_beta = caddyfile.index("\napi-beta.go2china.space {\n")
    idx_prod = caddyfile.index("\napi.go2china.space {\n")
    idx_admin = caddyfile.index("\njtadmin.go2china.space {\n")
    assert idx_beta < idx_prod < idx_admin

    # Simulate deploy/hk/jt-workbench/install.sh append-only check against CJ-only prefix.
    raw = caddyfile.encode("utf-8")
    admin_header = b"\njtadmin.go2china.space {\n"
    cj_only_prefix = raw[: raw.index(admin_header)] + b"\n"
    assert admin_header not in cj_only_prefix
    assert raw.startswith(cj_only_prefix.rstrip(b"\n") + b"\n" + admin_header)
    assert raw.count(admin_header) == 1

    match = re.search(r"\napi\.go2china\.space\s*\{(.*?)\n\}", caddyfile, flags=re.DOTALL)
    assert match is not None, "api.go2china.space block missing in Caddyfile"
    block = match.group(1)

    # TLS ACME Let's Encrypt parity with api-beta / jtadmin.
    assert "issuer acme" in block
    assert "https://acme-v02.api.letsencrypt.org/directory" in block

    # Request body limit, response security headers, and server fingerprint removal.
    assert re.search(r"request_body\s*\{\s*max_size\s+10MB\s*\}", block), block
    assert 'Strict-Transport-Security "max-age=31536000"' in block
    assert 'X-Content-Type-Options "nosniff"' in block
    assert 'X-Frame-Options "DENY"' in block
    assert 'Referrer-Policy "no-referrer"' in block
    assert "\n\t\t-Server\n" in block

    # Upstream proxy to actual HK API listener api:8765 with SSE flush and bounded transport timeouts.
    assert "reverse_proxy api:8765 {" in block
    assert "api:8000" not in block
    assert "flush_interval -1" in block
    assert "header_up X-Forwarded-Proto https" in block
    assert re.search(r"header_up\s+X-Real-IP\s+\{(?:remote_host|http\.request\.remote\.host)\}", block), block
    assert "header_up -Forwarded" in block
    assert "dial_timeout 10s" in block
    assert "response_header_timeout 300s" in block

    # Preserve Caddy single-hop X-Forwarded-For for login_throttle / extract_client_ip; keep beta content103 isolated.
    assert "trusted_proxies" not in block
    assert "-X-Forwarded-For" not in block
    assert "internal-103" not in block
    assert "content103" not in block


def test_redeem_rate_limiter_never_evicts_active_buckets_and_isolates_unknown_merchants():
    clock = {"t": 100.0}
    limiter = RedeemRateLimiter(
        per_pair_limit=2,
        per_merchant_limit=4,
        per_client_limit=100,
        window_seconds=60.0,
        max_keys=3,
        monotonic=lambda: clock["t"],
    )
    store = RedeemStore(
        configured=True,
        merchants=(
            MerchantCredential.create("gz_victim_01", "Victim Shop", "246810", iterations=FAST_ITERS),
            MerchantCredential.create("gz_peer_02", "Peer Shop", "135790", iterations=FAST_ITERS),
        ),
        vouchers=(
            VoucherRecord("A7K9P2", "gz_victim_01", "co_v1", "Tea"),
            VoucherRecord("B8L0Q3", "gz_peer_02", "co_v2", "Silk"),
        ),
        rate_limiter=limiter,
        dummy_iterations=FAST_ITERS,
    )

    # 1) Exhaust victim's per_merchant_limit=4 from 2 IPs.
    for ip_idx in range(2):
        for _ in range(2):
            res = store.redeem(
                merchant_id_raw="gz_victim_01",
                voucher_code_raw="A7K9P2",
                merchant_pin_raw="000000",
                client_key=f"198.51.100.{ip_idx + 1}",
            )
            assert res.http_status == 401
    blocked = store.redeem(
        merchant_id_raw="gz_victim_01",
        voucher_code_raw="A7K9P2",
        merchant_pin_raw="000000",
        client_key="198.51.100.3",
    )
    assert blocked.http_status == 429

    # 2) Flood with 20 bogus valid-format merchant_ids from spoofed IPs -> MUST NOT allocate merchant buckets or evict gz_victim_01!
    for i in range(20):
        store.redeem(
            merchant_id_raw=f"fake_shop_{i:04d}",
            voucher_code_raw="A7K9P2",
            merchant_pin_raw="000000",
            client_key=f"203.0.113.{i + 10}",
        )
    assert "gz_victim_01" in limiter._merchant_hits
    assert not any(k.startswith("fake_shop_") for k in limiter._merchant_hits)

    # Victim MUST still be rate-limited (LRU eviction bypass defeated!).
    still_blocked = store.redeem(
        merchant_id_raw="gz_victim_01",
        voucher_code_raw="A7K9P2",
        merchant_pin_raw="000000",
        client_key="198.51.100.4",
    )
    assert still_blocked.http_status == 429

    # 3) Direct limiter saturation with live unexpired buckets fails closed (no eviction of active buckets).
    direct = RedeemRateLimiter(per_pair_limit=5, per_merchant_limit=5, per_client_limit=5, window_seconds=60.0, max_keys=2, monotonic=lambda: clock["t"])
    assert direct.try_acquire_attempt("198.51.100.1", "shop_a") is not None
    assert direct.try_acquire_attempt("198.51.100.2", "shop_b") is not None
    assert direct.try_acquire_attempt("198.51.100.3", "shop_c") is None
    assert "shop_a" in direct._merchant_hits
    assert "shop_b" in direct._merchant_hits
    assert "shop_c" not in direct._merchant_hits

    # After TTL window expires, new keys succeed cleanly.
    clock["t"] = 200.0
    assert direct.try_acquire_attempt("198.51.100.3", "shop_c") is not None


def test_missing_proxy_ip_header_does_not_lock_out_all_legitimate_merchants():
    commerce = CommerceStore(
        configured=True,
        orders=(
            CommerceOrderView(
                order_id="co_legit_01", user_ref="usr:1", legal_entity="CN_GZ", mode="L4",
                mor_entity="G2C_CN_GZ", supplier_id="local_direct", supplier_order_id=None,
                product_type="voucher", gross_amount_minor=5000, currency="CNY",
                payment_status="PAID", fulfillment_status="CONFIRMED", refund_status="NONE",
            ),
        ),
    )
    redeem = RedeemStore(
        configured=True,
        merchants=(
            MerchantCredential.create("gz_legit_01", "Legit Shop", "246810", iterations=FAST_ITERS),
        ),
        vouchers=(VoucherRecord("A7K9P2", "gz_legit_01", "co_legit_01", "Tailor Deposit"),),
        commerce_store=commerce,
        rate_limiter=RedeemRateLimiter(per_pair_limit=3, per_merchant_limit=10, per_client_limit=3),
        dummy_iterations=FAST_ITERS,
    )
    app = _make_proxy_app(redeem, commerce)

    # Attacker sends bad requests WITHOUT X-Real-IP on attacker's session -> gets rate limited on attacker session.
    with TestClient(app, base_url=ORIGIN, follow_redirects=False) as attacker:
        csrf_a = _extract_csrf(attacker.get(redeem_pages.PATH, headers={"x-forwarded-proto": "https"}).text)
        for _ in range(3):
            r = attacker.post(
                redeem_pages.PATH,
                data={"merchant_id": "fake_unknown_01", "voucher_code": "ZZZZZZ", "merchant_pin": "000000", "idempotency_key": "", "csrf": csrf_a},
                headers={"Origin": ORIGIN, "x-forwarded-proto": "https"},
            )
            assert r.status_code == 401
        r_429 = attacker.post(
            redeem_pages.PATH,
            data={"merchant_id": "fake_unknown_01", "voucher_code": "ZZZZZZ", "merchant_pin": "000000", "idempotency_key": "", "csrf": csrf_a},
            headers={"Origin": ORIGIN, "x-forwarded-proto": "https"},
        )
        assert r_429.status_code == 429

    # Legitimate merchant on separate browser WITHOUT X-Real-IP MUST NOT be globally locked out!
    with TestClient(app, base_url=ORIGIN, follow_redirects=False) as legit:
        csrf_l = _extract_csrf(legit.get(redeem_pages.PATH, headers={"x-forwarded-proto": "https"}).text)
        ok = legit.post(
            redeem_pages.PATH,
            data={"merchant_id": "gz_legit_01", "voucher_code": "A7K9P2", "merchant_pin": "246810", "idempotency_key": "legit-1", "csrf": csrf_l},
            headers={"Origin": ORIGIN, "x-forwarded-proto": "https"},
        )
        assert ok.status_code == 200
        assert "核销成功" in ok.text


def test_trusted_store_ip_resists_external_per_merchant_dos_and_replay_checks_live_dispute():
    commerce = CommerceStore(
        configured=True,
        orders=(
            CommerceOrderView(
                order_id="co_store_01", user_ref="usr:1", legal_entity="CN_GZ", mode="L4",
                mor_entity="G2C_CN_GZ", supplier_id="local_direct", supplier_order_id=None,
                product_type="voucher", gross_amount_minor=5000, currency="CNY",
                payment_status="PAID", fulfillment_status="CONFIRMED", refund_status="NONE",
            ),
            CommerceOrderView(
                order_id="co_store_02", user_ref="usr:2", legal_entity="CN_GZ", mode="L4",
                mor_entity="G2C_CN_GZ", supplier_id="local_direct", supplier_order_id=None,
                product_type="voucher", gross_amount_minor=5000, currency="CNY",
                payment_status="PAID", fulfillment_status="CONFIRMED", refund_status="NONE",
            ),
        ),
    )
    redeem = RedeemStore(
        configured=True,
        merchants=(MerchantCredential.create("gz_store_01", "Store", "246810", iterations=FAST_ITERS),),
        vouchers=(
            VoucherRecord("A7K9P2", "gz_store_01", "co_store_01", "Order 1"),
            VoucherRecord("C9M1R4", "gz_store_01", "co_store_02", "Order 2"),
        ),
        commerce_store=commerce,
        rate_limiter=RedeemRateLimiter(per_pair_limit=5, per_merchant_limit=4, per_client_limit=15),
        clock=lambda: float(NOW),
        dummy_iterations=FAST_ITERS,
    )

    # 1) Legitimate store IP redeems voucher 1 with valid PIN -> store IP becomes trusted for gz_store_01.
    r1 = redeem.redeem(
        merchant_id_raw="gz_store_01", voucher_code_raw="A7K9P2",
        merchant_pin_raw="246810", idempotency_key_raw="idem-1", client_key="198.51.100.77",
    )
    assert r1.http_status == 200 and r1.outcome == "redeemed"

    # 2) External attackers exhaust per_merchant_limit=4 from other IPs.
    for idx in range(4):
        bad = redeem.redeem(
            merchant_id_raw="gz_store_01", voucher_code_raw="C9M1R4",
            merchant_pin_raw="000000", client_key=f"203.0.113.{idx + 1}",
        )
        assert bad.http_status == 401
    assert redeem.redeem(
        merchant_id_raw="gz_store_01", voucher_code_raw="C9M1R4",
        merchant_pin_raw="000000", client_key="203.0.113.99",
    ).http_status == 429

    # 3) Store's verified IP MUST still be able to redeem voucher 2!
    r2 = redeem.redeem(
        merchant_id_raw="gz_store_01", voucher_code_raw="C9M1R4",
        merchant_pin_raw="246810", idempotency_key_raw="idem-2", client_key="198.51.100.77",
    )
    assert r2.http_status == 200 and r2.outcome == "redeemed"

    # 4) Order 1 later enters REFUNDING -> replaying idem-1 MUST surface 409 conflict_frozen, NOT stale 200 idempotent_replay!
    commerce.add_order(
        CommerceOrderView(
            order_id="co_store_01", user_ref="usr:1", legal_entity="CN_GZ", mode="L4",
            mor_entity="G2C_CN_GZ", supplier_id="local_direct", supplier_order_id=None,
            product_type="voucher", gross_amount_minor=5000, currency="CNY",
            payment_status="REFUNDING", fulfillment_status="REFUNDING", refund_status="REFUNDING",
        )
    )
    replay_after_refund = redeem.redeem(
        merchant_id_raw="gz_store_01", voucher_code_raw="A7K9P2",
        merchant_pin_raw="246810", idempotency_key_raw="idem-1", client_key="198.51.100.77",
    )
    assert replay_after_refund.http_status == 409
    assert replay_after_refund.outcome == "conflict_frozen"
    assert commerce.is_order_dispute_frozen("co_store_01")


def test_commerce_console_format_minor_iso4217_precision():
    assert _format_minor(15000, "JPY") == "JPY 15,000"
    assert _format_minor(-50000, "KRW") == "-KRW 50,000"
    assert _format_minor(350000, "VND") == "VND 350,000"
    assert _format_minor(12500, "KWD") == "KWD 12.500"
    assert _format_minor(-750, "BHD") == "-BHD 0.750"
    assert _format_minor(1005, "OMR") == "OMR 1.005"
    assert _format_minor(1990, "USD") == "USD 19.90"
    assert _format_minor(-123450, "CNY") == "-CNY 1,234.50"

    # Cross-check parity with backend ISO-4217 tables.
    from cj_api.commerce.currency import THREE_DECIMAL_CURRENCIES, ZERO_DECIMAL_CURRENCIES

    assert commerce_console.ZERO_DECIMAL_CURRENCIES == ZERO_DECIMAL_CURRENCIES
    assert commerce_console.THREE_DECIMAL_CURRENCIES == THREE_DECIMAL_CURRENCIES


def test_c02_pause_requires_order_service_persistence_and_readback_readonly_disabled():
    """Codex C02: Read-only stores disable pause controls (503 fail-closed); write must pass readback."""
    from fastapi.testclient import TestClient
    from jt.workbench.auth import Role
    from jt.workbench.commerce_console import CommerceUnconfiguredError
    from jt.workbench.tests.test_commerce_console import ORIGIN, _login_session, _make_auth

    # 1) Read-only store (configured=True, no on_pause_change / read_pause_state) MUST disable buttons & return 503!
    mem, auth = _make_auth()
    readonly_store = CommerceStore(configured=True)
    assert readonly_store.pause_configured is False
    app = create_app(auth, commerce_store=readonly_store)
    with TestClient(app, base_url=ORIGIN, follow_redirects=False) as client:
        csrf = _login_session(client, mem, Role.ADMIN)
        page = client.get(commerce_console.PATH)
        assert page.status_code == 200
        assert "只读仓储模式" in page.text
        assert " disabled>" in page.text or " disabled" in page.text
        resp = client.post(
            commerce_console.PAUSE_PATH,
            data={"scope_type": "category", "scope_key": "esim", "paused": "1", "reason": "readonly test", "csrf": csrf},
            headers={"Origin": ORIGIN},
        )
        assert resp.status_code == 503
        assert "只读仓储" in resp.text
        assert readonly_store.is_category_paused("esim") is False

    # 2) Write-only callback WITHOUT read_pause_state OR unconfigured store MUST ALSO fail closed!
    write_only = CommerceStore(configured=True, on_pause_change=lambda *_args: None, read_pause_state=None)
    assert write_only.pause_configured is False
    unconfigured_with_cbs = CommerceStore(
        configured=False,
        on_pause_change=lambda *_args: None,
        read_pause_state=lambda *_args: True,
    )
    assert unconfigured_with_cbs.pause_configured is False
    try:
        write_only.set_pause_state(
            scope_type="category", scope_key="esim", paused=True, reason="no readback", actor="ops", timestamp=NOW,
        )
        raise AssertionError("expected CommerceUnconfiguredError when read_pause_state is missing")
    except CommerceUnconfiguredError:
        pass
    assert write_only.is_category_paused("esim") is False

    # 3) Write succeeds, but readback returns mismatched value or raises -> 503 fail-closed, local state NOT flipped!
    persisted: dict[tuple[str, str], bool] = {}
    readback_mode = {"mode": "mismatch"}

    def persist(st: str, sk: str, paused: bool, _reason: str, _actor: str) -> None:
        persisted[(st, sk)] = paused

    def readback(st: str, sk: str) -> bool | None:
        if readback_mode["mode"] == "mismatch":
            return not persisted.get((st, sk), False)
        if readback_mode["mode"] == "raise":
            raise RuntimeError("readback db timeout")
        return persisted.get((st, sk))

    mem2, auth2 = _make_auth()
    live_store = CommerceStore(configured=True, on_pause_change=persist, read_pause_state=readback)
    assert live_store.pause_configured is True
    app2 = create_app(auth2, commerce_store=live_store)
    with TestClient(app2, base_url=ORIGIN, follow_redirects=False) as client2:
        csrf2 = _login_session(client2, mem2, Role.OPS)
        bad_rb = client2.post(
            commerce_console.PAUSE_PATH,
            data={"scope_type": "supplier", "scope_key": "esim_access", "paused": "1", "reason": "mismatch test", "csrf": csrf2},
            headers={"Origin": ORIGIN},
        )
        assert bad_rb.status_code == 503
        assert "回读校验未通过" in bad_rb.text
        assert live_store.is_supplier_paused("esim_access") is False
        assert live_store.recent_audit(1)[0].outcome == "readback_mismatch"

        readback_mode["mode"] = "raise"
        err_rb = client2.post(
            commerce_console.PAUSE_PATH,
            data={"scope_type": "supplier", "scope_key": "esim_access", "paused": "1", "reason": "err test", "csrf": csrf2},
            headers={"Origin": ORIGIN},
        )
        assert err_rb.status_code == 503
        assert live_store.is_supplier_paused("esim_access") is False
        assert live_store.recent_audit(1)[0].outcome == "readback_failed"

        # 4) Matching persistence + readback -> 303 success and state flips!
        readback_mode["mode"] = "ok"
        ok_rb = client2.post(
            commerce_console.PAUSE_PATH,
            data={"scope_type": "supplier", "scope_key": "esim_access", "paused": "1", "reason": "verified pause", "csrf": csrf2},
            headers={"Origin": ORIGIN},
        )
        assert ok_rb.status_code == 303
        assert live_store.is_supplier_paused("esim_access") is True
        assert live_store.recent_audit(1)[0].outcome == "success"


def test_c05_three_ledger_reconciliation_forbids_zero_equals_zero_fake_balance():
    """Codex C05: Missing external settlement batches / unreconciled statements show pending_external_reconciliation, NEVER 对账平衡."""
    from decimal import Decimal
    from fastapi.testclient import TestClient
    from jt.workbench.auth import Role
    from jt.workbench.commerce_console import (
        CommissionLedgerView,
        SettlementBatchView,
        compute_reconciliations,
    )
    from jt.workbench.tests.test_commerce_console import ORIGIN, _login_session, _make_auth

    order_no_batch = CommerceOrderView(
        order_id="co_us_pending_01", user_ref="usr:u1", legal_entity="US_NM", mode="L1",
        mor_entity="Trip.com", supplier_id="tripcom_affiliate", supplier_order_id=None,
        product_type="flight", gross_amount_minor=42000, currency="USD",
        payment_status="UNPAID", fulfillment_status="QUOTED", refund_status="NONE",
        created_at=NOW, updated_at=NOW,
    )
    comm_est = CommissionLedgerView(
        entry_id="cl_est_01", order_id="co_us_pending_01", contract_version="v1",
        sub_id="a" * 24, eligible_base_minor=42000, currency="USD",
        expected_commission_minor=1500, confirmed_commission_minor=None,
        status="estimated", created_at=NOW,
    )
    # 1) 0 confirmed_cash == 0 net_received with NO settlement batches -> MUST be pending_external_reconciliation!
    recons_pending = compute_reconciliations((order_no_batch,), (comm_est,), ())
    assert len(recons_pending) == 1
    assert recons_pending[0].variance_minor == 0
    assert recons_pending[0].settlement_batches_count == 0
    assert recons_pending[0].reconciliation_status == "pending_external_reconciliation"

    mem, auth = _make_auth()
    store_pending = CommerceStore(configured=True, orders=(order_no_batch,), commissions=(comm_est,), settlements=())
    app = create_app(auth, commerce_store=store_pending)
    with TestClient(app, base_url=ORIGIN, follow_redirects=False) as client:
        _login_session(client, mem, Role.ADMIN)
        html = client.get(commerce_console.PATH).text
        assert "待外部核账" in html
        assert "pending_external_reconciliation" in html
        assert "对账平衡" not in html

    # 2) Unreconciled settlement batch (reconciled_at=None) matching confirmed_cash -> STILL pending_external_reconciliation!
    order_hk = CommerceOrderView(
        order_id="co_hk_01", user_ref="usr:u2", legal_entity="HK", mode="L3",
        mor_entity="G2C_HK", supplier_id="esim_access", supplier_order_id="sup_1",
        product_type="esim", gross_amount_minor=1800, currency="USD",
        payment_status="PAID", fulfillment_status="CONFIRMED", refund_status="NONE",
        created_at=NOW, updated_at=NOW,
    )
    comm_pay = CommissionLedgerView(
        entry_id="cl_pay_01", order_id="co_hk_01", contract_version="v1",
        sub_id="b" * 24, eligible_base_minor=1800, currency="USD",
        expected_commission_minor=500, confirmed_commission_minor=500,
        status="payable", created_at=NOW,
    )
    unreconciled_batch = SettlementBatchView(
        batch_id="sb_unrec", receiving_entity="HK", payout_channel="stripe_hk",
        gross_payout_minor=500, currency="USD", fx_rate=Decimal("1.0"),
        bank_fee_minor=0, net_received_minor=500, statement_ref="STMT-UNREC-1",
        reconciled_at=None, created_at=NOW,
    )
    r_unrec = compute_reconciliations((order_hk,), (comm_pay,), (unreconciled_batch,))
    assert r_unrec[0].variance_minor == 0
    assert r_unrec[0].reconciliation_status == "pending_external_reconciliation"

    # 3) Reconciled settlement batch (reconciled_at != None) matching confirmed_cash -> balanced (对账平衡)!
    reconciled_batch = SettlementBatchView(
        batch_id="sb_rec", receiving_entity="HK", payout_channel="stripe_hk",
        gross_payout_minor=500, currency="USD", fx_rate=Decimal("1.0"),
        bank_fee_minor=0, net_received_minor=500, statement_ref="STMT-REC-1",
        reconciled_at=NOW, created_at=NOW,
    )
    r_ok = compute_reconciliations((order_hk,), (comm_pay,), (reconciled_batch,))
    assert r_ok[0].variance_minor == 0
    assert r_ok[0].reconciled_batches_count == 1
    assert r_ok[0].reconciliation_status == "balanced"

    mem2, auth2 = _make_auth()
    store_ok = CommerceStore(configured=True, orders=(order_hk,), commissions=(comm_pay,), settlements=(reconciled_batch,))
    app2 = create_app(auth2, commerce_store=store_ok)
    with TestClient(app2, base_url=ORIGIN, follow_redirects=False) as client2:
        _login_session(client2, mem2, Role.ADMIN)
        html2 = client2.get(commerce_console.PATH).text
        assert "对账平衡" in html2
        assert "待外部核账" not in html2
