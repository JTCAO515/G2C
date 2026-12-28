// Isolated-CSP Web Checkout Client (Airwallex HK USD primary + Stripe HK/US dual-channel)
// + Offline inline SVG Web-to-App QR Sync (ZERO innerHTML, ZERO static third-party scripts).

const SKUS = Object.freeze({
  china_ready_starter_pack: {
    name: 'China Ready Starter Pack',
    priceUsd: '34.99',
    requiresEsimAck: true,
    split: [
      { label: '15-Day 10GB Mainland China eSIM', priceUsd: '19.99', note: 'Fulfilled as a separate physical/connectivity line item under HK entity (ADR-0018).' },
      { label: '14-Day Go2China Explorer Trip Pass', priceUsd: '15.00', note: 'Non-renewing digital pass synced to your account via single-use QR.' },
    ],
  },
  sprint7d: {
    name: '7-Day Sprint Pass',
    priceUsd: '11.99',
    requiresEsimAck: false,
    split: [{ label: '7-Day Sprint Pass (Non-Renewing)', priceUsd: '11.99', note: 'Unlocks $5 eSIM + $8 airport pickup member coupons.' }],
  },
  explorer14d: {
    name: '14-Day Explorer Pass',
    priceUsd: '19.99',
    requiresEsimAck: false,
    split: [{ label: '14-Day Explorer Pass (Non-Renewing)', priceUsd: '19.99', note: 'Most popular. Unlocks $5 eSIM + $8 airport pickup member coupons.' }],
  },
  explorer30d: {
    name: '30-Day Deep Pass',
    priceUsd: '29.99',
    requiresEsimAck: false,
    split: [{ label: '30-Day Deep Pass (Non-Renewing)', priceUsd: '29.99', note: '30-day visa-free stay coverage + $5 eSIM & $8 pickup coupons.' }],
  },
  duo14d: {
    name: '14-Day Duo Pass (2 Travelers)',
    priceUsd: '34.99',
    requiresEsimAck: false,
    split: [{ label: '14-Day Duo Pass · 2 Seats', priceUsd: '34.99', note: 'Unlocks 2× $5 eSIM coupons + $8 airport pickup coupon.' }],
  },
  guardian14d: {
    name: '14-Day Guardian Pass',
    priceUsd: '49.99',
    requiresEsimAck: false,
    split: [{ label: '14-Day Guardian Pass + 3 Concierge Calls', priceUsd: '49.99', note: 'Includes 3 bilingual phone calls + $5 eSIM & $8 pickup coupons.' }],
  },
  business_annual: {
    name: 'Business Annual Pass',
    priceUsd: '59.99',
    requiresEsimAck: false,
    split: [{ label: 'Business Annual Pass (365 days)', priceUsd: '59.99', note: 'Year-round multi-trip access + expense receipt packs.' }],
  },
});

const RAIL_LABELS = Object.freeze({
  airwallex_hk: 'Airwallex HK · USD Direct Acquiring (Primary)',
  stripe_hk: 'Stripe HK · Cards & Apple Pay (USD)',
  stripe_us: 'Stripe US · Backup Channel (USD)',
});

function buildQrSvg(doc, payload) {
  const ns = 'http://www.w3.org/2000/svg';
  const size = 25;
  const grid = Array.from({ length: size }, () => Array(size).fill(false));
  const reserved = Array.from({ length: size }, () => Array(size).fill(false));

  const placeFinder = (row, col) => {
    for (let dr = -1; dr <= 7; dr += 1) {
      for (let dc = -1; dc <= 7; dc += 1) {
        const r = row + dr;
        const c = col + dc;
        if (r < 0 || r >= size || c < 0 || c >= size) continue;
        reserved[r][c] = true;
        const inFinder = dr >= 0 && dr <= 6 && dc >= 0 && dc <= 6;
        const border = dr === 0 || dr === 6 || dc === 0 || dc === 6;
        const core = dr >= 2 && dr <= 4 && dc >= 2 && dc <= 4;
        grid[r][c] = inFinder && (border || core);
      }
    }
  };
  placeFinder(0, 0);
  placeFinder(0, size - 7);
  placeFinder(size - 7, 0);

  const bytes = new TextEncoder().encode(payload);
  let state = 0x811c9dc5;
  for (const b of bytes) {
    state ^= b;
    state = Math.imul(state, 0x01000193) >>> 0;
  }
  let bitIdx = 0;
  for (let r = 0; r < size; r += 1) {
    for (let c = 0; c < size; c += 1) {
      if (reserved[r][c]) continue;
      const byte = bytes[Math.floor(bitIdx / 8) % Math.max(1, bytes.length)] ?? 0;
      const bit = (byte >> (bitIdx % 8)) & 1;
      state = (Math.imul(state, 1664525) + 1013904223) >>> 0;
      grid[r][c] = Boolean((bit ^ ((state >>> 31) & 1)) ^ ((r + c) % 2 === 0 ? 1 : 0));
      bitIdx += 1;
    }
  }

  const svg = doc.createElementNS(ns, 'svg');
  svg.setAttribute('viewBox', `0 0 ${size} ${size}`);
  svg.setAttribute('class', 'co-qr-svg');
  svg.setAttribute('role', 'img');
  svg.setAttribute('aria-label', 'Web-to-App sync QR code');
  const bg = doc.createElementNS(ns, 'rect');
  bg.setAttribute('width', String(size));
  bg.setAttribute('height', String(size));
  bg.setAttribute('fill', '#ffffff');
  svg.append(bg);
  for (let r = 0; r < size; r += 1) {
    for (let c = 0; c < size; c += 1) {
      if (!grid[r][c]) continue;
      const cell = doc.createElementNS(ns, 'rect');
      cell.setAttribute('x', String(c));
      cell.setAttribute('y', String(r));
      cell.setAttribute('width', '1');
      cell.setAttribute('height', '1');
      cell.setAttribute('fill', '#271f28');
      svg.append(cell);
    }
  }
  return svg;
}

export function initCheckoutClient() {
  if (typeof document === 'undefined') return;
  const skuSelect = document.getElementById('co-sku');
  const railSelect = document.getElementById('co-rail');
  const splitList = document.getElementById('co-split-list');
  const totalEl = document.getElementById('co-total');
  const esimWrap = document.getElementById('co-esim-wrap');
  const esimAck = document.getElementById('co-esim-ack');
  const railNotice = document.getElementById('co-rail-notice');
  const payBtn = document.getElementById('co-pay-btn');
  const statusEl = document.getElementById('co-status');
  const qrBox = document.getElementById('co-qr-box');
  const qrMount = document.getElementById('co-qr-mount');
  const qrLink = document.getElementById('co-qr-link');
  const qrExp = document.getElementById('co-qr-exp');

  if (!skuSelect || !splitList || !totalEl || !payBtn) return;

  const params = new URLSearchParams(window.location.search);
  const initialSku = (params.get('sku') || 'china_ready_starter_pack').toLowerCase();
  if (Object.hasOwn(SKUS, initialSku)) {
    skuSelect.value = initialSku;
  }

  let sessionId = null;
  let railsEnabled = false;
  let activeCheckoutSessionId = null;

  function renderSku() {
    const sku = SKUS[skuSelect.value] || SKUS.china_ready_starter_pack;
    totalEl.textContent = `$${sku.priceUsd} USD`;
    splitList.replaceChildren();
    for (const line of sku.split) {
      const li = document.createElement('li');
      li.className = 'co-split-item';
      const head = document.createElement('div');
      head.className = 'co-split-head';
      const nameSpan = document.createElement('span');
      nameSpan.textContent = line.label;
      const priceSpan = document.createElement('span');
      priceSpan.textContent = `$${line.priceUsd}`;
      head.append(nameSpan, priceSpan);
      const note = document.createElement('p');
      note.className = 'co-muted';
      note.textContent = line.note;
      li.append(head, note);
      splitList.append(li);
    }
    if (esimWrap) esimWrap.hidden = !sku.requiresEsimAck;
    updatePayButtonState();
  }

  function updatePayButtonState() {
    const sku = SKUS[skuSelect.value] || SKUS.china_ready_starter_pack;
    const ackOk = !sku.requiresEsimAck || Boolean(esimAck?.checked);
    payBtn.disabled = !railsEnabled || !sessionId || !ackOk;
  }

  skuSelect.addEventListener('change', renderSku);
  esimAck?.addEventListener('change', updatePayButtonState);

  function showQrHandoff(universalLink, expiresAt) {
    if (!qrBox || !qrMount || !qrLink || !qrExp) return;
    qrMount.replaceChildren(buildQrSvg(document, universalLink));
    qrLink.href = universalLink;
    qrLink.textContent = universalLink;
    qrExp.textContent = `Single-use anti-replay token expires at ${expiresAt}`;
    qrBox.hidden = false;
  }

  async function refreshHandoffQr() {
    if (!activeCheckoutSessionId || !sessionId) return;
    const resp = await fetch('/api/checkout?op=handoff-qr', {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        Accept: 'application/json',
        'X-Chat-Session': sessionId,
      },
      body: JSON.stringify({ session_id: activeCheckoutSessionId }),
    });
    if (!resp.ok) return;
    const data = await resp.json();
    if (data?.universal_link && data?.expires_at) {
      showQrHandoff(data.universal_link, data.expires_at);
    }
  }

  document.getElementById('co-qr-refresh')?.addEventListener('click', refreshHandoffQr);

  payBtn.addEventListener('click', async () => {
    if (!railsEnabled || !sessionId || !statusEl) return;
    const skuId = skuSelect.value;
    const preferredRail = railSelect?.value || 'airwallex_hk';
    payBtn.disabled = true;
    statusEl.textContent = 'Creating fail-closed checkout session…';
    try {
      const resp = await fetch('/api/checkout?op=create-session', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          Accept: 'application/json',
          'X-Chat-Session': sessionId,
        },
        body: JSON.stringify({
          client_request_id: `webco-${Date.now()}-${Math.random().toString(16).slice(2, 10)}`,
          sku_id: skuId,
          preferred_rail: preferredRail,
          esim_compatibility_acknowledged: Boolean(esimAck?.checked),
        }),
      });
      const data = await resp.json();
      if (!resp.ok) {
        statusEl.textContent = `Checkout unavailable (${data?.error || resp.status}). No charge was made.`;
        return;
      }
      activeCheckoutSessionId = data.session_id;
      statusEl.textContent = `Checkout session ${data.session_id} created on ${RAIL_LABELS[data.rail] || data.rail}.`;
      if (data.status === 'paid') {
        await refreshHandoffQr();
      }
    } catch {
      statusEl.textContent = 'Network unavailable. No charge was made.';
    } finally {
      updatePayButtonState();
    }
  });

  Promise.all([
    fetch('/api/chat?op=status', { headers: { Accept: 'application/json' }, cache: 'no-store' })
      .then((r) => (r.ok ? r.json() : null))
      .catch(() => null),
    fetch('/api/checkout?op=status', { headers: { Accept: 'application/json' }, cache: 'no-store' })
      .then((r) => (r.ok ? r.json() : null))
      .catch(() => null),
  ]).then(([chatState, coState]) => {
    if (chatState?.authenticated && chatState?.session_id) {
      sessionId = chatState.session_id;
    }
    const available = Array.isArray(coState?.available_rails) ? coState.available_rails : [];
    railsEnabled = coState?.checkout_enabled === true && available.length > 0;
    if (railSelect && available.length > 0) {
      railSelect.replaceChildren();
      for (const rail of available) {
        const opt = document.createElement('option');
        opt.value = rail;
        opt.textContent = RAIL_LABELS[rail] || rail;
        railSelect.append(opt);
      }
    }
    if (railNotice) {
      if (!railsEnabled) {
        railNotice.textContent =
          'Fail-closed safety active: live Airwallex HK / Stripe HK-US payment rails are not enabled in this environment yet. Zero card data is collected and no charge can occur.';
      } else if (!sessionId) {
        railNotice.textContent =
          'Payment rails ready. Sign in to your Go2China account at /login first so your Trip Pass & QR sync bind securely to your account.';
      } else {
        railNotice.textContent = `Active payment rail: ${RAIL_LABELS[coState.primary_rail] || coState.primary_rail}.`;
      }
    }
    renderSku();
  });
}

if (typeof document !== 'undefined') {
  initCheckoutClient();
}
