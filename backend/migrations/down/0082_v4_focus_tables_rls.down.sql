-- local runtime only: rollback of 0082_v4_focus_tables_rls (Build 109 Phase 1-A, Batch 1).
-- Refuses while any v4 dialogue episode, focus frame, decision slot, turn binding, or turn event row exists.
LOCK TABLE public.cj_turn_event,
           public.cj_turn_binding,
           public.cj_decision_slot,
           public.cj_focus_frame,
           public.cj_dialogue_episode
    IN ACCESS EXCLUSIVE MODE;

DO $$ BEGIN
    IF row_security_active('public.cj_turn_event')
       OR row_security_active('public.cj_turn_binding')
       OR row_security_active('public.cj_decision_slot')
       OR row_security_active('public.cj_focus_frame')
       OR row_security_active('public.cj_dialogue_episode')
       OR current_setting('transaction_isolation') NOT IN ('read committed', 'read uncommitted') THEN
        RAISE EXCEPTION '0082 down requires complete visibility and a fresh snapshot';
    END IF;
    IF EXISTS (SELECT 1 FROM public.cj_turn_event) THEN
        RAISE EXCEPTION 'v4_focus_tables_rls down refused: cj_turn_event rows exist';
    END IF;
    IF EXISTS (SELECT 1 FROM public.cj_turn_binding) THEN
        RAISE EXCEPTION 'v4_focus_tables_rls down refused: cj_turn_binding rows exist';
    END IF;
    IF EXISTS (SELECT 1 FROM public.cj_decision_slot) THEN
        RAISE EXCEPTION 'v4_focus_tables_rls down refused: cj_decision_slot rows exist';
    END IF;
    IF EXISTS (SELECT 1 FROM public.cj_focus_frame) THEN
        RAISE EXCEPTION 'v4_focus_tables_rls down refused: cj_focus_frame rows exist';
    END IF;
    IF EXISTS (SELECT 1 FROM public.cj_dialogue_episode) THEN
        RAISE EXCEPTION 'v4_focus_tables_rls down refused: cj_dialogue_episode rows exist';
    END IF;
END $$;

DROP TABLE public.cj_turn_event;
DROP TABLE public.cj_turn_binding;
DROP TABLE public.cj_decision_slot;
DROP TABLE public.cj_focus_frame;
DROP TABLE public.cj_dialogue_episode;
DROP FUNCTION public.cj_v4_turn_event_order();
DROP FUNCTION public.cj_v4_stamp_created_expires();
DROP FUNCTION public.cj_v4_stamp_opened_expires();
DROP FUNCTION public.cj_v4_runtime_write_barrier();
DROP FUNCTION public.cj_v4_focus_immutable();
DROP FUNCTION public.cj_v4_cleanup_account_delete_allowed(text);
DROP FUNCTION public.cj_v4_cleanup_step_active(text, text[]);
DROP FUNCTION public.cj_v4_cleanup_plan_matches(text, text[]);
DROP FUNCTION public.cj_v4_valid_focus_refs_json(jsonb);
DROP FUNCTION public.cj_v4_valid_legs_json(jsonb);
DROP FUNCTION public.cj_v4_is_1d_uuid_array(uuid[], integer);
DROP FUNCTION public.cj_v4_scope_matches(text);
DROP FUNCTION public.cj_v4_trip_scope_for(text);
