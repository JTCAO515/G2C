-- local runtime only: refuse while any staff write row exists (audit is append-only); then restore 0066 (0065's guard).
LOCK TABLE public.cj_message_scope,public.cj_signin_staff_audit IN ACCESS EXCLUSIVE MODE;
DO $$ BEGIN
    IF EXISTS (SELECT 1 FROM public.cj_signin_staff_audit WHERE action NOT IN ('list','lookup')) THEN
        RAISE EXCEPTION 'signin_admin_actions down refused: staff write audit rows exist';
    END IF;
END $$;
REVOKE SELECT(scope,updated_at) ON public.cj_signin_password FROM cj_signin_admin;
DROP POLICY signin_admin_read ON public.cj_signin_password;
DROP POLICY signin_admin_audit ON public.cj_signin_staff_audit;
CREATE POLICY signin_admin_audit ON public.cj_signin_staff_audit FOR INSERT TO cj_signin_admin
 WITH CHECK (scope IS NULL OR EXISTS (SELECT 1 FROM public.cj_signin_pool p
  WHERE p.scope=cj_signin_staff_audit.scope AND p.state='bound'));
ALTER TABLE public.cj_signin_staff_audit DROP CONSTRAINT cj_signin_staff_audit_check;
ALTER TABLE public.cj_signin_staff_audit DROP CONSTRAINT cj_signin_staff_audit_action_check;
ALTER TABLE public.cj_signin_staff_audit ADD CONSTRAINT cj_signin_staff_audit_action_check
 CHECK (action IN ('list','lookup'));
ALTER TABLE public.cj_signin_staff_audit ADD CONSTRAINT cj_signin_staff_audit_check
 CHECK (action='lookup' OR scope IS NULL);
REVOKE UPDATE(demo_revoked_at,demo_session_floor) ON public.cj_message_scope FROM cj_signin_admin;
DROP POLICY signin_admin_act ON public.cj_message_scope;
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
    ELSIF current_user='cj_signin_worker' THEN
        -- 0065 exception 2: only a formal account's session floor, only upwards, to the clock at the row write.
        IF TG_OP<>'UPDATE' OR OLD.demo_invite_digest IS NOT NULL OR OLD.demo_session_floor IS NULL
           OR ROW(NEW.scope,NEW.demo_invite_digest,NEW.demo_invite_expires_at,NEW.demo_revoked_at)
              IS DISTINCT FROM ROW(OLD.scope,OLD.demo_invite_digest,OLD.demo_invite_expires_at,OLD.demo_revoked_at) THEN
            RAISE EXCEPTION USING ERRCODE='42501', MESSAGE='session floor of a formal account only';
        END IF;
        NEW.demo_session_floor := greatest(OLD.demo_session_floor,
                                           floor(extract(epoch FROM clock_timestamp()))::bigint + 1);
    END IF;
    RETURN NEW;
END;
$$;
REVOKE EXECUTE ON FUNCTION public.cj_demo_guard_invitation() FROM PUBLIC;
