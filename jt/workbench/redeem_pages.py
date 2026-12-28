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

import asyncio
from asyncio import to_thread
from collections import OrderedDict, deque
from collections.abc import Callable, Iterable
from dataclasses import dataclass, replace
from datetime import UTC, datetime
import hashlib
import hmac
import ipaddress
import re
import secrets
from threading import RLock
import time
from typing import Literal
from weakref import WeakKeyDictionary

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import Response

from . import pages
from .auth import AccessDenied
from .commerce_console import (
    REFUND_BLOCKING_STATUSES,
    CommerceStore,
    _esc,
    scrub_pii,
)
from .security import TOKEN, new_token

PATH = "/redeem"
REDEEM_CSRF_COOKIE = "__Host-jt-redeem-csrf"
REDEEM_FORM = ("merchant_id", "voucher_code", "merchant_pin", "idempotency_key", "csrf")
REDEEM_FORM_LIMIT = 4096
PIN_MIN_LENGTH = 6
PIN_MAX_LENGTH = 32
PIN_MAX_INPUT_LEN = 128
DEFAULT_RATE_MAX_KEYS = 4096
DEFAULT_IDEMPOTENCY_TTL_SECONDS = 86_400.0
DEFAULT_MAX_IDEMPOTENCY_ENTRIES = 4096
MAX_CONCURRENT_AUTH = 4
UNATTRIBUTED_CLIENT = "unattributed"
UNKNOWN_MERCHANT_BUCKET = "__unknown__"
TRUSTED_STORE_IP_TTL_SECONDS = 86_400.0
MAX_TRUSTED_IPS_PER_MERCHANT = 64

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
INVALID_IDEM_KEY_ERROR = (
    "幂等键格式无效：仅支持 1-64 位字母、数字及 _ . : - 字符。 / "
    "Invalid idempotency key: use 1-64 characters from A-Z, a-z, 0-9, _, ., :, -."
)

AttemptTicket = tuple[str, str, tuple[float, int], bool, bool]


def _hash_pin(pin: str, salt: bytes, iterations: int = PIN_ITERATIONS) -> bytes:
    return hashlib.pbkdf2_hmac("sha256", pin.encode("utf-8"), salt, iterations)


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
        if not PIN_MIN_LENGTH <= len(clean_pin) <= PIN_MAX_LENGTH or "\0" in clean_pin:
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
        "invalid_idempotency_key",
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
    """Thread-safe bounded LRU sliding-window rate limiter with atomic attempt reservation."""

    def __init__(
        self,
        *,
        per_pair_limit: int = 5,
        per_merchant_limit: int = 10,
        per_client_limit: int = 15,
        window_seconds: float = 60.0,
        max_keys: int = DEFAULT_RATE_MAX_KEYS,
        monotonic: Callable[[], float] = time.monotonic,
    ) -> None:
        if max_keys < 1:
            raise ValueError("max_keys must be >= 1")
        if window_seconds <= 0:
            raise ValueError("window_seconds must be > 0")
        self._pair_limit = per_pair_limit
        self._merchant_limit = per_merchant_limit
        self._client_limit = per_client_limit
        self._window = window_seconds
        self._max_keys = max_keys
        self._monotonic = monotonic
        self._lock = RLock()
        self._seq = 0
        self._pair_hits: OrderedDict[tuple[str, str], deque[tuple[float, int]]] = OrderedDict()
        self._merchant_hits: OrderedDict[str, deque[tuple[float, int]]] = OrderedDict()
        self._client_hits: OrderedDict[str, deque[tuple[float, int]]] = OrderedDict()

    def _get_pruned(self, buckets: OrderedDict, key: object, now: float) -> deque[tuple[float, int]] | None:
        bucket = buckets.get(key)
        if bucket is None:
            return None
        cutoff = now - self._window
        while bucket and bucket[0][0] <= cutoff:
            bucket.popleft()
        if not bucket:
            buckets.pop(key, None)
            return None
        buckets.move_to_end(key)
        return bucket

    def _prune_expired_all(self, buckets: OrderedDict, now: float) -> None:
        cutoff = now - self._window
        for key in list(buckets.keys()):
            bucket = buckets.get(key)
            if bucket is None:
                continue
            while bucket and bucket[0][0] <= cutoff:
                bucket.popleft()
            if not bucket:
                buckets.pop(key, None)

    def _can_allocate(self, buckets: OrderedDict, key: object, now: float) -> bool:
        """Fail-closed capacity check: prune expired buckets, NEVER evict active unexpired buckets."""
        if self._get_pruned(buckets, key, now) is not None:
            return True
        if len(buckets) < self._max_keys:
            return True
        self._prune_expired_all(buckets, now)
        return len(buckets) < self._max_keys

    def _append_bounded(self, buckets: OrderedDict, key: object, entry: tuple[float, int], now: float) -> bool:
        bucket = self._get_pruned(buckets, key, now)
        if bucket is None:
            if len(buckets) >= self._max_keys:
                self._prune_expired_all(buckets, now)
                if len(buckets) >= self._max_keys:
                    return False
            bucket = deque()
            buckets[key] = bucket
        bucket.append(entry)
        return True

    def _next_entry(self, now: float) -> tuple[float, int]:
        self._seq += 1
        return (now, self._seq)

    def is_limited(
        self,
        client_key: str,
        merchant_key: str,
        *,
        known_merchant: bool = True,
        skip_merchant_limit: bool = False,
        skip_client_limit: bool = False,
    ) -> bool:
        """Read-only check; never allocates new keys and checks client_key first."""
        effective_merchant = merchant_key if known_merchant else UNKNOWN_MERCHANT_BUCKET
        with self._lock:
            now = self._monotonic()
            if not skip_client_limit:
                client_b = self._get_pruned(self._client_hits, client_key, now)
                if client_b is not None and len(client_b) >= self._client_limit:
                    return True
            if known_merchant and not skip_merchant_limit:
                merch_b = self._get_pruned(self._merchant_hits, effective_merchant, now)
                if merch_b is not None and len(merch_b) >= self._merchant_limit:
                    return True
            pair_b = self._get_pruned(self._pair_hits, (client_key, effective_merchant), now)
            return pair_b is not None and len(pair_b) >= self._pair_limit

    def try_acquire_attempt(
        self,
        client_key: str,
        merchant_key: str,
        *,
        known_merchant: bool = True,
        skip_merchant_limit: bool = False,
        skip_client_limit: bool = False,
    ) -> AttemptTicket | None:
        """Atomically reserve one failure slot before PBKDF2; release on valid auth.

        Fail-closed when any active bucket table is saturated (never LRU-evicts live lockouts).
        Unknown merchants never allocate per-merchant keys in `_merchant_hits`.
        """
        effective_merchant = merchant_key if known_merchant else UNKNOWN_MERCHANT_BUCKET
        track_merchant = known_merchant and not skip_merchant_limit
        track_client = not skip_client_limit
        with self._lock:
            now = self._monotonic()
            # Check client_key FIRST so a rate-limited client cannot allocate merchant/pair buckets.
            if track_client:
                client_b = self._get_pruned(self._client_hits, client_key, now)
                if client_b is not None and len(client_b) >= self._client_limit:
                    return None
            if track_merchant:
                merch_b = self._get_pruned(self._merchant_hits, effective_merchant, now)
                if merch_b is not None and len(merch_b) >= self._merchant_limit:
                    return None
            pair_key = (client_key, effective_merchant)
            pair_b = self._get_pruned(self._pair_hits, pair_key, now)
            if pair_b is not None and len(pair_b) >= self._pair_limit:
                return None

            # Verify capacity across all target tables BEFORE mutating any bucket (atomic fail-closed).
            if track_client and not self._can_allocate(self._client_hits, client_key, now):
                return None
            if track_merchant and not self._can_allocate(self._merchant_hits, effective_merchant, now):
                return None
            if not self._can_allocate(self._pair_hits, pair_key, now):
                return None

            entry = self._next_entry(now)
            if track_client:
                self._append_bounded(self._client_hits, client_key, entry, now)
            if track_merchant:
                self._append_bounded(self._merchant_hits, effective_merchant, entry, now)
            self._append_bounded(self._pair_hits, pair_key, entry, now)
            return (client_key, effective_merchant, entry, track_merchant, track_client)

    def release_attempt(self, ticket: AttemptTicket) -> None:
        """Release a previously reserved attempt after valid merchant/voucher verification."""
        client_key, merchant_key, entry, track_merchant, track_client = ticket
        with self._lock:
            targets: list[tuple[OrderedDict, object]] = [(self._pair_hits, (client_key, merchant_key))]
            if track_client:
                targets.append((self._client_hits, client_key))
            if track_merchant:
                targets.append((self._merchant_hits, merchant_key))
            for buckets, key in targets:
                bucket = buckets.get(key)
                if bucket is None:
                    continue
                if entry in bucket:
                    bucket.remove(entry)
                if not bucket:
                    buckets.pop(key, None)

    def record_failure(self, client_key: str, merchant_key: str, *, known_merchant: bool = True) -> None:
        effective_merchant = merchant_key if known_merchant else UNKNOWN_MERCHANT_BUCKET
        with self._lock:
            now = self._monotonic()
            entry = self._next_entry(now)
            self._append_bounded(self._client_hits, client_key, entry, now)
            if known_merchant:
                self._append_bounded(self._merchant_hits, effective_merchant, entry, now)
            self._append_bounded(self._pair_hits, (client_key, effective_merchant), entry, now)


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
        idempotency_ttl_seconds: float = DEFAULT_IDEMPOTENCY_TTL_SECONDS,
        max_idempotency_entries: int = DEFAULT_MAX_IDEMPOTENCY_ENTRIES,
        dummy_iterations: int = PIN_ITERATIONS,
    ) -> None:
        if idempotency_ttl_seconds <= 0:
            raise ValueError("idempotency_ttl_seconds must be > 0")
        if max_idempotency_entries < 1:
            raise ValueError("max_idempotency_entries must be >= 1")
        self._lock = RLock()
        self.configured = configured
        self._merchants: dict[str, MerchantCredential] = {m.merchant_id: m for m in merchants}
        self._vouchers: dict[str, VoucherRecord] = {
            normalize_voucher_code(v.voucher_code): replace(v, voucher_code=normalize_voucher_code(v.voucher_code))
            for v in vouchers
        }
        self._idempotency: OrderedDict[tuple[str, str, str], tuple[float, RedemptionResult]] = OrderedDict()
        self._idempotency_ttl = idempotency_ttl_seconds
        self._max_idempotency = max_idempotency_entries
        self._commerce_store = commerce_store
        self._limiter = rate_limiter if rate_limiter is not None else RedeemRateLimiter()
        self._clock = clock
        self._dummy_iterations = dummy_iterations
        self._dummy_salt = secrets.token_bytes(16)
        self._dummy_digest = _hash_pin(secrets.token_urlsafe(16), self._dummy_salt, dummy_iterations)
        self._trusted_store_ips: dict[str, OrderedDict[str, float]] = {}

    @staticmethod
    def _is_attributable_ip(client_key: str) -> bool:
        return _normalize_ip(client_key) is not None

    def _is_trusted_store_ip(self, merchant_id: str, client_key: str, now: float) -> bool:
        if not self._is_attributable_ip(client_key):
            return False
        ips = self._trusted_store_ips.get(merchant_id)
        if not ips:
            return False
        ts = ips.get(client_key)
        if ts is None:
            return False
        if now - ts > TRUSTED_STORE_IP_TTL_SECONDS:
            ips.pop(client_key, None)
            return False
        return True

    def _mark_trusted_store_ip(self, merchant_id: str, client_key: str, now: float) -> None:
        if not self._is_attributable_ip(client_key):
            return
        ips = self._trusted_store_ips.setdefault(merchant_id, OrderedDict())
        ips.pop(client_key, None)
        while len(ips) >= MAX_TRUSTED_IPS_PER_MERCHANT:
            ips.popitem(last=False)
        ips[client_key] = now

    def _revoke_trusted_store_ip(self, merchant_id: str, client_key: str) -> None:
        ips = self._trusted_store_ips.get(merchant_id)
        if ips is not None:
            ips.pop(client_key, None)

    def _get_idempotency(self, key: tuple[str, str, str], now: float) -> RedemptionResult | None:
        record = self._idempotency.get(key)
        if record is None:
            return None
        stored_at, result = record
        if now - stored_at > self._idempotency_ttl:
            self._idempotency.pop(key, None)
            return None
        self._idempotency.move_to_end(key)
        return result

    def _put_idempotency(self, key: tuple[str, str, str], result: RedemptionResult, now: float) -> None:
        self._idempotency.pop(key, None)
        if len(self._idempotency) >= self._max_idempotency:
            expired = [k for k, (ts, _) in self._idempotency.items() if now - ts > self._idempotency_ttl]
            for k in expired:
                self._idempotency.pop(k, None)
            while len(self._idempotency) >= self._max_idempotency:
                self._idempotency.popitem(last=False)
        self._idempotency[key] = (now, result)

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
        now_pre = float(self._clock())
        with self._lock:
            merchant = self._merchants.get(merchant_id) if MERCHANT_ID_RE.fullmatch(merchant_id) else None
            trusted_ip = (
                merchant is not None and self._is_trusted_store_ip(merchant.merchant_id, client_key, now_pre)
            )

        known_merchant = merchant is not None
        bucket_merchant = merchant.merchant_id if known_merchant else UNKNOWN_MERCHANT_BUCKET
        # Bare UNATTRIBUTED_CLIENT never enforces a single shared global per_client_limit across merchants.
        skip_client_limit = client_key == UNATTRIBUTED_CLIENT
        ticket = self._limiter.try_acquire_attempt(
            client_key,
            bucket_merchant,
            known_merchant=known_merchant,
            skip_merchant_limit=trusted_ip,
            skip_client_limit=skip_client_limit,
        )
        if ticket is None:
            return RedemptionResult(
                outcome="rate_limited",
                http_status=429,
                message=RATE_LIMIT_ERROR,
            )

        voucher_code = normalize_voucher_code(voucher_code_raw)
        pin = merchant_pin_raw.strip()
        idem_key = idempotency_key_raw.strip()

        # Always execute PBKDF2 even for malformed/short/overlong PIN or unknown merchant
        # to eliminate timing side channels.
        pin_format_ok = PIN_MIN_LENGTH <= len(pin) <= PIN_MAX_LENGTH and "\0" not in pin
        if merchant is not None and pin_format_ok:
            pin_ok = merchant.matches_pin(pin)
        else:
            hmac.compare_digest(
                _hash_pin((pin or "x")[:PIN_MAX_INPUT_LEN], self._dummy_salt, self._dummy_iterations),
                self._dummy_digest,
            )
            pin_ok = False

        if merchant is None or not pin_ok or not VOUCHER_CODE_RE.fullmatch(voucher_code):
            if merchant is not None and trusted_ip:
                with self._lock:
                    self._revoke_trusted_store_ip(merchant.merchant_id, client_key)
            return RedemptionResult(
                outcome="invalid_credentials",
                http_status=401,
                message=VAGUE_AUTH_ERROR,
            )

        # Acquire CommerceStore lock BEFORE RedeemStore lock (fixed order) so live order/dispute checks
        # and redemption mutations are atomic and deadlock-free.
        commerce = self._commerce_store
        if commerce is not None:
            commerce._lock.acquire()
        try:
            with self._lock:
                voucher = self._vouchers.get(voucher_code)
                if voucher is None or voucher.merchant_id != merchant.merchant_id:
                    if trusted_ip:
                        self._revoke_trusted_store_ip(merchant.merchant_id, client_key)
                    return RedemptionResult(
                        outcome="invalid_credentials",
                        http_status=401,
                        message=VAGUE_AUTH_ERROR,
                    )

                # Authentication and voucher ownership succeeded; release pre-reserved failure slot
                # and record this attributable store IP as verified for this merchant.
                self._limiter.release_attempt(ticket)
                now = float(self._clock())
                now_int = int(now)
                self._mark_trusted_store_ip(merchant.merchant_id, client_key, now)

                if idem_key != "" and not IDEMPOTENCY_KEY_RE.fullmatch(idem_key):
                    return RedemptionResult(
                        outcome="invalid_idempotency_key",
                        http_status=400,
                        message=INVALID_IDEM_KEY_ERROR,
                        merchant_name=merchant.display_name,
                    )

                idem_tuple = (merchant.merchant_id, voucher_code, idem_key) if idem_key else None

                # Live order status & dispute check MUST run BEFORE cached idempotency replay so a
                # concurrent/subsequent refund or dispute is NEVER masked by a stale 200 replay.
                effective_status = voucher.order_status
                dispute_frozen = voucher.dispute_frozen
                if commerce is not None:
                    live_status = commerce.get_order_status(voucher.order_id)
                    if live_status is not None:
                        effective_status = live_status
                    if commerce.is_order_dispute_frozen(voucher.order_id):
                        dispute_frozen = True

                if effective_status in REFUND_BLOCKING_STATUSES or dispute_frozen:
                    self._vouchers[voucher_code] = replace(voucher, dispute_frozen=True, order_status=effective_status)
                    if commerce is not None:
                        commerce.freeze_for_redemption_conflict(
                            order_id=voucher.order_id,
                            merchant_id=merchant.merchant_id,
                            voucher_code=voucher_code,
                            order_status=effective_status,
                            timestamp=now_int,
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
                        self._put_idempotency(idem_tuple, conflict_result, now)
                    return conflict_result

                if idem_tuple is not None:
                    prior = self._get_idempotency(idem_tuple, now)
                    if prior is not None:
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
                    redeemed_at=now_int,
                    redeemed_idempotency_key=idem_key or None,
                    redemption_count=voucher.redemption_count + 1,
                )
                self._vouchers[voucher_code] = updated
                if commerce is not None:
                    commerce.record_audit(
                        now_int,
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
                        f"核销成功（{_fmt_ts(now_int)}），请勿重复提交。 / "
                        f"Redeemed successfully at {_fmt_ts(now_int)}. Do not redeem again."
                    ),
                    voucher_code=voucher_code,
                    order_ref=_mask_order_ref(voucher.order_id),
                    merchant_name=merchant.display_name,
                    redeemed_at=now_int,
                    title=scrub_pii(voucher.title, max_len=120),
                )
                if idem_tuple is not None:
                    self._put_idempotency(idem_tuple, ok_result, now)
                return ok_result
        finally:
            if commerce is not None:
                commerce._lock.release()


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
              <input type="password" name="merchant_pin" minlength="6" maxlength="32" inputmode="numeric" autocomplete="off" required placeholder="请输入至少 6 位商户核销 PIN">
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


def _normalize_ip(raw: str) -> str | None:
    try:
        addr = ipaddress.ip_address(raw.strip())
    except ValueError:
        return None
    if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped is not None:
        addr = addr.ipv4_mapped
    return addr.compressed


def _client_key(request: Request, *, trusted_proxy: bool = False) -> str:
    """Extract client IP safely: never trust forwarded headers on direct TCP connections."""
    if request.client is not None and request.client.host:
        normalized = _normalize_ip(request.client.host)
        return normalized if normalized is not None else request.client.host[:64]
    if trusted_proxy and getattr(request.state, "via_socket", False):
        real_ips = request.headers.getlist("x-real-ip")
        if real_ips:
            if len(real_ips) != 1 or "," in real_ips[0]:
                return UNATTRIBUTED_CLIENT
            return _normalize_ip(real_ips[0]) or UNATTRIBUTED_CLIENT
        forwarded = request.headers.getlist("x-forwarded-for")
        if len(forwarded) == 1:
            rightmost = forwarded[0].rsplit(",", 1)[-1]
            return _normalize_ip(rightmost) or UNATTRIBUTED_CLIENT
        return UNATTRIBUTED_CLIENT
    return "local"


def _effective_client_key(request: Request, *, trusted_proxy: bool = False, csrf_token: str = "") -> str:
    """Scope unattributed requests by verified CSRF cookie hash so missing proxy headers never lock all merchants."""
    key = _client_key(request, trusted_proxy=trusted_proxy)
    if key == UNATTRIBUTED_CLIENT and csrf_token:
        fp = hashlib.sha256(csrf_token.encode("utf-8")).hexdigest()[:24]
        return f"{UNATTRIBUTED_CLIENT}:{fp}"
    return key


def _effective_redeem_csrf(request: Request) -> str:
    existing = request.cookies.get(REDEEM_CSRF_COOKIE, "")
    if TOKEN.fullmatch(existing):
        return existing
    return new_token()


def register_redeem_routes(
    app: FastAPI,
    origin: str,
    *,
    store: RedeemStore,
    commerce_store: CommerceStore | None = None,
    trusted_proxy: bool = False,
    max_concurrent_auth: int = MAX_CONCURRENT_AUTH,
) -> None:
    from .app import read_form

    if max_concurrent_auth < 1:
        raise ValueError("max_concurrent_auth must be >= 1")
    if commerce_store is not None and store._commerce_store is None:
        store.bind_commerce_store(commerce_store)

    semaphores: WeakKeyDictionary[asyncio.AbstractEventLoop, asyncio.Semaphore] = WeakKeyDictionary()

    def _auth_semaphore() -> asyncio.Semaphore:
        loop = asyncio.get_running_loop()
        sem = semaphores.get(loop)
        if sem is None:
            sem = asyncio.Semaphore(max_concurrent_auth)
            semaphores[loop] = sem
        return sem

    @app.get(PATH)
    def redeem_form(request: Request) -> Response:
        return _render_redeem_page(_effective_redeem_csrf(request), configured=store.configured)

    @app.post(PATH)
    async def redeem_submit(request: Request) -> Response:
        fields = await read_form(request, origin, REDEEM_FORM, limit=REDEEM_FORM_LIMIT)
        cookie_csrf = request.cookies.get(REDEEM_CSRF_COOKIE, "")
        form_csrf = fields["csrf"]
        if not TOKEN.fullmatch(form_csrf) or not hmac.compare_digest(form_csrf.encode(), cookie_csrf.encode()):
            raise AccessDenied
        if len(fields["merchant_pin"]) > PIN_MAX_INPUT_LEN:
            raise HTTPException(400, "表单有误。")
        client_key = _effective_client_key(request, trusted_proxy=trusted_proxy, csrf_token=cookie_csrf)
        async with _auth_semaphore():
            result = await to_thread(
                store.redeem,
                merchant_id_raw=fields["merchant_id"],
                voucher_code_raw=fields["voucher_code"],
                merchant_pin_raw=fields["merchant_pin"],
                idempotency_key_raw=fields["idempotency_key"],
                client_key=client_key,
            )
        # Preserve merchant_id on non-auth retries for mobile ergonomics; never echo PIN.
        echo_merchant = (
            fields["merchant_id"]
            if result.outcome in ("redeemed", "idempotent_replay", "already_redeemed", "conflict_frozen", "invalid_idempotency_key")
            else ""
        )
        # Preserve valid double-submit CSRF token within session TTL so weak-network retries hit idempotency.
        return _render_redeem_page(
            cookie_csrf,
            configured=store.configured,
            result=result,
            merchant_id_value=echo_merchant,
        )
