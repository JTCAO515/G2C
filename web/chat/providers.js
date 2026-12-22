// The chat and password form never load an identity provider's Javascript.
const providerNames = { apple: 'Apple', google: 'Google' };
export const linkStorage = 'g2c.formal-link';

// Carry only a public destination through the same-site sign-in pages.
export function tripStarter() {
  const trips = new URLSearchParams(location.search).getAll('trip');
  return trips.length === 1 && ['hangzhou', 'shanghai', 'chengdu'].includes(trips[0]) ? trips[0] : null;
}

export function mountProviders({ root, methods, providers, locale, onLink }) {
  // Other site languages (fr/ja/ru/es/ko/ar) safely fall back to en until provider-login supports 7 languages.
  const chinese = locale() === 'zh';
  const trip = tripStarter();
  const unavailable = [];
  for (const [provider, name] of Object.entries(providerNames)) {
    if (!methods.includes(provider) || !providers?.[provider]?.client_id) {
      unavailable.push(name);
      continue;
    }
    const control = document.createElement('a');
    control.className = 'quiet provider-choice';
    control.href = `/chat/provider-login?method=${provider}&lang=${chinese ? 'zh' : 'en'}`;
    if (trip) control.search += '&trip=' + trip;
    control.textContent = chinese ? `使用 ${name} 登录` : `Continue with ${name}`;
    root.append(control);
  }
  if (unavailable.length && methods.length) {
    const info = document.querySelector('#provider-info');
    info.textContent = chinese
      ? `网页端暂未开放 ${unavailable.join(' 和 ')} 登录。`
      : `${unavailable.join(' and ')} sign-in is not available on the web yet.`;
    info.hidden = false;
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
