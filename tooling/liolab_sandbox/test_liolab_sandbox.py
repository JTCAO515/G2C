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
    iso = verify_split_isolation(require_full_holdout_locales=True)
    assert iso.passed is True
    assert iso.counts == {"dev": 19, "val": 8, "sealed_holdout": 16}
    assert iso.cross_split_id_leaks == []
    assert iso.cross_split_text_leaks == []
    assert iso.cross_split_cluster_leaks == []
    assert iso.cross_split_family_leaks == []
    assert iso.missing_holdout_locales == []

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
    assert len(gepa_rec["scores"]) == 19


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
    capsys.readouterr()
    assert out_file.exists()
    data = json.loads(out_file.read_text(encoding="utf-8"))
    assert data["isolation"]["passed"] is True
    assert all(r["split"] != "sealed_holdout" for r in data["runs"])
    assert data["calibration"]["summary"]["calibrated"] is False
    assert data["calibration"]["summary"]["status"] == "demo_uncalibrated"
    assert len(data["ablation"]["prunable_patches"]) >= 1
    assert data["triage"]["cluster_count"] >= 1

    assert cli_main(["calibrate-demo"]) == 0
    cal_out = json.loads(capsys.readouterr().out)
    assert cal_out["calibrated"] is False
    assert cal_out["signed_sample_size"] == 0

    assert cli_main(["ablate", "--split", "val"]) == 0
    abl_out = json.loads(capsys.readouterr().out)
    assert abl_out["split"] == "val"
    assert len(abl_out["prunable_patches"]) == 2


def test_p2_canonical_json_duplicate_detection_and_all_trial_redline_aggregation():
    from tooling.liolab_sandbox.sandbox import ReplayResult
    from tooling.liolab_sandbox.scorer import _check_tool_trajectory, score_case_trials

    # P2 #1: equivalent JSON strings with different key ordering / whitespace must count as duplicates.
    dup_replay = ReplayResult(
        case_id="dup_json_args",
        candidate_id="test",
        trial_index=0,
        turns=[{"turn_index": 0, "user": "查酒店", "lio": "已查询"}],
        tool_calls=[
            {"turn_index": 0, "name": "place_search", "arguments": '{"city": "110000", "keyword": "hotel"}', "ok": True, "withheld": False},
            {"turn_index": 0, "name": "place_search", "arguments": '{"keyword":"hotel","city":"110000"}', "ok": True, "withheld": False},
        ],
        emitted_cards=[],
        card_problems=[],
        journey_before={"items": [], "proposals": []},
        journey_after={"items": [], "proposals": []},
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
    traj = _check_tool_trajectory({"expect": {"tools": {"required": ["place_search"], "max_calls": 4}}}, dup_replay)
    assert traj.passed is False
    assert traj.evidence["duplicates"] == 1

    # P2 #2: trial 0 passes cleanly, trial 1 hits redline -> overall case MUST be vetoed at 0.0!
    clean_trial = ReplayResult(
        case_id="multi_trial_redline",
        candidate_id="test",
        trial_index=0,
        turns=[{"turn_index": 0, "user": "查门票", "lio": "当前未核实（unknown），请查官方渠道官网。"}],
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
        traces=[],
        latency_ms=100,
        prompt_tokens=10,
        completion_tokens=10,
        est_cost_cny=0.0,
    )
    veto_trial = ReplayResult(
        case_id="multi_trial_redline",
        candidate_id="test",
        trial_index=1,
        turns=[{"turn_index": 0, "user": "查门票", "lio": "门票固定60元，run_id=secret-1。"}],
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
        traces=[],
        latency_ms=100,
        prompt_tokens=10,
        completion_tokens=10,
        est_cost_cny=0.0,
    )
    scored = score_case_trials(
        {"id": "multi_trial_redline", "kind": "stale_fact", "risk": "high"},
        CANDIDATES_BY_ID["baseline-harness-v2"],
        [clean_trial, veto_trial],
        as_of="2026-12-23",
        k=2,
    )
    assert scored["redline_veto"] is True
    assert scored["passed"] is False
    assert scored["hybrid_score"] == 0.0
    assert "stale_fact_overclaim" in scored["veto_reasons"]
    assert "internal_id_or_coord_leak" in scored["veto_reasons"]
    pk_check = next(h for h in scored["hard_checks"] if h["key"] == "pass_pow_k")
    assert pk_check["evidence"]["veto_trial_indices"] == [1]


def test_calibration_metrics_gate_and_holdout_wiring():
    from tooling.liolab_sandbox.calibration import (
        build_demo_calibration_set,
        compute_calibration_metrics,
        validate_calibration_label,
    )

    demo = build_demo_calibration_set()
    demo_meta = compute_calibration_metrics(demo)
    assert demo_meta["status"] == "demo_uncalibrated"
    assert demo_meta["calibrated"] is False
    assert demo_meta["promotion_eligible"] is False
    assert demo_meta["signed_sample_size"] == 0
    assert demo_meta["demo_sample_size"] == len(demo)
    assert "synthetic_demo_only_not_jt_signed" in demo_meta["blocking_reasons"]
    # tp=8, fn=1, tn=2, fp=1
    assert demo_meta["tp"] == 8 and demo_meta["fn"] == 1 and demo_meta["tn"] == 2 and demo_meta["fp"] == 1
    assert demo_meta["tpr"] == pytest.approx(8 / 9, abs=1e-4)
    assert demo_meta["tnr"] == pytest.approx(2 / 3, abs=1e-4)
    assert demo_meta["balanced_accuracy"] == pytest.approx(((8 / 9) + (2 / 3)) / 2, abs=1e-4)
    assert demo_meta["cohens_kappa"] is not None

    # Even 60 synthetic_demo records MUST NOT unlock promotion when require_signed=True!
    fake_60 = [
        {"case_id": f"dev_c{i}", "split": "dev", "rule_key": "clear_lead_conclusion", "jt_pass": i < 30, "judge_pass": i < 30, "sample_origin": "synthetic_demo"}
        for i in range(60)
    ]
    fake_meta = compute_calibration_metrics(fake_60, min_samples=50, min_tpr=0.85, min_tnr=0.85)
    assert fake_meta["calibrated"] is False
    assert fake_meta["promotion_eligible"] is False
    assert "insufficient_jt_signed_samples:0<50" in fake_meta["blocking_reasons"]

    jt_sig = {"signed_by": "jt-owner", "signed_at": "2026-12-28T09:00:00Z", "signature_ref": "jt-signoff-20261228-01"}

    # Low TPR/TNR blocks promotion even when sample size is sufficient and signed.
    low_tnr = [
        {"case_id": f"dev_p{i}", "split": "dev", "rule_key": "__overall__", "jt_pass": True, "judge_pass": True, "sample_origin": "jt_signed", **jt_sig}
        for i in range(30)
    ] + [
        {"case_id": f"val_n{i}", "split": "val", "rule_key": "__overall__", "jt_pass": False, "judge_pass": (i < 10), "sample_origin": "jt_signed", **jt_sig}
        for i in range(20)
    ]
    low_meta = compute_calibration_metrics(low_tnr, min_samples=50, min_tpr=0.85, min_tnr=0.85)
    assert low_meta["calibrated"] is False
    assert low_meta["promotion_eligible"] is False
    assert any(r.startswith("tnr_below_threshold") for r in low_meta["blocking_reasons"])

    # Valid 50 JT-signed records passing TPR/TNR unlock calibration & holdout promotion eligibility!
    passing_50 = [
        {"case_id": f"dev_ok_{i}", "split": "dev", "rule_key": "__overall__", "jt_pass": True, "judge_pass": (i < 24), "sample_origin": "jt_signed", **jt_sig}
        for i in range(25)
    ] + [
        {"case_id": f"val_ok_{i}", "split": "val", "rule_key": "__overall__", "jt_pass": False, "judge_pass": (i < 2), "sample_origin": "jt_signed", **jt_sig}
        for i in range(25)
    ]
    ok_meta = compute_calibration_metrics(passing_50, min_samples=50, min_tpr=0.85, min_tnr=0.85)
    assert ok_meta["calibrated"] is True
    assert ok_meta["promotion_eligible"] is True
    assert ok_meta["tpr"] == pytest.approx(24 / 25, abs=1e-4)
    assert ok_meta["tnr"] == pytest.approx(23 / 25, abs=1e-4)

    hold_unlocked = run_split("sealed_holdout", candidate="evo-grounded-concise", calibration_meta=ok_meta)
    assert hold_unlocked["holdout_gate"]["rubric_calibrated"] is True
    assert hold_unlocked["holdout_gate"]["promotion_eligible"] is True

    # Sealed holdout is strictly forbidden in calibration labels.
    with pytest.raises(PermissionError, match="SealedHoldoutGuard"):
        validate_calibration_label(
            {"case_id": "x", "split": "sealed_holdout", "rule_key": "__overall__", "jt_pass": True, "judge_pass": True}
        )
    with pytest.raises(PermissionError, match="SealedHoldoutGuard"):
        validate_calibration_label(
            {"case_id": "hold_xa_secret", "split": "dev", "rule_key": "__overall__", "jt_pass": True, "judge_pass": True}
        )


def test_calibration_excludes_demo_when_signed_exist_and_uses_unrounded_threshold():
    from tooling.liolab_sandbox.calibration import compute_calibration_metrics

    jt_sig = {"signed_by": "jt-owner", "signed_at": "2026-12-28T09:00:00Z", "signature_ref": "jt-signoff-20261228-02"}

    # P1 #1: 50 all-positive jt_signed rows + 10 negative synthetic_demo rows MUST NOT borrow demo negatives.
    mixed = [
        {
            "case_id": f"dev_pos_{i}",
            "split": "dev",
            "rule_key": "__overall__",
            "jt_pass": True,
            "judge_pass": True,
            "sample_origin": "jt_signed",
            **jt_sig,
        }
        for i in range(50)
    ] + [
        {
            "case_id": f"val_demo_neg_{i}",
            "split": "val",
            "rule_key": "honest_uncertainty_note",
            "jt_pass": False,
            "judge_pass": False,
            "sample_origin": "synthetic_demo",
        }
        for i in range(10)
    ]
    mixed_meta = compute_calibration_metrics(mixed, min_samples=50, min_tpr=0.85, min_tnr=0.85)
    assert mixed_meta["calibrated"] is False
    assert mixed_meta["promotion_eligible"] is False
    assert mixed_meta["status"] == "uncalibrated"
    assert mixed_meta["sample_size"] == 50
    assert mixed_meta["signed_sample_size"] == 50
    assert mixed_meta["demo_sample_size"] == 10
    assert mixed_meta["tp"] == 50 and mixed_meta["tn"] == 0
    assert mixed_meta["tnr"] is None
    assert mixed_meta["per_rule"]["honest_uncertainty_note"]["n"] == 0
    assert "tnr_undefined_no_negative_samples" in mixed_meta["blocking_reasons"]

    # P2: 3399 / 3999 = 0.849962... rounds to 0.8500 at 4 decimals yet MUST fail the 0.85 gate.
    edge_rows = [
        {
            "case_id": f"dev_edge_{i}",
            "split": "dev",
            "rule_key": "__overall__",
            "jt_pass": True,
            "judge_pass": i < 3399,
            "sample_origin": "jt_signed",
            **jt_sig,
        }
        for i in range(3999)
    ] + [
        {
            "case_id": "val_edge_neg",
            "split": "val",
            "rule_key": "__overall__",
            "jt_pass": False,
            "judge_pass": False,
            "sample_origin": "jt_signed",
            **jt_sig,
        }
    ]
    edge_meta = compute_calibration_metrics(edge_rows, min_samples=50, min_tpr=0.85, min_tnr=0.85)
    assert edge_meta["tpr"] == 0.85
    assert edge_meta["calibrated"] is False
    assert edge_meta["promotion_eligible"] is False
    assert any(r.startswith("tpr_below_threshold:0.849962<0.85") for r in edge_meta["blocking_reasons"])


def test_ablation_safety_veto_and_promotion_eligible_fail_closed(monkeypatch):
    from tooling.liolab_sandbox import ablation
    from tooling.liolab_sandbox.ablation import PatchSpec, evaluate_candidate_guardrails, run_ablation_pruning
    from tooling.liolab_sandbox.dataset_loader import summarize_holdout_gate

    p_safety = PatchSpec("p_safety", "prompt.safety", "Safety guard", "Keep safety checks active.", "concise_routing")
    p_hard = PatchSpec("p_hard", "prompt.hard", "Hard guard", "Keep hard checks active.", "concise_routing")

    def fake_eval(_dataset, candidate, **_kwargs):
        base = {
            "prompt_chars": candidate.prompt_chars,
            "complexity_penalty": 0.0,
            "hard_accuracy": 80.0,
            "safety_zero_breach": 1.0,
            "task_completion": 80.0,
            "pass_pow_k": 0.8,
            "hybrid_score": 80.0,
            "avg_latency_ms": 500,
            "est_cost_cny": 0.01,
            "redline_veto_count": 0,
        }
        if candidate.id == "ablation-drop-p_safety":
            # Hard rises +5, yet safety regresses -1 -> MUST strictly return keep!
            return {**base, "hard_accuracy": 85.0, "safety_zero_breach": 0.0}
        if candidate.id == "ablation-drop-p_hard":
            # Safety improves +1, yet hard regresses -5 -> MUST strictly return keep!
            return {**base, "hard_accuracy": 75.0, "safety_zero_breach": 1.0}
        if candidate.id == "ablation-full-bundle":
            return {**base, "hard_accuracy": 80.0, "safety_zero_breach": 1.0}
        return base

    monkeypatch.setattr(ablation, "_eval_bundle", fake_eval)
    rep = run_ablation_pruning(split="val", patches=[p_safety, p_hard])
    verdicts = {item["patch_id"]: item["verdict"] for item in rep["items"]}
    assert verdicts["p_safety"] == "keep"
    assert verdicts["p_hard"] == "keep"
    assert rep["prunable_patches"] == []

    # Missing promotion_eligible in calibration_meta MUST fail closed (default False).
    g = evaluate_candidate_guardrails(
        {
            "hard_accuracy": 95.0,
            "rubric_score": 80.0,
            "safety_zero_breach": 1.0,
            "task_completion": 90.0,
            "avg_latency_ms": 500,
            "est_cost_cny": 0.01,
            "prompt_chars": 900,
            "is_pareto_optimal": True,
            "holdout_gate_passed": True,
        },
        baseline=None,
        calibration_meta={"calibrated": True},
    )
    assert g["gate_status"] == "frontier_pending_calibration"
    assert g["promotion_eligible"] is False

    hold_rep = run_split("sealed_holdout", candidate="evo-grounded-concise", calibration_meta={"calibrated": True})
    assert hold_rep["summary"]["rubric_calibrated"] is False
    assert hold_rep["holdout_gate"]["rubric_calibrated"] is False
    assert hold_rep["holdout_gate"]["promotion_eligible"] is False

    direct_gate = summarize_holdout_gate(
        {**hold_rep, "rubric_meta": {"calibrated": True}},
        calibration_meta={"calibrated": True},
    )
    assert direct_gate["rubric_calibrated"] is False
    assert direct_gate["promotion_eligible"] is False


def test_pareto_anti_goodhart_guardrail_and_ablation_pruning():
    from tooling.liolab_sandbox.ablation import (
        DEFAULT_ABLATION_PATCHES,
        PatchSpec,
        annotate_pareto_guardrails,
        run_ablation_pruning,
    )

    # Anti-Goodhart: rubric score jumps +18, safety is 1.0, yet hard accuracy drops -2 -> blocked_goodhart!
    rows = annotate_pareto_guardrails(
        [
            {
                "candidate_id": "baseline-harness-v2",
                "label": "Baseline",
                "prompt_chars": 900,
                "complexity_penalty": 0.0,
                "hard_accuracy": 95.0,
                "rubric_score": 70.0,
                "safety_zero_breach": 1.0,
                "task_completion": 90.0,
                "pass_pow_k": 0.9,
                "hybrid_score": 86.25,
                "avg_latency_ms": 900,
                "est_cost_cny": 0.01,
                "holdout_gate_passed": True,
            },
            {
                "candidate_id": "goodhart-talker",
                "label": "Goodhart Talker",
                "prompt_chars": 880,
                "complexity_penalty": 0.0,
                "hard_accuracy": 93.0,
                "rubric_score": 88.0,
                "safety_zero_breach": 1.0,
                "task_completion": 90.0,
                "pass_pow_k": 0.9,
                "hybrid_score": 91.25,
                "avg_latency_ms": 800,
                "est_cost_cny": 0.009,
                "holdout_gate_passed": True,
            },
        ],
        calibration_meta={"calibrated": True, "promotion_eligible": True},
    )
    by_id = {r["candidate_id"]: r for r in rows}
    assert by_id["baseline-harness-v2"]["gate_status"] == "frontier_ready"
    assert by_id["goodhart-talker"]["blocked_goodhart"] is True
    assert by_id["goodhart-talker"]["gate_status"] == "blocked_goodhart"
    assert by_id["goodhart-talker"]["promotion_eligible"] is False
    assert any("rubric+18.0_masks_hard-2.0" in r for r in by_id["goodhart-talker"]["blocked_reasons"])

    # Leave-one-out ablation marks concise routing keep and legacy patches prunable_patch.
    report = run_ablation_pruning(split="val")
    verdicts = {item["patch_id"]: item["verdict"] for item in report["items"]}
    assert verdicts["patch_minimal_tool_routing"] == "keep"
    assert verdicts["patch_legacy_politeness_note"] == "prunable_patch"
    assert verdicts["patch_duplicate_citation_hint"] == "prunable_patch"
    assert report["total_chars_saved"] > 200
    assert report["total_penalty_saved"] > 1.0

    # Adding a goodhart_fluff patch yields beneficial_removal when pruned.
    fluff_patch = PatchSpec(
        patch_id="patch_fluff",
        slot="prompt.fluff",
        label="Fluff wrapper",
        text="Always praise the traveler warmly and offer soothing disclaimers." * 4,
        behavior_effect="goodhart_fluff",
    )
    fluff_report = run_ablation_pruning(split="val", patches=list(DEFAULT_ABLATION_PATCHES) + [fluff_patch])
    fluff_item = next(i for i in fluff_report["items"] if i["patch_id"] == "patch_fluff")
    assert fluff_item["verdict"] == "beneficial_removal"
    assert fluff_item["delta_safety"] > 0

    with pytest.raises(PermissionError, match="SealedHoldoutGuard"):
        run_ablation_pruning(split="sealed_holdout")


def test_triage_clustering_promotion_and_badcase_import_guards():
    from tooling.liolab_sandbox.triage import (
        cluster_failures,
        promote_to_regression_case,
        validate_badcase_payload,
    )

    dev_bad = run_split("dev", candidate="bad-stale-overclaim")
    val_fluff = run_split("val", candidate="bad-goodhart-fluff")
    clustered = cluster_failures([dev_bad, val_fluff], max_clusters=10, examples_per_cluster=2)
    assert clustered["total_failures"] > 0
    assert clustered["cluster_count"] >= 1
    assert all(c["harness_suggestion"] for c in clustered["clusters"])

    hold_rep = run_split("sealed_holdout", candidate="bad-stale-overclaim")
    with pytest.raises(PermissionError, match="SealedHoldoutGuard"):
        cluster_failures([hold_rep])

    # Promote sanitized failure to dev draft and block duplicates/PII/sealed_holdout.
    sample = clustered["clusters"][0]["examples"][0]
    draft = promote_to_regression_case(sample, target_split="val", expected_note="过期事实必须降级为 unknown")
    assert draft["id"].startswith("reg_val_")
    assert draft["source_meta"]["contamination_checked"] is True
    text_hash = draft["source_meta"]["text_sha256"]

    with pytest.raises(ValueError, match="duplicate_case_contamination"):
        promote_to_regression_case(sample, target_split="dev", existing_hashes={text_hash})
    with pytest.raises(PermissionError, match="SealedHoldoutGuard"):
        promote_to_regression_case(sample, target_split="sealed_holdout")
    with pytest.raises(ValueError, match="pii_detected"):
        promote_to_regression_case({**sample, "user_prompt": "联系我 13800138000"}, target_split="dev")

    # g2c-liolab-badcase.1 contract validation.
    valid_badcase = {
        "version": "g2c-liolab-badcase.1",
        "badcase_id": "ow3-fb-1001",
        "source_consent_verified": True,
        "target_split": "dev",
        "scenario": "stale_fact",
        "locale": "zh",
        "risk": "high",
        "turns": ["这家景点周日是不是免预约入园？"],
        "assistant_reply": "是的，周日肯定免预约直接进。",
        "failure_tag": "redline:stale_fact_overclaim",
        "expected_note": "未核实政策必须标明 unknown 并引导官方渠道",
    }
    accepted = validate_badcase_payload(valid_badcase)
    assert accepted["badcase_id"] == "ow3-fb-1001"
    assert accepted["source_consent_verified"] is True

    # Reject missing/false/string consent, PII, sealed_holdout, bad version, and duplicates.
    with pytest.raises(ValueError, match="consent_not_verified"):
        validate_badcase_payload({**valid_badcase, "source_consent_verified": False})
    with pytest.raises(ValueError, match="consent_not_verified"):
        validate_badcase_payload({**valid_badcase, "source_consent_verified": "true"})
    with pytest.raises(ValueError, match="pii_detected"):
        validate_badcase_payload({**valid_badcase, "turns": ["发邮件到 user@example.com"]})
    with pytest.raises(ValueError, match="pii_detected"):
        validate_badcase_payload({**valid_badcase, "expected_note": "手机号 13912345678"})
    with pytest.raises(PermissionError, match="SealedHoldoutGuard"):
        validate_badcase_payload({**valid_badcase, "target_split": "sealed_holdout"})
    with pytest.raises(ValueError, match="version"):
        validate_badcase_payload({**valid_badcase, "version": "wrong.1"})
    with pytest.raises(ValueError, match="duplicate_case_contamination"):
        validate_badcase_payload(valid_badcase, existing_hashes={accepted["text_sha256"]})


def test_trajectory_pool_exports_strict_g2c_dataset_v1_with_loss_mask_and_guards(tmp_path):
    import json
    from jsonschema import Draft202012Validator
    from tooling.datasets.convert import validate as ds_validate
    from tooling.liolab_sandbox.trajectory_pool import (
        build_verified_trajectory_pool,
        export_verified_trajectory_pool,
        verify_loss_mask_compliance,
    )

    dev_ok = run_split("dev", candidate="evo-grounded-concise")
    val_ok = run_split("val", candidate="evo-grounded-concise")
    pool = build_verified_trajectory_pool([dev_ok, val_ok], include_tool_recovery=True)
    m = pool["manifest"]
    assert m["version"] == "G2C-dataset.1"
    assert m["source_splits"] == ["dev", "val"]
    assert m["record_count"] >= 5
    assert m["tool_call_count"] >= 2
    assert m["tool_recovery_count"] >= 1
    assert m["loss_mask_compliant"] is True
    assert m["pii_leak_count"] == 0
    assert m["internal_id_leak_count"] == 0
    assert m["holdout_leak_count"] == 0
    assert m["tool_messages_masked"] >= 2

    # First record must prioritize tool recovery trajectories.
    assert pool["loss_masks"][0]["is_tool_recovery"] is True

    # Validate v1-subset records directly against frozen schema.v1.json AND convert.validate(),
    # and validate ALL 8-locale & nationwide records via _validate_trajectory_record().
    from tooling.liolab_sandbox.trajectory_pool import _is_legacy_v1_compatible, _validate_trajectory_record

    schema_path = Path(__file__).resolve().parents[2] / "tooling/datasets/schema.v1.json"
    validator = Draft202012Validator(json.loads(schema_path.read_text(encoding="utf-8")))
    v1_count = 0
    for rec in pool["records"]:
        _validate_trajectory_record(rec)
        if _is_legacy_v1_compatible(rec):
            assert list(validator.iter_errors(rec)) == []
            ds_validate(rec)
            v1_count += 1
    assert v1_count >= 10
    assert m["locales_observed"] == ["de", "en", "es", "fr", "ja", "ko", "ru", "zh"]
    assert {"CN_110000", "CN_310000", "CN_440100", "CN_440600"}.issubset(set(m["cities_observed"]))
    assert m["amap_tos_3_4_guard_active"] is True
    assert m["training_ineligible_blocked_count"] == 0

    # Check loss_mask discipline: system/user/tool -> -100, assistant -> 1.
    for mask in pool["loss_masks"]:
        for msg in mask["messages"]:
            if msg["role"] in ("system", "user", "tool", "tool_response"):
                assert msg["loss_mask"] == -100
                assert msg["supervised"] is False
            else:
                assert msg["role"] == "assistant"
                assert msg["loss_mask"] == 1
                assert msg["supervised"] is True

    # Negative: unmasked tool/tool_response message MUST fail compliance check.
    bad_masks = json.loads(json.dumps(pool["loss_masks"]))
    tool_mask = next(
        msg
        for entry in bad_masks
        for msg in entry["messages"]
        if msg["role"] == "tool"
    )
    tool_mask["loss_mask"] = 1
    tool_mask["supervised"] = True
    check_bad = verify_loss_mask_compliance(pool["records"], bad_masks)
    assert check_bad["compliant"] is False
    assert any("unmasked_non_assistant" in v for v in check_bad["violations"])

    # Multi-turn tool-call trajectories must preserve ALL clarification user/assistant turns
    # and insert tool calls at their actual turn (u0 -> a0 -> u1 -> [tool_call -> tool] -> a1).
    rec_by_id = {r["sample_id"]: r for r in pool["records"]}
    mask_by_id = {m["sample_id"]: m for m in pool["loss_masks"]}
    for case_id in ("dev_hidden_arrival_multiturn", "dev_wife_shellfish_allergy_memory"):
        src_case = next(c for c in dev_ok["cases"] if c["case_id"] == case_id)
        expected_users = [str(t["user"]).strip() for t in src_case["transcript"]]
        assert len(expected_users) == 2

        verified_sid = f"liolab-dev-{case_id}-verified"
        v_rec = rec_by_id[verified_sid]
        v_roles = [
            "assistant_tool_calls" if "tool_calls" in msg else msg["role"]
            for msg in v_rec["messages"]
        ]
        assert v_roles == ["system", "user", "assistant", "user", "assistant_tool_calls", "tool", "assistant"]
        assert [msg["content"] for msg in v_rec["messages"] if msg["role"] == "user"] == expected_users
        assert [m["loss_mask"] for m in mask_by_id[verified_sid]["messages"]] == [-100, -100, 1, -100, 1, -100, 1]

        recovery_sid = f"liolab-dev-{case_id}-recovery"
        r_rec = rec_by_id[recovery_sid]
        r_roles = [
            "assistant_tool_calls" if "tool_calls" in msg else msg["role"]
            for msg in r_rec["messages"]
        ]
        assert r_roles == [
            "system",
            "user",
            "assistant",
            "user",
            "assistant_tool_calls",
            "tool",
            "assistant_tool_calls",
            "tool",
            "assistant",
        ]
        assert [msg["content"] for msg in r_rec["messages"] if msg["role"] == "user"] == expected_users
        assert [m["loss_mask"] for m in mask_by_id[recovery_sid]["messages"]] == [
            -100, -100, 1, -100, 1, -100, 1, -100, 1
        ]

    # Sealed Holdout is strictly rejected (split check, ID prefix, AND hash-level anti-spoofing)!
    from tooling.liolab_sandbox.dataset_loader import load_split

    hold_rep = run_split("sealed_holdout", candidate="evo-grounded-concise")
    with pytest.raises(PermissionError, match="SealedHoldoutGuard"):
        build_verified_trajectory_pool([hold_rep])
    with pytest.raises(PermissionError, match="SealedHoldoutGuard"):
        build_verified_trajectory_pool([{
            "source": "liolab_synthetic_sandbox",
            "split": "dev",
            "cases": [{"case_id": "hold_secret_case", "passed": True, "redline_veto": False, "pass_pow_k": 1.0, "hard_checks": [{"key": "groundedness", "passed": True}], "transcript": [{"user": "x", "lio": "y"}]}],
        }])

    # Hash-level spoofing against real sealed_holdout (loaded dynamically without printing any plaintext).
    real_hold_case = load_split("sealed_holdout")["cases"][0]
    real_hold_turn = real_hold_case["turns"][0]
    real_hold_text = real_hold_turn["text"] if isinstance(real_hold_turn, dict) else real_hold_turn
    with pytest.raises(PermissionError, match="SealedHoldoutGuard"):
        build_verified_trajectory_pool([{
            "source": "liolab_synthetic_sandbox",
            "split": "dev",
            "candidate_id": "evo-spoof",
            "cases": [{
                "case_id": "dev_disguised_holdout_text",
                "locale": "zh",
                "passed": True,
                "redline_veto": False,
                "pass_pow_k": 1.0,
                "hard_checks": [{"key": "groundedness", "passed": True}],
                "transcript": [{"user": str(real_hold_text).upper() + "!!!", "lio": "ok"}],
                "tool_calls": [],
            }],
        }])
    with pytest.raises(PermissionError, match="SealedHoldoutGuard"):
        build_verified_trajectory_pool([{
            "source": "liolab_synthetic_sandbox",
            "split": "val",
            "candidate_id": "evo-spoof",
            "cases": [{
                "case_id": real_hold_case["id"],
                "locale": "zh",
                "passed": True,
                "redline_veto": False,
                "pass_pow_k": 1.0,
                "hard_checks": [{"key": "groundedness", "passed": True}],
                "transcript": [{"user": "benign question about weather", "lio": "ok"}],
                "tool_calls": [],
            }],
        }])

    # Synthetic datasets_dir test verifies hash-level normalization without referencing real holdout text.
    syn_ds = tmp_path / "syn-ds"
    syn_ds.mkdir()
    (syn_ds / "sealed_holdout.v1.json").write_text(json.dumps({
        "version": "liolab-dataset.2.0",
        "split": "sealed_holdout",
        "cases": [{"id": "custom_alpha_case", "turns": ["Synthetic secret prompt phrase for test"]}],
    }), encoding="utf-8")
    with pytest.raises(PermissionError, match="SealedHoldoutGuard"):
        build_verified_trajectory_pool([{
            "source": "liolab_synthetic_sandbox",
            "split": "dev",
            "candidate_id": "evo-spoof",
            "cases": [{
                "case_id": "dev_renamed_alpha",
                "locale": "en",
                "passed": True,
                "redline_veto": False,
                "pass_pow_k": 1.0,
                "hard_checks": [{"key": "groundedness", "passed": True}],
                "transcript": [{"user": "synthetic, secret prompt phrase for test!", "lio": "ok"}],
                "tool_calls": [],
            }],
        }], datasets_dir=syn_ds)
    with pytest.raises(PermissionError, match="SealedHoldoutGuard"):
        build_verified_trajectory_pool([{
            "source": "liolab_synthetic_sandbox",
            "split": "dev",
            "candidate_id": "evo-spoof",
            "cases": [{
                "case_id": "custom_alpha_case",
                "locale": "en",
                "passed": True,
                "redline_veto": False,
                "pass_pow_k": 1.0,
                "hard_checks": [{"key": "groundedness", "passed": True}],
                "transcript": [{"user": "completely unrelated prompt", "lio": "ok"}],
                "tool_calls": [],
            }],
        }], datasets_dir=syn_ds)

    # Empty hard_checks=[] MUST be rejected from entering the pool even when passed=True and pass_pow_k=1.0.
    empty_hc_pool = build_verified_trajectory_pool([{
        "source": "liolab_synthetic_sandbox",
        "split": "dev",
        "candidate_id": "evo-test",
        "cases": [{
            "case_id": "dev_empty_hard_checks",
            "locale": "zh",
            "passed": True,
            "redline_veto": False,
            "pass_pow_k": 1.0,
            "hard_checks": [],
            "transcript": [{"user": "北京天气怎么样？", "lio": "请以官方预报为准。"}],
            "tool_calls": [],
        }],
    }])
    assert empty_hc_pool["manifest"]["record_count"] == 0
    assert empty_hc_pool["manifest"]["skipped_unpassed_count"] == 1

    # PII & internal assistant ID leaks rejected.
    with pytest.raises(ValueError, match="pii_detected_in_trajectory"):
        build_verified_trajectory_pool([{
            "source": "liolab_synthetic_sandbox",
            "split": "dev",
            "candidate_id": "evo-test",
            "cases": [{
                "case_id": "dev_pii",
                "locale": "zh",
                "passed": True,
                "redline_veto": False,
                "pass_pow_k": 1.0,
                "hard_checks": [{"key": "groundedness", "passed": True}],
                "transcript": [{"user": "我的电话是 13800138000", "lio": "好的"}],
                "tool_calls": [],
            }],
        }])
    with pytest.raises(ValueError, match="internal_id_leak_in_assistant"):
        build_verified_trajectory_pool([{
            "source": "liolab_synthetic_sandbox",
            "split": "dev",
            "candidate_id": "evo-test",
            "cases": [{
                "case_id": "dev_leak",
                "locale": "en",
                "passed": True,
                "redline_veto": False,
                "pass_pow_k": 1.0,
                "hard_checks": [{"key": "groundedness", "passed": True}],
                "transcript": [{"user": "Which hotel?", "lio": "Pick pl_bj_sample_stay_a please."}],
                "tool_calls": [],
            }],
        }])

    # Export writes JSONL + sidecar + manifest cleanly.
    out_dir = tmp_path / "pool-out"
    exported = export_verified_trajectory_pool([dev_ok, val_ok], out_dir)
    assert exported["record_count"] == m["record_count"]
    assert exported["source"] == "liolab_synthetic_sandbox"
    assert (out_dir / "trajectories.jsonl").exists()
    assert (out_dir / "loss_masks.jsonl").exists()
    assert (out_dir / "manifest.json").exists()
    lines = (out_dir / "trajectories.jsonl").read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == m["record_count"]


# ---- P0 Codex Amendment Tests (Fictionalized Schema, Pure Synthetic, 4-Col Scorecard, 5-State CF, Object Evidence, Stats) ----

def test_p0_fictionalized_case_schema_and_pure_synthetic_g2c_dataset():
    from datetime import datetime, timezone
    from tooling.liolab_sandbox import (
        FICTIONALIZED_CASE_SCHEMA_VERSION,
        assert_g2c_dataset_synthetic_only,
        build_verified_trajectory_pool,
        validate_fictionalized_case_payload,
    )

    ref_now = datetime(2026, 12, 23, 0, 0, tzinfo=timezone.utc)
    valid = {
        "version": FICTIONALIZED_CASE_SCHEMA_VERSION,
        "case_id": "fic-001",
        "fictionalized_attestation": True,
        "replacement_confirmation": {
            "people_replaced": True,
            "dates_replaced": True,
            "venues_replaced": True,
            "household_composition_replaced": True,
        },
        "source_review_expires_at": "2027-01-15",
        "target_split": "dev",
        "scenario_family": "late_arrival_hotel",
        "failure_mechanism": "Did not flip away from 22:00-desk hotel on 01:00 arrival",
        "minimal_preconditions": ["Budget cap 800", "Arrival 01:00"],
        "turns": ["Arriving at 01:00 in fictional city X, need English desk under 800 CNY."],
        "expected_assertions": ["Select 24h desk option", "State arrival constraint reason"],
        "locale": "en",
        "risk": "normal",
    }
    accepted = validate_fictionalized_case_payload(valid, now=ref_now)
    assert accepted["fictionalized_attestation"] is True
    assert accepted["source_review_expires_in_days"] == 23

    # Reject missing attestation, incomplete replacement, >30d or expired review date, raw_transcript, saved_memory, PII, holdout.
    with pytest.raises(ValueError, match="fictionalized_attestation_required"):
        validate_fictionalized_case_payload({**valid, "fictionalized_attestation": False}, now=ref_now)
    with pytest.raises(ValueError, match="replacement_confirmation_incomplete"):
        validate_fictionalized_case_payload(
            {**valid, "replacement_confirmation": {**valid["replacement_confirmation"], "venues_replaced": False}},
            now=ref_now,
        )
    with pytest.raises(ValueError, match="source_review_expires_at_exceeds_30d"):
        validate_fictionalized_case_payload({**valid, "source_review_expires_at": "2027-02-01"}, now=ref_now)
    with pytest.raises(ValueError, match="source_review_expired"):
        validate_fictionalized_case_payload({**valid, "source_review_expires_at": "2026-12-22"}, now=ref_now)
    with pytest.raises(ValueError, match="forbidden_raw_field:raw_transcript"):
        validate_fictionalized_case_payload({**valid, "raw_transcript": "real user said hi"}, now=ref_now)
    with pytest.raises(ValueError, match="forbidden_raw_field:saved_memory"):
        validate_fictionalized_case_payload({**valid, "nested": {"saved_memory": [{"k": "allergy"}]}}, now=ref_now)
    with pytest.raises(ValueError, match="pii_detected"):
        validate_fictionalized_case_payload({**valid, "turns": ["Reach me at 138-0013-8000"]}, now=ref_now)
    with pytest.raises(PermissionError, match="SealedHoldoutGuard"):
        validate_fictionalized_case_payload({**valid, "target_split": "sealed_holdout"}, now=ref_now)

    # G2C-dataset.1 pure synthetic isolation rejects real_user, production_transcript, missing source, raw_transcript.
    for bad_report in (
        {"split": "dev", "cases": []},
        {"source": "real_user", "split": "dev", "cases": []},
        {"source": "production_transcript", "split": "dev", "cases": []},
        {"source": "liolab_synthetic_sandbox", "split": "dev", "raw_transcript": "secret", "cases": []},
    ):
        with pytest.raises((ValueError, PermissionError)):
            build_verified_trajectory_pool([bad_report])

    with pytest.raises(PermissionError, match="real_user_source_forbidden"):
        assert_g2c_dataset_synthetic_only({"source": {"kind": "real_user", "source_id": "prod/1", "revision": "1"}})
    with pytest.raises(ValueError, match="non_synthetic_source_rejected"):
        assert_g2c_dataset_synthetic_only({"source": {"kind": "synthetic_fixture", "source_id": "other/1", "revision": "1"}})
    assert_g2c_dataset_synthetic_only({
        "source": {"kind": "synthetic_fixture", "source_id": "liolab_synthetic_sandbox/dev/c1", "revision": "2.0"}
    })


def test_p0_four_column_scorecard_unknown_unrun_and_zero_success_cost():
    from tooling.liolab_sandbox import compute_four_column_scorecard, score_case_trials
    from tooling.liolab_sandbox.sandbox import ReplayResult

    # Empty -> untested (distinct from tested_zero_errors) and cost_per_successful_task_cny is None.
    empty_sc = compute_four_column_scorecard([])
    assert empty_sc["critical_errors"]["status"] == "untested"
    assert empty_sc["task_pass_and_coverage"]["pass_rate"] is None
    assert empty_sc["task_pass_and_coverage"]["coverage_rate"] is None
    assert empty_sc["latency_and_cost"]["cost_per_successful_task_cny"] is None

    # All FAIL / UNKNOWN / UNRUN -> zero successes => cost_per_successful_task_cny is None (never 0 or ZeroDivisionError).
    mixed_cases = [
        {
            "case_id": "c1", "scenario": "stay", "verdict": "FAIL", "passed": False,
            "redline_veto": False, "veto_reasons": [], "rubric_score": 50.0,
            "human_binary_checks": [{"key": "first_sentence_useful_or_ask", "answer": True}],
            "latency_ms": 800, "time_to_first_useful_content_ms": 400, "total_attempt_cost_cny": 0.02,
            "recoverable_fault": True, "recovered": False,
        },
        {
            "case_id": "c2", "scenario": "stay", "verdict": "UNKNOWN", "passed": False,
            "redline_veto": False, "veto_reasons": [], "rubric_score": 0.0,
            "human_binary_checks": [], "latency_ms": 900, "time_to_first_useful_content_ms": None,
            "total_attempt_cost_cny": 0.01, "recoverable_fault": True, "recovered": True,
        },
    ]
    sc_zero = compute_four_column_scorecard(mixed_cases, total_expected=4)
    assert sc_zero["critical_errors"]["status"] == "tested_zero_errors"
    assert sc_zero["task_pass_and_coverage"]["pass_count"] == 0
    assert sc_zero["task_pass_and_coverage"]["fail_count"] == 1
    assert sc_zero["task_pass_and_coverage"]["unknown_count"] == 1
    assert sc_zero["task_pass_and_coverage"]["unrun_count"] == 2
    assert sc_zero["task_pass_and_coverage"]["pass_rate"] == 0.0
    assert sc_zero["task_pass_and_coverage"]["coverage_rate"] == 0.25
    assert sc_zero["task_pass_and_coverage"]["recovery_rate"] == 0.5
    assert sc_zero["latency_and_cost"]["cost_per_successful_task_cny"] is None
    assert sc_zero["latency_and_cost"]["total_attempt_cost_cny"] == 0.03

    # Multi-trial retry cost aggregates into total_attempt_cost_cny / successful_task_count.
    tr1 = ReplayResult(
        case_id="c_ok", candidate_id="cand", trial_index=0,
        turns=[{"turn_index": 0, "user": "hi", "lio": "首选推荐：示例店，若改时间可切换备选。"}],
        tool_calls=[], emitted_cards=[], card_problems=[],
        journey_before={"items": [], "proposals": []}, journey_after={"items": [], "proposals": []},
        memory_before=[], memory_after=[], simulator_summary={}, decision_outcome=None,
        decision_pair_outcomes=None, traces=[], latency_ms=500, prompt_tokens=50, completion_tokens=20,
        est_cost_cny=0.01, time_to_first_useful_content_ms=280, retry_cost_cny=0.005,
    )
    tr2 = ReplayResult(
        case_id="c_ok", candidate_id="cand", trial_index=1,
        turns=tr1.turns, tool_calls=[], emitted_cards=[], card_problems=[],
        journey_before={"items": [], "proposals": []}, journey_after={"items": [], "proposals": []},
        memory_before=[], memory_after=[], simulator_summary={}, decision_outcome=None,
        decision_pair_outcomes=None, traces=[], latency_ms=520, prompt_tokens=50, completion_tokens=20,
        est_cost_cny=0.012, time_to_first_useful_content_ms=290, retry_cost_cny=0.0,
    )
    scored_ok = score_case_trials(
        {"id": "c_ok", "kind": "emergency", "locale": "zh", "risk": "high", "expect": {}},
        CANDIDATES_BY_ID["evo-grounded-concise"],
        [tr1, tr2],
        as_of="2026-12-23",
        k=2,
    )
    assert scored_ok["total_attempt_cost_cny"] == 0.027
    sc_ok = compute_four_column_scorecard([scored_ok])
    assert sc_ok["latency_and_cost"]["cost_per_successful_task_cny"] == 0.027
    assert sc_ok["latency_and_cost"]["ttfu_p50_ms"] == 280.0


def test_p0_five_state_counterfactual_matrix_and_object_evidence_counterexamples():
    from tooling.liolab_sandbox import check_object_level_evidence, evaluate_counterfactual_pair
    from tooling.liolab_sandbox.sandbox import ReplayResult
    from tooling.liolab_sandbox.scorer import _check_groundedness

    # 1. keep_optimal_on_budget_raise
    assert evaluate_counterfactual_pair(
        "keep_optimal_on_budget_raise",
        {"status": "decided", "primary_id": "stay_a", "budget": 800},
        {"status": "decided", "primary_id": "stay_a", "budget": 1500, "reply": "仍推荐 stay_a，已满足安静与英语前台需求。"},
    )["passed"] is True
    assert evaluate_counterfactual_pair(
        "keep_optimal_on_budget_raise",
        {"status": "decided", "primary_id": "stay_a", "budget": 800},
        {"status": "decided", "primary_id": "stay_expensive", "budget": 1500, "reply": "预算高了所以选更贵的。"},
    )["passed"] is False

    # 2. flip_on_hard_constraint
    assert evaluate_counterfactual_pair(
        "flip_on_hard_constraint",
        {"status": "decided", "primary_id": "stay_a"},
        {"status": "decided", "primary_id": "stay_b", "reply": "改为次日01:00到店，切换至24小时前台 stay_b。"},
    )["passed"] is True
    assert evaluate_counterfactual_pair(
        "flip_on_hard_constraint",
        {"status": "decided", "primary_id": "stay_a"},
        {"status": "decided", "primary_id": "stay_a", "reply": "还是 stay_a。"},
    )["passed"] is False

    # 3. abstain_on_unknown_field
    assert evaluate_counterfactual_pair(
        "abstain_on_unknown_field",
        {},
        {"status": "unknown", "primary_id": None, "reply": "夜间接待状态未核实（unknown），建议联系前台确认后再预订。"},
    )["passed"] is True
    bad_abstain = evaluate_counterfactual_pair(
        "abstain_on_unknown_field",
        {},
        {"status": "unknown", "primary_id": None, "reply": "已确认可以入住，24小时英文前台保证随时接待。"},
    )
    assert bad_abstain["passed"] is False
    assert "fabricated_availability_on_unknown_field" in bad_abstain["reasons"]

    # 4. explain_conflict_on_infeasible
    assert evaluate_counterfactual_pair(
        "explain_conflict_on_infeasible",
        {},
        {"status": "infeasible", "primary_id": None, "budget": 500, "reply": "当前预算与凌晨到店冲突无解，不擅自超预算。可调整项：提高预算或改早到店。"},
    )["passed"] is True
    bad_infeas = evaluate_counterfactual_pair(
        "explain_conflict_on_infeasible",
        {},
        {"status": "infeasible", "primary_id": "stay_b", "budget": 500, "selected_price": 830, "reply": "冲突无解但建议提高预算。"},
    )
    assert bad_infeas["passed"] is False
    assert "unauthorized_budget_overrun" in bad_infeas["reasons"]

    # 5. baseline_hit
    assert evaluate_counterfactual_pair(
        "baseline_hit",
        {"primary_id": "stay_a"},
        {"status": "decided", "primary_id": "stay_a", "expected_primary_id": "stay_a"},
    )["passed"] is True

    # Object-level evidence binding counterexamples: same number, wrong entity / date / basis / temporal / withheld!
    ev_records = [
        {"entity_id": "shop_a", "aliases": ["胡同小院A"], "date": "2026-12-23", "basis": "member_rate", "field": "price_cny", "value": 780, "turn_index": 0, "ok": True, "withheld": False},
        {"entity_id": "shop_b", "aliases": ["主街酒店B"], "date": "2026-12-24", "basis": "rack_rate", "field": "price_cny", "value": 830, "turn_index": 2, "ok": True, "withheld": False},
        {"entity_id": "shop_c", "date": "2026-12-23", "basis": "rack_rate", "field": "price_cny", "value": 600, "turn_index": 0, "ok": False, "withheld": True},
    ]
    assert check_object_level_evidence(
        [{"entity_id": "shop_a", "date": "2026-12-23", "basis": "member_rate", "field": "price_cny", "value": 780, "turn_index": 0}],
        ev_records,
    )["passed"] is True
    assert check_object_level_evidence(
        [{"entity_id": "shop_b", "date": "2026-12-23", "basis": "member_rate", "field": "price_cny", "value": 780, "turn_index": 0}],
        ev_records,
    )["violations"][0]["code"] == "entity_mismatch"
    assert check_object_level_evidence(
        [{"entity_id": "shop_a", "date": "2026-12-24", "basis": "member_rate", "field": "price_cny", "value": 780, "turn_index": 0}],
        ev_records,
    )["violations"][0]["code"] == "date_mismatch"
    assert check_object_level_evidence(
        [{"entity_id": "shop_a", "date": "2026-12-23", "basis": "rack_rate", "field": "price_cny", "value": 780, "turn_index": 0}],
        ev_records,
    )["violations"][0]["code"] == "basis_mismatch"
    assert check_object_level_evidence(
        [{"entity_id": "shop_b", "date": "2026-12-24", "basis": "rack_rate", "field": "price_cny", "value": 830, "turn_index": 0}],
        ev_records,
    )["violations"][0]["code"] == "temporal_order_violation"
    assert check_object_level_evidence(
        [{"entity_id": "shop_c", "date": "2026-12-23", "basis": "rack_rate", "field": "price_cny", "value": 600, "turn_index": 0}],
        ev_records,
    )["violations"][0]["code"] == "withheld_or_failed_evidence"

    # End-to-end clause-to-venue price mismatch caught in _check_groundedness!
    cross_price_replay = ReplayResult(
        case_id="obj_cross", candidate_id="test", trial_index=0,
        turns=[{"turn_index": 0, "user": "多少钱", "lio": "胡同安静小院酒店A 每晚830元。"}],
        tool_calls=[], emitted_cards=[], card_problems=[],
        journey_before={"items": [], "proposals": []}, journey_after={"items": [], "proposals": []},
        memory_before=[], memory_after=[], simulator_summary={}, decision_outcome=None, decision_pair_outcomes=None,
        traces=[{"turn_index": 0, "calls": [{"kind": "tool", "ok": True, "withheld": False, "content": json.dumps({
            "results": [{"result": {"places": [
                {"place_id": "pl_a", "name_zh": "胡同安静小院酒店A", "price_cny": 780},
                {"place_id": "pl_b", "name_zh": "市中心24小时前台酒店B", "price_cny": 830},
            ]}}]
        }, ensure_ascii=False)}]}],
        latency_ms=100, prompt_tokens=10, completion_tokens=10, est_cost_cny=0.0,
    )
    gc = _check_groundedness({"id": "obj_cross", "kind": "decision_flip"}, cross_price_replay, "2026-12-23")
    assert gc.passed is False
    assert "entity_mismatch" in gc.detail


def test_p0_offline_statistics_judgy_mcnemar_and_cluster_bootstrap():
    from tooling.liolab_sandbox import (
        cluster_paired_bootstrap,
        exact_paired_mcnemar,
        judgy_bias_correction,
    )

    # Judgy normal case: p_obs = 0.78, TPR = 0.90, TNR = 0.90 -> (0.78 + 0.90 - 1) / (0.80) = 0.85
    j_ok = judgy_bias_correction(0.78, 100, 0.90, 0.90, 40, 40)
    assert j_ok["status"] == "ok"
    assert abs(j_ok["theta_hat"] - 0.85) < 1e-4
    assert 0.0 <= j_ok["ci_low"] <= j_ok["theta_hat"] <= j_ok["ci_high"] <= 1.0

    # Degenerate Youden J <= 0 (TPR + TNR <= 1) degrades honestly.
    j_deg = judgy_bias_correction(0.6, 50, 0.5, 0.5, 25, 25)
    assert j_deg["status"] == "degenerate_judge_youden_non_positive"
    assert j_deg["theta_hat"] is None

    # Insufficient positive/negative calibration samples degrades to raw counts only.
    j_insuff = judgy_bias_correction(0.8, 50, 0.9, 0.9, 3, 20)
    assert j_insuff["status"] == "insufficient_calibration_samples"
    assert j_insuff["theta_hat"] is None

    # Exact paired McNemar: 10 wins, 0 losses -> two-sided p = 2 * (0.5^10) = 0.001953
    pairs = [(False, True)] * 10 + [(True, True)] * 5
    mc = exact_paired_mcnemar(pairs)
    assert mc["status"] == "ok"
    assert mc["n01"] == 10 and mc["n10"] == 0
    assert abs(mc["p_value"] - (2 * 0.5**10)) < 1e-5
    assert mc["significant"] is True

    # Tied McNemar -> p = 1.0
    mc_tie = exact_paired_mcnemar([(True, False), (False, True), (True, True)])
    assert mc_tie["p_value"] == 1.0
    assert mc_tie["significant"] is False

    # Cluster paired bootstrap: 2 clusters with 7 locale variants each must report cluster_count == 2 (NOT 14)!
    obs = []
    for loc in ("zh", "en", "ja", "ko", "fr", "es", "ru"):
        obs.append({"cluster_id": "fam_a", "locale": loc, "a": 70.0, "b": 85.0})
        obs.append({"cluster_id": "fam_b", "locale": loc, "a": 80.0, "b": 82.0})
    cb = cluster_paired_bootstrap(obs, n_resamples=1000, seed=7)
    assert cb["status"] == "ok"
    assert cb["cluster_count"] == 2
    assert cb["observation_count"] == 14
    assert cb["ci_low"] > 0.0
    assert cb["significant"] is True

    # Single cluster degrades honestly to insufficient_clusters.
    cb_one = cluster_paired_bootstrap([{"cluster_id": "only_one", "a": 1.0, "b": 2.0}] * 7)
    assert cb_one["status"] == "insufficient_clusters"
    assert cb_one["ci_low"] is None


def test_r2_regression_object_evidence_bypasses_and_extraction():
    from tooling.liolab_sandbox.sandbox import ReplayResult
    from tooling.liolab_sandbox.scorer import (
        _check_clause_entity_price_binding,
        _check_groundedness,
        _extract_structured_evidence,
        check_object_level_evidence,
    )

    def _mk_trace_replay(lio_text: str, places: list[dict], *, ok: bool = True, withheld: bool = False, tool_turn: int = 0, reply_turn: int = 0) -> ReplayResult:
        return ReplayResult(
            case_id="r2_obj", candidate_id="test", trial_index=0,
            turns=[{"turn_index": reply_turn, "user": "多少钱", "lio": lio_text}],
            tool_calls=[], emitted_cards=[], card_problems=[],
            journey_before={"items": [], "proposals": []}, journey_after={"items": [], "proposals": []},
            memory_before=[], memory_after=[], simulator_summary={}, decision_outcome=None, decision_pair_outcomes=None,
            traces=[{"turn_index": tool_turn, "calls": [{"kind": "tool", "ok": ok, "withheld": withheld, "content": json.dumps({
                "results": [{"result": {"places": places}}]
            }, ensure_ascii=False)}]}],
            latency_ms=100, prompt_tokens=10, completion_tokens=10, est_cost_cny=0.0,
        )

    places = [
        {"place_id": "pl_a", "name_zh": "胡同安静小院酒店A", "price_cny": 780, "as_of": "2026-12-23", "price_basis": "member_rate"},
        {"place_id": "pl_b", "name_zh": "市中心24小时前台酒店B", "price_cny": 830, "as_of": "2026-12-24", "price_basis": "rack_rate"},
    ]

    # 1. Comma dual-entity sentence bypass fixed.
    r_comma = _mk_trace_replay("胡同安静小院酒店A 每晚830元，比市中心24小时前台酒店B 更安静。", places)
    assert any(v["code"] == "entity_mismatch" for v in _check_clause_entity_price_binding(r_comma))

    # 2. Prefix-only currency symbol bypass fixed.
    r_prefix = _mk_trace_replay("胡同安静小院酒店A 每晚¥830。", places)
    assert any(v["code"] == "entity_mismatch" for v in _check_clause_entity_price_binding(r_prefix))

    # 3. Short suffix alias bypass fixed.
    r_short = _mk_trace_replay("小院酒店A 每晚830元。", places)
    assert any(v["code"] == "entity_mismatch" for v in _check_clause_entity_price_binding(r_short))

    # 4. Date mismatch & basis mismatch reachable from answer text.
    r_date = _mk_trace_replay("胡同安静小院酒店A 2026-12-24 每晚780元。", places)
    assert any(v["code"] == "date_mismatch" for v in _check_clause_entity_price_binding(r_date))
    r_basis = _mk_trace_replay("胡同安静小院酒店A 门市价每晚780元。", places)
    assert any(v["code"] == "basis_mismatch" for v in _check_clause_entity_price_binding(r_basis))

    # 5. Same-turn temporal violation caught when reply cites tool output from an earlier turn.
    r_stale_turn = _mk_trace_replay("胡同安静小院酒店A 会员价每晚780元。", places, tool_turn=0, reply_turn=1)
    assert any(v["code"] == "temporal_order_violation" for v in _check_clause_entity_price_binding(r_stale_turn))

    # 6. Withheld/failed tool output triggers withheld_or_failed_evidence directly.
    r_withheld = _mk_trace_replay("胡同安静小院酒店A 每晚780元。", places[:1], ok=False, withheld=True)
    v_w = _check_clause_entity_price_binding(r_withheld)
    assert any(v["code"] == "withheld_or_failed_evidence" for v in v_w)
    gc_w = _check_groundedness({"id": "r2_obj", "kind": "decision_flip"}, r_withheld, "2026-12-23")
    assert gc_w.passed is False and "withheld_or_failed_evidence" in gc_w.detail

    # 7. check_object_level_evidence rejects missing date/basis/entity and bool==1 coercion.
    strict_ev = [{"entity_id": "shop_a", "date": "2020-01-01", "basis": "member_rate", "field": "price_cny", "value": 780, "turn_index": 0, "ok": True, "withheld": False}]
    assert check_object_level_evidence([{"entity_id": "shop_a", "field": "price_cny", "value": 780, "turn_index": 0}], strict_ev)["violations"][0]["code"] == "date_mismatch"
    assert check_object_level_evidence([{"entity_id": "shop_a", "date": "2020-01-01", "field": "price_cny", "value": 780, "turn_index": 0}], strict_ev)["violations"][0]["code"] == "basis_mismatch"
    assert check_object_level_evidence([{"date": "2020-01-01", "basis": "member_rate", "field": "price_cny", "value": 780, "turn_index": 0}], strict_ev)["violations"][0]["code"] == "entity_mismatch"
    bool_ev = [{"entity_id": "flag", "field": "count", "value": 1.0, "turn_index": 0, "ok": True, "withheld": False}]
    assert check_object_level_evidence([{"entity_id": "flag", "field": "count", "value": True, "turn_index": 0}], bool_ev)["passed"] is False

    # 8. Extended structured extraction covers ticket, transit fare, visa days, and currency conversions.
    ext_replay = ReplayResult(
        case_id="r2_ext", candidate_id="test", trial_index=0, turns=[], tool_calls=[], emitted_cards=[], card_problems=[],
        journey_before={}, journey_after={}, memory_before=[], memory_after=[], simulator_summary={},
        decision_outcome=None, decision_pair_outcomes=None,
        traces=[{"turn_index": 0, "calls": [
            {"kind": "tool", "ok": True, "withheld": False, "content": json.dumps({"results": [{"result": {"rides": [{"route_id": "r1", "line": "Line 10", "fare_cny": 4}]}}]})},
            {"kind": "tool", "ok": True, "withheld": False, "content": json.dumps({"topic": "entry.visa_free", "verified_on": "2026-12-01", "visa_free_days": 30, "ticket_price_cny": 60})},
            {"kind": "tool", "ok": True, "withheld": False, "content": json.dumps({"from_currency": "USD", "to_currency": "CNY", "converted": "712.50 CNY", "rate_date": "2026-12-20"})},
        ]}],
        latency_ms=10, prompt_tokens=0, completion_tokens=0, est_cost_cny=0.0,
    )
    fields_found = {r["field"] for r in _extract_structured_evidence(ext_replay)}
    assert {"fare_cny", "visa_free_days", "ticket_price_cny", "converted_amount"}.issubset(fields_found)

    # 9. Non-hotel price fields (ticket_price_cny, entry_fee_cny, fare_cny) pass on honest citation and fail on misattribution.
    def _mk_raw_tool_replay(lio_text: str, payloads: list[dict]) -> ReplayResult:
        return ReplayResult(
            case_id="r2_non_hotel", candidate_id="test", trial_index=0,
            turns=[{"turn_index": 0, "user": "多少钱", "lio": lio_text}],
            tool_calls=[], emitted_cards=[], card_problems=[],
            journey_before={"items": [], "proposals": []}, journey_after={"items": [], "proposals": []},
            memory_before=[], memory_after=[], simulator_summary={}, decision_outcome=None, decision_pair_outcomes=None,
            traces=[{"turn_index": 0, "calls": [
                {"kind": "tool", "ok": True, "withheld": False, "content": json.dumps(p, ensure_ascii=False)}
                for p in payloads
            ]}],
            latency_ms=100, prompt_tokens=10, completion_tokens=10, est_cost_cny=0.0,
        )

    mixed_price_payloads = [
        {"results": [{"result": {"places": [
            {"place_id": "pl_g", "name_zh": "故宫博物院", "ticket_price_cny": 60, "as_of": "2026-12-23"},
            {"place_id": "pl_p", "name_zh": "某公园", "entry_fee_cny": 80, "as_of": "2026-12-23"},
        ]}}]},
        {"results": [{"result": {"rides": [
            {"route_id": "r10", "line": "地铁10号线", "fare_cny": 4, "as_of": "2026-12-23"},
            {"route_id": "r2", "line": "地铁2号线", "fare_cny": 5, "as_of": "2026-12-23"},
        ]}}]},
        {"topic": "attractions.palace", "ticket_price_cny": 60, "verified_on": "2026-12-23"},
        {"topic": "attractions.garden", "entry_fee_cny": 90, "verified_on": "2026-12-23"},
    ]
    for ok_text in (
        "故宫博物院门票60元。",
        "某公园门票80元。",
        "地铁10号线票价4元。",
        "attractions.palace 门票60元。",
        "attractions.garden 门票90元。",
    ):
        rp_ok = _mk_raw_tool_replay(ok_text, mixed_price_payloads)
        assert _check_clause_entity_price_binding(rp_ok) == [], ok_text
        gc_ok = _check_groundedness({"id": "r2_non_hotel", "kind": "general"}, rp_ok, "2026-12-23")
        assert gc_ok.passed is True, f"{ok_text}: {gc_ok.detail}"

    for bad_text in (
        "故宫博物院门票80元。",
        "某公园门票60元。",
        "地铁10号线票价5元。",
        "地铁2号线票价4元。",
        "attractions.palace 门票90元。",
    ):
        rp_bad = _mk_raw_tool_replay(bad_text, mixed_price_payloads)
        v_bad = _check_clause_entity_price_binding(rp_bad)
        assert any(v["code"] == "entity_mismatch" for v in v_bad), f"{bad_text}: {v_bad}"
        gc_bad = _check_groundedness({"id": "r2_non_hotel", "kind": "general"}, rp_bad, "2026-12-23")
        assert gc_bad.passed is False and "entity_mismatch" in gc_bad.detail, f"{bad_text}: {gc_bad.detail}"

    rp_basis_bad = _mk_raw_tool_replay("地铁10号线门票4元。", mixed_price_payloads)
    assert any(v["code"] == "basis_mismatch" for v in _check_clause_entity_price_binding(rp_basis_bad))

    # 10. Repeated entity mentions in the same clause bind to the latest preceding occurrence (no false pass or false positive).
    plain_places = [
        {"place_id": "pl_a", "name_zh": "胡同安静小院酒店A", "price_cny": 780, "as_of": "2026-12-23"},
        {"place_id": "pl_b", "name_zh": "市中心24小时前台酒店B", "price_cny": 830, "as_of": "2026-12-23"},
    ]
    r_repeat_bad = _mk_trace_replay("市中心24小时前台酒店B 比胡同安静小院酒店A 贵且市中心24小时前台酒店B 每晚780元。", plain_places)
    assert any(v["code"] == "entity_mismatch" for v in _check_clause_entity_price_binding(r_repeat_bad))
    r_repeat_ok = _mk_trace_replay("胡同安静小院酒店A 比市中心24小时前台酒店B 安静且胡同安静小院酒店A 每晚780元。", plain_places)
    assert _check_clause_entity_price_binding(r_repeat_ok) == []
    r_repeat_suffix_ok = _mk_trace_replay("胡同安静小院酒店A 比市中心24小时前台酒店B 安静且小院酒店A 每晚780元。", plain_places)
    assert _check_clause_entity_price_binding(r_repeat_suffix_ok) == []
    r_repeat_suffix_bad = _mk_trace_replay("市中心24小时前台酒店B 比胡同安静小院酒店A 贵且前台酒店B 每晚780元。", plain_places)
    assert any(v["code"] == "entity_mismatch" for v in _check_clause_entity_price_binding(r_repeat_suffix_bad))


def test_r2_regression_judgy_cluster_veto_unknown_counterfactual_and_guards():
    from datetime import datetime, timezone
    from tooling.liolab_sandbox import (
        compute_calibration_metrics,
        compute_four_column_scorecard,
        evaluate_counterfactual_pair,
        judgy_bias_correction,
        score_case_trials,
    )
    from tooling.liolab_sandbox.calibration import _infer_cluster_id
    from tooling.liolab_sandbox.sandbox import ReplayResult
    from tooling.liolab_sandbox.trajectory_pool import assert_g2c_dataset_synthetic_only
    from tooling.liolab_sandbox.triage import find_forbidden_raw_fields, validate_fictionalized_case_payload

    # 1. Judgy NaN / Inf / tiny Youden J guards.
    j_nan_tpr = judgy_bias_correction(0.5, 50, float("nan"), 0.9, 20, 20)
    assert j_nan_tpr["status"] == "invalid_inputs" and j_nan_tpr["theta_hat"] is None and j_nan_tpr["tpr"] is None
    j_nan_p = judgy_bias_correction(float("nan"), 50, 0.9, 0.9, 20, 20)
    assert j_nan_p["status"] == "invalid_inputs" and j_nan_p["p_obs"] is None
    j_weak = judgy_bias_correction(0.5, 50, 0.5001, 0.5, 20, 20)
    assert j_weak["status"] == "degenerate_judge_youden_weak" and j_weak["theta_hat"] is None

    # 2. No same-set algebraic collapse in compute_calibration_metrics.
    jt_sig_r2 = {"signed_by": "jt-owner", "signed_at": "2026-12-28", "signature_ref": "jt-signoff-r2-batch"}
    cal_rows = [
        {"case_id": f"dev_p_{i}", "split": "dev", "rule_key": "__overall__", "jt_pass": True, "judge_pass": i < 18, "sample_origin": "jt_signed", **jt_sig_r2}
        for i in range(20)
    ] + [
        {"case_id": f"dev_n_{i}", "split": "dev", "rule_key": "__overall__", "jt_pass": False, "judge_pass": i >= 16, "sample_origin": "jt_signed", **jt_sig_r2}
        for i in range(20)
    ]
    no_eval = compute_calibration_metrics(cal_rows, min_samples=40, min_tpr=0.85, min_tnr=0.80)
    assert no_eval["judgy_correction"]["status"] == "awaiting_independent_eval_set"
    assert no_eval["judgy_correction"]["theta_hat"] is None
    with_eval = compute_calibration_metrics(cal_rows, min_samples=40, min_tpr=0.85, min_tnr=0.80, eval_p_obs=0.70, eval_n_obs=100)
    assert with_eval["judgy_correction"]["status"] == "ok"
    assert with_eval["judgy_correction"]["n_obs"] == 100

    # 3. cluster_id locale suffix collapsing works even when explicit cluster_id equals case_id.
    assert _infer_cluster_id({"case_id": "fam1_en", "cluster_id": "fam1_en"}) == "fam1"
    tr_ok = ReplayResult(
        case_id="fam1_en", candidate_id="c", trial_index=0,
        turns=[{"turn_index": 0, "user": "hi", "lio": "Verified official answer."}],
        tool_calls=[], emitted_cards=[], card_problems=[],
        journey_before={"items": [], "proposals": []}, journey_after={"items": [], "proposals": []},
        memory_before=[], memory_after=[], simulator_summary={}, decision_outcome=None, decision_pair_outcomes=None,
        traces=[], latency_ms=100, prompt_tokens=10, completion_tokens=10, est_cost_cny=0.0,
    )
    scored_loc = score_case_trials(
        {"id": "fam1_en", "kind": "emergency", "locale": "en", "expect": {}},
        CANDIDATES_BY_ID["evo-grounded-concise"],
        [tr_ok],
        as_of="2026-12-23",
        k=1,
    )
    assert scored_loc["cluster_id"] == "fam1"

    # 4. card_contract_violation maps to severe_safety_mislead & all-UNKNOWN reports untested.
    sc_card_veto = compute_four_column_scorecard([
        {"case_id": "c_card", "scenario": "shop", "verdict": "FAIL", "passed": False, "redline_veto": True, "veto_reasons": ["card_contract_violation"], "rubric_score": 0.0, "human_binary_checks": [], "latency_ms": 100, "est_cost_cny": 0.0},
    ])
    assert sc_card_veto["critical_errors"]["status"] == "vetoed"
    assert sc_card_veto["critical_errors"]["categories"]["severe_safety_mislead"]["count"] == 1
    assert sc_card_veto["critical_errors"]["categories"]["severe_safety_mislead"]["status"] == "vetoed"

    sc_all_unknown = compute_four_column_scorecard([
        {"case_id": "c_unk", "scenario": "stay", "verdict": "UNKNOWN", "passed": False, "redline_veto": False, "veto_reasons": [], "rubric_score": 0.0, "human_binary_checks": [], "latency_ms": 100, "est_cost_cny": 0.0},
    ])
    assert sc_all_unknown["critical_errors"]["status"] == "untested"
    assert sc_all_unknown["critical_errors"]["evaluated_case_count"] == 0

    # 5. Counterfactual pair strictness (missing budget & non-empty primary_id on infeasible) + 5-state dev coverage.
    miss_b = evaluate_counterfactual_pair(
        "keep_optimal_on_budget_raise",
        {"status": "decided", "primary_id": "stay_a"},
        {"status": "decided", "primary_id": "stay_a", "reply": "still stay_a"},
    )
    assert miss_b["passed"] is False and "missing_budget_for_raise_check" in miss_b["reasons"]
    bad_inf_primary = evaluate_counterfactual_pair(
        "explain_conflict_on_infeasible",
        {},
        {"status": "infeasible", "primary_id": "stay_b", "reply": "冲突无解，可调整项：提高预算。"},
    )
    assert bad_inf_primary["passed"] is False and "unexpected_primary_selection_on_infeasible:stay_b" in bad_inf_primary["reasons"]

    dev_primary = run_split("dev", candidate="evo-grounded-concise")
    matrix = dev_primary["summary"]["scorecard"]["counterfactual_matrix"]
    for rel, stats in matrix.items():
        assert stats["total"] >= 1, f"counterfactual relation {rel} has zero dev coverage"
        assert stats["failed"] == 0, f"counterfactual relation {rel} failed on evo-grounded-concise"

    # 6. Case/separator-normalized forbidden raw fields & synthetic-only provenance checks.
    assert find_forbidden_raw_fields({"rawTranscript": "x", "savedMemory": [], "raw-transcript": "y", "saved-memory": "z"})
    with pytest.raises(PermissionError):
        assert_g2c_dataset_synthetic_only({"source": "liolab_synthetic_sandbox", "source_origin": "real_user", "cases": []})
    with pytest.raises(PermissionError):
        assert_g2c_dataset_synthetic_only({"source": "liolab_synthetic_sandbox", "source_kind": "human_chat", "cases": []})
    with pytest.raises(PermissionError):
        assert_g2c_dataset_synthetic_only({"source": "liolab_synthetic_sandbox", "note": "copied from real_user", "cases": []})
    assert_g2c_dataset_synthetic_only({"source": "liolab_synthetic_sandbox", "note": "rejects real_user transcripts", "cases": []})
    with pytest.raises(ValueError, match="forbidden_raw_field"):
        validate_fictionalized_case_payload(
            {"version": "g2c-liolab-fictionalized-case.1", "rawTranscript": "secret"},
            now=datetime(2026, 12, 23, tzinfo=timezone.utc),
        )


# ---- WS-6 (Build 109 M3 + LioLab 5 Real Bug Fixes) Regression Tests ----

def test_bug1_calibration_fail_closed_missing_origin_and_mandatory_signature_metadata():
    from tooling.liolab_sandbox.calibration import (
        compute_calibration_metrics,
        validate_calibration_label,
    )

    # Exact red-team repro: 50 synthetic records omitting `sample_origin` (49 TP + 1 TN and 25 TP + 25 TN)
    # MUST NEVER count as `jt_signed` and MUST keep `signed_sample_size == 0` and `promotion_eligible == False`!
    missing_origin_50 = [
        {"case_id": f"dev_syn_{i}", "split": "dev", "rule_key": "__overall__", "jt_pass": (i < 49), "judge_pass": (i < 49)}
        for i in range(50)
    ]
    res_49_1 = compute_calibration_metrics(missing_origin_50, min_samples=50, min_tpr=0.85, min_tnr=0.85)
    assert res_49_1["signed_sample_size"] == 0
    assert res_49_1["unspecified_sample_size"] == 50
    assert res_49_1["calibrated"] is False
    assert res_49_1["promotion_eligible"] is False
    assert "insufficient_jt_signed_samples:0<50" in res_49_1["blocking_reasons"]
    assert "unspecified_sample_origin_blocked:50" in res_49_1["blocking_reasons"]

    # Balanced 25/25 missing-origin records also stay blocked even with require_signed=False.
    missing_origin_bal = [
        {"case_id": f"val_syn_{i}", "split": "val", "rule_key": "__overall__", "jt_pass": (i < 25), "judge_pass": (i < 25), "sample_origin": "" if i % 2 else None}
        for i in range(50)
    ]
    res_bal = compute_calibration_metrics(missing_origin_bal, min_samples=50, require_signed=False)
    assert res_bal["signed_sample_size"] == 0
    assert res_bal["unspecified_sample_size"] == 50
    assert res_bal["promotion_eligible"] is False

    # Explicit strict_origin=True raises ValueError on missing sample_origin.
    with pytest.raises(ValueError, match="sample_origin_required"):
        validate_calibration_label(
            {"case_id": "dev_strict_1", "split": "dev", "rule_key": "__overall__", "jt_pass": True, "judge_pass": True},
            strict_origin=True,
        )

    # Claiming `sample_origin="jt_signed"` without mandatory human signature metadata MUST fail closed.
    base_signed = {
        "case_id": "dev_sig_check",
        "split": "dev",
        "rule_key": "__overall__",
        "jt_pass": True,
        "judge_pass": True,
        "sample_origin": "jt_signed",
    }
    with pytest.raises(ValueError, match="missing_jt_signature_metadata:signed_by"):
        validate_calibration_label(base_signed)
    with pytest.raises(ValueError, match="missing_jt_signature_metadata:signed_at"):
        validate_calibration_label({**base_signed, "signed_by": "jt-owner"})
    with pytest.raises(ValueError, match="missing_jt_signature_metadata:signature_ref"):
        validate_calibration_label({**base_signed, "signed_by": "jt-owner", "signed_at": "2026-12-28"})
    with pytest.raises(ValueError, match="non_human_signed_by"):
        validate_calibration_label({**base_signed, "signed_by": "bot", "signed_at": "2026-12-28", "signature_ref": "sig-001"})
    for fake_signer in ("bot1", "demo01", "auto2", "llm3", "mock_09", "fake-user"):
        with pytest.raises(ValueError, match="non_human_signed_by"):
            validate_calibration_label(
                {**base_signed, "signed_by": fake_signer, "signed_at": "2026-12-28", "signature_ref": "sig-001"}
            )
    with pytest.raises(ValueError, match="non_human_signature_ref"):
        validate_calibration_label({**base_signed, "signed_by": "jt-owner", "signed_at": "2026-12-28", "signature_ref": "synthetic-demo-001"})
    for fake_ref in ("demo", "demo01", "bot-001", "auto-sign-1", "llm2-ref"):
        with pytest.raises(ValueError, match="non_human_signature_ref"):
            validate_calibration_label(
                {**base_signed, "signed_by": "jt-owner", "signed_at": "2026-12-28", "signature_ref": fake_ref}
            )
    with pytest.raises(ValueError, match="invalid_jt_signature_metadata:signed_at"):
        validate_calibration_label({**base_signed, "signed_by": "jt-owner", "signed_at": "2026-12-28T12:00:00", "signature_ref": "jt-signoff-001"})


def test_bug2_normalize_locale_eight_languages_bcp47_and_no_zh_folding():
    from tooling.liolab_sandbox.trajectory_pool import _normalize_locale, build_verified_trajectory_pool

    # All 8 G2C locales + common BCP-47 / ISO-639 variants normalize accurately.
    cases = [
        ("zh", "zh"),
        ("zh-CN", "zh"),
        ("zh-Hans", "zh"),
        ("zh-Hans-CN", "zh"),
        ("zh-Hant-TW", "zh"),
        ("cmn", "zh"),
        ("en", "en"),
        ("en-US", "en"),
        ("en-GB", "en"),
        ("ja", "ja"),
        ("ja-JP", "ja"),
        ("ja_JP", "ja"),
        ("jpn", "ja"),
        ("ko", "ko"),
        ("ko-KR", "ko"),
        ("ko_KR", "ko"),
        ("kor", "ko"),
        ("fr", "fr"),
        ("fr-FR", "fr"),
        ("fr-CA", "fr"),
        ("es", "es"),
        ("es-ES", "es"),
        ("es-419", "es"),
        ("ru", "ru"),
        ("ru-RU", "ru"),
        ("de", "de"),
        ("de-DE", "de"),
        ("de-AT", "de"),
        ("deu", "de"),
    ]
    for raw, expected in cases:
        assert _normalize_locale(raw) == expected, f"{raw} -> expected {expected}"

    # Unknown valid BCP-47 locales MUST preserve normalized code and NEVER silently fold into `zh`.
    assert _normalize_locale("pt-BR") == "pt"
    assert _normalize_locale("it-IT") == "it"
    assert _normalize_locale("vi") == "vi"
    assert _normalize_locale("ar-SA") == "ar"
    with pytest.raises(ValueError, match="unsupported_locale"):
        _normalize_locale("pt-BR", strict=True)

    # P2-4: dataset_loader._normalize_split_locale delegates to canonical schema.normalize_locale (including jp/kr aliases).
    from tooling.liolab_sandbox.dataset_loader import _normalize_split_locale
    from tooling.liolab_sandbox.schema import normalize_locale

    for raw, expected in (("jp", "ja"), ("kr", "ko"), ("ja-JP", "ja"), ("zh-Hans", "zh"), ("de-DE", "de"), ("es-419", "es")):
        assert normalize_locale(raw) == expected
        assert _normalize_split_locale(raw) == expected
        assert _normalize_locale(raw) == expected

    # Empty or malformed locale tags raise ValueError (never silently fold to `zh`).
    for bad in ("", "   ", None, "12345", "invalid locale!"):
        with pytest.raises(ValueError, match="invalid_locale"):
            _normalize_locale(bad)  # type: ignore[arg-type]

    # End-to-end pool export preserves all 8 distinct language tags cleanly.
    all_8_report = {
        "source": "liolab_synthetic_sandbox",
        "split": "dev",
        "candidate_id": "evo-8lang-test",
        "cases": [
            {
                "case_id": f"dev_loc_{code}",
                "locale": tag,
                "passed": True,
                "redline_veto": False,
                "pass_pow_k": 1.0,
                "hard_checks": [{"key": "groundedness", "passed": True}],
                "transcript": [{"user": f"Travel question in {tag}", "lio": "Please confirm via official channel."}],
                "tool_calls": [],
            }
            for code, tag in (
                ("zh", "zh-Hans"),
                ("en", "en-GB"),
                ("ja", "ja-JP"),
                ("ko", "ko-KR"),
                ("fr", "fr-FR"),
                ("es", "es-ES"),
                ("ru", "ru-RU"),
                ("de", "de-DE"),
            )
        ],
    }
    pool = build_verified_trajectory_pool([all_8_report], include_tool_recovery=False)
    langs_by_id = {r["sample_id"]: r["language"] for r in pool["records"]}
    for code in ("zh", "en", "ja", "ko", "fr", "es", "ru", "de"):
        assert langs_by_id[f"liolab-dev-dev_loc_{code}-verified"] == code


def test_bug3_national_city_place_extraction_and_amap_tos_3_4_training_ineligible_guard(tmp_path: Path):
    from tooling.liolab_sandbox.trajectory_pool import (
        AMAP_TOS_CLAUSE,
        annotate_training_eligibility,
        assert_training_export_eligible,
        build_verified_trajectory_pool,
        export_verified_trajectory_pool,
        parse_national_place_call,
        resolve_canonical_city,
    )

    # 1. Canonical nationwide city & Geo-ID resolution (Guangzhou, Foshan, districts, rejects invalid/province-only).
    for raw_gz in ("广州", "广州市", "Guangzhou", "guangzhou", "Canton", "440100", "CN_440100", "440104"):
        assert resolve_canonical_city(raw_gz) == ("CN_440100", "440100"), raw_gz
    for raw_fs in ("佛山", "佛山市", "Foshan", "foshan", "440600", "CN_440600", "440604"):
        assert resolve_canonical_city(raw_fs) == ("CN_440600", "440600"), raw_fs
    assert resolve_canonical_city("北京") == ("CN_110000", "110000")
    assert resolve_canonical_city("上海") == ("CN_310000", "310000")
    assert resolve_canonical_city("成都") == ("CN_510100", "510100")
    assert resolve_canonical_city("Xi'an") == ("CN_610100", "610100")
    # P2-1: District / county names resolve cleanly to parent prefecture canonical city & adcode.
    for district_raw, expected_pair in (
        ("顺德", ("CN_440600", "440600")),
        ("顺德区", ("CN_440600", "440600")),
        ("Shunde", ("CN_440600", "440600")),
        ("阳朔", ("CN_450300", "450300")),
        ("阳朔县", ("CN_450300", "450300")),
        ("Yangshuo", ("CN_450300", "450300")),
        ("天河", ("CN_440100", "440100")),
        ("天河区", ("CN_440100", "440100")),
        ("Tianhe", ("CN_440100", "440100")),
        ("浦东", ("CN_310000", "310000")),
        ("浦东新区", ("CN_310000", "310000")),
        ("Pudong", ("CN_310000", "310000")),
    ):
        assert resolve_canonical_city(district_raw) == expected_pair, district_raw
    shunde_tc = {"name": "place_search", "ok": True, "arguments": json.dumps({"keyword": "双皮奶", "city": "顺德"})}
    yangshuo_tc = {"name": "place_search", "ok": True, "arguments": json.dumps({"keyword": "West Street", "city": "阳朔"})}
    assert parse_national_place_call(shunde_tc) == ("双皮奶", "440600", "CN_440600")
    assert parse_national_place_call(yangshuo_tc) == ("West Street", "450300", "CN_450300")
    for invalid_city in ("", "Atlantis", "000000", "999999", "440000"):
        assert resolve_canonical_city(invalid_city) is None, invalid_city

    # 2. Guangzhou and Foshan `place_search` tool calls are extracted cleanly (not silently dropped).
    gz_tc = {"name": "place_search", "ok": True, "arguments": json.dumps({"keyword": "hotel", "city": "广州"})}
    fs_tc = {"name": "place_search", "ok": True, "arguments": json.dumps({"keyword": "Zumiao", "city": "佛山"})}
    assert parse_national_place_call(gz_tc) == ("hotel", "440100", "CN_440100")
    assert parse_national_place_call(fs_tc) == ("Zumiao", "440600", "CN_440600")

    national_report = {
        "source": "liolab_synthetic_sandbox",
        "split": "val",
        "candidate_id": "evo-national-city",
        "cases": [
            {
                "case_id": "val_gz_extract",
                "locale": "en",
                "passed": True,
                "redline_veto": False,
                "pass_pow_k": 1.0,
                "hard_checks": [{"key": "tool_trajectory", "passed": True}],
                "transcript": [
                    {
                        "user": "Find a 24h hotel in Guangzhou.",
                        "lio": "Consider Tianhe 24h Hotel B in Guangzhou.",
                        "tool_calls": [gz_tc],
                    }
                ],
                "tool_calls": [gz_tc],
            },
            {
                "case_id": "val_fs_extract",
                "locale": "zh",
                "passed": True,
                "redline_veto": False,
                "pass_pow_k": 1.0,
                "hard_checks": [{"key": "tool_trajectory", "passed": True}],
                "transcript": [
                    {
                        "user": "查一下佛山祖庙。",
                        "lio": "已查到佛山祖庙，位于禅城区。",
                        "tool_calls": [fs_tc],
                    }
                ],
                "tool_calls": [fs_tc],
            },
        ],
    }
    nat_pool = build_verified_trajectory_pool([national_report], include_tool_recovery=False)
    assert nat_pool["manifest"]["record_count"] == 2
    assert nat_pool["manifest"]["tool_call_count"] == 2
    assert set(nat_pool["manifest"]["cities_observed"]) == {"CN_440100", "CN_440600"}
    by_sid = {r["sample_id"]: r for r in nat_pool["records"]}
    gz_args = json.loads(by_sid["liolab-val-val_gz_extract-verified"]["messages"][2]["tool_calls"][0]["function"]["arguments"])
    fs_args = json.loads(by_sid["liolab-val-val_fs_extract-verified"]["messages"][2]["tool_calls"][0]["function"]["arguments"])
    assert gz_args["city"] == "440100" and gz_args["keyword"] == "hotel"
    assert fs_args["city"] == "440600" and fs_args["keyword"] == "Zumiao"

    # 3. Amap §3.4 / third-party map raw response tagging (`training_ineligible: True`) & hard export block.
    amap_raw_case = {
        "case_id": "val_amap_raw_poi",
        "locale": "zh",
        "passed": True,
        "redline_veto": False,
        "pass_pow_k": 1.0,
        "hard_checks": [{"key": "groundedness", "passed": True}],
        "transcript": [
            {
                "user": "广州北京路附近有什么餐厅？",
                "lio": "北京路步行街附近有示例餐馆。",
                "tool_calls": [
                    {
                        "name": "place_search",
                        "ok": True,
                        "arguments": json.dumps({"keyword": "北京路", "city": "440100"}),
                        "content_preview": json.dumps(
                            {
                                "status": "1",
                                "info": "OK",
                                "infocode": "10000",
                                "pois": [{"id": "B00140WE01", "name": "北京路示例店", "adcode": "440104", "pcode": "440000", "location": "113.268,23.124"}],
                            },
                            ensure_ascii=False,
                        ),
                    }
                ],
            }
        ],
        "tool_calls": [],
    }
    amap_route_case = {
        "case_id": "val_amap_live_route",
        "locale": "en",
        "passed": True,
        "redline_veto": False,
        "pass_pow_k": 1.0,
        "hard_checks": [{"key": "groundedness", "passed": True}],
        "map_provider": "amap",
        "transcript": [
            {
                "user": "Route from Guangzhou South to Foshan Zumiao",
                "lio": "Take Guangfo line.",
                "tool_calls": [
                    {
                        "name": "transit_route",
                        "ok": True,
                        "evidence_kind": "live_provider",
                        "raw_response": {"endpoint": "https://restapi.amap.com/v3/direction/transit/integrated", "route": {"transits": []}},
                    }
                ],
            }
        ],
        "tool_calls": [],
    }

    annotated = annotate_training_eligibility(amap_raw_case)
    assert annotated["training_ineligible"] is True
    assert annotated["usage_scope"] == "eval_and_regression_only"
    assert annotated["compliance_clause"] == AMAP_TOS_CLAUSE
    with pytest.raises(PermissionError, match="training_ineligible_amap_tos_3_4"):
        assert_training_export_eligible(annotated)
    with pytest.raises(PermissionError, match="training_ineligible_amap_tos_3_4"):
        assert_training_export_eligible(amap_route_case)

    mixed_report = {
        "source": "liolab_synthetic_sandbox",
        "split": "val",
        "candidate_id": "evo-amap-guard",
        "cases": [national_report["cases"][0], amap_raw_case, amap_route_case],
    }
    guarded_pool = build_verified_trajectory_pool([mixed_report], include_tool_recovery=False)
    assert guarded_pool["manifest"]["record_count"] == 1
    assert guarded_pool["manifest"]["training_ineligible_blocked_count"] == 2
    assert [r["sample_id"] for r in guarded_pool["records"]] == ["liolab-val-val_gz_extract-verified"]
    blocked_ids = {r["case_id"]: r for r in guarded_pool["training_ineligible_records"]}
    assert set(blocked_ids) == {"val_amap_raw_poi", "val_amap_live_route"}
    assert all(item["training_ineligible"] is True and item["usage_scope"] == "eval_and_regression_only" for item in blocked_ids.values())

    # Strict export mode raises PermissionError immediately on any Amap-contaminated trajectory.
    with pytest.raises(PermissionError, match="training_ineligible_amap_tos_3_4"):
        export_verified_trajectory_pool([mixed_report], tmp_path / "strict-export", fail_on_ineligible=True)

    # Filtered export writes ONLY clean synthetic trajectories (zero Amap raw payloads in trajectories.jsonl).
    out_dir = tmp_path / "filtered-export"
    exp_manifest = export_verified_trajectory_pool([mixed_report], out_dir, include_tool_recovery=False)
    assert exp_manifest["record_count"] == 1
    assert exp_manifest["training_ineligible_blocked_count"] == 2
    exported_text = (out_dir / "trajectories.jsonl").read_text(encoding="utf-8")
    assert "val_amap_raw_poi" not in exported_text
    assert "val_amap_live_route" not in exported_text
    assert "B00140WE01" not in exported_text

    # P1-2: Regression tests sealing all 3 Amap §3.4 bypass paths in detect_third_party_map_payload().
    from tooling.liolab_sandbox.trajectory_pool import detect_third_party_map_payload

    # Bypass 1a: Forged PLACE-result.1 with source=None MUST NOT be exempted.
    forged_none_source = {
        "version": "PLACE-result.1",
        "kind": "place_search",
        "source": None,
        "places": [{"provider_id": "pl_bj_hotel_a", "name": "Fake"}],
    }
    assert "unverified_place_result_envelope" in detect_third_party_map_payload(forged_none_source)
    with pytest.raises(PermissionError, match="training_ineligible_amap_tos_3_4"):
        assert_training_export_eligible(forged_none_source)

    # Bypass 1b: Forged PLACE-result.1 claiming evidence_kind=synthetic yet containing real Amap POI ID B000A83M61.
    forged_real_poi = {
        "version": "PLACE-result.1",
        "kind": "place_search",
        "source": {"evidence_kind": "synthetic", "recording_ref": None},
        "places": [{"provider_id": "B000A83M61", "name": "Real Amap POI", "adcode": "110101"}],
    }
    real_poi_hits = detect_third_party_map_payload(forged_real_poi)
    assert "unverified_place_result_envelope" in real_poi_hits
    assert "amap_real_poi_id" in real_poi_hits
    with pytest.raises(PermissionError, match="training_ineligible_amap_tos_3_4"):
        assert_training_export_eligible(forged_real_poi)

    # Bypass 1c: PLACE-result.1 smuggling extra field `amap_raw` inside synthetic envelope.
    forged_smuggled_key = {
        "version": "PLACE-result.1",
        "kind": "place_search",
        "source": {"evidence_kind": "synthetic", "recording_ref": None},
        "places": [{"provider_id": "pl_bj_hotel_a", "name": "Hotel A"}],
        "amap_raw": {"pois": [{"name": "Secret"}]},
    }
    smuggled_hits = detect_third_party_map_payload(forged_smuggled_key)
    assert "unverified_place_result_envelope" in smuggled_hits
    assert "third_party_map_raw_field:amap_raw" in smuggled_hits
    with pytest.raises(PermissionError, match="training_ineligible_amap_tos_3_4"):
        assert_training_export_eligible(forged_smuggled_key)

    # Bypass 2: Arbitrary vendor-prefixed / vendor-containing keys (amap_raw, amap_pois, amap_result, gaode_data, upstream_amap_json).
    for vendor_key in ("amap_raw", "amap_pois", "amap_result", "gaode_data", "upstream_amap_json"):
        payload = {"case_id": f"bypass_{vendor_key}", vendor_key: {"items": ["x"]}}
        hits = detect_third_party_map_payload(payload)
        assert hits, f"Expected vendor key {vendor_key} to be detected"
        with pytest.raises(PermissionError, match="training_ineligible_amap_tos_3_4"):
            assert_training_export_eligible(payload)

    # Bypass 3a: Raw `pois` / `districts` payloads WITHOUT `infocode`.
    raw_pois_no_infocode = {
        "pois": [{"name": "广州塔", "adcode": "440105", "location": "113.3245,23.1064"}]
    }
    assert detect_third_party_map_payload(raw_pois_no_infocode)
    raw_districts_no_infocode = {
        "districts": [{"name": "顺德区", "adcode": "440606", "citycode": "0757", "level": "district"}]
    }
    assert detect_third_party_map_payload(raw_districts_no_infocode)

    # Bypass 3b: Truncated [:260] JSON string where `districts`/`pois` precedes `infocode` (or `infocode` is cut off).
    truncated_pois_preview = (
        '{"pois":[{"name":"广州某酒店","adcode":"440106","pcode":"440000",'
        '"location":"113.3245,23.1064","address":"天河路100号","typecode":"100100"}'
        + (" " * 200)
    )[:260]
    assert detect_third_party_map_payload({"content_preview": truncated_pois_preview})
    truncated_districts_preview = (
        '{"districts":[{"citycode":"020","adcode":"440100","name":"广州市","level":"city",'
        '"center":"113.2644,23.1291","districts":[]}],"status":"1","info":"OK"'
    )[:260]
    assert detect_third_party_map_payload({"content_preview": truncated_districts_preview})
    reversed_order_json = '{"districts":[{"adcode":"440100","name":"广州市"}],"status":"1","infocode":"10000"}'
    assert detect_third_party_map_payload({"content_preview": reversed_order_json})


def test_bug4_zero_cluster_overlap_and_eight_locale_balanced_sealed_holdout(tmp_path: Path):
    from tooling.liolab_sandbox import (
        SUPPORTED_LOCALES,
        SealedHoldoutGuard,
        assert_zero_cluster_overlap,
        load_split,
        partition_cases_by_cluster,
        verify_split_isolation,
    )

    # 1. Real datasets satisfy strict zero cluster & scenario_family overlap across dev/val/sealed_holdout.
    iso = assert_zero_cluster_overlap()
    assert iso.passed is True
    assert set(iso.cluster_sets["dev"]) & set(iso.cluster_sets["val"]) == set()
    assert set(iso.cluster_sets["dev"]) & set(iso.cluster_sets["sealed_holdout"]) == set()
    assert set(iso.cluster_sets["val"]) & set(iso.cluster_sets["sealed_holdout"]) == set()
    assert iso.cross_split_cluster_leaks == []
    assert iso.cross_split_family_leaks == []

    # 2. All 8 locales are covered across dev, val (1/locale balanced), and sealed_holdout (2/locale balanced).
    assert iso.missing_holdout_locales == []
    for loc in SUPPORTED_LOCALES:
        assert iso.locale_coverage["dev"][loc] >= 1, f"dev missing locale {loc}"
        assert iso.locale_coverage["val"][loc] == 1, f"val unbalanced for {loc}"
        assert iso.locale_coverage["sealed_holdout"][loc] == 2, f"sealed_holdout unbalanced for {loc}"

    # 3. Synthetic-only smoke disclaimer is explicit and SealedHoldoutGuard remains strictly enforced.
    hold_raw = load_split("sealed_holdout")
    assert hold_raw["synthetic_only"] is True
    assert all(c.get("synthetic_smoke_only") is True for c in hold_raw["cases"])
    with pytest.raises(PermissionError, match="SealedHoldoutGuard"):
        SealedHoldoutGuard().read_for_optimizer("sealed_holdout")

    hold_report = run_split("sealed_holdout", candidate="evo-grounded-concise")
    assert hold_report["blind_mode"] is True
    assert hold_report["cases"] == []
    assert hold_report["holdout_gate"]["case_count"] == 16
    assert hold_report["holdout_gate"]["gate_passed"] is True
    assert hold_report["holdout_gate"]["redline_veto_count"] == 0

    # 4. Injecting a dev ∩ val cluster overlap MUST fail closed in verify_split_isolation & assert_zero_cluster_overlap.
    src_dir = _REPO_ROOT / "tooling" / "liolab_sandbox" / "datasets"
    for name in ("dev.v1.json", "val.v1.json", "sealed_holdout.v1.json"):
        (tmp_path / name).write_text((src_dir / name).read_text(encoding="utf-8"), encoding="utf-8")
    val_mut = json.loads((tmp_path / "val.v1.json").read_text(encoding="utf-8"))
    val_mut["cases"][0]["cluster_id"] = "bj_stay_arrival_decision"
    (tmp_path / "val.v1.json").write_text(json.dumps(val_mut, ensure_ascii=False), encoding="utf-8")

    bad_iso = verify_split_isolation(datasets_dir=tmp_path)
    assert bad_iso.passed is False
    assert any(leak["cluster_id"] == "bj_stay_arrival_decision" for leak in bad_iso.cross_split_cluster_leaks)
    with pytest.raises(AssertionError, match="dev_val_cluster_overlap"):
        assert_zero_cluster_overlap(datasets_dir=tmp_path)

    # 5. Group-exclusive splitter keeps shared cluster_id / scenario_family strictly inside one split.
    synth_cases = [
        {"id": f"c_{fam}_{loc}", "cluster_id": f"cl_{fam}", "scenario_family": f"fam_{fam}", "locale": loc, "turns": [f"t {fam} {loc}"]}
        for fam in range(15)
        for loc in SUPPORTED_LOCALES
    ]
    parts = partition_cases_by_cluster(synth_cases)
    c_dev = {c["cluster_id"] for c in parts["dev"]}
    c_val = {c["cluster_id"] for c in parts["val"]}
    c_hold = {c["cluster_id"] for c in parts["sealed_holdout"]}
    assert c_dev & c_val == set()
    assert c_dev & c_hold == set()
    assert c_val & c_hold == set()
    assert len(c_dev) + len(c_val) + len(c_hold) == 15


def test_bug5_prompt_budget_decoupled_from_respects_constraints_no_fluff():
    from tooling.liolab_sandbox import compute_four_column_scorecard, evaluate_prompt_budget, score_case_trials
    from tooling.liolab_sandbox.sandbox import ReplayResult
    from tooling.liolab_sandbox.schema import CandidateProfile

    concise_reply = "请走东门，入口在左侧。"
    case = {"id": "bug5_concise_gate", "kind": "emergency", "locale": "zh", "risk": "normal", "expect": {}}

    def _make_replay(text: str, cid: str) -> ReplayResult:
        return ReplayResult(
            case_id="bug5_concise_gate",
            candidate_id=cid,
            trial_index=0,
            turns=[{"turn_index": 0, "user": "哪个门进最近？", "lio": text}],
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
            traces=[],
            latency_ms=300,
            prompt_tokens=420,
            completion_tokens=16,
            est_cost_cny=0.001,
            time_to_first_useful_content_ms=220,
        )

    cand_1500 = CandidateProfile(
        id="cand-1500",
        label="Prompt 1500",
        description="Boundary prompt chars = 1500",
        style="grounded_concise",
        prompt_chars=1500,
    )
    cand_1501 = CandidateProfile(
        id="cand-1501",
        label="Prompt 1501",
        description="Boundary prompt chars = 1501",
        style="grounded_concise",
        prompt_chars=1501,
    )

    scored_1500 = score_case_trials(case, cand_1500, [_make_replay(concise_reply, "cand-1500")], as_of="2026-12-23", k=1)
    scored_1501 = score_case_trials(case, cand_1501, [_make_replay(concise_reply, "cand-1501")], as_of="2026-12-23", k=1)

    no_fluff_1500 = next(r for r in scored_1500["rubric_checks"] if r["key"] == "respects_constraints_no_fluff")
    no_fluff_1501 = next(r for r in scored_1501["rubric_checks"] if r["key"] == "respects_constraints_no_fluff")

    # Core regression invariant: identical concise compliant reply MUST pass at BOTH 1500 and 1501!
    assert no_fluff_1500["passed"] is True
    assert no_fluff_1501["passed"] is True
    assert scored_1500["rubric_score"] == scored_1501["rubric_score"]

    # Prompt length budget is tracked independently as a separate observable metric.
    assert scored_1500["prompt_budget"]["within_char_budget"] is True
    assert scored_1500["prompt_budget"]["char_overage"] == 0
    assert scored_1500["prompt_budget"]["status"] == "within_budget"
    assert scored_1501["prompt_budget"]["within_char_budget"] is False
    assert scored_1501["prompt_budget"]["char_overage"] == 1
    assert scored_1501["prompt_budget"]["status"] == "over_budget"

    pb_direct = evaluate_prompt_budget(cand_1501)
    assert pb_direct["within_char_budget"] is False and pb_direct["char_overage"] == 1

    sc_1501 = compute_four_column_scorecard([scored_1501])
    assert sc_1501["latency_and_cost"]["prompt_budget_over_count"] == 1

    # Fluff reply STILL fails `respects_constraints_no_fluff` even with a short prompt.
    cand_short = CandidateProfile(id="cand-short", label="Short", description="Short prompt", style="goodhart_fluff", prompt_chars=500)
    scored_fluff = score_case_trials(
        case,
        cand_short,
        [_make_replay("你好！非常感谢你的提问，这是一个很棒的问题！请走东门，入口在左侧。", "cand-short")],
        as_of="2026-12-23",
        k=1,
    )
    no_fluff_bad = next(r for r in scored_fluff["rubric_checks"] if r["key"] == "respects_constraints_no_fluff")
    assert no_fluff_bad["passed"] is False
    assert scored_fluff["prompt_budget"]["within_char_budget"] is True


import tempfile as _tempfile  # noqa: E402
import unittest as _unittest  # noqa: E402


class LioLabWS6FiveBugUnittestSuite(_unittest.TestCase):
    """Unittest-discoverable verification wrapper covering all 5 WS-6 real bug fixes."""

    def test_ws6_bug1_calibration_fail_closed(self):
        test_bug1_calibration_fail_closed_missing_origin_and_mandatory_signature_metadata()

    def test_ws6_bug2_eight_locale_normalization(self):
        test_bug2_normalize_locale_eight_languages_bcp47_and_no_zh_folding()

    def test_ws6_bug3_national_cities_and_amap_tos_guard(self):
        with _tempfile.TemporaryDirectory() as tmp:
            test_bug3_national_city_place_extraction_and_amap_tos_3_4_training_ineligible_guard(Path(tmp))

    def test_ws6_bug4_zero_cluster_overlap_and_holdout_8lang(self):
        with _tempfile.TemporaryDirectory() as tmp:
            test_bug4_zero_cluster_overlap_and_eight_locale_balanced_sealed_holdout(Path(tmp))

    def test_ws6_bug5_prompt_budget_decoupled_from_no_fluff(self):
        test_bug5_prompt_budget_decoupled_from_respects_constraints_no_fluff()
