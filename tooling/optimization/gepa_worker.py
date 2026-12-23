"""Isolated GEPA 0.1.4 worker process communicating strictly over JSONL pipes (zero network/DB).

Runs inside `tooling/optimization/.venv` where `gepa==0.1.4` is pinned, keeping root dependencies
and `tooling/optimization/uv.lock` completely unchanged.
"""
from __future__ import annotations

import importlib.metadata
import json
import sys
from typing import Any

import gepa
from gepa.core.adapter import EvaluationBatch


class _WorkerHalt(BaseException):
    """Bypass GEPA 0.1.4's `except Exception:` retry wrapper on reflection/task halt."""

    def __init__(self, kind: str, reason: str):
        super().__init__(reason)
        self.kind = kind
        self.reason = reason


_RPC_OUT = sys.stdout


def _emit(payload: dict[str, Any]) -> None:
    _RPC_OUT.write(json.dumps(payload, ensure_ascii=False, separators=(",", ":"), allow_nan=False) + "\n")
    _RPC_OUT.flush()


def _call_parent(method: str, payload: dict[str, Any]) -> Any:
    _emit({"event": "callback", "method": method, "payload": payload})
    line = sys.stdin.readline()
    if not line:
        raise _WorkerHalt("Halt", "parent pipe closed unexpectedly")
    response = json.loads(line)
    if not isinstance(response, dict):
        raise _WorkerHalt("Halt", "invalid parent RPC response")
    if not response.get("ok"):
        raise _WorkerHalt(str(response.get("kind") or "Halt"), str(response.get("reason") or "parent halt"))
    return response["data"]


class PipeAdapter:
    """Forwards GEPA 0.1.4 callbacks over stdin/stdout to the Layer 0 sandbox parent process."""

    def evaluate(self, batch, candidate, capture_traces=False):
        data = _call_parent(
            "evaluate",
            {
                "batch": list(batch),
                "candidate": dict(candidate),
                "capture_traces": bool(capture_traces),
            },
        )
        return EvaluationBatch(
            outputs=data["outputs"],
            scores=data["scores"],
            trajectories=data.get("trajectories") if capture_traces else None,
        )

    def make_reflective_dataset(self, candidate, eval_batch, components_to_update):
        return _call_parent(
            "make_reflective_dataset",
            {
                "candidate": dict(candidate),
                "outputs": list(eval_batch.outputs),
                "scores": list(eval_batch.scores),
                "trajectories": list(eval_batch.trajectories or []),
                "components_to_update": list(components_to_update),
            },
        )

    def propose_new_texts(self, candidate, reflective_dataset, components_to_update):
        return _call_parent(
            "propose_new_texts",
            {
                "candidate": dict(candidate),
                "reflective_dataset": reflective_dataset,
                "components_to_update": list(components_to_update),
            },
        )


def main() -> int:
    raw = sys.stdin.readline()
    if not raw:
        _emit({"event": "error", "kind": "ValueError", "reason": "missing start command"})
        return 1
    cmd = json.loads(raw)
    if cmd.get("cmd") != "start":
        _emit({"event": "error", "kind": "ValueError", "reason": "expected start command"})
        return 1

    # Route GEPA's informational stdout logs to stderr so the RPC stdout pipe carries JSONL only.
    sys.stdout = sys.stderr
    max_candidates = int(cmd.get("max_candidates", 4))
    adapter = PipeAdapter()
    try:
        result = gepa.optimize(
            seed_candidate=dict(cmd["seed_candidate"]),
            trainset=list(cmd["trainset"]),
            valset=list(cmd["valset"]),
            adapter=adapter,
            seed=int(cmd.get("seed", 7)),
            max_metric_calls=int(cmd["max_metric_calls"]),
            stop_callbacks=lambda state: len(state.program_candidates) >= max_candidates,
            reflection_minibatch_size=int(cmd.get("minibatch_size", 4)),
            skip_perfect_score=bool(cmd.get("skip_perfect_score", False)),
            use_merge=False,
            cache_evaluation=False,
            run_dir=None,
            raise_on_exception=True,
            display_progress_bar=False,
            use_wandb=False,
            use_mlflow=False,
            frontier_type=str(cmd.get("frontier_type", "instance")),
            acceptance_criterion=str(cmd.get("acceptance_criterion", "improvement_or_equal")),
        )
        _emit(
            {
                "event": "done",
                "result": {
                    "gepa_version": importlib.metadata.version("gepa"),
                    "best_idx": int(result.best_idx),
                    "best_candidate": dict(result.best_candidate),
                    "val_aggregate_scores": [float(s) for s in result.val_aggregate_scores],
                    "num_candidates": len(result.candidates),
                    "candidates": [dict(c) for c in result.candidates],
                },
            }
        )
        return 0
    except _WorkerHalt as halt:
        _emit({"event": "halted", "kind": halt.kind, "reason": halt.reason})
        return 2
    except BaseException as error:
        _emit({"event": "error", "kind": type(error).__name__, "reason": str(error)})
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
