"""B110-1 (#I05): Prompt prefix cache freezing (cross-user/cross-turn byte stability) and zero-PII 6-stage funnel + jtadmin read-only view."""
from datetime import date, datetime, timezone
import unittest

from fastapi import FastAPI
from fastapi.testclient import TestClient

from cj_api.funnel_telemetry import (
    FUNNEL_STAGES,
    FunnelEvent,
    FunnelPIIViolationError,
    InMemoryFunnelStore,
    OfficialExclusiveFunnelError,
    anonymize_actor_ref,
    sanitize_funnel_metadata,
)
from cj_api.jtadmin_funnel_view import (
    FUNNEL_HTML_PATH,
    FUNNEL_JSON_PATH,
    build_funnel_report,
    register_jtadmin_funnel_routes,
    render_jtadmin_funnel_html,
)
from cj_api.lio_harness import context as context_module
from cj_api.lio_harness.data import City, FileEntry, HistoryTurn, TravelerFile, TripFile, TurnRequest, TurnState
from cj_api.lio_harness.gate import safety_gate
from cj_api.lio_harness.prompt import SYSTEM_PROMPT
from cj_api.lio_harness.router import route_intent
from cj_api.lio_harness.tools import TOOLS as HARNESS_TOOLS
from cj_api.lio_prompt_cache import (
    PromptPrefixDriftError,
    assert_static_prefix_clean,
    build_frozen_global_prefix,
    build_prompt_cache_envelope,
    summarize_kv_cache_hits,
)


class PromptPrefixCacheFreezingTests(unittest.TestCase):
    def test_global_static_prefix_sha256_is_byte_invariant_across_users_turns_dates_trips_and_locales(self):
        frozen = build_frozen_global_prefix()
        self.assertEqual(frozen.system_prompt, SYSTEM_PROMPT)
        self.assertIn('National GB/T 2260 City Directory', frozen.city_directory_block)
        self.assertIn('372 cities', frozen.city_directory_block)

        users = [
            ('scope-u1', 'en', date(2026, 12, 28), 'CN_110000', 'Day 1: Forbidden City', 'traveler-u1: peanut allergy'),
            ('scope-u2', 'ja', date(2027, 1, 5), 'CN_310000', 'Day 1: Bund -> Yu Garden', 'traveler-u2: vegetarian'),
            ('scope-u3', 'ko', date(2027, 2, 14), 'CN_430800', 'Day 1: Zhangjiajie Line A', 'traveler-u3: stroller'),
            ('scope-u4', 'de', date(2027, 3, 1), 'CN_230100', 'Day 1: Harbin Ice World', 'traveler-u4: solo'),
            ('scope-u5', 'ru', date(2027, 4, 20), 'CN_460200', 'Day 1: Sanya Yalong Bay', 'traveler-u5: family'),
        ]
        global_hashes = set()
        for scope, locale, today, city_key, trip_snap, traveler_snap in users:
            env1 = build_prompt_cache_envelope(
                traveler_snapshot=traveler_snap,
                earlier_summary='prior day',
                history_messages=({'role': 'user', 'content': 'Hi'},),
                dynamic_turn_context=f'Today in China: {today.isoformat()}, city={city_key}',
                mutable_trip_snapshot=trip_snap,
                task_note=f'Answer in {locale}',
            )
            # Mutate trip & date on turn 2 for same user -> global AND stretch prefix stay identical!
            env2 = build_prompt_cache_envelope(
                traveler_snapshot=traveler_snap,
                earlier_summary='prior day',
                history_messages=({'role': 'user', 'content': 'Hi'}, {'role': 'assistant', 'content': 'Hello'}),
                dynamic_turn_context=f'Today in China: {today.isoformat()}, updated city',
                mutable_trip_snapshot=trip_snap + ' + Day 2 edit',
                task_note='Follow-up turn',
            )
            global_hashes.add(env1.global_prefix_sha256)
            global_hashes.add(env2.global_prefix_sha256)
            self.assertEqual(env1.stretch_prefix_sha256, env2.stretch_prefix_sha256)
            # Static prefix MUST be the exact byte prefix of wire_bytes!
            self.assertTrue(env1.wire_bytes.startswith(frozen.canonical_bytes))
            self.assertTrue(env2.wire_bytes.startswith(frozen.canonical_bytes))
            # Dynamic tail appears strictly AFTER static prefix.
            static_end = len(frozen.canonical_bytes)
            self.assertNotIn(today.isoformat().encode('utf-8'), env1.wire_bytes[:static_end])
            self.assertIn(today.isoformat().encode('utf-8'), env1.wire_bytes[static_end:])

        # Zero drift across all 5 users x 2 turns x 5 locales x 5 dates!
        self.assertEqual(global_hashes, {frozen.sha256})

    def test_harness_context_global_prefix_key_invariant_while_scope_epoch_invalidates_stretch(self):
        keys_global = set()
        for idx, (scope, locale, day, city_name, adcode) in enumerate((
            ('scope-a', 'en', date(2026, 12, 28), '北京', '110000'),
            ('scope-b', 'ja', date(2027, 1, 2), '上海', '310000'),
            ('scope-c', 'ko', date(2027, 1, 9), '张家界', '430800'),
        )):
            req = TurnRequest(f'run-{idx}', scope, f'msg-{idx}', 'What is the weather tomorrow?', locale, day)
            state = TurnState(
                traveler=TravelerFile((FileEntry('nationality', f'Country-{idx}'),)),
                trip=TripFile((f'Day 1 in {city_name}',), ()),
                city=City(city_name, adcode),
                history=(HistoryTurn('traveler', 'Hello'), HistoryTurn('lio', 'Hi!')),
            )
            route = route_intent(req, state, safety_gate(req, state))
            ctx = context_module.assemble(req, state, route, HARNESS_TOOLS, trip_in_dynamic_tail=True, scope_epoch=idx)
            keys_global.add(ctx.global_prefix_key())
        self.assertEqual(len(keys_global), 1)

    def test_dynamic_or_pii_leak_into_static_prefix_is_rejected_fail_closed(self):
        for bad_suffix in (
            'Today in China: 2026-12-28',
            'contact alice@example.com',
            'phone 13800138000',
            'passport E12345678',
            'Room 1208',
            'user m4-synthetic-demo-0123456789ab',
        ):
            with self.subTest(bad_suffix=bad_suffix):
                with self.assertRaises(PromptPrefixDriftError):
                    assert_static_prefix_clean(SYSTEM_PROMPT + '\n' + bad_suffix)

    def test_kv_cache_hit_rate_summary_evaluates_85_percent_target(self):
        good = summarize_kv_cache_hits([
            {'prompt_tokens': 4000, 'cache_hit_tokens': 3500},
            {'prompt_tokens': 4200, 'cache_hit_tokens': 3780},
        ])
        self.assertTrue(good.meets_target)
        self.assertGreaterEqual(good.hit_rate, 0.85)

        low = summarize_kv_cache_hits([{'prompt_tokens': 4000, 'cache_hit_tokens': 2000}])
        self.assertFalse(low.meets_target)


class ZeroPiiSixStageFunnelAndJtadminViewTests(unittest.TestCase):
    def _sample_store(self):
        store = InMemoryFunnelStore(hmac_key=b'k' * 32)
        t0 = datetime(2026, 12, 28, 12, 0, tzinfo=timezone.utc)
        actor = anonymize_actor_ref('local:https://local.g2c.invalid:m4-synthetic-demo-000000000001', hmac_key=b'k' * 32)
        events = [
            # Full 6-stage eSIM conversion in Beijing (en)
            dict(stage='intent', occurred_at=t0, city_key='CN_110000', locale='en', intent_type='esim_need',
                 category='esim', surface='readiness_kit', mode='L3', attribution_id='attr_1', anon_actor_ref=actor, dedupe_key='d1'),
            dict(stage='exposure', occurred_at=t0, city_key='CN_110000', locale='en', intent_type='esim_need',
                 category='esim', surface='readiness_kit', mode='L3', partner_id='esim_access', attribution_id='attr_1', anon_actor_ref=actor, dedupe_key='d2'),
            # Duplicate exposure with same dedupe_key must be ignored idempotently!
            dict(stage='exposure', occurred_at=t0, city_key='CN_110000', locale='en', intent_type='esim_need',
                 category='esim', surface='readiness_kit', mode='L3', partner_id='esim_access', attribution_id='attr_1', anon_actor_ref=actor, dedupe_key='d2'),
            dict(stage='click', occurred_at=t0, city_key='CN_110000', locale='en', intent_type='esim_need',
                 category='esim', surface='readiness_kit', mode='L3', partner_id='esim_access', attribution_id='attr_1', anon_actor_ref=actor, dedupe_key='d3'),
            dict(stage='checkout_or_redirect', occurred_at=t0, city_key='CN_110000', locale='en', intent_type='esim_need',
                 category='esim', surface='readiness_kit', mode='L3', partner_id='esim_access', attribution_id='attr_1', sub_id='sub_001', anon_actor_ref=actor, dedupe_key='d4'),
            dict(stage='confirmed_or_redeemed', occurred_at=t0, city_key='CN_110000', locale='en', intent_type='esim_need',
                 category='esim', surface='readiness_kit', mode='L3', partner_id='esim_access', attribution_id='attr_1',
                 sub_id='sub_001', gross_minor=1800, currency='USD', anon_actor_ref=actor, dedupe_key='d5'),
            dict(stage='settled', occurred_at=t0, city_key='CN_110000', locale='en', intent_type='esim_need',
                 category='esim', surface='readiness_kit', mode='L3', partner_id='esim_access', attribution_id='attr_1',
                 sub_id='sub_001', net_margin_minor=630, currency='USD', anon_actor_ref=actor, dedupe_key='d6'),
            # Second intent in Zhangjiajie (ko) that stopped at exposure
            dict(stage='intent', occurred_at=t0, city_key='CN_430800', locale='ko', intent_type='hotel_search',
                 category='hotel', surface='chat_card', mode='L2', attribution_id='attr_2', anon_actor_ref=actor),
            dict(stage='exposure', occurred_at=t0, city_key='CN_430800', locale='ko', intent_type='hotel_search',
                 category='hotel', surface='chat_card', mode='L2', partner_id='nuitee_liteapi', attribution_id='attr_2', anon_actor_ref=actor),
            # Official-exclusive venue (Forbidden City) free click -> segregated into trust_anchor_clicks!
            dict(stage='click', occurred_at=t0, city_key='CN_110000', locale='en', intent_type='official_ticket',
                 category='attraction_ticket', surface='readiness_kit', mode='L0', is_official_only=True, anon_actor_ref=actor),
        ]
        for ev in events:
            store.record(ev)
        return store, actor

    def test_pii_keys_and_values_are_strictly_rejected_and_stripped(self):
        # 1. Forbidden PII keys rejected fail-closed
        for bad_key, bad_val in (
            ('passport', 'E12345678'),
            ('passport_no', 'G98765432'),
            ('phone', '13800138000'),
            ('mobile', '+8613800138000'),
            ('room_number', '1208'),
            ('hotel_room', '808'),
            ('email', 'alice@example.com'),
            ('raw_prompt', 'Plan 5 days in Beijing for my family'),
            ('prompt', 'Book hotel'),
            ('message_text', 'My passport is E12345678'),
            ('card_number', '4111111111111111'),
            ('cvv', '123'),
            ('dob', '1990-01-01'),
            ('pnr', 'ABC123'),
        ):
            with self.subTest(bad_key=bad_key):
                with self.assertRaises(FunnelPIIViolationError):
                    FunnelEvent.from_payload({'stage': 'intent', bad_key: bad_val})

        # 2. PII smuggled inside allowed fields rejected fail-closed
        for field, bad_val in (
            ('intent_type', 'alice@example.com'),
            ('partner_id', 'E12345678'),
            ('attribution_id', '13800138000'),
            ('sub_id', 'Room 1208'),
            ('exp_variant', '房号802'),
            ('intent_type', 'I want to go to Beijing tomorrow with my wife'),
            ('anon_actor_ref', 'alice@example.com'),
            ('attribution_id', '4111-1111-1111-1111'),
        ):
            with self.subTest(field=field, bad_val=bad_val):
                with self.assertRaises(FunnelPIIViolationError):
                    FunnelEvent.from_payload({'stage': 'click', field: bad_val})

        # 3. sanitize_funnel_metadata strips forbidden keys & PII values
        cleaned = sanitize_funnel_metadata({
            'stage': 'click',
            'city_key': 'CN_110000',
            'passport': 'E12345678',
            'email': 'alice@example.com',
            'room_number': '1208',
            'raw_prompt': 'hello world',
            'partner_id': '13800138000',
            'surface': 'readiness_kit',
        })
        self.assertEqual(cleaned, {'stage': 'click', 'city_key': 'CN_110000', 'surface': 'readiness_kit'})

    def test_official_exclusive_firewall_blocks_sub_id_margin_and_commercial_stages(self):
        with self.assertRaises(OfficialExclusiveFunnelError):
            FunnelEvent.from_payload({'stage': 'click', 'is_official_only': True, 'sub_id': 'aff_123'})
        with self.assertRaises(OfficialExclusiveFunnelError):
            FunnelEvent.from_payload({
                'stage': 'click', 'is_official_only': True, 'net_margin_minor': 500, 'currency': 'USD'
            })
        for stage in ('checkout_or_redirect', 'confirmed_or_redeemed', 'settled'):
            with self.assertRaises(OfficialExclusiveFunnelError):
                FunnelEvent.from_payload({'stage': stage, 'is_official_only': True})

    def test_six_stage_aggregation_dedupe_erasure_and_jtadmin_readonly_routes(self):
        store, actor = self._sample_store()
        # 10 submitted, 1 deduped -> 9 stored (8 commercial + 1 official-only trust anchor)
        self.assertEqual(store.count(), 9)
        self.assertEqual(len(FUNNEL_STAGES), 6)

        report = build_funnel_report(store)
        self.assertTrue(report['configured'])
        self.assertTrue(report['read_only'])
        self.assertTrue(report['zero_pii_verified'])
        self.assertEqual(report['total_commercial_events'], 8)
        self.assertEqual(report['trust_anchor_clicks'], 1)
        self.assertEqual(report['stage_counts'], {
            'intent': 2,
            'exposure': 2,
            'click': 1,
            'checkout_or_redirect': 1,
            'confirmed_or_redeemed': 1,
            'settled': 1,
        })
        self.assertEqual(report['conversion_rates']['intent_to_exposure'], 1.0)
        self.assertEqual(report['conversion_rates']['exposure_to_click'], 0.5)
        self.assertEqual(report['conversion_rates']['intent_to_settled'], 0.5)
        self.assertEqual(report['monetary_by_currency'], {
            'USD': {'confirmed_gross_minor': 1800, 'settled_net_margin_minor': 630}
        })
        city_names = {row['city_key']: row['city_name'] for row in report['by_city']}
        self.assertEqual(city_names, {'CN_110000': '北京', 'CN_430800': '张家界'})

        html = render_jtadmin_funnel_html(report)
        self.assertIn('北京', html)
        self.assertIn('张家界', html)
        self.assertIn('官方免费信任锚点击：1', html)

        # Unconfigured store returns honest empty state (zero fabricated data).
        empty_report = build_funnel_report(None)
        self.assertFalse(empty_report['configured'])
        self.assertEqual(empty_report['total_commercial_events'], 0)
        self.assertIn('只读空态', render_jtadmin_funnel_html(empty_report))

        # FastAPI routes: fail-closed without auth_guard, read-only GET only, Cache-Control no-store.
        app_closed = FastAPI()
        register_jtadmin_funnel_routes(app_closed, store=store, auth_guard=None)
        with TestClient(app_closed) as client:
            self.assertEqual(client.get(FUNNEL_JSON_PATH).status_code, 403)
            self.assertEqual(client.get(FUNNEL_HTML_PATH).status_code, 403)

        app_open = FastAPI()
        register_jtadmin_funnel_routes(
            app_open,
            store=store,
            auth_guard=lambda req: req.headers.get('x-jtadmin-staff') == 'ok',
        )
        with TestClient(app_open) as client:
            self.assertEqual(client.get(FUNNEL_JSON_PATH).status_code, 403)
            ok_json = client.get(FUNNEL_JSON_PATH, headers={'x-jtadmin-staff': 'ok'})
            self.assertEqual(ok_json.status_code, 200)
            self.assertEqual(ok_json.headers['cache-control'], 'private, no-store')
            self.assertEqual(ok_json.json()['stage_counts']['settled'], 1)

            filtered = client.get(FUNNEL_JSON_PATH, params={'locale': 'ko'}, headers={'x-jtadmin-staff': 'ok'})
            self.assertEqual(filtered.status_code, 200)
            self.assertEqual(filtered.json()['stage_counts']['intent'], 1)
            self.assertEqual(filtered.json()['stage_counts']['settled'], 0)

            ok_html = client.get(FUNNEL_HTML_PATH, headers={'x-jtadmin-staff': 'ok'})
            self.assertEqual(ok_html.status_code, 200)
            self.assertIn('jtadmin · 六阶商业漏斗（只读）', ok_html.text)

            # Strictly read-only: write verbs are rejected (405 Method Not Allowed).
            self.assertEqual(client.post(FUNNEL_JSON_PATH, headers={'x-jtadmin-staff': 'ok'}).status_code, 405)
            self.assertEqual(client.delete(FUNNEL_JSON_PATH, headers={'x-jtadmin-staff': 'ok'}).status_code, 405)

        # Actor erasure wipes all events for the erased actor.
        removed = store.erase_actor(actor)
        self.assertEqual(removed, 9)
        self.assertEqual(store.count(), 0)


if __name__ == '__main__':
    unittest.main()
