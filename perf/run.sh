#!/bin/sh
# perf/run.sh <up|down|fakes|logs|load ...>  — local HK-stack replica; never touches Hong Kong.
set -e
HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$HERE/.." && pwd)"
export CJ_BETA_IMAGE="${CJ_BETA_IMAGE:-g2c-perf:rig}" CJ_BETA_OPERATOR_IMAGE="${CJ_BETA_IMAGE:-g2c-perf:rig}"
EXTRA=""; [ "${RIG_HK2CPU:-0}" = 1 ] && EXTRA="$HERE/compose.hk2cpu.yaml"
dc() { docker compose -p g2c-perf -f "$ROOT/deploy/hk/compose.yaml" -f "$ROOT/deploy/hk/compose.local-pg.yaml" -f "$HERE/compose.override.yaml" ${EXTRA:+-f "$EXTRA"} --project-directory "$HERE" "$@"; }
cmd="$1"; shift || true
case "$cmd" in
  start) dc up -d --wait api worker fakes ;;
  down) dc --profile load down -v --remove-orphans ;;
  load) mkdir -p "$HERE/out"; dc --profile load run --rm --no-deps loadgen "$@" ;;
  *) dc "$cmd" "$@" ;;
esac
