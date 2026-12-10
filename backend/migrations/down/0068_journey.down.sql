-- #2644 rollback of 0068: refuse to drop journeys, wishes, operation proposals or the operations basis while
-- any row exists (they are the traveler's journey data and the audit trail of operation edits). Turn the
-- CJ_JOURNEY switch off first. Trip versions already committed by operations stay in cj_trip_record; the old
-- chain reads them as user writes. Existing tables are untouched.
LOCK TABLE public.cj_trip_ops_basis,public.cj_trip_ops_proposal,public.cj_journey_wish,public.cj_journey IN ACCESS EXCLUSIVE MODE;
DO $$ BEGIN
 IF EXISTS(SELECT 1 FROM public.cj_trip_ops_basis) OR EXISTS(SELECT 1 FROM public.cj_trip_ops_proposal)
    OR EXISTS(SELECT 1 FROM public.cj_journey_wish) OR EXISTS(SELECT 1 FROM public.cj_journey) THEN
  RAISE EXCEPTION 'journey down refused: retained private data';
 END IF;
END $$;
DROP TABLE public.cj_trip_ops_basis;
DROP TABLE public.cj_trip_ops_proposal;
DROP TABLE public.cj_journey_wish;
DROP TABLE public.cj_journey;
DROP FUNCTION public.cj_journey_append_only();
DROP FUNCTION public.cj_trip_ops_basis_order();
DROP FUNCTION public.cj_trip_ops_proposal_order();
DROP FUNCTION public.cj_journey_wish_order();
DROP FUNCTION public.cj_journey_order();
