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


def fixed_lines(request):
    """The reviewed must-say lines for this message, word for word from lio_safety."""
    from cj_message.lio_safety import supplement
    # The reviewed lines exist in Chinese and English; any other answer language gets the English ones.
    return supplement(request.text, '', 'zh' if request.locale == 'zh' else 'en').strip()
