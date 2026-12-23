"""Nationwide administrative destination resolution from original Amap data."""
from dataclasses import asdict,dataclass
from hashlib import sha256
import json
import re
import unicodedata

import asyncio
import ssl
from urllib.parse import urlencode
from cj_fact.live_source import tls
from cj_place.https_transport import _read_response,_WireFailure
from pypinyin import lazy_pinyin
from cj_strict_json import reject_duplicates
from cj_usage.metered_exit import BudgetUnknown

VERSION='LIO-city-resolution.1'
ENDPOINT='https://restapi.amap.com/v3/config/district'
PARAMETERS=dict(keywords='100000',subdistrict='3',extensions='base',output='JSON')
MAX_CATALOG_BYTES=2*1024*1024


@dataclass(frozen=True)
class CityReference:
    adcode:str
    name:str
    province:str
    parent_city:str|None
    level:str
    timezone:str


def _normalize(text):
    return ''.join(c for c in unicodedata.normalize('NFKC',text).casefold() if c.isalnum())


def _base(name,level):
    suffixes={'province':('壮族自治区','回族自治区','维吾尔自治区','自治区','特别行政区','省','市'),
              'city':('自治州','地区','盟','市'), 'district':('林区','县','区','市')}
    for suffix in suffixes[level]:
        if name.endswith(suffix) and len(name)>len(suffix):return name[:-len(suffix)]
    return name


def forms(name,level):
    values=(name,_base(name,level))
    return {_normalize(v) for v in values}|{_normalize(''.join(lazy_pinyin(v))) for v in values}


def resolved_terms(value):
    """Deserialize a code-recorded registered administrative result, not a model query.

    This supplies spelling equivalences only, never user intent or write authority.
    Translations, ambiguous results and unmatched query words cannot add tokens.
    """
    if value.get('status')!='resolved':return ()
    if (value.get('version')!=VERSION or not isinstance(value.get('candidates'),list) or len(value['candidates'])!=1 or
            not isinstance(value.get('source'),dict) or value['source'].get('endpoint')!=ENDPOINT or
            value['source'].get('parameters')!=PARAMETERS or
            re.fullmatch('[0-9a-f]{64}',str(value['source'].get('raw_response_sha256'))) is None):
        raise ValueError('registered administrative source required')
    candidate=CityReference(**value['candidates'][0]);query=value.get('requested_name')
    if (not isinstance(query,str) or candidate.level not in ('province','city','district') or
            re.fullmatch('[0-9]{6}',candidate.adcode) is None or _normalize(query) not in forms(candidate.name,candidate.level)):
        raise ValueError('administrative query must match the actual candidate')
    return tuple({query,candidate.name,_base(candidate.name,candidate.level),*forms(candidate.name,candidate.level)})


def catalog(raw):
    if type(raw) is not bytes or not 0<len(raw)<=MAX_CATALOG_BYTES:raise ValueError('bounded city catalog required')
    value=json.loads(raw,object_pairs_hook=reject_duplicates(ValueError,'duplicate administrative field'))
    if (type(value) is not dict or value.get('status')!='1' or value.get('infocode')!='10000'
            or type(value.get('districts')) is not list or not value['districts']):
        raise ValueError('successful administrative catalog required')
    candidates={};visited=0
    def visit(node,province=None,city=None,depth=0):
        nonlocal visited
        visited+=1
        if visited>6000 or depth>4 or type(node) is not dict:raise ValueError('administrative catalog bound exceeded')
        name,adcode,level=node.get('name'),node.get('adcode'),node.get('level')
        children=node.get('districts')
        if (type(name) is not str or not name or len(name.encode())>256 or type(adcode) is not str
                or re.fullmatch('[0-9]{6}',adcode) is None or type(children) is not list
                or level not in ('country','province','city','district','street')):
            raise ValueError('original administrative record unavailable')
        if level=='province':province=name
        if level=='city':city=name
        if level in ('province','city','district'):
            if province is None:raise ValueError('administrative province missing')
            zone={'81':'Asia/Hong_Kong','82':'Asia/Macau','71':'Asia/Taipei'}.get(adcode[:2],'Asia/Shanghai')
            candidate=CityReference(adcode,name,province,city,level,zone)
            previous=candidates.get(adcode)
            if previous is not None and previous!=candidate:raise ValueError('administrative code has conflicting records')
            candidates[adcode]=candidate
        for child in children:visit(child,province,city,depth+1)
    for root in value['districts']:visit(root)
    # A municipality may be represented as province and an identical-name city.
    # These are one destination; preserve the provider's broader administrative code.
    equivalent={c.adcode for c in candidates.values() if c.level=='city' and any(
        p.level=='province' and p.name==c.name==c.province and p.adcode[:2]==c.adcode[:2]
        for p in candidates.values())}
    return tuple(c for code,c in sorted(candidates.items()) if code not in equivalent)


def resolve(raw,name,province=None,normalized_name=None):
    if type(name) is not str or not name.strip() or len(name.encode())>256:
        raise ValueError('explicit destination mention required')
    if province is not None and (type(province) is not str or not province.strip() or len(province.encode())>256):
        raise ValueError('bounded province hint required')
    if normalized_name is not None and (type(normalized_name) is not str or not normalized_name.strip()
                                         or len(normalized_name.encode())>256):
        raise ValueError('bounded proposed administrative name required')
    candidates=catalog(raw);key=_normalize(name)
    exact=[c for c in candidates if _normalize(c.name)==key]
    matches=exact or [c for c in candidates if key in forms(c.name,c.level)]
    if re.search("[A-Za-z]['’][A-Za-z]",name):
        # A pinyin apostrophe is a syllable boundary (Xi'an differs from xian).
        requested=tuple(part for part in (_normalize(p) for p in re.split("['’]",name)) if part)
        matches=[c for c in matches if requested in {tuple(lazy_pinyin(label))
                 for label in (c.name,_base(c.name,c.level))}]
    translated=False
    if not matches and normalized_name is not None:
        normalized=_normalize(normalized_name)
        matches=[c for c in candidates if normalized in forms(c.name,c.level)]
        translated=bool(matches)
    province_unconfirmed=False
    if province is not None:
        hint=_normalize(province)
        filtered=[c for c in matches if hint in forms(c.province,'province')]
        if filtered:matches=filtered
        elif matches:province_unconfirmed=True
    if province is None and not translated and (key=='西安' or re.fullmatch(r"xi['’]an",name.strip(),re.I)):
        # This journey alias denotes the city when the catalogue confirms it.
        # Explicit district names and province hints keep their own resolution.
        xian=[c for c in matches if (c.adcode,c.name,c.level)==('610100','西安市','city')]
        if xian and all(c in xian or c.level=='district' for c in matches):
            matches=xian
    status='not_found' if not matches else 'ambiguous' if len(matches)>1 else 'confirmation_required' if translated or province_unconfirmed else 'resolved'
    if status in ('resolved','confirmation_required') and matches[0].level=='province' and matches[0].adcode not in {
            '110000','120000','310000','500000','810000','820000'}:
        status='needs_city'
    return dict(version=VERSION,status=status,requested_name=name,
                candidates=[asdict(c) for c in matches],
                source=dict(name='Amap Administrative Districts',endpoint=ENDPOINT,
                            parameters=PARAMETERS,raw_response_sha256=sha256(raw).hexdigest()))


async def catalog_response(key,guard,*,send_under_fence=None):
    loop=asyncio.get_running_loop()
    deadline=loop.time()+20
    writer=None
    try:
        async with asyncio.timeout_at(deadline):
            reader,writer=await asyncio.open_connection('restapi.amap.com',443,ssl=tls(),
                server_hostname='restapi.amap.com',limit=16384)
            target='/v3/config/district?'+urlencode({**PARAMETERS,'key':key})
            # Reuse the established narrow Amap reader. No URL logger, proxy,
            # cookie, redirect, TLS key log, retry or ambient HTTP hook.
            def write():
                if guard() is not True:raise BudgetUnknown('original city lookup authority unavailable')
                if loop.time()>=deadline:raise TimeoutError('original city lookup wire deadline exceeded')
                writer.write(('GET '+target+' HTTP/1.1\r\nHost: restapi.amap.com\r\nAccept: application/json\r\n'
                              'Accept-Encoding: identity\r\nConnection: close\r\n\r\n').encode('ascii'))
            if send_under_fence is None:write()
            else:await send_under_fence(write)
            await writer.drain()
            status,raw=await _read_response(reader,MAX_CATALOG_BYTES)
            if status!=200:raise BudgetUnknown('original city lookup HTTP outcome unavailable')
            return raw
    except (TimeoutError,OSError,ssl.SSLError,asyncio.IncompleteReadError,asyncio.LimitOverrunError,_WireFailure):
        raise BudgetUnknown('original city lookup transport unknown') from None
    finally:
        if writer is not None:writer.transport.abort()


def _similarity_score(a, b):
    """Return 0-100 similarity using RapidFuzz when installed, else stdlib SequenceMatcher."""
    try:
        from rapidfuzz import fuzz
        return float(fuzz.ratio(a, b))
    except ModuleNotFoundError:
        from difflib import SequenceMatcher
        return SequenceMatcher(None, a, b).ratio() * 100.0


def fuzzy_backend():
    """Return active typo-matching backend name ('rapidfuzz' or 'difflib')."""
    try:
        import rapidfuzz  # noqa: F401
        return 'rapidfuzz'
    except ModuleNotFoundError:
        return 'difflib'


def fuzzy_match_candidates(candidates, name, *, threshold=82.0, min_margin=8.0):
    """Conservative Latin foreign-spelling typo matcher (never runs on CJK or short tokens).

    Returns a single-item tuple `(candidate,)` only when the top candidate scores >= `threshold` and leads the
    runner-up by >= `min_margin`; otherwise returns `()` to avoid silent wrong-city picks.
    """
    if type(name) is not str:
        return ()
    query = _normalize(name)
    if len(query) < 4 or not query.isascii():
        return ()
    scored = []
    for candidate in candidates:
        best = max((_similarity_score(query, form) for form in forms(candidate.name, candidate.level) if form.isascii()),
                   default=0.0)
        if best >= threshold:
            scored.append((best, candidate))
    if not scored:
        return ()
    scored.sort(key=lambda item: (item[0], item[1].level == 'city'), reverse=True)
    top_score, top_candidate = scored[0]
    if len(scored) > 1 and (top_score - scored[1][0]) < min_margin:
        return ()
    return (top_candidate,)


def resolve_fuzzy(raw, name, province=None, normalized_name=None, *, threshold=82.0, min_margin=8.0):
    """Run strict `resolve()` first; only for unmatched ASCII Latin queries >= 4 chars apply conservative typo fallback.

    Fuzzy matches always return `status='confirmation_required'` with `fuzzy_backend` metadata so the caller never
    silently commits a misspelled city without traveler confirmation.
    """
    strict = resolve(raw, name, province=province, normalized_name=normalized_name)
    if strict['status'] != 'not_found':
        return strict
    candidates = catalog(raw)
    if province is not None:
        hint = _normalize(province)
        narrowed = tuple(c for c in candidates if hint in forms(c.province, 'province'))
        if narrowed:
            candidates = narrowed
    fuzzy = fuzzy_match_candidates(candidates, name, threshold=threshold, min_margin=min_margin)
    if not fuzzy:
        return strict
    return {
        **strict,
        'status': 'confirmation_required',
        'candidates': [asdict(fuzzy[0])],
        'match_kind': 'fuzzy',
        'fuzzy_backend': fuzzy_backend(),
    }


def fetch_catalog(key,guard):
    # Exactly one HTTP exchange after the original registered INTENT.
    if guard() is not True:raise BudgetUnknown('original city lookup authority unavailable')
    return asyncio.run(catalog_response(key,guard))
