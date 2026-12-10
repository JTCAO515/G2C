"""Trusted composition for context.2, opt-in by the new exploration consumer.

No old Lio factory installs this component. WP4 supplies the selected native4
consumer and its ordinary-text extraction; this stage grants no Trip/Memory write.
"""
from hashlib import sha256
import logging
from dataclasses import dataclass
import json

from cj_message.domain import Command
from cj_memory.runtime import RuntimeDenied
from cj_agent.provider import ProviderUnknown
from cj_needs.domain import InvalidInput

from .lio_exploration_factors import BY_KEY
from .lio_exploration_profile import (CONTEXT, Original, merge, parse_supported_updates,default_proposals,dropped_shapes,drop_log_key,
    decode_context, restore_context, memory_prefill, snapshot)


@dataclass(frozen=True)
class ProfileView:
    originals:tuple
    references:tuple
    profile:dict
    signature:str
    city_terms:tuple=()


class ProfileContext:
    def __init__(self, database):
        self.database = database

    def _city_terms(self,binding):
        from .lio_city import resolved_terms
        with self.database.connect(binding.scope) as db:
            rows=db.execute('SELECT e.value FROM cj_message_receipt m JOIN cj_run_record r USING(scope,run_id) '
                'JOIN cj_run_event e USING(scope,run_id) WHERE m.scope=%s AND m.conversation_id=%s AND m.generation=%s '
                "AND m.sequence<=%s AND (r.status='completed' OR m.run_id=%s) AND e.kind='effect_committed' "
                'AND e.value LIKE %s ORDER BY m.sequence DESC,e.sequence DESC LIMIT 32',
                (binding.scope,binding.conversation_id,binding.generation,binding.message_sequence,binding.run_id,
                 'lio_city_resolution.1:%')).fetchall()
        terms=set()
        try:
            for row in rows:terms.update(resolved_terms(json.loads(row[0].split(':',1)[1])))
        except (ValueError,TypeError,KeyError) as error:raise RuntimeDenied('registered city evidence unavailable') from error
        return tuple(sorted(terms))

    def capture(self, binding):
        with self.database.connect(binding.scope) as db:
            previous = db.execute('SELECT e.value FROM cj_run_event e '
                'JOIN cj_message_receipt m USING(scope,run_id) JOIN cj_run_record r USING(scope,run_id) '
                "WHERE m.scope=%s AND m.conversation_id=%s AND m.generation=%s AND m.sequence<%s "
                "AND r.status='completed' AND e.kind='effect_committed' AND e.value LIKE %s "
                'ORDER BY m.sequence DESC,e.sequence DESC LIMIT 1',
                (binding.scope,binding.conversation_id,binding.generation,binding.message_sequence,CONTEXT+'%')).fetchone()
            try:
                stored = None if previous is None else decode_context(previous[0].removeprefix(CONTEXT))
            except InvalidInput as error:
                raise RuntimeDenied('stored profile context unavailable') from error
            # The event is stored data. Restore validates its complete shape and
            # source evidence below; only use bounded identifiers to fetch anchors.
            mids = set()
            if stored is not None:
                mids = {source.message_id for fact in stored.factors
                        if fact.state in ('known','not_needed','inferred') for source in fact.sources
                        if source.kind == 'message'}
            rows = db.execute('SELECT message_id,sequence,raw_input,input_sha256,run_id '
                'FROM cj_message_receipt WHERE scope=%s AND conversation_id=%s AND generation=%s '
                'AND sequence<=%s AND (sequence>%s OR message_id=ANY(%s)) ORDER BY sequence',
                (binding.scope,binding.conversation_id,binding.generation,binding.message_sequence,
                 binding.message_sequence-8,list(mids))).fetchall()
        from cj_memory.given import mask_enabled
        if mask_enabled():stored,mids,rows=self._masked(binding,stored,mids,rows)
        originals=[];refs=[]
        for mid,sequence,original,digest,run_id in rows:
            if original is None or sha256(bytes(original)).hexdigest() != digest:
                raise RuntimeDenied('original profile message unavailable')
            command = Command.parse_original(bytes(original))
            if command.message_id != mid or command.conversation_id != binding.conversation_id:
                raise RuntimeDenied('profile original binding changed')
            if mid == binding.message_id and (sequence,run_id) != (binding.message_sequence,binding.run_id):
                raise RuntimeDenied('profile current RUN binding changed')
            originals.append(Original(mid,sequence,json.loads(command.raw)['text']))
            refs.append(dict(conversation_id=binding.conversation_id,generation=binding.generation,
                             message_id=mid,sequence=sequence,input_sha256=digest))
        if not originals or originals[-1].message_id != binding.message_id or not mids <= {o.message_id for o in originals}:
            raise RuntimeDenied('protected original profile source unavailable')
        # P-3 follow-up (#2643): the profile step hands these earlier originals to its model as text, and a stored
        # profile's fact values (derived data: a reply that saw them keeps the old rule).
        from cj_message.lio_context_given import note,note_derived
        note(getattr(binding,'run_id',None),originals=[o.message_id for o in originals if o.message_id!=binding.message_id])
        if stored is not None and stored.factors:note_derived(getattr(binding,'run_id',None))
        return tuple(originals),tuple(refs),stored

    def _masked(self,binding,stored,mids,rows):
        """#2903 (CJ_LIO_MEMORY_MASK): `(stored, mids, rows)` without the earlier originals P-3 leaves out of a model's
        input (the same `lio_memory_mask.read_mask`): erased ones (under the erasure fence, or with no stored text) and
        the origins of stopped items, left out whole with their references (a placeholder would fail the quote checks).
        A stored profile with any fact sourced from one is dropped whole (its facts are asked again; Restore checks
        the whole profile), and with it the originals only its facts had pulled in from outside the recent window.
        Unreadable: RuntimeDenied, as any other unavailable profile source."""
        earlier=[row for row in rows if row[0]!=binding.message_id]
        left={row[0]for row in earlier if row[2]is None}
        refs=[dict(conversation_id=binding.conversation_id,generation=binding.generation,message_id=mid,sequence=sequence,
                   input_sha256=digest)for mid,sequence,original,digest,_ in earlier if original is not None]
        if refs:
            from .lio_memory_mask import read_mask
            mask=read_mask(self.database,binding,refs)
            if mask is None:raise RuntimeDenied('profile memory mask unavailable')
            left|=mask.dropped|mask.masked
        if not left:return stored,mids,rows
        reset=bool(mids&left)
        if reset:stored,mids=None,set()
        kept=[row for row in rows if row[0]not in left
              and (not reset or row[0]==binding.message_id or row[1]>binding.message_sequence-8)]
        # Counts only.
        logging.getLogger('cj_usage.audit').info('LIO_PROFILE_MASKED_DROPPED run_id=%s dropped=%d stored_reset=%s',
                                                 getattr(binding,'run_id',None),len(rows)-len(kept),reset)
        return stored,mids,kept

    @staticmethod
    def memory_source(worker,binding):
        """`(run, keep)` for the profile's memory facts. CJ_LIO_MEMORY_GUARD off: the run as is. On (#2084): no run
        for an account that may not use memory, and no health or religion item. Every reader that rebuilds the
        profile (RichProfileSource._read included) must use this, or the rebuilt profile differs from the accepted one."""
        from cj_message import lio_plan_memory
        if worker.memory_run is None or not lio_plan_memory.guard_enabled():
            return worker.memory_run,None
        if not lio_plan_memory.allowed(worker,binding):
            return None,None
        from .lio_memory_preferences import sensitive
        return worker.memory_run,lambda text:not sensitive(text)

    def read(self,worker,binding):
        originals,refs,previous=self.capture(binding)
        cities=self._city_terms(binding)
        run,keep=self.memory_source(worker,binding)
        try:profile={} if previous is None else restore_context(previous,originals,run,registered_city_terms=cities,memory_keep=keep)
        except InvalidInput as error:raise RuntimeDenied('stored profile source unavailable') from error
        profile=merge(profile,(),memory_prefill(run,keep))
        encoded=json.dumps(dict(refs=refs,profile=snapshot(profile)),ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()
        return ProfileView(originals,refs,profile,sha256(encoded).hexdigest(),cities)

    def accept(self, worker, binding, state, raw_updates,*,expected=None,plan_now=False):
        """Accept one extraction, under original RUN/Memory/reference fences.

        This uses the existing effect transaction and its actual Memory hold;
        source rechecks execute inside that same transaction before the RUN event
        commits. An UNKNOWN is reconciled by the original worker, not replayed.
        """
        view=self.read(worker,binding)
        if expected is not None and expected.signature!=view.signature:
            raise RuntimeDenied('profile source changed during model preparation')
        originals,refs,profile=view.originals,view.references,view.profile
        if worker.memory_run is not None:
            # Retain erasure fences for every genuine original referenced by the
            # profile, including anchors older than the recent-message window.
            worker.memory_run = worker.history_adapter.before_model(binding,worker.memory_run,
                [dict(role='user',content=o.text) for o in originals],
                'Sourced internal planning profile data; no publication authority.',message_refs=refs)
        try:
            # JT 2026-11-25: drop only unsupported updates; a malformed packet still fails.
            updates,dropped = parse_supported_updates(raw_updates,originals,registered_city_terms=view.city_terms)
        except InvalidInput as error:
            raise ProviderUnknown('sourced profile extraction unavailable') from error
        shapes=dropped_shapes(raw_updates,originals) if dropped else {}
        for key,reason in dropped:
            # Code-owned reason strings and content-free shapes only (HK run -42 dropped
            # city/duration with no clue why); an unknown model key may contain traveler text.
            logging.getLogger('cj_usage.audit').info('LIO_PROFILE_UPDATE_DROPPED run_id=%s factor=%s reason=%s %s',
                binding.run_id,drop_log_key(key),reason,
                shapes.get(key,'shape=unavailable') if drop_log_key(key)!='unknown' else 'shape=unavailable')
        profile = merge(profile,updates,memory_prefill(*self.memory_source(worker,binding)))
        if plan_now:
            profile.update({fact.key:fact for fact in default_proposals(profile,originals[-1])})

        def check_sources(cursor):
            # This is a boundary check on mutable persisted originals, not an
            # internal type recheck. The existing RUN/Memory/reference locks are
            # held by _event until this effect commits.
            for ref in refs:
                cursor.execute('SELECT raw_input,input_sha256 FROM cj_message_receipt '
                    'WHERE scope=%s AND conversation_id=%s AND generation=%s AND message_id=%s '
                    'AND sequence=%s FOR SHARE', (binding.scope,ref['conversation_id'],ref['generation'],
                    ref['message_id'],ref['sequence']))
                current = cursor.fetchone()
                if (current is None or current[0] is None or current[1] != ref['input_sha256'] or
                        sha256(bytes(current[0])).hexdigest() != ref['input_sha256']):
                    raise RuntimeDenied('profile original source changed before publication')
        epoch=None if worker.memory_run is None else worker.memory_run.snapshot.epoch
        event = CONTEXT+json.dumps(snapshot(profile,memory_epoch=epoch),ensure_ascii=False,separators=(',',':'))
        state = worker._event(binding,state,'effect_committed',event,mutation=check_sources)
        return state,profile
