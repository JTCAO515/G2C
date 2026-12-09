"""#2687: ModelInput.effort reaches the provider only when a caller names it; every old-chain call (effort None) keeps
its prepared input byte for byte."""
import json
from types import SimpleNamespace
import unittest

from cj_agent.provider import M4_NATIVE_TURN_BUFFERED
from cj_api.local_app import ISSUER, scope_for
from cj_api.real_services import ModelInput, RealServices, RealTools

SUBJECT = 'm4-synthetic-one'


class Effort(unittest.TestCase):
    def tools(self):
        from test_m4_real_services import KEY, Boundaries, sse
        fixture = Boundaries('test_native_tool_and_original_receipt')
        fixture.setUp()
        self.addCleanup(fixture.tearDown)
        provider = fixture.provider(sse())
        subjects = frozenset({SUBJECT})
        return RealTools(RealServices(provider, KEY, subjects, demo_subjects=subjects, national_subjects=subjects),
                         buffered_streaming_subjects=subjects), provider

    def prepared(self, tools, provider, **options):
        argument = ModelInput([dict(role='user', content='北京两天怎么玩？')], 'Answer the traveler', provider, {},
                              turn_profile=M4_NATIVE_TURN_BUFFERED, lio_answer=True, national=True, **options)
        return tools._model_input(argument)

    def test_no_effort_no_trace_of_it_in_the_prepared_input(self):
        tools, provider = self.tools()
        plain = self.prepared(tools, provider)
        self.assertEqual(plain.original_bytes, self.prepared(tools, provider, effort=None).original_bytes)
        self.assertNotIn(b'thinking_effort', plain.original_bytes)
        self.assertEqual(ModelInput(None, None, None, {}).effort, None)

    def test_a_named_effort_is_in_the_prepared_input_and_reaches_the_provider(self):
        tools, provider = self.tools()
        named = self.prepared(tools, provider, effort='max')
        self.assertEqual(json.loads(named.original_bytes)['thinking_effort'], 'max')
        without = json.loads(self.prepared(tools, provider).original_bytes)
        self.assertEqual({k: v for k, v in json.loads(named.original_bytes).items() if k != 'thinking_effort'}, without)
        seen = []

        def invoke(messages, system, attempt, **options):
            seen.append(options)
            return iter(())
        tools.services.model.invoke = invoke
        operation = SimpleNamespace(binding=SimpleNamespace(scope=scope_for(ISSUER, SUBJECT), run_id='run-1'),
                                    command=SimpleNamespace(attempt_id='attempt-1', output_limit=4096),
                                    operation_key='model.tool_turn.0', registration_id='model.tool_turn')
        for prepared, expected in ((named, 'max'), (self.prepared(tools, provider), None)):
            seen.clear()
            list(prepared.bind_operation(operation, lambda: True)())
            self.assertEqual(seen[0].get('effort'), expected)
            self.assertEqual('effort' in seen[0], expected is not None)
            # Every model call passes its own empty dict for the supplier's token counts; it is not the receipt.
            self.assertEqual(seen[0]['usage_out'], {})
            self.assertIsNot(seen[0]['usage_out'], seen[0]['receipt'])


if __name__ == '__main__':
    unittest.main()
