-- local runtime only: #KB42 (#2969) Live Pulse 1-second crowdsourced real-time verification system.
-- Strict ADR-0018 (commercial neutrality, zero ticket commission bias, §2.4 non-diagnostic medical boundary)
-- and ADR-0020 (M3 zero weight training, Amap ToS §3.4-3.5 physical isolation).
-- Default off behind CJ_LIVE_PULSE_ENABLED=0 fail-closed switch. No existing table, role, or policy changed.
--
-- Tables:
--   1. public.cj_live_pulse_account_salt  (per-account revocable 32-byte salt; ON DELETE CASCADE from
--                                          public.cj_message_scope; zero PII; user-rotatable crypto-shredding)
--   2. public.cj_live_pulse_events        (zero-PII, zero-amap_id, zero-free-text structured micro-pulses;
--                                          DB-clock quantized coarse time buckets 15m/1h/1d; place-scoped
--                                          dedupe_hmac + daily device_fp_hmac uniqueness; retention purge)
--   3. public.cj_live_pulse_summary       (aggregated decayed confidence & Wilson badge state per
--                                          (place_id, signal_type); zero user/hash columns; supports
--                                          AnswerBlock.v2 overlay, neutral ranking & k>=5 SEO export)
--   4. public.cj_live_pulse_anomalies     (automatic spike/brigade/closure triage queue for OPS-LIVE-PULSE.1)
--   5. public.cj_live_pulse_admin_audit   (strictly append-only staff triage & override audit ledger;
--                                          zero runtime/metrics/feedback/signin grants; operator-only until
--                                          dedicated cj_ops_live_pulse activation)
--
-- Views (PG17 security_invoker = true so caller RLS is always enforced):
--   1. public.cj_live_pulse_active_signals_view  (non-expired consensus/mixed/alert badges, zero hashes/PII)
--   2. public.cj_live_pulse_public_k5_view       (k>=5 k-anonymity filtered view for public SEO/GEO export)
--
-- Zero SECURITY DEFINER functions; all functions use SECURITY INVOKER SET search_path = ''.

-- Closed validation helper for cj_live_pulse_summary.value_weights_json:
-- flat JSON object with <= 4 closed signal_value keys and non-negative finite numbers only.
CREATE FUNCTION public.cj_lp_valid_value_weights(p_weights jsonb) RETURNS boolean
 LANGUAGE plpgsql IMMUTABLE STRICT SECURITY INVOKER SET search_path = '' AS $$
DECLARE
    v_key text;
    v_val jsonb;
    v_count integer := 0;
    v_num numeric;
BEGIN
    IF pg_catalog.jsonb_typeof(p_weights) <> 'object' THEN
        RETURN FALSE;
    END IF;
    IF pg_catalog.octet_length(p_weights::text) > 512 THEN
        RETURN FALSE;
    END IF;
    FOR v_key, v_val IN SELECT key, value FROM pg_catalog.jsonb_each(p_weights) LOOP
        v_count := v_count + 1;
        IF v_count > 4 THEN
            RETURN FALSE;
        END IF;
        IF v_key NOT IN (
            'card_ok', 'alipay_wechat_only', 'card_failed',
            'lt_15m', '15_45m', 'gt_45m',
            'direct_scan_ok', 'manual_window_needed', 'gate_friction',
            'available', 'picture_or_qr_only', 'chinese_only',
            'open_confirmed', 'unexpectedly_closed',
            'signal_ok', 'weak_or_dead_zone'
        ) THEN
            RETURN FALSE;
        END IF;
        IF pg_catalog.jsonb_typeof(v_val) <> 'number' THEN
            RETURN FALSE;
        END IF;
        v_num := (v_val #>> '{}')::numeric;
        IF v_num < 0 OR v_num > 1000000 THEN
            RETURN FALSE;
        END IF;
    END LOOP;
    RETURN TRUE;
END;
$$;
REVOKE ALL ON FUNCTION public.cj_lp_valid_value_weights(jsonb) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.cj_lp_valid_value_weights(jsonb) TO cj_m1_runtime;

-- Closed validation helper for cj_live_pulse_anomalies.metrics_json:
-- flat numeric/boolean-only object (<= 12 keys, <= 1024 bytes), strictly forbidding any PII or text fields.
CREATE FUNCTION public.cj_lp_valid_anomaly_metrics(p_metrics jsonb) RETURNS boolean
 LANGUAGE plpgsql IMMUTABLE STRICT SECURITY INVOKER SET search_path = '' AS $$
DECLARE
    v_key text;
    v_val jsonb;
    v_count integer := 0;
BEGIN
    IF pg_catalog.jsonb_typeof(p_metrics) <> 'object' THEN
        RETURN FALSE;
    END IF;
    IF pg_catalog.octet_length(p_metrics::text) > 1024 THEN
        RETURN FALSE;
    END IF;
    FOR v_key, v_val IN SELECT key, value FROM pg_catalog.jsonb_each(p_metrics) LOOP
        v_count := v_count + 1;
        IF v_count > 12 OR v_key !~ '^[a-z][a-z0-9_]{0,31}$' THEN
            RETURN FALSE;
        END IF;
        IF pg_catalog.jsonb_typeof(v_val) NOT IN ('number', 'boolean') THEN
            RETURN FALSE;
        END IF;
    END LOOP;
    RETURN TRUE;
END;
$$;
REVOKE ALL ON FUNCTION public.cj_lp_valid_anomaly_metrics(jsonb) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.cj_lp_valid_anomaly_metrics(jsonb) TO cj_m1_runtime;

-- Shared TRUNCATE refusal guard across all 5 Live Pulse tables.
CREATE FUNCTION public.cj_lp_reject_truncate() RETURNS trigger
 LANGUAGE plpgsql SECURITY INVOKER SET search_path = '' AS $$
BEGIN
    RAISE EXCEPTION USING
        ERRCODE = '42501',
        MESSAGE = 'live pulse table truncate refused';
END;
$$;
REVOKE ALL ON FUNCTION public.cj_lp_reject_truncate() FROM PUBLIC;

-- Append-only guard for cj_live_pulse_admin_audit.
CREATE FUNCTION public.cj_lp_audit_append_only() RETURNS trigger
 LANGUAGE plpgsql SECURITY INVOKER SET search_path = '' AS $$
BEGIN
    RAISE EXCEPTION USING
        ERRCODE = '42501',
        MESSAGE = 'cj_live_pulse_admin_audit is strictly append-only';
END;
$$;
REVOKE ALL ON FUNCTION public.cj_lp_audit_append_only() FROM PUBLIC;

-- ---------------------------------------------------------------------------
-- 1. Per-account revocable pseudonym salt (ON DELETE CASCADE with cj_message_scope)
-- ---------------------------------------------------------------------------
CREATE TABLE public.cj_live_pulse_account_salt (
    scope text PRIMARY KEY
        REFERENCES public.cj_message_scope(scope) ON DELETE CASCADE,
    salt_bytes bytea NOT NULL
        CHECK (pg_catalog.octet_length(salt_bytes) = 32),
    rotated_at timestamptz NOT NULL DEFAULT pg_catalog.clock_timestamp()
        CHECK (pg_catalog.isfinite(rotated_at))
);

CREATE FUNCTION public.cj_lp_salt_stamp() RETURNS trigger
 LANGUAGE plpgsql VOLATILE SECURITY INVOKER SET search_path = '' AS $$
BEGIN
    NEW.rotated_at := pg_catalog.clock_timestamp();
    IF TG_OP = 'UPDATE' AND NEW.scope IS DISTINCT FROM OLD.scope THEN
        RAISE EXCEPTION USING
            ERRCODE = '42501',
            MESSAGE = 'live pulse account salt scope is immutable';
    END IF;
    RETURN NEW;
END;
$$;
REVOKE ALL ON FUNCTION public.cj_lp_salt_stamp() FROM PUBLIC;

CREATE TRIGGER cj_lp_salt_stamp_trig
    BEFORE INSERT OR UPDATE ON public.cj_live_pulse_account_salt
    FOR EACH ROW EXECUTE FUNCTION public.cj_lp_salt_stamp();
CREATE TRIGGER cj_lp_salt_no_truncate
    BEFORE TRUNCATE ON public.cj_live_pulse_account_salt
    FOR EACH STATEMENT EXECUTE FUNCTION public.cj_lp_reject_truncate();

-- ---------------------------------------------------------------------------
-- 2. Zero-PII, zero-amap_id, zero-free-text structured micro-pulse events
-- ---------------------------------------------------------------------------
CREATE TABLE public.cj_live_pulse_events (
    event_id text PRIMARY KEY
        CHECK (event_id ~ '^lpv_[0-9a-f]{32}$'),
    place_id text NOT NULL
        CHECK (
            pg_catalog.char_length(place_id) BETWEEN 7 AND 96
            AND place_id ~ '^pl_[a-z]{2,12}_[a-z0-9]+(_[a-z0-9]+)*$'
            AND place_id !~* '(amap|gaode|autonavi|osm|nominatim)'
        ),
    city_slug text NOT NULL
        CHECK (city_slug ~ '^[a-z]{2,24}$'),
    signal_type text NOT NULL
        CHECK (signal_type IN (
            'foreign_card_ok',
            'queue_band',
            'passport_gate_smooth',
            'english_menu_available',
            'venue_unexpectedly_closed',
            'wifi_or_signal_dead_zone'
        )),
    signal_value text NOT NULL,
    trust_tier smallint NOT NULL
        CHECK (trust_tier BETWEEN 1 AND 3),
    trigger_surface text NOT NULL
        CHECK (trigger_surface IN (
            'show_card_dismiss',
            'menu_order_dismiss',
            'place_page_strip',
            'trips_today_card',
            'offline_outbox_flush'
        )),
    bucket_granularity text NOT NULL
        CHECK (bucket_granularity IN ('15m', '1h', '1d')),
    time_bucket_utc timestamptz NOT NULL
        CHECK (pg_catalog.isfinite(time_bucket_utc)),
    expires_at timestamptz NOT NULL
        CHECK (pg_catalog.isfinite(expires_at) AND expires_at > time_bucket_utc),
    cooldown_epoch bigint NOT NULL
        CHECK (cooldown_epoch > 0),
    dedupe_hmac bytea NOT NULL
        CHECK (pg_catalog.octet_length(dedupe_hmac) = 32),
    device_fp_hmac bytea NOT NULL
        CHECK (pg_catalog.octet_length(device_fp_hmac) = 32),
    device_day_bucket date NOT NULL,
    undo_token_hash bytea
        CHECK (undo_token_hash IS NULL OR pg_catalog.octet_length(undo_token_hash) = 32),
    undo_expires_at timestamptz
        CHECK (undo_expires_at IS NULL OR pg_catalog.isfinite(undo_expires_at)),
    status text NOT NULL DEFAULT 'active'
        CHECK (status IN ('active', 'undone', 'quarantined')),
    -- Strict closed cross-validation of (signal_type, signal_value) pairs: zero free text or PII possible.
    CONSTRAINT cj_lp_events_signal_value_matrix CHECK (
        (signal_type = 'foreign_card_ok' AND signal_value IN ('card_ok', 'alipay_wechat_only', 'card_failed'))
        OR (signal_type = 'queue_band' AND signal_value IN ('lt_15m', '15_45m', 'gt_45m'))
        OR (signal_type = 'passport_gate_smooth' AND signal_value IN ('direct_scan_ok', 'manual_window_needed', 'gate_friction'))
        OR (signal_type = 'english_menu_available' AND signal_value IN ('available', 'picture_or_qr_only', 'chinese_only'))
        OR (signal_type = 'venue_unexpectedly_closed' AND signal_value IN ('open_confirmed', 'unexpectedly_closed'))
        OR (signal_type = 'wifi_or_signal_dead_zone' AND signal_value IN ('signal_ok', 'weak_or_dead_zone'))
    )
);

-- Atomic DB-level anti-spam & single-device anti-sybil partial unique indexes (active votes only).
CREATE UNIQUE INDEX idx_cj_lp_events_dedupe_active
    ON public.cj_live_pulse_events (place_id, signal_type, cooldown_epoch, dedupe_hmac)
    WHERE status = 'active';
CREATE UNIQUE INDEX idx_cj_lp_events_device_day_active
    ON public.cj_live_pulse_events (place_id, signal_type, device_day_bucket, device_fp_hmac)
    WHERE status = 'active';
-- Covering partial index for fast per-place aggregation without heap fetches.
CREATE INDEX idx_cj_lp_events_agg_active
    ON public.cj_live_pulse_events (place_id, signal_type, time_bucket_utc DESC)
    INCLUDE (signal_value, trust_tier, expires_at, dedupe_hmac, device_fp_hmac)
    WHERE status = 'active';
-- Retention purge index for cj_local_cleanup.
CREATE INDEX idx_cj_lp_events_expires
    ON public.cj_live_pulse_events (expires_at);

-- DB-clock quantization trigger: ignores caller clock, stamps coarse time_bucket_utc,
-- deterministic expires_at, cooldown_epoch, device_day_bucket, and 10m undo window.
-- Supports optional bounded offline-queue backdate via transaction-local GUC `cj.lp_backdate_secs`
-- (clamped to <= 1200s for queue_band and <= 86400s for other signals).
CREATE FUNCTION public.cj_lp_events_quantize_insert() RETURNS trigger
 LANGUAGE plpgsql VOLATILE SECURITY INVOKER SET search_path = '' AS $$
DECLARE
    v_now timestamptz := pg_catalog.clock_timestamp();
    v_raw_backdate text := nullif(pg_catalog.current_setting('cj.lp_backdate_secs', true), '');
    v_backdate integer := 0;
    v_max_backdate integer;
    v_effective timestamptz;
    v_epoch bigint;
    v_min integer;
BEGIN
    IF NEW.status <> 'active' THEN
        RAISE EXCEPTION USING ERRCODE = '23514', MESSAGE = 'new live pulse events must insert with status=active';
    END IF;
    v_max_backdate := CASE WHEN NEW.signal_type = 'queue_band' THEN 1200 ELSE 86400 END;
    IF v_raw_backdate IS NOT NULL AND v_raw_backdate ~ '^[0-9]{1,6}$' THEN
        v_backdate := least(v_raw_backdate::integer, v_max_backdate);
    END IF;
    v_effective := v_now - pg_catalog.make_interval(secs => v_backdate);
    v_epoch := pg_catalog.floor(pg_catalog.date_part('epoch', v_effective))::bigint;

    IF NEW.signal_type IN ('queue_band', 'venue_unexpectedly_closed') THEN
        NEW.bucket_granularity := '15m';
        v_min := (pg_catalog.floor(pg_catalog.date_part('minute', v_effective AT TIME ZONE 'UTC')::numeric / 15)::integer) * 15;
        NEW.time_bucket_utc := pg_catalog.date_trunc('hour', v_effective AT TIME ZONE 'UTC') AT TIME ZONE 'UTC'
            + pg_catalog.make_interval(mins => v_min);
        IF NEW.signal_type = 'queue_band' THEN
            NEW.expires_at := NEW.time_bucket_utc + interval '3 hours';
            NEW.cooldown_epoch := v_epoch / 10800;      -- 3h window
        ELSE
            NEW.expires_at := NEW.time_bucket_utc + interval '24 hours';
            NEW.cooldown_epoch := v_epoch / 43200;      -- 12h window
        END IF;
    ELSIF NEW.signal_type = 'passport_gate_smooth' THEN
        NEW.bucket_granularity := '1h';
        NEW.time_bucket_utc := pg_catalog.date_trunc('hour', v_effective AT TIME ZONE 'UTC') AT TIME ZONE 'UTC';
        NEW.expires_at := NEW.time_bucket_utc + interval '45 days';
        NEW.cooldown_epoch := v_epoch / 604800;         -- 7d window
    ELSE
        NEW.bucket_granularity := '1d';
        NEW.time_bucket_utc := pg_catalog.date_trunc('day', v_effective AT TIME ZONE 'Asia/Shanghai') AT TIME ZONE 'Asia/Shanghai';
        NEW.expires_at := NEW.time_bucket_utc + CASE
            WHEN NEW.signal_type = 'english_menu_available' THEN interval '120 days'
            ELSE interval '90 days'
        END;
        NEW.cooldown_epoch := v_epoch / 2592000;        -- 30d window
    END IF;

    NEW.device_day_bucket := (v_now AT TIME ZONE 'UTC')::date;
    IF NEW.undo_token_hash IS NOT NULL THEN
        NEW.undo_expires_at := v_now + interval '10 minutes';
    ELSE
        NEW.undo_expires_at := NULL;
    END IF;
    RETURN NEW;
END;
$$;
REVOKE ALL ON FUNCTION public.cj_lp_events_quantize_insert() FROM PUBLIC;

-- Strict transition guard on UPDATE: forbids modifying immutable payload columns;
-- cj_m1_runtime may ONLY transition active -> undone within 10m undo window;
-- operator/ops role may ONLY transition active -> quarantined.
CREATE FUNCTION public.cj_lp_events_guard_update() RETURNS trigger
 LANGUAGE plpgsql VOLATILE SECURITY INVOKER SET search_path = '' AS $$
BEGIN
    IF NEW.event_id IS DISTINCT FROM OLD.event_id
       OR NEW.place_id IS DISTINCT FROM OLD.place_id
       OR NEW.city_slug IS DISTINCT FROM OLD.city_slug
       OR NEW.signal_type IS DISTINCT FROM OLD.signal_type
       OR NEW.signal_value IS DISTINCT FROM OLD.signal_value
       OR NEW.trust_tier IS DISTINCT FROM OLD.trust_tier
       OR NEW.trigger_surface IS DISTINCT FROM OLD.trigger_surface
       OR NEW.bucket_granularity IS DISTINCT FROM OLD.bucket_granularity
       OR NEW.time_bucket_utc IS DISTINCT FROM OLD.time_bucket_utc
       OR NEW.expires_at IS DISTINCT FROM OLD.expires_at
       OR NEW.cooldown_epoch IS DISTINCT FROM OLD.cooldown_epoch
       OR NEW.dedupe_hmac IS DISTINCT FROM OLD.dedupe_hmac
       OR NEW.device_fp_hmac IS DISTINCT FROM OLD.device_fp_hmac
       OR NEW.device_day_bucket IS DISTINCT FROM OLD.device_day_bucket
       OR NEW.undo_expires_at IS DISTINCT FROM OLD.undo_expires_at THEN
        RAISE EXCEPTION USING ERRCODE = '42501', MESSAGE = 'live pulse event payload columns are immutable';
    END IF;

    IF OLD.status <> 'active' THEN
        RAISE EXCEPTION USING ERRCODE = '42501', MESSAGE = 'non-active live pulse event cannot transition';
    END IF;

    IF current_user = 'cj_m1_runtime' THEN
        IF NEW.status <> 'undone'
           OR OLD.undo_token_hash IS NULL
           OR OLD.undo_expires_at IS NULL
           OR OLD.undo_expires_at < pg_catalog.clock_timestamp() THEN
            RAISE EXCEPTION USING ERRCODE = '42501', MESSAGE = 'runtime undo refused or undo window expired';
        END IF;
        NEW.undo_token_hash := NULL;
    ELSE
        IF NEW.status <> 'quarantined' OR NEW.undo_token_hash IS DISTINCT FROM OLD.undo_token_hash THEN
            RAISE EXCEPTION USING ERRCODE = '42501', MESSAGE = 'ops role may only quarantine active events';
        END IF;
    END IF;
    RETURN NEW;
END;
$$;
REVOKE ALL ON FUNCTION public.cj_lp_events_guard_update() FROM PUBLIC;

CREATE TRIGGER cj_lp_events_quantize_trig
    BEFORE INSERT ON public.cj_live_pulse_events
    FOR EACH ROW EXECUTE FUNCTION public.cj_lp_events_quantize_insert();
CREATE TRIGGER cj_lp_events_guard_update_trig
    BEFORE UPDATE ON public.cj_live_pulse_events
    FOR EACH ROW EXECUTE FUNCTION public.cj_lp_events_guard_update();
CREATE TRIGGER cj_lp_events_no_truncate
    BEFORE TRUNCATE ON public.cj_live_pulse_events
    FOR EACH STATEMENT EXECUTE FUNCTION public.cj_lp_reject_truncate();

-- ---------------------------------------------------------------------------
-- 3. Materialized aggregated confidence summary per (place_id, signal_type)
-- ---------------------------------------------------------------------------
CREATE TABLE public.cj_live_pulse_summary (
    place_id text NOT NULL
        CHECK (
            pg_catalog.char_length(place_id) BETWEEN 7 AND 96
            AND place_id ~ '^pl_[a-z]{2,12}_[a-z0-9]+(_[a-z0-9]+)*$'
            AND place_id !~* '(amap|gaode|autonavi|osm|nominatim)'
        ),
    signal_type text NOT NULL
        CHECK (signal_type IN (
            'foreign_card_ok',
            'queue_band',
            'passport_gate_smooth',
            'english_menu_available',
            'venue_unexpectedly_closed',
            'wifi_or_signal_dead_zone'
        )),
    place_ref uuid NOT NULL,
    city_slug text NOT NULL CHECK (city_slug ~ '^[a-z]{2,24}$'),
    badge_state text NOT NULL DEFAULT 'insufficient_data'
        CHECK (badge_state IN (
            'insufficient_data',
            'verified_consensus',
            'mixed_signal',
            'alert_caution',
            'admin_override_locked'
        )),
    dominant_value text,
    value_weights_json jsonb NOT NULL DEFAULT '{}'::jsonb
        CHECK (public.cj_lp_valid_value_weights(value_weights_json)),
    weighted_total numeric(10, 3) NOT NULL DEFAULT 0.000
        CHECK (weighted_total >= 0),
    consensus_ratio_bps integer NOT NULL DEFAULT 0
        CHECK (consensus_ratio_bps BETWEEN 0 AND 10000),
    wilson_lower_bps integer NOT NULL DEFAULT 0
        CHECK (wilson_lower_bps BETWEEN 0 AND 10000),
    independent_n integer NOT NULL DEFAULT 0 CHECK (independent_n >= 0),
    independent_n_7d integer NOT NULL DEFAULT 0 CHECK (independent_n_7d >= 0),
    independent_n_90d integer NOT NULL DEFAULT 0 CHECK (independent_n_90d >= 0),
    last_bucket_utc timestamptz CHECK (last_bucket_utc IS NULL OR pg_catalog.isfinite(last_bucket_utc)),
    summary_expires_at timestamptz CHECK (summary_expires_at IS NULL OR pg_catalog.isfinite(summary_expires_at)),
    admin_override_value text,
    admin_override_expires_at timestamptz
        CHECK (admin_override_expires_at IS NULL OR pg_catalog.isfinite(admin_override_expires_at)),
    admin_shield_until timestamptz
        CHECK (admin_shield_until IS NULL OR pg_catalog.isfinite(admin_shield_until)),
    updated_at timestamptz NOT NULL DEFAULT pg_catalog.clock_timestamp()
        CHECK (pg_catalog.isfinite(updated_at)),
    PRIMARY KEY (place_id, signal_type),
    -- Strict closed dominant_value check matching signal_type matrix (prevents arbitrary text/PII).
    CONSTRAINT cj_lp_summary_dominant_value_matrix CHECK (
        dominant_value IS NULL
        OR (signal_type = 'foreign_card_ok' AND dominant_value IN ('card_ok', 'alipay_wechat_only', 'card_failed'))
        OR (signal_type = 'queue_band' AND dominant_value IN ('lt_15m', '15_45m', 'gt_45m'))
        OR (signal_type = 'passport_gate_smooth' AND dominant_value IN ('direct_scan_ok', 'manual_window_needed', 'gate_friction'))
        OR (signal_type = 'english_menu_available' AND dominant_value IN ('available', 'picture_or_qr_only', 'chinese_only'))
        OR (signal_type = 'venue_unexpectedly_closed' AND dominant_value IN ('open_confirmed', 'unexpectedly_closed'))
        OR (signal_type = 'wifi_or_signal_dead_zone' AND dominant_value IN ('signal_ok', 'weak_or_dead_zone'))
    ),
    CONSTRAINT cj_lp_summary_override_value_matrix CHECK (
        admin_override_value IS NULL
        OR (signal_type = 'foreign_card_ok' AND admin_override_value IN ('card_ok', 'alipay_wechat_only', 'card_failed'))
        OR (signal_type = 'queue_band' AND admin_override_value IN ('lt_15m', '15_45m', 'gt_45m'))
        OR (signal_type = 'passport_gate_smooth' AND admin_override_value IN ('direct_scan_ok', 'manual_window_needed', 'gate_friction'))
        OR (signal_type = 'english_menu_available' AND admin_override_value IN ('available', 'picture_or_qr_only', 'chinese_only'))
        OR (signal_type = 'venue_unexpectedly_closed' AND admin_override_value IN ('open_confirmed', 'unexpectedly_closed'))
        OR (signal_type = 'wifi_or_signal_dead_zone' AND admin_override_value IN ('signal_ok', 'weak_or_dead_zone'))
    ),
    -- Fail-Closed invariant: verified_consensus MUST have N >= 3, ratio >= 75%, Wilson >= 42%.
    CONSTRAINT cj_lp_summary_fail_closed_verified CHECK (
        badge_state <> 'verified_consensus'
        OR (
            dominant_value IS NOT NULL
            AND independent_n >= 3
            AND consensus_ratio_bps >= 7500
            AND wilson_lower_bps >= 4200
        )
    ),
    CONSTRAINT cj_lp_summary_override_pair CHECK (
        (admin_override_value IS NULL AND admin_override_expires_at IS NULL)
        OR (admin_override_value IS NOT NULL AND admin_override_expires_at IS NOT NULL)
    ),
    -- Fail-Closed invariant: admin_override_locked MUST carry both override value and expiry timestamp.
    CONSTRAINT cj_lp_summary_override_locked_requires_fields CHECK (
        badge_state <> 'admin_override_locked'
        OR (
            admin_override_value IS NOT NULL
            AND admin_override_expires_at IS NOT NULL
        )
    )
);

-- Fast batch hydration for AnswerBlock.v2 by deterministic UUIDv5 place_ref.
CREATE INDEX idx_cj_lp_summary_place_ref
    ON public.cj_live_pulse_summary (place_ref);
-- Partial index for public go2china.space SEO/GEO export strictly enforcing k >= 5.
CREATE INDEX idx_cj_lp_summary_public_k5
    ON public.cj_live_pulse_summary (city_slug, place_id)
    WHERE independent_n_90d >= 5
      AND badge_state IN ('verified_consensus', 'mixed_signal', 'alert_caution', 'admin_override_locked');

CREATE FUNCTION public.cj_lp_summary_stamp() RETURNS trigger
 LANGUAGE plpgsql VOLATILE SECURITY INVOKER SET search_path = '' AS $$
DECLARE
    v_now timestamptz := pg_catalog.clock_timestamp();
    v_old_override_active boolean;
BEGIN
    NEW.updated_at := v_now;
    -- Prevent runtime from forging, modifying, or overwriting active admin override/shield state.
    IF current_user = 'cj_m1_runtime' THEN
        IF TG_OP = 'INSERT' AND (
            NEW.admin_override_value IS NOT NULL
            OR NEW.admin_override_expires_at IS NOT NULL
            OR NEW.admin_shield_until IS NOT NULL
            OR NEW.badge_state = 'admin_override_locked'
        ) THEN
            RAISE EXCEPTION USING ERRCODE = '42501', MESSAGE = 'runtime cannot insert admin override state';
        END IF;
        IF TG_OP = 'UPDATE' THEN
            IF NEW.admin_override_value IS DISTINCT FROM OLD.admin_override_value
               OR NEW.admin_override_expires_at IS DISTINCT FROM OLD.admin_override_expires_at
               OR NEW.admin_shield_until IS DISTINCT FROM OLD.admin_shield_until THEN
                RAISE EXCEPTION USING ERRCODE = '42501', MESSAGE = 'runtime cannot modify admin override columns';
            END IF;
            v_old_override_active := (
                OLD.badge_state = 'admin_override_locked'
                AND OLD.admin_override_value IS NOT NULL
                AND OLD.admin_override_expires_at IS NOT NULL
                AND OLD.admin_override_expires_at > v_now
            );
            IF v_old_override_active THEN
                IF NEW.badge_state IS DISTINCT FROM 'admin_override_locked'
                   OR NEW.dominant_value IS DISTINCT FROM OLD.admin_override_value THEN
                    RAISE EXCEPTION USING ERRCODE = '42501', MESSAGE = 'runtime cannot overwrite active admin override';
                END IF;
            ELSIF NEW.badge_state = 'admin_override_locked' THEN
                RAISE EXCEPTION USING ERRCODE = '42501', MESSAGE = 'runtime cannot forge admin_override_locked state';
            END IF;
        END IF;
    END IF;
    RETURN NEW;
END;
$$;
REVOKE ALL ON FUNCTION public.cj_lp_summary_stamp() FROM PUBLIC;

CREATE TRIGGER cj_lp_summary_stamp_trig
    BEFORE INSERT OR UPDATE ON public.cj_live_pulse_summary
    FOR EACH ROW EXECUTE FUNCTION public.cj_lp_summary_stamp();
CREATE TRIGGER cj_lp_summary_no_truncate
    BEFORE TRUNCATE ON public.cj_live_pulse_summary
    FOR EACH STATEMENT EXECUTE FUNCTION public.cj_lp_reject_truncate();

-- ---------------------------------------------------------------------------
-- 4. Anomaly spike triage queue for OPS-LIVE-PULSE.1
-- ---------------------------------------------------------------------------
CREATE TABLE public.cj_live_pulse_anomalies (
    anomaly_id text PRIMARY KEY
        CHECK (anomaly_id ~ '^lpa_[0-9a-f]{32}$'),
    place_id text NOT NULL
        CHECK (
            pg_catalog.char_length(place_id) BETWEEN 7 AND 96
            AND place_id ~ '^pl_[a-z]{2,12}_[a-z0-9]+(_[a-z0-9]+)*$'
            AND place_id !~* '(amap|gaode|autonavi|osm|nominatim)'
        ),
    city_slug text NOT NULL CHECK (city_slug ~ '^[a-z]{2,24}$'),
    signal_type text NOT NULL
        CHECK (signal_type IN (
            'foreign_card_ok',
            'queue_band',
            'passport_gate_smooth',
            'english_menu_available',
            'venue_unexpectedly_closed',
            'wifi_or_signal_dead_zone'
        )),
    rule_code text NOT NULL
        CHECK (rule_code IN (
            'BURST_VOLUME_SPIKE',
            'POLARITY_FLIP_SHOCK',
            'LOW_TRUST_COHORT_WAVE',
            'CRITICAL_CLOSURE_ALERT'
        )),
    severity text NOT NULL CHECK (severity IN ('P0', 'P1', 'P2')),
    status text NOT NULL DEFAULT 'open'
        CHECK (status IN ('open', 'confirmed_alert', 'dismissed_quarantined', 'resolved_expired')),
    metrics_json jsonb NOT NULL
        CHECK (public.cj_lp_valid_anomaly_metrics(metrics_json)),
    detected_at timestamptz NOT NULL DEFAULT pg_catalog.clock_timestamp()
        CHECK (pg_catalog.isfinite(detected_at)),
    resolved_at timestamptz
        CHECK (resolved_at IS NULL OR pg_catalog.isfinite(resolved_at)),
    resolved_by_staff text
        CHECK (resolved_by_staff IS NULL OR resolved_by_staff ~ '^[a-z0-9][a-z0-9._-]{0,63}$'),
    resolution_note text
        CHECK (resolution_note IS NULL OR pg_catalog.char_length(resolution_note) BETWEEN 1 AND 200),
    CONSTRAINT cj_lp_anomaly_resolution_complete CHECK (
        status = 'open' OR (resolved_at IS NOT NULL)
    )
);

-- Deduplicate open alerts per (place_id, signal_type, rule_code) to prevent alert floods.
CREATE UNIQUE INDEX idx_cj_lp_anomalies_one_open
    ON public.cj_live_pulse_anomalies (place_id, signal_type, rule_code)
    WHERE status = 'open';
CREATE INDEX idx_cj_lp_anomalies_open_queue
    ON public.cj_live_pulse_anomalies (severity ASC, detected_at DESC)
    WHERE status = 'open';

CREATE FUNCTION public.cj_lp_anomalies_stamp() RETURNS trigger
 LANGUAGE plpgsql VOLATILE SECURITY INVOKER SET search_path = '' AS $$
BEGIN
    IF TG_OP = 'INSERT' THEN
        NEW.detected_at := pg_catalog.clock_timestamp();
    ELSIF TG_OP = 'UPDATE' THEN
        IF NEW.anomaly_id IS DISTINCT FROM OLD.anomaly_id
           OR NEW.place_id IS DISTINCT FROM OLD.place_id
           OR NEW.city_slug IS DISTINCT FROM OLD.city_slug
           OR NEW.signal_type IS DISTINCT FROM OLD.signal_type
           OR NEW.rule_code IS DISTINCT FROM OLD.rule_code
           OR NEW.detected_at IS DISTINCT FROM OLD.detected_at THEN
            RAISE EXCEPTION USING ERRCODE = '42501', MESSAGE = 'anomaly identity fields are immutable';
        END IF;
        IF NEW.status <> 'open' AND OLD.status = 'open' THEN
            NEW.resolved_at := pg_catalog.clock_timestamp();
        END IF;
    END IF;
    RETURN NEW;
END;
$$;
REVOKE ALL ON FUNCTION public.cj_lp_anomalies_stamp() FROM PUBLIC;

CREATE TRIGGER cj_lp_anomalies_stamp_trig
    BEFORE INSERT OR UPDATE ON public.cj_live_pulse_anomalies
    FOR EACH ROW EXECUTE FUNCTION public.cj_lp_anomalies_stamp();
CREATE TRIGGER cj_lp_anomalies_no_truncate
    BEFORE TRUNCATE ON public.cj_live_pulse_anomalies
    FOR EACH STATEMENT EXECUTE FUNCTION public.cj_lp_reject_truncate();

-- ---------------------------------------------------------------------------
-- 5. Strictly append-only staff action audit ledger (12-month retention; zero runtime grants)
-- ---------------------------------------------------------------------------
CREATE TABLE public.cj_live_pulse_admin_audit (
    audit_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    staff_username text NOT NULL CHECK (staff_username ~ '^[a-z0-9][a-z0-9._-]{0,63}$'),
    action text NOT NULL CHECK (action IN (
        'confirm_alert',
        'dismiss_and_quarantine',
        'clear_override',
        'lock_place_cooldown'
    )),
    place_id text NOT NULL
        CHECK (
            pg_catalog.char_length(place_id) BETWEEN 7 AND 96
            AND place_id ~ '^pl_[a-z]{2,12}_[a-z0-9]+(_[a-z0-9]+)*$'
            AND place_id !~* '(amap|gaode|autonavi|osm|nominatim)'
        ),
    signal_type text NOT NULL
        CHECK (signal_type IN (
            'foreign_card_ok',
            'queue_band',
            'passport_gate_smooth',
            'english_menu_available',
            'venue_unexpectedly_closed',
            'wifi_or_signal_dead_zone'
        )),
    -- Opaque anomaly reference without ON DELETE RESTRICT so 180d anomaly retention cleanup
    -- can purge resolved tickets without conflicting with the 12-month immutable audit ledger.
    anomaly_id text CHECK (anomaly_id IS NULL OR anomaly_id ~ '^lpa_[0-9a-f]{32}$'),
    reason text NOT NULL CHECK (pg_catalog.char_length(reason) BETWEEN 1 AND 200),
    official_notice_url text
        CHECK (
            official_notice_url IS NULL
            OR (
                pg_catalog.char_length(official_notice_url) BETWEEN 12 AND 508
                AND official_notice_url ~ '^https://[^[:space:]]+$'
            )
        ),
    created_at timestamptz NOT NULL DEFAULT pg_catalog.clock_timestamp()
        CHECK (pg_catalog.isfinite(created_at))
);

CREATE INDEX idx_cj_lp_admin_audit_created
    ON public.cj_live_pulse_admin_audit (created_at DESC);
CREATE INDEX idx_cj_lp_admin_audit_place
    ON public.cj_live_pulse_admin_audit (place_id, created_at DESC);

CREATE FUNCTION public.cj_lp_audit_stamp() RETURNS trigger
 LANGUAGE plpgsql VOLATILE SECURITY INVOKER SET search_path = '' AS $$
BEGIN
    NEW.created_at := pg_catalog.clock_timestamp();
    RETURN NEW;
END;
$$;
REVOKE ALL ON FUNCTION public.cj_lp_audit_stamp() FROM PUBLIC;

CREATE TRIGGER cj_lp_audit_stamp_trig
    BEFORE INSERT ON public.cj_live_pulse_admin_audit
    FOR EACH ROW EXECUTE FUNCTION public.cj_lp_audit_stamp();
CREATE TRIGGER cj_lp_audit_no_mutate
    BEFORE UPDATE OR DELETE ON public.cj_live_pulse_admin_audit
    FOR EACH ROW EXECUTE FUNCTION public.cj_lp_audit_append_only();
CREATE TRIGGER cj_lp_audit_no_truncate
    BEFORE TRUNCATE ON public.cj_live_pulse_admin_audit
    FOR EACH STATEMENT EXECUTE FUNCTION public.cj_lp_reject_truncate();

-- ---------------------------------------------------------------------------
-- 6. Anti-spam & k-anonymity aggregation views (security_invoker = true: caller RLS enforced)
-- ---------------------------------------------------------------------------
CREATE VIEW public.cj_live_pulse_active_signals_view
    WITH (security_invoker = true) AS
SELECT
    place_id,
    place_ref,
    city_slug,
    signal_type,
    badge_state,
    CASE
        WHEN badge_state = 'admin_override_locked' THEN COALESCE(admin_override_value, dominant_value)
        ELSE dominant_value
    END AS dominant_value,
    consensus_ratio_bps,
    wilson_lower_bps,
    independent_n,
    independent_n_7d,
    independent_n_90d,
    last_bucket_utc,
    CASE
        WHEN badge_state = 'admin_override_locked' THEN admin_override_expires_at
        ELSE summary_expires_at
    END AS summary_expires_at,
    (badge_state = 'verified_consensus' AND independent_n_7d >= 3) AS verified_this_week
FROM public.cj_live_pulse_summary
WHERE badge_state IN ('verified_consensus', 'mixed_signal', 'alert_caution', 'admin_override_locked')
  AND (
      (badge_state = 'admin_override_locked'
       AND admin_override_value IS NOT NULL
       AND admin_override_expires_at IS NOT NULL
       AND admin_override_expires_at > pg_catalog.clock_timestamp())
      OR (badge_state <> 'admin_override_locked'
          AND summary_expires_at IS NOT NULL
          AND summary_expires_at > pg_catalog.clock_timestamp())
  );

CREATE VIEW public.cj_live_pulse_public_k5_view
    WITH (security_invoker = true) AS
SELECT
    place_id,
    city_slug,
    signal_type,
    badge_state,
    CASE
        WHEN badge_state = 'admin_override_locked' THEN COALESCE(admin_override_value, dominant_value)
        ELSE dominant_value
    END AS dominant_value,
    consensus_ratio_bps,
    independent_n_90d,
    (badge_state = 'verified_consensus' AND independent_n_7d >= 3) AS verified_this_week,
    (last_bucket_utc AT TIME ZONE 'Asia/Shanghai')::date AS last_observed_day
FROM public.cj_live_pulse_summary
WHERE independent_n_90d >= 5
  AND badge_state IN ('verified_consensus', 'mixed_signal', 'alert_caution', 'admin_override_locked')
  AND (
      (badge_state = 'admin_override_locked'
       AND admin_override_value IS NOT NULL
       AND admin_override_expires_at IS NOT NULL
       AND admin_override_expires_at > pg_catalog.clock_timestamp())
      OR (badge_state <> 'admin_override_locked'
          AND summary_expires_at IS NOT NULL
          AND summary_expires_at > pg_catalog.clock_timestamp())
  );

-- ---------------------------------------------------------------------------
-- 7. ENABLE + FORCE ROW LEVEL SECURITY & Least-Privilege Grants
--    (Zero privileges for cj_ops_metrics_ro, cj_ops_feedback_ro, cj_signin_worker,
--     cj_signin_admin, cj_ops_console, or PUBLIC — ADR-0020 physical isolation.)
-- ---------------------------------------------------------------------------
ALTER TABLE public.cj_live_pulse_account_salt ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.cj_live_pulse_account_salt FORCE ROW LEVEL SECURITY;
ALTER TABLE public.cj_live_pulse_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.cj_live_pulse_events FORCE ROW LEVEL SECURITY;
ALTER TABLE public.cj_live_pulse_summary ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.cj_live_pulse_summary FORCE ROW LEVEL SECURITY;
ALTER TABLE public.cj_live_pulse_anomalies ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.cj_live_pulse_anomalies FORCE ROW LEVEL SECURITY;
ALTER TABLE public.cj_live_pulse_admin_audit ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.cj_live_pulse_admin_audit FORCE ROW LEVEL SECURITY;

REVOKE ALL ON public.cj_live_pulse_account_salt,
              public.cj_live_pulse_events,
              public.cj_live_pulse_summary,
              public.cj_live_pulse_anomalies,
              public.cj_live_pulse_admin_audit,
              public.cj_live_pulse_active_signals_view,
              public.cj_live_pulse_public_k5_view
    FROM PUBLIC;

-- 7a. cj_live_pulse_account_salt: strictly owner-bound to cj.message_scope + account_retired.
CREATE POLICY lp_salt_owner ON public.cj_live_pulse_account_salt TO cj_m1_runtime
    USING (scope = (SELECT nullif(pg_catalog.current_setting('cj.message_scope', true), '')))
    WITH CHECK (scope = (SELECT nullif(pg_catalog.current_setting('cj.message_scope', true), '')));
CREATE POLICY account_retired ON public.cj_live_pulse_account_salt AS RESTRICTIVE TO cj_m1_runtime
    USING (public.cj_account_scope_current(scope))
    WITH CHECK (public.cj_account_scope_current(scope));
GRANT SELECT, INSERT ON public.cj_live_pulse_account_salt TO cj_m1_runtime;
GRANT UPDATE(salt_bytes, rotated_at) ON public.cj_live_pulse_account_salt TO cj_m1_runtime;

-- 7b. cj_live_pulse_events: active non-retired scope context required for runtime; zero DELETE.
CREATE POLICY lp_events_runtime_read ON public.cj_live_pulse_events FOR SELECT TO cj_m1_runtime
    USING (
        (SELECT nullif(pg_catalog.current_setting('cj.message_scope', true), '')) IS NOT NULL
        AND (SELECT public.cj_account_scope_current(nullif(pg_catalog.current_setting('cj.message_scope', true), '')))
    );
CREATE POLICY lp_events_runtime_insert ON public.cj_live_pulse_events FOR INSERT TO cj_m1_runtime
    WITH CHECK (
        (SELECT nullif(pg_catalog.current_setting('cj.message_scope', true), '')) IS NOT NULL
        AND (SELECT public.cj_account_scope_current(nullif(pg_catalog.current_setting('cj.message_scope', true), '')))
    );
CREATE POLICY lp_events_runtime_undo ON public.cj_live_pulse_events FOR UPDATE TO cj_m1_runtime
    USING (
        status = 'active'
        AND undo_token_hash IS NOT NULL
        AND undo_expires_at > pg_catalog.clock_timestamp()
        AND (SELECT nullif(pg_catalog.current_setting('cj.message_scope', true), '')) IS NOT NULL
        AND (SELECT public.cj_account_scope_current(nullif(pg_catalog.current_setting('cj.message_scope', true), '')))
    )
    WITH CHECK (status = 'undone');
GRANT SELECT, INSERT ON public.cj_live_pulse_events TO cj_m1_runtime;
GRANT UPDATE(status, undo_token_hash) ON public.cj_live_pulse_events TO cj_m1_runtime;

-- Retention cleanup for cj_local_cleanup (24h grace after TTL expiry, or clear before rollback).
CREATE POLICY lp_events_cleanup_read ON public.cj_live_pulse_events FOR SELECT TO cj_local_cleanup
    USING ((SELECT pg_catalog.current_setting('cj.cleanup_purpose', true)) IN ('live_pulse_retention', 'live_pulse_clear'));
CREATE POLICY lp_events_cleanup_delete ON public.cj_live_pulse_events FOR DELETE TO cj_local_cleanup
    USING (
        ((SELECT pg_catalog.current_setting('cj.cleanup_purpose', true)) = 'live_pulse_retention'
         AND expires_at < pg_catalog.clock_timestamp() - interval '24 hours')
        OR (SELECT pg_catalog.current_setting('cj.cleanup_purpose', true)) = 'live_pulse_clear'
    );
GRANT SELECT, DELETE ON public.cj_live_pulse_events TO cj_local_cleanup;

-- 7c. cj_live_pulse_summary: active scope OR public-export GUC k>=5; runtime never modifies admin columns.
CREATE POLICY lp_summary_runtime_read ON public.cj_live_pulse_summary FOR SELECT TO cj_m1_runtime
    USING (
        (
            (SELECT nullif(pg_catalog.current_setting('cj.message_scope', true), '')) IS NOT NULL
            AND (SELECT public.cj_account_scope_current(nullif(pg_catalog.current_setting('cj.message_scope', true), '')))
        )
        OR (
            (SELECT pg_catalog.current_setting('cj.live_pulse_public_export', true)) = '1'
            AND independent_n_90d >= 5
            AND badge_state IN ('verified_consensus', 'mixed_signal', 'alert_caution', 'admin_override_locked')
        )
    );
CREATE POLICY lp_summary_runtime_write ON public.cj_live_pulse_summary FOR INSERT TO cj_m1_runtime
    WITH CHECK (
        (SELECT nullif(pg_catalog.current_setting('cj.message_scope', true), '')) IS NOT NULL
        AND (SELECT public.cj_account_scope_current(nullif(pg_catalog.current_setting('cj.message_scope', true), '')))
    );
CREATE POLICY lp_summary_runtime_update ON public.cj_live_pulse_summary FOR UPDATE TO cj_m1_runtime
    USING (
        (SELECT nullif(pg_catalog.current_setting('cj.message_scope', true), '')) IS NOT NULL
        AND (SELECT public.cj_account_scope_current(nullif(pg_catalog.current_setting('cj.message_scope', true), '')))
    )
    WITH CHECK (
        (SELECT nullif(pg_catalog.current_setting('cj.message_scope', true), '')) IS NOT NULL
        AND (SELECT public.cj_account_scope_current(nullif(pg_catalog.current_setting('cj.message_scope', true), '')))
    );
GRANT SELECT, INSERT ON public.cj_live_pulse_summary TO cj_m1_runtime;
GRANT UPDATE(badge_state, dominant_value, value_weights_json, weighted_total, consensus_ratio_bps, wilson_lower_bps,
             independent_n, independent_n_7d, independent_n_90d, last_bucket_utc, summary_expires_at, updated_at)
    ON public.cj_live_pulse_summary TO cj_m1_runtime;

CREATE POLICY lp_summary_cleanup_clear ON public.cj_live_pulse_summary FOR ALL TO cj_local_cleanup
    USING ((SELECT pg_catalog.current_setting('cj.cleanup_purpose', true)) = 'live_pulse_clear')
    WITH CHECK (false);
GRANT SELECT, DELETE ON public.cj_live_pulse_summary TO cj_local_cleanup;

GRANT SELECT ON public.cj_live_pulse_active_signals_view TO cj_m1_runtime;
GRANT SELECT ON public.cj_live_pulse_public_k5_view TO cj_m1_runtime;

-- 7d. cj_live_pulse_anomalies: runtime INSERT/SELECT open only; cleanup retention 180d.
CREATE POLICY lp_anomalies_runtime_read ON public.cj_live_pulse_anomalies FOR SELECT TO cj_m1_runtime
    USING (
        (SELECT nullif(pg_catalog.current_setting('cj.message_scope', true), '')) IS NOT NULL
        AND (SELECT public.cj_account_scope_current(nullif(pg_catalog.current_setting('cj.message_scope', true), '')))
    );
CREATE POLICY lp_anomalies_runtime_insert ON public.cj_live_pulse_anomalies FOR INSERT TO cj_m1_runtime
    WITH CHECK (
        status = 'open'
        AND (SELECT nullif(pg_catalog.current_setting('cj.message_scope', true), '')) IS NOT NULL
        AND (SELECT public.cj_account_scope_current(nullif(pg_catalog.current_setting('cj.message_scope', true), '')))
    );
GRANT SELECT, INSERT ON public.cj_live_pulse_anomalies TO cj_m1_runtime;

CREATE POLICY lp_anomalies_cleanup_read ON public.cj_live_pulse_anomalies FOR SELECT TO cj_local_cleanup
    USING ((SELECT pg_catalog.current_setting('cj.cleanup_purpose', true)) IN ('live_pulse_retention', 'live_pulse_clear'));
CREATE POLICY lp_anomalies_cleanup_delete ON public.cj_live_pulse_anomalies FOR DELETE TO cj_local_cleanup
    USING (
        ((SELECT pg_catalog.current_setting('cj.cleanup_purpose', true)) = 'live_pulse_retention'
         AND status <> 'open'
         AND resolved_at < pg_catalog.clock_timestamp() - interval '180 days')
        OR (SELECT pg_catalog.current_setting('cj.cleanup_purpose', true)) = 'live_pulse_clear'
    );
GRANT SELECT, DELETE ON public.cj_live_pulse_anomalies TO cj_local_cleanup;

-- 7e. cj_live_pulse_admin_audit: operator-only append-only ledger; zero grants to cj_m1_runtime or cj_local_cleanup.
