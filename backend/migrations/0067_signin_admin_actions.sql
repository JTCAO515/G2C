-- local runtime only: staff actions on formal sign-in accounts, part 2 (#1883 user admin P3,
-- coord/design-signin-A/USER-ADMIN-SCOPE.md sections 1 and 3). Migration number 0067 assigned by 总控「G2C - 61」.
-- Decision: the cross-scope exception of 0066 (scope draft Q0, option 1, approved 2026-12-08), extended to the
-- writes the draft lists for cj_signin_admin: UPDATE(demo_revoked_at, demo_session_floor) of a formal account.
--
-- cj_signin_admin may now, for a bound pool account without an invitation digest (the rows 0066 lets it read):
--  * end every session: raise demo_session_floor;
--  * suspend: set demo_revoked_at (issuance, renewal and business admission already refuse a revoked row);
--  * resume: clear demo_revoked_at, which also raises the floor so no older session comes back.
-- It still holds no DELETE or TRUNCATE and touches no other column, table or account.
--
-- One guard for cj_message_scope: cj_demo_guard_invitation (0049, 0063, 0065) gains a cj_signin_admin branch beside
-- 0065's cj_signin_worker branch; no parallel trigger. The branches are chosen by current_user, so each role keeps
-- exactly its own rules: the worker may only raise the floor; the admin may only (a) raise the floor, (b) move
-- demo_revoked_at between NULL and the clock, (c) on resume, both. Values written are ignored: a raised floor is
-- greatest(old, the clock + 1 second) and a suspension time is the clock, as in 0065. Every other role (including
-- the operator scripts of deploy/hk/demo_accounts.py, which run as the migration owner) is unaffected.
--
-- Staff audit: cj_signin_staff_audit accepts the actions revoke_sessions, suspend and resume, each naming the
-- account (a bound one when written, policy; account erasure later clears it as for lookup rows). Order in
-- cj_auth.signin_admin: the audit row is inserted first, then the account row is updated, in one READ COMMITTED
-- transaction, so an account erasure (SHARE ROW EXCLUSIVE on the audit table, then the pool row) either finishes
-- first and the write finds no bound account, or waits for it; no lock cycle.
--
-- Also read: cj_signin_password (scope, updated_at) of bound accounts, so the list shows the password method that
-- 0065 added (scope draft section 2); never the hash, the failure count or the cooldown.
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
    ELSIF current_user='cj_signin_admin' THEN
        -- 0067: staff end sessions, suspend or resume a formal account; nothing else.
        IF TG_OP<>'UPDATE' OR OLD.demo_invite_digest IS NOT NULL OR OLD.demo_session_floor IS NULL
           OR ROW(NEW.scope,NEW.demo_invite_digest,NEW.demo_invite_expires_at)
              IS DISTINCT FROM ROW(OLD.scope,OLD.demo_invite_digest,OLD.demo_invite_expires_at)
           OR (OLD.demo_revoked_at IS NOT NULL AND NEW.demo_revoked_at IS NOT NULL
               AND NEW.demo_revoked_at IS DISTINCT FROM OLD.demo_revoked_at) THEN
            RAISE EXCEPTION USING ERRCODE='42501', MESSAGE='staff action on a formal account only';
        END IF;
        IF OLD.demo_revoked_at IS NULL AND NEW.demo_revoked_at IS NOT NULL THEN
            NEW.demo_revoked_at := clock_timestamp();
        END IF;
        IF NEW.demo_session_floor IS DISTINCT FROM OLD.demo_session_floor
           OR (OLD.demo_revoked_at IS NOT NULL AND NEW.demo_revoked_at IS NULL) THEN
            NEW.demo_session_floor := greatest(OLD.demo_session_floor,
                                               floor(extract(epoch FROM clock_timestamp()))::bigint + 1);
        END IF;
    END IF;
    RETURN NEW;
END;
$$;
REVOKE EXECUTE ON FUNCTION public.cj_demo_guard_invitation() FROM PUBLIC;

CREATE POLICY signin_admin_act ON public.cj_message_scope FOR UPDATE TO cj_signin_admin
 USING (demo_invite_digest IS NULL AND demo_session_floor IS NOT NULL
  AND EXISTS (SELECT 1 FROM public.cj_signin_pool p WHERE p.scope=cj_message_scope.scope AND p.state='bound'))
 WITH CHECK (demo_invite_digest IS NULL AND demo_session_floor IS NOT NULL);
GRANT UPDATE(demo_revoked_at,demo_session_floor) ON public.cj_message_scope TO cj_signin_admin;

ALTER TABLE public.cj_signin_staff_audit DROP CONSTRAINT cj_signin_staff_audit_action_check;
ALTER TABLE public.cj_signin_staff_audit DROP CONSTRAINT cj_signin_staff_audit_check;
ALTER TABLE public.cj_signin_staff_audit ADD CONSTRAINT cj_signin_staff_audit_action_check
 CHECK (action IN ('list','lookup','revoke_sessions','suspend','resume'));
ALTER TABLE public.cj_signin_staff_audit ADD CONSTRAINT cj_signin_staff_audit_check
 CHECK (action<>'list' OR scope IS NULL);
DROP POLICY signin_admin_audit ON public.cj_signin_staff_audit;
-- A row names no account or a bound one, never a retired (erased) one; a write always names its account.
CREATE POLICY signin_admin_audit ON public.cj_signin_staff_audit FOR INSERT TO cj_signin_admin
 WITH CHECK ((action IN ('list','lookup') OR scope IS NOT NULL)
  AND (scope IS NULL OR EXISTS (SELECT 1 FROM public.cj_signin_pool p
   WHERE p.scope=cj_signin_staff_audit.scope AND p.state='bound')));

CREATE POLICY signin_admin_read ON public.cj_signin_password FOR SELECT TO cj_signin_admin
 USING (EXISTS (SELECT 1 FROM public.cj_signin_pool p WHERE p.scope=cj_signin_password.scope AND p.state='bound'));
GRANT SELECT(scope,updated_at) ON public.cj_signin_password TO cj_signin_admin;
