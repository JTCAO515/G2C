"""#2735: check the tool feedback on the next model request, using the offline worker."""
import json
import unittest

from cj_agent.provider import ProviderFailed, ProviderUnknown
from cj_api.lio_harness import tools

from test_lio_harness_host import SHANGHAI, WEATHER, Worker, call, run
from test_lio_harness_tools import FACT, NO_PLACE, VISITOR

TRANSPORT = 'How do I get to the Bund in Shanghai by metro?'
CASES = {
    # Traveler question, registered operation, empty response, actionable part of the hint.
    'place_search': (TRANSPORT, 'tool.place', NO_PLACE, 'shorter or more common keyword'),
    'place_detail': (TRANSPORT, 'tool.place', NO_PLACE, 'Search the place again'),
    'place_route': (TRANSPORT, 'tool.place', NO_PLACE, 'answer without a route'),
    'weather': ('Will it rain in Shanghai tomorrow?', 'tool.weather', dict(WEATHER, forecasts=[]),
                'ask for dates'),
    'fact': ("I'm German. Do I need a visa for a two-week trip?", 'tool.fact', dict(FACT, excerpts=[]),
             'point the traveler to the National Immigration Administration'),
    'visitor_fact': ('How do I pay for things in China?', 'tool.visitor_fact', dict(VISITOR, entries=[]),
                     'say what to check where'),
}


class ToolFeedback(unittest.TestCase):
    def feedback(self, name, *, city=SHANGHAI, arguments=None, response=None):
        question, registration, _, _ = CASES[name]
        args = tools.EXAMPLES[name] if arguments is None else arguments
        table = {} if response is None else {registration: response}
        worker = Worker([[call(name, args)], 'I cannot confirm.'], city=city, tools_table=table)
        run(question, worker)
        first, *operations, second = worker.operations
        self.assertEqual((first[1], second[1]), ('model.tool_turn', 'model.tool_turn'))
        self.assertEqual([op for _, op, _ in operations], list(table))
        message = second[2].messages[-1]
        self.assertEqual((message['role'], message['tool_call_id']), ('tool', 'call_1'))
        return message['content']

    def test_unconfirmed_city_prompts_one_question_without_dispatch(self):
        for name in tools.CITY_TOOLS:
            with self.subTest(tool=name):
                self.assertIn('ask the traveler which city in one question', self.feedback(name, city=None))

    def test_missing_field_names_the_field_and_shows_an_example_without_dispatch(self):
        for name in tools.NAMES:
            with self.subTest(tool=name):
                args = tools.EXAMPLES[name].copy()
                field = next(iter(args))
                del args[field]
                content = self.feedback(name, arguments=args)
                self.assertIn(f'the field {field} is missing', content)
                self.assertIn(tools.example(name), content)

    def test_failed_lookup_says_not_to_repeat_and_does_not_echo_the_exception(self):
        for name in tools.NAMES:
            for error in (ProviderUnknown, ProviderFailed):
                with self.subTest(tool=name, error=error.__name__):
                    content = self.feedback(name, response=error('private-reference'))
                    self.assertIn('Do not send the same call again', content)
                    self.assertIn('say what you could not confirm', content)
                    self.assertNotIn('private-reference', content)

    def test_empty_lookup_suggests_a_next_step_for_that_tool(self):
        for name in tools.NAMES:
            with self.subTest(tool=name):
                _, _, empty, hint = CASES[name]
                body = json.loads(self.feedback(name, response=empty))
                self.assertIn(hint, body['next_step'])

    def test_guidance_keeps_the_readable_text_without_the_catalogue_id(self):
        content = self.feedback('visitor_fact', response=VISITOR)
        entry, = VISITOR['entries']
        self.assertIn(entry['text_en'], content)
        self.assertNotIn(entry['id'], content)
