-- local runtime only: #1607 (#1509 Part 3), the ROADBOOK.1 public place content cache that replaces the worker's
-- in-process MemoryRoadbookCache. Public place content only (contracts/api/ROADBOOK.1.md "缓存与计费"): the key is a
-- Gaode POI, or a city and Chinese place name, with the prompt version; the value is the place's ROADBOOK.1 content
-- (bilingual fields, nearby metro stations and restaurants from Gaode). No account, scope, request, caller or time
-- of request is stored.
-- The runtime role reads and inserts only inside an account-bound request connection (cj.message_scope set by
-- LocalDatabase.connect and that account not retired); it has no UPDATE, DELETE or TRUNCATE, so a place is written
-- once per prompt version (first write wins; a new prompt version starts afresh). created_at is the database time.
-- Retention: cj_local_cleanup deletes rows older than 90 days (purpose roadbook_cache_retention), or every row
-- (purpose roadbook_cache_clear, the operator's step before a rollback of 0064); cj_api.lio_roadbook_cache.purge_expired
-- and clear. No scheduler is wired by 0064. No SECURITY DEFINER, no new role.
CREATE TABLE public.cj_roadbook_place_cache (
 place_key text NOT NULL CHECK(octet_length(place_key)<=512 AND place_key ~ '^v[0-9]{1,4}:(poi:[A-Za-z0-9]{1,32}|name:[^\n\r]+)$'),
 prompt_version integer NOT NULL CHECK(prompt_version BETWEEN 1 AND 9999),
 content jsonb NOT NULL CHECK(jsonb_typeof(content)='object' AND octet_length(content::text)<=32768),
 created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 PRIMARY KEY(place_key,prompt_version),
 CHECK(starts_with(place_key,'v'||prompt_version::text||':'))
);
ALTER TABLE public.cj_roadbook_place_cache ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.cj_roadbook_place_cache FORCE ROW LEVEL SECURITY;
REVOKE ALL ON public.cj_roadbook_place_cache FROM PUBLIC;
CREATE POLICY roadbook_cache_runtime_read ON public.cj_roadbook_place_cache FOR SELECT TO cj_m1_runtime
 USING(public.cj_account_scope_current(nullif(current_setting('cj.message_scope',true),'')));
CREATE POLICY roadbook_cache_runtime_insert ON public.cj_roadbook_place_cache FOR INSERT TO cj_m1_runtime
 WITH CHECK(public.cj_account_scope_current(nullif(current_setting('cj.message_scope',true),'')));
GRANT SELECT,INSERT ON public.cj_roadbook_place_cache TO cj_m1_runtime;
CREATE POLICY roadbook_cache_cleanup_read ON public.cj_roadbook_place_cache FOR SELECT TO cj_local_cleanup
 USING(current_setting('cj.cleanup_purpose',true) IN ('roadbook_cache_retention','roadbook_cache_clear'));
CREATE POLICY roadbook_cache_retention ON public.cj_roadbook_place_cache FOR DELETE TO cj_local_cleanup
 USING((current_setting('cj.cleanup_purpose',true)='roadbook_cache_retention' AND created_at < clock_timestamp() - interval '90 days')
  OR current_setting('cj.cleanup_purpose',true)='roadbook_cache_clear');
GRANT SELECT,DELETE ON public.cj_roadbook_place_cache TO cj_local_cleanup;

-- The row's time is the database's, never the writer's (retention counts from it).
CREATE FUNCTION public.cj_roadbook_place_cache_stamp() RETURNS trigger
 LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,pg_temp AS $$
BEGIN
    NEW.created_at := clock_timestamp();
    RETURN NEW;
END;
$$;
REVOKE EXECUTE ON FUNCTION public.cj_roadbook_place_cache_stamp() FROM PUBLIC;
CREATE TRIGGER cj_roadbook_place_cache_stamp BEFORE INSERT ON public.cj_roadbook_place_cache
 FOR EACH ROW EXECUTE FUNCTION public.cj_roadbook_place_cache_stamp();
