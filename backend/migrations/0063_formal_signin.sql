-- local runtime only: formal sign-in (Apple, Google, email) identity binding and account pool (#1883, ADR-0011).
-- Decision: the cross-scope exception of ADR-0011 section 2 takes the recommended form, a worker-only signing
-- role; 总控「G2C - 61」2026-12-03 approved it under JT's pre-authorization (outside ADR-0007 section 2).
--
-- Login identity: the LOGIN role cj_signin_worker is used only by the Demo signing worker, behind the private
-- Unix socket, for formal sign-in (CJ_FORMAL_SIGNIN_METHODS, empty by default). The API process never holds
-- its connection string. Hong Kong creates it NOLOGIN (deploy/hk/schema.py, demo_schema.py) until JT
-- provisions a credential. It is NOBYPASSRLS/NOINHERIT, holds no DELETE/TRUNCATE, no SECURITY DEFINER is used,
-- and it has no privilege on any business table. cj_m1_runtime has no privilege on the four tables below.
--
-- What it may do (sign-in happens before a scope is known, so its policies are not scope-bound):
--  * cj_signin_pool: SELECT; claim one unbound account (state unbound -> bound, nothing else).
--  * cj_signin_identity: SELECT; INSERT a binding to a bound account; advance last_signin_at.
--  * cj_signin_challenge: SELECT; INSERT a nonce / email code / link code; count an attempt; consume once.
--  * cj_signin_revocation: SELECT; INSERT an encrypted Apple token for revocation; count an attempt;
--    destroy the ciphertext once (done).
-- Nothing stores a raw provider subject, a raw email address, a nonce or a code: identities and emails are
-- HMACs under a worker-only key, secrets are HMACs/digests. A verified email E is held by an account exactly
-- when that account has the identity (email, HMAC(E)); the primary key makes that single-owner.
--
-- Cleanup (cj_local_cleanup): account erasure deletes the account's identities and link codes and retires
-- its pool row (never reused); retention deletes challenges 24 hours after expiry and revocation rows once
-- done or expired. The signing role deletes nothing.
--
-- Pool accounts are Demo accounts without an invitation digest: cj_demo_invitation_shape now also accepts
-- demo_invite_digest NULL with an expiry and session floor (operator-written only), so the existing daily
-- question limit, expiry and revocation apply unchanged, and the invitation exchange/renewal (which require
-- a digest) never admit them.
CREATE ROLE cj_signin_worker LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS;
GRANT USAGE ON SCHEMA public TO cj_signin_worker;

ALTER TABLE public.cj_message_scope
 DROP CONSTRAINT cj_demo_invitation_shape,
 ADD CONSTRAINT cj_demo_invitation_shape CHECK (
    (demo_invite_digest IS NULL AND demo_invite_expires_at IS NULL AND demo_session_floor IS NULL
     AND demo_revoked_at IS NULL)
    OR (
      scope ~ '^local:https://local[.]g2c[.]invalid:m4-synthetic-demo-[a-z0-9]{12}$'
      AND (demo_invite_digest IS NULL OR demo_invite_digest ~ '^[a-f0-9]{64}$')
      AND demo_invite_expires_at IS NOT NULL AND demo_invite_expires_at <= '2027-02-01T00:00:00+08:00'::timestamptz
      AND demo_session_floor IS NOT NULL AND demo_session_floor>=0
    )
 );

-- 0049 let the runtime insert a row whose digest is NULL; with pool accounts that shape is meaningful, so the
-- runtime may now insert only rows with all four Demo columns NULL. Updates are refused as before.
CREATE OR REPLACE FUNCTION public.cj_demo_guard_invitation() RETURNS trigger
 LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,pg_temp AS $$
BEGIN
    IF current_user='cj_m1_runtime' THEN
        IF TG_OP='INSERT' THEN
            IF ROW(NEW.demo_invite_digest,NEW.demo_invite_expires_at,NEW.demo_session_floor,NEW.demo_revoked_at)
                IS DISTINCT FROM ROW(NULL::text,NULL::timestamptz,NULL::bigint,NULL::timestamptz) THEN
                RAISE EXCEPTION USING ERRCODE='42501', MESSAGE='operator invitation required';
            END IF;
        ELSIF ROW(NEW.demo_invite_digest,NEW.demo_invite_expires_at,NEW.demo_session_floor,NEW.demo_revoked_at)
            IS DISTINCT FROM ROW(OLD.demo_invite_digest,OLD.demo_invite_expires_at,OLD.demo_session_floor,OLD.demo_revoked_at) THEN
            RAISE EXCEPTION USING ERRCODE='42501', MESSAGE='operator invitation required';
        END IF;
    END IF;
    RETURN NEW;
END;
$$;
REVOKE EXECUTE ON FUNCTION public.cj_demo_guard_invitation() FROM PUBLIC;

-- Account pool: rows are written by the operator (bootstrap-pool) only.
CREATE TABLE public.cj_signin_pool (
 scope text PRIMARY KEY CHECK (scope ~ '^local:https://local[.]g2c[.]invalid:m4-synthetic-demo-[a-z0-9]{12}$'),
 state text NOT NULL DEFAULT 'unbound' CHECK (state IN ('unbound','bound','retired')),
 created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 bound_at timestamptz,
 retired_at timestamptz,
 CHECK ((state='unbound' AND bound_at IS NULL AND retired_at IS NULL)
     OR (state='bound' AND bound_at IS NOT NULL AND retired_at IS NULL)
     OR (state='retired' AND retired_at IS NOT NULL))
);
CREATE INDEX cj_signin_pool_unbound ON public.cj_signin_pool(created_at) WHERE state='unbound';

CREATE FUNCTION public.cj_signin_pool_transition() RETURNS trigger
 LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,pg_temp AS $$
BEGIN
    IF TG_OP='INSERT' THEN
        IF NEW.state<>'unbound' OR NEW.bound_at IS NOT NULL OR NEW.retired_at IS NOT NULL THEN
            RAISE EXCEPTION USING ERRCODE='42501', MESSAGE='pool accounts start unbound';
        END IF;
        NEW.created_at := clock_timestamp();
        RETURN NEW;
    END IF;
    IF NEW.scope IS DISTINCT FROM OLD.scope OR NEW.created_at IS DISTINCT FROM OLD.created_at
       OR NOT ((OLD.state='unbound' AND NEW.state='bound') OR (OLD.state IN ('unbound','bound') AND NEW.state='retired'))
       OR (NEW.state='retired' AND NEW.bound_at IS DISTINCT FROM OLD.bound_at) THEN
        RAISE EXCEPTION USING ERRCODE='42501', MESSAGE='pool account transition refused';
    END IF;
    IF NEW.state='bound' THEN NEW.bound_at := clock_timestamp(); END IF;
    IF NEW.state='retired' THEN NEW.retired_at := clock_timestamp(); END IF;
    RETURN NEW;
END;
$$;
REVOKE ALL ON FUNCTION public.cj_signin_pool_transition() FROM PUBLIC;
CREATE TRIGGER cj_signin_pool_transition BEFORE INSERT OR UPDATE ON public.cj_signin_pool
 FOR EACH ROW EXECUTE FUNCTION public.cj_signin_pool_transition();

-- Identity bindings: (provider, HMAC(key, provider || sub)) or (email, HMAC(key, normalized email)).
CREATE TABLE public.cj_signin_identity (
 provider text NOT NULL CHECK (provider IN ('apple','google','email')),
 identity_digest text NOT NULL CHECK (identity_digest ~ '^[a-f0-9]{64}$'),
 scope text NOT NULL REFERENCES public.cj_signin_pool(scope),
 created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 last_signin_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 PRIMARY KEY (provider, identity_digest),
 UNIQUE (scope, provider)
);

CREATE FUNCTION public.cj_signin_identity_guard() RETURNS trigger
 LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,pg_temp AS $$
BEGIN
    IF TG_OP='INSERT' THEN
        IF NOT EXISTS (SELECT 1 FROM public.cj_signin_pool WHERE scope=NEW.scope AND state='bound') THEN
            RAISE EXCEPTION USING ERRCODE='42501', MESSAGE='identity requires a bound pool account';
        END IF;
        NEW.created_at := clock_timestamp();
        NEW.last_signin_at := NEW.created_at;
        RETURN NEW;
    END IF;
    IF (NEW.provider,NEW.identity_digest,NEW.scope,NEW.created_at)
        IS DISTINCT FROM (OLD.provider,OLD.identity_digest,OLD.scope,OLD.created_at) THEN
        RAISE EXCEPTION USING ERRCODE='42501', MESSAGE='identity binding is immutable';
    END IF;
    -- The supplied value is ignored: the sign-in time is the database clock and never moves back.
    NEW.last_signin_at := greatest(OLD.last_signin_at, clock_timestamp());
    RETURN NEW;
END;
$$;
REVOKE ALL ON FUNCTION public.cj_signin_identity_guard() FROM PUBLIC;
CREATE TRIGGER cj_signin_identity_guard BEFORE INSERT OR UPDATE ON public.cj_signin_identity
 FOR EACH ROW EXECUTE FUNCTION public.cj_signin_identity_guard();

-- One-time secrets: sign-in nonce (10 min, single use), email code and link code (6 digits, 10 min, 5 tries).
CREATE TABLE public.cj_signin_challenge (
 challenge_id text PRIMARY KEY CHECK (challenge_id ~ '^[A-Za-z0-9_-]{22,64}$'),
 kind text NOT NULL CHECK (kind IN ('nonce','email_code','link_code')),
 secret_digest text NOT NULL CHECK (secret_digest ~ '^[a-f0-9]{64}$'),
 email_digest text CHECK (email_digest ~ '^[a-f0-9]{64}$'),
 link_provider text CHECK (link_provider IN ('apple','google')),
 link_identity_digest text CHECK (link_identity_digest ~ '^[a-f0-9]{64}$'),
 link_scope text REFERENCES public.cj_signin_pool(scope),
 attempts smallint NOT NULL DEFAULT 0 CHECK (attempts BETWEEN 0 AND 5),
 created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 expires_at timestamptz NOT NULL,
 consumed_at timestamptz,
 CHECK (expires_at > created_at AND expires_at <= created_at + interval '10 minutes'),
 CHECK ((kind='nonce') = (email_digest IS NULL)),
 CHECK ((kind='link_code') = (link_provider IS NOT NULL)),
 CHECK ((link_provider IS NULL) = (link_identity_digest IS NULL) AND (link_provider IS NULL) = (link_scope IS NULL))
);
CREATE INDEX cj_signin_challenge_email ON public.cj_signin_challenge(email_digest,created_at) WHERE email_digest IS NOT NULL;
CREATE INDEX cj_signin_challenge_expiry ON public.cj_signin_challenge(expires_at);
CREATE INDEX cj_signin_challenge_link ON public.cj_signin_challenge(link_scope) WHERE link_scope IS NOT NULL;

CREATE FUNCTION public.cj_signin_challenge_guard() RETURNS trigger
 LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,pg_temp AS $$
BEGIN
    IF TG_OP='INSERT' THEN
        NEW.created_at := clock_timestamp();
        IF NEW.attempts<>0 OR NEW.consumed_at IS NOT NULL THEN
            RAISE EXCEPTION USING ERRCODE='42501', MESSAGE='new challenge required';
        END IF;
        IF NEW.link_scope IS NOT NULL
           AND NOT EXISTS (SELECT 1 FROM public.cj_signin_pool WHERE scope=NEW.link_scope AND state='bound') THEN
            RAISE EXCEPTION USING ERRCODE='42501', MESSAGE='link code requires a bound pool account';
        END IF;
        RETURN NEW;
    END IF;
    IF (NEW.challenge_id,NEW.kind,NEW.secret_digest,NEW.email_digest,NEW.link_provider,NEW.link_identity_digest,
        NEW.link_scope,NEW.created_at,NEW.expires_at)
        IS DISTINCT FROM (OLD.challenge_id,OLD.kind,OLD.secret_digest,OLD.email_digest,OLD.link_provider,
        OLD.link_identity_digest,OLD.link_scope,OLD.created_at,OLD.expires_at)
       OR OLD.consumed_at IS NOT NULL
       OR NEW.attempts NOT IN (OLD.attempts, OLD.attempts+1)
       OR (NEW.attempts=OLD.attempts AND NEW.consumed_at IS NULL)
       OR (NEW.consumed_at IS NOT NULL AND OLD.expires_at <= clock_timestamp())
       OR (NEW.consumed_at IS NOT NULL AND OLD.attempts >= 5) THEN
        RAISE EXCEPTION USING ERRCODE='42501', MESSAGE='challenge may only count an attempt or be consumed once';
    END IF;
    IF NEW.consumed_at IS NOT NULL THEN NEW.consumed_at := clock_timestamp(); END IF;
    RETURN NEW;
END;
$$;
REVOKE ALL ON FUNCTION public.cj_signin_challenge_guard() FROM PUBLIC;
CREATE TRIGGER cj_signin_challenge_guard BEFORE INSERT OR UPDATE ON public.cj_signin_challenge
 FOR EACH ROW EXECUTE FUNCTION public.cj_signin_challenge_guard();

-- Apple token revocation at account deletion: the token exchanged from a fresh authorization, encrypted under
-- a worker-only key, kept at most 7 days for retries; not linked to any account. Destroyed when done.
CREATE TABLE public.cj_signin_revocation (
 revocation_id text PRIMARY KEY CHECK (revocation_id ~ '^[A-Za-z0-9_-]{22,64}$'),
 token_ciphertext bytea CHECK (octet_length(token_ciphertext) BETWEEN 16 AND 8192),
 attempts smallint NOT NULL DEFAULT 0 CHECK (attempts BETWEEN 0 AND 100),
 created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 expires_at timestamptz NOT NULL,
 done_at timestamptz,
 CHECK (expires_at > created_at AND expires_at <= created_at + interval '7 days'),
 CHECK ((done_at IS NULL) = (token_ciphertext IS NOT NULL))
);

CREATE FUNCTION public.cj_signin_revocation_guard() RETURNS trigger
 LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,pg_temp AS $$
BEGIN
    IF TG_OP='INSERT' THEN
        NEW.created_at := clock_timestamp();
        IF NEW.attempts<>0 OR NEW.done_at IS NOT NULL OR NEW.token_ciphertext IS NULL THEN
            RAISE EXCEPTION USING ERRCODE='42501', MESSAGE='new revocation required';
        END IF;
        RETURN NEW;
    END IF;
    IF (NEW.revocation_id,NEW.created_at,NEW.expires_at) IS DISTINCT FROM (OLD.revocation_id,OLD.created_at,OLD.expires_at)
       OR OLD.done_at IS NOT NULL
       OR NEW.attempts NOT IN (OLD.attempts, OLD.attempts+1)
       OR (NEW.done_at IS NULL AND (NEW.token_ciphertext IS DISTINCT FROM OLD.token_ciphertext OR NEW.attempts=OLD.attempts))
       OR (NEW.done_at IS NOT NULL AND NEW.token_ciphertext IS NOT NULL) THEN
        RAISE EXCEPTION USING ERRCODE='42501', MESSAGE='revocation may only count an attempt or be destroyed once';
    END IF;
    IF NEW.done_at IS NOT NULL THEN NEW.done_at := clock_timestamp(); END IF;
    RETURN NEW;
END;
$$;
REVOKE ALL ON FUNCTION public.cj_signin_revocation_guard() FROM PUBLIC;
CREATE TRIGGER cj_signin_revocation_guard BEFORE INSERT OR UPDATE ON public.cj_signin_revocation
 FOR EACH ROW EXECUTE FUNCTION public.cj_signin_revocation_guard();

CREATE FUNCTION public.cj_signin_reject_truncate() RETURNS trigger
 LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,pg_temp AS $$
BEGIN
    RAISE EXCEPTION USING ERRCODE='42501', MESSAGE='formal sign-in tables are never truncated';
END;
$$;
REVOKE ALL ON FUNCTION public.cj_signin_reject_truncate() FROM PUBLIC;
CREATE TRIGGER cj_signin_pool_no_truncate BEFORE TRUNCATE ON public.cj_signin_pool
 FOR EACH STATEMENT EXECUTE FUNCTION public.cj_signin_reject_truncate();
CREATE TRIGGER cj_signin_identity_no_truncate BEFORE TRUNCATE ON public.cj_signin_identity
 FOR EACH STATEMENT EXECUTE FUNCTION public.cj_signin_reject_truncate();
CREATE TRIGGER cj_signin_challenge_no_truncate BEFORE TRUNCATE ON public.cj_signin_challenge
 FOR EACH STATEMENT EXECUTE FUNCTION public.cj_signin_reject_truncate();
CREATE TRIGGER cj_signin_revocation_no_truncate BEFORE TRUNCATE ON public.cj_signin_revocation
 FOR EACH STATEMENT EXECUTE FUNCTION public.cj_signin_reject_truncate();

ALTER TABLE public.cj_signin_pool ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.cj_signin_pool FORCE ROW LEVEL SECURITY;
ALTER TABLE public.cj_signin_identity ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.cj_signin_identity FORCE ROW LEVEL SECURITY;
ALTER TABLE public.cj_signin_challenge ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.cj_signin_challenge FORCE ROW LEVEL SECURITY;
ALTER TABLE public.cj_signin_revocation ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.cj_signin_revocation FORCE ROW LEVEL SECURITY;
REVOKE ALL ON public.cj_signin_pool, public.cj_signin_identity, public.cj_signin_challenge,
 public.cj_signin_revocation FROM PUBLIC;

-- Signing worker.
CREATE POLICY signin_worker_read ON public.cj_signin_pool FOR SELECT TO cj_signin_worker USING (true);
CREATE POLICY signin_worker_claim ON public.cj_signin_pool FOR UPDATE TO cj_signin_worker
 USING (state='unbound') WITH CHECK (state='bound');
GRANT SELECT, UPDATE(state) ON public.cj_signin_pool TO cj_signin_worker;
CREATE POLICY signin_worker_read ON public.cj_signin_identity FOR SELECT TO cj_signin_worker USING (true);
CREATE POLICY signin_worker_bind ON public.cj_signin_identity FOR INSERT TO cj_signin_worker WITH CHECK (true);
CREATE POLICY signin_worker_touch ON public.cj_signin_identity FOR UPDATE TO cj_signin_worker USING (true) WITH CHECK (true);
GRANT SELECT, INSERT(provider,identity_digest,scope), UPDATE(last_signin_at) ON public.cj_signin_identity TO cj_signin_worker;
CREATE POLICY signin_worker_read ON public.cj_signin_challenge FOR SELECT TO cj_signin_worker USING (true);
CREATE POLICY signin_worker_issue ON public.cj_signin_challenge FOR INSERT TO cj_signin_worker WITH CHECK (true);
CREATE POLICY signin_worker_use ON public.cj_signin_challenge FOR UPDATE TO cj_signin_worker
 USING (consumed_at IS NULL) WITH CHECK (true);
GRANT SELECT,
 INSERT(challenge_id,kind,secret_digest,email_digest,link_provider,link_identity_digest,link_scope,expires_at),
 UPDATE(attempts,consumed_at) ON public.cj_signin_challenge TO cj_signin_worker;
CREATE POLICY signin_worker_read ON public.cj_signin_revocation FOR SELECT TO cj_signin_worker USING (true);
CREATE POLICY signin_worker_stage ON public.cj_signin_revocation FOR INSERT TO cj_signin_worker WITH CHECK (true);
CREATE POLICY signin_worker_retry ON public.cj_signin_revocation FOR UPDATE TO cj_signin_worker
 USING (done_at IS NULL) WITH CHECK (true);
GRANT SELECT, INSERT(revocation_id,token_ciphertext,expires_at), UPDATE(attempts,token_ciphertext,done_at)
 ON public.cj_signin_revocation TO cj_signin_worker;

-- Account erasure (same original account operation as every other hook).
CREATE POLICY signin_cleanup_read ON public.cj_signin_pool FOR SELECT TO cj_local_cleanup
 USING (scope=nullif(current_setting('cj.cleanup_scope',true),'') AND current_setting('cj.cleanup_purpose',true)='account');
CREATE POLICY signin_cleanup_retire ON public.cj_signin_pool FOR UPDATE TO cj_local_cleanup
 USING (scope=nullif(current_setting('cj.cleanup_scope',true),'') AND current_setting('cj.cleanup_purpose',true)='account'
  AND EXISTS (SELECT 1 FROM public.cj_cleanup_operation o WHERE o.subject_digest=nullif(current_setting('cj.cleanup_subject',true),'')
   AND o.operation_id=nullif(current_setting('cj.cleanup_operation',true),'') AND o.purpose='account' AND NOT o.blocked))
 WITH CHECK (state='retired');
GRANT SELECT, UPDATE(state) ON public.cj_signin_pool TO cj_local_cleanup;
CREATE POLICY signin_cleanup_read ON public.cj_signin_identity FOR SELECT TO cj_local_cleanup
 USING (scope=nullif(current_setting('cj.cleanup_scope',true),'') AND current_setting('cj.cleanup_purpose',true)='account');
CREATE POLICY signin_cleanup_erase ON public.cj_signin_identity FOR DELETE TO cj_local_cleanup
 USING (scope=nullif(current_setting('cj.cleanup_scope',true),'') AND current_setting('cj.cleanup_purpose',true)='account'
  AND EXISTS (SELECT 1 FROM public.cj_cleanup_operation o WHERE o.subject_digest=nullif(current_setting('cj.cleanup_subject',true),'')
   AND o.operation_id=nullif(current_setting('cj.cleanup_operation',true),'') AND o.purpose='account' AND NOT o.blocked));
GRANT SELECT, DELETE ON public.cj_signin_identity TO cj_local_cleanup;
CREATE POLICY signin_cleanup_read ON public.cj_signin_challenge FOR SELECT TO cj_local_cleanup
 USING ((link_scope=nullif(current_setting('cj.cleanup_scope',true),'') AND current_setting('cj.cleanup_purpose',true)='account')
  OR current_setting('cj.cleanup_purpose',true)='signin_challenge_retention');
CREATE POLICY signin_cleanup_erase ON public.cj_signin_challenge FOR DELETE TO cj_local_cleanup
 USING (link_scope=nullif(current_setting('cj.cleanup_scope',true),'') AND current_setting('cj.cleanup_purpose',true)='account'
  AND EXISTS (SELECT 1 FROM public.cj_cleanup_operation o WHERE o.subject_digest=nullif(current_setting('cj.cleanup_subject',true),'')
   AND o.operation_id=nullif(current_setting('cj.cleanup_operation',true),'') AND o.purpose='account' AND NOT o.blocked));
-- Retention: 24 hours after expiry (ADR-0011 section 3); no scheduler is added here.
CREATE POLICY signin_challenge_retention ON public.cj_signin_challenge FOR DELETE TO cj_local_cleanup
 USING (current_setting('cj.cleanup_purpose',true)='signin_challenge_retention'
  AND expires_at < clock_timestamp() - interval '24 hours');
GRANT SELECT, DELETE ON public.cj_signin_challenge TO cj_local_cleanup;
CREATE POLICY signin_revocation_retention_read ON public.cj_signin_revocation FOR SELECT TO cj_local_cleanup
 USING (current_setting('cj.cleanup_purpose',true)='signin_revocation_retention');
CREATE POLICY signin_revocation_retention ON public.cj_signin_revocation FOR DELETE TO cj_local_cleanup
 USING (current_setting('cj.cleanup_purpose',true)='signin_revocation_retention'
  AND (done_at IS NOT NULL OR expires_at < clock_timestamp()));
GRANT SELECT, DELETE ON public.cj_signin_revocation TO cj_local_cleanup;
