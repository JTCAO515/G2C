"""Pharmacist-gated bilingual generic medication repository (ADR-0018 §2.4, Wave C5).

Non-negotiable medical compliance invariants:
  1. Hard fail-closed gate: a medication entry is visible ONLY when ALL hold simultaneously:
       - review_status == 'verified'
       - pharmacist_verified_by is non-blank (after strip)
       - verified_at is a timezone-aware datetime not in the future
       - disclaimer_version is non-blank
     Any draft, pending_review, revoked, or single-field-missing row returns invisible (None).
  2. Every returned view MANDATORILY attaches non-diagnosis / non-dosage disclaimers (EN & ZH).
  3. Zero tolerance for forbidden medical/commission fields or claims on BOTH write and output:
       dosage_advice, diagnosis, cure_claim, hospital_commission, referral_fee
     (including camelCase/hyphen/Chinese equivalents).
  4. Zero passport/DOB/PAN/CVV PII allowed.
"""
from dataclasses import InitVar, dataclass
from datetime import datetime, timezone
import re
from typing import Any, Literal, Mapping, Protocol, Sequence

from ..orders.pii_guard import assert_no_sensitive_data, normalize_key_snake
from ..suppliers.esim.base import utc_now

OtcClass = Literal['otc_green', 'otc_red', 'rx_reference_only', 'external_only']
ReviewStatus = Literal['draft', 'pending_review', 'verified', 'revoked']

OTC_CLASSES: frozenset[str] = frozenset(('otc_green', 'otc_red', 'rx_reference_only', 'external_only'))
REVIEW_STATUSES: frozenset[str] = frozenset(('draft', 'pending_review', 'verified', 'revoked'))

DISCLAIMER_VERSION = 'med-bilingual-v1'
DISCLAIMER_EN = (
    'Reference translation only. Not medical advice, diagnosis, or dosage guidance. '
    'Always consult a licensed physician or pharmacist before taking any medication.'
)
DISCLAIMER_ZH = (
    '仅作药名中英对照参考，不构成医疗诊断、处方或用药剂量建议。'
    '服药前请务必咨询执业医师或执业药师。'
)

FORBIDDEN_MEDICAL_KEYS: frozenset[str] = frozenset((
    'dosage_advice',
    'diagnosis',
    'cure_claim',
    'hospital_commission',
    'referral_fee',
))

_MED_ID_RE = re.compile(r'^med_[0-9a-f]{32}$')

_FORBIDDEN_KEY_RE = re.compile(
    r'(?i)(?:^|[_.\s-])(?:'
    r'(?:dosage|dose)s?_(?:advice|guide|guides|instruction|instructions|recommendation|recommendations|regimen|schedule)|'
    r'(?:recommended|suggested|prescribed|prescription|daily|starting|max(?:imum)?|standard|adult|child|pediatric)_(?:dosage|dose)s?|'
    r'(?:dosage|dose)s?|'
    r'diagnos(?:is|es|tic|tics)|'
    r'differential_diagnos(?:is|es)|'
    r'diagnostic_results?|'
    r'cure_claims?|guaranteed_cures?|efficacy_claims?|'
    r'hospital_(?:commission|commissions|kickback|kickbacks|kick_back|kick_backs|rebate|rebates|referral_fees?|referral_bonus(?:es)?)|'
    r'(?:commission|commissions|rebate|rebates|kickback|kickbacks|kick_back|kick_backs)(?:_from)?_hospital|'
    r'referral_(?:fee|fees|bonus|bonuses|commission|commissions|rebate|rebates)|'
    r'kickbacks?|kick_backs?|rebate_fees?'
    r')(?:$|[_.\s-])'
)

_EN_NUM_WORD = r'(?:\d+|one|two|three|four|five|six|seven|eight|nine|ten|half|twice|once)'
_EN_DOSE_UNIT = r'(?:mg|ml|mcg|g|tablet|tablets|pill|pills|capsule|capsules|drop|drops|spoonful|spoonfuls|teaspoon|teaspoons|tablespoon|tablespoons)'
_ZH_NUM = r'(?:\d+|[一二三四五六七八九十两半]+)'
_ZH_DOSE_UNIT = r'(?:片|粒|袋|包|颗|丸|滴|支|瓶|毫升|毫克|克|ml|mg|g)'

# Blocks explicit prohibited phrases in values without colliding with ordinary generic drug names.
_FORBIDDEN_TEXT_RE = re.compile(
    rf'(?i)(?:'
    r'\bdosage_advice\b|\bcure_claim\b|\bhospital_commission\b|\breferral_fee\b|'
    r'\b(?:dosage|dose)\s+(?:advice|guide|guides|instruction|instructions|recommendation|recommendations|regimen)\b|'
    r'\b(?:recommended|suggested|prescribed|prescription|daily|starting|adult|child|pediatric)\s+(?:dosage|dose)s?\b|'
    rf'\btake\s+{_EN_NUM_WORD}\s*{_EN_DOSE_UNIT}\b|'
    r'\bdiagnos(?:e|es|ed|ing|is)\s*(?:[:\-]|(?:you|with|your|the\s+patient)\b)|'
    r'\byou\s+(?:may\s+|might\s+|likely\s+|probably\s+)?have\s+(?:a\s+|an\s+|the\s+)?(?:'
    r'flu|influenza|pneumonia|bronchitis|covid(?:-\d+)?|diabetes|cancer|tumor|asthma|'
    r'infection|bacterial\s+infection|viral\s+infection|fever|common\s+cold|cold|'
    r'allergy|allergies|ulcer|migraine|hypertension|hepatitis|tuberculosis|malaria|'
    r'dengue|stroke|heart\s+disease|disease|syndrome|disorder|condition|rash|eczema|'
    r'gastritis|arthritis|appendicitis|strep|sinusitis|otitis|conjunctivitis|anemia'
    r')\b|'
    r'\b(?:guaranteed?\s+cure|will\s+(?:cure|heal)|cures?\s+[a-z]{3,}|heals?\s+[a-z]{3,}|effective\s+cure|100%\s*(?:effective|cure))\b|'
    r'\bhospital\s+(?:commission|commissions|kick[\s-]?backs?|rebates?|referral\s+(?:fee|fees|bonus(?:es)?))\b|'
    r'\b(?:commission|commissions|kick[\s-]?backs?|rebates?|referral\s+(?:fee|fees|bonus(?:es)?))\s+(?:from|with|by)\s+(?:the\s+)?hospital\b|'
    r'\breferral\s+(?:fee|fees|bonus(?:es)?|commission|commissions|rebates?)\b|'
    r'\bkick[\s-]?backs?\b|'
    r'剂量建议|建议剂量|用药剂量|用药指导|用药建议|'
    rf'每次(?:服用|口服|外用|服|吃|喝|用)?{_ZH_NUM}{_ZH_DOSE_UNIT}|'
    rf'每日{_ZH_NUM}次|一天{_ZH_NUM}次|'
    r'诊断结果|医疗诊断|临床诊断|确诊为|'
    r'包治|根治|治愈率|治愈保证|疗效保证|药到病除|'
    r'医院返佣|医院回扣|医院提成|转诊费|渠道返点|推荐费|返佣|回扣|提成'
    r')'
)


class MedicalRedlineError(ValueError):
    """Raised whenever dosage_advice, diagnosis, cure_claim, hospital_commission or referral_fee appears."""


class MedicationNotVerifiedError(PermissionError):
    """Raised when an caller explicitly requires a pharmacist-verified medication entry."""


def _normalize_key(raw_key: str) -> str:
    return normalize_key_snake(raw_key)


def _require_aware_utc(value: datetime, field_name: str) -> datetime:
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f'{field_name} must be timezone-aware')
    return value.astimezone(timezone.utc)


def assert_no_medical_redline(value: Any, *, context: str = 'pharmacy') -> None:
    """Recursively reject forbidden medical-advice or hospital-kickback keys and wording."""
    assert_no_sensitive_data(value, context=context)
    if isinstance(value, str):
        if _FORBIDDEN_TEXT_RE.search(value):
            raise MedicalRedlineError(f'prohibited medical or commission claim forbidden in {context}')
        return
    if isinstance(value, (bytes, bytearray, memoryview)):
        decoded = bytes(value).decode('utf-8', errors='replace')
        if _FORBIDDEN_TEXT_RE.search(decoded):
            raise MedicalRedlineError(f'prohibited medical or commission claim forbidden in {context}')
        return
    if isinstance(value, Mapping):
        for key, item in value.items():
            key_str = str(key)
            normalized = _normalize_key(key_str)
            if normalized in FORBIDDEN_MEDICAL_KEYS or _FORBIDDEN_KEY_RE.search(normalized):
                raise MedicalRedlineError(f'forbidden medical/commission key in {context}: {normalized}')
            if _FORBIDDEN_TEXT_RE.search(key_str):
                raise MedicalRedlineError(f'prohibited medical or commission wording in {context} key')
            assert_no_medical_redline(item, context=f'{context}.{normalized}')
        return
    if isinstance(value, (list, tuple, set, frozenset)):
        for item in value:
            assert_no_medical_redline(item, context=context)


@dataclass(frozen=True)
class MedicationRecord:
    """Row representation matching public.cj_commerce_bilingual_medications."""

    medication_id: str
    generic_name_en: str
    generic_name_zh: str
    brand_examples_zh: tuple[str, ...]
    otc_class: OtcClass
    pharmacist_verified_by: str | None
    verified_at: datetime | None
    review_status: ReviewStatus
    disclaimer_version: str = DISCLAIMER_VERSION
    created_at: datetime | None = None
    updated_at: datetime | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.medication_id, str) or not _MED_ID_RE.fullmatch(self.medication_id):
            raise ValueError('medication_id must match med_<32 hex>')
        if not isinstance(self.generic_name_en, str) or not self.generic_name_en.strip():
            raise ValueError('generic_name_en is required')
        if not isinstance(self.generic_name_zh, str) or not self.generic_name_zh.strip():
            raise ValueError('generic_name_zh is required')
        if self.otc_class not in OTC_CLASSES:
            raise ValueError(f'unsupported otc_class: {self.otc_class!r}')
        if self.review_status not in REVIEW_STATUSES:
            raise ValueError(f'unsupported review_status: {self.review_status!r}')
        if not isinstance(self.disclaimer_version, str) or not self.disclaimer_version.strip():
            raise ValueError('disclaimer_version is required')
        brands = tuple(str(b).strip() for b in self.brand_examples_zh)
        if any(not b for b in brands):
            raise ValueError('brand_examples_zh entries must be non-blank strings')
        object.__setattr__(self, 'generic_name_en', self.generic_name_en.strip())
        object.__setattr__(self, 'generic_name_zh', self.generic_name_zh.strip())
        object.__setattr__(self, 'brand_examples_zh', brands)
        object.__setattr__(self, 'disclaimer_version', self.disclaimer_version.strip())
        assert_no_medical_redline(
            {
                'generic_name_en': self.generic_name_en,
                'generic_name_zh': self.generic_name_zh,
                'brand_examples_zh': list(brands),
                'pharmacist_verified_by': self.pharmacist_verified_by,
                'disclaimer_version': self.disclaimer_version,
            },
            context='medication_record',
        )


def is_pharmacist_verified(record: MedicationRecord, *, now: datetime | None = None) -> bool:
    """Hard fail-closed gate verifying review_status, pharmacist identity, and timestamp."""
    if not isinstance(record, MedicationRecord):
        return False
    if record.review_status != 'verified':
        return False
    if not isinstance(record.pharmacist_verified_by, str) or not record.pharmacist_verified_by.strip():
        return False
    if not isinstance(record.verified_at, datetime):
        return False
    if record.verified_at.tzinfo is None or record.verified_at.utcoffset() is None:
        return False
    if not isinstance(record.disclaimer_version, str) or not record.disclaimer_version.strip():
        return False
    current = utc_now() if now is None else _require_aware_utc(now, 'now')
    if record.verified_at.astimezone(timezone.utc) > current:
        return False
    return True


def assert_medication_verified(record: MedicationRecord, *, now: datetime | None = None) -> None:
    if not is_pharmacist_verified(record, now=now):
        raise MedicationNotVerifiedError(
            'medication entry is not pharmacist-verified; access refused (fail-closed)'
        )


@dataclass(frozen=True)
class VerifiedMedicationView:
    """Client-safe projection guaranteed to have passed pharmacist verification & redline checks."""

    medication_id: str
    generic_name_en: str
    generic_name_zh: str
    brand_examples_zh: tuple[str, ...]
    otc_class: OtcClass
    pharmacist_verified_by: str
    verified_at: datetime
    disclaimer_version: str
    disclaimer_en: str = DISCLAIMER_EN
    disclaimer_zh: str = DISCLAIMER_ZH
    reference_now: InitVar[datetime | None] = None

    def __post_init__(self, reference_now: datetime | None) -> None:
        if not isinstance(self.pharmacist_verified_by, str) or not self.pharmacist_verified_by.strip():
            raise MedicationNotVerifiedError('pharmacist_verified_by must be non-blank')
        if (
            not isinstance(self.verified_at, datetime)
            or self.verified_at.tzinfo is None
            or self.verified_at.utcoffset() is None
        ):
            raise MedicationNotVerifiedError('verified_at must be a timezone-aware datetime')
        if not isinstance(self.disclaimer_version, str) or not self.disclaimer_version.strip():
            raise MedicationNotVerifiedError('disclaimer_version must be non-blank')
        verified_utc = self.verified_at.astimezone(timezone.utc)
        current = utc_now() if reference_now is None else _require_aware_utc(reference_now, 'reference_now')
        if verified_utc > current:
            raise MedicationNotVerifiedError('verified_at cannot be in the future')
        object.__setattr__(self, 'pharmacist_verified_by', self.pharmacist_verified_by.strip())
        object.__setattr__(self, 'disclaimer_version', self.disclaimer_version.strip())
        object.__setattr__(self, 'verified_at', verified_utc)
        object.__setattr__(self, 'disclaimer_en', DISCLAIMER_EN)
        object.__setattr__(self, 'disclaimer_zh', DISCLAIMER_ZH)

    def to_dict(self) -> dict[str, object]:
        payload: dict[str, object] = {
            'medication_id': self.medication_id,
            'generic_name_en': self.generic_name_en,
            'generic_name_zh': self.generic_name_zh,
            'brand_examples_zh': list(self.brand_examples_zh),
            'otc_class': self.otc_class,
            'review_status': 'verified',
            'pharmacist_verified_by': self.pharmacist_verified_by,
            'verified_at': self.verified_at.isoformat(),
            'disclaimer_version': self.disclaimer_version,
            'disclaimer_en': self.disclaimer_en,
            'disclaimer_zh': self.disclaimer_zh,
        }
        assert_no_sensitive_data(payload, context='medication_output')
        non_banner = {
            k: v for k, v in payload.items()
            if not (
                (k == 'disclaimer_en' and v == DISCLAIMER_EN)
                or (k == 'disclaimer_zh' and v == DISCLAIMER_ZH)
            )
        }
        assert_no_medical_redline(non_banner, context='medication_output')
        return payload


def gate_verified_medication(
    record: MedicationRecord,
    *,
    now: datetime | None = None,
) -> VerifiedMedicationView | None:
    """Convert a stored record to VerifiedMedicationView, or None (invisible) if unverified."""
    if not is_pharmacist_verified(record, now=now):
        return None
    assert record.pharmacist_verified_by is not None and record.verified_at is not None
    # Re-run redline guard on output path as defense-in-depth.
    assert_no_medical_redline(
        {
            'generic_name_en': record.generic_name_en,
            'generic_name_zh': record.generic_name_zh,
            'brand_examples_zh': list(record.brand_examples_zh),
        },
        context='medication_lookup_output',
    )
    current = utc_now() if now is None else _require_aware_utc(now, 'now')
    return VerifiedMedicationView(
        medication_id=record.medication_id,
        generic_name_en=record.generic_name_en,
        generic_name_zh=record.generic_name_zh,
        brand_examples_zh=record.brand_examples_zh,
        otc_class=record.otc_class,
        pharmacist_verified_by=record.pharmacist_verified_by.strip(),
        verified_at=record.verified_at.astimezone(timezone.utc),
        disclaimer_version=record.disclaimer_version,
        reference_now=current,
    )


class BilingualMedicationRepository(Protocol):
    def lookup_verified_medication(
        self,
        query: str,
        *,
        now: datetime | None = None,
    ) -> VerifiedMedicationView | None: ...

    def list_verified_medications(self, *, now: datetime | None = None) -> list[VerifiedMedicationView]: ...


def _matches_query(record: MedicationRecord, normalized_query: str) -> bool:
    if record.generic_name_en.lower() == normalized_query:
        return True
    if record.generic_name_zh.lower() == normalized_query:
        return True
    return any(brand.lower() == normalized_query for brand in record.brand_examples_zh)


class InMemoryBilingualMedicationRepository:
    """Deterministic in-memory repository enforcing identical DB CHECK and fail-closed read gates."""

    def __init__(self, initial_records: Sequence[MedicationRecord] = ()) -> None:
        self._records: dict[str, MedicationRecord] = {}
        for record in initial_records:
            assert_no_medical_redline(
                {
                    'generic_name_en': record.generic_name_en,
                    'generic_name_zh': record.generic_name_zh,
                    'brand_examples_zh': list(record.brand_examples_zh),
                },
                context='medication_seed',
            )
            self._records[record.medication_id] = record

    def upsert_medication(
        self,
        record: MedicationRecord,
        *,
        extra_fields: Mapping[str, Any] | None = None,
    ) -> MedicationRecord:
        if extra_fields is not None:
            assert_no_medical_redline(dict(extra_fields), context='medication_upsert.extra_fields')
        assert_no_medical_redline(
            {
                'generic_name_en': record.generic_name_en,
                'generic_name_zh': record.generic_name_zh,
                'brand_examples_zh': list(record.brand_examples_zh),
                'pharmacist_verified_by': record.pharmacist_verified_by,
                'disclaimer_version': record.disclaimer_version,
            },
            context='medication_upsert',
        )
        # Mirror DB CHECK constraint: review_status='verified' requires both pharmacist & timestamp.
        if record.review_status == 'verified':
            if (
                not isinstance(record.pharmacist_verified_by, str)
                or not record.pharmacist_verified_by.strip()
                or record.verified_at is None
                or record.verified_at.tzinfo is None
                or record.verified_at.utcoffset() is None
            ):
                raise MedicationNotVerifiedError(
                    "cannot write review_status='verified' without non-blank pharmacist_verified_by and verified_at"
                )
        self._records[record.medication_id] = record
        return record

    def lookup_verified_medication(
        self,
        query: str,
        *,
        now: datetime | None = None,
    ) -> VerifiedMedicationView | None:
        if not isinstance(query, str) or not query.strip():
            return None
        normalized = query.strip().lower()
        for record in self._records.values():
            if not _matches_query(record, normalized):
                continue
            gated = gate_verified_medication(record, now=now)
            if gated is not None:
                return gated
        return None

    def list_verified_medications(self, *, now: datetime | None = None) -> list[VerifiedMedicationView]:
        results: list[VerifiedMedicationView] = []
        for record in self._records.values():
            gated = gate_verified_medication(record, now=now)
            if gated is not None:
                results.append(gated)
        results.sort(key=lambda item: (item.generic_name_en.lower(), item.medication_id))
        return results


_MED_COLUMNS = (
    'medication_id, generic_name_en, generic_name_zh, brand_examples_zh, otc_class, '
    'pharmacist_verified_by, verified_at, review_status, disclaimer_version, created_at, updated_at'
)


def _row_to_medication(row: tuple[Any, ...]) -> MedicationRecord:
    return MedicationRecord(
        medication_id=row[0],
        generic_name_en=row[1],
        generic_name_zh=row[2],
        brand_examples_zh=tuple(row[3] or ()),
        otc_class=row[4],
        pharmacist_verified_by=row[5],
        verified_at=row[6],
        review_status=row[7],
        disclaimer_version=row[8],
        created_at=row[9],
        updated_at=row[10],
    )


class PostgresBilingualMedicationRepository:
    """Read-only PostgreSQL repository matching migration 0079 fail-closed RLS and SQL gate."""

    def __init__(self, conn: Any) -> None:
        self._conn = conn

    def lookup_verified_medication(
        self,
        query: str,
        *,
        now: datetime | None = None,
    ) -> VerifiedMedicationView | None:
        if not isinstance(query, str) or not query.strip():
            return None
        needle = query.strip()
        cutoff = utc_now() if now is None else _require_aware_utc(now, 'now')
        with self._conn.cursor() as cur:
            cur.execute(
                f'SELECT {_MED_COLUMNS} FROM public.cj_commerce_bilingual_medications '
                "WHERE review_status = 'verified' "
                'AND pharmacist_verified_by IS NOT NULL '
                "AND pharmacist_verified_by ~ '\\S' "
                'AND verified_at IS NOT NULL '
                'AND verified_at <= %s '
                'AND ('
                '    lower(btrim(generic_name_en)) = lower(btrim(%s)) '
                '    OR lower(btrim(generic_name_zh)) = lower(btrim(%s)) '
                '    OR EXISTS (SELECT 1 FROM unnest(brand_examples_zh) AS b WHERE lower(btrim(b)) = lower(btrim(%s)))'
                ') '
                'ORDER BY verified_at DESC LIMIT 1',
                (cutoff, needle, needle, needle),
            )
            row = cur.fetchone()
        if row is None:
            return None
        return gate_verified_medication(_row_to_medication(row), now=cutoff)

    def list_verified_medications(self, *, now: datetime | None = None) -> list[VerifiedMedicationView]:
        cutoff = utc_now() if now is None else _require_aware_utc(now, 'now')
        with self._conn.cursor() as cur:
            cur.execute(
                f'SELECT {_MED_COLUMNS} FROM public.cj_commerce_bilingual_medications '
                "WHERE review_status = 'verified' "
                'AND pharmacist_verified_by IS NOT NULL '
                "AND pharmacist_verified_by ~ '\\S' "
                'AND verified_at IS NOT NULL '
                'AND verified_at <= %s '
                'ORDER BY lower(generic_name_en), medication_id',
                (cutoff,),
            )
            rows = cur.fetchall()
        results: list[VerifiedMedicationView] = []
        for row in rows:
            gated = gate_verified_medication(_row_to_medication(row), now=cutoff)
            if gated is not None:
                results.append(gated)
        return results
