"""A-4 (#2848): the official weather alerts the trip reminder read weighs (`cj_feasibility.reminders`, `weather_alert`).

`WeatherAlerts(service, calls).lookup(points)` asks the weather relay's own QWeather client (`cj_api.qweather_tools`,
behind its payment hold) for the alerts in force at each point (0.1 degree, from the trip's places) and gives
`{point: tuple[reminders.Alert] | None}`, None being "no data": the reminder then says nothing.

Cost (M4 item 15, ¥0, coordinator reminders 857): a point's answer is kept for six hours for every account, and a call
is counted before it is sent against one cap for the whole service, `MONTHLY_LIMIT` calls in a Beijing month
(`PluginCalls.reserve_month`, in the weather relay's `weather.sqlite`, so it survives restarts). QWeather bills after
use and does not stop when the free 50,000 a month are used; the cap keeps this use inside them with the weather relay's
own calls. At the cap no alert is asked for (no reminder) and one audit line says so; every call logs the month's count,
and `PluginCalls.month_usage(OPERATION)` reads it back.

Only the point is sent (no account, no trip): `lat,lng` to one decimal, coarser than the relay's own two.
"""
from datetime import datetime
import logging
from threading import Lock
from time import monotonic

from cj_feasibility import reminders

OPERATION = 'reminder:weather_alerts'
MONTHLY_LIMIT = 40_000
CACHE_SECONDS = 6 * 3600
LANGUAGE = 'zh'  # the official wording; the card is worded for the traveler by A-7

_audit = logging.getLogger('cj_usage.audit')


def _when(text):
    if text is None:
        return None
    value = datetime.fromisoformat(text)
    if value.tzinfo is None:
        raise ValueError('timezone required')
    return value


def alert_of(row):
    """A WEATHER.1 alert item (`qweather_tools._alert`) as a `reminders.Alert`; None when it lacks a kind or a time."""
    try:
        if 'event_code' not in row:
            return None
        return reminders.Alert(
            id=row['id'], event_code=row['event_code'], event_name=row.get('event_name', ''),
            color=row.get('color'), message_type=row.get('message_type'), sender=row.get('sender'),
            headline=row['headline'], issued_at=_when(row['issued_at']), starts_at=_when(row.get('starts_at')),
            expires_at=_when(row.get('expires_at')))
    except (KeyError, TypeError, ValueError):
        return None


class WeatherAlerts:
    def __init__(self, service, calls, *, limit=MONTHLY_LIMIT, cache_seconds=CACHE_SECONDS, clock=monotonic):
        self.service, self.calls, self.limit = service, calls, limit
        self.cache_seconds, self.clock = cache_seconds, clock
        self._kept = {}  # point -> (until, alerts)
        self._lock = Lock()
        self._capped = None  # the month the cap was last logged for

    def lookup(self, points):
        return {point: self._one(point) for point in points}

    def _one(self, point):
        now = self.clock()
        with self._lock:
            kept = self._kept.get(point)
            if kept is not None and kept[0] > now:
                return kept[1]
        from cj_api.plugin_tools import PluginError
        from cj_api.qweather_tools import WeatherInput
        lat, lng = (float(part) for part in point.split(','))
        request = WeatherInput(version='WEATHER.1', kind='alerts', language=LANGUAGE, lat=lat, lng=lng)
        try:
            value = self.service.query(request, self._reserve)
        except PluginError as error:
            if error.code != 'quota_exceeded':
                _audit.info('REMINDER_WEATHER_ALERTS_UNAVAILABLE code=%s', error.code)
            return None
        except Exception as error:  # noqa: BLE001 - any failure is "no data", never a wrong reminder
            _audit.info('REMINDER_WEATHER_ALERTS_UNAVAILABLE code=%s', type(error).__name__)
            return None
        alerts = tuple(a for a in (alert_of(row) for row in value.get('items', ())) if a is not None)
        with self._lock:
            self._kept[point] = (self.clock() + self.cache_seconds, alerts)
            for stale in [key for key, (until, _) in self._kept.items() if until <= now]:
                del self._kept[stale]
        return alerts

    def _reserve(self, operation_path, operation_limit):
        """Called by the QWeather client right before it sends (`qweather:dispatch`)."""
        from cj_api.plugin_tools import PluginError
        try:
            month, used = self.calls.reserve_month(OPERATION, self.limit)
        except PluginError as error:
            if error.code == 'quota_exceeded':
                month, used = self.calls.month_usage(OPERATION)
                with self._lock:
                    first = self._capped != month
                    self._capped = month
                if first:
                    _audit.warning('REMINDER_WEATHER_ALERTS_CAP month=%s used=%d limit=%d', month, used, self.limit)
            raise
        _audit.info('REMINDER_WEATHER_ALERTS month=%s used=%d limit=%d', month, used, self.limit)
