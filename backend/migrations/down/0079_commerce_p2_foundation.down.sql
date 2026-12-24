-- local runtime only: refuse rollback while any Wave C5 experience deposit, medication, or expense receipt row exists.
LOCK TABLE public.cj_commerce_expense_receipts,
           public.cj_commerce_bilingual_medications,
           public.cj_commerce_experience_deposits
    IN ACCESS EXCLUSIVE MODE;

DO $$ BEGIN
    IF row_security_active('public.cj_commerce_expense_receipts')
       OR row_security_active('public.cj_commerce_bilingual_medications')
       OR row_security_active('public.cj_commerce_experience_deposits')
       OR current_setting('transaction_isolation') NOT IN ('read committed', 'read uncommitted') THEN
        RAISE EXCEPTION '0079 down requires complete visibility and a fresh snapshot';
    END IF;
    IF EXISTS (SELECT 1 FROM public.cj_commerce_experience_deposits) THEN
        RAISE EXCEPTION 'commerce_p2_foundation down refused: cj_commerce_experience_deposits data exists';
    END IF;
    IF EXISTS (SELECT 1 FROM public.cj_commerce_bilingual_medications) THEN
        RAISE EXCEPTION 'commerce_p2_foundation down refused: cj_commerce_bilingual_medications data exists';
    END IF;
    IF EXISTS (SELECT 1 FROM public.cj_commerce_expense_receipts) THEN
        RAISE EXCEPTION 'commerce_p2_foundation down refused: cj_commerce_expense_receipts data exists';
    END IF;
END $$;

DROP TABLE public.cj_commerce_expense_receipts;
DROP TABLE public.cj_commerce_bilingual_medications;
DROP TABLE public.cj_commerce_experience_deposits;
DROP FUNCTION public.cj_commerce_expense_receipts_guard_erased();
DROP FUNCTION public.cj_commerce_experience_deposits_guard_redeem();
DROP FUNCTION public.cj_commerce_experience_deposits_guard_erased();
