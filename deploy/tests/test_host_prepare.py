"""host-prepare.sh guards (#1752 G1): the operator names the host, and the hard ceiling follows the authorization."""
from datetime import datetime
import json
from pathlib import Path
import re
import subprocess

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / 'deploy/hk/host-prepare.sh'
DEADLINES = ROOT / 'backend/usage/cj_usage/authorization_deadlines.json'


def test_script_parses():
    subprocess.run(['bash', '-n', str(SCRIPT)], check=True)


def test_host_is_named_by_the_operator_not_hard_coded():
    text = SCRIPT.read_text()
    assert '$(hostname) == "${CJ_PREPARE_HOSTNAME:?expected host name required}"' in text
    assert 'iZj6c3ldt64bg18flzpr7hZ' not in text


def test_ceiling_equals_hk_demo_deadline():
    text = SCRIPT.read_text()
    ceilings = re.findall(r'"\$now" -lt (\d+) ', text)
    deadline = json.loads(DEADLINES.read_text())['deadlines']['hk_demo']
    assert ceilings == [str(int(datetime.fromisoformat(deadline).timestamp()))]
    assert '"$now" -lt "$trial_end"' in text
