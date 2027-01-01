"""#3029: the memory-erasure recovery tool without a database (the PG suite memory_erasure_recover runs it for real).

Registry difference table against git's own S21/S22 text, whitelist rules, output without identifiers, the pinned S27.26
sources, the A segment's statements and the release-tool wrapper.
"""
import ast
from hashlib import sha256
import importlib.util
import json
from pathlib import Path
import re
import subprocess

import pytest

from cj_cleanup.registry import freeze_controls
from cj_cleanup.core import encode
from deploy.hk import memory_erasure_recover_select as select_tool
from deploy.hk import memory_erasure_recover_tool as tool

ROOT = Path(__file__).resolve().parents[2]
WRAPPER = ROOT / 'deploy' / 'release-tools' / 'memory-erasure-recover.py'
S20, S21, S22, S24 = 'd3258b21', '64d6a23a0', 'a9451bcd0', 'bf49cd6e9'
S26 = '0633624a444438387485f8bc482214d390e3ec50'
S27 = '380bb37cf59568c9df0143aa8b7abb631e597fb1'
S27_1 = 'c3aa7956f2f783c99cdf93337a46d68419c3ff8e'
S27_2 = '0557b4bb3dbed66829a3eb8c43bf8ce70c3012ec'
S27_3 = '81eb47d44fa2c5f7598144c233ea36d7dfe5d57d'
S27_4 = '7b938e42c851991b0034e26708b927576fb7cc56'
S27_5 = '610c30f36fa3bda6e887018673ddb38fa38262d7'
S27_6 = '4855fe1a0e4572a53061f587514f34c457272ecc'
S27_7 = 'e1d54f749ab42f5363bdf2570af175115c779757'
S27_8 = 'e832c254ca17a24ecdbe24539314b4dc2a183ab7'
S27_9 = 'd84602e962184780f0e13c3eed0e70009422a87b'
S27_10 = '997f53326240f43284f3250544778720c9326c91'
S27_11 = 'acc0b9acd7b64d23dd1c92a5e4239fe335a63f5d'
S27_12 = '4ebba298084b87e51602631d2856bbede1ef5f8f'
S27_13 = '82f25c5e2c7dec58a4a576b9770f5af21064fffc'
S27_14 = '622d1c2b346e48b5c2badb3a7e0a05729369a5e6'
S27_15 = '19712e1fa30d70867081b33534987abb51f2f932'
S27_16 = 'b0eebc537f4640706760d2ae6aaacb927e3c86db'
S27_17 = '516442a8774c7ddf0e32455e9d1cd13a5edb7b51'
S27_18 = '10aaf26fe9b4ae5bad06ec376a41adce4307cb80'
S27_19 = 'fedbe5c911e5192b15fe69c983ba7a5cb77ec4f3'
S27_20 = '5f2e249246a339967672b337e5121ad3250fa264'
S27_21 = '78dc2036fad245ac10c39839c6587a933bf114f5'
S27_22 = '92c0d9c7ad518776fc8ef43bbe30f7f75ded2cba'
S27_23 = '3fdbd89cc9282e0db8110b8fe42bd46fb264777d'
S27_24 = 'b083430d54fc4d083afefc5c27f5050d54b5b4ac'
S27_25 = 'cdbd36a7867926f2dbe1a47a596efd4879bba33d'
VERSIONS = ('CLEANUP@1.0', 'CLEANUP@1.1')


def git_show(commit, path):
    return subprocess.run(['git', 'show', commit + ':' + path], cwd=ROOT, check=True, stdout=subprocess.PIPE).stdout


@pytest.fixture(scope='module')
def texts():
    return git_show(S21, 'backend/storage-registry.json'), git_show(S24, 'backend/storage-registry.json')


@pytest.fixture(scope='module')
def inventory(texts):
    return tuple(sorted(tool._leaves(tool._document(texts[1]))))


def frozen(raw, inventory):
    return freeze_controls(raw, inventory, versions=VERSIONS)


def edited(raw, change):
    document = tool._document(raw)
    change(document, tool._leaves(document))
    return encode(document)


# --------------------------------------------------------------------------------------------- registry and sources
def test_registry_constants_are_git_full_sha256(texts):
    assert sha256(texts[0]).hexdigest() == tool.S21_REGISTRY_SHA256
    assert tool.S21_REGISTRY_SHA256.startswith('899ad4a22258fd21')
    assert tool.S22_REGISTRY_SHA256.startswith('4e3f868625a24084')
    assert sha256(git_show(S22, 'backend/storage-registry.json')).hexdigest() == tool.S22_REGISTRY_SHA256
    assert sha256(git_show('4d5cebfeb', 'backend/storage-registry.json')).hexdigest() == tool.S22_REGISTRY_SHA256   # S23
    assert sha256(texts[1]).hexdigest() == tool.S24_REGISTRY_SHA256
    assert tool.S24_REGISTRY_SHA256.startswith('565e556b857f1e64')
    assert set(tool.REGISTRY_DIFFERENCES) == {tool.S22_REGISTRY_SHA256, tool.S21_REGISTRY_SHA256,
                                              tool.S20_REGISTRY_SHA256}
    assert tool.REGISTRY_DIFFERENCES[tool.S22_REGISTRY_SHA256] == {
        'business/message': frozenset({'objects', 'sensitive_fields'}),
        'business/trip-authoritative': frozenset({'objects', 'sensitive_fields'})}
    assert tool.REGISTRY_DIFFERENCES[tool.S21_REGISTRY_SHA256] == {
        'checkpoints/run': frozenset({'sensitive_fields', 'retention_details'}),
        'business/message': frozenset({'objects', 'sensitive_fields'}),
        'business/trip-authoritative': frozenset({'objects', 'sensitive_fields'})}


def test_pinned_sources_are_s24():
    assert len(tool.S24_SOURCES) == 46
    for path, expected in tool.S24_SOURCES.items():
        assert sha256(git_show(S24, path)).hexdigest() == expected, path


CHANGED_S26 = {
    'backend/cj_api/local_app.py',
    'backend/cleanup/cj_cleanup/coordinator.py',
    'backend/cleanup/cj_cleanup/memory_inputs.py',
    'backend/cleanup/cj_cleanup/store.py',
    'backend/memory_withdrawal/cj_memory_withdrawal/item_cleanup.py',
    'backend/storage-registry.json',
    'deploy/hk/configuration.py',
}


def test_pinned_sources_are_s26():
    assert tool.S26_SOURCES.keys() == tool.S24_SOURCES.keys()
    assert {path for path, h in tool.S26_SOURCES.items() if h != tool.S24_SOURCES[path]} == CHANGED_S26
    for path, expected in tool.S26_SOURCES.items():
        assert sha256(git_show(S26, path)).hexdigest() == expected, path


CHANGED_S27 = {'deploy/hk/configuration.py'}


def test_pinned_sources_are_s27():
    assert tool.S27_SOURCES.keys() == tool.S26_SOURCES.keys()
    assert {path for path, h in tool.S27_SOURCES.items() if h != tool.S26_SOURCES[path]} == CHANGED_S27
    for path, expected in tool.S27_SOURCES.items():
        assert sha256(git_show(S27, path)).hexdigest() == expected, path


CHANGED_S27_1 = {'deploy/hk/configuration.py'}


def test_pinned_sources_are_s27_1():
    assert tool.S27_1_SOURCES.keys() == tool.S27_SOURCES.keys()
    assert {path for path, h in tool.S27_1_SOURCES.items() if h != tool.S27_SOURCES[path]} == CHANGED_S27_1
    for path, expected in tool.S27_1_SOURCES.items():
        assert sha256(git_show(S27_1, path)).hexdigest() == expected, path


CHANGED_S27_2 = {
    'deploy/hk/checkpoint.py',
    'backend/trace/cj_trace/redact.py',
}


def test_pinned_sources_are_s27_2():
    assert tool.S27_2_SOURCES.keys() == tool.S27_1_SOURCES.keys()
    assert {path for path, h in tool.S27_2_SOURCES.items() if h != tool.S27_1_SOURCES[path]} == CHANGED_S27_2
    for path, expected in tool.S27_2_SOURCES.items():
        assert sha256(git_show(S27_2, path)).hexdigest() == expected, path


CHANGED_S27_3 = {
    'deploy/hk/configuration.py',
    'backend/trace/cj_trace/redact.py',
}
CHANGED_S27_4 = {'deploy/hk/configuration.py'}
CHANGED_S27_5 = {'deploy/hk/configuration.py'}
CHANGED_S27_6 = {'deploy/hk/configuration.py'}
CHANGED_S27_7 = {'backend/cj_api/local_cleanup.py', 'backend/storage-registry.json'}
CHANGED_S27_8 = {'backend/cj_api/local_app.py'}
CHANGED_S27_9 = {'backend/cj_api/local_app.py', 'deploy/hk/configuration.py'}
CHANGED_S27_10 = {'deploy/hk/checkpoint.py'}
CHANGED_S27_11 = {
    'backend/cj_api/local_account_admission_v2.py',
    'backend/cj_api/local_app.py',
    'backend/cj_api/supabase_test_database.py',
    'backend/storage-registry.json',
    'deploy/hk/checkpoint.py',
    'deploy/hk/configuration.py',
}
CHANGED_S27_12 = {'backend/cj_api/local_app.py'}
CHANGED_S27_13 = {
    'backend/cj_api/local_account_admission_v2.py',
    'backend/cj_api/local_app.py',
    'deploy/hk/configuration.py',
}
CHANGED_S27_14 = {'deploy/hk/configuration.py'}
CHANGED_S27_15 = {
    'backend/memory_withdrawal/cj_memory_withdrawal/account_cleanup.py',
    'backend/storage-registry.json',
    'deploy/hk/checkpoint.py',
}
CHANGED_S27_16 = {'deploy/hk/configuration.py'}
CHANGED_S27_17 = {'backend/cj_api/local_app.py', 'deploy/hk/configuration.py'}
CHANGED_S27_18 = {'deploy/hk/configuration.py'}
CHANGED_S27_19 = {'backend/memory_withdrawal/cj_memory_withdrawal/item_cleanup.py'}
CHANGED_S27_20 = {'backend/trace/cj_trace/redact.py'}
CHANGED_S27_21 = {
    'backend/cleanup/cj_cleanup/memory_inputs.py',
    'deploy/hk/configuration.py',
}
CHANGED_S27_22 = {'deploy/hk/configuration.py'}
CHANGED_S27_23 = {'deploy/hk/configuration.py'}
CHANGED_S27_24 = {'deploy/hk/configuration.py'}
CHANGED_S27_25 = {'deploy/hk/configuration.py'}
CHANGED_S27_26 = {'backend/cj_api/local_app.py', 'deploy/hk/configuration.py'}


def test_pinned_sources_are_s27_3():
    assert tool.S27_3_SOURCES.keys() == tool.S27_2_SOURCES.keys()
    assert {path for path, h in tool.S27_3_SOURCES.items() if h != tool.S27_2_SOURCES[path]} == CHANGED_S27_3
    for path, expected in tool.S27_3_SOURCES.items():
        assert sha256(git_show(S27_3, path)).hexdigest() == expected, path


def test_pinned_sources_are_s27_4():
    assert tool.S27_4_SOURCES.keys() == tool.S27_3_SOURCES.keys()
    assert {path for path, h in tool.S27_4_SOURCES.items() if h != tool.S27_3_SOURCES[path]} == CHANGED_S27_4
    for path, expected in tool.S27_4_SOURCES.items():
        assert sha256(git_show(S27_4, path)).hexdigest() == expected, path


def test_pinned_sources_are_s27_5():
    assert tool.S27_5_SOURCES.keys() == tool.S27_4_SOURCES.keys()
    assert {path for path, h in tool.S27_5_SOURCES.items() if h != tool.S27_4_SOURCES[path]} == CHANGED_S27_5
    for path, expected in tool.S27_5_SOURCES.items():
        assert sha256(git_show(S27_5, path)).hexdigest() == expected, path


def test_pinned_sources_are_s27_6():
    assert tool.S27_6_SOURCES.keys() == tool.S27_5_SOURCES.keys()
    assert {path for path, h in tool.S27_6_SOURCES.items() if h != tool.S27_5_SOURCES[path]} == CHANGED_S27_6
    for path, expected in tool.S27_6_SOURCES.items():
        assert sha256(git_show(S27_6, path)).hexdigest() == expected, path


def test_pinned_sources_are_s27_7():
    assert tool.S27_7_SOURCES.keys() == tool.S27_6_SOURCES.keys()
    assert {path for path, h in tool.S27_7_SOURCES.items() if h != tool.S27_6_SOURCES[path]} == CHANGED_S27_7
    for path, expected in tool.S27_7_SOURCES.items():
        assert sha256(git_show(S27_7, path)).hexdigest() == expected, path


def test_pinned_sources_are_s27_8():
    assert tool.S27_8_SOURCES.keys() == tool.S27_7_SOURCES.keys()
    assert {path for path, h in tool.S27_8_SOURCES.items() if h != tool.S27_7_SOURCES[path]} == CHANGED_S27_8
    for path, expected in tool.S27_8_SOURCES.items():
        assert sha256(git_show(S27_8, path)).hexdigest() == expected, path


def test_pinned_sources_are_s27_9():
    assert tool.S27_9_SOURCES.keys() == tool.S27_8_SOURCES.keys()
    assert {path for path, h in tool.S27_9_SOURCES.items() if h != tool.S27_8_SOURCES[path]} == CHANGED_S27_9
    for path, expected in tool.S27_9_SOURCES.items():
        assert sha256(git_show(S27_9, path)).hexdigest() == expected, path


def test_pinned_sources_are_s27_10():
    assert tool.S27_10_SOURCES.keys() == tool.S27_9_SOURCES.keys()
    assert {path for path, h in tool.S27_10_SOURCES.items() if h != tool.S27_9_SOURCES[path]} == CHANGED_S27_10
    for path, expected in tool.S27_10_SOURCES.items():
        assert sha256(git_show(S27_10, path)).hexdigest() == expected, path


def test_pinned_sources_are_s27_11():
    assert tool.S27_11_SOURCES.keys() == tool.S27_10_SOURCES.keys()
    assert {path for path, h in tool.S27_11_SOURCES.items() if h != tool.S27_10_SOURCES[path]} == CHANGED_S27_11
    for path, expected in tool.S27_11_SOURCES.items():
        assert sha256(git_show(S27_11, path)).hexdigest() == expected, path


def test_pinned_sources_are_s27_12():
    assert tool.S27_12_SOURCES.keys() == tool.S27_11_SOURCES.keys()
    assert {path for path, h in tool.S27_12_SOURCES.items() if h != tool.S27_11_SOURCES[path]} == CHANGED_S27_12
    for path, expected in tool.S27_12_SOURCES.items():
        assert sha256(git_show(S27_12, path)).hexdigest() == expected, path


def test_pinned_sources_are_s27_13():
    assert tool.S27_13_SOURCES.keys() == tool.S27_12_SOURCES.keys()
    assert {path for path, h in tool.S27_13_SOURCES.items() if h != tool.S27_12_SOURCES[path]} == CHANGED_S27_13
    for path, expected in tool.S27_13_SOURCES.items():
        assert sha256(git_show(S27_13, path)).hexdigest() == expected, path


def test_pinned_sources_are_s27_14():
    assert tool.S27_14_SOURCES.keys() == tool.S27_13_SOURCES.keys()
    assert {path for path, h in tool.S27_14_SOURCES.items() if h != tool.S27_13_SOURCES[path]} == CHANGED_S27_14
    for path, expected in tool.S27_14_SOURCES.items():
        assert sha256(git_show(S27_14, path)).hexdigest() == expected, path


def test_pinned_sources_are_s27_15():
    assert tool.S27_15_SOURCES.keys() == tool.S27_14_SOURCES.keys()
    assert {path for path, h in tool.S27_15_SOURCES.items() if h != tool.S27_14_SOURCES[path]} == CHANGED_S27_15
    for path, expected in tool.S27_15_SOURCES.items():
        assert sha256(git_show(S27_15, path)).hexdigest() == expected, path


def test_pinned_sources_are_s27_16():
    assert tool.S27_16_SOURCES.keys() == tool.S27_15_SOURCES.keys()
    assert {path for path, h in tool.S27_16_SOURCES.items() if h != tool.S27_15_SOURCES[path]} == CHANGED_S27_16
    for path, expected in tool.S27_16_SOURCES.items():
        assert sha256(git_show(S27_16, path)).hexdigest() == expected, path


def test_pinned_sources_are_s27_17():
    assert tool.S27_17_SOURCES.keys() == tool.S27_16_SOURCES.keys()
    assert {path for path, h in tool.S27_17_SOURCES.items() if h != tool.S27_16_SOURCES[path]} == CHANGED_S27_17
    for path, expected in tool.S27_17_SOURCES.items():
        assert sha256(git_show(S27_17, path)).hexdigest() == expected, path


def test_pinned_sources_are_s27_18():
    assert tool.S27_18_SOURCES.keys() == tool.S27_17_SOURCES.keys()
    assert {path for path, h in tool.S27_18_SOURCES.items() if h != tool.S27_17_SOURCES[path]} == CHANGED_S27_18
    for path, expected in tool.S27_18_SOURCES.items():
        assert sha256(git_show(S27_18, path)).hexdigest() == expected, path


def test_pinned_sources_are_s27_19():
    assert tool.S27_19_SOURCES.keys() == tool.S27_18_SOURCES.keys()
    assert {path for path, h in tool.S27_19_SOURCES.items() if h != tool.S27_18_SOURCES[path]} == CHANGED_S27_19
    for path, expected in tool.S27_19_SOURCES.items():
        assert sha256(git_show(S27_19, path)).hexdigest() == expected, path


def test_pinned_sources_are_s27_20():
    assert tool.S27_20_SOURCES.keys() == tool.S27_19_SOURCES.keys()
    assert {path for path, h in tool.S27_20_SOURCES.items() if h != tool.S27_19_SOURCES[path]} == CHANGED_S27_20
    for path, expected in tool.S27_20_SOURCES.items():
        assert sha256(git_show(S27_20, path)).hexdigest() == expected, path


def test_pinned_sources_are_s27_21():
    assert tool.S27_21_SOURCES.keys() == tool.S27_20_SOURCES.keys()
    assert {path for path, h in tool.S27_21_SOURCES.items() if h != tool.S27_20_SOURCES[path]} == CHANGED_S27_21
    for path, expected in tool.S27_21_SOURCES.items():
        assert sha256(git_show(S27_21, path)).hexdigest() == expected, path


def test_pinned_sources_are_s27_22():
    assert tool.S27_22_SOURCES.keys() == tool.S27_21_SOURCES.keys()
    assert {path for path, h in tool.S27_22_SOURCES.items() if h != tool.S27_21_SOURCES[path]} == CHANGED_S27_22
    for path, expected in tool.S27_22_SOURCES.items():
        assert sha256(git_show(S27_22, path)).hexdigest() == expected, path


def test_pinned_sources_are_s27_23():
    assert tool.S27_23_SOURCES.keys() == tool.S27_22_SOURCES.keys()
    assert {path for path, h in tool.S27_23_SOURCES.items() if h != tool.S27_22_SOURCES[path]} == CHANGED_S27_23
    for path, expected in tool.S27_23_SOURCES.items():
        assert sha256(git_show(S27_23, path)).hexdigest() == expected, path


def test_pinned_sources_are_s27_24():
    assert tool.S27_24_SOURCES.keys() == tool.S27_23_SOURCES.keys()
    assert {path for path, h in tool.S27_24_SOURCES.items() if h != tool.S27_23_SOURCES[path]} == CHANGED_S27_24
    for path, expected in tool.S27_24_SOURCES.items():
        assert sha256(git_show(S27_24, path)).hexdigest() == expected, path


def test_pinned_sources_are_s27_25():
    assert tool.S27_25_SOURCES.keys() == tool.S27_24_SOURCES.keys()
    assert {path for path, h in tool.S27_25_SOURCES.items() if h != tool.S27_24_SOURCES[path]} == CHANGED_S27_25
    for path, expected in tool.S27_25_SOURCES.items():
        assert sha256(git_show(S27_25, path)).hexdigest() == expected, path


def test_pinned_sources_are_s27_26():
    assert tool.PINNED_SOURCES is tool.S27_26_SOURCES
    assert tool.PINNED_SOURCES.keys() == tool.S27_25_SOURCES.keys()
    assert {path for path, h in tool.PINNED_SOURCES.items() if h != tool.S27_25_SOURCES[path]} == CHANGED_S27_26
    for path, expected in tool.PINNED_SOURCES.items():
        assert sha256((ROOT / path).read_bytes()).hexdigest() == expected, path


def test_s26_registry_matches_only_its_own_bytes(inventory):
    raw = git_show(S26, 'backend/storage-registry.json')
    current = frozen(raw, inventory)
    assert sha256(raw).hexdigest() == tool.S26_REGISTRY_SHA256
    with pytest.raises(tool.Refused, match='^image_registry_not_pinned$'):
        tool.pinned_registry(current)
    s27_7_raw = git_show(S27_10, 'backend/storage-registry.json')
    assert sha256(s27_7_raw).hexdigest() == tool.S27_7_REGISTRY_SHA256
    with pytest.raises(tool.Refused, match='^image_registry_not_pinned$'):
        tool.pinned_registry(frozen(s27_7_raw, inventory))
    s27_11_raw = git_show(S27_14, 'backend/storage-registry.json')
    assert sha256(s27_11_raw).hexdigest() == tool.S27_11_REGISTRY_SHA256
    with pytest.raises(tool.Refused, match='^image_registry_not_pinned$'):
        tool.pinned_registry(frozen(s27_11_raw, inventory))
    s27_15_raw = (ROOT / 'backend/storage-registry.json').read_bytes()
    s27_15_current = frozen(s27_15_raw, inventory)
    assert sha256(s27_15_raw).hexdigest() == tool.S27_15_REGISTRY_SHA256
    assert tool.pinned_registry(s27_15_current) is s27_15_current
    info = tool.registry_difference(current, current)
    assert info['equals_current'] and not info['allowed_difference'] and info['difference'] == {}
    _refused(raw + b'\n', raw, 'registry_unreviewed', inventory)


@pytest.mark.parametrize('source', [S20, S21, S22, '4d5cebfeb', S24, 'b7622dda5', '88ee21d49'])
def test_s26_never_applies_a_legacy_exception(source, inventory):
    raw = git_show(source, 'backend/storage-registry.json')
    old = frozen(raw, tuple(sorted(tool._leaves(tool._document(raw)))))
    current = frozen(git_show(S26, 'backend/storage-registry.json'), inventory)
    with pytest.raises(tool.Refused, match='^image_registry_not_pinned$'):
        tool.pinned_registry(old)
    for targets in (None, ('business/message',)):
        with pytest.raises(tool.Refused, match='^registry_unreviewed$'):
            tool.registry_difference(old, current, targets)


def test_s22_to_s24_changes_nine_of_the_s22_files_and_adds_three():
    # #3304: what the S22 pin had (a9451bcd0) against the S24 pin. The nine are the files reviewed in the PR.
    s22_paths = [path for path in tool.PINNED_SOURCES if subprocess.run(
        ['git', 'cat-file', '-e', S22 + ':' + path], cwd=ROOT).returncode == 0]
    changed = {path for path in s22_paths if git_show(S22, path) != git_show(S24, path)}
    assert changed == {
        'backend/storage-registry.json', 'backend/cleanup/cj_cleanup/store.py',
        'backend/cleanup/cj_cleanup/coordinator.py',
        'backend/memory_withdrawal/cj_memory_withdrawal/erasure_service.py',
        'backend/memory_withdrawal/cj_memory_withdrawal/account_cleanup.py', 'backend/cj_api/local_cleanup.py',
        'backend/cj_api/local_app.py', 'deploy/hk/configuration.py', 'backend/memory/cj_memory/runtime.py'}
    assert len(s22_paths) == 43 and set(tool.PINNED_SOURCES) - set(s22_paths) == {
        'backend/trace/cj_trace/__init__.py', 'backend/trace/cj_trace/recorder.py', 'backend/trace/cj_trace/redact.py'}


def test_s21_to_s24_is_exactly_the_reviewed_difference(texts, inventory):
    info = tool.registry_difference(frozen(texts[0], inventory), frozen(texts[1], inventory))
    assert info == dict(registry_sha16='899ad4a22258fd21', equals_s21=True, equals_current=False,
                        current_sha16='565e556b857f1e64', allowed_difference=True,
                        difference={'business/message': ['objects', 'sensitive_fields'],
                                    'business/trip-authoritative': ['objects', 'sensitive_fields'],
                                    'checkpoints/run': ['retention_details', 'sensitive_fields']})


def test_s22_and_s23_stored_to_s24_is_exactly_the_reviewed_difference(texts, inventory):
    s22 = git_show(S22, 'backend/storage-registry.json')
    info = tool.registry_difference(frozen(s22, inventory), frozen(texts[1], inventory))
    assert info == dict(registry_sha16='4e3f868625a24084', equals_s21=False, equals_current=False,
                        current_sha16='565e556b857f1e64', allowed_difference=True,
                        difference={'business/message': ['objects', 'sensitive_fields'],
                                    'business/trip-authoritative': ['objects', 'sensitive_fields']})


def test_s24_stored_on_s24_is_no_difference(texts, inventory):
    info = tool.registry_difference(frozen(texts[1], inventory), frozen(texts[1], inventory))
    assert info['equals_current'] is True and info['allowed_difference'] is False and info['difference'] == {}


def test_a_step_target_may_differ_only_in_its_reviewed_keys(texts, inventory):
    # business/message and business/trip-authoritative are steps of a memory erasure: one more key there is refused,
    # and so is a reviewed key on a step target that has none reviewed (business/usage).
    s22 = git_show(S22, 'backend/storage-registry.json')
    for target in ('business/message', 'business/trip-authoritative'):
        for key in ('cleanup_hook', 'retention', 'source', 'cleanup_protocol'):
            current = edited(texts[1], lambda d, leaves: leaves[target].__setitem__(key, 'changed'))
            _refused(s22, current, 'registry_difference_not_reviewed' if key != 'cleanup_protocol'
                     else 'registry_protocol_or_hook_differs', inventory)
    current = edited(texts[1], lambda d, leaves: leaves['business/usage'].__setitem__('objects', ['x']))
    _refused(s22, current, 'registry_difference_not_reviewed', inventory)
    # S22 stored, the S24 text with the reviewed keys of business/message as they were: one difference less.
    s22_message = tool._leaves(tool._document(s22))['business/message']
    current = edited(texts[1], lambda d, leaves: leaves['business/message'].__setitem__('objects', s22_message['objects']))
    _refused(s22, current, 'registry_difference_not_reviewed', inventory)


def test_the_keys_allowed_on_a_step_target_are_the_reviewed_ones():
    assert tool.STEP_TARGET_KEYS == {
        'checkpoints/run': frozenset({'sensitive_fields', 'retention_details'}),
        'business/message': frozenset({'objects', 'sensitive_fields'}),
        'business/trip-authoritative': frozenset({'objects', 'sensitive_fields'})}
    assert tool.STEP_TARGETS_WITH_DIFFERENCE == frozenset(tool.STEP_TARGET_KEYS)


def test_no_difference_is_accepted_and_flagged(texts, inventory):
    info = tool.registry_difference(frozen(texts[1], inventory), frozen(texts[1], inventory))
    assert info['equals_current'] is True and info['allowed_difference'] is False and info['difference'] == {}


def _refused(stored, current, reason, inventory):
    with pytest.raises(tool.Refused) as caught:
        tool.registry_difference(frozen(stored, inventory), frozen(current, inventory))
    assert caught.value.reason == reason


def test_one_difference_more_on_another_target(texts, inventory):
    current = edited(texts[1], lambda d, leaves: leaves['business/usage'].__setitem__('retention', 'changed'))
    _refused(texts[0], current, 'registry_difference_not_reviewed', inventory)


def test_one_difference_more_on_checkpoints_run(texts, inventory):
    for key in ('cleanup_hook', 'memory_cleanup_contract', 'restore_fence', 'retention'):
        current = edited(texts[1], lambda d, leaves: leaves['checkpoints/run'].__setitem__(key, 'changed'))
        _refused(texts[0], current, 'registry_difference_not_reviewed', inventory)


def test_one_difference_less(texts, inventory):
    s22 = tool._leaves(tool._document(texts[1]))['checkpoints/run']
    for key in ('sensitive_fields', 'retention_details'):
        current = edited(texts[0], lambda d, leaves: leaves['checkpoints/run'].__setitem__(key, s22[key]))
        _refused(texts[0], current, 'registry_difference_not_reviewed', inventory)


def test_reviewed_keys_on_another_target(texts, inventory):
    s22 = tool._leaves(tool._document(texts[1]))['checkpoints/run']

    def move(document, leaves):
        for key in ('sensitive_fields', 'retention_details'):
            leaves['business/message'][key] = s22[key]
    _refused(texts[0], edited(texts[0], move), 'registry_difference_not_reviewed', inventory)


def test_protocol_change_is_refused(texts, inventory):
    current = edited(texts[1], lambda d, leaves: leaves['checkpoints/run'].__setitem__('cleanup_protocol', 'CLEANUP@1.0'))
    _refused(texts[0], current, 'registry_protocol_or_hook_differs', inventory)


def test_change_outside_the_leaves_is_refused(texts, inventory):
    _refused(texts[0], edited(texts[1], lambda d, leaves: d.__setitem__('version', d['version'] + '-x')),
             'registry_difference_outside_leaves', inventory)

    def store_key(document, leaves):
        next(s for s in document['stores'] if s['id'] == 'checkpoints')['retention'] = 'changed'
    _refused(texts[0], edited(texts[1], store_key), 'registry_difference_outside_leaves', inventory)


def test_unreviewed_stored_text_is_refused(texts, inventory):
    _refused(texts[0] + b'\n', texts[1], 'registry_unreviewed', inventory)


def test_inventory_or_target_set_change_is_refused(texts, inventory):
    with pytest.raises(tool.Refused) as caught:
        tool.registry_difference(frozen(texts[0], inventory), frozen(texts[1], inventory[:-1] + ('zz-extra',)))
    assert caught.value.reason in ('registry_gaps', 'registry_inventory_or_versions_differ')


def test_protocol_versions_that_differ_are_refused(s20, texts, inventory):
    # The stored and the current registry must be frozen with the same cleanup protocols: refused at that check,
    # before the protocol/hook and document comparisons (S21 and S20 stored, the same text; either side with one
    # protocol less, or one protocol each). Without it, freezing without CLEANUP@1.0 would be accepted: every leaf
    # with a protocol is on CLEANUP@1.1, so hook_available is the same on both sides.
    one, other = ('CLEANUP@1.0',), ('CLEANUP@1.1',)
    pairs = [(one, VERSIONS), (other, VERSIONS), (VERSIONS, one), (VERSIONS, other), (one, other), (other, one)]
    for stored, stored_inventory in ((texts[0], inventory), (s20[0], s20[1]), (texts[1], inventory)):
        for old, new in pairs:
            with pytest.raises(tool.Refused) as caught:
                tool.registry_difference(freeze_controls(stored, stored_inventory, versions=old),
                                         freeze_controls(texts[1], inventory, versions=new))
            assert caught.value.reason == 'registry_inventory_or_versions_differ', (old, new)


# ----------------------------------------------------------------------------- S20 (the Hong Kong operations, 12-11)
SIGNIN_KEYS = ['cleanup_hook', 'objects', 'principal_binding', 'restore_fence', 'retention', 'sensitive_fields', 'source']
ADDED = 'business/signin-staff-audit'


@pytest.fixture(scope='module')
def s20():
    raw = git_show(S20, 'backend/storage-registry.json')
    return raw, tuple(sorted(tool._leaves(tool._document(raw))))


def test_s20_tables_are_exact(s20):
    assert sha256(s20[0]).hexdigest() == tool.S20_REGISTRY_SHA256
    assert sha256(git_show('d44d21f2', 'backend/storage-registry.json')).hexdigest() == tool.S20_REGISTRY_SHA256
    assert tool.REGISTRY_DIFFERENCES[tool.S20_REGISTRY_SHA256] == {
        'checkpoints/run': frozenset({'sensitive_fields', 'retention_details'}),
        'business/message': frozenset({'objects', 'sensitive_fields'}),
        'business/trip-authoritative': frozenset({'objects', 'sensitive_fields'}),
        'business/signin-identities': frozenset(SIGNIN_KEYS)}
    assert tool.REGISTRY_ADDED_TARGETS == {tool.S22_REGISTRY_SHA256: frozenset(), tool.S21_REGISTRY_SHA256: frozenset(),
                                           tool.S20_REGISTRY_SHA256: frozenset({ADDED})}
    assert tool.REGISTRY_OUTSIDE_KEYS == {tool.S22_REGISTRY_SHA256: frozenset(), tool.S21_REGISTRY_SHA256: frozenset(),
                                          tool.S20_REGISTRY_SHA256: frozenset({'staff_stores', 'public_stores'})}
    # Stop point 6, coordinator 1182: what the S20 row lets differ beyond the S21 keys is exactly these three things.
    assert (tool.REGISTRY_ADDED_TARGETS[tool.S20_REGISTRY_SHA256] | tool.REGISTRY_OUTSIDE_KEYS[tool.S20_REGISTRY_SHA256]
            ) == {ADDED, 'staff_stores', 'public_stores'}
    from cj_memory_withdrawal.erasure_service import ORDER
    for sha, pairs in tool.REGISTRY_DIFFERENCES.items():
        assert (set(pairs) | tool.REGISTRY_ADDED_TARGETS[sha]) & set(ORDER) <= set(tool.STEP_TARGET_KEYS)
        assert not tool.REGISTRY_ADDED_TARGETS[sha] & set(ORDER)
        assert all(keys <= tool.STEP_TARGET_KEYS[t] for t, keys in pairs.items() if t in ORDER)
        assert not tool.REGISTRY_OUTSIDE_KEYS[sha] & {'version', 'stores'}


def test_s20_inventory_is_the_hong_kong_one(s20, inventory):
    # deploy/hk/configuration.py assembly_cleanup at S20 and S22: S22 adds exactly the new leaf (#1883 d26f2a7e3).
    def hong_kong(commit):
        from cj_cleanup.device_v4 import TARGETS
        text = git_show(commit, 'deploy/hk/configuration.py').decode()
        body = re.search(r"inventory=\(('business/message'.*?)\)\n", text, re.S).group(1)
        return tuple(sorted(eval('(' + body + ')', {'TARGETS': TARGETS})))
    assert hong_kong(S20) == s20[1]
    assert hong_kong(S22) == inventory
    assert set(inventory) - set(s20[1]) == {ADDED} and set(s20[1]) < set(inventory)


def test_s20_to_s24_is_exactly_the_reviewed_difference(s20, texts, inventory):
    info = tool.registry_difference(frozen(s20[0], s20[1]), frozen(texts[1], inventory))
    assert info == dict(registry_sha16='ba8f35b11628f0b4', equals_s21=False, equals_current=False,
                        current_sha16='565e556b857f1e64', allowed_difference=True,
                        difference={'business/message': ['objects', 'sensitive_fields'],
                                    'business/signin-identities': SIGNIN_KEYS,
                                    'business/trip-authoritative': ['objects', 'sensitive_fields'],
                                    'checkpoints/run': ['retention_details', 'sensitive_fields']},
                        added_targets=[ADDED], outside_keys=['public_stores', 'staff_stores'])


def test_s20_without_the_added_leaf_in_the_inventory_is_refused(s20, texts, inventory):
    with pytest.raises(tool.Refused) as caught:
        tool.registry_difference(frozen(s20[0], s20[1]), frozen(texts[1], s20[1]))
    assert caught.value.reason == 'registry_gaps'
    # Both inventories the S20 one: the image's registry has a leaf its inventory lacks -> gap; the S22 inventory on
    # both sides: the stored registry lacks a leaf -> gap. Only S20 stored with S22 current is accepted.
    with pytest.raises(tool.Refused) as caught:
        tool.registry_difference(frozen(s20[0], inventory), frozen(texts[1], inventory))
    assert caught.value.reason == 'registry_gaps'


def test_s20_with_another_added_leaf_is_refused(s20, texts, inventory):
    def add(document, leaves):
        business = next(s for s in document['stores'] if s['id'] == 'business')
        business['objects'].append(dict(leaves[ADDED], id='zz-extra'))
    current = edited(texts[1], add)
    with pytest.raises(tool.Refused) as caught:
        tool.registry_difference(frozen(s20[0], s20[1]), frozen(current, inventory + ('business/zz-extra',)))
    assert caught.value.reason == 'registry_inventory_or_versions_differ'


def test_s20_with_one_difference_more_or_less_is_refused(s20, texts, inventory):
    s22_signin = tool._leaves(tool._document(texts[1]))['business/signin-identities']
    eighth = 'owner'   # a key outside the reviewed seven (cleanup_protocol would stop earlier, on the protocol)
    assert eighth in s22_signin and eighth not in SIGNIN_KEYS
    for current, reason in (
            (edited(texts[1], lambda d, leaves: leaves['business/usage'].__setitem__('retention', 'x')),
             'registry_difference_not_reviewed'),
            # an 8th key of business/signin-identities
            (edited(texts[1], lambda d, leaves: leaves['business/signin-identities'].__setitem__(eighth, 'x')),
             'registry_difference_not_reviewed'),
            # a third top-level key outside the cleanup tree
            (edited(texts[1], lambda d, leaves: d.__setitem__('evidence_tree', 'x')),
             'registry_difference_outside_leaves'),
            (edited(texts[1], lambda d, leaves: d.__setitem__('staff_stores', tool._document(s20[0])['staff_stores'])),
             'registry_difference_not_reviewed')):
        with pytest.raises(tool.Refused) as caught:
            tool.registry_difference(frozen(s20[0], s20[1]), frozen(current, inventory))
        assert caught.value.reason == reason
    stored = edited(s20[0], lambda d, leaves: leaves['business/signin-identities'].__setitem__('source',
                                                                                              s22_signin['source']))
    with pytest.raises(tool.Refused) as caught:
        tool.registry_difference(frozen(stored, s20[1]), frozen(texts[1], inventory))
    assert caught.value.reason == 'registry_unreviewed'


def test_the_s20_row_never_applies_to_another_stored_registry(s20, texts, inventory):
    # S21 stored: the S20 row's differences are not its own (coordinator 1179/1182).
    for current, reason in (
            (edited(texts[1], lambda d, leaves: d.__setitem__('staff_stores', tool._document(s20[0])['staff_stores'])),
             'registry_difference_outside_leaves'),
            (edited(texts[1], lambda d, leaves: d.__setitem__('public_stores', [])),
             'registry_difference_outside_leaves'),
            (edited(texts[1], lambda d, leaves: leaves['business/signin-identities'].__setitem__(
                'source', tool._leaves(tool._document(s20[0]))['business/signin-identities']['source'])),
             'registry_difference_not_reviewed')):
        with pytest.raises(tool.Refused) as caught:
            tool.registry_difference(frozen(texts[0], inventory), frozen(current, inventory))
        assert caught.value.reason == reason
    with pytest.raises(tool.Refused) as caught:   # S21 stored with the S20 inventory: S21's own leaf is then a gap
        tool.registry_difference(frozen(texts[0], s20[1]), frozen(texts[1], inventory))
    assert caught.value.reason == 'registry_gaps'
    # Another sha with S20's exact differences (one byte more): unreviewed.
    with pytest.raises(tool.Refused) as caught:
        tool.registry_difference(frozen(s20[0] + b'\n', s20[1]), frozen(texts[1], inventory))
    assert caught.value.reason == 'registry_unreviewed'


def test_a_difference_on_a_target_of_the_operation_is_refused(s20, texts, inventory):
    for targets in (('business/message', 'business/signin-identities'), ('business/message', ADDED)):
        with pytest.raises(tool.Refused) as caught:
            tool.registry_difference(frozen(s20[0], s20[1]), frozen(texts[1], inventory), targets)
        assert caught.value.reason == 'registry_difference_on_erasure_target'
    info = tool.registry_difference(frozen(s20[0], s20[1]), frozen(texts[1], inventory), ('checkpoints/run',))
    assert info['allowed_difference']


def test_a_refusal_still_reports_the_stored_registry(s20, texts):
    info = {}
    with pytest.raises(tool.Refused):
        tool.registry_difference(frozen(s20[0], s20[1]), frozen(texts[1], s20[1]), None, info)
    assert info == dict(registry_sha16='ba8f35b11628f0b4', equals_s21=False, equals_current=False,
                        current_sha16='565e556b857f1e64')


# ---------------------------------------------------------------------------------------------------- whitelist
W = [sha256(str(i).encode()).hexdigest() for i in range(8)]


@pytest.mark.parametrize('whitelist, candidates, complete, reason', [
    (W[:5], W[:5], set(), None),
    (W[:5], W[:3], set(W[3:5]), None),                                  # a rerun: two already finished
    (W[:4], W[:4], set(), 'whitelist_size'),
    (W[:6], W[:5], set(), 'whitelist_size'),
    (W[:4] + W[:1], W[:5], set(), 'whitelist_duplicate'),
    (W[:4] + [W[6]], W[:5], set(), 'candidates_outside_whitelist'),     # one replaced
    (W[:5], W[:4], set(), 'whitelisted_operation_not_candidate_nor_complete'),
    (W[:5], W[:6], set(), 'candidates_outside_whitelist'),              # another stuck erasure appeared
    (W[:4] + ['F' * 64], W[:4], set(), 'whitelist_malformed'),
    (W[:4] + ['ab'], W[:4], set(), 'whitelist_malformed'),
])
def test_whitelist_relation(whitelist, candidates, complete, reason):
    if reason is None:
        tool.whitelist_relation(whitelist, candidates, complete)
    else:
        with pytest.raises(tool.Refused) as caught:
            tool.whitelist_relation(whitelist, candidates, complete)
        assert caught.value.reason == reason


# ------------------------------------------------------------------------------------------------- report / run
SUBJECT = 'a' * 64
SECRET_OP = 'op-SECRET-MARKER-0001'


def selection(**changes):
    row = dict(subject_digest=SUBJECT, operation_id=SECRET_OP, blocked=False,
               states={'business/message': 'in_progress'}, results={'business/message': False}, candidate=True,
               complete=False, counts={'memory-derived': {'cj_memory_history_origin': 2}},
               events={'lio_memory_given': 1, 'lio_context_given': 0})
    row.update(changes)
    return json.dumps({'result': 'MEMORY_ERASURE_RECOVER_SELECT',
                       'global': dict(operations={'memory': dict(total=1, blocked=0), 'account': dict(total=2, blocked=0)},
                                      steps={'memory in_progress': 1, 'account confirmed': 30}),
                       'operations': [row]})


def test_report_prints_no_identifier(monkeypatch):
    def inspect(runtime, current, row, *, dry_run):
        op = tool.Operation(row)
        op.states = {'business/message': 'in_progress'}
        op.info.update(registry_sha16='899ad4a22258fd21', equals_s21=True, equals_current=False, complete=False,
                       steps={'business/message': 'in_progress'}, message_results=0, item='withdrawn')
        op.scope, op.read_plan = 'local:https://x:SECRET-SCOPE-MARKER', 'ok'
        op.counts['checkpoints/run'] = dict(inputs={'cj_run_metered_operation:erase': 3})
        return op
    monkeypatch.setattr(tool, 'inspect', inspect)
    code, value = tool.run(None, None, selection(), dict(mode='dry-run', whitelist=None), image='sha256:' + 'b' * 64)
    text = json.dumps(value)
    assert code == 0 and value['result'] == tool.RESULT_DRYRUN and value['conclusion'] == 'READY', value
    assert SECRET_OP not in text and SUBJECT not in text and 'SECRET' not in text
    entry = value['operations'][0]
    assert entry['label'] == tool.label(SECRET_OP) and entry['whitelist'] == tool.digest_of(SECRET_OP)
    assert entry['counts']['memory-derived'] == {'cj_memory_history_origin': 2}
    assert value['global_counts']['in_progress_outside'] == 0 and value['global_counts']['chosen'] == 1


def test_image_that_is_not_an_image_id_is_not_echoed(monkeypatch):
    monkeypatch.setattr(tool, 'inspect', lambda *a, **k: tool.Operation(json.loads(selection())['operations'][0]))
    code, value = tool.run(None, None, selection(), dict(mode='dry-run', whitelist=None), image='SECRET image')
    assert value['api_image'] is None


IMG = 'sha256:' + 'c' * 64


@pytest.mark.parametrize('arguments, data, reason', [
    (None, selection(), 'arguments_unreadable'),
    (dict(mode='delete'), selection(), 'arguments_unreadable'),
    (dict(mode='execute', whitelist=None), selection(), 'whitelist_required'),
    (dict(mode='dry-run', whitelist=None), None, 'selection_unreadable'),
    (dict(mode='dry-run', whitelist=None), '{"result":"OTHER"}', 'selection_unreadable'),
    (dict(mode='dry-run', whitelist=None), selection(subject_digest='SECRET'), 'selection_unreadable'),
    (dict(mode='execute', whitelist=W[:5], image=IMG), selection(), 'candidates_outside_whitelist'),
    (dict(mode='execute', whitelist=W[:5]), selection(), 'image_required'),
    (dict(mode='execute', whitelist=W[:5], image=None), selection(), 'image_required'),
    (dict(mode='execute', whitelist=W[:5], image='sha256:' + 'd' * 64), selection(), 'image_mismatch'),
    (dict(mode='dry-run', whitelist=None, image='sha256:' + 'd' * 64), selection(), 'image_mismatch'),
    (dict(mode='execute', whitelist=W[:5], image='sha256:' + 'C' * 64), selection(), 'arguments_unreadable'),
    (dict(mode='execute', whitelist=W[:5], image='c' * 64), selection(), 'arguments_unreadable'),
])
def test_run_refuses_before_any_read(arguments, data, reason, monkeypatch):
    monkeypatch.setattr(tool, 'inspect', lambda *a, **k: pytest.fail('read before refusal'))
    code, value = tool.run(None, None, data, arguments, image=IMG)
    assert (code, value) == (1, dict(result=tool.RESULT_REFUSED, reason=reason))


def test_execute_refuses_a_whole_run_when_one_operation_is_ineligible(monkeypatch):
    rows = [dict(json.loads(selection(operation_id='op-%d' % i))['operations'][0]) for i in range(5)]
    data = json.loads(selection())
    data['operations'] = rows
    whitelist = sorted(tool.digest_of(r['operation_id']) for r in rows)

    def inspect(runtime, current, row, *, dry_run):
        op = tool.Operation(row)
        op.states = dict(row['states'])
        op.info.update(message_results=0)
        if row['operation_id'] == 'op-3':
            op.refuse('operation_blocked')
        return op
    monkeypatch.setattr(tool, 'inspect', inspect)
    monkeypatch.setattr(tool, 'execute_operation', lambda *a: pytest.fail('executed'))
    code, value = tool.run(None, None, json.dumps(data), dict(mode='execute', whitelist=whitelist, image=IMG), image=IMG)
    assert (code, value) == (1, dict(result=tool.RESULT_REFUSED, reason='ineligible:operation_blocked'))


def test_first_run_requires_the_12_09_state(monkeypatch):
    rows = [dict(json.loads(selection(operation_id='op-%d' % i))['operations'][0]) for i in range(5)]
    rows[2]['states'] = {}
    data = json.loads(selection())
    data['operations'] = rows
    whitelist = sorted(tool.digest_of(r['operation_id']) for r in rows)

    def inspect(runtime, current, row, *, dry_run):
        op = tool.Operation(row)
        op.states = dict(row['states'])
        op.info.update(message_results=0)
        return op
    monkeypatch.setattr(tool, 'inspect', inspect)
    monkeypatch.setattr(tool, 'execute_operation', lambda *a: pytest.fail('executed'))
    code, value = tool.run(None, None, json.dumps(data), dict(mode='execute', whitelist=whitelist, image=IMG), image=IMG)
    assert (code, value) == (1, dict(result=tool.RESULT_REFUSED, reason='ineligible:first_run_state_unexpected'))


def test_busy_and_stop_exit_codes(monkeypatch):
    rows = [dict(json.loads(selection(operation_id='op-%d' % i))['operations'][0]) for i in range(5)]
    data = json.loads(selection())
    data['operations'] = rows
    whitelist = sorted(tool.digest_of(r['operation_id']) for r in rows)

    def inspect(runtime, current, row, *, dry_run):
        op = tool.Operation(row)
        op.states = dict(row['states'])
        op.info.update(message_results=0)
        return op
    monkeypatch.setattr(tool, 'inspect', inspect)

    def busy(runtime, op):
        raise tool.Busy()
    monkeypatch.setattr(tool, 'execute_operation', busy)
    code, value = tool.run(None, None, json.dumps(data), dict(mode='execute', whitelist=whitelist, image=IMG), image=IMG)
    assert code == 3 and value['result'] == tool.RESULT_BUSY and value['done'] == []

    def stop(runtime, op):
        raise tool.Stop('step_unknown_after')
    monkeypatch.setattr(tool, 'execute_operation', stop)
    code, value = tool.run(None, None, json.dumps(data), dict(mode='execute', whitelist=whitelist, image=IMG), image=IMG)
    assert code == 1 and value['result'] == tool.RESULT_FAILED and value['reason'] == 'step_unknown_after'

    def crash(runtime, op):
        raise ValueError('SECRET text')
    monkeypatch.setattr(tool, 'execute_operation', crash)
    code, value = tool.run(None, None, json.dumps(data), dict(mode='execute', whitelist=whitelist, image=IMG), image=IMG)
    assert code == 1 and value['error'] == 'ValueError' and 'SECRET' not in json.dumps(value)


def test_safe_text_keeps_fixed_literals_only():
    from cj_cleanup.core import Conflict, Denied
    assert tool._safe(Denied('cleanup hook unavailable')) == 'Denied: cleanup hook unavailable'
    assert tool._safe(Conflict('original cleanup invocation required')) == \
        'Conflict: original cleanup invocation required'
    assert tool._safe(Denied('scope local:https://x:abc-123')) == 'Denied'
    assert tool._safe(KeyError('secretaccountname')) == 'KeyError'          # review #3042 nit 1
    assert tool._safe(ValueError('secret operation id')) == 'ValueError'
    assert tool._safe(Denied('cleanup hook unavailable', 'x')) == 'Denied'
    assert tool._safe(ValueError('a' * 200)) == 'ValueError'


@pytest.mark.parametrize('source', [S24, S26, S27, S27_1, S27_2, None])
def test_safe_messages_are_literals_of_the_pinned_sources(source):
    sources = ''.join(
        ((ROOT / path).read_bytes() if source is None else git_show(source, path)).decode('utf-8')
        for path in tool.PINNED_SOURCES if path.endswith('.py'))
    for message in tool.SAFE_MESSAGES:
        assert ("'" + message + "'") in sources, message
        assert re.fullmatch(r"[A-Za-z][A-Za-z ./-]*", message), message


@pytest.mark.parametrize('arguments, actual, reason', [
    (dict(mode='execute', whitelist=W[:5], image=IMG), IMG, None),
    (dict(mode='dry-run', whitelist=None, image=IMG), IMG, None),
    (dict(mode='dry-run', whitelist=None), None, None),
    (dict(mode='dry-run', whitelist=None, image=None), 'garbage', None),
    (dict(mode='execute', whitelist=W[:5]), IMG, 'image_required'),
    (dict(mode='execute', whitelist=W[:5], image=IMG), 'sha256:' + 'd' * 64, 'image_mismatch'),
    (dict(mode='execute', whitelist=W[:5], image=IMG), None, 'image_mismatch'),
    (dict(mode='execute', whitelist=W[:5], image=IMG), IMG.upper(), 'image_mismatch'),
    (dict(mode='dry-run', whitelist=None, image=IMG), 'sha256:' + 'd' * 64, 'image_mismatch'),
    (dict(mode='execute', whitelist=W[:5], image=7), IMG, 'arguments_unreadable'),
])
def test_check_image(arguments, actual, reason):
    if reason is None:
        tool.check_image(arguments, actual)
    else:
        with pytest.raises(tool.Refused) as caught:
            tool.check_image(arguments, actual)
        assert caught.value.reason == reason


def test_main_refuses_a_different_image_before_reading_anything(capsys, monkeypatch):
    monkeypatch.setattr(tool, 'verify_sources', lambda root: pytest.fail('read files before the image check'))
    monkeypatch.setitem(tool.main.__globals__, 'ARGUMENTS', dict(mode='execute', whitelist=W[:5], image=IMG))
    monkeypatch.setitem(tool.main.__globals__, 'API_IMAGE', 'sha256:' + 'd' * 64)
    with pytest.raises(SystemExit) as caught:
        tool.main()
    assert caught.value.code == 1
    assert json.loads(capsys.readouterr().out) == dict(result=tool.RESULT_REFUSED, reason='image_mismatch')


def test_pinned_sources_cover_the_runtime_and_the_deletion_path():
    for path in ('deploy/hk/configuration.py', 'backend/cj_api/supabase_test_database.py',
                 'backend/cleanup/cj_cleanup/memory_payloads.py', 'backend/cleanup/cj_cleanup/store.py',
                 'backend/memory_withdrawal/cj_memory_withdrawal/item_cleanup.py',
                 'backend/cleanup/cj_cleanup/metadata_hook.py', 'backend/agent/cj_agent/draft.py'):
        assert path in tool.PINNED_SOURCES, path


@pytest.mark.parametrize('states, results, plan, request_bytes, reason', [
    ('done', {'business/cleanup-metadata'}, None, [None] * 8, None),
    ('done', {'business/cleanup-metadata', 'business/message'}, None, [None] * 8, None),
    ('done', set(), None, [None] * 8, 'metadata_recover_state_unexpected'),
    ('authority', {'business/cleanup-metadata', 'business/memory-authoritative'}, None, [None] * 8,
     'metadata_recover_others_not_confirmed'),
    ('missing', {'business/cleanup-metadata'}, None, [None] * 7, 'metadata_recover_others_not_confirmed'),
    ('done', {'business/cleanup-metadata'}, b'{}', [None] * 8, 'metadata_recover_metadata_not_erased'),
    ('done', {'business/cleanup-metadata'}, None, [None] * 7 + [b'x'], 'metadata_recover_metadata_not_erased'),
])
def test_metadata_recover_preconditions(states, results, plan, request_bytes, reason):
    from cj_memory_withdrawal.erasure_service import ORDER
    value = {t: 'confirmed' for t in ORDER}
    value['business/cleanup-metadata'] = 'in_progress'
    if states == 'authority':
        value['business/memory-authoritative'] = 'in_progress'
    if states == 'missing':
        del value['business/usage']
    flags = {t: t in results for t in value}
    if reason is None:
        tool.metadata_recoverable(value, flags, plan, request_bytes)
    else:
        with pytest.raises(tool.Refused) as caught:
            tool.metadata_recoverable(value, flags, plan, request_bytes)
        assert caught.value.reason == reason


def test_metadata_recover_requires_a_result_for_every_in_progress_step():
    from cj_memory_withdrawal.erasure_service import ORDER
    value = {t: 'confirmed' for t in ORDER}
    value['business/cleanup-metadata'] = 'in_progress'
    flags = {t: False for t in ORDER}
    flags['business/cleanup-metadata'] = True
    tool.metadata_recoverable(value, flags, None, [None] * 8)
    value['business/usage'] = 'in_progress'
    with pytest.raises(tool.Refused):
        tool.metadata_recoverable(value, flags, None, [None] * 8)


def test_main_prints_only_the_class(capsys):
    with pytest.raises(SystemExit) as caught:
        tool.main()   # no /app here: the pinned-source check cannot read the image files
    assert caught.value.code == 1
    out = json.loads(capsys.readouterr().out)
    assert out['result'] == tool.RESULT_FAILED and set(out) == {'result', 'error'}


def _code(path):
    tree = ast.parse(Path(path).read_text())
    if isinstance(tree.body[0], ast.Expr):
        tree.body = tree.body[1:]
    return ast.unparse(tree)


def test_tool_has_no_writing_sql():
    words = re.findall(r'\b(INSERT|UPDATE|DELETE|ALTER|TRUNCATE|DROP|CREATE|GRANT|COPY|LOCK)\b', _code(tool.__file__))
    assert words == []


def test_select_statements_are_plain_selects():
    for name in dir(select_tool):
        value = getattr(select_tool, name)
        if isinstance(value, str) and re.match(r'\s*(SELECT|WITH)\b', value):
            words = set(re.findall(r'[A-Za-z_]+', value.upper()))
            assert not words & {'INSERT', 'UPDATE', 'DELETE', 'TRUNCATE', 'ALTER', 'DROP', 'CREATE', 'GRANT', 'COPY',
                                'CALL', 'DO', 'LOCK', 'VACUUM', 'NOTIFY'}, name
    assert 'SET' not in _code(select_tool.__file__).replace("'SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY'",
                                                           '').replace("\"SET LOCAL statement_timeout='20s'\"", '')


def test_select_tables_follow_the_item_hooks():
    from cj_memory_withdrawal.erasure_service import ORDER
    assert select_tool.ORDER == ORDER
    source = (ROOT / 'backend/memory_withdrawal/cj_memory_withdrawal/item_cleanup.py').read_text()
    found = re.search(r"for table in \(([^)]*)\):", source).group(1)
    assert tuple(ast.literal_eval('(' + found + ')')) == select_tool.TRIP_CHILDREN


def test_hk_inventory_is_the_registry_leaf_set(texts, monkeypatch):
    import base64
    from deploy.hk import configuration
    monkeypatch.setenv('CJ_BETA_CLEANUP_B64', base64.b64encode(b'k' * 32).decode())
    monkeypatch.setenv('CJ_SUPABASE_CLEANUP_URI', 'postgresql://unused')
    monkeypatch.setattr(configuration, 'local_database_target', lambda: True)
    assembled = configuration.assembly_cleanup(object())
    assert set(assembled.configuration.inventory) == set(tool._leaves(tool._document(texts[1])))
    assert set(tool._leaves(tool._document(texts[0]))) == set(tool._leaves(tool._document(texts[1])))
    assert assembled.configuration.control_records is True
    current = assembled.configuration.registry_path.read_bytes()
    assert sha256(current).hexdigest() == tool.S27_15_REGISTRY_SHA256
    old_leaves = tool._leaves(tool._document(git_show(S26, 'backend/storage-registry.json')))
    new_leaves = tool._leaves(tool._document(current))
    assert set(old_leaves) == set(new_leaves)
    assert [k for k in sorted(old_leaves) if old_leaves[k] != new_leaves[k]] == [
        'business/signin-identities',
        'business/trip-authoritative',
    ]
    assert new_leaves['business/signin-identities']['objects'] == old_leaves['business/signin-identities']['objects'] + ['cj_account']
    assert new_leaves['business/trip-authoritative']['objects'] == old_leaves['business/trip-authoritative']['objects'] + [
        'cj_dialogue_episode',
        'cj_focus_frame',
        'cj_decision_slot',
        'cj_turn_binding',
        'cj_turn_event',
        'cj_v4_payload_registry',
        'cj_v4_revoked_root',
    ]
    assert set(assembled.configuration.inventory) == set(new_leaves)
    assert not tool.pinned_registry(frozen(current, assembled.configuration.inventory)).gaps


# --------------------------------------------------------------------------------------------------- wrapper
def wrapper():
    spec = importlib.util.spec_from_file_location('memory_erasure_recover', WRAPPER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize('argv', [['x'], ['--execute'], ['--execute', 'g' * 64], ['--dry-run', 'A' * 64],
                                  ['--remove', W[0]], ['--execute'] + W[:5],
                                  ['--image', 'sha256:' + 'c' * 63, '--dry-run'] + W[:5]])
def test_wrapper_usage_errors(argv):
    assert wrapper().main(argv) == 2


def test_wrapper_arguments_line():
    module = wrapper()
    assert module.arguments([]) == 'ARGUMENTS = {"mode": "dry-run", "whitelist": None, "image": None}'
    line = module.arguments(['--image', IMG, '--execute'] + W[:5])
    namespace = {}
    exec(line, namespace)
    assert namespace['ARGUMENTS'] == dict(mode='execute', whitelist=W[:5], image=IMG)
    exec(module.arguments(['--image', IMG]), namespace)
    assert namespace['ARGUMENTS'] == dict(mode='dry-run', whitelist=None, image=IMG)
    exec(module.arguments(['--dry-run'] + W[:5]), namespace)
    assert namespace['ARGUMENTS'] == dict(mode='dry-run', whitelist=W[:5], image=None)
    assert module.arguments(['--execute'] + W[:5]) is None                     # --execute needs --image
    assert module.arguments(['--image', 'c' * 64, '--execute'] + W[:5]) is None
    assert module.arguments(['--image']) is None
    assert module.arguments(['--execute'] + W[:5] + ['--image', IMG]) is None


def _run(monkeypatch, module, code, out):
    seen = {}

    def run(command, input, **kw):
        seen['command'], seen['input'] = command, input.decode()

        class Done:
            returncode, stdout, stderr = code, out, b''
        return Done()
    monkeypatch.setattr(module.subprocess, 'run', run)
    return seen


def test_wrapper_script_is_fixed_and_carries_both_segments(monkeypatch):
    module = wrapper()
    seen = _run(monkeypatch, module, 0, b'{"result":"MEMORY_ERASURE_RECOVER_DRYRUN"}\n')
    assert module.main(['--dry-run'] + W[:5]) == 0
    assert seen['command'][-2:] == ['bash', '-s']
    script = seen['input']
    assert script.startswith('set -euo pipefail\n')
    assert "docker inspect -f '{{.Image}}' g2c-beta-api-1" in script
    assert Path(select_tool.__file__).read_text().rstrip('\n') in script
    assert Path(tool.__file__).read_text().rstrip('\n') in script
    assert 'timeout 120 docker exec -i g2c-beta-postgres-1 python -B - <<' in script
    assert script.rstrip().endswith('} | timeout 900 docker exec -i g2c-beta-api-1 python -B -')
    assert "printf '%s\\n' 'ARGUMENTS = {\"mode\": \"dry-run\", \"whitelist\": [" in script
    for mark in (module.SELECT_MARK, module.TOOL_MARK):
        assert script.count(mark) == 2


@pytest.mark.parametrize('code, out, expected', [
    (0, b'{"result":"MEMORY_ERASURE_RECOVER_DONE"}\n', 0),
    (3, b'{"result":"MEMORY_ERASURE_RECOVER_BARRIER_BUSY"}\n', 3),
    (1, b'{"result":"MEMORY_ERASURE_RECOVER_REFUSED","reason":"whitelist_size"}\n', 1),
    (0, b'{"result":"OTHER"}\n', 1),
    (1, b'{"result":"MEMORY_ERASURE_RECOVER_DONE"}\n', 1),
    (0, b'not json\n', 1),
])
def test_wrapper_exit_codes(code, out, expected, monkeypatch):
    module = wrapper()
    _run(monkeypatch, module, code, out)
    assert module.main(['--image', IMG, '--execute'] + W[:5]) == expected


def test_wrapper_never_echoes_remote_stderr(monkeypatch, capsys):
    module = wrapper()
    seen = {}

    def run(command, input, **kw):
        class Done:
            returncode, stdout = 1, b''
            stderr = (b'Traceback (most recent call last):\n  File "<stdin>", line 3\n'
                      b"    SELECTION = '{\"operations\":[{\"operation_id\":\"SECRET-OP\",\n"
                      b'SyntaxError: unterminated string literal\n'
                      b'{"result": "MEMORY_ERASURE_RECOVER_SELECT_FAILED", "detail": "OperationalError"}\n'
                      b'{"result": "MEMORY_ERASURE_RECOVER_SELECT_FAILED", "detail": "SECRET-OP:1"}\n')
        seen['ok'] = True
        return Done()
    monkeypatch.setattr(module.subprocess, 'run', run)
    assert module.main(['--image', IMG, '--execute'] + W[:5]) == 1
    err = capsys.readouterr().err
    assert 'SECRET' not in err and 'Traceback' not in err
    assert err.strip().splitlines() == ['FAILED exit 1',
                                        '{"result": "MEMORY_ERASURE_RECOVER_SELECT_FAILED", "detail": "OperationalError"}']


# ------------------------------------------------------------------------------------ the pin check (#3304)
PIN_CHECK = ROOT / 'deploy' / 'release-tools' / 'check-erasure-recover-pins.py'


@pytest.fixture(scope='module')
def pin_check():
    spec = importlib.util.spec_from_file_location('check_erasure_recover_pins', PIN_CHECK)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_pin_mismatches_lists_what_differs_or_is_absent():
    files = {path: (ROOT / path).read_bytes() for path in tool.PINNED_SOURCES}
    assert tool.pin_mismatches(files.get) == []
    files['backend/cleanup/cj_cleanup/store.py'] += b'\n'
    del files['deploy/hk/checkpoint.py']
    assert tool.pin_mismatches(files.get) == ['backend/cleanup/cj_cleanup/store.py', 'deploy/hk/checkpoint.py']


def test_verify_sources_reads_the_pinned_files_under_the_root(tmp_path):
    for path in tool.PINNED_SOURCES:
        (tmp_path / path).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / path).write_bytes((ROOT / path).read_bytes())
    tool.verify_sources(tmp_path)
    (tmp_path / 'backend/cleanup/cj_cleanup/coordinator.py').write_bytes(git_show(S22, 'backend/cleanup/cj_cleanup/coordinator.py'))
    with pytest.raises(tool.Refused) as caught:
        tool.verify_sources(tmp_path)
    assert caught.value.reason == 'image_sources_not_pinned'


def test_the_pin_check_accepts_the_pinned_commit_and_names_every_file_of_the_old_one(pin_check, capsys):
    assert pin_check.main(['--root', str(ROOT)]) == 0
    assert json.loads(capsys.readouterr().out) == dict(
        result=pin_check.OK, pinned=len(tool.PINNED_SOURCES), mismatched=[],
        registry_sha16=tool.S27_15_REGISTRY_SHA256[:16],
        pinned_registry_sha16=tool.S27_15_REGISTRY_SHA256[:16])
    assert pin_check.main(['--commit', S27_25]) == 1
    assert json.loads(capsys.readouterr().out)['mismatched'] == sorted(CHANGED_S27_26)
    assert pin_check.main(['--commit', S27_24]) == 1
    assert json.loads(capsys.readouterr().out)['mismatched'] == sorted(CHANGED_S27_25 | CHANGED_S27_26)
    assert pin_check.main(['--commit', S27_23]) == 1
    assert json.loads(capsys.readouterr().out)['mismatched'] == sorted(CHANGED_S27_24 | CHANGED_S27_25 | CHANGED_S27_26)
    assert pin_check.main(['--commit', S27_22]) == 1
    assert json.loads(capsys.readouterr().out)['mismatched'] == sorted(CHANGED_S27_23 | CHANGED_S27_24 | CHANGED_S27_26)
    assert pin_check.main(['--commit', S27_21]) == 1
    assert json.loads(capsys.readouterr().out)['mismatched'] == sorted(CHANGED_S27_22 | CHANGED_S27_23 | CHANGED_S27_24 | CHANGED_S27_26)
    assert pin_check.main(['--commit', S27_20]) == 1
    assert json.loads(capsys.readouterr().out)['mismatched'] == sorted(CHANGED_S27_21 | CHANGED_S27_22 | CHANGED_S27_23 | CHANGED_S27_24 | CHANGED_S27_26)
    assert pin_check.main(['--commit', S27_19]) == 1
    assert json.loads(capsys.readouterr().out)['mismatched'] == sorted(CHANGED_S27_20 | CHANGED_S27_21 | CHANGED_S27_22 | CHANGED_S27_23 | CHANGED_S27_24 | CHANGED_S27_26)
    assert pin_check.main(['--commit', S27_18]) == 1
    assert json.loads(capsys.readouterr().out)['mismatched'] == sorted(CHANGED_S27_19 | CHANGED_S27_20 | CHANGED_S27_21 | CHANGED_S27_22 | CHANGED_S27_23 | CHANGED_S27_24 | CHANGED_S27_26)
    assert pin_check.main(['--commit', S27_17]) == 1
    assert json.loads(capsys.readouterr().out)['mismatched'] == sorted(CHANGED_S27_18 | CHANGED_S27_19 | CHANGED_S27_20 | CHANGED_S27_21 | CHANGED_S27_22 | CHANGED_S27_23 | CHANGED_S27_24 | CHANGED_S27_26)
    assert pin_check.main(['--commit', S27_16]) == 1
    assert json.loads(capsys.readouterr().out)['mismatched'] == sorted(CHANGED_S27_17 | CHANGED_S27_18 | CHANGED_S27_19 | CHANGED_S27_20 | CHANGED_S27_21 | CHANGED_S27_22 | CHANGED_S27_23 | CHANGED_S27_24 | CHANGED_S27_26)
    assert pin_check.main(['--commit', S27_15]) == 1
    assert json.loads(capsys.readouterr().out)['mismatched'] == sorted(CHANGED_S27_16 | CHANGED_S27_17 | CHANGED_S27_18 | CHANGED_S27_19 | CHANGED_S27_20 | CHANGED_S27_21 | CHANGED_S27_22 | CHANGED_S27_23 | CHANGED_S27_24)
    assert pin_check.main(['--commit', S27_14]) == 1
    assert json.loads(capsys.readouterr().out)['mismatched'] == sorted(CHANGED_S27_15 | CHANGED_S27_16 | CHANGED_S27_17 | CHANGED_S27_18 | CHANGED_S27_19 | CHANGED_S27_20 | CHANGED_S27_21 | CHANGED_S27_22 | CHANGED_S27_23 | CHANGED_S27_24)
    assert pin_check.main(['--commit', S27_13]) == 1
    assert json.loads(capsys.readouterr().out)['mismatched'] == sorted(CHANGED_S27_14 | CHANGED_S27_15 | CHANGED_S27_16 | CHANGED_S27_17 | CHANGED_S27_18 | CHANGED_S27_19 | CHANGED_S27_20 | CHANGED_S27_21 | CHANGED_S27_22 | CHANGED_S27_23 | CHANGED_S27_24)
    assert pin_check.main(['--commit', S27_12]) == 1
    assert json.loads(capsys.readouterr().out)['mismatched'] == sorted(CHANGED_S27_13 | CHANGED_S27_14 | CHANGED_S27_15 | CHANGED_S27_16 | CHANGED_S27_17 | CHANGED_S27_18 | CHANGED_S27_19 | CHANGED_S27_20 | CHANGED_S27_21 | CHANGED_S27_22 | CHANGED_S27_23 | CHANGED_S27_24)
    assert pin_check.main(['--commit', S27_11]) == 1
    assert json.loads(capsys.readouterr().out)['mismatched'] == sorted(CHANGED_S27_12 | CHANGED_S27_13 | CHANGED_S27_14 | CHANGED_S27_15 | CHANGED_S27_16 | CHANGED_S27_17 | CHANGED_S27_18 | CHANGED_S27_19 | CHANGED_S27_20 | CHANGED_S27_21 | CHANGED_S27_22 | CHANGED_S27_23 | CHANGED_S27_24)
    assert pin_check.main(['--commit', S27_10]) == 1
    assert json.loads(capsys.readouterr().out)['mismatched'] == sorted(CHANGED_S27_11 | CHANGED_S27_12 | CHANGED_S27_13 | CHANGED_S27_14 | CHANGED_S27_15 | CHANGED_S27_16 | CHANGED_S27_17 | CHANGED_S27_18 | CHANGED_S27_19 | CHANGED_S27_20 | CHANGED_S27_21 | CHANGED_S27_22 | CHANGED_S27_23 | CHANGED_S27_24)
    assert pin_check.main(['--commit', S27_9]) == 1
    assert json.loads(capsys.readouterr().out)['mismatched'] == sorted(CHANGED_S27_10 | CHANGED_S27_11 | CHANGED_S27_12 | CHANGED_S27_13 | CHANGED_S27_14 | CHANGED_S27_15 | CHANGED_S27_16 | CHANGED_S27_17 | CHANGED_S27_18 | CHANGED_S27_19 | CHANGED_S27_20 | CHANGED_S27_21 | CHANGED_S27_22 | CHANGED_S27_23 | CHANGED_S27_24)
    assert pin_check.main(['--commit', S27_8]) == 1
    assert json.loads(capsys.readouterr().out)['mismatched'] == sorted(CHANGED_S27_9 | CHANGED_S27_10 | CHANGED_S27_11 | CHANGED_S27_12 | CHANGED_S27_13 | CHANGED_S27_14 | CHANGED_S27_15 | CHANGED_S27_16 | CHANGED_S27_17 | CHANGED_S27_18 | CHANGED_S27_19 | CHANGED_S27_20 | CHANGED_S27_21 | CHANGED_S27_22 | CHANGED_S27_23 | CHANGED_S27_24)
    assert pin_check.main(['--commit', S27_7]) == 1
    assert json.loads(capsys.readouterr().out)['mismatched'] == sorted(CHANGED_S27_8 | CHANGED_S27_9 | CHANGED_S27_10 | CHANGED_S27_11 | CHANGED_S27_12 | CHANGED_S27_13 | CHANGED_S27_14 | CHANGED_S27_15 | CHANGED_S27_16 | CHANGED_S27_17 | CHANGED_S27_18 | CHANGED_S27_19 | CHANGED_S27_20 | CHANGED_S27_21 | CHANGED_S27_22 | CHANGED_S27_23 | CHANGED_S27_24)
    assert pin_check.main(['--commit', S27_6]) == 1
    assert json.loads(capsys.readouterr().out)['mismatched'] == sorted(CHANGED_S27_7 | CHANGED_S27_8 | CHANGED_S27_9 | CHANGED_S27_10 | CHANGED_S27_11 | CHANGED_S27_12 | CHANGED_S27_13 | CHANGED_S27_14 | CHANGED_S27_15 | CHANGED_S27_16 | CHANGED_S27_17 | CHANGED_S27_18 | CHANGED_S27_19 | CHANGED_S27_20 | CHANGED_S27_21 | CHANGED_S27_22 | CHANGED_S27_23 | CHANGED_S27_24)
    assert pin_check.main(['--commit', S27_5]) == 1
    assert json.loads(capsys.readouterr().out)['mismatched'] == sorted(CHANGED_S27_6 | CHANGED_S27_7 | CHANGED_S27_8 | CHANGED_S27_9 | CHANGED_S27_10 | CHANGED_S27_11 | CHANGED_S27_12 | CHANGED_S27_13 | CHANGED_S27_14 | CHANGED_S27_15 | CHANGED_S27_16 | CHANGED_S27_17 | CHANGED_S27_18 | CHANGED_S27_19 | CHANGED_S27_20 | CHANGED_S27_21 | CHANGED_S27_22 | CHANGED_S27_23 | CHANGED_S27_24)
    assert pin_check.main(['--commit', S27_4]) == 1
    assert json.loads(capsys.readouterr().out)['mismatched'] == sorted(CHANGED_S27_5 | CHANGED_S27_6 | CHANGED_S27_7 | CHANGED_S27_8 | CHANGED_S27_9 | CHANGED_S27_10 | CHANGED_S27_11 | CHANGED_S27_12 | CHANGED_S27_13 | CHANGED_S27_14 | CHANGED_S27_15 | CHANGED_S27_16 | CHANGED_S27_17 | CHANGED_S27_18 | CHANGED_S27_19 | CHANGED_S27_20 | CHANGED_S27_21 | CHANGED_S27_22 | CHANGED_S27_23 | CHANGED_S27_24)
    assert pin_check.main(['--commit', S27_3]) == 1
    assert json.loads(capsys.readouterr().out)['mismatched'] == sorted(CHANGED_S27_4 | CHANGED_S27_5 | CHANGED_S27_6 | CHANGED_S27_7 | CHANGED_S27_8 | CHANGED_S27_9 | CHANGED_S27_10 | CHANGED_S27_11 | CHANGED_S27_12 | CHANGED_S27_13 | CHANGED_S27_14 | CHANGED_S27_15 | CHANGED_S27_16 | CHANGED_S27_17 | CHANGED_S27_18 | CHANGED_S27_19 | CHANGED_S27_20 | CHANGED_S27_21 | CHANGED_S27_22 | CHANGED_S27_23 | CHANGED_S27_24)
    assert pin_check.main(['--commit', S27_2]) == 1
    assert json.loads(capsys.readouterr().out)['mismatched'] == sorted(CHANGED_S27_3 | CHANGED_S27_4 | CHANGED_S27_5 | CHANGED_S27_6 | CHANGED_S27_7 | CHANGED_S27_8 | CHANGED_S27_9 | CHANGED_S27_10 | CHANGED_S27_11 | CHANGED_S27_12 | CHANGED_S27_13 | CHANGED_S27_14 | CHANGED_S27_15 | CHANGED_S27_16 | CHANGED_S27_17 | CHANGED_S27_18 | CHANGED_S27_19 | CHANGED_S27_20 | CHANGED_S27_21 | CHANGED_S27_22 | CHANGED_S27_23 | CHANGED_S27_24)
    assert pin_check.main(['--commit', S27_1]) == 1
    assert json.loads(capsys.readouterr().out)['mismatched'] == sorted(CHANGED_S27_2 | CHANGED_S27_3 | CHANGED_S27_4 | CHANGED_S27_5 | CHANGED_S27_6 | CHANGED_S27_7 | CHANGED_S27_8 | CHANGED_S27_9 | CHANGED_S27_10 | CHANGED_S27_11 | CHANGED_S27_12 | CHANGED_S27_13 | CHANGED_S27_14 | CHANGED_S27_15 | CHANGED_S27_16 | CHANGED_S27_17 | CHANGED_S27_18 | CHANGED_S27_19 | CHANGED_S27_20 | CHANGED_S27_21 | CHANGED_S27_22 | CHANGED_S27_23 | CHANGED_S27_24)
    assert pin_check.main(['--commit', S27]) == 1
    assert json.loads(capsys.readouterr().out)['mismatched'] == sorted(CHANGED_S27_1 | CHANGED_S27_2 | CHANGED_S27_3 | CHANGED_S27_4 | CHANGED_S27_5 | CHANGED_S27_6 | CHANGED_S27_7 | CHANGED_S27_8 | CHANGED_S27_9 | CHANGED_S27_10 | CHANGED_S27_11 | CHANGED_S27_12 | CHANGED_S27_13 | CHANGED_S27_14 | CHANGED_S27_15 | CHANGED_S27_16 | CHANGED_S27_17 | CHANGED_S27_18 | CHANGED_S27_19 | CHANGED_S27_20 | CHANGED_S27_21 | CHANGED_S27_22 | CHANGED_S27_23 | CHANGED_S27_24)
    assert pin_check.main(['--commit', S26]) == 1
    assert json.loads(capsys.readouterr().out)['mismatched'] == sorted(CHANGED_S27 | CHANGED_S27_2 | CHANGED_S27_3 | CHANGED_S27_4 | CHANGED_S27_5 | CHANGED_S27_6 | CHANGED_S27_7 | CHANGED_S27_8 | CHANGED_S27_9 | CHANGED_S27_10 | CHANGED_S27_11 | CHANGED_S27_12 | CHANGED_S27_13 | CHANGED_S27_14 | CHANGED_S27_15 | CHANGED_S27_16 | CHANGED_S27_17 | CHANGED_S27_18 | CHANGED_S27_19 | CHANGED_S27_20 | CHANGED_S27_21 | CHANGED_S27_22 | CHANGED_S27_23 | CHANGED_S27_24)
    assert pin_check.main(['--commit', S24]) == 1
    assert json.loads(capsys.readouterr().out)['mismatched'] == sorted(CHANGED_S26 | CHANGED_S27_2 | CHANGED_S27_7 | CHANGED_S27_8 | CHANGED_S27_9 | CHANGED_S27_10 | CHANGED_S27_11 | CHANGED_S27_12 | CHANGED_S27_13 | CHANGED_S27_14 | CHANGED_S27_15 | CHANGED_S27_16 | CHANGED_S27_17 | CHANGED_S27_18 | CHANGED_S27_19 | CHANGED_S27_20 | CHANGED_S27_21 | CHANGED_S27_22 | CHANGED_S27_23 | CHANGED_S27_24)
    # Preserve the original 12 S22 mismatches plus the new ones on S26/S27..S27.24.
    assert pin_check.main(['--commit', S22]) == 1
    value = json.loads(capsys.readouterr().out)
    assert value['result'] == pin_check.MISMATCH and value['registry_sha16'] == '4e3f868625a24084'
    old = {path for path, h in tool.S24_SOURCES.items() if not path.startswith('backend/trace/cj_trace/')
           and sha256(git_show(S22, path)).hexdigest() != h} | {
               path for path in tool.S24_SOURCES if path.startswith('backend/trace/cj_trace/')}
    assert len(old) == 12
    assert len(value['mismatched']) == 17 and value['mismatched'] == sorted(old | CHANGED_S26 | CHANGED_S27_2 | CHANGED_S27_7 | CHANGED_S27_8 | CHANGED_S27_9 | CHANGED_S27_10 | CHANGED_S27_11 | CHANGED_S27_12 | CHANGED_S27_13 | CHANGED_S27_14 | CHANGED_S27_15 | CHANGED_S27_16 | CHANGED_S27_17 | CHANGED_S27_18 | CHANGED_S27_19 | CHANGED_S27_20 | CHANGED_S27_21 | CHANGED_S27_22 | CHANGED_S27_23 | CHANGED_S27_24)
    assert 'backend/trace/cj_trace/recorder.py' in value['mismatched']


def test_the_pin_check_on_an_extracted_tree(pin_check, tmp_path, capsys):
    for path in tool.PINNED_SOURCES:
        (tmp_path / path).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / path).write_bytes((ROOT / path).read_bytes())
    assert pin_check.main(['--root', str(tmp_path)]) == 0
    assert json.loads(capsys.readouterr().out)['mismatched'] == []
    (tmp_path / 'backend/memory/cj_memory/runtime.py').write_bytes(b'x')
    (tmp_path / 'deploy/hk/checkpoint.py').unlink()
    (tmp_path / 'backend/run/cj_run/domain.py').parent.mkdir(parents=True, exist_ok=True)
    assert pin_check.main(['--root', str(tmp_path)]) == 1
    assert json.loads(capsys.readouterr().out)['mismatched'] == [
        'backend/memory/cj_memory/runtime.py', 'deploy/hk/checkpoint.py']


@pytest.mark.parametrize('argv', [[], ['--commit'], ['--root'], ['--commit', 'nonexistent-rev-zz'], ['--root', '/nonexistent-dir-zz'],
                                  ['--other', 'x'], ['--commit', S24, 'extra'], ['--commit', '--root']])
def test_the_pin_check_usage_errors(pin_check, argv, capsys):
    assert pin_check.main(argv) == 2
    assert capsys.readouterr().out == ''


def test_the_pinned_registry_constant_is_what_the_pin_check_reports_against(pin_check):
    assert pin_check.load_tool().PINNED_SOURCES['backend/storage-registry.json'] == tool.S27_15_REGISTRY_SHA256


@pytest.mark.parametrize('has_tables, spans, completions', [
    (False, 0, 0), (True, 0, 0), (True, 0, 1), (True, 3, 1)])
def test_authority_counts(has_tables, spans, completions):
    """Only synthetic SELECT results and hook statement text. No recovery or database."""
    from contextlib import nullcontext
    from unittest.mock import Mock

    target = 'business/memory-authoritative'
    plan = {'business/message': dict(domain_scope='scope', selection=dict(item_id='sample')),
            'business/trip-authoritative': dict(domain_scope='trip')}
    manifest = json.dumps(dict(source_refs=[], job_refs=[])).encode()

    def read(sql, args):
        result = Mock()
        if sql == select_tool.OPEN_PROPOSALS:
            result.fetchall.return_value = []
        elif sql == select_tool.MANIFEST:
            result.fetchone.return_value = (manifest,)
        elif sql == select_tool.EVENTS:
            result.fetchone.return_value = (0, 0)
        elif 'to_regclass' in sql:
            result.fetchone.return_value = (has_tables,)
        elif 'cj_memory_item_span' in sql:
            assert has_tables and args == ('scope', 'sample')
            result.fetchone.return_value = (spans,)
        elif 'cj_memory_deletion_record' in sql:
            assert has_tables and args == ('scope', 'operation', sha256(b'sample').hexdigest())
            result.fetchone.return_value = (completions,)
        else:
            result.fetchone.return_value = (0,)
        return result

    db = Mock()
    db.execute.side_effect = read
    planned, _ = select_tool._counts(db, json.dumps(plan).encode(), 'operation')
    expected = {'cj_memory_item_span': spans, 'cj_memory_deletion_record:complete': completions} if has_tables else {}
    assert planned[target] == dict(cj_memory_operation=0, cj_memory_item=0, cj_memory_source=0,
                                   cj_memory_erasure_manifest=0, **expected)

    # Read the real hook literals, forwarding them only to an in-memory mock.
    source = ROOT / 'backend/memory_withdrawal/cj_memory_withdrawal/item_cleanup.py'
    statements = [n.value for n in ast.walk(ast.parse(source.read_text())) if isinstance(n, ast.Constant)
                  and isinstance(n.value, str) and n.value.startswith(('DELETE FROM cj_memory_item_span ',
                                                                      'UPDATE cj_memory_deletion_record '))]
    assert len(statements) == 2
    cursor = Mock(description=None)
    store = Mock()
    store.transaction.return_value = nullcontext(cursor)
    tally = tool.Tally()
    tally.attach(store)
    tally.target = target
    with store.transaction('operation') as counted:
        if has_tables:
            for statement in statements:
                cursor.rowcount = spans if 'cj_memory_item_span' in statement else completions
                counted.execute(statement)
        assert tally.counts == {}
    assert tally.counts.get(target, {}) == expected
    # Hold the seven unrelated targets at identical zero counts.
    planned = {name: planned[target] if name == target else {} for name in tool.COUNTED}
    actions = dict.fromkeys(tool.COUNTED, 'advance')
    assert tool.counts_match(planned, tally.counts, actions) is True
    for name, value in expected.items():
        changed = {**planned, target: {**planned[target], name: value + 1}}
        assert tool.counts_match(changed, tally.counts, actions) is False
    assert tool.counts_match(planned, tally.counts, {target: 'reconcile'}) is None
