-- OW3 (#3567, Refs #1887, Refs #3566):
--   1. Expand jt_workbench.audit vocabulary with feedback_* and switch_* actions and metadata columns.
--   2. Add strictly append-only feedback_audit (SELECT, INSERT only) enforcing consent_verified=true on
--      every successful Lio Lab 2.0 bad-case export.
--   3. Add switch_change_requests (four-eyes author != reviewer enforced by CHECK constraints, column-level
--      UPDATE grants only) and strictly append-only switch_audit (SELECT, INSERT only) for live apply and
--      emergency kill-switch executions.
-- Runs as jt_workbench_owner inside the migrate transaction; safe to repeat.

-- 1. Expand immutable global workbench audit vocabulary.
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

ALTER TABLE jt_workbench.audit ADD COLUMN IF NOT EXISTS feedback_ref text;
ALTER TABLE jt_workbench.audit ADD COLUMN IF NOT EXISTS feedback_reason text;
ALTER TABLE jt_workbench.audit DROP CONSTRAINT IF EXISTS audit_feedback_check;
ALTER TABLE jt_workbench.audit ADD CONSTRAINT audit_feedback_check CHECK (
    (feedback_ref IS NULL OR feedback_ref ~ '^[a-z0-9:_-]{1,64}$')
    AND (feedback_reason IS NULL OR char_length(feedback_reason) BETWEEN 1 AND 280)
    AND CASE
        WHEN action IN ('feedback_view', 'feedback_export') THEN
            feedback_ref IS NOT NULL
            AND (action <> 'feedback_export' OR result <> 'denied' OR feedback_reason IS NOT NULL)
        ELSE feedback_ref IS NULL AND feedback_reason IS NULL
    END
);

ALTER TABLE jt_workbench.audit ADD COLUMN IF NOT EXISTS switch_key text;
ALTER TABLE jt_workbench.audit ADD COLUMN IF NOT EXISTS switch_reason text;
ALTER TABLE jt_workbench.audit DROP CONSTRAINT IF EXISTS audit_switch_check;
ALTER TABLE jt_workbench.audit ADD CONSTRAINT audit_switch_check CHECK (
    (switch_key IS NULL OR switch_key ~ '^[A-Z][A-Z0-9_]{1,80}$')
    AND (switch_reason IS NULL OR char_length(switch_reason) BETWEEN 1 AND 280)
    AND CASE
        WHEN action IN (
            'switch_request_create', 'switch_request_approve', 'switch_request_reject',
            'switch_request_cancel', 'switch_apply', 'switch_kill'
        ) THEN
            switch_key IS NOT NULL
            AND (action <> 'switch_kill' OR result = 'denied' OR switch_reason IS NOT NULL)
        ELSE switch_key IS NULL AND switch_reason IS NULL
    END
);

-- 2. Append-only feedback access & Lio Lab 2.0 bad-case export audit (zero raw text, zero PII/email).
CREATE TABLE IF NOT EXISTS jt_workbench.feedback_audit (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    timestamp bigint NOT NULL,
    actor text NOT NULL REFERENCES jt_workbench.accounts (username),
    action text NOT NULL CHECK (action IN ('list', 'view', 'export_badcase')),
    feedback_ref text NOT NULL CHECK (feedback_ref ~ '^[a-z0-9:_-]{1,64}$'),
    consent_verified boolean NOT NULL DEFAULT false,
    failure_tag text CHECK (failure_tag IS NULL OR failure_tag IN (
        'hallucination', 'safety_miss', 'tool_failure', 'wrong_language',
        'incomplete_answer', 'outdated_fact', 'ux_confusion', 'other'
    )),
    outcome text NOT NULL CHECK (outcome IN ('success', 'denied', 'consent_required', 'not_found', 'unavailable')),
    note text CHECK (note IS NULL OR char_length(note) <= 280),
    CHECK (action <> 'export_badcase' OR outcome <> 'success' OR consent_verified IS TRUE)
);
CREATE INDEX IF NOT EXISTS feedback_audit_ref_idx ON jt_workbench.feedback_audit (feedback_ref, id DESC);

-- 3. Persistent dual-review live hot-switch change requests (four-eyes author != reviewer).
CREATE TABLE IF NOT EXISTS jt_workbench.switch_change_requests (
    request_id text PRIMARY KEY CHECK (request_id ~ '^[0-9a-f]{32}$'),
    switch_key text NOT NULL CHECK (switch_key ~ '^[A-Z][A-Z0-9_]{1,80}$'),
    before_value text CHECK (before_value IS NULL OR char_length(before_value) <= 4096),
    target_value text NOT NULL CHECK (char_length(target_value) BETWEEN 1 AND 4096),
    baseline_sha256 text NOT NULL CHECK (baseline_sha256 ~ '^[0-9a-f]{64}$'),
    reason text NOT NULL CHECK (char_length(reason) BETWEEN 1 AND 280),
    author text NOT NULL REFERENCES jt_workbench.accounts (username),
    created_at bigint NOT NULL,
    state text NOT NULL DEFAULT 'pending' CHECK (state IN (
        'pending', 'approved', 'applied', 'rejected', 'cancelled', 'apply_failed'
    )),
    reviewer text REFERENCES jt_workbench.accounts (username),
    reviewed_at bigint,
    review_note text CHECK (review_note IS NULL OR char_length(review_note) BETWEEN 1 AND 280),
    applied_by text REFERENCES jt_workbench.accounts (username),
    applied_at bigint,
    applied_sha256 text CHECK (applied_sha256 IS NULL OR applied_sha256 ~ '^[0-9a-f]{64}$'),
    readback_verified boolean NOT NULL DEFAULT false,
    CHECK (reviewer IS NULL OR reviewer <> author),
    CHECK (applied_by IS NULL OR applied_by <> author),
    CHECK (state <> 'approved' OR (reviewer IS NOT NULL AND reviewed_at IS NOT NULL)),
    CHECK (state <> 'applied' OR (
        reviewer IS NOT NULL AND reviewed_at IS NOT NULL
        AND applied_by IS NOT NULL AND applied_at IS NOT NULL
        AND applied_sha256 IS NOT NULL AND readback_verified IS TRUE
    ))
);
CREATE INDEX IF NOT EXISTS switch_requests_state_idx ON jt_workbench.switch_change_requests (state, created_at DESC);
CREATE INDEX IF NOT EXISTS switch_requests_key_idx ON jt_workbench.switch_change_requests (switch_key, created_at DESC);

-- Append-only bilateral audit trail for hot-switch workflow, live apply, and emergency kill switch.
CREATE TABLE IF NOT EXISTS jt_workbench.switch_audit (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    timestamp bigint NOT NULL,
    actor text NOT NULL REFERENCES jt_workbench.accounts (username),
    action text NOT NULL CHECK (action IN ('request', 'approve', 'reject', 'cancel', 'apply', 'kill_switch')),
    request_id text REFERENCES jt_workbench.switch_change_requests (request_id),
    switch_key text NOT NULL CHECK (switch_key ~ '^[A-Z][A-Z0-9_]{1,80}$'),
    target_value text CHECK (target_value IS NULL OR char_length(target_value) <= 4096),
    before_sha256 text CHECK (before_sha256 IS NULL OR before_sha256 ~ '^[0-9a-f]{64}$'),
    after_sha256 text CHECK (after_sha256 IS NULL OR after_sha256 ~ '^[0-9a-f]{64}$'),
    readback_verified boolean NOT NULL DEFAULT false,
    outcome text NOT NULL CHECK (outcome IN ('success', 'denied', 'conflict', 'verify_failed', 'reload_failed', 'unavailable')),
    reason text NOT NULL CHECK (char_length(reason) BETWEEN 1 AND 280)
);
CREATE INDEX IF NOT EXISTS switch_audit_key_idx ON jt_workbench.switch_audit (switch_key, id DESC);

-- Version marker, readable by runtime role.
CREATE TABLE IF NOT EXISTS jt_workbench.workbench_v2_ow3_version (version integer PRIMARY KEY CHECK (version = 9));
INSERT INTO jt_workbench.workbench_v2_ow3_version VALUES (9) ON CONFLICT DO NOTHING;

-- Least-privilege runtime grants.
GRANT SELECT ON jt_workbench.workbench_v2_ow3_version TO jt_workbench_runtime;
GRANT SELECT, INSERT ON jt_workbench.feedback_audit TO jt_workbench_runtime;
GRANT SELECT, INSERT ON jt_workbench.switch_audit TO jt_workbench_runtime;
GRANT SELECT, INSERT ON jt_workbench.switch_change_requests TO jt_workbench_runtime;
GRANT UPDATE (
    state, reviewer, reviewed_at, review_note,
    applied_by, applied_at, applied_sha256, readback_verified
) ON jt_workbench.switch_change_requests TO jt_workbench_runtime;
