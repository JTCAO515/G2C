"""CLI entry point: `python -m tooling.liolab_sandbox ...`."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

from .ablation import run_ablation_pruning
from .calibration import build_demo_calibration_set, compute_calibration_metrics
from .dataset_loader import verify_split_isolation
from .runner import export_snapshot, run_split
from .schema import CANDIDATES_BY_ID


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="tooling.liolab_sandbox", description="LioLab 2.0 Layer 0 deterministic replay sandbox")
    sub = parser.add_subparsers(dest="command", required=True)

    p_run = sub.add_parser("run", help="Run one split through real lio_harness.handle_turn()")
    p_run.add_argument("--split", choices=("dev", "val", "holdout", "sealed_holdout"), required=True)
    p_run.add_argument("--candidate", choices=sorted(CANDIDATES_BY_ID.keys()), default="evo-grounded-concise")
    p_run.add_argument("--k-high-risk", type=int, default=3)
    p_run.add_argument("--out", type=str, default=None)

    p_iso = sub.add_parser("verify-isolation", help="Verify zero leakage across dev/val/sealed_holdout splits")
    p_iso.add_argument("--out", type=str, default=None)

    p_exp = sub.add_parser("export-snapshot", help="Run benchmark and export JSON snapshot for lab/ console")
    p_exp.add_argument("--out", type=str, required=True)

    sub.add_parser("calibrate-demo", help="Compute metrics over synthetic demo calibration seed (always uncalibrated)")

    p_abl = sub.add_parser("ablate", help="Run deterministic leave-one-out ablation pruning on dev/val")
    p_abl.add_argument("--split", choices=("dev", "val"), default="val")

    args = parser.parse_args(argv)

    if args.command == "verify-isolation":
        report = verify_split_isolation().to_dict()
        text = json.dumps(report, ensure_ascii=False, indent=2)
        if args.out:
            Path(args.out).write_text(text + "\n", encoding="utf-8")
        print(text)
        return 0 if report["passed"] else 1

    if args.command == "run":
        report = run_split(args.split, candidate=args.candidate, k_high_risk=args.k_high_risk)
        text = json.dumps(report, ensure_ascii=False, indent=2)
        if args.out:
            Path(args.out).parent.mkdir(parents=True, exist_ok=True)
            Path(args.out).write_text(text + "\n", encoding="utf-8")
        print(text)
        return 0

    if args.command == "calibrate-demo":
        labels = build_demo_calibration_set()
        print(json.dumps(compute_calibration_metrics(labels), ensure_ascii=False, indent=2))
        return 0

    if args.command == "ablate":
        print(json.dumps(run_ablation_pruning(split=args.split), ensure_ascii=False, indent=2))
        return 0

    if args.command == "export-snapshot":
        snap = export_snapshot(args.out)
        print(
            json.dumps(
                {
                    "ok": True,
                    "out": args.out,
                    "snapshot_sha256": snap["snapshot_sha256"],
                    "isolation_passed": snap["isolation"]["passed"],
                    "runs": len(snap["runs"]),
                    "holdout_gates": len(snap["holdout_gates"]),
                    "ablation_prunable": snap["ablation"]["prunable_patches"],
                    "triage_clusters": snap["triage"]["cluster_count"],
                },
                ensure_ascii=False,
            )
        )
        return 0

    return 2


if __name__ == "__main__":
    sys.exit(main())
