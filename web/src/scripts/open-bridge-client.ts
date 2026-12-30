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
  type ParsedOpenBridge,
} from '../lib/open-bridge.ts';

function setText(doc: Document, id: string, value: string): void {
  const el = doc.getElementById(id);
  if (el) el.textContent = value;
}

export function applyOpenBridgeToDocument(doc: Document, search: string): ParsedOpenBridge {
  const parsed = parseOpenBridgeParams(search);
  const meta = PAGE_LOCALES[parsed.lang];
  const copy = OPEN_BRIDGE_COPY[parsed.lang];

  doc.documentElement.lang = meta.htmlLang;
  doc.documentElement.dir = meta.dir;
  doc.documentElement.dataset.locale = parsed.lang;

  setText(doc, 'open-kicker', copy.kicker);
  setText(doc, 'open-heading', copy.heading);
  setText(doc, 'open-lead', copy.lead);
  setText(doc, 'open-context-label', copy.contextLabel);
  setText(doc, 'open-appstore-label', copy.appStoreBtn);
  setText(doc, 'open-return-label', copy.returnToolBtn);
  setText(doc, 'open-start-label', copy.startBtn);
  setText(doc, 'open-qr-heading', copy.qrHeading);
  setText(doc, 'open-qr-caption', copy.qrCaption);
  setText(doc, 'open-official-banner', copy.officialOnlyBanner);
  setText(doc, 'open-privacy-note', copy.privacyNote);

  const returnBtn = doc.getElementById('open-return-tool-btn') as HTMLAnchorElement | null;
  if (returnBtn) {
    returnBtn.setAttribute('href', resolveReturnToolPath(parsed));
  }

  const isOfficialOnly = isOfficialOnlyAttractionId(parsed.att);
  const officialBanner = doc.getElementById('open-official-banner');
  if (officialBanner) {
    officialBanner.hidden = !isOfficialOnly;
  }
  const webCheckoutZone = doc.querySelector<HTMLElement>('[data-bridge-zone="web-checkout"]');
  if (webCheckoutZone) {
    webCheckoutZone.hidden = isOfficialOnly;
  }

  const chips = describeOpenBridgeContext(parsed);
  const contextWrap = doc.getElementById('open-bridge-context');
  const chipList = doc.getElementById('open-context-chips');
  if (contextWrap && chipList) {
    while (chipList.firstChild) chipList.removeChild(chipList.firstChild);
    if (chips.length > 0) {
      for (const chip of chips) {
        const span = doc.createElement('span');
        span.className = 'open-chip bidi-ltr';
        span.setAttribute('dir', 'ltr');
        span.textContent = chip.value;
        chipList.append(span);
      }
      contextWrap.hidden = false;
    } else {
      contextWrap.hidden = true;
    }
  }

  const qrMount = doc.getElementById('open-qr-mount');
  if (qrMount) {
    const safeCanonicalUrl = buildOpenBridgeUniversalUrl(parsed);
    while (qrMount.firstChild) qrMount.removeChild(qrMount.firstChild);
    qrMount.append(renderQrCodeSvg(doc, safeCanonicalUrl, { quietZone: 4 }));
  }

  return parsed;
}

if (typeof document !== 'undefined' && typeof window !== 'undefined') {
  const run = () => applyOpenBridgeToDocument(document, window.location.search);
  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', run, { once: true });
  } else {
    run();
  }
}
