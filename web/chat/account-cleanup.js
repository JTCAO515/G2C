// Web Account Deletion Entry (#3049 / #2969) aligned with HK CLEANUP-API@1.
// Invariants:
// - Cancel NEVER submits confirmation or deletes any data.
// - Switching accounts invalidates all pending state and prevents acting on a prior account.
// - Unknown outcomes reconcile strictly via the same client action ID / server deletion ID.
// - Never displays acceptance or online completion as "everything completely deleted";
//   always surfaces remaining backup / other-device / external obligations honestly.
// Pure ES module (browser & Node.js compatible). ZERO innerHTML / eval / inline styles.

import { isAuthRevocationError } from './session-isolation.js';

export const DELETE_CONFIRMATION_LITERAL = 'DELETE_ACCOUNT';

export const CLEANUP_COPY = Object.freeze({
  en: Object.freeze({
    button: 'Delete account',
    title: 'Delete your Go2China account',
    close: 'Close',
    cancel: 'Cancel',
    intro:
      'Deleting your Go2China account permanently ends access and starts erasing your conversations, trips, saved memory, and sign-in bindings across web and the app.',
    appleNote:
      'If you sign in with Apple, web deletion starts erasing your Go2China data. To revoke Apple sign-in authorization as well, manage it in the Go2China iOS app or Apple ID settings.',
    prepareBtn: 'Continue to delete account',
    preparing: 'Preparing deletion request…',
    confirmPrompt:
      'Nothing has been deleted yet. Review this step carefully: once confirmed, your access stops immediately and deletion cannot be undone.',
    confirmCheckbox: 'I understand my Go2China account access will end immediately and this cannot be undone.',
    confirmInputLabel: 'Type DELETE_ACCOUNT to confirm',
    confirmBtn: 'Confirm permanent deletion',
    returnToConfirmBtn: 'Return to final confirmation',
    confirming: 'Submitting deletion confirmation…',
    checkStatusBtn: 'Check deletion status',
    checkingStatus: 'Checking deletion status…',
    prepareUnknown:
      'We could not verify whether the deletion step was prepared. Check the existing status before starting again.',
    confirmUnknown:
      'We could not verify whether your confirmation was recorded. Check the existing deletion status and do not submit again.',
    unavailable:
      'Account deletion is temporarily unavailable here. Try again later or email hello@go2china.space for assistance.',
    accountMismatch:
      'Your account session changed. Close this window and start again from the active account.',
    conflict:
      'The account cleanup scope changed before confirmation. Close and start a fresh deletion step.',
    lookupHeading: 'Already started deletion in the Go2China app?',
    lookupLabel: 'Deletion reference',
    lookupPlaceholder: 'Enter the deletion reference',
    lookupBtn: 'Check status',
    lookupInvalid: 'Enter a valid deletion reference.',
    statusHeading: 'Account deletion status',
    refLabel: 'Reference',
    stateAwaiting: 'Prepared and awaiting final confirmation. Nothing has been deleted yet.',
    stateAwaitingRevocation:
      'Deletion is waiting for account access revocation to finish before online cleanup proceeds.',
    stateBlocked: 'Deletion could not start yet because a required cleanup check is paused. Your access has not changed.',
    stateInProgress:
      'Deletion request accepted and in progress. Your account access has been revoked; online cleanup is still running and is not finished yet.',
    stateOnlineComplete:
      'Online account data cleanup is complete for frozen online stores. This does not mean every backup or offline device copy is erased yet.',
    stateUnknown: 'Deletion outcome is not yet confirmed. Check status again later.',
    stateFailed: 'A cleanup step reported an issue. Check status again or email hello@go2china.space.',
    accessRevoked: 'Account access: revoked (signed out)',
    accessAwaitingRevocation: 'Account access: revocation pending',
    accessUnchanged: 'Account access: unchanged',
    backToOverview: 'Back',
    progressReloadHint: 'Reload the latest deletion status from Go2China, or go back.',
    stepsHeading: 'Cleanup steps',
    obligationsHeading: 'Remaining obligations',
    obBackups: 'Rolling 30-day backups: expire on their scheduled retention window (not erased immediately).',
    obDevices: 'Other signed-in devices: clear their local caches when they next reconnect.',
    obExternal: 'External processing records: handled under applicable retention limits.',
    scopeNote: 'Completed scope covers frozen online stores only.',
    stepConfirmed: 'Confirmed',
    stepInProgress: 'In progress',
    stepPending: 'Pending',
    stepUnknown: 'Not confirmed',
    stepFailed: 'Issue reported',
    stepBlocked: 'Paused',
    supportFooter: 'Need help? Email hello@go2china.space.',
  }),
  zh: Object.freeze({
    button: '注销账号',
    title: '注销 Go2China 账号',
    close: '关闭',
    cancel: '取消',
    intro:
      '注销 Go2China 账号后将立即停止业务访问，并启动清理你在网页端与 App 端的对话、行程、记忆与登录绑定。',
    appleNote:
      '若你使用 Apple 登录，网页端注销会启动清理 Go2China 账号数据；如需同时撤销 Apple 授权，请在 Go2China iOS App 或 Apple ID 设置中处理。',
    prepareBtn: '继续并准备注销',
    preparing: '正在准备注销流程…',
    confirmPrompt:
      '当前尚未删除任何数据。请再次核对：一旦确认提交，账号访问将立即终止且无法撤销。',
    confirmCheckbox: '我已知晓确认后账号访问将立即停止，且此操作不可撤销。',
    confirmInputLabel: '请输入 DELETE_ACCOUNT 以确认注销',
    confirmBtn: '确认永久注销',
    returnToConfirmBtn: '返回最终确认',
    confirming: '正在提交注销确认…',
    checkStatusBtn: '查看注销进度',
    checkingStatus: '正在查询注销进度…',
    prepareUnknown: '暂时无法确认注销准备是否成功。请先查询进度，切勿重复创建。',
    confirmUnknown: '暂时无法确认注销申请是否已受理。请先查看注销进度，切勿重复提交。',
    unavailable: '网页端账号注销暂时不可用。请稍后重试，或发送邮件至 hello@go2china.space。',
    accountMismatch: '当前登录账号已变化，请关闭窗口后在当前账号重新进入。',
    conflict: '注销核对范围已更新，请关闭后重新发起注销准备。',
    lookupHeading: '已在 Go2China App 发起注销？',
    lookupLabel: '注销编号',
    lookupPlaceholder: '输入已有注销编号',
    lookupBtn: '查询进度',
    lookupInvalid: '请输入有效的注销编号。',
    statusHeading: '账号注销进度',
    refLabel: '注销编号',
    stateAwaiting: '已完成注销准备，等待最终确认。目前尚未删除任何数据。',
    stateAwaitingRevocation: '注销申请正在等待终止账号访问权限，随后将继续清理线上数据。',
    stateBlocked: '因必要清理项暂未就绪，注销尚未启动，当前账号权限未变化。',
    stateInProgress: '注销申请已受理，正在清理线上数据。账号业务访问已停止，尚未全部删完。',
    stateOnlineComplete:
      '已冻结的线上业务数据已完成清理；这不代表 30 天滚动备份或其他离线设备缓存已即时清零。',
    stateUnknown: '当前注销状态尚未完全确认，请稍后再次查询进度。',
    stateFailed: '部分清理步骤出现异常，请稍后复查或联系 hello@go2china.space。',
    accessRevoked: '账号访问权限：已停止（已退出登录）',
    accessAwaitingRevocation: '账号访问权限：等待终止',
    accessUnchanged: '账号访问权限：未变更',
    backToOverview: '返回',
    progressReloadHint: '请重新查询最新注销进度，或返回上一页。',
    stepsHeading: '各清理项进度',
    obligationsHeading: '尚未清零的后续清理义务',
    obBackups: '滚动 30 天备份：按既定备份保留期自然过期，并非提交即刻清零。',
    obDevices: '其他已登录设备：将在下次联网时自行清理本地缓存并回执。',
    obExternal: '外部处理与合规留存：按既定留存规则处理。',
    scopeNote: '当前完成口径仅覆盖已冻结的线上业务存储。',
    stepConfirmed: '已完成',
    stepInProgress: '处理中',
    stepPending: '等待中',
    stepUnknown: '待确认',
    stepFailed: '异常',
    stepBlocked: '已暂停',
    supportFooter: '如需协助，请联系 hello@go2china.space。',
  }),
});

const SAFE_OP_ID_RE = /^[A-Za-z0-9][A-Za-z0-9_.:-]{0,159}$/;

function resolveLang(locale) {
  return locale === 'zh' ? 'zh' : 'en';
}

function makeActionId() {
  if (typeof globalThis.crypto?.randomUUID === 'function') {
    return 'web-del-' + globalThis.crypto.randomUUID().replace(/-/g, '').slice(0, 24);
  }
  return 'web-del-' + Date.now().toString(36) + Math.random().toString(36).slice(2, 10);
}

function el(doc, tag, cls, text) {
  const node = doc.createElement(tag);
  if (cls) node.className = cls;
  if (text !== undefined) node.textContent = text;
  return node;
}

/**
 * Pure honest progress classifier: NEVER treats `in_progress` or `online_status: complete`
 * as "all account data & backups completely erased".
 */
export function describeCleanupProgress(progress, locale = 'en') {
  const t = CLEANUP_COPY[resolveLang(locale)];
  const phase = progress?.phase || '';
  const status = progress?.status || 'unknown';
  const onlineStatus = progress?.online_status || '';
  const businessRevoked =
    progress?.business_access === 'revoked' || (phase !== '' && phase !== 'prepared');

  let summaryKey = 'stateUnknown';
  if (phase === 'prepared' && status === 'blocked') {
    summaryKey = 'stateBlocked';
  } else if (phase === 'prepared' || status === 'awaiting_confirmation') {
    summaryKey = 'stateAwaiting';
  } else if (status === 'awaiting_revocation') {
    summaryKey = 'stateAwaitingRevocation';
  } else if (status === 'failed') {
    summaryKey = 'stateFailed';
  } else if (status === 'blocked') {
    summaryKey = 'stateBlocked';
  } else if (status === 'unknown') {
    summaryKey = 'stateUnknown';
  } else if (onlineStatus === 'complete' || status === 'complete') {
    summaryKey = 'stateOnlineComplete';
  } else if (status === 'in_progress') {
    summaryKey = 'stateInProgress';
  }

  const obligations = [];
  const needsObligations =
    businessRevoked ||
    summaryKey === 'stateInProgress' ||
    summaryKey === 'stateOnlineComplete' ||
    summaryKey === 'stateAwaitingRevocation';
  if (needsObligations) {
    if (progress?.obligations?.backups) obligations.push(t.obBackups);
    if (progress?.obligations?.other_devices) obligations.push(t.obDevices);
    if (progress?.obligations?.external) obligations.push(t.obExternal);
    if (!obligations.length) {
      obligations.push(t.obBackups, t.obDevices, t.obExternal);
    }
  }

  let accessText = '';
  if (businessRevoked) {
    accessText = t.accessRevoked;
  } else if (status === 'awaiting_revocation') {
    accessText = t.accessAwaitingRevocation;
  } else if (phase === 'prepared' || progress?.business_access === 'unchanged') {
    accessText = t.accessUnchanged;
  }

  const stepStateLabel = (st) =>
    ({
      confirmed: t.stepConfirmed,
      complete: t.stepConfirmed,
      in_progress: t.stepInProgress,
      pending: t.stepPending,
      awaiting_revocation: t.stepPending,
      unknown: t.stepUnknown,
      failed: t.stepFailed,
      blocked: t.stepBlocked,
    })[st] || t.stepUnknown;

  return Object.freeze({
    summaryText: t[summaryKey],
    summaryKey,
    fullyErased: false, // Never falsely claims instant full erasure across backups/offline devices.
    businessRevoked,
    accessText,
    obligations: Object.freeze(obligations),
    scopeNote: progress?.complete_scope || summaryKey === 'stateOnlineComplete' ? t.scopeNote : '',
    steps: Object.freeze(
      Array.isArray(progress?.steps)
        ? progress.steps.map((s) =>
            Object.freeze({
              target: String(s.target || ''),
              state: String(s.state || 'unknown'),
              label: stepStateLabel(s.state),
            }),
          )
        : [],
    ),
  });
}

export function createAccountCleanupController({
  doc = globalThis.document,
  dialogEl,
  request,
  getSession,
  getLocale = () => 'en',
  storage = null,
  onUnauthorized = null,
  onAccountRevoked = null,
}) {
  if (!doc || !dialogEl || typeof request !== 'function') {
    throw new Error('createAccountCleanupController requires doc, dialogEl, and request');
  }

  let closed = false;
  let flowGeneration = 0;
  let busy = false;
  // stage: 'overview' | 'confirm' | 'prepare_unknown' | 'confirm_unknown' | 'progress'
  let stage = 'overview';
  let activeSessionId = null;
  let actionId = null;
  let operationId = null;
  let registryDigest = null;
  let progress = null;
  let errorKey = '';
  let ackChecked = false;
  let confirmText = '';
  let lookupInputValue = '';

  const t = () => CLEANUP_COPY[resolveLang(getLocale())];
  const storageKeyFor = (sid) => (sid ? 'g2c.web.cleanup:' + sid : null);

  function readPersisted(sid) {
    const k = storageKeyFor(sid);
    if (!k || !storage?.getItem) return null;
    try {
      const raw = storage.getItem(k);
      if (!raw) return null;
      const parsed = JSON.parse(raw);
      if (!parsed || typeof parsed !== 'object') return null;
      return parsed;
    } catch {
      return null;
    }
  }

  function writePersisted(sid, data) {
    const k = storageKeyFor(sid);
    if (!k || !storage?.setItem) return;
    try {
      if (!data) storage.removeItem?.(k);
      else storage.setItem(k, JSON.stringify(data));
    } catch {
      /* Storage optional */
    }
  }

  function syncSessionBinding() {
    const curSid = getSession?.()?.session_id || null;
    if (curSid && activeSessionId && curSid !== activeSessionId) {
      // Account changed — never allow operations on the previous account.
      resetForAccountChange();
    }
    if (curSid && !activeSessionId) {
      activeSessionId = curSid;
      const saved = readPersisted(curSid);
      if (saved && saved.sessionId === curSid) {
        actionId = typeof saved.actionId === 'string' ? saved.actionId : null;
        operationId = typeof saved.operationId === 'string' ? saved.operationId : null;
        registryDigest = typeof saved.registryDigest === 'string' ? saved.registryDigest : null;
        if (['prepare_unknown', 'confirm_unknown', 'confirm'].includes(saved.stage)) {
          stage = saved.stage;
        } else if (saved.stage === 'progress') {
          // Never restore stage='progress' without an in-memory progress snapshot (prevents blank deadlock after reload).
          stage = operationId ? 'confirm_unknown' : 'overview';
        }
      }
    }
  }

  function persistCurrent() {
    if (!activeSessionId) return;
    if (stage === 'overview' && !actionId && !operationId) {
      writePersisted(activeSessionId, null);
      return;
    }
    writePersisted(activeSessionId, {
      sessionId: activeSessionId,
      stage,
      actionId,
      operationId,
      registryDigest,
    });
  }

  function handleError(err, n, { unknownStage = null } = {}) {
    if (closed || n !== flowGeneration) return;
    const code = err?.data?.error?.code || err?.data?.error || '';
    if (code === 'cleanup_account_mismatch') {
      resetForAccountChange({ keepDialogOpen: true });
      errorKey = 'accountMismatch';
      render();
      return;
    }
    if (isAuthRevocationError(err)) {
      close();
      onUnauthorized?.(err);
      return;
    }
    if (err?.status === 409) {
      errorKey = 'conflict';
      stage = 'overview';
      operationId = null;
      registryDigest = null;
      actionId = null;
      persistCurrent();
      render();
      return;
    }
    const recovery = err?.data?.error?.recovery || err?.data?.retry;
    if (unknownStage && (!err?.status || err.status >= 500 || recovery === 'reconcile_original')) {
      stage = unknownStage;
      errorKey = unknownStage === 'prepare_unknown' ? 'prepareUnknown' : 'confirmUnknown';
      persistCurrent();
      render();
      return;
    }
    errorKey = 'unavailable';
    render();
  }

  async function startPrepare() {
    syncSessionBinding();
    const s = getSession?.();
    if (busy || !s?.session_id) return;
    const n = ++flowGeneration;
    const boundSid = s.session_id;
    activeSessionId = boundSid;
    if (!actionId) actionId = makeActionId();
    busy = true;
    errorKey = '';
    persistCurrent();
    render();
    try {
      const reply = await request('cleanup-prepare', {
        method: 'POST',
        body: { action_id: actionId },
      });
      if (closed || n !== flowGeneration || getSession?.()?.session_id !== boundSid) return;
      operationId = reply.operation_id;
      registryDigest = reply.registry_digest;
      stage = 'confirm';
      ackChecked = false;
      confirmText = '';
      persistCurrent();
    } catch (err) {
      handleError(err, n, { unknownStage: 'prepare_unknown' });
    } finally {
      if (!closed && n === flowGeneration) {
        busy = false;
        render();
      }
    }
  }

  async function reconcilePreparation() {
    syncSessionBinding();
    const s = getSession?.();
    if (busy || !actionId || !s?.session_id) return;
    const n = ++flowGeneration;
    const boundSid = s.session_id;
    busy = true;
    errorKey = '';
    render();
    try {
      const reply = await request('cleanup-preparation', {
        query: { action_id: actionId },
      });
      if (closed || n !== flowGeneration || getSession?.()?.session_id !== boundSid) return;
      if (reply?.preparation?.operation_id) {
        operationId = reply.preparation.operation_id;
        registryDigest = reply.preparation.registry_digest;
        stage = 'confirm';
        ackChecked = false;
        confirmText = '';
        persistCurrent();
      } else {
        // Absent on server: allow continuing with the EXACT original action_id without inventing a new one.
        stage = 'overview';
        errorKey = '';
        persistCurrent();
      }
    } catch (err) {
      handleError(err, n, { unknownStage: 'prepare_unknown' });
    } finally {
      if (!closed && n === flowGeneration) {
        busy = false;
        render();
      }
    }
  }

  async function submitConfirmation() {
    syncSessionBinding();
    const s = getSession?.();
    if (busy || !s?.session_id || !operationId || !registryDigest) return;
    if (!ackChecked || confirmText.trim() !== DELETE_CONFIRMATION_LITERAL) return;
    const n = ++flowGeneration;
    const boundSid = s.session_id;
    busy = true;
    errorKey = '';
    persistCurrent();
    render();
    try {
      const reply = await request('cleanup-confirm', {
        method: 'POST',
        body: {
          operation_id: operationId,
          registry_digest: registryDigest,
          confirmation: DELETE_CONFIRMATION_LITERAL,
        },
      });
      if (closed || n !== flowGeneration || getSession?.()?.session_id !== boundSid) return;
      progress = reply;
      stage = 'progress';
      const described = describeCleanupProgress(reply, getLocale());
      if (described.businessRevoked) {
        writePersisted(boundSid, null);
        activeSessionId = null;
        onAccountRevoked?.(reply);
      } else {
        persistCurrent();
      }
    } catch (err) {
      handleError(err, n, { unknownStage: 'confirm_unknown' });
    } finally {
      if (!closed && n === flowGeneration) {
        busy = false;
        render();
      }
    }
  }

  async function checkProgress(targetOpId = operationId) {
    const id = typeof targetOpId === 'string' ? targetOpId.trim() : '';
    if (busy) return;
    if (!SAFE_OP_ID_RE.test(id) || id.includes('..')) {
      errorKey = 'lookupInvalid';
      render();
      return;
    }
    const n = ++flowGeneration;
    busy = true;
    errorKey = '';
    render();
    try {
      const reply = await request('cleanup-progress', {
        query: { operation_id: id },
      });
      if (closed || n !== flowGeneration) return;
      operationId = reply.operation_id || id;
      progress = reply;
      stage = 'progress';
      const described = describeCleanupProgress(reply, getLocale());
      if (described.businessRevoked && getSession?.()) {
        if (activeSessionId) writePersisted(activeSessionId, null);
        activeSessionId = null;
        onAccountRevoked?.(reply);
      }
    } catch (err) {
      handleError(err, n);
    } finally {
      if (!closed && n === flowGeneration) {
        busy = false;
        render();
      }
    }
  }

  function open() {
    syncSessionBinding();
    errorKey = '';
    render();
    if (typeof dialogEl.showModal === 'function' && !dialogEl.open) {
      dialogEl.showModal();
    } else {
      dialogEl.open = true;
      dialogEl.hidden = false;
    }
  }

  function close() {
    if (typeof dialogEl.close === 'function' && dialogEl.open) {
      dialogEl.close();
    } else {
      dialogEl.open = false;
      dialogEl.hidden = true;
    }
  }

  function returnToOverview() {
    stage = 'overview';
    progress = null;
    errorKey = '';
    ackChecked = false;
    confirmText = '';
    if (!actionId) {
      operationId = null;
      registryDigest = null;
    }
    persistCurrent();
    render();
  }

  function cancelAndClose() {
    // Cancel NEVER submits confirmation; if we haven't confirmed/revoked yet, return to overview cleanly.
    if (stage === 'confirm') {
      ackChecked = false;
      confirmText = '';
      stage = 'overview';
      persistCurrent();
    } else if (stage === 'progress' && (!progress || !describeCleanupProgress(progress, getLocale()).businessRevoked)) {
      stage = 'overview';
      progress = null;
      if (!actionId) {
        operationId = null;
        registryDigest = null;
      }
      persistCurrent();
    }
    errorKey = '';
    close();
  }

  function resetForAccountChange({ keepDialogOpen = false } = {}) {
    flowGeneration++;
    if (activeSessionId) writePersisted(activeSessionId, null);
    busy = false;
    stage = 'overview';
    activeSessionId = null;
    actionId = null;
    operationId = null;
    registryDigest = null;
    progress = null;
    errorKey = '';
    ackChecked = false;
    confirmText = '';
    lookupInputValue = '';
    if (!keepDialogOpen) {
      close();
      dialogEl.replaceChildren();
    }
  }

  function render() {
    if (closed) return;
    const copy = t();
    dialogEl.replaceChildren();

    const shell = el(doc, 'div', 'account-delete-surface');
    shell.dataset.cleanupStage = stage;

    const header = el(doc, 'header', 'picker-top');
    const title = el(doc, 'h2', '', copy.title);
    title.id = 'account-delete-title';
    const closeBtn = el(doc, 'button', 'quiet', copy.close);
    closeBtn.type = 'button';
    closeBtn.disabled = busy;
    closeBtn.addEventListener('click', cancelAndClose);
    header.append(title, closeBtn);
    shell.append(header);

    if (errorKey && copy[errorKey]) {
      const errP = el(doc, 'p', 'account-delete-error', copy[errorKey]);
      errP.setAttribute('role', 'status');
      shell.append(errP);
    }

    if (stage === 'overview') {
      shell.append(el(doc, 'p', 'account-delete-copy', copy.intro));
      shell.append(el(doc, 'p', 'small muted', copy.appleNote));
      const actions = el(doc, 'div', 'account-delete-actions');
      const prepBtn = el(doc, 'button', 'primary account-delete-danger', busy ? copy.preparing : copy.prepareBtn);
      prepBtn.type = 'button';
      prepBtn.id = 'account-delete-prepare';
      prepBtn.disabled = busy || !getSession?.();
      prepBtn.addEventListener('click', startPrepare);
      const cancelBtn = el(doc, 'button', 'quiet', copy.cancel);
      cancelBtn.type = 'button';
      cancelBtn.id = 'account-delete-cancel';
      cancelBtn.disabled = busy;
      cancelBtn.addEventListener('click', cancelAndClose);
      actions.append(prepBtn, cancelBtn);
      shell.append(actions);

      // Cross-device progress lookup (e.g. deletion started in iOS App)
      const lookupBox = el(doc, 'section', 'account-delete-lookup');
      lookupBox.append(el(doc, 'h3', '', copy.lookupHeading));
      const lbl = el(doc, 'label', '', copy.lookupLabel);
      lbl.setAttribute('for', 'account-delete-ref-input');
      const refInput = el(doc, 'input', 'account-delete-input');
      refInput.type = 'text';
      refInput.id = 'account-delete-ref-input';
      refInput.placeholder = copy.lookupPlaceholder;
      refInput.value = lookupInputValue;
      refInput.disabled = busy;
      refInput.addEventListener('input', () => {
        lookupInputValue = refInput.value;
      });
      const lookupBtn = el(doc, 'button', 'quiet', busy ? copy.checkingStatus : copy.lookupBtn);
      lookupBtn.type = 'button';
      lookupBtn.id = 'account-delete-lookup-btn';
      lookupBtn.disabled = busy;
      lookupBtn.addEventListener('click', () => checkProgress(lookupInputValue));
      lookupBox.append(lbl, refInput, lookupBtn);
      shell.append(lookupBox);
    } else if (stage === 'prepare_unknown') {
      const actions = el(doc, 'div', 'account-delete-actions');
      const checkBtn = el(doc, 'button', 'primary', busy ? copy.checkingStatus : copy.checkStatusBtn);
      checkBtn.type = 'button';
      checkBtn.id = 'account-delete-reconcile-prep';
      checkBtn.disabled = busy;
      checkBtn.addEventListener('click', reconcilePreparation);
      const cancelBtn = el(doc, 'button', 'quiet', copy.cancel);
      cancelBtn.type = 'button';
      cancelBtn.disabled = busy;
      cancelBtn.addEventListener('click', cancelAndClose);
      actions.append(checkBtn, cancelBtn);
      shell.append(actions);
    } else if (stage === 'confirm') {
      shell.append(el(doc, 'p', 'account-delete-copy', copy.confirmPrompt));
      if (operationId) {
        shell.append(el(doc, 'p', 'small muted', `${copy.refLabel}: ${operationId}`));
      }

      const checkLabel = el(doc, 'label', 'account-delete-check');
      const box = el(doc, 'input');
      box.type = 'checkbox';
      box.id = 'account-delete-ack';
      box.checked = ackChecked;
      box.disabled = busy;
      checkLabel.append(box, doc.createTextNode ? doc.createTextNode(copy.confirmCheckbox) : el(doc, 'span', '', copy.confirmCheckbox));
      shell.append(checkLabel);

      const inputLbl = el(doc, 'label', '', copy.confirmInputLabel);
      inputLbl.setAttribute('for', 'account-delete-confirm-input');
      const input = el(doc, 'input', 'account-delete-input');
      input.type = 'text';
      input.id = 'account-delete-confirm-input';
      input.autocomplete = 'off';
      input.value = confirmText;
      input.disabled = busy;
      shell.append(inputLbl, input);

      const actions = el(doc, 'div', 'account-delete-actions');
      const confirmBtn = el(doc, 'button', 'primary account-delete-danger', busy ? copy.confirming : copy.confirmBtn);
      confirmBtn.type = 'button';
      confirmBtn.id = 'account-delete-confirm';
      const syncBtn = () => {
        confirmBtn.disabled = busy || !ackChecked || confirmText.trim() !== DELETE_CONFIRMATION_LITERAL;
      };
      syncBtn();
      box.addEventListener('change', () => {
        ackChecked = Boolean(box.checked);
        syncBtn();
      });
      input.addEventListener('input', () => {
        confirmText = input.value;
        syncBtn();
      });
      confirmBtn.addEventListener('click', submitConfirmation);

      const cancelBtn = el(doc, 'button', 'quiet', copy.cancel);
      cancelBtn.type = 'button';
      cancelBtn.id = 'account-delete-cancel';
      cancelBtn.disabled = busy;
      cancelBtn.addEventListener('click', cancelAndClose);

      actions.append(confirmBtn, cancelBtn);
      shell.append(actions);
    } else if (stage === 'confirm_unknown') {
      if (operationId) {
        shell.append(el(doc, 'p', 'small muted', `${copy.refLabel}: ${operationId}`));
      }
      const actions = el(doc, 'div', 'account-delete-actions');
      const checkBtn = el(doc, 'button', 'primary', busy ? copy.checkingStatus : copy.checkStatusBtn);
      checkBtn.type = 'button';
      checkBtn.id = 'account-delete-reconcile-confirm';
      checkBtn.disabled = busy;
      checkBtn.addEventListener('click', () => checkProgress(operationId));
      actions.append(checkBtn);
      shell.append(actions);
    } else if (stage === 'progress' && !progress) {
      // Defensive fallback if stage ever enters progress without a loaded snapshot.
      shell.append(el(doc, 'p', 'account-delete-copy', copy.progressReloadHint));
      const actions = el(doc, 'div', 'account-delete-actions');
      if (operationId) {
        const reloadBtn = el(doc, 'button', 'primary', busy ? copy.checkingStatus : copy.checkStatusBtn);
        reloadBtn.type = 'button';
        reloadBtn.id = 'account-delete-reload-progress';
        reloadBtn.disabled = busy;
        reloadBtn.addEventListener('click', () => checkProgress(operationId));
        actions.append(reloadBtn);
      }
      if (getSession?.()) {
        const backBtn = el(doc, 'button', 'quiet', copy.backToOverview);
        backBtn.type = 'button';
        backBtn.id = 'account-delete-back-overview';
        backBtn.disabled = busy;
        backBtn.addEventListener('click', returnToOverview);
        actions.append(backBtn);
      }
      shell.append(actions);
    } else if (stage === 'progress' && progress) {
      const info = describeCleanupProgress(progress, getLocale());
      shell.append(el(doc, 'h3', '', copy.statusHeading));
      if (operationId) {
        shell.append(el(doc, 'p', 'small muted', `${copy.refLabel}: ${operationId}`));
      }
      shell.append(el(doc, 'p', 'account-delete-status-summary', info.summaryText));
      if (info.accessText) {
        shell.append(el(doc, 'p', 'small muted', info.accessText));
      }
      if (info.scopeNote) {
        shell.append(el(doc, 'p', 'small muted', info.scopeNote));
      }
      if (info.steps.length) {
        shell.append(el(doc, 'h4', '', copy.stepsHeading));
        const list = el(doc, 'ul', 'account-delete-steps');
        for (const step of info.steps) {
          list.append(el(doc, 'li', '', `${step.target}: ${step.label}`));
        }
        shell.append(list);
      }
      if (info.obligations.length) {
        shell.append(el(doc, 'h4', '', copy.obligationsHeading));
        const obsList = el(doc, 'ul', 'account-delete-obligations');
        for (const line of info.obligations) {
          obsList.append(el(doc, 'li', '', line));
        }
        shell.append(obsList);
      }
      const actions = el(doc, 'div', 'account-delete-actions');
      if (info.summaryKey === 'stateAwaiting' && registryDigest && getSession?.()) {
        const backConfirmBtn = el(doc, 'button', 'primary account-delete-danger', copy.returnToConfirmBtn);
        backConfirmBtn.type = 'button';
        backConfirmBtn.id = 'account-delete-return-confirm';
        backConfirmBtn.disabled = busy;
        backConfirmBtn.addEventListener('click', () => {
          stage = 'confirm';
          ackChecked = false;
          confirmText = '';
          errorKey = '';
          persistCurrent();
          render();
        });
        actions.append(backConfirmBtn);
      }
      const refreshBtn = el(doc, 'button', 'quiet', busy ? copy.checkingStatus : copy.checkStatusBtn);
      refreshBtn.type = 'button';
      refreshBtn.id = 'account-delete-refresh-progress';
      refreshBtn.disabled = busy;
      refreshBtn.addEventListener('click', () => checkProgress(operationId));
      actions.append(refreshBtn);
      if (!info.businessRevoked && getSession?.()) {
        const backBtn = el(doc, 'button', 'quiet', copy.backToOverview);
        backBtn.type = 'button';
        backBtn.id = 'account-delete-back-overview';
        backBtn.disabled = busy;
        backBtn.addEventListener('click', returnToOverview);
        actions.append(backBtn);
      }
      shell.append(actions);
    }

    shell.append(el(doc, 'p', 'small muted', copy.supportFooter));
    dialogEl.append(shell);
  }

  dialogEl.addEventListener('cancel', () => {
    cancelAndClose();
  });

  return {
    open,
    close,
    cancelAndClose,
    render,
    startPrepare,
    reconcilePreparation,
    submitConfirmation,
    checkProgress,
    resetForAccountChange,
    destroy() {
      closed = true;
      flowGeneration++;
      close();
      dialogEl.replaceChildren();
    },
    get state() {
      return Object.freeze({
        stage,
        busy,
        actionId,
        operationId,
        registryDigest,
        progress,
        errorKey,
        isOpen: Boolean(dialogEl.open),
      });
    },
  };
}
