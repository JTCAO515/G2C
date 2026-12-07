#!/bin/zsh
# Captures the eight real screens make_app_store.py frames (#2343).
# Usage: capture_app_store.sh <simulator-udid> <CJProbeApp.app> <rawdir>
#   simulator: iPhone 17 Pro Max, iOS 27.2 (screenshots are 1320 x 2868)
#   app: a Debug build of CJProbeApp, as docs/design/redesign/screens/README.md builds it
#        (INFOPLIST_PREPROCESSOR_DEFINITIONS="G2C_DEBUG_LOCAL_NETWORK=1 G2C_TOOLS_PREVIEW_PLIST=1")
# Every screen runs on the probe's local sample data (--lio-preview); nothing signs in or goes online.
# Only features in tooling/release/app_flags.json release.on are shown: G2C_RD_CHAT_HOME_ENABLED,
# G2C_RD_TRIP_HOME_ENABLED, G2C_RD_TOOLS_GROUPS_ENABLED.
set -e
udid=$1; app=$2; raw=$3
mkdir -p "$raw"
xcrun simctl bootstatus "$udid" -b >/dev/null
xcrun simctl status_bar "$udid" override --time 9:41 --batteryState charged --batteryLevel 100 --cellularBars 4 --wifiBars 3
xcrun simctl install "$udid" "$app"
shot() {  # name language arguments...
  local name=$1 language=$2; shift 2
  xcrun simctl terminate "$udid" space.go2china.foundation.local 2>/dev/null || true
  xcrun simctl launch "$udid" space.go2china.foundation.local --lio-preview "$@" \
    -cj.ui.language.v1 "$language" -lio.ui.appearance.v1 light >/dev/null
  sleep 5
  xcrun simctl io "$udid" screenshot --type=png "$raw/$name-$language.png" >/dev/null 2>&1
}
for language in en zh-Hans; do
  shot s1-chat "$language" --lio-chat-home-redesign
  shot s2-before "$language" --lio-trip-home-preview before --lio-initial-tab trips
  shot s3-china "$language" --lio-trip-home-preview china --lio-initial-tab trips
  shot s4-tools "$language" --lio-tools-preview --lio-trip-home-preview china --lio-initial-tab tools --lio-rd-tools-groups
done
