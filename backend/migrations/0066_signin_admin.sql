-- local runtime only: staff read of formal sign-in accounts, part 1 (#1883 user admin P1,
-- coord/design-signin-A/USER-ADMIN-SCOPE.md).
-- Decision: cross-scope exception outside ADR-0007 section 2, approved 2026-12-08 under JT's pre-authorization
-- (scope draft Q0, option 1; migration number 0066 assigned by 总控「G2C - 61」).
--
-- Login identity: the LOGIN role cj_signin_admin is used only by the staff admin socket of the Demo signing worker
-- (deploy/hk/signin_admin.py, gated by CJ_SIGNIN_ADMIN_ENABLED, default off). No other composition, worker or CLI
-- connects as it. It is NOINHERIT/NOBYPASSRLS, holds no UPDATE, DELETE or TRUNCATE, and no SECURITY DEFINER is
-- used. Hong Kong keeps it NOLOGIN (deploy/hk/demo_schema.py) until JT provisions a credential.
--
-- What it may do (read only, plus its own audit):
--  * cj_signin_pool: account, state and the bind/retire times.
--  * cj_signin_identity: which methods an account holds and their times; the digest column only so that one
--    email can be matched (the worker computes that digest; no digest is ever answered).
--  * cj_message_scope, formal pool accounts only (no invitation digest): suspension time and session floor.
--    Invitation accounts and every business table stay invisible.
--  * cj_signin_staff_audit: INSERT one row per staff call (who, what, which account); never read, change or delete.
-- cj_m1_runtime and cj_signin_worker have no privilege on the audit table.
--
-- Retention (backend/storage-registry.json business/signin-staff-audit): 12 months, deleted by the sign-in
-- retention timer (cj_auth.signin_cleanup.purge_expired as cj_local_cleanup). The row names at most a pool
-- account; no email, digest or identity is stored. Account erasure keeps staff, time and action and clears the
-- account (scope -> NULL) under the original account operation, as business/service-staff-audit does (0058):
-- SigninIdentityHook does it in its own transaction after taking SHARE on this table, so a staff lookup racing
-- the erasure either lands before it (and is de-linked) or waits and sees the account gone.
CREATE ROLE cj_signin_admin LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS;
GRANT USAGE ON SCHEMA public TO cj_signin_admin;

CREATE TABLE public.cj_signin_staff_audit (
 audit_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 staff_ref text NOT NULL CHECK (staff_ref ~ '^[a-z0-9][a-z0-9._-]{0,63}$'),
 at timestamptz NOT NULL DEFAULT clock_timestamp(),
 action text NOT NULL CHECK (action IN ('list','lookup')),
 scope text REFERENCES public.cj_signin_pool(scope),
 CHECK (action='lookup' OR scope IS NULL)
);
CREATE INDEX cj_signin_staff_audit_at ON public.cj_signin_staff_audit(at);
ALTER TABLE public.cj_signin_staff_audit ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.cj_signin_staff_audit FORCE ROW LEVEL SECURITY;
REVOKE ALL ON public.cj_signin_staff_audit FROM PUBLIC;

-- Staff admin reads.
CREATE POLICY signin_admin_read ON public.cj_signin_pool FOR SELECT TO cj_signin_admin USING (true);
GRANT SELECT(scope,state,bound_at,retired_at) ON public.cj_signin_pool TO cj_signin_admin;
CREATE POLICY signin_admin_read ON public.cj_signin_identity FOR SELECT TO cj_signin_admin USING (true);
GRANT SELECT(provider,identity_digest,scope,created_at,last_signin_at) ON public.cj_signin_identity TO cj_signin_admin;
CREATE POLICY signin_admin_read ON public.cj_message_scope FOR SELECT TO cj_signin_admin
 USING (demo_invite_digest IS NULL AND demo_session_floor IS NOT NULL
  AND EXISTS (SELECT 1 FROM public.cj_signin_pool p WHERE p.scope=cj_message_scope.scope));
GRANT SELECT(scope,demo_revoked_at,demo_session_floor) ON public.cj_message_scope TO cj_signin_admin;
CREATE POLICY signin_admin_audit ON public.cj_signin_staff_audit FOR INSERT TO cj_signin_admin WITH CHECK (true);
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
