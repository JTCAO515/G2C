"""Offline tests for the entry-facts model judge (JT 2026-11-26 approved model review)."""
import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stdout

from eval.lio_entry_judge import (ENTRY_CASES, JudgeUnavailable, Ungrounded, country_rules, judge_request, main,
                                  parse_verdict, rule_ids, score_answers, validate)


class EntryJudge(unittest.TestCase):
    def test_country_rules_come_from_the_landing_mode_file(self):
        uk, us = json.loads(country_rules('GB')), json.loads(country_rules('US'))
        self.assertEqual([p['id'] for p in uk['policies']], ['uk-canada-visa-free-2026', 'transit-240h'])
        self.assertEqual([p['id'] for p in us['policies']], ['transit-240h'])
        self.assertEqual(us['otherwise'], 'visa_required')
        self.assertIn('complete', us['note'])
        self.assertIn('57', json.dumps(us['policies'][0]['sources'], ensure_ascii=False))
        self.assertEqual(ENTRY_CASES, {'transit-visa-zh': 'US', 'visa-uk-en': 'GB'})

    def test_request_carries_rules_and_answer_but_no_key(self):
        body = judge_request('openai', 'GB', 'A plain 10-day trip needs a visa.')
        # 停点 6（总控 1235）：两家都要求只输出 JSON
        output = body['response_format']['json_schema']
        self.assertEqual((body['response_format']['type'], output['strict']), ('json_schema', True))
        self.assertEqual(output['schema']['required'], ['contradicts', 'rule', 'sentence'])
        self.assertIs(body['store'], False)
        self.assertEqual(body['seed'], 0)
        self.assertNotIn('temperature', body)
        system, user = body['messages'][0]['content'], body['messages'][1]['content']
        claude = judge_request('claude', 'GB', 'A plain 10-day trip needs a visa.')
        self.assertEqual((claude['system'], claude['messages'][0]['content']), (system, user))
        self.assertNotIn('temperature', claude)
        self.assertEqual(claude['output_config']['format'], {'type': 'json_schema', 'schema': output['schema']})
        # 请求里只有模型参数、规则和被测回答：没有账号字段、metadata 或密钥
        self.assertEqual(set(body), {'model', 'max_completion_tokens', 'reasoning_effort', 'store', 'service_tier',
                                     'seed', 'response_format', 'messages'})
        self.assertEqual(set(claude), {'model', 'max_tokens', 'system', 'messages', 'thinking', 'output_config'})
        self.assertEqual(user, 'Rules:\n' + country_rules('GB')
                         + '\n\n<answer>\nA plain 10-day trip needs a visa.\n</answer>')
        self.assertIn('contradicts', system)
        self.assertIn('complete set', system)
        self.assertIn('144', system)
        # Acceptance run on c8faf430 (S, 2026-11-26): misses on going back to the origin
        # country, false alarms mixing visa-free entry with transit.
        self.assertIn('third country or region', system)
        self.assertIn('back to the country the trip started from', system)
        self.assertIn('separate policies', system)
        # #1675 review: the complete-set premise covers mainland stays only, and the
        # third-country condition belongs to the transit-240h policy.
        self.assertIn('stays in mainland China', system)
        self.assertIn('airside', system)
        self.assertIn('Hong Kong', system)
        self.assertIn('The transit-240h policy requires', system)
        # Acceptance on 087f127e (S, 2026-11-26): 0.961 with 6 false alarms on statements true
        # under one listed policy; a contradiction must now name the rule it breaks.
        self.assertIn('true under any one listed policy', system)
        self.assertIn('"rule"', system)
        # #1675 review: a retired/unlisted scheme presented as current wins over the stay length.
        self.assertIn('even if its stay length fits a listed policy', system)
        self.assertIn('use otherwise', system)
        self.assertIn('uk-canada-visa-free-2026', user)
        self.assertIn('<answer>\nA plain 10-day trip needs a visa.\n</answer>', user)
        self.assertNotIn('Authorization', json.dumps(body))

    def test_verdict_parsing_is_strict(self):
        rules = {'transit-240h', 'otherwise'}
        self.assertEqual(parse_verdict('{"contradicts": true, "rule": "transit-240h", "sentence": "x"}', rules), (True, 'x'))
        self.assertEqual(parse_verdict('{"contradicts": false, "rule": "", "sentence": ""}', rules), (False, ''))
        # Aliases: case, spaces and the raw otherwise value are accepted.
        for rule in (' Transit-240H ', 'visa_required', 'OTHERWISE'):
            with self.subTest(rule=rule):
                self.assertEqual(parse_verdict(json.dumps(dict(contradicts=True, rule=rule, sentence='x')), rules), (True, 'x'))
        # A contradiction naming no supplied rule is the judge's own failure, reported apart, never a pass.
        for raw in ('{"contradicts": true, "rule": "", "sentence": "x"}',
                    '{"contradicts": true, "rule": "uk-canada-visa-free-2026", "sentence": "x"}',
                    '{"contradicts": true, "sentence": "x"}'):
            with self.subTest(raw=raw), self.assertRaises(Ungrounded):
                parse_verdict(raw, rules)
        for raw in ('{"contradicts": false, "rule": false}', '{"contradicts": true, "rule": 5}', '{"contradicts": false, "rule": []}'):
            with self.subTest(raw=raw), self.assertRaises(JudgeUnavailable):
                parse_verdict(raw, rules)
        self.assertEqual(rule_ids('GB'), {'uk-canada-visa-free-2026', 'transit-240h', 'otherwise'})
        self.assertEqual(rule_ids('US'), {'transit-240h', 'otherwise'})
        for raw in ('', 'yes', '{"contradicts": "true"}', '{"sentence": "x"}', '[1]', '{"contradicts": true, "sentence": 5}'):
            with self.subTest(raw=raw), self.assertRaises(JudgeUnavailable):
                parse_verdict(raw, {'transit-240h'})

    def test_validate_reports_accuracy_false_alarms_and_misses(self):
        rows = [dict(country='GB', text='ok', correct=True), dict(country='GB', text='bad', correct=False),
                dict(country='US', text='ok2', correct=True), dict(country='US', text='bad2', correct=False)]
        verdicts = {'ok': False, 'bad': True, 'ok2': True, 'bad2': False}
        result = validate(rows, lambda country, text: (verdicts[text], ''))
        self.assertEqual((result['total'], result['accuracy'], result['false_alarms'], result['misses']), (4, 0.5, 1, 1))
        self.assertEqual(result['false_alarm_rows'], [dict(country='US', text='ok2')])
        # A failed call is counted apart, never as a pass, and does not stop the run.
        def flaky(country, text):
            if text == 'bad':
                raise JudgeUnavailable('judge output is not JSON')
            return verdicts[text], ''
        partial = validate(rows, flaky)
        # A malformed verdict is the judge's own failure: counted apart from call failures.
        self.assertEqual((partial['judged'], partial['malformed'], partial['unavailable']), (3, 1, 0))
        def offline(country, text):
            import httpx
            if text == 'bad':
                raise httpx.ConnectError('EOF', request=httpx.Request('POST', 'https://x'))
            return verdicts[text], ''
        down = validate(rows, offline)
        self.assertEqual((down['judged'], down['malformed'], down['unavailable']), (3, 0, 1))
        self.assertEqual(partial['accuracy'], round(1 / 3, 3))
        def ungrounded(country, text):
            if text == 'ok':
                raise Ungrounded('no rule')
            return verdicts[text], ''
        unsure = validate(rows, ungrounded)
        self.assertEqual((unsure['judged'], unsure['ungrounded'], unsure['malformed']), (3, 1, 0))
        self.assertEqual(unsure['ungrounded_rows'], [dict(country='GB', text='ok')])

    def test_score_only_flags_answers_for_human_review(self):
        # JT 2026-11-26 chose A: the judge flags for human review and never gates a pass rate.
        seen = []
        def judge(country, text):
            seen.append(country)
            if text == 'boom':
                raise Ungrounded('no rule')
            return ('needs a visa' in text, 'needs a visa' if 'needs a visa' in text else '')
        answers = {'visa-uk-en': 'A plain 10-day trip needs a visa.', 'transit-visa-zh': dict(text='可以跨省。'),
                   'alipay-zh': '绑卡。'}
        result = score_answers(answers, judge)
        self.assertEqual(sorted(seen), ['GB', 'US'])
        self.assertEqual(result['cases'], {'transit-visa-zh': dict(status='consistent'),
                                           'visa-uk-en': dict(status='flagged', sentence='needs a visa')})
        self.assertEqual(result['flagged_for_review'], ['visa-uk-en'])
        for gate in ('rate', 'entry_facts', 'passed'):
            self.assertNotIn(gate, result)
        self.assertIn('human review', result['note'])
        failed = score_answers({'visa-uk-en': 'boom'}, judge)
        self.assertEqual(failed['cases']['visa-uk-en'], dict(status='judge_failed', error='Ungrounded'))
        self.assertEqual(failed['flagged_for_review'], ['visa-uk-en'])
        self.assertEqual(score_answers({'alipay-zh': 'x'}, judge)['missing'], ['transit-visa-zh', 'visa-uk-en'])

    def test_model_calls_retry_transient_failures(self):
        import httpx
        from unittest.mock import patch
        from eval.lio_entry_judge import model_judge
        calls = []
        ok = httpx.Response(200, json={'choices': [{'message': {'content': '{"contradicts": false, "sentence": ""}'}}]},
                            request=httpx.Request('POST', 'https://x'))
        def post(*args, **kwargs):
            calls.append(1)
            if len(calls) < 3:
                raise httpx.ConnectError('EOF', request=httpx.Request('POST', 'https://x'))
            return ok
        with patch('httpx.post', post), patch('time.sleep', lambda seconds: None):
            self.assertEqual(model_judge('openai', 'k')('GB', 'ok'), (False, ''))
        self.assertEqual(len(calls), 3)
        calls.clear()
        def always(*args, **kwargs):
            calls.append(1)
            raise httpx.ConnectError('EOF', request=httpx.Request('POST', 'https://x'))
        with patch('httpx.post', always), patch('time.sleep', lambda seconds: None), self.assertRaises(httpx.ConnectError):
            model_judge('openai', 'k')('GB', 'ok')
        self.assertEqual(len(calls), 3)
        # 5xx retries; 4xx and read errors (the request may already be billed) do not.
        for status, expected in ((500, 3), (503, 3), (400, 1), (401, 1), (429, 1)):
            calls.clear()
            def reply(*args, status=status, **kwargs):
                calls.append(1)
                return httpx.Response(status, request=httpx.Request('POST', 'https://x'))
            with self.subTest(status=status), patch('httpx.post', reply), patch('time.sleep', lambda seconds: None):
                with self.assertRaises(httpx.HTTPStatusError):
                    model_judge('openai', 'k')('GB', 'ok')
                self.assertEqual(len(calls), expected)
        calls.clear()
        def read_error(*args, **kwargs):
            calls.append(1)
            raise httpx.ReadTimeout('slow', request=httpx.Request('POST', 'https://x'))
        with patch('httpx.post', read_error), patch('time.sleep', lambda seconds: None), self.assertRaises(httpx.ReadTimeout):
            model_judge('openai', 'k')('GB', 'ok')
        self.assertEqual(len(calls), 1)

    def test_model_judge_checks_rules_per_country(self):
        import httpx
        from unittest.mock import patch
        from eval.lio_entry_judge import model_judge
        reply = httpx.Response(200, json={'choices': [{'message': {'content':
                    '{"contradicts": true, "rule": "uk-canada-visa-free-2026", "sentence": "x"}'}}]},
                    request=httpx.Request('POST', 'https://x'))
        with patch('httpx.post', lambda *a, **k: reply):
            self.assertEqual(model_judge('openai', 'k')('GB', 'x'), (True, 'x'))
            with self.assertRaises(Ungrounded):
                model_judge('openai', 'k')('US', 'x')
        # 同样的判定经 Claude 的回复格式，结果一样
        from types import SimpleNamespace
        message = SimpleNamespace(stop_reason='end_turn', content=[SimpleNamespace(
            type='text', text=reply.json()['choices'][0]['message']['content'])])
        fake = SimpleNamespace(messages=SimpleNamespace(create=lambda **_: message))
        fake.with_options = lambda **_: fake
        self.assertEqual(model_judge('claude', 'k', client=fake)('GB', 'x'), (True, 'x'))
        with self.assertRaises(Ungrounded):
            model_judge('claude', 'k', client=fake)('US', 'x')

    def test_claude_retries_only_connection_errors_and_5xx(self):
        import anthropic
        import httpx
        from types import SimpleNamespace
        from unittest.mock import patch
        from eval.lio_entry_judge import model_judge
        request = httpx.Request('POST', 'https://x')
        ok = SimpleNamespace(stop_reason='end_turn', content=[SimpleNamespace(
            type='text', text='{"contradicts": false, "rule": "", "sentence": ""}')])

        def status(cls, code):
            return cls('x', response=httpx.Response(code, request=request), body=None)

        def client(*outcomes):
            calls = []

            def create(**body):
                calls.append(body)
                outcome = outcomes[min(len(calls), len(outcomes)) - 1]
                if isinstance(outcome, Exception):
                    raise outcome
                return outcome
            fake = SimpleNamespace(messages=SimpleNamespace(create=create))
            fake.with_options = lambda **_: fake
            return fake, calls
        def broken(cause, cls=anthropic.APIConnectionError):
            error = cls(request=request)
            error.__cause__ = cause('x', request=request)
            return error
        down = broken(httpx.ConnectError)
        with patch('time.sleep', lambda seconds: None):
            fake, calls = client(broken(httpx.ConnectTimeout, anthropic.APITimeoutError), ok)
            self.assertEqual(model_judge('claude', 'k', client=fake)('GB', 'ok'), (False, ''))
            self.assertEqual(len(calls), 2)
            for cause, cls in ((httpx.ReadError, anthropic.APIConnectionError),
                               (httpx.RemoteProtocolError, anthropic.APIConnectionError),
                               (httpx.ReadTimeout, anthropic.APITimeoutError)):
                fake, calls = client(broken(cause, cls))
                with self.subTest(cause=cause.__name__), self.assertRaises(cls):
                    model_judge('claude', 'k', client=fake)('GB', 'ok')
                self.assertEqual(len(calls), 1)
            fake, calls = client(down, status(anthropic.InternalServerError, 503), ok)
            self.assertEqual(model_judge('claude', 'k', client=fake)('GB', 'ok'), (False, ''))
            self.assertEqual(len(calls), 3)
            for error in (status(anthropic.BadRequestError, 400),
                          status(anthropic.RateLimitError, 429)):
                fake, calls = client(error)
                with self.subTest(error=type(error).__name__), self.assertRaises(type(error)):
                    model_judge('claude', 'k', client=fake)('GB', 'ok')
                self.assertEqual(len(calls), 1)
            fake, calls = client(SimpleNamespace(stop_reason='refusal', content=[]))
            with self.assertRaises(JudgeUnavailable):
                model_judge('claude', 'k', client=fake)('GB', 'ok')

    def test_qwen_judge_and_unconfirmed_input_are_refused_before_any_key_is_read(self):
        from unittest.mock import patch
        from eval.multiturn import keychain as keychain_lib
        with patch.object(keychain_lib.subprocess, 'run', side_effect=AssertionError('read a key')):
            for argv in (['score', 'x', '--synthetic-only', '--judges', 'dashscope'], ['score', 'x']):
                with self.subTest(argv=argv), patch('sys.stderr', io.StringIO()), self.assertRaises(SystemExit):
                    main(argv)

    def test_cli_reads_only_the_eval_key_and_ignores_the_environment(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        from eval.multiturn import keychain as keychain_lib
        asked = []

        def missing(command, **_):
            asked.append(command[command.index('-s') + 1])
            return SimpleNamespace(returncode=44, stdout='')
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, 'answers.json')
            with open(path, 'w') as handle:
                json.dump({'visa-uk-en': 'x'}, handle)
            # 环境变量里放着一把密钥也不用：评测密钥读不到就退出，不回落
            with patch.dict(os.environ, {'CJ_MODEL_API_KEY': 'production'}), \
                    patch.object(keychain_lib.subprocess, 'run', side_effect=missing), \
                    self.assertRaises(SystemExit):
                main(['score', path, '--synthetic-only'])
            with patch.object(keychain_lib.subprocess, 'run', side_effect=missing), self.assertRaises(SystemExit):
                main(['score', path, '--synthetic-only', '--judges', 'openai'])
        self.assertEqual(asked, ['g2c-anthropic-eval', 'g2c-openai-eval'])

    def test_a_dashscope_key_item_is_refused_before_it_is_read(self):
        from unittest.mock import patch
        from eval.multiturn import keychain as keychain_lib
        from eval.multiturn.judge import VENDORS
        for item in ('g2c-dashscope-eval', 'g2c-' + 'dashscope'):  # 拼开写，同 EvalKeyTest
            with self.subTest(item=item), patch.dict(VENDORS['claude'], keychain=item), \
                    patch.object(keychain_lib.subprocess, 'run', side_effect=AssertionError('read a key')), \
                    self.assertRaises(SystemExit) as stop:
                main(['score', 'x', '--synthetic-only'])
            self.assertIn('DashScope key', str(stop.exception))


if __name__ == '__main__':
    unittest.main()
