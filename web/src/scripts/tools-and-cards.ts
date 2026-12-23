// Progressive-enhancement interactivity for:
// 1) Embedded Chinese food allergy & diet card widget
// 2) China visa-free & 240-hour transit eligibility checker
// 3) China attraction ticket release countdown & pure frontend .ics export
// 4) Alipay & Weixin Pay foreign-card fee calculator + pre-trip checklist
// 5) China 14-city high-speed train vs flight door-to-door estimator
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
import { calculatePaymentFees } from '../lib/payment-fee';
import { estimateDoorToDoor, formatMinutesRange, type CorridorHubPair } from '../lib/train-vs-flight';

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

  // Support deep links from /tickets/[attraction] -> ?attraction=<ruleId>
  const requestedAttraction = new URLSearchParams(window.location.search).get('attraction');
  if (selectEl && requestedAttraction && rules.some((r) => r.id === requestedAttraction)) {
    selectEl.value = requestedAttraction;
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

function initFeeCalculator() {
  const root = document.querySelector<HTMLElement>('[data-fee-tool]');
  if (!root) return;

  const labelsEl = document.querySelector<HTMLScriptElement>('#fee-labels-data');
  if (!labelsEl?.textContent) return;
  const labels = JSON.parse(labelsEl.textContent) as {
    weixinWaivedLabel: string;
    weixinChargedLabel: string;
    weixinSplitBody: string;
    alipaySimLabel: string;
    alipayUnverifiedText: string;
    bankFxResultLabel: string;
    totalEstimateLabel: string;
    checklistProgressSuffix: string;
  };

  const amountInput = root.querySelector<HTMLInputElement>('#fee-amount');
  const fxInput = root.querySelector<HTMLInputElement>('#fee-bank-fx');
  const simToggle = root.querySelector<HTMLInputElement>('#fee-sim-toggle');
  const simFields = root.querySelector<HTMLElement>('#fee-sim-fields');
  const simThreshold = root.querySelector<HTMLInputElement>('#fee-sim-threshold');
  const simRate = root.querySelector<HTMLInputElement>('#fee-sim-rate');
  const calcBtn = root.querySelector<HTMLButtonElement>('#fee-calc-btn');
  const weixinCard = root.querySelector<HTMLElement>('#fee-weixin-card');
  const weixinTotal = root.querySelector<HTMLElement>('#fee-weixin-total');
  const weixinDetail = root.querySelector<HTMLElement>('#fee-weixin-detail');
  const weixinFx = root.querySelector<HTMLElement>('#fee-weixin-fx');
  const weixinSplit = root.querySelector<HTMLElement>('#fee-weixin-split');
  const alipayCard = root.querySelector<HTMLElement>('#fee-alipay-card');
  const alipayTotal = root.querySelector<HTMLElement>('#fee-alipay-total');
  const alipayDetail = root.querySelector<HTMLElement>('#fee-alipay-detail');

  const compute = () => {
    const simOn = Boolean(simToggle?.checked);
    if (simFields) simFields.hidden = !simOn;

    const res = calculatePaymentFees({
      amountRmb: Number(amountInput?.value),
      bankFxRatePct: Number(fxInput?.value),
      alipayCustomEnabled: simOn,
      alipayCustomThresholdRmb: Number(simThreshold?.value),
      alipayCustomRatePct: Number(simRate?.value),
    });

    if (!res.valid) {
      if (weixinTotal) weixinTotal.textContent = '—';
      if (alipayTotal) alipayTotal.textContent = '—';
      return;
    }

    if (weixinCard) weixinCard.dataset.tone = res.weixin.waived ? 'ok' : 'warn';
    if (weixinTotal) weixinTotal.textContent = `${labels.totalEstimateLabel}: ¥${res.weixin.totalRmb.toFixed(2)}`;
    if (weixinDetail) {
      weixinDetail.textContent = res.weixin.waived
        ? `${labels.weixinWaivedLabel}: ¥0.00`
        : `${labels.weixinChargedLabel}: ¥${res.weixin.appFeeRmb.toFixed(2)}`;
    }
    if (weixinFx) {
      weixinFx.textContent = `${labels.bankFxResultLabel}: ¥${res.bankFxFeeRmb.toFixed(2)}`;
    }
    if (weixinSplit) {
      weixinSplit.textContent = res.weixin.waived
        ? `1 × ¥${res.amountRmb.toFixed(2)} (¥0.00 fee)`
        : `${labels.weixinSplitBody} ${res.weixin.splitCount} bills ≤ ¥200 → est. ¥${res.weixin.splitSavingsRmb.toFixed(2)} app fee difference`;
    }

    if (res.alipaySimulation) {
      if (alipayCard) alipayCard.dataset.tone = 'info';
      if (alipayTotal) alipayTotal.textContent = `${labels.totalEstimateLabel}: ¥${res.alipaySimulation.totalRmb.toFixed(2)}`;
      if (alipayDetail) {
        alipayDetail.textContent = `${labels.alipaySimLabel} (≤ ¥${res.alipaySimulation.thresholdRmb} waived, else ${res.alipaySimulation.ratePct}%): ¥${res.alipaySimulation.appFeeRmb.toFixed(2)}`;
      }
    } else {
      if (alipayCard) alipayCard.dataset.tone = 'info';
      if (alipayTotal) alipayTotal.textContent = '—';
      if (alipayDetail) alipayDetail.textContent = labels.alipayUnverifiedText;
    }
  };

  calcBtn?.addEventListener('click', compute);
  amountInput?.addEventListener('input', compute);
  fxInput?.addEventListener('input', compute);
  simToggle?.addEventListener('change', compute);
  simThreshold?.addEventListener('input', compute);
  simRate?.addEventListener('input', compute);
  compute();

  const checklist = root.querySelector<HTMLElement>('[data-payment-checklist]');
  const progress = root.querySelector<HTMLElement>('#payment-checklist-progress');
  if (checklist && progress) {
    const boxes = Array.from(checklist.querySelectorAll<HTMLInputElement>('[data-check-item]'));
    const updateCount = () => {
      const done = boxes.filter((b) => b.checked).length;
      progress.textContent = `${done} / ${boxes.length} ${labels.checklistProgressSuffix}`;
    };
    boxes.forEach((b) => b.addEventListener('change', updateCount));
    updateCount();
  }
}

function initTransitEstimator() {
  const root = document.querySelector<HTMLElement>('[data-transit-tool]');
  if (!root) return;

  const dataEl = document.querySelector<HTMLScriptElement>('#transit-corridors-data');
  const labelsEl = document.querySelector<HTMLScriptElement>('#transit-labels-data');
  if (!dataEl?.textContent || !labelsEl?.textContent) return;

  const corridors = JSON.parse(dataEl.textContent) as CorridorHubPair[];
  const labels = JSON.parse(labelsEl.textContent) as {
    pickRailBadge: string;
    pickFlightBadge: string;
    pickEitherBadge: string;
    breakdownToHub: string;
    breakdownBuffer: string;
    breakdownInTransit: string;
    breakdownFromHub: string;
    hkNote: string;
    cityGuideLinkPrefix: string;
  };

  const selectEl = root.querySelector<HTMLSelectElement>('#transit-corridor');
  const bufferEl = root.querySelector<HTMLSelectElement>('#transit-buffer');
  const swapBtn = root.querySelector<HTMLButtonElement>('#transit-swap-btn');
  const dirLabel = root.querySelector<HTMLElement>('#transit-direction-label');
  const badgeEl = root.querySelector<HTMLElement>('#transit-pick-badge');
  const railTotal = root.querySelector<HTMLElement>('#transit-rail-total');
  const railHubs = root.querySelector<HTMLElement>('#transit-rail-hubs');
  const railBreak = root.querySelector<HTMLElement>('#transit-rail-breakdown');
  const flightTotal = root.querySelector<HTMLElement>('#transit-flight-total');
  const flightHubs = root.querySelector<HTMLElement>('#transit-flight-hubs');
  const flightBreak = root.querySelector<HTMLElement>('#transit-flight-breakdown');
  const hkNote = root.querySelector<HTMLElement>('#transit-hk-note');
  const reasonsUl = root.querySelector<HTMLUListElement>('#transit-reasons');
  const tradeoffEl = root.querySelector<HTMLElement>('#transit-tradeoff');
  const cityLinks = root.querySelector<HTMLElement>('#transit-city-links');

  const requestedPair = new URLSearchParams(window.location.search).get('pair');
  if (selectEl && requestedPair && corridors.some((c) => c.id === requestedPair)) {
    selectEl.value = requestedPair;
  }

  let reversed = false;

  const render = () => {
    if (!selectEl) return;
    const est = estimateDoorToDoor(selectEl.value, {
      reversed,
      relaxedBuffer: bufferEl?.value === 'relaxed',
    });
    if (!est) return;

    const c = est.corridor;
    if (dirLabel) dirLabel.textContent = `${est.originName} → ${est.destName}`;
    if (badgeEl) {
      badgeEl.textContent =
        c.defaultPick === 'rail'
          ? labels.pickRailBadge
          : c.defaultPick === 'flight'
            ? labels.pickFlightBadge
            : labels.pickEitherBadge;
    }
    if (railTotal) railTotal.textContent = formatMinutesRange(est.railTotalMin);
    if (railHubs) {
      railHubs.textContent = reversed
        ? `${c.railStationsB} → ${c.railStationsA}`
        : `${c.railStationsA} → ${c.railStationsB}`;
    }
    if (railBreak) {
      railBreak.textContent = `${labels.breakdownToHub} ${est.railBreakdown.toHub}m · ${labels.breakdownBuffer} ${est.railBreakdown.buffer}m · ${labels.breakdownInTransit} ${formatMinutesRange(est.railBreakdown.transit)} · ${labels.breakdownFromHub} ${est.railBreakdown.fromHub}m`;
    }
    if (flightTotal) flightTotal.textContent = formatMinutesRange(est.flightTotalMin);
    if (flightHubs) {
      flightHubs.textContent = reversed
        ? `${c.airportsB} → ${c.airportsA}`
        : `${c.airportsA} → ${c.airportsB}`;
    }
    if (flightBreak) {
      flightBreak.textContent = `${labels.breakdownToHub} ${est.flightBreakdown.toHub}m · ${labels.breakdownBuffer} ${est.flightBreakdown.buffer}m · ${labels.breakdownInTransit} ${formatMinutesRange(est.flightBreakdown.transit)} · ${labels.breakdownFromHub} ${est.flightBreakdown.fromHub}m`;
    }
    if (hkNote) hkNote.hidden = !c.crossBorderHk;
    if (reasonsUl) {
      clearChildren(reasonsUl);
      for (const r of c.reasons) {
        const li = document.createElement('li');
        li.textContent = r;
        reasonsUl.appendChild(li);
      }
    }
    if (tradeoffEl) tradeoffEl.textContent = c.tradeoff;
    if (cityLinks) {
      clearChildren(cityLinks);
      const pairs: Array<[string, string]> = [[c.cityA, c.cityAName]];
      if (c.cityB !== 'hong-kong') pairs.push([c.cityB, c.cityBName]);
      for (const [slug, name] of pairs) {
        const a = document.createElement('a');
        a.className = 'btn btn-glass btn-sm';
        a.href = `/cities/${slug}`;
        a.textContent = `${labels.cityGuideLinkPrefix} ${name} →`;
        cityLinks.appendChild(a);
      }
    }
  };

  swapBtn?.addEventListener('click', () => {
    reversed = !reversed;
    render();
  });
  selectEl?.addEventListener('change', () => {
    reversed = false;
    render();
  });
  bufferEl?.addEventListener('change', render);
  render();
}

function initW2Tools() {
  initAllergyWidget();
  initVisaChecker();
  initTicketCalculator();
  initFeeCalculator();
  initTransitEstimator();
}

if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', initW2Tools, { once: true });
} else {
  initW2Tools();
}
