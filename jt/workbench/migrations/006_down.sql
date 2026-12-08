-- Narrow the audit vocabulary back to version 5. Refuses while formal sign-in staff rows exist (audit is append-only).
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM jt_workbench.audit WHERE action LIKE 'signin\_%' OR signin_account IS NOT NULL
               OR signin_reason IS NOT NULL) THEN
        RAISE EXCEPTION 'cannot narrow audit actions while formal sign-in staff audit rows exist';
    END IF;
END $$;
ALTER TABLE jt_workbench.audit DROP CONSTRAINT IF EXISTS audit_signin_check;
ALTER TABLE jt_workbench.audit DROP COLUMN IF EXISTS signin_reason;
ALTER TABLE jt_workbench.audit DROP COLUMN IF EXISTS signin_account;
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
    'account_enabled', 'account_deleted', 'password_reset', 'beta_roster_export'
));
DROP TABLE jt_workbench.signin_admin_audit_version;
