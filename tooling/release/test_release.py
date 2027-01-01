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

    def _run_verify_ipa_with_family(self, family, info_overrides=None, otool_output='MapKit.framework\nSpeech.framework',
                                    nm_output='', kind='ipa'):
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

            if kind == 'archive':
                app_stage = work / 'a.xcarchive' / 'Products' / 'Applications' / 'CJProbeApp.app'
            else:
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
                    'NSSpeechRecognitionUsageDescription': 'speech',
                    'NSCameraUsageDescription': 'cam',
                    'NSLocationWhenInUseUsageDescription': 'loc',
                    'NSPhotoLibraryUsageDescription': 'photos',
                    'NSPhotoLibraryAddUsageDescription': 'save photos',
                    'NSAlarmKitUsageDescription': 'alarms',
                    **flags}
            if family is not None:
                info['UIDeviceFamily'] = family
            if info_overrides:
                for key, val in info_overrides.items():
                    if val is None:
                        info.pop(key, None)
                    else:
                        info[key] = val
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

            if kind == 'ipa':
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
                return otool_output if argv[0] == 'otool' else nm_output

            with mock.patch.object(build_app.subprocess, 'run', side_effect=fake_run), \
                 mock.patch.object(build_app, 'out', side_effect=fake_out):
                build_app.verify(kind, record)
            return record.load(f'{kind}-verification.json')

    def test_verify_ipa_requires_iphone_only_device_family(self):
        verified = self._run_verify_ipa_with_family([1])
        self.assertEqual(verified['device_family'], [1])
        self.assertEqual(verified['extensions'][0]['bundle_id'], build_app.WIDGET_BUNDLE_ID)
        for wrong in ([1, 2], [2], None):
            with self.subTest(family=wrong), self.assertRaises(build_app.ReleaseError):
                self._run_verify_ipa_with_family(wrong)

    def test_verify_enforces_speech_and_required_usage_descriptions(self):
        for kind in ('archive', 'ipa'):
            verified = self._run_verify_ipa_with_family([1], kind=kind)
            self.assertTrue(verified['speech_linked'])
            self.assertTrue(verified['speech_usage'])
            self.assertTrue(all(verified['usage_descriptions'].values()))
            self.assertTrue(verified['usage_descriptions']['NSSpeechRecognitionUsageDescription'])
            for bad_value in (None, '', '   '):
                with self.subTest(kind=kind, speech=bad_value), self.assertRaises(build_app.ReleaseError) as ctx:
                    self._run_verify_ipa_with_family(
                        [1],
                        info_overrides={'NSSpeechRecognitionUsageDescription': bad_value},
                        kind=kind,
                    )
                self.assertIn('NSSpeechRecognitionUsageDescription', str(ctx.exception))
            for key in build_app.REQUIRED_USAGE_KEYS:
                with self.subTest(kind=kind, missing=key), self.assertRaises(build_app.ReleaseError):
                    self._run_verify_ipa_with_family([1], info_overrides={key: None}, kind=kind)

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


class AppStoreReleaseTests(unittest.TestCase):
    def setUp(self):
        self.manifest = build_app.load_manifest()

    def test_appstore_section_excludes_forbidden_flags_and_mainland_storefront(self):
        appstore = self.manifest['appstore']
        self.assertEqual(appstore['marketing_version'], '1.0.0')
        self.assertEqual(appstore['storefront_policy'], 'overseas_excluding_mainland_china')
        self.assertIn('CHN', appstore['excluded_storefronts'])
        for expected_forbidden in (
            'G2C_COMMERCE_PREVIEW_MODE_ENABLED',
            'G2C_CHAT_REVIEW_CONSENT_ENABLED',
            'G2C_COMMERCE_ESIM_ENABLED',
            'G2C_COMMERCE_HOTEL_ENABLED',
            'G2C_TRIP_PASS_STORE_ENABLED',
            'G2C_VOICE_LENS_2_ENABLED',
            'G2C_VOICE_REALTIME_2_ENABLED',
            'G2C_VISUAL_LIVE_LENS_ENABLED',
        ):
            self.assertIn(expected_forbidden, build_app.APPSTORE_FORBIDDEN_FLAGS)
        for forbidden in build_app.APPSTORE_FORBIDDEN_FLAGS:
            self.assertNotIn(forbidden, appstore['on'])
        # TestFlight Beta keeps preview mode enabled per JT decision.
        self.assertIn('G2C_COMMERCE_PREVIEW_MODE_ENABLED', self.manifest['release']['on'])
        # Retired chat-review consent is off in both AppStore and TestFlight Beta.
        self.assertNotIn('G2C_CHAT_REVIEW_CONSENT_ENABLED', self.manifest['release']['on'])

    def test_appstore_manifest_rejects_forbidden_flag(self):
        for forbidden in sorted(build_app.APPSTORE_FORBIDDEN_FLAGS):
            m = copy.deepcopy(self.manifest)
            m['appstore']['on'].append(forbidden)
            tmp = tempfile.NamedTemporaryFile('w', suffix='.json', delete=False)
            json.dump(m, tmp)
            tmp.close()
            self.addCleanup(Path(tmp.name).unlink)
            with self.subTest(flag=forbidden), self.assertRaises(build_app.ReleaseError):
                build_app.load_manifest(tmp.name)

    def test_appstore_configuration_scheme_xcconfig_and_info_plist_permissions(self):
        pbx = PBXPROJ.read_text(encoding='utf-8')
        self.assertIn('name = AppStore;', pbx)
        self.assertIn('App/AppStore.xcconfig', pbx)
        self.assertIn('G2C_APP_STORE_PLIST=1', pbx)
        self.assertIn('G2C_APP_STORE_RELEASE', pbx)
        self.assertIn('MARKETING_VERSION = 1.0.0;', pbx)
        self.assertIn('path = Widgets/PrivacyInfo.xcprivacy;', pbx)
        self.assertIn('000000000000000000000209 = {isa = PBXResourcesBuildPhase; buildActionMask = 2147483647; files = (00000000000000000000020B);', pbx)
        scheme = ROOT / 'ios/CJProbeApp.xcodeproj/xcshareddata/xcschemes/G2CAppStore.xcscheme'
        self.assertTrue(scheme.is_file())
        self.assertIn('buildConfiguration="AppStore"', scheme.read_text(encoding='utf-8'))
        xcconfig = ROOT / 'ios/App/AppStore.xcconfig'
        self.assertTrue(xcconfig.is_file())
        xc_text = xcconfig.read_text(encoding='utf-8')
        self.assertIn('MARKETING_VERSION = 1.0.0', xc_text)
        self.assertIn('G2C_COMMERCE_PREVIEW_MODE_ENABLED = NO', xc_text)
        self.assertIn('G2C_CHAT_REVIEW_CONSENT_ENABLED = NO', xc_text)
        self.assertIn('G2C_COMMERCE_ESIM_ENABLED = NO', xc_text)
        self.assertIn('G2C_COMMERCE_HOTEL_ENABLED = NO', xc_text)
        self.assertIn('G2C_TRIP_PASS_STORE_ENABLED = NO', xc_text)
        xc_flags = dict(re.findall(r'^(G2C_[A-Z0-9_]+_ENABLED)\s*=\s*(YES|NO)\s*$', xc_text, re.M))
        expected_xc_flags = {
            f['setting']: ('YES' if f['setting'] in set(self.manifest['appstore']['on']) else 'NO')
            for f in self.manifest['flags']
        }
        self.assertEqual(xc_flags, expected_xc_flags,
                         'AppStore.xcconfig flags must stay in 1:1 lockstep with app_flags.json appstore.on')

        plist_text = INFO_PLIST.read_text(encoding='utf-8')
        # All 5 permission strings must live outside #if G2C_DEMO_BETA_PLIST.
        after_beta_else = plist_text.split('#else', 1)[1]
        for key in build_app.REQUIRED_USAGE_KEYS:
            self.assertIn(f'<key>{key}</key>', after_beta_else, f'{key} must be unconditional in Info.plist')
        for locale in ('en', 'zh-Hans', 'fr', 'ja', 'ru', 'es', 'ko', 'de'):
            strings_path = ROOT / 'ios/App' / f'{locale}.lproj' / 'InfoPlist.strings'
            self.assertTrue(strings_path.is_file(), f'missing {strings_path}')
            body = strings_path.read_text(encoding='utf-8')
            for key in build_app.REQUIRED_USAGE_KEYS:
                self.assertIn(f'"{key}"', body, f'{locale}.lproj/InfoPlist.strings missing {key}')

    def test_inspect_appstore_app_enforces_clean_v1_invariants(self):
        with tempfile.TemporaryDirectory() as tmp:
            app = Path(tmp) / 'CJProbeApp.app'
            app.mkdir()
            info = {
                'CFBundleIdentifier': build_app.BUNDLE_ID,
                'CFBundleShortVersionString': '1.0.0',
                'CFBundleVersion': '1',
                'CFBundleDisplayName': 'Go2China',
                'CFBundleExecutable': 'CJProbeApp',
                'G2CAppStoreRelease': True,
                'G2CDemoBeta': False,
                'G2CStorefrontPolicy': 'overseas_excluding_mainland_china',
                'UIDeviceFamily': [1],
                **{k: 'usage' for k in build_app.REQUIRED_USAGE_KEYS},
                **build_app.appstore_expected_flags(self.manifest),
            }
            (app / 'Info.plist').write_bytes(plistlib.dumps(info))
            (app / 'CJProbeApp').write_bytes(b'\0' + build_app.APPSTORE_API + b'\0')
            _, res = build_app.inspect_appstore_app(app, self.manifest)
            self.assertTrue(res['app_store_release'])
            self.assertFalse(res['demo_beta'])

            # Reject missing production API host, DemoBeta=True, forbidden flags, or missing NSPhotoLibraryAddUsageDescription.
            (app / 'CJProbeApp').write_bytes(b'\0' + build_app.BETA_API + b'\0')
            with self.assertRaises(build_app.ReleaseError):
                build_app.inspect_appstore_app(app, self.manifest)
            (app / 'CJProbeApp').write_bytes(b'\0' + build_app.APPSTORE_API + b'\0')

            for mutate in (
                lambda d: d.update(G2CDemoBeta=True),
                lambda d: d.update(G2CCommercePreviewModeEnabled='YES'),
                lambda d: d.update(G2CChatReviewConsentEnabled='YES'),
                lambda d: d.update(G2CCommerceHotelEnabled='YES'),
                lambda d: d.update(G2CTripPassStoreEnabled='YES'),
                lambda d: d.update(G2CVoiceLens2Enabled='YES'),
                lambda d: d.update(G2CVoiceRealtime2Enabled='YES'),
                lambda d: d.update(G2CVisualLiveLensEnabled='YES'),
                lambda d: d.pop('NSPhotoLibraryAddUsageDescription'),
                lambda d: d.pop('NSAlarmKitUsageDescription'),
                lambda d: d.pop('NSSpeechRecognitionUsageDescription'),
                lambda d: d.update(NSSpeechRecognitionUsageDescription='   '),
            ):
                bad = dict(info)
                mutate(bad)
                (app / 'Info.plist').write_bytes(plistlib.dumps(bad))
                with self.assertRaises(build_app.ReleaseError):
                    build_app.inspect_appstore_app(app, self.manifest)


class R01ReleaseIntegrityTests(unittest.TestCase):
    def setUp(self):
        self.manifest = build_app.load_manifest()

    def test_archive_reads_app_flags_from_target_sha_not_dirty_working_tree(self):
        """R01: archive must ignore local working-tree app_flags.json and read from the checked-out target SHA."""
        sha = 'a' * 40
        sha_manifest = copy.deepcopy(self.manifest)
        sha_manifest['release']['build'] = 205
        sha_manifest['release']['previous'] = 204
        sha_manifest['release']['on'] = [sha_manifest['flags'][0]['setting']]
        sha_manifest_bytes = (json.dumps(sha_manifest, indent=2) + '\n').encode('utf-8')

        dirty_manifest = copy.deepcopy(self.manifest)
        dirty_manifest['release']['build'] = 999
        dirty_manifest['release']['previous'] = 998
        dirty_manifest['release']['on'] = [f['setting'] for f in dirty_manifest['flags']]

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            work = tmp_path / 'work'
            record = build_app.Record(tmp_path / 'record')
            captured_cmds = []

            def fake_out(*argv, cwd=None):
                if argv[:2] == ('git', 'show'):
                    self.assertEqual(argv[2], f'{sha}:{build_app.MANIFEST_REL}')
                    return sha_manifest_bytes.decode('utf-8')
                if argv[:2] == ('git', 'rev-parse'):
                    return sha
                if argv[:2] == ('git', 'status'):
                    return ''
                raise AssertionError(f'unexpected out call: {argv}')

            def fake_run(cmd, **kwargs):
                if cmd[:2] == ['git', 'fetch']:
                    return subprocess.CompletedProcess(cmd, 0)
                if cmd[:3] == ['git', 'worktree', 'add']:
                    src = Path(cmd[5])
                    manifest_dst = src / build_app.MANIFEST_REL
                    manifest_dst.parent.mkdir(parents=True, exist_ok=True)
                    manifest_dst.write_bytes(sha_manifest_bytes)
                    return subprocess.CompletedProcess(cmd, 0)
                if cmd[0] == 'xcodebuild':
                    captured_cmds.append(cmd)
                    return subprocess.CompletedProcess(cmd, 0)
                raise AssertionError(f'unexpected run call: {cmd}')

            with mock.patch.object(build_app, 'source_ci_passed', return_value={'sha': sha}), \
                 mock.patch.object(build_app, 'out', side_effect=fake_out), \
                 mock.patch.object(build_app.subprocess, 'run', side_effect=fake_run), \
                 mock.patch.object(build_app, 'MANIFEST', tmp_path / 'dirty_app_flags.json'):
                (tmp_path / 'dirty_app_flags.json').write_text(json.dumps(dirty_manifest), encoding='utf-8')
                build_app.archive(sha, record, work, rehearsal=True)

            state = record.load('state.json')
            self.assertEqual(state['release']['build'], 205)
            self.assertEqual(state['manifest_source'], f'{sha}:{build_app.MANIFEST_REL}')
            self.assertEqual(len(state['manifest_sha256']), 64)
            self.assertEqual(len(captured_cmds), 1)
            self.assertIn('CURRENT_PROJECT_VERSION=205', captured_cmds[0])
            self.assertNotIn('CURRENT_PROJECT_VERSION=999', captured_cmds[0])

    def test_export_records_ipa_sha256_and_upload_rejects_tampered_ipa_or_archive(self):
        """R01: export records IPA SHA-256; upload fails closed on export/disk/upload/archive SHA-256 drift."""
        release = self.manifest['release']
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            work = tmp_path / 'work'
            archive_path = work / 'Go2China.xcarchive'
            app_bin = archive_path / 'Products/Applications/CJProbeApp.app/CJProbeApp'
            app_bin.parent.mkdir(parents=True)
            app_bin.write_bytes(b'original-app-binary')
            record = build_app.Record(tmp_path / 'record')
            record.save('state.json', {
                'sha': 'b' * 40,
                'work': str(work),
                'archive': str(archive_path),
                'rehearsal': False,
                'release': release,
                'flags': {},
            })
            initial_archive_sha = build_app.archive_app_digest(archive_path)
            record.save('archive-verification.json', {'archive_app_sha256': initial_archive_sha})

            ipa_bytes = b'PK\x03\x04fake-signed-ipa-payload'
            expected_ipa_sha = build_app.hashlib.sha256(ipa_bytes).hexdigest()

            def fake_export_run(cmd, **kwargs):
                export_dir = Path(cmd[cmd.index('-exportPath') + 1])
                export_dir.mkdir(parents=True, exist_ok=True)
                (export_dir / 'Go2China.ipa').write_bytes(ipa_bytes)
                return subprocess.CompletedProcess(cmd, 0)

            with mock.patch.object(build_app.subprocess, 'run', side_effect=fake_export_run):
                build_app.export('export', record)

            export_res = record.load('export-result.json')
            self.assertEqual(export_res['ipa_sha256'], expected_ipa_sha)
            record.save('ipa-verification.json', {
                'build': str(release['build']),
                'ipa_sha256': expected_ipa_sha,
            })

            # 1. Tamper Export IPA on disk -> upload must refuse before invoking xcodebuild.
            exported_ipa = work / 'Export/Go2China.ipa'
            exported_ipa.write_bytes(b'tampered-ipa-bytes')
            with mock.patch.object(build_app.subprocess, 'run') as run_mock:
                with self.assertRaises(build_app.ReleaseError):
                    build_app.export('upload', record)
                run_mock.assert_not_called()

            # Restore Export IPA, tamper archive binary -> upload must refuse before invoking xcodebuild.
            exported_ipa.write_bytes(ipa_bytes)
            app_bin.write_bytes(b'tampered-app-binary')
            with mock.patch.object(build_app.subprocess, 'run') as run_mock:
                with self.assertRaises(build_app.ReleaseError):
                    build_app.export('upload', record)
                run_mock.assert_not_called()

            # Restore archive binary, simulate Upload producing mismatched .ipa -> must fail closed.
            app_bin.write_bytes(b'original-app-binary')

            def fake_mismatched_upload(cmd, **kwargs):
                upload_dir = Path(cmd[cmd.index('-exportPath') + 1])
                upload_dir.mkdir(parents=True, exist_ok=True)
                (upload_dir / 'Go2China.ipa').write_bytes(b'different-uploaded-ipa')
                return subprocess.CompletedProcess(cmd, 0)

            with mock.patch.object(build_app.subprocess, 'run', side_effect=fake_mismatched_upload):
                with self.assertRaises(build_app.ReleaseError):
                    build_app.export('upload', record)
            self.assertEqual(record.load('upload-result.json')['returncode'], 1)

            # Clean retry with matching uploaded IPA succeeds and records verified SHA-256.
            (record.path / 'upload-result.json').unlink()
            for child in (work / 'Upload').iterdir():
                child.unlink()
            (work / 'Upload').rmdir()

            def fake_matching_upload(cmd, **kwargs):
                upload_dir = Path(cmd[cmd.index('-exportPath') + 1])
                upload_dir.mkdir(parents=True, exist_ok=True)
                (upload_dir / 'Go2China.ipa').write_bytes(ipa_bytes)
                return subprocess.CompletedProcess(cmd, 0)

            with mock.patch.object(build_app.subprocess, 'run', side_effect=fake_matching_upload):
                build_app.export('upload', record)
            upload_res = record.load('upload-result.json')
            self.assertEqual(upload_res['returncode'], 0)
            self.assertEqual(upload_res['ipa_sha256'], expected_ipa_sha)
            self.assertEqual(upload_res['uploaded_ipa_sha256'], expected_ipa_sha)

    def test_export_and_upload_fail_closed_when_archive_verification_missing_or_invalid(self):
        """P1-4: export and upload must refuse to run if archive-verification.json or its SHA-256 is missing."""
        release = self.manifest['release']
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            work = tmp_path / 'work'
            archive_path = work / 'Go2China.xcarchive'
            app_bin = archive_path / 'Products/Applications/CJProbeApp.app/CJProbeApp'
            app_bin.parent.mkdir(parents=True)
            app_bin.write_bytes(b'app-binary')
            record = build_app.Record(tmp_path / 'record')
            record.save('state.json', {
                'sha': 'c' * 40,
                'work': str(work),
                'archive': str(archive_path),
                'rehearsal': False,
                'release': release,
                'flags': {},
            })

            # Missing archive-verification.json -> export and upload both refuse without calling xcodebuild.
            with mock.patch.object(build_app.subprocess, 'run') as run_mock:
                with self.assertRaises(build_app.ReleaseError):
                    build_app.export('export', record)
                with self.assertRaises(build_app.ReleaseError):
                    build_app.export('upload', record)
                run_mock.assert_not_called()

            # Invalid archive_app_sha256 -> export and upload both refuse without calling xcodebuild.
            record.save('archive-verification.json', {'archive_app_sha256': 'not-a-sha256'})
            with mock.patch.object(build_app.subprocess, 'run') as run_mock:
                with self.assertRaises(build_app.ReleaseError):
                    build_app.export('export', record)
                with self.assertRaises(build_app.ReleaseError):
                    build_app.export('upload', record)
                run_mock.assert_not_called()

    def test_cli_channel_appstore_routes_check_app_simulator_and_export_options(self):
        """P2-4: main() CLI exposes --channel appstore for check-app, simulator, archive, and export options."""
        self.assertIs(build_app.export_options('export', channel='beta')['testFlightInternalTestingOnly'], True)
        self.assertIs(build_app.export_options('export', channel='appstore')['testFlightInternalTestingOnly'], False)
        sim_cmd = build_app.appstore_simulator_command(self.manifest, Path('dd'))
        self.assertEqual(sim_cmd[sim_cmd.index('-scheme') + 1], 'G2CAppStore')
        self.assertEqual(sim_cmd[sim_cmd.index('-configuration') + 1], 'AppStore')
        self.assertIn('G2C_COMMERCE_PREVIEW_MODE_ENABLED=NO', sim_cmd)
        self.assertIn('G2C_CHAT_REVIEW_CONSENT_ENABLED=NO', sim_cmd)
        self.assertIn('G2C_COMMERCE_ESIM_ENABLED=NO', sim_cmd)
        self.assertIn('G2C_COMMERCE_HOTEL_ENABLED=NO', sim_cmd)
        self.assertIn('G2C_TRIP_PASS_STORE_ENABLED=NO', sim_cmd)

        with tempfile.TemporaryDirectory() as tmp:
            app = Path(tmp) / 'CJProbeApp.app'
            app.mkdir()
            info = {
                'CFBundleIdentifier': build_app.BUNDLE_ID,
                'CFBundleShortVersionString': '1.0.0',
                'CFBundleVersion': '1',
                'CFBundleDisplayName': 'Go2China',
                'CFBundleExecutable': 'CJProbeApp',
                'G2CAppStoreRelease': True,
                'G2CDemoBeta': False,
                'G2CStorefrontPolicy': 'overseas_excluding_mainland_china',
                'UIDeviceFamily': [1],
                **{k: 'usage' for k in build_app.REQUIRED_USAGE_KEYS},
                **build_app.appstore_expected_flags(self.manifest),
            }
            (app / 'Info.plist').write_bytes(plistlib.dumps(info))
            (app / 'CJProbeApp').write_bytes(b'\0' + build_app.APPSTORE_API + b'\0')
            self.assertEqual(build_app.main(['check-app', str(app), '--channel', 'appstore']), 0)


if __name__ == '__main__':
    unittest.main()
