"""Traveler-only local help from the reviewed fixed lead (#2991). No action or cards.1 wire format."""
from dataclasses import dataclass

from cj_message.lio_safety import REQUIREMENTS

from ..lio_safety_gate import LINES


@dataclass(frozen=True)
class OfficialChannel:
    category: str
    numbers: tuple[str, ...]
    # Keep the conditions on each number and the instructions for in-person help word for word.
    text: str


@dataclass(frozen=True)
class LocalHelpCard:
    channels: tuple[OfficialChannel, ...]
    kind: str = 'local_help'


# #1863 and #2715, then #2661 comment 7539404812 (N1–N3). No numbers from a model, tool or user.
_NUMBERS = {
    'emergency': ('120', '110'),
    'lost_documents': ('110',),
    'medical': ('120',),
    'police': ('110',),
    'overstay': ('12367', '+86-12367'),
    'crisis': ('120', '110', '12356'),
    # #2991 / #3300: a fire is 119 first, with 120 beside it when someone is hurt; forced shopping is 12301, 110 for a threat.
    'fire': ('119', '120'),
    'complaint': ('12301', '110'),
}


def _reviewed(language):
    reviewed = {line[language]: rule.key for rule in REQUIREMENTS
                if rule.key in ('emergency', 'lost_documents', 'medical') for _, line in rule.essentials}
    reviewed.update({LINES[key][language]: key for key in ('police', 'overstay', 'crisis', 'fire', 'complaint')})
    return reviewed


def reviewed_lines():
    """Every reviewed sentence a local_help card may carry, in both languages."""
    return frozenset((*_reviewed('zh'), *_reviewed('en')))


def numbers_in(line):
    """The numbers a reviewed sentence holds: those of its kind, as whole numbers (110 is not in 12110)."""
    key = {**_reviewed('zh'), **_reviewed('en')}.get(line)
    return tuple(number for number in _NUMBERS.get(key, ()) if _holds(line, number))


def _holds(line, number):
    # No regular expression here (a test keeps the keyword tables to one place): the number, not inside a longer one.
    at = line.find(number)
    while at >= 0:
        before, after = line[at - 1:at] if at else '', line[at + len(number):at + len(number) + 1]
        if not (before and before in '0123456789+-') and not (after and after in '0123456789'):
            return True
        at = line.find(number, at + 1)
    return False


def local_help(channel, gate, lead, locale):
    """One card for a fixed turn, in lead order. Only the lines actually selected by the gate count:
    an allergy may have the ambulance line alone, and a lost passport may have only the consular line."""
    if channel != 'fixed' or not lead:
        return None
    language = 'zh' if locale == 'zh' else 'en'
    reviewed = _reviewed(language)
    channels = []
    for line in lead.splitlines():
        key = reviewed.get(line)
        # The lead is made from the keys and from the notice kinds (gate.fixed_lines): a fire beside a crash is in it.
        if key in gate.keys or key in gate.notice:
            channels.append(OfficialChannel(key, numbers_in(line), line))
    return LocalHelpCard(tuple(channels)) if channels else None


def show_card(card):
    """The card as `Reply.cards` carries it (cards.py, kind `local_help`): the reviewed sentences word for word, then
    the numbers they hold, in order and once each. None without a card."""
    from .data import HelpShow
    if card is None:
        return None
    numbers = tuple(dict.fromkeys(number for channel in card.channels for number in channel.numbers))
    if not numbers:  # a lead with only the consular sentence: nothing to dial, so no card
        return None
    return HelpShow('local_help', tuple(channel.text for channel in card.channels), numbers)
