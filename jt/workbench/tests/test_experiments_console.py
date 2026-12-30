"""Comprehensive tests for `/admin/experiments` ADR-0018 Commission-Isolated A/B Experiments Console (jtadmin 3.0 Refs #2969)."""
from __future__ import annotations

import base64
from datetime import datetime
import hashlib
import json
from pathlib import Path
import re
import socket
import tempfile
import threading
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from jt.workbench import experiments_console
from jt.workbench.app import SESSION_COOKIE, create_app
from jt.workbench.auth import Auth
from jt.workbench.experiments_console import (
    ExperimentComplianceError,
    ExperimentsClient,
    ExperimentsStore,
    FORBIDDEN_REVENUE_FIELDS,
    IOS_IN_APP_STEERING_TERMS,
    STATIC_OFFICIAL_ONLY_IDS,
    load_official_only_venues,
    validate_experiment_proposal,
)
from jt.workbench.rbac import EXPERIMENT_READ_ROLES
from jt.workbench.security import new_token, token_digest
from jt.workbench.store import Account, AuditAction, AuditResult, MemoryStore, Role, Session


ORIGIN = "https://127.0.0.1:8443"
NOW = int(datetime(2026, 12, 30, 14, 0, tzinfo=ZoneInfo("Asia/Shanghai")).timestamp())


def _setup_app(*, client: ExperimentsClient | None = None):
    store = MemoryStore()
    auth = Auth(store, clock=lambda: NOW, monotonic=lambda: NOW)
    exp_store = ExperimentsStore()
    app = create_app(auth, experiments_client=client, experiments_store=exp_store, demo_routes=False)
    clients: dict[str, tuple[TestClient, str]] = {}
    for name, role in (
        ("admin1", Role.ADMIN),
        ("admin2", Role.ADMIN),
        ("ops1", Role.OPS),
        ("ops2", Role.OPS),
        ("content1", Role.CONTENT),
        ("support1", Role.SUPPORT),
        ("auditor1", Role.AUDITOR),
    ):
        store.save_account(Account(name, role))
        tok, csrf = new_token(), new_token()
        store.save_session(token_digest(tok), Session(name, role, csrf, NOW + 7200, NOW + 900))
        tc = TestClient(app, base_url=ORIGIN, headers={"Origin": ORIGIN}, follow_redirects=False)
        tc.cookies.set(SESSION_COOKIE, tok)
        clients[name] = (tc, csrf)
    return app, store, exp_store, clients


def _valid_proposal(**overrides) -> dict:
    doc = {
        "schema_version": "g2c-experiment-proposal.1",
        "experiment_key": "exp_2027q1_onboarding_copy",
        "title": "新手引导标题文案对比",
        "surface": "onboarding_copy",
        "platform": "ios_native",
        "hypothesis": "更清晰的离线能力说明可提升引导完成率且不影响官方免费渠道。",
        "bucket_unit": "hmac_account_bucket",
        "traffic_bps": 2000,
        "start_date": "2027-01-05",
        "end_date": "2027-01-26",
        "compliance_declarations": {
            "neutrality_invariant": "zero_commission_bias",
            "official_free_priority": True,
            "p0_emergency_free": True,
            "partner_links_on_official_venues": False,
            "uses_commission_features": False,
        },
        "metrics": {
            "primary": "onboarding_completion_rate",
            "guardrails": ["p0_emergency_access_latency_ms", "official_free_channel_click_share"],
        },
        "target_venues": [],
        "variants": [
            {"key": "control", "weight_bps": 5000, "params": {"headline_key": "onboard.v1"}},
            {"key": "treat_offline", "weight_bps": 5000, "params": {"headline_key": "onboard.offline_v2"}},
        ],
    }
    doc.update(overrides)
    return doc


def _assert_strict_csp(res) -> None:
    csp = res.headers["content-security-policy"]
    assert "default-src 'none'" in csp
    assert "'unsafe-inline'" not in csp
    assert "<script" not in res.text.lower()
    assert re.search(r"\sstyle\s*=", res.text, re.IGNORECASE) is None
    m = re.search(r"<style>(.*?)</style>", res.text, re.DOTALL)
    assert m is not None
    expected = base64.b64encode(hashlib.sha256(m.group(1).encode("utf-8")).digest()).decode()
    assert f"style-src 'sha256-{expected}'" in csp


def test_cross_module_consistency_with_backend_commerce_adr0018_constants():
    """Verify self-contained jt/workbench mirrors stay a strict superset of backend/cj_api/commerce SSOT."""
    from cj_api.commerce import ranking, trip_pass
    from cj_api.commerce.affiliate import links

    assert FORBIDDEN_REVENUE_FIELDS >= ranking.FORBIDDEN_REVENUE_FIELDS
    backend_ids = {r.venue_id for r in links._STATIC_OFFICIAL_ONLY_RULES}
    assert len(backend_ids) >= 30
    assert STATIC_OFFICIAL_ONLY_IDS >= backend_ids
    assert set(IOS_IN_APP_STEERING_TERMS) >= set(trip_pass.IOS_IN_APP_STEERING_TERMS)
    live_venues = load_official_only_venues()
    assert len(live_venues) >= 30
    assert backend_ids <= set(live_venues)


def test_adversarial_commission_bypass_attempts_blocked_422_and_audited():
    app, store, exp_store, clients = _setup_app()
    try:
        admin1, csrf = clients["admin1"]
        bypass_cases = [
            # 1. camelCase commissionRate
            _valid_proposal(
                experiment_key="exp_bad_camel",
                surface="neutral_ranking_tiebreak",
                variants=[
                    {"key": "control", "weight_bps": 5000, "params": {}},
                    {"key": "treat", "weight_bps": 5000, "ranking_weights": {"commissionRate": 40}},
                ],
            ),
            # 2. Nested JSON marginBps
            _valid_proposal(
                experiment_key="exp_bad_nested",
                variants=[
                    {"key": "control", "weight_bps": 5000, "params": {"headline_key": "a"}},
                    {"key": "treat", "weight_bps": 5000, "params": {"headline_key": {"nested": {"marginBps": 200}}}},
                ],
            ),
            # 3. Zero-width invisible char bypass
            _valid_proposal(
                experiment_key="exp_bad_zw",
                surface="neutral_ranking_tiebreak",
                variants=[
                    {"key": "control", "weight_bps": 5000, "params": {}},
                    {"key": "treat", "weight_bps": 5000, "ranking_weights": {"comm\u200bission_bps": 50}},
                ],
            ),
            # 4. Full-width NFKC bypass
            _valid_proposal(
                experiment_key="exp_bad_fw",
                surface="neutral_ranking_tiebreak",
                variants=[
                    {"key": "control", "weight_bps": 5000, "params": {}},
                    {"key": "treat", "weight_bps": 5000, "ranking_weights": {"ｃｏｍｍｉｓｓｉｏｎ＿ｂｐｓ": 50}},
                ],
            ),
            # 5. Chinese synonym bypass (返佣排序 / 合作加权)
            _valid_proposal(
                experiment_key="exp_bad_cn1",
                hypothesis="通过返佣排序提高收入",
            ),
            _valid_proposal(
                experiment_key="exp_bad_cn2",
                title="合作加权实验",
            ),
            # 6. Non-allowlist ranking feature
            _valid_proposal(
                experiment_key="exp_bad_rank_unknown",
                surface="neutral_ranking_tiebreak",
                variants=[
                    {"key": "control", "weight_bps": 5000, "params": {}},
                    {"key": "treat", "weight_bps": 5000, "ranking_weights": {"secret_score": 10}},
                ],
            ),
        ]
        for bad in bypass_cases:
            res = admin1.post(
                experiments_console.PROPOSE_PATH,
                data={"payload": json.dumps(bad, ensure_ascii=False), "reason": "adversarial", "csrf": csrf},
            )
            assert res.status_code == 422, bad["experiment_key"]

        # Zero rows persisted; every single block recorded in both global and local audits!
        assert exp_store.list_experiments() == ()
        blocked_global = [ev for ev in store.audit_events() if ev.action is AuditAction.EXPERIMENT_GUARD_BLOCKED]
        assert len(blocked_global) == len(bypass_cases)
        assert len(exp_store.recent_audit(guard_blocked_only=True)) == len(bypass_cases)
    finally:
        for tc, _ in clients.values():
            tc.close()


def test_official_only_venues_affiliate_blocked_and_audio_guide_preview_allowed():
    venues = load_official_only_venues()
    adversarial_targets = (
        "beijing.palace-museum",
        "故宫博物院",
        "紫禁城",
        "Forbidden City",
        "Cité Interdite",
        "陝西歷史博物館",
        "三星堆博物馆",
        "https://ticket.dpm.org.cn/",
    )
    for idx, venue_ref in enumerate(adversarial_targets):
        bad = _valid_proposal(
            experiment_key=f"exp_bad_venue_{idx}",
            surface="trip_readiness_ux",
            target_venues=[venue_ref],
            variants=[
                {"key": "control", "weight_bps": 5000, "params": {}},
                {"key": "treat", "weight_bps": 5000, "params": {"partner_links": True, "cta_url": "https://tp.media/r?marker=123"}},
            ],
        )
        with pytest.raises(ExperimentComplianceError) as exc:
            validate_experiment_proposal(json.dumps(bad, ensure_ascii=False), official_venues=venues)
        assert exc.value.rule_code == "official_only_affiliate_blocked", venue_ref

    # Legal audio_guide_preview on Palace Museum with strict disclaimers MUST pass!
    legal_audio = _valid_proposal(
        experiment_key="exp_palace_audio_preview",
        surface="audio_guide_preview",
        target_venues=["故宫博物院"],
        variants=[
            {
                "key": "control",
                "weight_bps": 5000,
                "params": {
                    "preview_seconds": 30,
                    "ticket_included": False,
                    "partner_links": False,
                    "official_ticket_disclaimer": True,
                },
            },
            {
                "key": "treat_60s",
                "weight_bps": 5000,
                "params": {
                    "preview_seconds": 60,
                    "ticket_included": False,
                    "partner_links": False,
                    "official_ticket_disclaimer": True,
                },
            },
        ],
    )
    validated = validate_experiment_proposal(json.dumps(legal_audio, ensure_ascii=False), official_venues=venues)
    assert validated.experiment_key == "exp_palace_audio_preview"

    # Missing official_ticket_disclaimer on Palace Museum audio_guide_preview -> blocked!
    bad_audio = _valid_proposal(
        experiment_key="exp_palace_audio_bad",
        surface="audio_guide_preview",
        target_venues=["故宫博物院"],
        variants=[
            {"key": "control", "weight_bps": 5000, "params": {"preview_seconds": 30, "ticket_included": False, "partner_links": False, "official_ticket_disclaimer": False}},
            {"key": "treat", "weight_bps": 5000, "params": {"preview_seconds": 60, "ticket_included": False, "partner_links": False, "official_ticket_disclaimer": False}},
        ],
    )
    with pytest.raises(ExperimentComplianceError):
        validate_experiment_proposal(json.dumps(bad_audio, ensure_ascii=False), official_venues=venues)


def test_apple_311_medical_p0_and_pii_adversarial_blocks():
    # Apple 3.1.1 iOS steering blocked
    for term in ("https://go2china.space/checkout", "网页购买更便宜", "buy_on_web"):
        bad_ios = _valid_proposal(
            experiment_key="exp_bad_ios",
            platform="ios_native",
            hypothesis=f"Test {term}",
        )
        with pytest.raises(ExperimentComplianceError) as exc:
            validate_experiment_proposal(json.dumps(bad_ios, ensure_ascii=False))
        assert exc.value.rule_code == "ios_iap_steering_blocked"

    # P0 emergency redline blocked
    bad_p0 = _valid_proposal(
        experiment_key="exp_bad_p0",
        compliance_declarations={
            "neutrality_invariant": "zero_commission_bias",
            "official_free_priority": True,
            "p0_emergency_free": False,
            "partner_links_on_official_venues": False,
            "uses_commission_features": False,
        },
    )
    with pytest.raises(ExperimentComplianceError):
        validate_experiment_proposal(json.dumps(bad_p0, ensure_ascii=False))

    # Medical redline blocked
    bad_med = _valid_proposal(experiment_key="exp_bad_med", hypothesis="Test rx_recommend flow")
    with pytest.raises(ExperimentComplianceError):
        validate_experiment_proposal(json.dumps(bad_med, ensure_ascii=False))

    # PII (email / passport) rejected as 400 ExperimentError
    for pii_text in ("Contact alice@example.org", "Passport E12345678"):
        bad_pii = _valid_proposal(experiment_key="exp_bad_pii", hypothesis=pii_text)
        with pytest.raises(experiments_console.ExperimentError, match="pii_forbidden"):
            validate_experiment_proposal(json.dumps(bad_pii, ensure_ascii=False))


def test_four_eyes_admin_escalation_fail_closed_activate_kill_and_metrics():
    app, store, exp_store, clients = _setup_app(client=None)
    anon = TestClient(app, base_url=ORIGIN, follow_redirects=False)
    try:
        # Auth-before-path-ID-format check
        assert anon.get(f"{experiments_console.PATH}/not-valid-hex").status_code == 401
        assert clients["support1"][0].get(experiments_console.PATH).status_code == 403
        assert clients["content1"][0].get(experiments_console.PATH).status_code == 200
        assert clients["auditor1"][0].get(experiments_console.SUMMARY_JSON_PATH).status_code == 200

        ops1, csrf_o1 = clients["ops1"]
        ops2, csrf_o2 = clients["ops2"]
        admin1, csrf_a1 = clients["admin1"]
        admin2, csrf_a2 = clients["admin2"]

        # 1. OPS1 proposes paywall_presentation (requires ADMIN final approval!)
        paywall = _valid_proposal(
            experiment_key="exp_paywall_anchor",
            surface="paywall_presentation",
            variants=[
                {"key": "control", "weight_bps": 5000, "params": {"highlight_sku": "pass_explorer_14d"}},
                {"key": "treat", "weight_bps": 5000, "params": {"highlight_sku": "pass_explorer_14d", "anchor_copy_key": "no_autorenew"}},
            ],
        )
        r_prop = ops1.post(
            experiments_console.PROPOSE_PATH,
            data={"payload": json.dumps(paywall), "reason": "anchor test", "csrf": csrf_o1},
        )
        assert r_prop.status_code == 303
        exp_id = r_prop.headers["location"].rsplit("/", 1)[-1]

        # Self-approval by OPS1 -> 403
        assert ops1.post(
            f"{experiments_console.PATH}/{exp_id}/decide",
            data={"decision": "approve", "review_note": "self", "csrf": csrf_o1},
        ).status_code == 403
        # OPS2 tries to approve paywall_presentation -> 403 (must be ADMIN!)
        assert ops2.post(
            f"{experiments_console.PATH}/{exp_id}/decide",
            data={"decision": "approve", "review_note": "ops try", "csrf": csrf_o2},
        ).status_code == 403
        # ADMIN1 approves -> 303 approved
        assert admin1.post(
            f"{experiments_console.PATH}/{exp_id}/decide",
            data={"decision": "approve", "review_note": "admin approved", "csrf": csrf_a1},
        ).status_code == 303
        assert exp_store.get(exp_id).state == "approved"

        # Activate without delivery socket -> 503 fail-closed!
        assert admin1.post(
            f"{experiments_console.PATH}/{exp_id}/activate",
            data={"reason": "launch", "csrf": csrf_a1},
        ).status_code == 503
        assert exp_store.get(exp_id).state == "approved"

        # Import metrics (<100 exposures -> shows 样本不足)
        m_small = json.dumps({
            "rows": [{
                "variant_key": "control",
                "day": "2027-01-06",
                "exposures": 40,
                "primary_conversions": 5,
                "source_label": "telemetry-daily",
            }]
        })
        assert ops1.post(
            f"{experiments_console.PATH}/{exp_id}/metrics/import",
            data={"payload": m_small, "csrf": csrf_o1},
        ).status_code == 303
        det = admin1.get(f"{experiments_console.PATH}/{exp_id}")
        assert det.status_code == 200
        _assert_strict_csp(det)
        assert "样本不足" in det.text
    finally:
        anon.close()
        for tc, _ in clients.values():
            tc.close()


def test_live_activate_and_kill_switch_via_unix_socket():
    with tempfile.TemporaryDirectory(prefix="jt-exp-sock-", dir="/tmp") as tmp:
        sock_path = Path(tmp) / "experiments.sock"
        srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        srv.bind(str(sock_path))
        srv.listen(4)

        def _serve_two():
            for _ in range(2):
                conn, _ = srv.accept()
                with conn:
                    req = json.loads(conn.recv(8192).decode("utf-8"))
                    if req["op"] == "activate":
                        resp = {"outcome": "ok", "readback_sha256": req["config_sha256"]}
                    else:
                        resp = {"outcome": "ok", "fallback_control_verified": True}
                    conn.sendall((json.dumps(resp) + "\n").encode("utf-8"))

        t = threading.Thread(target=_serve_two, daemon=True)
        t.start()
        app, _store, exp_store, clients = _setup_app(client=ExperimentsClient(sock_path))
        try:
            ops1, csrf_o1 = clients["ops1"]
            ops2, csrf_o2 = clients["ops2"]
            prop = _valid_proposal()
            r_prop = ops1.post(
                experiments_console.PROPOSE_PATH,
                data={"payload": json.dumps(prop), "reason": "copy test", "csrf": csrf_o1},
            )
            assert r_prop.status_code == 303
            exp_id = r_prop.headers["location"].rsplit("/", 1)[-1]
            assert ops2.post(
                f"{experiments_console.PATH}/{exp_id}/decide",
                data={"decision": "approve", "review_note": "lgtm", "csrf": csrf_o2},
            ).status_code == 303
            assert ops2.post(
                f"{experiments_console.PATH}/{exp_id}/activate",
                data={"reason": "go live", "csrf": csrf_o2},
            ).status_code == 303
            assert exp_store.get(exp_id).state == "running"

            # Kill without confirm=1 -> 400
            assert ops1.post(
                f"{experiments_console.PATH}/{exp_id}/kill",
                data={"confirm": "0", "reason": "oops", "csrf": csrf_o1},
            ).status_code == 400
            # Kill with confirm=1 -> 303 killed
            assert ops1.post(
                f"{experiments_console.PATH}/{exp_id}/kill",
                data={"confirm": "1", "reason": "guardrail drop", "csrf": csrf_o1},
            ).status_code == 303
            assert exp_store.get(exp_id).state == "killed"
        finally:
            t.join(timeout=2)
            srv.close()
            for tc, _ in clients.values():
                tc.close()
