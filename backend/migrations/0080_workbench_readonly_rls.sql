-- local runtime only: #3650 F1-3, least-privilege read-only RLS roles for JT Workbench 2.0 host sockets.
-- Follows the 0066_signin_admin.sql paradigm: NOINHERIT, NOBYPASSRLS, column-level SELECT only, zero table-level
-- grants, zero write privileges (no INSERT, UPDATE, DELETE or TRUNCATE), no SECURITY DEFINER functions, no new tables.
-- Hong Kong keeps both roles NOLOGIN (deploy/hk/schema.py HK_NOLOGIN_ROLES and deploy/hk/demo_schema.py
-- WORKBENCH_RO_ROLES) until JT provisions credentials and records a signed role-login marker.
--
-- 1. cj_ops_metrics_ro -> deploy/hk/ops_metrics_socket.py (OPS-METRICS.1, default off: CJ_OPS_METRICS_ENABLED).
--    * public.cj_signin_pool: (scope, state, bound_at), USING (true) — counts unbound/bound/retired and checks retired.
--    * public.cj_message_receipt: (scope, demo_question_day, demo_chip_free), USING (true) — non-PII daily usage counts.
--    * public.cj_lio_turn_trace: (scope, kind, name, created_at, input_tokens, output_tokens, cached_tokens),
--      USING (kind = 'model') — token aggregates only. NEVER grants input, output or meta. Blanked/expired rows stay
--      visible to keep 0069 token counts until the RUN receipt is deleted.
--    * public.cj_lio_chat_review_consent: (scope, seq, state), USING (true) — latest consent boolean only.
--      USING (true) is required so a later 'withdrawn' row overrides an earlier 'granted' row (ORDER BY seq DESC LIMIT 1).
--
-- 2. cj_ops_feedback_ro -> deploy/hk/ops_feedback_socket.py (OPS-FEEDBACK.1, default off: CJ_OPS_FEEDBACK_ENABLED).
--    * public.cj_feedback_action: (scope, operation, action_id, original_input, source_reference, submitted_at),
--      USING (true) — list_items(consent='all'|'unconsented'), detail()/export_* consent_required responses and
--      cleanup_expired() must inspect metadata of unconsented/expired rows. PostgreSQL RLS filters rows rather than
--      single columns, so original_input gating stays enforced by ops_feedback_socket.py (CASE WHEN c.state = 'granted'
--      AND f.submitted_at > cutoff plus fail-closed Python checks) without adding a SECURITY DEFINER view/function.
--    * public.cj_lio_chat_review_consent: (scope, seq, state, consent_text_version), USING (true) — MUST remain
--      USING (true) so a later 'withdrawn' row is never masked behind an earlier 'granted' row.
--    * public.cj_lio_turn_trace: (id, scope, run_id, kind, name, status, started_at, duration_ms, input_tokens,
--      output_tokens, input, output, expires_at, erased_at) — NEVER grants meta. RLS enforces both 0069 retention/
--      erasure bounds (expires_at > clock_timestamp() AND erased_at IS NULL) and 0070 separate consent directly in the
--      database (latest row by seq DESC for the exact scope must be 'granted'; missing or withdrawn fails closed).
--
-- 3. OPS-BILLING.1 (deploy/hk/ops_billing_socket.py) queries public.cj_iap_entitlement, which does not exist in
--    migrations 0001..0079. Intentionally omitted here: add a companion cj_ops_billing_ro role in the future Apple IAP
--    entitlement migration rather than creating a table or dangling role prematurely.

CREATE ROLE cj_ops_metrics_ro LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS;
GRANT USAGE ON SCHEMA public TO cj_ops_metrics_ro;

CREATE POLICY ops_metrics_ro_read ON public.cj_signin_pool FOR SELECT TO cj_ops_metrics_ro USING (true);
GRANT SELECT(scope,state,bound_at) ON public.cj_signin_pool TO cj_ops_metrics_ro;

CREATE POLICY ops_metrics_ro_read ON public.cj_message_receipt FOR SELECT TO cj_ops_metrics_ro USING (true);
GRANT SELECT(scope,demo_question_day,demo_chip_free) ON public.cj_message_receipt TO cj_ops_metrics_ro;

CREATE POLICY ops_metrics_ro_read ON public.cj_lio_turn_trace FOR SELECT TO cj_ops_metrics_ro
 USING (kind='model');
GRANT SELECT(scope,kind,name,created_at,input_tokens,output_tokens,cached_tokens) ON public.cj_lio_turn_trace TO cj_ops_metrics_ro;

CREATE POLICY ops_metrics_ro_read ON public.cj_lio_chat_review_consent FOR SELECT TO cj_ops_metrics_ro USING (true);
GRANT SELECT(scope,seq,state) ON public.cj_lio_chat_review_consent TO cj_ops_metrics_ro;

CREATE ROLE cj_ops_feedback_ro LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS;
GRANT USAGE ON SCHEMA public TO cj_ops_feedback_ro;

CREATE POLICY ops_feedback_ro_read ON public.cj_feedback_action FOR SELECT TO cj_ops_feedback_ro USING (true);
GRANT SELECT(scope,operation,action_id,original_input,source_reference,submitted_at) ON public.cj_feedback_action TO cj_ops_feedback_ro;

CREATE POLICY ops_feedback_ro_read ON public.cj_lio_chat_review_consent FOR SELECT TO cj_ops_feedback_ro USING (true);
GRANT SELECT(scope,seq,state,consent_text_version) ON public.cj_lio_chat_review_consent TO cj_ops_feedback_ro;

CREATE POLICY ops_feedback_ro_read ON public.cj_lio_turn_trace FOR SELECT TO cj_ops_feedback_ro
 USING (
  expires_at > clock_timestamp()
  AND erased_at IS NULL
  AND COALESCE(
   (SELECT c.state
    FROM public.cj_lio_chat_review_consent AS c
    WHERE c.scope = cj_lio_turn_trace.scope
    ORDER BY c.seq DESC
    LIMIT 1),
   'withdrawn'
  ) = 'granted'
 );
GRANT SELECT(id,scope,run_id,kind,name,status,started_at,duration_ms,input_tokens,output_tokens,input,output,expires_at,erased_at) ON public.cj_lio_turn_trace TO cj_ops_feedback_ro;
