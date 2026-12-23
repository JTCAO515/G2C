# LIO-answer-blocks.1 — Unified Block-Based Rich Answer Protocol (`blocks.1`, additive `LIO-answer-rich.3`)

This contract defines the ordered, declarative native block array protocol (`blocks.1`, aligned with declarative native UI principles) for Lio answers, unifying the previously fragmented `rich.show`, `rich.cards`, `rich.entities`, and trip card paths into a single validated structure while keeping `LIO-answer-rich.1`, `LIO-answer-rich.2`, and `cards.1` 100% backward compatible.

- **Implementation**: `backend/cj_api/lio_harness/blocks.py`
- **Streaming / AG-UI progress events**: `backend/cj_api/lio_harness/streaming.py`
- **iOS decoder**: `ios/Modules/CJShell/Sources/CJLioUser/LioAnswerBlock.swift`
- **Legacy catalogue**: `contracts/message/LIO-ANSWER-RICH-V2.md`, `docs/design/lio-card-catalog.md`

## 1. Core Principles

1. **Model never invents UI, URLs, deep links, prices, or verification badges.** Code builds every structured block from the trusted `EvidenceStore`, reviewed fact cards, or validated `cards.1` cards. All action identifiers belong to closed enums interpreted locally by the client.
2. **Validate before emit, drop individually.** Every block is checked by `blocks.check_block()`. An invalid block is dropped on its own and recorded in `trace['blocks_dropped']`; the text and valid sibling blocks stay.
3. **Plain text sufficiency.** If plain text answers the turn cleanly (brief follow-up, cultural explanation, ordinary Q&A), emit only a `text` block — never force a card.
4. **At most one primary visual card per turn.** `media_pick_card`, `driver_action_card`, `shop_card`, and `trip_diff_card` share the primary visual slot (`MAX_PRIMARY_CARDS = 1`).
5. **Lift trip-card vs display-block mutual exclusion.** A `trip_diff_card` may coexist in the same reply with `text` blocks, `inline_tool_action` blocks, and non-primary `legacy_card` blocks (`source`, `steps`, `local_help`, `allergy_offer`, `ask`, `save_phrase_hint`). Only two primary visual cards compete for the single primary slot.
6. **Backward compatibility and graceful skipping.** Older clients ignore unknown block types individually and ignore unknown `version` values whole. Existing `Reply.cards` and `lio_show:` effects remain unchanged alongside additive `Reply.blocks` and `lio_blocks:`.

## 2. Wire Format (`LIO-answer-rich.3` additive extension)

Stored on the run as an additive effect `lio_blocks:<compact-sorted-json>`:

```json
{
  "version": "blocks.1",
  "blocks": [
    {
      "type": "text",
      "lead": "I'd pick Hangzhou for you.",
      "body": "You can start slow, photograph West Lake, and visit tea hills in the afternoon."
    },
    {
      "type": "media_pick_card",
      "subject_kind": "city",
      "primary_id": "city_hangzhou",
      "title": "Hangzhou",
      "primary_reason_keys": ["pace_relaxed", "scenic_photo"],
      "tradeoff": "Shorter window if you also want Suzhou gardens.",
      "alt_id": "city_suzhou",
      "alt_when": "Prefer classic gardens over lakeside walks",
      "verified_status": "verified",
      "actions": ["preview_itinerary", "compare_alternative"]
    },
    {
      "type": "inline_tool_action",
      "action": "save_to_cards",
      "label": "Save to My Cards"
    }
  ]
}
```

- `version`: strictly `"blocks.1"`. Clients seeing any other version ignore `blocks` whole without failing the rest of `rich`.
- `blocks`: ordered array of 1 to 8 validated blocks (`MAX_BLOCKS = 8`), at most 1 primary visual block (`MAX_PRIMARY_CARDS = 1`).
- **Effect budget**: at most `8192` UTF-8 bytes (`MAX_EFFECT_BYTES = 8192`). When oversized because of an embedded `legacy_card` of kind `ask`, its optional `original` field is stripped first so the rest fits.
- **Additive timeline policy**: On `/v2/lio/timeline`, existing `LIO-answer-rich.1` and `LIO-answer-rich.2` declarations stay byte-for-byte unchanged (`rich.blocks` is reserved for future read-side `accepts=LIO-answer-rich.3` opt-in). Older images ignore the `lio_blocks:` effect prefix.

## 3. Declarative Native Block Catalogue (7 Types)

### 3.1 `text` (non-primary)
| Field | Required | Rules |
|---|---|---|
| `lead` | No | Single-line bold opening conclusion, `<= 160` chars |
| `body` | Yes | Non-empty text, `<= 4000` chars |
| `entity_refs` | No | Array of `{start, end, place_id}` (`0 <= start < end`, non-overlapping Unicode scalar bounds, valid `place_id`, no arbitrary URL) |

### 3.2 `media_pick_card` (primary visual slot; upgrades `pick_choice`)
| Field | Required | Rules |
|---|---|---|
| `subject_kind` | Yes | `"place" \| "city" \| "gift"` |
| `primary_id` | Yes | Place ID (`^pl_[a-z]{2}_[a-z0-9]+(_[a-z0-9]+)*$`) for `place`; safe ASCII key (`<= 64`, `[a-z0-9_-]`) for `city` / `gift` |
| `title` | No | Code-injected display title, single-line `<= 80` |
| `subtitle` | No | Code-injected subtitle / bilingual name, single-line `<= 80` |
| `media_key` | No | Bundled/authorized asset key (`<= 128`, safe ASCII path characters only; no `://`, no `..`, no leading `/`) |
| `primary_reason_keys` | Yes | 1–2 unique single-line strings, each `<= 80` |
| `tradeoff` | Yes | Single-line string, `<= 80` |
| `alt_id` | No | Validated ID matching `subject_kind` rules, must differ from `primary_id` |
| `alt_when` | No | Single-line `<= 80`; requires `alt_id` |
| `verified_status` | Yes | `"verified" \| "stale" \| "unknown"`; when an `EvidenceStore` is provided at compose/check time, `"verified"` must be backed by the store |
| `actions` | No | Unique subset of `["preview_itinerary", "compare_alternative", "save_to_cards", "open_place", "get_a_ride", "face_to_face"]` |

### 3.3 `driver_action_card` (primary visual slot; upgrades `driver`)
| Field | Required | Rules |
|---|---|---|
| `destination_zh` | Yes | Single-line `<= 40` |
| `address_zh` | No | Single-line `<= 80` |
| `landmark` | No | Single-line `<= 40` |
| `pickup_note` | No | Single-line `<= 60` |
| `gloss` | No | Single-line `<= 160` |
| `eyebrow` | No | Code-injected city/time eyebrow, single-line `<= 40` |
| `media_key` | No | Safe asset/thumb key (no URL) |
| `primary_action` | Yes | Strictly `"show_fullscreen"` |
| `secondary_actions` | No | Unique subset of `["play_audio", "get_a_ride"]` |

### 3.4 `shop_card` (primary visual slot; upgrades `shop_assist`)
| Field | Required | Rules |
|---|---|---|
| `mode` | Yes | `"price_compare" \| "similar_items"` |
| `item_label` | Yes | Single-line `<= 80`; rejects forbidden fraud/authenticity claims |
| `price_verdict_scope` | Yes | `"local_only" \| "sample_compared" \| "unverified"` |
| `spec_checks` | Yes | 1–5 unique `<key>:<status>` entries matching `cards.1` |
| `barcode` | No | ASCII alphanumeric `<= 32` |
| `quoted_price_cny` | No | Canonical non-negative decimal (`cards._price_cny`); backed by `EvidenceStore` when present |
| `sample_min_cny` | No | Canonical non-negative decimal (`cards._price_cny`); paired with `sample_max_cny`, `min <= max` |
| `sample_max_cny` | No | Canonical non-negative decimal (`cards._price_cny`) |
| `sample_count` | No | Integer `1..100000` |
| `observed_at` | No | Real calendar day `YYYY-MM-DD` (`2000-2099`) |
| `media_key` | No | Safe asset/thumb key (no URL) |
| `search_keywords_zh` | No | 1–4 unique single-line `<= 40`; rejects forbidden fraud/authenticity claims |
| `inquiry_zh` | No | Single-line `<= 120`; rejects forbidden fraud/authenticity claims |
| `size_unconfirmed` | No | Boolean |
| `actions` | No | Unique subset of `["compare_prices", "ask_seller", "see_similar", "copy_chinese_name", "scan_tag"]` |

Strictly forbidden fields: `url`, `is_fake`, `is_scam`, `authenticity`, `deep_link`, `href`.

### 3.5 `trip_diff_card` (primary visual slot; coexists with `text`, `inline_tool_action`, `legacy_card`)
| Field | Required | Rules |
|---|---|---|
| `summary` | Yes | Single-line `<= 120` |
| `changes` | Yes | 1–8 items, each `{op, label, day_label?, detail?}` where `op` is `"add" \| "remove" \| "move" \| "replace"`, `label` single-line `<= 80`, optional `day_label` `<= 32`, optional `detail` `<= 120` |
| `status` | Yes | `"proposed" \| "confirmed"` (never `"booked"`) |
| `actions` | No | Unique subset of `["preview_itinerary", "confirm_change", "discard_change"]` |

### 3.6 `inline_tool_action` (non-primary)
| Field | Required | Rules |
|---|---|---|
| `action` | Yes | Closed enum: `"scan_tag" \| "save_to_cards" \| "face_to_face" \| "preview_itinerary" \| "get_a_ride" \| "compare_prices"` |
| `label` | No | Single-line `<= 40` |
| `target_id` | No | Validated `place_id` or safe ASCII key (`<= 64`, no URL or deep link) |

### 3.7 `legacy_card` (non-primary)
| Field | Required | Rules |
|---|---|---|
| `card` | Yes | Full `cards.1` object for `source`, `steps`, `local_help`, `allergy_offer`, `ask`, or `save_phrase_hint`; re-checked with `cards.check()` |

### 3.8 `memory_toast` (non-primary, #3589 Milestone C)
| Field | Required | Rules |
|---|---|---|
| `toast_id` | Yes | Safe ASCII key (`<= 64`, `[a-z0-9_-]`) |
| `summary` | Yes | Single-line `<= 120` |
| `scope` | Yes | `"journey" \| "long_term"` (never `"turn_only"`) |
| `subject` | Yes | `"self" \| "companion" \| "gift_recipient"`; `"long_term"` strictly requires `"self"` |
| `actions` | No | Unique subset of `["undo", "dismiss"]` |

## 4. Legacy Mapping (`cards.1` -> `blocks.1`)

| Legacy source | `blocks.1` block |
|---|---|
| Answer text + `rich.entities` | `text` (`lead`, `body`, `entity_refs`) |
| `pick_choice` | `media_pick_card` (enriched from `EvidenceStore` when present) |
| `driver` | `driver_action_card` (default `primary_action: "show_fullscreen"`, `secondary_actions: ["play_audio", "get_a_ride"]`) |
| `shop_assist` | `shop_card` (`mode: "price_compare"` when `quoted_price_cny` or sample range exists, else `"similar_items"`) |
| `source` / `steps` / `local_help` / `allergy_offer` / `ask` / `save_phrase_hint` | `legacy_card` |
| `rich.cards` (taxi/metro/transport/currency) | Optional `inline_tool_action` enum hints (no arbitrary URLs) |
| Trip edit / draft diff proposal | `trip_diff_card` (coexists with `text`, `inline_tool_action`, and `legacy_card`) |

## 5. Tiered Streaming & AG-UI Honest Progress Events

Two delivery modes (`streaming.streaming_policy(route, state, gate=gate)`):
- **`stream_text`**: Ordinary explanation, culture, and non-high-risk chat turns may stream text and deterministically validated `block_ready` events immediately to cut perceived latency.
- **`verify_before_emit`**: High-risk policy (`entry_policy` / `policy` contract), safety/allergy/halal/mobility turns, `trip_draft_plan`, `trip_edit`, and memory write/status turns wait for full verification before emitting `block_ready` and `text_delta`.

Event kinds (`StreamEvent`):
- `status`: `{tool, stage, text}` — honest, traveler-facing status text from fixed bilingual templates (never internal reasoning, SQL, tokens, credentials, coordinates, or raw IDs).
- `block_ready`: `{block}` — only blocks that pass `blocks.check_block()`.
- `text_delta`: `{text}` — answer text delta.
- `done`: `{outcome, policy, conservative}` — terminal turn marker.

## 6. Privacy & Rollback

- No raw coordinates, user location, account IDs, tokens, or arbitrary external URLs appear inside `blocks.1` or `status` events.
- `ask` embedded inside `legacy_card` keeps `failure.masked` validation identical to `cards.1`.
- Rolling back ignores the `lio_blocks:` effect prefix; `lio_show:` and plain answer text remain intact.
