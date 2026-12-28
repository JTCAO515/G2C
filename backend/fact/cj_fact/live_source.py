"""Narrow live data producers; the formal host owns admission and Meter dispatch.

No caller URL, auto redirect, credentials in results, applicability inference or
write authority. The frozen synthetic FACT-result.1 is not widened or relabeled.
"""
import asyncio
from datetime import date,datetime,timedelta,timezone
from hashlib import sha256
from html.parser import HTMLParser
import json
import logging
import socket
import ssl
import zlib
from urllib.parse import urlsplit
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

import certifi

from .acquisition import PinnedTarget
from .https_transport import PinnedHTTPSTransport
from .policy import FactFailure,SourcePolicy,public_addresses
from cj_strict_json import reject_duplicates
from cj_place.https_transport import _read_response,_WireFailure

NOTICE_URL='https://en.nia.gov.cn/n147418/n147463/c183412/content.html'
WEATHER_URL='https://restapi.amap.com/v3/weather/weatherInfo'
WEATHER_STALE_HOURS=24
ECB_HOST='www.ecb.europa.eu'
ECB_PATH='/stats/eurofxref/eurofxref-daily.xml'
ECB_URL='https://'+ECB_HOST+ECB_PATH
PAGE_POLICY=SourcePolicy(('https://en.nia.gov.cn',),262144,1024,0,20,24,16384)
PAGE_FAILURE_CODES=frozenset(('invalid_dns_answer','non_public_dns_answer',
    'original_page_authority_invalid','original_source_authority_invalid','timeout',
    'tls_certificate_invalid','https_exchange_failed','peer_not_pinned',
    'unsupported_tls_protocol','unsupported_http_response','header_limit',
    'duplicate_response_header','ambiguous_body_framing','unsupported_content_type',
    'encoded_body_rejected','body_limit','response_closed','wire_read_limit',
    'wire_byte_limit','chunk_limit','http_trailers_rejected','malformed_http_body',
    'https_body_failed','public_page_status_unavailable','public_page_excerpt_unavailable',
    'public_page_body_limit','public_page_gzip_invalid','public_page_gzip_truncated','public_page_gzip_trailing'))


def tls():
    context=ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.load_verify_locations(cafile=certifi.where())
    context.minimum_version=ssl.TLSVersion.TLSv1_2
    context.set_alpn_protocols(['http/1.1'])
    return context


class _Excerpts(HTMLParser):
    def __init__(self,raw):
        super().__init__(convert_charrefs=False)
        self.raw=raw;self.hidden=0;self.parts=[]
    def handle_starttag(self,tag,attrs):
        if tag in ('script','style','noscript'):self.hidden+=1
    def handle_endtag(self,tag):
        if tag in ('script','style','noscript') and self.hidden:self.hidden-=1
    def handle_data(self,value):
        text=value.strip()
        if not self.hidden and len(text)>=20 and len(self.parts)<12:
            start=self.raw.find(text)
            if start>=0:self.parts.append(dict(text=text[:512],start=start,end=start+len(text[:512])))


async def public_page(*,guard,after_send=None,send_under_fence=None):
    loop=asyncio.get_running_loop();deadline=loop.time()+PAGE_POLICY.timeout_seconds
    host=urlsplit(NOTICE_URL).hostname
    phase='dns';status='UNKNOWN';body=bytearray()
    try:
        async with asyncio.timeout_at(deadline):
            records=await loop.getaddrinfo(host,443,type=socket.SOCK_STREAM)
            addresses=public_addresses(tuple(dict.fromkeys(row[4][0] for row in records)))
            phase='https_exchange'
            transport=PinnedHTTPSTransport(PAGE_POLICY,tls_context=tls(),max_header_bytes=16384,
                max_wire_bytes=524288,max_reads=512,allow_html=True,before_send=guard,allow_gzip=True,
                **({"after_send":after_send} if after_send is not None else {}),
                **({"send_under_fence":send_under_fence} if send_under_fence is not None else {}))
            if guard() is not True:raise FactFailure('original_page_authority_invalid')
            response=await transport(PinnedTarget(NOTICE_URL,host,addresses,PAGE_POLICY.max_bytes,deadline))
            try:
                phase='http_status';status=response.status
                if status!=200:raise FactFailure('public_page_status_unavailable')
                phase='body'
                decoder=zlib.decompressobj(16+zlib.MAX_WBITS) if response.content_encoding.lower()=='gzip' else None
                async for chunk in response.body:
                    if decoder is None:body.extend(chunk)
                    else:
                        try:body.extend(decoder.decompress(chunk,PAGE_POLICY.max_bytes-len(body)+1))
                        except zlib.error:raise FactFailure('public_page_gzip_invalid') from None
                        if len(body)>PAGE_POLICY.max_bytes:raise FactFailure('public_page_body_limit')
                        if decoder.unused_data:raise FactFailure('public_page_gzip_trailing')
                if decoder is not None and not decoder.eof:raise FactFailure('public_page_gzip_truncated')
            finally:await response.close()
        phase='utf8';raw=bytes(body);text=raw.decode('utf8',errors='strict')
        phase='excerpt';parser=_Excerpts(text);parser.feed(text)
        if not parser.parts:raise FactFailure('public_page_excerpt_unavailable')
    except (FactFailure,TimeoutError,OSError,UnicodeError,ValueError) as error:
        # Only fixed internal codes and counts. Never stringify an arbitrary
        # transport exception, URL, response header/body, address, or credential.
        reason=('timeout' if isinstance(error,TimeoutError) else
                'utf8_invalid' if isinstance(error,UnicodeError) else
                'transport_error' if isinstance(error,OSError) else 'other')
        if isinstance(error,FactFailure) and error.args and type(error.args[0]) is str:
            reason=error.args[0] if error.args[0] in PAGE_FAILURE_CODES else 'other'
        logging.getLogger('cj_provider.audit').warning(
            'M4_FACT_PAGE_UNKNOWN phase=%s reason=%s http_status=%s observed_body_bytes=%s',
            phase,reason,status,len(body))
        raise
    return dict(source_url=NOTICE_URL,retrieved_at=datetime.now(timezone.utc).isoformat(),
        original_sha256=sha256(raw).hexdigest(),original_bytes=len(raw),excerpts=parser.parts,
        status='unknown',reason='source_excerpts_only_dates_region_and_eligibility_not_verified')


async def _weather_exchange(key,guard,*,adcode='110000',after_send=None,send_under_fence=None):
    loop=asyncio.get_running_loop()
    deadline=loop.time()+20
    writer=None
    try:
        async with asyncio.timeout_at(deadline):
            reader,writer=await asyncio.open_connection('restapi.amap.com',443,ssl=tls(),server_hostname='restapi.amap.com',limit=16384)
            target='/v3/weather/weatherInfo?'+urlencode(dict(key=key,city=adcode,extensions='all',output='JSON'))
            # Use the existing narrow wire reader, without HTTPX's URL logging.
            # This request has no cookie, proxy, redirect, retry or ambient hook.
            payload=('GET '+target+' HTTP/1.1\r\nHost: restapi.amap.com\r\nAccept: application/json\r\nAccept-Encoding: identity\r\nConnection: close\r\n\r\n').encode('ascii')
            def write():
                if guard() is not True:raise FactFailure('original_weather_authority_invalid')
                if loop.time()>=deadline:raise FactFailure('weather_transport_unknown')
                writer.write(payload)
            if send_under_fence is None:write()
            else:await send_under_fence(write)
            await writer.drain()
            if after_send is not None:
                await after_send()
            status,raw=await _read_response(reader,65536)
            if status!=200:raise FactFailure('weather_http_response_unavailable')
            return raw
    except (TimeoutError,OSError,ssl.SSLError,_WireFailure):
        raise FactFailure('weather_transport_unknown') from None
    finally:
        if writer is not None:writer.transport.abort()


def _beijing_weather_query(query):
    if query.fact_key!='weather' or query.region not in ('beijing','110000','北京'):
        raise FactFailure('M4_beijing_weather_only')
    if dict(query.conditions).get('calendar_timezone','Asia/Shanghai')!='Asia/Shanghai':
        raise FactFailure('weather_calendar_timezone_unavailable')


def parse_weather_reporttime(reporttime,calendar_timezone='Asia/Shanghai'):
    """Parse supplier reporttime (e.g. '2026-12-09 07:30:00' or ISO-8601) into a tz-aware datetime, or None."""
    if not isinstance(reporttime,str):
        return None
    raw=reporttime.strip()
    if not raw or raw.upper()=='UNKNOWN':
        return None
    try:
        tz=ZoneInfo(calendar_timezone or 'Asia/Shanghai')
    except Exception:
        tz=timezone(timedelta(hours=8))
    try:
        dt=datetime.fromisoformat(raw.replace('Z','+00:00'))
        return dt if dt.tzinfo is not None else dt.replace(tzinfo=tz)
    except ValueError:
        pass
    for fmt in ('%Y-%m-%d %H:%M:%S','%Y-%m-%d %H:%M'):
        try:
            return datetime.strptime(raw,fmt).replace(tzinfo=tz)
        except ValueError:
            continue
    return None


def _parse_fetched_at(fetched_at):
    if isinstance(fetched_at,datetime):
        return fetched_at if fetched_at.tzinfo is not None else fetched_at.replace(tzinfo=timezone.utc)
    if not isinstance(fetched_at,str) or not fetched_at.strip():
        return None
    try:
        dt=datetime.fromisoformat(fetched_at.strip().replace('Z','+00:00'))
        return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def _coerce_day(value):
    if isinstance(value,date) and not isinstance(value,datetime):
        return value
    if isinstance(value,datetime):
        return value.date()
    return date.fromisoformat(str(value))


def evaluate_weather_coverage(
    start_date,
    end_date,
    forecasts,
    *,
    provider_reporttime=None,
    fetched_at=None,
    calendar_timezone='Asia/Shanghai',
    stale_after_hours=WEATHER_STALE_HOURS,
):
    """Classify each requested date as `observed`, `stale`, or `missing` and separate `reported_at` vs `fetched_at`.

    Overall `status` is `'observed'` ONLY when every requested day is present and fresh (0 missing, 0 stale).
    """
    start=_coerce_day(start_date)
    end=_coerce_day(end_date)
    req_dates=[]
    if start<=end:
        cursor=start
        while cursor<=end:
            req_dates.append(cursor)
            cursor+=timedelta(days=1)

    by_date={}
    for item in (forecasts or ()):
        if isinstance(item,dict) and isinstance(item.get('date'),str):
            try:
                day_key=date.fromisoformat(item['date']).isoformat()
            except ValueError:
                continue
            by_date[day_key]=item

    raw_report=provider_reporttime.strip() if isinstance(provider_reporttime,str) and provider_reporttime.strip() else None
    reported_at=None if (raw_report is None or raw_report.upper()=='UNKNOWN') else raw_report
    fetched_iso=fetched_at.isoformat() if isinstance(fetched_at,datetime) else (fetched_at if isinstance(fetched_at,str) and fetched_at.strip() else None)
    reported_dt=parse_weather_reporttime(reported_at,calendar_timezone)
    fetched_dt=_parse_fetched_at(fetched_at)

    report_stale_reason=None
    if reported_dt is None:
        report_stale_reason='provider_reporttime_missing'
    elif fetched_dt is not None:
        age_seconds=(fetched_dt.astimezone(timezone.utc)-reported_dt.astimezone(timezone.utc)).total_seconds()
        if age_seconds>stale_after_hours*3600:
            report_stale_reason='report_older_than_24h'

    try:
        cal_tz=ZoneInfo(calendar_timezone or 'Asia/Shanghai')
    except Exception:
        cal_tz=timezone(timedelta(hours=8))
    reported_local_day=reported_dt.astimezone(cal_tz).date() if reported_dt is not None else None
    fetched_local_day=fetched_dt.astimezone(cal_tz).date() if fetched_dt is not None else None

    day_coverage=[]
    observed_days=0
    stale_days=0
    missing_dates=[]
    stale_dates=[]
    for req_day in req_dates:
        iso=req_day.isoformat()
        if iso not in by_date:
            day_coverage.append(dict(date=iso,status='missing'))
            missing_dates.append(iso)
            continue
        day_stale_reason=report_stale_reason
        if day_stale_reason is None:
            if (reported_local_day is not None and req_day<reported_local_day) or (
                fetched_local_day is not None and req_day<fetched_local_day
            ):
                day_stale_reason='forecast_day_in_past'
        if day_stale_reason is not None:
            day_coverage.append(dict(date=iso,status='stale',reason=day_stale_reason))
            stale_days+=1
            stale_dates.append(iso)
        else:
            day_coverage.append(dict(date=iso,status='observed'))
            observed_days+=1

    covered_days=observed_days+stale_days
    missing_days=len(missing_dates)
    if covered_days==0:
        overall_status='unknown'
    elif missing_days>0:
        overall_status='partial'
    elif stale_days>0:
        overall_status='stale'
    else:
        overall_status='observed'

    coverage=dict(
        requested_days=len(req_dates),
        observed_days=observed_days,
        stale_days=stale_days,
        missing_days=missing_days,
        missing_dates=missing_dates,
        stale_dates=stale_dates,
        complete=(len(req_dates)>0 and missing_days==0 and stale_days==0),
    )
    return dict(
        status=overall_status,
        reported_at=reported_at,
        fetched_at=fetched_iso,
        day_coverage=day_coverage,
        coverage=coverage,
    )


def _weather_result(query,key,raw,adcode,city=None,*,fetched_at=None):
    if key.encode() in raw:raise FactFailure('weather_secret_echo_rejected')
    value=json.loads(raw.decode('utf8'),object_pairs_hook=reject_duplicates(FactFailure,'weather_duplicate_field'))
    if key in json.dumps(value,ensure_ascii=False):raise FactFailure('weather_secret_echo_rejected')
    if type(value) is not dict or value.get('status')!='1' or value.get('infocode')!='10000' or value.get('count')!='1':
        raise FactFailure('weather_provider_result_unavailable')
    forecasts=value.get('forecasts')
    if type(forecasts) is not list or len(forecasts)!=1 or type(forecasts[0]) is not dict or forecasts[0].get('adcode')!=adcode:
        raise FactFailure('weather_region_mismatch')
    forecast=forecasts[0];casts=forecast.get('casts')
    if type(casts) is not list or not 1<=len(casts)<=4:raise FactFailure('weather_forecast_invalid')
    observed=[]
    for day in casts:
        if type(day) is not dict or type(day.get('date')) is not str:raise FactFailure('weather_forecast_invalid')
        d=date.fromisoformat(day['date'])
        if query.dates.start<=d<=query.dates.end:observed.append(day)
    fetched_iso=(fetched_at.isoformat() if isinstance(fetched_at,datetime)
                 else (fetched_at if isinstance(fetched_at,str) else datetime.now(timezone.utc).isoformat()))
    raw_reporttime=forecast.get('reporttime','UNKNOWN')
    cal_tz='Asia/Shanghai' if city is None else city.timezone
    evaluated=evaluate_weather_coverage(
        query.dates.start,
        query.dates.end,
        observed,
        provider_reporttime=raw_reporttime,
        fetched_at=fetched_iso,
        calendar_timezone=cal_tz,
    )
    reason_map={
        'observed':'provider_forecast_not_future_guarantee',
        'partial':'partial_forecast_coverage',
        'stale':'stale_provider_forecast',
        'unknown':'forecast_unavailable_for_requested_dates',
    }
    return dict(
        source_url=WEATHER_URL,
        retrieved_at=fetched_iso,
        fetched_at=evaluated['fetched_at'],
        reported_at=evaluated['reported_at'],
        original_sha256=sha256(raw).hexdigest(),
        provider_reporttime=raw_reporttime,
        region_adcode=adcode,
        calendar_timezone=cal_tz,
        forecasts=observed,
        day_coverage=evaluated['day_coverage'],
        coverage=evaluated['coverage'],
        **({'city_name':city.name} if city is not None else {}),
        status=evaluated['status'],
        reason=reason_map[evaluated['status']],
        actual_cost_cny='UNKNOWN',
    )



def weather(query,key,*,guard):
    _beijing_weather_query(query)
    return _weather_result(query,key,asyncio.run(_weather_exchange(key,guard)), '110000')


def weather_for_adcode(query,key,*,guard):
    """Original city-bound forecast; never substitutes another city's data."""
    city=query.city
    raw=asyncio.run(_weather_exchange(key,guard,adcode=city.adcode))
    return _weather_result(query,key,raw,city.adcode,city)


async def weather_response(query,key,*,guard,national,send_under_fence):
    city=query.city if national else None
    if city is None:
        _beijing_weather_query(query)
    adcode='110000' if city is None else city.adcode
    body=await _weather_exchange(key,guard,adcode=adcode,send_under_fence=send_under_fence)
    return _weather_result(query,key,body,adcode,city)


async def ecb_reference(*,guard,after_send=None,send_under_fence=None):
    """The ECB's daily euro reference rates, as the raw XML bytes the caller parses (#2735 F3-c).

    Free, public, no credential: one fixed host and path, no redirect, cookie, proxy or retry. The request is written
    under the caller's fence like the weather one. Every failure after the write may have reached the supplier, so it
    is the same unknown outcome (FactFailure) and the caller never retries it.
    """
    loop=asyncio.get_running_loop()
    deadline=loop.time()+20
    writer=None
    try:
        async with asyncio.timeout_at(deadline):
            reader,writer=await asyncio.open_connection(ECB_HOST,443,ssl=tls(),server_hostname=ECB_HOST,limit=16384)
            payload=('GET '+ECB_PATH+' HTTP/1.1\r\nHost: '+ECB_HOST+'\r\nAccept: application/xml\r\n'
                     'Accept-Encoding: identity\r\nConnection: close\r\n\r\n').encode('ascii')
            def write():
                if guard() is not True:raise FactFailure('original_ecb_authority_invalid')
                if loop.time()>=deadline:raise FactFailure('ecb_transport_unknown')
                writer.write(payload)
            if send_under_fence is None:write()
            else:await send_under_fence(write)
            await writer.drain()
            if after_send is not None:
                await after_send()
            status,raw=await _read_response(reader,65536)
            if status!=200:raise FactFailure('ecb_http_response_unavailable')
            return raw
    except (TimeoutError,OSError,ssl.SSLError,_WireFailure):
        raise FactFailure('ecb_transport_unknown') from None
    finally:
        if writer is not None:writer.transport.abort()
