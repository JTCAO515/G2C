-- local runtime only: Demo invitation end extended from 2027-01-01 to the date JT approves (PLACEHOLDER 2027-07-01
-- 00:00 Asia/Shanghai until JT decides; the same instant as authorization_deadlines.json "hk_demo"). Only the upper
-- bound of cj_demo_invitation_shape changes; every other part of the constraint is the 0049 text. A looser bound
-- accepts every row 0049 accepted, so no row is rewritten. The expiry comparisons in 0052 and 0059 are against
-- clock_timestamp() (is the invitation still active now), not against a date, and need no change.
ALTER TABLE public.cj_message_scope
 DROP CONSTRAINT cj_demo_invitation_shape,
 ADD CONSTRAINT cj_demo_invitation_shape CHECK (
    (demo_invite_digest IS NULL AND demo_invite_expires_at IS NULL AND demo_session_floor IS NULL
     AND demo_revoked_at IS NULL)
    OR (
      scope ~ '^local:https://local[.]g2c[.]invalid:m4-synthetic-demo-[a-z0-9]{12}$'
      AND demo_invite_digest IS NOT NULL AND demo_invite_digest ~ '^[a-f0-9]{64}$'
      AND demo_invite_expires_at IS NOT NULL AND demo_invite_expires_at <= '2027-07-01T00:00:00+08:00'::timestamptz
      AND demo_session_floor IS NOT NULL AND demo_session_floor>=0
    )
 );
