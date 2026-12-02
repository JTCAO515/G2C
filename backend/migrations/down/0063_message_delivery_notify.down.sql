-- Remove the 0063 wake-up notification; no data is involved.
DROP TRIGGER message_delivery_notify ON public.cj_message_delivery;
DROP FUNCTION public.cj_message_delivery_notify();
