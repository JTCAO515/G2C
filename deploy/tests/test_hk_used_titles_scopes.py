"""#2519: the Hong Kong API mounts the M-3 titles reader (rich.memory.used) with the scopes of the accounts on both rosters
it collects memories for (demo and typed memory). Built without them (as before), it read no title for anyone."""
from contextlib import nullcontext
import json
from types import SimpleNamespace

from fastapi import FastAPI

from cj_api.local_app import ISSUER, scope_for
from deploy.hk import configuration


def mounted_scopes(tmp_path, monkeypatch, *, demo, typed_profiles):
    from cj_memory.typed_local import TypedConfiguration
    from cj_memory.epoch_projection import CurrentScopeEpochReader
    from cj_memory import typed_api
    from cj_api import local_lio_memory
    from cj_trip import local_needs_app, local_manual_app, local_structured_read, local_reminder_read
    from deploy.hk import demo_login
    profile = dict(subjects=['self'], extents=['long_term'], context_ids=[], slots={
        'travel.pace': dict(kind='preference', collection_allowed=True, semantic_resolved=True)})
    typed = TypedConfiguration.from_bytes(json.dumps(dict(version='local-memory-typed.1',
        collection=dict(version='local-memory-policy.1', expires_at='2099-12-31T00:00:00Z',
                        profiles={who: profile for who in typed_profiles}),
        travel_contexts={who: [] for who in typed_profiles})).encode()) if typed_profiles else None
    connection = SimpleNamespace(execute=lambda *args: SimpleNamespace(fetchone=lambda: None))   # no earlier memory
    database = SimpleNamespace(connect=lambda scope: nullcontext(connection), travel_profile=lambda scope: True)
    subjects = frozenset(demo)
    runtime = configuration.Runtime(tmp_path, object(), tmp_path / 'unused-context', [], typed_memory=typed,
        subjects=subjects | frozenset(typed_profiles), typed_message_subjects=subjects, demo_subjects=subjects)
    monkeypatch.setattr(runtime, 'database', lambda: database)
    monkeypatch.setattr(configuration, 'decoded', lambda name, *, length: b'x' * length)
    monkeypatch.setenv('CJ_LOCAL_NEEDS_PROFILE', 'manual-v1')
    monkeypatch.setattr(configuration, 'assembly_cleanup', lambda db: None)
    monkeypatch.setattr(configuration, 'register_assembly_erasure', lambda *args: None)
    for module, name in ((typed_api, 'register_typed_routes'), (local_needs_app, 'register_local_needs_routes'),
                         (local_manual_app, 'register_local_manual_routes'),
                         (local_structured_read, 'register_local_structured_read_routes'), (demo_login, 'register_demo_login'),
                         (local_reminder_read, 'register_local_reminder_routes')):
        monkeypatch.setattr(module, name, lambda *args, **kwargs: None)
    monkeypatch.setattr(CurrentScopeEpochReader, 'for_api', lambda db, policy: None)
    built = []
    def candidates(db, boundary, roster, policy, **kwargs):
        built.append((roster, kwargs))
        return SimpleNamespace(collection=SimpleNamespace(), current=None, messages_with_candidates=None)
    monkeypatch.setattr(local_lio_memory, 'lio_candidates', candidates)
    supplied = {}
    def create(**kwargs):
        supplied.update(kwargs)
        return FastAPI()
    monkeypatch.setattr(configuration, 'create_local_app', create)
    runtime.app()
    factory = supplied['lio_memory_factory']
    if factory is None:
        return None
    factory(object())
    (roster, kwargs), = built
    assert roster == subjects and set(kwargs) == {'scopes'}   # never a single bound scope in the API
    return kwargs['scopes']


A, B, C = ('m4-synthetic-demo-%012d' % n for n in (1, 2, 3))


def test_the_api_reader_admits_the_scopes_of_the_demo_roster_only(tmp_path, monkeypatch):
    # Every demo account has a typed memory profile (pilot_write_configuration refuses one without); a typed profile that
    # is not on the demo roster gets no title reads.
    scopes = mounted_scopes(tmp_path, monkeypatch, demo={A, B}, typed_profiles={A, B, C})
    assert scopes == frozenset({scope_for(ISSUER, A), scope_for(ISSUER, B)})


def test_no_demo_roster_mounts_no_reader(tmp_path, monkeypatch):
    assert mounted_scopes(tmp_path, monkeypatch, demo=set(), typed_profiles=set()) is None
