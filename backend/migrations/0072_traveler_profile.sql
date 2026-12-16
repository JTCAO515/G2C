-- local runtime only: build 101 (Refs #1883), the account's own setup profile: what Lio calls the traveler, birth year
-- and month (never the day), and the optional help topics and needs the traveler ticked (ME-PROFILE.1).
-- Needs can reveal health, religion or companions, so each one is kept only with its own consent time and consent text
-- version (the CHECK below refuses a need without them); removing a need removes its consent record with it.
-- One row per account. The runtime role can SELECT, INSERT and UPDATE its own row and holds no DELETE: clearing a field
-- is an UPDATE to NULL or an empty value, and the row cascades away with the account's message scope (the existing
-- business/message hook). No SECURITY DEFINER, no new role, no function.
CREATE TABLE public.cj_traveler_profile (
 scope text PRIMARY KEY REFERENCES public.cj_message_scope(scope) ON DELETE CASCADE,
 preferred_name text CHECK(preferred_name IS NULL OR char_length(preferred_name) BETWEEN 1 AND 30),
 birth_year_month text CHECK(birth_year_month IS NULL OR birth_year_month ~ '^(19|20)[0-9]{2}-(0[1-9]|1[0-2])$'),
 help_with text[] NOT NULL DEFAULT '{}' CHECK(help_with <@ ARRAY['plan_trip','translate','pay_transport','food','emergency']::text[]),
 needs jsonb NOT NULL DEFAULT '{}'::jsonb CHECK(
  jsonb_typeof(needs)='object'
  AND needs - ARRAY['vegetarian','halal','allergy','reduced_mobility','with_children','with_seniors','other'] = '{}'::jsonb
  -- strict for the value itself (lax would unwrap an array), lax for its keys (a missing key must match the filter).
  AND NOT jsonb_path_exists(needs,'strict $.* ? (@.type() != "object")')
  AND NOT jsonb_path_exists(needs,'$.* ? (!exists(@.consented_at) || !exists(@.consent_text_version) || @.consented_at.type() != "string" || @.consent_text_version.type() != "string")')),
 needs_other text CHECK(needs_other IS NULL OR (char_length(needs_other) BETWEEN 1 AND 60 AND needs ? 'other')),
 updated_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
ALTER TABLE public.cj_traveler_profile ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.cj_traveler_profile FORCE ROW LEVEL SECURITY;
REVOKE ALL ON public.cj_traveler_profile FROM PUBLIC;
CREATE POLICY traveler_profile_runtime ON public.cj_traveler_profile TO cj_m1_runtime
 USING(scope=nullif(current_setting('cj.message_scope',true),''))
 WITH CHECK(scope=nullif(current_setting('cj.message_scope',true),''));
CREATE POLICY account_retired ON public.cj_traveler_profile AS RESTRICTIVE TO cj_m1_runtime
 USING(public.cj_account_scope_current(scope)) WITH CHECK(public.cj_account_scope_current(scope));
GRANT SELECT,INSERT ON public.cj_traveler_profile TO cj_m1_runtime;
GRANT UPDATE(preferred_name,birth_year_month,help_with,needs,needs_other,updated_at) ON public.cj_traveler_profile TO cj_m1_runtime;
