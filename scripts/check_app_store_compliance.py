"""Automated App Store review compliance & bidirectional drift gate (Issue #3649).

Usage:
    uv run --locked python -B scripts/check_app_store_compliance.py

Enforces four fail-closed invariants without requiring PostgreSQL or network access:
  1. Strict bidirectional parity between `ios/App/PrivacyInfo.xcprivacy` (NSPrivacyCollectedDataTypes,
     NSPrivacyTracking=false, NSPrivacyAccessedAPITypes + reason codes), `tooling/release/app_flags.json`
     (including G2C_CHAT_REVIEW_CONSENT_ENABLED P0 gate), `lab/lib/providers.ts` 5-provider active whitelist,
     `docs/privacy/privacy-policy.md` (1.8), `web/privacy.html` (SHA-256 sync), and
     `docs/release/app-store-review-compliance-pack.md` (§1.1, §1.2a forward table, §1.2b reverse table, §1.4).
  2. Non-circular, migration-complete table-level cleanup & compliance documentation coverage for
     `backend/migrations/*.sql` -> `backend/storage-registry.json` (including 0081 `cj_account` erased
     tombstone and Build 109 v4 0082..0084 tables) against AST-verified cleanup hooks, comment-stripped
     `0083` `cj_v4_cleanup_purge_account` SQL, `account_cleanup_routes.py`, and independently extracted
     `deploy/hk/configuration.py` `assembly_cleanup` inventory.
  3. Presence of generative AI compliance, safety gate, Build 109 pure ShowCard / offline emergency card,
     Apple token revocation, and DirectMail Plan A code symbols, zero dead backtick or Markdown links across
     compliance/privacy docs, and valid bilingual App Store Review Notes (<= 3,800 safe / <= 4,000 ASC cap).
  4. Zero leaked secrets, private keys, JWTs, non-placeholder passwords (plain/list/bold/table/inline),
     or real personal PII (including hyphenated/spaced mobiles and 13-19 digit Luhn cards) across compliance
     and privacy documents.
"""
from __future__ import annotations

import ast
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import plistlib
import re
import sys

ROOT = Path(__file__).resolve().parents[1]

COMPLIANCE_PACK_REL = 'docs/release/app-store-review-compliance-pack.md'
PRIVACY_POLICY_REL = 'docs/privacy/privacy-policy.md'
OUTBOUND_DATAFLOW_REL = 'docs/privacy/outbound-dataflow.md'
ON_DEVICE_CLEANUP_REL = 'docs/privacy/on-device-cleanup.md'
WEB_PRIVACY_HTML_REL = 'web/privacy.html'
PRIVACY_MANIFEST_REL = 'ios/App/PrivacyInfo.xcprivacy'
APP_FLAGS_REL = 'tooling/release/app_flags.json'
STORAGE_REGISTRY_REL = 'backend/storage-registry.json'
LAB_PROVIDERS_REL = 'lab/lib/providers.ts'

ASC_REVIEW_NOTES_MAX_CHARS = 4000
SAFE_REVIEW_NOTES_MAX_CHARS = 3800

REQUIRED_V4_ACCOUNT_TABLES = (
    'cj_dialogue_episode',
    'cj_focus_frame',
    'cj_decision_slot',
    'cj_turn_binding',
    'cj_turn_event',
    'cj_v4_payload_registry',
    'cj_v4_revoked_root',
)
REQUIRED_V4_PUBLIC_TABLES = ('cj_v4_restore_fence_pin',)
REQUIRED_ROSTER_TABLES = ('cj_account',)

# Explicit ticket-annotated exemption for pre-existing migrations not yet enrolled in storage-registry.json.
# Any NEW migration table outside this fixed allowlist fails closed immediately.
MIGRATION_UNREGISTERED_ALLOWLIST: dict[str, str] = {
    'cj_demo_quota_upgrade': '0052_demo_daily_quota.sql (legacy demo quota upgrade)',
    'cj_commerce_bilingual_medications': '0079_commerce_p2_foundation.sql (staged P2 commerce, default off)',
    'cj_commerce_expense_receipts': '0079_commerce_p2_foundation.sql (staged P2 commerce, default off)',
    'cj_commerce_experience_deposits': '0079_commerce_p2_foundation.sql (staged P2 commerce, default off)',
    'cj_live_pulse_account_salt': '0086_live_pulse.sql (#2969 staged Live Pulse, default off)',
    'cj_live_pulse_events': '0086_live_pulse.sql (#2969 staged Live Pulse, default off)',
    'cj_live_pulse_summary': '0086_live_pulse.sql (#2969 staged Live Pulse, default off)',
    'cj_live_pulse_anomalies': '0086_live_pulse.sql (#2969 staged Live Pulse, default off)',
    'cj_live_pulse_admin_audit': '0086_live_pulse.sql (#2969 staged Live Pulse, default off)',
    'cj_proactive_device_tokens': '0087_proactive_2_0.sql (#2969 staged Proactive 2.0, default off)',
    'cj_proactive_preferences': '0087_proactive_2_0.sql (#2969 staged Proactive 2.0, default off)',
    'cj_proactive_events': '0087_proactive_2_0.sql (#2969 staged Proactive 2.0, default off)',
    'cj_proactive_advisories': '0087_proactive_2_0.sql (#2969 staged Proactive 2.0, default off)',
    'cj_commerce_entitlements': '0088_commerce_and_voice_ledger.sql (#2969 staged Build 115 commerce & voice ledger, default off)',
    'cj_commerce_coupons': '0088_commerce_and_voice_ledger.sql (#2969 staged Build 115 commerce & voice ledger, default off)',
    'cj_commerce_promo_ledger': '0088_commerce_and_voice_ledger.sql (#2969 staged Build 115 commerce & voice ledger, default off)',
    'cj_commerce_web_checkouts': '0088_commerce_and_voice_ledger.sql (#2969 staged Build 115 commerce & voice ledger, default off)',
    'cj_voice_wallets': '0088_commerce_and_voice_ledger.sql (#2969 staged Build 115 commerce & voice ledger, default off)',
    'cj_voice_ledger': '0088_commerce_and_voice_ledger.sql (#2969 staged Build 115 commerce & voice ledger, default off)',
    'cj_voice_lots': '0088_commerce_and_voice_ledger.sql (#2969 staged Build 115 commerce & voice ledger, default off)',
    'cj_voice_sessions': '0088_commerce_and_voice_ledger.sql (#2969 staged Build 115 commerce & voice ledger, default off)',
    'cj_voice_daily_usage': '0089_wallet_storekit_pg17_hardening.sql (#3653 staged WP-13/14 shared daily voice usage, default off)',
    'cj_apple_transaction_states': '0089_wallet_storekit_pg17_hardening.sql (#3653 staged WP-14 StoreKit authoritative state & refund tombstone, default off)',
}

# Non-content / irreversible fence / bounded cleanup-control / retention-purged tables that intentionally
# survive account deletion without plaintext user data (or are purged by scheduled retention jobs).
# NEVER treated as ON DELETE CASCADE parents.
EXPLICIT_FENCE_OR_RETENTION_TABLES = frozenset({
    'cj_account_fence',
    'cj_memory_erasure_fence',
    'cj_memory_history_fence',
    'cj_run_payload_erasure',
    'cj_cleanup_operation',
    'cj_cleanup_step',
    'cj_cleanup_domain_result',
    'cj_cleanup_request',
    'cj_cleanup_device_binding',
    'cj_cleanup_device_call',
    'cj_cleanup_account_gate',
    'cj_cleanup_device_action',
    'cj_signin_revocation',
})

# Active 5-provider whitelist display matchers for §1.4 table verification (synced against lab/lib/providers.ts).
ACTIVE_PROVIDER_DOC_MARKERS: dict[str, tuple[str, ...]] = {
    'deepseek': ('DeepSeek',),
    'dashscope': ('DashScope', '阿里云百炼'),
    'openai': ('OpenAI',),
    'google': ('Google', 'Gemini'),
    'hunyuan': ('Hunyuan', '腾讯混元'),
}

# Substantive Privacy Policy 1.8 markers required for every collected data type in PrivacyInfo.xcprivacy.
POLICY_DATA_TYPE_MARKERS: dict[str, tuple[str, ...]] = {
    'NSPrivacyCollectedDataTypeName': ('称呼', 'The name you ask Lio to call you'),
    'NSPrivacyCollectedDataTypeEmailAddress': ('邮箱', 'email address'),
    'NSPrivacyCollectedDataTypePreciseLocation': ('精确上车点', 'precise pickup'),
    'NSPrivacyCollectedDataTypeCoarseLocation': ('约 100 米', 'about 100 m'),
    'NSPrivacyCollectedDataTypeSensitiveInfo': ('敏感个人信息', 'sensitive personal information'),
    'NSPrivacyCollectedDataTypePhotosorVideos': ('菜单照片', 'Menu photos'),
    'NSPrivacyCollectedDataTypeAudioData': ('录下的语音', 'voice you record'),
    'NSPrivacyCollectedDataTypeCustomerSupport': ('问题反馈', 'Feedback'),
    'NSPrivacyCollectedDataTypeOtherUserContent': ('和 Lio 对话', 'Chatting with Lio'),
    'NSPrivacyCollectedDataTypeSearchHistory': ('查询条件', 'search terms'),
    'NSPrivacyCollectedDataTypeUserID': ('账号编号', 'account ID'),
    'NSPrivacyCollectedDataTypeDeviceID': ('注销账号', 'close your account'),
    'NSPrivacyCollectedDataTypeOtherUsageData': ('用量计数', 'Usage counts'),
    'NSPrivacyCollectedDataTypeOtherDiagnosticData': ('错误记录', 'error records'),
    'NSPrivacyCollectedDataTypeOtherDataTypes': ('出生年月', 'birth month and year'),
}

# Official, vendor, or example emails permitted in compliance & privacy documents.
ALLOWED_EMAILS = frozenset({
    'hello@go2china.space',
    'admin@go2china.space',
    'noreply@mail.go2china.space',
    'privacy@anthropic.com',
    'dmarc_report@service.aliyun.com',
})

ALLOWED_EMAIL_DOMAINS = frozenset({
    'example.com',
    'example.org',
    'example.net',
    'go2china.invalid',
})

# Public China emergency / official service hotlines never flagged as personal phone numbers.
PUBLIC_HOTLINES = frozenset({
    '110', '119', '120', '122', '12301', '12306', '12308', '12356', '12367',
})

# Backtick repo-relative paths (with optional :line or :start-end, ... suffixes) checked for zero dead links.
REPO_BACKTICK_LINK_RE = re.compile(
    r'`((?:ios|backend|docs|deploy|scripts|web|tooling|contracts|lab)/'
    r'[A-Za-z0-9_./-]+\.(?:swift|py|sql|json|md|xcprivacy|plist|pbxproj|html|cjs|mjs|sh|yml|ts|js))'
    r'(?::[0-9,\s-]+)?`'
)
MARKDOWN_LINK_RE = re.compile(r'\[[^\]]+\]\(([^)\s]+)\)')

PURPOSE_PREFIX = 'NSPrivacyCollectedDataTypePurpose'
PURPOSE_NORMALIZE_MAP = {
    'AppFunctionality': 'App Functionality',
    'ProductPersonalization': 'Product Personalization',
    'Analytics': 'Analytics',
    'DeveloperAdvertising': 'Developer Advertising',
    'ThirdPartyAdvertising': 'Third-Party Advertising',
    'Other': 'Other Purposes',
}


@dataclass(frozen=True)
class Violation:
    check: str
    message: str


def _read_text(root: Path, rel: str) -> str:
    return (root / rel).read_text(encoding='utf-8')


def _strip_sql_comments(sql: str) -> str:
    no_block = re.sub(r'/\*.*?\*/', '', sql, flags=re.S)
    return re.sub(r'--[^\n]*', '', no_block)


def _load_json_no_duplicates(raw: bytes) -> dict:
    def _pairs(pairs):
        out = {}
        for k, v in pairs:
            if k in out:
                raise ValueError(f'duplicate JSON key: {k}')
            out[k] = v
        return out

    return json.loads(raw.decode('utf-8'), object_pairs_hook=_pairs)


def _extract_markdown_section(md: str, heading_prefix: str) -> str:
    lines = md.splitlines()
    start_idx = None
    start_level = None
    in_fence = False
    for idx, line in enumerate(lines):
        if line.lstrip().startswith('```'):
            in_fence = not in_fence
            continue
        if not in_fence and line.startswith(heading_prefix):
            start_idx = idx + 1
            start_level = len(line) - len(line.lstrip('#'))
            break
    if start_idx is None:
        return ''
    out = []
    in_fence = False
    for line in lines[start_idx:]:
        if line.lstrip().startswith('```'):
            in_fence = not in_fence
            out.append(line)
            continue
        if not in_fence and line.startswith('#'):
            level = len(line) - len(line.lstrip('#'))
            if level <= start_level:
                break
        out.append(line)
    return '\n'.join(out)


def _parse_forward_nutrition_table(md: str) -> tuple[dict[str, dict[str, object]], list[Violation]]:
    """Parse §1.2a forward matrix rows strictly; fail closed on duplicates or non-yes/no booleans."""
    violations: list[Violation] = []
    section = _extract_markdown_section(md, '### 1.2a ')
    parsed: dict[str, dict[str, object]] = {}
    for line in section.splitlines():
        if not line.startswith('|'):
            continue
        cells = [c.strip() for c in line.strip().strip('|').split('|')]
        if len(cells) < 7:
            continue
        match = re.search(r'`(NSPrivacyCollectedDataType[A-Za-z0-9]+)`', cells[2])
        if not match:
            continue
        dtype = match.group(1)
        if dtype in parsed:
            violations.append(Violation('nutrition_bidirectional', f'duplicate §1.2a row for {dtype}'))
            continue
        linked_raw = cells[4].replace('*', '').strip().lower()
        tracking_raw = cells[5].replace('*', '').strip().lower()
        if linked_raw not in {'yes', 'no'}:
            violations.append(Violation(
                'nutrition_bidirectional',
                f'§1.2a invalid Linked value for {dtype}: {cells[4]!r} (must be Yes or No)',
            ))
            continue
        if tracking_raw not in {'yes', 'no'}:
            violations.append(Violation(
                'nutrition_bidirectional',
                f'§1.2a invalid Tracking value for {dtype}: {cells[5]!r} (must be Yes or No)',
            ))
            continue
        purposes = tuple(sorted(p.strip() for p in cells[6].split(',') if p.strip()))
        parsed[dtype] = {
            'linked': linked_raw == 'yes',
            'tracking': tracking_raw == 'yes',
            'purposes': purposes,
        }
    return parsed, violations


def _parse_reverse_nutrition_table(md: str) -> set[str]:
    """Extract `NSPrivacyCollectedDataType*` strictly from the mapped-data-type column of §1.2b.1 table."""
    section = _extract_markdown_section(md, '#### 1.2b.1 ')
    found: set[str] = set()
    for line in section.splitlines():
        if not line.startswith('|'):
            continue
        cells = [c.strip() for c in line.strip().strip('|').split('|')]
        if len(cells) < 4:
            continue
        if set(cells[0].replace('-', '').replace(':', '').strip()) == set():
            continue
        for match in re.finditer(r'`(NSPrivacyCollectedDataType[A-Za-z0-9]+)`', cells[3]):
            found.add(match.group(1))
    return found


def _parse_accessed_api_section(md: str) -> dict[str, set[str]]:
    """Parse `NSPrivacyAccessedAPICategory*` and reason codes from §1.1 Required Reason APIs row."""
    section = _extract_markdown_section(md, '### 1.1 ')
    found: dict[str, set[str]] = {}
    for line in section.splitlines():
        if 'NSPrivacyAccessedAPITypes' not in line:
            continue
        for match in re.finditer(r'`(NSPrivacyAccessedAPICategory[A-Za-z0-9]+)`\s*[（(]([^）)]+)[）)]', line):
            cat = match.group(1)
            reasons = set(re.findall(r'[A-Z0-9]{4}\.\d', match.group(2)))
            found.setdefault(cat, set()).update(reasons)
    return found


def _parse_lab_active_providers(root: Path) -> list[str]:
    path = root / LAB_PROVIDERS_REL
    if not path.is_file():
        return []
    text = path.read_text(encoding='utf-8')
    match = re.search(r'export\s+const\s+ACTIVE_PROVIDERS\b[^=]*=\s*\[([^\]]+)\]', text)
    if not match:
        return []
    return re.findall(r"'([a-z0-9_-]+)'|\"([a-z0-9_-]+)\"", match.group(1)) and [
        a or b for a, b in re.findall(r"'([a-z0-9_-]+)'|\"([a-z0-9_-]+)\"", match.group(1))
    ]


def _parse_vendor_table_rows(section: str) -> list[list[str]]:
    rows: list[list[str]] = []
    for line in section.splitlines():
        if not line.startswith('|'):
            continue
        cells = [c.strip() for c in line.strip().strip('|').split('|')]
        if len(cells) < 6:
            continue
        if all(set(c) <= {'-', ':', ' '} for c in cells):
            continue
        if cells[0].startswith('服务 / SDK'):
            continue
        rows.append(cells)
    return rows


def check_privacy_manifest_and_nutrition_alignment(root: Path) -> list[Violation]:
    violations: list[Violation] = []
    manifest_path = root / PRIVACY_MANIFEST_REL
    if not manifest_path.is_file():
        return [Violation('privacy_manifest', f'missing {PRIVACY_MANIFEST_REL}')]

    manifest = plistlib.loads(manifest_path.read_bytes())
    if manifest.get('NSPrivacyTracking') is not False:
        violations.append(Violation('privacy_manifest', 'NSPrivacyTracking must be false'))
    if manifest.get('NSPrivacyTrackingDomains') != []:
        violations.append(Violation('privacy_manifest', 'NSPrivacyTrackingDomains must be empty list'))

    accessed = manifest.get('NSPrivacyAccessedAPITypes', [])
    plist_accessed: dict[str, set[str]] = {}
    if not isinstance(accessed, list) or not accessed:
        violations.append(Violation('privacy_manifest', 'NSPrivacyAccessedAPITypes must be non-empty'))
    else:
        for entry in accessed:
            cat = entry.get('NSPrivacyAccessedAPIType')
            reasons = entry.get('NSPrivacyAccessedAPITypeReasons')
            if not isinstance(cat, str) or not isinstance(reasons, list) or not reasons:
                violations.append(Violation('privacy_manifest', f'incomplete NSPrivacyAccessedAPITypes entry: {entry}'))
                continue
            plist_accessed.setdefault(cat, set()).update(str(r) for r in reasons)

    collected = manifest.get('NSPrivacyCollectedDataTypes', [])
    if not isinstance(collected, list) or not collected:
        violations.append(Violation('privacy_manifest', 'NSPrivacyCollectedDataTypes must be non-empty'))
        return violations

    plist_types: dict[str, dict[str, object]] = {}
    for entry in collected:
        dtype = entry.get('NSPrivacyCollectedDataType')
        if not isinstance(dtype, str) or not dtype.startswith('NSPrivacyCollectedDataType'):
            violations.append(Violation('privacy_manifest', f'invalid data type entry: {entry}'))
            continue
        if dtype in plist_types:
            violations.append(Violation('privacy_manifest', f'duplicate data type in plist: {dtype}'))
            continue
        if entry.get('NSPrivacyCollectedDataTypeTracking') is not False:
            violations.append(Violation('privacy_manifest', f'{dtype} must declare Tracking=false'))
        raw_purposes = entry.get('NSPrivacyCollectedDataTypePurposes', [])
        if not raw_purposes:
            violations.append(Violation('privacy_manifest', f'{dtype} has empty purposes'))
        norm_purposes = tuple(sorted(
            PURPOSE_NORMALIZE_MAP.get(p.removeprefix(PURPOSE_PREFIX), p.removeprefix(PURPOSE_PREFIX))
            for p in raw_purposes
        ))
        plist_types[dtype] = {
            'linked': bool(entry.get('NSPrivacyCollectedDataTypeLinked')),
            'tracking': bool(entry.get('NSPrivacyCollectedDataTypeTracking')),
            'purposes': norm_purposes,
        }

    pack_text = _read_text(root, COMPLIANCE_PACK_REL)

    # Bidirectional parity for NSPrivacyAccessedAPITypes (categories + reason codes) with §1.1.
    doc_accessed = _parse_accessed_api_section(pack_text)
    if doc_accessed != plist_accessed:
        violations.append(Violation(
            'accessed_api_bidirectional',
            f'NSPrivacyAccessedAPITypes mismatch: plist={plist_accessed} vs §1.1={doc_accessed}',
        ))

    # Bidirectional parity: plist <-> compliance pack §1.2a forward matrix.
    doc_types, forward_parse_violations = _parse_forward_nutrition_table(pack_text)
    violations.extend(forward_parse_violations)
    if not doc_types:
        violations.append(Violation('nutrition_bidirectional', 'failed to parse §1.2a forward Nutrition Labels matrix'))
        return violations

    missing_in_doc = sorted(set(plist_types) - set(doc_types))
    extra_in_doc = sorted(set(doc_types) - set(plist_types))
    if missing_in_doc:
        violations.append(Violation('nutrition_bidirectional', f'plist types missing from §1.2a matrix: {missing_in_doc}'))
    if extra_in_doc:
        violations.append(Violation('nutrition_bidirectional', f'§1.2a matrix types absent from plist: {extra_in_doc}'))

    for dtype in sorted(set(plist_types) & set(doc_types)):
        if plist_types[dtype] != doc_types[dtype]:
            violations.append(Violation(
                'nutrition_bidirectional',
                f'{dtype} mismatch: plist={plist_types[dtype]} vs §1.2a={doc_types[dtype]}',
            ))

    # Strict reverse table check (§1.2b.1 mapped column <-> plist_types bidirectional set equality).
    reverse_section = _extract_markdown_section(pack_text, '### 1.2b ')
    if not reverse_section:
        violations.append(Violation('nutrition_bidirectional', 'missing §1.2b reverse mapping & sensitive info section'))
    else:
        reverse_types = _parse_reverse_nutrition_table(pack_text)
        missing_in_rev = sorted(set(plist_types) - reverse_types)
        extra_in_rev = sorted(reverse_types - set(plist_types))
        if missing_in_rev:
            violations.append(Violation('nutrition_bidirectional', f'§1.2b.1 reverse table missing: {missing_in_rev}'))
        if extra_in_rev:
            violations.append(Violation('nutrition_bidirectional', f'§1.2b.1 reverse table has ghost types: {extra_in_rev}'))
        for marker in ('过敏', '行动不便', 'Sensitive Info', 'LioV4PureShowCardView', 'LioV4OfflineEmergencyCardView'):
            if marker not in reverse_section:
                violations.append(Violation('nutrition_bidirectional', f'§1.2b missing required sensitive-data disclosure: {marker}'))

    # Third-party SDK / 3-tier model provider whitelist verification in §1.4.
    vendor_section = _extract_markdown_section(pack_text, '### 1.4 ')
    vendor_rows = _parse_vendor_table_rows(vendor_section)
    for vendor_marker in (
        'DirectMail', 'admin@go2china.space', 'Go To China', '高德', '滴滴', 'Apple Maps',
        '阿里云百炼', 'DeepSeek', 'OpenAI', 'Google', '腾讯混元', 'Anthropic', '不用于模型训练',
    ):
        if vendor_marker not in vendor_section:
            violations.append(Violation('vendor_disclosure', f'§1.4 missing third-party disclosure marker: {vendor_marker}'))

    # Verify ALL 5 active providers from lab/lib/providers.ts are disclosed in §1.4 table rows.
    active_providers = _parse_lab_active_providers(root)
    if not active_providers:
        violations.append(Violation('vendor_disclosure', f'failed to parse ACTIVE_PROVIDERS from {LAB_PROVIDERS_REL}'))
    else:
        row_names = [r[0] for r in vendor_rows]
        for pid in active_providers:
            markers = ACTIVE_PROVIDER_DOC_MARKERS.get(pid, (pid,))
            if not any(any(m in name for m in markers) for name in row_names):
                violations.append(Violation(
                    'vendor_disclosure',
                    f'§1.4 vendor table missing active whitelist provider {pid!r} (expected one of {markers})',
                ))
        if 'anthropic' in active_providers:
            violations.append(Violation('vendor_disclosure', 'anthropic must not be in lab ACTIVE_PROVIDERS'))

    # Ensure Anthropic row in §1.4 is explicitly marked retired / zero production outbound traffic (never active prod).
    anthropic_rows = [r for r in vendor_rows if 'Anthropic' in r[0]]
    if not anthropic_rows:
        violations.append(Violation('vendor_disclosure', '§1.4 table missing Anthropic retirement disclosure row'))
    else:
        for row in anthropic_rows:
            joined = ' | '.join(row)
            retired_ok = ('已停用' in joined or '已从公开发售白名单移除' in joined) and '无生产实时' in joined
            active_prod_claim = '生产实时 LLM API' in row[2] or '活跃生产路由' in joined
            if not retired_ok or active_prod_claim:
                violations.append(Violation(
                    'vendor_disclosure',
                    '§1.4 Anthropic row must explicitly state retired status and zero live production LLM traffic',
                ))

    retention_section = _extract_markdown_section(pack_text, '### 1.5 ')
    for retention_marker in (
        '10 分钟', '600', 'cj_dialogue_episode', 'cj_focus_frame', 'cj_v4_payload_registry',
        'cj_account', 'erased', '7 个自然日', '15 个工作日', '30 天',
    ):
        if retention_marker not in retention_section:
            violations.append(Violation('retention_disclosure', f'§1.5 missing retention/SLA marker: {retention_marker}'))

    # Privacy policy 2.0 substantive alignment checks + per-data-type coverage.
    policy_path = root / PRIVACY_POLICY_REL
    policy_bytes = policy_path.read_bytes()
    policy_text = policy_bytes.decode('utf-8')
    for required_clause in (
        '- 版本：2.0',
        '- Version: 2.0',
        'DirectMail',
        'admin@go2china.space',
        '生成式 AI 说明、隐式元数据标识与不用于模型训练',
        'Generative AI and no model training',
        'GDPR',
        'CCPA',
        'PDPO',
        'cj_dialogue_episode',
        'cj_focus_frame',
        'cj_v4_payload_registry',
        'cj_account',
        '7 个自然日',
        '7 calendar days',
        '10 分钟',
        '15 个工作日',
    ):
        if required_clause not in policy_text:
            violations.append(Violation('privacy_policy_sync', f'{PRIVACY_POLICY_REL} missing clause: {required_clause}'))

    for dtype in plist_types:
        markers = POLICY_DATA_TYPE_MARKERS.get(dtype, ())
        for m in markers:
            if m not in policy_text:
                violations.append(Violation(
                    'privacy_policy_sync',
                    f'{PRIVACY_POLICY_REL} missing coverage for {dtype} (expected {m!r})',
                ))

    # Verify web/privacy.html is in exact SHA-256 sync with docs/privacy/privacy-policy.md.
    html_path = root / WEB_PRIVACY_HTML_REL
    if not html_path.is_file():
        violations.append(Violation('web_privacy_sync', f'missing {WEB_PRIVACY_HTML_REL}'))
    else:
        expected_sha = hashlib.sha256(policy_bytes).hexdigest()
        html_head = html_path.read_text(encoding='utf-8')[:512]
        sha_match = re.search(r'from docs/privacy/privacy-policy\.md \(sha256 ([0-9a-f]{64})\)', html_head)
        if not sha_match:
            violations.append(Violation('web_privacy_sync', f'{WEB_PRIVACY_HTML_REL} missing build_privacy_page sha256 header'))
        elif sha_match.group(1) != expected_sha:
            violations.append(Violation(
                'web_privacy_sync',
                f'{WEB_PRIVACY_HTML_REL} is stale (sha256 {sha_match.group(1)} != {expected_sha}); '
                'run `node scripts/build_privacy_page.cjs`',
            ))

    # Release flags lockstep with manifest & P0 pre-submission gate disclosure.
    flags = json.loads(_read_text(root, APP_FLAGS_REL))
    release_on = set(flags.get('release', {}).get('on', []))
    has_feedback_flag = 'G2C_ANSWER_FEEDBACK_ENABLED' in release_on
    has_support_type = 'NSPrivacyCollectedDataTypeCustomerSupport' in plist_types
    if has_feedback_flag != has_support_type:
        violations.append(Violation(
            'app_flags_sync',
            f'G2C_ANSWER_FEEDBACK_ENABLED ({has_feedback_flag}) != CustomerSupport in plist ({has_support_type})',
        ))
    if 'G2C_AI_DISCLOSURE_ENABLED' not in release_on:
        violations.append(Violation('app_flags_sync', 'G2C_AI_DISCLOSURE_ENABLED must be enabled in app_flags.json'))

    if 'G2C_CHAT_REVIEW_CONSENT_ENABLED' in release_on:
        violations.append(Violation(
            'app_flags_sync',
            'G2C_CHAT_REVIEW_CONSENT_ENABLED must be disabled in app_flags.json release.on (retired)',
        ))
    signoff_section = _extract_markdown_section(pack_text, '### 6.2 ')
    if 'G2C_CHAT_REVIEW_CONSENT_ENABLED' not in vendor_section or 'G2C_CHAT_REVIEW_CONSENT_ENABLED' not in signoff_section:
        violations.append(Violation(
            'app_flags_sync',
            'G2C_CHAT_REVIEW_CONSENT_ENABLED retirement status must be disclosed in §1.4 and §6.2',
        ))

    # App Store v1.0 independent release section lockstep (overseas-only, zero beta/preview/chat-review flags).
    appstore = flags.get('appstore')
    if not isinstance(appstore, dict):
        violations.append(Violation('app_flags_sync', 'app_flags.json missing independent appstore section for v1.0'))
    else:
        appstore_on = set(appstore.get('on', []))
        if appstore.get('marketing_version') != '1.0.0':
            violations.append(Violation('app_flags_sync', f'appstore.marketing_version must be 1.0.0, got {appstore.get("marketing_version")!r}'))
        if appstore.get('storefront_policy') != 'overseas_excluding_mainland_china' or 'CHN' not in set(appstore.get('excluded_storefronts', [])):
            violations.append(Violation('app_flags_sync', 'appstore must enforce overseas_excluding_mainland_china excluding CHN'))
        for forbidden_flag in (
            'G2C_COMMERCE_PREVIEW_MODE_ENABLED',
            'G2C_CHAT_REVIEW_CONSENT_ENABLED',
            'G2C_COMMERCE_ESIM_ENABLED',
            'G2C_COMMERCE_HOTEL_ENABLED',
            'G2C_TRIP_PASS_STORE_ENABLED',
        ):
            if forbidden_flag in appstore_on:
                violations.append(Violation('app_flags_sync', f'appstore.on must not enable {forbidden_flag}'))
        if 'G2C_AI_DISCLOSURE_ENABLED' not in appstore_on or 'G2C_APPLE_REVOCATION_ENABLED' not in appstore_on:
            violations.append(Violation('app_flags_sync', 'appstore.on must enable G2C_AI_DISCLOSURE_ENABLED and G2C_APPLE_REVOCATION_ENABLED'))

    return violations


def _extract_string_literals_from_expr(node: ast.AST) -> list[str]:
    """Extract constant string literals (including tuple/list elements and joined f-strings)."""
    out: list[str] = []
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        out.append(node.value)
    elif isinstance(node, (ast.Tuple, ast.List, ast.Set)):
        for elt in node.elts:
            out.extend(_extract_string_literals_from_expr(elt))
    elif isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        left = _extract_string_literals_from_expr(node.left)
        right = _extract_string_literals_from_expr(node.right)
        if len(left) == 1 and len(right) == 1:
            out.append(left[0] + right[0])
        else:
            out.extend(left)
            out.extend(right)
    return out


def _strip_docstrings_and_logging(tree: ast.AST) -> ast.AST:
    """Remove module/class/function docstrings and logging calls so comments/docs cannot bypass table checks."""
    for node in ast.walk(tree):
        body = getattr(node, 'body', None)
        if isinstance(body, list) and body:
            first = body[0]
            if (isinstance(first, ast.Expr)
                    and isinstance(first.value, ast.Constant)
                    and isinstance(first.value.value, str)):
                body.pop(0)
        if isinstance(body, list):
            cleaned = []
            for stmt in body:
                if (isinstance(stmt, ast.Expr)
                        and isinstance(stmt.value, ast.Call)
                        and isinstance(stmt.value.func, ast.Attribute)
                        and stmt.value.func.attr in {'debug', 'info', 'warning', 'error', 'exception', 'critical'}):
                    continue
                cleaned.append(stmt)
            node.body = cleaned
    return tree


def _extract_cleanup_table_actions(root: Path, rel_paths: tuple[str, ...]) -> tuple[set[str], set[str], set[str]]:
    """Classify tables in cleanup modules into (deleted_tables, updated_or_retired_tables, verified_only_tables).

    Strictly ignores docstrings and logging calls. Only real SQL DELETE/UPDATE/INSERT-ON-CONFLICT statements
    and code-owned deletion table tuples count.
    """
    deleted_tables: set[str] = set()
    updated_or_retired: set[str] = set()
    verified_only: set[str] = set()

    delete_re = re.compile(r'(?i)\bDELETE\s+FROM\s+(?:public\.)?(cj_[a-z0-9_]+)\b')
    update_re = re.compile(r'(?i)\bUPDATE\s+(?:public\.)?(cj_[a-z0-9_]+)\s+SET\b')
    fence_upsert_re = re.compile(r'(?i)\bINSERT\s+INTO\s+(?:public\.)?(cj_[a-z0-9_]+)\b.*?\b(?:retired|erased)\s*=\s*true\b')
    table_ident_re = re.compile(r'^cj_[a-z0-9_]+$')

    # Explicit code-owned deletion tuple variable names in cleanup hook modules.
    deletion_tuple_files: dict[str, set[str]] = {
        'backend/cleanup/cj_cleanup/account_hooks.py': {'MESSAGE', 'RUN', 'NEEDS'},
        'backend/memory_withdrawal/cj_memory_withdrawal/account_cleanup.py': {'content_tables'},
        'backend/service_request/cj_service_request/lifecycle.py': {'TABLES'},
        'backend/memory_jobs/cj_memory_jobs/cleanup.py': {'CONTENT_TABLES'},
    }
    verify_only_tuple_files: dict[str, set[str]] = {
        'backend/message/cj_message/service_session_cleanup.py': {'TABLES'},
    }

    for rel in rel_paths:
        path = root / rel
        if not path.is_file():
            continue
        tree = _strip_docstrings_and_logging(ast.parse(path.read_text(encoding='utf-8'), filename=rel))

        # 1. Extract code-owned table tuple assignments (excluding docstrings).
        del_names = deletion_tuple_files.get(rel, set())
        ver_names = verify_only_tuple_files.get(rel, set())
        for node in ast.walk(tree):
            if isinstance(node, ast.Assign):
                target_names = {t.id for t in node.targets if isinstance(t, ast.Name)}
                if target_names & del_names:
                    for val in _extract_string_literals_from_expr(node.value):
                        if table_ident_re.match(val):
                            deleted_tables.add(val)
                if target_names & ver_names:
                    for val in _extract_string_literals_from_expr(node.value):
                        if table_ident_re.match(val):
                            verified_only.add(val)

        # 2. Extract real SQL DELETE / UPDATE / fence-UPSERT literals from code (skip purge_expired retention-only deletes).
        def _visit_sql(node: ast.AST, in_retention_fn: bool = False) -> None:
            if isinstance(node, ast.FunctionDef) and node.name == 'purge_expired':
                in_retention_fn = True
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                s = node.value
                if not in_retention_fn:
                    for m in delete_re.finditer(s):
                        deleted_tables.add(m.group(1))
                for m in update_re.finditer(s):
                    updated_or_retired.add(m.group(1))
                for m in fence_upsert_re.finditer(s):
                    updated_or_retired.add(m.group(1))
                return
            if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
                combined = _extract_string_literals_from_expr(node)
                for s in combined:
                    if not in_retention_fn:
                        for m in delete_re.finditer(s):
                            deleted_tables.add(m.group(1))
                    for m in update_re.finditer(s):
                        updated_or_retired.add(m.group(1))
                    for m in fence_upsert_re.finditer(s):
                        updated_or_retired.add(m.group(1))
                return
            for child in ast.iter_child_nodes(node):
                _visit_sql(child, in_retention_fn)

        _visit_sql(tree)

    return deleted_tables, updated_or_retired, verified_only


def _extract_sql_cascade_parents(root: Path) -> dict[str, set[str]]:
    """Map child table -> parent `cj_*` tables linked via `ON DELETE CASCADE` (comment-stripped)."""
    cascades: dict[str, set[str]] = {}
    migrations_dir = root / 'backend/migrations'
    create_re = re.compile(r'(?is)CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?(?:public\.)?(cj_[a-z0-9_]+)\s*\((.*?)\);')
    alter_re = re.compile(r'(?is)ALTER\s+TABLE\s+(?:public\.)?(cj_[a-z0-9_]+)\b(.*?);')
    ref_re = re.compile(r'(?is)REFERENCES\s+(?:public\.)?(cj_[a-z0-9_]+)\s*(?:\([^)]*\))?\s*ON\s+DELETE\s+CASCADE')
    for sql_file in sorted(migrations_dir.glob('*.sql')):
        raw = _strip_sql_comments(sql_file.read_text(encoding='utf-8'))
        for pattern in (create_re, alter_re):
            for match in pattern.finditer(raw):
                table, body = match.group(1), match.group(2)
                for ref in ref_re.finditer(body):
                    cascades.setdefault(table, set()).add(ref.group(1))
    return cascades


def _extract_all_migration_tables(root: Path) -> dict[str, str]:
    """Return mapping of every `CREATE TABLE ... cj_*` in backend/migrations/*.sql -> filename."""
    tables: dict[str, str] = {}
    create_re = re.compile(r'(?is)\bCREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?(?:public\.)?(cj_[a-z0-9_]+)\b')
    for sql_file in sorted((root / 'backend/migrations').glob('*.sql')):
        raw = _strip_sql_comments(sql_file.read_text(encoding='utf-8'))
        for match in create_re.finditer(raw):
            tables[match.group(1)] = sql_file.name
    return tables


def _extract_device_targets_ast(root: Path, module_rel: str) -> tuple[str, ...]:
    """Recursively expand device_v4 -> device_v3 -> device_v2 -> device_bridge TARGETS via AST."""
    path = root / module_rel
    if not path.is_file():
        return ()
    tree = ast.parse(path.read_text(encoding='utf-8'), filename=module_rel)
    imported_targets: dict[str, str] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            for alias in node.names:
                if alias.name == 'TARGETS':
                    local_name = alias.asname or alias.name
                    imported_targets[local_name] = f'backend/cleanup/cj_cleanup/{node.module}.py'

    def _eval_targets(expr: ast.AST) -> tuple[str, ...]:
        if isinstance(expr, ast.Tuple):
            return tuple(
                elt.value for elt in expr.elts
                if isinstance(elt, ast.Constant) and isinstance(elt.value, str)
            )
        if isinstance(expr, ast.Name) and expr.id in imported_targets:
            return _extract_device_targets_ast(root, imported_targets[expr.id])
        if isinstance(expr, ast.BinOp) and isinstance(expr.op, ast.Add):
            return _eval_targets(expr.left) + _eval_targets(expr.right)
        return ()

    for stmt in tree.body:
        if isinstance(stmt, ast.Assign):
            if any(isinstance(t, ast.Name) and t.id == 'TARGETS' for t in stmt.targets):
                return _eval_targets(stmt.value)
    return ()


def _extract_assembly_cleanup_inventory(root: Path) -> tuple[str, ...]:
    """Independently AST-extract `inventory` tuple from `deploy/hk/configuration.py` `assembly_cleanup`."""
    rel = 'deploy/hk/configuration.py'
    tree = ast.parse(_read_text(root, rel), filename=rel)
    device_targets = _extract_device_targets_ast(root, 'backend/cleanup/cj_cleanup/device_v4.py')
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name == 'assembly_cleanup':
            for stmt in node.body:
                if isinstance(stmt, ast.Assign) and any(
                    isinstance(t, ast.Name) and t.id == 'inventory' for t in stmt.targets
                ):
                    if isinstance(stmt.value, ast.Tuple):
                        items: list[str] = []
                        for elt in stmt.value.elts:
                            if isinstance(elt, ast.Constant) and isinstance(elt.value, str):
                                items.append(elt.value)
                            elif isinstance(elt, ast.Starred) and isinstance(elt.value, ast.Name) and elt.value.id == 'TARGETS':
                                items.extend(device_targets)
                        return tuple(items)
    return ()


def _extract_registered_hook_targets(root: Path) -> set[str]:
    """Extract exact registered cleanup hook keys from dict literals & subscript writes in local_cleanup & account_cleanup."""
    targets: set[str] = set()

    # 1. local_cleanup.py: `hooks = {...}`, `hooks['...'] = ...`, `binding.hooks['...'] = ...`
    local_tree = ast.parse(_read_text(root, 'backend/cj_api/local_cleanup.py'), filename='local_cleanup.py')
    for node in ast.walk(local_tree):
        if isinstance(node, ast.Assign):
            for t in node.targets:
                if isinstance(t, ast.Name) and t.id == 'hooks' and isinstance(node.value, ast.Dict):
                    for k in node.value.keys:
                        if isinstance(k, ast.Constant) and isinstance(k.value, str):
                            targets.add(k.value)
                elif isinstance(t, ast.Subscript):
                    is_hooks = (
                        (isinstance(t.value, ast.Name) and t.value.id == 'hooks')
                        or (isinstance(t.value, ast.Attribute) and t.value.attr == 'hooks')
                    )
                    if is_hooks and isinstance(t.slice, ast.Constant) and isinstance(t.slice.value, str):
                        targets.add(t.slice.value)

    # 2. account_cleanup.py: `def account_hooks` returned dict keys
    acct_tree = ast.parse(
        _read_text(root, 'backend/memory_withdrawal/cj_memory_withdrawal/account_cleanup.py'),
        filename='account_cleanup.py',
    )
    for node in acct_tree.body:
        if isinstance(node, ast.FunctionDef) and node.name == 'account_hooks':
            for sub in ast.walk(node):
                if isinstance(sub, ast.Return) and isinstance(sub.value, ast.Dict):
                    for k in sub.value.keys:
                        if isinstance(k, ast.Constant) and isinstance(k.value, str):
                            targets.add(k.value)
    return targets


def _extract_v4_sql_purge_tables(root: Path) -> set[str]:
    """Strip SQL comments from 0083 and extract exact DELETE targets inside `cj_v4_cleanup_purge_account`."""
    raw = _strip_sql_comments(_read_text(root, 'backend/migrations/0083_v4_focus_provenance_cleanup.sql'))
    fn_match = re.search(
        r'(?is)CREATE\s+(?:OR\s+REPLACE\s+)?FUNCTION\s+public\.cj_v4_cleanup_purge_account\b.*?\$\$(.*?)\$\$',
        raw,
    )
    if not fn_match:
        return set()
    body = fn_match.group(1)
    return set(re.findall(r'(?i)\bDELETE\s+FROM\s+(?:public\.)?(cj_[a-z0-9_]+)\b', body))


def _extract_leaf_stores(registry: dict) -> dict[str, list[str]]:
    """Return mapping of leaf target id -> list of object names from `stores` (excluding cleanup-control)."""
    leaves: dict[str, list[str]] = {}
    for store in registry.get('stores', []):
        sid = store['id']
        if sid == 'cleanup-control':
            continue
        objs = store.get('objects', [])
        nested = [o for o in objs if isinstance(o, dict)]
        if nested:
            for child in nested:
                leaves[f"{sid}/{child['id']}"] = list(child.get('objects', []))
        else:
            leaves[sid] = list(objs)
    return leaves


def _collect_all_registry_tables(registry: dict) -> set[str]:
    out: set[str] = set()

    def _walk(obj):
        if isinstance(obj, str) and obj.startswith('cj_'):
            out.add(obj)
        elif isinstance(obj, list):
            for x in obj:
                _walk(x)
        elif isinstance(obj, dict):
            for v in obj.values():
                _walk(v)

    _walk(registry)
    return out


def check_storage_registry_and_cleanup_coverage(root: Path) -> list[Violation]:
    violations: list[Violation] = []
    reg_path = root / STORAGE_REGISTRY_REL
    if not reg_path.is_file():
        return [Violation('storage_registry', f'missing {STORAGE_REGISTRY_REL}')]

    raw = reg_path.read_bytes()
    try:
        registry = _load_json_no_duplicates(raw)
    except ValueError as exc:
        return [Violation('storage_registry', str(exc))]

    leaves = _extract_leaf_stores(registry)

    # 1. Verify EVERY migration `CREATE TABLE ... cj_*` is registered in storage-registry.json
    #    (outside explicit 4-table pre-existing allowlist).
    all_reg_tables = _collect_all_registry_tables(registry)
    mig_tables = _extract_all_migration_tables(root)
    unregistered = sorted(
        f'{tbl} ({mig_tables[tbl]})'
        for tbl in set(mig_tables) - all_reg_tables
        if tbl not in MIGRATION_UNREGISTERED_ALLOWLIST
    )
    if unregistered:
        violations.append(Violation(
            'migration_registry_sync',
            f'migration tables missing from storage-registry.json: {unregistered}',
        ))

    # 2. Independently extract `assembly_cleanup` inventory from deploy/hk/configuration.py and freeze controls.
    assembly_inventory = _extract_assembly_cleanup_inventory(root)
    if not assembly_inventory:
        violations.append(Violation('cleanup_inventory', 'failed to AST-extract assembly_cleanup inventory from deploy/hk/configuration.py'))
    else:
        try:
            for extra_dir in (str(root / 'backend/cleanup'), str(root / 'backend/strict_json')):
                if extra_dir not in sys.path:
                    sys.path.insert(0, extra_dir)
            from cj_cleanup.registry import freeze_controls
            frozen = freeze_controls(raw, assembly_inventory, versions=('CLEANUP@1.0', 'CLEANUP@1.1'))
            if frozen.gaps:
                violations.append(Violation('storage_registry', f'freeze_controls(assembly_inventory) reported gaps: {frozen.gaps}'))
        except Exception as exc:  # noqa: BLE001
            violations.append(Violation('storage_registry', f'failed to freeze storage-registry.json with assembly_inventory: {exc}'))

    # 3. Verify local_cleanup.py + account_cleanup.py register exact dict/subscript hooks for every server-side leaf.
    registered_hooks = _extract_registered_hook_targets(root)
    for target in leaves:
        if target.startswith('device-cache/') or target == 'external-processing':
            continue
        if target not in registered_hooks:
            violations.append(Violation('cleanup_hooks', f'no cleanup hook registered for leaf target {target}'))

    # 4. Verify required 0081 & Build 109 v4 tables are registered in storage-registry.json.
    trip_tables = set(leaves.get('business/trip-authoritative', []))
    for tbl in REQUIRED_V4_ACCOUNT_TABLES:
        if tbl not in trip_tables:
            violations.append(Violation('storage_registry', f'Build 109 v4 table {tbl} missing from business/trip-authoritative'))

    signin_tables = set(leaves.get('business/signin-identities', []))
    for tbl in REQUIRED_ROSTER_TABLES:
        if tbl not in signin_tables:
            violations.append(Violation('storage_registry', f'0081 roster table {tbl} missing from business/signin-identities'))

    public_tables = {
        obj
        for store in registry.get('public_stores', [])
        for obj in store.get('objects', [])
    }
    for tbl in REQUIRED_V4_PUBLIC_TABLES:
        if tbl not in public_tables:
            violations.append(Violation('storage_registry', f'Build 109 public table {tbl} missing from public_stores'))

    # 5. Strict AST table-level cleanup coverage (no docstring/log bypass; cascade ONLY from deleted_tables).
    cleanup_python_files = (
        'backend/cleanup/cj_cleanup/account_hooks.py',
        'backend/cleanup/cj_cleanup/metadata_hook.py',
        'backend/memory_withdrawal/cj_memory_withdrawal/account_cleanup.py',
        'backend/auth/cj_auth/signin_cleanup.py',
        'backend/feedback/cj_feedback/lifecycle.py',
        'backend/service_request/cj_service_request/lifecycle.py',
        'backend/message/cj_message/service_session_cleanup.py',
        'backend/memory_jobs/cj_memory_jobs/cleanup.py',
        'backend/cj_api/commerce/orders/cleanup.py',
        'backend/cj_api/local_cleanup.py',
    )
    deleted_tables, updated_or_retired, verified_only = _extract_cleanup_table_actions(root, cleanup_python_files)
    cascade_parents = _extract_sql_cascade_parents(root)

    # Propagate ON DELETE CASCADE transitively ONLY from physically deleted tables.
    physically_deleted = set(deleted_tables)
    changed = True
    while changed:
        changed = False
        for child, parents in cascade_parents.items():
            if child not in physically_deleted and (parents & physically_deleted):
                physically_deleted.add(child)
                changed = True

    # Verify verify-only hook tables (cj_service_message*) are actually erased via cascade from deleted_tables.
    unbacked_verified = sorted(verified_only - physically_deleted)
    if unbacked_verified:
        violations.append(Violation(
            'table_cleanup_coverage',
            f'verify-only hook tables lack backing DELETE/CASCADE parent: {unbacked_verified}',
        ))

    # Verify 0081 cj_account is updated to erased tombstone (NOT deleted).
    if 'cj_account' not in updated_or_retired or 'cj_account' in deleted_tables:
        violations.append(Violation(
            'table_cleanup_coverage',
            '0081 cj_account must be retired via UPDATE (erased tombstone), not DELETE',
        ))

    covered_tables = physically_deleted | updated_or_retired | EXPLICIT_FENCE_OR_RETENTION_TABLES

    all_user_tables: set[str] = set()
    for target, objs in leaves.items():
        if target.startswith('device-cache/') or target == 'external-processing':
            continue
        for obj in objs:
            if isinstance(obj, str) and obj.startswith('cj_'):
                all_user_tables.add(obj)
    for store in registry.get('commerce_stores', []):
        if store.get('id') == 'commerce-orders':
            for obj in store.get('objects', []):
                if isinstance(obj, str) and obj.startswith('cj_'):
                    all_user_tables.add(obj)

    uncovered = sorted(all_user_tables - covered_tables)
    if uncovered:
        violations.append(Violation(
            'table_cleanup_coverage',
            f'user-data tables in storage-registry.json without hook/cascade/fence coverage: {uncovered}',
        ))

    # 6. Strict comment-stripped SQL equality check for 0083 cj_v4_cleanup_purge_account.
    sql_purge_tables = _extract_v4_sql_purge_tables(root)
    expected_v4_set = set(REQUIRED_V4_ACCOUNT_TABLES)
    if sql_purge_tables != expected_v4_set:
        violations.append(Violation(
            'v4_sql_cleanup',
            f'0083 cj_v4_cleanup_purge_account DELETE set {sorted(sql_purge_tables)} != expected {sorted(expected_v4_set)}',
        ))
    missing_v4_hook = sorted(expected_v4_set - deleted_tables)
    if missing_v4_hook:
        violations.append(Violation(
            'v4_sql_cleanup',
            f'TripAuthorityAccountHook missing Build 109 v4 tables: {missing_v4_hook}',
        ))

    # 7. Verify account_cleanup_routes.py exposes all required CLEANUP-API endpoints & Apple revocation hook.
    routes_text = _read_text(root, 'backend/cj_api/account_cleanup_routes.py')
    for marker in (
        '/v1/account-cleanup-operations',
        '/v1/account-cleanup-operations/{operation_id}/confirmation',
        '/v1/account-cleanup-preparations',
        '/v1/account-cleanup-operations/{operation_id}',
        'CLEANUP-API@1.1',
        'apple_authorization_code',
        'CLEANUP-DEVICE@4',
    ):
        if marker not in routes_text:
            violations.append(Violation('cleanup_routes', f'account_cleanup_routes.py missing {marker}'))

    # 8. Verify compliance pack documents all server leaf targets, 0081 cj_account, and all Build 109 v4 tables.
    pack_text = _read_text(root, COMPLIANCE_PACK_REL)
    for target in leaves:
        if target.startswith('device-cache/') or target == 'external-processing':
            continue
        if target not in pack_text:
            violations.append(Violation('cleanup_doc_coverage', f'{COMPLIANCE_PACK_REL} missing cleanup target {target}'))
    for tbl in (*REQUIRED_V4_ACCOUNT_TABLES, *REQUIRED_V4_PUBLIC_TABLES, *REQUIRED_ROSTER_TABLES, 'cj_commerce_orders'):
        if tbl not in pack_text:
            violations.append(Violation('cleanup_doc_coverage', f'{COMPLIANCE_PACK_REL} missing table documentation for {tbl}'))

    return violations


def _check_dead_links_in_doc(root: Path, doc_rel: str) -> list[Violation]:
    violations: list[Violation] = []
    doc_path = root / doc_rel
    if not doc_path.is_file():
        return [Violation('dead_links', f'missing document for link check: {doc_rel}')]
    doc_text = doc_path.read_text(encoding='utf-8')

    # 1. Backtick repo-relative paths (`path/to/file.ext` or `path/to/file.ext:10-20`).
    for match in REPO_BACKTICK_LINK_RE.finditer(doc_text):
        ref = match.group(1)
        if '*' in ref or '<' in ref or '...' in ref:
            continue
        if not (root / ref).exists():
            violations.append(Violation('dead_links', f'dead backtick reference in {doc_rel}: {ref}'))

    # 2. Markdown links `[label](target)` (ignoring external URLs, mailto, and in-page anchors).
    for match in MARKDOWN_LINK_RE.finditer(doc_text):
        raw_target = match.group(1).strip()
        if not raw_target or raw_target.startswith(('http://', 'https://', 'mailto:', '#')):
            continue
        target_no_anchor = raw_target.split('#', 1)[0]
        if not target_no_anchor or '*' in target_no_anchor or '<' in target_no_anchor:
            continue
        rel_candidate = (doc_path.parent / target_no_anchor).resolve()
        root_candidate = (root / target_no_anchor).resolve()
        if not rel_candidate.exists() and not root_candidate.exists():
            violations.append(Violation('dead_links', f'dead Markdown link in {doc_rel}: {raw_target}'))

    return violations


def check_symbols_links_and_review_notes(root: Path) -> list[Violation]:
    violations: list[Violation] = []

    required_symbols: dict[str, tuple[str, ...]] = {
        'ios/Modules/CJShell/Sources/CJLioUser/Compliance/LioAIContentReport.swift': (
            'enum LioAIContentReportReason',
            'enum LioAIContentReportCopy',
            'enum LioAIContentReportSanitizer',
            'LioAIContentReportStore',
            'FileAIContentReportPersistence',
        ),
        'ios/Modules/CJShell/Sources/CJLioUser/Compliance/LioAIContentReportSheet.swift': (
            'struct LioAIDisclaimerNote',
            'struct LioAIContentReportSheet',
            'lio.ai.report.sheet',
            'lio.ai.disclaimer.banner',
        ),
        'ios/Modules/CJShell/Sources/CJLioUser/LioAnswerFooter.swift': (
            'enum LioAIDisclosureFeature',
            'enum LioAnswerFeedbackFeature',
        ),
        'ios/Modules/CJShell/Sources/CJLioUser/FocusV4/LioV4PureShowCardView.swift': (
            'struct LioV4PureShowCardView',
            'LioV4PureShowCardContent',
        ),
        'ios/Modules/CJShell/Sources/CJLioUser/FocusV4/LioV4OfflineEmergencyCardView.swift': (
            'struct LioV4OfflineEmergencyCardView',
            '110',
            '120',
        ),
        'ios/Modules/CJMessageClient/Sources/CJMessageHTTP/LioV4/LioV4DecisionAndMenuStores.swift': (
            'struct LioV4MenuHandleStore',
            'defaultTTL: TimeInterval = 600',
        ),
        'backend/cj_api/lio_safety_first.py': (
            'CJ_LIO_SAFETY_FIRST',
            'def enabled(',
            'def kinds(',
        ),
        'backend/cj_api/lio_safety_gate.py': (
            'LEAD_KEYS',
            'ORDER =',
            '12356',
            '12367',
        ),
        'backend/auth/cj_auth/apple_revocation.py': (
            'class AppleClient',
            'class Revocation',
            'class Sealer',
            'https://appleid.apple.com',
        ),
        'backend/auth/cj_auth/directmail.py': (
            'dm.ap-southeast-1.aliyuncs.com',
            "'ReplyToAddress': 'false'",
            'ReplyAddress',
            'DIRECTMAIL_SEND_FAILED',
        ),
        'ios/Modules/CJShell/Sources/CJLioUser/LioSignInAWelcome.swift': (
            'LioAppleIDButton(',
        ),
        'ios/Modules/CJShell/Sources/CJLioUser/LioAppStoreReleaseFeature.swift': (
            'enum LioAppStoreReleaseFeature',
            'overseas_excluding_mainland_china',
            'https://go2china.space/terms',
            'admin@go2china.space',
        ),
        'ios/Modules/CJShell/Sources/CJLioUser/Redesign/LioSharePNGMetadata.swift': (
            'enum LioSharePNGMetadata',
            'EU-AI-ACT-ART50-2',
            'GB 45438-2025',
        ),
        'ios/App/Info.plist': (
            '<key>NSSpeechRecognitionUsageDescription</key>',
            '<key>NSPhotoLibraryAddUsageDescription</key>',
            '<key>NSAlarmKitUsageDescription</key>',
            '<key>UIBackgroundModes</key>',
            '<key>G2CAppStoreRelease</key>',
            '<key>G2CStorefrontPolicy</key>',
        ),
        'backend/cj_api/nearby_tools.py': (
            "OUTSIDE_MAINLAND_CODE = 'outside_mainland'",
            'in_mainland',
        ),
        'backend/cj_api/translation.py': (
            'def embed_wav_aigc_metadata(',
            'EU-AI-ACT-ART50-2',
        ),
        'backend/auth/cj_auth/verification_email_templates.py': (
            "SUPPORT_EMAIL = 'admin@go2china.space'",
            "BRAND_DISPLAY_NAME = 'Go To China'",
            'Guangzhou Chuangjing Technology Co., Ltd.',
            "SUPPORTED_LANGUAGES = ('en', 'zh', 'fr', 'ja', 'ru', 'es', 'ko', 'de')",
        ),
    }

    for rel, symbols in required_symbols.items():
        path = root / rel
        if not path.is_file():
            violations.append(Violation('required_symbols', f'missing required file {rel}'))
            continue
        content = path.read_text(encoding='utf-8')
        for sym in symbols:
            if sym not in content:
                violations.append(Violation('required_symbols', f'{rel} missing symbol/marker: {sym}'))

    # Zero dead repo-relative backtick & Markdown links across compliance & privacy docs.
    for doc_rel in (COMPLIANCE_PACK_REL, ON_DEVICE_CLEANUP_REL, OUTBOUND_DATAFLOW_REL):
        violations.extend(_check_dead_links_in_doc(root, doc_rel))

    # Verify bilingual Review Notes blocks & length/placeholder/truthfulness invariants.
    pack_text = _read_text(root, COMPLIANCE_PACK_REL)
    en_sec = _extract_markdown_section(pack_text, '### 4.1 ')
    zh_sec = _extract_markdown_section(pack_text, '### 4.2 ')
    en_block = re.search(r'```text\n(.*?)\n```', en_sec, re.S)
    zh_block = re.search(r'```text\n(.*?)\n```', zh_sec, re.S)
    if not en_block:
        violations.append(Violation('review_notes', 'missing English ```text``` block in §4.1'))
    else:
        en_notes = en_block.group(1)
        if len(en_notes) > ASC_REVIEW_NOTES_MAX_CHARS:
            violations.append(Violation(
                'review_notes',
                f'English Review Notes exceed Apple ASC hard limit: {len(en_notes)} > {ASC_REVIEW_NOTES_MAX_CHARS}',
            ))
        elif len(en_notes) > SAFE_REVIEW_NOTES_MAX_CHARS:
            violations.append(Violation(
                'review_notes',
                f'English Review Notes exceed safe budget: {len(en_notes)} > {SAFE_REVIEW_NOTES_MAX_CHARS}',
            ))
        for marker in (
            '[DEMO_EMAIL_PLACEHOLDER]',
            '[DEMO_PASSWORD_PLACEHOLDER]',
            'Food allergies',
            'Pure ShowCard',
            '110',
            '120',
            '5.1.1(v)',
            'Ask Lio -> Settings -> Account',
            'ITSAppUsesNonExemptEncryption=false',
        ):
            if marker not in en_notes:
                violations.append(Violation('review_notes', f'English Review Notes missing marker: {marker}'))
        if 'expanded Report sheet' in en_notes:
            violations.append(Violation(
                'review_notes',
                'English Review Notes must not promise unmounted expanded Report sheet before Wave U2',
            ))

    if not zh_block:
        violations.append(Violation('review_notes', 'missing Chinese ```text``` block in §4.2'))
    else:
        zh_notes = zh_block.group(1)
        for marker in (
            '[DEMO_EMAIL_PLACEHOLDER]',
            '[DEMO_PASSWORD_PLACEHOLDER]',
            '过敏卡',
            'ShowCard',
            '110',
            '120',
            '5.1.1(v)',
            '「问 Lio」→「设置」→「账号」',
        ):
            if marker not in zh_notes:
                violations.append(Violation('review_notes', f'Chinese Review Notes missing marker: {marker}'))

    # DirectMail & Spacemail DNS separation section completeness.
    dm_sec = _extract_markdown_section(pack_text, '## §5 ')
    for marker in (
        'admin@go2china.space',
        'Go To China',
        'mail.go2china.space',
        'Guangzhou Chuangjing Technology Co., Ltd.',
        'spfdm-ap-southeast-1.aliyun.com',
        'spf.spacemail.com',
        'spacemail._domainkey.go2china.space',
        'aliyun-ap-southeast-1._domainkey.mail.go2china.space',
        'DKIM',
        'DMARC',
        'Gmail',
        'Outlook',
        'iCloud',
    ):
        if marker not in dm_sec:
            violations.append(Violation('directmail_dns', f'§5 missing DirectMail/DNS verification marker: {marker}'))

    return violations


def _passes_luhn(digits: str) -> bool:
    if not (13 <= len(digits) <= 19) or not digits.isdigit():
        return False
    total = 0
    double = False
    for ch in reversed(digits):
        d = ord(ch) - 48
        if double:
            d *= 2
            if d > 9:
                d -= 9
        total += d
        double = not double
    return total % 10 == 0


def _is_safe_password_placeholder(value: str) -> bool:
    v = value.strip().strip('`').strip('*').strip()
    if not v:
        return True
    upper = v.upper()
    if (v.startswith('[') and v.endswith(']') and ('PLACEHOLDER' in upper or '待填' in v or '待配置' in v)):
        return True
    if v.startswith('<') and v.endswith('>') and ('待填' in v or 'PLACEHOLDER' in upper or 'REDACTED' in upper):
        return True
    if upper in {'REDACTED', '<REDACTED>', '[REDACTED]', '***', 'N/A'}:
        return True
    return False


def scan_text_for_leaks(text: str, source_label: str) -> list[Violation]:
    """Scan compliance/privacy text for real secrets, credentials, passwords, or real user PII."""
    violations: list[Violation] = []

    secret_patterns: tuple[tuple[str, re.Pattern[str]], ...] = (
        ('private_key', re.compile(r'-----BEGIN (?:RSA |EC |DSA |OPENSSH |ENCRYPTED )?PRIVATE KEY-----')),
        ('openai_stripe_key', re.compile(r'\b(?:sk-[A-Za-z0-9_-]{12,}|sk_(?:live|test)_[A-Za-z0-9_-]{12,})\b')),
        ('github_token', re.compile(r'\b(?:gh[po]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,})\b')),
        ('google_api_key', re.compile(r'\bAIza[0-9A-Za-z_-]{35}\b')),
        ('aliyun_access_key', re.compile(r'\bLTAI[0-9A-Za-z]{12,}\b')),
        ('aws_access_key', re.compile(r'\bAKIA[0-9A-Z]{16}\b')),
        ('bare_jwt', re.compile(r'\beyJ[A-Za-z0-9_-]{8,}\.eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b')),
        ('bearer_token', re.compile(r'\bBearer\s+[A-Za-z0-9._-]{20,}\b')),
    )
    for kind, pattern in secret_patterns:
        for match in pattern.finditer(text):
            violations.append(Violation('secret_leak', f'{source_label} matched {kind}: {match.group(0)[:16]}...'))

    # Check plain, Markdown list, and bold password lines (`Password: ...`, `- **Password**: ...`, `密码：...`).
    pw_line_re = re.compile(
        r'(?im)^(?:\s*[-*]\s*)?(?:\*{1,2})?(?:Password|Passcode|密码)(?:\*{1,2})?\s*[:：=]\s*(.+)$'
    )
    for match in pw_line_re.finditer(text):
        val = match.group(1).strip()
        if not _is_safe_password_placeholder(val):
            violations.append(Violation('secret_leak', f'{source_label} has non-placeholder password line: {val!r}'))

    # Check Markdown table rows assigning a password (`| Password | ... |` or `| 密码 | ... |`).
    pw_table_re = re.compile(r'(?im)^\|\s*(?:\*{1,2})?(?:Password|密码)(?:\*{1,2})?\s*\|\s*([^|\n]+)\|')
    for match in pw_table_re.finditer(text):
        val = match.group(1).strip()
        if not _is_safe_password_placeholder(val):
            violations.append(Violation('secret_leak', f'{source_label} has non-placeholder password table cell: {val!r}'))

    # Check inline code/JSON/config password assignments (`password = "..."`, `"password": "..."`).
    pw_assign_re = re.compile(r'(?i)["\']?\b(?:password|passwd)\b["\']?\s*[:=]\s*["\']([^"\']+)["\']')
    for match in pw_assign_re.finditer(text):
        val = match.group(1).strip()
        if not _is_safe_password_placeholder(val):
            violations.append(Violation('secret_leak', f'{source_label} has inline password assignment: {val!r}'))

    # Check emails against explicit official/vendor/example allowlist.
    email_re = re.compile(r'(?i)\b([A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,})\b')
    for match in email_re.finditer(text):
        addr = match.group(1).lower()
        domain = addr.split('@', 1)[1]
        if addr not in ALLOWED_EMAILS and domain not in ALLOWED_EMAIL_DOMAINS:
            violations.append(Violation('pii_leak', f'{source_label} contains unapproved email address: {addr}'))

    # Chinese 18-digit resident ID (avoid matching 40+ hex git SHAs or long numeric hashes).
    cn_id_re = re.compile(r'(?<![0-9A-Fa-f])[1-9]\d{5}(?:19|20)\d{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])\d{3}[\dXx](?![0-9A-Fa-f])')
    for match in cn_id_re.finditer(text):
        violations.append(Violation('pii_leak', f'{source_label} contains possible Chinese ID number'))

    # US SSN pattern.
    ssn_re = re.compile(r'(?<!\d)\d{3}-\d{2}-\d{4}(?!\d)')
    for match in ssn_re.finditer(text):
        violations.append(Violation('pii_leak', f'{source_label} contains possible SSN'))

    # Mainland China personal 11-digit mobile numbers (plain, hyphenated, or space-separated).
    cn_mobile_re = re.compile(r'(?<![0-9A-Fa-f])(?:\+?86[\s-]?)?1[3-9]\d[\s-]?\d{4}[\s-]?\d{4}(?![0-9A-Fa-f])')
    for match in cn_mobile_re.finditer(text):
        digits = re.sub(r'\D', '', match.group(0))
        if digits not in PUBLIC_HOTLINES:
            violations.append(Violation('pii_leak', f'{source_label} contains possible personal mobile number'))

    # Luhn-valid 13-19 digit payment card numbers (plain or grouped, including 13-14 digit cards; avoid hex hashes).
    card_re = re.compile(
        r'(?<![0-9A-Fa-f])(?:\d{4}[ -]){2,3}\d{1,7}(?![0-9A-Fa-f])'
        r'|(?<![0-9A-Fa-f])\d{13,19}(?![0-9A-Fa-f])'
    )
    for match in card_re.finditer(text):
        raw_token = match.group(0)
        digits = re.sub(r'\D', '', raw_token)
        if _passes_luhn(digits):
            violations.append(Violation('pii_leak', f'{source_label} contains Luhn-valid card-like sequence'))

    return violations


def check_no_secret_or_pii_leaks(root: Path) -> list[Violation]:
    violations: list[Violation] = []
    targets = (
        COMPLIANCE_PACK_REL,
        PRIVACY_POLICY_REL,
        OUTBOUND_DATAFLOW_REL,
        ON_DEVICE_CLEANUP_REL,
        WEB_PRIVACY_HTML_REL,
    )
    for rel in targets:
        path = root / rel
        if not path.is_file():
            violations.append(Violation('secret_leak', f'missing file for leak scan: {rel}'))
            continue
        violations.extend(scan_text_for_leaks(path.read_text(encoding='utf-8'), rel))
    return violations


def check_ios_widget_manifest_and_client_hygiene(root: Path) -> list[Violation]:
    """Verify App Group 1C8F.1 privacy reason, G2CWidgets PrivacyInfo.xcprivacy packaging, and zero iOS Anthropic residue."""
    violations: list[Violation] = []

    app_manifest_path = root / PRIVACY_MANIFEST_REL
    if app_manifest_path.is_file():
        app_manifest = plistlib.loads(app_manifest_path.read_bytes())
        ud_reasons: set[str] = set()
        for entry in app_manifest.get('NSPrivacyAccessedAPITypes', []):
            if entry.get('NSPrivacyAccessedAPIType') == 'NSPrivacyAccessedAPICategoryUserDefaults':
                ud_reasons.update(str(r) for r in entry.get('NSPrivacyAccessedAPITypeReasons', []))
        for code in ('CA92.1', '1C8F.1'):
            if code not in ud_reasons:
                violations.append(Violation('privacy_manifest', f'{PRIVACY_MANIFEST_REL} missing UserDefaults reason {code}'))

    widget_manifest_rel = 'ios/Widgets/PrivacyInfo.xcprivacy'
    widget_manifest_path = root / widget_manifest_rel
    if not widget_manifest_path.is_file():
        violations.append(Violation('widget_privacy_manifest', f'missing {widget_manifest_rel}'))
    else:
        wm = plistlib.loads(widget_manifest_path.read_bytes())
        if wm.get('NSPrivacyTracking') is not False:
            violations.append(Violation('widget_privacy_manifest', f'{widget_manifest_rel} NSPrivacyTracking must be false'))
        if wm.get('NSPrivacyTrackingDomains') != []:
            violations.append(Violation('widget_privacy_manifest', f'{widget_manifest_rel} NSPrivacyTrackingDomains must be empty'))
        if wm.get('NSPrivacyCollectedDataTypes') != []:
            violations.append(Violation('widget_privacy_manifest', f'{widget_manifest_rel} NSPrivacyCollectedDataTypes must be empty'))
        w_reasons: set[str] = set()
        for entry in wm.get('NSPrivacyAccessedAPITypes', []):
            if entry.get('NSPrivacyAccessedAPIType') == 'NSPrivacyAccessedAPICategoryUserDefaults':
                w_reasons.update(str(r) for r in entry.get('NSPrivacyAccessedAPITypeReasons', []))
        if '1C8F.1' not in w_reasons:
            violations.append(Violation('widget_privacy_manifest', f'{widget_manifest_rel} missing UserDefaults reason 1C8F.1'))

    pbx_path = root / 'ios/CJProbeApp.xcodeproj/project.pbxproj'
    if pbx_path.is_file():
        pbx = pbx_path.read_text(encoding='utf-8')
        if 'path = Widgets/PrivacyInfo.xcprivacy;' not in pbx:
            violations.append(Violation('widget_privacy_manifest', 'project.pbxproj missing Widgets/PrivacyInfo.xcprivacy file reference'))
        res_match = re.search(r'000000000000000000000209\s*=\s*\{[^}]*files\s*=\s*\(([^)]*)\)', pbx)
        if not res_match or not res_match.group(1).strip():
            violations.append(Violation('widget_privacy_manifest', 'project.pbxproj G2CWidgets PBXResourcesBuildPhase must bundle Widgets/PrivacyInfo.xcprivacy'))

    # Zero Anthropic/Claude strings in production iOS client Swift sources and AppStore.xcconfig.
    forbidden_re = re.compile(r'anthropic|claude|privacy@anthropic\.com', re.IGNORECASE)
    scan_paths: list[Path] = []
    for sub in ('ios/App', 'ios/Widgets', 'ios/Modules/CJShell/Sources'):
        base = root / sub
        if base.is_dir():
            scan_paths.extend(sorted(p for p in base.rglob('*.swift') if '/Tests/' not in p.as_posix() and '/Acceptance/' not in p.as_posix()))
    xcconfig = root / 'ios/App/AppStore.xcconfig'
    if xcconfig.is_file():
        scan_paths.append(xcconfig)
    for path in scan_paths:
        text = path.read_text(encoding='utf-8')
        hit = forbidden_re.search(text)
        if hit:
            rel = path.relative_to(root).as_posix()
            violations.append(Violation('ios_anthropic_residue', f'forbidden Anthropic/Claude residue ({hit.group(0)!r}) in {rel}'))

    return violations


def run_all_checks(root: Path = ROOT) -> list[Violation]:
    violations: list[Violation] = []
    violations.extend(check_privacy_manifest_and_nutrition_alignment(root))
    violations.extend(check_storage_registry_and_cleanup_coverage(root))
    violations.extend(check_symbols_links_and_review_notes(root))
    violations.extend(check_no_secret_or_pii_leaks(root))
    violations.extend(check_ios_widget_manifest_and_client_hygiene(root))
    return violations


def main() -> int:
    violations = run_all_checks(ROOT)
    if violations:
        print(f'FAIL App Store compliance gate ({len(violations)} violation(s)):', file=sys.stderr)
        for v in violations:
            print(f'  - [{v.check}] {v.message}', file=sys.stderr)
        return 1
    print(
        'PASS App Store compliance gate: '
        'PrivacyInfo.xcprivacy <-> Nutrition Labels (§1.1/§1.2a/§1.2b) <-> Privacy Policy 2.0 <-> web/privacy.html parity, '
        '5-provider whitelist & G2CAppStore v1.0 lockstep, '
        'migrations -> storage-registry.json v1.33.0 (0081 + Build 109 v4 + 0083 SQL) non-circular cleanup coverage, '
        'AI/revocation/DirectMail/Info.plist/Apple4.8/WAV-PNG metadata symbols & zero dead links, zero secret/PII leaks'
    )
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
