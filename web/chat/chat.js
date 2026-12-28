import { CLEANUP_COPY, createAccountCleanupController } from './account-cleanup.js';
import { createJourney } from './journey.js';
import { mountProviders, tripStarter } from './providers.js';
import { permitsText, publicSource } from './public-display.js';
import {
  ACTIVE_SESSION_KEY,
  DraftRecoveryVault,
  isAuthRevocationError,
  purgeAccountStorage,
  validateMessageReceipt,
} from './session-isolation.js';
import {
  HTML_LANG_MAP,
  normalizeV4Locale,
  toLegacyWireLocale,
  v4t,
} from './v4_i18n.js';
import { ViewGenerationController, mountFocusBarUI, safeGlobalStorage } from './v4_focus_bar.js';
import { createEmergencyCardController, createShowCardController } from './v4_showcard.js';
import { ActionReconciler, CursorStreamReconciler, TurnMetricsTracker, V4SseClient } from './v4_sse_client.js';

const copy = {
  en: {
    welcome: 'Ask Lio',
    previousPhoto: 'Previous photo',
    nextPhoto: 'Next photo',
    fenghuang: 'Fenghuang, Hunan',
    heaven: 'Temple of Heaven, Beijing',
    huangshan: 'Huangshan, Anhui',
    danxia: 'Zhangye, Gansu',
    showPassword: 'Show password',
    hidePassword: 'Hide password',
    passHint: 'Use 8–128 characters. Your password can’t be your email address.',
    accountOptions: 'Account options',
    newHere: 'New to Go2China?',
    working: 'Please wait…',
    tooMany: 'Too many attempts. Wait a little before trying again.',
    mailTitle: 'Sign in with a code',
    mailIntro: 'Enter the email you use for Go2China to get a six-digit code.',
    loginTitle: 'Sign in to Ask Lio',
    loginIntro: 'Use your Go2China app account to pick up a conversation or plan a new trip.',
    createTitle: 'Create your Go2China account',
    createIntro: 'Verify your email, then set a password. The same account works on the web and in the app.',
    resetTitle: 'Reset your password',
    resetIntro: 'Enter your Go2China email. You’ll need a code to set a new password.',
    checkTitle: 'Check your inbox',
    checkIntro: 'If this address is eligible, you’ll receive a six-digit code. Check your spam folder if it’s missing.',
    linkTitle: 'Link your account',
    linkIntro: 'Enter the code sent to your verified email to add this sign-in method to your Go2China account.',
    email: 'Email address',
    password: 'Password',
    newPassword: 'New password',
    emailCode: 'Six-digit email code',
    signIn: 'Sign in',
    next: 'Continue',
    sendCode: 'Email me a code',
    savePass: 'Save password and sign in',
    create: 'Create an account',
    forgot: 'Forgot password?',
    back: 'Back to sign in',
    emailSignIn: 'Use an email code instead',
    passSignIn: 'Use a password instead',
    linking: 'Link account and sign in',
    loading: 'Checking sign-in options…',
    noMethods: 'Sign-in is unavailable. Please try again later.',
    offline: 'Can’t reach Go2China. Check your internet connection.',
    responseError: 'We couldn’t read the reply from Go2China. Check again.',
    busy: 'Go2China is busy. Try again in a moment.',
    denied: 'Sign-in failed. Check your email address and password or code.',
    notOpen: 'This account doesn’t have access yet.',
    quota: 'You’ve reached your question limit.',
    invalid: 'Check what you entered and try again.',
    passRule: 'Try a less common password with 8–128 characters. It can’t match your email address.',
    sessionEnd: 'Your session expired or your account changed. Sign in again to continue.',
    sessionEndDraftSaved:
      'Your session expired. Sign in again with the same account to keep editing your unsent draft.',
    draftRestored: 'Your unsent draft was restored. Send it when ready.',
    disabled: 'Web chat isn’t available here yet.',
    logout: 'Sign out',
    chatList: 'App chats',
    defaultChat: 'First conversation',
    switchDraft: 'Send or clear your draft before you switch chats.',
    chatLabel: 'Conversation',
    nextChats: 'Show more chats',
    noOther: 'No other chats to show.',
    listFailed: 'We couldn’t load your chats. You can still open your first conversation.',
    finishFirst: 'Check the outcome of your last message or trip change before switching chats.',
    privacy: 'Privacy policy',
    processing:
      'A Vercel function relays sign-in requests, messages and replies between go2china.space and the G2C API. Both the function and the API run in Hong Kong.',
    credits: 'Photo credits',
    question: 'Where in China would you like to go?',
    suggestIntro: 'Pick a question to edit, or tell Lio how many days you have and what you’d like to see.',
    questionLabel: 'Message for Lio',
    placeholder: 'Ask Lio about a day trip…',
    demoNote:
      'Use fictional trip details in this preview. Open App chats to pick up a conversation.',
    send: 'Send',
    trip: 'Your trip',
    close: 'Close',
    older: 'Show earlier messages',
    reconnect: 'Check again',
    uncertain: 'Your question may have arrived. Check again before resending.',
    sending: 'Sending your question…',
    waiting: 'Lio is preparing a reply…',
    refreshing: 'Loading messages…',
    failed: 'Lio couldn’t finish the reply.',
    textLimit: 'Shorten your question and send it again.',
    storage:
      'Allow session storage in your browser so Go2China can check whether your question arrived.',
    changed: 'This conversation changed. Refresh the page to see the latest messages.',
    source: 'Sources',
    tripSaved: 'Trip saved',
    tripUndo: 'Trip change undone',
    tripUnknown: 'We couldn’t confirm whether your trip was saved.',
    tripNotSaved: 'Trip not saved',
    confirmSelection: 'Send my answers',
    resend: 'Resend original question',
    confirmedOriginal: 'Go2China received your question. You can keep chatting or read earlier messages.',
    reenter: 'To resend, type the original question exactly as you wrote it.',
    mismatch: 'Your draft differs from the original question. Check the wording before resending.',
    starters: {
      hangzhou: ['Hangzhou', 'How do I visit West Lake on a day trip by train from Shanghai?'],
      shanghai: ['Shanghai', 'Plan three days in Shanghai with less walking.'],
      chengdu: ['Chengdu', 'When is the best time to see pandas in Chengdu?'],
    },
  },
  zh: {
    welcome: '问 Lio',
    previousPhoto: '上一张照片',
    nextPhoto: '下一张照片',
    fenghuang: '湖南 · 凤凰古城',
    heaven: '北京 · 天坛',
    huangshan: '安徽 · 黄山',
    danxia: '甘肃 · 张掖丹霞',
    showPassword: '显示密码',
    hidePassword: '隐藏密码',
    passHint: '请用 8 至 128 个字符，密码不能与邮箱地址相同。',
    accountOptions: '账号选项',
    newHere: '还没有账号？',
    working: '请稍候…',
    tooMany: '尝试次数过多，请稍后再试。',
    mailTitle: '验证码登录',
    mailIntro: '输入注册 Go2China 时用的邮箱，获取六位验证码。',
    loginTitle: '登录后，和 Lio 聊聊',
    loginIntro: '用 Go2China App 的账号登录，继续上次的对话，或规划一趟新旅程。',
    createTitle: '注册 Go2China 账号',
    createIntro: '先验证邮箱，再设置密码。注册后，网页和 App 都能用这个账号登录。',
    resetTitle: '重设密码',
    resetIntro: '输入账号邮箱，用邮件里的验证码设置新密码。',
    checkTitle: '查收验证码',
    checkIntro: '符合条件的邮箱会收到六位验证码。没收到？请检查垃圾邮件。',
    linkTitle: '关联登录方式',
    linkIntro: '输入已验证邮箱收到的验证码，把新的登录方式关联到你的 Go2China 账号。',
    email: '邮箱地址',
    password: '密码',
    newPassword: '新密码',
    emailCode: '六位邮箱验证码',
    signIn: '登录',
    next: '继续',
    sendCode: '获取验证码',
    savePass: '保存密码并登录',
    create: '立即注册',
    forgot: '忘记密码？',
    back: '返回登录',
    emailSignIn: '改用邮箱验证码登录',
    passSignIn: '改用密码登录',
    linking: '关联账号并登录',
    loading: '正在检查可用的登录方式…',
    noMethods: '暂时无法登录，请稍后再试。',
    offline: '无法连接 Go2China，请检查网络。',
    responseError: '无法读取 Go2China 的回复，请重新检查。',
    busy: '服务正忙，请稍后再试。',
    denied: '登录失败，请核对邮箱地址和密码或验证码。',
    notOpen: '此账号暂时无法使用这项功能。',
    quota: '你的提问次数已达上限。',
    invalid: '请检查填写的内容后再试。',
    passRule: '请避开常见密码，使用 8 至 128 个字符，且不能与邮箱地址相同。',
    sessionEnd: '登录已过期或账号已切换，请重新登录。',
    sessionEndDraftSaved: '登录已过期。请用同一账号重新登录，系统将为你保留未发送的草稿。',
    draftRestored: '已恢复你此前未发送的草稿，可继续编辑或发送。',
    disabled: '网页版对话暂未开放。',
    logout: '退出登录',
    chatList: 'App 对话',
    defaultChat: '最早的对话',
    switchDraft: '请先发送或清空草稿，再切换对话。',
    chatLabel: '对话',
    nextChats: '查看更多对话',
    noOther: '暂无其他对话。',
    listFailed: '暂时无法加载对话列表，你仍可打开最早的对话。',
    finishFirst: '请先确认上一条消息的发送结果或行程修改是否已保存，再切换对话。',
    privacy: '隐私政策',
    processing:
      'go2china.space 通过 Vercel 函数向 G2C API 转发登录请求和聊天消息，并接收回复。该函数和 API 均在香港运行。',
    credits: '图片署名',
    question: '这次想去哪里？',
    suggestIntro: '选一个问题，改好再发送。也可以直接告诉 Lio 你有几天时间、想看些什么。',
    questionLabel: '发给 Lio 的消息',
    placeholder: '问 Lio 一天怎么玩…',
    demoNote: '体验时请使用虚构的行程信息。要接着聊，请打开「App 对话」。',
    send: '发送',
    trip: '这趟出行',
    close: '关闭',
    older: '查看更早的消息',
    reconnect: '重新检查',
    uncertain: '问题可能已送达。请先点「重新检查」，再决定是否重发。',
    sending: '正在发送问题…',
    waiting: 'Lio 正在回复…',
    refreshing: '正在加载消息…',
    failed: 'Lio 未能完成这次回答。',
    textLimit: '问题太长了，请精简后再发送。',
    storage: '请在浏览器中允许会话存储，以便核对问题是否送达。',
    changed: '对话有更新，请刷新页面查看最新消息。',
    source: '来源',
    tripSaved: '行程已保存',
    tripUndo: '行程修改已撤销',
    tripUnknown: '暂时无法确认行程是否已保存。',
    tripNotSaved: '行程未保存',
    confirmSelection: '发送我的选择',
    resend: '重发原问题',
    confirmedOriginal: 'Go2China 已收到你的问题。你可以继续提问或查看之前的消息。',
    reenter: '如需重发，请在输入框里逐字输入原问题。',
    mismatch: '草稿与原问题不一致，请核对文字后再重发。',
    starters: {
      hangzhou: ['杭州', '从上海坐高铁去杭州，怎么安排西湖一日游？'],
      shanghai: ['上海', '帮我安排上海三天，尽量少走路。'],
      chengdu: ['成都', '去成都看大熊猫，什么时候去比较好？'],
    },
  },
};
const $ = (id) => document.getElementById(id);
const node = (tag, cls, value) => {
  const el = document.createElement(tag);
  if (cls) el.className = cls;
  if (value !== undefined) el.textContent = value;
  return el;
};
// Support all 7 App languages (en/zh/fr/ja/ru/es/ko) + website German (de) across the v4 Focus Bar,
// ShowCard, Offline Emergency Card, and /v2/turns wire contract. Legacy LIO-message.4 falls back via toLegacyWireLocale().
const resolveLocale = (value) => normalizeV4Locale(value);
let locale = resolveLocale(navigator.language || 'en');
try {
  const saved = localStorage.getItem('g2c-lang');
  if (saved) locale = resolveLocale(saved);
} catch {
  /* Language preference is optional. */
}
const t = (key) => (Object.hasOwn(copy, locale) ? copy[locale] : copy.en)[key] ?? copy.en[key];
const STARTER_CITY_KEYS = Object.freeze({
  hangzhou: 'CN_330100',
  shanghai: 'CN_310000',
  chengdu: 'CN_510100',
});
// Offline Static Emergency Card is mounted & bound FIRST with ZERO Web Storage / Auth / Network dependency
// so privacy-locked browsers and offline travelers can open it instantaneously.
const emergencyCard = createEmergencyCardController({
  dialogEl: $('emergency-dialog'),
  getLocale: () => locale,
});
$('emergency-open')?.addEventListener('click', () => {
  emergencyCard.open();
});

const focusController = new ViewGenerationController();
const showCard = createShowCardController({
  dialogEl: $('showcard-dialog'),
  noticeEl: $('notice'),
  backgroundRootEl: document.querySelector('main'),
  getLocale: () => locale,
});
// ActionReconciler is strictly scoped per session_id in startSession() so page refreshes preserve
// pending UNKNOWN actions while explicit logout or account switches clear the prior session cleanly.
let actionReconciler = null;
let activeActionSessionId = null;
const sseClient = new V4SseClient({ locale: () => locale });
const focusBarUI = mountFocusBarUI({
  controller: focusController,
  focusBarEl: $('focus-bar'),
  capsulesEl: $('focus-capsules'),
  basisToggleEl: $('focus-basis-toggle'),
  basisPanelEl: $('focus-basis-panel'),
  clarifyPanelEl: $('focus-clarify-panel'),
  noteEl: $('focus-note'),
  historyBarEl: $('history-capsule-bar'),
  historyDrawerEl: $('history-archive-drawer'),
  getLocale: () => locale,
  onClarifyChoice: (choice) => {
    const cur = focusController.activeFrame;
    if (choice?.source === 'focus_city') {
      focusController.menuHandles.invalidate('user_stayed_focus_city');
      focusBarUI.render();
      return;
    }
    if (choice?.venueId) {
      focusController.transitionFocus({
        episodeId: cur?.episodeId || 'ep-clarified',
        journeyId: cur?.journeyId || null,
        mode: 'inspect',
        legs: cur?.legs || [],
        focusRefs: { selection: choice.venueId },
        memoryEpoch: cur?.memoryEpoch ?? null,
        venueLabel: choice.label,
      });
    }
  },
  onArchiveToggle: () => {
    syncCompose();
  },
});

// Pure ShowCard surface: zero history, zero focus bar, zero personal privacy quotes, zero background notifications.
$('showcard-open')?.addEventListener('click', () => {
  const activeR = focusController.menuHandles.getActive({
    journeyId: focusController.activeFrame?.journeyId ?? null,
  });
  if (activeR) {
    showCard.open({
      kind: 'restaurant',
      venueName: activeR.venueName,
      zhHeadline: activeR.venueName || '请帮我查看这份菜单信息，谢谢。',
      zhSubline: activeR.dishLabels.length ? activeR.dishLabels.join('、') : '',
      userSubtitle: v4t(locale, 'showCardTitle'),
    });
    return;
  }
  showCard.open({
    kind: 'taxi',
    zhHeadline: '您好，请带我去这个地址，谢谢！',
    zhSubline: '如需核对目的地，请直接查看地图导航。',
    userSubtitle: v4t(locale, 'showCardTitle'),
  });
});

// Keep Focus Bar + composer visible above mobile virtual keyboards without inline styles.
if (window.visualViewport) {
  const syncViewportClass = () => {
    const compact = window.visualViewport.height < 520;
    document.body.classList.toggle('keyboard-open', compact);
  };
  window.visualViewport.addEventListener('resize', syncViewportClass);
  syncViewportClass();
}
function button(label, action, cls = 'text-btn') {
  const result = node('button', cls, label);
  result.type = 'button';
  result.addEventListener('click', action);
  return result;
}
class ApiError extends Error {
  constructor(status, data, cause) {
    super('G2C request failed', { cause });
    this.status = status;
    this.data = data;
  }
}
let session = null,
  sessionAccountTag = null,
  generation = 0,
  methods = [],
  providers = {},
  providerCleanup;
const draftVault = new DraftRecoveryVault();
let mode = 'login',
  challenge = null,
  authBusy = false,
  authLoading = true,
  authError = null;
let journey,
  thread = [],
  cursor = null,
  conversation = null,
  loaded = false,
  historyBusy = false,
  pageBusy = false;
let pending = null,
  sending = false,
  timer,
  statusKey = '',
  readError = null,
  uncertain = false,
  replayCandidate = null,
  lastTripMessage = null;
let requestSerial = 0;
const publicOps = new Set([
  'status',
  'options',
  'challenge',
  'login',
  'email-code',
  'setup',
  'nonce',
  'provider',
  'link',
]);
const inflight = new Set();
async function request(op, { method = 'GET', body, query = {} } = {}) {
  const url = new URL('/api/chat', location.origin);
  url.searchParams.set('op', op);
  for (const [key, val] of Object.entries(query)) if (val != null) url.searchParams.set(key, val);
  const headers = { Accept: 'application/json' };
  if (op === 'cleanup-progress') {
    if (session) headers['X-Chat-Session'] = session.session_id;
  } else if (!publicOps.has(op)) {
    if (!session) throw new ApiError(401, {});
    headers['X-Chat-Session'] = session.session_id;
  }
  if (body !== undefined)
    headers['Content-Type'] = op === 'send' ? 'application/octet-stream' : 'application/json';
  const controller = new AbortController();
  inflight.add(controller);
  const timeout = setTimeout(() => controller.abort(), 30000);
  try {
    const res = await fetch(url, {
      method,
      headers,
      credentials: 'same-origin',
      cache: 'no-store',
      signal: controller.signal,
      body: body === undefined ? undefined : op === 'send' ? body : JSON.stringify(body),
    });
    let data;
    try {
      data = await res.json();
    } catch {
      throw new ApiError(res.ok ? 502 : res.status, {});
    }
    if (!res.ok) throw new ApiError(res.status, data || {});
    const tag = res.headers?.get?.('x-chat-account-tag');
    if (tag && data && typeof data === 'object' && !Array.isArray(data)) {
      Object.defineProperty(data, '_accountTag', { value: tag, enumerable: false });
    }
    return data;
  } finally {
    clearTimeout(timeout);
    inflight.delete(controller);
  }
}
function errorText(err) {
  if (!err?.status) return 'offline';
  if (err.data?.error === 'chat_disabled') return 'disabled';
  if ((err.data?.error?.code || err.data?.code) === 'ACCOUNT_PASSWORD_REJECTED') return 'passRule';
  return (
    {
      400: 'invalid',
      401: 'denied',
      403: 'notOpen',
      404: 'noMethods',
      409: 'changed',
      413: 'textLimit',
      429: 'quota',
      502: 'responseError',
      503: 'busy',
    }[err.status] || 'offline'
  );
}
const current = (n) => n === generation;
function notify(key = '') {
  $('notice').textContent = key ? t(key) : '';
  if (showCard.isOpen) {
    // Never surface background notices while ShowCard (full or half screen) is open.
    showCard.syncSuppressedNotice(Boolean(key));
    return;
  }
  $('notice').hidden = !key;
}
const accountCleanup = createAccountCleanupController({
  dialogEl: $('account-delete-dialog'),
  request,
  getSession: () => session,
  getLocale: () => locale,
  storage: safeGlobalStorage('sessionStorage'),
  onUnauthorized: (err) => sessionLost(err, generation),
  onAccountRevoked: () => {
    draftVault.clear();
    resetAccount({ clearActionHistory: true, purgeStorage: true, keepCleanupProgress: true });
    accountNotifications?.postMessage('session changed');
    history.replaceState(null, '', '/login');
    boot(true);
  },
});
$('account-delete-open')?.addEventListener('click', () => {
  if (session) accountCleanup.open();
});

function sessionLost(err, n, { draftText = '' } = {}) {
  if (!current(n) || !isAuthRevocationError(err)) return false;
  const candidateDraft = (draftText || $('message').value || '').trim()
    ? draftText || $('message').value
    : '';
  // Preserve unsent draft strictly in memory bound to X-Chat-Account-Tag on unexpected 401 expiry
  // so the SAME account recovers it on re-login while a different account B never sees it.
  const preserved =
    err.status === 401 && candidateDraft
      ? draftVault.stash({
          text: candidateDraft,
          accountTag: sessionAccountTag,
          sessionId: session?.session_id ?? null,
        })
      : false;
  if (err.status !== 401) draftVault.clear();
  resetAccount({ clearActionHistory: true, purgeStorage: true });
  notify(preserved ? 'sessionEndDraftSaved' : 'sessionEnd');
  // A still-unexpired browser cookie can outlive its server grant. Go directly
  // to formal sign-in after a 401 or auth-revocation 403; a stale-tab 409 can find the new session.
  boot(err.status !== 409);
  return true;
}
function resetAccount({ clearActionHistory = false, purgeStorage = false, keepCleanupProgress = false } = {}) {
  const prevSid = session?.session_id ?? null;
  generation++;
  rendered = '';
  requestSerial++;
  clearTimeout(timer);
  for (const ctrl of inflight) ctrl.abort();
  inflight.clear();
  providerCleanup?.();
  providerCleanup = null;
  journey?.destroy({ clearPending: purgeStorage });
  journey = null;
  focusController.resetForAccountChange();
  if (!keepCleanupProgress) {
    accountCleanup.resetForAccountChange();
  }
  if (clearActionHistory) {
    actionReconciler?.clear();
    activeActionSessionId = null;
  }
  actionReconciler = null;
  if (purgeStorage) {
    purgeAccountStorage(safeGlobalStorage('sessionStorage'));
  } else if (clearActionHistory && prevSid) {
    purgeAccountStorage(safeGlobalStorage('sessionStorage'), { keepSessionId: null });
  }
  showCard.close();
  session = null;
  sessionAccountTag = null;
  pending = null;
  sending = false;
  historyBusy = false;
  pageBusy = false;
  uncertain = false;
  replayCandidate = null;
  readError = null;
  statusKey = '';
  lastTripMessage = null;
  selectedChat = null;
  defaultChat = null;
  directory = [];
  listCursor = null;
  directoryError = false;
  directoryBusy = false;
  listSerial++;
  if ($('chat-picker').open) $('chat-picker').close();
  thread = [];
  cursor = null;
  conversation = null;
  loaded = false;
  challenge = null;
  mode = 'login';
  authBusy = false;
  methods = [];
  providers = {};
  authLoading = true;
  authError = null;
  $('message').value = '';
  $('auth-form').reset();
  $('turns').replaceChildren();
  $('journey-panel').replaceChildren();
  $('starters').replaceChildren();
  $('chat-choices').replaceChildren();
  $('list-status').textContent = '';
  $('list-more').hidden = true;
  $('thread-name').textContent = '';
  $('chat-status').textContent = '';
  $('replay').hidden = true;
  $('reconnect').hidden = true;
  $('older').hidden = true;
  $('empty').hidden = true;
  $('trip-toggle').setAttribute('aria-expanded', 'false');
  $('journey-pane').hidden = true;
  $('desk').hidden = true;
  $('welcome').hidden = false;
  $('welcome-footer').hidden = false;
  $('logout').hidden = true;
  if ($('account-delete-open')) $('account-delete-open').hidden = true;
  paintAuth();
}
const destinations = ['fenghuang', 'heaven', 'huangshan', 'danxia'];
let photo = 0;
function showPhoto(step) {
  photo = (photo + step + destinations.length) % destinations.length;
  const place = destinations[photo];
  $('destination').src = `/assets/travel/${place}.webp`;
  $('destination-name').textContent = t(place);
}
$('previous-photo').addEventListener('click', () => showPhoto(-1));
$('next-photo').addEventListener('click', () => showPhoto(1));

function setPasswordVisibility(visible) {
  $('password').type = visible ? 'text' : 'password';
  $('reveal').setAttribute('aria-label', t(visible ? 'hidePassword' : 'showPassword'));
}
$('reveal').addEventListener('click', () => setPasswordVisibility($('password').type === 'password'));
$('forgot').addEventListener('click', () => showAuthMode('reset'));
$('email-mode').addEventListener('click', () => showAuthMode(mode === 'login' ? 'mail' : 'login'));

function showAuthMode(next) {
  challenge = null;
  authError = null;
  $('code').value = '';
  $('password').value = '';
  mode = next;
  paintAuth();
  $('email').focus();
}
function showField(id, enabled, input) {
  $(id).hidden = !enabled;
  $(input).disabled = !enabled || authBusy;
  $(input).required = enabled;
}
function paintAuth() {
  if (session) return;
  const hasPass = methods.includes('password'),
    hasMail = methods.includes('email');
  const credentials =
    (mode === 'login' && hasPass) || mode === 'mail' || mode === 'create' || mode === 'reset';
  const verify = Boolean(challenge);
  const titleKey = verify
    ? mode === 'link'
      ? 'linkTitle'
      : 'checkTitle'
    : { create: 'createTitle', reset: 'resetTitle', mail: 'mailTitle' }[mode] || 'loginTitle';
  $('auth-title').textContent = t(titleKey);
  $('auth-intro').textContent = t(
    verify
      ? mode === 'link'
        ? 'linkIntro'
        : 'checkIntro'
      : { create: 'createIntro', reset: 'resetIntro', mail: 'mailIntro' }[mode] || 'loginIntro',
  );
  $('auth-form').hidden = authLoading || !(credentials || verify);
  showField('email-field', credentials && !verify, 'email');
  const setup = mode === 'create' || mode === 'reset';
  showField('pass-field', (mode === 'login' && hasPass && !verify) || (verify && setup), 'password');
  $('password').autocomplete = setup ? 'new-password' : 'current-password';
  setPasswordVisibility(!authBusy && !$('pass-field').hidden && $('password').type === 'text');
  $('reveal').disabled = authBusy;
  $('forgot').hidden = setup;
  $('forgot').disabled = authBusy;
  $('pass-hint').hidden = !setup;
  if (setup) $('password').setAttribute('aria-describedby', 'pass-hint');
  else $('password').removeAttribute('aria-describedby');
  $('pass-label').textContent = t(setup ? 'newPassword' : 'password');
  showField('code-field', verify, 'code');
  $('auth-submit').disabled = authBusy;
  const submitAction = verify
    ? setup
      ? 'savePass'
      : mode === 'link' ? 'linking' : 'signIn'
    : mode === 'login' ? 'signIn' : 'sendCode';
  $('auth-action').textContent = t(authBusy ? 'working' : submitAction);
  $('auth-info').classList.toggle('muted', authLoading);
  $('auth-info').textContent = authLoading
    ? t('loading')
    : authError
      ? t(authError)
      : !methods.length
        ? t('noMethods')
        : '';
  const signingIn = !verify && (mode === 'login' || mode === 'mail');
  $('email-mode').hidden = authLoading || !signingIn || !hasPass || !hasMail;
  $('email-mode').disabled = authBusy;
  $('email-mode').textContent = t(mode === 'login' ? 'emailSignIn' : 'passSignIn');
  const links = $('auth-links');
  links.setAttribute('aria-label', t('accountOptions'));
  links.replaceChildren();
  if (!authLoading) {
    if (!signingIn)
      links.append(button(t('back'), () => showAuthMode(hasPass || !hasMail ? 'login' : 'mail')));
    else if (hasPass)
      links.append(node('span', 'muted', t('newHere')), button(t('create'), () => showAuthMode('create')));
    else if (!methods.length) links.append(button(t('reconnect'), () => boot()));
    if (authBusy && links.lastElementChild) links.lastElementChild.disabled = true;
  }
  providerCleanup?.();
  providerCleanup = null;
  $('provider-info').hidden = true;
  const root = $('identity-providers');
  root.replaceChildren();
  if (!authLoading && !authBusy && signingIn) {
    const n = generation;
    providerCleanup = mountProviders({
      root,
      methods,
      providers,
      locale: () => locale,
      request,
      onSession: (s) => {
        if (current(n)) startSession(s);
      },
      onError: (err) => {
        if (current(n)) {
          authError = errorText(err);
          paintAuth();
        }
      },
      onLink: (ch) => {
        if (current(n)) {
          mode = 'link';
          challenge = ch;
          authError = null;
          paintAuth();
          $('code').focus();
        }
      },
    });
  }
}
async function boot(skipExisting = false) {
  const n = ++generation;
  authLoading = true;
  authError = null;
  paintAuth();
  try {
    if (skipExisting !== true) {
      const status = await request('status');
      if (!current(n)) return;
      if (status.authenticated) {
        startSession(status);
        return;
      }
    }
    const options = await request('options');
    if (!current(n)) return;
    methods = options.methods.filter((m) => ['password', 'email', 'apple', 'google'].includes(m));
    providers = options.providers || {};
    mode = methods.includes('password') || !methods.includes('email') ? 'login' : 'mail';
  } catch (err) {
    if (current(n)) {
      methods = [];
      authError = errorText(err);
    }
  } finally {
    if (current(n)) {
      authLoading = false;
      paintAuth();
    }
  }
}
$('auth-form').addEventListener('submit', async (e) => {
  e.preventDefault();
  if (authBusy || authLoading) return;
  const n = generation,
    email = $('email').value.trim(),
    password = $('password').value;
  const args = challenge
    ? mode === 'create' || mode === 'reset'
      ? ['setup', { challenge_id: challenge.challenge_id, code: $('code').value, password }]
      : [
          mode === 'link' ? 'link' : 'email-code',
          { challenge_id: challenge.challenge_id, code: $('code').value },
        ]
    : mode === 'login'
      ? ['login', { email, password }]
      : ['challenge', { email, language: toLegacyWireLocale(locale) }];
  authBusy = true;
  authError = null;
  paintAuth();
  try {
    const result = await request(args[0], { method: 'POST', body: args[1] });
    if (!current(n)) return;
    if (args[0] === 'challenge') {
      if (!result.challenge_id) throw new ApiError(502, {});
      challenge = result;
    } else {
      startSession(result);
      accountNotifications?.postMessage('session changed');
    }
  } catch (err) {
    if (current(n)) authError = err?.status === 429 ? 'tooMany' : errorText(err);
  } finally {
    if (current(n)) {
      authBusy = false;
      paintAuth();
      if (!authError && challenge) $('code').focus();
    }
  }
});
const pendingKey = () => 'g2c-web-send:' + session.session_id;
function readPending() {
  const raw = sessionStorage.getItem(pendingKey());
  if (raw === null) return null;
  const record = JSON.parse(raw);
  if (!record || typeof record.id !== 'string' || !/^[a-f0-9]{64}$/.test(record.digest))
    throw new Error('Invalid recovery reference');
  return { id: record.id, digest: record.digest, locale: record.locale, cid: record.cid ?? null };
}
function stopPending() {
  if (pending) sessionStorage.removeItem(pendingKey());
  pending = null;
  uncertain = false;
  replayCandidate = null;
}
function startSession(value) {
  if (!value?.authenticated || typeof value.session_id !== 'string' || !value.session_id)
    throw new ApiError(502, {});
  const trip = !$('message').value && tripStarter();
  const sessionStore = safeGlobalStorage('sessionStorage');
  let priorStoredSid = null;
  try {
    priorStoredSid = sessionStore?.getItem?.(ACTIVE_SESSION_KEY) ?? null;
  } catch {
    /* Storage optional */
  }
  const switchedSession = Boolean(
    (activeActionSessionId && activeActionSessionId !== value.session_id) ||
      (priorStoredSid && priorStoredSid !== value.session_id),
  );
  resetAccount({ clearActionHistory: switchedSession, purgeStorage: false });
  if (switchedSession) {
    purgeAccountStorage(sessionStore, { keepSessionId: value.session_id });
  }
  session = value;
  sessionAccountTag = value._accountTag || null;
  activeActionSessionId = value.session_id;
  try {
    sessionStore?.setItem?.(ACTIVE_SESSION_KEY, value.session_id);
  } catch {
    /* Storage optional */
  }
  actionReconciler = new ActionReconciler({
    storage: sessionStore,
    storageKey: 'g2c.v4.pending_actions:' + value.session_id,
  });
  authLoading = false;
  const n = generation;
  if (location.pathname.startsWith('/login') || new URLSearchParams(location.search).has('trip'))
    history.replaceState(null, '', '/chat');
  const restoredDraft = draftVault.consumeForSession({
    accountTag: sessionAccountTag,
    sessionId: value.session_id,
  });
  notify(restoredDraft ? 'draftRestored' : '');
  $('welcome').hidden = true;
  $('welcome-footer').hidden = true;
  $('desk').hidden = false;
  $('logout').hidden = false;
  if ($('account-delete-open')) $('account-delete-open').hidden = false;
  try {
    pending = readPending();
    const stored = pending ? pending.cid : sessionStorage.getItem(selectionKey());
    selectedChat = stored && /^lio-dialogue-[a-f0-9]{32}$/.test(stored) ? stored : null;
  } catch {
    readError = 'storage';
    paintChat();
    return;
  }
  if (restoredDraft && !pending) {
    $('message').value = restoredDraft;
  } else if (trip && !pending) {
    // Consume the landing-page suggestion once. A pending send or restored draft takes precedence.
    $('message').value = t('starters')[trip][1];
    const cityKey = STARTER_CITY_KEYS[trip];
    if (cityKey) {
      focusController.transitionFocus({
        episodeId: 'ep-starter-' + trip,
        journeyId: null,
        mode: 'preview',
        legs: [{ leg_no: 1, city_key: cityKey }],
        memoryEpoch: null,
      });
    }
  }
  mountJourney(n);
  setTrip(window.matchMedia('(min-width: 1000px)').matches);
  paintChat();
  refresh();
}
function mountJourney(n) {
  journey = createJourney({
    root: $('journey-panel'),
    request,
    locale: () => locale,
    accountKey: session.session_id,
    getConversation: () => conversation,
    onUnauthorized: () => sessionLost(new ApiError(401, {}), n),
  });
}
function setTrip(open) {
  $('journey-pane').hidden = !open;
  $('trip-toggle').setAttribute('aria-expanded', String(open));
  if (open && loaded) journey?.refresh({ messageId: lastTripMessage });
}
$('trip-toggle').addEventListener('click', () => {
  setTrip($('journey-pane').hidden);
  if (!$('journey-pane').hidden) $('trip-close').focus();
});
$('journey-pane').addEventListener('keydown', (e) => {
  if (e.key === 'Escape') $('trip-close').click();
});
$('trip-close').addEventListener('click', () => {
  setTrip(false);
  $('trip-toggle').focus();
});
$('logout').addEventListener('click', async () => {
  if (!session) return;
  const n = generation;
  $('logout').disabled = true;
  try {
    await request('logout', { method: 'POST', body: {} });
    if (current(n)) {
      draftVault.clear();
      resetAccount({ clearActionHistory: true, purgeStorage: true });
      accountNotifications?.postMessage('session changed');
      history.replaceState(null, '', '/login');
      boot();
    }
  } catch (e) {
    if (current(n) && !sessionLost(e, n)) notify(errorText(e));
  } finally {
    $('logout').disabled = false;
  }
});
function validateTimeline(page) {
  if (
    page?.version !== 'LIO-timeline.4' ||
    !Array.isArray(page.messages) ||
    !(page.conversation_id === null || typeof page.conversation_id === 'string') ||
    !(page.next_before === null || typeof page.next_before === 'string') ||
    page.messages.some(
      (m) =>
        typeof m.message_id !== 'string' ||
        typeof m.text !== 'string' ||
        typeof m.answer !== 'string' ||
        !['sending', 'answering', 'completed', 'failed'].includes(m.status),
    )
  )
    throw new ApiError(502, {});
  return page;
}
function noteFor(record) {
  const state = record.rich?.trip_receipt || record.trip_receipt;
  if (!state) return '';
  if (state.status === 'saved') return state.undo?.state === 'undone' ? 'tripUndo' : 'tripSaved';
  return state.status === 'not_saved' ? 'tripNotSaved' : 'tripUnknown';
}
function renderSources(reply, sources) {
  if (!Array.isArray(sources) || !sources.length) return;
  const group = node('div', 'sources');
  group.append(node('span', 'muted', t('source')));
  for (const source of sources) {
    if (!source?.title) continue;
    if (!permitsText(source.title)) continue;
    const address = publicSource(source.url);
    if (source.url && !address) continue;
    if (!address) {
      group.append(node('span', '', source.title));
      continue;
    }
    const link = node('a', '', source.title);
    link.href = address;
    link.rel = 'noopener noreferrer';
    link.target = '_blank';
    group.append(link);
  }
  reply.append(group);
}
function renderInteractive(reply, m) {
  for (const segment of m.segments || []) reply.append(node('div', 'answer', segment.text));
  const selections = [];
  for (const group of m.question_groups || []) {
    if (
      !permitsText(group.question) ||
      !group.options.every((opt) => permitsText(opt.display_text) && permitsText(opt.send_text))
    )
      continue;
    const box = node('fieldset', 'questions');
    box.append(node('legend', '', group.question));
    for (const opt of group.options) {
      const label = node('label', 'choice');
      const input = node('input');
      input.type = group.multiple ? 'checkbox' : 'radio';
      input.name = group.factor_key;
      input.value = opt.send_text;
      label.append(input, document.createTextNode(opt.display_text));
      box.append(label);
      selections.push(input);
    }
    reply.append(box);
  }
  if (selections.length) {
    const sendChoice = button(
      t('confirmSelection'),
      () => {
        const selected = selections.filter((i) => i.checked).map((i) => i.value);
        if (selected.length) void sendText(selected.join('\n'));
      },
      'quiet',
    );
    sendChoice.disabled = true;
    for (const input of selections)
      input.addEventListener('change', () => {
        sendChoice.disabled = !selections.some((i) => i.checked);
      });
    reply.append(sendChoice);
  }
  for (const notice of m.notices || []) reply.append(node('p', '', notice.text));
  if (m.exits?.length) {
    const actions = node('div', 'sources');
    for (const exit of m.exits.filter((opt) => permitsText(opt.display_text) && permitsText(opt.send_text)))
      actions.append(button(exit.display_text, () => sendText(exit.send_text), 'quiet'));
    reply.append(actions);
  }
}
function canCompose() {
  return (
    !!session &&
    loaded &&
    !pageBusy &&
    !sending &&
    !pending &&
    !readError &&
    !focusController.archives.isViewingReadOnly &&
    !thread.some((m) => m.status === 'sending' || m.status === 'answering')
  );
}
let rendered = '';
function paintChat(force = false) {
  if (!session) {
    rendered = '';
    return;
  }
  const chosen = selectedChat && directory.find((c) => c.conversation_id === selectedChat);
  $('thread-name').textContent = selectedChat
    ? t('chatLabel') + (chosen ? ' ' + chosen.list_sequence : '')
    : t('defaultChat');
  const open = canCompose(),
    rows = thread;
  const mark = JSON.stringify([locale, rows, open, pending?.id, pending?.text]);
  if (force || mark !== rendered) {
    rendered = mark;
    const scroll = $('scroll');
    const nearBottom =
      scroll.scrollHeight - scroll.clientHeight - scroll.scrollTop < 100 ||
      $('turns').childElementCount === 0;
    const list = document.createDocumentFragment();
    for (const [idx, m] of rows.entries()) {
      const turn = node('article', 'turn');
      turn.append(node('div', 'user-words', m.text));
      const reply = node('div', 'reply');
      reply.append(node('span', 'speaker', 'Lio'));
      if (!permitsText(m.answer)) reply.append(node('span', 'turn-error', t('failed')));
      else if (
        open &&
        idx === rows.length - 1 &&
        m.status === 'completed' &&
        (m.exits?.length || m.question_groups?.length)
      )
        renderInteractive(reply, m);
      else if (m.answer) reply.append(node('div', 'answer', m.answer));
      if (m.status === 'failed')
        reply.append(node('span', 'turn-error', t(m.failure === 'quota' ? 'quota' : 'failed')));
      if (m.status === 'sending' || m.status === 'answering')
        reply.append(
          node(
            'span',
            'transient',
            m.progress?.text && permitsText(m.progress.text) ? m.progress.text : t('waiting'),
          ),
        );
      renderSources(reply, m.sources);
      if (noteFor(m)) reply.append(node('span', 'receipt', t(noteFor(m))));
      turn.append(reply);
      list.append(turn);
    }
    if (pending?.text && !rows.some((m) => m.message_id === pending.id)) {
      const waiting = node('article', 'turn pending-turn');
      waiting.append(
        node('div', 'user-words', pending.text),
        node('span', 'pending-state', t(uncertain ? 'uncertain' : 'sending')),
      );
      list.append(waiting);
    }
    $('turns').replaceChildren(list);
    $('starters').replaceChildren(
      ...Object.entries(t('starters')).map(([trip, [city, prompt]]) => {
        const suggestion = button(
          '',
          () => {
            if (!canCompose()) return;
            const cityKey = STARTER_CITY_KEYS[trip];
            if (cityKey) {
              focusController.transitionFocus({
                episodeId: 'ep-starter-' + trip,
                journeyId: null,
                mode: 'preview',
                legs: [{ leg_no: 1, city_key: cityKey }],
                memoryEpoch: null,
              });
            }
            $('message').value = prompt;
            $('message').focus();
            syncCompose();
          },
          'starter',
        );
        suggestion.dataset.trip = trip;
        suggestion.append(node('strong', '', city), node('span', '', prompt));
        return suggestion;
      }),
    );
    if (nearBottom) scroll.scrollTop = rows.length || pending ? scroll.scrollHeight : 0;
  }
  $('empty').hidden = !loaded || !!thread.length || !!pending || !!readError;
  $('older').hidden = !cursor;
  $('older').disabled = pageBusy || historyBusy || sending || Boolean(pending);
  $('chat-status').textContent = readError
    ? t(readError)
    : uncertain
      ? t('uncertain') + ' ' + (statusKey === 'mismatch' ? t(statusKey) : pending?.raw ? '' : t('reenter'))
      : statusKey
        ? t(statusKey)
        : '';
  $('replay').hidden = !pending || replayCandidate !== pending || sending || historyBusy;
  $('replay').textContent = t('resend');
  $('reconnect').hidden = !(readError || uncertain);
  $('reconnect').disabled = sending || historyBusy;
  syncCompose();
}
function syncCompose() {
  const draft = $('message').value;
  $('send').disabled = !canCompose() || !draft.trim();
  if ($('empty').hidden) return;
  const edited = draft && !Object.values(t('starters')).some(([, prompt]) => draft === prompt);
  for (const starter of $('starters').children) starter.disabled = Boolean(edited);
}
$('message').addEventListener('input', syncCompose);
function schedule(ms) {
  clearTimeout(timer);
  if (session && !document.hidden && !readError && !uncertain) timer = setTimeout(refresh, ms);
}
async function refresh() {
  clearTimeout(timer);
  if (!session || historyBusy || sending || pageBusy || document.hidden) return;
  const n = generation,
    seq = ++requestSerial;
  historyBusy = true;
  // A previous empty lookup cannot authorize replay after a failed fresh read.
  replayCandidate = null;
  readError = null;
  if (!loaded) statusKey = 'refreshing';
  paintChat();
  try {
    const page = validateTimeline(await request('timeline', { query: { conversation_id: selectedChat } }));
    if (!current(n) || seq !== requestSerial) return;
    if (selectedChat && page.conversation_id !== selectedChat) throw new ApiError(409, {});
    if (!selectedChat && page.conversation_id) defaultChat = page.conversation_id;
    const priorConversation = conversation;
    conversation = page.conversation_id;
    if (!loaded || priorConversation !== conversation) {
      thread = page.messages;
      cursor = page.next_before;
    } else {
      const overlap = page.messages.length
        ? thread.findIndex((m) => m.message_id === page.messages[0].message_id)
        : -1;
      if (overlap < 0) {
        thread = page.messages;
        cursor = page.next_before;
      } else thread = thread.slice(0, overlap).concat(page.messages);
    }
    if (pending && thread.some((m) => m.message_id === pending.id)) stopPending();
    if (pending) {
      const original = pending;
      const result = await request('lookup', {
        query: { message_id: original.id, input_sha256: original.digest },
      });
      if (!current(n) || seq !== requestSerial || pending !== original) return;
      if (result.version !== 'LIO-message-lookup.4' || !('receipt' in result)) throw new ApiError(502, {});
      if (
        result.receipt?.message_id === original.id &&
        result.receipt.version === 'LIO-message-receipt.4' &&
        typeof result.receipt.conversation_id === 'string' &&
        /^lio-dialogue-[a-f0-9]{32}$/.test(result.receipt.conversation_id) &&
        (!original.cid || result.receipt.conversation_id === original.cid) &&
        (!conversation || result.receipt.conversation_id === conversation)
      ) {
        // The matching receipt resolves acceptance even when the latest page
        // no longer contains this message. Its answer may still be in progress.
        stopPending();
        statusKey = 'confirmedOriginal';
      } else if (result.receipt === null) {
        uncertain = true;
        replayCandidate = original;
        statusKey = '';
      } else throw new ApiError(502, {});
    } else {
      uncertain = false;
      statusKey = '';
    }
    const latest = thread.findLast((m) => m.status === 'completed')?.message_id || null;
    const changed = !loaded || priorConversation !== conversation || latest !== lastTripMessage;
    lastTripMessage = latest;
    loaded = true;
    if (changed && !$('journey-pane').hidden) journey?.refresh({ messageId: latest });
    schedule(
      pending || thread.some((m) => m.status === 'sending' || m.status === 'answering') ? 1600 : 14000,
    );
  } catch (err) {
    if (current(n) && seq === requestSerial && !sessionLost(err, n)) {
      readError = errorText(err);
      statusKey = '';
    }
  } finally {
    if (current(n) && seq === requestSerial) {
      historyBusy = false;
      paintChat();
    }
  }
}
async function loadOlder() {
  if (!session || !cursor || pageBusy || historyBusy || pending || sending) return;
  const n = generation,
    old = cursor;
  pageBusy = true;
  clearTimeout(timer);
  paintChat();
  try {
    const page = validateTimeline(
      await request('timeline', { query: { before: old, conversation_id: selectedChat } }),
    );
    if (!current(n) || old !== cursor) return;
    if (page.conversation_id !== conversation) throw new ApiError(409, {});
    const ids = new Set(thread.map((m) => m.message_id));
    const scroll = $('scroll'),
      height = scroll.scrollHeight;
    thread = page.messages.filter((m) => !ids.has(m.message_id)).concat(thread);
    cursor = page.next_before;
    paintChat();
    scroll.scrollTop += scroll.scrollHeight - height;
    schedule(14000);
  } catch (e) {
    if (current(n) && !sessionLost(e, n)) readError = errorText(e);
  } finally {
    if (current(n)) {
      pageBusy = false;
      paintChat();
    }
  }
}
$('older').addEventListener('click', loadOlder);
$('reconnect').addEventListener('click', refresh);
async function sendText(text) {
  if (!canCompose() || !text.trim()) return;
  if (new TextEncoder().encode(text).length > 12000 || text.includes('\u0000')) {
    statusKey = 'textLimit';
    paintChat();
    return;
  }
  const n = generation;
  sending = true;
  clearTimeout(timer);
  ++requestSerial;
  historyBusy = false;
  statusKey = 'sending';
  paintChat();
  let submitted = false;
  try {
    const id = 'web-' + crypto.randomUUID();
    const wireLocale = toLegacyWireLocale(locale);
    const raw = sendBytes(id, text, wireLocale, selectedChat);
    const digest = await digestOf(raw);
    if (!current(n)) return;
    sessionStorage.setItem(pendingKey(), JSON.stringify({ id, digest, locale: wireLocale, cid: selectedChat }));
    pending = { id, digest, text, raw, locale: wireLocale, cid: selectedChat };
    $('message').value = '';
    paintChat();
    submitted = true;
    const receipt = await request('send', { method: 'POST', body: raw });
    if (!current(n)) return;
    if (!validateMessageReceipt(receipt, id, selectedChat))
      throw new ApiError(502, {});
    statusKey = 'waiting';
  } catch (e) {
    if (!current(n)) return;
    if (sessionLost(e, n, { draftText: text })) return;
    if (!submitted) {
      readError = 'storage';
    } else if (
      [400, 403, 413, 415, 429].includes(e.status) ||
      (e.status === 503 && e.data?.failure === 'busy')
    ) {
      stopPending();
      $('message').value = text;
      statusKey = errorText(e);
    } else {
      uncertain = true;
      statusKey = '';
    }
  } finally {
    if (current(n)) {
      sending = false;
      paintChat();
      if (pending) refresh();
      else schedule(14000);
    }
  }
}
function sendBytes(id, text, language, cid) {
  return JSON.stringify({
    version: 'LIO-message.4',
    message_id: id,
    text,
    locale: toLegacyWireLocale(language),
    ...(cid ? { conversation_id: cid } : {}),
  });
}

// SSE v2 turn consumer hooked to same-origin /api/chat?op=v2-turns|v2-events|v2-snapshot.
// Enforces monotonic cursor dedup, empty tombstones, redacted receipts, 410 snapshot fallback,
// per-view anti-hijack revision guard (re-checked live per streamed chunk), logout AbortController,
// strict same-session renewal (never silently switches accounts on 409 stale_session), and
// performance.now() T_useful tracking.
async function streamV2Turn({ inputRef, requestId, actionId = null, expectedJourneyVersion = null, onEvent = null }) {
  if (!session) throw new ApiError(401, {});
  const n = generation;
  const metrics = new TurnMetricsTracker();
  const sentMono = metrics.markSent();
  const turnBody = focusController.buildTurnCreatePayload({
    requestId: requestId || 'req-' + crypto.randomUUID(),
    inputRef,
    locale,
    actionId,
    expectedJourneyVersion,
    clientSentMonoMs: sentMono,
  });
  const created = await request('v2-turns', { method: 'POST', body: turnBody });
  if (!current(n)) return null;

  const decision = focusController.applyIncomingResponse({
    turnId: created.turn_id,
    deviceAlias: turnBody.view.device_alias,
    viewId: turnBody.view.view_id,
    revision: turnBody.view.revision,
    originEpisodeId: created.episode_id,
    serverFocusApplied: created.focus_applied,
  });

  const reconciler = new CursorStreamReconciler({
    locale,
    initialMemoryEpoch: created.memory_epoch,
  });
  const streamCtrl = new AbortController();
  inflight.add(streamCtrl);
  try {
    const result = await sseClient.consumeTurn({
      turnId: created.turn_id,
      initialMemoryEpoch: created.memory_epoch,
      reconciler,
      metrics,
      signal: streamCtrl.signal,
      buildEventsUrl: (tid, afterSeq) =>
        `/api/chat?op=v2-events&turn_id=${encodeURIComponent(tid)}&after_seq=${afterSeq}`,
      buildSnapshotUrl: (tid) => `/api/chat?op=v2-snapshot&turn_id=${encodeURIComponent(tid)}`,
      getHeaders: () => (session ? { 'X-Chat-Session': session.session_id } : {}),
      onEvent: (ev, rec, met) => {
        if (!current(n)) return;
        // Dynamically re-check view generation on EVERY streamed chunk so switching focus mid-stream
        // routes late chunks to the origin task instead of hijacking the new active focus (Case #06).
        const stillActive =
          focusController.viewId === turnBody.view.view_id &&
          focusController.activeRevision === turnBody.view.revision;
        const liveDecision = stillActive
          ? decision
          : focusController.applyIncomingResponse({
              turnId: created.turn_id,
              deviceAlias: turnBody.view.device_alias,
              viewId: turnBody.view.view_id,
              revision: turnBody.view.revision,
              originEpisodeId: created.episode_id,
              payload: ev.payload,
            });
        onEvent?.(ev, rec, met, liveDecision);
      },
      onAuthRefresh: async (statusCode, errBody) => {
        if (!current(n) || !session) return false;
        // 409 stale_session MUST NEVER silently overwrite session; force full account reset & abort.
        if (statusCode === 409 && errBody?.error === 'stale_session') {
          sessionLost({ status: 409, data: { error: 'stale_session' } }, n);
          return false;
        }
        if (statusCode === 401) {
          const priorSessionId = session.session_id;
          try {
            const renewed = await request('renew', { method: 'POST', body: {} });
            if (current(n) && renewed?.authenticated && renewed.session_id === priorSessionId) {
              session = renewed;
              return true;
            }
          } catch {
            /* fall through to sessionLost */
          }
          sessionLost({ status: 401 }, n);
          return false;
        }
        return false;
      },
    });
    return { created, decision, ...result };
  } catch (err) {
    if (current(n) && isAuthRevocationError(err)) {
      sessionLost(err, n);
      return null;
    }
    throw err;
  } finally {
    inflight.delete(streamCtrl);
  }
}
void streamV2Turn;
async function digestOf(raw) {
  const bytes = new Uint8Array(await crypto.subtle.digest('SHA-256', new TextEncoder().encode(raw)));
  return Array.from(bytes, (b) => b.toString(16).padStart(2, '0')).join('');
}
$('replay').addEventListener('click', async () => {
  if (!pending || replayCandidate !== pending || sending || historyBusy) return;
  const original = pending,
    n = generation;
  const raw = original.raw ?? sendBytes(original.id, $('message').value, original.locale, original.cid);
  sending = true;
  paintChat();
  try {
    if ((await digestOf(raw)) !== original.digest) {
      if (current(n)) statusKey = 'mismatch';
      return;
    }
    if (!current(n) || pending !== original || replayCandidate !== original) return;
    replayCandidate = null;
    uncertain = false;
    statusKey = 'sending';
    paintChat();
    const receipt = await request('send', { method: 'POST', body: raw });
    if (!current(n)) return;
    if (!validateMessageReceipt(receipt, original.id, original.cid))
      throw new ApiError(502, {});
    $('message').value = '';
    statusKey = 'waiting';
  } catch (err) {
    if (!current(n)) return;
    const replayText = original.text ?? $('message').value;
    if (sessionLost(err, n, { draftText: replayText })) return;
    if (
      [400, 403, 413, 415, 429].includes(err.status) ||
      (err.status === 503 && err.data?.failure === 'busy')
    ) {
      stopPending();
      $('message').value = replayText;
      statusKey = errorText(err);
    } else {
      uncertain = true;
    }
  } finally {
    if (current(n)) {
      sending = false;
      paintChat();
      if (statusKey !== 'mismatch') refresh();
    }
  }
});
$('compose').addEventListener('submit', (e) => {
  e.preventDefault();
  sendText($('message').value);
});
$('message').addEventListener('keydown', (e) => {
  if (
    e.key === 'Enter' &&
    !e.shiftKey &&
    !e.isComposing &&
    e.keyCode !== 229 &&
    !window.matchMedia('(pointer: coarse)').matches
  ) {
    e.preventDefault();
    if (!$('send').disabled) $('compose').requestSubmit();
  }
});
let selectedChat = null,
  defaultChat = null,
  directory = [],
  listCursor = null,
  directoryBusy = false,
  directoryError = false,
  listSerial = 0;
const selectionKey = () => 'g2c-web-chat:' + session.session_id;
function canSwitchChat() {
  return !!session && !sending && !pending && !pageBusy && journey?.canSwitchConversation() !== false;
}
function selectChat(id) {
  if (id !== selectedChat && $('message').value.trim()) {
    $('list-status').textContent = t('switchDraft');
    return;
  }
  if (!canSwitchChat()) {
    $('list-status').textContent = t('finishFirst');
    return;
  }
  if (id !== selectedChat) {
    try {
      if (id) sessionStorage.setItem(selectionKey(), id);
      else sessionStorage.removeItem(selectionKey());
    } catch {
      $('list-status').textContent = t('storage');
      return;
    }
    // Invalidate late timeline / itinerary reads and short-lived handles before showing the new conversation.
    ++requestSerial;
    historyBusy = false;
    clearTimeout(timer);
    focusController.menuHandles.onJourneySwitch();
    focusController.archives.closeReadOnly();
    focusBarUI.render();
    journey?.destroy();
    selectedChat = id;
    conversation = null;
    loaded = false;
    cursor = null;
    thread = [];
    lastTripMessage = null;
    readError = null;
    statusKey = 'refreshing';
    $('message').value = '';
    $('turns').replaceChildren();
    $('journey-panel').replaceChildren();
    rendered = '';
    mountJourney(generation);
    paintChat();
    refresh();
  }
  $('chat-picker').close();
}
function paintDirectory() {
  const opts = $('chat-choices');
  opts.replaceChildren();
  const first = button(t('defaultChat'), () => selectChat(null), 'quiet');
  first.setAttribute('aria-pressed', String(!selectedChat));
  opts.append(first);
  for (const c of directory) {
    if (c.conversation_id === defaultChat) continue;
    const opt = button(
      t('chatLabel') + ' ' + c.list_sequence,
      () => selectChat(c.conversation_id),
      'quiet',
    );
    opt.setAttribute('aria-pressed', String(c.conversation_id === selectedChat));
    opts.append(opt);
  }
  $('list-status').textContent =
    t(
      directoryBusy
        ? 'loading'
        : directoryError
          ? 'listFailed'
          : !canSwitchChat()
            ? 'finishFirst'
            : opts.childElementCount === 1 && !listCursor
              ? 'noOther'
              : '',
    ) || '';
  $('list-more').hidden = directoryBusy || !(listCursor || directoryError);
  $('list-more').textContent = t(directoryError ? 'reconnect' : 'nextChats');
}
async function listChats(reset) {
  if (!session) return;
  const n = generation,
    seq = ++listSerial;
  if (reset) {
    directory = [];
    listCursor = null;
  }
  directoryBusy = true;
  directoryError = false;
  paintDirectory();
  try {
    const page = await request('conversations', { query: { cursor: listCursor } });
    if (!current(n) || seq !== listSerial) return;
    const known = new Set(directory.map((c) => c.conversation_id));
    directory.push(...page.conversations.filter((c) => !known.has(c.conversation_id)));
    listCursor = page.next_cursor;
  } catch (err) {
    if (current(n) && seq === listSerial && !sessionLost(err, n)) directoryError = true;
  } finally {
    if (current(n) && seq === listSerial) {
      directoryBusy = false;
      paintDirectory();
    }
  }
}
$('chats-open').addEventListener('click', () => {
  $('chat-picker').showModal();
  listChats(true);
});
$('chats-close').addEventListener('click', () => {
  $('chat-picker').close();
});
$('list-more').addEventListener('click', () => listChats(directoryError));
function applyLanguage() {
  document.documentElement.lang = HTML_LANG_MAP[locale] || 'en';
  document.title = t('welcome') + ' · Go2China';
  $('language').value = locale;
  $('previous-photo').setAttribute('aria-label', t('previousPhoto'));
  $('next-photo').setAttribute('aria-label', t('nextPhoto'));
  $('destination-name').textContent = t(destinations[photo]);
  document.querySelectorAll('[data-copy]').forEach((e) => {
    e.textContent = t(e.dataset.copy);
  });
  if ($('emergency-open-label')) $('emergency-open-label').textContent = v4t(locale, 'emergencyBtn');
  if ($('showcard-open-label')) $('showcard-open-label').textContent = v4t(locale, 'showCardBtn');
  if ($('account-delete-open-label')) {
    $('account-delete-open-label').textContent = (locale === 'zh' ? CLEANUP_COPY.zh : CLEANUP_COPY.en).button;
  }
  $('message').placeholder = t('placeholder');
  $('send').setAttribute('aria-label', t('send'));
  $('send').title = t('send');
  notify();
  paintAuth();
  paintChat(true);
  journey?.render();
  focusBarUI.render();
  showCard.render();
  emergencyCard.render();
  accountCleanup.render();
}
$('language').addEventListener('change', () => {
  locale = resolveLocale($('language').value);
  try {
    localStorage.setItem('g2c-lang', locale);
  } catch {
    /* Preference optional. */
  }
  applyLanguage();
});
document.addEventListener('visibilitychange', () => {
  if (document.hidden) {
    clearTimeout(timer);
    return;
  }
  if (session) refresh();
});
const accountNotifications =
  typeof BroadcastChannel === 'function' ? new BroadcastChannel('g2c-account-events') : null;
if (accountNotifications)
  accountNotifications.onmessage = () => {
    draftVault.clear();
    resetAccount({ clearActionHistory: true, purgeStorage: true });
    boot();
  };
window.addEventListener('pageshow', (e) => {
  if (e.persisted) {
    resetAccount({ clearActionHistory: true });
    boot();
  }
});
window.addEventListener('online', () => {
  if (session) refresh();
});
applyLanguage();
boot();
