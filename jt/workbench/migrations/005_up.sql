-- #1883: downloading an external beta enrollment list is audited as its own action, apart from evaluation exports.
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
    'account_enabled', 'account_deleted', 'password_reset', 'beta_roster_export'
));

-- Version marker, readable by the runtime role. The previous application version ignores it.
CREATE TABLE IF NOT EXISTS jt_workbench.beta_roster_audit_version (version integer PRIMARY KEY CHECK (version = 5));
INSERT INTO jt_workbench.beta_roster_audit_version VALUES (5) ON CONFLICT DO NOTHING;
GRANT SELECT ON jt_workbench.beta_roster_audit_version TO jt_workbench_runtime;
