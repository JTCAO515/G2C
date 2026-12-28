// Go2China B110-5 — 8-Language Desktop Dual-Pane `/plan` Workbench
// Uses closed `AnswerBlock.v2` renderer + short-lived direct SSE token (`POST /api/chat?op=stream-token`)
// to offload Vercel streaming, plus zero-PII `/t/{id}` share publishing and offline `.ics` export.
// Zero `innerHTML` anywhere; all DOM nodes built via `createElement` + `textContent`.

import { formatDayLabel } from './journey.js';
import { renderAnswerBlockBatch } from './v4_answer_block_renderer.js';
import { CITY_NAMES, HTML_LANG_MAP, V4_SUPPORTED_LOCALES, normalizeV4Locale } from './v4_i18n.js';
import { SseFrameParser } from './v4_sse_client.js';

export const PLAN_LOCALES = V4_SUPPORTED_LOCALES;

export const PLAN_COPY = Object.freeze({
  en: {
    title: 'China Trip Workbench',
    badge: '8 Languages · AnswerBlock v2 · Direct SSE',
    leftTitle: 'Lio Trip Advisor',
    rightTitle: 'Live Itinerary & Readiness',
    signedOutNote: 'Preview mode — sign in to sync your saved trip, stream live turns via short-lived HK SSE tokens, and publish /t/ share links.',
    signedInNote: 'Connected — live turns stream directly to HK using short-lived 60s SSE tokens (Vercel offload active).',
    directSseActive: 'Direct HK SSE token active',
    fallbackSseNote: 'Using same-origin SSE relay fallback',
    placeholder: 'Ask Lio to build or refine a Beijing / Shanghai / Xi’an / Chengdu route…',
    send: 'Send to Lio',
    signIn: 'Sign in',
    shareBtn: 'Publish Zero-PII Share Link (/t/)',
    exportIcs: 'Export .ics Calendar',
    starterCta: 'China Ready Starter Pack ($34.99)',
    shareHint: 'Shared /t/ links strictly strip room numbers, flight PNRs, passport numbers, phones, emails & allergies.',
    shareSignInRequired: 'Sign in first to generate a revocable /t/ share link.',
    shareCreated: 'Share link ready (strict zero-PII allowlist):',
    sampleSummary: 'Sample AnswerBlock v2 decision card — official-only venues always route to zero-commission official portals.',
  },
  zh: {
    title: '中国行程双栏工作台',
    badge: '8 语支持 · AnswerBlock v2 · 短时直连 SSE',
    leftTitle: 'Lio 行程顾问',
    rightTitle: '实时行程单与行前准备',
    signedOutNote: '当前为预览模式 — 登录后可同步正式行程、通过 60 秒短时令牌直连香港 SSE 卸载 Vercel，并生成 /t/ 脱敏分享页。',
    signedInNote: '已登录 — 实时对话通过 60 秒短时 SSE 令牌直连香港节点（已卸载 Vercel 流量）。',
    directSseActive: '香港直连 SSE 令牌已生效',
    fallbackSseNote: '已平滑回退同源 SSE 通道',
    placeholder: '告诉 Lio 你的出发城市、天数和偏好，例如：北京 + 西安 6 天经典行程…',
    send: '发送给 Lio',
    signIn: '登录账号',
    shareBtn: '生成零隐私分享页 (/t/)',
    exportIcs: '导出 .ics 日历',
    starterCta: '行前大礼包 ($34.99)',
    shareHint: '分享链接严格执行白名单脱敏：自动剥离房号、PNR 订单号、护照号、手机号、邮箱与过敏史。',
    shareSignInRequired: '请先登录后再生成可随时撤回的 /t/ 分享链接。',
    shareCreated: '脱敏行程分享链接已就绪（零 PII 泄露）：',
    sampleSummary: 'AnswerBlock v2 决策卡片示例 — 10 家官方独家景点严格仅跳转官方渠道、零佣金。',
  },
  ja: {
    title: '中国旅行プラン・ワークベンチ',
    badge: '8言語対応 · AnswerBlock v2 · 直接SSE',
    leftTitle: 'Lio 旅程アドバイザー',
    rightTitle: 'リアルタイム旅程＆出発準備',
    signedOutNote: 'プレビュー中 — サインインすると旅程の保存、60秒短期トークンによる香港直接SSE配信、/t/共有リンク発行が使えます。',
    signedInNote: 'サインイン済み — 60秒短期SSEトークンで香港APIへ直接ストリーミング接続します。',
    directSseActive: '香港直接SSEトークン有効',
    fallbackSseNote: '同一オリジンSSEリレーにフォールバック中',
    placeholder: '北京・上海・西安・成都の日程や希望をLioに入力してください…',
    send: 'Lioに送信',
    signIn: 'サインイン',
    shareBtn: 'ゼロPII共有リンク発行 (/t/)',
    exportIcs: '.icsカレンダー出力',
    starterCta: 'China Readyスターターパック ($34.99)',
    shareHint: '共有リンクでは部屋番号・予約番号(PNR)・パスポート番号・電話番号・メール・アレルギー情報を完全に除外します。',
    shareSignInRequired: '取り消し可能な /t/ 共有リンクを作成するにはサインインしてください。',
    shareCreated: '共有リンクを作成しました（ゼロPII）：',
    sampleSummary: 'AnswerBlock v2 判定カード例 — 公式限定10施設は常に手数料ゼロの公式窓口へ案内します。',
  },
  ko: {
    title: '중국 여행 플래너 워크벤치',
    badge: '8개 언어 · AnswerBlock v2 · 직접 SSE',
    leftTitle: 'Lio 여행 어드바이저',
    rightTitle: '실시간 일정 및 출발 준비',
    signedOutNote: '미리보기 모드 — 로그인하면 일정 저장, 60초 단기 토큰 기반 홍콩 직접 SSE 스트리밍 및 /t/ 공유 링크 생성이 가능합니다.',
    signedInNote: '연결됨 — 60초 단기 SSE 토큰으로 홍콩 API에 직접 연결하여 스트리밍합니다.',
    directSseActive: '홍콩 직접 SSE 토큰 활성',
    fallbackSseNote: '동일 출처 SSE 릴레이 폴백 사용 중',
    placeholder: '베이징·상하이·시안·청두 일정이나 선호 사항을 Lio에게 물어보세요…',
    send: 'Lio에게 보내기',
    signIn: '로그인',
    shareBtn: '제로 PII 공유 링크 생성 (/t/)',
    exportIcs: '.ics 캘린더 내보내기',
    starterCta: 'China Ready 스타터 팩 ($34.99)',
    shareHint: '공유 링크는 객실 번호, 항공 PNR, 여권 번호, 전화번호, 이메일, 알레르기 정보를 엄격히 제외합니다.',
    shareSignInRequired: '언제든 취소 가능한 /t/ 공유 링크를 만들려면 먼저 로그인하세요.',
    shareCreated: '공유 링크가 준비되었습니다 (제로 PII):',
    sampleSummary: 'AnswerBlock v2 의사결정 카드 예시 — 공식 전용 10개 명소는 수수료 없는 공식 채널로만 연결됩니다.',
  },
  fr: {
    title: 'Atelier d’itinéraire Chine',
    badge: '8 langues · AnswerBlock v2 · SSE direct',
    leftTitle: 'Conseiller Lio',
    rightTitle: 'Itinéraire en direct & préparation',
    signedOutNote: 'Mode aperçu — connectez-vous pour synchroniser votre voyage, diffuser via jetons SSE HK courte durée (60 s) et publier des liens /t/.',
    signedInNote: 'Connecté — flux SSE direct vers HK via jetons courte durée (décharge Vercel active).',
    directSseActive: 'Jeton SSE direct HK actif',
    fallbackSseNote: 'Relais SSE même origine actif',
    placeholder: 'Demandez à Lio un itinéraire Pékin, Shanghai, Xi’an ou Chengdu…',
    send: 'Envoyer à Lio',
    signIn: 'Connexion',
    shareBtn: 'Publier un lien sans PII (/t/)',
    exportIcs: 'Exporter .ics',
    starterCta: 'Pack China Ready (34,99 $)',
    shareHint: 'Les liens /t/ excluent strictement numéros de chambre, PNR, passeports, téléphones, e-mails et allergies.',
    shareSignInRequired: 'Connectez-vous pour créer un lien de partage /t/ révocable.',
    shareCreated: 'Lien de partage prêt (zéro PII) :',
    sampleSummary: 'Exemple de carte AnswerBlock v2 — les 10 sites officiels renvoient exclusivement aux portails officiels sans commission.',
  },
  es: {
    title: 'Mesa de trabajo de viajes a China',
    badge: '8 idiomas · AnswerBlock v2 · SSE directo',
    leftTitle: 'Asesor Lio',
    rightTitle: 'Itinerario en vivo y preparación',
    signedOutNote: 'Modo vista previa — inicia sesión para guardar tu viaje, usar tokens SSE directos a HK (60 s) y publicar enlaces /t/.',
    signedInNote: 'Conectado — streaming directo a HK con tokens SSE de 60 s (descarga de Vercel activa).',
    directSseActive: 'Token SSE directo HK activo',
    fallbackSseNote: 'Usando relevo SSE del mismo origen',
    placeholder: 'Pide a Lio una ruta por Pekín, Shanghái, Xi’an o Chengdu…',
    send: 'Enviar a Lio',
    signIn: 'Iniciar sesión',
    shareBtn: 'Publicar enlace sin PII (/t/)',
    exportIcs: 'Exportar .ics',
    starterCta: 'Pack China Ready ($34.99)',
    shareHint: 'Los enlaces /t/ eliminan estrictamente habitaciones, PNR, pasaportes, teléfonos, correos y alergias.',
    shareSignInRequired: 'Inicia sesión para crear un enlace /t/ revocable.',
    shareCreated: 'Enlace compartido listo (cero PII):',
    sampleSummary: 'Ejemplo de tarjeta AnswerBlock v2 — las 10 atracciones oficiales enlazan solo a portales oficiales sin comisión.',
  },
  ru: {
    title: 'Рабочий стол маршрута по Китаю',
    badge: '8 языков · AnswerBlock v2 · Прямой SSE',
    leftTitle: 'Советник Lio',
    rightTitle: 'Маршрут и подготовка к поездке',
    signedOutNote: 'Режим предпросмотра — войдите, чтобы сохранять маршрут, подключаться по 60-сек. SSE-токену напрямую к HK и публиковать ссылки /t/.',
    signedInNote: 'Подключено — потоковые ответы идут напрямую с HK по краткосрочному SSE-токену.',
    directSseActive: 'Прямой HK SSE-токен активен',
    fallbackSseNote: 'Используется резервный SSE-прокси',
    placeholder: 'Попросите Lio составить маршрут по Пекину, Шанхаю, Сианю или Чэнду…',
    send: 'Отправить Lio',
    signIn: 'Войти',
    shareBtn: 'Опубликовать ссылку без PII (/t/)',
    exportIcs: 'Экспорт .ics',
    starterCta: 'Набор China Ready ($34.99)',
    shareHint: 'Публичные ссылки /t/ строго исключают номера комнат, PNR, паспорта, телефоны, e-mail и данные об аллергиях.',
    shareSignInRequired: 'Войдите, чтобы создать отзываемую ссылку /t/.',
    shareCreated: 'Ссылка готова (ноль PII):',
    sampleSummary: 'Пример карточки AnswerBlock v2 — 10 официальных объектов ведут только на официальные сайты без комиссии.',
  },
  de: {
    title: 'China-Reise-Workbench',
    badge: '8 Sprachen · AnswerBlock v2 · Direktes SSE',
    leftTitle: 'Lio Reiseberater',
    rightTitle: 'Live-Reiseplan & Vorbereitung',
    signedOutNote: 'Vorschaumodus — melde dich an, um deine Reise zu synchronisieren, per 60-Sek.-Token direkt über HK zu streamen und /t/-Links zu teilen.',
    signedInNote: 'Verbunden — Live-Streams laufen über kurzlebige 60-Sek.-SSE-Tokens direkt über HK (Vercel-Offload aktiv).',
    directSseActive: 'Direktes HK-SSE-Token aktiv',
    fallbackSseNote: 'Same-Origin-SSE-Fallback aktiv',
    placeholder: 'Frag Lio nach einer Route durch Peking, Shanghai, Xi’an oder Chengdu…',
    send: 'An Lio senden',
    signIn: 'Anmelden',
    shareBtn: 'Zero-PII-Freigabelink (/t/)',
    exportIcs: '.ics Kalender exportieren',
    starterCta: 'China Ready Starter-Paket ($34.99)',
    shareHint: 'Geteilte /t/-Links entfernen strikt Zimmernummern, PNRs, Reisepässe, Telefonnummern, E-Mails und Allergien.',
    shareSignInRequired: 'Bitte zuerst anmelden, um einen widerrufbaren /t/-Link zu erstellen.',
    shareCreated: 'Freigabelink bereit (Zero-PII):',
    sampleSummary: 'Beispiel einer AnswerBlock-v2-Karte — die 10 offiziellen Sehenswürdigkeiten verlinken provisionsfrei auf offizielle Portale.',
  },
});

const DEFAULT_CITY_SAMPLES = Object.freeze({
  beijing: {
    cityKey: 'CN_110000',
    stops: [
      {
        name_en: 'The Palace Museum (Forbidden City)',
        name_zh: '故宫博物院',
        area_label: 'Dongcheng District',
        time_slot: '08:30–12:00',
        public_address_zh: '北京市东城区景山前街4号',
        official_only: true,
        official_booking_rule: 'Official portal only (7 days prior at 20:00 Beijing time; closed Mondays). Zero commissions.',
      },
      {
        name_en: 'Temple of Heaven Park',
        name_zh: '天坛公园',
        area_label: 'Dongcheng District',
        time_slot: '14:30–17:00',
        public_address_zh: '北京市东城区天坛东里甲1号',
        official_only: false,
        official_booking_rule: 'Passport entry at East Gate (Metro Line 5 Tiantan Dongmen).',
      },
    ],
  },
  shanghai: {
    cityKey: 'CN_310000',
    stops: [
      {
        name_en: 'The Bund & Waitanyuan Walk',
        name_zh: '外滩与外滩源',
        area_label: 'Huangpu District',
        time_slot: '17:00–20:00',
        public_address_zh: '上海市黄浦区中山东一路',
        official_only: false,
        official_booking_rule: 'Open waterfront promenade; evening skyline lights usually on 18:00–22:00.',
      },
      {
        name_en: 'Shanghai Museum East',
        name_zh: '上海博物馆东馆',
        area_label: 'Pudong New Area',
        time_slot: '10:00–13:00',
        public_address_zh: '上海市浦东新区世纪大道1952号',
        official_only: true,
        official_booking_rule: 'Official reservation channel only; closed Tuesdays. Zero commissions.',
      },
    ],
  },
});

export function buildSampleAnswerBlockBatch(citySlug, locale) {
  const isShanghai = citySlug === 'shanghai';
  const cityKey = isShanghai ? 'CN_310000' : 'CN_110000';
  const cityLabel = CITY_NAMES[cityKey]?.[locale] || CITY_NAMES[cityKey]?.en || 'Beijing';
  const summary = (PLAN_COPY[locale] || PLAN_COPY.en).sampleSummary;
  const futureExpiry = new Date(Date.now() + 24 * 3600 * 1000).toISOString();
  return {
    schema: 'AnswerBlock.v2',
    batch_id: '11111111-1111-4111-8111-111111111111',
    view_ref: '22222222-2222-4222-8222-222222222222',
    revision: 1,
    risk: 'R1',
    release: 'progressive',
    projection_id: '33333333-3333-4333-8333-333333333333',
    authority_ref: '44444444-4444-4444-8444-444444444444',
    blocks: [
      {
        kind: 'prose',
        block_id: '55555555-5555-4555-8555-555555555551',
        runs: [{ type: 'text', text: summary }],
      },
      {
        kind: 'place_card',
        block_id: '55555555-5555-4555-8555-555555555552',
        place: {
          slot: {
            list_id: '66666666-6666-4666-8666-666666666661',
            ordinal: 1,
            item_ref: '77777777-7777-4777-8777-777777777771',
          },
          place_ref: '88888888-8888-4888-8888-888888888881',
          name: isShanghai ? 'Shanghai Museum East' : 'The Palace Museum (Forbidden City)',
          area_label: cityLabel,
          media: [],
          actions: ['focus', 'navigate'],
        },
      },
      {
        kind: 'verified_link_card',
        block_id: '55555555-5555-4555-8555-555555555553',
        evidence_ref: '99999999-9999-4999-8999-999999999991',
        target_ref: '99999999-9999-4999-8999-999999999992',
        scope: 'official_only',
        label: isShanghai ? 'Shanghai Museum Official Reservation' : 'Palace Museum Official Ticket Portal',
        expires_at: futureExpiry,
        action: 'review_source',
        policy_ref: '99999999-9999-4999-8999-999999999993',
      },
    ],
  };
}

/**
 * Strictly validate a direct HK SSE URL returned by `/api/chat?op=stream-token`.
 */
export function validateDirectSseUrl(rawUrl, turnId) {
  if (typeof rawUrl !== 'string' || !rawUrl || !turnId) return null;
  try {
    const parsed = new URL(rawUrl);
    if (parsed.origin !== 'https://api.go2china.space' && parsed.origin !== 'https://api-beta.go2china.space') {
      return null;
    }
    const expectedPath = `/v2/turns/${encodeURIComponent(turnId)}/events`;
    if (parsed.pathname !== expectedPath || parsed.search || parsed.hash || parsed.username || parsed.password) {
      return null;
    }
    return `${parsed.origin}${parsed.pathname}`;
  } catch {
    return null;
  }
}

/**
 * Strictly validate a public `/t/{short_id}` share link before setting `link.href`.
 */
export function validateShareUrl(rawUrl, shortId = '') {
  const candidate =
    typeof rawUrl === 'string' && rawUrl.trim()
      ? rawUrl.trim()
      : shortId
        ? `https://go2china.space/t/${String(shortId).trim().toLowerCase()}`
        : '';
  if (!candidate) return null;
  try {
    const parsed = new URL(candidate, 'https://go2china.space');
    if (parsed.origin !== 'https://go2china.space') return null;
    if (!/^\/t\/[a-z0-9]{10,16}$/.test(parsed.pathname)) return null;
    if (parsed.search || parsed.hash || parsed.username || parsed.password) return null;
    return `${parsed.origin}${parsed.pathname}`;
  } catch {
    return null;
  }
}

/**
 * Request a short-lived turn-scoped SSE direct-connect token from `/api/chat?op=stream-token`.
 * Returns `{ directUrl, streamToken, expiresAt }` or `null` when unavailable so callers can
 * seamlessly fall back to `/api/chat?op=v2-events`.
 */
export async function requestDirectSseToken({ turnId, sessionId, fetchImpl = globalThis.fetch }) {
  if (!turnId || !sessionId || typeof fetchImpl !== 'function') return null;
  const resp = await fetchImpl('/api/chat?op=stream-token', {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      Accept: 'application/json',
      'X-Chat-Session': sessionId,
    },
    body: JSON.stringify({ turn_id: turnId, ttl_seconds: 60 }),
  });
  if (!resp.ok) return null;
  const data = await resp.json();
  if (typeof data?.stream_token !== 'string' || typeof data?.direct_url !== 'string') return null;
  const safeDirectUrl = validateDirectSseUrl(data.direct_url, turnId);
  if (!safeDirectUrl) return null;
  return {
    directUrl: safeDirectUrl,
    streamToken: data.stream_token,
    expiresAt: data.expires_at,
  };
}

/**
 * Open a v2 turn SSE stream directly against HK using the short-lived Bearer token (offloading Vercel).
 * If token issuance fails OR direct HK SSE throws / returns non-2xx / lacks a stream body,
 * cleanly falls back to same-origin `/api/chat?op=v2-events` with `X-Chat-Session`.
 */
export async function openOffloadedTurnStream({
  turnId,
  sessionId,
  afterSeq = 0,
  onEvent,
  onTransport,
  fetchImpl = globalThis.fetch,
}) {
  const relayUrl = `/api/chat?op=v2-events&turn_id=${encodeURIComponent(turnId)}&after_seq=${afterSeq}`;
  const relayHeaders = { Accept: 'text/event-stream, application/json' };
  if (sessionId) relayHeaders['X-Chat-Session'] = sessionId;

  let transport = 'vercel_relay';
  let resp = null;

  const tokenInfo = await requestDirectSseToken({ turnId, sessionId, fetchImpl }).catch(() => null);
  if (tokenInfo) {
    const directUrl = `${tokenInfo.directUrl}?after_seq=${afterSeq}`;
    try {
      const directResp = await fetchImpl(directUrl, {
        method: 'GET',
        headers: {
          Accept: 'text/event-stream, application/json',
          Authorization: `Bearer ${tokenInfo.streamToken}`,
        },
        cache: 'no-store',
      });
      if (directResp && directResp.ok && directResp.body) {
        resp = directResp;
        transport = 'hk_direct_sse';
      } else {
        await directResp?.body?.cancel?.().catch(() => {});
      }
    } catch {
      // Network / CORS / preflight error on direct HK SSE -> fall through to same-origin relay.
      resp = null;
    }
  }

  if (!resp) {
    transport = 'vercel_relay';
    onTransport?.(transport);
    try {
      resp = await fetchImpl(relayUrl, { method: 'GET', headers: relayHeaders, cache: 'no-store' });
    } catch {
      return { transport, ok: false, status: 0 };
    }
    if (!resp || !resp.ok || !resp.body) {
      return { transport, ok: false, status: resp?.status ?? 0 };
    }
  } else {
    onTransport?.(transport);
  }

  const parser = new SseFrameParser();
  const decoder = new TextDecoder();
  const reader = resp.body.getReader();
  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    const frames = parser.feed(decoder.decode(value, { stream: true }));
    for (const frame of frames) {
      if (!frame.data) continue;
      try {
        onEvent?.(JSON.parse(frame.data));
      } catch {
        /* ignore non-JSON keepalive frames */
      }
    }
  }
  for (const frame of parser.finish()) {
    if (!frame.data) continue;
    try {
      onEvent?.(JSON.parse(frame.data));
    } catch {
      /* ignore */
    }
  }
  return { transport, ok: true, status: 200 };
}

function buildIcsDownload(draft) {
  const lines = [
    'BEGIN:VCALENDAR',
    'VERSION:2.0',
    'PRODID:-//Go2China//Plan Workbench//EN',
  ];
  const base = new Date();
  base.setUTCDate(base.getUTCDate() + 14);
  for (const day of draft.days) {
    const d = new Date(base.getTime() + (day.day_index - 1) * 86400000);
    const ymd = d.toISOString().slice(0, 10).replace(/-/g, '');
    for (const stop of day.stops) {
      lines.push(
        'BEGIN:VEVENT',
        `UID:g2c-plan-d${day.day_index}-s${stop.stop_index}@go2china.space`,
        `DTSTART;VALUE=DATE:${ymd}`,
        `SUMMARY:${String(stop.name_en || '').replace(/[\r\n,;]/g, ' ')}`,
        `DESCRIPTION:${String(stop.official_booking_rule || stop.area_label || 'Go2China itinerary stop').replace(/[\r\n,;]/g, ' ')}`,
        'END:VEVENT',
      );
    }
  }
  lines.push('END:VCALENDAR', '');
  return lines.join('\r\n');
}

export function initPlanWorkbench() {
  if (typeof document === 'undefined') return;
  const root = document.getElementById('plan-workbench');
  if (!root) return;

  const params = new URLSearchParams(window.location.search);
  let locale = normalizeV4Locale(params.get('lang') || document.documentElement.lang || 'en');
  const citySlug = (params.get('city') || 'beijing').toLowerCase() === 'shanghai' ? 'shanghai' : 'beijing';
  const daysParam = Math.min(14, Math.max(1, Number(params.get('days')) || 3));
  let sessionId = null;

  const langSelect = document.getElementById('plan-lang');
  const titleEl = document.getElementById('plan-title');
  const badgeEl = document.getElementById('plan-badge');
  const leftHead = document.getElementById('plan-left-title');
  const rightHead = document.getElementById('plan-right-title');
  const statusEl = document.getElementById('plan-status');
  const streamEl = document.getElementById('plan-stream');
  const promptInput = document.getElementById('plan-prompt');
  const sendBtn = document.getElementById('plan-send-btn');
  const signInLink = document.getElementById('plan-signin-link');
  const itineraryEl = document.getElementById('plan-itinerary');
  const shareBtn = document.getElementById('plan-share-btn');
  const icsBtn = document.getElementById('plan-ics-btn');
  const starterCta = document.getElementById('plan-starter-cta');
  const shareHintEl = document.getElementById('plan-share-hint');
  const shareOutEl = document.getElementById('plan-share-output');

  const sampleCity = DEFAULT_CITY_SAMPLES[citySlug];
  const currentDraft = {
    title: `${CITY_NAMES[sampleCity.cityKey]?.[locale] || 'Beijing'} ${daysParam}D Plan`,
    locale,
    city_keys: [sampleCity.cityKey],
    days: Array.from({ length: daysParam }, (_, i) => ({
      day_index: i + 1,
      city_label: CITY_NAMES[sampleCity.cityKey]?.[locale] || 'Beijing',
      theme: i === 0 ? 'Landmarks & Official Tickets' : 'Neighborhoods & Dining',
      stops: sampleCity.stops.map((s, idx) => ({ ...s, stop_index: idx + 1 })),
    })),
  };

  function renderItinerary() {
    if (!itineraryEl) return;
    itineraryEl.replaceChildren();
    for (const day of currentDraft.days) {
      const card = document.createElement('section');
      card.className = 'plan-day-card';
      const h3 = document.createElement('h3');
      h3.textContent = `${formatDayLabel(day.day_index, locale)} · ${CITY_NAMES[sampleCity.cityKey]?.[locale] || day.city_label}`;
      card.append(h3);
      const list = document.createElement('ol');
      for (const stop of day.stops) {
        const li = document.createElement('li');
        li.textContent = `${stop.time_slot ? stop.time_slot + ' · ' : ''}${stop.name_en}${stop.name_zh ? ' (' + stop.name_zh + ')' : ''}`;
        list.append(li);
      }
      card.append(list);
      itineraryEl.append(card);
    }
  }

  function renderSampleStream() {
    if (!streamEl) return;
    streamEl.replaceChildren();
    const batchNode = renderAnswerBlockBatch(buildSampleAnswerBlockBatch(citySlug, locale), {
      doc: document,
      locale,
    });
    const wrap = document.createElement('div');
    wrap.className = 'plan-msg';
    wrap.append(batchNode);
    streamEl.append(wrap);
  }

  function applyLocale(nextLocale) {
    locale = normalizeV4Locale(nextLocale);
    document.documentElement.lang = HTML_LANG_MAP[locale] || 'en';
    const c = PLAN_COPY[locale] || PLAN_COPY.en;
    if (langSelect) langSelect.value = locale;
    if (titleEl) titleEl.textContent = c.title;
    if (badgeEl) badgeEl.textContent = c.badge;
    if (leftHead) leftHead.textContent = c.leftTitle;
    if (rightHead) rightHead.textContent = c.rightTitle;
    if (statusEl) statusEl.textContent = sessionId ? c.signedInNote : c.signedOutNote;
    if (promptInput) promptInput.placeholder = c.placeholder;
    if (sendBtn) sendBtn.textContent = c.send;
    if (signInLink) signInLink.textContent = c.signIn;
    if (shareBtn) shareBtn.textContent = c.shareBtn;
    if (icsBtn) icsBtn.textContent = c.exportIcs;
    if (starterCta) starterCta.textContent = c.starterCta;
    if (shareHintEl) shareHintEl.textContent = c.shareHint;
    currentDraft.locale = locale;
    currentDraft.title = `${CITY_NAMES[sampleCity.cityKey]?.[locale] || 'Beijing'} ${daysParam}D Plan`;
    renderSampleStream();
    renderItinerary();
  }

  langSelect?.addEventListener('change', () => applyLocale(langSelect.value));

  icsBtn?.addEventListener('click', () => {
    const ics = buildIcsDownload(currentDraft);
    const blob = new Blob([ics], { type: 'text/calendar;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `go2china-${citySlug}-${daysParam}d.ics`;
    document.body.append(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  });

  shareBtn?.addEventListener('click', async () => {
    const c = PLAN_COPY[locale] || PLAN_COPY.en;
    if (!shareOutEl) return;
    shareOutEl.hidden = false;
    shareOutEl.replaceChildren();
    if (!sessionId) {
      shareOutEl.textContent = c.shareSignInRequired;
      return;
    }
    shareBtn.disabled = true;
    try {
      const resp = await fetch('/api/trip-share?op=create', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          Accept: 'application/json',
          'X-Chat-Session': sessionId,
        },
        body: JSON.stringify({ trip: currentDraft, noindex: true }),
      });
      if (!resp.ok) {
        shareOutEl.textContent = c.shareSignInRequired;
        return;
      }
      const data = await resp.json();
      const safeShareUrl = validateShareUrl(data.share_url, data.short_id);
      if (!safeShareUrl) {
        shareOutEl.textContent = c.shareSignInRequired;
        return;
      }
      const label = document.createElement('span');
      label.textContent = `${c.shareCreated} `;
      const link = document.createElement('a');
      link.href = safeShareUrl;
      link.textContent = safeShareUrl;
      link.rel = 'noopener';
      shareOutEl.append(label, link);
    } finally {
      shareBtn.disabled = false;
    }
  });

  const form = document.getElementById('plan-form');
  form?.addEventListener('submit', async (event) => {
    event.preventDefault();
    const text = (promptInput?.value || '').trim();
    if (!text || !streamEl) return;
    const userBubble = document.createElement('div');
    userBubble.className = 'plan-msg plan-msg--user';
    userBubble.textContent = text;
    streamEl.append(userBubble);
    if (promptInput) promptInput.value = '';

    if (!sessionId) {
      const reply = document.createElement('div');
      reply.className = 'plan-msg';
      reply.textContent = (PLAN_COPY[locale] || PLAN_COPY.en).signedOutNote;
      streamEl.append(reply);
      return;
    }

    const reqId = `plan-${Date.now()}-${Math.random().toString(16).slice(2, 8)}`;
    // Step 1: Send the actual traveler prompt text via canonical `/api/chat?op=send` (`LIO-message.4`)
    // so `input_ref` binds to the persisted message rather than discarding user text.
    const sendLocale = locale === 'de' ? 'en' : locale;
    const msgPayload = JSON.stringify({
      version: 'LIO-message.4',
      message_id: reqId,
      text,
      locale: sendLocale,
    });
    const sendResp = await fetch('/api/chat?op=send', {
      method: 'POST',
      headers: {
        'Content-Type': 'application/octet-stream',
        Accept: 'application/json',
        'X-Chat-Session': sessionId,
      },
      body: msgPayload,
    }).catch(() => null);
    if (!sendResp || !sendResp.ok) {
      const errNode = document.createElement('div');
      errNode.className = 'plan-msg';
      errNode.textContent = (PLAN_COPY[locale] || PLAN_COPY.en).signedOutNote;
      streamEl.append(errNode);
      return;
    }
    const sendData = await sendResp.json().catch(() => ({}));
    const inputRef = typeof sendData?.message_id === 'string' && sendData.message_id ? sendData.message_id : reqId;

    // Step 2: Create v2 turn bound to `inputRef` and stream via direct HK SSE (with same-origin fallback).
    const turnResp = await fetch('/api/chat?op=v2-turns', {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        Accept: 'application/json',
        'X-Chat-Session': sessionId,
      },
      body: JSON.stringify({
        request_id: reqId,
        episode_id: reqId,
        input_ref: inputRef,
        mode: 'preview',
        locale,
        view: { device_alias: 'web-plan', view_id: 'plan-desktop', revision: 1 },
      }),
    }).catch(() => null);
    if (!turnResp || !turnResp.ok) return;
    const turnData = await turnResp.json();
    const turnId = turnData?.turn_id;
    if (!turnId) return;
    await openOffloadedTurnStream({
      turnId,
      sessionId,
      onTransport: (mode) => {
        if (statusEl) {
          const c = PLAN_COPY[locale] || PLAN_COPY.en;
          statusEl.textContent = mode === 'hk_direct_sse' ? c.directSseActive : c.fallbackSseNote;
        }
      },
      onEvent: (ev) => {
        if (ev?.event_type === 'verified_block' && ev.payload) {
          const box = document.createElement('div');
          box.className = 'plan-msg';
          box.append(renderAnswerBlockBatch(ev.payload, { doc: document, locale }));
          streamEl.append(box);
        }
      },
    });
  });

  // Check existing same-origin chat session cleanly (never exposes bearer token to JS).
  fetch('/api/chat?op=status', { headers: { Accept: 'application/json' }, cache: 'no-store' })
    .then((r) => (r.ok ? r.json() : null))
    .then((data) => {
      if (data?.authenticated && data?.session_id) {
        sessionId = data.session_id;
        if (signInLink) signInLink.hidden = true;
      }
      applyLocale(locale);
    })
    .catch(() => applyLocale(locale));
}

if (typeof document !== 'undefined') {
  initPlanWorkbench();
}
