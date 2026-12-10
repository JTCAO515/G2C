import { createJourney } from '/chat/journey.js';
import { mountProviders } from '/chat/providers.js';
import { permitsText, publicSource } from '/chat/public-display.js';

const copy = {
  en: {
    welcome: 'Ask Lio',
    lede: 'Ask about China, plan your days and pick up your trip across devices.',
    huangshan: 'Huangshan, Anhui',
    loginTitle: 'Sign in to Ask Lio',
    loginIntro: 'Use the same account you use in the G2C app.',
    createTitle: 'Create an account',
    createIntro: 'Sign up with your email to use G2C on the web and in the app.',
    resetTitle: 'Reset your password',
    resetIntro: 'Enter your account email to request a verification code.',
    checkTitle: 'Check your email',
    checkIntro: 'If the address is eligible, a six-digit code will arrive. Enter it here to continue.',
    linkTitle: 'Verify your account',
    linkIntro: 'Enter the code sent to your verified email to link this sign-in method.',
    email: 'Email',
    password: 'Password',
    newPassword: 'New password',
    emailCode: 'Email verification code',
    signIn: 'Sign in',
    next: 'Continue',
    sendCode: 'Request email code',
    savePass: 'Set password and sign in',
    create: 'Create an account',
    forgot: 'Forgot password?',
    back: 'Back to sign in',
    emailSignIn: 'Sign in with an email code',
    passSignIn: 'Sign in with a password',
    linking: 'Verify and sign in',
    loading: 'Connecting to G2C…',
    noMethods: 'Sign-in is currently unavailable. Please check again later.',
    offline: 'We couldn’t reach G2C. Check your connection and try again.',
    responseError: 'G2C returned an unreadable response. Check again.',
    busy: 'G2C is busy. Please try again shortly.',
    denied: 'The sign-in details were not accepted.',
    notOpen: 'This account does not have access yet.',
    quota: 'Your question allowance has been reached.',
    invalid: 'Please check your input.',
    passRule: 'Choose a stronger password, 8–128 characters, different from your email.',
    sessionEnd: 'Your session ended or changed. Sign in again to continue.',
    disabled: 'Web chat is not available in this environment.',
    logout: 'Sign out',
    chatList: 'App chats',
    defaultChat: 'First conversation',
    switchDraft: 'Send or clear your draft before switching chats.',
    chatLabel: 'Conversation',
    nextChats: 'Load more conversations',
    noOther: 'No other conversations in this list.',
    listFailed: 'The chat list is unavailable. You can still use your first conversation.',
    finishFirst: 'Wait for your current question or trip change to finish before switching conversations.',
    privacy: 'Privacy',
    processing:
      'Web sign-in requests, chat messages and replies pass through go2china.space’s Vercel function in Hong Kong to and from the G2C Hong Kong API.',
    credits: 'Photo credits',
    question: 'Where are you heading?',
    suggestIntro: 'Start with a question or tell Lio what you’re planning.',
    questionLabel: 'Your message',
    placeholder: 'Ask about your trip…',
    demoNote:
      'Use fictional trip details for this preview. Choose App chats to continue an existing conversation.',
    send: 'Send',
    trip: 'Your trip',
    close: 'Close',
    older: 'Earlier messages',
    reconnect: 'Check again',
    uncertain: 'Your question may have reached G2C. Check its original status before sending again.',
    sending: 'Sending your question…',
    waiting: 'Lio is working on your reply…',
    refreshing: 'Loading your conversation…',
    failed: 'Lio couldn’t finish this answer.',
    textLimit: 'Your question is too long. Please shorten it.',
    storage:
      'This browser cannot keep the request reference needed to recover a send. Enable session storage and try again.',
    changed: 'The conversation changed. Refresh before continuing.',
    source: 'Sources',
    tripSaved: 'Trip saved',
    tripUndo: 'Trip change undone',
    tripUnknown: 'Trip save not confirmed',
    tripNotSaved: 'Trip was not saved',
    confirmSelection: 'Send selections',
    resend: 'Resend the original question',
    confirmedOriginal: 'G2C received your question. You can continue or look through earlier messages.',
    reenter: 'Enter the original question exactly to resend it.',
    mismatch: 'This text differs from the original question. Check the wording before retrying.',
    starters: [
      'How do I take the high-speed train to Hangzhou?',
      'Plan three days in Shanghai with less walking.',
    ],
  },
  zh: {
    welcome: '问 Lio',
    lede: '问在华旅行的问题，安排每天的路线，在网页和手机上接着聊。',
    huangshan: '安徽 · 黄山',
    loginTitle: '登录后，问 Lio',
    loginIntro: '请使用与你的 G2C App 相同的账号。',
    createTitle: '注册账号',
    createIntro: '用邮箱注册，即可在网页和 App 使用同一账号。',
    resetTitle: '重设密码',
    resetIntro: '输入账号邮箱，获取验证码。',
    checkTitle: '查看你的邮箱',
    checkIntro: '如果此邮箱可用，你将收到六位验证码。输入验证码后继续。',
    linkTitle: '验证账号',
    linkIntro: '请输入发送到已验证邮箱的验证码，关联此登录方式。',
    email: '邮箱',
    password: '密码',
    newPassword: '新密码',
    emailCode: '邮箱验证码',
    signIn: '登录',
    next: '继续',
    sendCode: '获取邮箱验证码',
    savePass: '设置密码并登录',
    create: '注册账号',
    forgot: '忘记密码？',
    back: '返回登录',
    emailSignIn: '用邮箱验证码登录',
    passSignIn: '用密码登录',
    linking: '验证并登录',
    loading: '正在连接 G2C…',
    noMethods: '当前暂时无法登录，请稍后重新检查。',
    offline: '暂时无法连接 G2C，请检查网络后重试。',
    responseError: '暂时无法读取服务端返回的数据，请重新检查。',
    busy: '服务正忙，请稍后再试。',
    denied: '登录信息未通过验证。',
    notOpen: '该账号暂未开放访问。',
    quota: '今天的提问额度已用完。',
    invalid: '请检查填写的内容。',
    passRule: '请使用 8 至 128 个字符的较强密码，且不能与邮箱相同。',
    sessionEnd: '登录已失效或账号已切换，请重新登录。',
    disabled: '当前环境尚未开放网页聊天。',
    logout: '退出账号',
    chatList: 'App 对话',
    defaultChat: '最早的对话',
    switchDraft: '请先发送或清空输入框里的草稿，再切换对话。',
    chatLabel: '对话',
    nextChats: '查看更多对话',
    noOther: '当前列表中没有其他对话。',
    listFailed: '暂时无法读取对话目录，仍可使用最早的对话。',
    finishFirst: '请先核对当前问题或行程修改的结果，再切换对话。',
    privacy: '隐私政策',
    processing:
      '网页登录请求、聊天消息和回复通过 go2china.space 在 Vercel 香港区的函数与 G2C 香港 API 传输。',
    credits: '图片署名',
    question: '这次准备去哪儿？',
    suggestIntro: '先问一个问题，或者告诉 Lio 你的旅行想法。',
    questionLabel: '你的消息',
    placeholder: '问问关于行程的事…',
    demoNote: '本次体验请使用虚构的旅行信息。打开「App 对话」即可继续已有对话。',
    send: '发送',
    trip: '这趟出行',
    close: '关闭',
    older: '查看更早消息',
    reconnect: '重新检查',
    uncertain: '问题可能已经送达，请先核对原请求。',
    sending: '正在发送问题…',
    waiting: 'Lio 正在准备回复…',
    refreshing: '正在读取对话…',
    failed: '这条回答未能完成。',
    textLimit: '问题太长了，请缩短后发送。',
    storage: '浏览器无法保存核对发送结果所需的编号。请允许会话存储后再试。',
    changed: '对话内容已变化，请刷新后继续。',
    source: '来源',
    tripSaved: '行程已保存',
    tripUndo: '行程修改已撤销',
    tripUnknown: '尚未确认行程是否保存',
    tripNotSaved: '行程未保存',
    confirmSelection: '发送所选回答',
    resend: '重新发送原问题',
    confirmedOriginal: 'G2C 已收到这个问题。你可以继续提问，或查看更早的消息。',
    reenter: '如需再次发送，请在输入框中填入原问题，文字必须完全一致。',
    mismatch: '输入的文字与原问题不同，请核对后再试。',
    starters: ['从上海坐高铁去杭州，应该怎么安排？', '帮我安排上海三天，尽量少走路。'],
  },
};
const $ = (id) => document.getElementById(id);
const node = (tag, cls, value) => {
  const el = document.createElement(tag);
  if (cls) el.className = cls;
  if (value !== undefined) el.textContent = value;
  return el;
};
let locale = navigator.language.toLowerCase().startsWith('zh') ? 'zh' : 'en';
try {
  const saved = localStorage.getItem('g2c-lang');
  if (saved === 'en' || saved === 'zh') locale = saved;
} catch {
  /* Language preference is optional. */
}
const t = (key) => copy[locale][key];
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
  generation = 0,
  methods = [],
  providers = {},
  providerCleanup;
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
  if (!publicOps.has(op)) {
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
  $('notice').hidden = !key;
  $('notice').textContent = key ? t(key) : '';
}
function sessionLost(err, n) {
  if (!current(n) || !(err?.status === 401 || err?.data?.error === 'stale_session')) return false;
  resetAccount();
  notify('sessionEnd');
  // A still-unexpired browser cookie can outlive its server grant. Go directly
  // to formal sign-in after a 401; a stale-tab 409 can find the new session.
  boot(err.status === 401);
  return true;
}
function resetAccount() {
  generation++;
  rendered = '';
  requestSerial++;
  clearTimeout(timer);
  for (const ctrl of inflight) ctrl.abort();
  providerCleanup?.();
  providerCleanup = null;
  journey?.destroy();
  journey = null;
  session = null;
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
  $('chat-status').textContent = '';
  $('trip-toggle').setAttribute('aria-expanded', 'false');
  $('journey-pane').hidden = true;
  $('desk').hidden = true;
  $('welcome').hidden = false;
  $('welcome-footer').hidden = false;
  $('logout').hidden = true;
  paintAuth();
}
function showAuthMode(next) {
  challenge = null;
  authError = null;
  $('code').value = '';
  $('password').value = '';
  mode = next;
  paintAuth();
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
    : { create: 'createTitle', reset: 'resetTitle' }[mode] || 'loginTitle';
  $('auth-title').textContent = t(titleKey);
  $('auth-intro').textContent = t(
    verify
      ? mode === 'link'
        ? 'linkIntro'
        : 'checkIntro'
      : { create: 'createIntro', reset: 'resetIntro' }[mode] || 'loginIntro',
  );
  $('auth-form').hidden = authLoading || !(credentials || verify);
  showField('email-field', credentials && !verify, 'email');
  const setup = mode === 'create' || mode === 'reset';
  showField('pass-field', (mode === 'login' && hasPass && !verify) || (verify && setup), 'password');
  $('password').autocomplete = setup ? 'new-password' : 'current-password';
  $('pass-label').textContent = t(setup ? 'newPassword' : 'password');
  showField('code-field', verify, 'code');
  $('auth-submit').disabled = authBusy;
  $('auth-submit').textContent = t(
    verify
      ? setup
        ? 'savePass'
        : mode === 'link'
          ? 'linking'
          : 'signIn'
      : mode === 'login'
        ? 'signIn'
        : 'sendCode',
  );
  $('auth-info').textContent = authLoading
    ? t('loading')
    : authError
      ? t(authError)
      : !methods.length
        ? t('noMethods')
        : '';
  const links = $('auth-links');
  links.replaceChildren();
  if (!authLoading && !authBusy) {
    if (verify || mode === 'create' || mode === 'reset' || (mode === 'mail' && hasPass))
      links.append(button(t('back'), () => showAuthMode(hasPass || !hasMail ? 'login' : 'mail')));
    else {
      if (hasPass)
        links.append(
          button(t('create'), () => showAuthMode('create')),
          button(t('forgot'), () => showAuthMode('reset')),
        );
      if (hasMail && mode !== 'mail') links.append(button(t('emailSignIn'), () => showAuthMode('mail')));
    }
    if (!methods.length) links.append(button(t('reconnect'), boot));
  }
  providerCleanup?.();
  providerCleanup = null;
  const root = $('identity-providers');
  root.replaceChildren();
  if (!authLoading && !verify && !authBusy && (mode === 'login' || mode === 'mail')) {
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
      : ['challenge', { email, language: locale }];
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
    if (current(n)) authError = errorText(err);
  } finally {
    if (current(n)) {
      authBusy = false;
      paintAuth();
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
  resetAccount();
  session = value;
  authLoading = false;
  const n = generation;
  if (location.pathname.startsWith('/login')) history.replaceState(null, '', '/chat');
  notify();
  $('welcome').hidden = true;
  $('welcome-footer').hidden = true;
  $('desk').hidden = false;
  $('logout').hidden = false;
  try {
    pending = readPending();
    const stored = pending ? pending.cid : sessionStorage.getItem(selectionKey());
    selectedChat = stored && /^lio-dialogue-[a-f0-9]{32}$/.test(stored) ? stored : null;
  } catch {
    readError = 'storage';
    paintChat();
    return;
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
$('trip-toggle').addEventListener('click', () => setTrip($('journey-pane').hidden));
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
      resetAccount();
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
      const waiting = node('article', 'turn');
      waiting.append(node('div', 'user-words', pending.text));
      list.append(waiting);
    }
    $('turns').replaceChildren(list);
    $('starters').replaceChildren(
      ...t('starters').map((label) =>
        button(
          label,
          () => {
            if (!canCompose()) return;
            $('message').value = label;
            $('message').focus();
            syncCompose();
          },
          'starter',
        ),
      ),
    );
    if (nearBottom) scroll.scrollTop = scroll.scrollHeight;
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
  $('send').disabled = !canCompose() || !$('message').value.trim();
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
    const raw = sendBytes(id, text, locale, selectedChat);
    const digest = await digestOf(raw);
    if (!current(n)) return;
    sessionStorage.setItem(pendingKey(), JSON.stringify({ id, digest, locale, cid: selectedChat }));
    pending = { id, digest, text, raw, locale, cid: selectedChat };
    $('message').value = '';
    paintChat();
    submitted = true;
    const receipt = await request('send', { method: 'POST', body: raw });
    if (!current(n)) return;
    if (receipt.version !== 'LIO-message-receipt.4' || receipt.message_id !== id)
      throw new ApiError(502, {});
    statusKey = 'waiting';
  } catch (e) {
    if (!current(n) || sessionLost(e, n)) return;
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
    locale: language,
    ...(cid ? { conversation_id: cid } : {}),
  });
}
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
    if (receipt.version !== 'LIO-message-receipt.4' || receipt.message_id !== original.id)
      throw new ApiError(502, {});
    $('message').value = '';
    statusKey = 'waiting';
  } catch (err) {
    if (current(n) && !sessionLost(err, n)) uncertain = true;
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
    // Invalidate late timeline / itinerary reads before showing the new conversation.
    ++requestSerial;
    historyBusy = false;
    clearTimeout(timer);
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
  document.documentElement.lang = locale === 'zh' ? 'zh-CN' : 'en';
  document.title = t('welcome') + ' · Go2China';
  $('language').value = locale;
  document.querySelectorAll('[data-copy]').forEach((e) => {
    e.textContent = t(e.dataset.copy);
  });
  $('message').placeholder = t('placeholder');
  $('send').setAttribute('aria-label', t('send'));
  $('send').title = t('send');
  $('notice').hidden = true;
  paintAuth();
  paintChat(true);
  journey?.render();
}
$('language').addEventListener('change', () => {
  locale = $('language').value;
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
    resetAccount();
    boot();
  };
window.addEventListener('pageshow', (e) => {
  if (e.persisted) {
    resetAccount();
    boot();
  }
});
window.addEventListener('online', () => {
  if (session) refresh();
});
applyLanguage();
boot();
