"""scripts/fact_cards_due.py: the F-8 review list (#2740) over the unified fact cards."""
from datetime import date, timedelta
import io
import json
from contextlib import redirect_stdout
import unittest

from cj_fact.card import CardSource, FactCard
from cj_fact.card_adapters import all_cards

from scripts import fact_cards_due as due_list

TODAY = date(2026, 12, 10)


def card(key, review_on, hard_deadline, *, verified_by='FX', verified_on=date(2026, 11, 1)):
    pair = {'zh': '结论', 'en': 'Conclusion'}
    empty = {'zh': (), 'en': ()}
    source = CardSource('https://www.example.gov.cn/notice')
    return FactCard(key=key, source_id='test:' + key, title=pair, conclusion=pair, applies=empty, exceptions=empty,
                    covers={'zh': ('全国',), 'en': ('Nationwide',)}, unknown=empty, sources=(source,), official=(source,),
                    hotline=None, verified_on=verified_on, verified_by=verified_by, review_on=review_on,
                    hard_deadline=hard_deadline)


class Due(unittest.TestCase):

    def test_the_two_levels_and_the_window_in_order_of_urgency(self):
        cards = [
            card('attraction.later', TODAY + timedelta(days=30), TODAY + timedelta(days=37)),         # left out
            card('attraction.soon', TODAY + timedelta(days=14), TODAY + timedelta(days=21)),          # upcoming, edge
            card('attraction.grace', TODAY - timedelta(days=2), TODAY + timedelta(days=5)),           # review_due
            card('entry.past', TODAY - timedelta(days=1), TODAY - timedelta(days=1)),                 # expired, high
            card('attraction.edge', TODAY - timedelta(days=7), TODAY),                                # expired on the day
        ]
        rows = due_list.due(cards, TODAY)
        self.assertEqual([(row.key, row.state) for row in rows], [
            ('attraction.edge', 'expired'), ('entry.past', 'expired'), ('attraction.grace', 'review_due'),
            ('attraction.soon', 'upcoming')])
        self.assertEqual(rows[1].risk, 'high')
        self.assertEqual([row.key for row in due_list.due(cards, TODAY, window=13)][-1], 'attraction.grace')

    def test_a_high_risk_card_has_no_review_due_days(self):
        entry = card('entry.visa_free.x', TODAY, TODAY)
        self.assertEqual([row.state for row in due_list.due([entry], TODAY)], ['expired'])
        self.assertEqual([row.state for row in due_list.due([entry], TODAY - timedelta(days=1))], ['upcoming'])

    def test_cards_without_a_reviewer_are_listed(self):
        cards = [card('payment.a', TODAY + timedelta(days=60), TODAY + timedelta(days=60), verified_by=None),
                 card('payment.b', TODAY + timedelta(days=60), TODAY + timedelta(days=60))]
        self.assertEqual(due_list.unreviewed(cards), ['payment.a'])


class OnTheData(unittest.TestCase):

    def test_every_card_of_the_data_is_read_and_the_script_exits_0(self):
        cards = all_cards()
        self.assertGreater(len(cards), 0)
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(due_list.main(['--as-of', '2026-12-10', '--json']), 0)
        report = json.loads(out.getvalue())
        self.assertEqual(report['cards'], len(cards))
        self.assertEqual({row['state'] for row in report['due']} - set(due_list.ORDER), set())
        # Far enough ahead, every card is past its hard deadline: nothing escapes the list.
        out = io.StringIO()
        with redirect_stdout(out):
            due_list.main(['--as-of', '2099-01-01', '--json'])
        self.assertEqual({row['state'] for row in json.loads(out.getvalue())['due']}, {'expired'})
        self.assertEqual(len(json.loads(out.getvalue())['due']), len(cards))

    def test_a_card_that_cannot_be_built_makes_the_list_fail_loudly(self):
        from unittest import mock
        with mock.patch('cj_fact.card_adapters.all_cards', side_effect=ValueError('broken')), \
                redirect_stdout(io.StringIO()), mock.patch('sys.stderr', io.StringIO()):
            self.assertEqual(due_list.main(['--as-of', '2026-12-10']), 1)


if __name__ == '__main__':
    unittest.main()
