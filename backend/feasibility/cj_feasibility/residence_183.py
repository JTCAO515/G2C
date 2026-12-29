"""Build 112-B (#B04 G2C Living): Residence permit renewal & 183-day calendar-year stay calculator.

Pure, deterministic, zero-PII module (no database, HTTP, model, clock, or environment reads).
Supports:
  1. Z / X / Q / S residence permit expiration tracking with mandatory 30-day advance renewal reminders
     (PRC Exit-Entry Administration Law Art. 32 requires renewal application at least 30 days prior).
  2. Calendar-year 183-day cumulative stay calculator across arbitrary entry/exit intervals (merges
     overlapping intervals, clips accurately to Jan 1..Dec 31 including leap years, computes both
     conservative inclusive calendar days and optional full-24h interior days, and projects the exact
     Day-183 date when an open-ended current stay is in progress).
  3. Honest compliance disclosures across all 8 runtime languages (`zh`, `en`, `fr`, `ja`, `ru`, `es`,
     `ko`, `de`) plus a fail-closed validator that rejects claims of a PRC digital nomad visa, local
     employment on 30-day visa-free entry, or licensed legal/tax advice guarantees.

Nothing in this module stores, transmits, or logs passport numbers, permit numbers, or personal names.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
import re
from types import MappingProxyType
from typing import Iterable, Literal, Mapping, Sequence

VERSION = 'LIVING-RESIDENCE-183.1'
REMINDER_VERSION = 'REMINDER-TRIGGER.1'
BEIJING = timezone(timedelta(hours=8))
MORNING_HOUR = 9

RENEWAL_LEAD_DAYS = 30
RENEWAL_WARNING_DAYS: tuple[int, ...] = (60, 30, 14, 7, 1, 0)
TAX_RESIDENCY_THRESHOLD_DAYS = 183
TAX_WARNING_MILESTONES: tuple[int, ...] = (120, 150, 170, 183)

PermitCategory = Literal['Z', 'X', 'Q', 'S']
RESIDENCE_PERMIT_CATEGORIES: tuple[PermitCategory, ...] = ('Z', 'X', 'Q', 'S')
_PERMIT_ALIASES: Mapping[str, PermitCategory] = MappingProxyType({
    'Z': 'Z',
    'Z-WORK': 'Z',
    'WORK': 'Z',
    'X': 'X',
    'X1': 'X',
    'STUDY': 'X',
    'Q': 'Q',
    'Q1': 'Q',
    'FAMILY': 'Q',
    'S': 'S',
    'S1': 'S',
    'PRIVATE': 'S',
})

SUPPORTED_LOCALES: frozenset[str] = frozenset(('zh', 'en', 'fr', 'ja', 'ru', 'es', 'ko', 'de'))

PermitRenewalStatus = Literal['valid', 'upcoming_soon', 'renewal_window', 'urgent', 'expired']
TaxStayStatus = Literal['low', 'approaching', 'warning', 'critical', 'threshold_reached']

# Honest compliance notices across all 8 supported languages (zero digital nomad visa / non-legal-tax).
NO_DIGITAL_NOMAD_VISA_NOTICE: Mapping[str, str] = MappingProxyType({
    'en': (
        'Honest compliance notice: Mainland China currently has no dedicated digital nomad visa. '
        '30-day visa-free entry and 240-hour transit exemptions do not authorize local employment '
        'or working for a Mainland China employer. Always hold the proper Z work permit and '
        'residence permit before taking local employment.'
    ),
    'zh': (
        '诚实合规提示：中国目前没有专门的“数字游民签证”。30 天免签与 240 小时过境免签均不可从事中国境内本地受雇工作；'
        '在华受雇工作须依法取得 Z 字签证、外国人工作许可证及相应居留许可。'
    ),
    'fr': (
        'Avis de conformité : la Chine continentale ne propose pas de visa spécifique pour nomades '
        'numériques. L’entrée sans visa de 30 jours n’autorise pas un emploi local en Chine ; un visa '
        'de travail Z et un permis de résidence valides sont requis pour tout emploi sur place.'
    ),
    'ja': (
        'コンプライアンス案内：中国本土には専用のデジタルノマドビザはありません。30日間ビザ免除での入国では'
        '中国国内での現地就労は認められません。現地就労にはZビザ・就労許可および居留許可が必要です。'
    ),
    'ru': (
        'Честное уведомление о правилах: в материковом Китае нет специальной визы цифрового кочевника. '
        '30-дневный безвизовый въезд не даёт права на местное трудоустройство в Китае — для работы '
        'необходимы рабочая виза Z, разрешение на работу и вид на жительство.'
    ),
    'es': (
        'Aviso de cumplimiento: China continental no cuenta con un visado específico para nómadas '
        'digitales. La entrada sin visado de 30 días no autoriza el empleo local en China; trabajar '
        'localmente requiere visado Z, permiso de trabajo y permiso de residencia.'
    ),
    'ko': (
        '정직한 규정 안내: 중국 본토에는 전용 디지털 노마드 비자가 없습니다. 30일 무비자 입국으로는 '
        '중국 현지 고용 근무를 할 수 없으며, 현지 취업 시 반드시 Z 비자·취업허가증·거류허가가 필요합니다.'
    ),
    'de': (
        'Ehrlicher Compliance-Hinweis: Festlandchina bietet derzeit kein spezielles Digital-Nomad-Visum an. '
        'Die 30-tägige visumfreie Einreise berechtigt nicht zu einer lokalen Beschäftigung in China; '
        'hierfür sind ein Z-Visum, eine Arbeitserlaubnis und eine Aufenthaltserlaubnis erforderlich.'
    ),
})

NON_LEGAL_NON_TAX_DISCLAIMER: Mapping[str, str] = MappingProxyType({
    'en': (
        'Informational reference only — not licensed legal, immigration, or tax advice. '
        'Go2China is not a law firm, immigration agency, or certified tax advisor. '
        'Confirm your exact stay days, 183-day tax residency status, and permit renewal documents '
        'with local Exit-Entry Administration, tax authorities, or a licensed professional.'
    ),
    'zh': (
        '免责声明：本追踪与提醒工具仅作个人日程规划与中英对照信息辅助，不构成中国执业律师、移民代理或注册税务师意见。'
        '请以当地出入境管理部门、税务机关或持牌专业人士核定为准。'
    ),
    'fr': (
        'À titre purement informatif : cet outil ne constitue pas un conseil juridique, migratoire '
        'ou fiscal agréé. Vérifiez toujours votre statut fiscal (seuil des 183 jours) et vos '
        'démarches auprès des autorités locales ou d’un professionnel agréé.'
    ),
    'ja': (
        '情報提供のみを目的としており、弁護士・行政書士・税理士による法的・税務アドバイスではありません。'
        '183日居住者判定や居留許可の更新要件は、必ず出入国管理局・税務当局または専門家にご確認ください。'
    ),
    'ru': (
        'Только для справки — не является лицензированной юридической, миграционной или налоговой '
        'консультацией. Уточняйте статус налогового резидента (183 дня) и требования продления '
        'ВНЖ в миграционной службе, налоговых органах или у лицензированного специалиста.'
    ),
    'es': (
        'Solo con fines informativos: no constituye asesoramiento legal, migratorio ni fiscal '
        'profesional. Confirma tu residencia fiscal de 183 días y los requisitos de renovación '
        'ante inmigración, autoridades fiscales o un profesional colegiado.'
    ),
    'ko': (
        '정보 참고용이며 공인된 법률·이민·세무 자문이 아닙니다. 183일 세법상 거주자 여부와 '
        '거류허가 갱신 요건은 반드시 현지 출입국 당국·세무 기관 또는 공인 전문가에게 확인하세요.'
    ),
    'de': (
        'Nur zu Informationszwecken — keine zugelassene Rechts-, Einwanderungs- oder Steuerberatung. '
        'Prüfe deinen 183-Tage-Steuerstatus und Verlängerungsunterlagen stets bei der zuständigen '
        'Behörde oder bei zugelassenen Fachleuten.'
    ),
})

PERMIT_CATEGORY_LABELS: Mapping[PermitCategory, Mapping[str, str]] = MappingProxyType({
    'Z': MappingProxyType({
        'en': 'Work Residence Permit (Z)',
        'zh': '工作类居留许可（Z 签）',
        'fr': 'Permis de résidence travail (Z)',
        'ja': '就労居留許可（Z）',
        'ru': 'Рабочий ВНЖ (Z)',
        'es': 'Permiso de residencia por trabajo (Z)',
        'ko': '취업 거류허가 (Z)',
        'de': 'Aufenthaltserlaubnis Arbeit (Z)',
    }),
    'X': MappingProxyType({
        'en': 'Study Residence Permit (X / X1)',
        'zh': '学习类居留许可（X / X1 签）',
        'fr': 'Permis de résidence études (X / X1)',
        'ja': '留学居留許可（X / X1）',
        'ru': 'Учебный ВНЖ (X / X1)',
        'es': 'Permiso de residencia por estudios (X / X1)',
        'ko': '유학 거류허가 (X / X1)',
        'de': 'Aufenthaltserlaubnis Studium (X / X1)',
    }),
    'Q': MappingProxyType({
        'en': 'Family Reunion Residence Permit (Q / Q1)',
        'zh': '团聚类居留许可（Q / Q1 签）',
        'fr': 'Permis de résidence regroupement familial (Q / Q1)',
        'ja': '親族訪問・団らん居留許可（Q / Q1）',
        'ru': 'Семейный ВНЖ (Q / Q1)',
        'es': 'Permiso de residencia familiar (Q / Q1)',
        'ko': '가족 결합 거류허가 (Q / Q1)',
        'de': 'Aufenthaltserlaubnis Familie (Q / Q1)',
    }),
    'S': MappingProxyType({
        'en': 'Private Affairs Residence Permit (S / S1)',
        'zh': '私人事务类居留许可（S / S1 签）',
        'fr': 'Permis de résidence affaires privées (S / S1)',
        'ja': '私用・随伴居留許可（S / S1）',
        'ru': 'ВНЖ по личным делам (S / S1)',
        'es': 'Permiso de residencia asuntos privados (S / S1)',
        'ko': '개인 사유 거류허가 (S / S1)',
        'de': 'Aufenthaltserlaubnis Privatangelegenheiten (S / S1)',
    }),
})

# Fail-closed guard rejecting unlawful work encouragement or fake digital nomad visa claims.
_PROHIBITED_COMPLIANCE_RE = re.compile(
    r'(?:'
    r'打黑工|黑工攻略|免签打黑工|免签可(?:以)?(?:在华|中国|境内|本地){0,2}(?:合法)?(?:打工|受雇|工作)|'
    r'中国(?:已推出|官方|专门)数字游民签证|包过居留许可|保证免税|执业律师法律意见书|注册税务师正式鉴证|'
    r'\b(?:work\s+locally\s+on\s+(?:a\s+)?30[- ]?day\s+visa[- ]?free|'
    r'china\s+offers\s+(?:a\s+)?digital\s+nomad\s+visa|'
    r'official\s+china\s+digital\s+nomad\s+visa|'
    r'work\s+without\s+(?:a\s+)?work\s+permit\s+in\s+china|'
    r'guaranteed\s+tax\s+exemption|'
    r'binding\s+legal\s+advice)\b'
    r')',
    re.IGNORECASE,
)


class ResidenceComplianceError(ValueError):
    """Raised fail-closed when input violates honest visa/work/legal compliance rules."""


def normalize_locale(raw: str | None) -> str:
    code = (raw or 'en').strip().lower()
    if code.startswith('zh'):
        return 'zh'
    short = code.split('-')[0].split('_')[0]
    return short if short in SUPPORTED_LOCALES else 'en'


def normalize_permit_category(raw: str) -> PermitCategory:
    if not isinstance(raw, str):
        raise ValueError('permit_type_invalid')
    key = raw.strip().upper()
    resolved = _PERMIT_ALIASES.get(key)
    if resolved is None:
        raise ValueError(f'unsupported_permit_type: {raw!r}')
    return resolved


def assert_honest_living_compliance(text: str) -> None:
    """Reject strings encouraging unauthorized local work or falsely claiming a China digital nomad visa."""
    if not isinstance(text, str):
        raise ResidenceComplianceError('compliance_text_must_be_str')
    if _PROHIBITED_COMPLIANCE_RE.search(text):
        raise ResidenceComplianceError(
            'prohibited_living_compliance_claim: never encourage local employment on visa-free entry '
            'or claim China has a dedicated digital nomad visa or licensed legal/tax guarantee'
        )


def compliance_notices(locale: str = 'en') -> dict[str, object]:
    """Return structured honest compliance disclosures in the requested locale (all 8 languages)."""
    loc = normalize_locale(locale)
    return {
        'locale': loc,
        'china_has_digital_nomad_visa': False,
        'visa_free_30_allows_local_employment': False,
        'is_legal_or_tax_advice': False,
        'no_digital_nomad_visa_notice': NO_DIGITAL_NOMAD_VISA_NOTICE[loc],
        'non_legal_non_tax_disclaimer': NON_LEGAL_NON_TAX_DISCLAIMER[loc],
    }


def _require_date(value: date, label: str) -> date:
    if type(value) is not date:
        raise TypeError(f'{label} must be datetime.date')
    return value


@dataclass(frozen=True)
class StayInterval:
    """One stay interval in Mainland China (`exit_date=None` means currently in Mainland China)."""
    entry_date: date
    exit_date: date | None = None

    def __post_init__(self) -> None:
        _require_date(self.entry_date, 'entry_date')
        if self.exit_date is not None:
            _require_date(self.exit_date, 'exit_date')
            if self.exit_date < self.entry_date:
                raise ValueError('exit_date_before_entry_date')


@dataclass(frozen=True)
class TaxStayReport:
    """Calendar-year 183-day cumulative stay evaluation (zero PII)."""
    calendar_year: int
    as_of: date
    cumulative_days: int
    full_24h_interior_days: int
    threshold_days: int
    days_remaining_before_183: int
    reached_183: bool
    status: TaxStayStatus
    currently_in_china: bool
    projected_183_date: date | None
    merged_interval_count: int
    notices: Mapping[str, object]

    def to_dict(self) -> dict[str, object]:
        return {
            'version': VERSION,
            'calendar_year': self.calendar_year,
            'as_of': self.as_of.isoformat(),
            'cumulative_days': self.cumulative_days,
            'full_24h_interior_days': self.full_24h_interior_days,
            'threshold_days': self.threshold_days,
            'days_remaining_before_183': self.days_remaining_before_183,
            'reached_183': self.reached_183,
            'status': self.status,
            'currently_in_china': self.currently_in_china,
            'projected_183_date': self.projected_183_date.isoformat() if self.projected_183_date else None,
            'merged_interval_count': self.merged_interval_count,
            'notices': dict(self.notices),
        }


@dataclass(frozen=True)
class PermitRenewalReport:
    """Z / X / Q / S residence permit expiration & 30-day advance renewal evaluation (zero PII)."""
    permit_type: PermitCategory
    permit_label: str
    expiry_date: date
    as_of: date
    lead_days: int
    days_remaining: int
    recommended_apply_by: date
    renewal_window_open: bool
    is_expired: bool
    status: PermitRenewalStatus
    reminders: tuple[dict[str, object], ...]
    notices: Mapping[str, object]

    def to_dict(self) -> dict[str, object]:
        return {
            'version': VERSION,
            'permit_type': self.permit_type,
            'permit_label': self.permit_label,
            'expiry_date': self.expiry_date.isoformat(),
            'as_of': self.as_of.isoformat(),
            'lead_days': self.lead_days,
            'days_remaining': self.days_remaining,
            'recommended_apply_by': self.recommended_apply_by.isoformat(),
            'renewal_window_open': self.renewal_window_open,
            'is_expired': self.is_expired,
            'status': self.status,
            'reminders': list(self.reminders),
            'notices': dict(self.notices),
        }


def _merge_spans(spans: Sequence[tuple[date, date]]) -> list[tuple[date, date]]:
    if not spans:
        return []
    ordered = sorted(spans, key=lambda pair: (pair[0], pair[1]))
    merged: list[tuple[date, date]] = [ordered[0]]
    for start, end in ordered[1:]:
        prev_start, prev_end = merged[-1]
        if start <= prev_end + timedelta(days=1):
            merged[-1] = (prev_start, max(prev_end, end))
        else:
            merged.append((start, end))
    return merged


def calculate_183_day_stay(
    intervals: Iterable[StayInterval],
    *,
    calendar_year: int,
    as_of: date,
    locale: str = 'en',
) -> TaxStayReport:
    """Compute cumulative days in Mainland China during `calendar_year` as of `as_of`.

    - Counts conservative inclusive calendar days (entry day and exit day both counted) so residents
      never underestimate proximity to the 183-day PRC IIT threshold.
    - Also computes `full_24h_interior_days` (excluding entry/exit boundary days that were strictly
      within `calendar_year`, matching MOF/STA Announcement 2019 No. 35 informational reference).
    - Overlapping or back-to-back intervals are merged before summing so days are never double-counted.
    - Open-ended intervals (`exit_date=None`) count up through `min(as_of, Dec 31)` when `entry_date <= as_of`.
    """
    if type(calendar_year) is not int or not (2000 <= calendar_year <= 2100):
        raise ValueError('calendar_year_invalid')
    _require_date(as_of, 'as_of')

    # Materialize once so generator/iterator inputs are never exhausted across passes.
    raw_list = list(intervals)
    for interval in raw_list:
        if not isinstance(interval, StayInterval):
            raise TypeError('interval must be StayInterval')

    year_start = date(calendar_year, 1, 1)
    year_end = date(calendar_year, 12, 31)
    effective_cap = min(year_end, as_of)

    clipped_spans: list[tuple[date, date]] = []
    full_24h_spans: list[tuple[date, date]] = []
    full_24h_cap = min(year_end, as_of - timedelta(days=1))

    currently_in_china = False
    has_open_active_stay = False
    max_active_planned_exit: date | None = None

    for interval in raw_list:
        if interval.entry_date <= as_of and (interval.exit_date is None or interval.exit_date > as_of):
            currently_in_china = True
            if interval.exit_date is None:
                has_open_active_stay = True
            else:
                if max_active_planned_exit is None or interval.exit_date > max_active_planned_exit:
                    max_active_planned_exit = interval.exit_date

        # Conservative inclusive calendar-day span clipped to [year_start, min(year_end, as_of)].
        if interval.exit_date is None:
            if interval.entry_date > as_of:
                continue
            end = effective_cap
        else:
            end = min(interval.exit_date, effective_cap)
        start = max(interval.entry_date, year_start)
        if start <= end:
            clipped_spans.append((start, end))

        # Strict unbridged full-24h interior days (MOF/STA Announcement 2019 No. 35 reference):
        # A day d counts only if strictly inside a single raw stay (entry < d < exit) AND already
        # fully elapsed (d < as_of). Adjacent or same-day exit/re-entry stays are NEVER bridged.
        interior_start = max(year_start, interval.entry_date + timedelta(days=1))
        if interval.exit_date is None:
            interior_end = full_24h_cap
        else:
            interior_end = min(full_24h_cap, interval.exit_date - timedelta(days=1))
        if interior_start <= interior_end:
            full_24h_spans.append((interior_start, interior_end))

    merged = _merge_spans(clipped_spans)
    cumulative_days = sum((end - start).days + 1 for start, end in merged)

    # Deduplicate overlapping full-24h interior intervals (without bridging gaps on exit/entry days).
    merged_full_24h = _merge_spans(full_24h_spans)
    full_24h_days = sum((end - start).days + 1 for start, end in merged_full_24h)

    days_remaining = max(0, TAX_RESIDENCY_THRESHOLD_DAYS - cumulative_days)
    reached_183 = cumulative_days >= TAX_RESIDENCY_THRESHOLD_DAYS

    if reached_183:
        status: TaxStayStatus = 'threshold_reached'
    elif cumulative_days >= 170:
        status = 'critical'
    elif cumulative_days >= 150:
        status = 'warning'
    elif cumulative_days >= 120:
        status = 'approaching'
    else:
        status = 'low'

    projected_183_date: date | None = None
    if not reached_183 and currently_in_china and as_of.year == calendar_year:
        candidate = as_of + timedelta(days=days_remaining)
        projection_limit = year_end if has_open_active_stay else min(year_end, max_active_planned_exit or year_end)
        if candidate <= projection_limit:
            projected_183_date = candidate

    return TaxStayReport(
        calendar_year=calendar_year,
        as_of=as_of,
        cumulative_days=cumulative_days,
        full_24h_interior_days=full_24h_days,
        threshold_days=TAX_RESIDENCY_THRESHOLD_DAYS,
        days_remaining_before_183=days_remaining,
        reached_183=reached_183,
        status=status,
        currently_in_china=currently_in_china,
        projected_183_date=projected_183_date,
        merged_interval_count=len(merged),
        notices=compliance_notices(locale),
    )


def _beijing_iso(day: date, hour: int, minute: int = 0, second: int = 0) -> str:
    return datetime.combine(day, time(hour, minute, second), BEIJING).isoformat()


def evaluate_residence_permit(
    permit_type: str,
    expiry_date: date,
    *,
    as_of: date,
    now: datetime | None = None,
    lead_days: int = RENEWAL_LEAD_DAYS,
    locale: str = 'en',
) -> PermitRenewalReport:
    """Evaluate a Z / X / Q / S residence permit and produce 30-day advance renewal reminders.

    Zero PII: records contain only permit category (`Z`/`X`/`Q`/`S`), expiry date, and reminder dates.
    """
    category = normalize_permit_category(permit_type)
    _require_date(expiry_date, 'expiry_date')
    _require_date(as_of, 'as_of')
    if type(lead_days) is not int or not (1 <= lead_days <= 90):
        raise ValueError('lead_days_invalid')
    if now is not None and (type(now) is not datetime or now.utcoffset() is None):
        raise TypeError('now must be an aware datetime')

    loc = normalize_locale(locale)
    days_remaining = (expiry_date - as_of).days
    recommended_apply_by = expiry_date - timedelta(days=lead_days)
    is_expired = days_remaining < 0
    renewal_window_open = (not is_expired) and (days_remaining <= lead_days)

    if is_expired:
        status: PermitRenewalStatus = 'expired'
    elif days_remaining <= min(7, lead_days):
        status = 'urgent'
    elif days_remaining <= lead_days:
        status = 'renewal_window'
    elif days_remaining <= 60:
        status = 'upcoming_soon'
    else:
        status = 'valid'

    now_bj = now.astimezone(BEIJING) if now is not None else datetime.combine(as_of, time(0, 0), BEIJING)
    reminders: list[dict[str, object]] = []
    if not is_expired:
        for offset in RENEWAL_WARNING_DAYS:
            trigger_day = expiry_date - timedelta(days=offset)
            if trigger_day < as_of:
                continue
            fire_dt = datetime.combine(trigger_day, time(MORNING_HOUR, 0), BEIJING)
            fire_at = fire_dt.isoformat() if fire_dt > now_bj else None
            reminders.append({
                'version': REMINDER_VERSION,
                'kind': 'residence_permit_renewal',
                'subject': {'trip_id': None, 'item_id': None, 'key': f'permit:{category}'},
                'day': expiry_date.isoformat(),
                'fire_at': fire_at,
                'expires_at': _beijing_iso(trigger_day, 23, 59, 59),
                'level': 'notify',
                'facts': {
                    'permit_type': category,
                    'expiry_date': expiry_date.isoformat(),
                    'recommended_apply_by': recommended_apply_by.isoformat(),
                    'days_before_expiry': offset,
                    'is_statutory_30d_window': offset <= lead_days,
                },
                'dedupe_key': f'residence_permit:{category}:{expiry_date.isoformat()}:{offset}',
                'proposal': (['set_reminder'] if fire_at is not None else []) + ['dismiss', 'mute_kind'],
            })
    else:
        reminders.append({
            'version': REMINDER_VERSION,
            'kind': 'residence_permit_renewal',
            'subject': {'trip_id': None, 'item_id': None, 'key': f'permit:{category}'},
            'day': expiry_date.isoformat(),
            'fire_at': None,
            'expires_at': _beijing_iso(as_of, 23, 59, 59),
            'level': 'ask',
            'facts': {
                'permit_type': category,
                'expiry_date': expiry_date.isoformat(),
                'days_overdue': abs(days_remaining),
            },
            'dedupe_key': f'residence_permit:{category}:{expiry_date.isoformat()}:expired',
            'proposal': ['dismiss'],
        })

    return PermitRenewalReport(
        permit_type=category,
        permit_label=PERMIT_CATEGORY_LABELS[category][loc],
        expiry_date=expiry_date,
        as_of=as_of,
        lead_days=lead_days,
        days_remaining=days_remaining,
        recommended_apply_by=recommended_apply_by,
        renewal_window_open=renewal_window_open,
        is_expired=is_expired,
        status=status,
        reminders=tuple(reminders),
        notices=compliance_notices(loc),
    )
