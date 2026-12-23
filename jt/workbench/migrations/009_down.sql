-- Roll back OW3 (schema version 9) to version 8.
-- Refuses if any feedback/switch audit rows, switch change requests, or OW3 global audit events exist.
DO $$
BEGIN
    IF EXISTS (
        SELECT 1 FROM jt_workbench.audit
        WHERE action LIKE 'feedback\_%' OR action LIKE 'switch\_%'
           OR feedback_ref IS NOT NULL OR feedback_reason IS NOT NULL
           OR switch_key IS NOT NULL OR switch_reason IS NOT NULL
    ) THEN
        RAISE EXCEPTION 'cannot narrow audit actions while OW3 feedback/switch audit rows exist';
    END IF;
    IF EXISTS (SELECT 1 FROM jt_workbench.feedback_audit)
        OR EXISTS (SELECT 1 FROM jt_workbench.switch_audit)
        OR EXISTS (SELECT 1 FROM jt_workbench.switch_change_requests) THEN
        RAISE EXCEPTION 'cannot downgrade while OW3 tables contain data';
    END IF;
END $$;

DROP TABLE jt_workbench.feedback_audit, jt_workbench.switch_audit,
    jt_workbench.switch_change_requests, jt_workbench.workbench_v2_ow3_version;

ALTER TABLE jt_workbench.audit DROP CONSTRAINT IF EXISTS audit_feedback_check;
ALTER TABLE jt_workbench.audit DROP COLUMN IF EXISTS feedback_reason;
ALTER TABLE jt_workbench.audit DROP COLUMN IF EXISTS feedback_ref;
ALTER TABLE jt_workbench.audit DROP CONSTRAINT IF EXISTS audit_switch_check;
ALTER TABLE jt_workbench.audit DROP COLUMN IF EXISTS switch_reason;
ALTER TABLE jt_workbench.audit DROP COLUMN IF EXISTS switch_key;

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
    'picks_ticket_create', 'picks_ticket_dismiss', 'picks_export',
    'early_access_enqueue', 'early_access_import', 'early_access_approve',
    'early_access_reject', 'early_access_lookup'
));
