# Community & Non-Official Isolation Archive (Batch 1)

This directory isolates non-official community leads (`S3 community_experience`), entries lacking an
independent official source after `wikivoyage.org` removal (`pl_dl_xizhou_ancient_town`), and
cross-city entries outside the target city boundary (`pl_zjj_furong_town_link`, Xiangxi `CN_433100`)
from the official `knowledge/places/*.v1.json` catalog and `knowledge/attractions/booking-rules.v1.json`.

- `batch1-community-places.v1.json`: 91 isolated non-official/cross-city place entries (never bundled into `LioPlaces.v1.json`, `backend/fact/cj_fact/places_*.v1.json`, or production Docker images).
- `batch1-community-bookings.v1.json`: 2 community booking leads (`xiamen.nanputuo-temple`, `zhangjiajie.tianmen-mountain`) isolated from `booking-rules.v1.json`.
