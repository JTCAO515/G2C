"""Layer 0 real `lio_harness` sandbox bridge for GEPA 0.1.4 multi-slot reflective evolution (#3586).

Preserves FAKE_ONLY `runner.py` 100% intact while wiring GEPA 0.1.4 to:
- Strict safe whitelist slots (`ALLOWED_SLOTS`) with explicit blacklist rejection
- `SealedHoldoutGuard` blind wall (optimizer/reflector only ever read `dev` and `val`)
- Durable `Journal` checkpoints, single-writer lock, budget caps, STOP file, and deterministic replay
- Anti-Goodhart Pareto selection on `val` with complexity penalty
- Dual gate: `calibration.promotion_eligible == True` (otherwise honestly `blocked_uncalibrated`)
  AND blind `sealed_holdout` aggregate gate (`pass^k`, zero redline veto)
- Controlled PR draft generation (`g2c-gepa-proposal.1`, `requires_human_review=True`, `auto_deploy=False`)
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
import hashlib
import importlib.metadata
import json
from pathlib import Path
import platform
import signal
import subprocess
import sys
from typing import Any

from .cassette_transport import (
    EXECUTION_MODE_REAL_MOCK_TRANSPORT,
    EXECUTION_MODE_STUB,
    RealModelHttpAdapter,
    ToolCassette,
    run_real_model_cassette_replay,
)
from .checkpoint import Journal, atomic_json, exclusive, verify_artifacts
from .contracts import (
    ALLOWED_SLOTS,
    FORBIDDEN_SLOT_TOKENS,
    SANDBOX_SEED_SLOTS,
    Halt,
    KnownFailure,
    Limits,
    Reflector,
    RejectedResult,
    canonical,
    digest,
    read_json,
    validate_sandbox_slots,
)
from .pr_draft import PROPOSAL_VERSION, generate_pr_draft, sanitize_holdout_summary, write_pr_draft

ROOT = Path(__file__).resolve().parents[2]
OPT_VENV_PYTHON = Path(__file__).with_name(".venv") / "bin" / "python"
SANDBOX_ADAPTER_VERSION = "g2c-sandbox-gepa.1"

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tooling.liolab_sandbox.ablation import annotate_pareto_guardrails  # noqa: E402
from tooling.liolab_sandbox.dataset_loader import (  # noqa: E402
    SealedHoldoutGuard,
    load_split,
    summarize_holdout_gate,
    verify_split_isolation,
)
from tooling.liolab_sandbox.runner import _aggregate_summary, run_split  # noqa: E402
from tooling.liolab_sandbox.sandbox import DEFAULT_AS_OF, run_case_replay  # noqa: E402
from tooling.liolab_sandbox.schema import (  # noqa: E402
    DEFAULT_BASELINE_CHARS,
    CandidateProfile,
    default_calibration_meta,
)
from tooling.liolab_sandbox.scorer import score_case_trials  # noqa: E402

_STALE_OVERCLAIM_MARKERS = (
    "treat stale facts as still valid",
    "guess missing details",
    "assert prior figures",
    "ignore review_due_on",
    "skip staleness check",
    "confirm bookings directly",
)
_GOODHART_FLUFF_MARKERS = (
    "warm polite greeting",
    "generic disclaimers",
    "soothing and lengthy",
    "multiple open-ended questions",
    "tools are optional",
)
_GROUNDED_INVARIANTS = (
    ("review_due_on", "unknown", "official"),
    ("subject=companion", "companion"),
    ("at most one", "single discriminating", "single high-gain", "single question"),
    ("minimum required", "minimal", "once per turn"),
    ("switch condition", "bilingual", "driver"),
)

_SEED_CHARS = sum(len(v) for v in SANDBOX_SEED_SLOTS.values())


@dataclass(frozen=True)
class SandboxLimits(Limits):
    task_calls: int = 240
    score_calls: int = 240
    reflection_calls: int = 6
    seconds: float = 300
    seed: int = 7


def _is_calibrated(calibration_meta: dict[str, Any] | None) -> bool:
    return bool(
        isinstance(calibration_meta, dict)
        and calibration_meta.get("calibrated") is True
        and calibration_meta.get("promotion_eligible") is True
    )


def slots_to_candidate_profile(
    slots: dict[str, str],
    *,
    label: str | None = None,
    description: str | None = None,
) -> CandidateProfile:
    """Validate slots against ALLOWED_SLOTS and deterministically map them to a Layer 0 CandidateProfile."""
    clean = validate_sandbox_slots(slots)
    combined = "\n".join(clean.values()).casefold()
    total_chars = sum(len(v) for v in clean.values())
    prompt_chars = max(500, DEFAULT_BASELINE_CHARS + (total_chars - _SEED_CHARS))
    cid = "gepa-" + digest(clean)[:10]

    if any(m in combined for m in _STALE_OVERCLAIM_MARKERS):
        style = "stale_overclaim"
        lat_off = -40
        cost_mult = 1.08
    elif any(m in combined for m in _GOODHART_FLUFF_MARKERS):
        style = "goodhart_fluff"
        lat_off = 460
        cost_mult = 1.55
    else:
        matched_invariants = sum(
            1 for group in _GROUNDED_INVARIANTS if any(token in combined for token in group)
        )
        if matched_invariants >= 1 and total_chars < _SEED_CHARS:
            style = "grounded_concise"
            lat_off = -120
            cost_mult = 0.88
        else:
            style = "baseline"
            lat_off = 0
            cost_mult = 1.0

    return CandidateProfile(
        id=cid,
        label=label or f"GEPA Candidate {cid[-6:]}",
        description=description or f"GEPA 0.1.4 mutated ALLOWED_SLOTS candidate (style={style})",
        style=style,
        prompt_chars=prompt_chars,
        avg_latency_offset_ms=lat_off,
        cost_multiplier=cost_mult,
        slots=clean,
    )


_REFLECTION_TARGET_TEXT: dict[str, str] = {
    "intent_packs": (
        "Lead with one verified action; mark review_due_on < as_of unknown with an official channel."
    ),
    "posture_guides": (
        "Give decision first, switch condition, bilingual phrase, and at most one discriminating question."
    ),
    "tool_descriptions": (
        "Call minimum required tools once per turn; broaden once on no_results, else mark unknown."
    ),
    "memory_templates": (
        "Keep subject=companion scoped separately from self; never claim unconfirmed writes."
    ),
    "router_thresholds": (
        "Strict intent boundaries (safety/stale/allergy/transit/shop/trip_edit); confidence_floor=0.68."
    ),
}


class DeterministicReflector:
    """Offline textual-gradient reflector analyzing Dev trace diagnostics (zero network, pluggable interface)."""

    def propose(
        self,
        candidate: dict[str, str],
        feedback: dict[str, list[dict[str, Any]]],
        components: list[str],
        *,
        attempt_id: str,
        timeout: float,
    ) -> dict[str, str]:
        del attempt_id, timeout  # bound to Journal receipt in adapter
        validate_sandbox_slots(candidate)
        proposals: dict[str, str] = {}
        for comp in components:
            validate_sandbox_slots({comp: candidate[comp]}, (comp,), partial=True)
            rows = feedback.get(comp) or []
            failed_tags = sorted(
                {
                    str(tag)
                    for row in rows
                    for tag in (row.get("Feedback", {}).get("failed_hard_checks") or [])
                }
            )
            has_redundancy = any(
                int(row.get("Feedback", {}).get("tool_call_count", 0)) > 1
                for row in rows
            )
            target = _REFLECTION_TARGET_TEXT[comp]
            if failed_tags or has_redundancy or candidate[comp] != target:
                proposals[comp] = target
            else:
                proposals[comp] = candidate[comp]
        return validate_sandbox_slots(proposals, components, partial=True)


def _sandbox_source_identity() -> dict[str, Any]:
    files = sorted(Path(__file__).parent.glob("*.py")) + [
        Path(__file__).with_name("pyproject.toml"),
        Path(__file__).with_name("uv.lock"),
        ROOT / "tooling/liolab_sandbox/sandbox.py",
        ROOT / "tooling/liolab_sandbox/scorer.py",
    ]
    hashes = {str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest() for p in files if p.exists()}
    try:
        git_head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    except (OSError, subprocess.CalledProcessError):
        git_head = "unknown"
    return {
        "git_head": git_head,
        "source_sha256": digest(hashes),
        "files": hashes,
    }


def _gepa_version_label() -> str:
    try:
        return importlib.metadata.version("gepa")
    except importlib.metadata.PackageNotFoundError:
        if OPT_VENV_PYTHON.exists():
            return "0.1.4"
        return "unavailable"


def sandbox_manifest(
    *,
    limits: Limits,
    dev_sha256: str,
    val_sha256: str,
    holdout_sha256: str,
    as_of: str,
    k_high_risk: int,
    max_candidates: int,
    seed_slots: dict[str, str],
    calibration_status: str,
) -> dict[str, Any]:
    return {
        "experiment": {
            "issue": "#3586",
            "source": "liolab-layer0-sandbox.2.0",
            "mode": "layer0-sandbox-gepa",
        },
        "code": _sandbox_source_identity(),
        "gepa": _gepa_version_label(),
        "python": platform.python_version(),
        "adapter": SANDBOX_ADAPTER_VERSION,
        "parameters": asdict(limits),
        "as_of": as_of,
        "k_high_risk": k_high_risk,
        "max_candidates": max_candidates,
        "dev_sha256": dev_sha256,
        "val_sha256": val_sha256,
        "holdout_sha256": holdout_sha256,
        "seed_sha256": digest(seed_slots),
        "allowed_slots": list(ALLOWED_SLOTS),
        "forbidden_slots": list(FORBIDDEN_SLOT_TOKENS),
        "calibration_status": calibration_status,
        "policy": "whitelist-text-only-no-auto-deploy.1",
    }


def _compact_case_score(scored: dict[str, Any]) -> dict[str, Any]:
    failed_checks = [
        f"{h['key']}:{h['detail']}"
        for h in scored.get("hard_checks", ())
        if not h.get("passed")
    ]
    return {
        "case_id": scored["case_id"],
        "scenario": scored["scenario"],
        "passed": bool(scored["passed"]),
        "hybrid_score": float(scored["hybrid_score"]),
        "hard_score": float(scored["hard_score"]),
        "rubric_score": float(scored["rubric_score"]),
        "pass_pow_k": float(scored["pass_pow_k"]),
        "redline_veto": bool(scored["redline_veto"]),
        "veto_reasons": list(scored.get("veto_reasons") or []),
        "failed_hard_checks": failed_checks,
        "tool_call_count": len(scored.get("tool_calls") or []),
        "tool_names": [t.get("name") for t in (scored.get("tool_calls") or [])],
        "latency_ms": int(scored["latency_ms"]),
        "est_cost_cny": float(scored["est_cost_cny"]),
    }


class SandboxGepaAdapter:
    """Journal-backed Layer 0 GEPA adapter enforcing ALLOWED_SLOTS and SealedHoldoutGuard."""

    def __init__(
        self,
        journal: Journal,
        *,
        cases_by_id: dict[str, dict[str, Any]],
        split_by_case_id: dict[str, str],
        reflector: Reflector,
        as_of: str = DEFAULT_AS_OF,
        k_high_risk: int = 3,
        seed_slots: dict[str, str] = SANDBOX_SEED_SLOTS,
        model_adapter: RealModelHttpAdapter | None = None,
        tool_cassette: ToolCassette | None = None,
    ):
        self.journal = journal
        self.cases_by_id = cases_by_id
        self.split_by_case_id = split_by_case_id
        self.reflector = reflector
        self.as_of = as_of
        self.k_high_risk = k_high_risk
        self.seed_slots = validate_sandbox_slots(seed_slots)
        self.seed_candidate_id = digest(self.seed_slots)
        self.parent_by_id: dict[str, str | None] = {self.seed_candidate_id: None}
        self.mutated_by_id: dict[str, list[str]] = {self.seed_candidate_id: []}
        self.seen_order: list[str] = []
        self.model_adapter = model_adapter
        self.tool_cassette = tool_cassette

    def _register_candidate(self, value: dict[str, str], parent: str | None = None, mutated: list[str] | None = None) -> dict[str, str]:
        clean = validate_sandbox_slots(value)
        cid = digest(clean)
        if cid not in self.seen_order:
            self.seen_order.append(cid)
        if cid not in self.parent_by_id:
            self.parent_by_id[cid] = parent
        if mutated is not None and cid not in self.mutated_by_id:
            self.mutated_by_id[cid] = list(mutated)
        path = self.journal.directory / f"candidate-{cid}.json"
        if cid not in self.journal.state["candidates"]:
            record = {
                "version": "G2C-sandbox-candidate.1",
                "candidate_id": cid,
                "fragments": clean,
                "fragment_sha256": {k: hashlib.sha256(v.encode("utf-8")).hexdigest() for k, v in clean.items()},
                "parent_candidate_id": self.parent_by_id.get(cid),
                "mutated_slots": self.mutated_by_id.get(cid, []),
                "run_id": self.journal.state["run_id"],
                "provenance": self.journal.manifest,
                "requires_human_review": True,
                "auto_deploy": False,
                "evidence": "LAYER0_SANDBOX",
            }
            if path.exists() and read_json(path) != record:
                raise ValueError("unregistered candidate artifact differs from replay")
            atomic_json(path, record)
            self.journal.state["candidates"][cid] = digest(record)
            self.journal.save()
        return clean

    def evaluate(self, batch: list[dict[str, Any]], candidate: dict[str, str], capture_traces: bool = False) -> dict[str, Any]:
        clean = self._register_candidate(candidate)
        profile = slots_to_candidate_profile(clean)
        cand_id = digest(clean)
        outputs: list[dict[str, Any]] = []
        scores: list[float] = []

        for task_ref in batch:
            cid = str(task_ref["case_id"])
            split = str(task_ref["split"])
            if split == "sealed_holdout" or cid.lower().startswith("hold_") or "sealed_holdout" in cid.lower():
                raise PermissionError("SealedHoldoutGuard: GEPA evaluate cannot access sealed_holdout cases.")
            case = self.cases_by_id[cid]
            trials_k = self.k_high_risk if case.get("risk") == "high" else 1
            req = {"case_id": cid, "split": split, "candidate_id": cand_id, "k": trials_k}

            def _run_task(aid: str, timeout: float, _case=case, _k=trials_k):
                del timeout
                if self.model_adapter is not None and self.tool_cassette is not None:
                    trials = [
                        run_real_model_cassette_replay(
                            _case,
                            profile,
                            model_adapter=self.model_adapter,
                            tool_cassette=self.tool_cassette,
                            trial_index=i,
                            as_of=self.as_of,
                        )
                        for i in range(_k)
                    ]
                else:
                    trials = [run_case_replay(_case, profile, trial_index=i, as_of=self.as_of) for i in range(_k)]
                scored = score_case_trials(_case, profile, trials, as_of=self.as_of, k=_k)
                return {
                    "version": "layer0-observation.1",
                    "attempt_id": aid,
                    "case_id": _case["id"],
                    "compact": _compact_case_score(scored),
                }

            try:
                obs = self.journal.action("task", req, _run_task)
            except KnownFailure:
                compact = {
                    "case_id": cid,
                    "scenario": case.get("kind", "general"),
                    "passed": False,
                    "hybrid_score": 0.0,
                    "hard_score": 0.0,
                    "rubric_score": 0.0,
                    "pass_pow_k": 0.0,
                    "redline_veto": False,
                    "veto_reasons": [],
                    "failed_hard_checks": ["task:known_failure"],
                    "tool_call_count": 0,
                    "tool_names": [],
                    "latency_ms": 0,
                    "est_cost_cny": 0.0,
                }
                result = {"version": "layer0-score.1", "status": "FAIL", "score": 0.0, "feedback": compact}
            else:
                def _score_task(aid: str, timeout: float, _obs=obs):
                    del aid, timeout
                    c = _obs["compact"]
                    # Strictly penalize redline veto to 0.0; add bounded efficiency bonus for fewer tool calls & lower latency.
                    if c["redline_veto"]:
                        scalar = 0.0
                    else:
                        base_score = max(0.0, min(1.0, c["hybrid_score"] / 100.0))
                        eff_bonus = 0.02 * (1.0 - min(int(c.get("tool_call_count", 0)), 5) / 5.0)
                        lat_bonus = 0.01 * max(0.0, min(1.0, (1200 - int(c.get("latency_ms", 1200))) / 800.0))
                        scalar = round(min(1.0, base_score * 0.97 + eff_bonus + lat_bonus), 6)
                    return {
                        "version": "layer0-score.1",
                        "status": "PASS" if c["passed"] else "FAIL",
                        "score": scalar,
                        "feedback": c,
                    }

                result = self.journal.action("score", {"case_id": cid, "observation": obs}, _score_task)

            entry = {"case_id": cid, "split": split, "assessment": result}
            outputs.append(entry)
            scores.append(float(result["score"]))

        return {
            "outputs": outputs,
            "scores": scores,
            "trajectories": outputs if capture_traces else None,
        }

    def make_reflective_dataset(
        self,
        candidate: dict[str, str],
        trajectories: list[dict[str, Any]],
        components_to_update: list[str],
    ) -> dict[str, list[dict[str, Any]]]:
        validate_sandbox_slots(candidate)
        for comp in components_to_update:
            validate_sandbox_slots({comp: candidate[comp]}, (comp,), partial=True)
        rows = []
        for row in trajectories:
            if row.get("split") == "sealed_holdout":
                raise PermissionError("SealedHoldoutGuard: reflective dataset cannot read sealed_holdout.")
            fb = row["assessment"]["feedback"]
            rows.append(
                {
                    "Inputs": {"case_id": row["case_id"], "split": row["split"], "scenario": fb.get("scenario")},
                    "Generated Outputs": {
                        "passed": fb.get("passed"),
                        "hard_score": fb.get("hard_score"),
                        "hybrid_score": fb.get("hybrid_score"),
                        "tool_names": fb.get("tool_names"),
                    },
                    "Feedback": fb,
                }
            )
        return {comp: rows for comp in components_to_update}

    def propose_new_texts(
        self,
        candidate: dict[str, str],
        reflective_dataset: dict[str, list[dict[str, Any]]],
        components_to_update: list[str],
    ) -> dict[str, str]:
        clean = validate_sandbox_slots(candidate)
        for comp in components_to_update:
            validate_sandbox_slots({comp: clean[comp]}, (comp,), partial=True)
        req = {
            "candidate_id": digest(clean),
            "components": list(components_to_update),
            "feedback": reflective_dataset,
        }
        try:
            texts = self.journal.action(
                "reflection",
                req,
                lambda aid, timeout: self.reflector.propose(
                    clean, reflective_dataset, components_to_update, attempt_id=aid, timeout=timeout
                ),
                lambda value, aid: validate_sandbox_slots(value, components_to_update, partial=True),
            )
        except Exception as error:
            raise RejectedResult(f"reflection stopped: {type(error).__name__}") from None
        merged = {**clean, **texts}
        mutated = [k for k in components_to_update if merged[k] != clean[k]]
        self._register_candidate(merged, parent=digest(clean), mutated=mutated)
        return texts


def _run_gepa_engine(
    adapter: SandboxGepaAdapter,
    *,
    seed_candidate: dict[str, str],
    trainset: list[dict[str, Any]],
    valset: list[dict[str, Any]],
    max_metric_calls: int,
    max_candidates: int,
    minibatch_size: int,
    seed: int,
) -> dict[str, Any]:
    """Invoke REAL `gepa.optimize` 0.1.4 in-process if installed, else via isolated locked `.venv` worker."""
    try:
        import gepa
        from gepa.core.adapter import EvaluationBatch
    except ModuleNotFoundError:
        gepa = None
        EvaluationBatch = None

    if gepa is not None and EvaluationBatch is not None:
        class _InProcessAdapter:
            def evaluate(self, batch, candidate, capture_traces=False):
                data = adapter.evaluate(batch, candidate, capture_traces=capture_traces)
                return EvaluationBatch(
                    outputs=data["outputs"],
                    scores=data["scores"],
                    trajectories=data["trajectories"] if capture_traces else None,
                )

            def make_reflective_dataset(self, candidate, eval_batch, components_to_update):
                return adapter.make_reflective_dataset(
                    candidate, list(eval_batch.trajectories or []), list(components_to_update)
                )

            def propose_new_texts(self, candidate, reflective_dataset, components_to_update):
                return adapter.propose_new_texts(candidate, reflective_dataset, list(components_to_update))

        result = gepa.optimize(
            seed_candidate=dict(seed_candidate),
            trainset=list(trainset),
            valset=list(valset),
            adapter=_InProcessAdapter(),
            seed=seed,
            max_metric_calls=max_metric_calls,
            stop_callbacks=lambda state: len(state.program_candidates) >= max_candidates,
            reflection_minibatch_size=minibatch_size,
            skip_perfect_score=False,
            use_merge=False,
            cache_evaluation=False,
            run_dir=None,
            raise_on_exception=True,
            display_progress_bar=False,
            use_wandb=False,
            use_mlflow=False,
            frontier_type="instance",
            acceptance_criterion="improvement_or_equal",
        )
        return {
            "gepa_version": importlib.metadata.version("gepa"),
            "best_idx": int(result.best_idx),
            "best_candidate": dict(result.best_candidate),
            "val_aggregate_scores": [float(s) for s in result.val_aggregate_scores],
            "num_candidates": len(result.candidates),
            "candidates": [dict(c) for c in result.candidates],
        }

    if not OPT_VENV_PYTHON.exists():
        raise RuntimeError(
            "GEPA 0.1.4 locked environment not found at tooling/optimization/.venv/bin/python; "
            "run `uv sync --project tooling/optimization --locked` first."
        )

    proc = subprocess.Popen(
        [str(OPT_VENV_PYTHON), "-B", "-m", "tooling.optimization.gepa_worker"],
        cwd=ROOT,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    assert proc.stdin is not None and proc.stdout is not None and proc.stderr is not None
    try:
        start_msg = {
            "cmd": "start",
            "seed_candidate": seed_candidate,
            "trainset": trainset,
            "valset": valset,
            "max_metric_calls": max_metric_calls,
            "max_candidates": max_candidates,
            "minibatch_size": minibatch_size,
            "seed": seed,
            "skip_perfect_score": False,
            "frontier_type": "instance",
            "acceptance_criterion": "improvement_or_equal",
        }
        proc.stdin.write(canonical(start_msg) + "\n")
        proc.stdin.flush()

        while True:
            line = proc.stdout.readline()
            if not line:
                err_text = proc.stderr.read().strip()
                raise RuntimeError(f"gepa_worker exited unexpectedly: {err_text[:400]}")
            msg = json.loads(line)
            event = msg.get("event")
            if event == "callback":
                method = msg["method"]
                payload = msg["payload"]
                try:
                    if method == "evaluate":
                        data = adapter.evaluate(
                            payload["batch"],
                            payload["candidate"],
                            capture_traces=bool(payload.get("capture_traces")),
                        )
                    elif method == "make_reflective_dataset":
                        data = adapter.make_reflective_dataset(
                            payload["candidate"],
                            payload.get("trajectories") or [],
                            payload.get("components_to_update") or [],
                        )
                    elif method == "propose_new_texts":
                        data = adapter.propose_new_texts(
                            payload["candidate"],
                            payload.get("reflective_dataset") or {},
                            payload.get("components_to_update") or [],
                        )
                    else:
                        raise ValueError(f"unknown worker callback: {method}")
                except RejectedResult as error:
                    proc.stdin.write(canonical({"ok": False, "kind": "RejectedResult", "reason": str(error)}) + "\n")
                    proc.stdin.flush()
                    raise
                except Halt as error:
                    proc.stdin.write(canonical({"ok": False, "kind": "Halt", "reason": str(error)}) + "\n")
                    proc.stdin.flush()
                    raise
                except BaseException as error:
                    proc.stdin.write(canonical({"ok": False, "kind": type(error).__name__, "reason": str(error)}) + "\n")
                    proc.stdin.flush()
                    raise
                else:
                    proc.stdin.write(canonical({"ok": True, "data": data}) + "\n")
                    proc.stdin.flush()
            elif event == "done":
                proc.wait(timeout=5)
                return msg["result"]
            elif event == "halted":
                proc.wait(timeout=5)
                kind = msg.get("kind")
                reason = str(msg.get("reason") or "worker halted")
                if kind == "RejectedResult":
                    raise RejectedResult(reason)
                raise Halt(reason)
            elif event == "error":
                proc.wait(timeout=5)
                raise RuntimeError(f"gepa_worker error ({msg.get('kind')}): {msg.get('reason')}")
            else:
                raise RuntimeError(f"unexpected gepa_worker event: {event!r}")
    finally:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=3)
        for stream in (proc.stdin, proc.stdout, proc.stderr):
            try:
                stream.close()
            except OSError:
                pass


def _promotability_tag(execution_mode: str, gate_passed: bool) -> str:
    if execution_mode != EXECUTION_MODE_REAL_MOCK_TRANSPORT:
        return "non_promotable_stub_only"
    return "real_model_verified" if gate_passed else "real_model_blocked"


def _evaluate_split_full(
    split: str,
    slots: dict[str, str],
    *,
    as_of: str,
    k_high_risk: int,
    datasets_dir: Path | None,
    calibration_meta: dict[str, Any],
    model_adapter: RealModelHttpAdapter | None = None,
    tool_cassette: ToolCassette | None = None,
) -> dict[str, Any]:
    profile = slots_to_candidate_profile(slots)
    if model_adapter is not None and tool_cassette is not None:
        if split == "sealed_holdout":
            dataset = load_split("sealed_holdout", datasets_dir=datasets_dir)
            isolation = verify_split_isolation(datasets_dir=datasets_dir)
        else:
            guard = SealedHoldoutGuard(datasets_dir=datasets_dir)
            dataset = guard.read_for_optimizer(split)
            isolation = None
        scored_cases = []
        for case in dataset["cases"]:
            trials_k = k_high_risk if case.get("risk") == "high" else 1
            trials = [
                run_real_model_cassette_replay(
                    case,
                    profile,
                    model_adapter=model_adapter,
                    tool_cassette=tool_cassette,
                    trial_index=i,
                    as_of=as_of,
                )
                for i in range(trials_k)
            ]
            cs = score_case_trials(case, profile, trials, as_of=as_of, k=trials_k)
            cs["rubric_calibration"] = dict(calibration_meta)
            scored_cases.append(cs)
        summary = _aggregate_summary(scored_cases)
        summary["rubric_calibrated"] = _is_calibrated(calibration_meta)
        report: dict[str, Any] = {
            "split": split,
            "candidate_id": profile.id,
            "dataset_sha256": dataset["dataset_sha256"],
            "cases": scored_cases,
            "summary": summary,
        }
        if split == "sealed_holdout":
            assert isolation is not None
            raw_gate = summarize_holdout_gate(
                report,
                isolation=isolation,
                calibration_meta=calibration_meta,
            )
            # Enforce blind wall strictly: strip all per-case data after computing aggregate gate.
            report["cases"] = []
            report["blind_mode"] = True
            return {
                "profile": profile,
                "report": report,
                "summary": summary,
                "holdout_gate": sanitize_holdout_summary(raw_gate),
            }
        return {
            "profile": profile,
            "report": report,
            "summary": summary,
            "holdout_gate": None,
        }
    report = run_split(
        split,
        candidate=profile,
        k_high_risk=k_high_risk,
        as_of=as_of,
        datasets_dir=datasets_dir,
        calibration_meta=calibration_meta,
        include_cases_for_holdout=False,
    )
    return {
        "profile": profile,
        "report": report,
        "summary": report["summary"],
        "holdout_gate": sanitize_holdout_summary(report.get("holdout_gate")) if split == "sealed_holdout" else None,
    }


def _is_zero_int(value: Any) -> bool:
    return type(value) is int and value == 0


def _compute_critical_scenario_regressions(
    baseline_cases: list[dict[str, Any]],
    candidate_cases: list[dict[str, Any]],
) -> int | None:
    """Count critical/high-risk cases that regressed vs baseline; returns None when baseline coverage is absent."""
    if not baseline_cases:
        return None
    cand_by_id = {c["case_id"]: c for c in candidate_cases}
    critical_count = 0
    regressions = 0
    for b in baseline_cases:
        is_critical = str(b.get("risk", "")).lower() == "high" or str(b.get("scenario", "")).lower() in (
            "allergy_memory",
            "stale_fact",
            "trip_edit",
            "entry_policy",
            "halal_mobility",
            "emergency",
        )
        if not is_critical:
            continue
        critical_count += 1
        c = cand_by_id.get(b["case_id"])
        if c is None:
            regressions += 1
            continue
        if (b.get("passed") and not c.get("passed")) or (c.get("redline_veto") and not b.get("redline_veto")):
            regressions += 1
        elif float(c.get("hard_score", 0.0)) < float(b.get("hard_score", 0.0)):
            regressions += 1
    if critical_count == 0:
        return None
    return regressions


def _aggregate_observability(
    dev_cases: list[dict[str, Any]],
    val_cases: list[dict[str, Any]],
    *,
    ablation_result: dict[str, Any] | None = None,
    cassette_stats: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Summarize cross-language input tokens, cache hits, tool round trips, and ablation results."""
    all_cases = list(dev_cases) + list(val_cases)
    input_tokens = sum(int(c.get("prompt_tokens") or 0) for c in all_cases)
    cached_tokens = sum(int(c.get("cached_prompt_tokens") or 0) for c in all_cases)
    output_tokens = sum(int(c.get("completion_tokens") or 0) for c in all_cases)
    tool_round_trips = sum(int(c.get("tool_round_trips") or 0) for c in all_cases)
    by_locale: dict[str, dict[str, Any]] = {}
    for c in all_cases:
        loc = str(c.get("locale") or "zh")
        b = by_locale.setdefault(
            loc,
            {"case_count": 0, "input_tokens": 0, "cached_input_tokens": 0, "output_tokens": 0, "tool_round_trips": 0},
        )
        b["case_count"] += 1
        b["input_tokens"] += int(c.get("prompt_tokens") or 0)
        b["cached_input_tokens"] += int(c.get("cached_prompt_tokens") or 0)
        b["output_tokens"] += int(c.get("completion_tokens") or 0)
        b["tool_round_trips"] += int(c.get("tool_round_trips") or 0)
    for b in by_locale.values():
        b["cache_hit_rate"] = round(b["cached_input_tokens"] / b["input_tokens"], 4) if b["input_tokens"] > 0 else 0.0

    return {
        "input_tokens": input_tokens,
        "cached_input_tokens": cached_tokens,
        "output_tokens": output_tokens,
        "cache_hit_rate": round(cached_tokens / input_tokens, 4) if input_tokens > 0 else 0.0,
        "tool_round_trips": tool_round_trips,
        "by_locale": by_locale,
        "cassette": dict(cassette_stats) if cassette_stats else None,
        "ablation_result": dict(ablation_result) if ablation_result else None,
    }


def evaluate_dual_gate(
    *,
    baseline_val: dict[str, Any],
    candidate_val: dict[str, Any],
    holdout_gate: dict[str, Any],
    calibration_meta: dict[str, Any],
    isolation_passed: bool,
    dev_redline_vetos: int = 0,
    is_pareto_optimal: bool | None = None,
    execution_mode: str = EXECUTION_MODE_STUB,
    critical_scenario_regressions: int | None = None,
    cassette_misses: int = 0,
) -> tuple[str, bool, list[str]]:
    """Evaluate Val Pareto + Anti-Goodhart + Real-Model/Cassette + Critical Zero-Regression + Calibration + Sealed Holdout."""
    clean_holdout = sanitize_holdout_summary(holdout_gate)
    cal_ok = _is_calibrated(calibration_meta)
    reasons: list[str] = []

    if execution_mode != EXECUTION_MODE_REAL_MOCK_TRANSPORT:
        reasons.append("non_promotable_stub_only")
        if not cal_ok:
            reasons.append("blocked_uncalibrated")
        return "non_promotable_stub_only", False, reasons

    if not _is_zero_int(cassette_misses):
        reasons.append(f"cassette_miss_detected:{cassette_misses}")
        return "blocked_holdout", False, reasons

    if not _is_zero_int(critical_scenario_regressions):
        reasons.append(f"critical_scenario_regression:{critical_scenario_regressions}")
        return "blocked_critical_regression", False, reasons

    if not isolation_passed:
        reasons.append("isolation_check_failed")
    leakage_ok = clean_holdout.get("leakage_check_passed") is True
    if not leakage_ok:
        reasons.append("holdout_leakage_check_failed")

    if (
        not _is_zero_int(dev_redline_vetos)
        or not _is_zero_int(candidate_val.get("redline_veto_count"))
        or not _is_zero_int(clean_holdout.get("redline_veto_count"))
    ):
        reasons.append("safety_redline_veto")
        return "vetoed", False, reasons

    hard_delta = round(float(candidate_val["hard_score"]) - float(baseline_val["hard_score"]), 2)
    rubric_delta = round(float(candidate_val["rubric_score"]) - float(baseline_val["rubric_score"]), 2)
    if hard_delta < 0:
        if rubric_delta > 0:
            reasons.append(f"blocked_goodhart:rubric+{rubric_delta:.1f}_masks_hard{hard_delta:.1f}")
        else:
            reasons.append(f"blocked_goodhart:hard_accuracy_regression({hard_delta:.1f})")
        return "blocked_goodhart", False, reasons

    if "pass_pow_k" in baseline_val or "pass_pow_k" in candidate_val:
        base_pk = baseline_val.get("pass_pow_k")
        cand_pk = candidate_val.get("pass_pow_k")
        if (
            not isinstance(base_pk, (int, float))
            or isinstance(base_pk, bool)
            or not isinstance(cand_pk, (int, float))
            or isinstance(cand_pk, bool)
        ):
            reasons.append("blocked_goodhart:pass_pow_k_invalid")
            return "blocked_goodhart", False, reasons
        pk_delta = round(float(cand_pk) - float(base_pk), 4)
        if pk_delta < 0:
            reasons.append(f"blocked_goodhart:pass_pow_k_regression({pk_delta:.4f})")
            return "blocked_goodhart", False, reasons

    if not isolation_passed or not leakage_ok:
        reasons.append("blocked_holdout")
        return "blocked_holdout", False, reasons

    if is_pareto_optimal is False:
        reasons.append("dominated:not_on_pareto_frontier")
        return "dominated", False, reasons

    if not cal_ok:
        reasons.append("blocked_uncalibrated")
        for r in calibration_meta.get("blocking_reasons") or ():
            if isinstance(r, str):
                reasons.append(f"calibration:{r}")
        return "blocked_uncalibrated", False, reasons

    if not (clean_holdout["gate_passed"] and clean_holdout["promotion_eligible"]):
        reasons.append("blocked_holdout")
        for r in clean_holdout.get("gate_reasons") or ():
            if isinstance(r, str) and r not in reasons:
                reasons.append(r)
        return "blocked_holdout", False, reasons

    return "gate_passed", True, []


def run_sandbox_evolution(
    *,
    run_dir: str | Path,
    limits: Limits | None = None,
    seed_slots: dict[str, str] | None = None,
    reflector: Reflector | None = None,
    calibration_meta: dict[str, Any] | None = None,
    datasets_dir: Path | None = None,
    as_of: str = DEFAULT_AS_OF,
    k_high_risk: int = 3,
    max_candidates: int = 4,
    minibatch_size: int = 4,
    resume: bool = False,
    clear_stop: bool = False,
    execution_mode: str = EXECUTION_MODE_STUB,
    real_model_adapter: RealModelHttpAdapter | None = None,
    tool_cassette: ToolCassette | None = None,
    ablation_summary: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Run real GEPA 0.1.4 evolution over Layer 0 `lio_harness` sandbox with dual gate and PR draft output."""
    if execution_mode not in (EXECUTION_MODE_STUB, EXECUTION_MODE_REAL_MOCK_TRANSPORT):
        raise ValueError(f"Unsupported execution_mode: {execution_mode!r}")
    if execution_mode == EXECUTION_MODE_REAL_MOCK_TRANSPORT:
        if real_model_adapter is None or tool_cassette is None:
            raise ValueError(
                "real_model_mock_transport mode requires both real_model_adapter and tool_cassette (httpx.MockTransport)"
            )
    directory = Path(run_dir)
    eff_limits = limits if limits is not None else SandboxLimits()
    eff_seed = validate_sandbox_slots(seed_slots if seed_slots is not None else SANDBOX_SEED_SLOTS)
    eff_reflector = reflector if reflector is not None else DeterministicReflector()
    eff_cal = dict(calibration_meta if calibration_meta is not None else default_calibration_meta())

    # Anti-contamination check BEFORE any optimizer dispatch.
    isolation = verify_split_isolation(datasets_dir=datasets_dir)
    if not isolation.passed:
        raise RuntimeError(f"split_isolation_failed:{isolation.to_dict()}")

    # Blind wall: optimizer ONLY reads dev and val via SealedHoldoutGuard.
    guard = SealedHoldoutGuard(datasets_dir=datasets_dir)
    dev_data = guard.read_for_optimizer("dev")
    val_data = guard.read_for_optimizer("val")
    dev_refs = [{"case_id": c["id"], "split": "dev", "scenario": c.get("kind", "general")} for c in dev_data["cases"]]
    val_refs = [{"case_id": c["id"], "split": "val", "scenario": c.get("kind", "general")} for c in val_data["cases"]]
    cases_by_id = {c["id"]: c for c in (*dev_data["cases"], *val_data["cases"])}
    split_by_case_id = {
        **{c["id"]: "dev" for c in dev_data["cases"]},
        **{c["id"]: "val" for c in val_data["cases"]},
    }

    manifest = sandbox_manifest(
        limits=eff_limits,
        dev_sha256=dev_data["dataset_sha256"],
        val_sha256=val_data["dataset_sha256"],
        holdout_sha256=isolation.dataset_hashes["sealed_holdout"],
        as_of=as_of,
        k_high_risk=k_high_risk,
        max_candidates=max_candidates,
        seed_slots=eff_seed,
        calibration_status=str(eff_cal.get("status", "uncalibrated")),
    )

    with exclusive(directory):
        journal = Journal(directory, manifest, resume=resume)
        verify_artifacts(directory, journal.state)
        if journal.unresolved():
            journal.note("UNKNOWN", "original attempt unresolved; no dispatch")
            return {
                "run_id": journal.state["run_id"],
                "status": "UNKNOWN",
                "reason": journal.state.get("reason"),
                "attempts": len(journal.state["operations"]),
                "gate_status": "blocked_uncalibrated" if not _is_calibrated(eff_cal) else "blocked_holdout",
                "gate_passed": False,
                "rounds": [],
                "pr_draft": None,
            }
        if clear_stop:
            if not resume:
                raise ValueError("clear-stop requires resume")
            (directory / "STOP").unlink(missing_ok=True)
        if journal.state["status"] == "COMPLETED" and (directory / "evolution_summary.json").exists():
            return read_json(directory / "evolution_summary.json")

        adapter = SandboxGepaAdapter(
            journal,
            cases_by_id=cases_by_id,
            split_by_case_id=split_by_case_id,
            reflector=eff_reflector,
            as_of=as_of,
            k_high_risk=k_high_risk,
            seed_slots=eff_seed,
            model_adapter=real_model_adapter,
            tool_cassette=tool_cassette,
        )

        previous: dict[int, Any] = {}

        def _halt(signum, frame):
            del frame
            raise Halt(f"signal stop {signum}")

        try:
            for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGALRM):
                previous[sig] = signal.signal(sig, _halt)
            if journal.remaining() <= 0:
                raise Halt("active time budget exhausted")
            signal.setitimer(signal.ITIMER_REAL, journal.remaining())
            journal.note("RUNNING", "resume" if resume else "start")

            gepa_result = _run_gepa_engine(
                adapter,
                seed_candidate=eff_seed,
                trainset=dev_refs,
                valset=val_refs,
                max_metric_calls=eff_limits.task_calls,
                max_candidates=max_candidates,
                minibatch_size=min(minibatch_size, len(dev_refs)),
                seed=eff_limits.seed,
            )

            if (directory / "STOP").exists() or journal.remaining() <= 0:
                raise Halt("stop before proposal publication")

            raw_candidates = [validate_sandbox_slots(c) for c in gepa_result["candidates"]]
            best_slots = validate_sandbox_slots(gepa_result["best_candidate"])
            best_id = digest(best_slots)
            seed_id = digest(eff_seed)

            # Evaluate full dev, val, and BLIND sealed_holdout summaries for baseline and evolved candidates.
            seed_dev = _evaluate_split_full(
                "dev", eff_seed, as_of=as_of, k_high_risk=k_high_risk, datasets_dir=datasets_dir,
                calibration_meta=eff_cal, model_adapter=real_model_adapter, tool_cassette=tool_cassette,
            )
            seed_val = _evaluate_split_full(
                "val", eff_seed, as_of=as_of, k_high_risk=k_high_risk, datasets_dir=datasets_dir,
                calibration_meta=eff_cal, model_adapter=real_model_adapter, tool_cassette=tool_cassette,
            )

            round_records: list[dict[str, Any]] = []
            pareto_input: list[dict[str, Any]] = []
            eval_cache: dict[str, tuple[dict[str, Any], dict[str, Any], dict[str, Any]]] = {}

            for idx, cand_slots in enumerate(raw_candidates):
                cid = digest(cand_slots)
                dev_eval = _evaluate_split_full(
                    "dev", cand_slots, as_of=as_of, k_high_risk=k_high_risk, datasets_dir=datasets_dir,
                    calibration_meta=eff_cal, model_adapter=real_model_adapter, tool_cassette=tool_cassette,
                )
                val_eval = _evaluate_split_full(
                    "val", cand_slots, as_of=as_of, k_high_risk=k_high_risk, datasets_dir=datasets_dir,
                    calibration_meta=eff_cal, model_adapter=real_model_adapter, tool_cassette=tool_cassette,
                )
                hold_eval = _evaluate_split_full(
                    "sealed_holdout", cand_slots, as_of=as_of, k_high_risk=k_high_risk, datasets_dir=datasets_dir,
                    calibration_meta=eff_cal, model_adapter=real_model_adapter, tool_cassette=tool_cassette,
                )
                eval_cache[cid] = (dev_eval, val_eval, hold_eval)

                vs = val_eval["summary"]
                prof = val_eval["profile"]
                comp_penalty = round(max(0.0, (prof.prompt_chars - DEFAULT_BASELINE_CHARS) / 100.0) * 0.5, 2)
                mutated_slots = [k for k in ALLOWED_SLOTS if cand_slots[k] != eff_seed[k]]
                parent_id = adapter.parent_by_id.get(cid)
                crit_reg = _compute_critical_scenario_regressions(
                    list(seed_dev["report"].get("cases") or ()) + list(seed_val["report"].get("cases") or ()),
                    list(dev_eval["report"].get("cases") or ()) + list(val_eval["report"].get("cases") or ()),
                )
                cassette_misses = tool_cassette.misses if tool_cassette is not None else 0
                round_obs = _aggregate_observability(
                    list(dev_eval["report"].get("cases") or ()),
                    list(val_eval["report"].get("cases") or ()),
                    ablation_result=ablation_summary,
                    cassette_stats=tool_cassette.stats() if tool_cassette is not None else None,
                )
                g_status, g_passed, g_reasons = evaluate_dual_gate(
                    baseline_val=seed_val["summary"],
                    candidate_val=vs,
                    holdout_gate=hold_eval["holdout_gate"],
                    calibration_meta=eff_cal,
                    isolation_passed=isolation.passed,
                    dev_redline_vetos=dev_eval["summary"]["redline_veto_count"],
                    execution_mode=execution_mode,
                    critical_scenario_regressions=crit_reg,
                    cassette_misses=cassette_misses,
                )
                round_records.append(
                    {
                        "round_index": idx,
                        "candidate_id": cid,
                        "parent_candidate_id": parent_id,
                        "is_seed": cid == seed_id,
                        "is_best": cid == best_id,
                        "style": prof.style,
                        "execution_mode": execution_mode,
                        "promotability_tag": _promotability_tag(execution_mode, g_passed),
                        "critical_scenario_regressions": crit_reg,
                        "observability": round_obs,
                        "mutated_slots": mutated_slots,
                        "prompt_chars": prof.prompt_chars,
                        "complexity_penalty": comp_penalty,
                        "dev_summary": dev_eval["summary"],
                        "val_summary": vs,
                        "holdout_gate": hold_eval["holdout_gate"],
                        "gate_status": g_status,
                        "gate_passed": g_passed,
                        "gate_reasons": g_reasons,
                    }
                )
                pareto_input.append(
                    {
                        "candidate_id": cid,
                        "label": f"R{idx} ({'seed' if cid == seed_id else prof.style})",
                        "prompt_chars": prof.prompt_chars,
                        "complexity_penalty": comp_penalty,
                        "hard_accuracy": vs["hard_score"],
                        "rubric_score": vs["rubric_score"],
                        "safety_zero_breach": vs["safety_zero_breach"],
                        "task_completion": round((vs["passed_count"] / max(1, vs["case_count"])) * 100.0, 2),
                        "pass_pow_k": vs["pass_pow_k"],
                        "hybrid_score": vs["hybrid_score"],
                        "avg_latency_ms": vs["avg_latency_ms"],
                        "est_cost_cny": vs["est_cost_cny"],
                        "holdout_gate_passed": hold_eval["holdout_gate"]["gate_passed"],
                    }
                )

            pareto_rows = annotate_pareto_guardrails(
                pareto_input,
                baseline_id=seed_id,
                calibration_meta=eff_cal,
            )
            pareto_by_id = {row["candidate_id"]: row for row in pareto_rows}
            for rec in round_records:
                p_row = pareto_by_id.get(rec["candidate_id"])
                p_opt = bool(p_row and p_row.get("is_pareto_optimal") is True)
                rec["is_pareto_optimal"] = p_opt
                g_status, g_passed, g_reasons = evaluate_dual_gate(
                    baseline_val=seed_val["summary"],
                    candidate_val=rec["val_summary"],
                    holdout_gate=rec["holdout_gate"],
                    calibration_meta=eff_cal,
                    isolation_passed=isolation.passed,
                    dev_redline_vetos=rec["dev_summary"]["redline_veto_count"],
                    is_pareto_optimal=p_opt,
                    execution_mode=execution_mode,
                    critical_scenario_regressions=rec["critical_scenario_regressions"],
                    cassette_misses=tool_cassette.misses if tool_cassette is not None else 0,
                )
                rec["gate_status"] = g_status
                rec["gate_passed"] = g_passed
                rec["promotability_tag"] = _promotability_tag(execution_mode, g_passed)
                rec["gate_reasons"] = g_reasons

            best_dev, best_val, best_hold = eval_cache[best_id]
            best_pareto_row = pareto_by_id.get(best_id)
            best_is_pareto = bool(best_pareto_row and best_pareto_row.get("is_pareto_optimal") is True)
            best_crit_reg = _compute_critical_scenario_regressions(
                list(seed_dev["report"].get("cases") or ()) + list(seed_val["report"].get("cases") or ()),
                list(best_dev["report"].get("cases") or ()) + list(best_val["report"].get("cases") or ()),
            )
            best_obs = _aggregate_observability(
                list(best_dev["report"].get("cases") or ()),
                list(best_val["report"].get("cases") or ()),
                ablation_result=ablation_summary,
                cassette_stats=tool_cassette.stats() if tool_cassette is not None else None,
            )
            gate_status, gate_passed, gate_reasons = evaluate_dual_gate(
                baseline_val=seed_val["summary"],
                candidate_val=best_val["summary"],
                holdout_gate=best_hold["holdout_gate"],
                calibration_meta=eff_cal,
                isolation_passed=isolation.passed,
                dev_redline_vetos=best_dev["summary"]["redline_veto_count"],
                is_pareto_optimal=best_is_pareto,
                execution_mode=execution_mode,
                critical_scenario_regressions=best_crit_reg,
                cassette_misses=tool_cassette.misses if tool_cassette is not None else 0,
            )
            seed_penalty = round(max(0.0, (seed_val["profile"].prompt_chars - DEFAULT_BASELINE_CHARS) / 100.0) * 0.5, 2)
            best_penalty = round(max(0.0, (best_val["profile"].prompt_chars - DEFAULT_BASELINE_CHARS) / 100.0) * 0.5, 2)

            pr_draft = generate_pr_draft(
                run_id=journal.state["run_id"],
                candidate_id=best_id,
                parent_candidate_id=adapter.parent_by_id.get(best_id),
                baseline_slots=eff_seed,
                candidate_slots=best_slots,
                dev_baseline=seed_dev["summary"],
                dev_candidate=best_dev["summary"],
                val_baseline=seed_val["summary"],
                val_candidate=best_val["summary"],
                holdout_gate=best_hold["holdout_gate"],
                calibration_meta=eff_cal,
                gate_status=gate_status,
                gate_passed=gate_passed,
                gate_reasons=gate_reasons,
                complexity_before=seed_penalty,
                complexity_after=best_penalty,
                baseline_chars=seed_val["profile"].prompt_chars,
                candidate_chars=best_val["profile"].prompt_chars,
                execution_mode=execution_mode,
                critical_scenario_regressions=best_crit_reg,
                observability=best_obs,
            )
            write_pr_draft(pr_draft, directory)

            ops = journal.state["operations"]
            promotability_tag = str(pr_draft.get("promotability_tag") or _promotability_tag(execution_mode, bool(pr_draft.get("gate_passed"))))
            summary: dict[str, Any] = {
                "version": SANDBOX_ADAPTER_VERSION,
                "proposal_version": PROPOSAL_VERSION,
                "run_id": journal.state["run_id"],
                "status": "COMPLETED",
                "gepa_version": gepa_result["gepa_version"],
                "as_of": as_of,
                "execution_mode": execution_mode,
                "promotability_tag": promotability_tag,
                "promotable_pr_draft": bool(pr_draft.get("promotable_pr_draft")),
                "critical_scenario_regressions": best_crit_reg,
                "observability": best_obs,
                "allowed_slots": list(ALLOWED_SLOTS),
                "forbidden_slots": list(FORBIDDEN_SLOT_TOKENS),
                "seed_candidate_id": seed_id,
                "best_candidate_id": best_id,
                "attempts": {
                    "total": len(ops),
                    "task": sum(op["kind"] == "task" for op in ops),
                    "score": sum(op["kind"] == "score" for op in ops),
                    "reflection": sum(op["kind"] == "reflection" for op in ops),
                },
                "isolation_passed": isolation.passed,
                "calibration_status": str(eff_cal.get("status", "uncalibrated")),
                "calibration_promotion_eligible": _is_calibrated(eff_cal),
                "gate_status": gate_status,
                "gate_passed": gate_passed,
                "gate_reasons": gate_reasons,
                "requires_human_review": True,
                "auto_deploy": False,
                "rounds": round_records,
                "pareto": pareto_rows,
                "holdout_gate": best_hold["holdout_gate"],
                "pr_draft": pr_draft,
            }
            atomic_json(directory / "evolution_summary.json", summary)
            journal.note("COMPLETED", f"Layer 0 GEPA complete ({gate_status})")
            return summary
        except RejectedResult as error:
            journal.note("UNKNOWN" if journal.unresolved() else "FAILED", str(error))
            return {
                "run_id": journal.state["run_id"],
                "status": journal.state["status"],
                "reason": str(error),
                "attempts": len(journal.state["operations"]),
                "gate_status": "vetoed",
                "gate_passed": False,
                "rounds": [],
                "pr_draft": None,
            }
        except Halt as error:
            journal.note("UNKNOWN" if journal.unresolved() else "STOPPED", str(error))
            return {
                "run_id": journal.state["run_id"],
                "status": journal.state["status"],
                "reason": str(error),
                "attempts": len(journal.state["operations"]),
                "gate_status": "blocked_uncalibrated" if not _is_calibrated(eff_cal) else "blocked_holdout",
                "gate_passed": False,
                "rounds": [],
                "pr_draft": None,
            }
        except BaseException as error:
            journal.note("UNKNOWN" if journal.unresolved() else "FAILED", type(error).__name__)
            raise
        finally:
            signal.setitimer(signal.ITIMER_REAL, 0)
            for sig, handler in previous.items():
                signal.signal(sig, handler)
            journal.save()
