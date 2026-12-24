"""Emit test-only JOURNEY@1 responses. No database, server, key or network."""
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import sys

from beijing import backend, changed, original

sys.path[:0] = [str(backend / name) for name in ("needs", "auth")]
from cj_trip.domain import Trip, packed
from cj_trip.journey import Journey, PendingProposal, Snapshot, trip_id_for
from cj_trip.journey_ops import WriteResult, journey_wire, _iso
from cj_trip.structured_v4 import validate_document
from cj_trip.trip_ops import apply_ops

now = datetime(2026, 12, 23, 10, tzinfo=timezone.utc)
jid = "j-" + "1" * 32
trip_id = trip_id_for(jid)
journey = Journey(jid, "active", "user", trip_id, None, None, now, now, None, None, None, None, None)
op = dict(op="replace_item", item=original["items"][3]["id"], text="首都博物馆 / Capital Museum")
pending = PendingProposal("p-" + "2" * 32, 1, [op], [dict(changed.diff[0], marks=[])],
                          now + timedelta(minutes=30))

# Another client retimed the same item before review. Only the recomputed diff is actionable.
protected = {original["items"][4]["id"]}
current = apply_ops(original, [dict(op="set_time", item=op["item"], start="14:30")],
                    protected_ids=protected).document
accepted = apply_ops(current, [op], protected_ids=protected)
diff = [dict(accepted.diff[0], marks=["user"])]
assert pending.diff[0]["after"]["time"] == "14:00" and diff[0]["after"]["time"] == "14:30"
assert current["items"][4] == accepted.document["items"][4] == original["items"][4]


def view(document, version, proposals):
    validate_document(document)
    trip = Trip(trip_id, version, packed(document))
    snapshot = Snapshot(journey, trip, document, {item["id"]: "user" for item in document["items"]},
                        (), proposals)
    return journey_wire(snapshot, 0, {})


saved = view(accepted.document, 3, ())
receipt = WriteResult("app-example", "saved", trip={
    key: saved["trip"][key] for key in ("trip_id", "version", "content_sha256")
}, diff=tuple(diff)).wire()
without_trip = Snapshot(replace(journey, trip_id=None), None, None, {}, (), ())
expiry = now + timedelta(minutes=5)
# Inert placeholder for the server-only MAC. Never accepted by a real endpoint.
reference = f"jc1.{int(expiry.timestamp())}.2.0.{sha256(packed(diff)).hexdigest()}." + "0" * 64
sys.stdout.buffer.write(packed(dict(
    empty=dict(version="journey.1", journey=None, trip=None, facts=None, wishes=[], proposals=[]),
    withoutTrip=journey_wire(without_trip, 0, {}),
    current=view(current, 2, (pending,)),
    issued=dict(confirmation=reference, expires_at=_iso(expiry), diff=diff),
    receipt=receipt,
    saved=saved,
)) + b"\n")
