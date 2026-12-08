-- local runtime only: refuse to drop a non-empty place cache (ADR-0007). The content is public and can be generated
-- again, but it was paid for: clear it on purpose first (cj_api.lio_roadbook_cache.clear, purpose roadbook_cache_clear).
LOCK TABLE public.cj_roadbook_place_cache IN ACCESS EXCLUSIVE MODE;
DO $$ BEGIN
 IF EXISTS(SELECT 1 FROM public.cj_roadbook_place_cache) THEN
  RAISE EXCEPTION 'roadbook_place_cache down refused: clear the cache first';
 END IF;
END $$;
DROP TABLE public.cj_roadbook_place_cache;
DROP FUNCTION public.cj_roadbook_place_cache_stamp();
