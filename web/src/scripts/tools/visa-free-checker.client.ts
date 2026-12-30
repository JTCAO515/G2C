// Per-tool client bundle: 240-Hour Visa-Free Transit & 65-Port Cross-Province Validator.
// Zero innerHTML, zero trackers, zero server uploads.
import {
  evaluateTransit240hRoute,
  evaluateVisaEligibility,
  type ArrivalRulesData,
  type OnwardAnswer,
} from '../../lib/visa-checker';
import { buildTicketReleaseIcs } from '../../lib/ics';
import { clearChildren, downloadTextFile, onDomReady, updateOpenBridgeLink } from './dom-utils';

interface VisaClientLabels {
  locale: string;
  metaMax: string;
  metaFrom: string;
  metaUntil: string;
  metaChecked: string;
  daysUnit: string;
  otherPassportLabel: string;
  countryNames: Record<string, string>;
  sourceLabels: Record<string, string>;
  route: {
    clockStartLabel: string;
    deadlineLabel: string;
    hkThirdRegionNote: string;
    crossProvinceNote: string;
    verdicts: Record<string, { badge: string; title: string; body: string }>;
  };
}

function initVisaChecker(): void {
  const root = document.querySelector<HTMLElement>('[data-visa-tool]');
  if (!root) return;

  const dataEl = document.querySelector<HTMLScriptElement>('#visa-rules-data');
  const copyEl = document.querySelector<HTMLScriptElement>('#visa-outcomes-data');
  const labelsEl = document.querySelector<HTMLScriptElement>('#visa-labels-data');
  if (!dataEl?.textContent || !copyEl?.textContent || !labelsEl?.textContent) return;

  const rules = JSON.parse(dataEl.textContent) as ArrivalRulesData;
  const outcomes = JSON.parse(copyEl.textContent) as Record<
    string,
    { badge: string; title: string; body: string; tone: 'ok' | 'warn' | 'info' }
  >;
  const labels = JSON.parse(labelsEl.textContent) as VisaClientLabels;

  // --- Section 1: Passport Eligibility Checker ---
  const countrySelect = root.querySelector<HTMLSelectElement>('#visa-country');
  const daysInput = root.querySelector<HTMLInputElement>('#visa-days');
  const onwardRadios = Array.from(root.querySelectorAll<HTMLInputElement>('input[name="visa-onward"]'));
  const checkBtn = root.querySelector<HTMLButtonElement>('#visa-check-btn');
  const resultBox = root.querySelector<HTMLElement>('#visa-result');
  const badgeEl = root.querySelector<HTMLElement>('#visa-result-badge');
  const titleEl = root.querySelector<HTMLElement>('#visa-result-title');
  const bodyEl = root.querySelector<HTMLElement>('#visa-result-body');
  const metaEl = root.querySelector<HTMLElement>('#visa-result-meta');
  const sourcesEl = root.querySelector<HTMLUListElement>('#visa-result-sources');

  const evaluatePassport = () => {
    if (!countrySelect || !daysInput || !resultBox || !badgeEl || !titleEl || !bodyEl || !metaEl || !sourcesEl) {
      return;
    }
    const onwardChecked = onwardRadios.find((r) => r.checked)?.value;
    const onward: OnwardAnswer =
      onwardChecked === 'yes' || onwardChecked === 'no' ? onwardChecked : 'unsure';
    const res = evaluateVisaEligibility(
      {
        countryCode: countrySelect.value,
        stayDays: Number(daysInput.value),
        onwardToThirdRegion: onward,
      },
      rules,
    );

    const template = outcomes[res.code] || outcomes.check_official;
    const localizedCountry =
      res.countryCode === 'OTHER'
        ? labels.otherPassportLabel
        : labels.countryNames[res.countryCode] || res.countryNameEn;

    resultBox.hidden = false;
    resultBox.dataset.tone = template.tone;
    badgeEl.textContent = template.badge;
    titleEl.textContent = localizedCountry
      ? `${localizedCountry} (${res.stayDays} ${labels.daysUnit}): ${template.title}`
      : template.title;
    bodyEl.textContent = template.body;

    const metaParts: string[] = [];
    if (res.maxStayDays !== null) {
      metaParts.push(`${labels.metaMax}: ${res.maxStayDays} ${labels.daysUnit}`);
    }
    if (res.validFrom) metaParts.push(`${labels.metaFrom}: ${res.validFrom}`);
    if (res.validUntil) metaParts.push(`${labels.metaUntil}: ${res.validUntil}`);
    metaParts.push(`${labels.metaChecked}: ${res.checkedAt}`);
    metaEl.textContent = metaParts.join(' · ');

    clearChildren(sourcesEl);
    for (const s of res.sources.slice(0, 4)) {
      const li = document.createElement('li');
      const a = document.createElement('a');
      a.href = s.url;
      a.rel = 'noopener noreferrer';
      a.target = '_blank';
      const mapped =
        labels.sourceLabels[s.url] ||
        Object.entries(labels.sourceLabels).find(([k]) => s.url.startsWith(k))?.[1] ||
        (labels.locale === 'zh' ? s.publisher.zh : s.publisher.en);
      a.textContent = mapped;
      li.appendChild(a);
      sourcesEl.appendChild(li);
    }

    if (res.countryCode && res.countryCode !== 'OTHER' && /^[A-Z]{2}$/.test(res.countryCode)) {
      updateOpenBridgeLink(root, { cc: res.countryCode });
    } else {
      updateOpenBridgeLink(root, { cc: null });
    }
  };

  checkBtn?.addEventListener('click', evaluatePassport);
  countrySelect?.addEventListener('change', () => {
    if (countrySelect.value) evaluatePassport();
  });
  daysInput?.addEventListener('change', () => {
    if (countrySelect?.value) evaluatePassport();
  });
  onwardRadios.forEach((r) =>
    r.addEventListener('change', () => {
      if (countrySelect?.value) evaluatePassport();
    }),
  );

  // --- Section 2: 65-Port & 24-Province Route Validator (A -> CN -> B) ---
  const originEl = root.querySelector<HTMLSelectElement>('#visa-route-origin');
  const destEl = root.querySelector<HTMLSelectElement>('#visa-route-dest');
  const entryPortEl = root.querySelector<HTMLSelectElement>('#visa-route-entry-port');
  const exitPortEl = root.querySelector<HTMLSelectElement>('#visa-route-exit-port');
  const stopoverEl = root.querySelector<HTMLSelectElement>('#visa-route-stopover');
  const entryDateEl = root.querySelector<HTMLInputElement>('#visa-route-entry-date');
  const routeValidateBtn = root.querySelector<HTMLButtonElement>('#visa-route-validate-btn');
  const routeIcsBtn = root.querySelector<HTMLButtonElement>('#visa-route-ics-btn');
  const routeResult = root.querySelector<HTMLElement>('#visa-route-result');
  const routeBadge = root.querySelector<HTMLElement>('#visa-route-badge');
  const routeTitle = root.querySelector<HTMLElement>('#visa-route-title');
  const routeBody = root.querySelector<HTMLElement>('#visa-route-body');
  const routeNotes = root.querySelector<HTMLElement>('#visa-route-notes');
  const routeDeadline = root.querySelector<HTMLElement>('#visa-route-deadline');

  let currentDeadlineIcs: { filename: string; content: string } | null = null;

  const evaluateRoute = () => {
    if (!originEl || !destEl || !entryPortEl || !exitPortEl || !routeResult) return;
    const res = evaluateTransit240hRoute({
      originRegion: originEl.value,
      destRegion: destEl.value,
      entryPortId: entryPortEl.value,
      exitPortId: exitPortEl.value,
      stopoverCityId: stopoverEl?.value || undefined,
      entryDateIso: entryDateEl?.value || undefined,
    });

    const vCopy = labels.route.verdicts[res.status] || labels.route.verdicts.ok;
    routeResult.hidden = false;
    routeResult.dataset.tone = res.tone;
    if (routeBadge) routeBadge.textContent = vCopy.badge;
    if (routeTitle) routeTitle.textContent = vCopy.title;
    if (routeBody) routeBody.textContent = vCopy.body;

    const noteParts: string[] = [];
    if (res.hkMacaoTaiwanAsThirdRegion) noteParts.push(labels.route.hkThirdRegionNote);
    if (res.crossProvince && res.valid) noteParts.push(labels.route.crossProvinceNote);
    if (routeNotes) {
      routeNotes.textContent = noteParts.join(' ');
      routeNotes.hidden = noteParts.length === 0;
    }

    if (routeDeadline) {
      if (res.clockStartIso && res.deadlineDateIso) {
        routeDeadline.hidden = false;
        routeDeadline.textContent = `${labels.route.clockStartLabel}: ${res.clockStartIso} 00:00 CST · ${labels.route.deadlineLabel}: ${res.deadlineDateIso} 23:59 CST`;
      } else {
        routeDeadline.hidden = true;
      }
    }

    if (res.valid && res.deadlineUtcMs && res.deadlineDateIso && res.entryPort && res.exitPort) {
      const ics = buildTicketReleaseIcs({
        uid: `g2c-240h-exit-${res.deadlineDateIso}@go2china.space`,
        summary: `China 240h Transit Exit Deadline (${res.exitPort.iata || res.exitPort.nameEn})`,
        description: `Route: ${res.originRegion} -> China (${res.entryPort.nameEn} to ${res.exitPort.nameEn}) -> ${res.destRegion}\n240h clock starts: ${res.clockStartIso} 00:00 CST\nLatest legal departure: ${res.deadlineDateIso} 23:59 CST (UTC+8)\nConfirm final rules with NIA 12367.`,
        url: 'https://go2china.space/tools/visa-free-checker',
        startUtcMs: res.deadlineUtcMs - 12 * 60 * 60 * 1000, // 11:59 CST on final day
        durationMinutes: 60,
        alarmMinutesBefore: 720,
      });
      currentDeadlineIcs = {
        filename: `china-240h-exit-${res.deadlineDateIso}.ics`,
        content: ics,
      };
      if (routeIcsBtn) routeIcsBtn.disabled = false;
    } else {
      currentDeadlineIcs = null;
      if (routeIcsBtn) routeIcsBtn.disabled = true;
    }
  };

  routeValidateBtn?.addEventListener('click', evaluateRoute);
  [originEl, destEl, entryPortEl, exitPortEl, stopoverEl, entryDateEl].forEach((el) => {
    el?.addEventListener('change', evaluateRoute);
  });
  routeIcsBtn?.addEventListener('click', () => {
    if (!currentDeadlineIcs) return;
    downloadTextFile(
      currentDeadlineIcs.filename,
      currentDeadlineIcs.content,
      'text/calendar;charset=utf-8',
    );
  });
  evaluateRoute();
}

onDomReady(initVisaChecker);
