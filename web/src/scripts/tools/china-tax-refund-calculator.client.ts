// Per-tool client bundle: China 11% Departure Tax Refund & 28-Day Instant Refund Calculator.
// Zero innerHTML, supports custom FX conversion, 28-day/90-day .ics deadline export & RMB 20,000 cash-carry warning.
import {
  calculateInstantRefundDeadline,
  calculateTaxRefund,
  requiresCashCarryBorderNotice,
  type TaxRefundMode,
  type TaxRefundPayoutMethod,
  type TaxRefundRate,
} from '../../lib/tax-refund';
import { buildTicketReleaseIcs } from '../../lib/ics';
import { downloadTextFile, onDomReady } from './dom-utils';

interface TaxRefundClientLabels {
  eligibleBadge: string;
  belowMinBadge: string;
  effectiveRateLabel: string;
  payoutStatusCashOk: string;
  payoutStatusTransferOnly: string;
  inspectionMandatoryNote: string;
  inspectionRandomNote: string;
  instantWarningNote: string;
  belowMinHint: string;
  homeEstimateLabel: string;
  deadlineResultLabel: string;
  daysShortSuffix?: string;
}

function initTaxRefundTool(): void {
  const root = document.querySelector<HTMLElement>('[data-tax-refund-tool]');
  if (!root) return;

  const labelsEl = document.querySelector<HTMLScriptElement>('#tax-labels-data');
  if (!labelsEl?.textContent) return;
  const labels = JSON.parse(labelsEl.textContent) as TaxRefundClientLabels;

  const amountEl = root.querySelector<HTMLInputElement>('#tax-amount');
  const rateEl = root.querySelector<HTMLSelectElement>('#tax-rate');
  const feeEl = root.querySelector<HTMLInputElement>('#tax-agency-fee');
  const modeEl = root.querySelector<HTMLSelectElement>('#tax-mode');
  const payoutEl = root.querySelector<HTMLSelectElement>('#tax-payout');
  const fxRateEl = root.querySelector<HTMLInputElement>('#tax-fx-rate');
  const fxCodeEl = root.querySelector<HTMLInputElement>('#tax-fx-code');
  const purchaseDateEl = root.querySelector<HTMLInputElement>('#tax-purchase-date');
  const calcBtn = root.querySelector<HTMLButtonElement>('#tax-calc-btn');
  const deadlineIcsBtn = root.querySelector<HTMLButtonElement>('#tax-deadline-ics-btn');

  const resultBox = root.querySelector<HTMLElement>('#tax-result');
  const badgeEl = root.querySelector<HTMLElement>('#tax-badge');
  const netOut = root.querySelector<HTMLElement>('#tax-net-out');
  const effOut = root.querySelector<HTMLElement>('#tax-eff-out');
  const homeOut = root.querySelector<HTMLElement>('#tax-home-out');
  const grossOut = root.querySelector<HTMLElement>('#tax-gross-out');
  const payoutStatus = root.querySelector<HTMLElement>('#tax-payout-status');
  const inspectionNote = root.querySelector<HTMLElement>('#tax-inspection-note');
  const instantWarn = root.querySelector<HTMLElement>('#tax-instant-warn');
  const cashBorderWarn = root.querySelector<HTMLElement>('#tax-cash-border-warn');
  const deadlineOut = root.querySelector<HTMLElement>('#tax-deadline-out');

  if (purchaseDateEl && !purchaseDateEl.value) {
    const now = new Date();
    const pad = (n: number) => String(n).padStart(2, '0');
    purchaseDateEl.value = `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`;
  }

  let currentDeadlineIcs: { filename: string; content: string } | null = null;

  const compute = () => {
    const rateVal: TaxRefundRate = rateEl?.value === '8' ? 8 : 11;
    const modeVal: TaxRefundMode =
      modeEl?.value === 'instant_in_store' ? 'instant_in_store' : 'airport_standard';
    const payoutVal: TaxRefundPayoutMethod = payoutEl?.value === 'cash' ? 'cash' : 'transfer';
    const rawFx = Number(fxRateEl?.value);
    const fxRateToHome = Number.isFinite(rawFx) && rawFx > 0 ? rawFx : undefined;

    const res = calculateTaxRefund({
      purchaseAmountRmb: Number(amountEl?.value),
      refundRatePct: rateVal,
      agencyFeePct: Number(feeEl?.value),
      mode: modeVal,
      payoutMethod: payoutVal,
      fxRateToHome,
    });

    if (resultBox) {
      resultBox.dataset.tone = res.eligible ? 'ok' : 'warn';
    }
    if (badgeEl) {
      badgeEl.textContent = res.eligible ? labels.eligibleBadge : labels.belowMinBadge;
    }
    if (netOut) {
      netOut.textContent = res.eligible ? `¥${res.netRefundRmb.toFixed(2)}` : '¥0.00';
    }
    if (effOut) {
      effOut.textContent = res.eligible
        ? `${labels.effectiveRateLabel}: ${res.effectiveNetRatePct.toFixed(2)}%`
        : `${labels.belowMinHint} (+¥${res.shortfallRmb.toFixed(2)})`;
    }
    if (homeOut) {
      if (res.eligible && res.netRefundHome !== null) {
        const code = (fxCodeEl?.value || 'USD').trim().toUpperCase().slice(0, 6) || 'USD';
        homeOut.hidden = false;
        homeOut.textContent = `${labels.homeEstimateLabel}: ${code} ${res.netRefundHome.toFixed(2)}`;
      } else {
        homeOut.hidden = true;
      }
    }
    if (grossOut) {
      grossOut.textContent = res.eligible
        ? `¥${res.grossRefundRmb.toFixed(2)} − ¥${res.agencyFeeRmb.toFixed(2)}`
        : '—';
    }
    if (payoutStatus) {
      payoutStatus.textContent = res.cashAllowed
        ? labels.payoutStatusCashOk
        : labels.payoutStatusTransferOnly;
    }
    if (inspectionNote) {
      inspectionNote.textContent = res.requiresMandatoryCustomsInspection
        ? labels.inspectionMandatoryNote
        : labels.inspectionRandomNote;
    }
    if (instantWarn) {
      instantWarn.hidden = !res.instantPreAuthRequired;
      instantWarn.textContent = labels.instantWarningNote;
    }
    if (cashBorderWarn) {
      cashBorderWarn.hidden = !(
        res.eligible && requiresCashCarryBorderNotice(res.netRefundRmb, payoutVal)
      );
    }

    const dl = calculateInstantRefundDeadline(purchaseDateEl?.value || '', modeVal);
    if (deadlineOut) {
      if (dl.valid && dl.deadlineDateIso) {
        deadlineOut.hidden = false;
        const daySuffix = labels.daysShortSuffix || 'd';
        deadlineOut.textContent = `${labels.deadlineResultLabel} (${dl.deadlineDays}${daySuffix}): ${dl.deadlineDateIso}`;
      } else {
        deadlineOut.hidden = true;
      }
    }

    if (dl.valid && dl.deadlineDateIso && dl.reminderUtcMs && res.eligible) {
      const ics = buildTicketReleaseIcs({
        uid: `g2c-tax-refund-${dl.deadlineDateIso}@go2china.space`,
        summary: `China Tax Refund Customs Verification Deadline (${dl.deadlineDateIso})`,
        description: `Purchase date: ${dl.purchaseDateIso}\nMode: ${modeVal === 'instant_in_store' ? 'Instant Refund (28-day limit)' : 'Airport Standard (90-day limit)'}\nEst. net refund: RMB ${res.netRefundRmb.toFixed(2)}\nPresent sealed goods, passport & tax-refund form to China Customs BEFORE checking bags.`,
        url: 'https://go2china.space/tools/china-tax-refund-calculator',
        startUtcMs: dl.reminderUtcMs,
        durationMinutes: 30,
        alarmMinutesBefore: 60,
      });
      currentDeadlineIcs = {
        filename: `china-tax-refund-deadline-${dl.deadlineDateIso}.ics`,
        content: ics,
      };
      if (deadlineIcsBtn) deadlineIcsBtn.disabled = false;
    } else {
      currentDeadlineIcs = null;
      if (deadlineIcsBtn) deadlineIcsBtn.disabled = true;
    }
  };

  deadlineIcsBtn?.addEventListener('click', () => {
    if (!currentDeadlineIcs) return;
    downloadTextFile(
      currentDeadlineIcs.filename,
      currentDeadlineIcs.content,
      'text/calendar;charset=utf-8',
    );
  });

  calcBtn?.addEventListener('click', compute);
  [amountEl, rateEl, feeEl, modeEl, payoutEl, fxRateEl, fxCodeEl, purchaseDateEl].forEach((el) => {
    el?.addEventListener('input', compute);
    el?.addEventListener('change', compute);
  });
  compute();
}

onDomReady(initTaxRefundTool);
