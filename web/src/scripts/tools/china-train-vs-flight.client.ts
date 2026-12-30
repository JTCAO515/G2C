// Per-tool client bundle: China High-Speed Train vs Flight Estimator (35 Corridors, 9 Languages).
// Zero innerHTML, full 9-language city/reason/tradeoff localization, RTL dir-arrow & BiDi safe.
import {
  estimateCorridorDoorToDoor,
  formatMinutesRange,
  type CorridorHubPair,
} from '../../lib/train-vs-flight';
import {
  clearChildren,
  createDirArrowSpan,
  onDomReady,
  syncQueryParam,
  updateOpenBridgeLink,
} from './dom-utils';

interface TransitClientLabels {
  pickRailBadge: string;
  pickFlightBadge: string;
  pickEitherBadge: string;
  breakdownToHub: string;
  breakdownBuffer: string;
  breakdownInTransit: string;
  breakdownFromHub: string;
  hkNote: string;
  cityGuideLinkPrefix: string;
  cityNames: Record<string, string>;
  reasons: Record<string, string>;
  tradeoffs: Record<string, string>;
}

function initTransitEstimator(): void {
  const root = document.querySelector<HTMLElement>('[data-transit-tool]');
  if (!root) return;

  const dataEl = document.querySelector<HTMLScriptElement>('#transit-corridors-data');
  const labelsEl = document.querySelector<HTMLScriptElement>('#transit-labels-data');
  if (!dataEl?.textContent || !labelsEl?.textContent) return;

  const corridors = JSON.parse(dataEl.textContent) as CorridorHubPair[];
  const labels = JSON.parse(labelsEl.textContent) as TransitClientLabels;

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

  const localizeCity = (slug: string, fallback: string) => labels.cityNames[slug] || fallback;

  const renderDirectionSpan = (target: HTMLElement, fromText: string, toText: string) => {
    clearChildren(target);
    const a = document.createElement('bdi');
    a.textContent = fromText;
    const b = document.createElement('bdi');
    b.textContent = toText;
    target.append(a, ' ', createDirArrowSpan(), ' ', b);
  };

  const render = () => {
    if (!selectEl) return;
    const found = corridors.find((item) => item.id === selectEl.value);
    if (!found) return;
    const est = estimateCorridorDoorToDoor(found, {
      reversed,
      relaxedBuffer: bufferEl?.value === 'relaxed',
    });

    const c = est.corridor;
    const originLocal = reversed
      ? localizeCity(c.cityB, c.cityBName)
      : localizeCity(c.cityA, c.cityAName);
    const destLocal = reversed
      ? localizeCity(c.cityA, c.cityAName)
      : localizeCity(c.cityB, c.cityBName);

    if (dirLabel) renderDirectionSpan(dirLabel, originLocal, destLocal);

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
      renderDirectionSpan(
        railHubs,
        reversed ? c.railStationsB : c.railStationsA,
        reversed ? c.railStationsA : c.railStationsB,
      );
    }
    if (railBreak) {
      railBreak.textContent = `${labels.breakdownToHub} ${est.railBreakdown.toHub}m · ${labels.breakdownBuffer} ${est.railBreakdown.buffer}m · ${labels.breakdownInTransit} ${formatMinutesRange(est.railBreakdown.transit)} · ${labels.breakdownFromHub} ${est.railBreakdown.fromHub}m`;
    }

    if (flightTotal) flightTotal.textContent = formatMinutesRange(est.flightTotalMin);
    if (flightHubs) {
      renderDirectionSpan(
        flightHubs,
        reversed ? c.airportsB : c.airportsA,
        reversed ? c.airportsA : c.airportsB,
      );
    }
    if (flightBreak) {
      flightBreak.textContent = `${labels.breakdownToHub} ${est.flightBreakdown.toHub}m · ${labels.breakdownBuffer} ${est.flightBreakdown.buffer}m · ${labels.breakdownInTransit} ${formatMinutesRange(est.flightBreakdown.transit)} · ${labels.breakdownFromHub} ${est.flightBreakdown.fromHub}m`;
    }

    if (hkNote) hkNote.hidden = !c.crossBorderHk;

    if (reasonsUl) {
      clearChildren(reasonsUl);
      for (const rk of c.reasonKeys) {
        const li = document.createElement('li');
        li.textContent = labels.reasons[rk] || '';
        if (li.textContent) reasonsUl.appendChild(li);
      }
    }
    if (tradeoffEl) {
      tradeoffEl.textContent = labels.tradeoffs[c.tradeoffKey] || c.tradeoff;
    }

    if (cityLinks) {
      clearChildren(cityLinks);
      const pairs: Array<[string, string]> = [];
      if (c.cityA !== 'hong-kong') pairs.push([c.cityA, localizeCity(c.cityA, c.cityAName)]);
      if (c.cityB !== 'hong-kong') pairs.push([c.cityB, localizeCity(c.cityB, c.cityBName)]);
      for (const [slug, name] of pairs) {
        const a = document.createElement('a');
        a.className = 'btn btn-glass btn-sm';
        a.href = `/cities/${slug}`;
        a.append(`${labels.cityGuideLinkPrefix} ${name} `, createDirArrowSpan());
        cityLinks.appendChild(a);
      }
    }

    updateOpenBridgeLink(root, { pair: c.id });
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

onDomReady(initTransitEstimator);
