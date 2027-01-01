-- local runtime only: revert 0089_wallet_storekit_pg17_hardening.sql safely.
-- Refuses rollback if any 0089-only data exists in cj_apple_transaction_states,
-- cj_voice_daily_usage, never-expiring iap_topup lots, or custom SKU entitlements.
DO $$ BEGIN
    IF pg_catalog.to_regclass('public.cj_apple_transaction_states') IS NOT NULL THEN
        LOCK TABLE public.cj_apple_transaction_states IN ACCESS EXCLUSIVE MODE;
    END IF;
    IF pg_catalog.to_regclass('public.cj_voice_daily_usage') IS NOT NULL THEN
        LOCK TABLE public.cj_voice_daily_usage IN ACCESS EXCLUSIVE MODE;
    END IF;
    IF pg_catalog.to_regclass('public.cj_voice_sessions') IS NOT NULL THEN
        LOCK TABLE public.cj_voice_sessions IN ACCESS EXCLUSIVE MODE;
    END IF;
    IF pg_catalog.to_regclass('public.cj_voice_lots') IS NOT NULL THEN
        LOCK TABLE public.cj_voice_lots IN ACCESS EXCLUSIVE MODE;
    END IF;
    IF pg_catalog.to_regclass('public.cj_voice_ledger') IS NOT NULL THEN
        LOCK TABLE public.cj_voice_ledger IN ACCESS EXCLUSIVE MODE;
    END IF;
    IF pg_catalog.to_regclass('public.cj_voice_wallets') IS NOT NULL THEN
        LOCK TABLE public.cj_voice_wallets IN ACCESS EXCLUSIVE MODE;
    END IF;
    IF pg_catalog.to_regclass('public.cj_commerce_entitlements') IS NOT NULL THEN
        LOCK TABLE public.cj_commerce_entitlements IN ACCESS EXCLUSIVE MODE;
    END IF;

    IF pg_catalog.current_setting('transaction_isolation') NOT IN ('read committed', 'read uncommitted') THEN
        RAISE EXCEPTION '0089 down requires complete visibility and a fresh snapshot';
    END IF;

    IF pg_catalog.to_regclass('public.cj_apple_transaction_states') IS NOT NULL THEN
        IF pg_catalog.row_security_active('public.cj_apple_transaction_states') THEN
            RAISE EXCEPTION '0089 down requires complete visibility and a fresh snapshot';
        END IF;
        IF EXISTS (SELECT 1 FROM public.cj_apple_transaction_states) THEN
            RAISE EXCEPTION '0089 down refused: cj_apple_transaction_states data exists';
        END IF;
    END IF;

    IF pg_catalog.to_regclass('public.cj_voice_daily_usage') IS NOT NULL THEN
        IF pg_catalog.row_security_active('public.cj_voice_daily_usage') THEN
            RAISE EXCEPTION '0089 down requires complete visibility and a fresh snapshot';
        END IF;
        IF EXISTS (SELECT 1 FROM public.cj_voice_daily_usage) THEN
            RAISE EXCEPTION '0089 down refused: cj_voice_daily_usage data exists';
        END IF;
    END IF;

    IF pg_catalog.to_regclass('public.cj_voice_lots') IS NOT NULL THEN
        IF EXISTS (SELECT 1 FROM public.cj_voice_lots WHERE expires_at IS NULL OR source_type = 'iap_topup') THEN
            RAISE EXCEPTION '0089 down refused: never-expiring or SKU-agnostic cj_voice_lots data exists';
        END IF;
    END IF;

    IF pg_catalog.to_regclass('public.cj_voice_ledger') IS NOT NULL THEN
        IF EXISTS (
            SELECT 1 FROM public.cj_voice_ledger
            WHERE source_type = 'iap_topup'
               OR (source_type IN ('iap_topup_30m', 'iap_topup_120m') AND expires_at IS NULL)
        ) THEN
            RAISE EXCEPTION '0089 down refused: never-expiring or SKU-agnostic cj_voice_ledger data exists';
        END IF;
    END IF;

    IF pg_catalog.to_regclass('public.cj_voice_wallets') IS NOT NULL THEN
        IF EXISTS (
            SELECT 1 FROM public.cj_voice_wallets
            WHERE topup_seconds_remaining > 0 AND topup_expires_at IS NULL
        ) THEN
            RAISE EXCEPTION '0089 down refused: never-expiring cj_voice_wallets topup balance exists';
        END IF;
    END IF;

    IF pg_catalog.to_regclass('public.cj_commerce_entitlements') IS NOT NULL THEN
        IF EXISTS (
            SELECT 1 FROM public.cj_commerce_entitlements
            WHERE NOT (
                (sku_id = 'pass_sprint_7d' AND apple_product_id = 'space.go2china.app.pass.sprint7d')
                OR (sku_id = 'pass_explorer_14d' AND apple_product_id = 'space.go2china.app.pass.explorer14d')
                OR (sku_id = 'pass_explorer_30d' AND apple_product_id = 'space.go2china.app.pass.explorer30d')
                OR (sku_id = 'pass_duo_14d' AND apple_product_id = 'space.go2china.app.pass.duo14d')
                OR (sku_id = 'pass_guardian_14d' AND apple_product_id = 'space.go2china.app.pass.guardian14d')
                OR (sku_id = 'pass_business_annual' AND apple_product_id = 'space.go2china.app.pass.business_annual')
            )
        ) THEN
            RAISE EXCEPTION '0089 down refused: SKU-agnostic cj_commerce_entitlements data exists';
        END IF;
    END IF;

    IF pg_catalog.to_regclass('public.cj_voice_sessions') IS NOT NULL THEN
        IF EXISTS (
            SELECT 1 FROM public.cj_voice_sessions
            WHERE end_reason IN (
                'zombie_heartbeat_timeout',
                'wall_clock_limit_reached',
                'audio_guide_resume',
                'sos_switch'
            )
        ) THEN
            RAISE EXCEPTION '0089 down refused: 0089-only cj_voice_sessions end_reason data exists';
        END IF;
    END IF;
END $$;

DROP TABLE IF EXISTS public.cj_apple_transaction_states;
DROP FUNCTION IF EXISTS public.cj_apple_transaction_states_guard_update();

DROP TABLE IF EXISTS public.cj_voice_daily_usage;
DROP FUNCTION IF EXISTS public.cj_voice_daily_usage_guard_update();

-- Restore 0088 cj_voice_sessions schema, index, constraints, and trigger
DROP INDEX IF EXISTS public.idx_cj_voice_sessions_active_heartbeat;
DROP INDEX IF EXISTS public.idx_cj_voice_sessions_single_active_account;
CREATE UNIQUE INDEX idx_cj_voice_sessions_single_active_trial
    ON public.cj_voice_sessions (account_id)
    WHERE status = 'active' AND is_trial_only = true;

ALTER TABLE public.cj_voice_sessions
    DROP COLUMN IF EXISTS gateway_state_json,
    DROP COLUMN IF EXISTS pricing_region,
    DROP COLUMN IF EXISTS upstream_paused,
    DROP COLUMN IF EXISTS last_heartbeat_at,
    DROP COLUMN IF EXISTS media_ready_at,
    DROP COLUMN IF EXISTS session_cap_micro_usd,
    DROP COLUMN IF EXISTS lease_epoch;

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
            'server_shutdown'
        )
    );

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
       OR NEW.is_trial_only IS DISTINCT FROM OLD.is_trial_only THEN
        RAISE EXCEPTION USING
            ERRCODE = '42501',
            MESSAGE = 'immutable voice session identity columns cannot be changed';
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

-- Restore 0088 cj_commerce_entitlements constraints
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
    );

ALTER TABLE public.cj_commerce_entitlements
    DROP CONSTRAINT IF EXISTS cj_commerce_entitlements_sku_id_check;
ALTER TABLE public.cj_commerce_entitlements
    ADD CONSTRAINT cj_commerce_entitlements_sku_id_check CHECK (
        sku_id IN (
            'pass_sprint_7d',
            'pass_explorer_14d',
            'pass_explorer_30d',
            'pass_duo_14d',
            'pass_guardian_14d',
            'pass_business_annual'
        )
    );

ALTER TABLE public.cj_commerce_entitlements
    DROP CONSTRAINT IF EXISTS cj_commerce_entitlements_apple_product_id_check;
ALTER TABLE public.cj_commerce_entitlements
    ADD CONSTRAINT cj_commerce_entitlements_apple_product_id_check CHECK (
        apple_product_id IN (
            'space.go2china.app.pass.sprint7d',
            'space.go2china.app.pass.explorer14d',
            'space.go2china.app.pass.explorer30d',
            'space.go2china.app.pass.duo14d',
            'space.go2china.app.pass.guardian14d',
            'space.go2china.app.pass.business_annual'
        )
    );

-- Restore 0088 cj_voice_lots constraints & index
DROP INDEX IF EXISTS public.idx_cj_voice_lots_fifo;
CREATE INDEX idx_cj_voice_lots_fifo
    ON public.cj_voice_lots (account_id, bucket, expires_at ASC, created_at ASC, lot_id ASC)
    WHERE remaining_seconds > 0 AND revoked_at IS NULL;

ALTER TABLE public.cj_voice_lots
    DROP CONSTRAINT IF EXISTS voice_lots_expiry_policy;
ALTER TABLE public.cj_voice_lots
    DROP CONSTRAINT IF EXISTS voice_lots_bucket_source_match;
ALTER TABLE public.cj_voice_lots
    ADD CONSTRAINT voice_lots_bucket_source_match CHECK (
        (bucket = 'trip_pass' AND source_type = 'trip_pass_grant')
        OR (bucket = 'iap_topup' AND source_type IN ('iap_topup_30m', 'iap_topup_120m'))
    );
ALTER TABLE public.cj_voice_lots
    DROP CONSTRAINT IF EXISTS cj_voice_lots_source_type_check;
ALTER TABLE public.cj_voice_lots
    ADD CONSTRAINT cj_voice_lots_source_type_check CHECK (
        source_type IN ('trip_pass_grant', 'iap_topup_30m', 'iap_topup_120m')
    );
ALTER TABLE public.cj_voice_lots
    DROP CONSTRAINT IF EXISTS cj_voice_lots_expires_at_check;
ALTER TABLE public.cj_voice_lots
    ALTER COLUMN expires_at SET NOT NULL;
ALTER TABLE public.cj_voice_lots
    ADD CONSTRAINT cj_voice_lots_expires_at_check CHECK (pg_catalog.isfinite(expires_at));

-- Restore 0088 cj_voice_ledger constraints, index, and trigger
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
    IF orig_source_type NOT IN ('trip_pass_grant', 'iap_topup_30m', 'iap_topup_120m')
       OR (-NEW.seconds_delta) > orig_seconds THEN
        RAISE EXCEPTION USING
            ERRCODE = '23514',
            MESSAGE = 'refund_reversal must reference a credit grant and cannot exceed original granted seconds';
    END IF;
    RETURN NEW;
END $$;
REVOKE EXECUTE ON FUNCTION public.cj_voice_ledger_check_reversal() FROM PUBLIC;

DROP INDEX IF EXISTS public.idx_cj_voice_ledger_apple_tx_grant_unique;
CREATE UNIQUE INDEX idx_cj_voice_ledger_apple_tx_grant_unique
    ON public.cj_voice_ledger (apple_transaction_id)
    WHERE apple_transaction_id IS NOT NULL
      AND source_type IN ('trip_pass_grant', 'iap_topup_30m', 'iap_topup_120m');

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
            source_type = 'iap_topup_30m'
            AND seconds_delta = 1800
            AND topup_seconds_delta = 1800
            AND free_seconds_delta = 0
            AND pass_seconds_delta = 0
            AND apple_transaction_id IS NOT NULL
            AND expires_at IS NOT NULL
        )
        OR (
            source_type = 'iap_topup_120m'
            AND seconds_delta = 7200
            AND topup_seconds_delta = 7200
            AND free_seconds_delta = 0
            AND pass_seconds_delta = 0
            AND apple_transaction_id IS NOT NULL
            AND expires_at IS NOT NULL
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
    );

ALTER TABLE public.cj_voice_ledger
    DROP CONSTRAINT IF EXISTS cj_voice_ledger_source_type_check;
ALTER TABLE public.cj_voice_ledger
    ADD CONSTRAINT cj_voice_ledger_source_type_check CHECK (
        source_type IN (
            'free_trial',
            'trip_pass_grant',
            'iap_topup_30m',
            'iap_topup_120m',
            'call_debit',
            'refund_reversal'
        )
    );

-- Restore 0088 cj_voice_wallets constraint & drop free_expires_at
ALTER TABLE public.cj_voice_wallets
    DROP COLUMN IF EXISTS free_expires_at;
ALTER TABLE public.cj_voice_wallets
    ADD CONSTRAINT voice_wallets_topup_expiry_required CHECK (
        topup_seconds_remaining = 0 OR topup_expires_at IS NOT NULL
    );
