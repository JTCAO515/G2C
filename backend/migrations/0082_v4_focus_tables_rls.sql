-- local runtime only: Build 109 (G2C v4 Focus-First Architecture, Phase 1-A, Batch 1).
-- Flat-closure 5-table core schema with strict constraints, indexes, immutability triggers,
-- MVCC write-skew barrier triggers, DB clock enforcement, double-GUC (cj.message_scope +
-- cj.trip_scope) ENABLE + FORCE ROW LEVEL SECURITY, account_retired RESTRICTIVE policy,
-- frozen-plan & step-digest & account-fence bound cleanup policies, and least-privilege grants.
--
-- Tables:
--   1. public.cj_dialogue_episode  (task boundary; optional journey_id except kind='plan')
--   2. public.cj_focus_frame       (immutable view-revisioned focus frame; nullable memory_epoch)
--   3. public.cj_decision_slot     (immutable rendered list slot with item/rank root closures;
--                                   runtime SELECT/INSERT only so deleting slot 1 never renumbers 2)
--   4. public.cj_turn_binding      (idempotent request_id + 32-byte HMAC + 1:1 run_ref binding)
--   5. public.cj_turn_event        (contiguous event log with single-terminal partial unique index)
--
-- No SECURITY DEFINER, no new role, no changes to existing tables or policies.

CREATE FUNCTION public.cj_v4_trip_scope_for(p_message_scope text) RETURNS text
 LANGUAGE sql IMMUTABLE STRICT SECURITY INVOKER SET search_path = '' AS $$
 SELECT 't' || pg_catalog.substr(
     pg_catalog.encode(
         pg_catalog.sha256(pg_catalog.convert_to(p_message_scope, 'UTF8')),
         'hex'
     ),
     1,
     40
 )
$$;
REVOKE ALL ON FUNCTION public.cj_v4_trip_scope_for(text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.cj_v4_trip_scope_for(text) TO cj_m1_runtime, cj_local_cleanup;

-- Double-GUC scope verification: requires BOTH cj.message_scope and cj.trip_scope to be bound
-- and cryptographically consistent (trip_scope_for(message_scope) = trip_scope = p_scope).
CREATE FUNCTION public.cj_v4_scope_matches(p_scope text) RETURNS boolean
 LANGUAGE sql STABLE SECURITY INVOKER SET search_path = '' AS $$
 SELECT coalesce(
     p_scope IS NOT NULL
     AND p_scope = nullif(pg_catalog.current_setting('cj.trip_scope', true), '')
     AND nullif(pg_catalog.current_setting('cj.message_scope', true), '') IS NOT NULL
     AND p_scope = public.cj_v4_trip_scope_for(
         nullif(pg_catalog.current_setting('cj.message_scope', true), '')
     ),
     FALSE
 )
$$;
REVOKE ALL ON FUNCTION public.cj_v4_scope_matches(text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.cj_v4_scope_matches(text) TO cj_m1_runtime;

-- Multi-dimensional-safe 1-D uuid[] validator (avoids 0A000 FeatureNotSupported in array_position).
CREATE FUNCTION public.cj_v4_is_1d_uuid_array(
    p_arr uuid[],
    p_max_len integer DEFAULT 1024
) RETURNS boolean
 LANGUAGE sql IMMUTABLE SECURITY INVOKER SET search_path = '' AS $$
 SELECT CASE
     WHEN p_arr IS NULL OR p_max_len IS NULL OR p_max_len < 0 THEN FALSE
     WHEN pg_catalog.array_ndims(p_arr) IS NULL THEN TRUE
     WHEN pg_catalog.array_ndims(p_arr) <> 1 THEN FALSE
     WHEN pg_catalog.array_length(p_arr, 1) > p_max_len THEN FALSE
     WHEN pg_catalog.array_position(p_arr, NULL::uuid) IS NOT NULL THEN FALSE
     ELSE TRUE
 END
$$;
REVOKE ALL ON FUNCTION public.cj_v4_is_1d_uuid_array(uuid[], integer) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.cj_v4_is_1d_uuid_array(uuid[], integer) TO cj_m1_runtime, cj_local_cleanup;

-- Validates ordered legs_json array: [{leg_no: 1..N, city_key: '^[A-Z0-9_-]{1,32}$'}, ...].
-- Supports empty array (help/clarify), multi-city, and repeat return visits; rejects extra keys or prose.
CREATE FUNCTION public.cj_v4_valid_legs_json(p_legs jsonb) RETURNS boolean
 LANGUAGE plpgsql IMMUTABLE STRICT SECURITY INVOKER SET search_path = '' AS $$
DECLARE
    v_len integer;
    v_idx integer;
    v_elem jsonb;
    v_key_count integer;
    v_leg_text text;
    v_city text;
BEGIN
    IF pg_catalog.jsonb_typeof(p_legs) <> 'array' THEN
        RETURN FALSE;
    END IF;
    IF pg_catalog.octet_length(p_legs::text) > 4096 THEN
        RETURN FALSE;
    END IF;
    v_len := pg_catalog.jsonb_array_length(p_legs);
    IF v_len < 0 OR v_len > 16 THEN
        RETURN FALSE;
    END IF;
    FOR v_idx IN 1..v_len LOOP
        v_elem := p_legs -> (v_idx - 1);
        IF pg_catalog.jsonb_typeof(v_elem) <> 'object' THEN
            RETURN FALSE;
        END IF;
        SELECT pg_catalog.count(*)::integer
          INTO v_key_count
          FROM pg_catalog.jsonb_object_keys(v_elem);
        IF v_key_count <> 2 OR NOT (v_elem ? 'leg_no' AND v_elem ? 'city_key') THEN
            RETURN FALSE;
        END IF;
        IF pg_catalog.jsonb_typeof(v_elem -> 'leg_no') <> 'number' THEN
            RETURN FALSE;
        END IF;
        v_leg_text := v_elem ->> 'leg_no';
        IF v_leg_text IS NULL OR v_leg_text !~ '^[1-9][0-9]{0,2}$' OR v_leg_text::integer <> v_idx THEN
            RETURN FALSE;
        END IF;
        IF pg_catalog.jsonb_typeof(v_elem -> 'city_key') <> 'string' THEN
            RETURN FALSE;
        END IF;
        v_city := v_elem ->> 'city_key';
        IF v_city IS NULL OR v_city !~ '^[A-Z0-9_-]{1,32}$' THEN
            RETURN FALSE;
        END IF;
    END LOOP;
    RETURN TRUE;
END;
$$;
REVOKE ALL ON FUNCTION public.cj_v4_valid_legs_json(jsonb) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.cj_v4_valid_legs_json(jsonb) TO cj_m1_runtime, cj_local_cleanup;

-- Validates focus_refs_json: closed top-level keys (subject, selection, list, pace, route),
-- bounded to 2048 bytes, containing only opaque handle tokens (never raw chat, POI, OCR, or allergy text).
CREATE FUNCTION public.cj_v4_valid_focus_refs_json(p_refs jsonb) RETURNS boolean
 LANGUAGE plpgsql IMMUTABLE STRICT SECURITY INVOKER SET search_path = '' AS $$
DECLARE
    v_key text;
    v_val jsonb;
    v_type text;
    v_sub_key text;
    v_sub_val jsonb;
    v_sub_type text;
    v_sub_count integer;
    v_elem jsonb;
    v_elem_text text;
    v_arr_len integer;
BEGIN
    IF pg_catalog.jsonb_typeof(p_refs) <> 'object' THEN
        RETURN FALSE;
    END IF;
    IF pg_catalog.octet_length(p_refs::text) > 2048 THEN
        RETURN FALSE;
    END IF;
    FOR v_key, v_val IN SELECT key, value FROM pg_catalog.jsonb_each(p_refs) LOOP
        IF v_key NOT IN ('subject', 'selection', 'list', 'pace', 'route') THEN
            RETURN FALSE;
        END IF;
        v_type := pg_catalog.jsonb_typeof(v_val);
        IF v_type = 'null' THEN
            CONTINUE;
        ELSIF v_type = 'string' THEN
            v_elem_text := v_val #>> '{}';
            IF v_elem_text IS NULL OR v_elem_text !~ '^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$' THEN
                RETURN FALSE;
            END IF;
        ELSIF v_type = 'array' THEN
            v_arr_len := pg_catalog.jsonb_array_length(v_val);
            IF v_arr_len > 16 THEN
                RETURN FALSE;
            END IF;
            FOR v_elem IN SELECT value FROM pg_catalog.jsonb_array_elements(v_val) LOOP
                IF pg_catalog.jsonb_typeof(v_elem) <> 'string' THEN
                    RETURN FALSE;
                END IF;
                v_elem_text := v_elem #>> '{}';
                IF v_elem_text IS NULL OR v_elem_text !~ '^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$' THEN
                    RETURN FALSE;
                END IF;
            END LOOP;
        ELSIF v_type = 'object' THEN
            v_sub_count := 0;
            FOR v_sub_key, v_sub_val IN SELECT key, value FROM pg_catalog.jsonb_each(v_val) LOOP
                v_sub_count := v_sub_count + 1;
                IF v_sub_count > 8 OR v_sub_key !~ '^[a-z][a-z0-9_]{0,31}$' THEN
                    RETURN FALSE;
                END IF;
                v_sub_type := pg_catalog.jsonb_typeof(v_sub_val);
                IF v_sub_type = 'null' OR v_sub_type = 'boolean' THEN
                    CONTINUE;
                ELSIF v_sub_type = 'number' THEN
                    IF (v_sub_val #>> '{}') !~ '^-?[0-9]{1,18}$' THEN
                        RETURN FALSE;
                    END IF;
                ELSIF v_sub_type = 'string' THEN
                    v_elem_text := v_sub_val #>> '{}';
                    IF v_elem_text IS NULL OR v_elem_text !~ '^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$' THEN
                        RETURN FALSE;
                    END IF;
                ELSIF v_sub_type = 'array' THEN
                    v_arr_len := pg_catalog.jsonb_array_length(v_sub_val);
                    IF v_arr_len > 16 THEN
                        RETURN FALSE;
                    END IF;
                    FOR v_elem IN SELECT value FROM pg_catalog.jsonb_array_elements(v_sub_val) LOOP
                        IF pg_catalog.jsonb_typeof(v_elem) <> 'string' THEN
                            RETURN FALSE;
                        END IF;
                        v_elem_text := v_elem #>> '{}';
                        IF v_elem_text IS NULL OR v_elem_text !~ '^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$' THEN
                            RETURN FALSE;
                        END IF;
                    END LOOP;
                ELSE
                    RETURN FALSE;
                END IF;
            END LOOP;
        ELSE
            RETURN FALSE;
        END IF;
    END LOOP;
    RETURN TRUE;
END;
$$;
REVOKE ALL ON FUNCTION public.cj_v4_valid_focus_refs_json(jsonb) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.cj_v4_valid_focus_refs_json(jsonb) TO cj_m1_runtime, cj_local_cleanup;

-- Cleanup authorization helpers aligned with 0041/0044:
-- Bind cj_local_cleanup access cryptographically to the frozen plan_bytes domain_scope for
-- 'business/trip-authoritative', active in_progress step with verified request_digest, and
-- (for account DELETE) an installed cj_account_fence covering the scope digest.
CREATE FUNCTION public.cj_v4_cleanup_plan_matches(
    p_scope text,
    p_allowed_purposes text[]
) RETURNS boolean
 LANGUAGE sql STABLE SECURITY INVOKER SET search_path = '' AS $$
 SELECT coalesce(
     p_scope IS NOT NULL
     AND p_allowed_purposes IS NOT NULL
     AND p_scope = nullif(pg_catalog.current_setting('cj.cleanup_scope', true), '')
     AND pg_catalog.current_setting('cj.cleanup_purpose', true) = ANY(p_allowed_purposes)
     AND EXISTS (
         SELECT 1
           FROM public.cj_cleanup_operation o
          WHERE o.subject_digest = nullif(pg_catalog.current_setting('cj.cleanup_subject', true), '')
            AND o.operation_id = nullif(pg_catalog.current_setting('cj.cleanup_operation', true), '')
            AND o.purpose = pg_catalog.current_setting('cj.cleanup_purpose', true)
            AND NOT o.blocked
            AND o.plan_bytes IS NOT NULL
            AND CASE
                WHEN o.plan_bytes IS NOT NULL THEN
                    pg_catalog.convert_from(o.plan_bytes, 'UTF8')::jsonb
                        -> 'business/trip-authoritative' ->> 'domain_scope' = p_scope
                ELSE FALSE
            END
     ),
     FALSE
 )
$$;
REVOKE ALL ON FUNCTION public.cj_v4_cleanup_plan_matches(text, text[]) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.cj_v4_cleanup_plan_matches(text, text[]) TO cj_local_cleanup;

CREATE FUNCTION public.cj_v4_cleanup_step_active(
    p_scope text,
    p_allowed_purposes text[]
) RETURNS boolean
 LANGUAGE sql STABLE SECURITY INVOKER SET search_path = '' AS $$
 SELECT coalesce(
     p_scope IS NOT NULL
     AND p_allowed_purposes IS NOT NULL
     AND p_scope = nullif(pg_catalog.current_setting('cj.cleanup_scope', true), '')
     AND pg_catalog.current_setting('cj.cleanup_purpose', true) = ANY(p_allowed_purposes)
     AND EXISTS (
         SELECT 1
           FROM public.cj_cleanup_operation o
           JOIN public.cj_cleanup_step s
             ON (s.subject_digest, s.operation_id) = (o.subject_digest, o.operation_id)
          WHERE o.subject_digest = nullif(pg_catalog.current_setting('cj.cleanup_subject', true), '')
            AND o.operation_id = nullif(pg_catalog.current_setting('cj.cleanup_operation', true), '')
            AND o.purpose = pg_catalog.current_setting('cj.cleanup_purpose', true)
            AND NOT o.blocked
            AND o.plan_bytes IS NOT NULL
            AND CASE
                WHEN o.plan_bytes IS NOT NULL THEN
                    pg_catalog.convert_from(o.plan_bytes, 'UTF8')::jsonb
                        -> 'business/trip-authoritative' ->> 'domain_scope' = p_scope
                ELSE FALSE
            END
            AND s.target = 'business/trip-authoritative'
            AND s.state = 'in_progress'
            AND s.request_bytes IS NOT NULL
            AND s.request_digest = pg_catalog.encode(pg_catalog.sha256(s.request_bytes), 'hex')
     ),
     FALSE
 )
$$;
REVOKE ALL ON FUNCTION public.cj_v4_cleanup_step_active(text, text[]) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.cj_v4_cleanup_step_active(text, text[]) TO cj_local_cleanup;

CREATE FUNCTION public.cj_v4_cleanup_account_delete_allowed(p_scope text) RETURNS boolean
 LANGUAGE sql STABLE SECURITY INVOKER SET search_path = '' AS $$
 SELECT coalesce(
     public.cj_v4_cleanup_step_active(p_scope, ARRAY['account']::text[])
     AND EXISTS (
         SELECT 1
           FROM public.cj_account_fence f
          WHERE f.subject_digest = nullif(pg_catalog.current_setting('cj.cleanup_subject', true), '')
            AND f.operation_id = nullif(pg_catalog.current_setting('cj.cleanup_operation', true), '')
            AND f.namespace_digests ? pg_catalog.encode(
                pg_catalog.sha256(pg_catalog.convert_to(p_scope, 'UTF8')),
                'hex'
            )
     ),
     FALSE
 )
$$;
REVOKE ALL ON FUNCTION public.cj_v4_cleanup_account_delete_allowed(text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.cj_v4_cleanup_account_delete_allowed(text) TO cj_local_cleanup;

-- Shared append-only / no-truncate guard for all v4 focus-first core tables.
CREATE FUNCTION public.cj_v4_focus_immutable() RETURNS trigger
 LANGUAGE plpgsql SECURITY INVOKER SET search_path = '' AS $$
BEGIN
    RAISE EXCEPTION USING
        ERRCODE = '42501',
        MESSAGE = 'v4 focus core tables are immutable and cannot be updated or truncated';
END;
$$;
REVOKE ALL ON FUNCTION public.cj_v4_focus_immutable() FROM PUBLIC;

-- MVCC write-skew barrier trigger for cj_m1_runtime across all 7 v4 account-scoped tables:
-- Verifies double-GUC scope match BEFORE acquiring any advisory lock (no cross-tenant lock probing),
-- enforces read committed isolation (prevents stale REPEATABLE READ snapshot resurrection),
-- takes non-blocking shared locks in canonical order (cj-c-account-scope -> cj-v4-scope-barrier),
-- and re-verifies cj_account_scope_current(NEW.scope) on a fresh snapshot after lock acquisition.
CREATE FUNCTION public.cj_v4_runtime_write_barrier() RETURNS trigger
 LANGUAGE plpgsql VOLATILE SECURITY INVOKER SET search_path = '' AS $$
BEGIN
    IF current_user = 'cj_m1_runtime' THEN
        IF public.cj_v4_scope_matches(NEW.scope) IS DISTINCT FROM TRUE THEN
            RAISE EXCEPTION USING
                ERRCODE = '42501',
                MESSAGE = 'v4 runtime scope binding mismatch';
        END IF;
        IF pg_catalog.current_setting('transaction_isolation') <> 'read committed' THEN
            RAISE EXCEPTION USING
                ERRCODE = '40001',
                MESSAGE = 'v4 runtime writes require read committed isolation';
        END IF;
        IF NOT pg_catalog.pg_try_advisory_xact_lock_shared(
            pg_catalog.hashtextextended('cj-c-account-scope:cj_trip_scope:' || NEW.scope, 0)
        ) THEN
            RAISE EXCEPTION USING
                ERRCODE = '40001',
                MESSAGE = 'v4 account scope cleanup in progress';
        END IF;
        IF NOT pg_catalog.pg_try_advisory_xact_lock_shared(
            pg_catalog.hashtextextended('cj-v4-scope-barrier:' || NEW.scope, 0)
        ) THEN
            RAISE EXCEPTION USING
                ERRCODE = '40001',
                MESSAGE = 'v4 scope cleanup in progress';
        END IF;
        IF public.cj_account_scope_current(NEW.scope) IS DISTINCT FROM TRUE THEN
            RAISE EXCEPTION USING
                ERRCODE = '42501',
                MESSAGE = 'v4 account scope retired';
        END IF;
    END IF;
    RETURN NEW;
END;
$$;
REVOKE ALL ON FUNCTION public.cj_v4_runtime_write_barrier() FROM PUBLIC;

-- Database-clock timestamp enforcement triggers (aligned with 0068_journey.sql: never trust caller clock).
CREATE FUNCTION public.cj_v4_stamp_opened_expires() RETURNS trigger
 LANGUAGE plpgsql VOLATILE SECURITY INVOKER SET search_path = '' AS $$
BEGIN
    NEW.opened_at := pg_catalog.clock_timestamp();
    IF NEW.expires_at IS NULL
       OR NOT pg_catalog.isfinite(NEW.expires_at)
       OR NEW.expires_at <= NEW.opened_at THEN
        RAISE EXCEPTION USING
            ERRCODE = '23514',
            MESSAGE = 'expires_at must be finite and after database opened_at';
    END IF;
    RETURN NEW;
END;
$$;
REVOKE ALL ON FUNCTION public.cj_v4_stamp_opened_expires() FROM PUBLIC;

CREATE FUNCTION public.cj_v4_stamp_created_expires() RETURNS trigger
 LANGUAGE plpgsql VOLATILE SECURITY INVOKER SET search_path = '' AS $$
BEGIN
    NEW.created_at := pg_catalog.clock_timestamp();
    IF NEW.expires_at IS NULL
       OR NOT pg_catalog.isfinite(NEW.expires_at)
       OR NEW.expires_at <= NEW.created_at THEN
        RAISE EXCEPTION USING
            ERRCODE = '23514',
            MESSAGE = 'expires_at must be finite and after database created_at';
    END IF;
    RETURN NEW;
END;
$$;
REVOKE ALL ON FUNCTION public.cj_v4_stamp_created_expires() FROM PUBLIC;

-- 1. Dialogue episode boundary (allows NULL journey_id for non-plan tasks).
CREATE TABLE public.cj_dialogue_episode (
    scope text NOT NULL CHECK (scope ~ '^t[0-9a-f]{40}$'),
    eid uuid NOT NULL,
    journey_id text CHECK (journey_id IS NULL OR journey_id ~ '^j-[0-9a-f]{32}$'),
    kind text NOT NULL CHECK (kind IN ('explore', 'plan', 'object', 'policy', 'help')),
    opened_at timestamptz NOT NULL DEFAULT pg_catalog.clock_timestamp(),
    expires_at timestamptz NOT NULL,
    PRIMARY KEY (scope, eid),
    FOREIGN KEY (scope, journey_id) REFERENCES public.cj_journey(scope, journey_id),
    CHECK (kind <> 'plan' OR journey_id IS NOT NULL),
    CHECK (pg_catalog.isfinite(opened_at) AND pg_catalog.isfinite(expires_at) AND expires_at > opened_at)
);
CREATE INDEX cj_dialogue_episode_journey_opened
    ON public.cj_dialogue_episode (scope, journey_id, opened_at DESC, eid);

-- 2. Immutable focus frame with per-view revision guard and nullable memory_epoch (never defaults to 0).
CREATE TABLE public.cj_focus_frame (
    scope text NOT NULL CHECK (scope ~ '^t[0-9a-f]{40}$'),
    fid uuid NOT NULL,
    eid uuid NOT NULL,
    device_alias text NOT NULL CHECK (device_alias ~ '^[A-Za-z0-9][A-Za-z0-9_.:-]{0,63}$'),
    view_id text NOT NULL CHECK (view_id ~ '^[A-Za-z0-9][A-Za-z0-9_.:-]{0,63}$'),
    revision bigint NOT NULL CHECK (revision > 0),
    mode text NOT NULL CHECK (mode IN ('preview', 'append', 'replace', 'inspect', 'compare', 'edit', 'clarify', 'help')),
    memory_epoch bigint CHECK (memory_epoch IS NULL OR memory_epoch >= 0),
    legs_json jsonb NOT NULL CHECK (public.cj_v4_valid_legs_json(legs_json)),
    focus_refs_json jsonb NOT NULL CHECK (public.cj_v4_valid_focus_refs_json(focus_refs_json)),
    created_at timestamptz NOT NULL DEFAULT pg_catalog.clock_timestamp(),
    expires_at timestamptz NOT NULL,
    PRIMARY KEY (scope, fid),
    UNIQUE (scope, device_alias, view_id, revision),
    FOREIGN KEY (scope, eid) REFERENCES public.cj_dialogue_episode(scope, eid),
    CHECK (pg_catalog.isfinite(created_at) AND pg_catalog.isfinite(expires_at) AND expires_at > created_at)
);
CREATE INDEX cj_focus_frame_episode_created
    ON public.cj_focus_frame (scope, eid, created_at DESC);
CREATE INDEX cj_focus_frame_scope_expires
    ON public.cj_focus_frame (scope, expires_at);

-- 3. Immutable rendered list slot with materialized item/rank root closures.
-- Runtime role gets SELECT/INSERT only (no UPDATE/DELETE) so deleting slot 1 never renumbers slot 2.
CREATE TABLE public.cj_decision_slot (
    scope text NOT NULL CHECK (scope ~ '^t[0-9a-f]{40}$'),
    list_id uuid NOT NULL,
    ordinal integer NOT NULL CHECK (ordinal > 0),
    item_ref uuid NOT NULL,
    item_root_ids uuid[] NOT NULL,
    rank_root_ids uuid[] NOT NULL,
    provenance_complete boolean NOT NULL,
    created_at timestamptz NOT NULL DEFAULT pg_catalog.clock_timestamp(),
    expires_at timestamptz NOT NULL,
    PRIMARY KEY (scope, list_id, ordinal),
    CHECK (pg_catalog.isfinite(created_at) AND pg_catalog.isfinite(expires_at) AND expires_at > created_at),
    CHECK (public.cj_v4_is_1d_uuid_array(item_root_ids, 1024)),
    CHECK (public.cj_v4_is_1d_uuid_array(rank_root_ids, 1024))
);
CREATE INDEX cj_decision_slot_item_roots_gin
    ON public.cj_decision_slot USING gin (item_root_ids);
CREATE INDEX cj_decision_slot_rank_roots_gin
    ON public.cj_decision_slot USING gin (rank_root_ids);
CREATE INDEX cj_decision_slot_scope_item_ref
    ON public.cj_decision_slot (scope, item_ref);

-- 4. Idempotent turn binding: 1:1 with RUN, 32-byte server HMAC over canonical request input.
CREATE TABLE public.cj_turn_binding (
    scope text NOT NULL CHECK (scope ~ '^t[0-9a-f]{40}$'),
    turn_id uuid NOT NULL,
    fid uuid NOT NULL,
    request_id text NOT NULL CHECK (request_id ~ '^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$'),
    request_mac bytea NOT NULL CHECK (pg_catalog.octet_length(request_mac) = 32),
    run_ref text NOT NULL CHECK (run_ref ~ '^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$'),
    created_at timestamptz NOT NULL DEFAULT pg_catalog.clock_timestamp(),
    expires_at timestamptz NOT NULL,
    PRIMARY KEY (scope, turn_id),
    UNIQUE (scope, request_id),
    UNIQUE (scope, run_ref),
    FOREIGN KEY (scope, fid) REFERENCES public.cj_focus_frame(scope, fid),
    CHECK (pg_catalog.isfinite(created_at) AND pg_catalog.isfinite(expires_at) AND expires_at > created_at)
);
CREATE INDEX cj_turn_binding_scope_fid
    ON public.cj_turn_binding (scope, fid);

-- 5. Append-only turn event stream with opaque payload_ref and single-terminal partial unique index.
CREATE TABLE public.cj_turn_event (
    scope text NOT NULL CHECK (scope ~ '^t[0-9a-f]{40}$'),
    turn_id uuid NOT NULL,
    seq bigint NOT NULL CHECK (seq > 0),
    event_type text NOT NULL CHECK (event_type IN ('status', 'verified_block', 'proposal', 'receipt', 'end', 'stop')),
    payload_ref uuid,
    created_at timestamptz NOT NULL DEFAULT pg_catalog.clock_timestamp(),
    PRIMARY KEY (scope, turn_id, seq),
    FOREIGN KEY (scope, turn_id) REFERENCES public.cj_turn_binding(scope, turn_id),
    CHECK (pg_catalog.isfinite(created_at))
);
CREATE UNIQUE INDEX cj_turn_event_one_terminal
    ON public.cj_turn_event (scope, turn_id)
    WHERE event_type IN ('end', 'stop');
CREATE INDEX cj_turn_event_scope_payload_ref
    ON public.cj_turn_event (scope, payload_ref)
    WHERE payload_ref IS NOT NULL;

-- Enforces pre-lock scope/account authorization (eliminates cross-tenant lock-wait side-channel),
-- contiguous sequence numbers (no gaps), post-terminal refusal, and database clock timestamp.
-- Duplicate seq hits PK (23505) and second end/stop hits cj_turn_event_one_terminal (23505).
CREATE FUNCTION public.cj_v4_turn_event_order() RETURNS trigger
 LANGUAGE plpgsql VOLATILE SECURITY INVOKER SET search_path = '' AS $$
DECLARE
    v_max_seq bigint;
    v_has_terminal boolean;
BEGIN
    IF current_user = 'cj_m1_runtime' THEN
        IF public.cj_v4_scope_matches(NEW.scope) IS DISTINCT FROM TRUE
           OR public.cj_account_scope_current(NEW.scope) IS DISTINCT FROM TRUE THEN
            RAISE EXCEPTION USING
                ERRCODE = '42501',
                MESSAGE = 'v4 turn event scope or account fence check failed';
        END IF;
    END IF;
    NEW.created_at := pg_catalog.clock_timestamp();
    PERFORM pg_catalog.pg_advisory_xact_lock(
        pg_catalog.hashtextextended('cj-v4-turn-event:' || NEW.scope || ':' || NEW.turn_id::text, 0)
    );
    SELECT coalesce(pg_catalog.max(e.seq), 0),
           coalesce(pg_catalog.bool_or(e.event_type IN ('end', 'stop')), FALSE)
      INTO v_max_seq, v_has_terminal
      FROM public.cj_turn_event e
     WHERE e.scope = NEW.scope
       AND e.turn_id = NEW.turn_id;
    IF NEW.seq > v_max_seq + 1 THEN
        RAISE EXCEPTION USING
            ERRCODE = '23514',
            MESSAGE = 'turn event sequence must be contiguous';
    END IF;
    IF v_has_terminal AND NEW.event_type NOT IN ('end', 'stop') THEN
        RAISE EXCEPTION USING
            ERRCODE = '42501',
            MESSAGE = 'cannot append event after terminal end or stop';
    END IF;
    RETURN NEW;
END;
$$;
REVOKE ALL ON FUNCTION public.cj_v4_turn_event_order() FROM PUBLIC;

-- Triggers (alphabetical order: cj_a_v4_scope_barrier -> cj_b_v4_clock_stamp -> domain order/guards).
CREATE TRIGGER cj_a_v4_scope_barrier
    BEFORE INSERT ON public.cj_dialogue_episode
    FOR EACH ROW EXECUTE FUNCTION public.cj_v4_runtime_write_barrier();
CREATE TRIGGER cj_b_v4_clock_stamp
    BEFORE INSERT ON public.cj_dialogue_episode
    FOR EACH ROW EXECUTE FUNCTION public.cj_v4_stamp_opened_expires();
CREATE TRIGGER cj_dialogue_episode_no_update
    BEFORE UPDATE ON public.cj_dialogue_episode
    FOR EACH ROW EXECUTE FUNCTION public.cj_v4_focus_immutable();
CREATE TRIGGER cj_dialogue_episode_no_truncate
    BEFORE TRUNCATE ON public.cj_dialogue_episode
    FOR EACH STATEMENT EXECUTE FUNCTION public.cj_v4_focus_immutable();

CREATE TRIGGER cj_a_v4_scope_barrier
    BEFORE INSERT ON public.cj_focus_frame
    FOR EACH ROW EXECUTE FUNCTION public.cj_v4_runtime_write_barrier();
CREATE TRIGGER cj_b_v4_clock_stamp
    BEFORE INSERT ON public.cj_focus_frame
    FOR EACH ROW EXECUTE FUNCTION public.cj_v4_stamp_created_expires();
CREATE TRIGGER cj_focus_frame_no_update
    BEFORE UPDATE ON public.cj_focus_frame
    FOR EACH ROW EXECUTE FUNCTION public.cj_v4_focus_immutable();
CREATE TRIGGER cj_focus_frame_no_truncate
    BEFORE TRUNCATE ON public.cj_focus_frame
    FOR EACH STATEMENT EXECUTE FUNCTION public.cj_v4_focus_immutable();

CREATE TRIGGER cj_a_v4_scope_barrier
    BEFORE INSERT ON public.cj_decision_slot
    FOR EACH ROW EXECUTE FUNCTION public.cj_v4_runtime_write_barrier();
CREATE TRIGGER cj_b_v4_clock_stamp
    BEFORE INSERT ON public.cj_decision_slot
    FOR EACH ROW EXECUTE FUNCTION public.cj_v4_stamp_created_expires();
CREATE TRIGGER cj_decision_slot_no_update
    BEFORE UPDATE ON public.cj_decision_slot
    FOR EACH ROW EXECUTE FUNCTION public.cj_v4_focus_immutable();
CREATE TRIGGER cj_decision_slot_no_truncate
    BEFORE TRUNCATE ON public.cj_decision_slot
    FOR EACH STATEMENT EXECUTE FUNCTION public.cj_v4_focus_immutable();

CREATE TRIGGER cj_a_v4_scope_barrier
    BEFORE INSERT ON public.cj_turn_binding
    FOR EACH ROW EXECUTE FUNCTION public.cj_v4_runtime_write_barrier();
CREATE TRIGGER cj_b_v4_clock_stamp
    BEFORE INSERT ON public.cj_turn_binding
    FOR EACH ROW EXECUTE FUNCTION public.cj_v4_stamp_created_expires();
CREATE TRIGGER cj_turn_binding_no_update
    BEFORE UPDATE ON public.cj_turn_binding
    FOR EACH ROW EXECUTE FUNCTION public.cj_v4_focus_immutable();
CREATE TRIGGER cj_turn_binding_no_truncate
    BEFORE TRUNCATE ON public.cj_turn_binding
    FOR EACH STATEMENT EXECUTE FUNCTION public.cj_v4_focus_immutable();

CREATE TRIGGER cj_a_v4_scope_barrier
    BEFORE INSERT ON public.cj_turn_event
    FOR EACH ROW EXECUTE FUNCTION public.cj_v4_runtime_write_barrier();
CREATE TRIGGER cj_turn_event_order
    BEFORE INSERT ON public.cj_turn_event
    FOR EACH ROW EXECUTE FUNCTION public.cj_v4_turn_event_order();
CREATE TRIGGER cj_turn_event_no_update
    BEFORE UPDATE ON public.cj_turn_event
    FOR EACH ROW EXECUTE FUNCTION public.cj_v4_focus_immutable();
CREATE TRIGGER cj_turn_event_no_truncate
    BEFORE TRUNCATE ON public.cj_turn_event
    FOR EACH STATEMENT EXECUTE FUNCTION public.cj_v4_focus_immutable();

-- ENABLE + FORCE ROW LEVEL SECURITY and least-privilege grants across all 5 tables.
ALTER TABLE public.cj_dialogue_episode ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.cj_dialogue_episode FORCE ROW LEVEL SECURITY;
ALTER TABLE public.cj_focus_frame ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.cj_focus_frame FORCE ROW LEVEL SECURITY;
ALTER TABLE public.cj_decision_slot ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.cj_decision_slot FORCE ROW LEVEL SECURITY;
ALTER TABLE public.cj_turn_binding ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.cj_turn_binding FORCE ROW LEVEL SECURITY;
ALTER TABLE public.cj_turn_event ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.cj_turn_event FORCE ROW LEVEL SECURITY;

REVOKE ALL ON public.cj_dialogue_episode,
              public.cj_focus_frame,
              public.cj_decision_slot,
              public.cj_turn_binding,
              public.cj_turn_event
    FROM PUBLIC;

-- Runtime: double-GUC owner policy + RESTRICTIVE account_retired policy; SELECT & INSERT only.
CREATE POLICY cj_dialogue_episode_owner ON public.cj_dialogue_episode TO cj_m1_runtime
    USING (
        scope = (SELECT nullif(pg_catalog.current_setting('cj.trip_scope', true), ''))
        AND (SELECT public.cj_v4_scope_matches(nullif(pg_catalog.current_setting('cj.trip_scope', true), '')))
    )
    WITH CHECK (
        scope = (SELECT nullif(pg_catalog.current_setting('cj.trip_scope', true), ''))
        AND (SELECT public.cj_v4_scope_matches(nullif(pg_catalog.current_setting('cj.trip_scope', true), '')))
    );
CREATE POLICY cj_focus_frame_owner ON public.cj_focus_frame TO cj_m1_runtime
    USING (
        scope = (SELECT nullif(pg_catalog.current_setting('cj.trip_scope', true), ''))
        AND (SELECT public.cj_v4_scope_matches(nullif(pg_catalog.current_setting('cj.trip_scope', true), '')))
    )
    WITH CHECK (
        scope = (SELECT nullif(pg_catalog.current_setting('cj.trip_scope', true), ''))
        AND (SELECT public.cj_v4_scope_matches(nullif(pg_catalog.current_setting('cj.trip_scope', true), '')))
    );
CREATE POLICY cj_decision_slot_owner ON public.cj_decision_slot TO cj_m1_runtime
    USING (
        scope = (SELECT nullif(pg_catalog.current_setting('cj.trip_scope', true), ''))
        AND (SELECT public.cj_v4_scope_matches(nullif(pg_catalog.current_setting('cj.trip_scope', true), '')))
    )
    WITH CHECK (
        scope = (SELECT nullif(pg_catalog.current_setting('cj.trip_scope', true), ''))
        AND (SELECT public.cj_v4_scope_matches(nullif(pg_catalog.current_setting('cj.trip_scope', true), '')))
    );
CREATE POLICY cj_turn_binding_owner ON public.cj_turn_binding TO cj_m1_runtime
    USING (
        scope = (SELECT nullif(pg_catalog.current_setting('cj.trip_scope', true), ''))
        AND (SELECT public.cj_v4_scope_matches(nullif(pg_catalog.current_setting('cj.trip_scope', true), '')))
    )
    WITH CHECK (
        scope = (SELECT nullif(pg_catalog.current_setting('cj.trip_scope', true), ''))
        AND (SELECT public.cj_v4_scope_matches(nullif(pg_catalog.current_setting('cj.trip_scope', true), '')))
    );
CREATE POLICY cj_turn_event_owner ON public.cj_turn_event TO cj_m1_runtime
    USING (
        scope = (SELECT nullif(pg_catalog.current_setting('cj.trip_scope', true), ''))
        AND (SELECT public.cj_v4_scope_matches(nullif(pg_catalog.current_setting('cj.trip_scope', true), '')))
    )
    WITH CHECK (
        scope = (SELECT nullif(pg_catalog.current_setting('cj.trip_scope', true), ''))
        AND (SELECT public.cj_v4_scope_matches(nullif(pg_catalog.current_setting('cj.trip_scope', true), '')))
    );

CREATE POLICY account_retired ON public.cj_dialogue_episode AS RESTRICTIVE TO cj_m1_runtime
    USING (public.cj_account_scope_current(scope))
    WITH CHECK (public.cj_account_scope_current(scope));
CREATE POLICY account_retired ON public.cj_focus_frame AS RESTRICTIVE TO cj_m1_runtime
    USING (public.cj_account_scope_current(scope))
    WITH CHECK (public.cj_account_scope_current(scope));
CREATE POLICY account_retired ON public.cj_decision_slot AS RESTRICTIVE TO cj_m1_runtime
    USING (public.cj_account_scope_current(scope))
    WITH CHECK (public.cj_account_scope_current(scope));
CREATE POLICY account_retired ON public.cj_turn_binding AS RESTRICTIVE TO cj_m1_runtime
    USING (public.cj_account_scope_current(scope))
    WITH CHECK (public.cj_account_scope_current(scope));
CREATE POLICY account_retired ON public.cj_turn_event AS RESTRICTIVE TO cj_m1_runtime
    USING (public.cj_account_scope_current(scope))
    WITH CHECK (public.cj_account_scope_current(scope));

GRANT SELECT, INSERT ON public.cj_dialogue_episode,
                        public.cj_focus_frame,
                        public.cj_decision_slot,
                        public.cj_turn_binding,
                        public.cj_turn_event
    TO cj_m1_runtime;

-- Account erasure only: cj_local_cleanup SELECT bound to frozen plan_bytes domain_scope, and
-- DELETE additionally bound to in_progress step with verified request_digest and cj_account_fence.
CREATE POLICY cj_cleanup_owner ON public.cj_dialogue_episode FOR SELECT TO cj_local_cleanup
    USING (public.cj_v4_cleanup_plan_matches(scope, ARRAY['account']::text[]));
CREATE POLICY cj_cleanup_delete ON public.cj_dialogue_episode FOR DELETE TO cj_local_cleanup
    USING (public.cj_v4_cleanup_account_delete_allowed(scope));

CREATE POLICY cj_cleanup_owner ON public.cj_focus_frame FOR SELECT TO cj_local_cleanup
    USING (public.cj_v4_cleanup_plan_matches(scope, ARRAY['account']::text[]));
CREATE POLICY cj_cleanup_delete ON public.cj_focus_frame FOR DELETE TO cj_local_cleanup
    USING (public.cj_v4_cleanup_account_delete_allowed(scope));

CREATE POLICY cj_cleanup_owner ON public.cj_decision_slot FOR SELECT TO cj_local_cleanup
    USING (public.cj_v4_cleanup_plan_matches(scope, ARRAY['account']::text[]));
CREATE POLICY cj_cleanup_delete ON public.cj_decision_slot FOR DELETE TO cj_local_cleanup
    USING (public.cj_v4_cleanup_account_delete_allowed(scope));

CREATE POLICY cj_cleanup_owner ON public.cj_turn_binding FOR SELECT TO cj_local_cleanup
    USING (public.cj_v4_cleanup_plan_matches(scope, ARRAY['account']::text[]));
CREATE POLICY cj_cleanup_delete ON public.cj_turn_binding FOR DELETE TO cj_local_cleanup
    USING (public.cj_v4_cleanup_account_delete_allowed(scope));

CREATE POLICY cj_cleanup_owner ON public.cj_turn_event FOR SELECT TO cj_local_cleanup
    USING (public.cj_v4_cleanup_plan_matches(scope, ARRAY['account']::text[]));
CREATE POLICY cj_cleanup_delete ON public.cj_turn_event FOR DELETE TO cj_local_cleanup
    USING (public.cj_v4_cleanup_account_delete_allowed(scope));

GRANT SELECT, DELETE ON public.cj_dialogue_episode,
                        public.cj_focus_frame,
                        public.cj_decision_slot,
                        public.cj_turn_binding,
                        public.cj_turn_event
    TO cj_local_cleanup;
