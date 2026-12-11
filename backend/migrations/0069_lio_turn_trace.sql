-- local runtime only: #2646 (build 100, E-1), the per-RUN trace of what Lio sent to and got back from each
-- registered exit (model, tool, memory call) plus code-side checks, so one traveler turn can be read back whole.
-- Contents are de-identified by cj_trace.redact BEFORE the insert (e-mail, phone, ID/passport numbers, exact
-- coordinates, health and religion clauses, secrets, private trip fields): this table never receives the raw bytes.
-- Written only while CJ_LIO_TRACE=1 names the account (cj_trace.recorder); absent or 0 writes nothing.
--
-- Erasure: rows cascade from the RUN's cj_message_receipt (scope, run_id), which the existing business/message
-- account hook deletes. The runtime holds no DELETE (no table grants it one): it can only blank the content columns
-- (input, output, meta) of its own account's rows (cj_trace.erase_scope) and the database stamps erased_at.
-- Retention: the database stamps created_at and expires_at = created_at + 30 days (never the writer's clock);
-- the worker blanks the content of expired rows of any account (cj_trace.purge, hourly). A blanked row keeps ids,
-- names, status, timing and token counts until its RUN receipt goes. The runtime role can INSERT, can SELECT only
-- id, scope, expires_at and erased_at (enough to blank), never the content columns.
-- Reading is by the operator (the cluster superuser, like deploy/hk/memory_sensitive_count) inside a READ ONLY
-- transaction that shows unexpired, unerased rows only (cj_trace.view); no new role. No TRUNCATE for anyone, no
-- UPDATE other than that blanking; no SECURITY DEFINER.
CREATE TABLE public.cj_lio_turn_trace (
 id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 scope text NOT NULL,
 run_id text NOT NULL,
 conversation_id text NOT NULL CHECK(octet_length(conversation_id) BETWEEN 1 AND 256),
 message_id text NOT NULL CHECK(octet_length(message_id) BETWEEN 1 AND 256),
 -- 'old' = the existing Lio chain, 'new' = the build-100 chain (M line), by registration id.
 chain text NOT NULL CHECK(chain IN ('old','new')),
 kind text NOT NULL CHECK(kind IN ('model','tool','memory','check','note')),
 name text NOT NULL CHECK(name ~ '^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$'),
 attempt_id text CHECK(attempt_id IS NULL OR (length(attempt_id)<=256 AND attempt_id ~ '^[A-Za-z0-9._:-]+$')),
 status text NOT NULL CHECK(status ~ '^[a-z][a-z_]{0,31}(:[A-Za-z][A-Za-z0-9_]{0,63})?$'),
 -- Writer's wall clock when the call began (ordering inside a RUN); retention never reads it.
 started_at timestamptz NOT NULL,
 duration_ms integer CHECK(duration_ms IS NULL OR duration_ms BETWEEN 0 AND 3600000),
 -- Token counts of a model call as the supplier reported them (input, output, cache hits within input, thinking
 -- within output); NULL when not known. Written by whoever reads the supplier's usage (#2687 for the new chain).
 input_tokens integer CHECK(input_tokens IS NULL OR input_tokens BETWEEN 0 AND 100000000),
 output_tokens integer CHECK(output_tokens IS NULL OR output_tokens BETWEEN 0 AND 100000000),
 cached_tokens integer CHECK(cached_tokens IS NULL OR cached_tokens BETWEEN 0 AND 100000000),
 reasoning_tokens integer CHECK(reasoning_tokens IS NULL OR reasoning_tokens BETWEEN 0 AND 100000000),
 input jsonb NOT NULL CHECK(octet_length(input::text)<=2097152),
 output jsonb CHECK(output IS NULL OR octet_length(output::text)<=2097152),
 meta jsonb NOT NULL CHECK(jsonb_typeof(meta)='object' AND octet_length(meta::text)<=16384),
 redaction text NOT NULL CHECK(redaction ~ '^lio-trace-redact\.[0-9]{1,4}$'),
 created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 expires_at timestamptz NOT NULL DEFAULT clock_timestamp() + interval '30 days',
 -- Set by the database when the content was blanked (erasure or expiry); never written by the caller.
 erased_at timestamptz,
 CHECK(erased_at IS NULL OR (input='{}'::jsonb AND output IS NULL AND meta='{}'::jsonb)),
 CHECK(expires_at = created_at + interval '30 days'),
 FOREIGN KEY(scope,run_id) REFERENCES public.cj_message_receipt(scope,run_id) ON DELETE CASCADE
);
CREATE INDEX cj_lio_turn_trace_run ON public.cj_lio_turn_trace(scope,run_id,started_at,id);
CREATE INDEX cj_lio_turn_trace_expiry ON public.cj_lio_turn_trace(expires_at) WHERE erased_at IS NULL;
CREATE INDEX cj_lio_turn_trace_recent ON public.cj_lio_turn_trace(created_at);
ALTER TABLE public.cj_lio_turn_trace ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.cj_lio_turn_trace FORCE ROW LEVEL SECURITY;
REVOKE ALL ON public.cj_lio_turn_trace FROM PUBLIC;

-- Runtime: insert only for the bound, not-retired account; see and blank its own rows or any expired row
-- (column grants keep the content unreadable either way).
CREATE POLICY lio_trace_runtime_insert ON public.cj_lio_turn_trace FOR INSERT TO cj_m1_runtime
 WITH CHECK(scope=nullif(current_setting('cj.message_scope',true),''));
CREATE POLICY lio_trace_runtime_select ON public.cj_lio_turn_trace FOR SELECT TO cj_m1_runtime
 USING(scope=nullif(current_setting('cj.message_scope',true),'') OR expires_at<clock_timestamp());
CREATE POLICY lio_trace_runtime_update ON public.cj_lio_turn_trace FOR UPDATE TO cj_m1_runtime
 USING(scope=nullif(current_setting('cj.message_scope',true),'') OR expires_at<clock_timestamp())
 WITH CHECK(scope=nullif(current_setting('cj.message_scope',true),'') OR expires_at<clock_timestamp());
CREATE POLICY account_retired ON public.cj_lio_turn_trace AS RESTRICTIVE FOR INSERT TO cj_m1_runtime
 WITH CHECK(public.cj_account_scope_current(scope));
GRANT INSERT(scope,run_id,conversation_id,message_id,chain,kind,name,attempt_id,status,started_at,duration_ms,
             input_tokens,output_tokens,cached_tokens,reasoning_tokens,input,output,meta,redaction) ON public.cj_lio_turn_trace TO cj_m1_runtime;
GRANT SELECT(id,scope,expires_at,erased_at),UPDATE(input,output,meta) ON public.cj_lio_turn_trace TO cj_m1_runtime;

-- created_at/expires_at/erased_at are the database's; for every role the only UPDATE is blanking the content, once,
-- and TRUNCATE is refused.
CREATE FUNCTION public.cj_lio_turn_trace_stamp() RETURNS trigger
 LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,pg_temp AS $$
BEGIN
    IF TG_OP='INSERT' THEN
        NEW.created_at := clock_timestamp();
        NEW.expires_at := NEW.created_at + interval '30 days';
        NEW.erased_at := NULL;
        RETURN NEW;
    END IF;
    IF TG_OP='UPDATE' THEN
        IF OLD.erased_at IS NULL AND NEW.input='{}'::jsonb AND NEW.output IS NULL AND NEW.meta='{}'::jsonb
           AND to_jsonb(NEW)-'{input,output,meta,erased_at}'::text[] = to_jsonb(OLD)-'{input,output,meta,erased_at}'::text[] THEN
            NEW.erased_at := clock_timestamp();
            RETURN NEW;
        END IF;
    END IF;
    RAISE EXCEPTION USING ERRCODE='42501', MESSAGE='lio turn trace rows are never changed';
END;
$$;
REVOKE EXECUTE ON FUNCTION public.cj_lio_turn_trace_stamp() FROM PUBLIC;
CREATE TRIGGER cj_lio_turn_trace_stamp BEFORE INSERT OR UPDATE ON public.cj_lio_turn_trace
 FOR EACH ROW EXECUTE FUNCTION public.cj_lio_turn_trace_stamp();
CREATE TRIGGER cj_lio_turn_trace_no_truncate BEFORE TRUNCATE ON public.cj_lio_turn_trace
 FOR EACH STATEMENT EXECUTE FUNCTION public.cj_lio_turn_trace_stamp();
