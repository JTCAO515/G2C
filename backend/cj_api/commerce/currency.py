"""Canonical ISO-4217 currency minor-unit precision table and conversion helpers (ADR-0018).

Prevents zero-decimal currency over-charging (e.g. JPY/KRW/VND multiplied by 100) and
three-decimal currency under-charging (e.g. BHD/KWD/OMR multiplied by 100 instead of 1000).
"""
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import re

_CURRENCY_RE = re.compile(r'^[A-Z]{3}$')

# ISO-4217 / Stripe zero-decimal currencies (exponent = 0, minor multiplier = 1).
ZERO_DECIMAL_CURRENCIES: frozenset[str] = frozenset((
    'BIF', 'CLP', 'DJF', 'GNF', 'JPY', 'KMF', 'KRW', 'MGA',
    'PYG', 'RWF', 'UGX', 'VND', 'VUV', 'XAF', 'XOF', 'XPF',
))

# ISO-4217 three-decimal currencies (exponent = 3, minor multiplier = 1000).
THREE_DECIMAL_CURRENCIES: frozenset[str] = frozenset((
    'BHD', 'IQD', 'JOD', 'KWD', 'LYD', 'OMR', 'TND',
))


def validate_currency(currency: str) -> str:
    if not isinstance(currency, str):
        raise ValueError('currency must be 3 uppercase ISO letters')
    code = currency.strip().upper()
    if not _CURRENCY_RE.fullmatch(code):
        raise ValueError('currency must be 3 uppercase ISO letters')
    return code


def currency_exponent(currency: str) -> int:
    """Return ISO-4217 minor-unit decimal places (0, 2, or 3) for a validated 3-letter currency."""
    code = validate_currency(currency)
    if code in ZERO_DECIMAL_CURRENCIES:
        return 0
    if code in THREE_DECIMAL_CURRENCIES:
        return 3
    return 2


def currency_minor_multiplier(currency: str) -> int:
    """Return integer minor-unit multiplier (1, 100, or 1000) for a validated 3-letter currency."""
    exp = currency_exponent(currency)
    if exp == 0:
        return 1
    if exp == 3:
        return 1000
    return 100


def decimal_amount_to_minor(
    amount: Decimal | str | int | float,
    *,
    currency: str,
    divisor: int = 1,
) -> int:
    """Convert decimal currency amount (optionally scaled by supplier divisor) to ISO-4217 minor units."""
    if isinstance(amount, bool) or isinstance(divisor, bool) or type(divisor) is not int or divisor <= 0:
        raise ValueError('invalid monetary amount or divisor')
    code = validate_currency(currency)
    try:
        value = Decimal(str(amount)) / Decimal(divisor)
    except (InvalidOperation, ValueError, ZeroDivisionError) as exc:
        raise ValueError('invalid monetary amount') from exc
    if not value.is_finite() or value < 0:
        raise ValueError('monetary amount must be finite and non-negative')
    multiplier = Decimal(currency_minor_multiplier(code))
    return int((value * multiplier).quantize(Decimal('1'), rounding=ROUND_HALF_UP))


def format_iso4217_minor(
    amount_minor: int,
    currency: str,
    *,
    thousands_sep: bool = False,
) -> str:
    """Format an integer minor-unit amount deterministically per ISO-4217 exponent."""
    if type(amount_minor) is not int:
        raise ValueError('amount_minor must be an integer')
    code = validate_currency(currency)
    sign = '-' if amount_minor < 0 else ''
    abs_val = abs(amount_minor)
    exp = currency_exponent(code)
    if exp == 0:
        whole_str = f'{abs_val:,}' if thousands_sep else str(abs_val)
        return f'{sign}{code} {whole_str}'
    scale = 1000 if exp == 3 else 100
    whole, frac = divmod(abs_val, scale)
    whole_str = f'{whole:,}' if thousands_sep else str(whole)
    return f'{sign}{code} {whole_str}.{frac:0{exp}d}'
