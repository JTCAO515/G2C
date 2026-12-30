// Interactive browser island for #B02 China Care & Wellness Bridge (go2china.space/care).
// 100% deterministic client-side logic, zero LLM calls, zero persistent browser storage, strict textContent DOM updates.

import {
  CARE_PREP_ORDER,
  detectClinicalBoundary,
  getCareShowCard,
  normalizeClinicalText,
  type CareCityCode,
  type CareShowCardId,
} from '../lib/care-bridge';
import type { CareBridgeLocaleCopy } from '../data/care-bridge-i18n';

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

function initCareBridge(): void {
  const root = document.querySelector<HTMLElement>('[data-care-root]');
  const dataEl = document.getElementById('care-i18n-data');
  if (!root || !dataEl) return;

  const copy = JSON.parse(dataEl.textContent || '{}') as CareBridgeLocaleCopy;

  // 1. City filter pills for Public Grade-A Tertiary hospitals
  const cityButtons = Array.from(root.querySelectorAll<HTMLButtonElement>('[data-care-city]'));
  const hospitalCards = Array.from(root.querySelectorAll<HTMLElement>('[data-hospital-city]'));

  function applyCityFilter(selected: 'all' | CareCityCode): void {
    for (const btn of cityButtons) {
      btn.setAttribute('aria-pressed', btn.getAttribute('data-care-city') === selected ? 'true' : 'false');
    }
    for (const card of hospitalCards) {
      const cardCity = card.getAttribute('data-hospital-city');
      card.hidden = selected !== 'all' && cardCity !== selected;
    }
  }

  for (const btn of cityButtons) {
    btn.addEventListener('click', () => {
      const city = (btn.getAttribute('data-care-city') || 'all') as 'all' | CareCityCode;
      applyCityFilter(city);
    });
  }

  // 2. Ephemeral in-memory GOP & Checkup readiness checklist (zero storage persistence / zero PII)
  const prepCheckboxes = Array.from(root.querySelectorAll<HTMLInputElement>('[data-care-prep-check]'));
  const prepProgressEl = document.getElementById('care-prep-progress');
  const prepCountEl = document.getElementById('care-prep-count');
  const prepResetBtn = document.getElementById('care-prep-reset');
  const totalPrep = prepCheckboxes.length || CARE_PREP_ORDER.length;

  function syncPrepProgress(): void {
    const done = prepCheckboxes.filter((cb) => cb.checked).length;
    if (prepCountEl) {
      prepCountEl.textContent = `${done} / ${totalPrep}`;
    } else if (prepProgressEl) {
      const countSpan = el('span', undefined, `${done} / ${totalPrep}`);
      countSpan.setAttribute('dir', 'ltr');
      prepProgressEl.replaceChildren(document.createTextNode(`${copy.prepProgressLabel}: `), countSpan);
    }
  }

  for (const cb of prepCheckboxes) {
    cb.addEventListener('change', syncPrepProgress);
  }
  prepResetBtn?.addEventListener('click', () => {
    for (const cb of prepCheckboxes) cb.checked = false;
    syncPrepProgress();
  });
  syncPrepProgress();

  // 3. 4 BrightFace pure Simplified Chinese Hospital Front-Desk ShowCards
  const cardButtons = Array.from(root.querySelectorAll<HTMLButtonElement>('[data-care-card-id]'));
  const dialog = document.getElementById('care-brightface-dialog') as HTMLDialogElement | null;
  const closeBtn = document.getElementById('care-bf-close');
  const speakBtn = document.getElementById('care-bf-speak');
  const bfGreeting = document.getElementById('care-bf-greeting');
  const bfMain = document.getElementById('care-bf-main');
  const bfDetails = document.getElementById('care-bf-details');
  const bfNote = document.getElementById('care-bf-note');
  const bfClosing = document.getElementById('care-bf-closing');
  const bfGloss = document.getElementById('care-bf-gloss');

  function stopSpeech(): void {
    if (typeof window !== 'undefined' && 'speechSynthesis' in window) {
      window.speechSynthesis.cancel();
    }
  }

  function openShowCard(cardId: CareShowCardId): void {
    const card = getCareShowCard(cardId);
    const localized = copy.showCards?.[card.id];
    if (bfGreeting) bfGreeting.textContent = card.greetingZh;
    if (bfMain) bfMain.textContent = card.mainZh;
    if (bfDetails) {
      const nodes = card.detailsZh.map((line) => el('p', 'care-bf-detail', line));
      bfDetails.replaceChildren(...nodes);
    }
    if (bfNote) bfNote.textContent = card.noteZh;
    if (bfClosing) bfClosing.textContent = card.closingZh;
    if (bfGloss) bfGloss.textContent = localized?.gloss || '';
    dialog?.showModal();
  }

  for (const btn of cardButtons) {
    btn.addEventListener('click', () => {
      const cardId = btn.getAttribute('data-care-card-id') as CareShowCardId | null;
      if (cardId) openShowCard(cardId);
    });
  }

  closeBtn?.addEventListener('click', () => {
    stopSpeech();
    dialog?.close();
  });
  dialog?.addEventListener('close', stopSpeech);
  window.addEventListener('pagehide', stopSpeech);

  speakBtn?.addEventListener('click', () => {
    if (typeof window === 'undefined' || !('speechSynthesis' in window)) return;
    stopSpeech();
    const detailTexts = bfDetails ? Array.from(bfDetails.children).map((n) => n.textContent || '') : [];
    const spoken = [bfGreeting?.textContent, bfMain?.textContent, ...detailTexts, bfClosing?.textContent]
      .filter(Boolean)
      .join(' ');
    if (!spoken) return;
    const utterance = new SpeechSynthesisUtterance(spoken);
    utterance.lang = 'zh-CN';
    utterance.rate = 0.92;
    window.speechSynthesis.speak(utterance);
  });

  // 4. Deterministic non-clinical scope check (never echoes raw text, fails closed on clinical/emergency queries)
  const guardForm = document.getElementById('care-guard-form') as HTMLFormElement | null;
  const guardInput = document.getElementById('care-guard-input') as HTMLInputElement | null;
  const guardResult = document.getElementById('care-guard-result');

  guardForm?.addEventListener('submit', (ev) => {
    ev.preventDefault();
    if (!guardInput || !guardResult) return;
    const { compact } = normalizeClinicalText(guardInput.value);
    if (!compact) {
      guardResult.hidden = true;
      guardResult.textContent = '';
      guardResult.classList.remove('care-guard--ok', 'care-guard--refuse', 'care-guard--emergency');
      return;
    }
    const verdict = detectClinicalBoundary(guardInput.value);
    guardResult.hidden = false;
    guardResult.classList.remove('care-guard--ok', 'care-guard--refuse', 'care-guard--emergency');
    if (verdict.severity === 'emergency_120') {
      guardResult.classList.add('care-guard--emergency');
      guardResult.textContent = copy.guardEmergency120;
    } else if (verdict.severity === 'clinical_boundary_refusal') {
      guardResult.classList.add('care-guard--refuse');
      guardResult.textContent = copy.guardClinicalRefusal;
    } else {
      guardResult.classList.add('care-guard--ok');
      guardResult.textContent = copy.guardAdminOk;
    }
  });
}

initCareBridge();
