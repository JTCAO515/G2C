"""Local-only content desk, using the existing staff session, strict form reader and signed release service."""
from datetime import datetime, timezone
from hashlib import sha256
from html import escape
from io import BytesIO
import json

from fastapi import HTTPException, Request
from fastapi.responses import RedirectResponse, Response
from PIL import Image, ImageOps

from . import pages
from .auth import AccessDenied
from .content_release import ContentError, Conflict, ContentRelease, build_payload, create_public_app
from .content_release_protocol import RESOURCES, beijing_tile
from .store import MemoryStore, Role
from .security import USERNAME

ROOT = "/admin/content"
STATES = {"draft": "等待复核", "approved": "待发布", "published": "已发布",
          "cancelled": "已取消", "withdrawn": "已撤回"}
DEVICE = {"unknown": "尚无回执", "synced": "已同步，采用待核", "applied": "已采用"}
ROLLOUT = {"100": "1%", "1000": "10%", "5000": "50%", "10000": "100%"}
LIFETIME = {"1": "24 小时", "7": "7 天", "30": "30 天"}
MODES = {"bundle": "沿用包内插画", "palace": "故宫实景"}
DRAFT_FIELDS = ("csrf", "base", "tile", "hotel", "zh", "en", "source", "first", "rollout", "days", "reason")


def _palace() -> bytes:
    """A second local image from the existing Beijing photo library. No upload or user-selected path."""
    photo = RESOURCES / "LioSignInPhotos.xcassets/SignInPhoto-forbidden.imageset/forbidden.jpg"
    with Image.open(photo) as src, Image.open(BytesIO(beijing_tile())) as tile:
        image = ImageOps.fit(src.convert("RGB"), tile.size, method=Image.Resampling.LANCZOS)
        image.info.clear()
        output = BytesIO()
        image.save(output, format="PNG")
        return output.getvalue()


def _stamp(seconds: int) -> str:
    return datetime.fromtimestamp(seconds, timezone.utc).strftime("%Y-%m-%d %H:%M UTC")


def _select(name, options, label, selected=""):
    safe = {escape(k, quote=True): escape(v) for k, v in options.items()}
    return f'<label>{label}<select name="{name}">{pages.select_options(safe, selected)}</select></label>'


def _field(name, value):
    return f'<input type="hidden" name="{name}" value="{escape(str(value), quote=True)}">'


def _title(title, text):
    return f'<div class="cr-heading"><div><div class="cr-kicker">内容管理　/　北京</div><h1>{title}</h1>' \
           f'<p>{text}</p></div><span class="cr-local">本地演练 · iOS 103</span></div>'


def _record(row):
    return f'{ROOT}/{row["request_id"]}'


def _history(rows):
    items = []
    for r in rows:
        data = r["payload"]
        live = ' · 当前' if r["available"] else ''
        items.append(f'<tr><td><a href="{_record(r)}">第 {r["revision"]} 版</a>{live}</td>'
                     f'<td>{STATES[r["state"]]}</td><td>{data["rollout_bps"]/100:g}%</td>'
                     f'<td>{_stamp(r["valid_before"])}</td><td>{DEVICE[r["device"]]}</td>'
                     f'<td><code>{r["digest"][:10]}</code></td></tr>')
    if not items:
        return '<p class="cr-empty">还没有发布记录。提交一份内容预览后，可在这里跟踪审批进度。</p>'
    return ('<div class="panel table-panel"><table><thead><tr><th>版本</th><th>状态</th><th>灰度</th>'
            '<th>到期时间</th><th>设备回执</th><th>内容摘要</th></tr></thead><tbody>'
            + ''.join(items) + '</tbody></table></div>')


def _editor(session, base, hotels):
    options = {"": "保留包内资料", **hotels}
    order = {"": "沿用默认排序", **hotels}
    return f"""
    <form action="{ROOT}/preview" method="post" class="cr-editor">
      {pages.csrf_field(session.csrf)}{_field("base",base)}
      <div class="panel">
        <h2>01　北京地铁封面</h2>
        <div class="cr-photos">
          {''.join(f'<label><img alt="" src="{ROOT}/tiles/{k}"><span><input type="radio" name="tile" value="{k}" {"checked" if k=="bundle" else ""}>{v}</span></label>' for k,v in MODES.items())}
        </div>
        <h2>02　酒店简介</h2>
        {_select("hotel",options,"更新一家酒店")}
        <div class="cr-columns">
          <label>中文简介<textarea name="zh" maxlength="280" rows="3"></textarea></label>
          <label>English<textarea name="en" maxlength="280" rows="3" lang="en"></textarea></label>
        </div>
        <label>已核实的来源编号<input name="source" maxlength="64" pattern="[a-z0-9_-]{{1,64}}"></label>
        <p class="muted">只更新已收录酒店的介绍。更改时中英文及来源须齐全。保留包内资料时请留空。</p>
        <h2>03　推荐顺序</h2>
        {_select("first",order,"智能排序的首位酒店")}
        <small>其余酒店沿用原顺序，用户手动筛选和按名称排序优先。</small>
      </div>
      <aside class="panel">
        <h2>发布范围</h2>
        <p>北京 · 内部渠道 · 仅 Build 103</p>
        {_select("rollout",ROLLOUT,"灰度比例","1000")}
        {_select("days",LIFETIME,"有效期（从提交时算起）","1")}
        {_select("reason", {"update":"内容更新", "correction":"资料纠错"}, "变更理由")}
        <p>当前基线 <b>v{base}</b>。新清单完整替换上版内容。未设的项目恢复包内值。</p>
        <button type="submit">生成预览并提交复核</button>
        <p class="muted">通过另一名管理员复核后才能发布。此演练不会更改香港服务或 102。</p>
      </aside>
    </form>"""


def _preview(data, hotels, tile_url):
    if data is None:
        return f'<img class="cr-tile" src="{ROOT}/tiles/bundle" alt="随包插画"><p>默认使用随 App 安装的资料与排序。</p>'
    image = f'<img class="cr-tile" src="{tile_url}" alt="北京地铁贴图">' if tile_url else ''
    tile = ' · ' + data["metro_tile"]["sha256"][:12] if data["metro_tile"] else ''
    parts = [image, f'<p>地铁贴图{tile}</p>']
    for hotel in data["hotels"]:
        parts.append(f'<h3>{escape(hotels[hotel["id"]])}</h3>'
                     f'<p>{escape(hotel["intro_short_zh"])}</p><p lang="en">{escape(hotel["intro_short_en"])}</p>'
                     f'<small>来源 {escape(hotel["source"])} · 截至 {_stamp(hotel["valid_until"])}</small>')
    if not data["hotels"]:
        parts.append('<p>酒店简介沿用包内资料</p>')
    order = ' → '.join(escape(hotels[key]) for key in data["stay_order"])
    parts.append('<p>推荐顺序　' + (order or '默认排序') + '</p>')
    parts.append(f'<p>灰度 {data["rollout_bps"]/100:g}% · 清单截至 {_stamp(data["expires_at"])}</p>')
    return ''.join(parts)

def _number(value):
    if not value.isascii() or not value.isdecimal() or len(value) > 10:
        raise ContentError("revision")
    return int(value)


def _draft(service, token, csrf, form, now, hotels, tiles):
    revision = _number(form["base"])
    if form["tile"] not in MODES or form["rollout"] not in ROLLOUT or form["days"] not in LIFETIME:
        raise ContentError("target")
    expires = now + 86400 * int(form["days"])
    hotel, first = form["hotel"], form["first"]
    entries = []
    if hotel in hotels:
        entries.append(dict(id=hotel, intro_short_zh=form["zh"].strip(), intro_short_en=form["en"].strip(),
                            source=form["source"].strip(), verified_at=now, valid_until=expires))
    elif hotel or any(form[key] for key in ("zh", "en", "source")):
        raise ContentError("hotel")
    if first and first not in hotels:
        raise ContentError("order")
    order = [first] + [key for key in hotels if key != first] if first else []
    png = tiles["palace"] if form["tile"] == "palace" else None
    if not png and not order and not entries:
        raise ContentError("empty")
    data = build_payload(revision=revision + 1, issued_at=now, expires_at=expires,
                         rollout_bps=int(form["rollout"]), hotels=entries, stay_order=order, png=png)
    return service.draft(token, csrf, expected_revision=revision, payload=data, png=png, reason=form["reason"])


def _actions(row, session, catalog, history, allowed):
    rev = catalog["revision"]
    buttons = []
    common = pages.csrf_field(session.csrf) + _field("digest", row["digest"])
    def action(key, label):
        buttons.append(f'<form method="post" action="{_record(row)}/{key}">{common}'
                       f'<button type="submit">{label}</button></form>')

    if row["state"] in ("draft", "approved"):
        if row["expected_revision"] != rev:
            buttons.append('<p role="alert">基线已变化，请重新预览。</p>')
        elif row["state"] == "draft" and allowed(session.username, "approve") and session.username != row["author"]:
            action("approve", "复核通过")
        elif row["state"] == "approved" and allowed(session.username, "publish"):
            action("publish", "确认发布到本地")
        if row["author"] == session.username:
            action("cancel", "取消申请")
    elif row["state"] == "published" and row["revision"] == rev:
        if allowed(session.username, "withdraw") and row["available"]:
            action("withdraw", "停止分发")
    if row["revision"] == rev and row["state"] in ("published", "withdrawn") and allowed(session.username, "draft"):
        choices = {"0": "包内内容"}
        for earlier in history:
            if earlier["revision"] < rev and earlier["state"] == "published":
                choices[str(earlier["revision"])] = f'第 {earlier["revision"]} 版'
        buttons.append(f'<form method="post" action="{ROOT}/rollback">{pages.csrf_field(session.csrf)}'
                       f'{_field("base",rev)}{_select("target",choices,"回滚目标")}'
                       '<button type="submit">新建回滚申请</button></form>')
    return '<div class="cr-actions">' + ''.join(buttons) + '</div>'


def _details(row, session, catalog, history, allowed, hotels, tiles):
    def display(data):
        if not data:
            return _preview(None, hotels, "")
        tile = data["metro_tile"]
        name = 'bundle' if tile is None else 'palace'
        # Never illustrate a different digest as the one the operator is approving.
        if tile and sha256(tiles[name]).hexdigest() != tile["sha256"]:
            raise ContentError("image")
        return _preview(data, hotels, ROOT + '/tiles/' + name)
    reason = {"update":"内容更新", "correction":"资料纠错", "rollback":"版本回滚"}[row["reason"]]
    labels = {"metro_tile": "地铁贴图", "hotels": "酒店简介", "stay_order": "推荐排序"}
    changes = [labels[key] for key in row["changes"]]
    stopped = {"withdrawn": "已撤回", "expired": "已过期"}.get(row["baseline_state"])
    if stopped:
        changes.insert(0, f"基线{stopped}，本次恢复分发")
    diff = "、".join(changes) or "内容无变化"
    return f"""
      <a href="{ROOT}">‹ 返回内容发布</a>
      {_title('第 ' + str(row["revision"]) + ' 版 · ' + reason, STATES[row["state"]])}
      <section class="panel cr-info">
        <p><b>变更范围</b>　{diff}</p>
        <p>申请人 <b>{escape(row["author"])}</b>　复核人 <b>{escape(row["reviewer"] or '未复核')}</b>
        分发状态 <b>{'当前可用' if row["available"] else '不可用'}</b>
        设备 <b>{DEVICE[row["device"]]}</b></p>
        <p>清单摘要 <code>{row["digest"]}</code></p>
        <small>提交于 {_stamp(row["created_at"])}　审批截至 {_stamp(row["review_until"])}</small>
      </section>
      <div class="cr-columns cr-review">
        <section class="panel"><h2>基线 · v{row["expected_revision"]}</h2>{display(row['before'])}</section>
        <section class="panel"><h2>本次内容 · v{row["revision"]}</h2>{display(row['payload'])}</section>
      </div>
      {_actions(row,session,catalog,history,allowed)}
      <p class="muted">停止分发不会清除离线设备缓存。设备采用结果以有效回执为准。</p>
    """


def register_content_console(app, auth, origin, editor: str, reviewer: str):
    """Attach the desk to a local MemoryStore only. The public feed never serves administration routes."""
    from .app import read_form, session_token

    if (type(auth.store) is not MemoryStore or not USERNAME.fullmatch(editor)
            or not USERNAME.fullmatch(reviewer) or editor == reviewer):
        raise ValueError("distinct local test administrators required")

    def allowed(user, action):
        return user == reviewer if action == "approve" else user == editor and action in ("draft", "publish", "withdraw")

    service = ContentRelease(auth, allowed=allowed)
    tiles = {"bundle": beijing_tile(), "palace": _palace()}
    source = json.loads((RESOURCES / "LioPlaces.v1.json").read_bytes())
    hotels = {p["id"]:p["name_zh"] for p in source["places"] if p["city"] == "beijing" and p["category"] == "hotel"}

    def access(request, csrf=None):
        token = session_token(request)
        session = auth.require_session(token, role=Role.ADMIN, csrf=csrf)
        if session.username not in (editor, reviewer):
            raise AccessDenied
        return token, session

    def render(title, body, session):
        result = pages.page(title, '<section class="cr">' + body + '</section>', session=session)
        result.headers["Content-Security-Policy"] = pages.CSP + "; img-src 'self'"
        return result

    @app.get(ROOT)
    def home(request: Request):
        token, session = access(request)
        catalog = service.catalog(token)
        history = service.history(token)
        active = next((r for r in history if r["available"]), None)
        headline = f'第 {catalog["revision"]} 版可分发' if active else '当前无可分发的远程版本'
        intro = _title("内容发布", headline + " · 设备" + (DEVICE[active["device"]] if active else "尚无回执"))
        detail = _editor(session, catalog["revision"], hotels) if allowed(session.username, "draft") else ""
        body = intro + '<h2>发布记录</h2>' + _history(history) + detail
        return render("内容发布", body, session)

    @app.get(ROOT + "/tiles/{name}")
    def tile(name: str, request: Request):
        access(request)
        if name not in tiles:
            raise HTTPException(404)
        return Response(content=tiles[name], media_type="image/png")

    @app.get(ROOT + "/{request_id}")
    def detail(request_id: str, request: Request):
        token, session = access(request)
        try:
            row = service.preview(token, request_id)
            body = _details(row, session, service.catalog(token), service.history(token), allowed, hotels, tiles)
        except ContentError:
            raise HTTPException(409, "无法确认版本信息，请返回发布记录核对。") from None
        return render("版本复核", body, session)

    async def transition(request, names, operation):
        form = await read_form(request, origin, ("csrf", *names))
        token, session = access(request, form["csrf"])
        try:
            row = operation(token, session.csrf, form)
        except Conflict:
            return pages.page("申请已变化", f'<p role="alert">申请或有效期已变化，请重新查看。</p><a href="{ROOT}">回到发布记录</a>',
                              session=session, status=409)
        except ContentError:
            return pages.page("资料校验未通过", f'<p role="alert">请核对更新内容、来源编号和有效期。</p><a href="{ROOT}">返回检查</a>',
                              session=session, status=400)
        return RedirectResponse(_record(row), status_code=303)

    @app.post(ROOT + "/preview")
    async def submit(request: Request):
        return await transition(request, DRAFT_FIELDS[1:], lambda token, csrf, form:
            _draft(service, token, csrf, form, int(auth.clock()), hotels, tiles))

    @app.post(ROOT + "/rollback")
    async def rollback(request: Request):
        return await transition(request, ("base", "target"), lambda token, csrf, form:
            service.rollback(token, csrf, expected_revision=_number(form["base"]), target_revision=_number(form["target"])))

    operations = {"approve":service.approve, "publish":service.publish, "cancel":service.cancel, "withdraw":service.withdraw}

    @app.post(ROOT + "/{request_id}/{action}")
    async def decide(request_id: str, action: str, request: Request):
        if action not in operations:
            raise HTTPException(404)
        return await transition(request, ("digest",), lambda token, csrf, form:
            operations[action](token, csrf, request_id, digest=form["digest"]))

    return create_public_app(service), service.public_key
