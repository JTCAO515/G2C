"""#2422: which items a plan-now keeps, and which current-Trip references it may rejoin."""
import json
from types import SimpleNamespace

import pytest

from cj_agent.draft import DraftRejected
from cj_draft.rich_replan import kept, replan_evidence, replan_view


def ref(name):
    return dict(provider='amap', kind='place', reference=name, sha256='0' * 64)


def item(item_id, *, category='unknown', fixed=False, source=None, name=None):
    return dict(id=item_id, source_category=category, fixed=dict(state='known', value=fixed),
                place=dict(source=source, name_en_source=name), tip=None)


def document(*items, legs=(), lodging=()):
    return dict(items=list(items), legs=[dict(source=source) for source in legs],
                lodging=dict(recommendations=[dict(place=dict(source=source, name_en_source=None))
                                              for source in lodging]))


def structured3():
    content = json.dumps(dict(content_version='structured.3', items=[
        dict(id='own', source_category='user_provided', fixed=dict(state='known', value=True))])).encode()
    return SimpleNamespace(trip=SimpleNamespace(content=content), needs_source=b'{}')


def test_kept_is_the_travelers_own_item_only():
    assert kept(item('a', category='user_provided'))
    assert kept(item('b', fixed=True))
    assert not kept(item('c'))
    assert not kept(dict(item('d'), fixed=dict(state='unknown')))


def test_replan_view_keeps_only_own_items_and_leaves_the_current_trip_unchanged():
    current = dict(title='t', calendar={}, items=[item('own', category='user_provided'), item('lio')])
    view = replan_view(current)
    assert [entry['id'] for entry in view['items']] == ['own'] and view['title'] == 't'
    assert [entry['id'] for entry in current['items']] == ['own', 'lio']


def test_structured3_current_trip_rejoins_nothing_and_admits_current_run_references():
    run = [ref('new-place'), ref('new-route')]
    plan = document(item('own', category='user_provided'), item('new', source=ref('new-place')),
                    legs=[ref('new-route')])
    assert replan_evidence(structured3(), plan, run, message=None) == ([], [], ())


@pytest.mark.parametrize('plan, reason', [
    (document(item('own', category='user_provided', source=ref('old-place'))), 'replanned item'),
    (document(item('new', name=ref('old-name'))), 'replanned item'),
    (document(item('new'), legs=[ref('old-route')]), 'replanned route or lodging'),
    (document(item('new'), lodging=[ref('old-hotel')]), 'replanned route or lodging'),
])
def test_structured3_current_trip_refuses_any_reference_outside_the_current_run(plan, reason):
    with pytest.raises(DraftRejected, match=reason):
        replan_evidence(structured3(), plan, [ref('new-place')], message=None)
