# Community & Non-Official Isolation Archive

This directory isolates non-official community leads (`S3 community_experience`), entries lacking an
independent official source after wiki/OTA/invalid-port removal, unverified foreign-guest hotels,
and cross-prefecture entries outside the target city boundary from the official
`knowledge/places/*.v1.json` catalog and `knowledge/attractions/booking-rules.v1.json`.

- `batch1-community-places.v1.json`: 91 isolated non-official/cross-city place entries from Batch 1 (never bundled into `LioPlaces.v1.json`, `backend/fact/cj_fact/places_*.v1.json`, or production Docker images).
- `batch1-community-bookings.v1.json`: 2 community booking leads (`xiamen.nanputuo-temple`, `zhangjiajie.tianmen-mountain`) isolated from `booking-rules.v1.json`.
- `batch4-community-places.v1.json`: 485 isolated entries across the 75 Batch-4 expansion cities (466 `S3 community_experience` leads + 15 entries lacking an independent verified HTTPS S1/S2 official source after removing `gov.uk`/airline guides/affiliate booking pages/HTTP-only/invalid-port links + 2 cross-prefecture Yanbian entries removed from `baishan` + 2 hotels lacking verified foreign-guest reception), strictly excluded from `LioPlaces.v1.json`, `backend/fact/cj_fact/places_*.v1.json`, and production Docker images.
