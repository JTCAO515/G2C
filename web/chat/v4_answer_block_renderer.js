// Go2China B110-5 — Pure Safe DOM Renderer for Closed `AnswerBlock.v2` Batches (8 languages).
// Strictly validates every batch via `degradeExpiredAnswerBlocks` and creates DOM nodes
// exclusively with `createElement` + `textContent` (ZERO `innerHTML`, ZERO raw URL rendering).

import {
  degradeExpiredAnswerBlocks,
  isOfficialExclusiveTarget,
} from './v4_answer_block_v2.js';
import { normalizeV4Locale } from './v4_i18n.js';

export const RENDERER_LOCALES = Object.freeze(['en', 'zh', 'ja', 'ko', 'fr', 'es', 'ru', 'de']);

const COPY = Object.freeze({
  en: {
    invalidBatch: 'This card could not be verified and was hidden for safety.',
    officialOnly: 'Official channel only · Zero commission',
    verifiedSource: 'Verified source',
    partnerBadge: 'Partner offer',
    sellerLabel: 'Seller',
    morLabel: 'Merchant of Record',
    suitabilityVerified: 'Compatibility checked',
    suitabilityUnknown: 'Check compatibility before paying',
    draftTitle: 'Trip Draft',
    daysUnit: 'days',
    diffTitle: 'Proposed Trip Change',
    changesUnit: 'changes',
    widgetLabels: { weather: 'Weather', fx: 'Exchange rate', route: 'Route', reminder: 'Reminder' },
    actions: {
      focus: 'Focus',
      navigate: 'Directions',
      propose_stop: 'Add to trip',
      propose_wish: 'Save idea',
      show_driver: 'Driver card',
      review_draft: 'Review draft',
      review_diff: 'Review changes',
      review_source: 'Inspect official source',
      review_partner: 'Review partner terms',
    },
  },
  zh: {
    invalidBatch: '该卡片未通过安全校验，已自动隐藏。',
    officialOnly: '仅限官方渠道 · 零佣金',
    verifiedSource: '已核验来源',
    partnerBadge: '合作服务报价',
    sellerLabel: '服务方',
    morLabel: '收款主体',
    suitabilityVerified: '已完成适配检查',
    suitabilityUnknown: '付款前请先核对设备/适用条件',
    draftTitle: '行程草案',
    daysUnit: '天',
    diffTitle: '行程修改提案',
    changesUnit: '项变更',
    widgetLabels: { weather: '天气', fx: '汇率', route: '路线', reminder: '提醒' },
    actions: {
      focus: '设为焦点',
      navigate: '路线导航',
      propose_stop: '加入行程',
      propose_wish: '收藏备选',
      show_driver: '司机出示卡',
      review_draft: '查看草案',
      review_diff: '核对修改',
      review_source: '查看官方渠道',
      review_partner: '查看合作条款',
    },
  },
  ja: {
    invalidBatch: 'このカードは安全検証を通過できなかったため非表示になりました。',
    officialOnly: '公式チャネル限定・手数料ゼロ',
    verifiedSource: '検証済みソース',
    partnerBadge: '提携オファー',
    sellerLabel: '提供元',
    morLabel: '決済主体',
    suitabilityVerified: '対応確認済み',
    suitabilityUnknown: '購入前に対応条件を確認してください',
    draftTitle: '旅程ドラフト',
    daysUnit: '日間',
    diffTitle: '旅程変更案',
    changesUnit: '件の変更',
    widgetLabels: { weather: '天気', fx: '為替', route: 'ルート', reminder: 'リマインダー' },
    actions: {
      focus: '対象に設定',
      navigate: '経路案内',
      propose_stop: '旅程に追加',
      propose_wish: '候補に保存',
      show_driver: '運転手カード',
      review_draft: 'ドラフト確認',
      review_diff: '変更点を確認',
      review_source: '公式案内を確認',
      review_partner: '提携条件を確認',
    },
  },
  ko: {
    invalidBatch: '이 카드는 안전 검증을 통과하지 못해 숨겨졌습니다.',
    officialOnly: '공식 채널 전용 · 수수료 0원',
    verifiedSource: '검증된 출처',
    partnerBadge: '제휴 오퍼',
    sellerLabel: '판매자',
    morLabel: '결제 주체',
    suitabilityVerified: '호환성 확인 완료',
    suitabilityUnknown: '결제 전 호환성 확인 필요',
    draftTitle: '일정 초안',
    daysUnit: '일',
    diffTitle: '일정 변경 제안',
    changesUnit: '건 변경',
    widgetLabels: { weather: '날씨', fx: '환율', route: '경로', reminder: '알림' },
    actions: {
      focus: '초점 설정',
      navigate: '길찾기',
      propose_stop: '일정에 추가',
      propose_wish: '아이디어 저장',
      show_driver: '기사님 카드',
      review_draft: '초안 검토',
      review_diff: '변경 검토',
      review_source: '공식 출처 보기',
      review_partner: '제휴 조건 확인',
    },
  },
  fr: {
    invalidBatch: 'Cette carte n’a pas passé la vérification de sécurité et a été masquée.',
    officialOnly: 'Canal officiel uniquement · Zéro commission',
    verifiedSource: 'Source vérifiée',
    partnerBadge: 'Offre partenaire',
    sellerLabel: 'Vendeur',
    morLabel: 'Entité de facturation',
    suitabilityVerified: 'Compatibilité vérifiée',
    suitabilityUnknown: 'Vérifier la compatibilité avant paiement',
    draftTitle: 'Ébauche d’itinéraire',
    daysUnit: 'jours',
    diffTitle: 'Modification proposée',
    changesUnit: 'modifications',
    widgetLabels: { weather: 'Météo', fx: 'Change', route: 'Trajet', reminder: 'Rappel' },
    actions: {
      focus: 'Cibler',
      navigate: 'Itinéraire',
      propose_stop: 'Ajouter au voyage',
      propose_wish: 'Enregistrer',
      show_driver: 'Carte chauffeur',
      review_draft: 'Voir l’ébauche',
      review_diff: 'Examiner',
      review_source: 'Voir la source officielle',
      review_partner: 'Voir les conditions',
    },
  },
  es: {
    invalidBatch: 'Esta tarjeta no superó la verificación de seguridad y fue ocultada.',
    officialOnly: 'Solo canal oficial · Cero comisiones',
    verifiedSource: 'Fuente verificada',
    partnerBadge: 'Oferta asociada',
    sellerLabel: 'Proveedor',
    morLabel: 'Entidad de cobro',
    suitabilityVerified: 'Compatibilidad comprobada',
    suitabilityUnknown: 'Comprueba compatibilidad antes de pagar',
    draftTitle: 'Borrador de viaje',
    daysUnit: 'días',
    diffTitle: 'Cambio propuesto',
    changesUnit: 'cambios',
    widgetLabels: { weather: 'Clima', fx: 'Tipo de cambio', route: 'Ruta', reminder: 'Recordatorio' },
    actions: {
      focus: 'Enfocar',
      navigate: 'Cómo llegar',
      propose_stop: 'Añadir al viaje',
      propose_wish: 'Guardar idea',
      show_driver: 'Tarjeta taxi',
      review_draft: 'Revisar borrador',
      review_diff: 'Revisar cambios',
      review_source: 'Ver fuente oficial',
      review_partner: 'Ver condiciones',
    },
  },
  ru: {
    invalidBatch: 'Эта карточка не прошла проверку безопасности и была скрыта.',
    officialOnly: 'Только официальный канал · Без комиссии',
    verifiedSource: 'Проверенный источник',
    partnerBadge: 'Партнёрское предложение',
    sellerLabel: 'Поставщик',
    morLabel: 'Платёжный агент',
    suitabilityVerified: 'Совместимость проверена',
    suitabilityUnknown: 'Проверьте совместимость перед оплатой',
    draftTitle: 'Черновик маршрута',
    daysUnit: 'дн.',
    diffTitle: 'Предлагаемое изменение',
    changesUnit: 'изм.',
    widgetLabels: { weather: 'Погода', fx: 'Курс валют', route: 'Маршрут', reminder: 'Напоминание' },
    actions: {
      focus: 'В фокус',
      navigate: 'Маршрут',
      propose_stop: 'В поездку',
      propose_wish: 'Сохранить',
      show_driver: 'Карточка такси',
      review_draft: 'Открыть черновик',
      review_diff: 'Проверить правки',
      review_source: 'Официальный источник',
      review_partner: 'Условия партнёра',
    },
  },
  de: {
    invalidBatch: 'Diese Karte konnte nicht sicher verifiziert werden und wurde ausgeblendet.',
    officialOnly: 'Nur offizieller Kanal · Keine Provision',
    verifiedSource: 'Geprüfte Quelle',
    partnerBadge: 'Partnerangebot',
    sellerLabel: 'Anbieter',
    morLabel: 'Zahlungsabwickler',
    suitabilityVerified: 'Kompatibilität geprüft',
    suitabilityUnknown: 'Vor Zahlung Kompatibilität prüfen',
    draftTitle: 'Reiseentwurf',
    daysUnit: 'Tage',
    diffTitle: 'Vorgeschlagene Änderung',
    changesUnit: 'Änderungen',
    widgetLabels: { weather: 'Wetter', fx: 'Wechselkurs', route: 'Route', reminder: 'Erinnerung' },
    actions: {
      focus: 'Fokussieren',
      navigate: 'Route',
      propose_stop: 'Zur Reise',
      propose_wish: 'Merken',
      show_driver: 'Taxikarte',
      review_draft: 'Entwurf prüfen',
      review_diff: 'Änderungen prüfen',
      review_source: 'Offizielle Quelle',
      review_partner: 'Partnerbedingungen',
    },
  },
});

function getCopy(locale) {
  const norm = normalizeV4Locale(locale);
  return COPY[norm] || COPY.en;
}

export function prepareAnswerBlockBatch(
  rawBatch,
  { locale = 'en', now = null, authorizedTools = null } = {},
) {
  const normLocale = normalizeV4Locale(locale);
  try {
    const result = degradeExpiredAnswerBlocks(rawBatch, {
      now: now ?? new Date(),
      locale: normLocale,
      authorizedTools,
    });
    for (const blk of result.batch.blocks) {
      if (
        blk.kind === 'commerce_action_card' &&
        isOfficialExclusiveTarget({
          targetRef: blk.target_ref,
          seller: blk.seller,
          mor: blk.mor,
        })
      ) {
        return {
          ok: false,
          errorCode: 'official_exclusive_commerce_forbidden',
          fallbackMessage: getCopy(normLocale).invalidBatch,
        };
      }
    }
    return {
      ok: true,
      batch: result.batch,
      degradedIds: result.degradedIds,
    };
  } catch (err) {
    return {
      ok: false,
      errorCode: err?.code || 'schema_violation',
      fallbackMessage: getCopy(normLocale).invalidBatch,
    };
  }
}

function el(doc, tag, className, text) {
  const node = doc.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined && text !== null) node.textContent = String(text);
  return node;
}

function makeActionBtn(doc, label, onClick) {
  const btn = el(doc, 'button', 'abv2-btn', label);
  btn.type = 'button';
  if (typeof onClick === 'function') {
    btn.addEventListener('click', onClick);
  }
  return btn;
}

function renderPlaceNode(doc, place, copy, onAction, block) {
  const card = el(doc, 'article', 'abv2-place-card');
  card.setAttribute('data-place-ref', place.place_ref);
  const head = el(doc, 'div', 'abv2-place-head');
  head.append(el(doc, 'span', 'abv2-slot-badge', `#${place.slot.ordinal}`));
  head.append(el(doc, 'strong', 'abv2-place-name', place.name));
  card.append(head);
  card.append(el(doc, 'p', 'abv2-place-area', place.area_label));
  if (place.actions.length) {
    const bar = el(doc, 'div', 'abv2-action-row');
    for (const act of place.actions) {
      const label = copy.actions[act] || act;
      bar.append(
        makeActionBtn(doc, label, () => onAction?.({ kind: block.kind, action: act, place, block })),
      );
    }
    card.append(bar);
  }
  return card;
}

export function renderAnswerBlockBatch(
  rawBatch,
  {
    doc = globalThis.document,
    locale = 'en',
    now = null,
    authorizedTools = null,
    onAction = null,
  } = {},
) {
  const copy = getCopy(locale);
  const wrapper = el(doc, 'section', 'abv2-batch');
  const prepared = prepareAnswerBlockBatch(rawBatch, { locale, now, authorizedTools });
  if (!prepared.ok) {
    wrapper.setAttribute('data-abv2-status', 'rejected');
    wrapper.setAttribute('data-abv2-error', prepared.errorCode);
    wrapper.append(el(doc, 'p', 'abv2-fallback', prepared.fallbackMessage));
    return wrapper;
  }

  const { batch } = prepared;
  wrapper.setAttribute('data-abv2-status', 'ok');
  wrapper.setAttribute('data-batch-id', batch.batch_id);
  wrapper.setAttribute('data-risk', batch.risk);
  wrapper.setAttribute('data-release', batch.release);

  for (const blk of batch.blocks) {
    if (blk.kind === 'prose') {
      const p = el(doc, 'p', 'abv2-prose');
      p.setAttribute('data-block-id', blk.block_id);
      for (const run of blk.runs) {
        if (run.type === 'text') {
          p.append(doc.createTextNode(run.text));
        } else if (run.type === 'entity') {
          const chip = el(doc, 'span', 'abv2-entity-chip', run.label);
          chip.setAttribute('data-slot-ordinal', String(run.slot.ordinal));
          p.append(chip);
        } else if (run.type === 'cite') {
          const cite = el(doc, 'span', 'abv2-cite-chip', run.label);
          cite.setAttribute('data-evidence-ref', run.evidence_ref);
          p.append(cite);
        }
      }
      wrapper.append(p);
    } else if (blk.kind === 'place_card') {
      const node = renderPlaceNode(doc, blk.place, copy, onAction, blk);
      node.setAttribute('data-block-id', blk.block_id);
      wrapper.append(node);
    } else if (blk.kind === 'place_carousel') {
      const rail = el(doc, 'div', 'abv2-carousel');
      rail.setAttribute('data-block-id', blk.block_id);
      for (const place of blk.places) {
        rail.append(renderPlaceNode(doc, place, copy, onAction, blk));
      }
      wrapper.append(rail);
    } else if (blk.kind === 'trip_draft_card') {
      const card = el(doc, 'article', 'abv2-trip-draft');
      card.setAttribute('data-block-id', blk.block_id);
      card.append(el(doc, 'h4', 'abv2-card-title', `${copy.draftTitle} · ${blk.day_count} ${copy.daysUnit}`));
      const list = el(doc, 'ol', 'abv2-draft-days');
      for (const day of blk.days) {
        const cities = day.segments.map((s) => s.city_label).join(' → ');
        list.append(el(doc, 'li', 'abv2-draft-day', `D${day.day}: ${cities}`));
      }
      card.append(list);
      card.append(
        makeActionBtn(doc, copy.actions.review_draft, () =>
          onAction?.({ kind: blk.kind, action: blk.action, block: blk }),
        ),
      );
      wrapper.append(card);
    } else if (blk.kind === 'trip_diff_card') {
      const card = el(doc, 'article', 'abv2-trip-diff');
      card.setAttribute('data-block-id', blk.block_id);
      card.append(
        el(doc, 'h4', 'abv2-card-title', `${copy.diffTitle} · ${blk.change_count} ${copy.changesUnit}`),
      );
      card.append(
        makeActionBtn(doc, copy.actions.review_diff, () =>
          onAction?.({ kind: blk.kind, action: blk.action, block: blk }),
        ),
      );
      wrapper.append(card);
    } else if (blk.kind === 'tool_action_strip') {
      const strip = el(doc, 'div', 'abv2-tool-strip');
      strip.setAttribute('data-block-id', blk.block_id);
      for (const entry of blk.entries) {
        strip.append(
          makeActionBtn(doc, entry.tool, () =>
            onAction?.({ kind: blk.kind, action: 'open_tool', tool: entry.tool, block: blk }),
          ),
        );
      }
      wrapper.append(strip);
    } else if (blk.kind === 'inline_widget') {
      const card = el(doc, 'aside', 'abv2-widget');
      card.setAttribute('data-block-id', blk.block_id);
      card.setAttribute('data-widget-kind', blk.widget);
      card.append(el(doc, 'strong', 'abv2-widget-title', copy.widgetLabels[blk.widget] || blk.widget));
      card.append(el(doc, 'small', 'abv2-widget-meta', blk.observed_at));
      wrapper.append(card);
    } else if (blk.kind === 'verified_link_card') {
      const card = el(doc, 'article', 'abv2-verified-link');
      card.setAttribute('data-block-id', blk.block_id);
      card.setAttribute('data-link-scope', blk.scope);
      card.append(
        el(
          doc,
          'span',
          'abv2-badge',
          blk.scope === 'official_only' ? copy.officialOnly : copy.verifiedSource,
        ),
      );
      card.append(el(doc, 'h4', 'abv2-card-title', blk.label));
      card.append(
        makeActionBtn(doc, copy.actions.review_source, () =>
          onAction?.({ kind: blk.kind, action: blk.action, block: blk }),
        ),
      );
      wrapper.append(card);
    } else if (blk.kind === 'commerce_action_card') {
      const card = el(doc, 'article', 'abv2-commerce-card');
      card.setAttribute('data-block-id', blk.block_id);
      card.setAttribute('data-commerce-category', blk.category);
      card.append(el(doc, 'span', 'abv2-badge', copy.partnerBadge));
      card.append(el(doc, 'p', 'abv2-meta', `${copy.sellerLabel}: ${blk.seller}`));
      card.append(el(doc, 'p', 'abv2-meta', `${copy.morLabel}: ${blk.mor}`));
      card.append(
        el(
          doc,
          'p',
          'abv2-suitability',
          blk.suitability === 'verified' ? copy.suitabilityVerified : copy.suitabilityUnknown,
        ),
      );
      card.append(
        makeActionBtn(doc, copy.actions.review_partner, () =>
          onAction?.({ kind: blk.kind, action: blk.action, block: blk }),
        ),
      );
      wrapper.append(card);
    }
  }
  return wrapper;
}
