"""Exercise Me in the native simulator with the passport build flag off or on."""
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
    parser.add_argument("--simulator", required=True)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--build-dir", required=True, type=Path)
    parser.add_argument("--enabled", action="store_true")
    parser.add_argument("--hierarchy", action="store_true", help="Exercise Me ordering and accessibility with the selected passport setting.")
    args = parser.parse_args()
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=False)

    spec = importlib.util.spec_from_file_location("trip_acceptance", ROOT / "scripts/check_ios_trip_confirm.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    builder = object.__new__(module.XCTestDriver)
    builder.directory = output
    builder.write_project(0)
    suite = "LioMeHierarchyUITests" if args.hierarchy else "LioPassportUITests"
    (output / "G2CControl.swift").write_bytes((HERE / f"{suite}.swift").read_bytes())
    project = output / "G2CAcceptance.xcodeproj"
    settings = project / "project.pbxproj"
    settings.write_text(settings.read_text().replace("space.go2china.foundation.local", "space.go2china.lio.acceptance"))

    case = "testPassportOnInFourAppearanceCombinations" if args.enabled else "testFlagOffKeepsCurrentMe"
    if args.hierarchy:
        case = "testMemoryPrivacyAndSettingsPrecedePreviews"
    result = output / "passport.xcresult"
    command = [
        "xcodebuild", "-project", str(project), "-scheme", "G2CControl",
        "-destination", f"platform=iOS Simulator,id={args.simulator}",
        "-derivedDataPath", str(args.build_dir.resolve()), "-resultBundlePath", str(result),
        "-disableAutomaticPackageResolution", "-onlyUsePackageVersionsFromResolvedFile",
        "-parallel-testing-enabled", "NO",
        "INFOPLIST_PREPROCESSOR_DEFINITIONS=G2C_DEBUG_LOCAL_NETWORK=1 G2C_DEMO_BETA_PLIST=1",
        "ARCHS=arm64", "ONLY_ACTIVE_ARCH=YES", "CODE_SIGNING_ALLOWED=YES", "CODE_SIGN_IDENTITY=-",
        f"-only-testing:G2CControl/{suite}/{case}",
    ]
    command.append("G2C_RD_PASSPORT_ENABLED=YES" if args.enabled else "G2C_RD_PASSPORT_ENABLED=NO")
    command.append("test")
    env = {key: value for key, value in os.environ.items() if not key.startswith(("G2C_DEV_", "SIMCTL_CHILD_"))}
    with (output / "passport.log").open("w") as log:
        subprocess.run(command, cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT, check=True, timeout=900)
    summary = subprocess.check_output(["xcrun", "xcresulttool", "get", "test-results", "summary", "--path", str(result)])
    (output / "summary.json").write_bytes(summary)
    counts = json.loads(summary)
    if counts["passedTests"] != 1 or counts["failedTests"] or counts["skippedTests"]:
        raise RuntimeError("The requested native test did not pass.")


if __name__ == "__main__":
    main()
