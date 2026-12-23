-- Roll back OW4 (schema version 10) to version 9.
-- Refuses if any concierge, growth, billing rows or OW4 global audit events exist.
DO $$
BEGIN
    IF EXISTS (
        SELECT 1 FROM jt_workbench.audit
        WHERE action LIKE 'concierge\_%' OR action LIKE 'growth\_%' OR action LIKE 'billing\_%'
           OR concierge_ref IS NOT NULL OR concierge_reason IS NOT NULL
           OR growth_ref IS NOT NULL
           OR billing_ref IS NOT NULL OR billing_reason IS NOT NULL
    ) THEN
        RAISE EXCEPTION 'cannot narrow audit actions while OW4 audit rows exist';
    END IF;
    IF EXISTS (SELECT 1 FROM jt_workbench.concierge_audit)
        OR EXISTS (SELECT 1 FROM jt_workbench.growth_funnels)
        OR EXISTS (SELECT 1 FROM jt_workbench.growth_postcard_attributions)
        OR EXISTS (SELECT 1 FROM jt_workbench.billing_promo_batches)
        OR EXISTS (SELECT 1 FROM jt_workbench.billing_refund_tickets)
        OR EXISTS (SELECT 1 FROM jt_workbench.billing_audit) THEN
        RAISE EXCEPTION 'cannot downgrade while OW4 tables contain data';
    END IF;
END $$;

DROP TABLE jt_workbench.concierge_audit,
    jt_workbench.growth_funnels,
    jt_workbench.growth_postcard_attributions,
    jt_workbench.billing_promo_batches,
    jt_workbench.billing_refund_tickets,
    jt_workbench.billing_audit,
    jt_workbench.workbench_v2_ow4_version;

ALTER TABLE jt_workbench.audit DROP CONSTRAINT IF EXISTS audit_concierge_check;
ALTER TABLE jt_workbench.audit DROP COLUMN IF EXISTS concierge_reason;
ALTER TABLE jt_workbench.audit DROP COLUMN IF EXISTS concierge_ref;
ALTER TABLE jt_workbench.audit DROP CONSTRAINT IF EXISTS audit_growth_check;
ALTER TABLE jt_workbench.audit DROP COLUMN IF EXISTS growth_ref;
ALTER TABLE jt_workbench.audit DROP CONSTRAINT IF EXISTS audit_billing_check;
ALTER TABLE jt_workbench.audit DROP COLUMN IF EXISTS billing_reason;
ALTER TABLE jt_workbench.audit DROP COLUMN IF EXISTS billing_ref;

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
    'switch_request_cancel', 'switch_apply', 'switch_kill'
));
