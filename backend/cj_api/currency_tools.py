"""Read and cache the ECB's published euro reference rates for internal testers."""

from contextlib import closing
from datetime import datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from http.client import HTTPException, HTTPSConnection
import json
import re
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


class CurrencyRates:
    def __init__(self, state_path, *, fetch=read_ecb, clock=lambda: datetime.now(ECB_ZONE)):
        self.state_uri = state_path.absolute().as_uri() + '?mode=rw'
        self.fetch = fetch
        self.clock = clock

    def rates(self, _request, reserve):
        now = self.clock().astimezone(ECB_ZONE)
        window = (now - timedelta(hours=17)).date().isoformat()
        try:
            with closing(sqlite3.connect(self.state_uri, uri=True)) as db:
                with db:
                    db.execute('CREATE TABLE IF NOT EXISTS ecb_rates (window TEXT PRIMARY KEY, snapshot TEXT)')
                    fresh = db.execute('INSERT OR IGNORE INTO ecb_rates VALUES (?,NULL)', (window,)).rowcount
                if not fresh:
                    stored, = db.execute('SELECT snapshot FROM ecb_rates WHERE window=?', (window,)).fetchone()
                    if stored is None:
                        raise PluginError(503, 'unavailable')
                    return json.loads(stored)

                reserve('ecb:daily_reference', None)
                result = ecb_snapshot(self.fetch(), now.date())
                with db:
                    db.execute('UPDATE ecb_rates SET snapshot=? WHERE window=? AND snapshot IS NULL',
                               (json.dumps(result), window))
                return result
        except (sqlite3.Error, json.JSONDecodeError):
            raise PluginError(503, 'unavailable') from None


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
