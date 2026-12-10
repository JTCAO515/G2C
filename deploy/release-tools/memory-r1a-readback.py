"""Read-only database counts before migration 0071 (R-1a #2665, ADR-0015 "迁移 0071 方案 → 前置条件").

usage: G2C_RELEASE_WORKTREE=<release checkout> rel.sh memory-r1a-readback.py

No arguments. One ssh; the reviewed database tool deploy/hk/memory_r1a_readback_tool.py goes on stdin to
`docker exec -i g2c-beta-postgres-1 python -B -`, so nothing but fixed words is on the remote command line and no
SQL can be given from outside. The tool runs one READ ONLY transaction with fixed statements and prints fixed
category names and counts only (see its docstring): cj_memory_item by status/extent/context_kind/subject/kind and
scopes, withdrawn rows with and without an erasure manifest, jsonb cast failures and kind disagreements with the
Python parse, SENSITIVE hits in item text and in cj_memory_history_job batches, and a `stop` list. No lock: it
changes nothing. Prints the tool's JSON line; exit 0 only when that line parses and says MEMORY_R1A_READBACK.
Exit 0 does not mean "go": a non-empty `stop` is an ADR-0015 stop point, to be reported to the coordinator.

Not read by this tool (configuration, not database). C9 reads these apart with read-only commands, printing only the
values named here, never an account key, a token or another value of the file:

  CJ_LIO_PLAN_MEMORY, CJ_LIO_MEMORY_GUARD
      Lio switches (deploy/hk/configuration.py LIO_SWITCHES), in api.env and worker.env; absent means 'off'. Read by
      message/cj_message/lio_plan_memory.py (planning memory, guarded()) and cj_api/local_lio_exploration_profile.py.
      Print each key's value per file, or "absent".
  CJ_BETA_TYPED_MEMORY_POLICY_B64 / CJ_BETA_TYPED_MEMORY_POLICY_GZIP_B64 (api.env)
      The manual (memory page) policy, cj_memory.typed_local.TypedConfiguration: JSON
      collection.profiles.<account>.subjects. Print only the union of those subjects values (the profile keys are
      account subjects: never print them). Stop if any value is not self, party or companion:<ADR relation>.
  CJ_BETA_MEMORY_RUN_POLICY_B64 / CJ_BETA_MEMORY_RUN_POLICY_GZIP_B64 (worker.env)
      The M3 / Lio collection policy, cj_memory.typed_runtime.TypedRuntimeConfiguration: JSON
      collection.collection.profiles.<account>.subjects. Same rule.
  M3 history segment and decision-task extraction entries
      Not env switches in this code. Their enqueue routes (/internal/v1/memory-history/jobs,
      /internal/v1/memory-ending/jobs, /internal/v1/memory-decision/jobs) are registered only by
      cj_memory_jobs.local_app, cj_memory_jobs.collection_app and cj_memory_withdrawal.erasure_app, and the automatic
      producers (cj_memory_jobs.producer.ConversationProducer, decision_producer.DecisionConversationProducer) have
      no caller outside tests; deploy/hk/configuration.py (Runtime.app) and scripts/run_worker.py use none of them.
      C9 confirms that for the source revision the running images were built from, and this tool's
      jobs.by_version shows whether CJ020-internal.1/.2 (M3 history) or CJ020-decision.1 (decision) jobs exist.
"""
import json
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve()
TOOL = HERE.parents[1] / 'hk' / 'memory_r1a_readback_tool.py'
SSH = ['ssh', '-i', str(Path.home() / '.ssh' / 'g2c-beta.pem'), '-o', 'BatchMode=yes', '-o', 'StrictHostKeyChecking=yes',
       '-o', 'ConnectTimeout=8', 'root@47.83.147.176']
REMOTE = ['timeout', '120', 'docker', 'exec', '-i', 'g2c-beta-postgres-1', 'python', '-B', '-']


def main(argv):
    if argv:
        print(__doc__.split('usage:', 1)[1].split('\n\n', 1)[0].strip(), file=sys.stderr)
        return 2
    done = subprocess.run(SSH + REMOTE, input=TOOL.read_bytes(), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          timeout=180)
    lines = done.stdout.decode('utf-8', 'replace').strip().splitlines()
    try:
        answer = json.loads(lines[-1]) if lines else None
    except ValueError:
        answer = None
    if done.returncode == 0 and isinstance(answer, dict) and answer.get('result') == 'MEMORY_R1A_READBACK':
        print(json.dumps(answer, ensure_ascii=False, sort_keys=True))
        return 0
    # The tool's refusal line names only a condition or an error class; anything else is cut short.
    print('FAILED exit %d: %s' % (done.returncode, done.stderr.decode('utf-8', 'replace').strip()[-400:]),
          file=sys.stderr)
    return 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
