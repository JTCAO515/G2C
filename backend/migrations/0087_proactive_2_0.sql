-- local runtime only: Build 114 Proactive 2.0 (#2969), in-trip 10-scenario proactive care engine.
-- Migration number locked to 0087 (0086 reserved for parallel LivePulse track).
-- Default off behind CJ_PROACTIVE_2_ENABLED=0 fail-closed switch. No existing table or role is changed.
--
-- Tables:
--   1. public.cj_proactive_device_tokens  (APNs alert / Live Activity push-to-start / update tokens;
--                                          SHA-256 device_install_hash only, zero PII; instant 410 revoke
--                                          and CLEANUP@1.1 erasure clearing apns_token)
--   2. public.cj_proactive_preferences    (opt-in remote push / Live Activity switches, quiet hours,
--                                          enabled/muted scenario lists S01..S10; physical delete on opt-out/cleanup)
--   3. public.cj_proactive_events         (idempotent (scope, dedupe_key) delivery state machine with
--                                          strict Zero-PII JSONB payload gate, <=4096B APNs cap,
--                                          SKIP LOCKED dispatch queue index, and CLEANUP@1.1 payload erasure)
--   4. public.cj_proactive_advisories     (public read-only temporary closure / crowd-limit fact table;
--                                          zero user scope, mandatory https:// sources and expires_on > checked_on)

CREATE TABLE public.cj_proactive_device_tokens (
    token_id text PRIMARY KEY CHECK (token_id ~ '^pt_[0-9a-f]{24}$'),
    scope text NOT NULL CHECK (char_length(scope) BETWEEN 1 AND 256),
    device_install_hash text NOT NULL CHECK (device_install_hash ~ '^[0-9a-f]{32,64}$'),
    token_kind text NOT NULL CHECK (
        token_kind IN ('alert', 'live_activity_push_to_start', 'live_activity_update')
    ),
    activity_id text CHECK (activity_id IS NULL OR activity_id ~ '^[A-Za-z0-9_.-]{1,64}$'),
    apns_token text CHECK (
        apns_token IS NULL
        OR (apns_token ~ '^[0-9a-fA-F]+$' AND char_length(apns_token) BETWEEN 64 AND 256)
    ),
    apns_env text NOT NULL CHECK (apns_env IN ('production', 'sandbox')),
    locale text NOT NULL DEFAULT 'en' CHECK (
        locale IN ('zh', 'en', 'fr', 'ja', 'ru', 'es', 'ko', 'de')
    ),
    utc_offset_minutes integer NOT NULL DEFAULT 480 CHECK (utc_offset_minutes BETWEEN -720 AND 840),
    last_seen_at timestamptz NOT NULL DEFAULT pg_catalog.clock_timestamp() CHECK (pg_catalog.isfinite(last_seen_at)),
    revoked_at timestamptz CHECK (revoked_at IS NULL OR pg_catalog.isfinite(revoked_at)),
    erased_at timestamptz CHECK (erased_at IS NULL OR pg_catalog.isfinite(erased_at)),
    created_at timestamptz NOT NULL DEFAULT pg_catalog.clock_timestamp() CHECK (pg_catalog.isfinite(created_at)),
    CONSTRAINT proactive_token_activity_id_shape CHECK (
        (token_kind = 'live_activity_update' AND activity_id IS NOT NULL)
        OR (token_kind <> 'live_activity_update' AND activity_id IS NULL)
    ),
    CONSTRAINT proactive_token_erased_cleared CHECK (
        (erased_at IS NULL AND apns_token IS NOT NULL)
        OR (erased_at IS NOT NULL AND apns_token IS NULL AND revoked_at IS NOT NULL)
    )
);

CREATE UNIQUE INDEX idx_cj_proactive_tokens_active_unique
    ON public.cj_proactive_device_tokens (scope, device_install_hash, token_kind, COALESCE(activity_id, ''))
    WHERE revoked_at IS NULL AND erased_at IS NULL;

CREATE INDEX idx_cj_proactive_tokens_scope_active
    ON public.cj_proactive_device_tokens (scope, token_kind, last_seen_at DESC)
    WHERE revoked_at IS NULL AND erased_at IS NULL;

CREATE TABLE public.cj_proactive_preferences (
    scope text PRIMARY KEY CHECK (char_length(scope) BETWEEN 1 AND 256),
    remote_push_enabled boolean NOT NULL DEFAULT false,
    live_activity_push_enabled boolean NOT NULL DEFAULT false,
    all_push_paused boolean NOT NULL DEFAULT false,
    quiet_start_min integer NOT NULL DEFAULT 1320 CHECK (quiet_start_min BETWEEN 0 AND 1439),
    quiet_end_min integer NOT NULL DEFAULT 450 CHECK (quiet_end_min BETWEEN 0 AND 1439),
    quiet_tz text NOT NULL DEFAULT 'Asia/Shanghai' CHECK (quiet_tz ~ '^[A-Za-z0-9_/+.-]{1,64}$'),
    enabled_scenarios text[] NOT NULL DEFAULT ARRAY[]::text[] CHECK (
        enabled_scenarios <@ ARRAY['S01','S02','S03','S04','S05','S06','S07','S08','S09','S10']::text[]
    ),
    muted_scenarios text[] NOT NULL DEFAULT ARRAY[]::text[] CHECK (
        muted_scenarios <@ ARRAY['S01','S02','S03','S04','S05','S06','S07','S08','S09','S10']::text[]
    ),
    updated_at timestamptz NOT NULL DEFAULT pg_catalog.clock_timestamp() CHECK (pg_catalog.isfinite(updated_at)),
    CONSTRAINT proactive_prefs_disjoint_scenarios CHECK (NOT (enabled_scenarios && muted_scenarios))
);

CREATE INDEX idx_cj_proactive_prefs_active_remote
    ON public.cj_proactive_preferences (updated_at DESC)
    WHERE remote_push_enabled AND NOT all_push_paused;

CREATE TABLE public.cj_proactive_events (
    event_id text PRIMARY KEY CHECK (event_id ~ '^pe_[0-9a-f]{24,32}$'),
    scope text NOT NULL CHECK (char_length(scope) BETWEEN 1 AND 256),
    scenario_id text NOT NULL CHECK (
        scenario_id IN ('S01','S02','S03','S04','S05','S06','S07','S08','S09','S10')
    ),
    dedupe_key text NOT NULL CHECK (char_length(dedupe_key) BETWEEN 3 AND 192),
    priority text NOT NULL CHECK (priority IN ('P0', 'P1', 'P2', 'P3')),
    state text NOT NULL CHECK (
        state IN (
            'CANDIDATE', 'SUPPRESSED_MUTED', 'SUPPRESSED_QUIET', 'SUPPRESSED_CAP',
            'DISPATCH_PENDING', 'DISPATCHED', 'FAILED_RETRYABLE', 'DEAD_LETTER',
            'ACTIONED', 'DISMISSED', 'EXPIRED'
        )
    ),
    delivery_channel text NOT NULL CHECK (
        delivery_channel IN ('apns_alert', 'apns_live_start', 'apns_live_update', 'apns_live_end', 'in_app_only')
    ),
    payload_json jsonb NOT NULL DEFAULT '{}'::jsonb CHECK (
        pg_catalog.jsonb_typeof(payload_json) = 'object'
        AND pg_catalog.octet_length(payload_json::text) <= 4096
    ),
    scheduled_at timestamptz NOT NULL DEFAULT pg_catalog.clock_timestamp() CHECK (pg_catalog.isfinite(scheduled_at)),
    dispatched_at timestamptz CHECK (dispatched_at IS NULL OR pg_catalog.isfinite(dispatched_at)),
    expires_at timestamptz NOT NULL CHECK (pg_catalog.isfinite(expires_at) AND expires_at >= scheduled_at),
    attempt_count integer NOT NULL DEFAULT 0 CHECK (attempt_count BETWEEN 0 AND 10),
    apns_id text CHECK (apns_id IS NULL OR apns_id ~ '^[0-9a-fA-F-]{16,64}$'),
    feedback_action text CHECK (
        feedback_action IS NULL OR feedback_action IN ('actioned', 'dismissed', 'muted_kind')
    ),
    erased_at timestamptz CHECK (erased_at IS NULL OR pg_catalog.isfinite(erased_at)),
    created_at timestamptz NOT NULL DEFAULT pg_catalog.clock_timestamp() CHECK (pg_catalog.isfinite(created_at)),
    updated_at timestamptz NOT NULL DEFAULT pg_catalog.clock_timestamp() CHECK (pg_catalog.isfinite(updated_at)),
    CONSTRAINT proactive_events_scope_dedupe_unique UNIQUE (scope, dedupe_key),
    CONSTRAINT proactive_events_erased_cleared CHECK (
        erased_at IS NULL OR (payload_json = '{}'::jsonb AND apns_id IS NULL)
    )
);

CREATE INDEX idx_cj_proactive_events_dispatch_queue
    ON public.cj_proactive_events (scheduled_at ASC)
    WHERE state IN ('DISPATCH_PENDING', 'FAILED_RETRYABLE') AND erased_at IS NULL;

CREATE INDEX idx_cj_proactive_events_scope_scenario_created
    ON public.cj_proactive_events (scope, scenario_id, created_at DESC);

CREATE INDEX idx_cj_proactive_events_scope_dispatched_at
    ON public.cj_proactive_events (scope, dispatched_at DESC)
    WHERE dispatched_at IS NOT NULL AND erased_at IS NULL;

CREATE INDEX idx_cj_proactive_events_expires_at
    ON public.cj_proactive_events (expires_at ASC)
    WHERE erased_at IS NULL;

CREATE TABLE public.cj_proactive_advisories (
    advisory_id text PRIMARY KEY CHECK (advisory_id ~ '^pa_[0-9a-f]{16,32}$'),
    city_id text NOT NULL CHECK (city_id ~ '^[a-z0-9_-]{2,64}$'),
    venue_rule_id text CHECK (venue_rule_id IS NULL OR venue_rule_id ~ '^[a-z0-9._-]{3,96}$'),
    place_id text CHECK (place_id IS NULL OR place_id ~ '^[a-z0-9._-]{3,96}$'),
    advisory_type text NOT NULL CHECK (
        advisory_type IN ('temp_closure', 'crowd_limit', 'weather_closure', 'policy_alert')
    ),
    effective_from timestamptz NOT NULL CHECK (pg_catalog.isfinite(effective_from)),
    effective_until timestamptz NOT NULL CHECK (
        pg_catalog.isfinite(effective_until) AND effective_until > effective_from
    ),
    title_zh text NOT NULL CHECK (char_length(btrim(title_zh)) BETWEEN 1 AND 200),
    title_en text NOT NULL CHECK (char_length(btrim(title_en)) BETWEEN 1 AND 200),
    summary_zh text NOT NULL CHECK (char_length(btrim(summary_zh)) BETWEEN 1 AND 1000),
    summary_en text NOT NULL CHECK (char_length(btrim(summary_en)) BETWEEN 1 AND 1000),
    source_urls text[] NOT NULL CHECK (
        pg_catalog.array_ndims(source_urls) = 1 AND cardinality(source_urls) >= 1
    ),
    checked_on date NOT NULL,
    expires_on date NOT NULL CHECK (expires_on > checked_on),
    created_at timestamptz NOT NULL DEFAULT pg_catalog.clock_timestamp() CHECK (pg_catalog.isfinite(created_at))
);

CREATE INDEX idx_cj_proactive_advisories_city_window
    ON public.cj_proactive_advisories (city_id, effective_from, effective_until);

CREATE INDEX idx_cj_proactive_advisories_venue_rule
    ON public.cj_proactive_advisories (venue_rule_id, expires_on)
    WHERE venue_rule_id IS NOT NULL;

-- Integrity, Zero-PII & immutability triggers (strictly SECURITY INVOKER with empty search_path).

CREATE FUNCTION public.cj_proactive_reject_truncate() RETURNS trigger
    LANGUAGE plpgsql SECURITY INVOKER SET search_path = '' AS $$
BEGIN
    RAISE EXCEPTION USING
        ERRCODE = '42501',
        MESSAGE = 'proactive table truncate refused';
END $$;
REVOKE EXECUTE ON FUNCTION public.cj_proactive_reject_truncate() FROM PUBLIC;

CREATE TRIGGER proactive_tokens_no_truncate
    BEFORE TRUNCATE ON public.cj_proactive_device_tokens
    FOR EACH STATEMENT EXECUTE FUNCTION public.cj_proactive_reject_truncate();
CREATE TRIGGER proactive_prefs_no_truncate
    BEFORE TRUNCATE ON public.cj_proactive_preferences
    FOR EACH STATEMENT EXECUTE FUNCTION public.cj_proactive_reject_truncate();
CREATE TRIGGER proactive_events_no_truncate
    BEFORE TRUNCATE ON public.cj_proactive_events
    FOR EACH STATEMENT EXECUTE FUNCTION public.cj_proactive_reject_truncate();
CREATE TRIGGER proactive_advisories_no_truncate
    BEFORE TRUNCATE ON public.cj_proactive_advisories
    FOR EACH STATEMENT EXECUTE FUNCTION public.cj_proactive_reject_truncate();

CREATE FUNCTION public.cj_proactive_guard_erased_token() RETURNS trigger
    LANGUAGE plpgsql SECURITY INVOKER SET search_path = '' AS $$
BEGIN
    IF OLD.erased_at IS NOT NULL AND (
        NEW.apns_token IS NOT NULL
        OR NEW.erased_at IS DISTINCT FROM OLD.erased_at
        OR NEW.revoked_at IS NULL
    ) THEN
        RAISE EXCEPTION USING
            ERRCODE = '42501',
            MESSAGE = 'erased proactive device token cannot be restored';
    END IF;
    RETURN NEW;
END $$;
REVOKE EXECUTE ON FUNCTION public.cj_proactive_guard_erased_token() FROM PUBLIC;

CREATE TRIGGER proactive_tokens_guard_erased
    BEFORE UPDATE ON public.cj_proactive_device_tokens
    FOR EACH ROW EXECUTE FUNCTION public.cj_proactive_guard_erased_token();

CREATE FUNCTION public.cj_proactive_guard_event_payload() RETURNS trigger
    LANGUAGE plpgsql SECURITY INVOKER SET search_path = '' AS $$
DECLARE
    bad_key text;
    bad_val text;
BEGIN
    IF TG_OP = 'UPDATE' AND OLD.erased_at IS NOT NULL THEN
        IF NEW.payload_json IS DISTINCT FROM '{}'::jsonb
           OR NEW.apns_id IS NOT NULL
           OR NEW.erased_at IS DISTINCT FROM OLD.erased_at THEN
            RAISE EXCEPTION USING
                ERRCODE = '42501',
                MESSAGE = 'erased proactive event cannot be restored';
        END IF;
    END IF;

    -- Fail-closed Zero-PII check over top-level and nested object keys (NFKC + zero-width + whitespace + camelCase)
    -- and scalar string values (NFKC + zero-width normalized email / LPA / ICCID / CN mobile).
    WITH RECURSIVE nodes(val) AS (
        SELECT NEW.payload_json
        UNION ALL
        SELECT elem
        FROM nodes
        CROSS JOIN LATERAL (
            SELECT value AS elem
            FROM pg_catalog.jsonb_each(nodes.val)
            WHERE pg_catalog.jsonb_typeof(nodes.val) = 'object'
            UNION ALL
            SELECT value AS elem
            FROM pg_catalog.jsonb_array_elements(nodes.val)
            WHERE pg_catalog.jsonb_typeof(nodes.val) = 'array'
        ) sub
    ),
    norm_keys(k) AS (
        SELECT pg_catalog.lower(
            pg_catalog.regexp_replace(
                pg_catalog.regexp_replace(
                    pg_catalog.btrim(
                        pg_catalog.regexp_replace(
                            pg_catalog.regexp_replace(
                                pg_catalog.normalize(kv.key, 'NFKC'),
                                '[\u0001-\u0008\u000E-\u001F\u007F\u200B-\u200F\u202A-\u202E\u2060-\u206F\uFEFF\u034F\u00AD]+',
                                '',
                                'g'
                            ),
                            '[[:space:]]+',
                            '_',
                            'g'
                        ),
                        '_'
                    ),
                    '([A-Z]+)([A-Z][a-z])',
                    '\1_\2',
                    'g'
                ),
                '([a-z0-9])([A-Z])',
                '\1_\2',
                'g'
            )
        )
        FROM nodes
        CROSS JOIN LATERAL pg_catalog.jsonb_each(nodes.val) AS kv(key, value)
        WHERE pg_catalog.jsonb_typeof(nodes.val) = 'object'
    )
    SELECT k INTO bad_key
    FROM norm_keys
    WHERE k ~ '(^|[_.-])(passport|passport_no|passport_number|passport_id|national_id|id_number|card_number|credit_card|debit_card|pan|cvv2?|cvc2?|phone|mobile|tel|telephone|email|room_no|room_number|hotel_room|guest_name|full_name|passenger_name|real_name|dob|date_of_birth|birth_date|birthday|pnr|confirmation_code|booking_ref|iccid|imsi|lpa|lpa_payload|allergy|dosage_advice|prescription|private_note|seat_number|coach_number)($|[_.-])'
       OR pg_catalog.replace(k, '_', '') ~ '(房号|房间号|客房号|护照号|身份证号|手机号|联系电话|银行卡号)'
    LIMIT 1;

    IF bad_key IS NOT NULL THEN
        RAISE EXCEPTION USING
            ERRCODE = '23514',
            MESSAGE = 'proactive event payload violates zero-PII key policy';
    END IF;

    WITH RECURSIVE nodes(val) AS (
        SELECT NEW.payload_json
        UNION ALL
        SELECT elem
        FROM nodes
        CROSS JOIN LATERAL (
            SELECT value AS elem
            FROM pg_catalog.jsonb_each(nodes.val)
            WHERE pg_catalog.jsonb_typeof(nodes.val) = 'object'
            UNION ALL
            SELECT value AS elem
            FROM pg_catalog.jsonb_array_elements(nodes.val)
            WHERE pg_catalog.jsonb_typeof(nodes.val) = 'array'
        ) sub
    ),
    scalar_vals(v) AS (
        SELECT pg_catalog.regexp_replace(
            pg_catalog.normalize(nodes.val #>> '{}', 'NFKC'),
            '[\u200B-\u200F\u202A-\u202E\u2060-\u206F\uFEFF\u034F\u00AD]+',
            '',
            'g'
        )
        FROM nodes
        WHERE pg_catalog.jsonb_typeof(nodes.val) = 'string'
    )
    SELECT v INTO bad_val
    FROM scalar_vals
    WHERE v ~ '[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}'
       OR v ~* '(^|[^A-Za-z0-9])LPA:1\$'
       OR v ~ '(^|[^0-9])89[0-9]{16,18}([^0-9]|$)'
       OR v ~ '(^|[^0-9])1[3-9][0-9][[:space:].-]?[0-9]{4}[[:space:].-]?[0-9]{4}([^0-9]|$)'
    LIMIT 1;

    IF bad_val IS NOT NULL THEN
        RAISE EXCEPTION USING
            ERRCODE = '23514',
            MESSAGE = 'proactive event payload violates zero-PII value policy';
    END IF;

    RETURN NEW;
END $$;
REVOKE EXECUTE ON FUNCTION public.cj_proactive_guard_event_payload() FROM PUBLIC;

CREATE TRIGGER proactive_events_guard_payload
    BEFORE INSERT OR UPDATE ON public.cj_proactive_events
    FOR EACH ROW EXECUTE FUNCTION public.cj_proactive_guard_event_payload();

CREATE FUNCTION public.cj_proactive_validate_advisory_urls() RETURNS trigger
    LANGUAGE plpgsql SECURITY INVOKER SET search_path = '' AS $$
DECLARE
    u text;
BEGIN
    FOREACH u IN ARRAY NEW.source_urls LOOP
        IF u IS NULL
           OR u ~ '[[:space:][:cntrl:]]'
           OR u !~ '^https://([A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)+[A-Za-z]{2,}(:[0-9]{1,5})?(/[^[:space:][:cntrl:]]*)?$' THEN
            RAISE EXCEPTION USING
                ERRCODE = '23514',
                MESSAGE = 'proactive advisory source_urls must contain valid https:// URLs';
        END IF;
    END LOOP;
    RETURN NEW;
END $$;
REVOKE EXECUTE ON FUNCTION public.cj_proactive_validate_advisory_urls() FROM PUBLIC;

CREATE TRIGGER proactive_advisories_validate_urls
    BEFORE INSERT OR UPDATE ON public.cj_proactive_advisories
    FOR EACH ROW EXECUTE FUNCTION public.cj_proactive_validate_advisory_urls();

-- Row-level security and minimal role grants.
ALTER TABLE public.cj_proactive_device_tokens ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.cj_proactive_device_tokens FORCE ROW LEVEL SECURITY;
ALTER TABLE public.cj_proactive_preferences ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.cj_proactive_preferences FORCE ROW LEVEL SECURITY;
ALTER TABLE public.cj_proactive_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.cj_proactive_events FORCE ROW LEVEL SECURITY;
ALTER TABLE public.cj_proactive_advisories ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.cj_proactive_advisories FORCE ROW LEVEL SECURITY;

REVOKE ALL ON public.cj_proactive_device_tokens,
              public.cj_proactive_preferences,
              public.cj_proactive_events,
              public.cj_proactive_advisories
    FROM PUBLIC;

-- 1. cj_proactive_device_tokens: runtime manages own non-erased tokens via SELECT/INSERT/UPDATE only; no DELETE/TRUNCATE.
CREATE POLICY proactive_tokens_runtime_select ON public.cj_proactive_device_tokens FOR SELECT TO cj_m1_runtime
    USING (
        scope = nullif(pg_catalog.current_setting('cj.message_scope', true), '')
        AND erased_at IS NULL
    );
CREATE POLICY proactive_tokens_runtime_insert ON public.cj_proactive_device_tokens FOR INSERT TO cj_m1_runtime
    WITH CHECK (
        scope = nullif(pg_catalog.current_setting('cj.message_scope', true), '')
        AND erased_at IS NULL
    );
CREATE POLICY proactive_tokens_runtime_update ON public.cj_proactive_device_tokens FOR UPDATE TO cj_m1_runtime
    USING (
        scope = nullif(pg_catalog.current_setting('cj.message_scope', true), '')
        AND erased_at IS NULL
    )
    WITH CHECK (
        scope = nullif(pg_catalog.current_setting('cj.message_scope', true), '')
        AND erased_at IS NULL
    );
CREATE POLICY account_retired ON public.cj_proactive_device_tokens AS RESTRICTIVE TO cj_m1_runtime
    USING (public.cj_account_scope_current(scope))
    WITH CHECK (public.cj_account_scope_current(scope));

GRANT SELECT ON public.cj_proactive_device_tokens TO cj_m1_runtime;
GRANT INSERT (
    token_id, scope, device_install_hash, token_kind, activity_id, apns_token,
    apns_env, locale, utc_offset_minutes, last_seen_at, created_at
) ON public.cj_proactive_device_tokens TO cj_m1_runtime;
GRANT UPDATE (
    apns_token, apns_env, locale, utc_offset_minutes, last_seen_at, revoked_at
) ON public.cj_proactive_device_tokens TO cj_m1_runtime;

CREATE POLICY proactive_tokens_cleanup_select ON public.cj_proactive_device_tokens FOR SELECT TO cj_local_cleanup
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
CREATE POLICY proactive_tokens_cleanup_erase ON public.cj_proactive_device_tokens FOR UPDATE TO cj_local_cleanup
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
    )
    WITH CHECK (
        apns_token IS NULL
        AND revoked_at IS NOT NULL
        AND erased_at IS NOT NULL
    );
GRANT SELECT ON public.cj_proactive_device_tokens TO cj_local_cleanup;
GRANT UPDATE (apns_token, revoked_at, erased_at) ON public.cj_proactive_device_tokens TO cj_local_cleanup;

-- 2. cj_proactive_preferences: runtime manages its preference row via SELECT/INSERT/UPDATE only (opt-out disables via UPDATE; no runtime DELETE/TRUNCATE; physical DELETE reserved for cj_local_cleanup).
CREATE POLICY proactive_prefs_runtime_select ON public.cj_proactive_preferences FOR SELECT TO cj_m1_runtime
    USING (scope = nullif(pg_catalog.current_setting('cj.message_scope', true), ''));
CREATE POLICY proactive_prefs_runtime_insert ON public.cj_proactive_preferences FOR INSERT TO cj_m1_runtime
    WITH CHECK (scope = nullif(pg_catalog.current_setting('cj.message_scope', true), ''));
CREATE POLICY proactive_prefs_runtime_update ON public.cj_proactive_preferences FOR UPDATE TO cj_m1_runtime
    USING (scope = nullif(pg_catalog.current_setting('cj.message_scope', true), ''))
    WITH CHECK (scope = nullif(pg_catalog.current_setting('cj.message_scope', true), ''));
CREATE POLICY account_retired ON public.cj_proactive_preferences AS RESTRICTIVE TO cj_m1_runtime
    USING (public.cj_account_scope_current(scope))
    WITH CHECK (public.cj_account_scope_current(scope));

GRANT SELECT ON public.cj_proactive_preferences TO cj_m1_runtime;
GRANT INSERT (
    scope, remote_push_enabled, live_activity_push_enabled, all_push_paused,
    quiet_start_min, quiet_end_min, quiet_tz, enabled_scenarios, muted_scenarios, updated_at
) ON public.cj_proactive_preferences TO cj_m1_runtime;
GRANT UPDATE (
    remote_push_enabled, live_activity_push_enabled, all_push_paused,
    quiet_start_min, quiet_end_min, quiet_tz, enabled_scenarios, muted_scenarios, updated_at
) ON public.cj_proactive_preferences TO cj_m1_runtime;

CREATE POLICY proactive_prefs_cleanup_select ON public.cj_proactive_preferences FOR SELECT TO cj_local_cleanup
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
CREATE POLICY proactive_prefs_cleanup_delete ON public.cj_proactive_preferences FOR DELETE TO cj_local_cleanup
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
GRANT SELECT, DELETE ON public.cj_proactive_preferences TO cj_local_cleanup;

-- 3. cj_proactive_events: runtime reads/writes own non-erased events via SELECT/INSERT/UPDATE only; no DELETE/TRUNCATE.
CREATE POLICY proactive_events_runtime_select ON public.cj_proactive_events FOR SELECT TO cj_m1_runtime
    USING (
        scope = nullif(pg_catalog.current_setting('cj.message_scope', true), '')
        AND erased_at IS NULL
    );
CREATE POLICY proactive_events_runtime_insert ON public.cj_proactive_events FOR INSERT TO cj_m1_runtime
    WITH CHECK (
        scope = nullif(pg_catalog.current_setting('cj.message_scope', true), '')
        AND erased_at IS NULL
    );
CREATE POLICY proactive_events_runtime_update ON public.cj_proactive_events FOR UPDATE TO cj_m1_runtime
    USING (
        scope = nullif(pg_catalog.current_setting('cj.message_scope', true), '')
        AND erased_at IS NULL
    )
    WITH CHECK (
        scope = nullif(pg_catalog.current_setting('cj.message_scope', true), '')
        AND erased_at IS NULL
    );
CREATE POLICY account_retired ON public.cj_proactive_events AS RESTRICTIVE TO cj_m1_runtime
    USING (public.cj_account_scope_current(scope))
    WITH CHECK (public.cj_account_scope_current(scope));

GRANT SELECT ON public.cj_proactive_events TO cj_m1_runtime;
GRANT INSERT (
    event_id, scope, scenario_id, dedupe_key, priority, state, delivery_channel,
    payload_json, scheduled_at, expires_at, created_at, updated_at
) ON public.cj_proactive_events TO cj_m1_runtime;
GRANT UPDATE (
    state, payload_json, scheduled_at, dispatched_at, attempt_count, apns_id,
    feedback_action, updated_at
) ON public.cj_proactive_events TO cj_m1_runtime;

CREATE POLICY proactive_events_cleanup_select ON public.cj_proactive_events FOR SELECT TO cj_local_cleanup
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
CREATE POLICY proactive_events_cleanup_erase ON public.cj_proactive_events FOR UPDATE TO cj_local_cleanup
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
    )
    WITH CHECK (
        payload_json = '{}'::jsonb
        AND apns_id IS NULL
        AND erased_at IS NOT NULL
    );
GRANT SELECT ON public.cj_proactive_events TO cj_local_cleanup;
GRANT UPDATE (payload_json, apns_id, erased_at, updated_at) ON public.cj_proactive_events TO cj_local_cleanup;

-- 4. cj_proactive_advisories: public read-only fact table; expired advisories hidden by RLS; zero runtime writes.
CREATE POLICY proactive_advisories_runtime_read ON public.cj_proactive_advisories
    FOR SELECT TO cj_m1_runtime
    USING (
        expires_on > (pg_catalog.clock_timestamp() AT TIME ZONE 'Asia/Shanghai')::date
        AND nullif(pg_catalog.current_setting('cj.message_scope', true), '') IS NOT NULL
        AND public.cj_account_scope_current(nullif(pg_catalog.current_setting('cj.message_scope', true), ''))
    );
GRANT SELECT ON public.cj_proactive_advisories TO cj_m1_runtime;
