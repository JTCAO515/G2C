-- jtadmin 3.0 (Refs #2969):
--   1. Expand jt_workbench.audit vocabulary with margin_*, experiment_*, and kb_triage_* actions and metadata columns.
--   2. Add append-only margin_cost_schedules (SELECT, INSERT only), margin_reconciliation_snapshots
--      (column-scoped UPDATE only), and strictly append-only margin_audit (SELECT, INSERT only).
--   3. Add ADR-0018 commission-isolated experiments table with PostgreSQL CHECK four-eyes (reviewer <> author)
--      AND BEFORE INSERT OR UPDATE trigger `experiments_adr0018_guard()` blocking any commission/revenue feature
--      or official-only venue affiliate link at the database engine layer, plus experiment_metric_snapshots and
--      strictly append-only experiment_audit.
--   4. Add kb_triage_tickets (conflict / expiry / missing-coords / recheck triage workflow) and strictly
--      append-only kb_triage_audit.
-- Runs as jt_workbench_owner inside the migrate transaction; safe to repeat.

-- 1. Expand immutable global workbench audit vocabulary.
DO $$
DECLARE
    old_check text;
BEGIN
    FOR old_check IN
        SELECT conname FROM pg_constraint
        WHERE conrelid = 'jt_workbench.audit'::regclass AND contype = 'c'
          AND pg_get_constraintdef(oid) LIKE '%''login_failed''%'
    LOOP
        EXECUTE format('ALTER TABLE jt_workbench.audit DROP CONSTRAINT %I', old_check);
    END LOOP;
END $$;
ALTER TABLE jt_workbench.audit ADD CONSTRAINT audit_action_check CHECK (action IN (
    'login', 'login_failed', 'logout', 'account_created', 'account_disabled', 'account_unlocked',
    'role_changed', 'totp_bound', 'totp_rebind_authorized', 'view', 'annotate', 'export', 'reveal', 'decide',
    'account_enabled', 'account_deleted', 'password_reset', 'beta_roster_export',
    'signin_user_lookup', 'signin_sessions_revoked', 'signin_account_suspended', 'signin_account_resumed',
    'picks_propose', 'picks_publish', 'picks_revoke', 'picks_reject', 'picks_cancel',
    'picks_ticket_create', 'picks_ticket_dismiss', 'picks_export',
    'early_access_enqueue', 'early_access_import', 'early_access_approve',
    'early_access_reject', 'early_access_lookup',
    'feedback_view', 'feedback_export',
    'switch_request_create', 'switch_request_approve', 'switch_request_reject',
    'switch_request_cancel', 'switch_apply', 'switch_kill',
    'concierge_view', 'concierge_advance', 'concierge_clear_note',
    'growth_snapshot_import',
    'billing_query', 'billing_promo_create', 'billing_promo_disable',
    'billing_refund_create', 'billing_refund_approve', 'billing_refund_reject',
    'margin_snapshot_import', 'margin_schedule_update',
    'experiment_propose', 'experiment_guard_blocked',
    'experiment_approve', 'experiment_reject', 'experiment_cancel',
    'experiment_activate', 'experiment_kill', 'experiment_metrics_import',
    'kb_triage_create', 'kb_triage_transition'
));

ALTER TABLE jt_workbench.audit ADD COLUMN IF NOT EXISTS margin_ref text;
ALTER TABLE jt_workbench.audit ADD COLUMN IF NOT EXISTS margin_reason text;
ALTER TABLE jt_workbench.audit DROP CONSTRAINT IF EXISTS audit_margin_check;
ALTER TABLE jt_workbench.audit ADD CONSTRAINT audit_margin_check CHECK (
    (margin_ref IS NULL OR margin_ref ~ '^[a-z0-9:_-]{1,64}$')
    AND (margin_reason IS NULL OR char_length(margin_reason) BETWEEN 1 AND 280)
    AND CASE
        WHEN action IN ('margin_snapshot_import', 'margin_schedule_update') THEN
            margin_ref IS NOT NULL AND margin_reason IS NOT NULL
        ELSE margin_ref IS NULL AND margin_reason IS NULL
    END
);

ALTER TABLE jt_workbench.audit ADD COLUMN IF NOT EXISTS experiment_ref text;
ALTER TABLE jt_workbench.audit ADD COLUMN IF NOT EXISTS experiment_reason text;
ALTER TABLE jt_workbench.audit DROP CONSTRAINT IF EXISTS audit_experiment_check;
ALTER TABLE jt_workbench.audit ADD CONSTRAINT audit_experiment_check CHECK (
    (experiment_ref IS NULL OR experiment_ref ~ '^[a-z0-9:_-]{1,64}$')
    AND (experiment_reason IS NULL OR char_length(experiment_reason) BETWEEN 1 AND 280)
    AND CASE
        WHEN action IN (
            'experiment_propose', 'experiment_guard_blocked',
            'experiment_approve', 'experiment_reject', 'experiment_cancel',
            'experiment_activate', 'experiment_kill', 'experiment_metrics_import'
        ) THEN
            experiment_ref IS NOT NULL AND experiment_reason IS NOT NULL
        ELSE experiment_ref IS NULL AND experiment_reason IS NULL
    END
);

ALTER TABLE jt_workbench.audit ADD COLUMN IF NOT EXISTS kb_triage_ref text;
ALTER TABLE jt_workbench.audit ADD COLUMN IF NOT EXISTS kb_triage_reason text;
ALTER TABLE jt_workbench.audit DROP CONSTRAINT IF EXISTS audit_kb_triage_check;
ALTER TABLE jt_workbench.audit ADD CONSTRAINT audit_kb_triage_check CHECK (
    (kb_triage_ref IS NULL OR kb_triage_ref ~ '^[a-z0-9:_-]{1,64}$')
    AND (kb_triage_reason IS NULL OR char_length(kb_triage_reason) BETWEEN 1 AND 280)
    AND CASE
        WHEN action IN ('kb_triage_create', 'kb_triage_transition') THEN
            kb_triage_ref IS NOT NULL AND kb_triage_reason IS NOT NULL
        ELSE kb_triage_ref IS NULL AND kb_triage_reason IS NULL
    END
);

-- 2. Net Margin Cockpit tables (strict integer minor units, three-entity ledger isolation, zero PII).
CREATE TABLE IF NOT EXISTS jt_workbench.margin_cost_schedules (
    schedule_id text PRIMARY KEY CHECK (schedule_id ~ '^[0-9a-f]{32}$'),
    rail_code text NOT NULL CHECK (rail_code IN (
        'apple_iap_sbp', 'apple_iap_std',
        'web_airwallex_hk', 'web_stripe_hk', 'web_stripe_us', 'apple_pay_hk',
        'supplier_mor_l2', 'l2_supplier_sdk', 'l1_affiliate_cps',
        'cn_alipay_wechat', 'b2b_wire'
    )),
    legal_entity text NOT NULL CHECK (legal_entity IN ('CN_GZ', 'HK', 'US_NM')),
    currency text NOT NULL CHECK (currency ~ '^[A-Z]{3}$'),
    fee_bps integer NOT NULL CHECK (fee_bps BETWEEN 0 AND 10000),
    fixed_fee_minor integer NOT NULL DEFAULT 0 CHECK (fixed_fee_minor >= 0 AND fixed_fee_minor <= 100000000),
    fx_spread_bps integer NOT NULL DEFAULT 0 CHECK (fx_spread_bps BETWEEN 0 AND 10000),
    unit_cogs_minor integer NOT NULL DEFAULT 0 CHECK (unit_cogs_minor >= 0 AND unit_cogs_minor <= 100000000),
    effective_from date NOT NULL,
    version_num integer NOT NULL CHECK (version_num >= 1),
    reason text NOT NULL CHECK (char_length(reason) BETWEEN 1 AND 280),
    created_by text NOT NULL REFERENCES jt_workbench.accounts (username),
    created_at bigint NOT NULL,
    UNIQUE (rail_code, legal_entity, currency, version_num),
    CHECK (
        (legal_entity = 'CN_GZ' AND rail_code IN ('apple_iap_sbp', 'apple_iap_std', 'cn_alipay_wechat', 'l2_supplier_sdk', 'l1_affiliate_cps', 'supplier_mor_l2'))
        OR (legal_entity = 'HK' AND rail_code IN ('web_airwallex_hk', 'web_stripe_hk', 'apple_pay_hk', 'supplier_mor_l2', 'l2_supplier_sdk', 'l1_affiliate_cps', 'b2b_wire'))
        OR (legal_entity = 'US_NM' AND rail_code IN ('web_stripe_us', 'supplier_mor_l2', 'l2_supplier_sdk', 'l1_affiliate_cps'))
    )
);
CREATE INDEX IF NOT EXISTS margin_cost_schedules_lookup_idx
    ON jt_workbench.margin_cost_schedules (rail_code, legal_entity, currency, version_num DESC);

CREATE TABLE IF NOT EXISTS jt_workbench.margin_reconciliation_snapshots (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    period_day date NOT NULL,
    legal_entity text NOT NULL CHECK (legal_entity IN ('CN_GZ', 'HK', 'US_NM')),
    revenue_line text NOT NULL CHECK (revenue_line IN (
        'trip_pass', 'esim', 'hotel_commission', 'remote_concierge', 'audio_guide'
    )),
    rail_code text NOT NULL CHECK (rail_code IN (
        'apple_iap_sbp', 'apple_iap_std',
        'web_airwallex_hk', 'web_stripe_hk', 'web_stripe_us', 'apple_pay_hk',
        'supplier_mor_l2', 'l2_supplier_sdk', 'l1_affiliate_cps',
        'cn_alipay_wechat', 'b2b_wire'
    )),
    mode text NOT NULL CHECK (mode IN ('L1', 'L2', 'L3', 'L4')),
    currency text NOT NULL CHECK (currency ~ '^[A-Z]{3}$'),
    orders_count integer NOT NULL DEFAULT 0 CHECK (orders_count >= 0 AND orders_count <= 100000000),
    gross_amount_minor bigint NOT NULL DEFAULT 0 CHECK (gross_amount_minor >= 0),
    refund_amount_minor bigint NOT NULL DEFAULT 0 CHECK (refund_amount_minor >= 0 AND refund_amount_minor <= gross_amount_minor),
    indirect_tax_minor bigint NOT NULL DEFAULT 0 CHECK (indirect_tax_minor >= 0),
    channel_fee_minor bigint NOT NULL DEFAULT 0 CHECK (channel_fee_minor >= 0),
    fulfillment_cogs_minor bigint NOT NULL DEFAULT 0 CHECK (fulfillment_cogs_minor >= 0),
    fx_bank_fee_minor bigint NOT NULL DEFAULT 0 CHECK (fx_bank_fee_minor >= 0),
    promo_subsidy_minor bigint NOT NULL DEFAULT 0 CHECK (promo_subsidy_minor >= 0),
    non_withdrawable_credit_minor bigint NOT NULL DEFAULT 0 CHECK (non_withdrawable_credit_minor >= 0),
    bank_net_received_minor bigint NOT NULL DEFAULT 0 CHECK (bank_net_received_minor >= 0),
    reconciled_batches_count integer NOT NULL DEFAULT 0 CHECK (reconciled_batches_count >= 0 AND reconciled_batches_count <= 1000000),
    cost_basis text NOT NULL CHECK (cost_basis IN ('actual', 'estimated')),
    reconciliation_state text NOT NULL CHECK (reconciliation_state IN (
        'estimated', 'pending_settlement', 'reconciled', 'variance'
    )),
    overdue_receivable_days integer NOT NULL DEFAULT 0 CHECK (overdue_receivable_days >= 0 AND overdue_receivable_days <= 3650),
    medical_commission_minor bigint NOT NULL DEFAULT 0 CHECK (medical_commission_minor >= 0),
    sub_category text NOT NULL DEFAULT '' CHECK (sub_category IN (
        '', 'cn_medical_escort', 'business_concierge', 'restaurant_booking', 'phone_assist',
        'starter_pack_pass', 'starter_pack_esim', 'audio_city_pack', 'audio_single_route'
    )),
    source_label text NOT NULL CHECK (source_label ~ '^[a-z0-9._:-]{1,64}$'),
    imported_by text NOT NULL REFERENCES jt_workbench.accounts (username),
    imported_at bigint NOT NULL,
    UNIQUE (period_day, legal_entity, revenue_line, rail_code, currency, source_label),
    CHECK (
        (legal_entity = 'CN_GZ' AND rail_code IN ('apple_iap_sbp', 'apple_iap_std', 'cn_alipay_wechat', 'l2_supplier_sdk', 'l1_affiliate_cps', 'supplier_mor_l2'))
        OR (legal_entity = 'HK' AND rail_code IN ('web_airwallex_hk', 'web_stripe_hk', 'apple_pay_hk', 'supplier_mor_l2', 'l2_supplier_sdk', 'l1_affiliate_cps', 'b2b_wire'))
        OR (legal_entity = 'US_NM' AND rail_code IN ('web_stripe_us', 'supplier_mor_l2', 'l2_supplier_sdk', 'l1_affiliate_cps'))
    )
);
CREATE INDEX IF NOT EXISTS margin_snapshots_day_entity_idx
    ON jt_workbench.margin_reconciliation_snapshots (period_day DESC, legal_entity, revenue_line);

CREATE TABLE IF NOT EXISTS jt_workbench.margin_audit (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    timestamp bigint NOT NULL,
    actor text NOT NULL REFERENCES jt_workbench.accounts (username),
    action text NOT NULL CHECK (action IN ('snapshot_import', 'schedule_update', 'query_live')),
    target_ref text NOT NULL CHECK (target_ref ~ '^[a-z0-9:_-]{1,64}$'),
    outcome text NOT NULL CHECK (outcome IN ('success', 'denied', 'invalid', 'conflict', 'unavailable')),
    reason text CHECK (reason IS NULL OR char_length(reason) <= 280)
);
CREATE INDEX IF NOT EXISTS margin_audit_ref_idx ON jt_workbench.margin_audit (target_ref, id DESC);

-- 3. ADR-0018 Commission-Isolated A/B Experiments tables + engine-level guard trigger.
CREATE TABLE IF NOT EXISTS jt_workbench.experiments (
    exp_id text PRIMARY KEY CHECK (exp_id ~ '^[0-9a-f]{32}$'),
    experiment_key text NOT NULL UNIQUE CHECK (experiment_key ~ '^[a-z][a-z0-9_-]{2,63}$'),
    title text NOT NULL CHECK (char_length(title) BETWEEN 1 AND 120),
    surface text NOT NULL CHECK (surface IN (
        'onboarding_copy', 'paywall_presentation', 'web_tool_cta',
        'trip_readiness_ux', 'neutral_ranking_tiebreak',
        'audio_guide_preview', 'notification_timing'
    )),
    platform text NOT NULL CHECK (platform IN ('ios_native', 'android_native', 'web', 'all')),
    hypothesis text NOT NULL CHECK (char_length(hypothesis) BETWEEN 1 AND 400),
    bucket_unit text NOT NULL CHECK (bucket_unit IN ('hmac_account_bucket', 'anon_session_bucket')),
    traffic_bps integer NOT NULL CHECK (traffic_bps BETWEEN 100 AND 10000),
    start_date date NOT NULL,
    end_date date NOT NULL,
    config_json jsonb NOT NULL,
    config_sha256 text NOT NULL CHECK (config_sha256 ~ '^[0-9a-f]{64}$'),
    neutrality_verified boolean NOT NULL CHECK (neutrality_verified = true),
    uses_commission_features boolean NOT NULL CHECK (uses_commission_features = false),
    targets_official_only_affiliate boolean NOT NULL CHECK (targets_official_only_affiliate = false),
    state text NOT NULL DEFAULT 'pending_review' CHECK (state IN (
        'pending_review', 'approved', 'rejected', 'cancelled',
        'running', 'paused', 'ended', 'killed'
    )),
    author text NOT NULL REFERENCES jt_workbench.accounts (username),
    created_at bigint NOT NULL,
    reviewer text REFERENCES jt_workbench.accounts (username),
    reviewed_at bigint,
    review_note text CHECK (review_note IS NULL OR char_length(review_note) BETWEEN 1 AND 280),
    activated_by text REFERENCES jt_workbench.accounts (username),
    activated_at bigint,
    killed_by text REFERENCES jt_workbench.accounts (username),
    killed_at bigint,
    kill_reason text CHECK (kill_reason IS NULL OR char_length(kill_reason) BETWEEN 1 AND 280),
    CHECK (end_date > start_date AND (end_date - start_date) <= 90),
    CHECK (reviewer IS NULL OR reviewer <> author),
    CHECK (state <> 'pending_review' OR (reviewer IS NULL AND reviewed_at IS NULL AND review_note IS NULL)),
    CHECK (state NOT IN ('approved', 'rejected') OR (reviewer IS NOT NULL AND reviewed_at IS NOT NULL AND review_note IS NOT NULL)),
    CHECK (state <> 'killed' OR (killed_by IS NOT NULL AND killed_at IS NOT NULL AND kill_reason IS NOT NULL))
);
CREATE INDEX IF NOT EXISTS experiments_state_idx ON jt_workbench.experiments (state, created_at DESC);

CREATE OR REPLACE FUNCTION jt_workbench.experiments_adr0018_guard()
RETURNS trigger
LANGUAGE plpgsql
SET search_path = pg_catalog
AS $$
DECLARE
    cfg_norm text;
    cfg_scrubbed text;
    meta_norm text;
    revenue_pat text;
    official_pat text;
    affiliate_pat text;
BEGIN
    IF NEW.neutrality_verified IS DISTINCT FROM true
       OR NEW.uses_commission_features IS DISTINCT FROM false
       OR NEW.targets_official_only_affiliate IS DISTINCT FROM false THEN
        RAISE EXCEPTION 'ADR-0018 neutrality columns violated' USING ERRCODE = '42501';
    END IF;

    cfg_norm := pg_catalog.regexp_replace(
        pg_catalog.lower(NEW.config_json::text),
        U&'[[:space:]\200B\200C\200D\FEFF]+',
        '',
        'g'
    );
    -- Remove explicit benign compliance declaration literals before scanning for forbidden yield/affiliate tokens.
    cfg_scrubbed := pg_catalog.replace(cfg_norm, '"neutrality_invariant":"zero_commission_bias"', '');
    cfg_scrubbed := pg_catalog.replace(cfg_scrubbed, '"uses_commission_features":false', '');
    cfg_scrubbed := pg_catalog.replace(cfg_scrubbed, '"partner_links_on_official_venues":false', '');
    cfg_scrubbed := pg_catalog.replace(cfg_scrubbed, '"partner_links":false', '');

    revenue_pat := '(commission_?(rate|bps|pct|amount)?|expected_?commission|confirmed_?commission|'
        || 'margin_?(bps|rate|amount)?|markup_?(bps|rate)?|partner_?(priority|boost|rank)|'
        || 'sponsor(ed|_?rank)|is_?sponsored|is_?promoted|boost_?score|kickback|rebate(_?bps)?|'
        || 'affiliate_?(rate|commission)|revenue_?share|payout_?bps|yield_?score|'
        || '佣金|返佣|回扣|加价排序|合作加权|推广加权|赞助置顶|分润排序)';

    IF cfg_scrubbed ~* revenue_pat THEN
        RAISE EXCEPTION 'ADR-0018 commission or revenue yield feature forbidden in experiments'
            USING ERRCODE = '42501';
    END IF;

    meta_norm := pg_catalog.regexp_replace(
        pg_catalog.lower(NEW.title || ' ' || NEW.hypothesis),
        U&'[[:space:]\200B\200C\200D\FEFF]+',
        '',
        'g'
    );
    IF meta_norm ~* '(返佣排序|加价排序|合作加权|推广加权|赞助置顶|分润排序|ticket_proxy|代抢|代约加价)' THEN
        RAISE EXCEPTION 'ADR-0018 forbidden monetization objective in experiment metadata'
            USING ERRCODE = '42501';
    END IF;

    official_pat := '(beijing\.palace-museum|故宫|紫禁城|forbiddencity|palacemuseum|dpm\.org\.cn|'
        || 'beijing\.national-museum|国家博物馆|chnmuseum\.cn|'
        || 'beijing\.mao-mausoleum|毛主席纪念堂|maomausoleum|'
        || 'beijing\.tiananmen-rostrum|天安门城楼|tiananmenchenglou|'
        || 'beijing\.tiananmen-square|天安门广场|tiananmensquare|'
        || 'beijing\.prince-gong-mansion|恭王府|pgm\.org\.cn|'
        || 'xian\.shaanxi-history-museum|陕西历史博物馆|陕历博|sxhm\.com|'
        || 'xian\.beilin-museum|西安碑林|碑林博物馆|beilin-museum\.com|'
        || 'chengdu\.museum|成都博物馆|cdmuseum\.com|'
        || 'shanghai\.museum-east|上海博物馆东馆|shanghaimuseum|'
        || 'suzhou\.suzhou-museum-main|苏州博物馆|苏博本馆|szmuseum\.com|'
        || 'deyang\.sanxingdui-museum|三星堆|sxd\.cn|'
        || 'nanjing\.nanjing-museum|南京博物院|njmuseum\.com|'
        || 'nanjing\.sun-yat-sen-mausoleum|中山陵|'
        || 'nanjing\.nanjing-massacre-memorial|南京大屠杀|19371213\.com\.cn|'
        || 'xiamen\.gulangyu-ferry|鼓浪屿轮渡|xmferry\.com|'
        || 'xiamen\.xiamen-university|厦门大学|baowei\.xmu\.edu\.cn|'
        || 'hangzhou\.lingyin-feilaifeng|灵隐寺|飞来峰|lingyinsi\.org|'
        || 'hangzhou\.liangzhu-archaeological-ruins|良渚|liangzhusite\.com|'
        || 'hangzhou\.zhejiang-provincial-museum|浙江省博物馆|zjmuseum\.com\.cn|'
        || 'wuhan\.hubei-provincial-museum|湖北省博物馆|hbww\.org\.cn|'
        || 'changsha\.hunan-museum|湖南博物院|hnmuseum\.com|'
        || 'dunhuang\.mogao-caves|莫高窟|mgk\.org\.cn|'
        || 'lhasa\.potala-palace|布达拉宫|'
        || 'beijing\.lama-temple|雍和宫|'
        || 'shanghai\.astronomy-museum|上海天文馆|sstm-sam\.org\.cn|'
        || 'guangzhou\.guangdong-museum|广东省博物馆|gdmuseum\.com|'
        || 'zhengzhou\.henan-museum|河南博物院|chnmus\.net|'
        || 'lijiang\.jade-dragon-snow-mountain-cableway|玉龙雪山大索道|'
        || 'chongqing\.three-gorges-museum|三峡博物馆|3gmuseum\.cn)';

    affiliate_pat := '("partner_links":true|tp\.media|travelpayouts|klook|viator|ticket_proxy|'
        || 'affiliate|partner_id|marker=|sub_id=|代抢|代约加价)';

    IF (cfg_norm ~* official_pat OR meta_norm ~* official_pat) AND cfg_scrubbed ~* affiliate_pat THEN
        RAISE EXCEPTION 'ADR-0018 official-only venue affiliate link forbidden in experiments'
            USING ERRCODE = '42501';
    END IF;

    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS trg_experiments_adr0018_guard ON jt_workbench.experiments;
CREATE TRIGGER trg_experiments_adr0018_guard
    BEFORE INSERT OR UPDATE ON jt_workbench.experiments
    FOR EACH ROW EXECUTE FUNCTION jt_workbench.experiments_adr0018_guard();

CREATE TABLE IF NOT EXISTS jt_workbench.experiment_metric_snapshots (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    exp_id text NOT NULL REFERENCES jt_workbench.experiments (exp_id),
    variant_key text NOT NULL CHECK (variant_key ~ '^[a-z][a-z0-9_-]{1,31}$'),
    day date NOT NULL,
    exposures integer NOT NULL DEFAULT 0 CHECK (exposures >= 0 AND exposures <= 100000000),
    primary_conversions integer NOT NULL DEFAULT 0 CHECK (primary_conversions >= 0 AND primary_conversions <= exposures),
    guardrail_official_share_bps integer CHECK (guardrail_official_share_bps IS NULL OR guardrail_official_share_bps BETWEEN 0 AND 10000),
    guardrail_refund_bps integer CHECK (guardrail_refund_bps IS NULL OR guardrail_refund_bps BETWEEN 0 AND 10000),
    source_label text NOT NULL CHECK (source_label ~ '^[a-z0-9._:-]{1,64}$'),
    imported_by text NOT NULL REFERENCES jt_workbench.accounts (username),
    imported_at bigint NOT NULL,
    UNIQUE (exp_id, variant_key, day)
);
CREATE INDEX IF NOT EXISTS experiment_metrics_exp_idx
    ON jt_workbench.experiment_metric_snapshots (exp_id, day DESC);

CREATE TABLE IF NOT EXISTS jt_workbench.experiment_audit (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    timestamp bigint NOT NULL,
    actor text NOT NULL REFERENCES jt_workbench.accounts (username),
    action text NOT NULL CHECK (action IN (
        'propose', 'guard_blocked', 'approve', 'reject', 'cancel',
        'activate', 'pause', 'resume', 'end', 'kill', 'metrics_import'
    )),
    target_ref text NOT NULL CHECK (target_ref ~ '^[a-z0-9:_-]{1,64}$'),
    guard_rule_code text CHECK (guard_rule_code IS NULL OR guard_rule_code ~ '^[a-z0-9_:-]{1,64}$'),
    outcome text NOT NULL CHECK (outcome IN (
        'success', 'denied', 'blocked', 'not_found', 'conflict', 'invalid', 'unavailable'
    )),
    reason text CHECK (reason IS NULL OR char_length(reason) <= 280)
);
CREATE INDEX IF NOT EXISTS experiment_audit_ref_idx
    ON jt_workbench.experiment_audit (target_ref, id DESC);

-- 4. Knowledge Base v2 Conflict / Expiry / Missing-Coords Triage Ticket tables.
CREATE TABLE IF NOT EXISTS jt_workbench.kb_triage_tickets (
    ticket_id text PRIMARY KEY CHECK (ticket_id ~ '^[0-9a-f]{32}$'),
    asset_kind text NOT NULL CHECK (asset_kind IN ('domain_entry', 'booking', 'place')),
    asset_id text NOT NULL CHECK (asset_id ~ '^[A-Za-z0-9][A-Za-z0-9._-]{0,191}$'),
    city_slug text NOT NULL DEFAULT '' CHECK (city_slug = '' OR city_slug ~ '^[a-z0-9][a-z0-9._-]{0,63}$'),
    triage_kind text NOT NULL CHECK (triage_kind IN ('conflict', 'expiring', 'missing_coords', 'recheck')),
    severity text NOT NULL CHECK (severity IN (
        'p0_expired', 'p0_72h', 'p1_14d', 'p1_conflict', 'p2_recheck', 'p2_coords'
    )),
    summary text NOT NULL CHECK (char_length(summary) BETWEEN 1 AND 280),
    state text NOT NULL DEFAULT 'open' CHECK (state IN ('open', 'in_progress', 'resolved', 'dismissed')),
    assignee text REFERENCES jt_workbench.accounts (username),
    created_by text NOT NULL REFERENCES jt_workbench.accounts (username),
    created_at bigint NOT NULL,
    updated_by text REFERENCES jt_workbench.accounts (username),
    updated_at bigint,
    resolution_note text CHECK (resolution_note IS NULL OR char_length(resolution_note) BETWEEN 1 AND 280),
    CHECK (
        state NOT IN ('resolved', 'dismissed')
        OR (updated_by IS NOT NULL AND updated_at IS NOT NULL AND resolution_note IS NOT NULL)
    )
);
CREATE INDEX IF NOT EXISTS kb_triage_tickets_state_idx
    ON jt_workbench.kb_triage_tickets (state, created_at DESC);
CREATE INDEX IF NOT EXISTS kb_triage_tickets_asset_idx
    ON jt_workbench.kb_triage_tickets (asset_kind, asset_id);

CREATE TABLE IF NOT EXISTS jt_workbench.kb_triage_audit (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    timestamp bigint NOT NULL,
    actor text NOT NULL REFERENCES jt_workbench.accounts (username),
    action text NOT NULL CHECK (action IN ('create', 'claim', 'resolve', 'dismiss', 'reopen')),
    ticket_ref text NOT NULL CHECK (ticket_ref ~ '^[a-z0-9:_-]{1,64}$'),
    outcome text NOT NULL CHECK (outcome IN ('success', 'denied', 'not_found', 'conflict', 'invalid')),
    note text CHECK (note IS NULL OR char_length(note) <= 280)
);
CREATE INDEX IF NOT EXISTS kb_triage_audit_ref_idx
    ON jt_workbench.kb_triage_audit (ticket_ref, id DESC);

-- Version marker, readable by runtime role.
CREATE TABLE IF NOT EXISTS jt_workbench.workbench_v3_ops_version (version integer PRIMARY KEY CHECK (version = 11));
INSERT INTO jt_workbench.workbench_v3_ops_version VALUES (11) ON CONFLICT DO NOTHING;

-- Least-privilege runtime grants (no DELETE, no TRUNCATE anywhere).
GRANT SELECT ON jt_workbench.workbench_v3_ops_version TO jt_workbench_runtime;

-- Strictly append-only tables: SELECT + INSERT only.
GRANT SELECT, INSERT ON jt_workbench.margin_cost_schedules TO jt_workbench_runtime;
GRANT SELECT, INSERT ON jt_workbench.margin_audit TO jt_workbench_runtime;
GRANT SELECT, INSERT ON jt_workbench.experiment_audit TO jt_workbench_runtime;
GRANT SELECT, INSERT ON jt_workbench.kb_triage_audit TO jt_workbench_runtime;

-- Mutable workflow/snapshot tables: column-scoped UPDATE only (keys & immutable proposal columns locked).
GRANT SELECT, INSERT ON jt_workbench.margin_reconciliation_snapshots TO jt_workbench_runtime;
GRANT UPDATE (
    orders_count, gross_amount_minor, refund_amount_minor, indirect_tax_minor,
    channel_fee_minor, fulfillment_cogs_minor, fx_bank_fee_minor, promo_subsidy_minor,
    non_withdrawable_credit_minor, bank_net_received_minor, reconciled_batches_count,
    cost_basis, reconciliation_state, overdue_receivable_days, medical_commission_minor,
    sub_category, imported_by, imported_at
) ON jt_workbench.margin_reconciliation_snapshots TO jt_workbench_runtime;

GRANT SELECT, INSERT ON jt_workbench.experiments TO jt_workbench_runtime;
GRANT UPDATE (
    state, reviewer, reviewed_at, review_note,
    activated_by, activated_at, killed_by, killed_at, kill_reason
) ON jt_workbench.experiments TO jt_workbench_runtime;

GRANT SELECT, INSERT ON jt_workbench.experiment_metric_snapshots TO jt_workbench_runtime;
GRANT UPDATE (
    exposures, primary_conversions, guardrail_official_share_bps, guardrail_refund_bps,
    source_label, imported_by, imported_at
) ON jt_workbench.experiment_metric_snapshots TO jt_workbench_runtime;

GRANT SELECT, INSERT ON jt_workbench.kb_triage_tickets TO jt_workbench_runtime;
GRANT UPDATE (
    state, assignee, updated_by, updated_at, resolution_note
) ON jt_workbench.kb_triage_tickets TO jt_workbench_runtime;
