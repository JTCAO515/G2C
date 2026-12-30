"""Unit tests for scripts/check_8lang_parity.py (Refs #3645 / B110-7)."""
import unittest

from scripts import check_8lang_parity as gate


class Check8LangParityTests(unittest.TestCase):
    def test_scan_binary_text_leaks_catches_non_debug_and_ignores_debug_and_comments(self):
        sample = """
        struct Example {
            func ok(_ language: LioLanguage) -> String {
                language.pick(en: "A", zh: "甲", fr: "A", ja: "A", ru: "A", es: "A", ko: "A", de: "A")
            }
            // language.text("commented", "注释")
            #if DEBUG
            func preview(_ language: LioLanguage) -> String {
                language.text("Preview", "预览")
            }
            #endif
            func leak(_ language: LioLanguage) -> String {
                language.text("Leak", "漏译")
            }
            func leakShort(_ l: LioLanguage) -> String {
                l.text("Leak2", "漏译2")
            }
            func leakAliases(_ lang: LioLanguage, _ appLanguage: LioLanguage, _ uiLanguage: LioLanguage) -> [String] {
                [lang.text("A", "甲"), appLanguage.text("B", "乙"), uiLanguage.text("C", "丙")]
            }
        }
        """
        leaks = gate.scan_binary_text_leaks(sample)
        self.assertEqual(len(leaks), 3)
        self.assertIn('language.text("Leak", "漏译")', leaks[0][1])
        self.assertIn('l.text("Leak2", "漏译2")', leaks[1][1])
        self.assertIn('lang.text("A", "甲")', leaks[2][1])

    def test_scan_python_ast_missing_de_detects_missing_german_locale_tables(self):
        bad = (
            "LABELS = {'fr': 'Bonjour', 'ja': 'こんにちは', 'ru': 'Привет', 'es': 'Hola', 'ko': '안녕'}\n"
            "LOCALES = ('fr', 'ja', 'ru', 'es', 'ko')\n"
        )
        findings = gate.scan_python_ast_missing_de(bad)
        self.assertEqual(len(findings), 2)

        good = (
            "LABELS = {'fr': 'Bonjour', 'ja': 'こんにちは', 'ru': 'Привет', 'es': 'Hola', 'ko': '안녕', 'de': 'Hallo'}\n"
            "LOCALES = ('fr', 'ja', 'ru', 'es', 'ko', 'de')\n"
        )
        self.assertEqual(gate.scan_python_ast_missing_de(good), [])

    def test_parse_strings_keys(self):
        content = '''
        "NSCameraUsageDescription" = "Camera use";
        "NSMicrophoneUsageDescription" = "Mic \\"quoted\\" use";
        '''
        parsed = gate.parse_strings_keys(content)
        self.assertEqual(parsed["NSCameraUsageDescription"], "Camera use")
        self.assertEqual(parsed["NSMicrophoneUsageDescription"], 'Mic \\"quoted\\" use')

    def test_esim_forbidden_regex_catches_prohibited_terms(self):
        for bad in ("翻墙必备", "VPN included", "bypass GFW", "Data routing region: HK", "Firewall umgehen"):
            with self.subTest(bad=bad):
                self.assertIsNotNone(gate.ESIM_FORBIDDEN_RE.search(bad))
        for good in ("Roaming partner region: Hong Kong", "China travel eSIM", "Reise-eSIM für China"):
            with self.subTest(good=good):
                self.assertIsNone(gate.ESIM_FORBIDDEN_RE.search(good))

    def test_backend_ios_and_web_checks_pass_on_repo(self):
        self.assertEqual(gate.check_backend(gate.ROOT), [])
        self.assertEqual(gate.check_ios(gate.ROOT), [])
        self.assertEqual(gate.check_web(gate.ROOT), [])


if __name__ == "__main__":
    unittest.main()
