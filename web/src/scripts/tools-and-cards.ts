// Progressive-enhancement interactivity for:
// 1) Embedded Chinese food allergy & diet card widget
// 2) China visa-free & 240-hour transit eligibility checker
// 3) China attraction ticket release countdown & pure frontend .ics export
//
// Security invariant: ZERO innerHTML / outerHTML / document.write / eval. All DOM writes use
// textContent and createElement.
import { evaluateVisaEligibility, type ArrivalRulesData, type OnwardAnswer } from '../lib/visa-checker';
import {
  calculateTicketRelease,
  formatLocalTime,
  shiftIsoDate,
  todayInBeijing,
  type AttractionRule,
} from '../lib/ticket-calculator';
import { buildTicketReleaseIcs } from '../lib/ics';

function clearChildren(el: HTMLElement) {
  while (el.firstChild) {
    el.removeChild(el.firstChild);
  }
}

function initAllergyWidget() {
  const root = document.querySelector<HTMLElement>('[data-allergy-widget]');
  if (!root) return;

  const buttons = Array.from(root.querySelectorAll<HTMLButtonElement>('[data-allergen-zh]'));
  const severeToggle = root.querySelector<HTMLInputElement>('[data-allergy-severe]');
  const preview = root.querySelector<HTMLElement>('[data-allergy-preview]');
  const modal = document.querySelector<HTMLDialogElement>('#allergy-modal');
  const modalMain = document.querySelector<HTMLElement>('#allergy-modal-text');
  const modalSub = document.querySelector<HTMLElement>('#allergy-modal-sub');
  const openBtn = root.querySelector<HTMLButtonElement>('[data-allergy-open]');
  const clearBtn = root.querySelector<HTMLButtonElement>('[data-allergy-clear]');
  const closeBtn = document.querySelector<HTMLButtonElement>('#allergy-modal-close');

  const headerZh = root.dataset.headerZh || '我有饮食禁忌，请帮我确认：';
  const prefixZh = root.dataset.prefixZh || '我不能吃：';
  const warningZh = root.dataset.warningZh || '';
  const severeZh = root.dataset.severeZh || '';
  const emptyText = root.dataset.emptyText || '';

  const buildText = () => {
    const picked = buttons
      .filter((b) => b.getAttribute('aria-pressed') === 'true')
      .map((b) => b.dataset.allergenZh || '')
      .filter(Boolean);

    if (!picked.length) {
      return { hasItems: false, main: '', sub: '' };
    }
    const lines = [`${prefixZh}${picked.join('、')}。`];
    if (severeToggle?.checked && severeZh) {
      lines.push(severeZh);
    }
    return {
      hasItems: true,
      main: lines.join('\n'),
      sub: warningZh,
    };
  };

  const render = () => {
    const { hasItems, main, sub } = buildText();
    if (preview) {
      clearChildren(preview);
      if (!hasItems) {
        const p = document.createElement('p');
        p.className = 'allergy-empty';
        p.textContent = emptyText;
        preview.appendChild(p);
      } else {
        const head = document.createElement('p');
        head.className = 'allergy-zh-head';
        head.textContent = headerZh;
        const body = document.createElement('p');
        body.className = 'allergy-zh-main';
        body.textContent = main;
        const foot = document.createElement('p');
        foot.className = 'allergy-zh-sub';
        foot.textContent = sub;
        preview.append(head, body, foot);
      }
    }
    if (openBtn) {
      openBtn.disabled = !hasItems;
    }
  };

  buttons.forEach((btn) => {
    btn.addEventListener('click', () => {
      const next = btn.getAttribute('aria-pressed') !== 'true';
      btn.setAttribute('aria-pressed', String(next));
      render();
    });
  });

  severeToggle?.addEventListener('change', render);

  clearBtn?.addEventListener('click', () => {
    buttons.forEach((b) => b.setAttribute('aria-pressed', 'false'));
    if (severeToggle) severeToggle.checked = false;
    render();
  });

  openBtn?.addEventListener('click', () => {
    const { hasItems, main, sub } = buildText();
    if (!hasItems || !modal || !modalMain || !modalSub) return;
    modalMain.textContent = `${headerZh}\n\n${main}`;
    modalSub.textContent = sub;
    modal.showModal();
  });

  closeBtn?.addEventListener('click', () => modal?.close());
  modal?.addEventListener('click', (e) => {
    if (e.target === modal) modal.close();
  });

  render();
}

function initVisaChecker() {
  const root = document.querySelector<HTMLElement>('[data-visa-tool]');
  if (!root) return;

  const dataEl = document.querySelector<HTMLScriptElement>('#visa-rules-data');
  const copyEl = document.querySelector<HTMLScriptElement>('#visa-outcomes-data');
  if (!dataEl?.textContent || !copyEl?.textContent) return;

  const rules = JSON.parse(dataEl.textContent) as ArrivalRulesData;
  const outcomes = JSON.parse(copyEl.textContent) as Record<
    string,
    { badge: string; title: string; body: string; tone: 'ok' | 'warn' | 'info' }
  >;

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

  const evaluate = () => {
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
    resultBox.hidden = false;
    resultBox.dataset.tone = template.tone;
    badgeEl.textContent = template.badge;
    titleEl.textContent = res.countryNameEn
      ? `${res.countryNameEn} (${res.stayDays}d): ${template.title}`
      : template.title;
    bodyEl.textContent = template.body;

    const metaParts: string[] = [];
    if (res.maxStayDays !== null) metaParts.push(`Max: ${res.maxStayDays} days`);
    if (res.validFrom) metaParts.push(`From: ${res.validFrom}`);
    if (res.validUntil) metaParts.push(`Valid until: ${res.validUntil}`);
    metaParts.push(`Checked: ${res.checkedAt}`);
    metaEl.textContent = metaParts.join(' · ');

    clearChildren(sourcesEl);
    for (const s of res.sources.slice(0, 4)) {
      const li = document.createElement('li');
      const a = document.createElement('a');
      a.href = s.url;
      a.rel = 'noopener noreferrer';
      a.target = '_blank';
      a.textContent = s.publisher.en;
      li.appendChild(a);
      sourcesEl.appendChild(li);
    }
  };

  checkBtn?.addEventListener('click', evaluate);
  countrySelect?.addEventListener('change', () => {
    if (countrySelect.value) evaluate();
  });
  daysInput?.addEventListener('change', () => {
    if (countrySelect?.value) evaluate();
  });
  onwardRadios.forEach((r) =>
    r.addEventListener('change', () => {
      if (countrySelect?.value) evaluate();
    }),
  );
}

function initTicketCalculator() {
  const root = document.querySelector<HTMLElement>('[data-ticket-tool]');
  if (!root) return;

  const dataEl = document.querySelector<HTMLScriptElement>('#ticket-rules-data');
  const labelsEl = document.querySelector<HTMLScriptElement>('#ticket-labels-data');
  if (!dataEl?.textContent || !labelsEl?.textContent) return;

  const rules = JSON.parse(dataEl.textContent) as AttractionRule[];
  const labels = JSON.parse(labelsEl.textContent) as {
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
    weekdayNames: Record<string, string>;
  };

  const selectEl = root.querySelector<HTMLSelectElement>('#ticket-attraction');
  const dateEl = root.querySelector<HTMLInputElement>('#ticket-date');
  const calcBtn = root.querySelector<HTMLButtonElement>('#ticket-calc-btn');
  const icsBtn = root.querySelector<HTMLButtonElement>('#ticket-ics-btn');
  const icsHint = root.querySelector<HTMLElement>('#ticket-ics-hint');
  const resultBox = root.querySelector<HTMLElement>('#ticket-result');
  const closedBanner = root.querySelector<HTMLElement>('#ticket-closed-banner');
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

  let currentIcsPayload: { filename: string; content: string } | null = null;
  let timerId: number | null = null;

  const renderList = (ul: HTMLUListElement | null, items: string[]) => {
    if (!ul) return;
    clearChildren(ul);
    for (const item of items) {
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
    resultBox.hidden = false;

    if (closedBanner) {
      const dayLabel = labels.weekdayNames[res.weekday] || res.weekday;
      if (res.isNormallyClosed) {
        closedBanner.hidden = false;
        closedBanner.dataset.tone = 'closed';
        const holidayMsg = res.openOnPublicHolidays ? labels.closedHolidayNote : labels.closedStrictNote;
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
        const localLocale = labels.locale === 'ja' ? 'ja-JP' : labels.locale === 'ko' ? 'ko-KR' : 'en-US';
        const local = formatLocalTime(res.releaseUtcMs, localLocale);
        localOut.textContent = `${local.formatted} (${local.timeZone})`;
      } else {
        localOut.textContent = '—';
      }
    }

    if (statusOut) {
      if (res.status === 'upcoming' && res.countdown) {
        statusOut.textContent = `${labels.statusUpcoming}: ${res.countdown.days}d ${res.countdown.hours}h ${res.countdown.minutes}m`;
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
      channelLink.textContent = `${labels.officialChannelLabel}: ${rule.official_channel.name.en} (${rule.official_channel.name.zh})`;
    }

    if (checkedOut) {
      checkedOut.textContent = rule.checked_on;
    }

    renderList(limitsList, rule.limits.en);
    renderList(notesList, rule.notes.en);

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
    const blob = new Blob([currentIcsPayload.content], { type: 'text/calendar;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = currentIcsPayload.filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  });

  calcBtn?.addEventListener('click', compute);
  selectEl?.addEventListener('change', compute);
  dateEl?.addEventListener('change', compute);
  compute();

  if (timerId !== null) window.clearInterval(timerId);
  timerId = window.setInterval(() => {
    if (!document.hidden) compute();
  }, 60000);
}

function initW2Tools() {
  initAllergyWidget();
  initVisaChecker();
  initTicketCalculator();
}

if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', initW2Tools, { once: true });
} else {
  initW2Tools();
}
