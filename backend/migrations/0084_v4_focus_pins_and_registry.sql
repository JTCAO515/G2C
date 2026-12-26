-- local runtime only: Build 109 (G2C v4 Focus-First Architecture, Phase 1-A, Batch 3).
-- Restore-fence pin verification table and fail-closed schema/RLS/pin readiness gate (Case #23).
--
-- Security model:
--   * public.cj_v4_restore_fence_pin starts EMPTY so fresh-cluster bootstrap and empty down/up
--     verification pass cleanly; cj_v4_restore_fence_ready(...) fails closed (returns FALSE)
--     until the operator reconciles the restore fences and stamps the pinned storage-registry SHA-256.
--   * Zero PII: stores only singleton flag, 64-hex storage-registry SHA-256, schema version,
--     required fence table inventory, and database reconciliation timestamp.
--   * ENABLE + FORCE ROW LEVEL SECURITY; cj_m1_runtime and cj_local_cleanup hold SELECT only;
--     no write/truncate privilege for any application role; no SECURITY DEFINER, no new role.

CREATE TABLE public.cj_v4_restore_fence_pin (
    singleton boolean PRIMARY KEY DEFAULT true CHECK (singleton),
    registry_sha256 text NOT NULL CHECK (registry_sha256 ~ '^[0-9a-f]{64}$'),
    schema_version integer NOT NULL CHECK (schema_version >= 84),
    required_fence_tables text[] NOT NULL CHECK (
        required_fence_tables @> ARRAY[
            'cj_account_fence',
            'cj_memory_erasure_fence',
            'cj_memory_history_fence',
            'cj_run_payload_erasure',
            'cj_v4_revoked_root'
        ]::text[]
        AND pg_catalog.array_position(required_fence_tables, NULL::text) IS NULL
    ),
    reconciled_at timestamptz NOT NULL DEFAULT pg_catalog.clock_timestamp(),
    CHECK (pg_catalog.isfinite(reconciled_at))
);

CREATE TRIGGER cj_v4_restore_fence_pin_no_truncate
    BEFORE TRUNCATE ON public.cj_v4_restore_fence_pin
    FOR EACH STATEMENT EXECUTE FUNCTION public.cj_v4_focus_immutable();

ALTER TABLE public.cj_v4_restore_fence_pin ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.cj_v4_restore_fence_pin FORCE ROW LEVEL SECURITY;
REVOKE ALL ON public.cj_v4_restore_fence_pin FROM PUBLIC;

CREATE POLICY cj_v4_restore_fence_pin_read ON public.cj_v4_restore_fence_pin
    FOR SELECT TO cj_m1_runtime, cj_local_cleanup
    USING (true);
GRANT SELECT ON public.cj_v4_restore_fence_pin TO cj_m1_runtime, cj_local_cleanup;

-- Fail-closed schema, FORCE RLS, and least-privilege contract verifier across all v4 and fence tables.
CREATE FUNCTION public.cj_v4_schema_contract_check() RETURNS boolean
 LANGUAGE plpgsql STABLE SECURITY INVOKER SET search_path = '' AS $$
DECLARE
    v_table text;
    v_role text;
    v_rls_forced boolean;
    v_fence_tables CONSTANT text[] := ARRAY[
        'cj_account_fence',
        'cj_memory_erasure_fence',
        'cj_memory_history_fence',
        'cj_run_payload_erasure',
        'cj_v4_revoked_root'
    ];
    v_v4_tables CONSTANT text[] := ARRAY[
        'cj_dialogue_episode',
        'cj_focus_frame',
        'cj_decision_slot',
        'cj_turn_binding',
        'cj_turn_event',
        'cj_v4_payload_registry',
        'cj_v4_revoked_root',
        'cj_v4_restore_fence_pin'
    ];
    v_zero_access_roles CONSTANT text[] := ARRAY[
        'cj_ops_console',
        'cj_ops_metrics_ro',
        'cj_ops_feedback_ro',
        'cj_signin_worker',
        'cj_signin_admin',
        'cj_signin_email_match',
        'cj_account_provisioner'
    ];
BEGIN
    FOREACH v_table IN ARRAY v_fence_tables LOOP
        SELECT c.relrowsecurity AND c.relforcerowsecurity
          INTO v_rls_forced
          FROM pg_catalog.pg_class c
          JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
         WHERE n.nspname = 'public'
           AND c.relname = v_table
           AND c.relkind = 'r';
        IF v_rls_forced IS DISTINCT FROM TRUE THEN
            RETURN FALSE;
        END IF;
    END LOOP;

    FOREACH v_table IN ARRAY v_v4_tables LOOP
        SELECT c.relrowsecurity AND c.relforcerowsecurity
          INTO v_rls_forced
          FROM pg_catalog.pg_class c
          JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
         WHERE n.nspname = 'public'
           AND c.relname = v_table
           AND c.relkind = 'r';
        IF v_rls_forced IS DISTINCT FROM TRUE THEN
            RETURN FALSE;
        END IF;

        -- Runtime must never hold UPDATE, DELETE, or TRUNCATE on any v4 table.
        IF pg_catalog.has_table_privilege('cj_m1_runtime', 'public.' || v_table, 'UPDATE')
           OR pg_catalog.has_table_privilege('cj_m1_runtime', 'public.' || v_table, 'DELETE')
           OR pg_catalog.has_table_privilege('cj_m1_runtime', 'public.' || v_table, 'TRUNCATE') THEN
            RETURN FALSE;
        END IF;

        -- Runtime must never hold INSERT on the operator-reconciled restore fence pin.
        IF v_table = 'cj_v4_restore_fence_pin'
           AND pg_catalog.has_table_privilege('cj_m1_runtime', 'public.' || v_table, 'INSERT') THEN
            RETURN FALSE;
        END IF;

        -- PUBLIC must hold zero privileges on any v4 table.
        IF pg_catalog.has_table_privilege('public', 'public.' || v_table, 'SELECT')
           OR pg_catalog.has_table_privilege('public', 'public.' || v_table, 'INSERT')
           OR pg_catalog.has_table_privilege('public', 'public.' || v_table, 'UPDATE')
           OR pg_catalog.has_table_privilege('public', 'public.' || v_table, 'DELETE')
           OR pg_catalog.has_table_privilege('public', 'public.' || v_table, 'TRUNCATE') THEN
            RETURN FALSE;
        END IF;

        -- Unrelated ops/signin/provisioner roles must hold zero privileges on any v4 table.
        FOREACH v_role IN ARRAY v_zero_access_roles LOOP
            IF pg_catalog.has_table_privilege(v_role, 'public.' || v_table, 'SELECT')
               OR pg_catalog.has_table_privilege(v_role, 'public.' || v_table, 'INSERT')
               OR pg_catalog.has_table_privilege(v_role, 'public.' || v_table, 'UPDATE')
               OR pg_catalog.has_table_privilege(v_role, 'public.' || v_table, 'DELETE')
               OR pg_catalog.has_table_privilege(v_role, 'public.' || v_table, 'TRUNCATE') THEN
                RETURN FALSE;
            END IF;
        END LOOP;
    END LOOP;

    RETURN TRUE;
END;
$$;
REVOKE ALL ON FUNCTION public.cj_v4_schema_contract_check() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.cj_v4_schema_contract_check() TO cj_m1_runtime, cj_local_cleanup;

-- Fail-closed readiness check for post-restore serving (Case #23):
-- Returns TRUE only when:
--   1. p_expected_registry_sha256 is a valid 64-hex digest,
--   2. cj_v4_schema_contract_check() passes (all fence & v4 tables exist with FORCE RLS and exact grants),
--   3. cj_v4_restore_fence_pin holds the reconciled singleton row matching p_expected_registry_sha256
--      and p_min_schema_version, and every required fence table exists with FORCE RLS.
CREATE FUNCTION public.cj_v4_restore_fence_ready(
    p_expected_registry_sha256 text,
    p_min_schema_version integer DEFAULT 84
) RETURNS boolean
 LANGUAGE plpgsql STABLE SECURITY INVOKER SET search_path = '' AS $$
DECLARE
    v_pin record;
    v_table text;
    v_rls_forced boolean;
BEGIN
    IF p_expected_registry_sha256 IS NULL
       OR p_expected_registry_sha256 !~ '^[0-9a-f]{64}$'
       OR p_min_schema_version IS NULL
       OR p_min_schema_version < 84 THEN
        RETURN FALSE;
    END IF;

    IF public.cj_v4_schema_contract_check() IS DISTINCT FROM TRUE THEN
        RETURN FALSE;
    END IF;

    SELECT registry_sha256, schema_version, required_fence_tables
      INTO v_pin
      FROM public.cj_v4_restore_fence_pin
     WHERE singleton = true;

    IF NOT FOUND THEN
        RETURN FALSE;
    END IF;

    IF v_pin.registry_sha256 IS DISTINCT FROM p_expected_registry_sha256
       OR v_pin.schema_version < p_min_schema_version THEN
        RETURN FALSE;
    END IF;

    FOREACH v_table IN ARRAY v_pin.required_fence_tables LOOP
        SELECT c.relrowsecurity AND c.relforcerowsecurity
          INTO v_rls_forced
          FROM pg_catalog.pg_class c
          JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
         WHERE n.nspname = 'public'
           AND c.relname = v_table
           AND c.relkind = 'r';
        IF v_rls_forced IS DISTINCT FROM TRUE THEN
            RETURN FALSE;
        END IF;
    END LOOP;

    RETURN TRUE;
END;
$$;
REVOKE ALL ON FUNCTION public.cj_v4_restore_fence_ready(text, integer) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.cj_v4_restore_fence_ready(text, integer) TO cj_m1_runtime, cj_local_cleanup;
