"""Tests for ADR-0018 Commerce console (`/admin/commerce`) & merchant portal (`/redeem`) — Wave C4b #3631."""

from __future__ import annotations

import asyncio
import base64
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
import hashlib
from html.parser import HTMLParser
from pathlib import Path
import re
import threading
import time

from fastapi.testclient import TestClient
import httpx
import pytest

from jt.workbench import commerce_console, pages, redeem_pages
from jt.workbench.app import SESSION_COOKIE, ProxyEntry, create_app
from jt.workbench.auth import Auth
from jt.workbench.commerce_console import (
    UNKNOWN_ENTITY,
    CommerceError,
    CommerceOrderView,
    CommerceStore,
    CommissionLedgerView,
    SettlementBatchView,
    compute_reconciliations,
    mask_user_ref,
    scrub_pii,
)
from jt.workbench.redeem_pages import (
    REDEEM_CSRF_COOKIE,
    UNATTRIBUTED_CLIENT,
    VAGUE_AUTH_ERROR,
    RATE_LIMIT_ERROR,
    MerchantCredential,
    RedeemRateLimiter,
    RedeemStore,
    VoucherRecord,
)
from jt.workbench.security import new_token, token_digest
from jt.workbench.store import Account, MemoryStore, Role, Session


ORIGIN = "https://127.0.0.1:8443"
NOW = 1_798_100_000  # 2026-12-25 UTC+8
WORKBENCH_DIR = Path(__file__).resolve().parents[1]
FAST_ITERS = 1_000  # keep unit tests fast while exercising real PBKDF2-HMAC-SHA256 + compare_digest


class _CsrfParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.tokens: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr_map = dict(attrs)
        if tag == "input" and attr_map.get("name") == "csrf" and attr_map.get("value"):
            self.tokens.append(attr_map["value"])


def _extract_csrf(html_text: str) -> str:
    parser = _CsrfParser()
    parser.feed(html_text)
    assert parser.tokens, "expected csrf hidden field"
    return parser.tokens[0]


def _make_auth() -> tuple[MemoryStore, Auth]:
    mem = MemoryStore()
    auth = Auth(mem, clock=lambda: NOW, monotonic=lambda: NOW)
    return mem, auth


def _login_session(client: TestClient, mem: MemoryStore, role: Role, username: str | None = None) -> str:
    uname = username or f"u_{role.value}"
    mem.save_account(Account(uname, role))
    tok, csrf = new_token(), new_token()
    mem.save_session(token_digest(tok), Session(uname, role, csrf, NOW + 7200, NOW + 900))
    client.cookies.set(SESSION_COOKIE, tok)
    return csrf


def _assert_csp_and_no_inline(response) -> None:
    csp = response.headers["content-security-policy"]
    assert "default-src 'none'" in csp
    assert "'unsafe-inline'" not in csp
    assert "script-src" not in csp
    assert "<script" not in response.text.lower()
    assert re.search(r"\sstyle\s*=", response.text, re.IGNORECASE) is None
    m = re.search(r"<style>(.*?)</style>", response.text, re.DOTALL)
    assert m is not None
    expected = base64.b64encode(hashlib.sha256(m.group(1).encode("utf-8")).digest()).decode()
    assert f"style-src 'sha256-{expected}'" in csp
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert "viewport-fit=cover" in response.text


def _sample_commerce_store(*, on_pause_change=None, read_pause_state=None) -> CommerceStore:
    orders = (
        CommerceOrderView(
            order_id="co_hk_esim_001",
            user_ref="guest@example.com",  # PII intentionally injected to verify masking
            legal_entity="HK",
            mode="L3",
            mor_entity="G2C_HK",
            supplier_id="esim_access",
            supplier_order_id="sup_ea_1001",
            product_type="esim",
            gross_amount_minor=1800,
            currency="USD",
            payment_status="PAID",
            fulfillment_status="CONFIRMED",
            refund_status="NONE",
            trip_id="trip_sh_01",
            created_at=NOW - 3600,
            updated_at=NOW - 300,
            notes="Passport E12345678 DOB: 1991-04-12 card 4111 1111 1111 1111 CVV: 842 phone +86 138 0013 8000",
        ),
        CommerceOrderView(
            order_id="co_hk_hotel_002",
            user_ref="usr:opaque-002",
            legal_entity="HK",
            mode="L2",
            mor_entity="Nuitee",
            supplier_id="nuitee_liteapi",
            supplier_order_id="sup_nt_2002",
            product_type="hotel",
            gross_amount_minor=25000,
            currency="USD",
            payment_status="REFUNDED",
            fulfillment_status="REFUNDED",
            refund_status="REFUNDED",
            trip_id="trip_sh_02",
            created_at=NOW - 7200,
            updated_at=NOW - 200,
            notes="Guest requested refund <script>alert(1)</script>",
        ),
        CommerceOrderView(
            order_id="co_hk_transfer_003",
            user_ref="usr:opaque-003",
            legal_entity="HK",
            mode="L2",
            mor_entity="Mozio",
            supplier_id="mozio",
            supplier_order_id="sup_mz_3003",
            product_type="transfer",
            gross_amount_minor=6500,
            currency="USD",
            payment_status="PAID",
            fulfillment_status="CONFIRMED",
            refund_status="NONE",
            trip_id="trip_sh_02",
            created_at=NOW - 7000,
            updated_at=NOW - 100,
            notes="Airport pickup linked to trip_sh_02",
        ),
        CommerceOrderView(
            order_id="co_cn_unknown_004",
            user_ref="13912345678",
            legal_entity="CN_GZ",
            mode="L3",
            mor_entity="G2C_CN_GZ",
            supplier_id="sf_express_domestic",
            supplier_order_id=None,
            product_type="luggage_delivery",
            gross_amount_minor=8900,
            currency="CNY",
            payment_status="PAID",
            fulfillment_status="UNKNOWN",
            refund_status="NONE",
            trip_id="trip_gz_01",
            created_at=NOW - 1800,
            updated_at=NOW - 50,
            notes="Timeout waiting supplier webhook",
        ),
        CommerceOrderView(
            order_id="co_cn_voucher_005",
            user_ref="usr:opaque-005",
            legal_entity="CN_GZ",
            mode="L4",
            mor_entity="Direct Merchant",
            supplier_id="local_direct",
            supplier_order_id="sup_ld_5005",
            product_type="voucher",
            gross_amount_minor=19800,
            currency="CNY",
            payment_status="PAID",
            fulfillment_status="CONFIRMED",
            refund_status="NONE",
            created_at=NOW - 600,
            updated_at=NOW - 40,
            notes="Dim sum set menu voucher",
        ),
        CommerceOrderView(
            order_id="co_cn_voucher_refunding_006",
            user_ref="usr:opaque-006",
            legal_entity="CN_GZ",
            mode="L4",
            mor_entity="Direct Merchant",
            supplier_id="local_direct",
            supplier_order_id="sup_ld_6006",
            product_type="voucher",
            gross_amount_minor=29800,
            currency="CNY",
            payment_status="REFUNDING",
            fulfillment_status="REFUNDING",
            refund_status="REFUNDING",
            created_at=NOW - 500,
            updated_at=NOW - 30,
            notes="Customer started refund",
        ),
        CommerceOrderView(
            order_id="co_us_aff_007",
            user_ref="usr:opaque-007",
            legal_entity="US_NM",
            mode="L1",
            mor_entity="Trip.com",
            supplier_id="tripcom_affiliate",
            supplier_order_id=None,
            product_type="flight",
            gross_amount_minor=42000,
            currency="USD",
            payment_status="UNPAID",
            fulfillment_status="QUOTED",
            refund_status="NONE",
            created_at=NOW - 400,
            updated_at=NOW - 20,
            notes="Affiliate deep-link quote",
        ),
    )
    commissions = (
        CommissionLedgerView(
            entry_id="cl_001", order_id="co_hk_esim_001", contract_version="v1",
            sub_id="a" * 24, eligible_base_minor=1800, currency="USD",
            expected_commission_minor=500, confirmed_commission_minor=500,
            status="payable", created_at=NOW - 250,
        ),
        CommissionLedgerView(
            entry_id="cl_002", order_id="co_hk_hotel_002", contract_version="v1",
            sub_id="b" * 24, eligible_base_minor=25000, currency="USD",
            expected_commission_minor=2000, confirmed_commission_minor=2000,
            status="locked", created_at=NOW - 240,
        ),
        CommissionLedgerView(
            entry_id="cl_002_rev", order_id="co_hk_hotel_002", contract_version="v1",
            sub_id="b" * 24, eligible_base_minor=-25000, currency="USD",
            expected_commission_minor=-2000, confirmed_commission_minor=-2000,
            status="reversed", adjustment_ref="cl_002", created_at=NOW - 180,
        ),
        CommissionLedgerView(
            entry_id="cl_003", order_id="co_hk_esim_001", contract_version="v1",
            sub_id="c" * 24, eligible_base_minor=1800, currency="USD",
            expected_commission_minor=1200, confirmed_commission_minor=1200,
            status="non_withdrawable_credit", created_at=NOW - 150,
        ),
        CommissionLedgerView(
            entry_id="cl_004", order_id="co_cn_voucher_refunding_006", contract_version="v1",
            sub_id="d" * 24, eligible_base_minor=29800, currency="CNY",
            expected_commission_minor=4500, confirmed_commission_minor=4500,
            status="locked", created_at=NOW - 120,
        ),
        CommissionLedgerView(
            entry_id="cl_005", order_id="co_us_aff_007", contract_version="v1",
            sub_id="e" * 24, eligible_base_minor=42000, currency="USD",
            expected_commission_minor=1500, confirmed_commission_minor=None,
            status="estimated", created_at=NOW - 100,
        ),
    )
    settlements = (
        SettlementBatchView(
            batch_id="sb_001", receiving_entity="HK", payout_channel="stripe_hk",
            gross_payout_minor=480, currency="USD", fx_rate=Decimal("1.0"),
            bank_fee_minor=30, net_received_minor=450, statement_ref="STMT-HK-20261225",
            reconciled_at=NOW - 60, created_at=NOW - 60,
        ),
    )
    return CommerceStore(
        configured=True,
        orders=orders,
        commissions=commissions,
        settlements=settlements,
        on_pause_change=on_pause_change,
        read_pause_state=read_pause_state,
        user_ref_hmac_key=b"test-commerce-hmac-key-000000001",
    )


def _sample_redeem_store(commerce_store: CommerceStore, *, clock=None, rate_limiter=None) -> RedeemStore:
    merchants = (
        MerchantCredential.create("gz_dimsum_01", "点都德试点店 <script>x</script>", "246810", iterations=FAST_ITERS),
        MerchantCredential.create("gz_tailor_02", "24h 裁缝试点店", "135790", iterations=FAST_ITERS),
    )
    vouchers = (
        VoucherRecord(
            voucher_code="A7K9P2",
            merchant_id="gz_dimsum_01",
            order_id="co_cn_voucher_005",
            title="双人早茶核销券 / Dim Sum Set",
            order_status="CONFIRMED",
        ),
        VoucherRecord(
            voucher_code="R9F4M1",
            merchant_id="gz_dimsum_01",
            order_id="co_cn_voucher_refunding_006",
            title="退款中测试券 / Refunding Voucher",
            order_status="REFUNDING",
        ),
        VoucherRecord(
            voucher_code="P3X8Z0",
            merchant_id="gz_dimsum_01",
            order_id="co_cn_partial_999",
            title="部分退款测试券 / Partial Refund Voucher",
            order_status="PARTIALLY_REFUNDED",
        ),
        VoucherRecord(
            voucher_code="D5W2Q7",
            merchant_id="gz_dimsum_01",
            order_id="co_cn_refunded_998",
            title="已退款测试券 / Refunded Voucher",
            order_status="REFUNDED",
        ),
        VoucherRecord(
            voucher_code="T1M6B4",
            merchant_id="gz_tailor_02",
            order_id="co_cn_tailor_777",
            title="24h 西装量体订金券",
            order_status="CONFIRMED",
        ),
    )
    return RedeemStore(
        configured=True,
        merchants=merchants,
        vouchers=vouchers,
        commerce_store=commerce_store,
        rate_limiter=rate_limiter or RedeemRateLimiter(per_pair_limit=4, per_merchant_limit=6, per_client_limit=10),
        clock=clock or (lambda: NOW),
    )


def test_admin_commerce_auth_and_rbac():
    mem, auth = _make_auth()
    commerce = _sample_commerce_store()
    app = create_app(auth, commerce_store=commerce)
    with TestClient(app, base_url=ORIGIN, follow_redirects=False) as client:
        assert client.get(commerce_console.PATH).status_code == 401
        assert client.get(f"{commerce_console.ORDER_DETAIL_PREFIX}/bad!id").status_code == 401
        assert client.post(
            commerce_console.PAUSE_PATH,
            data={"scope_type": "category", "scope_key": "esim", "paused": "1", "reason": "x", "csrf": "y"},
            headers={"Origin": ORIGIN},
        ).status_code == 401

        for denied_role in (Role.CONTENT, Role.OPERATOR, Role.REVIEWER):
            csrf = _login_session(client, mem, denied_role)
            assert client.get(commerce_console.PATH).status_code == 403
            assert f'href="{commerce_console.PATH}"' not in client.get("/").text
            assert client.get(f"{commerce_console.ORDER_DETAIL_PREFIX}/co_hk_esim_001").status_code == 403
            assert client.post(
                commerce_console.PAUSE_PATH,
                data={"scope_type": "category", "scope_key": "esim", "paused": "1", "reason": "test", "csrf": csrf},
                headers={"Origin": ORIGIN},
            ).status_code == 403

        for read_only_role in (Role.SUPPORT, Role.AUDITOR):
            csrf = _login_session(client, mem, read_only_role)
            res = client.get(commerce_console.PATH)
            assert res.status_code == 200
            _assert_csp_and_no_inline(res)
            assert client.get(f"{commerce_console.ORDER_DETAIL_PREFIX}/co_hk_esim_001").status_code == 200
            assert client.post(
                commerce_console.PAUSE_PATH,
                data={"scope_type": "category", "scope_key": "esim", "paused": "1", "reason": "test", "csrf": csrf},
                headers={"Origin": ORIGIN},
            ).status_code == 403

    # Proxy mode redirects unauthenticated visitors to /login (303) over unix-socket ASGI scope.
    mem2, auth2 = _make_auth()
    proxy_app = create_app(
        auth2,
        proxy=ProxyEntry("jtadmin.example.test", lambda: None),
        demo_routes=False,
    )

    async def _unix_socket_proxy(scope, receive, send):
        if scope["type"] == "http":
            scope = {**scope, "client": None, "scheme": "http"}
        await proxy_app(scope, receive, send)

    with TestClient(_unix_socket_proxy, base_url="https://jtadmin.example.test", follow_redirects=False) as pclient:
        res = pclient.get(commerce_console.PATH, headers={"x-forwarded-proto": "https"})
        assert res.status_code == 303
        assert res.headers["location"] == "/login"


def test_admin_commerce_unconfigured_empty_state_has_no_fake_orders():
    mem, auth = _make_auth()
    app = create_app(auth)  # defaults to unconfigured empty stores
    with TestClient(app, base_url=ORIGIN, follow_redirects=False) as client:
        _login_session(client, mem, Role.ADMIN)
        res = client.get(commerce_console.PATH)
        assert res.status_code == 200
        _assert_csp_and_no_inline(res)
        assert "Unconfigured Empty State" in res.text
        assert "绝不伪造任何真实生产订单" in res.text
        assert "co_hk_esim_001" not in res.text
        assert "共 0 单" in res.text


def test_admin_commerce_reconciliation_anomalies_filters_xss_and_pii():
    mem, auth = _make_auth()
    commerce = _sample_commerce_store()
    app = create_app(auth, commerce_store=commerce)
    with TestClient(app, base_url=ORIGIN, follow_redirects=False) as client:
        _login_session(client, mem, Role.ADMIN)
        res = client.get(commerce_console.PATH)
        assert res.status_code == 200
        _assert_csp_and_no_inline(res)

        # Three-ledger reconciliation isolates non_withdrawable_credit & flags variance.
        hk_recon = [
            r for r in compute_reconciliations(
                commerce._orders.values(), commerce._commissions, commerce._settlements, entity_filter="HK"
            )
            if r.currency == "USD"
        ][0]
        assert hk_recon.commission_confirmed_cash_minor == 500  # cl_002 + cl_002_rev cancel out; credit excluded
        assert hk_recon.non_withdrawable_credit_minor == 1200
        assert hk_recon.settlement_net_received_minor == 450
        assert hk_recon.variance_minor == -50

        assert "USD 12.00" in res.text
        assert "-USD 0.50" in res.text
        assert "存在差异" in res.text
        assert "不可提现上游信用" in res.text

        # Cross-order anomalies rendered cleanly.
        assert "UNKNOWN 超时待核实" in res.text
        assert "co_cn_unknown_004" in res.text
        assert "航班/酒店变动 · 关联接机异常" in res.text
        assert "co_hk_transfer_003" in res.text
        assert "co_hk_hotel_002" in res.text

        # XSS escaped in notes & query strings.
        assert "<script>alert(1)</script>" not in res.text
        # PII scrubbed everywhere (list + detail).
        detail = client.get(f"{commerce_console.ORDER_DETAIL_PREFIX}/co_hk_esim_001")
        assert detail.status_code == 200
        _assert_csp_and_no_inline(detail)
        for body in (res.text, detail.text):
            for secret in (
                "guest@example.com",
                "E12345678",
                "1991-04-12",
                "4111 1111 1111 1111",
                "842",
                "+86 138 0013 8000",
                "13912345678",
            ):
                assert secret not in body, f"leaked PII {secret!r}"
        assert "[已脱敏证件]" in detail.text
        assert "[已脱敏出生日期]" in detail.text
        assert "[已脱敏卡号]" in detail.text
        assert "[已脱敏安全码]" in detail.text
        assert "[已脱敏电话]" in detail.text

        # Filters work cleanly & reject bogus params.
        cn_only = client.get(commerce_console.PATH, params={"entity": "CN_GZ", "mode": "L3", "status": "UNKNOWN"})
        assert cn_only.status_code == 200
        assert "co_cn_unknown_004" in cn_only.text
        assert "co_hk_esim_001" not in cn_only.text
        for qs in ("?entity=JP", "?mode=L9", "?status=BOGUS", "?extra=1", "?entity=HK&entity=CN_GZ"):
            assert client.get(commerce_console.PATH + qs).status_code == 400
        assert client.get(f"{commerce_console.ORDER_DETAIL_PREFIX}/bad!id").status_code == 400
        assert client.get(f"{commerce_console.ORDER_DETAIL_PREFIX}/co_missing_999").status_code == 404


def test_pause_new_sales_csrf_callback_and_read_refund_unaffected():
    calls: list[tuple[str, str, bool, str, str]] = []
    persisted: dict[tuple[str, str], bool] = {}
    should_fail = {"flag": False}

    def hook(scope_type: str, scope_key: str, paused: bool, reason: str, actor: str) -> None:
        if should_fail["flag"]:
            raise RuntimeError("upstream down")
        calls.append((scope_type, scope_key, paused, reason, actor))
        persisted[(scope_type, scope_key)] = paused

    def readback(scope_type: str, scope_key: str) -> bool | None:
        return persisted.get((scope_type, scope_key))

    mem, auth = _make_auth()
    commerce = _sample_commerce_store(on_pause_change=hook, read_pause_state=readback)
    redeem = _sample_redeem_store(commerce)
    app = create_app(auth, commerce_store=commerce, redeem_store=redeem)
    with TestClient(app, base_url=ORIGIN, follow_redirects=False) as client:
        csrf = _login_session(client, mem, Role.OPS)

        # Bad CSRF & bad Origin refused.
        assert client.post(
            commerce_console.PAUSE_PATH,
            data={"scope_type": "category", "scope_key": "esim", "paused": "1", "reason": "maint", "csrf": "wrong"},
            headers={"Origin": ORIGIN},
        ).status_code == 403
        assert client.post(
            commerce_console.PAUSE_PATH,
            data={"scope_type": "category", "scope_key": "esim", "paused": "1", "reason": "maint", "csrf": csrf},
            headers={"Origin": "https://evil.example.test"},
        ).status_code == 403

        # Blank reason refused (400).
        bad_reason = client.post(
            commerce_console.PAUSE_PATH,
            data={"scope_type": "category", "scope_key": "esim", "paused": "1", "reason": "   ", "csrf": csrf},
            headers={"Origin": ORIGIN},
        )
        assert bad_reason.status_code == 400
        assert commerce.is_new_sale_allowed("esim", "esim_access") is True

        # Callback failure fails closed without flipping pause state.
        should_fail["flag"] = True
        failed_cb = client.post(
            commerce_console.PAUSE_PATH,
            data={"scope_type": "supplier", "scope_key": "esim_access", "paused": "1", "reason": "err test", "csrf": csrf},
            headers={"Origin": ORIGIN},
        )
        assert failed_cb.status_code == 503
        assert commerce.is_supplier_paused("esim_access") is False

        # Valid pause succeeds (with XSS payload in reason escaped on render).
        should_fail["flag"] = False
        ok_cat = client.post(
            commerce_console.PAUSE_PATH,
            data={"scope_type": "category", "scope_key": "voucher", "paused": "1", "reason": "停售排查 <img src=x onerror=alert(1)>", "csrf": csrf},
            headers={"Origin": ORIGIN},
        )
        assert ok_cat.status_code == 303
        ok_sup = client.post(
            commerce_console.PAUSE_PATH,
            data={"scope_type": "supplier", "scope_key": "esim_access", "paused": "1", "reason": "维护", "csrf": csrf},
            headers={"Origin": ORIGIN},
        )
        assert ok_sup.status_code == 303
        assert len(calls) == 2

        # New sales blocked, but read/refund/voucher/cancel/reconcile remain unaffected!
        assert commerce.is_new_sale_allowed("voucher", "local_direct") is False
        assert commerce.is_new_sale_allowed("esim", "esim_access") is False
        for act in ("order_status", "view_voucher", "cancel", "refund", "reconcile"):
            assert commerce.is_post_purchase_allowed(act) is True

        page_res = client.get(commerce_console.PATH)
        assert page_res.status_code == 200
        assert "已暂停新售" in page_res.text
        assert "新售已停 · 查退可用" in page_res.text
        assert "<img src=x onerror=alert(1)>" not in page_res.text
        assert "&lt;img src=x onerror=alert(1)&gt;" in page_res.text

        detail = client.get(f"{commerce_console.ORDER_DETAIL_PREFIX}/co_hk_esim_001")
        assert detail.status_code == 200
        assert "order_status: available" in detail.text
        assert "refund: available" in detail.text
        assert "read/refund unaffected" in detail.text

        # Existing voucher redemption STILL succeeds even when category 'voucher' is paused.
        rd_get = client.get(redeem_pages.PATH)
        rd_res = client.post(
            redeem_pages.PATH,
            data={
                "merchant_id": "gz_dimsum_01",
                "voucher_code": "a7k-9p2",
                "merchant_pin": "246810",
                "idempotency_key": "k-after-pause",
                "csrf": _extract_csrf(rd_get.text),
            },
            headers={"Origin": ORIGIN},
        )
        assert rd_res.status_code == 200
        assert "核销成功" in rd_res.text


def test_redeem_unconfigured_and_csrf_protection():
    _, auth = _make_auth()
    app = create_app(auth)
    with TestClient(app, base_url=ORIGIN, follow_redirects=False) as client:
        g = client.get(redeem_pages.PATH)
        assert g.status_code == 200
        _assert_csp_and_no_inline(g)
        assert "核销通道暂未接入商户配置" in g.text
        token = _extract_csrf(g.text)
        assert REDEEM_CSRF_COOKIE in g.headers["set-cookie"]

        # Missing/bad CSRF -> 403
        assert client.post(
            redeem_pages.PATH,
            data={"merchant_id": "m01", "voucher_code": "A1B2C3", "merchant_pin": "1234", "idempotency_key": "", "csrf": "bad"},
            headers={"Origin": ORIGIN},
        ).status_code == 403
        # Bad origin -> 403
        assert client.post(
            redeem_pages.PATH,
            data={"merchant_id": "m01", "voucher_code": "A1B2C3", "merchant_pin": "1234", "idempotency_key": "", "csrf": token},
            headers={"Origin": "https://other.example.test"},
        ).status_code == 403
        # Valid CSRF on unconfigured portal -> 503 fail-closed
        r = client.post(
            redeem_pages.PATH,
            data={"merchant_id": "m01", "voucher_code": "A1B2C3", "merchant_pin": "1234", "idempotency_key": "", "csrf": token},
            headers={"Origin": ORIGIN},
        )
        assert r.status_code == 503


def test_redeem_idempotency_conflict_freeze_anti_enum_and_rate_limit():
    ts = {"now": NOW}
    mem, auth = _make_auth()
    commerce = _sample_commerce_store()
    redeem = _sample_redeem_store(commerce, clock=lambda: ts["now"])
    app = create_app(auth, commerce_store=commerce, redeem_store=redeem)

    with TestClient(app, base_url=ORIGIN, follow_redirects=False) as client:
        # 1. Normal redemption (lowercase + whitespace/hyphen normalized; merchant display XSS escaped).
        g = client.get(redeem_pages.PATH)
        _assert_csp_and_no_inline(g)
        r1 = client.post(
            redeem_pages.PATH,
            data={
                "merchant_id": " GZ_DIMSUM_01 ",
                "voucher_code": " a7k 9p2 ",
                "merchant_pin": "246810",
                "idempotency_key": "idem-001",
                "csrf": _extract_csrf(g.text),
            },
            headers={"Origin": ORIGIN},
        )
        assert r1.status_code == 200
        _assert_csp_and_no_inline(r1)
        assert "核销成功" in r1.text
        assert "246810" not in r1.text
        assert "<script>x</script>" not in r1.text
        assert redeem.get_voucher("A7K9P2").redemption_count == 1

        # 2. Idempotent replay with same (merchant_id, voucher_code, idempotency_key).
        ts["now"] = NOW + 60
        r2 = client.post(
            redeem_pages.PATH,
            data={
                "merchant_id": "gz_dimsum_01",
                "voucher_code": "A7K9P2",
                "merchant_pin": "246810",
                "idempotency_key": "idem-001",
                "csrf": _extract_csrf(r1.text),
            },
            headers={"Origin": ORIGIN},
        )
        assert r2.status_code == 200
        assert "幂等重放" in r2.text
        assert redeem.get_voucher("A7K9P2").redemption_count == 1

        # 3. Duplicate redemption with new key -> 409 already redeemed with original timestamp.
        r3 = client.post(
            redeem_pages.PATH,
            data={
                "merchant_id": "gz_dimsum_01",
                "voucher_code": "A7K9P2",
                "merchant_pin": "246810",
                "idempotency_key": "idem-002",
                "csrf": _extract_csrf(r2.text),
            },
            headers={"Origin": ORIGIN},
        )
        assert r3.status_code == 409
        assert "已核销" in r3.text
        assert "2026-12-" in r3.text
        assert redeem.get_voucher("A7K9P2").redemption_count == 1

        # 4. Refunding / partially refunded / refunded vouchers blocked and freeze commission settlement!
        prior_comm_count = len(commerce._commissions)
        csrf_tok = _extract_csrf(r3.text)
        for code in ("R9F4M1", "P3X8Z0", "D5W2Q7"):
            rc = client.post(
                redeem_pages.PATH,
                data={
                    "merchant_id": "gz_dimsum_01",
                    "voucher_code": code,
                    "merchant_pin": "246810",
                    "idempotency_key": f"conflict-{code}",
                    "csrf": csrf_tok,
                },
                headers={"Origin": ORIGIN},
            )
            assert rc.status_code == 409
            assert "已冻结对应佣金结算" in rc.text
            assert redeem.get_voucher(code).redeemed_at is None
            assert redeem.get_voucher(code).dispute_frozen is True
            csrf_tok = _extract_csrf(rc.text)

        # Replay conflict idempotency key does NOT duplicate conflict anomalies.
        anom_count_before = len(commerce.aggregate_anomalies())
        rc_replay = client.post(
            redeem_pages.PATH,
            data={
                "merchant_id": "gz_dimsum_01",
                "voucher_code": "R9F4M1",
                "merchant_pin": "246810",
                "idempotency_key": "conflict-R9F4M1",
                "csrf": csrf_tok,
            },
            headers={"Origin": ORIGIN},
        )
        assert rc_replay.status_code == 409
        assert len(commerce.aggregate_anomalies()) == anom_count_before
        assert len(commerce._commissions) == prior_comm_count  # history never mutated
        assert "co_cn_voucher_refunding_006" in commerce.frozen_order_ids()

        # Verify conflict & frozen commission surfaced on /admin/commerce.
        _login_session(client, mem, Role.ADMIN)
        admin_page = client.get(commerce_console.PATH)
        assert admin_page.status_code == 200
        assert "核销与退款冲突（佣金冻结）" in admin_page.text
        assert "冻结 CNY 45.00" in admin_page.text

        # 5. Anti-enumeration: unknown merchant, wrong PIN, nonexistent voucher, cross-merchant voucher
        # all return identical vague 401 message with zero order leakage.
        csrf_tok = _extract_csrf(client.get(redeem_pages.PATH).text)
        enum_cases = (
            ("unknown_shop", "A7K9P2", "999999"),
            ("gz_dimsum_01", "A7K9P2", "000000"),
            ("gz_dimsum_01", "ZZZZZZ", "246810"),
            ("gz_tailor_02", "A7K9P2", "135790"),  # cross-merchant voucher!
        )
        for mid, vcode, pin in enum_cases:
            res = client.post(
                redeem_pages.PATH,
                data={"merchant_id": mid, "voucher_code": vcode, "merchant_pin": pin, "idempotency_key": "", "csrf": csrf_tok},
                headers={"Origin": ORIGIN},
            )
            assert res.status_code == 401
            assert VAGUE_AUTH_ERROR in res.text
            assert "co_cn_voucher_005" not in res.text
            assert "点都德" not in res.text
            assert pin not in res.text
            csrf_tok = _extract_csrf(res.text)

    # 6. Rate limiting triggers 429 on repeated failures.
    limited_store = _sample_redeem_store(
        _sample_commerce_store(),
        rate_limiter=RedeemRateLimiter(per_pair_limit=3, per_merchant_limit=5, per_client_limit=10),
    )
    _, auth2 = _make_auth()
    app2 = create_app(auth2, redeem_store=limited_store)
    with TestClient(app2, base_url=ORIGIN, follow_redirects=False) as client2:
        csrf2 = _extract_csrf(client2.get(redeem_pages.PATH).text)
        for _ in range(3):
            bad = client2.post(
                redeem_pages.PATH,
                data={"merchant_id": "gz_dimsum_01", "voucher_code": "A7K9P2", "merchant_pin": "111111", "idempotency_key": "", "csrf": csrf2},
                headers={"Origin": ORIGIN},
            )
            assert bad.status_code == 401
            csrf2 = _extract_csrf(bad.text)
        blocked = client2.post(
            redeem_pages.PATH,
            data={"merchant_id": "gz_dimsum_01", "voucher_code": "A7K9P2", "merchant_pin": "246810", "idempotency_key": "", "csrf": csrf2},
            headers={"Origin": ORIGIN},
        )
        assert blocked.status_code == 429
        assert RATE_LIMIT_ERROR in blocked.text


def test_mobile_portrait_css_and_table_wrapping_for_commerce_and_redeem():
    css_path = WORKBENCH_DIR / "commerce_console.css"
    css = css_path.read_text(encoding="utf-8")
    assert css.strip()[:40] in pages.STYLE
    minmax_px = re.compile(r"minmax\(\s*(\d+)px\s*,")
    for match in minmax_px.finditer(css):
        assert int(match.group(1)) <= 200, f"unbounded minmax in commerce_console.css: {match.group(0)}"
    for token in (
        "max-width: 100%",
        "min-width: 0",
        "overflow-wrap: anywhere",
        "@media (max-width: 680px)",
        "font-size: 16px",
        "min-height: 44px",
        "content: attr(data-label)",
        "display: block",
    ):
        assert token in css, f"missing responsive rule {token!r}"
    # No fixed large table min-widths in commerce_console.css.
    for mw in re.findall(r"min-width:\s*(\d+)px", css):
        assert int(mw) <= 200

    mem, auth = _make_auth()
    commerce = _sample_commerce_store()
    redeem = _sample_redeem_store(commerce)
    app = create_app(auth, commerce_store=commerce, redeem_store=redeem)
    with TestClient(app, base_url=ORIGIN, follow_redirects=False) as client:
        _login_session(client, mem, Role.ADMIN)
        for path in (commerce_console.PATH, f"{commerce_console.ORDER_DETAIL_PREFIX}/co_hk_esim_001", redeem_pages.PATH):
            res = client.get(path)
            assert res.status_code == 200
            _assert_csp_and_no_inline(res)
            tables = res.text.count("<table")
            if tables:
                assert res.text.count('class="wb-table-scroll') >= tables


def test_scrub_pii_helper_redacts_all_sensitive_classes():
    raw = (
        "passport AB1234567 护照: G99887766 DOB=1988-11-02 出生日期：1991年04月12日 "
        "card 5555-5555-5555-4444 cvc: 123 a@b.com +1 415 555 2671 "
        "13800138000 138 0013 8000 138-0013-8000"
    )
    out = scrub_pii(raw)
    for leaked in (
        "AB1234567",
        "G99887766",
        "1988-11-02",
        "1991年04月12日",
        "5555-5555-5555-4444",
        "123",
        "a@b.com",
        "415 555 2671",
        "13800138000",
        "138 0013 8000",
        "138-0013-8000",
    ):
        assert leaked not in out


def test_mask_user_ref_hmac_and_order_id_validation():
    ref_a1 = mask_user_ref("guest@example.com", hmac_key=b"k" * 32)
    ref_a2 = mask_user_ref("guest@example.com", hmac_key=b"k" * 32)
    ref_b = mask_user_ref("guest@example.com", hmac_key=b"m" * 32)
    assert ref_a1 == ref_a2
    assert ref_a1 != ref_b
    assert ref_a1.startswith("usr:redacted-")
    assert "guest@example.com" not in ref_a1
    assert mask_user_ref("138-0013-8000", hmac_key=b"k" * 32).startswith("usr:redacted-")

    with pytest.raises(CommerceError, match="invalid_order_id"):
        CommerceOrderView(
            order_id="bad id!",
            user_ref="usr:ok",
            legal_entity="HK",
            mode="L3",
            mor_entity="G2C_HK",
            supplier_id="esim_access",
            supplier_order_id=None,
            product_type="esim",
            gross_amount_minor=100,
            currency="USD",
            payment_status="PAID",
            fulfillment_status="CONFIRMED",
            refund_status="NONE",
        )


def test_rate_limiter_bounded_lru_no_read_alloc_and_client_first():
    clock = {"t": 100.0}
    limiter = RedeemRateLimiter(
        per_pair_limit=2,
        per_merchant_limit=10,
        per_client_limit=3,
        window_seconds=60.0,
        max_keys=3,
        monotonic=lambda: clock["t"],
    )

    # Read-only is_limited MUST NEVER allocate keys.
    assert limiter.is_limited("198.51.100.1", "shop_a") is False
    assert len(limiter._client_hits) == 0
    assert len(limiter._merchant_hits) == 0
    assert len(limiter._pair_hits) == 0

    # Client hits its limit of 3, then spams random merchant IDs -> zero new merchant/pair buckets!
    for idx in range(3):
        ticket = limiter.try_acquire_attempt("198.51.100.1", f"shop_{idx}")
        assert ticket is not None
    assert len(limiter._merchant_hits) == 3
    assert len(limiter._pair_hits) == 3
    assert limiter.is_limited("198.51.100.1", "random_spam_999") is True
    assert limiter.try_acquire_attempt("198.51.100.1", "random_spam_999") is None
    assert "random_spam_999" not in limiter._merchant_hits
    assert ("198.51.100.1", "random_spam_999") not in limiter._pair_hits

    # Active unexpired buckets MUST fail closed rather than LRU-evicting live rate-limit lockouts.
    assert limiter.is_limited("198.51.100.2", "shop_0") is False
    t_new = limiter.try_acquire_attempt("198.51.100.2", "shop_new")
    assert t_new is None
    assert len(limiter._client_hits) <= 3
    assert len(limiter._merchant_hits) <= 3
    assert len(limiter._pair_hits) <= 3
    assert "shop_0" in limiter._merchant_hits
    assert "shop_1" in limiter._merchant_hits
    assert "shop_new" not in limiter._merchant_hits

    # Empty buckets are deleted after window expiry on read/acquire, freeing capacity cleanly.
    clock["t"] = 200.0
    assert limiter.is_limited("198.51.100.1", "shop_0") is False
    assert "198.51.100.1" not in limiter._client_hits
    assert "shop_0" not in limiter._merchant_hits
    assert ("198.51.100.1", "shop_0") not in limiter._pair_hits
    assert limiter.try_acquire_attempt("198.51.100.2", "shop_new") is not None


def test_redeem_atomic_reservation_prevents_toctou_and_semaphore_caps_pbkdf2(monkeypatch):
    commerce = _sample_commerce_store()
    limiter = RedeemRateLimiter(per_pair_limit=3, per_merchant_limit=10, per_client_limit=10)
    redeem = RedeemStore(
        configured=True,
        merchants=(MerchantCredential.create("gz_dimsum_01", "Dimsum", "246810", iterations=FAST_ITERS),),
        vouchers=(VoucherRecord("A7K9P2", "gz_dimsum_01", "co_cn_voucher_005", "Tea"),),
        commerce_store=commerce,
        rate_limiter=limiter,
        dummy_iterations=FAST_ITERS,
    )

    # Track concurrent PBKDF2 executions; inject slight delay to force overlap.
    real_hash = redeem_pages._hash_pin
    in_flight = 0
    max_in_flight = 0
    state_lock = threading.Lock()
    barrier = threading.Barrier(12)

    def slow_hash(pin: str, salt: bytes, iterations: int = redeem_pages.PIN_ITERATIONS) -> bytes:
        nonlocal in_flight, max_in_flight
        with state_lock:
            in_flight += 1
            max_in_flight = max(max_in_flight, in_flight)
        time.sleep(0.03)
        try:
            return real_hash(pin, salt, iterations)
        finally:
            with state_lock:
                in_flight -= 1

    monkeypatch.setattr(redeem_pages, "_hash_pin", slow_hash)

    def call_once(_i: int) -> int:
        barrier.wait()
        return redeem.redeem(
            merchant_id_raw="gz_dimsum_01",
            voucher_code_raw="A7K9P2",
            merchant_pin_raw="000000",
            client_key="198.51.100.55",
        ).http_status

    with ThreadPoolExecutor(max_workers=12) as pool:
        statuses = list(pool.map(call_once, range(12)))
    assert statuses.count(401) == 3
    assert statuses.count(429) == 9

    # Async HTTP burst with semaphore=2 caps concurrent PBKDF2 executions at <= 2.
    in_flight = 0
    max_in_flight = 0
    limiter2 = RedeemRateLimiter(per_pair_limit=20, per_merchant_limit=20, per_client_limit=20)
    redeem2 = RedeemStore(
        configured=True,
        merchants=(MerchantCredential.create("gz_dimsum_01", "Dimsum", "246810", iterations=FAST_ITERS),),
        vouchers=(VoucherRecord("A7K9P2", "gz_dimsum_01", "co_cn_voucher_005", "Tea"),),
        commerce_store=commerce,
        rate_limiter=limiter2,
        dummy_iterations=FAST_ITERS,
    )
    from fastapi import FastAPI
    sem_app = FastAPI()
    redeem_pages.register_redeem_routes(sem_app, ORIGIN, store=redeem2, max_concurrent_auth=2)

    async def _run_burst() -> list[int]:
        transport = httpx.ASGITransport(app=sem_app)
        async with httpx.AsyncClient(transport=transport, base_url=ORIGIN) as aclient:
            get_res = await aclient.get(redeem_pages.PATH)
            csrf = _extract_csrf(get_res.text)
            tasks = [
                aclient.post(
                    redeem_pages.PATH,
                    data={
                        "merchant_id": "gz_dimsum_01",
                        "voucher_code": "A7K9P2",
                        "merchant_pin": "000000",
                        "idempotency_key": "",
                        "csrf": csrf,
                    },
                    headers={"Origin": ORIGIN},
                )
                for _ in range(8)
            ]
            responses = await asyncio.gather(*tasks)
            return [r.status_code for r in responses]

    burst_statuses = asyncio.run(_run_burst())
    assert all(code == 401 for code in burst_statuses)
    assert max_in_flight <= 2


def test_pause_callback_runs_outside_global_commerce_lock():
    entered = threading.Event()
    release = threading.Event()
    persisted: dict[tuple[str, str], bool] = {}

    def slow_hook(_st: str, _sk: str, _p: bool, _r: str, _a: str) -> None:
        entered.set()
        assert release.wait(timeout=5.0)
        persisted[(_st, _sk)] = _p

    mem, auth = _make_auth()
    commerce = _sample_commerce_store(
        on_pause_change=slow_hook,
        read_pause_state=lambda st, sk: persisted.get((st, sk)),
    )
    redeem = _sample_redeem_store(commerce)
    app = create_app(auth, commerce_store=commerce, redeem_store=redeem)

    pause_done = {}

    def run_pause() -> None:
        pause_done["state"] = commerce.set_pause_state(
            scope_type="category",
            scope_key="esim",
            paused=True,
            reason="slow upstream",
            actor="u_ops",
            timestamp=NOW,
        )

    t = threading.Thread(target=run_pause)
    t.start()
    try:
        assert entered.wait(timeout=2.0)
        # While pause callback is blocked, GET /admin/commerce, detail, and /redeem MUST NOT block!
        with TestClient(app, base_url=ORIGIN, follow_redirects=False) as client:
            _login_session(client, mem, Role.ADMIN)
            assert client.get(commerce_console.PATH).status_code == 200
            assert client.get(f"{commerce_console.ORDER_DETAIL_PREFIX}/co_hk_esim_001").status_code == 200
            rd_get = client.get(redeem_pages.PATH)
            rd_ok = client.post(
                redeem_pages.PATH,
                data={
                    "merchant_id": "gz_dimsum_01",
                    "voucher_code": "A7K9P2",
                    "merchant_pin": "246810",
                    "idempotency_key": "during-pause",
                    "csrf": _extract_csrf(rd_get.text),
                },
                headers={"Origin": ORIGIN},
            )
            assert rd_ok.status_code == 200
            assert "核销成功" in rd_ok.text
        # State must not flip until callback finishes.
        assert commerce.is_category_paused("esim") is False
    finally:
        release.set()
        t.join(timeout=5.0)
    assert commerce.is_category_paused("esim") is True


def test_redeem_client_ip_direct_tcp_vs_trusted_unix_socket_proxy():
    def _make_store() -> RedeemStore:
        return RedeemStore(
            configured=True,
            merchants=(MerchantCredential.create("gz_dimsum_01", "Dimsum", "246810", iterations=FAST_ITERS),),
            vouchers=(VoucherRecord("A7K9P2", "gz_dimsum_01", "co_cn_voucher_005", "Tea"),),
            rate_limiter=RedeemRateLimiter(per_pair_limit=2, per_merchant_limit=20, per_client_limit=2),
            dummy_iterations=FAST_ITERS,
        )

    # 1. Direct TCP ignores spoofed X-Forwarded-For & X-Real-IP headers.
    _, auth_direct = _make_auth()
    direct_app = create_app(auth_direct, redeem_store=_make_store())

    async def _tcp_client_wrapper(scope, receive, send):
        if scope["type"] == "http":
            scope = {**scope, "client": ("198.51.100.10", 40000), "scheme": "https"}
        await direct_app(scope, receive, send)

    with TestClient(_tcp_client_wrapper, base_url=ORIGIN, follow_redirects=False) as client:
        csrf = _extract_csrf(client.get(redeem_pages.PATH).text)
        for idx in range(2):
            r = client.post(
                redeem_pages.PATH,
                data={"merchant_id": "gz_dimsum_01", "voucher_code": "A7K9P2", "merchant_pin": "000000", "idempotency_key": "", "csrf": csrf},
                headers={"Origin": ORIGIN, "X-Forwarded-For": f"203.0.113.{idx + 1}", "X-Real-IP": f"203.0.113.{idx + 10}"},
            )
            assert r.status_code == 401
        blocked = client.post(
            redeem_pages.PATH,
            data={"merchant_id": "gz_dimsum_01", "voucher_code": "A7K9P2", "merchant_pin": "000000", "idempotency_key": "", "csrf": csrf},
            headers={"Origin": ORIGIN, "X-Forwarded-For": "203.0.113.99", "X-Real-IP": "203.0.113.88"},
        )
        assert blocked.status_code == 429

    # 2. Trusted Unix-socket proxy mode separates clients by X-Real-IP / rightmost XFF hop & normalizes IPv6.
    proxy_origin = "https://jtadmin.example.test"
    _, auth_proxy = _make_auth()
    proxy_store = _make_store()
    proxy_app = create_app(
        auth_proxy,
        proxy=ProxyEntry("jtadmin.example.test", lambda: None),
        demo_routes=False,
        redeem_store=proxy_store,
    )

    async def _unix_socket_proxy(scope, receive, send):
        if scope["type"] == "http":
            scope = {**scope, "client": None, "scheme": "http"}
        await proxy_app(scope, receive, send)

    with TestClient(_unix_socket_proxy, base_url=proxy_origin, follow_redirects=False) as pclient:
        csrf_p = _extract_csrf(pclient.get(redeem_pages.PATH, headers={"x-forwarded-proto": "https"}).text)
        # Client A exhausts limit via X-Real-IP.
        for _ in range(2):
            r = pclient.post(
                redeem_pages.PATH,
                data={"merchant_id": "gz_dimsum_01", "voucher_code": "A7K9P2", "merchant_pin": "000000", "idempotency_key": "", "csrf": csrf_p},
                headers={"Origin": proxy_origin, "x-forwarded-proto": "https", "X-Real-IP": "203.0.113.10"},
            )
            assert r.status_code == 401
        assert pclient.post(
            redeem_pages.PATH,
            data={"merchant_id": "gz_dimsum_01", "voucher_code": "A7K9P2", "merchant_pin": "000000", "idempotency_key": "", "csrf": csrf_p},
            headers={"Origin": proxy_origin, "x-forwarded-proto": "https", "X-Real-IP": "203.0.113.10"},
        ).status_code == 429

        # Client B is completely unaffected!
        assert pclient.post(
            redeem_pages.PATH,
            data={"merchant_id": "gz_dimsum_01", "voucher_code": "A7K9P2", "merchant_pin": "246810", "idempotency_key": "ok-b", "csrf": csrf_p},
            headers={"Origin": proxy_origin, "x-forwarded-proto": "https", "X-Real-IP": "203.0.113.20"},
        ).status_code == 200

        # Spoofed left-side XFF cannot bypass rightmost hop.
        for left_ip in ("1.1.1.1", "2.2.2.2"):
            assert pclient.post(
                redeem_pages.PATH,
                data={"merchant_id": "gz_dimsum_01", "voucher_code": "A7K9P2", "merchant_pin": "000000", "idempotency_key": "", "csrf": csrf_p},
                headers={"Origin": proxy_origin, "x-forwarded-proto": "https", "X-Forwarded-For": f"{left_ip}, 203.0.113.30"},
            ).status_code == 401
        assert pclient.post(
            redeem_pages.PATH,
            data={"merchant_id": "gz_dimsum_01", "voucher_code": "A7K9P2", "merchant_pin": "000000", "idempotency_key": "", "csrf": csrf_p},
            headers={"Origin": proxy_origin, "x-forwarded-proto": "https", "X-Forwarded-For": "3.3.3.3, 203.0.113.30"},
        ).status_code == 429

        # IPv6 & IPv4-mapped IPv6 normalization + invalid/duplicate header fallback.
        from starlette.requests import Request as StarletteRequest

        def _req(headers: list[tuple[bytes, bytes]], *, via_socket: bool = True) -> StarletteRequest:
            r = StarletteRequest({"type": "http", "method": "POST", "path": "/redeem", "headers": headers, "client": None, "scheme": "https"})
            r.state.via_socket = via_socket
            return r

        assert redeem_pages._client_key(_req([(b"x-real-ip", b"2001:db8:0:0::1")]), trusted_proxy=True) == "2001:db8::1"
        assert redeem_pages._client_key(_req([(b"x-real-ip", b"::ffff:203.0.113.7")]), trusted_proxy=True) == "203.0.113.7"
        assert redeem_pages._client_key(_req([(b"x-real-ip", b"not-an-ip")]), trusted_proxy=True) == UNATTRIBUTED_CLIENT
        assert redeem_pages._client_key(_req([(b"x-forwarded-for", b"203.0.113.1"), (b"x-forwarded-for", b"203.0.113.2")]), trusted_proxy=True) == UNATTRIBUTED_CLIENT
        assert redeem_pages._client_key(_req([(b"x-real-ip", b"203.0.113.1")]), trusted_proxy=False) == "local"


def test_redeem_pin_min_len_no_short_circuit_idempotency_bounds_and_stable_csrf(monkeypatch):
    # Minimum PIN length raised to 6.
    with pytest.raises(ValueError, match="invalid merchant_pin length"):
        MerchantCredential.create("gz_short_01", "Short", "1234", iterations=FAST_ITERS)

    calls = {"hash": 0}
    real_hash = redeem_pages._hash_pin

    def spy_hash(pin: str, salt: bytes, iterations: int = redeem_pages.PIN_ITERATIONS) -> bytes:
        calls["hash"] += 1
        return real_hash(pin, salt, iterations)

    monkeypatch.setattr(redeem_pages, "_hash_pin", spy_hash)

    ts = {"now": float(NOW)}
    commerce = _sample_commerce_store()
    redeem = RedeemStore(
        configured=True,
        merchants=(MerchantCredential.create("gz_dimsum_01", "Dimsum", "246810", iterations=FAST_ITERS),),
        vouchers=(
            VoucherRecord("A7K9P2", "gz_dimsum_01", "co_cn_voucher_005", "Tea"),
            VoucherRecord("B8L0Q3", "gz_dimsum_01", "co_cn_voucher_refunding_006", "Conflict"),
        ),
        commerce_store=commerce,
        rate_limiter=RedeemRateLimiter(per_pair_limit=5, per_merchant_limit=10, per_client_limit=10),
        clock=lambda: ts["now"],
        idempotency_ttl_seconds=60.0,
        max_idempotency_entries=2,
        dummy_iterations=FAST_ITERS,
    )

    _, auth = _make_auth()
    app = create_app(auth, commerce_store=commerce, redeem_store=redeem)
    with TestClient(app, base_url=ORIGIN, follow_redirects=False) as client:
        g = client.get(redeem_pages.PATH)
        initial_csrf = _extract_csrf(g.text)

        # Short (1-char) and overlong (33-char) PINs still execute dummy PBKDF2!
        for bad_pin in ("1", "1" * 33):
            before = calls["hash"]
            res = client.post(
                redeem_pages.PATH,
                data={"merchant_id": "gz_dimsum_01", "voucher_code": "A7K9P2", "merchant_pin": bad_pin, "idempotency_key": "", "csrf": initial_csrf},
                headers={"Origin": ORIGIN},
            )
            assert res.status_code == 401
            assert calls["hash"] == before + 1

        # >128-char PIN rejected with 400 before running PBKDF2.
        before = calls["hash"]
        huge = client.post(
            redeem_pages.PATH,
            data={"merchant_id": "gz_dimsum_01", "voucher_code": "A7K9P2", "merchant_pin": "9" * 200, "idempotency_key": "", "csrf": initial_csrf},
            headers={"Origin": ORIGIN},
        )
        assert huge.status_code == 400
        assert calls["hash"] == before

        # Invalid optional idempotency_key returns 400 (NOT 401) and does NOT burn rate-limit quota.
        bad_idem = client.post(
            redeem_pages.PATH,
            data={"merchant_id": "gz_dimsum_01", "voucher_code": "A7K9P2", "merchant_pin": "246810", "idempotency_key": "bad key!", "csrf": initial_csrf},
            headers={"Origin": ORIGIN},
        )
        assert bad_idem.status_code == 400
        assert "幂等键格式无效" in bad_idem.text

        # Valid redeem + weak-network retry reusing the EXACT initial CSRF cookie returns 200 idempotent_replay!
        r1 = client.post(
            redeem_pages.PATH,
            data={"merchant_id": "gz_dimsum_01", "voucher_code": "A7K9P2", "merchant_pin": "246810", "idempotency_key": "weak-net-1", "csrf": initial_csrf},
            headers={"Origin": ORIGIN},
        )
        assert r1.status_code == 200
        assert _extract_csrf(r1.text) == initial_csrf
        r2 = client.post(
            redeem_pages.PATH,
            data={"merchant_id": "gz_dimsum_01", "voucher_code": "A7K9P2", "merchant_pin": "246810", "idempotency_key": "weak-net-1", "csrf": initial_csrf},
            headers={"Origin": ORIGIN},
        )
        assert r2.status_code == 200
        assert "幂等重放" in r2.text

        # Bounded _idempotency LRU (max=2) and TTL expiration.
        for key in ("c-1", "c-2", "c-3"):
            rc = client.post(
                redeem_pages.PATH,
                data={"merchant_id": "gz_dimsum_01", "voucher_code": "B8L0Q3", "merchant_pin": "246810", "idempotency_key": key, "csrf": initial_csrf},
                headers={"Origin": ORIGIN},
            )
            assert rc.status_code == 409
        assert len(redeem._idempotency) == 2
        ts["now"] += 120.0
        assert redeem._get_idempotency(("gz_dimsum_01", "B8L0Q3", "c-3"), ts["now"]) is None
        assert len(redeem._idempotency) == 1


def test_orphan_commission_frozen_reversal_deduction_and_unconfigured_pause_503():
    store = _sample_commerce_store()
    # Orphan commission must NOT silently land in HK.
    orphan = CommissionLedgerView(
        entry_id="cl_orphan_999",
        order_id="co_missing_order_999",
        contract_version="v1",
        sub_id="f" * 24,
        eligible_base_minor=10000,
        currency="USD",
        expected_commission_minor=800,
        confirmed_commission_minor=800,
        status="payable",
        created_at=NOW,
    )
    store.add_commission(orphan)

    # Validation on reversed entries.
    with pytest.raises(CommerceError, match="invalid_reversal_ref"):
        store.add_commission(CommissionLedgerView(
            entry_id="cl_bad_rev_1", order_id="co_hk_esim_001", contract_version="v1",
            sub_id=None, eligible_base_minor=-100, currency="USD",
            expected_commission_minor=-10, confirmed_commission_minor=-10,
            status="reversed", adjustment_ref="does_not_exist",
        ))
    with pytest.raises(CommerceError, match="reversal_must_be_negative"):
        store.add_commission(CommissionLedgerView(
            entry_id="cl_bad_rev_2", order_id="co_hk_esim_001", contract_version="v1",
            sub_id=None, eligible_base_minor=0, currency="USD",
            expected_commission_minor=10, confirmed_commission_minor=10,
            status="reversed", adjustment_ref="cl_001",
        ))
    with pytest.raises(CommerceError, match="adjustment_ref_only_for_reversal"):
        store.add_commission(CommissionLedgerView(
            entry_id="cl_bad_nonrev", order_id="co_hk_esim_001", contract_version="v1",
            sub_id=None, eligible_base_minor=100, currency="USD",
            expected_commission_minor=10, confirmed_commission_minor=10,
            status="locked", adjustment_ref="cl_001",
        ))

    # Partial negative reversal on frozen order deducts from frozen_total.
    store.add_commission(CommissionLedgerView(
        entry_id="cl_004_rev", order_id="co_cn_voucher_refunding_006", contract_version="v1",
        sub_id="d" * 24, eligible_base_minor=-10000, currency="CNY",
        expected_commission_minor=-1500, confirmed_commission_minor=-1500,
        status="reversed", adjustment_ref="cl_004", created_at=NOW,
    ))
    recons = compute_reconciliations(
        store._orders.values(),
        store._commissions,
        store._settlements,
        frozen_order_ids=frozenset(("co_cn_voucher_refunding_006",)),
    )
    by_key = {(r.legal_entity, r.currency): r for r in recons}
    assert by_key[("HK", "USD")].commission_confirmed_cash_minor == 500
    assert by_key[(UNKNOWN_ENTITY, "USD")].orphan_commissions == 1
    assert by_key[(UNKNOWN_ENTITY, "USD")].commission_confirmed_cash_minor == 800
    assert by_key[("CN_GZ", "CNY")].frozen_commission_minor == 3000  # 4500 - 1500
    assert any(a.anomaly_id == "orphan-comm:USD" for a in store.aggregate_anomalies())

    # Unconfigured CommerceStore disables pause form and returns 503 (never fake 303).
    mem, auth = _make_auth()
    app = create_app(auth)
    with TestClient(app, base_url=ORIGIN, follow_redirects=False) as client:
        csrf = _login_session(client, mem, Role.ADMIN)
        page = client.get(commerce_console.PATH)
        assert page.status_code == 200
        assert "未接入后端：" in page.text
        assert "disabled" in page.text
        post = client.post(
            commerce_console.PAUSE_PATH,
            data={"scope_type": "category", "scope_key": "esim", "paused": "1", "reason": "test", "csrf": csrf},
            headers={"Origin": ORIGIN},
        )
        assert post.status_code == 503
        assert "停新售后端与数据源均未接入" in post.text
        assert app.state.commerce.pause_states() == ()
