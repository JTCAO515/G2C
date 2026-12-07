# ACCOUNT-SIGNIN@1 — formal sign-in (Apple, Google, email) wire contract

Decision: ADR-0011 (#1883). Storage: migration 0063. Implementation: `deploy/hk/formal_signin.py`
(routes, API side) and `cj_auth.formal_signin` (worker side, the only code holding the signin role and
the HMAC keys). Invitation sign-in (`/v2/demo-invite-sessions`) is unchanged.

## Gate
- `CJ_FORMAL_SIGNIN_METHODS`: comma list from `apple,google,email`, default empty. Empty means **every
  route below answers 404** exactly like an unknown path, and the renewal route behaves as before.
- `CJ_FORMAL_SIGNIN_ADMISSION`: `closed` (default) | `allowlist` | `open`. It decides only whether a
  **new** account may be taken from the pool; an identity already bound always signs in.
- `allowlist` admits an identity only when its verified email HMAC is listed
  (`CJ_FORMAL_SIGNIN_ALLOWLIST_JSON`, list of 64-hex HMACs under the worker identity key).
- Email codes are mailed by the worker only. `CJ_FORMAL_SIGNIN_MAILER` (worker.env): absent (default) means
  no real mail; with `email` enabled the worker then refuses to start on hk-beta, and locally needs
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
apple, google, email. The App shows only these.

## POST /v2/account-signin-nonces
Request `{"version":"ACCOUNT-signin-nonce.1","method":"apple"|"google"}` (method must be enabled).
200 `{"version":"ACCOUNT-signin-nonce.1","nonce_id":"<22..64 url-safe>","nonce":"<43 url-safe>","expires_at":"<RFC 3339 Z>"}`.
Valid 10 minutes, usable once. The App passes `hex(SHA-256(nonce))` to the provider (Apple
`request.nonce`; Google authorization `nonce` parameter) and keeps `nonce` for the session request.

## POST /v2/account-email-challenges
Request `{"version":"ACCOUNT-email-challenge.1","email":"<1..254>","language":"en"|"zh"}`.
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

200 grant, exactly four string fields:
`{"version":"ACCOUNT-session.1","access_token":"<JWT>","subject":"m4-synthetic-demo-<12>","expires_at":"..."}`
— the same issuer, audience and signing key as invitation sessions, at most 7 days and never past the
Demo end (`hk_demo`).

Refusals (no detail beyond the code):
| Status | code | When |
|---|---|---|
| 400 | `INVALID_INPUT` | shape |
| 401 | `ACCOUNT_SIGNIN_DENIED` | token invalid (signature, iss, aud, azp, time, nonce), nonce unknown/used/expired, wrong/expired/spent code, identity or verified email belongs to a retired (revoked) account |
| 403 | `ACCOUNT_SIGNIN_NOT_OPEN` | identity unknown and not admitted |
| 409 | `ACCOUNT_LINK_REQUIRED` | Apple/Google identity unknown, its verified email E is held by another account: a link code was sent to E. Body adds `challenge_id`, `expires_at`; the App then posts `method":"link"` |
| 503 | `ACCOUNT_SIGNIN_UNAVAILABLE` | dependency failure, pool exhausted (also alerted), throttle |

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
  identity write (no identity is written on that path). The 5-try cap assumes the signer serves one
  request at a time.
- Pool exhausted → 503 and an `ACCOUNT_POOL_EXHAUSTED` log line; never a bound account.
- Renewal: `POST /v2/demo-session-renewals` unchanged on the wire. For a formal account it returns
  `ACCOUNT-session.1` when the account is bound (not retired), still has an identity, the Demo row is
  active and `iat >= demo_session_floor`; otherwise 401 as today.

## Not in this version
Identity unlinking, adding a method from inside the App, invitation-account linking, web sign-in.
