"""CJ_WORKER_ISOLATE_SCOPE_FAILURES at the HK worker loop: a failed scope is an alert, not an unavailable deployment."""
from cj_api.worker_concurrency import ScopeFailure
from deploy.hk import entrypoint


def test_scope_failure_returns_the_other_outcomes_and_alerts(capsys):
    def run_once(*args, **kwargs):
        raise ScopeFailure(RuntimeError('private detail'), ['outcome-a'])
    assert entrypoint._run_once_isolating(run_once, 'db') == ['outcome-a']
    err = capsys.readouterr().err
    assert err == 'ALERT scope_failure error_type=RuntimeError\n'
    assert 'private detail' not in err


def test_anything_else_still_propagates():
    def run_once(*args, **kwargs):
        raise ValueError('composition')
    try:
        entrypoint._run_once_isolating(run_once, 'db')
    except ValueError:
        return
    raise AssertionError('non-scope failures must still reach the worker loop')
