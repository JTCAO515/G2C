"""First native4 saved-trip fixture only. No external network or shared DB."""

from contextlib import ExitStack
from copy import copy
from unittest.mock import patch
from cj_trip import stop_store
import json, socket, time
from hashlib import sha256
from cj_trip.stop_store import selected_review
from cj_trip.domain import packed, Denied, Conflict
from cj_trip.operation import OperationWithheld
from fastapi.testclient import TestClient
import lio_pipeline_models_pg as pipeline
import lio_exploration_flow_pg as native
from cj_api.local_app import ISSUER, scope_for
from cj_trip.rich_undo_sources import ApiRichUndoSources
from cj_memory.api_scope_hold import ApiMemoryScopeHolder
from cj_api.lio_trip_routes import LioTripBoundary
from cj_api.local_account_admission_v2 import account_checker_for
from cj_trip.planning_context import current_in_tx
from cj_trip.needs_lineage import current_origin
from cj_message.lio_plan_needs import lio_needs_id
from cj_message.needs_binding import needs_scope_for


def check(api, headers, cid, kw):
    database = kw['database']
    owner = scope_for(ISSUER, native.SUBJECT)
    checker = account_checker_for(kw['auth_dir'], database, selected_subjects=kw['lio_exploration_subjects'])
    boundary = LioTripBoundary(
        database,
        checker,
        kw['confirmation_signer'],
        calendar=True,
        rich_undo_sources=kw['lio_rich_undo_sources'],
    )
    token = headers['Authorization'].removeprefix('Bearer ')
    repo, _, _ = boundary._bind(token)
    ns, nid = needs_scope_for(owner), lio_needs_id(owner, cid)
    with repo.transaction() as cur:
        cur.execute("SELECT current_user")
        assert cur.fetchone() == ('cj_m1_runtime',)
        ctx = current_in_tx(cur, repo, ns, nid)
        origin = current_origin(cur, repo, ctx.trip)
    d = json.loads(ctx.trip.content)
    item = next(i for i in d['items'] if i['kind'] == 'sight')
    req = dict(
        version='TRIP-stop-replace.1',
        request_id='test-1723',
        conversation_id=cid,
        trip_id=ctx.trip.trip_id,
        expected_version=ctx.trip.version,
        original_hash=sha256(ctx.trip.content).hexdigest(),
        item_id=item['id'],
        replacement=dict(state='unconfirmed', text='合成换站'),
    )
    expiry = int(time.time()) + 300

    def count():
        with database.connect(owner) as db:
            return db.execute(
                'SELECT (SELECT count(*) FROM cj_trip_proposal),(SELECT count(*) FROM cj_trip_receipt),'
                '(SELECT count(*) FROM cj_trip_needs_action),(SELECT count(*) FROM cj_trip_commit_time),'
                '(SELECT count(*) FROM cj_trip_needs_basis),(SELECT count(*) FROM cj_trip_needs_edit)'
            ).fetchone()

    baseline = count()
    pending = selected_review(repo, packed(req), expiry)

    def read(bearer, original, lifetime, client=boundary):
        return client.with_operation(bearer, lambda context: context.preview_stop(packed(original), lifetime))

    assert read(token, req, expiry) == pending.review
    candidate = json.loads(pending.review)['content']
    print('PASS signed native4 dated trip with current profile and Memory/NEEDS leases')
    slot = d['items'].index(item)
    new = candidate['items'][slot]
    assert (
        new['id'] != item['id']
        and new['place']['state'] == 'unconfirmed'
        and new['place']['coordinate'] is None
    )
    assert new['schedule'] == item['schedule'] and new['kind'] == item['kind']
    assert all(
        c['state'] == 'unknown' and c['reason'] == 'changed_after_check' for c in candidate['date_checks']
    )
    original = json.loads(ctx.proposed)
    ix = next(n for n, r in enumerate(original['fixed_items']) if r['item_id'] == item['id'])
    original['fixed_items'][ix].update(item_id=new['id'], description='合成换站')
    assert packed(original) == pending.proposed
    print('PASS same schedule, precise NEEDS mapping, original participants retained, dates invalidated')

    def refused(task):
        try:
            task()
        except (Denied, Conflict, OperationWithheld):
            return
        raise AssertionError('expected refusal')

    refused(
        lambda: selected_review(repo, packed(dict(req, conversation_id='lio-dialogue-' + '0' * 32)), expiry)
    )
    refused(lambda: selected_review(repo, packed(dict(req, original_hash='0' * 64)), expiry))
    refused(
        lambda: selected_review(
            repo,
            packed(
                dict(
                    req,
                    replacement=dict(
                        state='matched', amap_id=item['place']['amap_id'], source=item['place']['source']
                    ),
                )
            ),
            expiry,
        )
    )
    refused(lambda: selected_review(repo, packed(req), 1))
    other = native.dev_auth.token(kw['auth_dir'], native.OUTSIDE, 60)
    refused(lambda: read(other, req, expiry))
    refused(lambda: repo.publish(pending.detail.proposal))

    # The protected preview never provides a legacy tc1 write entrance.
    def revoke(context):
        review = context.preview_stop(packed(req), expiry)
        boundary.rich_undo_sources = None
        return review

    try:
        refused(lambda: boundary.with_operation(token, revoke))
    finally:
        boundary.rich_undo_sources = kw['lio_rich_undo_sources']
    print("PASS preview withheld on final authority change, generic publication denied")
    # Interleave drift of the *inner* binding with the genuine calculation.
    extra = boundary.rich_undo_sources
    real_candidate = stop_store._candidate
    for attr, binding in (('database', database), ('memory_holder', extra.memory_holder)):
        for replacement in (None, copy(binding)):
            hits = []
            with ExitStack() as stack:

                def lose_during_candidate(*args):
                    result = real_candidate(*args)
                    hits.append('candidate')
                    stack.enter_context(patch.object(extra, attr, replacement))
                    return result

                stack.enter_context(patch.object(stop_store, '_candidate', lose_during_candidate))
                refused(lambda: read(token, req, expiry))

            with ExitStack() as stack:

                def lose_after_projection(context):
                    result = context.preview_stop(packed(req), expiry)
                    assert result == pending.review
                    hits.append('projection')
                    stack.enter_context(patch.object(extra, attr, replacement))
                    return result

                refused(lambda: boundary.with_operation(token, lose_after_projection))
            assert hits == ['candidate', 'projection']
    print('PASS no private output after inner database/holder replacement or removal during hold or return')

    print('PASS wrong conversation, original hash, unauthorized selection, stale and foreign identity refused')
    reopened = LioTripBoundary(
        database,
        checker,
        kw['confirmation_signer'],
        calendar=True,
        rich_undo_sources=kw['lio_rich_undo_sources'],
    )
    assert read(token, req, expiry, reopened) == pending.review
    with repo.transaction() as cur:
        assert current_in_tx(cur, repo, ns, nid) == ctx and current_origin(cur, repo, ctx.trip) == origin
    assert count() == baseline
    for endpoint in ('/v1/trip-stop-replacements', '/v1/trip-stop-decisions'):
        assert api.post(endpoint, headers=headers, content=packed(req)).status_code == 404
    print('PASS reopen, pointer, history and row counts unchanged, no registered write routes')


class Captured(Exception):
    pass


def main():
    kwargs = {}
    factory = native.create_local_app
    get = TestClient.get
    connect = socket.socket.connect

    def isolated(sock, address):
        if sock.family != socket.AF_UNIX:
            raise AssertionError('external network prohibited')
        return connect(sock, address)

    def create(**kw):
        database = kw['database']
        config = kw['lio_profile_epoch_reader'].collection
        kw['lio_rich_undo_sources'] = ApiRichUndoSources(database, ApiMemoryScopeHolder(database, config))
        kwargs.update(kw)
        return factory(**kw)

    def read(client, url, **options):
        response = get(client, url, **options)
        if url == '/v4/lio/timeline' and response.status_code == 200:
            data = response.json()
            if data['messages'] and data['messages'][-1]['message_id'] == 'flow4-zh-0-plan':
                assert data['messages'][-1]['trip'] is not None
                check(client, options['headers'], data['conversation_id'], kwargs)
                raise Captured
        return response

    with (
        patch.object(native, 'create_local_app', create),
        patch.object(TestClient, 'get', read),
        patch.object(socket.socket, 'connect', isolated),
    ):
        try:
            pipeline.main(production=True, cases=(0,), followups=False)
        except Captured:
            return
        raise AssertionError('fixture did not provide a saved Trip')


if __name__ == '__main__':
    main()
