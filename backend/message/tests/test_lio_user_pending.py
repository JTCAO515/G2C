"""#2196 CJ_LIO_USER_MAX_PENDING: one traveler cannot queue more than N unanswered Lio messages (default: no limit)."""
import json
import os
from contextlib import contextmanager
from types import SimpleNamespace
from unittest import mock

import pytest

from cj_message import auth_boundary
from cj_message.auth_boundary import UserBusy, user_pending_limit


class Repo:
    def __init__(self, pending, known_ids=()):
        self.pending, self.known, self.queries = pending, set(known_ids), []

    @contextmanager
    def transaction(self):
        repo = self

        class Tx:
            def pending_and_known(self, mid):
                repo.queries.append(mid)
                return repo.pending, mid in repo.known
        yield Tx()


def boundary_with(repo):
    boundary = auth_boundary.Boundary.__new__(auth_boundary.Boundary)
    boundary._service = lambda token: SimpleNamespace(repository=repo)
    return boundary


def raw(mid):
    return json.dumps(dict(version='LIO-message.1', message_id=mid, text='hi', locale='en')).encode()


@pytest.fixture(autouse=True)
def accepted(monkeypatch):
    calls = []
    import cj_message.demo_dialogue as demo
    monkeypatch.setattr(demo, 'receive_lio', lambda service, raw, **kw: calls.append(raw) or 'receipt')
    monkeypatch.delenv('CJ_LIO_USER_MAX_PENDING', raising=False)
    return calls


def test_default_no_limit_and_no_extra_query(accepted):
    repo = Repo(pending=99)
    assert boundary_with(repo).receive_lio('tok', raw('m1'), prepare_scope=None, version='v') == 'receipt'
    assert repo.queries == [] and len(accepted) == 1


def test_below_the_limit_is_accepted(monkeypatch, accepted):
    monkeypatch.setenv('CJ_LIO_USER_MAX_PENDING', '3')
    repo = Repo(pending=2)
    assert boundary_with(repo).receive_lio('tok', raw('m3'), prepare_scope=None, version='v') == 'receipt'
    assert repo.queries == ['m3']


def test_at_the_limit_a_new_message_is_refused_before_anything_is_written(monkeypatch, accepted):
    monkeypatch.setenv('CJ_LIO_USER_MAX_PENDING', '3')
    with pytest.raises(UserBusy):
        boundary_with(Repo(pending=3)).receive_lio('tok', raw('m4'), prepare_scope=None, version='v')
    assert accepted == []


def test_a_replay_of_an_accepted_original_is_never_refused(monkeypatch, accepted):
    monkeypatch.setenv('CJ_LIO_USER_MAX_PENDING', '1')
    assert boundary_with(Repo(pending=5, known_ids={'m1'})).receive_lio('tok', raw('m1'), prepare_scope=None, version='v') == 'receipt'


def test_unparsable_body_is_left_to_the_original_validation(monkeypatch, accepted):
    monkeypatch.setenv('CJ_LIO_USER_MAX_PENDING', '5')
    boundary_with(Repo(pending=0)).receive_lio('tok', b'not json', prepare_scope=None, version='v')
    assert accepted == [b'not json']


@pytest.mark.parametrize('value', ['0', '21', 'x', '', '05'])
def test_limit_bounds(monkeypatch, value):
    monkeypatch.setenv('CJ_LIO_USER_MAX_PENDING', value)
    with pytest.raises(ValueError):
        user_pending_limit()


def test_busy_user_response_contract():
    from cj_api.lio_dialogue_routes import _busy_user
    response = _busy_user()
    assert response.status_code == 503
    assert json.loads(response.body) == {'failure': 'busy', 'retry_after': 5, 'busy': 'user'}
    assert response.headers['retry-after'] == '5' and response.headers['x-g2c-busy'] == 'user'


def test_a_refused_message_is_absent_on_reconcile_and_accepted_once_later(monkeypatch, accepted):
    """#2196 contract: the 503 'busy' send wrote nothing, so the App's reconcile finds no original; the same
    message_id is accepted once there is room."""
    monkeypatch.setenv('CJ_LIO_USER_MAX_PENDING', '1')
    repo = Repo(pending=1)
    boundary = boundary_with(repo)
    with pytest.raises(UserBusy):
        boundary.receive_lio('tok', raw('later'), prepare_scope=None, version='v')
    assert accepted == []                                   # nothing reached the original write path
    with repo.transaction() as tx:
        assert tx.pending_and_known('later') == (1, False)  # reconcile: the original does not exist
    repo.pending = 0                                        # the earlier answer arrived
    assert boundary.receive_lio('tok', raw('later'), prepare_scope=None, version='v') == 'receipt'
    assert accepted == [raw('later')]
