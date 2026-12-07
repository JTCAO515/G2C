"""#2493: links in an answer given fact cards are checked against the cards' sources (Palace Museum dpm.gov.cn case,
replay fc-2454-1207). Without a fact card the worker's answer is byte for byte the model's."""
import logging
import os
from unittest.mock import patch

import pytest

from cj_agent.provider import CompleteUnsettledAnswer
from cj_agent.worker import RunWorker
from cj_message.lio_context import LioCitation, LioLayout, LioOriginal
from cj_message.lio_fact_urls import FactUrls
from cj_run.core import Binding, Service
from cj_run.fixture import MemoryRepository
from test_worker_cancel import Drafts
from test_worker_followups import Messages

# The Palace Museum card's sources, as cj_api.lio_fact_blocks yields them (attraction_booking_rules.v1.json).
PALACE = (LioCitation('attraction:beijing.palace-museum:0', '故宫博物院', 'https://ticket.dpm.org.cn/', None),
          LioCitation('attraction:beijing.palace-museum:1', '故宫博物院（www.dpm.org.cn）', 'https://www.dpm.org.cn/Visit.html', None))
WRONG = 'https://ticket.dpm.gov.cn/'
RIGHT = 'https://ticket.dpm.org.cn/'


@pytest.fixture(autouse=True)
def clean_switches():
    with patch.dict(os.environ):
        os.environ.pop('CJ_LIO_OPENING_FILTER', None)
        yield


def run(*chunks, run_id='r'):
    urls = FactUrls(run_id)
    return list(urls.wrap(iter(chunks))), urls


def text_of(chunks):
    return ''.join(c for c in chunks if isinstance(c, str))


def pieces(text, size):
    return tuple(text[i:i + size] for i in range(0, len(text), size))


@pytest.mark.parametrize('answer,expected', [
    (f'故宫需要实名预约，购票请上 {WRONG} 。', f'故宫需要实名预约，购票请上 {RIGHT} 。'),
    (f'购票：[故宫博物院]({WRONG})。', f'购票：[故宫博物院]({RIGHT})。'),
    (f'Book at **{WRONG}**.', f'Book at **{RIGHT}**.'),
    ('Book at https://ticket.dpm.gov.cn, then go.', f'Book at {RIGHT}, then go.'),
    (f'官方：{WRONG}，参观须知：https://www.dpm.org.cn/Visit.html', f'官方：{RIGHT}，参观须知：https://www.dpm.org.cn/Visit.html'),
])
def test_a_host_one_label_off_a_source_is_replaced_by_that_source(answer, expected):
    # whole, one character at a time and in uneven pieces: the same text every way
    for chunks in ((answer,), tuple(answer), pieces(answer, 3), pieces(answer, 7)):
        out, urls = run(*PALACE, *chunks)
        assert text_of(out) == expected
        assert urls.counts['replaced'] == 1


def test_links_on_a_source_host_are_kept_as_written_even_with_another_path():
    answer = f'购票 {RIGHT}?date=2026-12-08 ，须知 https://www.dpm.org.cn/Home.html 。'
    out, urls = run(*PALACE, *pieces(answer, 4))
    assert text_of(out) == answer
    assert urls.counts == dict(kept=2, replaced=0, other=0)


@pytest.mark.parametrize('link', [
    'https://www.amap.com/search?query=%E6%95%85%E5%AE%AB',   # another tool's link
    'https://m.dpm.org.cn/',                                  # first label differs: an ordinary variant, left alone
    'https://dpm.gov.cn/',                                    # a different number of labels
    'https://www.12306.cn/index/',
    'http://ticket.dpm.org.cn.evil.example/',                 # a longer host is not one label off
])
def test_other_links_are_untouched_and_only_counted(link):
    answer = f'参考 {link} 。'
    out, urls = run(*PALACE, *pieces(answer, 5))
    assert text_of(out) == answer
    assert urls.counts == dict(kept=0, replaced=0, other=1)


# Real card sources (cj_api.lio_fact_blocks on 2026-12-08). Review of 288045c8: a rule that let any one non-first label
# differ turned 12306 and gov.cn links into these sources.
BADALING = (LioCitation('attraction:beijing.badaling:0', '八达岭长城', 'https://www.badaling.cn/', None),
            LioCitation('attraction:beijing.badaling:1', '八达岭长城（www.beijing.gov.cn）',
                        'https://www.beijing.gov.cn/fuwu/lqfw/ztzl/jrfw/shrl/202407/t20240725_3758812.html', None))
WEST = (LioCitation('attraction:shanghai.museum-west:0', '上海博物馆', 'https://www.shanghaimuseum.cn/', None),)
EAST = (LioCitation('attraction:shanghai.museum-east:0', '上海博物馆东馆', 'https://www.shanghaimuseum.net/', None),)
MUSEUM = (LioCitation('attraction:beijing.national-museum:0', '国家博物馆', 'https://www.chnmuseum.cn/', None),)
RAIL = (LioCitation('travel:wkl:0', '西九龙（www.gov.cn）', 'https://www.gov.cn/xinwen/2017-12/28/content_5251070.htm', None),
        LioCitation('travel:wkl:1', '西九龙（kyfw.12306.cn）', 'https://kyfw.12306.cn/otn/gonggao/gsgcc.html', None))


@pytest.mark.parametrize('cards,link', [
    (BADALING, 'https://www.12306.cn/'),
    (BADALING, 'https://www.gov.cn/zhengce/'),
    (BADALING, 'https://www.nia.gov.cn/n741440/'),
    (BADALING, 'https://www.mct.gov.cn/'),
    (BADALING, 'https://www.sh.gov.cn/'),
    (BADALING, 'https://english.beijing.gov.cn/'),
    (MUSEUM, 'https://www.12306.cn/'),
    (RAIL, 'https://www.12306.cn/'),
    (RAIL, 'https://www.org.cn/'),              # only generic labels in common: not the same site
    (PALACE, 'https://ticket.dpm.gov.com/'),     # two labels differ
    (PALACE, 'https://ticket.abc.gov.cn/'),      # the name differs
    (PALACE, 'https://ticket.dpm.org.net/'),     # the last label differs
    (WEST, 'https://www.shanghaimuseum.net/mu/frontend/pg/m/en/service/visit-east'),   # review of aa9f0c4f
    (EAST, 'https://www.shanghaimuseum.cn/mu/frontend/pg/service/visit-west'),
    (BADALING, 'https://m.badaling.com/'),       # a host prefix is not a name
])
def test_a_different_site_is_never_turned_into_a_card_source(cards, link):
    answer = f'另见 {link} 。'
    out, urls = run(*cards, *pieces(answer, 4))
    assert text_of(out) == answer
    assert urls.counts['replaced'] == 0


def test_without_a_fact_card_the_chunks_pass_through_unchanged():
    tool = LioCitation('tool.0.0:visitor-entry', '旅行信息', 'https://www.nia.gov.cn/', None)
    chunks = (LioLayout('split'), tool, '购票请上 ', WRONG, ' 。')
    out, urls = run(*chunks)
    assert out == list(chunks)                     # same chunks, same boundaries
    assert not urls.active and urls.fix_text(WRONG) == WRONG


def test_a_card_citation_after_the_answer_text_has_started_does_not_turn_the_check_on():
    out, urls = run('购票请上 ', PALACE[0], WRONG)
    assert text_of(out) == '购票请上 ' + WRONG and not urls.active


def test_non_text_chunks_pass_in_order_while_a_link_is_held():
    later = LioCitation('tool.1.0', '高德', None, None)
    out, _ = run(*PALACE, '购票请上 https://ticket.dpm.', later, 'gov.cn/ 。')
    assert out[:2] == list(PALACE) and later in out
    assert text_of(out) == f'购票请上 {RIGHT} 。'
    assert out.index(later) < len(out) - 1


def test_several_one_label_candidates_prefer_the_same_path_and_otherwise_leave_the_link():
    sources = (LioCitation('travel:a:0', 'A', 'https://www.example.org.cn/a', None),
               LioCitation('travel:a:1', 'A', 'https://www.example.net.cn/b', None))
    out, urls = run(*sources, '见 https://www.example.gov.cn/b 。')
    assert text_of(out) == '见 https://www.example.net.cn/b 。' and urls.counts['replaced'] == 1
    out, urls = run(*sources, '见 https://www.example.gov.cn/c 。')
    assert text_of(out) == '见 https://www.example.gov.cn/c 。' and urls.counts == dict(kept=0, replaced=0, other=1)


def test_one_audit_line_with_counts_and_no_link(caplog):
    with caplog.at_level(logging.INFO, logger='cj_usage.audit'):
        run(*PALACE, f'{WRONG} {RIGHT} https://www.amap.com/x', run_id='run-1')
    lines = [r.getMessage() for r in caplog.records if r.getMessage().startswith('LIO_FACT_URLS')]
    assert lines == ['LIO_FACT_URLS run_id=run-1 kept=1 replaced=1 other=1']
    with caplog.at_level(logging.INFO, logger='cj_usage.audit'):
        caplog.clear()
        run('no card ', WRONG)
        run(*PALACE, 'no link at all')
    assert not [r for r in caplog.records if r.getMessage().startswith('LIO_FACT_URLS')]


class Tools:
    commits_layout = True

    def __init__(self, chunks, unsettled=None):
        self.chunks, self.unsettled = chunks, unsettled

    def answer(self, worker, binding, inputs, **kwargs):
        yield from self.chunks
        if self.unsettled is not None:
            raise CompleteUnsettledAnswer(self.unsettled)


def worker_text(chunks, unsettled=None, status='completed'):
    runs = Service(MemoryRepository(), lambda _: True)
    worker = RunWorker(scope='scope', messages=Messages('故宫要不要预约？'), runs=runs, provider=None,
                       tools=Tools(chunks, unsettled), drafts=Drafts(), lio_original=lambda binding: LioOriginal('zh', None))
    outcome, = worker.process()
    assert outcome.status == status
    return runs.snapshot(Binding('scope', 'chat', 'g', 'm', 'r', 1)).text


def test_worker_without_a_fact_card_the_answer_is_the_model_text():
    chunks = ('故宫需要预约，', '购票请上 ', WRONG, ' 。')
    assert worker_text(chunks) == ''.join(chunks)


def test_worker_with_the_palace_card_the_wrong_host_is_replaced():
    assert worker_text((*PALACE, '故宫需要预约，购票请上 https://ticket.dpm.g', 'ov.cn/ 。')) == f'故宫需要预约，购票请上 {RIGHT} 。'


def test_worker_an_answer_that_arrives_whole_after_the_stream_is_checked_too():
    assert worker_text(PALACE, unsettled=f'购票请上 {WRONG} 。', status='unknown') == f'购票请上 {RIGHT} 。'
    assert worker_text((), unsettled=f'购票请上 {WRONG} 。', status='unknown') == f'购票请上 {WRONG} 。'
