"""Approved #842 voice rules and user-visible disclosure boundaries."""
from types import SimpleNamespace
import unittest

from cj_api.lio_dialogue_routes import _message
from cj_message.lio_context import ANSWER_DETAIL, CAPABILITIES_EN, CAPABILITIES_ZH, LioCitation, PERSONA, UNSETTLED_VISIBLE_ANSWER, answer_prompt, display_answer
from cj_message.lio_timeline import TimelineMessage


class LioVoice(unittest.TestCase):
    def test_question_language_uses_interface_only_when_undetermined(self):
        from cj_message.lio_context import answer_locale

        cases=(('How do I get from Beijing Capital Airport to downtown Beijing?','zh','en'),
               ('怎么用 Alipay 买地铁票？','en','zh'),('How do I get to 故宫?','zh','en'),
               ('你好','en','zh'),('Three days','zh','en'),('３？','zh','zh'),('３？','en','en'))
        for text,default,expected in cases:
            with self.subTest(text=text,default=default):
                self.assertEqual(answer_locale(text,default),expected)

    def test_timeline_templates_and_reference_titles_follow_question_language(self):
        for default,text,answer,weather_title in (
            ('zh','What can you do?',CAPABILITIES_EN,'Weather China'),
            ('en','你能做啥',CAPABILITIES_ZH,'中国天气网'),
        ):
            with self.subTest(default=default,text=text):
                citation=LioCitation('weather','Amap Weather',None,None)
                state=SimpleNamespace(status='completed',text='Original',draft_outcome=None,
                    effects=(citation.effect(),),budget_exhausted_stage='none')
                shown=_message(TimelineMessage('language-test','source',1,text,default),state)
                self.assertEqual(shown['answer'],answer)
                self.assertIn(weather_title,shown['sources'][-1]['title'])

    def test_structured_identifiers_beside_chinese_are_not_public_words(self):
        identifier='20be0897-2fe5-4136-bf73-5966edb64a3a'
        for locale in ('zh','en'):
            for text in (
                '运行'+identifier+'已完成。',
                '会话'+identifier.upper()+'的回答。',
                'Answer：'+identifier+'已收到。',
                '状态run_id=synthetic。',
                '原消息message_id=synthetic已收到。',
            ):
                with self.subTest(locale=locale,text=text):
                    self.assertIsNone(display_answer(text,locale))
                    state=SimpleNamespace(status='completed',text=text,draft_outcome=None,
                        effects=(),budget_exhausted_stage='none')
                    shown=_message(TimelineMessage('boundary-test','source',1,'Question',locale),state)
                    self.assertEqual((shown['status'],shown['answer']),('failed',''))

    def test_cross_locale_ordinary_chinese_words_do_not_hide_a_complete_answer(self):
        for locale in ('zh','en'):
            for text in (
                '地铁以原运行时刻作参考，出发前再查看站内公告。想去哪个站？',
                "Here '原运行时刻' means the published operating times. Which line do you need?",
                '我们仍在同一个会话上下文里，可以继续看第二天。想先看上午还是下午？',
            ):
                with self.subTest(locale=locale,text=text):
                    self.assertEqual(display_answer(text,locale),text)
            self.assertEqual(display_answer('我可以帮你查询路线并核实时刻。',locale),
                             '我可以帮你查看路线并确认时刻。')

    def test_voice_tiers_and_helpful_uncertainty_are_explicit(self):
        self.assertLessEqual(len(PERSONA.split()), 450)
        for clause in (
            'foreign-passport visitor', 'Chinese ID card', 'Chinese phone number',
            # Length bands revised by #1474 (docs/lio-voice.md §3); detail bands live in ANSWER_DETAIL.
            'WeChat Pay or Alipay', '40 Chinese characters or 25 English words',
            'do not count towards English word limits',
            'first answer what you can', 'once in the first person', 'keep helping',
            'The app handles saving', 'End with at most one specific question',
            'Chinese name in bold', 'omit unknown names', '110 (police)', '120 (ambulance)',
            '我综合了地图、天气等多方面的信息', 'I combine maps, weather and other trusted information',
        ):
            with self.subTest(clause=clause):
                self.assertIn(clause, PERSONA)
        for term in ('noted', '记住了', '记下了'):
            self.assertNotIn(term, PERSONA.casefold())
        for locale, ending in (('zh', 'Reply in Chinese.'), ('en', 'Reply in English.')):
            self.assertEqual(answer_prompt(locale), PERSONA + ' ' + ending)
        for clause in ('120–300 Chinese characters or 80–180 English words', 'up to 500 characters or 300 words'):
            self.assertIn(clause, ANSWER_DETAIL)

    def test_coordinate_pairs_fail_closed_at_the_timeline(self):
        for text in (
            '位置：(116.397, 39.908)。', '坐标39.908，116.397。',
            'Meet at -33.8688, 151.2093.', 'The location is 39.908/116.397.',
            'latitude: 39.9, longitude: 116.4', 'lng=116.4; lat=39.9',
            '{"lat":39,"lng":116}', '纬度：40，经度：116',
            'longitude 116.4 latitude 39.9', '北纬40度，东经116度',
        ):
            for locale in ('zh', 'en'):
                with self.subTest(text=text, locale=locale):
                    original = SimpleNamespace(status='completed', text=text, draft_outcome=None,
                                               effects=(), budget_exhausted_stage='none')
                    entry = TimelineMessage('coordinate-test', 'original', 1, 'How do I get there?', locale)
                    shown = _message(entry, original)
                    self.assertEqual((shown['status'], shown['answer']), ('failed', ''))
                    self.assertEqual(original.text, text)

    def test_internal_identifiers_are_not_user_visible(self):
        for text in (
            'trip_id=original', 'job_id=original', 'attempt_id=original',
            'operation_id=original', 'candidate_id=original', 'source_id=original',
            'input_sha256=original', 'Original 12345678-1234-1234-1234-123456789abc',
            'The RUN has run_id=original', '规划候选在原运行中',
        ):
            with self.subTest(text=text):
                self.assertIsNone(display_answer(text, 'en'))

    def test_terminal_failure_withholds_already_streamed_prefix(self):
        for locale, prefix in (('zh', '可以先逛一个街区。'), ('en', 'Start by visiting one neighborhood.')):
            item = TimelineMessage('streamed', 'original', 1, 'Travel tips?', locale)
            cases = (
                ('unknown', (), False, 'failed', ''),
                ('failed', (), False, 'failed', ''),
                ('running', (), True, 'failed', ''),
                ('running', (), False, 'answering', prefix),
                ('unknown', (UNSETTLED_VISIBLE_ANSWER,), False, 'completed', prefix),
            )
            for status, effects, expired, projected, answer in cases:
                with self.subTest(locale=locale, status=status, expired=expired, projected=projected):
                    state = SimpleNamespace(status=status, text=prefix, draft_outcome=None,
                                            effects=effects, budget_exhausted_stage='none')
                    row = _message(item, state, expired=expired)
                    self.assertEqual((row['status'], row['answer']), (projected, answer))
                    self.assertEqual(state.text, prefix)

    def test_supplier_interfaces_include_ports_and_query_only_urls(self):
        for address in (
            'https://restapi.amap.com/v3/weather/weatherInfo?key=synthetic',
            'https://restapi.amap.com:443?key=synthetic',
            'https://dashscope.aliyuncs.com/compatible-mode/v1',
            'https://dashscope-intl.aliyuncs.com:443/api/v1?key=synthetic',
            'https://api-beta.go2china.space/v1/lio/messages?key=synthetic',
        ):
            for locale, replacement in (('zh', '服务方'), ('en', 'the service provider')):
                with self.subTest(address=address, locale=locale):
                    self.assertEqual(display_answer('Read ' + address + ' please', locale),
                                     'Read ' + replacement + ' please')

    def test_an_internal_token_glued_to_a_supplier_host_is_never_shown(self):
        # #1483: the host is rewritten to a word, so a token glued to it lost its word break and slipped past
        # the boundary checks ("the service providerrun_id").
        uuid = '550e8400-e29b-41d4-a716-446655440000'
        for host in ('restapi.amap.com', 'https://dashscope.aliyuncs.com', 'api-beta.go2china.space:443'):
            for glued in (host + 'run_id', host + 'RUN', host + 'message_id is 7', 'trip_id' + host,
                          host + 'NEEDS' + host, host + uuid, '39.9042,116.4074' + host) + (
                          # A port swallows the digits that follow it, so the coordinate case uses bare hosts.
                          () if host.endswith(':443') else (host + '39.9042,116.4074',)):
                for locale in ('zh', 'en'):
                    with self.subTest(glued=glued, locale=locale):
                        self.assertIsNone(display_answer('Ask ' + glued + ' today.', locale))
                        self.assertIsNone(display_answer('请问' + glued + '。', locale))

    def test_an_internal_token_after_an_underscore_or_letter_in_full_width_or_after_a_port_is_never_shown(self):
        # #2461: what #1483 left. A snake_case token glued to a word or underscore, full-width letters, and a port that
        # swallowed the first digits of a coordinate.
        for glued in ('_run_id', 'xrun_id', 'restapi.amap.com_trip_id', 'the message_ids', 'job_id_7', '_RUN', 'NEEDS_',
                      'ｒｕｎ＿ｉｄ', 'ＲＵＮ', 'restapi．amap．com', 'ｒｅｓｔａｐｉ.amap.com',
                      '５５０ｅ８４００－ｅ２９ｂ－４１ｄ４－ａ７１６－４４６６５５４４００００', '３９.９０４２，１１６.４０７４',
                      'api-beta.go2china.space:44339.9042,116.4074', 'restapi.amap.com:4439.9,116.4'):
            for locale in ('zh', 'en'):
                with self.subTest(glued=glued, locale=locale):
                    self.assertIsNone(display_answer('Ask ' + glued + ' today.', locale))
                    self.assertIsNone(display_answer('请问' + glued + '。', locale))

    def test_ordinary_words_full_width_punctuation_and_a_bare_port_are_still_shown(self):
        for text in ('Run to the gate, the trip is running late.', 'RUNNING LATE: the needs of every rider come first.',
                     'Trip identity checks and job identity cards are free.', 'The source code is open.',
                     '票价（成人）：３９元，儿童１９元。', '营业时间：９:００－１７:３０，周一闭馆。', '地铁１号线，２站。'):
            for locale in ('zh', 'en'):
                with self.subTest(text=text, locale=locale):
                    self.assertEqual(display_answer(text, locale), text)
        # A full-width "／" starts the path of a supplier address, which is rewritten with it; a Chinese comma ends it,
        # and is kept (it reads as "," in NFKC, which must not make the rest of the sentence look like an address).
        for locale, replacement in (('zh', '服务方'), ('en', 'the service provider')):
            for text, shown in (('请看 restapi.amap.com／v3?key=synthetic 的说明。', '请看 ' + replacement + ' 的说明。'),
                                ('来源：https://restapi.amap.com/v3/weather/weatherInfo，区域代码110000。',
                                 '来源：' + replacement + '，区域代码110000。'),
                                ('ｈｔｔｐｓ：／／restapi.amap.com 天气', 'ｈｔｔｐｓ：／／' + replacement + ' 天气')):
                with self.subTest(text=text, locale=locale):
                    self.assertEqual(display_answer(text, locale), shown)
            for port in ('api-beta.go2china.space:443 is up.', 'Call restapi.amap.com:443.'):
                with self.subTest(port=port, locale=locale):
                    shown = display_answer(port, locale)
                    self.assertIn(replacement, shown)
                    self.assertNotIn('443', shown)

    def test_what_display_answer_returns_passes_display_answer_again(self):
        for text in ('Read https://restapi.amap.com/v3?key=synthetic please', '请看 restapi.amap.com 的说明。',
                     'Route from restapi.amap.com to dashscope.aliyuncs.com is UNKNOWN.',
                     'The alternatives cost 39.90 and 116.40 yuan.'):
            for locale in ('zh', 'en'):
                with self.subTest(text=text, locale=locale):
                    shown = display_answer(text, locale)
                    self.assertIsNotNone(shown)
                    self.assertEqual(display_answer(shown, locale), shown)

    def test_normal_travel_text_and_existing_memory_filters_are_preserved(self):
        for text in (
            '交通工具可以选地铁，坐地铁 2 号线。', 'Metro lines 2, 3 and 4 are options.',
            '成人票39.90元，儿童票19.90元。', 'The alternatives cost 39.90 and 116.40 yuan.',
            '预算850.50，1200.25元。', 'https://www.nia.gov.cn/',
        ):
            self.assertEqual(display_answer(text, 'zh'), text)
        self.assertEqual(display_answer('我记住了你的偏好。', 'zh'), '我了解了你的偏好。')
        self.assertEqual(display_answer("I've noted your preference.", 'en'),
                         'I understand your preference.')


class DisplayAnswer2465(unittest.TestCase):
    """#2465 (#2461 red-line review): forms display_answer still showed. Checks only; shown text is not rewritten."""
    UUID = '550e8400-e29b-41d4-a716-446655440000'

    def test_invisible_characters_and_hyphen_look_alikes_do_not_hide_an_identifier(self):
        zw, shy = '\u200b', '\u00ad'
        for glued in ('run' + zw + '_id', 'message' + shy + '_id', 'R' + zw + 'UN', 'trip_' + '\u2060' + 'id',
                      self.UUID.replace('-', '\u2010'), self.UUID.replace('-', '\u2011'), self.UUID.replace('-', '\u2212'),
                      self.UUID[:8] + zw + self.UUID[8:], 'restapi.amap' + zw + '.com', 'dashscope' + shy + '.aliyuncs.com',
                      # #2727 review: other format characters, bidi marks and variation selectors.
                      'run\u200e_id', 'run\u2061_id', 'run\u202a_id', 'trip\ufe0f_id', 'message\u034f_id'):
            for locale in ('zh', 'en'):
                with self.subTest(glued=glued, locale=locale):
                    self.assertIsNone(display_answer('Ask ' + glued + ' today.', locale))
                    self.assertIsNone(display_answer('请问' + glued + '。', locale))

    def test_a_host_written_with_chinese_full_stops_is_held_back(self):
        for host in ('restapi。amap。com', 'dashscope。aliyuncs。com', 'api-beta。go2china。space', 'restapi｡amap｡com'):
            for locale in ('zh', 'en'):
                with self.subTest(host=host, locale=locale):
                    self.assertIsNone(display_answer('数据来自' + host + '。', locale))

    def test_the_path_after_a_host_goes_with_it(self):
        for locale, word in (('zh', '服务方'), ('en', 'the service provider')):
            for tail in ('\u200b/v3?key=x', '\\v3\\weather?key=x', '%2Fv3%2Fweather?key=x', '：４４３/v3?key=x', '＼v3?key=x',
                         '\u200e/v3?key=x', '\u2064/v3?key=x'):
                text = '来源：restapi.amap.com' + tail + ' 。'
                with self.subTest(tail=tail, locale=locale):
                    shown = display_answer(text, locale)
                    self.assertEqual(shown, '来源：' + word + ' 。')
                    self.assertNotIn('key', shown)

    def test_camel_case_identifiers(self):
        for word in ('runId', 'tripId', 'messageId', 'conversationId', 'scopeId', 'jobId', 'attemptId', 'operationId',
                     'candidateId', 'sourceId', 'tripIds', 'tripID', 'runID', 'RunId', 'runIDs', 'MessageID'):
            for locale in ('zh', 'en'):
                with self.subTest(word=word, locale=locale):
                    self.assertIsNone(display_answer('The ' + word + ' is 7.', locale))
        for text in ('Your trip ID is on the ticket.', 'Runs daily; the trip identity check is quick.', 'Bring your ID.',
                     'Job IDs are not needed.', 'RunIdle mode', 'The source is open.', 'A trip idea for runners.'):
            with self.subTest(text=text):
                self.assertEqual(display_answer(text, 'en'), text)

    def test_full_width_unknown_is_rewritten(self):
        self.assertEqual(display_answer('开放时间：ＵＮＫＮＯＷＮ。', 'zh'), '开放时间：暂未确认。')
        self.assertEqual(display_answer('Hours: ＵＮＫＮＯＷＮ.', 'en'), 'Hours: not yet verified.')
        self.assertEqual(display_answer('ＵＮＫＮＯＷＮＳ', 'en'), 'ＵＮＫＮＯＷＮＳ')

    def test_degrees_minutes_seconds(self):
        for text in ('坐标：北纬39°54′，东经116°24′。', '北纬39度54分，东经116度24分', "lat 39°54'27\" lon 116°23'",
                     'Latitude 39°54′ N, longitude 116°24′', '北纬 39°54′27″，东经 116°23′17″'):
            for locale in ('zh', 'en'):
                with self.subTest(text=text, locale=locale):
                    self.assertIsNone(display_answer(text, locale))
        for text in ('海拔39米，步行54分钟。', 'The walk takes 39 minutes; 116 steps.', '北京位于华北平原北部。'):
            with self.subTest(text=text):
                self.assertEqual(display_answer(text, 'zh'), text)

    def test_a_full_width_colon_before_a_date_is_no_port(self):
        # #2727 review: the host is still replaced, the date after it stays.
        self.assertEqual(display_answer('restapi.amap.com：12月起调整。', 'zh'), '服务方：12月起调整。')

    def test_ordinary_text_with_these_characters_is_unchanged(self):
        for text in ('营业时间：９:００－１７:３０，周一闭馆。', '9:00–17:00, closed Mondays.', '2026‑12‑09 出发',
                     'Well\u2011known spots — and some hidden ones.', '我们去了北京。然后去了上海。', 'e\u00admail us',
                     'Line 1\u200b and line 2.', '人民币−10元'):
            for locale in ('zh', 'en'):
                with self.subTest(text=text, locale=locale):
                    self.assertEqual(display_answer(text, locale), text)


if __name__ == '__main__':
    unittest.main()
