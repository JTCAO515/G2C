"""CI regression, recall, morphology, anti-ReDoS, latency, and RSS gate for B114 multilingual retrieval.

Covers:
  - Packaged #KB68 (`china_travel_8lang_synonyms.v1.json`) and supplement (`china_travel_8lang_supplement.v1.json`)
    integrity, compliance hygiene, immutability, and Docker source-context packaging.
  - 43 newly added R17 city/county slugs (PR #3779) across `_CITY_ALIASES` and all 8 languages.
  - `MAX_LIMIT = 8000` validation and downward compatibility.
  - Korean (`ko`) & Russian (`ru`) morphology, compound splitting, corpus-driven NIKL/Palladius
    Pinyin reverse maps, and homograph disambiguation guards.
  - Japanese (`ja`), German (`de`), French (`fr`), Spanish (`es`), Traditional Chinese (`zh-Hant`),
    Simplified Chinese (`zh`), and English (`en`) non-regression and short-phrase fallback.
  - Strict performance (`p95 < 25 ms` at 3,142 and synthetic 4,800 entries), anti-ReDoS, and
    memory (`< 15 MiB` extra live/peak allocation) redlines.
"""
from __future__ import annotations

import gc
import json
from pathlib import Path
import re
import sys
import threading
import time
import tracemalloc
import unicodedata
import weakref

import pytest

from cj_api import _multilingual_lexicon as mlex
from cj_api import domain_kb_grounding as grounding
from cj_api import domain_knowledge as dk

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
from deploy.build import exported  # noqa: E402

R17_NEW_CITY_SLUGS: dict[str, str] = {
    'bozhou': '亳州',
    'changshu': '常熟',
    'chuxiong': '楚雄',
    'dandong': '丹东',
    'dezhou': '德州',
    'enshi': '恩施',
    'hetian': '和田',
    'hezhou': '贺州',
    'huaian': '淮安',
    'huaihua': '怀化',
    'jianshui': '建水',
    'jiujiang': '九江',
    'jixi': '绩溪',
    'kunshan': '昆山',
    'kuqa': '库车',
    'libo': '荔波',
    'linyi': '临沂',
    'lvliang': '吕梁',
    'mangshi': '芒市',
    'mengzi': '蒙自',
    'moganshan': '莫干山',
    'mohe': '漠河',
    'nanchong': '南充',
    'nyingchi': '林芝',
    'puer': '普洱',
    'putian': '莆田',
    'rizhao': '日照',
    'shaoshan': '韶山',
    'shaxi': '沙溪',
    'shennongjia': '神农架',
    'shunde': '顺德',
    'taizhou_js': '泰州',
    'tongren': '铜仁',
    'tunxi': '屯溪',
    'wudangshan': '武当山',
    'wuhu': '芜湖',
    'wutaishan': '五台山',
    'xidi': '西递',
    'xuchang': '许昌',
    'yichang': '宜昌',
    'yuxi': '玉溪',
    'zhongwei': '中卫',
    'zibo': '淄博',
}


@pytest.fixture(scope='module')
def loaded_kb():
    kb = dk.load_domain_kb()
    dk._get_search_index(kb)
    return kb


def test_packaged_lexicon_and_supplement_integrity_hygiene_and_docker_export():
    """#KB68 & supplement packs load fail-closed, stay deeply frozen, pass hygiene, and ship in backend export."""
    assert mlex.PRIMARY_LEXICON_PATH.is_file()
    assert mlex.SUPPLEMENT_LEXICON_PATH.is_file()

    # Zero-tolerance hygiene scan across both packaged JSON assets (incl. no internal ticket tags).
    banned_tokens = ('ht' + 'tp://', 'the' + 'paper.cn', '\x61nthropic', '\x63laude', 'b114-recall' + '-koru')
    for path in (mlex.PRIMARY_LEXICON_PATH, mlex.SUPPLEMENT_LEXICON_PATH):
        raw = path.read_text(encoding='utf-8')
        low = raw.casefold()
        for tok in banned_tokens:
            assert tok not in low, f'Forbidden token {tok!r} found in {path.name}'
        # Fail-closed duplicate key parser
        doc = mlex._strict_load_json(path)
        assert isinstance(doc, dict)

    primary = mlex._strict_load_json(mlex.PRIMARY_LEXICON_PATH)
    assert len(primary['cities_100']) == 100
    assert len(primary['top60_venues']) >= 60
    assert len(primary['policy_transport_payment_terms']) >= 300
    for section_key in ('cities_100', 'top60_venues', 'policy_transport_payment_terms'):
        for item in primary[section_key]:
            for lg in ('ko', 'ru', 'ja', 'de', 'fr', 'es'):
                assert item.get(lg), f'Empty {lg} aliases in {section_key}: {item}'
            if section_key == 'cities_100':
                assert item.get('aliases_en') and item.get('aliases_zh')
            elif section_key == 'top60_venues':
                assert item.get('aliases_en') and item.get('aliases_zh')
            else:
                assert item.get('canonical_en') and item.get('canonical_zh')

    supp = mlex._strict_load_json(mlex.SUPPLEMENT_LEXICON_PATH)
    assert len(supp['t2s_chars']['src']) == len(supp['t2s_chars']['dst'])
    assert len(supp['t2s_chars']['src']) >= 3000
    assert len(supp['pinyin_syllables']) >= 400
    assert len(supp['extra_cities_and_provinces']) >= 135

    lex = mlex.load_multilingual_lexicon()
    with pytest.raises(TypeError):
        lex.exact_map['ko']['test'] = ((), (), None)  # type: ignore[index]
    with pytest.raises(TypeError):
        lex.t2s_trans[ord('門')] = ord('门')  # type: ignore[index]

    # Verify dead legacy helpers were removed from domain_knowledge.py (P2-2).
    assert not hasattr(dk, '_compile_query')
    assert not hasattr(dk, '_score_query')

    # Verify deploy/build.py exports module + both data files into Docker context without touching Dockerfile.
    assert exported(Path('backend/cj_api/_multilingual_lexicon.py'))
    assert exported(Path('backend/cj_api/data/china_travel_8lang_synonyms.v1.json'))
    assert exported(Path('backend/cj_api/data/china_travel_8lang_supplement.v1.json'))


def test_r17_43_new_cities_aliases_and_multilingual_coverage():
    """All 43 newly added R17 city/county slugs resolve cleanly in `_CITY_ALIASES` and 8-lang supplement."""
    assert len(R17_NEW_CITY_SLUGS) == 43
    for slug, zh_name in R17_NEW_CITY_SLUGS.items():
        assert dk._normalize_city_key(slug) == slug, f'slug {slug!r} did not normalize to itself'
        assert dk._normalize_city_key(zh_name) == slug, f'zh {zh_name!r} did not map to {slug!r}'

    # Common spelling variants
    assert dk._normalize_city_key('Hotan') == 'hetian'
    assert dk._normalize_city_key("Huai'an") == 'huaian'
    assert dk._normalize_city_key('Kucha') == 'kuqa'
    assert dk._normalize_city_key('Linzhi') == 'nyingchi'
    assert dk._normalize_city_key("Pu'er") == 'puer'
    assert dk._normalize_city_key('Wudang') == 'wudangshan'
    assert dk._normalize_city_key('Wutai') == 'wutaishan'
    assert dk._normalize_city_key('鸡西') == 'jixi'

    # Ensure existing Yangtze Delta exact region set was NOT mutated (contract checked in test_domain_knowledge_kb.py).
    assert len(dk._REGION_CITY_SETS['yangtze_delta']) == 21

    # Check multilingual aliases for R17 cities in loaded lexicon
    lex = mlex.load_multilingual_lexicon()
    assert lex.exact_map['ko']['린즈'][2] == 'nyingchi'
    assert lex.exact_map['ru']['линьчжи'][2] == 'nyingchi'
    assert lex.exact_map['ko']['우당산'][2] == 'wudangshan'
    assert lex.exact_map['ru']['уданшань'][2] == 'wudangshan'
    assert lex.exact_map['ko']['모허'][2] == 'mohe'
    assert lex.exact_map['ru']['мохэ'][2] == 'mohe'
    assert lex.exact_map['ko']['순더'][2] == 'shunde'
    assert lex.exact_map['ru']['цзыбо'][2] == 'zibo'
    # Verify '푸톈' was NOT hijacked from Futian (Shenzhen)
    assert lex.exact_map['ko']['푸톈시'][2] == 'putian'


def test_max_limit_8000_downward_compatible(loaded_kb):
    """`MAX_LIMIT` is raised to 8000 for R17 4,800-entry readiness while preserving strict fail-closed validation."""
    assert dk.MAX_LIMIT == 8000
    all_entries = dk.search_domain_entries(limit=8000)
    assert len(all_entries) == len(loaded_kb.entries)
    with pytest.raises(dk.DomainKnowledgeError, match='invalid_limit'):
        dk.search_domain_entries(limit=8001)
    with pytest.raises(dk.DomainKnowledgeError, match='invalid_limit'):
        dk.search_domain_entries(limit=0)


def test_language_detection_and_script_folding():
    """Script/language detector accurately separates all 9 languages without misclassifying English loanwords."""
    assert mlex.detect_query_language('Can I use Alipay at a café in Beijing?') == 'en'
    assert mlex.detect_query_language('北京浦东机场240小时过境免签') == 'zh'
    assert mlex.detect_query_language('請問哈爾濱機場計程車和故宮門票預約怎麼辦？') == 'zh-Hant'
    assert mlex.detect_query_language('상하이 푸둥공항에서 240시간 무비자 경유 가능한가요?') == 'ko'
    assert mlex.detect_query_language('Можно ли оплатить Алипэем в Пекине?') == 'ru'
    assert mlex.detect_query_language('北京の故宮博物院のチケット予約方法を教えてください') == 'ja'
    assert mlex.detect_query_language('Wie buche ich Zugtickets mit Reisepass über 12306?') == 'de'
    assert mlex.detect_query_language("Comment réserver un billet pour la Cité interdite à Pékin ?") == 'fr'
    assert mlex.detect_query_language('¿Cómo puedo obtener reembolso de impuestos en Shanghái?') == 'es'

    # Traditional Chinese & Japanese Shinjitai folding
    assert mlex.fold_traditional_to_simplified('哈爾濱國際機場門票預約') == '哈尔滨国际机场门票预约'
    assert mlex.fold_traditional_to_simplified('広州駅 鉄道 薬局') == '广州站 铁道 药局'


def test_korean_morphology_homograph_guards_and_recall(loaded_kb):
    """Korean NFD/NFC normalization, 2-pass stripping, compound splitting, homograph guards, and top-5 recall."""
    sidx = dk._get_search_index(loaded_kb)
    lex = mlex.load_multilingual_lexicon()

    # NFC vs NFD Hangul decomposition yields identical retrieval results
    q_nfc = '상하이 푸둥공항에서 240시간 무비자 환승이 가능한가요?'
    q_nfd = unicodedata.normalize('NFD', q_nfc)
    res_nfc = dk.search_domain_entries(query=q_nfc, limit=5)
    res_nfd = dk.search_domain_entries(query=q_nfd, limit=5)
    assert res_nfc and [r['id'] for r in res_nfc] == [r['id'] for r in res_nfd]

    # Protected roots & homograph guards
    cands_sh, _ = mlex._strip_korean_token('상하이', lex)
    assert cands_sh == ['상하이']
    cands_card, head_card = mlex._strip_korean_token('카드사', lex)
    assert 'temple' not in head_card, f"'카드사' must never emit 'temple': {cands_card}, {head_card}"

    blocked_ko_pairs = (
        ('다리', 'dali'), ('소주', 'suzhou'), ('지난', 'jinan'),
        ('무한', 'wuhan'), ('구강', 'jiujiang'), ('호주', 'huzhou'),
        ('저장', 'zhejiang'), ('오진', 'wuzhen'), ('유방', 'weifang'),
        ('개봉', 'kaifeng'), ('대리', 'dali'), ('신장', 'xinjiang'),
        ('서장', 'tibet'), ('진화', 'jinhua'), ('금화', 'jinhua'),
        ('건수', 'jianshui'), ('회화', 'huaihua'), ('이리', 'yili'),
    )
    for blocked_ko, wrong_city in blocked_ko_pairs:
        assert blocked_ko not in lex.exact_map['ko'], f'Homograph {blocked_ko!r} must stay blocked'
        exp = mlex.expand_foreign_query(
            f'{blocked_ko} 여행',
            'ko',
            kb_df_fn=lambda t: (sidx.ascii_spans.get(t, 0) & dk._SPAN_LEN_MASK),
            kb_title_meta_vocab=sidx.title_meta_vocab,
            city_keys=sidx.city_keys,
            pinyin_ko_rev=sidx.pinyin_ko_rev,
            pinyin_ru_rev=sidx.pinyin_ru_rev,
            normalize_ascii_fn=dk._normalize_ascii_text,
            lex=lex,
        )
        en_set = {t for t, _ in exp.en_terms}
        assert wrong_city not in exp.detected_cities, f'{blocked_ko!r} leaked city {wrong_city!r}'
        assert wrong_city not in en_set, f'{blocked_ko!r} leaked {wrong_city!r} into en_terms={en_set}'

    # End-to-end Korean retrieval across core travel domains
    ko_checks = [
        ('상하이 푸둥공항 240시간 무비자 경유 출입국 심사', {'transit-hubs-and-ports-240h', 'policies-and-safety'}),
        ('알리페이 위챗페이 해외 신용카드 등록 및 결제 한도', {'payments-tax-refund-and-shopping', 'services-and-channels'}),
        ('중국 고속철 12306 외국인 여권 기차표 예매 방법', {'transport', 'policies-and-safety', 'accessibility-senior-and-solo-travel'}),
        ('베이징 자금성 고궁박물원 외국인 여권 티켓 예약', {'attractions-booking-master'}),
        ('땅콩 알레르기 중국 식당 교차오염 주의사항', {'food-and-allergens'}),
        ('베이징 협화병원 국제진료부 외국인 예약 및 120 응급', {'care-and-wellness', 'policies-and-safety'}),
    ]
    for query, expected_domains in ko_checks:
        hits = dk.search_domain_entries(query=query, limit=5)
        assert hits, f'No results for Korean query: {query}'
        hit_domains = {h['domain_dir'] for h in hits}
        assert hit_domains & expected_domains, (
            f'Korean query {query!r} returned domains {hit_domains}, expected overlap with {expected_domains}'
        )


def test_russian_morphology_palladius_reverse_and_recall(loaded_kb):
    """Russian case inflections, ё->е folding, Palladius reverse Pinyin lookup, and top-5 recall."""
    sidx = dk._get_search_index(loaded_kb)
    assert len(sidx.pinyin_ru_rev) >= 200
    assert len(sidx.pinyin_ko_rev) >= 200

    # End-to-end Russian retrieval across core travel domains (including inflected city/noun forms)
    ru_checks = [
        ('Безвизовый транзит 240 часов в аэропорту Пудун Шанхая', {'transit-hubs-and-ports-240h', 'policies-and-safety'}),
        ('Как привязать иностранную карту к Алипэй и Вичат Пэй в Китае?', {'payments-tax-refund-and-shopping'}),
        ('Покупка билетов на скоростной поезд 12306 по загранпаспорту', {'transport', 'policies-and-safety', 'accessibility-senior-and-solo-travel'}),
        ('Бронирование билетов в Запретный город в Пекине для иностранцев', {'attractions-booking-master'}),
        ('Аллергия на арахис и перекрёстное загрязнение в китайских ресторанах', {'food-and-allergens'}),
        ('Возврат налога такс-фри при вылете из Шанхая', {'payments-tax-refund-and-shopping'}),
        ('Международное отделение больницы и скорая помощь 120 в Пекине', {'care-and-wellness', 'policies-and-safety'}),
    ]
    for query, expected_domains in ru_checks:
        hits = dk.search_domain_entries(query=query, limit=5)
        assert hits, f'No results for Russian query: {query}'
        hit_domains = {h['domain_dir'] for h in hits}
        assert hit_domains & expected_domains, (
            f'Russian query {query!r} returned domains {hit_domains}, expected overlap with {expected_domains}'
        )


def test_de_fr_es_ja_zh_hant_short_phrase_and_homograph_guards(loaded_kb):
    """Verify non-regression and guards across German, French, Spanish, Japanese, and Traditional Chinese."""
    sidx = dk._get_search_index(loaded_kb)
    lex = mlex.load_multilingual_lexicon()

    # German 'fahre' must NEVER map to 'ferry' (Fähre)
    exp_de = mlex.expand_foreign_query(
        'Ich fahre mit dem Hochgeschwindigkeitszug nach Peking',
        'de',
        kb_df_fn=lambda t: (sidx.ascii_spans.get(t, 0) & dk._SPAN_LEN_MASK),
        kb_title_meta_vocab=sidx.title_meta_vocab,
        city_keys=sidx.city_keys,
        pinyin_ko_rev=sidx.pinyin_ko_rev,
        pinyin_ru_rev=sidx.pinyin_ru_rev,
        normalize_ascii_fn=dk._normalize_ascii_text,
        lex=lex,
    )
    de_terms = {t for t, _ in exp_de.en_terms}
    assert 'ferry' not in de_terms
    assert 'beijing' in de_terms

    # Short foreign Latin phrases without stopwords still trigger foreign dictionary fallback
    fr_hits = dk.search_domain_entries(query='Cité interdite', limit=5)
    assert fr_hits and any(h['domain_dir'] == 'attractions-booking-master' for h in fr_hits)
    es_hits = dk.search_domain_entries(query='Ciudad Prohibida', limit=5)
    assert es_hits and any(h['domain_dir'] == 'attractions-booking-master' for h in es_hits)

    # Japanese Shinjitai + Katakana + dictionary
    ja_hits = dk.search_domain_entries(query='浦東空港 240時間 トランジットビザ', limit=5)
    assert ja_hits and any(h['domain_dir'] in {'transit-hubs-and-ports-240h', 'policies-and-safety'} for h in ja_hits)

    # Traditional Chinese HK/TW regional folding
    zh_hant_hits = dk.search_domain_entries(query='請問上海浦東機場搭計程車和退稅流程？', limit=5)
    assert zh_hant_hits

    # Pure English stopword queries strictly return empty
    assert dk.search_domain_entries(query='the of and in', limit=5) == []

    # Tag filtering works accurately without `by_tag_mask`
    tagged = dk.search_domain_entries(tags=['beijing', 'transport'], limit=10)
    assert tagged
    for item in tagged:
        assert 'beijing' in item['tags'] and 'transport' in item['tags']


def test_anti_redos_latency_p95_under_25ms_at_3142_and_4800_entries(loaded_kb):
    """Adversarial queries stay anti-ReDoS and mixed 9-lang p95 latency stays strictly < 25 ms."""
    # Oversized query fails closed
    with pytest.raises(dk.DomainKnowledgeError, match='exceeds_max_length'):
        dk.search_domain_entries(query='상' * (dk.MAX_QUERY_CHARS + 1), limit=5)

    # Adversarial 512-char ReDoS stress probes across scripts
    adversarial_queries = [
        ('상하이공항역' * 85)[:512],
        ('аэропортупекина ' * 32)[:512],
        ('Krankenhausbegleitungsteuerrueckerstattung ' * 12)[:512],
        ('故宮博物院門票預約浦東機場退稅' * 36)[:512],
        ('a' * 250 + ' ' + '!' * 250)[:512],
        ("l'l'l'l'" * 64)[:512],
    ]
    for adv in adversarial_queries:
        t0 = time.perf_counter()
        dk.search_domain_entries(query=adv, limit=5)
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        assert elapsed_ms < 25.0, f'Adversarial query took {elapsed_ms:.2f}ms (>= 25ms): {adv[:40]!r}'

    # Mixed 9-language realistic query workload
    workload = [
        'Can I use Alipay and foreign Visa card in Shanghai?',
        'How does the 240-hour visa-free transit work at Beijing Daxing airport?',
        '北京故宫博物院外籍护照怎么预约门票？',
        '上海浦東機場240小時過境免簽和離境退稅怎麼辦理？',
        '상하이 푸둥공항 240시간 무비자 경유 및 알리페이 결제',
        '베이징 자금성 외국인 여권 티켓 예약과 12306 고속열차',
        '청두 판다 기지 입장권 예약과 땅콩 알레르기 주의사항',
        'Безвизовый транзит 240 часов через аэропорт Пекина и Шанхая',
        'Оплата Алипэй иностранной картой и возврат налога в Китае',
        'Бронирование билетов на скоростной поезд 12306 и Запретный город',
        '上海浦東空港の240時間トランジットビザとアリペイ設定方法',
        '北京の故宮博物院チケット予約とピーナッツアレルギー対策',
        'Wie funktioniert der 240-Stunden visafreie Transit am Flughafen Peking?',
        'Zugtickets über 12306 buchen und Steuerrückerstattung in Shanghai',
        'Comment réserver la Cité interdite et payer avec Alipay à Pékin ?',
        'Transit sans visa de 240 heures à Shanghai Pudong et train 12306',
        '¿Cómo funciona el tránsito sin visa de 240 horas en Shanghái?',
        'Reservar billetes de tren de alta velocidad 12306 y Alipay en China',
    ] * 5  # 90 queries

    # Warm-up
    dk.search_domain_entries(query=workload[0], limit=5)

    latencies_ms: list[float] = []
    for q in workload:
        t0 = time.perf_counter()
        res = dk.search_domain_entries(query=q, limit=5)
        latencies_ms.append((time.perf_counter() - t0) * 1000.0)
        assert res, f'Empty result on realistic benchmark query: {q!r}'

    latencies_ms.sort()
    p95_3142 = latencies_ms[int(0.95 * (len(latencies_ms) - 1))]
    assert p95_3142 < 25.0, f'3,142-entry p95 latency {p95_3142:.2f}ms exceeded 25ms gate'

    # Synthetic 4,800-entry scaling check (in-memory without mutating corpus on disk)
    entries_4800 = (loaded_kb.entries + loaded_kb.entries[: 4800 - len(loaded_kb.entries)])[:4800]
    kb4800 = dk.DomainKnowledgeBase(
        root=loaded_kb.root,
        corpus_sha256='synthetic-4800-perf-gate',
        index=loaded_kb.index,
        domains=loaded_kb.domains,
        entries=entries_4800,
        entries_by_id=loaded_kb.entries_by_id,
    )
    sidx4800 = dk._build_compact_search_index(kb4800)
    lat_4800: list[float] = []
    for q in workload[:36]:
        t0 = time.perf_counter()
        _, en_t, zh_t, sc, ppat, zphr = dk._prepare_bm25_query(q, sidx4800)
        scores = dk._score_bm25f_query(
            kb4800,
            sidx4800,
            en_terms=en_t,
            zh_terms=zh_t,
            scope_mask=sidx4800.all_mask,
            phrase_pattern=ppat,
            zh_phrase=zphr,
            soft_city_slugs=sc,
        )
        lat_4800.append((time.perf_counter() - t0) * 1000.0)
        assert scores
    lat_4800.sort()
    p95_4800 = lat_4800[int(0.95 * (len(lat_4800) - 1))]
    assert p95_4800 < 25.0, f'4,800-entry p95 latency {p95_4800:.2f}ms exceeded 25ms gate'


def test_extra_memory_budget_under_15_mib():
    """Lexicon + compact search index + grounding overlay stays strictly < 15 MiB extra memory."""
    kb = dk.load_domain_kb()
    mlex.clear_multilingual_lexicon_cache()
    dk._SEARCH_INDEX_CACHE.clear()
    grounding.clear_grounding_index_cache()
    gc.collect()

    tracemalloc.start()
    try:
        base_cur, _ = tracemalloc.get_traced_memory()
        mlex.load_multilingual_lexicon()
        dk._get_search_index(kb)
        grounding._get_inverted_index(None)
        gc.collect()
        after_cur, peak_bytes = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()

    live_delta_mib = (after_cur - base_cur) / (1024 * 1024)
    peak_delta_mib = (peak_bytes - base_cur) / (1024 * 1024)
    assert live_delta_mib < 15.0, f'Extra live memory {live_delta_mib:.2f} MiB >= 15 MiB budget'
    assert peak_delta_mib < 15.0, f'Extra peak memory {peak_delta_mib:.2f} MiB >= 15 MiB budget'


def test_p1_1_adversarial_koru_everyday_homograph_no_hijack(loaded_kb):
    """P1-1: 6 real-world ko/ru everyday homograph queries never emit false city/weekday/island terms or hijack Lio."""
    sidx = dk._get_search_index(loaded_kb)
    lex = mlex.load_multilingual_lexicon()
    df_fn = lambda t: (sidx.ascii_spans.get(t, 0) & dk._SPAN_LEN_MASK)

    adversarial_cases = [
        ('지난 주에 신청한 비자 확인', 'ko', 'jinan', {'policies-and-safety', 'transit-hubs-and-ports-240h', 'living-and-expat-ops'}),
        ('В отеле не дали регистрацию для иностранца', 'ru', 'dali', {'living-and-expat-ops', 'policies-and-safety', 'community-and-pitfalls'}),
        ('Среди всех приложений какое лучше для такси', 'ru', 'wednesday', {'transport', 'services-and-channels', 'accessibility-senior-and-solo-travel'}),
        ('무한 데이터 유심 중국', 'ko', 'wuhan', {'services-and-channels', 'accessibility-senior-and-solo-travel'}),
        ('구강 통증 치과 병원', 'ko', 'jiujiang', {'care-and-wellness', 'policies-and-safety'}),
        ('호주 여권 30일 무비자', 'ko', 'huzhou', {'policies-and-safety', 'transit-hubs-and-ports-240h'}),
    ]
    for query, lang, forbidden_token, expected_domains in adversarial_cases:
        exp = mlex.expand_foreign_query(
            query,
            lang,
            kb_df_fn=df_fn,
            kb_title_meta_vocab=sidx.title_meta_vocab,
            city_keys=sidx.city_keys,
            pinyin_ko_rev=sidx.pinyin_ko_rev,
            pinyin_ru_rev=sidx.pinyin_ru_rev,
            normalize_ascii_fn=dk._normalize_ascii_text,
            lex=lex,
        )
        en_set = {t for t, _ in exp.en_terms}
        assert forbidden_token not in exp.detected_cities, f'{query!r} leaked city {forbidden_token!r}'
        assert forbidden_token not in en_set, f'{query!r} leaked token {forbidden_token!r} in {en_set}'

        hits = dk.search_domain_entries(query=query, limit=5)
        assert hits, f'No KB hits for {query!r}'
        assert {h['domain_dir'] for h in hits} & expected_domains, (
            f'{query!r} returned unexpected domains {[h["domain_dir"] for h in hits]}'
        )
        assert all(forbidden_token not in h['id'].lower() for h in hits[:3]), (
            f'{query!r} was hijacked by {forbidden_token!r}: {[h["id"] for h in hits[:3]]}'
        )

        # Verify Lio grounding bundle also remains clean (no false city hijacking).
        bundle = grounding.build_lio_domain_grounding(
            query,
            locale=lang,
            as_of='2026-12-30',
            enforce_switch=False,
        )
        assert bundle.blocks
        assert all(forbidden_token not in b.entry_id.lower() for b in bundle.blocks[:2])

    # Russian spicy food ('острая') must NEVER stem-collide with 4-char 'остр' -> 'island'.
    exp_spicy = mlex.expand_foreign_query(
        'острая сычуаньская еда в Чэнду',
        'ru',
        kb_df_fn=df_fn,
        kb_title_meta_vocab=sidx.title_meta_vocab,
        city_keys=sidx.city_keys,
        pinyin_ko_rev=sidx.pinyin_ko_rev,
        pinyin_ru_rev=sidx.pinyin_ru_rev,
        normalize_ascii_fn=dk._normalize_ascii_text,
        lex=lex,
    )
    assert 'island' not in {t for t, _ in exp_spicy.en_terms}

    # Contextual non-ambiguous Russian Dali & Hainan island still resolve cleanly.
    exp_dali = mlex.expand_foreign_query(
        'старый город дали в юньнани',
        'ru',
        kb_df_fn=df_fn,
        kb_title_meta_vocab=sidx.title_meta_vocab,
        city_keys=sidx.city_keys,
        pinyin_ko_rev=sidx.pinyin_ko_rev,
        pinyin_ru_rev=sidx.pinyin_ru_rev,
        normalize_ascii_fn=dk._normalize_ascii_text,
        lex=lex,
    )
    assert 'dali' in {t for t, _ in exp_dali.en_terms} and 'dali' in exp_dali.detected_cities


def test_p1_2_concurrent_cold_start_single_build_and_gc_release(monkeypatch):
    """P1-2: 4-thread cold start builds each index exactly once; `clear_domain_kb_cache()` releases all refs for GC."""
    dk.clear_domain_kb_cache()
    mlex.clear_multilingual_lexicon_cache()

    sidx_calls = 0
    inv_calls = 0
    lex_calls = 0
    count_lock = threading.Lock()
    orig_build_sidx = dk._build_compact_search_index
    orig_build_inv = grounding._build_inverted_index
    orig_build_lex = mlex._build_multilingual_lexicon

    def _wrapped_sidx(kb):
        nonlocal sidx_calls
        with count_lock:
            sidx_calls += 1
        return orig_build_sidx(kb)

    def _wrapped_inv(kb):
        nonlocal inv_calls
        with count_lock:
            inv_calls += 1
        return orig_build_inv(kb)

    def _wrapped_lex():
        nonlocal lex_calls
        with count_lock:
            lex_calls += 1
        return orig_build_lex()

    monkeypatch.setattr(dk, '_build_compact_search_index', _wrapped_sidx)
    monkeypatch.setattr(grounding, '_build_inverted_index', _wrapped_inv)
    monkeypatch.setattr(mlex, '_build_multilingual_lexicon', _wrapped_lex)

    # Pre-load kb once so all 4 threads race synchronously on lexicon + search index + grounding index build.
    kb = dk.load_domain_kb()
    barrier = threading.Barrier(4)
    errors: list[BaseException] = []

    def _worker():
        try:
            barrier.wait(timeout=5.0)
            mlex.load_multilingual_lexicon()
            dk._get_search_index(kb)
            grounding._get_inverted_index(None)
        except BaseException as exc:  # pragma: no cover
            errors.append(exc)

    threads = [threading.Thread(target=_worker) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=30.0)
        assert not t.is_alive()

    assert not errors, f'Concurrent cold-start worker errors: {errors}'
    assert lex_calls == 1, f'Expected 1 lexicon build under 4-thread race, got {lex_calls}'
    assert sidx_calls == 1, f'Expected 1 search index build under 4-thread race, got {sidx_calls}'
    assert inv_calls == 1, f'Expected 1 grounding index build under 4-thread race, got {inv_calls}'

    # Weakref GC release check: clearing domain KB cache must cascade to grounding overlay cache.
    ref_kb = weakref.ref(kb)
    ref_sidx = weakref.ref(dk._get_search_index(kb))
    del kb
    dk.clear_domain_kb_cache()
    gc.collect()
    assert len(grounding._INVERTED_INDEX_CACHE) == 0
    assert ref_kb() is None, 'KB instance retained after clear_domain_kb_cache()'
    assert ref_sidx() is None, 'Search index retained after clear_domain_kb_cache()'


def test_p1_3_hyphen_apostrophe_phrases_and_10kb_dos_under_5ms(loaded_kb):
    """P1-3: Hyphen/apostrophe phrases are reachable and 10KB repeated-head adversarial inputs run in < 5 ms."""
    sidx = dk._get_search_index(loaded_kb)
    lex = mlex.load_multilingual_lexicon()
    df_fn = lambda t: (sidx.ascii_spans.get(t, 0) & dk._SPAN_LEN_MASK)

    def _terms(q: str, lang: str) -> set[str]:
        exp = mlex.expand_foreign_query(
            q,
            lang,
            kb_df_fn=df_fn,
            kb_title_meta_vocab=sidx.title_meta_vocab,
            city_keys=sidx.city_keys,
            pinyin_ko_rev=sidx.pinyin_ko_rev,
            pinyin_ru_rev=sidx.pinyin_ru_rev,
            normalize_ascii_fn=dk._normalize_ascii_text,
            lex=lex,
        )
        return {t for t, _ in exp.en_terms}

    assert {'tax', 'refund'} <= _terms('Возврат такс-фри в аэропорту', 'ru')
    assert 'english' in _terms('говорит по-английски персонал', 'ru')
    assert {'emperor', 'mausoleum'} <= _terms('Tickets für die Terrakotta-Armee', 'de')
    assert {'hong', 'kong'} <= _terms('Train pour Hong-Kong West Kowloon', 'fr')
    assert 'breakfast' in _terms('petit-déjeuner inclus hôtel', 'fr')
    assert 'airport' in _terms("l'aéroport et porte d'embarquement", 'fr')

    # 10KB repeated-head and giant-German-token adversarial inputs directly into expand_foreign_query -> < 5 ms each.
    dos_probes = [
        ('hong ' * 2048, 'fr'),
        ('такс ' * 2048, 'ru'),
        ('상하이 ' * 2048, 'ko'),
        ('Flughafen' + 'a' * 10000, 'de'),
        ('terrakotta-armee ' * 700, 'de'),
    ]
    for payload_q, lang in dos_probes:
        t0 = time.perf_counter()
        mlex.expand_foreign_query(
            payload_q,
            lang,
            kb_df_fn=df_fn,
            kb_title_meta_vocab=sidx.title_meta_vocab,
            city_keys=sidx.city_keys,
            pinyin_ko_rev=sidx.pinyin_ko_rev,
            pinyin_ru_rev=sidx.pinyin_ru_rev,
            normalize_ascii_fn=dk._normalize_ascii_text,
            lex=lex,
        )
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        assert elapsed_ms < 5.0, f'10KB DoS probe ({lang}) took {elapsed_ms:.2f}ms (>= 5ms)'


def test_p2_1_scoped_high_freq_cjk_searches_body_blob(loaded_kb):
    """P2-1: Narrow domain+city scope checks body_blob even for high-frequency CJK terms (global bc > 450)."""
    sidx = dk._get_search_index(loaded_kb)
    term = '护照'
    global_mask = sidx.cjk_char_masks['护'] & sidx.cjk_char_masks['照']
    assert global_mask.bit_count() > 450, 'Precondition: 护照 must be globally high-frequency (> 450)'

    # Locate a real KB entry where '护照' appears ONLY in body_blob (not title/meta/summary) with a specific city.
    target = None
    for rec in loaded_kb.entries:
        if (
            term in rec.body_blob
            and term not in rec.title_blob
            and term not in rec.meta_blob
            and term not in rec.summary_blob
            and rec.cities_canonical
            and 'nationwide' not in rec.cities_canonical
        ):
            target = rec
            break
    assert target is not None, 'Expected at least one city-specific entry with body-only 护照'
    target_city = next(iter(target.cities_canonical))

    hits = dk.search_domain_entries(
        query=term,
        domain=target.domain_dir,
        city=target_city,
        limit=200,
    )
    assert any(h['id'] == target.entry_id for h in hits), (
        f'Scoped search (domain={target.domain_dir}, city={target_city}) missed body-only match {target.entry_id}'
    )


def test_traditional_doc_symmetric_t2s_bidirectional_retrieval(loaded_kb):
    """Traditional Chinese KB entries match both Traditional and Simplified queries without mutating display text."""
    expected_id = 'cdx_f5.food_and_allergens.hk-nissin-tonkotsu'
    for query in ('出前一丁 豬骨濃湯 蝦', '出前一丁 猪骨浓汤 虾'):
        hits = dk.search_domain_entries(query=query, domain='food-and-allergens', as_of='2026-12-30', limit=5)
        assert hits, f'No hits for {query!r}'
        top2_ids = [h['id'] for h in hits[:2]]
        assert expected_id in top2_ids, f'Expected {expected_id} in top-2 for {query!r}, got {[h["id"] for h in hits[:5]]}'
        matched = next(h for h in hits[:2] if h['id'] == expected_id)
        # Original Traditional Chinese display text in raw_entry must remain untouched.
        assert '豬骨濃湯' in matched['title_zh'], f'Display title_zh was unexpectedly mutated: {matched["title_zh"]!r}'

