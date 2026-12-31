# Hong Kong Production Staged Rollout Runbook: KB × Harness v4 (`#2969`)

> **STOP / AUTHORIZATION GATE — 须 JT 书面批准后方可执行**
>
> All switches covered by this runbook default to **OFF (`off` / `0`, fail-closed)** in code and in Hong Kong production.
> **Do NOT modify `/srv/g2c-beta/switches/switches.env`, `worker.env`, or any Hong Kong host configuration without explicit written approval from JT for each stage.**

---

## 0. Scope & Pre-Flight Checklist

Before requesting Stage A approval, verify all pre-conditions on the target release image (`origin/main` with `[Harness-KB-1]` `#3786`, `[Harness-KB-2]` `#3790`, `[Harness-KB-3]` merged):

1. **Release Pin Integrity**: `deploy/release-tools/check-erasure-recover-pins.py --commit HEAD` returns `MEMORY_ERASURE_RECOVER_PINS_OK` (`46/46` pinned, `S27_24_SOURCES`).
2. **Contract Lock**: `contracts/ui/AnswerBlock-v2.schema.json` SHA-256 equals `45ec72295b88c501c5924376c7b448c5c4ca618f3a3896f062834df6f00e69ef` (zero breaking changes).
3. **E2E-200 Deterministic Gate**: `eval/kb_harness_e2e_200.py` passes 100% (16/16 domains, 8/8 locales, 61/61 contrastive zero regression, 30/30 ADR-0018 official-exclusive zero commission leak, 100% `AnswerBlock.v2` schema pass, 100% `prefix_key()` byte invariance).
4. **DashScope Region & Allowlist**: Worker runs strictly on Alibaba Cloud DashScope (`CJ_DASHSCOPE_REGION=ap-southeast-1` or `cn-beijing`, allowlisted Qwen models only: `qwen3.8-flash`, `qwen-plus`, `qwen3.7-plus`, `qwen4-35b-a3b`, `qwen4-max`; zero Anthropic/DeepSeek production traffic).
5. **Single Home Rule (`hot_switches.py`)**: Confirm none of the 4 switches below is duplicated in `common.env` or `worker.env` before adding to `/srv/g2c-beta/switches/switches.env`.

---

## 1. Staged Activation Sequence

Each stage requires **at least 24 hours** of clean observation (or explicit JT sign-off after canary smoke) before advancing. Apply via root-owned `0600` `/srv/g2c-beta/switches/switches.env` + `docker kill -s HUP g2c-worker` (zero container rebuild; worker re-execs cleanly after finishing the active pass).

### Stage A — Section ⑥ Domain KB Pre-Injection (`CJ_LIO_DOMAIN_KB_ENABLED=on`)

- **What activates**:
  - Zero-network read-only 4,698-entry 16-domain KB + 125-city / 3,438-place + 49-booking-rule grounding injected strictly into Section ⑥ (`[This turn — App material]`, max 3 blocks / 1,800 chars, discarded post-turn).
  - Turn-local geographic scoping (`resolve_turn_kb_cities`) eliminating cross-city contamination.
  - `AnswerBlock.v2` deterministic rich cards (30/30 official-exclusive `verified_link_card(scope="official_only")`, `media: []` graceful fallback, 2–3 place commission-neutral `place_carousel`, S1/S2 source link cards, closed 22-tool chips <= 3).
- **Canary Enablement (only after JT written approval)**:
  ```bash
  # On HK host (root): append to /srv/g2c-beta/switches/switches.env
  CJ_LIO_DOMAIN_KB_ENABLED=on
  docker kill -s HUP g2c-worker
  ```
- **Key Metrics to Watch**:
  - `trace['domain_kb']['enabled'] == True` & hit rate on travel turns;
  - DashScope Prompt Cache hit ratio (must remain stable; `prefix_key()` is 100% invariant to Section ⑥);
  - `AnswerBlock.v2` schema validation errors == `0`;
  - Worker RSS memory delta (in-process LRU-cached KB corpus <= `+180 MB` steady state).

---

### Stage B — Local-First KB Tools + Step 6 Deterministic Verifiers (`CJ_LIO_HARNESS_KB_TOOLS=1`, `CJ_LIO_HARNESS_KB_VERIFY=1`)

- **Prerequisite**: Stage A clean for >= 24h + JT written approval for Stage B.
- **What activates**:
  - `CJ_LIO_HARNESS_KB_TOOLS=1`: Exposes 3 zero-network local-first tools (`search_domain_kb`, `lookup_local_place`, `lookup_audio_guide`) in fixed canonical order in Section ② (reduces paid AMap `place_search` calls on known 125-city POIs and 15-city audio guides).
  - `CJ_LIO_HARNESS_KB_VERIFY=1`: Enables Step 6 deterministic zero-network KB verifiers (`kb_official_booking_adr0018`, `kb_high_risk_redlines`, `kb_cross_city_isolation`) and 8-language safety/expiry footers (`apply_kb_safety_supplements`).
- **Canary Enablement (only after JT written approval)**:
  ```bash
  # On HK host (root): update /srv/g2c-beta/switches/switches.env
  CJ_LIO_DOMAIN_KB_ENABLED=on
  CJ_LIO_HARNESS_KB_TOOLS=1
  CJ_LIO_HARNESS_KB_VERIFY=1
  docker kill -s HUP g2c-worker
  ```
- **Key Metrics to Watch**:
  - AMap `place_search` call volume drop (local KB tools absorbing 125-city queries with 0 ms network RTT);
  - Step 6 `kb_verify` retry rate (`< 3%` normal; spike indicates prompt/grounding drift);
  - `kb_safety_supplements` footer attachment on allergen/medical/expired turns (zero extra LLM retry cost);
  - Zero ADR-0018 third-party OTA leakage on all 30 official-exclusive venues;
  - Prompt Cache hit ratio stabilizes within 10 minutes after the one-time Section ② tool list expansion.

---

### Stage C — Gated Tiered DashScope Qwen Routing (`CJ_LIO_HARNESS_TIERED_QWEN=1`)

- **Prerequisite**: Stage B clean for >= 24h + JT written approval for Stage C.
- **What activates**:
  - Deterministic per-attempt DashScope Qwen tiering via `kb_model_router.select_tiered_qwen_model`:
    - Routine high-hit S1/S2 single-city or national `zh`/`en` Q&A (`attempt == 0`) → `qwen3.8-flash`
    - Complex multi-city corridors, trip planning/compare/edit, non-`zh`/`en` 6 locales (`ja/ko/fr/es/ru/de`), or low-confidence turns lacking S1/S2 hits → `qwen4-35b-a3b`
    - Step 6 verification retry escalation (`attempt >= 1`) or high-risk decisions (`risk_level == 'high'` / `gate.risk == 'high'`) → `qwen4-max`
  - Zero-PII routing metadata recorded in `TurnResult.trace['model_routing']` without mutating `prefix_key()`.
- **Canary Enablement (only after JT written approval)**:
  ```bash
  # On HK host (root): update /srv/g2c-beta/switches/switches.env
  CJ_LIO_DOMAIN_KB_ENABLED=on
  CJ_LIO_HARNESS_KB_TOOLS=1
  CJ_LIO_HARNESS_KB_VERIFY=1
  CJ_LIO_HARNESS_TIERED_QWEN=1
  docker kill -s HUP g2c-worker
  ```
- **Key Metrics to Watch**:
  - `trace['model_routing']['tier']` share (`flash` vs `standard` vs `max`; `max` share should stay `< 15%`);
  - Per-1,000-turn DashScope spend vs Stage B baseline (target net cost reduction with higher complex-turn quality);
  - `T_useful` p50 / p95 latency per tier (`qwen3.8-flash` fast path vs `qwen4-35b-a3b` / `qwen4-max`);
  - Zero `ProviderFailed` / `BudgetUnknown` model-identity mismatches in worker logs.

---

## 2. Circuit-Breaker Redlines (Immediate Rollback Triggers)

Trigger immediate rollback **without waiting** if any redline breaches for >= 5 consecutive minutes:

| Signal | Redline Threshold | Action |
|---|---|---|
| Worker Container RSS / OOM | RSS > `80%` container limit or any OOMKill | Immediate rollback to Stage 0 (all 4 switches off) |
| Local KB Grounding Latency | `domain_kb` grounding `p95 > 50 ms` | Rollback Stage A/B/C |
| End-to-End `T_useful` Latency | `p95` regression `> +35%` vs pre-stage baseline | Rollback latest stage |
| `ProviderUnknown` / `5xx` Rate | `> 1.5%` over 5 min window (excluding upstream DashScope outage) | Rollback Stage C first, then Stage B |
| `AnswerBlock.v2` Schema / ADR-0018 | Any schema validation failure or official-exclusive OTA leak (`> 0`) | Immediate rollback Stage A/B/C + incident report |
| Memory Privacy Boundary | Any `memory='not_granted'` / `'withheld'` PII trace leak (`> 0`) | Immediate rollback Stage A/B/C + incident report |
| Daily LLM Budget Burn | Projected daily spend `> 1.3x` Stage B baseline after Stage C | Rollback Stage C (`CJ_LIO_HARNESS_TIERED_QWEN=0`) |

---

## 3. One-Command Rollback Procedures

All 4 switches are **purely read-only / routing / verification gates** with zero database schema migrations and zero irreversible writes. Rolling back immediately restores prior behavior after worker reload.

### Rollback Stage C Only (Disable Tiered Qwen Routing)
```bash
sudo sed -i '/^CJ_LIO_HARNESS_TIERED_QWEN=/d' /srv/g2c-beta/switches/switches.env && \
  echo 'CJ_LIO_HARNESS_TIERED_QWEN=0' | sudo tee -a /srv/g2c-beta/switches/switches.env >/dev/null && \
  docker kill -s HUP g2c-worker
```

### Rollback Stage B + C (Disable Local KB Tools, Step 6 KB Verifiers & Tiered Qwen)
```bash
sudo sed -i '/^CJ_LIO_HARNESS_\(KB_TOOLS\|KB_VERIFY\|TIERED_QWEN\)=/d' /srv/g2c-beta/switches/switches.env && \
  printf 'CJ_LIO_HARNESS_KB_TOOLS=0\nCJ_LIO_HARNESS_KB_VERIFY=0\nCJ_LIO_HARNESS_TIERED_QWEN=0\n' | sudo tee -a /srv/g2c-beta/switches/switches.env >/dev/null && \
  docker kill -s HUP g2c-worker
```

### Full Emergency Rollback to Stage 0 (All KB × Harness v4 Switches OFF)
```bash
sudo sed -i '/^CJ_LIO_\(DOMAIN_KB_ENABLED\|HARNESS_KB_TOOLS\|HARNESS_KB_VERIFY\|HARNESS_TIERED_QWEN\)=/d' /srv/g2c-beta/switches/switches.env && \
  printf 'CJ_LIO_DOMAIN_KB_ENABLED=off\nCJ_LIO_HARNESS_KB_TOOLS=0\nCJ_LIO_HARNESS_KB_VERIFY=0\nCJ_LIO_HARNESS_TIERED_QWEN=0\n' | sudo tee -a /srv/g2c-beta/switches/switches.env >/dev/null && \
  docker kill -s HUP g2c-worker
```

After any rollback, verify worker startup logs show the expected switch summary and `healthcheck.py` returns `200 OK`.
