#!/bin/sh
# Vercel "Ignored Build Step": exit 0 skips the build, exit 1 builds.
# Runs from lab/. Skips preview builds and pushes that leave lab/ untouched,
# while always building a redeploy of the same commit (needed after env changes).
if [ "$VERCEL_ENV" = preview ]; then exit 0; fi
p="$VERCEL_GIT_PREVIOUS_SHA"
if [ -n "$p" ] && [ "$p" = "${VERCEL_GIT_COMMIT_SHA:-$(git rev-parse HEAD)}" ]; then exit 1; fi
if [ -n "$p" ] && git cat-file -e "$p^{commit}" 2>/dev/null; then git diff --quiet "$p" HEAD -- .; exit $?; fi
if git rev-parse -q --verify HEAD^ >/dev/null 2>&1; then git diff --quiet HEAD^ HEAD -- .; exit $?; fi
exit 1
