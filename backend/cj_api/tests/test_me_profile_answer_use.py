"""#3376: profile answer-use requests, receipts and the three public states. No database or model."""
from datetime import datetime, timezone
import json
import os
import unittest
from unittest.mock import patch

from cj_api import me_profile, me_profile_answer_use as use

TEXT = 'fixture.answer'
NOW = datetime(2026, 12, 17, tzinfo=timezone.utc)
NEXT = NOW.replace(hour=1)
SAVED = {'halal', 'allergy', 'vegetarian', 'other'}
POLICY = use.AnswerUse(TEXT, sensitive_enabled=True)


def body(**fields):
    return json.dumps({'version': 'ME-PROFILE-USE.1', 'revision': 0, **fields}).encode()


def apply(state, *, policy=POLICY, saved=SAVED, now=NOW, **fields):
    fields.setdefault('revision', state.revision)
    change = use.parse_request(body(**fields))
    return policy.merge(state, change, saved=saved, now=now)


def edit(old, **fields):
    raw = json.dumps(dict(version=me_profile.VERSION, consent_text_version='fixture.save', **fields)).encode()
    changes, consent = me_profile.parse_request(raw, now=NOW, minimum=18)
    return me_profile.merge(old, changes, consent, 't1')


class Request(unittest.TestCase):
    def test_refuse_ambiguous_bodies_unknown_keys_and_non_booleans(self):
        for raw in (b'', b'\xff', b'[]', b'null', b'{}', body(), body(version='ME-PROFILE.1', enabled=False),
                    body(enabled=False).replace(b'"revision": 0,', b''),
                    body(enabled=False, scope='other'), body(account='other', enabled=False),
                    body(enabled=False, consented_at='client'), body(answers='basic', enabled=False),
                    body(enabled=0), body(enabled=None), body(enabled='false'), body(enabled=False, sensitive={}),
                    body(sensitive=[]), body(sensitive=None), body(sensitive={'allergy': 1}),
                    body(sensitive={'allergy': None}), body(enabled=True, consent_text_version=None),
                    body(enabled=True, consent_text_version='x' * 65), body(enabled=True, consent_text_version=' '),
                    body(enabled=False).replace(b'"enabled"', b'"enabled": true, "enabled"'),
                    body(sensitive={'halal': False}).replace(b'"halal"', b'"halal": true, "halal"'),
                    *(body(enabled=False, revision=v) for v in (True, -1, 0.5, '0', None)),
                    *(body(sensitive={key: False}) for key in
                      ('enabled', 'vegetarian', 'other', 'needs_other', 'birth_year_month', 'unknown'))):
            with self.subTest(raw=raw), self.assertRaises(use.Invalid) as error:
                use.parse_request(raw)
            self.assertEqual((error.exception.status, error.exception.code), (400, 'invalid'))

    def test_one_grant_per_request_and_no_mixed_direction(self):
        for fields in (dict(enabled=True, sensitive={'allergy': True}),
                       dict(enabled=False, sensitive={'allergy': True}),
                       dict(enabled=True, sensitive={'halal': False}),
                       dict(sensitive={'allergy': True, 'halal': True}),
                       dict(sensitive={'allergy': False, 'halal': True})):
            with self.subTest(fields=fields), self.assertRaises(use.Invalid) as error:
                use.parse_request(body(consent_text_version=TEXT, **fields))
            self.assertEqual(error.exception.code, 'invalid')

    def test_every_grant_needs_the_current_text(self):
        for fields in (dict(enabled=True), dict(sensitive={'halal': True})):
            for extra in ({}, dict(consent_text_version='fixture.storage'), dict(consent_text_version='fixture.old')):
                with self.subTest(fields=fields, extra=extra), self.assertRaises(use.ConsentVersion) as error:
                    apply(use.State(), **fields, **extra)
                self.assertEqual((error.exception.status, error.exception.code), (400, 'consent_version'))


class Consent(unittest.TestCase):
    def setUp(self):
        self.basic = apply(use.State(), enabled=True, consent_text_version=TEXT)
        self.allowed = apply(self.basic, sensitive={'allergy': True}, consent_text_version=TEXT, now=NEXT)

    def test_storage_is_not_permission_and_response_contains_only_saved_switches(self):
        expected = dict(version='ME-PROFILE-USE.1', revision=0, enabled=False,
                        sensitive={'halal': False, 'allergy': False}, answers='none')
        self.assertEqual(POLICY.wire(use.State(), saved=SAVED), expected)
        expected.update(enabled=True, answers='basic', revision=1)
        self.assertEqual(POLICY.wire(self.basic, saved=SAVED), expected)
        expected.update(answers='with_sensitive', revision=2, sensitive={'halal': False, 'allergy': True})
        self.assertEqual(POLICY.wire(self.allowed, saved=SAVED), expected)
        self.assertEqual(POLICY.wire(self.allowed, saved=set()), dict(expected, sensitive={}, answers='basic'))
        self.assertEqual(self.allowed.grants, {'enabled': use.Consent(NOW, TEXT), 'allergy': use.Consent(NEXT, TEXT)})

    def test_only_five_individual_items_and_only_when_saved_under_enabled_parent(self):
        for key in ('halal', 'allergy', 'reduced_mobility', 'with_children', 'with_seniors'):
            with self.subTest(key=key):
                request = dict(consent_text_version=TEXT, sensitive={key: True})
                with self.assertRaises(use.NotEnabled) as off:
                    apply(use.State(), saved={key}, **request)
                self.assertEqual((off.exception.status, off.exception.code), (400, 'not_enabled'))
                with self.assertRaises(use.NotSaved) as absent:
                    apply(self.basic, saved=set(), **request)
                self.assertEqual((absent.exception.status, absent.exception.code), (400, 'not_saved'))
                new = apply(self.basic, saved={key}, **request)
                self.assertEqual(POLICY.wire(new, saved={key})['sensitive'], {key: True})

    def test_only_current_revision_can_open_even_on_retry(self):
        self.assertIs(apply(self.basic, enabled=True, consent_text_version=TEXT, now=NEXT), self.basic)
        self.assertIs(apply(self.allowed, sensitive={'allergy': True}, consent_text_version=TEXT), self.allowed)
        for revision in (0, 1, 3):
            with self.subTest(revision=revision), self.assertRaises(use.Conflict) as error:
                apply(self.allowed, revision=revision, sensitive={'allergy': True}, consent_text_version=TEXT)
            self.assertEqual(error.exception.status, 409)

    def test_withdraw_one_or_many_on_stale_revision_and_do_not_revive_on_reopen(self):
        both = apply(self.allowed, sensitive={'halal': True}, consent_text_version=TEXT)
        one = apply(both, revision=0, sensitive={'halal': False})
        self.assertEqual(one, use.State(4, self.allowed.grants))
        self.assertIs(apply(one, revision=0, sensitive={'halal': False}), one)
        self.assertEqual(apply(both, sensitive={'halal': False, 'allergy': False}), use.State(4, self.basic.grants))
        off = apply(both, revision=0, enabled=False, sensitive={'halal': False})
        self.assertEqual(off, use.State(4))
        self.assertIs(apply(off, revision=0, enabled=False), off)
        with self.assertRaises(use.Conflict):
            apply(off, revision=0, enabled=True, consent_text_version=TEXT)
        reopened = apply(off, enabled=True, consent_text_version=TEXT, now=NEXT)
        self.assertEqual(reopened, use.State(5, {'enabled': use.Consent(NEXT, TEXT)}))
        with self.assertRaises(use.Conflict):
            apply(reopened, revision=1, sensitive={'allergy': True}, consent_text_version=TEXT)

    def test_new_notice_requires_explicit_reconsent_and_never_reactivates_children(self):
        updated = use.AnswerUse('fixture.next', sensitive_enabled=True)
        self.assertEqual(updated.wire(self.allowed, saved=SAVED)['answers'], 'none')
        new = apply(self.allowed, policy=updated, enabled=True, consent_text_version='fixture.next')
        self.assertEqual(new, use.State(3, {'enabled': use.Consent(NOW, 'fixture.next')}))

    def test_reopening_parent_does_not_restore_any_child_or_accept_a_delayed_grant(self):
        off = apply(self.allowed, enabled=False)
        reopened = apply(off, enabled=True, consent_text_version=TEXT)
        self.assertEqual(POLICY.wire(reopened, saved=SAVED)['sensitive'], {'halal': False, 'allergy': False})
        with self.assertRaises(use.Conflict):
            apply(reopened, revision=self.allowed.revision, sensitive={'halal': True}, consent_text_version=TEXT)

    def test_removing_then_resaving_a_need_never_restores_answer_consent(self):
        saved = me_profile.merge(me_profile._EMPTY, {'needs': ['halal', 'allergy']}, 'fixture.save', 't0')
        deleted = me_profile.merge(saved, {'needs': ['halal']}, None, 't1')
        resaved = me_profile.merge(deleted, {'needs': ['halal', 'allergy']}, 'fixture.save', 't2')
        both = apply(self.allowed, sensitive={'halal': True}, consent_text_version=TEXT)
        for state in (both, self.basic):
            with self.subTest(revision=state.revision):
                reduced = state.after_needs_change(before=saved['needs'].keys(), after=deleted['needs'].keys())
                self.assertEqual(reduced.revision, state.revision + 1)
                self.assertNotIn('allergy', reduced.grants)
                self.assertNotIn('allergy', POLICY.wire(reduced, saved=deleted['needs'])['sensitive'])
                restored = reduced.after_needs_change(before=deleted['needs'].keys(), after=resaved['needs'].keys())
                self.assertEqual(restored, use.State(state.revision + 2, reduced.grants))
                self.assertEqual(POLICY.wire(restored, saved=resaved['needs'])['sensitive'],
                                 {'halal': 'halal' in state.grants, 'allergy': False})
                with self.assertRaises(use.Conflict):
                    apply(restored, revision=state.revision, sensitive={'allergy': True}, consent_text_version=TEXT)
                fresh = apply(restored, sensitive={'allergy': True}, consent_text_version=TEXT)
                self.assertEqual(fresh.grants['allergy'], use.Consent(NOW, TEXT))
                self.assertIs(fresh.after_needs_change(before=saved['needs'].keys(), after=resaved['needs'].keys()),
                              fresh)

    def test_notice_change_and_withdrawal_in_either_order_block_delayed_consent(self):
        updated = use.AnswerUse('fixture.next', sensitive_enabled=True)
        grant = dict(policy=updated, enabled=True, consent_text_version=updated.text_version,
                     revision=self.allowed.revision)
        withdrawn = apply(self.allowed, policy=updated, enabled=False, revision=0)
        self.assertEqual(withdrawn, use.State(3))
        with self.assertRaises(use.Conflict):
            apply(withdrawn, **grant)
        renewed = apply(self.allowed, **grant)
        with self.assertRaises(use.ConsentVersion):
            apply(renewed, policy=updated, sensitive={'allergy': True}, consent_text_version=TEXT)
        off = apply(renewed, policy=updated, enabled=False, revision=self.allowed.revision)
        self.assertEqual(off, use.State(4))
        self.assertEqual(POLICY.wire(off, saved=SAVED)['answers'], 'none')

    def test_stale_withdrawal_clears_hidden_grants_even_if_the_old_notice_returns(self):
        updated = use.AnswerUse('fixture.next')
        both = apply(self.allowed, sensitive={'halal': True}, consent_text_version=TEXT)
        self.assertEqual(updated.wire(both, saved=SAVED)['answers'], 'none')
        withdraw = dict(policy=updated, saved=set(), revision=0, consent_text_version=TEXT,
                        sensitive={'allergy': False})
        one = apply(both, **withdraw)
        self.assertEqual(one.revision, both.revision + 1)
        self.assertIs(apply(one, **withdraw), one)
        self.assertNotIn('allergy', one.grants)
        self.assertFalse(POLICY.wire(one, saved=SAVED)['sensitive']['allergy'])
        off = apply(one, policy=updated, revision=0, enabled=False)
        self.assertEqual(off, use.State(one.revision + 1))
        self.assertEqual(POLICY.wire(off, saved=SAVED)['answers'], 'none')

    def test_sensitive_switch_off_hides_saved_keys_and_rejects_grants_but_allows_withdrawal(self):
        policy = use.AnswerUse(TEXT)
        self.assertEqual(policy.wire(self.allowed, saved=SAVED),
                         dict(version='ME-PROFILE-USE.1', revision=2, enabled=True, sensitive={}, answers='basic'))
        for key in ('halal', 'with_children'):
            with self.assertRaises(use.NotEnabled):
                apply(self.basic, policy=policy, sensitive={key: True}, consent_text_version=TEXT)
        self.assertEqual(apply(self.allowed, policy=policy, sensitive={'allergy': False}, revision=0),
                         use.State(3, self.basic.grants))
        self.assertEqual(apply(self.allowed, policy=policy, enabled=False), use.State(3))


class ProfileChanges(unittest.TestCase):
    def setUp(self):
        self.profile = edit(me_profile._EMPTY, preferred_name='A', help_with=['food', 'translate'],
                            needs=['vegetarian', 'allergy', 'halal', 'other'], needs_other='one')
        basic = apply(use.State(), enabled=True, consent_text_version=TEXT)
        self.allowed = apply(basic, sensitive={'allergy': True}, consent_text_version=TEXT)

    def test_basic_edit_delete_and_restore_require_fresh_parent_and_child_consent(self):
        for changes in (dict(preferred_name='B'), dict(preferred_name=None), dict(help_with=['food']),
                        dict(help_with=[]), dict(needs=['allergy', 'halal', 'other']),
                        dict(preferred_name=None, help_with=[], needs=[])):
            with self.subTest(changes=changes):
                changed = edit(self.profile, **changes)
                off = self.allowed.after_profile_change(before=self.profile, after=changed)
                self.assertEqual(off, use.State(self.allowed.revision + 1))
                restored = off.after_profile_change(before=changed, after=self.profile)
                self.assertEqual(restored, use.State(off.revision + 1))
                with self.assertRaises(use.Conflict):
                    apply(restored, revision=off.revision, enabled=True, consent_text_version=TEXT)
                fresh = apply(restored, enabled=True, consent_text_version=TEXT, now=NEXT)
                self.assertEqual(fresh.grants, {'enabled': use.Consent(NEXT, TEXT)})

    def test_equivalent_values_and_non_answer_text_do_not_change_grants_or_revision(self):
        for changes in (dict(preferred_name=' A ', help_with=['food', 'translate'], needs=sorted(SAVED)),
                        dict(birth_year_month='1990-01'), dict(needs_other='two'), dict(needs_other=None)):
            with self.subTest(changes=changes):
                updated = edit(self.profile, **changes)
                self.assertIs(self.allowed.after_profile_change(before=self.profile, after=updated), self.allowed)

    def test_delete_only_one_sensitive_need_then_withdraw_or_reverse_the_order(self):
        both = apply(self.allowed, sensitive={'halal': True}, consent_text_version=TEXT)
        deleted = edit(self.profile, needs=['vegetarian', 'halal', 'other'])
        first = both.after_profile_change(before=self.profile, after=deleted)
        self.assertEqual(first, use.State(both.revision + 1, {k: both.grants[k] for k in ('enabled', 'halal')}))
        revoke = dict(revision=0, sensitive={'allergy': False})
        self.assertIs(apply(first, saved=deleted['needs'], **revoke), first)
        reverse = apply(both, **revoke).after_profile_change(before=self.profile, after=deleted)
        self.assertEqual(reverse, use.State(first.revision + 1, first.grants))
        for state in (first, reverse):
            with self.assertRaises(use.Conflict):
                apply(state, revision=both.revision, sensitive={'allergy': True}, consent_text_version=TEXT)


class Switches(unittest.TestCase):
    def test_only_exact_on_enables_either_and_sensitive_requires_parent(self):
        for value in (None, 'off', '', '1', 'true', 'ON'):
            env = {} if value is None else {'CJ_ME_PROFILE_ANSWER': value}
            with self.subTest(value=value), patch.dict(os.environ, env, clear=True):
                self.assertIsNone(use.configured(TEXT))
                os.environ['CJ_ME_PROFILE_ANSWER_SENSITIVE'] = 'on'
                self.assertIsNone(use.configured(TEXT))
            with patch.dict(os.environ, {'CJ_ME_PROFILE_ANSWER': 'on'}, clear=True):
                if value is not None:
                    os.environ['CJ_ME_PROFILE_ANSWER_SENSITIVE'] = value
                self.assertEqual(use.configured(TEXT), use.AnswerUse(TEXT))
                os.environ['CJ_ME_PROFILE_ANSWER_SENSITIVE'] = 'on'
                self.assertEqual(use.configured(TEXT), POLICY)

    def test_no_implicit_server_consent_version(self):
        with patch.dict(os.environ, {'CJ_ME_PROFILE_ANSWER': 'on'}, clear=True):
            for version in ('', None, 'invalid version', 'x' * 65):
                with self.subTest(version=version), self.assertRaises(ValueError):
                    use.configured(version)
