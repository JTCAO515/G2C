"""Explicit flat data5 boundary, compiled into the existing checked data4 path."""
import json
import logging
import os
from pydantic import ValidationError
from cj_agent.lio_intake_flat_schema import FlatIntake,FIXED_VALUES
from cj_needs.domain import InvalidInput
from .lio_national_intake import parse

EXTRA_OBSERVATIONS=frozenset({'pace','budget_currency','budget_total','budget_per_person','budget_paid',
    'budget_basis','budget_includes','overseas_timezone'})
EXTRA_EVENTS=frozenset({'arrival','departure','overseas_departure'})
EXTRA_COLLECTIONS=frozenset({'companions','temporary_conditions'})
PARTS=('date','time','timezone','place')


DEDUPE_SWITCH='CJ_LIO_INTAKE_DEDUPE'


def dedupe_enabled():
    """#3317, off by default; only '1' turns it on."""
    return os.environ.get(DEDUPE_SWITCH)=='1'


def _paths_detail(scope,allowed,unknown,uncertain):
    """Code-owned path names of an unknown/uncertain path failure (#2315); never model values.

    Only names that are also in `allowed` (schema-defined field paths) are listed; anything the model
    invented is counted, not named."""
    parts=[scope]
    seen=set();duplicate=set()
    for path in unknown:
        if path in seen:duplicate.add(path)
        seen.add(path)
    if duplicate:parts.append('duplicate='+('|'.join(sorted(duplicate&allowed))or'other'))
    outside=(set(unknown)|set(uncertain))-allowed
    if outside:parts.append('not_allowed=%d'%len(outside))
    overlap=set(unknown)&set(uncertain)
    if overlap:parts.append('overlap='+('|'.join(sorted(overlap&allowed))or'other'))
    return ':'.join(parts)


def _observations(values,unknown,uncertain,scope='core'):
    allowed=set(values)
    if scope=='core' and len(set(unknown))!=len(unknown) and dedupe_enabled():
        # #3317 (CJ_LIO_INTAKE_DEDUPE): the model often writes start_date or party_size twice in unknown_fields. The list
        # is a set of names, so the second mention says nothing new; with the switch on it is dropped and the rest is
        # validated as usual. Fixed items and extra fields are still refused.
        once=list(dict.fromkeys(unknown))
        logging.getLogger('cj_usage.audit').info('LIO_INTAKE_PATH_DUPLICATE scope=%s count=%d',scope,len(unknown)-len(once))
        unknown=once
    if len(set(unknown))!=len(unknown) or not set(unknown)<=allowed or not set(uncertain)<=allowed:
        error=InvalidInput('flat unknown/uncertain paths must be explicit and disjoint')
        error.detail=_paths_detail(scope,allowed,unknown,uncertain)
        raise error
    # #2517: a path the model put in both lists is taken as uncertain (its note kept) instead of refusing the whole intake
    # (S17 12-08 23:04Z, LIO_INTAKE_REJECTED code=unknown_paths detail=core:overlap). Only schema path names are logged,
    # never a value or a note; a duplicate or a path outside the schema is still refused above.
    overlap=set(unknown)&set(uncertain)
    if overlap:
        logging.getLogger('cj_usage.audit').info('LIO_INTAKE_PATH_OVERLAP scope=%s fields=%s count=%d',
                                                 scope,'|'.join(sorted(overlap)),len(overlap))
        unknown=[path for path in unknown if path not in overlap]
    if any(not note.strip() or len(note.encode())>4096 for note in uncertain.values()):
        raise InvalidInput('original uncertainty note required')
    result={}
    for path,value in values.items():
        if path in unknown or path in uncertain:
            if value is not None:raise InvalidInput('unknown flat fact cannot also be known')
            result[path]=dict(state='unknown') if path in unknown else dict(state='uncertain',note=uncertain[path])
        else:result[path]=dict(state='missing') if value is None else dict(state='known',value=value)
    return result


def parse_flat(raw,turns):
    from cj_needs.domain import decode
    value=decode(raw.encode() if type(raw) is str else raw)
    try:dto=FlatIntake.model_validate(value)
    except ValidationError:raise InvalidInput('exact typed flat intake required') from None
    data=dto.model_dump(exclude_unset=True)
    return compile_flat(data,turns)


def compile_flat(data,turns,*,current_dates=False):
    """Compile an already validated, code-owned flat DTO representation."""
    core=_observations({key:data[key] for key in ('start_date','party_size')},data['unknown_fields'],data['uncertain_fields'])
    extra=data['extra_fields']
    extra_values={}
    for key in extra:
        if key in EXTRA_OBSERVATIONS:extra_values[key]=extra[key]
        elif key in EXTRA_EVENTS:
            for part in PARTS:extra_values[key+'.'+part]=None if extra[key] is None else extra[key][part]
        elif key not in EXTRA_COLLECTIONS:raise InvalidInput('noncanonical extra field required')
    optional=_observations(extra_values,data['extra_unknown_fields'],data['extra_uncertain_fields'],'extra')
    fixed_observations=[_observations({key:item[key] for key in FIXED_VALUES},item['unknown_fields'],item['uncertain_fields'],'fixed') for item in data['fixed_items']]
    # Non-execution consumes no planning parameters. Supplied optional facts do
    # not become required execution inputs or a path to a writer.
    common={key:data[key] for key in ('intent','reply','needs_tools','city','current_source_index')}
    if data['intent'] in ('consult','discuss','cancel'):
        compiled=dict(version='LIO-planning-intake.4',**common,duration_days=None,start_date=None,
            extraction=None,field_sources={})
        return parse(json.dumps(compiled,ensure_ascii=False),turns,version='LIO-planning-intake.4',current_dates=current_dates)
    fields={}
    for key,item in extra.items():
        if key in EXTRA_OBSERVATIONS:
            fields[key]=optional[key]
        elif key in EXTRA_EVENTS:
            fields[key]={part:optional[key+'.'+part] for part in PARTS}
        else:fields[key]=item
    fields['party_size']=core['party_size']
    fixed=[]
    for index,(item,observed) in enumerate(zip(data['fixed_items'],fixed_observations)):
        primary=dict(source_index=item['source_index'],quote=item['quote'])
        result=dict(item_id='unconfirmed-'+str(index),kind=item['kind'],label=item['label'],
            source_ref=primary,detail_refs=item['detail_refs'],applies_to=item['applies_to'],
            locked=observed['locked'],
            booking_status=observed['booking_status'])
        for edge in ('start','end'):
            result[edge]={part:observed[edge+'_'+part] for part in PARTS}
            place=item[edge+'_place']
            if place is not None and not any(place in ref['quote'] for ref in [primary,*item['detail_refs']]):
                raise InvalidInput('fixed place must be an original source span')
        fixed.append(result)
    fields['fixed_items']=fixed
    compiled=dict(version='LIO-planning-intake.4',**common,duration_days=data['duration_days'],
        start_date=core['start_date'],
        extraction=dict(version='LIO-execution-extraction.1',fields=fields,
            unresolved=data['unresolved'],long_term_requests=data['long_term_requests']),field_sources=data['field_sources'])
    return parse(json.dumps(compiled,ensure_ascii=False),turns,version='LIO-planning-intake.4',current_dates=current_dates)
