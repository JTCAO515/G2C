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
  ja: {
    loading: '旅程を読み込み中…',
    refresh: '更新',
    current: 'このチャットの旅程',
    noTrip: '行きたい都市、日数、体験したいことをLioに伝えてください。保存されると日別プランがここに表示されます。',
    landscape: '江蘇省・蘇州',
    history: '以前のバージョン',
    earlier: 'さらに前のバージョンを表示',
    unavailable: '旅程を読み込めませんでした。更新して再試行してください。',
    historyError: '以前のバージョンを読み込めませんでした。後ほどお試しください。',
    version: '版',
    day: '日目',
    fixed: '固定',
    empty: 'この日の予定はまだありません。',
    changes: '旅程の変更提案',
    review: '変更内容を確認',
    accept: '確認して保存',
    decline: '提案を辞退',
    cancel: '戻る',
    marked: 'ご自身で追加したスポットを変更します',
    restored: '削除したスポットを元に戻します',
    timeCleared: '予定時刻を解除します',
    pending: '選択内容が保存されたか確認しています。',
    check: '状況を確認',
    saved: '選択内容を保存しました。',
    refused: '変更は保存されませんでした。更新して最新の旅程を確認してください。',
    stale: '旅程が更新されています。最新の予定を確認してから承認してください。',
    accountTrip: '現在の旅程',
    closed: 'このアカウントではチャットをまたいだ旅程変更はまだ利用できません。',
    changeError: '旅程変更の提案を読み込めませんでした。更新して再試行してください。',
    invalid: '一部の変更はWebで表示できません。アプリでご確認ください。',
    storage: 'ブラウザに操作記録を保存できなかったため送信を中止しました。',
    suggestion: '変更提案',
    reviewing: '保存する前に各項目の変更内容をご確認ください。',
    declined: '提案を辞退しました。',
    loadLatest: '会話を開くと旅程が表示されます。',
    before: '変更前',
    after: '提案後',
  },
  ko: {
    loading: '일정을 불러오는 중…',
    refresh: '새로고침',
    current: '이 대화의 일정',
    noTrip: 'Lio에게 가고 싶은 도시, 일정, 원하는 경험을 알려주세요. 저장되면 일별 일정이 여기에 표시됩니다.',
    landscape: '장쑤성 · 쑤저우',
    history: '이전 버전',
    earlier: '더 이전 버전 보기',
    unavailable: '일정을 불러오지 못했습니다. 새로고침해 다시 시도해 주세요.',
    historyError: '이전 버전을 불러오지 못했습니다. 잠시 후 다시 시도해 주세요.',
    version: '버전',
    day: '일차',
    fixed: '고정',
    empty: '이 날에는 아직 일정이 없습니다.',
    changes: '일정 변경 제안',
    review: '변경 사항 검토',
    accept: '확인 후 저장',
    decline: '제안 거절',
    cancel: '뒤로',
    marked: '직접 추가한 장소를 변경합니다',
    restored: '삭제했던 장소를 복원합니다',
    timeCleared: '예정 시간을 해제합니다',
    pending: '선택이 저장되었는지 확인 중입니다.',
    check: '상태 확인',
    saved: '선택이 저장되었습니다.',
    refused: '저장되지 않았습니다. 새로고침해 최신 일정을 확인하세요.',
    stale: '일정이 변경되었습니다. 새로고침 후 최신 일정을 확인해 주세요.',
    accountTrip: '현재 여행 일정',
    closed: '이 계정은 아직 대화 간 일정 변경을 지원하지 않습니다.',
    changeError: '일정 변경 제안을 불러오지 못했습니다. 새로고침해 다시 시도하세요.',
    invalid: '모든 변경 사항을 웹에 표시할 수 없습니다. 앱에서 확인해 주세요.',
    storage: '브라우저가 작업 기록을 보관할 수 없어 요청을 보내지 않았습니다.',
    suggestion: '변경 제안',
    reviewing: '저장하기 전에 각 변경 항목을 확인하세요.',
    declined: '제안을 거절했습니다.',
    loadLatest: '대화를 열면 해당 일정이 표시됩니다.',
    before: '변경 전',
    after: '제안 내용',
  },
  fr: {
    loading: 'Chargement de votre itinéraire…',
    refresh: 'Actualiser',
    current: 'Itinéraire de cette discussion',
    noTrip: 'Indiquez à Lio vos villes, votre durée et vos envies. Vos étapes jour par jour apparaîtront ici dès qu’elles seront enregistrées.',
    landscape: 'Suzhou, Jiangsu',
    history: 'Versions précédentes',
    earlier: 'Afficher les versions antérieures',
    unavailable: 'Impossible de charger cet itinéraire. Actualisez pour réessayer.',
    historyError: 'Impossible de charger les versions antérieures. Réessayez plus tard.',
    version: 'Version',
    day: 'Jour',
    fixed: 'Fixe',
    empty: 'Aucune étape prévue ce jour.',
    changes: 'Modifications proposées',
    review: 'Examiner les changements',
    accept: 'Confirmer et enregistrer',
    decline: 'Refuser la proposition',
    cancel: 'Retour',
    marked: 'Modifie une étape que vous avez ajoutée',
    restored: 'Restaure une étape que vous aviez retirée',
    timeCleared: 'Supprime l’horaire prévu',
    pending: 'Vérification de l’enregistrement de votre choix.',
    check: 'Vérifier le statut',
    saved: 'Votre choix a été enregistré.',
    refused: 'Rien n’a été enregistré. Actualisez pour voir le dernier itinéraire.',
    stale: 'L’itinéraire a changé. Actualisez et vérifiez-le avant de confirmer.',
    accountTrip: 'Votre voyage actuel',
    closed: 'Ce compte ne peut pas encore modifier un voyage d’une discussion à l’autre.',
    changeError: 'Impossible de charger les propositions. Actualisez pour réessayer.',
    invalid: 'Impossible d’afficher tous les détails ici. Consultez-les dans l’app.',
    storage: 'Votre navigateur n’a pas pu conserver la trace de cette action. Rien n’a été envoyé.',
    suggestion: 'Proposition',
    reviewing: 'Vérifiez chaque modification avant d’enregistrer.',
    declined: 'Proposition refusée.',
    loadLatest: 'Ouvrez la discussion pour consulter son itinéraire.',
    before: 'Avant',
    after: 'Proposé',
  },
  es: {
    loading: 'Cargando tu itinerario…',
    refresh: 'Actualizar',
    current: 'Itinerario de este chat',
    noTrip: 'Cuéntale a Lio adónde vas, cuántos días tienes y qué te apetece hacer. Tus planes diarios aparecerán aquí al guardarlos.',
    landscape: 'Suzhou, Jiangsu',
    history: 'Versiones anteriores',
    earlier: 'Ver versiones anteriores',
    unavailable: 'No pudimos cargar el itinerario. Actualiza para intentarlo de nuevo.',
    historyError: 'No pudimos cargar versiones anteriores. Inténtalo más tarde.',
    version: 'Versión',
    day: 'Día',
    fixed: 'Fijo',
    empty: 'Sin paradas planificadas para este día.',
    changes: 'Cambios sugeridos',
    review: 'Revisar cambios',
    accept: 'Confirmar y guardar',
    decline: 'Rechazar sugerencia',
    cancel: 'Volver',
    marked: 'Modifica una parada que añadiste',
    restored: 'Recupera una parada que eliminaste',
    timeCleared: 'Quita la hora programada',
    pending: 'Comprobando si tu decisión se guardó.',
    check: 'Comprobar estado',
    saved: 'Tu decisión se ha guardado.',
    refused: 'No se guardó nada. Actualiza para ver el itinerario más reciente.',
    stale: 'El itinerario ha cambiado. Actualiza y revísalo antes de confirmar.',
    accountTrip: 'Tu viaje actual',
    closed: 'Esta cuenta aún no puede editar viajes entre chats.',
    changeError: 'No pudimos cargar sugerencias entre chats. Actualiza para reintentar.',
    invalid: 'No podemos mostrar todos los cambios aquí. Revísalos en la app.',
    storage: 'Tu navegador no pudo registrar esta acción. No se envió nada.',
    suggestion: 'Cambio sugerido',
    reviewing: 'Revisa cada cambio antes de guardar.',
    declined: 'Sugerencia rechazada.',
    loadLatest: 'Abre la conversación para ver su itinerario.',
    before: 'Antes',
    after: 'Propuesto',
  },
  ru: {
    loading: 'Загрузка маршрута…',
    refresh: 'Обновить',
    current: 'Маршрут из этого чата',
    noTrip: 'Расскажите Lio, куда вы едете, на сколько дней и что вам интересно. Сохранённый план по дням появится здесь.',
    landscape: 'Сучжоу, Цзянсу',
    history: 'Предыдущие версии',
    earlier: 'Показать более ранние версии',
    unavailable: 'Не удалось загрузить маршрут. Обновите страницу и повторите попытку.',
    historyError: 'Не удалось загрузить ранние версии. Попробуйте позже.',
    version: 'Версия',
    day: 'День',
    fixed: 'Фикс.',
    empty: 'На этот день пока нет запланированных точек.',
    changes: 'Предлагаемые изменения',
    review: 'Просмотреть изменения',
    accept: 'Подтвердить и сохранить',
    decline: 'Отклонить',
    cancel: 'Назад',
    marked: 'Изменяет добавленную вами точку',
    restored: 'Возвращает удалённую точку',
    timeCleared: 'Снимает запланированное время',
    pending: 'Проверяем, сохранено ли ваше решение.',
    check: 'Проверить статус',
    saved: 'Ваше решение сохранено.',
    refused: 'Изменения не сохранены. Обновите страницу, чтобы увидеть актуальный план.',
    stale: 'Маршрут обновился. Обновите и проверьте его перед подтверждением.',
    accountTrip: 'Текущая поездка',
    closed: 'Для этого аккаунта пока недоступны правки поездки между чатами.',
    changeError: 'Не удалось загрузить предложения по поездке. Обновите страницу.',
    invalid: 'Не все изменения можно показать в веб-версии. Проверьте их в приложении.',
    storage: 'Браузер не смог сохранить запись действия. Запрос не отправлен.',
    suggestion: 'Предложение',
    reviewing: 'Проверьте каждое изменение перед сохранением.',
    declined: 'Предложение отклонено.',
    loadLatest: 'Откройте диалог, чтобы увидеть его маршрут.',
    before: 'Было',
    after: 'Предложено',
  },
  de: {
    loading: 'Reiseplan wird geladen…',
    refresh: 'Aktualisieren',
    current: 'Reiseplan aus diesem Chat',
    noTrip: 'Sag Lio, wohin du reist, wie viele Tage du hast und was du erleben möchtest. Deine Tagespläne erscheinen hier nach dem Speichern.',
    landscape: 'Suzhou, Jiangsu',
    history: 'Frühere Versionen',
    earlier: 'Frühere Versionen anzeigen',
    unavailable: 'Reiseplan konnte nicht geladen werden. Bitte aktualisieren.',
    historyError: 'Frühere Versionen konnten nicht geladen werden. Bitte später erneut versuchen.',
    version: 'Version',
    day: 'Tag',
    fixed: 'Fix',
    empty: 'Für diesen Tag sind noch keine Stopps geplant.',
    changes: 'Vorgeschlagene Änderungen',
    review: 'Änderungen prüfen',
    accept: 'Bestätigen und speichern',
    decline: 'Vorschlag ablehnen',
    cancel: 'Zurück',
    marked: 'Ändert einen von dir gesetzten Stopp',
    restored: 'Stellt einen entfernten Stopp wieder her',
    timeCleared: 'Entfernt die geplante Uhrzeit',
    pending: 'Wir prüfen, ob deine Entscheidung gespeichert wurde.',
    check: 'Status prüfen',
    saved: 'Deine Entscheidung wurde gespeichert.',
    refused: 'Nichts wurde gespeichert. Aktualisiere für den neuesten Plan.',
    stale: 'Der Reiseplan wurde geändert. Bitte aktualisieren und erneut prüfen.',
    accountTrip: 'Deine aktuelle Reise',
    closed: 'Dieses Konto unterstützt noch keine chatübergreifenden Änderungen.',
    changeError: 'Vorschläge konnten nicht geladen werden. Bitte aktualisieren.',
    invalid: 'Nicht alle Änderungen können im Web angezeigt werden. Bitte in der App prüfen.',
    storage: 'Dein Browser konnte diese Aktion nicht speichern. Nichts wurde gesendet.',
    suggestion: 'Änderungsvorschlag',
    reviewing: 'Prüfe jede Änderung vor dem Speichern.',
    declined: 'Vorschlag abgelehnt.',
    loadLatest: 'Öffne die Unterhaltung, um den Reiseplan anzuzeigen.',
    before: 'Vorher',
    after: 'Vorgeschlagen',
  },
};

export const JOURNEY_SUPPORTED_LOCALES = Object.freeze(['en', 'zh', 'ja', 'ko', 'fr', 'es', 'ru', 'de']);

const kinds = {
  add_item: { en: 'Add stop', zh: '增加地点', ja: 'スポットを追加', ko: '장소 추가', fr: 'Ajouter une étape', es: 'Añadir parada', ru: 'Добавить точку', de: 'Stopp hinzufügen' },
  remove_item: { en: 'Remove stop', zh: '删除地点', ja: 'スポットを削除', ko: '장소 삭제', fr: 'Supprimer une étape', es: 'Eliminar parada', ru: 'Удалить точку', de: 'Stopp entfernen' },
  move_item: { en: 'Move stop', zh: '移动地点', ja: 'スポットを移動', ko: '장소 이동', fr: 'Déplacer une étape', es: 'Mover parada', ru: 'Переместить точку', de: 'Stopp verschieben' },
  replace_item: { en: 'Replace stop', zh: '替换地点', ja: 'スポットを置換', ko: '장소 교체', fr: 'Remplacer une étape', es: 'Reemplazar parada', ru: 'Заменить точку', de: 'Stopp ersetzen' },
  set_time: { en: 'Change time', zh: '更改时间', ja: '時刻を変更', ko: '시간 변경', fr: 'Changer l’horaire', es: 'Cambiar hora', ru: 'Изменить время', de: 'Zeit ändern' },
  reorder_day: { en: 'Reorder stops', zh: '调整顺序', ja: '順序を変更', ko: '순서 변경', fr: 'Réorganiser', es: 'Reordenar paradas', ru: 'Изменить порядок', de: 'Reihenfolge ändern' },
  add_day: { en: 'Add day', zh: '增加一天', ja: '日程を追加', ko: '일차 추가', fr: 'Ajouter un jour', es: 'Añadir día', ru: 'Добавить день', de: 'Tag hinzufügen' },
  remove_day: { en: 'Remove day', zh: '移除一天', ja: '日程を削除', ko: '일차 삭제', fr: 'Supprimer un jour', es: 'Eliminar día', ru: 'Удалить день', de: 'Tag entfernen' },
  set_dates: { en: 'Change dates', zh: '更改日期', ja: '日付を変更', ko: '날짜 변경', fr: 'Changer les dates', es: 'Cambiar fechas', ru: 'Изменить даты', de: 'Daten ändern' },
  rename_trip: { en: 'Rename itinerary', zh: '更改行程名', ja: '旅程名を変更', ko: '일정 이름 변경', fr: 'Renommer l’itinéraire', es: 'Renombrar itinerario', ru: 'Переименовать маршрут', de: 'Reiseplan umbenennen' },
};

const unconfirmedPrefix = {
  en: 'Unconfirmed place · ',
  zh: '待核实地点 · ',
  ja: '未確認スポット · ',
  ko: '미확인 장소 · ',
  fr: 'Lieu à confirmer · ',
  es: 'Lugar sin confirmar · ',
  ru: 'Неподтверждённое место · ',
  de: 'Unbestätigter Ort · ',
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

// All 8 planner locales (en/zh/ja/ko/fr/es/ru/de) are supported natively; others safely fall back to en.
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
    const prefix = suggested ? (unconfirmedPrefix[resolved] || unconfirmedPrefix.en) : '';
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

export function formatDayLabel(n, lang) {
  const resolved = resolveLang(lang);
  if (resolved === 'zh') return '第' + n + '天';
  if (resolved === 'ja') return n + '日目';
  if (resolved === 'ko') return n + '일차';
  return labels[resolved].day + ' ' + n;
}

function dayLabel(n, lang) {
  return formatDayLabel(n, lang);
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
  let title = kinds[diff.kind][resolved] || kinds[diff.kind].en;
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
