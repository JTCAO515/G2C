"""#2516: the worker pool line hand-added on the Hong Kong host stays recorded in compose.local-pg.yaml."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def worker_block():
    text = (ROOT / 'deploy/hk/compose.local-pg.yaml').read_text()
    start = text.index('\n  worker:\n')
    end = text.index('\n  migrate:\n', start)
    return text[start:end]


def test_worker_keeps_the_host_pool_size_line():
    block = worker_block()
    assert '\n    environment:\n      CJ_BETA_DB_POOL_SIZE: "8"\n' in block
    # The other services' local-pg overrides stay volume-only.
    rest = (ROOT / 'deploy/hk/compose.local-pg.yaml').read_text().replace(block, '')
    assert 'environment:' not in rest


def test_perf_rig_worker_drops_the_host_pool_line():
    # The rig stacks compose.local-pg.yaml too; its worker environment must replace (not merge) that map, so the
    # rig's own CJ_BETA_DB_POOL_SIZE from .rig/common.env (RIG_POOL) still decides.
    text = (ROOT / 'perf/compose.override.yaml').read_text()
    worker = text[text.index('\n  worker:\n'):text.index('\n  caddy:\n')]
    assert '\n    environment: !override\n' in worker
    assert '      CJ_BETA_DB_POOL_SIZE:' not in worker


def test_worker_mounts_the_signin_admin_socket_directory_and_only_the_worker_does():
    # #1883 user admin P2: the worker serves admin.sock there; nothing else in the CJ composition sees it.
    text = (ROOT / 'deploy/hk/compose.local-pg.yaml').read_text()
    assert worker_block().endswith('\n      - /srv/g2c-beta/signin-admin-socket:/run/g2c-signin-admin')
    assert text.count('signin-admin-socket:') == 1
