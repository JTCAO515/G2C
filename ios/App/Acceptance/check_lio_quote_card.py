"""Run RC-6 on a task-owned simulator and extract the exact locally shared PNGs."""
import argparse
import importlib.util
import json
import os
from pathlib import Path
import struct
import subprocess
import uuid

ROOT = Path(__file__).resolve().parents[3]
HERE = Path(__file__).parent
BUNDLE_ID = "space.go2china.quote.acceptance"
CARD_CASES = {
    "testLightCardFromTheSystemShareSheet": "light",
    "testDarkCardFromTheSystemShareSheet": "dark",
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    destination = parser.add_mutually_exclusive_group(required=True)
    destination.add_argument("--simulator")
    destination.add_argument("--build-only", action="store_true")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--build-dir", type=Path, required=True)
    parser.add_argument("--case", action="append")
    args = parser.parse_args()
    output = args.output.resolve()
    if output.is_relative_to(ROOT):
        parser.error("Keep evidence outside the worktree")
    output.mkdir(mode=0o700, parents=True, exist_ok=False)
    token = uuid.uuid4().hex

    spec = importlib.util.spec_from_file_location("trip_acceptance", ROOT / "scripts/check_ios_trip_confirm.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    builder = object.__new__(module.XCTestDriver)
    builder.directory = output
    builder.write_project(0)
    (output / "G2CControl.swift").write_bytes((HERE / "LioQuoteCardUITests.swift").read_bytes())

    original = ROOT / "ios/App/CJProbeApp.swift"
    source = original.read_text().replace("import CJLioUser\n", "@testable import CJLioUser\n")
    marker = "                    lioPreview\n"
    if source.count(marker) != 1:
        raise ValueError("Existing preview composition changed")
    source = source.replace(marker, "                    LioQuoteCardFixture(language: shell.language.lio)\n")
    fixture = (HERE / "LioQuoteCardFixture.swift").read_text().replace("__QUOTE_OUTPUT_TOKEN__", token)
    generated = output / original.name
    generated.write_text(source + "\n" + fixture)
    project = output / "G2CAcceptance.xcodeproj"
    pbx = project / "project.pbxproj"
    contents = pbx.read_text()
    # The generated PBX paths must keep Unicode worktree names literal for Xcode.
    for directory in (ROOT, output):
        escaped = json.dumps(str(directory))[1:-1]
        literal = json.dumps(str(directory), ensure_ascii=False)[1:-1]
        contents = contents.replace(escaped, literal)
    contents = contents.replace(json.dumps(str(original), ensure_ascii=False),
                                json.dumps(str(generated), ensure_ascii=False))
    pbx.write_text(contents.replace("space.go2china.foundation.local", BUNDLE_ID))

    suite = "G2CControl/LioQuoteCardUITests"
    selectors = [f"-only-testing:{suite}/{name}" for name in args.case] if args.case else [f"-only-testing:{suite}"]
    result = output / "quote-card.xcresult"
    platform = "generic/platform=iOS Simulator" if args.build_only else f"platform=iOS Simulator,id={args.simulator}"
    command = [
        "xcodebuild", "-project", str(project), "-scheme", "G2CControl",
        "-destination", platform,
        "-derivedDataPath", str(args.build_dir.resolve()), "-resultBundlePath", str(result),
        "-onlyUsePackageVersionsFromResolvedFile", "-parallel-testing-enabled", "NO",
        "ARCHS=arm64", "ONLY_ACTIVE_ARCH=YES", "CODE_SIGNING_ALLOWED=YES", "CODE_SIGN_IDENTITY=-",
        *selectors, "build-for-testing" if args.build_only else "test",
    ]
    environment = {key: value for key, value in os.environ.items() if not key.startswith(("G2C_DEV_", "SIMCTL_CHILD_"))}
    with (output / "quote-card.log").open("w") as log:
        subprocess.run(command, cwd=ROOT, env=environment, stdout=log, stderr=subprocess.STDOUT,
                       check=True, timeout=1200)
    if args.build_only:
        return
    summary = subprocess.check_output(["xcrun", "xcresulttool", "get", "test-results", "summary", "--path", str(result)])
    (output / "summary.json").write_bytes(summary)
    value = json.loads(summary)
    if value["passedTests"] != (len(args.case) if args.case else 5) or value["failedTests"] or value["skippedTests"]:
        raise RuntimeError(value)

    styles = [style for case, style in CARD_CASES.items() if not args.case or case in args.case]
    if styles:
        extract_cards(output, args.simulator, token, styles)


def extract_cards(output: Path, simulator: str, token: str, styles: list[str]) -> None:
    data_dir = subprocess.check_output(
        ["xcrun", "simctl", "get_app_container", simulator, BUNDLE_ID, "data"], text=True).strip()
    capture = Path(data_dir) / "Documents" / f"LioQuoteAcceptance-{token}"
    originals = []
    for style in styles:
        filename = f"quote-{style}.png"
        rendered = (capture / filename).read_bytes()
        if rendered[:16] != b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR" or struct.unpack(">II", rendered[16:24]) != (1080, 1350):
            raise ValueError(f"Unexpected quote format or size: {filename}")
        (output / filename).write_bytes(rendered)
        originals.append(rendered)
    if len(originals) == 2 and originals[0] == originals[1]:
        raise ValueError("Light and dark quote images are identical")


if __name__ == "__main__":
    main()
