-- local runtime only: refuse rollback while any commerce order, ledger entry, settlement batch or affiliate click exists.
LOCK TABLE public.cj_commerce_affiliate_clicks,
           public.cj_commerce_settlement_batches,
           public.cj_commerce_commission_ledger,
           public.cj_commerce_orders
    IN ACCESS EXCLUSIVE MODE;

DO $$ BEGIN
    IF row_security_active('public.cj_commerce_affiliate_clicks')
       OR row_security_active('public.cj_commerce_settlement_batches')
       OR row_security_active('public.cj_commerce_commission_ledger')
       OR row_security_active('public.cj_commerce_orders')
       OR current_setting('transaction_isolation') NOT IN ('read committed', 'read uncommitted') THEN
        RAISE EXCEPTION '0078 down requires complete visibility and a fresh snapshot';
    END IF;
    IF EXISTS (SELECT 1 FROM public.cj_commerce_orders) THEN
        RAISE EXCEPTION 'commerce_core down refused: cj_commerce_orders data exists';
    END IF;
    IF EXISTS (SELECT 1 FROM public.cj_commerce_commission_ledger) THEN
        RAISE EXCEPTION 'commerce_core down refused: cj_commerce_commission_ledger data exists';
    END IF;
    IF EXISTS (SELECT 1 FROM public.cj_commerce_settlement_batches) THEN
        RAISE EXCEPTION 'commerce_core down refused: cj_commerce_settlement_batches data exists';
    END IF;
    IF EXISTS (SELECT 1 FROM public.cj_commerce_affiliate_clicks) THEN
        RAISE EXCEPTION 'commerce_core down refused: cj_commerce_affiliate_clicks data exists';
    END IF;
END $$;

DROP TABLE public.cj_commerce_affiliate_clicks;
DROP TABLE public.cj_commerce_settlement_batches;
DROP TABLE public.cj_commerce_commission_ledger;
DROP TABLE public.cj_commerce_orders;
DROP FUNCTION public.cj_commerce_commission_check_adjustment_ref();
DROP FUNCTION public.cj_commerce_commission_append_only();
DROP FUNCTION public.cj_commerce_orders_guard_erased();
DROP FUNCTION public.cj_commerce_reject_truncate();
