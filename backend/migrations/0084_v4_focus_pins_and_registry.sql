-- local runtime only: Build 109 (G2C v4 Focus-First Architecture, Phase 1-A, Batch 3).
-- Instance-bound restore-fence pin verification table and fail-closed schema/RLS/privilege/policy/
-- pin readiness gate (Case #23).
--
-- Security model:
--   * public.cj_v4_restore_fence_pin starts EMPTY so fresh-cluster bootstrap and empty down/up
--     verification pass cleanly; cj_v4_restore_fence_ready(...) fails closed (returns FALSE)
--     until the operator reconciles the restore fences on the live database instance and stamps
--     the current cj.deployment_identity.instance + pinned storage-registry SHA-256.
--   * Any backup restore or instance rotation changes cj.deployment_identity.instance, so stale
--     pin rows copied from old backups automatically fail closed until re-reconciled.
--   * Zero PII: stores only singleton flag, deployment_instance UUID, 64-hex storage-registry
--     SHA-256, schema version, required fence table inventory, and database reconciliation timestamp.
--   * ENABLE + FORCE ROW LEVEL SECURITY; cj_m1_runtime and cj_local_cleanup hold SELECT only;
--     no write/truncate privilege for any application role; no SECURITY DEFINER, no new role.

CREATE TABLE public.cj_v4_restore_fence_pin (
    singleton boolean PRIMARY KEY DEFAULT true CHECK (singleton),
    deployment_instance uuid NOT NULL,
    registry_sha256 text NOT NULL CHECK (registry_sha256 ~ '^[0-9a-f]{64}$'),
    schema_version integer NOT NULL CHECK (schema_version >= 84),
    required_fence_tables text[] NOT NULL CHECK (
        CASE
            WHEN pg_catalog.array_ndims(required_fence_tables) IS DISTINCT FROM 1 THEN FALSE
            WHEN pg_catalog.array_position(required_fence_tables, NULL::text) IS NOT NULL THEN FALSE
            ELSE required_fence_tables @> ARRAY[
                'cj_account_fence',
                'cj_memory_erasure_fence',
                'cj_memory_history_fence',
                'cj_run_payload_erasure',
                'cj_v4_revoked_root'
            ]::text[]
        END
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

-- Allow cj_local_cleanup to verify cj.deployment_identity.instance inside SECURITY INVOKER
-- cj_v4_restore_fence_ready(...) without widening access to any other cj schema object.
GRANT USAGE ON SCHEMA cj TO cj_local_cleanup;
GRANT SELECT (singleton, instance) ON cj.deployment_identity TO cj_local_cleanup;

-- Fail-closed schema, role safety, FORCE RLS, column-level least-privilege, function-privilege,
-- and pg_policies contract verifier across all v4 and fence tables.
CREATE FUNCTION public.cj_v4_schema_contract_check() RETURNS boolean
 LANGUAGE plpgsql STABLE SECURITY INVOKER SET search_path = '' AS $$
DECLARE
    v_table text;
    v_role text;
    v_rls_forced boolean;
    v_role_safe boolean;
    v_other_role_count integer;
    v_fence_tables CONSTANT text[] := ARRAY[
        'cj_account_fence',
        'cj_memory_erasure_fence',
        'cj_memory_history_fence',
        'cj_run_payload_erasure',
        'cj_v4_revoked_root'
    ];
    v_v4_account_tables CONSTANT text[] := ARRAY[
        'cj_dialogue_episode',
        'cj_focus_frame',
        'cj_decision_slot',
        'cj_turn_binding',
        'cj_turn_event',
        'cj_v4_payload_registry',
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
BEGIN
    -- 1. Core runtime/cleanup roles and every cj_ops_*/cj_signin_*/cj_account_* role must exist
    --    and hold neither SUPERUSER nor BYPASSRLS.
    FOREACH v_role IN ARRAY ARRAY['cj_m1_runtime', 'cj_local_cleanup'] LOOP
        SELECT (NOT r.rolsuper AND NOT r.rolbypassrls)
          INTO v_role_safe
          FROM pg_catalog.pg_roles r
         WHERE r.rolname = v_role;
        IF v_role_safe IS DISTINCT FROM TRUE THEN
            RETURN FALSE;
        END IF;
    END LOOP;

    SELECT pg_catalog.count(*)::integer,
           coalesce(pg_catalog.bool_and(NOT r.rolsuper AND NOT r.rolbypassrls), FALSE)
      INTO v_other_role_count, v_role_safe
      FROM pg_catalog.pg_roles r
     WHERE r.rolname ~ '^cj_(ops_|signin_|account_)';
    IF v_other_role_count < 7 OR v_role_safe IS DISTINCT FROM TRUE THEN
        RETURN FALSE;
    END IF;

    -- 2. All fence tables must exist with ENABLE + FORCE ROW LEVEL SECURITY.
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

    -- 3. All 8 v4 tables must exist with ENABLE + FORCE RLS and exact column/table privileges.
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

        -- Runtime must never hold UPDATE (table or column), DELETE, or TRUNCATE on any v4 table.
        IF pg_catalog.has_any_column_privilege('cj_m1_runtime', 'public.' || v_table, 'UPDATE')
           OR pg_catalog.has_table_privilege('cj_m1_runtime', 'public.' || v_table, 'DELETE')
           OR pg_catalog.has_table_privilege('cj_m1_runtime', 'public.' || v_table, 'TRUNCATE') THEN
            RETURN FALSE;
        END IF;

        -- Runtime must never hold INSERT (table or column) on the operator-reconciled restore fence pin.
        IF v_table = 'cj_v4_restore_fence_pin'
           AND pg_catalog.has_any_column_privilege('cj_m1_runtime', 'public.' || v_table, 'INSERT') THEN
            RETURN FALSE;
        END IF;

        -- cj_local_cleanup exact least-privilege enforcement (catches column-level escalation too).
        IF pg_catalog.has_table_privilege('cj_local_cleanup', 'public.' || v_table, 'TRUNCATE') THEN
            RETURN FALSE;
        END IF;
        IF v_table = 'cj_v4_restore_fence_pin' THEN
            IF pg_catalog.has_any_column_privilege('cj_local_cleanup', 'public.' || v_table, 'INSERT')
               OR pg_catalog.has_any_column_privilege('cj_local_cleanup', 'public.' || v_table, 'UPDATE')
               OR pg_catalog.has_table_privilege('cj_local_cleanup', 'public.' || v_table, 'DELETE') THEN
                RETURN FALSE;
            END IF;
        ELSIF v_table = 'cj_v4_revoked_root' THEN
            IF pg_catalog.has_any_column_privilege('cj_local_cleanup', 'public.' || v_table, 'UPDATE') THEN
                RETURN FALSE;
            END IF;
        ELSIF v_table = 'cj_v4_payload_registry' THEN
            IF pg_catalog.has_any_column_privilege('cj_local_cleanup', 'public.' || v_table, 'INSERT') THEN
                RETURN FALSE;
            END IF;
            IF EXISTS (
                SELECT 1
                  FROM pg_catalog.pg_attribute a
                  JOIN pg_catalog.pg_class c ON c.oid = a.attrelid
                  JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
                 WHERE n.nspname = 'public'
                   AND c.relname = 'cj_v4_payload_registry'
                   AND a.attnum > 0
                   AND NOT a.attisdropped
                   AND a.attname NOT IN ('payload_bytes', 'erased_at')
                   AND pg_catalog.has_column_privilege('cj_local_cleanup', c.oid, a.attnum, 'UPDATE')
            ) THEN
                RETURN FALSE;
            END IF;
        ELSE
            IF pg_catalog.has_any_column_privilege('cj_local_cleanup', 'public.' || v_table, 'INSERT')
               OR pg_catalog.has_any_column_privilege('cj_local_cleanup', 'public.' || v_table, 'UPDATE') THEN
                RETURN FALSE;
            END IF;
        END IF;

        -- PUBLIC must hold zero table or column privileges on any v4 table.
        IF pg_catalog.has_any_column_privilege('public', 'public.' || v_table, 'SELECT')
           OR pg_catalog.has_any_column_privilege('public', 'public.' || v_table, 'INSERT')
           OR pg_catalog.has_any_column_privilege('public', 'public.' || v_table, 'UPDATE')
           OR pg_catalog.has_table_privilege('public', 'public.' || v_table, 'DELETE')
           OR pg_catalog.has_table_privilege('public', 'public.' || v_table, 'TRUNCATE') THEN
            RETURN FALSE;
        END IF;

        -- Unrelated ops/signin/account roles (present and future) must hold zero table or column privileges.
        FOR v_role IN
            SELECT r.rolname
              FROM pg_catalog.pg_roles r
             WHERE r.rolname ~ '^cj_(ops_|signin_|account_)'
        LOOP
            IF pg_catalog.has_any_column_privilege(v_role, 'public.' || v_table, 'SELECT')
               OR pg_catalog.has_any_column_privilege(v_role, 'public.' || v_table, 'INSERT')
               OR pg_catalog.has_any_column_privilege(v_role, 'public.' || v_table, 'UPDATE')
               OR pg_catalog.has_table_privilege(v_role, 'public.' || v_table, 'DELETE')
               OR pg_catalog.has_table_privilege(v_role, 'public.' || v_table, 'TRUNCATE') THEN
                RETURN FALSE;
            END IF;
        END LOOP;
    END LOOP;

    -- 4. Policy completeness & tamper check across all 7 account-scoped v4 tables.
    FOREACH v_table IN ARRAY v_v4_account_tables LOOP
        -- Must have RESTRICTIVE account_retired policy for cj_m1_runtime.
        IF NOT EXISTS (
            SELECT 1
              FROM pg_catalog.pg_policies p
             WHERE p.schemaname = 'public'
               AND p.tablename = v_table
               AND p.policyname = 'account_retired'
               AND p.permissive = 'RESTRICTIVE'
               AND p.cmd = 'ALL'
               AND 'cj_m1_runtime'::name = ANY(p.roles)
               AND p.qual ILIKE '%cj_account_scope_current%'
               AND p.with_check ILIKE '%cj_account_scope_current%'
        ) THEN
            RETURN FALSE;
        END IF;

        -- Must have PERMISSIVE <table_name>_owner policy for cj_m1_runtime enforcing cj_v4_scope_matches.
        IF NOT EXISTS (
            SELECT 1
              FROM pg_catalog.pg_policies p
             WHERE p.schemaname = 'public'
               AND p.tablename = v_table
               AND p.policyname = v_table || '_owner'
               AND p.permissive = 'PERMISSIVE'
               AND p.cmd = 'ALL'
               AND 'cj_m1_runtime'::name = ANY(p.roles)
               AND p.qual ILIKE '%cj_v4_scope_matches%'
               AND p.with_check ILIKE '%cj_v4_scope_matches%'
        ) THEN
            RETURN FALSE;
        END IF;

        -- Reject any rogue permissive policy granted to cj_m1_runtime or public.
        IF EXISTS (
            SELECT 1
              FROM pg_catalog.pg_policies p
             WHERE p.schemaname = 'public'
               AND p.tablename = v_table
               AND p.permissive = 'PERMISSIVE'
               AND ('cj_m1_runtime'::name = ANY(p.roles) OR 'public'::name = ANY(p.roles))
               AND p.policyname <> v_table || '_owner'
        ) THEN
            RETURN FALSE;
        END IF;

        -- Must have frozen-plan cleanup SELECT and account-fence-bound cleanup DELETE policies.
        IF NOT EXISTS (
            SELECT 1
              FROM pg_catalog.pg_policies p
             WHERE p.schemaname = 'public'
               AND p.tablename = v_table
               AND p.policyname = 'cj_cleanup_owner'
               AND p.permissive = 'PERMISSIVE'
               AND p.cmd = 'SELECT'
               AND 'cj_local_cleanup'::name = ANY(p.roles)
               AND p.qual ILIKE '%cj_v4_cleanup_plan_matches%'
        ) THEN
            RETURN FALSE;
        END IF;

        IF NOT EXISTS (
            SELECT 1
              FROM pg_catalog.pg_policies p
             WHERE p.schemaname = 'public'
               AND p.tablename = v_table
               AND p.policyname = 'cj_cleanup_delete'
               AND p.permissive = 'PERMISSIVE'
               AND p.cmd = 'DELETE'
               AND 'cj_local_cleanup'::name = ANY(p.roles)
               AND p.qual ILIKE '%cj_v4_cleanup_account_delete_allowed%'
        ) THEN
            RETURN FALSE;
        END IF;

        -- Reject any rogue permissive policy for cj_local_cleanup outside the audited allowlist.
        IF EXISTS (
            SELECT 1
              FROM pg_catalog.pg_policies p
             WHERE p.schemaname = 'public'
               AND p.tablename = v_table
               AND p.permissive = 'PERMISSIVE'
               AND 'cj_local_cleanup'::name = ANY(p.roles)
               AND p.policyname NOT IN (
                   'cj_cleanup_owner',
                   'cj_cleanup_delete',
                   'cj_cleanup_insert',
                   'cj_cleanup_memory_erase',
                   'cj_cleanup_memory_read'
               )
        ) THEN
            RETURN FALSE;
        END IF;
    END LOOP;

    -- Restore fence pin policy integrity: only cj_v4_restore_fence_pin_read for SELECT to runtime & cleanup.
    IF NOT EXISTS (
        SELECT 1
          FROM pg_catalog.pg_policies p
         WHERE p.schemaname = 'public'
           AND p.tablename = 'cj_v4_restore_fence_pin'
           AND p.policyname = 'cj_v4_restore_fence_pin_read'
           AND p.permissive = 'PERMISSIVE'
           AND p.cmd = 'SELECT'
           AND 'cj_m1_runtime'::name = ANY(p.roles)
           AND 'cj_local_cleanup'::name = ANY(p.roles)
           AND pg_catalog.cardinality(p.roles) = 2
    ) OR EXISTS (
        SELECT 1
          FROM pg_catalog.pg_policies p
         WHERE p.schemaname = 'public'
           AND p.tablename = 'cj_v4_restore_fence_pin'
           AND p.policyname <> 'cj_v4_restore_fence_pin_read'
    ) THEN
        RETURN FALSE;
    END IF;

    -- 5. Visibility helpers must never be executable by PUBLIC or cj_local_cleanup.
    IF pg_catalog.has_function_privilege('public', 'public.cj_v4_slot_visible(text, uuid[], uuid[], boolean)', 'EXECUTE')
       OR pg_catalog.has_function_privilege('cj_local_cleanup', 'public.cj_v4_slot_visible(text, uuid[], uuid[], boolean)', 'EXECUTE')
       OR pg_catalog.has_function_privilege('public', 'public.cj_v4_payload_visible(text, uuid)', 'EXECUTE')
       OR pg_catalog.has_function_privilege('cj_local_cleanup', 'public.cj_v4_payload_visible(text, uuid)', 'EXECUTE') THEN
        RETURN FALSE;
    END IF;

    RETURN TRUE;
END;
$$;
REVOKE ALL ON FUNCTION public.cj_v4_schema_contract_check() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.cj_v4_schema_contract_check() TO cj_m1_runtime, cj_local_cleanup;

-- Fail-closed readiness check for post-restore serving (Case #23):
-- Returns TRUE only when:
--   1. p_expected_registry_sha256 is a valid 64-hex digest and p_min_schema_version >= 84,
--   2. cj_v4_schema_contract_check() passes (roles, FORCE RLS, column/table grants, pg_policies),
--   3. cj.deployment_identity singleton instance exists,
--   4. cj_v4_restore_fence_pin holds the reconciled singleton row whose deployment_instance matches
--      the live cj.deployment_identity.instance, registry_sha256 matches p_expected_registry_sha256,
--      schema_version >= p_min_schema_version, and every required fence table exists with FORCE RLS.
CREATE FUNCTION public.cj_v4_restore_fence_ready(
    p_expected_registry_sha256 text,
    p_min_schema_version integer DEFAULT 84
) RETURNS boolean
 LANGUAGE plpgsql STABLE SECURITY INVOKER SET search_path = '' AS $$
DECLARE
    v_current_instance uuid;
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

    SELECT d.instance
      INTO v_current_instance
      FROM cj.deployment_identity d
     WHERE d.singleton = true;

    IF NOT FOUND OR v_current_instance IS NULL THEN
        RETURN FALSE;
    END IF;

    SELECT deployment_instance, registry_sha256, schema_version, required_fence_tables
      INTO v_pin
      FROM public.cj_v4_restore_fence_pin
     WHERE singleton = true;

    IF NOT FOUND THEN
        RETURN FALSE;
    END IF;

    IF v_pin.deployment_instance IS DISTINCT FROM v_current_instance
       OR v_pin.registry_sha256 IS DISTINCT FROM p_expected_registry_sha256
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
