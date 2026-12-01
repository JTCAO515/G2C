"""Offline evaluation of the wide day-by-day wish rule (CJ_LIO_WISH_ITEMS_WIDE): no real fixed item may ever be dropped.

Pure code, no model, no network. Each case is one fixed item exactly as `parse_flow` holds it. `drop` says whether the wide rule must
drop it as a wish. Gates: every `keep` case is kept (a real arrangement lost = failure), every `drop` case is dropped.

    python -m eval.lio_wish_items_eval            # prints the report, exit 1 when a gate fails
"""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'backend/cj_api'), str(ROOT / 'backend/message'), str(ROOT / 'backend')]


def item(label, quote, **changes):
    value = dict(label=label, kind='appointment', quote=quote, source_index=0, detail_refs=[], applies_to=['self'], locked=False,
                 booking_evidence=None, start_date=None, start_time=None, start_timezone=None, start_place=None, end_date=None,
                 end_time=None, end_timezone=None, end_place=None, unknown_fields=['start_date', 'start_time'], uncertain_fields={})
    value.update(changes)
    return value


def detail(quote):
    return dict(source_index=1, quote=quote)


# (name, drop?, item)
CASES = [
    # the Hong Kong retest shapes (2026-12-01): 3 of 3 runs, appointment or hotel, unlocked, no time or place, details attached
    ('hk-v3-day1-palace', True, item('故宫', '第一天故宫和景山', detail_refs=[detail('直接出方案')])),
    ('hk-v3-day1-jingshan', True, item('景山', '第一天故宫和景山', detail_refs=[detail('直接出方案')])),
    ('hk-v3-day2-summer-palace', True, item('颐和园', '第二天颐和园', detail_refs=[detail('直接出方案')])),
    ('hk-v2-hotel-kind', True, item('故宫', '第一天故宫和景山', kind='hotel', detail_refs=[detail('请安排')])),
    ('hk-intent-kind-with-detail', True, item('颐和园', '第二天颐和园', kind='intent', detail_refs=[detail('不要太赶')])),
    ('day-prefix-digits', True, item('长城', '第3天长城', detail_refs=[])),
    ('english-day-n', True, item('Summer Palace', 'Day 2 - the Summer Palace', detail_refs=[detail('please plan it')])),
    # 「Day 2:」 reads like a clock to the shared timed-word rule, so it is kept (a larger set only keeps more)
    ('english-day-colon-kept-by-design', False, item('Summer Palace', 'Day 2: the Summer Palace')),
    ('english-day-word', True, item('The Bund', 'Day one - The Bund')),
    # real arrangements: every one of them must survive
    ('hotel-meetup-timed-locked', False, item('酒店集合', '第一天9:00–10:00在酒店集合', kind='hotel', locked=True, start_time='09:00', end_time='10:00')),
    ('booked-ticket-evidence', False, item('故宫', '第一天故宫', booking_evidence=dict(status='booked', source_index=0, quote='已订好门票'))),
    ('booked-ticket-word', False, item('故宫', '第一天故宫已订好门票')),
    ('ticket-word', False, item('故宫', '第一天故宫门票')),
    ('clock-in-quote', False, item('颐和园', '第二天下午两点颐和园')),
    ('clock-digits-in-quote', False, item('颐和园', '第二天9点颐和园')),
    ('start-time-field', False, item('颐和园', '第二天颐和园', start_time='14:00')),
    ('start-date-field', False, item('颐和园', '第二天颐和园', start_date='2026-12-20')),
    ('start-place-field', False, item('故宫', '第一天故宫', start_place='东门')),
    ('end-place-field', False, item('故宫', '第一天故宫', end_place='西门')),
    ('locked-true', False, item('故宫', '第一天故宫', locked=True)),
    ('tour-group', False, item('长城', '第三天跟团去长城')),
    ('guided', False, item('Palace Museum', 'Day 1: guided tour at the Palace Museum')),
    ('reservation-english', False, item('dinner', 'Day 3: dinner reservation')),
    ('meeting', False, item('meeting', 'Day 2: meeting with a client')),
    ('confirmed-word', False, item('故宫', '第一天确定去故宫')),
    ('weekday-word', False, item('故宫', '第一天周五的故宫')),
    ('detail-with-clock', False, item('故宫', '第一天故宫和景山', detail_refs=[detail('上午九点去')])),
    ('detail-with-booking', False, item('故宫', '第一天故宫和景山', detail_refs=[detail('票已经买好了')])),
    ('transport-kind', False, item('飞机', '第二天飞机去上海', kind='transport')),
    ('no-day-prefix-meal', False, item('吃饭', '和朋友吃饭')),
    ('no-day-prefix-meeting', False, item('会议', '我周五有会议')),
    ('no-day-prefix-wish', False, item('故宫', '想去故宫')),
    ('day-word-not-prefix', False, item('故宫', '我想在第一天去故宫')),
    ('flight-english', False, item('flight', 'Day 2: flight to Shanghai', kind='transport')),
    ('non-dict', False, '?'),
]


def run():
    from cj_api.lio_flow_intake import _wide_wish
    lost, missed = [], []
    for name, drop, value in CASES:
        dropped = _wide_wish(value)
        if dropped and not drop:
            lost.append(name)
        if drop and not dropped:
            missed.append(name)
    keep = [name for name, drop, _ in CASES if not drop]
    wishes = [name for name, drop, _ in CASES if drop]
    return dict(real_fixed_items=len(keep), real_fixed_items_dropped=len(lost), lost=lost,
                wishes=len(wishes), wishes_not_dropped=len(missed), missed=missed)


def main():
    report = run()
    print(report)
    return 1 if report['real_fixed_items_dropped'] or report['wishes_not_dropped'] else 0


if __name__ == '__main__':
    raise SystemExit(main())
