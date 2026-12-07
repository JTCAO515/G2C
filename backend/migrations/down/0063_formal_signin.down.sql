-- local runtime only: refuse while any formal sign-in record or pool account exists; then restore 0062.
LOCK TABLE public.cj_message_scope,public.cj_signin_pool,public.cj_signin_identity,public.cj_signin_challenge,
 public.cj_signin_revocation IN ACCESS EXCLUSIVE MODE;
DO $$ BEGIN
    IF EXISTS (SELECT 1 FROM public.cj_signin_pool) OR EXISTS (SELECT 1 FROM public.cj_signin_identity)
       OR EXISTS (SELECT 1 FROM public.cj_signin_challenge) OR EXISTS (SELECT 1 FROM public.cj_signin_revocation)
       OR EXISTS (SELECT 1 FROM public.cj_message_scope
                  WHERE demo_invite_digest IS NULL AND demo_invite_expires_at IS NOT NULL) THEN
        RAISE EXCEPTION 'formal_signin down refused: sign-in records or pool accounts exist';
    END IF;
END $$;
DROP TABLE public.cj_signin_revocation;
DROP TABLE public.cj_signin_challenge;
DROP TABLE public.cj_signin_identity;
DROP TABLE public.cj_signin_pool;
DROP FUNCTION public.cj_signin_reject_truncate();
DROP FUNCTION public.cj_signin_revocation_guard();
DROP FUNCTION public.cj_signin_challenge_guard();
DROP FUNCTION public.cj_signin_identity_guard();
DROP FUNCTION public.cj_signin_pool_transition();
CREATE OR REPLACE FUNCTION public.cj_demo_guard_invitation() RETURNS trigger
 LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,pg_temp AS $$
BEGIN
    IF current_user='cj_m1_runtime' THEN
        IF TG_OP='INSERT' THEN
            IF NEW.demo_invite_digest IS NOT NULL THEN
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
ALTER TABLE public.cj_message_scope
 DROP CONSTRAINT cj_demo_invitation_shape,
 ADD CONSTRAINT cj_demo_invitation_shape CHECK (
    (demo_invite_digest IS NULL AND demo_invite_expires_at IS NULL AND demo_session_floor IS NULL
     AND demo_revoked_at IS NULL)
    OR (
      scope ~ '^local:https://local[.]g2c[.]invalid:m4-synthetic-demo-[a-z0-9]{12}$'
      AND demo_invite_digest IS NOT NULL AND demo_invite_digest ~ '^[a-f0-9]{64}$'
      AND demo_invite_expires_at IS NOT NULL AND demo_invite_expires_at <= '2027-02-01T00:00:00+08:00'::timestamptz
      AND demo_session_floor IS NOT NULL AND demo_session_floor>=0
    )
 );
REVOKE USAGE ON SCHEMA public FROM cj_signin_worker;
DROP ROLE cj_signin_worker;
