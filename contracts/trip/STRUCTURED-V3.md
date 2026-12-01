# TRIP structured.3 / structured-read.2

#860, parent #859. Additive calendar representation; runtime enablement belongs to
#861/#862/#863. Old content, protocols, signatures and stored histories are unchanged.
See [design](../../backend/trip/UNDATED-V3-DESIGN.md),
[content schema](structured-schema.3.json), [examples](structured-examples.3.json),
[read schema](structured-read-schema.2.json), [read examples](structured-read-examples.2.json).

`calendar.state=undated` has no start_date and every day has only a continuous positive
day_index. Dated has an explicit ISO start_date and each day's date equals start+index−1.
The content's items retain stable IDs and source/fixed observations; schedule endpoints
refer to day_index and explicit time/timezone/offset observations. Missing is never today.
Legacy unknown calendar observations are never reclassified as this new undated mode.

Date checks distinguish not_checked/unknown/clear/conflict. Undated weather and day_opening
are not_checked/date_not_set. A clear/conflict claim needs original evidence, and the
protected producer must attest provenance; a schema validator does not verify weather,
opening hours, booking, feasibility, identity or write authority.

GET `/v2/trip-structured-list` and `/v6/trip-structured` use TRIP-structured-read.2.
Summaries retain ID/version/content hash and add calendar/day_count: structured.3 has
explicit values, legacy1/2 have null, meaning **legacy**, not undated. Detail retains exact
original content and its canonical SHA. Old endpoints cannot silently convert or flatten
new content; they remain explicit old capabilities. The new read is owner-protected data,
never a commit token. Byte caps, pagination, fresh AUTH and protected encoding remain.

Conversion appends a new version; fixed items/source/time/order are retained. Hard fixed
date conflicts prevent a contradictory commit, while evidence-backed availability conflicts
are returned without automatically rearranging the plan. Undo appends a version restoring
the complete prior content, with current source/identity protection; old undo is not widened.

`check_structured_v3.py` is an **offline contract checker**. It tests shape plus ordinal,
calendar arithmetic, references and canonical detail digest; it reuses the unchanged old
field grammar on a private validation copy. It is not a new publisher or runtime adapter.
The old format hashes and old positive/negative behavior remain. No migration is needed.

## Optional item `place` (2026-12, additive; the only change to the frozen structured.3 grammar)

An item may carry one optional key, `place`: the result of checking the item's place name on Amap. **Absent means never
checked**; content without it is byte-for-byte what it was and keeps its hashes. The model never writes it: the server
adds it after the plan is composed, from the provider's answer only.

- `unverified`: exactly `state`, `provider` ("amap"), `checked_at`. The check ran and found no strictly matching place, or
  could not run (quota, timeout, outage). It never blocks saving and never changes the item.
- `matched`: exactly `state`, `provider`, `checked_at`, `amap_id`, `name`, `coordinate`, `address`. `amap_id` is the
  provider's own id; `name` is the provider's name (the item's `text` is never renamed); `coordinate` is the provider's
  original GCJ-02 value in the structured.4 shape (`raw` "longitude,latitude" plus the lossless `longitude`/`latitude`
  strings and `crs` "GCJ-02": no conversion, no rounding); `address` is text or null.
- `checked_at` is UTC seconds, `YYYY-MM-DDTHH:MM:SSZ`.

`place` attests nothing about opening, booking, price, feasibility or identity beyond "the provider returned this entry
for this name"; it adds no source record and does not change `verification`, `evidence`, `source_category` or
`source_refs`.

Rules for changing content that has a `place`: replacing an item's text (the calendar edit) **removes** its `place`,
because the check was of the old name; reorder, date conversion, replan of other items, undo and partial save copy items
as they are, so a `place` stays with an item whose text did not change. `place` is not part of the legacy
(structured.1/2) grammar: validation-only copies drop it. Items of structured.4 keep their own, different `place` object.

**Compatibility.** Old content is unaffected. A consumer that checks item keys exactly rejects content that has a `place`:
the server of an image from before this change reads such a Trip as invalid, and **an App build that decodes structured.3
with an exact key list rejects the whole content** (the Swift decoder `CalendarStructuredTripDocument` did until it was
taught this key). So the server switch that writes `place` (`CJ_LIO_PLACE_CHECK`) stays off until the App build in the
testers' hands decodes it, and must be switched off before rolling the server image back.
