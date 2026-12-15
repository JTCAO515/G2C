-- local runtime only: #2665, ADR-0015 and ADR-0016. One transaction with the ledger.
-- Preflight counts and configuration review are separate prerequisites. Never backfill
-- from the partial view of a runtime or cleanup login.
-- Lock the two scope tables first, in the order runtime transactions take them (scope, then item): the new tables'
-- foreign keys would otherwise upgrade a weaker lock after the item locks and could deadlock with a running write.
LOCK TABLE public.cj_message_scope, public.cj_memory_scope, public.cj_memory_item, public.cj_memory_history_origin,
 public.cj_memory_erasure_manifest IN ACCESS EXCLUSIVE MODE;
DO $$ BEGIN
 IF row_security_active('public.cj_memory_item') OR row_security_active('public.cj_memory_erasure_manifest') THEN
  RAISE EXCEPTION '0071 requires complete migration visibility';
 END IF;
END $$;

ALTER TABLE public.cj_memory_item
 ADD COLUMN command_schema smallint,
 ADD COLUMN provenance text CHECK(provenance IN ('stated','confirmed_inference','unconfirmed_inference')),
 ADD COLUMN tier text NOT NULL DEFAULT 'general',
 ADD COLUMN trip_class text CHECK(trip_class IN ('companion','diet','mobility')),
 ADD COLUMN superseded_by_sha256 text CHECK(superseded_by_sha256 ~ '^[0-9a-f]{64}$'),
 ADD COLUMN state_changed_at timestamptz,
 ADD COLUMN expires_at timestamptz,
 ADD COLUMN reviewed_at timestamptz,
 ADD COLUMN duration text GENERATED ALWAYS AS
  (CASE WHEN extent='long_term' THEN 'long_term'
        WHEN context_kind IN ('day','journey') THEN context_kind ELSE 'legacy_current' END) STORED,
 DROP CONSTRAINT cj_memory_item_status_check,
 DROP CONSTRAINT cj_memory_context_kind_check;

ALTER TABLE public.cj_memory_item
 ADD CONSTRAINT cj_memory_item_status_check CHECK(
  status IN ('active','candidate','disabled','withdrawn','superseded','expired','archived')),
 ADD CONSTRAINT cj_memory_context_kind_check CHECK(
  context_kind='legacy' OR (extent='current' AND (
   context_kind='travel' OR (context_kind='journey' AND context_id ~ '^j-[0-9a-f]{32}$')
   OR (context_kind='day' AND context_id ~ '^j-[0-9a-f]{32}/[0-9]{4}-[0-9]{2}-[0-9]{2}$'
       AND pg_input_is_valid(split_part(context_id,'/',2),'date'))))),
 ADD CONSTRAINT cj_memory_subject CHECK(subject IN ('self','party') OR
  subject ~ '^companion:(spouse|partner|child|parent|grandparent|sibling|friend|colleague|other)$'),
 ADD CONSTRAINT cj_memory_command_shape CHECK((
  (command_schema IS NULL AND tier='general' AND trip_class IS NULL AND context_kind IN ('legacy','travel'))
  OR (command_schema=2 AND tier='general' AND trip_class IS NULL AND provenance IS NOT NULL
      AND duration IN ('day','journey'))
  OR (command_schema=3 AND tier='trip_info' AND trip_class IS NOT NULL AND provenance='stated'
      AND duration IN ('day','journey'))) IS TRUE),
 -- The catalog and confirmation-card parser belong to R-1b/R-2a. Even fixture
 -- commands must have an unambiguous need and no (possibly escaped) text/reason.
 ADD CONSTRAINT cj_memory_private_shape CHECK(CASE WHEN tier='trip_info' THEN
   (convert_from(original_input,'UTF8') IS JSON OBJECT WITH UNIQUE KEYS
    AND (convert_from(original_input,'UTF8')::jsonb->>'need') ~ ('^'||trip_class||'[.][a-z_]+$')
    AND NOT jsonb_path_exists(convert_from(original_input,'UTF8')::jsonb,'$.**.text')
    AND NOT jsonb_path_exists(convert_from(original_input,'UTF8')::jsonb,'$.**.reason')) IS TRUE
  ELSE true END),
 ADD CONSTRAINT cj_memory_state_shape CHECK(
  (duration='day')=(expires_at IS NOT NULL)
  AND (status<>'archived' OR (tier='trip_info' AND duration='journey'))
  AND (status<>'superseded' OR (tier='general' AND superseded_by_sha256 IS NOT NULL))
  AND (superseded_by_sha256 IS NULL OR status IN ('superseded','withdrawn')));

-- The legacy parser and jsonb kind must already agree (C9). An unknown kind must
-- not fall through to 'stated'. Preserve original bytes, subjects and contexts.
UPDATE public.cj_memory_item SET provenance =
 CASE convert_from(original_input,'UTF8')::jsonb->>'kind'
  WHEN 'inference' THEN CASE WHEN status='active' THEN 'confirmed_inference' ELSE 'unconfirmed_inference' END
  WHEN 'preference' THEN 'stated' WHEN 'fact' THEN 'stated' WHEN 'experience' THEN 'stated'
 END;
DO $$ BEGIN
 IF EXISTS(SELECT FROM public.cj_memory_item WHERE provenance IS NULL) THEN
  RAISE EXCEPTION '0071 incomplete memory provenance';
 END IF;
END $$;

-- Existing UPDATE grants for edits are unchanged. No new writer is enabled.
GRANT UPDATE(state_changed_at,superseded_by_sha256,expires_at,reviewed_at)
 ON public.cj_memory_item TO cj_m1_runtime;
-- Local preparation only. Keep new formats out of legacy readers until the
-- ADR-0015 reader/locking changes and ADR-0016 erasure/consent gates ship together.
CREATE POLICY memory_legacy_insert ON public.cj_memory_item AS RESTRICTIVE FOR INSERT TO cj_m1_runtime
 WITH CHECK(command_schema IS NULL);

ALTER TABLE public.cj_memory_history_origin
 ALTER COLUMN job_id DROP NOT NULL, ALTER COLUMN attempt_id DROP NOT NULL,
 ADD COLUMN origin_kind text NOT NULL DEFAULT 'job',
 ADD CONSTRAINT cj_memory_origin_shape CHECK(
  (origin_kind='job' AND job_id IS NOT NULL AND attempt_id IS NOT NULL)
  OR (origin_kind='card' AND job_id IS NULL AND attempt_id IS NULL AND decision_source_sha256 IS NULL
      AND jsonb_array_length(origin_refs)>0));

CREATE TABLE public.cj_memory_item_span (
 scope text NOT NULL, item_id text COLLATE "C" NOT NULL, ordinal integer NOT NULL CHECK(ordinal>=0),
 conversation_id text NOT NULL, generation text NOT NULL, sequence bigint NOT NULL CHECK(sequence>0),
 message_id text NOT NULL, input_sha256 text NOT NULL CHECK(input_sha256 ~ '^[0-9a-f]{64}$'),
 "start" integer NOT NULL CHECK("start">=0), "end" integer NOT NULL CHECK("end">"start"),
 PRIMARY KEY(scope,item_id,ordinal),
 FOREIGN KEY(scope,item_id) REFERENCES public.cj_memory_item(scope,item_id) ON DELETE CASCADE
);

CREATE TABLE public.cj_memory_consent_event (
 scope text NOT NULL REFERENCES public.cj_message_scope(scope) ON DELETE CASCADE,
 seq bigint NOT NULL CHECK(seq>0), journey_id text NOT NULL CHECK(journey_id ~ '^j-[0-9a-f]{32}$'),
 trip_class text NOT NULL CHECK(trip_class IN ('companion','diet','mobility')),
 decision text NOT NULL CHECK(decision IN
  ('keep_journey','today_only','none','after_trip_keep','after_trip_delete','withdraw')),
 consent_text_version text NOT NULL CHECK(consent_text_version ~ '^[A-Za-z0-9._:-]{1,64}$'),
 request_id text NOT NULL CHECK(request_id ~ '^[A-Za-z0-9._:-]{1,128}$'),
 recorded_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 PRIMARY KEY(scope,seq), UNIQUE(scope,request_id)
);
CREATE FUNCTION public.cj_memory_consent_order() RETURNS trigger
 LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,pg_temp AS $$
BEGIN
 PERFORM 1 FROM public.cj_message_scope WHERE scope=NEW.scope FOR UPDATE;
 IF NOT FOUND OR NEW.seq<>(SELECT coalesce(max(seq),0)+1 FROM public.cj_memory_consent_event WHERE scope=NEW.scope) THEN
  RAISE EXCEPTION USING ERRCODE='42501',MESSAGE='memory consent out of order';
 END IF;
 NEW.recorded_at:=clock_timestamp();
 RETURN NEW;
END $$;
REVOKE EXECUTE ON FUNCTION public.cj_memory_consent_order() FROM PUBLIC;
CREATE TRIGGER cj_memory_consent_order BEFORE INSERT ON public.cj_memory_consent_event
 FOR EACH ROW EXECUTE FUNCTION public.cj_memory_consent_order();
CREATE TRIGGER cj_memory_consent_no_truncate BEFORE TRUNCATE ON public.cj_memory_consent_event
 FOR EACH STATEMENT EXECUTE FUNCTION public.cj_lio_memory_consent_reject_truncate();

-- A manual memory may precede the first chat. Use its own parent scope.
CREATE TABLE public.cj_memory_deletion_record (
 scope text NOT NULL REFERENCES public.cj_memory_scope(scope) ON DELETE CASCADE,
 item_sha256 text NOT NULL CHECK(item_sha256 ~ '^[0-9a-f]{64}$'), operation_id text NOT NULL,
 tier text NOT NULL, trip_class text CHECK(trip_class IN ('companion','diet','mobility')), slot text,
 consented_at timestamptz, requested_at timestamptz NOT NULL DEFAULT clock_timestamp(), completed_at timestamptz,
 reason text NOT NULL CHECK(reason IN
  ('traveler','consent_withdrawn','retention','reactivated','journey_ended','day_ended')),
 PRIMARY KEY(scope,item_sha256,operation_id),
 CHECK((tier='general' AND trip_class IS NULL) OR
       (tier='trip_info' AND trip_class IS NOT NULL AND slot IS NULL AND consented_at IS NOT NULL))
);
CREATE FUNCTION public.cj_memory_complete_deletion() RETURNS trigger
 LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,pg_temp AS $$
BEGIN
 IF OLD.completed_at IS NOT NULL OR NEW.completed_at IS NOT NULL THEN
  RAISE EXCEPTION USING ERRCODE='42501',MESSAGE='memory completion must be recorded once by the database';
 END IF;
 NEW.completed_at:=clock_timestamp();
 RETURN NEW;
END $$;
REVOKE EXECUTE ON FUNCTION public.cj_memory_complete_deletion() FROM PUBLIC;
CREATE TRIGGER cj_memory_complete_deletion BEFORE UPDATE ON public.cj_memory_deletion_record
 FOR EACH ROW EXECUTE FUNCTION public.cj_memory_complete_deletion();

CREATE TABLE public.cj_memory_erasure_pre0071 (
 scope text NOT NULL REFERENCES public.cj_memory_scope(scope) ON DELETE CASCADE,
 operation_id text NOT NULL, PRIMARY KEY(scope,operation_id)
);
INSERT INTO public.cj_memory_erasure_pre0071(scope,operation_id)
 SELECT scope,operation_id FROM public.cj_memory_erasure_manifest;

-- 0032 also permits the item-cleanup login to address the parent scope. A
-- single-item operation must never cascade away account-level audit records.
CREATE FUNCTION public.cj_memory_account_delete_only() RETURNS trigger
 LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,pg_temp AS $$
BEGIN
 IF current_setting('cj.cleanup_purpose',true) IS DISTINCT FROM 'account' THEN
  RAISE EXCEPTION USING ERRCODE='42501',MESSAGE='account cleanup required';
 END IF;
 RETURN OLD;
END $$;
REVOKE EXECUTE ON FUNCTION public.cj_memory_account_delete_only() FROM PUBLIC;
CREATE TRIGGER cj_memory_account_delete_only BEFORE DELETE ON public.cj_memory_deletion_record
 FOR EACH ROW EXECUTE FUNCTION public.cj_memory_account_delete_only();
CREATE TRIGGER cj_memory_account_delete_only BEFORE DELETE ON public.cj_memory_erasure_pre0071
 FOR EACH ROW EXECUTE FUNCTION public.cj_memory_account_delete_only();

DO $acl$
DECLARE t text;
BEGIN
 FOREACH t IN ARRAY ARRAY['cj_memory_item_span','cj_memory_consent_event',
                           'cj_memory_deletion_record','cj_memory_erasure_pre0071'] LOOP
  EXECUTE format('ALTER TABLE public.%I ENABLE ROW LEVEL SECURITY',t);
  EXECUTE format('ALTER TABLE public.%I FORCE ROW LEVEL SECURITY',t);
  EXECUTE format('REVOKE ALL ON public.%I FROM PUBLIC',t);
  IF t<>'cj_memory_erasure_pre0071' THEN
   EXECUTE format($policy$CREATE POLICY own ON public.%I TO cj_m1_runtime
    USING(scope=nullif(current_setting('cj.message_scope',true),''))
    WITH CHECK(scope=nullif(current_setting('cj.message_scope',true),''))$policy$,t);
   EXECUTE format('CREATE POLICY account_retired ON public.%I AS RESTRICTIVE TO cj_m1_runtime
    USING(public.cj_account_scope_current(scope)) WITH CHECK(public.cj_account_scope_current(scope))',t);
  END IF;
 END LOOP;
END $acl$;
GRANT SELECT,INSERT ON public.cj_memory_item_span,public.cj_memory_consent_event TO cj_m1_runtime;
GRANT INSERT(scope,item_sha256,operation_id,tier,trip_class,slot,consented_at,reason)
 ON public.cj_memory_deletion_record TO cj_m1_runtime;
CREATE POLICY frozen_item ON public.cj_memory_deletion_record AS RESTRICTIVE FOR INSERT TO cj_m1_runtime
 WITH CHECK(EXISTS(SELECT FROM public.cj_memory_erasure_manifest m
  JOIN public.cj_memory_item i ON (i.scope,i.item_id)=(m.scope,m.item_id)
  WHERE m.scope=cj_memory_deletion_record.scope AND m.operation_id=cj_memory_deletion_record.operation_id
   AND encode(sha256(convert_to(m.item_id,'UTF8')),'hex')=cj_memory_deletion_record.item_sha256
   AND i.status='withdrawn' AND i.tier=cj_memory_deletion_record.tier
   AND i.trip_class IS NOT DISTINCT FROM cj_memory_deletion_record.trip_class
   AND (cj_memory_deletion_record.slot IS NULL OR i.slot=cj_memory_deletion_record.slot)));

-- Bind the cleanup role to the frozen subject, step, domain and original item.
-- Completion is SET completed_at=NULL before removing the original manifest.
DO $cleanup$
DECLARE
 policy_sql text := $policy$
  CREATE POLICY cleanup ON public.%1$I TO cj_local_cleanup USING(
   scope=nullif(current_setting('cj.cleanup_scope',true),'')
   AND current_setting('cj.cleanup_purpose',true)='memory'
   AND EXISTS(SELECT FROM public.cj_cleanup_operation o JOIN public.cj_cleanup_step s
    ON (s.subject_digest,s.operation_id)=(o.subject_digest,o.operation_id)
    JOIN public.cj_memory_erasure_manifest m ON m.operation_id=o.operation_id
    WHERE o.subject_digest=nullif(current_setting('cj.cleanup_subject',true),'')
     AND o.operation_id=nullif(current_setting('cj.cleanup_operation',true),'')
     AND o.purpose='memory' AND NOT o.blocked AND o.plan_bytes IS NOT NULL
     AND s.target='business/memory-authoritative' AND s.state='in_progress'
     AND s.request_bytes IS NOT NULL AND s.request_digest=encode(sha256(s.request_bytes),'hex')
     AND m.scope=%1$I.scope AND %2$s
     AND convert_from(o.plan_bytes,'UTF8')::jsonb->s.target=jsonb_build_object(
       'domain_scope',m.scope,'selection',jsonb_build_object('kind','memory','item_id',m.item_id,
         'item_version',m.item_version,'scope_epoch',m.scope_epoch))
     AND convert_from(s.request_bytes,'UTF8')::jsonb @> (convert_from(o.plan_bytes,'UTF8')::jsonb->s.target)
   ))
 $policy$;
BEGIN
 EXECUTE format(policy_sql,'cj_memory_item_span','m.item_id=cj_memory_item_span.item_id');
 EXECUTE format(policy_sql,'cj_memory_deletion_record',
  $match$m.operation_id=cj_memory_deletion_record.operation_id
   AND encode(sha256(convert_to(m.item_id,'UTF8')),'hex')=cj_memory_deletion_record.item_sha256$match$);
 EXECUTE format(policy_sql,'cj_memory_erasure_pre0071','m.operation_id=cj_memory_erasure_pre0071.operation_id');
END $cleanup$;
GRANT SELECT,DELETE ON public.cj_memory_item_span TO cj_local_cleanup;
GRANT SELECT(scope,item_sha256,operation_id),UPDATE(completed_at) ON public.cj_memory_deletion_record TO cj_local_cleanup;
GRANT SELECT ON public.cj_memory_erasure_pre0071 TO cj_local_cleanup;
