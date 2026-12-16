"""Call point `lio.reminder_text.1` (A-7 step 2, #2851): a model rewords one already-triggered reminder card.

The request is built the way production builds it (cj_feasibility.reminder_text_writer.request: the record's kind, facts,
sources' titles, allowed actions, the item name and the language, nothing else). The output goes through the writer's
own `parse` and `compose`, then production's `reminder_text.check` with the server's real place list and its closed list
of advice phrases (`reminder_advice.plain`, reason `wording`)
(cj_trip.local_reminder_read.known_names). `format_ok`: the output is the one JSON object asked for and composes into a
card. `correct`: the card passes `check`, i.e. production would show the model's words instead of the template.
The model writes one `advice` text per card; the title and the facts sentences stay the template's. Questions: reminder_text_cases.v1.json, 5 records a kind, Chinese and English (40). Nothing is sent without --real.
"""
from datetime import datetime
import json
from pathlib import Path

from cj_feasibility import reminder_advice, reminder_text, reminder_text_writer as writer
from cj_trip import local_reminder_read

from .core import Score

CASES = Path(__file__).with_name('reminder_text_cases.v1.json')


class ReminderText:
    name = writer.CALLSITE

    def cases(self, path=CASES):
        data = json.loads(Path(path).read_text(encoding='utf-8'))
        for case in data['cases']:
            if case['language'] not in reminder_text.LANGUAGES or case['record']['kind'] not in reminder_text.WORDED:
                raise ValueError(f"{case['id']}: a worded kind and zh or en")
        return data['cases']

    def request(self, case):
        return writer.request(case['record'], case['language'], name=case['name'])

    def failed_extra(self, case):
        return {}

    def score(self, case, text):
        now = datetime.fromisoformat(case['now'])
        advice = writer.parse(text)
        card = writer.compose(advice, case['record'], case['language'], name=case['name'], now=now)
        if card is None:
            return Score(False, False, 'not the object asked for')
        reasons = reminder_text.check(card, case['record'], case['language'], name=case['name'],
                                      known_names=local_reminder_read.known_names())
        if (not reminder_advice.plain(advice, case['language'])
                or reminder_advice.misplaced(advice, case['language'], case['record'])):
            reasons = [*reasons, 'wording']
        return Score(True, not reasons, ','.join(reasons))
