// Interactive browser island for #B01 Transit Flash (go2china.space/layover).
// 100% deterministic client-side computation, zero LLM calls, zero innerHTML/unsafe DOM sinks.
// Fully localized across all 9 locales (en/zh/ja/ko/fr/es/ru/de/ar RTL) via embedded locale pack.

import {
  LAYOVER_HUBS,
  evaluateLayoverFlash,
  formatDurationHM,
  type LayoverHubCode,
} from '../lib/layover-flash';
import type { ArrivalRulesData } from '../lib/visa-checker';
import type { LayoverFlashLocaleCopy } from '../data/layover-flash-i18n';

function el<K extends keyof HTMLElementTagNameMap>(
  tag: K,
  className?: string,
  text?: string,
): HTMLElementTagNameMap[K] {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function initLayoverFlash(): void {
  const root = document.querySelector<HTMLElement>('[data-layover-root]');
  const dataEl = document.getElementById('layover-i18n-data');
  const rulesEl = document.getElementById('layover-rules-data');
  if (!root || !dataEl) return;

  const copy = JSON.parse(dataEl.textContent || '{}') as LayoverFlashLocaleCopy;
  const arrivalRules = rulesEl ? (JSON.parse(rulesEl.textContent || 'null') as ArrivalRulesData | null) : null;

  const disclaimerText = document.getElementById('layover-disclaimer-text');
  const terminalNoteEl = document.getElementById('layover-terminal-note');

  const hubButtons = Array.from(root.querySelectorAll<HTMLButtonElement>('[data-hub-code]'));
  const terminalSelect = document.getElementById('layover-terminal') as HTMLSelectElement | null;
  const nationalitySelect = document.getElementById('layover-nationality') as HTMLSelectElement | null;
  const arrivalInput = document.getElementById('layover-arrival') as HTMLInputElement | null;
  const departureInput = document.getElementById('layover-departure') as HTMLInputElement | null;
  const delayInput = document.getElementById('layover-delay') as HTMLInputElement | null;
  const transferInput = document.getElementById('layover-transfer') as HTMLInputElement | null;
  const routeTypeSelect = document.getElementById('layover-route-type') as HTMLSelectElement | null;
  const bagsThroughInput = document.getElementById('layover-bags-through') as HTMLInputElement | null;
  const luggageStorageInput = document.getElementById('layover-luggage-storage') as HTMLInputElement | null;

  const resultCard = document.getElementById('layover-result-card');
  const statusTitle = document.getElementById('layover-status-title');
  const statusDesc = document.getElementById('layover-status-desc');
  const outTurnback = document.getElementById('layover-out-turnback');
  const outAlert = document.getElementById('layover-out-alert');
  const outCityArrival = document.getElementById('layover-out-city-arrival');
  const outNetWindow = document.getElementById('layover-out-net-window');
  const outFormula = document.getElementById('layover-out-formula');
  const expressSummary = document.getElementById('layover-express-summary');

  const airsideSection = document.getElementById('layover-airside-section');
  const airsideList = document.getElementById('layover-airside-list');
  const luggageList = document.getElementById('layover-luggage-list');
  const routesSection = document.getElementById('layover-routes-section');
  const routesList = document.getElementById('layover-routes-list');
  const unbundledTbody = document.getElementById('layover-unbundled-tbody');

  const openDriverBtn = document.getElementById('layover-open-driver-card');
  const driverDialog = document.getElementById('layover-driver-dialog') as HTMLDialogElement | null;
  const closeDriverBtn = document.getElementById('layover-driver-close');
  const speakDriverBtn = document.getElementById('layover-driver-speak');
  const bfGreeting = document.getElementById('layover-bf-greeting');
  const bfMain = document.getElementById('layover-bf-main');
  const bfAddress = document.getElementById('layover-bf-address');
  const bfNote = document.getElementById('layover-bf-note');
  const bfClosing = document.getElementById('layover-bf-closing');

  let activeHub: LayoverHubCode = 'PVG';

  function syncHubTerminals(hubCode: LayoverHubCode): void {
    if (!terminalSelect) return;
    const spec = LAYOVER_HUBS[hubCode];
    const options = spec.terminals.map((term) => {
      const opt = document.createElement('option');
      opt.value = term;
      opt.textContent = term;
      opt.selected = term === spec.defaultTerminal;
      return opt;
    });
    terminalSelect.replaceChildren(...options);
    if (transferInput) {
      transferInput.value = String(spec.defaultLiveTransferMins);
    }
  }

  function render(): void {
    const rawDelay = delayInput?.value.trim() ?? '';
    const rawTransfer = transferInput?.value.trim() ?? '';
    const result = evaluateLayoverFlash(
      {
        hubCode: activeHub,
        terminal: terminalSelect?.value,
        nationalityCode: nationalitySelect?.value || 'OTHER',
        arrivalClock: arrivalInput?.value || '08:00',
        nextDepartureClock: departureInput?.value || '18:00',
        arrivalDelayMins: rawDelay === '' ? 0 : Number(rawDelay),
        liveTransferMins:
          rawTransfer === '' ? LAYOVER_HUBS[activeHub].defaultLiveTransferMins : Number(rawTransfer),
        bagsCheckedThrough: bagsThroughInput ? bagsThroughInput.checked : true,
        usesLuggageStorage: luggageStorageInput ? luggageStorageInput.checked : true,
        isRoundtripACnA: routeTypeSelect?.value === 'roundtrip_a_cn_a',
      },
      arrivalRules,
    );

    const hubCopy = copy.hubs[result.hub.code];

    // Switch Mainland vs HKG SAR immigration disclaimer
    if (disclaimerText) {
      disclaimerText.textContent = result.hub.isMainlandCn ? copy.borderDisclaimer : copy.hkgDisclaimer;
    }

    // Show terminal-specific ground-transit guidance (e.g., CAN T2 Line 3 vs T3 GTC / Gaozeng shuttle)
    if (terminalNoteEl) {
      const note = hubCopy?.terminalNotes?.[result.terminal] || '';
      terminalNoteEl.textContent = note;
      terminalNoteEl.hidden = !note;
    }

    if (resultCard) {
      resultCard.classList.toggle('layover-result--go', result.canEnterCity);
      resultCard.classList.toggle('layover-result--stop', !result.canEnterCity);
    }
    if (statusTitle) {
      statusTitle.textContent = result.canEnterCity ? copy.statusGoTitle : copy.statusStayTitle;
    }
    if (statusDesc) {
      if (result.canEnterCity) {
        statusDesc.textContent = result.hub.isMainlandCn ? copy.statusGoDesc : copy.statusGoHkgDesc;
      } else if (result.blockReasons.includes('layover_exceeds_24h')) {
        statusDesc.textContent = copy.statusStayOver24hDesc;
      } else if (result.blockReasons.includes('roundtrip_a_cn_a_ineligible_for_transit')) {
        statusDesc.textContent = copy.statusStayACnADesc;
      } else if (
        result.blockReasons.includes('nationality_not_verified_fail_closed') ||
        result.blockReasons.includes('visa_not_eligible_fail_closed')
      ) {
        statusDesc.textContent = copy.statusStayVisaDesc;
      } else {
        statusDesc.textContent = copy.statusStayShortDesc;
      }
    }

    if (outTurnback) {
      outTurnback.textContent = result.latestTurnbackClock ?? copy.turnbackInfeasibleLabel;
      outTurnback.dir = result.latestTurnbackClock ? 'ltr' : 'auto';
    }
    if (outAlert) {
      outAlert.textContent = result.turnbackAlertClock ?? copy.turnbackInfeasibleLabel;
      outAlert.dir = result.turnbackAlertClock ? 'ltr' : 'auto';
    }
    if (outCityArrival) {
      outCityArrival.textContent = result.earliestCityArrivalClock;
      outCityArrival.dir = 'ltr';
    }
    if (outNetWindow) {
      outNetWindow.textContent = formatDurationHM(result.netCityWindowMins);
      outNetWindow.dir = 'ltr';
    }

    if (outFormula) {
      const headingStrong = el('strong', undefined, `${copy.formulaHeading}: `);
      const templateSpan = document.createTextNode(`${copy.formulaTemplate} · `);
      const mathSpan = el(
        'span',
        undefined,
        `−${result.intlCheckinSecurityBufferMins}m − ${result.bufferedReturnTransferMins}m (${result.liveTransferMins}m×1.35) − ${result.luggagePickupMins}m = −${result.totalReturnDeductionMins}m`,
      );
      mathSpan.dir = 'ltr';
      outFormula.replaceChildren(headingStrong, templateSpan, mathSpan);
    }

    if (expressSummary) {
      const railName = hubCopy?.expressName || result.hub.expressOperator;
      const prefix = document.createTextNode(`${railName} · ${copy.lastTrainLabel}: `);
      const lastStrong = el('strong', undefined, result.hub.lastExpressToAirport);
      lastStrong.dir = 'ltr';
      expressSummary.replaceChildren(prefix, lastStrong);
    }

    // Airside fail-closed section
    if (airsideSection) {
      airsideSection.hidden = result.canEnterCity;
    }
    if (airsideList) {
      const cards = result.hub.airsideOptions.map((opt) => {
        const locAir = hubCopy?.airside?.[opt.id];
        const card = el('div', 'layover-mini-card');
        const locP = el('p', 'layover-meta', opt.location);
        locP.dir = 'ltr';
        const priceP = el('p', 'layover-price-anchor', `${opt.priceAnchor} · ${opt.sellerName}`);
        priceP.dir = 'ltr';
        card.append(
          el('strong', undefined, locAir?.name || opt.id),
          locP,
          el('p', undefined, locAir?.detail || ''),
          priceP,
        );
        return card;
      });
      airsideList.replaceChildren(...cards);
    }

    // Luggage spots
    if (luggageList) {
      const spots = result.hub.luggageSpots.map((spot) => {
        const locLug = hubCopy?.luggage?.[spot.id];
        const card = el('div', 'layover-mini-card');
        const head = el('div', 'layover-mini-head');
        const term = el('strong', undefined, spot.terminal);
        term.dir = 'ltr';
        head.append(term);
        if (spot.qrLockerSupported) {
          head.append(el('span', 'verified-chip', copy.luggageQrBadge));
        }
        const meta = el('p', 'layover-meta', `${spot.hours} · ${spot.priceAnchor}`);
        meta.dir = 'ltr';
        card.append(
          head,
          el('p', undefined, locLug?.location || ''),
          meta,
          el('p', 'layover-meta', locLug?.qrNote || ''),
        );
        return card;
      });
      luggageList.replaceChildren(...spots);
    }

    // Express 15-min radius micro-routes
    if (routesSection) {
      routesSection.classList.toggle('layover-section--muted', !result.canEnterCity);
    }
    if (routesList) {
      const routeCards = result.hub.microRoutes.map((route) => {
        const locRoute = hubCopy?.routes?.[route.id];
        const isRec = result.recommendedRoute?.tierHours === route.tierHours;
        const card = el('div', isRec ? 'layover-mini-card layover-mini-card--active' : 'layover-mini-card');
        const head = el('div', 'layover-mini-head');
        const tier = el('strong', undefined, `${route.tierHours}h`);
        tier.dir = 'ltr';
        head.append(tier);
        if (isRec) {
          head.append(el('span', 'verified-chip', copy.routeRecommendedBadge));
        }
        const radiusP = el('p', 'layover-meta');
        const radiusVal = el('span', undefined, `≤${route.maxRadiusFromExpressMins} min`);
        radiusVal.dir = 'ltr';
        radiusP.append(document.createTextNode(`${copy.routeRadiusLabel}: `), radiusVal);

        const ul = el('ul', 'layover-stops');
        for (const st of locRoute?.stops || []) {
          ul.append(el('li', undefined, st));
        }
        const foodP = el('p', 'layover-meta');
        foodP.append(
          el('strong', undefined, `${copy.routeFoodLabel}: `),
          document.createTextNode(locRoute?.food || ''),
        );
        card.append(
          head,
          el('h3', undefined, locRoute?.title || route.id),
          el('p', 'layover-meta', locRoute?.corridor || ''),
          radiusP,
          ul,
          foodP,
        );
        return card;
      });
      routesList.replaceChildren(...routeCards);
    }

    // ADR-0018 unbundled separate-seller table (free L0 tool, zero fictitious digital SKUs)
    if (unbundledTbody) {
      const rows = result.unbundledItems.map((item) => {
        const locItem = copy.unbundledItems?.[item.itemId];
        const tr = document.createElement('tr');
        const tdTitle = document.createElement('td');
        tdTitle.append(el('strong', undefined, locItem?.title || item.itemId));
        const tdSeller = el('td', undefined, item.sellerName);
        tdSeller.dir = 'ltr';
        const tdPrice = el('td', undefined, item.priceAnchor);
        tdPrice.dir = 'ltr';
        const tdTerms = el('td', undefined, locItem?.terms || '');
        tr.append(tdTitle, tdSeller, tdPrice, tdTerms);
        return tr;
      });
      unbundledTbody.replaceChildren(...rows);
    }

    // Pure Simplified Chinese BrightFace Driver Card
    if (bfGreeting) bfGreeting.textContent = result.driverCard.greetingZh;
    if (bfMain) bfMain.textContent = result.driverCard.mainZh;
    if (bfAddress) bfAddress.textContent = result.driverCard.addressZh;
    if (bfNote) bfNote.textContent = result.driverCard.noteZh;
    if (bfClosing) bfClosing.textContent = result.driverCard.closingZh;
  }

  for (const btn of hubButtons) {
    btn.addEventListener('click', () => {
      const code = btn.getAttribute('data-hub-code') as LayoverHubCode | null;
      if (!code || !LAYOVER_HUBS[code]) return;
      activeHub = code;
      for (const other of hubButtons) {
        other.setAttribute('aria-pressed', other === btn ? 'true' : 'false');
      }
      syncHubTerminals(code);
      const ctaAnchor = root.querySelector<HTMLAnchorElement>(
        '[data-cta-channel="app-universal-link"] a[href^="/r/open"]',
      );
      if (ctaAnchor) {
        try {
          const u = new URL(ctaAnchor.getAttribute('href') || '/r/open', 'https://go2china.space');
          u.searchParams.set('hub', code);
          ctaAnchor.setAttribute('href', `/r/open?${u.searchParams.toString()}`);
        } catch {
          // Keep SSR href
        }
      }
      render();
    });
  }

  for (const control of [
    terminalSelect,
    nationalitySelect,
    arrivalInput,
    departureInput,
    delayInput,
    transferInput,
    routeTypeSelect,
    bagsThroughInput,
    luggageStorageInput,
  ]) {
    control?.addEventListener('input', render);
    control?.addEventListener('change', render);
  }

  function stopSpeech(): void {
    if (typeof window !== 'undefined' && 'speechSynthesis' in window) {
      window.speechSynthesis.cancel();
    }
  }

  openDriverBtn?.addEventListener('click', () => {
    driverDialog?.showModal();
  });

  closeDriverBtn?.addEventListener('click', () => {
    stopSpeech();
    driverDialog?.close();
  });

  driverDialog?.addEventListener('close', stopSpeech);
  window.addEventListener('pagehide', stopSpeech);

  speakDriverBtn?.addEventListener('click', () => {
    if (typeof window === 'undefined' || !('speechSynthesis' in window)) return;
    stopSpeech();
    const spoken = [bfGreeting?.textContent, bfMain?.textContent, bfNote?.textContent, bfClosing?.textContent]
      .filter(Boolean)
      .join(' ');
    if (!spoken) return;
    const utterance = new SpeechSynthesisUtterance(spoken);
    utterance.lang = 'zh-CN';
    utterance.rate = 0.92;
    window.speechSynthesis.speak(utterance);
  });

  render();
}

initLayoverFlash();
