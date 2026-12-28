// Client interactions for login-free shared trip H5 (/t/{short_id}).
// Pure zero-dependency ES module using textContent only (ZERO innerHTML).

const shareId = document.body?.dataset?.shareId || '';
const modal = document.getElementById('ts-taxi-modal');
const modalTitle = document.getElementById('ts-taxi-title');
const modalAddr = document.getElementById('ts-taxi-addr');
const modalClose = document.getElementById('ts-taxi-close');

function closeTaxiModal() {
  if (modal) modal.hidden = true;
}

modalClose?.addEventListener('click', closeTaxiModal);
modal?.addEventListener('click', (event) => {
  if (event.target === modal) closeTaxiModal();
});
document.addEventListener('keydown', (event) => {
  if (event.key === 'Escape') closeTaxiModal();
});

for (const btn of document.querySelectorAll('[data-taxi-name]')) {
  btn.addEventListener('click', () => {
    if (!modal || !modalTitle || !modalAddr) return;
    modalTitle.textContent = btn.getAttribute('data-taxi-name') || '';
    modalAddr.textContent = btn.getAttribute('data-taxi-addr') || '';
    modal.hidden = false;
  });
}

for (const btn of document.querySelectorAll('[data-vote-btn]')) {
  btn.addEventListener('click', async () => {
    if (!shareId) return;
    const dayIndex = Number(btn.getAttribute('data-day'));
    const stopIndex = Number(btn.getAttribute('data-stop'));
    const reaction = btn.getAttribute('data-reaction');
    if (!Number.isSafeInteger(dayIndex) || !Number.isSafeInteger(stopIndex)) return;
    if (reaction !== 'upvote' && reaction !== 'swap') return;
    btn.disabled = true;
    try {
      const resp = await fetch(`/api/trip-share?id=${encodeURIComponent(shareId)}&op=vote`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
        body: JSON.stringify({ day_index: dayIndex, stop_index: stopIndex, reaction }),
      });
      if (!resp.ok) return;
      const data = await resp.json();
      const slotKey = `d${dayIndex}_s${stopIndex}`;
      const bucket = data?.votes?.[slotKey];
      if (!bucket) return;
      for (const key of ['upvote', 'swap']) {
        const counter = document.querySelector(`[data-vote-count="${slotKey}:${key}"]`);
        if (counter && Number.isSafeInteger(bucket[key])) {
          counter.textContent = String(bucket[key]);
        }
      }
    } finally {
      btn.disabled = false;
    }
  });
}
