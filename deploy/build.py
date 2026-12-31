"""Build with an explicit source-only context, never workspace secrets or logs."""
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]


SUFFIXES=('.py','.sql','.json','.md','.toml','.lock','.yaml','.conf','.Dockerfile')
# Runtime data the image reads whose suffix is not in SUFFIXES, allowed by exact path only (#2632 follow-up:
# without it formal_signin.common_passwords() raised FileNotFoundError in the image, and a worker with the
# password method would refuse to start). deploy/hk host files (*.service, *.timer, *.sh, Caddyfile, *.example)
# are installed on the host by host-files.py from a source checkout, never from the image, and stay out.
RUNTIME_DATA=frozenset({'backend/auth/cj_auth/common_passwords.txt'})
ALLOWED_DOMAIN_DIRS=frozenset({
    'accessibility-senior-and-solo-travel','attractions-booking-master','care-and-wellness',
    'community-and-pitfalls','corridors-and-decisions','events-cruise-gba',
    'experiences-nightlife-family','food-and-allergens','living-and-expat-ops',
    'payments-tax-refund-and-shopping','policies-and-safety','services-and-channels',
    'sourcing-and-trade-fairs','transit-hubs-and-ports-240h','transport','winter-ski-and-outdoor',
})


def exported(path):
    """Whether a committed blob at this repository path belongs in the build context."""
    path=Path(path)
    if any(part.startswith('.') or part in ('evidence','private-pg','tests','release-tools') for part in path.parts):
        return False
    if path.parts[:2]==('knowledge','places'):
        if path.parts[:3]==('knowledge','places','i18n'):
            return len(path.parts)==4 and path.name.endswith('.v1.json')
        return len(path.parts)==3 and (path.name.endswith('.v1.json') or path.name=='city-boxes.amap.json')
    if path.parts[:2]==('knowledge','sourcing'):
        return len(path.parts)==3 and path.name.endswith('.v1.json')
    if path.parts[:2]==('knowledge','audio-guides'):
        return len(path.parts)==3 and path.name.endswith('.v1.json')
    if path.parts[:2]==('knowledge','domains'):
        if len(path.parts)==3:
            return path.name in ('index.v1.json','schema.json','domainlib.py')
        return len(path.parts)==4 and path.parts[2] in ALLOWED_DOMAIN_DIRS and path.name.endswith('.v1.json')
    return path.suffix in SUFFIXES or path.name=='Dockerfile' or path.as_posix() in RUNTIME_DATA


def source_context(root, destination,revision='HEAD'):
    entries=subprocess.check_output(['git','ls-tree','-rz',revision,'--',
        'pyproject.toml','uv.lock','backend','scripts','deploy',
        'eval/optimization/cases.v2.json','eval/optimization/score_v2.py','tooling/optimization/uv.lock',
        'eval/lio_simulated_user/__init__.py','eval/lio_simulated_user/core.py',
        'eval/lio_simulated_user/runner.py','eval/lio_simulated_user/profiles.v1.json',
        'contracts/ui/AnswerBlock-v2.schema.json',
        'contracts/ui/place-thumbs.v1.json',
        'knowledge/visitor/entries','knowledge/places','knowledge/attractions/booking-rules.v1.json',
        'knowledge/sourcing','knowledge/domains','knowledge/audio-guides'],cwd=root).split(b'\0')
    exported_directories={destination}
    for entry in entries:
        if not entry:continue
        metadata,raw_path=entry.split(b'\t',1)
        mode,kind,oid=metadata.split()
        path=Path(raw_path.decode())
        if mode not in (b'100644',b'100755') or kind!=b'blob' or not exported(path):
            continue
        target=destination/path
        if target.parent not in exported_directories:
            target.parent.mkdir(parents=True,exist_ok=True)
            for directory in target.parents:
                if directory in exported_directories:break
                directory.chmod(0o755)
                exported_directories.add(directory)
        # The context root stays private. Copied public blobs must be
        # readable by the image runtime user regardless of the build umask.
        target.write_bytes(subprocess.check_output(['git','cat-file','blob',oid.decode()],cwd=root))
        target.chmod(0o644)


def main():
    revision=subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip()
    print('BUILD_SOURCE_COMMIT='+revision,flush=True)
    with tempfile.TemporaryDirectory(prefix='g2c-build-') as directory:
        source_context(ROOT,Path(directory),revision)
        import os
        uid=os.getuid()
        if uid in (0,999):raise ValueError('runtime uid must be separate from database/operator uid')
        subprocess.run(['docker','build','-f',str(Path(directory)/'deploy/postgres.Dockerfile'),
                        '--build-arg','CJ_RUNTIME_UID='+str(uid),'--label','org.opencontainers.image.revision='+revision,
                        '-t','g2c-m4-postgres:current',directory],check=True)
        subprocess.run(['docker', 'build', '-f', str(Path(directory) / 'deploy/Dockerfile'),
                        '--label','org.opencontainers.image.revision='+revision,'-t', 'g2c-m4-local:current', directory], check=True)


if __name__ == '__main__':
    main()
