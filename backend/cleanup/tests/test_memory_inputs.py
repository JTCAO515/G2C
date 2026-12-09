import json,unittest
from cj_cleanup.memory_inputs import consumes_sources,PREFIX,EDIT_PREFIX
from cj_cleanup.core import Denied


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

if __name__=='__main__':unittest.main()
