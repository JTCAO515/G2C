"""The account-level journey ("this trip to China"), ADR-0014 / JOURNEY@1 candidate (#2644 P4-c).

A journey is a container per Trip scope: at most one is active (database index), it may hold one Trip
(``'trip-'+journey_id``, set once), wishes (places not yet on a day) and Lio's pending operation
proposals. Its logistics facts live in NEEDS (``needs_id='journey-'+journey_id``) and are read by the
caller; this module never reads NEEDS.

Adoption copies, never points: when a journey is created with ``adopt_trip_id``, the current bytes of that
same-scope Trip (structured.3 or .4, not withdrawn) become version 1 of the journey's own Trip through the
sole commit point, basis ``journey-adopt.1``. The old Trip and every conversation pointer to it are left
untouched: the new chain reads and writes only the copy, the old chain keeps reading and writing the old
Trip, before and after a rollback. An old Trip is adopted at most once (database unique key); asking again
starts a plain journey without a second copy.

Everything runs inside :meth:`Repository.transaction` (the Trip scope row lock serialises every journey
write of the account). Database triggers repeat the state rules (0068); this module never writes a time.
"""
from dataclasses import dataclass
from hashlib import sha256
import json
import secrets

from .domain import Action, Conflict, Denied, Proposal, Trip, identifier, packed
from . import structured_v3, structured_v4

ADOPT_BASIS = 'journey-adopt.1'
OPS_USER_BASIS = 'trip-ops-user.1'
OPS_CONFIRMED_BASIS = 'trip-ops-confirmed.1'
UNDO_BASIS = 'journey-undo.1'
JOURNEY_BASES = frozenset({ADOPT_BASIS, OPS_USER_BASIS, OPS_CONFIRMED_BASIS, UNDO_BASIS})
ORIGINS = ('auto', 'user', 'adopted')
END_REASONS = ('expired', 'new_journey', 'user_ended')
ADOPTABLE = (structured_v3.VERSION, structured_v4.VERSION)
_COLUMNS = ('journey_id,state,origin,trip_id,adopted_trip_id,adopted_trip_version,created_at,last_active_at,'
            'ended_at,ended_reason,ended_action_id,device_import_at,device_import_action_id,created_action_id')


@dataclass(frozen=True)
class Journey:
    journey_id: str
    state: str
    origin: str
    trip_id: str | None
    adopted_trip_id: str | None
    adopted_trip_version: int | None
    created_at: object
    last_active_at: object
    ended_at: object
    ended_reason: str | None
    ended_action_id: str | None
    device_import_at: object
    device_import_action_id: str | None
    created_action_id: str | None = None

    @property
    def needs_id(self):
        return 'journey-' + self.journey_id


@dataclass(frozen=True)
class Wish:
    wish_id: str
    text: str
    place: dict | None
    note: str | None
    origin: str
    added_at: object


@dataclass(frozen=True)
class PendingProposal:
    proposal_id: str
    base_version: int
    ops: list
    diff: list
    expires_at: object


@dataclass(frozen=True)
class Snapshot:
    """What the journey holds now. ``origins`` covers every item of the current Trip version."""
    journey: Journey
    trip: Trip | None
    document: dict | None
    origins: dict
    wishes: tuple
    proposals: tuple


def trip_id_for(journey_id):
    return 'trip-' + journey_id


def _journey_id():
    return 'j-' + secrets.token_hex(16)


class JourneyConfirm:
    """Confirmation adapter for the journey bases, delegating every other basis to ``fallback``.

    A journey basis is accepted only for a candidate this process registered inside the same scope
    transaction (:meth:`expect`), after it checked the authority itself under the scope lock: the
    adoption copy read the source bytes (``journey-adopt.1``); the traveler's App request was
    authenticated and its ops applied by code (``trip-ops-user.1``); the ``jc1.`` confirmation, the
    proposal and the re-applied diff were checked (``trip-ops-confirmed.1``); the App undo request named the
    latest version and the bytes are the previous version's (``journey-undo.1``). The candidate must be
    exactly the registered bytes under the registered basis. Nothing else is accepted for these bases.
    """

    def __init__(self, fallback=None):
        self.fallback = fallback
        self._copies = {}

    def check_before_commit(self, scope, action, proposal, database_now):
        """Forward the final pre-commit recheck to the wrapped confirmer (journey bases need none)."""
        if proposal.basis_version in JOURNEY_BASES:
            return
        final = getattr(self.fallback, 'check_before_commit', None)
        if final is not None:
            final(scope, action, proposal, database_now)

    def expect(self, scope, proposal_id, basis, content):
        if basis not in JOURNEY_BASES:
            raise ValueError('journey basis required')
        self._copies[(scope, proposal_id)] = (basis, sha256(content).hexdigest())

    def expect_copy(self, scope, proposal_id, content):
        self.expect(scope, proposal_id, ADOPT_BASIS, content)

    def forget(self, scope, proposal_id):
        self._copies.pop((scope, proposal_id), None)

    def __call__(self, scope, action, proposal):
        if proposal.basis_version in JOURNEY_BASES:
            expected = self._copies.get((scope, proposal.proposal_id))
            return (expected is not None and action.kind == 'accept'
                    and expected == (proposal.basis_version, sha256(proposal.content).hexdigest()))
        if self.fallback is None:
            return False
        return self.fallback(scope, action, proposal)


class JourneyStore:
    """Journey reads and the journey-row writes. Operation writes come in P4-d on the same transaction."""

    def __init__(self, repository, *, new_id=_journey_id):
        if not isinstance(getattr(repository, 'confirm', None), JourneyConfirm):
            raise ValueError('a Trip repository with a JourneyConfirm adapter is required')
        if not repository.rich:
            raise ValueError('a structured.4 Trip consumer is required')
        self.repository = repository
        self.scope = repository.scope
        self.new_id = new_id

    # ------------------------------------------------------------------ cursor helpers
    def active_in(self, cur):
        cur.execute(f'SELECT {_COLUMNS} FROM cj_journey WHERE scope=%s AND state=%s', (self.scope, 'active'))
        row = cur.fetchone()
        return Journey(*row) if row else None

    def journey_in(self, cur, journey_id):
        cur.execute(f'SELECT {_COLUMNS} FROM cj_journey WHERE scope=%s AND journey_id=%s',
                    (self.scope, identifier(journey_id)))
        row = cur.fetchone()
        return Journey(*row) if row else None

    def touch_in(self, cur, journey_id):
        """Refresh last activity (the database keeps the later of old and now)."""
        cur.execute('UPDATE cj_journey SET last_active_at=last_active_at WHERE scope=%s AND journey_id=%s '
                    'AND state=%s', (self.scope, journey_id, 'active'))
        if cur.rowcount != 1:
            raise Denied('active journey unavailable')

    def create_in(self, cur, *, origin, adopt_trip_id=None, action_id=None):
        """Insert a new active journey (the caller made sure none is active); adopt by copy if asked."""
        if origin not in ORIGINS or (origin == 'adopted') != (adopt_trip_id is not None):
            raise ValueError('journey origin and adoption must agree')
        journey_id = self.new_id()
        if adopt_trip_id is None:
            cur.execute('INSERT INTO cj_journey(scope,journey_id,state,origin,created_action_id) VALUES(%s,%s,%s,%s,%s)',
                        (self.scope, journey_id, 'active', origin, action_id))
            return self.journey_in(cur, journey_id)
        source = self._adoptable(cur, adopt_trip_id)
        cur.execute('INSERT INTO cj_journey(scope,journey_id,state,origin,adopted_trip_id,adopted_trip_version) '
                    'VALUES(%s,%s,%s,%s,%s,%s)', (self.scope, journey_id, 'active', 'adopted',
                                                  source.trip_id, source.version))
        self._copy_in(cur, journey_id, source)
        return self.journey_in(cur, journey_id)

    def _adoptable(self, cur, trip_id):
        cur.execute('SELECT trip_id,version,content FROM cj_trip_record WHERE scope=%s AND trip_id=%s',
                    (self.scope, identifier(trip_id)))
        row = cur.fetchone()
        if row is None:
            raise Denied('adoptable Trip unavailable')
        source = Trip(row[0], row[1], bytes(row[2]))
        if source.trip_id.startswith('trip-j-'):
            raise Denied('a journey Trip is not adopted again')
        cur.execute('SELECT 1 FROM cj_trip_withdrawal WHERE scope=%s AND trip_id=%s', (self.scope, source.trip_id))
        if cur.fetchone() is not None:
            raise Denied('a withdrawn Trip is not adopted')
        document = json.loads(source.content)
        if type(document) is not dict or document.get('content_version') not in ADOPTABLE:
            raise Denied('only structured.3 or structured.4 Trips are adopted')
        return source

    def _copy_in(self, cur, journey_id, source):
        repository, confirm = self.repository, self.repository.confirm
        proposal_id = 'journey-adopt-' + journey_id   # server action ids start with journey- (ADR-0014)
        cur.execute('SELECT EXTRACT(EPOCH FROM clock_timestamp())::bigint')
        expires_at = int(cur.fetchone()[0]) + 300
        proposal = Proposal(proposal_id, trip_id_for(journey_id), 0, ADOPT_BASIS, expires_at, source.content)
        digest = repository._publish_in_tx(cur, proposal)
        confirm.expect_copy(self.scope, proposal_id, source.content)
        try:
            receipt, _ = repository._act_in_tx(cur, Action(proposal_id, 'accept', proposal_id, digest, 'journey-adopt'))
        finally:
            confirm.forget(self.scope, proposal_id)
        if receipt.committed_version != 1:
            raise Conflict('adopted copy must be version 1')
        cur.execute('UPDATE cj_journey SET trip_id=%s WHERE scope=%s AND journey_id=%s',
                    (proposal.trip_id, self.scope, journey_id))

    def end_in(self, cur, journey_id, reason, action_id=None):
        if reason not in END_REASONS:
            raise ValueError('journey end reason')
        journey = self.journey_in(cur, journey_id)
        if journey is None:
            raise Denied('journey unavailable')
        if journey.state != 'active':
            if action_id is not None and journey.ended_action_id == action_id:
                return journey
            raise Conflict('journey already ended')
        cur.execute('UPDATE cj_journey SET state=%s,ended_reason=%s,ended_action_id=%s WHERE scope=%s AND journey_id=%s',
                    ('ended', reason, action_id, self.scope, journey_id))
        return self.journey_in(cur, journey_id)

    # ------------------------------------------------------------------ whole transactions
    def ensure(self, *, origin='auto', adopt_trip_id=None):
        """Return the active journey, touching it; else create one (adopting ``adopt_trip_id`` by copy)."""
        with self.repository.transaction() as cur:
            journey = self.active_in(cur)
            if journey is not None:
                self.touch_in(cur, journey.journey_id)
                return self.journey_in(cur, journey.journey_id)
            if adopt_trip_id is not None and self._can_adopt(cur, adopt_trip_id):
                return self.create_in(cur, origin='adopted', adopt_trip_id=adopt_trip_id)
            return self.create_in(cur, origin=origin)

    def _can_adopt(self, cur, trip_id):
        """Not adopted before and adoptable; anything else starts a plain journey (JOURNEY@1 4.0)."""
        cur.execute('SELECT 1 FROM cj_journey WHERE scope=%s AND adopted_trip_id=%s', (self.scope, identifier(trip_id)))
        if cur.fetchone() is not None:
            return False
        try:
            self._adoptable(cur, trip_id)
        except Denied:
            return False
        return True

    def start_new(self, action_id, *, origin='user'):
        """End the active journey (reason new_journey) and start another, in one transaction."""
        identifier(action_id)
        with self.repository.transaction() as cur:
            cur.execute(f'SELECT {_COLUMNS} FROM cj_journey WHERE scope=%s AND created_action_id=%s',
                        (self.scope, action_id))
            row = cur.fetchone()
            if row is not None:
                if row[2] != origin:
                    raise Conflict('action id reused with another origin')
                return Journey(*row)   # the same action again: the journey it started
            cur.execute('SELECT 1 FROM cj_journey WHERE scope=%s AND %s IN (ended_action_id,device_import_action_id) '
                        'UNION ALL SELECT 1 FROM cj_trip_ops_basis WHERE scope=%s AND action_id=%s '
                        'UNION ALL SELECT 1 FROM cj_trip_ops_proposal WHERE scope=%s AND %s IN (lio_action_id,decided_action_id) '
                        'UNION ALL SELECT 1 FROM cj_trip_receipt WHERE scope=%s AND action_id=%s',
                        (self.scope, action_id) * 4)
            if cur.fetchone() is not None:   # another entry's id: a Conflict, not the unique-key error
                raise Conflict('action id reused')
            current = self.active_in(cur)
            if current is not None:
                self.end_in(cur, current.journey_id, 'new_journey', action_id)
            return self.create_in(cur, origin=origin, action_id=action_id)

    def end(self, journey_id, reason, action_id):
        """End a journey. Same action id on an already ended journey returns it (idempotent)."""
        identifier(action_id)
        with self.repository.transaction() as cur:
            return self.end_in(cur, journey_id, reason, action_id)

    def record_device_import(self, journey_id, action_id):
        """Keep the traveler's consent to copy phone data into this journey (set once, database time)."""
        identifier(action_id)
        with self.repository.transaction() as cur:
            journey = self.journey_in(cur, journey_id)
            if journey is None or journey.state != 'active':
                raise Denied('active journey unavailable')
            if journey.device_import_action_id is not None:
                if journey.device_import_action_id != action_id:
                    raise Conflict('device import consent already recorded')
                return journey
            cur.execute('UPDATE cj_journey SET device_import_action_id=%s WHERE scope=%s AND journey_id=%s',
                        (action_id, self.scope, journey_id))
            return self.journey_in(cur, journey_id)

    def read_snapshot(self, *, as_of=None):
        """The active journey with its Trip, item origins, present wishes and pending unexpired proposals.

        ``as_of`` (an aware datetime, database clock): the state in effect at that instant instead — the
        Trip version committed at or before it (``cj_trip_commit_time``), the wishes present then and the
        proposals pending and unexpired then. None when there is no active journey or it started after
        ``as_of``. :meth:`changes_since` with the same instant lists exactly what came after.
        """
        with self.repository.transaction() as cur:
            journey = self.active_in(cur)
            if journey is None:
                return None
            if as_of is not None:
                cur.execute('SELECT %s::timestamptz < created_at FROM cj_journey WHERE scope=%s AND journey_id=%s',
                            (as_of, self.scope, journey.journey_id))
                if cur.fetchone()[0]:
                    return None
            return self.snapshot_in(cur, journey, as_of)

    def trip_at(self, cur, journey, as_of):
        """``Trip`` of the journey in effect at ``as_of`` (None: current), or None (none yet, or withdrawn)."""
        if journey.trip_id is None:
            return None
        if as_of is None:
            cur.execute('SELECT version,content FROM cj_trip_record WHERE scope=%s AND trip_id=%s',
                        (self.scope, journey.trip_id))
            row = cur.fetchone()
            cur.execute('SELECT 1 FROM cj_trip_withdrawal WHERE scope=%s AND trip_id=%s', (self.scope, journey.trip_id))
        else:
            cur.execute("SELECT r.committed_version,p.content FROM cj_trip_receipt r "
                        "JOIN cj_trip_commit_time t ON (t.scope,t.action_id)=(r.scope,r.action_id) "
                        "JOIN cj_trip_proposal p ON (p.scope,p.proposal_id)=(r.scope,r.proposal_id) "
                        "WHERE r.scope=%s AND r.trip_id=%s AND r.kind='accept' AND t.committed_at<=%s "
                        "ORDER BY r.committed_version DESC LIMIT 1", (self.scope, journey.trip_id, as_of))
            row = cur.fetchone()
            cur.execute('SELECT 1 FROM cj_trip_withdrawal WHERE scope=%s AND trip_id=%s AND created_at<=%s',
                        (self.scope, journey.trip_id, as_of))
        if row is None or cur.fetchone() is not None:
            return None
        return Trip(journey.trip_id, row[0], bytes(row[1]))

    def wishes_at(self, cur, journey, as_of=None):
        if as_of is None:
            cur.execute('SELECT wish_id,text,place,note,origin,added_at FROM cj_journey_wish WHERE scope=%s '
                        'AND journey_id=%s AND removed_at IS NULL ORDER BY added_at,wish_id',
                        (self.scope, journey.journey_id))
        else:
            cur.execute('SELECT wish_id,text,place,note,origin,added_at FROM cj_journey_wish WHERE scope=%s '
                        'AND journey_id=%s AND added_at<=%s AND (removed_at IS NULL OR removed_at>%s) '
                        'ORDER BY added_at,wish_id', (self.scope, journey.journey_id, as_of, as_of))
        return tuple(Wish(r[0], r[1], json.loads(bytes(r[2])) if r[2] is not None else None, r[3], r[4], r[5])
                     for r in cur.fetchall())

    def snapshot_in(self, cur, journey, as_of=None):
        trip = self.trip_at(cur, journey, as_of)
        document, origins = None, {}
        if trip is not None:
            document = json.loads(trip.content)
            cur.execute('SELECT item_id,origin FROM cj_trip_item_origin WHERE scope=%s AND trip_id=%s '
                        'AND trip_version=%s', (self.scope, trip.trip_id, trip.version))
            recorded = dict(cur.fetchall())
            # ADR-0012: an item without a recorded origin counts as the person's.
            origins = {item['id']: recorded.get(item['id'], 'user') for item in document['items']}
        wishes = self.wishes_at(cur, journey, as_of)
        if as_of is None:
            cur.execute('SELECT proposal_id,base_version,ops,diff,expires_at FROM cj_trip_ops_proposal WHERE scope=%s '
                        'AND journey_id=%s AND status=%s AND expires_at>clock_timestamp() ORDER BY created_at,proposal_id',
                        (self.scope, journey.journey_id, 'pending'))
        else:
            cur.execute('SELECT proposal_id,base_version,ops,diff,expires_at FROM cj_trip_ops_proposal WHERE scope=%s '
                        'AND journey_id=%s AND created_at<=%s AND (decided_at IS NULL OR decided_at>%s) AND expires_at>%s '
                        'ORDER BY created_at,proposal_id', (self.scope, journey.journey_id, as_of, as_of, as_of))
        proposals = tuple(PendingProposal(r[0], r[1], json.loads(bytes(r[2])), json.loads(bytes(r[3])), r[4])
                          for r in cur.fetchall())
        return Snapshot(journey, trip, document, origins, wishes, proposals)

    def changes_since(self, since, lang='zh', *, visibility=None):
        """What changed in the active journey after ``since`` (database clock), one traveler-readable line
        each, oldest first, without internal ids: App edits, Lio proposals and the traveler's decisions,
        undo and withdrawal. Pairs with ``read_snapshot(as_of=since)``."""
        if lang != 'zh':
            raise ValueError('only zh lines are written today')
        with self.repository.transaction() as cur:
            journey = self.active_in(cur)
            if journey is None:
                return ()
            visible = visibility(cur, journey) if visibility is not None else None

            def line(head, raw, proposal_id=None):
                diff = json.loads(bytes(raw))
                if visible is not None:
                    diff = visible.diff(diff, proposal_id=proposal_id)
                    if not diff:
                        return None
                return _change_line(head, diff, current_only=visible is not None and proposal_id is None)

            events = []
            created = False
            # One action writes the Trip (cj_trip_commit_time), then its wishes, then its basis row, each at the
            # database clock. It is timed by the latest of them, the basis row, so a ``since`` falling between
            # two of its writes lists the action instead of missing the part read_snapshot(as_of) did not show.
            cur.execute('SELECT greatest(t.committed_at,b.committed_at) AS at,b.basis,b.diff,b.trip_version '
                        'FROM cj_trip_ops_basis b '
                        'LEFT JOIN cj_trip_commit_time t ON (t.scope,t.action_id)=(b.scope,b.action_id) '
                        'WHERE b.scope=%s AND b.journey_id=%s AND greatest(t.committed_at,b.committed_at)>%s',
                        (self.scope, journey.journey_id, since))
            for at, basis, diff, version in cur.fetchall():
                if version == 1:
                    created = True
                head = '你在 App 里改了' if basis == OPS_USER_BASIS else '你确认了 Lio 的修改'
                events.append((at, line(head, diff)))
            cur.execute('SELECT created_at,diff,proposal_id FROM cj_trip_ops_proposal WHERE scope=%s AND journey_id=%s '
                        'AND created_at>%s', (self.scope, journey.journey_id, since))
            for at, diff, proposal_id in cur.fetchall():
                events.append((at, line('Lio 提议修改（还没保存，等你确认）', diff, proposal_id)))
            cur.execute("SELECT decided_at,diff,proposal_id FROM cj_trip_ops_proposal WHERE scope=%s AND journey_id=%s "
                        "AND status='declined' AND decided_at>%s", (self.scope, journey.journey_id, since))
            for at, diff, proposal_id in cur.fetchall():
                events.append((at, line('你没有采用 Lio 的提议', diff, proposal_id)))
            cur.execute("SELECT decided_at,diff,proposal_id FROM cj_trip_ops_proposal WHERE scope=%s AND journey_id=%s "
                        "AND status='superseded' AND decided_at>%s", (self.scope, journey.journey_id, since))
            for at, diff, proposal_id in cur.fetchall():
                events.append((at, line('Lio 的这份提议已被替换，没有保存', diff, proposal_id)))
            # A proposal stops waiting when its time runs out, whether or not anything has marked the row yet.
            cur.execute("SELECT expires_at,diff,proposal_id FROM cj_trip_ops_proposal WHERE scope=%s AND journey_id=%s "
                        "AND status IN ('pending','expired') AND expires_at>%s AND expires_at<=clock_timestamp()",
                        (self.scope, journey.journey_id, since))
            for at, diff, proposal_id in cur.fetchall():
                events.append((at, line('Lio 的提议已过期，没有保存', diff, proposal_id)))
            if journey.trip_id is not None:
                cur.execute("SELECT t.committed_at FROM cj_trip_receipt r "
                            "JOIN cj_trip_commit_time t ON (t.scope,t.action_id)=(r.scope,r.action_id) "
                            "JOIN cj_trip_proposal p ON (p.scope,p.proposal_id)=(r.scope,r.proposal_id) "
                            "WHERE r.scope=%s AND r.trip_id=%s AND p.basis_version=%s AND t.committed_at>%s",
                            (self.scope, journey.trip_id, UNDO_BASIS, since))
                events.extend((row[0], '你撤销了上一次修改，行程回到之前的样子') for row in cur.fetchall())
                cur.execute('SELECT created_at FROM cj_trip_withdrawal WHERE scope=%s AND trip_id=%s AND created_at>%s',
                            (self.scope, journey.trip_id, since))
                events.extend((row[0], '这份行程已撤回') for row in cur.fetchall())
            events.sort(key=lambda event: event[0])
            lines = [text for _at, text in events if text is not None]
            # create_trip records only add_item diffs. Read the current calendar, never a proposed or withdrawn one.
            if created and visible is not None:
                trip = self.trip_at(cur, journey, None)
                if trip is not None:
                    lines.append(f'已新建行程，当前{_trip_dates(json.loads(trip.content))}。')
            return tuple(lines)


# ---------------------------------------------------------------------- prompt rendering

def handles(snapshot):
    """Short handles for the model: ``d<day>.<k>`` for items, ``w<k>`` for wishes; renumbered per snapshot."""
    mapping = {}
    if snapshot.document is not None:
        counts = {}
        for item in snapshot.document['items']:
            day = item['schedule']['start']['day_index']
            counts[day] = counts.get(day, 0) + 1
            mapping[f'd{day}.{counts[day]}'] = item['id']
    for k, wish in enumerate(snapshot.wishes, 1):
        mapping[f'w{k}'] = wish.wish_id
    return mapping


def _clock(event):
    value = event['time']
    return value['value'][:5] if value.get('state') == 'known' else None


def _item_line(handle, item, origin):
    start, end = _clock(item['schedule']['start']), _clock(item['schedule']['end'])
    when = (start + ('-' + end if end else '')) if start else '时间未定'
    place = item.get('place')
    name = place['name_zh'] if type(place) is dict else item['text']
    flags = []
    if type(place) is dict and place.get('state') == 'matched':
        flags.append('地点已核对')
    elif type(place) is dict:
        flags.append('地点未确认')
    if item['fixed'] == dict(state='known', value=True):
        flags.append('固定')
    if origin == 'user':
        flags.append('旅客定的')
    return f'- {handle} {when} {name}' + (f'（{"，".join(flags)}）' if flags else '')


def _where_text(where):
    if where is None:
        return None
    return f"第 {where['day']} 天「{where['name']}」" + (f"（{where['time']}）" if where.get('time') else '（时间待定）')


_MARKS = {'user': '旅客定的', 'tombstone': '之前删掉过'}
_FACT_NAMES = {'arrival': '抵达', 'departure': '离开', 'party_size': '人数', 'pace': '节奏'}


def _fact_text(value):
    """A NEEDS observation or event in a few words; unknown is said, never guessed."""
    if type(value) is not dict:
        return '未填'
    if 'state' in value:
        if value['state'] == 'known':
            return str(value.get('value'))
        return '不确定' if value['state'] == 'uncertain' else '未填'
    parts = [_fact_text(value.get(k)) for k in ('date', 'time', 'place')]
    parts = [x for x in parts if x not in ('未填', '不确定')]
    return ' '.join(parts) if parts else '未填'


_FIXED_KINDS = {'hotel': '住宿', 'transport': '城际交通', 'appointment': '预约', 'intent': '打算'}
_BOOKING = {'booked': '已订', 'intended': '打算订', 'cancelled': '已取消'}


def _known(value):
    text = _fact_text(value)
    return '未知' if text in ('未填', '不确定') else text


def _fixed_item_text(item):
    kind = _FIXED_KINDS.get(item.get('kind'), '安排')
    start, end = _known(item.get('start')), _known(item.get('end'))
    when = start if start == end or end == '未知' else f'{start} 到 {end}'
    booking = item.get('booking_status')
    state = _BOOKING.get(booking.get('value'), '未知') if type(booking) is dict and booking.get('state') == 'known' \
        else '是否已订未知'
    return f"{kind}「{item.get('description', '')}」，时间 {when}，{state}"


def facts_lines(fields):
    """The trip facts (the journey's NEEDS fields) as prompt lines: arrival, departure, party size, pace and the
    fixed items. Every missing field is written as unknown, never guessed; no item id appears. Same fields,
    same lines."""
    fields = fields if type(fields) is dict else {}
    lines = [f"{name}：{_known(fields.get(key))}" for key, name in _FACT_NAMES.items()]
    items = [item for item in fields.get('fixed_items', ()) if type(item) is dict]
    if not items:
        lines.append('已定的安排（住宿、城际交通等）：没看到记录')
        return tuple(lines)
    lines.append('已定的安排：')
    lines.extend(f'- {_fixed_item_text(item)}' for item in items)
    return tuple(lines)


def diff_line(entry):
    """One code-written line per diff entry; the model explains why, never what changed."""
    kind = entry.get('kind')
    marks = ''.join(f'［{_MARKS[m]}］' for m in entry.get('marks', ()) if m in _MARKS)
    if kind in ('wish_add', 'wish_remove', 'wish_to_day'):
        wish = entry.get('after') or entry.get('before') or {}
        text = wish.get('text', '')
        if kind == 'wish_add':
            return f'- 想去：加「{text}」{marks}'
        if kind == 'wish_remove':
            return f'- 想去：去掉「{text}」'
        return f"- 想去「{text}」排进第 {wish.get('day')} 天{marks}"
    if kind == 'set_fact':
        return f"- {_FACT_NAMES.get(entry.get('item'), entry.get('item'))}：{_fact_text(entry.get('before'))} → {_fact_text(entry.get('after'))}"
    if kind in ('fixed_item_upsert', 'fixed_item_remove'):
        item = entry.get('after') or entry.get('before') or {}
        verb = '去掉' if kind == 'fixed_item_remove' else ('改' if entry.get('before') else '加')
        return f"- 已定的安排：{verb}「{item.get('description', '')}」"
    if kind in ('add_day', 'remove_day'):
        return f"- {'加一天' if kind == 'add_day' else '删掉空的一天'}：第 {entry.get('day')} 天"
    if kind in ('set_dates', 'rename_trip'):
        return f"- {'日期' if kind == 'set_dates' else '标题'}：{entry.get('before')} → {entry.get('after')}"
    before, after = _where_text(entry.get('before')), _where_text(entry.get('after'))
    if before and after:
        return f'- {before} → {after}{marks}'
    if after:
        return f'- 新增 {after}{marks}'
    if before:
        return f'- 删除 {before}{marks}'
    return f'- {kind}'


_diff_line = diff_line


def _change_line(head, diff, *, current_only=False):
    # Saved facts and bookings may have private before-values. Show only the current observation to Lio.
    lines = []
    for entry in diff:
        if current_only and entry['kind'] == 'set_fact':
            lines.append(f"{_FACT_NAMES[entry['item']]}：{_fact_text(entry['after'])}")
        elif current_only and entry['kind'] == 'fixed_item_upsert':
            lines.append(_fixed_item_text(entry['after']))
        else:
            lines.append(diff_line(entry)[2:])
    return f"{head}：{'；'.join(lines)}" if lines else head


def _trip_dates(document):
    calendar = document['calendar']
    dates = '日期未定' if calendar['state'] != 'dated' else f"从 {calendar['start_date']} 开始"
    return f"共 {len(document['days'])} 天，{dates}"


def prompt_lines(snapshot, facts_lines=(), *, visible=None):
    """Section 4 of the prompt as ``(saved, preview)`` line tuples, without titles (the caller adds them).

    ``saved`` is the committed Trip, the caller's already-rendered NEEDS lines and the wishes; ``preview``
    lists each pending proposal's code-written diff lines (not saved). Same snapshot, same bytes. Unknown is
    written as unknown; internal ids never appear. ``facts_lines`` must already say unknown explicitly.
    """
    if snapshot is None:
        return ('还没有进行中的出行。',), ()
    saved = []
    document = snapshot.document
    if document is None:
        saved.append('行程：还没有。')
    else:
        saved.append(f"行程：{document['title']}，{_trip_dates(document)}，第 {snapshot.trip.version} 版。")
        by_id = {v: k for k, v in handles(snapshot).items()}
        for day in document['days']:
            n = day['day_index']
            head = f'第 {n} 天' + (f"（{day['date']}）" if 'date' in day else '')
            if 'theme' in day:
                head += f"：{day['theme']}"
            saved.append(head)
            items = [i for i in document['items'] if i['schedule']['start']['day_index'] == n
                     and (visible is None or i['id'] not in visible.removed_placements)]
            if not items:
                saved.append('- 这天还没有安排')
            for item in items:
                saved.append(_item_line(by_id[item['id']], item, snapshot.origins.get(item['id'], 'user')))
    saved.extend(facts_lines)
    # Mask only after numbering: edit_trip resolves handles on the original stretch snapshot.
    wishes = [f'- w{k} {wish.text}' for k, wish in enumerate(snapshot.wishes, 1)
              if visible is None or wish.wish_id not in visible.removed]
    if wishes:
        saved.extend(['想去（还没排进哪天）：', *wishes])
    preview = []
    for k, proposal in enumerate(snapshot.proposals, 1):
        diff = proposal.diff if visible is None else visible.diff(proposal.diff, proposal_id=proposal.proposal_id)
        if diff:
            preview.append(f'修改建议 {k}（基于第 {proposal.base_version} 版，等旅客确认）：')
            preview.extend(_diff_line(entry) for entry in diff)
    return tuple(saved), tuple(preview)


def packed_snapshot_key(snapshot):
    """Cache key of a snapshot (journey, Trip version, wishes, proposals); internal use only."""
    if snapshot is None:
        return sha256(b'none').hexdigest()
    return sha256(packed([snapshot.journey.journey_id, snapshot.trip.version if snapshot.trip else 0,
                          [w.wish_id for w in snapshot.wishes], [p.proposal_id for p in snapshot.proposals]])).hexdigest()
