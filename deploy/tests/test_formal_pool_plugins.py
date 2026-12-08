"""#2565 (coordinator 12-08; JT 12-08, reminders 137): formal sign-in pool accounts in the plug-ins.

A plug-in roster may name G2C@01-99 and formal pool subjects (CJ_SIGNIN_POOL_SUBJECTS_JSON); every older check is as
strict as before. Formal accounts share the cohort's counts and cash: no allowance of their own, no extra daily cap.
The shared allowances are ten times the first ones (tool cash ¥2,000, translation ¥1,000, model ¥10,000 unchanged),
each overridable in CJ_M4_LIMITS_JSON, and an unsettled Gaode call holds its list price, not ¥1."""
from datetime import datetime
from hashlib import sha256
import json
from types import SimpleNamespace
from uuid import uuid4

import pytest

from cj_api.local_app import ISSUER, scope_for
from cj_api.plugin_tools import PluginCalls, SHANGHAI
from cj_strict_json import compact
from cj_usage import (
    authorization_budget, hotel_budget, metro_nearby_budget, nearby_budget, roadbook_budget, transit_budget,
    translation_budget)
from cj_usage.authorization_budget import (
    AMAP_PRICE, CNY_SCALE, LIMITS, M4_LIMITS_ENV, AuthorizationBudget, authorization_usage, m4_limit_overrides,
    model_call_limit, model_ceiling, tool_ceiling, unit_hold)
from cj_usage.metered_exit import BudgetUnknown
from deploy.hk import configuration, plugin_roster
from deploy.hk.demo_login import invitation_subject

COHORT = plugin_roster.generate_plugin_subjects()
POOL = ['m4-synthetic-demo-formal000001', 'm4-synthetic-demo-formal000002']
INVITED, FORMAL, OTHER_FORMAL = COHORT[0], POOL[0], POOL[1]


@pytest.fixture
def ledger(tmp_path, monkeypatch):
    # A Mac-producer journal inside the original M4 period, as the other budget tests use.
    monkeypatch.delenv(M4_LIMITS_ENV, raising=False)
    return AuthorizationBudget(tmp_path / 'shared', clock=lambda: datetime(2026, 11, 23, 19, tzinfo=SHANGHAI))


# Each Gaode service counted separately in the journal: (module, lifetime constant, env name, budget, one call).
def _nearby(ledger):
    budget = nearby_budget.NearbyBudget(ledger)
    return lambda subject: budget.begin(scope_for(ISSUER, subject), uuid4(), 'search')


def _hotel(ledger):
    budget = hotel_budget.HotelBudget(ledger)
    return lambda subject: budget.begin(scope_for(ISSUER, subject), uuid4(), 'geocode')


def _transit(ledger):
    budget = transit_budget.TransitBudget(ledger)
    return lambda subject: budget.begin(scope_for(ISSUER, subject), uuid4(), 'transit')


def _metro(ledger):
    budget = metro_nearby_budget.MetroNearbyBudget(ledger)
    return lambda subject: budget.begin(scope_for(ISSUER, subject), uuid4(), 'search')


def _roadbook(ledger):
    budget = roadbook_budget.RoadbookPlaceBudget(ledger)
    return lambda subject: budget.begin(scope_for(ISSUER, subject), uuid4(), 0, 'text')


SERVICES = [(nearby_budget, 'M4_OPERATION_LIMIT', 'nearby', 30_000, _nearby, nearby_budget.NearbyLimit),
            (hotel_budget, 'M4_OPERATION_LIMIT', 'hotel', 30_000, _hotel, hotel_budget.HotelLimit),
            (transit_budget, 'M4_OPERATION_LIMIT', 'transit', 15_000, _transit, transit_budget.TransitLimit),
            (metro_nearby_budget, 'M4_OPERATION_LIMIT', 'metro_nearby', 20_000, _metro,
             metro_nearby_budget.MetroNearbyLimit),
            (roadbook_budget, 'M4_AMAP_LIMIT', 'roadbook_amap', 20_000, _roadbook, roadbook_budget.RoadbookLimit)]
IDS = ['nearby', 'hotel', 'transit', 'metro', 'roadbook']


# --- shared counts --------------------------------------------------------------------------------------------------

@pytest.mark.parametrize('module,constant,name,default,make,limit', SERVICES, ids=IDS)
def test_formal_and_invited_accounts_draw_on_one_lifetime_count(ledger, monkeypatch, module, constant, name, default,
                                                                make, limit):
    monkeypatch.setattr(module, constant, 3)
    call = make(ledger)
    call(FORMAL)
    call(INVITED)
    call(OTHER_FORMAL)
    for subject in (INVITED, FORMAL):  # one count for everybody: used up for both
        with pytest.raises(limit):
            call(subject)


@pytest.mark.parametrize('module,constant,name,default,make,limit', SERVICES, ids=IDS)
def test_lifetime_counts_are_ten_times_the_first_and_env_overrides_them(ledger, monkeypatch, module, constant, name,
                                                                        default, make, limit):
    assert getattr(module, constant) == default
    monkeypatch.setenv(M4_LIMITS_ENV, json.dumps({name: 1}))
    call = make(ledger)
    call(INVITED)
    with pytest.raises(limit):
        call(FORMAL)
    monkeypatch.setenv(M4_LIMITS_ENV, json.dumps({name: 2}))  # read on every check, no restart of the budget
    call(FORMAL)


@pytest.mark.parametrize('module,constant,name,default,make,limit', SERVICES, ids=IDS)
def test_a_malformed_limits_env_stops_the_service_before_any_call(ledger, monkeypatch, module, constant, name,
                                                                  default, make, limit):
    monkeypatch.setenv(M4_LIMITS_ENV, json.dumps({name: -1}))
    with pytest.raises(BudgetUnknown):
        make(ledger)(INVITED)
    with ledger.connect() as db:
        assert db.execute('SELECT count(*) FROM attempt').fetchone() == (0,)


def test_money_defaults_follow_jt_and_the_model_count_is_ten_times_the_first(monkeypatch):
    monkeypatch.delenv(M4_LIMITS_ENV, raising=False)
    assert tool_ceiling() == 2000 * CNY_SCALE  # 工具两千
    assert translation_budget.translation_sublimit() == translation_budget.SUBLIMIT == 1000 * CNY_SCALE  # 翻译一千
    assert model_ceiling() == 10000 * CNY_SCALE  # 模型不变
    assert LIMITS['model'] == (99_870, 1) and model_call_limit() == 99_870
    monkeypatch.setenv(M4_LIMITS_ENV, '{"tool_cny": 600, "translation_cny": 400, "model_cny": 9000, "model_calls": 5}')
    assert (tool_ceiling(), translation_budget.translation_sublimit(), model_ceiling(), model_call_limit()) == (
        600 * CNY_SCALE, 400 * CNY_SCALE, 9000 * CNY_SCALE, 5)


@pytest.mark.parametrize('kind,default', (('place', 12_000), ('route', 6_000), ('weather', 2_000)))
def test_lios_own_gaode_counts_are_ten_times_the_first_and_env_overrides_them(ledger, monkeypatch, kind, default):
    # Coordinator 12-08: lifetime counts of the HK journal (every row of the kind but the separately counted services).
    assert LIMITS[kind] == (default, 1) and authorization_budget.call_limit(kind) == default
    monkeypatch.setenv(M4_LIMITS_ENV, json.dumps({'lio_' + kind: 1}))
    ledger.begin(f'lio-{kind}-1', kind, b'{}')
    with pytest.raises(BudgetUnknown, match='M4 call allowance exhausted'):
        ledger.begin(f'lio-{kind}-2', kind, b'{}')
    monkeypatch.setenv(M4_LIMITS_ENV, json.dumps({'lio_' + kind: 2}))
    ledger.begin(f'lio-{kind}-2', kind, b'{}')
    assert authorization_budget.call_limit('fact') == 240  # public fact pages: unchanged, not configurable


def test_the_limits_env_takes_only_known_names_with_ints_in_bounds():
    assert m4_limit_overrides('{}') == {}
    assert m4_limit_overrides('{"transit": 0, "tool_cny": 10000}') == dict(transit=0, tool_cny=10000)
    for wrong in ('', '[]', '{', '{"bus": 1}', '{"lio_fact": 1}', '{"transit": -1}', '{"transit": true}', '{"transit": 1.0}',
                  '{"transit": "5"}', '{"transit": 1000001}', '{"tool_cny": 10001}', '{"model_cny": 10001}',
                  '{"translation_cny": 10001}', '{"transit": 1, "transit": 2}', '[' * 32_000 + ']' * 32_000):
        with pytest.raises(BudgetUnknown, match='M4 limits configuration invalid'):
            m4_limit_overrides(wrong)


def test_a_malformed_limits_env_refuses_to_start(monkeypatch, tmp_path):
    monkeypatch.setattr(configuration, 'authorization', lambda: None)
    monkeypatch.setenv(M4_LIMITS_ENV, '{"nearby": "lots"}')
    with pytest.raises(ValueError, match='explicit_m4_limits_required'):
        configuration.Runtime.load(tmp_path / 'runtime')
    assert not (tmp_path / 'runtime').exists()


def test_the_tool_cash_override_applies_to_the_separate_services(ledger, monkeypatch):
    monkeypatch.setenv(M4_LIMITS_ENV, '{"tool_cny": 0}')
    with pytest.raises(nearby_budget.NearbyLimit, match='cash'):
        _nearby(ledger)(INVITED)
    monkeypatch.setenv(M4_LIMITS_ENV, '{"tool_cny": 1}')
    _nearby(ledger)(INVITED)


# --- unsettled Gaode calls hold their price ------------------------------------------------------------------------

def test_an_unsettled_gaode_call_holds_its_list_price_not_one_yuan(ledger):
    assert unit_hold('place') == unit_hold('route') == unit_hold('weather') == AMAP_PRICE == 30_000
    assert unit_hold('model') == CNY_SCALE and unit_hold('fact') == 0
    for subject in (INVITED, FORMAL, OTHER_FORMAL):
        _nearby(ledger)(subject)  # begun, never finished
    _transit(ledger)(INVITED)
    with ledger.connect() as db:
        counts, estimates, holds = authorization_usage(db)
    assert (counts['place'], holds['place']) == (3, 3 * AMAP_PRICE)
    assert (counts['route'], holds['route']) == (1, AMAP_PRICE)


def test_hundreds_of_unsettled_gaode_calls_no_longer_close_the_tool_cash(ledger, monkeypatch):
    # The old ¥1 hold closed every Gaode plug-in after about 500 unsettled calls; at the list price ¥1 holds 333.
    monkeypatch.setattr(authorization_budget, 'TOOL_TOTAL_CNY', 1)
    for index in range(333):
        ledger.begin(f'unsettled-{index}', 'place', b'{}')
    with pytest.raises(BudgetUnknown, match='M4 tool authorization ceiling'):
        ledger.begin('unsettled-333', 'place', b'{}')


# --- rosters --------------------------------------------------------------------------------------------------------

def test_the_pool_roster_takes_only_distinct_pool_subjects_outside_the_invitation_codes():
    assert plugin_roster.pool_subjects(None) == frozenset()
    assert plugin_roster.pool_subjects('[]') == frozenset()
    assert plugin_roster.pool_subjects(json.dumps(POOL)) == frozenset(POOL)
    for wrong in ('{', '{"a":1}', json.dumps(POOL + POOL[:1]), json.dumps([INVITED]),
                  json.dumps([invitation_subject('CJ_Tester@01')]), json.dumps(['m4-synthetic-demo-UPPER0000000']),
                  json.dumps(['m4-synthetic-660-0123456789ab-zh']), json.dumps([7]),
                  json.dumps(['m4-synthetic-demo-%012d' % i for i in range(257)]), '[' * 32_000 + ']' * 32_000):
        with pytest.raises(ValueError, match='formal_pool_roster_required'):
            plugin_roster.pool_subjects(wrong)


def test_taxi_takes_the_whole_cohort_plus_pool_subjects_and_nothing_else():
    pool = frozenset(POOL)
    assert plugin_roster.configured_plugin_subjects(json.dumps(COHORT + POOL[:1]), pool) == frozenset(COHORT + POOL[:1])
    assert plugin_roster.configured_plugin_subjects(json.dumps(COHORT), pool) == frozenset(COHORT)
    for wrong in (COHORT[1:] + POOL, COHORT + POOL + POOL[:1], COHORT + ['m4-synthetic-demo-formal000003'],
                  COHORT + [invitation_subject('CJ_Tester@01')]):
        with pytest.raises(ValueError, match='exact_internal_plugin_roster_required'):
            plugin_roster.configured_plugin_subjects(json.dumps(wrong), pool)
    with pytest.raises(ValueError):  # without the pool, a pool subject is refused exactly as before
        plugin_roster.configured_plugin_subjects(json.dumps(COHORT + POOL))


def test_translation_takes_pool_subjects_beside_the_two_named_accounts(monkeypatch):
    named = ['fixture-c-zh', 'fixture-c-en']
    monkeypatch.setattr(plugin_roster, 'EXTRA_TRANSLATION_SUBJECTS_SHA256', sha256(compact(sorted(named))).hexdigest())
    pool = frozenset(POOL)
    for good in (COHORT + POOL, COHORT + named + POOL, COHORT + named + POOL[:1]):
        assert plugin_roster.configured_translation_subjects(json.dumps(good), pool) == frozenset(good)
    for wrong in (COHORT + named[:1] + POOL, COHORT[1:] + POOL, COHORT + POOL + ['m4-synthetic-demo-formal000003']):
        with pytest.raises(ValueError, match='exact_internal_translation_roster_required'):
            plugin_roster.configured_translation_subjects(json.dumps(wrong), pool)


def test_subset_rosters_take_cohort_and_pool_subjects():
    pool = frozenset(POOL)
    assert plugin_roster.configured_subset(json.dumps(POOL[:1]), pool, 'no') == frozenset(POOL[:1])
    assert plugin_roster.configured_subset(json.dumps(COHORT[:2] + POOL), pool, 'no') == frozenset(COHORT[:2] + POOL)
    for wrong in ([], POOL + POOL[:1], [invitation_subject('CJ_Tester@01')], ['m4-synthetic-demo-formal000003'], [7]):
        with pytest.raises(ValueError, match='no'):
            plugin_roster.configured_subset(json.dumps(wrong), pool, 'no')
    with pytest.raises(ValueError, match='no'):
        plugin_roster.configured_subset(json.dumps(POOL), frozenset(), 'no')


def test_common_env_carries_the_two_names_and_no_loader_refuses_them():
    names = {configuration.SIGNIN_POOL_SUBJECTS, configuration.M4_LIMITS}
    assert configuration.M4_LIMITS == 'CJ_M4_LIMITS_JSON'
    assert names <= configuration.COMMON_ENV_NAMES
    assert not names & (configuration.LIO_SWITCHES | configuration.FORMAL_SIGNIN_WORKER | configuration.FORMAL_SIGNIN_API)


# --- composition ----------------------------------------------------------------------------------------------------

def test_nearby_takes_pool_subjects_only_with_the_pool_and_the_budget_stays_shared(monkeypatch):
    from contextlib import contextmanager
    from deploy.hk import nearby_relay

    opened, budgets = [], []

    @contextmanager
    def socket(service, checker, roster, *, disabled):
        opened.append((service, roster))
        yield

    monkeypatch.setenv(nearby_relay.NEARBY_INTERNAL_SUBJECTS, json.dumps(COHORT[:3] + POOL))
    monkeypatch.setenv('CJ_AMAP_WEB_KEY', 'fixture-gaode-key-0123456789')
    monkeypatch.setattr(nearby_relay, 'AuthorizationBudget', lambda *args, **kwargs: object())
    monkeypatch.setattr(nearby_relay, 'account_checker_for', lambda auth, database, *, selected_subjects: 'checker')
    monkeypatch.setattr(nearby_relay, 'NearbyBudget', lambda journal, **kw: budgets.append(kw) or 'budget')
    monkeypatch.setattr(nearby_relay, 'nearby_socket', socket)
    runtime = SimpleNamespace(auth=object(), database=lambda: object())
    monkeypatch.delenv(configuration.SIGNIN_POOL_SUBJECTS, raising=False)
    with nearby_relay.active_nearby(runtime, None):
        pass
    assert opened.pop() == (None, frozenset())  # pool subjects without the pool roster: closed, as before
    monkeypatch.setenv(configuration.SIGNIN_POOL_SUBJECTS, json.dumps(POOL))
    with nearby_relay.active_nearby(runtime, None):
        pass
    service, roster = opened.pop()
    assert service is not None and roster == frozenset(COHORT[:3] + POOL)
    assert budgets == [{}]  # no formal share: the cohort's one budget


def test_taxi_takes_pool_subjects_on_the_same_per_account_counts(monkeypatch, tmp_path):
    from fastapi import FastAPI
    from deploy.hk import taxi_runtime

    counts = tmp_path / 'plugin-state' / 'taxi.sqlite'
    counts.parent.mkdir(mode=0o700)
    counts.touch(mode=0o600)
    registered = []
    monkeypatch.setenv(configuration.TAXI_INTERNAL_SUBJECTS, json.dumps(COHORT + POOL[:1]))
    monkeypatch.setenv(configuration.DIDI_MCP_KEY, 'dummy-test-value')
    monkeypatch.setenv(configuration.SIGNIN_POOL_SUBJECTS, json.dumps(POOL))
    monkeypatch.setattr(taxi_runtime, 'account_checker_for', lambda auth, db, *, selected_subjects: object())
    monkeypatch.setattr(taxi_runtime, 'register_taxi_routes', lambda app, **kw: registered.append(kw))
    taxi_runtime.register_runtime_taxi(FastAPI(), object(), object(), counts_path=counts)
    (kw,) = registered
    assert kw['internal'] == frozenset(COHORT + POOL[:1])
    assert type(kw['calls']) is PluginCalls
    # A malformed pool roster closes taxi as any bad roster does (ALERT, routes unarmed).
    registered.clear()
    monkeypatch.setenv(configuration.SIGNIN_POOL_SUBJECTS, '{')
    taxi_runtime.register_runtime_taxi(FastAPI(), object(), object(), counts_path=counts)
    assert registered == [{}]


def test_weather_flights_and_transport_take_the_cohort_and_the_whole_pool(monkeypatch, tmp_path):
    from fastapi import FastAPI
    from deploy.hk import travel_runtime

    registered, states = {}, []
    for name in ('register_weather', 'register_flights', 'register_transport'):
        monkeypatch.setattr(travel_runtime, name, lambda app, name=name, **kw: registered.__setitem__(name, kw))
    monkeypatch.setattr(travel_runtime, '_config', lambda _: dict(weather_host='w.invalid', flights_enabled=True,
                                                                   transport_enabled=True))
    monkeypatch.setattr(travel_runtime, '_state', lambda target: states.append(target.name) or 'calls')
    monkeypatch.setattr(travel_runtime, 'VariFlight', lambda key: 'variflight')
    monkeypatch.setattr(travel_runtime, 'QWeather', lambda host, key: 'qweather')
    checked = []
    monkeypatch.setattr(travel_runtime, 'account_checker_for',
                        lambda auth, database, *, selected_subjects: checked.append(selected_subjects) or 'checker')
    monkeypatch.setenv(travel_runtime.QWEATHER_KEY, 'offline-weather-key')
    monkeypatch.setenv(travel_runtime.VARIFLIGHT_MCP_KEY, 'offline-variflight-key')
    monkeypatch.setenv(configuration.SIGNIN_POOL_SUBJECTS, json.dumps(POOL))
    travel_runtime.register_runtime_travel(FastAPI(), object(), object(), state=tmp_path)
    assert checked == [frozenset(COHORT + POOL)]
    assert registered['register_weather']['internal'] == frozenset(COHORT + POOL)
    assert states == ['weather.sqlite', 'flights.sqlite']
    # A malformed pool roster keeps the cohort and leaves formal accounts out.
    checked.clear(), states.clear()
    monkeypatch.setenv(configuration.SIGNIN_POOL_SUBJECTS, '[1]')
    travel_runtime.register_runtime_travel(FastAPI(), object(), object(), state=tmp_path)
    assert checked == [frozenset(COHORT)] and states[0] == 'weather.sqlite'
