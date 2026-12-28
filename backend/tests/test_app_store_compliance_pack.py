"""Automated App Store review compliance & bidirectional drift gate tests (Issue #3649).

Discovered automatically by `scripts/test.py` (`backend/tests`). Verifies both live repository
compliance and fail-closed rejection on synthetic compliance drift or secret/PII leakage.
"""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import plistlib
import shutil
import sys

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT_PATH = ROOT / 'scripts/check_app_store_compliance.py'


def _load_checker():
    spec = importlib.util.spec_from_file_location('check_app_store_compliance', SCRIPT_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


checker = _load_checker()


def test_live_privacy_manifest_and_nutrition_labels_bidirectional_parity():
    violations = checker.check_privacy_manifest_and_nutrition_alignment(ROOT)
    assert violations == [], violations


def test_live_storage_registry_and_cleanup_coverage_including_0081_and_v4():
    violations = checker.check_storage_registry_and_cleanup_coverage(ROOT)
    assert violations == [], violations


def test_live_symbols_zero_dead_links_and_bilingual_review_notes():
    violations = checker.check_symbols_links_and_review_notes(ROOT)
    assert violations == [], violations


def test_live_compliance_and_privacy_docs_have_zero_secret_or_pii_leaks():
    violations = checker.check_no_secret_or_pii_leaks(ROOT)
    assert violations == [], violations


def test_full_compliance_cli_entrypoint_passes():
    assert checker.main() == 0


def _clone_minimal_tree(tmp_path: Path, rel_paths: tuple[str, ...]) -> Path:
    for rel in rel_paths:
        src = ROOT / rel
        dst = tmp_path / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
    return tmp_path


def test_negative_drift_detects_missing_or_extra_privacy_manifest_type(tmp_path: Path):
    base = _clone_minimal_tree(tmp_path, (
        checker.PRIVACY_MANIFEST_REL,
        checker.COMPLIANCE_PACK_REL,
        checker.PRIVACY_POLICY_REL,
        checker.APP_FLAGS_REL,
    ))
    manifest_file = base / checker.PRIVACY_MANIFEST_REL
    manifest = plistlib.loads(manifest_file.read_bytes())

    # 1. Remove one collected data type from plist -> §1.2 has extra ghost entry.
    removed = manifest['NSPrivacyCollectedDataTypes'].pop()
    manifest_file.write_bytes(plistlib.dumps(manifest))
    violations = checker.check_privacy_manifest_and_nutrition_alignment(base)
    assert any(
        v.check == 'nutrition_bidirectional' and removed['NSPrivacyCollectedDataType'] in v.message
        for v in violations
    ), violations

    # 2. Flip NSPrivacyTracking to true -> must fail closed.
    manifest['NSPrivacyCollectedDataTypes'].append(removed)
    manifest['NSPrivacyTracking'] = True
    manifest_file.write_bytes(plistlib.dumps(manifest))
    violations = checker.check_privacy_manifest_and_nutrition_alignment(base)
    assert any('NSPrivacyTracking must be false' in v.message for v in violations), violations

    # 3. Restore plist, remove a row from §1.2 doc -> must fail reverse-direction check.
    manifest['NSPrivacyTracking'] = False
    manifest_file.write_bytes(plistlib.dumps(manifest))
    pack_file = base / checker.COMPLIANCE_PACK_REL
    pack_file.write_text(
        pack_file.read_text(encoding='utf-8').replace('`NSPrivacyCollectedDataTypeCoarseLocation`', '`REDACTED_ROW`', 1),
        encoding='utf-8',
    )
    violations = checker.check_privacy_manifest_and_nutrition_alignment(base)
    assert any(
        v.check == 'nutrition_bidirectional' and 'NSPrivacyCollectedDataTypeCoarseLocation' in v.message
        for v in violations
    ), violations


def test_negative_drift_detects_dead_repo_link(tmp_path: Path):
    base = _clone_minimal_tree(tmp_path, (
        checker.COMPLIANCE_PACK_REL,
        checker.ON_DEVICE_CLEANUP_REL,
        'ios/Modules/CJShell/Sources/CJLioUser/Compliance/LioAIContentReport.swift',
        'ios/Modules/CJShell/Sources/CJLioUser/Compliance/LioAIContentReportSheet.swift',
        'ios/Modules/CJShell/Sources/CJLioUser/LioAnswerFooter.swift',
        'ios/Modules/CJShell/Sources/CJLioUser/FocusV4/LioV4PureShowCardView.swift',
        'ios/Modules/CJShell/Sources/CJLioUser/FocusV4/LioV4OfflineEmergencyCardView.swift',
        'ios/Modules/CJMessageClient/Sources/CJMessageHTTP/LioV4/LioV4DecisionAndMenuStores.swift',
        'backend/cj_api/lio_safety_first.py',
        'backend/cj_api/lio_safety_gate.py',
        'backend/auth/cj_auth/apple_revocation.py',
        'backend/auth/cj_auth/directmail.py',
        'backend/auth/cj_auth/verification_email_templates.py',
    ))
    pack = base / checker.COMPLIANCE_PACK_REL
    pack.write_text(
        pack.read_text(encoding='utf-8') + '\nBroken ref: `backend/cj_api/does_not_exist_3649.py`\n',
        encoding='utf-8',
    )
    violations = checker.check_symbols_links_and_review_notes(base)
    assert any(
        v.check == 'dead_links' and 'backend/cj_api/does_not_exist_3649.py' in v.message
        for v in violations
    ), violations


def test_negative_drift_detects_uncovered_storage_registry_table(tmp_path: Path):
    base = _clone_minimal_tree(tmp_path, (
        checker.STORAGE_REGISTRY_REL,
        checker.COMPLIANCE_PACK_REL,
        'deploy/hk/configuration.py',
        'backend/cj_api/account_cleanup_routes.py',
        'backend/cj_api/local_cleanup.py',
        'backend/cleanup/cj_cleanup/account_hooks.py',
        'backend/cleanup/cj_cleanup/metadata_hook.py',
        'backend/memory_withdrawal/cj_memory_withdrawal/account_cleanup.py',
        'backend/auth/cj_auth/signin_cleanup.py',
        'backend/feedback/cj_feedback/lifecycle.py',
        'backend/service_request/cj_service_request/lifecycle.py',
        'backend/message/cj_message/service_session_cleanup.py',
        'backend/memory_jobs/cj_memory_jobs/cleanup.py',
        'backend/cj_api/commerce/orders/cleanup.py',
        'backend/migrations/0083_v4_focus_provenance_cleanup.sql',
    ))
    # Copy migration SQL files needed for cascade verification and cleanup registry module.
    shutil.copytree(ROOT / 'backend/cleanup', base / 'backend/cleanup', dirs_exist_ok=True)
    shutil.copytree(ROOT / 'backend/strict_json', base / 'backend/strict_json', dirs_exist_ok=True)
    for sql_file in (ROOT / 'backend/migrations').glob('*.sql'):
        shutil.copy2(sql_file, base / 'backend/migrations' / sql_file.name)

    reg_file = base / checker.STORAGE_REGISTRY_REL
    reg_doc = checker._load_json_no_duplicates(reg_file.read_bytes())
    business = next(s for s in reg_doc['stores'] if s['id'] == 'business')
    msg_store = next(o for o in business['objects'] if o['id'] == 'message')
    msg_store['objects'].append('cj_untracked_orphan_table')
    reg_file.write_text(json.dumps(reg_doc, indent=2), encoding='utf-8')

    violations = checker.check_storage_registry_and_cleanup_coverage(base)
    assert any(
        v.check == 'table_cleanup_coverage' and 'cj_untracked_orphan_table' in v.message
        for v in violations
    ), violations


@pytest.mark.parametrize(
    ('payload', 'expected_check'),
    [
        ('Password: MyRealPassword123!\n', 'secret_leak'),
        ('Key: sk-proj-abc1234567890xyz\n', 'secret_leak'),
        ('Aliyun: LTAI5tAbCdEfGhIjKlMn\n', 'secret_leak'),
        ('-----BEGIN EC PRIVATE KEY-----\n', 'secret_leak'),
        ('Contact real user alice.reviewer@gmail.com\n', 'pii_leak'),
        ('Mobile: 13800138000\n', 'pii_leak'),
        ('Card: 4111-1111-1111-1111\n', 'pii_leak'),
    ],
)
def test_negative_leak_scanner_rejects_secrets_passwords_and_pii(payload: str, expected_check: str):
    violations = checker.scan_text_for_leaks(payload, 'synthetic.md')
    assert any(v.check == expected_check for v in violations), (payload, violations)
