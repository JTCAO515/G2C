"""Comprehensive tests for `/admin/knowledge` Knowledge Base Panoramic Console (#2740)."""

from __future__ import annotations

import base64
import hashlib
import json
import re
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from jt.workbench import knowledge_console, pages
from jt.workbench.app import SESSION_COOKIE, create_app
from jt.workbench.auth import Auth
from jt.workbench.rbac import KNOWLEDGE_READ_ROLES
from jt.workbench.security import new_token, token_digest
from jt.workbench.store import Account, AuditAction, MemoryStore, Role, Session


ORIGIN = "https://127.0.0.1:8443"
TODAY = date(2026, 12, 29)
NOW = int(datetime(2026, 12, 29, 12, 0, tzinfo=ZoneInfo("Asia/Shanghai")).timestamp())
WORKBENCH_DIR = Path(__file__).resolve().parents[1]


def _make_clients(app, store: MemoryStore, *, now: int = NOW) -> dict[Role, tuple[TestClient, str]]:
    clients: dict[Role, tuple[TestClient, str]] = {}
    for role in Role:
        username = f"kb-{role.value}"
        store.save_account(Account(username, role))
        tok, csrf = new_token(), new_token()
        store.save_session(token_digest(tok), Session(username, role, csrf, now + 7200, now + 900))
        client = TestClient(app, base_url=ORIGIN, follow_redirects=False)
        client.cookies.set(SESSION_COOKIE, tok)
        clients[role] = (client, csrf)
    return clients


def _assert_strict_csp_and_no_leaks(res) -> None:
    csp = res.headers["content-security-policy"]
    assert "default-src 'none'" in csp
    assert "'unsafe-inline'" not in csp
    assert res.headers["cache-control"] == "no-store"
    match = re.search(r"<style>(.*?)</style>", res.text, re.DOTALL)
    assert match is not None
    expected_hash = base64.b64encode(hashlib.sha256(match.group(1).encode("utf-8")).digest()).decode()
    assert f"style-src 'sha256-{expected_hash}'" in csp
    assert "<script" not in res.text.lower()
    assert re.search(r"\sstyle\s*=", res.text, re.IGNORECASE) is None
    home_user = Path.home().name
    assert home_user not in res.text
    assert ("/" + "Users/") not in res.text
    assert ("file:" + "///") not in res.text


def _build_fixture_corpus(root: Path) -> Path:
    """Create a complete synthetic knowledge tree covering places, i18n, picks, community S3,
    booking rules, domains (+ verified SHA-256 index.v1.json), sourcing, and visitor entries."""
    (root / "places" / "i18n").mkdir(parents=True)
    (root / "places" / "picks").mkdir(parents=True)
    (root / "places" / "community").mkdir(parents=True)
    (root / "attractions").mkdir(parents=True)
    (root / "domains" / "care-and-wellness").mkdir(parents=True)
    (root / "domains" / "custom-future-domain").mkdir(parents=True)
    (root / "sourcing").mkdir(parents=True)
    (root / "visitor" / "entries").mkdir(parents=True)

    # 35 Beijing places to exercise 30-per-page pagination, plus Lio's Pick, official_only, missing coords, unsafe URLs.
    bj_places = []
    for idx in range(1, 36):
        pid = f"pl_bj_spot_{idx:02d}"
        is_first = idx == 1
        is_second = idx == 2
        bj_places.append({
            "id": pid,
            "city": "beijing",
            "category": "attraction" if idx % 2 == 1 else "food",
            "subcategory": "museum" if is_first else "local",
            "name_zh": "故宫博物院" if is_first else f"北京测试点位{idx:02d}",
            "name_en": "The Palace Museum" if is_first else f"Beijing Spot {idx:02d}",
            "aliases_zh": ["紫禁城"] if is_first else [],
            "aliases_en": ["Forbidden City"] if is_first else [],
            "district_zh": "东城区" if is_first else "朝阳区",
            "address_zh": "北京市东城区景山前街4号" if is_first else f"北京市朝阳区测试路{idx}号",
            "address_en": "4 Jingshan Front St, Beijing" if is_first else "",
            "nearest_metro": {"station_zh": "天安门东站", "station_en": "Tiananmen East", "line": "Line 1"},
            "hours_zh": "08:30-17:00",
            "ticket": {
                "booking": "required" if is_first else "not_required",
                "passport_required": True if is_first else None,
                "price_cny": 60 if is_first else None,
                "closed_weekdays": ["monday"] if is_first else [],
                "booking_channel_zh": "故宫博物院官方小程序" if is_first else None,
                "booking_url": "https://ticket.dpm.org.cn/" if is_first else None,
            },
            "official_url": "javascript:alert(1)" if is_second else ("https://www.dpm.org.cn/" if is_first else None),
            "sources": [
                "https://www.dpm.org.cn/Visit.html",
                "javascript:alert('xss')",
                "data:text/html,<script>alert(1)</script>",
                "http://insecure.example.org/page",
                "https://user:secret@cred.example.org/bad",
            ] if is_first else ["https://whlyj.beijing.gov.cn/"],
            "foreigner_signals": {
                "english_signage": True if is_first else None,
                "foreign_cards": True if is_first else None,
                "english_service": True if is_first else None,
                "evidence": ["https://www.dpm.org.cn/en/"] if is_first else [],
            },
            "intro_short_zh": "明清皇家宫殿建筑群 <script>alert(9)</script>" if is_first else f"测试简介 {idx}",
            "intro_short_en": "Imperial palace complex" if is_first else f"Test intro {idx}",
            "intro_long_zh": "中文长简介" if is_first else "",
            "intro_long_en": "Long English intro" if is_first else "",
            "location": None if is_second else {"gcj02": {"lat": 39.9163, "lng": 116.3972}, "coord_source": "official"},
            "lio_pick": is_first,
            "partner_links": False if is_first else True,
            "official_only": True if is_first else False,
            "checked_on": "2026-12-20",
            "confidence": "high",
            "review": {"status": "approved", "note": "官方复核完成"},
        })
    (root / "places" / "beijing.v1.json").write_text(
        json.dumps({"version": "g2c-places.1", "city": "beijing", "places": bj_places}, ensure_ascii=False),
        encoding="utf-8",
    )

    # Dynamic city not hardcoded anywhere (e.g. zhangjiajie + custom future city 'pingyao').
    (root / "places" / "pingyao.v1.json").write_text(
        json.dumps({
            "version": 1,
            "city": "pingyao",
            "city_zh": "平遥",
            "city_en": "Pingyao",
            "places": [{
                "id": "pl_py_ancient_city",
                "city": "pingyao",
                "category": "attraction",
                "name_zh": "平遥古城",
                "name_en": "Ancient City of Pingyao",
                "sources": ["https://whc.unesco.org/en/list/812"],
                "checked_on": "2026-12-28",
                "location": {"gcj02": {"lat": 37.202, "lng": 112.176}},
            }],
        }, ensure_ascii=False),
        encoding="utf-8",
    )

    # Aggregate LioPlaces.v1.json should be excluded from city discovery.
    (root / "places" / "LioPlaces.v1.json").write_text(
        json.dumps({"version": "g2c-places-app.1", "places": [{"id": "should_ignore", "city": "fake"}]}),
        encoding="utf-8",
    )

    # 6 i18n sidecar languages for pl_bj_spot_01 (full 8-lang coverage).
    for lang, label in (
        ("fr", "Cité interdite"),
        ("ja", "故宮博物院（紫禁城）"),
        ("ru", "Запретный город"),
        ("es", "Ciudad Prohibida"),
        ("ko", "자금성"),
        ("de", "Verbotene Stadt"),
    ):
        (root / "places" / "i18n" / f"LioPlacesI18n.{lang}.v1.json").write_text(
            json.dumps({
                "schema": "g2c-places-i18n.1",
                "lang": lang,
                "entries": {
                    "pl_bj_spot_01": {
                        "name": label,
                        "aliases": [f"alias-{lang}"],
                        "intro_short": f"Intro in {lang}",
                        "review_status": "verified",
                    }
                },
            }, ensure_ascii=False),
            encoding="utf-8",
        )

    # Picks overlay marks pl_bj_spot_03 as Lio's Pick.
    (root / "places" / "picks" / "beijing.overlay.v1.json").write_text(
        json.dumps({
            "entries": {
                "pl_bj_spot_03": {"editorial_recommended": True, "editorial_reason": "Picked by editorial team"}
            }
        }),
        encoding="utf-8",
    )

    # S3 community isolated files (both places and bookings archive formats).
    (root / "places" / "community" / "batch1-community-places.v1.json").write_text(
        json.dumps({
            "schema": "g2c-community-places-archive.1",
            "evidence_layer": "unofficial_community_experience_s3",
            "places": [{
                "id": "pl_bj_s3_noodle",
                "city": "beijing",
                "category": "food",
                "name_zh": "胡同私房炸酱面（社区线索）",
                "name_en": "Hutong Noodle Lead",
                "sources": ["https://www.reddit.com/r/chinatravel/comments/demo"],
                "checked_on": "2026-12-28",
                "lio_pick": True,
                "evidence_type": "community_experience",
                "source_tier": "S3",
            }],
        }, ensure_ascii=False),
        encoding="utf-8",
    )
    (root / "places" / "community" / "batch1-community-bookings.v1.json").write_text(
        json.dumps({
            "schema": "g2c-community-bookings-archive.1",
            "evidence_layer": "unofficial_community_experience_s3",
            "entries": [{
                "id": "booking_rules.xiamen.nanputuo-temple",
                "cities": ["xiamen"],
                "subtopic": "temple",
                "title_zh": "厦门南普陀寺社区预约线索",
                "title_en": "Nanputuo Temple Community Booking Lead",
                "summary_zh": "需通过微信小程序提前预约",
                "summary_en": "Reserve via WeChat mini-program",
                "sources": [{"url": "https://example.org/lead", "publisher": "Community", "tier": "S3"}],
                "checked_on": "2026-12-28",
                "expires_on": "2027-02-26",
                "structured_facts": {"partner_links": False, "official_only": True},
            }],
        }, ensure_ascii=False),
        encoding="utf-8",
    )

    # Attraction booking rules: 1 expired, 1 expiring within 14d, 1 fresh.
    (root / "attractions" / "booking-rules.v1.json").write_text(
        json.dumps({
            "version": "attraction-booking-rules.1",
            "review_days": 30,
            "rules": [
                {
                    "id": "beijing.palace-museum",
                    "name": {"zh": "故宫博物院", "en": "The Palace Museum"},
                    "city": {"zh": "北京", "en": "Beijing"},
                    "aliases": ["故宫", "Forbidden City"],
                    "requirement": "required",
                    "window_days": 7,
                    "release_time": "20:00",
                    "passport": "accepted",
                    "closed_weekdays": ["monday"],
                    "open_on_public_holidays": True,
                    "limits": {"zh": ["每人每日限约 1 张"], "en": ["One ticket per ID per day"]},
                    "notes": {"zh": ["仅官方渠道放票"], "en": ["Official channel only"]},
                    "official_channel": {"name": {"zh": "故宫官方购票", "en": "Palace Ticketing"}, "url": "https://ticket.dpm.org.cn/"},
                    "partner_links": False,
                    "sources": ["https://ticket.dpm.org.cn/", "javascript:alert(2)"],
                    "checked_on": "2026-11-20",  # +30d = 2026-12-20 -> expired on 2026-12-29
                },
                {
                    "id": "xian.shaanxi-history-museum",
                    "name": {"zh": "陕西历史博物馆", "en": "Shaanxi History Museum"},
                    "city": {"zh": "西安", "en": "Xi'an"},
                    "aliases": ["陕历博"],
                    "requirement": "required",
                    "window_days": 5,
                    "release_time": "17:00",
                    "passport": "accepted",
                    "closed_weekdays": ["monday"],
                    "open_on_public_holidays": True,
                    "limits": {"zh": ["每日分时段放票"], "en": ["Timed slots"]},
                    "notes": {"zh": ["持护照现场人工换票"], "en": ["Bring physical passport"]},
                    "official_channel": {"name": {"zh": "陕历博官网", "en": "SXHM"}, "url": "https://www.sxhm.com/"},
                    "partner_links": False,
                    "sources": ["https://www.sxhm.com/"],
                    "checked_on": "2026-12-05",  # +30d = 2027-01-04 -> expiring (6d)
                },
                {
                    "id": "shanghai.disneyland",
                    "name": {"zh": "上海迪士尼乐园", "en": "Shanghai Disneyland"},
                    "city": {"zh": "上海", "en": "Shanghai"},
                    "aliases": ["迪士尼"],
                    "requirement": "recommended",
                    "window_days": 30,
                    "release_time": "08:00",
                    "passport": "accepted",
                    "closed_weekdays": [],
                    "open_on_public_holidays": True,
                    "limits": {"zh": ["实名入园"], "en": ["ID required"]},
                    "notes": {"zh": ["支持官方 App 购票"], "en": ["Official app booking"]},
                    "official_channel": {"name": {"zh": "上海迪士尼官网", "en": "SHDR"}, "url": "https://www.shanghaidisneyresort.com/"},
                    "partner_links": True,
                    "sources": ["https://www.shanghaidisneyresort.com/"],
                    "checked_on": "2026-12-25",  # +30d = 2027-01-24 -> fresh
                },
            ],
        }, ensure_ascii=False),
        encoding="utf-8",
    )

    # Vertical domain packs + verified SHA-256 index.v1.json
    care_pack = {
        "version": 1,
        "domain": "care_and_wellness",
        "pack_id": "kb16-public-ims",
        "generated_on": "2026-12-29",
        "entries": [
            {
                "id": "care.hospital.beijing-pumch-ims",
                "domain": "care_and_wellness",
                "subtopic": "public_international_medical_department",
                "cities": ["beijing"],
                "tags": ["hospital", "ims"],
                "evidence_type": "official_fact",
                "source_tier": "S1",
                "confidence": "high",
                "checked_on": "2026-12-01",
                "expires_on": "2026-12-25",  # expired
                "update_cadence": "quarterly",
                "title_zh": "北京协和医院国际医疗部公开导航",
                "title_en": "PUMCH International Medical Services Navigation",
                "summary_zh": "提供官方预约入口与外宾服务窗口，不涉及临床诊疗建议。",
                "summary_en": "Public administrative navigation only; no clinical advice.",
                "applicability": {
                    "who": "外籍访客及常住人士",
                    "when": "工作日预约时段",
                    "conditions": ["携带有效护照原件"],
                    "limitations": ["市场调节价不走国内基本医保"],
                },
                "actionable_steps_zh": ["访问 ims.pumch.cn 查询出诊信息"],
                "actionable_steps_en": ["Visit ims.pumch.cn for schedules"],
                "pitfalls_or_warnings": ["严禁通过非官方中介买号"],
                "structured_facts": {
                    "official_only": True,
                    "partner_links": False,
                    "compliance_boundary": "non_clinical_public_navigation_only",
                },
                "sources": [
                    {"url": "https://ims.pumch.cn/index.html", "publisher": "协和官网", "tier": "S1", "excerpt": "官方入口"},
                    {"url": "javascript:alert(3)", "publisher": "BadJS", "tier": "S1", "excerpt": "must strip"},
                ],
                "conflicts": ["西单与东单院区窗口电话有差异，已以东单主区为准"],
                "needs_recheck_fields": ["verified_consultation_fee_cny"],
            },
            {
                "id": "care.wellness.tcm-lead",
                "domain": "care_and_wellness",
                "subtopic": "wellness",
                "cities": ["shanghai"],
                "evidence_type": "unverified_lead",
                "source_tier": "S4",
                "confidence": "low",
                "checked_on": "2026-12-20",
                "expires_on": "2027-01-05",  # expiring within 14d
                "update_cadence": "monthly",
                "title_zh": "待核实康养线索",
                "title_en": "Unverified Wellness Lead",
                "summary_zh": "待人工二次复核",
                "summary_en": "Pending review",
                "applicability": "仅内部跟进",
                "actionable_steps_zh": [],
                "actionable_steps_en": [],
                "pitfalls_or_warnings": [],
                "structured_facts": {},
                "sources": [{"url": "https://wsjkw.sh.gov.cn/", "publisher": "上海卫健委", "tier": "S1", "excerpt": ""}],
                "conflicts": [],
                "needs_recheck_fields": [],
            },
        ],
    }
    future_pack = {
        "version": 1,
        "domain": "custom_future",
        "pack_id": "kb99-future-pack",
        "generated_on": "2026-12-29",
        "entries": [
            {
                "id": "future.ski.harbin-yabuli",
                "domain": "custom_future",
                "subtopic": "winter_ski",
                "cities": ["harbin", "national"],
                "tags": ["ski", "winter"],
                "evidence_type": "community_experience",
                "source_tier": "S3",
                "confidence": "medium",
                "checked_on": "2026-12-28",
                "expires_on": "2027-03-28",  # fresh
                "update_cadence": "seasonal",
                "title_zh": "亚布力滑雪高铁接驳社区实测",
                "title_en": "Yabuli Ski HSR Transfer Community Notes",
                "summary_zh": "从哈尔滨站乘高铁至亚布力西站后转接驳车。",
                "summary_en": "Take HSR from Harbin to Yabuli West then transfer shuttle.",
                "applicability": {"who": "冬季滑雪旅客", "when": "11 月至次年 3 月", "conditions": [], "limitations": []},
                "actionable_steps_zh": ["提前在 12306 购票"],
                "actionable_steps_en": ["Book HSR via 12306 early"],
                "pitfalls_or_warnings": ["旺季周末车票紧张"],
                "structured_facts": {},
                "sources": [{"url": "https://www.12306.cn/index/", "publisher": "12306", "tier": "S1", "excerpt": ""}],
                "conflicts": [],
                "needs_recheck_fields": [],
            }
        ],
    }
    p1 = root / "domains" / "care-and-wellness" / "public-ims.v1.json"
    p2 = root / "domains" / "custom-future-domain" / "winter-ski.v1.json"
    b1 = json.dumps(care_pack, ensure_ascii=False, indent=2).encode("utf-8")
    b2 = json.dumps(future_pack, ensure_ascii=False, indent=2).encode("utf-8")
    p1.write_bytes(b1)
    p2.write_bytes(b2)
    h1 = hashlib.sha256(b1).hexdigest()
    h2 = hashlib.sha256(b2).hexdigest()
    ch = hashlib.sha256()
    ch.update(f"care-and-wellness/public-ims.v1.json:{h1}\n".encode("utf-8"))
    ch.update(f"custom-future-domain/winter-ski.v1.json:{h2}\n".encode("utf-8"))
    (root / "domains" / "index.v1.json").write_text(
        json.dumps({
            "version": "g2c-domain-knowledge-index.1",
            "total_domains": 2,
            "total_files": 2,
            "total_entries": 3,
            "corpus_sha256": ch.hexdigest(),
            "domains": [
                {"domain_dir": "care-and-wellness", "files": [{"path": "care-and-wellness/public-ims.v1.json", "sha256": h1}]},
                {"domain_dir": "custom-future-domain", "files": [{"path": "custom-future-domain/winter-ski.v1.json", "sha256": h2}]},
            ],
        }, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    # Sourcing & Visitor entries
    (root / "sourcing" / "guangzhou.v1.json").write_text(
        json.dumps({
            "version": "g2c-sourcing-markets.1",
            "hub_id": "guangzhou",
            "city_slug": "guangzhou",
            "reviewed_on": "2026-12-29",
            "review_by": "2027-03-29",
            "verification_status": "curated_baseline_verify_onsite",
            "compliance": {"counterfeit_excluded": True, "adr_0010_advisory_only": True},
            "markets": [{
                "id": "gz.baima",
                "name_zh": "广州白马服装市场",
                "name_en": "Guangzhou Baima Garment Market",
                "category": "apparel_oem_odm",
                "address_zh": "广州市越秀区站南路16号",
                "metro_zh": "地铁2号线广州火车站",
                "hours_zh": "09:00-17:30",
                "buyer_tips_zh": ["询问贴牌起订量"],
                "buyer_tips_en": ["Confirm private-label MOQ"],
            }],
        }, ensure_ascii=False),
        encoding="utf-8",
    )
    (root / "visitor" / "entries" / "city-services.json").write_text(
        json.dumps([{
            "id": "visitor.beijing.metro-bank-card",
            "topic": "transport",
            "cities": ["beijing"],
            "text_zh": "北京城市轨道可用受理标识对应的境外银行卡拍卡过闸。",
            "text_en": "Accepted overseas bank cards can be tapped at Beijing rail gates.",
            "source_urls": ["https://www.beijing.gov.cn/"],
            "checked_on": "2026-12-23",
            "expires_on": "2027-01-22",
        }], ensure_ascii=False),
        encoding="utf-8",
    )
    return root


def _mount_fixture_app(knowledge_root: Path, *, fact_dir: Path | None = None):
    store = MemoryStore()
    auth = Auth(store, clock=lambda: NOW, monotonic=lambda: NOW)
    app = create_app(auth, knowledge_desk=False, facts_desk=True)
    knowledge_console.register_knowledge_console(app, auth, knowledge_root=knowledge_root, fact_dir=fact_dir)
    return app, store


def test_real_repo_snapshot_dashboard_card_and_sidebar_navigation():
    snap = knowledge_console.load_knowledge_snapshot(TODAY)
    assert snap.counts["cities"] >= 14
    assert snap.counts["places"] >= 600
    assert snap.counts["bookings"] >= 15
    assert snap.counts["domains_entries"] >= 394
    assert snap.domains_index.status == "verified"
    assert snap.counts["sourcing_entries"] >= 15
    assert snap.counts["visitor_entries"] >= 15
    assert snap.counts["i18n_langs_loaded"] == 8
    assert not snap.warnings

    store = MemoryStore()
    auth = Auth(store, clock=lambda: NOW, monotonic=lambda: NOW)
    app = create_app(auth, demo_routes=False, facts_desk=True, knowledge_desk=True)
    clients = _make_clients(app, store)
    try:
        admin, _ = clients[Role.ADMIN]
        home = admin.get("/")
        assert home.status_code == 200
        _assert_strict_csp_and_no_leaks(home)
        # Dashboard KPI card + top link inside 内容与事实 group.
        assert "知识库全景（只读治理中心）" in home.text
        assert f'{snap.counts["cities"]} 城 · {snap.counts["places"]} 地点 · {snap.counts["bookings"]} 预约规则' in home.text
        kb_pos = home.text.index('href="/admin/knowledge"')
        facts_pos = home.text.index('href="/admin/facts"')
        assert kb_pos < facts_pos

        res = admin.get(knowledge_console.PATH)
        assert res.status_code == 200
        _assert_strict_csp_and_no_leaks(res)
        assert "知识库全景" in res.text
        assert "北京" in res.text
        assert admin.post(knowledge_console.PATH).status_code == 405
    finally:
        for client, _ in clients.values():
            client.close()


def test_rbac_matrix_audit_and_readonly_across_all_knowledge_routes(tmp_path):
    root = _build_fixture_corpus(tmp_path)
    app, store = _mount_fixture_app(root)
    clients = _make_clients(app, store)
    anon = TestClient(app, base_url=ORIGIN, follow_redirects=False)
    routes = (
        knowledge_console.PATH,
        knowledge_console.SUMMARY_JSON_PATH,
        f"{knowledge_console.PATH}/place/beijing/pl_bj_spot_01",
        f"{knowledge_console.PATH}/booking/beijing.palace-museum",
        f"{knowledge_console.PATH}/entry/care.hospital.beijing-pumch-ims",
    )
    try:
        for route in routes:
            assert anon.get(route).status_code == 401, route
        for role, (client, _csrf) in clients.items():
            expected = 200 if role in KNOWLEDGE_READ_ROLES else 403
            for route in routes:
                assert client.get(route).status_code == expected, f"{role} on {route}"
        # Every allowed actor recorded VIEW audit events.
        actors = {ev.actor for ev in store.audit_events() if ev.action is AuditAction.VIEW}
        assert actors == {f"kb-{r.value}" for r in KNOWLEDGE_READ_ROLES}
    finally:
        anon.close()
        for client, _ in clients.values():
            client.close()


def test_full_fixture_tabs_filters_pagination_details_security_and_summary(tmp_path):
    root = _build_fixture_corpus(tmp_path)
    app, store = _mount_fixture_app(root)
    clients = _make_clients(app, store)
    try:
        admin, _ = clients[Role.ADMIN]

        # 1. Overview tab: 6 KPIs, verified SHA-256 index, dynamic city & domain matrices.
        ov = admin.get(knowledge_console.PATH)
        assert ov.status_code == 200
        _assert_strict_csp_and_no_leaks(ov)
        assert "SHA-256 校验通过" in ov.text
        assert "ADR-0018 零佣金官方专属" in ov.text
        assert "tab=places&amp;city=pingyao" in ov.text
        assert "tab=domains&amp;domain=custom-future-domain" in ov.text

        # 2. Places tab: pagination (30 + 5), search, filters, S3 isolation, ADR-0018, missing coords.
        p1 = admin.get(knowledge_console.PATH, params={"tab": "places", "city": "beijing", "page": "1"})
        assert p1.status_code == 200
        _assert_strict_csp_and_no_leaks(p1)
        assert "显示第 1–30 条 · 共 <strong>35</strong> 条 · 第 1 / 2 页" in p1.text
        p1_ids = set(re.findall(r"<code>(pl_bj_spot_\d{2})</code>", p1.text))
        assert len(p1_ids) == 30
        assert "pl_bj_spot_01" in p1_ids
        # S3 community lead must NOT leak into official places scope OR dropdown counts/categories!
        assert "pl_bj_s3_noodle" not in p1.text
        assert "北京 (beijing, 35)" in p1.text
        assert "北京 (beijing, 36)" not in p1.text
        assert "booking_lead" not in p1.text
        assert "xiamen" not in p1.text
        # Official view must reject S3-only category/city with 400.
        assert admin.get(knowledge_console.PATH, params={"tab": "places", "category": "booking_lead"}).status_code == 400
        assert admin.get(knowledge_console.PATH, params={"tab": "places", "city": "xiamen"}).status_code == 400

        p2 = admin.get(knowledge_console.PATH, params={"tab": "places", "city": "beijing", "page": "2"})
        assert p2.status_code == 200
        assert "显示第 31–35 条 · 共 <strong>35</strong> 条 · 第 2 / 2 页" in p2.text
        p2_ids = set(re.findall(r"<code>(pl_bj_spot_\d{2})</code>", p2.text))
        assert len(p2_ids) == 5
        assert p1_ids.isdisjoint(p2_ids)
        assert len(p1_ids | p2_ids) == 35

        picks_only = admin.get(knowledge_console.PATH, params={"tab": "places", "scope": "lio_picks"})
        assert picks_only.status_code == 200
        assert "当前匹配 <strong>2</strong> 个地点" in picks_only.text  # pl_bj_spot_01 + overlay pl_bj_spot_03

        off_only = admin.get(knowledge_console.PATH, params={"tab": "places", "scope": "official_only"})
        assert off_only.status_code == 200
        assert "pl_bj_spot_01" in off_only.text and "零佣金 · 官方专属" in off_only.text

        no_coords = admin.get(knowledge_console.PATH, params={"tab": "places", "scope": "missing_coords"})
        assert no_coords.status_code == 200
        assert "当前匹配 <strong>1</strong> 个地点" in no_coords.text and "pl_bj_spot_02" in no_coords.text

        comm = admin.get(knowledge_console.PATH, params={"tab": "places", "scope": "community"})
        assert comm.status_code == 200
        _assert_strict_csp_and_no_leaks(comm)
        assert "S3 社区隔离（未入官方证据层）" in comm.text
        assert "pl_bj_s3_noodle" in comm.text
        assert "booking_rules.xiamen.nanputuo-temple" in comm.text
        assert "pl_bj_spot_01" not in comm.text
        # P1-2: S3 community places must NEVER render the official green Lio's Pick badge even if lio_pick=true in JSON!
        assert 'class="pk-badge kb-badge-pick"' not in comm.text
        assert 'class="pk-badge kb-badge-s3"' in comm.text
        assert "pk-badge-s3" not in comm.text
        assert admin.get(knowledge_console.PATH, params={"tab": "places", "scope": "community", "category": "booking_lead"}).status_code == 200

        # Place detail: 8-lang badges & previews, ADR-0018, safe HTTPS URLs only, XSS escaped.
        pd = admin.get(f"{knowledge_console.PATH}/place/beijing/pl_bj_spot_01")
        assert pd.status_code == 200
        _assert_strict_csp_and_no_leaks(pd)
        assert "8 / 8" in pd.text
        assert "Cité interdite" in pd.text and "Verbotene Stadt" in pd.text
        assert "ADR-0018 零佣金官方专属" in pd.text
        assert "https://www.dpm.org.cn/" in pd.text
        assert "javascript:" not in pd.text.lower()
        assert "data:text/html" not in pd.text.lower()
        assert "insecure.example.org" not in pd.text
        assert "cred.example.org" not in pd.text
        assert "&lt;script&gt;alert(9)&lt;/script&gt;" in pd.text

        # Community place detail shows S3 isolation banner, kb-badge-s3, and NEVER Lio's Pick badge.
        cpd = admin.get(f"{knowledge_console.PATH}/place/beijing/pl_bj_s3_noodle", params={"scope": "community"})
        assert cpd.status_code == 200
        assert "S3 社区隔离（未入官方证据层）" in cpd.text
        assert 'class="pk-badge kb-badge-s3"' in cpd.text
        assert "pk-badge-s3" not in cpd.text
        assert 'class="pk-badge kb-badge-pick"' not in cpd.text

        # 3. Bookings tab: freshness ordering (expired -> expiring -> fresh), official_only filter, detail page.
        bk = admin.get(knowledge_console.PATH, params={"tab": "bookings"})
        assert bk.status_code == 200
        _assert_strict_csp_and_no_leaks(bk)
        pos_exp = bk.text.index("beijing.palace-museum")
        pos_soon = bk.text.index("xian.shaanxi-history-museum")
        pos_fresh = bk.text.index("shanghai.disneyland")
        assert pos_exp < pos_soon < pos_fresh

        bk_off = admin.get(knowledge_console.PATH, params={"tab": "bookings", "official_only": "1"})
        assert bk_off.status_code == 200
        assert "当前匹配 <strong>2</strong> 条规则" in bk_off.text
        assert "shanghai.disneyland" not in bk_off.text

        bk_det = admin.get(f"{knowledge_console.PATH}/booking/beijing.palace-museum")
        assert bk_det.status_code == 200
        _assert_strict_csp_and_no_leaks(bk_det)
        assert "One ticket per ID per day" in bk_det.text
        assert "https://ticket.dpm.org.cn/" in bk_det.text
        assert "javascript:" not in bk_det.text.lower()

        # 4. Domains tab: freshness ordering, evidence & domain filters, detail page.
        dm = admin.get(knowledge_console.PATH, params={"tab": "domains"})
        assert dm.status_code == 200
        _assert_strict_csp_and_no_leaks(dm)
        assert 'class="pk-badge kb-badge-s3"' in dm.text
        assert "pk-badge-s3" not in dm.text
        assert dm.text.index("care.hospital.beijing-pumch-ims") < dm.text.index("care.wellness.tcm-lead") < dm.text.index("future.ski.harbin-yabuli")

        dm_ev = admin.get(knowledge_console.PATH, params={"tab": "domains", "evidence": "unverified_lead"})
        assert dm_ev.status_code == 200
        assert "care.wellness.tcm-lead" in dm_ev.text and "care.hospital.beijing-pumch-ims" not in dm_ev.text

        ed = admin.get(f"{knowledge_console.PATH}/entry/care.hospital.beijing-pumch-ims")
        assert ed.status_code == 200
        _assert_strict_csp_and_no_leaks(ed)
        assert "PUMCH International Medical Services Navigation" in ed.text
        assert "verified_consultation_fee_cny" in ed.text
        assert "西单与东单院区窗口电话有差异" in ed.text
        assert "https://ims.pumch.cn/index.html" in ed.text
        assert "javascript:" not in ed.text.lower()

        # Visitor entry detail links to /admin/facts.
        vd = admin.get(f"{knowledge_console.PATH}/entry/visitor.beijing.metro-bank-card")
        assert vd.status_code == 200 and "/admin/facts" in vd.text

        # Unknown detail IDs return 404.
        assert admin.get(f"{knowledge_console.PATH}/place/beijing/does-not-exist").status_code == 404
        assert admin.get(f"{knowledge_console.PATH}/booking/no.such.rule").status_code == 404
        assert admin.get(f"{knowledge_console.PATH}/entry/no.such.entry").status_code == 404

        # 5. summary.json: exact counts, verified index, sorted alerts, zero PII.
        sj = admin.get(knowledge_console.SUMMARY_JSON_PATH)
        assert sj.status_code == 200
        payload = sj.json()
        assert payload["version"] == "g2c-knowledge-summary.1"
        assert payload["counts"]["cities"] == 2
        assert payload["counts"]["places"] == 36
        assert payload["counts"]["domains_entries"] == 3
        assert payload["counts"]["s3_isolated_total"] == 2
        assert payload["domains_index"]["status"] == "verified"
        alert_states = [a["state"] for a in payload["expiring_alerts"]]
        assert alert_states == sorted(alert_states, key=lambda s: 0 if s == "expired" else 1)
        assert "@" not in json.dumps(payload)

        # 6. Strict query parameter allowlist (400 on invalid / unknown / duplicate params).
        for bad_url in (
            f"{knowledge_console.PATH}?tab=bogus",
            f"{knowledge_console.PATH}?extra=1",
            f"{knowledge_console.PATH}?tab=overview&q=test",
            f"{knowledge_console.PATH}?tab=places&page=0",
            f"{knowledge_console.PATH}?tab=places&page=-1",
            f"{knowledge_console.PATH}?tab=places&page=abc",
            f"{knowledge_console.PATH}?tab=places&page=10001",
            f"{knowledge_console.PATH}?tab=places&scope=invalid",
            f"{knowledge_console.PATH}?tab=places&city=unknown_city",
            f"{knowledge_console.PATH}?tab=places&category=unknown_cat",
            f"{knowledge_console.PATH}?tab=places&q=a&q=b",
            f"{knowledge_console.PATH}?tab=bookings&freshness=stale",
            f"{knowledge_console.PATH}?tab=bookings&official_only=true",
            f"{knowledge_console.PATH}?tab=domains&evidence=rumor",
            f"{knowledge_console.PATH}?tab=domains&domain=nonexistent",
            f"{knowledge_console.SUMMARY_JSON_PATH}?extra=1",
            f"{knowledge_console.PATH}/place/beijing/pl_bj_spot_01?scope=bogus",
            f"{knowledge_console.PATH}/booking/beijing.palace-museum?x=1",
            f"{knowledge_console.PATH}/entry/care.hospital.beijing-pumch-ims?x=1",
        ):
            assert admin.get(bad_url).status_code == 400, f"expected 400 for {bad_url}"

        # XSS search query escaped.
        xss = admin.get(knowledge_console.PATH, params={"tab": "places", "q": "<script>alert(1)</script>"})
        assert xss.status_code == 200 and "<script>" not in xss.text
    finally:
        for client, _ in clients.values():
            client.close()


def test_missing_dirs_corrupt_json_and_index_mismatch_degrade_safely_never_500(tmp_path):
    # 1. Completely empty root -> 200 everywhere, 0 counts, never 500.
    empty_root = tmp_path / "empty"
    empty_root.mkdir()
    app_empty, store_empty = _mount_fixture_app(empty_root)
    clients_empty = _make_clients(app_empty, store_empty)
    try:
        admin, _ = clients_empty[Role.ADMIN]
        for tab in ("overview", "places", "bookings", "domains"):
            res = admin.get(knowledge_console.PATH, params={"tab": tab})
            assert res.status_code == 200, tab
            _assert_strict_csp_and_no_leaks(res)
        assert "尚未入仓" in admin.get(knowledge_console.PATH).text
        sj = admin.get(knowledge_console.SUMMARY_JSON_PATH).json()
        assert sj["counts"]["places"] == 0 and sj["counts"]["domains_entries"] == 0
    finally:
        for client, _ in clients_empty.values():
            client.close()

    # 2. Corrupt JSON files + tampered index.v1.json + symlink escape -> warning strip shown, healthy files preserved, never 500.
    mixed = _build_fixture_corpus(tmp_path / "mixed")
    (mixed / "places" / "broken.v1.json").write_text("{invalid json", encoding="utf-8")
    (mixed / "domains" / "care-and-wellness" / "corrupt.v1.json").write_text("not-json", encoding="utf-8")
    outside = tmp_path / "outside.json"
    outside.write_text('{"city": "evil", "places": []}', encoding="utf-8")
    (mixed / "places" / "symlinked.v1.json").symlink_to(outside)

    app_mixed, store_mixed = _mount_fixture_app(mixed)
    clients_mixed = _make_clients(app_mixed, store_mixed)
    try:
        admin, _ = clients_mixed[Role.ADMIN]
        res = admin.get(knowledge_console.PATH)
        assert res.status_code == 200
        _assert_strict_csp_and_no_leaks(res)
        assert "数据加载告警" in res.text
        assert "places/broken.v1.json" in res.text
        assert "domains/care-and-wellness/corrupt.v1.json" in res.text
        assert "places/symlinked.v1.json" in res.text
        assert "SHA-256 校验漂移" in res.text
        # Healthy places still rendered!
        sj = admin.get(knowledge_console.SUMMARY_JSON_PATH).json()
        assert sj["counts"]["places"] == 36
        assert sj["domains_index"]["status"] == "mismatch"
    finally:
        for client, _ in clients_mixed.values():
            client.close()

    # 3. Booking rules fallback to fact_dir when knowledge/attractions/booking-rules.v1.json is absent.
    fb_root = tmp_path / "fb-knowledge"
    fb_fact = tmp_path / "fb-fact"
    fb_root.mkdir()
    fb_fact.mkdir()
    (fb_fact / "attraction_booking_rules.v1.json").write_text(
        json.dumps({
            "version": "attraction-booking-rules.1",
            "review_days": 30,
            "rules": [{
                "id": "chengdu.panda-base",
                "name": {"zh": "成都大熊猫繁育研究基地", "en": "Chengdu Panda Base"},
                "city": {"zh": "成都", "en": "Chengdu"},
                "requirement": "required",
                "partner_links": True,
                "sources": ["https://www.panda.org.cn/"],
                "checked_on": "2026-12-20",
            }],
        }, ensure_ascii=False),
        encoding="utf-8",
    )
    snap_fb = knowledge_console.load_knowledge_snapshot(TODAY, knowledge_root=fb_root, fact_dir=fb_fact)
    assert snap_fb.counts["bookings"] == 1
    assert snap_fb.bookings[0].rule_id == "chengdu.panda-base"


def test_mobile_portrait_css_breakpoints_and_overflow_guards():
    css = (WORKBENCH_DIR / "knowledge_console.css").read_text(encoding="utf-8")
    assert css.strip()[:40] in pages.STYLE
    assert "@media (max-width: 680px)" in css
    assert re.search(r"\.kb-tabs\s*\{[^}]*grid-template-columns:\s*repeat\(2,\s*minmax\(0,\s*1fr\)\)", css, re.DOTALL)
    assert "min-height: 44px;" in css
    assert "overflow-wrap: anywhere;" in css
    assert "word-break: break-word;" in css
    assert ".kb-stack-table" in css
    # No unbounded minmax(>200px, ...)
    for match in re.finditer(r"minmax\(\s*(\d+)px\s*,", css):
        assert int(match.group(1)) <= 200, f"unbounded {match.group(0)}"
    # P1-3: Detail header & long badge wrapping guards on 375px-430px portrait screens.
    assert re.search(r"\.kb\s+\.pk-heading\s*>\s*div\s*\{[^}]*min-width:\s*0;[^}]*max-width:\s*100%;", css, re.DOTALL)
    assert re.search(r"\.kb\s+\.pk-badge\s*\{[^}]*white-space:\s*normal;[^}]*max-width:\s*100%;", css, re.DOTALL)

    # Every table rendered across all 4 tabs is wrapped in wb-table-scroll / table-panel.
    store = MemoryStore()
    auth = Auth(store, clock=lambda: NOW, monotonic=lambda: NOW)
    app = create_app(auth, facts_desk=True, knowledge_desk=True)
    clients = _make_clients(app, store)
    try:
        admin, _ = clients[Role.ADMIN]
        for tab in ("overview", "places", "bookings", "domains"):
            res = admin.get(knowledge_console.PATH, params={"tab": tab})
            assert res.status_code == 200
            _assert_strict_csp_and_no_leaks(res)
            assert 'viewport-fit=cover' in res.text
            table_count = res.text.count("<table")
            if table_count:
                scroll_wrappers = res.text.count('class="wb-table-scroll"') + res.text.count("table-panel")
                assert scroll_wrappers >= table_count, f"unwrapped table on tab={tab}"
    finally:
        for client, _ in clients.values():
            client.close()


def test_select_options_stored_html_injection_escaped_across_all_three_tabs(tmp_path):
    """P0-1 regression: malicious city_zh, category, booking city.zh, and domain_slug are strictly escaped in <select>."""
    root = tmp_path / "xss-kb"
    (root / "places").mkdir(parents=True)
    (root / "attractions").mkdir(parents=True)
    bad_domain_dir = root / "domains" / 'evil"<img-x>'
    bad_domain_dir.mkdir(parents=True)

    (root / "places" / "beijing.v1.json").write_text(
        json.dumps({
            "version": 1,
            "city": "beijing",
            "city_zh": '<img src=x onerror=alert(1)>',
            "city_en": "Beijing",
            "places": [{
                "id": "pl_bj_xss",
                "city": "beijing",
                "category": 'food"><svg/onload=alert(2)>',
                "name_zh": "测试点位",
                "name_en": "Test Spot",
                "sources": ["https://www.beijing.gov.cn/"],
                "checked_on": "2026-12-28",
            }],
        }, ensure_ascii=False),
        encoding="utf-8",
    )
    (root / "attractions" / "booking-rules.v1.json").write_text(
        json.dumps({
            "version": "attraction-booking-rules.1",
            "review_days": 30,
            "rules": [{
                "id": "beijing.xss-rule",
                "name": {"zh": "测试景区", "en": "Test Venue"},
                "city": {"zh": '</option><script>alert(3)</script>', "en": "Beijing"},
                "requirement": "required",
                "sources": ["https://www.beijing.gov.cn/"],
                "checked_on": "2026-12-28",
            }],
        }, ensure_ascii=False),
        encoding="utf-8",
    )
    (bad_domain_dir / "pack.v1.json").write_text(
        json.dumps({
            "version": 1,
            "domain": "evil",
            "pack_id": "pack-xss",
            "generated_on": "2026-12-29",
            "entries": [{
                "id": "evil.entry.1",
                "domain": "evil",
                "subtopic": "test",
                "cities": ["beijing"],
                "evidence_type": "official_fact",
                "source_tier": "S1",
                "confidence": "high",
                "checked_on": "2026-12-28",
                "expires_on": "2027-03-28",
                "title_zh": "测试条目",
                "title_en": "Test Entry",
                "summary_zh": "摘要",
                "summary_en": "Summary",
                "sources": ["https://www.beijing.gov.cn/"],
            }],
        }, ensure_ascii=False),
        encoding="utf-8",
    )

    app, store = _mount_fixture_app(root)
    clients = _make_clients(app, store)
    try:
        admin, _ = clients[Role.ADMIN]

        r_places = admin.get(knowledge_console.PATH, params={"tab": "places"})
        assert r_places.status_code == 200
        _assert_strict_csp_and_no_leaks(r_places)
        assert "<img " not in r_places.text
        assert "<svg" not in r_places.text
        assert "&lt;img src=x onerror=alert(1)&gt;" in r_places.text
        assert 'value="food&quot;&gt;&lt;svg/onload=alert(2)&gt;"' in r_places.text

        r_bookings = admin.get(knowledge_console.PATH, params={"tab": "bookings"})
        assert r_bookings.status_code == 200
        _assert_strict_csp_and_no_leaks(r_bookings)
        assert "</option><script>" not in r_bookings.text
        assert "&lt;/option&gt;&lt;script&gt;alert(3)&lt;/script&gt;" in r_bookings.text

        r_domains = admin.get(knowledge_console.PATH, params={"tab": "domains"})
        assert r_domains.status_code == 200
        _assert_strict_csp_and_no_leaks(r_domains)
        assert "<img-x>" not in r_domains.text
        assert 'value="evil&quot;&lt;img-x&gt;"' in r_domains.text
    finally:
        for client, _ in clients.values():
            client.close()


def test_snapshot_cache_overwrites_in_place_across_days_and_p2_hardening(tmp_path):
    """Verify P1-4 bounded single-slot cache overwrite, P2-1 URL guards, P2-2 numeric guards, and P2-4 review_status."""
    # P2-1: control chars & backslashes in netloc rejected.
    assert knowledge_console._safe_https_url("https://example.org/ok") == "https://example.org/ok"
    for bad_url in (
        "https://example.org/bell\x07path",
        "https://example.org/del\x7fpath",
        "https://example.org/esc\x1b[31m",
        "https://example.org/nul\x00byte",
        "https://evil.example\\@good.example/path",
        "https://evil.example\\path",
    ):
        assert knowledge_console._safe_https_url(bad_url) is None, bad_url

    # Build minimal corpus exercising P2-2 (bool / inf / nan) & P2-4 (review_status alone).
    root = tmp_path / "hardening"
    (root / "places").mkdir(parents=True)
    (root / "attractions").mkdir(parents=True)
    (root / "places" / "beijing.v1.json").write_text(
        json.dumps({
            "version": 1,
            "city": "beijing",
            "places": [{
                "id": "pl_bj_edge",
                "city": "beijing",
                "category": "attraction",
                "name_zh": "边界测试点",
                "name_en": "Edge Place",
                "location": {"gcj02": {"lat": True, "lng": 116.4}},
                "visit_minutes": True,
                "ticket": {"price_cny": False},
                "sources": ["https://www.beijing.gov.cn/"],
                "review": {"status": "approved", "note": ""},
            }, {
                "id": "pl_bj_inf",
                "city": "beijing",
                "category": "attraction",
                "name_zh": "无穷坐标测试",
                "name_en": "Inf Coords",
                "location": {"gcj02": {"lat": float("inf"), "lng": 116.4}},
                "sources": ["https://www.beijing.gov.cn/"],
            }],
        }, ensure_ascii=False, allow_nan=True),
        encoding="utf-8",
    )
    (root / "attractions" / "booking-rules.v1.json").write_text(
        json.dumps({
            "version": "attraction-booking-rules.1",
            "review_days": True,
            "rules": [{
                "id": "beijing.edge-rule",
                "name": {"zh": "测试", "en": "Test"},
                "city": {"zh": "北京", "en": "Beijing"},
                "window_days": False,
                "checked_on": "2026-12-20",
                "sources": ["https://www.beijing.gov.cn/"],
            }],
        }, ensure_ascii=False),
        encoding="utf-8",
    )

    # P1-4: clear cache and roll through 10 consecutive days; cache size stays strictly 1 (in-place overwrite).
    with knowledge_console._CACHE_LOCK:
        knowledge_console._SNAPSHOT_CACHE.clear()
    for offset in range(10):
        day = TODAY + timedelta(days=offset)
        snap = knowledge_console.load_knowledge_snapshot(day, knowledge_root=root)
        assert snap.today == day
        with knowledge_console._CACHE_LOCK:
            assert len(knowledge_console._SNAPSHOT_CACHE) == 1

    # P2-2: bool/inf coordinates and bool ints ignored safely.
    by_id = {p.place_id: p for p in snap.places}
    assert by_id["pl_bj_edge"].lat is None and by_id["pl_bj_edge"].lng is None
    assert by_id["pl_bj_edge"].visit_minutes is None
    assert by_id["pl_bj_edge"].ticket_price == ""
    assert by_id["pl_bj_inf"].lat is None and by_id["pl_bj_inf"].lng is None
    assert snap.bookings[0].window_days is None
    # review_days=True fell back to default 30 days (2026-12-20 + 30d = 2027-01-19).
    assert snap.bookings[0].expires_on == date(2027, 1, 19)

    # P2-4: place with review_status="approved" and empty note/intros still renders review section!
    app, store = _mount_fixture_app(root)
    clients = _make_clients(app, store)
    try:
        detail = clients[Role.ADMIN][0].get(f"{knowledge_console.PATH}/place/beijing/pl_bj_edge")
        assert detail.status_code == 200
        assert "审核记录：" in detail.text and "approved" in detail.text
    finally:
        for client, _ in clients.values():
            client.close()


def test_wgs84_reference_coords_never_labeled_as_gcj02(tmp_path):
    """P1-1 (#3747): WGS-84 Wikidata reference points must be clearly distinguished from GCJ-02 in list & detail."""
    root = tmp_path / "coords"
    (root / "places").mkdir(parents=True)
    (root / "attractions").mkdir(parents=True)
    (root / "places" / "shanghai.v1.json").write_text(
        json.dumps({
            "version": "g2c-places.1",
            "city": "shanghai",
            "places": [
                {
                    "id": "pl_sh_gcj_demo",
                    "city": "shanghai",
                    "category": "attraction",
                    "name_zh": "外滩GCJ示例",
                    "name_en": "Bund GCJ Demo",
                    "location": {
                        "gcj02": {"lat": 31.240000, "lng": 121.490000},
                        "amap_id": "B000A8UIN8",
                        "amap_name": "外滩",
                        "method": "amap-poi-search",
                        "geocoded_on": "2026-12-28",
                    },
                    "sources": ["https://english.shanghai.gov.cn/"],
                },
                {
                    "id": "pl_sh_wgs_demo",
                    "city": "shanghai",
                    "category": "attraction",
                    "name_zh": "玉佛禅寺WGS示例",
                    "name_en": "Jade Buddha WGS Demo",
                    "location": {
                        "wgs84": {"lat": 31.243333, "lng": 121.440278},
                        "method": "wikidata-cc0",
                        "coord_source": "wikidata_cc0",
                        "license": "CC0-1.0",
                        "wikidata_qid": "Q967601",
                        "geocoded_on": "2026-12-29",
                        "verified_at": "2026-12-29",
                    },
                    "sources": ["https://english.shanghai.gov.cn/"],
                },
            ],
        }, ensure_ascii=False),
        encoding="utf-8",
    )
    (root / "attractions" / "booking-rules.v1.json").write_text(
        json.dumps({"version": "attraction-booking-rules.1", "review_days": 30, "rules": []}),
        encoding="utf-8",
    )

    snap = knowledge_console.load_knowledge_snapshot(TODAY, knowledge_root=root)
    by_id = {p.place_id: p for p in snap.places}
    assert by_id["pl_sh_gcj_demo"].coord_system == "GCJ-02"
    assert by_id["pl_sh_wgs_demo"].coord_system == "WGS-84"

    app, store = _mount_fixture_app(root)
    clients = _make_clients(app, store)
    try:
        admin = clients[Role.ADMIN][0]
        lst = admin.get(f"{knowledge_console.PATH}?tab=places&city=shanghai")
        assert lst.status_code == 200
        assert "含 GCJ-02" in lst.text
        assert "WGS-84 参考" in lst.text

        wgs_detail = admin.get(f"{knowledge_console.PATH}/place/shanghai/pl_sh_wgs_demo")
        assert wgs_detail.status_code == 200
        assert "坐标 (WGS-84 参考点，非 GCJ-02)" in wgs_detail.text
        assert "坐标 (GCJ-02)" not in wgs_detail.text
        assert "31.243333, 121.440278（wikidata_cc0）" in wgs_detail.text

        gcj_detail = admin.get(f"{knowledge_console.PATH}/place/shanghai/pl_sh_gcj_demo")
        assert gcj_detail.status_code == 200
        assert "坐标 (GCJ-02)" in gcj_detail.text
        assert "坐标 (WGS-84 参考点，非 GCJ-02)" not in gcj_detail.text
    finally:
        for client, _ in clients.values():
            client.close()


def test_snapshot_cache_evicts_old_snapshot_before_rebuild_on_rollover_and_force_refresh(tmp_path, monkeypatch):
    """Audit #10 / §5.2: old KnowledgeSnapshot MUST be evicted & collected BEFORE constructing replacement."""
    import gc
    import weakref

    root = tmp_path / "evict_before_build"
    (root / "places").mkdir(parents=True)
    (root / "attractions").mkdir(parents=True)
    (root / "places" / "beijing.v1.json").write_text(
        json.dumps({
            "version": "g2c-places.1",
            "city": "beijing",
            "places": [{
                "id": "pl_bj_cache_test",
                "city": "beijing",
                "category": "attraction",
                "name_zh": "缓存释放测试点",
                "name_en": "Cache Eviction Place",
                "sources": ["https://www.beijing.gov.cn/"],
            }],
        }, ensure_ascii=False),
        encoding="utf-8",
    )
    (root / "attractions" / "booking-rules.v1.json").write_text(
        json.dumps({"version": "attraction-booking-rules.1", "review_days": 30, "rules": []}),
        encoding="utf-8",
    )

    knowledge_console.clear_snapshot_cache()
    day1 = TODAY
    day2 = TODAY + timedelta(days=1)

    snap1 = knowledge_console.load_knowledge_snapshot(day1, knowledge_root=root)
    old_ref = weakref.ref(snap1)
    resolved_root = knowledge_console.resolve_knowledge_root(root)
    resolved_fact = knowledge_console._resolve_fact_dir(root, None)
    cache_key = (str(resolved_root), str(resolved_fact or ""))
    with knowledge_console._CACHE_LOCK:
        assert cache_key in knowledge_console._SNAPSHOT_CACHE

    # Caller drops reference (end of HTTP request); only _SNAPSHOT_CACHE holds snap1.
    del snap1
    gc.collect()
    assert old_ref() is not None

    observed_during_build: list[tuple[bool, bool]] = []
    real_build = knowledge_console._build_knowledge_snapshot

    def spy_build(today, *, root, resolved_fact):
        with knowledge_console._CACHE_LOCK:
            still_cached = cache_key in knowledge_console._SNAPSHOT_CACHE
        old_still_alive = old_ref() is not None
        observed_during_build.append((still_cached, old_still_alive))
        return real_build(today, root=root, resolved_fact=resolved_fact)

    monkeypatch.setattr(knowledge_console, "_build_knowledge_snapshot", spy_build)

    # 1) Cross-day rollover: old snapshot must ALREADY be evicted & freed before spy_build runs.
    snap2 = knowledge_console.load_knowledge_snapshot(day2, knowledge_root=root)
    assert snap2.today == day2
    assert observed_during_build == [(False, False)]

    # 2) Same-day force_refresh: snap2 must ALREADY be evicted & freed before replacement builds.
    old_ref = weakref.ref(snap2)
    del snap2
    gc.collect()
    assert old_ref() is not None

    snap3 = knowledge_console.load_knowledge_snapshot(day2, knowledge_root=root, force_refresh=True)
    assert snap3.today == day2
    assert observed_during_build == [(False, False), (False, False)]

    # 3) Explicit clear_snapshot_cache() releases the cached snapshot immediately.
    ref3 = weakref.ref(snap3)
    del snap3
    gc.collect()
    assert ref3() is not None
    assert knowledge_console.clear_snapshot_cache() >= 1
    assert ref3() is None


def test_snapshot_cache_concurrent_rollover_single_flight_and_error_recovery(tmp_path, monkeypatch):
    """Audit #10 / §5.2: concurrent midnight rollover requests coalesce into 1 build; build error never poisons cache."""
    from concurrent.futures import ThreadPoolExecutor
    import threading
    import time

    root = tmp_path / "concurrent_rollover"
    (root / "places").mkdir(parents=True)
    (root / "attractions").mkdir(parents=True)
    (root / "places" / "beijing.v1.json").write_text(
        json.dumps({
            "version": "g2c-places.1",
            "city": "beijing",
            "places": [{
                "id": "pl_bj_conc",
                "city": "beijing",
                "category": "attraction",
                "name_zh": "并发测试点",
                "name_en": "Concurrency Place",
                "sources": ["https://www.beijing.gov.cn/"],
            }],
        }, ensure_ascii=False),
        encoding="utf-8",
    )
    (root / "attractions" / "booking-rules.v1.json").write_text(
        json.dumps({"version": "attraction-booking-rules.1", "review_days": 30, "rules": []}),
        encoding="utf-8",
    )

    knowledge_console.clear_snapshot_cache()
    day1 = TODAY
    day2 = TODAY + timedelta(days=1)
    day3 = TODAY + timedelta(days=2)
    knowledge_console.load_knowledge_snapshot(day1, knowledge_root=root)

    real_build = knowledge_console._build_knowledge_snapshot
    build_count = 0
    count_lock = threading.Lock()
    fail_once = {"armed": False}

    def counted_build(today, *, root, resolved_fact):
        nonlocal build_count
        with count_lock:
            build_count += 1
        if fail_once["armed"]:
            fail_once["armed"] = False
            raise RuntimeError("injected transient build failure")
        time.sleep(0.05)
        return real_build(today, root=root, resolved_fact=resolved_fact)

    monkeypatch.setattr(knowledge_console, "_build_knowledge_snapshot", counted_build)

    # 8 threads hit midnight rollover at the exact same instant -> single-flight coalesces into 1 build.
    workers = 8
    barrier = threading.Barrier(workers)

    def worker():
        barrier.wait(timeout=5.0)
        return knowledge_console.load_knowledge_snapshot(day2, knowledge_root=root)

    with ThreadPoolExecutor(max_workers=workers) as ex:
        results = [f.result(timeout=10.0) for f in [ex.submit(worker) for _ in range(workers)]]

    assert build_count == 1
    assert len({id(r) for r in results}) == 1
    assert results[0].today == day2

    # Subsequent same-day reads hit cache with zero additional builds.
    again = knowledge_console.load_knowledge_snapshot(day2, knowledge_root=root)
    assert again is results[0]
    assert build_count == 1

    # Failure resilience: transient failure leaves locks unlocked & cache clean for next caller.
    fail_once["armed"] = True
    try:
        knowledge_console.load_knowledge_snapshot(day3, knowledge_root=root)
        raise AssertionError("expected RuntimeError")
    except RuntimeError as exc:
        assert "injected transient build failure" in str(exc)

    recovered = knowledge_console.load_knowledge_snapshot(day3, knowledge_root=root)
    assert recovered.today == day3
    assert build_count == 3


def test_knowledge_v2_triage_15_temp_notices_wgs84_hotel_cards_dual_verified_and_tickets(tmp_path):
    """jtadmin 3.0 KB v2: 5-tab triage, 15 temporary notices, conflicts, recheck chips, WGS-84 CC0/ODbL,
    hotel ops card dual-key dedup, forward-compat `dual_verified`, and triage ticket workflow."""
    root = tmp_path / "kb-v2"
    (root / "places").mkdir(parents=True)
    (root / "attractions").mkdir(parents=True)
    (root / "domains" / "corridors-and-decisions").mkdir(parents=True)
    (root / "domains" / "hotels-homestays-and-checkin").mkdir(parents=True)

    # 1. Places: Beijing (2 hotels + 1 WGS-84 CC0 + 1 non-CC0 OSM alert + 1 place expiring in 5d) & Pingyao (0 hotels)
    (root / "places" / "beijing.v1.json").write_text(
        json.dumps({
            "version": "g2c-places.1",
            "city": "beijing",
            "places": [
                {
                    "id": "pl_bj_hotel_01",
                    "city": "beijing",
                    "category": "hotel",
                    "name_zh": "北京王府井酒店",
                    "name_en": "Wangfujing Hotel",
                    "location": {"wgs84": {"lat": 39.91, "lng": 116.41}, "coord_source": "wikidata_cc0", "license": "CC0-1.0"},
                    "dual_verified": True,
                    "sources": ["https://www.beijing.gov.cn/"],
                },
                {
                    "id": "pl_bj_hotel_02",
                    "city": "beijing",
                    "category": "hotel",
                    "name_zh": "北京朝阳酒店",
                    "name_en": "Chaoyang Hotel",
                    "location": None,
                    "dual_verified": False,
                    "sources": ["https://www.beijing.gov.cn/"],
                },
                {
                    "id": "pl_bj_osm_bad",
                    "city": "beijing",
                    "category": "attraction",
                    "name_zh": "非CC0坐标样例点",
                    "name_en": "OSM Alert Spot",
                    "location": {"wgs84": {"lat": 39.92, "lng": 116.42}, "coord_source": "osm_nominatim", "license": "ODbL"},
                    "expires_on": "2027-01-04",  # 5d remaining on 2026-12-30
                    "sources": ["https://www.beijing.gov.cn/"],
                },
            ],
        }, ensure_ascii=False),
        encoding="utf-8",
    )
    (root / "places" / "pingyao.v1.json").write_text(
        json.dumps({
            "version": "g2c-places.1",
            "city": "pingyao",
            "city_zh": "平遥",
            "city_en": "Pingyao",
            "places": [{
                "id": "pl_py_gate",
                "city": "pingyao",
                "category": "attraction",
                "name_zh": "平遥城墙",
                "name_en": "Pingyao Wall",
                "location": {"gcj02": {"lat": 37.20, "lng": 112.17}},
                "sources": ["https://whc.unesco.org/"],
            }],
        }, ensure_ascii=False),
        encoding="utf-8",
    )
    (root / "attractions" / "booking-rules.v1.json").write_text(
        json.dumps({"version": "attraction-booking-rules.1", "review_days": 30, "rules": []}),
        encoding="utf-8",
    )

    # 2. 15 Codex R2 temporary notices expiring 2027-01-01..2027-01-10 (4 p0_72h + 11 p1_14d on 2026-12-30)
    notice_specs = [
        ("cdx_a7.corridors_decisions.jinshan-shuttle", "2027-01-01", "金山沙滩嘉年华，免费短驳哪晚有？", True),
        ("cdx_t6.transport.hankou-midnight-direction", "2027-01-02", "汉口火车站过零点还能去天河机场吗", True),
        ("cdx_a7.corridors_decisions.lo-wu-last-train", "2027-01-02", "香港跨年后，金钟还能通宵坐到罗湖吗？", None),
        ("cdx_a7.corridors_decisions.border-night-buses", "2027-01-02", "元旦凌晨从港铁换车，深圳湾和皇岗各走哪站？", False),
        ("cdx_a7.corridors_decisions.forest-gate", "2027-01-03", "哈尔滨森林博物馆跨年预约码能直接进校吗？", True),
        ("cdx_a7.corridors_decisions.forest-code", "2027-01-03", "森林博物馆预约成功却看不到二维码，先查哪里？", None),
        ("cdx_a7.corridors_decisions.suzhou-park-ride", "2027-01-04", "苏州元旦自驾去苏博，停车场和回程站怎么配？", None),
        ("cdx_a7.corridors_decisions.jinji-crowd", "2027-01-04", "元旦金鸡湖音乐喷泉会加场吗？", None),
        ("cdx_a7.corridors_decisions.shaanxi-new-year-branches", "2027-01-04", "元旦傍晚到陕历博，本馆和秦汉馆几点停检？", None),
        ("cdx_a7.corridors_decisions.shaanxi-mural-choices", "2027-01-04", "元旦想看唐墓壁画展，秦汉馆的VR是同一张票吗？", None),
        ("cdx_a7.corridors_decisions.prince-kung-deadlines", "2027-01-04", "恭王府元旦赶不上，几点退票才能不算爽约？", None),
        ("cdx_a7.corridors_decisions.film-museum-floors", "2027-01-04", "元旦中国电影博物馆晚间能上四楼看展吗？", None),
        ("cdx_a7.corridors_decisions.zhihua-new-year-eve", "2027-01-04", "智化寺跨年夜音乐专场元旦还延续吗？", None),
        ("cdx_t5.transport.chongming-nanbao-solstice", "2027-01-07", "崇明南门到宝杨，冬至期间还能赶 16:30 吗", None),
        ("cdx_a5.experiences_nightlife_family.changsha-january-venues", "2027-01-10", "长沙交响乐团1月8日和9日演出在同一地点吗？", None),
    ]
    corridor_entries = []
    for idx, (eid, exp_iso, title, dv) in enumerate(notice_specs):
        entry = {
            "id": eid,
            "cities": ["beijing"],
            "evidence_type": "official_fact",
            "source_tier": "S1",
            "confidence": "high",
            "update_cadence": "event_driven",
            "checked_on": "2026-12-30",
            "expires_on": exp_iso,
            "title_zh": title,
            "title_en": f"Notice {idx}",
            "summary_zh": "元旦临时公告说明",
            "summary_en": "Holiday temporary notice",
            "applicability": {"limitations": ["仅限 2027 元旦假期有效"]},
            "conflicts": ["两份公告末班车时间差 10 分钟"] if idx == 0 else [],
            "needs_recheck_fields": ["release_time"] if idx < 2 else [],
            "sources": [{"url": "https://www.beijing.gov.cn/", "publisher": "官网", "tier": "S1"}],
        }
        if dv is not None:
            entry["dual_verified"] = dv
        corridor_entries.append(entry)
    (root / "domains" / "corridors-and-decisions" / "notices.v1.json").write_text(
        json.dumps({"version": 1, "pack_id": "codex-r2-notices", "entries": corridor_entries}, ensure_ascii=False),
        encoding="utf-8",
    )

    # 3. Two hotel ops cards pointing to the SAME hotel (`pl_bj_hotel_01`) via BOTH `main_place_id` AND `place_id`
    #    to verify strict deduplication (1/2 = 50.0%, NEVER 2/2 = 100%!).
    (root / "domains" / "hotels-homestays-and-checkin" / "hotels.v1.json").write_text(
        json.dumps({
            "version": 1,
            "pack_id": "hotels-dedup",
            "entries": [
                {
                    "id": "kb35.hotel.bj_01",
                    "cities": ["beijing"],
                    "evidence_type": "official_fact",
                    "checked_on": "2026-12-30",
                    "expires_on": "2027-06-30",
                    "title_zh": "王府井酒店操作卡 KB35",
                    "structured_facts": {"main_place_id": "pl_bj_hotel_01"},
                    "dual_verified": True,
                    "sources": [{"url": "https://www.beijing.gov.cn/", "publisher": "官网", "tier": "S1"}],
                },
                {
                    "id": "cdx_h.hotels-homestays-and-checkin.bj_01",
                    "cities": ["beijing"],
                    "evidence_type": "official_fact",
                    "checked_on": "2026-12-30",
                    "expires_on": "2027-06-30",
                    "title_zh": "王府井酒店操作卡 Codex",
                    "structured_facts": {"place_id": "pl_bj_hotel_01"},
                    "sources": [{"url": "https://www.beijing.gov.cn/", "publisher": "官网", "tier": "S1"}],
                },
            ],
        }, ensure_ascii=False),
        encoding="utf-8",
    )

    now_dec30 = int(datetime(2026, 12, 30, 12, 0, tzinfo=ZoneInfo("Asia/Shanghai")).timestamp())
    store = MemoryStore()
    auth = Auth(store, clock=lambda: now_dec30, monotonic=lambda: now_dec30)
    triage_store = knowledge_console.KbTriageStore()
    app = create_app(auth, knowledge_desk=False, facts_desk=True)
    knowledge_console.register_knowledge_console(
        app, auth, knowledge_root=root, origin=ORIGIN, triage_store=triage_store,
    )
    clients = _make_clients(app, store, now=now_dec30)
    try:
        admin, csrf = clients[Role.ADMIN]
        support, csrf_sup = clients[Role.SUPPORT]

        # Summary JSON v1.2 checks
        sj = admin.get(knowledge_console.SUMMARY_JSON_PATH).json()
        assert sj["schema_revision"] == "1.2"
        assert sj["counts"]["wgs84_cc0_places"] == 1
        assert sj["counts"]["wgs84_non_cc0_places"] == 1
        assert sj["counts"]["hotels_total"] == 2
        assert sj["counts"]["hotels_with_ops_card"] == 1  # deduplicated!
        assert sj["counts"]["expiring_72h"] == 4
        assert sj["counts"]["temp_announcements_expiring_14d"] == 15
        assert sj["counts"]["expiring_14d"] == 16  # 15 notices + 1 place (`pl_bj_osm_bad`)
        assert sj["counts"]["dual_verified_entries"] == 4
        assert sj["counts"]["dual_verified_places"] == 1
        by_city = {c["slug"]: c for c in sj["cities"]}
        assert by_city["beijing"]["hotel_cards_covered"] == 1
        assert by_city["beijing"]["hotel_cards_pct"] == 50.0
        assert by_city["pingyao"]["hotels"] == 0
        assert by_city["pingyao"]["hotel_cards_pct"] is None

        # Overview renders native <progress>, non-CC0 compliance banner, and NO nested <a> inside <a>!
        ov = admin.get(knowledge_console.PATH)
        assert ov.status_code == 200
        _assert_strict_csp_and_no_leaks(ov)
        assert '<progress class="kb-progress kb-progress-wgs84"' in ov.text
        assert '<progress class="kb-progress kb-progress-hotel"' in ov.text
        assert "非 CC0 / 疑似 ODbL 的 WGS-84 坐标" in ov.text
        assert "本城暂无主库酒店（—）" in ov.text
        assert re.search(r"<a\b[^>]*>(?:(?!</a>).)*<a\b", ov.text, re.DOTALL) is None

        # Triage tab: expiring_14d shows all 15 notices + 1 place, with 临时公告 + limitations warning + 双源交叉核验!
        tr_exp = admin.get(knowledge_console.PATH, params={"tab": "triage", "queue": "expiring_14d"})
        assert tr_exp.status_code == 200
        _assert_strict_csp_and_no_leaks(tr_exp)
        assert "临时公告 · 严禁超期沿用" in tr_exp.text
        assert "仅限 2027 元旦假期有效" in tr_exp.text
        assert "公告本身过期时，即使复核日更晚也不能继续作当期承诺" in tr_exp.text
        assert "双源交叉核验" in tr_exp.text
        assert "pl_bj_osm_bad" in tr_exp.text
        assert tr_exp.text.count("P0 72h 极急") >= 4

        # Triage conflicts queue renders inline conflict box
        tr_conf = admin.get(knowledge_console.PATH, params={"tab": "triage", "queue": "conflicts"})
        assert tr_conf.status_code == 200
        assert "kb-conflict-box" in tr_conf.text
        assert "两份公告末班车时间差 10 分钟" in tr_conf.text

        # Triage recheck queue + field filter chip
        tr_rec = admin.get(knowledge_console.PATH, params={"tab": "triage", "queue": "recheck", "field": "release_time"})
        assert tr_rec.status_code == 200
        assert "cdx_a7.corridors_decisions.jinshan-shuttle" in tr_rec.text

        # Triage missing_coords queue surfaces non-CC0 OSM alert first
        tr_mc = admin.get(knowledge_console.PATH, params={"tab": "triage", "queue": "missing_coords"})
        assert tr_mc.status_code == 200
        assert tr_mc.text.index("pl_bj_osm_bad") < tr_mc.text.index("pl_bj_hotel_02")

        # Places scopes: hotels_missing_card, hotels_with_card, wgs84_cc0 + dual_verified badge on detail
        hm = admin.get(knowledge_console.PATH, params={"tab": "places", "scope": "hotels_missing_card"})
        assert hm.status_code == 200 and "pl_bj_hotel_02" in hm.text and "pl_bj_hotel_01" not in hm.text
        pdet = admin.get(f"{knowledge_console.PATH}/place/beijing/pl_bj_hotel_01")
        assert pdet.status_code == 200 and "双源交叉核验" in pdet.text and "kb35.hotel.bj_01" in pdet.text
        pdet2 = admin.get(f"{knowledge_console.PATH}/place/beijing/pl_bj_hotel_02")
        assert pdet2.status_code == 200 and "单源待交叉核验" in pdet2.text

        # Domains tab incremental triage=conflicts & triage=dual_verified filters
        dm_dv = admin.get(knowledge_console.PATH, params={"tab": "domains", "triage": "dual_verified"})
        assert dm_dv.status_code == 200 and "kb35.hotel.bj_01" in dm_dv.text and "cdx_a7.corridors_decisions.border-night-buses" not in dm_dv.text

        # Invalid triage params -> 400; POST /admin/knowledge stays 405
        assert admin.get(knowledge_console.PATH, params={"tab": "triage", "queue": "bogus"}).status_code == 400
        assert admin.get(knowledge_console.PATH, params={"tab": "triage", "extra": "1"}).status_code == 400
        assert admin.post(knowledge_console.PATH).status_code == 405

        # KB triage ticket workflow: ADMIN creates -> claims -> resolves -> reopens; SUPPORT blocked 403!
        assert support.post(
            knowledge_console.TRIAGE_TICKETS_PATH,
            headers={"Origin": ORIGIN},
            data={
                "asset_kind": "domain_entry", "asset_id": "cdx_a7.corridors_decisions.jinshan-shuttle",
                "city_slug": "beijing", "triage_kind": "conflict", "severity": "p1_conflict",
                "summary": "conflict test", "csrf": csrf_sup,
            },
        ).status_code == 403
        res_create = admin.post(
            knowledge_console.TRIAGE_TICKETS_PATH,
            headers={"Origin": ORIGIN},
            data={
                "asset_kind": "domain_entry", "asset_id": "cdx_a7.corridors_decisions.jinshan-shuttle",
                "city_slug": "beijing", "triage_kind": "conflict", "severity": "p1_conflict",
                "summary": "核对末班车时间差异", "csrf": csrf,
            },
        )
        assert res_create.status_code == 303
        tkt = triage_store.list_tickets()[0]
        assert tkt.state == "open"
        assert admin.post(
            f"{knowledge_console.TRIAGE_TICKETS_PATH}/{tkt.ticket_id}/transition",
            headers={"Origin": ORIGIN},
            data={"action": "claim", "note": "认领处理", "csrf": csrf},
        ).status_code == 303
        assert triage_store.list_tickets()[0].state == "in_progress"
        assert admin.post(
            f"{knowledge_console.TRIAGE_TICKETS_PATH}/{tkt.ticket_id}/transition",
            headers={"Origin": ORIGIN},
            data={"action": "resolve", "note": "已以最新官方公告 22:30 为准消歧", "csrf": csrf},
        ).status_code == 303
        assert triage_store.list_tickets()[0].state == "resolved"
    finally:
        for client, _ in clients.values():
            client.close()


def test_real_repo_snapshot_v2_counts_conflicts_recheck_wgs84_and_hotels():
    snap = knowledge_console.load_knowledge_snapshot(date(2026, 12, 30))
    assert snap.counts["conflicts_entries"] >= 36
    assert snap.counts["recheck_entries"] >= 450
    assert snap.counts["wgs84_cc0_places"] > 0
    assert snap.counts["wgs84_non_cc0_places"] == 0
    assert snap.counts["hotels_total"] >= 200
    assert snap.counts["hotels_with_ops_card"] >= 200


def test_r2_p2_summary_conflicts_includes_places_and_bookings_and_triage_audit_action(tmp_path):
    root = tmp_path / "kb-r2"
    (root / "places").mkdir(parents=True)
    (root / "attractions").mkdir(parents=True)
    (root / "domains" / "rail").mkdir(parents=True)
    (root / "places" / "beijing.v1.json").write_text(
        json.dumps({
            "version": 1, "city": "beijing",
            "places": [{
                "id": "pl_bj_conflict", "city": "beijing", "category": "attraction",
                "name_zh": "冲突地点", "name_en": "Conflict Place",
                "conflicts": ["地点营业时间与官方不一致"],
                "sources": ["https://www.beijing.gov.cn/"], "checked_on": "2026-12-20",
            }],
        }, ensure_ascii=False),
        encoding="utf-8",
    )
    (root / "attractions" / "booking-rules.v1.json").write_text(
        json.dumps({
            "version": "attraction-booking-rules.1", "review_days": 30,
            "rules": [{
                "id": "beijing.conflict-booking",
                "name": {"zh": "冲突景区", "en": "Conflict Booking"},
                "city": {"zh": "北京", "en": "Beijing"},
                "requirement": "required",
                "conflicts": ["放票时间两来源差 1 小时"],
                "sources": ["https://www.beijing.gov.cn/"], "checked_on": "2026-12-20",
            }],
        }, ensure_ascii=False),
        encoding="utf-8",
    )
    (root / "domains" / "rail" / "pack.v1.json").write_text(
        json.dumps({
            "version": 1, "domain": "rail", "pack_id": "rail-p1", "generated_on": "2026-12-29",
            "entries": [{
                "id": "rail.conflict.1", "domain": "rail", "subtopic": "tickets",
                "cities": ["beijing"], "evidence_type": "official_fact", "source_tier": "S1",
                "confidence": "high", "checked_on": "2026-12-20", "expires_on": "2027-03-20",
                "title_zh": "冲突高铁", "title_en": "Conflict Rail",
                "summary_zh": "摘要", "summary_en": "Summary",
                "conflicts": ["预售天数存在差异"],
                "sources": ["https://www.12306.cn/"],
            }],
        }, ensure_ascii=False),
        encoding="utf-8",
    )

    store = MemoryStore()
    auth = Auth(store, clock=lambda: NOW, monotonic=lambda: NOW)
    triage_store = knowledge_console.KbTriageStore()
    app = create_app(auth, knowledge_desk=False, facts_desk=True)
    knowledge_console.register_knowledge_console(
        app, auth, knowledge_root=root, origin=ORIGIN, triage_store=triage_store,
    )
    clients = _make_clients(app, store)
    try:
        admin, _ = clients[Role.ADMIN]
        support, csrf_sup = clients[Role.SUPPORT]
        sj = admin.get(knowledge_console.SUMMARY_JSON_PATH).json()
        assert sj["counts"]["conflicts_entries"] == 3
        summary_conflicts = sj["triage_summary"]["conflicts"]
        assert len(summary_conflicts) == 3
        assert {item["kind"] for item in summary_conflicts} == {"domain_entry", "place", "booking"}

        # Denied transitions record the ACTUAL requested action (resolve/dismiss/reopen), not hardcoded 'claim'!
        for act in ("resolve", "dismiss", "reopen"):
            res = support.post(
                f"{knowledge_console.TRIAGE_TICKETS_PATH}/{'a' * 32}/transition",
                headers={"Origin": ORIGIN},
                data={"action": act, "note": "nope", "csrf": csrf_sup},
            )
            assert res.status_code == 403
        audit_actions = [a.action for a in triage_store.recent_audit(limit=10)]
        assert set(audit_actions) >= {"resolve", "dismiss", "reopen"}
    finally:
        for client, _ in clients.values():
            client.close()

