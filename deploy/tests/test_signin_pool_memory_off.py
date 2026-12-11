"""#3019: CJ_SIGNIN_POOL_MEMORY_OFF is a common.env switch (both roles), registered the #2466 way, default off.

Start-up (Runtime.load, api and worker) refuses a value other than off/on and, with on, a pool roster that is absent or
malformed; `[]` is no pool account. Off, the roster is not read, so a broken roster changes nothing (as before). A
roster that holds pool subjects passes both loaders with the switch on: the roster and the memory policies are untouched.
"""
import base64
from datetime import datetime, timezone
import json
import os

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
import pytest

from cj_api import signin_pool_memory
from cj_api.local_app import ISSUER, scope_for
from cj_usage.authorization_budget import DEADLINE
from deploy.hk import configuration, plugin_roster
from deploy.hk.demo_login import SHORT_CODE_SUBJECTS
from deploy.tests.test_signin_pool_roster import HOST, NEW, env_of, files

NAME = 'CJ_SIGNIN_POOL_MEMORY_OFF'


def test_registered_as_a_common_env_name_that_no_loader_refuses():
    assert configuration.SIGNIN_POOL_MEMORY_OFF == NAME == signin_pool_memory.SWITCH
    assert signin_pool_memory.ROSTER == configuration.SIGNIN_POOL_SUBJECTS
    assert NAME in configuration.COMMON_ENV_NAMES
    refused = (configuration.LIO_SWITCHES | configuration.MODEL_SUPPLIER_KEYS | configuration.FORMAL_SIGNIN_API
               | configuration.FORMAL_SIGNIN_WORKER | configuration.SIGNIN_ADMIN_WORKER | configuration.ASSEMBLY_CLEANUP
               | configuration.PERF_SWITCHES_API | configuration.PERF_SWITCHES_WORKER)
    assert NAME not in refused
    assert all(NAME not in names for files_ in configuration.SECRET_FILES.values() for names in files_.values())


def test_the_runtime_parser_matches_the_plugin_roster_rules():
    assert signin_pool_memory.POOL_SUBJECT.pattern == plugin_roster.POOL_SUBJECT.pattern
    assert signin_pool_memory.MAX_POOL_SUBJECTS == plugin_roster.MAX_POOL_SUBJECTS == configuration.MAX_DEMO_SUBJECTS
    for raw in ('[]', json.dumps(NEW)):
        assert signin_pool_memory.roster_subjects(raw) == plugin_roster.pool_subjects(raw)


@pytest.fixture
def started(monkeypatch, tmp_path):
    """Runtime.load for `role` over the files s-signin-pool-roster.py `add` wrote (pool roster = NEW, both memory
    policies holding them), with the start-up gates that need a clock, keys or a database replaced by fixtures."""
    monkeypatch.setattr(configuration, 'authorization', lambda: None)

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2026, 11, 20, tzinfo=timezone.utc)
    monkeypatch.setattr(configuration, 'datetime', Clock)
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    private = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
    public = key.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
    context = dict(version='CJ-LOCAL-RUN@2', history=[], current=dict(meter=dict(
        unit='provider_call', budget=20, period_start=1, period_end=int(DEADLINE.timestamp()), max_steps=8, max_tools=1,
        max_output=5000, max_seconds=120), output_limits=dict(model=2000, tool=2000, memory=1000)))

    def descriptor(*args):
        path = tmp_path / ('unlinked-signing-%d' % len(list(tmp_path.iterdir())))
        fd = os.open(path, os.O_RDWR | os.O_CREAT | os.O_EXCL, 0o600)
        path.unlink()
        return fd
    monkeypatch.setattr(configuration.os, 'memfd_create', descriptor, raising=False)
    written = HOST['add'](files(), NEW)
    for name in (NAME, configuration.SIGNIN_POOL_SUBJECTS):
        monkeypatch.delenv(name, raising=False)

    def load(role, **common):
        values = {**env_of(written['common']), **env_of(written[role]),
                  'CJ_BETA_SIGNING_PUBLIC_B64': base64.b64encode(public).decode(),
                  'CJ_BETA_RUN_CONTEXT_JSON': json.dumps(context), 'CJ_SUPABASE_CA_FILE': 'synthetic-not-opened'}
        if role == 'worker':
            values['CJ_BETA_SIGNING_PRIVATE_B64'] = base64.b64encode(private).decode()
        values.update(common)
        with monkeypatch.context() as scoped:
            for name in (NAME, configuration.SIGNIN_POOL_SUBJECTS, configuration.TYPED_POLICY,
                         configuration.TYPED_POLICY_GZIP, configuration.MEMORY_RUN_POLICY,
                         configuration.MEMORY_RUN_POLICY_GZIP, configuration.TYPED_MESSAGE_SUBJECTS):
                scoped.delenv(name, raising=False)
            for name, value in values.items():
                if value is None:
                    scoped.delenv(name, raising=False)
                else:
                    scoped.setenv(name, value)
            runtime = configuration.Runtime.load(tmp_path / ('%s-%d' % (role, len(list(tmp_path.iterdir())))),
                                                 worker=role == 'worker')
            runtime.close()
            return runtime
    return load, json.loads(env_of(written['common'])[configuration.SIGNIN_POOL_SUBJECTS])


@pytest.mark.parametrize('role', ('api', 'worker'))
def test_both_roles_start_with_the_switch_on_and_pool_subjects_in_the_roster(started, role):
    load, pool = started
    assert pool == NEW
    for switch in (None, 'off', 'on'):
        runtime = load(role, **{NAME: switch})
        # The pool subjects stay in every roster and in the memory policy of the role: nothing was taken out.
        assert set(NEW) <= runtime.demo_subjects
        if role == 'worker':
            assert all(runtime.memory_configuration_for_scope(scope_for(ISSUER, s)) is runtime.memory_runtime for s in NEW)
        else:
            assert set(NEW) <= set(runtime.typed_memory.collection.profiles) and set(NEW) <= runtime.typed_message_subjects
    # An empty roster is valid: no pool account.
    load(role, **{NAME: 'on', configuration.SIGNIN_POOL_SUBJECTS: '[]'})


@pytest.mark.parametrize('role', ('api', 'worker'))
@pytest.mark.parametrize('value', ('ON', '1', '0', 'true', '', ' on', 'on '))
def test_a_switch_value_other_than_off_or_on_refuses_to_start(started, role, value):
    load, _ = started
    with pytest.raises(ValueError, match='explicit_signin_pool_memory_off_required'):
        load(role, **{NAME: value})


BROKEN = ('{', 'null', '{}', '[1]', '"x"', json.dumps(NEW + NEW[:1]), json.dumps(['m4-synthetic-demo-short']),
          json.dumps(sorted(SHORT_CODE_SUBJECTS)[:1]),        # an invitation code's own subject is never a pool subject
          '[' * 100000)


@pytest.mark.parametrize('role', ('api', 'worker'))
@pytest.mark.parametrize('raw', (None,) + BROKEN, ids=('absent',) + tuple('broken-%d' % n for n in range(len(BROKEN))))
def test_on_with_an_absent_or_malformed_roster_refuses_to_start(started, role, raw):
    load, _ = started
    with pytest.raises(ValueError, match='signin_pool_memory_roster_required'):
        load(role, **{NAME: 'on', configuration.SIGNIN_POOL_SUBJECTS: raw})


@pytest.mark.parametrize('role', ('api', 'worker'))
@pytest.mark.parametrize('raw', ('{', '[1]'))
def test_off_never_reads_the_roster(started, role, raw, monkeypatch):
    load, _ = started
    monkeypatch.setattr(signin_pool_memory, 'roster_subjects', lambda raw: pytest.fail('roster read'))
    monkeypatch.setattr(plugin_roster, 'pool_subjects', lambda raw: pytest.fail('roster read'))
    for switch in (None, 'off'):
        load(role, **{NAME: switch, configuration.SIGNIN_POOL_SUBJECTS: raw})
