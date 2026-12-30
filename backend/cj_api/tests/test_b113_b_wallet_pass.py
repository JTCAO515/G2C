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
from cryptography.hazmat.primitives.asymmetric import ec, rsa
from cryptography.hazmat.primitives.serialization import pkcs7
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


def _generate_test_ca_and_leaf(
    *,
    ca_cn: str = 'Apple WWDR Test CA',
    leaf_cn: str = 'Go2China Pass Signer',
    leaf_key_type: str = 'rsa',
    not_before: datetime | None = None,
    not_after: datetime | None = None,
) -> tuple[bytes, bytes, bytes, bytes]:
    """Generate a real CA certificate (BasicConstraints ca=True) and a leaf certificate signed by that CA."""
    now = datetime.now(timezone.utc)
    nb = not_before or (now - timedelta(days=1))
    na = not_after or (now + timedelta(days=30))

    ca_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    ca_name = x509.Name([
        x509.NameAttribute(NameOID.COMMON_NAME, ca_cn),
        x509.NameAttribute(NameOID.ORGANIZATION_NAME, 'Go2China Test CA'),
    ])
    ca_cert = (
        x509.CertificateBuilder()
        .subject_name(ca_name)
        .issuer_name(ca_name)
        .public_key(ca_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(nb)
        .not_valid_after(na)
        .add_extension(x509.BasicConstraints(ca=True, path_length=1), critical=True)
        .sign(ca_key, hashes.SHA256())
    )

    if leaf_key_type == 'ec':
        leaf_key = ec.generate_private_key(ec.SECP256R1())
    else:
        leaf_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    leaf_name = x509.Name([
        x509.NameAttribute(NameOID.COMMON_NAME, leaf_cn),
        x509.NameAttribute(NameOID.ORGANIZATION_NAME, 'Go2China'),
    ])
    leaf_cert = (
        x509.CertificateBuilder()
        .subject_name(leaf_name)
        .issuer_name(ca_name)
        .public_key(leaf_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(nb)
        .not_valid_after(na)
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .sign(ca_key, hashes.SHA256())
    )

    ca_cert_pem = ca_cert.public_bytes(serialization.Encoding.PEM)
    ca_key_pem = ca_key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )
    leaf_cert_pem = leaf_cert.public_bytes(serialization.Encoding.PEM)
    leaf_key_pem = leaf_key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )
    return ca_cert_pem, ca_key_pem, leaf_cert_pem, leaf_key_pem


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

        # P1-1: Signing WITH WWDR requires a real CA that issued the signing cert!
        bad_wwdr_cert, _ = _generate_test_cert(cn='Not A Real CA')
        with self.assertRaisesRegex(wp.WalletPassError, 'not a CA'):
            wp.Pkcs7CertificatePassSigner(
                signer_cert_pem=cert_a,
                signer_key_pem=key_a,
                wwdr_cert_pem=bad_wwdr_cert,
            )
        wwdr_cert, _, leaf_cert, leaf_key = _generate_test_ca_and_leaf(
            ca_cn='Apple WWDR Test CA',
            leaf_cn='Go2China Signed Leaf',
            leaf_key_type='rsa',
        )
        # Unrelated leaf cert issued by someone else MUST be rejected against WWDR CA.
        with self.assertRaisesRegex(wp.WalletPassError, 'issuer'):
            wp.Pkcs7CertificatePassSigner(
                signer_cert_pem=cert_a,
                signer_key_pem=key_a,
                wwdr_cert_pem=wwdr_cert,
            )
        signer_full = wp.Pkcs7CertificatePassSigner(
            signer_cert_pem=leaf_cert,
            signer_key_pem=leaf_key,
            wwdr_cert_pem=wwdr_cert,
        )
        pkg_full = wp.package_pkpass_bundle(card, signer=signer_full, env=enabled, allow_unsigned_preview=False)
        self.assertTrue(pkg_full.signed)
        self.assertTrue(pkg_full.has_wwdr_chain)
        self.assertTrue(pkg_full.installable_in_apple_wallet)
        self.assertEqual(pkg_full.fallback_mode, 'apple_wallet')
        verified = wp.verify_pkpass_archive(
            pkg_full.archive_bytes,
            require_signature=True,
            trusted_cert_pem=leaf_cert,
            trusted_wwdr_pem=wwdr_cert,
        )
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

    def test_redteam_audit7_real_cms_pkcs7_cryptographic_verification_and_tamper_rejection(self):
        """Audit #7 / §3.1: Real detached CMS/PKCS#7 cryptographic verification over exact manifest.json bytes."""
        enabled = {'CJ_WALLET_PASS_ENABLED': 'on'}
        card = wp.build_hotel_taxi_card(
            hotel_name_zh='北京王府井希尔顿酒店',
            hotel_address_zh='北京市东城区王府井东街8号',
            locale='en',
        )

        def _extract_zip(archive: bytes) -> dict[str, bytes]:
            with zipfile.ZipFile(io.BytesIO(archive), 'r') as zf:
                return {name: zf.read(name) for name in zf.namelist()}

        def _pack_zip(files: dict[str, bytes]) -> bytes:
            buf = io.BytesIO()
            with zipfile.ZipFile(buf, 'w', compression=zipfile.ZIP_DEFLATED) as zf:
                for name, data in sorted(files.items()):
                    zf.writestr(name, data)
            return buf.getvalue()

        # 1. Valid RSA and ECDSA certificates issued by a real WWDR test CA MUST PASS full verification.
        for key_type in ('rsa', 'ec'):
            with self.subTest(key_type=key_type):
                wwdr_pem, _, leaf_pem, leaf_key_pem = _generate_test_ca_and_leaf(
                    ca_cn=f'Apple WWDR {key_type.upper()} CA',
                    leaf_cn=f'Pass Signer {key_type.upper()}',
                    leaf_key_type=key_type,
                )
                signer = wp.Pkcs7CertificatePassSigner(
                    signer_cert_pem=leaf_pem,
                    signer_key_pem=leaf_key_pem,
                    wwdr_cert_pem=wwdr_pem,
                )
                pkg = wp.package_pkpass_bundle(card, signer=signer, env=enabled, allow_unsigned_preview=False)
                verified = wp.verify_pkpass_archive(
                    pkg.archive_bytes,
                    require_signature=True,
                    trusted_cert_pem=leaf_pem,
                    trusted_wwdr_pem=wwdr_pem,
                )
                self.assertTrue(verified['signed'])
                self.assertTrue(verified['signature_verified'])
                self.assertTrue(verified['wwdr_chain_verified'])

        # Use RSA CA+leaf archive for all red-team forgery & tampering vectors below.
        wwdr_pem, _, leaf_pem, leaf_key_pem = _generate_test_ca_and_leaf(
            ca_cn='Apple WWDR RedTeam CA',
            leaf_cn='Go2China Legit Pass Signer',
            leaf_key_type='rsa',
        )
        other_wwdr_pem, _, _, _ = _generate_test_ca_and_leaf(
            ca_cn='Rogue Unrelated CA',
            leaf_cn='Rogue Leaf',
            leaf_key_type='rsa',
        )
        legit_signer = wp.Pkcs7CertificatePassSigner(
            signer_cert_pem=leaf_pem,
            signer_key_pem=leaf_key_pem,
            wwdr_cert_pem=wwdr_pem,
        )
        legit_pkg = wp.package_pkpass_bundle(card, signer=legit_signer, env=enabled, allow_unsigned_preview=False)
        legit_entries = _extract_zip(legit_pkg.archive_bytes)

        # 2. Red-Team Vector A: Tamper pass.json (1 byte / changed text) AND recompute manifest.json,
        #    reusing the legitimate `signature` file -> MUST 100% FAIL (previously bypassed!).
        tampered_pass = legit_entries['pass.json'].replace(b'Go2China', b'EvilSite')
        self.assertNotEqual(tampered_pass, legit_entries['pass.json'])
        recomputed_files = {
            k: v for k, v in legit_entries.items() if k not in ('manifest.json', 'signature')
        }
        recomputed_files['pass.json'] = tampered_pass
        tampered_manifest = json.dumps(
            wp.build_pkpass_manifest(recomputed_files),
            sort_keys=True,
            separators=(',', ':'),
        ).encode('utf-8')
        replayed_sig_zip = _pack_zip({
            **recomputed_files,
            'manifest.json': tampered_manifest,
            'signature': legit_entries['signature'],
        })
        with self.assertRaisesRegex(wp.WalletPassError, 'messageDigest|tampered'):
            wp.verify_pkpass_archive(
                replayed_sig_zip,
                require_signature=True,
                trusted_cert_pem=leaf_pem,
                trusted_wwdr_pem=wwdr_pem,
            )

        # 3. Red-Team Vector B: Tamper 1 byte of manifest.json (append single trailing space — still valid JSON
        #    with identical SHA-1 hashes) while reusing legitimate `signature` -> MUST FAIL!
        whitespace_manifest_zip = _pack_zip({
            **legit_entries,
            'manifest.json': legit_entries['manifest.json'] + b' ',
        })
        with self.assertRaisesRegex(wp.WalletPassError, 'messageDigest|tampered'):
            wp.verify_pkpass_archive(
                whitespace_manifest_zip,
                require_signature=True,
                trusted_cert_pem=leaf_pem,
            )

        # 4. Red-Team Vector C: Tamper 1 byte of pass.json WITHOUT touching manifest.json -> MUST FAIL!
        raw_pass_tamper_zip = _pack_zip({
            **legit_entries,
            'pass.json': legit_entries['pass.json'] + b' ',
        })
        with self.assertRaisesRegex(wp.WalletPassError, 'SHA-1 manifest mismatch'):
            wp.verify_pkpass_archive(raw_pass_tamper_zip, require_signature=True, trusted_cert_pem=leaf_pem)

        # 5. Red-Team Vector D: Flip 1 bit in the cryptographic signature tail -> MUST FAIL!
        corrupted_sig = bytearray(legit_entries['signature'])
        corrupted_sig[-5] ^= 0x01
        bitflip_zip = _pack_zip({
            **legit_entries,
            'signature': bytes(corrupted_sig),
        })
        with self.assertRaises(wp.WalletPassError):
            wp.verify_pkpass_archive(bitflip_zip, require_signature=True, trusted_cert_pem=leaf_pem)

        # 6. Red-Team Vector E: Cert-bag stuffing attack — attacker signs tampered manifest with attacker's
        #    key and embeds the legitimate `trusted_cert_pem` as an extra certificate in the PKCS#7 bag!
        attacker_cert_pem, attacker_key_pem = _generate_test_cert(cn='Attacker Key')
        attacker_cert = x509.load_pem_x509_certificate(attacker_cert_pem)
        attacker_key = serialization.load_pem_private_key(attacker_key_pem, password=None)
        legit_cert_obj = x509.load_pem_x509_certificate(leaf_pem)
        stuffed_sig = (
            pkcs7.PKCS7SignatureBuilder()
            .set_data(tampered_manifest)
            .add_signer(attacker_cert, attacker_key, hashes.SHA256())
            .add_certificate(legit_cert_obj)  # Stuff trusted cert into PKCS#7 certificate bag!
            .sign(
                serialization.Encoding.DER,
                [pkcs7.PKCS7Options.DetachedSignature, pkcs7.PKCS7Options.Binary],
            )
        )
        stuffed_zip = _pack_zip({
            **recomputed_files,
            'manifest.json': tampered_manifest,
            'signature': stuffed_sig,
        })
        with self.assertRaisesRegex(wp.WalletPassError, 'verified signer certificate does not match'):
            wp.verify_pkpass_archive(
                stuffed_zip,
                require_signature=True,
                trusted_cert_pem=leaf_pem,
            )

        # 7. Red-Team Vector F: Unrelated WWDR CA anchor MUST fail chain verification!
        with self.assertRaisesRegex(wp.WalletPassError, 'WWDR CA'):
            wp.verify_pkpass_archive(
                legit_pkg.archive_bytes,
                require_signature=True,
                trusted_cert_pem=leaf_pem,
                trusted_wwdr_pem=other_wwdr_pem,
            )

        # 8. Red-Team Vector G: Non-CA certificate passed as trusted_wwdr_pem MUST fail!
        with self.assertRaisesRegex(wp.WalletPassError, 'not a CA'):
            wp.verify_pkpass_archive(
                legit_pkg.archive_bytes,
                require_signature=True,
                trusted_wwdr_pem=leaf_pem,
            )

        # 9. Red-Team Vector H: Expired signer certificate at verification time `now` MUST fail!
        future_now = datetime.now(timezone.utc) + timedelta(days=365)
        with self.assertRaisesRegex(wp.WalletPassError, 'expired'):
            wp.verify_pkpass_archive(
                legit_pkg.archive_bytes,
                require_signature=True,
                trusted_cert_pem=leaf_pem,
                now=future_now,
            )

        # 10. Red-Team Vector I: Attached (non-detached) PKCS#7 signature MUST be rejected fail-closed!
        attached_sig = (
            pkcs7.PKCS7SignatureBuilder()
            .set_data(legit_entries['manifest.json'])
            .add_signer(legit_cert_obj, serialization.load_pem_private_key(leaf_key_pem, password=None), hashes.SHA256())
            .sign(
                serialization.Encoding.DER,
                [pkcs7.PKCS7Options.Binary],  # Missing DetachedSignature!
            )
        )
        attached_zip = _pack_zip({
            **legit_entries,
            'signature': attached_sig,
        })
        with self.assertRaisesRegex(wp.WalletPassError, 'attached eContent forbidden'):
            wp.verify_pkpass_archive(attached_zip, require_signature=True, trusted_cert_pem=leaf_pem)

        # 11. Red-Team Vector J: Trailing garbage bytes after valid DER signature MUST be rejected!
        trailing_zip = _pack_zip({
            **legit_entries,
            'signature': legit_entries['signature'] + b'\x00\x01',
        })
        with self.assertRaises(wp.WalletPassError):
            wp.verify_pkpass_archive(trailing_zip, require_signature=True, trusted_cert_pem=leaf_pem)

    def test_r1_ca_path_length_embedded_non_ca_cms_v3_ski_multi_signer_and_oid_vlq(self):
        """R1 P1-1, P1-2, P2-1 cryptographic hardening regression tests."""
        import hashlib
        import warnings
        from cryptography.hazmat.primitives.asymmetric import padding as asym_padding

        def _der_len(n: int) -> bytes:
            if n < 0x80:
                return bytes([n])
            raw = n.to_bytes((n.bit_length() + 7) // 8, 'big')
            return bytes([0x80 | len(raw)]) + raw

        def _der_tlv(tag: int, val: bytes) -> bytes:
            return bytes([tag]) + _der_len(len(val)) + val

        def _der_int(v: int) -> bytes:
            if v == 0:
                return _der_tlv(0x02, b'\x00')
            b = v.to_bytes((v.bit_length() + 8) // 8, 'big', signed=True)
            return _der_tlv(0x02, b)

        now = datetime.now(timezone.utc)
        nb, na = now - timedelta(days=1), now + timedelta(days=30)
        manifest_bytes = b'{"pass.json":"0123456789abcdef0123456789abcdef01234567"}'

        def _make_cert(cn: str, *, issuer_cert=None, issuer_key=None, ca: bool = False, path_length=None, add_ski: bool = False):
            key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
            subj = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, cn)])
            builder = (
                x509.CertificateBuilder()
                .subject_name(subj)
                .issuer_name(issuer_cert.subject if issuer_cert else subj)
                .public_key(key.public_key())
                .serial_number(x509.random_serial_number())
                .not_valid_before(nb)
                .not_valid_after(na)
                .add_extension(x509.BasicConstraints(ca=ca, path_length=path_length), critical=True)
            )
            if add_ski:
                builder = builder.add_extension(
                    x509.SubjectKeyIdentifier.from_public_key(key.public_key()),
                    critical=False,
                )
            cert = builder.sign(issuer_key or key, hashes.SHA256())
            return cert, key

        # P2-1b: X.690 §8.19 multi-byte VLQ first subidentifier decoding (2.999.3 -> 80+999=1079 -> 0x88 0x37).
        self.assertEqual(wp._decode_der_oid(bytes([0x88, 0x37, 0x03])), '2.999.3')
        self.assertEqual(wp._decode_der_oid(bytes([0x2A, 0x86, 0x48, 0x86, 0xF7, 0x0D, 0x01, 0x07, 0x02])), '1.2.840.113549.1.7.2')

        # P1-1a: Without trusted_wwdr_pem, embedded non-CA issuer (ca=False) MUST fail closed!
        fake_issuer_cert, fake_issuer_key = _make_cert('Non-CA Leaf Acting As Issuer', ca=False)
        child_cert, child_key = _make_cert('Spoofed Child', issuer_cert=fake_issuer_cert, issuer_key=fake_issuer_key, ca=False)
        sig_non_ca = (
            pkcs7.PKCS7SignatureBuilder()
            .set_data(manifest_bytes)
            .add_signer(child_cert, child_key, hashes.SHA256())
            .add_certificate(fake_issuer_cert)
            .sign(serialization.Encoding.DER, [pkcs7.PKCS7Options.DetachedSignature, pkcs7.PKCS7Options.Binary])
        )
        with self.assertRaisesRegex(wp.WalletPassError, 'CA constraint|signature verification'):
            wp._validate_der_pkcs7_signature(sig_non_ca, manifest_bytes=manifest_bytes)

        # P1-1b: BasicConstraints.path_length enforcement on 2-hop chains!
        # Case 1: root(path_length=0) -> intermediate(ca=True) -> leaf MUST FAIL!
        root0_cert, root0_key = _make_cert('Root PathLen 0', ca=True, path_length=0)
        inter0_cert, inter0_key = _make_cert('Intermediate Under PathLen0', issuer_cert=root0_cert, issuer_key=root0_key, ca=True, path_length=0)
        leaf0_cert, leaf0_key = _make_cert('Leaf Under PathLen0', issuer_cert=inter0_cert, issuer_key=inter0_key, ca=False)
        sig_pathlen0 = (
            pkcs7.PKCS7SignatureBuilder()
            .set_data(manifest_bytes)
            .add_signer(leaf0_cert, leaf0_key, hashes.SHA256())
            .add_certificate(inter0_cert)
            .sign(serialization.Encoding.DER, [pkcs7.PKCS7Options.DetachedSignature, pkcs7.PKCS7Options.Binary])
        )
        with self.assertRaisesRegex(wp.WalletPassError, 'path_length'):
            wp._validate_der_pkcs7_signature(
                sig_pathlen0,
                manifest_bytes=manifest_bytes,
                trusted_wwdr_pem=root0_cert.public_bytes(serialization.Encoding.PEM),
            )

        # Case 2: root(path_length=1) -> intermediate(ca=True, path_length=0) -> leaf MUST PASS!
        root1_cert, root1_key = _make_cert('Root PathLen 1', ca=True, path_length=1)
        inter1_cert, inter1_key = _make_cert('Intermediate Under PathLen1', issuer_cert=root1_cert, issuer_key=root1_key, ca=True, path_length=0)
        leaf1_cert, leaf1_key = _make_cert('Leaf Under PathLen1', issuer_cert=inter1_cert, issuer_key=inter1_key, ca=False)
        sig_pathlen1 = (
            pkcs7.PKCS7SignatureBuilder()
            .set_data(manifest_bytes)
            .add_signer(leaf1_cert, leaf1_key, hashes.SHA256())
            .add_certificate(inter1_cert)
            .sign(serialization.Encoding.DER, [pkcs7.PKCS7Options.DetachedSignature, pkcs7.PKCS7Options.Binary])
        )
        certs_ok = wp._validate_der_pkcs7_signature(
            sig_pathlen1,
            manifest_bytes=manifest_bytes,
            trusted_cert_pem=leaf1_cert.public_bytes(serialization.Encoding.PEM),
            trusted_wwdr_pem=root1_cert.public_bytes(serialization.Encoding.PEM),
        )
        self.assertEqual(len(certs_ok), 2)

        # P2-1c: Multi-signer piggybacking attack (`multi_signer_selfsigned_attacker_no_wwdr`) MUST FAIL!
        attacker_cert, attacker_key = _make_cert('Self-Signed Attacker', ca=False)
        multi_sig = (
            pkcs7.PKCS7SignatureBuilder()
            .set_data(manifest_bytes)
            .add_signer(leaf1_cert, leaf1_key, hashes.SHA256())
            .add_signer(attacker_cert, attacker_key, hashes.SHA256())
            .sign(serialization.Encoding.DER, [pkcs7.PKCS7Options.DetachedSignature, pkcs7.PKCS7Options.Binary])
        )
        with self.assertRaisesRegex(wp.WalletPassError, 'exactly one SignerInfo'):
            wp._validate_der_pkcs7_signature(
                multi_sig,
                manifest_bytes=manifest_bytes,
                trusted_cert_pem=leaf1_cert.public_bytes(serialization.Encoding.PEM),
            )

        # P1-2 & P2-1a: Real CMS v3 `-keyid` (SubjectKeyIdentifier) detached SignedData parsed directly via DER
        # with ZERO cryptography BER UserWarnings, AND invalid SignedData.version=2 rejected!
        ski_ca_cert, ski_ca_key = _make_cert('SKI Root CA', ca=True, path_length=0, add_ski=True)
        ski_leaf_cert, ski_leaf_key = _make_cert('SKI Leaf', issuer_cert=ski_ca_cert, issuer_key=ski_ca_key, ca=False, add_ski=True)
        leaf_ski = ski_leaf_cert.extensions.get_extension_for_class(x509.SubjectKeyIdentifier).value.digest

        oid_signed_data = _der_tlv(0x06, bytes([0x2A, 0x86, 0x48, 0x86, 0xF7, 0x0D, 0x01, 0x07, 0x02]))
        oid_data = _der_tlv(0x06, bytes([0x2A, 0x86, 0x48, 0x86, 0xF7, 0x0D, 0x01, 0x07, 0x01]))
        oid_sha256 = _der_tlv(0x06, bytes([0x60, 0x86, 0x48, 0x01, 0x65, 0x03, 0x04, 0x02, 0x01]))
        oid_rsa = _der_tlv(0x06, bytes([0x2A, 0x86, 0x48, 0x86, 0xF7, 0x0D, 0x01, 0x01, 0x01]))
        oid_ct = _der_tlv(0x06, bytes([0x2A, 0x86, 0x48, 0x86, 0xF7, 0x0D, 0x01, 0x09, 0x03]))
        oid_md = _der_tlv(0x06, bytes([0x2A, 0x86, 0x48, 0x86, 0xF7, 0x0D, 0x01, 0x09, 0x04]))
        alg_sha256 = _der_tlv(0x30, oid_sha256 + _der_tlv(0x05, b''))
        alg_rsa = _der_tlv(0x30, oid_rsa + _der_tlv(0x05, b''))

        attr_ct = _der_tlv(0x30, oid_ct + _der_tlv(0x31, oid_data))
        attr_md = _der_tlv(0x30, oid_md + _der_tlv(0x31, _der_tlv(0x04, hashlib.sha256(manifest_bytes).digest())))
        attrs_sorted = b''.join(sorted([attr_ct, attr_md]))
        signed_attrs_set = _der_tlv(0x31, attrs_sorted)
        signed_attrs_implicit = _der_tlv(0xA0, attrs_sorted)
        raw_sig = ski_leaf_key.sign(signed_attrs_set, asym_padding.PKCS1v15(), hashes.SHA256())

        signer_info_v3 = _der_tlv(
            0x30,
            _der_int(3)
            + _der_tlv(0x80, leaf_ski)
            + alg_sha256
            + signed_attrs_implicit
            + alg_rsa
            + _der_tlv(0x04, raw_sig),
        )
        certs_bag = _der_tlv(
            0xA0,
            ski_leaf_cert.public_bytes(serialization.Encoding.DER)
            + ski_ca_cert.public_bytes(serialization.Encoding.DER),
        )

        def _build_cms_v3(sd_ver: int) -> bytes:
            sd = _der_tlv(
                0x30,
                _der_int(sd_ver)
                + _der_tlv(0x31, alg_sha256)
                + _der_tlv(0x30, oid_data)
                + certs_bag
                + _der_tlv(0x31, signer_info_v3),
            )
            return _der_tlv(0x30, oid_signed_data + _der_tlv(0xA0, sd))

        cms_v3_valid = _build_cms_v3(3)
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter('always')
            v3_certs = wp._validate_der_pkcs7_signature(
                cms_v3_valid,
                manifest_bytes=manifest_bytes,
                trusted_cert_pem=ski_leaf_cert.public_bytes(serialization.Encoding.PEM),
                trusted_wwdr_pem=ski_ca_cert.public_bytes(serialization.Encoding.PEM),
            )
        self.assertEqual(len(v3_certs), 2)
        self.assertEqual([w for w in caught if issubclass(w.category, UserWarning)], [])

        # Invalid SignedData.version=2 MUST fail closed!
        with self.assertRaisesRegex(wp.WalletPassError, 'unsupported PKCS#7 SignedData version'):
            wp._validate_der_pkcs7_signature(_build_cms_v3(2), manifest_bytes=manifest_bytes)


if __name__ == '__main__':
    unittest.main()
