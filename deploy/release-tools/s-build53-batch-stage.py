"""Bind the original host deployer to the reviewed S26 batch and its actual predecessor."""
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import runpy
import subprocess
import sys

CODE = Path(__file__).resolve().parent
# Private state (gates, evidence, logs, tokens) stays outside the repository; see README.md.
STATE = Path(os.environ.get('G2C_RELEASE_STATE', '~/.local/share/g2c/b-server-smoke-20261118')).expanduser().resolve()
OPERATOR=CODE / 'hk-operator.py'


def evidence(source):
    prefix=STATE/('release-20261119-'+source[:8])
    local=json.loads(prefix.with_name(prefix.name+'-evidence.json').read_bytes())
    remote=json.loads(prefix.with_name(prefix.name+'-hk-identity.json').read_bytes())
    proof=prefix.with_name(prefix.name+'-image-proof.stdout').read_bytes()
    assert local['source']==remote['source']==source and remote['local_image']==local['image']
    assert remote['config_equal'] and remote['layers_equal'] and json.loads(proof)==local['local']
    return local,remote['image'],sha256(proof).hexdigest()


def main():
    if sys.flags.optimize:
        raise SystemExit('release checks require Python assertions')
    phase,source,previous,run=sys.argv[1:]
    assert phase in ('stage-permanent','write-gate','readback')
    assert all(re.fullmatch('[a-f0-9]{40}',value) for value in (source,previous)) and source!=previous
    assert re.fullmatch(r'b-smoke-20261118-[2-9][0-9]',run)
    assert subprocess.check_output(['git','rev-parse','HEAD'],text=True).strip()==source
    if previous != '88ee21d496e924646c2bf73fdfa00e37ed7d6b7f':
        raise SystemExit('S26 requires the reviewed S25.1 predecessor')
    local,image,digest=evidence(source)
    _,previous_image,_=evidence(previous)
    ops=runpy.run_path(str(OPERATOR))
    if phase=='write-gate':
        now=datetime.now(timezone.utc)
        raw=json.dumps(dict(local['primary'],image_id=image,previous_source=previous,previous_image_id=previous_image,
           starts_at=now.isoformat(timespec='microseconds'),ends_at=(now+timedelta(minutes=29)).isoformat(timespec='microseconds'),
           authority='JT 2026-12-21 Build 102 HK Beta S26, #3436/7902955122',
           reason='Preflight and smoke for the reviewed 72 to 76 step, after backup, rehearsal, review, CI and notice',
           source_bytes_equal=True,imported_source_bytes_equal=True,hk_image_proof_sha256=digest,
           related_reviews=local['related']),sort_keys=True).encode()
        ops['save'](STATE/(run+'-forward-gate.json'),raw)
        ops['safe_upload'](ops['ROOT']+'/probes/'+run+'/forward-gate.json',raw)
        print(json.dumps({k:json.loads(raw)[k] for k in ('starts_at','ends_at','source','previous_source')}))
        return 0
    driver=ops['main']
    driver.__globals__.update(OLD=previous,OLD_IMAGE=previous_image,NEW=source,NEW_IMAGE=image,
                               WORKTREE=Path.cwd(),GATE_WORKTREE=Path.cwd())
    sys.argv=[sys.argv[0],run,phase]
    if phase=='stage-permanent':
        sys.argv+=['--release-head',source]
    return driver()

if __name__=='__main__':
    raise SystemExit(main())
