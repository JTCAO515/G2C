# CLEANUP-API@1.1 · Apple token revocation at account deletion

Additive version of [CLEANUP-API@1](API-V1.md) for #2408 (ADR-0011; App Store Review Guideline 5.1.1(v): an app
offering Sign in with Apple revokes the user's Apple tokens when the account is deleted). Everything in @1 is
unchanged; @1.1 adds one optional field to one request. Old builds keep sending @1 and are still deleted, only
without the Apple revocation.

## Confirmation request

`POST /v1/account-cleanup-operations/{operation_id}/confirmation` (Bearer) accepts exactly one of:

- `{version:"CLEANUP-API@1",registry_digest,confirmation:"DELETE_ACCOUNT"}` (unchanged), or
- `{version:"CLEANUP-API@1.1",registry_digest,confirmation:"DELETE_ACCOUNT",apple_authorization_code}`.

`apple_authorization_code` is the `authorizationCode` of a **fresh** Sign in with Apple authorization the App asks
for right before confirming (UTF-8 decoded, 16–1024 characters of `[A-Za-z0-9._-]`). Any other field set, a
duplicate key, or a code outside that grammar is `400 INVALID_CLEANUP_INPUT`, as for @1. The App sends @1.1 only
when the account signs in with Apple and the user completed that authorization; a cancelled or failed Apple
authorization is not a reason to stop the deletion: the App then sends @1.

Every @1 rule holds for @1.1: preparation, registry binding, the one explicit confirmation, blocked/prepared
answers, restricted progress, the meaning of unknown outcomes. What a confirmation binds:

- @1 binds its exact original bytes, as before.
- @1.1 binds the **canonical @1 bytes** of the same confirmation, never the code: compact JSON, keys sorted, no
  whitespace, `{"confirmation":"DELETE_ACCOUNT","registry_digest":"<hex>","version":"CLEANUP-API@1"}`. The server
  may already have bound a confirmation while progress still shows `prepared` (a `blocked` answer, or a crash
  between steps), and the App may not keep the code past one attempt (see App guidance), so the code is left out.

So for one operation, @1.1 with any code and @1 sent in exactly that canonical form are the same confirmation; @1
in any other layout is different bytes and may be refused as a conflict. After an unknown outcome the App first
reads progress exactly as for @1 (progress token / GET). Only while that progress still shows `prepared` does it
confirm again: with the canonical @1 bytes it kept, or with @1.1 and a fresh Apple code (a new authorization, as
for the first attempt). A resend after a code's 5-minute validity still deletes the account, but Apple is then not
revoked. Responses are the @1 responses, byte for byte (`version` stays `CLEANUP-API@1`); nothing in them says
whether Apple was reached.

## What the server does with the code

- Only when the confirmation itself succeeds with a confirmed phase (not `prepared`/`blocked`, not an error) does
  the API hand the code to the worker. Preparing, opening the UI, a blocked domain set or a rejected confirmation
  never revokes anything at Apple. A confirmation whose answer is an error or an unknown outcome does not revoke
  either, even if the deletion was committed: its retry is refused by the @1 rules, so that account is deleted
  without the Apple revocation.
- The worker exchanges the code at Apple (`/auth/token`, client secret signed with the Sign in with Apple key) and
  revokes the refresh token (or access token) at `/auth/revoke` at once. The authorization code is never stored.
- If the exchange worked but the revocation did not, the token is kept encrypted under a worker-only key, not linked
  to any account, and retried every 15 minutes, at most 100 times (about 25 hours); the encrypted token is erased on
  success and otherwise deleted with its row at most 7 days after it was kept (`cj_signin_revocation`, migration
  0063). If the code cannot be exchanged (expired, used, invalid) nothing is kept.
- Revocation never changes the deletion outcome, its response or its timing beyond a bounded hand-off (each step
  of the local hand-off to the worker, connect, send and read, waits at most 5 seconds; the API never waits for
  Apple).
- Server configuration (worker only, all four or none, read only while `apple` is an enabled sign-in method):
  `CJ_FORMAL_SIGNIN_APPLE_TEAM_ID`, `CJ_FORMAL_SIGNIN_APPLE_KEY_ID`, `CJ_FORMAL_SIGNIN_APPLE_PRIVATE_KEY_B64`,
  `CJ_FORMAL_SIGNIN_REVOCATION_KEY_B64`. Without them a @1.1 confirmation is accepted and deletes the account; the
  code is dropped. The API hands codes on only while `apple` is one of its enabled sign-in methods: with `apple`
  turned off, accounts that once signed in with Apple are deleted without the revocation.

## App guidance

- Ask for the fresh Apple authorization on the final confirmation screen, after the user chose to delete; use the
  code within its 5-minute validity, once.
- Never log, persist, put in a URL or reuse the code outside this one confirmation operation; it travels only in
  this operation's confirmation body and stays in memory only.
- Keep (for crash recovery) and send @1 only in the canonical form above, never the @1.1 bytes: they hold the code.
- The deletion result is read exactly as for @1.
