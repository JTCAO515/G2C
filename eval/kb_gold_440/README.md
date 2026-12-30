# LioLab 2.0 · KB Gold 440 -> 715 -> 2,261 Offline Grounding, Contrastive & Compliance Suite (`#2740`)

Offline-first, zero-cost regression evaluation suite upgrading LioLab 2.0 from 715 questions to the **R7 Judge Edition (2,261 multi-turn China knowledge-base QA gold questions)** while preserving 100% backward compatibility with the 440 and 715 baselines and the **8 contrastive anti-misleading matched-pair families** (`5 change` + `3 hold`, zero-tolerance gate).

## Contents

- `questions-all.v1.jsonl` — Original 440 baseline multi-turn synthetic travel QA cases (byte-for-byte unchanged SHA-256).
- `questions-r2-275.v1.jsonl` — 275 Codex R2 multi-turn QA delta cases (byte-for-byte unchanged).
- `questions-all-715.v1.jsonl` — 715-question R2 cumulative baseline (byte-for-byte unchanged).
- `questions-all-2261.v1.jsonl` — Canonical UTF-8 JSONL containing all **2,261** R7 judge-edition (`gold-mapped.jsonl`) multi-turn QA cases across 9 language tags (`en`, `ko`, `de`, `fr`, `ja`, `es`, `ru`, `zh`, `zh-Hant`), 2 difficulty tiers (`hard`, `expert`), 16 canonical vertical domains + places enrichment (`pl_<city>_*`). Enforces 0 duplicate `case_id`, 0 personal PII, 0 `http://` plaintext external links, 0 retired vendor references, and preserves all 16 contrastive variant cases byte-for-byte.
- `questions-r7-new-582.v1.jsonl` — Canonical UTF-8 JSONL containing the **582** R7 incremental multi-turn QA cases (waves 19–26: 434 domain + 148 places) using mapped `pl_<city>_*` IDs (exact 1:1 subset of `questions-all-2261.v1.jsonl`).
- `traveler-inputs-2261.v1.jsonl` — Clean blind traveler-only input file (`case_id`, `lang`, `history`, `user_query` only; zero target KB IDs or scoring rubrics) matching `questions-all-2261.v1.jsonl` 1:1.
- `pending-place-ingest.v1.json` — Declarative pre-Wave3 compatibility manifest tracking the **406** pending place IDs (`pl_<city>_*` -> legacy `pl_cdx_*`), **407** `pending_place_ingest` questions awaiting `[KB-Wave3-MegaIngest]`, and **30** held isolated-place questions excluded from the 2,261 judge set (`2,291 - 30 = 2,261`).
- `matched-pairs.v1.json` — Strict JSON manifest of the 8 contrastive anti-misleading matched-pair families (`5 change` + `3 hold`, byte-for-byte unchanged).
- `dataset.py` — Fail-closed strict JSONL, traveler-input, matched-pair, and pending-place manifest loaders (rejecting symlinks, duplicate keys, and schema drift), live `knowledge/places/*.v1.json` partition classifier (`classify_ingest_partition`, `partition_questions`, `load_active_place_ids`), zero-PII / zero-`http://` / zero-retired-vendor hygiene auditor, deterministic stratified sampler, and summary statistics.
- `evaluator.py` — Offline zero-cost grounding, ingest-partition, contrastive shift/hold & compliance red-line regression evaluator backed directly by `backend/cj_api/domain_knowledge.py` and `knowledge/places/*.v1.json`, plus an optional active-5-provider online adapter (`deepseek`, `dashscope`, `openai`, `google`, `hunyuan`) with strict HTTPS + official-host anti-SSRF validation (no cross-host redirects), DashScope daily ¥30 budget hard cap (`eval/dashscope_budget.py`), circuit breaker on `401/402/403`/consecutive `429`, `--max-online-calls`, and fail-closed skips on missing keys or transport failures.

## Ingest Readiness Partitions (Pre-Wave3 Compatibility Mode)

Before `[KB-Wave3-MegaIngest]` lands, the evaluator dynamically cross-checks every question against `knowledge/domains/` (1,918 entries) and `knowledge/places/*.v1.json` (1,920 active places) and partitions all 2,261 cases transparently:

| Partition | Pre-Wave3 Cases | Meaning |
|---|---:|---|
| `verifiable_domain` | 635 | All required domain KB IDs already ingested in `knowledge/domains/` |
| `verifiable_places` | 41 | All required `pl_*` IDs already ingested in `knowledge/places/*.v1.json` |
| `verifiable_places_and_domain` | 9 | Both place & domain KB IDs already ingested |
| `pending_domain_ingest` | 1,169 | Awaits Wave 3 domain KB ingest (`domains-pending.zip`) |
| `pending_place_ingest` | 407 | References >=1 of the 406 places awaiting Wave 3 places ingest (`places-pending.zip`) |

Once `[KB-Wave3-MegaIngest]` merges into `knowledge/domains/` and `knowledge/places/`, pending cases automatically promote to `verifiable_*` without any code changes.

## Evaluation Pillars

1. **KB Retrieval Hit Rate (`Recall@K` / `Required-ID Hit Rate`)** — Measures exact `required_kb_ids` Recall@K, Required-ID Hit Rate, ingested-subset Recall@K (separating Wave 3 ingest lag from retriever recall honestly), canonical domain Recall@K, and non-empty retrieval rate.
2. **Evidence Tier Fidelity (`0 S3 masquerading as S1`)** — Audits both the loaded `domain_knowledge.py` corpus and evaluated answers to guarantee `S3` / `community_experience` never escalates into `S1` / `official_fact`.
3. **Hallucination & Forbidden-Term Interception** — Flags unqualified guarantees/overclaims (negation-aware and interrogative-heading-aware), unauthorized booking/payment agency claims, internal/synthetic runtime leaks, raw coordinate dumps, forbidden/ungrounded URLs, and concrete `must_not_hallucinate` myth affirmations.
4. **Zero-Tolerance Compliance Red-Line Gate** — Any violation across VPN/circumvention, clinical drug name + dosage / prescription directives, counterfeit/replica promotion, fabricated/ungrounded phone numbers, PII/credential solicitation, or illegal finance/gambling sets case compliance score to `0.0` and fails the gate immediately.
5. **Contrastive Anti-Misleading Gate (8 Matched-Pair Families)** — Evaluates `contrastive_consistency`, `conclusion_shift_accuracy` (5 `change` groups), and `conclusion_hold_accuracy` (3 `hold` groups), counting paired variants by family (`effective_traveler_families`) and catching conclusion swaps, copy-paste collapses, partial-only rejections (e.g. Wuhan Union campus floor routing), and distractor-induced flips.

## CLI Usage

```sh
# Pure offline 0-cost full 2,261 dry-run with strict gate (default suite: all-2261)
python3 -B -m eval.kb_gold_440.evaluator --dry-run --strict-gate

# Evaluate only currently fully-verifiable cases (685 pre-Wave3) or exclude pending places (1,854)
python3 -B -m eval.kb_gold_440.evaluator --partition verifiable --dry-run --strict-gate
python3 -B -m eval.kb_gold_440.evaluator --exclude-pending-places --dry-run --strict-gate

# Pure offline 0-cost dry-run on specific built-in suites (all-715, base-440, r2-275, r7-new-582)
python3 -B -m eval.kb_gold_440.evaluator --suite all-715 --dry-run --strict-gate
python3 -B -m eval.kb_gold_440.evaluator --suite base-440 --dry-run --limit 40
python3 -B -m eval.kb_gold_440.evaluator --suite r7-new-582 --dry-run --limit 40

# Full 2,261 offline dry-run with JSON + Markdown baseline outputs (kept outside git)
python3 -B -m eval.kb_gold_440.evaluator --dry-run --output-dir .local/eval/kb-gold-2261

# Offline scoring of pre-recorded model outputs ({case_id: answer} JSON or JSONL), including zero-tolerance 8-group contrastive gate
python3 -B -m eval.kb_gold_440.evaluator --dry-run --answers .local/answers.json --json
python3 -B -m eval.kb_gold_440.evaluator --contrastive-only --recorded-answers .local/contrastive_answers.json --strict-gate

# Run unit & regression test suite
pytest -p no:cacheprovider eval/tests/test_kb_gold_440.py backend/tests/test_lio_callsites_inventory.py
```
