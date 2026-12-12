"""Recompute delivery statistics from explicitly supplied offline CSV snapshots."""

import argparse
from collections import Counter, defaultdict
import csv
from datetime import datetime
import json
from math import ceil, isfinite
from pathlib import Path
import re
from statistics import median


class InputError(ValueError):
    """A diagnostic safe to show without echoing input data or file paths."""


def count(value):
    if not value.isascii() or not value.isdecimal():
        raise InputError("expected a non-negative integer")
    return int(value)


def full_sha(value):
    if not re.fullmatch(r"[0-9a-fA-F]{40}", value):
        raise InputError("expected a full 40-digit hexadecimal head SHA")
    return value.lower()


def timestamp(value):
    if not value:
        return None
    if value.endswith("Z"):
        value = value[:-1] + "+00:00"
    instant = datetime.fromisoformat(value)
    if instant.tzinfo is None:
        raise InputError("timestamp needs a time zone")
    return instant


def records(path, fields, key):
    """One snapshot per source ID. A conflicting snapshot needs reconciliation upstream."""
    unique = {}
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream, strict=True)
        names = reader.fieldnames or []
        if len(names) != len(set(names)) or not set(fields.split()) <= set(names):
            raise InputError(f"missing or duplicate columns in {key} table")
        for row in reader:
            if None in row or None in row.values() or not row[key]:
                raise InputError(f"invalid {key} row {reader.line_num}")
            if unique.setdefault(row[key], row) != row:
                raise InputError(f"conflicting {key} at row {reader.line_num}")
    return unique


def load(prs, ci, jobs, lint):
    pulls = records(prs, "pr head ci openUTC mergedUTC approvedUTC first changes", "pr")
    runs = records(ci, "pr run head result attempts createdUTC endUTC jobs", "run")
    tasks = records(jobs, "pr run id name conclusion started_at completed_at run_attempt runnerOrSteps", "id")
    checks = records(lint, "number id head_sha conclusion updated_at", "id") if lint else {}

    for pr in pulls.values():
        pr["head"] = full_sha(pr["head"])
        pr["runs"], pr["checks"] = [], []
        for field in ("openUTC", "mergedUTC", "approvedUTC"):
            pr[field] = timestamp(pr[field])
        if pr["first"]:
            first = float(pr["first"])
            if not isfinite(first * 60) or first < 0:
                raise InputError("invalid first review duration")
            pr["first"] = first
        if pr["changes"]:
            pr["changes"] = count(pr["changes"])
        pr["ciRuns"] = count(pr["ciRuns"]) if pr.get("ciRuns") else None

    for run in runs.values():
        if run["pr"] not in pulls:
            raise InputError("unlinked CI run")
        run["head"] = full_sha(run["head"])
        run["tasks"] = []
        run["attempts"] = count(run["attempts"])
        run["jobs"] = count(run["jobs"])
        run["createdUTC"] = timestamp(run["createdUTC"])
        run["endUTC"] = timestamp(run["endUTC"])
        pulls[run["pr"]]["runs"].append(run)

    for job in tasks.values():
        run = runs.get(job["run"])
        if not run or run["pr"] != job["pr"]:
            raise InputError("job does not belong to this PR and run")
        job["run_attempt"] = count(job["run_attempt"])
        if not 1 <= job["run_attempt"] <= run["attempts"]:
            raise InputError("invalid job attempt")
        if job["runnerOrSteps"] == "0" and job["conclusion"] == "success":
            raise InputError("successful job without runner or steps")
        if job["runnerOrSteps"] not in ("0", "1", "unknown", ""):
            raise InputError("invalid runnerOrSteps")
        job["started_at"] = timestamp(job["started_at"])
        job["completed_at"] = timestamp(job["completed_at"])
        run["tasks"].append(job)

    for check in checks.values():
        if check["number"] not in pulls:
            raise InputError("unlinked lint run")
        check["head_sha"] = full_sha(check["head_sha"])
        check["updated_at"] = timestamp(check["updated_at"])
        pulls[check["number"]]["checks"].append(check)
    return pulls.values()


def seconds(start, end):
    if start and end and start <= end:
        return (end - start).total_seconds()
    return None


def distribution(values):
    samples = sorted(v for v in values if v is not None)
    n = len(samples)
    return {"n": n, "missing": len(values) - n,
            "p50": round(median(samples), 3) if n else None,
            "p90": round(samples[ceil(0.9 * n) - 1], 3) if n else None}


def count_attempts(run, evidence, attempts):
    """Count each kind of evidence once per (run, attempt), even for parallel jobs."""
    last = run["attempts"]
    if not last:
        return
    final = attempts["last_by_result"][run["result"] or "pending"]
    final["total"] += 1
    final.update(evidence.pop(last, {"unknown"}))
    prior = attempts["before_retry"]
    prior["total"] += last - 1
    missing = last - 1 - len(evidence)
    if missing:
        prior["unknown"] += missing
    for labels in evidence.values():
        prior.update(labels)


def job_metrics(run, jobs, duration, attempts):
    """Accumulate job seconds across attempts. Return first execution only for complete samples."""
    tasks = run["tasks"]
    evidence = {j["run_attempt"]: set() for j in tasks}
    complete = len(tasks) == run["jobs"] and (not tasks or len(evidence) == run["attempts"])
    if not run["jobs"]:
        jobs["zero_job_runs"] += 1
        complete = complete and run["result"] in ("cancelled", "skipped")
    if not complete:
        jobs["incomplete_runs"] += 1
    starts = []
    unknown = False
    executed = False
    for job in tasks:
        jobs["rows"] += 1
        labels = evidence[job["run_attempt"]]
        result = job["conclusion"]
        flag = job["runnerOrSteps"]
        elapsed = seconds(job["started_at"], job["completed_at"])
        if result == "skipped":
            labels.add("skipped")
            jobs["skipped"] += 1
        elif flag == "0":
            labels.add("unassigned_cancelled" if result == "cancelled" else "unassigned")
            jobs["unassigned"] += 1
            # GitHub can report reversed timestamps for cancellations before execution.
            if elapsed is not None:
                duration["unassigned"] += elapsed
            else:
                jobs["unassigned_invalid_interval"] += 1
        elif flag != "1" and result != "success":
            labels.add("unknown")
            jobs["unknown_execution"] += 1
            unknown = True
        else:
            if flag != "1":
                labels.add("inferred_success")
                jobs["inferred_from_success"] += 1
            elif result in ("failure", "cancelled", "success"):
                labels.add("executed_" + result)
            else:
                labels.add("unknown")
            executed = True
            jobs["executed"] += 1
            if elapsed is None:
                unknown = True
                jobs["missing_duration"] += 1
                continue
            starts.append(job["started_at"])
            jobs["timed"] += 1
            duration["runner"] += elapsed
            if job["name"].startswith("postgres-shard"):
                duration["pg"] += elapsed
            if job["name"] == "swift":
                duration["swift"] += elapsed
    count_attempts(run, evidence, attempts)
    if run["result"] == "cancelled":
        if executed:
            jobs["cancelled_runs_with_work"] += 1
        elif complete and not unknown:
            jobs["cancelled_runs_without_work"] += 1
        else:
            jobs["cancelled_runs_unknown"] += 1
    if starts and complete and not unknown:
        return min(starts)
    return None


def timings(pr, final, first_start):
    opened, merged, approved = pr["openUTC"], pr["mergedUTC"], pr["approvedUTC"]
    if seconds(approved, merged) is None or seconds(opened, approved) is None:
        approved = None
    start, end, ready = None, None, None
    if final and final["result"] == "success" and seconds(final["endUTC"], merged) is not None:
        start, end = final["createdUTC"], final["endUTC"]
        lint = [c["updated_at"] for c in pr["checks"] if c["head_sha"] == pr["head"]
                and c["conclusion"] == "success" and seconds(c["updated_at"], merged) is not None]
        if lint and approved and seconds(start, end) is not None:
            ready = max(approved, end, max(lint))
    return {
        "lead": seconds(opened, merged),
        "first_review": pr["first"] * 60 if pr["first"] != "" else None,
        "approval": seconds(opened, approved),
        "queue": seconds(start, first_start) if seconds(first_start, end) is not None else None,
        "ci_wall": seconds(start, end),
        "post_checks": seconds(ready, merged),
    }


def summarize(pulls):
    jobs, duration, results, lint = Counter(), Counter(), Counter(), Counter()
    heads, waits = set(), defaultdict(list)
    attempts = {"before_retry": Counter(), "last_by_result": defaultdict(Counter)}
    retries = final_retries = multiple = mismatches = unmatched = 0
    for pr in pulls:
        final = first_start = None
        multiple += len(pr["runs"]) > 1
        if pr["ciRuns"] is not None:
            mismatches += pr["ciRuns"] != len(pr["runs"])
        lint.update(c["conclusion"] or "pending" for c in pr["checks"])
        for run in pr["runs"]:
            heads.add(run["head"])
            results[run["result"] or "pending"] += 1
            extra = max(0, run["attempts"] - 1)
            retries += extra
            before = duration["runner"]
            started = job_metrics(run, jobs, duration, attempts)
            if run["head"] == pr["head"]:
                duration["final_head"] += duration["runner"] - before
                final_retries += extra
                if run["run"] == pr["ci"]:
                    final, first_start = run, started
        unmatched += final is None
        for name, value in timings(pr, final, first_start).items():
            waits[name].append(None if value is None else value / 60)

    # A partial total still describes observed work. Never impute 0 for absent evidence.
    partial = bool(not pulls or unmatched or mismatches or jobs["incomplete_runs"]
                   or jobs["missing_duration"] or jobs["unknown_execution"])
    observed = jobs["timed"] > 0 or not partial
    estimates = {k: round(duration[k] / 60, 3) if observed else None
                 for k in ("runner", "pg", "swift", "final_head", "unassigned")}
    if unmatched and not duration["final_head"]:
        estimates["final_head"] = None
    changes = [p["changes"] for p in pulls if p["changes"] != ""]
    return {
        "prs": len(pulls), "multiple_runs": multiple, "run_count_mismatches": mismatches,
        "no_ci_sample": sum(not p["runs"] for p in pulls),
        "runner_sample_partial": partial,
        "reviews": {"known": len(changes), "returned_prs": sum(n > 0 for n in changes) if changes else None,
                    "requests": sum(changes) if changes else None},
        "ci": {"runs": sum(results.values()), "heads": len(heads), "results": results,
               "unmatched_final_run": unmatched,
               "extra_attempts": retries, "final_head_extra_attempts": final_retries},
        "lint": lint,
        "jobs": jobs,
        "attempts": attempts,
        "estimated_minutes": estimates,
        "minutes": {k: distribution(waits[k]) for k in
                    ("lead", "first_review", "approval", "queue", "ci_wall", "post_checks")},
    }


def token_summary(path):
    columns = {"input_tokens", "cached_input_tokens", "output_tokens", "reasoning_output_tokens"}
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream, strict=True)
        if set(reader.fieldnames or []) != columns or len(reader.fieldnames) != len(columns):
            raise InputError("expected only aggregate token columns")
        row = next(reader, None)
        if not row or None in row or None in row.values() or next(reader, None) is not None:
            raise InputError("expected exactly one aggregate row")
    totals = {k: count(v) for k, v in row.items()}
    totals["uncached_input_tokens"] = totals["input_tokens"] - totals["cached_input_tokens"]
    if totals["uncached_input_tokens"] < 0 or totals["reasoning_output_tokens"] > totals["output_tokens"]:
        raise InputError("invalid token subsets")
    return totals


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("prs", "ci", "jobs", "lint", "tokens"):
        parser.add_argument("--" + name, type=Path, required=name in ("prs", "ci", "jobs"))
    parser.add_argument("--group-by", choices=("milestone", "package"))
    args = parser.parse_args(argv)
    try:
        pulls = load(args.prs, args.ci, args.jobs, args.lint)
        report = {"all": summarize(pulls), "lint_supplied": args.lint is not None,
                  "tokens": token_summary(args.tokens) if args.tokens else None}
        if args.group_by:
            key = "m" if args.group_by == "milestone" else "package"
            groups = defaultdict(list)
            for pr in pulls:
                groups[pr.get(key) or "(unassigned)"].append(pr)
            report[args.group_by] = {k: summarize(v) for k, v in groups.items()}
    except InputError as exc:
        parser.error(str(exc))
    except (OSError, ValueError, csv.Error) as exc:
        parser.error(f"invalid or unreadable input ({type(exc).__name__})")
    print(json.dumps(report, indent=2, sort_keys=True, allow_nan=False))


if __name__ == "__main__":
    main()
