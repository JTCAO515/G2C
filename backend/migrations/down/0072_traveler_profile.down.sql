-- local runtime only: refuse to drop travelers' setup profiles.
LOCK TABLE public.cj_traveler_profile IN ACCESS EXCLUSIVE MODE;
DO $$ BEGIN
 IF EXISTS(SELECT 1 FROM public.cj_traveler_profile) THEN
  RAISE EXCEPTION 'traveler_profile down refused: retained private data';
 END IF;
END $$;
DROP TABLE public.cj_traveler_profile;
