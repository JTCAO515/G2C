"""Read and cache the ECB's published euro reference rates for internal testers."""

from contextlib import closing, suppress
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from http.client import HTTPException, HTTPSConnection
import json
import math
import re
from secrets import token_hex
import sqlite3
from typing import Literal
from xml.etree import ElementTree
from zoneinfo import ZoneInfo

from .plugin_tools import PluginError, register_plugin
from .taxi_tools import WireModel


VERSION = 'CURRENCY.1'
ROUTE = '/v1/tools/currency/rates'
ECB_HOST = 'www.ecb.europa.eu'
ECB_DAILY = '/stats/eurofxref/eurofxref-daily.xml'
ECB_ZONE = ZoneInfo('Europe/Berlin')
ECB_XML = '{http://www.ecb.int/vocabulary/2002-08-01/eurofxref}Cube'
MAX_RESPONSE = 65536
CURRENCY = re.compile('[A-Z]{3}')
RATE = re.compile(r'[0-9]{1,9}(?:\.[0-9]{1,12})?')
IN_FLIGHT_LEASE = timedelta(minutes=1)
RETRY_COOLDOWN = timedelta(minutes=5)
PENDING_PREFIX = 'pending:'
RETRY_PREFIX = 'retry:'


class CurrencyRequest(WireModel):
    version: Literal['CURRENCY.1']


def read_ecb():
    try:
        with closing(HTTPSConnection(ECB_HOST, timeout=8)) as connection:
            connection.request('GET', ECB_DAILY, headers={'Accept': 'application/xml'})
            with closing(connection.getresponse()) as response:
                if response.status != 200:
                    raise PluginError(502, 'supplier_unavailable')
                return response.read(MAX_RESPONSE + 1)
    except TimeoutError:
        raise PluginError(504, 'supplier_timeout') from None
    except (OSError, HTTPException):
        raise PluginError(502, 'supplier_unavailable') from None


def ecb_snapshot(raw, today):
    try:
        if len(raw) > MAX_RESPONSE or b'<!' in raw:
            raise ValueError('unsafe ECB document')
        entry, = ElementTree.fromstring(raw).findall(f'./{ECB_XML}/{ECB_XML}')
        published = datetime.strptime(entry.attrib['time'], '%Y-%m-%d').date()
        if published > today:
            raise ValueError('future ECB reference date')
        rates = {'EUR': '1'}
        for row in entry:
            code, rate = row.attrib['currency'], row.attrib['rate']
            if (row.tag != ECB_XML or code in rates or not CURRENCY.fullmatch(code)
                    or not RATE.fullmatch(rate) or Decimal(rate) <= 0):
                raise ValueError('invalid ECB reference rate')
            rates[code] = rate
        if 'CNY' not in rates:
            raise ValueError('ECB reference rates omit CNY')
    except (ElementTree.ParseError, KeyError, ValueError):
        raise PluginError(502, 'supplier_unavailable') from None
    return dict(version=VERSION, source='ECB', base='EUR', date=published.isoformat(), rates=rates)


def _deadline_passed(stored, prefix, now_ts):
    raw = stored[len(prefix):]
    if prefix == PENDING_PREFIX:
        raw, sep, nonce = raw.partition(':')
        if not sep or not nonce:
            return None
    try:
        deadline = float(raw)
    except ValueError:
        return None
    if not math.isfinite(deadline):
        return None
    return now_ts >= deadline


class CurrencyRates:
    def __init__(self, state_path, *, fetch=read_ecb, clock=lambda: datetime.now(ECB_ZONE)):
        self.state_uri = state_path.absolute().as_uri() + '?mode=rw'
        self.fetch = fetch
        self.clock = clock

    def _claim(self, window, now_ts):
        claim = f'{PENDING_PREFIX}{now_ts + IN_FLIGHT_LEASE.total_seconds():.6f}:{token_hex(8)}'
        with closing(sqlite3.connect(self.state_uri, uri=True)) as db:
            for _ in range(2):
                with db:
                    db.execute('CREATE TABLE IF NOT EXISTS ecb_rates (window TEXT PRIMARY KEY, snapshot TEXT)')
                    if db.execute('INSERT OR IGNORE INTO ecb_rates VALUES (?,?)', (window, claim)).rowcount:
                        return claim, None
                    row = db.execute('SELECT snapshot FROM ecb_rates WHERE window=?', (window,)).fetchone()
                    if row is None:
                        continue
                    stored, = row
                    if stored is None:
                        reclaim = True
                    elif stored.startswith(PENDING_PREFIX):
                        reclaim = _deadline_passed(stored, PENDING_PREFIX, now_ts)
                    elif stored.startswith(RETRY_PREFIX):
                        reclaim = _deadline_passed(stored, RETRY_PREFIX, now_ts)
                    else:
                        return None, json.loads(stored)
                    if reclaim is True:
                        if db.execute('UPDATE ecb_rates SET snapshot=? WHERE window=? AND snapshot IS ?',
                                      (claim, window, stored)).rowcount:
                            return claim, None
                        continue
                    raise PluginError(503, 'unavailable')
        raise PluginError(503, 'unavailable')

    def _finish(self, window, claim, snapshot_json):
        with closing(sqlite3.connect(self.state_uri, uri=True)) as db, db:
            db.execute('UPDATE ecb_rates SET snapshot=? WHERE window=? AND snapshot=?',
                       (snapshot_json, window, claim))

    def _release(self, window, claim):
        with closing(sqlite3.connect(self.state_uri, uri=True)) as db, db:
            db.execute('DELETE FROM ecb_rates WHERE window=? AND snapshot=?', (window, claim))

    def rates(self, _request, reserve):
        now = self.clock().astimezone(ECB_ZONE)
        now_ts = now.timestamp()
        window = (now - timedelta(hours=17)).date().isoformat()
        try:
            claim, cached = self._claim(window, now_ts)
        except (sqlite3.Error, json.JSONDecodeError):
            raise PluginError(503, 'unavailable') from None
        if claim is None:
            return cached

        reserved = False
        try:
            reserve('ecb:daily_reference', None)
            reserved = True
            result = ecb_snapshot(self.fetch(), now.date())
        except Exception:
            with suppress(sqlite3.Error):
                if reserved:
                    self._finish(window, claim, f'{RETRY_PREFIX}{now_ts + RETRY_COOLDOWN.total_seconds():.6f}')
                else:
                    self._release(window, claim)
            raise
        except BaseException:
            with suppress(sqlite3.Error):
                self._release(window, claim)
            raise

        try:
            self._finish(window, claim, json.dumps(result))
        except sqlite3.Error:
            raise PluginError(503, 'unavailable') from None
        return result


def register_currency_route(app, *, currency=None, checker=None, internal=frozenset(), calls=None):
    register_plugin(app, ROUTE, CurrencyRequest, currency.rates if currency else None, enabled=currency is not None,
                    checker=checker, internal=internal, calls=calls, limit=None, count_provider_calls=True)


# F3-c (#2735): the model's convert_currency call, on the same ECB snapshot. Pure: no network, no clock of its own.
CONVERSION = 'CURRENCY-convert.1'
AMOUNT = re.compile(r'[0-9]{1,12}(?:\.[0-9]{1,6})?')
ECB_PAGE = 'https://www.ecb.europa.eu/stats/policy_and_exchange_rates/euro_reference_exchange_rates/html/index.en.html'
SOURCE_NAME = 'ECB euro foreign exchange reference rates'
NOTE = ('A daily reference rate published once on each working day, not live and not a bank, card or cash rate; '
        'what a bank or card charges will differ.')


def conversion_query(value):
    """The strict form of the model's arguments, or ValueError."""
    if (type(value) is not dict or set(value) != {'amount', 'from_currency', 'to_currency'}
            or any(type(item) is not str for item in value.values())):
        raise ValueError('currency arguments')
    amount, source, target = value['amount'], value['from_currency'], value['to_currency']
    if (AMOUNT.fullmatch(amount) is None or Decimal(amount) <= 0 or CURRENCY.fullmatch(source) is None
            or CURRENCY.fullmatch(target) is None or source == target):
        raise ValueError('currency arguments')
    return dict(version=CONVERSION, amount=amount, from_currency=source, to_currency=target)


def convert(snapshot, query, *, retrieved_at):
    """What the model reads: `status` is `ok`, or `unsupported_currency` when the ECB publishes no rate for a code.
    Rates are the ECB's decimal strings; the arithmetic is Decimal, rounded half up (rate to 8 places, amount to 2)."""
    rates = snapshot['rates']
    shared = dict(source=SOURCE_NAME, rate_date=snapshot['date'])
    if query['from_currency'] not in rates or query['to_currency'] not in rates:
        return dict(status='unsupported_currency', **shared)
    rate = Decimal(rates[query['to_currency']]) / Decimal(rates[query['from_currency']])
    converted = Decimal(query['amount']) * rate
    return dict(status='ok', **shared, source_url=ECB_PAGE, retrieved_at=retrieved_at, amount=query['amount'],
                from_currency=query['from_currency'], to_currency=query['to_currency'],
                rate=format(rate.quantize(Decimal('0.00000001'), ROUND_HALF_UP), 'f'),
                converted=format(converted.quantize(Decimal('0.01'), ROUND_HALF_UP), 'f'), note=NOTE)


def rate_window(now):
    """The ECB publication window `now` belongs to (the day's rates come out around 16:00 Berlin time): the same
    window rule `CurrencyRates.rates` keys its snapshots by."""
    return (now.astimezone(ECB_ZONE) - timedelta(hours=17)).date().isoformat()


# ---------------------------------------------------------------------------
# Multi-currency context disambiguation (¥ JPY vs CNY; $ USD/AUD/CAD/SGD/HKD)
# ---------------------------------------------------------------------------
# Pure, deterministic, regex-owned here (keeping `lio_harness` regex-free outside intents.py/checks.py).
# `currency_disambiguation_note()` emits closed-vocabulary guidance ONLY and NEVER echoes traveler words.

_KANA_RE = re.compile(r'[\u3040-\u309f\u30a0-\u30ff]')
_YEN_MENTION_RE = re.compile(
    r'(?:(?<![A-Za-z])(?P<prefix>JP|CN|RMB|CNY|JPY)\s*)?(?P<sym>[¥￥])\s*(?P<amount>\d+(?:,\d{3})*(?:\.\d+)?)'
    r'(?:\s*(?P<suffix>(?:JPY|CNY|RMB|yuan|yen)\b|日本円|人民元|人民币|日元|日币|円|元|块))?',
    re.I,
)
_DOLLAR_MENTION_RE = re.compile(
    r'(?:(?<![A-Za-z])(?P<prefix>US|AU|CA|SG|HK|NZ|[ACSU]))?(?P<sym>\$)\s*(?P<amount>\d+(?:,\d{3})*(?:\.\d+)?)'
    r'(?:\s*(?P<suffix>USD|AUD|CAD|SGD|HKD|NZD)\b)?',
    re.I,
)
_EXPLICIT_DOLLAR_CORRECTION_RE = re.compile(
    r'(?<!not\s)(?<!isn\'t\s)(?<!不是)\b(?P<code>AUD|CAD|SGD|HKD|NZD|USD)\b',
    re.I,
)
_JPY_CONTEXT_RE = re.compile(
    r'(?:日本|東京|大阪|京都|円|日元|日币|\bJPY\b|\byen\b|\bJapanese\s+(?:card|credit|bank|traveler|tourist|yen)\b|'
    r'\bfrom\s+Japan\b|\bTokyo\b|\bOsaka\b)',
    re.I,
)
_CNY_CONTEXT_RE = re.compile(
    r'(?:人民元|人民币|\bCNY\b|\bRMB\b|\byuan\b|\bChinese\s+yuan\b)',
    re.I,
)
_DOLLAR_ORIGIN_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ('AUD', re.compile(r'(?:澳元|澳币|澳洲|澳大利亚|豪ドル|\bAUD\b|\bAustralian\b|\bAustralia\b|\bSydney\b|\bMelbourne\b)', re.I)),
    ('CAD', re.compile(r'(?:加元|加币|加拿大|カナダドル|\bCAD\b|\bCanadian\b|\bCanada\b|\bToronto\b|\bVancouver\b)', re.I)),
    ('SGD', re.compile(r'(?:新元|新币|新加坡元|シンガポールドル|\bSGD\b|\bSingapore(?:an)?\s+dollar\b|\bfrom\s+Singapore\b)', re.I)),
    ('HKD', re.compile(r'(?:港币|港元|香港ドル|\bHKD\b|\bHong\s+Kong\s+dollar\b)', re.I)),
    ('NZD', re.compile(r'(?:纽币|新西兰元|\bNZD\b|\bNew\s+Zealand\s+dollar\b)', re.I)),
    ('USD', re.compile(r'(?:美元|美金|米ドル|\bUSD\b|\bU\.?S\.?\s*dollar\b|\bAmerican\s+dollar\b)', re.I)),
)
_DOLLAR_PREFIX_MAP = {
    'US': 'USD', 'U': 'USD',
    'AU': 'AUD', 'A': 'AUD',
    'CA': 'CAD', 'C': 'CAD',
    'SG': 'SGD', 'S': 'SGD',
    'HK': 'HKD',
    'NZ': 'NZD',
}
_DOLLAR_CANDIDATES: tuple[str, ...] = ('USD', 'AUD', 'CAD', 'SGD', 'HKD')


@dataclass(frozen=True)
class CurrencyMention:
    symbol: str
    amount: str
    inferred_currency: str | None
    confidence: Literal['explicit', 'likely', 'ambiguous']
    candidates: tuple[str, ...]
    reason: str


def _explicit_dollar_from_text(text: str) -> str | None:
    """Detect an explicit non-negated dollar ISO code or origin phrase (e.g. 'I meant $65 AUD, not USD' -> 'AUD')."""
    if not text:
        return None
    # Strip negated mentions like "not USD" / "不是美元" before checking explicit codes.
    scrubbed = re.sub(
        r'(?i)(?:\bnot\s+|\binstead\s+of\s+|不是|非)(?:US|AU|CA|SG|HK|NZ)?\$?\s*'
        r'(?:\b(?:USD|AUD|CAD|SGD|HKD|NZD)\b|美元|澳元|加元|新元|港币)',
        ' ',
        text,
    )
    m = _EXPLICIT_DOLLAR_CORRECTION_RE.search(scrubbed)
    if m:
        return m.group('code').upper()
    for code, pat in _DOLLAR_ORIGIN_PATTERNS:
        if pat.search(scrubbed):
            return code
    return None


def disambiguate_currency_mentions(
    text: str,
    *,
    locale: str = 'en',
    history: tuple[str, ...] | list[str] = (),
) -> tuple[CurrencyMention, ...]:
    """Disambiguate `¥` (JPY vs CNY) and `$` (USD/AUD/CAD/SGD/HKD) mentions using locale, script, and turn history."""
    if not isinstance(text, str) or not text:
        return ()
    norm_loc = str(locale or 'en').casefold().split('-')[0].split('_')[0]
    history_blob = '\n'.join(str(item) for item in (history or ()) if isinstance(item, str) and item)
    mentions: list[CurrencyMention] = []

    # 1. Disambiguate ¥ / ￥ (JPY vs CNY)
    for m in _YEN_MENTION_RE.finditer(text):
        prefix = (m.group('prefix') or '').upper()
        suffix = (m.group('suffix') or '').casefold()
        amount = m.group('amount')
        if prefix in ('JP', 'JPY') or suffix in ('jpy', '円', '日本円', '日元', '日币', 'yen'):
            mentions.append(CurrencyMention('¥', amount, 'JPY', 'explicit', ('JPY',), 'explicit_jpy_marker'))
            continue
        if prefix in ('CN', 'CNY', 'RMB') or suffix in ('cny', 'rmb', '人民元', '人民币', '元', '块', 'yuan'):
            mentions.append(CurrencyMention('¥', amount, 'CNY', 'explicit', ('CNY',), 'explicit_cny_marker'))
            continue

        # Bare ¥: inspect current message + locale/script + history cues.
        has_ja_signal = (
            norm_loc == 'ja'
            or bool(_KANA_RE.search(text))
            or bool(_JPY_CONTEXT_RE.search(text))
            or bool(_JPY_CONTEXT_RE.search(history_blob))
        )
        has_cny_signal = bool(_CNY_CONTEXT_RE.search(text))
        if has_ja_signal and not has_cny_signal:
            mentions.append(CurrencyMention('¥', amount, 'JPY', 'likely', ('JPY', 'CNY'), 'japanese_locale_or_context'))
        elif norm_loc == 'zh' and not has_ja_signal:
            mentions.append(CurrencyMention('¥', amount, 'CNY', 'likely', ('CNY', 'JPY'), 'chinese_locale_context'))
        elif has_cny_signal and not has_ja_signal:
            mentions.append(CurrencyMention('¥', amount, 'CNY', 'likely', ('CNY', 'JPY'), 'cny_context_word'))
        else:
            mentions.append(CurrencyMention('¥', amount, None, 'ambiguous', ('CNY', 'JPY'), 'bare_yen_ambiguous'))

    # 2. Disambiguate $ (USD / AUD / CAD / SGD / HKD / NZD)
    explicit_turn_dollar = _explicit_dollar_from_text(text)
    history_dollar = _explicit_dollar_from_text(history_blob) if not explicit_turn_dollar else None
    for m in _DOLLAR_MENTION_RE.finditer(text):
        prefix = (m.group('prefix') or '').upper()
        suffix = (m.group('suffix') or '').upper()
        amount = m.group('amount')
        if suffix in ('USD', 'AUD', 'CAD', 'SGD', 'HKD', 'NZD'):
            mentions.append(CurrencyMention('$', amount, suffix, 'explicit', (suffix,), 'explicit_dollar_suffix'))
            continue
        if prefix in _DOLLAR_PREFIX_MAP:
            code = _DOLLAR_PREFIX_MAP[prefix]
            mentions.append(CurrencyMention('$', amount, code, 'explicit', (code,), 'explicit_dollar_prefix'))
            continue
        if explicit_turn_dollar is not None:
            mentions.append(CurrencyMention('$', amount, explicit_turn_dollar, 'explicit', (explicit_turn_dollar,), 'turn_context_dollar'))
            continue
        if history_dollar is not None:
            mentions.append(CurrencyMention('$', amount, history_dollar, 'likely', (history_dollar, 'USD'), 'history_context_dollar'))
            continue
        mentions.append(CurrencyMention('$', amount, 'USD', 'ambiguous', _DOLLAR_CANDIDATES, 'bare_dollar_ambiguous'))

    # 3. Also catch currency-only follow-up corrections without repeating `$` (e.g. "Sorry, I meant AUD, not USD")
    if not any(item.symbol == '$' for item in mentions) and explicit_turn_dollar is not None:
        if any('$' in str(h) for h in (history or ())):
            mentions.append(
                CurrencyMention('$', '', explicit_turn_dollar, 'explicit', (explicit_turn_dollar,), 'followup_currency_correction')
            )

    return tuple(mentions)


def currency_disambiguation_note(
    text: str,
    *,
    locale: str = 'en',
    history: tuple[str, ...] | list[str] = (),
) -> str | None:
    """Return closed-vocabulary section-7 guidance when the traveler uses ambiguous `¥` or `$` currency symbols.

    Returns `None` when no `¥`/`$` disambiguation is needed. NEVER copies traveler text into App material.
    """
    mentions = disambiguate_currency_mentions(text, locale=locale, history=history)
    if not mentions:
        return None
    notes: list[str] = []
    yen_mentions = [m for m in mentions if m.symbol == '¥']
    if yen_mentions:
        top = yen_mentions[0]
        if top.inferred_currency == 'JPY':
            notes.append(
                'Currency disambiguation (¥): in Japanese context `¥` likely means Japanese yen (JPY), NOT Chinese yuan (CNY). '
                'Do not treat the figure as CNY directly; state clearly that you are treating it as JPY (and invite correction if CNY was meant), '
                'and use `convert_currency` (if available) rather than estimating exchange rates or fee thresholds from memory.'
            )
        elif top.inferred_currency == 'CNY' and top.confidence != 'explicit':
            notes.append(
                'Currency disambiguation (¥): `¥` is shared by Chinese yuan (CNY) and Japanese yen (JPY). '
                'State clearly when assuming CNY, and use `convert_currency` (if available) rather than estimating rates.'
            )
        elif top.confidence == 'ambiguous':
            notes.append(
                'Currency disambiguation (¥): bare `¥` is ambiguous between Chinese yuan (CNY) and Japanese yen (JPY). '
                'Explicitly distinguish CNY vs JPY or ask which currency is intended before comparing against CNY fee thresholds, '
                'and use `convert_currency` (if available) instead of guessing exchange rates.'
            )
    dollar_mentions = [m for m in mentions if m.symbol == '$']
    if dollar_mentions:
        top = dollar_mentions[0]
        if top.confidence == 'explicit' and top.inferred_currency:
            notes.append(
                f'Currency disambiguation ($): the traveler specified {top.inferred_currency}. '
                f'Recompute purchasing power in {top.inferred_currency} using `convert_currency` (if available) '
                'and do not force the traveler to convert into CNY first.'
            )
        elif top.confidence == 'likely' and top.inferred_currency:
            notes.append(
                f'Currency disambiguation ($): from earlier conversation context, bare `$` likely means {top.inferred_currency} '
                '(not necessarily USD). State clearly that you are treating it as '
                f'{top.inferred_currency} (and invite correction if another dollar currency was meant), '
                'and use `convert_currency` (if available) rather than guessing rates or demanding a CNY budget ceiling.'
            )
        else:
            notes.append(
                'Currency disambiguation ($): bare `$` can mean USD, AUD, CAD, SGD, or HKD. '
                'Give a helpful answer without blocking to demand a CNY budget ceiling; if estimating in USD, '
                'explicitly state the USD assumption and invite correction (e.g. AUD/CAD/SGD/HKD), '
                'and use `convert_currency` (if available) rather than guessing rates.'
            )
    return ' '.join(notes) if notes else None
