// The chat and password form never load an identity provider's Javascript.
const providerNames = { apple: 'Apple', google: 'Google' };
export const linkStorage = 'g2c.formal-link';

export function mountProviders({ root, methods, providers, locale, onLink }) {
  const chinese = locale() === 'zh';
  for (const [provider, name] of Object.entries(providerNames)) {
    const enabled = methods.includes(provider) && Boolean(providers?.[provider]?.client_id);
    const control = document.createElement(enabled ? 'a' : 'button');
    control.className = 'quiet provider-choice';
    if (enabled) {
      control.href = `/chat/provider-login?method=${provider}&lang=${chinese ? 'zh' : 'en'}`;
    } else {
      control.type = 'button';
      control.disabled = true;
    }
    control.textContent = chinese
      ? `使用 ${name} 登录${enabled ? '' : '（暂未开放）'}`
      : `Continue with ${name}${enabled ? '' : ' (unavailable)'}`;
    root.append(control);
  }
  // Only a short-lived challenge reference, never the identity token or email code.
  let link;
  try {
    const raw = sessionStorage.getItem(linkStorage);
    if (raw) {
      sessionStorage.removeItem(linkStorage);
      link = JSON.parse(raw);
    }
  } catch {
    /* Browser storage is optional for sign-in without an account-link challenge. */
  }
  if (link && /^[A-Za-z0-9_-]{22,64}$/.test(link.challenge_id) && Date.parse(link.expires_at) > Date.now()) {
    queueMicrotask(() => onLink(link));
  }
}
