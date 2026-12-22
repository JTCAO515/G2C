-- local runtime only: refuse rollback while any traveler preferred_language or non-(zh,en) dialogue locale exists.
LOCK TABLE public.cj_traveler_profile, public.cj_message_receipt IN ACCESS EXCLUSIVE MODE;
DO $$ BEGIN
    IF row_security_active('public.cj_traveler_profile')
       OR row_security_active('public.cj_message_receipt')
       OR current_setting('transaction_isolation') NOT IN ('read committed', 'read uncommitted') THEN
        RAISE EXCEPTION '0077 down requires complete visibility and a fresh snapshot';
    END IF;
    IF EXISTS (SELECT 1 FROM public.cj_traveler_profile WHERE preferred_language IS NOT NULL) THEN
        RAISE EXCEPTION 'i18n_7lang down refused: traveler preferred_language exists';
    END IF;
    IF EXISTS (
        SELECT 1 FROM public.cj_message_receipt
        WHERE demo_dialogue_locale IS NOT NULL AND demo_dialogue_locale NOT IN ('zh','en')
    ) THEN
        RAISE EXCEPTION 'i18n_7lang down refused: non-zh/en demo_dialogue_locale exists';
    END IF;
END $$;
ALTER TABLE public.cj_message_receipt DROP CONSTRAINT cj_demo_dialogue_origin;
ALTER TABLE public.cj_message_receipt ADD CONSTRAINT cj_demo_dialogue_origin CHECK (
    (demo_dialogue_input_sha256 IS NULL AND demo_dialogue_locale IS NULL)
    OR (demo_dialogue_input_sha256 IS NOT NULL
        AND demo_dialogue_input_sha256 ~ '^[0-9a-f]{64}$'
        AND demo_dialogue_locale IS NOT NULL AND demo_dialogue_locale IN ('zh','en')
        AND travel_reference_version IS NOT DISTINCT FROM 1)
);
ALTER TABLE public.cj_traveler_profile
    DROP CONSTRAINT cj_traveler_profile_preferred_language_check,
    DROP COLUMN preferred_language;
