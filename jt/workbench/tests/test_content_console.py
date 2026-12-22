"""Exercise the staff console with two independent test accounts and a separate read-only feed."""
from base64 import b64decode
from hashlib import sha256
import json
import re

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from fastapi.testclient import TestClient
import pytest

from jt.workbench.app import SESSION_COOKIE, create_app
from jt.workbench.auth import Auth
from jt.workbench.content_console import ROOT
from jt.workbench.security import new_token, token_digest
from jt.workbench.store import Account, MemoryStore, Role, Session

ORIGIN = "https://127.0.0.1:8443"
NOW = 1797825600
FEED = "/v1/app-content/beijing.json"
DATA = dict(base="0", days="1", rollout="1000", hotel="pl_bj_haidianyalexuan",
            zh="近地铁，适合步行游览。", en="A short walk to the subway.", source="local-check-1",
            first="pl_bj_huaerdaofu", tile="palace", reason="update")


@pytest.fixture
def desk():
    auth = Auth(MemoryStore(), clock=lambda: NOW, monotonic=lambda: NOW)
    app = create_app(auth, content_actors=("editor", "review"), review_rehearsal=True)
    feed, public_key = app.state.content_feed, app.state.content_public_key
    clients = {}
    for user, role in (("editor", Role.ADMIN), ("review", Role.ADMIN),
                       ("unrelated", Role.ADMIN), ("operator", Role.OPERATOR)):
        auth.store.save_account(Account(user, role))
        token, csrf = new_token(), new_token()
        auth.store.save_session(token_digest(token), Session(user, role, csrf, NOW+3600, NOW+900))
        c = TestClient(app, base_url=ORIGIN, follow_redirects=False)
        c.cookies.set(SESSION_COOKIE, token)
        clients[user] = c, csrf
    with TestClient(feed) as public:
        yield clients, public, Ed25519PublicKey.from_public_bytes(public_key), auth
    for c, _ in clients.values():
        c.close()


def post(user, path, data, origin=ORIGIN):
    c, csrf = user
    return c.post(path, data={"csrf": csrf, **data}, headers={"Origin": origin})


def draft(clients):
    first = post(clients["editor"], ROOT+"/preview", DATA)
    assert first.status_code == 303
    ref = first.headers["location"]
    page = clients["review"][0].get(ref)
    assert page.status_code == 200
    assert DATA["zh"] in page.text and DATA["en"] in page.text and "复核通过" in page.text
    assert "确认发布到本地" not in page.text
    digest = re.search(r'name="digest" value="([a-f0-9]{64})"', page.text)[1]
    return ref, {"digest":digest}


def test_signed_city_update_and_new_revision_rollback(desk):
    c, public, key, _ = desk
    editor, reviewer = c["editor"], c["review"]
    assert ROOT in editor[0].get("/").text
    page = editor[0].get(ROOT)
    assert page.status_code == 200 and "本地演练" in page.text and "iOS 103" in page.text
    assert "img-src 'self'" in page.headers["content-security-policy"]
    assert "no-store" in page.headers["cache-control"]
    assert "故宫实景" in page.text and "酒店简介" in page.text
    assert public.get(ROOT).status_code == 404
    assert public.get(FEED).status_code == 404
    ref, checks = draft(c)
    assert post(editor, ref+"/approve", checks).status_code == 403
    assert post(editor, ref+"/publish", checks).status_code == 409
    assert post(reviewer, ref+"/approve", checks).status_code == 303
    assert public.get(FEED).status_code == 404
    assert post(editor, ref+"/publish", checks).status_code == 303
    result = public.get(FEED).json()
    raw = b64decode(result["payload"])
    key.verify(b64decode(result["signature"]), raw)
    version = json.loads(raw)
    assert version["revision"] == 1 and version["hotels"][0]["id"] == DATA["hotel"]
    assert version["stay_order"][0] == DATA["first"] and version["rollout_bps"] == 1000
    asset = version["metro_tile"]["sha256"]
    path = f"/v1/app-content/assets/{asset}.png"
    image = public.get(path)
    assert image.status_code == 200 and sha256(image.content).hexdigest() == asset
    assert editor[0].get(ROOT+"/tiles/palace").content == image.content
    assert "尚无回执" in editor[0].get(ref).text
    assert post(editor,ROOT+"/preview", DATA).status_code == 409
    rollback = post(editor,ROOT+"/rollback",dict(base="1",target="0"))
    assert rollback.status_code == 303
    reverse = rollback.headers["location"]
    html = reviewer[0].get(reverse).text
    assert "版本回滚" in html
    rollback_id = dict(digest=re.search(r'name="digest" value="([a-f0-9]{64})"',html)[1])
    assert post(reviewer,reverse+"/approve",rollback_id).status_code == 303
    assert post(editor,reverse+"/publish",rollback_id).status_code == 303
    reverted = json.loads(b64decode(public.get(FEED).json()["payload"]))
    assert reverted["revision"] == 2 and reverted["hotels"] == [] and reverted["stay_order"] == []
    assert reverted["metro_tile"] is None and public.get(path).status_code == 404


def test_requests_are_account_and_origin_bound(desk):
    c, public, _, auth = desk
    editor, reviewer = c["editor"], c["review"]
    for user in ("unrelated","operator"):
        assert c[user][0].get(ROOT).status_code == 403
        assert c[user][0].get(ROOT+"/tiles/palace").status_code == 403
    assert post(editor,ROOT+"/preview",dict(DATA,csrf="bad")).status_code == 403
    assert post(editor,ROOT+"/preview",DATA,origin="https://wrong.invalid").status_code == 403
    for change in (dict(role="admin"),dict(zh="<script>"),dict(first="other"),dict(rollout="0"),
                   dict(tile="https://invalid"),dict(reason="other"),dict(base="-1"),dict(source="")):
        assert post(editor,ROOT+"/preview",dict(DATA,**change)).status_code == 400
    ref, checks = draft(c)
    assert post(reviewer, ref+"/approve", dict(digest="0"*64)).status_code == 409
    assert post(reviewer, ref+"/approve", checks).status_code == 303
    auth.store.save_account(Account("review",Role.ADMIN,enabled=False))
    assert post(editor, ref+"/publish", checks).status_code == 403
    assert public.get(FEED).status_code == 404
    assert post(editor,ref+"/cancel",checks).status_code == 303
    assert public.get(FEED).status_code == 404


def test_dashboard_links_and_local_rehearsal_isolation(desk):
    clients, public, _, auth = desk
    editor = clients["editor"][0]
    page = editor.get("/")
    assert all(f'href="{path}"' in page.text for path in (ROOT, "/admin/server-switches", "/admin/app-review"))
    assert "上架准备" in page.text
    assert editor.get("/admin/app-review").status_code == 200
    assert clients["operator"][0].get("/admin/app-review").status_code == 403
    assert public.get("/admin/app-review").status_code == 404
    private_defaults = TestClient(create_app(auth), base_url=ORIGIN)
    assert private_defaults.get(ROOT).status_code == 404
    assert private_defaults.get("/admin/app-review").status_code == 404
    from jt.workbench.app import ProxyEntry
    with pytest.raises(ValueError):
        create_app(auth, proxy=ProxyEntry("demo.invalid", lambda: None), review_rehearsal=True)
    with pytest.raises(ValueError):
        create_app(auth, proxy=ProxyEntry("demo.invalid", lambda: None), content_actors=("editor","review"))
    with pytest.raises(ValueError):
        create_app(auth, content_actors=("editor","editor"))


def test_republish_same_tile_discloses_withdrawn_baseline(desk):
    clients, public, _, _ = desk
    editor, reviewer = clients["editor"], clients["review"]
    tile = dict(DATA, hotel="", first="", zh="", en="", source="")
    ref = post(editor, ROOT+"/preview", tile).headers["location"]
    page = reviewer[0].get(ref).text
    digest = {"digest": re.search(r'name="digest" value="([a-f0-9]{64})"', page)[1]}
    for user, action in [(reviewer, "approve"), (editor, "publish"), (editor, "withdraw")]:
        assert post(user, ref+"/"+action, digest).status_code == 303
    assert public.get(FEED).status_code == 404
    next_ref = post(editor, ROOT+"/preview", dict(tile, base="1")).headers["location"]
    preview = reviewer[0].get(next_ref).text
    assert "基线 · v1" in preview and "已撤回" in preview
    assert "恢复分发" in preview and "内容无变化" not in preview
