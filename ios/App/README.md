# G2C App and local acceptance

Open [CJProbeApp.xcodeproj](../CJProbeApp.xcodeproj) in Xcode. See [iOS builds and packages](../README.md) for the unsigned build and host tests. For launch behavior, follow the [shared schemes](../CJProbeApp.xcodeproj/xcshareddata/xcschemes/) to [CJProbeApp.swift](CJProbeApp.swift).

| Scheme / configuration | What opens |
|---|---|
| `CJProbeApp` / Debug | Engineering shell with optional development profiles. For a sample Lio conversation, launch on a simulator with `--lio-preview` and no `G2C_DEV_*` variables. |
| `G2CBeta` / Beta | [DemoBetaRootView](DemoBetaApp.swift) handles account and sign-in state, including invitation and consent. With a session, Lio uses the account's message service. Formal sign-in depends on build flags and [provider configuration](AccountSignInClient.swift). Beta can contact real services. |
| `G2CProduction` / Production | Lio opens with `service: .unavailable` and demo mode off. This configuration does not activate Beta login. |
| Release configuration | Disconnected engineering shell used by negative tests. |

The [App package](Package.swift) tests configuration parsing on macOS. To exercise the UI use the appropriate suite below. Use a disposable simulator owned by the task, keep evidence and build directories outside the checkout, and clean up the simulator and build products afterwards. A local run gives no permission to sign in to Beta, access a real account or publish a build.

## Conversation and accessibility

Run from the repository root against a booted simulator:

```sh
python3 -B ios/App/Acceptance/check_lio_home.py \
  --simulator '<simulator-UDID>' --output '<new-external-output-directory>' \
  --build-dir '<external-derived-data-directory>'
```

The full [Lio home audit](Acceptance/check_lio_home.py) requires iOS 26 or later (#1894). Earlier runtimes produced unstable contrast samples. The App deployment target remains iOS 17. Use `--voiceover` separately with Xcode and iOS 27. `--tools` needs explicit `--case` selections. `--trip-canvas` selects a separate suite and cannot be combined with Tools, VoiceOver or `--rd-launch`.

The suite enables Reduce Motion and restores it afterwards. Motion-specific cases turn it off. Audits wait for `lio.progress` to disappear. Contrast runs before checks that resize text. A first contrast finding is attached as evidence and sampled again on the unchanged screen. By default, a repeated contrast finding fails and other audit types fail on the first report. The helper retains evidence for specific elements obscured by the floating tab bar or crossing the navigation bar edge. Tab buttons remain in scope.

In `testExplorationQuestionsLargeText`, the top audit runs with the title fully visible. At the bottom, a contrast issue on an element reaching into the status bar is retained as evidence only. This exception is local to that scroll position and case. See [LioHomeUITests](Acceptance/LioHomeUITests.swift) for the assertions and [LioCopyTests](../Modules/CJShell/Tests/CJLioUserTests/LioCopyTests.swift) for the separate package-level copy scan.

## DEBUG simulator Trip host

These inputs select the direct local Trip fixture in [DevelopmentSessionConfiguration](DevelopmentSessionConfiguration.swift). The ordinary Release build ignores them. Separately compiled device acceptance has its own [scope](Acceptance/M4-ACCEPTANCE.md) and requires explicit authorization.

- `G2C_DEV_API_BASE_URL`: exactly `http://127.0.0.1:<port>` (no credentials, query,
  fragment or non-root path), checked by `readEndpoint`.
- `G2C_DEV_TOKEN`: a local token from `scripts/dev_auth.py token`, supplied via
  `SIMCTL_CHILD_`; memory only, never persisted or written to Keychain/logs.
- Optional `G2C_DEV_PROPOSAL_ID`: preselects an existing local fixture proposal.

This is a trusted operator fixture root, not a production identity verifier. Local
dev issuer/audience/subject metadata only partitions simulator storage; the actual
API verifies the JWT and ownership on every request. Renewing a token for the same
local subject preserves the namespace; another subject gets a separate namespace.
No Supabase session or production CJAuth path is changed.

`SessionPersistence` is memory-only. `ScopedMessageKeyProvider` manages a random
simulator-Keychain key, separate from the token. `TripPendingStore` lives under the
App's Application Support `G2CDevelopmentTrip/<environment>/<account>` directory
(0700). Missing keys with existing data fail closed; keys/records are never erased
to recover availability. Restart restores original actions for query only.

The explicit host grants `TripLiveWrites` for the signed `app_from_environment`
fixture. The proposal screen keeps its
decision/result card after an action ID is assigned; an original action cannot be
replaced by re-reading the draft while its outcome is unknown.
After that original reaches a verified terminal outcome, a different explicitly
selected proposal can be read and decided without removing the historical record.

## Local account flow (#161)

An explicit `G2C_DEV_ACCOUNT_MODE=1` selects the account flow instead of the legacy
direct Trip fixture above. It still requires the exact loopback base URL. Optional
`G2C_DEV_ACCOUNTS` is a JSON object from display label to operator-supplied local
token; these inputs remain in memory. Omit it (or use `{}`) to test restoration
without injecting any token. No production login, password collection or OTP is
enabled. In this engineering shell the controls are under Memory → Account.

Each sign-in first clears visible private content and retires the previous request.
A protected `GET /v1/message-receipts` verifies current server identity and invitation;
only then does the host save credential bytes using `KeychainSessionStore` in its
explicit endpoint-specific namespace (`M1.Development.Active`). No token is written
to UserDefaults or App files. The Trip host borrows the verified session operation;
invalidating Trip views does not clear the account's Keychain credential.

Restore is a user action. Relaunch does not automatically load credentials. Logout
stores the existing nonsecret block marker, so relaunch/restore cannot revive a
logged-out account. Network uncertainty keeps saved credentials and grants no new
private view. Backgrounding fences private content; foreground revalidates only
an already-active in-memory session, without an automatic Keychain load. Account
switches and logout invalidate outstanding results before callbacks can publish.

Native acceptance uses the actual App, a new private PG with the registered
migrations, and the signed local API. Its external XCTest project has an isolated
bundle/Keychain namespace and tests English/Chinese login, switching, logout,
relaunch without token injection, denied/expired/offline states and delayed old
responses. A Release variant receives the same development inputs but must remain
disconnected. The harness scans App files for token bytes; no secrets or runtime
databases belong in the repository.

```sh
CJ_PG_BINDIR='<PG17>/bin' uv run --locked python -B \
  ios/App/Acceptance/check_development_accounts.py \
  --simulator '<iOS-17.5-UDID>' --output '<external-output-directory>'
```

## Formal sign-in, local L1/L0 (#1883)

`check_formal_signin.py` runs Apple, Google and email sign-in once each, then signs
out from the Me tab, on a simulator. Each case checks the Lio home, a saved
session and a pool-account subject. Before sign-out the Apple and Google cases
terminate the process and relaunch through CJProbeApp. They require the same
verified account without another sign-in. The fixture observes the host and does
not call restore. Beta only records eligibility after a fresh Apple or Google
confirmation. Older sessions without provider evidence still require user action.
See [the session policy](../Modules/CJAuth/SESSION-STORE.md).
After sign-out the suite checks the sign-in screen
again and the Keychain session slot. The slot must hold only the non-secret
block marker that `KeychainSessionStore.clearAndBlock` writes, with no session
bytes and no subject. A cold start after logout must restore nothing.
The Apple case also checks the English and Chinese interrupted sign-out screens.
The generated simulator fixture makes both file changes fail and rejects the
Keychain clear twice. It then restores write access and checks that retry clears
the session, including after a process restart. This does not prove that force
quitting before any durable write can block a still-valid grant. The three
subjects must differ.

Server side, everything runs in one local process. It starts a private PG 17 with
every migration, opens seven pool accounts through `demo_accounts.manage(..., 'pool')`
and loads the real `cj_auth` worker core with `formal_signin.load_worker`. Local
test providers stand in for Apple and Google: a test JWKS from locally generated RSA
keys, passed in `CJ_FORMAL_SIGNIN_TEST_JWKS_JSON`. The real API and signer socket
are served on 127.0.0.1. Email codes stay in the process. The UI test reads them
from the test-only route `/__fixture/email-code`.

App side, only the generated copy is changed. A fixture `URLProtocol` forwards every
Beta-origin request to the loopback server. **The system Sign in with Apple sheet is
replaced**: `appleToken(_:)` asks the local provider for an Apple-shaped token,
carrying the nonce the sheet would have received. Google gets a synthetic client ID.
Its authorization page and token endpoint are local. The App's own PKCE, state and
nonce code is unchanged, and the local token endpoint checks the PKCE verifier.
`G2CNewSignInScreenEnabled` and `G2CFormalSignInEnabled` are set to `YES` in the
copy's Info.plist only.

Before the UI, the script runs the L0 controls and negative cases over HTTP against the same API:

- Apple and Google: tampered signature or claims, expired, unknown kid, wrong key,
  wrong aud, wrong iss, nonce mismatch, nonce replay, and a token sent for the
  other provider.
- Email: wrong code, unknown challenge, another challenge's code, replay, expired
  code, and the link method used on an email challenge.
- Email: the link method on a fresh, unspent email challenge with its right code
  (refused by kind; the same code then signs in by email).
- Password (ACCOUNT-SIGNIN@1.1): register refused for length, a common password and
  the email itself (each `400 ACCOUNT_PASSWORD_REJECTED` with its `password_rule`,
  spending nothing) and for a wrong code; then the same code registers. The spent
  code cannot set a password again. Wrong password and unknown email get the same
  `401` body. A reset keeps the account; the old password is then refused.
- Isolation between accounts: another identity carrying A's verified email gets
  `409 ACCOUNT_LINK_REQUIRED`, A cannot see B's receipt or timeline, A's token
  rewritten to B's sub is refused, and renewing A returns A.

The worker lists `apple,google,email,password`. See the [driver](Acceptance/check_formal_signin.py) for the current cases and controls. Each refusal asserts its exact status
and error code, for example `401 ACCOUNT_SIGNIN_DENIED`. The two Lio read routes
carry no error code, so their cases assert the exact status and body
(`{"failure":"unavailable"}`). Locally both providers share one test key set, so a
token sent for the other provider is refused by its aud; on Beta each provider has
its own keys. The App's other relays (Lio messages and the like) are not redirected
in the copy; this flow never triggers them. `report.json` records
`layer: local formal sign-in: real worker core + private PG + local test providers`
and `real_providers: NOT EXERCISED`.

`--signin-a` runs the UI on design A (#2546, `G2CSignInAEnabled=YES` in the copy only).
Apple and Google sign in from the new page. The email-code button is not on it, so
the email case is skipped. A password case replaces it: register (email code from
the capturing mailer and a new password), sign out, sign in with the password, reset
from "Forgot password?", then the old password gets "Email or password is incorrect."
and the new one signs in. All four are one account, an email identity with one
password row.

This proves the App flow and the server's checks only. It does **not** prove that the
real Apple, Google or email providers work. That needs the real client IDs, keys
and mail on Beta.

The UI run covers English only. The 409 link response is covered over HTTP, not through the link-code UI. The local fixture omits the cleanup host, so it does not validate device cleanup registration. Inspect `not_covered` in the report.

```sh
CJ_PG_BINDIR='<PG17>/bin' uv run --locked python -B \
  ios/App/Acceptance/check_formal_signin.py \
  --owned-simulator '<iOS-27.2-UDID>' --output '<new-external-output-directory>' \
  --build-dir '<external-derived-data-directory>'
```

`--l0-only` runs the server checks without Xcode. `--build-only` also
compiles the generated App.

## Trip confirmation on iOS 17.5

Use the task’s iOS 17.5 simulator UDID and a build/evidence directory outside
the repository. The script uses Xcode's native XCTest input, so Simulator.app and
AXe are not required. It generates an external UI-test project referencing the
actual App sources/packages; it does not add a test target to the repository project.

```sh
CJ_PG_BINDIR='<PostgreSQL-17-bin-directory>' \
uv run --locked python -B scripts/check_ios_trip_confirm.py \
  --simulator '<iOS-17.5-UDID>' --output '<external-output-directory>'
```

The harness runs Debug/Release configuration tests and builds, then uses a fresh
private PG cluster, migrations, dedicated temporary signing keys and FakeProvider.
Actual UI clicks cover English/Chinese acceptance and formal detail version 1,
rejection without a Trip, committed-response loss followed by offline restart and
original-action reconciliation (exactly one `act`), and foreign-user refusal.
It also audits token absence in App files, pending-directory permissions, and a
Release App launched with all development variables that still remains disconnected.
The same-account regression also confirms a new proposal after restart and original
receipt reconciliation, while retaining the old action and formal Trip.

Xcode supplies **simulator** embedded entitlements and ad-hoc signing for Debug;
do not manually sign the host process with restricted iOS entitlements. The
entitlements setting applies only to the Debug simulator SDK. No Apple account,
certificate, provisioning profile or system setting is changed.

Output includes `report.json`, build/test logs, `.xcresult` and screenshots such as
`en-formal-detail.png`, `zh-formal-detail.png`, `unknown-offline-restart.png` and
`release-disconnected.png`. A failed/incomplete driver or scenario makes the script
fail; previous reports are retained. Evidence stays outside Git and is summarized
in the PR. No screenshots, tokens, keys or runtime databases belong in the repo.

The API/PG fixtures stop at the end. The simulator App is terminated; its encrypted
test records/Keychain keys remain in isolated development namespaces for inspection.
The harness does not delete unrelated App data or clear the simulator Keychain.

For the complete PG suite, also set `CJ_PG16_BINDIR` and `CJ_PG17_BINDIR` to the
installed major-specific binaries: the RUN suite deliberately requires PG16.
Do not change version assertions or solver budgets to make tests pass.

For message sending, preserve [ADR-0008](../../docs/adr/0008-message-send-permit.md) and the [send permit](../../contracts/message/SEND-PERMIT.md). The Trip fixture cannot establish live messaging, real-model quality, cloud recovery, device or release acceptance. Report results by [evidence level](../../docs/engineering.md#测试与交付证据).

## Explicit local Memory composition

`G2C_DEV_MEMORY_PROFILE` opts the DEBUG simulator host into manual Memory using
the current signed account. Its JSON is the same selected identity profile shape
used by `local-memory-policy.1`: `subjects`, `slots` (kind, collection_allowed,
semantic_resolved), `extents`, `context_ids`. The operator supplies matching
`CJ_LOCAL_MEMORY_POLICY` to the API. App choices convey no server authority;
server policy, consent and owner checks remain decisive. A missing profile keeps
Memory unconfigured; an invalid explicit profile fails composition visibly.
This simulator profile does not enable writes in Release or grant device access.

Manual saves retain their exact original operation and bytes before dispatch in
an account-scoped encrypted Memory journal. Definitive server failures use a
separate encrypted adjacent journal; old ciphertext and IDs remain unchanged.
A reopened failed original stays rejected when its receipt is absent, while a
missing receipt without that failure record remains unknown. A distinct explicit
new save is allowed after definite failure; the original is never resent. Up to three optional questions reuse this form
and can be skipped to chat. Effective-context consumption needs separate evidence.
The native harness is `ios/App/Acceptance/check_memories.py` with explicit
`--run-context`, `--simulator`, external `--output` and `--build-dir`; it runs the
formal signed local API, fresh private PG and `run_once`/FakeProvider with an
explicit `local-memory-run.1` policy. Current-scope choices identify the actual
MESSAGE conversation, never a formal Trip. The matrix also verifies two owned
conversations and an actual refusal followed by operator policy reload and a
distinct new save. Report the actual cases run. No real provider is exercised.
