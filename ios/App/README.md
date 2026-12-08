# Lio user app

`G2CBeta` and `G2CProduction` open the Lio conversation shell. Beta keeps the
existing invitation and consent gate and uses labelled local sample replies
while the B timeline is pending. Production does not activate Beta sign-in or
the sample service. Debug retains the existing profiles; its simulator-only
`--lio-preview` option opens Lio with sample replies. The historical
`Release` configuration uses the disconnected engineering fixture for the
existing negative tests; the distributable configuration is `Production`.

To run the English and Chinese conversation and accessibility checks on a
booted iOS simulator:

```sh
python3 -B ios/App/Acceptance/check_lio_home.py \
  --simulator '<simulator-UDID>' --output '<new-external-output-directory>' \
  --build-dir '<external-derived-data-directory>'
```

The simulator must run iOS 26 or later for this suite (the script refuses an older
one; #1894). On iOS 18.6, XCUITest's contrast audit samples unsteadily. The same
build and screen failed "Contrast failed" in 3 of 15 repeats there: dark text on a
light ground, plainly readable. On iOS 27.2 it passed 15 of 15. The repeats ran
`testExplorationHomeEnglish`, `testExplorationHomeProgressInBothLanguages` and
`testTripTimelineDarkAndLargestTypeInBothLanguages` five times each on both systems.
The evidence is in the 61 coordination notes, `c1-1843-1894-findings-1207.md`. The
threshold is not relaxed. The App's minimum iOS and the other suites' simulators
(`--tools`, `--trip-canvas`, the iOS 17/18 coverage elsewhere) are unchanged.
`--voiceover` still needs iOS 27.

A busy machine also made iOS 27.2 report contrast mid-animation: Lio's breathing
"Lio is replying…" indicator and the "Lio" byline (three full runs on 12-07). So the
suite turns on the simulator's Reduce Motion before its first case and restores it
afterwards, and every audit waits until `lio.progress` is gone. The two cases that
check normal motion turn Reduce Motion off for themselves. Thresholds and
assertions are unchanged. Even so, one later run reported plain dark text on a
white bubble ("Here is a three-day outline."). So the contrast check alone is
sampled twice: a contrast issue from the first audit is attached as evidence, the
screen is left alone for a second, and the contrast check runs again; an element
reported both times fails. Every other audit type still fails on its first report.
Contrast is audited first, on its own, and the other types follow in one audit: they
resize the text to check it, which on iOS 27.2 sometimes moved a scrolled page back to
the top, and contrast was then sampled on timeline text under the translucent tab bar
(12-07 L1 runs 2 and 3).
At the largest text size, `testExplorationQuestionsLargeText` must scroll to the bottom to reach the submit
button, and there the question's title sits half under the status bar. The items are 24-30 pt apart, so no scroll
position shows the whole button with every text clear of the status bar, and the contrast audit samples the blurred
half unsteadily (12-08 L1 run 1). So that case audits every type at the top first, where the title is whole and fails
at once, then again at the bottom, where only a contrast issue on an element reaching into the status bar (its height
read at run time) is kept as evidence instead of failing (stop point 6, approved A+B, 12-08).
The Me page builds its rows lazily on iOS 27, so the
chat-recovery cases scroll to the fixture's "Recreate client" button before tapping.

The regular CJShell package test job runs the user copy scan alongside the
existing engineering tests.

# DEBUG simulator Trip host

This App keeps the ordinary disconnected shell in Release, on physical devices, or
when either explicit development input is missing/invalid. Only a DEBUG simulator
build reads:

- `G2C_DEV_API_BASE_URL`: exactly `http://127.0.0.1:<port>` (no credentials, query,
  fragment or non-root path), checked with `MessageEndpoint.allowLoopbackHTTP`.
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
fixture. Other tabs stay unconfigured. The existing proposal screen keeps its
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
enabled. Account controls remain inside Memory → Account.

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
session and a pool-account subject. After sign-out it checks the sign-in screen
again and the Keychain session slot. The slot must hold only the non-secret
block marker that `KeychainSessionStore.clearAndBlock` writes, with no session
bytes and no subject. It also checks that a cold start restores nothing. The three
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

Before the UI, the script runs the L0 negatives over HTTP against the same API:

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

The worker lists `apple,google,email,password`. The 55 cases are 44 refusals and
11 controls. Each refusal asserts its exact status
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

Run it from a copy outside iCloud: xcodebuild stalls under `~/Documents`. Use a
simulator you created and will delete. PostgreSQL needs to run outside the
sandbox.

```sh
CJ_PG_BINDIR=/opt/homebrew/opt/postgresql@17/bin uv run --locked python -B \
  ios/App/Acceptance/check_formal_signin.py \
  --owned-simulator '<iOS-27.2-UDID>' --output '<new-external-output-directory>' \
  --build-dir '<external-derived-data-directory>'
```

`--l0-only` runs only the negatives, in about 15 s with no Xcode. `--build-only` also
compiles the generated App.

## Reproduce on iOS 17.5

Choose an available iOS 17.5 simulator UDID and a build/evidence directory outside
the repository. The script uses Xcode's native XCTest input, so Simulator.app and
AXe are not required. It generates an external UI-test project referencing the
actual App sources/packages; it does not add a test target to the repository project.

```sh
DEVELOPER_DIR=/Applications/Xcode.app/Contents/Developer \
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

## Remaining gates

This proves the local simulator fixture flow, not real OTP, real-model quality,
physical-device, cloud, backup restoration or release acceptance. MESSAGE sending
remains unavailable. Follow [ADR-0007](../../docs/adr/0007-issue-closure-workflow.md)
for independent Codex review, green CI on the exact head, normal merge, and main-CI
verification before automatically continuing the queue. The current action and
blockers are in [HANDOFF.md](../../HANDOFF.md). Continue until M1 is complete or a
repository-level stop applies. MESSAGE activation still requires the separate
[ADR-0008](../../docs/adr/0008-message-send-permit.md) and
[MESSAGE-SEND@1](../../contracts/message/SEND-PERMIT.md) conditions; automatic
continuation does not authorize real OTP, models, devices, cloud resources or release.

## Explicit local Memory composition (#228 candidate)

`G2C_DEV_MEMORY_PROFILE` opts the DEBUG simulator host into manual Memory using
the current signed account. Its JSON is the same selected identity profile shape
used by `local-memory-policy.1`: `subjects`, `slots` (kind, collection_allowed,
semantic_resolved), `extents`, `context_ids`. The operator supplies matching
`CJ_LOCAL_MEMORY_POLICY` to the API. App choices convey no server authority;
server policy, consent and owner checks remain decisive. A missing profile keeps
Memory unconfigured; an invalid explicit profile fails composition visibly.
Release and physical devices do not compile this write initializer/root.

Manual saves retain their exact original operation and bytes before dispatch in
an account-scoped encrypted Memory journal. Definitive server failures use a
separate encrypted adjacent journal; old ciphertext and IDs remain unchanged.
A reopened failed original stays rejected when its receipt is absent, while a
missing receipt without that failure record remains unknown. A distinct explicit
new save is allowed after definite failure; the original is never resent. Up to three optional questions reuse this form
and can be skipped to chat. #227 effective-context consumption remains separate.
The native harness is `ios/App/Acceptance/check_memories.py` with explicit
`--run-context`, `--simulator`, external `--output` and `--build-dir`; it runs the
formal signed local API, fresh private PG and `run_once`/FakeProvider with an
explicit `local-memory-run.1` policy. Current-scope choices identify the actual
MESSAGE conversation, never a formal Trip. The matrix also verifies two owned
conversations and an actual refusal followed by operator policy reload and a
distinct new save. New L1
results are pending until actual reports exist; no real service is used.
