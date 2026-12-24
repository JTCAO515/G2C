-- local runtime only: ADR-0018 Wave C1 (#3628), Commerce core three-ledger tables and anonymous L1 affiliate clicks.
-- Default off behind CJ_COMMERCE_* fail-closed switches. No existing table, role or subscription tier is changed.
--
-- Tables:
--   1. cj_commerce_orders             (traveler order ledger; client_request_id UNIQUE idempotency key;
--                                      user_id/subject/trip_id/entitlement_payload cleared on account erasure while
--                                      keeping the anonymized statutory financial row intact)
--   2. cj_commerce_commission_ledger  (partner earnings ledger; strictly append-only via trigger and grants —
--                                      reversals insert negative entries referencing adjustment_ref)
--   3. cj_commerce_settlement_batches (bank receipt ledger; finance/operator only, no runtime grants)
--   4. cj_commerce_affiliate_clicks   (anonymous L1 click attribution; hashed sub_id and URL digest only, zero PII)

CREATE TABLE public.cj_commerce_orders (
    order_id text PRIMARY KEY CHECK (order_id ~ '^co_[0-9a-f]{32}$'),
    client_request_id text NOT NULL UNIQUE CHECK (client_request_id ~ '^[A-Za-z0-9_.:-]{1,128}$'),
    user_id text CHECK (user_id IS NULL OR char_length(user_id) BETWEEN 1 AND 256),
    subject text CHECK (subject IS NULL OR char_length(subject) BETWEEN 1 AND 256),
    legal_entity text NOT NULL CHECK (legal_entity IN ('CN_GZ', 'HK', 'US_NM')),
    mode text NOT NULL CHECK (mode IN ('L0', 'L1', 'L2', 'L3', 'L4')),
    mor_entity text NOT NULL CHECK (char_length(mor_entity) BETWEEN 1 AND 128),
    supplier_id text NOT NULL CHECK (char_length(supplier_id) BETWEEN 1 AND 64),
    supplier_order_id text CHECK (supplier_order_id IS NULL OR char_length(supplier_order_id) BETWEEN 1 AND 128),
    product_type text NOT NULL CHECK (char_length(product_type) BETWEEN 1 AND 64),
    gross_amount_minor bigint NOT NULL CHECK (gross_amount_minor >= 0),
    currency text NOT NULL CHECK (currency ~ '^[A-Z]{3}$'),
    payment_status text NOT NULL CHECK (
        payment_status IN ('UNPAID', 'PENDING', 'PAID', 'FAILED', 'REFUNDING', 'REFUNDED', 'PARTIALLY_REFUNDED')
    ),
    fulfillment_status text NOT NULL CHECK (
        fulfillment_status IN (
            'QUOTED', 'PAYMENT_PENDING', 'PAID', 'BOOKING', 'CONFIRMED',
            'UNKNOWN', 'FAILED', 'REFUNDING', 'REFUNDED', 'PARTIALLY_REFUNDED'
        )
    ),
    refund_status text NOT NULL DEFAULT 'NONE' CHECK (
        refund_status IN ('NONE', 'REFUNDING', 'PARTIALLY_REFUNDED', 'REFUNDED', 'FAILED')
    ),
    entitlement_payload jsonb NOT NULL DEFAULT '{}'::jsonb CHECK (jsonb_typeof(entitlement_payload) = 'object'),
    disclosure_snapshot jsonb NOT NULL DEFAULT '{}'::jsonb CHECK (jsonb_typeof(disclosure_snapshot) = 'object'),
    trip_id text CHECK (trip_id IS NULL OR char_length(trip_id) BETWEEN 1 AND 128),
    erased_at timestamptz CHECK (erased_at IS NULL OR isfinite(erased_at)),
    created_at timestamptz NOT NULL DEFAULT clock_timestamp() CHECK (isfinite(created_at)),
    updated_at timestamptz NOT NULL DEFAULT clock_timestamp() CHECK (isfinite(updated_at)),
    CONSTRAINT commerce_orders_confirmed_requires_paid CHECK (
        fulfillment_status <> 'CONFIRMED'
        OR gross_amount_minor = 0
        OR payment_status IN ('PAID', 'REFUNDING', 'REFUNDED', 'PARTIALLY_REFUNDED')
    ),
    CONSTRAINT commerce_orders_erased_delinked CHECK (
        erased_at IS NULL
        OR (user_id IS NULL AND subject IS NULL AND trip_id IS NULL AND entitlement_payload = '{}'::jsonb)
    )
);

CREATE INDEX idx_cj_commerce_orders_user_created
    ON public.cj_commerce_orders (user_id, created_at DESC)
    WHERE user_id IS NOT NULL;
CREATE INDEX idx_cj_commerce_orders_subject_created
    ON public.cj_commerce_orders (subject, created_at DESC)
    WHERE subject IS NOT NULL;
CREATE INDEX idx_cj_commerce_orders_trip_id
    ON public.cj_commerce_orders (trip_id)
    WHERE trip_id IS NOT NULL;
CREATE INDEX idx_cj_commerce_orders_supplier_order
    ON public.cj_commerce_orders (supplier_id, supplier_order_id)
    WHERE supplier_order_id IS NOT NULL;
CREATE INDEX idx_cj_commerce_orders_status_updated
    ON public.cj_commerce_orders (fulfillment_status, updated_at DESC);

CREATE TABLE public.cj_commerce_commission_ledger (
    entry_id text PRIMARY KEY CHECK (entry_id ~ '^cl_[0-9a-f]{32}$'),
    order_id text NOT NULL REFERENCES public.cj_commerce_orders(order_id) ON DELETE RESTRICT,
    contract_version text NOT NULL CHECK (char_length(contract_version) BETWEEN 1 AND 64),
    sub_id text CHECK (sub_id IS NULL OR sub_id ~ '^[0-9a-f]{16,64}$'),
    eligible_base_minor bigint NOT NULL,
    currency text NOT NULL CHECK (currency ~ '^[A-Z]{3}$'),
    expected_commission_minor bigint NOT NULL,
    confirmed_commission_minor bigint,
    status text NOT NULL CHECK (
        status IN ('estimated', 'locked', 'payable', 'reversed', 'non_withdrawable_credit')
    ),
    adjustment_ref text REFERENCES public.cj_commerce_commission_ledger(entry_id) ON DELETE RESTRICT,
    created_at timestamptz NOT NULL DEFAULT clock_timestamp() CHECK (isfinite(created_at)),
    CONSTRAINT commerce_commission_no_self_ref CHECK (adjustment_ref IS NULL OR adjustment_ref <> entry_id),
    CONSTRAINT commerce_commission_non_reversal_nonnegative CHECK (
        status = 'reversed'
        OR (
            eligible_base_minor >= 0
            AND expected_commission_minor >= 0
            AND (confirmed_commission_minor IS NULL OR confirmed_commission_minor >= 0)
        )
    ),
    CONSTRAINT commerce_commission_reversal_negative CHECK (
        status <> 'reversed'
        OR (
            adjustment_ref IS NOT NULL
            AND eligible_base_minor <= 0
            AND expected_commission_minor <= 0
            AND (confirmed_commission_minor IS NULL OR confirmed_commission_minor <= 0)
        )
    )
);

CREATE INDEX idx_cj_commerce_commission_order_created
    ON public.cj_commerce_commission_ledger (order_id, created_at ASC);
CREATE INDEX idx_cj_commerce_commission_sub_id
    ON public.cj_commerce_commission_ledger (sub_id)
    WHERE sub_id IS NOT NULL;
CREATE INDEX idx_cj_commerce_commission_adjustment_ref
    ON public.cj_commerce_commission_ledger (adjustment_ref)
    WHERE adjustment_ref IS NOT NULL;
CREATE INDEX idx_cj_commerce_commission_status_created
    ON public.cj_commerce_commission_ledger (status, created_at DESC);

CREATE TABLE public.cj_commerce_settlement_batches (
    batch_id text PRIMARY KEY CHECK (batch_id ~ '^sb_[0-9a-f]{32}$'),
    receiving_entity text NOT NULL CHECK (receiving_entity IN ('CN_GZ', 'HK', 'US_NM')),
    payout_channel text NOT NULL CHECK (char_length(payout_channel) BETWEEN 1 AND 64),
    gross_payout_minor bigint NOT NULL CHECK (gross_payout_minor >= 0),
    currency text NOT NULL CHECK (currency ~ '^[A-Z]{3}$'),
    fx_rate numeric(18, 8) NOT NULL DEFAULT 1.00000000 CHECK (fx_rate > 0),
    bank_fee_minor bigint NOT NULL DEFAULT 0 CHECK (bank_fee_minor >= 0),
    net_received_minor bigint NOT NULL CHECK (net_received_minor >= 0),
    statement_ref text NOT NULL UNIQUE CHECK (char_length(statement_ref) BETWEEN 1 AND 128),
    reconciled_at timestamptz CHECK (reconciled_at IS NULL OR isfinite(reconciled_at)),
    created_at timestamptz NOT NULL DEFAULT clock_timestamp() CHECK (isfinite(created_at))
);

CREATE INDEX idx_cj_commerce_settlement_entity_created
    ON public.cj_commerce_settlement_batches (receiving_entity, created_at DESC);
CREATE INDEX idx_cj_commerce_settlement_reconciled
    ON public.cj_commerce_settlement_batches (reconciled_at)
    WHERE reconciled_at IS NOT NULL;

CREATE TABLE public.cj_commerce_affiliate_clicks (
    click_id text PRIMARY KEY CHECK (click_id ~ '^ac_[0-9a-f]{32}$'),
    sub_id text NOT NULL CHECK (sub_id ~ '^[0-9a-f]{16,64}$'),
    partner_id text NOT NULL CHECK (char_length(partner_id) BETWEEN 1 AND 64),
    product_type text NOT NULL CHECK (char_length(product_type) BETWEEN 1 AND 64),
    destination_url_hash text NOT NULL CHECK (destination_url_hash ~ '^[0-9a-f]{64}$'),
    affiliate_active boolean NOT NULL DEFAULT false,
    created_at timestamptz NOT NULL DEFAULT clock_timestamp() CHECK (isfinite(created_at))
);

CREATE INDEX idx_cj_commerce_affiliate_sub_id
    ON public.cj_commerce_affiliate_clicks (sub_id);
CREATE INDEX idx_cj_commerce_affiliate_partner_created
    ON public.cj_commerce_affiliate_clicks (partner_id, created_at DESC);

-- Integrity & immutability triggers.
CREATE FUNCTION public.cj_commerce_commission_append_only() RETURNS trigger
    LANGUAGE plpgsql SECURITY INVOKER SET search_path = pg_catalog, public, pg_temp AS $$
BEGIN
    RAISE EXCEPTION USING
        ERRCODE = '42501',
        MESSAGE = 'cj_commerce_commission_ledger is append-only; insert a negative reversal entry instead';
END $$;
REVOKE EXECUTE ON FUNCTION public.cj_commerce_commission_append_only() FROM PUBLIC;

CREATE TRIGGER commerce_commission_append_only
    BEFORE UPDATE OR DELETE ON public.cj_commerce_commission_ledger
    FOR EACH ROW EXECUTE FUNCTION public.cj_commerce_commission_append_only();

CREATE FUNCTION public.cj_commerce_commission_check_adjustment_ref() RETURNS trigger
    LANGUAGE plpgsql SECURITY INVOKER SET search_path = pg_catalog, public, pg_temp AS $$
DECLARE
    orig_order_id text;
    orig_currency text;
    orig_status text;
BEGIN
    IF NEW.adjustment_ref IS NULL THEN
        RETURN NEW;
    END IF;
    SELECT order_id, currency, status
      INTO orig_order_id, orig_currency, orig_status
      FROM public.cj_commerce_commission_ledger
     WHERE entry_id = NEW.adjustment_ref;
    IF orig_order_id IS NULL THEN
        RAISE EXCEPTION USING
            ERRCODE = '23503',
            MESSAGE = 'adjustment_ref target commission entry not found';
    END IF;
    IF orig_order_id <> NEW.order_id OR orig_currency <> NEW.currency OR orig_status = 'reversed' THEN
        RAISE EXCEPTION USING
            ERRCODE = '23514',
            MESSAGE = 'adjustment_ref must reference a non-reversed entry on the same order and currency';
    END IF;
    RETURN NEW;
END $$;
REVOKE EXECUTE ON FUNCTION public.cj_commerce_commission_check_adjustment_ref() FROM PUBLIC;

CREATE TRIGGER commerce_commission_check_adjustment_ref
    BEFORE INSERT ON public.cj_commerce_commission_ledger
    FOR EACH ROW EXECUTE FUNCTION public.cj_commerce_commission_check_adjustment_ref();

CREATE FUNCTION public.cj_commerce_orders_guard_erased() RETURNS trigger
    LANGUAGE plpgsql SECURITY INVOKER SET search_path = pg_catalog, public, pg_temp AS $$
BEGIN
    IF OLD.erased_at IS NOT NULL AND (
        NEW.user_id IS NOT NULL
        OR NEW.subject IS NOT NULL
        OR NEW.trip_id IS NOT NULL
        OR NEW.entitlement_payload IS DISTINCT FROM '{}'::jsonb
        OR NEW.erased_at IS DISTINCT FROM OLD.erased_at
    ) THEN
        RAISE EXCEPTION USING
            ERRCODE = '42501',
            MESSAGE = 'erased commerce order cannot be re-linked';
    END IF;
    RETURN NEW;
END $$;
REVOKE EXECUTE ON FUNCTION public.cj_commerce_orders_guard_erased() FROM PUBLIC;

CREATE TRIGGER commerce_orders_guard_erased
    BEFORE UPDATE ON public.cj_commerce_orders
    FOR EACH ROW EXECUTE FUNCTION public.cj_commerce_orders_guard_erased();

CREATE FUNCTION public.cj_commerce_reject_truncate() RETURNS trigger
    LANGUAGE plpgsql SECURITY INVOKER SET search_path = pg_catalog, public, pg_temp AS $$
BEGIN
    RAISE EXCEPTION USING
        ERRCODE = '42501',
        MESSAGE = 'commerce table truncate refused';
END $$;
REVOKE EXECUTE ON FUNCTION public.cj_commerce_reject_truncate() FROM PUBLIC;

CREATE TRIGGER commerce_orders_no_truncate
    BEFORE TRUNCATE ON public.cj_commerce_orders
    FOR EACH STATEMENT EXECUTE FUNCTION public.cj_commerce_reject_truncate();
CREATE TRIGGER commerce_commission_no_truncate
    BEFORE TRUNCATE ON public.cj_commerce_commission_ledger
    FOR EACH STATEMENT EXECUTE FUNCTION public.cj_commerce_reject_truncate();
CREATE TRIGGER commerce_settlement_no_truncate
    BEFORE TRUNCATE ON public.cj_commerce_settlement_batches
    FOR EACH STATEMENT EXECUTE FUNCTION public.cj_commerce_reject_truncate();
CREATE TRIGGER commerce_affiliate_clicks_no_truncate
    BEFORE TRUNCATE ON public.cj_commerce_affiliate_clicks
    FOR EACH STATEMENT EXECUTE FUNCTION public.cj_commerce_reject_truncate();

-- Row-level security and minimal role grants.
ALTER TABLE public.cj_commerce_orders ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.cj_commerce_orders FORCE ROW LEVEL SECURITY;
ALTER TABLE public.cj_commerce_commission_ledger ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.cj_commerce_commission_ledger FORCE ROW LEVEL SECURITY;
ALTER TABLE public.cj_commerce_settlement_batches ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.cj_commerce_settlement_batches FORCE ROW LEVEL SECURITY;
ALTER TABLE public.cj_commerce_affiliate_clicks ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.cj_commerce_affiliate_clicks FORCE ROW LEVEL SECURITY;

REVOKE ALL ON public.cj_commerce_orders,
              public.cj_commerce_commission_ledger,
              public.cj_commerce_settlement_batches,
              public.cj_commerce_affiliate_clicks
    FROM PUBLIC;

-- cj_commerce_orders: runtime reads/writes only its own non-erased, non-retired account rows; no DELETE.
CREATE POLICY commerce_orders_runtime ON public.cj_commerce_orders TO cj_m1_runtime
    USING (user_id IS NOT NULL AND user_id = nullif(current_setting('cj.message_scope', true), ''))
    WITH CHECK (
        user_id IS NOT NULL
        AND user_id = nullif(current_setting('cj.message_scope', true), '')
        AND erased_at IS NULL
    );
CREATE POLICY account_retired ON public.cj_commerce_orders AS RESTRICTIVE TO cj_m1_runtime
    USING (public.cj_account_scope_current(user_id))
    WITH CHECK (public.cj_account_scope_current(user_id));

GRANT SELECT ON public.cj_commerce_orders TO cj_m1_runtime;
GRANT INSERT (
    order_id, client_request_id, user_id, subject, legal_entity, mode, mor_entity,
    supplier_id, supplier_order_id, product_type, gross_amount_minor, currency,
    payment_status, fulfillment_status, refund_status, entitlement_payload,
    disclosure_snapshot, trip_id, created_at, updated_at
) ON public.cj_commerce_orders TO cj_m1_runtime;
GRANT UPDATE (
    supplier_order_id, payment_status, fulfillment_status, refund_status, entitlement_payload, updated_at
) ON public.cj_commerce_orders TO cj_m1_runtime;

-- Account erasure hook (cj_local_cleanup): de-link user identifiers and personal entitlement payload only;
-- statutory financial record stays intact. No DELETE grant.
-- The de-linked row (user_id IS NULL AND erased_at IS NOT NULL) must stay visible under SELECT (UPDATE new-row rule).
CREATE POLICY commerce_orders_cleanup_select ON public.cj_commerce_orders FOR SELECT TO cj_local_cleanup
    USING (
        (
            user_id = nullif(current_setting('cj.cleanup_scope', true), '')
            OR (user_id IS NULL AND erased_at IS NOT NULL)
        )
        AND current_setting('cj.cleanup_purpose', true) = 'account'
        AND EXISTS (
            SELECT 1 FROM public.cj_cleanup_operation o
            WHERE o.subject_digest = nullif(current_setting('cj.cleanup_subject', true), '')
              AND o.operation_id = nullif(current_setting('cj.cleanup_operation', true), '')
              AND o.purpose = 'account'
              AND NOT o.blocked
        )
    );
CREATE POLICY commerce_orders_cleanup_delink ON public.cj_commerce_orders FOR UPDATE TO cj_local_cleanup
    USING (
        user_id IS NOT NULL
        AND user_id = nullif(current_setting('cj.cleanup_scope', true), '')
        AND current_setting('cj.cleanup_purpose', true) = 'account'
        AND EXISTS (
            SELECT 1 FROM public.cj_cleanup_operation o
            WHERE o.subject_digest = nullif(current_setting('cj.cleanup_subject', true), '')
              AND o.operation_id = nullif(current_setting('cj.cleanup_operation', true), '')
              AND o.purpose = 'account'
              AND NOT o.blocked
        )
    )
    WITH CHECK (
        user_id IS NULL
        AND subject IS NULL
        AND trip_id IS NULL
        AND entitlement_payload = '{}'::jsonb
        AND erased_at IS NOT NULL
    );
GRANT SELECT ON public.cj_commerce_orders TO cj_local_cleanup;
GRANT UPDATE (user_id, subject, trip_id, entitlement_payload, erased_at, updated_at)
    ON public.cj_commerce_orders TO cj_local_cleanup;

-- cj_commerce_commission_ledger: append-only (SELECT + INSERT only for runtime on own non-retired orders).
CREATE POLICY commerce_commission_runtime ON public.cj_commerce_commission_ledger TO cj_m1_runtime
    USING (
        EXISTS (
            SELECT 1 FROM public.cj_commerce_orders o
            WHERE o.order_id = cj_commerce_commission_ledger.order_id
              AND o.user_id IS NOT NULL
              AND o.user_id = nullif(current_setting('cj.message_scope', true), '')
              AND public.cj_account_scope_current(o.user_id)
        )
    )
    WITH CHECK (
        EXISTS (
            SELECT 1 FROM public.cj_commerce_orders o
            WHERE o.order_id = cj_commerce_commission_ledger.order_id
              AND o.user_id IS NOT NULL
              AND o.user_id = nullif(current_setting('cj.message_scope', true), '')
              AND public.cj_account_scope_current(o.user_id)
        )
    );
GRANT SELECT, INSERT ON public.cj_commerce_commission_ledger TO cj_m1_runtime;

-- cj_commerce_settlement_batches: finance/operator only; zero privileges granted to cj_m1_runtime or cj_local_cleanup.

-- cj_commerce_affiliate_clicks: anonymous non-PII attribution rows; runtime SELECT/INSERT only inside an active scope.
CREATE POLICY commerce_affiliate_clicks_runtime ON public.cj_commerce_affiliate_clicks TO cj_m1_runtime
    USING (
        nullif(current_setting('cj.message_scope', true), '') IS NOT NULL
        AND public.cj_account_scope_current(nullif(current_setting('cj.message_scope', true), ''))
    )
    WITH CHECK (
        nullif(current_setting('cj.message_scope', true), '') IS NOT NULL
        AND public.cj_account_scope_current(nullif(current_setting('cj.message_scope', true), ''))
    );
GRANT SELECT, INSERT ON public.cj_commerce_affiliate_clicks TO cj_m1_runtime;
