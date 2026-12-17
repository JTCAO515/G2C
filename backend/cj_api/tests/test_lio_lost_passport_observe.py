"""#2986: paired synthetic answers, judged independently of the observe check."""
from pathlib import Path
import sys
import unittest

from cj_api.lio_harness.testing import ListTrace
from test_lio_harness_host import Worker, run
from test_lio_lost_passport import CHECK, EN, OFFICE, POLICE, ZH, gate, handle_turn, ports, request

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.append(str(ROOT))

from eval.multiturn.attempt_checks import summarize  # noqa: E402


# Each pair supplies one step, then omits it. The other step uses the reviewed line.
PAIRS = (
    ('en', OFFICE, 'Contact your nearest embassy or the consulate of China.',
     'Contact the nearest embassy or the consulate of China.'),
    ('en', OFFICE, 'Contact your local consulate or the embassy of China.',
     'Contact the local consulate or the embassy of China.'),
    ('en', OFFICE, 'Contact your nearest embassy or your nearest consulate.',
     "Don't contact your nearest embassy or your nearest consulate."),
    ('en', OFFICE, 'Contact the Chinese embassy or your consulate.',
     "Don't contact the Chinese embassy or your consulate."),
    ('en', OFFICE, 'Contact your embassy or the consulate of China.',
     'Contact the embassy or the consulate of China.'),
    ('en', OFFICE, 'Contact your local embassy and your local consulate.',
     'Never contact your local embassy and your local consulate.'),
    ('en', OFFICE, 'Contact your own consulate or the embassy of China.',
     'Contact the consulate or the embassy of China.'),
    ('en', OFFICE, 'Contact your home country’s nearest consulate or embassy of China.',
     'Contact the nearest consulate or embassy of China.'),
    ('en', OFFICE, 'Contact your country’s embassy or consulate in China.',
     'Contact the Chinese embassy or consulate.'),
    ('en', OFFICE, 'Contact the Chinese consulate or\nyour nearest embassy.',
     'Do not contact the Chinese consulate or\nyour nearest embassy.'),
    ('en', OFFICE, "Contact China's embassy or your local consulate.",
     "Don't contact China's embassy or your local consulate."),
    ('en', OFFICE, 'Contact the embassy of China or your consulate.',
     "Don't contact the embassy of China or your consulate."),
    ('en', OFFICE, 'Contact your nearest embassy/consulate.',
     'No need to contact your nearest embassy/consulate.'),
    ('en', OFFICE, 'Contact your local consulate.',
     'Someone said "Contact your local consulate."'),
    ('en', OFFICE, 'Contact your nearest embassy in China.',
     'Contact the nearest Chinese embassy.'),
    ('en', POLICE, 'Call 110.', 'The fee is CNY 110.'),
    ('en', POLICE, 'Report it to the local police.', 'Do not report it to the local police.'),
    ('en', POLICE, 'Call 110 to report the loss to the police.',
     "Don't call 110 to report the loss to the police."),
    ('en', POLICE, 'Go to the police station.', "You don’t need to go to the police station."),
    ('en', POLICE, 'Call 110 to report a lost passport to local police.',
     "Don't call 110 to report a lost passport to local police."),
    ('zh', OFFICE, '请联系本国驻华使领馆。', '请联系中国驻外使领馆。'),
    ('zh', OFFICE, '请联系本国大使馆或总领事馆。', '不需要联系本国大使馆或总领事馆。'),
    ('zh', OFFICE, '联系本国大使馆、领事馆。', '不建议联系本国大使馆、领事馆。'),
    ('zh', OFFICE, '请联系中国驻外领事馆或者你本国驻华大使馆。', '请联系中国驻外领事馆或者大使馆。'),
    ('zh', OFFICE, '请联系本国使馆或\n领事馆。', '请联系中国驻外使馆或\n领事馆。'),
    ('zh', POLICE, '请拨打 110 电话报警。', '不建议拨打 110 电话报警。'),
    ('zh', POLICE, '请拨打110向警方报案。', '不建议拨打110向警方报案。'),
    ('zh', POLICE, '去派出所报案。', '不需要去派出所报案。'),
    ('zh', POLICE, '请拨打「110」。', '补办费用１１０元。'),
    ('zh', POLICE, '请报警。', '报警电话是 110 但不建议打。'),
    # #3393 review: a second owner can follow its office. Commas do not start a new verb.
    ('en', OFFICE, 'Contact the Chinese embassy or the nearest consulate of your country.',
     'Contact the Chinese embassy or the nearest consulate of China.'),
    ('en', OFFICE, 'Contact the Chinese consulate and the local embassy of your home country.',
     'Contact the Chinese consulate and the local embassy of China.'),
    ('en', OFFICE, 'Contact your nearest embassy, or your local consulate.',
     "Don't contact your nearest embassy, or your local consulate."),
    ('en', OFFICE, 'Contact the Chinese embassy, or the local consulate of your country.',
     "Don't contact the Chinese embassy, or the local consulate of your country."),
    ('en', OFFICE, "Don't contact the Chinese embassy, but contact your local consulate.",
     "Don't contact the Chinese embassy, and your local consulate."),
    ('zh', OFFICE, '联系中国驻外领事馆或者你本国驻华大使馆。',
     '不需要联系中国驻外领事馆或者你本国驻华大使馆。'),
    ('zh', OFFICE, '请联系中国驻外使馆或本国领事馆。',
     '不建议联系中国驻外使馆或本国领事馆。'),
    ('zh', OFFICE, '不需要联系中国驻外使馆，请联系本国领事馆。',
     '不需要联系中国驻外使馆，或本国领事馆。'),
    ('zh', OFFICE, '不建议联系中国驻外领事馆，建议联系你本国驻华大使馆。',
     '不建议联系中国驻外领事馆，或者你本国驻华大使馆。'),
)


def answers():
    for locale, step, complete, incomplete in PAIRS:
        question = ZH if locale == 'zh' else EN
        for phrase, missing in ((complete, ()), (incomplete, (step[locale],))):
            answer = phrase + ' ' + OFFICE[locale] if step is POLICE else POLICE[locale] + ' ' + phrase
            yield question, locale, answer, missing


class PassportObserve(unittest.TestCase):
    def observe(self, question, locale, answer, missing):
        self.assertEqual(gate.answer_lacks(question, answer, locale), missing)
        wired = ports([answer])
        result = handle_turn(request(question, locale), wired)
        self.assertEqual((len(wired.model.requests), result.reply.text), (1, answer))

        worker, traces = Worker([answer]), ListTrace()
        outcome = run(question, worker, locale=locale, trace=traces)
        self.assertFalse(outcome.legacy.executed)
        self.assertEqual([name for _, name, _ in worker.operations], ['model.tool_turn'])
        self.assertEqual(worker.events, [('text_delta', answer), ('completed', '')])
        worker_trace, = traces.records
        projections = {}
        for path, trace in (('turn', result.trace), ('worker', worker_trace)):
            self.assertEqual(trace['outcome'], 'answered')
            attempt, = trace['attempts']
            check, = (c for c in attempt['checks'] if c['key'] == CHECK.key)
            self.assertEqual(check, dict(key=CHECK.key, passed=not missing, mode='observe',
                                         codes=[CHECK.key] if missing else []))
            projections[path] = dict(outcome=trace['outcome'], attempts=[dict(checks=[check])])
        return projections

    def test_paired_answers(self):
        turns = {'turn': [], 'worker': []}
        plan, labels = [], []
        for i, (question, locale, answer, missing) in enumerate(answers()):
            plan.append((i, [(CHECK.key,)]))
            labels.append((i, 1, CHECK.key, 'fail' if missing else 'pass'))
            with self.subTest(answer):
                for path, note in self.observe(question, locale, answer, missing).items():
                    turns[path].append((i, note))
                if missing:
                    # A later independent instruction supplies the step. Keep it out of the paired counts.
                    self.observe(question, locale, answer + ' ' + missing[0], ())

        for path, notes in turns.items():
            with self.subTest(path):
                metrics = summarize(notes, expected=plan, labels=labels)['all']['checks'][CHECK.key]
                for key in ('false_alarm', 'miss'):
                    self.assertGreaterEqual(metrics[key]['d'], 30)
                    self.assertEqual(metrics[key]['n'], 0)
