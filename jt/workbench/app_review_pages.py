"""Escaped workbench views for the App Store preparation dossier."""

import base64
import hashlib
from datetime import date
from html import escape

from fastapi.responses import HTMLResponse

from . import pages
from .app_review_model import (
    BASE, CHANGES, CHECKS, MAIL, MARKETS, NEXT, NOTICES, RESULTS, SECTIONS,
    SOURCES, STAGES, TOPICS, Board, Record, Scope, checks,
)
from .app_review_sources import Materials
from .store import Session


ROOT = "/admin/app-review"
COPY = """document.querySelectorAll('.ar-copy button').forEach(button => {
  button.onclick = async () => {
    const field = button.parentElement.querySelector('textarea');
    field.select();
    try {
      await navigator.clipboard.writeText(field.value);
      button.textContent = '已复制';
    } catch {
      button.textContent = '已选中，请手动复制';
    }
  };
});"""
COPY_HASH = base64.b64encode(hashlib.sha256(COPY.encode()).digest()).decode()
OUTCOMES = {"confirmed": "已核回执", "unknown": "未知，等待回读", "absent": "回读确认未发生"}
TITLES = {"scope": "候选快照", "receipt": "E3 / E4 操作回执", "mailbox": "审核来信", "notice": "异常处置"}
DOCUMENTS = {"store": ("01",), "privacy": ("02", "03"), "markets": ("03",), "products": ("06",),
             "mail": ("04", "06"), "tests": ("05",), "overview": ("06",)}


def section_for(group: str) -> str:
    if group in SECTIONS:
        return group
    if group.startswith("sku"):
        return "products"
    if group == "mailbox":
        return "mail"
    if group in ("receipt", "notice"):
        return "release"
    return "markets"


def title(group: str) -> str:
    if group.startswith("sku"):
        return "订阅商品 " + group[3:]
    if group.startswith("live"):
        return MARKETS[group[4:]] + " · 放行后"
    if group in MARKETS:
        return MARKETS[group] + " · " + group
    return TITLES[group] if group in TITLES else SECTIONS[group]


def link(section: str, text: str, anchor: str = "") -> str:
    return f'<a href="{ROOT}/{section}{anchor}">{escape(text)}</a>'


def copy_field(label: str, value: str) -> str:
    rows = min(12, max(2, 1 + len(value) // 30 + value.count("\n")))
    return f'''<div class="ar-copy"><label>{escape(label)}
        <textarea readonly rows="{rows}">{escape(value)}</textarea></label>
        <small>{len(value)} 字符 · {len(value.encode())} UTF-8 字节</small>
        <button type="button" class="secondary">复制</button></div>'''


def bilingual(materials: Materials) -> str:
    columns = []
    for locale, fields in materials.fields.items():
        column = "".join(copy_field(label, value) for label, value in fields.items())
        columns.append(f"<section><h3>{locale}</h3>{column}</section>")
    return ('<p class="error">仅供核对。请检查条件、占位和链接，替换后重新计数。</p>'
            f'<div class="ar-columns">{"".join(columns)}</div>')


def notes(materials: Materials) -> str:
    drafts = [copy_field(label + " · 含订阅及注销增补", body) for label, body in materials.notes.items()]
    return ('<p>两稿选一，替换所有括号，复核路径及 4,000 字节上限。</p>'
            f'<div class="ar-columns">{"".join(drafts)}</div>')


def document(number: str, materials: Materials) -> str:
    heading, body = materials.docs[number].split("\n", 1)
    fragments = []
    for block in body.strip().split("\n\n"):
        if block.startswith("|"):
            rows = []
            for i, line in enumerate(block.splitlines()):
                if i == 1:
                    continue
                tag = "th" if i == 0 else "td"
                cells = "".join(f"<{tag}>{escape(cell.strip())}</{tag}>" for cell in line.strip("|").split("|"))
                rows.append(f"<tr>{cells}</tr>")
            fragments.append(f'<div class="ar-table"><table>{"".join(rows)}</table></div>')
        elif block.startswith("##"):
            fragments.append(f'<h3>{escape(block.lstrip("# "))}</h3>')
        else:
            fragments.append(f'<p>{escape(block)}</p>')
    return (f'<details class="panel ar-doc"><summary>{number}　{escape(heading[2:])} · {materials.edition}</summary>'
            f'{"".join(fragments)}</details>')


def select(name: str, label: str, options: dict[str, str], selected: str = "", *, required: bool = True) -> str:
    blank = "请选择" if required else "不变"
    return (f'<label>{escape(label)}<select name="{name}"{" required" if required else ""}>'
            f'<option value="">{blank}</option>{pages.select_options(options, selected)}</select></label>')


def proof(row: Record) -> str:
    return (f"{row.proof} · {SOURCES[row.source]} · {row.time:%Y-%m-%d %H:%M:%S}"
            + (f" · 至 {row.until}" if row.until else ""))


def form(session: Session, board: Board, group: str, fields: str, *, date_label: str = "") -> str:
    if board.unknown and group in ("scope", "mailbox", "notice"):
        return '<p class="error">暂停记录，先到放行与回执页回读原操作。</p>'
    evidence = board.unknown.proof if board.unknown and group == "receipt" else ""
    deadline = f'<label>{date_label}<input type="date" name="until" required></label>' if date_label else ""
    source = {"asc": SOURCES["asc"]} if group == "receipt" else SOURCES
    return f'''<form method="post" action="{ROOT}/record/{group}" autocomplete="off">
        {pages.csrf_field(session.csrf)}<input type="hidden" name="revision" value="{board.revision}">
        {fields}<div class="ar-line">
        <label>合成证据索引<input name="proof" placeholder="E-001" value="{evidence}" required
        pattern="E-[0-9]{{3,4}}" maxlength="6"></label>
        {select("source", "模拟核对来源", source, "asc" if group == "receipt" else "")}
        {deadline}<button>记录演练结果</button></div></form>'''


def candidate(session: Session, board: Board) -> str:
    fields = f'''<div class="ar-line">
        {select("change", "复核原因", CHANGES if board.scope else {"new": CHANGES["new"]}, "new")}
        <label>版本<input name="version" placeholder="1.0" required maxlength="8"></label>
        <label>构建号<input name="build" type="number" min="103" max="99999" required></label>
        <label>源提交索引<input name="commit" required maxlength="8" placeholder="SRC-001"></label>
        <label>服务快照<input name="service" required maxlength="8" placeholder="SVC-001"></label>
        {select("count", "订阅商品数", {str(i): str(i) for i in range(1, 4)})}
        {select("sample", "地区样本", {"small": "大陆、法国、德国、美国", "extended": "含欧盟各国的扩展样本"})}
        </div>'''
    return (f'<details id="scope" class="panel"{"" if board.scope else " open"}><summary>建立演练候选 / 变更范围</summary>'
            '<p>仅用合成索引。新快照将保留历史，所有结果重新核对。样本不代表完整全球清单。</p>'
            + form(session, board, "scope", fields) + "</details>")


def checklist(session: Session, board: Board, group: str, labels: dict[str, str], today: date) -> str:
    entries = []
    gaps = []
    count = 0
    for key, label in labels.items():
        status = board.result(group, key, today)
        count += status == "PASS"
        row = board.latest.get((group, key))
        result = RESULTS.get(status, "已过期待复核")
        if status != "PASS" and group not in CHECKS:
            gaps.append(f"{label} · {result}")
        detail = f"{result} · {proof(row)}" if row else "UNRUN · 未验"
        options = {k: v for k, v in RESULTS.items() if k != "PENDING" or key == "approval"}
        if (group.startswith("sku") and key == "approval"
                and board.stage not in ("submit", "approve", "hold", "release")):
            del options["PASS"]
        name = f"{key}　{label}" if group in ("tests", "overview") else label
        control = (select(key, name, options, required=False) if board.scope
                   else f"<strong>{escape(name)}</strong>")
        entries.append(f'<div class="ar-item">{control}<small>{detail}</small></div>')
    body = "".join(entries)
    if board.scope:
        body = form(session, board, group, body, date_label="证据有效至")
    owner = "研发与验收" if group == "tests" else "JT"
    hint = f'<small>　{escape("、".join(gaps))}</small>' if gaps else ""
    return (f'<details id="{group}" class="panel"{" open" if group in CHECKS else ""}>'
            f'<summary>{title(group)} · {count}/{len(labels)} 通过 · {owner}{hint}</summary>{body}</details>')


def communication(session: Session, board: Board) -> str:
    letter = board.letter
    status = "暂无演练来信"
    if letter:
        status = f'{TOPICS[letter.values["topic"]]} · {MAIL[letter.values["state"]]} · {proof(letter)}'
    fields = (select("topic", "指南与脱敏摘要", TOPICS) + select("state", "进度", MAIL))
    body = (form(session, board, "mailbox", fields, date_label="来信截止日")
            if board.stage in ("submit", "reject") else "演练提交后可登记来信。")
    return (f'<h2 id="mailbox">审核沟通</h2><p>{status}</p><p>按问题逐件登记，草稿见 04。附件仅记合成索引。</p>{body}'
            f"<h2>审核备注</h2>{notes(board.materials)}")


def receipts(session: Session, board: Board) -> str:
    stages = NEXT[board.stage]
    outcomes = {k: OUTCOMES[k] for k in ("confirmed", "unknown")}
    alert = ""
    if board.unknown:
        stages = (board.unknown.values["stage"],)
        outcomes = {k: OUTCOMES[k] for k in ("confirmed", "absent")}
        alert = f'<p class="error">结果未知 · 按 {board.unknown.proof} 回读原操作，不要重发。</p>'
    body = ""
    if board.scope:
        if stages:
            fields = (select("stage", "模拟 JT 操作 / Apple 回执", {k: STAGES[k] for k in stages})
                      + select("outcome", "回读结果", outcomes))
            body = form(session, board, "receipt", fields)
        key = "resolved" if board.incident else "incident"
        body += '<h3 id="notice">异常处置</h3>' + form(session, board, "notice", select("state", "异常管理", {key: NOTICES[key]}))
    return (f'<h2 id="receipt">E3 / E4 · {STAGES[board.stage]}</h2>{alert}<p>{escape(board.materials.tests["E3"])}</p>'
            f'<p>{escape(board.materials.tests["E4"])}</p>{body}')


def progress(board: Board, today: date) -> str:
    if board.stage != "release":
        return "尚无放行回执"
    markets = board.scope.markets
    visible = sum(board.result("live" + code, "visible", today) == "PASS" for code in markets)
    complete = sum(all(board.result(g, key, today) == "PASS" for key in labels)
                   for g, labels in board.scope.groups(board.materials, True).items() if g.startswith("live"))
    state = "全部样本可用" if complete == len(markets) else "仍有缺项"
    if 0 < visible < len(markets):
        state = "部分可见"
    if board.blockers(today, release=True):
        state = "有阻塞，需复核"
    return f"{state} · 可见 {visible}/{len(markets)} · 下载、首登及购买均通过 {complete}/{len(markets)}"


def blockers(board: Board, today: date, release: bool) -> str:
    missing = board.blockers(today, release=release)
    rows = []
    for group, reasons in missing.items():
        target = link(section_for(group), title(group), "#" + group)
        rows.append(f'<li>{target}　{escape("、".join(reasons))}</li>')
    name = "放行" if release else "提审"
    count = sum(map(len, missing.values()))
    return (f'<details><summary>演练{name}前核对 · {count} 项待处理</summary>'
            f'<ul>{"".join(rows)}</ul></details>')


def history(board: Board) -> str:
    rows = []
    version = ""
    labels = {}
    for i, row in enumerate(board.history, 1):
        values = row.values
        if row.group == "scope":
            version = f'{values["version"]} ({values["build"]})'
            scope = Scope(values["version"], values["build"], values["commit"], values["service"],
                          int(values["count"]), values["sample"])
            labels = scope.groups(board.materials, True)
            detail = (f'{CHANGES[values["change"]]} · {scope.source} / {scope.service} · '
                      f'{scope.products} 个商品 · {len(scope.markets)} 地区 · 旧证据失效')
        elif row.group == "receipt":
            detail = STAGES[values["stage"]] + " · " + OUTCOMES[values["outcome"]]
        elif row.group == "mailbox":
            detail = TOPICS[values["topic"]] + " · " + MAIL[values["state"]]
        elif row.group == "notice":
            detail = NOTICES[values["state"]]
        else:
            detail = "、".join(f"{labels[row.group][key][:28]} · {RESULTS[v]}" for key, v in values.items())
        rows.append(f'<li><strong>#{i}　{version} · {title(row.group)}</strong><p>{escape(detail)}</p>'
                    f'<small>{proof(row)} · 审计 {row.ref}</small></li>')
    return ('<h2>只读历史 · 本账号合成演练</h2><ol class="ar-history">' + "".join(reversed(rows))
            + "</ol>" if rows else "<p>本进程暂无演练记录。</p>")


def render(session: Session, board: Board, section: str, today: date, gaps: bool) -> HTMLResponse:
    nav = "".join(f'<a href="{ROOT}/{k}"{" aria-current=page" if section == k else ""}>{v}</a>'
                  for k, v in SECTIONS.items())
    scope = board.scope
    summary = ("未建候选 · " + link("markets", "建立演练快照") if not scope else
               f'{scope.version} ({scope.build}) · {scope.source} / {scope.service} · '
               f'{len(scope.markets)} 地区样本 · {scope.products} 个商品 · {STAGES[board.stage]}')
    body = ""
    if section == "overview":
        body = f'''<h2>待办与材料来源</h2>
          <p>{escape(board.materials.overview)}</p>
          <p>先查{link("products", "政策和商品方案")}、{link("privacy", "隐私与地区证明")}和
          {link("tests", "逐项验收")}。下方核对结果只属于本次演练。</p>
          <p>官方入口　
          <a href="https://appstoreconnect.apple.com/apps" rel="noreferrer">App Store Connect</a>　
          <a href="https://appstoreconnect.apple.com/business" rel="noreferrer">协议与业务</a></p>'''
    elif section == "markets":
        body = candidate(session, board)
        body += ('<p>地区仅供演练，正式范围需另行核对。</p>'
                 + link("markets", "全部样本") + "　" + link("markets", "只看缺项", "?gaps=1"))
    elif section == "products":
        body = '<p>核对商品范围、周期、价格来源与权益。请参阅材料 06。</p>'
    elif section == "store":
        body = bilingual(board.materials)
    elif section == "mail":
        body = communication(session, board)
    elif section == "release":
        body = receipts(session, board)
    elif section == "history":
        body = history(board)
    if section == "overview" and board.unknown:
        body += f'<p class="error">演练上次结果未知 · {board.unknown.proof}，请先回读。</p>'
    if section in ("overview", "release"):
        body += blockers(board, today, False) + blockers(board, today, True)
        body += f'<p>演练放行后 · {progress(board, today)}</p>'
    groups = scope.groups(board.materials, board.stage == "release") if scope else checks(board.materials)
    shown = 0
    for group, labels in groups.items():
        if section_for(group) != section:
            continue
        if section == "markets" and gaps and all(board.result(group, key, today) == "PASS" for key in labels):
            continue
        body += checklist(session, board, group, labels, today)
        shown += 1
    if section == "markets" and scope and gaps and not shown:
        body += "<p>所选样本暂无缺项，未验证真实市场。</p>"
    if not scope and section == "markets":
        body += "<p>待核 · " + "、".join(BASE.values()) + "等仅作演练样本。</p>"
    docs = "".join(document(number, board.materials) for number in DOCUMENTS.get(section, ()))
    latest = proof(board.history[-1]) if board.history else "尚未记录"
    content = f'''<article class="app-review">
        <div class="panel ar-heading"><h1>App Store · 上架准备</h1>
        <p>{board.materials.edition}</p>
        <p class="error">本页暂不可提审或放行 · 正式资格、审核及发布状态未知 · 实际下载未知</p>
        <p><strong>本地合成演练</strong>　{summary}</p>
        <small>生产未启用，未接 Apple。演练明细仅本账号可见，重启清空。仅录合成索引，不填凭据或个人数据。
        时间为北京时间。最近演练核对 · {latest}</small></div>
        <nav aria-label="上架准备">{nav}</nav>
        <section class="panel ar-body"><h2>{SECTIONS[section]}</h2>{body}</section>{docs}</article>'''
    script = COPY if section in ("store", "mail") else ""
    response = pages.page(SECTIONS[section], content, session=session, script=script)
    if script:
        response.headers["Content-Security-Policy"] = f"{pages.CSP}; script-src 'sha256-{COPY_HASH}'"
    return response
