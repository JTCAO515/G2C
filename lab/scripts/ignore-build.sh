#!/bin/sh
# Vercel "Ignored Build Step": exit 0 skips the build, exit 1 builds.
# Runs from lab/. Skips pushes that leave lab/ untouched, but always builds a
# redeploy of the same commit (needed after adding env vars such as keys).
p="$VERCEL_GIT_PREVIOUS_SHA"
if [ -n "$p" ] && [ "$p" = "$VERCEL_GIT_COMMIT_SHA" ]; then exit 1; fi
if git cat-file -e "$p^{commit}" 2>/dev/null; then git diff --quiet "$p" HEAD -- .; exit $?; fi
if [ "$VERCEL_ENV" = production ]; then git diff --quiet HEAD^ HEAD -- .; exit $?; fi
exit 1
