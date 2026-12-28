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
import { buildTaxiCard, type TaxiPresetDestination } from '../lib/taxi-card';
import {
  calculateTaxRefund,
  type TaxRefundMode,
  type TaxRefundPayoutMethod,
  type TaxRefundRate,
} from '../lib/tax-refund';
import {
  evaluateEsimReadiness,
  type CarrierLockStatus,
  type DeviceRegionProfile,
  type UsageTier,
} from '../lib/esim-checker';
import { buildAllergyHalalCard, planAllergyCardCanvasLayout } from '../lib/allergy-card';
import { formatConciergeEmailPayload, hasSensitiveConciergePii } from '../lib/concierge';

function clearChildren(el: HTMLElement) {
  while (el.firstChild) {
    el.removeChild(el.firstChild);
  }
}

function syncQueryParam(key: string, value: string) {
  if (window.location.protocol === 'file:' || !window.history?.replaceState) return;
  try {
    const next = new URL(window.location.href);
    if (value) next.searchParams.set(key, value);
    else next.searchParams.delete(key);
    window.history.replaceState(null, '', next.pathname + next.search + next.hash);
  } catch {
    // Ignore history API restrictions in sandboxed origins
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
    if (selectEl.value) syncQueryParam('pair', selectEl.value);
    render();
  });
  bufferEl?.addEventListener('change', render);
  render();
}

function initTaxiCardTool() {
  const root = document.querySelector<HTMLElement>('[data-taxi-tool]');
  if (!root) return;

  const presetsEl = document.querySelector<HTMLScriptElement>('#taxi-presets-data');
  const labelsEl = document.querySelector<HTMLScriptElement>('#taxi-labels-data');
  if (!presetsEl?.textContent || !labelsEl?.textContent) return;

  const presets = JSON.parse(presetsEl.textContent) as Array<
    TaxiPresetDestination & { cityLocal?: string; nameLocal?: string }
  >;
  const labels = JSON.parse(labelsEl.textContent) as {
    emptyPreview: string;
    piiDetectedWarn: string;
  };

  const presetSelect = root.querySelector<HTMLSelectElement>('#taxi-preset');
  const destZhInput = root.querySelector<HTMLInputElement>('#taxi-dest-zh');
  const pinyinInput = root.querySelector<HTMLInputElement>('#taxi-pinyin');
  const addrInput = root.querySelector<HTMLInputElement>('#taxi-addr-zh');
  const refInput = root.querySelector<HTMLInputElement>('#taxi-ref-en');
  const phraseButtons = Array.from(root.querySelectorAll<HTMLButtonElement>('[data-taxi-phrase]'));
  const piiWarn = root.querySelector<HTMLElement>('#taxi-pii-warn');

  const outZh = root.querySelector<HTMLElement>('#taxi-preview-zh');
  const outPinyin = root.querySelector<HTMLElement>('#taxi-preview-pinyin');
  const outAddr = root.querySelector<HTMLElement>('#taxi-preview-addr');
  const outRef = root.querySelector<HTMLElement>('#taxi-preview-ref');
  const outPhrases = root.querySelector<HTMLUListElement>('#taxi-preview-phrases');
  const openBtn = root.querySelector<HTMLButtonElement>('#taxi-open-modal');

  const modal = document.querySelector<HTMLDialogElement>('#taxi-modal');
  const modalCard = document.querySelector<HTMLElement>('#taxi-modal-card');
  const modalZh = document.querySelector<HTMLElement>('#taxi-modal-zh');
  const modalPinyin = document.querySelector<HTMLElement>('#taxi-modal-pinyin');
  const modalAddr = document.querySelector<HTMLElement>('#taxi-modal-addr');
  const modalPhrases = document.querySelector<HTMLUListElement>('#taxi-modal-phrases');
  const flipBtn = document.querySelector<HTMLButtonElement>('#taxi-modal-flip');
  const closeBtn = document.querySelector<HTMLButtonElement>('#taxi-modal-close');

  const renderPhrases = (ul: HTMLUListElement | null, phrases: Array<{ zh: string; pinyin: string }>) => {
    if (!ul) return;
    clearChildren(ul);
    for (const p of phrases) {
      const li = document.createElement('li');
      li.textContent = `${p.zh} (${p.pinyin})`;
      ul.appendChild(li);
    }
    ul.hidden = phrases.length === 0;
  };

  const render = () => {
    const phraseIds = phraseButtons
      .filter((b) => b.getAttribute('aria-pressed') === 'true')
      .map((b) => b.dataset.taxiPhrase || '')
      .filter(Boolean);

    const card = buildTaxiCard({
      destinationZh: destZhInput?.value || '',
      pinyin: pinyinInput?.value || '',
      addressZh: addrInput?.value || '',
      referenceEn: refInput?.value || '',
      phraseIds,
    });

    if (piiWarn) {
      piiWarn.hidden = card.piiWarnings.length === 0;
      if (card.piiWarnings.length > 0) {
        piiWarn.textContent = labels.piiDetectedWarn;
      }
    }

    if (outZh) outZh.textContent = card.valid ? card.destinationZh : labels.emptyPreview;
    if (outPinyin) {
      outPinyin.textContent = card.pinyin;
      outPinyin.hidden = !card.pinyin;
    }
    if (outAddr) {
      outAddr.textContent = card.addressZh;
      outAddr.hidden = !card.addressZh;
    }
    if (outRef) {
      outRef.textContent = card.referenceEn;
      outRef.hidden = !card.referenceEn;
    }
    renderPhrases(outPhrases, card.selectedPhrases);
    if (openBtn) openBtn.disabled = !card.valid;

    return card;
  };

  presetSelect?.addEventListener('change', () => {
    const found = presets.find((p) => p.id === presetSelect.value);
    if (found) {
      if (destZhInput) destZhInput.value = found.nameZh;
      if (pinyinInput) pinyinInput.value = found.pinyin;
      if (addrInput) addrInput.value = found.addressZh;
      const cityLabel = found.cityLocal || found.cityEn;
      const nameLabel = found.nameLocal || found.nameEn;
      if (refInput) refInput.value = `${nameLabel} (${cityLabel})`;
    }
    render();
  });

  [destZhInput, pinyinInput, addrInput, refInput].forEach((el) => {
    el?.addEventListener('input', () => {
      if (presetSelect && el === destZhInput) presetSelect.value = '';
      render();
    });
  });

  phraseButtons.forEach((btn) => {
    btn.addEventListener('click', () => {
      const next = btn.getAttribute('aria-pressed') !== 'true';
      btn.setAttribute('aria-pressed', String(next));
      render();
    });
  });

  openBtn?.addEventListener('click', () => {
    const card = render();
    if (!card.valid || !modal) return;
    if (modalZh) modalZh.textContent = card.destinationZh;
    if (modalPinyin) {
      modalPinyin.textContent = card.pinyin;
      modalPinyin.hidden = !card.pinyin;
    }
    if (modalAddr) {
      modalAddr.textContent = card.addressZh;
      modalAddr.hidden = !card.addressZh;
    }
    renderPhrases(modalPhrases, card.selectedPhrases);
    modalCard?.classList.remove('is-flipped');
    flipBtn?.setAttribute('aria-pressed', 'false');
    modal.showModal();
  });

  flipBtn?.addEventListener('click', () => {
    if (!modalCard) return;
    const next = !modalCard.classList.contains('is-flipped');
    modalCard.classList.toggle('is-flipped', next);
    flipBtn.setAttribute('aria-pressed', String(next));
  });

  closeBtn?.addEventListener('click', () => modal?.close());
  modal?.addEventListener('click', (e) => {
    if (e.target === modal) modal.close();
  });

  render();
}

function initTaxRefundTool() {
  const root = document.querySelector<HTMLElement>('[data-tax-refund-tool]');
  if (!root) return;

  const labelsEl = document.querySelector<HTMLScriptElement>('#tax-labels-data');
  if (!labelsEl?.textContent) return;
  const labels = JSON.parse(labelsEl.textContent) as {
    eligibleBadge: string;
    belowMinBadge: string;
    effectiveRateLabel: string;
    payoutStatusCashOk: string;
    payoutStatusTransferOnly: string;
    inspectionMandatoryNote: string;
    inspectionRandomNote: string;
    instantWarningNote: string;
    belowMinHint: string;
  };

  const amountEl = root.querySelector<HTMLInputElement>('#tax-amount');
  const rateEl = root.querySelector<HTMLSelectElement>('#tax-rate');
  const feeEl = root.querySelector<HTMLInputElement>('#tax-agency-fee');
  const modeEl = root.querySelector<HTMLSelectElement>('#tax-mode');
  const payoutEl = root.querySelector<HTMLSelectElement>('#tax-payout');
  const calcBtn = root.querySelector<HTMLButtonElement>('#tax-calc-btn');

  const resultBox = root.querySelector<HTMLElement>('#tax-result');
  const badgeEl = root.querySelector<HTMLElement>('#tax-badge');
  const netOut = root.querySelector<HTMLElement>('#tax-net-out');
  const effOut = root.querySelector<HTMLElement>('#tax-eff-out');
  const grossOut = root.querySelector<HTMLElement>('#tax-gross-out');
  const payoutStatus = root.querySelector<HTMLElement>('#tax-payout-status');
  const inspectionNote = root.querySelector<HTMLElement>('#tax-inspection-note');
  const instantWarn = root.querySelector<HTMLElement>('#tax-instant-warn');

  const compute = () => {
    const rateVal: TaxRefundRate = rateEl?.value === '8' ? 8 : 11;
    const modeVal: TaxRefundMode =
      modeEl?.value === 'instant_in_store' ? 'instant_in_store' : 'airport_standard';
    const payoutVal: TaxRefundPayoutMethod = payoutEl?.value === 'cash' ? 'cash' : 'transfer';

    const res = calculateTaxRefund({
      purchaseAmountRmb: Number(amountEl?.value),
      refundRatePct: rateVal,
      agencyFeePct: Number(feeEl?.value),
      mode: modeVal,
      payoutMethod: payoutVal,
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
  };

  calcBtn?.addEventListener('click', compute);
  [amountEl, rateEl, feeEl, modeEl, payoutEl].forEach((el) => {
    el?.addEventListener('input', compute);
    el?.addEventListener('change', compute);
  });
  compute();
}

function initEsimCheckerTool() {
  const root = document.querySelector<HTMLElement>('[data-esim-tool]');
  if (!root) return;

  const labelsEl = document.querySelector<HTMLScriptElement>('#esim-labels-data');
  if (!labelsEl?.textContent) return;
  const labels = JSON.parse(labelsEl.textContent) as {
    verdicts: Record<string, { badge: string; title: string; body: string; nextStep: string }>;
    savingsLabel: string;
    plus86Heading?: string;
    plus86Body?: string;
  };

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
    if (tierOut) tierOut.textContent = `${res.suggestedDataTierGb} GB / ${res.recommendedDays}d`;
    if (estGbOut) estGbOut.textContent = `~${res.estimatedTotalGb} GB`;
    if (costOut) {
      costOut.textContent = `$${res.homeRoamingTotalUsd.toFixed(2)} vs $${res.esimPackEstimateUsd.toFixed(2)}`;
    }
    if (savingsOut) {
      const sign = res.estimatedSavingsUsd >= 0 ? '+' : '−';
      savingsOut.textContent = `${labels.savingsLabel}: ${sign}$${Math.abs(res.estimatedSavingsUsd).toFixed(2)}`;
    }
  };

  checkBtn?.addEventListener('click', compute);
  [deviceEl, lockEl, daysEl, usageEl, homeDailyEl, packUsdEl, ...smsRadios].forEach((el) => {
    el?.addEventListener('change', compute);
    el?.addEventListener('input', compute);
  });
  compute();
}

function initAllergyHalalTool() {
  const root = document.querySelector<HTMLElement>('[data-allergy-halal-tool]');
  if (!root) return;

  const labelsEl = document.querySelector<HTMLScriptElement>('#ah-labels-data');
  if (!labelsEl?.textContent) return;
  const labels = JSON.parse(labelsEl.textContent) as {
    emptyState: string;
    emergencyLineNote: string;
    safetyBody: string;
  };

  const chips = Array.from(root.querySelectorAll<HTMLButtonElement>('[data-ah-id]'));
  const severeToggle = root.querySelector<HTMLInputElement>('#ah-severe-toggle');
  const preview = root.querySelector<HTMLElement>('#ah-preview');
  const openBtn = root.querySelector<HTMLButtonElement>('#ah-open-modal');
  const downloadBtn = root.querySelector<HTMLButtonElement>('#ah-download-png');
  const clearBtn = root.querySelector<HTMLButtonElement>('#ah-clear-btn');

  const modal = document.querySelector<HTMLDialogElement>('#ah-modal');
  const modalCard = document.querySelector<HTMLElement>('#ah-modal-card');
  const modalMain = document.querySelector<HTMLElement>('#ah-modal-main');
  const modalPinyin = document.querySelector<HTMLElement>('#ah-modal-pinyin');
  const modalSub = document.querySelector<HTMLElement>('#ah-modal-sub');
  const modalSevere = document.querySelector<HTMLElement>('#ah-modal-severe');
  const flipBtn = document.querySelector<HTMLButtonElement>('#ah-modal-flip');
  const closeBtn = document.querySelector<HTMLButtonElement>('#ah-modal-close');

  const buildCurrent = () => {
    const selectedIds = chips
      .filter((b) => b.getAttribute('aria-pressed') === 'true')
      .map((b) => b.dataset.ahId || '')
      .filter(Boolean);
    return buildAllergyHalalCard({
      selectedIds,
      severeMode: Boolean(severeToggle?.checked),
    });
  };

  const render = () => {
    const card = buildCurrent();
    if (preview) {
      clearChildren(preview);
      if (!card.hasItems) {
        const p = document.createElement('p');
        p.className = 'allergy-empty';
        p.textContent = labels.emptyState;
        preview.appendChild(p);
      } else {
        const head = document.createElement('p');
        head.className = 'allergy-zh-head';
        head.lang = 'zh-CN';
        head.dir = 'ltr';
        head.textContent = card.headerZh;

        const main = document.createElement('p');
        main.className = 'allergy-zh-main';
        main.lang = 'zh-CN';
        main.dir = 'ltr';
        main.textContent = card.mainZh;

        const pin = document.createElement('p');
        pin.className = 'taxi-pinyin-out';
        pin.dir = 'ltr';
        pin.textContent = card.pinyinLine;

        const sub = document.createElement('p');
        sub.className = 'allergy-zh-sub';
        sub.lang = 'zh-CN';
        sub.dir = 'ltr';
        sub.textContent = card.crossContamZh;

        preview.append(head, main, pin, sub);
        if (card.severeZh) {
          const sev = document.createElement('p');
          sev.className = 'allergy-disclaimer';
          sev.lang = 'zh-CN';
          sev.dir = 'ltr';
          sev.textContent = card.severeZh;
          preview.appendChild(sev);
        }
      }
    }
    if (openBtn) openBtn.disabled = !card.hasItems;
    if (downloadBtn) downloadBtn.disabled = !card.hasItems;
    return card;
  };

  chips.forEach((chip) => {
    chip.addEventListener('click', () => {
      const next = chip.getAttribute('aria-pressed') !== 'true';
      chip.setAttribute('aria-pressed', String(next));
      render();
    });
  });

  severeToggle?.addEventListener('change', render);

  clearBtn?.addEventListener('click', () => {
    chips.forEach((c) => c.setAttribute('aria-pressed', 'false'));
    if (severeToggle) severeToggle.checked = false;
    render();
  });

  openBtn?.addEventListener('click', () => {
    const card = render();
    if (!card.hasItems || !modal) return;
    if (modalMain) modalMain.textContent = `${card.headerZh}\n\n${card.mainZh}`;
    if (modalPinyin) modalPinyin.textContent = card.pinyinLine;
    if (modalSub) modalSub.textContent = card.crossContamZh;
    if (modalSevere) {
      modalSevere.textContent = card.severeZh || labels.emergencyLineNote;
    }
    modalCard?.classList.remove('is-flipped');
    flipBtn?.setAttribute('aria-pressed', 'false');
    modal.showModal();
  });

  flipBtn?.addEventListener('click', () => {
    if (!modalCard) return;
    const next = !modalCard.classList.contains('is-flipped');
    modalCard.classList.toggle('is-flipped', next);
    flipBtn.setAttribute('aria-pressed', String(next));
  });

  downloadBtn?.addEventListener('click', () => {
    const card = render();
    if (!card.hasItems) return;
    const canvas = document.createElement('canvas');
    canvas.width = 1080;
    canvas.height = 1350;
    const ctx = canvas.getContext('2d');
    if (!ctx) return;

    // Pass 1: measure every wrapped paragraph monotonically and compute dynamic height
    // so 6+ (or all 15) items + severe emergency warning NEVER overlap or clip.
    const layout = planAllergyCardCanvasLayout(card, (sample, font) => {
      ctx.font = font;
      return ctx.measureText(sample).width;
    });

    canvas.width = layout.canvasWidth;
    canvas.height = layout.canvasHeight;

    ctx.fillStyle = '#FAF7F5';
    ctx.fillRect(0, 0, canvas.width, canvas.height);
    ctx.fillStyle = '#463549';
    ctx.fillRect(0, 0, canvas.width, layout.headerHeight);
    ctx.fillStyle = '#FFFFFF';
    ctx.font = 'bold 40px system-ui, -apple-system, sans-serif';
    ctx.fillText('Go2China · 饮食过敏与禁忌提示卡', layout.paddingX, 82);

    for (const block of layout.blocks) {
      ctx.fillStyle = block.fillStyle;
      ctx.font = block.font;
      for (const line of block.lines) {
        ctx.fillText(line.text, layout.paddingX, line.y);
      }
    }

    ctx.fillStyle = '#6B5C6E';
    ctx.font = layout.footerFont;
    ctx.fillText(layout.footerText, layout.paddingX, layout.footerY);

    const url = canvas.toDataURL('image/png');
    const a = document.createElement('a');
    a.href = url;
    a.download = 'go2china-allergy-halal-card.png';
    document.body.appendChild(a);
    a.click();
    a.remove();
  });

  closeBtn?.addEventListener('click', () => modal?.close());
  modal?.addEventListener('click', (e) => {
    if (e.target === modal) modal.close();
  });

  render();
}

function initConciergePage() {
  const root = document.querySelector<HTMLElement>('[data-concierge-page]');
  if (!root) return;

  const form = root.querySelector<HTMLFormElement>('#concierge-form');
  const tierSelect = root.querySelector<HTMLSelectElement>('#concierge-tier');
  const cityInput = root.querySelector<HTMLInputElement>('#concierge-city');
  const dateInput = root.querySelector<HTMLInputElement>('#concierge-date');
  const partyInput = root.querySelector<HTMLInputElement>('#concierge-party');
  const nameInput = root.querySelector<HTMLInputElement>('#concierge-name');
  const emailInput = root.querySelector<HTMLInputElement>('#concierge-email');
  const detailsInput = root.querySelector<HTMLTextAreaElement>('#concierge-details');
  const policyCheck = root.querySelector<HTMLInputElement>('#concierge-consent-policy');
  const boundaryCheck = root.querySelector<HTMLInputElement>('#concierge-consent-boundaries');
  const piiWarn = root.querySelector<HTMLElement>('#concierge-pii-warn');
  const copyBtn = root.querySelector<HTMLButtonElement>('#concierge-copy-btn');
  const mailtoLink = root.querySelector<HTMLAnchorElement>('#concierge-mailto-link');
  const statusEl = root.querySelector<HTMLElement>('#concierge-status');
  const previewEl = root.querySelector<HTMLElement>('#concierge-preview');

  root.querySelectorAll<HTMLAnchorElement>('[data-select-tier]').forEach((link) => {
    link.addEventListener('click', () => {
      const targetVal = link.dataset.selectTier;
      if (tierSelect && targetVal) {
        const match = Array.from(tierSelect.options).find((o) => o.value === targetVal);
        if (match) tierSelect.value = match.value;
      }
    });
  });

  let lastFormattedBody = '';

  const checkPii = () => {
    const risky = hasSensitiveConciergePii(
      `${detailsInput?.value || ''} ${nameInput?.value || ''} ${cityInput?.value || ''}`,
    );
    if (piiWarn) piiWarn.hidden = !risky;
    return risky;
  };

  detailsInput?.addEventListener('input', checkPii);

  form?.addEventListener('submit', (e) => {
    e.preventDefault();
    const city = (cityInput?.value || '').trim();
    const preferredDate = (dateInput?.value || '').trim();
    const travelerName = (nameInput?.value || '').trim();
    const contactEmail = (emailInput?.value || '').trim();
    const details = (detailsInput?.value || '').trim();

    if (!city || !preferredDate || !travelerName || !/^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/.test(contactEmail) || !details) {
      if (statusEl) {
        statusEl.textContent = 'Please fill in city, preferred date/time, your name, a valid email, and request details.';
      }
      return;
    }
    if (!policyCheck?.checked || !boundaryCheck?.checked) {
      if (statusEl) {
        statusEl.textContent = 'Please tick both policy and service-boundary consent checkboxes to continue.';
      }
      return;
    }
    if (checkPii()) {
      if (statusEl) {
        statusEl.textContent = 'Remove passport, card, CVV, or room numbers from your request before continuing.';
      }
      return;
    }

    const payload = formatConciergeEmailPayload({
      tierLabel: tierSelect?.value || '',
      city,
      preferredDate,
      partySize: partyInput?.value || '2',
      travelerName,
      contactEmail,
      details,
    });

    lastFormattedBody = `To: admin@go2china.space\nSubject: ${payload.subject}\n\n${payload.body}`;
    if (previewEl) {
      previewEl.hidden = false;
      previewEl.textContent = lastFormattedBody;
    }
    if (mailtoLink) {
      mailtoLink.href = payload.mailtoHref;
      mailtoLink.hidden = false;
    }
    if (copyBtn) copyBtn.disabled = false;
    if (statusEl) {
      statusEl.textContent = 'Structured request ready — click “Open in email app” or copy and send to admin@go2china.space.';
    }
  });

  copyBtn?.addEventListener('click', async () => {
    if (!lastFormattedBody) return;
    try {
      await navigator.clipboard.writeText(lastFormattedBody);
      if (statusEl) statusEl.textContent = 'Copied structured request to clipboard.';
    } catch {
      if (statusEl) statusEl.textContent = 'Select and copy the formatted request box below.';
    }
  });
}

function initW2Tools() {
  initAllergyWidget();
  initVisaChecker();
  initTicketCalculator();
  initFeeCalculator();
  initTransitEstimator();
  initTaxiCardTool();
  initTaxRefundTool();
  initEsimCheckerTool();
  initAllergyHalalTool();
  initConciergePage();
}

if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', initW2Tools, { once: true });
} else {
  initW2Tools();
}
