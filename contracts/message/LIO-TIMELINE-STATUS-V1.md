# LIO-timeline-status.1 (draft, off by default)

A cheap probe that tells the app whether the full timeline is worth reading. It carries no message text and no user
content, only identifiers the same caller already holds and two counters.

## Request

`GET /v4/lio/timeline/status` with the same bearer identity as `GET /v4/lio/timeline`. Optional parameter
`conversation_id` (same pattern as the timeline; absent means the account's default Lio conversation). No other
parameter is accepted. The probe answers only for the caller's own conversation: the identity binding, owner isolation,
revocation and conversation checks are those of the timeline read.

The server switch `CJ_LIO_TIMELINE_STATUS` (`0` or `1`, default `0`) gates it. While off, or with any other value, the path
answers 404 `{"failure":"unavailable"}` before the identity is looked at.

## Response

`200`, `Cache-Control: no-store`, `application/json`:

```json
{
  "version": "LIO-timeline-status.1",
  "conversation_id": "lio-dialogue-12c1b3c6601251fa7ee290de44eea521",
  "latest": {
    "message_id": "first-question",
    "position": 3,
    "revision": 17,
    "settled": false
  }
}
```

- `conversation_id` and `latest` are `null` before the first message.
- `latest` describes the answer that is in progress: among the three newest messages of the conversation the oldest one
  whose answer is not final yet (a second message can be accepted while the first is still being answered), or the newest
  message when all are final. `message_id` is as sent by the app; `position` its order in the
  conversation; `revision` a non-negative integer that grows with every committed step of that message's answer (a
  piece of text, a tool progress, a result) and is `0` while the answer has not started; `settled` is `true` once the answer is
  final (completed, failed, or abandoned) and will no longer change.

## How the app uses it

Keep the last `(message_id, revision)` from the full timeline read. Probe at the short interval. When the pair
differs from the one held, or `settled` turned `true`, read the full timeline (with a bounded timeout) and store the new
pair; otherwise do nothing. Stop probing for a message once `settled` and a full read after it have both been seen. The
probe does not cover changes to an earlier message (a saved-trip card, a memory card) and never replaces the full
read: keep the slower full-read interval for those.

## Limits and errors

- Per account, at most 12 probes in a burst and 6 per second sustained. Beyond that: `429`, `{"failure":"quota"}`.
- `401` without a valid bearer identity, `400` for an invalid `conversation_id` or an unknown parameter, `503`
  `{"failure":"unavailable"}` when the read is not available.
- The probe never writes, never calls a model or a map service, and never renews anything.

## Cost

A handful of indexed reads (conversation head, the three newest message rows without their text, those messages' run
records, whose events are replayed but not returned): nothing is hashed or projected, against about twenty message rows
plus one run read per row, trip and memory cards, and a second full page read for the timeline. The measured numbers are
in the pull request.
