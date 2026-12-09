"""Step 2, the entry gate (#2661 owns the rules; this is the place they plug in).

Reuses the reviewed recognisers of the old chain: lio_safety.matched for emergencies, lost documents and illness,
lio_safety.allergy_context for a food allergy said earlier in the conversation, and the traveler file's safety entries.
"""
from .data import Gate

_EMERGENCY_KEYS = ('emergency', 'lost_documents', 'medical')


def safety_gate(request, state):
    from cj_message.lio_safety import allergy_context, matched
    keys = list(matched(request.text))
    said = [turn.text for turn in state.history if turn.role == 'traveler']
    if allergy_context((*said, request.text)) or any(entry.safety for entry in state.traveler.entries):
        keys.append('safety_profile')
    risk = 'emergency' if any(key in _EMERGENCY_KEYS for key in keys) else None
    return Gate(risk, tuple(dict.fromkeys(keys)))


def fixed_lines(request, gate):
    """The reviewed lines for this message and what the gate found. An emergency: the must-say lines, word for word
    from lio_safety. A decline: the reviewed sentence for gate.keys, written and reviewed in #2661; until it is,
    there is none and the turn gives the plain conservative answer."""
    if gate.risk == 'decline':
        return ''
    from cj_message.lio_safety import supplement
    # The reviewed lines exist in Chinese and English; any other answer language gets the English ones.
    return supplement(request.text, '', 'zh' if request.locale == 'zh' else 'en').strip()


def safe_text(text, request, gate):
    """The old answer path's two reviewed safety rewrites, applied to every answer of the new chain until the checks
    of #2661 take their place. With a food allergy said in this conversation (or a safety entry in the traveler file),
    advice to taste or try a little is taken out and the fixed reminder put in its place (lio_safety.strip_tasting,
    the fix of the 12-08 drill). Then every must-say line the answer lacks is appended (lio_safety.supplement).
    Both are the reviewed functions, word for word, and neither waits for CJ_LIO_SAFETY_LINES."""
    from cj_message.lio_safety import strip_tasting, supplement
    locale = 'zh' if request.locale == 'zh' else 'en'
    if 'safety_profile' in gate.keys:
        text = strip_tasting(text, locale)
    return text + supplement(request.text, text, locale)
