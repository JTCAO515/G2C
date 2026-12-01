"""Exercise the arrival invite in the native Me preview with the real build flags."""
import argparse
import importlib.util
import json
import os
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[3]
HERE = Path(__file__).resolve().parent


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument("--simulator", help="UUID of a test-owned simulator")
    target.add_argument("--build-only", action="store_true", help="Compile without booting a simulator")
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--build-dir", required=True, type=Path)
    parser.add_argument("--mode", required=True, choices=("passport", "legacy", "off"))
    args = parser.parse_args()
    output, build = args.output.resolve(), args.build_dir.resolve()
    if output.is_relative_to(ROOT) or build.is_relative_to(ROOT):
        parser.error("Keep generated projects and evidence outside the repository")
    output.mkdir(parents=True, exist_ok=False)

    spec = importlib.util.spec_from_file_location("trip_acceptance", ROOT / "scripts/check_ios_trip_confirm.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    builder = object.__new__(module.XCTestDriver)
    builder.directory = output
    builder.write_project(0)
    tests = (HERE / "LioArrivalInviteUITests.swift").read_text()
    (output / "G2CControl.swift").write_text(tests.replace("__INVITE_MODE__", args.mode))
    project = output / "G2CAcceptance.xcodeproj"
    settings = project / "project.pbxproj"
    settings.write_text(settings.read_text().replace("space.go2china.foundation.local", "space.go2china.lio.acceptance"))

    destination = "generic/platform=iOS Simulator" if args.build_only else f"platform=iOS Simulator,id={args.simulator}"
    result = output / "arrival-invite.xcresult"
    command = [
        "xcodebuild", "-project", str(project), "-scheme", "G2CControl",
        "-destination", destination,
        "-derivedDataPath", str(build), "-resultBundlePath", str(result),
        "-disableAutomaticPackageResolution", "-onlyUsePackageVersionsFromResolvedFile",
        "-parallel-testing-enabled", "NO",
        "INFOPLIST_PREPROCESSOR_DEFINITIONS=G2C_DEBUG_LOCAL_NETWORK=1 G2C_DEMO_BETA_PLIST=1",
        "MARKETING_VERSION=0.1", "CURRENT_PROJECT_VERSION=1",
        "ARCHS=arm64", "ONLY_ACTIVE_ARCH=YES", "CODE_SIGNING_ALLOWED=YES", "CODE_SIGN_IDENTITY=-",
        f"G2C_RD_SHARE_ENABLED={'NO' if args.mode == 'off' else 'YES'}",
        f"G2C_RD_PASSPORT_ENABLED={'YES' if args.mode == 'passport' else 'NO'}",
        "-only-testing:G2CControl/LioArrivalInviteUITests/testInvitationEntryAndDraft",
        "build-for-testing" if args.build_only else "test",
    ]
    env = {key: value for key, value in os.environ.items() if not key.startswith(("G2C_DEV_", "SIMCTL_CHILD_"))}
    with (output / "arrival-invite.log").open("w") as log:
        subprocess.run(command, cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT, check=True, timeout=600)
    if args.build_only:
        return
    summary = subprocess.check_output(["xcrun", "xcresulttool", "get", "test-results", "summary", "--path", str(result)])
    (output / "summary.json").write_bytes(summary)
    counts = json.loads(summary)
    if counts["passedTests"] != 1 or counts["failedTests"] or counts["skippedTests"]:
        raise RuntimeError("The requested native test did not pass.")


if __name__ == "__main__":
    main()
