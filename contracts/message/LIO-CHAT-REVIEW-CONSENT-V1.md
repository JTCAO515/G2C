# LIO-chat-review-consent.1 — separate consent to having chats read to improve Lio (#2790)

Additive. No existing request, response or version changes. Parent: E-4 #2649; policy: privacy policy 1.3 (#2775).

## What it is for

Privacy policy 1.3 says a de-identified sample of Lio chats is read by staff and analysed with Anthropic's model in the United States to improve Lio. The account's separate consent (PIPL art. 39) to that is this record and nothing else. The App asks once and lets the account change its choice at any time under Me → Privacy.

- **Saying no, or never answering, changes nothing else.** No route reads this record to decide what it does; chat, memory and every other feature behave the same either way.
- **The sample export** takes an account only while its **last** record is `granted` **and** that record's `consent_text_version` is the version the export was told is current. A record for an older text version is not consent to the current text: the App asks again when the text version changes.
- The consent record is the only input. No request field, header or body of any other route carries this consent.

## When the consent text version changes

The App's consent text (`LioChatReviewConsentCopy`) restates parts of privacy policy 1.3. Whenever the policy changes anything the consent text restates, wherever in the policy it is (today: the recipient and its contact and own processing, the purpose, the method and the path through mainland China, the kinds of information, how to exercise rights with the recipient, the effect of sensitive information left in the text, the 30-day retention, reading only chats after consent, and withdrawal), the App's wording and `consent_text_version` must change in the same release, so earlier grants stop counting and everyone is asked again. Policy changes that the consent text does not restate do not change the version. A test pins the wording to the version, so changing one without the other fails.

## Routes

Same signed account and `application/octet-stream` body convention as `LIO-memory-consent.1`; no query string.

`PUT /v1/lio/chat-review/consent`

```json
{"version":"LIO-chat-review-consent.1","state":"granted","consent_text_version":"chat-review-2026-12","request_id":"c-7f3a"}
```

- `state`: `"granted"` or `"withdrawn"`. `consent_text_version`: the version of the consent text the App showed (1–64 of `A-Za-z0-9._:-`); the text itself is never sent or stored. `request_id`: 1–128 of the same characters, chosen by the App for each user action.
- Repeating a request with the same `request_id` and the same content is safe and returns the current state. The same `request_id` with a different `state` or `consent_text_version` is a 409. A request for the state the account is already in writes nothing and returns the current state, with one exception: a `granted` for another `consent_text_version` than the last grant is appended (re-consent after the text changed), so the App needs no withdrawal first.
- Every other field, a missing field or a wrong value is a 400. No token is a 401; an account that is not allowed is a 403; a server that cannot answer is a 503 (the App keeps its local choice and retries).

`GET /v1/lio/chat-review/consent`

Both return

```json
{"version":"LIO-chat-review-consent.1","state":"granted","recorded":true,"consent_text_version":"chat-review-2026-12","changed_at":"2026-12-09T01:02:03.456+00:00"}
```

An account that has never chosen reads `{"state":"withdrawn","recorded":false,"consent_text_version":null,"changed_at":null}`. `changed_at` is the server time of the last record (UTC, milliseconds).

## The record

Append-only (migration 0070, the same rules as 0060): each grant or withdrawal is one row (number, state, consent text version, request id, server time); the current state is the last row; rows are never changed or deleted by the application and go away with the account. The signed account can only read and append its own rows.

## The export's read

The sample export (E1) reads consent with this SQL, inside its own `REPEATABLE READ READ ONLY` transaction, so consent and chats come from one snapshot and a withdrawal cannot fall between two reads:

```sql
SELECT scope, changed_at FROM (
  SELECT DISTINCT ON (scope) scope, state, consent_text_version, changed_at
  FROM cj_lio_chat_review_consent ORDER BY scope, seq DESC) last
WHERE state = 'granted' AND consent_text_version = %s   -- the current consent text version
```

- `scope` is `local:{issuer}:{subject}`, the same scope as the chat tables (`cj_run_record`, `cj_message_receipt`).
- Only the **last** record of a scope counts. A scope whose last record is `withdrawn`, or a grant of another text version, is not returned: nothing of it is read. Already exported copies follow the policy's 30-day deletion.
- `changed_at` is the database time (`clock_timestamp()`, set by the insert trigger, never the client's) of that last grant. Only chats after it are read; after a withdrawal and a new grant, counting starts again from the new grant. A grant of a newer text version is its own row, so its time is the one returned.
- `seq` is strictly increasing within a scope (trigger-enforced: each row is the previous number + 1).
- It must run as a role that sees every scope (the HK operator role): the table has FORCE ROW LEVEL SECURITY, so any other role reads zero rows. `cj_api.lio_chat_review_consent.consented_scopes(cur, version)` runs the same SQL after checking the role, and returns `{scope: changed_at}`.

JSON shapes: `lio-chat-review-consent-schema.1.json`; examples: `lio-chat-review-consent-examples.1.json`.
