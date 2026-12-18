-- local runtime only: #2852, the kinds of reminder a traveler had turned off when they sent a Lio message
-- (contracts/message/LIO-MUTED-REMINDERS-V1.md). One nullable column on the message's own receipt row: NULL for every
-- existing row and for every message sent without the header or with CJ_LIO_MUTED_REMINDERS off. Only words from the
-- closed list, at most eight, set by the INSERT and never changed. Same RLS, grants and cascade as the row it is on:
-- no new table, role, policy, grant or cleanup path.
ALTER TABLE public.cj_message_receipt ADD COLUMN lio_muted_reminder_kinds text[];
ALTER TABLE public.cj_message_receipt ADD CONSTRAINT cj_lio_muted_reminder_kinds CHECK (
    lio_muted_reminder_kinds IS NULL
    OR (array_ndims(lio_muted_reminder_kinds)=1
        AND cardinality(lio_muted_reminder_kinds) BETWEEN 1 AND 8
        AND array_position(lio_muted_reminder_kinds,NULL) IS NULL
        AND lio_muted_reminder_kinds <@ ARRAY['booking_release','closed_day','last_service','weather_alert','visa_stay','flight_change','train_check','leave']::text[]
        AND demo_dialogue_input_sha256 IS NOT NULL
        AND demo_dialogue_protocol IS NOT DISTINCT FROM 'LIO-message.1'));

CREATE FUNCTION public.cj_lio_muted_reminder_kinds_guard() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public AS $$
BEGIN
    IF NEW.lio_muted_reminder_kinds IS DISTINCT FROM OLD.lio_muted_reminder_kinds THEN
        RAISE EXCEPTION 'immutable Lio muted reminder kinds';
    END IF;
    RETURN NEW;
END $$;
REVOKE ALL ON FUNCTION public.cj_lio_muted_reminder_kinds_guard() FROM PUBLIC;
CREATE TRIGGER cj_lio_muted_reminder_kinds_immutable
    BEFORE UPDATE OF lio_muted_reminder_kinds ON public.cj_message_receipt
    FOR EACH ROW EXECUTE FUNCTION public.cj_lio_muted_reminder_kinds_guard();
