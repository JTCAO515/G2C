"""Run the RC-2 empty-chat acceptance on a task-owned iOS Simulator."""
import argparse
import importlib.util
import json
import os
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[3]
HERE = Path(__file__).parent
# #3432: the only case that expects G2C_RD_NO_HOME_PILLS_ENABLED on; every other case expects the row.
NO_PILLS_CASE = "testNoHomePillsKeepsGreetingIdeasAndInput"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--simulator", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--build-dir", type=Path, required=True)
    parser.add_argument("--case", action="append")
    parser.add_argument("--no-home-pills", action="store_true",
                        help=f"Build with G2CRDNoHomePillsEnabled=YES; without --case, run only {NO_PILLS_CASE}")
    args = parser.parse_args()
    if args.no_home_pills and not args.case:
        args.case = [NO_PILLS_CASE]
    output = args.output.resolve()
    if output.is_relative_to(ROOT):
        parser.error("Keep evidence outside the worktree")
    output.mkdir(parents=True, exist_ok=False)

    spec = importlib.util.spec_from_file_location("original_builder", ROOT / "scripts/check_ios_trip_confirm.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    builder = object.__new__(module.XCTestDriver)
    builder.directory = output
    builder.write_project(0)
    (output / "G2CControl.swift").write_bytes((HERE / "LioChatHomeUITests.swift").read_bytes())

    original = ROOT / "ios/App/CJProbeApp.swift"
    source = original.read_text().replace("import CJLioUser\n", "@testable import CJLioUser\n")
    marker = "                    lioPreview\n"
    if source.count(marker) != 1:
        raise ValueError("The preview composition changed")
    source = source.replace(marker, "                    LioChatHomeFixture(language: shell.language.lio)\n")
    generated = output / original.name
    generated.write_text(source + "\n" + (HERE / "LioChatHomeFixture.swift").read_text())

    original_plist = ROOT / "ios/App/Info.plist"
    fixture_plist = output / "ChatHomeInfo.plist"
    plist_source = original_plist.read_text()
    trip_flag = '<key>G2CTripHomeEnabled</key><string>$(G2C_TRIP_HOME_ENABLED)</string>\n'
    package = '<key>CFBundlePackageType</key><string>APPL</string>\n'
    if plist_source.count(package) != 1 or plist_source.count(trip_flag) != 1:
        raise ValueError("The fixture's Info.plist keys changed")
    fixture_source = plist_source.replace(trip_flag, "").replace(package, package + trip_flag)
    if args.no_home_pills:
        no_pills = '<key>G2CRDNoHomePillsEnabled</key><string>$(G2C_RD_NO_HOME_PILLS_ENABLED)</string>\n'
        if fixture_source.count(no_pills) != 1:
            raise ValueError("The fixture's G2CRDNoHomePillsEnabled key changed")
        # Like the trip flag, the key sits inside the preprocessed #if G2C_DEMO_BETA_PLIST block; lift it out.
        fixture_source = fixture_source.replace(no_pills, "").replace(
            package, package + '<key>G2CRDNoHomePillsEnabled</key><string>YES</string>\n')
    fixture_plist.write_text(fixture_source)

    project = output / "G2CAcceptance.xcodeproj"
    pbx = project / "project.pbxproj"
    # Keep non-ASCII worktree and artifacts paths literal in the generated PBX project.
    contents = pbx.read_text()
    for directory in (ROOT, output):
        escaped = json.dumps(str(directory))[1:-1]
        literal = json.dumps(str(directory), ensure_ascii=False)[1:-1]
        contents = contents.replace(escaped, literal)
    contents = contents.replace(json.dumps(str(original), ensure_ascii=False),
                                json.dumps(str(generated), ensure_ascii=False))
    contents = contents.replace(json.dumps(str(original_plist), ensure_ascii=False),
                                json.dumps(str(fixture_plist), ensure_ascii=False))
    pbx.write_text(contents.replace("space.go2china.foundation.local", "space.go2china.chathome.acceptance"))
    result = output / "chat-home.xcresult"
    suite = "G2CControl/LioChatHomeUITests"
    selectors = [f"-only-testing:{suite}/{name}" for name in args.case] if args.case else [f"-only-testing:{suite}"]
    if not args.case:
        # The full run is the flag-off build; the flag-on case would only skip there.
        selectors.append(f"-skip-testing:{suite}/{NO_PILLS_CASE}")
    command = [
        "xcodebuild", "-project", str(project), "-scheme", "G2CControl",
        "-destination", "platform=iOS Simulator,id=" + args.simulator,
        "-derivedDataPath", str(args.build_dir.resolve()), "-resultBundlePath", str(result),
        "-onlyUsePackageVersionsFromResolvedFile", "-parallel-testing-enabled", "NO",
        "ARCHS=arm64", "ONLY_ACTIVE_ARCH=YES", "CODE_SIGNING_ALLOWED=YES",
        "CODE_SIGN_IDENTITY=-", "G2C_TRIP_HOME_ENABLED=YES", *selectors, "test",
    ]
    environment = {key: value for key, value in os.environ.items() if not key.startswith(("G2C_DEV_", "SIMCTL_CHILD_"))}
    # xcodebuild hands TEST_RUNNER_-prefixed variables to the UI test runner without the prefix.
    environment.pop("TEST_RUNNER_G2C_EXPECT_NO_HOME_PILLS", None)
    if args.no_home_pills:
        environment["TEST_RUNNER_G2C_EXPECT_NO_HOME_PILLS"] = "1"
    with (output / "chat-home.log").open("w") as log:
        subprocess.run(command, cwd=ROOT, env=environment, stdout=log, stderr=subprocess.STDOUT,
                       check=True, timeout=1200)
    summary = subprocess.check_output(["xcrun", "xcresulttool", "get", "test-results", "summary", "--path", str(result)])
    (output / "summary.json").write_bytes(summary)
    value = json.loads(summary)
    if value["passedTests"] != (len(args.case) if args.case else 6) or value["failedTests"] or value["skippedTests"]:
        raise RuntimeError(value)


if __name__ == "__main__":
    main()
