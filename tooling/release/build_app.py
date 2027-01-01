"""Archive, check, export and upload a Go2China TestFlight build (#1760).

Generalises the build-57 release script. The flags come from app_flags.json, the same list CI
builds with every flag on (#1762), so a release and CI cannot disagree about which flags exist.

Usage (run outside the command sandbox: xcodebuild and git write outside the checkout):
  python3 tooling/release/build_app.py archive SHA --record-dir DIR [--work-dir DIR] [--rehearsal]
  python3 tooling/release/build_app.py verify-archive --record-dir DIR
  python3 tooling/release/build_app.py export --record-dir DIR
  python3 tooling/release/build_app.py verify-ipa --record-dir DIR
  python3 tooling/release/build_app.py upload --record-dir DIR
  python3 tooling/release/build_app.py check-app APP [--all-flags]
  python3 tooling/release/build_app.py simulator --derived-data DIR   (CI, #1762)

SHA must be a main commit whose push CI passed. Build, previous build, marketing version and the
flags turned on come from release in app_flags.json. --record-dir keeps the commands, logs and
verification results of one build (outside the repository); --work-dir holds the source checkout,
archive and IPA (default: $TMPDIR/g2c-app-build<N>). --rehearsal makes a build that may not upload:
the release-notes check is reported instead of enforced, and upload refuses.
upload runs once and refuses if a result already exists.
simulator builds the Beta configuration for the iOS Simulator with every flag on, unsigned, then
runs check-app on the result: code behind G2C_DEMO_BETA and every flag's Info.plist entry are
compiled and checked on each pull request, not first at release.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import plistlib
import re
import subprocess
import sys
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[2]
MANIFEST_REL = 'tooling/release/app_flags.json'
MANIFEST = Path(__file__).resolve().with_name('app_flags.json')
NOTES = 'ios/Modules/CJShell/Sources/CJLioUser/Resources/LioBuildUpdates.v1.json'
REPO = 'JTCAO515/G2C'
TEAM = 'NLD68762GG'
BUNDLE_ID = 'space.go2china.app'
WIDGET_BUNDLE_ID = 'space.go2china.app.widgets'
BETA_API = b'https://api-beta.go2china.space'
APPSTORE_API = b'https://api.go2china.space'
APPSTORE_FORBIDDEN_FLAGS = frozenset({
    'G2C_COMMERCE_PREVIEW_MODE_ENABLED',
    'G2C_CHAT_REVIEW_CONSENT_ENABLED',
    'G2C_COMMERCE_ESIM_ENABLED',
    'G2C_COMMERCE_HOTEL_ENABLED',
    'G2C_TRIP_PASS_STORE_ENABLED',
    'G2C_VOICE_LENS_2_ENABLED',
    'G2C_VOICE_REALTIME_2_ENABLED',
    'G2C_VISUAL_LIVE_LENS_ENABLED',
})
REQUIRED_USAGE_KEYS = (
    'NSMicrophoneUsageDescription',
    'NSSpeechRecognitionUsageDescription',
    'NSCameraUsageDescription',
    'NSLocationWhenInUseUsageDescription',
    'NSPhotoLibraryUsageDescription',
    'NSPhotoLibraryAddUsageDescription',
    'NSAlarmKitUsageDescription',
)
# RS-1 (#2161): Info.plist's UILaunchScreen reads its image from this build setting. A build that turns
# the launch flag on also names the seal, so the system launch screen and the first SwiftUI frame match.
LAUNCH_FLAG, LAUNCH_SETTING, LAUNCH_IMAGE = 'G2C_RD_LAUNCH_ENABLED', 'G2C_RD_LAUNCH_IMAGE', 'LaunchSeal'


class ReleaseError(Exception):
    pass


def require(condition, message):
    if not condition:
        raise ReleaseError(message)


def file_sha256(path):
    """Stream-compute lowercase hex SHA-256 of a file."""
    digest = hashlib.sha256()
    with Path(path).open('rb') as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def single_ipa(directory):
    """Return the unique .ipa inside directory, failing closed on 0 or >1 matches."""
    ipas = sorted(Path(directory).glob('*.ipa'))
    require(len(ipas) == 1, f'expected exactly one .ipa in {directory}, found {len(ipas)}')
    return ipas[0]


def archive_app_digest(archive_path):
    """Deterministic SHA-256 over the archived .app bundle contents to detect archive tampering."""
    apps_dir = Path(archive_path) / 'Products/Applications'
    require(apps_dir.is_dir(), f'archived Applications directory missing: {apps_dir}')
    files = sorted(p for p in apps_dir.rglob('*') if p.is_file())
    require(files, f'no files found inside archived app under {apps_dir}')
    digest = hashlib.sha256()
    for path in files:
        rel = path.relative_to(apps_dir).as_posix().encode('utf-8')
        digest.update(rel + b'\0' + file_sha256(path).encode('ascii') + b'\n')
    return digest.hexdigest()


def validate_manifest(manifest):
    flags = manifest['flags']
    settings = [f['setting'] for f in flags]
    keys = [f['plist'] for f in flags]
    require(len(set(settings)) == len(settings) and len(set(keys)) == len(keys), 'duplicate flag in app_flags.json')
    require(all(re.fullmatch(r'G2C_[A-Z0-9_]+_ENABLED', s) for s in settings), 'flag settings are G2C_*_ENABLED')
    require(all(re.fullmatch(r'G2C[A-Za-z0-9]+Enabled', k) for k in keys), 'flag Info.plist keys are G2C*Enabled')
    release = manifest['release']
    on = release['on']
    require(len(set(on)) == len(on) and set(on) <= set(settings), 'release.on names flags that are not listed')
    require(isinstance(release['build'], int) and isinstance(release['previous'], int)
            and release['previous'] < release['build'], 'release.previous must be below release.build')
    if 'appstore' in manifest:
        appstore = manifest['appstore']
        appstore_on = appstore['on']
        require(len(set(appstore_on)) == len(appstore_on) and set(appstore_on) <= set(settings),
                'appstore.on names flags that are not listed')
        forbidden_present = sorted(set(appstore_on) & APPSTORE_FORBIDDEN_FLAGS)
        require(not forbidden_present,
                f'appstore.on contains forbidden App Store flags: {forbidden_present}')
        require(appstore.get('marketing_version') == '1.0.0',
                f"appstore.marketing_version must be '1.0.0', got {appstore.get('marketing_version')!r}")
        require(appstore.get('storefront_policy') == 'overseas_excluding_mainland_china',
                'appstore.storefront_policy must be overseas_excluding_mainland_china')
        require('CHN' in (appstore.get('excluded_storefronts') or []),
                'appstore.excluded_storefronts must exclude CHN (Mainland China)')
    return manifest


def load_manifest(path=MANIFEST):
    return validate_manifest(json.loads(Path(path).read_text(encoding='utf-8')))


def load_manifest_from_sha(sha, cwd=ROOT):
    """Load and validate app_flags.json directly from the target commit SHA (never dirty working tree)."""
    require(re.fullmatch(r'[0-9a-f]{40}', sha), 'give the full 40-character source SHA')
    try:
        raw = out('git', 'show', f'{sha}:{MANIFEST_REL}', cwd=cwd)
    except subprocess.CalledProcessError as exc:
        raise ReleaseError(f'failed to read {MANIFEST_REL} from commit {sha}: {exc}') from exc
    return validate_manifest(json.loads(raw))


def appstore_expected_flags(manifest):
    """Info.plist key -> expected value for App Store v1.0 release."""
    on = set(manifest['appstore']['on'])
    return {f['plist']: 'YES' if f['setting'] in on else '' for f in manifest['flags']}


def appstore_flag_build_settings(manifest):
    """xcodebuild arguments for every flag in the App Store v1.0 release."""
    on = set(manifest['appstore']['on'])
    return [f"{f['setting']}={'YES' if f['setting'] in on else 'NO'}" for f in manifest['flags']]


def appstore_archive_command(manifest, archive, derived, packages):
    appstore = manifest['appstore']
    return ['xcodebuild', 'archive', '-project', 'ios/CJProbeApp.xcodeproj', '-scheme', 'G2CAppStore',
            '-configuration', 'AppStore', '-destination', 'generic/platform=iOS', '-derivedDataPath', str(derived),
            '-clonedSourcePackagesDirPath', str(packages), '-onlyUsePackageVersionsFromResolvedFile',
            '-archivePath', str(archive), f"CURRENT_PROJECT_VERSION={appstore['build']}",
            f"MARKETING_VERSION={appstore['marketing_version']}", f'DEVELOPMENT_TEAM={TEAM}',
            'CODE_SIGN_STYLE=Automatic', 'CODE_SIGN_IDENTITY=Apple Development',
            *appstore_flag_build_settings(manifest),
            f"{LAUNCH_SETTING}={LAUNCH_IMAGE if LAUNCH_FLAG in appstore['on'] else ''}"]


def inspect_appstore_app(app, manifest):
    """Fail-closed checks for a built G2CAppStore v1.0 .app bundle."""
    info = plistlib.loads((app / 'Info.plist').read_bytes())
    expected = appstore_expected_flags(manifest)
    result = {
        'bundle_id': info.get('CFBundleIdentifier'),
        'version': info.get('CFBundleShortVersionString'),
        'build': info.get('CFBundleVersion'),
        'display_name': info.get('CFBundleDisplayName'),
        'app_store_release': info.get('G2CAppStoreRelease'),
        'demo_beta': info.get('G2CDemoBeta'),
        'storefront_policy': info.get('G2CStorefrontPolicy'),
        'device_family': check_device_family(info),
        'flags': check_flags(info, expected),
        'usage_descriptions': {
            k: isinstance(info.get(k), str) and bool(info.get(k).strip())
            for k in REQUIRED_USAGE_KEYS
        },
    }
    require(result['app_store_release'] is True, 'G2CAppStoreRelease is not true')
    require(result['demo_beta'] is False, 'G2CDemoBeta must be false in AppStore release')
    require(result['version'] == manifest['appstore']['marketing_version'],
            f"version is {result['version']}, not {manifest['appstore']['marketing_version']}")
    require(result['display_name'] == 'Go2China', f"display name is {result['display_name']}")
    require(result['storefront_policy'] == 'overseas_excluding_mainland_china',
            f"storefront policy is {result['storefront_policy']!r}")
    require(all(result['usage_descriptions'].values()),
            f"missing usage descriptions: {result['usage_descriptions']}")
    plist_raw = (app / 'Info.plist').read_bytes()
    require(BETA_API not in plist_raw, 'AppStore Info.plist must not reference Beta API host')
    exe = (app / info['CFBundleExecutable']).read_bytes()
    require(APPSTORE_API in exe, 'AppStore executable must carry production API host')
    return info, result


def expected_flags(manifest, all_flags=False):
    """Info.plist key -> the value the built App must carry ("YES" on, "" off)."""
    on = {f['setting'] for f in manifest['flags']} if all_flags else set(manifest['release']['on'])
    return {f['plist']: 'YES' if f['setting'] in on else '' for f in manifest['flags']}


def flag_build_settings(manifest, all_flags=False):
    """xcodebuild arguments for every flag: YES when on, NO when off (never left to the project)."""
    on = {f['setting'] for f in manifest['flags']} if all_flags else set(manifest['release']['on'])
    return [f"{f['setting']}={'YES' if f['setting'] in on else 'NO'}" for f in manifest['flags']]


def check_flags(info, expected):
    """Every flag key must read exactly as expected; an off flag reads anything but YES."""
    wrong = {}
    for key, value in expected.items():
        actual = info.get(key)
        if (value == 'YES') != (actual == 'YES'):
            wrong[key] = actual
    require(not wrong, f'flags in the built Info.plist differ from app_flags.json: {wrong}')
    return {key: info.get(key) for key in expected}


def launch_image(manifest):
    """The system launch screen image for this release: the seal only when the launch flag is on."""
    return LAUNCH_IMAGE if LAUNCH_FLAG in manifest['release']['on'] else ''


def check_notes(book, build, previous):
    require(book.get('currentBuild') == build, f"release notes currentBuild is {book.get('currentBuild')}, not {build}")
    # The App decodes exactly two releases (this build and the previous one), as build 57 checked.
    builds = [x['build'] for x in book.get('releases', [])]
    require(builds == [build, previous], f'release notes list builds {builds}, not {[build, previous]}')


def archive_command(manifest, archive, derived, packages):
    release = manifest['release']
    return ['xcodebuild', 'archive', '-project', 'ios/CJProbeApp.xcodeproj', '-scheme', 'G2CBeta',
            '-configuration', 'Beta', '-destination', 'generic/platform=iOS', '-derivedDataPath', str(derived),
            '-clonedSourcePackagesDirPath', str(packages), '-onlyUsePackageVersionsFromResolvedFile',
            '-archivePath', str(archive), f"CURRENT_PROJECT_VERSION={release['build']}",
            f"MARKETING_VERSION={release['marketing_version']}", f'DEVELOPMENT_TEAM={TEAM}',
            'CODE_SIGN_STYLE=Automatic', 'CODE_SIGN_IDENTITY=Apple Development',
            *flag_build_settings(manifest), f'{LAUNCH_SETTING}={launch_image(manifest)}']


def export_options(destination, channel='beta'):
    return {'destination': destination, 'manageAppVersionAndBuildNumber': False, 'method': 'app-store-connect',
            'signingStyle': 'automatic', 'teamID': TEAM,
            'testFlightInternalTestingOnly': channel != 'appstore'}


def out(*argv, cwd=None):
    return subprocess.check_output(argv, cwd=cwd, text=True).strip()


class Record:
    """One build's record directory: commands, logs, results. Steps after archive read state.json."""

    def __init__(self, path):
        self.path = Path(path).resolve()
        require(ROOT not in self.path.parents and self.path != ROOT, 'keep --record-dir outside the repository')
        self.path.mkdir(parents=True, exist_ok=True)

    def save(self, name, value):
        (self.path / name).write_text(json.dumps(value, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')

    def load(self, name):
        path = self.path / name
        require(path.exists(), f'{path} is missing; run the earlier step first')
        return json.loads(path.read_text(encoding='utf-8'))


def source_ci_passed(sha):
    runs = json.loads(out('gh', 'api', f'repos/{REPO}/actions/runs?head_sha={sha}&event=push'))['workflow_runs']
    ci = [r for r in runs if r['name'] == 'ci']
    require(ci and ci[0]['conclusion'] == 'success', 'main push CI must be green on the exact source')
    jobs = json.loads(out('gh', 'api', f'repos/{REPO}/actions/runs/{ci[0]["id"]}/jobs?per_page=50'))['jobs']
    require(jobs and all(j['conclusion'] in ('success', 'skipped') for j in jobs), 'a CI job of the source did not pass')
    return {'sha': sha, 'run': ci[0]['html_url'], 'jobs': [(j['name'], j['conclusion']) for j in jobs]}


def archive(sha, record, work, rehearsal, channel='beta'):
    require(channel in ('beta', 'appstore'), f'unsupported channel: {channel!r}')
    require(re.fullmatch(r'[0-9a-f]{40}', sha), 'give the full 40-character source SHA')
    require(not (record.path / 'state.json').exists(), 'this record directory already holds a build')
    record.save('source-ci-pass.json', source_ci_passed(sha))
    subprocess.run(['git', 'fetch', '-q', 'origin'], cwd=ROOT, check=True)
    # R01: ALWAYS read app_flags.json from the target commit SHA (and verified checkout), never the
    # operator's potentially dirty or drifted working-tree copy.
    sha_manifest = load_manifest_from_sha(sha, cwd=ROOT)
    section_key = 'appstore' if channel == 'appstore' else 'release'
    require(section_key in sha_manifest, f'{MANIFEST_REL} at {sha} missing {section_key!r} section')
    release_meta = sha_manifest[section_key]
    if work is None:
        prefix = 'g2c-appstore-build' if channel == 'appstore' else 'g2c-app-build'
        work = (Path(tempfile.gettempdir()) / f"{prefix}{release_meta['build']}").resolve()
    else:
        work = Path(work).resolve()
    source = work / 'source'
    archive_name = (
        f"Go2ChinaAppStore{release_meta['build']}.xcarchive"
        if channel == 'appstore'
        else f"Go2China{release_meta['build']}.xcarchive"
    )
    archive_path = work / archive_name
    require(not archive_path.exists(), f'{archive_path} already exists')
    work.mkdir(parents=True, exist_ok=True)
    if not source.exists():
        subprocess.run(['git', 'worktree', 'add', '-q', '--detach', str(source), sha], cwd=ROOT, check=True)
    require(out('git', 'rev-parse', 'HEAD', cwd=source) == sha, f'{source} is not at {sha}')
    require(not out('git', 'status', '--porcelain', cwd=source), f'{source} has local changes')
    checked_out_manifest_path = source / MANIFEST_REL
    require(checked_out_manifest_path.is_file(), f'{MANIFEST_REL} is missing from checkout at {sha}')
    manifest = load_manifest(checked_out_manifest_path)
    require(manifest == sha_manifest, f'checked-out {MANIFEST_REL} at {sha} differs from git object {sha}:{MANIFEST_REL}')
    manifest_sha256 = file_sha256(checked_out_manifest_path)
    if channel == 'appstore':
        cmd = appstore_archive_command(manifest, archive_path, work / 'Derived', work / 'SourcePackages')
        flags_map = appstore_expected_flags(manifest)
        launch_img = LAUNCH_IMAGE if LAUNCH_FLAG in manifest['appstore']['on'] else ''
    else:
        cmd = archive_command(manifest, archive_path, work / 'Derived', work / 'SourcePackages')
        flags_map = expected_flags(manifest)
        launch_img = launch_image(manifest)
    state = {'sha': sha, 'channel': channel, 'work': str(work), 'archive': str(archive_path), 'rehearsal': rehearsal,
             'release': manifest[section_key], 'flags': flags_map, 'launch_image': launch_img,
             'manifest_source': f'{sha}:{MANIFEST_REL}', 'manifest_sha256': manifest_sha256}
    record.save('archive-command.json', cmd)
    record.save('state.json', state)
    with (record.path / 'archive.log').open('w') as log:
        result = subprocess.run(cmd, cwd=source, stdout=log, stderr=subprocess.STDOUT, timeout=3600)
    record.save('archive-result.json', {'returncode': result.returncode, 'source': sha, 'channel': channel})
    require(result.returncode == 0, 'archive failed, see archive.log')
    print(f"ARCHIVE SUCCEEDED Go2China {manifest[section_key]['marketing_version']} "
          f"({manifest[section_key]['build']}) [{channel}] from {sha}" + (' [rehearsal]' if rehearsal else ''))


def check_device_family(info):
    """Ensure the built App targets iPhone only (UIDeviceFamily == [1], #2407)."""
    family = info.get('UIDeviceFamily')
    require(isinstance(family, list) and len(family) == 1 and type(family[0]) is int and family[0] == 1,
            f'UIDeviceFamily must be [1] (iPhone-only), got {family!r}')
    return family


def inspect_embedded_extensions(app, expected_version=None, expected_build=None,
                                expected_prefix=None, require_widget=False):
    """Validate every embedded .appex under PlugIns/ (version parity, iPhone-only, no restricted API)."""
    plugins = app / 'PlugIns'
    appexes = sorted(plugins.glob('*.appex')) if plugins.is_dir() else []
    if require_widget:
        require(any(p.name == 'G2CWidgets.appex' for p in appexes),
                'expected PlugIns/G2CWidgets.appex in the built App')
    results = []
    for appex in appexes:
        ext_info = plistlib.loads((appex / 'Info.plist').read_bytes())
        ext_id = ext_info.get('CFBundleIdentifier')
        ext_version = ext_info.get('CFBundleShortVersionString')
        ext_build = ext_info.get('CFBundleVersion')
        ext_family = check_device_family(ext_info)
        ext_min_os = ext_info.get('MinimumOSVersion')
        point = (ext_info.get('NSExtension') or {}).get('NSExtensionPointIdentifier')
        if require_widget and appex.name == 'G2CWidgets.appex':
            require(ext_id == WIDGET_BUNDLE_ID,
                    f'widget bundle id is {ext_id!r}, not {WIDGET_BUNDLE_ID!r}')
            require(point == 'com.apple.widgetkit-extension',
                    f'widget extension point is {point!r}')
        if expected_prefix:
            require(isinstance(ext_id, str) and ext_id.startswith(expected_prefix + '.'),
                    f'extension {appex.name} bundle id {ext_id!r} does not start with {expected_prefix + "."!r}')
        if expected_version is not None:
            require(ext_version == expected_version,
                    f'extension {appex.name} version is {ext_version!r}, not {expected_version!r}')
        if expected_build is not None:
            require(ext_build == expected_build,
                    f'extension {appex.name} build is {ext_build!r}, not {expected_build!r}')
        require(ext_min_os == '17.0',
                f'extension {appex.name} MinimumOSVersion is {ext_min_os!r}, not "17.0"')
        exe_name = ext_info.get('CFBundleExecutable')
        if exe_name:
            exe_path = appex / exe_name
            require(exe_path.is_file(), f'extension {appex.name} executable {exe_name!r} is missing')
            require(b'\x00sharedApplication\x00' not in exe_path.read_bytes(),
                    f'extension {appex.name} references restricted UIApplication.sharedApplication')
        results.append({
            'name': appex.name,
            'bundle_id': ext_id,
            'version': ext_version,
            'build': ext_build,
            'device_family': ext_family,
            'minimum_os': ext_min_os,
            'extension_point': point,
        })
    return results


def inspect_app(app, flags):
    """The checks every built Beta App must pass, signed or not."""
    info = plistlib.loads((app / 'Info.plist').read_bytes())
    result = {'bundle_id': info.get('CFBundleIdentifier'), 'version': info.get('CFBundleShortVersionString'),
              'build': info.get('CFBundleVersion'), 'display_name': info.get('CFBundleDisplayName'),
              'demo_beta': info.get('G2CDemoBeta'), 'device_family': check_device_family(info),
              'flags': check_flags(info, flags)}
    require(result['demo_beta'] is True, 'G2CDemoBeta is not true: not a Beta configuration build')
    require(result['display_name'] == 'Go2China', f"display name is {result['display_name']}")
    exe = app / info['CFBundleExecutable']
    require(BETA_API in exe.read_bytes(), 'the executable does not carry the Beta API host')
    extensions = inspect_embedded_extensions(
        app,
        expected_version=result['version'],
        expected_build=result['build'],
        expected_prefix=result['bundle_id'],
    )
    if extensions:
        result['extensions'] = extensions
    return info, result


def verify(kind, record):
    state = record.load('state.json')
    work, release = Path(state['work']), state['release']
    channel = state.get('channel', 'beta')
    if kind == 'archive':
        app = next((Path(state['archive']) / 'Products/Applications').glob('*.app'))
    else:
        ipa = single_ipa(work / 'Export')
        actual_ipa_sha256 = file_sha256(ipa)
        if (record.path / 'export-result.json').exists():
            export_res = record.load('export-result.json')
            expected_export_sha = export_res.get('ipa_sha256')
            require(expected_export_sha == actual_ipa_sha256,
                    f'Export IPA SHA-256 drifted since export: {actual_ipa_sha256} != {expected_export_sha}')
        with zipfile.ZipFile(ipa) as z:
            require(not [n for n in z.namelist() if n.startswith('__MACOSX/') or '/._' in n], 'stray files in IPA')
        extract = work / 'ipa-verify'
        extract.mkdir(exist_ok=False)
        subprocess.run(['ditto', '-x', '-k', str(ipa), str(extract)], check=True)
        app = next((extract / 'Payload').glob('*.app'))
    sign = subprocess.run(['codesign', '--verify', '--deep', '--strict', '--verbose=2', str(app)],
                          capture_output=True, text=True)
    require(sign.returncode == 0, sign.stderr)
    if channel == 'appstore':
        checked_manifest = load_manifest(work / 'source' / MANIFEST_REL)
        info, r = inspect_appstore_app(app, checked_manifest)
    else:
        info, r = inspect_app(app, state['flags'])
    r['launch_image'] = (info.get('UILaunchScreen') or {}).get('UIImageName', '')
    require(r['launch_image'] == state.get('launch_image', ''),
            f"launch screen image is {r['launch_image']!r}, not {state.get('launch_image', '')!r}")
    ent = plistlib.loads(subprocess.run(['codesign', '-d', '--entitlements', ':-', str(app)],
                                        capture_output=True, check=True).stdout)
    exe = app / info['CFBundleExecutable']
    links, symbols = out('otool', '-L', str(exe)), out('nm', '-u', str(exe))
    usage_descriptions = {
        k: isinstance(info.get(k), str) and bool(info.get(k).strip())
        for k in REQUIRED_USAGE_KEYS
    }
    speech_linked = 'Speech.framework' in links or 'SFSpeechRecognizer' in symbols
    r.update({'team': ent['com.apple.developer.team-identifier'], 'minimum_os': info['MinimumOSVersion'],
              'amap_linkage': len(re.findall(r'AMap|MAMap', links, re.I)),
              'amap_symbols': len(re.findall(r'AMap|MAMap', symbols)), 'mapkit_linked': 'MapKit.framework' in links,
              'speech_linked': speech_linked,
              'nonexempt_encryption': info.get('ITSAppUsesNonExemptEncryption'),
              'usage_descriptions': usage_descriptions,
              'mic_usage': usage_descriptions['NSMicrophoneUsageDescription'],
              'speech_usage': usage_descriptions['NSSpeechRecognitionUsageDescription'],
              'camera_usage': usage_descriptions['NSCameraUsageDescription'],
              'location_usage': usage_descriptions['NSLocationWhenInUseUsageDescription'],
              'photo_usage': usage_descriptions['NSPhotoLibraryUsageDescription'],
              'photo_add_usage': usage_descriptions['NSPhotoLibraryAddUsageDescription'],
              'alarmkit_usage': usage_descriptions['NSAlarmKitUsageDescription']})
    require(r['bundle_id'] == BUNDLE_ID and r['version'] == release['marketing_version']
            and r['build'] == str(release['build']), f"identity is {r['bundle_id']} {r['version']} ({r['build']})")
    r['extensions'] = inspect_embedded_extensions(
        app,
        expected_version=release['marketing_version'],
        expected_build=str(release['build']),
        expected_prefix=BUNDLE_ID,
        require_widget=True,
    )
    for ext in r['extensions']:
        ext_appex = app / 'PlugIns' / ext['name']
        ext_ent = plistlib.loads(subprocess.run(['codesign', '-d', '--entitlements', ':-', str(ext_appex)],
                                                capture_output=True, check=True).stdout)
        require(ext_ent['com.apple.developer.team-identifier'] == TEAM,
                f"extension {ext['name']} team {ext_ent['com.apple.developer.team-identifier']} != {TEAM}")
        if ext['name'] == 'G2CWidgets.appex':
            require(ext_ent.get('com.apple.security.application-groups') == ['group.g2c.offline'],
                    f"extension {ext['name']} app groups are {ext_ent.get('com.apple.security.application-groups')!r}")
        if kind == 'ipa':
            ext_sig = subprocess.run(['codesign', '-dvv', str(ext_appex)], capture_output=True, text=True, check=True)
            require('Authority=Apple Distribution:' in ext_sig.stderr,
                    f"extension {ext['name']} is not signed for distribution")
            require(ext_ent.get('get-task-allow', False) is False,
                    f"extension {ext['name']} has get-task-allow set")
            ext['get_task_allow'] = False
        ext['team'] = ext_ent['com.apple.developer.team-identifier']
    require(r['team'] == TEAM and r['minimum_os'] == '17.0', f"team {r['team']}, minimum iOS {r['minimum_os']}")
    require(r['amap_linkage'] == 0 and r['amap_symbols'] == 0 and r['mapkit_linked'], 'map linkage changed')
    require(not speech_linked or r['speech_usage'],
            'binary references Speech framework/SFSpeechRecognizer without non-empty NSSpeechRecognitionUsageDescription (ITMS-90683)')
    missing_usage = [k for k, present in usage_descriptions.items() if not present]
    require(r['nonexempt_encryption'] is False and not missing_usage,
            f'export compliance or required usage description missing: {missing_usage}')
    notes = list(app.rglob(Path(NOTES).name))
    require(len(notes) == 1, f'expected one {Path(NOTES).name} in the App, found {len(notes)}')
    require(notes[0].read_bytes() == (work / 'source' / NOTES).read_bytes(), 'bundled release notes differ from source')
    r['release_notes_sha256'] = hashlib.sha256(notes[0].read_bytes()).hexdigest()
    if channel == 'appstore':
        r['release_notes'] = 'APPSTORE_V1'
    else:
        try:
            check_notes(json.loads(notes[0].read_text(encoding='utf-8')), release['build'], release['previous'])
            r['release_notes'] = 'PASS'
        except ReleaseError as error:
            if not state['rehearsal']:
                raise
            r['release_notes'] = f'REHEARSAL, not enforced: {error}'
    if kind == 'archive':
        r['archive_app_sha256'] = archive_app_digest(Path(state['archive']))
    if kind == 'ipa':
        sig = subprocess.run(['codesign', '-dvv', str(app)], capture_output=True, text=True, check=True)
        require('Authority=Apple Distribution:' in sig.stderr, 'the IPA is not signed for distribution')
        r['get_task_allow'] = ent.get('get-task-allow', False)
        require(r['get_task_allow'] is False, 'get-task-allow is set')
        r['internal_only'] = plistlib.loads((work / 'Export/ExportOptions.plist').read_bytes())['testFlightInternalTestingOnly']
        expected_internal_only = (channel != 'appstore')
        require(r['internal_only'] is expected_internal_only,
                f'ExportOptions testFlightInternalTestingOnly is {r["internal_only"]!r}, expected {expected_internal_only!r}')
        r['ipa_path'] = str(ipa)
        r['ipa_sha256'] = actual_ipa_sha256
    r['channel'] = channel
    r['rehearsal'] = state['rehearsal']
    record.save(f'{kind}-verification.json', r)
    print(json.dumps(r, indent=2, ensure_ascii=False))


def require_archive_digest_match(state, record):
    """Fail-closed check requiring archive-verification.json and exact archive_app_sha256 match."""
    archive_verified = record.load('archive-verification.json')
    expected_archive_sha = archive_verified.get('archive_app_sha256')
    require(isinstance(expected_archive_sha, str) and re.fullmatch(r'[0-9a-f]{64}', expected_archive_sha),
            'archive-verification.json missing valid 64-hex archive_app_sha256; run verify-archive first')
    actual_archive_sha = archive_app_digest(Path(state['archive']))
    require(actual_archive_sha == expected_archive_sha,
            f'archive contents changed since verify-archive: {actual_archive_sha} != {expected_archive_sha}')
    return actual_archive_sha


def verify_ipa_sha256_consistency(state, record):
    """Fail-closed SHA-256 consistency check across export-result.json, ipa-verification.json, and disk IPA."""
    work = Path(state['work'])
    verified = record.load('ipa-verification.json')
    require(verified.get('build') == str(state['release']['build']), 'verify-ipa first')
    verified_sha = verified.get('ipa_sha256')
    require(isinstance(verified_sha, str) and re.fullmatch(r'[0-9a-f]{64}', verified_sha),
            'ipa-verification.json missing valid 64-hex ipa_sha256')
    export_res = record.load('export-result.json')
    export_sha = export_res.get('ipa_sha256')
    require(export_sha == verified_sha,
            f'export-result.json ipa_sha256 ({export_sha}) != ipa-verification.json ({verified_sha})')
    exported_ipa = single_ipa(work / 'Export')
    actual_sha = file_sha256(exported_ipa)
    require(actual_sha == verified_sha,
            f'exported IPA SHA-256 mismatch on disk: {actual_sha} != {verified_sha}')
    return exported_ipa, verified_sha


def export(destination, record):
    state = record.load('state.json')
    work = Path(state['work'])
    channel = state.get('channel', 'beta')
    verified_sha = None
    exported_ipa = None
    if destination == 'upload':
        require(not state['rehearsal'], 'a rehearsal build is never uploaded')
    archive_sha = require_archive_digest_match(state, record)
    if destination == 'upload':
        exported_ipa, verified_sha = verify_ipa_sha256_consistency(state, record)
    options = record.path / f'{destination}-options.plist'
    options.write_bytes(plistlib.dumps(export_options(destination, channel=channel)))
    target = work / ('Export' if destination == 'export' else 'Upload')
    result = record.path / f'{destination}-result.json'
    require(not result.exists(), f'{destination} already ran once')
    require(not target.exists(), f'{target} already exists')
    cmd = ['xcodebuild', '-exportArchive', '-archivePath', state['archive'], '-exportPath', str(target),
           '-exportOptionsPlist', str(options), '-allowProvisioningUpdates']
    with (record.path / f'{destination}.log').open('w') as log:
        r = subprocess.run(cmd, stdout=log, stderr=subprocess.STDOUT, timeout=3600)
    payload = {'returncode': r.returncode, 'build': state['release']['build'], 'channel': channel,
               'archive_app_sha256': archive_sha}
    if r.returncode == 0 and destination == 'export':
        exported = single_ipa(target)
        payload['ipa'] = str(exported)
        payload['ipa_sha256'] = file_sha256(exported)
    elif r.returncode == 0 and destination == 'upload':
        # Re-verify the exported IPA did not change during upload, and if Xcode wrote an .ipa in Upload/,
        # enforce exact SHA-256 equality with the verified IPA.
        post_export_sha = file_sha256(exported_ipa)
        if post_export_sha != verified_sha:
            payload['returncode'] = 1
            payload['error'] = f'exported IPA SHA-256 drifted during upload: {post_export_sha} != {verified_sha}'
            record.save(result.name, payload)
            raise ReleaseError(payload['error'])
        uploaded_ipas = sorted(target.glob('*.ipa')) if target.is_dir() else []
        if uploaded_ipas:
            require(len(uploaded_ipas) == 1, f'expected at most one .ipa in {target}, found {len(uploaded_ipas)}')
            uploaded_sha = file_sha256(uploaded_ipas[0])
            if uploaded_sha != verified_sha:
                payload['returncode'] = 1
                payload['error'] = f'uploaded IPA SHA-256 mismatch: {uploaded_sha} != {verified_sha}'
                record.save(result.name, payload)
                raise ReleaseError(payload['error'])
            payload['uploaded_ipa_sha256'] = uploaded_sha
        payload['ipa'] = str(exported_ipa)
        payload['ipa_sha256'] = verified_sha
    record.save(result.name, payload)
    require(r.returncode == 0, f'{destination} failed, see {destination}.log')
    print(f"{destination.upper()} SUCCEEDED for build {state['release']['build']}")


def simulator_command(manifest, derived):
    return ['xcodebuild', '-project', 'ios/CJProbeApp.xcodeproj', '-scheme', 'G2CBeta', '-configuration', 'Beta',
            '-destination', 'generic/platform=iOS Simulator', '-derivedDataPath', str(derived),
            'ARCHS=arm64', 'ONLY_ACTIVE_ARCH=YES', 'CODE_SIGNING_ALLOWED=NO',
            *flag_build_settings(manifest, all_flags=True), 'build']


def appstore_simulator_command(manifest, derived):
    appstore = manifest['appstore']
    return ['xcodebuild', '-project', 'ios/CJProbeApp.xcodeproj', '-scheme', 'G2CAppStore', '-configuration', 'AppStore',
            '-destination', 'generic/platform=iOS Simulator', '-derivedDataPath', str(derived),
            'ARCHS=arm64', 'ONLY_ACTIVE_ARCH=YES', 'CODE_SIGNING_ALLOWED=NO',
            *appstore_flag_build_settings(manifest),
            f"{LAUNCH_SETTING}={LAUNCH_IMAGE if LAUNCH_FLAG in appstore['on'] else ''}", 'build']


def simulator(derived, channel='beta'):
    manifest = load_manifest()
    if channel == 'appstore':
        cmd = appstore_simulator_command(manifest, derived)
        print('+ ' + ' '.join(cmd), flush=True)
        require(subprocess.run(cmd, cwd=ROOT).returncode == 0, 'the AppStore simulator build failed')
        _, result = inspect_appstore_app(derived / 'Build/Products/AppStore-iphonesimulator/CJProbeApp.app', manifest)
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return
    cmd = simulator_command(manifest, derived)
    print('+ ' + ' '.join(cmd), flush=True)
    require(subprocess.run(cmd, cwd=ROOT).returncode == 0, 'the Beta simulator build failed')
    _, result = inspect_app(derived / 'Build/Products/Beta-iphonesimulator/CJProbeApp.app',
                            expected_flags(manifest, all_flags=True))
    print(json.dumps(result, indent=2, ensure_ascii=False))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('step', choices=['archive', 'verify-archive', 'export', 'verify-ipa', 'upload', 'check-app', 'simulator'])
    parser.add_argument('target', nargs='?', help='archive: source SHA; check-app: path to the built .app')
    parser.add_argument('--channel', choices=['beta', 'appstore'], default='beta',
                        help='release channel: beta (TestFlight G2CBeta) or appstore (public G2CAppStore v1.0)')
    parser.add_argument('--record-dir')
    parser.add_argument('--work-dir')
    parser.add_argument('--rehearsal', action='store_true')
    parser.add_argument('--all-flags', action='store_true', help='check-app: expect every flag on (CI)')
    parser.add_argument('--derived-data', help='simulator: xcodebuild derived data directory')
    args = parser.parse_args(argv)
    try:
        if args.step == 'check-app':
            require(args.target, 'give the .app path')
            manifest = load_manifest()
            if args.channel == 'appstore':
                _, result = inspect_appstore_app(Path(args.target), manifest)
            else:
                _, result = inspect_app(Path(args.target), expected_flags(manifest, args.all_flags))
            print(json.dumps(result, indent=2, ensure_ascii=False))
            return 0
        if args.step == 'simulator':
            require(args.derived_data, '--derived-data is required')
            simulator(Path(args.derived_data).resolve(), channel=args.channel)
            return 0
        require(args.record_dir, '--record-dir is required')
        record = Record(args.record_dir)
        if args.step == 'archive':
            require(args.target, 'give the source SHA')
            work = Path(args.work_dir).resolve() if args.work_dir else None
            archive(args.target, record, work, args.rehearsal, channel=args.channel)
        elif args.step in ('verify-archive', 'verify-ipa'):
            verify(args.step.split('-')[1], record)
        else:
            export(args.step, record)
    except ReleaseError as error:
        print(f'{args.step} refused: {error}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
