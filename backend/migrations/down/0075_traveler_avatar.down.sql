-- local runtime only: refuse to drop avatars travelers picked. The column's CHECK and grant go with the column.
LOCK TABLE public.cj_traveler_profile IN ACCESS EXCLUSIVE MODE;
DO $$ BEGIN
 IF EXISTS(SELECT 1 FROM public.cj_traveler_profile WHERE avatar_id IS NOT NULL) THEN
  RAISE EXCEPTION 'traveler_avatar down refused: retained private data';
 END IF;
END $$;
ALTER TABLE public.cj_traveler_profile DROP COLUMN avatar_id;
