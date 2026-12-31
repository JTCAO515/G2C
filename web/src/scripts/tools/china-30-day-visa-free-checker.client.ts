// Per-tool client bundle (T02): China 30-Day Unilateral Visa-Free, Bilateral Mutual & Hainan Checker.
// Security invariant: ZERO innerHTML / outerHTML / eval / storage writes / server uploads.
import {
  evaluateUnilateralVisa,
  type UnilateralPassportType,
  type UnilateralTravelPurpose,
  type UnilateralVisaStatus,
} from '../../lib/unilateral-visa';
import { buildTicketReleaseIcs } from '../../lib/ics';
import { clearChildren, downloadTextFile, onDomReady, updateOpenBridgeLink } from './dom-utils';

interface UnilateralClientLabels {
  daysUnit: string;
  clockStartLabel: string;
  exitDeadlineLabel: string;
  validUntilLabel: string;
  validFromLabel: string;
  openEndedLabel: string;
  bilateralQuotaFmt: string;
  also240hHint: string;
  alsoHainanHint: string;
  otherOptionLabel: string;
  countryNames: Record<string, string>;
  sourceLabels: Record<string, string>;
  outcomes: Record<UnilateralVisaStatus, { badge: string; title: string; body: string }>;
}

function initUnilateralVisaTool(): void {
  const root = document.querySelector<HTMLElement>('[data-unilateral-visa-tool]');
  if (!root) return;

  const labelsEl = document.querySelector<HTMLScriptElement>('#u30-labels-data');
  if (!labelsEl?.textContent) return;
  const labels = JSON.parse(labelsEl.textContent) as UnilateralClientLabels;

  const countryEl = root.querySelector<HTMLSelectElement>('#u30-country');
  const passportEl = root.querySelector<HTMLSelectElement>('#u30-passport');
  const purposeEl = root.querySelector<HTMLSelectElement>('#u30-purpose');
  const entryDateEl = root.querySelector<HTMLInputElement>('#u30-entry-date');
  const stayDaysEl = root.querySelector<HTMLInputElement>('#u30-stay-days');
  const prior180El = root.querySelector<HTMLInputElement>('#u30-prior-180');
  const checkBtn = root.querySelector<HTMLButtonElement>('#u30-check-btn');
  const icsBtn = root.querySelector<HTMLButtonElement>('#u30-ics-btn');

  const resultBox = root.querySelector<HTMLElement>('#u30-result');
  const badgeEl = root.querySelector<HTMLElement>('#u30-badge');
  const titleEl = root.querySelector<HTMLElement>('#u30-title');
  const bodyEl = root.querySelector<HTMLElement>('#u30-body');
  const deadlineEl = root.querySelector<HTMLElement>('#u30-deadline');
  const metaEl = root.querySelector<HTMLElement>('#u30-meta');
  const transitLinkEl = root.querySelector<HTMLAnchorElement>('#u30-transit-link');
  const sourcesEl = root.querySelector<HTMLUListElement>('#u30-sources');

  let currentIcs: { filename: string; content: string } | null = null;

  const render = () => {
    if (!countryEl || !passportEl || !purposeEl || !stayDaysEl || !resultBox) return;

    const res = evaluateUnilateralVisa({
      countryCode: countryEl.value,
      passportType: (passportEl.value as UnilateralPassportType) || 'ordinary',
      purpose: (purposeEl.value as UnilateralTravelPurpose) || 'tourism_business_family_exchange_transit',
      entryDateIso: entryDateEl?.value || undefined,
      stayDays: Number(stayDaysEl.value),
      priorDaysInLast180: Number(prior180El?.value || 0),
    });

    const copy = labels.outcomes[res.status] || labels.outcomes.check_official_embassy;
    const countryLabel =
      res.countryCode === 'OTHER'
        ? labels.otherOptionLabel
        : labels.countryNames[res.countryCode] || res.countryCode;

    resultBox.hidden = false;
    resultBox.dataset.tone = res.tone;
    if (badgeEl) badgeEl.textContent = copy.badge;
    if (titleEl) {
      titleEl.textContent =
        res.status === 'invalid_input' || !countryLabel
          ? copy.title
          : `${countryLabel} (${res.stayDays} ${labels.daysUnit}): ${copy.title}`;
    }
    if (bodyEl) bodyEl.textContent = copy.body;

    if (deadlineEl) {
      clearChildren(deadlineEl);
      if (res.clockStartIso && res.exitDeadlineIso) {
        deadlineEl.hidden = false;
        const startBdi = document.createElement('bdi');
        startBdi.setAttribute('dir', 'ltr');
        startBdi.textContent = res.clockStartIso;
        const exitBdi = document.createElement('bdi');
        exitBdi.setAttribute('dir', 'ltr');
        exitBdi.textContent = `${res.exitDeadlineIso} 23:59 CST`;
        deadlineEl.append(
          document.createTextNode(`${labels.clockStartLabel}: `),
          startBdi,
          document.createTextNode(` · ${labels.exitDeadlineLabel}: `),
          exitBdi,
        );
      } else {
        deadlineEl.hidden = true;
      }
    }

    const metaParts: string[] = [];
    if (res.validFrom) metaParts.push(`${labels.validFromLabel}: ${res.validFrom}`);
    if (res.validUntil) {
      metaParts.push(`${labels.validUntilLabel}: ${res.validUntil}`);
    } else if (res.status === 'unilateral_brunei_open_ended') {
      metaParts.push(labels.openEndedLabel);
    }
    if (res.cumulative180Days !== null && res.remaining180DaysAfterTrip !== null) {
      metaParts.push(
        labels.bilateralQuotaFmt
          .replace('{total}', String(res.cumulative180Days))
          .replace('{remaining}', String(Math.max(0, res.remaining180DaysAfterTrip))),
      );
    }
    if (res.transit240hAlsoEligible && res.status !== 'transit_240h_fallback') {
      metaParts.push(labels.also240hHint);
    }
    if (res.hainanRegionalEligible && res.status !== 'hainan_regional_only') {
      metaParts.push(labels.alsoHainanHint);
    }
    if (metaEl) {
      metaEl.textContent = metaParts.join(' · ');
      metaEl.hidden = metaParts.length === 0;
    }

    if (transitLinkEl) {
      transitLinkEl.hidden = !(res.status === 'transit_240h_fallback' || res.transit240hAlsoEligible);
    }

    if (sourcesEl) {
      clearChildren(sourcesEl);
      for (const url of res.officialUrls) {
        const li = document.createElement('li');
        const a = document.createElement('a');
        a.href = url;
        a.rel = 'noopener noreferrer';
        a.target = '_blank';
        a.textContent = labels.sourceLabels[url] || url;
        li.appendChild(a);
        sourcesEl.appendChild(li);
      }
    }

    if (res.exitDeadlineUtcMs && res.exitDeadlineIso && res.clockStartIso) {
      const ics = buildTicketReleaseIcs({
        uid: `g2c-30d-exit-${res.countryCode}-${res.exitDeadlineIso}@go2china.space`,
        summary: `China 30-Day Visa-Free Exit Deadline (${res.countryCode})`,
        description: `Passport: ${res.countryCode}\nDay 1 starts: ${res.clockStartIso}\nLatest legal departure: ${res.exitDeadlineIso} 23:59 CST (UTC+8)\nConfirm current notices with NIA 12367.`,
        url: 'https://go2china.space/tools/china-30-day-visa-free-checker',
        startUtcMs: res.exitDeadlineUtcMs - 12 * 60 * 60 * 1000,
        durationMinutes: 60,
        alarmMinutesBefore: 1440,
      });
      currentIcs = {
        filename: `china-30-day-exit-${res.exitDeadlineIso}.ics`,
        content: ics,
      };
      if (icsBtn) icsBtn.disabled = false;
    } else {
      currentIcs = null;
      if (icsBtn) icsBtn.disabled = true;
    }

    if (res.countryCode && res.countryCode !== 'OTHER' && /^[A-Z]{2}$/.test(res.countryCode)) {
      updateOpenBridgeLink(root, { cc: res.countryCode });
    } else {
      updateOpenBridgeLink(root, { cc: null });
    }
  };

  checkBtn?.addEventListener('click', render);
  [countryEl, passportEl, purposeEl, entryDateEl, stayDaysEl, prior180El].forEach((el) => {
    el?.addEventListener('change', () => {
      if (countryEl?.value) render();
    });
  });
  icsBtn?.addEventListener('click', () => {
    if (!currentIcs) return;
    downloadTextFile(currentIcs.filename, currentIcs.content, 'text/calendar;charset=utf-8');
  });
}

onDomReady(initUnilateralVisaTool);
