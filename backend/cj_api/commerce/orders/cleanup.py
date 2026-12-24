"""CLEANUP@1.1 account-erasure hook for cj_commerce_orders (ADR-0018 Wave C1, #3628).

Preserves anonymized statutory financial rows (order_id, client_request_id, legal_entity, mode,
mor_entity, supplier_id, amounts, currency, statuses, disclosure_snapshot, timestamps) and
leaves append-only cj_commerce_commission_ledger untouched. Clears user-linkable fields only:
user_id, subject, trip_id, and entitlement_payload.
"""

DELINK_SQL = (
    "UPDATE public.cj_commerce_orders "
    "SET user_id = NULL, subject = NULL, trip_id = NULL, entitlement_payload = '{}'::jsonb, "
    "erased_at = clock_timestamp(), updated_at = clock_timestamp() "
    "WHERE user_id = %s"
)
LINKED_SQL = 'SELECT 1 FROM public.cj_commerce_orders WHERE user_id = %s LIMIT 1'


class CommerceOrdersHook:
    """De-links cj_commerce_orders rows belonging to an erased account; deletes zero rows."""

    def __init__(self, store, scope):
        self.store, self.scope = store, scope

    def execute(self, request):
        from cj_cleanup.core import Denied
        from cj_cleanup.store import original_result, record_result, require_intent
        if (request.subject_digest != self.store.subject_digest
                or request.domain_scope != self.scope
                or request.selection.kind != 'account'):
            raise Denied('commerce orders cleanup unavailable')
        with self.store.transaction(request.operation_id) as cur:
            old = original_result(cur, request)
            if old is not None:
                return old
            require_intent(cur, request)
            cur.execute(
                "SELECT set_config('cj.cleanup_scope', %s, true), "
                "set_config('cj.cleanup_purpose', 'account', true)",
                (self.scope,),
            )
            cur.execute(DELINK_SQL, (self.scope,))
            if cur.execute(LINKED_SQL, (self.scope,)).fetchone() is not None:
                raise Denied('commerce orders cleanup unconfirmed')
            return record_result(cur, request, 'confirmed')

    def reconcile(self, request):
        from cj_cleanup.store import original_result, receipt_for
        with self.store.transaction(request.operation_id, writing=False) as cur:
            value = original_result(cur, request)
        return value if value is not None else receipt_for(request, 'unknown')
