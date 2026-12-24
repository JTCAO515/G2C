"""Zero-install cooperative merchant web redemption portal (`/redeem`, Wave C4b #3631).

Security & compliance invariants:
- No admin cookie required, strictly isolated from `/admin/*` UI and data.
- Authenticates every redemption with `merchant_id` + 6-char uppercase alphanumeric `voucher_code`
  + salted PBKDF2-HMAC-SHA256 `merchant_pin` verified via `hmac.compare_digest` (dummy PBKDF2 run
  on unknown merchant to avoid timing enumeration).
- Double-submit `__Host-jt-redeem-csrf` cookie (`HttpOnly; Secure; SameSite=Strict; Path=/`)
  + same-origin `Origin` check + strict form field allowlist.
- Sliding-window rate limiting per `(client, merchant_id)`, per `client`, and per `merchant_id`
  to prevent 6-char voucher code and PIN brute-forcing.
- Uniform vague error message on unknown merchant, bad PIN, missing voucher, or cross-merchant
  voucher to prevent order/voucher enumeration.
- Idempotent state machine:
  1. Same `(merchant_id, voucher_code, idempotency_key)` replay returns 200 idempotent success
     without duplicate accounting or duplicate conflict records.
  2. Refunding / refunded / partially refunded or dispute-frozen order blocks redemption (409),
     records a conflict event on `CommerceStore`, and freezes corresponding commission settlement.
  3. Already-redeemed voucher with a new/blank key returns 409 with the original redemption time.
- Mobile-first 375px-430px single-column bilingual (ZH/EN) UI with zero inline styles/scripts.
"""
from __future__ import annotations

from asyncio import to_thread
from collections import defaultdict, deque
from collections.abc import Callable, Iterable
from dataclasses import dataclass, replace
from datetime import UTC, datetime
import hashlib
import hmac
from html import escape
import re
import secrets
from threading import RLock
import time
from typing import Literal

from fastapi import FastAPI, Request
from fastapi.responses import Response

from . import pages
from .auth import AccessDenied
from .commerce_console import (
    REFUND_BLOCKING_STATUSES,
    CommerceStore,
    scrub_pii,
)
from .security import TOKEN, new_token

PATH = "/redeem"
REDEEM_CSRF_COOKIE = "__Host-jt-redeem-csrf"
REDEEM_FORM = ("merchant_id", "voucher_code", "merchant_pin", "idempotency_key", "csrf")
REDEEM_FORM_LIMIT = 4096

MERCHANT_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{2,47}$")
VOUCHER_CODE_RE = re.compile(r"^[A-Z0-9]{6}$")
IDEMPOTENCY_KEY_RE = re.compile(r"^[A-Za-z0-9_.:-]{1,64}$")
PIN_ITERATIONS = 120_000

VAGUE_AUTH_ERROR = (
    "核销未通过：请核对商户 ID、6 位核销码与商户 PIN 是否正确。 / "
    "Verification failed: please check Merchant ID, 6-digit voucher code, and PIN."
)
RATE_LIMIT_ERROR = (
    "尝试过于频繁，请稍后再试。 / Too many attempts. Please try again later."
)


def _hash_pin(pin: str, salt: bytes, iterations: int = PIN_ITERATIONS) -> bytes:
    return hashlib.pbkdf2_hmac("sha256", pin.encode("utf-8"), salt, iterations)


def _esc(value: object) -> str:
    return escape(str(value), quote=True)


def _fmt_ts(ts: int | None) -> str:
    if ts is None:
        return "—"
    return datetime.fromtimestamp(ts, UTC).strftime("%Y-%m-%d %H:%M:%S UTC")


def normalize_merchant_id(raw: str) -> str:
    return raw.strip().lower()


def normalize_voucher_code(raw: str) -> str:
    return re.sub(r"[\s-]+", "", raw).upper()


@dataclass(frozen=True)
class MerchantCredential:
    merchant_id: str
    display_name: str
    pin_salt: bytes
    pin_digest: bytes
    iterations: int = PIN_ITERATIONS

    @classmethod
    def create(
        cls,
        merchant_id: str,
        display_name: str,
        plain_pin: str,
        *,
        iterations: int = PIN_ITERATIONS,
    ) -> MerchantCredential:
        norm_id = normalize_merchant_id(merchant_id)
        if not MERCHANT_ID_RE.fullmatch(norm_id):
            raise ValueError("invalid merchant_id")
        clean_pin = plain_pin.strip()
        if not 4 <= len(clean_pin) <= 32 or "\0" in clean_pin:
            raise ValueError("invalid merchant_pin length")
        salt = secrets.token_bytes(16)
        return cls(
            merchant_id=norm_id,
            display_name=scrub_pii(display_name, max_len=80),
            pin_salt=salt,
            pin_digest=_hash_pin(clean_pin, salt, iterations),
            iterations=iterations,
        )

    def matches_pin(self, candidate_pin: str) -> bool:
        digest = _hash_pin(candidate_pin, self.pin_salt, self.iterations)
        return hmac.compare_digest(digest, self.pin_digest)


@dataclass(frozen=True)
class VoucherRecord:
    voucher_code: str
    merchant_id: str
    order_id: str
    title: str
    order_status: str = "CONFIRMED"
    dispute_frozen: bool = False
    redeemed_at: int | None = None
    redeemed_idempotency_key: str | None = None
    redemption_count: int = 0


@dataclass(frozen=True)
class RedemptionResult:
    outcome: Literal[
        "unconfigured",
        "rate_limited",
        "invalid_credentials",
        "redeemed",
        "idempotent_replay",
        "already_redeemed",
        "conflict_frozen",
    ]
    http_status: int
    message: str
    voucher_code: str | None = None
    order_ref: str | None = None
    merchant_name: str | None = None
    redeemed_at: int | None = None
    title: str | None = None


class RedeemRateLimiter:
    """Thread-safe in-process sliding-window rate limiter for failed redemption attempts."""

    def __init__(
        self,
        *,
        per_pair_limit: int = 5,
        per_merchant_limit: int = 10,
        per_client_limit: int = 15,
        window_seconds: float = 60.0,
        monotonic: Callable[[], float] = time.monotonic,
    ) -> None:
        self._pair_limit = per_pair_limit
        self._merchant_limit = per_merchant_limit
        self._client_limit = per_client_limit
        self._window = window_seconds
        self._monotonic = monotonic
        self._lock = RLock()
        self._pair_hits: defaultdict[tuple[str, str], deque[float]] = defaultdict(deque)
        self._merchant_hits: defaultdict[str, deque[float]] = defaultdict(deque)
        self._client_hits: defaultdict[str, deque[float]] = defaultdict(deque)

    def _prune(self, bucket: deque[float], now: float) -> None:
        cutoff = now - self._window
        while bucket and bucket[0] <= cutoff:
            bucket.popleft()

    def is_limited(self, client_key: str, merchant_key: str) -> bool:
        with self._lock:
            now = self._monotonic()
            pair_b = self._pair_hits[(client_key, merchant_key)]
            merch_b = self._merchant_hits[merchant_key]
            client_b = self._client_hits[client_key]
            self._prune(pair_b, now)
            self._prune(merch_b, now)
            self._prune(client_b, now)
            return (
                len(pair_b) >= self._pair_limit
                or len(merch_b) >= self._merchant_limit
                or len(client_b) >= self._client_limit
            )

    def record_failure(self, client_key: str, merchant_key: str) -> None:
        with self._lock:
            now = self._monotonic()
            pair_b = self._pair_hits[(client_key, merchant_key)]
            merch_b = self._merchant_hits[merchant_key]
            client_b = self._client_hits[client_key]
            self._prune(pair_b, now)
            self._prune(merch_b, now)
            self._prune(client_b, now)
            pair_b.append(now)
            merch_b.append(now)
            client_b.append(now)


def _mask_order_ref(order_id: str) -> str:
    safe = scrub_pii(order_id, max_len=64)
    if len(safe) <= 8:
        return safe
    return f"{safe[:4]}****{safe[-4:]}"


class RedeemStore:
    """Thread-safe voucher redemption store with constant-time PIN auth and idempotency."""

    def __init__(
        self,
        *,
        configured: bool = False,
        merchants: Iterable[MerchantCredential] = (),
        vouchers: Iterable[VoucherRecord] = (),
        commerce_store: CommerceStore | None = None,
        rate_limiter: RedeemRateLimiter | None = None,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._lock = RLock()
        self.configured = configured
        self._merchants: dict[str, MerchantCredential] = {m.merchant_id: m for m in merchants}
        self._vouchers: dict[str, VoucherRecord] = {
            normalize_voucher_code(v.voucher_code): replace(v, voucher_code=normalize_voucher_code(v.voucher_code))
            for v in vouchers
        }
        self._idempotency: dict[tuple[str, str, str], RedemptionResult] = {}
        self._commerce_store = commerce_store
        self._limiter = rate_limiter if rate_limiter is not None else RedeemRateLimiter()
        self._clock = clock
        self._dummy_salt = secrets.token_bytes(16)
        self._dummy_digest = _hash_pin(secrets.token_urlsafe(16), self._dummy_salt)

    def bind_commerce_store(self, commerce_store: CommerceStore) -> None:
        with self._lock:
            self._commerce_store = commerce_store

    def get_voucher(self, voucher_code: str) -> VoucherRecord | None:
        with self._lock:
            return self._vouchers.get(normalize_voucher_code(voucher_code))

    def redeem(
        self,
        *,
        merchant_id_raw: str,
        voucher_code_raw: str,
        merchant_pin_raw: str,
        idempotency_key_raw: str = "",
        client_key: str = "default",
    ) -> RedemptionResult:
        if not self.configured:
            return RedemptionResult(
                outcome="unconfigured",
                http_status=503,
                message="核销通道暂未接入商户配置，请联系运营开通。 / Redemption portal is not configured yet.",
            )

        merchant_id = normalize_merchant_id(merchant_id_raw)
        bucket_merchant = merchant_id if MERCHANT_ID_RE.fullmatch(merchant_id) else "invalid"
        if self._limiter.is_limited(client_key, bucket_merchant):
            return RedemptionResult(
                outcome="rate_limited",
                http_status=429,
                message=RATE_LIMIT_ERROR,
            )

        voucher_code = normalize_voucher_code(voucher_code_raw)
        pin = merchant_pin_raw.strip()
        idem_key = idempotency_key_raw.strip()

        # Always run PBKDF2 even for malformed/unknown merchant to avoid timing side channels.
        merchant = self._merchants.get(merchant_id) if MERCHANT_ID_RE.fullmatch(merchant_id) else None
        if merchant is not None:
            pin_ok = (4 <= len(pin) <= 32 and "\0" not in pin) and merchant.matches_pin(pin)
        else:
            hmac.compare_digest(_hash_pin(pin or "x", self._dummy_salt), self._dummy_digest)
            pin_ok = False

        format_ok = (
            merchant is not None
            and pin_ok
            and bool(VOUCHER_CODE_RE.fullmatch(voucher_code))
            and (idem_key == "" or bool(IDEMPOTENCY_KEY_RE.fullmatch(idem_key)))
        )
        if not format_ok:
            self._limiter.record_failure(client_key, bucket_merchant)
            return RedemptionResult(
                outcome="invalid_credentials",
                http_status=401,
                message=VAGUE_AUTH_ERROR,
            )

        assert merchant is not None
        with self._lock:
            voucher = self._vouchers.get(voucher_code)
            if voucher is None or voucher.merchant_id != merchant.merchant_id:
                self._limiter.record_failure(client_key, merchant.merchant_id)
                return RedemptionResult(
                    outcome="invalid_credentials",
                    http_status=401,
                    message=VAGUE_AUTH_ERROR,
                )

            now = int(self._clock())
            idem_tuple = (merchant.merchant_id, voucher_code, idem_key) if idem_key else None
            if idem_tuple is not None and idem_tuple in self._idempotency:
                prior = self._idempotency[idem_tuple]
                if prior.outcome in ("redeemed", "idempotent_replay"):
                    return replace(
                        prior,
                        outcome="idempotent_replay",
                        http_status=200,
                        message=(
                            f"核销已受理（幂等重放，未重复记账，原核销时间：{_fmt_ts(prior.redeemed_at)}）。 / "
                            f"Already processed (idempotent replay, no duplicate charge; redeemed at {_fmt_ts(prior.redeemed_at)})."
                        ),
                    )
                return prior

            # Live order status & dispute check (takes precedence over redemption).
            effective_status = voucher.order_status
            dispute_frozen = voucher.dispute_frozen
            if self._commerce_store is not None:
                live_status = self._commerce_store.get_order_status(voucher.order_id)
                if live_status is not None:
                    effective_status = live_status
                if self._commerce_store.is_order_dispute_frozen(voucher.order_id):
                    dispute_frozen = True

            if effective_status in REFUND_BLOCKING_STATUSES or dispute_frozen:
                self._vouchers[voucher_code] = replace(voucher, dispute_frozen=True, order_status=effective_status)
                if self._commerce_store is not None:
                    self._commerce_store.freeze_for_redemption_conflict(
                        order_id=voucher.order_id,
                        merchant_id=merchant.merchant_id,
                        voucher_code=voucher_code,
                        order_status=effective_status,
                        timestamp=now,
                    )
                conflict_result = RedemptionResult(
                    outcome="conflict_frozen",
                    http_status=409,
                    message=(
                        f"核销已拒绝：关联订单处于 {effective_status} 或争议冻结状态，已冻结对应佣金结算，以发行方最终状态为准。 / "
                        f"Redemption blocked: order is {effective_status} or dispute-frozen. Commission settlement is frozen pending issuer final status."
                    ),
                    voucher_code=voucher_code,
                    order_ref=_mask_order_ref(voucher.order_id),
                    merchant_name=merchant.display_name,
                    title=scrub_pii(voucher.title, max_len=120),
                )
                if idem_tuple is not None:
                    self._idempotency[idem_tuple] = conflict_result
                return conflict_result

            if voucher.redeemed_at is not None:
                return RedemptionResult(
                    outcome="already_redeemed",
                    http_status=409,
                    message=(
                        f"该核销码已核销（核销时间：{_fmt_ts(voucher.redeemed_at)}），未重复记账。 / "
                        f"Voucher already redeemed at {_fmt_ts(voucher.redeemed_at)}. No duplicate charge."
                    ),
                    voucher_code=voucher_code,
                    order_ref=_mask_order_ref(voucher.order_id),
                    merchant_name=merchant.display_name,
                    redeemed_at=voucher.redeemed_at,
                    title=scrub_pii(voucher.title, max_len=120),
                )

            updated = replace(
                voucher,
                redeemed_at=now,
                redeemed_idempotency_key=idem_key or None,
                redemption_count=voucher.redemption_count + 1,
            )
            self._vouchers[voucher_code] = updated
            if self._commerce_store is not None:
                self._commerce_store.record_audit(
                    now,
                    f"merchant:{merchant.merchant_id}",
                    "voucher_redeem",
                    _mask_order_ref(voucher.order_id),
                    "success",
                    f"voucher=****{voucher_code[-2:]}",
                )
            ok_result = RedemptionResult(
                outcome="redeemed",
                http_status=200,
                message=(
                    f"核销成功（{_fmt_ts(now)}），请勿重复提交。 / "
                    f"Redeemed successfully at {_fmt_ts(now)}. Do not redeem again."
                ),
                voucher_code=voucher_code,
                order_ref=_mask_order_ref(voucher.order_id),
                merchant_name=merchant.display_name,
                redeemed_at=now,
                title=scrub_pii(voucher.title, max_len=120),
            )
            if idem_tuple is not None:
                self._idempotency[idem_tuple] = ok_result
            return ok_result


def _render_redeem_page(
    csrf: str,
    *,
    configured: bool,
    result: RedemptionResult | None = None,
    merchant_id_value: str = "",
) -> Response:
    from .app import COOKIE_POLICY

    result_html = ""
    status_code = 200
    if result is not None:
        status_code = result.http_status
        cls = "rd-result-ok" if result.outcome in ("redeemed", "idempotent_replay") else "rd-result-err"
        role = "status" if result.outcome in ("redeemed", "idempotent_replay") else "alert"
        meta_lines = []
        if result.merchant_name:
            meta_lines.append(f'<div><dt>商户 / Merchant</dt><dd>{_esc(result.merchant_name)}</dd></div>')
        if result.title:
            meta_lines.append(f'<div><dt>项目 / Item</dt><dd>{_esc(result.title)}</dd></div>')
        if result.voucher_code:
            meta_lines.append(f'<div><dt>核销码 / Code</dt><dd><code>{_esc(result.voucher_code)}</code></dd></div>')
        if result.order_ref:
            meta_lines.append(f'<div><dt>订单参考 / Order Ref</dt><dd><code>{_esc(result.order_ref)}</code></dd></div>')
        if result.redeemed_at is not None:
            meta_lines.append(f'<div><dt>核销时间 / Redeemed At</dt><dd><time>{_esc(_fmt_ts(result.redeemed_at))}</time></dd></div>')
        meta_dl = f'<dl class="rd-meta">{"".join(meta_lines)}</dl>' if meta_lines else ""
        result_html = f'''
          <section class="rd-result {cls}" role="{role}">
            <p class="rd-result-msg">{_esc(result.message)}</p>
            {meta_dl}
          </section>'''

    unconfigured_banner = ""
    if not configured:
        unconfigured_banner = (
            '<p class="notice rd-unconfigured" role="status">'
            '核销通道暂未接入商户配置，请联系运营开通。 / '
            'Redemption portal is not configured yet. Please contact Go2China operations.'
            '</p>'
        )

    safe_merchant_val = _esc(scrub_pii(merchant_id_value, max_len=48))
    response = pages.page(
        "合作商户核销 / Merchant Redemption",
        f'''
        <section class="panel rd-panel" aria-labelledby="rd-headline">
          <div class="pk-kicker">G2C · Zero-Install Voucher Portal</div>
          <h1 id="rd-headline" class="rd-title">合作商户核销<br><span class="rd-title-en">Merchant Redemption</span></h1>
          <p class="muted rd-lead">免安装网页核销：输入商户 ID、6 位大写字母数字核销码与商户 PIN。本页不展示旅客护照、电话或支付信息。</p>
          {unconfigured_banner}
          {result_html}
          <form class="rd-form" method="post" action="{PATH}" autocomplete="off">
            {pages.csrf_field(csrf)}
            <label>商户 ID / Merchant ID
              <input name="merchant_id" maxlength="48" autocapitalize="none" autocorrect="off" spellcheck="false" required value="{safe_merchant_val}" placeholder="例如 / e.g. gz_tailor_01">
            </label>
            <label>6 位核销码 / 6-Char Voucher Code
              <input class="rd-code-input" name="voucher_code" maxlength="12" autocapitalize="characters" autocorrect="off" spellcheck="false" required placeholder="例如 / e.g. A7K9P2">
              <small>自动去除空格并转为大写 / Spaces removed &amp; uppercased automatically.</small>
            </label>
            <label>商户 PIN / Merchant PIN
              <input type="password" name="merchant_pin" maxlength="32" inputmode="numeric" autocomplete="off" required placeholder="请输入商户核销 PIN">
            </label>
            <label>幂等键（可选）/ Idempotency Key (Optional)
              <input name="idempotency_key" maxlength="64" autocapitalize="none" autocorrect="off" spellcheck="false" placeholder="断网重试可填写同一键避免重复记账">
            </label>
            <button class="rd-submit" type="submit">确认核销 / Redeem Voucher</button>
          </form>
        </section>
        ''',
        login=True,
        status=status_code,
    )
    response.set_cookie(REDEEM_CSRF_COOKIE, csrf, max_age=900, **COOKIE_POLICY)
    return response


def _client_key(request: Request) -> str:
    if request.client is not None and request.client.host:
        return request.client.host[:64]
    return "local"


def register_redeem_routes(
    app: FastAPI,
    origin: str,
    *,
    store: RedeemStore,
    commerce_store: CommerceStore | None = None,
) -> None:
    from .app import read_form

    if commerce_store is not None and store._commerce_store is None:
        store.bind_commerce_store(commerce_store)

    @app.get(PATH)
    def redeem_form() -> Response:
        return _render_redeem_page(new_token(), configured=store.configured)

    @app.post(PATH)
    async def redeem_submit(request: Request) -> Response:
        fields = await read_form(request, origin, REDEEM_FORM, limit=REDEEM_FORM_LIMIT)
        cookie_csrf = request.cookies.get(REDEEM_CSRF_COOKIE, "")
        form_csrf = fields["csrf"]
        if not TOKEN.fullmatch(form_csrf) or not hmac.compare_digest(form_csrf.encode(), cookie_csrf.encode()):
            raise AccessDenied
        result = await to_thread(
            store.redeem,
            merchant_id_raw=fields["merchant_id"],
            voucher_code_raw=fields["voucher_code"],
            merchant_pin_raw=fields["merchant_pin"],
            idempotency_key_raw=fields["idempotency_key"],
            client_key=_client_key(request),
        )
        # Preserve merchant_id on non-auth retries for mobile ergonomics; never echo PIN.
        echo_merchant = fields["merchant_id"] if result.outcome in ("redeemed", "idempotent_replay", "already_redeemed", "conflict_frozen") else ""
        return _render_redeem_page(
            new_token(),
            configured=store.configured,
            result=result,
            merchant_id_value=echo_merchant,
        )
