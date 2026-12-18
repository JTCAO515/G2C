-- local runtime only. 0076: latest change to the set shown on Me. No backfill.
LOCK TABLE public.cj_memory_scope, public.cj_memory_item IN ACCESS EXCLUSIVE MODE;
ALTER TABLE public.cj_memory_scope ADD COLUMN memory_updated_at timestamptz
 CHECK (isfinite(memory_updated_at));
-- 0015 granted INSERT on the whole table. Retain just the original columns.
REVOKE INSERT ON public.cj_memory_scope FROM cj_m1_runtime;
GRANT INSERT(scope,active,epoch) ON public.cj_memory_scope TO cj_m1_runtime;

-- One protected marker per live item, including withdrawn items until physical
-- erasure. Never infer an old change time from recorded_at or an epoch touch.
ALTER TABLE public.cj_memory_item ADD COLUMN me_changed_at timestamptz CHECK (isfinite(me_changed_at));
REVOKE INSERT ON public.cj_memory_item FROM cj_m1_runtime;
GRANT INSERT(scope,item_id,version,status,subject,slot,extent,context_id,source_id,source_version,
 original_input,recorded_at,context_kind,travel_context_id,command_schema,provenance,tier,trip_class,
 superseded_by_sha256,state_changed_at,expires_at,reviewed_at,duration) ON public.cj_memory_item TO cj_m1_runtime;
CREATE INDEX cj_memory_me_latest ON public.cj_memory_item(scope,me_changed_at DESC)
 WHERE me_changed_at IS NOT NULL;

-- A scope touch is only a request to recompute. No caller, trigger nesting
-- depth or epoch value can supply the time. Keep the high-water mark on erase.
CREATE FUNCTION public.cj_memory_stamp_scope() RETURNS trigger
 LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,pg_temp AS $$
BEGIN
 NEW.memory_updated_at := greatest(OLD.memory_updated_at, (
  SELECT max(i.me_changed_at) FROM public.cj_memory_item i
  WHERE i.scope=OLD.scope AND i.me_changed_at IS NOT NULL));
 RETURN NEW;
END $$;
REVOKE EXECUTE ON FUNCTION public.cj_memory_stamp_scope() FROM PUBLIC;
CREATE TRIGGER cj_memory_stamp_scope BEFORE UPDATE OF epoch ON public.cj_memory_scope
 FOR EACH ROW WHEN (NEW.epoch=OLD.epoch)
 EXECUTE FUNCTION public.cj_memory_stamp_scope();

-- Withdrawal takes the item off Me before physical cleanup. The original
-- writer still holds the scope lock and advances the epoch exactly once.
CREATE FUNCTION public.cj_memory_visible_change() RETURNS trigger
 LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,pg_temp AS $$
DECLARE
 was_visible boolean := false;
 visible boolean := NEW.command_schema IS NULL AND NEW.context_kind IN ('legacy','travel')
                      AND NEW.status IN ('active','disabled');
 same_text boolean;
BEGIN
 IF TG_OP='UPDATE' THEN
  was_visible := OLD.command_schema IS NULL AND OLD.context_kind IN ('legacy','travel')
                 AND OLD.status IN ('active','disabled');
 END IF;
 IF NOT (was_visible OR visible) THEN RETURN NEW; END IF;
 IF was_visible AND visible AND OLD.status=NEW.status THEN
  -- A text edit advances the item version. Damage or repair of the stored
  -- bytes alone is not an edit. Leave unreadable data to the existing read fences.
  IF NEW.version=OLD.version OR NEW.original_input=OLD.original_input THEN RETURN NEW; END IF;
  -- JSON allows NUL, PostgreSQL text does not. First express escaped backslashes
  -- as U+005C, then encode SOH and NUL as distinct SOH-prefixed pairs, before
  -- extracting text. JSON cannot contain an unescaped SOH. Never rewrite storage.
  SELECT count(*)=1 INTO same_text FROM (
   SELECT DISTINCT (replace(replace(replace(convert_from(raw,'UTF8'),
      $j$\\$j$, $j$\u005c$j$), $j$\u0001$j$, $j$\u0001B$j$),
      $j$\u0000$j$, $j$\u0001A$j$)::json->>'text') COLLATE "C"
   FROM (VALUES(OLD.original_input),(NEW.original_input)) AS inputs(raw)
  ) AS texts;
  IF same_text THEN RETURN NEW; END IF;
 END IF;
 NEW.me_changed_at := clock_timestamp();
 RETURN NEW;
END $$;
REVOKE EXECUTE ON FUNCTION public.cj_memory_visible_change() FROM PUBLIC;
CREATE TRIGGER cj_memory_visible_change BEFORE INSERT OR UPDATE OF original_input,status
 ON public.cj_memory_item FOR EACH ROW EXECUTE FUNCTION public.cj_memory_visible_change();

-- Only published row changes can contribute a marker; a skipped INSERT or a
-- failed transaction cannot leave a scope timestamp behind.
CREATE FUNCTION public.cj_memory_refresh_scope() RETURNS trigger
 LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,pg_temp AS $$
BEGIN
 IF NEW.me_changed_at IS NOT NULL AND
    (TG_OP='INSERT' OR OLD.me_changed_at IS DISTINCT FROM NEW.me_changed_at) THEN
  UPDATE public.cj_memory_scope SET epoch=epoch WHERE scope=NEW.scope AND active;
  IF NOT FOUND THEN RAISE EXCEPTION 'active memory scope required'; END IF;
 END IF;
 RETURN NULL;
END $$;
REVOKE EXECUTE ON FUNCTION public.cj_memory_refresh_scope() FROM PUBLIC;
CREATE TRIGGER cj_memory_refresh_scope AFTER INSERT OR UPDATE OF original_input,status
 ON public.cj_memory_item FOR EACH ROW EXECUTE FUNCTION public.cj_memory_refresh_scope();
