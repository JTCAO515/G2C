# LioLab 2.0 · KB Gold 440 -> 715 -> 2,261 -> 3,924 (+ Isolated Scope-1133) Offline Grounding, Contrastive & Compliance Suite (`#2740`)

Offline-first, zero-cost regression evaluation suite upgrading LioLab 2.0 from 2,261 to the **R17 Final Edition (3,924 primary multi-turn China KB QA gold questions)** with **61 contrastive anti-misleading matched-pair families** (`32 change` + `29 hold`, preserving the core 8 zero-tolerance families byte-for-byte) plus a **strictly isolated 1,133-case separate-review supplement** (`separate-review/scope-1133.v1.jsonl`, excluded from primary scores), while preserving 100% byte-for-byte backward compatibility with the 440, R2-275, 715, R7-582, and 2,261 baselines.

## Contents

### Preserved Legacy Baselines (Byte-for-Byte Unchanged SHA-256)
- `questions-all.v1.jsonl` — Original 440 baseline multi-turn synthetic travel QA cases.
- `questions-r2-275.v1.jsonl` — 275 Codex R2 multi-turn QA delta cases.
- `questions-all-715.v1.jsonl` — 715-question R2 cumulative baseline.
- `questions-r7-new-582.v1.jsonl` — 582-question R7 incremental delta.
- `questions-all-2261.v1.jsonl` — 2,261-question R7 Judge Edition baseline.
- `traveler-inputs-2261.v1.jsonl` — Blind traveler-only inputs for the 2,261 baseline.
- `matched-pairs.v1.json` — Original 8 contrastive anti-misleading matched-pair families (`5 change` + `3 hold`, zero-tolerance gate).
- `pending-place-ingest.v1.json` — R7 pre-Wave3 compatibility manifest (406 pending places / 407 questions / 30 held).

### R17 Final Primary Gold Suite (3,924 Questions)
- `questions-all-3924.v1.jsonl` — Canonical UTF-8 JSONL containing all **3,924** R17 primary gold multi-turn QA cases (`2,261 - 5 withheld + 1,668 new = 3,924`, with 23 rubric revisions keeping original traveler queries verbatim) across 9 language tags (`en`, `zh`, `de`, `ko`, `ru`, `fr`, `ja`, `es`, `zh-Hant`), 3 difficulty tiers (`medium`, `hard`, `expert`), and 16 canonical vertical domains + `places_enrichment`. Enforces 0 duplicate `case_id`, 0 personal PII, 0 plaintext `http://` links, 0 retired vendor references, 0 `thepaper.cn`/OSM markers, and 0 internal audit terms in traveler fields.
- `traveler-inputs-3924.v1.jsonl` — Clean blind traveler-only input file (`case_id`, `lang`, `history`, `user_query` only; zero target KB IDs or scoring rubrics) matching `questions-all-3924.v1.jsonl` 1:1.
- `questions-r17-new-1668.v1.jsonl` — Exact **1,668** incremental R17 QA cases added over 2,261 (exact 1:1 subset of `questions-all-3924.v1.jsonl`).
- `matched-pairs-61.v1.json` — Strict JSON manifest of all **61** R17 contrastive anti-misleading matched-pair families (`32 change` + `29 hold`: original 8 `declarative_core_8` **undilutable zero-tolerance hard-gate families** + 53 `structured_r17_pair` multilingual families scored in a strictly separate auxiliary bucket with semantic fact/swap/clause-polarity checks -> **3,863** effective traveler families).
- `r17-lineage-manifest.v1.json` — Declarative lineage & hold manifest linking 2,261 -> 3,924 (5 withheld cases from 2,261 with self-verified canonical record SHA-256 digests, 23 revised cases, 22 R17 held cases including Hong Kong Disneyland Crystal Lotus closure, 30 earlier isolated-place holds, and all 761 canonical-to-legacy R17 place ID mappings).

### Strictly Isolated Separate-Review Supplement (`separate-review/`, Never Mixed into Primary Score)
- `separate-review/scope-1133.v1.jsonl` — **1,133** separate-purpose evaluation questions covering previously untested main-KB entries (0 `case_id` overlap with `questions-all-3924.v1.jsonl`; reports set `evaluation_scope = "separate_review_supplement"` and `excluded_from_primary_score = true`).
- `separate-review/scope-1133-inputs.v1.jsonl` — Clean blind traveler-only input file matching `scope-1133.v1.jsonl` 1:1.
- `separate-review/scope-1133-roles.v1.json` — Schema-validated purpose-role manifest partitioning all 1,133 cases into 5 explicit roles: `limited_fact` (459), `confirmed_scope` (240), `experience_boundary` (192), `revision_only` (161), and `uncertainty_only` (81).

### Engine & Tests
- `dataset.py` — Fail-closed strict JSONL, traveler-input, matched-pair, lineage-manifest, and scope-1133 role loaders (rejecting symlinks, duplicate keys, schema drift, and primary/supplement `case_id` overlap), canonical domain inference across legacy and wave prefixes, live `knowledge/domains/` + `knowledge/places/*.v1.json` partition classifier, zero-PII / zero-`http://` / zero-retired-vendor / zero-traveler-internal-term hygiene auditor, deterministic stratified sampler, and summary statistics.
- `evaluator.py` — Offline zero-cost grounding, dynamic ingest-partition, 61-group contrastive shift/hold (Core-8 declarative + R17-53 multilingual structured), separate-review purpose-role, and zero-tolerance compliance red-line regression evaluator backed directly by `backend/cj_api/domain_knowledge.py` and `knowledge/places/*.v1.json`, plus an optional active-5-provider online adapter (`deepseek`, `dashscope`, `openai`, `google`, `hunyuan`) with anti-SSRF host whitelist, DashScope daily ¥30 budget cap, circuit breaker, and fail-closed skips.

## Dynamic Ingest Readiness Partitions (Pre/Post `[KB-Stock-1/2]` Compatible)

The evaluator dynamically cross-checks every question against the currently checked-out `knowledge/domains/` and `knowledge/places/*.v1.json`:

| Partition | Post-Wave3 / Pre-Stock1&2 (`3,142` domains / `2,525` places) | Meaning |
|---|---:|---|
| `verifiable_domain` | 1,799 | All required domain KB IDs already ingested in `knowledge/domains/` |
| `verifiable_places` | 448 | All required `pl_*` IDs already ingested in `knowledge/places/*.v1.json` |
| `verifiable_places_and_domain` | 9 | Both place & domain KB IDs already ingested |
| `pending_domain_ingest` | 1,313 | Awaits `[KB-Stock-1-Domains-R17]` domain KB ingest |
| `pending_place_ingest` | 355 | Awaits `[KB-Stock-2-Places-125Cities-8Lang]` places ingest |

Once `[KB-Stock-1]` and `[KB-Stock-2]` merge into `knowledge/domains/` and `knowledge/places/`, all 1,313 pending domain cases and 355 pending place cases automatically promote to `verifiable_*` with zero code changes.

## CLI Usage

```sh
# Default suite (all-3924): verifiable EN/ZH strict gate (70% Recall@5, 90% non-empty, 0 redlines)
python3 -B -m eval.kb_gold_440.evaluator --suite all-3924 --partition verifiable-domain --lang en --lang zh --dry-run --strict-gate

# Full 3,924 offline baseline dry-run (0 paid calls; writes reports outside git)
python3 -B -m eval.kb_gold_440.evaluator --suite all-3924 --dry-run --output-dir .local/eval/kb-gold-3924

# Core-8 zero-tolerance contrastive gate vs all-61 R17 contrastive evaluation
python3 -B -m eval.kb_gold_440.evaluator --suite all-3924 --contrastive-only --contrastive-set core-8 --dry-run --strict-gate
python3 -B -m eval.kb_gold_440.evaluator --suite all-3924 --contrastive-only --contrastive-set all-61 --dry-run
python3 -B -m eval.kb_gold_440.evaluator --suite all-3924 --contrastive-only --contrastive-set core-8 --recorded-answers .local/contrastive_answers.json --strict-gate

# Strictly isolated separate-review scope-1133 supplement (filterable by --scope-role)
python3 -B -m eval.kb_gold_440.evaluator --suite scope-1133 --dry-run --output-dir .local/eval/kb-gold-scope-1133
python3 -B -m eval.kb_gold_440.evaluator --suite scope-1133 --scope-role confirmed_scope --lang en --lang zh --dry-run --strict-gate

# Legacy backward-compatible suites (all-2261, r7-new-582, all-715, base-440, r2-275, r17-new-1668)
python3 -B -m eval.kb_gold_440.evaluator --suite all-2261 --partition verifiable --lang en --dry-run --limit 40 --strict-gate
python3 -B -m eval.kb_gold_440.evaluator --suite base-440 --dry-run --limit 40 --strict-gate

# Run unit & regression test suite
uv run --locked python -B -m pytest -p no:cacheprovider eval/tests/test_kb_gold_440.py backend/tests/test_lio_callsites_inventory.py
```
