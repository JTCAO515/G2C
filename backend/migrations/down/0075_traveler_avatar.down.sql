-- local runtime only: refuse to drop avatars travelers picked. The column's CHECK and grant go with the column.
LOCK TABLE public.cj_traveler_profile IN ACCESS EXCLUSIVE MODE;
DO $$ BEGIN
 -- Check visibility under the lock, before deciding whether data exists.
 IF row_security_active('public.cj_traveler_profile') OR
    current_setting('transaction_isolation') NOT IN ('read committed', 'read uncommitted') THEN
  RAISE EXCEPTION '0075 down requires complete visibility and a fresh snapshot';
 END IF;
 -- Removing an avatar need not imply that the traveler ever edited their profile.
 IF EXISTS(SELECT 1 FROM public.cj_traveler_profile WHERE avatar_id IS NOT NULL OR updated_at IS NULL) THEN
  RAISE EXCEPTION 'traveler_avatar down refused: retained private data';
 END IF;
END $$;
ALTER TABLE public.cj_traveler_profile
 ALTER COLUMN updated_at SET NOT NULL,
 DROP CONSTRAINT cj_traveler_profile_content_time_check,
 DROP COLUMN avatar_id;
