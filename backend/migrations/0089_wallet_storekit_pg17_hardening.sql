-- local runtime only: Plan C Wave 2 WP-13 + WP-14 (#3653) — PostgreSQL 17 hardening for
-- Call Lio voice wallet, Apple 3.1.1 never-expiring IAP top-ups, SKU-agnostic entitlements,
-- single-active session leasing across all accounts (trial + paid), shared daily voice usage,
-- and authoritative Apple transaction state / out-of-order refund tombstones.
--
-- Covers Red-Team items: RT-08, RT-09, RT-10, RT-11, RT-29, RT-33, RT-34, RT-35.
--
-- Security redlines (strictly aligned with 0088):
--   - ENABLE + FORCE ROW LEVEL SECURITY on all new tables; REVOKE ALL FROM PUBLIC.
--   - ZERO SECURITY DEFINER functions; ZERO new roles; all trigger functions use
--     SECURITY INVOKER SET search_path = ''.
--   - cj_m1_runtime holds ZERO DELETE and ZERO TRUNCATE privileges on any table.
--   - Every table permitting cj_local_cleanup UPDATE or DELETE also carries a matching
--     FOR SELECT RLS policy.
--   - BEFORE TRUNCATE refusal trigger on all new tables.

-- ---------------------------------------------------------------------------
-- 1. RT-11 (Apple 3.1.1): Independent IAP voice top-ups NEVER expire (expires_at IS NULL)
--    + SKU-agnostic positive top-up support (`iap_topup` generic source_type)
--    + Optional expiration retained for gifted `free_trial` via `free_expires_at`
-- ---------------------------------------------------------------------------

-- 1a. public.cj_voice_wallets: drop 365-day topup expiry requirement, clear legacy 0088 topup_expires_at,
--     and add optional free_expires_at
ALTER TABLE public.cj_voice_wallets
    DROP CONSTRAINT IF EXISTS voice_wallets_topup_expiry_required;

UPDATE public.cj_voice_wallets
   SET topup_expires_at = NULL
 WHERE topup_expires_at IS NOT NULL;

ALTER TABLE public.cj_voice_wallets
    ADD COLUMN IF NOT EXISTS free_expires_at timestamptz
        CHECK (free_expires_at IS NULL OR pg_catalog.isfinite(free_expires_at));

GRANT INSERT (free_expires_at), UPDATE (free_expires_at) ON public.cj_voice_wallets TO cj_m1_runtime;

-- 1b. public.cj_voice_ledger: allow generic `iap_topup` & enforce `expires_at IS NULL` on new IAP top-ups
--     (NOT VALID preserves append-only historical 0088 ledger rows while strictly enforcing on all new writes!)
ALTER TABLE public.cj_voice_ledger
    DROP CONSTRAINT IF EXISTS cj_voice_ledger_source_type_check;
ALTER TABLE public.cj_voice_ledger
    ADD CONSTRAINT cj_voice_ledger_source_type_check CHECK (
        source_type IN (
            'free_trial',
            'trip_pass_grant',
            'iap_topup',
            'iap_topup_30m',
            'iap_topup_120m',
            'call_debit',
            'refund_reversal'
        )
    );

ALTER TABLE public.cj_voice_ledger
    DROP CONSTRAINT IF EXISTS voice_ledger_source_sign;
ALTER TABLE public.cj_voice_ledger
    ADD CONSTRAINT voice_ledger_source_sign CHECK (
        (
            source_type = 'free_trial'
            AND seconds_delta = 300
            AND free_seconds_delta = 300
            AND pass_seconds_delta = 0
            AND topup_seconds_delta = 0
        )
        OR (
            source_type = 'trip_pass_grant'
            AND seconds_delta > 0
            AND pass_seconds_delta = seconds_delta
            AND free_seconds_delta = 0
            AND topup_seconds_delta = 0
            AND expires_at IS NOT NULL
        )
        OR (
            source_type IN ('iap_topup', 'iap_topup_30m', 'iap_topup_120m')
            AND seconds_delta > 0
            AND topup_seconds_delta = seconds_delta
            AND free_seconds_delta = 0
            AND pass_seconds_delta = 0
            AND apple_transaction_id IS NOT NULL
            AND expires_at IS NULL
        )
        OR (
            source_type = 'call_debit'
            AND seconds_delta <= 0
            AND free_seconds_delta <= 0
            AND pass_seconds_delta <= 0
            AND topup_seconds_delta <= 0
            AND call_session_id IS NOT NULL
        )
        OR (
            source_type = 'refund_reversal'
            AND seconds_delta <= 0
            AND free_seconds_delta <= 0
            AND pass_seconds_delta <= 0
            AND topup_seconds_delta <= 0
            AND (apple_transaction_id IS NOT NULL OR reversal_of_ledger_id IS NOT NULL)
        )
    ) NOT VALID;

DROP INDEX IF EXISTS public.idx_cj_voice_ledger_apple_tx_grant_unique;
CREATE UNIQUE INDEX idx_cj_voice_ledger_apple_tx_grant_unique
    ON public.cj_voice_ledger (apple_transaction_id)
    WHERE apple_transaction_id IS NOT NULL
      AND source_type IN ('trip_pass_grant', 'iap_topup', 'iap_topup_30m', 'iap_topup_120m');

CREATE OR REPLACE FUNCTION public.cj_voice_ledger_check_reversal() RETURNS trigger
    LANGUAGE plpgsql SECURITY INVOKER SET search_path = '' AS $$
DECLARE
    orig_source_type text;
    orig_seconds integer;
BEGIN
    IF NEW.reversal_of_ledger_id IS NULL THEN
        RETURN NEW;
    END IF;
    IF NEW.source_type <> 'refund_reversal' THEN
        RAISE EXCEPTION USING
            ERRCODE = '23514',
            MESSAGE = 'only refund_reversal entries may reference reversal_of_ledger_id';
    END IF;
    SELECT source_type, seconds_delta
      INTO orig_source_type, orig_seconds
      FROM public.cj_voice_ledger
     WHERE ledger_id = NEW.reversal_of_ledger_id;
    IF orig_source_type IS NULL THEN
        RAISE EXCEPTION USING
            ERRCODE = '23503',
            MESSAGE = 'reversal_of_ledger_id target voice ledger entry not found';
    END IF;
    IF orig_source_type NOT IN ('trip_pass_grant', 'iap_topup', 'iap_topup_30m', 'iap_topup_120m')
       OR (-NEW.seconds_delta) > orig_seconds THEN
        RAISE EXCEPTION USING
            ERRCODE = '23514',
            MESSAGE = 'refund_reversal must reference a credit grant and cannot exceed original granted seconds';
    END IF;
    RETURN NEW;
END $$;
REVOKE EXECUTE ON FUNCTION public.cj_voice_ledger_check_reversal() FROM PUBLIC;

-- 1c. public.cj_voice_lots: nullable expires_at (clean legacy 0088 iap_topup rows first, then enforce NULL for iap_topup)
ALTER TABLE public.cj_voice_lots
    ALTER COLUMN expires_at DROP NOT NULL;

ALTER TABLE public.cj_voice_lots
    DROP CONSTRAINT IF EXISTS cj_voice_lots_expires_at_check;
ALTER TABLE public.cj_voice_lots
    ADD CONSTRAINT cj_voice_lots_expires_at_check CHECK (
        expires_at IS NULL OR pg_catalog.isfinite(expires_at)
    );

ALTER TABLE public.cj_voice_lots DISABLE TRIGGER voice_lots_guard_update;
UPDATE public.cj_voice_lots
   SET expires_at = NULL
 WHERE bucket = 'iap_topup'
   AND expires_at IS NOT NULL;
ALTER TABLE public.cj_voice_lots ENABLE TRIGGER voice_lots_guard_update;

ALTER TABLE public.cj_voice_lots
    DROP CONSTRAINT IF EXISTS cj_voice_lots_source_type_check;
ALTER TABLE public.cj_voice_lots
    ADD CONSTRAINT cj_voice_lots_source_type_check CHECK (
        source_type IN ('trip_pass_grant', 'iap_topup', 'iap_topup_30m', 'iap_topup_120m')
    );

ALTER TABLE public.cj_voice_lots
    DROP CONSTRAINT IF EXISTS voice_lots_bucket_source_match;
ALTER TABLE public.cj_voice_lots
    ADD CONSTRAINT voice_lots_bucket_source_match CHECK (
        (bucket = 'trip_pass' AND source_type = 'trip_pass_grant')
        OR (bucket = 'iap_topup' AND source_type IN ('iap_topup', 'iap_topup_30m', 'iap_topup_120m'))
    );

ALTER TABLE public.cj_voice_lots
    DROP CONSTRAINT IF EXISTS voice_lots_expiry_policy;
ALTER TABLE public.cj_voice_lots
    ADD CONSTRAINT voice_lots_expiry_policy CHECK (
        (bucket = 'trip_pass' AND expires_at IS NOT NULL)
        OR (bucket = 'iap_topup' AND expires_at IS NULL)
    );

DROP INDEX IF EXISTS public.idx_cj_voice_lots_fifo;
CREATE INDEX idx_cj_voice_lots_fifo
    ON public.cj_voice_lots (account_id, bucket, expires_at ASC NULLS LAST, created_at ASC, lot_id ASC)
    WHERE remaining_seconds > 0 AND revoked_at IS NULL;

-- ---------------------------------------------------------------------------
-- 2. SKU-Agnostic Entitlement Support on public.cj_commerce_entitlements
--    Accepts dynamically configured SKUs while preserving strict legacy pair checks.
-- ---------------------------------------------------------------------------
ALTER TABLE public.cj_commerce_entitlements
    DROP CONSTRAINT IF EXISTS cj_commerce_entitlements_sku_id_check;
ALTER TABLE public.cj_commerce_entitlements
    ADD CONSTRAINT cj_commerce_entitlements_sku_id_check CHECK (
        sku_id ~ '^[a-z0-9][a-z0-9_.-]{1,63}$'
    );

ALTER TABLE public.cj_commerce_entitlements
    DROP CONSTRAINT IF EXISTS cj_commerce_entitlements_apple_product_id_check;
ALTER TABLE public.cj_commerce_entitlements
    ADD CONSTRAINT cj_commerce_entitlements_apple_product_id_check CHECK (
        apple_product_id ~ '^[A-Za-z0-9][A-Za-z0-9_.-]{2,127}$'
    );

ALTER TABLE public.cj_commerce_entitlements
    DROP CONSTRAINT IF EXISTS commerce_entitlements_sku_apple_pair;
ALTER TABLE public.cj_commerce_entitlements
    ADD CONSTRAINT commerce_entitlements_sku_apple_pair CHECK (
        (sku_id = 'pass_sprint_7d' AND apple_product_id = 'space.go2china.app.pass.sprint7d')
        OR (sku_id = 'pass_explorer_14d' AND apple_product_id = 'space.go2china.app.pass.explorer14d')
        OR (sku_id = 'pass_explorer_30d' AND apple_product_id = 'space.go2china.app.pass.explorer30d')
        OR (sku_id = 'pass_duo_14d' AND apple_product_id = 'space.go2china.app.pass.duo14d')
        OR (sku_id = 'pass_guardian_14d' AND apple_product_id = 'space.go2china.app.pass.guardian14d')
        OR (sku_id = 'pass_business_annual' AND apple_product_id = 'space.go2china.app.pass.business_annual')
        OR (
            sku_id NOT IN (
                'pass_sprint_7d',
                'pass_explorer_14d',
                'pass_explorer_30d',
                'pass_duo_14d',
                'pass_guardian_14d',
                'pass_business_annual'
            )
            AND apple_product_id NOT IN (
                'space.go2china.app.pass.sprint7d',
                'space.go2china.app.pass.explorer14d',
                'space.go2china.app.pass.explorer30d',
                'space.go2china.app.pass.duo14d',
                'space.go2china.app.pass.guardian14d',
                'space.go2china.app.pass.business_annual'
            )
        )
    );

-- ---------------------------------------------------------------------------
-- 3. RT-08, RT-09, RT-29, RT-33: Single Active Session Lease Across ALL Accounts
--    (Trial + Paid) & Durable Gateway Control-Plane State on public.cj_voice_sessions
--    First safely close any historical duplicate active paid sessions from 0088 (keep newest per account).
WITH ranked_active AS (
    SELECT session_id,
           row_number() OVER (
               PARTITION BY account_id
               ORDER BY started_at DESC, session_id DESC
           ) AS rn
      FROM public.cj_voice_sessions
     WHERE status = 'active'
)
UPDATE public.cj_voice_sessions s
   SET status = 'aborted',
       end_reason = COALESCE(s.end_reason, 'server_shutdown'),
       ended_at = GREATEST(s.started_at, COALESCE(s.ended_at, pg_catalog.clock_timestamp())),
       updated_at = GREATEST(s.started_at, pg_catalog.clock_timestamp())
  FROM ranked_active r
 WHERE s.session_id = r.session_id
   AND r.rn > 1;

DROP INDEX IF EXISTS public.idx_cj_voice_sessions_single_active_trial;
CREATE UNIQUE INDEX idx_cj_voice_sessions_single_active_account
    ON public.cj_voice_sessions (account_id)
    WHERE status = 'active';

ALTER TABLE public.cj_voice_sessions
    DROP CONSTRAINT IF EXISTS cj_voice_sessions_end_reason_check;
ALTER TABLE public.cj_voice_sessions
    ADD CONSTRAINT cj_voice_sessions_end_reason_check CHECK (
        end_reason IS NULL
        OR end_reason IN (
            'user_hangup',
            'silence_timeout_60s',
            'trial_cap_120s',
            'wallet_exhausted',
            'budget_cap',
            'upstream_error',
            'network_disconnect',
            'client_aborted',
            'server_shutdown',
            'zombie_heartbeat_timeout',
            'wall_clock_limit_reached',
            'audio_guide_resume',
            'sos_switch'
        )
    );

ALTER TABLE public.cj_voice_sessions
    ADD COLUMN IF NOT EXISTS lease_epoch bigint NOT NULL DEFAULT 1
        CHECK (lease_epoch >= 1),
    ADD COLUMN IF NOT EXISTS session_cap_micro_usd bigint NOT NULL DEFAULT 180000
        CHECK (session_cap_micro_usd >= 0),
    ADD COLUMN IF NOT EXISTS media_ready_at timestamptz
        CHECK (media_ready_at IS NULL OR pg_catalog.isfinite(media_ready_at)),
    ADD COLUMN IF NOT EXISTS last_heartbeat_at timestamptz
        CHECK (last_heartbeat_at IS NULL OR pg_catalog.isfinite(last_heartbeat_at)),
    ADD COLUMN IF NOT EXISTS upstream_paused boolean NOT NULL DEFAULT false,
    ADD COLUMN IF NOT EXISTS pricing_region text NOT NULL DEFAULT 'cn-beijing'
        CHECK (pricing_region IN ('cn-beijing', 'ap-southeast-1')),
    ADD COLUMN IF NOT EXISTS gateway_state_json jsonb NOT NULL DEFAULT '{}'::jsonb
        CHECK (pg_catalog.jsonb_typeof(gateway_state_json) = 'object');

CREATE INDEX IF NOT EXISTS idx_cj_voice_sessions_active_heartbeat
    ON public.cj_voice_sessions (last_heartbeat_at ASC NULLS FIRST, started_at ASC)
    WHERE status = 'active';

CREATE OR REPLACE FUNCTION public.cj_voice_sessions_guard_update() RETURNS trigger
    LANGUAGE plpgsql SECURITY INVOKER SET search_path = '' AS $$
BEGIN
    IF OLD.status IN ('settled', 'aborted') THEN
        RAISE EXCEPTION USING
            ERRCODE = '42501',
            MESSAGE = 'settled or aborted voice session audit row is immutable';
    END IF;
    IF NEW.session_id IS DISTINCT FROM OLD.session_id
       OR NEW.account_id IS DISTINCT FROM OLD.account_id
       OR NEW.started_at IS DISTINCT FROM OLD.started_at
       OR NEW.max_session_seconds IS DISTINCT FROM OLD.max_session_seconds
       OR NEW.is_trial_only IS DISTINCT FROM OLD.is_trial_only
       OR NEW.pricing_region IS DISTINCT FROM OLD.pricing_region THEN
        RAISE EXCEPTION USING
            ERRCODE = '42501',
            MESSAGE = 'immutable voice session identity columns cannot be changed';
    END IF;
    IF OLD.media_ready_at IS NOT NULL AND NEW.media_ready_at IS DISTINCT FROM OLD.media_ready_at THEN
        RAISE EXCEPTION USING
            ERRCODE = '42501',
            MESSAGE = 'voice session media_ready_at is one-way immutable once set';
    END IF;
    IF NEW.lease_epoch < OLD.lease_epoch THEN
        RAISE EXCEPTION USING
            ERRCODE = '23514',
            MESSAGE = 'voice session lease_epoch must be monotonic non-decreasing';
    END IF;
    IF NEW.active_seconds < OLD.active_seconds
       OR NEW.standby_seconds < OLD.standby_seconds
       OR NEW.billed_seconds < OLD.billed_seconds
       OR NEW.micro_usd_cost < OLD.micro_usd_cost THEN
        RAISE EXCEPTION USING
            ERRCODE = '23514',
            MESSAGE = 'voice session billing counters must be monotonic non-decreasing';
    END IF;
    RETURN NEW;
END $$;
REVOKE EXECUTE ON FUNCTION public.cj_voice_sessions_guard_update() FROM PUBLIC;

GRANT INSERT (
    lease_epoch, session_cap_micro_usd, media_ready_at, last_heartbeat_at,
    upstream_paused, pricing_region, gateway_state_json
) ON public.cj_voice_sessions TO cj_m1_runtime;
GRANT UPDATE (
    lease_epoch, session_cap_micro_usd, media_ready_at, last_heartbeat_at,
    upstream_paused, gateway_state_json
) ON public.cj_voice_sessions TO cj_m1_runtime;

-- ---------------------------------------------------------------------------
-- 4. RT-33: public.cj_voice_daily_usage (Multi-Process Shared Daily Voice Seconds)
-- ---------------------------------------------------------------------------
CREATE TABLE public.cj_voice_daily_usage (
    day_key date NOT NULL,
    account_id text NOT NULL CHECK (char_length(btrim(account_id)) BETWEEN 1 AND 256),
    scope_hash text NOT NULL CHECK (scope_hash ~ '^[A-Za-z0-9_.:-]{8,128}$'),
    used_seconds integer NOT NULL DEFAULT 0 CHECK (used_seconds BETWEEN 0 AND 86400),
    updated_at timestamptz NOT NULL DEFAULT pg_catalog.clock_timestamp()
        CHECK (pg_catalog.isfinite(updated_at)),
    PRIMARY KEY (day_key, account_id)
);

CREATE INDEX idx_cj_voice_daily_usage_account_day
    ON public.cj_voice_daily_usage (account_id, day_key DESC);

CREATE FUNCTION public.cj_voice_daily_usage_guard_update() RETURNS trigger
    LANGUAGE plpgsql SECURITY INVOKER SET search_path = '' AS $$
BEGIN
    IF NEW.day_key IS DISTINCT FROM OLD.day_key
       OR NEW.account_id IS DISTINCT FROM OLD.account_id
       OR NEW.scope_hash IS DISTINCT FROM OLD.scope_hash THEN
        RAISE EXCEPTION USING
            ERRCODE = '42501',
            MESSAGE = 'immutable voice daily usage key columns cannot be changed';
    END IF;
    IF NEW.used_seconds < OLD.used_seconds THEN
        RAISE EXCEPTION USING
            ERRCODE = '23514',
            MESSAGE = 'voice daily usage used_seconds must be monotonic non-decreasing';
    END IF;
    RETURN NEW;
END $$;
REVOKE EXECUTE ON FUNCTION public.cj_voice_daily_usage_guard_update() FROM PUBLIC;

CREATE TRIGGER voice_daily_usage_guard_update
    BEFORE UPDATE ON public.cj_voice_daily_usage
    FOR EACH ROW EXECUTE FUNCTION public.cj_voice_daily_usage_guard_update();

CREATE TRIGGER voice_daily_usage_no_truncate
    BEFORE TRUNCATE ON public.cj_voice_daily_usage
    FOR EACH STATEMENT EXECUTE FUNCTION public.cj_b115_reject_truncate();

ALTER TABLE public.cj_voice_daily_usage ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.cj_voice_daily_usage FORCE ROW LEVEL SECURITY;
REVOKE ALL ON public.cj_voice_daily_usage FROM PUBLIC;

CREATE POLICY voice_daily_usage_runtime_select ON public.cj_voice_daily_usage
    FOR SELECT TO cj_m1_runtime
    USING (account_id = nullif(pg_catalog.current_setting('cj.message_scope', true), ''));
CREATE POLICY voice_daily_usage_runtime_insert ON public.cj_voice_daily_usage
    FOR INSERT TO cj_m1_runtime
    WITH CHECK (account_id = nullif(pg_catalog.current_setting('cj.message_scope', true), ''));
CREATE POLICY voice_daily_usage_runtime_update ON public.cj_voice_daily_usage
    FOR UPDATE TO cj_m1_runtime
    USING (account_id = nullif(pg_catalog.current_setting('cj.message_scope', true), ''))
    WITH CHECK (account_id = nullif(pg_catalog.current_setting('cj.message_scope', true), ''));
CREATE POLICY account_retired ON public.cj_voice_daily_usage AS RESTRICTIVE TO cj_m1_runtime
    USING (public.cj_account_scope_current(account_id))
    WITH CHECK (public.cj_account_scope_current(account_id));

GRANT SELECT ON public.cj_voice_daily_usage TO cj_m1_runtime;
GRANT INSERT (day_key, account_id, scope_hash, used_seconds, updated_at)
    ON public.cj_voice_daily_usage TO cj_m1_runtime;
GRANT UPDATE (used_seconds, updated_at)
    ON public.cj_voice_daily_usage TO cj_m1_runtime;

CREATE POLICY voice_daily_usage_cleanup_select ON public.cj_voice_daily_usage
    FOR SELECT TO cj_local_cleanup
    USING (
        account_id = nullif(pg_catalog.current_setting('cj.cleanup_scope', true), '')
        AND pg_catalog.current_setting('cj.cleanup_purpose', true) = 'account'
        AND EXISTS (
            SELECT 1 FROM public.cj_cleanup_operation o
            WHERE o.subject_digest = nullif(pg_catalog.current_setting('cj.cleanup_subject', true), '')
              AND o.operation_id = nullif(pg_catalog.current_setting('cj.cleanup_operation', true), '')
              AND o.purpose = 'account'
              AND NOT o.blocked
        )
    );
CREATE POLICY voice_daily_usage_cleanup_delete ON public.cj_voice_daily_usage
    FOR DELETE TO cj_local_cleanup
    USING (
        account_id = nullif(pg_catalog.current_setting('cj.cleanup_scope', true), '')
        AND pg_catalog.current_setting('cj.cleanup_purpose', true) = 'account'
        AND EXISTS (
            SELECT 1 FROM public.cj_cleanup_operation o
            WHERE o.subject_digest = nullif(pg_catalog.current_setting('cj.cleanup_subject', true), '')
              AND o.operation_id = nullif(pg_catalog.current_setting('cj.cleanup_operation', true), '')
              AND o.purpose = 'account'
              AND NOT o.blocked
        )
    );
GRANT SELECT, DELETE ON public.cj_voice_daily_usage TO cj_local_cleanup;

-- ---------------------------------------------------------------------------
-- 5. RT-35: public.cj_apple_transaction_states
--    Authoritative per-(environment, bundle_id, apple_transaction_id) state machine
--    with strictly monotonic terminal 'revoked' tombstones (immune to out-of-order replay).
-- ---------------------------------------------------------------------------
CREATE TABLE public.cj_apple_transaction_states (
    environment text NOT NULL CHECK (environment IN ('Production', 'Sandbox')),
    bundle_id text NOT NULL CHECK (char_length(btrim(bundle_id)) BETWEEN 1 AND 256),
    apple_transaction_id text NOT NULL CHECK (apple_transaction_id ~ '^[A-Za-z0-9_.:-]{1,128}$'),
    account_id text CHECK (account_id IS NULL OR char_length(btrim(account_id)) BETWEEN 1 AND 256),
    product_id text CHECK (product_id IS NULL OR char_length(btrim(product_id)) BETWEEN 1 AND 256),
    entitlement_kind text NOT NULL DEFAULT 'unknown' CHECK (
        entitlement_kind IN ('voice_topup', 'trip_pass', 'unknown')
    ),
    state text NOT NULL CHECK (state IN ('granted', 'revoked')),
    revoked_at timestamptz CHECK (revoked_at IS NULL OR pg_catalog.isfinite(revoked_at)),
    revocation_reason text CHECK (
        revocation_reason IS NULL OR char_length(btrim(revocation_reason)) BETWEEN 1 AND 64
    ),
    erased_at timestamptz CHECK (erased_at IS NULL OR pg_catalog.isfinite(erased_at)),
    created_at timestamptz NOT NULL DEFAULT pg_catalog.clock_timestamp()
        CHECK (pg_catalog.isfinite(created_at)),
    updated_at timestamptz NOT NULL DEFAULT pg_catalog.clock_timestamp()
        CHECK (pg_catalog.isfinite(updated_at)),
    PRIMARY KEY (environment, bundle_id, apple_transaction_id),
    CONSTRAINT apple_tx_states_revoked_ts CHECK (
        (state = 'granted' AND revoked_at IS NULL AND revocation_reason IS NULL)
        OR (state = 'revoked' AND revoked_at IS NOT NULL)
    ),
    CONSTRAINT apple_tx_states_erased_delinked CHECK (
        erased_at IS NULL OR account_id IS NULL
    )
);

CREATE INDEX idx_cj_apple_tx_states_account
    ON public.cj_apple_transaction_states (account_id, updated_at DESC)
    WHERE account_id IS NOT NULL AND erased_at IS NULL;
CREATE INDEX idx_cj_apple_tx_states_tx_id
    ON public.cj_apple_transaction_states (apple_transaction_id);

CREATE FUNCTION public.cj_apple_transaction_states_guard_update() RETURNS trigger
    LANGUAGE plpgsql SECURITY INVOKER SET search_path = '' AS $$
BEGIN
    IF OLD.erased_at IS NOT NULL THEN
        RAISE EXCEPTION USING
            ERRCODE = '42501',
            MESSAGE = 'erased apple transaction state cannot be modified or re-linked';
    END IF;
    IF NEW.environment IS DISTINCT FROM OLD.environment
       OR NEW.bundle_id IS DISTINCT FROM OLD.bundle_id
       OR NEW.apple_transaction_id IS DISTINCT FROM OLD.apple_transaction_id
       OR NEW.created_at IS DISTINCT FROM OLD.created_at THEN
        RAISE EXCEPTION USING
            ERRCODE = '42501',
            MESSAGE = 'immutable apple transaction state key columns cannot be changed';
    END IF;
    IF OLD.state = 'revoked' AND NEW.state <> 'revoked' THEN
        RAISE EXCEPTION USING
            ERRCODE = '42501',
            MESSAGE = 'revoked apple transaction tombstone is strictly irreversible';
    END IF;
    IF OLD.state = 'revoked' AND NEW.erased_at IS NULL AND NEW.revoked_at IS DISTINCT FROM OLD.revoked_at THEN
        RAISE EXCEPTION USING
            ERRCODE = '42501',
            MESSAGE = 'revoked apple transaction timestamp is immutable';
    END IF;
    IF OLD.account_id IS NOT NULL
       AND NEW.account_id IS DISTINCT FROM OLD.account_id
       AND NOT (NEW.erased_at IS NOT NULL AND NEW.account_id IS NULL AND CURRENT_USER = 'cj_local_cleanup') THEN
        RAISE EXCEPTION USING
            ERRCODE = '42501',
            MESSAGE = 'apple transaction state account ownership cannot be reassigned';
    END IF;
    RETURN NEW;
END $$;
REVOKE EXECUTE ON FUNCTION public.cj_apple_transaction_states_guard_update() FROM PUBLIC;

CREATE TRIGGER apple_transaction_states_guard_update
    BEFORE UPDATE ON public.cj_apple_transaction_states
    FOR EACH ROW EXECUTE FUNCTION public.cj_apple_transaction_states_guard_update();

CREATE TRIGGER apple_transaction_states_no_truncate
    BEFORE TRUNCATE ON public.cj_apple_transaction_states
    FOR EACH STATEMENT EXECUTE FUNCTION public.cj_b115_reject_truncate();

ALTER TABLE public.cj_apple_transaction_states ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.cj_apple_transaction_states FORCE ROW LEVEL SECURITY;
REVOKE ALL ON public.cj_apple_transaction_states FROM PUBLIC;

CREATE POLICY apple_tx_states_runtime_select ON public.cj_apple_transaction_states
    FOR SELECT TO cj_m1_runtime
    USING (
        erased_at IS NULL
        AND (
            (account_id IS NOT NULL AND account_id = nullif(pg_catalog.current_setting('cj.message_scope', true), ''))
            OR (account_id IS NULL AND state = 'revoked')
        )
    );
CREATE POLICY apple_tx_states_runtime_insert ON public.cj_apple_transaction_states
    FOR INSERT TO cj_m1_runtime
    WITH CHECK (
        erased_at IS NULL
        AND (
            (account_id IS NOT NULL AND account_id = nullif(pg_catalog.current_setting('cj.message_scope', true), ''))
            OR (account_id IS NULL AND state = 'revoked')
        )
    );
CREATE POLICY apple_tx_states_runtime_update ON public.cj_apple_transaction_states
    FOR UPDATE TO cj_m1_runtime
    USING (
        erased_at IS NULL
        AND (
            (account_id IS NOT NULL AND account_id = nullif(pg_catalog.current_setting('cj.message_scope', true), ''))
            OR (account_id IS NULL AND state = 'revoked')
        )
    )
    WITH CHECK (
        erased_at IS NULL
        AND (
            (account_id IS NOT NULL AND account_id = nullif(pg_catalog.current_setting('cj.message_scope', true), ''))
            OR (account_id IS NULL AND state = 'revoked')
        )
    );
CREATE POLICY account_retired ON public.cj_apple_transaction_states AS RESTRICTIVE TO cj_m1_runtime
    USING (
        (account_id IS NULL AND state = 'revoked')
        OR (
            public.cj_account_scope_current(nullif(pg_catalog.current_setting('cj.message_scope', true), ''))
            AND public.cj_account_scope_current(account_id)
        )
    )
    WITH CHECK (
        (account_id IS NULL AND state = 'revoked')
        OR (
            public.cj_account_scope_current(nullif(pg_catalog.current_setting('cj.message_scope', true), ''))
            AND public.cj_account_scope_current(account_id)
        )
    );

GRANT SELECT ON public.cj_apple_transaction_states TO cj_m1_runtime;
GRANT INSERT (
    environment, bundle_id, apple_transaction_id, account_id, product_id,
    entitlement_kind, state, revoked_at, revocation_reason, created_at, updated_at
) ON public.cj_apple_transaction_states TO cj_m1_runtime;
GRANT UPDATE (
    product_id, entitlement_kind, state, revoked_at, revocation_reason, updated_at
) ON public.cj_apple_transaction_states TO cj_m1_runtime;

CREATE POLICY apple_tx_states_cleanup_select ON public.cj_apple_transaction_states
    FOR SELECT TO cj_local_cleanup
    USING (
        (
            account_id = nullif(pg_catalog.current_setting('cj.cleanup_scope', true), '')
            OR (account_id IS NULL AND erased_at IS NOT NULL)
        )
        AND pg_catalog.current_setting('cj.cleanup_purpose', true) = 'account'
        AND EXISTS (
            SELECT 1 FROM public.cj_cleanup_operation o
            WHERE o.subject_digest = nullif(pg_catalog.current_setting('cj.cleanup_subject', true), '')
              AND o.operation_id = nullif(pg_catalog.current_setting('cj.cleanup_operation', true), '')
              AND o.purpose = 'account'
              AND NOT o.blocked
        )
    );
CREATE POLICY apple_tx_states_cleanup_delink ON public.cj_apple_transaction_states
    FOR UPDATE TO cj_local_cleanup
    USING (
        account_id IS NOT NULL
        AND account_id = nullif(pg_catalog.current_setting('cj.cleanup_scope', true), '')
        AND pg_catalog.current_setting('cj.cleanup_purpose', true) = 'account'
        AND EXISTS (
            SELECT 1 FROM public.cj_cleanup_operation o
            WHERE o.subject_digest = nullif(pg_catalog.current_setting('cj.cleanup_subject', true), '')
              AND o.operation_id = nullif(pg_catalog.current_setting('cj.cleanup_operation', true), '')
              AND o.purpose = 'account'
              AND NOT o.blocked
        )
    )
    WITH CHECK (account_id IS NULL AND erased_at IS NOT NULL);
GRANT SELECT ON public.cj_apple_transaction_states TO cj_local_cleanup;
GRANT UPDATE (account_id, erased_at, updated_at)
    ON public.cj_apple_transaction_states TO cj_local_cleanup;
