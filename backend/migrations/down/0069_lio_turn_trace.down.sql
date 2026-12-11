-- local runtime only: refuse to drop a trace table that still holds content (ADR-0007). Traces are de-identified but still about
-- travelers: let them expire (30 days) or erase them on purpose first; a rollback with rows left needs the operator.
LOCK TABLE public.cj_lio_turn_trace IN ACCESS EXCLUSIVE MODE;
DO $$ BEGIN
 IF EXISTS(SELECT 1 FROM public.cj_lio_turn_trace WHERE erased_at IS NULL) THEN
  RAISE EXCEPTION 'lio_turn_trace down refused: retained trace rows';
 END IF;
END $$;
DROP TABLE public.cj_lio_turn_trace;
DROP FUNCTION public.cj_lio_turn_trace_stamp();
