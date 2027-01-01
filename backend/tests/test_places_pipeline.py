"""The place library: field rules, drafts in the Codex formats, and the byte-identical copies (#1985)."""
import copy
import importlib.util
import json
from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'knowledge/places'))
import generate  # noqa: E402
import placelib  # noqa: E402

_spec = importlib.util.spec_from_file_location('places_validate', ROOT / 'knowledge/places/validate.py')
validate = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(validate)

# C1 sample with its "a | b" alternatives resolved: what Codex is asked to deliver.
C1 = {
    'id': 'pl_bj_gugong', 'city': 'beijing', 'category': 'attraction', 'subcategory': 'history', 'tier': 'main',
    'name_zh': '故宫博物院', 'name_en': 'The Palace Museum (Forbidden City)', 'aliases_zh': ['故宫', '紫禁城'],
    'aliases_en': ['Forbidden City'], 'address_zh': '北京市东城区景山前街4号', 'address_en': None, 'address_source': 'official',
    'district_zh': '东城区',
    'nearest_metro': {'station_zh': '天安门东', 'station_en': "Tian'anmen East", 'line': '1号线', 'exit': None},
    'hours_zh': '8:30–17:00（旺季），周一闭馆', 'hours_source': 'https://www.dpm.org.cn/tickets.html',
    'ticket': {'booking': 'required', 'passport_required': True, 'price_cny': 60, 'closed_weekdays': [1],
               'booking_channel_zh': '故宫博物院官网或官方小程序实名预约', 'booking_url': 'https://www.dpm.org.cn/'},
    'intro_short_zh': '明清两代皇宫，世界最大的古代宫殿建筑群。',
    'intro_short_en': 'The imperial palace of the Ming and Qing dynasties, now a museum.',
    'intro_long_zh': '故宫是明清两代的皇宫，沿中轴线布局，保存着大量宫殿和文物。',
    'intro_long_en': 'The Forbidden City was the imperial palace for almost five centuries and is laid out along the central axis.',
    'visit_minutes': 180, 'best_time_zh': '上午开门即入，避开周末',
    'foreigner_signals': {'english_signage': True, 'foreign_cards': None, 'english_service': True,
                          'evidence': ['https://en.dpm.org.cn/']},
    'external_signals': [{'source': 'tripadvisor', 'metric': 'rank_in_city', 'value': 1, 'as_of': '2026-11-28',
                          'url': 'https://www.tripadvisor.com/Attraction_Review-g294212-d325811'}],
    'official_url': 'https://www.dpm.org.cn/', 'sources': ['https://www.dpm.org.cn/tickets.html'],
    'checked_on': '2026-11-28', 'confidence': 'high', 'notes': None,
}
C7 = {
    'id': 'pl_bj_pek', 'city': 'beijing', 'category': 'hub', 'hub_type': 'airport',
    'name_zh': '北京首都国际机场', 'name_en': 'Beijing Capital International Airport', 'code': 'PEK',
    'terminals': [{'name': 'T3', 'note_zh': '国际航班主要在 T3'}],
    'to_city_zh': ['机场快轨到东直门约 20 分钟'], 'to_city_en': ['Airport Express to Dongzhimen, about 20 minutes'],
    'foreigner_tips_zh': ['入境后可在到达厅办理外币兑换'], 'official_url': 'https://www.bcia.com.cn/',
    'sources': ['https://www.bcia.com.cn/'], 'checked_on': '2026-11-28', 'confidence': 'high',
}
C8_HOTEL = {
    'id': 'pl_bj_hotel_demo', 'city': 'beijing', 'category': 'hotel', 'subcategory': 'international_brand',
    'tier': 'main', 'name_zh': '北京示例酒店', 'name_en': 'Beijing Demo Hotel', 'aliases_zh': [], 'aliases_en': [],
    'address_zh': '北京市朝阳区示例路1号', 'address_source': 'official', 'star': 5, 'price_band': '>2000', 'accepts_foreigners': True,
    'foreign_service': {'english_front_desk': True, 'foreign_guest_share': None, 'foreign_guest_experience': '长期接待外籍客人',
                        'international_brand': None, 'evidence_zh': '官网英文页列出英文前台。', 'evidence': ['https://www.example-hotel.com.cn/en/']},
    'foreigner_signals': {'english_signage': True, 'foreign_cards': True, 'english_service': True,
                          'evidence': ['https://www.example-hotel.com.cn/en/']},
    'intro_short_zh': '朝阳区的国际品牌酒店。', 'intro_short_en': 'An international-brand hotel in Chaoyang.',
    'intro_long_zh': '位于朝阳区，设有英文前台，方便外国游客入住。',
    'intro_long_en': 'In Chaoyang, with an English-speaking front desk that suits foreign guests.',
    'official_url': 'https://www.example-hotel.com.cn/', 'sources': ['https://www.example-hotel.com.cn/en/'],
    'checked_on': '2026-11-28', 'confidence': 'medium',
}


def library_entry(draft, **extra):
    """What an approved draft becomes: normalised, without internal signals, located and reviewed."""
    entry = {key: draft.get(key) for key in placelib.fields_for(draft['category'], library=True)}
    for key in ('aliases_zh', 'aliases_en'):
        entry[key] = draft.get(key) or []
    entry.pop('external_signals', None)
    entry['tier'] = draft.get('tier', 'main')
    entry['rank'] = 1
    entry['location'] = {'gcj02': {'lat': 39.916345, 'lng': 116.397155}, 'amap_id': 'B000A8UIN8',
                         'amap_name': '故宫博物院', 'method': 'amap-poi-search', 'geocoded_on': '2026-11-29'}
    entry['review'] = {'status': 'approved', 'reviewer': 'JT', 'reviewed_on': '2026-11-30', 'note': None}
    entry.update(extra)
    return entry


def city_doc(*places, city='beijing'):
    return {'version': placelib.VERSION, 'city': city, 'places': sorted(places, key=lambda p: p['id'])}


def write_city(tmp_path, doc):
    path = tmp_path / 'places' / f'{doc["city"]}.v1.json'
    path.parent.mkdir(exist_ok=True)
    path.write_text(placelib.dumps(doc), encoding='utf-8')
    return path


def layout(tmp_path):
    return generate.Layout(tmp_path / 'places', tmp_path / 'server', tmp_path / 'app' / 'LioPlaces.v1.json')


# ---------------------------------------------------------------- drafts in the Codex formats

@pytest.mark.parametrize('draft', [C1, C7, C8_HOTEL], ids=['C1', 'C7', 'C8'])
def test_codex_samples_are_valid_drafts(draft):
    assert placelib.check_draft(draft) == ([], [])


def test_a_null_field_from_another_category_is_dropped_silently():
    assert placelib.check_draft({**C8_HOTEL, 'ticket': None, 'visit_minutes': None, 'best_time_zh': None}) == ([], [])
    assert placelib.check_draft({**C8_HOTEL, 'visit_minutes': 90})[1]


def test_draft_with_unknown_field_is_kept_with_a_warning():
    errors, warnings = placelib.check_draft({**C1, 'mood': 'calm'})
    assert errors == [] and any('mood' in w for w in warnings)


@pytest.mark.parametrize('change', [
    lambda e: e.update(lat=39.9),                                   # coordinates come from Amap, not the draft
    lambda e: e.update(location={'lat': 1, 'lng': 2}),
    lambda e: e.update(id='gugong'),
    lambda e: e.update(id='pl_sh_gugong'),                          # abbreviation of another city
    lambda e: e.update(city='tokyo'),
    lambda e: e.update(category='museum'),
    lambda e: e.update(subcategory='castle'),
    lambda e: e.update(sources=[]),
    lambda e: e.update(official_url='http://www.dpm.org.cn/'),          # user-facing links must be https
    lambda e: e.update(sources=['https://www.tripadvisor.com/Attraction_Review-1']),
    lambda e: e.update(hours_source='https://www.mafengwo.cn/poi/1.html'),
    lambda e: e.update(sources=['https://www.ctrip.com./x']),          # trailing dot is the same host
    lambda e: e.update(sources=['https://WWW.DIANPING.COM./shop/1']),
    lambda e: e.update(sources=['https://xhslink.com/abc']),
    lambda e: e.update(checked_on='2026-02-30'),
    lambda e: e.update(confidence='certain'),
    lambda e: e.update(intro_short_zh='长' * 41),
    lambda e: e.update(intro_long_en='x' * 451),
    lambda e: e.update(intro_short_zh='两行\n文字'),
    lambda e: e.update(visit_minutes='三小时'),
    lambda e: e['ticket'].update(closed_weekdays=[0]),
    lambda e: e['ticket'].update(booking='maybe'),
    lambda e: e['foreigner_signals'].update(evidence=[]),           # a stated signal needs evidence
    lambda e: e['nearest_metro'].update(station_zh=None),
    lambda e: e.pop('name_en'),
])
def test_invalid_c1_draft_is_rejected(change):
    entry = copy.deepcopy(C1)
    change(entry)
    errors, _ = placelib.check_draft(entry)
    assert errors


def test_hotel_draft_must_accept_foreigners_with_evidence():
    assert placelib.check_draft({**C8_HOTEL, 'accepts_foreigners': False})[0]
    assert placelib.check_draft({**C8_HOTEL, 'foreigner_signals': None})[0]
    assert placelib.check_draft({**C8_HOTEL, 'price_band': '100'})[0]


def test_hub_draft_needs_type_and_code():
    assert placelib.check_draft({**C7, 'hub_type': 'port'})[0]
    assert placelib.check_draft({**C7, 'code': None})[0]                           # an airport needs its code
    assert placelib.check_draft({**C7, 'hub_type': 'rail', 'code': None}) == ([], [])  # a railway station has none


def test_http_is_accepted_for_reference_sources_but_not_for_user_facing_links():
    old_site = 'http://wglj.gz.gov.cn/mdjl/cjwt/jdjq/content/post_10878687.html'
    assert placelib.check_draft({**C1, 'sources': [old_site]}) == ([], [])
    assert placelib.check_draft({**C1, 'foreigner_signals': {**C1['foreigner_signals'], 'evidence': [old_site]}}) == ([], [])
    assert placelib.check_draft({**C1, 'official_url': old_site})[0]
    assert placelib.check_draft({**C1, 'hours_source': old_site})[0]
    assert placelib.check_draft({**C1, 'ticket': {**C1['ticket'], 'booking_url': old_site}})[0]
    assert placelib.check_draft({**C1, 'sources': ['ftp://example.org/x']})[0]


def test_http_does_not_get_a_third_party_site_past_the_blacklist():
    for bad in ('http://www.tripadvisor.com/x', 'http://www.ctrip.com./x', 'http://www.booking.com/h'):
        assert placelib.check_draft({**C1, 'sources': [bad]})[0], bad
        assert placelib.check_draft({**C1, 'foreigner_signals': {**C1['foreigner_signals'], 'evidence': [bad]}})[0], bad


def test_library_hub_rules_match_the_draft_rules(tmp_path):
    airport, station = library_entry(C7), library_entry(C7, id='pl_bj_beijingnan', hub_type='rail', code=None,
                                                         name_zh='北京南站', name_en='Beijing South', aliases_zh=[], aliases_en=[], rank=2)
    assert placelib.load_city(write_city(tmp_path, city_doc(airport, station)))
    with pytest.raises(placelib.Invalid):
        placelib.load_city(write_city(tmp_path, city_doc(library_entry(C7, code=None))))      # an airport without its code


def test_hotel_foreign_service_is_the_structured_object_codex_delivers():
    assert placelib.check_draft({**C8_HOTEL, 'foreign_service': {'english_front_desk': None, 'foreign_guest_share': None,
                                'foreign_guest_experience': None, 'international_brand': 'Marriott Bonvoy',
                                'evidence_zh': '官网列出。', 'evidence': ['https://www.marriott.com/en-us/hotels/x/']}}) == ([], [])
    assert placelib.check_draft({**C8_HOTEL, 'foreign_service': '英文前台'})[0]                 # the old free-text shape
    assert placelib.check_draft({**C8_HOTEL, 'foreign_service': {'english_front_desk': 'yes'}})[0]
    assert placelib.check_draft({**C8_HOTEL, 'foreign_service': None}) == ([], [])


def test_a_malformed_entry_is_an_error_not_a_crash():
    assert placelib.check_draft('not an object')[0]
    assert placelib.check_draft({**C1, 'ticket': 'free'})[0]
    assert placelib.check_draft({**C1, 'sources': 'https://www.dpm.org.cn/'})[0]


# ---------------------------------------------------------------- the library shape

def test_library_entry_from_a_c1_draft_is_valid_and_drops_internal_signals(tmp_path):
    entry = library_entry(C1)
    assert 'external_signals' not in entry
    doc = placelib.load_city(write_city(tmp_path, city_doc(entry)))
    assert doc['places'][0]['location']['amap_id'] == 'B000A8UIN8'


def test_every_category_has_a_valid_library_shape(tmp_path):
    hub = library_entry(C7)
    doc = placelib.load_city(write_city(tmp_path, city_doc(library_entry(C1), hub, library_entry(C8_HOTEL, rank=1))))
    assert {p['category'] for p in doc['places']} == {'attraction', 'hub', 'hotel'}


def _library_with(tmp_path, change):
    entry = library_entry(C1)
    change(entry)
    return write_city(tmp_path, city_doc(entry))


@pytest.mark.parametrize('change', [
    lambda e: e['location']['gcj02'].update(lat=0, lng=0),                       # (0,0) was once accepted (#1943)
    lambda e: e['location']['gcj02'].update(lat=31.23, lng=121.47),              # Shanghai point in the Beijing file
    lambda e: e['location']['gcj02'].update(lat=39.9163451),                      # more than six decimals
    lambda e: e['location'].update(amap_id=None),                                 # an Amap match needs its id
    lambda e: e['location'].update(method='guess'),
    lambda e: e.pop('location'),
    lambda e: e.pop('review'),
    lambda e: e['review'].update(status='pending'),
    lambda e: e['review'].update(reviewer=''),
    lambda e: e.update(external_signals=[]),                                      # never in the library
    lambda e: e.update(aliases_zh=None),
    lambda e: e.update(intro_long_zh=None),
    lambda e: e.update(rank=0),
    lambda e: e.update(extra=True),
    lambda e: e.update(city='shanghai'),
])
def test_invalid_library_entry_is_rejected(tmp_path, change):
    with pytest.raises(placelib.Invalid):
        placelib.load_city(_library_with(tmp_path, change))


def test_manual_location_does_not_need_an_amap_id(tmp_path):
    def manual(entry):
        entry['location'].update(method='manual', amap_id=None, amap_name=None)
    assert placelib.load_city(_library_with(tmp_path, manual))


def test_city_file_rules(tmp_path):
    first, second = library_entry(C1), library_entry(C1, id='pl_bj_other', name_zh='别处', name_en='Elsewhere', aliases_zh=[], aliases_en=[], rank=2)
    assert placelib.load_city(write_city(tmp_path, city_doc(first, second)))
    duplicate_id = library_entry(C1, name_zh='重名', name_en='Same id', aliases_zh=[], aliases_en=[])
    shared_alias = library_entry(C1, id='pl_bj_shared', name_zh='另一个', name_en='Another', rank=2)  # keeps the aliases of first
    same_rank = library_entry(C1, id='pl_bj_rank', name_zh='排名重复', name_en='Same rank', aliases_zh=[], aliases_en=[])
    for broken in (city_doc(first, duplicate_id), city_doc(first, shared_alias), city_doc(first, same_rank)):
        with pytest.raises(placelib.Invalid):
            placelib.load_city(write_city(tmp_path, broken))
    unsorted = {'version': placelib.VERSION, 'city': 'beijing', 'places': [second, first]}
    with pytest.raises(placelib.Invalid):
        placelib.load_city(write_city(tmp_path, unsorted))


def test_file_name_and_keys_must_match(tmp_path):
    path = write_city(tmp_path, city_doc(library_entry(C1)))
    path.rename(path.with_name('shanghai.v1.json'))
    with pytest.raises(placelib.Invalid):
        placelib.load_city(path.with_name('shanghai.v1.json'))
    raw = placelib.dumps(city_doc(library_entry(C1))).replace('"version"', '"version": "x", "version"', 1)
    path.write_text(raw, encoding='utf-8')
    with pytest.raises(placelib.Invalid):
        placelib.load_city(path)  # duplicate JSON key


# ---------------------------------------------------------------- booking rules stay the one source

def _rule(requirement, closed):
    return {'id': 'beijing.gugong', 'name': {'zh': '故宫博物院', 'en': 'The Palace Museum'}, 'aliases': ['故宫'],
            'requirement': requirement, 'closed_weekdays': closed}


def test_places_may_not_contradict_the_booking_rule_table():
    docs = [city_doc(library_entry(C1))]
    assert validate.booking_conflicts(docs, [_rule('required', ['monday'])]) == []
    assert validate.booking_conflicts(docs, [_rule('required', None)]) == []
    assert validate.booking_conflicts(docs, [_rule('not_required', ['monday'])])
    assert validate.booking_conflicts(docs, [_rule('required', ['tuesday'])])
    assert validate.booking_conflicts(docs, [{**_rule('required', None), 'name': {'zh': 'x', 'en': 'y'}, 'aliases': []}]) == []


def test_validate_reports_an_id_used_in_two_city_files(tmp_path):
    lay = layout(tmp_path)
    write_city(tmp_path, city_doc(library_entry(C1)))
    shanghai = library_entry(C1, city='shanghai', location={**library_entry(C1)['location'], 'gcj02': {'lat': 31.2304, 'lng': 121.4737}})
    write_city(tmp_path, city_doc(shanghai, city='shanghai'))
    with pytest.raises(placelib.Invalid):
        validate.validate(lay, rules=[])  # id pl_bj_gugong has the Beijing abbreviation inside the Shanghai file


# ---------------------------------------------------------------- generated copies

def test_copies_are_generated_and_checked_byte_for_byte(tmp_path):
    lay = layout(tmp_path)
    source = write_city(tmp_path, city_doc(library_entry(C1), library_entry(C7)))
    assert [p.name for p in generate.stale(lay)] == ['places_beijing.v1.json', 'LioPlaces.v1.json']
    generate.write(lay)
    assert generate.stale(lay) == []
    assert generate.server_copy(lay, 'beijing').read_bytes() == source.read_bytes()
    app = json.loads(lay.app_path.read_text(encoding='utf-8'))
    assert app['version'] == placelib.APP_VERSION
    gugong = next(p for p in app['places'] if p['id'] == 'pl_bj_gugong')
    assert gugong['kind'] == 'history' and gugong['lat'] == 39.916345 and gugong['thumb'] is None
    assert list(gugong) == list(generate.APP_KEYS)
    assert 'ticket' not in gugong and 'review' not in gugong and 'external_signals' not in gugong
    assert [p['category'] for p in app['places']] == ['attraction', 'hub']


def test_app_copy_carries_a_hotels_filter_fields_and_every_places_amap_id():
    located = lambda amap_id: {**library_entry(C1)['location'], 'amap_id': amap_id}   # noqa: E731
    hotel = library_entry(C8_HOTEL, id='pl_bj_hotel_demo', rank=3, location=located('B0HOTEL'))
    text = generate.render_app([city_doc(library_entry(C1, location=located('B0GUGONG')), hotel)])
    places = {p['id']: p for p in json.loads(text)['places']}
    stay = places['pl_bj_hotel_demo']
    assert (stay['price_band'], stay['star'], stay['accepts_foreigners']) == ('>2000', 5, True)
    assert stay['amap_id'] == 'B0HOTEL' and places['pl_bj_gugong']['amap_id'] == 'B0GUGONG'
    sight = places['pl_bj_gugong']                                   # not a hotel: the three fields are null
    assert (sight['price_band'], sight['star'], sight['accepts_foreigners']) == (None, None, None)
    assert list(stay) == list(generate.APP_KEYS) == list(sight)


@pytest.mark.parametrize('host', ['https://www.booking.com/hotel/cn/x.html', 'https://hotels.ctrip.com/h/1.html', 'http://m.tripadvisor.com.hk/x',
                                  'https://www.agoda.com/x', 'https://www.hotels.com/ho1/', 'https://hotel.elong.com/x', 'https://www.ly.com/x',
                                  'https://www.airbnb.com/rooms/1', 'https://www.trivago.com/x'])
def test_a_booking_channel_is_never_a_source_so_its_price_never_gets_in(host):
    for entry in ({**C8_HOTEL, 'sources': [*C8_HOTEL['sources'], host]}, {**C1, 'category': 'food', 'subcategory': 'local',
                                                                         'price_per_person_cny': 80, 'sources': [host]}):
        errors, _ = placelib.check_draft(entry)
        assert errors and 'third-party' in errors[0]


def test_the_operators_own_page_may_carry_a_price_and_a_hotel_class_is_checked():
    assert placelib.check_draft(C8_HOTEL)[0] == []
    assert placelib.check_draft({**C8_HOTEL, 'hotel_class': 'luxury'})[0] == []
    assert placelib.check_draft({**C8_HOTEL, 'hotel_class': 'five-star'})[0]


@pytest.mark.parametrize('damage', ['server', 'app', 'source'])
def test_a_changed_fact_without_regeneration_is_detected(tmp_path, damage):
    lay = layout(tmp_path)
    source = write_city(tmp_path, city_doc(library_entry(C1)))
    generate.write(lay)
    target = {'server': generate.server_copy(lay, 'beijing'), 'app': lay.app_path, 'source': source}[damage]
    target.write_text(target.read_text(encoding='utf-8').replace('故宫博物院', '故宫博物馆', 1), encoding='utf-8')
    assert generate.stale(lay), f'a changed {damage} must be reported'


def test_a_copy_without_a_source_is_stale_and_write_removes_it(tmp_path):
    lay = layout(tmp_path)
    write_city(tmp_path, city_doc(library_entry(C1)))
    generate.write(lay)
    (tmp_path / 'places' / 'beijing.v1.json').unlink()
    assert sorted(p.name for p in generate.stale(lay)) == ['LioPlaces.v1.json', 'places_beijing.v1.json']
    generate.write(lay)
    assert generate.stale(lay) == [] and not lay.app_path.exists()


def test_a_non_canonical_source_is_rejected(tmp_path):
    lay = layout(tmp_path)
    path = write_city(tmp_path, city_doc(library_entry(C1)))
    path.write_text(json.dumps(json.loads(path.read_text(encoding='utf-8')), ensure_ascii=False), encoding='utf-8')
    with pytest.raises(placelib.Invalid):
        generate.stale(lay)
    generate.write(lay)  # --write canonicalises
    assert generate.stale(lay) == []


def test_app_copy_orders_by_city_category_rank():
    first = library_entry(C1, rank=2)
    second = library_entry(C1, id='pl_bj_a_park', name_zh='公园', name_en='A Park', aliases_zh=[], aliases_en=[], rank=1)
    third = library_entry(C1, id='pl_bj_unranked', name_zh='无名', name_en='Unranked', aliases_zh=[], aliases_en=[], rank=None)
    text = generate.render_app([city_doc(first, second, third)], {'pl_bj_a_park': 'pl_bj_a_park_thumb.png'})
    places = json.loads(text)['places']
    assert [p['id'] for p in places] == ['pl_bj_a_park', 'pl_bj_gugong', 'pl_bj_unranked']
    assert places[0]['thumb'] == 'pl_bj_a_park_thumb.png'


# ---------------------------------------------------------------- the hubs copy for the 大交通 page

def _hub_layout(tmp_path):
    return generate.Layout(tmp_path / 'places', tmp_path / 'server', tmp_path / 'app' / 'LioPlaces.v1.json', None,
                           tmp_path / 'app' / 'LioTransportHubs.v1.json')


def _rail(**change):
    return library_entry({**C7, 'id': 'pl_bj_beijingnan', 'name_zh': '北京南站', 'name_en': 'Beijing South Railway Station',
                          'hub_type': 'rail', 'code': None, 'terminals': None}, **change)


def test_the_hubs_copy_has_the_shape_the_transport_page_reads_and_orders_airports_first(tmp_path):
    lay = _hub_layout(tmp_path)
    airport = library_entry({**C7, 'terminals': [{'name': 'T3', 'note_zh': '国际航班', 'note_en': 'International flights'}, {'name': 'T2', 'note_zh': None}]}, rank=2)
    write_city(tmp_path, city_doc(library_entry(C1), _rail(rank=1), airport))
    generate.write(lay)
    doc = json.loads(lay.hubs_path.read_text(encoding='utf-8'))
    assert doc['version'] == 'g2c-transport-hubs.1' and doc['status'] == 'approved'
    assert [p['id'] for p in doc['places']] == ['pl_bj_pek', 'pl_bj_beijingnan']              # airport before rail whatever the rank
    pek = doc['places'][0]
    assert list(pek) == list(generate.HUB_KEYS) and pek['code'] == 'PEK' and pek['hub_type'] == 'airport'
    assert pek['terminals'] == [{'name': 'T3', 'note_zh': '国际航班', 'note_en': 'International flights'},
                                {'name': 'T2', 'note_zh': None, 'note_en': None}]
    assert doc['places'][1]['terminals'] is None and doc['places'][1]['code'] is None
    assert all('review' not in p and 'location' not in p and 'rank' not in p for p in doc['places'])
    assert generate.stale(lay) == []


def test_expansion_city_hubs_leave_the_transport_copy_readable(tmp_path, monkeypatch):
    lay = _hub_layout(tmp_path)
    old_hub = library_entry(C7)
    write_city(tmp_path, city_doc(old_hub))
    generate.write(lay)
    old_pack = lay.hubs_path.read_bytes()

    monkeypatch.setitem(placelib.CITY_BOXES, 'xian', (34.1, 34.5, 108.7, 109.3))
    xian_location = {**old_hub['location'], 'gcj02': {'lat': 34.3, 'lng': 108.95}}
    xian = _rail(id='pl_xa_rail_fixture', city='xian', name_zh='西安测试站', name_en="Xi'an Test Station",
                 location=xian_location)
    source = write_city(tmp_path, city_doc(xian, city='xian'))

    generate.write(lay)

    assert lay.hubs_path.read_bytes() == old_pack
    assert generate.server_copy(lay, 'xian').read_bytes() == source.read_bytes()
    assert [entry['id'] for entry in json.loads(lay.app_path.read_bytes())['places']] == [old_hub['id'], xian['id']]
    assert generate.stale(lay) == []


def test_no_approved_hub_means_no_hubs_copy_and_the_transport_lines_draft_is_left_alone(tmp_path):
    lay = _hub_layout(tmp_path)
    lay.hubs_path.parent.mkdir(parents=True)
    draft = json.dumps({'version': 'g2c-transport-hubs.1', 'status': 'draft', 'places': []})
    lay.hubs_path.write_text(draft, encoding='utf-8')
    write_city(tmp_path, city_doc(library_entry(C1)))                                          # a library with no hub at all
    generate.write(lay)
    assert lay.hubs_path.read_text(encoding='utf-8') == draft and generate.stale(lay) == []
    retired = library_entry(C7, review={'status': 'retired', 'reviewer': 'JT', 'reviewed_on': '2026-11-30', 'note': None})
    write_city(tmp_path, city_doc(library_entry(C1), retired))                                 # a retired hub does not count
    generate.write(lay)
    assert lay.hubs_path.read_text(encoding='utf-8') == draft


@pytest.mark.parametrize('content', ['{ not json', '[]', '{"version": "g2c-transport-hubs.1"}', '"approved"'])
def test_a_file_at_the_hubs_path_that_is_not_a_generated_pack_is_never_removed(tmp_path, content):
    lay = _hub_layout(tmp_path)
    lay.hubs_path.parent.mkdir(parents=True)
    lay.hubs_path.write_text(content, encoding='utf-8')
    write_city(tmp_path, city_doc(library_entry(C1)))
    generate.write(lay)                                                                  # the other copies are made, this file is not touched
    assert lay.hubs_path.read_text(encoding='utf-8') == content and generate.stale(lay) == []


def test_the_generated_pack_takes_over_the_draft_and_orders_cities_the_way_the_app_does(tmp_path):
    lay = _hub_layout(tmp_path)
    lay.hubs_path.parent.mkdir(parents=True)
    lay.hubs_path.write_text('{"version": "g2c-transport-hubs.1", "status": "draft", "places": []}', encoding='utf-8')
    shanghai = library_entry({**C7, 'id': 'pl_sh_pvg', 'city': 'shanghai', 'code': 'PVG', 'name_zh': '浦东', 'name_en': 'Pudong'},
                             location={**library_entry(C1)['location'], 'gcj02': {'lat': 31.1443, 'lng': 121.8083}})
    write_city(tmp_path, city_doc(shanghai, city='shanghai'))
    write_city(tmp_path, city_doc(library_entry(C7)))
    assert lay.hubs_path in generate.stale(lay)                                     # the draft is now behind the library
    generate.write(lay)
    doc = json.loads(lay.hubs_path.read_text(encoding='utf-8'))
    assert doc['status'] == 'approved' and [p['id'] for p in doc['places']] == ['pl_bj_pek', 'pl_sh_pvg']   # Beijing before Shanghai


def test_a_hubs_copy_the_app_would_refuse_for_its_size_is_not_written(tmp_path, monkeypatch):
    lay = _hub_layout(tmp_path)
    write_city(tmp_path, city_doc(library_entry(C7)))
    monkeypatch.setattr(generate, 'HUBS_MAXIMUM_BYTES', 100)
    with pytest.raises(placelib.Invalid):
        generate.expected(lay)


def test_an_approved_hubs_copy_without_an_approved_hub_behind_it_is_stale_and_removed(tmp_path):
    lay = _hub_layout(tmp_path)
    write_city(tmp_path, city_doc(library_entry(C1), library_entry(C7)))
    generate.write(lay)
    assert lay.hubs_path.is_file()
    write_city(tmp_path, city_doc(library_entry(C1)))
    assert lay.hubs_path in generate.stale(lay)
    generate.write(lay)
    assert not lay.hubs_path.exists() and generate.stale(lay) == []


def test_a_changed_hubs_copy_is_detected(tmp_path):
    lay = _hub_layout(tmp_path)
    write_city(tmp_path, city_doc(library_entry(C7)))
    generate.write(lay)
    lay.hubs_path.write_text(lay.hubs_path.read_text(encoding='utf-8').replace('PEK', 'XXX'), encoding='utf-8')
    assert generate.stale(lay) == [lay.hubs_path]


@pytest.mark.parametrize('code', [None, 'pek', 'PE', 'PEKK'])
def test_an_airport_the_app_would_refuse_is_refused_here_first(tmp_path, code):
    lay = _hub_layout(tmp_path)
    write_city(tmp_path, city_doc(library_entry({**C7, 'code': code})))
    with pytest.raises(placelib.Invalid):
        generate.expected(lay)


def test_terminal_notes_may_carry_an_english_line_and_nothing_else_extra():
    assert placelib.check_draft({**C7, 'terminals': [{'name': 'T1', 'note_zh': None, 'note_en': 'Domestic'}]})[0] == []
    assert placelib.check_draft({**C7, 'terminals': [{'name': 'T1', 'note_zh': None}]})[0] == []
    assert placelib.check_draft({**C7, 'terminals': [{'name': 'T1', 'note_zh': None, 'note_fr': 'x'}]})[0]


# ---------------------------------------------------------------- the repository itself

def test_committed_library_and_copies_are_in_step():
    docs, problems = validate.validate()
    assert problems == []
    assert generate.stale() == [], 'run python3 -B knowledge/places/validate.py --write'
    assert generate.LAYOUT.app_path == ROOT / 'ios/Modules/CJShell/Sources/CJLioUser/Resources/LioPlaces.v1.json'
    assert [d['city'] for d in docs] == [c for c in placelib.CITIES if (placelib.PLACES_DIR / f'{c}.v1.json').is_file()]


def test_the_app_package_declares_the_copy_once_it_exists():
    """SwiftPM lists resources one by one: a generated App copy that Package.swift does not name is never bundled."""
    if generate.LAYOUT.app_path.is_file():
        package = (ROOT / 'ios/Modules/CJShell/Package.swift').read_text(encoding='utf-8')
        assert 'Resources/LioPlaces.v1.json' in package, 'add .process("Resources/LioPlaces.v1.json") to the CJLioUser target'


def test_new_categories_go_to_the_server_and_require_complete_visitor_information(tmp_path):
    experience = library_entry({
        'id': 'pl_bj_exp', 'city': 'beijing', 'category': 'experience', 'subcategory': 'craft',
        **{k: C1[k] for k in (*placelib.INTRO, 'address_zh', 'address_source', 'sources', 'checked_on', 'confidence')},
        'name_zh': '工艺体验', 'name_en': 'Craft Experience', 'booking': 'recommended',
    })
    service = library_entry({
        **experience, 'id': 'pl_bj_locker', 'category': 'service', 'subcategory': 'luggage',
        'name_zh': '行李柜台', 'name_en': 'Luggage Desk', 'services_zh': '人工寄存', 'needs_passport': False,
        'intro_long_zh': None, 'intro_long_en': None,
    })
    with pytest.raises(placelib.Invalid, match='name_en'):
        placelib.check_library_entry({**service, 'name_en': None}, 'beijing')
    for key, value in [('services_zh', '长' * 81), ('needs_passport', 'false'), ('subcategory', 'medical')]:
        with pytest.raises(placelib.Invalid, match=key):
            placelib.check_library_entry({**service, key: value}, 'beijing')
    with pytest.raises(placelib.Invalid, match='address_zh'):
        placelib.check_library_entry({**experience, 'address_zh': None}, 'beijing')
    lay = layout(tmp_path)
    source = write_city(tmp_path, city_doc(experience, service))
    outputs = generate.expected(lay)
    assert outputs == {generate.server_copy(lay, 'beijing'): source.read_bytes()}
    write_city(tmp_path, city_doc(experience, service, library_entry(C1)))
    assert [p['id'] for p in json.loads(generate.expected(lay)[lay.app_path])['places']] == [C1['id']]


def test_new_city_coordinate_validation_requires_its_generated_box(monkeypatch):
    monkeypatch.delitem(placelib.CITY_BOXES, 'xian', raising=False)
    spot = library_entry({**C1, 'city': 'xian', 'id': 'pl_xa_demo'})
    with pytest.raises(placelib.Invalid, match='box for xian has not been generated'):
        placelib.check_library_entry(spot, 'xian')


@pytest.mark.parametrize('address, expected', [
    ('北京市东城区景山前街4号', True), ('虹桥路一号', True), ('朝阳公园路6号蓝色港湾', True), ('成都市锦江区水井街19–21号', True),
    ('北京首都国际机场T2航站楼一层7号门内', False), ('福田区地铁7号线皇岗口岸站', False), ('广州塔码头5号登船口', False),
    ('东方新天地首层SS02号', False), ('南京市栖霞区南京东站', False), (None, False),
    ('成都市锦江区新光华街7号航天科技大厦', True), ('西湖街道圣塘景区2号-1', True), ('建设路8号站前广场', True),
    ('白云机场2号航站楼', False), ('前门西大街正阳市场3号楼', False), ('罗湖站2号出口', False),
    ('深圳市福田区莲花路1120号门诊楼六楼', True), ('深圳市福田区莲花路1120号門診樓六樓', True),
])
def test_which_addresses_count_as_having_a_door_number(address, expected):
    assert placelib.has_door_number(address) is expected


def test_a_door_number_needs_a_stated_source_level():
    entry = library_entry(C1)
    for level in ('official', 'map'):
        placelib.check_library_entry({**entry, 'address_source': level}, 'beijing')
    with pytest.raises(placelib.Invalid, match='address_source: address_zh has a door number'):
        placelib.check_library_entry({**entry, 'address_source': None}, 'beijing')
    with pytest.raises(placelib.Invalid, match='address_source: one of'):
        placelib.check_library_entry({**entry, 'address_source': 'amap'}, 'beijing')
    with pytest.raises(placelib.Invalid, match='matched amap_id'):
        placelib.check_library_entry({**entry, 'address_source': 'map', 'location': {**entry['location'], 'amap_id': None,
                                                                                     'method': 'manual'}}, 'beijing')


def test_no_source_level_without_a_door_number():
    entry = {**library_entry(C1), 'address_zh': '北京市东城区景山前街'}
    placelib.check_library_entry({**entry, 'address_source': None}, 'beijing')
    with pytest.raises(placelib.Invalid, match='null when address_zh has no door number'):
        placelib.check_library_entry({**entry, 'address_source': 'official'}, 'beijing')


def test_location_provenance_requires_paired_coord_source_and_verified_at(tmp_path):
    valid = library_entry(
        C1,
        location={
            **library_entry(C1)['location'],
            'coord_source': 'repo-amap-verified:B000A8UIN8',
            'verified_at': '2026-12-28',
        },
    )
    assert placelib.load_city(write_city(tmp_path, city_doc(valid)))
    assert placelib.coord_status(valid) == 'verified'
    assert placelib.can_generate_exact_taxi_destination(valid) is True

    for broken_loc in (
        {**library_entry(C1)['location'], 'coord_source': 'osm'},  # missing verified_at
        {**library_entry(C1)['location'], 'verified_at': '2026-12-28'},  # missing coord_source
        {**library_entry(C1)['location'], 'coord_source': '', 'verified_at': '2026-12-28'},
        {**library_entry(C1)['location'], 'coord_source': 'osm', 'verified_at': '2026-02-30'},
    ):
        with pytest.raises(placelib.Invalid):
            placelib.check_library_entry(library_entry(C1, location=broken_loc), 'beijing')


def test_codex_fix_3_d02_curated_coords_backfilled_and_unverified_blocked():
    """D02: all 11 recommended BJ/SH picks & 53 verified places carry provenanced coords; uncertain ones stay unverified."""
    docs = {doc['city']: {p['id']: p for p in doc['places']} for doc in validate.validate()[0]}
    app_places = {
        p['id']: p
        for p in json.loads(generate.LAYOUT.app_path.read_text(encoding='utf-8'))['places']
    }

    recommended_11 = (
        ('beijing', 'pl_bj_beihai'),
        ('beijing', 'pl_bj_qianmen'),
        ('beijing', 'pl_bj_tiantan'),
        ('beijing', 'pl_bj_yiheyuan'),
        ('shanghai', 'pl_sh_dangdai_yishu'),
        ('shanghai', 'pl_sh_long_meishuguan'),
        ('shanghai', 'pl_sh_moganshan_chuangyi'),
        ('shanghai', 'pl_sh_pudong_meishuguan'),
        ('shanghai', 'pl_sh_qibao'),
        ('shanghai', 'pl_sh_tianzifang'),
        ('shanghai', 'pl_sh_waitan'),
    )
    for city, pid in recommended_11:
        entry = docs[city][pid]
        assert entry['location'] is not None, f'recommended place {pid} must have verified coords'
        assert entry['location']['coord_source'], f'{pid} missing coord_source'
        assert entry['location']['verified_at'] == '2026-12-28', f'{pid} missing verified_at'
        assert placelib.coord_status(entry) == 'verified'
        assert placelib.can_generate_exact_taxi_destination(entry) is True
        assert app_places[pid]['lat'] == entry['location']['gcj02']['lat']
        assert app_places[pid]['lng'] == entry['location']['gcj02']['lng']

    # 24/25 original verified Shanghai attractions stay verified; pl_sh_chenshan & Batch-1 new attractions stay
    # explicitly unverified for GCJ-02/taxi (all 4 now carry CC0 Wikidata WGS-84 reference points only,
    # never masquerading as GCJ-02, and stay lat/lng=null in LioPlaces.v1.json).
    sh_attractions = [p for p in docs['shanghai'].values() if p['category'] == 'attraction']
    expected_sh_unverified = [
        'pl_sh_astronomy_museum',
        'pl_sh_chenshan',
        'pl_sh_shanghai_disneyland',
        'pl_sh_top_of_shanghai_tower',
        'pl_sh_yufosi_temple',
    ]
    assert sorted(p['id'] for p in sh_attractions if placelib.coord_status(p) == 'unverified') == expected_sh_unverified
    for pid, expected_qid in (
        ('pl_sh_chenshan', 'Q894641'),
        ('pl_sh_shanghai_disneyland', 'Q865312'),
        ('pl_sh_top_of_shanghai_tower', 'Q18547'),
        ('pl_sh_yufosi_temple', 'Q967601'),
    ):
        entry = docs['shanghai'][pid]
        assert placelib.has_wgs84_reference_coords(entry) is True
        assert entry['location']['wikidata_qid'] == expected_qid
        assert placelib.can_generate_exact_taxi_destination(entry) is False
        assert app_places[pid]['lat'] is None and app_places[pid]['lng'] is None
    assert [p['id'] for p in sh_attractions if p['location'] is None] == ['pl_sh_astronomy_museum']

    # Geometric regression checks for Tianzifang (Taikang Rd 210 / OSM way 293829293) and Qibao (within 60m of repo Amap POIs).
    import math
    def _haversine_m(a, b):
        p1, p2 = math.radians(a['lat']), math.radians(b['lat'])
        dp, dl = math.radians(b['lat'] - a['lat']), math.radians(b['lng'] - a['lng'])
        return 2 * 6371000.0 * math.asin(math.sqrt(math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2))

    tzf = docs['shanghai']['pl_sh_tianzifang']['location']['gcj02']
    assert _haversine_m(tzf, {'lat': 31.207610, 'lng': 121.468334}) < 100.0
    qibao = docs['shanghai']['pl_sh_qibao']['location']['gcj02']
    for neighbor_id in ('pl_sh_exp_qibao_shadow_show', 'pl_sh_exp_haishang_incense_workshop'):
        neighbor = docs['shanghai'][neighbor_id]['location']['gcj02']
        assert _haversine_m(qibao, neighbor) < 60.0

    for city, pid in (
        ('guangzhou', 'pl_gz_patina_zhujiangdong'),
        ('chengdu', 'pl_cd_mixun_chashi'),
        ('chongqing', 'pl_cq_niccolo_kitchen_cq'),
        ('shenzhen', 'pl_sz_mixc_world_sz_shops'),
    ):
        entry = docs[city][pid]
        assert entry['location'] is not None and entry['location']['coord_source'] and entry['location']['verified_at']

    # Uncertain GCJ-02 entries must stay explicitly unverified (never fabricated as GCJ-02) and block exact taxi destinations.
    for city, pid, expected_qid in (
        ('beijing', 'pl_bj_badachu', 'Q798803'),
        ('beijing', 'pl_bj_huanghuacheng', None),
        ('shanghai', 'pl_sh_chenshan', 'Q894641'),
    ):
        entry = docs[city][pid]
        if expected_qid is None:
            assert entry['location'] is None
        else:
            assert placelib.has_wgs84_reference_coords(entry) is True
            assert entry['location']['wikidata_qid'] == expected_qid
        assert placelib.coord_status(entry) == 'unverified'
        assert placelib.can_generate_exact_taxi_destination(entry) is False
        assert app_places[pid]['lat'] is None and app_places[pid]['lng'] is None

    # Non-finite coordinates (NaN / Inf) must never be classified as verified.
    for bad_lat, bad_lng in ((float('nan'), 121.47), (31.23, float('inf')), (float('-inf'), 121.47)):
        bad_entry = {'location': {'gcj02': {'lat': bad_lat, 'lng': bad_lng}}}
        assert placelib.coord_status(bad_entry) == 'unverified'
        assert placelib.can_generate_exact_taxi_destination(bad_entry) is False


def test_wikivoyage_rejected_as_third_party_and_cross_city_furong_excluded():
    assert 'wikivoyage.org' in placelib.THIRD_PARTY_HOSTS
    assert 'wikimedia.org' in placelib.THIRD_PARTY_HOSTS
    with pytest.raises(placelib.Invalid, match='third-party'):
        placelib.url('https://en.wikivoyage.org/wiki/Dali', 'sources[0]', official=True)
    with pytest.raises(placelib.Invalid, match='third-party'):
        placelib.url('https://commons.wikimedia.org/wiki/File:Example.jpg', 'sources[0]', official=True)
    for city in placelib.CITIES:
        raw = (placelib.PLACES_DIR / f'{city}.v1.json').read_text(encoding='utf-8').lower()
        assert 'wikivoyage.org' not in raw, f'wikivoyage leak in {city}.v1.json'
        assert 'wikipedia.org' not in raw, f'wikipedia leak in {city}.v1.json'
        assert 'wikimedia.org' not in raw, f'wikimedia leak in {city}.v1.json'
    zjj = json.loads((placelib.PLACES_DIR / 'zhangjiajie.v1.json').read_text(encoding='utf-8'))
    assert 'pl_zjj_furong_town_link' not in {p['id'] for p in zjj['places']}
    dl = json.loads((placelib.PLACES_DIR / 'dali.v1.json').read_text(encoding='utf-8'))
    assert 'pl_dl_xizhou_ancient_town' not in {p['id'] for p in dl['places']}


def test_batch4_100_cities_server_sync_zero_app_bundle_bloat_and_community_isolation(tmp_path):
    assert len(placelib.CITIES) == 125
    assert len(placelib.APP_BUNDLED_CITIES) == 25
    assert set(placelib.APP_BUNDLED_CITIES) < set(placelib.CITIES)

    # All 100 cities exist canonically and match backend/fact/cj_fact/places_<city>.v1.json byte-for-byte.
    official_ids: set[str] = set()
    batch4_cities = [c for c in placelib.CITIES if c not in placelib.APP_BUNDLED_CITIES]
    for city in placelib.CITIES:
        src = placelib.PLACES_DIR / f'{city}.v1.json'
        srv = generate.LAYOUT.server_dir / f'places_{city}.v1.json'
        assert src.is_file(), f'missing city pack {src}'
        assert srv.is_file(), f'missing server copy {srv}'
        assert src.read_bytes() == srv.read_bytes(), f'server copy drifted for {city}'
        raw_text = src.read_text(encoding='utf-8')
        doc = json.loads(raw_text)
        official_ids.update(p['id'] for p in doc['places'])
        if city in batch4_cities:
            low = raw_text.lower()
            for forbidden in (
                'gov.uk/foreign-travel-advice', 'csair.com', 'thepaper.cn',
                'zhaopin.zju4h.cn', 'zcps.rlsbt.zj.gov.cn', 'secret-retreats.com',
                'chnmus.net/content/redirect?',
            ):
                assert forbidden not in low, f'forbidden url/token {forbidden!r} in {city}.v1.json'
            for entry in doc['places']:
                assert any(u.startswith('https://') for u in entry['sources']), f'{city}/{entry["id"]} missing https source'
                if entry.get('address_source') is None and entry.get('address_en'):
                    import re
                    assert not re.search(r'\bNo\.?\s*[A-Za-z]?\d', entry['address_en'], re.I), (
                        f'unverified door number in address_en: {city}/{entry["id"]}: {entry["address_en"]}'
                    )
    assert len(official_ids) >= 3538
    # P1-1: dujiangyan/yangshuo physical duplicates removed in favor of existing chengdu/guilin records.
    for dup_id in (
        'pl_djy_irrigation_system', 'pl_djy_guanxian_ancient_town',
        'pl_ys_yulong_bamboo_rafting', 'pl_ys_banyan_tree_yangshuo',
        'pl_ys_yangshuo_sugar_house', 'pl_ys_yangshuo_railway',
    ):
        assert dup_id not in official_ids
    # P1-3: Hunan Museum aligned to booking-rules.v1.json (7-day booking window).
    cs_doc = json.loads((placelib.PLACES_DIR / 'changsha.v1.json').read_text(encoding='utf-8'))
    hnm = next(p for p in cs_doc['places'] if p['id'] == 'pl_cs_hunan_museum')
    assert '提前7天' in hnm['ticket']['booking_channel_zh']
    assert 'book 7d ahead' in hnm['intro_short_en']

    # App bundle stays strictly locked to the 25 flagship cities (694 entries, zero Batch-4 bloat).
    app_doc = json.loads(generate.LAYOUT.app_path.read_text(encoding='utf-8'))
    assert len(app_doc['places']) == 694
    assert set(p['city'] for p in app_doc['places']) == set(placelib.APP_BUNDLED_CITIES)

    # Synthetic layout confirms a server-only Batch-4 city (lhasa) syncs to server but stays out of LioPlaces.v1.json.
    lay = layout(tmp_path)
    write_city(tmp_path, city_doc(library_entry(C1)))
    lhasa_entry = library_entry(
        {
            **C1,
            'id': 'pl_ls_demo_spot',
            'city': 'lhasa',
            'name_zh': '布达拉宫广场示例',
            'name_en': 'Potala Square Demo',
            'aliases_zh': [],
            'aliases_en': [],
            'address_zh': '拉萨市城关区北京中路',
            'address_source': None,
            'district_zh': '城关区',
            'nearest_metro': None,
        },
        location=None,
    )
    lhasa_src = write_city(tmp_path, city_doc(lhasa_entry, city='lhasa'))
    outputs = generate.expected(lay)
    assert outputs[generate.server_copy(lay, 'lhasa')] == lhasa_src.read_bytes()
    app_ids = [p['id'] for p in json.loads(outputs[lay.app_path])['places']]
    assert app_ids == ['pl_bj_gugong']

    # Batch-4 community & non-official archive stays strictly isolated from official places.
    archive_path = placelib.PLACES_DIR / 'community' / 'batch4-community-places.v1.json'
    archive = json.loads(archive_path.read_text(encoding='utf-8'))
    assert archive['count'] == len(archive['places']) == 485
    archived_ids = {p['id'] for p in archive['places']}
    assert {'pl_bs_cbs_north_slope', 'pl_hk_tim_ho_wan_sham_shui_po', 'pl_ls_gonggar_airport', 'pl_py_jings_residence'} <= archived_ids
    assert official_ids.isdisjoint(archived_ids)


def test_batch5_codex_115_official_places_46_isolated_and_374_wikidata_cc0_wgs84(tmp_path):
    """Batch 5 (#2740): 115 verified Top-20 places + 374 CC0 Wikidata WGS-84 coords (362 existing + 12 new),
    zero ODbL/OSM leakage, zero GCJ-02 impersonation, and 0-diff LioPlaces.v1.json (694 entries)."""
    docs = {doc['city']: doc for doc in validate.validate()[0]}
    all_places = [p for doc in docs.values() for p in doc['places']]
    assert len(all_places) >= 3538

    gcj_verified = [p for p in all_places if placelib.coord_status(p) == 'verified']
    wgs84_refs = [p for p in all_places if placelib.has_wgs84_reference_coords(p)]
    null_locs = [p for p in all_places if p['location'] is None]
    assert len(gcj_verified) == 636
    assert len(wgs84_refs) >= 677
    assert len(null_locs) <= 2225
    assert len(gcj_verified) + len(wgs84_refs) + len(null_locs) == len(all_places)

    # Every WGS-84 coordinate must be pure CC0 Wikidata, never ODbL/OSM, and never enable GCJ-02 taxi routing.
    for p in wgs84_refs:
        loc = p['location']
        assert 'gcj02' not in loc
        assert loc['method'] == 'wikidata-cc0'
        assert loc['coord_source'] == 'wikidata_cc0'
        assert loc['license'] == 'CC0-1.0'
        assert placelib.coord_status(p) == 'unverified'
        assert placelib.can_generate_exact_taxi_destination(p) is False

    # Batch-5 official places (115 entries) all have >=1 https official source, valid door-number parity, no ODbL.
    batch5 = [p for p in all_places if p['review']['reviewer'] == 'kb-ingest-codex-batch5']
    assert len(batch5) == 115
    assert sum(1 for p in batch5 if placelib.has_wgs84_reference_coords(p)) >= 25
    assert len({p['city'] for p in batch5}) == 20
    import re
    for p in batch5:
        assert any(u.startswith('https://') for u in p['sources']), f'{p["id"]} missing https source'
        assert all('rmt.gxrb.com.cn' not in u for u in p['sources'])
        if p['address_source'] is None and p['address_en']:
            assert not re.search(r'\bNo\.?\s*[A-Za-z]?\d', p['address_en'], re.I), p['id']

    # App bundle stays strictly 694 entries and excludes all APP_EXCLUDED_IDS; WGS-84-only places keep lat/lng=null.
    app_doc = json.loads(generate.LAYOUT.app_path.read_text(encoding='utf-8'))
    assert len(app_doc['places']) == 694
    app_by_id = {p['id']: p for p in app_doc['places']}
    assert generate.APP_EXCLUDED_IDS.isdisjoint(app_by_id)
    for p in wgs84_refs:
        if p['id'] in app_by_id:
            assert app_by_id[p['id']]['lat'] is None and app_by_id[p['id']]['lng'] is None

    # Batch-5 community/non-library archive isolates all 46 non-qualifying entries cleanly.
    b5_archive = json.loads((placelib.PLACES_DIR / 'community' / 'batch5-codex-community-places.v1.json').read_text(encoding='utf-8'))
    assert b5_archive['count'] == len(b5_archive['places']) == 46
    b5_archived_ids = {p['id'] for p in b5_archive['places']}
    assert b5_archived_ids.isdisjoint({p['id'] for p in all_places})
    assert {'pl_gl_guilin_grand', 'pl_gl_guilin_arts', 'pl_gl_guilin_lake', 'pl_hrb_harbin_opera'} <= b5_archived_ids

    # placelib.location strictly rejects ODbL/OSM, mixed gcj02+wgs84, bad QID, and out-of-box WGS-84 points.
    valid_wgs84 = {
        'wgs84': {'lat': 39.88057, 'lng': 116.39164},
        'method': 'wikidata-cc0',
        'coord_source': 'wikidata_cc0',
        'license': 'CC0-1.0',
        'wikidata_qid': 'Q30942677',
        'geocoded_on': '2026-12-29',
        'verified_at': '2026-12-29',
    }
    assert placelib.load_city(write_city(tmp_path, city_doc(library_entry(C1, location=valid_wgs84))))
    for bad_wgs84 in (
        {**valid_wgs84, 'license': 'ODbL-1.0'},
        {**valid_wgs84, 'coord_source': 'osm'},
        {**valid_wgs84, 'method': 'osm-node'},
        {**valid_wgs84, 'wikidata_qid': 'node/12345'},
        {**valid_wgs84, 'gcj02': {'lat': 39.88057, 'lng': 116.39164}},
        {**valid_wgs84, 'wgs84': {'lat': 31.23, 'lng': 121.47}},  # Shanghai point inside Beijing box
        {**valid_wgs84, 'wgs84': {'lat': 39.8805712, 'lng': 116.39164}},  # >6 decimals
    ):
        with pytest.raises(placelib.Invalid):
            placelib.check_library_entry(library_entry(C1, location=bad_wgs84), 'beijing')

    # P2-5: has_wgs84_reference_coords requires method=wikidata-cc0, valid QID, and absence of gcj02.
    assert placelib.has_wgs84_reference_coords({'location': valid_wgs84}) is True
    for bogus in (
        {**valid_wgs84, 'method': 'manual'},
        {**valid_wgs84, 'wikidata_qid': 'invalid'},
        {**valid_wgs84, 'gcj02': {'lat': 39.88057, 'lng': 116.39164}},
    ):
        assert placelib.has_wgs84_reference_coords({'location': bogus}) is False

    # P2-5: GCJ-02 manual branch blocks ODbL/OSM/Nominatim/Overpass provenance on new records (> 2026-12-28).
    manual_base = {
        'gcj02': {'lat': 39.916345, 'lng': 116.397155},
        'amap_id': None,
        'amap_name': None,
        'method': 'manual',
        'geocoded_on': '2026-12-30',
        'verified_at': '2026-12-30',
    }
    for bad_src in ('osm:node/12345', 'odbl-import', 'openstreetmap-node', 'nominatim-geocode', 'overpass-query'):
        with pytest.raises(placelib.Invalid):
            placelib.check_library_entry(library_entry(C1, location={**manual_base, 'coord_source': bad_src}), 'beijing')

    # P1-2, P1-3, P2-4, P2-7 regressions.
    by_id = {p['id']: p for p in all_places}
    assert all('ddtab=' not in u for u in by_id['pl_sy_sanya_htdf']['sources'])
    assert '三亜' not in (by_id['pl_sy_sanya_htdf']['notes'] or '')
    assert by_id['pl_sy_sanya_htdf']['district_zh'] == '吉阳区'
    assert by_id['pl_sy_sanya_summer']['district_zh'] == '吉阳区'
    assert by_id['pl_sh_shanghai_city_theatre']['address_source'] is None
    assert by_id['pl_sh_shanghai_city_theatre']['address_zh'] == '闵行区莘庄地铁站南广场都市路'
    assert '4889' not in (by_id['pl_sh_shanghai_city_theatre']['address_en'] or '')
    assert by_id['pl_zjj_zhangjiajie_brocade']['district_zh'] == '武陵源区'
    assert by_id['pl_zjj_zhangjiajie_meini']['district_zh'] == '武陵源区'
    assert by_id['pl_zjj_zhangjiajie_royaldye']['district_zh'] == '武陵源区'
    assert by_id['pl_zjj_zhangjiajie_lvdian']['district_zh'] == '永定区'
    assert 'signage. Follow' not in by_id['pl_zjj_zhangjiajie_dyg']['intro_long_en']
    assert '公告原文' in (by_id['pl_sy_sanya_guomian']['notes'] or '')

    # Synthetic APP_EXCLUDED_IDS entry syncs to server copy but stays out of LioPlaces.v1.json.
    lay = layout(tmp_path)
    excluded_shop = library_entry(
        {
            **C1,
            'id': 'pl_bj_beijing_beijing_gifts_fun',
            'category': 'shopping',
            'subcategory': 'gift_shop',
            'name_zh': '北京礼物示例店',
            'name_en': 'Beijing Gifts Demo',
            'aliases_zh': [],
            'aliases_en': [],
        },
        location=valid_wgs84,
    )
    src = write_city(tmp_path, city_doc(library_entry(C1), excluded_shop))
    outputs = generate.expected(lay)
    assert outputs[generate.server_copy(lay, 'beijing')] == src.read_bytes()
    assert [p['id'] for p in json.loads(outputs[lay.app_path])['places']] == ['pl_bj_gugong']


def test_batch6_wave2_176_official_places_4_isolated_and_218_wikidata_cc0_wgs84():
    """Batch 6 / Wave-2 (#2740): 176 verified 20-city places + 218 new CC0 Wikidata WGS-84 coords (592 total;
    3 drifted points reverted on R1 review), 4 strictly isolated non-qualifying entries, unique global QIDs,
    zero ODbL/OSM/airline-guide/redirect leakage, zero internal jargon in notes, and 0-diff LioPlaces.v1.json (694)."""
    docs = {doc['city']: doc for doc in validate.validate()[0]}
    all_places = [p for doc in docs.values() for p in doc['places']]
    by_id = {p['id']: p for p in all_places}
    assert len(all_places) >= 3538

    # CC0 Wikidata WGS-84 reference points (677 baseline + Wave A Top-30 CC0 backfill).
    wgs84_refs = [p for p in all_places if placelib.has_wgs84_reference_coords(p)]
    assert len(wgs84_refs) >= 677
    qids = [p['location']['wikidata_qid'] for p in wgs84_refs]
    assert len(set(qids)) >= 677

    wave2_coords = [p for p in wgs84_refs if p['location']['verified_at'] == '2026-12-30']
    assert len(wave2_coords) == 218
    for p in wave2_coords:
        loc = p['location']
        assert 'gcj02' not in loc
        assert loc['method'] == 'wikidata-cc0'
        assert loc['coord_source'] == 'wikidata_cc0'
        assert loc['license'] == 'CC0-1.0'
        assert placelib.coord_status(p) == 'unverified'
        assert placelib.can_generate_exact_taxi_destination(p) is False

    # R1 P1-1 (+ P2-2): drifted Wikidata coordinates reverted to null.
    for reverted_id in ('pl_tp_grape_valley', 'pl_wz_nanxi_river', 'pl_wx_wuxi_museum'):
        assert by_id[reverted_id]['location'] is None

    # R1 P1-2: orphan facts removed after secondary URL pruning.
    meilan = by_id['pl_hak_haikou_meilan_airport_dutyfree_luggage']
    assert '一层2号门' not in meilan['address_zh'] and '一层2号门' not in meilan['intro_long_zh']
    assert '60号登机口' in meilan['intro_long_zh'] and '32号登机门' in meilan['intro_long_zh']
    dl_park = by_id['pl_dlc_dalian_discoveryland']
    assert dl_park['nearest_metro'] is None
    assert '六大' not in dl_park['intro_long_zh'] and '快轨3号线' not in dl_park['intro_long_zh']
    xinhai = by_id['pl_hak_haikou_xinhai_port_passenger_center']
    assert '不早于开航前2小时' not in xinhai['intro_long_zh'] and '行李寄存' not in xinhai['intro_long_zh']

    # R1 P1-3: Yangzhou 486 ICH cluster is in Guangling District (广陵区).
    assert by_id['pl_yz_yangzhou_ich_treasure_hall']['district_zh'] == '广陵区'

    # R1 P2-2: non-hospital directory/news URLs kept in sources only, never official_url.
    for hosp_id in (
        'pl_ls_lhasa_peoples_hospital',
        'pl_dlc_dalian_dmu_first_hospital',
        'pl_khg_kashgar_first_peoples_hospital',
        'pl_zuh_zhuhai_peoples_hospital',
    ):
        assert by_id[hosp_id]['official_url'] is None

    # Batch-6 Wave-2 official places: 176 entries across 20 cities (61 shopping, 57 experience, 58 service).
    batch6 = [p for p in all_places if p['review']['reviewer'] == 'kb-ingest-wave2-batch6']
    assert len(batch6) == 176
    assert len({p['city'] for p in batch6}) == 20
    assert sum(1 for p in batch6 if p['category'] == 'shopping') == 61
    assert sum(1 for p in batch6 if p['category'] == 'experience') == 57
    assert sum(1 for p in batch6 if p['category'] == 'service') == 58
    import re
    internal_notes_re = re.compile(r'(codex|continuation-07|pl_[a-z]|official_url|price_cny|留\s*null|已入库)', re.I)
    assert sum(1 for p in batch6 if placelib.has_wgs84_reference_coords(p)) >= 34
    for p in batch6:
        assert p['district_zh'], f'{p["id"]} missing district_zh'
        assert p['location'] is None or (
            placelib.has_wgs84_reference_coords(p) and p['location']['verified_at'] >= '2026-12-31'
        )
        assert not internal_notes_re.search(p['notes'] or ''), f'internal jargon in notes on {p["id"]}: {p["notes"]}'
        assert any(u.startswith('https://') for u in p['sources']), f'{p["id"]} missing https source'
        all_urls = [u for u in [*p['sources'], p['official_url'], p['hours_source']] if u]
        for u in all_urls:
            low_u = u.lower()
            for bad in ('csair.com', 'gtb/index.jsp', 'ddtab=', '&type=', 'icon=4', 'm.hinews.cn', '_surl'):
                assert bad not in low_u, f'forbidden URL token {bad!r} in {p["id"]}: {u}'
        if p['address_source'] is None and p['address_en']:
            assert not re.search(r'\bNo\.?\s*[A-Za-z]?\d', p['address_en'], re.I), p['id']

    # All Wave-2 (12) + Batch-5 (34) + Wave-3 Codex R7 (72) + Batch-8 (53) flagship-city additions are locked in
    # APP_EXCLUDED_IDS so LioPlaces.v1.json stays frozen at 694 entries (0-diff).
    assert len(generate.APP_EXCLUDED_IDS) >= 271
    app_doc = json.loads(generate.LAYOUT.app_path.read_text(encoding='utf-8'))
    assert len(app_doc['places']) == 694
    assert generate.APP_EXCLUDED_IDS.isdisjoint({p['id'] for p in app_doc['places']})

    # Batch-6 community/non-library archive isolates all 4 non-qualifying entries cleanly.
    b6_archive = json.loads((placelib.PLACES_DIR / 'community' / 'batch6-wave2-community-places.v1.json').read_text(encoding='utf-8'))
    assert b6_archive['count'] == len(b6_archive['places']) == 4
    b6_archived_ids = {p['id'] for p in b6_archive['places']}
    assert b6_archived_ids == {
        'pl_ys_yangshuo_guilin_romance_park',
        'pl_tj_tianjin_grand_theatre',
        'pl_khg_kashgar_laining_airport_services',
        'pl_yz_yangzhou_airport_service',
    }
    assert b6_archived_ids.isdisjoint({p['id'] for p in all_places})


def test_batch7_wave3_605_official_places_zero_odbl_zero_app_bloat_and_yantai_dedup():
    """Batch 7 / Wave-3 (#2740): 406 Codex R7 places (64 cities) + 199 KB39 25-city places (1 Yantai duplicate
    isolated), growing server library 1,920 -> 2,525 with 0 fabricated coordinates and 0-diff LioPlaces.v1.json (694)."""
    docs = {doc['city']: doc for doc in validate.validate()[0]}
    all_places = [p for doc in docs.values() for p in doc['places']]
    assert len(all_places) >= 3538

    r7_places = [p for p in all_places if p['review']['reviewer'] == 'kb-ingest-codex-r7-batch7']
    w3_places = [p for p in all_places if p['review']['reviewer'] == 'kb-ingest-wave3-batch7']
    assert len(r7_places) == 406
    assert len({p['city'] for p in r7_places}) == 64
    assert len(w3_places) == 199
    assert len({p['city'] for p in w3_places}) == 25

    import re
    internal_notes_re = re.compile(r'(codex|continuation-07|pl_[a-z]|official_url|price_cny|留\s*null|已入库|引证|主库)', re.I)
    for p in (*r7_places, *w3_places):
        assert p['location'] is None or placelib.has_wgs84_reference_coords(p), (
            f'{p["id"]}: Wave-3 batch must stay null or use verified pure CC0 Wikidata wgs84'
        )
        assert any(u.startswith('https://') for u in p['sources']), f'{p["id"]}: missing https source'
        assert not internal_notes_re.search(p['notes'] or ''), f'internal jargon in notes on {p["id"]}: {p["notes"]}'
        all_urls = [u for u in [*p['sources'], p['official_url'], p['hours_source']] if u]
        for u in all_urls:
            low_u = u.lower()
            for bad in ('http://', 'gtb/index.jsp', 'ddtab=', '&type='):
                assert bad not in low_u, f'forbidden URL token {bad!r} in {p["id"]}: {u}'
        if p['address_source'] is None and p['address_en']:
            assert not re.search(r'\bNo\.?\s*[A-Za-z]?\d', p['address_en'], re.I), p['id']

    # Batch-7 archive cleanly isolates the 1 Yantai Tourist Distribution Center entry superseded by Codex R7 split branches.
    b7_archive = json.loads((placelib.PLACES_DIR / 'community' / 'batch7-wave3-community-places.v1.json').read_text(encoding='utf-8'))
    assert b7_archive['count'] == len(b7_archive['places']) == 1
    assert b7_archive['places'][0]['draft_id'] == 'pl_w3_yantai_tourist_distribution_center'
    by_id = {p['id']: p for p in all_places}
    assert 'pl_yt_yantai_w25t_main_coach_center' in by_id
    assert 'pl_yt_yantai_w25t_north_tour_coach' in by_id
    assert 'pl_yt_yantai_tourist_distribution_center' not in by_id


def test_batch8_stock_125_cities_3438_places_677_cc0_and_1920_i18n():
    """Batch 8 (#2740): 125 cities, 3,438 official places (+355 Codex R17, +142 W4A, +135 W4B, +281 25 new cities),
    +85 Wikidata CC0 Wave-3 coords (677 total), 22 R14 revisions, 97 isolated entries, 18 server 6-lang i18n sidecars
    (1,226 non-App places -> 1,920 x 8 langs), and strictly 0-diff frozen LioPlaces.v1.json (694 entries)."""
    import hashlib
    import re
    import generate_i18n

    docs = {doc['city']: doc for doc in validate.validate()[0]}
    assert len(docs) == 125
    all_places = [p for doc in docs.values() for p in doc['places']]
    by_id = {p['id']: p for p in all_places}
    assert len(all_places) >= 3538

    r17 = [p for p in all_places if p['review']['reviewer'] == 'kb-ingest-codex-r17-batch8']
    w4a = [p for p in all_places if p['review']['reviewer'] == 'kb-ingest-wave4a-batch8']
    w4b = [p for p in all_places if p['review']['reviewer'] == 'kb-ingest-wave4b-batch8']
    new125 = [p for p in all_places if p['review']['reviewer'] == 'kb-ingest-new125-batch8']
    assert (len(r17), len(w4a), len(w4b), len(new125)) == (355, 142, 135, 281)
    assert len({p['city'] for p in new125}) == 25

    # Wave-3 CC0 Wikidata coordinates (+85 on 2026-12-31) + Wave A Top-30 CC0 backfill.
    wgs84_refs = [p for p in all_places if placelib.has_wgs84_reference_coords(p)]
    wave3_coords = [p for p in wgs84_refs if p['location']['verified_at'] == '2026-12-31']
    assert len(wgs84_refs) >= 677
    assert len(wave3_coords) == 85
    assert len({p['location']['wikidata_qid'] for p in wgs84_refs}) >= 677

    # Zero internal jargon, zero http://, zero forbidden URLs across all 913 Batch-8 entries.
    jargon_re = re.compile(
        r'(codex|anthropic|claude|pl_[a-z0-9_]+|price_cny|留\s*null|置\s*null|已入库|主库|本卡|置信度|待复核|须复核|需复核|非诊疗红线|医疗红线|纯非临床)',
        re.I,
    )
    for p in (*r17, *w4a, *w4b, *new125):
        assert p['location'] is None or placelib.has_wgs84_reference_coords(p), (
            f'{p["id"]}: Batch-8 new places must stay null or use verified pure CC0 Wikidata wgs84'
        )
        assert any(u.startswith('https://') for u in p['sources']), f'{p["id"]}: missing https source'
        for k in ('name_zh', 'name_en', 'intro_short_zh', 'intro_short_en', 'intro_long_zh', 'intro_long_en', 'notes'):
            assert not jargon_re.search(p.get(k) or ''), f'jargon in {p["id"]}.{k}: {p.get(k)}'
        for u in [*(p.get('sources') or []), p.get('official_url'), p.get('hours_source')]:
            if u:
                lu = u.lower()
                assert lu.startswith('https://'), f'non-https URL in {p["id"]}: {u}'
                for bad in ('csair.com', 'thepaper.cn', 'gtb/index.jsp', 'ddtab=', 'wikipedia.org', 'wikivoyage.org'):
                    assert bad not in lu, f'forbidden URL {bad!r} in {p["id"]}: {u}'

    # Spot-check R14 revisions & clean URL hygiene.
    assert 'https://www.summerpalace.net.cn/visit.html' in by_id['pl_bj_yiheyuan']['sources']
    assert all('summerpalace-china.com' not in u for u in by_id['pl_bj_yiheyuan']['sources'])
    assert by_id['pl_khg_kashgar_museum']['address_source'] == 'official'
    assert '28号' in by_id['pl_khg_kashgar_museum']['address_zh']
    assert '须复核' not in (by_id['pl_khg_kashgar_museum']['notes'] or '')

    # Isolated Batch-8 archive (97 entries) strictly disjoint from official catalog.
    b8_archive = json.loads((placelib.PLACES_DIR / 'community' / 'batch8-125cities-community-places.v1.json').read_text(encoding='utf-8'))
    assert b8_archive['count'] == len(b8_archive['places']) == 97
    assert {p['id'] for p in b8_archive['places']}.isdisjoint(by_id)

    # Frozen App bundle SHA-256 strictly unchanged (694 entries, 0-diff).
    app_bytes = generate.LAYOUT.app_path.read_bytes()
    assert hashlib.sha256(app_bytes).hexdigest() == '3ef6e2addf8137eef250163560a438dad11359260bf34cf511793291a6552e7d'
    app_ids = {p['id'] for p in json.loads(app_bytes.decode('utf-8'))['places']}
    assert len(app_ids) == 694

    # 18 server-side 6-lang i18n sidecars: 400 + 450 + 376 = 1,226 unique non-App IDs -> 1,920 x 8 langs.
    server_i18n_ids: set[str] = set()
    for batch_num, expected_count in ((1, 400), (2, 450), (3, 376)):
        batch_ids = None
        for lang in ('fr', 'ja', 'ru', 'es', 'ko', 'de'):
            fp = placelib.PLACES_DIR / 'i18n' / f'places-server-batch{batch_num}.{lang}.v1.json'
            assert fp.is_file(), f'missing server i18n sidecar {fp.name}'
            doc = generate_i18n.validate_sidecar_bytes(fp.read_bytes(), set(by_id), expected_lang=lang, allow_partial=True)
            eids = set(doc['entries'])
            assert len(eids) == expected_count
            assert eids.isdisjoint(app_ids)
            batch_ids = eids if batch_ids is None else batch_ids
            assert eids == batch_ids
        assert server_i18n_ids.isdisjoint(batch_ids)
        server_i18n_ids |= batch_ids
    assert len(server_i18n_ids) == 1226
    assert len(server_i18n_ids | app_ids) == 1920


def test_wavec1_i18n_genuine_translations_and_schema():
    """Wave C-1 (#2972): places-server-wavec1.{de,es,fr,ja,ko,ru}.v1.json must match
    g2c-places-i18n.1 schema and contain genuine target-language translations (zero raw Chinese
    leakage in non-ja fields, zero verbatim English intro_short stitching)."""
    import re
    docs = [placelib.load_city(p) for p in placelib.city_files(placelib.PLACES_DIR)]
    wavec1 = {p['id']: p for doc in docs for p in doc['places'] if '_wavec1_' in p['id']}
    assert len(wavec1) == 50

    cjk_re = re.compile(r'[\u4e00-\u9fff]')
    for lang in ('de', 'es', 'fr', 'ja', 'ko', 'ru'):
        fp = placelib.PLACES_DIR / 'i18n' / f'places-server-wavec1.{lang}.v1.json'
        assert fp.is_file(), f'missing {fp.name}'
        doc = json.loads(fp.read_text(encoding='utf-8'))
        assert doc['schema'] == 'g2c-places-i18n.1'
        assert doc['base_version'] == 'g2c-places-app.1'
        assert doc['lang'] == lang
        entries = doc['entries']
        assert set(entries.keys()) == set(wavec1.keys())
        for pid, entry in entries.items():
            src = wavec1[pid]
            intro = entry['intro_short']
            assert 'The city guide lists' not in intro
            assert src['intro_short_en'].rstrip('.') not in intro, f'{lang}/{pid}: English intro pasted verbatim'
            if lang != 'ja':
                assert not cjk_re.search(entry['name']), f'{lang}/{pid}: CJK leaked in name'
                assert not cjk_re.search(intro), f'{lang}/{pid}: CJK leaked in intro_short'
                for alias in entry['aliases']:
                    assert not cjk_re.search(alias), f'{lang}/{pid}: CJK leaked in alias {alias!r}'




