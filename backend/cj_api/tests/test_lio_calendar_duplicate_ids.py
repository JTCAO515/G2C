"""The calendar host turns on the repeated-stop-ID repair only for CJ_LIO_FIXED_PARTIAL_SAVE accounts."""
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import cj_api.local_lio_calendar as calendar


class Publisher:
    repair_duplicate_ids = False

    def __init__(self, *args, **kwargs):
        pass


class HostSwitch(unittest.TestCase):
    def publisher(self, enabled, *, pace=None):
        host = calendar.LioCalendar.__new__(calendar.LioCalendar)
        host.context_publisher = host.confirmation = None
        with patch.object(calendar, 'LioGroupedCalendarPublisher', Publisher), \
                patch('cj_draft.rich_first.LioRichFirstCalendarPublisher', Publisher), \
                patch('cj_api.lio_fixed_partial.partial_save_enabled', side_effect=lambda scope: enabled and scope == 'listed'):
            return host._publisher(None, SimpleNamespace(scope='listed'), None, None, None, pace=pace)

    def test_on_only_for_the_listed_accounts_with_either_publisher(self):
        for pace in (None, 'relaxed'):
            with self.subTest(pace=pace):
                self.assertTrue(self.publisher(True, pace=pace).repair_duplicate_ids)
                self.assertFalse(self.publisher(False, pace=pace).repair_duplicate_ids)


if __name__ == '__main__':
    unittest.main()
