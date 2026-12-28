"""Automated App Store review compliance & bidirectional drift gate (Issue #3649).

Usage:
    uv run --locked python -B scripts/check_app_store_compliance.py

Enforces four fail-closed invariants without requiring PostgreSQL or network access:
  1. Bidirectional parity between `ios/App/PrivacyInfo.xcprivacy` (NSPrivacyCollectedDataTypes,
     NSPrivacyTracking=false, NSPrivacyAccessedAPITypes), `tooling/release/app_flags.json`,
     `docs/privacy/privacy-policy.md` (1.8), and `docs/release/app-store-review-compliance-pack.md`.
  2. Complete table-level cleanup & compliance documentation coverage for `backend/storage-registry.json`
     (including 0081 `cj_account` and Build 109 v4 0082..0084 tables) against actual cleanup hooks,
     SQL cascades, `account_cleanup_routes.py`, and `deploy/hk/configuration.py` inventory.
  3. Presence of generative AI compliance, safety gate, Build 109 pure ShowCard / offline emergency card,
     Apple token revocation, and DirectMail Plan A code symbols, plus zero dead repo-relative links in
     compliance documents and valid bilingual App Store Review Notes (<= 3,800 chars English).
  4. Zero leaked secrets, credentials, non-placeholder passwords, or real personal PII across compliance
     and privacy documents.
"""
from __future__ import annotations

import ast
from dataclasses import dataclass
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

# Non-content / irreversible fence / bounded cleanup-control / retention-purged tables that intentionally
# survive account deletion without plaintext user data (or are purged by scheduled retention jobs).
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

# Repo-relative file extensions checked for zero dead links.
REPO_LINK_RE = re.compile(
    r'`((?:ios|backend|docs|deploy|scripts|web|tooling|contracts)/'
    r'[A-Za-z0-9_./-]+\.(?:swift|py|sql|json|md|xcprivacy|plist|pbxproj|html|cjs|mjs|sh|yml))`'
)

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


def _parse_forward_nutrition_table(md: str) -> dict[str, dict[str, object]]:
    """Parse §1.2 forward matrix rows declaring `NSPrivacyCollectedDataType*`."""
    section = _extract_markdown_section(md, '### 1.2 ')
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
        linked_raw = cells[4].replace('*', '').strip().lower()
        tracking_raw = cells[5].replace('*', '').strip().lower()
        purposes = tuple(sorted(p.strip() for p in cells[6].split(',') if p.strip()))
        parsed[dtype] = {
            'linked': linked_raw == 'yes',
            'tracking': tracking_raw == 'yes',
            'purposes': purposes,
        }
    return parsed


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
    if not isinstance(accessed, list) or not accessed:
        violations.append(Violation('privacy_manifest', 'NSPrivacyAccessedAPITypes must be non-empty'))
    else:
        for entry in accessed:
            if not entry.get('NSPrivacyAccessedAPIType') or not entry.get('NSPrivacyAccessedAPITypeReasons'):
                violations.append(Violation('privacy_manifest', f'incomplete NSPrivacyAccessedAPITypes entry: {entry}'))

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
    doc_types = _parse_forward_nutrition_table(pack_text)
    if not doc_types:
        violations.append(Violation('nutrition_bidirectional', 'failed to parse §1.2 Nutrition Labels matrix'))
        return violations

    # Bidirectional set equality: plist <-> compliance pack §1.2
    missing_in_doc = sorted(set(plist_types) - set(doc_types))
    extra_in_doc = sorted(set(doc_types) - set(plist_types))
    if missing_in_doc:
        violations.append(Violation('nutrition_bidirectional', f'plist types missing from §1.2 matrix: {missing_in_doc}'))
    if extra_in_doc:
        violations.append(Violation('nutrition_bidirectional', f'§1.2 matrix types absent from plist: {extra_in_doc}'))

    for dtype in sorted(set(plist_types) & set(doc_types)):
        if plist_types[dtype] != doc_types[dtype]:
            violations.append(Violation(
                'nutrition_bidirectional',
                f'{dtype} mismatch: plist={plist_types[dtype]} vs doc={doc_types[dtype]}',
            ))

    # Reverse matrix & sensitive health/itinerary standalone section checks
    reverse_section = _extract_markdown_section(pack_text, '### 1.3 ')
    if not reverse_section:
        violations.append(Violation('nutrition_bidirectional', 'missing §1.3 reverse mapping & sensitive info section'))
    else:
        for dtype in plist_types:
            if dtype not in reverse_section:
                violations.append(Violation('nutrition_bidirectional', f'§1.3 reverse matrix missing {dtype}'))
        for marker in ('过敏', '行动不便', 'Sensitive Info', 'LioV4PureShowCardView', 'LioV4OfflineEmergencyCardView'):
            if marker not in reverse_section:
                violations.append(Violation('nutrition_bidirectional', f'§1.3 missing required sensitive-data disclosure: {marker}'))

    # Third-party SDK / vendor disclosure & retention checks in compliance pack
    vendor_section = _extract_markdown_section(pack_text, '### 1.4 ')
    for vendor_marker in (
        'DirectMail', 'admin@go2china.space', 'Go To China', '高德', '滴滴', 'Apple Maps',
        '阿里云百炼', 'DeepSeek', 'Anthropic', '不用于模型训练',
    ):
        if vendor_marker not in vendor_section:
            violations.append(Violation('vendor_disclosure', f'§1.4 missing third-party disclosure marker: {vendor_marker}'))

    retention_section = _extract_markdown_section(pack_text, '### 1.5 ')
    for retention_marker in ('10 分钟', '600', 'cj_dialogue_episode', 'cj_focus_frame', 'cj_account', '15 个工作日', '30 天'):
        if retention_marker not in retention_section:
            violations.append(Violation('retention_disclosure', f'§1.5 missing retention/SLA marker: {retention_marker}'))

    # Privacy policy 1.8 substantive alignment checks
    policy_text = _read_text(root, PRIVACY_POLICY_REL)
    for required_clause in (
        '- 版本：1.8',
        '- Version: 1.8',
        'DirectMail',
        'admin@go2china.space',
        '生成式 AI 说明与不用于模型训练',
        'Generative AI and no model training',
        'cj_dialogue_episode',
        'cj_focus_frame',
        '10 分钟',
        '15 个工作日',
    ):
        if required_clause not in policy_text:
            violations.append(Violation('privacy_policy_sync', f'{PRIVACY_POLICY_REL} missing clause: {required_clause}'))

    # Release flags lockstep with manifest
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

    return violations


def _extract_python_table_references(root: Path, rel_paths: tuple[str, ...]) -> set[str]:
    """Collect every `cj_*` SQL identifier referenced in cleanup hook Python modules."""
    found: set[str] = set()
    table_re = re.compile(r'\b(cj_[a-z0-9_]+)\b')
    for rel in rel_paths:
        path = root / rel
        if not path.is_file():
            continue
        text = path.read_text(encoding='utf-8')
        tree = ast.parse(text, filename=rel)
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                for match in table_re.finditer(node.value):
                    found.add(match.group(1))
    return found


def _extract_sql_cascade_parents(root: Path) -> dict[str, set[str]]:
    """Map child table -> parent `cj_*` tables linked via `ON DELETE CASCADE`."""
    cascades: dict[str, set[str]] = {}
    migrations_dir = root / 'backend/migrations'
    create_re = re.compile(r'(?is)CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?(?:public\.)?(cj_[a-z0-9_]+)\s*\((.*?)\);')
    alter_re = re.compile(r'(?is)ALTER\s+TABLE\s+(?:public\.)?(cj_[a-z0-9_]+)\b(.*?);')
    ref_re = re.compile(r'(?is)REFERENCES\s+(?:public\.)?(cj_[a-z0-9_]+)\s*(?:\([^)]*\))?\s*ON\s+DELETE\s+CASCADE')
    for sql_file in sorted(migrations_dir.glob('*.sql')):
        raw = re.sub(r'--[^\n]*', '', sql_file.read_text(encoding='utf-8'))
        for pattern in (create_re, alter_re):
            for match in pattern.finditer(raw):
                table, body = match.group(1), match.group(2)
                for ref in ref_re.finditer(body):
                    cascades.setdefault(table, set()).add(ref.group(1))
    return cascades


def _extract_registered_hook_targets(root: Path) -> set[str]:
    """Extract all cleanup hook target keys registered in local_cleanup.py and account_cleanup.py."""
    targets: set[str] = set()
    for rel in (
        'backend/cj_api/local_cleanup.py',
        'backend/memory_withdrawal/cj_memory_withdrawal/account_cleanup.py',
    ):
        tree = ast.parse(_read_text(root, rel), filename=rel)
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                val = node.value
                if val == 'memory-derived' or val.startswith(('business/', 'checkpoints/')):
                    targets.add(val)
    return targets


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

    # Freeze via real cj_cleanup.registry.freeze_controls when importable to verify zero registry gaps.
    try:
        for extra_dir in (str(root / 'backend/cleanup'), str(root / 'backend/strict_json')):
            if extra_dir not in sys.path:
                sys.path.insert(0, extra_dir)
        from cj_cleanup.registry import freeze_controls
        frozen = freeze_controls(raw, tuple(sorted(leaves)), versions=('CLEANUP@1.0', 'CLEANUP@1.1'))
        if frozen.gaps:
            violations.append(Violation('storage_registry', f'freeze_controls reported gaps: {frozen.gaps}'))
    except Exception as exc:  # noqa: BLE001
        violations.append(Violation('storage_registry', f'failed to freeze storage-registry.json: {exc}'))

    # Verify deploy/hk/configuration.py assembly_cleanup inventory matches all non-control leaf stores.
    hk_cfg = _read_text(root, 'deploy/hk/configuration.py')
    for target in leaves:
        if target.startswith('device-cache/'):
            continue
        if f"'{target}'" not in hk_cfg and f'"{target}"' not in hk_cfg:
            violations.append(Violation('cleanup_inventory', f'{target} missing from deploy/hk/configuration.py'))

    # Verify local_cleanup.py + account_cleanup.py register hooks for every server-side DB leaf target.
    registered_hooks = _extract_registered_hook_targets(root)
    for target, objs in leaves.items():
        if target.startswith('device-cache/') or target == 'external-processing':
            continue
        if target not in registered_hooks:
            violations.append(Violation('cleanup_hooks', f'no cleanup hook registered for leaf target {target}'))

    # Verify required 0081 & Build 109 v4 tables are registered in storage-registry.json.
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

    # Verify table-level cleanup coverage across ALL user-data cj_* tables in storage-registry.json.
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
    hook_tables = _extract_python_table_references(root, cleanup_python_files)
    cascade_parents = _extract_sql_cascade_parents(root)
    covered_tables = set(hook_tables) | set(EXPLICIT_FENCE_OR_RETENTION_TABLES)
    # Propagate ON DELETE CASCADE transitively ONLY from tables already erased by cleanup hooks.
    changed = True
    while changed:
        changed = False
        for child, parents in cascade_parents.items():
            if child not in covered_tables and parents & covered_tables:
                covered_tables.add(child)
                changed = True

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

    # Verify Build 109 SQL account purge function covers all 7 v4 account tables.
    v4_cleanup_sql = _read_text(root, 'backend/migrations/0083_v4_focus_provenance_cleanup.sql')
    for tbl in REQUIRED_V4_ACCOUNT_TABLES:
        if f'DELETE FROM public.{tbl}' not in v4_cleanup_sql:
            violations.append(Violation('v4_sql_cleanup', f'0083 cj_v4_cleanup_purge_account missing DELETE for {tbl}'))

    # Verify account_cleanup_routes.py exposes all required CLEANUP-API endpoints & Apple revocation hook.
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

    # Verify compliance pack documents all server leaf targets, 0081 cj_account, and all Build 109 v4 tables.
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
        'backend/auth/cj_auth/verification_email_templates.py': (
            "SUPPORT_EMAIL = 'admin@go2china.space'",
            "BRAND_DISPLAY_NAME = 'Go To China'",
            'Guangzhou Chuangjing Technology Co., Ltd.',
            "SUPPORTED_LANGUAGES = ('en', 'zh', 'fr', 'ja', 'ru', 'es', 'ko')",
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

    # Zero dead repo-relative file path links in compliance docs.
    for doc_rel in (COMPLIANCE_PACK_REL, ON_DEVICE_CLEANUP_REL):
        doc_text = _read_text(root, doc_rel)
        for match in REPO_LINK_RE.finditer(doc_text):
            ref = match.group(1)
            if '*' in ref or '<' in ref or '...' in ref:
                continue
            if not (root / ref).exists():
                violations.append(Violation('dead_links', f'dead file reference in {doc_rel}: {ref}'))

    # Verify bilingual Review Notes blocks & length/placeholder invariants.
    pack_text = _read_text(root, COMPLIANCE_PACK_REL)
    en_sec = _extract_markdown_section(pack_text, '### 4.1 ')
    zh_sec = _extract_markdown_section(pack_text, '### 4.2 ')
    en_block = re.search(r'```text\n(.*?)\n```', en_sec, re.S)
    zh_block = re.search(r'```text\n(.*?)\n```', zh_sec, re.S)
    if not en_block:
        violations.append(Violation('review_notes', 'missing English ```text``` block in §4.1'))
    else:
        en_notes = en_block.group(1)
        if len(en_notes) > 3800:
            violations.append(Violation('review_notes', f'English Review Notes too long: {len(en_notes)} > 3800'))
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

    # DirectMail & DNS section completeness
    dm_sec = _extract_markdown_section(pack_text, '## §5 ')
    for marker in (
        'admin@go2china.space',
        'Go To China',
        'mail.go2china.space',
        'Guangzhou Chuangjing Technology Co., Ltd.',
        'spfdm-ap-southeast-1.aliyun.com',
        'spf.spacemail.com',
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


def scan_text_for_leaks(text: str, source_label: str) -> list[Violation]:
    """Scan compliance/privacy text for real secrets, credentials, passwords, or real user PII."""
    violations: list[Violation] = []

    secret_patterns: tuple[tuple[str, re.Pattern[str]], ...] = (
        ('private_key', re.compile(r'-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----')),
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

    # Ensure demo Password / 密码 lines ONLY contain bracketed placeholders.
    pw_re = re.compile(r'(?im)^(?:Password|密码)\s*[:：]\s*(.+)$')
    for match in pw_re.finditer(text):
        val = match.group(1).strip()
        if not (val.startswith('[') and val.endswith(']') and 'PLACEHOLDER' in val.upper()):
            violations.append(Violation('secret_leak', f'{source_label} has non-placeholder password line: {val!r}'))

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

    # Mainland China personal 11-digit mobile numbers (1[3-9]xxxxxxxxx).
    cn_mobile_re = re.compile(r'(?<![0-9A-Fa-f])(?:\+?86[\s-]?)?1[3-9]\d{9}(?![0-9A-Fa-f])')
    for match in cn_mobile_re.finditer(text):
        digits = re.sub(r'\D', '', match.group(0))
        if digits not in PUBLIC_HOTLINES:
            violations.append(Violation('pii_leak', f'{source_label} contains possible personal mobile number'))

    # Luhn-valid 13-19 digit payment card numbers (ignore pure hex hashes/commit SHAs and timestamps).
    card_re = re.compile(r'(?<![0-9A-Fa-f])(?:\d{4}[ -]){3}\d{1,7}(?![0-9A-Fa-f])|(?<![0-9A-Fa-f])\d{15,19}(?![0-9A-Fa-f])')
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


def run_all_checks(root: Path = ROOT) -> list[Violation]:
    violations: list[Violation] = []
    violations.extend(check_privacy_manifest_and_nutrition_alignment(root))
    violations.extend(check_storage_registry_and_cleanup_coverage(root))
    violations.extend(check_symbols_links_and_review_notes(root))
    violations.extend(check_no_secret_or_pii_leaks(root))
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
        'PrivacyInfo.xcprivacy <-> Nutrition Labels <-> Privacy Policy 1.8 bidirectional parity, '
        'storage-registry.json v1.33.0 (0081 + Build 109 v4) cleanup coverage, '
        'AI/revocation/DirectMail symbols & zero dead links, zero secret/PII leaks'
    )
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
