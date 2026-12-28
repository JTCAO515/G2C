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

SUPPORTED_LOCALES: tuple[str, ...] = ('zh', 'en', 'fr', 'ja', 'ru', 'es', 'ko', 'de')
SIX_TARGET_LOCALES: tuple[str, ...] = ('fr', 'ja', 'ru', 'es', 'ko', 'de')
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
# Non-mainland-China emergency numbers that must never replace mainland hotlines in safety copy.
FOREIGN_EMERGENCY_RE = re.compile(r'(?<!\d)(?:911|999|112|000)(?!\d)')
FOREIGN_NEGATION_RE = re.compile(
    r'(?:not|no|non|pas|не|非|不是|ではなく|아니라)\s*$',
    re.IGNORECASE,
)
PLACEHOLDER_RE = re.compile(r'\{[^{}]*\}|%[0-9]*\$?[@dsf]|%\.\d+f')
FORBIDDEN_PLACEHOLDER_RE = re.compile(
    r'(?<![A-Za-z])(?:TODO|FIXME|TBD|PLACEHOLDER|LOREM IPSUM)(?![A-Za-z])|待\s*#\d+|(?i:pending\s+#\d+)'
)
SWIFT_STRING_LITERAL_RE = re.compile(r'"""[\s\S]*?"""|"(?:\\.|[^"\\\n])*"')

# Strictly English-only words (zero French/Spanish homographs) to catch untranslated English leaks in fr/es.
ENGLISH_ONLY_WORDS_RE = re.compile(
    r"\b(?:the|you|your|yours|they|them|their|we|our|please|immediately|nearest|someone|anything|"
    r"cannot|can't|don't|doesn't|isn't|aren't|won't|should|could|would|must|before|after|because|"
    r"about|which|where|when|while|without|within|through|between|against|during|until|always|"
    r"never|only|also|keep|call|ask|tell|show|check|need|unsafe|receipts|stay|days|left|exit|"
    r"notice|wins|rules|stored|phone|device|kitchen|shared|seasonings|tasting|guarantee|overstay|"
    r"embassy|consulate|fire|theft|robbery|scam|passport|airport|driver|address|carrier|booking|"
    r"links|privacy|policy|account|settings|memory|location|feedback|helpful|generated|mistakes|"
    r"important|official|with|from|this|that|these|those|have|has|will|if|and|not)\b",
    re.IGNORECASE,
)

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
    'de': ('englisch',),
}

CLOSED_ALLERGENS: tuple[str, ...] = (
    'peanut', 'treeNuts', 'shellfish', 'fish', 'egg', 'milk', 'wheat', 'soy', 'sesame',
)

EXPECTED_V4_EMERGENCY_NUMBERS: tuple[str, ...] = ('110', '120', '119', '122', '12308', '12367')
EXPECTED_V4_BYSTANDER_ZH = '我需要紧急帮助，请帮我拨打下面的电话并告诉对方我的位置，谢谢！'

V4_ALLOWED_EN_IDENTICAL_KEYS: frozenset[str] = frozenset({'emergencyBystanderZh'})
V4_ALLOWED_BRAND_VALUES: frozenset[str] = frozenset({'Lio', 'AMap', 'DiDi', 'Alipay', 'WeChat Pay', 'Go2China'})
# Genuine cognates that legitimately match English in French.
V4_ALLOWED_EMERGENCY_TITLE_COGNATES: dict[tuple[str, str], frozenset[str]] = {
    ('fr', '110'): frozenset({'Police'}),
}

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


def _looks_like_english_sentence(text: str) -> bool:
    """Detect untranslated English sentences accidentally left inside fr/es copy."""
    hits = {m.group(0).lower() for m in ENGLISH_ONLY_WORDS_RE.finditer(text)}
    return len(hits) >= 2


def _check_no_foreign_emergency(text: str, label: str, errors: list[str]) -> None:
    for m in FOREIGN_EMERGENCY_RE.finditer(text):
        before = text[:m.start()]
        if m.group(0) == '000' and re.search(r'(?:\d[,.\s\u00a0]|[A-Fa-f])$', before):
            continue
        prefix = text[max(0, m.start() - 24):m.start()]
        if FOREIGN_NEGATION_RE.search(prefix):
            continue
        errors.append(
            f'{label}: forbidden non-mainland emergency number {m.group(0)!r} found in {text!r}'
        )


def _check_script_sanity(
    lang: str,
    text: str,
    label: str,
    errors: list[str],
    *,
    allow_han: bool = False,
    check_english_leak: bool = True,
) -> None:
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
    if not allow_han and lang in ('fr', 'ru', 'es', 'ko', 'de') and _has_han(text):
        errors.append(f'{label}: unexpected Hanzi leaked into {lang}: {text!r}')
    if check_english_leak and lang in ('fr', 'es') and _looks_like_english_sentence(text):
        errors.append(f'{label}: untranslated English sentence detected in {lang}: {text!r}')
    if check_english_leak and lang == 'de':
        hits = {m.group(0).lower() for m in ENGLISH_ONLY_WORDS_RE.finditer(text)} - {'not', 'in', 'an'}
        if len(hits) >= 2:
            errors.append(f'{label}: untranslated English sentence detected in de: {text!r}')


def _check_review_status_consistency(entry: dict[str, Any], label: str, errors: list[str]) -> None:
    """Enforce strict I18N-03 consistency so status and native_reviewed can never contradict."""
    status = entry.get('status')
    reviewed = entry.get('native_reviewed')
    if status not in ('ai_draft', 'native_reviewed') or not isinstance(reviewed, bool):
        errors.append(f'{label}: invalid review metadata ({status!r}, {reviewed!r})')
        return
    if (status == 'native_reviewed') != (reviewed is True):
        errors.append(
            f'{label}: contradictory review metadata (status={status!r}, native_reviewed={reviewed!r})'
        )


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

    if "SUPPORTED_LOCALES = ('zh', 'en', 'fr', 'ja', 'ru', 'es', 'ko', 'de')" not in src:
        res.errors.append('backend/cj_api/i18n_locales.py: SUPPORTED_LOCALES drifted from canonical 8-lang tuple')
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

def _extract_gate_en_lines(gate_src: str) -> dict[str, str]:
    """Parse reviewed English LINES / _DECLINE_LINES from lio_safety_gate.py via AST."""
    en_lines: dict[str, str] = {}
    try:
        tree = ast.parse(gate_src)
    except SyntaxError:
        return en_lines
    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            if node.targets[0].id in ('LINES', '_DECLINE_LINES'):
                try:
                    val = ast.literal_eval(node.value)
                except Exception:
                    continue
                if isinstance(val, dict):
                    for k, by_lang in val.items():
                        if isinstance(by_lang, dict) and isinstance(by_lang.get('en'), str):
                            en_lines[k] = by_lang['en']
    return en_lines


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

    gate_en_lines = _extract_gate_en_lines(gate_src) if gate_src else {}

    checked_entries = 0
    for key, expected_nums in EXPECTED_SAFETY_HOTLINES.items():
        if key not in lines:
            res.errors.append(f'lio_safety_lexicon.v1.json: missing safety line key {key!r}')
            continue
        bucket = lines[key]
        if not isinstance(bucket, dict):
            res.errors.append(f'lio_safety_lexicon.v1.json: lines.{key} is not an object')
            continue

        en_baseline = gate_en_lines.get(key)
        seen_texts: dict[str, str] = {}

        for lang in SIX_TARGET_LOCALES:
            if lang not in bucket:
                res.errors.append(f'lio_safety_lexicon.v1.json: missing lines.{key}.{lang}')
                continue
            entry = bucket[lang]
            if not isinstance(entry, dict) or not isinstance(entry.get('text'), str):
                res.errors.append(f'lio_safety_lexicon.v1.json: invalid entry lines.{key}.{lang}')
                continue
            text = entry['text']
            label = f'lio_safety_lexicon.lines.{key}.{lang}'
            checked_entries += 1
            seen_texts[lang] = text.strip()

            _check_script_sanity(lang, text, f'lio_safety_lexicon.lines.{key}', res.errors)
            _check_no_foreign_emergency(text, label, res.errors)

            if en_baseline and text.strip().lower() == en_baseline.strip().lower():
                res.errors.append(f'{label}: untranslated verbatim copy of en baseline')

            found_nums = _extract_hotlines(text)
            if found_nums != expected_nums:
                res.errors.append(
                    f'{label}: hotline mismatch '
                    f'(found {sorted(found_nums)}, expected {sorted(expected_nums)})'
                )

            if key == 'overstay':
                cues = OVERSTAY_ENGLISH_SERVICE_CUES[lang]
                if not any(c in text.lower() for c in cues):
                    res.errors.append(
                        f'lio_safety_lexicon.lines.overstay.{lang}: missing English-service availability note'
                    )

            if strict:
                _check_review_status_consistency(entry, label, res.errors)

        if 'fr' in seen_texts and 'es' in seen_texts and seen_texts['fr'].lower() == seen_texts['es'].lower():
            res.errors.append(f'lio_safety_lexicon.lines.{key}: fr and es texts are identical')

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
        seen_texts: dict[str, str] = {}
        for lang in SIX_TARGET_LOCALES:
            entry = drafts[key].get(lang)
            if not isinstance(entry, dict) or not isinstance(entry.get('text'), str):
                res.errors.append(f'lio_allergy_lexicon.v1.json: missing disclaimer_drafts.{key}.{lang}')
                continue
            text = entry['text']
            label = f'lio_allergy_lexicon.disclaimer_drafts.{key}.{lang}'
            checked += 1
            seen_texts[lang] = text.strip()
            _check_script_sanity(lang, text, f'lio_allergy_lexicon.disclaimer_drafts.{key}', res.errors)
            _check_no_foreign_emergency(text, label, res.errors)
            ph = _extract_placeholders(text)
            if ph != expected_ph:
                res.errors.append(
                    f'{label}: placeholder mismatch (found {ph}, expected {expected_ph})'
                )
            if strict:
                _check_review_status_consistency(entry, label, res.errors)

        if 'fr' in seen_texts and 'es' in seen_texts and seen_texts['fr'].lower() == seen_texts['es'].lower():
            res.errors.append(f'lio_allergy_lexicon.disclaimer_drafts.{key}: fr and es texts are identical')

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
            label = f'failure.py:{base_name}.{lang}'
            _check_script_sanity(lang, val, f'failure.py:{base_name}', res.errors)
            _check_no_foreign_emergency(val, label, res.errors)
            if lang in SIX_TARGET_LOCALES and val.strip().lower() == en_val.strip().lower():
                res.errors.append(f'{label}: untranslated copy of en baseline')
            if _extract_placeholders(val) != en_ph:
                res.errors.append(f'{label}: placeholder mismatch vs en')
        if isinstance(merged.get('fr'), str) and isinstance(merged.get('es'), str):
            if merged['fr'].strip().lower() == merged['es'].strip().lower():
                res.errors.append(f'failure.py:{base_name}: fr and es texts are identical')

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


def _unescape_swift_string(raw: str) -> str:
    return (
        raw.replace('\\"', '"')
        .replace("\\'", "'")
        .replace('\\n', '\n')
        .replace('\\\\', '\\')
    )


def _extract_func_block(src: str, signature_prefix: str) -> str | None:
    """Extract a brace-balanced Swift function/property block starting at `signature_prefix`."""
    idx = src.find(signature_prefix)
    if idx == -1:
        return None
    brace_start = src.find('{', idx)
    if brace_start == -1:
        return None
    depth = 0
    in_str = False
    escape = False
    for pos in range(brace_start, len(src)):
        ch = src[pos]
        if in_str:
            if escape:
                escape = False
            elif ch == '\\':
                escape = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
        elif ch == '{':
            depth += 1
        elif ch == '}':
            depth -= 1
            if depth == 0:
                return src[brace_start:pos + 1]
    return None


def _extract_paren_calls(src: str, call_prefix: str) -> list[str]:
    """Extract string-aware balanced `call_prefix ... )` argument lists from Swift source."""
    results: list[str] = []
    pos = 0
    while True:
        idx = src.find(call_prefix, pos)
        if idx == -1:
            break
        start = idx + len(call_prefix)
        depth = 1
        in_str = False
        escape = False
        end = -1
        for i in range(start, len(src)):
            ch = src[i]
            if in_str:
                if escape:
                    escape = False
                elif ch == '\\':
                    escape = True
                elif ch == '"':
                    in_str = False
                continue
            if ch == '"':
                in_str = True
            elif ch == '(':
                depth += 1
            elif ch == ')':
                depth -= 1
                if depth == 0:
                    end = i
                    break
        if end == -1:
            break
        results.append(src[start:end])
        pos = end + 1
    return results


def _extract_first_i18n_after(src: str, anchor: str) -> str | None:
    """Return the first balanced multi-language helper argument block after `anchor`."""
    idx = src.find(anchor)
    if idx == -1:
        return None
    tail = src[idx:]
    best_pos: int | None = None
    best_prefix: str | None = None
    for prefix in ('LioShowCardI18n.text(', 'language.pick(', 'l.pick(', 'LioTripLocaleCopy.pick(', 'LioV4FocusCopy.pick('):
        pos = tail.find(prefix)
        if pos != -1 and (best_pos is None or pos < best_pos):
            best_pos = pos
            best_prefix = prefix
    if best_prefix is None:
        return None
    calls = _extract_paren_calls(tail[best_pos:], best_prefix)
    return calls[0] if calls else None


def _parse_i18n_text_args(block: str) -> dict[str, str]:
    """Extract labeled `en: "..."`, `zh: "..."`, ..., `de: "..."` string arguments from a Swift block."""
    out: dict[str, str] = {}
    for m in re.finditer(r'\b(en|zh|fr|ja|ru|es|ko|de)\s*:\s*"((?:\\.|[^"\\\n])*)"', block):
        out[m.group(1)] = _unescape_swift_string(m.group(2))
    return out


def _check_swift_7lang_block(
    block: str | None,
    label: str,
    errors: list[str],
    *,
    required_hotlines: set[str] | None = None,
    required_substrings: tuple[str, ...] = (),
    allow_han: bool = False,
) -> int:
    if block is None:
        errors.append(f'{label}: missing Swift function/block')
        return 0
    parsed = _parse_i18n_text_args(block)
    checked = 0
    en_text = parsed.get('en', '')
    for lang in SUPPORTED_LOCALES:
        val = parsed.get(lang)
        if val is None:
            errors.append(f'{label}: missing {lang}: branch')
            continue
        checked += 1
        branch_label = f'{label}.{lang}'
        _check_script_sanity(lang, val, label, errors, allow_han=allow_han)
        _check_no_foreign_emergency(val, branch_label, errors)
        if lang in SIX_TARGET_LOCALES and en_text and val.strip().lower() == en_text.strip().lower():
            errors.append(f'{branch_label}: untranslated copy of en branch')
        if required_hotlines is not None:
            found = _extract_hotlines(val)
            missing = sorted(required_hotlines - found)
            if missing:
                errors.append(
                    f'{branch_label}: missing required hotlines {missing} (found {sorted(found)})'
                )
        for sub in required_substrings:
            if sub not in val:
                errors.append(f'{branch_label}: missing required marker {sub!r}')
    return checked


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
                _check_no_foreign_emergency(lit, rel, res.errors)

    # Modules that must have zero production 2-language `language.text(...)` fallback calls.
    no_2lang_files = [
        'ios/Modules/CJShell/Sources/CJLioUser/Commerce/LioVisaStayCountdown.swift',
        'ios/Modules/CJShell/Sources/CJLioUser/Commerce/LioAntiScamGuideView.swift',
        'ios/Modules/CJShell/Sources/CJLioUser/LioLocalSupportView.swift',
        'ios/Modules/CJShell/Sources/CJLioUser/LioMedicalCardView.swift',
        'ios/Modules/CJShell/Sources/CJLioUser/LioPrivacyPaths.swift',
        'ios/Modules/CJShell/Sources/CJLioUser/LioArrivalChecklist.swift',
        'ios/Modules/CJShell/Sources/CJLioUser/LioArrivalView.swift',
    ]
    for rel in no_2lang_files:
        txt = contents.get(rel)
        if txt is None:
            continue
        prod_txt = _strip_swift_debug_blocks(txt)
        if re.search(r'\blanguage\.text\s*\(|\bl\.text\s*\(', prod_txt):
            res.errors.append(f'{rel}: still contains 2-language .text(en, zh) call in production code')

    branches_checked = 0

    # Domain 1: Allergy staff card BrightFace + {} placeholder + 7-lang branch parity.
    allergy_src = contents.get('ios/Modules/CJShell/Sources/CJLioUser/LioAllergyOffer.swift', '')
    if '我们这桌有人对{}过敏。请不要放，包括调料、酱汁和高汤，也请不要共用锅和油。不确定请告诉我们。' not in allergy_src:
        res.errors.append('LioAllergyOffer.swift: immutable Chinese allergy staff template missing or altered')
    branches_checked += _check_swift_7lang_block(
        _extract_func_block(allergy_src, 'static func outsideTheListDraft'),
        'LioAllergyOffer.outsideTheListDraft',
        res.errors,
    )
    traveler_block = _extract_func_block(allergy_src, 'static func travelerTemplateDraft')
    if traveler_block is None:
        res.errors.append('LioAllergyOffer.swift: missing travelerTemplateDraft')
    else:
        parsed_tr = _parse_i18n_text_args(traveler_block)
        for lang in SIX_TARGET_LOCALES:
            val = parsed_tr.get(lang)
            if val is None:
                res.errors.append(f'LioAllergyOffer.travelerTemplateDraft: missing {lang}: branch')
            else:
                branches_checked += 1
                _check_script_sanity(lang, val, 'LioAllergyOffer.travelerTemplateDraft', res.errors)
                if _extract_placeholders(val) != ['{}']:
                    res.errors.append(f'LioAllergyOffer.travelerTemplateDraft.{lang}: missing {{}} placeholder')

    # Domain 1: FocusV4 Offline Emergency hotlines — verify all 6 hotlines carry all 8 language titles.
    v4_copy_src = contents.get('ios/Modules/CJShell/Sources/CJLioUser/FocusV4/LioV4FocusCopy.swift', '')
    hotline_blocks = _extract_paren_calls(v4_copy_src, 'LioV4EmergencyHotline(')
    v4_nums_found: list[str] = []
    for hb in hotline_blocks:
        num_m = re.search(r'number:\s*"([^"]+)"', hb)
        if not num_m:
            continue
        num = num_m.group(1)
        v4_nums_found.append(num)
        for field_lang, code in (
            ('titleZH', 'zh'), ('titleEN', 'en'), ('titleFR', 'fr'),
            ('titleJA', 'ja'), ('titleRU', 'ru'), ('titleES', 'es'), ('titleKO', 'ko'), ('titleDE', 'de'),
        ):
            fm = re.search(rf'{field_lang}:\s*"((?:\\.|[^"\\\n])*)"', hb)
            if not fm:
                res.errors.append(f'LioV4FocusCopy.hotlines[{num}]: missing {field_lang}')
            else:
                val = _unescape_swift_string(fm.group(1))
                branches_checked += 1
                _check_script_sanity(code, val, f'LioV4FocusCopy.hotlines[{num}]', res.errors, check_english_leak=False)
    if tuple(v4_nums_found) != EXPECTED_V4_EMERGENCY_NUMBERS:
        res.errors.append(
            f'LioV4FocusCopy.swift: hotlines mismatch {tuple(v4_nums_found)} vs {EXPECTED_V4_EMERGENCY_NUMBERS}'
        )

    # Domain 1: Anti-Scam per-language hotline parity (every single language must carry 110 / 12315 / 120).
    scam_src = contents.get('ios/Modules/CJShell/Sources/CJLioUser/Commerce/LioAntiScamGuideView.swift', '')
    branches_checked += _check_swift_7lang_block(
        _extract_func_block(scam_src, 'static func offlineFootnote'),
        'LioAntiScamCopy.offlineFootnote',
        res.errors,
        required_hotlines={'110', '12315'},
    )
    branches_checked += _check_swift_7lang_block(
        _extract_func_block(scam_src, 'static func policeCardHeader'),
        'LioAntiScamCopy.policeCardHeader',
        res.errors,
        required_hotlines={'110'},
    )
    branches_checked += _check_swift_7lang_block(
        _extract_func_block(scam_src, 'static func policeCardSubtitle'),
        'LioAntiScamCopy.policeCardSubtitle',
        res.errors,
        required_hotlines={'110'},
    )
    police_fn = _extract_func_block(scam_src, 'static func police110Card(for language: LioLanguage)')
    if police_fn is None:
        res.errors.append('LioAntiScamGuideView.swift: missing police110Card(for:)')
    else:
        for swift_case, code in (
            ('french', 'fr'), ('japanese', 'ja'), ('russian', 'ru'), ('spanish', 'es'), ('korean', 'ko'), ('german', 'de')
        ):
            m_lines = re.search(rf'case \.{swift_case}:\s*\[(.*?)\]', police_fn, re.DOTALL)
            if not m_lines:
                res.errors.append(f'LioAntiScamData.police110Card.{code}: missing localized lines')
            else:
                joined = ' '.join(_unescape_swift_string(s) for s in re.findall(r'"((?:\\.|[^"\\\n])*)"', m_lines.group(1)))
                branches_checked += 1
                _check_script_sanity(code, joined, f'LioAntiScamData.police110Card.lines.{code}', res.errors)
                if '110' not in _extract_hotlines(joined):
                    res.errors.append(f'LioAntiScamData.police110Card.lines.{code}: missing hotline 110')
            m_note = re.search(rf'case \.{swift_case}:\s*"((?:\\.|[^"\\\n])*)"', police_fn)
            if not m_note:
                res.errors.append(f'LioAntiScamData.police110Card.{code}: missing localized note')
            else:
                note_val = _unescape_swift_string(m_note.group(1))
                branches_checked += 1
                _check_script_sanity(code, note_val, f'LioAntiScamData.police110Card.note.{code}', res.errors, check_english_leak=False)
                if not {'12315', '120'}.issubset(_extract_hotlines(note_val)):
                    res.errors.append(f'LioAntiScamData.police110Card.note.{code}: missing 12315/120')

    # Domain 1: LocalSupportDirectory contacts 7-lang parity + authoritative numbers.
    support_src = contents.get('ios/Modules/CJShell/Sources/CJLioUser/LocalSupportDirectory.swift', '')
    for num in ('110', '120', '119', '122', '12345', '12367', '12315'):
        if f', {num}' not in support_src and f',\n            {num}' not in support_src:
            res.errors.append(f'LocalSupportDirectory.swift: missing numeric hotline constant {num}')
    for block_name in ('emergencyContacts', 'helpContacts', 'consumerContacts'):
        m_arr = re.search(rf'static let {block_name}\s*=\s*\[(.*?)\n    \]', support_src, re.DOTALL)
        if not m_arr:
            res.errors.append(f'LocalSupportDirectory.swift: missing {block_name}')
            continue
        for t_idx, t_body in enumerate(_extract_paren_calls(m_arr.group(1), 'Text(')):
            parsed_t = _parse_i18n_text_args(t_body)
            for lang in SUPPORTED_LOCALES:
                if lang not in parsed_t:
                    res.errors.append(f'LocalSupportDirectory.{block_name}[{t_idx}]: missing {lang}: field')
                else:
                    branches_checked += 1
                    _check_script_sanity(
                        lang, parsed_t[lang], f'LocalSupportDirectory.{block_name}[{t_idx}]', res.errors, check_english_leak=False
                    )

    # Domain 2: Visa stay countdown 7-lang per-branch verification + DatePicker locale.
    visa_src = contents.get('ios/Modules/CJShell/Sources/CJLioUser/Commerce/LioVisaStayCountdown.swift', '')
    if '.environment(\\.locale, language.locale)' not in visa_src:
        res.errors.append('LioVisaStayCountdown.swift: DatePicker missing .environment(\\.locale, language.locale)')
    branches_checked += _check_swift_7lang_block(
        _extract_func_block(visa_src, 'static func onDeviceDisclaimer'),
        'LioVisaStayCopy.onDeviceDisclaimer',
        res.errors,
    )
    visa_title_fn = _extract_func_block(visa_src, 'func title(_ language: LioLanguage)') or ''
    branches_checked += _check_swift_7lang_block(
        _extract_first_i18n_after(visa_title_fn, 'case .transit240h:'),
        'LioVisaStayPolicy.transit240h.title',
        res.errors,
        required_substrings=('240',),
    )
    visa_detail_fn = _extract_func_block(visa_src, 'func detail(_ language: LioLanguage)') or ''
    branches_checked += _check_swift_7lang_block(
        _extract_first_i18n_after(visa_detail_fn, 'case .transit240h:'),
        'LioVisaStayPolicy.transit240h.detail',
        res.errors,
        required_substrings=('10',),
    )

    # Domain 2: Arrival checklist emergency step (110 & 120 in EVERY language) + arrival view official notice.
    arrival_cl_src = contents.get('ios/Modules/CJShell/Sources/CJLioUser/LioArrivalChecklist.swift', '')
    arrival_sum_fn = _extract_func_block(arrival_cl_src, 'func summary(_ language: LioLanguage)') or ''
    branches_checked += _check_swift_7lang_block(
        _extract_first_i18n_after(arrival_sum_fn, 'case .emergency:'),
        'LioArrivalStep.emergency.summary',
        res.errors,
        required_hotlines={'110', '120'},
    )

    arrival_view_src = contents.get('ios/Modules/CJShell/Sources/CJLioUser/LioArrivalView.swift', '')
    if 'Locale(identifier: language == .chinese' in arrival_view_src:
        res.errors.append('LioArrivalView.swift: DatePicker still hardcodes zh_CN/en_US locale')
    branches_checked += _check_swift_7lang_block(
        _extract_func_block(arrival_view_src, 'static func officialNoticeAlwaysWins'),
        'LioArrivalCopy.officialNoticeAlwaysWins',
        res.errors,
    )

    # Domain 2: AI disclosure 8 languages.
    footer_src = contents.get('ios/Modules/CJShell/Sources/CJLioUser/LioAnswerFooter.swift', '')
    ai_disc_block = _extract_func_block(footer_src, 'static func text(_ language: LioLanguage)')
    if ai_disc_block is None:
        res.errors.append('LioAnswerFooter.swift: missing LioAIDisclosureFeature.text')
    else:
        for case_name, code in (
            ('english', 'en'), ('chinese', 'zh'), ('french', 'fr'),
            ('japanese', 'ja'), ('russian', 'ru'), ('spanish', 'es'), ('korean', 'ko'), ('german', 'de'),
        ):
            cm = re.search(rf'case \.{case_name}:\s*"((?:\\.|[^"\\\n])*)"', ai_disc_block)
            if not cm:
                res.errors.append(f'LioAIDisclosureFeature.text: missing .{case_name}')
            else:
                branches_checked += 1
                _check_script_sanity(code, _unescape_swift_string(cm.group(1)), 'LioAIDisclosureFeature.text', res.errors)

    # Domain 3: PrivacySummary 8 languages + anchors.
    priv_src = contents.get('ios/Modules/CJShell/Sources/CJShell/PrivacySummary.swift', '')
    for anchor in ('https://go2china.space/privacy', 'admin@go2china.space', 'currentVersion = "2.0"'):
        if anchor not in priv_src:
            res.errors.append(f'PrivacySummary.swift: missing anchor {anchor!r}')
    for case in ('.english:', '.chinese:', '.french:', '.japanese:', '.russian:', '.spanish:', '.korean:', '.german:'):
        if case not in priv_src:
            res.errors.append(f'PrivacySummary.swift: missing {case} branch')

    res.metrics['ios_high_risk_files_checked'] = len(contents)
    res.metrics['ios_localized_branches_checked'] = branches_checked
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
    en_emerg_by_num = {
        item['number']: item
        for item in en_dict.get('emergencyNumbers', [])
        if isinstance(item, dict) and 'number' in item
    }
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
                _check_no_foreign_emergency(lv, f'web/chat/v4_i18n.js:{lang}.{k}', res.errors)
                if _extract_placeholders(lv) != _extract_placeholders(ev):
                    res.errors.append(
                        f'web/chat/v4_i18n.js:{lang}.{k}: placeholder mismatch '
                        f'({_extract_placeholders(lv)} vs en {_extract_placeholders(ev)})'
                    )
                if k == 'emergencyBystanderZh':
                    if lv != EXPECTED_V4_BYSTANDER_ZH:
                        res.errors.append(f'web/chat/v4_i18n.js:{lang}.emergencyBystanderZh altered from Chinese bystander text')
                elif lang in SIX_TARGET_LOCALES and k not in V4_ALLOWED_EN_IDENTICAL_KEYS:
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
                    num = str(item.get('number', ''))
                    title = str(item.get('title', ''))
                    note = str(item.get('note', ''))
                    zh_label = str(item.get('zh', ''))
                    item_label = f'web/chat/v4_i18n.js:{lang}.emergencyNumbers[{num}]'
                    if not title.strip() or not note.strip() or not _has_han(zh_label):
                        res.errors.append(f'{item_label}: incomplete fields')
                        continue
                    _check_no_foreign_emergency(f'{title} {note}', item_label, res.errors)
                    _check_script_sanity(lang, title, f'{item_label}.title', res.errors, check_english_leak=False)
                    _check_script_sanity(lang, note, f'{item_label}.note', res.errors)
                    if lang in SIX_TARGET_LOCALES and num in en_emerg_by_num:
                        en_item = en_emerg_by_num[num]
                        allowed_titles = V4_ALLOWED_EMERGENCY_TITLE_COGNATES.get((lang, num), frozenset())
                        if title.strip() == str(en_item.get('title', '')).strip() and title.strip() not in allowed_titles:
                            res.errors.append(f'{item_label}.title: untranslated English fallback {title!r}')
                        if note.strip() == str(en_item.get('note', '')).strip():
                            res.errors.append(f'{item_label}.note: untranslated English fallback {note!r}')
                    if num == '12308' and '+86-10-12308' not in note:
                        res.errors.append(f'{item_label}: missing +86-10-12308')

    res.metrics['v4_i18n_keys_checked'] = checked_keys
    return res


# ---------------------------------------------------------------------------
# Check 7: Web High-Risk Guides (Domains 1 & 2)
# ---------------------------------------------------------------------------

def check_web_high_risk_guides(repo_root: Path) -> CheckResult:
    res = CheckResult('web_high_risk_guides')
    guide_langs = ('en', 'fr', 'ja', 'ru', 'es', 'ko', 'de')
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
        'NSPhotoLibraryAddUsageDescription',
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
            _check_no_foreign_emergency(val, f'app-store-metadata.{asc_locale}.{field_name}', res.errors)
            if app_lang in FIVE_TARGET_LOCALES and field_name != 'app_name':
                if isinstance(en_entry.get(field_name), str) and val.strip() == en_entry[field_name].strip():
                    res.errors.append(
                        f'app-store-metadata-7lang.json:{asc_locale}.{field_name}: untranslated copy of en-US'
                    )
            if field_name in ('subtitle', 'promotional_text', 'description', 'whats_new'):
                _check_script_sanity(
                    app_lang,
                    val,
                    f'app-store-metadata.{asc_locale}.{field_name}',
                    res.errors,
                    allow_han=False,
                    check_english_leak=(field_name != 'subtitle'),
                )

        if entry.get('privacy_policy_url') != 'https://go2china.space/privacy':
            res.errors.append(f'app-store-metadata-7lang.json:{asc_locale}: invalid privacy_policy_url')
        if entry.get('support_url') != 'https://go2china.space/support':
            res.errors.append(f'app-store-metadata-7lang.json:{asc_locale}: invalid support_url')
        if entry.get('support_email') != 'admin@go2china.space':
            res.errors.append(f'app-store-metadata-7lang.json:{asc_locale}: invalid support_email')

        desc = str(entry.get('description', ''))
        for anchor in ('https://go2china.space/privacy', 'admin@go2china.space', '2.0', '240'):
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
                  'https://go2china.space/privacy', 'admin@go2china.space', '2.0', '240'):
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
