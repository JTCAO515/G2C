"""Automated App Store review compliance & bidirectional drift gate tests (Issue #3649).

Discovered automatically by `scripts/test.py` (`backend/tests`). Verifies both live repository
compliance and fail-closed rejection on synthetic compliance drift, AST/SQL bypass attempts,
dead links, Review Notes cap violations, and secret/PII leakage.
"""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import plistlib
import shutil
import sys

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT_PATH = REPO_ROOT / 'scripts/check_app_store_compliance.py'


def _load_checker():
    spec = importlib.util.spec_from_file_location('check_app_store_compliance', SCRIPT_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


checker = _load_checker()


def test_live_privacy_manifest_and_nutrition_labels_bidirectional_parity():
    violations = checker.check_privacy_manifest_and_nutrition_alignment(REPO_ROOT)
    assert violations == [], violations


def test_live_storage_registry_and_cleanup_coverage_including_0081_and_v4():
    violations = checker.check_storage_registry_and_cleanup_coverage(REPO_ROOT)
    assert violations == [], violations


def test_live_symbols_zero_dead_links_and_bilingual_review_notes():
    violations = checker.check_symbols_links_and_review_notes(REPO_ROOT)
    assert violations == [], violations


def test_live_compliance_and_privacy_docs_have_zero_secret_or_pii_leaks():
    violations = checker.check_no_secret_or_pii_leaks(REPO_ROOT)
    assert violations == [], violations


def test_full_compliance_cli_entrypoint_passes():
    assert checker.main() == 0


def _clone_minimal_tree(tmp_path: Path, rel_paths: tuple[str, ...]) -> Path:
    for rel in rel_paths:
        src = REPO_ROOT / rel
        dst = tmp_path / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
    return tmp_path


PRIVACY_CHECK_FILES = (
    checker.PRIVACY_MANIFEST_REL,
    checker.COMPLIANCE_PACK_REL,
    checker.PRIVACY_POLICY_REL,
    checker.WEB_PRIVACY_HTML_REL,
    checker.APP_FLAGS_REL,
    checker.LAB_PROVIDERS_REL,
)


def _clone_storage_tree(tmp_path: Path) -> Path:
    base = _clone_minimal_tree(tmp_path, (
        checker.STORAGE_REGISTRY_REL,
        checker.COMPLIANCE_PACK_REL,
        'deploy/hk/configuration.py',
        'backend/cj_api/account_cleanup_routes.py',
        'backend/cj_api/local_cleanup.py',
        'backend/memory_withdrawal/cj_memory_withdrawal/account_cleanup.py',
        'backend/auth/cj_auth/signin_cleanup.py',
        'backend/feedback/cj_feedback/lifecycle.py',
        'backend/service_request/cj_service_request/lifecycle.py',
        'backend/message/cj_message/service_session_cleanup.py',
        'backend/memory_jobs/cj_memory_jobs/cleanup.py',
        'backend/cj_api/commerce/orders/cleanup.py',
    ))
    shutil.copytree(REPO_ROOT / 'backend/cleanup', base / 'backend/cleanup', dirs_exist_ok=True)
    shutil.copytree(REPO_ROOT / 'backend/strict_json', base / 'backend/strict_json', dirs_exist_ok=True)
    mig_dst = base / 'backend/migrations'
    mig_dst.mkdir(parents=True, exist_ok=True)
    for sql_file in (REPO_ROOT / 'backend/migrations').glob('*.sql'):
        shutil.copy2(sql_file, mig_dst / sql_file.name)
    return base


SYMBOL_AND_LINK_FILES = (
    checker.COMPLIANCE_PACK_REL,
    checker.ON_DEVICE_CLEANUP_REL,
    checker.OUTBOUND_DATAFLOW_REL,
    'ios/Modules/CJShell/Sources/CJLioUser/Compliance/LioAIContentReport.swift',
    'ios/Modules/CJShell/Sources/CJLioUser/Compliance/LioAIContentReportSheet.swift',
    'ios/Modules/CJShell/Sources/CJLioUser/LioAnswerFooter.swift',
    'ios/Modules/CJShell/Sources/CJLioUser/FocusV4/LioV4PureShowCardView.swift',
    'ios/Modules/CJShell/Sources/CJLioUser/FocusV4/LioV4OfflineEmergencyCardView.swift',
    'ios/Modules/CJMessageClient/Sources/CJMessageHTTP/LioV4/LioV4DecisionAndMenuStores.swift',
    'ios/Modules/CJShell/Sources/CJLioUser/LioSignInAWelcome.swift',
    'ios/Modules/CJShell/Sources/CJLioUser/LioAppStoreReleaseFeature.swift',
    'ios/Modules/CJShell/Sources/CJLioUser/Redesign/LioSharePNGMetadata.swift',
    'ios/App/Info.plist',
    'backend/cj_api/nearby_tools.py',
    'backend/cj_api/translation.py',
    'backend/cj_api/lio_safety_first.py',
    'backend/cj_api/lio_safety_gate.py',
    'backend/auth/cj_auth/apple_revocation.py',
    'backend/auth/cj_auth/directmail.py',
    'backend/auth/cj_auth/verification_email_templates.py',
)


def test_negative_drift_detects_plist_linked_bool_and_tracking_tampering(tmp_path: Path):
    base = _clone_minimal_tree(tmp_path, PRIVACY_CHECK_FILES)
    manifest_file = base / checker.PRIVACY_MANIFEST_REL
    manifest = plistlib.loads(manifest_file.read_bytes())

    # 1. Tamper a single NSPrivacyCollectedDataTypeLinked boolean (True -> False) -> must fail.
    first_type = manifest['NSPrivacyCollectedDataTypes'][0]
    original_linked = first_type['NSPrivacyCollectedDataTypeLinked']
    first_type['NSPrivacyCollectedDataTypeLinked'] = not original_linked
    manifest_file.write_bytes(plistlib.dumps(manifest))
    violations = checker.check_privacy_manifest_and_nutrition_alignment(base)
    assert any(
        v.check == 'nutrition_bidirectional' and first_type['NSPrivacyCollectedDataType'] in v.message
        for v in violations
    ), violations

    # 2. Remove one collected data type from plist -> §1.2a & §1.2b.1 ghost entry caught.
    first_type['NSPrivacyCollectedDataTypeLinked'] = original_linked
    removed = manifest['NSPrivacyCollectedDataTypes'].pop()
    manifest_file.write_bytes(plistlib.dumps(manifest))
    violations = checker.check_privacy_manifest_and_nutrition_alignment(base)
    assert any(
        v.check == 'nutrition_bidirectional' and removed['NSPrivacyCollectedDataType'] in v.message
        for v in violations
    ), violations

    # 3. Flip NSPrivacyTracking to true -> must fail closed.
    manifest['NSPrivacyCollectedDataTypes'].append(removed)
    manifest['NSPrivacyTracking'] = True
    manifest_file.write_bytes(plistlib.dumps(manifest))
    violations = checker.check_privacy_manifest_and_nutrition_alignment(base)
    assert any('NSPrivacyTracking must be false' in v.message for v in violations), violations


def test_negative_drift_detects_accessed_api_and_reverse_table_and_tbd_cell(tmp_path: Path):
    base = _clone_minimal_tree(tmp_path, PRIVACY_CHECK_FILES)
    manifest_file = base / checker.PRIVACY_MANIFEST_REL
    manifest = plistlib.loads(manifest_file.read_bytes())

    # 1. Tamper NSPrivacyAccessedAPITypes reason code (CA92.1 -> 9999.9) -> must fail.
    orig_reasons = list(manifest['NSPrivacyAccessedAPITypes'][0]['NSPrivacyAccessedAPITypeReasons'])
    manifest['NSPrivacyAccessedAPITypes'][0]['NSPrivacyAccessedAPITypeReasons'] = ['9999.9']
    manifest_file.write_bytes(plistlib.dumps(manifest))
    violations = checker.check_privacy_manifest_and_nutrition_alignment(base)
    assert any(v.check == 'accessed_api_bidirectional' for v in violations), violations

    # Restore plist, then delete ONLY one row from §1.2b.1 reverse table (while §1.2a & prose still mention it).
    manifest['NSPrivacyAccessedAPITypes'][0]['NSPrivacyAccessedAPITypeReasons'] = orig_reasons
    manifest_file.write_bytes(plistlib.dumps(manifest))

    pack_file = base / checker.COMPLIANCE_PACK_REL
    orig_pack = pack_file.read_text(encoding='utf-8')
    rev_target = '| 多端账号注销设备绑定（`CLEANUP-DEVICE@1..@4`、`cj_cleanup_device_binding`）'
    lines = orig_pack.splitlines()
    filtered = [ln for ln in lines if not ln.startswith(rev_target)]
    assert len(filtered) == len(lines) - 1
    pack_file.write_text('\n'.join(filtered) + '\n', encoding='utf-8')
    violations = checker.check_privacy_manifest_and_nutrition_alignment(base)
    assert any(
        v.check == 'nutrition_bidirectional'
        and '§1.2b.1 reverse table missing' in v.message
        and 'NSPrivacyCollectedDataTypeDeviceID' in v.message
        for v in violations
    ), violations

    # Replace a §1.2a Linked cell with invalid 'TBD' -> must fail closed.
    pack_file.write_text(
        orig_pack.replace('| **Yes** | No | App Functionality | 已对齐 ASC Published（#3649 C1） |',
                          '| **TBD** | No | App Functionality | 已对齐 ASC Published（#3649 C1） |', 1),
        encoding='utf-8',
    )
    violations = checker.check_privacy_manifest_and_nutrition_alignment(base)
    assert any('invalid Linked value' in v.message for v in violations), violations


def test_negative_drift_detects_provider_whitelist_anthropic_and_web_privacy_stale(tmp_path: Path):
    base = _clone_minimal_tree(tmp_path, PRIVACY_CHECK_FILES)
    pack_file = base / checker.COMPLIANCE_PACK_REL
    orig_pack = pack_file.read_text(encoding='utf-8')

    # 1. Drop OpenAI row from §1.4 table -> must fail active 5-provider whitelist check.
    no_openai = '\n'.join(ln for ln in orig_pack.splitlines() if not ln.startswith('| **OpenAI')) + '\n'
    pack_file.write_text(no_openai, encoding='utf-8')
    violations = checker.check_privacy_manifest_and_nutrition_alignment(base)
    assert any(v.check == 'vendor_disclosure' and "'openai'" in v.message for v in violations), violations

    # 2. Label Anthropic as an active production route -> must fail closed.
    bad_anthropic = orig_pack.replace(
        '**已停用（PR `#3615` 移除 LioLab 运行时依赖；无生产实时 LLM 出站流量；`G2CAppStore` 已彻底关闭 `G2C_CHAT_REVIEW_CONSENT_ENABLED`）**',
        '**生产实时 LLM API（活跃生产路由）**',
        1,
    )
    pack_file.write_text(bad_anthropic, encoding='utf-8')
    violations = checker.check_privacy_manifest_and_nutrition_alignment(base)
    assert any(v.check == 'vendor_disclosure' and 'Anthropic' in v.message for v in violations), violations

    # 3. Restore pack, drift privacy-policy.md without rebuilding web/privacy.html -> must fail SHA-256 sync.
    pack_file.write_text(orig_pack, encoding='utf-8')
    policy_file = base / checker.PRIVACY_POLICY_REL
    policy_file.write_text(policy_file.read_text(encoding='utf-8') + '\n<!-- drift -->\n', encoding='utf-8')
    violations = checker.check_privacy_manifest_and_nutrition_alignment(base)
    assert any(v.check == 'web_privacy_sync' and 'stale' in v.message for v in violations), violations

    # 4. Drop G2C_CHAT_REVIEW_CONSENT_ENABLED P0 gate mention while active in app_flags.json -> must fail.
    pack_file.write_text(orig_pack.replace('G2C_CHAT_REVIEW_CONSENT_ENABLED', 'REMOVED_FLAG'), encoding='utf-8')
    violations = checker.check_privacy_manifest_and_nutrition_alignment(base)
    assert any(
        v.check == 'app_flags_sync' and 'G2C_CHAT_REVIEW_CONSENT_ENABLED' in v.message
        for v in violations
    ), violations


def test_negative_drift_detects_unregistered_migration_docstring_bypass_and_0083_sql(tmp_path: Path):
    base = _clone_storage_tree(tmp_path)

    # 1. Add an unregistered migration table 0085_user_secrets.sql -> must fail closed.
    bad_mig = base / 'backend/migrations/0085_user_secrets.sql'
    bad_mig.write_text('CREATE TABLE public.cj_user_secret_notes (id uuid primary key);\n', encoding='utf-8')
    violations = checker.check_storage_registry_and_cleanup_coverage(base)
    assert any(
        v.check == 'migration_registry_sync' and 'cj_user_secret_notes' in v.message
        for v in violations
    ), violations
    bad_mig.unlink()

    # 2. Add an orphan table to storage-registry.json AND inject its name ONLY into a cleanup docstring,
    #    plus attach an ON DELETE CASCADE referencing an UPDATE-only tombstone table (cj_account)
    #    -> must STILL fail (both docstring bypass and non-DELETE cascade propagation are closed).
    reg_file = base / checker.STORAGE_REGISTRY_REL
    reg_doc = checker._load_json_no_duplicates(reg_file.read_bytes())
    business = next(s for s in reg_doc['stores'] if s['id'] == 'business')
    msg_store = next(o for o in business['objects'] if o['id'] == 'message')
    msg_store['objects'].append('cj_untracked_orphan_table')
    reg_file.write_text(json.dumps(reg_doc, indent=2), encoding='utf-8')

    cascade_mig = base / 'backend/migrations/0085_fake_tombstone_child.sql'
    cascade_mig.write_text(
        'CREATE TABLE public.cj_untracked_orphan_table '
        '(scope text REFERENCES public.cj_account(scope) ON DELETE CASCADE);\n',
        encoding='utf-8',
    )

    hooks_file = base / 'backend/cleanup/cj_cleanup/account_hooks.py'
    hooks_text = hooks_file.read_text(encoding='utf-8')
    hooks_file.write_text(
        hooks_text.replace(
            '"""B-owned CLEANUP@1.1 physical account hooks, explicit tables and trusted scopes."""',
            '"""Docstring bypass attempt: DELETE FROM cj_untracked_orphan_table."""',
            1,
        ),
        encoding='utf-8',
    )
    violations = checker.check_storage_registry_and_cleanup_coverage(base)
    assert any(
        v.check == 'table_cleanup_coverage' and 'cj_untracked_orphan_table' in v.message
        for v in violations
    ), violations
    cascade_mig.unlink()

    # 3. Comment out DELETE FROM public.cj_focus_frame inside 0083 -> comment-stripped SQL check must catch it.
    sql_0083 = base / 'backend/migrations/0083_v4_focus_provenance_cleanup.sql'
    sql_0083.write_text(
        sql_0083.read_text(encoding='utf-8').replace(
            'DELETE FROM public.cj_focus_frame WHERE scope = p_scope;',
            '-- DELETE FROM public.cj_focus_frame WHERE scope = p_scope;',
            1,
        ),
        encoding='utf-8',
    )
    violations = checker.check_storage_registry_and_cleanup_coverage(base)
    assert any(v.check == 'v4_sql_cleanup' for v in violations), violations

    # 4. Drop a target from deploy/hk/configuration.py assembly_cleanup inventory -> non-circular freeze catches it.
    hk_cfg = base / 'deploy/hk/configuration.py'
    hk_cfg.write_text(
        hk_cfg.read_text(encoding='utf-8').replace("'business/feedback-private-actions',", '', 1),
        encoding='utf-8',
    )
    violations = checker.check_storage_registry_and_cleanup_coverage(base)
    assert any(
        v.check == 'storage_registry' and 'assembly_inventory' in v.message
        for v in violations
    ), violations


def test_negative_drift_detects_dead_backtick_and_markdown_links_and_review_notes_cap(tmp_path: Path):
    base = _clone_minimal_tree(tmp_path, SYMBOL_AND_LINK_FILES)
    pack = base / checker.COMPLIANCE_PACK_REL
    orig_pack = pack.read_text(encoding='utf-8')

    # 1. Dead backtick path with :line suffix + dead Markdown relative link.
    pack.write_text(
        orig_pack
        + '\nBroken backtick: `backend/cj_api/does_not_exist_3649.py:12-30`\n'
        + 'Broken markdown: [missing](../privacy/missing-3649.md#sec)\n',
        encoding='utf-8',
    )
    violations = checker.check_symbols_links_and_review_notes(base)
    assert any(v.check == 'dead_links' and 'does_not_exist_3649.py' in v.message for v in violations), violations
    assert any(v.check == 'dead_links' and 'missing-3649.md' in v.message for v in violations), violations

    # 2. English Review Notes exceeding Apple ASC 4,000-char hard limit -> must fail.
    bloated = orig_pack.replace('Contact: admin@go2china.space', ('X' * 1200) + '\nContact: admin@go2china.space', 1)
    pack.write_text(bloated, encoding='utf-8')
    violations = checker.check_symbols_links_and_review_notes(base)
    assert any(v.check == 'review_notes' and '4000' in v.message for v in violations), violations


@pytest.mark.parametrize(
    ('payload', 'expected_check'),
    [
        ('Password: MyRealPassword123!\n', 'secret_leak'),
        ('- **Password**: RealMarkdownListPass99\n', 'secret_leak'),
        ('| 密码 | RealTableDemoPass2026 |\n', 'secret_leak'),
        ('config = {"password": "InlineSecretValue1"}\n', 'secret_leak'),
        ('Key: sk-proj-abc1234567890xyz\n', 'secret_leak'),
        ('Aliyun: LTAI5tAbCdEfGhIjKlMnOpQr\n', 'secret_leak'),
        ('-----BEGIN RSA PRIVATE KEY-----\n', 'secret_leak'),
        ('-----BEGIN EC PRIVATE KEY-----\n', 'secret_leak'),
        ('Token: eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.abc123def456\n', 'secret_leak'),
        ('Contact real user alice.reviewer@gmail.com\n', 'pii_leak'),
        ('Mobile: 13800138000\n', 'pii_leak'),
        ('Mobile hyphen: 138-0013-8000\n', 'pii_leak'),
        ('Mobile spaced: +86 138 0013 8000\n', 'pii_leak'),
        ('Card 16: 4111-1111-1111-1111\n', 'pii_leak'),
        ('Card 13: 4000000000006\n', 'pii_leak'),
    ],
)
def test_negative_leak_scanner_rejects_secrets_passwords_and_pii(payload: str, expected_check: str):
    violations = checker.scan_text_for_leaks(payload, 'synthetic.md')
    assert any(v.check == expected_check for v in violations), (payload, violations)


def test_leak_scanner_permits_explicit_safe_placeholders_and_hotlines():
    safe_doc = (
        'Email: [DEMO_EMAIL_PLACEHOLDER]\n'
        'Password: [DEMO_PASSWORD_PLACEHOLDER]\n'
        '- **Password**: <待填>\n'
        '| 密码 | REDACTED |\n'
        'Official hotlines: 110, 119, 120, 122, 12301, 12306, 12308, 12356, 12367.\n'
        'Official support: hello@go2china.space / admin@go2china.space.\n'
    )
    assert checker.scan_text_for_leaks(safe_doc, 'safe.md') == []
