-- local runtime only: I18N-P1-BE-BASE (Refs #1702), 7-locale backend foundation (zh, en, fr, ja, ru, es, ko).
-- Adds nullable preferred_language on cj_traveler_profile (existing rows stay NULL; runtime gains UPDATE of that
-- column only; 0075's content-time check and default stay untouched).
-- Widens cj_message_receipt.demo_dialogue_locale CHECK from ('zh','en') to the closed 7-locale set without altering
-- any existing row or the 0050/0053/0054 immutability and wire-origin triggers.
ALTER TABLE public.cj_traveler_profile
    ADD COLUMN preferred_language text
    CONSTRAINT cj_traveler_profile_preferred_language_check
    CHECK (preferred_language IS NULL OR preferred_language IN ('zh','en','fr','ja','ru','es','ko'));
GRANT UPDATE(preferred_language) ON public.cj_traveler_profile TO cj_m1_runtime;

ALTER TABLE public.cj_message_receipt DROP CONSTRAINT cj_demo_dialogue_origin;
ALTER TABLE public.cj_message_receipt ADD CONSTRAINT cj_demo_dialogue_origin CHECK (
    (demo_dialogue_input_sha256 IS NULL AND demo_dialogue_locale IS NULL)
    OR (demo_dialogue_input_sha256 IS NOT NULL
        AND demo_dialogue_input_sha256 ~ '^[0-9a-f]{64}$'
        AND demo_dialogue_locale IS NOT NULL
        AND demo_dialogue_locale IN ('zh','en','fr','ja','ru','es','ko')
        AND travel_reference_version IS NOT DISTINCT FROM 1)
);
