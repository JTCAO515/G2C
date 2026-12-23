"""Resilience tests for deploy/hk/backup.py stale-day EXPORTED and partial EXPORT_INTENT recovery."""
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import json

import pytest

from deploy.hk import backup, checkpoint, oss_backup


def _setup(tmp_path, monkeypatch, initial_state):
    control = tmp_path / 'control'
    control.mkdir()
    root = tmp_path / 'backups'
    root.mkdir()
    (control / 'daily.json').touch()
    monkeypatch.setenv('CJ_DEPLOY_CONTROL', str(control))
    monkeypatch.setenv('CJ_BETA_BACKUP_ROOT', str(root))
    monkeypatch.setattr(backup, 'authorization', lambda: None)
    monkeypatch.setattr(backup, 'load_secret_environment', lambda role: None)
    saved = dict(initial_state)

    @contextmanager
    def lock(path):
        assert path == root
        yield

    monkeypatch.setattr(checkpoint, 'lock', lock)
    monkeypatch.setattr(checkpoint, 'verified', lambda _: dict(saved))
    monkeypatch.setattr(checkpoint, 'atomic', lambda path, value: saved.update(value))
    return control, root, saved


def _yesterday():
    return (datetime.now(timezone.utc) - timedelta(days=1)).strftime('%Y%m%d')


def _today():
    return datetime.now(timezone.utc).strftime('%Y%m%d')


def test_stale_day_exported_completes_upload_but_exits_nonzero(tmp_path, monkeypatch, capsys):
    stale_day = _yesterday()
    initial = dict(version='g2c-beta-daily.1', day=stale_day, previous=None, state='EXPORTED')
    _, root, saved = _setup(tmp_path, monkeypatch, initial)
    uploaded = []

    def upload(package, journal):
        uploaded.append(package)
        return {'database.dump': 'HEAD_CONFIRMED', 'manifest.json': 'HEAD_CONFIRMED'}

    monkeypatch.setattr(oss_backup, 'upload_package', upload)
    with pytest.raises(SystemExit) as stop:
        backup.main([])
    assert stop.value.code == backup.STALE_DAY_EXIT
    assert uploaded == [root / stale_day]
    assert saved == dict(version='g2c-beta-daily.1', day=stale_day, previous=None, state='COMPLETE')
    captured = capsys.readouterr()
    assert 'ALERT beta_backup_completed_stale_day' in captured.err
    payload = json.loads(captured.out)
    assert payload['status'] == 'COMPLETE_STALE_DAY'
    assert payload['day'] == stale_day
    assert payload['expected_day'] == _today()


def test_stale_day_readonly_complete_exits_nonzero(tmp_path, monkeypatch, capsys):
    stale_day = _yesterday()
    initial = dict(version='g2c-beta-daily.1', day=stale_day, previous=None, state='EXPORTED')
    _, root, saved = _setup(tmp_path, monkeypatch, initial)

    def upload(package, journal):
        saved['state'] = 'COMPLETE'
        return {'database.dump': 'HEAD_CONFIRMED'}

    monkeypatch.setattr(oss_backup, 'upload_package', upload)
    with pytest.raises(SystemExit) as stop:
        backup.main([])
    assert stop.value.code == backup.STALE_DAY_EXIT
    captured = capsys.readouterr()
    assert 'ALERT beta_backup_completed_stale_day' in captured.err
    assert json.loads(captured.out)['status'] == 'COMPLETE_STALE_DAY'


def test_partial_export_intent_same_day_is_quarantined_and_reexported(tmp_path, monkeypatch, capsys):
    today = _today()
    initial = dict(version='g2c-beta-daily.1', day=today, previous=None, state='EXPORT_INTENT')
    control, root, saved = _setup(tmp_path, monkeypatch, initial)
    partial = root / today
    partial.mkdir()
    (partial / 'database.dump').write_bytes(b'half-written')
    exported = []

    def fake_export(destination, ctrl, base=None):
        assert not destination.exists()
        assert ctrl == control
        exported.append(destination)
        destination.mkdir()
        (destination / 'manifest.json').write_text('{}')

    synced = []
    monkeypatch.setattr(checkpoint.local, 'sync_directory', lambda p: synced.append(p))
    monkeypatch.setattr(backup, 'daily_base', lambda ctrl, r, prev: None)
    monkeypatch.setattr(checkpoint, 'export', fake_export)
    monkeypatch.setattr(oss_backup, 'upload_package', lambda pkg, journal: {'database.dump': 'PUT_OK'})
    assert backup.run() == 'COMPLETE'
    assert synced == [root]
    assert exported == [root / today]
    assert saved['state'] == 'COMPLETE' and saved['day'] == today
    quarantined = [p for p in root.iterdir() if p.name.startswith(f'{today}.partial-')]
    assert len(quarantined) == 1 and (quarantined[0] / 'database.dump').read_bytes() == b'half-written'
    captured = capsys.readouterr()
    assert 'ALERT beta_backup_partial_export_quarantined' in captured.err
    assert json.loads(captured.out)['status'] == 'COMPLETE'


def test_partial_export_intent_stale_day_is_quarantined_and_advances_to_today(tmp_path, monkeypatch, capsys):
    yesterday = _yesterday()
    today = _today()
    initial = dict(version='g2c-beta-daily.1', day=yesterday, previous='20261201', state='EXPORT_INTENT')
    control, root, saved = _setup(tmp_path, monkeypatch, initial)
    partial = root / yesterday
    partial.mkdir()
    exported = []

    def fake_export(destination, ctrl, base=None):
        exported.append((destination, base))
        destination.mkdir()

    monkeypatch.setattr(checkpoint.local, 'sync_directory', lambda p: None)
    monkeypatch.setattr(backup, 'daily_base', lambda ctrl, r, prev: prev)
    monkeypatch.setattr(checkpoint, 'export', fake_export)
    monkeypatch.setattr(oss_backup, 'upload_package', lambda pkg, journal: {'database.dump': 'PUT_OK'})
    assert backup.run() == 'COMPLETE'
    assert exported == [(root / today, '20261201')]
    assert saved == dict(version='g2c-beta-daily.1', day=today, previous='20261201', state='COMPLETE')
    assert any(p.name.startswith(f'{yesterday}.partial-') for p in root.iterdir())
    assert 'ALERT beta_backup_partial_export_quarantined' in capsys.readouterr().err


def test_export_intent_with_unverified_manifest_still_fails_closed(tmp_path, monkeypatch):
    today = _today()
    initial = dict(version='g2c-beta-daily.1', day=today, previous=None, state='EXPORT_INTENT')
    control, root, saved = _setup(tmp_path, monkeypatch, initial)
    package = root / today
    package.mkdir()
    (package / 'manifest.json').write_text('{}')
    (package / 'database.dump').write_bytes(b'abc')

    def verified(path):
        if path == control / 'daily.json':
            return dict(saved)
        if path == package / 'manifest.json':
            return {'dump_sha256': 'expected-sha'}
        return {'dump_sha256': 'different-sha'}

    monkeypatch.setattr(checkpoint, 'verified', verified)
    with pytest.raises(ValueError, match='original_checkpoint_unknown'):
        backup.run()
    assert package.exists() and saved['state'] == 'EXPORT_INTENT'


def test_export_intent_symlink_package_still_fails_closed(tmp_path, monkeypatch):
    today = _today()
    initial = dict(version='g2c-beta-daily.1', day=today, previous=None, state='EXPORT_INTENT')
    _, root, saved = _setup(tmp_path, monkeypatch, initial)
    target = tmp_path / 'elsewhere'
    target.mkdir()
    (root / today).symlink_to(target)
    with pytest.raises(ValueError, match='original_checkpoint_unknown'):
        backup.run()
    assert saved['state'] == 'EXPORT_INTENT'


def test_export_intent_dangling_manifest_symlink_fails_closed(tmp_path, monkeypatch):
    today = _today()
    initial = dict(version='g2c-beta-daily.1', day=today, previous=None, state='EXPORT_INTENT')
    control, root, saved = _setup(tmp_path, monkeypatch, initial)
    package = root / today
    package.mkdir()
    (package / 'manifest.json').symlink_to(tmp_path / 'missing-manifest.json')
    exported = []
    monkeypatch.setattr(checkpoint, 'export', lambda *a, **kw: exported.append(a))

    def verified(path):
        if path == control / 'daily.json':
            return dict(saved)
        raise ValueError('dangling_manifest_refused')

    monkeypatch.setattr(checkpoint, 'verified', verified)
    with pytest.raises(ValueError, match='dangling_manifest_refused'):
        backup.run()
    assert not exported
    assert package.exists() and saved['state'] == 'EXPORT_INTENT'


def test_backup_root_symlink_fails_closed(tmp_path, monkeypatch):
    real_root = tmp_path / 'real-backups'
    real_root.mkdir()
    link_root = tmp_path / 'link-backups'
    link_root.symlink_to(real_root)
    control = tmp_path / 'control'
    control.mkdir()
    monkeypatch.setenv('CJ_DEPLOY_CONTROL', str(control))
    monkeypatch.setenv('CJ_BETA_BACKUP_ROOT', str(link_root))
    monkeypatch.setattr(backup, 'authorization', lambda: None)
    with pytest.raises(ValueError, match='original_checkpoint_unknown'):
        backup.run()


def test_export_intent_stale_day_with_valid_manifest_promotes_and_exits_nonzero(tmp_path, monkeypatch, capsys):
    stale_day = _yesterday()
    initial = dict(version='g2c-beta-daily.1', day=stale_day, previous=None, state='EXPORT_INTENT')
    control, root, saved = _setup(tmp_path, monkeypatch, initial)
    package = root / stale_day
    package.mkdir()
    (package / 'manifest.json').write_text('{}')
    (package / 'database.dump').write_bytes(b'data')

    def verified(path):
        if path == control / 'daily.json':
            return dict(saved)
        return {'dump_sha256': 'same-sha'}

    @contextmanager
    def operator():
        yield object(), None

    monkeypatch.setattr(checkpoint, 'verified', verified)
    monkeypatch.setattr(checkpoint.local, 'checksum', lambda p: 'same-sha')
    monkeypatch.setattr(checkpoint, 'operator', operator)
    monkeypatch.setattr(checkpoint, 'require_release', lambda conn, ctrl: None)
    monkeypatch.setattr(oss_backup, 'upload_package', lambda pkg, journal: {'database.dump': 'HEAD_CONFIRMED'})
    with pytest.raises(SystemExit) as stop:
        backup.main([])
    assert stop.value.code == backup.STALE_DAY_EXIT
    assert saved['state'] == 'COMPLETE' and saved['day'] == stale_day
    assert json.loads(capsys.readouterr().out)['status'] == 'COMPLETE_STALE_DAY'
