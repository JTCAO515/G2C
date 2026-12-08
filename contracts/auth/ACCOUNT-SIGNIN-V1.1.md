# ACCOUNT-SIGNIN@1.1 — email + password (additive)

Frozen additive version. Decision: [ADR-0013](../../docs/adr/0013-password-sign-in.md) (#2540), on top of
ADR-0011. Storage: migration 0065 (on top of 0063). Everything in [ACCOUNT-SIGNIN@1](ACCOUNT-SIGNIN-V1.md)
is retained unchanged; V1 bytes stay as they are. Only the differences below apply. With `password` not
enabled (the default) the wire is exactly @1 (apart from the @1 implementation correction under Gate,
which applies either way).

Request and answer `version` strings are unchanged (`ACCOUNT-signin-options.1`, `ACCOUNT-email-challenge.1`,
`ACCOUNT-signin.1`, `ACCOUNT-session.1`). An @1 App rejects an options answer that lists `password` and then
shows no formal method at all (fails closed). `password` is therefore enabled only once every App build in
the hands of testers understands it.

## Gate
- `CJ_FORMAL_SIGNIN_METHODS` may also contain `password` (default: not). Fixed order: apple, google, email,
  password.
- `POST /v2/account-email-challenges` exists when `email` **or** `password` is enabled (`password` needs it for
  `password-setup`). Code sign-in (`method:"email"`) still exists only when `email` is enabled.
- A mailer is required when `email` or `password` is enabled (same rules as @1).
- @1 implementation correction (not a wire change, applies whether or not `password` is enabled): @1's 409
  promises that a link code was sent, but with only `apple`/`google` enabled the worker built no mailer and
  answered 409 for a code that was never sent. The worker now also builds the configured mailer when only
  `apple`/`google` are enabled; with no mailer no link code is issued and the answer is 503 (@1's "dependency
  failure"). This changes what Hong Kong answers when only Apple/Google are on. A configured mailer whose send
  fails still answers 409 (out of scope here).

## GET /v2/account-signin-options
`methods` may contain `password`: the App shows the email + password form with its register and
forgot-password links (both `password-setup`). `email` keeps meaning "sign in with a code".

## POST /v2/account-email-challenges
Unchanged on the wire. The same challenge serves code sign-in and `password-setup`; the request does not say
which, and neither does the mail.

## POST /v2/account-sessions — two more bodies
- `{"version":"ACCOUNT-signin.1","method":"password","email":"<1..254>","password":"<1..256 code points>"}`
- `{"version":"ACCOUNT-signin.1","method":"password-setup","challenge_id":"...","code":"<6 digits>","password":"<1..256 code points>"}`

`password` is any JSON string. The API checks only its type and length (1..256 code points) and forwards it
unchanged; for these two bodies the request limit is 8192 bytes (a fully `\u`-escaped password fits). For
`password`, an `email` that does not normalize to one `@` and a dotted domain is 400 `INVALID_INPUT`, as for
email challenges (the shape rule is public, so this reveals nothing about accounts). The
password never appears in a log line, an error body, an exception message or any answer.

Success: the @1 four-field grant (`ACCOUNT-session.1`).

Refusals added to the @1 table:
| Status | code | When |
|---|---|---|
| 400 | `ACCOUNT_PASSWORD_REJECTED` | `password-setup`: the new password breaks a rule. Body adds `password_rule`: `length` \| `common` (checked before the code; nothing counted) or `email` (checked only after the code proved correct; the code is not consumed and no attempt is counted, so the same code may be sent again with another password) |
| 401 | `ACCOUNT_SIGNIN_DENIED` | `password`: unknown email, wrong password, account without a password, retired account, cooling down — one answer; `password-setup`: wrong/expired/spent code |
| 403 | `ACCOUNT_SIGNIN_NOT_OPEN` | `password-setup`: email held by no account and not admitted |
| 503 | `ACCOUNT_SIGNIN_UNAVAILABLE` | also: password lane full, pool exhausted on a new account |

## Password rules (ADR-0013 section 4)
- The worker applies NFKC; the hash input is the UTF-8 of the NFKC form, the same for sign-in and setup.
- New password: 8..128 code points after NFKC, no control characters (Unicode Cc); not in the built-in
  common-password list (compared case-insensitively); not equal to the account email (compared as normalized
  email HMACs). No composition rules, no forced change.
- Hash: `hashlib.scrypt` n=2^17 r=8 p=1, 16-byte random salt, 32-byte output, `maxmem=2**28`, stored as
  `$scrypt$ln=17,r=8,p=1$<salt>$<hash>` (standard base64, no padding) in `cj_signin_password`, keyed by account
  scope. Computed only in the worker.

## `password`
- Lookup: email -> identity `(email, HMAC(E))` -> bound account -> its password row. The table holds no email.
- Every request runs exactly one scrypt with the same parameters; when there is nothing to compare (unknown
  email, no password, cooling down, retired, or a password outside 8..128) it runs against a dummy hash made at
  worker start. Every path runs the same statements (a lookup, then one counting `UPDATE ... RETURNING` that
  matches no row when there is nothing to count, then a commit); the residual difference is a millisecond-level
  WAL flush against a 0.2–0.6 s hash.
- Count before compare: a short transaction of its own increments the account's failure count (only outside a
  cooldown) and commits; then the hash is compared. Reaching 5 starts a cooldown of 15 min; each further failure
  (one try per cooldown) lengthens it: 30 min, 1 h, 2 h, then 4 h at most. During a cooldown nothing is counted
  or compared. Success runs a second transaction: identity `last_signin_at` first, then the password row
  (count and cooldown cleared).
- Throttle: `password` and `password-setup` use a throttle of the same shape and numbers as @1's formal one
  (per client and global, failures only) but a budget of its own, so mistyped passwords never stop
  Apple/Google/code sign-in (ADR-0013 section 7).

## `password-setup`
1. Length and common-list rules (400, nothing counted).
2. The new hash is computed (before the code is checked, so timing does not depend on the code).
3. Under the worker's signer lock (code checks stay one at a time, as in @1), one transaction: read the code as
   code sign-in does (wrong: one attempt counted, 401); compare the new password with the challenge's email
   digest (equal: roll back, 400 `email`); find the account holding the verified email or, when admitted, take
   a pool account and bind `(email, HMAC(E))`; write the password row (count and cooldown cleared); raise the
   account's `demo_session_floor` to `floor(epoch of clock_timestamp()) + 1`, taken when the row is written (not
   the transaction start), read back with `RETURNING` (exactly one row, else roll back, 503); consume
   the code. Write order: identity, password row, `demo_session_floor`, challenge.
4. After commit the worker waits until its clock reaches the returned floor (at most one second) and signs the new
   session, whose `iat` is therefore >= the floor. Every session signed before the reset has `iat` < floor and
   is refused from then on, on each request and on renewal.

Register, reset and "add a password to an Apple/Google/code account that holds a verified email" are this one
request; the answer does not say which happened. Codes count toward the @1 per-address limits (5 an hour, 10 a
day).

## Worker socket
`password` and `password-setup` go to a second private socket, `/run/g2c-demo/password.sock` (same directory
and owner as the signer socket, mode 0600), created only when `password` is enabled: one hashing thread, at
most 4 waiting, full -> 503. The signer lock is taken with a 2-second timeout (timeout -> 503, code not
consumed), so a request never waits past the API's 15-second socket timeout. The signer socket keeps serving everything else, one request at a time.

## Erasure
Account erasure deletes the password row in the same transaction as the identities; it takes SHARE on
identity, password and challenge in that order.

## Not in this version
Changing the password while signed in; identity unlinking; invitation-account linking; web sign-in; online
breach-list lookups.
