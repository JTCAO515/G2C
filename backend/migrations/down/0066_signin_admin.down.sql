-- local runtime only: refuse while any staff audit row exists (audit is append-only); then restore 0065.
LOCK TABLE public.cj_signin_staff_audit IN ACCESS EXCLUSIVE MODE;
DO $$ BEGIN
    IF EXISTS (SELECT 1 FROM public.cj_signin_staff_audit) THEN
        RAISE EXCEPTION 'signin_admin down refused: staff audit rows exist';
    END IF;
END $$;
DROP POLICY signin_admin_read ON public.cj_message_scope;
REVOKE SELECT(scope,demo_revoked_at,demo_session_floor) ON public.cj_message_scope FROM cj_signin_admin;
DROP POLICY signin_admin_read ON public.cj_signin_identity;
REVOKE SELECT(scope,provider,created_at,last_signin_at) ON public.cj_signin_identity FROM cj_signin_admin;
DROP FUNCTION public.cj_signin_admin_find_email(text);
DROP POLICY signin_email_match_read ON public.cj_signin_identity;
REVOKE SELECT(provider,identity_digest,scope) ON public.cj_signin_identity FROM cj_signin_email_match;
REVOKE USAGE ON SCHEMA public FROM cj_signin_email_match;
DROP ROLE cj_signin_email_match;
DROP POLICY signin_admin_read ON public.cj_signin_pool;
REVOKE SELECT(scope,state,bound_at,retired_at) ON public.cj_signin_pool FROM cj_signin_admin;
DROP TABLE public.cj_signin_staff_audit;
DROP FUNCTION public.cj_signin_staff_audit_append_only();
REVOKE USAGE ON SCHEMA public FROM cj_signin_admin;
DROP ROLE cj_signin_admin;
