"""A-4 (#2848): the official weather alerts the trip reminder read weighs (`cj_feasibility.reminders`, `weather_alert`).

`WeatherAlerts(service).lookup(points)` asks the weather relay's own QWeather service (`cj_api.qweather_tools`, behind
its payment hold and its `MonthlyCap`) for the alerts in force at each point (0.1 degree, from the trip's places) and
gives `{point: tuple[reminders.Alert] | None}`, None being "no data": the reminder then says nothing.

Cost (M4 item 15, ¥0, coordinator reminders 857): every QWeather call of the service, the relay's and these, counts
against one cap for the Beijing month (`qweather_tools.MonthlyCap`, 40,000, inside QWeather's free 50,000). Here a
point's answer is kept six hours for every account, and a failure five minutes, so an outage does not spend the month.

Only the point is sent (no account, no trip): `lat,lng` to one decimal.
"""
from datetime import datetime
import logging
from threading import Lock
from time import monotonic

from cj_feasibility import reminders

CACHE_SECONDS = 6 * 3600
FAILURE_SECONDS = 5 * 60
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
            expires_at=_when(row.get('expires_at')), supersedes=tuple(row.get('supersedes', ())))
    except (KeyError, TypeError, ValueError):
        return None


class WeatherAlerts:
    def __init__(self, service, *, cache_seconds=CACHE_SECONDS, failure_seconds=FAILURE_SECONDS, clock=monotonic):
        self.service, self.clock = service, clock
        self.cache_seconds, self.failure_seconds = cache_seconds, failure_seconds
        self._kept = {}  # point -> (until, alerts or None)
        self._lock = Lock()

    def lookup(self, points):
        return {point: self._one(point) for point in points}

    def _one(self, point):
        now = self.clock()
        with self._lock:
            kept = self._kept.get(point)
            if kept is not None and kept[0] > now:
                return kept[1]
        alerts = self._ask(point)
        with self._lock:
            self._kept[point] = (self.clock() + (self.failure_seconds if alerts is None else self.cache_seconds), alerts)
            for stale in [key for key, (until, _) in self._kept.items() if until <= now]:
                del self._kept[stale]
        return alerts

    def _ask(self, point):
        from cj_api.plugin_tools import PluginError
        from cj_api.qweather_tools import WeatherInput
        lat, lng = (float(part) for part in point.split(','))
        request = WeatherInput(version='WEATHER.1', kind='alerts', language=LANGUAGE, lat=lat, lng=lng)
        try:
            value = self.service.query(request, lambda operation_path, operation_limit: None)
        except PluginError as error:
            if error.code != 'quota_exceeded':
                _audit.info('REMINDER_WEATHER_ALERTS_UNAVAILABLE code=%s', error.code)
            return None
        except Exception as error:  # noqa: BLE001 - any failure is "no data", never a wrong reminder
            _audit.info('REMINDER_WEATHER_ALERTS_UNAVAILABLE code=%s', type(error).__name__)
            return None
        return tuple(a for a in (alert_of(row) for row in value.get('items', ())) if a is not None)
