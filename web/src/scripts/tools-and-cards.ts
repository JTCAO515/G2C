// Slim client entry retained for embedded AllergyCardWidget (inside guides) and /concierge page.
// All 8 standalone /tools/* pages now load their own per-tool thin client modules in ./tools/*.client.ts.
//
// Security invariant: ZERO innerHTML / outerHTML / document.write / eval.
import { formatConciergeEmailPayload, hasSensitiveConciergePii } from '../lib/concierge';
import { clearChildren, onDomReady } from './tools/dom-utils';

function initAllergyWidget(): void {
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
        head.lang = 'zh-CN';
        head.dir = 'ltr';
        head.textContent = headerZh;
        const body = document.createElement('p');
        body.className = 'allergy-zh-main';
        body.lang = 'zh-CN';
        body.dir = 'ltr';
        body.textContent = main;
        const foot = document.createElement('p');
        foot.className = 'allergy-zh-sub';
        foot.lang = 'zh-CN';
        foot.dir = 'ltr';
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

function initConciergePage(): void {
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

onDomReady(() => {
  initAllergyWidget();
  initConciergePage();
});
