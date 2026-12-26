"""Compose Lio candidates with the host's existing synthetic Memory policy."""
from dataclasses import replace
from datetime import datetime, timezone
from hashlib import sha256
import json
import logging
from types import MappingProxyType, SimpleNamespace

from psycopg import Error as DatabaseError

from cj_agent.provider import ProviderFailed, ProviderUnknown
from cj_memory.domain import CommitUnknown as MemoryCommitUnknown
from cj_memory.local import LocalMemoryProfile
from cj_memory.postgres import Repository
from cj_memory_jobs.codec import Conflict, Unavailable
from cj_memory_jobs.collection import CollectionService
from cj_memory_jobs.extraction import (CollectionPolicy, CollectionUnavailable, InvalidExtraction,
                                       _model_value, _value_entries)
from cj_memory_jobs.lio_candidates import LioCandidates
from cj_memory_jobs.model_v2 import OUTPUT_VERSION
from cj_memory_jobs.postgres import encode
from cj_memory_jobs.publication_result import is_demo_candidate
from cj_memory_jobs.service import OperationWithheld
from cj_message.domain import CommitUnknown as MessageCommitUnknown, Unavailable as MessageUnavailable
from cj_message.source import SourceQuery
from cj_strict_json import reject_duplicates
from cj_usage.background_exit import ModelInput
from cj_usage.metered_exit import BudgetExceeded, BudgetUnknown
from .lio_memory_preferences import (PREFERENCE_SLOTS, allows_pilot_preference_write,
                                     explicit_pilot_preferences)
from .lio_memory_v3 import allows


_LOGGER = logging.getLogger(__name__)


class _PilotMemoryProfile(LocalMemoryProfile):
    def content_allowed(self, command, original):
        return (super().content_allowed(command, original)
                and allows_pilot_preference_write(command))


def unwrapped_memory_profiles(configuration):
    """Return subjects whose typed memory profile is not wrapped by the write gate."""
    return frozenset(
        subject for subject, profile in configuration.collection.profiles.items()
        if type(profile) is not _PilotMemoryProfile
    )


def require_pilot_write_configuration(configuration):
    """Fail closed unless every typed memory profile enforces the write gate."""
    unwrapped = unwrapped_memory_profiles(configuration)
    if unwrapped:
        raise ValueError('unwrapped_typed_memory_profiles:%d' % len(unwrapped))
    return configuration


def pilot_write_configuration(configuration, subjects=None):
    profiles = dict(configuration.collection.profiles)
    if subjects is not None:
        for subject in subjects:
            if subject not in profiles:
                raise KeyError(subject)
    for subject, profile in tuple(profiles.items()):
        if type(profile) is not _PilotMemoryProfile:
            profiles[subject] = _PilotMemoryProfile(profile.subjects, profile.slots, profile.extents,
                                                    profile.context_ids, profile.expires_at)
    collection = replace(configuration.collection, profiles=MappingProxyType(profiles))
    return require_pilot_write_configuration(replace(configuration, collection=collection))


def lio_candidates(database, boundary, subjects, configuration, *, scope=None, scopes=None,
                   roster_check=None, template_subject=None):
    def _admitted_subject(subject):
        return subject in subjects or (roster_check is not None and bool(roster_check(subject)))

    def _profile_subject(subject):
        if subject in configuration.collection.profiles:
            return subject
        if template_subject is not None and template_subject in configuration.collection.profiles:
            return template_subject
        return subject

    def repository(principal, scope):
        if not _admitted_subject(principal.subject):
            raise Unavailable('Lio memory owner unavailable')
        return Repository(lambda: database.connect(scope), scope, typed_context=True,
                          transaction_binder=lambda connection, cursor: connection.bind_scope(cursor))

    def collection(principal):
        key = _profile_subject(principal.subject)
        profile = configuration.collection.profiles.get(key)
        if profile is None:
            raise Unavailable('Lio memory collection unavailable')
        allowed_subjects = profile.subjects & {'self'}
        slots = frozenset(name for name, slot in profile.slots.items()
                          if name in PREFERENCE_SLOTS and slot.collection_allowed and slot.kind == 'preference')
        if not allowed_subjects or not slots or 'long_term' not in profile.extents or profile.expires_at <= datetime.now(timezone.utc):
            raise Unavailable('Lio memory collection unavailable')

        def allowed(entry):
            return entry.extent == 'long_term'

        # This channel produces candidates only. An explicit action is the sole
        # authority for promoting an item, even when the quote is verbatim.
        extraction = CollectionPolicy(allowed_subjects, slots, 4, 500, allowed, lambda entry, rows: False)
        return extraction, configuration.policy(key), lambda entry: (None, None)

    service = CollectionService(boundary, repository, collection)

    def titles(read_scope, item_ids):
        # #2001 (M-3): read-only, in the account's own scope; the timeline reader asks for the titles of the memories an
        # answer used, and gets back only those that are still active with a valid source (`cj_memory.titles`).
        # #2077: the same roster as `repository()` above. This reader is built for the one scope whose memory configuration
        # the roster admitted (`scope`); a read for any other scope, or from a reader built without one, is refused.
        # #2519: the API's one reader serves every account's timeline, so it is built with the set of scopes its roster
        # admits (`scopes`) and reads only a scope in that set. `read_scope` is the scope the server issued for the request
        # (the history context), never a value from the request. Built with neither, it still reads nothing.
        if scope is not None:
            if scopes is not None or read_scope != scope:
                return {}
        elif scopes is None or (read_scope not in scopes and not (
                roster_check is not None and bool(roster_check(read_scope.rpartition(':')[2])))):
            return {}
        from cj_memory.titles import memory_titles
        return memory_titles(Repository(lambda: database.connect(read_scope), read_scope, typed_context=True,
                                        transaction_binder=lambda connection, cursor: connection.bind_scope(cursor)), item_ids)

    service.titles = titles
    return LioCandidates(service, subjects, original_allows=allows, roster_check=roster_check)


def _local_preference_result(payload):
    (_, content), = payload.messages
    data = json.loads(content)
    source, = data['messages']
    preferences = explicit_pilot_preferences(source['text'], data['slots'], max_entries=data['max_entries'])
    if preferences is None:
        return None
    if any(len(statement.encode('utf-8')) > data['max_text_bytes'] for _, statement in preferences):
        return None
    return encode(dict(version=OUTPUT_VERSION, entries=[dict(subject='self', slot=slot,
        kind='preference', text=statement, extent='long_term', occurred_at='date unknown',
        evidence=[dict(ref=source['ref'], quote=statement)]) for slot, statement in preferences]))


class LioMemoryExtraction:
    """One separately metered extraction on the admitted original Lio RUN."""

    def __init__(self, database, candidates, credential):
        self.database = database
        self.candidates = candidates
        self.credential = credential

    def _consented(self, scope):
        # #3019: a formal sign-in pool account while CJ_SIGNIN_POOL_MEMORY_OFF is on takes the not-consented path
        # everywhere (no suggestion prepared or published, no Memory in a plan); off, this reads nothing.
        from .signin_pool_memory import memory_off
        if memory_off(scope):
            return False
        from .lio_memory_consent import ConsentStore, consent_required
        return not consent_required() or ConsentStore(self.database).granted(scope)

    def plan_memory_allowed(self, scope):
        """False while the consent switch is on and the account is not granted (never chosen, or withdrawn); a read that
        cannot be done is no. Asked by a planning reply before it hands remembered preferences to the model (#2010)."""
        return self._consented(scope)

    def plan_memory_state(self, scope):
        """`plan_memory_allowed`, but None when the consent record cannot be read (#2626: the answer is then not told
        that memory is off; it still gets no memory). A formal sign-in pool account (#3019) is False."""
        from .signin_pool_memory import memory_off
        if memory_off(scope):
            return False
        from .lio_memory_consent import ConsentStore, consent_required
        if not consent_required():
            return True
        try:
            return ConsentStore(self.database).current(scope)['state'] == 'granted'
        except Exception as error:
            # The same warning `ConsentStore.granted` writes, so an unreadable record still shows in the log.
            logging.getLogger('cj_api.lio_memory_consent').warning('lio_memory_consent_unreadable error=%s', type(error).__name__)
            return None

    def consent_prompt(self, binding, question):
        """The marker effect for a first-time consent prompt (#1999), or None; see `lio_memory_prompt`. Never for a formal
        sign-in pool account while CJ_SIGNIN_POOL_MEMORY_OFF is on (#3019): it could not grant."""
        from .signin_pool_memory import memory_off
        if memory_off(binding.scope):
            return None
        from .lio_memory_consent import ConsentStore
        from .lio_memory_prompt import effect
        return effect(question, ConsentStore(self.database), binding.scope)

    def earlier_originals(self, binding):
        """R-0 (#2660): the traveler's own earlier texts in this conversation, oldest first, with no turn window (a pause
        lasts the whole conversation; every Lio wire version is stored under LIO_VERSION). Erased messages are left
        out; a stored original that does not match its receipt raises, and the caller then treats it as paused."""
        from cj_message.demo_dialogue import LIO_VERSION
        from cj_message.domain import Command
        with self.database.connect(binding.scope) as db:
            rows = db.execute('SELECT message_id,raw_input,input_sha256 FROM cj_message_receipt '
                              'WHERE scope=%s AND conversation_id=%s AND generation=%s AND sequence<%s '
                              'AND demo_dialogue_protocol=%s ORDER BY sequence',
                              (binding.scope, binding.conversation_id, binding.generation, binding.message_sequence,
                               LIO_VERSION)).fetchall()
        texts = []
        for mid, raw, digest in rows:
            if raw is None:
                continue
            command = Command.parse_original(bytes(raw))
            if (command.conversation_id != binding.conversation_id or command.message_id != mid
                    or sha256(command.raw).hexdigest() != digest):
                raise MessageUnavailable('earlier original differs')
            texts.append(json.loads(command.raw)['text'])
        return tuple(texts)

    def extract(self, worker, binding):
        return self.extract_outcome(worker, binding)[0]

    def extract_outcome(self, worker, binding):
        """`(publish, outcome)`: `extract`'s publish step (or None), and what this turn's extraction came to, known
        before the answer completes (R-0 #2660 says it instead of guessing): 'paused', 'not_granted', 'gated', 'held' (nothing
        prepared, or the model step failed), 'none' (no entry), 'rejected' (entries, none of which can become a
        suggestion) or 'candidate' (at least one entry passes the same rules the publication applies; publishing can
        still fail after the answer). `extract` is this with the outcome dropped: the same reads, calls and writes."""
        # R-0 (#2660): the traveler said "don't remember this" earlier in this conversation (only ever set with
        # CJ_LIO_MEMORY_COMMANDS on, by `lio_memory_command_run`): nothing is read, prepared or called.
        if getattr(worker, 'lio_memory_paused', None) == binding.run_id:
            logging.getLogger('cj_usage.audit').info('LIO_MEMORY_EXTRACT_PAUSED run_id=%s', binding.run_id)
            return None, 'paused'
        # #1970: no consent record, or a withdrawal, means nothing is prepared, no model is called and
        # no suggestion is written. Off (the default) this reads nothing.
        if not self._consented(binding.scope):
            _record_hold('consent', Unavailable('memory consent not granted'))
            return None, 'not_granted'
        # Read original text at most once for all pre-enqueue privacy/gate/v3 checks.
        loaded = _read_original_text(worker, binding)
        # NEW-006 pre-enqueue privacy filter: regardless of MODEL_V3 / EXTRACT_GATE switches, block
        # sensitive health/faith, identifier/email PII, erasure/pause commands, and untrusted OCR
        # turns before they can enter cj_memory_history_job.batch or reach any model.
        if _extract_privacy_withheld(worker, binding, loaded=loaded):
            logging.getLogger('cj_usage.audit').info('LIO_MEMORY_EXTRACT_GATED run_id=%s', binding.run_id)
            return None, 'gated'
        # CJ_LIO_MEMORY_EXTRACT_GATE (`lio_memory_gate`): for a listed account, a turn with no preference cue is held
        # the same way, before anything is prepared, any model is called or anything is written. Off (the default)
        # only the always-on privacy pre-filter above runs; the text never reaches the log.
        if _extract_gated(worker, binding, loaded=loaded):
            logging.getLogger('cj_usage.audit').info('LIO_MEMORY_EXTRACT_GATED run_id=%s', binding.run_id)
            return None, 'gated'
        # CJ_LIO_MEMORY_MODEL_V3 (#2666): a private turn, or one with an id or card number, is not enqueued at all; an
        # original that cannot be read is not enqueued either. Same outcome and log line as the gate above, so the log
        # does not say which turns were private.
        if _extract_withheld(worker, binding, loaded=loaded):
            logging.getLogger('cj_usage.audit').info('LIO_MEMORY_EXTRACT_GATED run_id=%s', binding.run_id)
            return None, 'gated'
        token = self.credential()
        coordinates = dict(message_id=binding.message_id, run_id=binding.run_id)
        options = dict(**coordinates, max_payload_bytes=32768)
        try:
            original = json.loads(self.candidates.prepare(token, **options))
        except (Conflict, Unavailable, OperationWithheld, MemoryCommitUnknown, MessageCommitUnknown, DatabaseError) as error:
            _record_hold('prepare', error)
            return None, 'held'
        prepared = original['prepared_input_utf8']
        if prepared is None:
            # A consumed or uncertain original never yields model bytes again.
            return None, 'held'
        prepared = prepared.encode('utf-8')
        digest = sha256(prepared).hexdigest()
        job, attempt = original['job_id'], original['attempt_id']
        source = SourceQuery(**original['source'])

        def hold(target):
            try:
                self._owned(token, lambda context: self.candidates.transition_original_in_context(
                    context, token, job, attempt, target, **coordinates))
            except (Conflict, Unavailable, OperationWithheld, MemoryCommitUnknown, MessageCommitUnknown, DatabaseError) as error:
                _record_hold('metadata', error)

        def source_bytes(context):
            policy = self.candidates.processing_policy(context, token, job, attempt, prepared, digest, **options)
            return context.with_enabled_source(source, policy, lambda snapshot: policy.with_input(snapshot, bytes))

        try:
            actual = self._owned(token, source_bytes)
            payload = ModelInput.parse(actual)
            if _payload_withheld(payload):
                logging.getLogger('cj_usage.audit').info('LIO_MEMORY_EXTRACT_GATED run_id=%s', binding.run_id)
                hold('cancelled')
                return None, 'gated'
            # A uniquely supported explicit statement already provides its own
            # exact value and evidence. It needs no external extraction call.
            output = _local_preference_result(payload)
            if output is None:
                messages = [dict(role=role, content=content) for role, content in payload.messages]
                output = ''.join(worker._registered_stream(binding, 'memory.lio_extract.0', 'memory.lio_extract.1',
                                                            (messages, payload.system, worker.provider))).encode('utf-8')
            deadline = worker.budget_exit.prepare_publication(binding)
        except (BudgetExceeded, ProviderFailed) as error:
            _record_hold('model', error)
            hold('failed')
            from .real_services import ModelMaskFailed
            if isinstance(error, ModelMaskFailed):
                raise
            return None, 'held'
        except (ProviderUnknown, BudgetUnknown, Unavailable, Conflict, OperationWithheld,
                MemoryCommitUnknown, MessageCommitUnknown, DatabaseError) as error:
            _record_hold('model', error)
            hold('unknown')
            return None, 'held'

        def publish():
            # A withdrawal while the suggestion was being prepared: publish nothing.
            if not self._consented(binding.scope):
                _record_hold('consent', Unavailable('memory consent withdrawn'))
                hold('failed')
                return
            # Completing the answer uses its original Memory snapshot. Candidate
            # writes advance the Memory epoch and therefore happen after that check.
            def check_answer():
                (answer, _), = self.database.run_repository(binding.scope).lio_timeline((binding,))
                if answer is None or answer.status != 'completed':
                    raise Conflict('original Lio answer was not completed')
                deadline()

            def write(context):
                policy = self.candidates.publication_policy(context, token, job, attempt, prepared, digest,
                    output, sha256(output).hexdigest(), before_commit=check_answer, **options)
                return context.with_enabled_source(source, policy, policy.apply_original_result)

            try:
                self._owned(token, write)
            except (BudgetExceeded, InvalidExtraction, CollectionUnavailable, Conflict, Unavailable,
                    OperationWithheld, MemoryCommitUnknown, MessageCommitUnknown, DatabaseError) as error:
                _record_hold('publication', error)
                try:
                    receipt = self._owned(token, lambda context: self.candidates.query_publication_in_context(
                        context, token, job, attempt, **coordinates))
                except (Conflict, Unavailable, OperationWithheld, MemoryCommitUnknown, MessageCommitUnknown, DatabaseError) as read_error:
                    _record_hold('receipt', read_error)
                    return
                if receipt == b'null':
                    hold('unknown')

        return publish, _outcome(payload, output)

    def _owned(self, token, operation):
        return self.candidates.collection.boundary.with_history_context(token, operation)


def _outcome(payload, output):
    """'none', 'rejected' or 'candidate' for the model output: an entry counts only when the publication would accept
    it (subject self, a pilot preference slot, `allows` against the original turn). Under CJ_LIO_MEMORY_MODEL_V3=on,
    reuses `extraction._model_value`, `extraction._value_entries`, and `is_demo_candidate` to mirror
    `lio_candidates._Result._entries` and `model_v2`: rejects duplicate JSON keys, non-list `entries`, invalid or
    duplicate evidence refs, duplicate `(subject, slot, extent)`, out-of-range bounds, non-`bytes` output, case
    mismatches, non-demo candidates, storable source text violations, and any failing entry in the batch. Never raises."""
    try:
        from .lio_memory_v3 import enabled as v3_enabled, turn_may_be_stored
        v3_on = v3_enabled()
        (_, content), = payload.messages
        if not v3_on:
            data = json.loads(content)
            source, = data['messages']
            entries = json.loads(output)['entries']
            if type(entries) is not list or not entries:
                return 'none'
            for entry in entries:
                evidence = tuple(SimpleNamespace(quote=e['quote']) for e in entry['evidence'])
                command = SimpleNamespace(slot=entry['slot'], kind=entry['kind'], text=entry['text'], evidence=evidence)
                if (entry['subject'] == 'self' and command.slot in data['slots'] and command.slot in PREFERENCE_SLOTS
                        and allows(command, source['text'])):
                    return 'candidate'
            return 'rejected'
        data = json.loads(content, object_pairs_hook=reject_duplicates(ValueError, 'duplicate payload field'))
        if type(data) is not dict or type(data['slots']) is not list:
            return 'rejected'
        max_entries, max_text_bytes = data['max_entries'], data['max_text_bytes']
        if (type(max_entries) is not int or not 1 <= max_entries <= 100
                or type(max_text_bytes) is not int or not 1 <= max_text_bytes <= 4096):
            return 'rejected'
        source, = data['messages']
        if type(source) is not dict or type(source['ref']) is not str or type(source['text']) is not str:
            return 'rejected'
        if not turn_may_be_stored(source['text']):
            return 'rejected'
        parsed = _model_value(output)
        if (type(parsed) is not dict or set(parsed) != {'version', 'entries'}
                or parsed['version'] != OUTPUT_VERSION or type(parsed['entries']) is not list):
            return 'rejected'
        if not parsed['entries']:
            return 'none'
        ref_id = source['ref']
        translated_entries = []
        for item in parsed['entries']:
            if type(item) is not dict or type(item.get('evidence')) is not list:
                return 'rejected'
            evidence = []
            for ref in item['evidence']:
                if (type(ref) is not dict or set(ref) != {'ref', 'quote'}
                        or type(ref['ref']) is not str or ref['ref'] != ref_id):
                    return 'rejected'
                evidence.append(dict(message_id=ref_id, quote=ref['quote']))
            translated_entries.append(dict(item, evidence=evidence))
        translated = dict(version='MEMORY-EXTRACT@1', entries=translated_entries)
        slots = set(data['slots'])

        def selector(subject, slot):
            if subject != 'self' or slot not in slots or slot not in PREFERENCE_SLOTS:
                raise CollectionUnavailable('canonical collection scope unavailable')

        message = SimpleNamespace(receipt=SimpleNamespace(message_id=ref_id), text=source['text'])
        entries = tuple(_value_entries(translated, (message,), max_entries, max_text_bytes, selector))
        if any(not is_demo_candidate(entry) or not allows(entry, source['text']) for entry in entries):
            return 'rejected'
        return 'candidate'
    except Exception:
        return 'rejected'


def _read_original_text(worker, binding):
    """Read the original message text at most once for pre-enqueue privacy/gate/v3 checks."""
    messages = getattr(worker, 'messages', None)
    if messages is None or not hasattr(messages, 'query'):
        return False, None, AttributeError('messages.query unavailable')
    try:
        text = json.loads(messages.query(binding.message_id).raw)['text']
    except (AttributeError, KeyError, TypeError, ValueError, MessageUnavailable, Conflict, Unavailable,
            OperationWithheld, MemoryCommitUnknown, MessageCommitUnknown, DatabaseError) as error:
        return False, None, error
    if not isinstance(text, str):
        return False, None, TypeError('original text missing')
    return True, text, None


def _extract_gated(worker, binding, *, loaded=None):
    """True only while the gate is on for this account and the original message has no preference cue. A message that
    cannot be read is never gated: the existing path then runs exactly as before."""
    from .lio_memory_gate import gate_for, has_preference_cue
    if not gate_for(getattr(binding, 'scope', None)):
        return False
    ok, text, error = _read_original_text(worker, binding) if loaded is None else loaded
    if not ok:
        logging.getLogger('cj_usage.audit').info('LIO_MEMORY_EXTRACT_GATE_UNREAD run_id=%s error=%s',
                                                 binding.run_id, type(error).__name__)
        return False
    return not has_preference_cue(text)


def _extract_privacy_withheld(worker, binding, *, loaded=None):
    """Always-on pre-enqueue privacy filter (NEW-006): skips sensitive/PII/erasure/untrusted-OCR turns
    before prepare() writes cj_memory_history_job.batch, regardless of CJ_LIO_MEMORY_MODEL_V3."""
    from .lio_memory_gate import should_skip_extract_for_privacy
    ok, text, _ = _read_original_text(worker, binding) if loaded is None else loaded
    if not ok:
        return False
    skip, _ = should_skip_extract_for_privacy(text)
    return skip


def _payload_withheld(payload):
    """True when the prepared source text fails the always-on privacy filter (NEW-006) or, while
    CJ_LIO_MEMORY_MODEL_V3 is on, fails strict duplicate-key/turn_may_be_stored checks."""
    from .lio_memory_gate import should_skip_extract_for_privacy
    from .lio_memory_v3 import enabled, turn_may_be_stored
    v3_on = enabled()
    try:
        (_, content), = payload.messages
        if v3_on:
            parsed = json.loads(content, object_pairs_hook=reject_duplicates(ValueError, 'duplicate payload field'))
        else:
            parsed = json.loads(content)
        source, = parsed['messages']
        text = source['text']
    except (AttributeError, KeyError, TypeError, ValueError, RecursionError):
        return True if v3_on else False
    if should_skip_extract_for_privacy(text)[0]:
        return True
    if not v3_on:
        return False
    return not turn_may_be_stored(text)


def _extract_withheld(worker, binding, *, loaded=None):
    """True only while CJ_LIO_MEMORY_MODEL_V3 is on and the original turn may not be copied into an extraction job."""
    from .lio_memory_v3 import enabled, turn_may_be_stored
    if not enabled():
        return False
    ok, text, _ = _read_original_text(worker, binding) if loaded is None else loaded
    if not ok:
        return True
    return not turn_may_be_stored(text)


def _record_hold(stage, error):
    _LOGGER.warning('lio_memory_withheld stage=%s error=%s', stage, type(error).__name__)
