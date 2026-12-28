"""Which Hong Kong Demo schema steps carry a signed anchor (control/demo-schemaN.json).

Import-light on purpose: the API's release gate (entrypoint._runtime_gate) reads it on every request.

Every migration after the reviewed 55 -> 59 chain is applied one at a time, one image and one anchor per step
(FIRST_SINGLE), except a reviewed chain: CHAIN_FROM[N] = M applies M+1..N under the one anchor demo-schemaN,
recording from_version=M. The versions strictly inside a chain have no anchor of their own and are never a
Hong Kong upgrade target or a Hong Kong schema.

- 59 from 55: the 58.1 release carried 0056-0059 (#1769 #1770 #1771 #1727).
- 67 from 63: S21 carries 0064 (#2534), 0065 (#2545), 0066 (#2551) and 0067 (#2573) on a host at 63; every image
  accepts exactly its own chain, so 64..67 are applied together instead of four images and four downtimes
  (coordinator 12-08, option b).
- 71 from 67: S24 carries 0068 (#2723), 0069 (#2722), 0070 (#2802) and 0071 (#3278) on a host at 67, under the one
  anchor demo-schema71. 0068-0070 only create new tables; 0071 also adds columns to cj_memory_item and
  cj_memory_history_origin and fills them for every existing row (the step program compares the original columns
  byte for byte and checks the filled ones). The earlier 70 from 67 was never applied on Hong Kong.
- 76 from 72: S26 carries 0073 (proposal scope), 0074 (muted reminders), 0075 (preset avatar) and 0076
  (Me memory timestamps). The signed 0072 anchor remains the prerequisite. No intermediate version may serve.
- 84 from 81: Build 109 v4 focus tables (0082), provenance cleanup & revoked-root fence (0083), and restore fence pin (0084), merged together in #3693; no intermediate 82/83 HK schema may serve.
"""
CHAIN_FROM={59:55,67:63,71:67,76:72,84:81}
FIRST_SINGLE=60


def inside_chain(version):
    """True for a version strictly between a chain's start and its target (56..58, 64..66, 68..70, 73..75, 82..83)."""
    return any(start<version<target for target,start in CHAIN_FROM.items())


def signed_anchors(current):
    """The anchors at or above FIRST_SINGLE that a Hong Kong database at schema `current` must hold, oldest first.

    A schema inside a chain is never a Hong Kong state: an image whose newest migration is one of them refuses."""
    if inside_chain(current):raise ValueError(f'HK schema{current} cutover incomplete')
    return [n for n in range(FIRST_SINGLE,current+1) if not inside_chain(n)]


def prior_anchors(target):
    """The anchors from 59 up to (not including) `target` that must be COMPLETE before upgrading to it."""
    return [n for n in range(59,target) if not inside_chain(n)]


def chain_versions(target):
    """The migrations one upgrade to `target` applies: the whole chain for a chain target, else just `target`."""
    return list(range(CHAIN_FROM.get(target,target-1)+1,target+1))
