"""Strict contract, translation quality, and fallback tests for metro_lines_i18n (I18N-P4-METRO-SIDECARS)."""
import json
from pathlib import Path
import re
import tempfile
import unittest

from cj_api import metro_lines_i18n as mod
from cj_strict_json import compact

EXPECTED_CITY_COUNT = 41
EXPECTED_LINE_COUNT = 338
EXPECTED_GENERATED_ON = '2026-12-22'
TARGET_MAX_BYTES = 80_000

RE_HANZI = re.compile(r'[\u4e00-\u9fff\u3400-\u4dbf]')
RE_KANA = re.compile(r'[\u3040-\u30ff]')
RE_HANGUL = re.compile(r'[\uac00-\ud7af]')
RE_CYRILLIC = re.compile(r'[А-Яа-яЁё]')
RE_JA_CHAR = re.compile(r'[\u3040-\u30ff\u4e00-\u9fff]')
RE_DIGITS = re.compile(r'\d+')
RE_EN_LINE_PLACEHOLDER = re.compile(r'(?<![A-Za-z])Line\s+(?:\d+|[A-Z]\d+)(?![A-Za-z])')
RE_CONTROL = re.compile(r'[\x00-\x1f\x7f-\x9f\u2028\u2029]')

# Simplified-only and Traditional-only characters that must not leak into standard Japanese text.
JA_SIMPLIFIED_ONLY = frozenset(
    '宫馆园观广场长东华门开关风鸟马龙鱼铁银桥乐佛发历边岛县亚图经线厅卖价书庆阳陕汉云贵丽兰头黑'
    '艺创实专满丰荣净灵圣贤德斋严岭屿滩溪窑烟响钟戏缝饰进运达远过还这们从对说时站饭饺汤烧烤鸭鸡鲜庙坛层滨沧沪苏广厦龟齿樱泽遗汇术'
    '庄锡宁连际轨电车户蓝铜资兴'
)
JA_TRADITIONAL_ONLY = frozenset(
    '區學國體點萬臺灣鐵樂發歷舊邊縣亞圖經廳賣價藝實專滿豐榮淨靈嚴澤廣觀關驛麵燒鴨雞黑德齋龜齒櫻澀'
    '車軌電'
)

RE_BANNED_TERMS = re.compile(
    r'运行|投递|上下文|回执|候选|版本号|核实|对账|读取|查询|确认结果|待\s*#\d+'
    r'|(?<![A-Za-z])(?:run|needs|unknown|scope|receipt|delivery|context|candidate|query'
    r'|reconcil(?:e|iation)|backend|payload|idempotenc(?:y|e)|json|schema|api|sql|llm'
    r'|placeholder|todo|tbd|amap|gaode|ai_draft|undefined|exception'
    r'|(?:version|request)\s+(?:number|id)|original\s+(?:request|action|operation)'
    r'|(?:check|read|verify)\s+(?:the\s+)?result|pending\s+#\d+)(?![A-Za-z])'
    r'|(?<![A-Za-z])requête(?![A-Za-z])'
    r'|carga\s+útil'
    r'|бэкенд|пейлоад|пэйлоад|идемпотент|백엔드|ペイロード',
    re.IGNORECASE,
)

CANONICAL_SAMPLES = {
    'fr': ('Pékin', 'Métro de Pékin', 'Ligne 1 et ligne Batong'),
    'ja': ('北京', '北京地下鉄', '1号線・八通線'),
    'ru': ('Пекин', 'Пекинский метрополитен', 'Линия 1 и линия Батун'),
    'es': ('Pekín', 'Metro de Pekín', 'Línea 1 y línea Batong'),
    'ko': ('베이징', '베이징 지하철', '1호선·바퉁선'),
    'de': ('Peking', 'U-Bahn Peking', 'Linie 1 & Batong-Linie'),
}


class MetroLinesI18nSidecarsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        mod.clear_cache()
        cls.base = mod.load_base_table()

    def test_base_table_dimensions(self):
        self.assertEqual(len(self.base), EXPECTED_CITY_COUNT)
        total_lines = sum(len(city['lines']) for city in self.base.values())
        self.assertEqual(total_lines, EXPECTED_LINE_COUNT)

    def test_all_five_sidecars_contract_coverage_and_size(self):
        all_docs = mod.validate_all_sidecars()
        self.assertEqual(tuple(all_docs.keys()), ('fr', 'ja', 'ru', 'es', 'ko', 'de'))
        for lang in mod.SIDECAR_LANGS:
            with self.subTest(lang=lang):
                path = mod.sidecar_path(lang)
                self.assertTrue(path.is_file(), f'missing {path}')
                raw = path.read_bytes()
                self.assertLessEqual(len(raw), mod.MAX_BYTES)
                self.assertLessEqual(len(raw), TARGET_MAX_BYTES)
                self.assertFalse(raw.startswith(b'\xef\xbb\xbf'))
                self.assertNotIn(b'\r', raw)
                self.assertNotIn(b'\x00', raw)
                # Ensure compact JSON (no insignificant whitespace after ':' or ',').
                doc = all_docs[lang]
                expected_compact = compact(doc, sort_keys=False, ensure_ascii=False) + b'\n'
                self.assertEqual(raw, expected_compact)
                self.assertEqual(doc['schema'], 'g2c-metro-lines-i18n.1')
                self.assertEqual(doc['lang'], lang)
                expected_date = '2026-12-29' if lang == 'de' else EXPECTED_GENERATED_ON
                self.assertEqual(doc['generated_on'], expected_date)
                self.assertEqual(doc['review_status'], 'ai_draft')
                self.assertEqual(set(doc['cities'].keys()), set(self.base.keys()))
                self.assertEqual(len(doc['cities']), EXPECTED_CITY_COUNT)
                total_lines = sum(len(c['lines']) for c in doc['cities'].values())
                self.assertEqual(total_lines, EXPECTED_LINE_COUNT)
                for city_id, base_city in self.base.items():
                    self.assertEqual(
                        set(doc['cities'][city_id]['lines'].keys()),
                        set(base_city['lines'].keys()),
                    )

    def test_translation_quality_scripts_and_numbers(self):
        for lang in mod.SIDECAR_LANGS:
            doc = mod.load_sidecar(lang)
            for city_id, base_city in self.base.items():
                entry = doc['cities'][city_id]
                city_txt = entry['name']
                op_txt = entry['operator']
                with self.subTest(lang=lang, city_id=city_id):
                    self._assert_clean_text(lang, city_txt, base_city['name_en'], is_operator=False)
                    self._assert_clean_text(lang, op_txt, base_city['source']['operator_en'], is_operator=True)
                    if lang in ('fr', 'es', 'de'):
                        self.assertNotEqual(op_txt.casefold(), base_city['source']['operator_en'].casefold())
                    if lang == 'ja':
                        self.assertNotEqual(op_txt, base_city['source']['operator_zh'])
                    for line_id, base_line in base_city['lines'].items():
                        line_txt = entry['lines'][line_id]
                        self._assert_clean_text(lang, line_txt, base_line['name_en'], is_line=True)
                        self.assertEqual(
                            RE_DIGITS.findall(line_txt),
                            RE_DIGITS.findall(base_line['name_en']),
                            f'{lang}:{city_id}:{line_id} number mismatch: {line_txt!r} vs {base_line["name_en"]!r}',
                        )
                        self.assertNotEqual(line_txt.casefold(), base_line['name_en'].casefold())

    def _assert_clean_text(self, lang, text, base_en, *, is_operator=False, is_line=False):
        self.assertIsInstance(text, str)
        self.assertEqual(text, text.strip())
        self.assertTrue(text)
        self.assertIsNone(RE_CONTROL.search(text), f'{lang} control char in {text!r}')
        self.assertIsNone(RE_BANNED_TERMS.search(text), f'{lang} banned term in {text!r}')
        if lang == 'ja':
            self.assertIsNotNone(RE_JA_CHAR.search(text), f'ja lacks Japanese chars: {text!r}')
            leaked_simp = set(text) & JA_SIMPLIFIED_ONLY
            leaked_trad = set(text) & JA_TRADITIONAL_ONLY
            self.assertFalse(leaked_simp, f'ja simplified-only leak {sorted(leaked_simp)} in {text!r}')
            self.assertFalse(leaked_trad, f'ja traditional-only leak {sorted(leaked_trad)} in {text!r}')
        elif lang == 'ko':
            self.assertIsNotNone(RE_HANGUL.search(text), f'ko lacks Hangul: {text!r}')
            self.assertIsNone(RE_HANZI.search(text), f'ko leaks Hanzi: {text!r}')
            self.assertIsNone(RE_KANA.search(text), f'ko leaks kana: {text!r}')
        elif lang == 'ru':
            self.assertIsNotNone(RE_CYRILLIC.search(text), f'ru lacks Cyrillic: {text!r}')
            self.assertIsNone(RE_HANZI.search(text), f'ru leaks Hanzi: {text!r}')
        else:
            self.assertIsNone(RE_HANZI.search(text), f'{lang} leaks Hanzi: {text!r}')
            self.assertIsNone(RE_EN_LINE_PLACEHOLDER.search(text), f'{lang} English Line placeholder: {text!r}')
            if is_line:
                prefix = {'fr': 'Ligne', 'es': 'Línea', 'de': 'Linie'}[lang]
                if base_en.startswith('Line '):
                    self.assertIn(prefix.lower(), text.lower(), f'{lang} line {base_en!r} -> {text!r}')

    def test_canonical_beijing_samples_and_zh_en_direct_reads(self):
        self.assertEqual(mod.city_name('beijing', 'zh'), '北京')
        self.assertEqual(mod.operator_name('beijing', 'zh'), '北京地铁')
        self.assertEqual(mod.line_name('beijing', 'bj-01', 'zh'), '1号线八通线')
        self.assertEqual(mod.city_name('beijing', 'en'), 'Beijing')
        self.assertEqual(mod.operator_name('beijing', 'en'), 'Beijing Subway')
        self.assertEqual(mod.line_name('beijing', 'bj-01', 'en'), 'Line 1 & Batong Line')
        for lang, (city_expected, op_expected, line_expected) in CANONICAL_SAMPLES.items():
            with self.subTest(lang=lang):
                self.assertEqual(mod.city_name('beijing', lang), city_expected)
                self.assertEqual(mod.operator_name('beijing', lang), op_expected)
                self.assertEqual(mod.line_name('beijing', 'bj-01', lang), line_expected)
        # BCP-47 tags and zh-Hans normalize; unsupported/traditional/RTL fall back to en, never zh.
        self.assertEqual(mod.city_name('beijing', 'fr-FR'), 'Pékin')
        self.assertEqual(mod.city_name('beijing', 'ja_JP'), '北京')
        self.assertEqual(mod.city_name('beijing', 'es-MX'), 'Pekín')
        self.assertEqual(mod.city_name('beijing', 'ko-KR'), '베이징')
        self.assertEqual(mod.city_name('beijing', 'ru-RU'), 'Пекин')
        self.assertEqual(mod.city_name('beijing', 'de-DE'), 'Peking')
        self.assertEqual(mod.operator_name('beijing', 'zh-Hans'), '北京地铁')
        self.assertEqual(mod.operator_name('beijing', 'zh-CN'), '北京地铁')
        for bad_locale in ('zh-Hant', 'zh-TW', 'it', 'ar', 'pt-BR', 'xx', '', None, 42):
            with self.subTest(bad_locale=bad_locale):
                self.assertEqual(mod.city_name('beijing', bad_locale), 'Beijing')
                self.assertEqual(mod.operator_name('beijing', bad_locale), 'Beijing Subway')
                self.assertEqual(mod.line_name('beijing', 'bj-01', bad_locale), 'Line 1 & Batong Line')
        # Unknown IDs return empty string without raising.
        self.assertEqual(mod.city_name('atlantis', 'fr'), '')
        self.assertEqual(mod.operator_name('atlantis', 'ja'), '')
        self.assertEqual(mod.line_name('beijing', 'bj-999', 'ru'), '')
        self.assertEqual(mod.line_name(None, 'bj-01', 'ko'), '')


class MetroLinesI18nValidationAndFallbackTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        mod.clear_cache()
        cls.base = mod.load_base_table()

    def _valid_doc(self, lang='ja'):
        return json.loads(json.dumps(mod.load_sidecar(lang)))

    def test_validator_rejects_duplicate_keys(self):
        dup_root = (
            '{"schema":"g2c-metro-lines-i18n.1","schema":"g2c-metro-lines-i18n.1",'
            '"lang":"ja","generated_on":"2026-12-22","review_status":"ai_draft","cities":{}}'
        ).encode('utf-8')
        with self.assertRaises(mod.MetroLinesI18nError):
            mod.validate_sidecar_bytes(dup_root, self.base, expected_lang='ja')

        doc = self._valid_doc('ja')
        payload = compact(doc, ensure_ascii=False).decode('utf-8')
        dup_nested = payload.replace('"bj-02":"2号線"', '"bj-02":"2号線","bj-02":"二号線"', 1).encode('utf-8')
        with self.assertRaises(mod.MetroLinesI18nError):
            mod.validate_sidecar_bytes(dup_nested, self.base, expected_lang='ja')

    def test_validator_rejects_coverage_schema_date_and_control_char_errors(self):
        cases = []

        missing_city = self._valid_doc('fr')
        del missing_city['cities']['zhengzhou']
        cases.append(('missing_city', missing_city))

        extra_city = self._valid_doc('fr')
        extra_city['cities']['atlantis'] = {'name': 'Atlantis', 'operator': 'X', 'lines': {}}
        cases.append(('extra_city', extra_city))

        missing_line = self._valid_doc('fr')
        del missing_line['cities']['beijing']['lines']['bj-02']
        cases.append(('missing_line', missing_line))

        extra_line = self._valid_doc('fr')
        extra_line['cities']['beijing']['lines']['bj-999'] = 'Ligne 999'
        cases.append(('extra_line', extra_line))

        bad_schema = self._valid_doc('fr')
        bad_schema['schema'] = 'wrong.1'
        cases.append(('bad_schema', bad_schema))

        bad_lang = self._valid_doc('fr')
        bad_lang['lang'] = 'de'
        cases.append(('bad_lang', bad_lang))

        wrong_expected_lang = self._valid_doc('es')
        cases.append(('wrong_expected_lang', wrong_expected_lang))

        bad_date = self._valid_doc('fr')
        bad_date['generated_on'] = '2026-02-30'
        cases.append(('bad_date', bad_date))

        bad_status = self._valid_doc('fr')
        bad_status['review_status'] = 'approved'
        cases.append(('bad_status', bad_status))

        control_char = self._valid_doc('fr')
        control_char['cities']['beijing']['lines']['bj-01'] = 'Ligne 1\nBatong'
        cases.append(('control_char', control_char))

        blank_name = self._valid_doc('fr')
        blank_name['cities']['beijing']['name'] = '   '
        cases.append(('blank_name', blank_name))

        for label, doc in cases:
            with self.subTest(label=label):
                with self.assertRaises(mod.MetroLinesI18nError):
                    mod.validate_sidecar_bytes(compact(doc, ensure_ascii=False), self.base, expected_lang='fr')

        with self.assertRaises(mod.MetroLinesI18nError):
            mod.validate_sidecar_bytes(b'x' * (mod.MAX_BYTES + 1), self.base, expected_lang='fr')
        with self.assertRaises(mod.MetroLinesI18nError):
            mod.validate_sidecar_bytes(b'\x00{}', self.base, expected_lang='fr')

    def test_runtime_gracefully_falls_back_to_en_never_zh(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            # 1. Missing sidecar file -> falls back to English, never Chinese, never raises.
            self.assertEqual(mod.city_name('beijing', 'ja', sidecar_dir=tmp_dir), 'Beijing')
            self.assertEqual(mod.operator_name('beijing', 'ja', sidecar_dir=tmp_dir), 'Beijing Subway')
            self.assertEqual(mod.line_name('beijing', 'bj-01', 'ja', sidecar_dir=tmp_dir), 'Line 1 & Batong Line')
            # zh still reads straight from metro_lines.v1.json regardless of sidecar_dir.
            self.assertEqual(mod.operator_name('beijing', 'zh', sidecar_dir=tmp_dir), '北京地铁')

            # 2. Corrupt JSON -> falls back to English.
            mod.sidecar_path('ru', tmp_dir).write_bytes(b'{not valid json')
            self.assertEqual(mod.city_name('beijing', 'ru', sidecar_dir=tmp_dir), 'Beijing')
            self.assertEqual(mod.line_name('beijing', 'bj-01', 'ru', sidecar_dir=tmp_dir), 'Line 1 & Batong Line')

            # 3. Duplicate key -> entire file rejected, falls back to English.
            doc = self._valid_doc('fr')
            dup_bytes = (
                compact(doc, ensure_ascii=False)
                .decode('utf-8')
                .replace('"bj-02":"Ligne 2"', '"bj-02":"Ligne 2","bj-02":"Ligne deux"', 1)
                .encode('utf-8')
            )
            mod.sidecar_path('fr', tmp_dir).write_bytes(dup_bytes)
            self.assertEqual(mod.city_name('beijing', 'fr', sidecar_dir=tmp_dir), 'Beijing')
            self.assertEqual(mod.line_name('beijing', 'bj-02', 'fr', sidecar_dir=tmp_dir), 'Line 2')

            # 4. Partial sidecar (missing one line key and one city) -> missing keys fall back to English,
            # while valid keys still resolve to their translated values.
            partial = self._valid_doc('ko')
            del partial['cities']['beijing']['lines']['bj-02']
            del partial['cities']['zhengzhou']
            mod.sidecar_path('ko', tmp_dir).write_bytes(compact(partial, ensure_ascii=False))
            with self.assertRaises(mod.MetroLinesI18nError):
                mod.load_sidecar('ko', sidecar_dir=tmp_dir)
            self.assertEqual(mod.line_name('beijing', 'bj-01', 'ko', sidecar_dir=tmp_dir), '1호선·바퉁선')
            self.assertEqual(mod.line_name('beijing', 'bj-02', 'ko', sidecar_dir=tmp_dir), 'Line 2')
            self.assertEqual(mod.city_name('zhengzhou', 'ko', sidecar_dir=tmp_dir), 'Zhengzhou')
            self.assertEqual(mod.operator_name('zhengzhou', 'ko', sidecar_dir=tmp_dir), 'Zhengzhou Metro')

            # 5. Wrong schema -> rejected, falls back to English.
            wrong_schema = self._valid_doc('es')
            wrong_schema['schema'] = 'g2c-other.1'
            mod.sidecar_path('es', tmp_dir).write_bytes(compact(wrong_schema, ensure_ascii=False))
            self.assertEqual(mod.city_name('beijing', 'es', sidecar_dir=tmp_dir), 'Beijing')
            self.assertEqual(mod.line_name('beijing', 'bj-01', 'es', sidecar_dir=tmp_dir), 'Line 1 & Batong Line')


if __name__ == '__main__':
    unittest.main()
