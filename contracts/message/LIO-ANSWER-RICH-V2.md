# LIO-answer-rich.2 — the new chain's catalogue cards in `rich.show` (#2836)

Additive to `LIO-answer-rich.1` (`LIO-ANSWER-RICH-V1.md`, unchanged): everything said there holds for a rich.2 row, and this file only adds `show`. A poll that does not declare `LIO-answer-rich.2` gets rows byte-for-byte as before. No request body, no send route and no other timeline version changes. Machine-readable shapes: `lio-answer-rich-schema.2.json` (references the rich.1 schema and the card catalogue schema `backend/cj_api/tests/lio_card_catalog.schema.v1.json`, copies neither); examples (13 valid, 17 invalid): `lio-answer-rich-examples.2.json`; offline checker: `check_lio_answer_rich.py` (`check(rich, answer, accepts='LIO-answer-rich.2')`).

**Status of the pieces.** This file fixes the wire. The catalogue (`cards.1`, `docs/design/lio-card-catalog.md`) and its writer and reader functions (`lio_harness/cards.py`: `effect`, `wire`) come with it. The worker host writes the effect (`lio_harness_host.py`), and `/v2/lio/timeline` accepts the declaration and reads `show` (`lio_dialogue_routes.py`; tests `backend/cj_api/tests/test_lio_rich_show_row.py`); the App's declaration, decoding, drawing and fallback are UI-1's. A server image from before that answers `LIO-answer-rich.2` with a `400` like any other unknown value, and the App falls back (below).

## Why a new version

`LIO-answer-rich.1` is compared byte for byte, an older App declares it, and its rows must not change. The catalogue cards are a new key (`show`) beside the rich.1 tool cards (`cards`), not inside them: a different table, different checks, a different producer (the new chain, `Reply.cards`), no `open` action.

## Declaring support

`GET /v2/lio/timeline?conversation_id=…&before=…&accepts=<value>` — **one value**, now from three:

| `accepts` | Keys a row may carry besides the `LIO-timeline.2` ones |
|---|---|
| not sent, `LIO-answer-followups.1`, `LIO-answer-rich.1` | as in rich.1, byte-for-byte as today; **never `show`** |
| `LIO-answer-rich.2` | everything of the rich.1 line; `rich.version` is `LIO-answer-rich.2`, and `rich` may also carry `show` |

The `400` rules of rich.1 stand, with `LIO-answer-rich.2` now a known value on `/v2/lio/timeline`. `/v3/lio/timeline` is unchanged: only `LIO-answer-rich.1` there, `LIO-answer-rich.2` is a `400` (plan rows carry no cards). It is a read-side declaration only, as in rich.1: the `lio_show:` effect is written whatever App reads the row later.

**Switch.** The same `CJ_LIO_ANSWER_RICH` and account list as rich.1: with `off`, a rich.2 declaration is not a 400 and the row is what `LIO-answer-followups.1` returns. `show` has no switch of its own: no `lio_show:` effect exists unless the new chain (`CJ_LIO_HARNESS`, its own account list) answered the turn.

**Rolling back** to an image that does not know rich.2 answers `400` to the declaration: the App re-reads the same page with `LIO-answer-rich.1` (and on a further `400` with `LIO-answer-followups.1`, as today), remembers that in memory only for 15 minutes or until restart, and tries rich.2 again afterwards. Older images ignore the `lio_show:` prefix (they match effects by known prefixes only).

## `show`

```json
"rich": {"version": "LIO-answer-rich.2", "show": {"version": "cards.1", "cards": [{"kind": "ask", "zh": "…", "gloss": "…", "original": "…"}]}}
```

- `show.version` is the catalogue version, now `cards.1`; an App that sees another catalogue version ignores `show` (not the rest of `rich`).
- `show.cards`: 1 to 4 cards, **one per kind**, in the order the reply made them. Each card is `{"kind": …}` plus the fields of that kind in the catalogue (`ask`, `driver`, `source`, `steps`, `local_help`, `allergy_offer`, `pick_choice`, `save_phrase_hint`, `shop_assist`), exactly the catalogue schema. An optional field without a value is left out, never `null`. The catalogue fixes characters, lengths, masking and dates (`docs/design/lio-card-catalog.md` §3); the server checks them at write and at every read.
- `show` appears only on a `completed` row with a non-empty `answer` and `trip = null` (as `cards`), only when at least one card passes the checks of this read; a `failed`, `sending` or `answering` row never carries it.
- The compact UTF-8 JSON of `rich` stays at most **16384 bytes**; if it is more, `entities`, then `cards`, then `show` are dropped, never `trip_receipt`. The effect behind `show` is at most 8192 bytes (below), so `show` alone always fits.
- The text never depends on the card: a reply that has a card says nothing like "the card below" (`failure.ASK_LEAD`, test in `test_lio_harness_cards.py`), so an App that reads rich.1 shows a complete answer without it.

**Stored** as one effect `lio_show:{"cards":[…],"version":"cards.1"}` (compact, sorted keys, non-ASCII as is, written by `cards.effect`), after `lio_source:` and before the answer text, at most one per run, none without cards. Every field of a card is bounded except `ask.original` (the traveler's own message, masked); when the effect would pass 8192 bytes, `original` is left out, which is optional, so the effect is always written. A control character in `original` (even NUL) is written as a JSON escape. A lone surrogate cannot be written as UTF-8: `failure.ask_card` turns it into U+FFFD, and the catalogue fails any card that still carries one (`card:character:<field>`), at write and at read. **Order:** the rich.1 order of writing is the old chain's, after its streamed text; the new chain composes the whole reply before the host writes anything, and writes `lio_show:` before the text so that a reader never sees the text of a reply whose cards are still to come. **At every read** the server takes the last `lio_show:` effect and runs `cards.wire`: the JSON is parsed, a version other than `cards.1` drops all of it, every card is checked again by the catalogue of that read, a card that fails, a second card of a kind and any card past the limit are dropped alone; nothing left means no `show`.

## App behaviour

1. Declare `LIO-answer-rich.2` on `/v2/lio/timeline`; fall back as above.
2. Decode `rich` of either version: a rich.2 row has everything a rich.1 row has, with the same rules. Decode `show` with `try?`, card by card: an unknown `kind`, an unknown field, a missing required field or a value of the wrong type drops that card only; a `show` whose `version` is not `cards.1` is ignored whole. The server has checked every card against the whole catalogue at this read (characters, lengths, masking, dates); the App may check those rules again but does not have to.
3. Draw each card with its native view (`LioCatalogCards.swift`), under the answer text, in the order sent. `ask.original` is shown to the traveler only, under the card; `zh` is the text for the other person.
4. History reads follow the same rules.

## Privacy

`show` carries what the catalogue lists and nothing else: public places and links, Chinese for a stranger, and the traveler's own message, masked (numbers of five or more digits, emails, phone-like runs) and sent back only on that traveler's own timeline. No coordinate, user position, contact or document. `Cache-Control: no-store` unchanged.

## Review checklist (red line: contract)

V2-1 the byte-for-byte cases of rich.1 (no `accepts`, followups.1, rich.1, rich off) unchanged by this version, with no extra database read · V2-2 the 400 rules: rich.2 known on v2 only, still 400 on v3 · V2-3 rollback: older images ignore `lio_show:` everywhere effects are read (timeline, display snapshot, summaries, export, erasure) · V2-4 every card checked again at read, dropped alone, one per kind, at most 4 · V2-5 sizes: the effect always fits (original left out), `rich` drop order · V2-6 the reply text never points at a card · V2-7 every limit has a negative example; the cards in the examples are the catalogue's own examples, checked by `cards.check` and through `effect` and `wire` (`test_lio_answer_rich_contract.py`).
