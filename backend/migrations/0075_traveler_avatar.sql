-- local runtime only: build 101 (Refs #3378), which of the sixteen preset avatars the account picked (ME-AVATAR.1).
-- Only a code from the closed list below, never a picture. NULL is "no avatar"; clearing is an UPDATE to NULL, and the
-- value cascades away with the row. The row's policies and grants are 0072's; the runtime gains UPDATE of this one column.
-- An avatar-only insert can explicitly store NULL. Keep 0072's clock default and all existing timestamps.
ALTER TABLE public.cj_traveler_profile
 ALTER COLUMN updated_at DROP NOT NULL,
 ADD CONSTRAINT cj_traveler_profile_content_time_check CHECK (
  updated_at IS NOT NULL OR (preferred_name IS NULL AND birth_year_month IS NULL
   AND cardinality(help_with)=0 AND needs='{}'::jsonb AND needs_other IS NULL)),
 ADD COLUMN avatar_id text
 CONSTRAINT cj_traveler_profile_avatar_id_check
 CHECK(avatar_id IS NULL OR avatar_id IN ('panda','monkey','koi','crane','lantern','xiaolongbao','train','teapot',
  'dragon','rabbit','cat','yak','tiger','deer','camel','swallow'));
GRANT UPDATE(avatar_id) ON public.cj_traveler_profile TO cj_m1_runtime;
