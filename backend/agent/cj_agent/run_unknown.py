"""#2317: which raise site ended a Lio RUN as unknown, without any exception text in the log.

Every ProviderUnknown in backend/ is raised with a code-literal message, so a short hash of that message
names its raise site; `scripts/lio_unknown_sites.py` maps a hash back to file:line offline. The message
itself is never logged. `reason` is the M4 wire rejection code (already code-owned, see provider.py) and
`cause` the class name of the chained exception, if any."""
import hashlib
import re

_CODE = re.compile(r'[a-z_]{1,40}')
_CLASS = re.compile(r'[A-Za-z_][A-Za-z0-9_]{0,63}')


def site_of(message):
    return hashlib.sha256(message.encode('utf-8', 'surrogatepass')).hexdigest()[:12]


def unknown_site(error):
    message = error.args[0] if len(error.args) == 1 and type(error.args[0]) is str else ''
    reason = getattr(error, 'reason', None)
    reason = reason if type(reason) is str and _CODE.fullmatch(reason) else '-'
    cause = error.__cause__ if error.__cause__ is not None else (
        None if error.__suppress_context__ else error.__context__)
    name = '-' if cause is None else type(cause).__name__ if _CLASS.fullmatch(type(cause).__name__) else 'other'
    return site_of(message), reason, name
