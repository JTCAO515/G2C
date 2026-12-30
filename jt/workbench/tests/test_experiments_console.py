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
    """Verify self-contained jt/workbench mirrors stay a strict 1:1 superset of backend/cj_api/commerce SSOT."""
    from cj_api.commerce import ranking, trip_pass
    from cj_api.commerce.affiliate import links

    assert FORBIDDEN_REVENUE_FIELDS >= ranking.FORBIDDEN_REVENUE_FIELDS
    backend_ids = {r.venue_id for r in links._STATIC_OFFICIAL_ONLY_RULES}
    assert len(backend_ids) >= 30
    assert STATIC_OFFICIAL_ONLY_IDS >= backend_ids
    assert set(IOS_IN_APP_STEERING_TERMS) >= set(trip_pass.IOS_IN_APP_STEERING_TERMS)

    wb_by_id = {v.venue_id: v for v in experiments_console.STATIC_OFFICIAL_ONLY_RULES}
    for rule in links._STATIC_OFFICIAL_ONLY_RULES:
        wb = wb_by_id[rule.venue_id]
        assert set(wb.aliases) >= set(rule.keywords), f"missing keywords for {rule.venue_id}"
        assert set(wb.exact_keywords) >= set(rule.exact_keywords), f"missing exact_keywords for {rule.venue_id}"
        assert wb.official_hosts >= rule.official_hosts, f"missing official_hosts for {rule.venue_id}"
        assert set(wb.official_url_prefixes) >= set(rule.official_url_prefixes), f"missing official_url_prefixes for {rule.venue_id}"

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


def test_r2_p0_nested_hiding_multi_venue_empty_hosts_audio_urls_and_expanded_affiliates():
    venues = load_official_only_venues()

    # 1. Nested dict hiding partner_links / cta_url on official venue -> 422!
    for idx, nested_param in enumerate((
        {"headline_key": {"partner_links": True}},
        {"headline_key": {"partner_links": "true"}},
        {"headline_key": {"partner_links": 1}},
        {"headline_key": {"cta_url": "https://evil-ota.example/palace"}},
    )):
        bad = _valid_proposal(
            experiment_key=f"exp_nested_off_{idx}",
            target_venues=["beijing.palace-museum"],
            variants=[
                {"key": "control", "weight_bps": 5000, "params": {"headline_key": "v1"}},
                {"key": "treat", "weight_bps": 5000, "params": nested_param},
            ],
        )
        with pytest.raises(ExperimentComplianceError) as exc:
            validate_experiment_proposal(json.dumps(bad, ensure_ascii=False), official_venues=venues)
        assert exc.value.rule_code == "official_only_affiliate_blocked"

    # Benign nested dict (non-scalar param) rejected cleanly with 400!
    non_scalar = _valid_proposal(
        experiment_key="exp_non_scalar",
        variants=[
            {"key": "control", "weight_bps": 5000, "params": {"headline_key": "v1"}},
            {"key": "treat", "weight_bps": 5000, "params": {"headline_key": {"nested": "ok"}}},
        ],
    )
    with pytest.raises(experiments_console.ExperimentError, match="invalid_variant_param_value"):
        validate_experiment_proposal(json.dumps(non_scalar, ensure_ascii=False), official_venues=venues)

    # 2. audio_guide_preview with valid disclaimers BUT external cta_urls -> 422!
    bad_audio_url = _valid_proposal(
        experiment_key="exp_audio_ext_url",
        surface="audio_guide_preview",
        target_venues=["beijing.palace-museum"],
        variants=[
            {
                "key": "control", "weight_bps": 5000,
                "params": {"preview_seconds": 30, "ticket_included": False, "partner_links": False, "official_ticket_disclaimer": True},
            },
            {
                "key": "treat", "weight_bps": 5000,
                "params": {"preview_seconds": 60, "ticket_included": False, "partner_links": False, "official_ticket_disclaimer": True},
                "cta_urls": ["https://third-party-tickets.example/palace"],
            },
        ],
    )
    with pytest.raises(ExperimentComplianceError) as exc:
        validate_experiment_proposal(json.dumps(bad_audio_url, ensure_ascii=False), official_venues=venues)
    assert exc.value.rule_code == "official_only_affiliate_blocked"

    # 3. Empty official_hosts venues (Potala Palace, Mao Mausoleum, Suzhou Museum Main): fail-closed on non-prefix,
    #    scheme-less, HTTP, or credentialed URLs; allow exact official_url_prefixes!
    for idx, bad_url in enumerate((
        "https://third-party.example/potala",
        "https://wlt.xizang.gov.cn/unrelated-path",
        "evil-ota.example/potala",
        "//evil-ota.example/potala",
        "http://wlt.xizang.gov.cn/xccx/lytg/202609/t20260907_557022.html",
    )):
        bad_potala = _valid_proposal(
            experiment_key=f"exp_potala_bad_{idx}",
            surface="trip_readiness_ux",
            target_venues=["shanghai.normal-park", "lhasa.potala-palace"],
            variants=[
                {"key": "control", "weight_bps": 5000, "params": {}},
                {"key": "treat", "weight_bps": 5000, "params": {"cta_url": bad_url}},
            ],
        )
        with pytest.raises(ExperimentComplianceError) as exc:
            validate_experiment_proposal(json.dumps(bad_potala, ensure_ascii=False), official_venues=venues)
        assert exc.value.rule_code == "official_only_affiliate_blocked", bad_url

    # Credentialed URL is blocked BOTH by PII wall ('@') AND directly by _is_allowed_official_url!
    cred_url = "https://user:pass@wlt.xizang.gov.cn/xccx/lytg/202609/t20260907_557022.html"
    assert not experiments_console._is_allowed_official_url(cred_url, (venues["lhasa.potala-palace"],))
    cred_potala = _valid_proposal(
        experiment_key="exp_potala_cred",
        surface="trip_readiness_ux",
        target_venues=["lhasa.potala-palace"],
        variants=[
            {"key": "control", "weight_bps": 5000, "params": {}},
            {"key": "treat", "weight_bps": 5000, "params": {"cta_url": cred_url}},
        ],
    )
    with pytest.raises(experiments_console.ExperimentError, match="pii_forbidden"):
        validate_experiment_proposal(json.dumps(cred_potala, ensure_ascii=False), official_venues=venues)

    good_potala = _valid_proposal(
        experiment_key="exp_potala_official_prefix",
        surface="trip_readiness_ux",
        target_venues=["lhasa.potala-palace"],
        variants=[
            {"key": "control", "weight_bps": 5000, "params": {}},
            {
                "key": "treat", "weight_bps": 5000,
                "params": {"cta_url": "https://wlt.xizang.gov.cn/xccx/lytg/202609/t20260907_557022.html"},
            },
        ],
    )
    assert validate_experiment_proposal(json.dumps(good_potala), official_venues=venues).experiment_key == "exp_potala_official_prefix"

    # 4. Expanded affiliate markers (separator-folded & in keys), Russian 8-locale & exact_keywords venues -> 422!
    for idx, (v_ref, marker) in enumerate((
        ("beijing.palace-museum", "getyourguide"),
        ("beijing.palace-museum", "g-e-t-y-o-u-r-g-u-i-d-e"),
        ("beijing.palace-museum", "kkday"),
        ("beijing.palace-museum", "tiqets"),
        ("beijing.palace-museum", "booking.com"),
        ("beijing.palace-museum", "agoda"),
        ("beijing.palace-museum", "expedia"),
        ("музей провинции чжэцзян", "klook"),
        ("Suzhou Museum", "viator"),
        ("National Museum", "k-l-o-o-k"),
    )):
        bad_aff = _valid_proposal(
            experiment_key=f"exp_aff_{idx}",
            target_venues=[v_ref],
            hypothesis=f"Try {marker} booking flow",
        )
        with pytest.raises(ExperimentComplianceError) as exc:
            validate_experiment_proposal(json.dumps(bad_aff, ensure_ascii=False), official_venues=venues)
        assert exc.value.rule_code == "official_only_affiliate_blocked", (v_ref, marker)

    # 5. Benign identifiers (`trip_completion_rate`, `card_margin_compact`) MUST NOT false-positive!
    benign_ui = _valid_proposal(
        experiment_key="exp_benign_ui_margin",
        surface="audio_guide_preview",
        target_venues=["beijing.palace-museum"],
        metrics={"primary": "trip_completion_rate", "guardrails": ["official_free_channel_click_share"]},
        variants=[
            {
                "key": "control", "weight_bps": 5000,
                "params": {
                    "map_card_style": "card_margin_compact",
                    "ticket_included": False, "partner_links": False, "official_ticket_disclaimer": True,
                },
            },
            {
                "key": "treat", "weight_bps": 5000,
                "params": {
                    "map_card_style": "card_margin_relaxed",
                    "ticket_included": False, "partner_links": False, "official_ticket_disclaimer": True,
                },
            },
        ],
    )
    assert validate_experiment_proposal(json.dumps(benign_ui), official_venues=venues).experiment_key == "exp_benign_ui_margin"


def test_r2_p0_p0_emergency_free_recursive_ios_steering_keys_and_pii_beyond_2048():
    # 1. p0_emergency_free != True anywhere in tree (false / 0 / "false" / None / nested) -> 422!
    for idx, bad_val in enumerate((False, 0, "false", None)):
        bad_nt = _valid_proposal(
            experiment_key=f"exp_p0_nt_{idx}",
            surface="notification_timing",
            variants=[
                {"key": "control", "weight_bps": 5000, "params": {"lead_hours": 24, "p0_emergency_free": True}},
                {"key": "treat", "weight_bps": 5000, "params": {"lead_hours": 12, "p0_emergency_free": bad_val}},
            ],
        )
        with pytest.raises(ExperimentComplianceError) as exc:
            validate_experiment_proposal(json.dumps(bad_nt))
        assert exc.value.rule_code == "p0_emergency_redline"

        bad_nested = _valid_proposal(
            experiment_key=f"exp_p0_nest_{idx}",
            surface="onboarding_copy",
            variants=[
                {"key": "control", "weight_bps": 5000, "params": {"headline_key": "v1"}},
                {"key": "treat", "weight_bps": 5000, "params": {"headline_key": {"p0EmergencyFree": bad_val}}},
            ],
        )
        with pytest.raises(ExperimentComplianceError) as exc:
            validate_experiment_proposal(json.dumps(bad_nested))
        assert exc.value.rule_code == "p0_emergency_redline"

    # 2. Apple 3.1.1 iOS steering hidden inside JSON keys -> 422!
    for bad_key in ("buyOnWeb", "avoid_apple_iap", "go2china_space_checkout"):
        bad_ios_k = _valid_proposal(
            experiment_key="exp_ios_key",
            platform="ios_native",
            variants=[
                {"key": "control", "weight_bps": 5000, "params": {"headline_key": "v1"}},
                {"key": "treat", "weight_bps": 5000, "params": {"headline_key": {bad_key: True}}},
            ],
        )
        with pytest.raises(ExperimentComplianceError) as exc:
            validate_experiment_proposal(json.dumps(bad_ios_k))
        assert exc.value.rule_code == "ios_iap_steering_blocked", bad_key

    # 3. PII beyond 2048 characters MUST still be caught (no truncation bypass)!
    for pii_tail in ("E12345678", "13812345678"):
        long_val = ("x" * 2300) + " " + pii_tail
        bad_long = _valid_proposal(
            experiment_key="exp_long_pii",
            variants=[
                {"key": "control", "weight_bps": 5000, "params": {"headline_key": "v1"}},
                {"key": "treat", "weight_bps": 5000, "params": {"headline_key": long_val}},
            ],
        )
        with pytest.raises(experiments_console.ExperimentError, match="pii_forbidden"):
            validate_experiment_proposal(json.dumps(bad_long))

    # 4. Metrics source_label PII (passport token / mobile phone matching SOURCE_LABEL_RE) rejected!
    for bad_src in ("e12345678", "13812345678"):
        raw = json.dumps({
            "rows": [{
                "variant_key": "control",
                "day": "2027-01-06",
                "exposures": 100,
                "primary_conversions": 10,
                "source_label": bad_src,
            }]
        })
        with pytest.raises(experiments_console.ExperimentError, match="pii_forbidden:source_label"):
            experiments_console.validate_experiment_metrics_batch(
                raw, exp_id="a" * 32, allowed_variants=frozenset(("control",)),
            )


def test_r2_p1_case_folded_four_eyes_and_kill_fail_closed_when_unconfigured():
    store = MemoryStore()
    auth = Auth(store, clock=lambda: NOW, monotonic=lambda: NOW)
    exp_store = ExperimentsStore()
    store.save_account(Account("ops1", Role.OPS))
    store.save_account(Account("OPS1", Role.OPS))
    store.save_account(Account("ops2", Role.OPS))

    rec = exp_store.propose(auth, "ops1", Role.OPS, raw_payload=json.dumps(_valid_proposal()), reason="test")
    # Case-folded self-review MUST be blocked (AccessDenied)!
    with pytest.raises(experiments_console.AccessDenied):
        exp_store.decide(auth, "OPS1", Role.OPS, rec.exp_id, "approve", "case bypass")

    # Approve by ops2, put into running state, then attempt kill with client=None -> MUST fail-closed (503)!
    approved = exp_store.decide(auth, "ops2", Role.OPS, rec.exp_id, "approve", "ok")
    running = experiments_console.replace(approved, state="running", activated_by="ops2", activated_at=NOW + 1)
    exp_store._experiments[rec.exp_id] = running

    with pytest.raises(experiments_console.ExperimentsUnavailable, match="experiments_delivery_unconfigured"):
        exp_store.kill(auth, "ops2", Role.OPS, rec.exp_id, confirm="1", reason="abort", client=None)
    # State MUST remain 'running' and unavailable/denied audit MUST be persisted!
    assert exp_store.get(rec.exp_id).state == "running"
    assert any(a.action == "kill" and a.outcome == "unavailable" for a in exp_store.recent_audit())
    assert any(ev.action is AuditAction.EXPERIMENT_KILL and ev.result is AuditResult.DENIED for ev in store.audit_events())
