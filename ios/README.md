# G2C for iOS

Open [CJProbeApp.xcodeproj](CJProbeApp.xcodeproj) for the **G2C App**. The Xcode project kept its early name. The separate `CJProbe` command line tool only checks a local API connection.

| Task | Start here |
|---|---|
| Run the App or choose an acceptance suite | [App guide](App/README.md) and [SwiftUI entry point](App/CJProbeApp.swift) |
| Work on Lio screens, routing or the engineering shell | [CJShell package](Modules/CJShell/README.md) |
| Trace sign-in, message recovery or Trip confirmation | [CJAuth](Modules/CJAuth/README.md) · [CJMessageClient](Modules/CJMessageClient/README.md) · [CJTripClient](Modules/CJTripClient/README.md) |
| Check the API client and its generated types | [CJFoundation manifest](Package.swift) and [CJAPI](Sources/CJAPI/) |
| Test build configuration parsing | [G2CDevelopmentConfiguration](App/Package.swift) is a macOS test package. Its source list excludes the SwiftUI App entry. |

## Packages and builds

Run examples from the repository root. The [Xcode target](CJProbeApp.xcodeproj/project.pbxproj) requires iOS 17. The Swift packages declare macOS 14 for host tests and, where applicable, iOS 17. Use a toolchain that supports the manifests (Swift tools 6.0 and 6.1) and the SDKs the selected tests use. Simulator suite requirements vary.

```sh
python3 -B .github/scripts/swift_packages.py
swift test --force-resolved-versions --package-path ios/Modules/CJShell
```

The first command compares tracked iOS manifests with the [CI inventory](../.github/swift-packages.json) without building. The second tests one package on the host. Substitute another inventory path for a narrower task. In particular, `--package-path ios` tests the root package alone. Use the checked-in manifests and lockfiles. Older module notes about fixed Git exports, preparation scripts and individual test counts describe historical candidates. See the [evidence archive](../docs/evidence.md).

To compile the Debug App without launching a simulator, set `CJ_DERIVED_DATA` to a dedicated build directory outside the checkout:

```sh
xcodebuild -project ios/CJProbeApp.xcodeproj -scheme CJProbeApp -configuration Debug \
  -destination 'generic/platform=iOS Simulator' -derivedDataPath "${CJ_DERIVED_DATA:?set a build directory}" \
  ARCHS=arm64 ONLY_ACTIVE_ARCH=YES CODE_SIGNING_ALLOWED=NO build
```

When selected, the [CI Swift job](../.github/workflows/ci.yml) builds the App for the simulator, checks a Beta build with all listed flags on, and [runs package tests](../.github/scripts/swift_packages.py) on macOS (both debug and release for `ios/App`). This checks compilation, flag wiring and host tests. It cannot establish which flags ship, whether UI flows pass or whether a real provider works.

## Local API probe

With the [backend dependencies](../backend/README.md) installed, build the CLI and start the loopback server in one terminal:

```sh
./scripts/swift.sh build --product CJProbe
CJ_ENV=local ./scripts/start-local.sh 18765
```

In another terminal, from the same checkout:

```sh
CJ_ENV=local CJ_API_BASE_URL=http://127.0.0.1:18765 uv run --locked python -B scripts/check_wire.py
uv run --locked python -B scripts/check_redirects.py
```

Stop the server you started when finished. Both checks expect `ios/.build/debug/CJProbe`. The wire check covers success, a genuine 404 and invalid configuration. [ProbeConnection](Sources/CJAPI/ProbeConnection.swift) requires explicit local HTTP on IPv4 loopback with a port, rejects credentials, queries and fragments, uses an ephemeral session and checks the request UUID against the response header. It refuses redirects before dispatch, including loopback destinations. A missing or invalid receipt stays a failure. The probe does not retry or authenticate a traveler.

## Required-null compatibility in typed API generation

The [canonical schema](../contracts/api/openapi.json) requires some keys even when their value is null, including MESSAGE send status and original context references. The [iOS generator](scripts/generate_api.py) adapts the input for the pinned generator and uses `ExplicitJSONNull` for those branches. Missing keys and malformed objects must still fail. Keep the canonical limits, version and conditional context checks.

```sh
python3 -B ios/scripts/test_generate_api.py
python3 -B ios/scripts/generate_api.py --check
```

The first command tests the transformation. The second runs the Swift generator and compares its output with the checked-in SDK. When authorized to update the contract and generated files together, use the iOS generator without `--check`. Keep optional `--provenance` output outside Git. Never hand-edit generated Swift. The [root script](../scripts/generate.sh) also writes Swift from the raw schema in write mode and omits this compatibility step.
