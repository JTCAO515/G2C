# Hong Kong Production Staged Rollout Runbook: KB × Harness v4 (`#2969` / `#3653`)

> **STOP / AUTHORIZATION GATE — 须 JT 书面批准后方可执行**
>
> All switches covered by this runbook default to **OFF (`off` / `0`, fail-closed)** in code and in Hong Kong production.
> **Do NOT modify `/srv/g2c-beta/switches/switches.env`, `common.env`, `worker.env`, or any Hong Kong host configuration without explicit written approval from JT for each stage.**
>
> **Inference Region Baseline (JT Decision #3, 2027-01-01)**: Production LLM inference uses **Alibaba Cloud Model Studio — Singapore International (`ap-southeast-1`, `dashscope-intl.aliyuncs.com`, International scope, excluding mainland China endpoints)**. Keep **`CJ_LIO_HARNESS_TIERED_QWEN=0`** by default (do **NOT** treat `qwen3.8-flash` as a low-cost tier; `qwen3.8-flash` is priced higher than `qwen4-35b-a3b`).

---

## 0. Scope, Prerequisites & Pre-Flight Checklist

Before requesting Stage A approval, verify **every** pre-condition on the target release image (`deploy/hk/compose.yaml` project name `g2c-beta`; real container names **`g2c-beta-api-1`** and **`g2c-beta-worker-1`**):

1. **Release Pin Integrity**: `deploy/release-tools/check-erasure-recover-pins.py --commit HEAD` returns `MEMORY_ERASURE_RECOVER_PINS_OK` (`46/46` pinned, `S27_25_SOURCES`).
2. **Contract Lock**: `contracts/ui/AnswerBlock-v2.schema.json` SHA-256 equals `45ec72295b88c501c5924376c7b448c5c4ca618f3a3896f062834df6f00e69ef` (zero breaking changes).
3. **Mandatory Harness & Hot-Switch Prerequisites**:
   - `CJ_HOT_SWITCHES=1` is set in `common.env` (required for `/run/config/switches/switches.env` loading and `SIGHUP` reload).
   - **`CJ_LIO_HARNESS=1`** and an explicit **`CJ_LIO_HARNESS_SUBJECTS_JSON`** (`["..."]` or `all`) MUST already be active in `/srv/g2c-beta/switches/switches.env` before Stage A/B/C take effect on harness turns.
   - `CJ_API_PROCESSES >= 2` is required if `SIGHUP` hot-reloading `g2c-beta-api-1` (single-process API logs `ALERT beta_api_hot_switches_need_two_processes` and ignores `SIGHUP`).
4. **8-Locale Alignment (`RT-22`)**: `CJ_I18N_ENABLED_LOCALES` accepts all 8 supported locales (`zh,en,fr,ja,ru,es,ko,de`, aligned with `cj_api.i18n_locales.SUPPORTED_LOCALES`) when `CJ_I18N_7LANG=on`.
5. **Production Inference Region & Tiered Routing Policy (JT Decision #3)**:
   - Worker runs strictly on Alibaba Cloud DashScope **Singapore International (`CJ_DASHSCOPE_REGION=ap-southeast-1`, `dashscope-intl.aliyuncs.com`)** with a matching Singapore International `CJ_MODEL_API_KEY` (excluding mainland China endpoints; zero Anthropic/DeepSeek production traffic).
   - **`CJ_LIO_HARNESS_TIERED_QWEN=0`** MUST stay `0` by default (fixed primary model only until the WP-08 32-question × 8-locale Singapore real-model benchmark completes and JT explicitly signs off).
6. **Single Home Rule (`deploy/hk/hot_switches.py`)**:
   - Confirm none of `CJ_LIO_DOMAIN_KB_ENABLED`, `CJ_LIO_HARNESS_KB_TOOLS`, `CJ_LIO_HARNESS_KB_VERIFY`, `CJ_LIO_HARNESS_TIERED_QWEN` (nor any other hot switch) is set in `common.env`, `api.env`, or `worker.env`.
   - Every key in `/srv/g2c-beta/switches/switches.env` MUST appear **at most once** (duplicate keys fail `hot_switches.read()`).
7. **Dual-Role Pre-Check & Atomic Replacement Rule (`RT-02` / `EX-03`)**:
   - **NEVER** use `sed -i` or `tee -a` on `/srv/g2c-beta/switches/switches.env` (in-place edits risk truncation, permission drift, or duplicate keys; cold-start `hot_switches.apply()` exits `1` on an invalid file!).
   - **ALWAYS** build a complete candidate file via `mktemp` in `/srv/g2c-beta/switches/`, set `root:root` + `0600`, run **both** `hot_switches.check('api', ...)` and `hot_switches.check('worker', ...)` inside the running containers BEFORE replacing, then atomically `mv -f` and `SIGHUP`.
   - Emergency Kill Switch (`deploy/hk/hot_switch_agent.py`): all 4 switches (`CJ_LIO_DOMAIN_KB_ENABLED`, `CJ_LIO_HARNESS_KB_TOOLS`, `CJ_LIO_HARNESS_KB_VERIFY`, `CJ_LIO_HARNESS_TIERED_QWEN`) are registered in `DEFAULT_KILLABLE_SWITCHES` for audited one-click shutoff.

---

## 1. Atomic Candidate Update Helper (Mandatory for Every Stage & Rollback)

Run the following atomic helper on the Hong Kong host as `root` (never `sed -i`, never bare append):

```bash
# Atomic update + mandatory dual-role hot_switches.check('api') & check('worker') pre-flight
apply_switches_atomically() {
  local src="/srv/g2c-beta/switches/switches.env"
  local ts
  ts="$(date +%Y%m%dT%H%M%S)"
  cp -a "$src" "${src}.bak-${ts}"

  # Create temp candidate inside the same mounted directory so both containers can pre-check it
  # and final mv(1) is an atomic rename on the same filesystem.
  local tmp
  tmp="$(mktemp /srv/g2c-beta/switches/.switches.env.XXXXXX)"
  trap 'rm -f "$tmp"' RETURN

  # Strip managed keys cleanly (zero duplicates), then append the exact desired target values passed on stdin
  grep -Ev '^(CJ_LIO_DOMAIN_KB_ENABLED|CJ_LIO_HARNESS_KB_TOOLS|CJ_LIO_HARNESS_KB_VERIFY|CJ_LIO_HARNESS_TIERED_QWEN)=' "$src" > "$tmp" || true
  cat >> "$tmp"

  chown root:root "$tmp"
  chmod 0600 "$tmp"

  local candidate_in_container="/run/config/switches/$(basename "$tmp")"

  # Mandatory dual-role pre-check BEFORE atomic mv (fails fast on unknown/duplicate/invalid/Single-Home conflict)
  docker exec g2c-beta-api-1 python -B -c "from deploy.hk import hot_switches; hot_switches.check('api', '${candidate_in_container}'); print('API_CHECK_OK')"
  docker exec g2c-beta-worker-1 python -B -c "from deploy.hk import hot_switches; hot_switches.check('worker', '${candidate_in_container}'); print('WORKER_CHECK_OK')"

  mv -f "$tmp" "$src"
  trap - RETURN

  # Reload worker (always) and api (when API-visible switches also changed and CJ_API_PROCESSES >= 2)
  docker kill -s HUP g2c-beta-worker-1
}
```

> **Post-HUP Verification (Required after every stage or rollback)**:
> 1. Confirm `g2c-beta-worker-1` re-execs cleanly (`WORKER_HOT_SWITCHES ...` summary matches expected values, zero `ALERT beta_worker_hot_switches_refused`).
> 2. When Stage A or Stage B is active, confirm `WORKER_KB_WARMUP status=ok entries=4698 ...` completes within `< 12s` while `worker_pulse` keeps `/health/ready` green (`worker.json` age `< 15s`).
> 3. Confirm `docker exec g2c-beta-api-1 python -B -m deploy.hk.healthcheck` returns `200 OK` and `docker exec g2c-beta-api-1 python -B -c "from deploy.hk import hot_switches; hot_switches.check('api')"` + `hot_switches.check('worker')` both pass.
> 4. Record cgroup `memory.current` and `memory.peak` (or `memory.max_usage_in_bytes` on cgroup v1) and verify `failcnt == 0`.

---

## 2. Staged Activation Sequence

Each stage requires **at least 24 hours** of clean observation (or explicit JT sign-off after canary smoke) before advancing.

### Stage 0 — Baseline Safe State (All 4 KB × Harness Switches OFF)

```bash
apply_switches_atomically <<'EOF'
CJ_LIO_DOMAIN_KB_ENABLED=off
CJ_LIO_HARNESS_KB_TOOLS=0
CJ_LIO_HARNESS_KB_VERIFY=0
CJ_LIO_HARNESS_TIERED_QWEN=0
EOF
```

### Stage A — Section ⑥ Domain KB Pre-Injection (`CJ_LIO_DOMAIN_KB_ENABLED=on`)

- **Prerequisites**:
  - `CJ_LIO_HARNESS=1` + `CJ_LIO_HARNESS_SUBJECTS_JSON` active;
  - `CJ_DASHSCOPE_REGION=ap-southeast-1` (Singapore International, excluding mainland China endpoints);
  - JT written approval for Stage A.
- **What activates**:
  - Process-level single-flight read-only 4,698-entry 16-domain KB + 125-city / 3,538-place + 90-booking-rule (42 official-exclusive) grounding injected strictly into Section ⑥ (`[This turn — App material]`, max 3 blocks / 1,800 chars, discarded post-turn).
  - Startup pre-warmup on `g2c-beta-worker-1` (`WORKER_KB_WARMUP`) protected by `worker_pulse` 15s heartbeat keepalive and single-flight lock (guaranteed 1× corpus construction even under 4–16 worker threads).
  - Same-source `canonical(body)` 32 KB wire-budget trimming ensuring `len(canonical(body)) <= 32,768 B` across long multi-turn CJK sessions.
- **Canary Enablement (only after JT written approval)**:
  ```bash
  apply_switches_atomically <<'EOF'
  CJ_LIO_DOMAIN_KB_ENABLED=on
  CJ_LIO_HARNESS_KB_TOOLS=0
  CJ_LIO_HARNESS_KB_VERIFY=0
  CJ_LIO_HARNESS_TIERED_QWEN=0
  EOF
  ```
- **Key Metrics to Watch**:
  - `WORKER_KB_WARMUP status=ok` elapsed time (`< 10s`) and zero `worker_heartbeat_stale` `/health/ready` dips;
  - `trace['domain_kb']['enabled'] == True` & hit rate on travel turns;
  - DashScope Prompt Cache hit ratio remains stable (`prefix_key()` is 100% invariant to Section ⑥);
  - `AnswerBlock.v2` schema validation errors == `0`;
  - Worker cgroup `memory.peak` `< 80%` of container limit and `failcnt == 0`.

---

### Stage B — Local-First KB Tools + Step 6 Deterministic Verifiers (`CJ_LIO_HARNESS_KB_TOOLS=1`, `CJ_LIO_HARNESS_KB_VERIFY=1`)

- **Prerequisites**:
  - Stage A clean for >= 24h;
  - `CJ_LIO_HARNESS=1` + `CJ_LIO_DOMAIN_KB_ENABLED=on`;
  - WP-03 (`RT-03`/`RT-14`/`RT-19`/`RT-20`/`RT-23`/`RT-24`) & WP-04 (`RT-05`/`RT-18`) merged and verified;
  - JT written approval for Stage B.
- **What activates**:
  - `CJ_LIO_HARNESS_KB_TOOLS=1`: Exposes 3 zero-network local-first tools (`search_domain_kb`, `lookup_local_place`, `lookup_audio_guide`) covering 4,698 domain entries, 125 cities / 3,538 places, 90 booking rules / 42 official-exclusive venues, and 20 audio-guide cities / 44 tours / 372 stops.
  - `CJ_LIO_HARNESS_KB_VERIFY=1`: Enables Step 6 deterministic zero-network KB verifiers (`kb_official_booking_adr0018`, `kb_high_risk_redlines`, `kb_cross_city_isolation`) and 8-language safety/expiry footers (`apply_kb_safety_supplements`).
  - `CJ_LIO_HARNESS_TIERED_QWEN=0` stays **OFF**.
- **Canary Enablement (only after JT written approval)**:
  ```bash
  apply_switches_atomically <<'EOF'
  CJ_LIO_DOMAIN_KB_ENABLED=on
  CJ_LIO_HARNESS_KB_TOOLS=1
  CJ_LIO_HARNESS_KB_VERIFY=1
  CJ_LIO_HARNESS_TIERED_QWEN=0
  EOF
  ```
- **Key Metrics to Watch**:
  - AMap `place_search` call volume drop (local KB tools absorbing 125-city queries with 0 ms network RTT);
  - Zero `ProviderFailed` (`bounded M4 model input required`) on 9–12+ turn long CJK conversations with all 6+3 tools enabled;
  - Step 6 `kb_verify` retry rate (`< 3%` normal; spike indicates prompt/grounding drift);
  - Zero ADR-0018 third-party OTA leakage on all 42 official-exclusive venues;
  - Prompt Cache hit ratio stabilizes within 10 minutes after the one-time Section ② tool list expansion.

---

### Stage C — Gated Tiered DashScope Qwen Routing (`CJ_LIO_HARNESS_TIERED_QWEN=1`, **DEFAULT FROZEN OFF**)

> **IMPORTANT (JT Decision #3 & `RT-30`)**:
> **Do NOT enable Stage C by default.** Under Singapore International (`ap-southeast-1`) pricing, `qwen3.8-flash` is MORE expensive than `qwen4-35b-a3b` (do not treat Flash as a low-cost tier). Keep `CJ_LIO_HARNESS_TIERED_QWEN=0` until WP-08 completes the `< $3` 32-question × 8-locale real Singapore Qwen benchmark and JT explicitly approves any tiered policy.

- **Prerequisites (if explicitly approved after WP-08)**:
  - Stage B clean for >= 24h + WP-08 benchmark report signed off by JT + explicit written Stage C approval;
  - `CJ_LIO_HARNESS=1` + `CJ_DASHSCOPE_REGION=ap-southeast-1`.
- **Canary Enablement (only if explicitly approved by JT after WP-08)**:
  ```bash
  apply_switches_atomically <<'EOF'
  CJ_LIO_DOMAIN_KB_ENABLED=on
  CJ_LIO_HARNESS_KB_TOOLS=1
  CJ_LIO_HARNESS_KB_VERIFY=1
  CJ_LIO_HARNESS_TIERED_QWEN=1
  EOF
  ```
- **Key Metrics to Watch**:
  - Per-call `model_id` / `input_tokens` / `output_tokens` / `cached_tokens` telemetry (never turn-end only);
  - Per-1,000-turn Singapore DashScope spend vs fixed-model Stage B baseline;
  - `T_useful` p50 / p95 latency and zero `ProviderFailed` / `BudgetUnknown` model-identity mismatches.

---

## 3. Circuit-Breaker Redlines (Immediate Stop & Rollback Triggers)

### **OOM-Once-Stop Rule (Hard Stop — Zero Retries)**
- **Any single OOMKill (`OOMKilled=true` or cgroup `oom_kill > 0` / `memory.failcnt` increment) on `g2c-beta-worker-1` or `g2c-beta-api-1` triggers IMMEDIATE FULL ROLLBACK to Stage 0 without waiting 5 minutes and without re-enabling.** Do not retry until container memory limits / `4c16g` upgrade and cgroup peak profiling are resolved.

Trigger immediate rollback if any redline below breaches (immediately on OOM/security/privacy, or >= 5 consecutive minutes on latency/error rate):

| Signal | Redline Threshold | Action |
|---|---|---|
| **Worker / API OOMKill** | **Any single OOMKill (`>= 1`, once = stop)** | **Immediate full rollback to Stage 0 + freeze rollout** |
| Worker Container Memory | cgroup `memory.current` or `memory.peak` `> 80%` container limit | Immediate rollback to Stage 0 |
| Worker Startup Warmup / Heartbeat | `ALERT worker_kb_warmup_timeout` or `/health/ready` `worker_heartbeat_stale` | Immediate rollback to Stage 0 + inspect disk/CPU contention |
| Local KB Grounding Latency | `domain_kb` grounding `p95 > 50 ms` | Rollback Stage A/B/C |
| End-to-End `T_useful` Latency | `p95` regression `> +35%` vs pre-stage baseline | Rollback latest stage |
| `ProviderFailed` / `ProviderUnknown` / `5xx` | `> 1.5%` over 5 min window (or any `bounded M4 model input required` spike) | Rollback Stage C first, then Stage B |
| `AnswerBlock.v2` Schema / ADR-0018 | Any schema validation failure or official-exclusive OTA leak (`> 0`) | Immediate rollback Stage A/B/C + incident report |
| Memory Privacy Boundary | Any `memory='not_granted'` / `'withheld'` PII trace leak (`> 0`) | Immediate rollback Stage A/B/C + incident report |
| Daily LLM Budget Burn | Projected daily spend `> 1.3x` Stage B baseline | Rollback Stage C (`CJ_LIO_HARNESS_TIERED_QWEN=0`) immediately |

---

## 4. One-Command Atomic Rollback Procedures (Zero `sed -i`)

All 4 switches are **purely read-only / routing / verification gates** with zero database schema migrations and zero irreversible writes. Every rollback uses `mktemp` + dual-role `hot_switches.check('api'/'worker')` + atomic `mv` + `docker kill -s HUP g2c-beta-worker-1` (or `hot_switch_agent` Kill Switch).

### Rollback Stage C Only (Disable Tiered Qwen Routing)
```bash
apply_switches_atomically <<'EOF'
CJ_LIO_DOMAIN_KB_ENABLED=on
CJ_LIO_HARNESS_KB_TOOLS=1
CJ_LIO_HARNESS_KB_VERIFY=1
CJ_LIO_HARNESS_TIERED_QWEN=0
EOF
```

### Rollback Stage B + C (Keep Stage A Grounding Only)
```bash
apply_switches_atomically <<'EOF'
CJ_LIO_DOMAIN_KB_ENABLED=on
CJ_LIO_HARNESS_KB_TOOLS=0
CJ_LIO_HARNESS_KB_VERIFY=0
CJ_LIO_HARNESS_TIERED_QWEN=0
EOF
```

### Full Emergency Rollback to Stage 0 (All 4 KB × Harness v4 Switches OFF)
```bash
apply_switches_atomically <<'EOF'
CJ_LIO_DOMAIN_KB_ENABLED=off
CJ_LIO_HARNESS_KB_TOOLS=0
CJ_LIO_HARNESS_KB_VERIFY=0
CJ_LIO_HARNESS_TIERED_QWEN=0
EOF
```

### Instant Last-Known-Good Backup Restore (Atomic)
```bash
# Replace <BACKUP_FILE> with the verified pre-change backup in /srv/g2c-beta/switches/
BACKUP_FILE="/srv/g2c-beta/switches/switches.env.bak-<TIMESTAMP>"
TMP_RESTORE="$(mktemp /srv/g2c-beta/switches/.switches.restore.XXXXXX)"
cp -a "$BACKUP_FILE" "$TMP_RESTORE" && chown root:root "$TMP_RESTORE" && chmod 0600 "$TMP_RESTORE"
docker exec g2c-beta-api-1 python -B -c "from deploy.hk import hot_switches; hot_switches.check('api', '/run/config/switches/$(basename "$TMP_RESTORE")')"
docker exec g2c-beta-worker-1 python -B -c "from deploy.hk import hot_switches; hot_switches.check('worker', '/run/config/switches/$(basename "$TMP_RESTORE")')"
mv -f "$TMP_RESTORE" /srv/g2c-beta/switches/switches.env
docker kill -s HUP g2c-beta-worker-1
```

After any rollback, confirm `WORKER_HOT_SWITCHES` in `docker logs --tail 50 g2c-beta-worker-1`, verify `hot_switches.check('api')` and `hot_switches.check('worker')` both pass, and verify `g2c-beta-api-1` `/health/ready` returns `200 OK`.
