// Client-side zero-PII progressive enhancement for /r/open.
// Strictly whitelisted enum parsing only — uses textContent & createElement exclusively,
// zero raw user input echo, zero storage writes, zero third-party network calls.
import { renderQrCodeSvg } from '../../chat/qr-iso18004.js';
import { PAGE_LOCALES } from '../data/seo.ts';
import {
  OPEN_BRIDGE_COPY,
  buildOpenBridgeUniversalUrl,
  describeOpenBridgeContext,
  isOfficialOnlyAttractionId,
  parseOpenBridgeParams,
  resolveReturnToolPath,
} from '../lib/open-bridge.ts';

function setText(id: string, value: string): void {
  const el = document.getElementById(id);
  if (el) el.textContent = value;
}

function initOpenBridge(): void {
  const parsed = parseOpenBridgeParams(window.location.search);
  const meta = PAGE_LOCALES[parsed.lang];
  const copy = OPEN_BRIDGE_COPY[parsed.lang];

  document.documentElement.lang = meta.htmlLang;
  document.documentElement.dir = meta.dir;
  document.documentElement.dataset.locale = parsed.lang;

  setText('open-kicker', copy.kicker);
  setText('open-heading', copy.heading);
  setText('open-lead', copy.lead);
  setText('open-context-label', copy.contextLabel);
  setText('open-appstore-label', copy.appStoreBtn);
  setText('open-return-label', copy.returnToolBtn);
  setText('open-start-label', copy.startBtn);
  setText('open-qr-heading', copy.qrHeading);
  setText('open-qr-caption', copy.qrCaption);
  setText('open-official-banner', copy.officialOnlyBanner);
  setText('open-privacy-note', copy.privacyNote);

  const returnBtn = document.getElementById('open-return-tool-btn') as HTMLAnchorElement | null;
  if (returnBtn) {
    returnBtn.setAttribute('href', resolveReturnToolPath(parsed));
  }

  const officialBanner = document.getElementById('open-official-banner');
  if (officialBanner) {
    officialBanner.hidden = !isOfficialOnlyAttractionId(parsed.att);
  }

  const chips = describeOpenBridgeContext(parsed);
  const contextWrap = document.getElementById('open-bridge-context');
  const chipList = document.getElementById('open-context-chips');
  if (contextWrap && chipList) {
    while (chipList.firstChild) chipList.removeChild(chipList.firstChild);
    if (chips.length > 0) {
      for (const chip of chips) {
        const span = document.createElement('span');
        span.className = 'open-chip';
        if (chip.key === 'hub' || chip.key === 'cc') {
          span.setAttribute('dir', 'ltr');
          span.classList.add('bidi-ltr');
        }
        span.textContent = chip.value;
        chipList.append(span);
      }
      contextWrap.hidden = false;
    } else {
      contextWrap.hidden = true;
    }
  }

  const qrMount = document.getElementById('open-qr-mount');
  if (qrMount) {
    const safeCanonicalUrl = buildOpenBridgeUniversalUrl(parsed);
    while (qrMount.firstChild) qrMount.removeChild(qrMount.firstChild);
    qrMount.append(renderQrCodeSvg(document, safeCanonicalUrl, { quietZone: 4 }));
  }
}

if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', initOpenBridge, { once: true });
} else {
  initOpenBridge();
}
