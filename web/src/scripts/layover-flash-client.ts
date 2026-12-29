// Interactive browser island for #B01 Transit Flash (go2china.space/layover).
// 100% deterministic client-side computation, zero LLM calls, zero innerHTML/unsafe DOM sinks.

import {
  LAYOVER_HUBS,
  evaluateLayoverFlash,
  formatDurationHM,
  type LayoverHubCode,
} from '../lib/layover-flash';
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
  if (!root || !dataEl) return;

  const locale = root.getAttribute('data-layover-locale') || 'en';
  const isZh = locale === 'zh';
  const copy = JSON.parse(dataEl.textContent || '{}') as LayoverFlashLocaleCopy;

  const hubButtons = Array.from(root.querySelectorAll<HTMLButtonElement>('[data-hub-code]'));
  const terminalSelect = document.getElementById('layover-terminal') as HTMLSelectElement | null;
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
    const result = evaluateLayoverFlash({
      hubCode: activeHub,
      terminal: terminalSelect?.value,
      arrivalClock: arrivalInput?.value || '08:00',
      nextDepartureClock: departureInput?.value || '18:00',
      arrivalDelayMins: Number(delayInput?.value || 0),
      liveTransferMins: Number(transferInput?.value || LAYOVER_HUBS[activeHub].defaultLiveTransferMins),
      bagsCheckedThrough: bagsThroughInput ? bagsThroughInput.checked : true,
      usesLuggageStorage: luggageStorageInput ? luggageStorageInput.checked : true,
      isRoundtripACnA: routeTypeSelect?.value === 'roundtrip_a_cn_a',
    });

    if (resultCard) {
      resultCard.classList.toggle('layover-result--go', result.canEnterCity);
      resultCard.classList.toggle('layover-result--stop', !result.canEnterCity);
    }
    if (statusTitle) {
      statusTitle.textContent = result.canEnterCity ? copy.statusGoTitle : copy.statusStayTitle;
    }
    if (statusDesc) {
      if (result.canEnterCity) {
        statusDesc.textContent = copy.statusGoDesc;
      } else if (result.blockReasons.includes('roundtrip_a_cn_a_ineligible_for_transit')) {
        statusDesc.textContent = copy.statusStayACnADesc;
      } else {
        statusDesc.textContent = copy.statusStayShortDesc;
      }
    }

    if (outTurnback) outTurnback.textContent = result.latestTurnbackClock;
    if (outAlert) outAlert.textContent = result.turnbackAlertClock;
    if (outCityArrival) outCityArrival.textContent = result.earliestCityArrivalClock;
    if (outNetWindow) outNetWindow.textContent = formatDurationHM(result.netCityWindowMins);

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
      const railName = isZh ? result.hub.expressNameZh : result.hub.expressNameEn;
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
        const card = el('div', 'layover-mini-card');
        card.append(
          el('strong', undefined, isZh ? opt.nameZh : opt.nameEn),
          el('p', 'layover-meta', opt.location),
          el('p', undefined, isZh ? opt.detailZh : opt.detailEn),
          el('p', 'layover-price-anchor', `${opt.priceAnchor} · ${opt.sellerName}`),
        );
        return card;
      });
      airsideList.replaceChildren(...cards);
    }

    // Luggage spots
    if (luggageList) {
      const spots = result.hub.luggageSpots.map((spot) => {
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
          el('p', undefined, isZh ? spot.locationZh : spot.locationEn),
          meta,
          el('p', 'layover-meta', isZh ? spot.qrNoteZh : spot.qrNoteEn),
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
        const isRec = result.recommendedRoute?.tierHours === route.tierHours;
        const card = el('div', isRec ? 'layover-mini-card layover-mini-card--active' : 'layover-mini-card');
        const head = el('div', 'layover-mini-head');
        const tier = el('strong', undefined, `${route.tierHours}h`);
        tier.dir = 'ltr';
        head.append(tier);
        if (isRec) {
          head.append(el('span', 'verified-chip', copy.routeRecommendedBadge));
        }
        const ul = el('ul', 'layover-stops');
        for (const st of isZh ? route.stopsZh : route.stopsEn) {
          ul.append(el('li', undefined, st));
        }
        const foodP = el('p', 'layover-meta');
        foodP.append(
          el('strong', undefined, `${copy.routeFoodLabel}: `),
          document.createTextNode(isZh ? route.foodHighlightZh : route.foodHighlightEn),
        );
        card.append(
          head,
          el('h3', undefined, isZh ? route.titleZh : route.titleEn),
          el('p', 'layover-meta', isZh ? route.corridorZh : route.corridorEn),
          el('p', 'layover-meta', `${copy.routeRadiusLabel}: ≤${route.maxRadiusFromExpressMins} min`),
          ul,
          foodP,
        );
        return card;
      });
      routesList.replaceChildren(...routeCards);
    }

    // ADR-0018 unbundled separate-seller table
    if (unbundledTbody) {
      const rows = result.unbundledItems.map((item) => {
        const tr = document.createElement('tr');
        const tdTitle = document.createElement('td');
        tdTitle.append(el('strong', undefined, isZh ? item.titleZh : item.titleEn));
        const tdSeller = el('td', undefined, item.sellerName);
        const tdPrice = el('td', undefined, item.priceAnchor);
        tdPrice.dir = 'ltr';
        const tdTerms = el('td', undefined, isZh ? item.termsZh : item.termsEn);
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
      render();
    });
  }

  for (const control of [
    terminalSelect,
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
