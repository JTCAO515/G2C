"""Tests for scripts/check_i18n_high_risk_parity.py (Issue #3645 / I18N-03).

Implemented with `unittest.TestCase` + `tempfile.TemporaryDirectory` so both
CI `python -B -m unittest discover` and `pytest` execute every test case.
"""

from __future__ import annotations

import importlib.util
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
SCRIPT_PATH = REPO_ROOT / 'scripts/check_i18n_high_risk_parity.py'


def _load_gate_module():
    spec = importlib.util.spec_from_file_location('check_i18n_high_risk_parity', SCRIPT_PATH)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


gate = _load_gate_module()


def _copy_ios_high_risk_tree(dst_root: Path) -> None:
    rel_paths = [
        'ios/Modules/CJShell/Sources/CJLioUser/LioLocalization.swift',
        'ios/Modules/CJShell/Sources/CJLioUser/LioAllergyOffer.swift',
        'ios/Modules/CJShell/Sources/CJLioUser/LioShowCardScenes.swift',
        'ios/Modules/CJShell/Sources/CJLioUser/LioEmergencySupport.swift',
        'ios/Modules/CJShell/Sources/CJLioUser/FocusV4/LioV4FocusCopy.swift',
        'ios/Modules/CJShell/Sources/CJLioUser/FocusV4/LioV4OfflineEmergencyCardView.swift',
        'ios/Modules/CJShell/Sources/CJLioUser/Commerce/LioAntiScamGuideView.swift',
        'ios/Modules/CJShell/Sources/CJLioUser/Commerce/LioVisaStayCountdown.swift',
        'ios/Modules/CJShell/Sources/CJLioUser/LocalSupportDirectory.swift',
        'ios/Modules/CJShell/Sources/CJLioUser/LioLocalSupportView.swift',
        'ios/Modules/CJShell/Sources/CJLioUser/LioMedicalCardView.swift',
        'ios/Modules/CJShell/Sources/CJLioUser/LioArrivalChecklist.swift',
        'ios/Modules/CJShell/Sources/CJLioUser/LioArrivalView.swift',
        'ios/Modules/CJShell/Sources/CJLioUser/LioAnswerFooter.swift',
        'ios/Modules/CJShell/Sources/CJLioUser/Compliance/LioAIContentReport.swift',
        'ios/Modules/CJShell/Sources/CJLioUser/LioPrivacyPaths.swift',
        'ios/Modules/CJShell/Sources/CJLioUser/LioChatReviewConsent.swift',
        'ios/Modules/CJShell/Sources/CJShell/PrivacySummary.swift',
        'ios/Modules/CJShell/Sources/CJShell/PrivacyPolicyVersionGate.swift',
    ]
    for rel in rel_paths:
        dst = dst_root / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(REPO_ROOT / rel, dst)


class TestI18nHighRiskParity(unittest.TestCase):
    def test_repo_passes_strict_high_risk_i18n_parity_gate(self):
        report = gate.run_all_checks(REPO_ROOT, strict=True)
        self.assertTrue(report['ok'], 'Parity gate failed:\n' + '\n'.join(report['errors']))
        self.assertEqual(report['error_count'], 0)
        names = {c['name'] for c in report['checks']}
        self.assertEqual(
            names,
            {
                'backend_locale_registry',
                'backend_safety_lexicon',
                'backend_allergy_lexicon',
                'backend_harness_fallbacks',
                'ios_high_risk_sources',
                'web_v4_i18n',
                'web_high_risk_guides',
                'app_store_metadata_7lang',
                'signoff_pack_sync',
            },
        )

    def test_cli_strict_json_exits_zero(self):
        proc = subprocess.run(
            [sys.executable, str(SCRIPT_PATH), '--strict', '--json'],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        payload = json.loads(proc.stdout)
        self.assertIs(payload['ok'], True)
        self.assertIs(payload['strict'], True)
        self.assertEqual(payload['error_count'], 0)

    def test_gate_catches_altered_emergency_hotline_in_safety_lexicon(self):
        with tempfile.TemporaryDirectory() as td:
            tmp_path = Path(td)
            target_dir = tmp_path / 'backend/cj_api'
            target_dir.mkdir(parents=True)
            shutil.copy2(REPO_ROOT / 'backend/cj_api/lio_safety_gate.py', target_dir / 'lio_safety_gate.py')
            lex = json.loads((REPO_ROOT / 'backend/cj_api/lio_safety_lexicon.v1.json').read_text(encoding='utf-8'))
            lex['lines']['police']['fr']['text'] = lex['lines']['police']['fr']['text'].replace('110', '911')
            (target_dir / 'lio_safety_lexicon.v1.json').write_text(json.dumps(lex, ensure_ascii=False), encoding='utf-8')

            res = gate.check_backend_safety_lexicon(tmp_path, strict=True)
            self.assertFalse(res.ok)
            self.assertTrue(any('lines.police.fr' in e and 'hotline mismatch' in e for e in res.errors))
            self.assertTrue(any('911' in e for e in res.errors))

    def test_gate_catches_foreign_emergency_number_even_when_110_present(self):
        with tempfile.TemporaryDirectory() as td:
            tmp_path = Path(td)
            target_dir = tmp_path / 'backend/cj_api'
            target_dir.mkdir(parents=True)
            shutil.copy2(REPO_ROOT / 'backend/cj_api/lio_safety_gate.py', target_dir / 'lio_safety_gate.py')
            lex = json.loads((REPO_ROOT / 'backend/cj_api/lio_safety_lexicon.v1.json').read_text(encoding='utf-8'))
            lex['lines']['police']['es']['text'] += ' También puede llamar al 911.'
            (target_dir / 'lio_safety_lexicon.v1.json').write_text(json.dumps(lex, ensure_ascii=False), encoding='utf-8')

            res = gate.check_backend_safety_lexicon(tmp_path, strict=True)
            self.assertFalse(res.ok)
            self.assertTrue(any('lines.police.es' in e and '911' in e for e in res.errors))

    def test_gate_catches_contradictory_i18n03_review_metadata(self):
        with tempfile.TemporaryDirectory() as td:
            tmp_path = Path(td)
            target_dir = tmp_path / 'backend/cj_api'
            target_dir.mkdir(parents=True)
            shutil.copy2(REPO_ROOT / 'backend/cj_api/lio_safety_gate.py', target_dir / 'lio_safety_gate.py')
            lex = json.loads((REPO_ROOT / 'backend/cj_api/lio_safety_lexicon.v1.json').read_text(encoding='utf-8'))
            # Contradictory metadata would silently bypass lio_safety_gate's `native_reviewed is True` guard.
            lex['lines']['police']['fr']['status'] = 'ai_draft'
            lex['lines']['police']['fr']['native_reviewed'] = True
            (target_dir / 'lio_safety_lexicon.v1.json').write_text(json.dumps(lex, ensure_ascii=False), encoding='utf-8')

            res = gate.check_backend_safety_lexicon(tmp_path, strict=True)
            self.assertFalse(res.ok)
            self.assertTrue(any('lines.police.fr' in e and 'contradictory' in e for e in res.errors))

            al = json.loads((REPO_ROOT / 'backend/cj_api/lio_allergy_lexicon.v1.json').read_text(encoding='utf-8'))
            al['disclaimer_drafts']['tasting_line']['ja']['status'] = 'native_reviewed'
            al['disclaimer_drafts']['tasting_line']['ja']['native_reviewed'] = False
            (target_dir / 'lio_allergy_lexicon.v1.json').write_text(json.dumps(al, ensure_ascii=False), encoding='utf-8')

            res_al = gate.check_backend_allergy_lexicon(tmp_path, strict=True)
            self.assertFalse(res_al.ok)
            self.assertTrue(any('tasting_line.ja' in e and 'contradictory' in e for e in res_al.errors))

    def test_gate_catches_untranslated_english_in_fr_or_es_safety_and_harness(self):
        with tempfile.TemporaryDirectory() as td:
            tmp_path = Path(td)
            target_dir = tmp_path / 'backend/cj_api'
            target_dir.mkdir(parents=True)
            shutil.copy2(REPO_ROOT / 'backend/cj_api/lio_safety_gate.py', target_dir / 'lio_safety_gate.py')
            lex = json.loads((REPO_ROOT / 'backend/cj_api/lio_safety_lexicon.v1.json').read_text(encoding='utf-8'))
            lex['lines']['police']['fr']['text'] = (
                'If you need the police, call 110 immediately. You can also report it at the nearest station.'
            )
            (target_dir / 'lio_safety_lexicon.v1.json').write_text(json.dumps(lex, ensure_ascii=False), encoding='utf-8')

            res = gate.check_backend_safety_lexicon(tmp_path, strict=True)
            self.assertFalse(res.ok)
            self.assertTrue(any('lines.police' in e and 'English' in e for e in res.errors))

            harness_dir = target_dir / 'lio_harness'
            harness_dir.mkdir(parents=True)
            f_src = (REPO_ROOT / 'backend/cj_api/lio_harness/failure.py').read_text(encoding='utf-8')
            old_es = "'es': 'Omití algunos detalles que no pude confirmar.',"
            new_es = "'es': 'I left out some details I could not confirm.',"
            self.assertIn(old_es, f_src)
            (harness_dir / 'failure.py').write_text(f_src.replace(old_es, new_es, 1), encoding='utf-8')

            res_h = gate.check_backend_harness_fallbacks(tmp_path)
            self.assertFalse(res_h.ok)
            self.assertTrue(any('TRIMMED_NOTE.es' in e for e in res_h.errors))

    def test_gate_catches_missing_overstay_english_service_note(self):
        with tempfile.TemporaryDirectory() as td:
            tmp_path = Path(td)
            target_dir = tmp_path / 'backend/cj_api'
            target_dir.mkdir(parents=True)
            shutil.copy2(REPO_ROOT / 'backend/cj_api/lio_safety_gate.py', target_dir / 'lio_safety_gate.py')
            lex = json.loads((REPO_ROOT / 'backend/cj_api/lio_safety_lexicon.v1.json').read_text(encoding='utf-8'))
            lex['lines']['overstay']['fr']['text'] = (
                "Appelez la ligne de la NIA au 12367 (24 h/24 ; +86-12367 depuis l'étranger)."
            )
            (target_dir / 'lio_safety_lexicon.v1.json').write_text(json.dumps(lex, ensure_ascii=False), encoding='utf-8')

            res = gate.check_backend_safety_lexicon(tmp_path, strict=True)
            self.assertFalse(res.ok)
            self.assertTrue(any('overstay.fr' in e and 'English-service' in e for e in res.errors))

    def test_gate_catches_allergy_placeholder_mismatch(self):
        with tempfile.TemporaryDirectory() as td:
            tmp_path = Path(td)
            target_dir = tmp_path / 'backend/cj_api'
            target_dir.mkdir(parents=True)
            al = json.loads((REPO_ROOT / 'backend/cj_api/lio_allergy_lexicon.v1.json').read_text(encoding='utf-8'))
            al['disclaimer_drafts']['card_gloss_template']['ja']['text'] = (
                'このテーブルにはアレルギーがある人がいます。'  # Dropped `{}` placeholder
            )
            (target_dir / 'lio_allergy_lexicon.v1.json').write_text(json.dumps(al, ensure_ascii=False), encoding='utf-8')

            res = gate.check_backend_allergy_lexicon(tmp_path, strict=True)
            self.assertFalse(res.ok)
            self.assertTrue(any('card_gloss_template.ja' in e and 'placeholder mismatch' in e for e in res.errors))

    def test_gate_catches_untranslated_english_in_v4_i18n_and_emergency_numbers(self):
        with tempfile.TemporaryDirectory() as td:
            tmp_path = Path(td)
            chat_dir = tmp_path / 'web/chat'
            chat_dir.mkdir(parents=True)
            src = (REPO_ROOT / 'web/chat/v4_i18n.js').read_text(encoding='utf-8')
            en_warn = 'Menu cannot confirm whether peanuts or cross-contact are present. Show the staff check card before ordering.'
            ja_warn = 'メニューからピーナッツや混入リスクの有無を確認できません。注文前に店員確認カードを提示してください。'
            ja_note = '犯罪・盗難・パスポート紛失の届出'
            en_note = 'Crime, theft, assault, lost passport report'
            self.assertIn(ja_warn, src)
            self.assertIn(ja_note, src)
            mutated = src.replace(ja_warn, en_warn, 1).replace(ja_note, en_note, 1)
            (chat_dir / 'v4_i18n.js').write_text(mutated, encoding='utf-8')

            res = gate.check_web_v4_i18n(tmp_path)
            self.assertFalse(res.ok)
            self.assertTrue(any('ja.peanutUnverifiedWarning' in e and 'untranslated English' in e for e in res.errors))
            self.assertTrue(any('ja.emergencyNumbers[110].note' in e for e in res.errors))

    def test_gate_catches_single_language_ios_hotline_corruption_and_2lang_regression(self):
        with tempfile.TemporaryDirectory() as td:
            tmp_path = Path(td)
            _copy_ios_high_risk_tree(tmp_path)
            # Corrupt ONLY the Korean branch of offlineFootnote (110 -> 911) while other 6 languages remain valid.
            scam_path = tmp_path / 'ios/Modules/CJShell/Sources/CJLioUser/Commerce/LioAntiScamGuideView.swift'
            scam_src = scam_path.read_text(encoding='utf-8')
            old_ko = '안전에 위협을 느끼면 즉시 110으로 전화하고'
            new_ko = '안전에 위협을 느끼면 즉시 911으로 전화하고'
            self.assertIn(old_ko, scam_src)
            scam_path.write_text(scam_src.replace(old_ko, new_ko, 1), encoding='utf-8')

            # Re-introduce a 2-language language.text(...) regression in LioArrivalChecklist.swift.
            arr_path = tmp_path / 'ios/Modules/CJShell/Sources/CJLioUser/LioArrivalChecklist.swift'
            arr_src = arr_path.read_text(encoding='utf-8')
            arr_path.write_text(
                arr_src + '\nprivate func _testLeak(_ language: LioLanguage) -> String { language.text("A", "甲") }\n',
                encoding='utf-8',
            )

            res = gate.check_ios_high_risk_sources(tmp_path)
            self.assertFalse(res.ok)
            self.assertTrue(any('LioAntiScamCopy.offlineFootnote.ko' in e and '110' in e for e in res.errors))
            self.assertTrue(any('911' in e for e in res.errors))
            self.assertTrue(any('LioArrivalChecklist.swift' in e and '2-language' in e for e in res.errors))

    def test_gate_catches_asc_subtitle_limit_and_missing_hotline(self):
        with tempfile.TemporaryDirectory() as td:
            tmp_path = Path(td)
            rel_dir = tmp_path / 'docs/release'
            rel_dir.mkdir(parents=True)
            meta = json.loads((REPO_ROOT / 'docs/release/app-store-metadata-7lang.json').read_text(encoding='utf-8'))
            meta['locales']['fr-FR']['subtitle'] = 'A' * 31
            meta['locales']['ko']['description'] = meta['locales']['ko']['description'].replace('12308', '00000')
            (rel_dir / 'app-store-metadata-7lang.json').write_text(json.dumps(meta, ensure_ascii=False), encoding='utf-8')

            res = gate.check_app_store_metadata(tmp_path, strict=True)
            self.assertFalse(res.ok)
            self.assertTrue(any('fr-FR.subtitle' in e and 'ASC limit' in e for e in res.errors))
            self.assertTrue(any('ko.description' in e and '12308' in e for e in res.errors))

    def test_gate_catches_broken_signoff_pack_path_and_missing_checkbox(self):
        with tempfile.TemporaryDirectory() as td:
            tmp_path = Path(td)
            ver_dir = tmp_path / 'docs/verification'
            ver_dir.mkdir(parents=True)
            pack = (REPO_ROOT / 'docs/verification/m5-3645-i18n-high-risk-signoff-pack.md').read_text(encoding='utf-8')
            mutated = pack.replace('[KO-D3]', '[KO-REMOVED]') + '\n- Broken path: `ios/Modules/CJShell/Sources/DoesNotExist.swift`\n'
            (ver_dir / 'm5-3645-i18n-high-risk-signoff-pack.md').write_text(mutated, encoding='utf-8')

            res = gate.check_signoff_pack(tmp_path)
            self.assertFalse(res.ok)
            self.assertTrue(any('[KO-D3]' in e for e in res.errors))
            self.assertTrue(any('DoesNotExist.swift' in e for e in res.errors))


if __name__ == '__main__':
    unittest.main()
