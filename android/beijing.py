"""Reproduce the debug itinerary from G2C's offline structured.4 engine."""
import json
from pathlib import Path
import sys

android = Path(__file__).resolve().parent
backend = android.parent / "backend"
sys.path[:0] = [str(backend / name) for name in ("trip", "place", "strict_json")]
from cj_trip.trip_ops import apply_ops, create_document

places = json.loads((backend / "fact/cj_fact/places_beijing.v1.json").read_text())["places"]
hotel = next(p for p in places if p["id"] == "pl_bj_huaerdaofu")
sample = android.parent / "contracts/trip/structured-examples.4.json"
lodging = json.loads(sample.read_text())["cases"]["unconfirmed"]["content"]["lodging"]
stops = [
    (1, "10:00", "故宫博物院 / Palace Museum"),
    (1, "15:00", "景山公园 / Jingshan Park"),
    (2, "09:00", "天坛 / Temple of Heaven"),
    (2, "14:00", "北海公园 / Beihai Park"),
    (2, "18:30", "烤鸭晚餐 / Peking duck dinner"),
    (3, "09:00", "慕田峪长城 / Mutianyu Great Wall"),
]
original = create_document(dict(
    op="create_trip", title="北京三日游 / Three days in Beijing",
    days=[dict(theme=theme, area="北京") for theme in ("故宫", "老城", "长城")],
    items=[dict(day=day, text=text, start=time, kind="meal" if time == "18:30" else "sight")
           for day, time, text in stops],
    lodging=dict(area=lodging["area"], recommendations=[dict(place=h["place"])
                 for h in lodging["recommendations"]]),
)).document
changed = apply_ops(original, [dict(op="replace_item", item=original["items"][3]["id"],
                                   text="首都博物馆 / Capital Museum")],
                    protected_ids={original["items"][4]["id"]})
before, after = original["items"], changed.document["items"]
assert [i for i, pair in enumerate(zip(before, after, strict=True)) if pair[0] != pair[1]] == [3]
assert before[3]["schedule"] == after[3]["schedule"]
assert changed.diff[0]["replaced"] == before[3]["id"]
# Only the selected hotel comes from the place catalog. No lodging recommendation is a booking.
lines = ["\t".join(hotel[k] for k in ("id", "name_zh", "address_zh"))]
for old, new in zip(before, after, strict=True):
    start = old["schedule"]["start"]
    lines.append("\t".join([str(start["day_index"]), start["time"]["value"], old["text"], new["text"]]))
fixture = android / "app/src/debug/resources/beijing.tsv"
data = "\n".join(lines) + "\n"
if sys.argv[1:] == ["--write"]:
    fixture.write_text(data)
elif fixture.read_text() != data:
    raise SystemExit("Beijing fixture differs from the trip engine or hotel catalog")
