"""Mount only on the local workbench. Never bind an administrator to a real JT identity."""

import re
from asyncio import to_thread
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from html import escape
from pathlib import Path
from threading import Lock
from weakref import ref

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import RedirectResponse, Response

from . import pages
from .app_review_model import COMMON, FORMS, SECTIONS, Board
from .app_review_pages import ROOT, render, section_for
from .app_review_sources import InvalidMaterials, load_materials
from .auth import AccessDenied, Auth
from .store import AuditAction, AuditEvent, AuditResult, MemoryStore, Role, Session


LOCAL = timezone(timedelta(hours=8))


def register_app_review(app: FastAPI, auth: Auth, origin: str, *,
                        directory: Path | None = None) -> Callable[[Session], bool]:
    from .app import read_form, session_token

    if type(auth.store) is not MemoryStore or not re.fullmatch(r"https://127\.0\.0\.1:[0-9]{1,5}", origin):
        return lambda session: False

    owner = None
    if directory is not None:
        # The local CLI bootstraps one administrator before mounting any routes.
        with auth.store.locked():
            admins = [a for a in auth.store.accounts() if a.role == Role.ADMIN and a.enabled and a.password]
            if len(admins) != 1:
                raise InvalidMaterials("私有预览需要启动时唯一的本地管理员。")
            owner = ref(admins[0])
    materials = load_materials(directory)

    def visible(session: Session) -> bool:
        if session.role != Role.ADMIN:
            return False
        if owner is None:
            return True
        # A reset, role change or disable replaces the account and ends private access.
        with auth.store.locked():
            current = auth.store.account(session.username)
            return current is not None and current is owner()

    boards: dict[str, Board] = {}
    lock = Lock()

    def access(request: Request, section: str, group: str = "", data: dict[str, str] | None = None,
               error: HTTPException | AccessDenied | None = None) -> Response:
        token = session_token(request)
        action = AuditAction.ANNOTATE if group else AuditAction.VIEW
        # Publish a replacement snapshot only after the audit transaction has committed.
        with lock:
            with auth.store.locked():
                session = auth.require_session(token)
                board = boards.get(session.username, Board(materials))
                timestamp = auth.clock()
                now = datetime.fromtimestamp(timestamp, LOCAL)
                reference = None
                try:
                    if (not visible(session) or request.url.scheme != "https"
                            or request.headers.getlist("host") != [origin.removeprefix("https://")]):
                        raise AccessDenied
                    if error:
                        raise error
                    if section not in SECTIONS:
                        raise HTTPException(404, "没有此页面。")
                    if data is not None:
                        auth.require_session(token, role=Role.ADMIN, csrf=data["csrf"], touch=False)
                        board = board.update(group, data, now)
                        reference = board.revision
                except (AccessDenied, HTTPException) as denied:
                    error = denied
                auth.store.append_audit(AuditEvent(timestamp, action, session.username, reference,
                                                   AuditResult.DENIED if error else AuditResult.SUCCESS))
            if error:
                if isinstance(error, AccessDenied):
                    raise error
                return pages.page("未记录", f'<h1>未记录</h1><p class="error">{escape(error.detail)}</p>'
                                  f'<a href="{ROOT}">返回上架准备</a>', status=error.status_code)
            if data is not None:
                boards[session.username] = board
                return RedirectResponse(f"{ROOT}/{section}#{group}", status_code=303)
        return render(session, board, section, now.date(), request.query_params.get("gaps") == "1")

    @app.get(ROOT)
    @app.get(ROOT + "/{section}")
    def view(request: Request, section: str = "overview") -> Response:
        return access(request, section)

    @app.post(ROOT + "/record/{group}")
    async def record(request: Request, group: str) -> Response:
        try:
            if request.headers.getlist("origin") != [origin]:
                raise AccessDenied
            if group in FORMS:
                names = FORMS[group]
            else:
                # Product count is variable. Resolve the expected form from this actor's scope.
                names = await to_thread(check_fields, request, group)
            data = await read_form(request, origin, COMMON + names)
        except (HTTPException, AccessDenied) as error:
            return await to_thread(access, request, section_for(group), group, error=error)
        return await to_thread(access, request, section_for(group), group, data)

    def check_fields(request: Request, group: str) -> tuple[str, ...]:
        with lock:
            session = auth.require_session(session_token(request), role=Role.ADMIN, touch=False)
            if not visible(session):
                raise AccessDenied
            board = boards.get(session.username)
            if not board or not board.scope:
                raise HTTPException(409, "先建立演练候选。")
            labels = board.scope.groups(materials, board.stage == "release").get(group)
            if not labels:
                raise HTTPException(409, "当前演练没有此核对项。")
            return (*labels, "until")

    return visible
