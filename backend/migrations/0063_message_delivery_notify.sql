-- #2239: wake an idle worker when a message delivery is inserted (the worker LISTENs on cj_message_delivery).
-- The payload is empty: no scope, message, run or user content leaves the transaction, and the worker never
-- reads it; it still scans each invited scope under that scope's own RLS role. Statement-level, so one INSERT
-- statement sends one notification; PostgreSQL delivers it only at COMMIT (never for a rolled-back insert)
-- and folds identical notifications of one transaction into one. No table, row, grant or RLS policy changes.
CREATE FUNCTION public.cj_message_delivery_notify() RETURNS trigger LANGUAGE plpgsql
 SET search_path = pg_catalog AS $$
BEGIN
    PERFORM pg_notify('cj_message_delivery', '');
    RETURN NULL;
END
$$;
REVOKE ALL ON FUNCTION public.cj_message_delivery_notify() FROM PUBLIC;
CREATE TRIGGER message_delivery_notify AFTER INSERT ON public.cj_message_delivery
 FOR EACH STATEMENT EXECUTE FUNCTION public.cj_message_delivery_notify();
