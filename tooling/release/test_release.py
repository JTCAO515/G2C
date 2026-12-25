"""Offline checks for the App flag list and the release script (#1760).

Usage: python3 -B -m unittest -v tooling.release.test_release
"""
import copy
import json
from pathlib import Path
import plistlib
import re
import subprocess
import tempfile
import unittest
from unittest import mock
import zipfile

from tooling.release import build_app

ROOT = Path(__file__).resolve().parents[2]
INFO_PLIST = ROOT / 'ios/App/Info.plist'
PBXPROJ = ROOT / 'ios/CJProbeApp.xcodeproj/project.pbxproj'


def beta_flag_pairs():
    """(Info.plist key, build setting) pairs in the Beta branch of the preprocessed Info.plist."""
    text = INFO_PLIST.read_text(encoding='utf-8')
    beta = text.split('#if G2C_DEMO_BETA_PLIST', 1)[1].split('#else', 1)[0]
    return re.findall(r'<key>(G2C[A-Za-z0-9]+Enabled)</key><string>\$\((G2C_[A-Z0-9_]+_ENABLED)\)</string>', beta)


def swift_flag_keys():
    keys = set()
    for path in (ROOT / 'ios').rglob('*.swift'):
        if '/Tests/' in str(path) or '/Acceptance/' in str(path):
            continue
        keys.update(re.findall(r'"(G2C[A-Za-z0-9]+Enabled)"', path.read_text(encoding='utf-8')))
    return keys


class FlagListTests(unittest.TestCase):
    def setUp(self):
        self.manifest = build_app.load_manifest()
        self.pairs = [(f['plist'], f['setting']) for f in self.manifest['flags']]

    def test_matches_info_plist_beta_keys_in_order(self):
        self.assertEqual(self.pairs, beta_flag_pairs())

    def test_every_flag_key_read_in_swift_is_listed(self):
        listed = {key for key, _ in self.pairs}
        self.assertEqual(swift_flag_keys() - listed, set(), 'a flag read in Swift is missing from app_flags.json')

    def test_every_listed_flag_is_read_in_swift(self):
        unread = {key for key, _ in self.pairs} - swift_flag_keys()
        self.assertEqual(unread, set(), 'a listed flag is read nowhere in the App')

    def test_release_section_is_consistent(self):
        release = self.manifest['release']
        self.assertLess(release['previous'], release['build'])
        self.assertTrue(set(release['on']) <= {s for _, s in self.pairs})

    def test_release_configurations_target_iphone_only(self):
        pbx = PBXPROJ.read_text(encoding='utf-8')
        for config in ('Beta', 'Production'):
            matches = re.findall(rf'name = {config}; buildSettings = \{{(.*?)\}}; \}};', pbx)
            target = [m for m in matches if 'PRODUCT_BUNDLE_IDENTIFIER = space.go2china.app;' in m]
            self.assertEqual(len(target), 1, f'expected one target configuration for {config}')
            self.assertIn('TARGETED_DEVICE_FAMILY = 1;', target[0],
                          f'{config} must stay iPhone-only (TARGETED_DEVICE_FAMILY = 1)')

    def test_production_configuration_bundles_privacy_manifest_and_plist_defs(self):
        pbx = PBXPROJ.read_text(encoding='utf-8')
        matches = re.findall(r'name = Production; buildSettings = \{(.*?)\}; \};', pbx)
        app_cfg = [m for m in matches if 'PRODUCT_BUNDLE_IDENTIFIER = space.go2china.app;' in m]
        widget_cfg = [m for m in matches if 'PRODUCT_BUNDLE_IDENTIFIER = space.go2china.app.widgets;' in m]
        self.assertEqual(len(app_cfg), 1)
        self.assertEqual(len(widget_cfg), 1)
        self.assertNotIn('PrivacyInfo.xcprivacy', app_cfg[0])
        self.assertNotIn('BetaAssets.xcassets', app_cfg[0])
        self.assertIn('EXCLUDED_SOURCE_FILE_NAMES = "AppIcon*.png";', app_cfg[0])
        self.assertIn('ASSETCATALOG_COMPILER_APPICON_NAME = AppIcon;', app_cfg[0])
        self.assertIn('G2C_DEMO_BETA_PLIST=1', app_cfg[0])
        self.assertIn('G2C_GOOGLE_IOS_CLIENT = "492785181830-u58gffmuk5jd841hhmkk5ppjii05ftug";', app_cfg[0])
        self.assertIn('MARKETING_VERSION = 0.1.0;', app_cfg[0])
        self.assertIn('CURRENT_PROJECT_VERSION = 2;', app_cfg[0])
        self.assertIn('"CODE_SIGN_ENTITLEMENTS[sdk=iphoneos*]" = App/Beta.entitlements;', app_cfg[0])
        self.assertIn('TARGETED_DEVICE_FAMILY = 1;', widget_cfg[0])
        self.assertIn('"CODE_SIGN_ENTITLEMENTS[sdk=iphoneos*]" = Widgets/G2CWidgets.entitlements;', widget_cfg[0])


class ManifestValidationTests(unittest.TestCase):
    def write(self, manifest):
        tmp = tempfile.NamedTemporaryFile('w', suffix='.json', delete=False)
        json.dump(manifest, tmp)
        tmp.close()
        self.addCleanup(Path(tmp.name).unlink)
        return tmp.name

    def base(self):
        return copy.deepcopy(json.loads(build_app.MANIFEST.read_text(encoding='utf-8')))

    def test_rejects_unknown_release_flag(self):
        m = self.base()
        m['release']['on'].append('G2C_UNKNOWN_ENABLED')
        with self.assertRaises(build_app.ReleaseError):
            build_app.load_manifest(self.write(m))

    def test_rejects_duplicate_flag(self):
        m = self.base()
        m['flags'].append(dict(m['flags'][0]))
        with self.assertRaises(build_app.ReleaseError):
            build_app.load_manifest(self.write(m))

    def test_rejects_previous_not_below_build(self):
        m = self.base()
        m['release']['previous'] = m['release']['build']
        with self.assertRaises(build_app.ReleaseError):
            build_app.load_manifest(self.write(m))


class CommandTests(unittest.TestCase):
    def setUp(self):
        self.manifest = build_app.load_manifest()
        self.manifest['release']['on'] = [self.manifest['flags'][0]['setting']]

    def test_archive_sets_every_flag_explicitly(self):
        cmd = build_app.archive_command(self.manifest, Path('a'), Path('d'), Path('p'))
        settings = {arg.split('=')[0]: arg.split('=')[1] for arg in cmd
                    if arg.startswith('G2C_') and arg.split('=')[0].endswith('_ENABLED')}
        self.assertEqual(set(settings), {f['setting'] for f in self.manifest['flags']})
        self.assertEqual([k for k, v in settings.items() if v == 'YES'], self.manifest['release']['on'])
        self.assertIn('-configuration', cmd)
        self.assertEqual(cmd[cmd.index('-configuration') + 1], 'Beta')
        self.assertIn(f"CURRENT_PROJECT_VERSION={self.manifest['release']['build']}", cmd)

    def test_archive_names_the_launch_seal_only_with_the_launch_flag(self):
        # RS-1 (#2161): UILaunchScreen reads $(G2C_RD_LAUNCH_IMAGE); the seal goes with the launch flag.
        self.manifest['release']['on'] = [build_app.LAUNCH_FLAG]
        cmd = build_app.archive_command(self.manifest, Path('a'), Path('d'), Path('p'))
        self.assertIn('G2C_RD_LAUNCH_IMAGE=LaunchSeal', cmd)
        self.manifest['release']['on'] = []
        cmd = build_app.archive_command(self.manifest, Path('a'), Path('d'), Path('p'))
        self.assertIn('G2C_RD_LAUNCH_IMAGE=', cmd)
        self.assertNotIn('G2C_RD_LAUNCH_IMAGE=LaunchSeal', cmd)

    def test_all_flags_turns_every_flag_on(self):
        args = build_app.flag_build_settings(self.manifest, all_flags=True)
        self.assertTrue(args and all(a.endswith('=YES') for a in args))

    def test_simulator_build_is_beta_unsigned_with_every_flag_on(self):
        cmd = build_app.simulator_command(self.manifest, Path('d'))
        self.assertEqual(cmd[cmd.index('-configuration') + 1], 'Beta')
        self.assertEqual(cmd[cmd.index('-scheme') + 1], 'G2CBeta')
        self.assertEqual(cmd[cmd.index('-destination') + 1], 'generic/platform=iOS Simulator')
        self.assertIn('CODE_SIGNING_ALLOWED=NO', cmd)
        flags = [a for a in cmd if a.startswith('G2C_')]
        self.assertEqual(flags, [f"{f['setting']}=YES" for f in self.manifest['flags']])

    def test_export_stays_internal(self):
        self.assertIs(build_app.export_options('upload')['testFlightInternalTestingOnly'], True)


class CheckTests(unittest.TestCase):
    def setUp(self):
        self.manifest = build_app.load_manifest()

    def test_flags_must_match(self):
        expected = build_app.expected_flags(self.manifest, all_flags=True)
        info = dict(expected)
        self.assertEqual(build_app.check_flags(info, expected), expected)
        key = next(iter(expected))
        for wrong in ('', 'NO', None, 'yes'):
            info[key] = wrong
            with self.subTest(value=wrong), self.assertRaises(build_app.ReleaseError):
                build_app.check_flags(info, expected)

    def test_off_flag_must_not_read_yes(self):
        self.manifest['release']['on'] = []
        expected = build_app.expected_flags(self.manifest)
        self.assertEqual(set(expected.values()), {''})
        build_app.check_flags({}, expected)
        with self.assertRaises(build_app.ReleaseError):
            build_app.check_flags({next(iter(expected)): 'YES'}, expected)

    def test_release_notes_must_name_this_build_first(self):
        build_app.check_notes({'currentBuild': 58, 'releases': [{'build': 58}, {'build': 57}]}, 58, 57)
        for book in ({'currentBuild': 57, 'releases': [{'build': 57}, {'build': 56}]},
                     {'currentBuild': 58, 'releases': [{'build': 58}, {'build': 56}]},
                     {'currentBuild': 58, 'releases': [{'build': 58}, {'build': 57}, {'build': 56}]},
                     {'currentBuild': 58, 'releases': [{'build': 58}]}):
            with self.subTest(book=book), self.assertRaises(build_app.ReleaseError):
                build_app.check_notes(book, 58, 57)

    def test_device_family_must_be_iphone_only(self):
        self.assertEqual(build_app.check_device_family({'UIDeviceFamily': [1]}), [1])
        for wrong in (None, [], [2], [1, 2], [1, 1], ['1'], [True], 1):
            info = {} if wrong is None else {'UIDeviceFamily': wrong}
            with self.subTest(value=wrong), self.assertRaises(build_app.ReleaseError):
                build_app.check_device_family(info)

    def test_check_app_reads_a_built_app(self):
        with tempfile.TemporaryDirectory() as tmp:
            app = Path(tmp) / 'CJProbeApp.app'
            app.mkdir()
            info = {'CFBundleExecutable': 'CJProbeApp', 'CFBundleDisplayName': 'Go2China', 'G2CDemoBeta': True,
                    'UIDeviceFamily': [1], **build_app.expected_flags(self.manifest, all_flags=True)}
            (app / 'Info.plist').write_bytes(plistlib.dumps(info))
            (app / 'CJProbeApp').write_bytes(b'\0' + build_app.BETA_API + b'\0')
            self.assertEqual(build_app.main(['check-app', str(app), '--all-flags']), 0)
            for key, value in ((next(iter(build_app.expected_flags(self.manifest))), ''),
                               ('G2CDemoBeta', False), ('UIDeviceFamily', [1, 2])):
                bad = dict(info, **{key: value})
                (app / 'Info.plist').write_bytes(plistlib.dumps(bad))
                self.assertEqual(build_app.main(['check-app', str(app), '--all-flags']), 1)
            no_family = dict(info)
            del no_family['UIDeviceFamily']
            (app / 'Info.plist').write_bytes(plistlib.dumps(no_family))
            self.assertEqual(build_app.main(['check-app', str(app), '--all-flags']), 1)

    def _run_verify_ipa_with_family(self, family):
        release = self.manifest['release']
        flags = build_app.expected_flags(self.manifest)
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            work = tmp_path / 'work'
            export_dir = work / 'Export'
            export_dir.mkdir(parents=True)
            notes_path = work / 'source' / build_app.NOTES
            notes_path.parent.mkdir(parents=True)
            notes_bytes = json.dumps({'currentBuild': release['build'],
                                      'releases': [{'build': release['build']}, {'build': release['previous']}]}).encode()
            notes_path.write_bytes(notes_bytes)
            (export_dir / 'ExportOptions.plist').write_bytes(plistlib.dumps({'testFlightInternalTestingOnly': True}))

            app_stage = tmp_path / 'stage' / 'Payload' / 'CJProbeApp.app'
            app_stage.mkdir(parents=True)
            info = {'CFBundleIdentifier': build_app.BUNDLE_ID,
                    'CFBundleShortVersionString': release['marketing_version'],
                    'CFBundleVersion': str(release['build']),
                    'CFBundleDisplayName': 'Go2China',
                    'CFBundleExecutable': 'CJProbeApp',
                    'G2CDemoBeta': True,
                    'MinimumOSVersion': '17.0',
                    'UILaunchScreen': {'UIImageName': build_app.launch_image(self.manifest)},
                    'ITSAppUsesNonExemptEncryption': False,
                    'NSMicrophoneUsageDescription': 'mic',
                    'NSCameraUsageDescription': 'cam',
                    'NSLocationWhenInUseUsageDescription': 'loc',
                    **flags}
            if family is not None:
                info['UIDeviceFamily'] = family
            (app_stage / 'Info.plist').write_bytes(plistlib.dumps(info))
            (app_stage / 'CJProbeApp').write_bytes(b'\0' + build_app.BETA_API + b'\0')
            (app_stage / Path(build_app.NOTES).name).write_bytes(notes_bytes)

            widget_stage = app_stage / 'PlugIns' / 'G2CWidgets.appex'
            widget_stage.mkdir(parents=True)
            widget_info = {'CFBundleIdentifier': build_app.WIDGET_BUNDLE_ID,
                           'CFBundleShortVersionString': release['marketing_version'],
                           'CFBundleVersion': str(release['build']),
                           'CFBundleExecutable': 'G2CWidgets',
                           'MinimumOSVersion': '17.0',
                           'UIDeviceFamily': [1],
                           'NSExtension': {'NSExtensionPointIdentifier': 'com.apple.widgetkit-extension'}}
            (widget_stage / 'Info.plist').write_bytes(plistlib.dumps(widget_info))
            (widget_stage / 'G2CWidgets').write_bytes(b'\0widget\0')

            ipa_path = export_dir / 'Go2China.ipa'
            with zipfile.ZipFile(ipa_path, 'w') as zf:
                for p in app_stage.rglob('*'):
                    if p.is_file():
                        zf.write(p, p.relative_to(tmp_path / 'stage'))

            record = build_app.Record(tmp_path / 'record')
            record.save('state.json', {'sha': '0' * 40, 'work': str(work), 'archive': str(work / 'a.xcarchive'),
                                       'rehearsal': False, 'release': release, 'flags': flags,
                                       'launch_image': build_app.launch_image(self.manifest)})

            def fake_run(cmd, **kwargs):
                if cmd[0] == 'ditto':
                    with zipfile.ZipFile(cmd[3]) as zf:
                        zf.extractall(cmd[4])
                    return subprocess.CompletedProcess(cmd, 0)
                if cmd[:2] == ['codesign', '-d']:
                    payload = {'com.apple.developer.team-identifier': build_app.TEAM,
                               'get-task-allow': False}
                    if str(cmd[-1]).endswith('G2CWidgets.appex'):
                        payload['com.apple.security.application-groups'] = ['group.g2c.offline']
                    ent = plistlib.dumps(payload)
                    return subprocess.CompletedProcess(cmd, 0, stdout=ent)
                if cmd[:2] == ['codesign', '-dvv']:
                    return subprocess.CompletedProcess(cmd, 0, stdout='', stderr='Authority=Apple Distribution: Test\n')
                return subprocess.CompletedProcess(cmd, 0, stdout='', stderr='')

            def fake_out(*argv, cwd=None):
                return 'MapKit.framework' if argv[0] == 'otool' else ''

            with mock.patch.object(build_app.subprocess, 'run', side_effect=fake_run), \
                 mock.patch.object(build_app, 'out', side_effect=fake_out):
                build_app.verify('ipa', record)
            return record.load('ipa-verification.json')

    def test_verify_ipa_requires_iphone_only_device_family(self):
        verified = self._run_verify_ipa_with_family([1])
        self.assertEqual(verified['device_family'], [1])
        self.assertEqual(verified['extensions'][0]['bundle_id'], build_app.WIDGET_BUNDLE_ID)
        for wrong in ([1, 2], [2], None):
            with self.subTest(family=wrong), self.assertRaises(build_app.ReleaseError):
                self._run_verify_ipa_with_family(wrong)

    def test_inspect_embedded_extensions_enforces_parity_and_rejects_restricted_api(self):
        with tempfile.TemporaryDirectory() as tmp:
            app = Path(tmp) / 'CJProbeApp.app'
            appex = app / 'PlugIns' / 'G2CWidgets.appex'
            appex.mkdir(parents=True)
            info = {
                'CFBundleIdentifier': build_app.WIDGET_BUNDLE_ID,
                'CFBundleShortVersionString': '0.1.0',
                'CFBundleVersion': '107',
                'CFBundleExecutable': 'G2CWidgets',
                'MinimumOSVersion': '17.0',
                'UIDeviceFamily': [1],
                'NSExtension': {'NSExtensionPointIdentifier': 'com.apple.widgetkit-extension'},
            }
            (appex / 'Info.plist').write_bytes(plistlib.dumps(info))
            (appex / 'G2CWidgets').write_bytes(b'\0clean-widget\0')
            exts = build_app.inspect_embedded_extensions(
                app, expected_version='0.1.0', expected_build='107',
                expected_prefix=build_app.BUNDLE_ID, require_widget=True,
            )
            self.assertEqual(len(exts), 1)
            for key, bad in (
                ('CFBundleVersion', '106'),
                ('CFBundleShortVersionString', '0.2.0'),
                ('CFBundleIdentifier', 'space.go2china.other.widgets'),
                ('UIDeviceFamily', [1, 2]),
                ('MinimumOSVersion', '16.0'),
                ('MinimumOSVersion', None),
            ):
                mutated = dict(info)
                if bad is None:
                    mutated.pop(key, None)
                else:
                    mutated[key] = bad
                (appex / 'Info.plist').write_bytes(plistlib.dumps(mutated))
                with self.subTest(bad=f'{key}={bad}'), self.assertRaises(build_app.ReleaseError):
                    build_app.inspect_embedded_extensions(
                        app, expected_version='0.1.0', expected_build='107',
                        expected_prefix=build_app.BUNDLE_ID, require_widget=True,
                    )
            (appex / 'Info.plist').write_bytes(plistlib.dumps(info))
            (appex / 'G2CWidgets').write_bytes(b'\0sharedApplication\0')
            with self.assertRaises(build_app.ReleaseError):
                build_app.inspect_embedded_extensions(
                    app, expected_version='0.1.0', expected_build='107',
                    expected_prefix=build_app.BUNDLE_ID, require_widget=True,
                )

    def test_record_dir_must_be_outside_the_repository(self):
        with self.assertRaises(build_app.ReleaseError):
            build_app.Record(ROOT / 'release-record')

    def test_upload_refuses_a_rehearsal(self):
        with tempfile.TemporaryDirectory() as tmp:
            record = build_app.Record(Path(tmp) / 'record')
            record.save('state.json', {'work': tmp, 'archive': tmp, 'rehearsal': True,
                                       'release': self.manifest['release'], 'flags': {}})
            self.assertEqual(build_app.main(['upload', '--record-dir', str(record.path)]), 1)
            self.assertFalse((record.path / 'upload-result.json').exists())


if __name__ == '__main__':
    unittest.main()
