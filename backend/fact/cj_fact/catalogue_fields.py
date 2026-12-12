"""Field checks for packaged knowledge files at the read boundary."""
from datetime import date
import re
from urllib.parse import urlsplit

from .policy import FactFailure


def calendar_day(value, error: str) -> date:
    """Only a real YYYY-MM-DD, never an ISO week or a compact date."""
    if type(value) is not str or re.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2}', value) is None:
        raise FactFailure(error)
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise FactFailure(error) from None


def catalogue_text(value):
    return type(value) is str and value != '' and value.strip() == value and '\n' not in value


def catalogue_source(url):
    """A specific https page, as validate.py requires; the approved-host list is checked there, on the source."""
    if not catalogue_text(url):
        return False
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError:
        return False
    return (parts.scheme == 'https' and bool(parts.hostname) and port is None and parts.path not in ('', '/')
            and not parts.username and not parts.password and not parts.fragment)
