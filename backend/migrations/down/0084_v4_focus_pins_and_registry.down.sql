-- local runtime only: rollback of 0084_v4_focus_pins_and_registry (Build 109 Phase 1-A, Batch 3).
-- Refuses while a reconciled restore-fence pin row exists.
LOCK TABLE public.cj_v4_restore_fence_pin IN ACCESS EXCLUSIVE MODE;

DO $$ BEGIN
    IF row_security_active('public.cj_v4_restore_fence_pin')
       OR current_setting('transaction_isolation') NOT IN ('read committed', 'read uncommitted') THEN
        RAISE EXCEPTION '0084 down requires complete visibility and a fresh snapshot';
    END IF;
    IF EXISTS (SELECT 1 FROM public.cj_v4_restore_fence_pin) THEN
        RAISE EXCEPTION 'v4_focus_pins_and_registry down refused: cj_v4_restore_fence_pin row exists';
    END IF;
END $$;

DROP FUNCTION public.cj_v4_restore_fence_ready(text, integer);
DROP FUNCTION public.cj_v4_schema_contract_check();
REVOKE SELECT ON cj.deployment_identity FROM cj_local_cleanup;
REVOKE USAGE ON SCHEMA cj FROM cj_local_cleanup;
DROP TABLE public.cj_v4_restore_fence_pin;
