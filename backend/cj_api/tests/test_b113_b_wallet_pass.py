"""Build 113-B (#2969): Comprehensive tests for Zero-PII Apple Wallet (.pkpass) 4-Card Survival Kit."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import io
import json
import unittest
import zipfile

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID

from cj_api import wallet_pass as wp
from cj_api.i18n_locales import SUPPORTED_LOCALES


def _generate_self_signed_test_cert() -> tuple[bytes, bytes]:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    subject = issuer = x509.Name([
        x509.NameAttribute(NameOID.COMMON_NAME, 'Go2China Wallet Test Signer'),
        x509.NameAttribute(NameOID.ORGANIZATION_NAME, 'Go2China'),
    ])
    now = datetime.now(timezone.utc)
    cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(issuer)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(days=1))
        .not_valid_after(now + timedelta(days=30))
        .sign(key, hashes.SHA256())
    )
    cert_pem = cert.public_bytes(serialization.Encoding.PEM)
    key_pem = key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )
    return cert_pem, key_pem


class TestB113BWalletPass(unittest.TestCase):
    def test_feature_switch_fails_closed_by_default_and_on_invalid_values(self):
        self.assertFalse(wp.is_wallet_pass_enabled({}))
        self.assertFalse(wp.is_wallet_pass_enabled({'CJ_WALLET_PASS_ENABLED': 'off'}))
        self.assertFalse(wp.is_wallet_pass_enabled({'CJ_WALLET_PASS_ENABLED': 'true'}))
        self.assertFalse(wp.is_wallet_pass_enabled({'CJ_WALLET_PASS_ENABLED': '1'}))
        self.assertFalse(wp.is_wallet_pass_enabled({'CJ_WALLET_PASS_ENABLED': 'yes'}))
        self.assertTrue(wp.is_wallet_pass_enabled({'CJ_WALLET_PASS_ENABLED': 'on'}))
        self.assertTrue(wp.is_wallet_pass_enabled({'CJ_WALLET_PASS_ENABLED': ' ON '}))

        with self.assertRaises(wp.WalletPassDisabledError):
            wp.require_wallet_pass_enabled({})

        with self.assertRaises(wp.WalletPassDisabledError):
            wp.build_survival_wallet_kit(
                hotel_name_zh='北京王府井希尔顿酒店',
                hotel_address_zh='北京市东城区王府井东街8号',
                env={},
            )

        sample_card = wp.build_hotel_taxi_card(
            hotel_name_zh='北京王府井希尔顿酒店',
            hotel_address_zh='北京市东城区王府井东街8号',
        )
        with self.assertRaises(wp.WalletPassDisabledError):
            wp.package_pkpass_bundle(sample_card, env={})

    def test_four_card_survival_kit_structure_and_eight_language_metadata(self):
        enabled = {'CJ_WALLET_PASS_ENABLED': 'on'}
        for locale in SUPPORTED_LOCALES:
            kit = wp.build_survival_wallet_kit(
                hotel_name_zh='北京王府井希尔顿酒店',
                hotel_address_zh='北京市东城区王府井东街8号',
                hub_code='PVG',
                terminal='T2',
                allergens=('peanut', 'shellfish'),
                dietary_rules=('halal',),
                severe_allergy_mode=True,
                embassy_country_code='DE',
                locale=locale,
                env=enabled,
            )
            self.assertEqual(kit['schema'], 'G2C-wallet-survival-kit.1')
            self.assertEqual(kit['locale'], locale)
            self.assertEqual(kit['card_count'], 4)
            self.assertEqual(tuple(kit['card_order']), wp.WALLET_CARD_ORDER)
            self.assertEqual(tuple(kit['supported_locales']), SUPPORTED_LOCALES)
            self.assertTrue(kit['zero_pii_verified'])
            self.assertTrue(kit['offline_ready'])

            by_kind = {c['card_kind']: c for c in kit['cards']}
            self.assertEqual(set(by_kind.keys()), set(wp.WALLET_CARD_ORDER))

            for kind, card in by_kind.items():
                self.assertEqual(set(card['titles_i18n'].keys()), set(SUPPORTED_LOCALES))
                self.assertEqual(set(card['subtitles_i18n'].keys()), set(SUPPORTED_LOCALES))
                self.assertTrue(card['title'].strip())
                self.assertTrue(card['subtitle'].strip())
                self.assertTrue(card['single_ack_verified'])
                wp.validate_brightface_single_ack(card['brightface_zh'], context=f'{kind}.{locale}')
                pass_json = card['pass_json']
                self.assertEqual(pass_json['formatVersion'], 1)
                self.assertEqual(pass_json['userInfo']['card_kind'], kind)
                self.assertTrue(pass_json['userInfo']['zero_pii_lockscreen_safe'])

            # Card 3 MUST include mandatory kitchen cross-contamination disclaimer in ZH + locale and 120.
            diet = by_kind['dietary_allergy']
            self.assertIn('交叉污染', diet['disclaimer_zh'])
            self.assertIn('120', diet['disclaimer_zh'])
            self.assertIn('120', diet['disclaimer_localized'])
            self.assertIn('花生、虾蟹贝类', diet['brightface_zh'])
            self.assertIn('清真', diet['brightface_zh'])

            # Card 4 MUST include official hotlines 110/120/12367 and verified DE embassy switchboard.
            sos = by_kind['emergency_sos']
            numbers = {h['number'] for h in sos['official_hotlines']}
            self.assertTrue({'110', '120', '119', '122', '12367', '12308'}.issubset(numbers))
            self.assertEqual(sos['verified_embassy']['switchboard'], '+861085329000')

    def test_can_closed_t1_rejected_and_active_t2_t3_supported(self):
        with self.assertRaises(wp.WalletPassError):
            wp.build_arrival_transit_card(hub_code='CAN', terminal='T1')
        t2 = wp.build_arrival_transit_card(hub_code='CAN', terminal='T2')
        t3 = wp.build_arrival_transit_card(hub_code='CAN', terminal='T3')
        self.assertIn('二号航站楼', t2['brightface_zh'])
        self.assertIn('三号航站楼', t3['brightface_zh'])

    def test_zero_tolerance_pii_interception_including_nfkc_and_zero_width_obfuscation(self):
        pii_vectors = [
            ('passport_plain', 'Passport No: E12345678'),
            ('passport_fullwidth', '护照号：Ｅ１２３４５６７８'),
            ('passport_zwsp', 'E1234\u200b5678'),
            ('cn_id', '110105199003071234'),
            ('cn_mobile', '+86 138-0013-8000'),
            ('cn_mobile_zwsp', '138\u200c0013\u200d8000'),
            ('us_phone', '(415) 555-0199'),
            ('email', 'traveler.alice@example.com'),
            ('room_en', 'Room 1208'),
            ('room_zh_label', '房号：808'),
            ('room_zh_suffix', '北京市朝阳区建国路88号1208室'),
            ('room_zh_floor', '12楼808'),
            ('room_de', 'Zimmer 305'),
            ('room_fr', 'Chambre 402'),
            ('room_fullwidth', 'Ｒｏｏｍ　１２０８'),
            ('order_pnr', 'Booking Ref: BK998877'),
            ('order_zh', '订单号：ORD20261230'),
            ('guest_name_en', 'Guest: Alice Johnson'),
            ('guest_name_title', 'Mr. John Smith'),
            ('guest_name_zh', '入住人：张三'),
            ('bank_card', '4532 0151 1283 0366'),
            ('cvv', 'CVV: 742'),
            ('iban', 'DE89370400440532013000'),
        ]
        for label, sample in pii_vectors:
            with self.subTest(vector=label):
                with self.assertRaises(wp.WalletPassPIIViolationError) as ctx:
                    wp.assert_zero_pii_pass_payload({'note': sample}, context='test')
                # Exception message must NEVER echo the secret value itself.
                self.assertNotIn(sample, str(ctx.exception))

        # Hotel taxi card MUST reject room numbers, guest names, order refs, phones, emails, passports.
        with self.assertRaises(wp.WalletPassPIIViolationError):
            wp.build_hotel_taxi_card(
                hotel_name_zh='北京王府井希尔顿酒店',
                hotel_address_zh='北京市东城区王府井东街8号 1208室',
            )
        with self.assertRaises(wp.WalletPassPIIViolationError):
            wp.build_hotel_taxi_card(
                hotel_name_zh='北京王府井希尔顿酒店',
                hotel_address_zh='北京市东城区王府井东街8号',
                extra_fields={'room_number': '1208'},
            )
        with self.assertRaises(wp.WalletPassPIIViolationError):
            wp.build_hotel_taxi_card(
                hotel_name_zh='北京王府井希尔顿酒店',
                hotel_address_zh='北京市东城区王府井东街8号',
                extra_fields={'guest_name': 'Alice'},
            )
        with self.assertRaises(wp.WalletPassPIIViolationError):
            wp.build_hotel_taxi_card(
                hotel_name_zh='北京王府井希尔顿酒店',
                hotel_address_zh='北京市东城区王府井东街8号',
                extra_fields={'order_id': 'ORD123456'},
            )
        # Explicit forbidden traveler name list blocks exact name leak even without label prefix.
        with self.assertRaises(wp.WalletPassPIIViolationError):
            wp.build_hotel_taxi_card(
                hotel_name_zh='王明希尔顿酒店',
                hotel_address_zh='北京市东城区王府井东街8号',
                forbidden_names=('王明',),
            )

        # Legitimate Chinese street numbers (e.g. 延安中路1218号) MUST NOT false-positive as room numbers.
        clean_hotel = wp.build_hotel_taxi_card(
            hotel_name_zh='上海静安香格里拉大酒店',
            hotel_address_zh='上海市静安区延安中路1218号',
        )
        self.assertIn('延安中路1218号', clean_hotel['brightface_zh'])

        # Arbitrary non-official phone number is STILL blocked even when allow_official_emergency_numbers=True.
        with self.assertRaises(wp.WalletPassPIIViolationError):
            wp.assert_zero_pii_pass_payload(
                {'note': '+861085313000 and +86 13912345678'},
                allow_official_emergency_numbers=True,
            )

    def test_single_greeting_and_single_thank_you_brightface_validation(self):
        # Valid single 您好 + single 谢谢 passes
        wp.validate_brightface_single_ack('师傅您好，请送我去北京王府井希尔顿酒店。谢谢！')

        # Missing greeting or double greeting fails
        with self.assertRaises(wp.WalletPassBrightFaceError):
            wp.validate_brightface_single_ack('请送我去北京王府井希尔顿酒店。谢谢！')
        with self.assertRaises(wp.WalletPassBrightFaceError):
            wp.validate_brightface_single_ack('您好，师傅您好，请送我去酒店。谢谢！')

        # Missing thanks or double thanks fails
        with self.assertRaises(wp.WalletPassBrightFaceError):
            wp.validate_brightface_single_ack('师傅您好，请送我去北京王府井希尔顿酒店。')
        with self.assertRaises(wp.WalletPassBrightFaceError):
            wp.validate_brightface_single_ack('师傅您好，请送我去酒店，谢谢，非常谢谢！')

        # Non-Chinese script leakage fails
        for bad in (
            '师傅您好，Hilton Hotel，谢谢！',
            '师傅您好，ありがとう，谢谢！',
            '师傅您好，안녕하세요，谢谢！',
            '师傅您好，Привет，谢谢！',
        ):
            with self.assertRaises(wp.WalletPassBrightFaceError):
                wp.validate_brightface_single_ack(bad)

    def test_unsigned_preview_packaging_and_controlled_pkcs7_signing(self):
        enabled = {'CJ_WALLET_PASS_ENABLED': 'on'}
        card = wp.build_hotel_taxi_card(
            hotel_name_zh='北京王府井希尔顿酒店',
            hotel_address_zh='北京市东城区王府井东街8号',
            locale='de',
        )

        # Unsigned preview degrades gracefully to BrightFace show card without fake signature.
        preview = wp.package_pkpass_bundle(card, signer=None, env=enabled, allow_unsigned_preview=True)
        self.assertFalse(preview.signed)
        self.assertFalse(preview.installable_in_apple_wallet)
        self.assertEqual(preview.bundle_format, 'unsigned_preview_bundle')
        self.assertEqual(preview.fallback_mode, 'brightface_show_card')
        verified_preview = wp.verify_pkpass_archive(preview.archive_bytes, require_signature=False)
        self.assertFalse(verified_preview['signed'])
        self.assertEqual(verified_preview['card_kind'], 'hotel_taxi')
        with self.assertRaises(wp.WalletPassError):
            wp.verify_pkpass_archive(preview.archive_bytes, require_signature=True)

        # Fail-closed when unsigned preview is disallowed and no cert is configured.
        self.assertIsNone(wp.Pkcs7CertificatePassSigner.from_env({}))
        with self.assertRaises(wp.WalletPassSigningNotConfiguredError):
            wp.package_pkpass_bundle(card, signer=None, env=enabled, allow_unsigned_preview=False)

        # Controlled certificate signing produces valid PKCS#7 detached DER signature + verified manifest.
        cert_pem, key_pem = _generate_self_signed_test_cert()
        signer = wp.Pkcs7CertificatePassSigner(signer_cert_pem=cert_pem, signer_key_pem=key_pem)
        signed_pkg = wp.package_pkpass_bundle(card, signer=signer, env=enabled, allow_unsigned_preview=False)
        self.assertTrue(signed_pkg.signed)
        self.assertTrue(signed_pkg.installable_in_apple_wallet)
        self.assertEqual(signed_pkg.bundle_format, 'pkpass')
        self.assertEqual(signed_pkg.mime_type, wp.PKPASS_MIME_TYPE)
        self.assertEqual(signed_pkg.fallback_mode, 'apple_wallet')

        verified_signed = wp.verify_pkpass_archive(signed_pkg.archive_bytes, require_signature=True)
        self.assertTrue(verified_signed['signed'])
        self.assertGreaterEqual(verified_signed['manifest_count'], 4)

        # Tampering with pass.json inside the archive MUST fail SHA-1 manifest check.
        tampered_buf = io.BytesIO()
        with zipfile.ZipFile(io.BytesIO(signed_pkg.archive_bytes), 'r') as zin:
            with zipfile.ZipFile(tampered_buf, 'w', compression=zipfile.ZIP_DEFLATED) as zout:
                for info in zin.infolist():
                    data = zin.read(info.filename)
                    if info.filename == 'pass.json':
                        doc = json.loads(data.decode('utf-8'))
                        doc['logoText'] = 'Tampered'
                        data = json.dumps(doc).encode('utf-8')
                    zout.writestr(info, data)
        with self.assertRaises(wp.WalletPassError):
            wp.verify_pkpass_archive(tampered_buf.getvalue(), require_signature=True)


if __name__ == '__main__':
    unittest.main()
