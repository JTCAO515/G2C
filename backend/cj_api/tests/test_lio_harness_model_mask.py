"""#2990: exercise the real registration codecs without starting any external operation."""
import json
import os
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from cj_agent.provider import DashScopeConfig, M4_BASE, M4_MODEL, MeteredDashScopeProvider
from cj_agent.worker import ModelMaskFailed
from cj_api.lio_dialogue_history import traveler_message
from cj_api.lio_harness.switch import PII_MASK
from cj_api.real_services import ModelInput, RealServices, RealTools, mask_model_text
from cj_api.rejected_intake_capture import intake_memory_descriptor
from cj_api.runtime_originals import memory_association
from cj_memory.runtime import RuntimeRun
from cj_message.lio_plan_memory import MEMORY_PREFIX, given_payload, shape
from cj_usage.authorization_budget import canonical
from cj_usage.metered_exit import BudgetUnknown
from runtime_adapter.contract import Invalid

from test_lio_harness_host import Legacy, SUBJECT, Worker, run
import test_lio_safety_gate_decline as mask_cases

synthetic = mask_cases.OverlappingExpiry.synthetic


class ModelMask(unittest.TestCase):
    def setUp(self):
        self.provider = MeteredDashScopeProvider(
            DashScopeConfig(M4_BASE, M4_MODEL, 'local-fixture-key'),
            SimpleNamespace(begin=self.fail, finish=self.fail))
        self.registry = RealTools(RealServices(self.provider, 'local-fixture-only', frozenset({SUBJECT}))).registrations
        self.marker = synthetic(311)
        self.messages = [dict(role='user', content='Question ' + self.marker)]

    def test_switch_is_read_before_freezing_each_request_and_does_not_mutate_the_source(self):
        argument = (self.messages, 'Context ' + self.marker, self.provider)
        for name, value in (('model.answer', argument), ('model.draft', argument),
                            ('model.lio_intake.9', (*argument, 0)), ('memory.lio_extract.1', argument)):
            with self.subTest(name=name), patch.dict(os.environ):
                prepare = self.registry[name].prepare_input
                os.environ.pop(PII_MASK, None)
                baseline = prepare(value).original_bytes
                self.assertTrue(baseline.count(self.marker.encode()) == 2)
                os.environ[PII_MASK] = '1'
                masked = prepare(value).original_bytes
                self.assertTrue(self.marker.encode() not in masked)
                self.assertEqual(masked.count('〔卡号已隐去〕'.encode()), 2)
                os.environ[PII_MASK] = '0'
                self.assertTrue(prepare(value).original_bytes == baseline)

    @patch.dict(os.environ, {PII_MASK: '1'})
    def test_native_followup_keeps_linkage_and_protects_reasoning_arguments_and_result(self):
        call = dict(id='call_local', type='function', function=dict(name='weather', arguments=json.dumps({'q': self.marker})))
        self.messages.extend([dict(role='assistant', content=None, reasoning_content=self.marker, tool_calls=[call]),
                              dict(role='tool', tool_call_id=call['id'], content=self.marker)])
        before = canonical(self.messages)
        prepare = self.registry['model.tool_turn'].prepare_input
        arg = ModelInput(self.messages, 'System', self.provider, {})
        prepared = prepare(arg).original_bytes
        self.assertTrue(self.marker.encode() not in prepared)
        self.assertTrue(canonical(self.messages) == before)
        values = json.loads(prepared)['messages']
        self.assertEqual(values[1]['tool_calls'][0]['id'], values[2]['tool_call_id'])
        call['id'] = self.marker
        with self.assertRaises(ModelMaskFailed):
            prepare(arg)

    @patch.dict(os.environ, {PII_MASK: '1'})
    def test_failure_in_current_or_history_never_calls_legacy_or_the_model(self):
        for prior in (False, True):
            with self.subTest(prior=prior):
                old = Legacy(texts=[self.marker] if prior else [])
                worker = Worker()
                def broken(text):
                    if text == self.marker:
                        raise ValueError(text)
                    return text
                with patch('cj_api.lio_safety_gate.id_mask', broken), self.assertRaises(ModelMaskFailed) as error:
                    run('Any advice?' if prior else self.marker, worker, old, mask=mask_model_text)
                self.assertTrue(self.marker not in str(error.exception))
                self.assertEqual((old.executed, worker.operations), ([], []))
        with patch('cj_api.lio_safety_gate.id_mask', side_effect=BudgetUnknown('unsettled')):
            with self.assertRaises(BudgetUnknown):
                mask_model_text(self.marker)

    @patch.dict(os.environ, {PII_MASK: '1'})
    def test_quoted_prefix_is_not_a_second_memory_slot_and_does_not_hide_the_real_one(self):
        payload = canonical(dict(version='MEMORY-RUN-CONSUME@2', items=[dict(text='quiet hotels ' + self.marker)]))
        memory = SimpleNamespace(snapshot=SimpleNamespace(epoch=9), payload=payload)
        quoted = MEMORY_PREFIX + 'Traveler quote ' + self.marker
        original = RuntimeRun.messages(memory, quoted)
        self.assertEqual(original[1], traveler_message(quoted))
        for guard in ('off', 'on'):
            with self.subTest(guard=guard), patch.dict(os.environ, {'CJ_LIO_MEMORY_GUARD': guard}):
                messages = shape(original, True)[0] if guard == 'on' else original
                self.assertEqual(len(messages), 2)
                sent = [dict(m, content=mask_model_text(m['content'])) for m in messages]
                self.assertTrue(self.marker.encode() not in canonical(sent))
                self.assertIsNone(given_payload(sent[1:]))
                descriptor = intake_memory_descriptor(memory, sent)
                self.assertEqual(descriptor['epoch'], 9)
                memory_association(dict(messages=sent), descriptor)
                with self.assertRaisesRegex(Invalid, 'ORIGINAL_MEMORY_INPUT_ASSOCIATION_CHANGED'):
                    memory_association(dict(messages=original), descriptor)
                with self.assertRaisesRegex(Invalid, 'ORIGINAL_MEMORY_DESCRIPTOR_UNAVAILABLE'):
                    memory_association(dict(messages=sent + sent), descriptor)
