#!/bin/sh
# perf/build.sh <source-dir> — build the rig image from any checkout (same deploy/Dockerfile as Hong Kong), tag g2c-perf:rig.
set -e
HERE="$(cd "$(dirname "$0")" && pwd)"; SRC="$(cd "${1:-$HERE/..}" && pwd)"
. "$HERE/../scripts/env.sh" 2>/dev/null || true
[ -f "$HERE/.rig/ca/ca.pem" ] || python3 "$HERE/gen_ca.py"
docker build --platform=linux/arm64 -f "$SRC/deploy/Dockerfile" -t g2c-perf-base:src "$SRC"
docker build --platform=linux/arm64 -f "$HERE/Dockerfile.rig" --build-arg BASE=g2c-perf-base:src -t g2c-perf:rig "$HERE/.rig/ca"
