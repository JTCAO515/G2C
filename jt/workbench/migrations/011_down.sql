-- Roll back jtadmin 3.0 (schema version 11) to version 10.
-- Refuses if any margin, experiment, kb_triage rows or v3 global audit events exist.
DO $$
BEGIN
    IF EXISTS (
        SELECT 1 FROM jt_workbench.audit
        WHERE action LIKE 'margin\_%' OR action LIKE 'experiment\_%' OR action LIKE 'kb\_triage\_%'
           OR margin_ref IS NOT NULL OR margin_reason IS NOT NULL
           OR experiment_ref IS NOT NULL OR experiment_reason IS NOT NULL
           OR kb_triage_ref IS NOT NULL OR kb_triage_reason IS NOT NULL
    ) THEN
        RAISE EXCEPTION 'cannot narrow audit actions while jtadmin 3.0 audit rows exist';
    END IF;
    IF EXISTS (SELECT 1 FROM jt_workbench.margin_cost_schedules)
        OR EXISTS (SELECT 1 FROM jt_workbench.margin_reconciliation_snapshots)
        OR EXISTS (SELECT 1 FROM jt_workbench.margin_audit)
        OR EXISTS (SELECT 1 FROM jt_workbench.experiments)
        OR EXISTS (SELECT 1 FROM jt_workbench.experiment_metric_snapshots)
        OR EXISTS (SELECT 1 FROM jt_workbench.experiment_audit)
        OR EXISTS (SELECT 1 FROM jt_workbench.kb_triage_tickets)
        OR EXISTS (SELECT 1 FROM jt_workbench.kb_triage_audit) THEN
        RAISE EXCEPTION 'cannot downgrade while jtadmin 3.0 tables contain data';
    END IF;
END $$;

DROP TABLE jt_workbench.margin_cost_schedules,
    jt_workbench.margin_reconciliation_snapshots,
    jt_workbench.margin_audit,
    jt_workbench.experiment_metric_snapshots,
    jt_workbench.experiment_audit,
    jt_workbench.experiments,
    jt_workbench.kb_triage_tickets,
    jt_workbench.kb_triage_audit,
    jt_workbench.workbench_v3_ops_version;

DROP FUNCTION IF EXISTS jt_workbench.experiments_adr0018_guard();

ALTER TABLE jt_workbench.audit DROP CONSTRAINT IF EXISTS audit_margin_check;
ALTER TABLE jt_workbench.audit DROP COLUMN IF EXISTS margin_reason;
ALTER TABLE jt_workbench.audit DROP COLUMN IF EXISTS margin_ref;
ALTER TABLE jt_workbench.audit DROP CONSTRAINT IF EXISTS audit_experiment_check;
ALTER TABLE jt_workbench.audit DROP COLUMN IF EXISTS experiment_reason;
ALTER TABLE jt_workbench.audit DROP COLUMN IF EXISTS experiment_ref;
ALTER TABLE jt_workbench.audit DROP CONSTRAINT IF EXISTS audit_kb_triage_check;
ALTER TABLE jt_workbench.audit DROP COLUMN IF EXISTS kb_triage_reason;
ALTER TABLE jt_workbench.audit DROP COLUMN IF EXISTS kb_triage_ref;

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
    'early_access_reject', 'early_access_lookup',
    'feedback_view', 'feedback_export',
    'switch_request_create', 'switch_request_approve', 'switch_request_reject',
    'switch_request_cancel', 'switch_apply', 'switch_kill',
    'concierge_view', 'concierge_advance', 'concierge_clear_note',
    'growth_snapshot_import',
    'billing_query', 'billing_promo_create', 'billing_promo_disable',
    'billing_refund_create', 'billing_refund_approve', 'billing_refund_reject'
));
