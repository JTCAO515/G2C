-- local runtime only: refuse rollback while any Proactive 2.0 device token, preference, event, or advisory row exists.
LOCK TABLE public.cj_proactive_advisories,
           public.cj_proactive_events,
           public.cj_proactive_preferences,
           public.cj_proactive_device_tokens
    IN ACCESS EXCLUSIVE MODE;

DO $$ BEGIN
    IF pg_catalog.row_security_active('public.cj_proactive_advisories')
       OR pg_catalog.row_security_active('public.cj_proactive_events')
       OR pg_catalog.row_security_active('public.cj_proactive_preferences')
       OR pg_catalog.row_security_active('public.cj_proactive_device_tokens')
       OR pg_catalog.current_setting('transaction_isolation') NOT IN ('read committed', 'read uncommitted') THEN
        RAISE EXCEPTION '0087 down requires complete visibility and a fresh snapshot';
    END IF;
    IF EXISTS (SELECT 1 FROM public.cj_proactive_device_tokens) THEN
        RAISE EXCEPTION 'proactive_2_0 down refused: cj_proactive_device_tokens data exists';
    END IF;
    IF EXISTS (SELECT 1 FROM public.cj_proactive_preferences) THEN
        RAISE EXCEPTION 'proactive_2_0 down refused: cj_proactive_preferences data exists';
    END IF;
    IF EXISTS (SELECT 1 FROM public.cj_proactive_events) THEN
        RAISE EXCEPTION 'proactive_2_0 down refused: cj_proactive_events data exists';
    END IF;
    IF EXISTS (SELECT 1 FROM public.cj_proactive_advisories) THEN
        RAISE EXCEPTION 'proactive_2_0 down refused: cj_proactive_advisories data exists';
    END IF;
END $$;

DROP TABLE public.cj_proactive_advisories;
DROP TABLE public.cj_proactive_events;
DROP TABLE public.cj_proactive_preferences;
DROP TABLE public.cj_proactive_device_tokens;
DROP FUNCTION public.cj_proactive_validate_advisory_urls();
DROP FUNCTION public.cj_proactive_guard_event_payload();
DROP FUNCTION public.cj_proactive_guard_erased_token();
DROP FUNCTION public.cj_proactive_reject_truncate();
