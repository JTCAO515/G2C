// Pure client-side DOM controller for Go2China #B05 China Sim (5-Minute China Survival Sandbox).
// Security invariant: uses ONLY createElement / createElementNS / textContent — zero HTML string sinks.
import {
  BRIGHT_FACE_ALLERGY_ZH,
  LEVEL2_PLATFORM_COLORS,
  LEVEL4_VIRTUAL_PLATE,
  LEVEL4_VOICE_PROMPT_ZH,
  LEVEL_TIME_LIMIT_SEC,
  advanceSimClock,
  applySimAction,
  buildPassportStampSvgString,
  createSimSession,
  currentLevelId,
  encodeSimStampQr,
  evaluateSimStamp,
  sanitizeStampInput,
  type PlatformColorId,
  type SimAction,
  type SimMode,
  type SimSessionState,
  type SimStampSummary,
} from '../lib/china-sim';
import { renderQrCodeSvg } from '../../chat/qr-iso18004.js';
import type { ChinaSimLocaleCopy } from '../data/china-sim-i18n';
import type { ToolLocale } from '../data/guides-types';

const SVG_NS = 'http://www.w3.org/2000/svg';

function clearNode(el: Element) {
  while (el.firstChild) {
    el.removeChild(el.firstChild);
  }
}

function el<K extends keyof HTMLElementTagNameMap>(
  tag: K,
  className?: string,
  text?: string,
): HTMLElementTagNameMap[K] {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function playFeedbackChime(kind: 'success' | 'easter_egg' | 'mistake', enabled: boolean) {
  if (!enabled || typeof window === 'undefined') return;
  try {
    const AudioCtx =
      window.AudioContext || (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
    if (!AudioCtx) return;
    const ctx = new AudioCtx();
    const osc = ctx.createOscillator();
    const gain = ctx.createGain();
    osc.connect(gain);
    gain.connect(ctx.destination);
    const now = ctx.currentTime;
    if (kind === 'mistake') {
      osc.type = 'triangle';
      osc.frequency.setValueAtTime(260, now);
      osc.frequency.exponentialRampToValueAtTime(175, now + 0.16);
      gain.gain.setValueAtTime(0.08, now);
      gain.gain.exponentialRampToValueAtTime(0.001, now + 0.18);
      osc.start(now);
      osc.stop(now + 0.19);
    } else if (kind === 'easter_egg') {
      osc.type = 'sine';
      osc.frequency.setValueAtTime(587.33, now);
      osc.frequency.setValueAtTime(880, now + 0.08);
      gain.gain.setValueAtTime(0.08, now);
      gain.gain.exponentialRampToValueAtTime(0.001, now + 0.24);
      osc.start(now);
      osc.stop(now + 0.25);
    } else {
      osc.type = 'sine';
      osc.frequency.setValueAtTime(523.25, now);
      osc.frequency.setValueAtTime(659.25, now + 0.07);
      gain.gain.setValueAtTime(0.07, now);
      gain.gain.exponentialRampToValueAtTime(0.001, now + 0.2);
      osc.start(now);
      osc.stop(now + 0.21);
    }
    window.setTimeout(() => {
      ctx.close().catch(() => {});
    }, 350);
  } catch {
    // Audio playback is strictly optional
  }
}

function speakMandarin(textZh: string, enabled: boolean) {
  if (!enabled || typeof window === 'undefined' || !('speechSynthesis' in window)) return;
  try {
    window.speechSynthesis.cancel();
    const utter = new SpeechSynthesisUtterance(textZh);
    utter.lang = 'zh-CN';
    utter.rate = 0.94;
    window.speechSynthesis.speak(utter);
  } catch {
    // Graceful silent fallback when SpeechSynthesis is unavailable
  }
}

function formatClock(sec: number): string {
  const safe = Math.max(0, Math.floor(sec));
  const mm = Math.floor(safe / 60);
  const ss = String(safe % 60).padStart(2, '0');
  return `${mm}:${ss}`;
}

function makeAbstractSceneSvg(scene: 'qr_stall' | 'hsr_gate' | 'menu_table' | 'ride_car' | 'airport'): SVGSVGElement {
  const svg = document.createElementNS(SVG_NS, 'svg');
  svg.setAttribute('viewBox', '0 0 120 72');
  svg.setAttribute('class', 'sim-scene-art');
  svg.setAttribute('aria-hidden', 'true');

  const bg = document.createElementNS(SVG_NS, 'rect');
  bg.setAttribute('width', '120');
  bg.setAttribute('height', '72');
  bg.setAttribute('rx', '14');
  bg.setAttribute('fill', '#FAF6EF');
  bg.setAttribute('stroke', '#E4DACB');
  svg.append(bg);

  const addRect = (x: number, y: number, w: number, h: number, fill: string, rx = 4) => {
    const r = document.createElementNS(SVG_NS, 'rect');
    r.setAttribute('x', String(x));
    r.setAttribute('y', String(y));
    r.setAttribute('width', String(w));
    r.setAttribute('height', String(h));
    r.setAttribute('rx', String(rx));
    r.setAttribute('fill', fill);
    svg.append(r);
  };

  const addCircle = (cx: number, cy: number, r: number, fill: string) => {
    const c = document.createElementNS(SVG_NS, 'circle');
    c.setAttribute('cx', String(cx));
    c.setAttribute('cy', String(cy));
    c.setAttribute('r', String(r));
    c.setAttribute('fill', fill);
    svg.append(c);
  };

  if (scene === 'qr_stall') {
    addRect(16, 12, 42, 48, '#FFFFFF', 8);
    addRect(22, 18, 12, 12, '#1F1A15', 2);
    addRect(40, 18, 12, 12, '#1F1A15', 2);
    addRect(22, 36, 12, 12, '#1F1A15', 2);
    addRect(40, 36, 12, 12, '#C0352B', 2);
    addCircle(86, 40, 18, '#F1EADF');
    addCircle(86, 36, 10, '#FFFFFF');
    addCircle(82, 34, 2.5, '#D4AE5C');
    addCircle(90, 34, 2.5, '#D4AE5C');
  } else if (scene === 'hsr_gate') {
    addRect(12, 14, 96, 16, '#1F3A68', 6);
    addRect(16, 36, 38, 24, '#FBE9E7', 6);
    addRect(66, 36, 38, 24, '#E8F5EE', 6);
    addCircle(35, 48, 7, '#C0352B');
    addCircle(85, 48, 7, '#145C42');
  } else if (scene === 'menu_table') {
    addRect(16, 10, 54, 52, '#FFFFFF', 8);
    addRect(24, 18, 38, 6, '#C0352B', 3);
    addRect(24, 30, 30, 5, '#564E47', 2);
    addRect(24, 40, 34, 5, '#145C42', 2);
    addRect(24, 50, 26, 5, '#866116', 2);
    addCircle(92, 36, 16, '#145C42');
    addCircle(92, 36, 9, '#FAF6EF');
  } else if (scene === 'ride_car') {
    addRect(20, 28, 80, 22, '#1F3A68', 8);
    addRect(32, 16, 54, 16, '#8FB0E8', 6);
    addCircle(36, 52, 8, '#1F1A15');
    addCircle(84, 52, 8, '#1F1A15');
  } else {
    addRect(16, 14, 44, 44, '#FFFFFF', 8);
    addRect(24, 22, 28, 6, '#145C42', 3);
    addRect(24, 34, 20, 4, '#564E47', 2);
    addRect(24, 42, 24, 4, '#564E47', 2);
    addCircle(88, 36, 18, '#C0352B');
    addCircle(88, 36, 11, '#FAF6EF');
  }

  return svg;
}

function drawCanvasStampPng(
  stamp: SimStampSummary,
  copy: ChinaSimLocaleCopy,
): string | null {
  const canvas = document.createElement('canvas');
  canvas.width = 1080;
  canvas.height = 1920;
  const ctx = canvas.getContext('2d');
  if (!ctx) return null;

  // Lock LTR direction so Arabic RTL pages export readable Passport Stamp cards.
  ctx.direction = 'ltr';
  ctx.textAlign = 'left';

  const grad = ctx.createLinearGradient(0, 0, 1080, 1920);
  grad.addColorStop(0, '#FAF6EF');
  grad.addColorStop(1, '#F2E7DC');
  ctx.fillStyle = grad;
  ctx.fillRect(0, 0, 1080, 1920);

  // Outer card frame
  ctx.fillStyle = '#FFFFFF';
  ctx.strokeStyle = '#E4DACB';
  ctx.lineWidth = 4;
  ctx.beginPath();
  ctx.roundRect(48, 48, 984, 1824, 44);
  ctx.fill();
  ctx.stroke();

  // Inner passport dashed border
  ctx.save();
  ctx.strokeStyle = 'rgba(192, 53, 43, 0.35)';
  ctx.lineWidth = 2;
  ctx.setLineDash([12, 10]);
  ctx.beginPath();
  ctx.roundRect(84, 84, 912, 1752, 28);
  ctx.stroke();
  ctx.restore();

  ctx.fillStyle = '#C0352B';
  ctx.font = '700 34px "Onest", system-ui, sans-serif';
  ctx.fillText(copy.stampCard.brandTitle, 120, 176);

  ctx.fillStyle = '#1F1A15';
  ctx.font = '700 68px Georgia, serif';
  ctx.fillText(copy.stampCard.stampBadge, 120, 266);

  ctx.fillStyle = '#564E47';
  ctx.font = '600 36px "Onest", system-ui, sans-serif';
  ctx.fillText(`${stamp.nickname} · ${stamp.departureCity}`, 120, 336);

  // Tilted passport seal
  ctx.save();
  ctx.translate(540, 700);
  ctx.rotate((-8 * Math.PI) / 180);
  ctx.fillStyle = 'rgba(192, 53, 43, 0.06)';
  ctx.strokeStyle = '#C0352B';
  ctx.lineWidth = 10;
  ctx.beginPath();
  ctx.arc(0, 0, 245, 0, Math.PI * 2);
  ctx.fill();
  ctx.stroke();

  ctx.strokeStyle = '#C0352B';
  ctx.lineWidth = 3;
  ctx.setLineDash([12, 8]);
  ctx.beginPath();
  ctx.arc(0, 0, 218, 0, Math.PI * 2);
  ctx.stroke();
  ctx.setLineDash([]);

  ctx.textAlign = 'center';
  ctx.fillStyle = '#C0352B';
  ctx.font = '700 34px "Onest", system-ui, sans-serif';
  ctx.fillText('CHINA READY', 0, -68);

  ctx.font = '700 148px Georgia, serif';
  ctx.fillText(stamp.rank, 0, 48);

  ctx.fillStyle = '#145C42';
  ctx.font = '700 34px "Onest", system-ui, sans-serif';
  ctx.fillText(`TOP ${stamp.percentileTopPct}%`, 0, 122);

  ctx.fillStyle = '#564E47';
  ctx.font = '600 24px "Onest", system-ui, sans-serif';
  ctx.fillText('GO2CHINA.SPACE/SIM', 0, 170);
  ctx.restore();

  ctx.textAlign = 'center';
  ctx.fillStyle = '#1F1A15';
  ctx.font = '700 38px "Onest", system-ui, sans-serif';
  ctx.fillText(copy.stampCard.rankHeadlines[stamp.rank], 540, 1038);

  const metrics: Array<{ x: number; label: string; value: string; color: string }> = [
    {
      x: 120,
      label: copy.stampCard.clearedLabel,
      value: `${stamp.clearedLevels}/${stamp.totalLevels}`,
      color: '#145C42',
    },
    {
      x: 410,
      label: copy.stampCard.speedLabel,
      value: formatClock(stamp.totalElapsedSec),
      color: '#1F1A15',
    },
    {
      x: 700,
      label: copy.stampCard.feeSavedLabel,
      value: `¥${stamp.feeSavedRmb.toFixed(2)}`,
      color: '#C0352B',
    },
  ];
  for (const m of metrics) {
    ctx.fillStyle = '#FAF6EF';
    ctx.strokeStyle = '#E4DACB';
    ctx.lineWidth = 2;
    ctx.beginPath();
    ctx.roundRect(m.x, 1110, 260, 170, 24);
    ctx.fill();
    ctx.stroke();

    ctx.fillStyle = '#564E47';
    ctx.font = '600 24px "Onest", system-ui, sans-serif';
    ctx.fillText(m.label, m.x + 130, 1172);
    ctx.fillStyle = m.color;
    ctx.font = '700 48px "Onest", system-ui, sans-serif';
    ctx.fillText(m.value, m.x + 130, 1244);
  }

  // Divider
  ctx.strokeStyle = '#E4DACB';
  ctx.lineWidth = 2;
  ctx.beginPath();
  ctx.moveTo(120, 1425);
  ctx.lineTo(960, 1425);
  ctx.stroke();

  // Left attribution column strictly capped at maxWidth=560 so it never overlaps QR at x=710
  ctx.textAlign = 'left';
  ctx.fillStyle = '#1F1A15';
  ctx.font = '700 28px "Onest", system-ui, sans-serif';
  ctx.fillText(copy.stampCard.scanCta, 120, 1528, 560);

  ctx.fillStyle = '#564E47';
  ctx.font = '500 24px "Onest", system-ui, sans-serif';
  ctx.fillText('go2china.space/sim · go2china.space/start', 120, 1588, 560);

  ctx.fillStyle = '#866116';
  ctx.font = '600 22px "Onest", system-ui, sans-serif';
  ctx.fillText(`Ref: ${stamp.anonymousRef} · Zero PII`, 120, 1640, 560);

  // Genuine ISO/IEC 18004 QR code drawn directly on Canvas (x=710..970, y=1470..1730)
  const qr = encodeSimStampQr(stamp.universalLinkUrl);
  const quiet = 4;
  const total = qr.size + quiet * 2;
  const boxSize = 260;
  const cell = boxSize / total;
  const qrX = 710;
  const qrY = 1470;

  ctx.fillStyle = '#FFFFFF';
  ctx.strokeStyle = '#E4DACB';
  ctx.lineWidth = 2;
  ctx.beginPath();
  ctx.roundRect(qrX, qrY, boxSize, boxSize, 12);
  ctx.fill();
  ctx.stroke();

  ctx.fillStyle = '#111111';
  for (let r = 0; r < qr.size; r += 1) {
    for (let c = 0; c < qr.size; c += 1) {
      if (!qr.modules[r][c]) continue;
      ctx.fillRect(
        qrX + (c + quiet) * cell,
        qrY + (r + quiet) * cell,
        Math.ceil(cell),
        Math.ceil(cell),
      );
    }
  }

  // Centered disclaimer placed cleanly below QR box (y=1806, inside dashed border y=1836)
  ctx.textAlign = 'center';
  ctx.fillStyle = '#625565';
  ctx.font = '400 20px "Onest", system-ui, sans-serif';
  ctx.fillText(
    'Educational Simulation — Not affiliated with Alipay, WeChat, Amap, or 12306.',
    540,
    1806,
    840,
  );

  return canvas.toDataURL('image/png');
}

function triggerFileDownload(href: string, filename: string) {
  const link = document.createElement('a');
  link.href = href;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  document.body.removeChild(link);
}

function initChinaSim() {
  const root = document.querySelector<HTMLElement>('[data-china-sim-root]');
  const dataEl = document.querySelector<HTMLScriptElement>('#sim-i18n-data');
  if (!root || !dataEl?.textContent) return;

  const locale = (root.dataset.simLocale || 'en') as ToolLocale;
  const copy = JSON.parse(dataEl.textContent) as ChinaSimLocaleCopy;

  const hudProgress = root.querySelector<HTMLElement>('#sim-hud-progress');
  const hudTimer = root.querySelector<HTMLElement>('#sim-hud-timer');
  const hudScore = root.querySelector<HTMLElement>('#sim-hud-score');
  const hudMistakes = root.querySelector<HTMLElement>('#sim-hud-mistakes');
  const stageMount = root.querySelector<HTMLElement>('#sim-stage-mount');
  const feedbackBox = root.querySelector<HTMLElement>('#sim-feedback-box');
  const modeFullBtn = root.querySelector<HTMLButtonElement>('#sim-mode-full5');
  const modeQuickBtn = root.querySelector<HTMLButtonElement>('#sim-mode-quick4');
  const soundToggleBtn = root.querySelector<HTMLButtonElement>('#sim-sound-toggle');
  const restartBtn = root.querySelector<HTMLButtonElement>('#sim-restart-btn');
  const brightDialog = document.querySelector<HTMLDialogElement>('#sim-brightface-dialog');
  const brightText = document.querySelector<HTMLElement>('#sim-brightface-zh');
  const brightConfirmBtn = document.querySelector<HTMLButtonElement>('#sim-brightface-confirm');

  if (!stageMount || !feedbackBox) return;

  let mode: SimMode = 'full5';
  let state: SimSessionState = createSimSession(mode);
  let soundEnabled = true;
  let timerHandle: number | null = null;
  let started = false;
  let customNickname = '';
  let customCity = '';

  const stopTimer = () => {
    if (timerHandle !== null) {
      window.clearInterval(timerHandle);
      timerHandle = null;
    }
  };

  const ensureTimer = () => {
    if (started || state.completed) return;
    started = true;
    timerHandle = window.setInterval(() => {
      state = advanceSimClock(state, 1);
      updateHud();
    }, 1000);
  };

  const updateHud = () => {
    const active = currentLevelId(state);
    if (hudProgress) {
      const done = state.completed ? state.levels.length : state.currentIndex + 1;
      hudProgress.textContent = `${done}/${state.levels.length}`;
    }
    if (hudTimer) {
      const limit = active ? LEVEL_TIME_LIMIT_SEC[active] : 0;
      const remain = active ? Math.max(0, limit - state.levelElapsedSec) : state.totalElapsedSec;
      hudTimer.textContent = active ? `${formatClock(remain)} / ${formatClock(state.totalElapsedSec)}` : formatClock(state.totalElapsedSec);
    }
    if (hudScore) hudScore.textContent = String(state.score);
    if (hudMistakes) hudMistakes.textContent = String(state.mistakes);
  };

  const renderFeedback = () => {
    feedbackBox.className = `sim-feedback sim-feedback--${state.lastFeedbackKind}`;
    feedbackBox.textContent = copy.feedback[state.lastFeedbackCode] || copy.feedback.ready;
  };

  const dispatch = (action: SimAction) => {
    ensureTimer();
    const prevVoice = state.voiceBannerZh;
    state = applySimAction(state, action);
    if (state.lastFeedbackKind === 'success' || state.lastFeedbackKind === 'easter_egg' || state.lastFeedbackKind === 'mistake') {
      playFeedbackChime(state.lastFeedbackKind, soundEnabled);
    }
    if (state.voiceBannerZh && state.voiceBannerZh !== prevVoice) {
      speakMandarin(state.voiceBannerZh, soundEnabled);
    }
    if (state.completed) {
      stopTimer();
    }
    render();
  };

  const makeChoiceButton = (label: string, onClick: () => void, variant: 'primary' | 'glass' | 'danger' = 'glass') => {
    const btn = el('button', `btn ${variant === 'primary' ? 'btn-primary' : 'btn-glass'} sim-choice-btn`, label);
    btn.type = 'button';
    btn.addEventListener('click', onClick);
    return btn;
  };

  const renderLevelStage = () => {
    const active = currentLevelId(state);
    if (!active) return;
    const lv = copy.levels[active];

    const header = el('div', 'sim-stage-head');
    const metaCol = el('div', 'sim-stage-meta');
    metaCol.append(
      el('span', 'sim-stage-badge', lv.badge),
      el('h2', 'sim-stage-title', lv.title),
      el('p', 'sim-stage-caption', lv.sceneCaption),
    );
    const sceneArtKey =
      active === 'pay_scan'
        ? 'qr_stall'
        : active === 'hsr_gate'
          ? 'hsr_gate'
          : active === 'menu_decode'
            ? 'menu_table'
            : active === 'ride_code'
              ? 'ride_car'
              : 'airport';
    header.append(metaCol, makeAbstractSceneSvg(sceneArtKey));
    stageMount.append(header);

    // Progress stepper pills
    const pills = el('div', 'sim-stepper');
    state.levels.forEach((id, idx) => {
      const done = state.records[id]?.completed;
      const cls = done ? 'sim-step-pill is-done' : idx === state.currentIndex ? 'sim-step-pill is-active' : 'sim-step-pill';
      pills.append(el('span', cls, copy.levelShortNames[id]));
    });
    stageMount.append(pills);

    if (state.voiceBannerZh) {
      const voiceBox = el('div', 'sim-voice-bubble');
      const voiceZh = el('p', 'sim-voice-zh', state.voiceBannerZh);
      voiceZh.setAttribute('lang', 'zh-CN');
      voiceZh.setAttribute('dir', 'ltr');
      const replayBtn = el('button', 'btn btn-glass btn-sm', copy.playVoiceBtn);
      replayBtn.type = 'button';
      replayBtn.addEventListener('click', () => {
        if (state.voiceBannerZh) speakMandarin(state.voiceBannerZh, true);
      });
      voiceBox.append(voiceZh, replayBtn);
      stageMount.append(voiceBox);
    }

    const prompt = el('p', 'sim-step-prompt', state.subStep === 0 ? lv.step0Prompt : lv.step1Prompt);
    stageMount.append(prompt);

    const card = el('div', 'sim-card-panel');

    if (active === 'pay_scan') {
      if (state.subStep === 0) {
        card.append(
          el('p', 'sim-mock-title', copy.l1StallName),
          el('p', 'sim-mock-amount', copy.l1FirstBill),
        );
        const actions = el('div', 'sim-choice-grid');
        actions.append(
          makeChoiceButton(copy.l1BtnPay28, () => dispatch({ type: 'pay_confirm_28' }), 'primary'),
          makeChoiceButton(copy.l1BtnTryCash, () => dispatch({ type: 'pay_try_cash' })),
        );
        card.append(actions);
      } else {
        card.append(
          el('p', 'sim-mock-title', copy.l1SecondBillTitle),
          el('p', 'sim-alert-note', copy.l1SecondBillNote),
        );
        const actions = el('div', 'sim-choice-grid');
        actions.append(
          makeChoiceButton(copy.l1BtnSplit240, () => dispatch({ type: 'pay_split_240' }), 'primary'),
          makeChoiceButton(copy.l1BtnSingle240, () => dispatch({ type: 'pay_single_240' })),
        );
        card.append(actions);
      }
    } else if (active === 'hsr_gate') {
      card.append(
        el('p', 'sim-mock-title', copy.l2StationTitle),
        el('p', 'sim-alert-note', copy.l2CountdownNote),
      );
      if (state.subStep === 0) {
        const actions = el('div', 'sim-choice-grid');
        actions.append(
          makeChoiceButton(copy.l2BtnMainlandId, () => dispatch({ type: 'hsr_choose_lane', lane: 'mainland_id' })),
          makeChoiceButton(
            copy.l2BtnPassportLane,
            () => dispatch({ type: 'hsr_choose_lane', lane: 'manual_passport' }),
            'primary',
          ),
        );
        card.append(actions);
      } else {
        card.append(el('p', 'sim-ticket-chip', copy.l2TicketSummary));
        const colorsWrap = el('div', 'sim-color-grid');
        for (const colorId of LEVEL2_PLATFORM_COLORS) {
          const btn = el('button', `sim-color-btn sim-color--${colorId}`, copy.l2ColorLabels[colorId]);
          btn.type = 'button';
          btn.dataset.platformColor = colorId;
          btn.addEventListener('click', () => dispatch({ type: 'hsr_choose_color', color: colorId as PlatformColorId }));
          colorsWrap.append(btn);
        }
        card.append(colorsWrap);
      }
    } else if (active === 'menu_decode') {
      card.append(
        el('p', 'sim-mock-title', copy.l3TableTitle),
        el('p', 'sim-alert-note', copy.l3AllergyTarget),
      );
      if (state.subStep === 0) {
        const lensRow = el('div', 'sim-lens-row');
        const lensBtn = el(
          'button',
          state.menuLensActive ? 'btn btn-primary btn-sm' : 'btn btn-glass btn-sm',
          state.menuLensActive ? copy.l3LensActiveLabel : copy.l3BtnLens,
        );
        lensBtn.type = 'button';
        lensBtn.setAttribute('aria-pressed', String(state.menuLensActive));
        lensBtn.addEventListener('click', () => dispatch({ type: 'menu_toggle_lens' }));
        lensRow.append(lensBtn);
        card.append(lensRow);

        const feeRow = el('label', 'sim-fee-toggle');
        const checkbox = document.createElement('input');
        checkbox.type = 'checkbox';
        checkbox.checked = !state.menuTeaFeeRemoved;
        checkbox.addEventListener('change', () => dispatch({ type: 'menu_toggle_tea_fee' }));
        const feeText = el('span', '', `${copy.l3TeaFeeLabel} — ${copy.l3TeaFeeRemoveHint}`);
        feeRow.append(checkbox, feeText);
        card.append(feeRow);

        const dishes = el('div', 'sim-choice-grid');
        const makeDishBtn = (
          zhName: string,
          decodedName: string,
          dishId: 'peanut_noodles' | 'lard_rice' | 'steamed_veg_tofu',
        ) => {
          const btn = el('button', 'btn btn-glass sim-choice-btn sim-dish-btn');
          btn.type = 'button';
          const zhSpan = el('strong', 'sim-dish-zh', zhName);
          zhSpan.setAttribute('lang', 'zh-CN');
          zhSpan.setAttribute('dir', 'ltr');
          btn.append(zhSpan);
          if (state.menuLensActive) {
            const sub = el(
              'span',
              dishId === 'steamed_veg_tofu' ? 'sim-dish-safe' : 'sim-dish-warn',
              decodedName,
            );
            btn.append(sub);
          }
          btn.addEventListener('click', () => dispatch({ type: 'menu_choose_dish', dish: dishId }));
          return btn;
        };
        dishes.append(
          makeDishBtn(copy.l3DishPeanutZh, copy.l3DishPeanutEn, 'peanut_noodles'),
          makeDishBtn(copy.l3DishLardZh, copy.l3DishLardEn, 'lard_rice'),
          makeDishBtn(copy.l3DishSafeZh, copy.l3DishSafeEn, 'steamed_veg_tofu'),
        );
        card.append(dishes);
      } else {
        const preview = el('div', 'sim-brightface-preview');
        const zhLine = el('p', 'sim-brightface-zh', BRIGHT_FACE_ALLERGY_ZH);
        zhLine.setAttribute('lang', 'zh-CN');
        zhLine.setAttribute('dir', 'ltr');
        preview.append(zhLine, el('p', 'sim-muted-note', copy.l3BrightFaceHint));
        card.append(preview);
        card.append(
          makeChoiceButton(
            copy.l3BtnShowBrightFace,
            () => {
              if (brightDialog && brightText) {
                brightText.textContent = BRIGHT_FACE_ALLERGY_ZH;
                if (typeof brightDialog.showModal === 'function') {
                  brightDialog.showModal();
                } else {
                  dispatch({ type: 'menu_show_brightface' });
                }
              } else {
                dispatch({ type: 'menu_show_brightface' });
              }
            },
            'primary',
          ),
        );
      }
    } else if (active === 'ride_code') {
      const driverCue = el('div', 'sim-voice-bubble');
      const driverTitle = el('span', 'sim-stage-badge', copy.l4DriverTitle);
      const driverZh = el('p', 'sim-voice-zh', `“${LEVEL4_VOICE_PROMPT_ZH}”`);
      driverZh.setAttribute('lang', 'zh-CN');
      driverZh.setAttribute('dir', 'ltr');
      const playCueBtn = el('button', 'btn btn-glass btn-sm', copy.playVoiceBtn);
      playCueBtn.type = 'button';
      playCueBtn.addEventListener('click', () => speakMandarin(LEVEL4_VOICE_PROMPT_ZH, true));
      driverCue.append(driverTitle, driverZh, playCueBtn);
      card.append(driverCue);

      const refRow = el('div', 'sim-ref-row');
      const phonePill = el('span', 'sim-ref-pill', copy.l4YourVirtualPhone);
      phonePill.setAttribute('dir', 'ltr');
      const platePill = el('span', 'sim-ref-pill', copy.l4YourVirtualPlate);
      platePill.setAttribute('dir', 'ltr');
      refRow.append(phonePill, platePill);
      card.append(refRow);

      if (state.subStep === 0) {
        card.append(el('p', 'sim-muted-note', copy.l4Step0Label));
        const grid = el('div', 'sim-code-grid');
        for (const code of ['3729', '7392', '7329', '8829']) {
          const btn = makeChoiceButton(code, () => dispatch({ type: 'ride_choose_tail4', code }));
          btn.setAttribute('dir', 'ltr');
          grid.append(btn);
        }
        card.append(grid);
      } else {
        card.append(el('p', 'sim-muted-note', copy.l4Step1Label));
        const grid = el('div', 'sim-choice-grid');
        for (const plate of ['沪A·D8892', LEVEL4_VIRTUAL_PLATE, '沪B·D8829']) {
          const btn = makeChoiceButton(plate, () => dispatch({ type: 'ride_choose_plate', plate }));
          btn.setAttribute('lang', 'zh-CN');
          btn.setAttribute('dir', 'ltr');
          grid.append(btn);
        }
        card.append(grid);
      }
    } else if (active === 'airport_nia') {
      if (state.subStep === 0) {
        card.append(el('p', 'sim-mock-title', copy.l5Step0Title));
        const actions = el('div', 'sim-choice-grid');
        actions.append(
          makeChoiceButton(
            copy.l5BtnFakePaid,
            () => dispatch({ type: 'nia_choose_portal', portal: 'fake_paid_49' }),
          ),
          makeChoiceButton(
            copy.l5BtnOfficialFree,
            () => dispatch({ type: 'nia_choose_portal', portal: 'official_free' }),
            'primary',
          ),
          makeChoiceButton(
            copy.l5BtnTerminalTout,
            () => dispatch({ type: 'nia_choose_portal', portal: 'terminal_tout' }),
          ),
        );
        card.append(actions);
      } else {
        card.append(el('p', 'sim-mock-title', copy.l5Step1Title));
        const actions = el('div', 'sim-choice-grid');
        actions.append(
          makeChoiceButton(
            copy.l5BtnCustomsVerify,
            () => dispatch({ type: 'tax_choose_step', step: 'customs_verify_before_bagdrop' }),
            'primary',
          ),
          makeChoiceButton(
            copy.l5BtnPackChecked,
            () => dispatch({ type: 'tax_choose_step', step: 'pack_sealed_checked' }),
          ),
          makeChoiceButton(
            copy.l5BtnSkipCustoms,
            () => dispatch({ type: 'tax_choose_step', step: 'skip_customs_board' }),
          ),
        );
        card.append(actions);
      }
    }

    stageMount.append(card);
  };

  const renderCompletedStage = () => {
    const sanitized = sanitizeStampInput(customNickname, customCity);
    const stamp = evaluateSimStamp(state, locale, customNickname, customCity);

    const wrap = el('div', 'sim-complete-wrap');
    wrap.append(
      el('span', 'sim-stage-badge', copy.completeEyebrow),
      el('h2', 'sim-stage-title', copy.completeHeading),
      el(
        'p',
        'sim-step-prompt',
        `${copy.completeSummaryPrefix}: ${stamp.clearedLevels}/${stamp.totalLevels} · ${copy.timerLabel}: ${formatClock(stamp.totalElapsedSec)} · ${copy.scoreLabel}: ${stamp.score}`,
      ),
    );

    if (stamp.weakestLevel) {
      wrap.append(
        el(
          'p',
          'sim-alert-note',
          `${copy.weakSpotPrefix} ${copy.levelShortNames[stamp.weakestLevel]}`,
        ),
      );
    } else {
      wrap.append(el('p', 'sim-perfect-note', copy.perfectRunNote));
    }

    // Customizer inputs (zero PII)
    const customBox = el('div', 'sim-stamp-controls');
    customBox.append(el('h3', '', copy.stampSectionTitle));

    const fieldsGrid = el('div', 'sim-input-grid');
    const nickField = el('label', 'sim-field');
    nickField.append(el('span', '', copy.nicknameLabel));
    const nickInput = document.createElement('input');
    nickInput.type = 'text';
    nickInput.maxLength = 24;
    nickInput.value = customNickname;
    nickInput.placeholder = copy.nicknamePlaceholder;
    nickField.append(nickInput);

    const cityField = el('label', 'sim-field');
    cityField.append(el('span', '', copy.cityLabel));
    const cityInput = document.createElement('input');
    cityInput.type = 'text';
    cityInput.maxLength = 28;
    cityInput.value = customCity;
    cityInput.placeholder = copy.cityPlaceholder;
    cityField.append(cityInput);

    fieldsGrid.append(nickField, cityField);
    customBox.append(fieldsGrid, el('p', 'sim-muted-note', copy.zeroPiiHint));

    const piiWarn = el('p', 'sim-pii-warn', copy.piiBlockedNotice);
    piiWarn.hidden = !sanitized.piiBlocked;
    customBox.append(piiWarn);

    // Visual 9:16 Passport Stamp preview card
    const stampPreview = el('div', 'sim-passport-preview');
    stampPreview.setAttribute('data-stamp-rank', stamp.rank);
    const stampHeader = el('div', 'sim-passport-head');
    stampHeader.append(
      el('span', 'sim-passport-brand', copy.stampCard.brandTitle),
      el('strong', 'sim-passport-badge', copy.stampCard.stampBadge),
    );
    const travelerLine = el('p', 'sim-passport-traveler', `${stamp.nickname} · ${stamp.departureCity}`);

    const seal = el('div', 'sim-passport-seal');
    seal.append(
      el('span', 'sim-seal-kicker', 'CHINA READY'),
      el('strong', 'sim-seal-rank', stamp.rank),
      el('span', 'sim-seal-top', `TOP ${stamp.percentileTopPct}%`),
    );

    const headline = el('p', 'sim-passport-headline', copy.stampCard.rankHeadlines[stamp.rank]);

    const statRow = el('div', 'sim-passport-stats');
    const mkStat = (lbl: string, val: string) => {
      const box = el('div', 'sim-passport-stat');
      box.append(el('span', '', lbl));
      const strong = el('strong', '', val);
      strong.setAttribute('dir', 'ltr');
      box.append(strong);
      return box;
    };
    statRow.append(
      mkStat(copy.stampCard.clearedLabel, `${stamp.clearedLevels}/${stamp.totalLevels}`),
      mkStat(copy.stampCard.speedLabel, formatClock(stamp.totalElapsedSec)),
      mkStat(copy.stampCard.feeSavedLabel, `¥${stamp.feeSavedRmb.toFixed(2)}`),
    );

    const qrFooter = el('div', 'sim-passport-qr-row');
    const qrCopy = el('div', 'sim-passport-qr-copy');
    qrCopy.append(
      el('strong', '', copy.stampCard.scanCta),
      el('span', 'sim-muted-note', `Ref: ${stamp.anonymousRef} · Zero PII`),
    );
    const qrHolder = el('div', 'sim-passport-qr-holder');
    qrHolder.append(renderQrCodeSvg(document, stamp.universalLinkUrl, { quietZone: 4 }));
    qrFooter.append(qrCopy, qrHolder);

    stampPreview.append(stampHeader, travelerLine, seal, headline, statRow, qrFooter);

    const refreshPreviewIdentity = () => {
      customNickname = nickInput.value;
      customCity = cityInput.value;
      const nextSan = sanitizeStampInput(customNickname, customCity);
      piiWarn.hidden = !nextSan.piiBlocked;
      travelerLine.textContent = `${nextSan.nickname} · ${nextSan.departureCity}`;
    };
    nickInput.addEventListener('input', refreshPreviewIdentity);
    cityInput.addEventListener('input', refreshPreviewIdentity);

    const stampActions = el('div', 'sim-stamp-actions');
    const pngBtn = el('button', 'btn btn-primary', copy.downloadPngBtn);
    pngBtn.type = 'button';
    pngBtn.addEventListener('click', () => {
      const currentStamp = evaluateSimStamp(state, locale, customNickname, customCity);
      const url = drawCanvasStampPng(currentStamp, copy);
      if (url) triggerFileDownload(url, `go2china-ready-stamp-${currentStamp.rank.toLowerCase()}.png`);
    });

    const svgBtn = el('button', 'btn btn-glass btn-sm', copy.downloadSvgBtn);
    svgBtn.type = 'button';
    svgBtn.addEventListener('click', () => {
      const currentStamp = evaluateSimStamp(state, locale, customNickname, customCity);
      const svgXml = buildPassportStampSvgString(currentStamp, {
        brandTitle: copy.stampCard.brandTitle,
        stampBadge: copy.stampCard.stampBadge,
        rankHeadline: copy.stampCard.rankHeadlines[currentStamp.rank],
        speedLabel: copy.stampCard.speedLabel,
        clearedLabel: copy.stampCard.clearedLabel,
        feeSavedLabel: copy.stampCard.feeSavedLabel,
        scanCta: copy.stampCard.scanCta,
        disclaimer: 'Educational Simulation — Not affiliated with Alipay, WeChat, Amap, or 12306.',
      });
      const blob = new Blob([svgXml], { type: 'image/svg+xml;charset=utf-8' });
      const blobUrl = URL.createObjectURL(blob);
      triggerFileDownload(blobUrl, `go2china-ready-stamp-${currentStamp.rank.toLowerCase()}.svg`);
      window.setTimeout(() => URL.revokeObjectURL(blobUrl), 2500);
    });

    const shareBtn = el('button', 'btn btn-glass btn-sm', copy.shareBtn);
    shareBtn.type = 'button';
    shareBtn.addEventListener('click', async () => {
      const currentStamp = evaluateSimStamp(state, locale, customNickname, customCity);
      try {
        if (navigator.share) {
          await navigator.share({
            title: copy.seoTitle,
            text: `${copy.stampCard.stampBadge} · Rank ${currentStamp.rank} (${formatClock(currentStamp.totalElapsedSec)})`,
            url: currentStamp.universalLinkUrl,
          });
          return;
        }
        if (navigator.clipboard?.writeText) {
          await navigator.clipboard.writeText(currentStamp.universalLinkUrl);
          shareBtn.textContent = copy.shareCopiedMsg;
        }
      } catch {
        // Ignore user-cancelled share dialog
      }
    });

    stampActions.append(pngBtn, svgBtn, shareBtn);

    // Conversion bridge to /start and App Universal Link
    const conversionBox = el('div', 'sim-conversion-box');
    conversionBox.append(el('p', '', copy.starterPackDesc));
    const ctaRow = el('div', 'sim-stamp-actions');
    const startLink = el('a', 'btn btn-primary', copy.starterPackCta);
    const parsedStart = new URL(stamp.starterPackUrl);
    startLink.href = `${parsedStart.pathname}${parsedStart.search}`;
    const appLink = el('a', 'btn btn-glass btn-sm', copy.appUniversalCta);
    appLink.href = stamp.universalLinkUrl;
    ctaRow.append(startLink, appLink);
    conversionBox.append(ctaRow);

    const layout = el('div', 'sim-complete-grid');
    const leftCol = el('div', 'sim-complete-left');
    leftCol.append(customBox, stampActions, conversionBox);
    layout.append(leftCol, stampPreview);

    wrap.append(layout);
    stageMount.append(wrap);
  };

  const render = () => {
    updateHud();
    renderFeedback();
    clearNode(stageMount);
    if (state.completed) {
      renderCompletedStage();
    } else {
      renderLevelStage();
    }
  };

  const cancelSpeech = () => {
    try {
      window.speechSynthesis?.cancel();
    } catch {
      // Ignore speech cleanup errors
    }
  };

  const resetWithMode = (nextMode: SimMode) => {
    stopTimer();
    cancelSpeech();
    started = false;
    mode = nextMode;
    state = createSimSession(mode);
    modeFullBtn?.setAttribute('aria-pressed', String(mode === 'full5'));
    modeQuickBtn?.setAttribute('aria-pressed', String(mode === 'quick4'));
    render();
  };

  modeFullBtn?.addEventListener('click', () => resetWithMode('full5'));
  modeQuickBtn?.addEventListener('click', () => resetWithMode('quick4'));
  restartBtn?.addEventListener('click', () => resetWithMode(mode));

  soundToggleBtn?.addEventListener('click', () => {
    soundEnabled = !soundEnabled;
    if (!soundEnabled) cancelSpeech();
    soundToggleBtn.setAttribute('aria-pressed', String(soundEnabled));
    soundToggleBtn.textContent = soundEnabled ? copy.soundOnBtn : copy.soundOffBtn;
  });

  window.addEventListener('pagehide', () => {
    stopTimer();
    cancelSpeech();
  });

  brightConfirmBtn?.addEventListener('click', () => {
    brightDialog?.close();
    dispatch({ type: 'menu_show_brightface' });
  });

  // Pre-trip essential China apps checklist drawer counter (100% browser-local)
  const appDrawer = root.querySelector<HTMLElement>('[data-sim-app-drawer]');
  const appProgress = document.getElementById('sim-app-progress');
  if (appDrawer && appProgress) {
    const fmt = appProgress.dataset.progressFmt || '{done} / {total}';
    const boxes = Array.from(appDrawer.querySelectorAll<HTMLInputElement>('[data-sim-app-check]'));
    const updateAppsProgress = () => {
      const done = boxes.filter((b) => b.checked).length;
      appProgress.textContent = fmt
        .replace('{done}', String(done))
        .replace('{total}', String(boxes.length));
    };
    boxes.forEach((b) => b.addEventListener('change', updateAppsProgress));
    updateAppsProgress();
  }

  render();
}

if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', initChinaSim, { once: true });
} else {
  initChinaSim();
}
