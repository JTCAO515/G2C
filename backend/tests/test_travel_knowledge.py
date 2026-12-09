"""National travel fact cards (Lab ①, #2435): official sources on approved hosts, a check day and a review deadline."""
import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location('travel_knowledge', ROOT / 'knowledge/travel/validate.py')
knowledge = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(knowledge)
CATALOGUE = ROOT / 'knowledge/travel/national.v1.json'


def test_catalogue_is_valid_and_has_one_card_per_topic():
    doc = knowledge.load(CATALOGUE)
    assert sorted(entry['topic'] for entry in doc['entries']) == sorted(knowledge.TOPICS)
    for entry in doc['entries']:
        assert entry['source_urls'] and entry['checked_on'] < entry['expires_on'], entry['id']


def test_visa_free_card_never_adds_stay_periods_together_or_judges_who_qualifies():
    doc = knowledge.load(CATALOGUE)
    card, = (entry for entry in doc['entries'] if entry['topic'] == 'visa_free_stay_period')
    assert '不要自己叠加' in card['text_zh'] and 'do not combine them yourself' in card['text_en']
    assert 'www.nia.gov.cn' in {url.split('/')[2] for url in card['source_urls']}


def test_overstay_card_never_says_visa_free_or_how_long_one_may_stay():
    # F-8 #2740 (S-6): where to go and what to bring; never who is visa-free and never a stay length.
    import re
    doc = knowledge.load(CATALOGUE)
    card, = (entry for entry in doc['entries'] if entry['topic'] == 'stay_overstay')
    zh, en = card['text_zh'], card['text_en']
    assert not re.search(r'可以免签|可免签|能免签入境|免签\s*[0-9一二三四五六七八九十百]+\s*天', zh)
    assert not re.search(r'[0-9一二三四五六七八九十百]+\s*天|[0-9]+\s*日', zh)
    assert not re.search(r'\b(?:can|may) (?:enter|stay|travel) visa-free\b|\b[0-9]+\s*(?:days?|hours?)\b', en, re.I)
    assert not re.search(r'元|RMB|yuan', zh + en)  # no fine amounts on the card
    for words in (('公安机关出入境管理', '12367', '护照', '照片', '申请表', '非法居留', '以当地出入境管理部门'),):
        assert all(word in zh for word in words)
    assert all(word in en for word in ('exit-entry administration', '12367', 'passport', 'photo', 'Not covered here'))
    assert {url.split('/')[2] for url in card['source_urls']} == {'www.nia.gov.cn'}


def test_overstay_card_covers_residence_permits():
    # #2931: "my residence permit has expired" is routed to this card, so it says what to do instead of opting out.
    doc = knowledge.load(CATALOGUE)
    card, = (entry for entry in doc['entries'] if entry['topic'] == 'stay_overstay')
    zh, en = card['text_zh'], card['text_en']
    assert '不在本卡范围' not in zh and 'residence permits are not covered' not in en
    assert '居留证件有效期届满三十日前向居留地县级以上公安机关出入境管理机构申请延期' in zh
    assert 'thirty days before it expires' in en
    assert '超过签证、停留居留证件规定的停留居留期限停留居留' in zh and 'stay or residence permit' in en  # regulation art. 25(1)
    assert 'at or above county level where you reside to extend it' in en


def test_tax_refund_card_uses_the_current_threshold():
    doc = knowledge.load(CATALOGUE)
    card, = (entry for entry in doc['entries'] if entry['topic'] == 'departure_tax_refund')
    assert '200元' in card['text_zh'] and 'RMB 200' in card['text_en']


def _broken(tmp_path, change):
    doc = json.loads(CATALOGUE.read_text(encoding='utf-8'))
    change(doc, doc['entries'][0])
    path = tmp_path / 'catalogue.json'
    path.write_text(json.dumps(doc, ensure_ascii=False), encoding='utf-8')
    return path


@pytest.mark.parametrize('change', [
    lambda doc, entry: entry.update(source_urls=[]),
    lambda doc, entry: entry.update(source_urls=['https://www.trip.com/travel-guide/hong-kong/west-kowloon']),
    lambda doc, entry: entry.update(source_urls=['http://szs.mof.gov.cn/zhengcefabu/201501/t20150116_1181116.htm']),
    lambda doc, entry: entry.update(source_urls=['https://www.gov.cn/']),
    lambda doc, entry: entry.update(source_urls=['https://www.gov.cn:8443/a.htm']),
    lambda doc, entry: entry.update(topic='visa_policy'),
    lambda doc, entry: entry.update(checked_on=entry['expires_on']),
    lambda doc, entry: entry.update(expires_on='2027-06-01'),
    lambda doc, entry: entry.update(checked_on='2026-02-30'),
    lambda doc, entry: entry.update(text_en=''),
    lambda doc, entry: entry.update(text_zh='第一行\n第二行'),
    lambda doc, entry: entry['title'].pop('en'),
    lambda doc, entry: entry.update(extra=True),
    lambda doc, entry: entry.update(id='business.guangzhou.west-kowloon'),
    lambda doc, entry: doc['entries'].append(dict(entry)),
    lambda doc, entry: doc.update(city='guangzhou'),
])
def test_invalid_catalogue_is_rejected(tmp_path, change):
    with pytest.raises(knowledge.Invalid):
        knowledge.load(_broken(tmp_path, change))
