"""Offline CLI tests using synthetic snapshots only."""

from contextlib import redirect_stderr, redirect_stdout
import csv
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from scripts import delivery_baseline as baseline


def at(minute):
    return f"2025-01-01T00:{minute:02}:00Z"


class DeliveryBaseline(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.pr = dict(pr=1, head="a" * 40, ci=10, m=3, package="A", openUTC=at(0), mergedUTC=at(50),
                       approvedUTC=at(25), first=5, changes=2, ciRuns=1, tail=999)
        self.run_row = dict(pr=1, run=10, head="a" * 40, result="success", attempts=1, jobs=1,
                            createdUTC=at(1), endUTC=at(20), runnerMin=999)
        self.job = dict(pr=1, run=10, id=100, name="swift", conclusion="success", run_attempt=1,
                        runnerOrSteps="unknown", started_at=at(3), completed_at=at(18), seconds=999)
        self.lint = dict(number=1, id=11, head_sha="a" * 40, conclusion="success", updated_at=at(30))
        self.tables = {"prs": [self.pr], "ci": [self.run_row], "jobs": [self.job], "lint": [self.lint]}

    def report(self, group="milestone"):
        args = ["--group-by", group]
        for name, rows in self.tables.items():
            path = self.root / name
            with path.open("w", encoding="utf-8-sig", newline="") as stream:
                writer = csv.DictWriter(stream, fieldnames=rows[0].keys())
                writer.writeheader()
                writer.writerows(r for r in rows if not r.get("header_only"))
            args.extend(["--" + name, str(path)])
        output = io.StringIO()
        with redirect_stdout(output):
            baseline.main(args)
        return json.loads(output.getvalue())

    def test_exact_duplicates_parallel_jobs_retries_and_multiple_runs_on_one_head(self):
        self.pr["ciRuns"] = 2
        self.run_row.update(attempts=2, jobs=3)
        self.tables["ci"].append(dict(self.run_row, run=9, result="failure", attempts=1, jobs=1))
        self.tables["jobs"].extend([
            dict(self.job, id=101, run_attempt=2, name="postgres-shard (0)", started_at=at(4)),
            dict(self.job, id=102, run_attempt=2, name="postgres", started_at=at(5)),
            dict(self.job, id=103, run=9, conclusion="failure", runnerOrSteps=1),
        ])
        for rows in self.tables.values():
            rows.append(rows[0])
        data = self.report()["all"]
        self.assertEqual((data["prs"], data["jobs"]["rows"], data["lint"]["success"]), (1, 4, 1))
        self.assertEqual(data["ci"], dict(runs=2, heads=1, unmatched_final_run=0, extra_attempts=1,
                                          final_head_extra_attempts=1,
                                          results=dict(success=1, failure=1)))
        self.assertEqual(data["reviews"], dict(known=1, returned_prs=1, requests=2))
        self.assertEqual(data["estimated_minutes"]["runner"], 57)
        self.assertEqual(data["estimated_minutes"]["pg"], 14)
        self.assertEqual(data["jobs"]["inferred_from_success"], 3)
        self.assertEqual({k: v["p50"] for k, v in data["minutes"].items()},
                         dict(lead=50, first_review=5, approval=25, queue=2, ci_wall=19, post_checks=20))

    def test_retry_success_keeps_first_attempt_evidence_and_minutes(self):
        self.run_row.update(attempts=2, jobs=2)
        self.job.update(runnerOrSteps=1, completed_at=at(8))
        self.tables["jobs"].append(dict(self.job, id=101, run_attempt=2, started_at=at(12), completed_at=at(18)))
        for result in ("failure", "cancelled", "success"):
            with self.subTest(result=result):
                self.job["conclusion"] = result
                data = self.report()["all"]
                self.assertEqual(data["ci"]["results"], {"success": 1})
                self.assertEqual(data["ci"]["extra_attempts"], 1)
                self.assertEqual(data["estimated_minutes"]["runner"], 11)
                self.assertEqual(data["attempts"]["before_retry"], {"total": 1, "executed_" + result: 1})
                self.assertEqual(data["attempts"]["last_by_result"]["success"], dict(total=1, executed_success=1))

    def test_mixed_attempt_counts_each_label_once_without_using_workflow_result_as_job_evidence(self):
        self.run_row.update(result="cancelled", jobs=6)
        self.tables["jobs"].extend([
            dict(self.job, id=101, conclusion="failure", runnerOrSteps=1),
            dict(self.job, id=102, conclusion="failure", runnerOrSteps=1),
            dict(self.job, id=103, conclusion="cancelled", runnerOrSteps=1),
            dict(self.job, id=104, conclusion="skipped", runnerOrSteps=0),
            dict(self.job, id=105, conclusion="cancelled", runnerOrSteps=0),
        ])
        observed = self.report()["all"]["attempts"]["last_by_result"]
        self.assertEqual(observed["cancelled"], dict(total=1, executed_failure=1, executed_cancelled=1,
                                                     skipped=1, inferred_success=1, unassigned_cancelled=1))
        self.run_row.update(result="failure", jobs=1)
        self.tables["jobs"] = [dict(self.job, conclusion="cancelled", runnerOrSteps=0)]
        observed = self.report()["all"]["attempts"]["last_by_result"]
        self.assertEqual(observed["failure"], dict(total=1, unassigned_cancelled=1))

    def test_missing_attempt_and_unverified_failure_stay_unknown(self):
        self.run_row.update(attempts=4, jobs=4)
        self.job.update(conclusion="failure", runnerOrSteps="unknown")
        self.tables["jobs"].append(dict(self.job, id=101, run_attempt=3, conclusion="cancelled", runnerOrSteps=0))
        attempts = self.report()["all"]["attempts"]
        self.assertEqual(attempts["before_retry"], dict(total=3, unknown=2, unassigned_cancelled=1))
        self.assertEqual(attempts["last_by_result"]["success"], dict(total=1, unknown=1))

    def test_all_head_columns_require_complete_hex_and_lint_must_match(self):
        for row, key in [(self.pr, "head"), (self.run_row, "head"), (self.lint, "head_sha")]:
            for value in ("", "a" * 39, "a" * 41, "z" * 40):
                row[key] = value
                with self.subTest(key=key, value=value), redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                    self.report()
            row[key] = "a" * 40
        self.lint["head_sha"] = "b" * 40
        self.assertIsNone(self.report()["all"]["minutes"]["post_checks"]["p50"])

    def test_cancelled_with_and_without_work_and_skipped(self):
        self.pr["ciRuns"] = 4
        self.tables["ci"].extend(dict(self.run_row, run=i, head="b" * 40, result="cancelled", jobs=n)
                                 for i, n in [(5, 0), (6, 2), (7, 1)])
        self.tables["jobs"].extend([
            dict(self.job, run=6, id=101, conclusion="cancelled", runnerOrSteps=0),
            dict(self.job, run=6, id=102, conclusion="skipped", runnerOrSteps=0),
            dict(self.job, run=7, id=103, conclusion="cancelled", runnerOrSteps=1),
        ])
        data = self.report()["all"]
        self.assertEqual(data["estimated_minutes"], dict(runner=30, final_head=15, swift=30, pg=0, unassigned=15))
        self.assertEqual(data["jobs"]["cancelled_runs_without_work"], 2)
        self.assertEqual(data["jobs"]["cancelled_runs_with_work"], 1)
        self.assertEqual(data["jobs"]["zero_job_runs"], 1)
        self.assertEqual(data["jobs"]["skipped"], 1)

    def test_wait_uses_latest_matching_success_before_merge_and_approval(self):
        self.tables["lint"].extend([
            dict(self.lint, id=12, updated_at=at(34)),
            dict(self.lint, id=13, updated_at=at(55)),
            dict(self.lint, id=14, updated_at=at(41), head_sha="c" * 40),
            dict(self.lint, id=15, updated_at=at(43), conclusion="cancelled"),
        ])
        self.assertEqual(self.report()["all"]["minutes"]["post_checks"]["p50"], 16)
        self.pr["approvedUTC"] = at(40)
        self.assertEqual(self.report()["all"]["minutes"]["post_checks"]["p50"], 10)
        self.run_row["head"] = "c" * 40
        data = self.report()["all"]
        self.assertIsNone(data["minutes"]["post_checks"]["p50"])
        self.assertEqual(data["ci"]["unmatched_final_run"], 1)
        self.assertIsNone(data["estimated_minutes"]["final_head"])

    def test_pending_or_failed_final_run_cannot_supply_wait(self):
        for result in ("", "failure", "cancelled"):
            with self.subTest(result=result):
                self.run_row["result"] = result
                data = self.report()["all"]
                self.assertEqual(data["ci"]["results"], {result or "pending": 1})
                self.assertIsNone(data["minutes"]["ci_wall"]["p50"])
                self.assertIsNone(data["minutes"]["post_checks"]["p50"])

    def test_unverified_and_empty_samples_are_not_zero(self):
        del self.tables["lint"]
        self.job["conclusion"] = "cancelled"
        self.pr.update(changes="", first="")
        data = self.report()
        self.assertFalse(data["lint_supplied"])
        self.assertIsNone(data["tokens"])
        self.assertTrue(data["all"]["runner_sample_partial"])
        self.assertIsNone(data["all"]["estimated_minutes"]["runner"])
        self.assertIsNone(data["all"]["reviews"]["requests"])
        for name in ("post_checks", "first_review", "queue"):
            self.assertEqual(data["all"]["minutes"][name], dict(n=0, missing=1, p50=None, p90=None))
        for rows in self.tables.values():
            rows[0]["header_only"] = True
        empty = self.report()["all"]
        self.assertEqual(empty["prs"], 0)
        self.assertIsNone(empty["minutes"]["lead"]["p90"])
        self.assertIsNone(empty["estimated_minutes"]["runner"])

    def test_missing_attempt_and_invalid_duration(self):
        self.run_row.update(attempts=2, jobs=2)
        self.job["completed_at"] = at(2)
        data = self.report()["all"]
        self.assertEqual(data["jobs"]["incomplete_runs"], 1)
        self.assertEqual(data["jobs"]["missing_duration"], 1)
        self.assertIsNone(data["minutes"]["queue"]["p50"])
        self.assertTrue(data["runner_sample_partial"])

    def test_grouped_by_explicit_labels_no_ci_coverage_and_percentiles(self):
        self.tables["prs"].append(dict(self.pr, pr=2, head="b" * 40, ci=20, m="", package="A",
                                        mergedUTC=at(12), approvedUTC="", changes=0))
        data = self.report()
        self.assertEqual(data["all"]["no_ci_sample"], 1)
        self.assertEqual(data["all"]["run_count_mismatches"], 1)
        self.assertEqual(data["milestone"]["(unassigned)"]["prs"], 1)
        self.assertEqual(data["milestone"]["3"]["ci"]["runs"], 1)
        self.assertEqual(self.report("package")["package"]["A"]["minutes"]["lead"],
                         dict(n=2, missing=0, p50=31, p90=50))
        self.assertEqual(baseline.distribution(range(1, 11))["p90"], 9)

    def test_refuse_conflicts_or_broken_links(self):
        for changes in [dict(pr=2, id=102), dict(run=11, id=101), dict(run_attempt=2, id=103),
                        dict(started_at=at(1)), dict(runnerOrSteps="bad", id=104)]:
            with self.subTest(changes=changes), redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                self.tables["jobs"] = [self.job, dict(self.job, **changes)]
                self.report()

    def test_tokens_only_one_explicit_aggregate_with_valid_subsets(self):
        total = dict(input_tokens=10, cached_input_tokens=7, output_tokens=4, reasoning_output_tokens=2)
        self.tables["tokens"] = [total]
        data = self.report()
        self.assertEqual(data["tokens"], dict(total, uncached_input_tokens=3))
        self.assertNotIn("tokens", data["milestone"]["3"])
        for rows in [[total, total], [dict(total, detail="private")], [dict(total, cached_input_tokens=11)],
                     [dict(total, reasoning_output_tokens=5)], [dict(total, input_tokens=-1)]]:
            with self.subTest(rows=rows), redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                self.tables["tokens"] = rows
                self.report()
