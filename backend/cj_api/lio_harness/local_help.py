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
}


def local_help(channel, gate, lead, locale):
    """One card for a fixed turn, in lead order. Only the lines actually selected by the gate count:
    an allergy may have the ambulance line alone, and a lost passport may have only the consular line."""
    if channel != 'fixed' or not lead:
        return None
    language = 'zh' if locale == 'zh' else 'en'
    reviewed = {line[language]: rule.key for rule in REQUIREMENTS
                if rule.key in ('emergency', 'lost_documents', 'medical') for _, line in rule.essentials}
    reviewed.update({LINES[key][language]: key for key in ('police', 'overstay', 'crisis')})
    channels = []
    for line in lead.splitlines():
        key = reviewed.get(line)
        if key in gate.keys:
            numbers = tuple(number for number in _NUMBERS[key] if number in line)
            channels.append(OfficialChannel(key, numbers, line))
    return LocalHelpCard(tuple(channels)) if channels else None
