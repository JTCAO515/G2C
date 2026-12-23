-- OW2 (#3566, Refs #1887):
--   1. Absorb OW1 PR #3569 R2 hardening: close picks_audit.action CHECK enum and narrow
--      column-level UPDATE grants on picks_change_requests / picks_correction_tickets.
--   2. Add Early Access approval queue (privacy-safe: masked email + HMAC-SHA256 only, zero plaintext
--      email column) and strictly append-only early_access_audit table.
--   3. Expand jt_workbench.audit vocabulary with early_access_* actions and metadata columns.
-- Runs as jt_workbench_owner inside the migrate transaction; safe to repeat.

-- 1. Close picks_audit.action CHECK constraint to the exact 14 actions emitted by picks_store.py.
DO $$
DECLARE
    old_check text;
BEGIN
    FOR old_check IN
        SELECT conname FROM pg_constraint
        WHERE conrelid = 'jt_workbench.picks_audit'::regclass AND contype = 'c'
          AND pg_get_constraintdef(oid) LIKE '%char_length(action)%'
    LOOP
        EXECUTE format('ALTER TABLE jt_workbench.picks_audit DROP CONSTRAINT %I', old_check);
    END LOOP;
END $$;
ALTER TABLE jt_workbench.picks_audit DROP CONSTRAINT IF EXISTS picks_audit_action_check;
ALTER TABLE jt_workbench.picks_audit ADD CONSTRAINT picks_audit_action_check CHECK (action IN (
    'propose_editorial', 'propose_fact', 'propose_revoke_fact',
    'publish_editorial', 'publish_fact', 'publish_revoke_fact',
    'reject_editorial', 'reject_fact', 'reject_revoke_fact',
    'cancel_editorial', 'cancel_fact', 'cancel_revoke_fact',
    'create_ticket', 'dismiss_ticket'
));

-- Narrow runtime UPDATE privileges on Picks workflow tables to mutable resolution columns only.
REVOKE UPDATE ON jt_workbench.picks_change_requests FROM jt_workbench_runtime;
GRANT UPDATE (state, reviewer, reviewed_at, published_revision, resolution_note)
    ON jt_workbench.picks_change_requests TO jt_workbench_runtime;

REVOKE UPDATE ON jt_workbench.picks_correction_tickets FROM jt_workbench_runtime;
GRANT UPDATE (state, linked_request_id, reviewer, resolved_at, resolved_revision, resolution_note)
    ON jt_workbench.picks_correction_tickets TO jt_workbench_runtime;

-- 2. Expand immutable workbench audit vocabulary for Early Access queue and review events.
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
ALTER TABLE jt_workbench.audit ADD COLUMN IF NOT EXISTS early_access_ref text;
ALTER TABLE jt_workbench.audit ADD COLUMN IF NOT EXISTS early_access_reason text;
ALTER TABLE jt_workbench.audit DROP CONSTRAINT IF EXISTS audit_early_access_check;
ALTER TABLE jt_workbench.audit ADD CONSTRAINT audit_early_access_check CHECK (
    (early_access_ref IS NULL OR early_access_ref ~ '^[a-z0-9:_-]{1,64}$')
    AND (early_access_reason IS NULL OR char_length(early_access_reason) BETWEEN 1 AND 280)
    AND CASE
        WHEN action IN (
            'early_access_enqueue', 'early_access_import', 'early_access_approve',
            'early_access_reject', 'early_access_lookup'
        ) THEN early_access_ref IS NOT NULL
            AND (
                action <> 'early_access_reject'
                OR result = 'denied'
                OR early_access_reason IS NOT NULL
            )
        ELSE early_access_ref IS NULL AND early_access_reason IS NULL
    END
);

-- 3. Early Access approval queue (zero plaintext email stored; mask + keyed HMAC-SHA256 only).
CREATE TABLE IF NOT EXISTS jt_workbench.early_access_requests (
    request_id text PRIMARY KEY CHECK (request_id ~ '^[0-9a-f]{32}$'),
    email_mask text NOT NULL CHECK (char_length(email_mask) BETWEEN 4 AND 128 AND email_mask LIKE '%***%@%' AND email_mask !~ '\s'),
    email_hmac text NOT NULL UNIQUE CHECK (email_hmac ~ '^[0-9a-f]{64}$'),
    applicant_name text NOT NULL CHECK (char_length(applicant_name) BETWEEN 1 AND 100),
    source_label text NOT NULL CHECK (source_label IN (
        'Friend or family', 'Search', 'Instagram', 'TikTok', 'YouTube',
        'Xiaohongshu (RED)', 'Reddit', 'Event', 'Other'
    )),
    ref_channel text NOT NULL CHECK (ref_channel IN (
        'google', 'bing', 'chatgpt', 'perplexity', 'claude', 'reddit', 'social', 'postcard', 'direct'
    )),
    country text NOT NULL DEFAULT '' CHECK (char_length(country) <= 80),
    travel_window text NOT NULL DEFAULT '' CHECK (travel_window IN (
        '', 'Within 3 months', '3–6 months', '6–12 months', 'Not sure', 'Already in China'
    )),
    destinations jsonb NOT NULL DEFAULT '[]'::jsonb CHECK (jsonb_typeof(destinations) = 'array'),
    needs jsonb NOT NULL DEFAULT '[]'::jsonb CHECK (jsonb_typeof(needs) = 'array'),
    consent_abroad boolean NOT NULL CHECK (consent_abroad IS TRUE),
    status text NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'approved', 'rejected')),
    created_at bigint NOT NULL,
    reviewed_by text REFERENCES jt_workbench.accounts (username),
    reviewed_at bigint,
    review_note text CHECK (review_note IS NULL OR char_length(review_note) BETWEEN 1 AND 280),
    allowlist_ref text CHECK (allowlist_ref IS NULL OR char_length(allowlist_ref) BETWEEN 1 AND 128),
    invite_status text NOT NULL DEFAULT 'not_sent' CHECK (invite_status IN ('not_sent', 'queued', 'sent', 'failed')),
    CHECK (status <> 'rejected' OR (reviewed_by IS NOT NULL AND reviewed_at IS NOT NULL AND review_note IS NOT NULL)),
    CHECK (status <> 'approved' OR (reviewed_by IS NOT NULL AND reviewed_at IS NOT NULL
        AND allowlist_ref IS NOT NULL AND invite_status IN ('queued', 'sent')))
);
CREATE INDEX IF NOT EXISTS early_access_status_idx ON jt_workbench.early_access_requests (status, created_at DESC);
CREATE INDEX IF NOT EXISTS early_access_channel_idx ON jt_workbench.early_access_requests (ref_channel, created_at DESC);

-- Append-only bilateral audit trail for Early Access queue operations (zero email column).
CREATE TABLE IF NOT EXISTS jt_workbench.early_access_audit (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    timestamp bigint NOT NULL,
    actor text REFERENCES jt_workbench.accounts (username),
    action text NOT NULL CHECK (action IN ('enqueue', 'import', 'approve', 'reject', 'lookup', 'dispatch_failed')),
    request_id text REFERENCES jt_workbench.early_access_requests (request_id),
    ref_channel text CHECK (ref_channel IS NULL OR ref_channel IN (
        'google', 'bing', 'chatgpt', 'perplexity', 'claude', 'reddit', 'social', 'postcard', 'direct'
    )),
    outcome text NOT NULL CHECK (outcome IN ('success', 'denied', 'duplicate', 'unavailable')),
    note text CHECK (note IS NULL OR char_length(note) <= 280)
);
CREATE INDEX IF NOT EXISTS early_access_audit_req_idx ON jt_workbench.early_access_audit (request_id, id DESC);

-- Version marker, readable by the runtime role.
CREATE TABLE IF NOT EXISTS jt_workbench.workbench_v2_ow2_version (version integer PRIMARY KEY CHECK (version = 8));
INSERT INTO jt_workbench.workbench_v2_ow2_version VALUES (8) ON CONFLICT DO NOTHING;

-- Least-privilege runtime grants: early_access_audit is strictly append-only (SELECT + INSERT only);
-- early_access_requests allows UPDATE only on review/dispatch outcome columns.
GRANT SELECT ON jt_workbench.workbench_v2_ow2_version TO jt_workbench_runtime;
GRANT SELECT, INSERT ON jt_workbench.early_access_audit TO jt_workbench_runtime;
GRANT SELECT, INSERT ON jt_workbench.early_access_requests TO jt_workbench_runtime;
GRANT UPDATE (status, reviewed_by, reviewed_at, review_note, allowlist_ref, invite_status)
    ON jt_workbench.early_access_requests TO jt_workbench_runtime;
