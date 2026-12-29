"""Comprehensive unit & HTTP tests for Build 111-B (#B03 China Sourcing Pro) & PR #3730/#3731 polish."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import importlib.util
import json
from pathlib import Path
import unittest

from fastapi.testclient import TestClient
import httpx

from cj_api.commerce import registry
from cj_api.commerce.api import CallerIdentity, CommerceServices, create_commerce_app
from cj_api.commerce.readiness import SUPPORTED_READINESS_LOCALES, validate_transit_240h_route
from cj_api.commerce.sourcing_pro import (
    ADR_0010_SOURCING_BOUNDARIES,
    InMemorySourcingProStore,
    SOURCING_PARTNERS,
    SOURCING_PRO_CATALOG,
    SampleShipmentBridgeRequest,
    SourcingComplianceError,
    SourcingProDisabledError,
    SourcingProError,
    adr_0010_disclaimer,
    assert_adr_0010_sourcing_boundaries,
    assert_no_ios_sourcing_steering,
    build_sourcing_partner_referral,
    build_sourcing_pro_catalog_snapshot,
    estimate_sample_shipping_bridge,
    is_sample_shipping_bridge_enabled,
    is_sourcing_pro_enabled,
)
from cj_api.commerce.suppliers.logistics.sf_express import (
    ENV_BASE_URL,
    ENV_CHECKWORD,
    ENV_MONTHLY_CARD_NO,
    ENV_PARTNER_ID,
    LogisticsPiiError,
    SUPPLIER_ID_INTERNATIONAL,
    SfExpressAdapter,
)
from cj_fact.policy import FactFailure
from cj_fact.sourcing import (
    SOURCING_HUB_IDS,
    assert_no_counterfeit_content,
    list_sourcing_markets,
    load_all_sourcing_hubs,
    load_sourcing_hub,
    search_sourcing_markets,
)
from cj_message import lio_memory_commands, lio_safety
from cj_service_request.contract import (
    ALLOWED_SERVICE_TYPES,
    SERVICE_TYPE,
    SERVICE_TYPES,
    InvalidInput,
    get_service_type,
    is_valid_service_type,
    parse_submission,
)
from cj_service_request.lifecycle import COVERED_SERVICE_TYPES, assert_service_type_erasable
from cj_service_request.store import Repository

ROOT = Path(__file__).resolve().parents[3]
NOW = datetime(2026, 12, 29, 8, 0, tzinfo=timezone.utc)


def _load_sourcing_validator():
    spec = importlib.util.spec_from_file_location('sourcing_validate', ROOT / 'knowledge/sourcing/validate.py')
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _submission_bytes(service_type: str = SERVICE_TYPE, cid: str = 'req-b111-1') -> bytes:
    payload = {
        'client_request_id': cid,
        'service_type': service_type,
        'service_date': '2027-04-16',
        'time_window': 'full_day',
        'venue': 'Guangzhou Shisanhang & Zhongda Textile City',
        'customer_name': 'Alex Buyer',
        'contact_phone': '+447700900123',
        'meeting_purpose': 'Wholesale fabric swatch sourcing',
        'counterpart': {'company': 'Example Textile Studio', 'name': 'Chen'},
        'note': 'Private buyer note',
        'consents': {
            'location_sensitive': True,
            'share_with_escort': True,
            'cross_border': True,
            'text_version': 'svc-consent-1',
        },
    }
    return json.dumps(payload, ensure_ascii=False).encode('utf-8')


class ServiceRequestGeneralizationTests(unittest.TestCase):
    def test_extensible_service_type_registry_preserves_legacy_and_supports_sourcing(self):
        self.assertEqual(SERVICE_TYPE, 'gz_business_escort_zh_en')
        self.assertEqual(
            ALLOWED_SERVICE_TYPES,
            frozenset({
                'gz_business_escort_zh_en',
                'canton_fair_escort',
                'sourcing_market_interpreter',
                'multi_city_business_escort',
            }),
        )
        self.assertEqual(COVERED_SERVICE_TYPES, ALLOWED_SERVICE_TYPES)

        for code in sorted(ALLOWED_SERVICE_TYPES):
            self.assertTrue(is_valid_service_type(code))
            spec = get_service_type(code)
            self.assertIsNotNone(spec)
            self.assertTrue(spec.adr_0010_no_signing_or_payment_proxy)
            assert_service_type_erasable(code)
            sub = parse_submission(_submission_bytes(service_type=code, cid=f'cid-{code}'))
            self.assertEqual(sub.service_type, code)
            self.assertEqual(sub.service_type_spec, spec)
            # Repository projection helper preserves exact submitted service_type instead of hardcoded constant.
            self.assertEqual(Repository._resolve_service_type({'original': sub.original}), code)

        # Legacy fallback when raw original has no service_type key.
        self.assertEqual(Repository._resolve_service_type({'original': b'{}'}), SERVICE_TYPE)

        for bad in ('unknown_escort', 'factory_contract_proxy', '', None, 123):
            with self.assertRaises(InvalidInput):
                parse_submission(_submission_bytes(service_type=bad))
            with self.assertRaises(InvalidInput):
                assert_service_type_erasable(bad)


class FourHubKnowledgeAndAntiCounterfeitTests(unittest.TestCase):
    def test_all_four_hubs_validate_and_cover_required_markets(self):
        validator = _load_sourcing_validator()
        self.assertEqual(validator.main(), 0)

        hubs = load_all_sourcing_hubs()
        self.assertEqual(tuple(hubs.keys()), SOURCING_HUB_IDS)
        self.assertEqual(set(SOURCING_HUB_IDS), {'guangzhou', 'shenzhen', 'foshan', 'yiwu'})

        gz_ids = {m['id'] for m in load_sourcing_hub('guangzhou')['markets']}
        self.assertTrue({
            'gz.shisanhang-new-china',
            'gz.baima-garment',
            'gz.shahe-garment',
            'gz.zhongda-textile',
            'gz.guihuagang-leather',
        } <= gz_ids)
        # Honest metadata for Pazhou 141st Canton Fair notice (never whitewashed).
        self.assertEqual(
            hubs['guangzhou'].get('fair_traffic_notice_status'),
            'awaiting_141st_canton_fair_2027_04',
        )

        sz_ids = {m['id'] for m in load_sourcing_hub('shenzhen')['markets']}
        self.assertTrue({'sz.huaqiangbei-seg', 'sz.huaqiang-electronic-world', 'sz.shuibei-jewelry'} <= sz_ids)

        fs_ids = {m['id'] for m in load_sourcing_hub('foshan')['markets']}
        self.assertTrue({'fs.lecong-louvre', 'fs.sunlink-furniture'} <= fs_ids)

        yw_ids = {m['id'] for m in load_sourcing_hub('yiwu')['markets']}
        self.assertTrue({
            'yw.futian-d1',
            'yw.futian-d2',
            'yw.futian-d3',
            'yw.futian-d4',
            'yw.futian-d5',
            'yw.futian-d6-digital',
        } <= yw_ids)
        self.assertGreaterEqual(len(list_sourcing_markets()), 17)
        self.assertTrue(search_sourcing_markets('SEG', hub_id='shenzhen'))

    def test_anti_counterfeit_guard_blocks_replica_and_infringing_terms_across_languages(self):
        validator = _load_sourcing_validator()
        prohibited_samples = (
            '广州高仿皮具市场推荐',
            '三元里A货市场攻略',
            '超A复刻表档口',
            '仿牌鞋服批发',
            'Best counterfeit luxury bag market in Guangzhou',
            '1:1 replica watch market guide',
            'Marché de contrefaçon et fausse marque',
            'Fälschung Uhren Markt',
            '偽ブランド コピー品 市場',
            '짝퉁 명품 이미테이션 시장',
            'Рынок подделок и контрафакта',
            'Mercado de falsificación',
        )
        for sample in prohibited_samples:
            with self.subTest(sample=sample):
                with self.assertRaises(validator.SourcingCatalogueInvalid):
                    validator.assert_no_counterfeit_content(sample)
                with self.assertRaises(FactFailure):
                    assert_no_counterfeit_content(sample)
                with self.assertRaises(FactFailure):
                    search_sourcing_markets(sample)
                with self.assertRaises(SourcingComplianceError):
                    assert_adr_0010_sourcing_boundaries(sample)


class SourcingProCommerceAndComplianceTests(unittest.TestCase):
    def test_pricing_switches_fail_closed_and_apple_channel_isolation(self):
        self.assertEqual([s.sku_id for s in SOURCING_PRO_CATALOG], ['sourcing_pro_quarterly', 'sourcing_pro_annual'])
        self.assertEqual([s.price_usd_minor for s in SOURCING_PRO_CATALOG], [4900, 14900])
        self.assertEqual([s.duration_days for s in SOURCING_PRO_CATALOG], [90, 365])

        # Default strictly off (fail-closed)
        self.assertFalse(is_sourcing_pro_enabled({}))
        self.assertFalse(is_sourcing_pro_enabled({registry.SWITCH_ENABLED: 'on'}))
        self.assertFalse(is_sourcing_pro_enabled({registry.SWITCH_SOURCING_PRO_ENABLED: 'on'}))
        self.assertFalse(is_sourcing_pro_enabled({
            registry.SWITCH_ENABLED: 'on',
            registry.SWITCH_SOURCING_PRO_ENABLED: 'on',
            registry.SWITCH_NEW_SALES_PAUSED: 'on',
        }))
        self.assertTrue(is_sourcing_pro_enabled({
            registry.SWITCH_ENABLED: 'on',
            registry.SWITCH_SOURCING_PRO_ENABLED: 'on',
        }))

        # Apple 3.1.1 steering guard on iOS surfaces
        for bad in ('Buy cheaper on web at go2china.space/checkout', '官网直充免苹果税', '0% Apple fee on web'):
            with self.assertRaises(SourcingComplianceError):
                assert_no_ios_sourcing_steering('ios_native', bad)
        # Web surfaces are allowed to show web payment rails
        assert_no_ios_sourcing_steering('web_checkout', 'go2china.space/checkout')

        # Ledger & entity isolation: Apple IAP -> CN_GZ; Web -> HK/US_NM only (reject CN_GZ)
        store = InMemorySourcingProStore()
        iap_ent, created = store.activate_from_apple_iap(
            user_id='buyer-1',
            product_id_or_sku='sourcing_pro_quarterly',
            apple_transaction_id='2000000999001',
            purchased_at=NOW,
        )
        self.assertTrue(created)
        self.assertEqual(iap_ent.source_channel, 'apple_iap')
        self.assertEqual(iap_ent.ledger_domain, 'apple_iap_sourcing_pro')
        self.assertEqual(iap_ent.legal_entity, 'CN_GZ')
        self.assertEqual(iap_ent.expires_at, NOW + timedelta(days=90))

        # Idempotent replay returns existing entitlement
        same_ent, created2 = store.activate_from_apple_iap(
            user_id='buyer-1',
            product_id_or_sku='space.go2china.app.sourcing.quarterly',
            apple_transaction_id='2000000999001',
            purchased_at=NOW,
        )
        self.assertFalse(created2)
        self.assertEqual(same_ent.entitlement_id, iap_ent.entitlement_id)

        web_ent, web_created = store.activate_from_web_checkout(
            user_id='buyer-2',
            sku_id='sourcing_pro_annual',
            checkout_session_id='awx_sess_001',
            legal_entity='HK',
            gross_amount_minor=14900,
            currency='USD',
            activated_at=NOW,
        )
        self.assertTrue(web_created)
        self.assertEqual(web_ent.ledger_domain, 'web_sourcing_pro')
        self.assertEqual(web_ent.legal_entity, 'HK')
        self.assertEqual(web_ent.expires_at, NOW + timedelta(days=365))

        with self.assertRaises(SourcingComplianceError):
            store.activate_from_web_checkout(
                user_id='buyer-3',
                sku_id='sourcing_pro_annual',
                checkout_session_id='bad_cn_entity',
                legal_entity='CN_GZ',
                gross_amount_minor=14900,
                currency='USD',
                activated_at=NOW,
            )

    def test_adr_0010_section_5_boundaries_and_8lang_disclaimers(self):
        self.assertFalse(ADR_0010_SOURCING_BOUNDARIES['g2c_signs_contracts'])
        self.assertFalse(ADR_0010_SOURCING_BOUNDARIES['g2c_pays_suppliers'])
        self.assertFalse(ADR_0010_SOURCING_BOUNDARIES['g2c_performs_inspections'])
        self.assertFalse(ADR_0010_SOURCING_BOUNDARIES['g2c_guarantees_suppliers'])

        for forbidden in (
            '请帮我代签约并代付货款',
            '提供G2C验货背书和供应商信用担保',
            'Request sign_contract and pay_supplier_invoice',
            'g2c_qc_endorsement for factory',
            'supplier_credit_guarantee',
        ):
            with self.subTest(forbidden=forbidden):
                with self.assertRaises(SourcingComplianceError):
                    assert_adr_0010_sourcing_boundaries(forbidden)

        en_text = adr_0010_disclaimer('en')
        for loc in ('zh', 'fr', 'ja', 'ru', 'es', 'ko', 'de'):
            loc_text = adr_0010_disclaimer(loc)
            self.assertTrue(loc_text)
            self.assertNotEqual(loc_text, en_text, loc)

    def test_sf_international_sample_bridge_and_qc_freight_referrals(self):
        req = SampleShipmentBridgeRequest(
            origin_city='Guangzhou',
            destination_country='DE',
            weight_kg=4.5,
            sample_category='textile_swatches',
            item_description='Cotton & linen woven fabric swatch books (non-commercial sample)',
            declared_value_minor=12000,
            currency='CNY',
        )
        # Default fail-closed
        self.assertFalse(is_sample_shipping_bridge_enabled({}))
        with self.assertRaises(SourcingProDisabledError):
            estimate_sample_shipping_bridge(req, env={})

        # Room number / PII / counterfeit in sample shipment rejected BEFORE switch check
        with self.assertRaises(LogisticsPiiError):
            SampleShipmentBridgeRequest(
                origin_city='Guangzhou',
                destination_country='US',
                weight_kg=2.0,
                sample_category='apparel_samples',
                item_description='Cotton shirts',
                declared_value_minor=5000,
                sender_handover_note='Pick up at Room 1408',
            ).to_sf_international_request()
        with self.assertRaises(SourcingComplianceError):
            SampleShipmentBridgeRequest(
                origin_city='Guangzhou',
                destination_country='US',
                weight_kg=2.0,
                sample_category='replica bag',
                item_description='1:1 copy leather tote',
                declared_value_minor=5000,
            ).to_sf_international_request()

        enabled_env = {
            registry.SWITCH_ENABLED: 'on',
            registry.SWITCH_SOURCING_PRO_ENABLED: 'on',
            registry.SWITCH_LOGISTICS_ENABLED: 'on',
            registry.SWITCH_SUPPLIERS_ENABLED: 'sf_international,qima_affiliate,sgs_affiliate',
        }
        est = estimate_sample_shipping_bridge(req, env=enabled_env, locale='de')
        self.assertEqual(est['supplier_id'], SUPPLIER_ID_INTERNATIONAL)
        self.assertEqual(est['legal_entity'], 'CN_GZ')
        self.assertEqual((est['estimated_transit_days_min'], est['estimated_transit_days_max']), (5, 9))
        self.assertIn('Go2China bietet ausschließlich', est['disclaimer'])

        # Live SF Express adapter integration via mock transport
        def _mock_sf(request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, json={
                'quote_id': 'sfq_sample_001',
                'amount_minor': 38500,
                'currency': 'CNY',
                'estimated_transit_days_min': 5,
                'estimated_transit_days_max': 7,
            })

        sf_adapter = SfExpressAdapter(
            env={
                ENV_PARTNER_ID: 'sf-test-partner',
                ENV_CHECKWORD: 'sf-test-secret',
                ENV_MONTHLY_CARD_NO: '7551234567',
                ENV_BASE_URL: 'https://sf.example.test',
            },
            http_client=httpx.Client(transport=httpx.MockTransport(_mock_sf)),
            clock=lambda: NOW,
        )
        live = estimate_sample_shipping_bridge(req, env=enabled_env, sf_adapter=sf_adapter, locale='en')
        self.assertEqual(live['live_quote']['quote_id'], 'sfq_sample_001')
        self.assertEqual(live['live_quote']['amount_minor'], 38500)

        # QIMA / SGS / Freightos / Flexport referrals fail closed to clean official URLs by default
        self.assertEqual(set(SOURCING_PARTNERS), {'qima', 'sgs', 'freightos', 'flexport'})
        for pid in SOURCING_PARTNERS:
            ref_off = build_sourcing_partner_referral(pid, env={}, locale='de')
            self.assertFalse(ref_off['affiliate_active'])
            self.assertFalse(ref_off['g2c_endorsement'])
            self.assertFalse(ref_off['g2c_credit_guarantee'])
            self.assertEqual(ref_off['destination_url'], SOURCING_PARTNERS[pid].official_url)

        ref_on = build_sourcing_partner_referral(
            'qima',
            env={
                **enabled_env,
                registry.SWITCH_AFFILIATE_ENABLED: 'on',
                'CJ_AFFILIATE_QIMA_ID': 'g2c_qima_001',
            },
            locale='en',
            hub_id='yiwu',
        )
        self.assertTrue(ref_on['affiliate_active'])
        self.assertIn('ref=g2c_qima_001', ref_on['destination_url'])
        self.assertFalse(ref_on['g2c_endorsement'])

        with self.assertRaises(SourcingProError):
            build_sourcing_partner_referral('unknown_qc', env={})

    def test_sourcing_pro_http_routes_fail_closed_and_channel_isolated(self):
        env_closed: dict[str, str] = {}
        app_closed = create_commerce_app(CommerceServices(
            env_provider=lambda: env_closed,
            auth_verifier=lambda _req: CallerIdentity(user_id='buyer-http-1'),
            clock=lambda: NOW,
        ))
        client = TestClient(app_closed)

        r_cat = client.get('/v1/commerce/sourcing-pro/catalog', params={'surface': 'ios_native', 'locale': 'de'})
        self.assertEqual(r_cat.status_code, 200)
        cat = r_cat.json()
        self.assertFalse(cat['enabled'])
        self.assertEqual(len(cat['plans']), 2)
        self.assertEqual(len(cat['hubs']), 4)
        # iOS surface NEVER exposes supported_web_rails or web checkout steering
        for plan in cat['plans']:
            self.assertEqual(plan['channel'], 'apple_iap')
            self.assertNotIn('supported_web_rails', plan)

        r_web = client.get('/v1/commerce/sourcing-pro/catalog', params={'surface': 'web_checkout', 'locale': 'en'})
        self.assertEqual(r_web.status_code, 200)
        for plan in r_web.json()['plans']:
            self.assertEqual(plan['channel'], 'web_checkout')
            self.assertEqual(plan['supported_web_rails'], ['airwallex_hk', 'stripe_hk'])

        # Sample shipping estimate fails closed (503) when off
        r_ship = client.post('/v1/commerce/sourcing-pro/sample-shipping/estimate', json={
            'origin_city': 'Yiwu',
            'destination_country': 'US',
            'weight_kg': 3.2,
            'sample_category': 'home_organizers',
            'item_description': 'Foldable storage boxes',
            'declared_value_minor': 8000,
        })
        self.assertEqual(r_ship.status_code, 503)

        # Counterfeit item description rejected with 400
        r_bad = client.post('/v1/commerce/sourcing-pro/sample-shipping/estimate', json={
            'origin_city': 'Guangzhou',
            'destination_country': 'US',
            'weight_kg': 1.0,
            'sample_category': '高仿包',
            'item_description': 'Replica designer handbag',
            'declared_value_minor': 5000,
        })
        self.assertEqual(r_bad.status_code, 400)
        self.assertEqual(r_bad.json()['detail'], 'sourcing_compliance_rejected')


class ResidualPolishAndGermanParityTests(unittest.TestCase):
    def test_readiness_240h_transit_supports_german_without_english_fallback(self):
        self.assertIn('de', SUPPORTED_READINESS_LOCALES)
        for origin, nxt, expected_verdict in (
            (None, 'JP', 'incomplete'),
            ('CN', 'DE', 'invalid_mainland_endpoint'),
            ('DE', 'Germany', 'blocked_same_origin_return'),
            ('DE', 'HK', 'valid_third_region'),
        ):
            de_res = validate_transit_240h_route(origin, nxt, locale='de')
            en_res = validate_transit_240h_route(origin, nxt, locale='en')
            self.assertEqual(de_res['verdict'], expected_verdict)
            self.assertNotEqual(de_res['headline'], en_res['headline'])
            self.assertNotEqual(de_res['disclaimer'], en_res['disclaimer'])

    def test_german_memory_command_verb_bracket_and_ob_clause_polish(self):
        # Review-PR3731 P2 #1: standard German verb bracket "Was hast du dir über mich gemerkt?"
        for phrase in (
            'Was hast du dir über mich gemerkt?',
            'Was hast du über mich gemerkt?',
            'Was hast du über mich gespeichert?',
            'Was hast du dir gemerkt über mich?',
        ):
            cmd = lio_memory_commands.classify(phrase, locale='de')
            self.assertIsNotNone(cmd, phrase)
            self.assertEqual(cmd.kind, 'list', phrase)
            self.assertEqual(cmd.locale, 'de', phrase)

        # Review-PR3731 P2 #2: German `_VOUCH_CLAUSE_I18N['de']` must not split on `, ob`
        for safe in (
            'Ich kann nicht garantieren, ob es ohne Erdnüsse ist.',
            'Wir können nicht garantieren, ob das Gericht völlig sicher ist.',
            'Ich kann nicht garantieren, dass es ohne Nüsse ist.',
        ):
            self.assertFalse(lio_safety._vouches_i18n(safe, 'de'), f'False positive on safe German ob/dass clause: {safe}')

        # Still catches real German vouching!
        self.assertTrue(lio_safety._vouches_i18n('Das Gericht ist garantiert ohne Erdnüsse.', 'de'))

    def test_r1_p1_7_capability_registry_sourcing_affiliates_cannot_bypass_sourcing_pro_switch(self) -> None:
        cap = registry.CapabilityRegistry()
        for supplier, product in (
            ('qima_affiliate', 'sourcing_inspection'),
            ('sgs_affiliate', 'sourcing_inspection'),
            ('freightos_affiliate', 'sourcing_freight'),
            ('flexport_affiliate', 'sourcing_freight'),
        ):
            # Only affiliate=on, sourcing_pro=off -> MUST fail closed!
            aff_only = registry.CommerceSwitches.from_env({
                registry.SWITCH_ENABLED: 'on',
                registry.SWITCH_AFFILIATE_ENABLED: 'on',
                registry.SWITCH_SOURCING_PRO_ENABLED: 'off',
                registry.SWITCH_SUPPLIERS_ENABLED: supplier,
            })
            self.assertFalse(
                aff_only.new_sales_allowed(supplier, product, is_affiliate=True),
                f'{supplier}/{product} bypassed CJ_COMMERCE_SOURCING_PRO_ENABLED=off',
            )
            self.assertFalse(
                cap.is_action_allowed(
                    supplier=supplier,
                    product=product,
                    channel='in_app_safari',
                    legal_entity='HK',
                    action='affiliate_redirect',
                    switches=aff_only,
                ),
            )
            # Both affiliate=on AND sourcing_pro=on -> allowed!
            both_on = registry.CommerceSwitches.from_env({
                registry.SWITCH_ENABLED: 'on',
                registry.SWITCH_AFFILIATE_ENABLED: 'on',
                registry.SWITCH_SOURCING_PRO_ENABLED: 'on',
                registry.SWITCH_SUPPLIERS_ENABLED: supplier,
            })
            self.assertTrue(both_on.new_sales_allowed(supplier, product, is_affiliate=True))
            self.assertTrue(
                cap.is_action_allowed(
                    supplier=supplier,
                    product=product,
                    channel='in_app_safari',
                    legal_entity='HK',
                    action='affiliate_redirect',
                    switches=both_on,
                ),
            )

        # Preserve SP-P1-4: travel L1 affiliate still works with affiliate=on and transport=off.
        travel_aff = registry.CommerceSwitches.from_env({
            registry.SWITCH_ENABLED: 'on',
            registry.SWITCH_AFFILIATE_ENABLED: 'on',
            registry.SWITCH_TRANSPORT_ENABLED: 'off',
            registry.SWITCH_SUPPLIERS_ENABLED: 'tripcom_affiliate',
        })
        self.assertTrue(travel_aff.new_sales_allowed('tripcom_affiliate', 'flight', is_affiliate=True))

    def test_r1_p1_6_and_p2_http_hardening_no_reflection_cache_control_502_and_es_transit(self) -> None:
        from cj_api.commerce.suppliers.esim.base import EsimSupplierError
        from cj_api.commerce.suppliers.logistics.sf_express import (
            LogisticsError,
            estimate_international_transit_days,
        )

        # P2: Spain transit days aligned with iOS catalog.
        self.assertEqual(estimate_international_transit_days('ES'), (5, 9))

        env = {
            registry.SWITCH_ENABLED: 'on',
            registry.SWITCH_SOURCING_PRO_ENABLED: 'on',
            registry.SWITCH_AFFILIATE_ENABLED: 'on',
            registry.SWITCH_LOGISTICS_ENABLED: 'on',
            registry.SWITCH_SUPPLIERS_ENABLED: 'sf_international,qima_affiliate',
        }

        class _BoomSfAdapter:
            def __init__(self, exc: Exception) -> None:
                self._exc = exc

            def quote_international_parcel(self, _req: object) -> object:
                raise self._exc

        for boom_exc in (LogisticsError('sf_upstream_503'), EsimSupplierError('upstream_timeout')):
            services = CommerceServices(
                env_provider=lambda: env,
                auth_verifier=lambda _req: CallerIdentity(user_id='buyer_r1'),
                logistics_adapters={'sf_international': _BoomSfAdapter(boom_exc)},
            )
            client = TestClient(create_commerce_app(services))
            resp_502 = client.post(
                '/v1/commerce/sourcing-pro/sample-shipping/estimate',
                json={
                    'origin_city': 'Guangzhou',
                    'destination_country': 'ES',
                    'weight_kg': 1.5,
                    'sample_category': 'textile',
                    'item_description': 'Cotton swatches',
                    'declared_value_minor': 5000,
                },
            )
            self.assertEqual(resp_502.status_code, 502)
            self.assertEqual(resp_502.json()['detail'], 'logistics_supplier_unavailable')

        services_ok = CommerceServices(
            env_provider=lambda: env,
            auth_verifier=lambda _req: CallerIdentity(user_id='buyer_r1'),
        )
        client_ok = TestClient(create_commerce_app(services_ok))

        # Cache-Control: private, no-store on all 3 authenticated routes.
        r_cat = client_ok.get('/v1/commerce/sourcing-pro/catalog?surface=ios_native&locale=de')
        self.assertEqual(r_cat.status_code, 200)
        self.assertEqual(r_cat.headers.get('cache-control'), 'private, no-store')

        r_ref = client_ok.post(
            '/v1/commerce/sourcing-pro/partner-referrals',
            json={'partner_id': 'qima', 'hub_id': 'guangzhou', 'locale': 'de'},
        )
        self.assertEqual(r_ref.status_code, 200)
        self.assertEqual(r_ref.headers.get('cache-control'), 'private, no-store')

        r_est = client_ok.post(
            '/v1/commerce/sourcing-pro/sample-shipping/estimate',
            json={
                'origin_city': 'Shenzhen',
                'destination_country': 'ES',
                'weight_kg': 2.0,
                'sample_category': 'electronics',
                'item_description': 'LED controller board',
                'declared_value_minor': 8000,
            },
        )
        self.assertEqual(r_est.status_code, 200)
        self.assertEqual(r_est.headers.get('cache-control'), 'private, no-store')

        # Unbounded declared_value_minor rejected at validation layer (422).
        r_huge = client_ok.post(
            '/v1/commerce/sourcing-pro/sample-shipping/estimate',
            json={
                'origin_city': 'Shenzhen',
                'destination_country': 'US',
                'weight_kg': 2.0,
                'sample_category': 'electronics',
                'item_description': 'LED board',
                'declared_value_minor': 999_999_999,
            },
        )
        self.assertEqual(r_huge.status_code, 422)

        # partner_id MUST NOT be reflected in error detail!
        r_bad_partner = client_ok.post(
            '/v1/commerce/sourcing-pro/partner-referrals',
            json={'partner_id': '<script>evil</script>', 'hub_id': 'yiwu'},
        )
        self.assertEqual(r_bad_partner.status_code, 400)
        self.assertEqual(r_bad_partner.json()['detail'], 'unknown_sourcing_partner')
        self.assertNotIn('script', r_bad_partner.text.lower())

        # Invalid hub_id rejected with fixed code.
        r_bad_hub = client_ok.post(
            '/v1/commerce/sourcing-pro/partner-referrals',
            json={'partner_id': 'qima', 'hub_id': 'mars_city'},
        )
        self.assertEqual(r_bad_hub.status_code, 400)
        self.assertEqual(r_bad_hub.json()['detail'], 'invalid_sourcing_hub')

        # Sensitive data (e.g. passport number) inside hub_id rejected via PII guard!
        r_pii_hub = client_ok.post(
            '/v1/commerce/sourcing-pro/partner-referrals',
            json={'partner_id': 'qima', 'hub_id': 'passport E12345678'},
        )
        self.assertEqual(r_pii_hub.status_code, 400)
        self.assertEqual(r_pii_hub.json()['detail'], 'prohibited_sensitive_data')


if __name__ == '__main__':
    unittest.main()
