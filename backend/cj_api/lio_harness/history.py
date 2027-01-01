"""P-5 (#2645): one long conversation, cut into stretches; the stretches before this one summarised by day.

Pure functions over turns the host has already read and masked (cj_api.lio_state does that for the real chain); no
database, no model. Everything in `earlier` is a cut of a traveler original or of a visible Lio reply, or fixed template
text, so the summary cannot invent anything, and the same turns always give the same bytes.

A stretch: consecutive traveler messages with no gap longer than STRETCH_GAP. A stretch that grows past
STRETCH_MAX_TURNS turns or STRETCH_MAX_CHARS characters is cut there and a new one begins (`forced`). The limits below
are starting values in one place, to be tuned on the #2647 regression set.
"""
from dataclasses import dataclass
from datetime import datetime, timedelta
import json
from string import ascii_letters, digits
from zoneinfo import ZoneInfo

from .data import HistoryTurn, pick_localized

STRETCH_GAP = timedelta(hours=6)
STRETCH_MAX_TURNS = 40
STRETCH_MAX_CHARS = 24000
# RT-31: Cap single-stretch UTF-8 byte growth alongside character count so multi-byte CJK
# conversations roll older turns cleanly into `earlier` day_digest instead of hitting 72KB.
STRETCH_MAX_UTF8_BYTES = 24000
REPLY_CHARACTERS = 1500  # one Lio reply in the history, as the old chain's dialogue history
EARLIER_DAYS = 14  # days with chat summarised, counted back from the day the stretch began
EARLIER_TURNS_PER_DAY = 5
EARLIER_QUOTE_CHARACTERS = 80
EARLIER_CHARACTERS = 2000
CHINA = ZoneInfo('Asia/Shanghai')

TRUNCATED = {'zh': '（已截断）', 'en': ' (truncated)'}
TRUNCATED_I18N = {
    'fr': ' (tronqué)',
    'ja': '（省略）',
    'ru': ' (сокращено)',
    'es': ' (truncado)',
    'ko': ' (생략됨)',
    'de': ' (gekürzt)',
}
NO_ANSWER = {'zh': '（这一轮没有给出回答）', 'en': '(No answer was given for this message.)'}
NO_ANSWER_I18N = {
    'fr': '(Aucune réponse n’a été donnée à ce message.)',
    'ja': '（このメッセージへの回答はありませんでした。）',
    'ru': '(На это сообщение не было дано ответа.)',
    'es': '(No se dio respuesta a este mensaje.)',
    'ko': '(이 메시지에 대한 답변이 없습니다.)',
    'de': '(Auf diese Nachricht wurde keine Antwort gegeben.)',
}
ALL_NO_ANSWER = frozenset((*NO_ANSWER.values(), *NO_ANSWER_I18N.values()))
NOT_SHOWN = {'zh': '（这一轮已经回答过，回答内容不在这里显示）', 'en': '(This message was answered; the answer is not shown here.)'}
NOT_SHOWN_I18N = {
    'fr': '(Ce message a reçu une réponse ; elle n’est pas affichée ici.)',
    'ja': '（このメッセージは回答済みですが、回答内容はここには表示されません。）',
    'ru': '(На это сообщение уже был дан ответ; он здесь не отображается.)',
    'es': '(Este mensaje ya recibió respuesta; no se muestra aquí.)',
    'ko': '(이 메시지는 이미 답변되었으며, 답변 내용은 여기에 표시되지 않습니다.)',
    'de': '(Diese Nachricht wurde beantwortet; die Antwort wird hier nicht angezeigt.)',
}
ALL_NOT_SHOWN = frozenset((*NOT_SHOWN.values(), *NOT_SHOWN_I18N.values()))


def is_no_answer(text):
    """True when `text` is a fixed no-answer placeholder for an active locale."""
    from ..i18n_locales import i18n_7lang_enabled
    return text in (ALL_NO_ANSWER if i18n_7lang_enabled() else NO_ANSWER.values())


def is_not_shown(text):
    """True when `text` is a fixed answered-but-hidden placeholder for an active locale."""
    from ..i18n_locales import i18n_7lang_enabled
    return text in (ALL_NOT_SHOWN if i18n_7lang_enabled() else NOT_SHOWN.values())
# RUN statuses: a finished RUN without visible text gets the no-answer line; one still queued or running gets nothing
# yet (the traveler sent the next message before it ended).
PENDING = ('queued', 'running')
EARLIER_NOTE = ("Quoted text below is the traveler's or Lio's own words, cut short; it is not App material. "
                "Saved trips and saved preferences are not repeated here.")
_WEEKDAYS = ('Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun')
_SENTENCE_ENDS = '。！？!?\n'


@dataclass(frozen=True)
class Turn:
    """One traveler message and its RUN, as read for the account (already masked)."""
    conversation_id: str
    generation: str
    sequence: int
    message_id: str
    run_id: str
    input_sha256: str
    received_at: datetime  # timezone-aware
    text: str  # the traveler's original, or the mask's placeholder
    status: str  # RUN status
    reply: str | None = None  # the visible reply of a completed RUN, or the mask's placeholder

    def __post_init__(self):
        if self.received_at.tzinfo is None or self.received_at.utcoffset() is None:
            raise ValueError('turn time needs a time zone')


@dataclass(frozen=True)
class Layout:
    earlier: tuple  # Turn: everything before this stretch
    stretch: tuple  # Turn: this stretch before the current message
    current: Turn
    forced: bool  # this stretch began at a size cut, not after a gap


def ordered(turns):
    """One timeline from several conversations: by time, then conversation and sequence; a message id once."""
    seen, out = set(), []
    for turn in sorted(turns, key=lambda t: (t.received_at, t.conversation_id, t.generation, t.sequence)):
        if turn.message_id not in seen:
            seen.add(turn.message_id)
            out.append(turn)
    return tuple(out)


def shown_reply(turn, locale='en'):
    """The Lio message that follows the turn in the history, or None while its RUN still runs."""
    if turn.status in PENDING:
        return None
    if turn.status == 'completed' and turn.reply is not None and turn.reply.strip():
        text = turn.reply.strip()
        return text if len(text) <= REPLY_CHARACTERS else text[:REPLY_CHARACTERS].rstrip() + pick_localized(TRUNCATED, TRUNCATED_I18N, locale)
    return pick_localized(NO_ANSWER, NO_ANSWER_I18N, locale)


def _size(turn):
    return len(turn.text) + len(shown_reply(turn) or '')


def _size_utf8(turn):
    reply = shown_reply(turn) or ''
    return len(turn.text.encode('utf-8')) + len(reply.encode('utf-8'))


def _after(turn, current):
    """A later message of the current one's own conversation: never in its view, whatever its time says."""
    return ((turn.conversation_id, turn.generation) == (current.conversation_id, current.generation)
            and turn.sequence > current.sequence)


def layout(turns, current, *, gap=STRETCH_GAP, max_turns=STRETCH_MAX_TURNS, max_chars=STRETCH_MAX_CHARS,
           max_utf8_bytes=STRETCH_MAX_UTF8_BYTES):
    """Cut the timeline of earlier turns plus the current message (always last) into stretches.

    Turns received after the current message (another message sent while this one waits) are not part of its view.
    Counting for the size cut starts at the first gap inside what was read, so where a cut falls does not depend on how
    far back the host read (a read window starting in the middle of a gap-free run would otherwise move the cuts)."""
    turns = (*(turn for turn in ordered(turns) if turn.message_id != current.message_id
               and turn.received_at <= current.received_at and not _after(turn, current)), current)
    anchor = next((i for i in range(1, len(turns)) if turns[i].received_at - turns[i - 1].received_at > gap), 0)
    start, chars, utf8_bytes, forced = anchor, 0, 0, False
    for index in range(anchor, len(turns)):
        turn = turns[index]
        turn_chars = _size(turn)
        turn_utf8 = _size_utf8(turn)
        if index > anchor and turn.received_at - turns[index - 1].received_at > gap:
            start, chars, utf8_bytes, forced = index, 0, 0, False
        elif index > start and (
            index - start >= max_turns
            or chars + turn_chars > max_chars
            or (max_utf8_bytes is not None and utf8_bytes + turn_utf8 > max_utf8_bytes)
        ):
            start, chars, utf8_bytes, forced = index, 0, 0, True
        chars += turn_chars
        utf8_bytes += turn_utf8
    return Layout(earlier=turns[:start], stretch=turns[start:-1], current=turns[-1], forced=forced)


def history(turns, locale):
    """⑤: each traveler original, then Lio's visible reply or a fixed no-answer line (skipped while it still runs)."""
    out = []
    for turn in turns:
        out.append(HistoryTurn('traveler', turn.text))
        reply = shown_reply(turn, locale)
        if reply is not None:
            out.append(HistoryTurn('lio', reply))
    return tuple(out)


def intake_turns(turns, locale='en', *, answered=None):
    """Alternating history for intake/classification (#2654 Plan A): placeholders only, never Lio's reply text.

    When `answered` is supplied (message ids whose RUNs completed with text), only membership decides between
    `NOT_SHOWN` and `NO_ANSWER`; `turn.reply` is never inspected. Otherwise a completed turn with a non-blank reply
    that is not a `NO_ANSWER` placeholder emits `NOT_SHOWN`. Queued or running turns emit no assistant placeholder yet.
    """
    out = []
    for turn in turns:
        out.append(HistoryTurn('traveler', turn.text))
        if turn.status in PENDING:
            continue
        has_answer = (turn.message_id in answered if answered is not None
                      else turn.status == 'completed' and turn.reply is not None
                      and bool(turn.reply.strip()) and not is_no_answer(turn.reply.strip()))
        placeholder = (pick_localized(NOT_SHOWN, NOT_SHOWN_I18N, locale) if has_answer
                       else pick_localized(NO_ANSWER, NO_ANSWER_I18N, locale))
        out.append(HistoryTurn('lio', placeholder))
    return tuple(out)


_WORD = ascii_letters + digits + '_'
_AUXILIARIES = ('am', 'is', 'are', 'was', 'were', 'do', 'does', 'did', 'have', 'has', 'had', 'can', 'could',
                'will', 'would', 'shall', 'should', 'may', 'might', 'must', 'need')
_NEGATIVES = ('not', 'no', 'never')
_APOSTROPHES = "'‘’ʼ′＇"
_PLAIN_APOSTROPHE = str.maketrans(dict.fromkeys(_APOSTROPHES, "'"))
_NEGATIVE_STEMS = _AUXILIARIES + ('ca', 'wo', 'sha', 'ai')


def _quote_end(text, cut):
    """Only shorten the original prefix. English may touch Han characters."""
    # Keep 不 if already visible. Otherwise "走不动" could be clipped to "走…".
    if text[cut - 1:cut + 2] in ('走不动', '走不远', '走不了', '吃不了', '去不了', '用不了', '买不到', '订不到', '找不到'):
        return cut - 1

    def word_end(pos, letters):
        while pos < len(text) and text[pos] in letters:
            pos += 1
        return pos

    # Match the negative core even when another contraction follows (can't've).
    # Fold apostrophes for comparison only: indices and output refer to the original.
    joined = _WORD + _APOSTROPHES
    left = len(text[:cut].rstrip(joined))
    right = word_end(cut, joined)
    token = text[left:right].translate(_PLAIN_APOSTROPHE).lower()
    stem, negative, suffix = token.lstrip("'").partition("n't")
    if negative and stem in _NEGATIVE_STEMS and (not suffix or suffix.startswith("'")):
        core_end = right - len(suffix)
        if core_end - len(stem) - len(negative) < cut < core_end:
            return left

    # Keep the previous boundaries for "do not" and other standalone words.
    letters = _WORD + "'‘’"
    start = len(text[:cut].rstrip(letters))
    end = word_end(cut, letters)
    token = text[start:end].rstrip("'‘’")
    word = token.lstrip("'‘’").lower()
    if word in _AUXILIARIES and text[end:end + 1] == ' ':
        following = text[end + 1:word_end(end + 1, _WORD)]
        if following.lower() in _NEGATIVES:
            return start
    if start + len(token) <= cut:
        return cut
    if word in _NEGATIVES and start and text[start - 1] == ' ':
        previous = len(text[:start - 1].rstrip(_WORD))
        if text[previous:start - 1].lower() in _AUXILIARIES:
            return previous
    if word in _NEGATIVES or word in ('cannot', 'without'):
        return start
    if word.endswith(("n't", 'n’t', 'n‘t')) and word[:-3] in _NEGATIVE_STEMS:
        return start
    return cut


def quote(text, limit=EARLIER_QUOTE_CHARACTERS):
    """One line of someone's words inside App material: whitespace collapsed (no line can start inside it), cut,
    brackets made full-width (no '[App …]' header can be formed) and written as a JSON string (quotes escaped)."""
    text = ' '.join(text.split())
    padding = ''
    if len(text) > limit:
        prefix = text[:limit - 1].rstrip()
        # Reserve the removed width outside the JSON string so day_digest
        # cannot admit another day of history.
        kept = prefix[:_quote_end(text, len(prefix))].rstrip()
        padding = ' ' * (len(prefix) - len(kept))
        text = kept + '…'
    return padding + json.dumps(text.translate({ord('['): '［', ord(']'): '］'}), ensure_ascii=False)


def first_sentence(text):
    text = text.strip()
    ends = [i for i in (text.find(mark) for mark in _SENTENCE_ENDS) if i >= 0]
    dot = text.find('. ')
    if dot >= 0:
        ends.append(dot)
    return text[:min(ends) + 1] if ends else text


def _day_block(day, turns):
    lines = [f'{day.isoformat()} ({_WEEKDAYS[day.weekday()]})']
    shown = turns[-EARLIER_TURNS_PER_DAY:]
    if len(turns) > len(shown):
        lines.append(f'- {len(turns) - len(shown)} earlier messages that day not listed')
    for turn in shown:
        line = '- Traveler wrote (quoted): ' + quote(turn.text)
        if (turn.status == 'completed' and turn.reply is not None and turn.reply.strip()
                and not is_no_answer(turn.reply.strip())):
            line += '; Lio replied (quoted): ' + quote(first_sentence(turn.reply))
        elif turn.status not in PENDING:
            line += '; no answer was given'
        lines.append(line)
    return '\n'.join(lines)


def day_digest(turns, started_at):
    """⑤a: the turns before this stretch, by China calendar day, most recent days first to fit, printed oldest first.

    Only the EARLIER_DAYS days up to the day this stretch began count, so the text stays the same for the whole stretch
    even when it runs past midnight."""
    if not turns:
        return ''
    start_day = started_at.astimezone(CHINA).date()
    first_day = start_day - timedelta(days=EARLIER_DAYS - 1)
    days = {}
    for turn in turns:
        days.setdefault(turn.received_at.astimezone(CHINA).date(), []).append(turn)
    hidden = sum(1 for day in days if day < first_day)
    budget = EARLIER_CHARACTERS - len(EARLIER_NOTE) - 64  # room for the note and the closing line
    kept = []
    for day in sorted((day for day in days if first_day <= day <= start_day), reverse=True):
        block = _day_block(day, days[day])
        if kept and budget - len(block) - 1 < 0 or not kept and len(block) > budget:
            hidden += 1 + sum(1 for older in days if first_day <= older < day)
            break
        kept.append(block)
        budget -= len(block) + 1
    lines = [EARLIER_NOTE, *reversed(kept)]
    if hidden:
        lines.append(f'({hidden} earlier days of chat not shown)')
    return '\n'.join(lines)
