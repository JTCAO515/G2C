-- local runtime only: ADR-0018 Wave C5 (#3633), P2-P3 foundation tables.
-- All table names are prefixed with cj_ (deploy/hk/checkpoint.py:277).
-- ENABLE + FORCE ROW LEVEL SECURITY on every table; zero passport/DOB/PAN/CVV storage.
-- Default off behind CJ_COMMERCE_* fail-closed switches. No existing table, role or subscription tier is changed.
--
-- Tables:
--   1. cj_commerce_experience_deposits  (pilot-city direct-contract experience deposit/voucher reservations;
--                                        Creatrip deposit model — balance paid directly to merchant or via
--                                        licensed CN ISV split-pay, never pooled into G2C)
--   2. cj_commerce_bilingual_medications (pharmacist-gated bilingual generic medication reference;
--                                        DB CHECK + fail-closed RLS ensure unverified rows are invisible to runtime)
--   3. cj_commerce_expense_receipts     (redacted English expense receipt export metadata linked to
--                                        cj_commerce_orders; account erasure de-links account_id & summary)

CREATE TABLE public.cj_commerce_experience_deposits (
    deposit_id text PRIMARY KEY CHECK (deposit_id ~ '^ed_[0-9a-f]{32}$'),
    order_id text NOT NULL UNIQUE REFERENCES public.cj_commerce_orders(order_id) ON DELETE RESTRICT,
    user_id text CHECK (user_id IS NULL OR char_length(user_id) BETWEEN 1 AND 256),
    experience_type text NOT NULL CHECK (
        experience_type IN ('tailor_24h', 'optical_30min', 'hanfu_photo', 'bilingual_dining')
    ),
    merchant_id text NOT NULL CHECK (char_length(btrim(merchant_id)) BETWEEN 1 AND 128),
    city text NOT NULL CHECK (char_length(btrim(city)) BETWEEN 1 AND 64),
    legal_entity text NOT NULL CHECK (legal_entity = 'CN_GZ'),
    settlement_mode text NOT NULL CHECK (settlement_mode IN ('pay_at_store_direct', 'cn_split_pay')),
    balance_payable_to_merchant_directly boolean NOT NULL,
    deposit_amount_minor bigint NOT NULL CHECK (deposit_amount_minor >= 0),
    balance_amount_minor bigint NOT NULL CHECK (balance_amount_minor >= 0),
    total_amount_minor bigint NOT NULL CHECK (total_amount_minor >= 0),
    currency text NOT NULL CHECK (currency ~ '^[A-Z]{3}$'),
    reservation_slot_at timestamptz CHECK (reservation_slot_at IS NULL OR isfinite(reservation_slot_at)),
    voucher_code_salt text NOT NULL CHECK (voucher_code_salt ~ '^[0-9a-f]{32}$'),
    voucher_code_hash text NOT NULL UNIQUE CHECK (voucher_code_hash ~ '^[0-9a-f]{64}$'),
    voucher_status text NOT NULL DEFAULT 'issued' CHECK (
        voucher_status IN ('issued', 'redeemed', 'cancelled', 'refund_dispute_frozen', 'expired')
    ),
    redeemed_at timestamptz CHECK (redeemed_at IS NULL OR isfinite(redeemed_at)),
    redeemed_by_merchant_ref text CHECK (
        redeemed_by_merchant_ref IS NULL OR char_length(btrim(redeemed_by_merchant_ref)) BETWEEN 1 AND 128
    ),
    refund_conflict_frozen boolean NOT NULL DEFAULT false,
    conflict_reason text CHECK (
        conflict_reason IS NULL OR char_length(btrim(conflict_reason)) BETWEEN 1 AND 256
    ),
    conflict_frozen_at timestamptz CHECK (conflict_frozen_at IS NULL OR isfinite(conflict_frozen_at)),
    erased_at timestamptz CHECK (erased_at IS NULL OR isfinite(erased_at)),
    created_at timestamptz NOT NULL DEFAULT clock_timestamp() CHECK (isfinite(created_at)),
    updated_at timestamptz NOT NULL DEFAULT clock_timestamp() CHECK (isfinite(updated_at)),
    CONSTRAINT commerce_exp_deposits_amount_sum CHECK (
        deposit_amount_minor + balance_amount_minor = total_amount_minor
    ),
    CONSTRAINT commerce_exp_deposits_direct_balance CHECK (
        settlement_mode <> 'pay_at_store_direct' OR balance_payable_to_merchant_directly = true
    ),
    CONSTRAINT commerce_exp_deposits_split_cny CHECK (
        settlement_mode <> 'cn_split_pay' OR currency = 'CNY'
    ),
    CONSTRAINT commerce_exp_deposits_redeemed_fields CHECK (
        voucher_status <> 'redeemed'
        OR (
            redeemed_at IS NOT NULL
            AND redeemed_by_merchant_ref IS NOT NULL
            AND btrim(redeemed_by_merchant_ref) <> ''
        )
    ),
    CONSTRAINT commerce_exp_deposits_frozen_flag CHECK (
        voucher_status <> 'refund_dispute_frozen' OR refund_conflict_frozen = true
    ),
    CONSTRAINT commerce_exp_deposits_frozen_timestamp CHECK (
        NOT refund_conflict_frozen OR conflict_frozen_at IS NOT NULL
    ),
    CONSTRAINT commerce_exp_deposits_issued_not_redeemed CHECK (
        voucher_status <> 'issued'
        OR (redeemed_at IS NULL AND redeemed_by_merchant_ref IS NULL)
    ),
    CONSTRAINT commerce_exp_deposits_frozen_not_issued CHECK (
        NOT refund_conflict_frozen OR voucher_status <> 'issued'
    ),
    CONSTRAINT commerce_exp_deposits_erased_delinked CHECK (
        erased_at IS NULL OR (user_id IS NULL AND reservation_slot_at IS NULL)
    )
);

CREATE INDEX idx_cj_commerce_exp_deposits_user_created
    ON public.cj_commerce_experience_deposits (user_id, created_at DESC)
    WHERE user_id IS NOT NULL;
CREATE INDEX idx_cj_commerce_exp_deposits_merchant_status
    ON public.cj_commerce_experience_deposits (merchant_id, voucher_status, created_at DESC);
CREATE INDEX idx_cj_commerce_exp_deposits_conflict_frozen
    ON public.cj_commerce_experience_deposits (refund_conflict_frozen, updated_at DESC)
    WHERE refund_conflict_frozen = true;

CREATE TABLE public.cj_commerce_bilingual_medications (
    medication_id text PRIMARY KEY CHECK (medication_id ~ '^med_[0-9a-f]{32}$'),
    generic_name_en text NOT NULL CHECK (char_length(btrim(generic_name_en)) BETWEEN 1 AND 200),
    generic_name_zh text NOT NULL CHECK (char_length(btrim(generic_name_zh)) BETWEEN 1 AND 200),
    brand_examples_zh text[] NOT NULL DEFAULT '{}'::text[],
    otc_class text NOT NULL CHECK (
        otc_class IN ('otc_green', 'otc_red', 'rx_reference_only', 'external_only')
    ),
    pharmacist_verified_by text,
    verified_at timestamptz CHECK (verified_at IS NULL OR isfinite(verified_at)),
    review_status text NOT NULL DEFAULT 'draft' CHECK (
        review_status IN ('draft', 'pending_review', 'verified', 'revoked')
    ),
    disclaimer_version text NOT NULL CHECK (char_length(btrim(disclaimer_version)) BETWEEN 1 AND 64),
    created_at timestamptz NOT NULL DEFAULT clock_timestamp() CHECK (isfinite(created_at)),
    updated_at timestamptz NOT NULL DEFAULT clock_timestamp() CHECK (isfinite(updated_at)),
    CONSTRAINT commerce_bilingual_meds_verified_requires_pharmacist CHECK (
        review_status <> 'verified'
        OR (
            pharmacist_verified_by IS NOT NULL
            AND pharmacist_verified_by ~ '\S'
            AND verified_at IS NOT NULL
        )
    ),
    CONSTRAINT commerce_bilingual_meds_no_null_brands CHECK (
        array_position(brand_examples_zh, NULL) IS NULL
    )
);

CREATE UNIQUE INDEX idx_cj_commerce_bilingual_meds_names
    ON public.cj_commerce_bilingual_medications (lower(btrim(generic_name_en)), btrim(generic_name_zh));
CREATE INDEX idx_cj_commerce_bilingual_meds_verified
    ON public.cj_commerce_bilingual_medications (review_status, verified_at DESC)
    WHERE review_status = 'verified';

CREATE TABLE public.cj_commerce_expense_receipts (
    receipt_id text PRIMARY KEY CHECK (receipt_id ~ '^er_[0-9a-f]{32}$'),
    order_id text NOT NULL REFERENCES public.cj_commerce_orders(order_id) ON DELETE RESTRICT,
    account_id text CHECK (account_id IS NULL OR char_length(account_id) BETWEEN 1 AND 256),
    receipt_number text NOT NULL UNIQUE CHECK (receipt_number ~ '^G2C-[A-Z0-9-]{6,64}$'),
    legal_entity text NOT NULL CHECK (legal_entity IN ('CN_GZ', 'HK', 'US_NM')),
    service_category text NOT NULL CHECK (
        service_category IN (
            'general_commerce',
            'gz_business_escort_zh_en',
            'cn_medical_escort',
            'experience_deposit',
            'insurance'
        )
    ),
    export_format text NOT NULL CHECK (export_format IN ('json', 'text', 'html')),
    currency text NOT NULL CHECK (currency ~ '^[A-Z]{3}$'),
    gross_amount_minor bigint NOT NULL CHECK (gross_amount_minor >= 0),
    tax_amount_minor bigint NOT NULL DEFAULT 0 CHECK (
        tax_amount_minor >= 0 AND tax_amount_minor <= gross_amount_minor
    ),
    redacted_summary jsonb NOT NULL DEFAULT '{}'::jsonb CHECK (jsonb_typeof(redacted_summary) = 'object'),
    content_sha256 text NOT NULL CHECK (content_sha256 ~ '^[0-9a-f]{64}$'),
    generated_at timestamptz NOT NULL DEFAULT clock_timestamp() CHECK (isfinite(generated_at)),
    erased_at timestamptz CHECK (erased_at IS NULL OR isfinite(erased_at)),
    CONSTRAINT commerce_expense_receipts_erased_delinked CHECK (
        erased_at IS NULL OR (account_id IS NULL AND redacted_summary = '{}'::jsonb)
    ),
    CONSTRAINT commerce_expense_receipts_medical_notice CHECK (
        service_category <> 'cn_medical_escort'
        OR (erased_at IS NOT NULL AND redacted_summary = '{}'::jsonb)
        OR coalesce(redacted_summary->>'fee_disclosure', '') = 'Service Fee Only — Paid by Traveler; No Hospital Commission'
    )
);

CREATE INDEX idx_cj_commerce_expense_receipts_order
    ON public.cj_commerce_expense_receipts (order_id, generated_at DESC);
CREATE INDEX idx_cj_commerce_expense_receipts_account
    ON public.cj_commerce_expense_receipts (account_id, generated_at DESC)
    WHERE account_id IS NOT NULL;

-- Integrity & immutability triggers.
CREATE FUNCTION public.cj_commerce_experience_deposits_guard_erased() RETURNS trigger
    LANGUAGE plpgsql SECURITY INVOKER SET search_path = pg_catalog, public, pg_temp AS $$
BEGIN
    IF OLD.erased_at IS NOT NULL AND (
        NEW.user_id IS NOT NULL
        OR NEW.reservation_slot_at IS NOT NULL
        OR NEW.erased_at IS DISTINCT FROM OLD.erased_at
    ) THEN
        RAISE EXCEPTION USING
            ERRCODE = '42501',
            MESSAGE = 'erased commerce experience deposit cannot be re-linked';
    END IF;
    RETURN NEW;
END $$;
REVOKE EXECUTE ON FUNCTION public.cj_commerce_experience_deposits_guard_erased() FROM PUBLIC;

CREATE TRIGGER commerce_experience_deposits_guard_erased
    BEFORE UPDATE ON public.cj_commerce_experience_deposits
    FOR EACH ROW EXECUTE FUNCTION public.cj_commerce_experience_deposits_guard_erased();

CREATE FUNCTION public.cj_commerce_experience_deposits_guard_redeem() RETURNS trigger
    LANGUAGE plpgsql SECURITY INVOKER SET search_path = pg_catalog, public, pg_temp AS $$
BEGIN
    IF OLD.redeemed_at IS NOT NULL AND (
        NEW.redeemed_at IS DISTINCT FROM OLD.redeemed_at
        OR NEW.redeemed_by_merchant_ref IS DISTINCT FROM OLD.redeemed_by_merchant_ref
        OR NEW.voucher_status NOT IN ('redeemed', 'refund_dispute_frozen')
    ) THEN
        RAISE EXCEPTION USING
            ERRCODE = '42501',
            MESSAGE = 'redeemed experience voucher audit fields are immutable; freeze dispute instead';
    END IF;
    IF OLD.refund_conflict_frozen = true AND (
        NEW.refund_conflict_frozen IS DISTINCT FROM true
        OR NEW.voucher_status IS DISTINCT FROM 'refund_dispute_frozen'
        OR NEW.conflict_reason IS DISTINCT FROM OLD.conflict_reason
        OR NEW.conflict_frozen_at IS DISTINCT FROM OLD.conflict_frozen_at
    ) THEN
        RAISE EXCEPTION USING
            ERRCODE = '42501',
            MESSAGE = 'refund_conflict_frozen voucher status, reason and timestamp are immutable';
    END IF;
    IF OLD.voucher_status IN ('cancelled', 'expired') AND (
        NEW.voucher_status IS DISTINCT FROM OLD.voucher_status
        OR NEW.redeemed_at IS DISTINCT FROM OLD.redeemed_at
        OR NEW.redeemed_by_merchant_ref IS DISTINCT FROM OLD.redeemed_by_merchant_ref
        OR NEW.refund_conflict_frozen IS DISTINCT FROM OLD.refund_conflict_frozen
    ) THEN
        RAISE EXCEPTION USING
            ERRCODE = '42501',
            MESSAGE = 'cancelled or expired experience voucher status cannot be reverted';
    END IF;
    RETURN NEW;
END $$;
REVOKE EXECUTE ON FUNCTION public.cj_commerce_experience_deposits_guard_redeem() FROM PUBLIC;

CREATE TRIGGER commerce_experience_deposits_guard_redeem
    BEFORE UPDATE ON public.cj_commerce_experience_deposits
    FOR EACH ROW EXECUTE FUNCTION public.cj_commerce_experience_deposits_guard_redeem();

CREATE FUNCTION public.cj_commerce_expense_receipts_guard_erased() RETURNS trigger
    LANGUAGE plpgsql SECURITY INVOKER SET search_path = pg_catalog, public, pg_temp AS $$
BEGIN
    IF OLD.erased_at IS NOT NULL AND (
        NEW.account_id IS NOT NULL
        OR NEW.redacted_summary IS DISTINCT FROM '{}'::jsonb
        OR NEW.erased_at IS DISTINCT FROM OLD.erased_at
    ) THEN
        RAISE EXCEPTION USING
            ERRCODE = '42501',
            MESSAGE = 'erased commerce expense receipt cannot be re-linked';
    END IF;
    RETURN NEW;
END $$;
REVOKE EXECUTE ON FUNCTION public.cj_commerce_expense_receipts_guard_erased() FROM PUBLIC;

CREATE TRIGGER commerce_expense_receipts_guard_erased
    BEFORE UPDATE ON public.cj_commerce_expense_receipts
    FOR EACH ROW EXECUTE FUNCTION public.cj_commerce_expense_receipts_guard_erased();

CREATE TRIGGER commerce_experience_deposits_no_truncate
    BEFORE TRUNCATE ON public.cj_commerce_experience_deposits
    FOR EACH STATEMENT EXECUTE FUNCTION public.cj_commerce_reject_truncate();
CREATE TRIGGER commerce_bilingual_meds_no_truncate
    BEFORE TRUNCATE ON public.cj_commerce_bilingual_medications
    FOR EACH STATEMENT EXECUTE FUNCTION public.cj_commerce_reject_truncate();
CREATE TRIGGER commerce_expense_receipts_no_truncate
    BEFORE TRUNCATE ON public.cj_commerce_expense_receipts
    FOR EACH STATEMENT EXECUTE FUNCTION public.cj_commerce_reject_truncate();

-- Row-level security and minimal role grants.
ALTER TABLE public.cj_commerce_experience_deposits ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.cj_commerce_experience_deposits FORCE ROW LEVEL SECURITY;
ALTER TABLE public.cj_commerce_bilingual_medications ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.cj_commerce_bilingual_medications FORCE ROW LEVEL SECURITY;
ALTER TABLE public.cj_commerce_expense_receipts ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.cj_commerce_expense_receipts FORCE ROW LEVEL SECURITY;

REVOKE ALL ON public.cj_commerce_experience_deposits,
              public.cj_commerce_bilingual_medications,
              public.cj_commerce_expense_receipts
    FROM PUBLIC;

-- cj_commerce_experience_deposits: runtime scoped to own non-erased, non-retired rows; no DELETE.
CREATE POLICY commerce_exp_deposits_runtime ON public.cj_commerce_experience_deposits TO cj_m1_runtime
    USING (user_id IS NOT NULL AND user_id = nullif(current_setting('cj.message_scope', true), ''))
    WITH CHECK (
        user_id IS NOT NULL
        AND user_id = nullif(current_setting('cj.message_scope', true), '')
        AND erased_at IS NULL
        AND EXISTS (
            SELECT 1 FROM public.cj_commerce_orders o
            WHERE o.order_id = cj_commerce_experience_deposits.order_id
              AND o.user_id IS NOT NULL
              AND o.user_id = nullif(current_setting('cj.message_scope', true), '')
              AND public.cj_account_scope_current(o.user_id)
        )
    );
CREATE POLICY account_retired ON public.cj_commerce_experience_deposits AS RESTRICTIVE TO cj_m1_runtime
    USING (public.cj_account_scope_current(user_id))
    WITH CHECK (public.cj_account_scope_current(user_id));

GRANT SELECT ON public.cj_commerce_experience_deposits TO cj_m1_runtime;
GRANT INSERT (
    deposit_id, order_id, user_id, experience_type, merchant_id, city, legal_entity,
    settlement_mode, balance_payable_to_merchant_directly, deposit_amount_minor,
    balance_amount_minor, total_amount_minor, currency, reservation_slot_at,
    voucher_code_salt, voucher_code_hash, voucher_status, redeemed_at,
    redeemed_by_merchant_ref, refund_conflict_frozen, conflict_reason, conflict_frozen_at,
    created_at, updated_at
) ON public.cj_commerce_experience_deposits TO cj_m1_runtime;
GRANT UPDATE (
    voucher_status, redeemed_at, redeemed_by_merchant_ref,
    refund_conflict_frozen, conflict_reason, conflict_frozen_at, updated_at
) ON public.cj_commerce_experience_deposits TO cj_m1_runtime;

CREATE POLICY commerce_exp_deposits_cleanup_select ON public.cj_commerce_experience_deposits FOR SELECT TO cj_local_cleanup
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
CREATE POLICY commerce_exp_deposits_cleanup_delink ON public.cj_commerce_experience_deposits FOR UPDATE TO cj_local_cleanup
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
        AND reservation_slot_at IS NULL
        AND erased_at IS NOT NULL
    );
GRANT SELECT ON public.cj_commerce_experience_deposits TO cj_local_cleanup;
GRANT UPDATE (user_id, reservation_slot_at, erased_at, updated_at)
    ON public.cj_commerce_experience_deposits TO cj_local_cleanup;

-- cj_commerce_bilingual_medications: fail-closed read-only for runtime; unverified entries strictly invisible.
CREATE POLICY commerce_bilingual_meds_runtime_read ON public.cj_commerce_bilingual_medications
    FOR SELECT TO cj_m1_runtime
    USING (
        review_status = 'verified'
        AND pharmacist_verified_by IS NOT NULL
        AND pharmacist_verified_by ~ '\S'
        AND verified_at IS NOT NULL
        AND verified_at <= clock_timestamp()
        AND nullif(current_setting('cj.message_scope', true), '') IS NOT NULL
        AND public.cj_account_scope_current(nullif(current_setting('cj.message_scope', true), ''))
    );
GRANT SELECT ON public.cj_commerce_bilingual_medications TO cj_m1_runtime;

-- cj_commerce_expense_receipts: runtime SELECT + INSERT only on own non-erased, non-retired accounts; no DELETE.
CREATE POLICY commerce_expense_receipts_runtime ON public.cj_commerce_expense_receipts TO cj_m1_runtime
    USING (account_id IS NOT NULL AND account_id = nullif(current_setting('cj.message_scope', true), ''))
    WITH CHECK (
        account_id IS NOT NULL
        AND account_id = nullif(current_setting('cj.message_scope', true), '')
        AND erased_at IS NULL
        AND EXISTS (
            SELECT 1 FROM public.cj_commerce_orders o
            WHERE o.order_id = cj_commerce_expense_receipts.order_id
              AND o.user_id IS NOT NULL
              AND o.user_id = nullif(current_setting('cj.message_scope', true), '')
              AND public.cj_account_scope_current(o.user_id)
        )
    );
CREATE POLICY account_retired ON public.cj_commerce_expense_receipts AS RESTRICTIVE TO cj_m1_runtime
    USING (public.cj_account_scope_current(account_id))
    WITH CHECK (public.cj_account_scope_current(account_id));

GRANT SELECT ON public.cj_commerce_expense_receipts TO cj_m1_runtime;
GRANT INSERT (
    receipt_id, order_id, account_id, receipt_number, legal_entity, service_category,
    export_format, currency, gross_amount_minor, tax_amount_minor, redacted_summary,
    content_sha256, generated_at
) ON public.cj_commerce_expense_receipts TO cj_m1_runtime;

CREATE POLICY commerce_expense_receipts_cleanup_select ON public.cj_commerce_expense_receipts FOR SELECT TO cj_local_cleanup
    USING (
        (
            account_id = nullif(current_setting('cj.cleanup_scope', true), '')
            OR (account_id IS NULL AND erased_at IS NOT NULL)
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
CREATE POLICY commerce_expense_receipts_cleanup_delink ON public.cj_commerce_expense_receipts FOR UPDATE TO cj_local_cleanup
    USING (
        account_id IS NOT NULL
        AND account_id = nullif(current_setting('cj.cleanup_scope', true), '')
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
        account_id IS NULL
        AND redacted_summary = '{}'::jsonb
        AND erased_at IS NOT NULL
    );
GRANT SELECT ON public.cj_commerce_expense_receipts TO cj_local_cleanup;
GRANT UPDATE (account_id, redacted_summary, erased_at)
    ON public.cj_commerce_expense_receipts TO cj_local_cleanup;
