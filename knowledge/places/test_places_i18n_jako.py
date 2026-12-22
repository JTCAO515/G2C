"""Contract and translation quality tests for `ja` and `ko` place sidecars (I18N-P4-PLACES-JAKO)."""
import hashlib
import json
from pathlib import Path
import re
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import generate_i18n  # noqa: E402

FROZEN_BASE_SHA256 = 'fa2156717e3da37b63a5967efd3d7dbb3ace44a747c604e6e520d275ffa8eabe'
TARGET_MAX_BYTES = 200 * 1024
EXPECTED_GENERATED_ON = '2026-12-22'
EXPECTED_TOTAL_PLACES = 474
EXPECTED_NON_NULL_INTROS = 390

RE_JA_CHAR = re.compile(r'[\u3040-\u30ff\u4e00-\u9fff]')
RE_HIRAGANA = re.compile(r'[\u3040-\u309f]')
RE_KANA = re.compile(r'[\u3040-\u30ff]')
RE_HANGUL = re.compile(r'[\uac00-\ud7af]')
RE_CJK = re.compile(r'[\u4e00-\u9fff]')
RE_BACKEND_TERMS = re.compile(
    r'\b(json|schema|api|sql|backend|prompt|llm|placeholder|todo|tbd|amap|gaode|place_id|lioplaces|ai_draft|undefined|exception)\b',
    re.IGNORECASE,
)

# Simplified-only and Traditional-only characters that should not leak into standard Japanese text.
JA_SIMPLIFIED_ONLY = frozenset(
    '宫馆园观广场长东华门开关风鸟马龙鱼铁银桥乐佛发历边岛县亚图经线厅卖价书庆阳陕汉云贵丽兰头黑'
    '艺创实专满丰荣净灵圣贤德斋严岭屿滩溪窑烟响钟戏缝饰进运达远过还这们从对说时站饭饺汤烧烤鸭鸡鲜庙坛层滨沧沪苏广厦龟齿樱泽遗汇术'
)
JA_TRADITIONAL_ONLY = frozenset(
    '區學國體點萬臺灣鐵樂發歷舊邊縣亞圖經廳賣價藝實專滿豐榮淨靈嚴澤廣觀關驛麵燒鴨雞黑德齋龜齒櫻澀'
)


def _load_base():
    base_path = generate_i18n.BASE_APP_PATH
    raw = base_path.read_bytes()
    assert hashlib.sha256(raw).hexdigest() == FROZEN_BASE_SHA256
    version, places = generate_i18n.load_base_places(base_path)
    assert version == 'g2c-places-app.1'
    assert len(places) == EXPECTED_TOTAL_PLACES
    return places


def _load_sidecar(lang, base_ids):
    path = generate_i18n.sidecar_path(generate_i18n.SIDECAR_DIR, lang)
    assert path.is_file(), f'missing sidecar: {path}'
    raw = path.read_bytes()
    assert len(raw) <= generate_i18n.MAX_BYTES
    assert len(raw) <= TARGET_MAX_BYTES, f'{lang} sidecar exceeds 200 KB target: {len(raw)} bytes'
    assert not raw.startswith(b'\xef\xbb\xbf')
    assert b'\r' not in raw
    doc = generate_i18n.validate_sidecar_bytes(raw, base_ids, expected_lang=lang, allow_partial=False)
    assert doc['schema'] == 'g2c-places-i18n.1'
    assert doc['base_version'] == 'g2c-places-app.1'
    assert doc['generated_on'] == EXPECTED_GENERATED_ON
    assert doc['lang'] == lang
    return doc


@pytest.mark.parametrize('lang', ['ja', 'ko'])
def test_sidecar_coverage_contract_and_size(lang):
    places = _load_base()
    base_by_id = {p['id']: p for p in places}
    doc = _load_sidecar(lang, list(base_by_id.keys()))

    entries = doc['entries']
    assert len(entries) == EXPECTED_TOTAL_PLACES
    assert set(entries.keys()) == set(base_by_id.keys())

    non_null_intros = 0
    for place_id, entry in entries.items():
        base = base_by_id[place_id]
        assert set(entry.keys()) == {'name', 'aliases', 'intro_short', 'review_status'}
        assert entry['review_status'] == 'ai_draft'

        name = entry['name']
        assert isinstance(name, str) and name.strip() == name and len(name) > 0
        assert len(name) <= generate_i18n.MAX_NAME_LEN
        assert name != base['name_en']
        assert not RE_BACKEND_TERMS.search(name), f'{lang}:{place_id}.name has forbidden term: {name}'

        aliases = entry['aliases']
        assert isinstance(aliases, list) and len(aliases) <= generate_i18n.MAX_ALIASES_PER_ENTRY
        assert len(aliases) == len(set(aliases)), f'{lang}:{place_id}.aliases has duplicates'
        for alias in aliases:
            assert isinstance(alias, str) and alias.strip() == alias and len(alias) > 0
            assert not RE_BACKEND_TERMS.search(alias), f'{lang}:{place_id}.alias has forbidden term: {alias}'

        base_has_intro = bool(base.get('intro_short_en') or base.get('intro_short_zh'))
        intro = entry['intro_short']
        if base_has_intro:
            non_null_intros += 1
            assert isinstance(intro, str) and intro.strip() == intro and len(intro) > 0
            assert len(intro) <= generate_i18n.MAX_INTRO_SHORT_LEN
            assert intro != base['intro_short_en'], f'{lang}:{place_id}.intro_short copies EN'
            assert intro != base['intro_short_zh'], f'{lang}:{place_id}.intro_short copies ZH'
            assert not RE_BACKEND_TERMS.search(intro), f'{lang}:{place_id}.intro_short has forbidden term: {intro}'
        else:
            assert intro is None, f'{lang}:{place_id}.intro_short must stay null when base intro is null'

        texts = [name, *aliases, *([intro] if intro is not None else [])]
        if lang == 'ja':
            assert RE_JA_CHAR.search(name), f'ja:{place_id}.name lacks Japanese chars: {name}'
            if intro is not None:
                assert RE_HIRAGANA.search(intro), f'ja:{place_id}.intro_short lacks hiragana: {intro}'
            for txt in texts:
                assert not (set(txt) & JA_SIMPLIFIED_ONLY), (
                    f'ja:{place_id} contains simplified-only chars: {sorted(set(txt) & JA_SIMPLIFIED_ONLY)} in {txt}'
                )
                assert not (set(txt) & JA_TRADITIONAL_ONLY), (
                    f'ja:{place_id} contains traditional-only chars: {sorted(set(txt) & JA_TRADITIONAL_ONLY)} in {txt}'
                )
        else:
            assert RE_HANGUL.search(name), f'ko:{place_id}.name lacks Hangul: {name}'
            if intro is not None:
                assert RE_HANGUL.search(intro), f'ko:{place_id}.intro_short lacks Hangul: {intro}'
            for txt in texts:
                assert not RE_CJK.search(txt), f'ko:{place_id} leaks CJK Hanzi: {txt}'
                assert not RE_KANA.search(txt), f'ko:{place_id} leaks Japanese kana: {txt}'

    assert non_null_intros == EXPECTED_NON_NULL_INTROS


def test_landmark_samples_and_cli_check():
    places = _load_base()
    base_ids = [p['id'] for p in places]
    ja = _load_sidecar('ja', base_ids)['entries']
    ko = _load_sidecar('ko', base_ids)['entries']

    assert ja['pl_bj_gugong']['name'] == '故宮博物院（紫禁城）'
    assert ja['pl_bj_badaling']['name'] == '万里の長城・八達嶺'
    assert ja['pl_sh_waitan']['name'] == '外灘'
    assert '兵馬俑博物館' in ja['pl_xa_qinshihuang_diling']['aliases']

    assert ko['pl_bj_gugong']['name'] == '자금성 (고궁박물원)'
    assert ko['pl_bj_badaling']['name'] == '만리장성 팔달령'
    assert ko['pl_xa_qinshihuang_diling']['name'] == '진시황 병마용 박물관'
    assert ko['pl_sh_waitan']['name'] == '와이탄'

    assert generate_i18n.main(['--check', '--sidecar-dir', str(generate_i18n.SIDECAR_DIR)]) == 0
    assert hashlib.sha256(generate_i18n.BASE_APP_PATH.read_bytes()).hexdigest() == FROZEN_BASE_SHA256
    assert len(json.loads(generate_i18n.BASE_APP_PATH.read_text(encoding='utf-8'))['places']) == EXPECTED_TOTAL_PLACES
