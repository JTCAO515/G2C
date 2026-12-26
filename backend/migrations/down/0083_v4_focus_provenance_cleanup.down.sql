-- local runtime only: rollback of 0083_v4_focus_provenance_cleanup (Build 109 Phase 1-A, Batch 2).
-- Refuses while any registered v4 payload, revoked root, decision slot, or payload-linked turn event row exists.
LOCK TABLE public.cj_turn_event,
           public.cj_decision_slot,
           public.cj_v4_payload_registry,
           public.cj_v4_revoked_root
    IN ACCESS EXCLUSIVE MODE;

DO $$ BEGIN
    IF row_security_active('public.cj_turn_event')
       OR row_security_active('public.cj_decision_slot')
       OR row_security_active('public.cj_v4_payload_registry')
       OR row_security_active('public.cj_v4_revoked_root')
       OR current_setting('transaction_isolation') NOT IN ('read committed', 'read uncommitted') THEN
        RAISE EXCEPTION '0083 down requires complete visibility and a fresh snapshot';
    END IF;
    IF EXISTS (SELECT 1 FROM public.cj_v4_payload_registry) THEN
        RAISE EXCEPTION 'v4_focus_provenance_cleanup down refused: cj_v4_payload_registry rows exist';
    END IF;
    IF EXISTS (SELECT 1 FROM public.cj_v4_revoked_root) THEN
        RAISE EXCEPTION 'v4_focus_provenance_cleanup down refused: cj_v4_revoked_root rows exist';
    END IF;
    IF EXISTS (SELECT 1 FROM public.cj_decision_slot) THEN
        RAISE EXCEPTION 'v4_focus_provenance_cleanup down refused: cj_decision_slot rows exist';
    END IF;
    IF EXISTS (SELECT 1 FROM public.cj_turn_event WHERE payload_ref IS NOT NULL) THEN
        RAISE EXCEPTION 'v4_focus_provenance_cleanup down refused: cj_turn_event payload_ref rows exist';
    END IF;
END $$;

DROP POLICY cj_cleanup_memory_read ON public.cj_decision_slot;
DROP TRIGGER cj_v4_decision_slot_revocation_guard ON public.cj_decision_slot;
ALTER TABLE public.cj_turn_event DROP CONSTRAINT cj_turn_event_payload_ref_fkey;
ALTER TABLE public.cj_decision_slot DROP CONSTRAINT cj_decision_slot_item_ref_fkey;
DROP FUNCTION public.cj_v4_cleanup_purge_account(text);
DROP FUNCTION public.cj_v4_cleanup_erase_roots(text, uuid[], text);
DROP FUNCTION public.cj_v4_payload_visible(text, uuid);
DROP FUNCTION public.cj_v4_slot_visible(text, uuid[], uuid[], boolean);
DROP FUNCTION public.cj_v4_slot_visible_against(uuid[], uuid[], boolean, uuid[]);
DROP FUNCTION public.cj_v4_decision_slot_revocation_guard();
DROP TABLE public.cj_v4_payload_registry;
DROP TABLE public.cj_v4_revoked_root;
DROP FUNCTION public.cj_v4_payload_registry_guard();
DROP FUNCTION public.cj_v4_stamp_revoked_at();
DROP FUNCTION public.cj_v4_revoked_root_immutable();
