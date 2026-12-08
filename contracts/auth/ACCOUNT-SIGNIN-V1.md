# ACCOUNT-SIGNIN@1.1 — formal sign-in (Apple, Google, email code, email + password) wire contract

Decision: ADR-0011 (#1883), ADR-0013 (password). Storage: migrations 0063 and 0065. Implementation:
`deploy/hk/formal_signin.py` (routes, API side) and `cj_auth.formal_signin` (worker side, the only code
holding the signin role and the HMAC keys). Invitation sign-in (`/v2/demo-invite-sessions`) is unchanged.

**@1.1** (additive, ADR-0013) adds the method `password` (sign-in with email + password) and the request
`password-setup` (register or reset with an email code + new password). Every @1 shape keeps its meaning; with
`password` not enabled (the default) the wire is exactly @1. Request and answer `version` strings are unchanged
(`ACCOUNT-signin.1`, `ACCOUNT-session.1`, ...). An @1 App rejects an options answer that lists `password` and
then shows no formal method (fails closed), so `password` is enabled only for App builds that understand it.

## Gate
- `CJ_FORMAL_SIGNIN_METHODS`: comma list from `apple,google,email,password`, default empty. Empty means
  **every route below answers 404** exactly like an unknown path, and the renewal route behaves as before.
  The email-challenge route exists when `email` or `password` is enabled (`password` needs it for
  `password-setup`); code sign-in (`method:"email"`) only when `email` is enabled.
- `CJ_FORMAL_SIGNIN_ADMISSION`: `closed` (default) | `allowlist` | `open`. It decides only whether a
  **new** account may be taken from the pool; an identity already bound always signs in.
- `allowlist` admits an identity only when its verified email HMAC is listed
  (`CJ_FORMAL_SIGNIN_ALLOWLIST_JSON`, list of 64-hex HMACs under the worker identity key).
- Email codes are mailed by the worker only. `CJ_FORMAL_SIGNIN_MAILER` (worker.env): absent (default) means
  no real mail; with `email` or `password` enabled the worker then refuses to start on hk-beta, and locally needs
  `CJ_FORMAL_SIGNIN_TEST_MAILER=log`. `directmail` sends through Aliyun DirectMail, Singapore
  (`cj_auth.directmail`), with `CJ_DIRECTMAIL_ACCESS_KEY_ID`, `CJ_DIRECTMAIL_ACCESS_KEY_SECRET` and
  `CJ_DIRECTMAIL_ACCOUNT_NAME` (the sender address registered in DirectMail). Any other value, a missing
  credential, or both mailers at once refuse start-up. The mail is plain text from a fixed template
  (`Go2China` sender name, the code, its 10-minute validity), no click tracking.

All requests: `Content-Type: application/json`, identity encoding, no query string, at most 4096
bytes, duplicate keys refused, exact key sets. All responses carry `Cache-Control: no-store`. Error
bodies use the existing API error envelope (`code`, `category`, `outcome`, `retry`, bilingual message).
Every POST is counted by a per-client sign-in throttle of the same shape as the invitation one (a separate
budget, so formal traffic never spends the invitation budget); refusal is 503 with `Retry-After`.

## GET /v2/account-signin-options
200 `{"version":"ACCOUNT-signin-options.1","methods":[...]}` — the enabled methods in the fixed order
apple, google, email, password. The App shows only these: `email` is "sign in with a code", `password` is the
email + password form with its register and forgot-password links (both `password-setup`).

## POST /v2/account-signin-nonces
Request `{"version":"ACCOUNT-signin-nonce.1","method":"apple"|"google"}` (method must be enabled).
200 `{"version":"ACCOUNT-signin-nonce.1","nonce_id":"<22..64 url-safe>","nonce":"<43 url-safe>","expires_at":"<RFC 3339 Z>"}`.
Valid 10 minutes, usable once. The App passes `hex(SHA-256(nonce))` to the provider (Apple
`request.nonce`; Google authorization `nonce` parameter) and keeps `nonce` for the session request.

## POST /v2/account-email-challenges
Request `{"version":"ACCOUNT-email-challenge.1","email":"<1..254>","language":"en"|"zh"}`. The same
challenge serves code sign-in (`email`) and `password-setup`; the App does not say which.
Always 202 `{"version":"ACCOUNT-email-challenge.1","challenge_id":"...","expires_at":"..."}` once the
shape is valid (an address that does not normalize to one `@` and a dotted domain is 400), whether or not a code is sent: no code is sent when the address is not admitted
(closed/allowlist) and holds no account, or when the address exceeded 5 codes per hour or 10 per day.
The code is 6 digits, valid 10 minutes, at most 5 attempts. The response never says which case applied, also
not by its timing (the mail is sent after the answer).

## POST /v2/account-sessions
One of:
- `{"version":"ACCOUNT-signin.1","method":"apple"|"google","nonce_id":"...","nonce":"...","id_token":"<JWT>"}`
- `{"version":"ACCOUNT-signin.1","method":"email","challenge_id":"...","code":"<6 digits>"}`
- `{"version":"ACCOUNT-signin.1","method":"link","challenge_id":"...","code":"<6 digits>"}`
- @1.1 `{"version":"ACCOUNT-signin.1","method":"password","email":"<1..254>","password":"<1..256 chars>"}`
- @1.1 `{"version":"ACCOUNT-signin.1","method":"password-setup","challenge_id":"...","code":"<6 digits>","password":"<1..256 chars>"}`

`password` is a JSON string (any Unicode); the API checks only its type and length (1..256 code points) and
forwards it unchanged. It never appears in a log line, an error body or any answer.

200 grant, exactly four string fields:
`{"version":"ACCOUNT-session.1","access_token":"<JWT>","subject":"m4-synthetic-demo-<12>","expires_at":"..."}`
— the same issuer, audience and signing key as invitation sessions, at most 7 days and never past the
Demo end (`hk_demo`).

Refusals (no detail beyond the code):
| Status | code | When |
|---|---|---|
| 400 | `INVALID_INPUT` | shape |
| 400 | `ACCOUNT_PASSWORD_REJECTED` | @1.1 `password-setup` only: the new password breaks a rule. Body adds `password_rule`: `length` \| `common` \| `email`. Checked before the code: no attempt is counted, the same code may be sent again with another password |
| 401 | `ACCOUNT_SIGNIN_DENIED` | token invalid (signature, iss, aud, azp, time, nonce), nonce unknown/used/expired, wrong/expired/spent code, identity or verified email belongs to a retired (revoked) account; @1.1 `password`: unknown email, wrong password, account without a password, cooling down — all one answer, same timing |
| 403 | `ACCOUNT_SIGNIN_NOT_OPEN` | identity unknown and not admitted |
| 409 | `ACCOUNT_LINK_REQUIRED` | Apple/Google identity unknown, its verified email E is held by another account: a link code was sent to E. Body adds `challenge_id`, `expires_at`; the App then posts `method":"link"` |
| 503 | `ACCOUNT_SIGNIN_UNAVAILABLE` | dependency failure, pool exhausted (also alerted), throttle, @1.1 password lane full |

## Rules (ADR-0011 sections 3–5)
- Identity key: `(provider, HMAC(identity key, provider ‖ 0x00 ‖ sub))`; email identity
  `(email, HMAC(identity key, "email" ‖ 0x00 ‖ normalized))`, normalized = trim, NFKC, lower-case.
- Verified email only from: an email code; Apple `email_verified` true (bool or `"true"`) and not
  `privaterelay.appleid.com`; Google `email_verified` true and (`gmail.com` or `hd` present). Unverified
  emails take part in nothing.
- Identity unknown, verified E held by no account → admitted? take a pool account and bind the identity
  **and** `(email, HMAC(E))` in one transaction; not admitted → 403. Held by account A → email code: sign
  in to A; Apple/Google: 409 and link code to E, never automatic. Link codes count toward the same per-address
limits as email codes (over the limit: still 409, no code sent).
- Write order inside the worker: identity rows before any challenge row is locked or updated (the
  account-erasure hook retires, then takes SHARE on identity and challenge; 0063 review P2-4). Codes are
  read without a row lock and consumed by a conditional update. Two exceptions erasure never meets: a
  nonce row is locked on read (erasure deletes no nonce), and a new link code row is inserted before any
  identity write (no identity is written on that path). The 5-try cap assumes code checks run one at a
  time: the signer socket serves one request at a time and, from @1.1, `password-setup` runs its database step
  under the same in-process lock. Order inside a transaction: identity, then password row, then
  `demo_session_floor`, then the challenge; erasure takes SHARE on identity, password, challenge in that order.
- Pool exhausted → 503 and an `ACCOUNT_POOL_EXHAUSTED` log line; never a bound account.
- Renewal: `POST /v2/demo-session-renewals` unchanged on the wire. For a formal account it returns
  `ACCOUNT-session.1` when the account is bound (not retired), still has an identity, the Demo row is
  active and `iat >= demo_session_floor`; otherwise 401 as today.

## Password (@1.1, ADR-0013)
- Rules for a new password: NFKC, then 8..128 code points, no control characters (Unicode Cc); not in the
  built-in common-password list (case-insensitive); not equal to the account email (compared as normalized
  email HMACs). No composition rules, no forced change.
- Hash: `hashlib.scrypt` n=2^17 r=8 p=1, 16-byte random salt, 32-byte output, stored as
  `$scrypt$ln=17,r=8,p=1$<salt b64>$<hash b64>` (no padding) in `cj_signin_password`, keyed by account scope.
  Computed only in the worker.
- `password`: email -> `(email, HMAC(E))` identity -> bound account -> its password row. Every request runs
  exactly one scrypt with the same parameters (a startup dummy hash when there is nothing to compare), so an
  unknown email, a wrong password, an account without a password and a cooling-down account answer the same
  401 in the same time. Success advances the email identity's `last_signin_at`.
- Per account: the failure count is incremented **before** the comparison and reset to 0 on success. When it
  reaches 5 the account cools down for 15 min; each further failure (one try per cooldown) doubles it: 30 min,
  1 h, 2 h, then 4 h at most. During a cooldown nothing is counted or compared (the dummy hash still runs).
  Per client: the formal sign-in throttle as for every POST here.
- `password-setup`: rules first (400 above), then the new hash, then one transaction: check the email code
  (same 5-try rule as code sign-in), find the account holding the verified email or, when admitted, take a pool
  account and bind `(email, HMAC(E))`; write the hash (count and cooldown cleared); raise the account's
  `demo_session_floor` to the database time (whole seconds); consume the code. Then the new session is signed
  (its `iat` >= the new floor). Every older session of the account is refused from then on, on each request and
  on renewal (one already signed within that same second survives). Register, reset and "add a password to an
  Apple/Google/code account" are this one request; the answer does not say which happened.
- Password and setup requests go to a separate worker socket (`/run/g2c-demo/password.sock`, one hashing
  thread, at most 4 waiting; full -> 503) so hashing never holds up the signer socket.
- Account erasure deletes the password row with the identities.

## Not in this version
Identity unlinking, adding a method from inside the App (other than `password-setup`), changing the password
while signed in, invitation-account linking, web sign-in.
