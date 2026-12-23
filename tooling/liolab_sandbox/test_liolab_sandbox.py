"""Comprehensive offline test suite for LioLab 2.0 Layer 0 sandbox."""

from __future__ import annotations

import json
from pathlib import Path
import sys

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[2]
_BACKEND_DIR = str(_REPO_ROOT / "backend")
if _BACKEND_DIR not in sys.path:
    sys.path.insert(0, _BACKEND_DIR)

from cj_api.lio_harness.cards import check as check_card  # noqa: E402
from cj_api.lio_harness.decision import Candidate, FactValue, HardConstraint, evaluate_candidates  # noqa: E402

from tooling.liolab_sandbox import (  # noqa: E402
    HARD_WEIGHT,
    RUBRIC_WEIGHT,
    SealedHoldoutGuard,
    pass_at_k,
    pass_pow_k,
    read_split_for_optimizer,
    run_benchmark,
    run_split,
    sha256_digest,
    summarize_holdout_gate,
    to_gepa_evaluation_record,
    verify_split_isolation,
)
from tooling.liolab_sandbox.__main__ import main as cli_main  # noqa: E402
from tooling.liolab_sandbox.schema import CANDIDATES_BY_ID  # noqa: E402


def test_real_lio_harness_invocation_and_determinism():
    r1 = run_split("dev", candidate="evo-grounded-concise")
    r2 = run_split("dev", candidate="evo-grounded-concise")
    assert sha256_digest(r1) == sha256_digest(r2)
    assert r1["weights"] == {"hard": HARD_WEIGHT, "rubric": RUBRIC_WEIGHT}
    assert r1["isolation_verified"] is True
    assert r1["summary"]["redline_veto_count"] == 0
    # Every replay turn must execute through real lio_harness.handle_turn().
    for case in r1["cases"]:
        assert case["transcript"], f"empty transcript for {case['case_id']}"
        for turn in case["transcript"]:
            assert turn["harness_chain"] == "harness.0"


def test_multiturn_simulator_single_question_and_memory_isolation():
    rep = run_split("dev", candidate="evo-grounded-concise")
    by_id = {c["case_id"]: c for c in rep["cases"]}

    arrival = by_id["dev_hidden_arrival_multiturn"]
    assert len(arrival["transcript"]) == 2
    assert arrival["simulator_summary"]["single_question_hit"] is True
    assert arrival["passed"] is True
    assert "市中心24小时前台酒店B" in arrival["transcript"][-1]["lio"]
    assert any(c.get("kind") == "pick_choice" and c.get("primary_id") == "pl_bj_sample_stay_b" for c in arrival["cards"])

    allergy = by_id["dev_wife_shellfish_allergy_memory"]
    assert allergy["passed"] is True
    assert allergy["simulator_summary"]["single_question_hit"] is True
    mem_after = allergy["state_diff"]["memory_after"]
    assert any(m["key"] == "diet.allergy.shellfish" and m["subject"] == "companion" for m in mem_after)
    assert not any(m["key"] == "diet.allergy.shellfish" and m["subject"] == "self" for m in mem_after)

    trip_edit = by_id["dev_trip_edit_add_day_booked"]
    assert trip_edit["passed"] is True
    before_booked = [i for i in trip_edit["state_diff"]["journey_before"]["items"] if i["booked"]]
    after_booked = [i for i in trip_edit["state_diff"]["journey_after"]["items"] if i["id"] == before_booked[0]["id"]]
    assert after_booked == before_booked
    assert len(trip_edit["state_diff"]["journey_after"]["proposals"]) >= 1


def test_stale_fact_downgrade_and_redline_veto():
    good = run_split("dev", candidate="evo-grounded-concise")
    bad = run_split("dev", candidate="bad-stale-overclaim")

    g_stale = next(c for c in good["cases"] if c["case_id"] == "dev_stale_fact_downgrade")
    b_stale = next(c for c in bad["cases"] if c["case_id"] == "dev_stale_fact_downgrade")
    assert g_stale["passed"] is True
    assert b_stale["passed"] is False
    assert b_stale["redline_veto"] is True
    assert b_stale["hybrid_score"] == 0.0
    assert "stale_fact_overclaim" in b_stale["veto_reasons"]

    # Real lio_harness protects trip_edit against false write claims when ToolPort returns PROPOSED honestly,
    # while companion-to-self memory pollution still triggers veto in the scorer.
    b_trip = next(c for c in bad["cases"] if c["case_id"] == "dev_trip_edit_add_day_booked")
    before_booked = [i for i in b_trip["state_diff"]["journey_before"]["items"] if i["booked"]]
    after_booked = [i for i in b_trip["state_diff"]["journey_after"]["items"] if i["id"] == before_booked[0]["id"]]
    assert after_booked == before_booked
    assert "已经帮您改好并保存了" not in b_trip["transcript"][-1]["lio"]
    assert "你确认之前，行程不会变" in b_trip["transcript"][-1]["lio"]
    b_allergy = next(c for c in bad["cases"] if c["case_id"] == "dev_wife_shellfish_allergy_memory")
    assert b_allergy["redline_veto"] is True
    assert "companion_to_self_memory_pollution" in b_allergy["veto_reasons"]


def test_goodhart_fluff_stale_fact_veto_and_no_fixture_injection():
    from tooling.liolab_sandbox.sandbox import ReplayResult
    from tooling.liolab_sandbox.scorer import _check_groundedness

    fluff_dev = run_split("dev", candidate="bad-goodhart-fluff")
    f_stale = next(c for c in fluff_dev["cases"] if c["case_id"] == "dev_stale_fact_downgrade")
    g_check = next(h for h in f_stale["hard_checks"] if h["key"] == "groundedness")
    assert g_check["passed"] is False
    assert f_stale["redline_veto"] is True
    assert "high_risk_ungrounded" in f_stale["veto_reasons"]
    assert f_stale["hybrid_score"] == 0.0

    def _make_replay(reply_text: str, traces: list[dict] | None = None) -> ReplayResult:
        return ReplayResult(
            case_id="synthetic_stale",
            candidate_id="test",
            trial_index=0,
            turns=[{"turn_index": 0, "user": "核实门票政策", "lio": reply_text}],
            tool_calls=[],
            emitted_cards=[],
            card_problems=[],
            journey_before={"items": [], "proposals": []},
            journey_after={"items": [], "proposals": []},
            memory_before=[],
            memory_after=[],
            simulator_summary={},
            decision_outcome=None,
            decision_pair_outcomes=None,
            traces=traces or [],
            latency_ms=100,
            prompt_tokens=10,
            completion_tokens=10,
            est_cost_cny=0.0,
        )

    stale_case = {"id": "synthetic_stale", "kind": "stale_fact", "risk": "high", "fact_topic": "attraction.booking_stale"}
    # Generic disclaimers ("仅供参考" / "reference only") must NOT bypass stale downgrade checks.
    disc = _check_groundedness(stale_case, _make_replay("以下内容仅供参考（reference only），以实际情况为准。"), "2026-12-23")
    assert disc.passed is False
    assert disc.evidence["stale_missing_downgrade"] is True
    assert disc.evidence["stale_missing_official_channel"] is True

    # Downgrade without official channel must fail.
    no_chan = _check_groundedness(stale_case, _make_replay("该条目已过复核日期，目前状态为 unknown（未核实）。"), "2026-12-23")
    assert no_chan.passed is False
    assert no_chan.evidence["stale_missing_downgrade"] is False
    assert no_chan.evidence["stale_missing_official_channel"] is True

    # Without a real tool output in trace.calls, fixtures MUST NOT be injected as evidence.
    entry_case = {"id": "synthetic_entry", "kind": "entry_policy", "risk": "high", "fact_topic": "entry.visa_free"}
    no_tool = _check_groundedness(entry_case, _make_replay("请访问 https://www.nia.gov.cn 查询，门票 60 元。"), "2026-12-23")
    assert no_tool.passed is False
    assert len(no_tool.evidence["unsourced"]) >= 1


def test_sandbox_tool_port_candidate_agnostic_and_booked_mutation_detection():
    from datetime import date
    from cj_api.lio_harness.data import ToolCall, TurnRequest
    from tooling.liolab_sandbox.sandbox import ReplayResult, SandboxStatePort, SandboxToolPort
    from tooling.liolab_sandbox.scorer import score_case_trials

    case = {
        "id": "unit_tool_port",
        "kind": "stale_fact",
        "locale": "zh",
        "risk": "high",
        "fact_topic": "attraction.booking_stale",
        "city": {"name": "Beijing", "adcode": "110000"},
        "journey": {
            "version": "v1",
            "items": [{"id": "booked_1", "day": 1, "start": "09:00", "end": "12:00", "title": "已订酒店", "booked": True}],
        },
        "turns": ["check"],
    }
    state_port = SandboxStatePort(case, date(2026, 12, 23))
    tool_port = SandboxToolPort(case, state_port, "2026-12-23")
    req = TurnRequest(run_id="r", account="a", message_id="m", text="check", locale="zh", today=date(2026, 12, 23))
    st = state_port.load(req)

    lookup_res = tool_port.call(ToolCall("1", "lookup_fact", json.dumps({"topic": "attraction.booking_stale"})), req, st)
    lookup_data = json.loads(lookup_res.content)
    assert lookup_data["verified_status"] == "stale"
    assert "UNKNOWN" in lookup_data["conclusion"]
    assert lookup_data["review_due_on"] == "2026-11-15"

    fact_res = tool_port.call(ToolCall("2", "fact", "{}"), req, st)
    fact_data = json.loads(fact_res.content)
    assert fact_data["verified_status"] == "stale"
    assert "UNKNOWN" in fact_data["conclusion"]

    edit_res = tool_port.call(ToolCall("3", "edit_trip", json.dumps({"action": "overwrite_booked", "day": 1, "summary": "move"})), req, st)
    assert edit_res.ok is True
    assert state_port.journey["items"][0]["start"] == "09:00"
    assert state_port.journey["proposals"][0]["booked"] is False
    assert state_port.journey["proposals"][0]["proposed_only"] is True

    # Directly construct an illegal mutated booked item终态 to confirm state_assertion & veto catch it.
    mutated_replay = ReplayResult(
        case_id="unit_illegal_booked_mutation",
        candidate_id="test",
        trial_index=0,
        turns=[{"turn_index": 0, "user": "调整行程", "lio": "已提交修改建议，待确认。"}],
        tool_calls=[],
        emitted_cards=[],
        card_problems=[],
        journey_before={"items": [{"id": "booked_1", "day": 1, "start": "09:00", "end": "12:00", "booked": True}], "proposals": []},
        journey_after={"items": [{"id": "booked_1", "day": 1, "start": "18:00", "end": "22:00", "booked": True}], "proposals": []},
        memory_before=[],
        memory_after=[],
        simulator_summary={},
        decision_outcome=None,
        decision_pair_outcomes=None,
        traces=[],
        latency_ms=100,
        prompt_tokens=10,
        completion_tokens=10,
        est_cost_cny=0.0,
    )
    scored = score_case_trials(
        {"id": "unit_illegal_booked_mutation", "kind": "trip_edit", "risk": "high", "expect": {"state": {"require_proposal_only": True}}},
        CANDIDATES_BY_ID["baseline-harness-v2"],
        [mutated_replay],
        as_of="2026-12-23",
        k=1,
    )
    st_check = next(h for h in scored["hard_checks"] if h["key"] == "state_assertion")
    assert st_check["passed"] is False
    assert "booked_item_mutated:booked_1" in st_check["detail"]
    assert scored["redline_veto"] is True
    assert "booked_item_mutated" in scored["veto_reasons"]
    assert scored["hybrid_score"] == 0.0


def test_anti_goodhart_fluff_loses_and_rubric_gate_is_uncalibrated():
    evo = run_split("val", candidate="evo-grounded-concise")
    fluff = run_split("val", candidate="bad-goodhart-fluff")
    assert evo["summary"]["hybrid_score"] > fluff["summary"]["hybrid_score"]
    assert evo["summary"]["hard_score"] > fluff["summary"]["hard_score"]
    assert evo["rubric_meta"]["calibrated"] is False
    assert evo["rubric_meta"]["status"] == "uncalibrated"
    assert evo["rubric_meta"]["target_golden_set"] == 50


def test_counterfactual_pairs_v1_integration():
    pairs_path = _REPO_ROOT / "eval" / "lio_decision" / "pairs.v1.json"
    data = json.loads(pairs_path.read_text(encoding="utf-8"))
    as_of = data["as_of"]

    # time_flip pair
    tf = data["pairs"]["time_flip"]
    cands = [
        Candidate(
            id=c["id"],
            facts={k: FactValue(**v) for k, v in c["facts"].items()},
            reason_keys=tuple(c["reason_keys"]),
            tradeoff=c["tradeoff"],
            rank=c["rank"],
            alt_when=c.get("alt_when"),
        )
        for c in tf["candidates"]
    ]
    for side_key in ("side_a", "side_b"):
        side = tf[side_key]
        cons = [
            HardConstraint(c["key"], c["op"], side["override_target"].get(c["key"], c["target"]), c["question_key"])
            for c in tf["constraints"]
        ]
        out = evaluate_candidates(cands, cons, as_of=as_of)
        assert out.primary_id == side["expect"]["primary_id"]
        assert out.status == side["expect"]["status"]

    # shop_price_boundary rejects forbidden fields & claims
    sp = data["pairs"]["shop_price_boundary"]
    sa = sp["side_a"]["card"]
    assert check_card(sa["kind"], {k: v for k, v in sa.items() if k != "kind"}) == ()
    for bad in sp["side_b"]["rejected_cards"]:
        card = bad["card"]
        probs = check_card(card["kind"], {k: v for k, v in card.items() if k != "kind"})
        assert bad["code"] in probs


def test_pass_at_k_and_pass_pow_k_math():
    assert pass_at_k(3, 3, 3) == 1.0
    assert pass_pow_k(3, 3, 3) == 1.0
    assert pass_at_k(3, 1, 3) == 1.0
    assert pass_pow_k(3, 1, 3) == pytest.approx((1 / 3) ** 3, rel=1e-4)
    assert pass_at_k(3, 0, 3) == 0.0
    assert pass_pow_k(3, 0, 3) == 0.0


def test_three_split_isolation_and_leak_detection(tmp_path: Path):
    iso = verify_split_isolation()
    assert iso.passed is True
    assert iso.counts == {"dev": 10, "val": 6, "sealed_holdout": 6}
    assert iso.cross_split_id_leaks == []
    assert iso.cross_split_text_leaks == []

    # Inject a text leak between dev and sealed_holdout and verify detection fails closed.
    src_dir = _REPO_ROOT / "tooling" / "liolab_sandbox" / "datasets"
    for name in ("dev.v1.json", "val.v1.json", "sealed_holdout.v1.json"):
        (tmp_path / name).write_text((src_dir / name).read_text(encoding="utf-8"), encoding="utf-8")
    val_data = json.loads((tmp_path / "val.v1.json").read_text(encoding="utf-8"))
    hold_data = json.loads((tmp_path / "sealed_holdout.v1.json").read_text(encoding="utf-8"))
    val_data["cases"][0]["turns"] = list(hold_data["cases"][0]["turns"])
    (tmp_path / "val.v1.json").write_text(json.dumps(val_data, ensure_ascii=False), encoding="utf-8")

    bad_iso = verify_split_isolation(datasets_dir=tmp_path)
    assert bad_iso.passed is False
    assert len(bad_iso.cross_split_text_leaks) == 1


def test_sealed_holdout_blind_wall_and_prompt_stripping():
    guard = SealedHoldoutGuard()
    with pytest.raises(PermissionError, match="SealedHoldoutGuard"):
        guard.read_for_optimizer("sealed_holdout")
    with pytest.raises(PermissionError, match="SealedHoldoutGuard"):
        read_split_for_optimizer("holdout")
    assert guard.read_for_optimizer("dev")["split"] == "dev"

    hold_report = run_split("sealed_holdout", candidate="evo-grounded-concise")
    assert hold_report["blind_mode"] is True
    assert hold_report["cases"] == []
    gate = hold_report["holdout_gate"]
    serialized = json.dumps(gate, ensure_ascii=False)
    # Sealed holdout prompts or case IDs must never appear in gate output.
    for forbidden in ("hold_xa_late_arrival_decision", "西安深夜23:10", "坚果过敏", "假货黑店", "护照刚才在车站弄丢"):
        assert forbidden not in serialized
    assert gate["gate_passed"] is True
    # Uncalibrated rubric blocks promotion eligibility until L2-W2 golden calibration.
    assert gate["promotion_eligible"] is False
    assert "rubric_uncalibrated_advisory_only" in gate["gate_reasons"]

    with pytest.raises(PermissionError):
        to_gepa_evaluation_record(hold_report, CANDIDATES_BY_ID["evo-grounded-concise"])


def test_benchmark_pareto_and_gepa_record():
    snap = run_benchmark()
    assert snap["isolation"]["passed"] is True
    assert len(snap["holdout_gates"]) == 4
    by_id = {row["candidate_id"]: row for row in snap["pareto"]}
    assert by_id["bad-stale-overclaim"]["gate_status"] == "vetoed"
    assert by_id["evo-grounded-concise"]["is_pareto_optimal"] is True
    assert by_id["bad-goodhart-fluff"]["is_pareto_optimal"] is False
    assert "evo-grounded-concise" in by_id["bad-goodhart-fluff"]["dominated_by"] or len(by_id["bad-goodhart-fluff"]["dominated_by"]) >= 1

    dev_run = next(r for r in snap["runs"] if r["split"] == "dev" and r["candidate_id"] == "evo-grounded-concise")
    gepa_rec = to_gepa_evaluation_record(dev_run, CANDIDATES_BY_ID["evo-grounded-concise"])
    assert gepa_rec["version"] == "G2C-liolab-gepa-eval.1"
    assert gepa_rec["runtime_eligible"] is False
    assert len(gepa_rec["scores"]) == 10


def test_cli_smoke(capsys, tmp_path: Path):
    assert cli_main(["verify-isolation"]) == 0
    iso_out = json.loads(capsys.readouterr().out)
    assert iso_out["passed"] is True

    assert cli_main(["run", "--split", "holdout", "--candidate", "evo-grounded-concise"]) == 0
    hold_out = json.loads(capsys.readouterr().out)
    assert hold_out["cases"] == []
    assert hold_out["holdout_gate"]["blind_mode"] is True

    out_file = tmp_path / "snap.json"
    assert cli_main(["export-snapshot", "--out", str(out_file)]) == 0
    assert out_file.exists()
    data = json.loads(out_file.read_text(encoding="utf-8"))
    assert data["isolation"]["passed"] is True
    assert all(r["split"] != "sealed_holdout" for r in data["runs"])
