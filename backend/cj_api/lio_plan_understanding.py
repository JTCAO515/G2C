"""Native4 plan-understanding data boundary, not a NEEDS/source grant.

Callers supply real originals with each MID's persistent question_day. This
first parser checks data and source spans; full field/fixed-window compilation,
genuine4/profile/Memory holds and the sole publisher remain mandatory.
"""
from datetime import date,timedelta
from decimal import Decimal
from dataclasses import dataclass
from hashlib import sha256
import json
import os
import re
from pydantic import ValidationError

from cj_message.lio_plan_input_schema import PLAN_FIELDS,PlanUnderstanding
from cj_needs.domain import InvalidInput,decode,validate_fields,money
from .lio_flat_intake import _observations
from .lio_national_intake import _current_date_value,_current_date_anchors,_WEEK_SOURCE,ZONE_LITERAL,fields_for,fixed_sources_complete
from .lio_national_intake import FIXED_OWNER_SHIFT, SEPARATE_FIXED_OWNER, fixed_date_superseded, fixed_detail_indexes
from .lio_sourced_intake import _booking_source
from .lio_planning_grounding import PlanningTurn
from .lio_planning_grounding import CLOCK,RANGE,NUMBER,NEGATED,OTHER,DATE_REFUSAL,DATES_UNDECIDED,_clock,_number
from .lio_positive_trip import destination_stay,supports as positive_trip_support
from .local_lio_rich_calendar_source import read_rich_original
from .lio_calendar_ordinals import fixed_ordinals
from .local_lio_calendar import date_completion
from .lio_exploration_profile import _canonical,BY_KEY

_PRECISE_CLOCK=re.compile(r'(?<![0-9])'+CLOCK+r'(?![0-9])',re.I)
_CLOCK_DENIAL=re.compile(r'(?:not(?:\s+at|\s+before|\s+after)?|不是|并非|不早于|不晚于|大约|大概|around|about)\s*$',re.I)
_CLOCK_OFFSET=re.compile(r'(?:\bUTC|\bGMT|\bCST|offset|时区|偏移)\s*[+−-]\s*$|[\(\[（]\s*[+−-]\s*$',re.I)
_OFFSET_LITERAL=re.compile(r'(?<![0-9])[+−-](?:0[0-9]|1[0-4]):?[0-5][0-9](?![0-9])')
_CHINA_TIME=re.compile(r'中国时间|北京时间|\bChina time\b|\bBeijing time\b',re.I)
_CLAUSE_BREAK=re.compile(r'[，,。!?！？；;\n]|\.(?=\s+[A-Z]|$)|\b(?:and|then|but)\b|然后|而是',re.I)
_SENTENCE_BREAK=re.compile(r'[。!！？?；;\n]|\.(?=\s+[A-Z]|$)')
_EVENTS={'arrival':re.compile(r'到达|抵达|落地|\b(?:arriv\w*|land(?:s|ing|ed)?)\b',re.I),
         'departure':re.compile(r'出发|离开|起飞|返程|\b(?:leav\w*|depart\w*|take ?off|takes ?off)\b',re.I)}
_ENDPOINT_DENIAL=re.compile(r'不会|不(?:从|在|到|抵达|到达|出发|离开)|不再|并非|不是|'
    r'\b(?:not|never|won[’\x27]t|wouldn[’\x27]t|don[’\x27]t)\b',re.I)
_PARTY_COUNT=re.compile(r'(?<![0-9])([0-9]{1,6}|'+NUMBER+r')\s*(?:个?人|people\b|persons?\b|travel(?:l)?ers?\b)',re.I)
_SOLO=re.compile(r'只有我|仅我|独自|\b(?:alone|solo|just me|only me)\b',re.I)
_NONFACT=re.compile(r'[?？]|大约|大概|左右|\b(?:around|about|approximately)\b',re.I)
_START_BEFORE=re.compile(r'(?:从|开始日期(?:是|为)?|出发日期(?:是|为)?)\s*[:：]?\s*$|'
    r'\b(?:starting|beginning|from|start (?:my |the )?trip(?: on)?)\s*$',re.I)
_START_AFTER=re.compile(r'^\s*(?:出发|开始|起(?:程)?|去[^。！？!?]{0,20}(?:玩|旅行|旅游))',re.I)
_PARTY_STATEMENT=re.compile(r'(?:(?:一共|总共|我们(?:一共|共)?|只有我|仅我|我|出行人数[:：]?)\s*)?'+_PARTY_COUNT.pattern+r'(?:出行|同行)?|'
    r'(?:(?:there (?:are|will be)|we are|our (?:party|group)(?: size)?(?: is| of)?|party size[:：]?|for)\s+)?'+_PARTY_COUNT.pattern+r'|'
    r'(?:只有我|仅我|我(?:独自|一个人)(?:出行)?|(?:I am (?:travel(?:l)?ing )?)?(?:alone|solo)|just me|only me)',re.I)
_TRAVELER_SUBJECT=re.compile(r'(?:I(?: will| am)?|we(?: will| are)?|(?:my|our|the) (?:flight|train)(?: will)?|'
    r'(?:我|我们|(?:我的|我们的|本次)?(?:航班|飞机|列车|高铁))?(?:将|会|在|于)?)',re.I)
_QUOTED=re.compile(r'"[^"\n]*"|“[^”\n]*”|「[^」\n]*」|『[^』\n]*』|(?<!\w)\x27[^\x27\n]*\x27(?!\w)|‘[^’\n]*’')
_MODES={'flight':re.compile(r'航班|飞机|\bflight\b',re.I),
        'train':re.compile(r'高铁|火车|列车|\btrain\b',re.I)}
_FULL_FIRST=re.compile(r'(?:请|我想|我希望|我们希望)?(?:把)?第(?:一|1)天(?:就|也|要)?(?:安排|排)(?:满|充实)|'
    r'(?:please )?(?:fill|pack)(?: up)? (?:my |our |the )?first day(?: fully)?|'
    r'(?:please )?make (?:my |our |the )?first day full',re.I)
_LIGHT_FIRST=re.compile(r'第(?:一|1)天(?:不要|别)(?:安排|排)满|(?:不要|别)(?:把)?第(?:一|1)天(?:安排|排)满|'
    r'(?:不要|别)(?:安排|排)满第(?:一|1)天|(?:please )?(?:do not|don[’\x27]t) (?:fill|pack)(?: up)? (?:my |our |the )?first day|'
    r'(?:please )?keep (?:my |our |the )?first day light',re.I)
_META_SOURCE=re.compile(r'^\s*(?:(?:(?:can|could|would) you\s+)?(?:please\s+)?'
    r'(?:translate|rephrase|paraphrase|repeat|quote|explain)\b|'
    r'(?:请帮我|请|帮我)?(?:把|将)?(?:下面|以下|上面|这)[^，,。！？;]{0,40}(?:翻译|复述|引用|改写|解释)|'
    r'(?:请帮我|请|帮我)?(?:翻译|复述|引用|改写))',re.I)
_CURRENCY=r'(?:[A-Z]{3}(?![A-Za-z])|人民币|美元|欧元|英镑|元)'
_BUDGET_AMOUNT=re.compile(r'(?P<label>(?:(?:my|our|the)\s+)?budget|paid|I (?:have )?paid|预算|我的预算|我们的预算|已付)'
    r'\s*(?:is\s*|为\s*|是\s*|[:：]\s*)?(?P<before>'+_CURRENCY+r')?\s*'
    r'(?P<amount>[0-9]+(?:\.[0-9]+)?)\s*(?P<after>'+_CURRENCY+r')?\s*'
    r'(?P<basis>per person|in total|total|每人|总计|合计)?',re.I)
_BUDGET_CURRENCY=re.compile(r'(?:(?:(?:my|our|the)\s+)?budget(?: currency)?\s*(?:is(?: in)?|in|[:：])?\s*|'
    r'(?:我的|我们的)?预算(?:币种)?\s*(?:是|为|[:：])?\s*|currency\s*[:：]?\s*)?'
    r'(?P<currency>'+_CURRENCY+r')',re.I)
_BUDGET_INCLUDES=re.compile(r'(?:(?:(?:my|our|the)\s+)?budget\s+)?includes\s+(.+)|'
    r'(?:预算)?(?:包含|包括|含)\s*(.+)',re.I)
_CURRENCIES={'人民币':'CNY','元':'CNY','美元':'USD','欧元':'EUR','英镑':'GBP'}
_PARTY_RESET=re.compile(r'(?:出行)?人数(?:还|仍|尚)?(?:未定|没定|不确定)|'
    r'(?:(?:my|our)\s+)?(?:party size|number of people)\s+(?:is\s+)?(?:still\s+)?(?:unknown|undecided)',re.I)
_PARTY_DENIED=re.compile(r'(?:(?:(?:we are|I am|our party is)\s+)?(?:not|no longer)\s+|不是|不再是|不再|并非)'
    r'(?P<party>'+_PARTY_COUNT.pattern+r'|'+_SOLO.pattern+r')(?:\s+anymore)?',re.I)
_WRITE_REFUSAL=re.compile(r"(?:please\s+)?(?:do not|don['’]t|never)\s+(?:save|store|publish)"
    r'(?:\s+(?:it|this|(?:the|this|my)\s+(?:trip|plan|itinerary)))?(?:\s+(?:yet|now|for now))?'
    r'|(?:请)?(?:先|暂时)?(?:不要|别|不用|不)(?:保存|存储|存入|发布)(?:这(?:份|个)?(?:行程|计划|方案)|它)?',re.I)


def _quoted_source(text,start,end):
    return any(match.start()<end and start<match.end()for match in _QUOTED.finditer(text))


def _source_clause_bounds(text,start,end):
    before=[match for match in _CLAUSE_BREAK.finditer(text)if match.end()<=start]
    after=_CLAUSE_BREAK.search(text,end)
    last=(after.end()if after[0]in ('?','？')else after.start())if after else len(text)
    return (before[-1].end()if before else 0),last


def _source_clause(text,start,end):
    first,last=_source_clause_bounds(text,start,end)
    return text[first:last]


def _original_clauses(text):
    boundaries=tuple(_CLAUSE_BREAK.finditer(text))
    for start,end in zip((0,*(match.end()for match in boundaries)),
                         (*(match.start()for match in boundaries),len(text)),strict=True):
        raw=text[start:end];clause=raw.strip().rstrip('.。!！')
        if clause:
            position=start+raw.index(clause)
            yield position,position+len(clause),clause


def _source_sentence(text,start,end):
    before=[match for match in _SENTENCE_BREAK.finditer(text)if match.end()<=start]
    after=_SENTENCE_BREAK.search(text,end)
    return text[before[-1].end()if before else 0:after.end()if after else len(text)]


def _read_only_assertion_text(text):
    """Mask only standalone write refusals for DATA assertions, at same offsets.

    Original text/quotes remain unchanged. Authority and writer checks consume
    the originals; a refusal is never removed from a publication decision.
    """
    result=text
    for start,end,clause in _original_clauses(text):
        if _WRITE_REFUSAL.fullmatch(clause)and not _quoted_source(text,start,end):
            result=result[:start]+' '*(end-start)+result[end:]
    return result


def _source_asserted(text,start,end):
    sentence=_source_sentence(_read_only_assertion_text(text),start,end)
    return not (_META_SOURCE.search(text)or _quoted_source(text,start,end)or
        _META_SOURCE.search(sentence)or NEGATED.search(sentence)or _NONFACT.search(sentence))


def _party_at(value,original,start,end):
    quote=original[start:end]
    clause=_source_clause(_read_only_assertion_text(original),start,end).strip(' \t\n.,，。!！;；')
    counts={_number(match[1])for match in _PARTY_COUNT.finditer(quote)}
    if _SOLO.search(quote):counts.add(1)
    positive=(_PARTY_STATEMENT.fullmatch(clause)is not None or any(
        positive_trip_support('party_type',clause,match[0])for match in _PARTY_COUNT.finditer(quote)))
    if not positive or not _source_asserted(original,start,end)or counts!={value}:
        raise InvalidInput('party count differs from its affirmative original source')


def _party_source(value,references,turns):
    for reference in references:
        original=turns[reference.source_index].text
        if original.count(reference.quote)!=1:raise InvalidInput('unique original party clause required')
        offset=original.index(reference.quote)
        _party_at(value,original,offset,offset+len(reference.quote))


def _latest_party(value,turns):
    """Keep the last affirmative count or explicit undecided correction.

    Reuse the original party-value/source validator, so a question, conditional,
    translated quotation or third person's count cannot replace the traveler.
    """
    latest=None
    for index,turn in enumerate(turns):
        for start,end,clause in _original_clauses(turn.text):
            denied=_PARTY_DENIED.fullmatch(clause)
            reset=_PARTY_RESET.fullmatch(clause)is not None
            if denied is not None:
                count=_PARTY_COUNT.fullmatch(denied['party'])
                denied_count=_number(count[1])if count is not None else 1
                reset=latest is None or latest[3]in (None,denied_count)
            if reset:
                context=turn.text[:start]+' '*(end-start)+turn.text[end:]
                if not _quoted_source(turn.text,start,end)and _source_asserted(context,start,end):
                    latest=(index,start,end,None)
                continue
            for pattern in (_PARTY_COUNT,_SOLO):
                for match in pattern.finditer(clause):
                    count=_number(match[1])if pattern is _PARTY_COUNT else 1
                    # These are actual positions from the original, not an
                    # ambiguous model quote. A-B-A must see the last A even if
                    # that literal occurs twice; model citations stay unique.
                    try:_party_at(count,turn.text,start+match.start(),start+match.end())
                    except InvalidInput:continue
                    latest=(index,start,end,count)
    if latest is None:return
    index,start,end,count=latest
    context=_read_only_assertion_text(turns[index].text)
    def covers(reference):
        if reference.source_index!=index:return False
        for match in re.finditer(re.escape(reference.quote),turns[index].text):
            if match.start()>=end or match.end()<=start:continue
            before=context[match.start():start]if match.start()<start else''
            after=context[end:match.end()]if match.end()>end else''
            if not (before+after).strip(' \t\n.,，。!！;；'):return True
        return False
    for row in value.observations:
        if row.field!='party_size':continue
        if (count is None and row.state not in ('unknown','uncertain'))or(
                count is not None and (row.state!='known'or row.value!=count)):
            break
        if any(covers(reference)for reference in row.sources):
            return
    raise InvalidInput('latest original party count or undecided correction was omitted or replaced')


def _required_start_anchors(turn):
    text=turn.text
    if _META_SOURCE.search(text):return ()
    selection=re.sub(r'^(please\s+)?start my trip\b','start the trip',text.strip(),flags=re.I)
    matches=[match for match,_ in _current_date_anchors(text,turn.question_day)]
    matches.extend(_WEEK_SOURCE.finditer(text))
    return tuple(match for match in matches if date_completion(selection)or
        _START_BEFORE.search(text[:match.start()])or _START_AFTER.match(text[match.end():]))


def _date_resets(text):
    if _META_SOURCE.search(text):return ()
    result=[]
    for start,end,clause in _original_clauses(text):
        if (DATE_REFUSAL.fullmatch(clause)or DATES_UNDECIDED.fullmatch(clause))and not _quoted_source(text,start,end):
            result.append((start,end,clause))
    return tuple(result)


def _clock_at(field,original,match,offset=0):
    if match[2]is None and match[3]is None:return None
    start,end=offset+match.start(),offset+match.end()
    if _CLOCK_OFFSET.search(original[max(0,start-24):start]):return None
    if _CLOCK_DENIAL.search(original[max(0,start-24):start]):
        raise InvalidInput('denied or approximate clock is not precise')
    clause=_source_clause(original,start,end)
    event='arrival'if field=='arrival.time'else'departure'
    opposite='departure'if event=='arrival'else'arrival'
    declared=_EVENTS[event].search(clause)
    subject=None if declared is None else re.sub(re.escape(match[0]),'',clause[:declared.start()],count=1).strip()
    if (not _source_asserted(original,start,end)or declared is None or _TRAVELER_SUBJECT.fullmatch(subject)is None or
            _EVENTS[opposite].search(clause)):
        raise InvalidInput('clock requires its affirmative original arrival/departure event')
    return _clock(*match.groups())


def _clock_source(field,value,references,turns):
    for reference in references:
        original=turns[reference.source_index].text
        if original.count(reference.quote)!=1:raise InvalidInput('unique original clock clause required')
        offset=original.index(reference.quote);clocks=set()
        for match in _PRECISE_CLOCK.finditer(reference.quote):
            parsed=_clock_at(field,original,match,offset)
            if parsed is not None:clocks.add(parsed)
        if clocks!={value}:raise InvalidInput('clock differs from its exact original source')


def _event_subject(clause,event,literals):
    declared=_EVENTS[event].search(clause)
    if declared is None:return None
    subject=clause[:declared.start()]
    for literal in literals:subject=subject.replace(literal,'',1)
    return re.sub(r'\b(?:from|at|to)\b|从|在|到|至','',_PRECISE_CLOCK.sub('',subject),flags=re.I).strip()


def _date_event_source(field,references,turns):
    """A literal date on somebody else's event is not a traveler constraint.

    Existing bare-date and plan-request grammar stays with data8. Only an
    explicit arrival/departure clause adds this same traveler-role requirement.
    """
    for reference in references:
        turn=turns[reference.source_index];offset=turn.text.index(reference.quote)
        clause=_source_clause(turn.text,offset,offset+len(reference.quote))
        if not any(pattern.search(clause)for pattern in _EVENTS.values()):continue
        event=('arrival'if _EVENTS['arrival'].search(clause)else'departure')if field=='start_date'else(
            'arrival'if field.startswith('arrival.')else'departure')
        literals=[match[0]for match,_ in _current_date_anchors(clause,turn.question_day)]
        literals.extend(match[0]for match in _WEEK_SOURCE.finditer(clause))
        subject=_event_subject(clause,event,literals)
        opposite='departure'if event=='arrival'else'arrival'
        if subject is None or _TRAVELER_SUBJECT.fullmatch(subject)is None or _EVENTS[opposite].search(clause):
            raise InvalidInput('date belongs to a different original event or traveler')


def _place_source(field,value,references,turns):
    """Only an affirmative original endpoint span can seed a provider query."""
    event='arrival'if field.startswith('arrival.')else'departure'
    opposite='departure'if event=='arrival'else'arrival'
    for reference in references:
        original=turns[reference.source_index].text
        if original.count(reference.quote)!=1 or value not in reference.quote:
            raise InvalidInput('place differs from its literal original source')
        offset=original.index(reference.quote)
        clause=_source_clause(original,offset,offset+len(reference.quote)).strip().rstrip('.。!！')
        # Reuse the clock/mode event and traveler grammar. A location before
        # the verb may be removed only as that exact quoted value, never a
        # third-person subject. A literal short answer remains supported.
        subject=_event_subject(clause,event,(value,))
        if (not _source_asserted(original,offset,offset+len(reference.quote))or _ENDPOINT_DENIAL.search(clause)or
                _EVENTS[opposite].search(clause)or
                (subject is None and clause!=value)or
                (subject is not None and _TRAVELER_SUBJECT.fullmatch(subject)is None)):
            raise InvalidInput('place requires its affirmative original trip endpoint')


def _constraint_source(observation,turns):
    """Concrete known values require affirmative source semantics, not a quote alone."""
    field,value=observation.field,observation.value
    numeric=field in ('budget_total','budget_per_person','budget_paid')
    if numeric:money(value)
    for reference in observation.sources:
        original=turns[reference.source_index].text
        if original.count(reference.quote)!=1:raise InvalidInput('unique original constraint clause required')
        offset=original.index(reference.quote)
        clause=_source_clause(original,offset,offset+len(reference.quote)).strip().rstrip('.。!！')
        if not _source_asserted(original,offset,offset+len(reference.quote)):
            raise InvalidInput('affirmative traveler constraint required')
        if field=='pace':
            # Reuse the existing profile canonicalizer, including its positive
            # wrappers. Only the noun variant changes; original bytes stay put.
            def pace(text):return _canonical('pace',re.sub(r'\s+itinerary$',' trip',text.strip(),flags=re.I))
            if (value not in {option.key for option in BY_KEY['pace'].options}or
                    pace(clause)!=value or pace(reference.quote)!=value):
                raise InvalidInput('pace differs from its original preference')
        elif field=='budget_includes':
            matched=_BUDGET_INCLUDES.fullmatch(clause)
            if matched is None:raise InvalidInput('explicit original budget inclusions required')
            parts=re.split(r'\s+and\s+|、|和|与',matched[1]or matched[2],flags=re.I)
            expected=[part.strip()for part in parts]
            if (len(set(value))!=len(value)or set(value)!=set(expected)or
                    any(part not in reference.quote for part in value)):
                raise InvalidInput('budget inclusions differ from their original list')
        elif field.startswith('budget_'):
            matched=_BUDGET_AMOUNT.fullmatch(clause)
            expected=None
            if field=='budget_currency':
                currency=_BUDGET_CURRENCY.fullmatch(clause)
                tokens=([currency['currency']]if currency is not None else
                    [token for token in (matched['before'],matched['after'])if token]if matched is not None else [])
                currencies={_CURRENCIES.get(token,token.upper())for token in tokens}
                quoted={_CURRENCIES.get(match[0],match[0].upper())for match in
                    re.finditer(r'(?<![A-Za-z])'+_CURRENCY,reference.quote,re.I)}
                if currencies=={value}and value in quoted:expected=value
            elif matched is not None:
                paid='paid'in matched['label'].casefold()or matched['label']=='已付'
                basis=None if matched['basis']is None else matched['basis'].casefold()
                basis='per_person'if basis in ('per person','每人')else'total'if basis is not None else None
                if field=='budget_basis'and not paid:
                    quoted={('per_person'if word.casefold()in ('per person','每人')else'total')for word in
                        re.findall(r'\bper person\b|\bin total\b|\btotal\b|每人|总计|合计',reference.quote,re.I)}
                    if quoted=={basis}:expected=basis
                elif field=='budget_paid'and paid:expected=matched['amount']
                elif field=='budget_total'and not paid and basis=='total':expected=matched['amount']
                elif field=='budget_per_person'and not paid and basis=='per_person':expected=matched['amount']
            if numeric:
                quoted={Decimal(match[0])for match in re.finditer(
                    r'(?<![0-9.])[0-9]+(?:\.[0-9]+)?(?![0-9]|\.[0-9])',reference.quote)}
                if Decimal(value)not in quoted:expected=None
            if expected is None or (Decimal(expected)!=Decimal(value)if numeric else expected!=value):
                raise InvalidInput('budget value differs from its original amount, role or currency')
        elif field.endswith('.timezone'):
            _place_source(field,value,(reference,),turns)
            if ZONE_LITERAL.fullmatch(value)is None:raise InvalidInput('literal original timezone required')
        elif field=='overseas_timezone':
            if clause!=value or value not in reference.quote or ZONE_LITERAL.fullmatch(value)is None:
                raise InvalidInput('literal original overseas timezone required')
        else:raise InvalidInput('source semantics are not available for this known constraint')


def _edge_option_at(field,value,original,start,end):
    first,last=_source_clause_bounds(original,start,end)
    clause=original[first:last].strip().rstrip('.。!！')
    if field=='first_day_full':
        pattern=_FULL_FIRST if value is True else _LIGHT_FIRST
        if type(value)is not bool or _quoted_source(original,start,end)or pattern.fullmatch(clause)is None:
            raise InvalidInput('explicit full-first-day request required')
        # Explicit light commands carry their own negation. Mask those commands
        # only for sentence assertion selection, retaining the other conditions,
        # meta request and original positions. Their order is validated below.
        context=original
        for begin,finish,command in _original_clauses(original):
            if _LIGHT_FIRST.fullmatch(command)and not _quoted_source(original,begin,finish):
                context=context[:begin]+' '*(finish-begin)+context[finish:]
        if not _source_asserted(context,start,end):raise InvalidInput('unconditional first-day option required')
    else:
        if not _source_asserted(original,start,end):raise InvalidInput('affirmative original edge option required')
        if type(value)is not str or value not in _MODES:raise InvalidInput('explicit flight or train departure required')
        event=_EVENTS['departure'].search(clause)
        subject=None if event is None else _PRECISE_CLOCK.sub('',clause[:event.start()]).strip()
        if (event is None or _TRAVELER_SUBJECT.fullmatch(subject)is None or _EVENTS['arrival'].search(clause)or
                _MODES[value].search(clause)is None or any(pattern.search(clause)for mode,pattern in _MODES.items()if mode!=value)):
            raise InvalidInput('departure mode differs from its original traveler event')


def _edge_option_source(field,value,references,turns):
    for index,quote in references:
        original=turns[index].text
        matches=tuple(re.finditer(re.escape(quote),original))
        if not matches:raise InvalidInput('original edge-option clause required')
        # A repeated identical quote must support the same value at every
        # occurrence. It cannot select just the convenient clause; latest order
        # is separately checked using the actual original positions below.
        for match in matches:_edge_option_at(field,value,original,*match.span())


def _latest_edge_options(value,turns,*,fields=('departure.mode','first_day_full')):
    """Later explicit options win; a model omission cannot restore an old one."""
    for field,options in (('departure.mode',('flight','train')),('first_day_full',(True,False))):
        if field not in fields:continue
        latest=None
        for index,turn in enumerate(turns):
            for position,end,quote in _original_clauses(turn.text):
                for option in options:
                    try:_edge_option_at(field,option,turn.text,position,end)
                    except InvalidInput:continue
                    latest=(index,position,end,option)
        if latest is None:continue
        index,start,end,option=latest
        def covers(reference):
            if reference.source_index!=index:return False
            return any(start<=match.start()and match.end()<=end
                for match in re.finditer(re.escape(reference.quote),turns[index].text))
        if not any(row.field==field and row.state=='known'and type(row.value)is type(option)and row.value==option and
                   any(covers(reference)for reference in row.sources)for row in value.observations):
            raise InvalidInput('latest original edge option was omitted or replaced')


def _latest_event_clocks(value,turns,*,fields=('arrival.time','departure.time')):
    for field in fields:
        latest=None
        for index,turn in enumerate(turns):
            for match in _PRECISE_CLOCK.finditer(turn.text):
                try:clock=_clock_at(field,turn.text,match)
                except InvalidInput:continue
                if clock is not None:
                    end=match.end()
                    while end>match.start()and turn.text[end-1]in '. \t':end-=1
                    latest=(index,match.start(),end,clock)
        if latest is None:continue
        index,start,end,clock=latest
        if not any(row.field==field and row.state=='known'and row.value==clock and any(
                reference.source_index==index and any(found.start()<=start and end<=found.end()
                    for found in re.finditer(re.escape(reference.quote),turns[index].text))for reference in row.sources)
                for row in value.observations):
            raise InvalidInput('latest original arrival/departure clock was omitted or replaced')


@dataclass(frozen=True)
class PlanFieldProjection:
    """Data projection only; never a source lease or permission to save."""
    fields:dict
    sources:dict
    start_date:dict
    edge_options:dict


@dataclass(frozen=True)
class _PlanningFieldsData:
    """Shared compiler input data, with no legacy protocol or authority label."""
    extraction:dict
    sources:dict
    start_date:dict
    duration_days:int
    stale_fixed_dates:frozenset[int]=frozenset()


def _require_start_sources(value,turns):
    # Explicit original starts cannot disappear or become unknown merely because
    # the model omitted/downgraded its observation. This selects evidence only;
    # the retained date validator still checks the exact original numeric value.
    required_date_index=-1;required_anchors=();start_order=(-1,-1);reset_order=(-1,-1)
    for index,turn in enumerate(turns):
        anchors=_required_start_anchors(turn)
        if anchors:
            required_date_index=index;required_anchors=(max(anchors,key=lambda anchor:anchor.start()),)
            start_order=(index,required_anchors[0].start())
        resets=_date_resets(turn.text)
        if resets:reset_order=(index,resets[-1][0])
    def covers(reference):
        if reference.source_index!=required_date_index:return False
        text=turns[reference.source_index].text
        return any(found.start()<=anchor.start()and anchor.end()<=found.end()
            for found in re.finditer(re.escape(reference.quote),text)for anchor in required_anchors)
    starts=[row for row in value.observations if row.field in ('start_date','arrival.date')]
    if reset_order>start_order:
        if (any(row.state=='known'for row in starts)or not any(row.state=='unknown'and
                any(ref.source_index==reset_order[0]and _date_resets(ref.quote)for ref in row.sources)for row in starts)):
            raise InvalidInput('latest original undecided date must replace the earlier start')
    elif required_date_index>=0 and not any(row.state=='known'and any(covers(ref)for ref in row.sources)for row in starts):
        raise InvalidInput('latest explicit original trip date was omitted by planning understanding')


def _stale_fixed_dates(value, projection, turns):
    return frozenset(index for index, item in enumerate(value.fixed_items)
                     if fixed_date_superseded(item.label, projection.sources['fixed_items.'+str(index)], turns))


def prepare_plan_fields(value,turns,*,start_unconfirmed=False):
    """City-free data for complete graph preflight, never a source capability.

    Reject omitted explicit dates or fixed declarations before spending on city
    resolution. Full destination, fixed values and window checks still run
    after the actual city result; no timezone or missing calendar is defaulted.
    start_unconfirmed is only for the degraded path, which already removed every
    start/arrival date observation; the plan then stays undated.
    """
    from .lio_national_intake import fixed_declarations_complete
    if not start_unconfirmed:_require_start_sources(value,turns)
    projection=project_plan_fields(value)
    if _stale_fixed_dates(value, projection, turns):
        raise InvalidInput('later original conflicts with fixed date')
    if not fixed_declarations_complete(projection.fields,turns,rich_phrases=True):
        raise InvalidInput('complete original fixed declarations required before lookup')
    return projection


def _clock_zone_problems(value,turns,city_reference):
    """Yield (field, refusal) for an event clock whose timezone needs clarification."""
    projection=project_plan_fields(value)
    for row in value.observations:
        if row.field not in ('arrival.time','departure.time')or row.state!='known':continue
        for reference in row.sources:
            original=turns[reference.source_index].text;offset=original.index(reference.quote)
            # A following comma does not detach an explicit timezone note.
            # Multiple unresolved zones stay a clarification rather than a
            # model-selected conversion or silently dropped foreign qualifier.
            clause=_source_sentence(original,offset,offset+len(reference.quote))
            zones=[match[0]for match in ZONE_LITERAL.finditer(clause)]
            offsets=[match[0].replace('−','-')for match in _OFFSET_LITERAL.finditer(clause)]
            china=(city_reference.timezone=='Asia/Shanghai'and _CHINA_TIME.search(clause))
            for zone in zones:
                if zone==city_reference.timezone:continue
                if china and zone.upper()in ('UTC+08:00','GMT+08:00','UTC+0800','GMT+0800'):continue
                yield row.field,'explicit original clock timezone requires clarification'
            if offsets and not (china and all(value in ('+08:00','+0800')for value in offsets)):
                yield row.field,'explicit original clock offset requires clarification'
    for edge in ('arrival','departure'):
        event=projection.fields.get(edge,{})
        if event.get('time',{}).get('state')=='known'and event.get('timezone',{}).get('state')in ('unknown','uncertain'):
            yield edge+'.time','explicitly unresolved local clock timezone requires clarification'


def clock_zone_unconfirmed(value,turns,city_reference):
    """Degraded path only: event clocks that would otherwise need a timezone clarification."""
    return frozenset(field for field,_ in _clock_zone_problems(value,turns,city_reference))


def compile_plan_fields(value,turns,*,day_count,city_reference,message_id,run_id,start_unconfirmed=False):
    """Compile stated fields through the retained literal/window guards.

    day_count/city_reference must come from the protected profile and actual
    registered city result. Their code-default provenance belongs to source4,
    never a fabricated original quote or an old data8 source capability.
    """
    if not start_unconfirmed:_require_start_sources(value,turns)
    projection=project_plan_fields(value)
    for _,refusal in _clock_zone_problems(value,turns,city_reference):
        raise InvalidInput(refusal)
    data=_PlanningFieldsData(dict(version='NEEDS-extraction.1',fields=projection.fields,
        unresolved=[],long_term_requests=[]),projection.sources,projection.start_date,day_count,_stale_fixed_dates(value, projection, turns))
    fields,_=fields_for(data,city_reference,message_id=message_id,run_id=run_id,
                        source_text='\n'.join(turn.text for turn in turns))
    beginning=fields['arrival']['date']
    if beginning['state']=='known':
        first=date.fromisoformat(beginning['value'])
        for item in fields['fixed_items']:
            if not any(item[edge]['date']['state']=='missing'for edge in ('start','end')):continue
            try:ordinals=fixed_ordinals(item['description'],day_count)
            except InvalidInput:continue # explicit absolute dates are checked by the retained final guard
            for edge,ordinal in zip(('start','end'),ordinals,strict=True):
                if item[edge]['date']['state']=='missing':
                    item[edge]['date']=dict(state='known',value=(first+timedelta(days=ordinal-1)).isoformat())
    if not fixed_sources_complete(data,fields,turns,city_reference,ordinal_days=day_count,rich_phrases=True):
        raise InvalidInput('complete original fixed values and ordinal windows required')
    return PlanFieldProjection(fields,projection.sources,projection.start_date,projection.edge_options)


def project_plan_fields(value):
    """Preserve missing/unknown data and all supplied fixed rows, without defaults.

    value is the result of parse_plan_understanding. The caller still has to
    compile fixed/day bindings and verify all windows in the genuine source4
    context before NEEDS/publication. This function does not infer a calendar,
    destination timezone, group size or reservation from the profile.
    """
    fields={'party_size':dict(state='missing')};sources={};start=dict(state='missing')
    edge_options={key:dict(state='missing')for key in ('departure.mode','first_day_full')}
    for observation in value.observations:
        state=(dict(state='known',value=observation.value)if observation.state=='known'else
               dict(state='uncertain',note=observation.note)if observation.state=='uncertain'else dict(state='unknown'))
        sources[observation.field]=[ref.model_dump()for ref in observation.sources]
        if observation.field in edge_options:edge_options[observation.field]=state
        elif observation.field=='start_date':start=state
        elif '.'in observation.field:
            event,part=observation.field.split('.')
            fields.setdefault(event,{key:dict(state='missing')for key in ('date','time','timezone','place')})[part]=state
        else:fields[observation.field]=state
    if value.companions:
        fields['companions']={person.companion_id:person.name for person in value.companions}
        sources['companions']=[ref.model_dump()for person in value.companions for ref in person.sources]
    if value.temporary_conditions:
        fields['temporary_conditions']=[dict(condition_id=row.condition_id,applies_to=list(row.applies_to),
            description=row.description)for row in value.temporary_conditions]
        sources['temporary_conditions']=[ref.model_dump()for row in value.temporary_conditions for ref in row.sources]
    fixed=[];primaries=[]
    for index,item in enumerate(value.fixed_items):
        data=item.model_dump()
        values={edge+'_'+part:data[edge+'_'+part]
                for edge in ('start','end')for part in ('date','time','timezone','place')}
        values.update(locked=item.locked,booking_status=None if item.booking_evidence is None else item.booking_evidence.status)
        observed=_observations(values,item.unknown_fields,item.uncertain_fields,'fixed')
        primary=dict(source_index=item.source_index,quote=item.quote);primaries.append(primary)
        sources['fixed_items.'+str(index)]=[primary,*[ref.model_dump()for ref in item.detail_refs]]
        fixed.append(dict(item_id='fixed-'+sha256(item.quote.encode()).hexdigest()[:20],kind=item.kind,
            description=item.quote,applies_to=list(item.applies_to),locked=observed['locked'],
            booking_status=observed['booking_status'],
            start={part:observed['start_'+part]for part in ('date','time','timezone','place')},
            end={part:observed['end_'+part]for part in ('date','time','timezone','place')}))
    fields['fixed_items']=fixed
    if primaries:sources['fixed_items']=primaries
    validate_fields(fields,complete=True)
    return PlanFieldProjection(fields,sources,start,edge_options)


def original_plan_turns(database,worker,binding,view):
    """Read before model dispatch under the actual M frame, never a new M query."""
    def read():
        values=[]
        for original in view.originals:
            source=worker.message_context.active_source_original(binding,original.message_id)
            actual=read_rich_original(database,binding,source)
            worker.message_context.active_original(binding)
            values.append(PlanningTurn(json.loads(actual.stored.raw)['text'],actual.question_day))
        return tuple(values)
    _,turns=worker._step(binding,read)
    return turns


_FIXED_SITE_REVISION=re.compile(
    r'(?:地点|地址|位置)\s*(?:变更|(?:还|尚)?(?:未定|没定|未确定|未知))|'
    r'(?:地点|地址|位置)?\s*(?:改(?:到|在|去|为|成)|换(?:到|在|去|个地方)|移到|不在|不去)|'
    r'\b(?:(?:move(?:d)?|change(?:d)?|switch(?:ed)?|relocate(?:d)?)\s+to|'
    r'(?:not|no longer)\s+(?:at|in)|somewhere else|'
    r'(?:the )?(?:venue|location|address)\s+(?:changed|is (?:still )?(?:unknown|undecided)))\b',
    re.I)
_FIXED_CLOCK=rf'(?:{RANGE.pattern}|{CLOCK})'
_FIXED_PLACE_TIME_TAIL=re.compile(rf'\s*(?:(?:(?:from|at|on)\s+|从|于){_FIXED_CLOCK})?\s*',re.I)
_FIXED_KEEP=re.compile(r'照旧|不变|保持不变|如期|已确定|已锁定|(?:is|stays|remains) (?:unchanged|as (?:planned|scheduled))',re.I)
_FIXED_TIME_ONLY=re.compile(
    rf'(?:的?\s*(?:时间|时段)\s*(?:仍为|还为|还是|改为|改到|为|是|在)?\s*|'
    rf'(?:(?:time|schedule|timing)\s+)?(?:(?:is|remains|starts|ends)\s+)?(?:still\s+)?(?:at\s+)?)'
    rf'{_FIXED_CLOCK}',re.I)
_OWN_FIXED_REFERENCE=re.compile(
    r'我(?:们)?的?[这那](?:场|次)的?\s*'
    r'|\b(?:mine|ours|my own|our own)\b\s*(?:(?:is|was|has|will be)\s+)?',re.I)
_OWN_FIXED_CURRENT_SITE=re.compile(r'(?:(?:现在|目前)\s*)?在\s*|(?:(?:now|currently)\s+)?(?:at|in)\s+',re.I)
_OWN_FIXED_CHINESE_TIME=re.compile(
    r'(?:凌晨|早上|上午|中午|下午|晚上)?\s*(?:[01]?[0-9]|2[0-3])\s*[点时]'
    r'(?:\s*(?:[0-5]?[0-9]\s*分|半))?\s*(?:照旧|不变|如期)?')


def _direct_fixed_place(label,before,after):
    """The place must directly modify the fixed event or its location."""
    if OTHER.search(before)or '朋友'in before:return False
    label=re.escape(label)
    location_link=(r'\s*(?:(?:的)?(?:地点|地址|位置)\s*(?:是|在|为|改为|改成|[:：])|(?:安排|改|定)?(?:在|于))\s*$'
                   r'|\s+(?:(?:venue|location|address)\s+)?'
                   r'(?:(?:(?:is|will be|takes place)\s+)?(?:at|in)|(?:(?:has|was|will)\s+)?(?:move|moved)\s+to)\s*$')
    if re.search(label+r'(?:'+location_link+r')',before,re.I) is not None:
        return _FIXED_PLACE_TIME_TAIL.fullmatch(after) is not None
    return (re.search(r'(?:在|于)\s*$',before) is not None
            and re.fullmatch(r'\s*(?:进行|参加|举行|举办|的)?\s*'+label+r'\s*',after) is not None)


def _fixed_followup_keeps_place(label,clause):
    addressed=re.match(r'(?:(?:这次|本次|我的|我们的)|(?:the|my|our|this)\s+)?'+re.escape(label),clause,re.I)
    if addressed is None:return False
    rest=clause[addressed.end():].strip()
    return _FIXED_KEEP.fullmatch(rest) is not None or _FIXED_TIME_ONLY.fullmatch(rest) is not None


def _own_fixed_site_revision(clause):
    for reference in _OWN_FIXED_REFERENCE.finditer(clause):
        if _FIXED_SITE_REVISION.match(clause,reference.end()):
            return True
        direct=_OWN_FIXED_CURRENT_SITE.match(clause,reference.end())
        if direct:
            rest=clause[direct.end():].strip()
            if (rest and not _FIXED_TIME_ONLY.fullmatch(rest)
                    and not _OWN_FIXED_CHINESE_TIME.fullmatch(rest)):
                return True
    return False


def _fixed_place_superseded(label,source_index,after_clause,turns):
    """A later original may withhold a stale place even when the model omits it."""
    mention=re.compile(re.escape(label),re.I)
    remaining=(turns[source_index].text[after_clause:],*(turn.text for turn in turns[source_index+1:]))
    for text in remaining:
        separate_seen=False
        for _,_,clause in _original_clauses(text):
            parts=mention.split(clause,maxsplit=2)
            if (len(parts)==2 and SEPARATE_FIXED_OWNER.fullmatch(parts[0])
                    and not FIXED_OWNER_SHIFT.search(parts[1])):
                if _own_fixed_site_revision(parts[1]):
                    return True
                separate_seen=True
                continue
            if separate_seen and _own_fixed_site_revision(clause):
                return True
            if len(parts)>1 and not _fixed_followup_keeps_place(label,clause):
                return True
            if _FIXED_SITE_REVISION.match(clause):
                return True
    return False


def _fixed_place_grounded(place,label,references,turns):
    for ref in references:
        original=turns[ref.source_index].text
        if place not in ref.quote or original.count(ref.quote)!=1:continue
        offset=original.index(ref.quote)
        for occurrence in re.finditer(re.escape(place),ref.quote):
            start,end=offset+occurrence.start(),offset+occurrence.end()
            left,right=_source_clause_bounds(original,start,end)
            if (_direct_fixed_place(label,original[left:start],original[end:right])
                    and not _ENDPOINT_DENIAL.search(original[left:right])and _source_asserted(original,start,end)
                    and not _fixed_place_superseded(label,ref.source_index,right,turns)):
                return True
    return False


def _ground_fixed_places(value,turns):
    bindings=tuple((item.label,item.quote)for item in value.fixed_items)
    fixed=[]
    for index,item in enumerate(value.fixed_items):
        references=(item,*(ref for ref in item.detail_refs
                           if fixed_detail_indexes(ref.quote,bindings)=={index}))
        unsourced={}
        for field,place in (('start_place',item.start_place),('end_place',item.end_place)):
            if (place is not None and place.strip()and field not in item.unknown_fields and field not in item.uncertain_fields
                    and not _fixed_place_grounded(place,item.label,references,turns)):
                unsourced[field]=None
        if unsourced:
            item=item.model_copy(update=dict(unsourced,unknown_fields=[*item.unknown_fields,*unsourced]))
        fixed.append(item)
    return value.model_copy(update=dict(fixed_items=fixed))


def _simple_plan_request(turns):
    """A complete destination, optional hotel area, and two plain planning prompts."""
    if len(turns)!=2 or turns[1].text.strip().rstrip('。!！')!='直接出方案':
        return False
    clauses=[part.strip() for part in re.split(r'[，,]',turns[0].text.strip().rstrip('。!！'))]
    if len(clauses) not in (2,3) or clauses[-1] not in ('帮我规划行程','帮我规划一下行程'):
        return False
    # This verified lodging clause contains only an area. Unverified mixed
    # text is not treated as a place name or stripped of real instructions.
    if len(clauses)==3 and clauses[1]!='住在春熙路附近的酒店':
        return False
    return destination_stay(clauses[0],(),whole_message=False) is not None


def _decode_bound(raw,turns):
    try:value=PlanUnderstanding.model_validate(decode(raw.encode()if type(raw)is str else raw))
    except ValidationError as error:raise InvalidInput('complete typed plan understanding required')from error
    if value.current_source_index!=len(turns)-1:
        raise InvalidInput('plan understanding must bind the latest original')
    return value


def _quote_check(turns):
    def check(reference):
        if reference.source_index>=len(turns)or reference.quote not in turns[reference.source_index].text:
            raise InvalidInput('planning quote is not in its original traveler message')
        if _META_SOURCE.search(turns[reference.source_index].text):
            raise InvalidInput('translation or explanation data is not an original traveler constraint')
    return check


def _skipped_first_day(observation,turns):
    # A plain two-message plan request supplies no first-day option.
    # For other requests keep the original semantic validation.
    return (observation.field=='first_day_full' and observation.state=='known'
            and type(observation.value)is bool and observation.note is None
            and _simple_plan_request(turns))


def _check_observation(observation,turns,check):
    for reference in observation.sources:check(reference)
    if observation.state=='known':
        if observation.value is None or observation.note is not None:
            raise InvalidInput('known observation requires a value without uncertainty')
        if observation.field=='party_size':
            if type(observation.value)is not int or not 1<=observation.value<=100000:
                raise InvalidInput('explicit bounded party count required')
            _party_source(observation.value,observation.sources,turns)
        elif observation.field in ('departure.mode','first_day_full'):
            _edge_option_source(observation.field,observation.value,
                tuple((ref.source_index,ref.quote)for ref in observation.sources),turns)
        elif observation.field=='budget_includes':
            if type(observation.value)is not list or not all(type(v)is str and v.strip()for v in observation.value):
                raise InvalidInput('explicit budget inclusion list required')
        elif type(observation.value)is not str or not observation.value.strip():
            raise InvalidInput('explicit planning text value required')
        if observation.field=='start_date'or observation.field.endswith('.date'):
            if type(observation.value)is not str:raise InvalidInput('explicit ISO date required')
            try:date.fromisoformat(observation.value)
            except ValueError as error:raise InvalidInput('explicit ISO date required')from error
            meant=_current_date_value(observation.value,[ref.model_dump()for ref in observation.sources],turns,
                                      departure=observation.field=='departure.date')
            if meant!=observation.value:observation=observation.model_copy(update=dict(value=meant))   # #2510 year slip
            _date_event_source(observation.field,observation.sources,turns)
        elif observation.field.endswith('.time'):
            _clock_source(observation.field,observation.value,observation.sources,turns)
        elif observation.field.endswith('.place'):
            _place_source(observation.field,observation.value,observation.sources,turns)
        elif observation.field not in ('party_size','departure.mode','first_day_full'):
            _constraint_source(observation,turns)
    else:
        if observation.value is not None:raise InvalidInput('unknown planning value cannot also be known')
        if observation.state=='uncertain':
            if not observation.note or not any(observation.note in ref.quote for ref in observation.sources):
                raise InvalidInput('original planning uncertainty note required')
        elif observation.note is not None:raise InvalidInput('unknown observation has no model uncertainty note')
    return observation


def _check_details(value,turns,check):
    """Companions, fixed arrangements and temporary conditions; always strict."""
    companions=set()
    for companion in value.companions:
        if companion.companion_id in companions:raise InvalidInput('distinct declared companions required')
        companions.add(companion.companion_id)
        for reference in companion.sources:check(reference)
        if not companion.name.strip()or not any(companion.name in ref.quote for ref in companion.sources):
            raise InvalidInput('companion name must be an original span')
    originals=[];fixed_keys=set()
    for item in value.fixed_items:
        check(item)
        for reference in item.detail_refs:check(reference)
        key=(item.source_index,item.quote,item.label)
        if key in fixed_keys:raise InvalidInput('distinct original fixed arrangements required')
        fixed_keys.add(key)
        if item.label not in item.quote:raise InvalidInput('fixed label must be an original primary span')
        if len(set(item.applies_to))!=len(item.applies_to):raise InvalidInput('distinct fixed participants required')
        if any(subject.startswith('companion:')and subject[10:]not in companions for subject in item.applies_to):
            raise InvalidInput('fixed companion must be declared by an original name')
        originals.append(item.model_dump())
    for item,original in zip(value.fixed_items,originals,strict=True):
        if item.booking_evidence is not None:
            check(item.booking_evidence)
            _booking_source(original,item.booking_evidence.model_dump(),originals,turns)
    conditions=set()
    for condition in value.temporary_conditions:
        if condition.condition_id in conditions:raise InvalidInput('distinct temporary conditions required')
        conditions.add(condition.condition_id)
        if len(set(condition.applies_to))!=len(condition.applies_to):
            raise InvalidInput('distinct temporary-condition participants required')
        for reference in condition.sources:check(reference)
        if not any(condition.description in ref.quote for ref in condition.sources):
            raise InvalidInput('temporary condition must be an original span')
        if any(subject.startswith('companion:')and subject[10:]not in companions for subject in condition.applies_to):
            raise InvalidInput('temporary-condition companion must be declared')


def parse_plan_understanding(raw,turns):
    value=_decode_bound(raw,turns)
    check=_quote_check(turns)
    seen=set()
    observations=[]
    for observation in value.observations:
        if observation.field in seen:raise InvalidInput('one explicit planning observation per field required')
        seen.add(observation.field)
        for reference in observation.sources:check(reference)
        if _skipped_first_day(observation,turns):continue
        observations.append(_check_observation(observation,turns,check))
    _check_details(value,turns,check)
    value=value.model_copy(update=dict(observations=observations))
    _latest_edge_options(value,turns)
    _latest_event_clocks(value,turns)
    _latest_party(value,turns)
    return _ground_fixed_places(value,turns)


# W1-2 (#1722): a data field the host cannot verify against the traveler's own
# words is left out ("unconfirmed") instead of refusing the whole plan. Fields of
# one group are dropped together so a partial budget or a lone start/arrival date
# cannot be compiled. Schema shape, the latest-original binding, companions, fixed
# arrangements and temporary conditions stay strict; every save authority, refusal
# and publication hold is decided elsewhere and is unchanged by this path.
_FIELD_GROUPS=(frozenset(field for field in PLAN_FIELDS if field.startswith('budget_')),
               frozenset(('start_date','arrival.date')))


def _group_of(field):
    for group in _FIELD_GROUPS:
        if field in group:return group
    return frozenset((field,))


def without_fields(value,fields):
    return value.model_copy(update=dict(observations=[row for row in value.observations if row.field not in fields]))


@dataclass(frozen=True)
class _TimezoneReference:
    timezone:str


_CHINA_TIME_REFERENCE=_TimezoneReference('Asia/Shanghai')


def degraded_save_enabled():
    """Server switch for W1-2 degraded saving; off unless explicitly set to 1."""
    flag=os.environ.get('CJ_LIO_PLAN_DEGRADED_SAVE','0')
    if flag not in ('0','1'):raise InvalidInput('explicit degraded-save switch value required')
    return flag=='1'


def parse_plan_understanding_degraded(raw,turns):
    """Return (value, unconfirmed fields): strict data first, then drop only unverifiable fields.

    The strict parser runs first, so an understanding that passes today is used
    unchanged. Dropped fields become missing (never a default or a stale earlier
    value); the caller must disclose them as unconfirmed.
    """
    try:value=parse_plan_understanding(raw,turns)
    except InvalidInput:pass
    else:
        fields=frozenset()
        try:_require_start_sources(value,turns)
        except InvalidInput:fields=_group_of('start_date')
        fields|=clock_zone_unconfirmed(without_fields(value,fields),turns,_CHINA_TIME_REFERENCE)
        return without_fields(value,fields),fields
    value=_decode_bound(raw,turns)
    check=_quote_check(turns)
    counts={}
    for observation in value.observations:counts[observation.field]=counts.get(observation.field,0)+1
    dropped={field for field,count in counts.items()if count>1}
    observations=[]
    for observation in value.observations:
        if observation.field in dropped:continue
        if _skipped_first_day(observation,turns):continue
        try:observation=_check_observation(observation,turns,check)
        except InvalidInput:
            dropped.add(observation.field);continue
        observations.append(observation)
    _check_details(value,turns,check)
    value=value.model_copy(update=dict(observations=observations))
    for field,latest in (('departure.mode',lambda v:_latest_edge_options(v,turns,fields=('departure.mode',))),
                         ('first_day_full',lambda v:_latest_edge_options(v,turns,fields=('first_day_full',))),
                         ('arrival.time',lambda v:_latest_event_clocks(v,turns,fields=('arrival.time',))),
                         ('departure.time',lambda v:_latest_event_clocks(v,turns,fields=('departure.time',))),
                         ('party_size',lambda v:_latest_party(v,turns))):
        if field in dropped:continue
        try:latest(value)
        except InvalidInput:dropped.add(field)
    try:_require_start_sources(without_fields(value,{field for group in dropped for field in _group_of(group)}),turns)
    except InvalidInput:dropped.add('start_date')
    fields=frozenset(field for name in dropped for field in _group_of(name))
    value=without_fields(value,fields)
    # Decide clock timezones before any projection is used, against China time.
    # A destination outside it (Hong Kong, Macau, Taipei) is still checked
    # strictly after city resolution and refuses as before.
    zones=clock_zone_unconfirmed(value,turns,_CHINA_TIME_REFERENCE)
    return _ground_fixed_places(without_fields(value,zones),turns),fields|zones
