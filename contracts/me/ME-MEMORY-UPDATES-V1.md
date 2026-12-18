# ME-MEMORY-UPDATES.1

Additive private GET `/v4/me/memory-updates` on the typed Memory host, registered only with
`CJ_ME_MEMORY_UPDATES=on` (default off). Existing signed bearer only. No query fields, no owner selector.
The same admission, scope and retirement checks apply. Reads never provision a scope.
Successful responses use [the closed schema](me-memory-updates-schema.1.json) and Cache-Control no-store.

`memory_updated_at` is the database time of the last recorded change to this account's visible Memory set.
The visible set matches Me (legacy-readable active and disabled rows). A change includes entering or leaving
the set, a visible status change or a changed text. Withdrawal counts when the item stops being visible,
including the last item in a clear. Physical cleanup does not count twice. No item identity, count, reason,
profile time or content is returned. Null means no known change since tracking began, including old records.
This timestamp is neither a synchronization cursor nor evidence of what an answer used.

Existing response and request versions, item recorded_at and profile updated_at stay unchanged.
On 404 retain the existing display capabilities. Do not synthesize an update. Authentication failures,
unavailability and malformed responses do not establish an empty account. Reconcile uncertain writes by
their own receipts. This read cannot settle a write. Current reads from profile and Memory are independent.
