-- local runtime only: formal account roster table public.cj_account (#2563, ADR-0019).
-- Decision: JT signed off #2563 on 2026-12-25 (ADR-0019, migration 0081). Replaces the 256-entry env-var roster
-- (CJ_BETA_DEMO_SUBJECTS_JSON) as the authoritative "who is a user" source, eliminating static pool exhaustion and
-- downtime pool building while staying 100% backward-compatible with cj_signin_pool, cj_signin_identity,
-- cj_signin_password, cj_signin_staff_audit, and existing invitation accounts.
--
-- Security & least-privilege model (same paradigm as 0063, 0066, 0067, 0080):
--  * Zero PII: stores only scope, subject, source, state, lifecycle timestamps, and optional expires_at.
--    No raw email, phone number, name, or external provider subject is stored.
--  * ENABLE + FORCE ROW LEVEL SECURITY, REVOKE ALL FROM PUBLIC, column-level grants only (zero table-level grants),
--    zero DELETE or TRUNCATE for any application role.
--  * cj_m1_runtime: SELECT(scope, subject, state, expires_at) strictly scoped to cj.message_scope (no enumeration).
--  * cj_signin_worker: SELECT all roster columns; INSERT(scope, subject, source, expires_at) for source='dynamic'
--    (or source='pool_backfill' when cj_signin_pool already holds the scope); plus INSERT(scope) on cj_signin_pool
--    gated by RLS to scopes already registered in cj_account as source='dynamic' AND state='active'.
--    cj_signin_worker gains NO new privilege on cj_message_scope (0065 boundary preserved verbatim).
--  * cj_local_cleanup: SELECT + UPDATE(state) only under an active original account cleanup operation (erased only).
--  * cj_signin_admin: SELECT all roster columns + UPDATE(state) strictly between active and suspended (never erased).
--  * Dedicated NOLOGIN non-superuser role cj_account_provisioner (zero members; Hong Kong keeps it NOLOGIN everywhere,
--    matching cj_signin_email_match in 0066) owns the single SECURITY DEFINER function
--    public.cj_account_provision_dynamic(p_scope, p_expires_at), fixed search_path, EXECUTE granted solely to
--    cj_signin_worker. It initializes cj_message_scope (no digest, floor 0, expiry <= 2027-02-01), marker tables
--    cj_local_run_protection / cj_local_metered_profile, and cj_message_context_profile ('message-travel.1') for a
--    bound, active, dynamic cj_account row only.
--  * The same NOLOGIN role owns public.cj_account_provision_ledger(...) (EXECUTE granted solely to cj_m1_runtime),
--    which lazily creates an initial immutable cj_usage_ledger_candidate row (and cj_native4_usage_profile row on
--    format-2 creation) for the caller's own bound cj.message_scope / cj.usage_scope when source='dynamic',
--    state='active', and budget/limits are within approved bounds (budget 1..800). It NEVER refills, resets, or
--    upgrades an existing ledger.
--
-- Idempotent backfill inside this migration:
--  * Bound/retired rows in cj_signin_pool -> source='pool_backfill' (unbound slots are NOT users and are skipped).
--  * Invitation rows in cj_message_scope (demo_invite_digest IS NOT NULL, not in cj_signin_pool) -> 'invite_backfill'.
--  * demo_revoked_at IS NOT NULL -> state='suspended'; pool retired or retired account fence -> state='erased'.

CREATE ROLE cj_account_provisioner NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS;
GRANT USAGE ON SCHEMA public TO cj_account_provisioner;

CREATE TABLE public.cj_account (
 scope text PRIMARY KEY CHECK (
   scope ~ '^local:https://local[.]g2c[.]invalid:m4-synthetic-[a-z0-9-]{1,80}$'
 ),
 subject text NOT NULL UNIQUE CHECK (
   subject ~ '^m4-synthetic-[a-z0-9-]{1,80}$'
   AND scope = 'local:https://local.g2c.invalid:' || subject
 ),
 source text NOT NULL CHECK (source IN ('pool_backfill','invite_backfill','dynamic','env_canary')),
 state text NOT NULL DEFAULT 'active' CHECK (state IN ('active','suspended','erased')),
 created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 updated_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 suspended_at timestamptz,
 erased_at timestamptz,
 expires_at timestamptz,
 CHECK ((state='active' AND suspended_at IS NULL AND erased_at IS NULL)
     OR (state='suspended' AND suspended_at IS NOT NULL AND erased_at IS NULL)
     OR (state='erased' AND erased_at IS NOT NULL))
);
CREATE INDEX cj_account_state_created ON public.cj_account(state, created_at);
CREATE INDEX cj_account_dynamic_created ON public.cj_account(created_at) WHERE source = 'dynamic';

CREATE FUNCTION public.cj_account_transition() RETURNS trigger
 LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,pg_temp AS $$
BEGIN
    IF TG_OP='INSERT' THEN
        IF NEW.state<>'active' OR NEW.suspended_at IS NOT NULL OR NEW.erased_at IS NOT NULL THEN
            RAISE EXCEPTION USING ERRCODE='42501', MESSAGE='accounts start active';
        END IF;
        NEW.created_at := clock_timestamp();
        NEW.updated_at := NEW.created_at;
        RETURN NEW;
    END IF;
    IF (NEW.scope, NEW.subject, NEW.source, NEW.created_at)
       IS DISTINCT FROM (OLD.scope, OLD.subject, OLD.source, OLD.created_at) THEN
        RAISE EXCEPTION USING ERRCODE='42501', MESSAGE='account identity is immutable';
    END IF;
    IF OLD.state='erased' THEN
        RAISE EXCEPTION USING ERRCODE='42501', MESSAGE='erased account is immutable';
    END IF;
    IF current_user IN ('cj_signin_worker','cj_local_cleanup','cj_signin_admin')
       AND NEW.expires_at IS DISTINCT FROM OLD.expires_at THEN
        RAISE EXCEPTION USING ERRCODE='42501', MESSAGE='account expiry is operator-managed';
    END IF;
    IF OLD.state='active' AND NEW.state='suspended' THEN
        NEW.suspended_at := clock_timestamp();
        NEW.erased_at := NULL;
    ELSIF OLD.state='suspended' AND NEW.state='active' THEN
        NEW.suspended_at := NULL;
        NEW.erased_at := NULL;
    ELSIF NEW.state='erased' THEN
        NEW.suspended_at := OLD.suspended_at;
        NEW.erased_at := clock_timestamp();
    ELSIF NEW.state=OLD.state THEN
        NEW.suspended_at := OLD.suspended_at;
        NEW.erased_at := OLD.erased_at;
    ELSE
        RAISE EXCEPTION USING ERRCODE='42501', MESSAGE='account transition refused';
    END IF;
    NEW.updated_at := greatest(OLD.updated_at, clock_timestamp());
    RETURN NEW;
END;
$$;
REVOKE ALL ON FUNCTION public.cj_account_transition() FROM PUBLIC;
CREATE TRIGGER cj_account_transition BEFORE INSERT OR UPDATE ON public.cj_account
 FOR EACH ROW EXECUTE FUNCTION public.cj_account_transition();
CREATE TRIGGER cj_account_no_truncate BEFORE TRUNCATE ON public.cj_account
 FOR EACH STATEMENT EXECUTE FUNCTION public.cj_signin_reject_truncate();

-- Idempotent backfill of existing accounts (starts active, then transitions suspended/erased via trigger).
INSERT INTO public.cj_account(scope, subject, source, expires_at)
SELECT p.scope, split_part(p.scope, ':', 4), 'pool_backfill', m.demo_invite_expires_at
FROM public.cj_signin_pool p
LEFT JOIN public.cj_message_scope m USING (scope)
WHERE p.state IN ('bound','retired')
  AND p.scope ~ '^local:https://local[.]g2c[.]invalid:m4-synthetic-[a-z0-9-]{1,80}$'
ON CONFLICT (scope) DO NOTHING;

INSERT INTO public.cj_account(scope, subject, source, expires_at)
SELECT m.scope, split_part(m.scope, ':', 4), 'invite_backfill', m.demo_invite_expires_at
FROM public.cj_message_scope m
WHERE m.demo_invite_digest IS NOT NULL
  AND NOT EXISTS (SELECT 1 FROM public.cj_signin_pool p WHERE p.scope = m.scope)
  AND m.scope ~ '^local:https://local[.]g2c[.]invalid:m4-synthetic-[a-z0-9-]{1,80}$'
ON CONFLICT (scope) DO NOTHING;

UPDATE public.cj_account a
SET state = 'suspended'
FROM public.cj_message_scope m
WHERE a.scope = m.scope
  AND a.state = 'active'
  AND m.demo_revoked_at IS NOT NULL;

UPDATE public.cj_account a
SET state = 'erased'
WHERE a.state IN ('active','suspended')
  AND (EXISTS (SELECT 1 FROM public.cj_signin_pool p WHERE p.scope = a.scope AND p.state = 'retired')
       OR NOT public.cj_account_scope_current(a.scope));

ALTER TABLE public.cj_account ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.cj_account FORCE ROW LEVEL SECURITY;
REVOKE ALL ON public.cj_account FROM PUBLIC;

-- Runtime: strict single-account read only (no enumeration, no writes).
CREATE POLICY account_runtime_read ON public.cj_account FOR SELECT TO cj_m1_runtime
 USING (scope = nullif(current_setting('cj.message_scope', true), ''));
GRANT SELECT(scope, subject, source, state, expires_at) ON public.cj_account TO cj_m1_runtime;

-- Signing worker: read and register dynamic accounts (or backfill an already-existing pool row); no UPDATE/DELETE.
CREATE POLICY account_worker_read ON public.cj_account FOR SELECT TO cj_signin_worker USING (true);
CREATE POLICY account_worker_register ON public.cj_account FOR INSERT TO cj_signin_worker
 WITH CHECK (state='active' AND suspended_at IS NULL AND erased_at IS NULL
  AND (source='dynamic'
       OR (source='pool_backfill'
           AND EXISTS (SELECT 1 FROM public.cj_signin_pool p WHERE p.scope=cj_account.scope))));
GRANT SELECT(scope, subject, source, state, created_at, updated_at, suspended_at, erased_at, expires_at),
 INSERT(scope, subject, source, expires_at) ON public.cj_account TO cj_signin_worker;

-- Allow the signing worker to provision a matching unbound pool row ONLY for an active dynamic cj_account row.
CREATE POLICY signin_worker_provision ON public.cj_signin_pool FOR INSERT TO cj_signin_worker
 WITH CHECK (state='unbound' AND bound_at IS NULL AND retired_at IS NULL
  AND EXISTS (SELECT 1 FROM public.cj_account a
   WHERE a.scope=cj_signin_pool.scope AND a.source='dynamic' AND a.state='active'));
GRANT INSERT(scope) ON public.cj_signin_pool TO cj_signin_worker;

-- Account erasure (same original account operation as every other CLEANUP@1.1 hook).
CREATE POLICY account_cleanup_read ON public.cj_account FOR SELECT TO cj_local_cleanup
 USING (scope = nullif(current_setting('cj.cleanup_scope', true), '')
  AND current_setting('cj.cleanup_purpose', true) = 'account');
CREATE POLICY account_cleanup_erase ON public.cj_account FOR UPDATE TO cj_local_cleanup
 USING (scope = nullif(current_setting('cj.cleanup_scope', true), '')
  AND current_setting('cj.cleanup_purpose', true) = 'account'
  AND EXISTS (SELECT 1 FROM public.cj_cleanup_operation o
   WHERE o.subject_digest = nullif(current_setting('cj.cleanup_subject', true), '')
     AND o.operation_id = nullif(current_setting('cj.cleanup_operation', true), '')
     AND o.purpose = 'account' AND NOT o.blocked))
 WITH CHECK (state = 'erased');
GRANT SELECT(scope, subject, source, state, erased_at), UPDATE(state) ON public.cj_account TO cj_local_cleanup;

-- Staff admin: read roster and suspend/resume (never erase, insert or delete).
CREATE POLICY account_admin_read ON public.cj_account FOR SELECT TO cj_signin_admin USING (true);
CREATE POLICY account_admin_state ON public.cj_account FOR UPDATE TO cj_signin_admin
 USING (state IN ('active','suspended'))
 WITH CHECK (state IN ('active','suspended'));
GRANT SELECT(scope, subject, source, state, created_at, updated_at, suspended_at, erased_at, expires_at),
 UPDATE(state) ON public.cj_account TO cj_signin_admin;

-- Dynamic account scope/profile initializer (0066 SECURITY DEFINER pattern, NOLOGIN owner, fixed search_path).
CREATE POLICY account_provisioner_read ON public.cj_account FOR SELECT TO cj_account_provisioner
 USING (source='dynamic');
GRANT SELECT(scope, source, state, expires_at) ON public.cj_account TO cj_account_provisioner;

CREATE POLICY account_provisioner_read ON public.cj_signin_pool FOR SELECT TO cj_account_provisioner
 USING (state='bound'
  AND EXISTS (SELECT 1 FROM public.cj_account a
   WHERE a.scope=cj_signin_pool.scope AND a.source='dynamic' AND a.state='active'));
GRANT SELECT(scope, state) ON public.cj_signin_pool TO cj_account_provisioner;

CREATE POLICY account_provisioner_read ON public.cj_message_scope FOR SELECT TO cj_account_provisioner
 USING (demo_invite_digest IS NULL
  AND EXISTS (SELECT 1 FROM public.cj_account a
   WHERE a.scope=cj_message_scope.scope AND a.source='dynamic' AND a.state='active'));
CREATE POLICY account_provisioner_insert ON public.cj_message_scope FOR INSERT TO cj_account_provisioner
 WITH CHECK (demo_invite_digest IS NULL AND demo_revoked_at IS NULL AND demo_session_floor=0
  AND demo_invite_expires_at IS NOT NULL
  AND EXISTS (SELECT 1 FROM public.cj_account a
   WHERE a.scope=cj_message_scope.scope AND a.source='dynamic' AND a.state='active'));
-- UPDATE(scope) is strictly for the SELECT ... FOR UPDATE row lock inside cj_message_context_activation_guard();
-- cj_demo_guard_invitation() refuses any column value change by cj_account_provisioner.
CREATE POLICY account_provisioner_lock ON public.cj_message_scope FOR UPDATE TO cj_account_provisioner
 USING (demo_invite_digest IS NULL
  AND EXISTS (SELECT 1 FROM public.cj_account a
   WHERE a.scope=cj_message_scope.scope AND a.source='dynamic' AND a.state='active'))
 WITH CHECK (demo_invite_digest IS NULL);
GRANT SELECT(scope, demo_invite_digest, demo_invite_expires_at, demo_session_floor, demo_revoked_at),
 INSERT(scope, demo_invite_expires_at, demo_session_floor),
 UPDATE(scope) ON public.cj_message_scope TO cj_account_provisioner;

CREATE POLICY account_provisioner_read ON public.cj_local_run_protection FOR SELECT TO cj_account_provisioner
 USING (EXISTS (SELECT 1 FROM public.cj_account a
  WHERE a.scope=cj_local_run_protection.scope AND a.source='dynamic' AND a.state='active'));
CREATE POLICY account_provisioner_insert ON public.cj_local_run_protection FOR INSERT TO cj_account_provisioner
 WITH CHECK (version='local-budget-needs.1'
  AND EXISTS (SELECT 1 FROM public.cj_account a
   WHERE a.scope=cj_local_run_protection.scope AND a.source='dynamic' AND a.state='active'));
GRANT SELECT(scope, version), INSERT(scope, version) ON public.cj_local_run_protection TO cj_account_provisioner;

CREATE POLICY account_provisioner_read ON public.cj_local_metered_profile FOR SELECT TO cj_account_provisioner
 USING (EXISTS (SELECT 1 FROM public.cj_account a
  WHERE a.scope=cj_local_metered_profile.scope AND a.source='dynamic' AND a.state='active'));
CREATE POLICY account_provisioner_insert ON public.cj_local_metered_profile FOR INSERT TO cj_account_provisioner
 WITH CHECK (version='registered-exit.1'
  AND EXISTS (SELECT 1 FROM public.cj_account a
   WHERE a.scope=cj_local_metered_profile.scope AND a.source='dynamic' AND a.state='active'));
GRANT SELECT(scope, version), INSERT(scope, version) ON public.cj_local_metered_profile TO cj_account_provisioner;

CREATE POLICY account_provisioner_read ON public.cj_message_context_profile FOR SELECT TO cj_account_provisioner
 USING (EXISTS (SELECT 1 FROM public.cj_account a
  WHERE a.scope=cj_message_context_profile.scope AND a.source='dynamic' AND a.state='active'));
CREATE POLICY account_provisioner_insert ON public.cj_message_context_profile FOR INSERT TO cj_account_provisioner
 WITH CHECK (version='message-travel.1'
  AND EXISTS (SELECT 1 FROM public.cj_account a
   WHERE a.scope=cj_message_context_profile.scope AND a.source='dynamic' AND a.state='active'));
GRANT SELECT(scope, version), INSERT(scope, version) ON public.cj_message_context_profile TO cj_account_provisioner;

CREATE POLICY account_provisioner_read ON public.cj_usage_ledger_candidate FOR SELECT TO cj_account_provisioner
 USING (scope_id=nullif(current_setting('cj.usage_scope', true), '')
  AND EXISTS (SELECT 1 FROM public.cj_account a
   WHERE a.scope=nullif(current_setting('cj.message_scope', true), '')
     AND a.source='dynamic' AND a.state='active'));
CREATE POLICY account_provisioner_insert ON public.cj_usage_ledger_candidate FOR INSERT TO cj_account_provisioner
 WITH CHECK (revision=0 AND format_version IN (1, 2)
  AND scope_id=nullif(current_setting('cj.usage_scope', true), '')
  AND EXISTS (SELECT 1 FROM public.cj_account a
   WHERE a.scope=nullif(current_setting('cj.message_scope', true), '')
     AND a.source='dynamic' AND a.state='active'));
GRANT SELECT(scope_id, format_version, ledger),
 INSERT(scope_id, revision, format_version, ledger) ON public.cj_usage_ledger_candidate TO cj_account_provisioner;

CREATE POLICY account_provisioner_read ON public.cj_native4_usage_profile FOR SELECT TO cj_account_provisioner
 USING (scope=nullif(current_setting('cj.message_scope', true), '')
  AND ledger_scope=nullif(current_setting('cj.usage_scope', true), '')
  AND EXISTS (SELECT 1 FROM public.cj_account a
   WHERE a.scope=cj_native4_usage_profile.scope AND a.source='dynamic' AND a.state='active'));
CREATE POLICY account_provisioner_insert ON public.cj_native4_usage_profile FOR INSERT TO cj_account_provisioner
 WITH CHECK (policy='lio-native4.1'
  AND scope=nullif(current_setting('cj.message_scope', true), '')
  AND ledger_scope=nullif(current_setting('cj.usage_scope', true), '')
  AND EXISTS (SELECT 1 FROM public.cj_account a
   WHERE a.scope=cj_native4_usage_profile.scope AND a.source='dynamic' AND a.state='active'));
GRANT SELECT(scope, ledger_scope, policy),
 INSERT(scope, ledger_scope, policy) ON public.cj_native4_usage_profile TO cj_account_provisioner;

CREATE POLICY account_provisioner_read ON public.cj_account_fence FOR SELECT TO cj_account_provisioner
 USING (owner_digest=encode(pg_catalog.sha256(convert_to(nullif(current_setting('cj.message_scope', true), ''), 'UTF8')), 'hex')
  OR namespace_digests ? encode(pg_catalog.sha256(convert_to(nullif(current_setting('cj.message_scope', true), ''), 'UTF8')), 'hex')
  OR namespace_digests ? encode(pg_catalog.sha256(convert_to(nullif(current_setting('cj.usage_scope', true), ''), 'UTF8')), 'hex'));
GRANT SELECT(owner_digest, namespace_digests) ON public.cj_account_fence TO cj_account_provisioner;

-- Required solely by cj_message_context_activation_guard() (SECURITY INVOKER) on cj_message_context_profile INSERT.
CREATE POLICY account_provisioner_read ON public.cj_message_delivery FOR SELECT TO cj_account_provisioner
 USING (EXISTS (SELECT 1 FROM public.cj_account a
  WHERE a.scope=cj_message_delivery.scope AND a.source='dynamic' AND a.state='active'));
GRANT SELECT(scope, acknowledged) ON public.cj_message_delivery TO cj_account_provisioner;

CREATE POLICY account_provisioner_read ON public.cj_run_record FOR SELECT TO cj_account_provisioner
 USING (EXISTS (SELECT 1 FROM public.cj_account a
  WHERE a.scope=cj_run_record.scope AND a.source='dynamic' AND a.state='active'));
GRANT SELECT(scope, status) ON public.cj_run_record TO cj_account_provisioner;

-- Keep all three 0067 branches verbatim; add the narrow cj_account_provisioner branch.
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
    ELSIF current_user='cj_account_provisioner' THEN
        -- 0081: insert an initial formal demo scope for an active dynamic account, or a no-op row lock only.
        IF TG_OP='INSERT' THEN
            IF NEW.demo_invite_digest IS NOT NULL OR NEW.demo_revoked_at IS NOT NULL
               OR NEW.demo_session_floor IS DISTINCT FROM 0 OR NEW.demo_invite_expires_at IS NULL
               OR NOT EXISTS (SELECT 1 FROM public.cj_account a
                              WHERE a.scope=NEW.scope AND a.source='dynamic' AND a.state='active') THEN
                RAISE EXCEPTION USING ERRCODE='42501', MESSAGE='dynamic formal account scope only';
            END IF;
        ELSIF TG_OP='UPDATE' THEN
            IF ROW(NEW.scope,NEW.demo_invite_digest,NEW.demo_invite_expires_at,NEW.demo_session_floor,NEW.demo_revoked_at)
               IS DISTINCT FROM ROW(OLD.scope,OLD.demo_invite_digest,OLD.demo_invite_expires_at,OLD.demo_session_floor,OLD.demo_revoked_at) THEN
                RAISE EXCEPTION USING ERRCODE='42501', MESSAGE='provisioner may not alter scope';
            END IF;
        END IF;
    END IF;
    RETURN NEW;
END;
$$;
REVOKE EXECUTE ON FUNCTION public.cj_demo_guard_invitation() FROM PUBLIC;

CREATE FUNCTION public.cj_account_provision_dynamic(p_scope text, p_expires_at timestamptz) RETURNS void
 LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,public,pg_temp AS $$
BEGIN
    IF p_scope IS NULL OR p_scope !~ '^local:https://local[.]g2c[.]invalid:m4-synthetic-demo-[a-z0-9]{12}$'
       OR p_expires_at IS NULL OR p_expires_at <= clock_timestamp()
       OR p_expires_at > '2027-02-01T00:00:00+08:00'::timestamptz THEN
        RAISE EXCEPTION USING ERRCODE='42501', MESSAGE='bounded dynamic account scope and expiry required';
    END IF;
    IF NOT EXISTS (SELECT 1 FROM public.cj_account
                   WHERE scope=p_scope AND source='dynamic' AND state='active'
                     AND (expires_at IS NULL OR p_expires_at <= expires_at))
       OR NOT EXISTS (SELECT 1 FROM public.cj_signin_pool WHERE scope=p_scope AND state='bound') THEN
        RAISE EXCEPTION USING ERRCODE='42501', MESSAGE='active bound dynamic account required';
    END IF;
    INSERT INTO public.cj_message_scope(scope, demo_invite_expires_at, demo_session_floor)
    VALUES (p_scope, p_expires_at, 0)
    ON CONFLICT (scope) DO NOTHING;
    IF NOT EXISTS (SELECT 1 FROM public.cj_message_scope
                   WHERE scope=p_scope AND demo_invite_digest IS NULL
                     AND demo_revoked_at IS NULL
                     AND demo_invite_expires_at IS NOT NULL AND demo_invite_expires_at > clock_timestamp()
                     AND demo_session_floor IS NOT NULL) THEN
        RAISE EXCEPTION USING ERRCODE='42501', MESSAGE='dynamic formal account scope unavailable';
    END IF;
    INSERT INTO public.cj_local_run_protection(scope, version)
    VALUES (p_scope, 'local-budget-needs.1')
    ON CONFLICT (scope) DO NOTHING;
    INSERT INTO public.cj_local_metered_profile(scope, version)
    VALUES (p_scope, 'registered-exit.1')
    ON CONFLICT (scope) DO NOTHING;
    INSERT INTO public.cj_message_context_profile(scope, version)
    VALUES (p_scope, 'message-travel.1')
    ON CONFLICT (scope) DO NOTHING;
    IF NOT EXISTS (SELECT 1 FROM public.cj_message_context_profile
                   WHERE scope=p_scope AND version='message-travel.1') THEN
        RAISE EXCEPTION USING ERRCODE='42501', MESSAGE='dynamic account context profile unavailable';
    END IF;
END;
$$;
REVOKE ALL ON FUNCTION public.cj_account_provision_dynamic(text, timestamptz) FROM PUBLIC;
ALTER FUNCTION public.cj_account_provision_dynamic(text, timestamptz) OWNER TO cj_account_provisioner;
REVOKE ALL ON FUNCTION public.cj_account_provision_dynamic(text, timestamptz) FROM cj_account_provisioner;
GRANT EXECUTE ON FUNCTION public.cj_account_provision_dynamic(text, timestamptz) TO cj_signin_worker;

CREATE FUNCTION public.cj_account_provision_ledger(
    p_scope text,
    p_ledger_scope text,
    p_period_start bigint,
    p_period_end bigint,
    p_budget integer,
    p_max_steps integer,
    p_max_tools integer,
    p_max_output integer,
    p_max_seconds integer,
    p_native4 boolean
) RETURNS void
 LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,public,pg_temp AS $$
DECLARE
    v_expected_ledger text;
    v_format integer;
    v_ledger jsonb;
    v_inserted text;
BEGIN
    IF p_scope IS NULL OR p_ledger_scope IS NULL OR p_native4 IS NULL
       OR p_scope IS DISTINCT FROM nullif(current_setting('cj.message_scope', true), '')
       OR p_ledger_scope IS DISTINCT FROM nullif(current_setting('cj.usage_scope', true), '')
       OR p_scope !~ '^local:https://local[.]g2c[.]invalid:m4-synthetic-demo-[a-z0-9]{12}$'
       OR p_period_start IS NULL OR p_period_start < 0
       OR p_period_end IS NULL OR p_period_end <= p_period_start
       OR p_budget IS NULL OR p_budget NOT BETWEEN 1 AND 800
       OR p_max_steps IS NULL OR p_max_steps NOT BETWEEN 1 AND 64
       OR p_max_tools IS NULL OR p_max_tools NOT BETWEEN 1 AND 64
       OR p_max_output IS NULL OR p_max_output NOT BETWEEN 1 AND 131072
       OR p_max_seconds IS NULL OR p_max_seconds NOT BETWEEN 1 AND 600 THEN
        RAISE EXCEPTION USING ERRCODE='42501', MESSAGE='bounded dynamic ledger parameters required';
    END IF;
    v_expected_ledger := 'u' || encode(
        pg_catalog.sha256(
            convert_to(
                '[' || to_json(p_scope)::text || ',"provider_call",' || p_period_start::text || ',' || p_period_end::text || ']',
                'UTF8'
            )
        ),
        'hex'
    );
    IF p_ledger_scope IS DISTINCT FROM v_expected_ledger THEN
        RAISE EXCEPTION USING ERRCODE='42501', MESSAGE='dynamic ledger scope mismatch';
    END IF;
    IF EXISTS (SELECT 1 FROM public.cj_account_fence
               WHERE owner_digest=encode(pg_catalog.sha256(convert_to(p_scope, 'UTF8')), 'hex')
                  OR namespace_digests ? encode(pg_catalog.sha256(convert_to(p_scope, 'UTF8')), 'hex')
                  OR namespace_digests ? encode(pg_catalog.sha256(convert_to(p_ledger_scope, 'UTF8')), 'hex'))
       OR NOT EXISTS (SELECT 1 FROM public.cj_account
                      WHERE scope=p_scope AND source='dynamic' AND state='active'
                        AND (expires_at IS NULL OR expires_at > clock_timestamp()))
       OR NOT EXISTS (SELECT 1 FROM public.cj_signin_pool WHERE scope=p_scope AND state='bound')
       OR NOT EXISTS (SELECT 1 FROM public.cj_message_scope
                      WHERE scope=p_scope AND demo_invite_digest IS NULL AND demo_revoked_at IS NULL
                        AND demo_invite_expires_at > clock_timestamp())
       OR NOT EXISTS (SELECT 1 FROM public.cj_local_run_protection
                      WHERE scope=p_scope AND version='local-budget-needs.1')
       OR NOT EXISTS (SELECT 1 FROM public.cj_local_metered_profile
                      WHERE scope=p_scope AND version='registered-exit.1') THEN
        RAISE EXCEPTION USING ERRCODE='42501', MESSAGE='active dynamic account required for ledger';
    END IF;
    v_format := CASE WHEN p_native4 THEN 2 ELSE 1 END;
    v_ledger := jsonb_build_object(
        'config', jsonb_build_object(
            'unit', 'provider_call',
            'budget', p_budget,
            'period_start', p_period_start,
            'period_end', p_period_end,
            'max_steps', p_max_steps,
            'max_tools', p_max_tools,
            'max_output', p_max_output,
            'max_seconds', p_max_seconds
        ),
        'attempts', '{}'::jsonb,
        'runs', '{}'::jsonb,
        'last_clock', NULL
    );
    IF p_native4 THEN
        v_ledger := v_ledger || jsonb_build_object('run_profiles', '{}'::jsonb, 'attempt_providers', '{}'::jsonb);
    END IF;
    INSERT INTO public.cj_usage_ledger_candidate(scope_id, revision, format_version, ledger)
    VALUES (p_ledger_scope, 0, v_format, v_ledger)
    ON CONFLICT (scope_id) DO NOTHING
    RETURNING scope_id INTO v_inserted;
    IF v_inserted IS NOT NULL AND p_native4 THEN
        INSERT INTO public.cj_native4_usage_profile(scope, ledger_scope, policy)
        VALUES (p_scope, p_ledger_scope, 'lio-native4.1')
        ON CONFLICT (scope, ledger_scope) DO NOTHING;
    END IF;
END;
$$;
REVOKE ALL ON FUNCTION public.cj_account_provision_ledger(text, text, bigint, bigint, integer, integer, integer, integer, integer, boolean) FROM PUBLIC;
ALTER FUNCTION public.cj_account_provision_ledger(text, text, bigint, bigint, integer, integer, integer, integer, integer, boolean) OWNER TO cj_account_provisioner;
REVOKE ALL ON FUNCTION public.cj_account_provision_ledger(text, text, bigint, bigint, integer, integer, integer, integer, integer, boolean) FROM cj_account_provisioner;
GRANT EXECUTE ON FUNCTION public.cj_account_provision_ledger(text, text, bigint, bigint, integer, integer, integer, integer, integer, boolean) TO cj_m1_runtime;
