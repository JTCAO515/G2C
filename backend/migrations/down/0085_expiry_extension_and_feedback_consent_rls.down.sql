-- local runtime only: revert 0085 (no relations or rows removed).
-- Refuse while any invitation ends after 2027-02-01 00:00 Asia/Shanghai so no retained Demo row is rewritten.
LOCK TABLE public.cj_message_scope IN ACCESS EXCLUSIVE MODE;
DO $$ BEGIN
    IF EXISTS (SELECT 1 FROM public.cj_message_scope
               WHERE demo_invite_expires_at > '2027-02-01T00:00:00+08:00'::timestamptz) THEN
        RAISE EXCEPTION 'expiry_extension_and_feedback_consent_rls down refused: invitation ends after 2027-02-01';
    END IF;
END $$;

DROP POLICY ops_feedback_ro_read ON public.cj_lio_turn_trace;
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

REVOKE SELECT(created_at) ON public.cj_lio_turn_trace FROM cj_ops_feedback_ro;
REVOKE SELECT(changed_at) ON public.cj_lio_chat_review_consent FROM cj_ops_feedback_ro;

ALTER TABLE public.cj_message_scope
 DROP CONSTRAINT cj_demo_invitation_shape,
 ADD CONSTRAINT cj_demo_invitation_shape CHECK (
    (demo_invite_digest IS NULL AND demo_invite_expires_at IS NULL AND demo_session_floor IS NULL
     AND demo_revoked_at IS NULL)
    OR (
      scope ~ '^local:https://local[.]g2c[.]invalid:m4-synthetic-demo-[a-z0-9]{12}$'
      AND (demo_invite_digest IS NULL OR demo_invite_digest ~ '^[a-f0-9]{64}$')
      AND demo_invite_expires_at IS NOT NULL AND demo_invite_expires_at <= '2027-02-01T00:00:00+08:00'::timestamptz
      AND demo_session_floor IS NOT NULL AND demo_session_floor>=0
    )
 );
