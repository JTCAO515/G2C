#!/usr/bin/env bash
# Periodic m4-outflows.sqlite threshold check & dry-run/approved archive wrapper (#A05 SRE-08).
# Runs read-only by default (emits ROTATION_RECOMMENDED if attempt_count >= 8000); pass --apply
# only during an approved maintenance window when the worker container is stopped.
set -euo pipefail
ROOT="${CJ_BETA_ROOT:-/srv/g2c-beta}"
JOURNAL_ROOT="${CJ_BUDGET_JOURNAL_ROOT:-${ROOT}/budget-journal}"
ANCHOR="${CJ_BUDGET_ANCHOR:-${ROOT}/control/budget/adoption.json}"
ARCHIVES_PARENT="${CJ_BUDGET_ARCHIVES_DIR:-${ROOT}/budget-archives}"
COMMON_ENV="${CJ_COMMON_ENV:-${ROOT}/common.env}"
THRESHOLD="${CJ_BUDGET_ARCHIVE_THRESHOLD:-8000}"

exec python3 -m deploy.hk.budget_ledger_archive auto \
  --journal-root "${JOURNAL_ROOT}" \
  --anchor "${ANCHOR}" \
  --archives-parent "${ARCHIVES_PARENT}" \
  --common-env "${COMMON_ENV}" \
  --threshold-rows "${THRESHOLD}" \
  "$@"
