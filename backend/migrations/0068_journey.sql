-- local runtime only: #2644 (P4-c, ADR-0014, JOURNEY@1 candidate): the account-level journey ("this trip to China") and the
-- operation-based edits of its Trip. New tables only; no column is added to an existing table and no existing
-- table, function or policy is changed. The old chat chain never reads these tables.
--   cj_journey             one row per journey; at most one active per Trip scope; active -> ended only. Its
--                          Trip is 'trip-'||journey_id, set once; an adopted journey names the old Trip version
--                          it copied (the old Trip itself is never written by the new chain).
--   cj_journey_wish        places the traveler wants to see, not yet put on a day; soft removal, set once.
--   cj_trip_ops_proposal   a set of operations Lio proposed and the traveler has not decided; 30 minutes.
--   cj_trip_ops_basis      append-only: one row per committed operation action (who, which ops, which
--                          proposal, which Trip version it produced, if any).
-- The runtime role gets SELECT/INSERT and column-limited UPDATE only, never DELETE; every UPDATE is checked by
-- a trigger and TRUNCATE is refused for every role. Only the account cleanup login (cj_local_cleanup, purpose
-- 'account', the existing business/trip-authoritative hook) can delete. No SECURITY DEFINER, no new role.
-- Times are the database clock, never a caller value.

CREATE TABLE public.cj_journey (
 scope text NOT NULL REFERENCES public.cj_trip_scope(scope),
 journey_id text NOT NULL CHECK(journey_id ~ '^j-[0-9a-f]{32}$'),
 state text NOT NULL CHECK(state IN ('active','ended')),
 origin text NOT NULL CHECK(origin IN ('auto','user','adopted')),
 trip_id text,
 adopted_trip_id text,
 adopted_trip_version bigint CHECK(adopted_trip_version>0),
 created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 last_active_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 ended_at timestamptz,
 ended_reason text CHECK(ended_reason IN ('expired','new_journey','user_ended')),
 ended_action_id text CHECK(ended_action_id ~ '^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$'),
 -- The traveler action that started this journey with start_new (NULL for chat or ensure); retries find it.
 created_action_id text CHECK(created_action_id ~ '^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$'),
 -- The traveler agreed to copy the phone's arrival day, flights, hotels and canvas into this journey.
 device_import_at timestamptz,
 device_import_action_id text CHECK(device_import_action_id ~ '^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$'),
 PRIMARY KEY(scope,journey_id),
 UNIQUE(scope,trip_id),
 UNIQUE(scope,adopted_trip_id),   -- an old Trip is adopted (copied) at most once
 UNIQUE(scope,ended_action_id),
 UNIQUE(scope,created_action_id),
 FOREIGN KEY(scope,trip_id) REFERENCES public.cj_trip_record(scope,trip_id),
 FOREIGN KEY(scope,adopted_trip_id) REFERENCES public.cj_trip_record(scope,trip_id),
 CHECK(trip_id IS NULL OR trip_id='trip-'||journey_id),
 CHECK(adopted_trip_id IS NULL OR adopted_trip_id !~ '^trip-j-'),   -- a journey Trip is never an adoption source
 CHECK((origin='adopted')=(adopted_trip_id IS NOT NULL)),
 CHECK((adopted_trip_id IS NULL)=(adopted_trip_version IS NULL)),
 CHECK((state='active')=(ended_at IS NULL)),
 CHECK((state='active')=(ended_reason IS NULL)),
 CHECK((device_import_at IS NULL)=(device_import_action_id IS NULL))
);
CREATE UNIQUE INDEX cj_journey_one_active ON public.cj_journey(scope) WHERE state='active';

CREATE TABLE public.cj_journey_wish (
 scope text NOT NULL,
 journey_id text NOT NULL,
 wish_id text NOT NULL CHECK(wish_id ~ '^w-[0-9a-f]{32}$'),
 text text NOT NULL CHECK(char_length(text) BETWEEN 1 AND 200 AND text !~ '[[:cntrl:]]'),
 place bytea CHECK(place IS NULL OR octet_length(place) BETWEEN 2 AND 16384),
 note text CHECK(note IS NULL OR (char_length(note) BETWEEN 1 AND 1000)),
 origin text NOT NULL CHECK(origin IN ('lio','user')),
 added_action_id text NOT NULL CHECK(added_action_id ~ '^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$'),
 added_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 removed_at timestamptz,
 removed_action_id text CHECK(removed_action_id ~ '^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$'),
 PRIMARY KEY(scope,journey_id,wish_id),
 FOREIGN KEY(scope,journey_id) REFERENCES public.cj_journey(scope,journey_id),
 CHECK((removed_at IS NULL)=(removed_action_id IS NULL))
);

CREATE TABLE public.cj_trip_ops_proposal (
 scope text NOT NULL,
 proposal_id text NOT NULL CHECK(proposal_id ~ '^p-[0-9a-f]{32}$'),
 journey_id text NOT NULL,
 trip_id text,
 base_version bigint NOT NULL CHECK(base_version>=0),
 base_sha256 text CHECK(base_sha256 ~ '^[0-9a-f]{64}$'),
 -- NEEDS version the proposal was tried on (0 = no NEEDS yet), for audit and display only; acceptance compares
 -- the version its jc1 confirmation bound at issue time (ADR-0014 decision 5).
 base_needs_version bigint NOT NULL CHECK(base_needs_version>=0),
 ops bytea NOT NULL CHECK(octet_length(ops) BETWEEN 2 AND 262144),
 ops_sha256 text NOT NULL CHECK(ops_sha256 ~ '^[0-9a-f]{64}$'),
 diff bytea NOT NULL CHECK(octet_length(diff) BETWEEN 2 AND 262144),
 message_scope text NOT NULL CHECK(message_scope ~ '^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$'),
 run_id text NOT NULL CHECK(run_id ~ '^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$'),
 lio_action_id text NOT NULL CHECK(lio_action_id ~ '^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$'),
 status text NOT NULL CHECK(status IN ('pending','accepted','declined','expired','superseded')),
 created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 expires_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 decided_at timestamptz,
 decided_action_id text CHECK(decided_action_id ~ '^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$'),
 PRIMARY KEY(scope,proposal_id),
 UNIQUE(scope,lio_action_id),
 UNIQUE(scope,decided_action_id),
 FOREIGN KEY(scope,journey_id) REFERENCES public.cj_journey(scope,journey_id),
 FOREIGN KEY(scope,trip_id) REFERENCES public.cj_trip_record(scope,trip_id),
 -- No Trip yet: base version 0 and no hash. With a Trip: the version and content hash it was tried on.
 CHECK((trip_id IS NULL)=(base_version=0)),
 CHECK((trip_id IS NULL)=(base_sha256 IS NULL)),
 CHECK((status='pending')=(decided_at IS NULL)),
 CHECK((status IN ('accepted','declined'))=(decided_action_id IS NOT NULL))
);

CREATE TABLE public.cj_trip_ops_basis (
 scope text NOT NULL,
 action_id text NOT NULL CHECK(action_id ~ '^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$'),
 journey_id text NOT NULL,
 basis text NOT NULL CHECK(basis IN ('trip-ops-user.1','trip-ops-confirmed.1')),
 proposal_id text,
 trip_id text,
 trip_version bigint CHECK(trip_version>0),
 -- request_sha256: the canonical request (ops, chosen op ids, proposal) for same-id/different-input conflicts.
 request_sha256 text NOT NULL CHECK(request_sha256 ~ '^[0-9a-f]{64}$'),
 ops bytea NOT NULL CHECK(octet_length(ops) BETWEEN 2 AND 262144),
 ops_sha256 text NOT NULL CHECK(ops_sha256 ~ '^[0-9a-f]{64}$'),
 inverse_ops bytea CHECK(inverse_ops IS NULL OR octet_length(inverse_ops) BETWEEN 2 AND 262144),
 diff bytea NOT NULL CHECK(octet_length(diff) BETWEEN 2 AND 262144),
 committed_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 PRIMARY KEY(scope,action_id),
 UNIQUE(scope,trip_id,trip_version),
 UNIQUE(scope,proposal_id),
 FOREIGN KEY(scope,journey_id) REFERENCES public.cj_journey(scope,journey_id),
 FOREIGN KEY(scope,trip_id) REFERENCES public.cj_trip_record(scope,trip_id),
 FOREIGN KEY(scope,proposal_id) REFERENCES public.cj_trip_ops_proposal(scope,proposal_id),
 CHECK((basis='trip-ops-confirmed.1')=(proposal_id IS NOT NULL)),
 CHECK((trip_id IS NULL)=(trip_version IS NULL))
);

ALTER TABLE public.cj_journey ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.cj_journey FORCE ROW LEVEL SECURITY;
ALTER TABLE public.cj_journey_wish ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.cj_journey_wish FORCE ROW LEVEL SECURITY;
ALTER TABLE public.cj_trip_ops_proposal ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.cj_trip_ops_proposal FORCE ROW LEVEL SECURITY;
ALTER TABLE public.cj_trip_ops_basis ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.cj_trip_ops_basis FORCE ROW LEVEL SECURITY;
REVOKE ALL ON public.cj_journey,public.cj_journey_wish,public.cj_trip_ops_proposal,public.cj_trip_ops_basis FROM PUBLIC;

CREATE POLICY cj_journey_owner ON public.cj_journey TO cj_m1_runtime
 USING(scope=nullif(current_setting('cj.trip_scope',true),''))
 WITH CHECK(scope=nullif(current_setting('cj.trip_scope',true),''));
CREATE POLICY cj_journey_wish_owner ON public.cj_journey_wish TO cj_m1_runtime
 USING(scope=nullif(current_setting('cj.trip_scope',true),''))
 WITH CHECK(scope=nullif(current_setting('cj.trip_scope',true),''));
CREATE POLICY cj_trip_ops_proposal_owner ON public.cj_trip_ops_proposal TO cj_m1_runtime
 USING(scope=nullif(current_setting('cj.trip_scope',true),''))
 WITH CHECK(scope=nullif(current_setting('cj.trip_scope',true),''));
CREATE POLICY cj_trip_ops_basis_owner ON public.cj_trip_ops_basis TO cj_m1_runtime
 USING(scope=nullif(current_setting('cj.trip_scope',true),''))
 WITH CHECK(scope=nullif(current_setting('cj.trip_scope',true),''));
CREATE POLICY account_retired ON public.cj_journey AS RESTRICTIVE TO cj_m1_runtime
 USING(public.cj_account_scope_current(scope)) WITH CHECK(public.cj_account_scope_current(scope));
CREATE POLICY account_retired ON public.cj_journey_wish AS RESTRICTIVE TO cj_m1_runtime
 USING(public.cj_account_scope_current(scope)) WITH CHECK(public.cj_account_scope_current(scope));
CREATE POLICY account_retired ON public.cj_trip_ops_proposal AS RESTRICTIVE TO cj_m1_runtime
 USING(public.cj_account_scope_current(scope)) WITH CHECK(public.cj_account_scope_current(scope));
CREATE POLICY account_retired ON public.cj_trip_ops_basis AS RESTRICTIVE TO cj_m1_runtime
 USING(public.cj_account_scope_current(scope)) WITH CHECK(public.cj_account_scope_current(scope));
GRANT SELECT,INSERT ON public.cj_journey,public.cj_journey_wish,public.cj_trip_ops_proposal,public.cj_trip_ops_basis TO cj_m1_runtime;
GRANT UPDATE(state,trip_id,last_active_at,ended_at,ended_reason,ended_action_id,device_import_at,device_import_action_id)
 ON public.cj_journey TO cj_m1_runtime;
GRANT UPDATE(removed_at,removed_action_id) ON public.cj_journey_wish TO cj_m1_runtime;
GRANT UPDATE(status,decided_at,decided_action_id) ON public.cj_trip_ops_proposal TO cj_m1_runtime;

-- Account erasure only (same predicate as 0061).
CREATE POLICY cj_cleanup_owner ON public.cj_journey FOR SELECT TO cj_local_cleanup USING(scope=nullif(current_setting('cj.cleanup_scope',true),'') AND current_setting('cj.cleanup_purpose',true) IN ('account') AND EXISTS(SELECT 1 FROM public.cj_cleanup_operation o WHERE o.subject_digest=nullif(current_setting('cj.cleanup_subject',true),'') AND o.operation_id=nullif(current_setting('cj.cleanup_operation',true),'') AND o.purpose=current_setting('cj.cleanup_purpose',true) AND NOT o.blocked));
CREATE POLICY cj_cleanup_delete ON public.cj_journey FOR DELETE TO cj_local_cleanup USING(scope=nullif(current_setting('cj.cleanup_scope',true),'') AND current_setting('cj.cleanup_purpose',true) IN ('account') AND EXISTS(SELECT 1 FROM public.cj_cleanup_operation o WHERE o.subject_digest=nullif(current_setting('cj.cleanup_subject',true),'') AND o.operation_id=nullif(current_setting('cj.cleanup_operation',true),'') AND o.purpose=current_setting('cj.cleanup_purpose',true) AND NOT o.blocked));
CREATE POLICY cj_cleanup_owner ON public.cj_journey_wish FOR SELECT TO cj_local_cleanup USING(scope=nullif(current_setting('cj.cleanup_scope',true),'') AND current_setting('cj.cleanup_purpose',true) IN ('account') AND EXISTS(SELECT 1 FROM public.cj_cleanup_operation o WHERE o.subject_digest=nullif(current_setting('cj.cleanup_subject',true),'') AND o.operation_id=nullif(current_setting('cj.cleanup_operation',true),'') AND o.purpose=current_setting('cj.cleanup_purpose',true) AND NOT o.blocked));
CREATE POLICY cj_cleanup_delete ON public.cj_journey_wish FOR DELETE TO cj_local_cleanup USING(scope=nullif(current_setting('cj.cleanup_scope',true),'') AND current_setting('cj.cleanup_purpose',true) IN ('account') AND EXISTS(SELECT 1 FROM public.cj_cleanup_operation o WHERE o.subject_digest=nullif(current_setting('cj.cleanup_subject',true),'') AND o.operation_id=nullif(current_setting('cj.cleanup_operation',true),'') AND o.purpose=current_setting('cj.cleanup_purpose',true) AND NOT o.blocked));
CREATE POLICY cj_cleanup_owner ON public.cj_trip_ops_proposal FOR SELECT TO cj_local_cleanup USING(scope=nullif(current_setting('cj.cleanup_scope',true),'') AND current_setting('cj.cleanup_purpose',true) IN ('account') AND EXISTS(SELECT 1 FROM public.cj_cleanup_operation o WHERE o.subject_digest=nullif(current_setting('cj.cleanup_subject',true),'') AND o.operation_id=nullif(current_setting('cj.cleanup_operation',true),'') AND o.purpose=current_setting('cj.cleanup_purpose',true) AND NOT o.blocked));
CREATE POLICY cj_cleanup_delete ON public.cj_trip_ops_proposal FOR DELETE TO cj_local_cleanup USING(scope=nullif(current_setting('cj.cleanup_scope',true),'') AND current_setting('cj.cleanup_purpose',true) IN ('account') AND EXISTS(SELECT 1 FROM public.cj_cleanup_operation o WHERE o.subject_digest=nullif(current_setting('cj.cleanup_subject',true),'') AND o.operation_id=nullif(current_setting('cj.cleanup_operation',true),'') AND o.purpose=current_setting('cj.cleanup_purpose',true) AND NOT o.blocked));
CREATE POLICY cj_cleanup_owner ON public.cj_trip_ops_basis FOR SELECT TO cj_local_cleanup USING(scope=nullif(current_setting('cj.cleanup_scope',true),'') AND current_setting('cj.cleanup_purpose',true) IN ('account') AND EXISTS(SELECT 1 FROM public.cj_cleanup_operation o WHERE o.subject_digest=nullif(current_setting('cj.cleanup_subject',true),'') AND o.operation_id=nullif(current_setting('cj.cleanup_operation',true),'') AND o.purpose=current_setting('cj.cleanup_purpose',true) AND NOT o.blocked));
CREATE POLICY cj_cleanup_delete ON public.cj_trip_ops_basis FOR DELETE TO cj_local_cleanup USING(scope=nullif(current_setting('cj.cleanup_scope',true),'') AND current_setting('cj.cleanup_purpose',true) IN ('account') AND EXISTS(SELECT 1 FROM public.cj_cleanup_operation o WHERE o.subject_digest=nullif(current_setting('cj.cleanup_subject',true),'') AND o.operation_id=nullif(current_setting('cj.cleanup_operation',true),'') AND o.purpose=current_setting('cj.cleanup_purpose',true) AND NOT o.blocked));
GRANT SELECT,DELETE ON public.cj_journey,public.cj_journey_wish,public.cj_trip_ops_proposal,public.cj_trip_ops_basis TO cj_local_cleanup;

-- Journey: born active with database times; only an active journey changes; identity (including the adopted
-- source) never changes; the Trip link is set once; active -> ended only, with the end time from the clock;
-- last activity never goes back; the device import consent is set once with the clock time.
CREATE FUNCTION public.cj_journey_order() RETURNS trigger
 LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,pg_temp AS $$
BEGIN
    IF TG_OP='INSERT' THEN
        IF NEW.state<>'active' OR NEW.ended_action_id IS NOT NULL OR NEW.device_import_action_id IS NOT NULL THEN
            RAISE EXCEPTION USING ERRCODE='42501', MESSAGE='a journey starts active, without end or import';
        END IF;
        IF NEW.adopted_trip_id IS NOT NULL AND NOT EXISTS(SELECT 1 FROM public.cj_trip_record
                WHERE scope=NEW.scope AND trip_id=NEW.adopted_trip_id AND version=NEW.adopted_trip_version) THEN
            RAISE EXCEPTION USING ERRCODE='42501', MESSAGE='an adopted journey names the current Trip version';
        END IF;
        NEW.created_at := clock_timestamp();
        NEW.last_active_at := NEW.created_at;
        RETURN NEW;
    END IF;
    IF OLD.state<>'active' THEN
        RAISE EXCEPTION USING ERRCODE='42501', MESSAGE='an ended journey is read-only';
    END IF;
    IF NEW.scope IS DISTINCT FROM OLD.scope OR NEW.journey_id IS DISTINCT FROM OLD.journey_id
       OR NEW.origin IS DISTINCT FROM OLD.origin OR NEW.created_at IS DISTINCT FROM OLD.created_at
       OR NEW.adopted_trip_id IS DISTINCT FROM OLD.adopted_trip_id
       OR NEW.adopted_trip_version IS DISTINCT FROM OLD.adopted_trip_version
       OR NEW.created_action_id IS DISTINCT FROM OLD.created_action_id THEN
        RAISE EXCEPTION USING ERRCODE='42501', MESSAGE='journey identity is fixed';
    END IF;
    IF OLD.trip_id IS NOT NULL AND NEW.trip_id IS DISTINCT FROM OLD.trip_id THEN
        RAISE EXCEPTION USING ERRCODE='42501', MESSAGE='journey Trip link is set once';
    END IF;
    IF OLD.device_import_action_id IS NOT NULL THEN
        IF NEW.device_import_action_id IS DISTINCT FROM OLD.device_import_action_id
           OR NEW.device_import_at IS DISTINCT FROM OLD.device_import_at THEN
            RAISE EXCEPTION USING ERRCODE='42501', MESSAGE='device import consent is set once';
        END IF;
    ELSIF NEW.device_import_action_id IS NOT NULL THEN
        NEW.device_import_at := clock_timestamp();
    ELSE
        NEW.device_import_at := NULL;
    END IF;
    IF NEW.state<>'active' THEN
        IF NEW.ended_action_id IS NULL AND NEW.ended_reason='user_ended' THEN
            RAISE EXCEPTION USING ERRCODE='42501', MESSAGE='an ended journey names the action that ended it';
        END IF;
        NEW.ended_at := clock_timestamp();
    ELSIF NEW.ended_action_id IS NOT NULL THEN
        RAISE EXCEPTION USING ERRCODE='42501', MESSAGE='an active journey has no end action';
    END IF;
    NEW.last_active_at := greatest(OLD.last_active_at, clock_timestamp());
    RETURN NEW;
END;
$$;
REVOKE EXECUTE ON FUNCTION public.cj_journey_order() FROM PUBLIC;
CREATE TRIGGER cj_journey_order BEFORE INSERT OR UPDATE ON public.cj_journey
 FOR EACH ROW EXECUTE FUNCTION public.cj_journey_order();

-- Wish: added to an active journey with the clock time; removed once, while the journey is active.
CREATE FUNCTION public.cj_journey_wish_order() RETURNS trigger
 LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,pg_temp AS $$
BEGIN
    IF NOT EXISTS(SELECT 1 FROM public.cj_journey
                   WHERE scope=NEW.scope AND journey_id=NEW.journey_id AND state='active') THEN
        RAISE EXCEPTION USING ERRCODE='42501', MESSAGE='wishes change only in an active journey';
    END IF;
    IF TG_OP='INSERT' THEN
        IF NEW.removed_action_id IS NOT NULL THEN
            RAISE EXCEPTION USING ERRCODE='42501', MESSAGE='a wish starts present';
        END IF;
        NEW.added_at := clock_timestamp();
        RETURN NEW;
    END IF;
    IF OLD.removed_action_id IS NOT NULL OR NEW.removed_action_id IS NULL
       OR (NEW.scope, NEW.journey_id, NEW.wish_id, NEW.text, NEW.place, NEW.note, NEW.origin, NEW.added_action_id, NEW.added_at)
          IS DISTINCT FROM (OLD.scope, OLD.journey_id, OLD.wish_id, OLD.text, OLD.place, OLD.note, OLD.origin, OLD.added_action_id, OLD.added_at) THEN
        RAISE EXCEPTION USING ERRCODE='42501', MESSAGE='a wish is only removed, once';
    END IF;
    NEW.removed_at := clock_timestamp();
    RETURN NEW;
END;
$$;
REVOKE EXECUTE ON FUNCTION public.cj_journey_wish_order() FROM PUBLIC;
CREATE TRIGGER cj_journey_wish_order BEFORE INSERT OR UPDATE ON public.cj_journey_wish
 FOR EACH ROW EXECUTE FUNCTION public.cj_journey_wish_order();

-- Proposal: made pending for an active journey, for its Trip (if any), valid 30 minutes from the clock time;
-- decided once; accepted only before it expires.
CREATE FUNCTION public.cj_trip_ops_proposal_order() RETURNS trigger
 LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,pg_temp AS $$
BEGIN
    IF TG_OP='INSERT' THEN
        IF NEW.status<>'pending' OR NOT EXISTS(SELECT 1 FROM public.cj_journey
                WHERE scope=NEW.scope AND journey_id=NEW.journey_id AND state='active'
                  AND trip_id IS NOT DISTINCT FROM NEW.trip_id) THEN
            RAISE EXCEPTION USING ERRCODE='42501', MESSAGE='a proposal starts pending, for the active journey and its Trip';
        END IF;
        NEW.created_at := clock_timestamp();
        NEW.expires_at := NEW.created_at + interval '30 minutes';
        RETURN NEW;
    END IF;
    IF OLD.status<>'pending' OR NEW.status='pending'
       OR (NEW.scope, NEW.proposal_id, NEW.journey_id, NEW.trip_id, NEW.base_version, NEW.base_sha256, NEW.ops, NEW.ops_sha256,
           NEW.diff, NEW.message_scope, NEW.run_id, NEW.lio_action_id, NEW.created_at, NEW.expires_at)
          IS DISTINCT FROM (OLD.scope, OLD.proposal_id, OLD.journey_id, OLD.trip_id, OLD.base_version, OLD.base_sha256, OLD.ops, OLD.ops_sha256,
           OLD.diff, OLD.message_scope, OLD.run_id, OLD.lio_action_id, OLD.created_at, OLD.expires_at) THEN
        RAISE EXCEPTION USING ERRCODE='42501', MESSAGE='a proposal is decided once';
    END IF;
    NEW.decided_at := clock_timestamp();
    IF NEW.status='accepted' AND NOT EXISTS(SELECT 1 FROM public.cj_journey
            WHERE scope=NEW.scope AND journey_id=NEW.journey_id AND state='active') THEN
        RAISE EXCEPTION USING ERRCODE='42501', MESSAGE='a proposal is accepted only while its journey is active';
    END IF;
    IF NEW.status='accepted' AND NEW.decided_at>=OLD.expires_at THEN
        RAISE EXCEPTION USING ERRCODE='42501', MESSAGE='an expired proposal cannot be accepted';
    END IF;
    RETURN NEW;
END;
$$;
REVOKE EXECUTE ON FUNCTION public.cj_trip_ops_proposal_order() FROM PUBLIC;
CREATE TRIGGER cj_trip_ops_proposal_order BEFORE INSERT OR UPDATE ON public.cj_trip_ops_proposal
 FOR EACH ROW EXECUTE FUNCTION public.cj_trip_ops_proposal_order();

-- Basis: written in the same transaction as the commit, for the active journey. With a Trip version: that
-- version is current, belongs to the journey, and was committed by this action's own accepted receipt. With a
-- proposal: it belongs to the journey and was accepted by this same action.
CREATE FUNCTION public.cj_trip_ops_basis_order() RETURNS trigger
 LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,pg_temp AS $$
BEGIN
    IF NOT EXISTS(SELECT 1 FROM public.cj_journey
                   WHERE scope=NEW.scope AND journey_id=NEW.journey_id AND state='active'
                     AND (NEW.trip_id IS NULL OR trip_id=NEW.trip_id)) THEN
        RAISE EXCEPTION USING ERRCODE='42501', MESSAGE='operations basis only for the active journey and its Trip';
    END IF;
    IF NEW.trip_id IS NOT NULL AND (
           NOT EXISTS(SELECT 1 FROM public.cj_trip_record
                       WHERE scope=NEW.scope AND trip_id=NEW.trip_id AND version=NEW.trip_version)
        OR NOT EXISTS(SELECT 1 FROM public.cj_trip_receipt
                       WHERE scope=NEW.scope AND action_id=NEW.action_id AND kind='accept'
                         AND trip_id=NEW.trip_id AND committed_version=NEW.trip_version)) THEN
        RAISE EXCEPTION USING ERRCODE='42501', MESSAGE='operations basis only for the version its own receipt committed';
    END IF;
    IF NEW.proposal_id IS NOT NULL AND NOT EXISTS(SELECT 1 FROM public.cj_trip_ops_proposal
            WHERE scope=NEW.scope AND proposal_id=NEW.proposal_id AND journey_id=NEW.journey_id
              AND status='accepted' AND decided_action_id=NEW.action_id) THEN
        RAISE EXCEPTION USING ERRCODE='42501', MESSAGE='confirmed operations only for the proposal this action accepted';
    END IF;
    NEW.committed_at := clock_timestamp();
    RETURN NEW;
END;
$$;
REVOKE EXECUTE ON FUNCTION public.cj_trip_ops_basis_order() FROM PUBLIC;
CREATE TRIGGER cj_trip_ops_basis_order BEFORE INSERT ON public.cj_trip_ops_basis
 FOR EACH ROW EXECUTE FUNCTION public.cj_trip_ops_basis_order();

CREATE FUNCTION public.cj_journey_append_only() RETURNS trigger
 LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,pg_temp AS $$
BEGIN
    RAISE EXCEPTION USING ERRCODE='42501', MESSAGE='journey records are not truncated and the operations basis is append-only';
END;
$$;
REVOKE EXECUTE ON FUNCTION public.cj_journey_append_only() FROM PUBLIC;
CREATE TRIGGER cj_trip_ops_basis_no_update BEFORE UPDATE ON public.cj_trip_ops_basis
 FOR EACH ROW EXECUTE FUNCTION public.cj_journey_append_only();
CREATE TRIGGER cj_trip_ops_basis_no_truncate BEFORE TRUNCATE ON public.cj_trip_ops_basis
 FOR EACH STATEMENT EXECUTE FUNCTION public.cj_journey_append_only();
CREATE TRIGGER cj_trip_ops_proposal_no_truncate BEFORE TRUNCATE ON public.cj_trip_ops_proposal
 FOR EACH STATEMENT EXECUTE FUNCTION public.cj_journey_append_only();
CREATE TRIGGER cj_journey_wish_no_truncate BEFORE TRUNCATE ON public.cj_journey_wish
 FOR EACH STATEMENT EXECUTE FUNCTION public.cj_journey_append_only();
CREATE TRIGGER cj_journey_no_truncate BEFORE TRUNCATE ON public.cj_journey
 FOR EACH STATEMENT EXECUTE FUNCTION public.cj_journey_append_only();
