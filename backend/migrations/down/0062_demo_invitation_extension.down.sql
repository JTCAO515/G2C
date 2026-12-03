-- Restore the 0049 bound (2027-01-01 00:00 Asia/Shanghai). Refuse while any invitation ends later, so no
-- retained Demo invitation is rewritten or silently shortened.
LOCK TABLE public.cj_message_scope IN ACCESS EXCLUSIVE MODE;
DO $$ BEGIN
    IF EXISTS (SELECT 1 FROM public.cj_message_scope
               WHERE demo_invite_expires_at > '2027-01-01T00:00:00+08:00'::timestamptz) THEN
        RAISE EXCEPTION 'demo_invitation_extension down refused: invitation ends after 2027-01-01';
    END IF;
END $$;
ALTER TABLE public.cj_message_scope
 DROP CONSTRAINT cj_demo_invitation_shape,
 ADD CONSTRAINT cj_demo_invitation_shape CHECK (
    (demo_invite_digest IS NULL AND demo_invite_expires_at IS NULL AND demo_session_floor IS NULL
     AND demo_revoked_at IS NULL)
    OR (
      scope ~ '^local:https://local[.]g2c[.]invalid:m4-synthetic-demo-[a-z0-9]{12}$'
      AND demo_invite_digest IS NOT NULL AND demo_invite_digest ~ '^[a-f0-9]{64}$'
      AND demo_invite_expires_at IS NOT NULL AND demo_invite_expires_at <= '2027-01-01T00:00:00+08:00'::timestamptz
      AND demo_session_floor IS NOT NULL AND demo_session_floor>=0
    )
 );
