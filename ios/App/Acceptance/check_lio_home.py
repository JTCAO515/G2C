"""Drive the actual Lio App in a simulator with sample replies only."""
import argparse
import hashlib
import base64
import importlib.util
import json
import plistlib
import os
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[3]
HERE = Path(__file__).resolve().parent



def recorded_trip_fixture():
    path = ROOT / "ios/Modules/CJTripClient/Tests/CJTripClientTests/Fixtures/STRUCTURED-V1.json"
    source = next(row for row in json.loads(path.read_text()) if row["name"] == "sources")
    content = json.loads(base64.b64decode(source["canonical_utf8_base64"]))
    trace = "B35279D6-8B42-466D-A55D-8A16B64BB270"
    envelope = {"version": "TRIP-structured-read.1", "request_id": trace}
    saved = {"trip_id": "trip:lio-map-demo", "version": 1, "content_sha256": source["sha256"]}
    detail = {**envelope, "trip": {**saved, "content": content}}
    listing = {**envelope, "trips": [{**saved, "title": content["title"], "content_version": content["content_version"]}],
               "next_after": None}

    def encoded(value):
        return base64.b64encode(json.dumps(value, separators=(",", ":")).encode()).decode()

    return encoded({"trace": trace, "list": encoded(listing), "detail": encoded(detail)})

def seed_translation_photo(simulator, output):
    source = output / "TranslationPhotoFixture.swift"
    image = output / "translation-synthetic-menu.png"
    source.write_text("""
import AppKit

let image = NSImage(size: NSSize(width: 800, height: 420), flipped: false) { bounds in
    NSColor.white.setFill()
    bounds.fill()
    let style: [NSAttributedString.Key: Any] = [
        .font: NSFont.systemFont(ofSize: 96),
        .foregroundColor: NSColor.black,
    ]
    ("Tea" as NSString).draw(at: NSPoint(x: 64, y: 250), withAttributes: style)
    ("Coffee" as NSString).draw(at: NSPoint(x: 64, y: 90), withAttributes: style)
    return true
}
let bitmap = NSBitmapImageRep(data: image.tiffRepresentation!)!
try bitmap.representation(using: .png, properties: [:])!.write(to: URL(fileURLWithPath: CommandLine.arguments[1]))
""")
    subprocess.run(["xcrun", "swift", str(source), str(image)], check=True)
    subprocess.run(["xcrun", "simctl", "bootstatus", simulator, "-b"], check=True)
    subprocess.run(["xcrun", "simctl", "addmedia", simulator, str(image)], check=True)


# #1894: the full LioHomeUITests audit runs on iOS 26 or later. On iOS 18.6 XCUITest's contrast audit samples
# unsteadily: the same build and screen failed "Contrast failed" 3 times in 15 repeats there (dark text on a light
# ground, plainly readable) and passed 15 of 15 on iOS 27.2. Other suites keep their own simulators; the App's
# minimum iOS is unchanged. Evidence: the 61 notes, c1-1843-1894-findings-1207.md.
MINIMUM_AUDIT_IOS = 26


def simulator_ios_major(simulator):
    """The iOS major version of the simulator with this UDID, or None if simctl does not list it."""
    listing = json.loads(subprocess.check_output(["xcrun", "simctl", "list", "devices", "--json"]))
    for runtime, devices in listing.get("devices", {}).items():
        if any(device.get("udid") == simulator for device in devices):
            version = runtime.rsplit(".", 1)[-1]
            if version.startswith("iOS-"):
                return int(version.split("-")[1])
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--simulator", required=True)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--build-dir", required=True, type=Path)
    parser.add_argument("--case", action="append", help="Run just this XCTest method. May be repeated.")
    parser.add_argument("--voiceover", action="store_true", help="Run the separate real VoiceOver engine walk; requires Xcode/iOS 27. The normal audit suite is unchanged.")
    parser.add_argument("--rd-launch", action="store_true", help="Build the R1 launch seal and animation enabled.")
    parser.add_argument("--tools", action="store_true", help="Select one or more OS-specific Tools cases.")
    parser.add_argument("--trip-canvas", action="store_true",
                        help="Run LioTripCanvasUITests with the trip home, canvas and roadbook switches on (#1995/#1996/#1997).")
    args = parser.parse_args()
    if args.tools and (args.voiceover or not args.case):
        parser.error("--tools requires explicit --case selections and cannot be combined with --voiceover")
    if args.trip_canvas and (args.tools or args.voiceover or args.rd_launch):
        parser.error("--trip-canvas runs its own suite and cannot be combined with --tools, --voiceover or --rd-launch")
    audit_suite = not (args.voiceover or args.tools or args.trip_canvas) and args.case != ["testColdLaunchKeepsComposerAvailable"]
    if audit_suite:
        major = simulator_ios_major(args.simulator)
        if major is None or major < MINIMUM_AUDIT_IOS:
            parser.error(f"The LioHomeUITests audit suite runs on an iOS {MINIMUM_AUDIT_IOS} or later simulator "
                         f"(this one: {'not found' if major is None else f'iOS {major}'}); iOS 18 samples contrast unsteadily (#1894)")
    output, build = args.output.resolve(), args.build_dir.resolve()
    if output.is_relative_to(ROOT):
        parser.error("Keep evidence outside the repository")
    if build.is_relative_to(ROOT) and not build.is_relative_to(ROOT / ".dd"):
        parser.error("Keep the build outside the repository or under its .dd directory")
    output.mkdir(parents=True, exist_ok=False)
    if args.tools and any(case in args.case for case in (
        "testToolsPhotoPickerPairsRelayFixtureLinesOnIOS17", "testToolsPhotoQuotaOffersRetryWithoutLocalRecognitionOnIOS17",
        "testToolsPhotoRemainsAvailableAfterSignInErrorOnIOS17",
        "testToolsEmptyPhotoAsksForAnotherAngle",
        "testToolsPhotoTimeoutRetriesWithTheSameImageRequest",
        "testToolsPhotoShowsPositionedTranslationAndLineComparison",
    )):
        seed_translation_photo(args.simulator, output)

    spec = importlib.util.spec_from_file_location("trip_acceptance", ROOT / "scripts/check_ios_trip_confirm.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    builder = object.__new__(module.XCTestDriver)
    builder.directory = output
    builder.write_project(0)
    tests = (HERE / ("LioVoiceOverUITests.swift" if args.voiceover else "LioHomeUITests.swift")).read_text()
    if args.tools:
        tests += "\n" + (HERE / "LioToolsMediaUITests.swift").read_text()
        tests += "\n" + (HERE / "LioToolsRelayUITests.swift").read_text()
        tests += "\n" + (HERE / "LioToolsKeyboardUITests.swift").read_text()
        tests += "\n" + (HERE / "LioTaxiUITests.swift").read_text()
        tests += "\n" + (HERE / "LioHotelUITests.swift").read_text()
        tests += "\n" + (HERE / "LioToolsLocalSupportUITests.swift").read_text()
        tests += "\n" + (HERE / "LioToolsPlaceToolsUITests.swift").read_text()
        tests += "\n" + (HERE / "LioToolsMetroVisualUITests.swift").read_text()
        if "testDebugDialUsesTheConfiguredNumberWithoutCalling" in (args.case or []):
            number = os.environ.get("G2C_LOCAL_SUPPORT_TEST_PHONE", "")
            if len(number) != 11 or not number.isascii() or not number.isdecimal():
                parser.error("Supply the designated local telephone fixture in G2C_LOCAL_SUPPORT_TEST_PHONE")
            tests = tests.replace('"__LOCAL_SUPPORT_TEST_PHONE__"', json.dumps(number))
    if args.trip_canvas:
        tests += "\n" + (HERE / "LioTripCanvasUITests.swift").read_text()
    (output / "G2CControl.swift").write_text(tests.replace("__LIO_RECORDED_TRIP_FIXTURE__", recorded_trip_fixture()))
    project = output / "G2CAcceptance.xcodeproj"
    settings = project / "project.pbxproj"
    app_source = ROOT / "ios/App/CJProbeApp.swift"
    generated_source = output / app_source.name
    app = app_source.read_text()
    preview = '        if let encoded = ProcessInfo.processInfo.environment["G2C_LIO_PREVIEW_TRIP"] {'
    if app.count(preview) != 1:
        raise ValueError("Expected a single sample preview")
    fixture_routes = (
        '        if ProcessInfo.processInfo.arguments.contains("--lio-position-persistence-acceptance") {\n'
        '            LioPositionPersistenceFixture(shell: shell)\n'
        '        } else if ProcessInfo.processInfo.arguments.contains("--lio-root-activation-failure-acceptance") {\n'
        '            LioRootActivationFailureFixture(shell: shell)\n'
        '        } else if ProcessInfo.processInfo.arguments.contains("--lio-read-failure-acceptance") {\n'
        '            LioReadFailureFixture(shell: shell)\n'
        '        } else if ProcessInfo.processInfo.arguments.contains("--lio-exploration-home-acceptance") {\n'
        '            LioExplorationHomeFixture(shell: shell)\n'
        '        } else if ProcessInfo.processInfo.arguments.contains("--lio-result-visibility-acceptance") {\n'
        '            LioResultVisibilityFixture()\n'
        '        } else if ProcessInfo.processInfo.arguments.contains("--lio-streaming-acceptance") {\n'
        '            LioStreamingFixture(chinese: UserDefaults.standard.string(forKey: "cj.ui.language.v1") == "zh-Hans")\n'
        '        } else if ProcessInfo.processInfo.arguments.contains("--lio-thinking-lifecycle-acceptance") {\n'
        '            LioThinkingLifecycleFixture()\n'
        '        } else if ProcessInfo.processInfo.arguments.contains("--lio-retry-timing-acceptance") {\n'
        '            LioRetryTimingFixture(shell: shell)\n'
        '        } else if ProcessInfo.processInfo.arguments.contains("--lio-calendar-wire-acceptance") {\n'
        '            LioCalendarWireFixture(shell: shell)\n'
        '        } else if ProcessInfo.processInfo.arguments.contains("--lio-thinking-acceptance") {\n'
        '            LioThinkingFixture(chinese: UserDefaults.standard.string(forKey: "cj.ui.language.v1") == "zh-Hans")\n'
        '        } else if ProcessInfo.processInfo.arguments.contains("--lio-exploration-read-acceptance") {\n'
        '            LioExplorationReadFixture(chinese: UserDefaults.standard.string(forKey: "cj.ui.language.v1") == "zh-Hans")\n'
        '        } else if ProcessInfo.processInfo.arguments.contains("--lio-rich-itinerary-acceptance") {\n'
        '            LioRichItineraryFixture(chinese: UserDefaults.standard.string(forKey: "cj.ui.language.v1") == "zh-Hans")\n'
        '        } else if ProcessInfo.processInfo.arguments.contains("--lio-exploration-reply-acceptance") {\n'
        '            LioExplorationReplyFixture(chinese: UserDefaults.standard.string(forKey: "cj.ui.language.v1") == "zh-Hans")\n'
        '        } else if ProcessInfo.processInfo.arguments.contains("--lio-question-controls-acceptance") {\n'
        '            LioExplorationQuestionsFixture(chinese: UserDefaults.standard.string(forKey: "cj.ui.language.v1") == "zh-Hans")\n'
        '        } else if ProcessInfo.processInfo.arguments.contains("--lio-scene-privacy-acceptance") {\n'
        '            LioScenePrivacyFixture(shell: shell)\n'
        '        } else if ProcessInfo.processInfo.arguments.contains("--lio-session-recovery-acceptance") {\n'
        '            LioSessionRecoveryFixture(shell: shell)\n'
        '        } else if ProcessInfo.processInfo.arguments.contains("--lio-scroll-acceptance") {\n'
        '            LioScrollFixture(shell: shell)\n'
        '        } else if ProcessInfo.processInfo.arguments.contains("--lio-chat-history-acceptance") {\n'
        '            LioChatHistoryFixture(shell: shell)\n'
        '        } else if ProcessInfo.processInfo.arguments.contains("--lio-journey-acceptance") {\n'
        '            LioJourneyFixture(shell: shell)\n'
        '        } else if ProcessInfo.processInfo.arguments.contains("--lio-explore-acceptance") {\n'
        '            LioExploreFixture(chinese: UserDefaults.standard.string(forKey: "cj.ui.language.v1") == "zh-Hans", dark: UserDefaults.standard.string(forKey: "lio.ui.appearance.v1") == "dark", emptyLibrary: ProcessInfo.processInfo.arguments.contains("--lio-explore-empty-library"))\n'
        '        } else if ProcessInfo.processInfo.arguments.contains("--lio-place-tools-acceptance") {\n'
        '            LioPlaceToolsFixture(chinese: UserDefaults.standard.string(forKey: "cj.ui.language.v1") == "zh-Hans", dark: UserDefaults.standard.string(forKey: "lio.ui.appearance.v1") == "dark")\n'
        '        } else if ProcessInfo.processInfo.arguments.contains("--lio-currency-acceptance") {\n'
        '            LioCurrencyFixture(chinese: UserDefaults.standard.string(forKey: "cj.ui.language.v1") == "zh-Hans", dark: UserDefaults.standard.string(forKey: "lio.ui.appearance.v1") == "dark")\n'
        '        } else if ProcessInfo.processInfo.arguments.contains("--lio-timeline-acceptance") {\n'
        '            LioTimelineFixture(shell: shell, exerciseResend: ProcessInfo.processInfo.arguments.contains("--lio-resend-acceptance"))\n'
        '        } else ' + preview.lstrip()
    )
    fixtures = ("LioPositionPersistenceFixture.swift", "LioRootActivationFailureFixture.swift", "LioReadFailureFixture.swift", "LioScrollFixture.swift", "LioTimelineFixture.swift", "LioJourneyFixture.swift",
                "LioMemoryJourneyFixture.swift", "LioChatHistoryFixture.swift", "LioSessionRecoveryFixture.swift",
                "LioScenePrivacyFixture.swift", "LioExplorationQuestionsFixture.swift", "LioExplorationReplyFixture.swift", "LioRichItineraryFixture.swift", "LioExplorationReadFixture.swift", "LioThinkingFixture.swift", "LioExplorationHomeFixture.swift", "LioCalendarWireFixture.swift", "LioStreamingFixture.swift", "LioCurrencyFixture.swift", "LioPlaceToolsFixture.swift")
    beta_source = (ROOT / "ios/App/DemoBetaApp.swift").read_text()
    branch_start = beta_source.index("                LioSessionRecoveryView(language:")
    # The call ends at its last argument. DemoBetaApp's branch no longer closes with "} else {" (sign-in handoff), so
    # slicing to that marker pulled in the rest of the body and the generated App did not compile.
    branch_end = beta_source.index("signOut: signOut)", branch_start) + len("signOut: signOut)")
    recovery_branch = beta_source[branch_start:branch_end]
    # Keep the production recovery expression. The synthetic account host
    # provides sign-out without the production support-draft store.
    beta_root = """
private struct LioRootFailureView: View {
    let shell: ShellState
    let root: LioActivationFailureRoot
    private func signOut() { root.accounts.signOut() }
    var body: some View {
        if root.accounts.isResuming {
""" + recovery_branch + """
        } else {
            Text("Synthetic invitation fallback").accessibilityIdentifier("fixture.activation.invitation")
        }
    }
}
"""
    (output / "root-view-source.sha256").write_text(hashlib.sha256(recovery_branch.encode()).hexdigest() + "\n")
    generated_source.write_text(app.replace(preview, fixture_routes)
                                .replace("import CJLioUser\n", "@testable import CJLioUser\n")
                                + "\n" + "\n".join((HERE / name).read_text() for name in fixtures) + "\n" + beta_root)
    project_text = settings.read_text().replace("space.go2china.foundation.local", "space.go2china.lio.acceptance")
    project_text = project_text.replace(json.dumps(str(app_source)), json.dumps(str(generated_source)))
    if args.case == ["testColdLaunchKeepsComposerAvailable"]:
        assets = json.dumps(str(ROOT / "ios/Branding/LaunchAssets.xcassets"), ensure_ascii=False)
        project_text = project_text.replace("path = Branding/LaunchAssets.xcassets;", f"path = {assets};")
        # The actual flag keys are in Beta's plist branch. The synthetic Debug app uses the same flag reader.
        if args.rd_launch:
            source_plist = ROOT / "ios/App/Info.plist"
            test_plist = output / source_plist.name
            original = source_plist.read_text()
            end = original.rindex("</dict>")
            flag = "<key>G2CRDLaunchEnabled</key><string>$(G2C_RD_LAUNCH_ENABLED)</string>\n"
            test_plist.write_text(original[:end] + flag + original[end:])
            project_text = project_text.replace(json.dumps(str(source_plist)), json.dumps(str(test_plist)))
    if args.trip_canvas:
        # The canvas lives in the trip home, and its popular routes come from the trip home's Offline & export (the
        # Roadbook switch, #1997). The three keys are only in the Beta plist branch (all three are in release.on as of
        # build 60); the synthetic Debug app gets them the same way as --rd-launch.
        source_plist = ROOT / "ios/App/Info.plist"
        test_plist = output / source_plist.name
        original = source_plist.read_text()
        end = original.rindex("</dict>")
        test_plist.write_text(original[:end] + "<key>G2CTripHomeEnabled</key><string>YES</string>\n"
                              "<key>G2CTripCanvasEnabled</key><string>YES</string>\n"
                              "<key>G2CRoadbookEnabled</key><string>YES</string>\n" + original[end:])
        project_text = project_text.replace(json.dumps(str(source_plist)), json.dumps(str(test_plist)))
    if args.tools:
        project_text = project_text.replace('G2C_DEBUG_LOCAL_NETWORK=1"', 'G2C_DEBUG_LOCAL_NETWORK=1 G2C_TOOLS_PREVIEW_PLIST=1"')
    # PBX strings support literal Unicode paths. JSON's \u escapes are interpreted as text by Xcode.
    for path in (ROOT, output):
        project_text = project_text.replace(json.dumps(str(path))[1:-1],
                                            json.dumps(str(path), ensure_ascii=False)[1:-1])
    settings.write_text(project_text)
    if args.tools and any(case in args.case for case in (
        "testLocalSupportDraftReopensAndClearsWithoutSending",
        "testLocalSupportDraftRejectsOverflowAtLargestTextSize",
        "testMedicalCardRequiresDisclosureAndCanBeShownAndCleared",
    )):
        bundle = "space.go2china.lio.acceptance"
        entitlement = output / "LocalSupportDraft.entitlements"
        entitlement.write_bytes(plistlib.dumps({
            "application-identifier": bundle,
            "keychain-access-groups": [bundle],
        }))
        settings.write_text(settings.read_text().replace(
            json.dumps(str(ROOT / "ios/App/Development.entitlements"), ensure_ascii=False),
            json.dumps(str(entitlement), ensure_ascii=False),
        ))
    result = output / "lio-home.xcresult"
    env = {key: value for key, value in os.environ.items() if not key.startswith(("G2C_DEV_", "SIMCTL_CHILD_"))}
    suite = "G2CControl/LioVoiceOverUITests" if args.voiceover else "G2CControl/LioHomeUITests"
    if args.tools:
        suite = "G2CControl/LioToolsUITests"
    elif args.trip_canvas:
        suite = "G2CControl/LioTripCanvasUITests"
    elif args.case == ["testColdLaunchKeepsComposerAvailable"]:
        suite = "G2CControl/LioLaunchUITests"
    selectors = [f"-only-testing:{suite}/{case}" for case in args.case] if args.case else [f"-only-testing:{suite}"]
    command = [
        "xcodebuild", "-project", str(project), "-scheme", "G2CControl",
        "-destination", f"platform=iOS Simulator,id={args.simulator}",
        "-derivedDataPath", str(build), "-resultBundlePath", str(result),
        "-onlyUsePackageVersionsFromResolvedFile", "-parallel-testing-enabled", "NO",
        "ARCHS=arm64", "ONLY_ACTIVE_ARCH=YES", "CODE_SIGNING_ALLOWED=YES", "CODE_SIGN_IDENTITY=-",
        *(["G2C_RD_LAUNCH_ENABLED=YES", "G2C_RD_LAUNCH_IMAGE=LaunchSeal"] if args.rd_launch else []),
        *selectors, "test",
    ]
    with (output / "lio-home.log").open("w") as log:
        subprocess.run(command, cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT, check=True, timeout=600)
    summary = subprocess.check_output(["xcrun", "xcresulttool", "get", "test-results", "summary", "--path", str(result)])
    (output / "summary.json").write_bytes(summary)
    expected = 1 if args.voiceover else 4 if args.trip_canvas else 100
    assert json.loads(summary)["passedTests"] == (len(args.case) if args.case else expected), summary


if __name__ == "__main__":
    main()
