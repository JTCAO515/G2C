-- local runtime only: refuse while any password hash exists; then restore 0064 (0063's invitation guard).
LOCK TABLE public.cj_message_scope,public.cj_signin_password IN ACCESS EXCLUSIVE MODE;
DO $$ BEGIN
    IF EXISTS (SELECT 1 FROM public.cj_signin_password) THEN
        RAISE EXCEPTION 'signin_password down refused: password hashes exist';
    END IF;
END $$;
DROP POLICY signin_worker_floor ON public.cj_message_scope;
DROP POLICY signin_worker_floor_read ON public.cj_message_scope;
REVOKE SELECT(scope,demo_session_floor), UPDATE(demo_session_floor) ON public.cj_message_scope FROM cj_signin_worker;
DROP TABLE public.cj_signin_password;
DROP FUNCTION public.cj_signin_password_guard();
CREATE OR REPLACE FUNCTION public.cj_demo_guard_invitation() RETURNS trigger
 LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,pg_temp AS $$
BEGIN
    IF current_user='cj_m1_runtime' THEN
        IF TG_OP='INSERT' THEN
            IF ROW(NEW.demo_invite_digest,NEW.demo_invite_expires_at,NEW.demo_session_floor,NEW.demo_revoked_at)
                IS DISTINCT FROM ROW(NULL::text,NULL::timestamptz,NULL::bigint,NULL::timestamptz) THEN
                RAISE EXCEPTION USING ERRCODE='42501', MESSAGE='operator invitation required';
            END IF;
        ELSIF ROW(NEW.demo_invite_digest,NEW.demo_invite_expires_at,NEW.demo_session_floor,NEW.demo_revoked_at)
            IS DISTINCT FROM ROW(OLD.demo_invite_digest,OLD.demo_invite_expires_at,OLD.demo_session_floor,OLD.demo_revoked_at) THEN
            RAISE EXCEPTION USING ERRCODE='42501', MESSAGE='operator invitation required';
        END IF;
    END IF;
    RETURN NEW;
END;
$$;
REVOKE EXECUTE ON FUNCTION public.cj_demo_guard_invitation() FROM PUBLIC;
