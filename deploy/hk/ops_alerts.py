"""Host alerts for the HK synthetic beta: daily-backup heartbeat, disk, api/worker health (#1720), and the
formal sign-in pool and daily caps seen in the worker's last hour of log (ADR-0017).

Runs with the host's own python3 (Alibaba Cloud Linux ships 3.6), stdlib only,
so it keeps working when Docker or the application images do not.

    python3 deploy/hk/ops_alerts.py backup-succeeded   # ExecStartPost of the backup unit
    python3 deploy/hk/ops_alerts.py check              # every 2 minutes from its timer
    python3 deploy/hk/ops_alerts.py drill              # one explicit test notification
    python3 deploy/hk/ops_alerts.py probe-transition <outcome> <previous>   # GitHub probe job

The notification channel is configuration, not code: ``/srv/g2c-beta/ops/alert.env``
(root:0600) holds ``ALERT_CHANNEL`` (``none`` or ``webhook``), and for a webhook
``ALERT_WEBHOOK_URL`` (https only) and ``ALERT_WEBHOOK_FORMAT`` (``text``,
``wecom``, ``feishu`` or ``dingtalk``). Thresholds are optional overrides. With
``none`` (the default until JT picks a channel) alerts go to the journal as
``ALERT ...`` lines and ``check`` exits 1, so the unit shows as failed.

The api and worker containers are read with ``docker inspect``; one of them must
be unhealthy (or unreadable) on ``CONTAINER_CONSECUTIVE`` checks in a row before it
alerts, and nothing is counted while the daily backup unit is running (it stops
them on purpose). Every check appends one JSON line to ``CHECK_LOG``.

A condition notifies when it starts, every ``ALERT_REMIND_HOURS`` while it lasts,
and once when it clears. Messages carry only the condition and a number:
never URLs, keys, subjects or file contents.
"""
import http.client
import json
import os
import shutil
import ssl
import subprocess
import sys
import time
import urllib.request

ROOT = '/srv/g2c-beta'
OPS = os.path.join(ROOT, 'ops')
CONFIG = os.path.join(OPS, 'alert.env')
HEARTBEAT = os.path.join(OPS, 'backup-heartbeat.json')
STATE = os.path.join(OPS, 'alert-state.json')
CHECK_LOG = os.path.join(OPS, 'check-log.jsonl')
DEADLINES_PATH = os.path.join(ROOT, 'deploy', 'hk', 'authorization_deadlines.json')
ADOPTION_PATH = os.path.join(ROOT, 'control', 'budget', 'adoption.json')
OSS_USAGE_PATH = os.path.join(ROOT, 'control', 'oss-quota', 'usage.json')
OSS_AUTHORITY_PATH = os.path.join(ROOT, 'authorizations', 'oss.json')
OSS_GIB = 1024 * 1024 * 1024
OSS_RECOVERY_RESERVED_REQUESTS = 12
OSS_RECOVERY_RESERVED_BYTES = 130 * 1024 * 1024
CHECK_LOG_MAX_BYTES = 1024 * 1024
CONTAINERS = (('api', 'g2c-beta-api-1'), ('worker', 'g2c-beta-worker-1'))
CONTAINER_CONSECUTIVE = 2
BACKUP_UNIT = 'g2c-beta-backup.service'
COMMAND_TIMEOUT = 10
HOST = 'api-beta'
FORMATS = ('text', 'wecom', 'feishu', 'dingtalk')
DEFAULTS = dict(ALERT_CHANNEL='none', ALERT_WEBHOOK_URL='', ALERT_WEBHOOK_FORMAT='text',
                ALERT_BACKUP_MAX_HOURS='27', ALERT_DISK_PERCENT='85', ALERT_DISK_PATHS='/',
                ALERT_REMIND_HOURS='6', ALERT_DEADLINE_LEAD_DAYS='14', ALERT_OUTFLOWS_MAX_ATTEMPTS='8000')
MAX_MESSAGE = 1000
# ADR-0017: fixed worker log words of formal sign-in (cj_auth.formal_signin), counted over the last hour. Only the
# word and a count leave the host; a log line itself is never read into a message.
SIGNIN_WORDS = (('ACCOUNT_POOL_EXHAUSTED', 'account pool exhausted'),
                ('ACCOUNT_POOL_DAILY_CAP', 'daily new-account cap reached'),
                ('ACCOUNT_SIGNIN_MAIL_DAILY_CAP', 'daily code-mail cap reached'))
SIGNIN_WINDOW = '1h'


class ConfigError(ValueError):
    pass


def load_config(path=CONFIG, environ=None):
    """Strict KEY=VALUE file; unknown keys and malformed values fail closed."""
    values = dict(DEFAULTS)
    if path is not None and os.path.lexists(path):
        info = os.lstat(path)
        if not os.path.isfile(path) or os.path.islink(path) or info.st_mode & 0o077 or info.st_uid != os.getuid():
            raise ConfigError('private_alert_config_required')
        with open(path, encoding='utf-8') as source:
            for number, line in enumerate(source, 1):
                line = line.strip()
                if not line or line.startswith('#'):
                    continue
                key, separator, value = line.partition('=')
                if not separator or key not in DEFAULTS:
                    raise ConfigError('unknown_alert_config_line_%d' % number)
                values[key] = value
    for key in DEFAULTS:
        if environ and key in environ:
            values[key] = environ[key]
    if values['ALERT_CHANNEL'] not in ('none', 'webhook'):
        raise ConfigError('alert_channel_must_be_none_or_webhook')
    if values['ALERT_CHANNEL'] == 'webhook':
        url = values['ALERT_WEBHOOK_URL']
        if not url.startswith('https://') or len(url) > 2048 or any(c.isspace() for c in url):
            raise ConfigError('https_webhook_url_required')
        if values['ALERT_WEBHOOK_FORMAT'] not in FORMATS:
            raise ConfigError('known_webhook_format_required')
    try:
        backup = float(values['ALERT_BACKUP_MAX_HOURS'])
        disk = float(values['ALERT_DISK_PERCENT'])
        remind = float(values['ALERT_REMIND_HOURS'])
        deadline_lead_days = int(values['ALERT_DEADLINE_LEAD_DAYS'])
        outflows_max_attempts = int(values['ALERT_OUTFLOWS_MAX_ATTEMPTS'])
    except ValueError:
        raise ConfigError('numeric_alert_thresholds_required') from None
    paths = [p for p in values['ALERT_DISK_PATHS'].split(',') if p]
    if not 1 <= backup <= 24 * 7 or not 50 <= disk <= 99 or not 1 <= remind <= 48 or not paths \
            or any(not p.startswith('/') for p in paths) \
            or not 1 <= deadline_lead_days <= 90 or not 100 <= outflows_max_attempts <= 1000000:
        raise ConfigError('bounded_alert_thresholds_required')
    values.update(backup_max_seconds=backup * 3600, disk_percent=disk, remind_seconds=remind * 3600,
                  disk_paths=paths, deadline_lead_days=deadline_lead_days,
                  outflows_max_attempts=outflows_max_attempts)
    return values


def payload(fmt, text):
    text = text[:MAX_MESSAGE]
    if fmt == 'wecom':
        return dict(msgtype='text', text=dict(content=text))
    if fmt == 'feishu':
        return dict(msg_type='text', content=dict(text=text))
    if fmt == 'dingtalk':
        return dict(msgtype='text', text=dict(content=text))
    return dict(text=text)


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def send(config, text, opener=None):
    """Deliver one message; returns a short delivery label, never the URL."""
    if config['ALERT_CHANNEL'] == 'none':
        sys.stderr.write('ALERT ' + text.replace('\n', ' | ') + '\n')
        return 'journal_only'
    body = json.dumps(payload(config['ALERT_WEBHOOK_FORMAT'], text), ensure_ascii=False).encode('utf-8')
    request = urllib.request.Request(config['ALERT_WEBHOOK_URL'], data=body, method='POST',
                                     headers={'Content-Type': 'application/json; charset=utf-8'})
    opener = opener or urllib.request.build_opener(
        _NoRedirect, urllib.request.HTTPSHandler(context=ssl.create_default_context()))
    try:
        with opener.open(request, timeout=10) as response:
            response.read(4096)
            if not 200 <= response.status < 300:
                raise OSError('webhook_status')
    except (OSError, ValueError, http.client.HTTPException):
        sys.stderr.write('ALERT alert_delivery_failed ' + text.replace('\n', ' | ') + '\n')
        return 'delivery_failed'
    return 'delivered'


def _atomic_json(path, value):
    os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
    temporary = '%s.%d.tmp' % (path, os.getpid())
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, 'w') as output:
        json.dump(value, output, sort_keys=True)
        output.flush()
        os.fsync(output.fileno())
    os.rename(temporary, path)


def _read_json(path):
    try:
        with open(path, encoding='utf-8') as source:
            value = json.load(source)
    except (OSError, ValueError):
        return None
    return value if isinstance(value, dict) else None


def backup_succeeded(now=None, path=HEARTBEAT):
    _atomic_json(path, dict(version='g2c-beta-backup-heartbeat.1', succeeded_at=int(now or time.time())))


def docker_inspect(container):
    """State dict of one container, or None when docker cannot be read."""
    try:
        done = subprocess.run(['docker', 'inspect', '--format', '{{json .State}}', container],
                              stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                              universal_newlines=True, timeout=COMMAND_TIMEOUT)
        if done.returncode != 0:
            return None
        state = json.loads(done.stdout)
    except (OSError, ValueError, subprocess.SubprocessError):
        return None
    return state if isinstance(state, dict) else None


def worker_signin_counts(container=dict(CONTAINERS)['worker']):
    """{word: lines in the worker's last hour of log}, or None when docker cannot be read."""
    try:
        done = subprocess.run(['docker', 'logs', '--since', SIGNIN_WINDOW, container], stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, universal_newlines=True, errors='replace',
                              timeout=COMMAND_TIMEOUT)
    except (OSError, ValueError, subprocess.SubprocessError):
        return None
    if done.returncode != 0:
        return None
    lines = done.stdout.splitlines()
    return {word: sum(1 for line in lines if word in line) for word, _ in SIGNIN_WORDS}


def signin_conditions(counts):
    """One condition per sign-in word seen in the last hour (``counts`` from worker_signin_counts, not None)."""
    return {'signin:' + word: 'Formal sign-in: %s (%d requests refused in the last hour)' % (label, counts[word])
            for word, label in SIGNIN_WORDS if counts.get(word)}


def backup_unit_active(unit=BACKUP_UNIT):
    """True while the daily backup runs (it stops api/worker on purpose)."""
    try:
        done = subprocess.run(['systemctl', 'is-active', unit], stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL, universal_newlines=True, timeout=COMMAND_TIMEOUT)
    except (OSError, subprocess.SubprocessError):
        return False
    return done.stdout.strip() in ('active', 'activating')


def _container_problem(name, state):
    """None when healthy, else a short fixed-vocabulary description."""
    if not isinstance(state, dict):
        return 'unreadable'
    if state.get('Running') is not True:
        return 'not running'
    if name == 'api':
        health = state.get('Health')
        status = health.get('Status') if isinstance(health, dict) else None
        if status == 'healthy':
            return None
        return 'health=%s' % (status if status in ('starting', 'unhealthy') else 'none')
    if state.get('Restarting') is not False:
        return 'restarting'
    # #2196: once the worker has its heartbeat healthcheck, an 'unhealthy' worker (stale or not-ready heartbeat)
    # counts too. 'starting' (first 60 s) and a worker without a healthcheck keep the old behaviour.
    health = state.get('Health')
    if isinstance(health, dict) and health.get('Status') == 'unhealthy':
        return 'health=unhealthy'
    return None


def container_conditions(counts, inspect, backup_active, info=None):
    """Consecutive-unhealthy tracking for api/worker; updates ``counts`` in place."""
    found = {}
    suppressed = bool(backup_active())
    if info is not None:
        info['suppressed'] = suppressed
    for name, container in CONTAINERS:
        before = counts.get(name, 0)
        if suppressed:
            problem, now_count = 'unchanged during backup', before
        else:
            problem = _container_problem(name, inspect(container))
            now_count = before + 1 if problem else 0
            if problem:
                counts[name] = now_count
            else:
                counts.pop(name, None)
        if problem and now_count >= CONTAINER_CONSECUTIVE:
            found['container:' + name] = '%s container unhealthy (%s, %d consecutive checks)' % (name, problem, now_count)
    return found


def _days_from_civil(year, month, day):
    """Exact Gregorian civil date to days since 1970-01-01 (Python 3.6 stdlib only)."""
    if month <= 2:
        year -= 1
    era = year // 400
    yoe = year - era * 400
    doy = (153 * (month + (9 if month <= 2 else -3)) + 2) // 5 + day - 1
    doe = yoe * 365 + yoe // 4 - yoe // 100 + doy
    return era * 146097 + doe - 719468


def _parse_iso_deadline_epoch(value):
    """Parse YYYY-MM-DDTHH:MM:SS(+/-HH:MM|Z) to UTC epoch seconds using pure Python 3.6 integer math."""
    if not isinstance(value, str) or len(value) not in (20, 25):
        return None
    if value[4] != '-' or value[7] != '-' or value[10] != 'T' or value[13] != ':' or value[16] != ':':
        return None
    try:
        year = int(value[0:4])
        month = int(value[5:7])
        day = int(value[8:10])
        hour = int(value[11:13])
        minute = int(value[14:16])
        second = int(value[17:19])
        tz = value[19:]
        if tz == 'Z':
            offset = 0
        else:
            if len(tz) != 6 or tz[0] not in ('+', '-') or tz[3] != ':':
                return None
            off_h = int(tz[1:3])
            off_m = int(tz[4:6])
            if not (0 <= off_h <= 23 and 0 <= off_m <= 59):
                return None
            offset = (off_h * 3600 + off_m * 60) * (1 if tz[0] == '+' else -1)
    except ValueError:
        return None
    if not (1970 <= year <= 2999 and 1 <= month <= 12 and 1 <= day <= 31
            and 0 <= hour <= 23 and 0 <= minute <= 59 and 0 <= second <= 59):
        return None
    return _days_from_civil(year, month, day) * 86400 + hour * 3600 + minute * 60 + second - offset


def deadline_conditions(now, lead_days, path=DEADLINES_PATH, require_exists=False):
    """Alert lead_days (default 14) ahead of any authorization_deadlines.json expiry."""
    if not path:
        return {}
    if not os.path.lexists(path):
        if require_exists:
            return {'deadline:config': 'Authorization deadlines config missing'}
        return {}
    data = _read_json(path)
    deadlines = data.get('deadlines') if isinstance(data, dict) else None
    if not isinstance(deadlines, dict) or not deadlines:
        return {'deadline:config': 'Authorization deadlines config unreadable'}
    found = {}
    lead_seconds = lead_days * 86400
    for name, raw in sorted(deadlines.items()):
        epoch = _parse_iso_deadline_epoch(raw)
        if epoch is None:
            found['deadline:' + str(name)] = 'Authorization deadline %s: unreadable timestamp' % name
            continue
        remaining = epoch - now
        if remaining <= 0:
            found['deadline:' + str(name)] = 'Authorization deadline %s EXPIRED %.1f days ago' % (
                name, abs(remaining) / 86400.0)
        elif remaining <= lead_seconds:
            found['deadline:' + str(name)] = 'Authorization deadline %s expires in %.1f days (lead %dd)' % (
                name, remaining / 86400.0, lead_days)
    return found


def outflows_conditions(max_attempts, path=ADOPTION_PATH, require_exists=False):
    """Alert when m4-outflows.sqlite attempt_count (from adoption.json) approaches cache cliff (#A05 SRE-08)."""
    if not path:
        return {}
    if not os.path.lexists(path):
        if require_exists:
            return {'budget_ledger:outflows_rows': 'Budget ledger adoption metadata missing'}
        return {}
    data = _read_json(path)
    if not isinstance(data, dict):
        return {'budget_ledger:outflows_rows': 'Budget ledger adoption metadata unreadable'}
    inner = data.get('value') if isinstance(data.get('value'), dict) and 'signature' in data else data
    count = inner.get('attempt_count')
    if isinstance(count, bool) or not isinstance(count, int) or count < 0:
        return {}
    if count >= max_attempts:
        return {'budget_ledger:outflows_rows': 'm4-outflows.sqlite attempt_count=%d (threshold %d); archive required' % (
            count, max_attempts)}
    return {}


def oss_headroom_conditions(usage_path=OSS_USAGE_PATH, authority_path=OSS_AUTHORITY_PATH,
                            min_requests=OSS_RECOVERY_RESERVED_REQUESTS,
                            min_bytes=OSS_RECOVERY_RESERVED_BYTES, require_exists=False,
                            expected_dump_bytes=None):
    """Codex T02 + P0-2: strictly read-only alert when remaining OSS allowance drops below dual-package recovery
    headroom (12 req = 2 pkgs * 2 files * [ACL+HEAD+GET], and >= 130 MiB margin before request_limit / 2 GiB /
    paid_capped hold_limit_fen). Never mutates counters."""
    if not usage_path or not authority_path:
        return {}
    if not require_exists and (not os.path.lexists(usage_path) or not os.path.lexists(authority_path)):
        return {}
    if expected_dump_bytes is not None:
        if isinstance(expected_dump_bytes, bool) or not isinstance(expected_dump_bytes, int) or expected_dump_bytes < 0:
            return {'oss_backup:recovery_headroom': 'OSS expected dump size invalid'}
        min_bytes = max(min_bytes, 2 * (expected_dump_bytes + 1024 * 1024))
    usage_doc = _read_json(usage_path)
    auth_doc = _read_json(authority_path)
    if not isinstance(usage_doc, dict) or not isinstance(auth_doc, dict):
        return {'oss_backup:recovery_headroom': 'OSS quota metadata unreadable'}
    usage = usage_doc.get('value') if isinstance(usage_doc.get('value'), dict) and 'signature' in usage_doc else usage_doc
    req_used = usage.get('requests')
    bytes_used = usage.get('reserved_bytes')
    req_limit = auth_doc.get('request_limit')
    byte_limit = auth_doc.get('byte_limit')
    hold_limit = auth_doc.get('hold_limit_fen')
    mode = auth_doc.get('mode')
    ints = (req_used, bytes_used, req_limit, byte_limit, hold_limit)
    if any(isinstance(v, bool) or not isinstance(v, int) or v < 0 for v in ints) or mode not in ('paid_capped', 'free_confirmed'):
        return {'oss_backup:recovery_headroom': 'OSS quota fields invalid'}
    req_rem = req_limit - req_used
    bytes_rem = byte_limit - bytes_used
    proj_req = req_used + min_requests
    proj_bytes = bytes_used + min_bytes
    proj_hold = 2 * proj_req + (proj_bytes * 200 + OSS_GIB - 1) // OSS_GIB if mode == 'paid_capped' else 0
    breaches = []
    if req_rem < min_requests:
        breaches.append('requests_remaining=%d<%d' % (req_rem, min_requests))
    if bytes_rem < min_bytes:
        breaches.append('bytes_remaining_mib=%.1f<%.1f' % (bytes_rem / (1024.0 * 1024.0), min_bytes / (1024.0 * 1024.0)))
    if mode == 'paid_capped' and proj_hold > hold_limit:
        breaches.append('projected_hold_fen=%d>%d' % (proj_hold, hold_limit))
    if breaches:
        return {'oss_backup:recovery_headroom': 'OSS dual-package recovery headroom low (%s)' % ', '.join(breaches)}
    return {}


def conditions(config, now, heartbeat_path=HEARTBEAT, usage=shutil.disk_usage,
               inspect=None, backup_active=None, counts=None, info=None, signin_counts=None,
               deadlines_path=None, adoption_path=None, oss_usage_path=None, oss_authority_path=None):
    """Current alert conditions as {key: message}; an empty dict means all clear.

    ``counts`` ({'api': n, 'worker': n}) carries consecutive unhealthy checks
    between runs and is updated in place; ``info`` receives ``suppressed``.
    """
    found = container_conditions({} if counts is None else counts, inspect or docker_inspect,
                                 backup_active or backup_unit_active, info)
    seen = (signin_counts or worker_signin_counts)()
    if seen is None:  # unreadable: check() keeps the sign-in alerts already active instead of recovering them
        if info is not None:
            info['signin_unreadable'] = True
    else:
        found.update(signin_conditions(seen))
    beat = _read_json(heartbeat_path)
    stamp = beat.get('succeeded_at') if beat and beat.get('version') == 'g2c-beta-backup-heartbeat.1' else None
    if not isinstance(stamp, int) or isinstance(stamp, bool):
        found['backup_heartbeat'] = 'Daily backup: no success heartbeat recorded'
    elif now - stamp > config['backup_max_seconds']:
        found['backup_heartbeat'] = 'Daily backup: last success %.1f hours ago' % ((now - stamp) / 3600)
    for path in config['disk_paths']:
        try:
            total, used, _ = usage(path)
        except OSError:
            found['disk:' + path] = 'Disk %s: usage unreadable' % path
            continue
        percent = 100.0 * used / total if total else 100.0
        if percent >= config['disk_percent']:
            found['disk:' + path] = 'Disk %s: %.0f%% used (threshold %.0f%%)' % (path, percent, config['disk_percent'])
    resolved_deadlines = DEADLINES_PATH if deadlines_path is None else deadlines_path
    resolved_adoption = ADOPTION_PATH if adoption_path is None else adoption_path
    resolved_oss_usage = OSS_USAGE_PATH if oss_usage_path is None else oss_usage_path
    resolved_oss_auth = OSS_AUTHORITY_PATH if oss_authority_path is None else oss_authority_path
    # P1-1: on the real HK host where parent operational directories exist, missing config/metadata MUST alert
    # instead of silently returning {} (offline tests without /srv/g2c-beta remain unaffected unless explicitly passed).
    host_deadlines_required = deadlines_path is not None or os.path.isdir(os.path.dirname(DEADLINES_PATH))
    host_adoption_required = adoption_path is not None or os.path.isdir(os.path.dirname(ADOPTION_PATH))
    host_oss_required = (
        oss_usage_path is not None
        or oss_authority_path is not None
        or os.path.isdir(os.path.dirname(OSS_USAGE_PATH))
    )
    found.update(deadline_conditions(
        now, config['deadline_lead_days'],
        path=resolved_deadlines,
        require_exists=host_deadlines_required))
    found.update(outflows_conditions(
        config['outflows_max_attempts'],
        path=resolved_adoption,
        require_exists=host_adoption_required))
    found.update(oss_headroom_conditions(
        usage_path=resolved_oss_usage,
        authority_path=resolved_oss_auth,
        require_exists=host_oss_required))
    return found


def _append_check_log(path, record):
    """One JSON line per check; keeps a single rotated ``.1``. Never raises."""
    try:
        try:
            if os.path.getsize(path) > CHECK_LOG_MAX_BYTES:
                os.replace(path, path + '.1')
        except OSError:
            pass
        descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        with os.fdopen(descriptor, 'a') as output:
            output.write(json.dumps(record, sort_keys=True) + '\n')
    except Exception:
        pass


def check(config, now=None, state_path=STATE, deliver=send, log_path=None, **probes):
    """Notify on start, on reminder interval and on clear.

    Returns (active alerts, failed deliveries). A failed delivery is not recorded
    as notified: the start or recovery message is retried on the next check.
    """
    now = int(now or time.time())
    saved = _read_json(state_path) or {}
    counts = saved.get('container_counts') if isinstance(saved.get('container_counts'), dict) else {}
    counts = {k: v for k, v in counts.items() if k in dict(CONTAINERS) and isinstance(v, int)
              and not isinstance(v, bool) and v > 0}
    info = {}
    active = conditions(config, now, counts=counts, info=info, **probes)
    previous = saved.get('alerts') if isinstance(saved.get('alerts'), dict) else {}
    if info.get('signin_unreadable'):
        for key in previous:
            if key.startswith('signin:'):
                active.setdefault(key, 'Formal sign-in: %s (worker log unreadable, still active)' % key[len('signin:'):])
    state = {}
    failed = 0
    for key, message in sorted(active.items()):
        last = previous.get(key)
        sent = last.get('notified_at') if isinstance(last, dict) else None
        sent = sent if isinstance(sent, int) and not isinstance(sent, bool) else None
        if sent is None or now - sent >= config['remind_seconds']:
            prefix = 'G2C %s ALERT' % HOST if sent is None else 'G2C %s STILL' % HOST
            if deliver(config, prefix + ': ' + message) == 'delivery_failed':
                failed += 1
            else:
                sent = now
        state[key] = dict(notified_at=sent)
    for key in sorted(set(previous) - set(active)):
        if deliver(config, 'G2C %s RECOVERED: %s' % (HOST, key)) == 'delivery_failed':
            failed += 1
            state[key] = dict(notified_at=None, recovered_pending=True)
    _atomic_json(state_path, dict(version='g2c-beta-alert-state.1', checked_at=now, alerts=state,
                                  container_counts=counts, container_suppressed=bool(info.get('suppressed'))))
    _append_check_log(log_path or CHECK_LOG, dict(time=now, active=sorted(active), channel=config['ALERT_CHANNEL'],
                                                   failed=failed, suppressed=bool(info.get('suppressed'))))
    return len(active), failed


def probe_transition(config, outcome, previous, deliver=send, drill=False):
    """External readiness probe: notify only when the public state flips.

    Cancelled runs are neither failures nor recoveries; a drill says so and is
    excluded from the previous-run lookup by the workflow.
    """
    if drill:
        return 'alerted' if deliver(config, 'G2C %s DRILL: readiness notification path test, no action needed' % HOST) != 'delivery_failed' else 'delivery_failed'
    if outcome not in ('success', 'failure'):
        return 'unchanged'
    failed = outcome == 'failure'
    was_failed = previous in ('failure', 'timed_out')
    if failed and not was_failed:
        if deliver(config, 'G2C %s ALERT: public readiness probe failed (GitHub Actions)' % HOST) == 'delivery_failed':
            return 'delivery_failed'
        return 'alerted'
    if not failed and was_failed:
        if deliver(config, 'G2C %s RECOVERED: public readiness probe' % HOST) == 'delivery_failed':
            return 'delivery_failed'
        return 'recovered'
    return 'unchanged'


def main(argv):
    if len(argv) in (3, 4) and argv[0] == 'probe-transition' and argv[3:] in ([], ['drill']):
        try:
            config = load_config(path=None, environ=os.environ)
        except ConfigError as error:
            sys.stderr.write('ALERT alert_config_invalid %s\n' % error)
            return 1
        result = probe_transition(config, argv[1], argv[2], deliver=send, drill=argv[3:] == ['drill'])
        print(json.dumps(dict(result=result)))
        return 1 if result == 'delivery_failed' else 0
    if argv == ['backup-succeeded']:
        backup_succeeded()
        return 0
    if argv not in (['check'], ['drill']):
        sys.stderr.write('usage: ops_alerts.py backup-succeeded|check|drill\n')
        return 2
    try:
        config = load_config(path=CONFIG)
    except ConfigError as error:
        sys.stderr.write('ALERT alert_config_invalid %s\n' % error)
        return 1
    if argv == ['check']:
        if not os.path.lexists(CONFIG):
            sys.stderr.write('ALERT_CHANNEL_UNCONFIGURED: alert.env missing, alerts are journal-only\n')
        elif config['ALERT_CHANNEL'] == 'none':
            sys.stderr.write('ALERT_CHANNEL_NONE: alerts are journal-only\n')
    if argv == ['drill']:
        result = send(config, 'G2C %s DRILL: notification path test, no action needed' % HOST)
        print(json.dumps(dict(result=result)))
        return 0 if result == 'delivered' else 1
    active, failed = check(config)
    channel_configured = os.path.lexists(CONFIG) and config['ALERT_CHANNEL'] != 'none'
    print(json.dumps(dict(active_alerts=active, failed_deliveries=failed, channel=config['ALERT_CHANNEL'],
                          channel_configured=channel_configured)))
    return 1 if failed or (active and config['ALERT_CHANNEL'] == 'none') else 0


if __name__ == '__main__':
    raise SystemExit(main(sys.argv[1:]))
