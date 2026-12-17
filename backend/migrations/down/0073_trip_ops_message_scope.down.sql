-- local runtime only: rollback of 0073. The 0068 CHECK cannot hold a standard account's MESSAGE scope, and a proposal is
-- the traveler's journey data: refuse while any such row exists, never rewrite or delete it. Turn the Lio trip write
-- path off first. ADD CONSTRAINT validates every row too, whatever row security shows the role running this.
LOCK TABLE public.cj_trip_ops_proposal IN ACCESS EXCLUSIVE MODE;
DO $$ BEGIN
 IF EXISTS(SELECT 1 FROM public.cj_trip_ops_proposal WHERE strpos(message_scope,'/')>0) THEN
  RAISE EXCEPTION 'trip_ops_message_scope down refused: retained private data';
 END IF;
END $$;
ALTER TABLE public.cj_trip_ops_proposal DROP CONSTRAINT cj_trip_ops_proposal_message_scope_check;
ALTER TABLE public.cj_trip_ops_proposal ADD CONSTRAINT cj_trip_ops_proposal_message_scope_check
 CHECK(message_scope ~ '^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$');
