"""The kinds of reminder a traveler has turned off, as one Lio message carries them (#2852).

contracts/message/LIO-MUTED-REMINDERS-V1.md: the App names the kinds in a request header, they are kept on that
message's own receipt row (migration 0074), and the answer is told not to bring those kinds up unasked. Only words from
`KINDS` are ever kept. A header can never make a send fail. CJ_LIO_MUTED_REMINDERS off (the default): the header is not
read, the column is not named in any statement, and prompts are unchanged.
"""
import logging
import os

HEADER = 'x-g2c-muted-reminder-kinds'
SWITCH = 'CJ_LIO_MUTED_REMINDERS'
MAX_BYTES = 256
# In the App's order (LioReminderKind), with what the answer is told each one is.
KINDS = {
    'booking_release': 'when tickets for an attraction open for booking',
    'closed_day': 'an attraction being closed on the day they plan to go',
    'last_service': 'the last train or bus',
    'weather_alert': 'official weather warnings',
    'visa_stay': 'the days left on a visa-free stay',
    'flight_change': 'changes to their flight',
    'train_check': 'checking their train',
    'leave': 'when to set off for the next stop',
}
_log = logging.getLogger('cj_usage.audit')


def enabled(environ=None):
    return (os.environ if environ is None else environ).get(SWITCH) == '1'


def parse(values):
    """(kinds, dropped): the known kinds in `KINDS` order without repeats, and how many things were dropped. `values`
    is every value the header arrived with. A repeated or over-long header counts as one drop and keeps nothing."""
    if not values:
        return (), 0
    # Starlette decodes ASGI header values as Latin-1, one character per original wire byte.
    if len(values) != 1 or len(values[0]) > MAX_BYTES:
        return (), 1
    words = values[0].split(',')
    said = {word for word in words if word in KINDS}
    return tuple(kind for kind in KINDS if kind in said), sum(word not in KINDS for word in words)


def from_request(request):
    """The kinds a send request names; () while the switch is off. Drops are counted in the log, never their text."""
    if not enabled():
        return ()
    kinds, dropped = parse(request.headers.getlist(HEADER))
    if dropped:
        _log.info('LIO_MUTED_REMINDER_KINDS_DROPPED count=%d', dropped)
    return kinds


def read(database, binding):
    """The kinds kept on this RUN's message; () while the switch is off, when there are none, or when they cannot
    be read (the answer then goes on without the note)."""
    if not enabled():
        return ()
    try:
        with database.connect(binding.scope) as connection:
            row = connection.execute(
                'SELECT lio_muted_reminder_kinds FROM cj_message_receipt WHERE scope=%s AND conversation_id=%s '
                'AND generation=%s AND message_id=%s AND run_id=%s',
                (binding.scope, binding.conversation_id, binding.generation, binding.message_id,
                 binding.run_id)).fetchone()
        stored = set(row[0] or ()) if row is not None else set()
        return tuple(kind for kind in KINDS if kind in stored)
    except Exception as error:
        _log.info('LIO_MUTED_REMINDER_KINDS_UNAVAILABLE run_id=%s error=%s', binding.run_id, type(error).__name__)
        return ()


def prompt(kinds):
    """What the answer is told, or '' when no kind is turned off. Fixed words only."""
    named = [KINDS[kind] for kind in kinds if kind in KINDS]
    if not named:
        return ''
    return ('The traveler has these reminders turned off: ' + '; '.join(named) + '. Do not bring them up or offer them '
            'on your own. If the traveler asks about one, if it matters for their safety or their legal right to stay, or '
            'if leaving it out would make a plan you give not work (for example a place that is closed on the day you '
            'put it on), answer as usual and say so.')
