-- local runtime only: Build 109 (G2C v4 Focus-First Architecture, Phase 1-A, Batch 2).
-- Authoritative erasable payload registry, irreversible root revocation ledger, fail-closed
-- provenance visibility helpers, and per-item / account cleanup functions for cj_local_cleanup.
--
-- Security model:
--   * All functions are SECURITY INVOKER with SET search_path = '' (zero new SECURITY DEFINER
--     attack surface, zero new roles, FORCE RLS remains active for every caller).
--   * public.cj_v4_revoked_root is irreversible (no UPDATE/TRUNCATE for any role; runtime holds
--     SELECT/INSERT only; cleanup may DELETE only under an active unblocked 'account' operation).
--   * public.cj_v4_payload_registry supports one-way payload blanking (payload_bytes -> NULL,
--     erased_at -> clock_timestamp()) under an active unblocked 'memory' cleanup operation while
--     retaining tombstones so revoked payload_refs can never be resurrected.
--   * public.cj_v4_slot_visible(...) fails closed on NULL inputs, provenance_complete=false,
--     unbound/mismatched double-GUC scope, retired account fence, cj_v4_revoked_root overlap,
--     or 0044 cj_memory_erasure_fence overlap.

CREATE TABLE public.cj_v4_revoked_root (
    scope text NOT NULL CHECK (scope ~ '^t[0-9a-f]{40}$'),
    root_id uuid NOT NULL,
    reason text NOT NULL CHECK (reason IN (
        'memory_erasure',
        'stop_source',
        'consent_withdrawn',
        'account_erasure',
        'menu_invalidated'
    )),
    revoked_epoch bigint CHECK (revoked_epoch IS NULL OR revoked_epoch >= 0),
    operation_ref text CHECK (operation_ref IS NULL OR operation_ref ~ '^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$'),
    revoked_at timestamptz NOT NULL DEFAULT pg_catalog.clock_timestamp(),
    PRIMARY KEY (scope, root_id),
    CHECK (pg_catalog.isfinite(revoked_at))
);
CREATE INDEX cj_v4_revoked_root_scope_revoked_at
    ON public.cj_v4_revoked_root (scope, revoked_at DESC);

CREATE TABLE public.cj_v4_payload_registry (
    scope text NOT NULL CHECK (scope ~ '^t[0-9a-f]{40}$'),
    payload_ref uuid NOT NULL,
    payload_kind text NOT NULL CHECK (payload_kind IN ('slot_item', 'turn_event', 'menu_ref', 'focus_object')),
    item_root_ids uuid[] NOT NULL,
    rank_root_ids uuid[] NOT NULL,
    provenance_complete boolean NOT NULL,
    payload_bytes bytea,
    payload_sha256 text NOT NULL CHECK (payload_sha256 ~ '^[0-9a-f]{64}$'),
    created_at timestamptz NOT NULL DEFAULT pg_catalog.clock_timestamp(),
    expires_at timestamptz NOT NULL,
    erased_at timestamptz,
    PRIMARY KEY (scope, payload_ref),
    CHECK (pg_catalog.isfinite(created_at) AND pg_catalog.isfinite(expires_at) AND expires_at > created_at),
    CHECK (erased_at IS NULL OR pg_catalog.isfinite(erased_at)),
    CHECK ((erased_at IS NULL) = (payload_bytes IS NOT NULL)),
    CHECK (payload_bytes IS NULL OR (
        pg_catalog.octet_length(payload_bytes) BETWEEN 1 AND 262144
        AND payload_sha256 = pg_catalog.encode(pg_catalog.sha256(payload_bytes), 'hex')
    )),
    CHECK (pg_catalog.array_position(item_root_ids, NULL::uuid) IS NULL
           AND (pg_catalog.array_ndims(item_root_ids) IS NULL OR pg_catalog.array_ndims(item_root_ids) = 1)
           AND coalesce(pg_catalog.array_length(item_root_ids, 1), 0) <= 1024),
    CHECK (pg_catalog.array_position(rank_root_ids, NULL::uuid) IS NULL
           AND (pg_catalog.array_ndims(rank_root_ids) IS NULL OR pg_catalog.array_ndims(rank_root_ids) = 1)
           AND coalesce(pg_catalog.array_length(rank_root_ids, 1), 0) <= 1024)
);
CREATE INDEX cj_v4_payload_registry_item_roots_gin
    ON public.cj_v4_payload_registry USING gin (item_root_ids);
CREATE INDEX cj_v4_payload_registry_rank_roots_gin
    ON public.cj_v4_payload_registry USING gin (rank_root_ids);
CREATE INDEX cj_v4_payload_registry_scope_expires
    ON public.cj_v4_payload_registry (scope, expires_at);

-- Revocation ledger immutability guard (UPDATE and TRUNCATE always refused).
CREATE FUNCTION public.cj_v4_revoked_root_immutable() RETURNS trigger
 LANGUAGE plpgsql SECURITY INVOKER SET search_path = '' AS $$
BEGIN
    RAISE EXCEPTION USING
        ERRCODE = '42501',
        MESSAGE = 'cj_v4_revoked_root is irreversible and cannot be updated or truncated';
END;
$$;
REVOKE ALL ON FUNCTION public.cj_v4_revoked_root_immutable() FROM PUBLIC;

CREATE TRIGGER cj_v4_revoked_root_no_update
    BEFORE UPDATE ON public.cj_v4_revoked_root
    FOR EACH ROW EXECUTE FUNCTION public.cj_v4_revoked_root_immutable();
CREATE TRIGGER cj_v4_revoked_root_no_truncate
    BEFORE TRUNCATE ON public.cj_v4_revoked_root
    FOR EACH STATEMENT EXECUTE FUNCTION public.cj_v4_revoked_root_immutable();

-- Payload registry guard:
--   INSERT: must start unerased and cannot reference any root already in cj_v4_revoked_root (Case #19).
--   UPDATE: one-way blanking only (payload_bytes -> NULL, erased_at -> non-NULL), identity immutable.
CREATE FUNCTION public.cj_v4_payload_registry_guard() RETURNS trigger
 LANGUAGE plpgsql SECURITY INVOKER SET search_path = '' AS $$
BEGIN
    IF TG_OP = 'INSERT' THEN
        IF NEW.erased_at IS NOT NULL OR NEW.payload_bytes IS NULL THEN
            RAISE EXCEPTION USING
                ERRCODE = '42501',
                MESSAGE = 'new v4 payload must start unerased with payload bytes';
        END IF;
        IF EXISTS (
            SELECT 1
              FROM public.cj_v4_revoked_root r
             WHERE r.scope = NEW.scope
               AND (r.root_id = ANY(NEW.item_root_ids) OR r.root_id = ANY(NEW.rank_root_ids))
        ) THEN
            RAISE EXCEPTION USING
                ERRCODE = '42501',
                MESSAGE = 'v4 payload references revoked root';
        END IF;
        RETURN NEW;
    END IF;
    IF OLD.erased_at IS NOT NULL THEN
        RAISE EXCEPTION USING
            ERRCODE = '42501',
            MESSAGE = 'erased v4 payload cannot be restored or modified';
    END IF;
    IF (NEW.scope, NEW.payload_ref, NEW.payload_kind, NEW.item_root_ids, NEW.rank_root_ids,
        NEW.provenance_complete, NEW.payload_sha256, NEW.created_at, NEW.expires_at)
       IS DISTINCT FROM
       (OLD.scope, OLD.payload_ref, OLD.payload_kind, OLD.item_root_ids, OLD.rank_root_ids,
        OLD.provenance_complete, OLD.payload_sha256, OLD.created_at, OLD.expires_at) THEN
        RAISE EXCEPTION USING
            ERRCODE = '42501',
            MESSAGE = 'v4 payload metadata is immutable';
    END IF;
    IF NEW.payload_bytes IS NOT NULL OR NEW.erased_at IS NULL THEN
        RAISE EXCEPTION USING
            ERRCODE = '42501',
            MESSAGE = 'v4 payload update may only blank payload bytes once';
    END IF;
    NEW.erased_at := pg_catalog.clock_timestamp();
    RETURN NEW;
END;
$$;
REVOKE ALL ON FUNCTION public.cj_v4_payload_registry_guard() FROM PUBLIC;

CREATE TRIGGER cj_v4_payload_registry_guard
    BEFORE INSERT OR UPDATE ON public.cj_v4_payload_registry
    FOR EACH ROW EXECUTE FUNCTION public.cj_v4_payload_registry_guard();
CREATE TRIGGER cj_v4_payload_registry_no_truncate
    BEFORE TRUNCATE ON public.cj_v4_payload_registry
    FOR EACH STATEMENT EXECUTE FUNCTION public.cj_v4_focus_immutable();

-- Prevent late/stale writers from inserting new decision slots referencing already-revoked roots (Cases #11, #19).
CREATE FUNCTION public.cj_v4_decision_slot_revocation_guard() RETURNS trigger
 LANGUAGE plpgsql SECURITY INVOKER SET search_path = '' AS $$
BEGIN
    IF EXISTS (
        SELECT 1
          FROM public.cj_v4_revoked_root r
         WHERE r.scope = NEW.scope
           AND (r.root_id = ANY(NEW.item_root_ids) OR r.root_id = ANY(NEW.rank_root_ids))
    ) THEN
        RAISE EXCEPTION USING
            ERRCODE = '42501',
            MESSAGE = 'v4 decision slot references revoked root';
    END IF;
    RETURN NEW;
END;
$$;
REVOKE ALL ON FUNCTION public.cj_v4_decision_slot_revocation_guard() FROM PUBLIC;

CREATE TRIGGER cj_v4_decision_slot_revocation_guard
    BEFORE INSERT ON public.cj_decision_slot
    FOR EACH ROW EXECUTE FUNCTION public.cj_v4_decision_slot_revocation_guard();

-- ENABLE + FORCE RLS and minimal grants on Batch 2 tables.
ALTER TABLE public.cj_v4_revoked_root ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.cj_v4_revoked_root FORCE ROW LEVEL SECURITY;
ALTER TABLE public.cj_v4_payload_registry ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.cj_v4_payload_registry FORCE ROW LEVEL SECURITY;

REVOKE ALL ON public.cj_v4_revoked_root,
              public.cj_v4_payload_registry
    FROM PUBLIC;

-- Runtime: double-GUC owner policy + RESTRICTIVE account_retired; SELECT/INSERT only (no UPDATE/DELETE).
CREATE POLICY cj_v4_revoked_root_owner ON public.cj_v4_revoked_root TO cj_m1_runtime
    USING (
        scope = (SELECT nullif(pg_catalog.current_setting('cj.trip_scope', true), ''))
        AND (SELECT public.cj_v4_scope_matches(nullif(pg_catalog.current_setting('cj.trip_scope', true), '')))
    )
    WITH CHECK (
        scope = (SELECT nullif(pg_catalog.current_setting('cj.trip_scope', true), ''))
        AND (SELECT public.cj_v4_scope_matches(nullif(pg_catalog.current_setting('cj.trip_scope', true), '')))
    );
CREATE POLICY account_retired ON public.cj_v4_revoked_root AS RESTRICTIVE TO cj_m1_runtime
    USING (public.cj_account_scope_current(scope))
    WITH CHECK (public.cj_account_scope_current(scope));

CREATE POLICY cj_v4_payload_registry_owner ON public.cj_v4_payload_registry TO cj_m1_runtime
    USING (
        scope = (SELECT nullif(pg_catalog.current_setting('cj.trip_scope', true), ''))
        AND (SELECT public.cj_v4_scope_matches(nullif(pg_catalog.current_setting('cj.trip_scope', true), '')))
    )
    WITH CHECK (
        scope = (SELECT nullif(pg_catalog.current_setting('cj.trip_scope', true), ''))
        AND (SELECT public.cj_v4_scope_matches(nullif(pg_catalog.current_setting('cj.trip_scope', true), '')))
    );
CREATE POLICY account_retired ON public.cj_v4_payload_registry AS RESTRICTIVE TO cj_m1_runtime
    USING (public.cj_account_scope_current(scope))
    WITH CHECK (public.cj_account_scope_current(scope));

GRANT SELECT, INSERT ON public.cj_v4_revoked_root,
                        public.cj_v4_payload_registry
    TO cj_m1_runtime;

-- Cleanup policies on cj_v4_revoked_root:
--   SELECT/INSERT for active unblocked 'account' or 'memory' operations; DELETE for 'account' only.
CREATE POLICY cj_cleanup_owner ON public.cj_v4_revoked_root FOR SELECT TO cj_local_cleanup
    USING (
        scope = nullif(pg_catalog.current_setting('cj.cleanup_scope', true), '')
        AND pg_catalog.current_setting('cj.cleanup_purpose', true) IN ('account', 'memory')
        AND EXISTS (
            SELECT 1 FROM public.cj_cleanup_operation o
            WHERE o.subject_digest = nullif(pg_catalog.current_setting('cj.cleanup_subject', true), '')
              AND o.operation_id = nullif(pg_catalog.current_setting('cj.cleanup_operation', true), '')
              AND o.purpose = pg_catalog.current_setting('cj.cleanup_purpose', true)
              AND NOT o.blocked
        )
    );
CREATE POLICY cj_cleanup_insert ON public.cj_v4_revoked_root FOR INSERT TO cj_local_cleanup
    WITH CHECK (
        scope = nullif(pg_catalog.current_setting('cj.cleanup_scope', true), '')
        AND pg_catalog.current_setting('cj.cleanup_purpose', true) IN ('account', 'memory')
        AND EXISTS (
            SELECT 1 FROM public.cj_cleanup_operation o
            WHERE o.subject_digest = nullif(pg_catalog.current_setting('cj.cleanup_subject', true), '')
              AND o.operation_id = nullif(pg_catalog.current_setting('cj.cleanup_operation', true), '')
              AND o.purpose = pg_catalog.current_setting('cj.cleanup_purpose', true)
              AND NOT o.blocked
        )
    );
CREATE POLICY cj_cleanup_delete ON public.cj_v4_revoked_root FOR DELETE TO cj_local_cleanup
    USING (
        scope = nullif(pg_catalog.current_setting('cj.cleanup_scope', true), '')
        AND pg_catalog.current_setting('cj.cleanup_purpose', true) = 'account'
        AND EXISTS (
            SELECT 1 FROM public.cj_cleanup_operation o
            WHERE o.subject_digest = nullif(pg_catalog.current_setting('cj.cleanup_subject', true), '')
              AND o.operation_id = nullif(pg_catalog.current_setting('cj.cleanup_operation', true), '')
              AND o.purpose = 'account'
              AND NOT o.blocked
        )
    );
GRANT SELECT, INSERT, DELETE ON public.cj_v4_revoked_root TO cj_local_cleanup;

-- Cleanup policies on cj_v4_payload_registry:
--   SELECT for 'account'/'memory'; UPDATE(payload_bytes, erased_at) for 'memory' blanking; DELETE for 'account'.
CREATE POLICY cj_cleanup_owner ON public.cj_v4_payload_registry FOR SELECT TO cj_local_cleanup
    USING (
        scope = nullif(pg_catalog.current_setting('cj.cleanup_scope', true), '')
        AND pg_catalog.current_setting('cj.cleanup_purpose', true) IN ('account', 'memory')
        AND EXISTS (
            SELECT 1 FROM public.cj_cleanup_operation o
            WHERE o.subject_digest = nullif(pg_catalog.current_setting('cj.cleanup_subject', true), '')
              AND o.operation_id = nullif(pg_catalog.current_setting('cj.cleanup_operation', true), '')
              AND o.purpose = pg_catalog.current_setting('cj.cleanup_purpose', true)
              AND NOT o.blocked
        )
    );
CREATE POLICY cj_cleanup_memory_erase ON public.cj_v4_payload_registry FOR UPDATE TO cj_local_cleanup
    USING (
        scope = nullif(pg_catalog.current_setting('cj.cleanup_scope', true), '')
        AND pg_catalog.current_setting('cj.cleanup_purpose', true) = 'memory'
        AND EXISTS (
            SELECT 1 FROM public.cj_cleanup_operation o
            WHERE o.subject_digest = nullif(pg_catalog.current_setting('cj.cleanup_subject', true), '')
              AND o.operation_id = nullif(pg_catalog.current_setting('cj.cleanup_operation', true), '')
              AND o.purpose = 'memory'
              AND NOT o.blocked
        )
    )
    WITH CHECK (
        scope = nullif(pg_catalog.current_setting('cj.cleanup_scope', true), '')
        AND payload_bytes IS NULL
        AND erased_at IS NOT NULL
    );
CREATE POLICY cj_cleanup_delete ON public.cj_v4_payload_registry FOR DELETE TO cj_local_cleanup
    USING (
        scope = nullif(pg_catalog.current_setting('cj.cleanup_scope', true), '')
        AND pg_catalog.current_setting('cj.cleanup_purpose', true) = 'account'
        AND EXISTS (
            SELECT 1 FROM public.cj_cleanup_operation o
            WHERE o.subject_digest = nullif(pg_catalog.current_setting('cj.cleanup_subject', true), '')
              AND o.operation_id = nullif(pg_catalog.current_setting('cj.cleanup_operation', true), '')
              AND o.purpose = 'account'
              AND NOT o.blocked
        )
    );
GRANT SELECT, DELETE ON public.cj_v4_payload_registry TO cj_local_cleanup;
GRANT UPDATE (payload_bytes, erased_at) ON public.cj_v4_payload_registry TO cj_local_cleanup;

-- Allow cj_local_cleanup read-only inspection of cj_decision_slot during 'memory' erasure
-- (still zero DELETE and zero UPDATE on cj_decision_slot under purpose='memory': tombstones stay immutable).
CREATE POLICY cj_cleanup_memory_read ON public.cj_decision_slot FOR SELECT TO cj_local_cleanup
    USING (
        scope = nullif(pg_catalog.current_setting('cj.cleanup_scope', true), '')
        AND pg_catalog.current_setting('cj.cleanup_purpose', true) = 'memory'
        AND EXISTS (
            SELECT 1 FROM public.cj_cleanup_operation o
            WHERE o.subject_digest = nullif(pg_catalog.current_setting('cj.cleanup_subject', true), '')
              AND o.operation_id = nullif(pg_catalog.current_setting('cj.cleanup_operation', true), '')
              AND o.purpose = 'memory'
              AND NOT o.blocked
        )
    );

-- Pure O(1) array-overlap fail-closed visibility helper against an explicit denied_roots set.
CREATE FUNCTION public.cj_v4_slot_visible_against(
    p_item_root_ids uuid[],
    p_rank_root_ids uuid[],
    p_provenance_complete boolean,
    p_denied_roots uuid[]
) RETURNS boolean
 LANGUAGE sql IMMUTABLE SECURITY INVOKER SET search_path = '' AS $$
 SELECT coalesce(
     p_provenance_complete IS TRUE
     AND p_item_root_ids IS NOT NULL
     AND p_rank_root_ids IS NOT NULL
     AND p_denied_roots IS NOT NULL
     AND pg_catalog.array_position(p_item_root_ids, NULL::uuid) IS NULL
     AND pg_catalog.array_position(p_rank_root_ids, NULL::uuid) IS NULL
     AND pg_catalog.array_position(p_denied_roots, NULL::uuid) IS NULL
     AND NOT (p_item_root_ids && p_denied_roots)
     AND NOT (p_rank_root_ids && p_denied_roots),
     FALSE
 )
$$;
REVOKE ALL ON FUNCTION public.cj_v4_slot_visible_against(uuid[], uuid[], boolean, uuid[]) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.cj_v4_slot_visible_against(uuid[], uuid[], boolean, uuid[])
    TO cj_m1_runtime, cj_local_cleanup;

-- Authoritative fail-closed visibility helper checking:
--   1. non-NULL inputs & provenance_complete = true (Case #10)
--   2. double-GUC scope match & active account fence (Case #22)
--   3. item_root_ids / rank_root_ids disjoint from cj_v4_revoked_root (Cases #07, #08, #09, #19)
--   4. item_root_ids / rank_root_ids disjoint from 0044 cj_memory_erasure_fence (Case #19)
CREATE FUNCTION public.cj_v4_slot_visible(
    p_scope text,
    p_item_root_ids uuid[],
    p_rank_root_ids uuid[],
    p_provenance_complete boolean
) RETURNS boolean
 LANGUAGE plpgsql STABLE SECURITY INVOKER SET search_path = '' AS $$
DECLARE
    v_msg_scope text;
    v_scope_digest text;
    v_all_roots uuid[];
BEGIN
    IF p_scope IS NULL
       OR p_item_root_ids IS NULL
       OR p_rank_root_ids IS NULL
       OR p_provenance_complete IS DISTINCT FROM TRUE THEN
        RETURN FALSE;
    END IF;
    IF pg_catalog.array_position(p_item_root_ids, NULL::uuid) IS NOT NULL
       OR pg_catalog.array_position(p_rank_root_ids, NULL::uuid) IS NOT NULL THEN
        RETURN FALSE;
    END IF;

    IF current_user = 'cj_m1_runtime' THEN
        IF public.cj_v4_scope_matches(p_scope) IS DISTINCT FROM TRUE THEN
            RETURN FALSE;
        END IF;
        IF public.cj_account_scope_current(p_scope) IS DISTINCT FROM TRUE THEN
            RETURN FALSE;
        END IF;
        v_msg_scope := nullif(pg_catalog.current_setting('cj.message_scope', true), '');
        IF v_msg_scope IS NULL THEN
            RETURN FALSE;
        END IF;
        v_scope_digest := pg_catalog.encode(
            pg_catalog.sha256(pg_catalog.convert_to(v_msg_scope, 'UTF8')),
            'hex'
        );
    ELSE
        IF EXISTS (
            SELECT 1 FROM public.cj_account_fence f
             WHERE f.namespace_digests ? pg_catalog.encode(
                 pg_catalog.sha256(pg_catalog.convert_to(p_scope, 'UTF8')),
                 'hex'
             )
        ) THEN
            RETURN FALSE;
        END IF;
        v_msg_scope := nullif(pg_catalog.current_setting('cj.message_scope', true), '');
        IF v_msg_scope IS NOT NULL AND public.cj_v4_trip_scope_for(v_msg_scope) = p_scope THEN
            v_scope_digest := pg_catalog.encode(
                pg_catalog.sha256(pg_catalog.convert_to(v_msg_scope, 'UTF8')),
                'hex'
            );
        END IF;
    END IF;

    v_all_roots := p_item_root_ids || p_rank_root_ids;
    IF coalesce(pg_catalog.array_length(v_all_roots, 1), 0) = 0 THEN
        RETURN TRUE;
    END IF;

    IF EXISTS (
        SELECT 1
          FROM public.cj_v4_revoked_root r
         WHERE r.scope = p_scope
           AND r.root_id = ANY(v_all_roots)
    ) THEN
        RETURN FALSE;
    END IF;

    IF v_scope_digest IS NOT NULL AND EXISTS (
        SELECT 1
          FROM public.cj_memory_erasure_fence f
         WHERE f.scope_digest = v_scope_digest
           AND f.kind IN ('item', 'source', 'operation', 'message', 'decision')
           AND f.reference_sha256 = ANY(
               ARRAY(
                   SELECT pg_catalog.encode(
                       pg_catalog.sha256(pg_catalog.convert_to(u::text, 'UTF8')),
                       'hex'
                   )
                   FROM pg_catalog.unnest(v_all_roots) AS u
               )
           )
    ) THEN
        RETURN FALSE;
    END IF;

    RETURN TRUE;
END;
$$;
REVOKE ALL ON FUNCTION public.cj_v4_slot_visible(text, uuid[], uuid[], boolean) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.cj_v4_slot_visible(text, uuid[], uuid[], boolean)
    TO cj_m1_runtime, cj_local_cleanup;

-- Fail-closed payload replay visibility check: requires unerased, unexpired registered payload
-- whose provenance closure passes cj_v4_slot_visible.
CREATE FUNCTION public.cj_v4_payload_visible(
    p_scope text,
    p_payload_ref uuid
) RETURNS boolean
 LANGUAGE sql STABLE SECURITY INVOKER SET search_path = '' AS $$
 SELECT coalesce(
     p_scope IS NOT NULL
     AND p_payload_ref IS NOT NULL
     AND EXISTS (
         SELECT 1
           FROM public.cj_v4_payload_registry p
          WHERE p.scope = p_scope
            AND p.payload_ref = p_payload_ref
            AND p.erased_at IS NULL
            AND p.payload_bytes IS NOT NULL
            AND p.expires_at > pg_catalog.clock_timestamp()
            AND public.cj_v4_slot_visible(p.scope, p.item_root_ids, p.rank_root_ids, p.provenance_complete)
     ),
     FALSE
 )
$$;
REVOKE ALL ON FUNCTION public.cj_v4_payload_visible(text, uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.cj_v4_payload_visible(text, uuid) TO cj_m1_runtime, cj_local_cleanup;

-- Per-item ('memory') cleanup function for cj_local_cleanup:
-- Records irreversible root revocations, blanks matching registered payloads, and preserves
-- cj_decision_slot tombstones without deleting or renumbering ordinals (Cases #07, #08, #09, #19).
CREATE FUNCTION public.cj_v4_cleanup_erase_roots(
    p_scope text,
    p_root_ids uuid[],
    p_reason text DEFAULT 'memory_erasure'
) RETURNS jsonb
 LANGUAGE plpgsql VOLATILE SECURITY INVOKER SET search_path = '' AS $$
DECLARE
    v_op_id text;
    v_roots_revoked integer := 0;
    v_payloads_erased integer := 0;
    v_slots_invalidated integer := 0;
BEGIN
    IF current_user <> 'cj_local_cleanup' THEN
        RAISE EXCEPTION USING ERRCODE = '42501', MESSAGE = 'dedicated cleanup role required';
    END IF;
    IF p_scope IS NULL
       OR p_scope IS DISTINCT FROM nullif(pg_catalog.current_setting('cj.cleanup_scope', true), '')
       OR pg_catalog.current_setting('cj.cleanup_purpose', true) IS DISTINCT FROM 'memory' THEN
        RAISE EXCEPTION USING ERRCODE = '42501', MESSAGE = 'v4 memory cleanup scope binding required';
    END IF;
    v_op_id := nullif(pg_catalog.current_setting('cj.cleanup_operation', true), '');
    IF v_op_id IS NULL OR NOT EXISTS (
        SELECT 1 FROM public.cj_cleanup_operation o
         WHERE o.subject_digest = nullif(pg_catalog.current_setting('cj.cleanup_subject', true), '')
           AND o.operation_id = v_op_id
           AND o.purpose = 'memory'
           AND NOT o.blocked
    ) THEN
        RAISE EXCEPTION USING ERRCODE = '42501', MESSAGE = 'active unblocked memory cleanup operation required';
    END IF;
    IF p_root_ids IS NULL
       OR coalesce(pg_catalog.array_length(p_root_ids, 1), 0) = 0
       OR pg_catalog.array_position(p_root_ids, NULL::uuid) IS NOT NULL THEN
        RAISE EXCEPTION USING ERRCODE = '22023', MESSAGE = 'non-empty root_ids without NULL required';
    END IF;

    INSERT INTO public.cj_v4_revoked_root (scope, root_id, reason, operation_ref)
    SELECT p_scope, u, p_reason, v_op_id
      FROM pg_catalog.unnest(p_root_ids) AS u
    ON CONFLICT (scope, root_id) DO NOTHING;
    GET DIAGNOSTICS v_roots_revoked = ROW_COUNT;

    UPDATE public.cj_v4_payload_registry
       SET payload_bytes = NULL,
           erased_at = pg_catalog.clock_timestamp()
     WHERE scope = p_scope
       AND erased_at IS NULL
       AND (item_root_ids && p_root_ids OR rank_root_ids && p_root_ids);
    GET DIAGNOSTICS v_payloads_erased = ROW_COUNT;

    SELECT pg_catalog.count(*)::integer
      INTO v_slots_invalidated
      FROM public.cj_decision_slot
     WHERE scope = p_scope
       AND (item_root_ids && p_root_ids OR rank_root_ids && p_root_ids);

    RETURN pg_catalog.jsonb_build_object(
        'roots_revoked', v_roots_revoked,
        'payloads_erased', v_payloads_erased,
        'slots_invalidated', v_slots_invalidated
    );
END;
$$;
REVOKE ALL ON FUNCTION public.cj_v4_cleanup_erase_roots(text, uuid[], text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.cj_v4_cleanup_erase_roots(text, uuid[], text) TO cj_local_cleanup;

-- Full account ('account') physical cleanup function for cj_local_cleanup:
-- Requires an active unblocked 'account' cleanup operation AND an installed cj_account_fence
-- covering p_scope before deleting all 7 v4 account-scoped tables in FK child-to-parent order
-- and verifying physical emptiness.
CREATE FUNCTION public.cj_v4_cleanup_purge_account(p_scope text) RETURNS jsonb
 LANGUAGE plpgsql VOLATILE SECURITY INVOKER SET search_path = '' AS $$
DECLARE
    v_op_id text;
    v_subject text;
    v_events integer := 0;
    v_bindings integer := 0;
    v_slots integer := 0;
    v_frames integer := 0;
    v_episodes integer := 0;
    v_payloads integer := 0;
    v_revoked integer := 0;
BEGIN
    IF current_user <> 'cj_local_cleanup' THEN
        RAISE EXCEPTION USING ERRCODE = '42501', MESSAGE = 'dedicated cleanup role required';
    END IF;
    IF p_scope IS NULL
       OR p_scope IS DISTINCT FROM nullif(pg_catalog.current_setting('cj.cleanup_scope', true), '')
       OR pg_catalog.current_setting('cj.cleanup_purpose', true) IS DISTINCT FROM 'account' THEN
        RAISE EXCEPTION USING ERRCODE = '42501', MESSAGE = 'v4 account cleanup scope binding required';
    END IF;
    v_subject := nullif(pg_catalog.current_setting('cj.cleanup_subject', true), '');
    v_op_id := nullif(pg_catalog.current_setting('cj.cleanup_operation', true), '');
    IF v_subject IS NULL OR v_op_id IS NULL OR NOT EXISTS (
        SELECT 1 FROM public.cj_cleanup_operation o
         WHERE o.subject_digest = v_subject
           AND o.operation_id = v_op_id
           AND o.purpose = 'account'
           AND NOT o.blocked
    ) THEN
        RAISE EXCEPTION USING ERRCODE = '42501', MESSAGE = 'active unblocked account cleanup operation required';
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM public.cj_account_fence f
         WHERE f.subject_digest = v_subject
           AND f.operation_id = v_op_id
           AND f.namespace_digests ? pg_catalog.encode(
               pg_catalog.sha256(pg_catalog.convert_to(p_scope, 'UTF8')),
               'hex'
           )
    ) THEN
        RAISE EXCEPTION USING ERRCODE = '42501', MESSAGE = 'account retirement fence required before v4 purge';
    END IF;

    DELETE FROM public.cj_turn_event WHERE scope = p_scope;
    GET DIAGNOSTICS v_events = ROW_COUNT;

    DELETE FROM public.cj_turn_binding WHERE scope = p_scope;
    GET DIAGNOSTICS v_bindings = ROW_COUNT;

    DELETE FROM public.cj_decision_slot WHERE scope = p_scope;
    GET DIAGNOSTICS v_slots = ROW_COUNT;

    DELETE FROM public.cj_focus_frame WHERE scope = p_scope;
    GET DIAGNOSTICS v_frames = ROW_COUNT;

    DELETE FROM public.cj_dialogue_episode WHERE scope = p_scope;
    GET DIAGNOSTICS v_episodes = ROW_COUNT;

    DELETE FROM public.cj_v4_payload_registry WHERE scope = p_scope;
    GET DIAGNOSTICS v_payloads = ROW_COUNT;

    DELETE FROM public.cj_v4_revoked_root WHERE scope = p_scope;
    GET DIAGNOSTICS v_revoked = ROW_COUNT;

    IF EXISTS (SELECT 1 FROM public.cj_turn_event WHERE scope = p_scope)
       OR EXISTS (SELECT 1 FROM public.cj_turn_binding WHERE scope = p_scope)
       OR EXISTS (SELECT 1 FROM public.cj_decision_slot WHERE scope = p_scope)
       OR EXISTS (SELECT 1 FROM public.cj_focus_frame WHERE scope = p_scope)
       OR EXISTS (SELECT 1 FROM public.cj_dialogue_episode WHERE scope = p_scope)
       OR EXISTS (SELECT 1 FROM public.cj_v4_payload_registry WHERE scope = p_scope)
       OR EXISTS (SELECT 1 FROM public.cj_v4_revoked_root WHERE scope = p_scope) THEN
        RAISE EXCEPTION USING ERRCODE = '42501', MESSAGE = 'v4 focus physical cleanup unconfirmed';
    END IF;

    RETURN pg_catalog.jsonb_build_object(
        'cj_turn_event', v_events,
        'cj_turn_binding', v_bindings,
        'cj_decision_slot', v_slots,
        'cj_focus_frame', v_frames,
        'cj_dialogue_episode', v_episodes,
        'cj_v4_payload_registry', v_payloads,
        'cj_v4_revoked_root', v_revoked
    );
END;
$$;
REVOKE ALL ON FUNCTION public.cj_v4_cleanup_purge_account(text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.cj_v4_cleanup_purge_account(text) TO cj_local_cleanup;
