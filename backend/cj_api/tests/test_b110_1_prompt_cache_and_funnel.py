"""B110-1 (#I05): Prompt prefix cache freezing, hardened zero-PII 6-stage funnel, official-exclusive SSOT, persistent HMAC, and jtadmin read-only view."""
import base64
from datetime import date, datetime, timezone
import os
import unittest
from unittest import mock

from fastapi import FastAPI
from fastapi.testclient import TestClient

from cj_api.funnel_telemetry import (
    FUNNEL_HMAC_KEY_ENV,
    FUNNEL_STAGES,
    FunnelEvent,
    FunnelPIIViolationError,
    FunnelTelemetryError,
    InMemoryFunnelStore,
    OfficialExclusiveFunnelError,
    anonymize_actor_ref,
    is_official_exclusive_venue,
    official_exclusive_place_ids,
    official_exclusive_venue_ids,
    resolve_funnel_hmac_key,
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

TEST_HMAC_KEY = b'b110-persistent-funnel-hmac-key!'  # 32 bytes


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
            self.assertTrue(env1.wire_bytes.startswith(frozen.canonical_bytes))
            self.assertTrue(env2.wire_bytes.startswith(frozen.canonical_bytes))
            static_end = len(frozen.canonical_bytes)
            self.assertNotIn(today.isoformat().encode('utf-8'), env1.wire_bytes[:static_end])
            self.assertIn(today.isoformat().encode('utf-8'), env1.wire_bytes[static_end:])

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
        store = InMemoryFunnelStore(hmac_key=TEST_HMAC_KEY)
        t0 = datetime(2026, 12, 28, 12, 0, tzinfo=timezone.utc)
        actor = anonymize_actor_ref(
            'local:https://local.g2c.invalid:m4-synthetic-demo-000000000001', hmac_key=TEST_HMAC_KEY
        )
        events = [
            dict(stage='intent', occurred_at=t0, city_key='CN_110000', locale='en', intent_type='esim_need',
                 category='esim', surface='readiness_kit', mode='L3', attribution_id='attr_1', anon_actor_ref=actor, dedupe_key='d1'),
            dict(stage='exposure', occurred_at=t0, city_key='CN_110000', locale='en', intent_type='esim_need',
                 category='esim', surface='readiness_kit', mode='L3', partner_id='esim_access', attribution_id='attr_1', anon_actor_ref=actor, dedupe_key='d2'),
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
            dict(stage='intent', occurred_at=t0, city_key='CN_430800', locale='ko', intent_type='hotel_search',
                 category='hotel', surface='chat_card', mode='L2', attribution_id='attr_2', anon_actor_ref=actor),
            dict(stage='exposure', occurred_at=t0, city_key='CN_430800', locale='ko', intent_type='hotel_search',
                 category='hotel', surface='chat_card', mode='L2', partner_id='nuitee_liteapi', attribution_id='attr_2', anon_actor_ref=actor),
            # Official-exclusive venue (Palace Museum) auto-enforced from booking-rules.v1.json SSOT!
            dict(stage='click', occurred_at=t0, city_key='CN_110000', locale='en', intent_type='official_ticket',
                 venue_id='beijing.palace-museum', category='attraction_ticket', surface='readiness_kit', mode='L0',
                 anon_actor_ref=actor),
        ]
        for ev in events:
            store.record(ev)
        return store, actor

    def test_p0_8_nfkc_fullwidth_nested_chinese_keys_cn_id_lowercase_passport_and_direct_ctor_blocked(self):
        # 1. Forbidden English, identity, Chinese, and fullwidth-spoofed PII keys rejected fail-closed
        for bad_key, bad_val in (
            ('passport', 'E12345678'),
            ('ｐａｓｓｐｏｒｔ', 'E12345678'),
            ('phone', '13800138000'),
            ('room_number', '1208'),
            ('email', 'alice@example.com'),
            ('raw_prompt', 'Plan 5 days in Beijing for my family'),
            ('user_id', 'u_999'),
            ('account_id', 'acc_1'),
            ('scope', 'local:https://local.g2c.invalid:sub'),
            ('username', 'alice'),
            ('wechat', 'wxid_12345'),
            ('手机号', '13800138000'),
            ('护照号', 'E12345678'),
            ('身份证', '11010119900307123X'),
            ('房号', '1208'),
        ):
            with self.subTest(bad_key=bad_key):
                with self.assertRaises(FunnelPIIViolationError):
                    FunnelEvent.from_payload({'stage': 'intent', bad_key: bad_val})

        # 2. Fullwidth PII, lowercase passports, 18-digit CN Resident IDs, nested dicts/lists rejected fail-closed
        for field, bad_val in (
            ('intent_type', 'ａｌｉｃｅ＠ｅｘａｍｐｌｅ．ｃｏｍ'),
            ('partner_id', 'ｅ１２３４５６７８'),
            ('partner_id', 'e12345678'),
            ('partner_id', 'ab1234567'),
            ('attribution_id', '１３８００１３８０００'),
            ('attribution_id', '11010119900307123X'),
            ('attribution_id', '１１０１０１１９９００３０７１２３Ｘ'),
            ('sub_id', 'ｒｏｏｍ １２０８'),
            ('exp_variant', '房号802'),
            ('intent_type', 'I want to go to Beijing tomorrow with my wife'),
            ('anon_actor_ref', 'alice@example.com'),
            ('attribution_id', '4111-1111-1111-1111'),
            ('intent_type', {'nested': '13800138000'}),
            ('exp_variant', ['alice@example.com']),
        ):
            with self.subTest(field=field, bad_val=bad_val):
                with self.assertRaises(FunnelPIIViolationError):
                    FunnelEvent.from_payload({'stage': 'click', field: bad_val})

        # 3. Direct FunnelEvent(...) construction CANNOT bypass PII/opaque/actor/official invariants!
        t0 = datetime(2026, 12, 28, 12, 0, tzinfo=timezone.utc)
        with self.assertRaises(FunnelPIIViolationError):
            FunnelEvent(event_id='fe_direct1', stage='click', occurred_at=t0, intent_type='e12345678')
        with self.assertRaises(FunnelPIIViolationError):
            FunnelEvent(event_id='fe_direct2', stage='click', occurred_at=t0, intent_type='free text prompt here')
        with self.assertRaises(FunnelPIIViolationError):
            FunnelEvent(event_id='fe_direct3', stage='click', occurred_at=t0, anon_actor_ref='raw-user-id')
        with self.assertRaises(OfficialExclusiveFunnelError):
            FunnelEvent(
                event_id='fe_direct4', stage='click', occurred_at=t0,
                venue_id='beijing.palace-museum', is_official_only=False,
            )

        # 4. sanitize_funnel_metadata recursively strips nested containers, Chinese/fullwidth keys,
        # fullwidth PII, and non-opaque natural-language intent_type!
        cleaned = sanitize_funnel_metadata({
            'stage': 'click',
            'city_key': 'CN_110000',
            'surface': 'readiness_kit',
            'passport': 'E12345678',
            'ｐａｓｓｐｏｒｔ': 'E12345678',
            '手机号': '13800138000',
            'user_id': 'u_1',
            'intent_type': 'Book Forbidden City for my passport E12345678',
            'partner_id': {'nested_phone': '13800138000'},
            'exp_variant': ['alice@example.com'],
            'attribution_id': '11010119900307123X',
        })
        self.assertEqual(cleaned, {'stage': 'click', 'city_key': 'CN_110000', 'surface': 'readiness_kit'})

    def test_p1_5_official_exclusive_10_venue_ssot_and_persistent_hmac_key_fail_closed(self):
        # 1. Verify all 40 partner_links=false venues loaded from knowledge/attractions/booking-rules.v1.json
        official_ids = official_exclusive_venue_ids()
        self.assertEqual(len(official_ids), 40)
        self.assertIn('beijing.palace-museum', official_ids)
        self.assertIn('beijing.national-museum', official_ids)
        self.assertIn('xian.shaanxi-history-museum', official_ids)
        self.assertIn('shanghai.museum-east', official_ids)
        self.assertFalse(is_official_exclusive_venue('beijing.mutianyu'))  # partner_links: true

        # 2. Any of the 10 official-exclusive venues auto-forces is_official_only=True and blocks commercial fields/stages!
        ev = FunnelEvent.from_payload({
            'stage': 'click',
            'city_key': 'CN_110000',
            'venue_id': 'beijing.palace-museum',
            'intent_type': 'official_ticket',
        })
        self.assertTrue(ev.is_official_only)

        for forbidden_payload in (
            {'stage': 'click', 'venue_id': 'beijing.palace-museum', 'partner_id': 'tripcom'},
            {'stage': 'click', 'venue_id': 'beijing.national-museum', 'attribution_id': 'attr_1'},
            {'stage': 'click', 'venue_id': 'xian.shaanxi-history-museum', 'sub_id': 'aff_1'},
            {'stage': 'click', 'venue_id': 'chengdu.museum', 'gross_minor': 0, 'currency': 'CNY'},
            {'stage': 'click', 'venue_id': 'shanghai.museum-east', 'net_margin_minor': 0, 'currency': 'CNY'},
            {'stage': 'click', 'is_official_only': True, 'currency': 'USD'},
            {'stage': 'checkout_or_redirect', 'venue_id': 'beijing.palace-museum'},
            {'stage': 'confirmed_or_redeemed', 'venue_id': 'beijing.mao-mausoleum'},
            {'stage': 'settled', 'venue_id': 'beijing.prince-gong-mansion'},
        ):
            with self.subTest(forbidden_payload=forbidden_payload):
                with self.assertRaises(OfficialExclusiveFunnelError):
                    FunnelEvent.from_payload(forbidden_payload)

        # 2b. [R2-P1-2] Canonical v4 place_ids (pl_bj_gugong, pl_bj_guojia_bowuguan, etc.) MUST also be
        # auto-enforced as official_only and rejected on commercial stages or affiliate/attribution fields!
        place_ids = official_exclusive_place_ids()
        self.assertIn('pl_bj_gugong', place_ids)
        self.assertIn('pl_bj_guojia_bowuguan', place_ids)
        self.assertIn('pl_xa_shaanxi_lishi_bowuguan', place_ids)
        self.assertIn('pl_sh_shangbo_dongguan', place_ids)
        for pid in sorted(place_ids):
            with self.subTest(canonical_place_id=pid):
                free_ev = FunnelEvent.from_payload({'stage': 'click', 'city_key': 'CN_110000', 'venue_id': pid})
                self.assertTrue(free_ev.is_official_only)
                with self.assertRaises(OfficialExclusiveFunnelError):
                    FunnelEvent.from_payload({
                        'stage': 'settled', 'city_key': 'CN_110000', 'venue_id': pid,
                        'sub_id': 'aff_leak_123', 'net_margin_minor': 500, 'currency': 'USD',
                    })
                with self.assertRaises(OfficialExclusiveFunnelError):
                    FunnelEvent.from_payload({
                        'stage': 'click', 'city_key': 'CN_110000', 'attribution_id': pid,
                    })

        # 3. Persistent >=32-byte HMAC key required fail-closed (zero random fallback!).
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop(FUNNEL_HMAC_KEY_ENV, None)
            with self.assertRaises(FunnelTelemetryError):
                resolve_funnel_hmac_key()
            with self.assertRaises(FunnelTelemetryError):
                anonymize_actor_ref('raw-scope-id')

        with self.assertRaises(FunnelTelemetryError):
            resolve_funnel_hmac_key(b'short-key-16byte')
        with self.assertRaises(FunnelTelemetryError):
            InMemoryFunnelStore(hmac_key=b'too-short')

        # Valid base64 >=32-byte env key produces deterministic cross-process actor ref for erase_actor().
        env_b64 = base64.b64encode(TEST_HMAC_KEY).decode('ascii')
        with mock.patch.dict(os.environ, {FUNNEL_HMAC_KEY_ENV: env_b64}):
            ref1 = anonymize_actor_ref('scope-user-1')
            ref2 = anonymize_actor_ref('scope-user-1', hmac_key=TEST_HMAC_KEY)
            self.assertEqual(ref1, ref2)
            self.assertTrue(ref1.startswith('anon:'))

    def test_p1_6_jtadmin_city_key_strict_validation_returns_400_on_json_and_html(self):
        store, _ = self._sample_store()
        app = FastAPI()
        register_jtadmin_funnel_routes(
            app, store=store, auth_guard=lambda req: req.headers.get('x-jtadmin-staff') == 'ok'
        )
        bad_city_keys = (
            'CN_999999',
            'not-a-city',
            'CN_110000;DROP TABLE',
            'ＣＮ_１１００００',
            'alice@example.com',
            '１３８００１３８０００',
        )
        with TestClient(app) as client:
            for bad in bad_city_keys:
                with self.subTest(bad_city_key=bad):
                    r_json = client.get(FUNNEL_JSON_PATH, params={'city_key': bad}, headers={'x-jtadmin-staff': 'ok'})
                    self.assertEqual(r_json.status_code, 400)
                    self.assertEqual(r_json.json(), {'error': 'invalid_city_key'})
                    self.assertNotIn(bad, r_json.text)

                    r_html = client.get(FUNNEL_HTML_PATH, params={'city_key': bad}, headers={'x-jtadmin-staff': 'ok'})
                    self.assertEqual(r_html.status_code, 400)
                    self.assertNotIn(bad, r_html.text)

            # Valid GB/T 2260 city_key succeeds cleanly.
            ok = client.get(FUNNEL_JSON_PATH, params={'city_key': 'CN_110000'}, headers={'x-jtadmin-staff': 'ok'})
            self.assertEqual(ok.status_code, 200)
            self.assertEqual(ok.json()['stage_counts']['settled'], 1)

        with self.assertRaises(ValueError):
            build_funnel_report(store, city_key='CN_999999')

    def test_six_stage_aggregation_dedupe_erasure_and_jtadmin_readonly_routes(self):
        store, actor = self._sample_store()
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

        empty_report = build_funnel_report(None)
        self.assertFalse(empty_report['configured'])
        self.assertEqual(empty_report['total_commercial_events'], 0)
        self.assertIn('只读空态', render_jtadmin_funnel_html(empty_report))

        app_closed = FastAPI()
        register_jtadmin_funnel_routes(app_closed, store=store, auth_guard=None)
        with TestClient(app_closed) as client:
            self.assertEqual(client.get(FUNNEL_JSON_PATH).status_code, 403)
            self.assertEqual(client.get(FUNNEL_HTML_PATH).status_code, 403)

        app_open = FastAPI()
        register_jtadmin_funnel_routes(
            app_open, store=store, auth_guard=lambda req: req.headers.get('x-jtadmin-staff') == 'ok'
        )
        with TestClient(app_open) as client:
            self.assertEqual(client.get(FUNNEL_JSON_PATH).status_code, 403)
            ok_json = client.get(FUNNEL_JSON_PATH, headers={'x-jtadmin-staff': 'ok'})
            self.assertEqual(ok_json.status_code, 200)
            self.assertEqual(ok_json.headers['cache-control'], 'private, no-store')
            self.assertEqual(ok_json.json()['stage_counts']['settled'], 1)
            self.assertEqual(client.post(FUNNEL_JSON_PATH, headers={'x-jtadmin-staff': 'ok'}).status_code, 405)
            self.assertEqual(client.delete(FUNNEL_JSON_PATH, headers={'x-jtadmin-staff': 'ok'}).status_code, 405)

        removed = store.erase_actor(actor)
        self.assertEqual(removed, 9)
        self.assertEqual(store.count(), 0)

    def test_r3_p1_1_hashed_anon_ref_and_autogenerated_event_id_never_false_positive_as_pii(self):
        """[R3-P1-1] Hex digests containing 11-digit mobile or Luhn substrings must not false-positive."""
        import types
        from cj_api import funnel_telemetry as ft

        # 1. Valid strict ASCII one-way HMAC anon_actor_ref containing a CN mobile or Luhn-valid substring MUST pass.
        mobile_like_anon = 'anon:a13812345678b9c0d1e2'
        card_like_anon = 'anon:a4111111111111111bcd'
        store = InMemoryFunnelStore(hmac_key=TEST_HMAC_KEY)
        for idx, ref in enumerate((mobile_like_anon, card_like_anon), start=1):
            ev = FunnelEvent.from_payload({
                'stage': 'intent',
                'city_key': 'CN_110000',
                'anon_actor_ref': ref,
            })
            self.assertEqual(ev.anon_actor_ref, ref)
            # Direct construction and store.record() also accept strict pre-hashed anon refs.
            direct = FunnelEvent(
                event_id=f'fe_direct_ok_{idx:02d}',
                stage='intent',
                occurred_at=datetime.now(timezone.utc),
                city_key='CN_110000',
                anon_actor_ref=ref,
            )
            recorded, inserted = store.record(direct)
            self.assertTrue(inserted)
            self.assertEqual(recorded.anon_actor_ref, ref)
            self.assertEqual(sanitize_funnel_metadata({'anon_actor_ref': ref}), {'anon_actor_ref': ref})

        # Unhashed or malformed actor refs containing PII MUST still fail closed.
        for bad_ref in (
            '13812345678',
            'anon:13812345678',
            'ａｎｏｎ:a13812345678b9c0d1e2',
            'anon:alice@example.com',
            'a13812345678b9c0d1e2',
        ):
            with self.subTest(bad_actor_ref=bad_ref):
                with self.assertRaises(FunnelPIIViolationError):
                    FunnelEvent.from_payload({
                        'stage': 'intent',
                        'city_key': 'CN_110000',
                        'anon_actor_ref': bad_ref,
                    }, hmac_key=TEST_HMAC_KEY)

        # 2. Externally supplied event_id containing phone-like substring STILL fails closed.
        with self.assertRaises(FunnelPIIViolationError):
            FunnelEvent.from_payload({
                'event_id': 'fe_a13812345678b9c0',
                'stage': 'intent',
                'city_key': 'CN_110000',
            })

        # 3. Auto-generated event_id transparently redraws if uuid4 hex trips PII detector.
        fake_uuids = iter([
            types.SimpleNamespace(hex='a13812345678b9c00000000000000000'),
            types.SimpleNamespace(hex='abcd0123456789ef0000000000000000'),
        ])
        with mock.patch.object(ft, 'uuid4', side_effect=lambda: next(fake_uuids)):
            ev = FunnelEvent.from_payload({'stage': 'intent', 'city_key': 'CN_110000'})
            self.assertEqual(ev.event_id, 'fe_abcd0123456789ef')

        # 4. Stress test: 5,000 auto-generated event_ids produce zero FunnelPIIViolationError.
        seen_ids: set[str] = set()
        for _ in range(5_000):
            ev = FunnelEvent.from_payload({'stage': 'intent', 'city_key': 'CN_110000'})
            seen_ids.add(ev.event_id)
        self.assertEqual(len(seen_ids), 5_000)


if __name__ == '__main__':
    unittest.main()
