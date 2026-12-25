-- local runtime only: revert 0080 read-only workbench RLS policies, column grants and roles (no relations or rows removed).
DROP POLICY ops_feedback_ro_read ON public.cj_lio_turn_trace;
REVOKE SELECT(id,scope,run_id,kind,name,status,started_at,duration_ms,input_tokens,output_tokens,input,output,expires_at,erased_at) ON public.cj_lio_turn_trace FROM cj_ops_feedback_ro;
DROP POLICY ops_feedback_ro_read ON public.cj_lio_chat_review_consent;
REVOKE SELECT(scope,seq,state,consent_text_version) ON public.cj_lio_chat_review_consent FROM cj_ops_feedback_ro;
DROP POLICY ops_feedback_ro_read ON public.cj_feedback_action;
REVOKE SELECT(scope,operation,action_id,original_input,source_reference,submitted_at) ON public.cj_feedback_action FROM cj_ops_feedback_ro;
REVOKE USAGE ON SCHEMA public FROM cj_ops_feedback_ro;
DROP ROLE cj_ops_feedback_ro;

DROP POLICY ops_metrics_ro_read ON public.cj_lio_chat_review_consent;
REVOKE SELECT(scope,seq,state) ON public.cj_lio_chat_review_consent FROM cj_ops_metrics_ro;
DROP POLICY ops_metrics_ro_read ON public.cj_lio_turn_trace;
REVOKE SELECT(scope,kind,name,created_at,input_tokens,output_tokens,cached_tokens) ON public.cj_lio_turn_trace FROM cj_ops_metrics_ro;
DROP POLICY ops_metrics_ro_read ON public.cj_message_receipt;
REVOKE SELECT(scope,demo_question_day,demo_chip_free) ON public.cj_message_receipt FROM cj_ops_metrics_ro;
DROP POLICY ops_metrics_ro_read ON public.cj_signin_pool;
REVOKE SELECT(scope,state,bound_at) ON public.cj_signin_pool FROM cj_ops_metrics_ro;
REVOKE USAGE ON SCHEMA public FROM cj_ops_metrics_ro;
DROP ROLE cj_ops_metrics_ro;
