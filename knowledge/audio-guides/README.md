# Go2China GPS City Audio Guides (`knowledge/audio-guides/`)

Verified, ADR-0018 compliant museum-grade **15-city** GPS audio guide corpus (`en` + `zh` master scripts across **39 routes / 336 waypoints**, plus native broadcast-grade 6-language sidecars `de/es/fr/ja/ko/ru` across all 4 waves = 24 files, delivering **true 8-language coverage on the flagship route of every single one of all 15 cities**).

## 15-City Corpus Inventory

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
| `nanjing-audio-guide.v1.json` | 2 | 18 | 33.2 min (1,990s) | 8 / 18 | 0 |
| `zhangjiajie-audio-guide.v1.json` | 2 | 18 | 33.2 min (1,993s) | 6 / 18 | 0 |
| `lijiang-audio-guide.v1.json` | 2 | 18 | 33.1 min (1,985s) | 5 / 18 | 0 |
| `harbin-audio-guide.v1.json` | 2 | 18 | 33.3 min (1,996s) | 7 / 18 | 0 |
| **Total (15 Cities)** | **39** | **336** | **616.5 min (36,989s)** | **165 / 336** | **9** |

## 15-City Flagship True 8-Language Sidecars (24 Files · 15 Routes · 138 Waypoints × 6 New Langs = 828 Localized Sidecar Waypoints)

Native broadcast-grade `de / es / fr / ja / ko / ru` sidecars (combined with `en / zh` master scripts = **true 8 languages**, totaling **1,104 broadcast-grade flagship waypoint scripts / 2,043.5 min**) covering the primary flagship route of **every single one of all 15 cities**:

- **Wave 1 (`audio-flagship-top3.<lang>.v1.json`, 3 routes / 28 waypoints)**:
  - `tour_bj_forbidden_city` (10), `tour_sh_bund` (9), `tour_xa_terracotta_warriors` (9)
- **Wave 2 (`audio-cdgzhz-flagship.<lang>.v1.json`, 4 routes / 36 waypoints)**:
  - `tour_cd_panda_base` (9), `tour_gz_shamian_yongqing` (9), `tour_hz_west_lake` (9), `tour_su_humble_administrator` (9)
- **Wave 3 (`audio-hkmacqgl-flagship.<lang>.v1.json`, 4 routes / 38 waypoints)**:
  - `tour_hk_central_peak` (9), `tour_mo_historic_centre` (10), `tour_cq_yuzhong_8d` (10), `tour_gl_li_river_cruise` (9)
- **Wave 4 (`audio-tier2-flagship.<lang>.v1.json`, 4 routes / 36 waypoints)**:
  - `tour_nj_zijinshan_ming_republic` (9), `tour_zjj_yuanjiajie_tianzishan` (9), `tour_lj_dayan_unesco_mufu` (9), `tour_hrb_central_street_sophia` (9)

All other 24 secondary routes render full 8-language UI chrome and safely fall back to English (`en`) narration when the active locale is outside `en/zh`.

## Compliance & Provenance Guarantees

- **Zero-Commission & Ticket Independence**: `adr_0018_compliant: true`, `partner_links: false`, `ticket_included: false`, `medical_claims: false` across every pack, sidecar, tour, and waypoint.
- **Traveler-Copy Hygiene**: Zero internal engineering codes (`ADR-*`, `B113`, `B114`, `KB*`, `S1`/`S2`/`S3`, `PR #`, `Codex`), zero OTA/reseller links, zero `http://` links, and zero Markdown artifacts in spoken scripts.
- **Coordinate Hygiene**: Verified coordinates are strictly `WGS-84` under `CC0-1.0` from Wikidata (`wikidata:Q<id>`); interior/sub-hall waypoints without a distinct verified QID are explicitly `null` (tap-to-play only; zero ODbL OSM scraping). Runtime geofence engines project WGS-84 to GCJ-02 locally inside Mainland China while leaving Hong Kong and Macau WGS-84 coordinates unshifted.
- **Validity Window**: `checked_on: 2026-12-30`, `expires_on: 2027-06-30` (`semiannual`).

## Offline Validation

```bash
python3 -B knowledge/audio-guides/validate_audio_guides.py
```
