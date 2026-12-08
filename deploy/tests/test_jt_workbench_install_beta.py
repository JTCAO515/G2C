"""A workbench reinstall keeps the external beta overlay and its approved origin (#1883)."""
from pathlib import Path
import subprocess

import pytest

ROOT = Path(__file__).resolve().parents[2]
INSTALL = ROOT / 'deploy/hk/jt-workbench/install.sh'
ORIGIN = 'https://beta-admin.go2china.space'


def section(text, start, end):
    head = text.index(start)
    return text[head:text.index(end, head)]


def reinstall(tmp_path, *, images=None, snapshot_dir=False, symlink=False):
    """Run the overlay decision and the images.env rewrite exactly as install.sh has them."""
    text = INSTALL.read_text()
    decide = section(text, '# External beta page (#1883)', '# Prepare files')
    rewrite = section(text, "printf 'JT_WORKBENCH_IMAGE=", '# Add only the dedicated database')
    home, bundle = tmp_path / 'home', tmp_path / 'bundle'
    home.mkdir()
    bundle.mkdir()
    (bundle / 'compose.external-beta.yaml').write_text('services: {}\n')
    if images is not None:
        (home / 'images.env').write_text(images)
    if snapshot_dir:
        (home / 'beta-read').mkdir()
    if symlink:
        (tmp_path / 'elsewhere').mkdir()
        (home / 'beta-read').symlink_to(tmp_path / 'elsewhere')
    script = (f'set -euo pipefail\nhome={home}\nbundle={bundle}\nhost_bundle=/host\n'
              f'image=jt-workbench:new\nbackup_image=sha256:{"b" * 64}\n{decide}{rewrite}'
              'printf "%s\\n" "${compose_files[@]}"\n')
    result = subprocess.run(['bash', '-c', script], capture_output=True, text=True)
    env = (home / 'images.env').read_text() if (home / 'images.env').exists() else None
    return result.returncode, result.stdout.split(), env


def test_first_install_uses_the_base_composition_only(tmp_path):
    code, files, env = reinstall(tmp_path)
    assert code == 0 and files == ['-f', '/host/compose.yaml']
    assert 'BETA' not in env


def test_reinstall_reapplies_overlay_and_keeps_the_approved_origin(tmp_path):
    previous = f'JT_WORKBENCH_IMAGE=jt-workbench:old\nJT_WORKBENCH_BETA_FRONTEND_ORIGIN={ORIGIN}\n'
    code, files, env = reinstall(tmp_path, images=previous, snapshot_dir=True)
    assert code == 0
    assert files == ['-f', '/host/compose.yaml', '-f', '/host/compose.external-beta.yaml']
    assert env.splitlines() == ['JT_WORKBENCH_IMAGE=jt-workbench:new', f'JT_WORKBENCH_BACKUP_IMAGE=sha256:{"b" * 64}',
                                f'JT_WORKBENCH_BETA_FRONTEND_ORIGIN={ORIGIN}']


def test_snapshot_directory_alone_enables_the_overlay_without_a_frontend(tmp_path):
    code, files, env = reinstall(tmp_path, images='JT_WORKBENCH_IMAGE=jt-workbench:old\n', snapshot_dir=True)
    assert code == 0 and files[-1] == '/host/compose.external-beta.yaml' and 'BETA' not in env


@pytest.mark.parametrize('case', ('origin-without-overlay', 'symlinked-snapshot-dir', 'foreign-origin', 'two-origins',
                                  'workbench-origin'))
def test_inconsistent_beta_configuration_stops_before_any_change(tmp_path, case):
    origin = f'JT_WORKBENCH_BETA_FRONTEND_ORIGIN={ORIGIN}\n'
    images, snapshot_dir, symlink = {
        'origin-without-overlay': (origin, False, False),
        'symlinked-snapshot-dir': (origin, False, True),
        'foreign-origin': ('JT_WORKBENCH_BETA_FRONTEND_ORIGIN=https://beta-admin.vercel.app\n', True, False),
        'two-origins': (origin + origin.replace('beta-admin', 'other'), True, False),
        'workbench-origin': ('JT_WORKBENCH_BETA_FRONTEND_ORIGIN=https://jtadmin.go2china.space\n', True, False),
    }[case]
    code, files, env = reinstall(tmp_path, images=images, snapshot_dir=snapshot_dir, symlink=symlink)
    assert code != 0 and files == [] and env == images


def test_install_ships_the_overlay_and_runs_every_compose_command_through_it():
    text = INSTALL.read_text()
    assert 'for file in compose.yaml compose.external-beta.yaml ' in text
    assert 'compose() { docker compose --env-file "$home/images.env" "${compose_files[@]}" "$@"; }' in text
    assert text.count('docker compose') == 1
