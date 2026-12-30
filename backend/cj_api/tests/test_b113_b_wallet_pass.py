"""Build 113-B (#2969): Comprehensive & R1 adversarial tests for Zero-PII Apple Wallet (.pkpass) Survival Kit."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import io
import json
import stat
import unittest
import zipfile

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID

from cj_api import wallet_pass as wp
from cj_api.commerce.trip_pass import TripPassComplianceError
from cj_api.i18n_locales import SUPPORTED_LOCALES


def _generate_test_cert(
    *,
    cn: str = 'Go2China Wallet Test Signer',
    not_before: datetime | None = None,
    not_after: datetime | None = None,
) -> tuple[bytes, bytes]:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    subject = issuer = x509.Name([
        x509.NameAttribute(NameOID.COMMON_NAME, cn),
        x509.NameAttribute(NameOID.ORGANIZATION_NAME, 'Go2China'),
    ])
    now = datetime.now(timezone.utc)
    cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(issuer)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(not_before or (now - timedelta(days=1)))
        .not_valid_after(not_after or (now + timedelta(days=30)))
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
    def test_feature_switch_and_env_pass_identifiers_fail_closed(self):
        self.assertFalse(wp.is_wallet_pass_enabled({}))
        self.assertFalse(wp.is_wallet_pass_enabled({'CJ_WALLET_PASS_ENABLED': 'off'}))
        self.assertFalse(wp.is_wallet_pass_enabled({'CJ_WALLET_PASS_ENABLED': 'true'}))
        self.assertFalse(wp.is_wallet_pass_enabled({'CJ_WALLET_PASS_ENABLED': '1'}))
        self.assertTrue(wp.is_wallet_pass_enabled({'CJ_WALLET_PASS_ENABLED': 'on'}))

        with self.assertRaises(wp.WalletPassDisabledError):
            wp.require_wallet_pass_enabled({})

        # P1-2: CJ_WALLET_PASS_TYPE_ID and CJ_WALLET_TEAM_ID must be read and propagated from env.
        custom_env = {
            'CJ_WALLET_PASS_ENABLED': 'on',
            'CJ_WALLET_PASS_TYPE_ID': 'pass.space.go2china.prod',
            'CJ_WALLET_TEAM_ID': 'ABCD123456',
        }
        kit = wp.build_survival_wallet_kit(
            hotel_name_zh='北京王府井希尔顿酒店',
            hotel_address_zh='北京市东城区王府井东街8号',
            env=custom_env,
        )
        self.assertEqual(kit['pass_type_identifier'], 'pass.space.go2china.prod')
        self.assertEqual(kit['team_identifier'], 'ABCD123456')
        for card in kit['cards']:
            self.assertEqual(card['pass_json']['passTypeIdentifier'], 'pass.space.go2china.prod')
            self.assertEqual(card['pass_json']['teamIdentifier'], 'ABCD123456')

    def test_four_card_kit_structure_emergency_partition_and_eight_language_metadata(self):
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
            self.assertEqual(kit['card_count'], 4)
            self.assertEqual(tuple(kit['supported_locales']), SUPPORTED_LOCALES)
            by_kind = {c['card_kind']: c for c in kit['cards']}

            for kind, card in by_kind.items():
                self.assertEqual(set(card['titles_i18n'].keys()), set(SUPPORTED_LOCALES))
                self.assertEqual(set(card['subtitles_i18n'].keys()), set(SUPPORTED_LOCALES))
                wp.validate_brightface_single_ack(card['brightface_zh'], context=f'{kind}.{locale}')

            # P2-1: Allergy card front is concise; full BrightFace & disclaimer sit in backFields.
            diet = by_kind['dietary_allergy']
            front_primary = diet['pass_json']['generic']['primaryFields'][0]['value']
            self.assertIn('花生、虾蟹贝类', front_primary)
            self.assertLess(len(front_primary), 60)
            aux_val = diet['pass_json']['generic']['auxiliaryFields'][0]['value']
            self.assertIn('120', aux_val)
            self.assertIn('交叉污染', diet['disclaimer_zh'])
            self.assertIn('120', diet['disclaimer_localized'])

            # P0-3: Emergency SOS physically partitions 110/120/119/122 vs 12367/12308 + 8-lang boundary notice.
            sos = by_kind['emergency_sos']
            dispatch_nums = {h['number'] for h in sos['emergency_dispatch_hotlines']}
            inquiry_nums = {h['number'] for h in sos['immigration_consular_hotlines']}
            self.assertEqual(dispatch_nums, {'110', '120', '119', '122'})
            self.assertEqual(inquiry_nums, {'12367', '12308'})
            self.assertNotIn('12367', sos['brightface_zh'])
            self.assertIn('110', sos['brightface_zh'])
            self.assertIn('120', sos['brightface_zh'])
            self.assertEqual(set(sos['emergency_boundary_notice_i18n'].keys()), set(SUPPORTED_LOCALES))
            self.assertIn('12367', sos['disclaimer_localized'])
            self.assertEqual(sos['verified_embassy']['switchboard'], '+861085329000')

    def test_p0_1_adversarial_pii_bypasses_and_zero_false_positive_keys(self):
        # 1. Legitimate non-PII keys containing "tel" or "pan" substrings MUST NOT false-positive!
        wp.assert_zero_pii_pass_payload({
            'hotel_name': '北京王府井希尔顿酒店',
            'hotel_address_zh': '北京市东城区王府井东街8号',
            'panel_id': 'panel_arrival',
            'company': 'Go2China',
            'span_days': 5,
            'expanded': True,
        })
        # Genuine PII keys STILL fail closed.
        for bad_key in ('tel', 'user_tel', 'pan', 'card_pan', 'room_no', 'hotel_room', 'guest_name', 'order_id'):
            with self.subTest(bad_key=bad_key):
                with self.assertRaises(wp.WalletPassPIIViolationError):
                    wp.assert_zero_pii_pass_payload({bad_key: 'safe'})

        # 2. Adversarial PII bypass vectors (homoglyphs, CGJ, variation selectors, passports, rooms, names, phones, IBAN).
        adversarial_vectors = [
            ('passport_us_unlabeled', 'A12345678'),
            ('passport_de_unlabeled', 'C01X00T47'),
            ('passport_reisepass', 'Reisepass C01X00T47'),
            ('passport_passeport', 'Passeport 12AB34567'),
            ('passport_digits_labeled', 'Passport No. 567891234'),
            ('passport_cyrillic_homoglyph', '\u041512345678'),  # Cyrillic Е + 8 digits
            ('passport_cgj_and_vs', 'E1234\u034f\ufe0f5678'),
            ('email_cyrillic_homoglyph', 'аlісе@ехаmрlе.соm'),
            ('email_spaced_compact', 'alice @ example.com'),
            ('room_reversed_en', '1208 Room'),
            ('room_reversed_suite', '1208 Suite'),
            ('room_zh_short_floor', '3楼5室'),
            ('room_zh_alpha_floor', '12楼A08室'),
            ('room_compact_spaced', 'R o o m 1 2 0 8'),
            ('booking_no_dot', 'Booking No. 88990011'),
            ('order_no_dot', 'Order No. ORD-202612'),
            ('confirmation_no_dot', 'Confirmation No. CNF8877'),
            ('booking_hash', 'Booking # AB1234'),
            ('pnr_dash', 'PNR - K7M9PQ'),
            ('pnr_space', 'PNR K7M9PQ'),
            ('order_zh_bianhao', '订单编号：2026123001'),
            ('booking_zh_confirm', '预订确认号：998877'),
            ('guest_no_dot_title', 'Mr John Smith'),
            ('guest_all_caps', 'MR JOHN SMITH'),
            ('guest_zh_spaced', '入住人：张 三'),
            ('phone_dotted', '138.0013.8000'),
            ('phone_intl_dotted', '+44.20.7946.0958'),
            ('phone_us_dotted', '415.555.0199'),
            ('iban_lowercase', 'de89370400440532013000'),
            ('iban_spaced_compact', 'DE89 3704 0044 0532 0130 00'),
        ]
        for label, sample in adversarial_vectors:
            with self.subTest(vector=label):
                with self.assertRaises(wp.WalletPassPIIViolationError) as ctx:
                    wp.assert_zero_pii_pass_payload({'note': sample}, context='adversarial')
                self.assertNotIn(sample, str(ctx.exception))

        # 3. Forbidden name match must also catch whitespace-separated obfuscation.
        with self.assertRaises(wp.WalletPassPIIViolationError):
            wp.assert_zero_pii_pass_payload({'note': '请找 王 明 先生'}, forbidden_names=('王明',))

        # 4. Embassy switchboard exemption must NOT allow spliced/adjacent digits to bypass phone detection!
        with self.assertRaises(wp.WalletPassPIIViolationError):
            wp.assert_zero_pii_pass_payload(
                {'note': '138+86108531300000138000'},
                allow_official_emergency_numbers=True,
            )
        with self.assertRaises(wp.WalletPassPIIViolationError):
            wp.assert_zero_pii_pass_payload(
                {'note': '+861085313000999'},
                allow_official_emergency_numbers=True,
            )

        # 5. Apple 3.1.1 steering bypasses using fullwidth / zero-width / Cyrillic homoglyphs MUST be blocked!
        for obfuscated_steer in (
            'ｇｏ２ｃｈｉｎａ．ｓｐａｃｅ／ｃｈｅｃｋｏｕｔ',
            'buy\u200b on web',
            'g\u043e2china.space/checkout',
        ):
            with self.assertRaises(TripPassComplianceError):
                wp.assert_zero_pii_pass_payload({'note': obfuscated_steer})

        # 6. Plain prose "official booking code" & real Chinese street addresses MUST NOT false-positive.
        wp.assert_zero_pii_pass_payload({
            'rule': 'Use official booking code on WeChat mini-program',
            'hotel_address_zh': '上海市静安区延安中路1218号',
        })

    def test_p0_4_brightface_positive_allowlist_blocks_arabic_greek_accented_latin(self):
        wp.validate_brightface_single_ack('师傅您好，请送我去北京王府井希尔顿酒店，地址：北京市东城区王府井东街8号。谢谢！')
        for bad in (
            '师傅您好，مرحبا，谢谢！',          # Arabic
            '师傅您好，Ελλάδα，谢谢！',         # Greek
            '师傅您好，café München，谢谢！',    # Accented Latin
            '师傅您好，Hilton，谢谢！',          # ASCII Latin
            '师傅您好，您好，酒店。谢谢！',       # Double greeting
            '师傅您好，酒店。谢谢，谢谢！',       # Double thanks
        ):
            with self.subTest(bad=bad):
                with self.assertRaises(wp.WalletPassBrightFaceError):
                    wp.validate_brightface_single_ack(bad)

    def test_p0_2_and_p1_2_archive_hardening_and_strict_pkcs7_signing(self):
        enabled = {'CJ_WALLET_PASS_ENABLED': 'on'}
        card = wp.build_hotel_taxi_card(
            hotel_name_zh='北京王府井希尔顿酒店',
            hotel_address_zh='北京市东城区王府井东街8号',
            locale='de',
        )

        # P1-2: Corrupt PEM raises WalletPassError without echoing private key text.
        with self.assertRaises(wp.WalletPassError) as ctx:
            wp.Pkcs7CertificatePassSigner(
                signer_cert_pem=b'NOT-A-CERT',
                signer_key_pem=b'SUPER-SECRET-KEY-BODY',
            )
        self.assertNotIn('SUPER-SECRET-KEY-BODY', str(ctx.exception))

        # P1-2: Mismatched cert & private key MUST fail closed!
        cert_a, key_a = _generate_test_cert(cn='Signer A')
        cert_b, key_b = _generate_test_cert(cn='Signer B')
        with self.assertRaises(wp.WalletPassError):
            wp.Pkcs7CertificatePassSigner(signer_cert_pem=cert_a, signer_key_pem=key_b)

        # P1-2: Expired certificate MUST fail closed!
        now = datetime.now(timezone.utc)
        exp_cert, exp_key = _generate_test_cert(
            cn='Expired Signer',
            not_before=now - timedelta(days=30),
            not_after=now - timedelta(days=1),
        )
        with self.assertRaises(wp.WalletPassError):
            wp.Pkcs7CertificatePassSigner(signer_cert_pem=exp_cert, signer_key_pem=exp_key)

        # P1-2: Signing WITHOUT WWDR sets signed=True, installable_in_apple_wallet=False.
        signer_no_wwdr = wp.Pkcs7CertificatePassSigner(signer_cert_pem=cert_a, signer_key_pem=key_a)
        pkg_no_wwdr = wp.package_pkpass_bundle(card, signer=signer_no_wwdr, env=enabled, allow_unsigned_preview=False)
        self.assertTrue(pkg_no_wwdr.signed)
        self.assertFalse(pkg_no_wwdr.has_wwdr_chain)
        self.assertFalse(pkg_no_wwdr.installable_in_apple_wallet)
        self.assertEqual(pkg_no_wwdr.fallback_mode, 'brightface_show_card')

        # Signing WITH WWDR sets signed=True, installable_in_apple_wallet=True.
        wwdr_cert, _ = _generate_test_cert(cn='Apple WWDR Test CA')
        signer_full = wp.Pkcs7CertificatePassSigner(
            signer_cert_pem=cert_a,
            signer_key_pem=key_a,
            wwdr_cert_pem=wwdr_cert,
        )
        pkg_full = wp.package_pkpass_bundle(card, signer=signer_full, env=enabled, allow_unsigned_preview=False)
        self.assertTrue(pkg_full.signed)
        self.assertTrue(pkg_full.has_wwdr_chain)
        self.assertTrue(pkg_full.installable_in_apple_wallet)
        self.assertEqual(pkg_full.fallback_mode, 'apple_wallet')
        verified = wp.verify_pkpass_archive(pkg_full.archive_bytes, require_signature=True, trusted_cert_pem=cert_a)
        self.assertGreaterEqual(verified['certificate_count'], 2)

        # Wrong trusted cert fails verification.
        with self.assertRaises(wp.WalletPassError):
            wp.verify_pkpass_archive(pkg_full.archive_bytes, require_signature=True, trusted_cert_pem=cert_b)

        # P0-2: 1-byte fake signature MUST be rejected!
        def _build_raw_zip(items: list[tuple[str | zipfile.ZipInfo, bytes]]) -> bytes:
            buf = io.BytesIO()
            with zipfile.ZipFile(buf, 'w', compression=zipfile.ZIP_DEFLATED) as zf:
                for name_or_info, data in items:
                    zf.writestr(name_or_info, data)
            return buf.getvalue()

        clean_pass = json.dumps(card['pass_json'], sort_keys=True).encode('utf-8')
        clean_manifest = json.dumps(wp.build_pkpass_manifest({'pass.json': clean_pass})).encode('utf-8')

        fake_sig_zip = _build_raw_zip([
            ('pass.json', clean_pass),
            ('manifest.json', clean_manifest),
            ('signature', b'\x01'),
        ])
        with self.assertRaises(wp.WalletPassError):
            wp.verify_pkpass_archive(fake_sig_zip, require_signature=True)

        # P0-2: Path traversal (`../evil.json`) rejected in both build_pkpass_manifest & verify_pkpass_archive!
        with self.assertRaises(wp.WalletPassError):
            wp.build_pkpass_manifest({'../evil.json': b'{}'})
        traversal_zip = _build_raw_zip([
            ('pass.json', clean_pass),
            ('manifest.json', clean_manifest),
            ('../evil.txt', b'pwn'),
        ])
        with self.assertRaises(wp.WalletPassError):
            wp.verify_pkpass_archive(traversal_zip)

        # P0-2: Janus duplicate `pass.json` rejected!
        janus_zip = _build_raw_zip([
            ('pass.json', clean_pass),
            ('pass.json', clean_pass),
            ('manifest.json', clean_manifest),
        ])
        with self.assertRaises(wp.WalletPassError):
            wp.verify_pkpass_archive(janus_zip)

        # P0-2: Unix symlink (`S_IFLNK`) rejected!
        sym_info = zipfile.ZipInfo('link.png')
        sym_info.external_attr = (stat.S_IFLNK | 0o777) << 16
        sym_zip = _build_raw_zip([
            ('pass.json', clean_pass),
            ('manifest.json', clean_manifest),
            (sym_info, b'/etc/passwd'),
        ])
        with self.assertRaises(wp.WalletPassError):
            wp.verify_pkpass_archive(sym_zip)

        # P0-2: Unhashed smuggled file rejected!
        smuggle_zip = _build_raw_zip([
            ('pass.json', clean_pass),
            ('manifest.json', clean_manifest),
            ('smuggled.txt', b'hidden'),
        ])
        with self.assertRaises(wp.WalletPassError):
            wp.verify_pkpass_archive(smuggle_zip)

        # P0-2: Reserved `manifest.json` inside manifest rejected!
        bad_manifest = json.dumps({
            'pass.json': wp.build_pkpass_manifest({'pass.json': clean_pass})['pass.json'],
            'manifest.json': '0' * 40,
        }).encode('utf-8')
        reserved_zip = _build_raw_zip([
            ('pass.json', clean_pass),
            ('manifest.json', bad_manifest),
        ])
        with self.assertRaises(wp.WalletPassError):
            wp.verify_pkpass_archive(reserved_zip)

        # P0-2: ZIP bomb (> 2 MiB uncompressed) rejected!
        bomb_data = b'A' * (wp.MAX_PKPASS_UNCOMPRESSED_BYTES + 1024)
        bomb_zip = _build_raw_zip([
            ('pass.json', clean_pass),
            ('big.bin', bomb_data),
            ('manifest.json', json.dumps(wp.build_pkpass_manifest({'pass.json': clean_pass, 'big.bin': bomb_data})).encode('utf-8')),
        ])
        with self.assertRaises(wp.WalletPassError):
            wp.verify_pkpass_archive(bomb_zip)

        # P0-2: Corrupt non-ZIP bytes convert cleanly to WalletPassError.
        with self.assertRaises(wp.WalletPassError):
            wp.verify_pkpass_archive(b'not a zip archive')


if __name__ == '__main__':
    unittest.main()
