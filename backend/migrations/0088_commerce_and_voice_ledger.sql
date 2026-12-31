-- local runtime only: Build 115 Track A (#2969), PostgreSQL 17 persistence for Trip Pass entitlements,
-- member physical-service coupons & promo ledger, dual-channel web checkouts, and Call Lio voice minutes
-- wallet / idempotent ledger / zero-PII session billing audit.
-- Root-fixes Red-Team Audit #1.3 (in-memory commerce state loss across restarts & multi-worker API).
-- Default off behind CJ_COMMERCE_* and CJ_VOICE_WALLET_ENABLED fail-closed switches.
-- No existing table, role, or policy is modified.
--
-- Tables:
--   1. public.cj_commerce_entitlements   (Trip Pass entitlements across Apple StoreKit 2 IAP & Web Checkout;
--                                         strict Apple 3.1.1 / 3.1.3(b) ledger isolation; Duo Pass companion seat;
--                                         UNIQUE (source_channel, external_transaction_ref); account erasure de-links
--                                         user_id & companion_user_id while preserving anonymous statutory rows)
--   2. public.cj_commerce_coupons        (Member physical-service coupons ($5 eSIM / $8 transfer); strict Apple
--                                         3.1.3(e) external-rail CHECK; UNIQUE (entitlement_id, product_type, seat_index))
--   3. public.cj_commerce_promo_ledger   (Strictly append-only physical-service promo discount & refund-reversal ledger;
--                                         isolated from apple_iap_digital and withdrawable cash commissions)
--   4. public.cj_commerce_web_checkouts  (Dual-channel Airwallex HK USD / Stripe HK / Stripe US web checkout sessions;
--                                         idempotent (user_id, client_request_id) and UNIQUE payment_intent_id)
--   5. public.cj_voice_wallets           (Per-account Call Lio voice minutes snapshot: free_trial <= 300s,
--                                         trip_pass_grant with pass_expires_at, iap_topup with topup_expires_at;
--                                         strict >= 0 CHECK constraints; physical DELETE reserved for cj_local_cleanup)
--   6. public.cj_voice_ledger            (Append-only idempotent voice minutes ledger: free_trial, trip_pass_grant,
--                                         iap_topup_30m, iap_topup_120m, call_debit, refund_reversal; UNIQUE
--                                         idempotency_key + partial unique Apple StoreKit 2 transaction_id grant &
--                                         refund-reversal indexes; account erasure de-links account_id only)
--   7. public.cj_voice_sessions          (Zero-audio, zero-PII voice call billing audit: active_seconds,
--                                         standby_seconds, billed_seconds, track, micro_usd_cost, closed end_reason;
--                                         physical DELETE reserved for cj_local_cleanup)
--
-- Security redlines:
--   - ENABLE + FORCE ROW LEVEL SECURITY on all 7 tables; REVOKE ALL FROM PUBLIC.
--   - ZERO SECURITY DEFINER functions; ZERO new roles; all trigger functions use SECURITY INVOKER SET search_path = ''.
--   - cj_m1_runtime holds ZERO DELETE and ZERO TRUNCATE privileges on any table.
--   - Every table permitting cj_local_cleanup UPDATE or DELETE also carries a matching FOR SELECT RLS policy.
--   - BEFORE TRUNCATE refusal trigger on all 7 tables.

-- ---------------------------------------------------------------------------
-- 1. public.cj_commerce_entitlements
-- ---------------------------------------------------------------------------
CREATE TABLE public.cj_commerce_entitlements (
    entitlement_id text PRIMARY KEY CHECK (entitlement_id ~ '^tp_[0-9a-f]{32}$'),
    user_id text CHECK (user_id IS NULL OR char_length(btrim(user_id)) BETWEEN 1 AND 256),
    sku_id text NOT NULL CHECK (
        sku_id IN (
            'pass_sprint_7d',
            'pass_explorer_14d',
            'pass_explorer_30d',
            'pass_duo_14d',
            'pass_guardian_14d',
            'pass_business_annual'
        )
    ),
    apple_product_id text NOT NULL CHECK (
        apple_product_id IN (
            'space.go2china.app.pass.sprint7d',
            'space.go2china.app.pass.explorer14d',
            'space.go2china.app.pass.explorer30d',
            'space.go2china.app.pass.duo14d',
            'space.go2china.app.pass.guardian14d',
            'space.go2china.app.pass.business_annual'
        )
    ),
    source_channel text NOT NULL CHECK (source_channel IN ('apple_iap', 'web_checkout')),
    ledger_domain text NOT NULL CHECK (ledger_domain IN ('apple_iap_digital', 'web_digital_pass')),
    legal_entity text NOT NULL CHECK (legal_entity IN ('CN_GZ', 'HK', 'US_NM')),
    external_transaction_ref text NOT NULL CHECK (external_transaction_ref ~ '^[A-Za-z0-9_.:-]{4,128}$'),
    gross_amount_minor bigint NOT NULL CHECK (gross_amount_minor > 0),
    currency text NOT NULL DEFAULT 'USD' CHECK (currency ~ '^[A-Z]{3}$'),
    activated_at timestamptz NOT NULL CHECK (pg_catalog.isfinite(activated_at)),
    expires_at timestamptz NOT NULL CHECK (pg_catalog.isfinite(expires_at) AND expires_at > activated_at),
    revoked_at timestamptz CHECK (revoked_at IS NULL OR pg_catalog.isfinite(revoked_at)),
    revocation_reason text CHECK (
        revocation_reason IS NULL OR char_length(btrim(revocation_reason)) BETWEEN 1 AND 64
    ),
    companion_user_id text CHECK (
        companion_user_id IS NULL OR char_length(btrim(companion_user_id)) BETWEEN 1 AND 256
    ),
    companion_erased_at timestamptz CHECK (
        companion_erased_at IS NULL OR pg_catalog.isfinite(companion_erased_at)
    ),
    erased_at timestamptz CHECK (erased_at IS NULL OR pg_catalog.isfinite(erased_at)),
    created_at timestamptz NOT NULL DEFAULT pg_catalog.clock_timestamp() CHECK (pg_catalog.isfinite(created_at)),
    updated_at timestamptz NOT NULL DEFAULT pg_catalog.clock_timestamp() CHECK (pg_catalog.isfinite(updated_at)),
    CONSTRAINT commerce_entitlements_channel_tx_unique UNIQUE (source_channel, external_transaction_ref),
    CONSTRAINT commerce_entitlements_sku_apple_pair CHECK (
        (sku_id = 'pass_sprint_7d' AND apple_product_id = 'space.go2china.app.pass.sprint7d')
        OR (sku_id = 'pass_explorer_14d' AND apple_product_id = 'space.go2china.app.pass.explorer14d')
        OR (sku_id = 'pass_explorer_30d' AND apple_product_id = 'space.go2china.app.pass.explorer30d')
        OR (sku_id = 'pass_duo_14d' AND apple_product_id = 'space.go2china.app.pass.duo14d')
        OR (sku_id = 'pass_guardian_14d' AND apple_product_id = 'space.go2china.app.pass.guardian14d')
        OR (sku_id = 'pass_business_annual' AND apple_product_id = 'space.go2china.app.pass.business_annual')
    ),
    CONSTRAINT commerce_entitlements_channel_domain_entity CHECK (
        (source_channel = 'apple_iap' AND ledger_domain = 'apple_iap_digital' AND legal_entity = 'CN_GZ')
        OR (
            source_channel = 'web_checkout'
            AND ledger_domain = 'web_digital_pass'
            AND legal_entity IN ('HK', 'US_NM')
        )
    ),
    CONSTRAINT commerce_entitlements_companion_duo_only CHECK (
        companion_user_id IS NULL
        OR (sku_id = 'pass_duo_14d' AND companion_user_id IS DISTINCT FROM user_id)
    ),
    CONSTRAINT commerce_entitlements_revoked_consistency CHECK (
        (revoked_at IS NULL AND revocation_reason IS NULL)
        OR (revoked_at IS NOT NULL AND revocation_reason IS NOT NULL)
    ),
    CONSTRAINT commerce_entitlements_erased_delinked CHECK (
        (erased_at IS NULL AND user_id IS NOT NULL)
        OR (erased_at IS NOT NULL AND user_id IS NULL AND companion_user_id IS NULL)
    )
);

CREATE INDEX idx_cj_commerce_entitlements_user_expires
    ON public.cj_commerce_entitlements (user_id, expires_at DESC)
    WHERE user_id IS NOT NULL AND erased_at IS NULL;
CREATE INDEX idx_cj_commerce_entitlements_companion_expires
    ON public.cj_commerce_entitlements (companion_user_id, expires_at DESC)
    WHERE companion_user_id IS NOT NULL AND erased_at IS NULL;

-- ---------------------------------------------------------------------------
-- 2. public.cj_commerce_coupons
-- ---------------------------------------------------------------------------
CREATE TABLE public.cj_commerce_coupons (
    coupon_id text PRIMARY KEY CHECK (coupon_id ~ '^cp_[0-9a-f]{32}$'),
    user_id text CHECK (user_id IS NULL OR char_length(btrim(user_id)) BETWEEN 1 AND 256),
    entitlement_id text NOT NULL REFERENCES public.cj_commerce_entitlements(entitlement_id) ON DELETE RESTRICT,
    sku_id text NOT NULL CHECK (
        sku_id IN (
            'pass_sprint_7d',
            'pass_explorer_14d',
            'pass_explorer_30d',
            'pass_duo_14d',
            'pass_guardian_14d',
            'pass_business_annual'
        )
    ),
    product_type text NOT NULL CHECK (product_type IN ('esim', 'transfer')),
    seat_index integer NOT NULL CHECK (seat_index BETWEEN 1 AND 2),
    discount_minor bigint NOT NULL CHECK (discount_minor > 0),
    currency text NOT NULL DEFAULT 'USD' CHECK (currency = 'USD'),
    min_order_minor bigint NOT NULL CHECK (min_order_minor > discount_minor),
    status text NOT NULL DEFAULT 'available' CHECK (
        status IN ('available', 'redeemed', 'expired', 'voided_pass_revoked')
    ),
    issued_at timestamptz NOT NULL CHECK (pg_catalog.isfinite(issued_at)),
    expires_at timestamptz NOT NULL CHECK (pg_catalog.isfinite(expires_at) AND expires_at > issued_at),
    redeemed_at timestamptz CHECK (redeemed_at IS NULL OR pg_catalog.isfinite(redeemed_at)),
    redeemed_order_id text CHECK (
        redeemed_order_id IS NULL OR char_length(btrim(redeemed_order_id)) BETWEEN 1 AND 128
    ),
    redeemed_payment_channel text CHECK (
        redeemed_payment_channel IS NULL
        OR redeemed_payment_channel IN (
            'stripe', 'stripe_hk', 'stripe_us',
            'airwallex', 'airwallex_hk',
            'apple_pay_external', 'supplier_sdk', 'web_checkout', 'cn_split_pay'
        )
    ),
    redeemed_gross_amount_minor bigint CHECK (
        redeemed_gross_amount_minor IS NULL OR redeemed_gross_amount_minor >= min_order_minor
    ),
    redeemed_legal_entity text CHECK (
        redeemed_legal_entity IS NULL OR redeemed_legal_entity IN ('HK', 'US_NM')
    ),
    voided_at timestamptz CHECK (voided_at IS NULL OR pg_catalog.isfinite(voided_at)),
    ledger_domain text NOT NULL DEFAULT 'physical_service_promo' CHECK (
        ledger_domain = 'physical_service_promo'
    ),
    erased_at timestamptz CHECK (erased_at IS NULL OR pg_catalog.isfinite(erased_at)),
    updated_at timestamptz NOT NULL DEFAULT pg_catalog.clock_timestamp() CHECK (pg_catalog.isfinite(updated_at)),
    CONSTRAINT commerce_coupons_issue_unique UNIQUE (entitlement_id, product_type, seat_index),
    CONSTRAINT commerce_coupons_seat2_duo_only CHECK (
        seat_index = 1 OR (sku_id = 'pass_duo_14d' AND product_type = 'esim')
    ),
    CONSTRAINT commerce_coupons_redeemed_fields CHECK (
        status <> 'redeemed'
        OR (
            redeemed_at IS NOT NULL
            AND redeemed_order_id IS NOT NULL
            AND redeemed_payment_channel IS NOT NULL
            AND redeemed_gross_amount_minor IS NOT NULL
            AND redeemed_legal_entity IS NOT NULL
        )
    ),
    CONSTRAINT commerce_coupons_voided_fields CHECK (
        status <> 'voided_pass_revoked' OR voided_at IS NOT NULL
    ),
    CONSTRAINT commerce_coupons_erased_delinked CHECK (
        (erased_at IS NULL AND user_id IS NOT NULL)
        OR (erased_at IS NOT NULL AND user_id IS NULL)
    )
);

CREATE INDEX idx_cj_commerce_coupons_user_issued
    ON public.cj_commerce_coupons (user_id, issued_at ASC)
    WHERE user_id IS NOT NULL AND erased_at IS NULL;
CREATE INDEX idx_cj_commerce_coupons_entitlement
    ON public.cj_commerce_coupons (entitlement_id);
CREATE INDEX idx_cj_commerce_coupons_redeemed_order
    ON public.cj_commerce_coupons (redeemed_order_id)
    WHERE redeemed_order_id IS NOT NULL;

-- ---------------------------------------------------------------------------
-- 3. public.cj_commerce_promo_ledger (append-only physical-service promo ledger)
-- ---------------------------------------------------------------------------
CREATE TABLE public.cj_commerce_promo_ledger (
    entry_id text PRIMARY KEY CHECK (entry_id ~ '^cl_[0-9a-f]{32}$'),
    coupon_id text NOT NULL REFERENCES public.cj_commerce_coupons(coupon_id) ON DELETE RESTRICT,
    entitlement_id text NOT NULL REFERENCES public.cj_commerce_entitlements(entitlement_id) ON DELETE RESTRICT,
    order_id text NOT NULL CHECK (char_length(btrim(order_id)) BETWEEN 1 AND 128),
    legal_entity text NOT NULL CHECK (legal_entity IN ('HK', 'US_NM')),
    product_type text NOT NULL CHECK (product_type IN ('esim', 'transfer')),
    payment_channel text NOT NULL CHECK (
        payment_channel IN (
            'stripe', 'stripe_hk', 'stripe_us',
            'airwallex', 'airwallex_hk',
            'apple_pay_external', 'supplier_sdk', 'web_checkout', 'cn_split_pay'
        )
    ),
    direction text NOT NULL CHECK (direction IN ('redeem_contra', 'refund_reversal')),
    discount_delta_minor bigint NOT NULL,
    currency text NOT NULL DEFAULT 'USD' CHECK (currency = 'USD'),
    ledger_domain text NOT NULL DEFAULT 'physical_service_promo' CHECK (
        ledger_domain = 'physical_service_promo'
    ),
    accounting_bucket text NOT NULL DEFAULT 'non_withdrawable_promo_discount' CHECK (
        accounting_bucket = 'non_withdrawable_promo_discount'
    ),
    adjustment_ref text REFERENCES public.cj_commerce_promo_ledger(entry_id) ON DELETE RESTRICT,
    created_at timestamptz NOT NULL DEFAULT pg_catalog.clock_timestamp() CHECK (pg_catalog.isfinite(created_at)),
    CONSTRAINT commerce_promo_ledger_direction_sign CHECK (
        (direction = 'redeem_contra' AND discount_delta_minor > 0 AND adjustment_ref IS NULL)
        OR (direction = 'refund_reversal' AND discount_delta_minor < 0 AND adjustment_ref IS NOT NULL)
    ),
    CONSTRAINT commerce_promo_ledger_no_self_ref CHECK (
        adjustment_ref IS NULL OR adjustment_ref <> entry_id
    )
);

CREATE UNIQUE INDEX idx_cj_commerce_promo_one_redeem_per_coupon
    ON public.cj_commerce_promo_ledger (coupon_id)
    WHERE direction = 'redeem_contra';
CREATE UNIQUE INDEX idx_cj_commerce_promo_one_reversal_per_entry
    ON public.cj_commerce_promo_ledger (adjustment_ref)
    WHERE direction = 'refund_reversal';
CREATE INDEX idx_cj_commerce_promo_coupon
    ON public.cj_commerce_promo_ledger (coupon_id, created_at ASC);
CREATE INDEX idx_cj_commerce_promo_entitlement
    ON public.cj_commerce_promo_ledger (entitlement_id);
CREATE INDEX idx_cj_commerce_promo_order
    ON public.cj_commerce_promo_ledger (order_id, created_at ASC);

-- ---------------------------------------------------------------------------
-- 4. public.cj_commerce_web_checkouts
-- ---------------------------------------------------------------------------
CREATE TABLE public.cj_commerce_web_checkouts (
    session_id text PRIMARY KEY CHECK (session_id ~ '^wc_[0-9a-f]{32}$'),
    client_request_id text NOT NULL CHECK (client_request_id ~ '^[A-Za-z0-9_.:-]{1,128}$'),
    user_id text CHECK (user_id IS NULL OR char_length(btrim(user_id)) BETWEEN 1 AND 256),
    sku_id text NOT NULL CHECK (
        sku_id IN (
            'china_ready_starter_pack',
            'pass_sprint_7d',
            'pass_explorer_14d',
            'pass_explorer_30d',
            'pass_duo_14d',
            'pass_guardian_14d',
            'pass_business_annual'
        )
    ),
    payment_rail text NOT NULL CHECK (payment_rail IN ('airwallex_hk', 'stripe_hk', 'stripe_us')),
    legal_entity text NOT NULL CHECK (legal_entity IN ('HK', 'US_NM')),
    payment_intent_id text NOT NULL UNIQUE CHECK (char_length(btrim(payment_intent_id)) BETWEEN 4 AND 128),
    client_secret text NOT NULL CHECK (char_length(btrim(client_secret)) BETWEEN 1 AND 256),
    gross_amount_minor bigint NOT NULL CHECK (gross_amount_minor > 0),
    discount_minor bigint NOT NULL DEFAULT 0 CHECK (
        discount_minor >= 0 AND discount_minor <= gross_amount_minor
    ),
    net_amount_minor bigint NOT NULL CHECK (
        net_amount_minor >= 0 AND gross_amount_minor - discount_minor = net_amount_minor
    ),
    currency text NOT NULL DEFAULT 'USD' CHECK (currency = 'USD'),
    native_usd_settlement boolean NOT NULL,
    line_items_json jsonb NOT NULL DEFAULT '[]'::jsonb CHECK (pg_catalog.jsonb_typeof(line_items_json) = 'array'),
    split_reasons text[] NOT NULL DEFAULT ARRAY[]::text[],
    status text NOT NULL CHECK (status IN ('created', 'payment_pending', 'confirmed', 'failed', 'refunded')),
    esim_compatibility_acknowledged boolean NOT NULL DEFAULT false,
    entitlement_id text REFERENCES public.cj_commerce_entitlements(entitlement_id) ON DELETE RESTRICT,
    esim_order_id text CHECK (
        esim_order_id IS NULL OR char_length(btrim(esim_order_id)) BETWEEN 1 AND 128
    ),
    esim_fulfillment_status text CHECK (
        esim_fulfillment_status IS NULL OR char_length(btrim(esim_fulfillment_status)) BETWEEN 1 AND 64
    ),
    coupon_ids text[] NOT NULL DEFAULT ARRAY[]::text[],
    applied_coupon_id text CHECK (
        applied_coupon_id IS NULL OR applied_coupon_id ~ '^cp_[0-9a-f]{32}$'
    ),
    erased_at timestamptz CHECK (erased_at IS NULL OR pg_catalog.isfinite(erased_at)),
    created_at timestamptz NOT NULL DEFAULT pg_catalog.clock_timestamp() CHECK (pg_catalog.isfinite(created_at)),
    confirmed_at timestamptz CHECK (confirmed_at IS NULL OR pg_catalog.isfinite(confirmed_at)),
    updated_at timestamptz NOT NULL DEFAULT pg_catalog.clock_timestamp() CHECK (pg_catalog.isfinite(updated_at)),
    CONSTRAINT commerce_web_checkouts_rail_entity CHECK (
        (payment_rail IN ('airwallex_hk', 'stripe_hk') AND legal_entity = 'HK')
        OR (payment_rail = 'stripe_us' AND legal_entity = 'US_NM')
    ),
    CONSTRAINT commerce_web_checkouts_starter_ack CHECK (
        sku_id <> 'china_ready_starter_pack' OR esim_compatibility_acknowledged = true
    ),
    CONSTRAINT commerce_web_checkouts_erased_delinked CHECK (
        (erased_at IS NULL AND user_id IS NOT NULL)
        OR (erased_at IS NOT NULL AND user_id IS NULL AND client_secret = '[ERASED]')
    )
);

CREATE UNIQUE INDEX idx_cj_commerce_web_checkouts_user_req
    ON public.cj_commerce_web_checkouts (user_id, client_request_id)
    WHERE user_id IS NOT NULL;
CREATE INDEX idx_cj_commerce_web_checkouts_user_created
    ON public.cj_commerce_web_checkouts (user_id, created_at DESC)
    WHERE user_id IS NOT NULL AND erased_at IS NULL;
CREATE INDEX idx_cj_commerce_web_checkouts_entitlement
    ON public.cj_commerce_web_checkouts (entitlement_id)
    WHERE entitlement_id IS NOT NULL;

-- ---------------------------------------------------------------------------
-- 5. public.cj_voice_wallets
-- ---------------------------------------------------------------------------
CREATE TABLE public.cj_voice_wallets (
    account_id text PRIMARY KEY CHECK (char_length(btrim(account_id)) BETWEEN 1 AND 256),
    free_seconds_remaining integer NOT NULL DEFAULT 0 CHECK (free_seconds_remaining BETWEEN 0 AND 300),
    free_trial_granted_at timestamptz CHECK (
        free_trial_granted_at IS NULL OR pg_catalog.isfinite(free_trial_granted_at)
    ),
    pass_seconds_remaining integer NOT NULL DEFAULT 0 CHECK (pass_seconds_remaining >= 0),
    pass_expires_at timestamptz CHECK (pass_expires_at IS NULL OR pg_catalog.isfinite(pass_expires_at)),
    topup_seconds_remaining integer NOT NULL DEFAULT 0 CHECK (topup_seconds_remaining >= 0),
    topup_expires_at timestamptz CHECK (topup_expires_at IS NULL OR pg_catalog.isfinite(topup_expires_at)),
    created_at timestamptz NOT NULL DEFAULT pg_catalog.clock_timestamp() CHECK (pg_catalog.isfinite(created_at)),
    updated_at timestamptz NOT NULL DEFAULT pg_catalog.clock_timestamp() CHECK (pg_catalog.isfinite(updated_at)),
    CONSTRAINT voice_wallets_free_requires_grant CHECK (
        free_seconds_remaining = 0 OR free_trial_granted_at IS NOT NULL
    ),
    CONSTRAINT voice_wallets_pass_expiry_required CHECK (
        pass_seconds_remaining = 0 OR pass_expires_at IS NOT NULL
    ),
    CONSTRAINT voice_wallets_topup_expiry_required CHECK (
        topup_seconds_remaining = 0 OR topup_expires_at IS NOT NULL
    )
);

CREATE INDEX idx_cj_voice_wallets_updated_at
    ON public.cj_voice_wallets (updated_at DESC);

-- ---------------------------------------------------------------------------
-- 6. public.cj_voice_ledger (append-only idempotent voice minutes ledger)
-- ---------------------------------------------------------------------------
CREATE TABLE public.cj_voice_ledger (
    ledger_id text PRIMARY KEY CHECK (ledger_id ~ '^vl_[0-9a-f]{32}$'),
    account_id text CHECK (account_id IS NULL OR char_length(btrim(account_id)) BETWEEN 1 AND 256),
    source_type text NOT NULL CHECK (
        source_type IN (
            'free_trial',
            'trip_pass_grant',
            'iap_topup_30m',
            'iap_topup_120m',
            'call_debit',
            'refund_reversal'
        )
    ),
    idempotency_key text NOT NULL UNIQUE CHECK (idempotency_key ~ '^[A-Za-z0-9_.:-]{4,192}$'),
    apple_transaction_id text CHECK (
        apple_transaction_id IS NULL OR apple_transaction_id ~ '^[A-Za-z0-9_.:-]{1,128}$'
    ),
    call_session_id text CHECK (
        call_session_id IS NULL OR call_session_id ~ '^[A-Za-z0-9_.:-]{4,128}$'
    ),
    entitlement_id text CHECK (
        entitlement_id IS NULL OR entitlement_id ~ '^tp_[0-9a-f]{32}$'
    ),
    reversal_of_ledger_id text REFERENCES public.cj_voice_ledger(ledger_id) ON DELETE RESTRICT,
    seconds_delta integer NOT NULL,
    free_seconds_delta integer NOT NULL DEFAULT 0,
    pass_seconds_delta integer NOT NULL DEFAULT 0,
    topup_seconds_delta integer NOT NULL DEFAULT 0,
    balance_after_seconds integer NOT NULL CHECK (balance_after_seconds >= 0),
    expires_at timestamptz CHECK (expires_at IS NULL OR pg_catalog.isfinite(expires_at)),
    erased_at timestamptz CHECK (erased_at IS NULL OR pg_catalog.isfinite(erased_at)),
    created_at timestamptz NOT NULL DEFAULT pg_catalog.clock_timestamp() CHECK (pg_catalog.isfinite(created_at)),
    CONSTRAINT voice_ledger_bucket_sum CHECK (
        free_seconds_delta + pass_seconds_delta + topup_seconds_delta = seconds_delta
    ),
    CONSTRAINT voice_ledger_source_sign CHECK (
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
    ),
    CONSTRAINT voice_ledger_no_self_reversal CHECK (
        reversal_of_ledger_id IS NULL OR reversal_of_ledger_id <> ledger_id
    ),
    CONSTRAINT voice_ledger_erased_delinked CHECK (
        (erased_at IS NULL AND account_id IS NOT NULL)
        OR (erased_at IS NOT NULL AND account_id IS NULL)
    )
);

CREATE UNIQUE INDEX idx_cj_voice_ledger_free_trial_once
    ON public.cj_voice_ledger (account_id)
    WHERE account_id IS NOT NULL AND source_type = 'free_trial';
CREATE UNIQUE INDEX idx_cj_voice_ledger_apple_tx_grant_unique
    ON public.cj_voice_ledger (apple_transaction_id)
    WHERE apple_transaction_id IS NOT NULL
      AND source_type IN ('trip_pass_grant', 'iap_topup_30m', 'iap_topup_120m');
CREATE UNIQUE INDEX idx_cj_voice_ledger_apple_tx_refund_unique
    ON public.cj_voice_ledger (apple_transaction_id)
    WHERE apple_transaction_id IS NOT NULL
      AND source_type = 'refund_reversal';
CREATE UNIQUE INDEX idx_cj_voice_ledger_reversal_once
    ON public.cj_voice_ledger (reversal_of_ledger_id)
    WHERE reversal_of_ledger_id IS NOT NULL;
CREATE INDEX idx_cj_voice_ledger_account_created
    ON public.cj_voice_ledger (account_id, created_at DESC)
    WHERE account_id IS NOT NULL AND erased_at IS NULL;
CREATE INDEX idx_cj_voice_ledger_call_session
    ON public.cj_voice_ledger (call_session_id)
    WHERE call_session_id IS NOT NULL;
CREATE INDEX idx_cj_voice_ledger_entitlement
    ON public.cj_voice_ledger (entitlement_id)
    WHERE entitlement_id IS NOT NULL;

-- ---------------------------------------------------------------------------
-- 6b. public.cj_voice_lots (independent per-grant expiration & FIFO debit lots)
-- ---------------------------------------------------------------------------
CREATE TABLE public.cj_voice_lots (
    lot_id text PRIMARY KEY CHECK (lot_id ~ '^vt_[0-9a-f]{32}$'),
    account_id text NOT NULL CHECK (char_length(btrim(account_id)) BETWEEN 1 AND 256),
    bucket text NOT NULL CHECK (bucket IN ('trip_pass', 'iap_topup')),
    source_type text NOT NULL CHECK (
        source_type IN ('trip_pass_grant', 'iap_topup_30m', 'iap_topup_120m')
    ),
    source_ledger_id text NOT NULL UNIQUE REFERENCES public.cj_voice_ledger(ledger_id) ON DELETE RESTRICT,
    apple_transaction_id text CHECK (
        apple_transaction_id IS NULL OR apple_transaction_id ~ '^[A-Za-z0-9_.:-]{1,128}$'
    ),
    entitlement_id text CHECK (
        entitlement_id IS NULL OR entitlement_id ~ '^tp_[0-9a-f]{32}$'
    ),
    initial_seconds integer NOT NULL CHECK (initial_seconds > 0),
    remaining_seconds integer NOT NULL CHECK (
        remaining_seconds >= 0 AND remaining_seconds <= initial_seconds
    ),
    expires_at timestamptz NOT NULL CHECK (pg_catalog.isfinite(expires_at)),
    revoked_at timestamptz CHECK (revoked_at IS NULL OR pg_catalog.isfinite(revoked_at)),
    created_at timestamptz NOT NULL DEFAULT pg_catalog.clock_timestamp() CHECK (pg_catalog.isfinite(created_at)),
    updated_at timestamptz NOT NULL DEFAULT pg_catalog.clock_timestamp() CHECK (pg_catalog.isfinite(updated_at)),
    CONSTRAINT voice_lots_bucket_source_match CHECK (
        (bucket = 'trip_pass' AND source_type = 'trip_pass_grant')
        OR (bucket = 'iap_topup' AND source_type IN ('iap_topup_30m', 'iap_topup_120m'))
    ),
    CONSTRAINT voice_lots_revoked_zero CHECK (
        revoked_at IS NULL OR remaining_seconds = 0
    )
);

CREATE INDEX idx_cj_voice_lots_fifo
    ON public.cj_voice_lots (account_id, bucket, expires_at ASC, created_at ASC, lot_id ASC)
    WHERE remaining_seconds > 0 AND revoked_at IS NULL;
CREATE INDEX idx_cj_voice_lots_apple_tx
    ON public.cj_voice_lots (apple_transaction_id)
    WHERE apple_transaction_id IS NOT NULL;
CREATE INDEX idx_cj_voice_lots_entitlement
    ON public.cj_voice_lots (entitlement_id)
    WHERE entitlement_id IS NOT NULL;

-- ---------------------------------------------------------------------------
-- 7. public.cj_voice_sessions (zero-audio, zero-PII call billing audit)
-- ---------------------------------------------------------------------------
CREATE TABLE public.cj_voice_sessions (
    session_id text PRIMARY KEY CHECK (session_id ~ '^vs_[0-9a-f]{32}$'),
    account_id text NOT NULL CHECK (char_length(btrim(account_id)) BETWEEN 1 AND 256),
    active_seconds integer NOT NULL DEFAULT 0 CHECK (active_seconds BETWEEN 0 AND 86400),
    standby_seconds integer NOT NULL DEFAULT 0 CHECK (standby_seconds BETWEEN 0 AND 86400),
    billed_seconds integer NOT NULL DEFAULT 0 CHECK (billed_seconds BETWEEN 0 AND 86400),
    track text NOT NULL CHECK (track IN ('track1_qwen', 'track2_gemini', 'track3_on_device')),
    micro_usd_cost bigint NOT NULL DEFAULT 0 CHECK (micro_usd_cost >= 0),
    status text NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'settled', 'aborted')),
    max_session_seconds integer NOT NULL CHECK (max_session_seconds BETWEEN 1 AND 7200),
    is_trial_only boolean NOT NULL DEFAULT false,
    end_reason text CHECK (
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
    ),
    started_at timestamptz NOT NULL DEFAULT pg_catalog.clock_timestamp() CHECK (pg_catalog.isfinite(started_at)),
    ended_at timestamptz CHECK (
        ended_at IS NULL OR (pg_catalog.isfinite(ended_at) AND ended_at >= started_at)
    ),
    updated_at timestamptz NOT NULL DEFAULT pg_catalog.clock_timestamp() CHECK (pg_catalog.isfinite(updated_at)),
    CONSTRAINT voice_sessions_end_consistency CHECK (
        (status = 'active' AND ended_at IS NULL AND end_reason IS NULL)
        OR (status IN ('settled', 'aborted') AND ended_at IS NOT NULL AND end_reason IS NOT NULL)
    ),
    CONSTRAINT voice_sessions_billed_within_max CHECK (
        billed_seconds <= max_session_seconds
    ),
    CONSTRAINT voice_sessions_trial_cap CHECK (
        NOT is_trial_only OR max_session_seconds <= 120
    ),
    CONSTRAINT voice_sessions_track3_zero_cost CHECK (
        track <> 'track3_on_device' OR micro_usd_cost = 0
    )
);

CREATE INDEX idx_cj_voice_sessions_account_started
    ON public.cj_voice_sessions (account_id, started_at DESC);
CREATE INDEX idx_cj_voice_sessions_active
    ON public.cj_voice_sessions (account_id)
    WHERE status = 'active';
CREATE UNIQUE INDEX idx_cj_voice_sessions_single_active_trial
    ON public.cj_voice_sessions (account_id)
    WHERE status = 'active' AND is_trial_only = true;

-- ---------------------------------------------------------------------------
-- Integrity & Immutability Triggers (strictly SECURITY INVOKER SET search_path = '')
-- ---------------------------------------------------------------------------

CREATE FUNCTION public.cj_b115_reject_truncate() RETURNS trigger
    LANGUAGE plpgsql SECURITY INVOKER SET search_path = '' AS $$
BEGIN
    RAISE EXCEPTION USING
        ERRCODE = '42501',
        MESSAGE = 'commerce/voice ledger table truncate refused';
END $$;
REVOKE EXECUTE ON FUNCTION public.cj_b115_reject_truncate() FROM PUBLIC;

CREATE TRIGGER commerce_entitlements_no_truncate
    BEFORE TRUNCATE ON public.cj_commerce_entitlements
    FOR EACH STATEMENT EXECUTE FUNCTION public.cj_b115_reject_truncate();
CREATE TRIGGER commerce_coupons_no_truncate
    BEFORE TRUNCATE ON public.cj_commerce_coupons
    FOR EACH STATEMENT EXECUTE FUNCTION public.cj_b115_reject_truncate();
CREATE TRIGGER commerce_promo_ledger_no_truncate
    BEFORE TRUNCATE ON public.cj_commerce_promo_ledger
    FOR EACH STATEMENT EXECUTE FUNCTION public.cj_b115_reject_truncate();
CREATE TRIGGER commerce_web_checkouts_no_truncate
    BEFORE TRUNCATE ON public.cj_commerce_web_checkouts
    FOR EACH STATEMENT EXECUTE FUNCTION public.cj_b115_reject_truncate();
CREATE TRIGGER voice_wallets_no_truncate
    BEFORE TRUNCATE ON public.cj_voice_wallets
    FOR EACH STATEMENT EXECUTE FUNCTION public.cj_b115_reject_truncate();
CREATE TRIGGER voice_ledger_no_truncate
    BEFORE TRUNCATE ON public.cj_voice_ledger
    FOR EACH STATEMENT EXECUTE FUNCTION public.cj_b115_reject_truncate();
CREATE TRIGGER voice_lots_no_truncate
    BEFORE TRUNCATE ON public.cj_voice_lots
    FOR EACH STATEMENT EXECUTE FUNCTION public.cj_b115_reject_truncate();
CREATE TRIGGER voice_sessions_no_truncate
    BEFORE TRUNCATE ON public.cj_voice_sessions
    FOR EACH STATEMENT EXECUTE FUNCTION public.cj_b115_reject_truncate();

CREATE FUNCTION public.cj_commerce_entitlements_guard_update() RETURNS trigger
    LANGUAGE plpgsql SECURITY INVOKER SET search_path = '' AS $$
BEGIN
    IF OLD.erased_at IS NOT NULL THEN
        RAISE EXCEPTION USING
            ERRCODE = '42501',
            MESSAGE = 'erased commerce entitlement cannot be modified or re-linked';
    END IF;
    IF NEW.entitlement_id IS DISTINCT FROM OLD.entitlement_id
       OR NEW.sku_id IS DISTINCT FROM OLD.sku_id
       OR NEW.apple_product_id IS DISTINCT FROM OLD.apple_product_id
       OR NEW.source_channel IS DISTINCT FROM OLD.source_channel
       OR NEW.ledger_domain IS DISTINCT FROM OLD.ledger_domain
       OR NEW.legal_entity IS DISTINCT FROM OLD.legal_entity
       OR NEW.external_transaction_ref IS DISTINCT FROM OLD.external_transaction_ref
       OR NEW.gross_amount_minor IS DISTINCT FROM OLD.gross_amount_minor
       OR NEW.currency IS DISTINCT FROM OLD.currency
       OR NEW.activated_at IS DISTINCT FROM OLD.activated_at
       OR NEW.expires_at IS DISTINCT FROM OLD.expires_at
       OR NEW.created_at IS DISTINCT FROM OLD.created_at THEN
        RAISE EXCEPTION USING
            ERRCODE = '42501',
            MESSAGE = 'immutable commerce entitlement fields cannot be changed';
    END IF;
    IF NEW.erased_at IS NULL THEN
        IF OLD.revoked_at IS NOT NULL AND (
            NEW.revoked_at IS DISTINCT FROM OLD.revoked_at
            OR NEW.revocation_reason IS DISTINCT FROM OLD.revocation_reason
        ) THEN
            RAISE EXCEPTION USING
                ERRCODE = '42501',
                MESSAGE = 'revoked commerce entitlement cannot be un-revoked';
        END IF;
        IF OLD.companion_user_id IS NOT NULL
           AND NEW.companion_user_id IS DISTINCT FROM OLD.companion_user_id
           AND CURRENT_USER <> 'cj_local_cleanup' THEN
            RAISE EXCEPTION USING
                ERRCODE = '42501',
                MESSAGE = 'duo pass companion seat cannot be changed or cleared once bound';
        END IF;
        IF OLD.companion_erased_at IS NOT NULL AND NEW.companion_user_id IS NOT NULL THEN
            RAISE EXCEPTION USING
                ERRCODE = '42501',
                MESSAGE = 'duo pass companion seat already consumed prior to companion erasure';
        END IF;
    END IF;
    RETURN NEW;
END $$;
REVOKE EXECUTE ON FUNCTION public.cj_commerce_entitlements_guard_update() FROM PUBLIC;

CREATE TRIGGER commerce_entitlements_guard_update
    BEFORE UPDATE ON public.cj_commerce_entitlements
    FOR EACH ROW EXECUTE FUNCTION public.cj_commerce_entitlements_guard_update();

CREATE FUNCTION public.cj_commerce_coupons_guard_update() RETURNS trigger
    LANGUAGE plpgsql SECURITY INVOKER SET search_path = '' AS $$
BEGIN
    IF OLD.erased_at IS NOT NULL THEN
        RAISE EXCEPTION USING
            ERRCODE = '42501',
            MESSAGE = 'erased commerce coupon cannot be modified or re-linked';
    END IF;
    IF NEW.coupon_id IS DISTINCT FROM OLD.coupon_id
       OR NEW.entitlement_id IS DISTINCT FROM OLD.entitlement_id
       OR NEW.sku_id IS DISTINCT FROM OLD.sku_id
       OR NEW.product_type IS DISTINCT FROM OLD.product_type
       OR NEW.seat_index IS DISTINCT FROM OLD.seat_index
       OR NEW.discount_minor IS DISTINCT FROM OLD.discount_minor
       OR NEW.currency IS DISTINCT FROM OLD.currency
       OR NEW.min_order_minor IS DISTINCT FROM OLD.min_order_minor
       OR NEW.issued_at IS DISTINCT FROM OLD.issued_at
       OR NEW.expires_at IS DISTINCT FROM OLD.expires_at
       OR NEW.ledger_domain IS DISTINCT FROM OLD.ledger_domain THEN
        RAISE EXCEPTION USING
            ERRCODE = '42501',
            MESSAGE = 'immutable commerce coupon fields cannot be changed';
    END IF;
    IF NEW.erased_at IS NULL THEN
        IF OLD.status = 'redeemed' AND (
            NEW.status IS DISTINCT FROM OLD.status
            OR NEW.redeemed_at IS DISTINCT FROM OLD.redeemed_at
            OR NEW.redeemed_order_id IS DISTINCT FROM OLD.redeemed_order_id
            OR NEW.redeemed_payment_channel IS DISTINCT FROM OLD.redeemed_payment_channel
            OR NEW.redeemed_gross_amount_minor IS DISTINCT FROM OLD.redeemed_gross_amount_minor
            OR NEW.redeemed_legal_entity IS DISTINCT FROM OLD.redeemed_legal_entity
        ) THEN
            RAISE EXCEPTION USING
                ERRCODE = '42501',
                MESSAGE = 'redeemed coupon audit fields are immutable';
        END IF;
        IF OLD.status IN ('voided_pass_revoked', 'expired') AND NEW.status IS DISTINCT FROM OLD.status THEN
            RAISE EXCEPTION USING
                ERRCODE = '42501',
                MESSAGE = 'voided or expired coupon status cannot be reverted';
        END IF;
    END IF;
    RETURN NEW;
END $$;
REVOKE EXECUTE ON FUNCTION public.cj_commerce_coupons_guard_update() FROM PUBLIC;

CREATE TRIGGER commerce_coupons_guard_update
    BEFORE UPDATE ON public.cj_commerce_coupons
    FOR EACH ROW EXECUTE FUNCTION public.cj_commerce_coupons_guard_update();

CREATE FUNCTION public.cj_commerce_promo_ledger_append_only() RETURNS trigger
    LANGUAGE plpgsql SECURITY INVOKER SET search_path = '' AS $$
BEGIN
    RAISE EXCEPTION USING
        ERRCODE = '42501',
        MESSAGE = 'cj_commerce_promo_ledger is append-only; insert a refund_reversal entry instead';
END $$;
REVOKE EXECUTE ON FUNCTION public.cj_commerce_promo_ledger_append_only() FROM PUBLIC;

CREATE TRIGGER commerce_promo_ledger_append_only
    BEFORE UPDATE OR DELETE ON public.cj_commerce_promo_ledger
    FOR EACH ROW EXECUTE FUNCTION public.cj_commerce_promo_ledger_append_only();

CREATE FUNCTION public.cj_commerce_promo_ledger_check_reversal() RETURNS trigger
    LANGUAGE plpgsql SECURITY INVOKER SET search_path = '' AS $$
DECLARE
    orig_coupon_id text;
    orig_entitlement_id text;
    orig_order_id text;
    orig_currency text;
    orig_direction text;
    orig_delta bigint;
BEGIN
    IF NEW.adjustment_ref IS NULL THEN
        RETURN NEW;
    END IF;
    SELECT coupon_id, entitlement_id, order_id, currency, direction, discount_delta_minor
      INTO orig_coupon_id, orig_entitlement_id, orig_order_id, orig_currency, orig_direction, orig_delta
      FROM public.cj_commerce_promo_ledger
     WHERE entry_id = NEW.adjustment_ref;
    IF orig_coupon_id IS NULL THEN
        RAISE EXCEPTION USING
            ERRCODE = '23503',
            MESSAGE = 'adjustment_ref target promo ledger entry not found';
    END IF;
    IF orig_direction <> 'redeem_contra'
       OR orig_coupon_id <> NEW.coupon_id
       OR orig_entitlement_id <> NEW.entitlement_id
       OR orig_order_id <> NEW.order_id
       OR orig_currency <> NEW.currency
       OR NEW.discount_delta_minor <> -orig_delta THEN
        RAISE EXCEPTION USING
            ERRCODE = '23514',
            MESSAGE = 'promo ledger reversal must exactly negate its parent redeem_contra entry';
    END IF;
    RETURN NEW;
END $$;
REVOKE EXECUTE ON FUNCTION public.cj_commerce_promo_ledger_check_reversal() FROM PUBLIC;

CREATE TRIGGER commerce_promo_ledger_check_reversal
    BEFORE INSERT ON public.cj_commerce_promo_ledger
    FOR EACH ROW EXECUTE FUNCTION public.cj_commerce_promo_ledger_check_reversal();

CREATE FUNCTION public.cj_commerce_web_checkouts_guard_update() RETURNS trigger
    LANGUAGE plpgsql SECURITY INVOKER SET search_path = '' AS $$
BEGIN
    IF OLD.erased_at IS NOT NULL THEN
        RAISE EXCEPTION USING
            ERRCODE = '42501',
            MESSAGE = 'erased web checkout session cannot be modified or re-linked';
    END IF;
    IF NEW.session_id IS DISTINCT FROM OLD.session_id
       OR NEW.client_request_id IS DISTINCT FROM OLD.client_request_id
       OR NEW.sku_id IS DISTINCT FROM OLD.sku_id
       OR NEW.payment_rail IS DISTINCT FROM OLD.payment_rail
       OR NEW.legal_entity IS DISTINCT FROM OLD.legal_entity
       OR NEW.payment_intent_id IS DISTINCT FROM OLD.payment_intent_id
       OR NEW.gross_amount_minor IS DISTINCT FROM OLD.gross_amount_minor
       OR NEW.discount_minor IS DISTINCT FROM OLD.discount_minor
       OR NEW.net_amount_minor IS DISTINCT FROM OLD.net_amount_minor
       OR NEW.currency IS DISTINCT FROM OLD.currency
       OR NEW.native_usd_settlement IS DISTINCT FROM OLD.native_usd_settlement
       OR NEW.created_at IS DISTINCT FROM OLD.created_at THEN
        RAISE EXCEPTION USING
            ERRCODE = '42501',
            MESSAGE = 'immutable web checkout fields cannot be changed';
    END IF;
    IF NEW.erased_at IS NULL THEN
        IF OLD.status IN ('failed', 'refunded') AND NEW.status IS DISTINCT FROM OLD.status THEN
            RAISE EXCEPTION USING
                ERRCODE = '42501',
                MESSAGE = 'terminal web checkout status cannot be reverted';
        END IF;
        IF OLD.status = 'confirmed' AND NEW.status IN ('created', 'payment_pending') THEN
            RAISE EXCEPTION USING
                ERRCODE = '42501',
                MESSAGE = 'confirmed web checkout status cannot revert to created or payment_pending';
        END IF;
    END IF;
    RETURN NEW;
END $$;
REVOKE EXECUTE ON FUNCTION public.cj_commerce_web_checkouts_guard_update() FROM PUBLIC;

CREATE TRIGGER commerce_web_checkouts_guard_update
    BEFORE UPDATE ON public.cj_commerce_web_checkouts
    FOR EACH ROW EXECUTE FUNCTION public.cj_commerce_web_checkouts_guard_update();

CREATE FUNCTION public.cj_voice_wallets_guard_update() RETURNS trigger
    LANGUAGE plpgsql SECURITY INVOKER SET search_path = '' AS $$
BEGIN
    IF NEW.account_id IS DISTINCT FROM OLD.account_id
       OR NEW.created_at IS DISTINCT FROM OLD.created_at THEN
        RAISE EXCEPTION USING
            ERRCODE = '42501',
            MESSAGE = 'immutable voice wallet identity fields cannot be changed';
    END IF;
    IF OLD.free_trial_granted_at IS NOT NULL THEN
        IF NEW.free_trial_granted_at IS DISTINCT FROM OLD.free_trial_granted_at THEN
            RAISE EXCEPTION USING
                ERRCODE = '42501',
                MESSAGE = 'free_trial_granted_at is one-way and immutable once set';
        END IF;
        IF NEW.free_seconds_remaining > OLD.free_seconds_remaining THEN
            RAISE EXCEPTION USING
                ERRCODE = '42501',
                MESSAGE = 'free_seconds_remaining cannot be increased after free trial grant';
        END IF;
    END IF;
    RETURN NEW;
END $$;
REVOKE EXECUTE ON FUNCTION public.cj_voice_wallets_guard_update() FROM PUBLIC;

CREATE TRIGGER voice_wallets_guard_update
    BEFORE UPDATE ON public.cj_voice_wallets
    FOR EACH ROW EXECUTE FUNCTION public.cj_voice_wallets_guard_update();

CREATE FUNCTION public.cj_voice_ledger_append_only() RETURNS trigger
    LANGUAGE plpgsql SECURITY INVOKER SET search_path = '' AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION USING
            ERRCODE = '42501',
            MESSAGE = 'cj_voice_ledger is append-only; delete refused';
    END IF;
    IF OLD.erased_at IS NULL
       AND NEW.erased_at IS NOT NULL
       AND NEW.account_id IS NULL
       AND CURRENT_USER = 'cj_local_cleanup'
       AND NEW.ledger_id IS NOT DISTINCT FROM OLD.ledger_id
       AND NEW.source_type IS NOT DISTINCT FROM OLD.source_type
       AND NEW.idempotency_key IS NOT DISTINCT FROM OLD.idempotency_key
       AND NEW.apple_transaction_id IS NOT DISTINCT FROM OLD.apple_transaction_id
       AND NEW.call_session_id IS NOT DISTINCT FROM OLD.call_session_id
       AND NEW.entitlement_id IS NOT DISTINCT FROM OLD.entitlement_id
       AND NEW.reversal_of_ledger_id IS NOT DISTINCT FROM OLD.reversal_of_ledger_id
       AND NEW.seconds_delta IS NOT DISTINCT FROM OLD.seconds_delta
       AND NEW.free_seconds_delta IS NOT DISTINCT FROM OLD.free_seconds_delta
       AND NEW.pass_seconds_delta IS NOT DISTINCT FROM OLD.pass_seconds_delta
       AND NEW.topup_seconds_delta IS NOT DISTINCT FROM OLD.topup_seconds_delta
       AND NEW.balance_after_seconds IS NOT DISTINCT FROM OLD.balance_after_seconds
       AND NEW.expires_at IS NOT DISTINCT FROM OLD.expires_at
       AND NEW.created_at IS NOT DISTINCT FROM OLD.created_at THEN
        RETURN NEW;
    END IF;
    RAISE EXCEPTION USING
        ERRCODE = '42501',
        MESSAGE = 'cj_voice_ledger is append-only; insert a refund_reversal entry instead';
END $$;
REVOKE EXECUTE ON FUNCTION public.cj_voice_ledger_append_only() FROM PUBLIC;

CREATE TRIGGER voice_ledger_append_only
    BEFORE UPDATE OR DELETE ON public.cj_voice_ledger
    FOR EACH ROW EXECUTE FUNCTION public.cj_voice_ledger_append_only();

CREATE FUNCTION public.cj_voice_ledger_check_reversal() RETURNS trigger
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

CREATE TRIGGER voice_ledger_check_reversal
    BEFORE INSERT ON public.cj_voice_ledger
    FOR EACH ROW EXECUTE FUNCTION public.cj_voice_ledger_check_reversal();

CREATE FUNCTION public.cj_voice_lots_guard_update() RETURNS trigger
    LANGUAGE plpgsql SECURITY INVOKER SET search_path = '' AS $$
BEGIN
    IF NEW.lot_id IS DISTINCT FROM OLD.lot_id
       OR NEW.account_id IS DISTINCT FROM OLD.account_id
       OR NEW.bucket IS DISTINCT FROM OLD.bucket
       OR NEW.source_type IS DISTINCT FROM OLD.source_type
       OR NEW.source_ledger_id IS DISTINCT FROM OLD.source_ledger_id
       OR NEW.apple_transaction_id IS DISTINCT FROM OLD.apple_transaction_id
       OR NEW.entitlement_id IS DISTINCT FROM OLD.entitlement_id
       OR NEW.initial_seconds IS DISTINCT FROM OLD.initial_seconds
       OR NEW.expires_at IS DISTINCT FROM OLD.expires_at
       OR NEW.created_at IS DISTINCT FROM OLD.created_at THEN
        RAISE EXCEPTION USING
            ERRCODE = '42501',
            MESSAGE = 'immutable voice lot identity and expiration columns cannot be changed';
    END IF;
    IF NEW.remaining_seconds > OLD.remaining_seconds THEN
        RAISE EXCEPTION USING
            ERRCODE = '42501',
            MESSAGE = 'voice lot remaining_seconds must be monotonic non-increasing';
    END IF;
    IF OLD.revoked_at IS NOT NULL AND NEW.revoked_at IS DISTINCT FROM OLD.revoked_at THEN
        RAISE EXCEPTION USING
            ERRCODE = '42501',
            MESSAGE = 'revoked voice lot cannot be un-revoked';
    END IF;
    RETURN NEW;
END $$;
REVOKE EXECUTE ON FUNCTION public.cj_voice_lots_guard_update() FROM PUBLIC;

CREATE TRIGGER voice_lots_guard_update
    BEFORE UPDATE ON public.cj_voice_lots
    FOR EACH ROW EXECUTE FUNCTION public.cj_voice_lots_guard_update();

CREATE FUNCTION public.cj_voice_sessions_guard_update() RETURNS trigger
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

CREATE TRIGGER voice_sessions_guard_update
    BEFORE UPDATE ON public.cj_voice_sessions
    FOR EACH ROW EXECUTE FUNCTION public.cj_voice_sessions_guard_update();

-- ---------------------------------------------------------------------------
-- Row-Level Security & Least-Privilege Role Grants
-- ---------------------------------------------------------------------------
ALTER TABLE public.cj_commerce_entitlements ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.cj_commerce_entitlements FORCE ROW LEVEL SECURITY;
ALTER TABLE public.cj_commerce_coupons ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.cj_commerce_coupons FORCE ROW LEVEL SECURITY;
ALTER TABLE public.cj_commerce_promo_ledger ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.cj_commerce_promo_ledger FORCE ROW LEVEL SECURITY;
ALTER TABLE public.cj_commerce_web_checkouts ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.cj_commerce_web_checkouts FORCE ROW LEVEL SECURITY;
ALTER TABLE public.cj_voice_wallets ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.cj_voice_wallets FORCE ROW LEVEL SECURITY;
ALTER TABLE public.cj_voice_ledger ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.cj_voice_ledger FORCE ROW LEVEL SECURITY;
ALTER TABLE public.cj_voice_lots ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.cj_voice_lots FORCE ROW LEVEL SECURITY;
ALTER TABLE public.cj_voice_sessions ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.cj_voice_sessions FORCE ROW LEVEL SECURITY;

REVOKE ALL ON public.cj_commerce_entitlements,
              public.cj_commerce_coupons,
              public.cj_commerce_promo_ledger,
              public.cj_commerce_web_checkouts,
              public.cj_voice_wallets,
              public.cj_voice_ledger,
              public.cj_voice_lots,
              public.cj_voice_sessions
    FROM PUBLIC;

-- 1. cj_commerce_entitlements
-- Runtime: owner sees & updates own rows; Duo companion reads shared Pass row; zero DELETE/TRUNCATE.
CREATE POLICY commerce_entitlements_runtime_select ON public.cj_commerce_entitlements
    FOR SELECT TO cj_m1_runtime
    USING (
        erased_at IS NULL
        AND (
            (user_id IS NOT NULL AND user_id = nullif(pg_catalog.current_setting('cj.message_scope', true), ''))
            OR (
                companion_user_id IS NOT NULL
                AND companion_user_id = nullif(pg_catalog.current_setting('cj.message_scope', true), '')
            )
        )
    );
CREATE POLICY commerce_entitlements_runtime_insert ON public.cj_commerce_entitlements
    FOR INSERT TO cj_m1_runtime
    WITH CHECK (
        user_id IS NOT NULL
        AND user_id = nullif(pg_catalog.current_setting('cj.message_scope', true), '')
        AND erased_at IS NULL
    );
CREATE POLICY commerce_entitlements_runtime_update ON public.cj_commerce_entitlements
    FOR UPDATE TO cj_m1_runtime
    USING (
        user_id IS NOT NULL
        AND user_id = nullif(pg_catalog.current_setting('cj.message_scope', true), '')
        AND erased_at IS NULL
    )
    WITH CHECK (
        user_id IS NOT NULL
        AND user_id = nullif(pg_catalog.current_setting('cj.message_scope', true), '')
        AND erased_at IS NULL
    );
CREATE POLICY account_retired ON public.cj_commerce_entitlements AS RESTRICTIVE TO cj_m1_runtime
    USING (
        public.cj_account_scope_current(nullif(pg_catalog.current_setting('cj.message_scope', true), ''))
        AND user_id IS NOT NULL
        AND public.cj_account_scope_current(user_id)
    )
    WITH CHECK (
        public.cj_account_scope_current(nullif(pg_catalog.current_setting('cj.message_scope', true), ''))
        AND user_id IS NOT NULL
        AND public.cj_account_scope_current(user_id)
    );

GRANT SELECT ON public.cj_commerce_entitlements TO cj_m1_runtime;
GRANT INSERT (
    entitlement_id, user_id, sku_id, apple_product_id, source_channel, ledger_domain,
    legal_entity, external_transaction_ref, gross_amount_minor, currency, activated_at,
    expires_at, revoked_at, revocation_reason, companion_user_id, created_at, updated_at
) ON public.cj_commerce_entitlements TO cj_m1_runtime;
GRANT UPDATE (
    revoked_at, revocation_reason, companion_user_id, updated_at
) ON public.cj_commerce_entitlements TO cj_m1_runtime;

CREATE POLICY commerce_entitlements_cleanup_select ON public.cj_commerce_entitlements
    FOR SELECT TO cj_local_cleanup
    USING (
        (
            user_id = nullif(pg_catalog.current_setting('cj.cleanup_scope', true), '')
            OR companion_user_id = nullif(pg_catalog.current_setting('cj.cleanup_scope', true), '')
            OR (user_id IS NULL AND erased_at IS NOT NULL)
            OR (sku_id = 'pass_duo_14d' AND companion_user_id IS NULL AND companion_erased_at IS NOT NULL)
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
CREATE POLICY commerce_entitlements_cleanup_delink ON public.cj_commerce_entitlements
    FOR UPDATE TO cj_local_cleanup
    USING (
        (
            user_id = nullif(pg_catalog.current_setting('cj.cleanup_scope', true), '')
            OR companion_user_id = nullif(pg_catalog.current_setting('cj.cleanup_scope', true), '')
        )
        AND pg_catalog.current_setting('cj.cleanup_purpose', true) = 'account'
        AND EXISTS (
            SELECT 1 FROM public.cj_cleanup_operation o
            WHERE o.subject_digest = nullif(pg_catalog.current_setting('cj.cleanup_subject', true), '')
              AND o.operation_id = nullif(pg_catalog.current_setting('cj.cleanup_operation', true), '')
              AND o.purpose = 'account'
              AND NOT o.blocked
        )
    )
    WITH CHECK (
        (user_id IS NULL AND companion_user_id IS NULL AND erased_at IS NOT NULL)
        OR (
            user_id IS NOT NULL
            AND user_id <> nullif(pg_catalog.current_setting('cj.cleanup_scope', true), '')
            AND companion_user_id IS NULL
            AND companion_erased_at IS NOT NULL
            AND erased_at IS NULL
        )
    );
GRANT SELECT ON public.cj_commerce_entitlements TO cj_local_cleanup;
GRANT UPDATE (user_id, companion_user_id, companion_erased_at, erased_at, updated_at)
    ON public.cj_commerce_entitlements TO cj_local_cleanup;

-- 2. cj_commerce_coupons
CREATE POLICY commerce_coupons_runtime_select ON public.cj_commerce_coupons
    FOR SELECT TO cj_m1_runtime
    USING (
        user_id IS NOT NULL
        AND user_id = nullif(pg_catalog.current_setting('cj.message_scope', true), '')
        AND erased_at IS NULL
    );
CREATE POLICY commerce_coupons_runtime_insert ON public.cj_commerce_coupons
    FOR INSERT TO cj_m1_runtime
    WITH CHECK (
        user_id IS NOT NULL
        AND user_id = nullif(pg_catalog.current_setting('cj.message_scope', true), '')
        AND erased_at IS NULL
        AND EXISTS (
            SELECT 1 FROM public.cj_commerce_entitlements e
            WHERE e.entitlement_id = cj_commerce_coupons.entitlement_id
              AND e.user_id IS NOT NULL
              AND e.user_id = nullif(pg_catalog.current_setting('cj.message_scope', true), '')
              AND public.cj_account_scope_current(e.user_id)
        )
    );
CREATE POLICY commerce_coupons_runtime_update ON public.cj_commerce_coupons
    FOR UPDATE TO cj_m1_runtime
    USING (
        user_id IS NOT NULL
        AND user_id = nullif(pg_catalog.current_setting('cj.message_scope', true), '')
        AND erased_at IS NULL
    )
    WITH CHECK (
        user_id IS NOT NULL
        AND user_id = nullif(pg_catalog.current_setting('cj.message_scope', true), '')
        AND erased_at IS NULL
    );
CREATE POLICY account_retired ON public.cj_commerce_coupons AS RESTRICTIVE TO cj_m1_runtime
    USING (public.cj_account_scope_current(user_id))
    WITH CHECK (public.cj_account_scope_current(user_id));

GRANT SELECT ON public.cj_commerce_coupons TO cj_m1_runtime;
GRANT INSERT (
    coupon_id, user_id, entitlement_id, sku_id, product_type, seat_index, discount_minor,
    currency, min_order_minor, status, issued_at, expires_at, redeemed_at, redeemed_order_id,
    redeemed_payment_channel, redeemed_gross_amount_minor, redeemed_legal_entity, voided_at,
    ledger_domain, updated_at
) ON public.cj_commerce_coupons TO cj_m1_runtime;
GRANT UPDATE (
    status, redeemed_at, redeemed_order_id, redeemed_payment_channel,
    redeemed_gross_amount_minor, redeemed_legal_entity, voided_at, updated_at
) ON public.cj_commerce_coupons TO cj_m1_runtime;

CREATE POLICY commerce_coupons_cleanup_select ON public.cj_commerce_coupons
    FOR SELECT TO cj_local_cleanup
    USING (
        (
            user_id = nullif(pg_catalog.current_setting('cj.cleanup_scope', true), '')
            OR (user_id IS NULL AND erased_at IS NOT NULL)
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
CREATE POLICY commerce_coupons_cleanup_delink ON public.cj_commerce_coupons
    FOR UPDATE TO cj_local_cleanup
    USING (
        user_id IS NOT NULL
        AND user_id = nullif(pg_catalog.current_setting('cj.cleanup_scope', true), '')
        AND pg_catalog.current_setting('cj.cleanup_purpose', true) = 'account'
        AND EXISTS (
            SELECT 1 FROM public.cj_cleanup_operation o
            WHERE o.subject_digest = nullif(pg_catalog.current_setting('cj.cleanup_subject', true), '')
              AND o.operation_id = nullif(pg_catalog.current_setting('cj.cleanup_operation', true), '')
              AND o.purpose = 'account'
              AND NOT o.blocked
        )
    )
    WITH CHECK (user_id IS NULL AND erased_at IS NOT NULL);
GRANT SELECT ON public.cj_commerce_coupons TO cj_local_cleanup;
GRANT UPDATE (user_id, erased_at, updated_at) ON public.cj_commerce_coupons TO cj_local_cleanup;

-- 3. cj_commerce_promo_ledger (append-only SELECT + INSERT for own coupons; zero UPDATE/DELETE)
CREATE POLICY commerce_promo_ledger_runtime ON public.cj_commerce_promo_ledger TO cj_m1_runtime
    USING (
        EXISTS (
            SELECT 1 FROM public.cj_commerce_coupons c
            WHERE c.coupon_id = cj_commerce_promo_ledger.coupon_id
              AND c.user_id IS NOT NULL
              AND c.user_id = nullif(pg_catalog.current_setting('cj.message_scope', true), '')
              AND public.cj_account_scope_current(c.user_id)
        )
    )
    WITH CHECK (
        EXISTS (
            SELECT 1 FROM public.cj_commerce_coupons c
            WHERE c.coupon_id = cj_commerce_promo_ledger.coupon_id
              AND c.user_id IS NOT NULL
              AND c.user_id = nullif(pg_catalog.current_setting('cj.message_scope', true), '')
              AND public.cj_account_scope_current(c.user_id)
        )
    );
CREATE POLICY account_retired ON public.cj_commerce_promo_ledger AS RESTRICTIVE TO cj_m1_runtime
    USING (
        nullif(pg_catalog.current_setting('cj.message_scope', true), '') IS NOT NULL
        AND public.cj_account_scope_current(nullif(pg_catalog.current_setting('cj.message_scope', true), ''))
    )
    WITH CHECK (
        nullif(pg_catalog.current_setting('cj.message_scope', true), '') IS NOT NULL
        AND public.cj_account_scope_current(nullif(pg_catalog.current_setting('cj.message_scope', true), ''))
    );
GRANT SELECT, INSERT ON public.cj_commerce_promo_ledger TO cj_m1_runtime;

-- 4. cj_commerce_web_checkouts
CREATE POLICY commerce_web_checkouts_runtime_select ON public.cj_commerce_web_checkouts
    FOR SELECT TO cj_m1_runtime
    USING (
        user_id IS NOT NULL
        AND user_id = nullif(pg_catalog.current_setting('cj.message_scope', true), '')
        AND erased_at IS NULL
    );
CREATE POLICY commerce_web_checkouts_runtime_webhook_lookup ON public.cj_commerce_web_checkouts
    FOR SELECT TO cj_m1_runtime
    USING (
        erased_at IS NULL
        AND nullif(pg_catalog.current_setting('cj.message_scope', true), '') IS NULL
        AND pg_catalog.current_setting('cj.webhook_lookup_mode', true) = 'verified_payment_webhook'
        AND (
            (
                nullif(pg_catalog.current_setting('cj.webhook_session_id', true), '') IS NOT NULL
                AND session_id = nullif(pg_catalog.current_setting('cj.webhook_session_id', true), '')
            )
            OR (
                nullif(pg_catalog.current_setting('cj.webhook_payment_intent_id', true), '') IS NOT NULL
                AND payment_intent_id = nullif(pg_catalog.current_setting('cj.webhook_payment_intent_id', true), '')
            )
        )
    );
CREATE POLICY commerce_web_checkouts_runtime_insert ON public.cj_commerce_web_checkouts
    FOR INSERT TO cj_m1_runtime
    WITH CHECK (
        user_id IS NOT NULL
        AND user_id = nullif(pg_catalog.current_setting('cj.message_scope', true), '')
        AND erased_at IS NULL
    );
CREATE POLICY commerce_web_checkouts_runtime_update ON public.cj_commerce_web_checkouts
    FOR UPDATE TO cj_m1_runtime
    USING (
        user_id IS NOT NULL
        AND user_id = nullif(pg_catalog.current_setting('cj.message_scope', true), '')
        AND erased_at IS NULL
    )
    WITH CHECK (
        user_id IS NOT NULL
        AND user_id = nullif(pg_catalog.current_setting('cj.message_scope', true), '')
        AND erased_at IS NULL
    );
CREATE POLICY account_retired ON public.cj_commerce_web_checkouts AS RESTRICTIVE TO cj_m1_runtime
    USING (public.cj_account_scope_current(user_id))
    WITH CHECK (public.cj_account_scope_current(user_id));

GRANT SELECT ON public.cj_commerce_web_checkouts TO cj_m1_runtime;
GRANT INSERT (
    session_id, client_request_id, user_id, sku_id, payment_rail, legal_entity,
    payment_intent_id, client_secret, gross_amount_minor, discount_minor, net_amount_minor,
    currency, native_usd_settlement, line_items_json, split_reasons, status,
    esim_compatibility_acknowledged, entitlement_id, esim_order_id, esim_fulfillment_status,
    coupon_ids, applied_coupon_id, created_at, confirmed_at, updated_at
) ON public.cj_commerce_web_checkouts TO cj_m1_runtime;
GRANT UPDATE (
    status, entitlement_id, esim_order_id, esim_fulfillment_status,
    coupon_ids, applied_coupon_id, confirmed_at, updated_at
) ON public.cj_commerce_web_checkouts TO cj_m1_runtime;

CREATE POLICY commerce_web_checkouts_cleanup_select ON public.cj_commerce_web_checkouts
    FOR SELECT TO cj_local_cleanup
    USING (
        (
            user_id = nullif(pg_catalog.current_setting('cj.cleanup_scope', true), '')
            OR (user_id IS NULL AND erased_at IS NOT NULL)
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
CREATE POLICY commerce_web_checkouts_cleanup_delink ON public.cj_commerce_web_checkouts
    FOR UPDATE TO cj_local_cleanup
    USING (
        user_id IS NOT NULL
        AND user_id = nullif(pg_catalog.current_setting('cj.cleanup_scope', true), '')
        AND pg_catalog.current_setting('cj.cleanup_purpose', true) = 'account'
        AND EXISTS (
            SELECT 1 FROM public.cj_cleanup_operation o
            WHERE o.subject_digest = nullif(pg_catalog.current_setting('cj.cleanup_subject', true), '')
              AND o.operation_id = nullif(pg_catalog.current_setting('cj.cleanup_operation', true), '')
              AND o.purpose = 'account'
              AND NOT o.blocked
        )
    )
    WITH CHECK (user_id IS NULL AND client_secret = '[ERASED]' AND erased_at IS NOT NULL);
GRANT SELECT ON public.cj_commerce_web_checkouts TO cj_local_cleanup;
GRANT UPDATE (user_id, client_secret, erased_at, updated_at)
    ON public.cj_commerce_web_checkouts TO cj_local_cleanup;

-- 5. cj_voice_wallets (runtime SELECT/INSERT/UPDATE own row; physical DELETE reserved for cj_local_cleanup)
CREATE POLICY voice_wallets_runtime_select ON public.cj_voice_wallets
    FOR SELECT TO cj_m1_runtime
    USING (account_id = nullif(pg_catalog.current_setting('cj.message_scope', true), ''));
CREATE POLICY voice_wallets_runtime_insert ON public.cj_voice_wallets
    FOR INSERT TO cj_m1_runtime
    WITH CHECK (account_id = nullif(pg_catalog.current_setting('cj.message_scope', true), ''));
CREATE POLICY voice_wallets_runtime_update ON public.cj_voice_wallets
    FOR UPDATE TO cj_m1_runtime
    USING (account_id = nullif(pg_catalog.current_setting('cj.message_scope', true), ''))
    WITH CHECK (account_id = nullif(pg_catalog.current_setting('cj.message_scope', true), ''));
CREATE POLICY account_retired ON public.cj_voice_wallets AS RESTRICTIVE TO cj_m1_runtime
    USING (public.cj_account_scope_current(account_id))
    WITH CHECK (public.cj_account_scope_current(account_id));

GRANT SELECT ON public.cj_voice_wallets TO cj_m1_runtime;
GRANT INSERT (
    account_id, free_seconds_remaining, free_trial_granted_at,
    pass_seconds_remaining, pass_expires_at,
    topup_seconds_remaining, topup_expires_at,
    created_at, updated_at
) ON public.cj_voice_wallets TO cj_m1_runtime;
GRANT UPDATE (
    free_seconds_remaining, free_trial_granted_at,
    pass_seconds_remaining, pass_expires_at,
    topup_seconds_remaining, topup_expires_at,
    updated_at
) ON public.cj_voice_wallets TO cj_m1_runtime;

CREATE POLICY voice_wallets_cleanup_select ON public.cj_voice_wallets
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
CREATE POLICY voice_wallets_cleanup_delete ON public.cj_voice_wallets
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
GRANT SELECT, DELETE ON public.cj_voice_wallets TO cj_local_cleanup;

-- 6. cj_voice_ledger (append-only SELECT/INSERT for runtime; account-erasure de-link UPDATE for cj_local_cleanup)
CREATE POLICY voice_ledger_runtime_select ON public.cj_voice_ledger
    FOR SELECT TO cj_m1_runtime
    USING (
        account_id IS NOT NULL
        AND account_id = nullif(pg_catalog.current_setting('cj.message_scope', true), '')
        AND erased_at IS NULL
    );
CREATE POLICY voice_ledger_runtime_insert ON public.cj_voice_ledger
    FOR INSERT TO cj_m1_runtime
    WITH CHECK (
        account_id IS NOT NULL
        AND account_id = nullif(pg_catalog.current_setting('cj.message_scope', true), '')
        AND erased_at IS NULL
    );
CREATE POLICY account_retired ON public.cj_voice_ledger AS RESTRICTIVE TO cj_m1_runtime
    USING (public.cj_account_scope_current(account_id))
    WITH CHECK (public.cj_account_scope_current(account_id));

GRANT SELECT ON public.cj_voice_ledger TO cj_m1_runtime;
GRANT INSERT (
    ledger_id, account_id, source_type, idempotency_key, apple_transaction_id,
    call_session_id, entitlement_id, reversal_of_ledger_id, seconds_delta,
    free_seconds_delta, pass_seconds_delta, topup_seconds_delta,
    balance_after_seconds, expires_at, created_at
) ON public.cj_voice_ledger TO cj_m1_runtime;

CREATE POLICY voice_ledger_cleanup_select ON public.cj_voice_ledger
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
CREATE POLICY voice_ledger_cleanup_delink ON public.cj_voice_ledger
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
GRANT SELECT ON public.cj_voice_ledger TO cj_local_cleanup;
GRANT UPDATE (account_id, erased_at) ON public.cj_voice_ledger TO cj_local_cleanup;

-- 6b. cj_voice_lots (runtime SELECT/INSERT/UPDATE own rows; physical DELETE reserved for cj_local_cleanup)
CREATE POLICY voice_lots_runtime_select ON public.cj_voice_lots
    FOR SELECT TO cj_m1_runtime
    USING (account_id = nullif(pg_catalog.current_setting('cj.message_scope', true), ''));
CREATE POLICY voice_lots_runtime_insert ON public.cj_voice_lots
    FOR INSERT TO cj_m1_runtime
    WITH CHECK (
        account_id = nullif(pg_catalog.current_setting('cj.message_scope', true), '')
        AND EXISTS (
            SELECT 1 FROM public.cj_voice_ledger l
            WHERE l.ledger_id = cj_voice_lots.source_ledger_id
              AND l.account_id = cj_voice_lots.account_id
              AND l.source_type = cj_voice_lots.source_type
              AND l.erased_at IS NULL
        )
    );
CREATE POLICY voice_lots_runtime_update ON public.cj_voice_lots
    FOR UPDATE TO cj_m1_runtime
    USING (account_id = nullif(pg_catalog.current_setting('cj.message_scope', true), ''))
    WITH CHECK (account_id = nullif(pg_catalog.current_setting('cj.message_scope', true), ''));
CREATE POLICY account_retired ON public.cj_voice_lots AS RESTRICTIVE TO cj_m1_runtime
    USING (public.cj_account_scope_current(account_id))
    WITH CHECK (public.cj_account_scope_current(account_id));

GRANT SELECT ON public.cj_voice_lots TO cj_m1_runtime;
GRANT INSERT (
    lot_id, account_id, bucket, source_type, source_ledger_id,
    apple_transaction_id, entitlement_id, initial_seconds, remaining_seconds,
    expires_at, revoked_at, created_at, updated_at
) ON public.cj_voice_lots TO cj_m1_runtime;
GRANT UPDATE (
    remaining_seconds, revoked_at, updated_at
) ON public.cj_voice_lots TO cj_m1_runtime;

CREATE POLICY voice_lots_cleanup_select ON public.cj_voice_lots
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
CREATE POLICY voice_lots_cleanup_delete ON public.cj_voice_lots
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
GRANT SELECT, DELETE ON public.cj_voice_lots TO cj_local_cleanup;

-- 7. cj_voice_sessions (runtime SELECT/INSERT/UPDATE own rows; physical DELETE reserved for cj_local_cleanup)
CREATE POLICY voice_sessions_runtime_select ON public.cj_voice_sessions
    FOR SELECT TO cj_m1_runtime
    USING (account_id = nullif(pg_catalog.current_setting('cj.message_scope', true), ''));
CREATE POLICY voice_sessions_runtime_insert ON public.cj_voice_sessions
    FOR INSERT TO cj_m1_runtime
    WITH CHECK (account_id = nullif(pg_catalog.current_setting('cj.message_scope', true), ''));
CREATE POLICY voice_sessions_runtime_update ON public.cj_voice_sessions
    FOR UPDATE TO cj_m1_runtime
    USING (account_id = nullif(pg_catalog.current_setting('cj.message_scope', true), ''))
    WITH CHECK (account_id = nullif(pg_catalog.current_setting('cj.message_scope', true), ''));
CREATE POLICY account_retired ON public.cj_voice_sessions AS RESTRICTIVE TO cj_m1_runtime
    USING (public.cj_account_scope_current(account_id))
    WITH CHECK (public.cj_account_scope_current(account_id));

GRANT SELECT ON public.cj_voice_sessions TO cj_m1_runtime;
GRANT INSERT (
    session_id, account_id, active_seconds, standby_seconds, billed_seconds,
    track, micro_usd_cost, status, max_session_seconds, is_trial_only,
    end_reason, started_at, ended_at, updated_at
) ON public.cj_voice_sessions TO cj_m1_runtime;
GRANT UPDATE (
    active_seconds, standby_seconds, billed_seconds, track, micro_usd_cost,
    status, end_reason, ended_at, updated_at
) ON public.cj_voice_sessions TO cj_m1_runtime;

CREATE POLICY voice_sessions_cleanup_select ON public.cj_voice_sessions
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
CREATE POLICY voice_sessions_cleanup_delete ON public.cj_voice_sessions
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
GRANT SELECT, DELETE ON public.cj_voice_sessions TO cj_local_cleanup;
