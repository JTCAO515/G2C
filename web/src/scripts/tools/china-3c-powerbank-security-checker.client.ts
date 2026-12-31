// Per-tool client bundle (T03): China 3C Power Bank, Domestic Flight & HSR Security Checker.
// Security invariant: ZERO innerHTML / outerHTML / eval / storage writes / server uploads.
import {
  evaluateCaac3cSecurity,
  type BatteryInputMode,
  type CaacPowerBankVerdict,
  type Clear3cMarkOption,
  type ItemSecurityStatus,
  type RecalledBatchOption,
} from '../../lib/caac-3c-checker';
import { onDomReady } from './dom-utils';

interface CaacClientLabels {
  computedWhLabel: string;
  unlabeledLabel: string;
  statusAllowed: string;
  statusApproval: string;
  statusBlocked: string;
  itemStatusLabels: Record<ItemSecurityStatus, string>;
  verdicts: Record<CaacPowerBankVerdict, { badge: string; title: string; body: string }>;
}

function initCaac3cTool(): void {
  const root = document.querySelector<HTMLElement>('[data-caac-3c-tool]');
  if (!root) return;

  const labelsEl = document.querySelector<HTMLScriptElement>('#caac3c-labels-data');
  if (!labelsEl?.textContent) return;
  const labels = JSON.parse(labelsEl.textContent) as CaacClientLabels;

  const legDomestic = root.querySelector<HTMLInputElement>('#c3c-leg-domestic');
  const legIntl = root.querySelector<HTMLInputElement>('#c3c-leg-intl');
  const legHsr = root.querySelector<HTMLInputElement>('#c3c-leg-hsr');
  const markEl = root.querySelector<HTMLSelectElement>('#c3c-mark');
  const recallEl = root.querySelector<HTMLSelectElement>('#c3c-recall');
  const modeRadios = Array.from(root.querySelectorAll<HTMLInputElement>('input[name="c3c-mode"]'));
  const mahWrap = root.querySelector<HTMLElement>('#c3c-mah-wrap');
  const whWrap = root.querySelector<HTMLElement>('#c3c-wh-wrap');
  const mahEl = root.querySelector<HTMLInputElement>('#c3c-mah');
  const voltEl = root.querySelector<HTMLInputElement>('#c3c-volt');
  const whEl = root.querySelector<HTMLInputElement>('#c3c-wh');
  const unitsEl = root.querySelector<HTMLInputElement>('#c3c-units');
  const lighterEl = root.querySelector<HTMLInputElement>('#c3c-lighter');
  const aerosolEl = root.querySelector<HTMLInputElement>('#c3c-aerosol');
  const bladeEl = root.querySelector<HTMLInputElement>('#c3c-blade');
  const checkBtn = root.querySelector<HTMLButtonElement>('#c3c-check-btn');

  const resultBox = root.querySelector<HTMLElement>('#c3c-result');
  const badgeEl = root.querySelector<HTMLElement>('#c3c-badge');
  const titleEl = root.querySelector<HTMLElement>('#c3c-title');
  const bodyEl = root.querySelector<HTMLElement>('#c3c-body');
  const whOutEl = root.querySelector<HTMLElement>('#c3c-wh-out');
  const domOutEl = root.querySelector<HTMLElement>('#c3c-dom-status');
  const intlOutEl = root.querySelector<HTMLElement>('#c3c-intl-status');
  const hsrOutEl = root.querySelector<HTMLElement>('#c3c-hsr-status');
  const communityBox = root.querySelector<HTMLElement>('#c3c-community-tip');

  const syncModeUi = () => {
    const mode = (modeRadios.find((r) => r.checked)?.value as BatteryInputMode) || 'mah';
    if (mahWrap) mahWrap.hidden = mode !== 'mah';
    if (whWrap) whWrap.hidden = mode !== 'wh';
  };

  const render = () => {
    if (!markEl || !recallEl || !unitsEl || !resultBox) return;
    const mode = (modeRadios.find((r) => r.checked)?.value as BatteryInputMode) || 'mah';

    const res = evaluateCaac3cSecurity({
      hasDomesticChinaFlight: Boolean(legDomestic?.checked),
      hasInternationalFlightOnly: Boolean(legIntl?.checked),
      hasHighSpeedRail: Boolean(legHsr?.checked),
      hasClear3cMark: (markEl.value as Clear3cMarkOption) || 'yes',
      isRecalledBatch: (recallEl.value as RecalledBatchOption) || 'no',
      inputMode: mode,
      mahValue: Number(mahEl?.value),
      voltageV: Number(voltEl?.value || 3.7),
      whValue: Number(whEl?.value),
      unitCount: Number(unitsEl.value || 1),
      carriesLighterOrMatches: Boolean(lighterEl?.checked),
      carriesAerosolMl: Number(aerosolEl?.value || 0),
      carriesBladeMm: Number(bladeEl?.value || 0),
    });

    const copy = labels.verdicts[res.verdict];
    resultBox.hidden = false;
    resultBox.dataset.tone = res.tone;
    if (badgeEl) badgeEl.textContent = copy.badge;
    if (titleEl) titleEl.textContent = copy.title;
    if (bodyEl) bodyEl.textContent = copy.body;
    if (whOutEl) {
      whOutEl.textContent =
        res.computedWh !== null ? `${res.computedWh.toFixed(1)} Wh` : labels.unlabeledLabel;
    }

    const fmtLeg = (allowed: boolean, needsApproval: boolean) =>
      !allowed ? labels.statusBlocked : needsApproval ? labels.statusApproval : labels.statusAllowed;

    if (domOutEl) domOutEl.textContent = fmtLeg(res.domesticFlightAllowed, res.requiresAirlineApproval);
    if (intlOutEl) intlOutEl.textContent = fmtLeg(res.intlFlightAllowed, res.requiresAirlineApproval);
    if (hsrOutEl) hsrOutEl.textContent = fmtLeg(res.hsrAllowed, false);

    if (communityBox) {
      communityBox.hidden = !res.showCommunityFallback;
    }

    for (const iv of res.itemVerdicts) {
      const flightCell = root.querySelector<HTMLElement>(`[data-item-flight="${iv.item}"]`);
      const hsrCell = root.querySelector<HTMLElement>(`[data-item-hsr="${iv.item}"]`);
      if (flightCell) {
        flightCell.textContent = labels.itemStatusLabels[iv.flightStatus];
        flightCell.dataset.status = iv.flightStatus;
      }
      if (hsrCell) {
        hsrCell.textContent = labels.itemStatusLabels[iv.hsrStatus];
        hsrCell.dataset.status = iv.hsrStatus;
      }
    }
  };

  modeRadios.forEach((r) =>
    r.addEventListener('change', () => {
      syncModeUi();
      render();
    }),
  );
  checkBtn?.addEventListener('click', render);
  [legDomestic, legIntl, legHsr, markEl, recallEl, mahEl, voltEl, whEl, unitsEl, lighterEl, aerosolEl, bladeEl].forEach(
    (el) => {
      el?.addEventListener('change', render);
      el?.addEventListener('input', render);
    },
  );

  syncModeUi();
  render();
}

onDomReady(initCaac3cTool);
