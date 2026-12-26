// Go2China v4 Focus-First Architecture — Pure ShowCard Surface & Offline Static Emergency Card.
// Spec §1.1 (items 6 & 7) & Adversarial Case #20:
// - ShowCard: STRICTLY ZERO chat history, ZERO focus bar, ZERO personal privacy/allergy raw quotes,
//   ZERO background notification body.
// - Emergency Card: 100% local static data (110/120/119/122/12308/12367 + Chinese bystander card),
//   ZERO auth, ZERO network, ZERO LLM wait, opens instantly offline.
// Pure ES module (browser & Node.js compatible). ZERO innerHTML / inline styles.

import { permitsText } from './public-display.js';
import { sanitizeOcrDisplay } from './v4_focus_bar.js';
import { normalizeV4Locale, v4t } from './v4_i18n.js';

export const SHOWCARD_ALLOWED_KINDS = Object.freeze([
  'taxi',
  'restaurant',
  'allergy_check',
  'hotel',
  'ticket',
]);

// Explicitly excluded sensitive/contextual fields that MUST NEVER enter ShowCard DOM.
export const SHOWCARD_FORBIDDEN_FIELDS = Object.freeze([
  'history',
  'turns',
  'chatHistory',
  'messages',
  'focusBar',
  'focusCapsules',
  'focusRefs',
  'rawAllergyQuote',
  'allergyQuote',
  'privacyReason',
  'sensitiveReason',
  'medicalHistory',
  'medical',
  'diagnosis',
  'email',
  'userId',
  'sessionId',
  'notificationBody',
  'notifications',
  'noticeText',
  'backgroundNotice',
]);

export const OFFLINE_EMERGENCY_CODES = Object.freeze(['110', '120', '119', '122', '12308', '12367']);

function cleanField(val, maxLength = 240) {
  if (typeof val !== 'string') return '';
  const cleaned = sanitizeOcrDisplay(val, { maxLength }).text;
  if (!cleaned || !permitsText(cleaned)) return '';
  return cleaned;
}

/**
 * Strictly allowlist and sanitize ShowCard payload.
 * Guarantees zero leakage of chat history, focus state, privacy quotes, or background notifications.
 */
export function sanitizeShowCardPayload(raw = {}) {
  const input = raw && typeof raw === 'object' ? raw : {};
  const kind = SHOWCARD_ALLOWED_KINDS.includes(input.kind) ? input.kind : 'restaurant';

  const zhHeadline = cleanField(input.zhHeadline, 180) || '请帮我查看这张中文信息卡，谢谢。';
  const zhSubline = cleanField(input.zhSubline, 240);
  const addressZh = cleanField(input.addressZh, 220);
  const phonetic = cleanField(input.phonetic, 180);
  const venueName = cleanField(input.venueName, 120);
  const localDateLabel = cleanField(input.localDateLabel, 80);
  const userSubtitle = cleanField(input.userSubtitle, 240);

  return Object.freeze({
    kind,
    zhHeadline,
    zhSubline,
    addressZh,
    phonetic,
    venueName,
    localDateLabel,
    userSubtitle,
    // Explicit purity attestation fields
    containsHistory: false,
    containsFocusBar: false,
    containsPrivateNotes: false,
    containsNotifications: false,
  });
}

/**
 * Build static offline emergency card payload synchronously with ZERO auth, ZERO network, ZERO LLM.
 */
export function getOfflineEmergencyCardData(locale = 'en') {
  const loc = normalizeV4Locale(locale);
  const numbers = v4t(loc, 'emergencyNumbers');
  return Object.freeze({
    offlineReady: true,
    requiresAuth: false,
    requiresNetwork: false,
    requiresLlm: false,
    locale: loc,
    title: v4t(loc, 'emergencyTitle'),
    offlineBadge: v4t(loc, 'emergencyOfflineBadge'),
    bystanderTitle: v4t(loc, 'emergencyBystanderTitle'),
    bystanderZh: v4t(loc, 'emergencyBystanderZh'),
    disclaimer: v4t(loc, 'emergencyDisclaimer'),
    closeLabel: v4t(loc, 'emergencyClose'),
    numbers: Object.freeze(
      numbers.map((item) =>
        Object.freeze({
          number: item.number,
          telHref: `tel:${item.number}`,
          title: item.title,
          zh: item.zh,
          note: item.note,
          callLabel: v4t(loc, 'emergencyCall', { num: item.number }),
        }),
      ),
    ),
  });
}

function el(doc, tag, cls, text) {
  const node = doc.createElement(tag);
  if (cls) node.className = cls;
  if (text !== undefined) node.textContent = text;
  return node;
}

/**
 * Mount the strictly isolated ShowCard dialog controller.
 * Suppresses any background notice banner while open and exposes full/half screen toggle.
 */
export function createShowCardController({
  doc = globalThis.document,
  dialogEl,
  noticeEl = null,
  backgroundRootEl = null,
  getLocale = () => 'en',
}) {
  if (!doc || !dialogEl) {
    throw new Error('createShowCardController requires doc and dialogEl');
  }

  let currentCard = null;
  let displayMode = 'full'; // 'full' | 'half'
  let noticeWasHidden = true;

  function render() {
    const loc = normalizeV4Locale(getLocale());
    dialogEl.classList.toggle('v4-showcard-dialog--half', displayMode === 'half');
    dialogEl.classList.toggle('v4-showcard-dialog--full', displayMode === 'full');
    dialogEl.replaceChildren();
    if (!currentCard) return;

    const shell = el(doc, 'div', 'v4-showcard-surface');
    shell.dataset.showcardPure = 'true';
    shell.dataset.showcardKind = currentCard.kind;

    const header = el(doc, 'header', 'v4-showcard-header');
    const title = el(doc, 'h2', 'v4-showcard-title', v4t(loc, 'showCardTitle'));
    title.id = 'showcard-title';
    const controls = el(doc, 'div', 'v4-showcard-controls');

    const modeBtn = el(
      doc,
      'button',
      'quiet v4-showcard-mode-btn',
      displayMode === 'full' ? v4t(loc, 'showCardHalf') : v4t(loc, 'showCardFull'),
    );
    modeBtn.type = 'button';
    modeBtn.addEventListener('click', () => {
      displayMode = displayMode === 'full' ? 'half' : 'full';
      render();
    });

    const closeBtn = el(doc, 'button', 'quiet v4-showcard-close-btn', v4t(loc, 'showCardClose'));
    closeBtn.type = 'button';
    closeBtn.addEventListener('click', () => close());

    controls.append(modeBtn, closeBtn);
    header.append(title, controls);
    shell.append(header);

    const body = el(doc, 'div', 'v4-showcard-body');
    if (currentCard.venueName || currentCard.localDateLabel) {
      const meta = el(
        doc,
        'p',
        'v4-showcard-meta',
        [currentCard.venueName, currentCard.localDateLabel].filter(Boolean).join(' · '),
      );
      body.append(meta);
    }

    const zhMain = el(doc, 'p', 'v4-showcard-zh-headline', currentCard.zhHeadline);
    zhMain.lang = 'zh-CN';
    body.append(zhMain);

    if (currentCard.zhSubline) {
      const zhSub = el(doc, 'p', 'v4-showcard-zh-subline', currentCard.zhSubline);
      zhSub.lang = 'zh-CN';
      body.append(zhSub);
    }
    if (currentCard.addressZh) {
      const addr = el(doc, 'p', 'v4-showcard-address', currentCard.addressZh);
      addr.lang = 'zh-CN';
      body.append(addr);
    }
    if (currentCard.phonetic) {
      body.append(el(doc, 'p', 'v4-showcard-phonetic', currentCard.phonetic));
    }
    if (currentCard.userSubtitle) {
      body.append(el(doc, 'p', 'v4-showcard-subtitle', currentCard.userSubtitle));
    }

    shell.append(body);
    shell.append(el(doc, 'p', 'v4-showcard-clean-hint', v4t(loc, 'showCardCleanHint')));
    dialogEl.append(shell);
  }

  function open(rawPayload, { mode = 'full' } = {}) {
    currentCard = sanitizeShowCardPayload(rawPayload);
    displayMode = mode === 'half' ? 'half' : 'full';
    if (noticeEl) {
      // Only capture noticeWasHidden on the initial open so repeated open() calls never clobber it.
      if (noticeEl.dataset.showcardSuppressed !== 'true') {
        noticeWasHidden = Boolean(noticeEl.hidden);
      }
      noticeEl.hidden = true;
      noticeEl.dataset.showcardSuppressed = 'true';
    }
    if (backgroundRootEl && 'inert' in backgroundRootEl) {
      backgroundRootEl.inert = true;
    }
    render();
    if (typeof dialogEl.showModal === 'function' && !dialogEl.open) {
      dialogEl.showModal();
    } else {
      dialogEl.open = true;
      dialogEl.hidden = false;
    }
    return currentCard;
  }

  /** Record a background notice state update while ShowCard stays strictly suppressed. */
  function syncSuppressedNotice(hasNotice) {
    if (noticeEl && noticeEl.dataset.showcardSuppressed === 'true') {
      noticeWasHidden = !hasNotice;
      noticeEl.hidden = true;
    }
  }

  function close() {
    currentCard = null;
    if (typeof dialogEl.close === 'function' && dialogEl.open) {
      dialogEl.close();
    } else {
      dialogEl.open = false;
      dialogEl.hidden = true;
    }
    dialogEl.replaceChildren();
    if (noticeEl && noticeEl.dataset.showcardSuppressed === 'true') {
      delete noticeEl.dataset.showcardSuppressed;
      noticeEl.hidden = noticeWasHidden;
    }
    if (backgroundRootEl && 'inert' in backgroundRootEl) {
      backgroundRootEl.inert = false;
    }
  }

  dialogEl.addEventListener('cancel', () => {
    close();
  });

  return {
    open,
    close,
    render,
    syncSuppressedNotice,
    get isOpen() {
      return Boolean(dialogEl.open && currentCard);
    },
    get displayMode() {
      return displayMode;
    },
    get currentCard() {
      return currentCard;
    },
  };
}

/**
 * Mount the Local Offline Static Emergency Card controller.
 * Operates synchronously with ZERO auth, ZERO network requests, ZERO LLM wait.
 */
export function createEmergencyCardController({
  doc = globalThis.document,
  dialogEl,
  getLocale = () => 'en',
}) {
  if (!doc || !dialogEl) {
    throw new Error('createEmergencyCardController requires doc and dialogEl');
  }

  let isOpenState = false;

  function render() {
    const data = getOfflineEmergencyCardData(getLocale());
    dialogEl.replaceChildren();

    const shell = el(doc, 'div', 'v4-emergency-surface');
    shell.dataset.offlineStatic = 'true';

    const header = el(doc, 'header', 'v4-emergency-header');
    const titleWrap = el(doc, 'div', 'v4-emergency-title-wrap');
    const title = el(doc, 'h2', 'v4-emergency-title', data.title);
    title.id = 'emergency-title';
    const badge = el(doc, 'span', 'v4-emergency-badge', data.offlineBadge);
    titleWrap.append(title, badge);

    const closeBtn = el(doc, 'button', 'quiet v4-emergency-close', data.closeLabel);
    closeBtn.type = 'button';
    closeBtn.addEventListener('click', () => close());

    header.append(titleWrap, closeBtn);
    shell.append(header);

    // Bystander Chinese ShowCard block
    const bystander = el(doc, 'section', 'v4-emergency-bystander');
    bystander.append(el(doc, 'h3', 'v4-emergency-bystander-label', data.bystanderTitle));
    const zhP = el(doc, 'p', 'v4-emergency-bystander-zh', data.bystanderZh);
    zhP.lang = 'zh-CN';
    bystander.append(zhP);
    shell.append(bystander);

    // Verified mainland China emergency numbers grid
    const list = el(doc, 'ul', 'v4-emergency-grid');
    for (const item of data.numbers) {
      const li = el(doc, 'li', 'v4-emergency-card');
      li.dataset.emergencyCode = item.number;

      const top = el(doc, 'div', 'v4-emergency-card-top');
      const numEl = el(doc, 'strong', 'v4-emergency-number', item.number);
      const zhLabel = el(doc, 'span', 'v4-emergency-zh', item.zh);
      zhLabel.lang = 'zh-CN';
      top.append(numEl, zhLabel);

      const titleEl = el(doc, 'div', 'v4-emergency-name', item.title);
      const noteEl = el(doc, 'p', 'v4-emergency-note', item.note);

      const callLink = el(doc, 'a', 'v4-emergency-call', item.callLabel);
      callLink.href = item.telHref;

      li.append(top, titleEl, noteEl, callLink);
      list.append(li);
    }
    shell.append(list);

    shell.append(el(doc, 'p', 'v4-emergency-disclaimer', data.disclaimer));
    dialogEl.append(shell);
  }

  function open() {
    isOpenState = true;
    render();
    if (typeof dialogEl.showModal === 'function' && !dialogEl.open) {
      dialogEl.showModal();
    } else {
      dialogEl.open = true;
      dialogEl.hidden = false;
    }
    return getOfflineEmergencyCardData(getLocale());
  }

  function close() {
    isOpenState = false;
    if (typeof dialogEl.close === 'function' && dialogEl.open) {
      dialogEl.close();
    } else {
      dialogEl.open = false;
      dialogEl.hidden = true;
    }
    dialogEl.replaceChildren();
  }

  dialogEl.addEventListener('cancel', () => {
    close();
  });

  return {
    open,
    close,
    render: () => {
      if (isOpenState) render();
    },
    get isOpen() {
      return isOpenState;
    },
  };
}
