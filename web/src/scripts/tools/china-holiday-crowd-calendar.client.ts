// Per-tool client bundle (T08): China Public Holidays, Crowd Heatmap & Weather Planner (2026–2027).
// Security invariant: ZERO innerHTML / outerHTML / eval / storage writes / server uploads.
import {
  evaluateHolidayTrip,
  type ClimateHazardCode,
  type ClimateRegionId,
  type CrowdTier,
  type HolidayKey,
} from '../../lib/holiday-crowd-calendar';
import { buildTicketReleaseIcs } from '../../lib/ics';
import { clearChildren, downloadTextFile, onDomReady } from './dom-utils';

interface HolidayClientLabels {
  errorInvalidDates: string;
  errorEndBeforeStart: string;
  errorRangeTooLong: string;
  tierLabels: Record<CrowdTier, string>;
  verdictSummary: Record<CrowdTier, { title: string; body: string }>;
  makeupBonusInRange: string;
  makeupBonusNearby: string;
  tradeFairAlertFmt: string;
  fairNames: { canton_fair: string; ciie_shanghai: string };
  unverified2026CircularNote: string;
  highAltitudeNonClinicalNote: string;
  holidayNames: Record<HolidayKey, string>;
  regionNames: Record<ClimateRegionId, string>;
  hazardLabels: Record<ClimateHazardCode, string>;
}

function initHolidayCrowdTool(): void {
  const root = document.querySelector<HTMLElement>('[data-holiday-crowd-tool]');
  if (!root) return;

  const labelsEl = document.querySelector<HTMLScriptElement>('#hol-labels-data');
  if (!labelsEl?.textContent) return;
  const labels = JSON.parse(labelsEl.textContent) as HolidayClientLabels;

  const startEl = root.querySelector<HTMLInputElement>('#hol-start');
  const endEl = root.querySelector<HTMLInputElement>('#hol-end');
  const regionEl = root.querySelector<HTMLSelectElement>('#hol-region');
  const checkBtn = root.querySelector<HTMLButtonElement>('#hol-check-btn');
  const icsBtn = root.querySelector<HTMLButtonElement>('#hol-ics-btn');

  const resultBox = root.querySelector<HTMLElement>('#hol-result');
  const badgeEl = root.querySelector<HTMLElement>('#hol-badge');
  const titleEl = root.querySelector<HTMLElement>('#hol-title');
  const bodyEl = root.querySelector<HTMLElement>('#hol-body');
  const makeupEl = root.querySelector<HTMLElement>('#hol-makeup-note');
  const fairEl = root.querySelector<HTMLElement>('#hol-fair-note');
  const circular2026El = root.querySelector<HTMLElement>('#hol-2026-note');
  const altitudeEl = root.querySelector<HTMLElement>('#hol-altitude-note');
  const dayGrid = root.querySelector<HTMLElement>('#hol-day-grid');
  const hazardsList = root.querySelector<HTMLUListElement>('#hol-hazards-list');

  let currentIcs: { filename: string; content: string } | null = null;

  const render = () => {
    if (!startEl || !endEl || !regionEl || !resultBox) return;

    const evalRes = evaluateHolidayTrip({
      startDateIso: startEl.value,
      endDateIso: endEl.value,
      regionId: (regionEl.value as ClimateRegionId) || 'beijing_north',
    });

    resultBox.hidden = false;

    if (!evalRes.valid) {
      resultBox.dataset.tone = 'warn';
      const errMsg =
        evalRes.errorCode === 'end_before_start'
          ? labels.errorEndBeforeStart
          : evalRes.errorCode === 'range_too_long'
            ? labels.errorRangeTooLong
            : labels.errorInvalidDates;
      if (badgeEl) badgeEl.textContent = labels.tierLabels.extreme_red;
      if (titleEl) titleEl.textContent = errMsg;
      if (bodyEl) bodyEl.textContent = '';
      if (dayGrid) clearChildren(dayGrid);
      if (hazardsList) clearChildren(hazardsList);
      if (makeupEl) makeupEl.hidden = true;
      if (fairEl) fairEl.hidden = true;
      if (circular2026El) circular2026El.hidden = true;
      if (altitudeEl) altitudeEl.hidden = true;
      currentIcs = null;
      if (icsBtn) icsBtn.disabled = true;
      return;
    }

    const summary = labels.verdictSummary[evalRes.overallTier];
    resultBox.dataset.tone = evalRes.tone;
    if (badgeEl) badgeEl.textContent = labels.tierLabels[evalRes.overallTier];
    if (titleEl) titleEl.textContent = summary.title;
    if (bodyEl) bodyEl.textContent = summary.body;

    if (makeupEl) {
      clearChildren(makeupEl);
      const hasInRange = evalRes.makeupWorkdaysInRange.length > 0;
      const hasNearby = evalRes.nearbyMakeupBonuses.length > 0;
      if (hasInRange) {
        const bdi = document.createElement('bdi');
        bdi.setAttribute('dir', 'ltr');
        bdi.textContent = evalRes.makeupWorkdaysInRange.join(', ');
        makeupEl.append(document.createTextNode(`${labels.makeupBonusInRange} `), bdi);
      }
      if (hasInRange && hasNearby) {
        makeupEl.append(document.createTextNode(' · '));
      }
      if (hasNearby) {
        const bdi = document.createElement('bdi');
        bdi.setAttribute('dir', 'ltr');
        bdi.textContent = evalRes.nearbyMakeupBonuses.join(', ');
        makeupEl.append(document.createTextNode(`${labels.makeupBonusNearby} `), bdi);
      }
      makeupEl.hidden = !hasInRange && !hasNearby;
    }

    if (fairEl) {
      if (evalRes.tradeFairsInRange.length > 0) {
        const msgs = evalRes.tradeFairsInRange.map((f) =>
          labels.tradeFairAlertFmt
            .replace('{fair}', labels.fairNames[f.fairKey])
            .replace('{dates}', `${f.startIso}..${f.endIso}`),
        );
        fairEl.textContent = msgs.join(' ');
        fairEl.hidden = false;
      } else {
        fairEl.hidden = true;
      }
    }

    if (circular2026El) {
      circular2026El.textContent = labels.unverified2026CircularNote;
      circular2026El.hidden = !evalRes.includes2026UnverifiedHolidayMonth;
    }

    if (altitudeEl) {
      altitudeEl.textContent = labels.highAltitudeNonClinicalNote;
      altitudeEl.hidden = !evalRes.includesHighAltitudeNotice;
    }

    if (dayGrid) {
      clearChildren(dayGrid);
      for (const day of evalRes.days) {
        const cell = document.createElement('div');
        cell.className = 'heatmap-cell hol-day-tile';
        cell.dataset.tier = day.tier;

        const dateEl = document.createElement('strong');
        dateEl.setAttribute('dir', 'ltr');
        dateEl.className = 'bidi-ltr';
        dateEl.textContent = day.dateIso;

        const tagEl = document.createElement('span');
        tagEl.className = 'result-meta';
        if (day.holidayKey) {
          tagEl.textContent = labels.holidayNames[day.holidayKey];
        } else if (day.isMakeupWorkday) {
          tagEl.textContent = labels.tierLabels.makeup_workday_bonus;
        } else if (day.tradeFairKey) {
          tagEl.textContent = labels.fairNames[day.tradeFairKey];
        } else {
          tagEl.textContent = labels.tierLabels[day.tier];
        }

        cell.appendChild(dateEl);
        cell.appendChild(tagEl);
        dayGrid.appendChild(cell);
      }
    }

    if (hazardsList) {
      clearChildren(hazardsList);
      for (const h of evalRes.regionalHazards) {
        const li = document.createElement('li');
        li.textContent = labels.hazardLabels[h] || h;
        hazardsList.appendChild(li);
      }
    }

    // Build browser-local .ics event at 09:00 CST (01:00 UTC) on trip start date with a 7-day-ahead alarm (10,080 min)
    const startUtcMs = Date.parse(`${evalRes.startDateIso}T01:00:00Z`);
    const holidaysSummary =
      evalRes.overlappingHolidays.length > 0
        ? evalRes.overlappingHolidays.map((h) => `${h.holidayKey} (${h.startIso}..${h.endIso})`).join(', ')
        : 'No major verified Golden Week overlap';
    const ics = buildTicketReleaseIcs({
      uid: `g2c-holiday-${evalRes.startDateIso}-${evalRes.endDateIso}@go2china.space`,
      summary: `China Trip Crowd & Climate Check (${evalRes.startDateIso}..${evalRes.endDateIso})`,
      description: `Region: ${evalRes.regionId}\nOverall tier: ${evalRes.overallTier}\nOverlapping holidays: ${holidaysSummary}\nMake-up workdays: ${[...evalRes.makeupWorkdaysInRange, ...evalRes.nearbyMakeupBonuses].join(', ') || 'None'}\nVerify tickets on 12306 (T-14) and official attraction portals.`,
      url: 'https://go2china.space/tools/china-holiday-crowd-calendar',
      startUtcMs,
      durationMinutes: 30,
      alarmMinutesBefore: 10080, // 7 days ahead reminder
    });
    currentIcs = {
      filename: `china-holiday-plan-${evalRes.startDateIso}.ics`,
      content: ics,
    };
    if (icsBtn) icsBtn.disabled = false;
  };

  checkBtn?.addEventListener('click', render);
  [startEl, endEl, regionEl].forEach((el) => el?.addEventListener('change', render));
  icsBtn?.addEventListener('click', () => {
    if (!currentIcs) return;
    downloadTextFile(currentIcs.filename, currentIcs.content, 'text/calendar;charset=utf-8');
  });

  render();
}

onDomReady(initHolidayCrowdTool);
