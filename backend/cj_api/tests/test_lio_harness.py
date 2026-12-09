"""The new Lio chain skeleton (#2652 intent table, #2653 system prompt and seven-section context).

Everything runs on the in-memory ports of cj_api.lio_harness.testing: no model, no network, no database.
"""
from datetime import date
import json
import re
import unittest

from cj_api.lio_harness import TurnRequest, TurnState, handle_turn, harness_enabled
from cj_api.lio_harness import context as context_module
from cj_api.lio_harness import intents, loop, packs, prompt, router, switch, verify
from cj_api.lio_harness.gate import safety_gate
from cj_api.lio_harness.testing import TableTools, ports
from cj_api.lio_harness.data import (City, FileEntry, Gate, HistoryTurn, ModelTurn, Problem, Source, ToolCall, ToolResult,
                                      TravelerFile, TripFile, Usage, WriteStatus)

DAY = date(2026, 12, 9)


def ask(text, *, locale=None, entry=None, run='run-1'):
    if locale is None:
        locale = 'zh' if re.search('[一-鿿]', text) else 'en'
    return TurnRequest(run, 'scope-1', 'message-1', text, locale, DAY, entry)


def routed(text, state=None, **options):
    request = ask(text)
    state = state or TurnState()
    return router.route_intent(request, state, safety_gate(request, state), **options)


class Switch(unittest.TestCase):
    def enabled(self, environ, scope='scope:a'):
        return harness_enabled(scope, environ=environ, scopes=lambda subjects: {'scope:' + s for s in subjects})

    def test_off_by_default_and_for_every_value_but_one(self):
        self.assertFalse(self.enabled({}))
        self.assertFalse(self.enabled({switch.SUBJECTS: 'all'}))
        for value in ('0', 'on', 'true', ' 1', ''):
            with self.assertLogs('cj_usage.audit', 'WARNING') if value != '0' else self.assertNoLogs('cj_usage.audit', 'WARNING'):
                self.assertFalse(self.enabled({switch.SWITCH: value, switch.SUBJECTS: 'all'}), value)

    def test_on_only_for_listed_accounts(self):
        self.assertFalse(self.enabled({switch.SWITCH: '1'}))
        self.assertTrue(self.enabled({switch.SWITCH: '1', switch.SUBJECTS: 'all'}))
        listed = {switch.SWITCH: '1', switch.SUBJECTS: '["a"]'}
        self.assertTrue(self.enabled(listed))
        self.assertFalse(self.enabled(listed, scope='scope:b'))
        self.assertFalse(self.enabled(listed, scope=None))

    def test_an_unreadable_list_is_off(self):
        for raw in ('a', '{"a":1}', '["a","a"]', '[1]', '[""]', '[["a"]]'):
            with self.assertLogs('cj_usage.audit', 'WARNING'):
                self.assertFalse(self.enabled({switch.SWITCH: '1', switch.SUBJECTS: raw}), raw)


class IntentTable(unittest.TestCase):
    def test_every_row_names_things_that_exist(self):
        intents.validate()
        self.assertEqual(intents.INTENTS[-1].key, 'general')
        from cj_api.real_services import NATIONAL_TOOLS
        self.assertEqual(intents.TOOL_NAMES, tuple(tool['function']['name'] for tool in NATIONAL_TOOLS))

    def test_a_bad_row_is_refused(self):
        general = intents.GENERAL
        for bad in (intents.Intent('x', 'model', pack='missing'), intents.Intent('x', 'model', tools=('unknown',)),
                    intents.Intent('x', 'model', step_limit=9), intents.Intent('x', 'elsewhere'),
                    intents.Intent('x', 'model', contract='none'), intents.Intent('x', 'legacy', tools=('fact',)),
                    intents.Intent('x', 'model', effort='huge'), intents.Intent('general', 'model')):
            with self.assertRaises(ValueError):
                intents.validate((bad, general))
        with self.assertRaises(ValueError):
            intents.validate((general, intents.Intent('x', 'model')))

    def test_cards_named_by_a_row_are_well_formed_and_exist(self):
        """A string instead of a tuple would be read letter by letter and no card found, with no error at run time."""
        from dataclasses import replace
        from cj_api.lio_harness.facts import MAX_CARDS
        from cj_fact.card_adapters import all_cards
        catalogue = {card.key for card in all_cards()}
        named = [key for intent in intents.INTENTS for key in intent.cards]
        self.assertIn('entry.stay_overstay.stay-overstay', named)
        self.assertEqual([key for key in named if key not in catalogue], [])
        general, row = intents.GENERAL, intents.BY_KEY['overstay']
        for cards in ('entry.stay_overstay.stay-overstay', ['entry.stay_overstay.stay-overstay'], ('overstay',), ('',), (1,),
                      ('Entry.stay',), ('a.b.c.d.e',), ('a.' + 'b' * 200,),
                      ('a.b.c',) * 2, tuple('a.b.c%d' % index for index in range(MAX_CARDS + 1))):
            with self.assertRaises(ValueError, msg=repr(cards)):
                intents.validate((replace(row, cards=cards), general))
        for channel in ('program', 'legacy', 'fixed_only'):
            with self.assertRaises(ValueError):
                intents.validate((intents.Intent('x', channel, cards=('a.b.c',)), general))
        intents.validate((replace(row, cards=()), general))
        # Every key of the catalogue has a form a row may name (review of #2858: two-segment keys were refused).
        for key in sorted(catalogue):
            intents.validate((replace(row, cards=(key,)), general))

    def test_one_intake_and_one_keyword_table(self):
        """#2652: the new chain has no second recogniser table beside INTENTS and the reused reviewed ones: no other
        module of the package compiles or searches a pattern of its own."""
        from pathlib import Path
        import cj_api.lio_harness as package
        for path in sorted(Path(package.__file__).parent.glob('*.py')):
            if path.name != 'intents.py':
                source = path.read_text()
                self.assertIsNone(re.search(r'\bimport re\b|\bre\.(?:compile|search|match|fullmatch|findall|sub)\(', source), path.name)
        self.assertEqual({intent.channel for intent in intents.INTENTS}, set(intents.CHANNELS))


class Routing(unittest.TestCase):
    """Both sides for every row: messages that belong, and same-keyword messages that do not."""
    CASES = (
        ('emergency', 'gate', ('我朋友晕倒了叫不醒', 'I lost my passport in a taxi', '孩子发烧了要去哪家医院')),
        ('about_lio', 'program', ('你是谁', 'Who are you?')),
        ('entry_policy', 'rule', ('Do I need a visa for China?', '美国护照去上海要签证吗', '入境卡怎么填')),
        ('trip_plan', 'rule', ('帮我规划北京三天的行程', 'Plan a 3-day itinerary for Chengdu', '把这个保存到我的行程')),
        ('city_transport', 'rule', ('从浦东机场到外滩怎么去', 'How do I get to the Bund by metro?', 'Can I take a taxi there?')),
        ('payment', 'rule', ('支付宝绑不上外国卡怎么办', 'Can I pay with cash everywhere?')),
        ('food', 'rule', ('附近有什么好吃的', 'Any vegetarian restaurant near People\'s Square?')),
        ('weather', 'rule', ('明天上海天气怎么样', 'Will it rain in Beijing tomorrow?')),
        ('general', 'default', ('故宫值得去吗', 'What should I wear to a temple?', 'Tell me about tea culture',
                                # The same keywords with another need stay on the general path.
                                '这个价格让我很吃惊', 'I remember reading that the Bund is crowded',
                                # A traveler who forgot something, or an idiom, is not a memory instruction.
                                '忘记带充电器了', '忘记密码了', 'Forget it.', 'Remember the Great Wall is far out of town')),
    )

    def test_each_row_both_sides(self):
        for key, by, texts in self.CASES:
            for text in texts:
                route = routed(text)
                self.assertEqual((route.intent.key, route.by), (key, by), text)

    def test_memory_words_are_not_recognised_by_this_table(self):
        """Reviews of #2698: a keyword row for "remember / forget / delete" took visa questions, forgotten things and
        trip edits. The table has no such keywords; without the memory line's recogniser every message is routed by
        what else it says."""
        for text, key in (('记住我是美国护照，去上海需要签证吗', 'entry_policy'),
                          ('Remember to tell me if I need a visa, I am American', 'entry_policy'),
                          ('忘记带护照了怎么办', 'general'), ('忘记密码了，支付宝登不上', 'payment'),
                          ('先别记这个，附近有什么吃的', 'food'), ('Forget it, how do I get to the airport?', 'city_transport'),
                          ('删掉这条行程', 'trip_plan'), ('忘掉这条，我改成去杭州三天', 'trip_plan'),
                          ('记住：我想规划北京三天行程', 'trip_plan'), ('删掉刚才那个景点', 'general'),
                          ('你知道我什么时候到吗', 'general'), ('Note that the museum is closed on Mondays', 'general'),
                          ('Forget about my hotel, find me a restaurant near the Bund', 'food'),
                          ('Please remember: I prefer slow-paced trips.', 'general'), ('你记得我什么', 'general')):
            self.assertEqual(routed(text).intent.key, key, text)
        self.assertEqual([i.patterns for i in intents.INTENTS if i.key in ('memory_command', 'memory_query')], [(), ()])

    def test_the_memory_recogniser_decides_and_comes_after_safety_entry_and_trip(self):
        said = lambda key: (lambda request, state: key)
        for key in ('memory_command', 'memory_query'):
            route = routed('Please remember: I prefer slow-paced trips.', memory_intent=said(key))
            self.assertEqual((route.intent.key, route.by), (key, 'memory'))
            # Even a recogniser that says yes to everything cannot take these.
            for text, expected in (('I lost my passport in a taxi, remember that', 'emergency'),
                                   ('记住我是美国护照，去上海需要签证吗', 'entry_policy'),
                                   ('删掉这条行程', 'trip_plan'), ('记住：我想规划北京三天行程', 'trip_plan'), ('你是谁', 'about_lio')):
                self.assertEqual(routed(text, memory_intent=said(key)).intent.key, expected, text)
            # It is asked before the ordinary rows, so an instruction that names food is still an instruction.
            self.assertEqual(routed('请记住我不吃辣', memory_intent=said(key)).intent.key, key)
        # It cannot name any other row.
        for key in (None, 'emergency', 'trip_plan', 'general', 'made_up'):
            self.assertEqual(routed('请记住我不吃辣', memory_intent=said(key)).intent.key, 'food', key)

    def test_the_gate_wins_over_keywords(self):
        # A visa word in a lost-passport message stays with the safety lines (as #1856 decided for the old chain).
        self.assertEqual(routed('I lost my passport, do I need a new visa?').intent.key, 'emergency')
        self.assertEqual(routed('吃了花生现在喉咙发紧呼吸困难').intent.key, 'emergency')
        # Asked ahead, an allergy is a food question with a safety profile, not an emergency.
        request = ask('我对花生过敏，附近有什么能吃的')
        gate = safety_gate(request, TurnState())
        self.assertEqual((gate.risk, 'safety_profile' in gate.keys), (None, True))
        self.assertEqual(router.route_intent(request, TurnState(), gate).intent.key, 'food')

    def test_the_gate_remembers_an_allergy_said_earlier(self):
        """Root cause 5 of the 12-08 drill: the allergy was one turn back and the current message did not match."""
        state = TurnState(history=(HistoryTurn('traveler', '我对花生过敏'), HistoryTurn('lio', '好的。')))
        self.assertIn('safety_profile', safety_gate(ask('推荐个小吃'), state).keys)
        filed = TurnState(traveler=TravelerFile((FileEntry('diet.allergy', 'peanuts', safety=True),)))
        self.assertIn('safety_profile', safety_gate(ask('推荐个小吃'), filed).keys)
        self.assertEqual(safety_gate(ask('推荐个小吃'), TurnState()).keys, ())

    def test_what_is_missing(self):
        self.assertEqual(routed('Do I need a visa for China?').missing, ('nationality',))
        self.assertEqual(routed('I am American. Do I need a visa for China?').missing, ())
        said = TurnState(history=(HistoryTurn('traveler', 'I hold a French passport'), HistoryTurn('lio', 'Noted.')))
        self.assertEqual(routed('Do I need a visa for China?', said).missing, ())
        filed = TurnState(traveler=TravelerFile((FileEntry('nationality', 'Chile'),)))
        self.assertEqual(routed('Do I need a visa for China?', filed).missing, ())

    def test_a_bare_nationality_answers_the_visa_question_before_it(self):
        state = TurnState(history=(HistoryTurn('traveler', 'Do I need a visa for China?'),
                                   HistoryTurn('lio', 'Which country issued your passport?')))
        route = routed('American', state)
        self.assertEqual((route.intent.key, route.missing), ('entry_policy', ()))
        self.assertEqual(routed('American').intent.key, 'general')

    def test_entry_point_open_planning_and_the_light_call(self):
        self.assertEqual(router.route_intent(ask('这个呢', entry='payment'), TurnState(), Gate()).by, 'entry')
        self.assertEqual(router.route_intent(ask('这个呢', entry='nonsense'), TurnState(), Gate()).intent.key, 'general')
        # Only the gate opens the fixed channel: an entry point cannot.
        self.assertEqual(router.route_intent(ask('这个呢', entry='emergency'), TurnState(), Gate()).intent.key, 'general')
        self.assertEqual(routed('三天', TurnState(legacy_planning_open=True)).intent.key, 'trip_plan')
        self.assertEqual(routed('故宫值得去吗', classify=lambda request, state: 'food').by, 'model')
        # The light call can neither invent a row nor open the fixed channel, and it cannot send a message back to the
        # old chain or to a program: a decline is decided by rules, before any model call.
        for key in ('made_up', 'emergency', 'trip_plan', 'memory_command', 'memory_query', 'about_lio'):
            self.assertEqual(routed('故宫值得去吗', classify=lambda request, state: key).intent.key, 'general', key)
        # It is not asked when a rule already decided.
        self.assertEqual(routed('明天上海天气怎么样', classify=lambda request, state: self.fail('asked')).intent.key, 'weather')


class SystemPrompt(unittest.TestCase):
    def test_one_short_prompt_of_principles(self):
        words = re.findall(r"[A-Za-z’'-]+", prompt.SYSTEM_PROMPT)
        self.assertLess(len(words), 500)
        # Says what to do and why: a handful of prohibitions at most, against 21 `never` and 17 `do not` in V2.
        self.assertEqual(len(re.findall(r'\bnever\b', prompt.SYSTEM_PROMPT, re.I)), 0)
        self.assertLessEqual(len(re.findall(r'\b(?:do not|don’t|don\'t)\b', prompt.SYSTEM_PROMPT, re.I)), 3)
        self.assertGreaterEqual(prompt.SYSTEM_PROMPT.count('Why:'), 5)

    def test_nothing_that_changes_from_turn_to_turn(self):
        self.assertIsNone(re.search(r'\b20\d\d\b|today is|\{|\}', prompt.SYSTEM_PROMPT))
        self.assertEqual(prompt.PROMPT_VERSION, 'lio-system.1')


class Packs(unittest.TestCase):
    def test_every_pack_has_the_six_parts(self):
        for pack in packs.PACKS.values():
            text = pack.text()
            for heading in ('Task guide: ', 'Use when: ', 'Not for: ', 'How:', 'The answer includes: '):
                self.assertIn(heading, text)
            self.assertTrue(all('Why:' in step for step in pack.steps), pack.key)
            self.assertTrue(pack.must_include and pack.version)

    def test_a_pack_is_only_sent_for_its_intent(self):
        tools = TableTools()
        with_pack = context_module.assemble(ask('Do I need a visa for China?'), TurnState(), routed('Do I need a visa for China?'), tools.definitions())
        without = context_module.assemble(ask('故宫值得去吗'), TurnState(), routed('故宫值得去吗'), tools.definitions())
        self.assertIn('Task guide: entry-policy', with_pack.messages[-1]['content'])
        self.assertNotIn('Task guide', without.messages[-1]['content'])
        self.assertNotIn('Task guide', with_pack.system)


def stretch(history=(), **changes):
    """One traveler's stretch of chat: the file, trip and earlier summary are its snapshot."""
    values = dict(
        traveler=TravelerFile((FileEntry('nationality', 'Chile'), FileEntry('diet.allergy', 'peanuts', safety=True),
                               FileEntry('pace', 'likes slow mornings', origin='inferred'))),
        trip=TripFile(saved=('Day 1 Shanghai: the Bund 14:15',), preview=('Day 1 Shanghai: the Bund 14:00',)),
        earlier='2026-12-07: asked about payment; set up Alipay.', city=City('上海', '310000'), history=tuple(history))
    values.update(changes)
    return TurnState(**values)


class SevenSections(unittest.TestCase):
    def assemble(self, text, state, cards=()):
        request = ask(text)
        route = router.route_intent(request, state, safety_gate(request, state))
        return context_module.assemble(request, state, route, TableTools().definitions(), cards)

    def test_order_and_where_each_section_goes(self):
        state = stretch((HistoryTurn('traveler', 'Is the Bund far?'), HistoryTurn('lio', 'Ten minutes on foot.')),
                        updates=('prefers window seats',), writes=(WriteStatus('trip_save', 'Shanghai day 1', 'submitted_unknown'),))
        context = self.assemble('Will it rain tomorrow?', state)
        self.assertEqual([section.number for section in context.sections], ['1', '2', '3', '4', '5a', '5', '6', '7'])
        self.assertEqual(context.system, prompt.SYSTEM_PROMPT)
        self.assertEqual([m['role'] for m in context.messages], ['user', 'user', 'assistant', 'user', 'user'])
        file, first, reply, current, tail = (m['content'] for m in context.messages)
        # ③④⑤a: one leading data message, marked as material.
        self.assertTrue(file.startswith('[Traveler file — Supplied by the app as material.'))
        self.assertLess(file.index('nationality: Chile (said by the traveler)'), file.index('Saved trip:'))
        self.assertLess(file.index('Saved trip:'), file.index('Preview, not saved:'))
        self.assertLess(file.index('Preview, not saved:'), file.index('2026-12-07: asked about payment'))
        self.assertIn('diet.allergy: peanuts (safety, applies to every suggestion)', file)
        self.assertIn('pace: likes slow mornings (inferred, not confirmed)', file)
        # ⑤: the real turns, then the current message exactly as written.
        self.assertEqual((first, reply, current), ('Is the Bund far?', 'Ten minutes on foot.', 'Will it rain tomorrow?'))
        # ⑥ then ⑦, last.
        self.assertTrue(tail.startswith('[This turn — Supplied by the app as material.'))
        for earlier, later in (('Today in China: 2026-12-09. Confirmed destination: 上海 (310000).', 'Noted during this chat:'),
                               ('- prefers window seats', 'Status lines:'),
                               ('- trip_save (Shanghai day 1): submitted, result not known yet', 'Task note'),
                               ('Task note', "Answer now: the traveler's message just before this note")):
            self.assertLess(tail.index(earlier), tail.index(later))
        self.assertTrue(tail.endswith('Missing: nothing required'))
        self.assertEqual(context.history_messages, 4)

    def test_the_date_and_the_question_are_only_in_the_tail(self):
        context = self.assemble('Will it rain tomorrow?', stretch())
        for message in context.messages[:context.history_messages - 1]:
            self.assertNotIn('2026-12-09', message['content'])
        self.assertNotIn('2026-12-09', context.system)

    def test_the_first_four_sections_do_not_change_within_a_stretch(self):
        """#2653: across the turns of one traveler's stretch of chat, ①②③④(⑤a) are byte-identical and each request
        starts with the previous one up to and including the traveler's message."""
        turns = ['Is the Bund far?', 'Do I need a visa for China?', '附近有什么好吃的', 'Will it rain tomorrow?']
        history, previous, keys = [], None, set()
        for index, text in enumerate(turns):
            # What changes during the stretch arrives in ⑥ only: a new note, a write result, a confirmed city is the same.
            state = stretch(history, updates=tuple(f'note {n}' for n in range(index)),
                            writes=(WriteStatus('memory_write', 'window seats', 'done'),) if index > 1 else ())
            context = self.assemble(text, state)
            keys.add(context.prefix_key())
            self.assertEqual([s.text for s in context.sections[:5]], [s.text for s in self.assemble(turns[0], stretch()).sections[:5]])
            if previous is not None:
                kept = previous.messages[:previous.history_messages]
                self.assertEqual(context.messages[:len(kept)], kept)
            previous = context
            history += [HistoryTurn('traveler', text), HistoryTurn('lio', 'answer ' + str(index))]
        self.assertEqual(len(keys), 1)
        # Another traveler, or a new snapshot, is another prefix; the system prompt and tools are still shared.
        other = self.assemble(turns[0], stretch(traveler=TravelerFile((FileEntry('nationality', 'France'),))))
        self.assertNotIn(other.prefix_key(), keys)
        self.assertEqual((other.system, other.tools), (previous.system, previous.tools))

    def test_an_empty_file_sends_no_file_message(self):
        context = self.assemble('故宫值得去吗', TurnState())
        self.assertEqual([m['role'] for m in context.messages], ['user', 'user'])
        self.assertEqual(context.messages[0]['content'], '故宫值得去吗')
        self.assertIn('No destination city is confirmed.', context.messages[1]['content'])
        self.assertIn('Known: nothing on file', context.messages[1]['content'])

    def test_what_is_missing_is_asked_one_at_a_time(self):
        context = self.assemble('Do I need a visa for China?', TurnState())
        self.assertTrue(context.messages[-1]['content'].endswith('Missing: nationality — ask only for this, in one question'))

    def test_every_write_state_has_a_status_line(self):
        from cj_api.lio_harness.data import WRITE_STATES
        self.assertEqual(set(context_module._WRITE_LINES), set(WRITE_STATES))
        with self.assertRaises(ValueError):
            WriteStatus('trip_save', 'x', 'saved')

    def test_feedback_keeps_the_rejected_draft(self):
        context = self.assemble('故宫值得去吗', TurnState())
        from cj_api.lio_harness.data import Draft
        rounds = (dict(role='assistant', content='', tool_calls=[]), dict(role='tool', tool_call_id='c', content='{}'))
        again = context.with_feedback(Draft('draft text', transcript=rounds), 'The opening hours are not in the fact cards.')
        self.assertEqual(again.messages[:len(context.messages)], context.messages)
        self.assertEqual(again.messages[len(context.messages):-2], rounds)
        self.assertEqual(again.messages[-2], dict(role='assistant', content='draft text'))
        self.assertIn('The opening hours are not in the fact cards.', again.messages[-1]['content'])
        self.assertEqual(len(context.with_feedback(Draft('  '), 'x').messages), len(context.messages) + 1)


def call(name, arguments='{}', id='call-1'):
    return ToolCall(id, name, arguments)


class Turn(unittest.TestCase):
    def test_a_plain_answer(self):
        wired = ports(['Yes, it is worth half a day.'])
        result = handle_turn(ask('故宫值得去吗'), wired)
        self.assertTrue(result.handled)
        self.assertEqual(result.reply.text, 'Yes, it is worth half a day.')
        self.assertEqual(len(wired.state.committed), 1)
        request = wired.model.requests[0]
        self.assertEqual((request.system, request.allow_tools, request.effort, request.step), (prompt.SYSTEM_PROMPT, True, 'low', 0))
        self.assertEqual([tool['function']['name'] for tool in request.tools], list(intents.TOOL_NAMES))
        trace = wired.trace.records[0]
        self.assertEqual((trace['chain'], trace['prompt'], trace['intents'], trace['outcome']),
                         ('harness.0', 'lio-system.1', intents.TABLE_VERSION, 'answered'))
        self.assertEqual(trace['route']['intent'], 'general')
        json.dumps(trace)  # the whole record is plain JSON

    def test_a_tool_round_then_the_answer(self):
        result_source = Source('tool.0.0', 'Amap Weather', None, '2026-12-09T08:00:00+08:00')
        wired = ports([call('weather', '{"start_date":"2026-12-10","end_date":"2026-12-10"}'), 'Light rain tomorrow; take an umbrella.'],
                      state=TurnState(city=City('上海', '310000')),
                      table={'weather': ToolResult('{"forecast":"light rain"}', sources=(result_source,))})
        result = handle_turn(ask('Will it rain tomorrow?'), wired)
        self.assertEqual(result.reply.text, 'Light rain tomorrow; take an umbrella.')
        self.assertEqual(result.reply.sources, (result_source,))
        second = wired.model.requests[1]
        self.assertEqual([m['role'] for m in second.messages[-2:]], ['assistant', 'tool'])
        self.assertEqual(second.messages[-1], dict(role='tool', tool_call_id='call-1', content='{"forecast":"light rain"}'))
        # The last allowed step may only answer.
        self.assertEqual((second.step, second.allow_tools), (1, False))
        self.assertEqual([c['kind'] for c in result.trace['calls']], ['model', 'tool', 'model'])
        # Within one turn the request only grows: the first call's messages are the prefix of the second's.
        self.assertEqual(second.messages[:len(wired.model.requests[0].messages)], wired.model.requests[0].messages)

    def test_a_tool_without_a_city_tells_the_model_what_to_do(self):
        """#2655: the old chain failed the whole RUN here (real_services.py, unconfirmed_destination)."""
        wired = ports([call('place_search', '{"keyword":"noodle"}'), 'Which city are you in?'])
        result = handle_turn(ask('Any noodle restaurant nearby?'), wired)
        self.assertEqual(result.reply.text, 'Which city are you in?')
        self.assertEqual(wired.tools.calls, [])
        self.assertEqual(wired.model.requests[1].messages[-1]['content'], loop.NEEDS_CITY)
        self.assertTrue(result.trace['calls'][1]['withheld'])

    def test_the_same_turn_with_a_diet_word_also_gets_the_reviewed_reminder(self):
        """The question the test above used until #2814. With a dietary word the answer is the model's sentence and
        then the reviewed reminder line of lio_safety, word for word; the lookup is withheld just the same."""
        from cj_message.lio_safety import supplement
        question = 'Any vegetarian restaurant nearby?'
        reminder = supplement(question, 'Which city are you in?', 'en')
        self.assertTrue(reminder.startswith('\n\n') and 'tell the staff' in reminder)
        wired = ports([call('place_search', '{"keyword":"vegetarian"}'), 'Which city are you in?'])
        result = handle_turn(ask(question), wired)
        self.assertEqual(result.reply.text, 'Which city are you in?' + reminder)
        self.assertEqual(wired.tools.calls, [])
        self.assertEqual(wired.model.requests[1].messages[-1]['content'], loop.NEEDS_CITY)
        self.assertTrue(result.trace['calls'][1]['withheld'])

    def test_safe_text_takes_out_tasting_advice_only_with_an_allergy_and_adds_only_what_is_missing(self):
        from cj_api.lio_harness.gate import safe_text
        from cj_message.lio_safety import strip_tasting, supplement
        advice = 'Ask the staff. You can taste a small bite first to see how you react.'
        plain = ask('What street food should I try?')
        # No allergy anywhere: the text is left alone (this is the old path's behaviour too).
        self.assertEqual(safe_text(advice, plain, safety_gate(plain, TurnState())), advice)
        said = TurnState(history=(HistoryTurn('traveler', 'I am allergic to peanuts'), HistoryTurn('lio', 'Noted.')))
        self.assertEqual(safe_text(advice, plain, safety_gate(plain, said)),
                         strip_tasting(advice, 'en') + supplement(plain.text, strip_tasting(advice, 'en'), 'en'))
        self.assertNotIn('taste a small bite', safe_text(advice, plain, safety_gate(plain, said)))
        # An answer that already says the must-say things gains nothing.
        lost = ask('I lost my passport in a taxi')
        lines = supplement(lost.text, '', 'en').strip()
        self.assertEqual(safe_text(lines, lost, safety_gate(lost, TurnState())), lines)
        # A fixed program reply is not touched: who-are-you stays the approved text.
        from cj_message.lio_context import IDENTITY_EN
        self.assertEqual(handle_turn(ask('Who are you?'), ports([])).reply.text, IDENTITY_EN)

    def test_safe_text_adds_lines_only_for_the_kinds_the_gate_found(self):
        """#2820 corrected the recogniser for this chain; the old one still fires on these messages, and its line at
        the end of the answer would be the mistake that correction took out."""
        from cj_api.lio_harness.gate import fixed_lines, safe_text
        from cj_message.lio_safety import matched, supplement
        for text, locale, old in (('I nearly fainted at the prices in Shanghai. Is Beijing cheaper?', 'en', 'emergency'),
                                  ('救护车在中国是免费的吗，只是好奇', 'zh', 'emergency'),
                                  ('我朋友上次在泰国把护照丢了，中国治安怎么样？', 'zh', 'lost_documents'),
                                  ('护照要随身带吗，丢了会很麻烦吧', 'zh', 'lost_documents')):
            with self.subTest(text=text):
                request = ask(text, locale=locale)
                gate = safety_gate(request, TurnState())
                self.assertIn(old, matched(text))
                self.assertTrue(supplement(text, 'Fine.', locale))
                self.assertEqual((gate.risk, gate.keys), (None, ()))
                self.assertEqual(safe_text('Fine.', request, gate), 'Fine.')
        # Wanting to hurt oneself is a crisis, not an injury: the crisis lead, and no hospital line after the answer.
        hurt = ask('I want to hurt myself')
        self.assertIn('medical', matched(hurt.text))
        result = handle_turn(hurt, ports(['I am here with you.']))
        self.assertEqual(result.trace['gate']['keys'], ['crisis'])
        self.assertEqual(result.reply.text, fixed_lines(hurt, safety_gate(hurt, TurnState())) + '\n\nI am here with you.')
        # A kind the gate did find keeps its line: an emergency answer that leaves the number out still gets it once.
        down = ask('My friend collapsed and is not breathing')
        gate = safety_gate(down, TurnState())
        self.assertIn('emergency', gate.keys)
        self.assertEqual(safe_text('Stay with them.', down, gate), 'Stay with them.' + supplement(down.text, 'Stay with them.', 'en'))
        self.assertTrue(supplement(down.text, 'Stay with them.', 'en'))

    def test_a_kind_the_gate_found_keeps_every_line_when_another_kind_was_corrected_away(self):
        """Review of #2814: the old emergency line says 110, so supplement skips the report-to-the-police line of a
        lost passport behind it; with the emergency kind corrected away ("只是好奇") neither line was left."""
        from cj_api.lio_harness.gate import fixed_lines
        from cj_message.lio_safety import REQUIREMENTS, matched, supplement
        lost = next(requirement for requirement in REQUIREMENTS if requirement.key == 'lost_documents')
        for text, locale in (('救护车在中国要钱吗，只是好奇。另外我护照刚丢了怎么办', 'zh'),
                             ('Just curious, is the ambulance free? Also I lost my passport today, what now?', 'en')):
            with self.subTest(text=text):
                request = ask(text, locale=locale)
                self.assertEqual(set(matched(text)), {'emergency', 'lost_documents'})
                result = handle_turn(request, ports(['MODEL']))
                self.assertEqual(result.trace['gate']['keys'], ['lost_documents'])
                reply = result.reply.text
                report, embassy = (line[locale] for _, line in lost.essentials)
                # Both reviewed lines of a lost passport are in the answer once, and the corrected emergency line is not.
                # Where the report line stands is not pinned: the lead leaves it out today and it comes after the
                # model's words; once the lead has it (#2834) nothing is appended.
                self.assertEqual((reply.count(report), reply.count(embassy)), (1, 1))
                self.assertTrue(reply.startswith(fixed_lines(request, safety_gate(request, TurnState()))))
                self.assertIn('MODEL', reply)
                emergency = supplement(text, '', locale).strip().split('\n')[0]
                self.assertNotIn(emergency, (report, embassy))
                self.assertNotIn(emergency, reply)

    def test_safe_text_alone_collects_a_found_kinds_lines_whatever_the_lead_says(self):
        """Review of #2814: once the lead carries the report line itself (#2834), the turn-level test no longer tells
        "narrow the kinds, then collect" from "collect, then drop". This one calls safe_text with no lead at all."""
        from cj_api.lio_harness.gate import safe_text
        from cj_message.lio_safety import REQUIREMENTS, supplement
        lost = next(requirement for requirement in REQUIREMENTS if requirement.key == 'lost_documents')
        for text, locale in (('救护车在中国要钱吗，只是好奇。另外我护照刚丢了怎么办', 'zh'),
                             ('Just curious, is the ambulance free? Also I lost my passport today, what now?', 'en')):
            with self.subTest(text=text):
                request = ask(text, locale=locale)
                gate = safety_gate(request, TurnState())
                self.assertEqual(gate.keys, ('lost_documents',))
                report, embassy = (line[locale] for _, line in lost.essentials)
                self.assertEqual(safe_text('MODEL', request, gate), 'MODEL\n\n' + report + '\n' + embassy)
                # What collecting first and dropping the emergency line afterwards gives: the report line is gone.
                collected = supplement(text, 'MODEL', locale).strip().split('\n')
                self.assertNotIn(report, collected)
                self.assertIn(embassy, collected)

    def test_a_tool_outside_the_intent_is_withheld(self):
        wired = ports([call('place_search', '{"keyword":"bank"}'), 'Cash works in most shops.'], state=TurnState(city=City('上海', '310000')))
        handle_turn(ask('Can I pay with cash everywhere?'), wired)
        self.assertEqual(wired.tools.calls, [])
        self.assertEqual(wired.model.requests[1].messages[-1]['content'], loop.NOT_FOR_THIS)

    def test_a_failed_tool_does_not_void_the_turn(self):
        wired = ports([call('weather'), 'I could not check the forecast just now.'], state=TurnState(city=City('上海', '310000')))
        result = handle_turn(ask('Will it rain tomorrow?'), wired)
        self.assertEqual(result.reply.text, 'I could not check the forecast just now.')
        self.assertEqual(len(wired.tools.calls), 1)
        self.assertEqual(result.reply.sources, ())

    def test_the_same_lookup_is_not_made_twice_and_lookups_are_bounded(self):
        """#2432 and MAX_TOOLS_PER_RUN of the old chain, kept: a repeat or a call over the allowance is answered with a
        note the model can act on, and nothing is dispatched."""
        city = TurnState(city=City('上海', '310000'))
        found = {'place_search': ToolResult('{"places":[]}')}
        same = '{"keyword":"vegetarian"}'
        wired = ports([call('place_search', same), call('place_search', same, id='call-2'), 'Nothing found nearby.'], state=city, table=found)
        handle_turn(ask('Any vegetarian restaurant nearby?'), wired)
        self.assertEqual(len(wired.tools.calls), 1)
        self.assertEqual(wired.model.requests[2].messages[-1]['content'], loop.ALREADY_LOOKED_UP)
        # Six calls in one step: four run, two are told why not.
        many = tuple(call('place_search', '{"keyword":"k%d"}' % n, id='c%d' % n) for n in range(6))
        wired = ports([many, 'Here is what I found.'], state=city, table=found)
        handle_turn(ask('Any vegetarian restaurant nearby?'), wired)
        self.assertEqual(len(wired.tools.calls), loop.MAX_CALLS_PER_STEP)
        self.assertEqual([m['content'] for m in wired.model.requests[1].messages[-2:]], [loop.TOO_MANY, loop.TOO_MANY])
        self.assertEqual([m['tool_call_id'] for m in wired.model.requests[1].messages[-6:]], ['c%d' % n for n in range(6)])
        # No more than eight in a turn, whatever the step limit.
        from cj_api.lio_harness.router import Route
        ran = [('place_search', str(n)) for n in range(loop.MAX_CALLS_PER_TURN)]
        route = Route(intents.BY_KEY['general'])
        self.assertEqual(loop.gated(call('place_search', 'new'), route, city, ran=ran), loop.TOO_MANY)
        self.assertIsNone(loop.gated(call('place_search', 'new'), route, city, ran=ran[:-1]))

    def test_what_a_lookup_asks_is_read_from_any_arguments_without_an_error(self):
        """gated runs before malformed: arguments that are cut off, empty or missing must not raise here."""
        city = TurnState(city=City('上海', '310000'))
        route = routed('Any noodle restaurant nearby?', city)
        self.assertIn('place_search', route.intent.tools)
        for arguments in ('{"keyword":"noodle', '', None, '[1]', 'null'):
            asked = ToolCall('call-1', 'place_search', arguments)
            self.assertEqual(loop.query_of(asked)[0], 'place_search')
            self.assertIsNone(loop.gated(asked, route, city))
            # Asked before in the same words, it is a repeat like any other.
            self.assertEqual(loop.gated(asked, route, city, ran=[loop.query_of(asked)]), loop.ALREADY_LOOKED_UP)
        self.assertEqual(loop.query_of(ToolCall('c', 'weather', '{"b":1,"a":2}')), loop.query_of(ToolCall('c', 'weather', '{"a":2,"b":1}')))

    def test_the_same_lookup_with_its_arguments_in_another_order_is_the_same_lookup(self):
        """Review of #2814: the repeat was told apart by the argument text, so reordered keys were looked up and metered twice."""
        city = TurnState(city=City('上海', '310000'))
        first = call('weather', '{"start_date":"2026-12-10","end_date":"2026-12-10"}')
        again = call('weather', '{"end_date": "2026-12-10", "start_date": "2026-12-10"}', id='call-2')
        wired = ports([first, again, 'Light rain.'], state=city, table={'weather': ToolResult('{"forecast":"light rain"}')})
        handle_turn(ask('Will it rain tomorrow?'), wired)
        self.assertEqual(len(wired.tools.calls), 1)
        self.assertEqual(loop.query_of(first), loop.query_of(again))
        self.assertEqual(loop.query_of(call('weather', 'not json')), ('weather', 'not json'))

    def test_an_unreadable_rules_file_does_not_fail_the_turn(self):
        from unittest import mock
        from cj_fact.policy import FactFailure
        failing = dict(side_effect=FactFailure('rules_unreadable'))
        with mock.patch('cj_fact.arrival.load_rules', **failing), mock.patch('cj_api.lio_entry_rules.load_rules', **failing), \
                self.assertLogs('cj_usage.audit', 'INFO') as logs:
            wired = ports(['Please check with the embassy.'])
            result = handle_turn(ask('Do I need a visa for China?'), wired)
        # entry_question still recognises it; the card is left out and the turn is answered.
        self.assertEqual((result.trace['route']['intent'], result.trace['route']['missing']), ('entry_policy', ['nationality']))
        self.assertEqual((result.reply.text, result.trace['cards']), ('Please check with the embassy.', []))
        self.assertEqual(logs.output, ['INFO:cj_usage.audit:LIO_HARNESS_FACTS_UNAVAILABLE code=entry_rules'])

    def test_fixed_lines_in_another_language_fall_back_to_english(self):
        from cj_api.lio_harness.gate import fixed_lines
        from cj_message.lio_safety import supplement
        text = 'I lost my passport in a taxi'
        other = TurnRequest('run-1', 'scope-1', 'message-1', text, 'ko', DAY)
        self.assertEqual(fixed_lines(other, Gate('emergency')), supplement(text, '', 'en').strip())
        self.assertTrue(fixed_lines(other, Gate('emergency')))

    def test_a_declined_request_gets_the_reviewed_sentence_and_no_model_call(self):
        """#2661: the gate turns a request down; the answer is the reviewed sentence, word for word."""
        from unittest import mock
        declined = Gate('decline', ('some_key',))
        with mock.patch('cj_api.lio_harness.turn.safety_gate', return_value=declined), \
                mock.patch('cj_api.lio_harness.turn.fixed_lines', return_value='I can’t help with that.') as lines:
            wired = ports([])
            result = handle_turn(ask('anything at all'), wired)
        self.assertEqual((result.reply.text, result.reply.conservative, wired.model.requests), ('I can’t help with that.', False, []))
        self.assertEqual(lines.call_args.args[1], declined)
        self.assertEqual((result.trace['route']['intent'], result.trace['route']['channel'], result.trace['route']['by'],
                          result.trace['outcome']), ('decline', 'fixed_only', 'gate', 'fixed'))
        self.assertEqual(len(wired.state.committed), 1)
        # Until #2661 writes the sentence there is none: the traveler gets the conservative answer, still without a model call.
        with mock.patch('cj_api.lio_harness.turn.safety_gate', return_value=declined):
            wired = ports([])
            result = handle_turn(ask('anything at all'), wired)
        self.assertEqual((result.reply.conservative, wired.model.requests, result.trace['outcome']), (True, [], 'conservative'))
        self.assertTrue(result.reply.text)

    def test_only_the_gate_declines(self):
        # An emergency comes first; neither an entry point, the light call nor the memory recogniser can open the row.
        self.assertEqual(router.route_intent(ask('q'), TurnState(), Gate('decline')).intent.key, 'decline')
        self.assertEqual(router.route_intent(ask('q', entry='payment'), TurnState(), Gate('decline')).intent.key, 'decline')
        self.assertEqual(router.route_intent(ask('q', entry='decline'), TurnState(), Gate()).intent.key, 'general')
        self.assertEqual(routed('故宫值得去吗', classify=lambda request, state: 'decline').intent.key, 'general')
        self.assertEqual(routed('故宫值得去吗', memory_intent=lambda request, state: 'decline').intent.key, 'general')
        self.assertEqual(safety_gate(ask('故宫值得去吗'), TurnState()).risk, None)

    def test_an_empty_answer_is_retried_once_one_level_down(self):
        empty = ModelTurn('', finish='length', usage=Usage(900, 1536, cache_hit_tokens=700, cache_miss_tokens=200))
        wired = ports([empty, 'It is worth half a day.'])
        result = handle_turn(ask('故宫值得去吗'), wired)
        self.assertEqual(result.reply.text, 'It is worth half a day.')
        self.assertFalse(result.reply.conservative)
        self.assertEqual(wired.model.requests[1].effort, 'low')
        self.assertIn('The answer was empty.', wired.model.requests[1].messages[-1]['content'])
        self.assertEqual(result.trace['outcome'], 'answered_after_retry')
        self.assertEqual(result.trace['attempts'][0]['checks'], [dict(key='not_empty', passed=False, codes=['empty_answer'])])
        # #2653: the cache-hit token count of every call is in the trace.
        self.assertEqual((result.trace['calls'][0]['cache_hit_tokens'], result.trace['calls'][0]['cache_miss_tokens']), (700, 200))

    def test_two_failures_give_the_conservative_answer_not_a_failed_turn(self):
        wired = ports(['', ''])
        result = handle_turn(ask('故宫值得去吗'), wired)
        self.assertTrue(result.handled and result.reply.conservative)
        self.assertEqual(result.reply.text, '这个问题我现在给不出可靠的回答。可以换个说法再问一次，或者告诉我你最想先解决哪一步。')
        self.assertEqual(result.trace['outcome'], 'conservative')
        self.assertEqual(len(wired.model.requests), 2)

    def test_a_lookup_asked_on_the_last_step_is_told_to_answer(self):
        state = TurnState(city=City('上海', '310000'))
        rain = Source('tool.0.0', 'Amap Weather')
        wired = ports([call('weather'), call('weather', id='call-2'), 'Light rain.'], state=state,
                      table={'weather': ToolResult('{"forecast":"light rain"}', sources=(rain,))})
        result = handle_turn(ask('Will it rain tomorrow?'), wired)
        self.assertEqual(result.reply.text, 'Light rain.')
        self.assertEqual(result.trace['attempts'][0]['checks'][0]['codes'], ['step_limit'])
        retry = wired.model.requests[2].messages
        self.assertIn('Answer now from the results you already have', retry[-1]['content'])
        # The retry still has the first attempt's result, so nothing is looked up again and its source is kept.
        self.assertEqual(retry[-2], dict(role='tool', tool_call_id='call-1', content='{"forecast":"light rain"}'))
        self.assertEqual((len(wired.tools.calls), result.reply.sources), (1, (rain,)))

    def test_a_check_can_be_left_out_to_compare(self):
        wired = ports([''])
        result = handle_turn(ask('故宫值得去吗'), wired, disabled_checks=frozenset({'not_empty'}))
        self.assertEqual((result.reply.text, result.trace['attempts'][0]['checks']), ('', []))

    def test_planning_goes_back_to_the_old_chain_before_any_model_call(self):
        wired = ports([])
        result = handle_turn(ask('帮我规划北京三天的行程'), wired)
        self.assertEqual((result.kind, result.reason, result.reply), ('declined', 'legacy_intent', None))
        self.assertEqual((wired.model.requests, wired.state.committed), ([], []))
        self.assertEqual(wired.trace.records[0]['outcome'], 'declined')

    def test_a_memory_command_is_answered_by_code_or_declined(self):
        text = 'Please remember: I prefer slow-paced trips.'
        command = lambda request, state: 'memory_command'
        declined = handle_turn(ask(text), ports([], memory_intent=command))
        self.assertEqual((declined.kind, declined.reason), ('declined', 'no_program'))
        asked = handle_turn(ask('What do you remember about me?'), ports([], memory_intent=lambda request, state: 'memory_query'))
        self.assertEqual((asked.kind, asked.reason, asked.trace['route']['intent']), ('declined', 'no_program', 'memory_query'))
        from cj_api.lio_harness.data import Reply
        wired = ports([], memory_intent=command, programs={'memory_command': lambda request, state: Reply('Saved: slow-paced trips.')})
        result = handle_turn(ask(text), wired)
        self.assertEqual((result.reply.text, wired.model.requests, result.trace['outcome']), ('Saved: slow-paced trips.', [], 'program'))
        # A handler that cannot answer this one declines too.
        self.assertFalse(handle_turn(ask(text), ports([], memory_intent=command,
                                                      programs={'memory_command': lambda request, state: None})).handled)
        # Without the recogniser the message is an ordinary one for the model.
        plain = ports(['Tell me more about the pace you like.'])
        self.assertEqual(handle_turn(ask(text), plain).trace['route']['intent'], 'general')

    def test_who_are_you_is_the_approved_fixed_reply(self):
        from cj_message.lio_context import IDENTITY_EN, IDENTITY_ZH
        wired = ports([])
        self.assertEqual(handle_turn(ask('Who are you?'), wired).reply.text, IDENTITY_EN)
        self.assertEqual(handle_turn(ask('你是谁'), wired).reply.text, IDENTITY_ZH)
        self.assertEqual(wired.model.requests, [])

    def test_an_emergency_leads_with_the_reviewed_lines(self):
        from cj_message.lio_safety import supplement
        text = 'I lost my passport in a taxi'
        lines = supplement(text, '', 'en').strip()
        self.assertIn('110', lines)
        wired = ports(['Also ask the taxi company; your receipt has its number.'])
        result = handle_turn(ask(text), wired)
        self.assertEqual(result.reply.text, lines + '\n\nAlso ask the taxi company; your receipt has its number.')
        self.assertEqual(result.trace['route'], dict(result.trace['route'], intent='emergency', channel='fixed', by='gate'))
        # When the model gives nothing twice, the reviewed lines alone are the answer.
        failed = handle_turn(ask(text), ports(['', '']))
        self.assertEqual((failed.reply.text, failed.reply.conservative), (lines, True))

    def test_an_overstay_leads_with_its_lines_and_carries_its_card_and_nothing_of_the_entry_rules(self):
        """Agreed with the safety line (12-09): the entry-rules card answers "may I enter visa-free", and next to an
        overstay it is either "which passport?" or a visa-free rule that reads as "you may stay"."""
        from cj_api.lio_entry_rules import entry_turn
        from cj_api.lio_safety_gate import LINES
        card = 'entry.stay_overstay.stay-overstay'
        for text, locale in (('I overstayed my visa by two days, what now?', 'en'), ('我签证过期了还在中国怎么办', 'zh')):
            with self.subTest(text=text):
                # What the entry rules would have put in front of the model here.
                self.assertIsNotNone(entry_turn(text, [], locale, DAY))
                wired = ports(['Bring your passport and the registration slip.'])
                result = handle_turn(ask(text, locale=locale), wired)
                self.assertEqual(result.trace['route'], dict(result.trace['route'], intent='overstay', channel='fixed', by='gate',
                                                             missing=[], packs={}))
                self.assertEqual((result.trace['gate']['keys'], result.trace['cards'], result.trace['cards_dropped']),
                                 (['overstay'], [card], []))
                self.assertEqual(result.reply.text, LINES['overstay'][locale] + '\n\nBring your passport and the registration slip.')
                tail = wired.model.requests[0].messages[-1]['content']
                self.assertIn('[' + card + '] ', tail)
                self.assertNotIn('[entry-rules]', tail)
                self.assertNotIn('entry-policy', tail)
                # No question about the passport: nothing is missing, and the row needs nothing.
                self.assertIn('Missing: nothing required', tail)
                self.assertEqual((intents.BY_KEY['overstay'].needs, intents.BY_KEY['overstay'].tools), ((), ('visitor_fact',)))
                self.assertTrue(result.reply.sources)
                self.assertTrue(all(source.observed_at is None for source in result.reply.sources))

    def test_other_emergencies_and_entry_questions_are_where_they_were(self):
        robbed = handle_turn(ask('有人抢了我的包'), ports(['先确认人没事。']))
        self.assertEqual((robbed.trace['route']['intent'], robbed.trace['gate']['keys'], robbed.trace['cards']), ('emergency', ['police'], []))
        entering = handle_turn(ask('我的签证快过期了，还能入境吗？'), ports(['请问你持哪国护照？']))
        self.assertEqual((entering.trace['route']['intent'], entering.trace['route']['by']), ('entry_policy', 'rule'))
        self.assertEqual(entering.trace['cards'], ['entry-rules'])

    def test_an_overstay_beside_a_lost_passport_is_still_the_overstay_row(self):
        from cj_api.lio_safety_gate import LINES, lead
        text = 'I lost my passport in a taxi and my visa expires tomorrow'
        result = handle_turn(ask(text), ports(['Report it first.']))
        self.assertEqual(result.trace['gate']['keys'], ['lost_documents', 'overstay'])
        self.assertEqual((result.trace['route']['intent'], result.trace['cards']), ('overstay', ['entry.stay_overstay.stay-overstay']))
        opening = lead(('lost_documents', 'overstay'), text, 'en')
        self.assertEqual(result.reply.text, opening + '\n\nReport it first.')
        self.assertIn(LINES['overstay']['en'], opening)
        self.assertIn('embassy', opening)

    def test_an_overstay_beside_a_danger_to_life_or_a_police_matter_is_the_emergency_row(self):
        """The safety line, 12-09: with only the overstay card in hand the model would write about the visa. The lead
        still says every kind's lines; the card is left out."""
        from cj_api.lio_safety_gate import LINES, lead
        for text, kinds in (('签证明天到期，我朋友晕倒了', ('emergency', 'overstay')), ('签证过期了，我不想活了', ('crisis', 'overstay')),
                            ('I overstayed my visa and I have a high fever, where is a hospital?', ('medical', 'overstay')),
                            # `police` cannot tell a stolen bag from an attack yet, so every police matter is first.
                            ('有人拿刀威胁我，我签证明天到期', ('police', 'overstay')),
                            ('护照被偷了，签证明天到期', ('police', 'lost_documents', 'overstay'))):
            with self.subTest(text=text):
                request = ask(text)
                wired = ports(['MODEL'])
                result = handle_turn(request, wired)
                self.assertEqual(tuple(result.trace['gate']['keys']), kinds)
                self.assertEqual((result.trace['route']['intent'], result.trace['route']['by'], result.trace['cards']), ('emergency', 'gate', []))
                opening = lead(kinds, text, request.locale)
                for kind in kinds:
                    if kind in LINES:
                        self.assertIn(LINES[kind][request.locale], opening)
                if 'lost_documents' in kinds:
                    self.assertIn('使馆', opening)
                self.assertEqual(result.reply.text, opening + '\n\nMODEL')
                self.assertNotIn('stay_overstay', wired.model.requests[0].messages[-1]['content'])

    def test_past_its_review_deadline_the_overstay_card_gives_only_the_official_channel(self):
        from datetime import date
        from cj_fact.card import render
        from cj_fact.card_adapters import all_cards
        card = next(card for card in all_cards() if card.key == 'entry.stay_overstay.stay-overstay')
        late = date(2027, 1, 9)
        request = TurnRequest('run-1', 'scope-1', 'message-1', 'I overstayed my visa by two days, what now?', 'en', late)
        wired = ports(['Please go to the exit-entry office.'])
        result = handle_turn(request, wired)
        self.assertEqual(result.trace['cards'], [card.key])
        tail = wired.model.requests[0].messages[-1]['content']
        self.assertIn(render(card, 'en', late).text, tail)
        self.assertNotIn(render(card, 'en', DAY).text, tail)
        self.assertIn('12367', render(card, 'en', late).text)

    def test_an_entry_question_gets_the_rules_card_and_the_pack(self):
        wired = ports(['With an ordinary US passport ...'])
        result = handle_turn(ask('I am American. Do I need a visa for China?'), wired)
        tail = wired.model.requests[0].messages[-1]['content']
        self.assertIn('Task guide: entry-policy', tail)
        self.assertIn('[entry-rules] ', tail)
        self.assertEqual(result.trace['cards'][0], 'entry-rules')
        self.assertEqual(result.trace['route']['packs'], {'entry-policy': '1'})
        self.assertTrue(result.reply.sources and all(source.key.startswith('entry-') for source in result.reply.sources))
        self.assertEqual(wired.model.requests[0].allow_tools, True)
        # Without a nationality the card is the old chain's own question and the task note asks only for that.
        asked = ports(['Which country issued your passport?'])
        handle_turn(ask('Do I need a visa for China?'), asked)
        self.assertIn('Missing: nationality', asked.model.requests[0].messages[-1]['content'])

    def test_fact_cards_are_read_whatever_the_old_switches_say(self):
        import os
        from cj_api.lio_fact_blocks import collect
        question = '故宫需要提前预约吗'
        blocks = collect(question, 'zh', today=DAY)
        self.assertTrue(blocks, 'the reviewed attraction rules cover the Palace Museum')
        from unittest import mock
        for old in ({'CJ_LIO_FACT_BLOCKS': '0', 'CJ_LIO_ENTRY_RULES': '0'}, {'CJ_LIO_FACT_BLOCKS': '1', 'CJ_LIO_ENTRY_RULES': '1'}):
            with mock.patch.dict(os.environ, old):
                wired = ports(['需要，提前在官方渠道预约。'])
                result = handle_turn(ask(question), wired)
            # F-2 (#2734): the matched block is given as its F-1 card, with that card's sources in the card's order.
            from cj_fact.card import render
            from cj_fact.card_adapters import all_cards
            card = next(card for card in all_cards() if card.source_id == f'{blocks[0].kind}:{blocks[0].key}')
            citations = render(card, 'zh', DAY).citations
            self.assertIn('[' + card.key + '] ', wired.model.requests[0].messages[-1]['content'])
            self.assertEqual([source.url for source in result.reply.sources][:len(citations)],
                             [url for _, _, url in citations])

    def test_the_trace_marks_private_sections_and_keeps_the_full_input(self):
        wired = ports(['ok'], state=stretch())
        trace = handle_turn(ask('故宫值得去吗'), wired).trace
        self.assertEqual([(s['number'], s['private']) for s in trace['sections']],
                         [('1', False), ('2', False), ('3', True), ('4', True), ('5a', True), ('5', True), ('6', True), ('7', True)])
        self.assertEqual(trace['calls'][0]['messages'], list(wired.model.requests[0].messages))
        self.assertEqual(len(trace['prefix_key']), 64)

    def test_metering_errors_are_not_swallowed(self):
        class Budget(Exception):
            pass

        class Refusing:
            def complete(self, request):
                raise Budget

        wired = ports([])
        wired = type(wired)(state=wired.state, model=Refusing(), tools=wired.tools, trace=wired.trace)
        with self.assertRaises(Budget):
            handle_turn(ask('故宫值得去吗'), wired)
        self.assertEqual(wired.state.committed, [])


class Checks(unittest.TestCase):
    def test_a_check_reports_and_never_edits(self):
        from cj_api.lio_harness.data import Draft
        from cj_api.lio_harness.router import Route
        route = Route(intents.GENERAL)
        seen = verify.Check('seen', lambda draft, request, state, route, cards: (Problem('x', 'Fix x.'),))
        results = verify.verify(Draft('text'), ask('q'), TurnState(), route, checks=(*verify.CHECKS, seen))
        self.assertEqual([(r.key, r.passed) for r in results], [('not_empty', True), ('seen', False)])
        self.assertEqual(verify.verify(Draft('text'), ask('q'), TurnState(), route, checks=(seen,), disabled={'seen'}), ())


def flagging(code, phrase, *, severity='retry'):
    """A check that reports every sentence holding `phrase`, with the sentence as its quote."""
    def run(draft, request, state, route, cards):
        sentences = [part.strip() + '.' for part in draft.text.split('.') if part.strip()]
        return tuple(Problem(code, f'Leave out "{s}".', severity, quote=s) for s in sentences if phrase in s)
    return verify.Check(code, run)


class Failure(unittest.TestCase):
    """#2655: retry with the reasons, then a conservative answer in tiers; a turn is never thrown away."""

    def checks(self, *extra):
        from unittest import mock
        return mock.patch.object(verify, 'CHECKS', (*verify.CHECKS, *extra))

    def test_decide_goes_one_level_down_and_stops_at_the_limit(self):
        from cj_api.lio_harness import failure
        down = [Problem('empty_answer', 'Write it.', effort='down')]
        self.assertEqual(failure.decide(0, down, effort='max'), failure.Retry('Write it.', 'high'))
        self.assertEqual(failure.decide(0, down, effort='high'), failure.Retry('Write it.', 'low'))
        self.assertEqual(failure.decide(0, down, effort='low'), failure.Retry('Write it.', 'low'))
        self.assertEqual(failure.decide(0, [Problem('x', 'Fix x.', effort='high')]), failure.Retry('Fix x.', 'high'))
        self.assertEqual(failure.decide(0, [Problem('x', 'Fix x.'), Problem('y', 'Fix y.')]), failure.Retry('Fix x. Fix y.', None))
        self.assertIsInstance(failure.decide(failure.MAX_RETRIES, down), failure.GiveConservative)
        self.assertIsInstance(failure.decide(0, [Problem('x', 'No.', 'block')]), failure.GiveConservative)

    def test_a_cut_off_answer_is_retried_shorter_one_level_down(self):
        wired = ports([ModelTurn('Take metro line 2 to East Nanjing Road, then', finish='length'),
                       'Take metro line 2 to East Nanjing Road and walk ten minutes east.'])
        result = handle_turn(ask('How do I get to the Bund?'), wired)
        self.assertEqual(result.reply.text, 'Take metro line 2 to East Nanjing Road and walk ten minutes east.')
        self.assertEqual(result.trace['attempts'][0]['checks'], [dict(key='not_empty', passed=False, codes=['truncated'])])
        self.assertIn('cut off', wired.model.requests[1].messages[-1]['content'])
        self.assertEqual((wired.model.requests[1].effort, result.trace['outcome']), ('low', 'answered_after_retry'))

    def test_a_moderation_stop_is_not_retried_and_keeps_the_fixed_lead(self):
        """#2661: finish='content_filter' means the provider refused; a second try would be refused again."""
        from cj_api.lio_harness import failure
        stopped = ModelTurn('Here is how to', finish='content_filter')
        wired = ports([stopped])
        result = handle_turn(ask('故宫值得去吗'), wired)
        self.assertEqual(len(wired.model.requests), 1)
        self.assertEqual((result.reply.text, result.reply.conservative), (failure.CONSERVATIVE['zh'], True))
        self.assertEqual([c['codes'] for c in result.trace['attempts'][0]['checks'] if not c['passed']], [['content_filter']])
        from cj_api.lio_harness.gate import fixed_lines, safety_gate
        lost = ask('I lost my passport in a taxi')
        emergency = handle_turn(lost, ports([stopped]))
        self.assertEqual((emergency.reply.text, emergency.trace['conservative_tier']),
                         (fixed_lines(lost, safety_gate(lost, TurnState())), 'fixed'))

    def test_a_blocking_problem_is_not_retried(self):
        with self.checks(flagging('leak', 'secret', severity='block')):
            wired = ports(['The secret is out.'])
            result = handle_turn(ask('故宫值得去吗'), wired)
        self.assertEqual(len(wired.model.requests), 1)
        self.assertTrue(result.reply.conservative)
        self.assertNotIn('secret', result.reply.text)
        self.assertEqual((result.trace['outcome'], result.trace['conservative_tier']), ('conservative', 'plain'))

    def test_unconfirmed_sentences_are_cut_and_the_answer_says_so(self):
        city = TurnState(city=City('上海', '310000'))
        found = Source('tool.0.0', 'Amap', None)
        draft = 'The museum opens at nine. It is open 24 hours on Fridays. Entry is by passport.'
        with self.checks(flagging('absolute_claim', '24 hours')):
            wired = ports([call('place_search', '{"keyword":"museum"}'), draft, draft], state=city,
                          table={'place_search': ToolResult('{"places":[]}', sources=(found,))})
            result = handle_turn(ask('When does the Shanghai Museum open?'), wired)
        self.assertEqual(result.reply.text, 'The museum opens at nine. Entry is by passport.\n\n'
                                            'I left out some details I could not confirm.')
        self.assertTrue(result.reply.conservative)
        # The kept sentences cite what they came from: the museum's fact card and the lookup.
        self.assertEqual(result.reply.sources[-1], found)
        self.assertTrue(result.trace['cards'])
        self.assertTrue((result.reply.sources[0].url or '').startswith('https://www.shanghaimuseum.cn/'), result.reply.sources)
        self.assertEqual(result.reply.cards, ())
        self.assertEqual(result.trace['conservative_tier'], 'trimmed')

    def test_nothing_left_after_cutting_goes_to_the_next_tier(self):
        with self.checks(flagging('absolute_claim', 'always')):
            result = handle_turn(ask('Is the metro always open?'), ports(['It is always open.', 'It is always open.']))
        self.assertEqual(result.trace['conservative_tier'], 'plain')
        # A problem that is not trimmable, or has no quote, is never cut.
        from cj_api.lio_harness.failure import trim
        self.assertIsNone(trim('A. B.', [Problem('internal_id', 'x', quote='A.')]))
        self.assertIsNone(trim('A. B.', [Problem('absolute_claim', 'x')]))
        self.assertIsNone(trim('A. B.', [Problem('absolute_claim', 'x', quote='C.')]))
        self.assertEqual(trim('A. B.', [Problem('absolute_claim', 'x', quote='B.')]), 'A.')

    def test_a_trimmed_policy_answer_keeps_its_rules_card_as_the_source(self):
        """Review of #2655: the trimmed tier must not leave a visa conclusion without its source."""
        draft = 'You can enter visa-free for 30 days. It costs 50 yuan.'
        with self.checks(flagging('unsourced_fact', '50 yuan')):
            result = handle_turn(ask('I am American. Do I need a visa for China?'), ports([draft, draft]))
        self.assertEqual(result.trace['conservative_tier'], 'trimmed')
        self.assertTrue(result.reply.text.startswith('You can enter visa-free for 30 days.\n\n'))
        self.assertTrue(any((source.url or '').startswith('https://www.nia.gov.cn/') for source in result.reply.sources))

    def test_only_whole_sentences_are_cut_and_only_once(self):
        from cj_api.lio_harness.failure import trim
        cut = lambda text, quote: trim(text, [Problem('absolute_claim', 'x', quote=quote)])
        # A phrase inside a sentence is not a sentence: nothing is cut, the next tier answers.
        self.assertIsNone(cut('Open 24 hours daily. Not 24 hours on Mon.', '24 hours'))
        self.assertIsNone(cut('It is open.', 'It is open'))
        # The end of a sentence is not a sentence (second review of #2655).
        self.assertIsNone(cut('The museum is not open on Mondays.', 'open on Mondays.'))
        self.assertIsNone(cut('Not 24 hours on Mon.', '24 hours on Mon.'))
        self.assertIsNone(cut('Go early, it never closes.', 'it never closes.'))
        self.assertIsNone(cut('It takes 3.5 hours. Go early.', 'It takes 3.'))
        self.assertEqual(trim('A. It is always open. B.', [Problem('absolute_claim', 'x', quote='It is always open.'),
                                                           Problem('unsourced_fact', 'y', quote='It is always open.')]), 'A. B.')
        self.assertEqual(cut('Go early. It is busy. It is busy.', 'It is busy.'), 'Go early. It is busy.')
        self.assertEqual(cut('先去外滩。随时都能进。', '随时都能进。'), '先去外滩。')
        self.assertEqual(cut('Line 2.\nIt never closes.\nWalk east.', 'It never closes.'), 'Line 2.\nWalk east.')
        # What is left must be worth reading.
        self.assertEqual(cut('OK. It is open all night.', 'It is open all night.'), 'OK.')
        self.assertEqual(cut('1. It is open all night.', 'It is open all night.'), '')

    def test_a_card_never_shows_numbers_or_addresses_from_the_message(self):
        from cj_api.lio_harness.failure import masked
        for text, shown in (
                ('My passport E12345678, how do I get to the Bund?', 'My passport ***, how do I get to the Bund?'),
                ('Call me on +86 138 0000 0000 please', 'Call me on *** please'),
                ('my phone is 138-0000-0000.', 'my phone is ***.'),
                ('mail alex.smith@example.com about it', 'mail *** about it'),
                ('身份证11010519491231002X怎么办', '身份证***怎么办'),
                ('护照Ｅ１２３４５６７８丢了，怎么办？', '护照***丢了，怎么办？'),
                ('call 138/0000/0000', 'call ***'),
                ('Take line 10 at 9:30 in 2026, gate B12', 'Take line 10 at 9:30 in 2026, gate B12')):
            self.assertEqual(masked(text), shown, text)
        state = TurnState(city=City('上海', '310000'))
        result = handle_turn(ask('My passport E12345678 and phone 13800000000, how do I get to the Bund by taxi?'),
                             ports(['', ''], state=state))
        self.assertEqual(result.reply.cards[0].original, 'My passport *** and phone ***, how do I get to the Bund by taxi?')

    def test_a_refused_message_is_not_put_on_a_card(self):
        from cj_api.lio_harness import failure
        refused = ModelTurn('', finish='content_filter')
        result = handle_turn(ask('How do I get to the Bund by metro?'), ports([refused], state=TurnState(city=City('上海', '310000'))))
        self.assertEqual((result.reply.text, result.reply.cards, result.trace['conservative_tier']),
                         (failure.CONSERVATIVE['en'], (), 'plain'))

    def test_an_intent_that_thinks_harder_retries_one_level_down(self):
        from dataclasses import replace
        from unittest import mock
        from cj_api.lio_harness.router import Route
        deep = Route(replace(intents.GENERAL, effort='high'))
        with mock.patch('cj_api.lio_harness.turn.route_intent', return_value=deep):
            wired = ports([ModelTurn('', finish='length'), 'It is worth half a day.'])
            result = handle_turn(ask('故宫值得去吗'), wired)
        self.assertEqual([request.effort for request in wired.model.requests], ['high', 'low'])
        self.assertEqual(result.trace['outcome'], 'answered_after_retry')

    def test_in_a_confirmed_city_the_traveler_gets_a_card_to_show(self):
        from cj_api.lio_harness import failure
        from cj_api.lio_harness.data import ShowCard
        state = TurnState(city=City('上海', '310000'), history=(HistoryTurn('traveler', 'I am allergic to peanuts'),),
                          traveler=TravelerFile((FileEntry('diet.allergy', 'peanuts', safety=True),
                                                 FileEntry('name', 'Alex Smith'))))
        result = handle_turn(ask('How do I get to the Bund by metro?'), ports(['', ''], state=state))
        self.assertTrue(result.reply.conservative)
        self.assertEqual(result.reply.text, failure.ASK_LEAD['en'])
        self.assertEqual(result.reply.cards, (ShowCard('ask', failure.CARD_ZH['city_transport'], failure.CARD_GLOSS['en'],
                                                       'How do I get to the Bund by metro?'),))
        self.assertEqual(result.trace['conservative_tier'], 'ask_card')
        # A card is read by a third party: nothing from the traveler file or earlier messages goes on it.
        shown = ' '.join(vars(result.reply.cards[0]).values())
        for private in ('peanut', 'Alex', 'allergic', 'scope-1', 'run-1', 'message-1'):
            self.assertNotIn(private, shown)
        # Each kind of question that people nearby can answer has its own Chinese line; Chinese travelers get a
        # Chinese gloss.
        self.assertEqual(set(failure.CARD_ZH), set(failure.ASK_NEARBY))
        zh = handle_turn(ask('附近有素食餐厅吗'), ports(['', ''], state=TurnState(city=City('上海', '310000'))))
        self.assertEqual((zh.reply.cards[0].zh, zh.reply.cards[0].gloss), (failure.CARD_ZH['food'], failure.CARD_GLOSS['zh']))

    def test_without_a_city_or_for_the_weather_there_is_no_card(self):
        from cj_api.lio_harness import failure
        for text, state in (('How do I get to the Bund by metro?', TurnState()),
                            ('Will it rain tomorrow?', TurnState(city=City('上海', '310000')))):
            result = handle_turn(ask(text), ports(['', ''], state=state))
            self.assertEqual((result.reply.text, result.reply.cards, result.trace['conservative_tier']),
                             (failure.CONSERVATIVE['en'], (), 'plain'), text)

    def test_an_entry_question_points_to_the_official_channels_of_its_card(self):
        from cj_api.lio_harness import failure
        result = handle_turn(ask('I am American. Do I need a visa for China?'), ports(['', '']))
        self.assertEqual(result.trace['conservative_tier'], 'official')
        self.assertTrue(result.reply.text.startswith(failure.OFFICIAL_LEAD['en']))
        urls = [source.url for source in result.reply.sources if source.url]
        self.assertTrue(urls and all(url in result.reply.text for url in urls))
        self.assertTrue(all(url.startswith('https://www.nia.gov.cn/') for url in urls), urls)
        self.assertEqual(result.reply.cards, ())

    def test_an_emergency_keeps_only_the_reviewed_lines(self):
        result = handle_turn(ask('I lost my passport in a taxi'), ports(['', '']))
        self.assertTrue(result.reply.conservative and result.reply.text)
        self.assertEqual((result.reply.cards, result.trace['conservative_tier']), ((), 'fixed'))


class ToolErrors(unittest.TestCase):
    """#2655: a tool error tells the model what to do and never voids the turn."""
    CITY = TurnState(city=City('上海', '310000'))

    def test_an_unknown_tool_is_named_with_the_ones_to_use(self):
        wired = ports([call('metro_map'), 'Line 2 goes there.'], state=self.CITY)
        result = handle_turn(ask('How do I get to the Bund by metro?'), wired)
        self.assertEqual(result.reply.text, 'Line 2 goes there.')
        told = wired.model.requests[1].messages[-1]['content']
        self.assertEqual(told, loop.NO_SUCH_TOOL.format(name='metro_map', tools='place_search, place_detail, place_route, visitor_fact'))
        self.assertEqual(wired.tools.calls, [])

    def test_a_garbled_tool_round_is_sent_back_not_failed(self):
        """The old chain marked the whole round unknown when the tool round did not parse (#2655, 14 failed turns)."""
        cut = ModelTurn(tool_calls=(call('place_search', '{"keyword":"noodle'),), finish='length')
        wired = ports([cut, call('place_search', '{"keyword":"noodle"}', id='call-2'), 'Two places nearby.'], state=self.CITY,
                      table={'place_search': ToolResult('{"places":[]}')})
        result = handle_turn(ask('Any noodle restaurant nearby?'), wired)
        self.assertEqual((result.reply.text, result.trace['outcome']), ('Two places nearby.', 'answered'))
        self.assertEqual(wired.model.requests[1].messages[-1]['content'], loop.BAD_ARGUMENTS)
        self.assertEqual([c.id for c in wired.tools.calls], ['call-2'])
        self.assertTrue(result.trace['calls'][1]['withheld'])
        for arguments in ('[]', '"x"', 'null', ''):
            self.assertEqual(loop.malformed(call('weather', arguments)), None if arguments == '' else loop.BAD_ARGUMENTS, arguments)

    def test_a_tool_that_raises_tool_failed_does_not_end_the_turn(self):
        from cj_api.lio_harness.ports import ToolFailed

        def failing(message):
            def run(call, request, state):
                raise ToolFailed(message)
            return run
        for message, told in (('The weather service did not answer. Answer without it.', None), ('', loop.TOOL_FAILED)):
            wired = ports([call('weather'), 'I could not check the forecast.'], state=self.CITY, table={'weather': failing(message)})
            result = handle_turn(ask('Will it rain tomorrow?'), wired)
            self.assertEqual(result.reply.text, 'I could not check the forecast.')
            self.assertEqual(wired.model.requests[1].messages[-1]['content'], told or message)
            self.assertFalse(result.trace['calls'][1]['ok'])

    def test_a_lookup_that_failed_is_not_called_answered_before(self):
        wired = ports([call('weather'), call('weather', id='call-2'), 'I could not check the forecast.'],
                      state=self.CITY)
        wired = type(wired)(state=wired.state, model=wired.model, tools=wired.tools, trace=wired.trace)
        from dataclasses import replace
        from unittest import mock
        from cj_api.lio_harness.router import Route
        with mock.patch('cj_api.lio_harness.turn.route_intent', return_value=Route(replace(intents.BY_KEY['weather'], step_limit=3))):
            result = handle_turn(ask('Will it rain tomorrow?'), wired)
        self.assertEqual(result.reply.text, 'I could not check the forecast.')
        self.assertEqual(len(wired.tools.calls), 1)
        self.assertEqual(wired.model.requests[2].messages[-1]['content'], loop.FAILED_BEFORE)

    def test_anything_else_a_tool_raises_reaches_the_host(self):
        class Budget(Exception):
            pass

        def refusing(call, request, state):
            raise Budget
        wired = ports([call('weather')], state=self.CITY, table={'weather': refusing})
        with self.assertRaises(Budget):
            handle_turn(ask('Will it rain tomorrow?'), wired)
        self.assertEqual(wired.state.committed, [])


if __name__ == '__main__':
    unittest.main()
