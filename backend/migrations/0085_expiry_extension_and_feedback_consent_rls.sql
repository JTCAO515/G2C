-- local runtime only: #3653 P0-FIX-2 (#A05 SRE-11 + #A01 P0-02).
-- 1. Raises the upper bound of cj_demo_invitation_shape from 2027-02-01 to 2027-05-01 00:00 Asia/Shanghai
--    (the same instant as authorization_deadlines.json "hk_demo"), preserving the 0063 pool-account shape verbatim.
-- 2. Closes the 0080 cj_ops_feedback_ro pre-consent gap without modifying applied 0080 in place:
--    - grants SELECT(changed_at) on public.cj_lio_chat_review_consent and SELECT(created_at) on
--      public.cj_lio_turn_trace to cj_ops_feedback_ro;
--    - replaces ops_feedback_ro_read on public.cj_lio_turn_trace so rows created before the account's
--      latest 'granted' changed_at are never visible through PostgreSQL RLS.
--    No new roles, no new tables, no SECURITY DEFINER functions; every table reference is schema-qualified.

ALTER TABLE public.cj_message_scope
 DROP CONSTRAINT cj_demo_invitation_shape,
 ADD CONSTRAINT cj_demo_invitation_shape CHECK (
    (demo_invite_digest IS NULL AND demo_invite_expires_at IS NULL AND demo_session_floor IS NULL
     AND demo_revoked_at IS NULL)
    OR (
      scope ~ '^local:https://local[.]g2c[.]invalid:m4-synthetic-demo-[a-z0-9]{12}$'
      AND (demo_invite_digest IS NULL OR demo_invite_digest ~ '^[a-f0-9]{64}$')
      AND demo_invite_expires_at IS NOT NULL AND demo_invite_expires_at <= '2027-05-01T00:00:00+08:00'::timestamptz
      AND demo_session_floor IS NOT NULL AND demo_session_floor>=0
    )
 );

GRANT SELECT(changed_at) ON public.cj_lio_chat_review_consent TO cj_ops_feedback_ro;
GRANT SELECT(created_at) ON public.cj_lio_turn_trace TO cj_ops_feedback_ro;

DROP POLICY ops_feedback_ro_read ON public.cj_lio_turn_trace;
CREATE POLICY ops_feedback_ro_read ON public.cj_lio_turn_trace FOR SELECT TO cj_ops_feedback_ro
 USING (
  expires_at > clock_timestamp()
  AND erased_at IS NULL
  AND EXISTS (
   SELECT 1
   FROM (
    SELECT c.state, c.changed_at
    FROM public.cj_lio_chat_review_consent AS c
    WHERE c.scope = cj_lio_turn_trace.scope
    ORDER BY c.seq DESC
    LIMIT 1
   ) AS latest
   WHERE latest.state = 'granted'
     AND latest.changed_at IS NOT NULL
     AND cj_lio_turn_trace.created_at >= latest.changed_at
  )
 );
