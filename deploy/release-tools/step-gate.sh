#!/bin/bash
# usage: step-gate.sh <starts_at> <ends_at> <ledger_count> <ledger_sha256>   (writes/replaces gate.json; uploads program once)
# Template for one schema step; fill DIR, the identities, the image IDs and the audit below per release (see README.md).
# Times must be written as 2026-12-17T14:00:00.000000+00:00; a trailing Z is rejected by the program.
# Step 27 (76 -> 77, one single step: 0077_i18n_7lang, Refs #1702): before anything reaches HK, every merge in the program's
# SOURCE_CONTAINS (the S27 list) must be an ancestor of SOURCE in a fetched local clone (G2C_REPO, default: this checkout);
# the gate records that list, and the program refuses a gate without exactly that list. SOURCE must be a first-parent commit of a
# freshly fetched origin/main (a side branch carrying the same files never passes), and OLD an ancestor of SOURCE.
# SOURCE must carry the reviewed schema_chain.py (77 is not in CHAIN_FROM) and release program. audit.source_ci is the sha256 of the
# evidence `s54-release-verify.py local $SOURCE <PR>` wrote (G2C_RELEASE_STATE), which it writes only after the
# exact-source main push ci.yml run and every exact-head approval passed; its source and image must be this gate's.
set -euo pipefail
SSH=(ssh -i "${G2C_RELEASE_SSH_KEY:-$HOME/.ssh/g2c-beta.pem}" -o BatchMode=yes root@47.83.147.176)
P=$(cd "$(dirname "$0")" && pwd)/step-release-program.py
REPO=${G2C_REPO:-$(cd "$(dirname "$0")" && git rev-parse --show-toplevel)}
H=$(shasum -a 256 "$P" | cut -d' ' -f1)
DIR=/srv/g2c-beta/probes/step77-release-2026MMDD
SOURCE=FILL_40_HEX OLD=FILL_40_HEX OLD_OPERATOR=FILL_40_HEX
IMAGE_ID=sha256:FILL OPERATOR_IMAGE_ID=sha256:FILL PREVIOUS_IMAGE_ID=sha256:FILL PREVIOUS_OPERATOR_IMAGE_ID=sha256:FILL
AUDIT_REVIEWS='FILL' AUDIT_HK_VERIFY='FILL' AUDIT_RANGE_CHECK='FILL'
STATE=${G2C_RELEASE_STATE:-$HOME/.local/share/g2c/b-server-smoke-20261118}
[[ $# -eq 4 && $DIR =~ ^/srv/g2c-beta/probes/step77-release-20261[12][0-9]{2}$ ]] || { echo "args or DIR not filled" >&2; exit 2; }
for x in "$SOURCE" "$OLD" "$OLD_OPERATOR"; do [[ $x =~ ^[0-9a-f]{40}$ ]] || { echo "identity not filled: $x" >&2; exit 2; }; done
for x in "$IMAGE_ID" "$OPERATOR_IMAGE_ID" "$PREVIOUS_IMAGE_ID" "$PREVIOUS_OPERATOR_IMAGE_ID"; do
  [[ $x =~ ^sha256:[0-9a-f]{64}$ ]] || { echo "image id not filled: $x" >&2; exit 2; }; done
for x in "$AUDIT_REVIEWS" "$AUDIT_HK_VERIFY" "$AUDIT_RANGE_CHECK"; do
  [[ $x =~ [^[:space:]] && ! $x =~ ^[[:space:]]*FILL[[:space:]]*$ ]] || { echo "audit not filled" >&2; exit 2; }; done
[[ $SOURCE != "$OLD" && $SOURCE != "$OLD_OPERATOR" && $3 =~ ^(0|[1-9][0-9]*)$ && $4 =~ ^[0-9a-f]{64}$ ]] \
  || { echo "distinct new source and exact ledger required" >&2; exit 2; }
# The S27 list comes from the program itself (the reviewed, hashed copy), so this script and HK check one list.
LIST=$(python3 - "$P" <<'PY'
import ast,sys
tree=ast.parse(open(sys.argv[1]).read())
[value]=[n.value for n in tree.body if isinstance(n,ast.Assign)and[t.id for t in n.targets if isinstance(t,ast.Name)]==['SOURCE_CONTAINS']]
for k,v in ast.literal_eval(value).items():print(v,k.replace(' ','_'))
PY
)
[[ $(wc -l <<<"$LIST") -eq 12 ]] || { echo "S27 list must have 12 merges" >&2; exit 2; }
git -C "$REPO" cat-file -e "$SOURCE^{commit}" || { echo "SOURCE $SOURCE not in $REPO (fetch first)" >&2; exit 2; }
# A failed fetch is never read as "main did not move": refuse.
git -C "$REPO" fetch -q origin +refs/heads/main:refs/remotes/origin/main \
  || { echo "fetch of origin main failed: nothing written" >&2; exit 2; }
FIRST=$(git -C "$REPO" rev-list --first-parent refs/remotes/origin/main | grep -cx "$SOURCE" || true)
[[ $FIRST == 1 ]] || { echo "SOURCE $SOURCE is not a first-parent commit of origin/main" >&2; exit 2; }
echo "on main: SOURCE $SOURCE (first parent)"
while read -r c name; do
  git -C "$REPO" merge-base --is-ancestor "$c" "$SOURCE" || { echo "NOT IN SOURCE: $name $c" >&2; exit 2; }
  echo "in source: $name $c"
done <<<"$LIST"
# The original running source must also be an ancestor of SOURCE.
git -C "$REPO" cat-file -e "$OLD^{commit}" || { echo "OLD $OLD not in $REPO (fetch first)" >&2; exit 2; }
git -C "$REPO" merge-base --is-ancestor "$OLD" "$SOURCE" || { echo "OLD $OLD is not an ancestor of SOURCE" >&2; exit 2; }
echo "in source: OLD $OLD"
# SOURCE, the approved schema_chain.py (77 is not in CHAIN_FROM) and the exact program that will be uploaded must agree.
CHAIN_BLOB=b3fe42e9c70f38b9114c9ee620ec7ee6ac4418dc
[[ $(git -C "$REPO" rev-parse "$SOURCE:deploy/hk/schema_chain.py") == "$CHAIN_BLOB" ]] \
  || { echo "SOURCE's deploy/hk/schema_chain.py is not the reviewed one (blob $CHAIN_BLOB)" >&2; exit 2; }
git -C "$REPO" show "$SOURCE:deploy/hk/schema_chain.py" | grep -qx 'CHAIN_FROM={59:55,67:63,71:67,76:72}' \
  || { echo "SOURCE's CHAIN_FROM must match the reviewed table (77 is a single step, not in CHAIN_FROM)" >&2; exit 2; }
git -C "$REPO" show "$SOURCE:deploy/release-tools/step-release-program.py" | shasum -a 256 | cut -d' ' -f1 | grep -qx "$H" \
  || { echo "SOURCE release program differs" >&2; exit 2; }
# #3304: do not release an image without a matching reviewed recovery tool.
for f in deploy/hk/memory_erasure_recover_tool.py deploy/release-tools/check-erasure-recover-pins.py; do
  git -C "$REPO" show "$SOURCE:$f" | cmp -s - "$REPO/$f" \
    || { echo "recovery checker must match SOURCE: $f" >&2; exit 2; }
done
python3 -B "$REPO/deploy/release-tools/check-erasure-recover-pins.py" --commit "$SOURCE" \
  || { echo "recovery pin mismatch: nothing written" >&2; exit 2; }
echo "in source: single-step 77 (schema_chain.py blob $CHAIN_BLOB)"
# Images built from #2466 (f0fdb46c) up to its fix #2473 (9b18b62c) refuse to start in HK (common.env carries the
# skip-intake names that #2466 registered in LIO_SWITCHES). SOURCE must contain 9b18b62c; the two running identities
# must not be in that range either, since a failed step rolls back to them.
BROKEN_FROM=f0fdb46ce26098df1abdc6898f4ca3446d39f05e FIXED_BY=9b18b62ccf0a0969fb7e12820985da5b7d78e441
git -C "$REPO" merge-base --is-ancestor "$FIXED_BY" "$SOURCE" || { echo "SOURCE lacks #2473 $FIXED_BY" >&2; exit 2; }
for x in "$OLD" "$OLD_OPERATOR"; do
  git -C "$REPO" cat-file -e "$x^{commit}" || { echo "previous identity $x not in $REPO (fetch first)" >&2; exit 2; }
  if git -C "$REPO" merge-base --is-ancestor "$BROKEN_FROM" "$x" && ! git -C "$REPO" merge-base --is-ancestor "$FIXED_BY" "$x"; then
    echo "previous identity $x is built from #2466 without #2473: it refuses to start in HK" >&2; exit 2; fi
done
# audit.source_ci: bound to the local verify evidence of this SOURCE and IMAGE_ID (never typed by hand).
EVIDENCE=$STATE/release-20261119-${SOURCE:0:8}-evidence.json
AUDIT_SOURCE_CI=$(python3 - "$EVIDENCE" "$SOURCE" "$IMAGE_ID" <<'PY'
import hashlib,json,sys
from pathlib import Path
path,source,image=Path(sys.argv[1]),sys.argv[2],sys.argv[3]
raw=path.read_bytes();values=json.loads(raw)
if values.get('source')!=source or values.get('image')!=image or (values.get('primary') or {}).get('source')!=source:
    raise SystemExit('s54-release-verify.py local evidence is not for this SOURCE and IMAGE_ID')
print('s54-release-verify.py local %s sha256=%s'%(path.name,hashlib.sha256(raw).hexdigest()))
PY
) || { echo "no matching s54-release-verify.py local evidence in $STATE: run it first; nothing written" >&2; exit 2; }
echo "audit.source_ci: $AUDIT_SOURCE_CI"
timeout 30 "${SSH[@]}" "test -d $DIR || mkdir -m 0700 $DIR; test -e $DIR/step-release-program.py || cat > $DIR/step-release-program.py; chmod 0600 $DIR/step-release-program.py; sha256sum $DIR/step-release-program.py | cut -d' ' -f1" < "$P" | grep -qx "$H"
# All values travel as one base64 JSON argument, so audit text needs no shell quoting on either side.
ARGS=$(python3 -c 'import base64,json,sys;print(base64.b64encode(json.dumps(sys.argv[1:]).encode()).decode())' \
  "$1" "$2" "$3" "$4" "$H" "$DIR" "$SOURCE" "$OLD" "$OLD_OPERATOR" "$IMAGE_ID" "$OPERATOR_IMAGE_ID" \
  "$PREVIOUS_IMAGE_ID" "$PREVIOUS_OPERATOR_IMAGE_ID" "$AUDIT_REVIEWS" "$AUDIT_HK_VERIFY" "$AUDIT_RANGE_CHECK" "$AUDIT_SOURCE_CI")
timeout 60 "${SSH[@]}" "python3 - '$ARGS'" <<'PY'
import ast,base64,hashlib,json,os,sys
from pathlib import Path
(start,end,count,ledger,script,directory,source,old,old_operator,image,operator,previous,previous_operator,
 reviews,hk_verify,range_check,source_ci)=json.loads(base64.b64decode(sys.argv[1]))
R=Path('/srv/g2c-beta')
program=Path(directory)/'step-release-program.py'
if hashlib.sha256(program.read_bytes()).hexdigest()!=script:raise SystemExit('uploaded program differs')
tree=ast.parse(program.read_text())
[value]=[n.value for n in tree.body if isinstance(n,ast.Assign)and[t.id for t in n.targets if isinstance(t,ast.Name)]==['SOURCE_CONTAINS']]
files=('common.env','api.env','worker.env','operator.env','switches/switches.env','deploy/hk/compose.yaml','deploy/hk/compose.local-pg.yaml')
gate=dict(source=source,previous_source=old,previous_operator_source=old_operator,script_sha256=script,starts_at=start,ends_at=end,
  source_contains=ast.literal_eval(value),
  independent_review_approved=True,
  configuration_sha256={n:hashlib.sha256((R/n).read_bytes()).hexdigest() for n in files},
  selector_sha256=hashlib.sha256((R/'compose.env').read_bytes()).hexdigest(),
  image_id=image,operator_image_id=operator,previous_image_id=previous,previous_operator_image_id=previous_operator,
  ledger=dict(count=int(count),sha256=ledger),
  audit=dict(reviews=reviews,hk_verify=hk_verify,range_check=range_check,source_ci=source_ci))
p=Path(directory)/'gate.json'; tmp=p.with_suffix('.tmp')
fd=os.open(str(tmp),os.O_WRONLY|os.O_CREAT|os.O_TRUNC|os.O_NOFOLLOW,0o600)
with os.fdopen(fd,'w') as f:json.dump(gate,f,sort_keys=True);f.flush();os.fsync(f.fileno())
tmp.replace(p)
print(json.dumps(dict(gate_sha256=hashlib.sha256(p.read_bytes()).hexdigest(),starts_at=start,ends_at=end,ledger=gate['ledger'],
  source=source,source_contains=len(gate['source_contains']))))
PY
