#!/usr/bin/env python3
"""Deterministic CI parity gate for M5 Issue #3645 (I18N-03).

Audits all 7 supported Go2China locales (`zh`, `en`, `fr`, `ja`, `ru`, `es`, `ko`)
across the three high-risk domains:
  - Domain 1: Allergy cards, dietary restrictions, emergency help cards & hotlines
  - Domain 2: Visa / 240h transit policy, safety prompts & generative AI disclaimers
  - Domain 3: Privacy summary, navigation path parity, 7-language App Store metadata
              & native-speaker human review sign-off pack

Zero external API calls ($0 cost). Deterministic, offline, CI-ready.
"""

from __future__ import annotations

import argparse
import ast
import json
import re
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

SUPPORTED_LOCALES: tuple[str, ...] = ('zh', 'en', 'fr', 'ja', 'ru', 'es', 'ko')
FIVE_TARGET_LOCALES: tuple[str, ...] = ('fr', 'ja', 'ru', 'es', 'ko')
ASC_LOCALE_MAP: dict[str, str] = {
    'en-US': 'en',
    'zh-Hans': 'zh',
    'fr-FR': 'fr',
    'ja': 'ja',
    'ru': 'ru',
    'es-ES': 'es',
    'ko': 'ko',
}
ASC_FIELD_LIMITS: dict[str, int] = {
    'app_name': 30,
    'subtitle': 30,
    'promotional_text': 170,
    'keywords': 100,
    'description': 4000,
    'whats_new': 4000,
}

# Digit-bounded hotline regex so CJK / Korean particles (e.g. "110으로") still match cleanly.
HOTLINE_RE = re.compile(
    r'(?<!\d)(?:\+86-(?:10-)?)?(?:110|120|119|122|12301|12308|12315|12345|12356|12367)(?!\d)'
)
PLACEHOLDER_RE = re.compile(r'\{[^{}]*\}|%[0-9]*\$?[@dsf]|%\.\d+f')
FORBIDDEN_PLACEHOLDER_RE = re.compile(
    r'(?<![A-Za-z])(?:TODO|FIXME|TBD|PLACEHOLDER|LOREM IPSUM)(?![A-Za-z])|待\s*#\d+|(?i:pending\s+#\d+)'
)
SWIFT_STRING_LITERAL_RE = re.compile(r'"""[\s\S]*?"""|"(?:\\.|[^"\\\n])*"')

EXPECTED_SAFETY_HOTLINES: dict[str, set[str]] = {
    'crisis': {'110', '120', '12356'},
    'fire': {'119', '120'},
    'emergency': {'110', '120'},
    'emergency_ambulance': {'120'},
    'police': {'110'},
    'complaint': {'110', '12301'},
    'lost_documents_police': {'110'},
    'lost_documents_office': set(),
    'medical': {'120'},
    'overstay': {'12367', '+86-12367'},
    'dietary': set(),
    'decline_general': {'110'},
    'decline_entry': {'12367'},
}

OVERSTAY_ENGLISH_SERVICE_CUES: dict[str, tuple[str, ...]] = {
    'fr': ('anglais',),
    'ja': ('英語',),
    'ru': ('английск',),
    'es': ('inglés', 'ingles'),
    'ko': ('영어',),
}

CLOSED_ALLERGENS: tuple[str, ...] = (
    'peanut', 'treeNuts', 'shellfish', 'fish', 'egg', 'milk', 'wheat', 'soy', 'sesame',
)

EXPECTED_V4_EMERGENCY_NUMBERS: tuple[str, ...] = ('110', '120', '119', '122', '12308', '12367')
EXPECTED_V4_BYSTANDER_ZH = '我需要紧急帮助，请帮我拨打下面的电话并告诉对方我的位置，谢谢！'

V4_ALLOWED_EN_IDENTICAL_KEYS: frozenset[str] = frozenset({'emergencyBystanderZh'})
V4_ALLOWED_BRAND_VALUES: frozenset[str] = frozenset({'Lio', 'AMap', 'DiDi', 'Alipay', 'WeChat Pay', 'Go2China'})

REQUIRED_SIGNOFF_ANCHORS: tuple[str, ...] = (
    '<!-- I18N03-DOMAIN-1 -->',
    '<!-- I18N03-DOMAIN-2 -->',
    '<!-- I18N03-DOMAIN-3 -->',
    '<!-- I18N03-GLOSSARY -->',
    '<!-- I18N03-SIGNOFF-MATRIX -->',
)


@dataclass
class CheckResult:
    name: str
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    metrics: dict[str, Any] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return not self.errors


def _has_han(text: str) -> bool:
    return any('\u4e00' <= ch <= '\u9fff' for ch in text)


def _has_kana_or_kanji(text: str) -> bool:
    return any('\u3040' <= ch <= '\u30ff' or '\u4e00' <= ch <= '\u9fff' for ch in text)


def _has_cyrillic(text: str) -> bool:
    return any('\u0400' <= ch <= '\u052f' for ch in text)


def _has_hangul(text: str) -> bool:
    return any('\uac00' <= ch <= '\ud7af' for ch in text)


def _extract_hotlines(text: str) -> set[str]:
    return set(HOTLINE_RE.findall(text))


def _extract_placeholders(text: str) -> list[str]:
    return sorted(PLACEHOLDER_RE.findall(text))


def _check_script_sanity(lang: str, text: str, label: str, errors: list[str], *, allow_han: bool = False) -> None:
    if not text.strip():
        errors.append(f'{label}: empty string for {lang}')
        return
    if FORBIDDEN_PLACEHOLDER_RE.search(text):
        errors.append(f'{label}: forbidden placeholder token in {lang}: {text!r}')
    if lang == 'ru' and not _has_cyrillic(text):
        errors.append(f'{label}: ru text lacks Cyrillic characters: {text!r}')
    if lang == 'ko' and not _has_hangul(text):
        errors.append(f'{label}: ko text lacks Hangul characters: {text!r}')
    if lang == 'ja' and not _has_kana_or_kanji(text):
        errors.append(f'{label}: ja text lacks Japanese characters: {text!r}')
    if lang == 'zh' and not _has_han(text):
        errors.append(f'{label}: zh text lacks Hanzi characters: {text!r}')
    if not allow_han and lang in ('fr', 'ru', 'es', 'ko') and _has_han(text):
        errors.append(f'{label}: unexpected Hanzi leaked into {lang}: {text!r}')


def _read_text(path: Path, errors: list[str], label: str) -> str | None:
    if not path.is_file():
        errors.append(f'{label}: missing file {path}')
        return None
    return path.read_text(encoding='utf-8')


# ---------------------------------------------------------------------------
# Check 1: Backend Locale Registry (i18n_locales.py)
# ---------------------------------------------------------------------------

def check_backend_locale_registry(repo_root: Path) -> CheckResult:
    res = CheckResult('backend_locale_registry')
    path = repo_root / 'backend/cj_api/i18n_locales.py'
    src = _read_text(path, res.errors, res.name)
    if src is None:
        return res

    if "SUPPORTED_LOCALES = ('zh', 'en', 'fr', 'ja', 'ru', 'es', 'ko')" not in src:
        res.errors.append('backend/cj_api/i18n_locales.py: SUPPORTED_LOCALES drifted from canonical 7-lang tuple')
    if "DEFAULT_LOCALES = ('zh', 'en')" not in src:
        res.errors.append('backend/cj_api/i18n_locales.py: DEFAULT_LOCALES must remain (zh, en)')
    if "os.environ.get(SWITCH_7LANG, 'off')" not in src:
        res.errors.append('backend/cj_api/i18n_locales.py: CJ_I18N_7LANG must default to off')
    for forbidden in ("'ar'", "'zh-Hant'"):
        if forbidden in src:
            res.errors.append(f'backend/cj_api/i18n_locales.py: forbidden locale token {forbidden} found')

    res.metrics['supported_locales'] = len(SUPPORTED_LOCALES)
    return res


# ---------------------------------------------------------------------------
# Check 2: Backend Safety Lexicon & Gate (Domain 1 & 2)
# ---------------------------------------------------------------------------

def check_backend_safety_lexicon(repo_root: Path, strict: bool = True) -> CheckResult:
    res = CheckResult('backend_safety_lexicon')
    lex_path = repo_root / 'backend/cj_api/lio_safety_lexicon.v1.json'
    gate_path = repo_root / 'backend/cj_api/lio_safety_gate.py'
    raw = _read_text(lex_path, res.errors, res.name)
    gate_src = _read_text(gate_path, res.errors, res.name)
    if raw is None:
        return res

    try:
        doc = json.loads(raw)
    except json.JSONDecodeError as exc:
        res.errors.append(f'lio_safety_lexicon.v1.json: invalid JSON: {exc}')
        return res

    lines = doc.get('lines')
    if not isinstance(lines, dict):
        res.errors.append('lio_safety_lexicon.v1.json: missing lines object')
        return res

    checked_entries = 0
    for key, expected_nums in EXPECTED_SAFETY_HOTLINES.items():
        if key not in lines:
            res.errors.append(f'lio_safety_lexicon.v1.json: missing safety line key {key!r}')
            continue
        bucket = lines[key]
        if not isinstance(bucket, dict):
            res.errors.append(f'lio_safety_lexicon.v1.json: lines.{key} is not an object')
            continue
        for lang in FIVE_TARGET_LOCALES:
            if lang not in bucket:
                res.errors.append(f'lio_safety_lexicon.v1.json: missing lines.{key}.{lang}')
                continue
            entry = bucket[lang]
            if not isinstance(entry, dict) or not isinstance(entry.get('text'), str):
                res.errors.append(f'lio_safety_lexicon.v1.json: invalid entry lines.{key}.{lang}')
                continue
            text = entry['text']
            checked_entries += 1
            _check_script_sanity(lang, text, f'lio_safety_lexicon.lines.{key}', res.errors)

            found_nums = _extract_hotlines(text)
            if found_nums != expected_nums:
                res.errors.append(
                    f'lio_safety_lexicon.lines.{key}.{lang}: hotline mismatch '
                    f'(found {sorted(found_nums)}, expected {sorted(expected_nums)})'
                )

            if key == 'overstay':
                cues = OVERSTAY_ENGLISH_SERVICE_CUES[lang]
                if not any(c in text.lower() for c in cues):
                    res.errors.append(
                        f'lio_safety_lexicon.lines.overstay.{lang}: missing English-service availability note'
                    )

            if strict:
                status = entry.get('status')
                reviewed = entry.get('native_reviewed')
                if status not in ('ai_draft', 'native_reviewed') or not isinstance(reviewed, bool):
                    res.errors.append(
                        f'lio_safety_lexicon.lines.{key}.{lang}: invalid review metadata ({status!r}, {reviewed!r})'
                    )

    if gate_src is not None:
        for num in ('110', '120', '119', '12301', '12356', '12367'):
            if num not in gate_src:
                res.errors.append(f'lio_safety_gate.py: expected authoritative hotline {num} missing')
        if 'native_reviewed' not in gate_src:
            res.errors.append('lio_safety_gate.py: missing I18N-03 native_reviewed gate')

    res.metrics['safety_line_entries_checked'] = checked_entries
    return res


# ---------------------------------------------------------------------------
# Check 3: Backend Allergy Lexicon (Domain 1)
# ---------------------------------------------------------------------------

def check_backend_allergy_lexicon(repo_root: Path, strict: bool = True) -> CheckResult:
    res = CheckResult('backend_allergy_lexicon')
    path = repo_root / 'backend/cj_api/lio_allergy_lexicon.v1.json'
    raw = _read_text(path, res.errors, res.name)
    if raw is None:
        return res

    try:
        doc = json.loads(raw)
    except json.JSONDecodeError as exc:
        res.errors.append(f'lio_allergy_lexicon.v1.json: invalid JSON: {exc}')
        return res

    allergens = doc.get('allergens', {})
    for aid in CLOSED_ALLERGENS:
        if aid not in allergens:
            res.errors.append(f'lio_allergy_lexicon.v1.json: missing allergen {aid!r}')
            continue
        for lang in SUPPORTED_LOCALES:
            terms = allergens[aid].get(lang)
            if not isinstance(terms, list) or not terms:
                res.errors.append(f'lio_allergy_lexicon.v1.json: allergens.{aid}.{lang} missing/empty')

    expected_disclaimers = {
        'tasting_line': [],
        'guarantee_line': [],
        'card_gloss_template': ['{}'],
    }
    drafts = doc.get('disclaimer_drafts', {})
    checked = 0
    for key, expected_ph in expected_disclaimers.items():
        if key not in drafts:
            res.errors.append(f'lio_allergy_lexicon.v1.json: missing disclaimer_drafts.{key}')
            continue
        for lang in FIVE_TARGET_LOCALES:
            entry = drafts[key].get(lang)
            if not isinstance(entry, dict) or not isinstance(entry.get('text'), str):
                res.errors.append(f'lio_allergy_lexicon.v1.json: missing disclaimer_drafts.{key}.{lang}')
                continue
            text = entry['text']
            checked += 1
            _check_script_sanity(lang, text, f'lio_allergy_lexicon.disclaimer_drafts.{key}', res.errors)
            ph = _extract_placeholders(text)
            if ph != expected_ph:
                res.errors.append(
                    f'lio_allergy_lexicon.disclaimer_drafts.{key}.{lang}: placeholder mismatch '
                    f'(found {ph}, expected {expected_ph})'
                )
            if strict and not isinstance(entry.get('native_reviewed'), bool):
                res.errors.append(f'lio_allergy_lexicon.disclaimer_drafts.{key}.{lang}: missing boolean native_reviewed')

    res.metrics['allergens_checked'] = len(CLOSED_ALLERGENS)
    res.metrics['allergy_disclaimers_checked'] = checked
    return res


# ---------------------------------------------------------------------------
# Check 4: Backend Harness Fallbacks (Domain 2)
# ---------------------------------------------------------------------------

def check_backend_harness_fallbacks(repo_root: Path) -> CheckResult:
    res = CheckResult('backend_harness_fallbacks')
    path = repo_root / 'backend/cj_api/lio_harness/failure.py'
    src = _read_text(path, res.errors, res.name)
    if src is None:
        return res

    try:
        tree = ast.parse(src, filename=str(path))
    except SyntaxError as exc:
        res.errors.append(f'lio_harness/failure.py: syntax error: {exc}')
        return res

    review_status = None
    dicts: dict[str, dict[str, Any]] = {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            name = node.targets[0].id
            try:
                val = ast.literal_eval(node.value)
            except Exception:
                continue
            if name == 'FALLBACK_REVIEW_STATUS':
                review_status = val
            elif isinstance(val, dict):
                dicts[name] = val

    if not isinstance(review_status, dict):
        res.errors.append('lio_harness/failure.py: missing FALLBACK_REVIEW_STATUS dict')
    else:
        missing = [l for l in SUPPORTED_LOCALES if l not in review_status]
        if missing:
            res.errors.append(f'lio_harness/failure.py: FALLBACK_REVIEW_STATUS missing locales {missing}')
        for base in ('zh', 'en'):
            if review_status.get(base) != 'reviewed':
                res.errors.append(f'lio_harness/failure.py: baseline locale {base} must be reviewed')

    checked = 0
    for base_name in ('CONSERVATIVE', 'TRIMMED_NOTE', 'ASK_LEAD', 'OFFICIAL_LEAD', 'CARD_GLOSS'):
        i18n_name = f'{base_name}_I18N'
        base_dict = dicts.get(base_name)
        i18n_dict = dicts.get(i18n_name)
        if not isinstance(base_dict, dict):
            res.errors.append(f'lio_harness/failure.py: missing base dict {base_name}')
            continue
        if not isinstance(i18n_dict, dict):
            res.errors.append(f'lio_harness/failure.py: missing i18n dict {i18n_name}')
            continue
        merged = {**base_dict, **i18n_dict}
        en_val = merged.get('en')
        if not isinstance(en_val, str):
            res.errors.append(f'lio_harness/failure.py: {base_name}.en missing')
            continue
        en_ph = _extract_placeholders(en_val)
        for lang in SUPPORTED_LOCALES:
            val = merged.get(lang)
            if not isinstance(val, str):
                res.errors.append(f'lio_harness/failure.py: {base_name}/{i18n_name} missing locale {lang}')
                continue
            checked += 1
            _check_script_sanity(lang, val, f'failure.py:{base_name}', res.errors)
            if _extract_placeholders(val) != en_ph:
                res.errors.append(f'lio_harness/failure.py:{base_name}.{lang}: placeholder mismatch vs en')

    card_zh = dicts.get('CARD_ZH', {})
    if not card_zh:
        res.errors.append('lio_harness/failure.py: missing CARD_ZH')
    else:
        for k, v in card_zh.items():
            if not isinstance(v, str) or not _has_han(v):
                res.errors.append(f'lio_harness/failure.py: CARD_ZH.{k} must be non-empty Simplified Chinese')

    res.metrics['harness_fallback_entries_checked'] = checked
    return res


# ---------------------------------------------------------------------------
# Check 5: iOS High-Risk Swift Sources (Domains 1, 2, 3)
# ---------------------------------------------------------------------------

def _strip_swift_debug_blocks(src: str) -> str:
    """Drop `#if DEBUG ... #endif` blocks when verifying production UI copy calls."""
    lines = src.splitlines()
    out: list[str] = []
    debug_depth = 0
    for line in lines:
        stripped = line.strip()
        if stripped.startswith('#if DEBUG'):
            debug_depth += 1
            continue
        if debug_depth > 0:
            if stripped.startswith('#if '):
                debug_depth += 1
            elif stripped.startswith('#endif'):
                debug_depth -= 1
            continue
        out.append(line)
    return '\n'.join(out)


def check_ios_high_risk_sources(repo_root: Path) -> CheckResult:
    res = CheckResult('ios_high_risk_sources')
    cjl = repo_root / 'ios/Modules/CJShell/Sources/CJLioUser'
    cjs = repo_root / 'ios/Modules/CJShell/Sources/CJShell'

    required_files = [
        cjl / 'LioLocalization.swift',
        cjl / 'LioAllergyOffer.swift',
        cjl / 'LioShowCardScenes.swift',
        cjl / 'LioEmergencySupport.swift',
        cjl / 'FocusV4/LioV4FocusCopy.swift',
        cjl / 'FocusV4/LioV4OfflineEmergencyCardView.swift',
        cjl / 'Commerce/LioAntiScamGuideView.swift',
        cjl / 'Commerce/LioVisaStayCountdown.swift',
        cjl / 'LocalSupportDirectory.swift',
        cjl / 'LioLocalSupportView.swift',
        cjl / 'LioMedicalCardView.swift',
        cjl / 'LioArrivalChecklist.swift',
        cjl / 'LioArrivalView.swift',
        cjl / 'LioAnswerFooter.swift',
        cjl / 'Compliance/LioAIContentReport.swift',
        cjl / 'LioPrivacyPaths.swift',
        cjl / 'LioChatReviewConsent.swift',
        cjs / 'PrivacySummary.swift',
        cjs / 'PrivacyPolicyVersionGate.swift',
    ]

    contents: dict[str, str] = {}
    for p in required_files:
        txt = _read_text(p, res.errors, res.name)
        if txt is not None:
            rel = str(p.relative_to(repo_root))
            contents[rel] = txt
            for lit in SWIFT_STRING_LITERAL_RE.findall(txt):
                if FORBIDDEN_PLACEHOLDER_RE.search(lit):
                    res.errors.append(f'{rel}: forbidden placeholder token in literal {lit!r}')

    # Modules that must have zero production 2-language `language.text(...)` fallback calls.
    no_2lang_files = [
        'ios/Modules/CJShell/Sources/CJLioUser/Commerce/LioVisaStayCountdown.swift',
        'ios/Modules/CJShell/Sources/CJLioUser/Commerce/LioAntiScamGuideView.swift',
        'ios/Modules/CJShell/Sources/CJLioUser/LioLocalSupportView.swift',
        'ios/Modules/CJShell/Sources/CJLioUser/LioMedicalCardView.swift',
        'ios/Modules/CJShell/Sources/CJLioUser/LioPrivacyPaths.swift',
    ]
    for rel in no_2lang_files:
        txt = contents.get(rel)
        if txt is None:
            continue
        prod_txt = _strip_swift_debug_blocks(txt)
        if re.search(r'\blanguage\.text\s*\(|\bl\.text\s*\(', prod_txt):
            res.errors.append(f'{rel}: still contains 2-language .text(en, zh) call in production code')

    # Domain 1: Allergy staff card BrightFace + {} placeholder + I18N-03 gate.
    allergy_src = contents.get('ios/Modules/CJShell/Sources/CJLioUser/LioAllergyOffer.swift', '')
    if '我们这桌有人对{}过敏。请不要放，包括调料、酱汁和高汤，也请不要共用锅和油。不确定请告诉我们。' not in allergy_src:
        res.errors.append('LioAllergyOffer.swift: immutable Chinese allergy staff template missing or altered')
    if 'outsideTheListDraft' not in allergy_src or 'travelerTemplateDraft' not in allergy_src:
        res.errors.append('LioAllergyOffer.swift: I18N-03 draft wrappers missing')

    # Domain 1: FocusV4 Offline Emergency hotlines (110, 120, 119, 122, 12308, 12367).
    v4_copy_src = contents.get('ios/Modules/CJShell/Sources/CJLioUser/FocusV4/LioV4FocusCopy.swift', '')
    for num in EXPECTED_V4_EMERGENCY_NUMBERS:
        if f'"{num}"' not in v4_copy_src:
            res.errors.append(f'LioV4FocusCopy.swift: missing emergency hotline "{num}"')

    # Domain 1: Anti-Scam 110 + 12315 parity & 7-lang fields.
    scam_src = contents.get('ios/Modules/CJShell/Sources/CJLioUser/Commerce/LioAntiScamGuideView.swift', '')
    for lang_key in ('en:', 'zh:', 'fr:', 'ja:', 'ru:', 'es:', 'ko:'):
        if lang_key not in scam_src:
            res.errors.append(f'LioAntiScamGuideView.swift: missing {lang_key} localized copy')
    for num in ('110', '12315', '120'):
        if num not in scam_src:
            res.errors.append(f'LioAntiScamGuideView.swift: missing hotline {num}')

    # Domain 1: LocalSupportDirectory 7-lang contacts & authoritative numbers.
    support_src = contents.get('ios/Modules/CJShell/Sources/CJLioUser/LocalSupportDirectory.swift', '')
    for num in ('110', '120', '119', '122', '12345', '12367', '12315'):
        if num not in support_src:
            res.errors.append(f'LocalSupportDirectory.swift: missing hotline {num}')
    for lang_key in ('fr:', 'ja:', 'ru:', 'es:', 'ko:'):
        if lang_key not in support_src:
            res.errors.append(f'LocalSupportDirectory.swift: missing {lang_key} localized contact copy')

    # Domain 2: Visa stay countdown 7-lang + DatePicker locale.
    visa_src = contents.get('ios/Modules/CJShell/Sources/CJLioUser/Commerce/LioVisaStayCountdown.swift', '')
    if '.environment(\\.locale, language.locale)' not in visa_src:
        res.errors.append('LioVisaStayCountdown.swift: DatePicker missing .environment(\\.locale, language.locale)')
    for token in ('LioVisaStayCopy', 'onDeviceDisclaimer', 'russianDays'):
        if token not in visa_src:
            res.errors.append(f'LioVisaStayCountdown.swift: missing {token}')

    # Domain 2: Arrival view DatePicker locale + official notice wins disclaimer.
    arrival_view_src = contents.get('ios/Modules/CJShell/Sources/CJLioUser/LioArrivalView.swift', '')
    if 'Locale(identifier: language == .chinese' in arrival_view_src:
        res.errors.append('LioArrivalView.swift: DatePicker still hardcodes zh_CN/en_US locale')
    if 'officialNoticeAlwaysWins' not in arrival_view_src:
        res.errors.append('LioArrivalView.swift: missing 7-lang officialNoticeAlwaysWins copy')

    # Domain 2: AI disclosure 7 languages.
    footer_src = contents.get('ios/Modules/CJShell/Sources/CJLioUser/LioAnswerFooter.swift', '')
    for case in ('.english:', '.chinese:', '.french:', '.japanese:', '.russian:', '.spanish:', '.korean:'):
        if case not in footer_src:
            res.errors.append(f'LioAnswerFooter.swift: missing {case} branch')

    # Domain 3: PrivacySummary 7 languages + anchors.
    priv_src = contents.get('ios/Modules/CJShell/Sources/CJShell/PrivacySummary.swift', '')
    for anchor in ('https://go2china.space/privacy', 'hello@go2china.space', 'currentVersion = "1.8"'):
        if anchor not in priv_src:
            res.errors.append(f'PrivacySummary.swift: missing anchor {anchor!r}')
    for case in ('.english:', '.chinese:', '.french:', '.japanese:', '.russian:', '.spanish:', '.korean:'):
        if case not in priv_src:
            res.errors.append(f'PrivacySummary.swift: missing {case} branch')

    res.metrics['ios_high_risk_files_checked'] = len(contents)
    return res


# ---------------------------------------------------------------------------
# Check 6: Web Chat v4_i18n.js (Domains 1, 2, 3)
# ---------------------------------------------------------------------------

def _load_v4_i18n_dict(v4_path: Path) -> dict[str, Any]:
    script = (
        f"import {{ V4_COPY, V4_SUPPORTED_LOCALES }} from {json.dumps(v4_path.resolve().as_uri())};\n"
        "console.log(JSON.stringify({ locales: V4_SUPPORTED_LOCALES, copy: V4_COPY }));\n"
    )
    proc = subprocess.run(
        ['node', '--input-type=module', '-e', script],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(f'node failed to load v4_i18n.js: {proc.stderr.strip()}')
    return json.loads(proc.stdout)


def check_web_v4_i18n(repo_root: Path) -> CheckResult:
    res = CheckResult('web_v4_i18n')
    v4_path = repo_root / 'web/chat/v4_i18n.js'
    if not v4_path.is_file():
        res.errors.append(f'web/chat/v4_i18n.js: missing file {v4_path}')
        return res

    try:
        data = _load_v4_i18n_dict(v4_path)
    except Exception as exc:
        res.errors.append(str(exc))
        return res

    copy_map = data.get('copy', {})
    for lang in SUPPORTED_LOCALES:
        if lang not in copy_map:
            res.errors.append(f'web/chat/v4_i18n.js: missing locale {lang!r} in V4_COPY')
    if res.errors:
        return res

    en_dict = copy_map['en']
    en_keys = set(en_dict.keys())
    checked_keys = 0

    for lang in SUPPORTED_LOCALES:
        d = copy_map[lang]
        keys = set(d.keys())
        missing = sorted(en_keys - keys)
        extra = sorted(keys - en_keys)
        if missing:
            res.errors.append(f'web/chat/v4_i18n.js:{lang}: missing keys {missing}')
        if extra:
            res.errors.append(f'web/chat/v4_i18n.js:{lang}: extra keys {extra}')

        for k in sorted(en_keys & keys):
            ev = en_dict[k]
            lv = d[k]
            checked_keys += 1
            if isinstance(ev, str) and isinstance(lv, str):
                if FORBIDDEN_PLACEHOLDER_RE.search(lv):
                    res.errors.append(f'web/chat/v4_i18n.js:{lang}.{k}: forbidden placeholder token')
                if _extract_placeholders(lv) != _extract_placeholders(ev):
                    res.errors.append(
                        f'web/chat/v4_i18n.js:{lang}.{k}: placeholder mismatch '
                        f'({_extract_placeholders(lv)} vs en {_extract_placeholders(ev)})'
                    )
                if k == 'emergencyBystanderZh':
                    if lv != EXPECTED_V4_BYSTANDER_ZH:
                        res.errors.append(f'web/chat/v4_i18n.js:{lang}.emergencyBystanderZh altered from Chinese bystander text')
                elif lang in FIVE_TARGET_LOCALES and k not in V4_ALLOWED_EN_IDENTICAL_KEYS:
                    if lv.strip() == ev.strip() and ev.strip() not in V4_ALLOWED_BRAND_VALUES:
                        res.errors.append(f'web/chat/v4_i18n.js:{lang}.{k}: untranslated English copy {lv!r}')
            elif k == 'emergencyNumbers' and isinstance(lv, list):
                nums = tuple(item.get('number') for item in lv if isinstance(item, dict))
                if nums != EXPECTED_V4_EMERGENCY_NUMBERS:
                    res.errors.append(
                        f'web/chat/v4_i18n.js:{lang}.emergencyNumbers: mismatch {nums} vs {EXPECTED_V4_EMERGENCY_NUMBERS}'
                    )
                for item in lv:
                    if not isinstance(item, dict):
                        continue
                    num = item.get('number')
                    title = str(item.get('title', ''))
                    note = str(item.get('note', ''))
                    zh_label = str(item.get('zh', ''))
                    if not title.strip() or not note.strip() or not _has_han(zh_label):
                        res.errors.append(f'web/chat/v4_i18n.js:{lang}.emergencyNumbers[{num}]: incomplete fields')
                    if num == '12308' and '+86-10-12308' not in note:
                        res.errors.append(f'web/chat/v4_i18n.js:{lang}.emergencyNumbers[12308]: missing +86-10-12308')

    res.metrics['v4_i18n_keys_checked'] = checked_keys
    return res


# ---------------------------------------------------------------------------
# Check 7: Web High-Risk Guides (Domains 1 & 2)
# ---------------------------------------------------------------------------

def check_web_high_risk_guides(repo_root: Path) -> CheckResult:
    res = CheckResult('web_high_risk_guides')
    guide_langs = ('en', 'fr', 'ja', 'ru', 'es', 'ko')
    expected_slugs = {
        'china-emergency-numbers-embassies': {'110', '119', '120', '12367'},
        'china-food-allergy-diet-cards': {'120'},
        'china-visa-free-240-hour-transit': {'12367'},
    }
    checked = 0
    for lang in guide_langs:
        p = repo_root / f'web/src/data/guides-{lang}.ts'
        txt = _read_text(p, res.errors, res.name)
        if txt is None:
            continue
        parts = txt.split("slug: '")
        by_slug: dict[str, str] = {}
        for part in parts[1:]:
            slug = part.split("'", 1)[0]
            by_slug[slug] = part
        for slug, req_nums in expected_slugs.items():
            if slug not in by_slug:
                res.errors.append(f'web/src/data/guides-{lang}.ts: missing high-risk guide {slug!r}')
                continue
            body = by_slug[slug]
            checked += 1
            found = _extract_hotlines(body)
            missing_nums = sorted(req_nums - found)
            if missing_nums:
                res.errors.append(f'web/src/data/guides-{lang}.ts:{slug}: missing hotlines {missing_nums}')
            if slug == 'china-visa-free-240-hour-transit' and '240' not in body:
                res.errors.append(f'web/src/data/guides-{lang}.ts:{slug}: missing 240-hour policy marker')

    res.metrics['web_guides_checked'] = checked
    return res


# ---------------------------------------------------------------------------
# Check 8: 7-Language App Store Metadata (Domain 3)
# ---------------------------------------------------------------------------

def check_app_store_metadata(repo_root: Path, strict: bool = True) -> CheckResult:
    res = CheckResult('app_store_metadata_7lang')
    path = repo_root / 'docs/release/app-store-metadata-7lang.json'
    raw = _read_text(path, res.errors, res.name)
    if raw is None:
        return res

    try:
        doc = json.loads(raw)
    except json.JSONDecodeError as exc:
        res.errors.append(f'app-store-metadata-7lang.json: invalid JSON: {exc}')
        return res

    locales = doc.get('locales')
    if not isinstance(locales, dict):
        res.errors.append('app-store-metadata-7lang.json: missing locales object')
        return res

    en_entry = locales.get('en-US', {})
    required_plist_keys = (
        'NSLocationWhenInUseUsageDescription',
        'NSCameraUsageDescription',
        'NSMicrophoneUsageDescription',
        'NSPhotoLibraryUsageDescription',
    )

    checked = 0
    for asc_locale, app_lang in ASC_LOCALE_MAP.items():
        if asc_locale not in locales:
            res.errors.append(f'app-store-metadata-7lang.json: missing ASC locale {asc_locale!r}')
            continue
        entry = locales[asc_locale]
        checked += 1
        if entry.get('app_lang') != app_lang:
            res.errors.append(f'app-store-metadata-7lang.json:{asc_locale}: app_lang mismatch')

        for field_name, max_len in ASC_FIELD_LIMITS.items():
            val = entry.get(field_name)
            if not isinstance(val, str) or not val.strip():
                res.errors.append(f'app-store-metadata-7lang.json:{asc_locale}.{field_name}: missing/empty')
                continue
            if len(val) > max_len:
                res.errors.append(
                    f'app-store-metadata-7lang.json:{asc_locale}.{field_name}: exceeds Apple ASC limit '
                    f'({len(val)} > {max_len})'
                )
            if FORBIDDEN_PLACEHOLDER_RE.search(val):
                res.errors.append(f'app-store-metadata-7lang.json:{asc_locale}.{field_name}: forbidden placeholder')
            if app_lang in FIVE_TARGET_LOCALES and field_name != 'app_name':
                if isinstance(en_entry.get(field_name), str) and val.strip() == en_entry[field_name].strip():
                    res.errors.append(
                        f'app-store-metadata-7lang.json:{asc_locale}.{field_name}: untranslated copy of en-US'
                    )
            if field_name in ('subtitle', 'promotional_text', 'description', 'whats_new'):
                _check_script_sanity(
                    app_lang, val, f'app-store-metadata.{asc_locale}.{field_name}', res.errors, allow_han=False
                )

        if entry.get('privacy_policy_url') != 'https://go2china.space/privacy':
            res.errors.append(f'app-store-metadata-7lang.json:{asc_locale}: invalid privacy_policy_url')
        if entry.get('support_url') != 'https://go2china.space':
            res.errors.append(f'app-store-metadata-7lang.json:{asc_locale}: invalid support_url')
        if entry.get('support_email') != 'hello@go2china.space':
            res.errors.append(f'app-store-metadata-7lang.json:{asc_locale}: invalid support_email')

        desc = str(entry.get('description', ''))
        for anchor in ('https://go2china.space/privacy', 'hello@go2china.space', '1.8', '240'):
            if anchor not in desc:
                res.errors.append(f'app-store-metadata-7lang.json:{asc_locale}.description: missing anchor {anchor!r}')
        found_nums = _extract_hotlines(desc)
        missing_nums = sorted(set(EXPECTED_V4_EMERGENCY_NUMBERS) - found_nums)
        if missing_nums:
            res.errors.append(
                f'app-store-metadata-7lang.json:{asc_locale}.description: missing emergency numbers {missing_nums}'
            )

        plist_draft = entry.get('info_plist_usage_descriptions_draft', {})
        for pkey in required_plist_keys:
            pval = plist_draft.get(pkey)
            if not isinstance(pval, str) or not pval.strip():
                res.errors.append(f'app-store-metadata-7lang.json:{asc_locale}: missing {pkey}')
            elif app_lang in FIVE_TARGET_LOCALES:
                en_pval = en_entry.get('info_plist_usage_descriptions_draft', {}).get(pkey, '')
                if pval.strip() == en_pval.strip():
                    res.errors.append(f'app-store-metadata-7lang.json:{asc_locale}.{pkey}: untranslated copy of en-US')

        if strict:
            if not isinstance(entry.get('native_reviewed'), bool) or not isinstance(entry.get('store_signoff'), bool):
                res.errors.append(f'app-store-metadata-7lang.json:{asc_locale}: invalid review/signoff flags')

    res.metrics['asc_locales_checked'] = checked
    return res


# ---------------------------------------------------------------------------
# Check 9: Native-Speaker Human Review Sign-Off Pack Sync
# ---------------------------------------------------------------------------

def check_signoff_pack(repo_root: Path) -> CheckResult:
    res = CheckResult('signoff_pack_sync')
    path = repo_root / 'docs/verification/m5-3645-i18n-high-risk-signoff-pack.md'
    txt = _read_text(path, res.errors, res.name)
    if txt is None:
        return res

    for anchor in REQUIRED_SIGNOFF_ANCHORS:
        if anchor not in txt:
            res.errors.append(f'm5-3645-i18n-high-risk-signoff-pack.md: missing required anchor {anchor}')

    # Every authoritative hotline and privacy anchor must appear in the sign-off pack.
    for token in ('110', '120', '119', '122', '12301', '12308', '12315', '12345', '12356', '12367',
                  'https://go2china.space/privacy', 'hello@go2china.space', '1.8', '240'):
        if token not in txt:
            res.errors.append(f'm5-3645-i18n-high-risk-signoff-pack.md: missing key anchor {token!r}')

    # Every backticked repository file path referenced in the pack must exist.
    path_refs = sorted(set(re.findall(
        r'`((?:ios|backend|web|docs|scripts|knowledge)/[A-Za-z0-9._/\-]+(?:\.[A-Za-z0-9]+))(?::\d+(?:-\d+)?)?`',
        txt,
    )))
    if not path_refs:
        res.errors.append('m5-3645-i18n-high-risk-signoff-pack.md: no source file paths referenced')
    missing_refs: list[str] = []
    for ref in path_refs:
        if not (repo_root / ref).exists():
            missing_refs.append(ref)
    if missing_refs:
        res.errors.append(f'm5-3645-i18n-high-risk-signoff-pack.md: broken source path refs {missing_refs}')

    # Verify all 5 target languages × 3 domains have sign-off checkboxes.
    for lang in FIVE_TARGET_LOCALES:
        for domain_idx in (1, 2, 3):
            marker = f'[{lang.upper()}-D{domain_idx}]'
            if not re.search(rf'- \[[ xX]\]\s+`?{re.escape(marker)}`?', txt):
                res.errors.append(
                    f'm5-3645-i18n-high-risk-signoff-pack.md: missing sign-off checkbox for {marker}'
                )

    res.metrics['signoff_referenced_files_verified'] = len(path_refs)
    return res


def run_all_checks(repo_root: Path, strict: bool = True) -> dict[str, Any]:
    results = [
        check_backend_locale_registry(repo_root),
        check_backend_safety_lexicon(repo_root, strict=strict),
        check_backend_allergy_lexicon(repo_root, strict=strict),
        check_backend_harness_fallbacks(repo_root),
        check_ios_high_risk_sources(repo_root),
        check_web_v4_i18n(repo_root),
        check_web_high_risk_guides(repo_root),
        check_app_store_metadata(repo_root, strict=strict),
        check_signoff_pack(repo_root),
    ]
    all_errors = [err for r in results for err in r.errors]
    return {
        'ok': not all_errors,
        'strict': strict,
        'repo_root': str(repo_root),
        'checks': [
            {
                'name': r.name,
                'ok': r.ok,
                'errors': r.errors,
                'warnings': r.warnings,
                'metrics': r.metrics,
            }
            for r in results
        ],
        'error_count': len(all_errors),
        'errors': all_errors,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description='Check 7-language high-risk i18n parity across iOS, Backend, Web, App Store metadata & sign-off pack.'
    )
    parser.add_argument(
        '--repo-root',
        type=Path,
        default=Path(__file__).resolve().parent.parent,
        help='Repository root directory (defaults to parent of scripts/).',
    )
    parser.add_argument(
        '--strict',
        action='store_true',
        help='Enforce strict metadata & I18N-03 review-flag validation.',
    )
    parser.add_argument(
        '--json',
        action='store_true',
        dest='as_json',
        help='Emit machine-readable JSON report.',
    )
    args = parser.parse_args(argv)
    report = run_all_checks(args.repo_root.resolve(), strict=args.strict)

    if args.as_json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        status = 'PASS' if report['ok'] else 'FAIL'
        print(f'I18N High-Risk Parity Gate ({status}, strict={report["strict"]}):')
        for chk in report['checks']:
            mark = 'PASS' if chk['ok'] else 'FAIL'
            metrics_str = ', '.join(f'{k}={v}' for k, v in chk['metrics'].items())
            print(f'  [{mark}] {chk["name"]} ({metrics_str})')
            for err in chk['errors']:
                print(f'    - ERROR: {err}')
        if not report['ok']:
            print(f'Total errors: {report["error_count"]}')

    return 0 if report['ok'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
