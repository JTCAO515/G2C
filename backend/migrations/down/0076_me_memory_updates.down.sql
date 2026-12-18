-- local runtime only. No time history may be silently discarded.
LOCK TABLE public.cj_memory_scope, public.cj_memory_item IN ACCESS EXCLUSIVE MODE;
DO $$ BEGIN
 IF row_security_active('public.cj_memory_scope') OR row_security_active('public.cj_memory_item') THEN
  RAISE EXCEPTION 'memory time rollback requires full visibility';
 END IF;
 -- An exclusive lock cannot refresh a transaction's previously acquired snapshot.
 IF current_setting('transaction_isolation') NOT IN ('read committed', 'read uncommitted') THEN
  RAISE EXCEPTION '0076 down requires a fresh snapshot';
 END IF;
 IF EXISTS(SELECT FROM public.cj_memory_scope WHERE memory_updated_at IS NOT NULL)
 OR EXISTS(SELECT FROM public.cj_memory_item WHERE me_changed_at IS NOT NULL) THEN
  RAISE EXCEPTION 'memory time history exists';
 END IF;
END $$;
DROP TRIGGER cj_memory_refresh_scope ON public.cj_memory_item;
DROP FUNCTION public.cj_memory_refresh_scope();
DROP TRIGGER cj_memory_visible_change ON public.cj_memory_item;
DROP FUNCTION public.cj_memory_visible_change();
DROP TRIGGER cj_memory_stamp_scope ON public.cj_memory_scope;
DROP FUNCTION public.cj_memory_stamp_scope();
DROP INDEX public.cj_memory_me_latest;
ALTER TABLE public.cj_memory_item DROP COLUMN me_changed_at;
ALTER TABLE public.cj_memory_scope DROP COLUMN memory_updated_at;
REVOKE INSERT(scope,item_id,version,status,subject,slot,extent,context_id,source_id,source_version,
 original_input,recorded_at,context_kind,travel_context_id,command_schema,provenance,tier,trip_class,
 superseded_by_sha256,state_changed_at,expires_at,reviewed_at,duration) ON public.cj_memory_item FROM cj_m1_runtime;
REVOKE INSERT(scope,active,epoch) ON public.cj_memory_scope FROM cj_m1_runtime;
-- Restore 0015 only after both protected columns are gone.
GRANT INSERT ON public.cj_memory_scope,public.cj_memory_item TO cj_m1_runtime;
