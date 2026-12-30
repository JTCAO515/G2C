// Per-tool client bundle: Large-Type Chinese Taxi & Hotel Address Card Builder
// with 100-city hub/landmark search, 4-category PII detector, 180° flip modal,
// and 1080x1350 local Canvas PNG export (explicit ctx.direction = 'ltr' for Arabic RTL safety).
import {
  buildTaxiCard,
  planTaxiCardCanvasLayout,
  type CompactTaxiCityEntry,
  type TaxiPresetDestination,
} from '../../lib/taxi-card';
import { clearChildren, onDomReady } from './dom-utils';

interface TaxiClientLabels {
  locale: string;
  emptyPreview: string;
  piiDetectedWarn: string;
  categoryTags: Record<'h' | 'a' | 'l', string>;
}

function initTaxiCardTool(): void {
  const root = document.querySelector<HTMLElement>('[data-taxi-tool]');
  if (!root) return;

  const presetsEl = document.querySelector<HTMLScriptElement>('#taxi-presets-data');
  const citiesEl = document.querySelector<HTMLScriptElement>('#taxi-cities-data');
  const labelsEl = document.querySelector<HTMLScriptElement>('#taxi-labels-data');
  if (!presetsEl?.textContent || !labelsEl?.textContent) return;

  const presets = JSON.parse(presetsEl.textContent) as Array<
    TaxiPresetDestination & { cityLocal?: string; nameLocal?: string }
  >;
  const cities = citiesEl?.textContent
    ? (JSON.parse(citiesEl.textContent) as CompactTaxiCityEntry[])
    : [];
  const labels = JSON.parse(labelsEl.textContent) as TaxiClientLabels;

  const presetSelect = root.querySelector<HTMLSelectElement>('#taxi-preset');
  const citySearchInput = root.querySelector<HTMLInputElement>('#taxi-city-search');
  const citySelect = root.querySelector<HTMLSelectElement>('#taxi-city-select');
  const placeSelect = root.querySelector<HTMLSelectElement>('#taxi-place-select');
  const usePlaceBtn = root.querySelector<HTMLButtonElement>('#taxi-use-place-btn');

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
  const downloadPngBtn = root.querySelector<HTMLButtonElement>('#taxi-download-png');

  const modal = document.querySelector<HTMLDialogElement>('#taxi-modal');
  const modalCard = document.querySelector<HTMLElement>('#taxi-modal-card');
  const modalZh = document.querySelector<HTMLElement>('#taxi-modal-zh');
  const modalPinyin = document.querySelector<HTMLElement>('#taxi-modal-pinyin');
  const modalAddr = document.querySelector<HTMLElement>('#taxi-modal-addr');
  const modalPhrases = document.querySelector<HTMLUListElement>('#taxi-modal-phrases');
  const flipBtn = document.querySelector<HTMLButtonElement>('#taxi-modal-flip');
  const closeBtn = document.querySelector<HTMLButtonElement>('#taxi-modal-close');

  const renderPhrases = (
    ul: HTMLUListElement | null,
    phrases: Array<{ zh: string; pinyin: string }>,
  ) => {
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
    if (downloadPngBtn) downloadPngBtn.disabled = !card.valid;

    return card;
  };

  // --- 100-City Searchable Hub & Landmark Picker ---
  const populatePlacesForCity = (citySlug: string, query = '') => {
    if (!placeSelect) return;
    const city = cities.find((c) => c.s === citySlug) || cities[0];
    clearChildren(placeSelect);
    if (!city) return;
    const q = query.trim().toLowerCase();
    const matched = q
      ? city.p.filter(
          (p) =>
            p.n.toLowerCase().includes(q) ||
            p.z.toLowerCase().includes(q) ||
            p.a.toLowerCase().includes(q) ||
            city.e.toLowerCase().includes(q) ||
            city.z.toLowerCase().includes(q),
        )
      : city.p;
    const list = matched.length ? matched : city.p;
    list.forEach((p, idx) => {
      const opt = document.createElement('option');
      opt.value = String(idx);
      const tag = labels.categoryTags[p.c] || '';
      opt.textContent =
        labels.locale === 'zh'
          ? `[${tag}] ${p.z}`
          : `[${tag}] ${p.n} (${p.z})`;
      opt.dataset.nameZh = p.z;
      opt.dataset.nameEn = p.n;
      opt.dataset.addrZh = p.a;
      opt.dataset.cityEn = city.e;
      opt.dataset.cityZh = city.z;
      placeSelect.appendChild(opt);
    });
  };

  const populateCityOptions = (query = '') => {
    if (!citySelect || !cities.length) return;
    const q = query.trim().toLowerCase();
    const filtered = q
      ? cities.filter(
          (c) =>
            c.e.toLowerCase().includes(q) ||
            c.z.toLowerCase().includes(q) ||
            c.s.includes(q) ||
            c.p.some(
              (p) =>
                p.n.toLowerCase().includes(q) ||
                p.z.toLowerCase().includes(q) ||
                p.a.toLowerCase().includes(q),
            ),
        )
      : cities;

    const prev = citySelect.value;
    clearChildren(citySelect);
    for (const c of filtered) {
      const opt = document.createElement('option');
      opt.value = c.s;
      opt.textContent = labels.locale === 'zh' ? c.z : `${c.e} (${c.z})`;
      citySelect.appendChild(opt);
    }
    const chosen =
      prev && filtered.some((c) => c.s === prev) ? prev : filtered[0]?.s || '';
    if (chosen) {
      citySelect.value = chosen;
      populatePlacesForCity(chosen, q);
    } else if (placeSelect) {
      clearChildren(placeSelect);
    }
  };

  if (citySelect && cities.length) {
    populateCityOptions();
    citySearchInput?.addEventListener('input', () => {
      populateCityOptions(citySearchInput.value);
    });
    citySelect.addEventListener('change', () => {
      populatePlacesForCity(citySelect.value, citySearchInput?.value || '');
    });
    usePlaceBtn?.addEventListener('click', () => {
      const opt = placeSelect?.selectedOptions[0];
      if (!opt) return;
      if (destZhInput) destZhInput.value = opt.dataset.nameZh || '';
      if (pinyinInput) pinyinInput.value = '';
      if (addrInput) addrInput.value = opt.dataset.addrZh || '';
      const cityLabel = labels.locale === 'zh' ? opt.dataset.cityZh : opt.dataset.cityEn;
      const nameLabel = labels.locale === 'zh' ? opt.dataset.nameZh : opt.dataset.nameEn;
      if (refInput) refInput.value = `${nameLabel || ''} (${cityLabel || ''})`.trim();
      if (presetSelect) presetSelect.value = '';
      render();
    });
  }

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

  downloadPngBtn?.addEventListener('click', () => {
    const card = render();
    if (!card.valid) return;
    const canvas = document.createElement('canvas');
    canvas.width = 1080;
    canvas.height = 1350;
    const ctx = canvas.getContext('2d');
    if (!ctx) return;

    const layout = planTaxiCardCanvasLayout(card, (sample, font) => {
      ctx.font = font;
      return ctx.measureText(sample).width;
    });

    canvas.width = layout.canvasWidth;
    canvas.height = layout.canvasHeight;
    // Lock LTR direction on Canvas so Arabic RTL pages export normal Chinese driver cards.
    ctx.direction = 'ltr';
    ctx.textAlign = 'left';

    ctx.fillStyle = '#FAF7F5';
    ctx.fillRect(0, 0, canvas.width, canvas.height);
    ctx.fillStyle = '#463549';
    ctx.fillRect(0, 0, canvas.width, layout.headerHeight);
    ctx.fillStyle = '#FFFFFF';
    ctx.font = 'bold 40px system-ui, -apple-system, sans-serif';
    ctx.fillText('Go2China · 中文打车与目的地出示卡', layout.paddingX, 82);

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
    a.download = 'go2china-taxi-address-card.png';
    document.body.appendChild(a);
    a.click();
    a.remove();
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

onDomReady(initTaxiCardTool);
