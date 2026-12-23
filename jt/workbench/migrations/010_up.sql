-- OW4 (#3568, Refs #1887, Refs #3567):
--   1. Expand jt_workbench.audit vocabulary with concierge_*, growth_*, and billing_* actions and metadata columns.
--   2. Add strictly append-only concierge_audit (SELECT, INSERT only) for SERVICE-REQUEST@1 host channel actions.
--   3. Add growth_funnels (coarse aggregate website /guides & 4 micro-tools + postcard SRC-... snapshots; zero PII)
--      and append-only growth_postcard_attributions linking early_access_requests to SRC-... codes.
--   4. Add billing_promo_batches (masked prefix + SHA-256 hash only; zero plaintext promo codes),
--      billing_refund_tickets (four-eyes author != reviewer enforced by CHECK constraint), and strictly
--      append-only billing_audit (SELECT, INSERT only).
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
    'switch_request_cancel', 'switch_apply', 'switch_kill',
    'concierge_view', 'concierge_advance', 'concierge_clear_note',
    'growth_snapshot_import',
    'billing_query', 'billing_promo_create', 'billing_promo_disable',
    'billing_refund_create', 'billing_refund_approve', 'billing_refund_reject'
));

ALTER TABLE jt_workbench.audit ADD COLUMN IF NOT EXISTS concierge_ref text;
ALTER TABLE jt_workbench.audit ADD COLUMN IF NOT EXISTS concierge_reason text;
ALTER TABLE jt_workbench.audit DROP CONSTRAINT IF EXISTS audit_concierge_check;
ALTER TABLE jt_workbench.audit ADD CONSTRAINT audit_concierge_check CHECK (
    (concierge_ref IS NULL OR concierge_ref ~ '^[a-z0-9:_-]{1,64}$')
    AND (concierge_reason IS NULL OR char_length(concierge_reason) BETWEEN 1 AND 280)
    AND CASE
        WHEN action IN ('concierge_view', 'concierge_advance', 'concierge_clear_note') THEN
            concierge_ref IS NOT NULL
            AND (action <> 'concierge_advance' OR concierge_reason IS NOT NULL)
        ELSE concierge_ref IS NULL AND concierge_reason IS NULL
    END
);

ALTER TABLE jt_workbench.audit ADD COLUMN IF NOT EXISTS growth_ref text;
ALTER TABLE jt_workbench.audit DROP CONSTRAINT IF EXISTS audit_growth_check;
ALTER TABLE jt_workbench.audit ADD CONSTRAINT audit_growth_check CHECK (
    (growth_ref IS NULL OR growth_ref ~ '^[a-z0-9:_-]{1,64}$')
    AND CASE
        WHEN action = 'growth_snapshot_import' THEN growth_ref IS NOT NULL
        ELSE growth_ref IS NULL
    END
);

ALTER TABLE jt_workbench.audit ADD COLUMN IF NOT EXISTS billing_ref text;
ALTER TABLE jt_workbench.audit ADD COLUMN IF NOT EXISTS billing_reason text;
ALTER TABLE jt_workbench.audit DROP CONSTRAINT IF EXISTS audit_billing_check;
ALTER TABLE jt_workbench.audit ADD CONSTRAINT audit_billing_check CHECK (
    (billing_ref IS NULL OR billing_ref ~ '^[a-z0-9:_-]{1,64}$')
    AND (billing_reason IS NULL OR char_length(billing_reason) BETWEEN 1 AND 280)
    AND CASE
        WHEN action IN (
            'billing_query', 'billing_promo_create', 'billing_promo_disable',
            'billing_refund_create', 'billing_refund_approve', 'billing_refund_reject'
        ) THEN
            billing_ref IS NOT NULL
            AND (
                action NOT IN ('billing_promo_disable', 'billing_refund_create', 'billing_refund_approve', 'billing_refund_reject')
                OR billing_reason IS NOT NULL
            )
        ELSE billing_ref IS NULL AND billing_reason IS NULL
    END
);

-- 2. Append-only concierge operations audit (SERVICE-REQUEST@1).
CREATE TABLE IF NOT EXISTS jt_workbench.concierge_audit (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    timestamp bigint NOT NULL,
    actor text NOT NULL REFERENCES jt_workbench.accounts (username),
    action text NOT NULL CHECK (action IN ('list', 'view', 'advance', 'clear_note')),
    request_ref text NOT NULL CHECK (request_ref ~ '^[a-z0-9:_-]{1,64}$'),
    target_state text CHECK (target_state IS NULL OR target_state IN (
        'accepted', 'quoted', 'arranged', 'in_progress',
        'completed', 'user_cancelled', 'unavailable', 'outcome_unknown'
    )),
    outcome text NOT NULL CHECK (outcome IN (
        'success', 'denied', 'not_found', 'conflict', 'invalid', 'unavailable', 'unknown_outcome'
    )),
    note text CHECK (note IS NULL OR char_length(note) <= 280)
);
CREATE INDEX IF NOT EXISTS concierge_audit_ref_idx ON jt_workbench.concierge_audit (request_ref, id DESC);

-- 3. Growth attribution coarse aggregate snapshots (zero user PII, zero email, zero IP).
CREATE TABLE IF NOT EXISTS jt_workbench.growth_funnels (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    day date NOT NULL,
    ref_channel text NOT NULL CHECK (ref_channel IN (
        'google', 'bing', 'chatgpt', 'perplexity', 'claude', 'reddit', 'social', 'postcard', 'direct'
    )),
    page_group text NOT NULL CHECK (page_group IN ('guides', 'tool', 'landing', 'postcard')),
    page_slug text NOT NULL CHECK (page_slug ~ '^[a-z0-9/_-]{1,64}$'),
    postcard_code text NOT NULL DEFAULT '' CHECK (postcard_code = '' OR postcard_code ~ '^SRC-[A-Z0-9_-]{2,24}$'),
    impressions integer NOT NULL DEFAULT 0 CHECK (impressions >= 0 AND impressions <= 100000000),
    clicks integer NOT NULL DEFAULT 0 CHECK (clicks >= 0 AND clicks <= impressions),
    conversions integer NOT NULL DEFAULT 0 CHECK (conversions >= 0 AND conversions <= clicks),
    source_label text NOT NULL CHECK (source_label ~ '^[a-z0-9._:-]{1,64}$'),
    imported_by text NOT NULL REFERENCES jt_workbench.accounts (username),
    imported_at bigint NOT NULL,
    UNIQUE (day, ref_channel, page_group, page_slug, postcard_code)
);
CREATE INDEX IF NOT EXISTS growth_funnels_day_idx ON jt_workbench.growth_funnels (day DESC, ref_channel);

-- Append-only mapping linking existing early_access_requests to SRC-... postcard attribution codes.
CREATE TABLE IF NOT EXISTS jt_workbench.growth_postcard_attributions (
    request_id text PRIMARY KEY REFERENCES jt_workbench.early_access_requests (request_id),
    postcard_code text NOT NULL CHECK (postcard_code ~ '^SRC-[A-Z0-9_-]{2,24}$'),
    recorded_by text NOT NULL REFERENCES jt_workbench.accounts (username),
    recorded_at bigint NOT NULL
);
CREATE INDEX IF NOT EXISTS growth_postcard_code_idx ON jt_workbench.growth_postcard_attributions (postcard_code);

-- 4. Commercialization & Apple IAP support tables (zero plaintext promo codes, zero plaintext email).
CREATE TABLE IF NOT EXISTS jt_workbench.billing_promo_batches (
    batch_id text PRIMARY KEY CHECK (batch_id ~ '^[0-9a-f]{32}$'),
    code_prefix text NOT NULL CHECK (code_prefix ~ '^[A-Z0-9]{2,6}$'),
    code_sha256 text NOT NULL UNIQUE CHECK (code_sha256 ~ '^[0-9a-f]{64}$'),
    code_last4_mask text NOT NULL CHECK (code_last4_mask ~ '^[A-Z0-9]{2,6}\*{4}[A-Z0-9]{0,4}$'),
    campaign text NOT NULL CHECK (char_length(campaign) BETWEEN 1 AND 80),
    product_tier text NOT NULL CHECK (product_tier IN ('monthly', 'annual', 'trip_pass', 'vip_beta')),
    max_redemptions integer NOT NULL CHECK (max_redemptions BETWEEN 1 AND 100000),
    redeemed_count integer NOT NULL DEFAULT 0 CHECK (redeemed_count >= 0 AND redeemed_count <= max_redemptions),
    expires_at bigint,
    state text NOT NULL DEFAULT 'active' CHECK (state IN ('active', 'exhausted', 'expired', 'disabled')),
    reason text NOT NULL CHECK (char_length(reason) BETWEEN 1 AND 280),
    created_by text NOT NULL REFERENCES jt_workbench.accounts (username),
    created_at bigint NOT NULL,
    disabled_by text REFERENCES jt_workbench.accounts (username),
    disabled_at bigint,
    disable_reason text CHECK (disable_reason IS NULL OR char_length(disable_reason) BETWEEN 1 AND 280),
    CHECK (state <> 'disabled' OR (disabled_by IS NOT NULL AND disabled_at IS NOT NULL AND disable_reason IS NOT NULL))
);
CREATE INDEX IF NOT EXISTS billing_promo_state_idx ON jt_workbench.billing_promo_batches (state, created_at DESC);

CREATE TABLE IF NOT EXISTS jt_workbench.billing_refund_tickets (
    ticket_id text PRIMARY KEY CHECK (ticket_id ~ '^[0-9a-f]{32}$'),
    account_id text NOT NULL CHECK (account_id ~ '^[a-z0-9]{12}$'),
    order_ref_mask text NOT NULL CHECK (order_ref_mask ~ '^[A-Za-z0-9*._-]{4,32}$'),
    product_tier text NOT NULL CHECK (product_tier IN ('monthly', 'annual', 'trip_pass', 'vip_beta', 'unknown')),
    reason text NOT NULL CHECK (char_length(reason) BETWEEN 1 AND 280),
    author text NOT NULL REFERENCES jt_workbench.accounts (username),
    created_at bigint NOT NULL,
    state text NOT NULL DEFAULT 'pending' CHECK (state IN ('pending', 'approved', 'rejected')),
    reviewer text REFERENCES jt_workbench.accounts (username),
    reviewed_at bigint,
    review_note text CHECK (review_note IS NULL OR char_length(review_note) BETWEEN 1 AND 280),
    CHECK (reviewer IS NULL OR reviewer <> author),
    CHECK (state = 'pending' OR (reviewer IS NOT NULL AND reviewed_at IS NOT NULL AND review_note IS NOT NULL)),
    CHECK (state <> 'pending' OR (reviewer IS NULL AND reviewed_at IS NULL AND review_note IS NULL))
);
CREATE INDEX IF NOT EXISTS billing_refund_state_idx ON jt_workbench.billing_refund_tickets (state, created_at DESC);

CREATE TABLE IF NOT EXISTS jt_workbench.billing_audit (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    timestamp bigint NOT NULL,
    actor text NOT NULL REFERENCES jt_workbench.accounts (username),
    action text NOT NULL CHECK (action IN (
        'query_subscription', 'promo_create', 'promo_disable',
        'refund_create', 'refund_approve', 'refund_reject'
    )),
    target_ref text NOT NULL CHECK (target_ref ~ '^[a-z0-9:_-]{1,64}$'),
    outcome text NOT NULL CHECK (outcome IN ('success', 'denied', 'not_found', 'conflict', 'invalid', 'unavailable')),
    reason text CHECK (reason IS NULL OR char_length(reason) <= 280)
);
CREATE INDEX IF NOT EXISTS billing_audit_ref_idx ON jt_workbench.billing_audit (target_ref, id DESC);

-- Version marker, readable by runtime role.
CREATE TABLE IF NOT EXISTS jt_workbench.workbench_v2_ow4_version (version integer PRIMARY KEY CHECK (version = 10));
INSERT INTO jt_workbench.workbench_v2_ow4_version VALUES (10) ON CONFLICT DO NOTHING;

-- Least-privilege runtime grants (no DELETE, no TRUNCATE anywhere).
GRANT SELECT ON jt_workbench.workbench_v2_ow4_version TO jt_workbench_runtime;
GRANT SELECT, INSERT ON jt_workbench.concierge_audit TO jt_workbench_runtime;
GRANT SELECT, INSERT ON jt_workbench.growth_postcard_attributions TO jt_workbench_runtime;
GRANT SELECT, INSERT ON jt_workbench.billing_audit TO jt_workbench_runtime;

GRANT SELECT, INSERT ON jt_workbench.growth_funnels TO jt_workbench_runtime;
GRANT UPDATE (impressions, clicks, conversions, source_label, imported_by, imported_at)
    ON jt_workbench.growth_funnels TO jt_workbench_runtime;

GRANT SELECT, INSERT ON jt_workbench.billing_promo_batches TO jt_workbench_runtime;
GRANT UPDATE (redeemed_count, state, disabled_by, disabled_at, disable_reason)
    ON jt_workbench.billing_promo_batches TO jt_workbench_runtime;

GRANT SELECT, INSERT ON jt_workbench.billing_refund_tickets TO jt_workbench_runtime;
GRANT UPDATE (state, reviewer, reviewed_at, review_note)
    ON jt_workbench.billing_refund_tickets TO jt_workbench_runtime;
