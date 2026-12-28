// A conversation's saved trip comes from Lio history. Account-wide proposals, when
// enabled for this traveler, are reviewed and decided through JOURNEY@1.
import { permitsText } from './public-display.js';
import { isAuthRevocationError } from './session-isolation.js';

const labels = {
  en: {
    loading: 'Loading your itinerary…',
    refresh: 'Refresh',
    current: 'Itinerary from this chat',
    noTrip: 'Tell Lio where you’re going, how many days you have and what you’d love to do. Your daily plans will appear here once saved.',
    landscape: 'Suzhou, Jiangsu',
    history: 'Previous versions',
    earlier: 'Show earlier versions',
    unavailable: 'We couldn’t load this itinerary. Refresh to try again.',
    historyError: 'We couldn’t load earlier versions. Try again later.',
    version: 'Version',
    day: 'Day',
    fixed: 'Fixed',
    empty: 'No stops planned for this day.',
    changes: 'Suggested changes',
    review: 'Review changes',
    accept: 'Confirm and save',
    decline: 'Decline suggestion',
    cancel: 'Back',
    marked: 'Changes a stop you placed on the itinerary',
    restored: 'Brings back a stop you removed',
    timeCleared: 'Removes the scheduled time',
    pending: 'We’re checking whether your decision was saved.',
    check: 'Check status',
    saved: 'Your decision was saved.',
    refused: 'Nothing was saved. Refresh to see the latest itinerary.',
    stale: 'The itinerary has changed. Refresh and review it before confirming.',
    accountTrip: 'Your current trip',
    closed: 'This account can’t make trip changes across chats yet.',
    changeError: 'We couldn’t load trip suggestions across chats. Refresh to try again.',
    invalid: 'We can’t show all the changes here. Review them in the app.',
    storage: 'Your browser couldn’t keep a record of this action. Nothing was sent.',
    suggestion: 'Suggested change',
    reviewing: 'Check each change before you save.',
    declined: 'Suggestion declined.',
    loadLatest: 'Open the conversation to see its itinerary.',
    before: 'Before',
    after: 'Proposed',
  },
  zh: {
    loading: '正在加载行程…',
    refresh: '刷新',
    current: '这段对话里的行程',
    noTrip: '告诉 Lio 你想去哪儿、玩几天、最想体验什么。行程保存后，这里会列出每天的安排。',
    landscape: '江苏 · 苏州',
    history: '历史版本',
    earlier: '查看更早的版本',
    unavailable: '行程加载失败，请点「刷新」重试。',
    historyError: '暂时无法加载早期版本，请稍后再试。',
    version: '版本',
    day: '第',
    fixed: '固定',
    empty: '这一天还没有安排。',
    changes: '行程修改建议',
    review: '查看修改详情',
    accept: '确认并保存',
    decline: '不采纳',
    cancel: '返回',
    marked: '将改动你添加的地点',
    restored: '将恢复你删除的地点',
    timeCleared: '将取消原定时间',
    pending: '正在核对你的选择是否已保存。',
    check: '查看结果',
    saved: '你的选择已保存。',
    refused: '本次操作未保存，请刷新查看最新行程。',
    stale: '行程有更新，请刷新并核对最新安排后再确认。',
    accountTrip: '这趟出行',
    closed: '此账号暂时无法跨对话修改行程。',
    changeError: '暂时无法加载跨对话的行程修改建议，请点「刷新」重试。',
    invalid: '网页无法完整显示这组修改，请在 App 中核对。',
    storage: '浏览器无法保存操作凭证，本次操作未发送。',
    suggestion: '修改建议',
    reviewing: '保存前，请逐项核对以下修改。',
    declined: '已拒绝这条建议。',
    loadLatest: '加载当前对话后，即可查看对应行程。',
    before: '原安排',
    after: '建议安排',
  },
};

const kinds = {
  add_item: ['Add stop', '增加地点'],
  remove_item: ['Remove stop', '删除地点'],
  move_item: ['Move stop', '移动地点'],
  replace_item: ['Replace stop', '替换地点'],
  set_time: ['Change time', '更改时间'],
  reorder_day: ['Reorder stops', '调整顺序'],
  add_day: ['Add day', '增加一天'],
  remove_day: ['Remove day', '移除一天'],
  set_dates: ['Change dates', '更改日期'],
  rename_trip: ['Rename itinerary', '更改行程名'],
};

function element(tag, value, className) {
  const node = document.createElement(tag);
  if (value != null) node.textContent = value;
  if (className) node.className = className;
  return node;
}

function action(label, run, disabled = false) {
  const button = element('button', label, 'journey-action');
  button.type = 'button';
  button.disabled = disabled;
  button.addEventListener('click', run);
  return button;
}

function readCard(card) {
  if (
    !card ||
    !['LIO-trip-card.2', 'LIO-trip-card.3'].includes(card.version) ||
    typeof card.title !== 'string' ||
    !permitsText(card.title) ||
    typeof card.trip_id !== 'string' ||
    !Number.isSafeInteger(card.trip_version) ||
    card.trip_version < 1 ||
    !Array.isArray(card.days)
  )
    throw new Error('Invalid trip');
  for (const day of card.days) {
    if (day.day_index != null && (!Number.isSafeInteger(day.day_index) || day.day_index < 1))
      throw new Error('Invalid day');
    if (day.date != null && !/^\d{4}-\d{2}-\d{2}$/.test(day.date)) throw new Error('Invalid date');
    if (
      !Array.isArray(day.items) ||
      day.items.some(
        (item) =>
          typeof item.label !== 'string' ||
          !permitsText(item.label) ||
          [item.start_time, item.end_time].some(
            (v) => v != null && (typeof v !== 'string' || !/^\d{2}:\d{2}(?::\d{2})?$/.test(v)),
          ),
      )
    ) {
      throw new Error('Invalid trip day');
    }
  }
  return card;
}

export function readTripPage(data, conversation) {
  if (
    !data ||
    data.version !== 'LIO-trip-history.4' ||
    data.conversation_id !== conversation ||
    !Array.isArray(data.history) ||
    !(
      data.next_before === null ||
      (typeof data.next_before === 'string' && /^[1-9][0-9]{0,18}$/.test(data.next_before))
    )
  ) {
    throw new Error('Invalid trip history');
  }
  const current = data.current === null ? null : readCard(data.current);
  const history = data.history.map(readCard);
  let previous = current;
  for (const card of history) {
    if (previous && (previous.trip_id !== card.trip_id || previous.trip_version <= card.trip_version))
      throw new Error('Mismatched trip revision');
    previous = card;
  }
  return { current, history, next: data.next_before };
}

// Journey's full document must match the server's canonical UTF-8 hash before
// display. Lio history already projects a protected revision to a summary card.
function canonical(value) {
  if (Array.isArray(value)) return '[' + value.map(canonical).join(',') + ']';
  if (value !== null && typeof value === 'object') {
    return (
      '{' +
      Object.keys(value)
        .sort()
        .map((k) => JSON.stringify(k) + ':' + canonical(value[k]))
        .join(',') +
      '}'
    );
  }
  return JSON.stringify(value);
}

// Other site languages (fr/ja/ru/es/ko/ar) safely fall back to en until Ask Lio adds 7-lang UI and wire support.
const resolveLang = (lang) => (Object.hasOwn(labels, lang) ? lang : 'en');

async function accountCard(trip, lang) {
  const resolved = resolveLang(lang);
  const doc = trip.content;
  if (!['structured.3', 'structured.4'].includes(doc?.content_version))
    throw new Error('Unsupported journey content');
  const hash = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(canonical(doc)));
  const hex = Array.from(new Uint8Array(hash), (b) => b.toString(16).padStart(2, '0')).join('');
  if (trip.content_sha256 !== hex) throw new Error('Invalid journey digest');
  const days = doc.days.map((d) => ({ day_index: d.day_index, date: d.date, items: [] }));
  for (const item of doc.items) {
    const { start, end } = item.schedule;
    const day = days[start.day_index - 1];
    if (day?.day_index !== start.day_index) throw new Error('Invalid itinerary');
    const suggested = item.place?.state === 'unconfirmed';
    const prefix = suggested ? (resolved === 'zh' ? '待核实地点 · ' : 'Unconfirmed place · ') : '';
    if (typeof item.text !== 'string') throw new Error('Invalid stop');
    day.items.push({
      label: prefix + item.text,
      start_time: start.time.value,
      end_time: end.time.value,
      fixed: item.fixed.value,
    });
  }
  return readCard({
    version: doc.content_version === 'structured.4' ? 'LIO-trip-card.3' : 'LIO-trip-card.2',
    trip_id: trip.trip_id,
    trip_version: trip.version,
    title: doc.title,
    days,
  });
}

export async function readProposals(data, lang) {
  if (data?.version !== 'journey.1') throw new Error('Invalid journey');
  if (data.journey === null) return null;
  if (
    typeof data.journey?.journey_id !== 'string' ||
    data.journey.state !== 'active' ||
    !Array.isArray(data.proposals)
  )
    throw new Error('Invalid journey');
  return {
    id: data.journey.journey_id,
    trip: data.trip === null ? null : await accountCard(data.trip, lang),
    proposals: data.proposals.map((p) => {
      if (
        typeof p.proposal_ref !== 'string' ||
        typeof p.summary !== 'string' ||
        !permitsText(p.summary) ||
        !Array.isArray(p.ops) ||
        p.ops.length === 0 ||
        p.ops.some((o) => !Number.isSafeInteger(o.op) || o.op < 0)
      ) {
        throw new Error('Invalid trip proposal');
      }
      return { ref: p.proposal_ref, summary: p.summary, ids: p.ops.map((o) => o.op) };
    }),
  };
}

function dayLabel(n, lang) {
  return resolveLang(lang) === 'zh' ? '第' + n + '天' : 'Day ' + n;
}

// Unsupported mutations are left to the app. Never accept an operation whose
// signed review cannot be explained in full to the traveler.
export function describeDiff(diff, lang) {
  const resolved = resolveLang(lang);
  const base = labels[resolved];
  if (!Object.hasOwn(kinds, diff.kind)) throw new Error('Unsupported change');
  if (
    Object.keys(diff).some(
      (k) =>
        !['op', 'kind', 'item', 'before', 'after', 'time_cleared', 'day', 'marks', 'replaced'].includes(k),
    )
  ) {
    throw new Error('Unsupported change details');
  }
  const side = (value) => {
    if (value === null) return '';
    if (typeof value === 'string' && permitsText(value)) return value;
    if (
      typeof value !== 'object' ||
      typeof value.name !== 'string' ||
      !permitsText(value.name) ||
      !Number.isSafeInteger(value.day) ||
      value.day < 1 ||
      (value.time != null && (typeof value.time !== 'string' || !permitsText(value.time))) ||
      Object.keys(value).some((key) => !['name', 'day', 'time'].includes(key))
    )
      throw new Error('Unsupported detail');
    return [dayLabel(value.day, resolved), value.time, value.name].filter(Boolean).join(' · ');
  };
  const before = side(diff.before),
    after = side(diff.after);
  let title = kinds[diff.kind][resolved === 'zh' ? 1 : 0];
  if (['add_day', 'remove_day'].includes(diff.kind)) {
    if (!Number.isSafeInteger(diff.day) || diff.day < 1) throw new Error('Missing day');
    title += ' · ' + dayLabel(diff.day, resolved);
  } else if (!before && !after) throw new Error('Missing change details');
  const notes = [];
  if (diff.time_cleared) notes.push(base.timeCleared);
  for (const mark of diff.marks || []) {
    if (mark !== 'user' && mark !== 'tombstone') throw new Error('Unsupported mark');
    notes.push(mark === 'user' ? base.marked : base.restored);
  }
  return { title, before, after, notes };
}

export function readConfirmation(reply, proposal, lang) {
  if (
    typeof reply?.confirmation !== 'string' ||
    !reply.confirmation.startsWith('jc1.') ||
    !Number.isFinite(Date.parse(reply.expires_at)) ||
    Date.parse(reply.expires_at) <= Date.now() ||
    !Array.isArray(reply.diff) ||
    !reply.diff.length
  )
    throw new Error('Unusable confirmation');
  const ids = new Set(reply.diff.map((d) => d.op));
  if (ids.size !== proposal.ids.length || !proposal.ids.every((id) => ids.has(id)))
    throw new Error('Partial confirmation');
  reply.diff.forEach((d) => describeDiff(d, resolveLang(lang)));
  return reply;
}

export function createJourney({ root, request, locale, onUnauthorized, getConversation, accountKey }) {
  const pendingKey = 'g2c.web.journey.' + accountKey;
  let closed = false,
    revision = 0,
    busy = false,
    conversation = null,
    loading = false;
  let page = null,
    journey = null,
    review = null,
    tripError = '',
    journeyError = '',
    notice = '',
    pending = null;
  const expiredSession = (e) => isAuthRevocationError(e);
  const lang = () => resolveLang(locale());
  try {
    pending = sessionStorage.getItem(pendingKey);
  } catch {
    /* reads still work without storage */
  }

  function card(node, value) {
    const t = labels[lang()];
    node.append(element('h4', value.title));
    for (const [index, day] of value.days.entries()) {
      const group = element('section', null, 'journey-day');
      group.append(
        element('h5', [dayLabel(day.day_index ?? index + 1, lang()), day.date].filter(Boolean).join(' · ')),
      );
      if (!day.items.length) group.append(element('p', t.empty, 'journey-note'));
      const list = element('ol');
      for (const item of day.items) {
        const line = element('li');
        if (item.start_time || item.end_time)
          line.append(element('time', [item.start_time, item.end_time].filter(Boolean).join('–')));
        line.append(element('span', item.label));
        if (item.fixed === true) line.append(element('small', t.fixed));
        list.append(line);
      }
      group.append(list);
      node.append(group);
    }
  }

  function render() {
    if (closed) return;
    const t = labels[lang()],
      fragment = document.createDocumentFragment();
    const toolbar = element('header', null, 'journey-tools');
    toolbar.append(
      element('h3', t.current),
      action(t.refresh, () => refresh(), busy || loading),
    );
    fragment.append(toolbar);
    if (pending) {
      const row = element('div', null, 'journey-receipt');
      row.append(
        element('p', t.pending),
        action(t.check, () => reconcile(), busy),
      );
      fragment.append(row);
    } else if (notice) fragment.append(element('p', t[notice], 'journey-note'));
    if (tripError) fragment.append(element('p', t[tripError], 'journey-note'));
    else if (page?.current) card(fragment, page.current);
    else if (
      !loading && !pending && !journeyError && !page?.history.length && !journey?.trip && !journey?.proposals.length
    ) {
      const photo = element('figure', null, 'journey-landscape');
      photo.append(element('figcaption', t.landscape));
      fragment.append(photo, element('p', t.noTrip, 'journey-note'));
    } else
      fragment.append(
        element('p', loading ? t.loading : conversation ? t.noTrip : t.loadLatest, 'journey-note'),
      );
    if (page?.history.length) {
      fragment.append(element('h3', t.history));
      for (const trip of page.history) {
        const details = element('details');
        details.append(element('summary', t.version + ' ' + trip.trip_version + ' · ' + trip.title));
        card(details, trip);
        fragment.append(details);
      }
    }
    if (page?.next) fragment.append(action(t.earlier, earlier, busy || loading));
    if (journeyError) fragment.append(element('p', t[journeyError], 'journey-note'));
    if (
      journey?.trip &&
      (journey.trip.trip_id !== page?.current?.trip_id ||
        journey.trip.trip_version !== page?.current?.trip_version)
    ) {
      fragment.append(element('h3', t.accountTrip));
      card(fragment, journey.trip);
    }
    if (journey?.proposals.length) {
      fragment.append(element('h3', t.changes));
      for (const p of journey.proposals) {
        const row = element('section', null, 'journey-change');
        row.append(element('h4', p.summary || t.suggestion));
        if (review?.ref === p.ref) {
          row.append(element('p', t.reviewing));
          const list = element('ol');
          for (const d of review.reply.diff) {
            const info = describeDiff(d, lang()),
              li = element('li');
            li.append(element('strong', info.title));
            if (info.before) li.append(element('p', t.before + ' · ' + info.before));
            if (info.after) li.append(element('p', t.after + ' · ' + info.after));
            for (const note of info.notes) li.append(element('small', note));
            list.append(li);
          }
          row.append(
            list,
            action(t.accept, () => decide('accept', p), busy || !!pending),
            action(
              t.cancel,
              () => {
                review = null;
                render();
              },
              busy,
            ),
          );
        } else
          row.append(
            action(t.review, () => prepare(p), busy || loading || !!pending),
            action(t.decline, () => decide('decline', p), busy || loading || !!pending),
          );
        fragment.append(row);
      }
    }
    root.replaceChildren(fragment);
  }

  async function refresh() {
    if (closed || busy) return;
    const current = ++revision,
      cid = getConversation();
    if (cid !== conversation) {
      page = null;
      journey = null;
      review = null;
    }
    conversation = cid;
    loading = true;
    render();
    const [history, account] = await Promise.allSettled([
      cid
        ? request('trip', { query: { conversation_id: cid } }).then((data) => readTripPage(data, cid))
        : null,
      request('journey').then((data) => readProposals(data, lang())),
    ]);
    if (closed || current !== revision) return;
    if (getConversation() !== cid) {
      loading = false;
      return refresh();
    }
    loading = false;
    const authFailure = [history, account].find((r) => r.status === 'rejected' && expiredSession(r.reason));
    if (authFailure) {
      onUnauthorized(authFailure.reason);
      return;
    }
    page = history.status === 'fulfilled' ? history.value : null;
    tripError = history.status === 'rejected' ? 'unavailable' : '';
    journey = account.status === 'fulfilled' ? account.value : null;
    journeyError =
      account.status === 'fulfilled'
        ? ''
        : [403, 404].includes(account.reason?.status)
          ? 'closed'
          : 'changeError';
    if (
      review &&
      (!journey || review.journey !== journey.id || !journey.proposals.some((p) => p.ref === review.ref))
    )
      review = null;
    render();
  }

  async function earlier() {
    if (closed || busy || loading || !page?.next) return;
    const current = ++revision,
      cid = conversation;
    loading = true;
    render();
    try {
      const value = readTripPage(
        await request('trip', { query: { conversation_id: cid, before: page.next } }),
        cid,
      );
      if (closed || current !== revision) return;
      const last = page.history.at(-1) ?? page.current;
      if (
        value.current ||
        value.next === page.next ||
        value.history.some((t) => t.trip_id !== last?.trip_id || t.trip_version >= last.trip_version)
      )
        throw new Error('History changed');
      page.history.push(...value.history);
      page.next = value.next;
    } catch (e) {
      if (closed || current !== revision) return;
      if (expiredSession(e)) {
        onUnauthorized(e);
        return;
      }
      notice = 'historyError';
    } finally {
      if (!closed && current === revision) {
        loading = false;
        render();
      }
    }
  }

  async function prepare(p) {
    if (closed || busy || pending || !journey || loading) return;
    const id = journey.id;
    busy = true;
    notice = '';
    review = null;
    render();
    try {
      const reply = await request('confirmation', {
        method: 'POST',
        body: { journey_id: id, proposal_ref: p.ref, op_ids: p.ids },
      });
      if (closed || getConversation() !== conversation) return;
      if (reply?.state === 'not_saved') notice = 'stale';
      else review = { journey: id, ref: p.ref, reply: readConfirmation(reply, p, lang()) };
    } catch (e) {
      if (closed) return;
      if (expiredSession(e)) {
        onUnauthorized(e);
        return;
      }
      notice = 'invalid';
    } finally {
      if (!closed) {
        busy = false;
        render();
      }
    }
  }

  function settle(reply, operation) {
    if (reply?.action_id !== pending || !['saved', 'not_saved'].includes(reply.state)) return;
    sessionStorage.removeItem(pendingKey);
    pending = null;
    review = null;
    notice =
      reply.state === 'saved'
        ? operation === 'decline'
          ? 'declined'
          : 'saved'
        : reply.reason === 'stale'
          ? 'stale'
          : 'refused';
  }

  async function reconcile() {
    if (closed || busy || !pending) return;
    busy = true;
    render();
    try {
      const reply = await request('action', { query: { id: pending } });
      if (!closed) settle(reply);
    } catch (e) {
      if (!closed && expiredSession(e)) onUnauthorized(e);
    } finally {
      if (!closed) {
        busy = false;
        await refresh();
      }
    }
  }

  async function decide(operation, p) {
    if (closed || busy || pending || !journey || loading || getConversation() !== conversation) return;
    const body = { journey_id: journey.id, proposal_ref: p.ref };
    if (operation === 'accept') {
      if (
        !review ||
        p.ref !== review.ref ||
        journey.id !== review.journey ||
        Date.parse(review.reply.expires_at) <= Date.now()
      ) {
        review = null;
        notice = 'stale';
        render();
        return;
      }
      body.op_ids = p.ids;
      body.confirmation = review.reply.confirmation;
    }
    body.client_action_id = 'app-' + crypto.randomUUID();
    try {
      sessionStorage.setItem(pendingKey, body.client_action_id);
    } catch {
      notice = 'storage';
      render();
      return;
    }
    pending = body.client_action_id;
    busy = true;
    review = null;
    notice = '';
    render();
    try {
      const reply = await request(operation, { method: 'POST', body });
      if (!closed) settle(reply, operation);
    } catch (e) {
      if (!closed && expiredSession(e)) onUnauthorized(e);
      // The request may already have committed. Preserve its exact ID for lookup.
    } finally {
      if (!closed) {
        busy = false;
        if (pending) await reconcile();
        else await refresh();
      }
    }
  }

  render();
  return {
    render,
    refresh,
    canSwitchConversation: () => !busy && !pending,
    destroy({ clearPending = false } = {}) {
      closed = true;
      ++revision;
      page = null;
      journey = null;
      review = null;
      if (clearPending) {
        pending = null;
        try {
          sessionStorage.removeItem(pendingKey);
        } catch {
          /* Storage optional */
        }
      }
      root.replaceChildren();
    },
  };
}
