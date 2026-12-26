"""#2740: Weixin Pay's fee is not a payment limit or an Alipay tariff."""
from datetime import date, datetime, timedelta, timezone
import json
from pathlib import Path
import re

import pytest

from cj_fact import FactFailure, card_adapters, card_lookup, visitor

DIRECTORY = Path(__file__).resolve().parents[3] / 'knowledge/visitor/entries'
IDENTIFIER = 'visitor.mainland.mobile-pay-foreign-card'
KEY = 'payment.mainland-mobile-pay-foreign-card'
GUIDE = 'https://english.www.gov.cn/2025special/bizexpatsinchina2025'
RULE = 'https://posts.tenpay.com/posts/9e70c66564910e6002958e997eabb18b.html'
AGREEMENT = 'https://posts.tenpay.com/posts/cbddf0af6088c4080432b952163ea238.html'
CHECKED = date(2026, 12, 26)
CHANGE = date(2027, 1, 9)  # the entry's expires_on; post-2026-12-24 Tenpay check confirmed appendix 2 unchanged
ENTRY = next(row for row in json.loads((DIRECTORY / 'mainland-basics.json').read_text()) if row['id'] == IDENTIFIER)


def test_only_reviewed_payment_entry_and_exact_pages():
    assert 'posts.tenpay.com' not in visitor.SOURCE_HOSTS
    assert ENTRY['source_urls'] == [GUIDE, RULE, AGREEMENT]
    assert visitor.Entry.parse(ENTRY, CHECKED).public_value() == ENTRY
    changes = [dict(id='visitor.mainland.payment-options')]
    for url in (RULE, AGREEMENT):
        for bad in (url + '?from=share', url.replace('posts.', 'm.posts.'), url.replace('.html', '/'),
                    'https://posts.tenpay.com/', 'https://posts.tenpay.com/posts/584015036acde70500268f0c63a26442.html',
                    'https://cschannel.alipay.com/mobile/helpDetail.htm?help_id=212436'):
            changes.append(dict(source_urls=[bad if u == url else u for u in ENTRY['source_urls']]))
    for bad in (RULE + '#fragment', RULE.replace('https:', 'http:'), RULE.replace('posts.', 'user@posts.')):
        with pytest.raises(FactFailure, match='invalid_url'):
            visitor.Entry.parse(dict(ENTRY, source_urls=[GUIDE, bad, AGREEMENT]), CHECKED)
    for change in changes:
        with pytest.raises(FactFailure, match='unapproved_visitor_source'):
            visitor.Entry.parse(dict(ENTRY, **change), CHECKED)


@pytest.mark.parametrize('query', [visitor.Query('payment', '北京'), visitor.Query('payment', None, visitor.QUERY_VERSION_3)])
def test_visitor_omits_only_this_entry_at_beijing_midnight(query, tmp_path):
    other = dict(ENTRY, id='visitor.fixture.payment', source_urls=[GUIDE], checked_on='2026-12-07', expires_on='2027-01-20',
                 text_zh='合成测试条目', text_en='Synthetic control')
    (tmp_path / 'payment.json').write_text(json.dumps([ENTRY, other]))
    before = datetime(2026, 12, 25, 15, 59, 59, tzinfo=timezone.utc)
    with pytest.raises(FactFailure, match='invalid_visitor_review_range'):
        visitor.lookup(tmp_path, query, evaluated_at=before, request_ref='payment-test')
    cutover = datetime(2027, 1, 8, 16, tzinfo=timezone.utc)
    for instant, expected in ((cutover - timedelta(microseconds=1), [other, ENTRY]), (cutover, [other])):
        result = json.loads(visitor.lookup(tmp_path, query, evaluated_at=instant, request_ref='payment-test'))
        assert result['entries'] == expected


@pytest.mark.parametrize('locale,terms', [
    ('zh', ('仅适用于微信支付', '中国内地', '财付通免收', '人民币 200 元及以下', '超过 200 元',
            '整笔金额的 3%', '收银台', '发卡行规定', '支付宝外卡手续费和限额请查支付宝页面')),
    ('en', ('only to Weixin Pay', 'mainland China', 'Tenpay waives', 'RMB 200 or less', 'Above RMB 200',
            '3% of the full purchase amount', 'checkout', 'card issuer', 'check the Alipay app')),
])
def test_fee_scope_and_no_grace_in_tool_result(locale, terms):
    item = next(c for c in card_adapters.all_cards() if c.key == KEY)
    assert item.verified_by and item.verified_on == CHECKED
    assert item.risk == 'high' and item.review_on == item.hard_deadline == CHANGE
    for day in (CHECKED, CHANGE - timedelta(days=1), CHANGE, CHANGE + timedelta(days=1)):
        ok, payload = card_lookup.call({'topic': 'payment'}, day, locale)
        assert ok
        row = next(c for c in payload['cards'] if c['key'] == KEY)
        sources = [s for s in payload['sources'] if s['key'].startswith(KEY + ':')]
        assert sources and all(CHECKED.isoformat() in s['title'] for s in sources)
        for source in payload['sources']:
            if source not in sources:
                assert 'posts.tenpay.com' not in source['url']
        if day < CHANGE:
            assert row['state'] == 'current' and all(term in row['text'] for term in terms)
            assert re.findall(r'[0-9]+%?', item.conclusion[locale]) == ['200', '200', '3%', '200']
            assert [s['url'] for s in sources] == [GUIDE, RULE, AGREEMENT]
        else:
            assert row['state'] == 'expired' and not any(term in row['text'] for term in ('200', '3%', 'Tenpay', '财付通'))
            assert [s['url'] for s in sources] == [GUIDE]


@pytest.mark.parametrize('locale', ['zh', 'en'])
@pytest.mark.parametrize('query', [{'topic': 'payment'}, {'topic': 'payment', 'city': 'Beijing'}])
def test_each_payment_source_uses_its_own_review_day_and_never_a_future_one(locale, query):
    by_id = {row['id']: date.fromisoformat(row['checked_on'])
             for row in json.loads((DIRECTORY / 'mainland-basics.json').read_text())}
    expected = {
        'payment.mainland-payment-options': (by_id['visitor.mainland.payment-options'],
                                             ['https://english.www.gov.cn/news/202404/11/content_WS6617c858c6d0868f4e8e5f4d.html']),
        KEY: (CHECKED, [GUIDE, RULE, AGREEMENT]),
        'payment.mainland-currency-exchange': (by_id['visitor.mainland.currency-exchange'], [GUIDE]),
    }
    earliest = min(checked for checked, _ in expected.values())
    # Rewind after reading the newest review: a cached catalogue must still respect each query day.
    for day in (CHECKED, CHECKED - timedelta(days=1), date(2026, 12, 9), earliest, earliest - timedelta(days=1)):
        ok, payload = card_lookup.call(query, day, locale)
        assert ok
        if day < earliest:
            assert payload['status'] == 'not_found' and not payload['sources'] and 'cards' not in payload
            continue
        assert payload['status'] == 'found' and payload['more'] == 0
        keys = [key for key, (checked, _) in expected.items() if checked <= day]
        assert [row['key'] for row in payload['cards']] == keys
        assert len(payload['sources']) == sum(len(expected[key][1]) for key in keys)
        for row in payload['cards']:
            checked, urls = expected[row['key']]
            assert row['checked_on'] == checked.isoformat() and checked.isoformat() in row['text']
            suffix = f'（{checked}核对）' if locale == 'zh' else f' (checked {checked})'
            sources = [s for s in payload['sources'] if s['key'].startswith(row['key'] + ':')]
            assert [s['url'] for s in sources] == urls
            assert all(s['title'].endswith(suffix) for s in sources)
        if day < CHECKED:
            assert all(term not in json.dumps(payload, ensure_ascii=False)
                       for term in ('3%', '200 元', 'RMB 200', 'posts.tenpay.com', CHECKED.isoformat()))
