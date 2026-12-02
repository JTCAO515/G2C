# LIO-place-check.1 (draft, off by default)

When a v2 (`plan_and_save`) or v3 (`calendar.plan`) planning run has saved an itinerary, the server looks up each place the
model added once in AMap (keyword search limited to the destination city) and records the outcome next to the run. The trip
itself is not touched: structured.3 content, its hash, its version and every existing read stay byte for byte what they
were (build 58/59 decode structured.3 items with an exact key set). Only the 58.2 App reads the outcome, through a new
route that older builds never request.

Schema: `lio-place-check-schema.1.json`. Examples: `lio-place-check-examples.1.json`. Offline checker:
`check_lio_place_check.py` (`python3 -B contracts/message/check_lio_place_check.py`).

## Switches

- `CJ_LIO_PLACE_CHECK` (`0` or `1`, default `0`) and the required list `CJ_LIO_PLACE_CHECK_SUBJECTS_JSON` (account subjects;
  not set, empty or unreadable means nobody). A run checks places only when the switch is `1` and its account is listed.
- The read route answers only while `CJ_LIO_PLACE_CHECK=1`; it does not consult the list (nothing is ever written for an
  account off the list, so such an account reads `checks: []`).

## The run effect

After the trip commit succeeded and the answer text was written, and before `completed`, the run commits one effect:

```
lio_place_check.1:{"version":"LIO-place-check.1","trip_id":"trip-run-0001","trip_version":1,"checks":[{"item_id":"d1-palace","place_check":{...}}]}
```

- Compact JSON, keys in exactly this order (the read route finds a trip's effect by this prefix).
- `trip_id` and `trip_version` are the trip and version this run committed, read back from the run's own accepted proposal.
- `checks` has one row per activity this run's model added (at most 60): items kept from the previous version and the
  traveler's own fixed items are never sent to AMap and have no row. A place name that appears twice is looked up once.
- Generic labels are not places: they are never sent to AMap and have no row (they are not "unverified"). A label is
  generic when, after the width/case/space/punctuation normalisation, it equals one of 早餐 午餐 晚餐 早饭 午饭 晚饭 用餐
  自由活动 休息 返回酒店 回酒店 酒店休息 入住 退房 出发 抵达 到达 / breakfast lunch dinner meal "free time" rest
  "back to hotel" hotel "check in" check-in "check out" check-out departure arrival (so "午餐：" and "Lunch " are generic,
  "午餐：鼎泰丰" is not), or when each of its bracketed parts is generic ("Lunch（午餐）"). The audit line counts them as
  `skipped_generic`. When nothing but generic labels was added, no effect is committed.
- `item_id` is the structured item id; the App overlays the row on the item with that id in that `trip_version`.
- The timeline (`LIO-timeline.*`) ignores this effect: it reads effects by their own prefixes only.

### `place_check`

- unverified: exactly `{"state":"unverified","provider":"amap","checked_at":"2026-12-02T06:30:05Z"}`.
- matched: `{"state":"matched","provider":"amap","checked_at":…,"amap_id":"B000A8UIN8","name":"故宫博物院",
  "coordinate":{"raw":"116.397026,39.918058","longitude":"116.397026","latitude":"39.918058","crs":"GCJ-02"},
  "address":"景山前街4号"}`; `address` may be `null`.
- `checked_at` is UTC to the second. `amap_id`, `name`, `coordinate` and `address` come only from the AMap result; the item's
  own text is never changed and is not repeated here. `coordinate` is the structured.4 Coordinate (the provider's raw string
  and its two parts, GCJ-02, no conversion).
- matched means the name, after width/case/space/punctuation normalisation, equals one of the first three results' names,
  or equals it apart from one trailing branch in brackets that is not a station, entrance, car park or service point.
  Anything else is unverified: no result, a different name, a quota or rate-limit refusal, an open breaker, no time left,
  a provider error or any other failure.

### Bounds and metering

- One registered AMap call per distinct name (`tool.lio_place_check.1`): the shared AMap guard is consulted before the
  authorization ledger's INTENT, the INTENT is written before the request, RECEIVED after a complete response; one attempt;
  an outcome that is not known is never retried. After a quota or guard refusal, or an unknown outcome, the run starts no
  further lookup.
- Refusals: a guard refusal (rate limit, open breaker) and an allowance/ceiling refusal write no authorization-ledger INTENT
  and send nothing. A refusal inside the registered call still counts once by the run's own metering rules (the run
  ledger's reserve/claim of a registered operation). An account that is not on the switch list, not national or not
  admitted, or a run whose profile gives tools less than 2000 characters of output (the call's limit), is refused before
  any operation is prepared: no reserve, no claim, every name unverified.
- Time: the check's total time limit is 1.2 s, ledger and operation work of each lookup included. A lookup is not
  started with less than 0.8 s left (`MIN_REQUEST_SECONDS`), and every request started gets all the time left as its
  timeout (so at least 0.8 s, at most 20 s), so that a slightly slow answer is not cut into an unknown outcome. Only the
  last lookup's ledger finish (RECEIVED, settle) and the effect's commit can run past 1.2 s (normally +50–150 ms).
  `completed` is therefore later by up to about 1.2 s plus that.
- Each unknown outcome keeps its INTENT and its ¥1 place hold (authorization ledger, shared by all tools within ¥500).
  Estimate under assumed latency distributions (no single-call timing exists for Hong Kong):
  `eval/place_check/unknown_rate.py` (offline, the real `check()` timing over a simulated clock); results in the PR. With
  the 0.8 s rule at most about two lookups fit in the 1.2 s total, so a plan checks its first one or two distinct names.
- Two kinds of failure:
  - **Optional, swallowed.** Whatever is a failure of this optional effect only: the AMap request of one lookup started and
    its outcome is not known (`unknown`, that lookup and the names after it; no further lookup), no result, a different name,
    a provider error (received), a quota or guard refusal, no time left, any other ordinary error. The names stay
    unverified, or nothing is committed; the save and `completed` are exactly as with the switch off. `unknown` covers
    only the exchange with AMap and the reading of its answer: a transport failure, an answer that cannot be read, or a
    transport result that is not `received`. That includes `rejected` (refused by the transport's own checks before the
    connection, so most likely never sent): the INTENT is written and nothing proves the request was not sent, so it is
    kept as unknown, conservatively.
  - **Not swallowed.** Every other budget outcome that is not known (the run ledger's claim or settle, the authorization
    ledger's INTENT or RECEIVED write, the authority, the request preparation, the credentials, the evidence record —
    any failure there, an OSError, ValueError or database error included, is a plain budget-unknown), and a stopped run,
    a denial or an unavailable lease (the worker's `_NEVER_SWALLOWED`): raised as they are. The trip is already committed;
    the run ends by the worker's own rules for those.
- The audit line `LIO_PLACE_CHECK` carries counts (matched, unverified, quota, guard, timeout, error, unknown,
  skipped_generic) and milliseconds only, never a place name.
- With the switch on, the status probe (LIO-TIMELINE-STATUS-V1.md) sees the run's `revision` grow by one more (the effect)
  and `settled` arrive later by the check's time (up to about 1.2 s plus ledger work).

## The read route

`GET /v4/lio/trip/place-checks?trip_id=<id>` with the same bearer identity as `GET /v4/lio/timeline`. `trip_id` is required
(pattern `^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$`); no other parameter is accepted.

`200`, `Cache-Control: no-store`, `application/json`:

```json
{"version":"LIO-place-check.1","trip_id":"trip-run-0001","trip_version":3,"checks":[
  {"item_id":"d2-summer","trip_version":3,"place_check":{"state":"unverified","provider":"amap","checked_at":"2026-12-02T06:30:05Z"}},
  {"item_id":"d1-shop","trip_version":1,"place_check":{"state":"unverified","provider":"amap","checked_at":"2026-12-01T09:12:44Z"}}]}
```

- The server reads at most the **20 newest** effects for that trip among the caller's own Lio messages in their active
  conversations (an erased conversation's runs are not read) and merges them: per `item_id` the row of the newest run wins
  (a replan that checks an item again overrides the older row); rows of the newest effect come first, then the older rows
  that were not overridden, each in its effect's order. Items from older effects are returned even when they are no longer
  in the current trip. "Newest" is the order of the messages in their conversation: a trip is bound to the one
  conversation whose plan created it, so all of a trip's effects are in that conversation.
- Each row carries `trip_version`, the trip version its effect was made for. The top-level `trip_version` is the newest of
  the rows' versions (`null` when there is no row).
- **The route does not read the trip or its current version.** The App filters: it shows a row only for an `item_id`
  present in the trip version it holds, and decides by the row's `trip_version` against that version (for example, show it
  when the item's text has not changed since that version; otherwise treat the item as not checked).
- Nothing stored for that trip, or a trip of another account: `trip_version: null`, `checks: []`, the same `200` (an
  identifier the caller does not own reveals nothing).

Errors, as the status probe (LIO-TIMELINE-STATUS-V1.md): `404 {"failure":"unavailable"}` while the switch is off or has any
other value (before the identity is looked at); `401` without a valid bearer identity; `400` for a missing or malformed
`trip_id` or an unknown parameter; `429 {"failure":"quota"}` beyond 12 reads in a burst or 6 per second per account;
`503 {"failure":"unavailable"}` when the read is not available. The route never writes, never calls a model or a map service.
