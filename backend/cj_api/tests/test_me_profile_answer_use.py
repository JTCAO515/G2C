"""#3376: profile answer-use requests, receipts and the three public states. No database or model."""
from datetime import datetime, timezone
import json
import os
import unittest
from unittest.mock import patch

from cj_api import me_profile_answer_use as use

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
