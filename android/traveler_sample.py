"""Rebuild the probe-only dated scenarios using the existing Trip engine and pinned place catalog."""
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
import json
import subprocess
import sys

android = Path(__file__).resolve().parent
snapshot = "6fb56ed61f6e1b07b87a75d0fb7efbed50e10a80"
sys.path[:0] = [str(android.parent / "backend" / k) for k in ("trip", "place", "needs", "auth", "strict_json")]
from cj_trip.domain import Trip, packed
from cj_trip.journey import Journey, Snapshot, trip_id_for
from cj_trip.journey_ops import journey_wire
from cj_trip.trip_ops import create_document
from cj_needs.domain import validate_fields


def source(path):
    return json.loads(subprocess.check_output(["git", "show", f"{snapshot}:{path}"], cwd=android))


places = {}
for city in ("beijing", "shanghai"):
    catalog = source(f"backend/fact/cj_fact/places_{city}.v1.json")
    for record in catalog["places"]:
        location = record.get("location")
        if not location or location["method"] != "amap-poi-search":
            continue
        xy = location["gcj02"]
        lon, lat = str(xy["lng"]), str(xy["lat"])
        key = record["id"]
        places[key] = dict(
            state="matched", amap_id=location["amap_id"],
            name_zh=record["name_zh"], name_en=record["name_en"], name_en_source=None,
            coordinate=dict(raw=lon + "," + lat, longitude=lon, latitude=lat, crs="GCJ-02"),
            coordinate_role="poi_center", address=record["address_zh"],
            source=dict(provider="amap", kind="place", reference="synthetic:catalog:" + key,
                        sha256=sha256(packed(location)).hexdigest()),
        )


def checked(place):
    return places.get(place["source"]["reference"].removeprefix("synthetic:catalog:")) == place


def known(value):
    return dict(state="known", value=value)


def itinerary(upcoming):
    hotel = places["pl_bj_huaerdaofu"]
    days = [dict(area="北京", theme=theme) for theme in ("宫城与景山", "老城漫游", "长城与剧院")]
    stops = [
        (1, "09:00", "pl_bj_gugong"), (1, "14:00", "pl_bj_jingshan"),
        (2, None, "pl_bj_gongwangfu"), (2, "14:30", "pl_bj_shoudu_bowuguan"),
        (2, "18:30", "pl_bj_bianyifang_xianyukou"),
        (3, "09:00", "pl_bj_mutianyu"), (3, "17:00", "pl_bj_exp_ncpa_architecture_visit"),
    ]
    if upcoming:
        days.append(dict(area="上海", theme="海上花园"))
        stops.extend([(4, "14:00", "pl_sh_yuyuan"), (4, "16:00", "pl_sh_exp_huxinting_tea_room")])
    document = create_document(dict(
        op="create_trip", title="北京与上海 / Beijing & Shanghai" if upcoming else "北京三日游 / Three days in Beijing",
        start_date="2026-12-22", days=days,
        items=[dict(day=n, text=places[key]["name_zh"], place=places[key],
                    kind="meal" if "bianyifang" in key else "sight", start=time) for n, time, key in stops],
        lodging=dict(area="北京", recommendations=[dict(place=hotel), dict(place=places["pl_bj_haidianyalexuan"])]),
    ), verify_place=checked).document
    event = dict(date=dict(state="unknown"), time=dict(state="unknown"), timezone=known("Asia/Shanghai"),
                 place=known(hotel["address"]))
    fields = dict(party_size=known(2), fixed_items=[dict(
        item_id="hotel-beijing", kind="hotel", description=hotel["name_zh"], applies_to=["party"],
        locked=known(True), booking_status=known("booked"), start=event, end=event)])
    validate_fields(fields, complete=True)
    stamp = datetime(2026, 12, 20, 9, tzinfo=timezone.utc)
    jid = "j-" + ("5" if upcoming else "4") * 32
    trip = Trip(trip_id_for(jid), 1, packed(document))
    journey = Journey(jid, "active", "user", trip.trip_id, None, None, stamp, stamp, None, None, None, None, None)
    origins = {item["id"]: "user" for item in document["items"]}
    return journey_wire(Snapshot(journey, trip, document, origins, (), ()), 1, fields)


examples = source("contracts/message/lio-exploration-examples.4.json")
sys.stdout.buffer.write(packed(dict(today=itinerary(False), upcoming=itinerary(True),
                                   datedChat=examples["structured4_dated"])) + b"\n")
