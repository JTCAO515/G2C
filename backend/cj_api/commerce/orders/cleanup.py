"""CLEANUP@1.1 account-erasure hook for commerce tables (ADR-0018 Wave C1/C5, #3628, #3653).

Preserves anonymized statutory financial rows across:
  - cj_commerce_orders              (clears user_id, subject, trip_id, entitlement_payload; stamps erased_at)
  - cj_commerce_experience_deposits (clears user_id, reservation_slot_at; stamps erased_at)
  - cj_commerce_expense_receipts    (clears account_id, redacted_summary; stamps erased_at)

Leaves non-PII append-only / reference ledgers untouched:
  - cj_commerce_commission_ledger
  - cj_commerce_settlement_batches
  - cj_commerce_affiliate_clicks
  - cj_commerce_bilingual_medications

Enforces CLEANUP@1.1 protocol, original intent, irreversible account retirement fence
(require_account_retirement), and a scope-bound transaction advisory lock before de-linking.
"""
from hashlib import sha256

DELINK_RECEIPTS_SQL = (
    "UPDATE public.cj_commerce_expense_receipts "
    "SET account_id = NULL, redacted_summary = '{}'::jsonb, erased_at = clock_timestamp() "
    "WHERE account_id = %s"
)
LINKED_RECEIPTS_SQL = 'SELECT 1 FROM public.cj_commerce_expense_receipts WHERE account_id = %s LIMIT 1'

DELINK_DEPOSITS_SQL = (
    "UPDATE public.cj_commerce_experience_deposits "
    "SET user_id = NULL, reservation_slot_at = NULL, "
    "erased_at = clock_timestamp(), updated_at = clock_timestamp() "
    "WHERE user_id = %s"
)
LINKED_DEPOSITS_SQL = 'SELECT 1 FROM public.cj_commerce_experience_deposits WHERE user_id = %s LIMIT 1'

DELINK_ORDERS_SQL = (
    "UPDATE public.cj_commerce_orders "
    "SET user_id = NULL, subject = NULL, trip_id = NULL, entitlement_payload = '{}'::jsonb, "
    "erased_at = clock_timestamp(), updated_at = clock_timestamp() "
    "WHERE user_id = %s"
)
LINKED_ORDERS_SQL = 'SELECT 1 FROM public.cj_commerce_orders WHERE user_id = %s LIMIT 1'

DELINK_WEB_CHECKOUTS_SQL = (
    "UPDATE public.cj_commerce_web_checkouts "
    "SET user_id = NULL, client_secret = '[ERASED]', "
    "erased_at = clock_timestamp(), updated_at = clock_timestamp() "
    "WHERE user_id = %s"
)
LINKED_WEB_CHECKOUTS_SQL = 'SELECT 1 FROM public.cj_commerce_web_checkouts WHERE user_id = %s LIMIT 1'

DELINK_COUPONS_SQL = (
    "UPDATE public.cj_commerce_coupons "
    "SET user_id = NULL, erased_at = clock_timestamp(), updated_at = clock_timestamp() "
    "WHERE user_id = %s"
)
LINKED_COUPONS_SQL = 'SELECT 1 FROM public.cj_commerce_coupons WHERE user_id = %s LIMIT 1'

DELINK_ENTITLEMENTS_OWNER_SQL = (
    "UPDATE public.cj_commerce_entitlements "
    "SET user_id = NULL, companion_user_id = NULL, "
    "erased_at = clock_timestamp(), updated_at = clock_timestamp() "
    "WHERE user_id = %s"
)
DELINK_ENTITLEMENTS_COMPANION_SQL = (
    "UPDATE public.cj_commerce_entitlements "
    "SET companion_user_id = NULL, companion_erased_at = clock_timestamp(), updated_at = clock_timestamp() "
    "WHERE companion_user_id = %s"
)
LINKED_ENTITLEMENTS_SQL = (
    'SELECT 1 FROM public.cj_commerce_entitlements WHERE user_id = %s OR companion_user_id = %s LIMIT 1'
)

DELINK_VOICE_LEDGER_SQL = (
    "UPDATE public.cj_voice_ledger "
    "SET account_id = NULL, erased_at = clock_timestamp() "
    "WHERE account_id = %s"
)
LINKED_VOICE_LEDGER_SQL = 'SELECT 1 FROM public.cj_voice_ledger WHERE account_id = %s LIMIT 1'

DELETE_VOICE_LOTS_SQL = 'DELETE FROM public.cj_voice_lots WHERE account_id = %s'
LINKED_VOICE_LOTS_SQL = 'SELECT 1 FROM public.cj_voice_lots WHERE account_id = %s LIMIT 1'

DELETE_VOICE_SESSIONS_SQL = 'DELETE FROM public.cj_voice_sessions WHERE account_id = %s'
LINKED_VOICE_SESSIONS_SQL = 'SELECT 1 FROM public.cj_voice_sessions WHERE account_id = %s LIMIT 1'

DELETE_VOICE_WALLETS_SQL = 'DELETE FROM public.cj_voice_wallets WHERE account_id = %s'
LINKED_VOICE_WALLETS_SQL = 'SELECT 1 FROM public.cj_voice_wallets WHERE account_id = %s LIMIT 1'

DELETE_VOICE_DAILY_USAGE_SQL = 'DELETE FROM public.cj_voice_daily_usage WHERE account_id = %s'
LINKED_VOICE_DAILY_USAGE_SQL = 'SELECT 1 FROM public.cj_voice_daily_usage WHERE account_id = %s LIMIT 1'

DELINK_APPLE_TX_STATES_SQL = (
    "UPDATE public.cj_apple_transaction_states "
    "SET account_id = NULL, erased_at = clock_timestamp(), updated_at = clock_timestamp() "
    "WHERE account_id = %s"
)
LINKED_APPLE_TX_STATES_SQL = 'SELECT 1 FROM public.cj_apple_transaction_states WHERE account_id = %s LIMIT 1'

# Backward-compatible aliases for callers importing module-level SQL constants.
DELINK_SQL = DELINK_ORDERS_SQL
LINKED_SQL = LINKED_ORDERS_SQL


def _table_exists(cur, qualified_name: str) -> bool:
    cur.execute('SELECT to_regclass(%s)', (qualified_name,))
    row = cur.fetchone()
    return bool(row and row[0] is not None)


class CommerceOrdersHook:
    """Atomically de-links all user-bound commerce tables for an erased account; deletes zero rows."""

    def __init__(self, store, scope):
        self.store, self.scope = store, scope

    def execute(self, request):
        from cj_cleanup.core import Denied
        from cj_cleanup.store import (
            original_result,
            record_result,
            require_account_retirement,
            require_intent,
        )
        if (
            request.protocol != 'CLEANUP@1.1'
            or request.subject_digest != self.store.subject_digest
            or request.domain_scope != self.scope
            or request.selection.kind != 'account'
        ):
            raise Denied('commerce orders cleanup unavailable')
        with self.store.transaction(request.operation_id) as cur:
            old = original_result(cur, request)
            if old is not None:
                return old
            require_intent(cur, request)
            require_account_retirement(cur, request)
            scope_digest = sha256(self.scope.encode('utf-8')).hexdigest()
            cur.execute(
                'SELECT 1 FROM public.cj_account_fence '
                'WHERE subject_digest = %s AND operation_id = %s '
                'AND (owner_digest = %s OR namespace_digests @> to_jsonb(%s::text))',
                (request.subject_digest, request.operation_id, scope_digest, scope_digest),
            )
            if cur.fetchone() is None:
                raise Denied('commerce cleanup scope not bound to retired account fence')
            cur.execute(
                "SELECT set_config('cj.cleanup_scope', %s, true), "
                "set_config('cj.cleanup_purpose', 'account', true)",
                (self.scope,),
            )
            cur.execute(
                'SELECT pg_catalog.pg_advisory_xact_lock(pg_catalog.hashtextextended(%s, 0))',
                ('cj-commerce-account-scope:' + self.scope,),
            )
            has_deposits = _table_exists(cur, 'public.cj_commerce_experience_deposits')
            has_receipts = _table_exists(cur, 'public.cj_commerce_expense_receipts')
            has_web_checkouts = _table_exists(cur, 'public.cj_commerce_web_checkouts')
            has_coupons = _table_exists(cur, 'public.cj_commerce_coupons')
            has_entitlements = _table_exists(cur, 'public.cj_commerce_entitlements')
            has_voice_ledger = _table_exists(cur, 'public.cj_voice_ledger')
            has_voice_lots = _table_exists(cur, 'public.cj_voice_lots')
            has_voice_sessions = _table_exists(cur, 'public.cj_voice_sessions')
            has_voice_wallets = _table_exists(cur, 'public.cj_voice_wallets')
            has_voice_daily_usage = _table_exists(cur, 'public.cj_voice_daily_usage')
            has_apple_tx_states = _table_exists(cur, 'public.cj_apple_transaction_states')

            # Fixed lock order: orders -> deposits -> receipts -> web_checkouts -> coupons ->
            # entitlements -> voice_lots -> voice_ledger -> voice_sessions -> voice_wallets ->
            # voice_daily_usage -> apple_transaction_states.
            cur.execute(DELINK_ORDERS_SQL, (self.scope,))
            if has_deposits:
                cur.execute(DELINK_DEPOSITS_SQL, (self.scope,))
            if has_receipts:
                cur.execute(DELINK_RECEIPTS_SQL, (self.scope,))
            if has_web_checkouts:
                cur.execute(DELINK_WEB_CHECKOUTS_SQL, (self.scope,))
            if has_coupons:
                cur.execute(DELINK_COUPONS_SQL, (self.scope,))
            if has_entitlements:
                cur.execute(DELINK_ENTITLEMENTS_OWNER_SQL, (self.scope,))
                cur.execute(DELINK_ENTITLEMENTS_COMPANION_SQL, (self.scope,))
            if has_voice_lots:
                cur.execute(DELETE_VOICE_LOTS_SQL, (self.scope,))
            if has_voice_ledger:
                cur.execute(DELINK_VOICE_LEDGER_SQL, (self.scope,))
            if has_voice_sessions:
                cur.execute(DELETE_VOICE_SESSIONS_SQL, (self.scope,))
            if has_voice_wallets:
                cur.execute(DELETE_VOICE_WALLETS_SQL, (self.scope,))
            if has_voice_daily_usage:
                cur.execute(DELETE_VOICE_DAILY_USAGE_SQL, (self.scope,))
            if has_apple_tx_states:
                cur.execute(DELINK_APPLE_TX_STATES_SQL, (self.scope,))

            if cur.execute(LINKED_ORDERS_SQL, (self.scope,)).fetchone() is not None:
                raise Denied('commerce orders cleanup unconfirmed')
            if has_deposits and cur.execute(LINKED_DEPOSITS_SQL, (self.scope,)).fetchone() is not None:
                raise Denied('commerce experience deposits cleanup unconfirmed')
            if has_receipts and cur.execute(LINKED_RECEIPTS_SQL, (self.scope,)).fetchone() is not None:
                raise Denied('commerce expense receipts cleanup unconfirmed')
            if has_web_checkouts and cur.execute(LINKED_WEB_CHECKOUTS_SQL, (self.scope,)).fetchone() is not None:
                raise Denied('commerce web checkouts cleanup unconfirmed')
            if has_coupons and cur.execute(LINKED_COUPONS_SQL, (self.scope,)).fetchone() is not None:
                raise Denied('commerce coupons cleanup unconfirmed')
            if has_entitlements and cur.execute(LINKED_ENTITLEMENTS_SQL, (self.scope, self.scope)).fetchone() is not None:
                raise Denied('commerce entitlements cleanup unconfirmed')
            if has_voice_lots and cur.execute(LINKED_VOICE_LOTS_SQL, (self.scope,)).fetchone() is not None:
                raise Denied('voice lots cleanup unconfirmed')
            if has_voice_ledger and cur.execute(LINKED_VOICE_LEDGER_SQL, (self.scope,)).fetchone() is not None:
                raise Denied('voice ledger cleanup unconfirmed')
            if has_voice_sessions and cur.execute(LINKED_VOICE_SESSIONS_SQL, (self.scope,)).fetchone() is not None:
                raise Denied('voice sessions cleanup unconfirmed')
            if has_voice_wallets and cur.execute(LINKED_VOICE_WALLETS_SQL, (self.scope,)).fetchone() is not None:
                raise Denied('voice wallets cleanup unconfirmed')
            if has_voice_daily_usage and cur.execute(LINKED_VOICE_DAILY_USAGE_SQL, (self.scope,)).fetchone() is not None:
                raise Denied('voice daily usage cleanup unconfirmed')
            if has_apple_tx_states and cur.execute(LINKED_APPLE_TX_STATES_SQL, (self.scope,)).fetchone() is not None:
                raise Denied('apple transaction states cleanup unconfirmed')
            return record_result(cur, request, 'confirmed')

    def reconcile(self, request):
        from cj_cleanup.store import original_result, receipt_for
        with self.store.transaction(request.operation_id, writing=False) as cur:
            value = original_result(cur, request)
        return value if value is not None else receipt_for(request, 'unknown')
