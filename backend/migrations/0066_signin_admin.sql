-- local runtime only: staff read of formal sign-in accounts, part 1 (#1883 user admin P1,
-- coord/design-signin-A/USER-ADMIN-SCOPE.md).
-- Decision: cross-scope exception outside ADR-0007 section 2, approved 2026-12-08 under JT's pre-authorization
-- (scope draft Q0, option 1; migration number 0066 assigned by 总控「G2C - 61」).
--
-- Login identity: the LOGIN role cj_signin_admin is used only by the staff admin socket of the Demo signing worker
-- (deploy/hk/signin_admin.py, gated by CJ_SIGNIN_ADMIN_ENABLED, default off). No other composition, worker or CLI
-- connects as it. It is NOINHERIT/NOBYPASSRLS and holds no UPDATE, DELETE or TRUNCATE. Hong Kong keeps it NOLOGIN
-- (deploy/hk/demo_schema.py) until JT provisions a credential.
--
-- What it may do (read only, plus its own audit):
--  * cj_signin_pool: account, state and the bind/retire times.
--  * cj_signin_identity: which methods an account holds and their times (scope, provider, created_at,
--    last_signin_at; scope draft section 1). No identity_digest: the digest column is never readable.
--  * cj_signin_admin_find_email(digest): the account whose verified email has this digest (the worker computes it
--    with its identity key). The one SECURITY DEFINER function of the sign-in tables, in the form ADR-0011
--    section 2 allows (approved by 总控 2026-12-08, option B): fixed search_path, no EXECUTE for PUBLIC, only
--    cj_signin_admin may call it, digest in and account out, and its owner cj_signin_email_match is NOLOGIN, not
--    a superuser and reads (provider, identity_digest, scope) of provider='email' rows only. So digests cannot be
--    exported in bulk nor an Apple or Google digest compared, even through the function.
--    Applying 0066 needs a superuser (ALTER FUNCTION ... OWNER TO a role the migrator is not a member of), as both
--    the local runtimes and Hong Kong do. A Hong Kong restore replays a --no-owner dump, so deploy/hk/schema.py
--    resets this owner and ACL in the restore transaction and checks them (require_definer_functions).
--  * cj_message_scope, bound pool accounts only (no invitation digest): suspension time and session floor.
--    Invitation, unbound and retired accounts and every business table stay invisible.
--  * cj_signin_staff_audit: INSERT one row per staff call (who, what, and for a lookup the bound account it
--    matched); never read, change, delete or truncate.
-- cj_m1_runtime and cj_signin_worker have no privilege on the audit table.
--
-- Retention (backend/storage-registry.json business/signin-staff-audit): 12 months, deleted by the sign-in
-- retention timer (cj_auth.signin_cleanup.purge_expired as cj_local_cleanup). The row names at most a pool
-- account; no email, digest or identity is stored. Account erasure keeps staff, time and action and clears the
-- account (scope -> NULL) under the original account operation, as business/service-staff-audit does (0058):
-- SigninIdentityHook does it in its own transaction after taking SHARE ROW EXCLUSIVE on this table, so a staff
-- lookup racing the erasure either lands before it (and is de-linked) or waits and sees the account gone; erasures
-- queue on that lock instead of deadlocking each other.
CREATE ROLE cj_signin_admin LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS;
GRANT USAGE ON SCHEMA public TO cj_signin_admin;
CREATE ROLE cj_signin_email_match NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS;
GRANT USAGE ON SCHEMA public TO cj_signin_email_match;

CREATE TABLE public.cj_signin_staff_audit (
 audit_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 staff_ref text NOT NULL CHECK (staff_ref ~ '^[a-z0-9][a-z0-9._-]{0,63}$'),
 at timestamptz NOT NULL DEFAULT clock_timestamp(),
 action text NOT NULL CHECK (action IN ('list','lookup')),
 scope text REFERENCES public.cj_signin_pool(scope),
 CHECK (action='lookup' OR scope IS NULL)
);
CREATE INDEX cj_signin_staff_audit_at ON public.cj_signin_staff_audit(at);
-- Append-only: the sole update is de-linking on account erasure (scope -> null); never truncated.
CREATE FUNCTION public.cj_signin_staff_audit_append_only() RETURNS trigger
 LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,pg_temp AS $$
BEGIN
    IF (NEW.audit_id,NEW.staff_ref,NEW.at,NEW.action) IS DISTINCT FROM (OLD.audit_id,OLD.staff_ref,OLD.at,OLD.action)
       OR NEW.scope IS NOT NULL THEN
        RAISE EXCEPTION USING ERRCODE='42501', MESSAGE='sign-in staff audit is append-only';
    END IF;
    RETURN NEW;
END;
$$;
REVOKE ALL ON FUNCTION public.cj_signin_staff_audit_append_only() FROM PUBLIC;
CREATE TRIGGER cj_signin_staff_audit_append_only BEFORE UPDATE ON public.cj_signin_staff_audit
 FOR EACH ROW EXECUTE FUNCTION public.cj_signin_staff_audit_append_only();
CREATE TRIGGER cj_signin_staff_audit_no_truncate BEFORE TRUNCATE ON public.cj_signin_staff_audit
 FOR EACH STATEMENT EXECUTE FUNCTION public.cj_signin_reject_truncate();
ALTER TABLE public.cj_signin_staff_audit ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.cj_signin_staff_audit FORCE ROW LEVEL SECURITY;
REVOKE ALL ON public.cj_signin_staff_audit FROM PUBLIC;

-- Staff admin reads.
CREATE POLICY signin_admin_read ON public.cj_signin_pool FOR SELECT TO cj_signin_admin USING (true);
GRANT SELECT(scope,state,bound_at,retired_at) ON public.cj_signin_pool TO cj_signin_admin;
CREATE POLICY signin_admin_read ON public.cj_signin_identity FOR SELECT TO cj_signin_admin USING (true);
GRANT SELECT(scope,provider,created_at,last_signin_at) ON public.cj_signin_identity TO cj_signin_admin;

-- Email match: verified emails only, digest in, account out.
CREATE POLICY signin_email_match_read ON public.cj_signin_identity FOR SELECT TO cj_signin_email_match
 USING (provider='email');
GRANT SELECT(provider,identity_digest,scope) ON public.cj_signin_identity TO cj_signin_email_match;
CREATE FUNCTION public.cj_signin_admin_find_email(p_digest text) RETURNS SETOF text
 LANGUAGE sql STABLE STRICT SECURITY DEFINER SET search_path=pg_catalog,public,pg_temp AS $$
    SELECT scope FROM public.cj_signin_identity WHERE provider='email' AND identity_digest=p_digest
$$;
REVOKE ALL ON FUNCTION public.cj_signin_admin_find_email(text) FROM PUBLIC;
ALTER FUNCTION public.cj_signin_admin_find_email(text) OWNER TO cj_signin_email_match;
REVOKE ALL ON FUNCTION public.cj_signin_admin_find_email(text) FROM cj_signin_email_match;
GRANT EXECUTE ON FUNCTION public.cj_signin_admin_find_email(text) TO cj_signin_admin;
CREATE POLICY signin_admin_read ON public.cj_message_scope FOR SELECT TO cj_signin_admin
 USING (demo_invite_digest IS NULL AND demo_session_floor IS NOT NULL
  AND EXISTS (SELECT 1 FROM public.cj_signin_pool p WHERE p.scope=cj_message_scope.scope AND p.state='bound'));
GRANT SELECT(scope,demo_revoked_at,demo_session_floor) ON public.cj_message_scope TO cj_signin_admin;
-- A row names no account or a bound one: never re-links a retired (erased) account.
CREATE POLICY signin_admin_audit ON public.cj_signin_staff_audit FOR INSERT TO cj_signin_admin
 WITH CHECK (scope IS NULL OR EXISTS (SELECT 1 FROM public.cj_signin_pool p
  WHERE p.scope=cj_signin_staff_audit.scope AND p.state='bound'));
GRANT INSERT(staff_ref,action,scope) ON public.cj_signin_staff_audit TO cj_signin_admin;

-- Retention: rows older than 12 months.
CREATE POLICY signin_staff_audit_retention_read ON public.cj_signin_staff_audit FOR SELECT TO cj_local_cleanup
 USING (current_setting('cj.cleanup_purpose',true)='signin_staff_audit_retention');
CREATE POLICY signin_staff_audit_retention ON public.cj_signin_staff_audit FOR DELETE TO cj_local_cleanup
 USING (current_setting('cj.cleanup_purpose',true)='signin_staff_audit_retention'
  AND at < clock_timestamp() - interval '12 months');

-- Account erasure: de-link the erased account's rows. The de-linked row must stay visible to the same statement
-- (UPDATE new-row rule).
CREATE POLICY signin_staff_audit_cleanup_read ON public.cj_signin_staff_audit FOR SELECT TO cj_local_cleanup
 USING ((scope=nullif(current_setting('cj.cleanup_scope',true),'') OR scope IS NULL)
  AND current_setting('cj.cleanup_purpose',true)='account'
  AND EXISTS (SELECT 1 FROM public.cj_cleanup_operation o WHERE o.subject_digest=nullif(current_setting('cj.cleanup_subject',true),'')
   AND o.operation_id=nullif(current_setting('cj.cleanup_operation',true),'') AND o.purpose='account' AND NOT o.blocked));
CREATE POLICY signin_staff_audit_cleanup ON public.cj_signin_staff_audit FOR UPDATE TO cj_local_cleanup
 USING (scope=nullif(current_setting('cj.cleanup_scope',true),'') AND current_setting('cj.cleanup_purpose',true)='account'
  AND EXISTS (SELECT 1 FROM public.cj_cleanup_operation o WHERE o.subject_digest=nullif(current_setting('cj.cleanup_subject',true),'')
   AND o.operation_id=nullif(current_setting('cj.cleanup_operation',true),'') AND o.purpose='account' AND NOT o.blocked))
 WITH CHECK (scope IS NULL);
GRANT SELECT, DELETE, UPDATE(scope) ON public.cj_signin_staff_audit TO cj_local_cleanup;
