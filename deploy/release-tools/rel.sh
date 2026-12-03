#!/bin/bash
# #2318: the release wrapper every step program used to keep in a session scratchpad (lost 11-27, 12-02, 12-03).
# usage: G2C_RELEASE_WORKTREE=<clean checkout at the release source> rel.sh <script in $G2C_RELEASE_STATE> [args...]
# Runs the script from the state directory, inside the release-source checkout, with no proxy variables and the
# source's locked environment; the last line is always `EXIT <script> <code>`.
set -o pipefail
W=${G2C_RELEASE_WORKTREE:?set G2C_RELEASE_WORKTREE to the clean release-source checkout}
D=${G2C_RELEASE_STATE:-$HOME/.local/share/g2c/b-server-smoke-20261118}
s=${1:?script name required}; shift
case $s in */*|.*) echo "script must be a bare file name in $D" >&2; exit 64;; esac
cd "$W" || exit 9
[ -z "$(git status --porcelain)" ] || { echo "release worktree is not clean: $W" >&2; exit 9; }
env -u HTTP_PROXY -u HTTPS_PROXY -u NO_PROXY -u http_proxy -u https_proxy -u no_proxy -u ALL_PROXY -u all_proxy \
  PYTHONPATH=.:scripts:backend uv run --offline --locked python -B "$D/$s" "$@"
code=$?
echo "EXIT $s $code"
exit $code
