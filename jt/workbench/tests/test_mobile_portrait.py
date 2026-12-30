"""Mobile portrait (375px-430px) responsiveness, CSP, drawer, and asset checks for jt/workbench (#3609)."""

from __future__ import annotations

import base64
import hashlib
from pathlib import Path
import re
import unittest

from fastapi.testclient import TestClient

from jt.workbench import pages
from jt.workbench.app import SESSION_COOKIE, create_app
from jt.workbench.auth import Auth
from jt.workbench.billing_console import BillingStore
from jt.workbench.concierge_client import ConciergeAuditStore
from jt.workbench.early_access import EarlyAccessStore
from jt.workbench.experiments_console import ExperimentsStore
from jt.workbench.feedback_client import FeedbackAuditStore
from jt.workbench.growth_console import GrowthStore
from jt.workbench.hot_switch_client import HotSwitchStore
from jt.workbench.knowledge_console import KbTriageStore
from jt.workbench.margin_console import MarginStore
from jt.workbench.picks_store import PicksStore
from jt.workbench.security import new_token, token_digest
from jt.workbench.store import Account, MemoryStore, Role, Session


WORKBENCH_DIR = Path(__file__).resolve().parents[1]
ORIGIN = "https://127.0.0.1:8443"
NOW = 1_798_000_000  # 2026-12-23 UTC+8


class MobilePortraitTest(unittest.TestCase):
    def _build_client(self, *, role: Role | None = Role.ADMIN) -> TestClient:
        store = MemoryStore()
        auth = Auth(store, clock=lambda: NOW, monotonic=lambda: NOW)
        ea_store = EarlyAccessStore()
        app = create_app(
            auth,
            picks=PicksStore(),
            demo_routes=True,
            facts_desk=True,
            early_access_store=ea_store,
            feedback_audit_store=FeedbackAuditStore(),
            hot_switch_store=HotSwitchStore(),
            concierge_audit_store=ConciergeAuditStore(),
            growth_store=GrowthStore(early_access_store=ea_store),
            billing_store=BillingStore(),
            margin_store=MarginStore(),
            experiments_store=ExperimentsStore(),
            kb_triage_store=KbTriageStore(),
        )
        client = TestClient(app, base_url=ORIGIN, follow_redirects=False)
        if role is not None:
            username = f"u_{role.value}"
            store.save_account(Account(username, role))
            tok, csrf = new_token(), new_token()
            store.save_session(token_digest(tok), Session(username, role, csrf, NOW + 7200, NOW + 900))
            client.cookies.set(SESSION_COOKIE, tok)
        return client

    def _assert_csp_and_no_inline_code(self, response, *, allow_script: bool = False) -> None:
        csp = response.headers["content-security-policy"]
        self.assertIn("default-src 'none'", csp)
        self.assertNotIn("'unsafe-inline'", csp)
        style_match = re.search(r"<style>(.*?)</style>", response.text, re.DOTALL)
        self.assertIsNotNone(style_match)
        expected_hash = base64.b64encode(hashlib.sha256(style_match.group(1).encode("utf-8")).digest()).decode()
        self.assertIn(f"style-src 'sha256-{expected_hash}'", csp)
        self.assertIsNone(re.search(r'\sstyle\s*=', response.text, re.IGNORECASE))
        if not allow_script:
            self.assertNotIn("script-src", csp)
            self.assertNotIn("<script", response.text.lower())

    def test_viewport_and_safe_area_tokens(self) -> None:
        self.assertIn("env(safe-area-inset-top)", pages.STYLE)
        self.assertIn("env(safe-area-inset-bottom)", pages.STYLE)
        self.assertIn("env(safe-area-inset-left)", pages.STYLE)
        self.assertIn("env(safe-area-inset-right)", pages.STYLE)
        self.assertIn("viewport-fit=cover", pages.page("t", "<p>ok</p>").body.decode("utf-8"))

    def test_all_css_avoid_unbounded_minmax_and_enforce_mobile_touch_and_input_size(self) -> None:
        css_files = sorted(WORKBENCH_DIR.glob("*.css"))
        self.assertTrue(css_files)
        minmax_px = re.compile(r"minmax\(\s*(\d+)px\s*,")
        for css_path in css_files:
            text = css_path.read_text(encoding="utf-8")
            self.assertIn(text.strip()[:40], pages.STYLE, msg=f"{css_path.name} missing from pages.STYLE")
            for match in minmax_px.finditer(text):
                size = int(match.group(1))
                self.assertLessEqual(
                    size,
                    200,
                    msg=f"{css_path.name} has unbounded {match.group(0)} without min(100%, ...)",
                )
        self.assertRegex(pages.STYLE, re.compile(r"@media\s*\(max-width:\s*880px\).*?font-size:\s*16px", re.DOTALL))
        self.assertIn("min-height: 44px;", pages.STYLE)
        self.assertIn("-webkit-overflow-scrolling: touch;", pages.STYLE)
        self.assertIn("overflow-wrap: anywhere;", pages.STYLE)

    def test_dockerfile_packages_all_static_assets(self) -> None:
        dockerfile = (WORKBENCH_DIR / "Dockerfile").read_text(encoding="utf-8")
        self.assertIn("jt/workbench/*.py", dockerfile)
        self.assertIn("jt/workbench/*.css", dockerfile)
        self.assertIn("jt/workbench/*.js", dockerfile)
        for js_path in sorted(WORKBENCH_DIR.glob("*.js")):
            self.assertEqual(js_path.name, "alerts.js")
        queue_py = (WORKBENCH_DIR / "queue_pages.py").read_text(encoding="utf-8")
        self.assertIn('with_name("alerts.js")', queue_py)

    def test_login_page_has_viewport_and_no_authenticated_drawer(self) -> None:
        with self._build_client(role=None) as client:
            res = client.get("/login")
        self.assertEqual(res.status_code, 200)
        self.assertIn('viewport-fit=cover', res.text)
        self.assertNotIn('id="wb-nav-toggle"', res.text)
        self.assertNotIn('class="wb-sidebar"', res.text)
        self._assert_csp_and_no_inline_code(res)

    def test_authenticated_routes_render_collapsible_drawer_csp_and_scrollable_tables(self) -> None:
        admin_routes = (
            ("/", False),
            ("/admin/knowledge", False),
            ("/admin/knowledge?tab=triage", False),
            ("/admin/picks", False),
            ("/admin/picks/corrections", False),
            ("/admin/facts", False),
            ("/admin/early-access", False),
            ("/admin/server-switches", False),
            ("/admin/feedback", False),
            ("/admin/growth", False),
            ("/admin/billing", False),
            ("/admin/commerce", False),
            ("/admin/commerce/margin", False),
            ("/admin/experiments", False),
            ("/admin/concierge", False),
            ("/admin/beta-users", False),
            ("/admin/beta-users/abc123def456", False),
            ("/admin/accounts", False),
            ("/admin/audit", False),
        )
        ops_routes = (
            ("/queue", True),
            ("/cases", False),
            ("/operations", False),
            ("/operations/leads", False),
        )
        for role, routes in ((Role.ADMIN, admin_routes), (Role.OPS, ops_routes)):
            with self._build_client(role=role) as client:
                for path, allow_script in routes:
                    with self.subTest(role=role.value, path=path):
                        res = client.get(path)
                        self.assertEqual(res.status_code, 200, msg=f"{path} returned {res.status_code}")
                        self.assertIn("viewport-fit=cover", res.text)
                        self.assertIn('id="wb-nav-toggle"', res.text)
                        self.assertIn('class="wb-menu-btn"', res.text)
                        self.assertIn('class="wb-nav-backdrop"', res.text)
                        self.assertIn('class="wb-nav-close"', res.text)
                        self.assertIn('class="wb-sidebar"', res.text)
                        self.assertIn('aria-current="page"', res.text)
                        if path == "/admin/commerce/margin":
                            body_only = res.text.split("</style>", 1)[-1]
                            self.assertEqual(
                                body_only.count('aria-current="page"'),
                                1,
                                msg="/admin/commerce/margin must highlight exactly 1 sidebar nav item",
                            )
                            self.assertIn('href="/admin/commerce/margin" aria-current="page"', body_only)
                            self.assertNotIn('href="/admin/commerce" aria-current="page"', body_only)
                        self._assert_csp_and_no_inline_code(res, allow_script=allow_script)
                        table_count = res.text.count("<table")
                        if table_count:
                            scroll_wrappers = res.text.count('class="wb-table-scroll"') + res.text.count("table-panel")
                            self.assertGreaterEqual(scroll_wrappers, table_count, msg=f"{path} has unwrapped table")


if __name__ == "__main__":
    unittest.main()
