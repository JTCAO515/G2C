// Client-side progressive enhancement for Go2China Website 2.0.
// Zero third-party requests. Core copy is already SSR HTML for SEO/GEO crawlers.

const LOCALE_PATHS: Record<string, string> = {
  en: '/',
  zh: '/zh',
  ja: '/ja',
  ko: '/ko',
  fr: '/fr',
  es: '/es',
  ru: '/ru',
  ar: '/ar',
};

const VALUES = {
  source: [
    'Friend or family',
    'Search',
    'Instagram',
    'TikTok',
    'YouTube',
    'Xiaohongshu (RED)',
    'Reddit',
    'Event',
    'Other',
  ],
};

const BACKUP_FORM = 'https://form.jotform.com/263094082842055';

function classifyReferrer(refCode: string): string {
  if (refCode) return 'postcard';
  const ref = (document.referrer || '').toLowerCase();
  if (!ref) return 'direct';
  if (ref.includes('google.')) return 'google';
  if (ref.includes('bing.')) return 'bing';
  if (ref.includes('chatgpt.') || ref.includes('openai.')) return 'chatgpt';
  if (ref.includes('perplexity.')) return 'perplexity';
  if (ref.includes('claude.')) return 'claude';
  if (ref.includes('reddit.')) return 'reddit';
  if (ref.includes('t.co') || ref.includes('x.com') || ref.includes('instagram.') || ref.includes('youtube.') || ref.includes('tiktok.')) {
    return 'social';
  }
  return 'direct';
}

function initWebsiteV2() {
  const root = document.documentElement;
  const pageLang = root.dataset.locale || 'en';
  const reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  const params = new URLSearchParams(window.location.search);

  // Mobile navigation menu
  const menu = document.querySelector<HTMLButtonElement>('.menu');
  const nav = document.querySelector<HTMLElement>('#sections');
  if (menu && nav) {
    const closeMenu = () => {
      menu.setAttribute('aria-expanded', 'false');
      nav.dataset.open = 'false';
    };
    menu.addEventListener('click', () => {
      const next = menu.getAttribute('aria-expanded') !== 'true';
      menu.setAttribute('aria-expanded', String(next));
      nav.dataset.open = String(next);
    });
    document.addEventListener('click', (e) => {
      const t = e.target as Node;
      if (!menu.contains(t) && !nav.contains(t)) closeMenu();
    });
    document.addEventListener('keydown', (e) => {
      if (e.key === 'Escape' && menu.getAttribute('aria-expanded') === 'true') {
        closeMenu();
        menu.focus();
      }
    });
  }

  // Language switcher routes cleanly across static localized pages (and keeps guide/tool path when available)
  const langSelect = document.querySelector<HTMLSelectElement>('#lang-select');
  if (langSelect) {
    let customRoutes: Record<string, string> = {};
    if (root.dataset.langRoutes) {
      try {
        const parsed = JSON.parse(root.dataset.langRoutes);
        if (parsed && typeof parsed === 'object') {
          customRoutes = parsed;
        }
      } catch {
        customRoutes = {};
      }
    }
    langSelect.value = pageLang;
    langSelect.addEventListener('change', () => {
      const target = langSelect.value;
      try {
        localStorage.setItem('g2c-lang', target);
      } catch {
        // Ignore storage errors
      }
      if (Object.hasOwn(customRoutes, target) && typeof customRoutes[target] === 'string') {
        window.location.href = customRoutes[target];
      } else if (Object.hasOwn(LOCALE_PATHS, target)) {
        const suffix = window.location.hash || '';
        window.location.href = LOCALE_PATHS[target] + suffix;
      }
    });
  }

  // Optional session check for header Sign in / Continue chat button
  const accountLink = document.querySelector<HTMLAnchorElement>('.sign-in');
  async function checkAccount() {
    if (!accountLink || document.hidden || window.location.protocol === 'file:') return;
    try {
      const res = await fetch('/api/chat?op=status', { cache: 'no-store', redirect: 'error' });
      if (!res.ok) return;
      const body = await res.json();
      if (body && body.authenticated === true) {
        accountLink.href = '/chat';
        const span = accountLink.querySelector('span');
        if (span && accountLink.dataset.resumeLabel) {
          span.textContent = accountLink.dataset.resumeLabel;
        }
      }
    } catch {
      // Public site continues quietly
    }
  }
  if (accountLink) {
    window.addEventListener('pageshow', checkAccount);
  }

  // Postcard ?ref=SRC-... warm welcome banner (never grants login/access; canonical stays clean)
  const rawRef = params.get('ref') || '';
  const validRef = /^SRC-[A-Z0-9_-]{2,24}$/i.test(rawRef) ? rawRef.toUpperCase() : '';
  if (validRef) {
    const banner = document.querySelector<HTMLElement>('#postcard-banner');
    const codeEl = document.querySelector<HTMLElement>('#postcard-ref-code');
    if (banner && codeEl) {
      codeEl.textContent = validRef;
      banner.hidden = false;
    }
  }
  const refChannel = classifyReferrer(validRef);

  // Hero dynamic card preview (Decide <-> Driver card)
  const heroTabs = Array.from(document.querySelectorAll<HTMLButtonElement>('[data-hero-tab]'));
  const heroPanels = Array.from(document.querySelectorAll<HTMLElement>('[data-hero-panel]'));
  if (heroTabs.length && heroPanels.length) {
    let heroIndex = 0;
    let heroPaused = false;
    const showHero = (idx: number) => {
      heroIndex = idx;
      heroTabs.forEach((tab, i) => tab.setAttribute('aria-selected', String(i === idx)));
      heroPanels.forEach((panel, i) => {
        panel.hidden = i !== idx;
      });
    };
    heroTabs.forEach((tab, idx) => {
      tab.addEventListener('click', () => {
        heroPaused = true;
        showHero(idx);
      });
    });
    const heroPhone = document.querySelector<HTMLElement>('.hero-phone');
    heroPhone?.addEventListener('pointerenter', () => { heroPaused = true; });
    if (!reduced) {
      window.setInterval(() => {
        if (!heroPaused && !document.hidden) {
          showHero((heroIndex + 1) % heroPanels.length);
        }
      }, 5200);
    }
  }

  // Enable progressive tab hiding only when JS runs (so SSR HTML remains 100% readable)
  const wbRoot = document.querySelector<HTMLElement>('#workbench');
  if (wbRoot) {
    wbRoot.classList.add('wb-js');

    // Top 4-scenario tabs
    const wbTabs = Array.from(wbRoot.querySelectorAll<HTMLButtonElement>('[data-wb-tab]'));
    const wbPanels = Array.from(wbRoot.querySelectorAll<HTMLElement>('[data-wb-panel]'));
    const activateWb = (id: string) => {
      wbTabs.forEach((t) => t.setAttribute('aria-selected', String(t.dataset.wbTab === id)));
      wbPanels.forEach((p) => {
        p.dataset.active = String(p.dataset.wbPanel === id);
      });
    };
    wbTabs.forEach((t) => t.addEventListener('click', () => activateWb(t.dataset.wbTab || 'decide')));
    activateWb('decide');

    // Decide scenario switcher
    const decideBtns = Array.from(wbRoot.querySelectorAll<HTMLButtonElement>('[data-decide-btn]'));
    const decideViews = Array.from(wbRoot.querySelectorAll<HTMLElement>('[data-decide-view]'));
    const setDecide = (id: string) => {
      decideBtns.forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.decideBtn === id)));
      decideViews.forEach((v) => {
        v.dataset.show = String(v.dataset.decideView === id);
      });
    };
    decideBtns.forEach((b) => b.addEventListener('click', () => setDecide(b.dataset.decideBtn || 'city')));
    setDecide('city');

    // Trips 3-view switcher + late start shift
    const tripBtns = Array.from(wbRoot.querySelectorAll<HTMLButtonElement>('[data-trip-btn]'));
    const tripViews = Array.from(wbRoot.querySelectorAll<HTMLElement>('[data-trip-view]'));
    const setTripView = (id: string) => {
      tripBtns.forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.tripBtn === id)));
      tripViews.forEach((v) => {
        v.dataset.show = String(v.dataset.tripView === id);
      });
    };
    tripBtns.forEach((b) => b.addEventListener('click', () => setTripView(b.dataset.tripBtn || 'today')));
    setTripView('today');

    const shiftBtn = wbRoot.querySelector<HTMLButtonElement>('[data-shift-btn]');
    if (shiftBtn) {
      let shifted = false;
      shiftBtn.addEventListener('click', () => {
        shifted = !shifted;
        shiftBtn.setAttribute('aria-pressed', String(shifted));
        const label = shifted ? shiftBtn.dataset.labelReset : shiftBtn.dataset.labelShift;
        if (label) shiftBtn.textContent = label;
        wbRoot.querySelectorAll<HTMLElement>('[data-time-normal]').forEach((el) => {
          el.textContent = shifted ? el.dataset.timeLate || '' : el.dataset.timeNormal || '';
        });
      });
    }

    // On the street: menu item selector -> live Chinese order card
    const menuButtons = Array.from(wbRoot.querySelectorAll<HTMLButtonElement>('[data-dish-zh]'));
    const orderOut = wbRoot.querySelector<HTMLElement>('#order-card-zh');
    const orderEmpty = orderOut?.dataset.empty || '';
    const updateOrder = () => {
      if (!orderOut) return;
      const picked = menuButtons
        .filter((b) => b.getAttribute('aria-pressed') === 'true')
        .map((b) => b.dataset.dishZh || '');
      if (!picked.length) {
        orderOut.textContent = orderEmpty;
      } else {
        orderOut.textContent = (orderOut.dataset.prefix || '请给我：') + picked.join('、') + '。';
      }
    };
    menuButtons.forEach((b) => {
      b.addEventListener('click', () => {
        const next = b.getAttribute('aria-pressed') !== 'true';
        b.setAttribute('aria-pressed', String(next));
        updateOrder();
      });
    });

    // 180° face-to-face flip card
    const flipBtn = wbRoot.querySelector<HTMLButtonElement>('[data-flip-btn]');
    const flipCard = wbRoot.querySelector<HTMLElement>('#street-flip-card');
    if (flipBtn && flipCard) {
      flipBtn.addEventListener('click', () => {
        const next = !flipCard.classList.contains('is-flipped');
        flipCard.classList.toggle('is-flipped', next);
        flipBtn.setAttribute('aria-pressed', String(next));
      });
    }

    // Driver full-screen modal
    const driverOpen = wbRoot.querySelector<HTMLButtonElement>('[data-open-driver]');
    const driverModal = document.querySelector<HTMLDialogElement>('#driver-modal');
    const driverClose = document.querySelector<HTMLButtonElement>('#driver-modal-close');
    if (driverOpen && driverModal) {
      driverOpen.addEventListener('click', () => driverModal.showModal());
      driverClose?.addEventListener('click', () => driverModal.close());
      driverModal.addEventListener('click', (e) => {
        if (e.target === driverModal) driverModal.close();
      });
    }

    // Memory withdraw / restore toggles
    wbRoot.querySelectorAll<HTMLButtonElement>('[data-mem-toggle]').forEach((btn) => {
      btn.addEventListener('click', () => {
        const row = btn.closest<HTMLElement>('.memory-row');
        if (!row) return;
        const removed = row.dataset.removed === 'true';
        row.dataset.removed = String(!removed);
        btn.textContent = !removed ? btn.dataset.restoreLabel || 'Restore' : btn.dataset.removeLabel || 'Withdraw';
      });
    });
  }

  // Toolkit Lio's Picks filter
  const picksRoot = document.querySelector<HTMLElement>('#lio-picks');
  if (picksRoot) {
    picksRoot.classList.add('wb-js');
    const pickTabs = Array.from(picksRoot.querySelectorAll<HTMLButtonElement>('[data-pick-tab]'));
    const pickCards = Array.from(picksRoot.querySelectorAll<HTMLElement>('[data-pick-cat]'));
    const setPickCat = (cat: string) => {
      pickTabs.forEach((t) => t.setAttribute('aria-pressed', String(t.dataset.pickTab === cat)));
      pickCards.forEach((c) => {
        c.dataset.show = String(cat === 'all' || c.dataset.pickCat === cat);
      });
    };
    pickTabs.forEach((t) => t.addEventListener('click', () => setPickCat(t.dataset.pickTab || 'all')));
    setPickCat('all');
  }

  // Two-step Early Access form compatible with existing /api/early-access
  const form = document.querySelector<HTMLFormElement>('#ea-form');
  if (form) {
    const startedAt = Date.now();
    const step1 = form.querySelector<HTMLElement>('#ea-step-1');
    const step2 = form.querySelector<HTMLElement>('#ea-step-2');
    const nextBtn = form.querySelector<HTMLButtonElement>('#ea-next');
    const backBtn = form.querySelector<HTMLButtonElement>('#ea-back');
    const submitBtn = form.querySelector<HTMLButtonElement>('#ea-submit');
    const submitNowBtn = form.querySelector<HTMLButtonElement>('#ea-submit-now');
    const msg = form.querySelector<HTMLElement>('#form-msg');
    const stepPills = Array.from(document.querySelectorAll<HTMLElement>('[data-step-pill]'));
    const otherToggle = form.querySelector<HTMLInputElement>('input[name="destOtherOn"]');
    const otherInput = form.querySelector<HTMLInputElement>('input[name="destOther"]');

    const copy = {
      bad: form.dataset.msgBad || 'Enter your name and a valid email, then select how you found us.',
      abroadBad: form.dataset.msgAbroad || 'Please tick the consent box to continue.',
      sending: form.dataset.msgSending || 'Sending your request…',
      ok: form.dataset.msgOk || 'Thanks for applying. Look out for an invitation by email.',
      fail: form.dataset.msgFail || 'We couldn’t send your request. Try again later or email hello@go2china.space.',
      failAlt: form.dataset.msgFailAlt || 'Try the backup form',
    };

    if (validRef) {
      const srcSelect = form.elements.namedItem('source') as HTMLSelectElement | null;
      if (srcSelect && !srcSelect.value) {
        srcSelect.value = 'Event';
      }
    }

    const syncOther = () => {
      if (otherInput && otherToggle) {
        otherInput.hidden = !otherToggle.checked;
      }
    };
    otherToggle?.addEventListener('change', () => {
      syncOther();
      if (otherToggle.checked) otherInput?.focus();
    });
    syncOther();

    const setStep = (n: 1 | 2) => {
      if (step1) step1.hidden = n !== 1;
      if (step2) step2.hidden = n !== 2;
      stepPills.forEach((p) => {
        p.dataset.current = String(p.dataset.stepPill === String(n));
      });
      if (msg) {
        msg.textContent = '';
        msg.classList.remove('err');
      }
    };

    const validateStep1 = (): boolean => {
      form.querySelectorAll('.field-l').forEach((f) => f.classList.remove('bad'));
      const nameEl = form.elements.namedItem('name') as HTMLInputElement;
      const emailEl = form.elements.namedItem('email') as HTMLInputElement;
      const sourceEl = form.elements.namedItem('source') as HTMLSelectElement;
      const consentEl = form.elements.namedItem('consentAbroad') as HTMLInputElement;

      const bad: HTMLElement[] = [];
      if (!nameEl.value.trim()) bad.push(nameEl);
      if (!/^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/.test(emailEl.value.trim())) bad.push(emailEl);
      if (!VALUES.source.includes(sourceEl.value)) bad.push(sourceEl);
      if (!consentEl.checked) bad.push(consentEl);

      if (bad.length && msg) {
        bad.forEach((el) => el.closest('.field-l')?.classList.add('bad'));
        const missingFields = bad.some((el) => el !== consentEl);
        const parts = [missingFields ? copy.bad : '', consentEl.checked ? '' : copy.abroadBad].filter(Boolean);
        msg.classList.add('err');
        msg.textContent = parts.join(pageLang === 'zh' || pageLang === 'ja' ? '' : ' ');
        bad[0].focus();
        return false;
      }
      return true;
    };

    form.addEventListener('input', (e) => {
      const target = e.target as HTMLElement;
      target.closest('.field-l')?.classList.remove('bad');
      if (msg?.classList.contains('err') && !form.querySelector('.field-l.bad')) {
        msg.textContent = '';
        msg.classList.remove('err');
      }
    });

    nextBtn?.addEventListener('click', () => {
      if (validateStep1()) setStep(2);
    });
    backBtn?.addEventListener('click', () => setStep(1));

    const sendForm = async () => {
      if (!validateStep1()) {
        setStep(1);
        return;
      }
      const fd = new FormData(form);
      const payload = {
        name: String(fd.get('name') || '').trim(),
        email: String(fd.get('email') || '').trim(),
        source: String(fd.get('source') || ''),
        country: String(fd.get('country') || '').trim(),
        when: String(fd.get('when') || ''),
        dest: fd.getAll('dest').map(String),
        destOther: fd.get('destOtherOn') ? String(fd.get('destOther') || '').trim() : '',
        needs: fd.getAll('needs').map(String),
        note: String(fd.get('note') || '').trim(),
        consentAbroad: (form.elements.namedItem('consentAbroad') as HTMLInputElement).checked,
        website: String(fd.get('website') || ''),
        elapsedMs: Date.now() - startedAt,
        lang: pageLang,
        refChannel,
      };
      if (submitBtn) submitBtn.disabled = true;
      if (submitNowBtn) submitNowBtn.disabled = true;
      if (msg) {
        msg.classList.remove('err');
        msg.textContent = copy.sending;
      }
      try {
        const ctrl = new AbortController();
        const timer = window.setTimeout(() => ctrl.abort(), 15000);
        const res = await fetch('/api/early-access', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(payload),
          signal: ctrl.signal,
        });
        window.clearTimeout(timer);
        const body = await res.json().catch(() => ({}));
        if (!res.ok || !body.ok) throw new Error(String(res.status));
        if (msg) {
          msg.classList.remove('err');
          msg.textContent = copy.ok;
        }
        form.classList.add('sent');
      } catch {
        if (msg) {
          msg.classList.add('err');
          msg.textContent = copy.fail + ' ';
          const a = document.createElement('a');
          a.href = `${BACKUP_FORM}?language=${pageLang === 'zh' ? 'zh-CN' : pageLang}`;
          a.rel = 'noopener';
          a.textContent = copy.failAlt;
          msg.appendChild(a);
        }
      } finally {
        if (submitBtn) submitBtn.disabled = false;
        if (submitNowBtn) submitNowBtn.disabled = false;
      }
    };

    form.addEventListener('submit', (e) => {
      e.preventDefault();
      sendForm();
    });
    submitNowBtn?.addEventListener('click', () => sendForm());
  }

  // Smooth year update
  const yearEl = document.querySelector('#year');
  if (yearEl) {
    yearEl.textContent = String(new Date().getFullYear());
  }
}

if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', initWebsiteV2, { once: true });
} else {
  initWebsiteV2();
}
