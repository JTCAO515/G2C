-- local runtime only: #2665. Lock before checking so a concurrent write cannot be lost.
LOCK TABLE public.cj_memory_item, public.cj_memory_history_origin, public.cj_memory_erasure_manifest,
 public.cj_memory_item_span, public.cj_memory_consent_event, public.cj_memory_deletion_record,
 public.cj_memory_erasure_pre0071 IN ACCESS EXCLUSIVE MODE;
DO $$
DECLARE t regclass;
BEGIN
 FOREACH t IN ARRAY ARRAY['public.cj_memory_item','public.cj_memory_history_origin',
  'public.cj_memory_erasure_manifest','public.cj_memory_item_span','public.cj_memory_consent_event',
  'public.cj_memory_deletion_record','public.cj_memory_erasure_pre0071']::regclass[] LOOP
  IF row_security_active(t) THEN
   RAISE EXCEPTION '0071 down requires complete migration visibility';
  END IF;
 END LOOP;
 IF EXISTS(SELECT FROM public.cj_memory_item WHERE command_schema IS NOT NULL
     OR status NOT IN ('active','candidate','disabled','withdrawn') OR context_kind NOT IN ('legacy','travel')
     OR reviewed_at IS NOT NULL OR state_changed_at IS NOT NULL OR superseded_by_sha256 IS NOT NULL
     OR (provenance IS NOT NULL AND provenance IS DISTINCT FROM
       CASE convert_from(original_input,'UTF8')::jsonb->>'kind'
        WHEN 'inference' THEN CASE WHEN status='active' THEN 'confirmed_inference' ELSE 'unconfirmed_inference' END
        WHEN 'preference' THEN 'stated' WHEN 'fact' THEN 'stated' WHEN 'experience' THEN 'stated' END))
   OR EXISTS(SELECT FROM public.cj_memory_history_origin WHERE origin_kind<>'job')
   OR EXISTS(SELECT FROM public.cj_memory_item_span)
   OR EXISTS(SELECT FROM public.cj_memory_consent_event)
   OR EXISTS(SELECT FROM public.cj_memory_deletion_record)
   OR EXISTS(SELECT scope,operation_id FROM public.cj_memory_erasure_pre0071
             EXCEPT SELECT scope,operation_id FROM public.cj_memory_erasure_manifest) THEN
  RAISE EXCEPTION '0071 down refused: retained memory data';
 END IF;
END $$;

DROP TABLE public.cj_memory_item_span;
DROP TABLE public.cj_memory_consent_event;
DROP TABLE public.cj_memory_deletion_record;
DROP TABLE public.cj_memory_erasure_pre0071;
DROP FUNCTION public.cj_memory_consent_order(),public.cj_memory_complete_deletion(),
 public.cj_memory_account_delete_only();
ALTER TABLE public.cj_memory_history_origin
 DROP COLUMN origin_kind, ALTER COLUMN job_id SET NOT NULL, ALTER COLUMN attempt_id SET NOT NULL;
DROP POLICY memory_legacy_insert ON public.cj_memory_item;
ALTER TABLE public.cj_memory_item
 DROP CONSTRAINT cj_memory_item_status_check, DROP CONSTRAINT cj_memory_context_kind_check,
 DROP CONSTRAINT cj_memory_private_shape, DROP CONSTRAINT cj_memory_subject, DROP CONSTRAINT cj_memory_command_shape, DROP CONSTRAINT cj_memory_state_shape,
 DROP COLUMN command_schema, DROP COLUMN provenance, DROP COLUMN tier, DROP COLUMN trip_class,
 DROP COLUMN superseded_by_sha256, DROP COLUMN state_changed_at, DROP COLUMN expires_at,
 DROP COLUMN reviewed_at, DROP COLUMN duration;
ALTER TABLE public.cj_memory_item
 ADD CONSTRAINT cj_memory_item_status_check CHECK(status IN ('active','candidate','disabled','withdrawn')),
 ADD CONSTRAINT cj_memory_context_kind_check CHECK
  (context_kind IN ('legacy','travel') AND (context_kind='legacy' OR extent='current'));
