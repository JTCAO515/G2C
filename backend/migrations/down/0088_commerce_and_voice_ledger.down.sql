-- local runtime only: refuse rollback while any 0088 commerce entitlement, coupon, promo ledger,
-- web checkout, voice wallet, voice ledger, voice lot, or voice session row exists.
DO $$ BEGIN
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
    IF pg_catalog.to_regclass('public.cj_commerce_web_checkouts') IS NOT NULL THEN
        LOCK TABLE public.cj_commerce_web_checkouts IN ACCESS EXCLUSIVE MODE;
    END IF;
    IF pg_catalog.to_regclass('public.cj_commerce_promo_ledger') IS NOT NULL THEN
        LOCK TABLE public.cj_commerce_promo_ledger IN ACCESS EXCLUSIVE MODE;
    END IF;
    IF pg_catalog.to_regclass('public.cj_commerce_coupons') IS NOT NULL THEN
        LOCK TABLE public.cj_commerce_coupons IN ACCESS EXCLUSIVE MODE;
    END IF;
    IF pg_catalog.to_regclass('public.cj_commerce_entitlements') IS NOT NULL THEN
        LOCK TABLE public.cj_commerce_entitlements IN ACCESS EXCLUSIVE MODE;
    END IF;

    IF pg_catalog.current_setting('transaction_isolation') NOT IN ('read committed', 'read uncommitted') THEN
        RAISE EXCEPTION '0088 down requires complete visibility and a fresh snapshot';
    END IF;

    IF pg_catalog.to_regclass('public.cj_voice_sessions') IS NOT NULL THEN
        IF pg_catalog.row_security_active('public.cj_voice_sessions') THEN
            RAISE EXCEPTION '0088 down requires complete visibility and a fresh snapshot';
        END IF;
        IF EXISTS (SELECT 1 FROM public.cj_voice_sessions) THEN
            RAISE EXCEPTION 'commerce_and_voice_ledger down refused: cj_voice_sessions data exists';
        END IF;
    END IF;

    IF pg_catalog.to_regclass('public.cj_voice_lots') IS NOT NULL THEN
        IF pg_catalog.row_security_active('public.cj_voice_lots') THEN
            RAISE EXCEPTION '0088 down requires complete visibility and a fresh snapshot';
        END IF;
        IF EXISTS (SELECT 1 FROM public.cj_voice_lots) THEN
            RAISE EXCEPTION 'commerce_and_voice_ledger down refused: cj_voice_lots data exists';
        END IF;
    END IF;

    IF pg_catalog.to_regclass('public.cj_voice_ledger') IS NOT NULL THEN
        IF pg_catalog.row_security_active('public.cj_voice_ledger') THEN
            RAISE EXCEPTION '0088 down requires complete visibility and a fresh snapshot';
        END IF;
        IF EXISTS (SELECT 1 FROM public.cj_voice_ledger) THEN
            RAISE EXCEPTION 'commerce_and_voice_ledger down refused: cj_voice_ledger data exists';
        END IF;
    END IF;

    IF pg_catalog.to_regclass('public.cj_voice_wallets') IS NOT NULL THEN
        IF pg_catalog.row_security_active('public.cj_voice_wallets') THEN
            RAISE EXCEPTION '0088 down requires complete visibility and a fresh snapshot';
        END IF;
        IF EXISTS (SELECT 1 FROM public.cj_voice_wallets) THEN
            RAISE EXCEPTION 'commerce_and_voice_ledger down refused: cj_voice_wallets data exists';
        END IF;
    END IF;

    IF pg_catalog.to_regclass('public.cj_commerce_web_checkouts') IS NOT NULL THEN
        IF pg_catalog.row_security_active('public.cj_commerce_web_checkouts') THEN
            RAISE EXCEPTION '0088 down requires complete visibility and a fresh snapshot';
        END IF;
        IF EXISTS (SELECT 1 FROM public.cj_commerce_web_checkouts) THEN
            RAISE EXCEPTION 'commerce_and_voice_ledger down refused: cj_commerce_web_checkouts data exists';
        END IF;
    END IF;

    IF pg_catalog.to_regclass('public.cj_commerce_promo_ledger') IS NOT NULL THEN
        IF pg_catalog.row_security_active('public.cj_commerce_promo_ledger') THEN
            RAISE EXCEPTION '0088 down requires complete visibility and a fresh snapshot';
        END IF;
        IF EXISTS (SELECT 1 FROM public.cj_commerce_promo_ledger) THEN
            RAISE EXCEPTION 'commerce_and_voice_ledger down refused: cj_commerce_promo_ledger data exists';
        END IF;
    END IF;

    IF pg_catalog.to_regclass('public.cj_commerce_coupons') IS NOT NULL THEN
        IF pg_catalog.row_security_active('public.cj_commerce_coupons') THEN
            RAISE EXCEPTION '0088 down requires complete visibility and a fresh snapshot';
        END IF;
        IF EXISTS (SELECT 1 FROM public.cj_commerce_coupons) THEN
            RAISE EXCEPTION 'commerce_and_voice_ledger down refused: cj_commerce_coupons data exists';
        END IF;
    END IF;

    IF pg_catalog.to_regclass('public.cj_commerce_entitlements') IS NOT NULL THEN
        IF pg_catalog.row_security_active('public.cj_commerce_entitlements') THEN
            RAISE EXCEPTION '0088 down requires complete visibility and a fresh snapshot';
        END IF;
        IF EXISTS (SELECT 1 FROM public.cj_commerce_entitlements) THEN
            RAISE EXCEPTION 'commerce_and_voice_ledger down refused: cj_commerce_entitlements data exists';
        END IF;
    END IF;
END $$;

DROP TABLE IF EXISTS public.cj_voice_sessions;
DROP TABLE IF EXISTS public.cj_voice_lots;
DROP TABLE IF EXISTS public.cj_voice_ledger;
DROP TABLE IF EXISTS public.cj_voice_wallets;
DROP TABLE IF EXISTS public.cj_commerce_web_checkouts;
DROP TABLE IF EXISTS public.cj_commerce_promo_ledger;
DROP TABLE IF EXISTS public.cj_commerce_coupons;
DROP TABLE IF EXISTS public.cj_commerce_entitlements;

DROP FUNCTION IF EXISTS public.cj_voice_sessions_guard_update();
DROP FUNCTION IF EXISTS public.cj_voice_lots_guard_update();
DROP FUNCTION IF EXISTS public.cj_voice_ledger_check_reversal();
DROP FUNCTION IF EXISTS public.cj_voice_ledger_append_only();
DROP FUNCTION IF EXISTS public.cj_voice_wallets_guard_update();
DROP FUNCTION IF EXISTS public.cj_commerce_web_checkouts_guard_update();
DROP FUNCTION IF EXISTS public.cj_commerce_promo_ledger_check_reversal();
DROP FUNCTION IF EXISTS public.cj_commerce_promo_ledger_append_only();
DROP FUNCTION IF EXISTS public.cj_commerce_coupons_guard_update();
DROP FUNCTION IF EXISTS public.cj_commerce_entitlements_guard_update();
DROP FUNCTION IF EXISTS public.cj_b115_reject_truncate();
