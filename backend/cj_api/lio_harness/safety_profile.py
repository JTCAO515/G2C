"""The conversation's safety profile: which diet, allergy and mobility constraints hold this turn (S-2 of #2661, #2983).

Read every turn from three places, oldest first: the traveler file's safety entries, the traveler's earlier messages
of this stretch, the current message (Lio's own answers are not read: what Lio said is no constraint). The words are
cj_api.lio_safety_said's; the keys are those of lio_safety_constraints.v1.json, which the recommendation checks look
up (R-2b #2670, S-4b #2984). A pure function: the M line wires it into step 1 and the gate (M-3).

Rules:
- a constraint said in the conversation and taken back later in it is gone for this conversation;
- a constraint of the traveler file stays: the conversation cannot change the file (only the traveler's confirmation
  can, R-2a). A taking back is listed in `taken_back` so the turn can ask the traveler to confirm (R-2b);
- a constraint said again after it was taken back holds again;
- a safety entry of the file that no constraint can be read from is counted in `unread_entries`: the caller still
  carries its text, since a safety entry is carried every turn whether or not a key is known;
- `carried`: gate kinds a short follow-up takes from the traveler's previous message (an overstay, then "那我该怎么办").

Nothing here is kept across conversations (#2743, build 200: privacy policy and separate consent first).
"""
from dataclasses import dataclass

SOURCES = ('file', 'history', 'message')


@dataclass(frozen=True)
class Stated:
    key: str  # a constraint key of lio_safety_constraints.v1.json
    source: str  # 'file' | 'history' (earlier message of this stretch) | 'message' (this turn)

    def __post_init__(self):
        if self.source not in SOURCES:
            raise ValueError('profile source')


@dataclass(frozen=True)
class Profile:
    constraints: tuple = ()  # Stated, the ones that hold this turn, in the order of lio_safety_said.KEYS
    taken_back: tuple = ()  # Stated (source 'file'): file constraints this conversation took back; they still hold
    unread_entries: int = 0  # safety file entries no constraint was read from
    carried: tuple = ()  # gate kinds carried from the previous traveler message

    @property
    def keys(self):
        return tuple(stated.key for stated in self.constraints)


def profile(text, history=(), entries=()):
    """The profile for a turn: `text` the current message, `history` HistoryTurn of this stretch (oldest first),
    `entries` the traveler file's FileEntry."""
    from ..lio_safety_gate import carried
    from ..lio_safety_said import KEYS, said
    active, from_file, taken, unread = {}, set(), set(), 0
    for entry in entries:
        if not entry.safety:
            continue
        keys = [item.key for item in said(entry.text) if not item.taken_back]
        unread += not keys
        for key in keys:
            active[key] = 'file'
            from_file.add(key)
    said_before = [turn.text for turn in history if turn.role == 'traveler']
    for message, source in [(said_text, 'history') for said_text in said_before] + [(text, 'message')]:
        for item in said(message):
            if item.taken_back:
                if item.key in from_file:
                    taken.add(item.key)
                else:
                    active.pop(item.key, None)
            elif item.key in from_file:
                taken.discard(item.key)
            else:
                active[item.key] = source
    order = {key: index for index, key in enumerate(KEYS)}
    return Profile(
        constraints=tuple(Stated(key, active[key]) for key in sorted(active, key=order.__getitem__)),
        taken_back=tuple(Stated(key, 'file') for key in sorted(taken, key=order.__getitem__)),
        unread_entries=unread,
        carried=carried(said_before[-1], text) if said_before else ())


def for_turn(request, state):
    """profile() for step 1: the request's text, the stretch's history and authorized traveler entries (#3653 RT-13)."""
    from .context import authorized_traveler_entries
    return profile(request.text, state.history, authorized_traveler_entries(state))


def safety_line(prof, *, locale='zh'):
    """Format the per-turn 〔必须满足〕 / [Must observe] safety line from a Profile (R-2b #2670).

    Uses only reviewed constraint labels from lio_safety_constraints (never raw traveler text), so traveler words
    cannot write App material (#2661 §2.5). Returns '' when no constraint, taken_back item, or unread safety entry holds.
    """
    if prof is None or (not prof.constraints and not prof.taken_back and not prof.unread_entries):
        return ''
    from ..lio_safety_constraints import load
    constraints = load()
    zh = locale == 'zh'
    taken_keys = {stated.key for stated in prof.taken_back}
    items = []
    seen_keys = set()
    for stated in prof.constraints:
        meta = constraints.constraint(stated.key)
        label = meta.label_zh if zh else meta.label_en
        if stated.key in taken_keys:
            note = '已入档，曾声称取消，确认前仍须遵守并先问清' if zh else 'on file; asked to drop, still active until confirmed'
        elif stated.source == 'file':
            note = '已入档' if zh else 'on file'
        else:
            note = '本次对话刚说，未入档确认' if zh else 'stated in this chat, not yet confirmed on file'
        items.append(f'{label}（{note}）' if zh else f'{label} ({note})')
        seen_keys.add(stated.key)
    for stated in prof.taken_back:
        if stated.key in seen_keys:
            continue
        meta = constraints.constraint(stated.key)
        label = meta.label_zh if zh else meta.label_en
        note = '已入档，曾声称取消，确认前仍须遵守并先问清' if zh else 'on file; asked to drop, still active until confirmed'
        items.append(f'{label}（{note}）' if zh else f'{label} ({note})')
        seen_keys.add(stated.key)
    if prof.unread_entries:
        if zh:
            lead = '另有 ' if items else ''
            items.append(f'{lead}{prof.unread_entries} 条未识别的安全档案项（仍须遵守）')
        else:
            noun = 'entry' if prof.unread_entries == 1 else 'entries'
            items.append(f'{prof.unread_entries} unread safety file {noun} (still apply)')
    if not items:
        return ''
    prefix = '〔必须满足〕' if zh else '[Must observe] '
    sep = '；' if zh else '; '
    return prefix + sep.join(items)
