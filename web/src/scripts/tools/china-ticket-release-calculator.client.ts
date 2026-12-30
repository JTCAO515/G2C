// Per-tool client bundle: Top 49 China Attractions Ticket Drop & Closure Calendar.
// Zero innerHTML, 9-language Intl.DateTimeFormat, ADR-0018 official-only lock, RFC 5545 .ics export.
import {
  calculateTicketRelease,
  filterAttractionRules,
  formatLocalTime,
  isOfficialOnlyRule,
  resolveFormatLocale,
  shiftIsoDate,
  todayInBeijing,
  type AttractionRule,
} from '../../lib/ticket-calculator';
import { buildTicketReleaseIcs } from '../../lib/ics';
import {
  clearChildren,
  downloadTextFile,
  onDomReady,
  syncQueryParam,
  updateOpenBridgeLink,
} from './dom-utils';

interface TicketClientLabels {
  locale: string;
  statusUpcoming: string;
  statusOpen: string;
  statusDateOnly: string;
  statusNoWindow: string;
  closedAlertTitle: string;
  closedHolidayNote: string;
  closedStrictNote: string;
  openDayBadge: string;
  passportAccepted: string;
  passportNotStated: string;
  icsUnavailable: string;
  notPublished: string;
  officialChannelLabel: string;
  officialOnlyBadge: string;
  officialPrimaryBadge: string;
  emptyLimitsNote: string;
  emptyNotesNote: string;
  showingCountTemplate: string;
  countdownFmt: string;
  weekdayNames: Record<string, string>;
  cityNames: Record<string, string>;
}

function initTicketCalculator(): void {
  const root = document.querySelector<HTMLElement>('[data-ticket-tool]');
  if (!root) return;

  const dataEl = document.querySelector<HTMLScriptElement>('#ticket-rules-data');
  const labelsEl = document.querySelector<HTMLScriptElement>('#ticket-labels-data');
  if (!dataEl?.textContent || !labelsEl?.textContent) return;

  const rules = JSON.parse(dataEl.textContent) as AttractionRule[];
  const labels = JSON.parse(labelsEl.textContent) as TicketClientLabels;

  const cityFilterEl = root.querySelector<HTMLSelectElement>('#ticket-city-filter');
  const searchEl = root.querySelector<HTMLInputElement>('#ticket-search');
  const countEl = root.querySelector<HTMLElement>('#ticket-filter-count');
  const selectEl = root.querySelector<HTMLSelectElement>('#ticket-attraction');
  const dateEl = root.querySelector<HTMLInputElement>('#ticket-date');
  const calcBtn = root.querySelector<HTMLButtonElement>('#ticket-calc-btn');
  const icsBtn = root.querySelector<HTMLButtonElement>('#ticket-ics-btn');
  const icsHint = root.querySelector<HTMLElement>('#ticket-ics-hint');
  const resultBox = root.querySelector<HTMLElement>('#ticket-result');
  const closedBanner = root.querySelector<HTMLElement>('#ticket-closed-banner');
  const policyBadge = root.querySelector<HTMLElement>('#ticket-policy-badge');
  const beijingOut = root.querySelector<HTMLElement>('#ticket-beijing-time');
  const localOut = root.querySelector<HTMLElement>('#ticket-local-time');
  const statusOut = root.querySelector<HTMLElement>('#ticket-status');
  const passportOut = root.querySelector<HTMLElement>('#ticket-passport');
  const channelLink = root.querySelector<HTMLAnchorElement>('#ticket-official-link');
  const limitsList = root.querySelector<HTMLUListElement>('#ticket-limits');
  const notesList = root.querySelector<HTMLUListElement>('#ticket-notes');
  const checkedOut = root.querySelector<HTMLElement>('#ticket-checked-on');

  if (dateEl && !dateEl.value) {
    dateEl.value = shiftIsoDate(todayInBeijing(), 10) || todayInBeijing();
  }

  const formatOptionLabel = (r: AttractionRule): string => {
    const city = labels.locale === 'zh' ? r.city.zh : labels.cityNames[r.city.en] || r.city.en;
    if (labels.locale === 'zh') {
      return `${city} — ${r.name.zh}`;
    }
    return `${city} — ${r.name.en} (${r.name.zh})`;
  };

  const populateFilteredSelect = (preserveId?: string) => {
    if (!selectEl) return;
    const filtered = filterAttractionRules(rules, {
      cityEn: cityFilterEl?.value || '',
      query: searchEl?.value || '',
    });
    const prev = preserveId || selectEl.value;
    clearChildren(selectEl);
    for (const r of filtered) {
      const opt = document.createElement('option');
      opt.value = r.id;
      opt.textContent = formatOptionLabel(r);
      selectEl.appendChild(opt);
    }
    if (prev && filtered.some((r) => r.id === prev)) {
      selectEl.value = prev;
    } else if (filtered.length > 0) {
      selectEl.value = filtered[0].id;
    }
    if (countEl) {
      countEl.textContent = labels.showingCountTemplate
        .replace('{shown}', String(filtered.length))
        .replace('{total}', String(rules.length));
    }
  };

  // Support deep links from /tickets/[attraction] -> ?attraction=<ruleId>
  const requestedAttraction = new URLSearchParams(window.location.search).get('attraction');
  if (selectEl && requestedAttraction && rules.some((r) => r.id === requestedAttraction)) {
    selectEl.value = requestedAttraction;
  }

  let currentIcsPayload: { filename: string; content: string } | null = null;
  let timerId: number | null = null;

  const renderList = (ul: HTMLUListElement | null, items: string[], fallbackEmpty: string) => {
    if (!ul) return;
    clearChildren(ul);
    const list = items.length > 0 ? items : [fallbackEmpty];
    for (const item of list) {
      const li = document.createElement('li');
      li.textContent = item;
      ul.appendChild(li);
    }
  };

  const compute = () => {
    if (!selectEl || !dateEl || !resultBox) return;
    const rule = rules.find((r) => r.id === selectEl.value) || rules[0];
    if (!rule) return;

    const res = calculateTicketRelease(rule, dateEl.value, Date.now());
    const officialOnly = isOfficialOnlyRule(rule);
    resultBox.hidden = false;

    if (policyBadge) {
      policyBadge.textContent = officialOnly
        ? labels.officialOnlyBadge
        : labels.officialPrimaryBadge;
      policyBadge.dataset.officialOnly = String(officialOnly);
    }

    if (closedBanner) {
      const dayLabel = labels.weekdayNames[res.weekday] || res.weekday;
      if (res.isNormallyClosed) {
        closedBanner.hidden = false;
        closedBanner.dataset.tone = 'closed';
        const holidayMsg = res.openOnPublicHolidays
          ? labels.closedHolidayNote
          : labels.closedStrictNote;
        closedBanner.textContent = `${labels.closedAlertTitle} (${dayLabel}). ${holidayMsg}`;
      } else {
        closedBanner.hidden = false;
        closedBanner.dataset.tone = 'open';
        closedBanner.textContent = `${dayLabel}: ${labels.openDayBadge}`;
      }
    }

    if (beijingOut) {
      if (res.releaseDateBeijing && res.releaseTimeBeijing) {
        beijingOut.textContent = `${res.releaseDateBeijing} ${res.releaseTimeBeijing} CST (UTC+8)`;
      } else if (res.releaseDateBeijing) {
        beijingOut.textContent = `${res.releaseDateBeijing} (${labels.notPublished})`;
      } else {
        beijingOut.textContent = labels.notPublished;
      }
    }

    if (localOut) {
      if (res.releaseUtcMs !== null) {
        const local = formatLocalTime(res.releaseUtcMs, resolveFormatLocale(labels.locale));
        localOut.textContent = `${local.formatted} (${local.timeZone})`;
      } else {
        localOut.textContent = '—';
      }
    }

    if (statusOut) {
      if (res.status === 'upcoming' && res.countdown) {
        const cd = labels.countdownFmt
          .replace('{d}', String(res.countdown.days))
          .replace('{h}', String(res.countdown.hours))
          .replace('{m}', String(res.countdown.minutes));
        statusOut.textContent = `${labels.statusUpcoming}: ${cd}`;
      } else if (res.status === 'open') {
        statusOut.textContent = labels.statusOpen;
      } else if (res.status === 'date_only') {
        statusOut.textContent = labels.statusDateOnly;
      } else {
        statusOut.textContent = labels.statusNoWindow;
      }
    }

    if (passportOut) {
      passportOut.textContent =
        rule.passport === 'accepted' ? labels.passportAccepted : labels.passportNotStated;
      passportOut.dataset.accepted = String(rule.passport === 'accepted');
    }

    if (channelLink) {
      channelLink.href = rule.official_channel.url;
      channelLink.textContent =
        labels.locale === 'zh'
          ? `${labels.officialChannelLabel}: ${rule.official_channel.name.zh}`
          : `${labels.officialChannelLabel}: ${rule.official_channel.name.en} (${rule.official_channel.name.zh})`;
    }

    if (checkedOut) {
      checkedOut.textContent = rule.checked_on;
    }

    const useZh = labels.locale === 'zh';
    const limitsItems = useZh && rule.limits.zh.length ? rule.limits.zh : rule.limits.en;
    const notesItems = useZh && rule.notes.zh.length ? rule.notes.zh : rule.notes.en;
    renderList(limitsList, limitsItems, labels.emptyLimitsNote);
    renderList(notesList, notesItems, labels.emptyNotesNote);

    // Sync zero-PII attraction ID to /r/open Universal Link bridge
    updateOpenBridgeLink(root, { att: rule.id });

    if (res.releaseUtcMs !== null && res.releaseDateBeijing && res.releaseTimeBeijing) {
      const icsContent = buildTicketReleaseIcs({
        uid: `${rule.id}-${res.visitDate}@go2china.space`,
        summary: `Ticket drop: ${rule.name.en} (${rule.name.zh})`,
        description: `Visit date: ${res.visitDate}\nBeijing release: ${res.releaseDateBeijing} ${res.releaseTimeBeijing} CST (UTC+8)\nOfficial channel: ${rule.official_channel.url}\nChecked on: ${rule.checked_on}\nAlways confirm latest rules on the official portal.`,
        url: rule.official_channel.url,
        startUtcMs: res.releaseUtcMs,
        durationMinutes: 15,
        alarmMinutesBefore: 30,
      });
      currentIcsPayload = {
        filename: `${rule.id.replace(/\./g, '-')}-${res.visitDate}.ics`,
        content: icsContent,
      };
      if (icsBtn) icsBtn.disabled = false;
      if (icsHint) icsHint.hidden = true;
    } else {
      currentIcsPayload = null;
      if (icsBtn) icsBtn.disabled = true;
      if (icsHint) {
        icsHint.hidden = false;
        icsHint.textContent = labels.icsUnavailable;
      }
    }
  };

  icsBtn?.addEventListener('click', () => {
    if (!currentIcsPayload) return;
    downloadTextFile(
      currentIcsPayload.filename,
      currentIcsPayload.content,
      'text/calendar;charset=utf-8',
    );
  });

  cityFilterEl?.addEventListener('change', () => {
    populateFilteredSelect();
    if (selectEl?.value) syncQueryParam('attraction', selectEl.value);
    compute();
  });
  searchEl?.addEventListener('input', () => {
    populateFilteredSelect();
    compute();
  });

  calcBtn?.addEventListener('click', compute);
  selectEl?.addEventListener('change', () => {
    if (selectEl.value) syncQueryParam('attraction', selectEl.value);
    compute();
  });
  dateEl?.addEventListener('change', compute);
  compute();

  if (timerId !== null) window.clearInterval(timerId);
  timerId = window.setInterval(() => {
    if (!document.hidden) compute();
  }, 60000);
}

onDomReady(initTicketCalculator);
