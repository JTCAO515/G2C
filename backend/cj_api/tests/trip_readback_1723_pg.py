"""#1723 L1 on a fresh restricted PG: scripts/pg_suites.py trip_readback.

A standard account saves a three-day Beijing trip through the save path (TripSavePort, the traveler accepts in the App),
keeps one more place as a wish, and then swaps a day-3 sight for that wish through edit_trip (#2644). Read back through
the server's own surfaces:
- home: GET /v1/journey (what the App's home and schedule read) holds all three days, the swap on day 3;
- roadbook: the ROADBOOK.1 request the App builds from that read (every stop of the server trip; hotels are not
  stops) names the swapped-in place and not the one it replaced, and enrichment fills every place (fake Gaode and model:
  no network, no paid call; this shows the saved data is enough to build and enrich it, not the content's quality);
- ride: every matched place carries what the App's ride page needs (Chinese name and a GCJ-02 coordinate, or an
  address); a place that is not matched carries none of them, so the App offers no ride to it.
Places are matched only through this run's Gaode place records, as on the real path: each record is built from a
synthetic Gaode POI reply by the production parser (cj_place.gaode_v2.prepare/parse, POI.place_projection) and
digested as LocalLioProviderSources.observe_poi2 does; a forged or unobserved place is refused, never matched.
Only counts and field presence are printed, never trip text. Synthetic data only; no product code is changed.
"""
from dataclasses import replace
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parent))
import lio_trip_save_pg as base  # noqa: E402
from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from cj_api import lio_harness_trip as trip  # noqa: E402
from cj_api.journey_routes import register_journey_routes  # noqa: E402
from cj_api.lio_harness.data import HistoryTurn, Stretch, ToolCall, TurnState, write_action  # noqa: E402
from cj_api.lio_harness.ports import perform  # noqa: E402
from cj_api.lio_roadbook import VERSION, MemoryRoadbookCache, RoadbookRequest, RoadbookService  # noqa: E402
from cj_api.local_app import AUDIENCE, ISSUER, KEY_ID, InvitedSubjects, LocalDatabase  # noqa: E402
from cj_auth.admission import AdmissionChecker  # noqa: E402
from cj_auth.jwt_adapter import JWTConfiguration, PyJWTVerifier, StaticPublicKeys, VerificationKey  # noqa: E402
from cj_trip.confirmation import ConfirmationSigner  # noqa: E402
from cj_trip.domain import packed  # noqa: E402
from cj_trip.journey_ops import JourneyOps  # noqa: E402
from cj_trip.journey_tool import _REASONS  # noqa: E402
from cj_trip.journey_places import observed_place_verifier, place_from_record  # noqa: E402
from cj_place.gaode import Config, Response  # noqa: E402
from cj_place.gaode_v2 import POIDetail, parse, prepare  # noqa: E402
from cj_usage.authorization_budget import AuthorizationBudget  # noqa: E402
from cj_usage.roadbook_budget import BEIJING, RoadbookBudget, RoadbookPlaceBudget  # noqa: E402

SUBJECT = 'm4-synthetic-demo-readback1723'
KEY = b'synthetic-trip-save-pg-test-key-00001'


NOW = datetime(2026, 12, 18, tzinfo=timezone.utc)
GAODE = Config('https://restapi.amap.com', 4096, 16384, 10, 60)


def record(amap_id, name, raw, address, operation):
    """One Gaode place record the way the real run makes it: a POI detail reply parsed by cj_place.gaode_v2, its
    place_projection('poi_center') as the payload, digested and referenced as observe_poi2 does."""
    request = prepare(GAODE, POIDetail(amap_id), operation, NOW)
    row = dict(id=amap_id, name=name, adcode='110101', cityname='北京市', address=address, location=raw)
    body = json.dumps(dict(status='1', infocode='10000', pois=[row]), ensure_ascii=False).encode()
    poi, = parse(GAODE, request, Response(request.binding_digest, request.origin, request.path, 200, body, NOW), NOW).pois
    projection = poi.place_projection('poi_center')
    return dict(provider='amap', kind='place', reference=operation + ':poi:' + poi.provider_id,
                sha256=sha256(packed(projection)).hexdigest(), payload=projection)


PALACE = record('B000A8UIN8', '故宫博物院', '116.397029,39.917839', '景山前街4号', 'op-1')
JINGSHAN = record('B000A7BM4H', '景山公园', '116.396908,39.924980', '景山西街44号', 'op-2')
SUMMER = record('B000A7O1CU', '颐和园', '116.273348,39.999820', '新建宫门路19号', 'op-3')
TEMPLE = record('B000A81CB2', '天坛公园', '116.410829,39.881913', '天坛东里甲1号', 'op-4')
LAMA = record('B000A7BGMG', '雍和宫', '116.417296,39.947479', '雍和宫大街12号', 'op-5')
RECORDS = [PALACE, JINGSHAN, SUMMER, TEMPLE, LAMA]
UNSEEN = record('B000A7GWB5', '圆明园', '116.310316,40.008969', '清华西路28号', 'op-6')  # not observed in this run


class Gaode:
    """Answers every lookup with the asked place itself and one metro station: no network."""

    def query(self, operation, params, reserve):
        reserve()
        poi = dict(id='B000A8UIN8', name='合成地点', typecode='110201', location='116.397029,39.917839',
                   address='合成地址1号', cityname='北京市', pname='北京市', business={})
        station = dict(id='BV1', name='合成站(地铁站)', typecode='150500', location='116.401,39.908', distance='620')
        data = {'pois': [poi], 'count': '1'} if operation in ('text', 'detail') else {'pois': [station]}
        return data, json.dumps(data, ensure_ascii=False).encode()


class Flash:
    """A fixed, valid reply in each language: no model is called."""
    REPLY = {
        'zh': dict(summary='合成的介绍。', why_go='合成的理由。', time_needed='约 2 小时',
                   hours_booking='以官方为准。', tickets='以官方为准。', notes='以官方为准。'),
        'en': dict(summary='A synthetic summary.', why_go='A synthetic reason.', time_needed='About 2 hours',
                   hours_booking='Check official sources.', tickets='Check official sources.',
                   notes='Check official sources.'),
    }

    def generate(self, language, messages, reserve):
        reserve()
        return (f'chatcmpl-{uuid4().hex}', {'input_tokens': 10, 'output_tokens': 10},
                json.dumps(self.REPLY[language], ensure_ascii=False), 'stop')


def main(config, conninfo):
    with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {'CJ_ENV': 'local'}):
        exercise(Path(directory), conninfo)


def exercise(directory, conninfo):
    import dev_auth
    auth = directory / 'auth'
    dev_auth.init(auth, [SUBJECT])
    database = LocalDatabase(conninfo, needs_context=True)
    port = base.turn(database, SUBJECT, True, ensure=False)
    owner = port.request.account
    # The Lio side of this run: places pass only as this run's Gaode place records build them.
    port = replace(port, journey=JourneyOps(port.journey.store, key=KEY, verify_place=observed_place_verifier(RECORDS)))

    def step(number, text):
        return replace(port, request=replace(port.request, run_id=f'run-{number}', message_id=f'message-{number}',
                                             text=text))

    hotel = dict(state='unconfirmed', amap_id=None, name_zh='酒店', name_en='Hotel', name_en_source=None,
                 coordinate=None, coordinate_role=None, address=None, source=None)
    create = dict(op='create_trip', title='北京三日', days=[dict(theme='中轴线', area='东城'), dict(theme='皇家园林', area='海淀'),
                                                         dict(theme='祭坛与寺庙', area='东城')],
                  items=[dict(day=1, text='故宫', place=place_from_record(PALACE)),
                         dict(day=1, text='景山', place=place_from_record(JINGSHAN)),
                         dict(day=1, text='烤鸭晚饭', kind='meal'),
                         dict(day=2, text='颐和园', place=place_from_record(SUMMER)),
                         dict(day=3, text='天坛', place=place_from_record(TEMPLE))],
                  lodging=dict(area='东城', recommendations=[dict(place=dict(hotel, name_zh=n, name_en=n))
                                                              for n in ('酒店甲', '酒店乙')]))
    plan = write_action(port.request, 'trip_save', '', 'trip:plan', dict(ops=[create]))
    assert perform(port, plan).state == 'proposed'
    base.app_accept(port, plan)
    keep = step(2, '雍和宫也想去')
    wish = write_action(keep.request, 'trip_save', '', 'trip:wishes',
                        dict(ops=[dict(op='wish_add', text='雍和宫', place=place_from_record(LAMA))]))
    assert perform(keep, wish).state == 'proposed'
    base.app_accept(keep, wish)
    print('PASS a three-day Beijing trip and one wish are saved through the save path, accepted in the App', flush=True)

    # Negative: a place whose record does not match (an edited address) or that this run never observed is refused
    # for its place, and the same wish with a place this run did observe is proposed (the control).
    def add(number, place):
        asked = step(number, '这个也加上')
        action = write_action(asked.request, 'trip_save', '', 'trip:wishes',
                              dict(ops=[dict(op='wish_add', text='合成地点', place=place)]))
        return asked, action, perform(asked, action)

    for number, place in ((4, dict(place_from_record(LAMA), address='合成的别处1号')), (5, place_from_record(UNSEEN))):
        _, _, refused = add(number, place)
        assert refused.state == 'failed' and refused.reason == _REASONS['place'], refused.state
    control, action, made = add(6, place_from_record(SUMMER))
    assert made.state == 'proposed', made.state
    base.app_accept(control, action)
    held = control.journey.store.read_snapshot()
    observed = [place_from_record(LAMA), place_from_record(SUMMER)]
    assert sorted(map(packed, (wish.place for wish in held.wishes))) == sorted(map(packed, observed)), len(held.wishes)
    print('PASS a place with an edited address or one this run never observed is refused for its place and never '
          'becomes matched; the same wish with an observed place is proposed and saved', flush=True)

    # edit_trip: day 3's sight becomes the wish's place, which the journey already holds.
    swap = step(3, '第三天把天坛换成雍和宫')
    snapshot, _ = trip.hooks(database, enabled=lambda: True)
    started = datetime.now(BEIJING)
    state = TurnState(trip=snapshot(owner, None), history=(HistoryTurn('traveler', swap.request.text),),
                      stretch=Stretch('stretch-1723', started, 1))
    call = ToolCall('c', 'edit_trip', json.dumps(dict(ops=[dict(op='replace_item', item='d3.1', text='雍和宫',
                                                                place=place_from_record(LAMA))]), ensure_ascii=False))
    made = trip.edit_trip(database, SimpleNamespace(begun=0), call, swap.request, state)
    assert made.ok and made.content == trip.PROPOSED, made
    base.app_accept(swap, write_action(swap.request, 'trip_save', '', trip.EDIT_TARGET, {}))
    print('PASS edit_trip proposes the day-3 swap and the traveler accepts it', flush=True)

    checker = AdmissionChecker(PyJWTVerifier(JWTConfiguration(ISSUER, AUDIENCE, 'RS256', 0),
                               StaticPublicKeys({KEY_ID: VerificationKey('RS256', (auth / 'public.pem').read_bytes())})),
                               InvitedSubjects(auth / 'invited.json'))
    app = FastAPI()
    with patch.dict(os.environ, {'CJ_JOURNEY': 'on'}):
        assert register_journey_routes(app, database, checker, ConfirmationSigner(b'synthetic-1723-readback-key-0001'))
    headers = {'Authorization': 'Bearer ' + dev_auth.token(auth, SUBJECT, 30)}
    with TestClient(app) as api:
        answer = api.get('/v1/journey', headers=headers)
    assert answer.status_code == 200, answer.status_code
    content = answer.json()['trip']['content']
    items = content['items']
    by_day = {}
    for item in items:
        by_day.setdefault(item['schedule']['start']['day_index'], []).append(item)
    held = lambda day: [item['place']['amap_id'] for item in by_day.get(day, []) if item.get('place')]
    assert sorted(by_day) == [1, 2, 3] and [len(by_day[d]) for d in (1, 2, 3)] == [3, 1, 1], sorted(by_day)
    assert held(3) == [LAMA['payload']['amap_id']] and TEMPLE['payload']['amap_id'] not in sum(map(held, by_day), [])
    print(f'PASS home: /v1/journey reads {len(by_day)} days with {[len(by_day[d]) for d in (1, 2, 3)]} items; '
          'day 3 holds the swapped-in place, the replaced one is gone', flush=True)

    # The App's rule, copied here (it may drift from the App). A server trip reaches the roadbook through
    # LioItinerary.Stop.serverStop in ios/Modules/CJShell/Sources/CJLioUser/LioServerTripPlans.swift (every stop is
    # .unspecified; its Chinese name is the item text; its English name is the matched place's, else the text) and
    # LioItinerary.swift (Stop.name = item.text), then LioRoadbook.placesToFillIn() and LioRoadbookDetail.encode in
    # LioRoadbookDetail.swift (sights, meals, free time and unspecified stops; English name dropped when it equals
    # the Chinese one; no POI id). Hotels are lodging, not stops. RoadbookRequest below is the server's own
    # ROADBOOK.1 schema (contracts/api/ROADBOOK.1.md): the request must pass it before enrich runs.
    def english(item):
        place = item.get('place') or {}
        return place.get('name_en') if place.get('state') == 'matched' else item['text']

    asked = [dict(id=item['id'], name_zh=item['text'],
                  name_en=None if english(item) == item['text'] else english(item), city='北京', poi_id=None)
             for item in items]
    names = [place['name_zh'] for place in asked]
    assert len(asked) == 5 and '雍和宫' in names and '天坛' not in names, len(asked)
    # A synthetic ledger on deploy/tests/test_lio_roadbook.py's fixed clock, inside the M4 authorization window.
    ledger = AuthorizationBudget(directory / 'budget', clock=lambda: datetime(2026, 11, 26, 10, tzinfo=BEIJING))
    service = RoadbookService(Gaode(), Flash(), RoadbookBudget(ledger), RoadbookPlaceBudget(ledger), MemoryRoadbookCache())
    body = dict(version=VERSION, request_id=str(uuid4()), places=asked)
    filled = service.enrich(owner, RoadbookRequest.model_validate(body), lambda: None)['places']
    assert sorted(place['id'] for place in filled) == sorted(place['id'] for place in asked)
    assert all(place['status'] == 'ready' and place['content']['zh'] and place['content']['en'] for place in filled), \
        [place['status'] for place in filled]
    print(f'PASS roadbook: the request built from the read names {len(asked)} places with the swap, and every one '
          'is filled in (fake Gaode and model)', flush=True)

    places = [item['place'] for item in items if item.get('place')] + \
             [hotel['place'] for hotel in content['lodging']['recommendations']]
    matched = [place for place in places if place['state'] == 'matched']

    def rideable(place):
        point = place.get('coordinate') or {}
        located = point.get('crs') == 'GCJ-02' and bool(point.get('longitude')) and bool(point.get('latitude'))
        return bool(place.get('name_zh')) and (located or bool(place.get('address')))

    assert len(matched) == 4 and all(rideable(place) for place in matched), len(matched)
    others = [place for place in places if place['state'] != 'matched']
    # The meal saved without a place gets an unconfirmed one (its name only), as do the two hotels.
    assert len(others) == 3 and not any(place.get('coordinate') or place.get('address') for place in others), \
        (len(others), [sorted(k for k, v in place.items() if v is not None) for place in others])
    print(f'PASS ride: all {len(matched)} matched places carry a Chinese name and a GCJ-02 coordinate or an address; '
          f'the {len(others)} unmatched places (the meal and two hotels) carry neither', flush=True)


if __name__ == '__main__':
    path = Path(os.environ['CJ_E2E_CONNINFO'])
    main(json.loads(path.read_text()), path)
