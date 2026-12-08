-- Narrow the audit vocabulary back to version 4. Refuses while beta roster download rows exist (audit is append-only).
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM jt_workbench.audit WHERE action = 'beta_roster_export') THEN
        RAISE EXCEPTION 'cannot narrow audit actions while beta roster download audit rows exist';
    END IF;
END $$;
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
    'account_enabled', 'account_deleted', 'password_reset'
));
DROP TABLE jt_workbench.beta_roster_audit_version;
