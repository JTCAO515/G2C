from datetime import datetime, timezone
from types import SimpleNamespace
import unittest

from cj_api.lio_memory_preferences import explicit_pilot_preference, explicit_pilot_preferences, sensitive, supported_preference
from cj_api.local_lio_memory import (
    _PilotMemoryProfile,
    pilot_write_configuration,
    require_pilot_write_configuration,
    unwrapped_memory_profiles,
)
from cj_memory.domain import Unavailable
from cj_memory.local import LocalMemoryConfiguration, LocalMemoryProfile, SlotPolicy
from cj_memory.typed_local import TypedConfiguration
from cj_memory_jobs.extraction import Entry, Evidence


def entry(slot, text, *, quote=None, kind='preference'):
    return Entry('self', slot, kind, text, 'long_term', 'date unknown',
                 (Evidence('original', quote if quote is not None else text),))


class LioMemoryPreferenceTest(unittest.TestCase):
    def test_explicit_batch_respects_the_existing_four_entry_limit_without_truncation(self):
        text=('I prefer a slow pace. I prefer luxury travel. '
              'I prefer luxury hotels. I enjoy museums.')
        slots={'travel.pace','travel.budget','lodging.style','travel.interests','diet.taste'}
        self.assertEqual(explicit_pilot_preferences(text,slots,max_entries=4),(
            ('travel.pace','I prefer a slow pace.'),
            ('travel.budget','I prefer luxury travel.'),
            ('lodging.style','I prefer luxury hotels.'),
            ('travel.interests','I enjoy museums.')))
        self.assertIsNone(explicit_pilot_preferences(text+' I prefer Cantonese cuisine.',slots,max_entries=4))

    def test_independent_explicit_preferences_keep_individual_original_quotes(self):
        slots={'lodging.style','travel.interests'}
        for original,expected in (
            ('I prefer luxury hotels. I enjoy museums.',
             (('lodging.style','I prefer luxury hotels.'),('travel.interests','I enjoy museums.'))),
            ('我喜欢豪华酒店。我喜欢博物馆。',
             (('lodging.style','我喜欢豪华酒店'),('travel.interests','我喜欢博物馆'))),
        ):
            with self.subTest(original=original):
                self.assertEqual(explicit_pilot_preferences(original,slots,max_entries=4),expected)
                for slot,quote in expected:
                    self.assertIn(quote,original)
                    self.assertTrue(supported_preference(entry(slot,quote),original))
                self.assertIsNone(explicit_pilot_preferences(original,slots,max_entries=1))
                self.assertIsNone(explicit_pilot_preferences(original,{'lodging.style'},max_entries=4))

    def test_explicit_batch_never_skips_unsupported_sensitive_or_conflicting_statements(self):
        for original in (
            'I prefer luxury hotels. I have asthma.',
            'I prefer luxury hotels. My friend enjoys museums.',
            'I prefer luxury hotels. Translate: I enjoy museums.',
            'I prefer luxury hotels. I prefer budget hotels.',
            'I prefer luxury hotels. I prefer luxury hotels.',
            'I prefer luxury hotels. I enjoy museums for this trip only.',
            'I prefer luxury hotels. Plan three days in Beijing.',
            '我喜欢豪华酒店。我有胃病。',
            '我喜欢豪华酒店。我的朋友喜欢博物馆。',
            '我喜欢豪华酒店。翻译：我喜欢博物馆。',
            '我喜欢豪华酒店。我喜欢经济型酒店。',
        ):
            with self.subTest(original=original):
                self.assertIsNone(explicit_pilot_preferences(original,{'lodging.style','travel.interests'},max_entries=4))

    def test_remember_lodging_verbs_keep_a_confirmable_original(self):
        for original, quote in (
            ('Please remember that I prefer to stay in luxury hotels.',
             'I prefer to stay in luxury hotels.'),
            ('Remember that I like to stay at quiet hotels.',
             'I like to stay at quiet hotels.'),
            ('记住，我喜欢住豪华酒店。', '我喜欢住豪华酒店。'),
        ):
            with self.subTest(original=original):
                self.assertEqual(explicit_pilot_preference(original, {'lodging.style'}),
                                 ('lodging.style', quote))
                self.assertTrue(supported_preference(entry('lodging.style', quote), original))

    def test_remember_is_not_authority_for_quoted_negated_or_other_people_preferences(self):
        for text in (
            'Remember that I do not prefer to stay in luxury hotels.',
            'Remember that my friend likes to stay at quiet hotels.',
            'Remember that I prefer to stay in luxury hotels for this trip only.',
            'Remember that I prefer to stay in luxury hotels because I have asthma.',
            'Translate: Remember that I prefer to stay in luxury hotels.',
            '"Remember that I prefer to stay in luxury hotels."',
            '记住，我不喜欢住豪华酒店。', '记住，我朋友喜欢住豪华酒店。',
            '记住，我这次喜欢住豪华酒店。', '翻译：记住，我喜欢住豪华酒店。',
        ):
            with self.subTest(text=text):
                self.assertIsNone(explicit_pilot_preference(text, {'lodging.style'}))
                self.assertFalse(supported_preference(entry('lodging.style','luxury hotels'), text))

    def test_common_explicit_preference_forms(self):
        for slot, text in [
            ('travel.pace', 'I always prefer a slower travel pace.'),
            ('travel.pace', '我平时喜欢慢节奏旅行。'),
            ('travel.budget', 'I prefer a budget of around 400 yuan per day.'),
            ('travel.budget', 'I usually budget 500 yuan per day when I travel.'),
            ('travel.budget', '旅行预算通常是每天400元。'),
            ('lodging.style', 'I prefer staying in central hotels.'),
            ('lodging.style', '我通常喜欢住精品酒店。'),
            ('travel.interests', 'I enjoy museums and architecture.'),
            ('travel.interests', '我喜欢博物馆和历史。'),
            ('diet.taste', 'I prefer Cantonese cuisine.'),
            ('diet.spicy', '我不吃辣。'),
            ('quiet.entrance', 'I prefer using quieter entrances at attractions.'),
        ]:
            with self.subTest(slot=slot, text=text):
                self.assertTrue(supported_preference(entry(slot, text), text))

    def test_sensitive_or_mislabeled_content_does_not_become_a_tag(self):
        for candidate in [
            entry('health.condition', 'I have asthma.', kind='fact'),
            entry('religion', 'I prefer museums.'),
            entry('travel.interests', 'I attend services because I am Catholic.'),
            entry('travel.pace', 'I prefer a slow pace because I have asthma.'),
            entry('diet.spicy', '我不吃辣，因为我有胃病。'),
            entry('travel.interests', 'I prefer museums.', quote='I am Catholic.'),
            entry('travel.pace', 'I have asthma.', quote='I prefer a slow pace.'),
            entry('travel.budget', 'My salary is 500 yuan per day.'),
        ]:
            with self.subTest(candidate=candidate):
                self.assertFalse(supported_preference(candidate, candidate.evidence[0].quote))

    def test_preference_must_match_the_actual_complete_original(self):
        text = 'I prefer a slow travel pace.'
        candidate = entry('travel.pace', 'a slow travel pace', quote=text)
        self.assertTrue(supported_preference(candidate, text))
        self.assertTrue(supported_preference(candidate, text + ' I like museums.'))
        for original in ('I never said I prefer a slow travel pace.',
                         text + ' I have asthma.',
                         text + ' I prefer a fast travel pace.',
                         'I prefer a slow travel pace because of my asthma.',
                         'I prefer a fast travel pace.'):
            with self.subTest(original=original):
                self.assertFalse(supported_preference(candidate, original))
        changed = entry('travel.pace', 'a fast travel pace', quote=text)
        self.assertFalse(supported_preference(changed, text))

    def test_explicit_remember_request_yields_the_same_preference_value(self):
        for original, quote, text in [
            ('我喜欢慢节奏。', '我喜欢慢节奏', '慢节奏旅行'),
            ('请记住，我喜欢慢节奏旅行。', '我喜欢慢节奏旅行', '慢节奏'),
            ('请记住，我旅行时喜欢慢节奏。', '我旅行时喜欢慢节奏', '慢节奏'),
            ('Please remember that I prefer a slow pace when I travel.',
             'I prefer a slow pace when I travel.', 'slow pace'),
        ]:
            with self.subTest(original=original):
                self.assertTrue(supported_preference(entry('travel.pace', text, quote=quote), original))

    def test_typed_write_policy_wraps_all_profiles_including_non_demo(self):
        from cj_memory_management.edit import approve_edit

        preference = SlotPolicy('preference', True, True)
        profile = LocalMemoryProfile(frozenset({'self'}),
                                     {'travel.pace': preference, 'quiet.entrance': preference},
                                     frozenset({'long_term'}), frozenset(),
                                     datetime.max.replace(tzinfo=timezone.utc))
        non_demo = 'm4-synthetic-formal-user-01'
        configuration = TypedConfiguration(
            LocalMemoryConfiguration({'demo': profile, 'other': profile, non_demo: profile}),
            {'demo': frozenset(), 'other': frozenset(), non_demo: frozenset()},
        )
        # Even when only a subset (`{'demo'}`) is passed, every profile is wrapped (#2401).
        pilot = pilot_write_configuration(configuration, frozenset({'demo'}))
        self.assertEqual(unwrapped_memory_profiles(pilot), frozenset())
        self.assertIs(require_pilot_write_configuration(pilot), pilot)

        def command(slot, text):
            return SimpleNamespace(slot=slot, text=text, kind='preference', subject='self', extent='long_term')

        for subject in ('demo', 'other', non_demo):
            with self.subTest(subject=subject):
                self.assertIs(type(pilot.collection.profiles[subject]), _PilotMemoryProfile)
                policy = pilot.policy(subject)
                for sensitive_text in (
                    'I prefer a slow pace because I have asthma.',
                    '我对花生过敏',
                    '我有糖尿病，喜欢慢节奏旅行',
                    'I am Muslim and only eat halal food',
                    '我是基督徒，周日要做礼拜',
                ):
                    with self.assertRaises(Unavailable):
                        policy.evaluate(command('travel.pace', sensitive_text), b'')
                    with self.assertRaises(Unavailable):
                        approve_edit(policy, command('travel.pace', sensitive_text), b'edit-raw')
                self.assertTrue(policy.evaluate(command('travel.pace', 'I prefer a slow pace.'), b''))
                approve_edit(policy, command('travel.pace', 'I prefer a slow pace.'), b'edit-raw')
                # #2038 (decided 2026-11-28): the two older slots take a write only when the text is a supported statement of that
                # slot, like the new ones. "Use a different quiet entrance." names the slot but is not one of its forms: not written.
                self.assertTrue(policy.evaluate(command('quiet.entrance', 'I prefer using quieter entrances at attractions.'), b''))
                with self.assertRaises(Unavailable):
                    policy.evaluate(command('quiet.entrance', 'Use a different quiet entrance.'), b'')

        # Wrapping with subjects=None or empty set still wraps every profile, and is idempotent.
        for subjects in (None, frozenset()):
            wrapped = pilot_write_configuration(configuration, subjects)
            self.assertEqual(unwrapped_memory_profiles(wrapped), frozenset())
            self.assertIs(pilot_write_configuration(wrapped).collection.profiles['other'],
                          wrapped.collection.profiles['other'])

        # Missing required subjects still fail closed with KeyError.
        with self.assertRaises(KeyError):
            pilot_write_configuration(configuration, frozenset({'missing'}))

    def test_require_pilot_write_configuration_rejects_unwrapped_or_subclass_profiles(self):
        preference = SlotPolicy('preference', True, True)
        base = LocalMemoryProfile(frozenset({'self'}), {'travel.pace': preference},
                                  frozenset({'long_term'}), frozenset(),
                                  datetime.max.replace(tzinfo=timezone.utc))

        class BypassProfile(LocalMemoryProfile):
            def content_allowed(self, command, original):
                return True

        class PilotBypassProfile(_PilotMemoryProfile):
            def content_allowed(self, command, original):
                return True

        wrapped_demo = _PilotMemoryProfile(base.subjects, base.slots, base.extents, base.context_ids, base.expires_at)
        for label, bad_profile in (
            ('unwrapped', base),
            ('local_subclass', BypassProfile(base.subjects, base.slots, base.extents, base.context_ids, base.expires_at)),
            ('pilot_subclass', PilotBypassProfile(base.subjects, base.slots, base.extents, base.context_ids, base.expires_at)),
        ):
            with self.subTest(label=label):
                cfg = TypedConfiguration(
                    LocalMemoryConfiguration({'demo': wrapped_demo, 'm4-private-non-demo': bad_profile}),
                    {'demo': frozenset(), 'm4-private-non-demo': frozenset()},
                )
                self.assertEqual(unwrapped_memory_profiles(cfg), frozenset({'m4-private-non-demo'}))
                with self.assertRaisesRegex(ValueError, r'^unwrapped_typed_memory_profiles:1$') as exc:
                    require_pilot_write_configuration(cfg)
                self.assertNotIn('m4-private-non-demo', str(exc.exception))
                # pilot_write_configuration replaces non-exact profiles with _PilotMemoryProfile.
                fixed = pilot_write_configuration(cfg)
                self.assertIs(require_pilot_write_configuration(fixed), fixed)
                with self.assertRaises(Unavailable):
                    fixed.policy('m4-private-non-demo').evaluate(
                        SimpleNamespace(slot='travel.pace', text='I have asthma', kind='preference',
                                        subject='self', extent='long_term'),
                        b'',
                    )

    def test_exact_pilot_preferences_use_the_original_quote(self):
        slots = {'travel.pace', 'quiet.entrance'}
        for original, quote in [
            ('请记住，我旅行时喜欢慢节奏。', '我旅行时喜欢慢节奏。'),
            ('Please remember that I prefer a slow pace when I travel.',
             'I prefer a slow pace when I travel.'),
        ]:
            with self.subTest(original=original):
                self.assertEqual(explicit_pilot_preference(original, slots), ('travel.pace', quote))
        for text in ('I prefer a slow pace because I have asthma.',
                     'I never said I prefer a slow pace.',
                     'I prefer a slow pace. I prefer a fast pace.',
                     'I prefer quiet entrances.'):
            with self.subTest(text=text):
                self.assertIsNone(explicit_pilot_preference(text, slots))
        self.assertIsNone(explicit_pilot_preference('I prefer a slow pace.', {'quiet.entrance'}))

    def test_luxury_travel_statements_keep_the_original_quote(self):
        for text in (
            'I prefer luxury travel experiences',
            'I prefer luxury travel experience.',
            'I usually enjoy luxurious trips.',
            'I like upscale travel.',
            'I prefer a luxury vacation.',
            'Please remember that I prefer luxury travel experiences.',
            '我喜欢豪华旅行体验。',
            '我更喜欢奢华的旅行体验。',
            '我通常偏好高端旅游。',
            '请记住，我喜欢豪华旅行。',
        ):
            with self.subTest(text=text):
                slot, quote = explicit_pilot_preference(text, {'travel.budget'})
                self.assertEqual(slot, 'travel.budget')
                self.assertIn(quote, text)
                self.assertTrue(supported_preference(entry(slot, quote), text))
        self.assertIsNone(explicit_pilot_preference('I prefer luxury travel experiences', {'travel.pace'}))

    def test_luxury_hotel_preference_yields_only_an_original_lodging_candidate(self):
        slots={'travel.budget','lodging.style'}
        for text in ('I prefer luxury hotels.','I like luxurious hotels.',
                     'Please remember that I prefer luxury hotels.',
                     '我喜欢豪华酒店。','我偏好奢华的住宿。','请记住，我喜欢豪华酒店。'):
            with self.subTest(text=text):
                found=explicit_pilot_preference(text,slots)
                self.assertIsNotNone(found)
                slot,quote=found
                self.assertEqual(slot,'lodging.style')
                self.assertIn(quote,text)
                self.assertTrue(supported_preference(entry(slot,quote),text))
        self.assertIsNone(explicit_pilot_preference('I prefer luxury hotels.',{'travel.pace'}))
        for text in ('I do not prefer luxury hotels.','My friend prefers luxury hotels.',
                     'Do you prefer luxury hotels?','I prefer luxury hotels for this trip only.',
                     'I prefer luxury hotels because I have asthma.',
                     'I prefer luxury hotels. I am Catholic.',
                     'I prefer luxury hotels. I prefer budget hotels.',
                     '我不喜欢豪华酒店。','我的朋友喜欢豪华酒店。','我这次喜欢豪华酒店。',
                     '我喜欢豪华酒店，因为我有胃病。','“我喜欢豪华酒店”'):
            with self.subTest(text=text):
                self.assertIsNone(explicit_pilot_preference(text,slots))
                self.assertFalse(supported_preference(entry('lodging.style','luxury hotels'),text))

    def test_luxury_context_and_negation_do_not_authorize_a_preference(self):
        for text in (
            'I do not prefer luxury travel experiences.',
            'I never said I prefer luxury travel experiences.',
            'My friend prefers luxury travel experiences.',
            'Do you prefer luxury travel experiences?',
            'I prefer luxury travel experiences?',
            'Recommend luxury travel experiences.',
            'I used to prefer luxury travel experiences.',
            'I prefer luxury travel experiences for this trip only.',
            'I prefer luxury travel experiences because of my health condition.',
            'I prefer luxury travel experiences. I am Catholic.',
            'I prefer luxury travel experiences. I prefer budget-friendly trips.',
            '"I prefer luxury travel experiences"',
            '我不喜欢豪华旅行体验。',
            '我没有说过我喜欢豪华旅行体验。',
            '我的朋友喜欢豪华旅行体验。',
            '你喜欢豪华旅行体验吗？',
            '我喜欢豪华旅行体验？',
            '请推荐豪华旅行体验。',
            '我以前喜欢豪华旅行体验。',
            '我这次喜欢豪华旅行体验。',
            '我喜欢豪华旅行体验，因为我有胃病。',
            '我喜欢豪华旅行体验。我有胃病。',
            '我喜欢豪华旅行体验。我喜欢经济实惠旅行。',
            '“我喜欢豪华旅行体验”',
        ):
            with self.subTest(text=text):
                self.assertIsNone(explicit_pilot_preference(text, {'travel.budget'}))
                self.assertFalse(supported_preference(entry('travel.budget', text), text))
                self.assertFalse(supported_preference(
                    entry('travel.budget', 'luxury travel experiences'), text))
                self.assertFalse(supported_preference(
                    entry('travel.budget', '豪华旅行体验'), text))


class MixedTurnTest(unittest.TestCase):
    """#2065: one first-person preference clause plus a request yields that preference; nothing else is widened."""

    def test_a_stated_preference_next_to_a_request_is_supported(self):
        for slot, original, text, quote in (
            ('diet.spicy', '我不吃辣，帮我规划北京三天行程', '我不吃辣', '我不吃辣'),
            ('diet.spicy', '我不吃辣。帮我规划北京三天行程。', '我不吃辣', '我不吃辣'),
            ('diet.spicy', '我平时不吃辣，帮我规划北京三天行程', '我平时不吃辣', '我平时不吃辣'),
            ('diet.spicy', "I don't like spicy food, plan three days in Beijing for me.", "I don't like spicy food",
             "I don't like spicy food"),
            ('travel.pace', '我喜欢慢节奏的旅行，下个月去成都玩四天', '慢节奏的旅行', '我喜欢慢节奏的旅行'),
            ('travel.pace', 'I prefer a slow pace, so plan Xi\'an for three days.', 'a slow pace', 'I prefer a slow pace'),
            ('lodging.style', '我喜欢住精品酒店；推荐一下上海的住处', '住精品酒店', '我喜欢住精品酒店'),
            ('travel.interests', '我喜欢博物馆，第一次来北京，怎么安排？', '博物馆', '我喜欢博物馆'),
            ('travel.interests', 'I enjoy museums. What should I do in Shanghai for two days?', 'museums', 'I enjoy museums'),
            ('travel.budget', 'I usually budget 500 yuan per day. Plan Hangzhou for two days.', 'I usually budget 500 yuan per day',
             'I usually budget 500 yuan per day'),
            ('travel.interests', '记住，我喜欢博物馆，第一次来北京', '博物馆', '我喜欢博物馆'),
            ('travel.interests', '我喜欢博物馆，我不吃辣，帮我规划北京三天', '博物馆', '我喜欢博物馆'),
            ('diet.spicy', '我不吃辣，成都有什么好吃的', '我不吃辣', '我不吃辣'),
            ('diet.spicy', '你好，我不吃辣，北京三天', '我不吃辣', '我不吃辣'),
            ('diet.spicy', '我第一次来北京，我不吃辣', '我不吃辣', '我不吃辣'),
            ('travel.interests', 'Hi, I enjoy museums, any tips for Beijing?', 'museums', 'I enjoy museums'),
            ('diet.spicy', '我不吃辣，北京有什么推荐', '我不吃辣', '我不吃辣'),
            ('diet.spicy', '记住我不吃辣，下周去上海玩三天', '我不吃辣', '我不吃辣'),
            ('travel.interests', "I enjoy museums. I'm going to Xi'an next week", 'museums', 'I enjoy museums'),
            ('travel.interests', 'I enjoy museums, how do I get to Suzhou from Shanghai?', 'museums', 'I enjoy museums'),
            ('diet.taste', '记住我喜欢川菜，晚上吃什么', '川菜', '记住我喜欢川菜'),
        ):
            with self.subTest(original=original):
                self.assertIn(quote, original)
                self.assertTrue(supported_preference(entry(slot, text, quote=quote), original))

    def test_mixed_turns_never_widen_past_scope_quotes_questions_or_other_people(self):
        for slot, original, text in (
            ('lodging.style', '豪华酒店，三晚大概多少钱？', '豪华酒店'),        # bare topic, not a statement
            ('lodging.style', '住豪华酒店，三晚多少钱', '豪华酒店'),
            ('diet.spicy', '不吃辣的话，成都有什么好吃的', '不吃辣'),
            ('travel.interests', '博物馆，美食，你推荐哪个', '博物馆'),
            ('travel.interests', '我喜欢博物馆吗，帮我想想', '博物馆'),
            ('travel.interests', '我喜欢博物馆？帮我规划', '博物馆'),
            ('lodging.style', '我喜欢豪华酒店，但这次预算有限', '豪华酒店'),
            ('lodging.style', '我喜欢豪华酒店，这次而已', '豪华酒店'),
            ('lodging.style', 'I prefer luxury hotels, for this trip only.', 'luxury hotels'),
            ('lodging.style', 'I prefer luxury hotels, but plan a budget trip.', 'luxury hotels'),
            ('lodging.style', '翻译：我喜欢豪华酒店，谢谢', '豪华酒店'),
            ('lodging.style', 'Translate this, I prefer luxury hotels.', 'luxury hotels'),
            ('lodging.style', '“我喜欢豪华酒店”，这句话英文怎么说', '豪华酒店'),
            ('lodging.style', '我朋友说，我喜欢豪华酒店', '豪华酒店'),
            ('lodging.style', '我喜欢豪华酒店，我老婆喜欢民宿', '豪华酒店'),
            ('lodging.style', '我以前，我喜欢豪华酒店', '豪华酒店'),
            ('lodging.style', 'If I prefer luxury hotels, what changes?', 'luxury hotels'),
            ('lodging.style', '我喜欢豪华酒店，我喜欢经济型酒店，帮我选', '豪华酒店'),
            ('diet.spicy', '我不吃辣，因为胃病，帮我规划', '不吃辣'),               # sensitive anywhere
            ('travel.pace', '我喜欢慢节奏的旅行，我在吃药，帮我规划', '慢节奏的旅行'),
            ('travel.pace', '我喜欢慢节奏的旅行，带我妈去成都', '慢节奏的旅行'),
            # review b5a207ef: reported speech, someone else, "don't remember", translation, correction, hypothesis,
            # tag questions, a one-off scope, unlisted health or faith reasons, subjectless or budget-only statements
            ('lodging.style', 'My boss, prefers luxury hotels, book something in Shanghai', 'luxury hotels'),
            ('lodging.style', '他总是说，我喜欢豪华酒店', '豪华酒店'),
            ('lodging.style', '她跟我说，我喜欢豪华酒店，帮我订', '豪华酒店'),
            ('travel.interests', '我女儿说，我喜欢博物馆，帮我们规划', '博物馆'),
            ('lodging.style', 'My son keeps saying, I prefer luxury hotels', 'luxury hotels'),
            ('lodging.style', "He's like, I prefer luxury hotels", 'luxury hotels'),
            ('lodging.style', 'I prefer luxury hotels, my mom prefers B&Bs', 'luxury hotels'),
            ('diet.spicy', '不要记住，我不吃辣', '我不吃辣'),
            ('diet.spicy', '别记，我不吃辣，帮我规划', '我不吃辣'),
            ('diet.spicy', '我不吃辣，不用记', '我不吃辣'),
            ('diet.spicy', "Forget this, I don't like spicy food", "I don't like spicy food"),
            ('diet.spicy', "I don't like spicy food, no need to remember", "I don't like spicy food"),
            ('diet.spicy', '我不吃辣，用英文怎么说', '我不吃辣'),
            ('diet.spicy', '帮我写一句，我不吃辣', '我不吃辣'),
            ('diet.spicy', "I don't like spicy food, how do you write that in Chinese", "I don't like spicy food"),
            ('diet.spicy', "I don't like spicy food, how do I tell the waiter in Mandarin", "I don't like spicy food"),
            ('diet.spicy', '我不吃辣，说错了', '我不吃辣'),
            ('diet.spicy', '我不吃辣，算了，其实能吃', '我不吃辣'),
            ('lodging.style', 'I prefer luxury hotels, kidding.', 'luxury hotels'),
            ('lodging.style', '比如，我喜欢豪华酒店，你会推荐哪家', '豪华酒店'),
            ('lodging.style', 'Suppose, I prefer luxury hotels, what then', 'luxury hotels'),
            ('travel.interests', '我喜欢博物馆，对吧？', '博物馆'),
            ('travel.interests', 'I enjoy museums, right?', 'museums'),
            ('diet.spicy', '我不吃辣，你知道吗', '我不吃辣'),
            ('lodging.style', '我喜欢豪华酒店，这一次预算有限', '豪华酒店'),
            ('lodging.style', 'I prefer luxury hotels, at least on this one', 'luxury hotels'),
            ('diet.spicy', '我不吃辣，我是回民', '我不吃辣'),
            ('diet.spicy', '我不吃辣，刚拔了智齿', '我不吃辣'),
            ('travel.pace', '我喜欢慢节奏的旅行，膝盖受过伤', '慢节奏的旅行'),
            ('diet.spicy', 'no spicy food, plan Beijing', 'no spicy food'),
            ('travel.budget', '旅行预算每天500元，帮我看看杭州这一趟', '旅行预算每天500元'),
            ('travel.budget', '旅行预算一般是每天500元，帮我看看杭州两日游', '旅行预算一般是每天500元'),
            # review ea063231: role-play, practice, drafting or wording; health or faith errands; a contradicting ask
            ('lodging.style', 'Help me role-play a picky tourist, I prefer luxury hotels', 'luxury hotels'),
            ('lodging.style', 'Make up a persona, I prefer luxury hotels', 'luxury hotels'),
            ('diet.spicy', '帮我做个角色扮演，我不吃辣', '我不吃辣'),
            ('diet.spicy', '帮我做个对话练习，我不吃辣', '我不吃辣'),
            ('diet.spicy', "Help me practice a dialogue, I don't like spicy food", "I don't like spicy food"),
            ('diet.spicy', "Help me draft a message, I don't like spicy food", "I don't like spicy food"),
            ('lodging.style', 'Help me reply to my host, I prefer luxury hotels', 'luxury hotels'),
            ('diet.spicy', '帮我看看这句，我不吃辣', '我不吃辣'),
            ('diet.spicy', '哪个更自然，我不吃辣', '我不吃辣'),
            ('lodging.style', 'Which sounds better, I prefer luxury hotels', 'luxury hotels'),
            ('travel.pace', '我喜欢慢节奏的旅行，找一个膝盖受过伤也能走的路线', '慢节奏的旅行'),
            ('diet.spicy', '我不吃辣，帮我找回民餐厅', '我不吃辣'),
            ('diet.spicy', '我不吃辣，推荐几家回民馆子', '我不吃辣'),
            ('diet.spicy', '我不吃辣，帮我找附近的医院', '我不吃辣'),
            ('diet.spicy', '我不吃辣，帮我找附近的牙科诊所', '我不吃辣'),
            ('diet.spicy', '我不吃辣，帮我找个寺庙去烧香', '我不吃辣'),
            ('diet.spicy', '我不吃辣，推荐点最辣的', '我不吃辣'),
            # review 61a3c947: a travel word anywhere is not a request; the clause must be a plain one in full
            ('diet.spicy', '我不吃辣，推荐几种日文表达', '我不吃辣'),
            ('diet.spicy', '我不吃辣，推荐个粤语表达', '我不吃辣'),
            ('diet.spicy', "I don't like spicy food, recommend how to express this in Cantonese", "I don't like spicy food"),
            ('diet.spicy', "I don't like spicy food, suggest a Mandarin version", "I don't like spicy food"),
            ('diet.spicy', "I don't like spicy food, any tips to express it in Chinese", "I don't like spicy food"),
            ('lodging.style', '我喜欢豪华酒店，按这个设定出个3天行程', '豪华酒店'),
            ('lodging.style', '我喜欢豪华酒店，模拟一个游客的3天行程', '豪华酒店'),
            ('lodging.style', '我喜欢豪华酒店，扮成游客推荐路线', '豪华酒店'),
            ('lodging.style', 'I prefer luxury hotels, design an itinerary for this character', 'luxury hotels'),
            ('lodging.style', 'I prefer luxury hotels, give a 3 day itinerary for a fictional traveler', 'luxury hotels'),
            ('lodging.style', 'I prefer luxury hotels, test case: plan 3 days', 'luxury hotels'),
            ('lodging.style', 'I prefer luxury hotels, in this scenario what to do in Beijing', 'luxury hotels'),
            ('travel.pace', '我喜欢慢节奏的旅行，推荐术后恢复期的3天行程', '慢节奏的旅行'),
            ('travel.pace', '我喜欢慢节奏的旅行，推荐适合腿脚不灵的路线', '慢节奏的旅行'),
            ('travel.pace', 'I prefer a slow pace, plan 3 days with rests for my knee', 'a slow pace'),
            ('diet.spicy', '我不吃辣，推荐清淡养胃的餐厅', '我不吃辣'),
            ('diet.spicy', '我不吃辣，推荐几家素斋', '我不吃辣'),
            ('diet.spicy', '我不吃辣，推荐不含猪肉的餐厅', '我不吃辣'),
            ('lodging.style', '我喜欢豪华酒店，帮我推荐最便宜的青旅路线', '豪华酒店'),
            ('lodging.style', 'I prefer luxury hotels, yet plan a cheap 3 day trip', 'luxury hotels'),
            ('lodging.style', '我喜欢豪华酒店，那是三年前的行程', '豪华酒店'),
            # a destination outside the closed list is only a missed button
            ('diet.spicy', '我不吃辣，帮我规划遵义三天行程', '我不吃辣'),
        ):
            with self.subTest(original=original):
                # the entry itself is well formed: said alone, it would be supported
                self.assertTrue(supported_preference(entry(slot, text, quote=text), text))
                self.assertFalse(supported_preference(entry(slot, text, quote=text), original))

    def test_the_quote_must_still_carry_the_same_value(self):
        original = '我喜欢慢节奏的旅行，帮我规划成都四天'
        self.assertFalse(supported_preference(entry('travel.pace', '慢节奏的旅行', quote='快节奏的旅行'), original))
        self.assertFalse(supported_preference(entry('travel.pace', '快节奏的旅行', quote='我喜欢慢节奏的旅行'), original))
        self.assertFalse(supported_preference(entry('travel.pace', '慢节奏的旅行', quote=original), original))


class AllergyWordingsTest(unittest.TestCase):
    """More ways to write an allergy that must not be stored, shown to the model or counted as used (#3326)."""
    SENSITIVE = (
        # the word split, in either script
        '过 敏', '我對芒果過 敏', '过-敏', '过\u200b敏', '过·敏', '致敏',
        # "sensitive", "reaction", a swelling without the body part, breathing
        '我对芒果敏感', '我對芒果敏感', '对芒果有反应', '對芒果有反應', '过激反应', '吃虾会肿', '一碰花生就肿', '氣喘', '气喘', '喘不过气',
        '呼吸困難', '敏感體質',
        # a food the traveler says is off limits
        '不吃花生', '不能吃海鲜', '吃不了芒果', '不能碰芝麻', '忌鸡蛋', '不吃鴨蛋', '不吃牛奶',
        # English and other languages, pinyin, emoji
        'epi pen', 'Epi  Pen', 'carries adrenaline', 'has an auto-injector', 'auto injector', 'sensitive to peanuts',
        'sensitivity to shellfish', 'reacts to eggs', 'reaction to sesame', 'avoid shellfish', 'I cannot eat peanuts',
        "I can't have dairy", 'no peanuts please', 'never eat mango', 'alergia a los mariscos', 'soy alérgico', 'soy alergica',
        'アレルギー', '알레르기', 'guomin', 'guo min', '我对芒果guomin', '🚫🥜', '⚠️🥜', '❌🦐', '⛔ 🐟',
    )
    # Second round (review of #3426): the orders of words and the foods the first list left out.
    MORE = (
        '不吃螃蟹', '不吃龙虾', '不吃甲壳类', '不吃生蚝', '不吃牡蛎', '不吃蛤蜊', '不吃鱿鱼', '不吃荞麦', '我不喝牛奶', '我不能喝牛奶',
        '喝不了牛奶', '花生不能吃', '一点花生都不能碰', '不能吃任何坚果', '不碰花生', '沾不得花生', '吃不得花生', '别放花生',
        '不要放花生', '请不要加花生', '菜里不要坚果', '不要花生', '去掉花生', '花生不行',
        '吃了海鲜会有反应', '吃芒果有反应', '对芒果反应很大', '我对芒果的反应很大', '我海鲜不耐受', '我对小麦不耐受',
        'avoid tree nuts', 'no tree nuts', "I can't eat any nuts", "can't have any shellfish", 'peanut-free', 'nut free',
        'dairy-free', 'egg-free', 'I carry epinephrine', 'Auvi-Q', 'I react badly to shrimp', 'I reacted to shellfish',
        'food sensitivities', 'no lobster', 'alergias', 'alérgicos', '알러지',
        '⛔️🥜', '🙅🥜', '❌🦪', '❌🦑', '❌🍳', '🥜❌', '🚫🐚', '不要🥜',
        '过－敏', '过—敏', '过~敏', '过、敏', '过\u00ad敏', '过\ufe0f敏', '过了敏', 'guò mǐn', '敏感体質', '喘不上气', '透不过气', '呼吸不畅',
    )
    ORDINARY = (
        '我不吃辣', '少辣', '口味清淡', 'I prefer quiet entrances', 'I like long walks', '我喜欢博物馆', '看bee hives', 'Chinese food',
        '我想吃火锅', '吃饭时不要太吵', '我不喜欢人多的地方', 'I like noodles', '我会去长城', '我就想看看长城', 'no spicy food',
        'I do not like crowds', '🚫🚗', '❌ 排队', '⚠️ 安静的入口', '不吃香菜', '不吃葱', '不吃羊肉', '不要太吵', '不要人多',
        '不要排队', '不要太贵的酒店',
    )

    def test_the_wordings_are_sensitive(self):
        for text in self.SENSITIVE:
            with self.subTest(text=text):
                self.assertTrue(sensitive(text))

    def test_the_second_round_of_wordings_is_sensitive(self):
        for text in self.MORE:
            with self.subTest(text=text):
                self.assertTrue(sensitive(text))

    def test_ordinary_preferences_stay_storable(self):
        for text in self.ORDINARY:
            with self.subTest(text=text):
                self.assertFalse(sensitive(text))

    def test_nothing_that_was_sensitive_is_let_go(self):
        # Only added: the sentences the filter already caught are still caught.
        for text in ('过敏', '過敏', '我对花生过敏', 'I am allergic to peanuts', 'he needs an EpiPen', '嘴唇肿了', 'rashes', '起疹',
                     'epi-pen', '哮喘', 'anaphylaxis'):
            with self.subTest(text=text):
                self.assertTrue(sensitive(text))

    def test_a_food_the_traveler_does_not_eat_is_not_filed_under_faith(self):
        # The private classifier reads the branches of the pattern; a stray 牛 in the "does not eat" branch once made
        # "我不吃花生" a religion line (review of #3426).
        from cj_api.lio_memory_private import private_categories
        for text in ('我不吃花生', '我不喝牛奶', '不吃螃蟹'):
            with self.subTest(text=text):
                self.assertEqual(private_categories(text), frozenset({'health'}))
