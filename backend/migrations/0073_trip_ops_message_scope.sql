-- local runtime only: build 101 (Refs #2644, #2690). 0068 checks cj_trip_ops_proposal.message_scope with the pattern of
-- an opaque id, which has no '/'. A host MESSAGE scope is 'local:https://local.g2c.invalid:<subject>', so every standard
-- account's first Lio trip proposal ended in SQLSTATE 23514. This replaces that one CHECK with the same pattern plus '/'.
-- The first character and the 128 character limit are unchanged: the prefix is 32 characters and the longest subject the
-- host and Hong Kong configuration accept is 'm4-synthetic-' plus 80 characters, 125 in all.
-- No other column, constraint, grant, policy, trigger or row changes. ADD CONSTRAINT validates the existing rows.
ALTER TABLE public.cj_trip_ops_proposal DROP CONSTRAINT cj_trip_ops_proposal_message_scope_check;
ALTER TABLE public.cj_trip_ops_proposal ADD CONSTRAINT cj_trip_ops_proposal_message_scope_check
 CHECK(message_scope ~ '^[A-Za-z0-9][A-Za-z0-9_.:/-]{0,127}$');
