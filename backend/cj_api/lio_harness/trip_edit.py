"""What a trip_edit turn may say (#2644). Pure.

The model decides which change to propose; it does not report it. "I've moved the Great Wall to day 3" after a call that
only made a proposal would tell the traveler their trip changed, and no list of verbs catches every way of writing that
(#3353 review P1). So the answer of this route is written by code from what edit_trip returned, and the model's own words
are shown only when they are one short question back to the traveler and nothing else.
"""
from .intents import EDIT_TRIP, TRIP_EDIT

# What edit_trip tells the model (lio_harness_trip.edit_trip), and what `settle` reads back.
EDIT_TARGET = 'trip:edit'
PROPOSED = '已生成修改建议，等旅客在 App 里确认；还没有改行程，不能说已经改好。'
PROPOSED_REPLACING = ('已生成整体重排修改建议，会替换或删掉以下旅客已确认的安排，等旅客在 App 里确认一次；'
                      '还没有改行程，不能说已经改好。')
_MORE_PREFIX = '另外还有 '
_MORE_SUFFIX = ' 项。'
MAX_LISTED_ITEMS = 20
ACCEPTED = '这次的修改建议旅客已经在 App 里确认过。不要再提交一次。'
UNKNOWN = '提交结果未知，不要重发，也不要说已经改好。'
NOT_SAVED = '没有生成修改建议，行程没有变。'
UNAVAILABLE = '现在不能生成修改建议，行程没有变。告诉旅客可以在 App 的行程页里自己改。'

# What the traveler reads, keyed by 8 canonical locales (`zh`, `en`, `fr`, `ja`, `ru`, `es`, `ko`, `de`).
REPLIES_BY_LOCALE = {
    'proposed': {
        'zh': '我准备了一份行程修改建议，请在 App 的行程页里查看并确认。你确认之前，行程不会变。',
        'en': 'There is a suggested change to your trip waiting for you in the Trip tab. Your trip stays as it is until '
              'you confirm it there.',
        'fr': 'Une suggestion de modification de votre voyage vous attend dans l’onglet Voyages. Votre itinéraire '
              'reste inchangé tant que vous ne la confirmez pas.',
        'ja': '旅程の変更案を用意しました。アプリの「旅程」タブで確認して確定してください。確定するまで旅程は変わりません。',
        'ru': 'Предложение по изменению поездки ждёт вас во вкладке «Поездки». Маршрут останется прежним, пока вы не '
              'подтвердите его там.',
        'es': 'Tienes una propuesta de cambio para tu viaje en la pestaña Viajes. Tu itinerario no cambiará hasta que '
              'la confirmes allí.',
        'ko': '여행 일정 수정안을 준비했어요. 앱의 여행 탭에서 확인하고 확정해 주세요. 확정하기 전에는 일정이 바뀌지 않아요.',
        'de': 'Ein Änderungsvorschlag für Ihre Reise wartet im Tab „Reisen“. Ihre Reise bleibt unverändert, bis Sie '
              'ihn dort bestätigen.',
    },
    'accepted': {
        'zh': '这一条修改建议你之前在 App 里处理过了，请到行程页看现在的安排。',
        'en': 'You already dealt with this suggestion in the app. The Trip tab shows your trip as it is now.',
        'fr': 'Vous avez déjà traité cette suggestion dans l’app. L’onglet Voyages affiche votre itinéraire actuel.',
        'ja': 'この変更案はすでにアプリで処理済みです。現在の予定は「旅程」タブで確認できます。',
        'ru': 'Вы уже обработали это предложение в приложении. Актуальный маршрут показан во вкладке «Поездки».',
        'es': 'Ya gestionaste esta sugerencia en la app. La pestaña Viajes muestra tu itinerario actual.',
        'ko': '이 수정안은 앱에서 이미 처리하셨어요. 현재 일정은 여행 탭에서 확인할 수 있어요.',
        'de': 'Sie haben diesen Vorschlag in der App bereits bearbeitet. Der Tab „Reisen“ zeigt Ihren aktuellen Plan.',
    },
    'unknown': {
        'zh': '我不确定这份修改建议有没有提交成功。请到 App 的行程页看一下，先不用重发。',
        'en': 'I am not sure the suggested change went through. Please check the Trip tab before asking again.',
        'fr': 'Je ne suis pas sûr que la modification ait bien été envoyée. Vérifiez l’onglet Voyages avant de '
              'redemander.',
        'ja': '変更案が正常に送信されたか確認できませんでした。もう一度依頼する前にアプリの「旅程」タブを確認してください。',
        'ru': 'Не уверен, что предложение об изменении отправилось. Проверьте вкладку «Поездки», прежде чем просить '
              'снова.',
        'es': 'No estoy seguro de que la propuesta de cambio se haya enviado. Revisa la pestaña Viajes antes de '
              'volver a pedirlo.',
        'ko': '수정안이 정상적으로 전달되었는지 확실하지 않아요. 다시 요청하기 전에 여행 탭을 먼저 확인해 주세요.',
        'de': 'Ich bin nicht sicher, ob der Änderungsvorschlag angekommen ist. Bitte prüfen Sie zuerst den Tab '
              '„Reisen“, bevor Sie erneut anfragen.',
    },
    'not_proposed': {
        'zh': '这次没能生成修改建议，你的行程没有变。你可以换个说法告诉我要改哪一天的哪一项，或者在 App 的行程页里直接改。',
        'en': 'I could not prepare that change, and your trip is as it was. Tell me which day and which stop to change, '
              'or edit it directly in the Trip tab.',
        'fr': 'Je n’ai pas pu préparer cette modification et votre voyage reste inchangé. Indiquez-moi quel jour et '
              'quelle étape modifier, ou modifiez-le directement dans l’onglet Voyages.',
        'ja': '変更案を作成できなかったため、旅程は変更されていません。何日目のどの予定を変更したいか別の言い方で伝えるか、'
              '「旅程」タブから直接編集してください。',
        'ru': 'Не удалось подготовить это изменение, маршрут остался прежним. Напишите, какой день и какую остановку '
              'изменить, или отредактируйте его прямо во вкладке «Поездки».',
        'es': 'No pude preparar ese cambio y tu viaje sigue igual. Dime qué día y qué parada quieres cambiar, o '
              'edítalo directamente en la pestaña Viajes.',
        'ko': '이번에는 수정안을 만들지 못해 일정이 그대로 유지되었어요. 며칠 차의 어느 일정을 바꿀지 다시 알려주시거나 여행 탭에서 '
              '직접 수정해 주세요.',
        'de': 'Ich konnte diese Änderung nicht erstellen; Ihre Reise bleibt unverändert. Nennen Sie mir den Tag und '
              'den Programmpunkt oder bearbeiten Sie ihn direkt im Tab „Reisen“.',
    },
}

# Kept for backward compatibility: (zh, en) tuples.
REPLIES = {key: (vals['zh'], vals['en']) for key, vals in REPLIES_BY_LOCALE.items()}

_CONFLICT_HEADERS = {
    'zh': ('注意（核查发现冲突，实际可行性仍为未核实）：', '；'),
    'en': ('Note (conflict detected; real-world feasibility remains unverified): ', '; '),
    'fr': ('Remarque (conflit détecté ; la faisabilité sur place reste non vérifiée) : ', ' ; '),
    'ja': ('注意（競合が見つかりましたが、現地での実現可能性は未確認です）：', '；'),
    'ru': ('Примечание (обнаружен конфликт; реальная осуществимость не подтверждена): ', '; '),
    'es': ('Nota (se detectó un conflicto; la viabilidad real sigue sin verificarse): ', '; '),
    'ko': ('참고(일정 충돌이 감지되었으며 실제 진행 가능 여부는 아직 미확인이에요): ', '; '),
    'de': ('Hinweis (Konflikt erkannt; die tatsächliche Machbarkeit vor Ort ist noch ungeprüft): ', '; '),
}

_REPLACING_TEMPLATES = {
    'zh': ('、', '等共 {total} 项',
           '我准备了一份修改建议，会替换或删掉你已确认的安排：{listed}。'
           '请在 App 的行程页里查看并确认一次；你确认之前，行程不会变。'),
    'en': (', ', ' (and {more} more)',
           'There is a suggested change to your trip that would replace or remove stops you already '
           'confirmed: {listed}. Please review and confirm it once in the Trip tab. '
           'Your trip stays as it is until you confirm it there.'),
    'fr': (', ', ' (et {more} de plus)',
           'Une suggestion de modification remplacerait ou supprimerait des étapes déjà confirmées : {listed}. '
           'Veuillez la vérifier et la confirmer une fois dans l’onglet Voyages. '
           'Votre itinéraire reste inchangé tant que vous ne la confirmez pas.'),
    'ja': ('、', '（ほか {more} 件）',
           '確定済みの予定（{listed}）を差し替えまたは削除する変更案を用意しました。'
           'アプリの「旅程」タブで内容を確認し、一度確定してください。確定するまで旅程は変わりません。'),
    'ru': (', ', ' (и ещё {more})',
           'Подготовлено предложение по изменению маршрута, которое заменит или удалит уже подтверждённые пункты: '
           '{listed}. Проверьте и подтвердите его во вкладке «Поездки». До подтверждения маршрут не изменится.'),
    'es': (', ', ' (y {more} más)',
           'Hay una propuesta de cambio que reemplazaría o eliminaría paradas que ya confirmaste: {listed}. '
           'Revísala y confírmala una vez en la pestaña Viajes. Tu viaje no cambiará hasta que la confirmes.'),
    'ko': (', ', ' (외 {more}건)',
           '이미 확정한 일정({listed})을 바꾸거나 삭제하는 수정안을 준비했어요. '
           '앱의 여행 탭에서 한 번 확인하고 확정해 주세요. 확정하기 전에는 일정이 바뀌지 않아요.'),
    'de': (', ', ' (und {more} weitere)',
           'Es liegt ein Änderungsvorschlag vor, der bereits bestätigte Programmpunkte ersetzt oder entfernt: '
           '{listed}. Bitte prüfen und bestätigen Sie ihn einmal im Tab „Reisen“. '
           'Bis zur Bestätigung bleibt Ihre Reise unverändert.'),
}

# A closed list of how such a question starts. Anything else, however it ends, gets code's sentence: a list of the words
# a report may use cannot be complete ("I put it on day 3, anything else?").
_STARTS_ZH = ('你想', '你要', '你希望', '请问', '哪', '是哪')
_ASKS_ZH = ('哪', '几', '什么')
_STARTS_EN = ('which ', 'what ', 'when ', 'where ', 'do you want ', 'would you like ')
_STARTS_I18N = (
    'welch', 'wann ', 'wo ', 'was ', 'möchtest du ', 'möchten sie ',  # de
    'quel ', 'quelle ', 'quels ', 'quelles ', 'quand ', 'où ', 'voulez-vous ', 'souhaitez-vous ',  # fr
    '¿cuál ', '¿cual ', '¿qué ', '¿que ', '¿cuándo ', '¿dónde ', '¿quieres ',  # es
    'какой ', 'какую ', 'какие ', 'когда ', 'куда ', 'какого ', 'хотите ',  # ru
    '何日目', 'どの', 'いつ', 'どこ', 'どれ',  # ja
    '어느 ', '어떤 ', '며칠', '언제 ', '어디',  # ko
)
_CLAUSE_MARKS = ',，、:：—–'
_SELF_EN = frozenset({'i', 'we', 'me', 'us'})
# And inside one that starts so, none of these.
_REPORTS_ZH = ('了', '已', '好', '完成', '搞定', '现在是', '✅', '✓')
_REPORTS_EN = frozenset({'done', 've', 'has', 'have', 'had', 'been', 'now', 'moved', 'changed', 'updated', 'swapped',
                         'replaced', 'added', 'removed', 'saved', 'set', 'all'})
_SENTENCE_ENDS = '.!?。！？\n;；'


def _resolve_locale(request):
    from ..i18n_locales import SUPPORTED_LOCALES, normalize_locale
    if request.locale:
        return normalize_locale(request.locale, enabled=SUPPORTED_LOCALES)
    if any('\u4e00' <= letter <= '\u9fff' for letter in (request.text or '')):
        return 'zh'
    return 'en'


def _only_a_question(words):
    if not 1 < len(words) <= 160 or words[-1] not in '?？' or any(mark in words[:-1] for mark in _SENTENCE_ENDS):
        return False
    if any(mark in words for mark in _CLAUSE_MARKS):
        return False
    folded = words.casefold()
    latin = ''.join(letter if letter.isascii() and letter.isalpha() else ' ' for letter in folded).split()
    if _REPORTS_EN.intersection(latin) or _SELF_EN.intersection(latin) or any(mark in words for mark in (*_REPORTS_ZH, '我')):
        return False
    if words.startswith(_STARTS_ZH):
        return any(mark in words for mark in _ASKS_ZH)
    return folded.startswith(_STARTS_EN) or folded.startswith(_STARTS_I18N)


def proposed_replacing(names):
    """Code-written tool result for a pending proposal that would replace or remove traveler-confirmed stops."""
    shown = tuple(names[:MAX_LISTED_ITEMS])
    lines = [PROPOSED_REPLACING, *(f'- {name}' for name in shown)]
    rest = len(names) - len(shown)
    if rest > 0:
        lines.append(f'{_MORE_PREFIX}{rest}{_MORE_SUFFIX}')
    return '\n'.join(lines)


def _replacing_items(calls):
    for call in calls:
        if call.get('kind') != 'tool' or call.get('name') != EDIT_TRIP or call.get('withheld'):
            continue
        content = call.get('content', '')
        if not content.startswith(PROPOSED_REPLACING + '\n'):
            continue
        lines = content.split('\n')[1:]
        names = tuple(line[2:] for line in lines if line.startswith('- ') and line[2:])
        more = 0
        for line in lines:
            if line.startswith(_MORE_PREFIX) and line.endswith(_MORE_SUFFIX):
                digits = line[len(_MORE_PREFIX):-len(_MORE_SUFFIX)]
                if digits.isdigit():
                    more = int(digits)
        if names:
            return names, more
    return None


def _conflict_lines(calls):
    """Extract deterministic feasibility conflict warnings appended to PROPOSED or PROPOSED_REPLACING."""
    lines = []
    for call in calls:
        if call.get('kind') != 'tool' or call.get('name') != EDIT_TRIP or call.get('withheld'):
            continue
        content = call.get('content', '')
        if not (content.startswith(PROPOSED + '\n') or content.startswith(PROPOSED_REPLACING + '\n')):
            continue
        for raw in content.split('\n')[1:]:
            if raw.startswith('! ') and raw[2:].strip():
                line = raw[2:].strip()
                if line not in lines:
                    lines.append(line)
    return tuple(lines[:4])


def _with_conflicts(base, calls, locale):
    conflicts = _conflict_lines(calls)
    if not conflicts:
        return base
    lang = 'zh' if locale is True else ('en' if locale is False else locale)
    header, sep = _CONFLICT_HEADERS.get(lang, _CONFLICT_HEADERS['en'])
    return base + '\n' + header + sep.join(conflicts)


def outcome(calls):
    """The strongest thing the turn's edit_trip calls came to: a proposal that may exist outranks a later refusal."""
    seen = {call['content'] for call in calls
            if call.get('kind') == 'tool' and call.get('name') == EDIT_TRIP and not call.get('withheld')}
    if (PROPOSED in seen
            or any(content.startswith(PROPOSED + '\n') for content in seen)
            or any(content.startswith(PROPOSED_REPLACING + '\n') for content in seen)):
        return 'proposed'
    if ACCEPTED in seen:
        return 'accepted'
    if UNKNOWN in seen:
        return 'unknown'
    return 'not_proposed'


def settle(text, calls, request):
    """The text of a trip_edit turn: code's sentence for what happened, or the model's one clarifying question."""
    came_to = outcome(calls)
    asked = any(call.get('kind') == 'tool' and call.get('name') == EDIT_TRIP for call in calls)
    lang = _resolve_locale(request)
    if came_to == 'proposed':
        replacing = _replacing_items(calls)
        if replacing is not None:
            names, more = replacing
            joiner, more_tpl, body_tpl = _REPLACING_TEMPLATES.get(lang, _REPLACING_TEMPLATES['en'])
            suffix = more_tpl.format(more=more, total=len(names) + more) if more else ''
            listed = joiner.join(names) + suffix
            base = body_tpl.format(listed=listed)
            return _with_conflicts(base, calls, lang)
    words = text.strip()
    if came_to == 'not_proposed' and not asked and _only_a_question(words):
        return words
    base = REPLIES_BY_LOCALE[came_to].get(lang, REPLIES_BY_LOCALE[came_to]['en'])
    if came_to == 'proposed':
        return _with_conflicts(base, calls, lang)
    return base


def applies(route):
    return route.intent is TRIP_EDIT
