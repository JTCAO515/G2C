-- #1883 user admin P2/P3 (coord/design-signin-A/USER-ADMIN-SCOPE.md section 7): staff actions on formal sign-in
-- accounts are audited here as well as in the CJ staff audit (cj_signin_staff_audit, migration 0066). The target is
-- only the pool account number (12 characters), never an email; write actions also keep the stated reason.
-- Runs as jt_workbench_owner inside the single migrate transaction; every statement is safe to repeat.
DO $$
DECLARE
    old_check text;
BEGIN
    FOR old_check IN
        SELECT conname FROM pg_constraint
        WHERE conrelid = 'jt_workbench.audit'::regclass AND contype = 'c'
          AND pg_get_constraintdef(oid) LIKE '%''login_failed''%'
    LOOP
        EXECUTE format('ALTER TABLE jt_workbench.audit DROP CONSTRAINT %I', old_check);
    END LOOP;
END $$;
ALTER TABLE jt_workbench.audit ADD CONSTRAINT audit_action_check CHECK (action IN (
    'login', 'login_failed', 'logout', 'account_created', 'account_disabled', 'account_unlocked',
    'role_changed', 'totp_bound', 'totp_rebind_authorized', 'view', 'annotate', 'export', 'reveal', 'decide',
    'account_enabled', 'account_deleted', 'password_reset', 'beta_roster_export',
    'signin_user_lookup', 'signin_sessions_revoked', 'signin_account_suspended', 'signin_account_resumed'
));
ALTER TABLE jt_workbench.audit ADD COLUMN IF NOT EXISTS signin_account text;
ALTER TABLE jt_workbench.audit ADD COLUMN IF NOT EXISTS signin_reason text;
ALTER TABLE jt_workbench.audit DROP CONSTRAINT IF EXISTS audit_signin_check;
-- A lookup names the account it found (or none); a write names its account and, when it was applied, its reason.
ALTER TABLE jt_workbench.audit ADD CONSTRAINT audit_signin_check CHECK (
    (signin_account IS NULL OR signin_account ~ '^[a-z0-9]{12}$')
    AND (signin_reason IS NULL OR char_length(signin_reason) BETWEEN 1 AND 200)
    AND CASE
        WHEN action = 'signin_user_lookup' THEN signin_reason IS NULL
        WHEN action IN ('signin_sessions_revoked', 'signin_account_suspended', 'signin_account_resumed')
            THEN signin_account IS NOT NULL AND (result = 'denied' OR signin_reason IS NOT NULL)
        ELSE signin_account IS NULL AND signin_reason IS NULL
    END
);

-- Version marker, readable by the runtime role. The previous application version ignores it.
CREATE TABLE IF NOT EXISTS jt_workbench.signin_admin_audit_version (version integer PRIMARY KEY CHECK (version = 6));
INSERT INTO jt_workbench.signin_admin_audit_version VALUES (6) ON CONFLICT DO NOTHING;
GRANT SELECT ON jt_workbench.signin_admin_audit_version TO jt_workbench_runtime;
