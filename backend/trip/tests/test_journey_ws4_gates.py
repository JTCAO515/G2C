"""Build 109 WS-4 backend regression gates:
1. journey_ops.py:646 unconditional needs_version verification (even when plan.needs_changes is empty).
2. P11 / R09: end() idempotent reconciliation + independent read-only GET /v1/journey/history/{journey_id}.
3. P12 / R08: items[] zero-tombstone incremental upgrade (and negative stops[] rename failure proof).
"""
from contextlib import contextmanager
import copy
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
from pathlib import Path
import unittest

from cj_trip import autosave, structured_v4
from cj_trip.domain import Action, Proposal, packed
from cj_trip.journey import Journey, JourneyConfirm, JourneyStore
from cj_trip.journey_ops import JourneyOps, Refused
from cj_trip.plan_e_migration import (
    upgrade_document_plan_e_compat,
    verify_zero_tombstone_bytes,
    verify_zero_tombstone_upgrade,
)

ROOT = Path(__file__).resolve().parents[3]
DOC_V4 = json.loads((ROOT / 'contracts/trip/structured-examples.4.json').read_bytes())['cases']['matched']['content']
DOC_V3 = json.loads((ROOT / 'contracts/trip/structured-examples.3.json').read_bytes())['dated']


class _State:
    def __init__(self, scope='trip-ws4-a'):
        self.scope = scope
        self.now = datetime(2026, 12, 28, 9, 0, 0, tzinfo=timezone.utc)
        self.journeys = {}
        self.trips = {}          # (scope, trip_id) -> (version, content_bytes)
        self.origins = {}        # (scope, trip_id, version) -> {item_id: origin}
        self.tombstones = []     # (scope, trip_id, item_id, amap_id)
        self.proposals = {}      # (scope, proposal_id) -> dict
        self.basis = {}          # (scope, action_id) -> dict
        self.wishes = {}         # (scope, journey_id, wish_id) -> dict
        self.needs = {}          # (needs_scope, needs_id) -> (version, content_bytes)
        self.receipts = {}       # (scope, action_id) -> (trip_id, version, proposal_id)
        self.trip_proposals = {} # (scope, proposal_id) -> Proposal
        self.fence_calls = []
        self.writes = 0

    def add_journey(self, jid, *, state='active', trip_doc=None, needs_scope='needs-ws4-a', needs_fields=None,
                    needs_version=0, ended_action_id=None, ended_reason=None):
        tid = ('trip-' + jid) if trip_doc is not None else None
        j = Journey(
            journey_id=jid, state=state, origin='user', trip_id=tid,
            adopted_trip_id=None, adopted_trip_version=None,
            created_at=self.now, last_active_at=self.now,
            ended_at=None if state == 'active' else self.now,
            ended_reason=ended_reason, ended_action_id=ended_action_id,
            device_import_at=None, device_import_action_id=None,
        )
        self.journeys[(self.scope, jid)] = j
        if trip_doc is not None:
            raw = packed(trip_doc)
            self.trips[(self.scope, tid)] = (1, raw)
            self.origins[(self.scope, tid, 1)] = {i['id']: 'user' for i in trip_doc['items']}
        if needs_fields is not None:
            self.needs[(needs_scope, j.needs_id)] = (needs_version, packed(needs_fields))
        return j


class _Cursor:
    def __init__(self, state):
        self.state = state
        self._rows = []
        self.rowcount = 0

    @staticmethod
    def _jrow(j):
        return (j.journey_id, j.state, j.origin, j.trip_id, j.adopted_trip_id, j.adopted_trip_version,
                j.created_at, j.last_active_at, j.ended_at, j.ended_reason, j.ended_action_id,
                j.device_import_at, j.device_import_action_id, j.created_action_id)

    def execute(self, sql, params=()):
        s = ' '.join(sql.split())
        self._rows = []
        self.rowcount = 0
        if s.startswith("SELECT set_config('cj.needs_runtime_abi'"):
            self.state.fence_calls.append('abi')
            return
        if 'pg_advisory_xact_lock(public.cj_needs_fence_key(' in s:
            self.state.fence_calls.append('lock')
            return
        if s.startswith('INSERT INTO cj_needs_scope'):
            self.state.fence_calls.append('scope')
            return
        if s == 'SELECT EXTRACT(EPOCH FROM clock_timestamp())':
            self._rows = [(self.state.now.timestamp(),)]
            return
        if s.startswith('SELECT journey_id,state,origin,trip_id') and 'AND state=%s' in s:
            scope, st = params
            for (sc, _), j in self.state.journeys.items():
                if sc == scope and j.state == st:
                    self._rows = [self._jrow(j)]
                    return
            return
        if s.startswith('SELECT journey_id,state,origin,trip_id') and 'AND journey_id=%s' in s:
            scope, jid = params
            j = self.state.journeys.get((scope, jid))
            if j is not None:
                self._rows = [self._jrow(j)]
            return
        if s.startswith('SELECT version,content FROM cj_trip_record WHERE scope=%s AND trip_id=%s'):
            row = self.state.trips.get(params)
            if row is not None:
                self._rows = [row]
            return
        if s.startswith('SELECT version FROM cj_trip_record WHERE scope=%s AND trip_id=%s'):
            row = self.state.trips.get(params)
            if row is not None:
                self._rows = [(row[0],)]
            return
        if s.startswith('SELECT 1 FROM cj_trip_withdrawal'):
            return
        if s.startswith("SELECT item_id FROM cj_trip_item_origin WHERE scope=%s AND trip_id=%s AND trip_version=%s AND origin='user'"):
            origins = self.state.origins.get(params, {})
            self._rows = [(k,) for k, v in origins.items() if v == 'user']
            return
        if s.startswith('SELECT item_id,origin FROM cj_trip_item_origin WHERE scope=%s AND trip_id=%s AND trip_version=%s'):
            origins = self.state.origins.get(params, {})
            self._rows = list(origins.items())
            return
        if s.startswith('SELECT item_id,amap_id FROM cj_trip_item_tombstone'):
            scope, tid = params
            self._rows = [(i, a) for sc, t, i, a in self.state.tombstones if sc == scope and t == tid]
            return
        if s.startswith('SELECT wish_id,text,place,note,origin,added_at FROM cj_journey_wish'):
            scope, jid = params
            self._rows = [
                (w['wish_id'], w['text'], w['place'], w['note'], w['origin'], w['added_at'])
                for (sc, jj, _), w in self.state.wishes.items()
                if sc == scope and jj == jid and not w.get('removed')
            ]
            return
        if s.startswith('SELECT version,content FROM cj_needs_record WHERE scope=%s AND needs_id=%s'):
            row = self.state.needs.get(params)
            if row is not None:
                self._rows = [row]
            return
        if s.startswith("SELECT version FROM cj_needs_revision WHERE scope=%s AND operation='manual_patch' AND action_id=%s"):
            return
        if s.startswith('SELECT request_sha256,trip_id,trip_version,diff FROM cj_trip_ops_basis'):
            row = self.state.basis.get(params)
            if row is not None:
                self._rows = [(row['request_sha256'], row['trip_id'], row['trip_version'], row['diff'])]
            return
        if s.startswith("SELECT proposal_id FROM cj_trip_ops_proposal WHERE scope=%s AND decided_action_id=%s"):
            return
        if s.startswith('SELECT proposal_id,diff,status FROM cj_trip_ops_proposal WHERE scope=%s AND lio_action_id=%s'):
            return
        if s.startswith('SELECT proposal_id,ops_sha256,diff,journey_id,created_at,trip_id,base_version FROM cj_trip_ops_proposal'):
            scope, aid = params
            for (sc, _), p in self.state.proposals.items():
                if sc == scope and p['lio_action_id'] == aid:
                    self._rows = [(p['proposal_id'], p['ops_sha256'], p['diff'], p['journey_id'],
                                   p['created_at'], p['trip_id'], p['base_version'])]
                    return
            return
        if s.startswith('SELECT proposal_id,journey_id,trip_id,base_version,ops,diff,status,lio_action_id'):
            scope, pid = params
            p = self.state.proposals.get((scope, pid))
            if p is not None:
                expired = p['expires_at'] <= self.state.now
                self._rows = [(p['proposal_id'], p['journey_id'], p['trip_id'], p['base_version'],
                               p['ops'], p['diff'], p['status'], p['lio_action_id'],
                               p['expires_at'].timestamp(), expired)]
            return
        if s.startswith('SELECT proposal_id,base_version,ops,diff,expires_at FROM cj_trip_ops_proposal'):
            scope, jid, st = params
            self._rows = [
                (p['proposal_id'], p['base_version'], p['ops'], p['diff'], p['expires_at'])
                for (sc, _), p in self.state.proposals.items()
                if sc == scope and p['journey_id'] == jid and p['status'] == st and p['expires_at'] > self.state.now
            ]
            return
        if s.startswith('SELECT trip_id,base_version,ops,diff,lio_action_id,proposal_id FROM cj_trip_ops_proposal'):
            return
        if s.startswith('INSERT INTO cj_trip_ops_proposal'):
            self.state.writes += 1
            (scope, pid, jid, tid, bv, bsha, bnv, ops_b, ops_sha, diff_b, mscope, rid, laid, st) = params
            self.state.proposals[(scope, pid)] = dict(
                proposal_id=pid, journey_id=jid, trip_id=tid, base_version=bv, base_sha256=bsha,
                base_needs_version=bnv, ops=ops_b, ops_sha256=ops_sha, diff=diff_b,
                message_scope=mscope, run_id=rid, lio_action_id=laid, status=st,
                created_at=self.state.now, expires_at=self.state.now + timedelta(minutes=30),
                decided_action_id=None,
            )
            self.rowcount = 1
            return
        if s.startswith("UPDATE cj_trip_ops_proposal SET status='accepted',decided_action_id=%s"):
            self.state.writes += 1
            aid, scope, pid = params
            p = self.state.proposals.get((scope, pid))
            if p is not None and p['status'] == 'pending':
                p['status'] = 'accepted'
                p['decided_action_id'] = aid
                self.rowcount = 1
            return
        if s.startswith('INSERT INTO cj_trip_ops_basis'):
            self.state.writes += 1
            (scope, aid, jid, basis, pid, tid, tv, req_sha, ops_b, ops_sha, diff_b) = params
            self.state.basis[(scope, aid)] = dict(
                journey_id=jid, basis=basis, proposal_id=pid, trip_id=tid, trip_version=tv,
                request_sha256=req_sha, ops=ops_b, ops_sha256=ops_sha, diff=diff_b,
            )
            self.rowcount = 1
            return
        if s.startswith('UPDATE cj_journey SET last_active_at=last_active_at'):
            self.state.writes += 1
            scope, jid, st = params
            j = self.state.journeys.get((scope, jid))
            if j is not None and j.state == st:
                self.rowcount = 1
            return
        if s.startswith('UPDATE cj_journey SET state=%s,ended_reason=%s,ended_action_id=%s'):
            self.state.writes += 1
            st, reason, aid, scope, jid = params
            j = self.state.journeys[(scope, jid)]
            self.state.journeys[(scope, jid)] = Journey(
                **{**j.__dict__, 'state': st, 'ended_reason': reason, 'ended_action_id': aid,
                   'ended_at': self.state.now})
            self.rowcount = 1
            return
        if s.startswith('SELECT 1 FROM cj_journey WHERE scope=%s AND %s IN (ended_action_id,created_action_id,device_import_action_id)'):
            scope, aid, _s2, _a2 = params
            for (sc, _), j in self.state.journeys.items():
                if sc == scope and aid in (j.ended_action_id, j.created_action_id, j.device_import_action_id):
                    self._rows = [(1,)]
                    return
            if (scope, aid) in self.state.receipts:
                self._rows = [(1,)]
            return
        if s.startswith('SELECT 1 FROM cj_journey WHERE scope=%s AND ended_action_id=%s'):
            scope, aid = params
            for (sc, _), j in self.state.journeys.items():
                if sc == scope and j.ended_action_id == aid:
                    self._rows = [(1,)]
                    return
            return
        if s.startswith('SELECT device_import_at FROM cj_journey WHERE scope=%s AND device_import_action_id=%s'):
            return
        if s.startswith('SELECT r.trip_id,r.committed_version,p.content FROM cj_trip_receipt'):
            return
        if s.startswith('SELECT p.content FROM cj_trip_receipt r JOIN cj_trip_proposal p'):
            scope, aid = params
            rec = self.state.receipts.get((scope, aid))
            if rec is not None:
                prop = self.state.trip_proposals[(scope, rec[2])]
                self._rows = [(prop.content,)]
            return
        if s.startswith("SELECT (clock_timestamp() AT TIME ZONE 'Asia/Shanghai')::date"):
            self._rows = [(self.state.now.date(),)]
            return
        raise AssertionError(f'Unexpected SQL: {s}')

    def fetchone(self):
        return self._rows[0] if self._rows else None

    def fetchall(self):
        return list(self._rows)


class _FakeRepo:
    def __init__(self, state):
        self.state = state
        self.scope = state.scope
        self.confirm = JourneyConfirm()
        self.rich = True

    @contextmanager
    def transaction(self, before_lock=None):
        cur = _Cursor(self.state)
        if before_lock is not None:
            before_lock(cur)
        yield cur

    def _publish_in_tx(self, cur, proposal):
        self.state.writes += 1
        self.state.trip_proposals[(self.scope, proposal.proposal_id)] = proposal
        return proposal.digest(self.scope)

    def _act_in_tx(self, cur, action):
        self.state.writes += 1
        proposal = self.state.trip_proposals[(self.scope, action.proposal_id)]
        assert self.confirm(self.scope, action, proposal), 'confirmation rejected'
        prev = self.state.trips.get((self.scope, proposal.trip_id))
        prev_v = prev[0] if prev else 0
        assert prev_v == proposal.expected_version
        new_v = prev_v + 1
        self.state.trips[(self.scope, proposal.trip_id)] = (new_v, proposal.content)
        doc = json.loads(proposal.content)
        self.state.origins[(self.scope, proposal.trip_id, new_v)] = {i['id']: 'user' for i in doc['items']}
        self.state.receipts[(self.scope, action.action_id)] = (proposal.trip_id, new_v, proposal.proposal_id)

        class _Receipt:
            committed_version = new_v
        return _Receipt(), None


def _hotel_needs(description):
    missing = dict(state='missing')
    empty_event = dict(date=missing, time=missing, timezone=missing, place=missing)
    return dict(fixed_items=[dict(
        item_id='hotel-1', kind='hotel', description=description, applies_to=['party'],
        locked=dict(state='known', value=True), start=empty_event, end=empty_event,
        booking_status=dict(state='known', value='booked'),
    )])


class WS4JourneyGatesTests(unittest.TestCase):
    # ============================================================== 1. journey_ops.py:646 unconditional needs_version
    def test_accept_unconditionally_rejects_stale_needs_version_even_with_empty_needs_changes(self):
        """Hotel branch changes in NEEDS (v1 -> v2) while traveler only edits departure time (set_time,
        empty plan.needs_changes). Old jc1 confirmation MUST be rejected as stale and require re-signing."""
        state = _State('trip-ws4-needs')
        jid = 'j-' + 'a' * 32
        state.add_journey(
            jid, trip_doc=DOC_V4, needs_scope='needs-ws4-a',
            needs_fields=_hotel_needs('王府井分店酒店'), needs_version=1,
        )
        repo = _FakeRepo(state)
        ops = JourneyOps(JourneyStore(repo), key=b'k' * 32, needs_scope='needs-ws4-a')

        # Lio proposes a Trip-only time edit (plan.needs_changes is empty!).
        proposed = ops.propose(
            run_id='ws4', n=1, message_scope='m-ws4',
            ops=[dict(op='set_time', item='d1.1', start='08:30', end='11:30')],
        )
        self.assertEqual(proposed.state, 'proposed')
        conf_v1 = ops.confirmation(jid, proposed.proposal_ref)
        self.assertEqual(conf_v1.confirmation.split('.')[3], '1')

        # Another client swaps the hotel to another branch in NEEDS (needs_version 1 -> 2).
        state.needs[('needs-ws4-a', 'journey-' + jid)] = (2, packed(_hotel_needs('前门分店酒店')))

        # Accepting with conf_v1 MUST fail with not_saved / stale!
        rejected = ops.accept(dict(
            client_action_id='app-ws4-stale-1', journey_id=jid,
            proposal_ref=proposed.proposal_ref, op_ids=None,
            confirmation=conf_v1.confirmation,
        ))
        self.assertEqual(rejected.state, 'not_saved')
        self.assertEqual(rejected.reason, 'stale')
        # Trip version must remain untouched (still v1).
        self.assertEqual(state.trips[(state.scope, 'trip-' + jid)][0], 1)

        # Re-signing confirmation binds needs_version=2 and then accept succeeds.
        conf_v2 = ops.confirmation(jid, proposed.proposal_ref)
        self.assertEqual(conf_v2.confirmation.split('.')[3], '2')
        accepted = ops.accept(dict(
            client_action_id='app-ws4-ok-2', journey_id=jid,
            proposal_ref=proposed.proposal_ref, op_ids=None,
            confirmation=conf_v2.confirmation,
        ))
        self.assertEqual(accepted.state, 'saved')
        self.assertEqual(accepted.trip['version'], 2)
        self.assertIsNone(accepted.needs_version)

    def test_accept_succeeds_when_needs_version_unchanged_or_needs_scope_absent(self):
        for needs_scope in ('needs-ws4-a', None):
            state = _State('trip-ws4-same')
            jid = 'j-' + 'b' * 32
            state.add_journey(
                jid, trip_doc=DOC_V4, needs_scope='needs-ws4-a',
                needs_fields=_hotel_needs('王府井分店酒店') if needs_scope else None,
                needs_version=3 if needs_scope else 0,
            )
            ops = JourneyOps(JourneyStore(_FakeRepo(state)), key=b'k' * 32, needs_scope=needs_scope)
            proposed = ops.propose(run_id='ws4', n=1, message_scope='m-ws4',
                                   ops=[dict(op='set_time', item='d1.1', start='08:30', end='11:30')])
            conf = ops.confirmation(jid, proposed.proposal_ref)
            accepted = ops.accept(dict(
                client_action_id='app-ws4-same-1', journey_id=jid,
                proposal_ref=proposed.proposal_ref, op_ids=None, confirmation=conf.confirmation,
            ))
            self.assertEqual(accepted.state, 'saved')
            self.assertEqual(accepted.trip['version'], 2)

    # ============================================================== 2. P11 / R09: end() idempotency & history
    def test_p11_r09_end_replay_never_harms_j2_and_history_is_readonly(self):
        state = _State('trip-ws4-hist')
        j1_id = 'j-' + '1' * 32
        j2_id = 'j-' + '2' * 32
        state.add_journey(j1_id, state='active', trip_doc=DOC_V4, needs_scope='needs-ws4-a',
                          needs_fields=_hotel_needs('历史酒店'), needs_version=2)
        ops = JourneyOps(JourneyStore(_FakeRepo(state)), key=b'k' * 32, needs_scope='needs-ws4-a')

        # Active J1 is NOT visible on read-only history endpoint.
        self.assertIsNone(ops.view_history(j1_id))

        # End J1.
        end_req = dict(client_action_id='app-end-j1', journey_id=j1_id)
        ended = ops.end(end_req)
        self.assertEqual(ended.state, 'saved')
        self.assertIsNone(ops.view()['journey'])
        self.assertEqual(ops.query('app-end-j1').state, 'saved')

        # Start J2 on the same account.
        state.add_journey(j2_id, state='active', trip_doc=None)
        self.assertEqual(ops.view()['journey']['journey_id'], j2_id)

        # Replay J1 end action (lost-receipt recovery) -> saved, J2 stays active!
        replayed = ops.end(end_req)
        self.assertEqual(replayed.state, 'saved')
        self.assertEqual(ops.view()['journey']['journey_id'], j2_id)

        # Read-only history query for J1 produces zero writes and preserves J1's trip + facts.
        writes_before = state.writes
        hist = ops.view_history(j1_id)
        self.assertEqual(state.writes, writes_before)
        self.assertIsNotNone(hist)
        self.assertEqual(hist['version'], 'journey.1')
        self.assertEqual(hist['journey']['journey_id'], j1_id)
        self.assertEqual(hist['journey']['state'], 'ended')
        self.assertEqual(hist['journey']['ended_reason'], 'user_ended')
        self.assertTrue(hist['journey']['read_only'])
        self.assertEqual(hist['proposals'], [])
        self.assertEqual(hist['trip']['trip_id'], 'trip-' + j1_id)
        self.assertEqual(len(hist['trip']['content']['items']), len(DOC_V4['items']))
        self.assertEqual(hist['facts']['needs_version'], 2)
        # Active J2 is untouched and hidden from history endpoint.
        self.assertIsNone(ops.view_history(j2_id))
        self.assertEqual(ops.view()['journey']['journey_id'], j2_id)

        # Invalid journey_id rejected with ValueError (mapped to 400).
        with self.assertRaises(ValueError):
            ops.view_history('../etc/passwd')

    # ============================================================== 3. P12: items[] zero-tombstone upgrade
    def test_p12_plan_e_incremental_upgrade_preserves_items_and_zero_tombstones(self):
        for label, source in (('structured.4', DOC_V4), ('structured.3', DOC_V3)):
            upgraded = upgrade_document_plan_e_compat(source)
            self.assertIn('items', upgraded, label)
            self.assertNotIn('stops', upgraded, label)
            report = verify_zero_tombstone_upgrade(source, upgraded)
            self.assertEqual(report['source_count'], len(source['items']))
            self.assertEqual(report['upgraded_count'], len(source['items']))
            self.assertEqual(report['new_tombstones'], 0)
            self.assertEqual(list(report['preserved_ids']), [i['id'] for i in source['items']])
            dead = autosave.tombstones(autosave.USER, autosave.items(source), autosave.items(upgraded))
            self.assertEqual(dead, [])
            # Byte-level verification also passes and stays valid under structured_v4.
            byte_report = verify_zero_tombstone_bytes(packed(source), packed(upgraded))
            self.assertEqual(byte_report['new_tombstones'], 0)
        # Structured.4 validator accepts the upgraded v4 document intact.
        structured_v4.validate_document(upgrade_document_plan_e_compat(DOC_V4))

    def test_p12_negative_renaming_items_to_stops_triggers_tombstones_and_fails_gate(self):
        """P12 red-team negative proof: renaming items[] -> stops[] produces N tombstones (8 on matched v4)
        and MUST fail both the zero-tombstone upgrade gate and structured_v4 validation."""
        renamed = copy.deepcopy(DOC_V4)
        renamed['stops'] = renamed.pop('items')
        dead = autosave.tombstones(autosave.USER, autosave.items(DOC_V4), autosave.items(renamed))
        self.assertEqual(len(dead), len(DOC_V4['items']))
        self.assertEqual(len(dead), 8)
        with self.assertRaisesRegex(ValueError, 'P12 violation.*stops'):
            verify_zero_tombstone_upgrade(DOC_V4, renamed)
        with self.assertRaisesRegex(ValueError, 'P12 violation.*stops'):
            upgrade_document_plan_e_compat(renamed)
        with self.assertRaises(Exception):
            structured_v4.validate_document(renamed)

        # Even changing a single item's id MUST fail the gate with 1 tombstone.
        rekeyed = copy.deepcopy(DOC_V4)
        rekeyed['items'][0]['id'] = 'item-renamed-1'
        self.assertEqual(len(autosave.tombstones(autosave.USER, autosave.items(DOC_V4), autosave.items(rekeyed))), 1)
        with self.assertRaisesRegex(ValueError, 'P12 violation.*tombstones'):
            verify_zero_tombstone_upgrade(DOC_V4, rekeyed)


if __name__ == '__main__':
    unittest.main()
