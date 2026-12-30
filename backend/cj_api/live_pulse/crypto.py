"""Zero-PII unlinkable cryptographic primitives & coarse bucket quantization for Live Pulse (#2969).

Security properties:
- Per-account 32-byte random salt (`cj_live_pulse_account_salt`) supports instant crypto-shredding
  on `DELETE /v1/live-pulse/identity-salt` or account erasure (`ON DELETE CASCADE`).
- `dedupe_hmac` mixes `place_id` + `signal_type` + `cooldown_epoch` into HMAC-SHA256, making votes
  by the same traveler across different places mathematically unlinkable (no movement graph).
- `device_fp_hmac` uses a daily UTC HKDF/HMAC-derived subkey so device tokens rotate every day and
  are scoped to `(place_id, signal_type)` only (blocks multi-account sybil voting from one phone).
- Coarse time bucketing (`15m` / `1h` / `1d Asia/Shanghai`) matches PG17 `cj_lp_events_quantize_insert`.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
import hashlib
import hmac
import ipaddress
import secrets
from zoneinfo import ZoneInfo

from .taxonomy import SIGNAL_SPECS, SignalType

SALT_BYTES = 32
HMAC_BYTES = 32
UNDO_TTL_SECONDS = 600
SHANGHAI_TZ = ZoneInfo('Asia/Shanghai')


def _require_key(key: bytes, name: str) -> bytes:
    if not isinstance(key, (bytes, bytearray)) or len(key) < 16:
        raise ValueError(f'{name} must be at least 16 bytes')
    return bytes(key)


def generate_account_salt() -> bytes:
    """Return 32 cryptographically random bytes for per-account revocable pseudonymization."""
    return secrets.token_bytes(SALT_BYTES)


def generate_event_id() -> str:
    """Return a closed `lpv_<32-hex>` opaque event identifier."""
    return 'lpv_' + secrets.token_hex(16)


def generate_anomaly_id() -> str:
    """Return a closed `lpa_<32-hex>` opaque anomaly identifier."""
    return 'lpa_' + secrets.token_hex(16)


def derive_daily_device_key(device_pepper: bytes, day_utc: date) -> bytes:
    """Derive a UTC-day-scoped HMAC subkey so device hashes never link across days."""
    pepper = _require_key(device_pepper, 'device_pepper')
    info = b'g2c:live-pulse:device-day:v1:' + day_utc.isoformat().encode('ascii')
    return hmac.new(pepper, info, hashlib.sha256).digest()


def compute_dedupe_hmac(
    dedupe_pepper: bytes,
    salt_bytes: bytes,
    place_id: str,
    signal_type: SignalType | str,
    cooldown_epoch: int,
) -> bytes:
    """Compute place-, signal-, and cooldown-scoped 32-byte HMAC (mathematically unlinkable across places)."""
    pepper = _require_key(dedupe_pepper, 'dedupe_pepper')
    if not isinstance(salt_bytes, (bytes, bytearray)) or len(salt_bytes) != SALT_BYTES:
        raise ValueError('salt_bytes must be exactly 32 bytes')
    st = signal_type.value if isinstance(signal_type, SignalType) else str(signal_type)
    if type(cooldown_epoch) is not int or cooldown_epoch <= 0:
        raise ValueError('cooldown_epoch must be a positive int')
    msg = (
        bytes(salt_bytes)
        + b'\x00'
        + place_id.encode('ascii')
        + b'\x00'
        + st.encode('ascii')
        + b'\x00'
        + str(cooldown_epoch).encode('ascii')
    )
    return hmac.new(pepper, msg, hashlib.sha256).digest()


def compute_device_fp_hmac(
    device_pepper: bytes,
    day_utc: date,
    device_token: str,
    place_id: str,
    signal_type: SignalType | str,
) -> bytes:
    """Compute daily-rotated, place- and signal-scoped 32-byte device fingerprint HMAC."""
    if not isinstance(device_token, str) or not device_token.strip():
        raise ValueError('device_token must be non-empty')
    daily_key = derive_daily_device_key(device_pepper, day_utc)
    st = signal_type.value if isinstance(signal_type, SignalType) else str(signal_type)
    msg = (
        device_token.strip().encode('utf-8')
        + b'\x00'
        + place_id.encode('ascii')
        + b'\x00'
        + st.encode('ascii')
    )
    return hmac.new(daily_key, msg, hashlib.sha256).digest()


def generate_undo_token() -> tuple[str, bytes]:
    """Generate a 24-byte CSPRNG undo token and its 32-byte SHA-256 hash (only hash is stored)."""
    token = secrets.token_urlsafe(24)
    return token, hash_undo_token(token)


def hash_undo_token(token: str) -> bytes:
    """Compute SHA-256 digest of a raw undo token for constant-time verification."""
    if not isinstance(token, str) or not (16 <= len(token) <= 128):
        raise ValueError('invalid_undo_token')
    return hashlib.sha256(token.encode('utf-8')).digest()


def hash_ip_subnet(ip_addr: str, salt: bytes) -> str:
    """One-way hash of IPv4 `/24` or IPv6 `/48` prefix for RAM-only sliding-window rate limiting."""
    key = _require_key(salt, 'ip_hash_salt')
    try:
        parsed = ipaddress.ip_address(ip_addr.strip())
    except ValueError:
        prefix = 'invalid'
    else:
        if isinstance(parsed, ipaddress.IPv4Address):
            net = ipaddress.ip_network(f'{parsed}/24', strict=False)
        else:
            net = ipaddress.ip_network(f'{parsed}/48', strict=False)
        prefix = str(net)
    return hmac.new(key, prefix.encode('ascii'), hashlib.sha256).hexdigest()[:24]


@dataclass(frozen=True)
class BucketQuantization:
    bucket_granularity: str
    time_bucket_utc: datetime
    expires_at: datetime
    cooldown_epoch: int
    device_day_bucket: date
    undo_expires_at: datetime


def bucket_floor_utc(signal_type: SignalType | str, ts_utc: datetime) -> datetime:
    """Floor a UTC timestamp to the coarse bucket boundary of `signal_type` (`15m` / `1h` / `1d Asia/Shanghai`)."""
    if ts_utc.tzinfo is None:
        raise ValueError('timezone-aware UTC datetime required')
    ts = ts_utc.astimezone(timezone.utc)
    st = signal_type if isinstance(signal_type, SignalType) else SignalType(signal_type)
    gran = SIGNAL_SPECS[st].bucket_granularity
    if gran == '15m':
        minute_floor = (ts.minute // 15) * 15
        return ts.replace(minute=minute_floor, second=0, microsecond=0)
    if gran == '1h':
        return ts.replace(minute=0, second=0, microsecond=0)
    local_dt = ts.astimezone(SHANGHAI_TZ)
    return local_dt.replace(hour=0, minute=0, second=0, microsecond=0).astimezone(timezone.utc)


def quarantine_bucket_cutoff(
    signal_type: SignalType | str,
    now_utc: datetime,
    window_hours: int,
) -> datetime:
    """Return granularity-aware bucket cutoff so coarse `1d`/`1h` buckets overlapping the window match."""
    if now_utc.tzinfo is None:
        raise ValueError('timezone-aware UTC datetime required')
    clamped_hours = max(1, min(int(window_hours), 72))
    raw_cutoff = now_utc.astimezone(timezone.utc) - timedelta(hours=clamped_hours)
    return bucket_floor_utc(signal_type, raw_cutoff)


def quantize_bucket(
    signal_type: SignalType | str,
    now_utc: datetime,
    backdate_seconds: int = 0,
) -> BucketQuantization:
    """Deterministically quantize event timestamps identically to PG17 `cj_lp_events_quantize_insert`."""
    if now_utc.tzinfo is None:
        raise ValueError('timezone-aware UTC datetime required')
    now = now_utc.astimezone(timezone.utc)
    st = signal_type if isinstance(signal_type, SignalType) else SignalType(signal_type)
    spec = SIGNAL_SPECS[st]
    clamped_backdate = max(0, min(int(backdate_seconds), spec.max_offline_age_seconds))
    effective = now - timedelta(seconds=clamped_backdate)
    epoch = int(effective.timestamp())

    bucket = bucket_floor_utc(st, effective)
    granularity = spec.bucket_granularity

    expires_at = bucket + timedelta(seconds=spec.hard_ttl_seconds)
    cooldown_epoch = max(1, epoch // spec.cooldown_seconds)
    return BucketQuantization(
        bucket_granularity=granularity,
        time_bucket_utc=bucket,
        expires_at=expires_at,
        cooldown_epoch=cooldown_epoch,
        device_day_bucket=now.date(),
        undo_expires_at=now + timedelta(seconds=UNDO_TTL_SECONDS),
    )
