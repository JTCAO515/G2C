#!/bin/bash
# Turn one Lio switch on or off in /srv/g2c-beta/worker.env (step-16 annex s-step66-lio-switches.md, C9 12-03).
# Derived from s-step61-scripts/s-common-flag.sh (726a01c4). Differences:
# - target is worker.env, which also holds the worker's secrets: the file is never copied and no line of it is
#   printed. Only its sha256 is reported. `set` appends exactly one line, `unset` deletes exactly that line.
# - three keys only, one per run; `set` takes only `on` (the readers accept off/on and raise per answer on anything
#   else while health stays green; off means `unset`, the reader's default).
# - only the worker is recreated (api untouched); about half a minute of worker downtime, messages queue meanwhile.
#   Tell the coordinator before every run that changes something.
# - read-back runs load_secret_environment('worker') in a short-lived process inside the running worker and prints
#   only these three keys (they are read by the process itself, so `docker exec env` cannot see them).
# Step-17 extension (s-step67-deepseek.md, #2299 option A; built on b7c1e8a6, whose three keys behave as before):
# - CJ_MODEL_PROVIDER, `set` takes only `deepseek`; off means `unset` (the reader's default is dashscope).
# - `set CJ_MODEL_PROVIDER=deepseek` requires exactly one CJ_DEEPSEEK_API_KEY line in worker.env (written by JT
#   alone) and neither name in common.env or api.env; the image must register both in MODEL_SUPPLIER_KEYS.
# - CJ_DEEPSEEK_API_KEY itself can never be set or unset here. Every run checks that all lines other than the target
#   key's are byte for byte unchanged. `show` reports how many times its name occurs and whether the worker's loader
#   reads it ("loaded"); its value never leaves the worker process.
# Step-21 extension (s-step68-memory-switches.md, M-5/M-3; built on 17ce70d3, whose four keys behave as before):
# - CJ_LIO_PLAN_MEMORY and CJ_LIO_MEMORY_USED, `set` takes only `on`; off means `unset` (the readers' default).
#   The image must register the key itself in LIO_SWITCHES (58.1 registered both).
# - `set` of either needs exactly one CJ_LIO_MEMORY_GUARD=on line in worker.env (GUARD keeps health/religion items
#   out of what memory hands the model). `unset CJ_LIO_MEMORY_GUARD` is NOT further restricted by them (its 17ce70d3
#   behaviour is kept): take the memory keys off first by procedure.
# - CJ_LIO_TRIP_AUTOSAVE is retired (#2657 batch 1; JT chose no automatic save, privacy policy 1.4): no image after the
#   retirement registers it, so a worker.env line of it would stop the worker from starting. This script never writes
#   it in any form (the s-step68 `--unset` / `--restore` pair is gone; Hong Kong has no such line, C9 12-09), and every
#   run but `show` and `rollback-check` refuses while worker.env holds it; `show` reports its count as `retired`.
# - CJ_LIO_ANSWER_RICH lives in api.env and is handled by s-api-flag.sh (same lock).
# Step-17 ⑦ extension (s-step67-deepseek.md ⑦, JT 12-07: the two Lab switches go on with DeepSeek; built on 17ce70d3,
# whose four keys behave as before):
# - CJ_LIO_PROMPT_V2 (Lab prompt v-71470e56) and CJ_LIO_TARGETED_MAX (targeted max thinking), `set` takes only `1`;
#   off means `unset` (the readers' default). The image must register the key itself (C2 12-07: in
#   LIO_SWITCHES, worker only; first registered after 86effffb, shipped by step 16).
# - Order, checked on worker.env lines (names and these fixed values only), `unchecked` included:
#     on:  GUARD -> CJ_MODEL_PROVIDER=deepseek -> CJ_LIO_PROMPT_V2 -> CJ_LIO_TARGETED_MAX
#     off: CJ_LIO_TARGETED_MAX -> CJ_LIO_PROMPT_V2 -> CJ_MODEL_PROVIDER -> GUARD
#   `set CJ_LIO_PROMPT_V2` needs CJ_MODEL_PROVIDER=deepseek (and so GUARD) in worker.env; `set CJ_LIO_TARGETED_MAX` needs CJ_LIO_PROMPT_V2=1;
#   `unset CJ_LIO_PROMPT_V2` is refused while CJ_LIO_TARGETED_MAX is there; `unset CJ_MODEL_PROVIDER` is refused while either is there.
#   `unset CJ_LIO_MEMORY_GUARD` is also refused while either is there (a hand-edited file only; Opus s67w P3-4).
#   Unsetting CJ_LIO_TARGETED_MAX is never restricted, so every state the script can write can be undone (one recreate
#   per key). Exception, as in 17ce70d3: a duplicated switch line refuses every run (the loader refuses it too); fix by hand.
# - `rollback-check`: read-only, no lock, no recreate. Exit 0 only when none of the names in NEWER (the two Lab keys,
#   CJ_LIO_FACT_BLOCKS #2435, CJ_LIO_ARRIVAL_BUTTON #1595, CJ_LIO_SAFETY_LINES #2529) is a line of worker.env or api.env,
#   and neither of the last two is a line of common.env. Images 86effffb (step 15) and 7c355eb1 do not register them
#   and their loader refuses an unknown name in those files, so the container would not start: run it right before an
#   image rollback or quick-restore, and stop on a non-zero exit. It covers only these names: an image older than d3422fb3 (b7c1e8a6 and before) also lacks CJ_MODEL_PROVIDER / CJ_DEEPSEEK_API_KEY, which
#   step 17 ⑥ removes first (present counts are reported for them, not checked).
# Unified 12-07 (coordinator): one script for steps 16, 17 and 21 (12-18, 12-19, 12-21); built on 17ce70d3 by merging
#   s-step68 6c7eaebd (memory switches; its AUTOSAVE pair is retired) and s-step67 2d24cb15 (Lab switches, rollback-check), plus:
# - `lab-off`: the emergency DeepSeek undo in one write and one recreate. It removes the CJ_LIO_TARGETED_MAX,
#   CJ_LIO_PROMPT_V2 and CJ_MODEL_PROVIDER lines (whichever are there) and keeps GUARD and every other line byte for
#   byte. Without an argument it is a dry run: it writes nothing and prints the lines it would remove (name and value,
#   values other than this script's own are shown as "unexpected"), the file's sha256 and the exact confirm command.
#   `lab-off <that sha256>` then does it, only if worker.env is still byte for byte the file the dry run read.
# CJ_LIO_FACT_BLOCKS (#2435, s-step66 F; coordinator 12-07, on 12-20): reviewed fact blocks in the answer prompt.
#   `set CJ_LIO_FACT_BLOCKS=1` / `unset CJ_LIO_FACT_BLOCKS <sha256|unchecked>`, worker.env, one recreate each. Only `1`
#   is written (the reader treats any other value as off and leaves an audit code). The image must register it (#2450,
#   7aaeed02: LIO_SWITCHES, worker only). No order with any other key: it does not need GUARD or DeepSeek, nothing
#   needs it, and `lab-off` leaves it. rollback-check still counts it, so it must be unset before an image rollback.
# CJ_LIO_ARRIVAL_BUTTON (#1595, coordinator 12-07; not on yet): the Arrival Mode button under entry/landing answers.
#   `set CJ_LIO_ARRIVAL_BUTTON=on` / `unset CJ_LIO_ARRIVAL_BUTTON <sha256|unchecked>`, worker.env only, one recreate each.
#   Only `on` is written: the reader takes only off/on and reads it after the answer is made (worker.py, no try), so a
#   wrong value would fail entry answers alone and quietly. Never in common.env (#2466: a LIO_SWITCHES name already in
#   the environment makes the loader refuse to start) or api.env (the API does not read it, and an image older than
#   bdbb25ca refuses it there); `set` refuses while either file holds the name. The image must register it (first in
#   bdbb25ca, LIO_SWITCHES, worker only); every image older than bdbb25ca (8c80b542 of step 16 included) does not, so
#   rollback-check counts it in worker.env, api.env and common.env. rollback-check does not know the target image, so
#   it refuses while the line is there even when the target registers it: unset it before every image rollback or
#   quick-restore. No order with any other key; `lab-off` leaves it. Turn it on only after the App build with
#   G2CArrivalModeEnabled is out and the rollback target registers it (#1595 comment 7486696403).
# CJ_LIO_SAFETY_LINES (#2527/#2529, coordinator 12-08; registered only, whether Hong Kong turns it on is decided apart):
#   safety must-include lines appended after the answer (lio_safety). `set CJ_LIO_SAFETY_LINES=1` /
#   `unset CJ_LIO_SAFETY_LINES <sha256|unchecked>`, worker.env only, one recreate each. Only `1` is written: the reader
#   takes only 0/1 and raises before the model call on anything else (worker.py and local_lio_exploration.py, both in
#   the worker), so a wrong value would fail Lio answers. Off is `unset` (the reader's default 0). Never in common.env
#   (#2466) or api.env (the API does not read it); `set` refuses while either file holds the name. The image must
#   register it (first by the #2529 change, LIO_SWITCHES, worker only); every older image does not, so rollback-check
#   counts it in worker.env, api.env and common.env, as ARRIVAL. No order with any other key; `lab-off` leaves it.
# CJ_LIO_DIALOGUE_HISTORY and CJ_LIO_DIALOGUE_HISTORY_SUBJECTS_JSON (P0-A, #2577/#2580, merged 0e595168; when and for
#   whom Hong Kong turns it on is the coordinator's): the answer context alternates traveler and Lio messages
#   (lio_dialogue_history, read by the worker only). worker.env only, one recreate each; never common.env (#2466) or
#   api.env (`set` refuses while either holds the name), as SAFETY. The switch takes only `1` (the reader treats any
#   other value as off with an audit line). The list is required (absent, empty or unreadable = off for everybody):
#   `all` (exactly, every signed-in account) or one to 256 distinct invited subjects, given comma-separated
#   (m4-synthetic-...; each must be in common.env's CJ_BETA_SUBJECTS_JSON) and written as a compact JSON array.
#   Read-backs show the list only as `all` or `n=<count>`, never a subject. Order: the list first, then the switch;
#   `set CJ_LIO_DIALOGUE_HISTORY=1` needs the list line. Unsetting either is never restricted (the switch without a
#   list is off). To change the list: unset it, then set the new one (the switch may stay). The image must register
#   both (first by #2580); every older image does not, so rollback-check counts both in worker.env, api.env and
#   common.env: unset both before rolling back to an image built before 0e595168. `lab-off` leaves them.
# CJ_LIO_ENTRY_RULES (#1731 / P0-3, #2576/#2578, merged 190c0b81; when Hong Kong turns it on is the coordinator's):
#   visa and arrival-card questions answered from the arrival rules table (lio_entry_rules, read by the worker only).
#   `set CJ_LIO_ENTRY_RULES=1` / `unset CJ_LIO_ENTRY_RULES <sha256|unchecked>`, worker.env only, one recreate each.
#   Only `1` is written: the reader takes only 0/1 and raises on anything else, which fails visa answers. Off is
#   `unset` (the reader's default 0). No subject list (on for everybody it reaches; the worker assembles the entry
#   dispatch only for accounts in both the demo and national rosters). Never in common.env (#2466) or api.env (the API
#   does not read it); `set` refuses while either holds the name, as SAFETY. The image must register it (first by
#   #2578); every older image does not, so rollback-check counts it in worker.env, api.env and common.env: unset it
#   before rolling back to an image built before 190c0b81. No order with any other key; `lab-off` leaves it.
# CJ_LIO_NO_TRAILING_QUESTION (#2650, #2975, merged efc0d333; when Hong Kong turns it on is the coordinator's): a flat
#   answer that has answered the question stops there, with no optional closing question, offer or menu (lio_prompt,
#   read by the worker only, and only on the template answer path: CJ_LIO_PROMPT_TEMPLATE=1 in common.env).
#   `set CJ_LIO_NO_TRAILING_QUESTION=1` / `unset CJ_LIO_NO_TRAILING_QUESTION <sha256|unchecked>`, worker.env only, one
#   recreate each. Only `1` is written: the reader is off unless the value is exactly 1 (anything else is off with the
#   audit code LIO_SWITCH_INVALID). Off is `unset`. No subject list. `set` also needs exactly one common.env line
#   CJ_LIO_PROMPT_TEMPLATE=1, or the switch would do nothing (that line's value is compared, never printed; unset is
#   never restricted). Never in common.env (#2466) or api.env (the API does not read it); `set` refuses while either
#   holds the name, as SAFETY. The image must register it (first by #2975); every older image does not, so
#   rollback-check counts it in worker.env, api.env and common.env: unset it before rolling back to an image built
#   before efc0d333. No order with any other key; `lab-off` leaves it.
# CJ_LIO_SAFETY_FIRST (#3076, registered by #3078, merged 9773f466; Hong Kong turns it on after S24, coordinator 1356):
#   a Lio message about a danger to life or another high-risk matter gets the reviewed safety lines first and changes
#   no memory that turn, before any answer branch (cj_api.lio_safety_first, read by the worker only: agent worker.py).
#   `set CJ_LIO_SAFETY_FIRST=1` / `unset CJ_LIO_SAFETY_FIRST <sha256|unchecked>`, worker.env only, one recreate each.
#   Only `1` is written: the reader takes exactly '0' or '1' and fails the answer on anything else. Off is `unset`.
#   Never in common.env (#2466) or api.env (the API does not read it); `set` refuses while either holds the name, as
#   SAFETY. The image must register it (first by #3078); every older image does not (S23 4d5cebfe included), so
#   rollback-check counts it in worker.env, api.env and common.env: unset it before rolling back to an image built
#   before 9773f466. One order (coordinator 1207, 1210): CJ_LIO_MEMORY_COMMANDS may only be on while this switch is,
#   so `unset CJ_LIO_SAFETY_FIRST` is refused while worker.env holds any CJ_LIO_MEMORY_COMMANDS line, `unchecked`
#   included (this script never writes that name; take it off first by its own procedure). `lab-off` leaves it.
# CJ_LIO_INTAKE_DEDUPE (#3317, registered by the same PR, merged 1c9a8e1c; Hong Kong turns it on after S25, coordinator
#   12-16, JT choice A): a field name the model repeats in the intake's unknown_fields is kept once instead of refusing
#   the intake (cj_api.lio_flat_intake.dedupe_enabled, read by the worker only). `set CJ_LIO_INTAKE_DEDUPE=1` /
#   `unset CJ_LIO_INTAKE_DEDUPE <sha256|unchecked>`, worker.env only, one recreate each. Only `1` is written: the reader
#   takes '1' as on and anything else as off. Never in common.env (#2466) or api.env; `set` refuses while either holds
#   the name, as SAFETY. The image must register it (first by #3317; S24 59fef782 does); every older image does not, so
#   rollback-check counts it in worker.env, api.env and common.env: unset it before rolling back to an image built
#   before 1c9a8e1c. No order with any other key; `lab-off` leaves it.
# CJ_LIO_HARNESS and CJ_LIO_HARNESS_SUBJECTS_JSON (build 100, #2657/#2687, registered by #2814, merged 16c61426; when and
#   for whom Hong Kong turns it on is the coordinator's): the new Lio chain answers a listed account's turn before the
#   old one (lio_harness.switch, read by the worker only). As the dialogue-history pair above: worker.env only, one
#   recreate each; never common.env (#2466) or api.env (`set` refuses while either holds the name); the switch takes
#   only `1`; the list first, then the switch (`set CJ_LIO_HARNESS=1` needs the list line, exactly as this script
#   writes it: a hand-written `all` or any other value there is refused); unsetting either is never
#   restricted (either line alone is off); to change the list, unset it and set the new one; read-backs show the list
#   only as `n=<count>`. Two differences:
#   - the list takes one to 256 distinct trial subjects (m4-synthetic-demo-<12>), each in common.env's
#     CJ_BETA_SUBJECTS_JSON: the new chain only takes accounts with the national tools and the buffered turn. In Hong
#     Kong the national tools go to the trial accounts only (the buffered turn to them and the assembly pair), so any
#     other subject would fall back to the old chain on every turn;
#   - `all` cannot be written here (the reader takes it; this script does not until the coordinator says so). A
#     hand-written `all` is still shown as `all`.
#   The image must register both (first by #2814); every older image does not, so rollback-check counts both in
#   worker.env, api.env and common.env: unset both before rolling back to an image built before 16c61426. `lab-off`
#   leaves them. While CJ_LIO_MEMORY_MASK is on the new chain declines every turn (audit `declined:memory_mask`): the
#   lines are harmless then, and do nothing. The other three names of the chain (CJ_LIO_HARNESS_EFFORT, _DECLINE,
#   _PII_MASK) are registered by the image but cannot be written here yet.
# CJ_LIO_SAVE_WORDING (#3325, registered by #3345, merged fee19912; when Hong Kong turns it on is the coordinator's): one
#   sentence after the worker's answer prompt, so a remembered preference is not said to be saved by the trip card
#   (lio_prompt.save_wording, read by the worker only). `set CJ_LIO_SAVE_WORDING=1` /
#   `unset CJ_LIO_SAVE_WORDING <sha256|unchecked>`, worker.env only, one recreate each. Only `1` is written: the reader is
#   off unless the value is exactly 1. Never in common.env (#2466) or api.env; `set` refuses while either holds the name,
#   as SAFETY. The image must register it (first by #3345; S25.1 88ee21d4 does not); every older image does not, so
#   rollback-check counts it in worker.env, api.env and common.env: unset it before rolling back to an image built before
#   fee19912. No order with any other key; `lab-off` leaves it.
# usage: s-worker-flag.sh set KEY=on                       (the three Lio switches and the two memory switches)
#        s-worker-flag.sh set CJ_MODEL_PROVIDER=deepseek
#        s-worker-flag.sh set CJ_LIO_PROMPT_V2=1 | s-worker-flag.sh set CJ_LIO_TARGETED_MAX=1
#        s-worker-flag.sh set CJ_LIO_FACT_BLOCKS=1
#        s-worker-flag.sh set CJ_LIO_ARRIVAL_BUTTON=on
#        s-worker-flag.sh set CJ_LIO_SAFETY_LINES=1
#        s-worker-flag.sh set CJ_LIO_DIALOGUE_HISTORY_SUBJECTS_JSON=all|<subject>[,<subject>...]
#        s-worker-flag.sh set CJ_LIO_DIALOGUE_HISTORY=1
#        s-worker-flag.sh set CJ_LIO_ENTRY_RULES=1
#        s-worker-flag.sh set CJ_LIO_NO_TRAILING_QUESTION=1
#        s-worker-flag.sh set CJ_LIO_SAFETY_FIRST=1
#        s-worker-flag.sh set CJ_LIO_INTAKE_DEDUPE=1
#        s-worker-flag.sh set CJ_LIO_SAVE_WORDING=1
#        s-worker-flag.sh set CJ_LIO_HARNESS_SUBJECTS_JSON=<trial subject>[,<trial subject>...]
#        s-worker-flag.sh set CJ_LIO_HARNESS=1
#        s-worker-flag.sh rollback-check
#        s-worker-flag.sh unset KEY <sha256-before-the-set|unchecked>
#            the sha256 is the "before" value printed by the `set` run being undone. The line is removed only if the
#            result equals it byte for byte; otherwise nothing is written (stop and tell the coordinator).
#            `unchecked` skips that comparison; use it only when the coordinator says so.
#            Order (#2384): `set CJ_MODEL_PROVIDER=deepseek` needs CJ_LIO_MEMORY_GUARD=on in worker.env, and
#            `unset CJ_LIO_MEMORY_GUARD` is refused while CJ_MODEL_PROVIDER is not dashscope, `unchecked` included.
#            `set CJ_LIO_PLAN_MEMORY=on` / `set CJ_LIO_MEMORY_USED=on` need CJ_LIO_MEMORY_GUARD=on in worker.env.
#            Lab order (step 17 ⑦): see above; unset CJ_LIO_TARGETED_MAX first, then CJ_LIO_PROMPT_V2, then the provider, then GUARD.
#        s-worker-flag.sh lab-off [<sha256 printed by the dry run>]
#        s-worker-flag.sh show
#            worker.env sha256, which of these names it holds, and what the running worker reads for them.
set -euo pipefail
KEYS='^(CJ_LIO_MEMORY_GUARD|CJ_LIO_OPENING_FILTER|CJ_LIO_PRACTICAL_STANDALONE|CJ_LIO_PLAN_MEMORY|CJ_LIO_MEMORY_USED|CJ_MODEL_PROVIDER|CJ_LIO_PROMPT_V2|CJ_LIO_TARGETED_MAX|CJ_LIO_FACT_BLOCKS|CJ_LIO_ARRIVAL_BUTTON|CJ_LIO_SAFETY_LINES|CJ_LIO_DIALOGUE_HISTORY|CJ_LIO_DIALOGUE_HISTORY_SUBJECTS_JSON|CJ_LIO_ENTRY_RULES|CJ_LIO_NO_TRAILING_QUESTION|CJ_LIO_SAFETY_FIRST|CJ_LIO_INTAKE_DEDUPE|CJ_LIO_SAVE_WORDING|CJ_LIO_HARNESS|CJ_LIO_HARNESS_SUBJECTS_JSON)'
MODE=${1:?set|unset|show|rollback-check|lab-off}; shift
case "$MODE" in
    set) { [ $# -eq 1 ] && [[ "$1" =~ ^(CJ_LIO_MEMORY_GUARD|CJ_LIO_OPENING_FILTER|CJ_LIO_PRACTICAL_STANDALONE|CJ_LIO_PLAN_MEMORY|CJ_LIO_MEMORY_USED|CJ_LIO_ARRIVAL_BUTTON)=on$|^CJ_MODEL_PROVIDER=deepseek$|^(CJ_LIO_PROMPT_V2|CJ_LIO_TARGETED_MAX|CJ_LIO_FACT_BLOCKS|CJ_LIO_SAFETY_LINES|CJ_LIO_DIALOGUE_HISTORY|CJ_LIO_ENTRY_RULES|CJ_LIO_NO_TRAILING_QUESTION|CJ_LIO_SAFETY_FIRST|CJ_LIO_INTAKE_DEDUPE|CJ_LIO_SAVE_WORDING|CJ_LIO_HARNESS)=1$|^CJ_LIO_DIALOGUE_HISTORY_SUBJECTS_JSON=(all|m4-synthetic-[a-z0-9-]{1,80}(,m4-synthetic-[a-z0-9-]{1,80}){0,255})$|^CJ_LIO_HARNESS_SUBJECTS_JSON=m4-synthetic-demo-[a-z0-9]{12}(,m4-synthetic-demo-[a-z0-9]{12}){0,255}$ ]]; } \
             || { echo 'set KEY=on | CJ_MODEL_PROVIDER=deepseek | CJ_LIO_PROMPT_V2=1 | CJ_LIO_TARGETED_MAX=1 | CJ_LIO_FACT_BLOCKS=1 | CJ_LIO_ARRIVAL_BUTTON=on | CJ_LIO_SAFETY_LINES=1 | CJ_LIO_DIALOGUE_HISTORY=1 | CJ_LIO_DIALOGUE_HISTORY_SUBJECTS_JSON=all|<subject>,... | CJ_LIO_ENTRY_RULES=1 | CJ_LIO_NO_TRAILING_QUESTION=1 | CJ_LIO_SAFETY_FIRST=1 | CJ_LIO_INTAKE_DEDUPE=1 | CJ_LIO_SAVE_WORDING=1 | CJ_LIO_HARNESS=1 | CJ_LIO_HARNESS_SUBJECTS_JSON=<trial subject>,... (one key)' >&2; exit 1; };;
    unset) { [ $# -eq 2 ] && [[ "$1" =~ $KEYS$ ]] && [[ "$2" =~ ^([0-9a-f]{64}|unchecked)$ ]]; } \
               || { echo 'unset KEY <sha256|unchecked>' >&2; exit 1; };;
    show|rollback-check) [ $# -eq 0 ] || { echo "$MODE takes no argument" >&2; exit 1; };;
    lab-off) [ $# -eq 0 ] || { [ $# -eq 1 ] && [[ "$1" =~ ^[0-9a-f]{64}$ ]]; } || { echo 'lab-off [<sha256 from the dry run>]' >&2; exit 1; };;
    *) echo 'set|unset|show|rollback-check|lab-off' >&2; exit 1;;
esac
SSH=(ssh -i "$HOME/.ssh/g2c-beta.pem" -o BatchMode=yes root@47.83.147.176)
# Arguments are checked above against a fixed alphabet, so they can be passed as plain words.
timeout 1800 "${SSH[@]}" "python3 - $MODE $*" <<'PY'
import fcntl,hashlib,json,os,re,signal,stat,subprocess,sys,time
from datetime import datetime,timezone
from pathlib import Path
R=Path('/srv/g2c-beta');W=R/'worker.env';COMMON=R/'common.env';NAME='g2c-beta-worker-1'
LIO=('CJ_LIO_MEMORY_GUARD','CJ_LIO_OPENING_FILTER','CJ_LIO_PRACTICAL_STANDALONE')
MEMORY=('CJ_LIO_PLAN_MEMORY','CJ_LIO_MEMORY_USED')   # s-step68: each needs GUARD=on in worker.env to be set
RETIRED=('CJ_LIO_TRIP_AUTOSAVE','CJ_LIO_TRIP_AUTOSAVE_SUBJECTS_JSON')  # #2657 batch 1: never written; a worker.env line of either refuses every write
PROVIDER='CJ_MODEL_PROVIDER';SECRET='CJ_DEEPSEEK_API_KEY';GUARD='CJ_LIO_MEMORY_GUARD'
PROMPT='CJ_LIO_PROMPT_V2';MAX='CJ_LIO_TARGETED_MAX';LAB=(PROMPT,MAX)   # step 17 ⑦, in the order they go on
FACT='CJ_LIO_FACT_BLOCKS'                         # #2435: set/unset with no order; also counted by rollback-check
ARRIVAL='CJ_LIO_ARRIVAL_BUTTON'                   # #1595: as FACT, value `on`; worker.env only; counted by rollback-check
SAFETY='CJ_LIO_SAFETY_LINES'                      # #2529: as ARRIVAL, value `1`; worker.env only; counted by rollback-check
DIALOG='CJ_LIO_DIALOGUE_HISTORY'                  # P0-A #2580: value `1`, worker.env only; needs ROSTER first
ROSTER='CJ_LIO_DIALOGUE_HISTORY_SUBJECTS_JSON'    # P0-A #2580: `all` or invited subjects (JSON array); worker.env only
EVERYONE='all'
ENTRY='CJ_LIO_ENTRY_RULES'                        # P0-3 #2578: value `1`, worker.env only, as SAFETY
TRAIL='CJ_LIO_NO_TRAILING_QUESTION'               # #2650/#2975: value `1`, worker.env only, as ENTRY; needs CJ_LIO_PROMPT_TEMPLATE=1 in common.env
TEMPLATE_ON=b'CJ_LIO_PROMPT_TEMPLATE=1'           # the only common.env line that lets TRAIL act (lio_prompt.template_enabled)
SFIRST='CJ_LIO_SAFETY_FIRST'                      # #3076/#3078: value `1`, worker.env only, as ENTRY; unset refused while MEMCMD is there
DEDUPE='CJ_LIO_INTAKE_DEDUPE'                     # #3317: value `1`, worker.env only, as ENTRY
SAVEWORD='CJ_LIO_SAVE_WORDING'                    # #3325/#3345: value `1`, worker.env only, as ENTRY
MEMCMD='CJ_LIO_MEMORY_COMMANDS'                   # #2660: never written here; only its presence is counted (coordinator 1210)
HARNESS='CJ_LIO_HARNESS'                          # build 100 #2657/#2814: value `1`, worker.env only; needs HLIST first
HLIST='CJ_LIO_HARNESS_SUBJECTS_JSON'              # build 100 #2657/#2814: trial subjects (JSON array), never `all` from here; worker.env only
TRIAL=r'm4-synthetic-demo-[a-z0-9]{12}'           # a trial subject, as deploy.hk.configuration.beta_subjects() requires of the demo list
LISTS=(ROSTER,HLIST)                              # subject lists: written as a compact JSON array, shown only as a count
WORKER_ONLY=(ARRIVAL,SAFETY,DIALOG,ROSTER,ENTRY,TRAIL,SFIRST,DEDUPE,SAVEWORD,HARNESS,HLIST)  # never in api.env (`set` refuses) nor common.env (rollback-check counts)
NEWER=LAB+(FACT,)+WORKER_ONLY                     # first registered after 86effffb: rollback-check counts these
LABOFF=(MAX,PROMPT,PROVIDER)                      # `lab-off` removes these in one write (GUARD stays)
ON=dict({k:'on' for k in LIO+MEMORY},**{PROVIDER:'deepseek'},**{k:'1' for k in LAB+(FACT,SAFETY,DIALOG,ENTRY,TRAIL,SFIRST,DEDUPE,SAVEWORD,HARNESS)},**{ARRIVAL:'on'})   # the only value `set` writes (LISTS: below)
KEYS=LIO+MEMORY+(PROVIDER,)+LAB+(FACT,)+WORKER_ONLY             # the keys this script may change
SHOWN=KEYS+(SECRET,)                                      # the names reported; SECRET only as a count and "loaded"
OWNER=(10001,10001);LIMIT=65536   # compose runs the worker as 10001:10001; the loader reads at most 65536 bytes
def roster_value(arg,subject=r'm4-synthetic-[a-z0-9-]{1,80}',everyone=True):
    """The compact JSON array (or `all`) written for ROSTER, from the comma-separated subjects on the command line.
    HLIST is written the same way from trial subjects only (`subject=TRIAL`) and never as `all` (`everyone=False`)."""
    if everyone and arg==EVERYONE:return arg
    subjects=arg.split(',')
    assert 1<=len(subjects)<=256 and len(set(subjects))==len(subjects) \
        and all(re.fullmatch(subject,s) for s in subjects),'bad argument'
    return json.dumps(subjects,separators=(',',':'))
def shown(k,v):
    """What a read-back may print: a subject list as `all` or `n=<count>` (never a subject), the rest only as a short word."""
    if v is None:return None
    if k in LISTS:
        if v==EVERYONE:return v
        # The readers' rules (lio_dialogue_history, lio_harness.switch): a list of distinct non-empty strings; anything else they read as off.
        # An empty list turns it on for nobody, so it is shown as unexpected too (roster_value never writes one).
        try:x=json.loads(v)
        except (ValueError,TypeError,RecursionError):return 'unexpected'
        if type(x) is not list or not x or any(type(s) is not str or not s for s in x) or len(set(x))!=len(x):return 'unexpected'
        return 'n=%d'%len(x)
    return v if isinstance(v,str) and re.fullmatch(r'[a-z0-9]{1,8}',v) else 'unexpected'
mode=sys.argv[1];confirm=None;VALUE=None
if mode=='set':
    key,value=sys.argv[2].split('=',1);assert key in KEYS and (key in LISTS or value==ON[key]),'bad argument'
    VALUE=roster_value(value) if key==ROSTER else roster_value(value,TRIAL,False) if key==HLIST else ON[key]
    assert len(sys.argv)==3,'bad argument'
elif mode=='unset':
    key,expect=sys.argv[2],sys.argv[3];assert key in KEYS and re.fullmatch(r'[0-9a-f]{64}|unchecked',expect),'bad argument'
    assert len(sys.argv)==4,'bad argument'
elif mode=='lab-off':
    assert len(sys.argv)==2 or (len(sys.argv)==3 and re.fullmatch(r'[0-9a-f]{64}',sys.argv[2])),'bad argument'
    key=None;confirm=sys.argv[2] if len(sys.argv)==3 else None
else:assert mode in('show','rollback-check') and len(sys.argv)==2,'bad argument';key=None
digest=lambda b:hashlib.sha256(b).hexdigest()
def sh(argv,timeout=120):
    r=subprocess.run(argv,cwd=str(R),stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,universal_newlines=True,timeout=timeout)
    return r.returncode,(r.stdout or '').strip()
def read_worker():
    """worker.env bytes, after the checks the loader makes (regular file, 0600, worker's owner, bounded)."""
    fd=os.open(str(W),os.O_RDONLY|os.O_NOFOLLOW)
    with os.fdopen(fd,'rb') as f:
        st=os.fstat(f.fileno())
        assert stat.S_ISREG(st.st_mode) and stat.S_IMODE(st.st_mode)==0o600 and (st.st_uid,st.st_gid)==OWNER,'worker.env must be a 0600 file owned by 10001:10001'
        raw=f.read(LIMIT+1)
    assert len(raw)<=LIMIT,'worker.env over the loader limit'
    return raw
def names(raw):
    # Names only: the part before the first '='. Values are never decoded or printed.
    return [l.split(b'=',1)[0] for l in raw.split(b'\n')]
def count(raw,k):return names(raw).count(k.encode())
def newer(raw):
    """Names first registered after 86effffb, counted in worker.env and api.env, and the WORKER_ONLY ones also in
    common.env, where they must never be (#2466) and an older image would not know them either (names only, values
    never read)."""
    api=(R/'api.env').read_bytes();common=COMMON.read_bytes()
    return {'worker.env':{k:count(raw,k) for k in NEWER},'api.env':{k:count(api,k) for k in NEWER},
            'common.env':{k:count(common,k) for k in WORKER_ONLY}}
def clear(present):return not any(n for counts in present.values() for n in counts.values())
def provider_on(raw):
    # Any CJ_MODEL_PROVIDER line other than the reader's default (dashscope) counts as DeepSeek being on.
    return any(l.split(b'=',1)[0]==PROVIDER.encode() and l!=(PROVIDER+'=dashscope').encode() for l in raw.split(b'\n'))
def in_worker(code):
    """Run `code` in a short-lived process inside the running worker (same image, user and mounts); only stdout's
    last line is used, stderr is dropped (a loader error could otherwise echo more than names)."""
    r=subprocess.run(['docker','exec',NAME,'python','-B','-c',code],stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,
                     stderr=subprocess.DEVNULL,universal_newlines=True,timeout=90)
    lines=(r.stdout or '').strip().splitlines()
    return json.loads(lines[-1]) if r.returncode==0 and lines else None
# Runs inside the worker. The secret's value is turned into "loaded" there and never printed; the other values are
# printed and masked again on the host. MODEL_SUPPLIER_KEYS is read with getattr so `show` still works on an image
# that predates it; `show` reports what the image registers as two booleans (registered).
PROBE=("import json,os\nimport deploy.hk.configuration as c\n"
       "k=sorted((c.LIO_SWITCHES|getattr(c,'MODEL_SUPPLIER_KEYS',frozenset()))&set(%r))\nc.load_secret_environment('worker')\n"
       "s={x:os.environ.get(x) for x in %r}\ns[%r]='loaded' if os.environ.get(%r) else None\n"
       "print(json.dumps(dict(known=k,seen=s)))")%(SHOWN,KEYS,SECRET,SECRET)
def probe():
    """(the running image registers what `key` needs, what the worker's loader reads for these names) in one process.
    A Lio key needs all three Lio switches registered (as in b7c1e8a6); a memory key (s-step68), a Lab key (step 17 ⑦)
    CJ_LIO_FACT_BLOCKS (#2435), CJ_LIO_ARRIVAL_BUTTON (#1595), CJ_LIO_SAFETY_LINES (#2529), either dialogue-history
    name (#2580), CJ_LIO_ENTRY_RULES (#2578), CJ_LIO_NO_TRAILING_QUESTION (#2975), CJ_LIO_SAFETY_FIRST (#3078), CJ_LIO_INTAKE_DEDUPE (#3317), CJ_LIO_SAVE_WORDING (#3345) or either new-chain name (#2814) needs itself registered; lab-off only removes lines and needs nothing;
    the provider needs both MODEL_SUPPLIER_KEYS."""
    got=in_worker(PROBE)
    if not isinstance(got,dict) or not isinstance(got.get('seen'),dict) or set(got['seen'])!=set(SHOWN):return False,'readback_failed'
    registered=set(got.get('known') or ())
    needed=(set(LIO) if key in LIO else {key} if key in MEMORY+NEWER else set() if mode=='lab-off'
            else {PROVIDER,SECRET})
    # Only these names and their values leave the host; anything but a short lowercase word or number is masked.
    return needed<=registered,{k:shown(k,v) for k,v in got['seen'].items()}
def readback():return probe()[1]
def provider_ok(seen):
    # Opus R1 P3-1 (step 17): whatever key a run changes, a worker that reads deepseek must also load the key.
    return isinstance(seen,dict) and (seen.get(PROVIDER)!='deepseek' or seen.get(SECRET)=='loaded')
def same(a,b):
    """Read-backs agree on every name but SECRET. JT's `>>` keeps the inode, so the mount sees the key at once; but
    after an inode swap (sed -i, an editor, a failed recreate) the mount is stale until the next recreate, and its
    None -> loaded is then not a change made by this run. The file itself is checked line by line, and
    provider_ok() below requires the key whenever the worker reads CJ_MODEL_PROVIDER=deepseek."""
    return isinstance(a,dict) and isinstance(b,dict) and {k:v for k,v in a.items() if k!=SECRET}=={k:v for k,v in b.items() if k!=SECRET}
def state():return json.loads(sh(['docker','inspect',NAME])[1])[0]
def preflight():
    """Two checks made before any write, also shown by `show` (booleans only, no image or variable names):
    image_matches: the recreate uses compose.env's CJ_BETA_IMAGE (release tooling writes it as a bare
      CJ_BETA_IMAGE=g2c-beta:<source> line); the running worker must be that tag and that image id (Opus P2-1, P3-1).
    common_names_known: every name in common.env was already in the running worker's environment, so the recreate adds
      no name that could make the loader refuse to start (Opus P3-6; names only, values are not compared)."""
    s0=state()
    tags=[l.split(b'=',1)[1].strip() for l in (R/'compose.env').read_bytes().split(b'\n') if l.split(b'=',1)[0]==b'CJ_BETA_IMAGE']
    image_matches=False
    if len(tags)==1 and tags[0].decode()==s0['Config']['Image']:
        code,image_id=sh(['docker','image','inspect','--format','{{.Id}}',tags[0].decode()])
        image_matches=code==0 and image_id==s0['Image']
    created={e.split('=',1)[0].encode() for e in s0['Config']['Env']}
    common={l.split(b'=',1)[0].strip() for l in COMMON.read_bytes().split(b'\n') if l.strip() and not l.lstrip().startswith(b'#')}
    return dict(image_matches=image_matches,common_names_known=common<=created)
def ready_or_none(raw):
    # `show` keeps working when api.env cannot be read (None); rollback-check below does not catch it.
    try:return clear(newer(raw))
    except OSError:return None
if mode=='show':
    raw=read_worker()
    got=in_worker(PROBE);reg=set(got.get('known') or ()) if isinstance(got,dict) else set()
    print(json.dumps(dict(sha256=digest(raw),present={k:count(raw,k) for k in SHOWN},retired=sum(count(raw,k) for k in RETIRED),seen=readback(),preflight=preflight(),
                          registered=dict(lio=set(LIO)<=reg,memory=set(MEMORY)<=reg,provider={PROVIDER,SECRET}<=reg,lab=set(LAB)<=reg,fact=FACT in reg,arrival=ARRIVAL in reg,safety=SAFETY in reg,
                                          dialogue={DIALOG,ROSTER}<=reg,entry=ENTRY in reg,trailing=TRAIL in reg,safety_first=SFIRST in reg,intake_dedupe=DEDUPE in reg,save_wording=SAVEWORD in reg,harness={HARNESS,HLIST}<=reg),
                          rollback_ready=ready_or_none(raw)),sort_keys=True));sys.exit(0)
if mode=='rollback-check':
    # Step 17 ⑦: image 86effffb and older refuse a worker.env/api.env name they do not register, so these names must be
    # gone before rolling back to one. Reads the two files' names only; no lock, no write, no recreate.
    raw=read_worker();present=newer(raw);ready=clear(present)
    print(json.dumps(dict(sha256=digest(raw),present=present,rollback_ready=ready,
                          older_than_d3422fb3_also_needs_removed={k:count(raw,k) for k in (PROVIDER,SECRET)}),sort_keys=True))
    if not ready:raise SystemExit('a name newer than 86effffb is still in worker.env, api.env or common.env: unset '+MAX+', then '+PROMPT+
                                  ', and '+FACT+' (this script, worker.env) and '+ARRIVAL+', '+SAFETY+', '+DIALOG+', '+ROSTER+', '+ENTRY+', '+TRAIL+', '+SFIRST+', '+DEDUPE+', '+SAVEWORD+', '+HARNESS+', '+HLIST+' (this script, worker.env) before rolling back to 86effffb or 7c355eb1 ('+ARRIVAL+': to any image older than bdbb25ca; '+SAFETY+': to any image built before #2529; the dialogue pair: to any image built before 0e595168; '+ENTRY+': to any image built before 190c0b81; '+TRAIL+': to any image built before efc0d333; '+SFIRST+': to any image built before 9773f466; '+DEDUPE+': to any image built before 1c9a8e1c; '+SAVEWORD+': to any image built before fee19912; the new-chain pair: to any image built before 16c61426)')
    sys.exit(0)
# One api/worker change at a time: the same lock as s-common-flag.sh, which also recreates the worker.
lockfile=open(str(R/'probes/common-flag.lock'),'a')
try:fcntl.flock(lockfile,fcntl.LOCK_EX|fcntl.LOCK_NB)
except OSError:raise SystemExit('another api/worker flag change is running')
raw=read_worker();before=digest(raw)
assert count(raw,SECRET)<=1,'CJ_DEEPSEEK_API_KEY appears more than once: JT must remove the duplicate first (the worker would not start)'
for k in KEYS:assert count(raw,k)<=1,'a switch appears twice in worker.env'
# #2657 batch 1: the image no longer registers the retired names, so the recreate below would not start the worker.
assert not any(count(raw,k) for k in RETIRED),'/'.join(k for k in RETIRED if count(raw,k))+' is in worker.env: it is retired and an image without it would not start the worker; remove the line by hand with the coordinator first; nothing written'
# The loader refuses to start when a worker.env name is already in the environment (common.env is an env_file).
touched=LABOFF if mode=='lab-off' else (key,)
for k in touched:assert k.encode() not in names(COMMON.read_bytes()),'key is in common.env; the worker would refuse to start'
if mode=='set' and key in WORKER_ONLY:
    # #1595, #2529, #2580, #2578, #2975, #3078, #2814 (WORKER_ONLY): worker only (unset is never refused for this, so it can always be undone).
    # In api.env it is not this script's to remove; the API does not read these names and an image that does not register
    # one refuses it there.
    assert key.encode() not in names((R/'api.env').read_bytes()),key+' is in api.env: it belongs in worker.env only; nothing written'
if mode=='set' and key in LISTS and VALUE!=EVERYONE:
    # A typo would silently leave the account out: every listed subject must be an invited one (names compared only).
    # For HLIST that also makes it a trial account: the loader requires the demo list to be exactly the invited
    # subjects of the TRIAL form (beta_subjects), and roster_value took nothing else.
    invited=[l.split(b'=',1)[1] for l in COMMON.read_bytes().split(b'\n') if l.split(b'=',1)[0]==b'CJ_BETA_SUBJECTS_JSON']
    assert len(invited)==1,'one CJ_BETA_SUBJECTS_JSON line in common.env required; nothing written'
    try:invited=json.loads(invited[0].decode('utf-8'))
    except (ValueError,RecursionError):invited=None   # UnicodeDecodeError is a ValueError; the value is never printed
    assert type(invited) is list and all(type(s) is str for s in invited),'common.env CJ_BETA_SUBJECTS_JSON is not a JSON list of subjects; nothing written'
    assert set(json.loads(VALUE))<=set(invited),'a listed subject is not in CJ_BETA_SUBJECTS_JSON; nothing written'
if mode=='set' and key==DIALOG:
    # P0-A: the switch without its list is off for everybody; the list goes first so that `set` is never a no-op.
    assert count(raw,ROSTER)==1,ROSTER+' must be in worker.env first; nothing written'
if mode=='set' and key==TRAIL:
    # #2650: the switch only acts on the template answer path. Without exactly one CJ_LIO_PROMPT_TEMPLATE=1 line in
    # common.env it would be a line that does nothing; the value is compared, never printed.
    template=[l for l in COMMON.read_bytes().split(b'\n') if l.split(b'=',1)[0]==b'CJ_LIO_PROMPT_TEMPLATE']
    assert template==[TEMPLATE_ON],'CJ_LIO_PROMPT_TEMPLATE=1 must be in common.env exactly once (the switch acts only on the template path); nothing written'
if mode=='set' and key==HARNESS:
    # #2657: as DIALOG. The switch without its list is off for everybody, so the list goes first.
    assert count(raw,HLIST)==1,HLIST+' must be in worker.env first; nothing written'
    # #2953 review P3-1: and it must be a list this script wrote. A hand-written `all` (the reader takes it) would
    # turn the chain on for every trial account, which is the coordinator's to decide, not this run's. The value is
    # compared, never printed.
    held=[l.split(b'=',1)[1] for l in raw.split(b'\n') if l.split(b'=',1)[0]==HLIST.encode()][0].decode('utf-8','replace')
    try:ours=json.loads(held);ours=type(ours) is list and all(type(s) is str for s in ours) and roster_value(','.join(ours),TRIAL,False)==held
    except (ValueError,RecursionError,AssertionError):ours=False
    assert ours,HLIST+' in worker.env is not a list of trial subjects as this script writes it (`all` or a hand-made value): unset it and set the list again; nothing written'
if mode=='set' and key==PROVIDER:
    # s-step67 ②/③: the key JT wrote, exactly once, and neither name anywhere the loader would refuse (names only).
    assert count(raw,SECRET)==1,'CJ_DEEPSEEK_API_KEY must be in worker.env exactly once'
    # Opus R1 P3-4: secret() also takes NAME_FILE and refuses when both sources are set.
    common=names(COMMON.read_bytes())
    assert SECRET.encode() not in common and (SECRET+'_FILE').encode() not in common,'CJ_DEEPSEEK_API_KEY(_FILE) is in common.env'
    api=names((R/'api.env').read_bytes())
    assert PROVIDER.encode() not in api and SECRET.encode() not in api,'a model supplier key is in api.env'
    assert (SECRET+'_FILE').encode() not in names(raw),'CJ_DEEPSEEK_API_KEY_FILE is in worker.env'
lines=raw.split(b'\n');line=(key+'='+(VALUE if mode=='set' else ON.get(key,''))).encode() if key else b''
has=lambda k,v:(k+'='+v).encode() in lines and count(raw,k)==1
if mode=='set' and key in LAB:
    # Step 17 ⑦ order, before the no-op test so that a hand-made out-of-order file is reported, not passed.
    assert has(GUARD,'on') and has(PROVIDER,'deepseek'),'CJ_LIO_MEMORY_GUARD=on and CJ_MODEL_PROVIDER=deepseek must be in worker.env first'
    assert key==PROMPT or has(PROMPT,ON[PROMPT]),PROMPT+'='+ON[PROMPT]+' must be in worker.env first'
if mode=='lab-off':
    # Coordinator 12-07: the emergency DeepSeek undo, MAX, PROMPT and the provider in one write and one recreate.
    gone=[k for k in LABOFF if count(raw,k)]
    if not gone:print(json.dumps(dict(changed=False,mode=mode,sha256=before),sort_keys=True));sys.exit(0)
    new=b'\n'.join(l for l in lines if l.split(b'=',1)[0] not in {k.encode() for k in LABOFF})
    remove={k:(ON[k] if has(k,ON[k]) else 'unexpected') for k in gone}
    if confirm is None:
        # Opus swf P3-1: the confirmed run also needs these; show them now so an emergency is not refused by surprise.
        print(json.dumps(dict(changed=False,mode=mode,dry_run=True,remove=remove,guard_kept=has(GUARD,'on'),sha256=before,
                              after=digest(new),confirm='s-worker-flag.sh lab-off '+before,preflight=preflight(),
                              backup=sh(['systemctl','is-active','g2c-beta-backup.service'])[1]),sort_keys=True));sys.exit(0)
    assert confirm==before,'worker.env is not the file the dry run read (sha256 differs): run lab-off again without an argument; nothing written'
elif mode=='set':
    if line in lines:print(json.dumps(dict(changed=False,mode=mode,key=key,sha256=before),sort_keys=True));sys.exit(0)
    assert count(raw,key)==0,'key already in worker.env with another value; unset it first'
    if key==PROVIDER:
        # #2384 review: GUARD before DeepSeek (memory guard keeps health/religion items from the new supplier).
        assert (GUARD+'=on').encode() in lines and count(raw,GUARD)==1,'CJ_LIO_MEMORY_GUARD=on must be in worker.env first'
    if key in MEMORY:
        # s-step68: memory reaches the model only through GUARD's filter (health/religion items removed).
        assert (GUARD+'=on').encode() in lines and count(raw,GUARD)==1,'CJ_LIO_MEMORY_GUARD=on must be in worker.env first'
    # Appended as the last line, keeping the file's own ending, so that `unset` gives back the same bytes.
    new=raw+line+b'\n' if raw.endswith(b'\n') or not raw else raw+b'\n'+line
else:
    if count(raw,key)==0:
        print(json.dumps(dict(changed=False,mode=mode,key=key,sha256=before,matches=None if expect=='unchecked' else before==expect),sort_keys=True));sys.exit(0)
    if key==GUARD:
        # #2384 review: GUARD comes off only after DeepSeek is off. Also with `unchecked` (it only waives the sha).
        assert not provider_on(raw),'CJ_MODEL_PROVIDER is not dashscope in worker.env: unset CJ_MODEL_PROVIDER first'
        assert not any(count(raw,k) for k in LAB),'a Lab key is in worker.env: unset '+MAX+' and then '+PROMPT+' first'
    # Step 17 ⑦: off in the order CJ_LIO_TARGETED_MAX -> CJ_LIO_PROMPT_V2 -> provider -> GUARD. Also with `unchecked`.
    if key==PROMPT:assert count(raw,MAX)==0,MAX+' is in worker.env: unset it first'
    if key==PROVIDER:assert not any(count(raw,k) for k in LAB),'a Lab key is in worker.env: unset '+MAX+' and then '+PROMPT+' first'
    # Coordinator 1207/1210: memory commands only while safety-first is on. Also with `unchecked`; the name only is read.
    if key==SFIRST:assert count(raw,MEMCMD)==0,MEMCMD+' is in worker.env: take it off first (not by this script); nothing written'
    new=b'\n'.join(l for l in lines if l.split(b'=',1)[0]!=key.encode())
    assert expect=='unchecked' or digest(new)==expect,'removing the line does not give the expected file; nothing written'
assert len(new)<=LIMIT,'worker.env would exceed the loader limit'
# Every line but the touched keys' stays byte for byte as it was (the secret line above all).
others=lambda b:[l for l in b.split(b'\n') if l.split(b'=',1)[0] not in {k.encode() for k in touched}]
assert others(new)==others(raw) and count(new,SECRET)==count(raw,SECRET),'a line other than the key would change'
checks=preflight()
assert checks['image_matches'],'running worker image differs from compose.env CJ_BETA_IMAGE'
assert checks['common_names_known'],'common.env has names the running worker was not created with'
known,pre=probe()
assert isinstance(pre,dict),'read-back before the change failed'
assert known,'the running image does not register this key'
backup=sh(['systemctl','is-active','g2c-beta-backup.service'])[1]
assert backup in('inactive','failed'),'backup running'
signal.signal(signal.SIGHUP,signal.SIG_IGN);signal.signal(signal.SIGTERM,signal.SIG_IGN)
stamp=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
B=R/'probes'/('worker-flag-'+stamp+'-'+str(os.getpid()));B.mkdir(mode=0o700)   # compose log and result only; never a copy of worker.env
def write(content,current):
    """Replace worker.env by `content` (temporary file, same owner and mode, rename); `current` guards against an
    edit made by someone else since we read it."""
    if current is not None:assert read_worker()==current,'worker.env changed under us'
    tmp=W.with_name('.worker.env.flag.tmp')
    if tmp.exists() or tmp.is_symlink():tmp.unlink()
    fd=os.open(str(tmp),os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
    try:
        with os.fdopen(fd,'wb') as f:
            os.fchown(f.fileno(),*OWNER);os.fchmod(f.fileno(),0o600)
            f.write(content);f.flush();os.fsync(f.fileno())
        tmp.replace(W);wrote.append(True)
    finally:
        # Opus P3-1: never leave a full copy of worker.env behind.
        if tmp.exists():tmp.unlink()
    d=os.open(str(W.parent),os.O_RDONLY);os.fsync(d);os.close(d)
    assert read_worker()==content,'worker.env read-back differs'
base=['docker','compose','--env-file',str(R/'compose.env'),'-f',str(R/'deploy/hk/compose.yaml'),'-f',str(R/'deploy/hk/compose.local-pg.yaml')]
def recreate(written):
    """Recreate the worker only (the single-file mount is resolved again, so it sees the new file); wait for healthy,
    then 20 s without a restart. The new container must have started after `written`."""
    if sh(['systemctl','is-active','g2c-beta-backup.service'])[1] not in('inactive','failed'):raise RuntimeError('backup started')
    with open(str(B/'compose.log'),'ab') as log:
        subprocess.check_call(base+['up','-d','--no-deps','--force-recreate','worker'],cwd=str(R),stdin=subprocess.DEVNULL,stdout=log,stderr=subprocess.STDOUT,timeout=300)
    end=time.monotonic()+240   # healthcheck: interval 30 s, start_period 60 s
    while True:
        try:s=state()
        except (ValueError,IndexError,KeyError):s={'State':{}}   # Opus P3-4: inspect right after recreate may fail; retry
        if s['State'].get('Health',{}).get('Status')=='healthy' and s['State']['Running'] and s['State'].get('Restarting') is False:break
        if time.monotonic()>end:raise RuntimeError('worker not healthy')
        time.sleep(3)
    started,restarts=s['State']['StartedAt'],s['RestartCount'];time.sleep(20)
    s2=state()
    assert s2['State']['Running'] and s2['State']['StartedAt']==started and s2['RestartCount']==restarts,'worker restarted'
    assert started[:19]>=written[:19],'worker did not start after the write'
    return started
def save_result():
    try:
        with open(str(B/'result.json'),'w') as f:json.dump(report,f,sort_keys=True)
    except OSError:pass
report=dict(mode=mode,key=key,before=before,after=digest(new),probe=str(B),seen_before=pre);wrote=[]
try:
    write(new,raw);written=datetime.now(timezone.utc).isoformat();report.update(written_at=written)
    report.update(worker_started_at=recreate(written))
    got=readback();report.update(seen=got)
    want=dict(pre,**({k:None for k in LABOFF} if mode=='lab-off' else {key:shown(key,VALUE) if mode=='set' else None}))
    assert same(got,want),'worker reads other values'
    assert provider_ok(got),'worker reads CJ_MODEL_PROVIDER=deepseek without CJ_DEEPSEEK_API_KEY'
    report.update(ok=True)
except BaseException as error:
    report.update(ok=False,error=type(error).__name__+(': '+str(error) if isinstance(error,(AssertionError,RuntimeError)) else ''))
    if not wrote:
        # Nothing was replaced (e.g. someone else edited worker.env): leave the file and the worker as they are.
        report.update(restore='not needed');save_result();print(json.dumps(report,sort_keys=True),flush=True)
        raise SystemExit('flag change refused before writing; worker.env and the worker untouched')
    # Opus P3-3: restore only over our own write; an edit made by someone else since then is not overwritten.
    try:current=read_worker()
    except FileNotFoundError:current=None   # gone: writing it back is the restore
    except BaseException:current=b''        # unreadable or owner/mode changed by someone else: do not overwrite (Opus R2 P3-2)
    if current is not None and current not in (new,raw):
        report.update(restore='not done: worker.env changed by someone else');save_result()
        try:print(json.dumps(report,sort_keys=True))
        except OSError:pass
        raise SystemExit('flag change failed and worker.env was changed by someone else meanwhile: not restored; stop and tell the coordinator')
    for attempt in (1,2,3):
        try:write(raw,None);break
        except BaseException:time.sleep(2)
    else:
        report.update(restore='FAILED');save_result()
        try:print(json.dumps(report,sort_keys=True))
        except OSError:pass
        raise SystemExit('restore failed: worker.env may still hold the change; '+
                         ('remove the '+key+' line' if mode=='set' else 'put the removed '+(key or '/'.join(LABOFF))+' line(s) back at their original position, same value')+
                         ' by hand (do not print the file; sha256 must equal '+before+'), then recreate the worker')
    try:
        recreate(datetime.now(timezone.utc).isoformat())
        after=readback();report.update(seen_after_restore=after)
        # Opus P2-2: restored means the same bytes and the worker reading what it read before the change.
        report.update(restore='ok' if digest(read_worker())==before and same(after,pre) and provider_ok(after) else
                      'sha differs' if digest(read_worker())!=before else 'readback differs')
    except BaseException as again:report.update(restore='recreate '+type(again).__name__)
save_result()
try:print(json.dumps(report,sort_keys=True),flush=True)
except OSError:pass
if not report['ok']:
    raise SystemExit('flag change failed; worker.env restored (sha matches, worker reads the old values) and worker recreated' if report.get('restore')=='ok' else
                     'flag change failed; restore incomplete ('+str(report.get('restore'))+'): check now ('+str(B)+')')
PY
