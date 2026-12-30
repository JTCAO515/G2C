# Go2China (G2C) #KB33 GPS City Audio Guides (`knowledge/audio-guides/`)

Verified, ADR-0018 compliant museum-grade bilingual (`en` + `zh`) GPS audio guide corpus feeding the Build 113-E (`#2969`) 8-language city audio guide engine across **Beijing**, **Shanghai**, and **Xi'an**.

## Inventory

| City Pack | Tours | Waypoints | Audio Duration | Verified CC0 WGS-84 Coords | Official-Only Tours |
|---|---:|---:|---:|---:|---:|
| `beijing-audio-guide.v1.json` | 5 | 40 | 76.4 min (4,586s) | 18 / 40 | 2 (Forbidden City, National Museum) |
| `shanghai-audio-guide.v1.json` | 3 | 25 | 45.6 min (2,738s) | 13 / 25 | 0 |
| `xian-audio-guide.v1.json` | 3 | 25 | 45.0 min (2,700s) | 10 / 25 | 1 (Terracotta Warriors & Lishan Garden) |
| **Total** | **11** | **90** | **167.1 min (10,024s)** | **41 / 90** | **3** |

## Compliance & Provenance Guarantees

- **ADR-0018 Zero-Commission & Ticket Independence**: `adr_0018_compliant: true`, `partner_links: false`, `ticket_included: false`, `medical_claims: false` across every pack, tour, and waypoint. Official-only real-name booking venues strictly direct visitors to official channels with zero third-party markup or commission links.
- **S1 Official Provenance**: All 90 waypoints carry `evidence_type: "official_fact"` and verified `https://` official sources (UNESCO World Heritage Centre, national museums, municipal government & tourism portals, and peer-reviewed *Nature Scientific Reports* archaeological research). Zero OTA, Wiki, shortlink, tracking parameter, or `http://` URLs.
- **Coordinate Hygiene**: Verified coordinates are strictly `WGS-84` under `CC0-1.0` sourced from Wikidata (`wikidata:Q<id>`); interior/sub-hall waypoints without a distinct verified QID are explicitly `null` (tap-to-play only; zero ODbL OSM scraping or fabricated coordinates). Runtime geofence engines project WGS-84 to GCJ-02 locally inside Mainland China via exact polygon boundaries.
- **Validity Window**: `checked_on: 2026-12-30`, `expires_on: 2027-06-30` (`semiannual`).

## Offline Validation

```bash
python3 -B knowledge/audio-guides/validate_audio_guides.py
```
