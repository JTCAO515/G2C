// Isolated-CSP Web Checkout Client (Airwallex HK USD primary + Stripe HK/US dual-channel)
// + Genuine ISO/IEC 18004 SVG Web-to-App QR Sync (ZERO innerHTML, ZERO static third-party scripts).
// Field names and SKU IDs match backend/cj_api/commerce/web_checkout.py 1:1.

import { renderQrCodeSvg } from './qr-iso18004.js';

export const SKUS = Object.freeze({
  china_ready_starter_pack: {
    name: 'China Ready Starter Pack',
    priceUsd: '34.99',
    requiresEsimAck: true,
    split: [
      { label: '15-Day 10GB Mainland China Roaming eSIM (HK/SG Exit)', priceUsd: '19.99', note: 'Fulfilled as a separate physical/connectivity line item under HK entity (ADR-0018).' },
      { label: '14-Day Go2China Explorer Trip Pass', priceUsd: '15.00', note: 'Non-renewing digital pass synced to your account via single-use QR.' },
    ],
  },
  pass_sprint_7d: {
    name: '7-Day Sprint Pass',
    priceUsd: '11.99',
    requiresEsimAck: false,
    split: [{ label: '7-Day Sprint Pass (Non-Renewing)', priceUsd: '11.99', note: 'Unlocks $5 eSIM + $8 airport pickup member coupons.' }],
  },
  pass_explorer_14d: {
    name: '14-Day Explorer Pass',
    priceUsd: '19.99',
    requiresEsimAck: false,
    split: [{ label: '14-Day Explorer Pass (Non-Renewing)', priceUsd: '19.99', note: 'Most popular. Unlocks $5 eSIM + $8 airport pickup member coupons.' }],
  },
  pass_explorer_30d: {
    name: '30-Day Explorer Pass',
    priceUsd: '29.99',
    requiresEsimAck: false,
    split: [{ label: '30-Day Explorer Pass (Non-Renewing)', priceUsd: '29.99', note: '30-day visa-free stay coverage + $5 eSIM & $8 pickup coupons.' }],
  },
  pass_duo_14d: {
    name: 'Duo 14-Day Pass',
    priceUsd: '34.99',
    requiresEsimAck: false,
    split: [{ label: 'Duo 14-Day Pass · 2 Seats', priceUsd: '34.99', note: '2-seat companion binding. Unlocks 2× $5 eSIM coupons + $8 airport pickup coupon.' }],
  },
  pass_guardian_14d: {
    name: 'Guardian VIP Pass',
    priceUsd: '49.99',
    requiresEsimAck: false,
    split: [{ label: 'Guardian VIP Pass + 5× 24/7 Human Support', priceUsd: '49.99', note: 'Includes 5× 24/7 bilingual remote support + $5 eSIM & $8 pickup coupons.' }],
  },
  pass_business_annual: {
    name: 'China Business Annual',
    priceUsd: '59.99',
    requiresEsimAck: false,
    split: [{ label: 'China Business Annual (365 days)', priceUsd: '59.99', note: 'Year-round multi-trip access + expense receipt packs.' }],
  },
});

const RAIL_LABELS = Object.freeze({
  airwallex_hk: 'Airwallex HK · USD Direct Acquiring (Primary)',
  stripe_hk: 'Stripe HK · Cards & Apple Pay (USD)',
  stripe_us: 'Stripe US · Backup Channel (USD)',
});

/**
 * Strictly validate any Web-to-App QR Universal Link before setting link.href or rendering QR.
 * Prevents open-redirect or `javascript:` URI injection from compromised responses.
 */
export function validateSafeHandoffUrl(rawUrl) {
  if (typeof rawUrl !== 'string' || !rawUrl) return null;
  try {
    const parsed = new URL(rawUrl);
    if (parsed.origin !== 'https://go2china.space' || parsed.pathname !== '/r/sync') return null;
    if (parsed.hash || parsed.username || parsed.password) return null;
    const token = parsed.searchParams.get('ht');
    if (!token || !/^ht_[A-Za-z0-9_.-]{20,240}$/.test(token)) return null;
    if (Array.from(parsed.searchParams.keys()).length !== 1) return null;
    return `${parsed.origin}${parsed.pathname}?ht=${encodeURIComponent(token)}`;
  } catch {
    return null;
  }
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
  const checkStatusBtn = document.getElementById('co-check-status-btn');
  const paymentElementWrap = document.getElementById('co-payment-element');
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
  let starterPackEsimReady = false;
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
    const isStarter = skuSelect.value === 'china_ready_starter_pack';
    const ackOk = !sku.requiresEsimAck || Boolean(esimAck?.checked);
    const esimReadyOk = !isStarter || starterPackEsimReady;
    payBtn.disabled = !railsEnabled || !sessionId || !ackOk || !esimReadyOk;
  }

  skuSelect.addEventListener('change', renderSku);
  esimAck?.addEventListener('change', updatePayButtonState);

  function showQrHandoff(rawUniversalLink, expiresAt) {
    if (!qrBox || !qrMount || !qrLink || !qrExp) return;
    const safeUrl = validateSafeHandoffUrl(rawUniversalLink);
    if (!safeUrl) {
      if (statusEl) statusEl.textContent = 'Received an invalid sync link from server; blocked for safety.';
      return;
    }
    qrMount.replaceChildren(renderQrCodeSvg(document, safeUrl));
    qrLink.href = safeUrl;
    qrLink.textContent = 'Open Go2China App Sync Link';
    qrExp.textContent = `Single-use anti-replay QR token expires at ${expiresAt}`;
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
    if (data?.qr_universal_link && data?.expires_at) {
      showQrHandoff(data.qr_universal_link, data.expires_at);
    }
  }

  async function checkCheckoutSessionStatus() {
    if (!activeCheckoutSessionId || !sessionId || !statusEl) return;
    const resp = await fetch(
      `/api/checkout?op=session-status&session_id=${encodeURIComponent(activeCheckoutSessionId)}`,
      {
        method: 'GET',
        headers: {
          Accept: 'application/json',
          'X-Chat-Session': sessionId,
        },
        cache: 'no-store',
      },
    );
    if (!resp.ok) {
      statusEl.textContent = 'Unable to confirm payment status right now. Please try again.';
      return;
    }
    const data = await resp.json();
    if (data.status === 'confirmed') {
      statusEl.textContent = `Payment confirmed (${data.net_display_usd} ${data.currency}). Generating single-use Web-to-App sync QR…`;
      if (checkStatusBtn) checkStatusBtn.hidden = true;
      await refreshHandoffQr();
    } else if (data.status === 'payment_pending') {
      statusEl.textContent = `Session ${data.session_id} is still awaiting payment confirmation on ${RAIL_LABELS[data.payment_rail] || data.payment_rail}.`;
    } else {
      statusEl.textContent = `Checkout session ${data.session_id} status: ${data.status}.`;
    }
  }

  document.getElementById('co-qr-refresh')?.addEventListener('click', refreshHandoffQr);
  checkStatusBtn?.addEventListener('click', checkCheckoutSessionStatus);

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
      const railName = RAIL_LABELS[data.payment_rail] || data.payment_rail;
      if (data.status === 'confirmed') {
        statusEl.textContent = `Payment confirmed on ${railName}. Generating Web-to-App sync QR…`;
        await refreshHandoffQr();
      } else {
        // Never treat payment_pending as paid! Mount explicit hosted-SDK status handoff & poll button.
        statusEl.textContent =
          `Checkout session ${data.session_id} created on ${railName} (${data.net_display_usd} ${data.currency}, status: ${data.status}). Complete hosted payment confirmation, then click "Check Payment Status" to unlock your QR sync code.`;
        if (paymentElementWrap) {
          paymentElementWrap.hidden = false;
          paymentElementWrap.dataset.paymentRail = data.payment_rail;
          paymentElementWrap.dataset.paymentIntentId = data.payment_intent_id || '';
        }
        if (checkStatusBtn) checkStatusBtn.hidden = false;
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
    const configured = Array.isArray(coState?.configured_rails) ? coState.configured_rails : [];
    railsEnabled = coState?.checkout_enabled === true && configured.length > 0;
    starterPackEsimReady = coState?.starter_pack_esim_ready === true;
    if (railSelect && configured.length > 0) {
      railSelect.replaceChildren();
      for (const rail of configured) {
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
      } else if (!starterPackEsimReady && skuSelect.value === 'china_ready_starter_pack') {
        railNotice.textContent =
          'Standalone Trip Passes are ready, while Starter Pack eSIM fulfillment is currently paused (fail-closed).';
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
