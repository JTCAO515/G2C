-- Roll back OW1 (schema version 7) to version 6. Refuses if any OW1 roles, Picks data or Picks audit rows exist.
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM jt_workbench.accounts WHERE role IN ('ops', 'content', 'support', 'auditor'))
        OR EXISTS (SELECT 1 FROM jt_workbench.sessions WHERE role IN ('ops', 'content', 'support', 'auditor')) THEN
        RAISE EXCEPTION 'cannot narrow roles while OW1 role accounts or sessions exist';
    END IF;
    IF EXISTS (SELECT 1 FROM jt_workbench.audit WHERE action LIKE 'picks\_%'
               OR picks_ref IS NOT NULL OR picks_reason IS NOT NULL) THEN
        RAISE EXCEPTION 'cannot narrow audit actions while Picks audit rows exist';
    END IF;
    IF EXISTS (SELECT 1 FROM jt_workbench.picks_city_state)
        OR EXISTS (SELECT 1 FROM jt_workbench.picks_places)
        OR EXISTS (SELECT 1 FROM jt_workbench.picks_facts)
        OR EXISTS (SELECT 1 FROM jt_workbench.picks_snapshots)
        OR EXISTS (SELECT 1 FROM jt_workbench.picks_change_requests)
        OR EXISTS (SELECT 1 FROM jt_workbench.picks_correction_tickets)
        OR EXISTS (SELECT 1 FROM jt_workbench.picks_audit) THEN
        RAISE EXCEPTION 'cannot downgrade while Lio''s Picks tables contain data';
    END IF;
END $$;

DROP TABLE jt_workbench.picks_audit, jt_workbench.picks_correction_tickets,
    jt_workbench.picks_change_requests, jt_workbench.picks_snapshots,
    jt_workbench.picks_facts, jt_workbench.picks_places, jt_workbench.picks_city_state,
    jt_workbench.workbench_v2_ow1_version;

ALTER TABLE jt_workbench.audit DROP CONSTRAINT IF EXISTS audit_picks_check;
ALTER TABLE jt_workbench.audit DROP COLUMN IF EXISTS picks_reason;
ALTER TABLE jt_workbench.audit DROP COLUMN IF EXISTS picks_ref;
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

DO $$
DECLARE
    old_check text;
BEGIN
    FOR old_check IN
        SELECT conname FROM pg_constraint
        WHERE conrelid = 'jt_workbench.accounts'::regclass AND contype = 'c'
          AND pg_get_constraintdef(oid) LIKE '%''operator''%'
    LOOP
        EXECUTE format('ALTER TABLE jt_workbench.accounts DROP CONSTRAINT %I', old_check);
    END LOOP;
    FOR old_check IN
        SELECT conname FROM pg_constraint
        WHERE conrelid = 'jt_workbench.sessions'::regclass AND contype = 'c'
          AND pg_get_constraintdef(oid) LIKE '%''operator''%'
    LOOP
        EXECUTE format('ALTER TABLE jt_workbench.sessions DROP CONSTRAINT %I', old_check);
    END LOOP;
END $$;
ALTER TABLE jt_workbench.accounts ADD CONSTRAINT accounts_role_check CHECK (role IN ('admin', 'operator', 'reviewer'));
ALTER TABLE jt_workbench.sessions ADD CONSTRAINT sessions_role_check CHECK (role IN ('admin', 'operator', 'reviewer'));
