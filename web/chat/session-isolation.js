// Account isolation, session-expiry draft vault, auth revocation classification,
// and server-receipt validation for Go2China Web Chat (#2969 / #3048 / #3049).
// Pure ES module (browser & Node.js compatible). ZERO unsafe DOM sinks.

export const ACTIVE_SESSION_KEY = 'g2c.web.active_session';

const ACCOUNT_STORAGE_PREFIXES = Object.freeze([
  'g2c-web-send:',
  'g2c-web-chat:',
  'g2c.web.journey.',
  'g2c.v4.pending_actions:',
  'g2c.web.cleanup:',
]);

const ACCOUNT_EXACT_KEYS = Object.freeze([
  'g2c.formal-link',
  ACTIVE_SESSION_KEY,
]);

const AUTH_REVOCATION_CODES = new Set([
  'session_required',
  'stale_session',
  'csrf_required',
  'origin_denied',
  'account_retired',
  'account_revoked',
  'session_revoked',
  'token_revoked',
  'session_expired',
  'ACCESS_DENIED',
  'ACCOUNT_SIGNIN_DENIED',
  'ACCOUNT_RETIRED',
  'ACCOUNT_REVOKED',
  'SESSION_REVOKED',
]);

const LIO_CONVERSATION_RE = /^lio-dialogue-[a-f0-9]{32}$/;

function listStorageKeys(storage) {
  if (!storage) return [];
  const keys = [];
  try {
    if (typeof storage.length === 'number' && typeof storage.key === 'function') {
      for (let i = 0; i < storage.length; i++) {
        const k = storage.key(i);
        if (typeof k === 'string') keys.push(k);
      }
      return keys;
    }
    if (typeof storage.keys === 'function') {
      return [...storage.keys()].filter((k) => typeof k === 'string');
    }
    return Object.keys(storage);
  } catch {
    return [];
  }
}

/**
 * Remove all account-scoped sessionStorage entries so logging out or switching
 * from Account A to Account B never leaks pending sends, chat selection,
 * Journey actions, v4 pending actions, OAuth link challenges, or deletion state.
 * Preserves non-account preferences (e.g. `g2c-lang` in localStorage).
 */
export function purgeAccountStorage(storage, { keepSessionId = null } = {}) {
  const removed = [];
  if (!storage || typeof storage.removeItem !== 'function') return removed;
  const keepSet =
    typeof keepSessionId === 'string' && keepSessionId
      ? new Set([
          'g2c-web-send:' + keepSessionId,
          'g2c-web-chat:' + keepSessionId,
          'g2c.web.journey.' + keepSessionId,
          'g2c.v4.pending_actions:' + keepSessionId,
          'g2c.web.cleanup:' + keepSessionId,
          ACTIVE_SESSION_KEY,
        ])
      : null;

  for (const key of listStorageKeys(storage)) {
    if (keepSet && keepSet.has(key)) continue;
    const isAccountKey =
      ACCOUNT_EXACT_KEYS.includes(key) ||
      ACCOUNT_STORAGE_PREFIXES.some((prefix) => key.startsWith(prefix));
    if (!isAccountKey) continue;
    try {
      storage.removeItem(key);
      removed.push(key);
    } catch {
      /* Storage access may be restricted in privacy-locked browsers. */
    }
  }
  return removed;
}

/**
 * Classify whether an API error means the current authenticated browser session
 * is no longer valid (401, 409 stale_session, or auth-revocation/CSRF 403).
 * Feature-level 403s (e.g. Journey closed or account not open for chat yet)
 * return false so the UI displays the exact feature status without losing context.
 */
export function isAuthRevocationError(err) {
  if (!err || typeof err !== 'object') return false;
  if (err.status === 401) return true;
  const code = err.data?.error?.code || err.data?.error || err.data?.code || '';
  if (err.status === 409 && code === 'stale_session') return true;
  if (err.status === 403 && typeof code === 'string' && AUTH_REVOCATION_CODES.has(code)) {
    return true;
  }
  return false;
}

/**
 * Validate a server message acceptance receipt (`LIO-message-receipt.4`).
 * Only a matching server receipt confirms write acceptance.
 */
export function validateMessageReceipt(receipt, expectedMessageId, expectedConversationId = null) {
  if (!receipt || typeof receipt !== 'object') return false;
  if (receipt.version !== 'LIO-message-receipt.4') return false;
  if (typeof receipt.message_id !== 'string' || receipt.message_id !== expectedMessageId) return false;
  if (typeof receipt.conversation_id !== 'string' || !LIO_CONVERSATION_RE.test(receipt.conversation_id)) {
    return false;
  }
  if (expectedConversationId && receipt.conversation_id !== expectedConversationId) return false;
  return true;
}

/**
 * In-memory unsent draft recovery vault across unexpected 401 session expiration.
 * - Preserves an unsent draft when Account A's session expires unexpectedly.
 * - Restores the draft ONLY when the newly authenticated session carries the SAME
 *   server-issued non-PII `X-Chat-Account-Tag` (Account A re-authenticated).
 * - Immediately destroys the draft on explicit logout, account deletion, or when
 *   a DIFFERENT account (Account B) signs in — zero cross-account draft leakage!
 */
export class DraftRecoveryVault {
  constructor() {
    this._entry = null;
  }

  get hasDraft() {
    return Boolean(this._entry && this._entry.text);
  }

  stash({ text, accountTag, sessionId = null }) {
    if (typeof text !== 'string' || !text.trim()) return false;
    if (typeof accountTag !== 'string' || !accountTag) {
      // Fail-closed: never stash a draft without a verifiable account tag.
      this._entry = null;
      return false;
    }
    this._entry = Object.freeze({
      text,
      accountTag,
      sessionId: typeof sessionId === 'string' ? sessionId : null,
    });
    return true;
  }

  consumeForSession({ accountTag }) {
    const held = this._entry;
    // Always clear immediately on any sign-in attempt (single-use & fail-closed on switch).
    this._entry = null;
    if (!held || typeof accountTag !== 'string' || !accountTag) return null;
    if (held.accountTag !== accountTag) return null;
    return held.text;
  }

  clear() {
    this._entry = null;
  }
}
