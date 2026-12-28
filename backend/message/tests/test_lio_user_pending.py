"""#2196 + Codex S05 CJ_LIO_USER_MAX_PENDING: one traveler cannot queue more than N unanswered Lio messages,
enforced ATOMICALLY inside the account row-lock (`tx.lock_scope()`) transaction."""
import json
from contextlib import contextmanager
import threading
from types import SimpleNamespace

import pytest

from cj_message import auth_boundary, demo_dialogue
from cj_message.auth_boundary import UserBusy, user_pending_limit


class _FakeCursor:
    def __init__(self, repo, tx):
        self._repo = repo
        self._tx = tx
        self._result = None

    def execute(self, sql, params=None):
        low = ' '.join(sql.lower().split())
        if 'from cj_message_delivery' in low:
            assert self._tx._locked, 'Codex S05: pending cap SQL MUST run after tx.lock_scope()'
            mid = params[0]
            self._repo.events.append(('pending_and_known', mid))
            self._repo.queries.append(mid)
            self._result = (self._repo.pending, mid in self._repo.known)
            return self
        raise AssertionError(f'unexpected SQL: {sql}')

    def fetchone(self):
        return self._result


class Repo:
    def __init__(self, pending, known_ids=()):
        self.pending, self.known, self.queries = pending, set(known_ids), []
        self.events = []
        self.scope_lock = threading.Lock()

    @contextmanager
    def transaction(self):
        repo = self

        class Tx:
            scope = 'local:test:u1'

            def __init__(self):
                self._locked = False
                self.cur = _FakeCursor(repo, self)

            def lock_scope(self):
                repo.scope_lock.acquire()
                self._locked = True
                repo.events.append('lock_scope')

            def find(self, mid):
                repo.events.append(('find', mid))
                return None

            def pending_and_known(self, mid):
                assert self._locked, 'Codex S05: pending_and_known MUST run after tx.lock_scope()'
                repo.events.append(('pending_and_known', mid))
                repo.queries.append(mid)
                return repo.pending, mid in repo.known

        tx = Tx()
        try:
            yield tx
        finally:
            if tx._locked:
                repo.scope_lock.release()


def boundary_with(repo):
    boundary = auth_boundary.Boundary.__new__(auth_boundary.Boundary)
    boundary._service = lambda token: SimpleNamespace(repository=repo)
    return boundary


def raw(mid):
    return json.dumps(dict(version='LIO-message.1', message_id=mid, text='hi', locale='en')).encode()


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    monkeypatch.delenv('CJ_LIO_USER_MAX_PENDING', raising=False)


def _wire_atomic_receive(monkeypatch):
    """Run real demo_dialogue.receive_lio + _receive up through tx.lock_scope() + prepare_scope, stubbing only downstream chat open."""
    accepted = []

    def stub_receive(service, command, *, prepare_scope=None):
        with service.repository.transaction() as tx:
            tx.lock_scope()
            if prepare_scope is not None:
                prepare_scope(tx.cur, tx.scope)
            stored = tx.find(command.id)
            if stored is not None:
                return stored
            service.repository.pending += 1
            service.repository.known.add(command.id)
            accepted.append(command.id)
            return 'receipt'

    monkeypatch.setattr(demo_dialogue, '_receive', stub_receive)
    return accepted


def test_default_no_limit_and_no_extra_query(monkeypatch):
    accepted = _wire_atomic_receive(monkeypatch)
    repo = Repo(pending=99)
    assert boundary_with(repo).receive_lio('tok', raw('m1'), prepare_scope=None, version=demo_dialogue.LIO_VERSION) == 'receipt'
    assert repo.queries == [] and accepted == ['m1']


def test_below_the_limit_is_accepted_under_scope_lock(monkeypatch):
    accepted = _wire_atomic_receive(monkeypatch)
    monkeypatch.setenv('CJ_LIO_USER_MAX_PENDING', '3')
    repo = Repo(pending=2)
    assert boundary_with(repo).receive_lio('tok', raw('m3'), prepare_scope=None, version=demo_dialogue.LIO_VERSION) == 'receipt'
    assert repo.queries == ['m3']
    assert repo.events[:3] == ['lock_scope', ('pending_and_known', 'm3'), ('find', 'm3')]
    assert accepted == ['m3']


def test_at_the_limit_a_new_message_is_refused_inside_real_receive_under_lock(monkeypatch):
    """Exercise REAL unmodified demo_dialogue._receive directly to verify lock_scope precedes pending_and_known."""
    monkeypatch.setenv('CJ_LIO_USER_MAX_PENDING', '3')
    repo = Repo(pending=3)
    with pytest.raises(UserBusy):
        boundary_with(repo).receive_lio('tok', raw('m4'), prepare_scope=None, version=demo_dialogue.LIO_VERSION)
    assert repo.events == ['lock_scope', ('pending_and_known', 'm4')]


def test_concurrent_sends_cannot_race_past_pending_limit(monkeypatch):
    """Codex S05: two concurrent sends at pending=limit-1 serialize under tx.lock_scope(); exactly one succeeds."""
    accepted = _wire_atomic_receive(monkeypatch)
    monkeypatch.setenv('CJ_LIO_USER_MAX_PENDING', '2')
    repo = Repo(pending=1)
    boundary = boundary_with(repo)
    barrier = threading.Barrier(2)
    outcomes = []
    lock = threading.Lock()

    def worker(mid):
        barrier.wait()
        try:
            res = boundary.receive_lio('tok', raw(mid), prepare_scope=None, version=demo_dialogue.LIO_VERSION)
            with lock:
                outcomes.append(('ok', res))
        except UserBusy:
            with lock:
                outcomes.append(('busy', mid))

    threads = [threading.Thread(target=worker, args=(f'm-race-{i}',)) for i in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert sorted(kind for kind, _ in outcomes) == ['busy', 'ok']
    assert len(accepted) == 1 and repo.pending == 2


def test_a_replay_of_an_accepted_original_is_never_refused(monkeypatch):
    accepted = _wire_atomic_receive(monkeypatch)
    monkeypatch.setenv('CJ_LIO_USER_MAX_PENDING', '1')
    assert boundary_with(Repo(pending=5, known_ids={'m1'})).receive_lio(
        'tok', raw('m1'), prepare_scope=None, version=demo_dialogue.LIO_VERSION
    ) == 'receipt'
    assert accepted == ['m1']


def test_unparsable_body_is_left_to_the_original_validation(monkeypatch):
    monkeypatch.setenv('CJ_LIO_USER_MAX_PENDING', '5')
    from cj_message.domain import InvalidInput
    with pytest.raises(InvalidInput):
        boundary_with(Repo(pending=0)).receive_lio('tok', b'not json', prepare_scope=None, version=demo_dialogue.LIO_VERSION)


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


def test_a_refused_message_is_absent_on_reconcile_and_accepted_once_later(monkeypatch):
    """#2196 contract: the 503 'busy' send wrote nothing, so the App's reconcile finds no original; the same
    message_id is accepted once there is room."""
    accepted = _wire_atomic_receive(monkeypatch)
    monkeypatch.setenv('CJ_LIO_USER_MAX_PENDING', '1')
    repo = Repo(pending=1)
    boundary = boundary_with(repo)
    with pytest.raises(UserBusy):
        boundary.receive_lio('tok', raw('later'), prepare_scope=None, version=demo_dialogue.LIO_VERSION)
    assert accepted == []                                   # nothing reached the original write path
    with repo.transaction() as tx:
        tx.lock_scope()
        assert tx.pending_and_known('later') == (1, False)  # reconcile: the original does not exist
    repo.pending = 0                                        # the earlier answer arrived
    assert boundary.receive_lio('tok', raw('later'), prepare_scope=None, version=demo_dialogue.LIO_VERSION) == 'receipt'
    assert accepted == ['later']
