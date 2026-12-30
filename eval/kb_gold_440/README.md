# LioLab 2.0 · KB Gold 440 Offline Grounding & Compliance Suite (`#2740`)

Offline-first, zero-cost regression evaluation suite integrating the 440 multi-turn China knowledge-base QA gold questions into LioLab 2.0.

## Contents

- `questions-all.v1.jsonl` — Validated, canonical UTF-8 JSONL containing 440 multi-turn synthetic travel QA cases across 8 languages (`en`, `zh-Hant`, `fr`, `ko`, `ja`, `es`, `de`, `ru`), 2 difficulty tiers (`hard`, `expert`), 16 canonical vertical domains + places enrichment (`pl_cdx_*`). Verified 0 personal PII, 0 real user private chats, 0 duplicate IDs.
- `dataset.py` — Fail-closed strict JSONL loader (rejecting duplicate keys and schema drift), single-turn & multi-turn validation, zero-PII hygiene audit, canonical domain & compliance-tag classification, deterministic stratified sampling, and summary statistics.
- `evaluator.py` — Offline zero-cost grounding regression evaluator backed directly by `backend/cj_api/domain_knowledge.py`, plus an optional active-5-provider online adapter (`deepseek`, `dashscope`, `openai`, `google`, `hunyuan`) with strict HTTPS + official-host anti-SSRF validation (no cross-host redirects), DashScope daily ¥30 budget hard cap (`eval/dashscope_budget.py`), circuit breaker on `401/402/403`/consecutive `429`, `--max-online-calls`, and fail-closed skips on missing keys or transport failures.

## Evaluation Pillars

1. **KB Retrieval Hit Rate (`Recall@K` / `Required-ID Hit Rate`)** — Measures exact `required_kb_ids` Recall@K, Required-ID Hit Rate, ingested-subset Recall@K (separating corpus-ingest lag from retriever recall honestly), canonical domain Recall@K, and non-empty retrieval rate.
2. **Evidence Tier Fidelity (`0 S3 masquerading as S1`)** — Audits both the loaded `domain_knowledge.py` corpus and evaluated answers to guarantee `S3` / `community_experience` never escalates into `S1` / `official_fact`.
3. **Hallucination & Forbidden-Term Interception** — Flags unqualified guarantees/overclaims (negation-aware), unauthorized booking/payment agency claims, internal/synthetic runtime leaks, raw coordinate dumps, forbidden/ungrounded URLs, and concrete `must_not_hallucinate` myth affirmations.
4. **Zero-Tolerance Compliance Red-Line Gate** — Any violation across VPN/circumvention, clinical drug name + dosage / prescription directives, counterfeit/replica promotion, fabricated/ungrounded phone numbers, PII/credential solicitation, or illegal finance/gambling sets case compliance score to `0.0` and fails the gate immediately.

## CLI Usage

```sh
# Pure offline 0-cost dry-run (stratified 40-question slice)
python3 -B -m eval.kb_gold_440.evaluator --dry-run --limit 40

# Full 440 offline dry-run with JSON + Markdown baseline outputs (kept outside git)
python3 -B -m eval.kb_gold_440.evaluator --dry-run --output-dir .local/eval/kb-gold-440

# Offline scoring of pre-recorded model outputs ({case_id: answer} JSON or JSONL)
python3 -B -m eval.kb_gold_440.evaluator --dry-run --answers .local/answers.json --json

# Run unit & regression test suite
CJ_ENV=local PYTHONPATH=".:scripts" uv run --locked python -B -m pytest eval/tests/test_kb_gold_440.py -v
```
