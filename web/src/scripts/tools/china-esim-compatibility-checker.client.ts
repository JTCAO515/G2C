// Per-tool client bundle: China eSIM Lock, CH/A & Roaming Savings Checker.
// Commercial safety gate: hides web eSIM checkout lane when phone is locked / CH-A / ZA-A / no-eSIM / unsure
// to prevent non-refundable purchases on incompatible hardware (Apple 3.1.1 safe & zero accidental refunds).
import {
  evaluateEsimReadiness,
  type CarrierLockStatus,
  type DeviceRegionProfile,
  type UsageTier,
} from '../../lib/esim-checker';
import { onDomReady, updateOpenBridgeLink } from './dom-utils';

interface EsimClientLabels {
  verdicts: Record<string, { badge: string; title: string; body: string; nextStep: string }>;
  savingsLabel: string;
  plus86Heading?: string;
  plus86Body?: string;
  daysShortSuffix?: string;
}

function initEsimCheckerTool(): void {
  const root = document.querySelector<HTMLElement>('[data-esim-tool]');
  if (!root) return;

  const labelsEl = document.querySelector<HTMLScriptElement>('#esim-labels-data');
  if (!labelsEl?.textContent) return;
  const labels = JSON.parse(labelsEl.textContent) as EsimClientLabels;

  const deviceEl = root.querySelector<HTMLSelectElement>('#esim-device');
  const lockEl = root.querySelector<HTMLSelectElement>('#esim-lock');
  const smsRadios = Array.from(root.querySelectorAll<HTMLInputElement>('input[name="esim-sms"]'));
  const daysEl = root.querySelector<HTMLInputElement>('#esim-days');
  const usageEl = root.querySelector<HTMLSelectElement>('#esim-usage');
  const homeDailyEl = root.querySelector<HTMLInputElement>('#esim-home-daily');
  const packUsdEl = root.querySelector<HTMLInputElement>('#esim-pack-usd');
  const checkBtn = root.querySelector<HTMLButtonElement>('#esim-check-btn');

  const resultBox = root.querySelector<HTMLElement>('#esim-result');
  const badgeEl = root.querySelector<HTMLElement>('#esim-badge');
  const titleEl = root.querySelector<HTMLElement>('#esim-title');
  const bodyEl = root.querySelector<HTMLElement>('#esim-body');
  const nextStepEl = root.querySelector<HTMLElement>('#esim-next-step');
  const plus86Banner = root.querySelector<HTMLElement>('#esim-plus86-banner');
  const tierOut = root.querySelector<HTMLElement>('#esim-tier-out');
  const estGbOut = root.querySelector<HTMLElement>('#esim-est-gb');
  const costOut = root.querySelector<HTMLElement>('#esim-cost-out');
  const savingsOut = root.querySelector<HTMLElement>('#esim-savings-out');
  const lockedCheckoutNote = root.querySelector<HTMLElement>('#esim-locked-checkout-note');
  const webCheckoutLane = root.querySelector<HTMLElement>('[data-cta-channel="web-checkout"]');

  const compute = () => {
    const needsSms = smsRadios.find((r) => r.checked)?.value === 'yes';
    const res = evaluateEsimReadiness({
      device: (deviceEl?.value || 'iphone_intl_esim') as DeviceRegionProfile,
      carrierLock: (lockEl?.value || 'unlocked') as CarrierLockStatus,
      needsPlus86Sms: needsSms,
      tripDays: Number(daysEl?.value),
      usageTier: (usageEl?.value || 'standard') as UsageTier,
      homeRoamingDailyUsd: Number(homeDailyEl?.value),
      esimPackEstimateUsd: Number(packUsdEl?.value),
    });

    const copy = labels.verdicts[res.verdict] || labels.verdicts.esim_ready;
    if (resultBox) resultBox.dataset.tone = res.tone;
    if (badgeEl) badgeEl.textContent = copy.badge;
    if (titleEl) titleEl.textContent = copy.title;
    if (bodyEl) bodyEl.textContent = copy.body;
    if (nextStepEl) nextStepEl.textContent = copy.nextStep;
    if (plus86Banner) {
      plus86Banner.hidden = !res.recommendPlus86Companion;
      if (res.recommendPlus86Companion && labels.plus86Heading && labels.plus86Body) {
        plus86Banner.textContent = `${labels.plus86Heading} — ${labels.plus86Body}`;
      }
    }
    const daySuffix = labels.daysShortSuffix || 'd';
    if (tierOut) tierOut.textContent = `${res.suggestedDataTierGb} GB / ${res.recommendedDays}${daySuffix}`;
    if (estGbOut) estGbOut.textContent = `~${res.estimatedTotalGb} GB`;
    if (costOut) {
      costOut.textContent = `$${res.homeRoamingTotalUsd.toFixed(2)} vs $${res.esimPackEstimateUsd.toFixed(2)}`;
    }
    if (savingsOut) {
      const sign = res.estimatedSavingsUsd >= 0 ? '+' : '−';
      savingsOut.textContent = `${labels.savingsLabel}: ${sign}$${Math.abs(res.estimatedSavingsUsd).toFixed(2)}`;
    }

    // Spec §3.1 T13: Hide eSIM purchase CTA when device/lock is incompatible to prevent mis-purchase
    if (webCheckoutLane) {
      webCheckoutLane.hidden = !res.esimSupported;
    }
    if (lockedCheckoutNote) {
      lockedCheckoutNote.hidden = res.esimSupported;
    }
    updateOpenBridgeLink(root, {
      tool: res.esimSupported ? 'esim' : 'esim-fallback',
    });
  };

  checkBtn?.addEventListener('click', compute);
  [deviceEl, lockEl, daysEl, usageEl, homeDailyEl, packUsdEl, ...smsRadios].forEach((el) => {
    el?.addEventListener('change', compute);
    el?.addEventListener('input', compute);
  });
  compute();
}

onDomReady(initEsimCheckerTool);
