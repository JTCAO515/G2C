"""#2740 P2 (from #3241's review): a comparison that puts the main building first, behind a lead-in verb, still keeps the
Shaanxi History Museum main building's card; a question about the Qinhan Gallery alone still does not."""
from datetime import date
import unittest

from cj_api import lio_fact_blocks as blocks

DAY = date(2026, 12, 13)
BOTH = (
    '参观本馆和陕历博秦汉馆都要预约吗？', '想去本馆和陕西历史博物馆秦汉馆，都要预约吗', '预约本馆和陕历博秦汉馆要提前几天',
    '比较本馆和陕历博秦汉馆的预约方式', 'Do I need to book the main building and the Qinhan Gallery of Shaanxi History Museum?',
    'Can I visit the main building and the Qinhan Gallery of Shaanxi History Museum without booking?',
    'Compare the main building and the Qinhan Gallery of Shaanxi History Museum.',
)
GALLERY_ONLY = (
    '本馆我上周去过了。陕历博的“秦汉馆”要预约吗？', '参观陕历博秦汉馆要预约吗？', '想去陕西历史博物馆秦汉馆，要预约吗',
    'Do I need to book the Qinhan Gallery of Shaanxi History Museum?',
    'I visited the main building last year. Can I book the Qinhan Gallery of Shaanxi History Museum?',
    'Can I visit the Qinhan Gallery of Shaanxi History Museum without booking?',
)


class MainBuildingFirst(unittest.TestCase):
    def found(self, question):
        return [block.key for block in blocks.attraction_blocks(question, 'en' if question.isascii() else 'zh', today=DAY)]

    def test_the_main_building_card_stays_when_the_main_building_is_named_with_the_gallery(self):
        for question in BOTH:
            with self.subTest(question=question):
                self.assertEqual(self.found(question), ['xian.shaanxi-history-museum'])

    def test_a_gallery_only_question_still_carries_no_main_building_card(self):
        for question in GALLERY_ONLY:
            with self.subTest(question=question):
                self.assertEqual(self.found(question), [])


if __name__ == '__main__':
    unittest.main()
