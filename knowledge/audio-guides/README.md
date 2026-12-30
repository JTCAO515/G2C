# Go2China GPS City Audio Guides (`knowledge/audio-guides/`)

Verified, ADR-0018 compliant museum-grade 11-city GPS audio guide corpus (`en` + `zh` master scripts across 31 routes / 264 waypoints, plus native broadcast-grade 6-language sidecars `de/es/fr/ja/ko/ru` delivering true 8-language coverage on the Top 3 flagship routes).

## 11-City Corpus Inventory

| City Pack | Tours | Waypoints | Audio Duration | Verified CC0 WGS-84 Coords | Official-Only Tours |
|---|---:|---:|---:|---:|---:|
| `beijing-audio-guide.v1.json` | 5 | 40 | 76.4 min (4,586s) | 18 / 40 | 2 (Forbidden City, National Museum) |
| `shanghai-audio-guide.v1.json` | 3 | 25 | 45.6 min (2,738s) | 13 / 25 | 0 |
| `xian-audio-guide.v1.json` | 3 | 25 | 45.0 min (2,700s) | 10 / 25 | 1 (Terracotta Warriors & Lishan Garden) |
| `chengdu-audio-guide.v1.json` | 3 | 25 | 45.1 min (2,708s) | 7 / 25 | 2 (Giant Panda Base, Wuhou Shrine) |
| `guangzhou-audio-guide.v1.json` | 3 | 25 | 46.2 min (2,771s) | 14 / 25 | 1 (Chen Clan Ancestral Hall) |
| `hangzhou-audio-guide.v1.json` | 3 | 25 | 48.1 min (2,885s) | 14 / 25 | 1 (Lingyin Feilaifeng) |
| `suzhou-audio-guide.v1.json` | 2 | 18 | 34.1 min (2,045s) | 7 / 18 | 2 (Humble Administrator's Garden, Suzhou Museum) |
| `chongqing-audio-guide.v1.json` | 2 | 20 | 35.0 min (2,103s) | 11 / 20 | 0 |
| `guilin-audio-guide.v1.json` | 2 | 18 | 32.3 min (1,938s) | 5 / 18 | 0 |
| `hongkong-audio-guide.v1.json` | 3 | 25 | 44.4 min (2,662s) | 23 / 25 | 0 |
| `macau-audio-guide.v1.json` | 2 | 18 | 31.5 min (1,889s) | 17 / 18 | 0 |
| **Total (11 Cities)** | **31** | **264** | **483.8 min (29,025s)** | **139 / 264** | **9** |

## Flagship Top 3 True 8-Language Sidecars (`audio-flagship-top3.<lang>.v1.json`)

Native broadcast-grade `de / es / fr / ja / ko / ru` sidecars (combined with `en / zh` master scripts = **true 8 languages**) covering 3 flagship routes (**28 waypoints × 6 new languages = 168 localized waypoints**):

- `tour_bj_forbidden_city` (10 waypoints)
- `tour_sh_bund` (9 waypoints)
- `tour_xa_terracotta_warriors` (9 waypoints)

All other 28 routes render full 8-language UI chrome and safely fall back to English (`en`) narration when the active locale is outside `en/zh`.

## Compliance & Provenance Guarantees

- **Zero-Commission & Ticket Independence**: `adr_0018_compliant: true`, `partner_links: false`, `ticket_included: false`, `medical_claims: false` across every pack, sidecar, tour, and waypoint.
- **Traveler-Copy Hygiene**: Zero internal engineering codes (`ADR-*`, `B113`, `B114`, `KB*`, `S1`/`S2`, `PR #`), zero OTA/reseller links, zero `http://` links, and zero Markdown artifacts in spoken scripts.
- **Coordinate Hygiene**: Verified coordinates are strictly `WGS-84` under `CC0-1.0` from Wikidata (`wikidata:Q<id>`); interior/sub-hall waypoints without a distinct verified QID are explicitly `null` (tap-to-play only; zero ODbL OSM scraping). Runtime geofence engines project WGS-84 to GCJ-02 locally inside Mainland China while leaving Hong Kong and Macau WGS-84 coordinates unshifted.
- **Validity Window**: `checked_on: 2026-12-30`, `expires_on: 2027-06-30` (`semiannual`).

## Offline Validation

```bash
python3 -B knowledge/audio-guides/validate_audio_guides.py
```
