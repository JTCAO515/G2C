"""The wide wish rule drops the Hong Kong day-by-day wishes and never a real fixed arrangement."""
import eval.lio_wish_items_eval as wish_eval


def test_no_real_fixed_item_is_dropped_and_every_wish_is():
    report = wish_eval.run()
    assert report['real_fixed_items'] >= 20 and report['wishes'] >= 7
    assert report['real_fixed_items_dropped'] == 0, report['lost']
    assert report['wishes_not_dropped'] == 0, report['missed']
