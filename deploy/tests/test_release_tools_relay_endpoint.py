"""The release relay forwards only the GitHub reads the release checks make (S23, 12-12).

verify_release_ci (_runner_misses, #1445) reads actions/runs/<id>/attempts/<n>/jobs once the source's main ci.yml run
was re-run. The relay refused that path, so a source whose CI had a re-run could not be transported. Only that one
path shape is added: digits only, anchored, nothing else under a run."""
import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
TOOL = ROOT / 'deploy' / 'release-tools' / 's54-release-relay.py'
BASE = 'https://api.github.com/repos/JTCAO515/G2C/'


@pytest.fixture(scope='module')
def relay():
    spec = importlib.util.spec_from_file_location('s54_release_relay', TOOL)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize('path', [
    'actions/runs?head_sha=' + 'a' * 40,
    'actions/runs/48624645962',
    'actions/runs/48624645962/jobs',
    'actions/runs/48624645962/attempts/1/jobs',
    'actions/runs/48624645962/attempts/12/jobs?per_page=100&page=2',
    'commits/' + 'a' * 40 + '/check-runs?filter=all',
])
def test_the_release_checks_reads_pass(relay, path):
    assert relay.endpoint(BASE + path) == 'repos/JTCAO515/G2C/' + path


@pytest.mark.parametrize('path', [
    'actions/runs/48624645962/attempts/1',
    'actions/runs/48624645962/attempts/1/logs',
    'actions/runs/48624645962/attempts/x/jobs',
    'actions/runs/48624645962/attempts//jobs',
    'actions/runs/48624645962/attempts/1/jobs/2',
    'actions/runs/48624645962/attempts/1/jobs/',
    'actions/runs/attempts/1/jobs',
    'actions/runs/48624645962/rerun',
    'actions/runs/48624645962/logs',
    'actions/jobs/149443072621/logs',
])
def test_near_paths_are_refused(relay, path):
    with pytest.raises(AssertionError):
        relay.endpoint(BASE + path)


def test_other_hosts_and_repositories_are_refused(relay):
    for url in ('https://api.github.com/repos/other/G2C/actions/runs/1/attempts/1/jobs',
                'http://api.github.com/repos/JTCAO515/G2C/actions/runs/1/attempts/1/jobs',
                'https://example.com/repos/JTCAO515/G2C/actions/runs/1/attempts/1/jobs'):
        with pytest.raises(AssertionError):
            relay.endpoint(url)
