set -eu
# usage (on HK, piped through ssh): sh -s <running app image id>   -- the ledger anchor for step-gate.sh, read with the
# image the API runs now (compose.env CJ_BETA_IMAGE, `docker inspect g2c-beta-api-1 --format '{{.Image}}'`).
IMAGE=${1:?running app image id required}
case $IMAGE in sha256:*) ;; *) echo "sha256 image id required" >&2; exit 2;; esac
[ ${#IMAGE} -eq 71 ] || { echo "sha256 image id required" >&2; exit 2; }
case ${IMAGE#sha256:} in *[!0-9a-f]*) echo "sha256 image id required" >&2; exit 2;; esac
R=/srv/g2c-beta
M=""
for spec in "operator.env:/run/secrets/operator.env" "control:/control" "local-pg-socket:/run/g2c-pg" "backups:/backups" "budget:/budget" "probes/836-platform-release-proof-plan.json:/plan.json" "probes/836-release-export.py:/export.py" "836-platform-release-evidence:/evidence"; do
  M="$M --mount type=bind,src=$R/${spec%%:*},dst=${spec#*:},readonly"
done
# A successful JSON parse must not hide a failed export in a POSIX sh pipeline.
proof=$(docker run --pull=never --rm --network none --read-only --tmpfs /tmp --user 10001:10001 --env-file $R/common.env --entrypoint python $M "$IMAGE" -B /export.py)
printf '%s\n' "$proof" | python3 -c "import json,sys;p=json.load(sys.stdin);print(json.dumps({k:p[k] for k in ('ledger','global_pending','global_active','background_states','memory_states')}))"
