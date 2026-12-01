"""A v3 plan whose fixed items partial save set aside keeps the grouped publisher (Hong Kong v3 plan3, 2026-12-02)."""
import json
from types import SimpleNamespace
import unittest

from cj_api.lio_plan_pace import Pace
from cj_api.local_lio_calendar import LioCalendar
from cj_api.local_lio_planning import PlanningDetails


def publisher_pace(followup):
    seen = []

    class Calendar(LioCalendar):
        def __init__(self):
            self.database = None

        def current(self, *args):
            return None

        def _publisher(self, *args, pace=None, **kwargs):
            seen.append(pace)
            return SimpleNamespace(generation_used=None)

    class Worker:
        message_context = None
        drafts = None

        def __init__(self):
            self.messages = SimpleNamespace(query=lambda _: SimpleNamespace(raw=b'{"text":"synthetic plan"}'))

        def _draft(self, binding, state, *args):
            return state, None

        def _event(self, binding, state, kind, value='', **kwargs):
            return SimpleNamespace(sequence=state.sequence + 1)
    pace = SimpleNamespace(value=Pace.RELAXED)
    details = PlanningDetails('Beijing', {'fixed_items': []}, None, (), pace=pace, followup=followup)
    Calendar().plan(Worker(), SimpleNamespace(message_id='m'), SimpleNamespace(sequence=0), details, 'zh',
                    day_count=3, start_date=None)
    return seen


class SetAsidePublisher(unittest.TestCase):
    def test_a_plain_plan_with_a_pace_still_takes_rich_first(self):
        self.assertEqual(publisher_pace(''), [Pace.RELAXED])

    def test_a_plan_whose_fixed_items_were_set_aside_keeps_the_grouped_publisher(self):
        self.assertEqual(publisher_pace('\n\n行程已经保存。「第一天故宫和景山」我还没把它当作固定安排排进去'), [None])


if __name__ == '__main__':
    unittest.main()
