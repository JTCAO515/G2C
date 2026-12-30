// Shared lightweight DOM utilities for per-tool client scripts.
// Security invariant: ZERO innerHTML / outerHTML / insertAdjacentHTML / document.write / eval.

export function clearChildren(el: HTMLElement): void {
  while (el.firstChild) {
    el.removeChild(el.firstChild);
  }
}

export function syncQueryParam(key: string, value: string): void {
  if (window.location.protocol === 'file:' || !window.history?.replaceState) return;
  try {
    const next = new URL(window.location.href);
    if (value) next.searchParams.set(key, value);
    else next.searchParams.delete(key);
    window.history.replaceState(null, '', next.pathname + next.search + next.hash);
  } catch {
    // Ignore history API restrictions in sandboxed origins
  }
}

export function downloadTextFile(filename: string, content: string, mimeType: string): void {
  const blob = new Blob([content], { type: mimeType });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export function createDirArrowSpan(): HTMLSpanElement {
  const span = document.createElement('span');
  span.className = 'dir-arrow';
  span.setAttribute('aria-hidden', 'true');
  span.textContent = '→';
  return span;
}

export function updateOpenBridgeLink(
  root: ParentNode,
  updates: Partial<Record<'tool' | 'hub' | 'cc' | 'att' | 'pair', string | null>>,
): void {
  const anchor = root.querySelector<HTMLAnchorElement>(
    '[data-cta-channel="app-universal-link"] a[href^="/r/open"]',
  );
  if (!anchor) return;
  try {
    const parsed = new URL(anchor.getAttribute('href') || '/r/open', 'https://go2china.space');
    for (const [k, v] of Object.entries(updates)) {
      if (v) parsed.searchParams.set(k, v);
      else parsed.searchParams.delete(k);
    }
    const qs = parsed.searchParams.toString();
    anchor.setAttribute('href', qs ? `/r/open?${qs}` : '/r/open');
  } catch {
    // Keep server-rendered safe fallback URL
  }
}

export function onDomReady(fn: () => void): void {
  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', fn, { once: true });
  } else {
    fn();
  }
}
