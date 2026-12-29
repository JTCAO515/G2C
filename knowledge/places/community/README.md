# Unofficial Community Experience Archive (S3 Isolation Lane)

This directory stores `S3 community_experience` leads harvested by the Knowledge Factory that do not meet `placelib.py` / `attraction-booking-rules.1` S1/S2 official-source requirements.

- **Strict isolation**: Files under `knowledge/places/community/` are excluded from `knowledge/places/*.v1.json`, `LioPlaces.v1.json`, `booking-rules.v1.json`, and `deploy/build.py` production Docker contexts.
- **Batch 1 (`2026-12-29`)**: `89` community place leads (`batch1-community-places.v1.json`) and `2` community booking leads (`batch1-community-bookings.v1.json`: `xiamen.nanputuo-temple`, `zhangjiajie.tianmen-mountain`).
- Promotion to the official layer requires S1/S2 official HTTPS verification and review.
