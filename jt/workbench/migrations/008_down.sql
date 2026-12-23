-- Roll back OW2 (schema version 8) to version 7.
-- Refuses if any Early Access queue rows, Early Access audit rows, or OW2 audit events exist.
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM jt_workbench.audit WHERE action LIKE 'early\_access\_%'
               OR early_access_ref IS NOT NULL OR early_access_reason IS NOT NULL) THEN
        RAISE EXCEPTION 'cannot narrow audit actions while Early Access audit rows exist';
    END IF;
    IF EXISTS (SELECT 1 FROM jt_workbench.early_access_requests)
        OR EXISTS (SELECT 1 FROM jt_workbench.early_access_audit) THEN
        RAISE EXCEPTION 'cannot downgrade while Early Access tables contain data';
    END IF;
END $$;

DROP TABLE jt_workbench.early_access_audit, jt_workbench.early_access_requests,
    jt_workbench.workbench_v2_ow2_version;

ALTER TABLE jt_workbench.audit DROP CONSTRAINT IF EXISTS audit_early_access_check;
ALTER TABLE jt_workbench.audit DROP COLUMN IF EXISTS early_access_reason;
ALTER TABLE jt_workbench.audit DROP COLUMN IF EXISTS early_access_ref;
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
    'signin_user_lookup', 'signin_sessions_revoked', 'signin_account_suspended', 'signin_account_resumed',
    'picks_propose', 'picks_publish', 'picks_revoke', 'picks_reject', 'picks_cancel',
    'picks_ticket_create', 'picks_ticket_dismiss', 'picks_export'
));

-- Restore OW1 picks_audit action CHECK and table-level UPDATE grants on Picks workflow tables.
ALTER TABLE jt_workbench.picks_audit DROP CONSTRAINT IF EXISTS picks_audit_action_check;
ALTER TABLE jt_workbench.picks_audit ADD CONSTRAINT picks_audit_action_check
    CHECK (char_length(action) BETWEEN 1 AND 64);

GRANT UPDATE ON jt_workbench.picks_change_requests, jt_workbench.picks_correction_tickets
    TO jt_workbench_runtime;
