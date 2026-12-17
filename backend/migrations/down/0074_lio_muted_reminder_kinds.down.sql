-- local runtime only: rollback refuses while any message still holds turned-off reminder kinds; it never erases them.
-- To go down with such rows, turn CJ_LIO_MUTED_REMINDERS off first and get an operator decision for those values.
-- Serialize the check and DROP with admissions already in flight. The DDL needs this lock anyway.
LOCK TABLE public.cj_message_receipt IN ACCESS EXCLUSIVE MODE;
DO $$ BEGIN
    -- A table owner subject to FORCE RLS or a transaction retaining an older snapshot
    -- can miss committed receipts even while holding the ACCESS EXCLUSIVE lock.
    IF row_security_active('public.cj_message_receipt') OR
       current_setting('transaction_isolation') NOT IN ('read committed', 'read uncommitted') THEN
        RAISE EXCEPTION '0074 down requires complete visibility and a fresh snapshot';
    END IF;
    IF EXISTS (SELECT 1 FROM public.cj_message_receipt WHERE lio_muted_reminder_kinds IS NOT NULL) THEN
        RAISE EXCEPTION 'Lio muted reminder kinds must be preserved';
    END IF;
END $$;
DROP TRIGGER cj_lio_muted_reminder_kinds_immutable ON public.cj_message_receipt;
DROP FUNCTION public.cj_lio_muted_reminder_kinds_guard();
ALTER TABLE public.cj_message_receipt DROP CONSTRAINT cj_lio_muted_reminder_kinds,
    DROP COLUMN lio_muted_reminder_kinds;
