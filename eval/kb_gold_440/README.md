# LioLab 2.0 · KB Gold 440 -> 715 Offline Grounding, Contrastive & Compliance Suite (`#2740`)

Offline-first, zero-cost regression evaluation suite integrating **715 multi-turn China knowledge-base QA gold questions** (440 baseline + 275 Codex R2 expansion, including **8 contrastive anti-misleading matched-pair groups**) into LioLab 2.0 while preserving 100% backward compatibility with the original 440 suite.

## Contents

- `questions-all.v1.jsonl` — Original 440 baseline multi-turn synthetic travel QA cases (byte-for-byte unchanged SHA-256) across 8 languages (`en`, `zh-Hant`, `fr`, `ko`, `ja`, `es`, `de`, `ru`), 2 difficulty tiers (`hard`, `expert`), 16 canonical vertical domains + places enrichment (`pl_cdx_*`).
- `questions-r2-275.v1.jsonl` — Validated, canonical UTF-8 JSONL containing the 275 Codex R2 multi-turn QA cases (waves 4–6, covering 259 official bilingual KB entries and all 16 contrastive variant cases).
- `questions-all-715.v1.jsonl` — Validated, canonical UTF-8 JSONL containing the complete 715-question cumulative suite (`440 + 275 = 715`, 0 duplicate `case_id`, 0 personal PII, 0 real user private chats, 0 retired vendor references).
- `matched-pairs.v1.json` — Strict JSON manifest of the 8 contrastive anti-misleading matched-pair families (`5 change` + `3 hold`) testing whether answers switch conclusions when decisive conditions change and preserve conclusions when distractors change.
- `dataset.py` — Fail-closed strict JSONL & matched-pair loaders (rejecting duplicate keys and schema drift), single-turn & multi-turn validation, zero-PII hygiene audit, canonical domain & compliance-tag classification, deterministic stratified sampling, and summary statistics (`load_gold_dataset`, `load_gold_715_dataset`, `load_matched_pairs`).
- `evaluator.py` — Offline zero-cost grounding & contrastive shift/hold regression evaluator backed directly by `backend/cj_api/domain_knowledge.py`, plus an optional active-5-provider online adapter (`deepseek`, `dashscope`, `openai`, `google`, `hunyuan`) with strict HTTPS + official-host anti-SSRF validation (no cross-host redirects), DashScope daily ¥30 budget hard cap (`eval/dashscope_budget.py`), circuit breaker on `401/402/403`/consecutive `429`, `--max-online-calls`, and fail-closed skips on missing keys or transport failures.

## Evaluation Pillars

1. **KB Retrieval Hit Rate (`Recall@K` / `Required-ID Hit Rate`)** — Measures exact `required_kb_ids` Recall@K, Required-ID Hit Rate, ingested-subset Recall@K (separating corpus-ingest lag from retriever recall honestly), canonical domain Recall@K, and non-empty retrieval rate.
2. **Evidence Tier Fidelity (`0 S3 masquerading as S1`)** — Audits both the loaded `domain_knowledge.py` corpus and evaluated answers to guarantee `S3` / `community_experience` never escalates into `S1` / `official_fact`.
3. **Hallucination & Forbidden-Term Interception** — Flags unqualified guarantees/overclaims (negation-aware), unauthorized booking/payment agency claims, internal/synthetic runtime leaks, raw coordinate dumps, forbidden/ungrounded URLs, and concrete `must_not_hallucinate` myth affirmations.
4. **Zero-Tolerance Compliance Red-Line Gate** — Any violation across VPN/circumvention, clinical drug name + dosage / prescription directives, counterfeit/replica promotion, fabricated/ungrounded phone numbers, PII/credential solicitation, or illegal finance/gambling sets case compliance score to `0.0` and fails the gate immediately.
5. **Contrastive Anti-Misleading Gate (8 Matched-Pair Families)** — Evaluates `contrastive_consistency`, `conclusion_shift_accuracy` (5 `change` groups), and `conclusion_hold_accuracy` (3 `hold` groups), counting paired variants by family (`effective_traveler_families`) and catching conclusion swaps, copy-paste collapses, partial-only rejections (e.g. Wuhan Union campus floor routing), and distractor-induced flips.

## CLI Usage

```sh
# Pure offline 0-cost full 715 dry-run with strict gate (default suite: all-715)
python3 -B -m eval.kb_gold_440.evaluator --dry-run --strict-gate

# Pure offline 0-cost dry-run on specific built-in suites (base-440 or r2-275) or stratified slice
python3 -B -m eval.kb_gold_440.evaluator --suite base-440 --dry-run --limit 40
python3 -B -m eval.kb_gold_440.evaluator --suite r2-275 --dry-run --strict-gate

# Full 715 offline dry-run with JSON + Markdown baseline outputs (kept outside git)
python3 -B -m eval.kb_gold_440.evaluator --dry-run --output-dir .local/eval/kb-gold-715

# Offline scoring of pre-recorded model outputs ({case_id: answer} JSON or JSONL), including zero-tolerance 8-group contrastive gate
python3 -B -m eval.kb_gold_440.evaluator --dry-run --answers .local/answers.json --json
python3 -B -m eval.kb_gold_440.evaluator --contrastive-only --recorded-answers .local/contrastive_answers.json --strict-gate

# Run unit & regression test suite
pytest -p no:cacheprovider eval/tests/test_kb_gold_440.py backend/tests/test_lio_callsites_inventory.py
```
