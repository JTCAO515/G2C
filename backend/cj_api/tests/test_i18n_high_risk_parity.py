"""Tests for scripts/check_i18n_high_risk_parity.py (Issue #3645 / I18N-03)."""

from __future__ import annotations

import importlib.util
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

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


def test_repo_passes_strict_high_risk_i18n_parity_gate():
    report = gate.run_all_checks(REPO_ROOT, strict=True)
    assert report['ok'], f"Parity gate failed:\n" + '\n'.join(report['errors'])
    assert report['error_count'] == 0
    names = {c['name'] for c in report['checks']}
    assert names == {
        'backend_locale_registry',
        'backend_safety_lexicon',
        'backend_allergy_lexicon',
        'backend_harness_fallbacks',
        'ios_high_risk_sources',
        'web_v4_i18n',
        'web_high_risk_guides',
        'app_store_metadata_7lang',
        'signoff_pack_sync',
    }


def test_cli_strict_json_exits_zero():
    proc = subprocess.run(
        [sys.executable, str(SCRIPT_PATH), '--strict', '--json'],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    payload = json.loads(proc.stdout)
    assert payload['ok'] is True
    assert payload['strict'] is True
    assert payload['error_count'] == 0


def test_gate_catches_altered_emergency_hotline_in_safety_lexicon(tmp_path: Path):
    target_dir = tmp_path / 'backend/cj_api'
    target_dir.mkdir(parents=True)
    shutil.copy2(REPO_ROOT / 'backend/cj_api/lio_safety_gate.py', target_dir / 'lio_safety_gate.py')
    lex = json.loads((REPO_ROOT / 'backend/cj_api/lio_safety_lexicon.v1.json').read_text(encoding='utf-8'))
    # Mutate French police hotline 110 -> 911
    lex['lines']['police']['fr']['text'] = lex['lines']['police']['fr']['text'].replace('110', '911')
    (target_dir / 'lio_safety_lexicon.v1.json').write_text(json.dumps(lex, ensure_ascii=False), encoding='utf-8')

    res = gate.check_backend_safety_lexicon(tmp_path, strict=True)
    assert not res.ok
    assert any('lines.police.fr' in e and 'hotline mismatch' in e for e in res.errors)


def test_gate_catches_missing_overstay_english_service_note(tmp_path: Path):
    target_dir = tmp_path / 'backend/cj_api'
    target_dir.mkdir(parents=True)
    shutil.copy2(REPO_ROOT / 'backend/cj_api/lio_safety_gate.py', target_dir / 'lio_safety_gate.py')
    lex = json.loads((REPO_ROOT / 'backend/cj_api/lio_safety_lexicon.v1.json').read_text(encoding='utf-8'))
    lex['lines']['overstay']['fr']['text'] = (
        "Appelez la ligne de la NIA au 12367 (24 h/24 ; +86-12367 depuis l'étranger)."
    )
    (target_dir / 'lio_safety_lexicon.v1.json').write_text(json.dumps(lex, ensure_ascii=False), encoding='utf-8')

    res = gate.check_backend_safety_lexicon(tmp_path, strict=True)
    assert not res.ok
    assert any('overstay.fr' in e and 'English-service' in e for e in res.errors)


def test_gate_catches_allergy_placeholder_mismatch(tmp_path: Path):
    target_dir = tmp_path / 'backend/cj_api'
    target_dir.mkdir(parents=True)
    al = json.loads((REPO_ROOT / 'backend/cj_api/lio_allergy_lexicon.v1.json').read_text(encoding='utf-8'))
    al['disclaimer_drafts']['card_gloss_template']['ja']['text'] = (
        'このテーブルにはアレルギーがある人がいます。'  # Dropped `{}` placeholder
    )
    (target_dir / 'lio_allergy_lexicon.v1.json').write_text(json.dumps(al, ensure_ascii=False), encoding='utf-8')

    res = gate.check_backend_allergy_lexicon(tmp_path, strict=True)
    assert not res.ok
    assert any('card_gloss_template.ja' in e and 'placeholder mismatch' in e for e in res.errors)


def test_gate_catches_untranslated_english_leak_in_v4_i18n(tmp_path: Path):
    chat_dir = tmp_path / 'web/chat'
    chat_dir.mkdir(parents=True)
    src = (REPO_ROOT / 'web/chat/v4_i18n.js').read_text(encoding='utf-8')
    # Replace Japanese peanutUnverifiedWarning with exact English string
    en_warn = 'Menu cannot confirm whether peanuts or cross-contact are present. Show the staff check card before ordering.'
    ja_warn = 'メニューからピーナッツや混入リスクの有無を確認できません。注文前に店員確認カードを提示してください。'
    assert ja_warn in src
    (chat_dir / 'v4_i18n.js').write_text(src.replace(ja_warn, en_warn, 1), encoding='utf-8')

    res = gate.check_web_v4_i18n(tmp_path)
    assert not res.ok
    assert any('ja.peanutUnverifiedWarning' in e and 'untranslated English' in e for e in res.errors)


def test_gate_catches_asc_subtitle_limit_and_missing_hotline(tmp_path: Path):
    rel_dir = tmp_path / 'docs/release'
    rel_dir.mkdir(parents=True)
    meta = json.loads((REPO_ROOT / 'docs/release/app-store-metadata-7lang.json').read_text(encoding='utf-8'))
    meta['locales']['fr-FR']['subtitle'] = 'A' * 31  # Exceeds 30-char Apple ASC limit
    meta['locales']['ko']['description'] = meta['locales']['ko']['description'].replace('12308', '00000')
    (rel_dir / 'app-store-metadata-7lang.json').write_text(json.dumps(meta, ensure_ascii=False), encoding='utf-8')

    res = gate.check_app_store_metadata(tmp_path, strict=True)
    assert not res.ok
    assert any('fr-FR.subtitle' in e and 'ASC limit' in e for e in res.errors)
    assert any('ko.description' in e and '12308' in e for e in res.errors)


def test_gate_catches_broken_signoff_pack_path_and_missing_checkbox(tmp_path: Path):
    ver_dir = tmp_path / 'docs/verification'
    ver_dir.mkdir(parents=True)
    pack = (REPO_ROOT / 'docs/verification/m5-3645-i18n-high-risk-signoff-pack.md').read_text(encoding='utf-8')
    mutated = pack.replace('[KO-D3]', '[KO-REMOVED]') + '\n- Broken path: `ios/Modules/CJShell/Sources/DoesNotExist.swift`\n'
    (ver_dir / 'm5-3645-i18n-high-risk-signoff-pack.md').write_text(mutated, encoding='utf-8')

    res = gate.check_signoff_pack(tmp_path)
    assert not res.ok
    assert any('[KO-D3]' in e for e in res.errors)
    assert any('DoesNotExist.swift' in e for e in res.errors)
