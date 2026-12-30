-- local runtime only: refuse rollback while any Live Pulse salt, event, summary, anomaly, or audit row exists.
LOCK TABLE public.cj_live_pulse_admin_audit,
           public.cj_live_pulse_anomalies,
           public.cj_live_pulse_summary,
           public.cj_live_pulse_events,
           public.cj_live_pulse_account_salt
    IN ACCESS EXCLUSIVE MODE;

DO $$ BEGIN
    IF pg_catalog.row_security_active('public.cj_live_pulse_admin_audit')
       OR pg_catalog.row_security_active('public.cj_live_pulse_anomalies')
       OR pg_catalog.row_security_active('public.cj_live_pulse_summary')
       OR pg_catalog.row_security_active('public.cj_live_pulse_events')
       OR pg_catalog.row_security_active('public.cj_live_pulse_account_salt')
       OR pg_catalog.current_setting('transaction_isolation') NOT IN ('read committed', 'read uncommitted') THEN
        RAISE EXCEPTION '0086 down requires complete visibility and a fresh snapshot';
    END IF;
    IF EXISTS (SELECT 1 FROM public.cj_live_pulse_admin_audit) THEN
        RAISE EXCEPTION 'live_pulse down refused: cj_live_pulse_admin_audit data exists';
    END IF;
    IF EXISTS (SELECT 1 FROM public.cj_live_pulse_anomalies) THEN
        RAISE EXCEPTION 'live_pulse down refused: cj_live_pulse_anomalies data exists';
    END IF;
    IF EXISTS (SELECT 1 FROM public.cj_live_pulse_summary) THEN
        RAISE EXCEPTION 'live_pulse down refused: cj_live_pulse_summary data exists';
    END IF;
    IF EXISTS (SELECT 1 FROM public.cj_live_pulse_events) THEN
        RAISE EXCEPTION 'live_pulse down refused: cj_live_pulse_events data exists';
    END IF;
    IF EXISTS (SELECT 1 FROM public.cj_live_pulse_account_salt) THEN
        RAISE EXCEPTION 'live_pulse down refused: cj_live_pulse_account_salt data exists';
    END IF;
END $$;

DROP VIEW public.cj_live_pulse_public_k5_view;
DROP VIEW public.cj_live_pulse_active_signals_view;

DROP TABLE public.cj_live_pulse_admin_audit;
DROP TABLE public.cj_live_pulse_anomalies;
DROP TABLE public.cj_live_pulse_summary;
DROP TABLE public.cj_live_pulse_events;
DROP TABLE public.cj_live_pulse_account_salt;

DROP FUNCTION public.cj_lp_audit_stamp();
DROP FUNCTION public.cj_lp_anomalies_stamp();
DROP FUNCTION public.cj_lp_summary_stamp();
DROP FUNCTION public.cj_lp_events_guard_update();
DROP FUNCTION public.cj_lp_events_quantize_insert();
DROP FUNCTION public.cj_lp_salt_stamp();
DROP FUNCTION public.cj_lp_audit_append_only();
DROP FUNCTION public.cj_lp_reject_truncate();
DROP FUNCTION public.cj_lp_valid_anomaly_metrics(jsonb);
DROP FUNCTION public.cj_lp_valid_value_weights(jsonb);
