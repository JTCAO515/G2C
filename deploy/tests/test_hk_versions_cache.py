"""CJ_CACHE_MIGRATION_VERSIONS: the release gate stops re-hashing every migration file on each call."""
import json

import pytest

import migrate
from deploy.hk import checkpoint


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    checkpoint._VERSIONS.clear()
    yield
    checkpoint._VERSIONS.clear()


def count_loads(monkeypatch):
    calls=[]
    real=migrate.load
    def load():
        calls.append(1);return real()
    monkeypatch.setattr(migrate,'load',load)
    return calls


def test_default_off_loads_every_time(monkeypatch):
    monkeypatch.delenv('CJ_CACHE_MIGRATION_VERSIONS',raising=False)
    calls=count_loads(monkeypatch)
    assert checkpoint.versions()==checkpoint.versions()
    assert len(calls)==2


@pytest.mark.parametrize('value',['0','','yes'])
def test_only_one_turns_it_on(monkeypatch,value):
    monkeypatch.setenv('CJ_CACHE_MIGRATION_VERSIONS',value)
    calls=count_loads(monkeypatch)
    checkpoint.versions();checkpoint.versions()
    assert len(calls)==2


def test_on_verifies_once_and_returns_equal_independent_lists(monkeypatch):
    monkeypatch.setenv('CJ_CACHE_MIGRATION_VERSIONS','1')
    expected=[item['version'] for item in migrate.load()]
    calls=count_loads(monkeypatch)
    first=checkpoint.versions()
    first.append('mutated')
    assert checkpoint.versions()==expected
    assert len(calls)==1


def test_on_reloads_when_the_manifest_changes(monkeypatch,tmp_path):
    monkeypatch.setenv('CJ_CACHE_MIGRATION_VERSIONS','1')
    manifest=tmp_path/'manifest.json'
    manifest.write_text(json.dumps({}))
    monkeypatch.setattr(migrate,'MANIFEST',manifest)
    answers=iter([[dict(version=1)],[dict(version=1),dict(version=2)]])
    monkeypatch.setattr(migrate,'load',lambda:next(answers))
    assert checkpoint.versions()==[1]
    assert checkpoint.versions()==[1]
    manifest.write_text(json.dumps({'changed':True}))
    assert checkpoint.versions()==[1,2]


def test_on_does_not_hide_a_migration_that_fails_verification(monkeypatch):
    monkeypatch.setenv('CJ_CACHE_MIGRATION_VERSIONS','1')
    def broken():raise SystemExit('sha256 mismatch')
    monkeypatch.setattr(migrate,'load',broken)
    with pytest.raises(SystemExit):checkpoint.versions()
