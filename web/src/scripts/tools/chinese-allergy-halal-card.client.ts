// Per-tool client bundle: Standalone Chinese Food Allergy, Halal & Diet Emergency Card Builder
// + Regional Chinese Cuisine Hidden-Allergen Lookup + LTR-locked monotonic Canvas PNG export.
import {
  buildAllergyHalalCard,
  planAllergyCardCanvasLayout,
  type RegionalCuisineRiskCard,
} from '../../lib/allergy-card';
import { clearChildren, onDomReady } from './dom-utils';

interface AllergyClientLabels {
  emptyState: string;
  emergencyLineNote: string;
  safetyBody: string;
  cuisineNames: Record<string, string>;
  cuisineTrapTips: Record<string, string>;
  riskLabels: Record<string, string>;
}

function initAllergyHalalTool(): void {
  const root = document.querySelector<HTMLElement>('[data-allergy-halal-tool]');
  if (!root) return;

  const labelsEl = document.querySelector<HTMLScriptElement>('#ah-labels-data');
  const cuisinesEl = document.querySelector<HTMLScriptElement>('#ah-cuisines-data');
  if (!labelsEl?.textContent) return;
  const labels = JSON.parse(labelsEl.textContent) as AllergyClientLabels;
  const cuisines = cuisinesEl?.textContent
    ? (JSON.parse(cuisinesEl.textContent) as RegionalCuisineRiskCard[])
    : [];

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

  // Regional cuisine trap panel
  const cuisineSelect = root.querySelector<HTMLSelectElement>('#ah-cuisine-select');
  const cuisineTipOut = root.querySelector<HTMLElement>('#ah-cuisine-tip');
  const cuisineRowEls = Array.from(root.querySelectorAll<HTMLTableRowElement>('[data-cuisine-row]'));

  const renderCuisineTip = () => {
    if (!cuisineSelect || !cuisineTipOut) return;
    const id = cuisineSelect.value;
    const found = cuisines.find((c) => c.id === id);
    const title = labels.cuisineNames[id] || found?.cuisineEn || id;
    const tip = labels.cuisineTrapTips[id] || '';
    cuisineTipOut.textContent = tip ? `${title}: ${tip}` : title;
    cuisineRowEls.forEach((tr) => {
      tr.dataset.active = String(tr.dataset.cuisineRow === id);
    });
  };
  if (cuisineSelect) {
    cuisineSelect.addEventListener('change', renderCuisineTip);
    renderCuisineTip();
  }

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

    const layout = planAllergyCardCanvasLayout(card, (sample, font) => {
      ctx.font = font;
      return ctx.measureText(sample).width;
    });

    canvas.width = layout.canvasWidth;
    canvas.height = layout.canvasHeight;
    // Lock LTR direction on Canvas so Arabic RTL pages export readable Chinese cards.
    ctx.direction = 'ltr';
    ctx.textAlign = 'left';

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

onDomReady(initAllergyHalalTool);
