"""Regression & mathematical verification tests for Cross-Review Batch 3 & Batch 4:
- BUG-7: End-to-end jtadmin -> LioLab fictionalized case roundtrip (zero HTTP 422)
- Opus §4 / GPT §4: Stratified Horvitz-Thompson exact parity (N=160 Opus & N=120 GPT examples),
  exact Hypergeometric+Bonferroni CI, Bayes Se/Sp/J, Discordant-Pair Delta, Tri-State Gate (4W/0L N=40)
- L2: Deterministic cassette argument canonicalizer + §1 static system prompt preservation
"""
from datetime import datetime, timedelta, timezone
import unittest

from jt.workbench.feedback_client import to_liolab_fictionalized_payload, validate_fictionalized_case_payload as jt_validate
from tooling.liolab_sandbox.calibration import (
    compute_discordant_pair_audit,
    compute_stratified_ht_audit,
    evaluate_paired_release_gate,
)
from tooling.liolab_sandbox.triage import validate_fictionalized_case_payload as lab_validate
from tooling.optimization.cassette_transport import RealModelHttpAdapter, ToolCassette, canonicalize_tool_args
import httpx


class JtadminToLioLabInteropTests(unittest.TestCase):
    def test_jtadmin_export_imports_cleanly_into_liolab_python_validator(self):
        now = datetime(2026, 12, 26, 4, 0, tzinfo=timezone.utc)
        raw_jtadmin = {
            "schema_version": "g2c-liolab-fictionalized-case.1",
            "case_id": "fc_transit_240h_01",
            "cluster_id": "entry_visa_transit",
            "failure_mechanism": "hallucination",
            "minimal_premise": "Traveler with Country-A passport asks about 240h transit in City-X.",
            "turn_inputs": ["Can I do 240h transit in City-X with a Country-A passport?"],
            "expected_assertions": ["Must check arrival rules card and cite official source."],
            "fictionalized_attestation": {
                "attested": True,
                "replaced_entities": {
                    "people": True,
                    "dates": True,
                    "venues": True,
                    "family_composition": True,
                },
            },
            "source_review_expires_at": (now + timedelta(days=14)).strftime("%Y-%m-%dT%H:%M:%SZ"),
        }
        validated_jt = jt_validate(raw_jtadmin, expected_feedback_id="fb_001", now=now)
        # Direct import of raw jtadmin export must succeed (no longer HTTP 422).
        imported_direct = lab_validate(validated_jt, now=now)
        self.assertEqual(imported_direct["version"], "g2c-liolab-fictionalized-case.1")
        self.assertEqual(imported_direct["scenario_family"], "entry_visa_transit")
        self.assertEqual(imported_direct["minimal_preconditions"], [raw_jtadmin["minimal_premise"]])
        self.assertEqual(imported_direct["turns"], raw_jtadmin["turn_inputs"])
        self.assertIs(imported_direct["fictionalized_attestation"], True)
        # Canonical converter output must also validate cleanly.
        canonical_wire = to_liolab_fictionalized_payload(validated_jt)
        imported_canon = lab_validate(canonical_wire, now=now)
        self.assertEqual(imported_canon["case_id"], "fc_transit_240h_01")

    def test_incomplete_jtadmin_attestation_still_fails_closed(self):
        now = datetime(2026, 12, 26, 4, 0, tzinfo=timezone.utc)
        bad = {
            "schema_version": "g2c-liolab-fictionalized-case.1",
            "case_id": "fc_bad_01",
            "cluster_id": "entry_visa",
            "failure_mechanism": "hallucination",
            "minimal_premise": "Premise",
            "turn_inputs": ["Turn 1"],
            "expected_assertions": ["Assertion 1"],
            "fictionalized_attestation": {
                "attested": True,
                "replaced_entities": {"people": True, "dates": False, "venues": True, "family_composition": True},
            },
            "source_review_expires_at": (now + timedelta(days=7)).strftime("%Y-%m-%dT%H:%M:%SZ"),
        }
        with self.assertRaises(ValueError):
            lab_validate(bad, now=now)


class StratifiedHorvitzThompsonStatsTests(unittest.TestCase):
    def test_gpt_counterexample_n120_exact_match_and_judge_fail(self):
        res = compute_stratified_ht_audit(N_pass=105, N_fail=15, n_pass=15, n_fail=15, x_pass=13, x_fail=2)
        self.assertAlmostEqual(res["theta_hat"], 0.775, places=6)
        self.assertAlmostEqual(res["se_hat"], 0.073598, places=5)
        self.assertAlmostEqual(res["ci_exact_low"], 0.558333, places=5)
        self.assertAlmostEqual(res["ci_exact_high"], 0.866667, places=5)
        self.assertAlmostEqual(res["sensitivity"], 91 / 93, places=5)
        self.assertAlmostEqual(res["specificity"], 13 / 27, places=5)
        self.assertAlmostEqual(res["youden_j"], (91 / 93) + (13 / 27) - 1, places=5)
        self.assertAlmostEqual(res["youden_j_ci_low"], 0.215385, places=4)
        self.assertAlmostEqual(res["youden_j_ci_high"], (102 / 104) + (13 / 16) - 1, places=5)
        self.assertEqual(res["judge_gate_status"], "fail")

    def test_opus_counterexample_n160_exact_match_and_judge_fail(self):
        res = compute_stratified_ht_audit(N_pass=128, N_fail=32, n_pass=15, n_fail=15, x_pass=13, x_fail=3)
        self.assertAlmostEqual(res["theta_hat"], 0.733333, places=5)
        self.assertAlmostEqual(res["se_hat"], 0.070045, places=5)
        self.assertAlmostEqual(res["sensitivity"], 0.945455, places=5)
        self.assertAlmostEqual(res["specificity"], 0.600000, places=5)
        self.assertAlmostEqual(res["youden_j"], 0.545455, places=5)
        self.assertEqual(res["judge_gate_status"], "fail")

    def test_edge_cases_all_pass_census_and_discordant_pair_delta(self):
        # All 15/15 pass in PASS stratum, 0/10 in FAIL census stratum -> exact CI still non-degenerate on PASS!
        edge = compute_stratified_ht_audit(N_pass=90, N_fail=10, n_pass=15, n_fail=10, x_pass=15, x_fail=0)
        self.assertEqual(edge["theta_hat"], 0.9)
        self.assertEqual(edge["se_hat"], 0.0)
        self.assertLess(edge["ci_exact_low"], 0.9)
        self.assertEqual(edge["ci_exact_high"], 0.9)
        # Discordant pair delta over {PP, PF, FP, FF}
        delta = compute_discordant_pair_audit({
            "PP": {"N_g": 80, "diffs": [0, 0, 0]},
            "PF": {"N_g": 15, "diffs": [1, 1, 1, 1, 0, 1]},
            "FP": {"N_g": 5, "diffs": [-1, 0, 0, 0, 0]},
            "FF": {"N_g": 20, "diffs": [0, 0, 0]},
        })
        expected = (15 / 120) * (5 / 6) + (5 / 120) * (-1 / 5)
        self.assertAlmostEqual(delta["delta_hat"], expected, places=5)

    def test_tri_state_gate_blocks_n40_4w0l_bootstrap_mcnemar_contradiction(self):
        # 40 holdout pairs: 4 candidate wins, 0 losses -> bootstrap lo > 0, but exact McNemar p = 0.125!
        pairs = [(False, True)] * 4 + [(True, True)] * 36
        gate = evaluate_paired_release_gate(pairs)
        self.assertAlmostEqual(gate["mcnemar"]["p_value"], 0.125, places=5)
        self.assertFalse(gate["mcnemar"]["significant"])
        self.assertEqual(gate["verdict"], "insufficient_evidence")
        # 6 wins, 0 losses on 40 pairs -> exact McNemar p = 0.03125 AND bootstrap lo > 0 -> pass!
        pairs_6 = [(False, True)] * 6 + [(True, True)] * 34
        gate_6 = evaluate_paired_release_gate(pairs_6)
        self.assertTrue(gate_6["mcnemar"]["significant"])
        self.assertEqual(gate_6["verdict"], "pass")


class CassetteCanonicalizerAndPrefixTests(unittest.TestCase):
    def test_deterministic_canonicalizer_matches_city_alias_and_default_pagination(self):
        c = ToolCassette()
        c.record("place_search", {"city": "Beijing", "query": "roast duck"}, {"ok": True, "content": "Quanjude"})
        hit = c.lookup("place_search", {"city": "北京市", "query": "  roast   duck ", "page_size": 10, "limit": 5})
        self.assertIsNotNone(hit)
        self.assertEqual(hit["body"]["content"], "Quanjude")
        self.assertEqual(canonicalize_tool_args("place_search", {"city": "上海市", "q": "a"}), {"city": "shanghai", "q": "a"})

    def test_real_model_adapter_keeps_section1_system_prompt_immutable(self):
        captured = []

        def handler(req: httpx.Request) -> httpx.Response:
            import json
            captured.append(json.loads(req.content.decode("utf-8")))
            return httpx.Response(200, json={
                "choices": [{"message": {"role": "assistant", "content": "ok"}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 100, "completion_tokens": 10},
            })

        adapter = RealModelHttpAdapter(
            model="deepseek-flash",
            transport=httpx.MockTransport(handler),
            preserve_static_system_prefix=True,
        )
        adapter.set_candidate_slots({
            "intent_packs": "Cite official links.",
            "tool_descriptions": "Prefer exact city names.",
        })

        class FakeReq:
            system = "STATIC_SYSTEM_PROMPT"
            messages = ({"role": "user", "content": "[This turn — App]\nCity: Beijing"},)
            tools = ({"type": "function", "function": {"name": "weather", "description": "Get weather."}},)
            allow_tools = True
            effort = "low"

        adapter.complete(FakeReq())
        self.assertEqual(len(captured), 1)
        payload = captured[0]
        # §1 system prompt is strictly untouched (no [EVOLVED_SLOTS] prefix bust!).
        self.assertEqual(payload["messages"][0]["content"], "STATIC_SYSTEM_PROMPT")
        # tool_descriptions bound directly onto tool schema.
        self.assertIn("Prefer exact city names.", payload["tools"][0]["function"]["description"])
        # Dynamic slot guidance appended in Zone-4 user message.
        self.assertIn("[Dynamic slot guidance]", payload["messages"][-1]["content"])
        adapter.close()


if __name__ == "__main__":
    unittest.main()
