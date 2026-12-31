// Per-tool client bundle (T09): China 24-Hour Hotel & Police Accommodation Registration Checker.
// Security invariant: ZERO innerHTML / outerHTML / eval / storage writes / server uploads.
import {
  evaluateAccommodationRegistration,
  type AccommodationCityKey,
  type AccommodationStayType,
  type AccommodationVerdictStatus,
} from '../../lib/accommodation-reg';
import { buildTicketReleaseIcs } from '../../lib/ics';
import { clearChildren, downloadTextFile, onDomReady } from './dom-utils';

interface AccommodationClientLabels {
  deadlineLabel: string;
  homestayAskNote: string;
  reRegisterNote: string;
  verdicts: Record<AccommodationVerdictStatus, { badge: string; title: string; body: string }>;
  portalLabels: Record<string, string>;
  docItems: Record<'passport_entry' | 'host_id' | 'property_or_lease' | 'police_fallback', string>;
}

function initAccommodationRegTool(): void {
  const root = document.querySelector<HTMLElement>('[data-accom-24h-tool]');
  if (!root) return;

  const labelsEl = document.querySelector<HTMLScriptElement>('#accom-labels-data');
  if (!labelsEl?.textContent) return;
  const labels = JSON.parse(labelsEl.textContent) as AccommodationClientLabels;

  const stayRadios = Array.from(root.querySelectorAll<HTMLInputElement>('input[name="accom-stay"]'));
  const cityEl = root.querySelector<HTMLSelectElement>('#accom-city');
  const arrivalDateEl = root.querySelector<HTMLInputElement>('#accom-arrival-date');
  const arrivalTimeEl = root.querySelector<HTMLInputElement>('#accom-arrival-time');
  const changedDocEl = root.querySelector<HTMLInputElement>('#accom-changed-doc');
  const checkBtn = root.querySelector<HTMLButtonElement>('#accom-check-btn');
  const icsBtn = root.querySelector<HTMLButtonElement>('#accom-ics-btn');

  const resultBox = root.querySelector<HTMLElement>('#accom-result');
  const badgeEl = root.querySelector<HTMLElement>('#accom-badge');
  const titleEl = root.querySelector<HTMLElement>('#accom-title');
  const bodyEl = root.querySelector<HTMLElement>('#accom-body');
  const deadlineEl = root.querySelector<HTMLElement>('#accom-deadline');
  const extraNoteEl = root.querySelector<HTMLElement>('#accom-extra-note');
  const portalsWrap = root.querySelector<HTMLElement>('#accom-portals-wrap');
  const portalsList = root.querySelector<HTMLUListElement>('#accom-portals-list');
  const docsList = root.querySelector<HTMLUListElement>('#accom-docs-list');

  let currentIcs: { filename: string; content: string } | null = null;

  const render = () => {
    if (!cityEl || !resultBox) return;
    const stayType = (stayRadios.find((r) => r.checked)?.value as AccommodationStayType) || 'friends_family';

    const res = evaluateAccommodationRegistration({
      stayType,
      city: (cityEl.value as AccommodationCityKey) || 'beijing',
      arrivalDateIso: arrivalDateEl?.value || undefined,
      arrivalTimeLocal: arrivalTimeEl?.value || undefined,
      changedPassportOrAddress: Boolean(changedDocEl?.checked),
    });

    const copy = labels.verdicts[res.status];
    resultBox.hidden = false;
    resultBox.dataset.tone = res.tone;
    if (badgeEl) badgeEl.textContent = copy.badge;
    if (titleEl) titleEl.textContent = copy.title;
    if (bodyEl) bodyEl.textContent = copy.body;

    if (deadlineEl) {
      clearChildren(deadlineEl);
      if (res.mustSelfOrHostRegisterWithin24h && res.deadlineCstIso && res.deadlineCstTime) {
        deadlineEl.hidden = false;
        const tsBdi = document.createElement('bdi');
        tsBdi.setAttribute('dir', 'ltr');
        tsBdi.textContent = `${res.deadlineCstIso} ${res.deadlineCstTime} CST`;
        deadlineEl.append(document.createTextNode(`${labels.deadlineLabel}: `), tsBdi);
      } else {
        deadlineEl.hidden = true;
      }
    }

    const extraNotes: string[] = [];
    if (res.askHomestayTypeNote) extraNotes.push(labels.homestayAskNote);
    if (res.reRegisterTrigger) extraNotes.push(labels.reRegisterNote);
    if (extraNoteEl) {
      extraNoteEl.textContent = extraNotes.join(' ');
      extraNoteEl.hidden = extraNotes.length === 0;
    }

    if (portalsWrap) {
      portalsWrap.hidden = !res.mustSelfOrHostRegisterWithin24h;
    }
    if (portalsList) {
      clearChildren(portalsList);
      for (const p of res.portals) {
        const li = document.createElement('li');
        const a = document.createElement('a');
        a.href = p.url;
        a.rel = 'noopener noreferrer';
        a.target = '_blank';
        a.textContent = labels.portalLabels[p.id] || p.url;
        li.appendChild(a);
        portalsList.appendChild(li);
      }
    }

    if (docsList) {
      clearChildren(docsList);
      for (const dk of res.documentKeys) {
        const li = document.createElement('li');
        li.textContent = labels.docItems[dk];
        docsList.appendChild(li);
      }
    }

    if (res.mustSelfOrHostRegisterWithin24h && res.deadlineUtcMs && res.deadlineCstIso && res.deadlineCstTime) {
      const ics = buildTicketReleaseIcs({
        uid: `g2c-24h-reg-${cityEl.value}-${res.deadlineCstIso}@go2china.space`,
        summary: `China 24-Hour Accommodation Registration Deadline (Art. 39)`,
        description: `City: ${cityEl.value}\nStatutory 24-hour cutoff: ${res.deadlineCstIso} ${res.deadlineCstTime} CST (UTC+8)\nFile free online via s.nia.gov.cn / NIA 12367 or visit your local police station (派出所) if online filing fails.\nNIA 24/7 hotline: 12367.`,
        url: 'https://s.nia.gov.cn/',
        startUtcMs: res.deadlineUtcMs - 6 * 60 * 60 * 1000, // 6 hours before statutory 24h deadline
        durationMinutes: 60,
        alarmMinutesBefore: 120,
      });
      currentIcs = {
        filename: `china-24h-registration-${res.deadlineCstIso}.ics`,
        content: ics,
      };
      if (icsBtn) icsBtn.disabled = false;
    } else {
      currentIcs = null;
      if (icsBtn) icsBtn.disabled = true;
    }
  };

  checkBtn?.addEventListener('click', render);
  stayRadios.forEach((r) => r.addEventListener('change', render));
  [cityEl, arrivalDateEl, arrivalTimeEl, changedDocEl].forEach((el) => {
    el?.addEventListener('change', render);
  });
  icsBtn?.addEventListener('click', () => {
    if (!currentIcs) return;
    downloadTextFile(currentIcs.filename, currentIcs.content, 'text/calendar;charset=utf-8');
  });

  render();
}

onDomReady(initAccommodationRegTool);
