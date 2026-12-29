"""Tests for `knowledge/places/generate_i18n.py` (I18N-P1-DATA-BASE)."""
import hashlib
import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import generate_i18n  # noqa: E402
import placelib  # noqa: E402


def _make_base_places():
    return [
        {
            'id': 'pl_bj_gugong',
            'city': 'beijing',
            'category': 'attraction',
            'name_zh': '故宫博物院',
            'name_en': 'The Palace Museum',
            'intro_short_en': 'The imperial palace.',
        },
        {
            'id': 'pl_sh_waitan',
            'city': 'shanghai',
            'category': 'attraction',
            'name_zh': '外滩',
            'name_en': 'The Bund',
            'intro_short_en': None,
        },
    ]


def _write_base(tmp_path, places=None):
    path = tmp_path / 'LioPlaces.v1.json'
    doc = {'version': 'g2c-places-app.1', 'places': places if places is not None else _make_base_places()}
    path.write_text(json.dumps(doc, ensure_ascii=False), encoding='utf-8')
    return path


def _valid_sidecar(lang='ja', entries=None, **overrides):
    doc = {
        'schema': 'g2c-places-i18n.1',
        'base_version': 'g2c-places-app.1',
        'lang': lang,
        'generated_on': '2026-12-22',
        'entries': entries if entries is not None else {
            'pl_bj_gugong': {
                'name': '故宮博物院',
                'aliases': ['紫禁城'],
                'intro_short': '明・清時代の皇宮。',
                'review_status': 'spot_checked',
            },
            'pl_sh_waitan': {
                'name': None,
                'aliases': [],
                'intro_short': None,
                'review_status': 'ai_draft',
            },
        },
    }
    doc.update(overrides)
    return json.dumps(doc, ensure_ascii=False).encode('utf-8')


def test_canonical_language_constants_match_approved_7_langs():
    assert generate_i18n.CANONICAL_7_LANGS == ('zh', 'en', 'fr', 'ja', 'ru', 'es', 'ko')
    assert generate_i18n.CANONICAL_8_LANGS == ('zh', 'en', 'fr', 'ja', 'ru', 'es', 'ko', 'de')
    assert generate_i18n.SIDECAR_LANGS == ('fr', 'ja', 'ru', 'es', 'ko', 'de')
    assert 'ar' not in generate_i18n.CANONICAL_8_LANGS
    assert 'zh-Hant' not in generate_i18n.CANONICAL_8_LANGS
    assert generate_i18n.MAX_BYTES == 1_048_576


def test_reads_frozen_lio_places_v1_read_only_and_generates_valid_scaffolds(tmp_path):
    base_path = generate_i18n.BASE_APP_PATH
    assert base_path.is_file()
    before_sha256 = hashlib.sha256(base_path.read_bytes()).hexdigest()

    sidecar_dir = tmp_path / 'i18n'
    exit_code = generate_i18n.main([
        '--write',
        '--base', str(base_path),
        '--sidecar-dir', str(sidecar_dir),
        '--generated-on', '2026-12-22',
    ])
    assert exit_code == 0
    assert hashlib.sha256(base_path.read_bytes()).hexdigest() == before_sha256

    for lang in generate_i18n.SIDECAR_LANGS:
        out_file = generate_i18n.sidecar_path(sidecar_dir, lang)
        assert out_file.is_file()
        raw = out_file.read_bytes()
        assert len(raw) <= generate_i18n.MAX_BYTES
        doc = json.loads(raw.decode('utf-8'))
        assert doc['schema'] == 'g2c-places-i18n.1'
        assert doc['base_version'] == 'g2c-places-app.1'
        assert doc['lang'] == lang
        assert len(doc['entries']) == 694

    assert generate_i18n.main([
        '--check',
        '--base', str(base_path),
        '--sidecar-dir', str(sidecar_dir),
        '--require-all',
    ]) == 0
    assert hashlib.sha256(base_path.read_bytes()).hexdigest() == before_sha256


def test_write_with_translations_and_check_cli(tmp_path):
    base_path = _write_base(tmp_path)
    translations_path = tmp_path / 'translations.json'
    translations_path.write_text(json.dumps({
        'fr': {
            'pl_bj_gugong': {
                'name': 'Cité interdite',
                'aliases': ['Musée du Palais', 'Musée du Palais'],
                'intro_short': 'Ancien palais impérial.',
                'review_status': 'native_reviewed',
            }
        }
    }, ensure_ascii=False), encoding='utf-8')
    sidecar_dir = tmp_path / 'out'
    assert generate_i18n.main([
        '--write',
        '--base', str(base_path),
        '--sidecar-dir', str(sidecar_dir),
        '--lang', 'fr',
        '--generated-on', '2026-12-22',
        '--translations', str(translations_path),
    ]) == 0
    written = json.loads(generate_i18n.sidecar_path(sidecar_dir, 'fr').read_text(encoding='utf-8'))
    assert written['entries']['pl_bj_gugong'] == {
        'name': 'Cité interdite',
        'aliases': ['Musée du Palais'],
        'intro_short': 'Ancien palais impérial.',
        'review_status': 'native_reviewed',
    }
    assert written['entries']['pl_sh_waitan']['review_status'] == 'ai_draft'
    assert generate_i18n.main([
        '--check',
        '--base', str(base_path),
        '--sidecar-dir', str(sidecar_dir),
        '--lang', 'fr',
        '--require-all',
    ]) == 0


def test_validate_rejects_malformed_sidecars():
    base_ids = ['pl_bj_gugong', 'pl_sh_waitan']

    # Valid payload passes
    doc = generate_i18n.validate_sidecar_bytes(_valid_sidecar(), base_ids, expected_lang='ja')
    assert doc['lang'] == 'ja'

    # Duplicate keys
    dup_root = b'{"schema":"g2c-places-i18n.1","schema":"g2c-places-i18n.1","base_version":"g2c-places-app.1","lang":"ja","generated_on":"2026-12-22","entries":{}}'
    with pytest.raises(placelib.Invalid, match='duplicate'):
        generate_i18n.validate_sidecar_bytes(dup_root, base_ids, allow_partial=True)

    # Unknown root key / missing root key
    with pytest.raises(placelib.Invalid, match='unexpected root'):
        generate_i18n.validate_sidecar_bytes(_valid_sidecar(extra=1), base_ids)
    missing_root = json.loads(_valid_sidecar().decode('utf-8'))
    del missing_root['generated_on']
    with pytest.raises(placelib.Invalid, match='missing root'):
        generate_i18n.validate_sidecar_bytes(json.dumps(missing_root).encode('utf-8'), base_ids)

    # Wrong schema / base_version / lang / date / review_status
    with pytest.raises(placelib.Invalid, match='schema'):
        generate_i18n.validate_sidecar_bytes(_valid_sidecar(schema='g2c-places-i18n.2'), base_ids)
    with pytest.raises(placelib.Invalid, match='base_version'):
        generate_i18n.validate_sidecar_bytes(_valid_sidecar(base_version='g2c-places-app.2'), base_ids)
    for bad_lang in ('zh', 'en', 'ar', 'pt', 'ja-JP'):
        with pytest.raises(placelib.Invalid, match='lang'):
            generate_i18n.validate_sidecar_bytes(_valid_sidecar(lang=bad_lang), base_ids)
    with pytest.raises(placelib.Invalid, match='generated_on'):
        generate_i18n.validate_sidecar_bytes(_valid_sidecar(generated_on='2026-02-30'), base_ids)
    with pytest.raises(placelib.Invalid, match='review_status'):
        generate_i18n.validate_sidecar_bytes(
            _valid_sidecar(entries={
                'pl_bj_gugong': {'name': 'X', 'aliases': [], 'intro_short': None, 'review_status': 'approved'},
                'pl_sh_waitan': {'name': None, 'aliases': [], 'intro_short': None, 'review_status': 'ai_draft'},
            }),
            base_ids,
        )

    # Control characters & NUL byte
    with pytest.raises(placelib.Invalid, match='control'):
        generate_i18n.validate_sidecar_bytes(
            _valid_sidecar(entries={
                'pl_bj_gugong': {'name': 'Bad\nName', 'aliases': [], 'intro_short': None, 'review_status': 'ai_draft'},
                'pl_sh_waitan': {'name': None, 'aliases': [], 'intro_short': None, 'review_status': 'ai_draft'},
            }),
            base_ids,
        )
    with pytest.raises(placelib.Invalid, match='NUL'):
        generate_i18n.validate_sidecar_bytes(_valid_sidecar() + b'\x00', base_ids)

    # Oversize & over-deep nesting
    with pytest.raises(placelib.Invalid, match='exceeds'):
        generate_i18n.validate_sidecar_bytes(b' ' * (generate_i18n.MAX_BYTES + 1), base_ids)
    with pytest.raises(placelib.Invalid, match='nesting depth'):
        generate_i18n.validate_sidecar_bytes(
            _valid_sidecar(entries={
                'pl_bj_gugong': {'name': 'X', 'aliases': [['nested']], 'intro_short': None, 'review_status': 'ai_draft'},
                'pl_sh_waitan': {'name': None, 'aliases': [], 'intro_short': None, 'review_status': 'ai_draft'},
            }),
            base_ids,
        )

    # Missing place coverage and unknown place_id
    with pytest.raises(placelib.Invalid, match='missing 1 place'):
        generate_i18n.validate_sidecar_bytes(
            _valid_sidecar(entries={
                'pl_bj_gugong': {'name': 'X', 'aliases': [], 'intro_short': None, 'review_status': 'ai_draft'},
            }),
            base_ids,
        )
    with pytest.raises(placelib.Invalid, match='unknown place_id'):
        generate_i18n.validate_sidecar_bytes(
            _valid_sidecar(entries={
                'pl_bj_gugong': {'name': 'X', 'aliases': [], 'intro_short': None, 'review_status': 'ai_draft'},
                'pl_sh_waitan': {'name': None, 'aliases': [], 'intro_short': None, 'review_status': 'ai_draft'},
                'pl_xx_invented': {'name': 'Y', 'aliases': [], 'intro_short': None, 'review_status': 'ai_draft'},
            }),
            base_ids,
        )


def test_check_cli_require_all_and_corrupt_sidecar(tmp_path):
    base_path = _write_base(tmp_path)
    empty_dir = tmp_path / 'empty'
    empty_dir.mkdir()

    # Empty dir without --require-all succeeds after validating base
    assert generate_i18n.main(['--check', '--base', str(base_path), '--sidecar-dir', str(empty_dir)]) == 0
    # With --require-all it fails
    assert generate_i18n.main(['--check', '--base', str(base_path), '--sidecar-dir', str(empty_dir), '--require-all']) == 1

    # Corrupt file fails even without --require-all
    bad_file = generate_i18n.sidecar_path(empty_dir, 'ko')
    bad_file.write_text('{"schema": "wrong"}', encoding='utf-8')
    assert generate_i18n.main(['--check', '--base', str(base_path), '--sidecar-dir', str(empty_dir)]) == 1
