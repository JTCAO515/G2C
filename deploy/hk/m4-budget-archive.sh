#!/bin/sh
# Periodic m4-outflows.sqlite threshold check & dry-run/approved archive wrapper (#A05 SRE-08 / P1-2).
# Runs inside the release container image (uid 10001:10001, --network=none, --read-only) matching HK host layout
# (/srv/g2c-beta/budget and /srv/g2c-beta/control/budget; host has no g2c-beta user and only Python 3.6).
# Read-only by default; pass --apply only during an approved maintenance window when worker is stopped.
set -eu
ROOT="${CJ_BETA_ROOT:-/srv/g2c-beta}"
BUDGET_DIR="${CJ_BUDGET_JOURNAL_ROOT:-${ROOT}/budget}"
CONTROL_BUDGET_DIR="${CJ_BUDGET_CONTROL_DIR:-${ROOT}/control/budget}"
ARCHIVES_PARENT="${CJ_BUDGET_ARCHIVES_DIR:-${ROOT}/budget-archives}"
COMMON_ENV="${CJ_COMMON_ENV:-${ROOT}/common.env}"
THRESHOLD="${CJ_BUDGET_ARCHIVE_THRESHOLD:-8000}"
IMAGE="${BUDGET_ARCHIVE_IMAGE:?BUDGET_ARCHIVE_IMAGE must be set (e.g. from /srv/g2c-beta/m4-budget-archive.env)}"

MOUNT_MODE="ro"
APPLY=0
for arg in "$@"; do
  if [ "$arg" = "--apply" ]; then
    MOUNT_MODE="rw"
    APPLY=1
  fi
done

CURRENT_LIMITS="{}"
if [ -f "${COMMON_ENV}" ] && [ ! -L "${COMMON_ENV}" ]; then
  EXTRACTED="$(awk -F= '/^[[:space:]]*CJ_M4_LIMITS_JSON[[:space:]]*=/{sub(/^[^=]*=/,""); gsub(/^[[:space:]]+|[[:space:]]+$/,""); print; exit}' "${COMMON_ENV}")"
  if [ -n "${EXTRACTED}" ]; then
    CURRENT_LIMITS="${EXTRACTED}"
  fi
fi

if [ "${APPLY}" -eq 1 ]; then
  exec /usr/bin/docker run --rm --pull=never --network=none --read-only --tmpfs /tmp \
    --user 10001:10001 --cap-drop ALL --security-opt no-new-privileges --memory 256m \
    --mount "type=bind,src=${BUDGET_DIR},dst=/budget,rw" \
    --mount "type=bind,src=${CONTROL_BUDGET_DIR},dst=/control/budget,rw" \
    --mount "type=bind,src=${ARCHIVES_PARENT},dst=/budget-archives,rw" \
    --entrypoint python "${IMAGE}" -B -m deploy.hk.budget_ledger_archive auto \
    --journal-root /budget \
    --anchor /control/budget/adoption.json \
    --archives-parent /budget-archives \
    --current-limits-json "${CURRENT_LIMITS}" \
    --threshold-rows "${THRESHOLD}" \
    "$@"
elif [ -d "${ARCHIVES_PARENT}" ] && [ ! -L "${ARCHIVES_PARENT}" ]; then
  exec /usr/bin/docker run --rm --pull=never --network=none --read-only --tmpfs /tmp \
    --user 10001:10001 --cap-drop ALL --security-opt no-new-privileges --memory 256m \
    --mount "type=bind,src=${BUDGET_DIR},dst=/budget,${MOUNT_MODE}" \
    --mount "type=bind,src=${CONTROL_BUDGET_DIR},dst=/control/budget,${MOUNT_MODE}" \
    --mount "type=bind,src=${ARCHIVES_PARENT},dst=/budget-archives,ro" \
    --entrypoint python "${IMAGE}" -B -m deploy.hk.budget_ledger_archive auto \
    --journal-root /budget \
    --anchor /control/budget/adoption.json \
    --archives-parent /budget-archives \
    --current-limits-json "${CURRENT_LIMITS}" \
    --threshold-rows "${THRESHOLD}" \
    "$@"
else
  exec /usr/bin/docker run --rm --pull=never --network=none --read-only --tmpfs /tmp \
    --user 10001:10001 --cap-drop ALL --security-opt no-new-privileges --memory 256m \
    --mount "type=bind,src=${BUDGET_DIR},dst=/budget,${MOUNT_MODE}" \
    --mount "type=bind,src=${CONTROL_BUDGET_DIR},dst=/control/budget,${MOUNT_MODE}" \
    --entrypoint python "${IMAGE}" -B -m deploy.hk.budget_ledger_archive auto \
    --journal-root /budget \
    --anchor /control/budget/adoption.json \
    --archives-parent /tmp/budget-archives-absent \
    --current-limits-json "${CURRENT_LIMITS}" \
    --threshold-rows "${THRESHOLD}" \
    "$@"
fi
