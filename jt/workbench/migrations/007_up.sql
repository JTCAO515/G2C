-- OW1 (#3565, Refs #1887): fine-grained RBAC roles + PostgreSQL persistence for Lio's Picks CMS
-- and immutable Picks audit metadata. Runs as jt_workbench_owner inside the migrate transaction;
-- every statement is safe to repeat.

-- 1. Expand role checks on accounts and sessions while retaining legacy operator/reviewer compatibility.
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
ALTER TABLE jt_workbench.accounts ADD CONSTRAINT accounts_role_check CHECK (role IN (
    'admin', 'ops', 'content', 'support', 'auditor', 'operator', 'reviewer'
));
ALTER TABLE jt_workbench.sessions ADD CONSTRAINT sessions_role_check CHECK (role IN (
    'admin', 'ops', 'content', 'support', 'auditor', 'operator', 'reviewer'
));

-- 2. Expand immutable workbench audit vocabulary for Lio's Picks CMS actions.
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
ALTER TABLE jt_workbench.audit ADD COLUMN IF NOT EXISTS picks_ref text;
ALTER TABLE jt_workbench.audit ADD COLUMN IF NOT EXISTS picks_reason text;
ALTER TABLE jt_workbench.audit DROP CONSTRAINT IF EXISTS audit_picks_check;
ALTER TABLE jt_workbench.audit ADD CONSTRAINT audit_picks_check CHECK (
    (picks_ref IS NULL OR char_length(picks_ref) BETWEEN 1 AND 200)
    AND (picks_reason IS NULL OR char_length(picks_reason) BETWEEN 1 AND 280)
    AND CASE
        WHEN action IN (
            'picks_propose', 'picks_publish', 'picks_revoke', 'picks_reject', 'picks_cancel',
            'picks_ticket_create', 'picks_ticket_dismiss', 'picks_export'
        ) THEN picks_ref IS NOT NULL
            AND (
                action NOT IN ('picks_revoke', 'picks_ticket_dismiss', 'picks_reject')
                OR result = 'denied'
                OR picks_reason IS NOT NULL
            )
        ELSE picks_ref IS NULL AND picks_reason IS NULL
    END
);

-- 3. Persistent Lio's Picks CMS state (zero emails, zero Ed25519 private keys).
CREATE TABLE IF NOT EXISTS jt_workbench.picks_city_state (
    city text PRIMARY KEY CHECK (city ~ '^[a-z][a-z0-9_-]{0,47}$'),
    revision integer NOT NULL DEFAULT 0 CHECK (revision >= 0),
    updated_at bigint NOT NULL
);

CREATE TABLE IF NOT EXISTS jt_workbench.picks_places (
    place_id text PRIMARY KEY CHECK (char_length(place_id) BETWEEN 1 AND 128),
    city text NOT NULL REFERENCES jt_workbench.picks_city_state (city),
    editorial_recommended boolean NOT NULL DEFAULT false,
    editorial_reason text CHECK (editorial_reason IS NULL OR char_length(editorial_reason) <= 280),
    editorial_author text REFERENCES jt_workbench.accounts (username),
    editorial_reviewer text REFERENCES jt_workbench.accounts (username),
    editorial_updated_at bigint,
    CHECK (editorial_author IS NULL OR editorial_reviewer IS NULL OR editorial_author <> editorial_reviewer)
);
CREATE INDEX IF NOT EXISTS picks_places_city_idx ON jt_workbench.picks_places (city);

CREATE TABLE IF NOT EXISTS jt_workbench.picks_facts (
    place_id text NOT NULL REFERENCES jt_workbench.picks_places (place_id),
    fact_key text NOT NULL CHECK (fact_key IN (
        'english_front_desk', 'english_menu', 'human_ordering',
        'local_phone_required', 'booking_rule', 'noise_level'
    )),
    status text NOT NULL CHECK (status IN ('satisfied', 'unsatisfied', 'unknown')),
    hours text CHECK (hours IS NULL OR char_length(hours) <= 280),
    reason text CHECK (reason IS NULL OR char_length(reason) <= 280),
    verified_on date,
    review_due_on date,
    source_url text CHECK (source_url IS NULL OR (char_length(source_url) <= 2048 AND source_url ~ '^https://')),
    verifier text REFERENCES jt_workbench.accounts (username),
    reviewer text REFERENCES jt_workbench.accounts (username),
    correction_ticket_id text,
    revoked_reason text CHECK (revoked_reason IS NULL OR char_length(revoked_reason) <= 280),
    updated_at bigint NOT NULL,
    PRIMARY KEY (place_id, fact_key),
    CHECK (verified_on IS NULL OR review_due_on IS NULL OR review_due_on >= verified_on),
    CHECK (status = 'unknown' OR (verified_on IS NOT NULL AND review_due_on IS NOT NULL))
);

-- Append-only published unsigned g2c-picks-overlay.1 snapshots (DB-enforced author != reviewer).
CREATE TABLE IF NOT EXISTS jt_workbench.picks_snapshots (
    city text NOT NULL REFERENCES jt_workbench.picks_city_state (city),
    revision integer NOT NULL CHECK (revision >= 1),
    generated_on date NOT NULL,
    payload_sha256 text NOT NULL CHECK (payload_sha256 ~ '^[0-9a-f]{64}$'),
    overlay_bytes bytea NOT NULL CHECK (octet_length(overlay_bytes) BETWEEN 1 AND 1048576),
    author text NOT NULL REFERENCES jt_workbench.accounts (username),
    reviewer text NOT NULL REFERENCES jt_workbench.accounts (username),
    published_at bigint NOT NULL,
    kind text NOT NULL CHECK (kind IN ('editorial', 'fact', 'revoke_fact')),
    place_id text NOT NULL,
    correction_ticket_id text,
    PRIMARY KEY (city, revision),
    CHECK (author <> reviewer)
);

CREATE TABLE IF NOT EXISTS jt_workbench.picks_change_requests (
    request_id text PRIMARY KEY CHECK (request_id ~ '^[0-9a-f]{32}$'),
    city text NOT NULL REFERENCES jt_workbench.picks_city_state (city),
    place_id text NOT NULL,
    kind text NOT NULL CHECK (kind IN ('editorial', 'fact', 'revoke_fact')),
    expected_revision integer NOT NULL CHECK (expected_revision >= 0),
    author text NOT NULL REFERENCES jt_workbench.accounts (username),
    created_at bigint NOT NULL,
    summary text NOT NULL CHECK (char_length(summary) BETWEEN 1 AND 280),
    data jsonb NOT NULL,
    digest text NOT NULL CHECK (digest ~ '^[0-9a-f]{64}$'),
    state text NOT NULL CHECK (state IN ('pending', 'approved', 'rejected', 'cancelled')),
    reviewer text REFERENCES jt_workbench.accounts (username),
    reviewed_at bigint,
    published_revision integer CHECK (published_revision IS NULL OR published_revision >= 1),
    correction_ticket_id text,
    revoked_reason text CHECK (revoked_reason IS NULL OR char_length(revoked_reason) <= 280),
    resolution_note text CHECK (resolution_note IS NULL OR char_length(resolution_note) <= 280),
    CHECK (state <> 'approved' OR (reviewer IS NOT NULL AND reviewer <> author AND published_revision IS NOT NULL)),
    CHECK (state <> 'rejected' OR (reviewer IS NOT NULL AND reviewer <> author AND resolution_note IS NOT NULL)),
    CHECK (kind <> 'revoke_fact' OR (revoked_reason IS NOT NULL AND char_length(revoked_reason) >= 1))
);
CREATE INDEX IF NOT EXISTS picks_change_requests_place_idx ON jt_workbench.picks_change_requests (place_id, created_at DESC);
CREATE INDEX IF NOT EXISTS picks_change_requests_state_idx ON jt_workbench.picks_change_requests (state, city);

CREATE TABLE IF NOT EXISTS jt_workbench.picks_correction_tickets (
    ticket_id text PRIMARY KEY CHECK (ticket_id ~ '^[0-9a-f]{16}$'),
    city text NOT NULL REFERENCES jt_workbench.picks_city_state (city),
    place_id text NOT NULL,
    fact_key text NOT NULL CHECK (fact_key IN (
        'english_front_desk', 'english_menu', 'human_ordering',
        'local_phone_required', 'booking_rule', 'noise_level'
    )),
    summary text NOT NULL CHECK (char_length(summary) BETWEEN 1 AND 280),
    source_url text CHECK (source_url IS NULL OR (char_length(source_url) <= 2048 AND source_url ~ '^https://')),
    author text NOT NULL REFERENCES jt_workbench.accounts (username),
    created_at bigint NOT NULL,
    state text NOT NULL CHECK (state IN ('open', 'pending_review', 'confirmed', 'dismissed')),
    linked_request_id text REFERENCES jt_workbench.picks_change_requests (request_id),
    reviewer text REFERENCES jt_workbench.accounts (username),
    resolved_at bigint,
    resolved_revision integer CHECK (resolved_revision IS NULL OR resolved_revision >= 1),
    resolution_note text CHECK (resolution_note IS NULL OR char_length(resolution_note) <= 280),
    CHECK (state <> 'dismissed' OR (reviewer IS NOT NULL AND reviewer <> author AND resolution_note IS NOT NULL)),
    CHECK (state <> 'confirmed' OR (reviewer IS NOT NULL AND reviewer <> author AND resolved_revision IS NOT NULL))
);
CREATE INDEX IF NOT EXISTS picks_tickets_city_idx ON jt_workbench.picks_correction_tickets (city, state);

-- Append-only per-place audit trail for Lio's Picks (never included in public exports).
CREATE TABLE IF NOT EXISTS jt_workbench.picks_audit (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    timestamp bigint NOT NULL,
    actor text NOT NULL REFERENCES jt_workbench.accounts (username),
    action text NOT NULL CHECK (char_length(action) BETWEEN 1 AND 64),
    city text NOT NULL,
    place_id text,
    fact_key text,
    revision integer CHECK (revision IS NULL OR revision >= 0),
    request_id text,
    ticket_id text,
    note text CHECK (note IS NULL OR char_length(note) <= 280)
);
CREATE INDEX IF NOT EXISTS picks_audit_place_idx ON jt_workbench.picks_audit (place_id, id DESC);

-- Version marker, readable by the runtime role.
CREATE TABLE IF NOT EXISTS jt_workbench.workbench_v2_ow1_version (version integer PRIMARY KEY CHECK (version = 7));
INSERT INTO jt_workbench.workbench_v2_ow1_version VALUES (7) ON CONFLICT DO NOTHING;

-- Least-privilege runtime grants: snapshots and audit are strictly append-only (SELECT + INSERT only).
GRANT SELECT ON jt_workbench.workbench_v2_ow1_version TO jt_workbench_runtime;
GRANT SELECT, INSERT ON jt_workbench.picks_snapshots, jt_workbench.picks_audit TO jt_workbench_runtime;
GRANT SELECT, INSERT, UPDATE ON jt_workbench.picks_city_state, jt_workbench.picks_places,
    jt_workbench.picks_facts, jt_workbench.picks_change_requests,
    jt_workbench.picks_correction_tickets TO jt_workbench_runtime;
