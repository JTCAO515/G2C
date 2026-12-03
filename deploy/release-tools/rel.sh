#!/bin/bash
# #2318: the release wrapper each step program used to keep in a session scratchpad (lost 11-27, 12-02, 12-03).
# usage: G2C_RELEASE_WORKTREE=<clean checkout at the release source> rel.sh <tool in this directory> [args...]
# Runs the reviewed tool from this directory (never a copy in the state directory), from the release-source
# checkout, with no proxy variables and the source's locked environment. Prints the tools checkout and always
# ends with `EXIT <tool> <code>`.
set -o pipefail
s=${1:-}
done_() { echo "EXIT ${s:--} $1"; exit "$1"; }
fail() { echo "$1" >&2; done_ "$2"; }
[ -n "$s" ] || fail 'tool name required' 64
shift
case $s in */*|.*|'') fail "tool must be a bare file name in deploy/release-tools" 64;; esac
T=$(cd "$(dirname "$0")" && pwd -P) || fail 'tools directory unavailable' 9
[ -f "$T/$s" ] || fail "no such reviewed tool: $T/$s" 64
st=$(git -C "$T" status --porcelain) || fail "tools directory is not a git checkout: $T" 9
[ -z "$st" ] || fail "tools checkout is not clean: $T" 9
echo "tools $(git -C "$T" rev-parse HEAD) $T" >&2
W=${G2C_RELEASE_WORKTREE:-}
[ -n "$W" ] || fail 'set G2C_RELEASE_WORKTREE to the clean release-source checkout' 64
D=${G2C_RELEASE_STATE:-$HOME/.local/share/g2c/b-server-smoke-20261118}
case $D in /*) ;; *) fail 'G2C_RELEASE_STATE must be an absolute path' 64;; esac
cd "$W" || fail "release worktree unavailable: $W" 9
st=$(git status --porcelain) || fail "release worktree is not a git checkout: $W" 9
[ -z "$st" ] || fail "release worktree is not clean: $W" 9
env -u HTTP_PROXY -u HTTPS_PROXY -u NO_PROXY -u http_proxy -u https_proxy -u no_proxy -u ALL_PROXY -u all_proxy \
  G2C_RELEASE_STATE="$D" PYTHONPATH=.:scripts:backend uv run --offline --locked python -B "$T/$s" "$@"
done_ $?
