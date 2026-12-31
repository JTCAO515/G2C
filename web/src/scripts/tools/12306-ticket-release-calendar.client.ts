// Per-tool client bundle (T05): China 12306 15-Day Train Release, Waitlist, Refund/Change Fee,
// Local-Only Passport Name Preview & 20kg/130cm HSR Luggage Checker.
// Security invariant: ZERO innerHTML / outerHTML / eval / storage writes / PII uploads.
import {
  calculateRail12306Fee,
  calculateRail12306Release,
  checkHsrLuggage,
  previewPassportNameFormat,
  type Rail12306Action,
} from '../../lib/rail-12306-calendar';
import { buildTicketReleaseIcs } from '../../lib/ics';
import { downloadTextFile, onDomReady } from './dom-utils';

interface Rail12306ClientLabels {
  formatLocale: string;
  defaultHourNotice: string;
  feeTierBadges: Record<string, string>;
  notAllowedLabel: string;
  min2RmbNote: string;
  nonRefundableAfterChangeNote: string;
  antiArbitrage5PctNote: string;
  charCountFmt: string;
  warnOver30Chars: string;
  warnDiacritics: string;
  warnPunctuation: string;
  luggageOkBadge: string;
  luggageWarnBadge: string;
  luggageSumFmt: string;
  luggageWeightWarn: string;
  luggageSize130Warn: string;
  luggageHkExcessFmt: string;
}

function formatInTimezone(utcMs: number, bcp47: string, timeZone?: string): string {
  try {
    return new Intl.DateTimeFormat(bcp47, {
      year: 'numeric',
      month: 'short',
      day: '2-digit',
      weekday: 'short',
      hour: '2-digit',
      minute: '2-digit',
      hour12: false,
      ...(timeZone ? { timeZone } : {}),
    }).format(new Date(utcMs));
  } catch {
    return new Date(utcMs).toISOString();
  }
}

function initRail12306Tool(): void {
  const root = document.querySelector<HTMLElement>('[data-rail-12306-tool]');
  if (!root) return;

  const labelsEl = document.querySelector<HTMLScriptElement>('#r12306-labels-data');
  if (!labelsEl?.textContent) return;
  const labels = JSON.parse(labelsEl.textContent) as Rail12306ClientLabels;

  // --- Section 1: 15-Day Release Calendar ---
  const travelDateEl = root.querySelector<HTMLInputElement>('#r12306-travel-date');
  const stationHourEl = root.querySelector<HTMLSelectElement>('#r12306-station-hour');
  const calcReleaseBtn = root.querySelector<HTMLButtonElement>('#r12306-calc-release-btn');
  const exportIcsBtn = root.querySelector<HTMLButtonElement>('#r12306-ics-btn');
  const releaseBox = root.querySelector<HTMLElement>('#r12306-release-result');
  const bjTimeOut = root.querySelector<HTMLElement>('#r12306-bj-time');
  const localTimeOut = root.querySelector<HTMLElement>('#r12306-local-time');
  const defaultNoticeOut = root.querySelector<HTMLElement>('#r12306-default-hour-note');
  const wave8dOut = root.querySelector<HTMLElement>('#r12306-wave-8d');
  const wave48hOut = root.querySelector<HTMLElement>('#r12306-wave-48h');
  const wave24hOut = root.querySelector<HTMLElement>('#r12306-wave-24h');

  let currentIcs: { filename: string; content: string } | null = null;

  const renderRelease = () => {
    if (!travelDateEl || !releaseBox) return;
    const res = calculateRail12306Release({
      travelDateIso: travelDateEl.value,
      stationReleaseHourCst: stationHourEl?.value || '',
    });

    if (!res.valid || !res.releaseUtcMs || !res.releaseDateIso) {
      releaseBox.hidden = true;
      currentIcs = null;
      if (exportIcsBtn) exportIcsBtn.disabled = true;
      return;
    }

    releaseBox.hidden = false;
    if (bjTimeOut) {
      bjTimeOut.textContent = `${res.releaseDateIso} ${res.releaseTimeCst} CST`;
    }
    if (localTimeOut) {
      const userTz = Intl.DateTimeFormat().resolvedOptions().timeZone || undefined;
      localTimeOut.textContent = `${formatInTimezone(res.releaseUtcMs, labels.formatLocale, userTz)}${userTz ? ` (${userTz})` : ''}`;
    }
    if (defaultNoticeOut) {
      defaultNoticeOut.hidden = !res.isDefaultWindowStart;
      defaultNoticeOut.textContent = labels.defaultHourNotice;
    }
    if (wave8dOut && res.waitlistWave8dIso) wave8dOut.textContent = res.waitlistWave8dIso;
    if (wave48hOut && res.waitlistWave48hIso) wave48hOut.textContent = res.waitlistWave48hIso;
    if (wave24hOut && res.waitlistWave24hIso) wave24hOut.textContent = res.waitlistWave24hIso;

    const ics = buildTicketReleaseIcs({
      uid: `g2c-12306-${res.travelDateIso}@go2china.space`,
      summary: `12306 Train Tickets Open (Travel ${res.travelDateIso})`,
      description: `Travel date: ${res.travelDateIso}\n15-day inclusive release date (T-14): ${res.releaseDateIso} ${res.releaseTimeCst} CST (UTC+8)\nConfirm exact departure station release hour on official 12306.cn.\nWaitlist refund waves: ${res.waitlistWave8dIso} (T-8d), ${res.waitlistWave48hIso} (T-48h), ${res.waitlistWave24hIso} (T-24h).`,
      url: 'https://www.12306.cn/en/faq.html',
      startUtcMs: res.releaseUtcMs,
      durationMinutes: 20,
      alarmMinutesBefore: 30,
    });
    currentIcs = {
      filename: `china-12306-release-${res.travelDateIso}.ics`,
      content: ics,
    };
    if (exportIcsBtn) exportIcsBtn.disabled = false;
  };

  calcReleaseBtn?.addEventListener('click', renderRelease);
  travelDateEl?.addEventListener('change', renderRelease);
  stationHourEl?.addEventListener('change', renderRelease);
  exportIcsBtn?.addEventListener('click', () => {
    if (!currentIcs) return;
    downloadTextFile(currentIcs.filename, currentIcs.content, 'text/calendar;charset=utf-8');
  });

  // --- Section 2: Refund vs Change Fee Calculator ---
  const hoursEl = root.querySelector<HTMLInputElement>('#r12306-hours');
  const priceEl = root.querySelector<HTMLInputElement>('#r12306-price');
  const actionEl = root.querySelector<HTMLSelectElement>('#r12306-action');
  const hkEl = root.querySelector<HTMLInputElement>('#r12306-hk');
  const calcFeeBtn = root.querySelector<HTMLButtonElement>('#r12306-calc-fee-btn');
  const feeBox = root.querySelector<HTMLElement>('#r12306-fee-result');
  const feeBadge = root.querySelector<HTMLElement>('#r12306-fee-badge');
  const hkBanner = root.querySelector<HTMLElement>('#r12306-hk-banner');
  const feeTableWrap = root.querySelector<HTMLElement>('#r12306-fee-compare-wrap');

  const renderFee = () => {
    if (!hoursEl || !priceEl || !actionEl || !feeBox) return;
    const res = calculateRail12306Fee({
      hoursBeforeDeparture: Number(hoursEl.value),
      ticketPriceCny: Number(priceEl.value),
      action: (actionEl.value as Rail12306Action) || 'refund',
      isCrossBorderHk: Boolean(hkEl?.checked),
    });

    feeBox.hidden = false;
    feeBox.dataset.tone = res.isCrossBorderHk
      ? 'info'
      : res.tierCode === 'gte_8d'
        ? 'ok'
        : res.tierCode === 'after_departure' || !res.valid
          ? 'warn'
          : 'info';

    if (feeBadge) {
      feeBadge.textContent = labels.feeTierBadges[res.tierCode] || res.tierCode;
    }
    if (hkBanner) hkBanner.hidden = !res.isCrossBorderHk;
    if (feeTableWrap) feeTableWrap.hidden = res.isCrossBorderHk || !res.valid;

    if (!res.isCrossBorderHk && res.valid) {
      const rows = [
        ['refund', res.comparison.refund],
        ['change_same', res.comparison.changeSameOrEarlier],
        ['change_later', res.comparison.changeLaterDate],
      ] as const;

      for (const [key, opt] of rows) {
        const rateCell = root.querySelector<HTMLElement>(`[data-fee-rate="${key}"]`);
        const amtCell = root.querySelector<HTMLElement>(`[data-fee-amt="${key}"]`);
        const netCell = root.querySelector<HTMLElement>(`[data-fee-net="${key}"]`);
        const noteCell = root.querySelector<HTMLElement>(`[data-fee-note="${key}"]`);
        const rowEl = root.querySelector<HTMLElement>(`[data-fee-row="${key}"]`);

        if (rowEl) {
          const isSelected =
            (key === 'refund' && actionEl.value === 'refund') ||
            (key === 'change_same' && actionEl.value === 'change_same_or_earlier_day') ||
            (key === 'change_later' && actionEl.value === 'change_later_date');
          rowEl.dataset.selected = isSelected ? 'true' : 'false';
        }

        if (!opt.allowed || opt.feePct === null || opt.feeCny === null || opt.netBackOrDiffCny === null) {
          if (rateCell) rateCell.textContent = labels.notAllowedLabel;
          if (amtCell) amtCell.textContent = '—';
          if (netCell) netCell.textContent = '—';
          if (noteCell) noteCell.textContent = labels.notAllowedLabel;
        } else {
          if (rateCell) rateCell.textContent = `${opt.feePct}%`;
          if (amtCell) amtCell.textContent = `¥${opt.feeCny.toFixed(2)}`;
          if (netCell) netCell.textContent = `¥${opt.netBackOrDiffCny.toFixed(2)}`;
          const notes: string[] = [];
          if (opt.minimumFeeApplied) notes.push(labels.min2RmbNote);
          if (!opt.refundableAfterChange) notes.push(labels.nonRefundableAfterChangeNote);
          if (opt.antiArbitrage5PctNote) notes.push(labels.antiArbitrage5PctNote);
          if (noteCell) noteCell.textContent = notes.join(' ') || '—';
        }
      }
    }
  };

  calcFeeBtn?.addEventListener('click', renderFee);
  [hoursEl, priceEl, actionEl, hkEl].forEach((el) => {
    el?.addEventListener('change', renderFee);
    el?.addEventListener('input', renderFee);
  });

  // --- Section 3a: Local-Only Passport Name Preview ---
  const surnameEl = root.querySelector<HTMLInputElement>('#r12306-surname');
  const givenEl = root.querySelector<HTMLInputElement>('#r12306-given');
  const mrzOut = root.querySelector<HTMLElement>('#r12306-mrz-out');
  const mrzCount = root.querySelector<HTMLElement>('#r12306-mrz-count');
  const mrzWarns = root.querySelector<HTMLElement>('#r12306-mrz-warns');

  const renderPassport = () => {
    const res = previewPassportNameFormat({
      surname: surnameEl?.value || '',
      givenNames: givenEl?.value || '',
    });
    if (mrzOut) mrzOut.textContent = res.empty ? 'DOE JOHN MICHAEL' : res.formattedMrzPreview;
    if (mrzCount) {
      mrzCount.textContent = labels.charCountFmt.replace('{count}', String(res.charLength));
    }
    if (mrzWarns) {
      const warns: string[] = [];
      if (res.exceeds30Chars) warns.push(labels.warnOver30Chars);
      if (res.hadNonAsciiOrDiacritics) warns.push(labels.warnDiacritics);
      if (res.hadHyphenOrPunctuation) warns.push(labels.warnPunctuation);
      mrzWarns.textContent = warns.join(' ');
      mrzWarns.hidden = warns.length === 0;
    }
  };
  surnameEl?.addEventListener('input', renderPassport);
  givenEl?.addEventListener('input', renderPassport);

  // --- Section 3b: HSR Luggage Check ---
  const weightEl = root.querySelector<HTMLInputElement>('#r12306-lug-w');
  const lenEl = root.querySelector<HTMLInputElement>('#r12306-lug-l');
  const widEl = root.querySelector<HTMLInputElement>('#r12306-lug-wi');
  const hgtEl = root.querySelector<HTMLInputElement>('#r12306-lug-h');
  const lugResult = root.querySelector<HTMLElement>('#r12306-lug-result');
  const lugBadge = root.querySelector<HTMLElement>('#r12306-lug-badge');
  const lugSummary = root.querySelector<HTMLElement>('#r12306-lug-summary');
  const lugNotes = root.querySelector<HTMLElement>('#r12306-lug-notes');

  const renderLuggage = () => {
    if (!lugResult) return;
    const res = checkHsrLuggage({
      weightKg: Number(weightEl?.value || 0),
      lengthCm: Number(lenEl?.value || 0),
      widthCm: Number(widEl?.value || 0),
      heightCm: Number(hgtEl?.value || 0),
      isCrossBorderHk: Boolean(hkEl?.checked),
    });
    if (!res.valid) return;
    lugResult.dataset.tone = res.passesHsrFreeCarryOn ? 'ok' : 'warn';
    if (lugBadge) {
      lugBadge.textContent = res.passesHsrFreeCarryOn ? labels.luggageOkBadge : labels.luggageWarnBadge;
    }
    if (lugSummary) {
      lugSummary.textContent = labels.luggageSumFmt.replace('{sum}', String(res.totalSumCm));
    }
    const notes: string[] = [];
    if (res.weightOver20Kg) notes.push(labels.luggageWeightWarn);
    if (res.sizeOver130CmHsr) notes.push(labels.luggageSize130Warn);
    if (res.hkExcessWeightFeeCny > 0) {
      notes.push(labels.luggageHkExcessFmt.replace('{fee}', String(res.hkExcessWeightFeeCny)));
    }
    if (lugNotes) {
      lugNotes.textContent = notes.join(' ');
      lugNotes.hidden = notes.length === 0;
    }
  };
  [weightEl, lenEl, widEl, hgtEl, hkEl].forEach((el) => {
    el?.addEventListener('input', renderLuggage);
    el?.addEventListener('change', renderLuggage);
  });

  renderRelease();
  renderFee();
  renderPassport();
  renderLuggage();
}

onDomReady(initRail12306Tool);
