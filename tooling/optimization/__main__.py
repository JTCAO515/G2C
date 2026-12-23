import argparse
import json
from pathlib import Path

from .checkpoint import load_checkpoint, verify_artifacts
from .contracts import Limits
from .runner import run


def main():
    parser = argparse.ArgumentParser(description="#763 offline Fake GEPA & #3586 Layer 0 sandbox evolution")
    parser.add_argument("command", choices=("run", "resume", "stop", "status", "run-sandbox"))
    parser.add_argument("--run-dir", type=Path, required=True)
    parser.add_argument("--clear-stop", action="store_true")
    parser.add_argument("--task-calls", type=int, default=48)
    parser.add_argument("--score-calls", type=int, default=48)
    parser.add_argument("--reflection-calls", type=int, default=6)
    parser.add_argument("--seconds", type=float, default=300)
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--max-candidates", type=int, default=4)
    args = parser.parse_args()
    if args.command == "run-sandbox":
        from .sandbox_adapter import run_sandbox_evolution

        summary = run_sandbox_evolution(
            run_dir=args.run_dir,
            limits=Limits(args.task_calls, args.score_calls, args.reflection_calls, args.seconds, args.seed),
            max_candidates=args.max_candidates,
            resume=False,
        )
        print(json.dumps({
            "run_id": summary["run_id"],
            "status": summary["status"],
            "gate_status": summary["gate_status"],
            "gate_passed": summary["gate_passed"],
            "proposal_id": summary["pr_draft"]["proposal_id"],
            "requires_human_review": summary["pr_draft"]["requires_human_review"],
            "auto_deploy": summary["pr_draft"]["auto_deploy"],
        }, ensure_ascii=False))
        return 0 if summary["status"] == "COMPLETED" else 2
    if args.command == "stop":
        if not (args.run_dir / "checkpoint.json").exists():
            parser.error("run does not exist")
        (args.run_dir / "STOP").touch()
        print(json.dumps({"status": "STOP_REQUESTED"}))
        return 0
    if args.command == "status":
        state = load_checkpoint(args.run_dir / "checkpoint.json")
        verify_artifacts(args.run_dir, state)
    else:
        state = run(args.run_dir, Limits(args.task_calls, args.score_calls, args.reflection_calls,
                                        args.seconds, args.seed), resume=args.command == "resume",
                    clear_stop=args.clear_stop)
    print(json.dumps({"run_id": state["run_id"], "status": state["status"],
                      "reason": state.get("reason"), "attempts": len(state["operations"]),
                      "evidence": "FAKE_ONLY"}))
    return 0 if state["status"] == "COMPLETED" else 2


if __name__ == "__main__":
    raise SystemExit(main())
