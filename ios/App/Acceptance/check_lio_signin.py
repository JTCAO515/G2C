"""Actual invite client/account/Root over the B691 synthetic HTTP boundary.

No credential files, provider calls or existing simulator data are used. The
transport template is reused from the Root regression; product parsing stays
unchanged. Every invocation creates its own simulator and deletes it at the end.
"""
import argparse
import base64
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import plistlib
import subprocess
import threading
import time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

from check_lio_warm_root import TRACE, fixture_object

ROOT = Path(__file__).resolve().parents[3]
HERE = Path(__file__).parent
BASELINE = 'f15c126335717a334eba2044c4cd0ebc98c2bca1'


def source_pin():
    names = subprocess.check_output(['git', 'ls-files', 'ios'], cwd=ROOT, text=True).splitlines()
    files = [dict(path=name, sha256=hashlib.sha256((ROOT / name).read_bytes()).hexdigest()) for name in names
             if Path(name).suffix in ('.swift', '.py', '.json', '.plist', '.xcscheme')
             or Path(name).name in ('project.pbxproj', 'Package.resolved')]
    return dict(commit=subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip(),
                files_sha256=hashlib.sha256(json.dumps(files, sort_keys=True, separators=(',', ':')).encode()).hexdigest())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--build-dir', type=Path, required=True)
    parser.add_argument('--language', choices=('en', 'zh-Hans'), required=True)
    parser.add_argument('--appearance', choices=('light', 'dark'), default='light')
    parser.add_argument('--scenario', choices=('valid', 'malformed'), default='valid')
    parser.add_argument('--baseline-client', action='store_true')
    parser.add_argument('--new-signin', action='store_true', help='turn on G2CNewSignInScreenEnabled (#1891)')
    parser.add_argument('--signin-a', action='store_true', help='also turn on G2CSignInAEnabled (design A, #1883)')
    parser.add_argument('--signin-a-mock', action='store_true',
                        help='design A with the DEBUG password mock (formal sign-in on, nothing sent)')
    parser.add_argument('--splash', action='store_true',
                        help='splash E + T1 on top of design A (G2CSplashEEnabled); runs LioSplashUITests instead')
    parser.add_argument('--handoff', action='store_true',
                        help='turn on G2CSignInHandoffEnabled (SPEC §10, #2552) and run LioSignInHandoffUITests')
    parser.add_argument('--formal-server-off', action='store_true',
                        help='release flags (formal sign-in and design A on) against a server whose formal sign-in is '
                             'off: options answer 404 and only the invitation signs in')
    parser.add_argument('--reduce-motion', action='store_true', help='turn on Reduce Motion in the created simulator')
    parser.add_argument('--device-type', default='iPhone-15-Pro', help='simulator device type, e.g. iPhone-SE-3rd-generation')
    parser.add_argument('--runtime', default='iOS-17-5', help='simulator runtime, e.g. iOS-27-2')
    parser.add_argument('--wake-scenario', choices=('off', 'eyes', 'skip', 'voiceover', 'voiceover-gesture'), default='off')
    target = parser.add_mutually_exclusive_group()
    target.add_argument('--owned-simulator', help='UUID of a test-owned simulator; caller cleans it up')
    target.add_argument('--build-only', action='store_true', help='Compile the generated fixture without creating a simulator')
    args = parser.parse_args()
    if args.handoff and (args.splash or args.signin_a_mock):
        parser.error('The hand-off run signs in with the invitation, without the splash')
    if args.splash and args.signin_a_mock:
        parser.error('The splash run signs in with the invitation, not the password mock')
    if args.handoff and args.formal_server_off:
        parser.error('--handoff runs LioSignInHandoffUITests, which do not cover a server with formal sign-in off')
    if args.splash and args.formal_server_off:
        parser.error('--splash runs LioSplashUITests, which do not cover a server with formal sign-in off')
    if args.formal_server_off and args.signin_a_mock:
        parser.error('--formal-server-off uses the real formal client, not the mock')
    args.signin_a = args.signin_a or args.signin_a_mock or args.splash or args.handoff or args.formal_server_off
    args.new_signin = args.new_signin or args.signin_a
    if args.reduce_motion and (args.owned_simulator or args.build_only):
        parser.error('Reduce Motion is set only on a simulator this run creates')
    if args.wake_scenario != 'off' and (args.scenario != 'valid' or not (args.owned_simulator or args.build_only)):
        parser.error('Wake acceptance needs a valid sign-in and an explicitly owned simulator')
    output, build = args.output.resolve(), args.build_dir.resolve()
    if output.is_relative_to(ROOT) or build.is_relative_to(ROOT):
        parser.error('Keep generated projects and evidence outside the repository')
    output.mkdir(mode=0o700, parents=True, exist_ok=False)
    before = source_pin()
    simulator = args.owned_simulator
    if simulator is None and not args.build_only:
        simulator = subprocess.check_output(['xcrun', 'simctl', 'create', 'G2C-A-SignIn-Local-' + output.name,
            'com.apple.CoreSimulator.SimDeviceType.' + args.device_type, 'com.apple.CoreSimulator.SimRuntime.' + args.runtime],
            text=True).strip()
    report = dict(layer='local actual invite client/Root + synthetic HTTP only', simulator=simulator,
                  language=args.language, appearance=args.appearance, scenario=args.scenario, baseline_client=args.baseline_client,
                  new_signin=args.new_signin, signin_a=args.signin_a, signin_a_mock=args.signin_a_mock,
                  splash=args.splash, handoff=args.handoff, formal_server_off=args.formal_server_off,
                  reduce_motion=args.reduce_motion, device_type=args.device_type, runtime=args.runtime, wake_scenario=args.wake_scenario, build_only=args.build_only,
                  source=before, real_service='UNRUN', requests=[])
    lock = threading.Lock()

    def save():
        (output / 'report.json').write_text(json.dumps(report, indent=2) + '\n')

    class Server(BaseHTTPRequestHandler):
        def log_message(self, *unused): pass

        def send_json(self, value):
            raw = json.dumps(dict(request_id=TRACE, **value), separators=(',', ':')).encode()
            self.send_response(200)
            for key, val in [('Content-Type', 'application/json'), ('X-Request-ID', TRACE),
                             ('Cache-Control', 'no-store'), ('Content-Length', str(len(raw)))]:
                self.send_header(key, val)
            self.end_headers(); self.wfile.write(raw)

        def record(self, status=200):
            with lock:
                report['requests'].append(dict(method=self.command, path=urlsplit(self.path).path,
                                               status=status, time=datetime.now(timezone.utc).isoformat()))
                save()

        def body(self):
            if self.headers.get('Content-Length') is not None:
                size = int(self.headers['Content-Length'])
                if not 0 <= size <= 16384: raise ValueError('Fixture body size')
                return fixture_object(self.rfile.read(size))
            if self.headers.get('Transfer-Encoding', '').lower() != 'chunked': raise ValueError('Fixture body format')
            parts, size = [], 0
            while True:
                line = self.rfile.readline(128)
                if not line.endswith(b'\r\n'): raise ValueError('Fixture chunk header')
                amount = int(line.strip(), 16)
                if not 0 <= amount <= 16384 - size: raise ValueError('Fixture chunk size')
                if amount == 0:
                    if self.rfile.read(2) != b'\r\n': raise ValueError('Fixture ending')
                    return fixture_object(b''.join(parts))
                size += amount; part = self.rfile.read(amount)
                if len(part) != amount or self.rfile.read(2) != b'\r\n': raise ValueError('Fixture chunk length')
                parts.append(part)

        def do_POST(self):
            path = urlsplit(self.path).path
            try: value = self.body()
            except (ValueError, UnicodeError): self.record(400); self.send_error(400); return
            if path == '/v2/demo-invite-sessions':
                if value != dict(version='DEMO-invite-session.2', invite_code='D1-aaaaaaaaaaaa.bbbbbbbbbbbbbbbbbbbbbb', consent=True):
                    self.record(403); self.send_error(403); return
                self.record()
                if args.scenario == 'malformed': self.send_json(dict(version='broken-fixture')); return
                expiry = int(time.time()) + 604000
                subject = 'm4-synthetic-demo-aaaaaaaaaaaa'
                claims = dict(sub=subject, iss='https://local.g2c.invalid', aud='g2c-local', exp=expiry)
                payload = base64.urlsafe_b64encode(json.dumps(claims).encode()).decode().rstrip('=')
                self.send_json(dict(version='DEMO-invite-session.2', access_token='b691fixture.' + payload + '.synthetic',
                                    subject=subject, expires_at=datetime.fromtimestamp(expiry, timezone.utc).isoformat()))
            elif path == '/v4/cleanup-devices' and self.headers.get('Authorization', '').startswith('Bearer b691fixture.'):
                self.record()
                self.send_json(dict(version='CLEANUP-DEVICE@4', binding_id='binding-signin-fixture',
                    device_id=value['device_id'], state_ref=value['state_ref'], scope_digest='a' * 64,
                    device_token='DEVICE.SYNTHETIC.SIGNIN', server_time=1000, business_access='not_granted'))
            else: self.record(403); self.send_error(403)

        def do_GET(self):
            path = urlsplit(self.path).path
            if path == '/v2/account-signin-options' and args.formal_server_off:
                # Formal sign-in off on the server: the options route answers 404, as on Hong Kong today.
                self.record(404); self.send_error(404); return
            if not self.headers.get('Authorization', '').startswith('Bearer b691fixture.'):
                self.record(403); self.send_error(403); return
            if path not in ('/v1/message-receipts', '/v1/conversations', '/v1/needs', '/v1/lio/timeline',
                            '/v2/lio/timeline', '/v2/lio/messages') and not path.startswith('/v1/travel-context-actions/'):
                self.record(404); self.send_error(404); return
            self.record()
            if path == '/v1/message-receipts': self.send_json(dict(receipt=None))
            elif path == '/v1/conversations':
                self.send_json(dict(conversations=[dict(conversation_id='existing-' + str(i), generation='generation',
                    list_sequence=i + 1) for i in range(20)]))
            elif path == '/v1/needs': self.send_json(dict(needs=None))
            elif path.startswith('/v1/travel-context-actions/'): self.send_json(dict(receipt=None))
            elif path in ('/v1/lio/timeline', '/v2/lio/timeline'):
                self.send_json(dict(version='LIO-timeline.1' if path.startswith('/v1/') else 'LIO-timeline.2',
                    conversation_id='lio-dialogue-' + 'a' * 32, next_before=None, messages=[dict(
                        message_id='synthetic-existing-lio', text='Existing Lio question', answer='Existing Lio answer',
                        status='completed', sources=[])]))
            elif path == '/v2/lio/messages': self.send_json(dict(version='LIO-conversations.1', conversations=[]))
            else: self.send_error(404)

    server = ThreadingHTTPServer(('127.0.0.1', 0), Server)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        endpoint = 'http://127.0.0.1:' + str(server.server_port)
        spec = importlib.util.spec_from_file_location('trip_builder', ROOT / 'scripts/check_ios_trip_confirm.py')
        module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
        builder = object.__new__(module.XCTestDriver); builder.directory = output; builder.write_project(0)
        suite = 'LioSplashUITests.swift' if args.splash else 'LioSignInHandoffUITests.swift' if args.handoff else 'LioSignInUITests.swift'
        tests = (HERE / suite).read_text().replace('__SIGNIN_ENDPOINT__', endpoint)
        tests = tests.replace('__SIGNIN_LANGUAGE__', args.language).replace('__SIGNIN_SCENARIO__', args.scenario)
        tests = tests.replace('__SIGNIN_APPEARANCE__', args.appearance)
        tests = tests.replace('__SIGNIN_WAKE_SCENARIO__', args.wake_scenario)
        tests = tests.replace('__SIGNIN_NEW_SCREEN__', '1' if args.new_signin else '0')
        tests = tests.replace('__SIGNIN_A__', '1' if args.signin_a else '0')
        tests = tests.replace('__SIGNIN_A_MOCK__', '1' if args.signin_a_mock else '0')
        tests = tests.replace('__SIGNIN_FORMAL_OFF__', '1' if args.formal_server_off else '0')
        tests = tests.replace('__SIGNIN_REDUCE_MOTION__', '1' if args.reduce_motion else '0')
        zh = args.language == 'zh-Hans'
        tests = tests.replace('__SIGNIN_PASSWORD_DENIED__', '邮箱或密码不对' if zh else 'Email or password is incorrect')
        tests = tests.replace('__SIGNIN_WRONG_CODE__', '还可以再试 4 次' if zh else '4 tries left')
        tests = tests.replace('__SIGNIN_SIGNING_IN__', '正在登录' if zh else 'Signing in')
        tests = tests.replace('__SIGNIN_OK__', '好' if args.language == 'zh-Hans' else 'OK')
        tests = tests.replace('__SIGNIN_SOON_TEXT__', '即将开放' if args.language == 'zh-Hans' else 'coming soon')
        tests = tests.replace('__SIGNIN_ERROR_TEXT__', '登录暂未完成' if args.language == 'zh-Hans' else 'Sign-in could not be completed')
        (output / 'G2CControl.swift').write_text(tests)
        # Reuse the existing fail-closed B691 HTTP transport, extending only this
        # generated fixture's allowlist. The production endpoint stays fixed.
        transport = (HERE / 'LioWarmRootFixture.swift').read_text().split('@main struct LioWarmRootFixture: App')[0]
        assert transport.startswith('#if DEBUG')
        transport = transport.replace('private nonisolated final class WarmRootHTTP', 'nonisolated final class LioSignInFixtureHTTP')
        auth = 'request.value(forHTTPHeaderField: "Authorization")?.hasPrefix("Bearer b691fixture.") == true'
        assert transport.count(auth) == 1
        unsigned = ['/v2/demo-invite-sessions'] + (['/v2/account-signin-options'] if args.formal_server_off else [])
        transport = transport.replace(auth, '(request.value(forHTTPHeaderField: "X-G2C-SignIn-Fixture") == "synthetic-only" && ' + json.dumps(unsigned) + '.contains(original.path)) || ' + auth)
        marker = '"/v1/message-receipts",'
        transport = transport.replace(marker, marker + (' "/v2/account-signin-options",' if args.formal_server_off else '') + ' "/v1/conversations", "/v1/needs", "/v1/travel-context-actions/demo-starter-zh-travel", "/v1/travel-context-actions/demo-starter-en-travel",')
        transport = transport.replace('["/v4/cleanup-devices",', '["/v2/demo-invite-sessions", "/v4/cleanup-devices",')
        entry = ROOT / 'ios/App/CJProbeApp.swift'
        combined = output / 'SignInApp.swift'
        fixture = (HERE / 'LioSignInFixture.swift').read_text()
        if args.splash or args.handoff:
            # The App builds its account root in init, so its first frame is already the sign-in page with the splash
            # on it; the fixture's .task would put a "Fixture starting" frame first. Build it the App's way here.
            scene = '    var body: some Scene {\n'
            assert fixture.count(scene) == 1
            fixture = fixture.replace(scene, '''    init() {
        let shell = ShellState()
        _shell = State(initialValue: shell)
        do {
            try NoRedirectTransport.installB691LocalFixture(LioSignInFixtureHTTP.self)
            let ready = try DevelopmentAccountRoot(demo: shell)
            _root = State(initialValue: ready)
            if try !ready.fixtureHasNoSavedMaterial() { ready.accounts.restore() }
        } catch { _setupFailed = State(initialValue: true) }
    }

''' + scene)
        combined.write_text(entry.read_text().replace('@main\nstruct CJProbeApp: App', 'struct CJProbeApp: App')
                            + '\n' + transport + '\n#endif\n' + fixture)
        project = output / 'G2CAcceptance.xcodeproj'; pbx = project / 'project.pbxproj'; text = pbx.read_text()
        text = text.replace(json.dumps(str(entry)), json.dumps(str(combined)))
        text = text.replace('DEBUG G2C_LIO_APP', 'DEBUG G2C_LIO_APP G2C_DEMO_BETA')
        client_path = ROOT / 'ios/App/DemoInviteClient.swift'
        client = subprocess.check_output(['git', 'show', BASELINE + ':ios/App/DemoInviteClient.swift']).decode() if args.baseline_client else client_path.read_text()
        needle = 'let session = URLSession(configuration: configuration, delegate: DemoInviteRedirectBlocker(), delegateQueue: nil)'
        assert client.count(needle) == 2
        client = client.replace(needle, 'configuration.protocolClasses = [LioSignInFixtureHTTP.self]\n        configuration.httpAdditionalHeaders = ["X-G2C-SignIn-Fixture": "synthetic-only"]\n        ' + needle)
        generated_client = output / 'DemoInviteClient.swift'; generated_client.write_text(client)
        text = text.replace(json.dumps(str(client_path)), json.dumps(str(generated_client)))
        generated = [combined, generated_client]
        if args.formal_server_off:
            # The real formal client, through the same fixture boundary: its options request reaches the local 404.
            formal_path = ROOT / 'ios/App/AccountSignInClient.swift'
            formal = formal_path.read_text()
            needle = 'let session = URLSession(configuration: configuration, delegate: AccountSignInRedirectBlocker(), delegateQueue: nil)'
            assert formal.count(needle) == 1
            formal = formal.replace(needle, 'configuration.protocolClasses = [LioSignInFixtureHTTP.self]\n        configuration.httpAdditionalHeaders = ["X-G2C-SignIn-Fixture": "synthetic-only"]\n        ' + needle)
            generated_formal = output / 'AccountSignInClient.swift'; generated_formal.write_text(formal)
            assert text.count(json.dumps(str(formal_path))) >= 1
            text = text.replace(json.dumps(str(formal_path)), json.dumps(str(generated_formal)))
            generated.append(generated_formal)
        host = ROOT / 'ios/App/DevelopmentTripHost.swift'
        generated_host = output / 'DevelopmentTripHost.swift'
        generated_host.write_text(host.read_text() + '\n#if DEBUG && G2C_DEMO_BETA && targetEnvironment(simulator)\nextension DevelopmentAccountRoot { func fixtureHasNoSavedMaterial() throws -> Bool { try persistence.load() == nil } }\n#endif\n')
        text = text.replace(json.dumps(str(host)), json.dumps(str(generated_host)))
        text = text.replace('space.go2china.foundation.local', 'space.go2china.app').replace('space.go2china.foundation.control', 'space.go2china.signin.control')
        info = output / 'SignIn.Info.plist'; values = plistlib.loads((ROOT / 'ios/App/Info.plist').read_bytes())
        values.update(G2CDemoBeta=True, G2CB691LocalFixture=True)
        if args.new_signin: values['G2CNewSignInScreenEnabled'] = 'YES'
        if args.signin_a: values['G2CSignInAEnabled'] = 'YES'
        if args.splash:
            values['G2CSplashEEnabled'] = 'YES'
            # As in TestFlight builds (RS-1): the seal on the paper, which the splash's first frame must match.
            values['UILaunchScreen'] = dict(values['UILaunchScreen'], UIImageName='LaunchSeal')
            # The template points at Branding/ next to the project; without the catalog the App has no LaunchPaper.
            assets = json.dumps(str(ROOT / 'ios/Branding/LaunchAssets.xcassets'), ensure_ascii=False)
            assert text.count('path = Branding/LaunchAssets.xcassets;') == 1
            text = text.replace('path = Branding/LaunchAssets.xcassets;', f'path = {assets};')
        if args.handoff: values['G2CSignInHandoffEnabled'] = 'YES'
        if args.formal_server_off: values['G2CFormalSignInEnabled'] = 'YES'
        if args.wake_scenario != 'off': values['G2CRDWakeEnabled'] = 'YES'
        info.write_bytes(plistlib.dumps(values))
        text = text.replace(json.dumps(str(ROOT / 'ios/App/Info.plist')), json.dumps(str(info)))
        entitlements = output / 'SignIn.entitlements'
        entitlements.write_bytes(plistlib.dumps({'application-identifier': 'space.go2china.app', 'keychain-access-groups': ['space.go2china.app']}))
        text = text.replace(json.dumps(str(ROOT / 'ios/App/Development.entitlements')), json.dumps(str(entitlements)))
        pbx.write_text(text)
        report['sources'] = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in (*generated, generated_host, output / 'G2CControl.swift')}
        report['baseline_commit'] = subprocess.check_output(['git', 'rev-parse', BASELINE], text=True).strip() if args.baseline_client else None
        save()
        if args.reduce_motion:
            # Reduce Motion lives in the simulator's accessibility defaults; set it before the App starts.
            subprocess.run(['xcrun', 'simctl', 'boot', simulator], capture_output=True)
            subprocess.run(['xcrun', 'simctl', 'bootstatus', simulator, '-b'], check=True, capture_output=True, timeout=300)
            subprocess.run(['xcrun', 'simctl', 'spawn', simulator, 'defaults', 'write', 'com.apple.Accessibility',
                            'ReduceMotionEnabled', '-bool', 'true'], check=True)
        destination = 'generic/platform=iOS Simulator' if args.build_only else 'platform=iOS Simulator,id=' + simulator
        action = 'build-for-testing' if args.build_only else 'test'
        cmd = ['xcodebuild', '-project', str(project), '-scheme', 'G2CControl', '-destination', destination,
               '-derivedDataPath', str(build), '-resultBundlePath', str(output / 'signin.xcresult'), '-onlyUsePackageVersionsFromResolvedFile',
               '-parallel-testing-enabled', 'NO', 'ARCHS=arm64', 'ONLY_ACTIVE_ARCH=YES', 'CODE_SIGNING_ALLOWED=YES', 'CODE_SIGN_IDENTITY=-', action]
        env = {k: v for k, v in os.environ.items() if not k.startswith(('G2C_DEV_', 'SIMCTL_CHILD_'))}
        with (output / 'xcodebuild.log').open('w') as log:
            result = subprocess.run(cmd, cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT, timeout=900)
        report['xcodebuild_exit'] = result.returncode; save()
        report['source_unchanged'] = source_pin() == before; save()
        assert report['source_unchanged'], 'Source changed during the run; preserve result without qualifying it'
        if args.build_only:
            if result.returncode:
                raise SystemExit(result.returncode)
            return
        summary = subprocess.check_output(['xcrun', 'xcresulttool', 'get', 'test-results', 'summary', '--path', str(output / 'signin.xcresult')])
        (output / 'summary.json').write_bytes(summary); value = json.loads(summary)
        # Four tests: the largest-text case (--new-signin, not with the mock), the two password-page cases (mock only),
        # and the sign-in itself (always).
        passed = 1 + (1 if args.new_signin and not args.signin_a_mock else 0) + (2 if args.signin_a_mock else 0)
        if args.splash:
            # LioSplashUITests: first frame, midpoint, cold start, signed-in cold start; no splash shots under
            # Reduce Motion.
            passed = 2 if args.reduce_motion else 4
        # LioSignInHandoffUITests (SPEC §10): failed sign-in, sign-in hand-off, signed-in cold start; none skipped.
        total = 3 if args.handoff else 4
        if args.handoff: passed = 3
        assert value['passedTests'] == passed and value['failedTests'] == 0, (value['passedTests'], value['failedTests'])
        assert value['skippedTests'] == total - passed
        routes = [(r['method'], r['path']) for r in report['requests']]
        options = [r for r in report['requests'] if r['path'] == '/v2/account-signin-options']
        if args.formal_server_off:
            # The formal client asked once (404 is final; returning to the foreground may ask again), always before
            # the invitation, and got 404 each time; nothing else of formal sign-in was sent.
            assert options and all(r['method'] == 'GET' and r['status'] == 404 for r in options), options
            assert routes.index(('POST', '/v2/demo-invite-sessions')) > routes.index(('GET', '/v2/account-signin-options'))
            assert not any(p.startswith('/v2/account-') and p != '/v2/account-signin-options' for _, p in routes), routes
            routes = [r for r in routes if r != ('GET', '/v2/account-signin-options')]
        else:
            assert not options, options
        # The hand-off run also tries a wrong invitation first (refused with 403).
        assert routes.count(('POST', '/v2/demo-invite-sessions')) == (2 if args.handoff else 1)
        # #1891: the placeholder channels send nothing, so the invitation is the first request (the design A mock
        # sends nothing either).
        if args.new_signin: assert routes[0] == ('POST', '/v2/demo-invite-sessions'), routes[:3]
        assert not any(p.startswith(('/v1/conversations', '/v1/needs', '/v1/travel-context-actions')) for _, p in routes)
        assert not any(method == 'POST' and path not in ('/v2/demo-invite-sessions', '/v4/cleanup-devices') for method, path in routes)
        if args.scenario == 'malformed': assert len(routes) == 1
    finally:
        server.shutdown(); server.server_close(); save()
        if simulator is not None and args.owned_simulator is None:
            subprocess.run(['xcrun', 'simctl', 'shutdown', simulator], capture_output=True)
            # The simulator exists only for this run; delete it so they don't pile up on disk (JT 2026-11-26).
            subprocess.run(['xcrun', 'simctl', 'delete', simulator], capture_output=True)


if __name__ == '__main__': main()
