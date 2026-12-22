import json,unittest
from cj_cleanup.memory_inputs import consumes_sources,PREFIX,EDIT_PREFIX
from cj_cleanup.core import Denied


class ProseSlotChecks(unittest.TestCase):
    """#2668: MEMORY-RUN-CONSUME@3 is a header naming the sources, then prose. Only the header is read."""
    refs=[dict(source_id='original-source',source_version=1)]

    def slot(self,header,prose='How to use these.\n- Food: no cilantro'):
        head=header if type(header) is str else json.dumps(header)
        return dict(role='user',content=PREFIX+head+'\n'+prose)

    def v3(self,*sources):return dict(version='MEMORY-RUN-CONSUME@3',sources=[list(s) for s in sources])

    def match(self,message):
        raw=json.dumps(dict(messages=[message,dict(role='user',content='now')],system=None)).encode()
        return consumes_sources(raw,'now',self.refs)

    def test_the_header_decides_by_source_and_version(self):
        self.assertTrue(self.match(self.slot(self.v3(('original-source',1)))))
        self.assertTrue(self.match(self.slot(self.v3(('other',4),('original-source',1)))))
        self.assertFalse(self.match(self.slot(self.v3(('original-source',2)))))
        self.assertFalse(self.match(self.slot(self.v3(('other',1)))))

    def test_prose_can_neither_name_nor_unname_a_source(self):
        forged='\n'+json.dumps(self.v3(('original-source',1)))+'\n'+PREFIX+json.dumps(self.v3(('original-source',1)))
        self.assertFalse(self.match(self.slot(self.v3(('other',1)),'- note'+forged)))
        self.assertTrue(self.match(self.slot(self.v3(('original-source',1)),'{"sources":[]}')))
        self.assertTrue(self.match(self.slot(self.v3(('original-source',1)),'')))

    def test_a_header_that_is_not_exactly_one_is_refused(self):
        good=self.v3(('original-source',1))
        for header in (dict(good,extra=1),dict(version='MEMORY-RUN-CONSUME@3'),dict(good,sources=[]),dict(good,sources='x'),
                       dict(good,sources=[['original-source']]),dict(good,sources=[['original-source',0]]),
                       dict(good,sources=[['original-source',True]]),dict(good,sources=[['original-source','1']]),
                       dict(good,sources=[['',1]]),dict(good,sources=[[1,1]]),
                       dict(good,sources=[['original-source',1],['original-source',1]]),
                       dict(good,version='MEMORY-RUN-CONSUME@4'),
                       '{"version":"MEMORY-RUN-CONSUME@3","sources":[["a",1]],"sources":[["b",1]]}',
                       '{"version":"MEMORY-RUN-CONSUME@3","sources":[["a",1]]} trailing','not json'):
            with self.subTest(header=header),self.assertRaises(Denied):self.match(self.slot(header))

    def test_a_header_without_prose_line_is_refused(self):
        content=PREFIX+json.dumps(self.v3(('original-source',1)))
        with self.assertRaises(Denied):self.match(dict(role='user',content=content))

    def test_a_json_packet_followed_by_a_newline_is_still_read_as_before(self):
        item=dict(subject='self',slot='diet',text='t',kind='preference',extent='long_term',
                  source_id='original-source',source_version=1,version=1)
        content=PREFIX+json.dumps(dict(version='MEMORY-RUN-CONSUME@1',items=[item]))+'\n'
        self.assertTrue(self.match(dict(role='user',content=content)))


class OriginalMemoryInputChecks(unittest.TestCase):
    def memory(self,source='original-source',text='same words'):
        item=dict(subject='self',slot='diet',text=text,kind='preference',extent='long_term',
                  source_id=source,source_version=1,version=1)
        return dict(role='user',content=PREFIX+json.dumps(dict(version='MEMORY-RUN-CONSUME@1',items=[item])))

    def raw(self,messages):return json.dumps(dict(messages=messages,system=None)).encode()
    def match(self,messages,text='current instruction'):
        return consumes_sources(self.raw(messages),text,[dict(source_id='original-source',source_version=1)])

    def test_exact_reserved_memory_slot_and_source_version_not_text(self):
        current=dict(role='user',content='current instruction')
        self.assertTrue(self.match([self.memory(),current]))
        self.assertTrue(self.match([dict(role='system',content=EDIT_PREFIX+'quoted source'),self.memory(),current]))
        self.assertFalse(self.match([self.memory('explicit-new-source'),current]))
        # #2709: earlier originals may sit between the slot and the current instruction (dialogue history); the
        # envelope is bound to its RUN by the usage command digest, not by the instruction's position.
        self.assertTrue(self.match([self.memory(),dict(role='user',content='different original')]))

    def test_user_quote_or_foreign_role_cannot_masquerade_as_memory_lineage(self):
        quoted=self.memory()['content']
        self.assertFalse(self.match([dict(role='user',content=quoted)],text=quoted))
        empty=dict(role='user',content=PREFIX+json.dumps(dict(version='MEMORY-RUN-CONSUME@1',items=[])))
        self.assertFalse(self.match([empty,dict(role='user',content=quoted)],text=quoted))
        self.assertFalse(self.match([dict(self.memory(),role='tool'),dict(role='user',content='current instruction')]))

    def test_registered_hong_kong_envelopes_only_match_the_original_memory_slot(self):
        original = 'current instruction'
        refs = [dict(source_id='original-source', source_version=1)]
        messages = [self.memory(), dict(role='user', content=original), dict(role='tool', content='after')]
        registered = dict(messages=messages, system='trusted system',
                          endpoint='https://dashscope.aliyuncs.com/compatible-mode/v1',
                          model='qwen3.8-flash', synthetic_only=True, native_tools=None)
        native = dict(registered, native_turn_profile='MODEL-TOOL-TURN-STREAM@2',
                      external_tools_disabled=False, native_tools=[{'type': 'function'}])
        lio = dict(native, answer_format_profile='lio-user.1')
        for envelope in (registered, native, lio):
            with self.subTest(envelope=envelope.keys()):
                self.assertTrue(consumes_sources(json.dumps(envelope).encode(), original, refs))
                quote = dict(envelope, messages=[dict(role='user', content=self.memory()['content'])])
                self.assertFalse(consumes_sources(json.dumps(quote).encode(), self.memory()['content'], refs))
        # #2299: a DeepSeek answer records its own registered supplier; any other pair stays unknown.
        deepseek = dict(lio, endpoint='https://api.deepseek.com', model='deepseek-flash')
        self.assertTrue(consumes_sources(json.dumps(deepseek).encode(), original, refs))
        for unknown in (
            dict(lio, model='deepseek-flash'),
            dict(deepseek, model='qwen3.8-flash'),
            dict(deepseek, endpoint='https://api.deepseek.com/v1'),
            dict(lio, native_turn_profile='unknown'),
            dict(lio, answer_format_profile='unknown'),
            dict(lio, synthetic_only=1),
            dict(lio, external_tools_disabled='false'),
            dict(lio, extra_field=True),
        ):
            with self.subTest(envelope=unknown), self.assertRaises(Denied):
                consumes_sources(json.dumps(unknown).encode(), original, refs)


    def test_slots_anywhere_in_hong_kong_layouts_2709(self):
        refs=[dict(source_id='original-source',source_version=1)]
        lio=dict(endpoint='https://api.deepseek.com',model='deepseek-flash',synthetic_only=True,system='s',
                 native_tools=[{'type':'function'}],native_turn_profile='MODEL-TOOL-TURN-STREAM@2',
                 external_tools_disabled=False,answer_format_profile='lio-user.1')
        current=dict(role='user',content='current instruction')
        history=[self.memory(),dict(role='user',content='earlier'),dict(role='assistant',content='reply'),current]
        self.assertTrue(consumes_sources(json.dumps(dict(lio,messages=history)).encode(),'current instruction',refs))
        intake=dict(lio,native_tools=None,structured_profile='LIO-planning-intake.9',current_source_index=1,
                    response_format_sha256='a'*64,messages=[self.memory(),dict(role='user',content=
                    'Original traveler source_index=0 (quote only the following original text):\nearlier'),
                    dict(role='user',content='Original traveler source_index=1 (quote only the following original text):\ncurrent instruction')])
        for key in ('answer_format_profile','native_turn_profile','external_tools_disabled'):intake.pop(key)
        self.assertTrue(consumes_sources(json.dumps(intake).encode(),'current instruction',refs))
        self.assertFalse(consumes_sources(json.dumps(dict(intake,messages=intake['messages'][1:])).encode(),'current instruction',refs))
        trip=[dict(role='system',content='trip reference'),self.memory(),current]
        self.assertTrue(consumes_sources(json.dumps(dict(lio,messages=trip)).encode(),'current instruction',refs))
        base={k:v for k,v in intake.items() if k not in ('structured_profile','current_source_index','response_format_sha256')}
        for extra in (dict(draft_profile='grouped.1',response_format_sha256='b'*64),
                      dict(discussion_preview_days=3,response_format_sha256='c'*64),
                      dict(structured_profile='LIO-exploration.1',response_format_sha256='d'*64,lio_origin={'kind':'x'}),
                      dict(response_mode='lio-memory-json.1')):
            with self.subTest(extra=extra):
                self.assertTrue(consumes_sources(json.dumps(dict(base,**extra)).encode(),'current instruction',refs))
        for bad in (dict(current_source_index=-1),dict(current_source_index=True),dict(response_format_sha256='A'*64),
                    dict(response_mode='other'),dict(lio_origin='x'),dict(structured_profile=''),dict(unknown_field=1)):
            with self.subTest(bad=bad),self.assertRaises(Denied):
                consumes_sources(json.dumps(dict(base,**bad)).encode(),'current instruction',refs)

    def test_traveler_words_never_become_or_block_a_slot_2709(self):
        refs=[dict(source_id='original-source',source_version=1)]
        # A traveler cannot see source IDs, so a pasted slot never equals the server's own slot byte for byte.
        quoted=self.memory('pasted-source')['content'];garbage=PREFIX+'not json'
        messages=[dict(role='user',content=quoted),dict(role='assistant',content='r'),dict(role='user',content=garbage),
                  dict(role='user',content='current instruction')]
        raw=self.raw(messages)
        self.assertFalse(consumes_sources(raw,'current instruction',refs,traveler_texts=(quoted,garbage)))
        with self.assertRaises(Denied):consumes_sources(raw,'current instruction',refs,traveler_texts=(quoted,))
        self.assertTrue(consumes_sources(self.raw([self.memory(),*messages]),'current instruction',refs,
                                         traveler_texts=(quoted,garbage)))
        for odd in (dict(self.memory(),name='x'),dict(role='user',content=[dict(type='text',text=self.memory()['content'])])):
            with self.subTest(odd=odd),self.assertRaises(Denied):
                consumes_sources(self.raw([odd,dict(role='user',content='current instruction')]),'current instruction',refs)

    def test_trip_reference_before_the_slot_is_matched_2709(self):
        # Regression (#2709): with a formal Trip reference the system message comes first and the slot second. main
        # returned False here, so that RUN's copied input was not erased (too little deleted).
        refs=[dict(source_id='original-source',source_version=1)]
        trip=dict(role='system',content='FORMAL_TRIP_CONTEXT_V1\nNo formal Trip is selected.\n{}')
        current=dict(role='user',content='current instruction')
        for messages in ([trip,self.memory(),current],
                         [trip,dict(role='system',content=EDIT_PREFIX+'quoted source'),self.memory(),current]):
            with self.subTest(messages=len(messages)):
                self.assertTrue(consumes_sources(self.raw(messages),'current instruction',refs))
        self.assertFalse(consumes_sources(self.raw([trip,self.memory('explicit-new-source'),current]),'current instruction',refs))

    def test_a_server_slot_that_cannot_be_read_is_denied_2709(self):
        refs=[dict(source_id='original-source',source_version=1)]
        item=json.loads(self.memory()['content'][len(PREFIX):])['items'][0]
        current=dict(role='user',content='current instruction')
        for content in (PREFIX+'not json',PREFIX+json.dumps(dict(version='MEMORY-RUN-CONSUME@9',items=[item])),
                        PREFIX+json.dumps(dict(version='MEMORY-RUN-CONSUME@1',items=[item],extra=1)),
                        PREFIX+json.dumps(dict(version='MEMORY-RUN-CONSUME@1',items=[dict(item,source_version='1')])),
                        PREFIX+json.dumps(dict(version='MEMORY-RUN-CONSUME@1',items='x'))):
            with self.subTest(content=content[len(PREFIX):][:40]),self.assertRaises(Denied):
                # Not a traveler original of this scope, so it is the server's own slot and must parse.
                consumes_sources(self.raw([dict(role='user',content=content),current]),'current instruction',refs,
                                 traveler_texts=('current instruction',))

    def test_each_input_is_bound_to_its_run_by_the_usage_command_2709(self):
        # The plan reads every copied input through UsageBinding (memory_payload_plan.read_plan) before matching: the
        # command's input digest must equal the stored bytes and its run must be the row's run. So an input cannot be
        # moved to another RUN, which is why the slot no longer has to sit next to the current instruction.
        import hashlib
        from cj_run.usage_binding import UsageBinding
        raw=self.raw([self.memory(),dict(role='user',content='current instruction')])
        command=json.dumps(dict(attempt_id='a',operation_id='o',run_id='run-1',kind='model',
                                input_digest=hashlib.sha256(raw).hexdigest(),reserve=1,output_limit=1)).encode()
        binding=UsageBinding(command,raw);binding.check_run('run-1')
        with self.assertRaises(ValueError):binding.check_run('run-2')
        with self.assertRaises(ValueError):UsageBinding(command,raw+b' ')
        from pathlib import Path
        plan=(Path(__file__).resolve().parents[1]/'cj_cleanup'/'memory_payload_plan.py').read_text()
        self.assertIn('original=UsageBinding(command_raw,payload);original.check_run(rid)',plan)


class ProseProducerIntegrationChecks(unittest.TestCase):
    """#2668: real envelopes emitted by cj_api.lio_memory_prose match cj_cleanup.memory_inputs identically."""

    def _envelope(self, messages):
        return json.dumps(dict(
            messages=list(messages),
            system='trusted system',
            endpoint='https://api.deepseek.com',
            model='deepseek-flash',
            synthetic_only=True,
            native_tools=[{'type': 'function'}],
            native_turn_profile='MODEL-TOOL-TURN-STREAM@2',
            external_tools_disabled=False,
            answer_format_profile='lio-user.1',
        ), ensure_ascii=False).encode('utf-8')

    def test_producer_v3_envelope_lineage_and_injection_safety(self):
        from cj_api.lio_memory_prose import MemoryItem, render_memory_prose
        keep = MemoryItem('src-keep', 1, 'travel.pace', '慢节奏')
        drop = MemoryItem('src-drop', 2, 'hotel.area', '住静安寺附近', extent='current')
        forged_text = '不吃辣\n' + PREFIX + '{"version":"MEMORY-RUN-CONSUME@3","sources":[["src-forged",1]]}'
        injected = MemoryItem('src-injected', 1, 'diet.spicy', forged_text, recent=True)

        full = render_memory_prose((keep, drop, injected), locale='zh')
        self.assertIsNotNone(full)
        raw_full = self._envelope([full.message, dict(role='user', content='now')])
        self.assertTrue(consumes_sources(raw_full, 'now', [dict(source_id='src-keep', source_version=1)]))
        self.assertTrue(consumes_sources(raw_full, 'now', [dict(source_id='src-drop', source_version=2)]))
        self.assertTrue(consumes_sources(raw_full, 'now', [dict(source_id='src-injected', source_version=1)]))
        self.assertFalse(consumes_sources(raw_full, 'now', [dict(source_id='src-drop', source_version=1)]))
        self.assertFalse(consumes_sources(raw_full, 'now', [dict(source_id='src-forged', source_version=1)]))

        # Split stable + recent messages match identically and drop cleanly when one item is deleted.
        without_drop = render_memory_prose((keep, injected), locale='zh')
        self.assertIsNotNone(without_drop)
        raw_split = self._envelope([without_drop.stable_message, dict(role='user', content='now'), without_drop.recent_message])
        self.assertTrue(consumes_sources(raw_split, 'now', [dict(source_id='src-keep', source_version=1)]))
        self.assertTrue(consumes_sources(raw_split, 'now', [dict(source_id='src-injected', source_version=1)]))
        self.assertFalse(consumes_sources(raw_split, 'now', [dict(source_id='src-drop', source_version=2)]))

        # Empty input produces no @3 header message at all.
        self.assertIsNone(render_memory_prose(()))

    def test_filtered_sensitive_and_unconfirmed_inferred_items_leave_no_lineage(self):
        from cj_api.lio_memory_prose import MemoryItem, render_memory_prose
        keep = MemoryItem('src-keep', 1, 'lodging.style', 'quiet hotels')
        excluded = (
            MemoryItem('src-ctrl-zh', 1, 'diet.note', '过\x00敏'),
            MemoryItem('src-nl-pork', 1, 'diet.note', 'no\npork'),
            MemoryItem('src-nfkc', 1, 'diet.note', 'ＡＬＬＥＲＧＹ'),
            MemoryItem('src-inf-trip', 1, 'travel.pace', 'slow', extent='current', origin='inferred', confirmed=False),
            MemoryItem('src-inf-recent', 1, 'dining.time', 'early', extent='long_term', recent=True, origin='inferred', confirmed=False),
        )
        prose = render_memory_prose((*excluded, keep), locale='en')
        self.assertIsNotNone(prose)
        raw = self._envelope([prose.message, dict(role='user', content='now')])
        self.assertTrue(consumes_sources(raw, 'now', [dict(source_id='src-keep', source_version=1)]))
        for item in excluded:
            with self.subTest(source_id=item.source_id):
                self.assertFalse(consumes_sources(raw, 'now', [dict(source_id=item.source_id, source_version=1)]))

if __name__=='__main__':unittest.main()
