-- local runtime only: refuse while any cj_account row exists; then restore 0080 (#2563, ADR-0019).
LOCK TABLE public.cj_account, public.cj_signin_pool, public.cj_message_scope,
 public.cj_local_run_protection, public.cj_local_metered_profile,
 public.cj_message_context_profile, public.cj_message_delivery, public.cj_run_record,
 public.cj_usage_ledger_candidate, public.cj_native4_usage_profile IN ACCESS EXCLUSIVE MODE;
DO $$ BEGIN
    IF row_security_active('public.cj_account')
       OR current_setting('transaction_isolation') NOT IN ('read committed', 'read uncommitted') THEN
        RAISE EXCEPTION '0081 down requires complete visibility and a fresh snapshot';
    END IF;
    IF EXISTS (SELECT 1 FROM public.cj_account) THEN
        RAISE EXCEPTION 'cj_account_roster down refused: cj_account rows exist';
    END IF;
END $$;

REVOKE EXECUTE ON FUNCTION public.cj_account_provision_ledger(text, text, bigint, bigint, integer, integer, integer, integer, integer, boolean) FROM cj_m1_runtime;
DROP FUNCTION public.cj_account_provision_ledger(text, text, bigint, bigint, integer, integer, integer, integer, integer, boolean);
REVOKE EXECUTE ON FUNCTION public.cj_account_provision_dynamic(text, timestamptz) FROM cj_signin_worker;
DROP FUNCTION public.cj_account_provision_dynamic(text, timestamptz);

-- Restore 0067 cj_demo_guard_invitation() verbatim.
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

DROP POLICY account_provisioner_read ON public.cj_account_fence;
REVOKE SELECT(owner_digest, namespace_digests) ON public.cj_account_fence FROM cj_account_provisioner;
DROP POLICY account_provisioner_insert ON public.cj_native4_usage_profile;
DROP POLICY account_provisioner_read ON public.cj_native4_usage_profile;
REVOKE SELECT(scope, ledger_scope, policy),
 INSERT(scope, ledger_scope, policy) ON public.cj_native4_usage_profile FROM cj_account_provisioner;
DROP POLICY account_provisioner_insert ON public.cj_usage_ledger_candidate;
DROP POLICY account_provisioner_read ON public.cj_usage_ledger_candidate;
REVOKE SELECT(scope_id, format_version, ledger),
 INSERT(scope_id, revision, format_version, ledger) ON public.cj_usage_ledger_candidate FROM cj_account_provisioner;
DROP POLICY account_provisioner_read ON public.cj_run_record;
REVOKE SELECT(scope, status) ON public.cj_run_record FROM cj_account_provisioner;
DROP POLICY account_provisioner_read ON public.cj_message_delivery;
REVOKE SELECT(scope, acknowledged) ON public.cj_message_delivery FROM cj_account_provisioner;
DROP POLICY account_provisioner_insert ON public.cj_message_context_profile;
DROP POLICY account_provisioner_read ON public.cj_message_context_profile;
REVOKE SELECT(scope, version), INSERT(scope, version) ON public.cj_message_context_profile FROM cj_account_provisioner;
DROP POLICY account_provisioner_insert ON public.cj_local_metered_profile;
DROP POLICY account_provisioner_read ON public.cj_local_metered_profile;
REVOKE SELECT(scope, version), INSERT(scope, version) ON public.cj_local_metered_profile FROM cj_account_provisioner;
DROP POLICY account_provisioner_insert ON public.cj_local_run_protection;
DROP POLICY account_provisioner_read ON public.cj_local_run_protection;
REVOKE SELECT(scope, version), INSERT(scope, version) ON public.cj_local_run_protection FROM cj_account_provisioner;
DROP POLICY account_provisioner_lock ON public.cj_message_scope;
DROP POLICY account_provisioner_insert ON public.cj_message_scope;
DROP POLICY account_provisioner_read ON public.cj_message_scope;
REVOKE SELECT(scope, demo_invite_digest, demo_invite_expires_at, demo_session_floor, demo_revoked_at),
 INSERT(scope, demo_invite_expires_at, demo_session_floor),
 UPDATE(scope) ON public.cj_message_scope FROM cj_account_provisioner;
DROP POLICY account_provisioner_read ON public.cj_signin_pool;
REVOKE SELECT(scope, state) ON public.cj_signin_pool FROM cj_account_provisioner;
DROP POLICY signin_worker_provision ON public.cj_signin_pool;
REVOKE INSERT(scope) ON public.cj_signin_pool FROM cj_signin_worker;

DROP TABLE public.cj_account;
DROP FUNCTION public.cj_account_transition();
REVOKE USAGE ON SCHEMA public FROM cj_account_provisioner;
DROP ROLE cj_account_provisioner;
