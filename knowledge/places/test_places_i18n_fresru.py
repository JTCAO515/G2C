"""Strict contract and quality tests for fr/es/ru 474-place i18n sidecars (I18N-P4-PLACES-FRESRU)."""
import hashlib
import json
from pathlib import Path
import re
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import generate_i18n  # noqa: E402

TARGET_LANGS = ('fr', 'es', 'ru')
TARGET_MAX_BYTES = 200_000
EXPECTED_BASE_SHA256 = '3ef6e2addf8137eef250163560a438dad11359260bf34cf511793291a6552e7d'
EXPECTED_GENERATED_ON = '2026-12-29'
EXPECTED_TOTAL = 694
EXPECTED_NON_NULL_INTRO = 586
EXPECTED_NULL_INTRO = 108

HANZI_RE = re.compile(r'[\u4e00-\u9fff\u3400-\u4dbf]')
CYRILLIC_RE = re.compile(r'[А-Яа-яЁё]')
# Matches LioCopyTests.swift banned vocabulary plus localized technical leaks.
BANNED_RE = re.compile(
    r'原|运行|投递|上下文|回执|候选|版本号|核实|对账|读取|查询|确认结果|待\s*#\d+'
    r'|(?<![A-Za-z])(?:run|needs|unknown|scope|receipt|delivery|context|candidate|query'
    r'|reconcil(?:e|iation)|backend|payload|idempotenc(?:y|e)'
    r'|(?:version|request)\s+(?:number|id)|original\s+(?:request|action|operation)'
    r'|(?:check|read|verify)\s+(?:the\s+)?result|pending\s+#\d+)(?![A-Za-z])'
    r'|(?<![A-Za-z])requête(?![A-Za-z])'
    r'|carga\s+útil'
    r'|бэкенд|пейлоад|пэйлоад|идемпотент',
    re.IGNORECASE,
)

CANONICAL_NAMES = {
    'fr': {
        'pl_bj_gugong': 'Cité interdite (Musée du Palais)',
        'pl_bj_badaling': 'Grande Muraille de Badaling',
        'pl_sh_waitan': 'Le Bund',
        'pl_xa_qinshihuang_diling': 'Armée de terre cuite',
    },
    'es': {
        'pl_bj_gugong': 'Ciudad Prohibida (Museo del Palacio)',
        'pl_bj_badaling': 'Gran Muralla de Badaling',
        'pl_sh_waitan': 'El Bund',
        'pl_xa_qinshihuang_diling': 'Guerreros de Terracota',
    },
    'ru': {
        'pl_bj_gugong': 'Запретный город (Музей Гугун)',
        'pl_bj_badaling': 'Великая стена Бадалин',
        'pl_sh_waitan': 'Набережная Вайтань (Бунд)',
        'pl_xa_qinshihuang_diling': 'Терракотовая армия',
    },
}


@pytest.fixture(scope='module')
def base_places():
    base_path = generate_i18n.BASE_APP_PATH
    assert hashlib.sha256(base_path.read_bytes()).hexdigest() == EXPECTED_BASE_SHA256
    _, places = generate_i18n.load_base_places(base_path)
    assert len(places) == EXPECTED_TOTAL
    return places


@pytest.mark.parametrize('lang', TARGET_LANGS)
def test_sidecar_contract_size_and_metadata(base_places, lang):
    path = generate_i18n.sidecar_path(generate_i18n.SIDECAR_DIR, lang)
    assert path.is_file(), f'missing sidecar {path}'
    raw = path.read_bytes()
    assert len(raw) <= generate_i18n.MAX_BYTES
    assert len(raw) <= TARGET_MAX_BYTES, f'{lang} sidecar is {len(raw)} bytes (target <= {TARGET_MAX_BYTES})'

    base_ids = [p['id'] for p in base_places]
    doc = generate_i18n.validate_sidecar_bytes(raw, base_ids, expected_lang=lang, allow_partial=False)
    assert doc['schema'] == 'g2c-places-i18n.1'
    assert doc['base_version'] == 'g2c-places-app.1'
    assert doc['lang'] == lang
    assert doc['generated_on'] == EXPECTED_GENERATED_ON
    assert set(doc['entries'].keys()) == set(base_ids)
    assert len(doc['entries']) == EXPECTED_TOTAL


@pytest.mark.parametrize('lang', TARGET_LANGS)
def test_sidecar_translation_quality_and_invariants(base_places, lang):
    path = generate_i18n.sidecar_path(generate_i18n.SIDECAR_DIR, lang)
    doc = json.loads(path.read_text(encoding='utf-8'))
    entries = doc['entries']

    non_null_intros = 0
    null_intros = 0
    for place in base_places:
        pid = place['id']
        entry = entries[pid]
        assert entry['review_status'] == 'ai_draft', f'{lang}:{pid} unexpected review_status'

        name = entry['name']
        assert isinstance(name, str) and name.strip() == name and name != '', f'{lang}:{pid} missing name'
        assert len(name) <= generate_i18n.MAX_NAME_LEN
        assert not generate_i18n._has_control_chars(name), f'{lang}:{pid} control char in name'
        assert not HANZI_RE.search(name), f'{lang}:{pid} Hanzi leak in name: {name!r}'
        assert BANNED_RE.search(name) is None, f'{lang}:{pid} banned word in name: {name!r}'
        base_name_en = (place.get('name_en') or '').strip()
        assert name.casefold() != base_name_en.casefold(), f'{lang}:{pid} name copies English verbatim: {name!r}'
        if lang == 'ru':
            assert CYRILLIC_RE.search(name), f'ru:{pid} name lacks Cyrillic: {name!r}'

        aliases = entry['aliases']
        assert isinstance(aliases, list) and len(aliases) <= generate_i18n.MAX_ALIASES_PER_ENTRY
        seen_alias = set()
        for alias in aliases:
            assert isinstance(alias, str) and alias.strip() == alias and alias != ''
            assert len(alias) <= generate_i18n.MAX_NAME_LEN
            assert not generate_i18n._has_control_chars(alias), f'{lang}:{pid} control char in alias'
            assert not HANZI_RE.search(alias), f'{lang}:{pid} Hanzi leak in alias: {alias!r}'
            assert BANNED_RE.search(alias) is None, f'{lang}:{pid} banned word in alias: {alias!r}'
            assert alias.casefold() != name.casefold(), f'{lang}:{pid} alias duplicates name: {alias!r}'
            assert alias.casefold() not in seen_alias, f'{lang}:{pid} duplicate alias: {alias!r}'
            seen_alias.add(alias.casefold())
            if lang == 'ru':
                assert CYRILLIC_RE.search(alias), f'ru:{pid} alias lacks Cyrillic: {alias!r}'

        base_intro_en = (place.get('intro_short_en') or '').strip() if place.get('intro_short_en') else ''
        intro = entry['intro_short']
        if not base_intro_en:
            assert intro is None, f'{lang}:{pid} expected null intro_short for hub without intro_short_en'
            null_intros += 1
        else:
            assert isinstance(intro, str) and intro.strip() == intro and intro != '', (
                f'{lang}:{pid} missing intro_short'
            )
            assert len(intro) <= generate_i18n.MAX_INTRO_SHORT_LEN
            assert not generate_i18n._has_control_chars(intro), f'{lang}:{pid} control char in intro_short'
            assert not HANZI_RE.search(intro), f'{lang}:{pid} Hanzi leak in intro_short: {intro!r}'
            assert BANNED_RE.search(intro) is None, f'{lang}:{pid} banned word in intro_short: {intro!r}'
            assert intro.casefold() != base_intro_en.casefold(), (
                f'{lang}:{pid} intro_short copies English verbatim: {intro!r}'
            )
            if lang == 'ru':
                assert CYRILLIC_RE.search(intro), f'ru:{pid} intro_short lacks Cyrillic: {intro!r}'
            non_null_intros += 1

    assert non_null_intros == EXPECTED_NON_NULL_INTRO
    assert null_intros == EXPECTED_NULL_INTRO


@pytest.mark.parametrize('lang', TARGET_LANGS)
def test_canonical_landmark_names(lang):
    path = generate_i18n.sidecar_path(generate_i18n.SIDECAR_DIR, lang)
    entries = json.loads(path.read_text(encoding='utf-8'))['entries']
    for pid, expected_name in CANONICAL_NAMES[lang].items():
        assert entries[pid]['name'] == expected_name, f'{lang}:{pid} got {entries[pid]["name"]!r}'


def test_generate_i18n_check_passes_for_fresru_without_touching_other_langs():
    rc = generate_i18n.main([
        '--check',
        '--sidecar-dir', str(generate_i18n.SIDECAR_DIR),
        '--lang', 'fr,es,ru',
        '--require-all',
    ])
    assert rc == 0
