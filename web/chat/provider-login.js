import { linkStorage } from './providers.js';

const params = new URLSearchParams(location.search);
const provider = params.get('method');
const zh = params.get('lang') === 'zh';
const say = (en, cn) => (zh ? cn : en);
const notice = document.querySelector('#notice');
const choose = document.querySelector('#choose');
document.documentElement.lang = zh ? 'zh-CN' : 'en';
document.querySelector('#heading').textContent = say('Sign in to Ask Lio', '登录问 Lio');
document.querySelector('#back').textContent = say('Back to sign in', '返回登录');
notice.textContent = say('Preparing secure sign-in…', '正在准备安全登录…');

async function exchange(op, body) {
  const response = await fetch(`/api/chat?op=${op}`, {
    method: 'POST',
    credentials: 'same-origin',
    cache: 'no-store',
    redirect: 'error',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });
  const data = await response.json();
  if (response.ok) return data;
  const failure = new Error('Sign-in unavailable');
  failure.status = response.status;
  failure.data = data;
  throw failure;
}
function loadSDK(src) {
  return new Promise((resolve, reject) => {
    const script = document.createElement('script');
    script.src = src;
    script.async = true;
    script.onload = resolve;
    script.onerror = reject;
    document.head.append(script);
  });
}
function fail() {
  choose.replaceChildren();
  notice.textContent = say(
    'Sign-in could not be completed. Return to sign in and try again.',
    '未能完成登录。请返回登录页再试。',
  );
}
async function start() {
  if (provider !== 'apple' && provider !== 'google') throw new Error('Unknown provider');
  const { state, nonce_hash, client_id } = await exchange('nonce', { method: provider });
  if (!state || !nonce_hash || !client_id) throw new Error('Missing sign-in challenge');
  let submitted = false;
  async function finish(identityToken) {
    if (submitted) return;
    submitted = true;
    choose.replaceChildren();
    notice.textContent = say('Finishing sign-in…', '正在完成登录…');
    try {
      if (!identityToken) throw new Error('Missing identity token');
      const grant = await exchange('provider', { method: provider, state, id_token: identityToken });
      if (!grant.authenticated || !grant.session_id) throw new Error('No session');
      if (typeof BroadcastChannel === 'function') {
        const channel = new BroadcastChannel('g2c-account-events');
        channel.postMessage('session changed');
        channel.close();
      }
      location.replace('/chat');
    } catch (err) {
      const challenge = err.data;
      if (err.status === 409 && challenge?.challenge_id && challenge.expires_at) {
        try {
          sessionStorage.setItem(
            linkStorage,
            JSON.stringify({ challenge_id: challenge.challenge_id, expires_at: challenge.expires_at }),
          );
          location.replace('/login');
          return;
        } catch {
          /* Back to the existing login if the browser cannot complete account linking. */
        }
      }
      fail();
    }
  }
  if (provider === 'apple') {
    await loadSDK('https://appleid.cdn-apple.com/appleauth/static/jsapi/appleid/1/en_US/appleid.auth.js');
    AppleID.auth.init({
      clientId: client_id,
      scope: 'email',
      redirectURI: location.origin + '/chat/provider-login',
      state,
      nonce: nonce_hash,
      usePopup: true,
    });
    const button = document.createElement('button');
    button.className = 'apple';
    button.type = 'button';
    button.textContent = say('Continue with Apple', '使用 Apple 登录');
    button.onclick = async () => {
      button.disabled = true;
      try {
        const result = await AppleID.auth.signIn();
        if (result.authorization?.state !== state) throw new Error('State mismatch');
        await finish(result.authorization.id_token);
      } catch {
        fail();
      }
    };
    choose.append(button);
  } else {
    await loadSDK('https://accounts.google.com/gsi/client');
    google.accounts.id.initialize({
      client_id,
      nonce: nonce_hash,
      ux_mode: 'popup',
      auto_select: false,
      callback: (r) => finish(r.credential),
    });
    google.accounts.id.renderButton(choose, {
      theme: 'outline',
      size: 'large',
      text: 'continue_with',
      locale: zh ? 'zh_CN' : 'en',
    });
  }
  notice.textContent = say('Continue to your G2C account.', '继续登录你的 G2C 账号。');
}
start().catch(fail);
