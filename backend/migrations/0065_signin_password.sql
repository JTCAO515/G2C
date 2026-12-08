-- local runtime only: email + password sign-in (#2540, ADR-0013, contract ACCOUNT-SIGNIN@1.1).
-- Decision: two cross-scope exceptions outside ADR-0007 section 2, approved by 总控「G2C - 61」2026-12-08 under JT's
-- pre-authorization (ADR-0013 sections 6 and 9), both for the worker-only role cj_signin_worker of 0063:
--  1. cj_signin_password: one password hash per account (scope), with its failure count and cooldown. The worker may
--     read it, insert a hash for a bound account, and update the hash, the count and the cooldown; never delete.
--  2. cj_message_scope, one column: the worker may raise demo_session_floor of a formal account (no invitation digest,
--     pool state bound) and read that column. The trigger ignores the value written and stores
--     greatest(old, floor(epoch of clock_timestamp()) + 1): the floor only rises, every other column stays, and an
--     invitation account is never touched. Effect: after a password reset every older session is refused.
-- The role stays NOINHERIT/NOBYPASSRLS without DELETE/TRUNCATE, no SECURITY DEFINER is used, and Hong Kong keeps it
-- NOLOGIN (deploy/hk/demo_schema.py) until JT provisions a credential. cj_m1_runtime has no privilege on the new table.
--
-- Hash format (ADR-0013 section 5): $scrypt$ln=17,r=8,p=1$<16-byte salt>$<32-byte hash>, standard base64 without
-- padding; the parameters are part of the value so they can be raised later. No password or email is stored.
--
-- Cleanup (cj_local_cleanup): account erasure deletes the account's password row in the same transaction as its
-- identities (cj_auth.signin_cleanup, SHARE on identity, password, challenge in that order). No retention period of
-- its own: the row lives as long as the account.
CREATE TABLE public.cj_signin_password (
 scope text PRIMARY KEY REFERENCES public.cj_signin_pool(scope),
 password_hash text NOT NULL CHECK (password_hash ~ '^[$]scrypt[$]ln=[0-9]{1,2},r=[0-9]{1,2},p=[0-9]{1,2}[$][A-Za-z0-9+/]{22}[$][A-Za-z0-9+/]{43}$'),
 updated_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 failed_count integer NOT NULL DEFAULT 0 CHECK (failed_count BETWEEN 0 AND 1000000),
 cooldown_until timestamptz
);

CREATE FUNCTION public.cj_signin_password_guard() RETURNS trigger
 LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,pg_temp AS $$
BEGIN
    IF TG_OP='INSERT' THEN
        IF NOT EXISTS (SELECT 1 FROM public.cj_signin_pool WHERE scope=NEW.scope AND state='bound') THEN
            RAISE EXCEPTION USING ERRCODE='42501', MESSAGE='password requires a bound pool account';
        END IF;
        IF NEW.failed_count<>0 OR NEW.cooldown_until IS NOT NULL THEN
            RAISE EXCEPTION USING ERRCODE='42501', MESSAGE='new password starts clear';
        END IF;
        NEW.updated_at := clock_timestamp();
        RETURN NEW;
    END IF;
    IF NEW.scope IS DISTINCT FROM OLD.scope OR NEW.updated_at IS DISTINCT FROM OLD.updated_at THEN
        RAISE EXCEPTION USING ERRCODE='42501', MESSAGE='password row identity is immutable';
    END IF;
    IF NEW.password_hash IS DISTINCT FROM OLD.password_hash THEN
        -- A new hash (setup or reset) always clears the count and the cooldown.
        IF NEW.failed_count<>0 OR NEW.cooldown_until IS NOT NULL THEN
            RAISE EXCEPTION USING ERRCODE='42501', MESSAGE='new password starts clear';
        END IF;
        NEW.updated_at := clock_timestamp();
        RETURN NEW;
    END IF;
    IF NEW.failed_count NOT IN (0, OLD.failed_count, OLD.failed_count+1) THEN
        RAISE EXCEPTION USING ERRCODE='42501', MESSAGE='failure count may only count one or clear';
    END IF;
    IF NEW.cooldown_until IS DISTINCT FROM OLD.cooldown_until AND NEW.cooldown_until IS NOT NULL
       AND NEW.cooldown_until > clock_timestamp() + interval '4 hours' THEN
        RAISE EXCEPTION USING ERRCODE='42501', MESSAGE='cooldown is at most four hours';
    END IF;
    RETURN NEW;
END;
$$;
REVOKE ALL ON FUNCTION public.cj_signin_password_guard() FROM PUBLIC;
CREATE TRIGGER cj_signin_password_guard BEFORE INSERT OR UPDATE ON public.cj_signin_password
 FOR EACH ROW EXECUTE FUNCTION public.cj_signin_password_guard();
CREATE TRIGGER cj_signin_password_no_truncate BEFORE TRUNCATE ON public.cj_signin_password
 FOR EACH STATEMENT EXECUTE FUNCTION public.cj_signin_reject_truncate();

ALTER TABLE public.cj_signin_password ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.cj_signin_password FORCE ROW LEVEL SECURITY;
REVOKE ALL ON public.cj_signin_password FROM PUBLIC;

-- Signing worker: read, set for a bound account (trigger), count/clear/reset only while the account is bound.
CREATE POLICY signin_worker_read ON public.cj_signin_password FOR SELECT TO cj_signin_worker USING (true);
CREATE POLICY signin_worker_set ON public.cj_signin_password FOR INSERT TO cj_signin_worker WITH CHECK (true);
CREATE POLICY signin_worker_update ON public.cj_signin_password FOR UPDATE TO cj_signin_worker
 USING (EXISTS (SELECT 1 FROM public.cj_signin_pool p WHERE p.scope=cj_signin_password.scope AND p.state='bound'))
 WITH CHECK (true);
GRANT SELECT, INSERT(scope,password_hash), UPDATE(password_hash,failed_count,cooldown_until)
 ON public.cj_signin_password TO cj_signin_worker;

-- Account erasure (same original account operation as every other hook).
CREATE POLICY signin_cleanup_read ON public.cj_signin_password FOR SELECT TO cj_local_cleanup
 USING (scope=nullif(current_setting('cj.cleanup_scope',true),'') AND current_setting('cj.cleanup_purpose',true)='account');
CREATE POLICY signin_cleanup_erase ON public.cj_signin_password FOR DELETE TO cj_local_cleanup
 USING (scope=nullif(current_setting('cj.cleanup_scope',true),'') AND current_setting('cj.cleanup_purpose',true)='account'
  AND EXISTS (SELECT 1 FROM public.cj_cleanup_operation o WHERE o.subject_digest=nullif(current_setting('cj.cleanup_subject',true),'')
   AND o.operation_id=nullif(current_setting('cj.cleanup_operation',true),'') AND o.purpose='account' AND NOT o.blocked));
GRANT SELECT, DELETE ON public.cj_signin_password TO cj_local_cleanup;

-- Exception 2: raise demo_session_floor of a bound formal account, nothing else.
GRANT SELECT(scope,demo_session_floor), UPDATE(demo_session_floor) ON public.cj_message_scope TO cj_signin_worker;
CREATE POLICY signin_worker_floor_read ON public.cj_message_scope FOR SELECT TO cj_signin_worker
 USING (demo_invite_digest IS NULL AND demo_session_floor IS NOT NULL
  AND EXISTS (SELECT 1 FROM public.cj_signin_pool p WHERE p.scope=cj_message_scope.scope AND p.state='bound'));
CREATE POLICY signin_worker_floor ON public.cj_message_scope FOR UPDATE TO cj_signin_worker
 USING (demo_invite_digest IS NULL AND demo_session_floor IS NOT NULL
  AND EXISTS (SELECT 1 FROM public.cj_signin_pool p WHERE p.scope=cj_message_scope.scope AND p.state='bound'))
 WITH CHECK (demo_invite_digest IS NULL AND demo_session_floor IS NOT NULL);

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
