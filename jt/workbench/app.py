"""FastAPI routes for the local, HTTPS-only workbench."""

import hmac
import re
import time
from collections import defaultdict, deque
from asyncio import to_thread
from collections.abc import Callable
from dataclasses import dataclass, replace
from threading import Lock
from datetime import UTC, date, datetime
from pathlib import Path
from typing import TYPE_CHECKING, cast
from urllib.parse import parse_qsl, urlencode
from uuid import UUID

import psycopg
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from starlette.datastructures import QueryParams

from jt.common import CaseExecution, Severity
from jt.playbook.workflow import StaffAction
from jt.synthetic import generate_dataset

from . import beta_user_pages, beta_users, billing_console, case_pages, commerce_console, concierge_console, daily_questions, dashboard, early_access, experiments_console, facts_console, feedback_console, growth_console, hk_desk_pages, knowledge_console, margin_console, operations_pages, pages, queue_pages, redeem_pages, server_switches
from .auth import SESSION_LIFETIME, AccessDenied, AccountAction, Auth, AuthenticationRequired, InvalidAccount
from .billing_console import BillingClient, BillingStore
from .cases import CaseWorkspace, workbench_audit
from .commerce_console import CommerceStore
from .concierge_client import ConciergeAuditStore, ConciergeClient
from .early_access import EarlyAccessDispatcher, EarlyAccessStore
from .experiments_console import ExperimentsClient, ExperimentsStore
from .feedback_client import FeedbackAuditStore, FeedbackClient, FeedbackUnavailable
from .growth_console import GrowthStore
from .hk_desk_requests import PREVIEW, SUBMIT, Desk
from .hot_switch_client import (
    HotSwitchClient,
    HotSwitchConflict,
    HotSwitchRejected,
    HotSwitchReloadFailed,
    HotSwitchStore,
    HotSwitchUnavailable,
    HotSwitchVerifyFailed,
)
from .knowledge_console import KbTriageStore
from .margin_console import MarginClient, MarginStore
from .operations import DemoOperations, EvidenceRequired, OperationConflict, OperationMissing, OperationsSource
from .ops_metrics import OpsMetricsClient, OpsMetricsUnavailable
from .picks_store import PicksStore
from .queue import MemoryQueue, QueueItem, QueueStore, Review, display_text
from .redeem_pages import RedeemStore
from .rbac import (
    BETA_LOOKUP_ROLES,
    BETA_MANAGE_ROLES,
    BETA_READ_ROLES,
    DASHBOARD_READ_ROLES,
    FEEDBACK_READ_ROLES,
    KNOWLEDGE_READ_ROLES,
    OPS_DEMO_ROLES,
    QUEUE_READ_ROLES,
    QUEUE_REVIEW_ROLES,
    SWITCH_CATALOGUE_ROLES,
    SWITCH_KILL_ROLES,
    SWITCH_REQUEST_ROLES,
)
from .security import TOKEN, USERNAME, new_token
from .server_switch_review import DECISION_FIELDS, PREVIEW_FIELDS, SUBMIT_FIELDS, ReviewInbox, active_admin
from .signin_admin import ACCOUNT as SIGNIN_ACCOUNT
from .signin_admin import InvalidEmail, SigninAdminClient, SigninAdminUnavailable
from .store import AuditAction, AuditEvent, AuditResult, CaseAuditDetail, MemoryStore, OperationsAuditDetail, Role, Session

if TYPE_CHECKING:
    from cj_auth.beta_roster import BetaSnapshot


SESSION_COOKIE = "__Host-jt-session"
PRE_LOGIN_COOKIE = "__Host-jt-login"
FORM_LIMIT = 8192
LOGIN_FORM = ("username", "password", "csrf")
ACCOUNT_FORM = ("username", "role", "action", "csrf")
ACCOUNT_CREATE_FORM = ("username", "role", "password", "confirm", "csrf")
ACCOUNT_PASSWORD_FORM = ("username", "password", "confirm", "csrf")
PASSWORD_FIELDS = ("password", "confirm")
REVIEW_FORM = ("signal", "actual_severity", "false_positive", "missed", "note", "csrf")
SEVERITIES = ("P0", "P1", "P2", "P3", "P4")
CASE_REVISION = re.compile(r"0|[1-9][0-9]{0,18}")
CASE_FORM = ("action", "revision", "csrf")
REQUEST_FORM = ("target", "seq", "evidence", "amount", "csrf")
LEAD_FORM = ("target", "csrf")
COOKIE_POLICY = {"path": "/", "secure": True, "httponly": True, "samesite": "strict"}
HEALTH_HOST = "jt-workbench-health"
BETA_FRAGMENT = "/admin/beta-users/fragment"
# Formal sign-in staff actions (#1883 P2/P3, USER-ADMIN-SCOPE section 8): at most this many per administrator a minute.
SIGNIN_ADMIN_RATE = (10, 60.0)
MAX_EMAIL = 254
MAX_REASON = 200
SIGNIN_ACTION_FORM = ("action", "account", "confirm", "reason", "csrf")
# Staff writes (#1883 P3, CJ migration 0067) and the workbench audit action of each.
SIGNIN_ACTIONS = {
    "revoke_sessions": AuditAction.SIGNIN_SESSIONS_REVOKED,
    "suspend": AuditAction.SIGNIN_ACCOUNT_SUSPENDED,
    "resume": AuditAction.SIGNIN_ACCOUNT_RESUMED,
}


class StaffRateLimit:
    """In-process sliding window per staff username. The workbench serves one process (Caddy socket upstream)."""

    def __init__(self, limit: int, window: float, monotonic: Callable[[], float] = time.monotonic) -> None:
        self._limit, self._window, self._monotonic = limit, window, monotonic
        self._calls: defaultdict[str, deque[float]] = defaultdict(deque)
        self._lock = Lock()

    def allow(self, username: str) -> bool:
        with self._lock:
            now, calls = self._monotonic(), self._calls[username]
            while calls and calls[0] <= now - self._window:
                calls.popleft()
            if len(calls) >= self._limit:
                return False
            calls.append(now)
            return True


@dataclass(frozen=True)
class ProxyEntry:
    host: str
    check_ready: Callable[[], None]


async def read_form(
    request: Request, origin: str, names: tuple[str, ...], limit: int = FORM_LIMIT,
) -> dict[str, str]:
    if request.headers.get("origin") != origin:
        raise AccessDenied
    media_type = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    if media_type != "application/x-www-form-urlencoded":
        raise HTTPException(415, "表单格式有误。")
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > limit:
            raise HTTPException(413, "表单过大。")
        body.extend(chunk)
    try:
        pairs = parse_qsl(body.decode(), keep_blank_values=True, strict_parsing=True,
                          max_num_fields=len(names), errors="strict")
    except ValueError:
        raise HTTPException(400, "表单有误。") from None
    fields = dict(pairs)
    if (len(pairs) != len(names) or set(fields) != set(names)
            or any("\0" in value for name, value in fields.items() if name not in PASSWORD_FIELDS)):
        raise HTTPException(400, "表单有误。")
    if len(fields.get("username", "")) > 32 or any(len(fields.get(name, "")) > 128 for name in PASSWORD_FIELDS):
        raise HTTPException(400, "表单有误。")
    return fields


def session_token(request: Request) -> str:
    return request.cookies.get(SESSION_COOKIE, "")


def pre_login_response(*, failed: bool = False) -> Response:
    csrf = new_token()
    result = pages.login_page(csrf, failed=failed)
    result.set_cookie(PRE_LOGIN_COOKIE, csrf, max_age=600, **COOKIE_POLICY)
    return result


def require_pre_login_csrf(request: Request, csrf: str) -> None:
    cookie = request.cookies.get(PRE_LOGIN_COOKIE, "")
    if not TOKEN.fullmatch(csrf) or not hmac.compare_digest(csrf.encode(), cookie.encode()):
        raise AccessDenied


def review_input(fields: dict[str, str], actor: str, timestamp: float) -> Review | None:
    severity = fields["actual_severity"]
    false_positive = fields["false_positive"]
    missed = fields["missed"]
    note = fields["note"].strip()
    if false_positive not in ("0", "1") or missed not in ("0", "1") or len(note) > 500:
        return None
    if false_positive == "1":
        if severity or missed == "1":
            return None
    elif severity not in SEVERITIES:
        return None
    return Review(cast(Severity | None, severity or None), false_positive == "1", missed == "1",
                  display_text(note), actor, datetime.fromtimestamp(timestamp, UTC))


def evaluation_sample(item: QueueItem, review: Review) -> dict:
    signal = item.signal
    return {
        "case_id": item.case_id,
        "signal_type": signal.signal_type,
        "detected_severity": signal.severity,
        "detected_at": signal.detected_at.isoformat(),
        "redacted_fragments": [display_text(fragment) for fragment in signal.redacted_fragments],
        "rule_hits": [display_text(hit) for hit in signal.rule_hits],
        "signal_schema_version": signal.schema_version,
        "rules_version": display_text(signal.rules_version),
        "redaction_version": display_text(signal.redaction_version),
        "model_outputs": [{"model_version": display_text(observation.model_version),
                           "output": observation.output.model_dump(mode="json")}
                          for observation in signal.model_outputs],
        "review": {"actual_severity": review.actual_severity, "false_positive": review.false_positive,
                   "missed": review.missed, "note": review.note, "recorded_at": review.recorded_at.isoformat()},
    }


def create_app(
    auth: Auth, *, port: int = 8443, queue: QueueStore | None = None, proxy: ProxyEntry | None = None,
    cases: CaseWorkspace | None = None, operations: OperationsSource | None = None,
    beta_snapshot: Path | None = None, beta_frontend_origin: str | None = None,
    signin_admin: SigninAdminClient | None = None, signin_admin_rate: StaffRateLimit | None = None,
    switch_reviews: ReviewInbox | None = None, content_actors: tuple[str, str] | None = None,
    review_rehearsal: bool = False, review_materials: Path | None = None,
    hk_release: bool = False, picks: PicksStore | None = None,
    demo_routes: bool | None = None, facts_desk: bool = True,
    knowledge_desk: bool = True,
    ops_metrics: OpsMetricsClient | None = None,
    early_access_store: EarlyAccessStore | None = None,
    early_access_hmac_key: bytes | None = None,
    early_access_webhook_secret: bytes | None = None,
    early_access_dispatcher: EarlyAccessDispatcher | None = None,
    feedback_client: FeedbackClient | None = None,
    feedback_audit_store: FeedbackAuditStore | None = None,
    hot_switch_client: HotSwitchClient | None = None,
    hot_switch_store: HotSwitchStore | None = None,
    concierge_client: ConciergeClient | None = None,
    concierge_audit_store: ConciergeAuditStore | None = None,
    growth_store: GrowthStore | None = None,
    billing_client: BillingClient | None = None,
    billing_store: BillingStore | None = None,
    commerce_store: CommerceStore | None = None,
    redeem_store: RedeemStore | None = None,
    margin_client: MarginClient | None = None,
    margin_store: MarginStore | None = None,
    experiments_client: ExperimentsClient | None = None,
    experiments_store: ExperimentsStore | None = None,
    kb_triage_store: KbTriageStore | None = None,
) -> FastAPI:
    if hk_release and (switch_reviews is not None or content_actors is not None or review_rehearsal):
        raise ValueError("HK requests cannot share a rehearsal")
    if switch_reviews is not None and (proxy is not None or not isinstance(auth.store, MemoryStore)):
        raise ValueError("switch review rehearsal requires the local in-memory workbench")
    enable_demo = (proxy is None) if demo_routes is None else demo_routes
    if enable_demo and proxy is not None:
        raise ValueError("synthetic demo routes are disabled in production mode")
    host = proxy.host if proxy else f"127.0.0.1:{port}"
    origin = f"https://{host}"
    if beta_frontend_origin is not None:
        beta_frontend_origin = beta_users.validate_frontend_origin(beta_frontend_origin, origin)
    app = FastAPI(openapi_url=None, docs_url=None, redoc_url=None)
    review_visible = None
    if review_materials is not None and not review_rehearsal:
        raise ValueError("review materials require explicit local rehearsal")
    if review_rehearsal:
        if proxy is not None or type(auth.store) is not MemoryStore:
            raise ValueError("review rehearsal requires a local in-memory workbench")
        from .app_review import register_app_review
        review_visible = register_app_review(app, auth, origin, directory=review_materials)
    if content_actors is not None:
        if proxy is not None or type(auth.store) is not MemoryStore:
            raise ValueError("content rehearsal requires a local in-memory workbench")
        from .content_console import register_content_console
        app.state.content_feed, app.state.content_public_key = register_content_console(
            app, auth, origin, *content_actors)
    if picks is not None:
        from .postgres import PostgresStore
        if isinstance(auth.store, PostgresStore) and not picks.is_persistent:
            raise ValueError("production picks desk requires PostgreSQL persistence")
        if proxy is not None and not picks.is_persistent:
            raise ValueError("production picks desk requires PostgreSQL persistence")
        from .picks_console import register_picks_console
        app.state.picks = picks
        register_picks_console(app, auth, origin, picks)
    if facts_desk:
        facts_console.register_facts_console(app, auth)
    if knowledge_desk:
        active_kb_triage = kb_triage_store if kb_triage_store is not None else KbTriageStore()
        app.state.kb_triage = active_kb_triage
        knowledge_console.register_knowledge_console(
            app, auth, origin=origin, triage_store=active_kb_triage,
        )
    if early_access_store is not None:
        app.state.early_access = early_access_store
        early_access.register_early_access_routes(
            app, auth, origin, early_access_store,
            hmac_key=early_access_hmac_key,
            webhook_secret=early_access_webhook_secret,
            dispatcher=early_access_dispatcher,
        )
    feedback_desk_on = feedback_audit_store is not None
    if feedback_audit_store is not None:
        app.state.feedback_audit = feedback_audit_store
        feedback_console.register_feedback_console(
            app, auth, origin, client=feedback_client, audit_store=feedback_audit_store,
            ops_metrics=ops_metrics,
        )
    if hot_switch_store is not None:
        app.state.hot_switches = hot_switch_store
    concierge_desk_on = concierge_audit_store is not None
    if concierge_audit_store is not None:
        app.state.concierge_audit = concierge_audit_store
        concierge_console.register_concierge_console(
            app, auth, origin, client=concierge_client, audit_store=concierge_audit_store,
        )
    growth_desk_on = growth_store is not None
    if growth_store is not None:
        app.state.growth = growth_store
        growth_console.register_growth_console(app, auth, origin, store=growth_store)
    billing_desk_on = billing_store is not None
    if billing_store is not None:
        app.state.billing = billing_store
        billing_console.register_billing_console(
            app, auth, origin, client=billing_client, store=billing_store,
        )
    active_commerce = commerce_store if commerce_store is not None else CommerceStore(configured=False)
    active_redeem = redeem_store if redeem_store is not None else RedeemStore(configured=False)
    app.state.commerce = active_commerce
    app.state.redeem = active_redeem
    commerce_console.register_commerce_console(app, auth, origin, store=active_commerce)
    redeem_pages.register_redeem_routes(
        app,
        origin,
        store=active_redeem,
        commerce_store=active_commerce,
        trusted_proxy=proxy is not None,
    )
    margin_desk_on = margin_store is not None
    if margin_store is not None:
        app.state.margin = margin_store
        margin_console.register_margin_console(
            app, auth, origin, client=margin_client, store=margin_store,
        )
    experiments_desk_on = experiments_store is not None
    if experiments_store is not None:
        app.state.experiments = experiments_store
        experiments_console.register_experiments_console(
            app, auth, origin, client=experiments_client, store=experiments_store,
        )
    if enable_demo:
        signals = generate_dataset().signals if (queue is None or cases is None) else ()
        work_queue = MemoryQueue(signals) if queue is None else queue
        workspace = CaseWorkspace.from_signals(signals) if cases is None else cases
        ops = DemoOperations() if operations is None else operations
    else:
        work_queue = None
        workspace = None
        ops = None
    signin_rate = signin_admin_rate if signin_admin_rate is not None else StaffRateLimit(*SIGNIN_ADMIN_RATE)
    # Enrollment lists need the sign-in projection either way; the snapshot only fed the old roster view.
    beta_configured = beta_snapshot is not None or signin_admin is not None

    @app.middleware("http")
    async def apply_security(request: Request, call_next) -> Response:
        hosts = request.headers.getlist("host")
        scheme = request.scope["scheme"]
        forwarded = request.headers.getlist("x-forwarded-proto")
        via_socket = request.scope.get("client") is None and scheme == "http"
        nav_token = pages.set_nav_context(pages.NavContext(
            path=request.scope["path"],
            demo_routes=enable_demo,
            picks_desk=picks is not None,
            facts_desk=facts_desk,
            knowledge_desk=knowledge_desk,
            early_access_desk=early_access_store is not None,
            feedback_desk=feedback_desk_on,
            concierge_desk=concierge_desk_on,
            growth_desk=growth_desk_on,
            billing_desk=billing_desk_on,
            commerce_desk=True,
            margin_desk=margin_desk_on,
            experiments_desk=experiments_desk_on,
            hk_release=hk_release,
            content_actors=content_actors,
            review_visible=review_visible,
        ))
        try:
            if proxy and via_socket and hosts == [HEALTH_HOST] and not forwarded and (
                request.method == "GET" and request.scope["path"] == "/healthz"
            ):
                try:
                    await to_thread(proxy.check_ready)
                except (psycopg.Error, RuntimeError):
                    response = Response(status_code=503)
                else:
                    response = Response(status_code=200)
            elif hosts == [host] and (
                via_socket and forwarded == ["https"] if proxy else scheme == "https"
            ):
                request.state.via_socket = bool(proxy and via_socket)
                if proxy:
                    request.scope["scheme"] = "https"
                response = await call_next(request)
            else:
                response = Response(status_code=400)
        finally:
            pages.reset_nav_context(nav_token)
        response.headers["Cache-Control"] = "no-store"
        response.headers.setdefault("Content-Security-Policy", pages.CSP)
        # Native form POSTs need their same-origin Origin header for CSRF validation.
        response.headers["Referrer-Policy"] = "same-origin"
        response.headers["X-Content-Type-Options"] = "nosniff"
        if request.url.path == BETA_FRAGMENT:
            response.headers.add_vary_header("Origin")  # the answer depends on Origin, matched or not
            if (beta_frontend_origin is not None and request.method == "GET"
                    and request.headers.getlist("origin") == [beta_frontend_origin]):
                response.headers["Access-Control-Allow-Origin"] = beta_frontend_origin
                response.headers["Access-Control-Allow-Credentials"] = "true"
        if proxy:
            response.headers["X-Robots-Tag"] = "noindex"
            if via_socket and hosts == [host] and forwarded == ["https"]:
                response.headers["Strict-Transport-Security"] = "max-age=31536000"
        return response

    @app.exception_handler(psycopg.Error)
    async def database_unavailable(_request: Request, _error: psycopg.Error) -> Response:
        return pages.page("工作台暂不可用", "<h1>工作台暂不可用</h1><p>请稍后重试。</p>", status=503)

    @app.exception_handler(AuthenticationRequired)
    async def no_session(request: Request, _error: AuthenticationRequired) -> Response:
        if proxy and request.scope["path"] not in ("/queue/alerts", BETA_FRAGMENT):
            response = RedirectResponse("/login", status_code=303)
        else:
            response = pages.denied_page()
        response.delete_cookie(SESSION_COOKIE, **COOKIE_POLICY)
        return response

    @app.exception_handler(AccessDenied)
    async def no_access(_request: Request, _error: AccessDenied) -> Response:
        return pages.denied_page(logged_in=True)

    @app.get("/login")
    def login() -> Response:
        return pre_login_response()

    @app.post("/login")
    async def enter(request: Request) -> Response:
        fields = await read_form(request, origin, LOGIN_FORM)
        require_pre_login_csrf(request, fields["csrf"])
        token = await to_thread(auth.login, fields["username"], fields["password"],
                                previous_token=session_token(request))
        if token is None:
            return pre_login_response(failed=True)
        response = RedirectResponse("/", status_code=303)
        response.delete_cookie(PRE_LOGIN_COOKIE, **COOKIE_POLICY)
        response.set_cookie(SESSION_COOKIE, token, max_age=SESSION_LIFETIME, **COOKIE_POLICY)
        return response

    @app.get("/")
    def home(request: Request) -> Response:
        with auth.store.locked():
            session = auth.require_session(session_token(request))
            now = auth.clock()
            auth.store.append_audit(AuditEvent(now, AuditAction.VIEW, session.username))
            picks_pending = picks.dashboard_pending_counts() if picks is not None else None
            ea_pending = early_access_store.counts()["pending"] if early_access_store is not None else None
        facts_counts = None
        if facts_desk:
            try:
                from .picks_protocol import china_today
                today = date.fromisoformat(china_today(now))
                facts_counts = facts_console.load_facts_snapshot(today).counts
            except Exception:
                facts_counts = None
        knowledge_counts = None
        if knowledge_desk and session.role in KNOWLEDGE_READ_ROLES:
            try:
                from .picks_protocol import china_today
                today_kb = date.fromisoformat(china_today(now))
                knowledge_counts = knowledge_console.load_knowledge_snapshot(today_kb).counts
            except Exception:
                knowledge_counts = None
        snapshot = None
        if ops_metrics is not None and session.role in DASHBOARD_READ_ROLES:
            try:
                snapshot = ops_metrics.overview(session.username)
            except OpsMetricsUnavailable:
                snapshot = None
        dq_report = None
        if session.role in DASHBOARD_READ_ROLES:
            from .picks_protocol import china_today
            today_bj = date.fromisoformat(china_today(now))
            can_read_fb = session.role in FEEDBACK_READ_ROLES
            dq_report = daily_questions.build_daily_three_questions(
                now=datetime.fromtimestamp(now, UTC),
                today_bj=today_bj,
                ops_snapshot=snapshot,
                metrics_configured=ops_metrics is not None,
                feedback_configured=(feedback_client is not None and can_read_fb),
                feedback_forbidden=not can_read_fb,
            )
        return dashboard.render_dashboard_page(
            session,
            metrics_configured=ops_metrics is not None,
            snapshot=snapshot,
            facts_counts=facts_counts,
            picks_pending=picks_pending,
            early_access_pending=ea_pending,
            demo_routes=enable_demo,
            picks_desk=picks is not None,
            facts_desk=facts_desk,
            early_access_desk=early_access_store is not None,
            knowledge_counts=knowledge_counts,
            knowledge_desk=knowledge_desk,
            dq_report=dq_report,
        )

    @app.get("/admin/daily-questions.json")
    def dashboard_daily_questions_json(request: Request) -> Response:
        with auth.store.locked():
            session = auth.require_session(session_token(request), roles=DASHBOARD_READ_ROLES)
            now = auth.clock()
            auth.store.append_audit(AuditEvent(now, AuditAction.VIEW, session.username))
        snapshot = None
        if ops_metrics is not None:
            try:
                snapshot = ops_metrics.overview(session.username)
            except OpsMetricsUnavailable:
                snapshot = None
        can_read_fb = session.role in FEEDBACK_READ_ROLES
        fb_items = None
        fb_failed = False
        if can_read_fb and feedback_client is not None:
            fb_reason: str | None = None
            try:
                fb_items = feedback_client.list_items(session.username, consent="all", category="all", limit=100).items
                fb_outcome = "success"
            except FeedbackUnavailable as exc:
                fb_failed = True
                fb_outcome = "unavailable"
                fb_reason = "redactor_unavailable" if str(exc) == "redactor_unavailable" else "channel_unavailable"
            with auth.store.locked():
                audit_ts = int(auth.clock())
                if feedback_audit_store is not None:
                    feedback_audit_store.record(
                        audit_ts, session.username, "list", "daily_questions",
                        consent_verified=False, outcome=fb_outcome,
                        note=fb_reason or "daily_questions_json",
                    )
                auth.store.append_audit(AuditEvent(
                    audit_ts, AuditAction.FEEDBACK_VIEW, session.username,
                    result=AuditResult.SUCCESS if fb_outcome == "success" else AuditResult.DENIED,
                    feedback_ref="daily_questions",
                    feedback_reason=fb_reason,
                ))
        from .picks_protocol import china_today
        today_bj = date.fromisoformat(china_today(now))
        report = daily_questions.build_daily_three_questions(
            now=datetime.fromtimestamp(now, UTC),
            today_bj=today_bj,
            ops_snapshot=snapshot,
            metrics_configured=ops_metrics is not None,
            feedback_items=fb_items,
            feedback_configured=(feedback_client is not None and can_read_fb),
            feedback_unavailable=fb_failed,
            feedback_forbidden=not can_read_fb,
        )
        return JSONResponse(report.to_dict())

    @app.post("/logout")
    async def leave(request: Request) -> Response:
        fields = await read_form(request, origin, ("csrf",))
        await to_thread(auth.logout, session_token(request), fields["csrf"])
        response = RedirectResponse("/login", status_code=303)
        response.delete_cookie(SESSION_COOKIE, **COOKIE_POLICY)
        return response

    @app.get("/admin/accounts")
    def accounts(request: Request) -> Response:
        return pages.accounts_page(*auth.inspect_accounts(session_token(request)))

    @app.get(server_switches.PATH)
    def switches(request: Request) -> Response:
        with auth.store.locked():
            session = auth.require_session(session_token(request), roles=SWITCH_CATALOGUE_ROLES)
            now = auth.clock()
            auth.store.append_audit(AuditEvent(now, AuditAction.VIEW, session.username))
            is_admin = session.role is Role.ADMIN and active_admin(auth.store, session.username)
            if hk_release and session.role is Role.ADMIN and not is_admin:
                raise AccessDenied
            hk = Desk.read(auth.store, now, session.username) if (hk_release and is_admin) else None
            member = (content_actors is not None and session.username in content_actors and is_admin)
            live_reqs = hot_switch_store.list_requests() if hot_switch_store is not None else None
            live_auds = hot_switch_store.recent_audit() if hot_switch_store is not None else None
        live_snap = None
        if hot_switch_client is not None:
            try:
                live_snap = hot_switch_client.read_live(session.username)
            except HotSwitchUnavailable:
                live_snap = None
        return server_switches.catalogue_page(
            session, request.query_params, now,
            switch_reviews if member else None, hk=hk,
            applicant=content_actors is not None and session.username == content_actors[0] and is_admin,
            live_configured=hot_switch_client is not None,
            live=live_snap,
            live_requests=live_reqs,
            live_audits=live_auds,
        )

    @app.get(server_switches.LIVE_STATUS_JSON)
    def switches_live_status_json(request: Request) -> Response:
        with auth.store.locked():
            session = auth.require_session(session_token(request), roles=SWITCH_CATALOGUE_ROLES)
            now = auth.clock()
            auth.store.append_audit(AuditEvent(now, AuditAction.VIEW, session.username))
            is_admin = session.role is Role.ADMIN and active_admin(auth.store, session.username)
            if hk_release and session.role is Role.ADMIN and not is_admin:
                raise AccessDenied
        if hot_switch_client is None:
            return JSONResponse({
                "version": "HOT-SWITCH-AGENT.1",
                "configured": False,
                "status": "not_configured",
                "lifecycle_by_key": {},
            })
        try:
            live_snap = hot_switch_client.read_live(session.username)
        except HotSwitchUnavailable:
            return JSONResponse({
                "version": "HOT-SWITCH-AGENT.1",
                "configured": True,
                "status": "unavailable",
                "lifecycle_by_key": {},
            }, status_code=503)
        return JSONResponse({
            "version": "HOT-SWITCH-AGENT.1",
            "configured": True,
            "status": "ok",
            "sha256": live_snap.sha256,
            "updated_at": live_snap.updated_at,
            "reload_enabled": live_snap.reload_enabled,
            "lifecycle_by_key": {k: v.to_dict() for k, v in sorted(live_snap.lifecycle_by_key.items())},
        })

    if hot_switch_store is not None:
        def _switch_error_page(session: Session, live_error: str, status_code: int) -> Response:
            with auth.store.locked():
                now = auth.clock()
                is_admin = session.role is Role.ADMIN and active_admin(auth.store, session.username)
                hk = Desk.read(auth.store, now, session.username) if (hk_release and is_admin) else None
                member = (content_actors is not None and session.username in content_actors and is_admin)
                live_reqs = hot_switch_store.list_requests()
                live_auds = hot_switch_store.recent_audit()
            live_snap = None
            if hot_switch_client is not None:
                try:
                    live_snap = hot_switch_client.read_live(session.username)
                except (HotSwitchUnavailable, HotSwitchConflict, HotSwitchRejected, HotSwitchVerifyFailed, HotSwitchReloadFailed):
                    live_snap = None
            return server_switches.catalogue_page(
                session, QueryParams(), now,
                switch_reviews if member else None, hk=hk,
                applicant=content_actors is not None and session.username == content_actors[0] and is_admin,
                live_configured=hot_switch_client is not None,
                live=live_snap,
                live_requests=live_reqs,
                live_audits=live_auds,
                live_error=live_error,
                status_code=status_code,
            )

        @app.post(server_switches.LIVE_REQUESTS)
        async def live_switch_request(request: Request) -> Response:
            fields = await read_form(request, origin, ("key", "value", "reason", "csrf"))
            token = session_token(request)

            def execute() -> Response:
                rejection: Exception | None = None
                with auth.store.locked():
                    session = auth.require_session(token, csrf=fields["csrf"])
                    if session.role not in SWITCH_REQUEST_ROLES or not active_admin(auth.store, session.username):
                        now = int(auth.clock())
                        auth.store.append_audit(AuditEvent(
                            now, AuditAction.SWITCH_REQUEST_CREATE, session.username,
                            result=AuditResult.DENIED, switch_key="DENIED_ROLE",
                            switch_reason="role_not_allowed",
                        ))
                        rejection = AccessDenied()
                if rejection is not None:
                    raise rejection
                try:
                    hot_switch_store.create_request(
                        auth, session.username,
                        switch_key=fields["key"].strip(),
                        target_value=fields["value"].strip(),
                        reason=fields["reason"],
                        client=hot_switch_client,
                    )
                except HotSwitchUnavailable:
                    raise HTTPException(503, "热开关代理通道未接入或暂不可用。") from None
                return RedirectResponse(server_switches.PATH, status_code=303)

            return await to_thread(execute)

        @app.post(server_switches.LIVE_REVIEWS)
        async def live_switch_review(request: Request) -> Response:
            fields = await read_form(request, origin, ("request_id", "action", "note", "csrf"))
            token = session_token(request)
            review_audit_actions = {
                "approve": AuditAction.SWITCH_REQUEST_APPROVE,
                "reject": AuditAction.SWITCH_REQUEST_REJECT,
                "cancel": AuditAction.SWITCH_REQUEST_CANCEL,
            }

            def execute() -> Response:
                rejection: Exception | None = None
                with auth.store.locked():
                    session = auth.require_session(token, csrf=fields["csrf"])
                    if session.role not in SWITCH_REQUEST_ROLES or not active_admin(auth.store, session.username):
                        now = int(auth.clock())
                        denied_action = review_audit_actions.get(
                            fields["action"].strip(), AuditAction.SWITCH_REQUEST_APPROVE,
                        )
                        auth.store.append_audit(AuditEvent(
                            now, denied_action, session.username,
                            result=AuditResult.DENIED, switch_key="DENIED_ROLE",
                            switch_reason="role_not_allowed",
                        ))
                        rejection = AccessDenied()
                if rejection is not None:
                    raise rejection
                try:
                    hot_switch_store.decide_request(
                        auth, session.username, fields["request_id"].strip(),
                        fields["action"].strip(), fields["note"],
                    )
                except HotSwitchConflict:
                    raise HTTPException(409, "申请状态已变化，请刷新列表。") from None
                return RedirectResponse(server_switches.PATH, status_code=303)

            return await to_thread(execute)

        @app.post(server_switches.LIVE_APPLY)
        async def live_switch_apply(request: Request) -> Response:
            fields = await read_form(request, origin, ("request_id", "send_sighup", "csrf"))
            token = session_token(request)

            def execute() -> Response:
                rejection: Exception | None = None
                with auth.store.locked():
                    session = auth.require_session(token, csrf=fields["csrf"])
                    if session.role not in SWITCH_REQUEST_ROLES or not active_admin(auth.store, session.username):
                        now = int(auth.clock())
                        auth.store.append_audit(AuditEvent(
                            now, AuditAction.SWITCH_APPLY, session.username,
                            result=AuditResult.DENIED, switch_key="DENIED_ROLE",
                            switch_reason="role_not_allowed",
                        ))
                        rejection = AccessDenied()
                if rejection is not None:
                    raise rejection
                try:
                    hot_switch_store.apply_request(
                        auth, session.username, fields["request_id"].strip(),
                        client=hot_switch_client,
                        send_sighup=fields["send_sighup"] == "1",
                    )
                except HotSwitchConflict:
                    raise HTTPException(409, "基线 SHA-256 或审批状态不符，拒绝执行。") from None
                except HotSwitchRejected:
                    raise HTTPException(400, "宿主机代理拒绝该变更参数。") from None
                except HotSwitchReloadFailed:
                    return _switch_error_page(
                        session,
                        "switches.env 已写入并读回校验通过，但 SIGHUP 热重载失败；申请单已标记为 apply_failed，请立即人工核查并手动重载目标容器。",
                        502,
                    )
                except HotSwitchVerifyFailed:
                    return _switch_error_page(
                        session,
                        "写入后自动读回校验失败；申请单已标记为 apply_failed，请立即人工核查 switches.env。",
                        502,
                    )
                except HotSwitchUnavailable:
                    raise HTTPException(503, "热开关代理通道未接入或暂不可用。") from None
                return RedirectResponse(server_switches.PATH, status_code=303)

            return await to_thread(execute)

        @app.post(server_switches.LIVE_KILL)
        async def live_switch_kill(request: Request) -> Response:
            fields = await read_form(request, origin, ("key", "reason", "confirm", "csrf"))
            token = session_token(request)

            def execute() -> Response:
                rejection: Exception | None = None
                with auth.store.locked():
                    session = auth.require_session(token, csrf=fields["csrf"])
                    if session.role not in SWITCH_KILL_ROLES:
                        now = int(auth.clock())
                        auth.store.append_audit(AuditEvent(
                            now, AuditAction.SWITCH_KILL, session.username,
                            result=AuditResult.DENIED, switch_key="DENIED_ROLE",
                            switch_reason="role_not_allowed",
                        ))
                        rejection = AccessDenied()
                    elif fields["confirm"] != "1":
                        now = int(auth.clock())
                        safe_k = fields["key"].strip()
                        if not re.fullmatch(r"[A-Z][A-Z0-9_]{1,80}", safe_k):
                            safe_k = "INVALID_KEY"
                        auth.store.append_audit(AuditEvent(
                            now, AuditAction.SWITCH_KILL, session.username,
                            result=AuditResult.DENIED, switch_key=safe_k,
                            switch_reason="confirmation_required",
                        ))
                        rejection = HTTPException(400, "请勾选确认紧急熔断。")
                if rejection is not None:
                    raise rejection
                try:
                    hot_switch_store.execute_kill_switch(
                        auth, session.username, session.role,
                        switch_key=fields["key"].strip(),
                        reason=fields["reason"],
                        client=hot_switch_client,
                        send_sighup=True,
                    )
                except HotSwitchRejected:
                    raise HTTPException(403, "该开关不支持紧急熔断（例如安全/同意护栏）。") from None
                except HotSwitchReloadFailed:
                    return _switch_error_page(
                        session,
                        "紧急熔断值已写入 switches.env 并读回校验通过，但 SIGHUP 热重载失败；已记录失败审计，请立即人工核查并手动重载目标容器。",
                        502,
                    )
                except HotSwitchVerifyFailed:
                    return _switch_error_page(
                        session,
                        "熔断写入后自动读回校验失败；已记录失败审计，请立即人工核查 switches.env。",
                        502,
                    )
                except HotSwitchUnavailable:
                    raise HTTPException(503, "热开关代理通道未接入或暂不可用。") from None
                return RedirectResponse(server_switches.PATH, status_code=303)

            return await to_thread(execute)

    if hk_release:
        def release_action(token: str, fields: dict[str, str] | None = None) -> Response:
            with auth.store.locked():
                session = auth.require_session(token, role=Role.ADMIN, csrf=fields["csrf"] if fields else None)
                actor = session.username
                if not active_admin(auth.store, actor):
                    raise AccessDenied
                now = auth.clock()
                desk = Desk.read(auth.store, now, actor)
                if fields is None:
                    auth.store.append_audit(AuditEvent(now, AuditAction.VIEW, actor))
                    return hk_desk_pages.desk_page(session, desk)
                try:
                    if "key" in fields:
                        draft = desk.preview(auth.store, actor, now, fields)
                        return hk_desk_pages.preview_page(session, draft)
                    desk.submit(auth.store, actor, now, fields)
                except HTTPException as error:
                    auth.store.append_audit(AuditEvent(now, AuditAction.DECIDE, actor, result=AuditResult.DENIED))
                    return pages.page("申请未受理", '<p class="error">申请条件已变化或不在批准范围，请核对原单。</p>'
                                      f'<a href="{hk_desk_pages.PATH}">刷新回执</a>',
                                      session=session, status=error.status_code)
                return RedirectResponse(hk_desk_pages.PATH + "#requests", status_code=303)

        @app.get(hk_desk_pages.PATH)
        def release_desk(request: Request) -> Response:
            return release_action(session_token(request))

        @app.post(hk_desk_pages.PATH + "/preview")
        async def preview_release(request: Request) -> Response:
            fields = await read_form(request, origin, PREVIEW)
            return await to_thread(release_action, session_token(request), fields)

        @app.post(hk_desk_pages.PATH + "/requests")
        async def request_release(request: Request) -> Response:
            fields = await read_form(request, origin, SUBMIT)
            return await to_thread(release_action, session_token(request), fields)

    if switch_reviews is not None and content_actors is not None:
        @app.get(server_switches.REVIEWS)
        def switch_history(request: Request) -> Response:
            with auth.store.locked():
                session = auth.require_session(session_token(request), role=Role.ADMIN)
                if session.username not in content_actors or not active_admin(auth.store, session.username):
                    raise AccessDenied
                now = auth.clock()
                auth.store.append_audit(AuditEvent(now, AuditAction.VIEW, session.username))
                return server_switches.review_page(session, content_actors, switch_reviews, now, auth.store)

        def review_switch(token: str, fields: dict[str, str]) -> Response:
            with auth.store.locked():
                session = auth.require_session(token, role=Role.ADMIN, csrf=fields["csrf"])
                now = auth.clock()
                if "action" in fields:
                    try:
                        switch_reviews.decide(session, content_actors, fields, now, cast(MemoryStore, auth.store))
                    except HTTPException as error:
                        if error.status_code != 409:
                            raise
                        return pages.page("审批冲突", '<p class="error" role="alert">申请、授权或回执已变化。'
                                          '请重新查看当前状态。</p>'
                                          f'<a href="{server_switches.REVIEWS}">刷新审批待办</a>',
                                          session=session, status=409)
                    return RedirectResponse(server_switches.REVIEWS, status_code=303)
                if session.username != content_actors[0] or not active_admin(auth.store, session.username):
                    raise AccessDenied
                if "preview" in fields:
                    result = switch_reviews.submit(session, fields["preview"], now, cast(MemoryStore, auth.store))
                    return RedirectResponse(server_switches.detail_url(result.before.key), status_code=303)
                draft = switch_reviews.preview(session, fields, now)
                auth.store.append_audit(AuditEvent(now, AuditAction.VIEW, session.username))
                return server_switches.preview_page(session, draft)

        @app.post(server_switches.PATH + "/preview")
        async def preview_switch(request: Request) -> Response:
            fields = await read_form(request, origin, PREVIEW_FIELDS)
            return await to_thread(review_switch, session_token(request), fields)

        @app.post(server_switches.PATH + "/requests")
        async def submit_switch(request: Request) -> Response:
            fields = await read_form(request, origin, SUBMIT_FIELDS)
            return await to_thread(review_switch, session_token(request), fields)

        @app.post(server_switches.REVIEWS)
        async def decide_switch(request: Request) -> Response:
            fields = await read_form(request, origin, DECISION_FIELDS)
            return await to_thread(review_switch, session_token(request), fields)

    def beta_state(now: datetime) -> tuple["BetaSnapshot | None", bool]:
        """The snapshot if it is readable and current at `now`, else None and whether it was refused as expired.

        `now` is read from the store clock inside the request's locked transaction: the PostgreSQL store only
        answers its clock within one."""
        if beta_snapshot is None:
            return None, False
        try:
            from cj_auth.beta_roster import StaleSnapshot
        except ImportError:  # runtime image predates the sign-in projection: show it as unavailable
            return None, False
        try:
            return beta_users.read_snapshot(beta_snapshot, now=now), False
        except StaleSnapshot:
            return None, True
        except (OSError, ValueError):
            return None, False

    def live_accounts(session: Session):
        """The live pool over the CJ staff admin socket, or None when it refused (nothing is shown then)."""
        if signin_admin is None:
            return None
        try:
            return signin_admin.accounts(session.username)
        except SigninAdminUnavailable:
            return None

    def beta_page(
        session: Session, now: datetime, *, state: str = "", invalid_batch: bool = False,
        lookup: str | None = None, change: tuple[str, str] | None = None, status: int | None = None,
    ) -> Response:
        live = signin_admin is not None
        snapshot, expired = (None, False) if live else beta_state(now)
        return beta_user_pages.user_management(
            session, snapshot, state=state, configured=beta_configured, expired=expired,
            invalid_batch=invalid_batch, live=live, accounts=live_accounts(session) if live else None,
            lookup=lookup, change=change, status=status,
            can_lookup=session.role in BETA_LOOKUP_ROLES,
            can_manage=session.role in BETA_MANAGE_ROLES,
        )

    def inspect_beta_users(request: Request, *, allowed=BETA_READ_ROLES) -> tuple[Session, str, datetime]:
        with auth.store.locked():
            session = auth.require_session(session_token(request), roles=allowed)
            now = auth.clock()
            auth.store.append_audit(AuditEvent(now, AuditAction.VIEW, session.username))
        state = request.query_params.get("state", "")
        if state and state not in beta_user_pages.STATES:
            raise HTTPException(400, "绑定状态无效。")
        return session, state, datetime.fromtimestamp(now, UTC)

    @app.get("/admin/beta-users")
    def beta_users_page(request: Request) -> Response:
        session, state, now = inspect_beta_users(request, allowed=BETA_READ_ROLES)
        return beta_page(session, now, state=state)

    @app.get(BETA_FRAGMENT)
    def beta_users_fragment(request: Request) -> Response:
        if beta_frontend_origin is None or request.headers.getlist("origin") != [beta_frontend_origin]:
            return Response(status_code=404)
        session, state, now = inspect_beta_users(request, allowed=frozenset({Role.ADMIN}))
        live = signin_admin is not None
        snapshot, expired = (None, False) if live else beta_state(now)
        return HTMLResponse(beta_user_pages.user_management_content(
            session, snapshot, state=state, configured=beta_configured,
            expired=expired, workbench_origin=origin, live=live,
            accounts=live_accounts(session) if live else None,
        ))

    @app.post("/admin/beta-users/lookup")
    async def beta_lookup(request: Request) -> Response:
        """Find the pool account of one email (USER-ADMIN-SCOPE section 3). Same-origin only; the address is
        neither shown back, stored nor audited. Both sides audit: the CJ worker before it answers, the workbench
        before the answer is shown; if the workbench audit fails the page is not served."""
        if signin_admin is None:
            raise HTTPException(404)
        fields = await read_form(request, origin, ("email", "csrf"))
        token = session_token(request)

        def lookup() -> Response:
            session = auth.require_session(token, roles=BETA_LOOKUP_ROLES, csrf=fields["csrf"])
            account, result, status = None, AuditResult.DENIED, 200
            if not signin_rate.allow(session.username):
                outcome, status = "limited", 429
            elif not 0 < len(fields["email"]) <= MAX_EMAIL:
                outcome, status = "invalid", 400
            else:
                try:
                    account = signin_admin.lookup(session.username, fields["email"])
                except InvalidEmail:
                    outcome, status = "invalid", 400
                except SigninAdminUnavailable:
                    outcome, status = "unavailable", 503
                else:
                    outcome, result = account or "miss", AuditResult.SUCCESS
            # The CJ side has answered and audited: record it under the administrator checked above even if the
            # session ended meanwhile; only then decide, on the session as it is now, whether to show the result.
            with auth.store.locked():
                auth.store.append_audit(AuditEvent(auth.clock(), AuditAction.SIGNIN_USER_LOOKUP, session.username,
                                                   result=result, signin_account=account))
            with auth.store.locked():
                session = auth.require_session(token, roles=BETA_LOOKUP_ROLES, csrf=fields["csrf"])
                now = auth.clock()
                auth.store.append_audit(AuditEvent(now, AuditAction.VIEW, session.username))
            return beta_page(session, datetime.fromtimestamp(now, UTC), lookup=outcome, status=status)

        return await to_thread(lookup)

    @app.post("/admin/beta-users/account")
    async def beta_account_action(request: Request) -> Response:
        """End every session of, suspend or resume one formal account (USER-ADMIN-SCOPE sections 4-6). Same-origin
        only; the account number is typed twice and a reason (1-200 characters) is required. Both sides audit:
        the CJ worker in the transaction that writes, the workbench after the CJ answer and before the page. If the
        workbench audit then fails, the CJ change stays (its own audit row is there) and the page is not served."""
        if signin_admin is None:
            raise HTTPException(404)
        fields = await read_form(request, origin, SIGNIN_ACTION_FORM)
        token = session_token(request)
        action, account = fields["action"], fields["account"]
        # Only a known action on a well-formed number can be audited (the audit names the account): anything else
        # is a malformed form, refused before the session is even read, like any other malformed form.
        if action not in SIGNIN_ACTIONS or not SIGNIN_ACCOUNT.fullmatch(account):
            raise HTTPException(400, "表单有误。")

        def change() -> Response:
            session = auth.require_session(token, roles=BETA_MANAGE_ROLES, csrf=fields["csrf"])
            reason = " ".join(fields["reason"].split())  # one line in the audit page
            valid_reason = reason if 0 < len(reason) <= MAX_REASON and reason.isprintable() else None
            result, status = AuditResult.DENIED, 400
            if fields["confirm"] != account:
                outcome = "mismatch"
            elif valid_reason is None:
                outcome = "reason"
            elif not signin_rate.allow(session.username):
                outcome, status = "limited", 429
            else:
                try:
                    applied = signin_admin.change(session.username, action, account)
                except SigninAdminUnavailable:
                    outcome, status = "unavailable", 503
                else:
                    outcome, status = ("applied", 200) if applied else ("conflict", 409)
                    if applied:
                        result = AuditResult.SUCCESS
            # As for the lookup: the action is recorded under the administrator checked above, even if the
            # session ended while CJ was answering; the page needs the session as it is now.
            with auth.store.locked():
                auth.store.append_audit(AuditEvent(auth.clock(), SIGNIN_ACTIONS[action], session.username,
                                                   result=result, signin_account=account,
                                                   signin_reason=valid_reason))
            with auth.store.locked():
                session = auth.require_session(token, roles=BETA_MANAGE_ROLES, csrf=fields["csrf"])
                now = auth.clock()
                auth.store.append_audit(AuditEvent(now, AuditAction.VIEW, session.username))
            return beta_page(session, datetime.fromtimestamp(now, UTC), change=(action, outcome), status=status)

        return await to_thread(change)

    @app.post("/admin/beta-users/intake")
    async def beta_intake(request: Request) -> Response:
        # Same-origin only (#1883 P2): the Vercel shell is read-only and links here for every form.
        fields = await read_form(request, origin, ("emails", "csrf"))

        def intake() -> Response:
            with auth.store.locked():
                session = auth.require_session(session_token(request), roles=BETA_MANAGE_ROLES, csrf=fields["csrf"])
                if not beta_configured:
                    raise HTTPException(503, "外测名单配置尚未接入。")
                try:
                    from cj_auth.beta_roster import BATCH_VERSION, EnrollmentBatch
                except ImportError:  # runtime image predates the sign-in projection, as the page already shows
                    raise HTTPException(503, "外测名单配置尚未接入。") from None
                now = auth.clock()
                try:
                    emails = tuple(line.strip() for line in fields["emails"].splitlines() if line.strip())
                    batch = EnrollmentBatch(version=BATCH_VERSION, emails=emails)
                except ValueError:
                    auth.store.append_audit(AuditEvent(
                        now, AuditAction.BETA_ROSTER_EXPORT, session.username, result=AuditResult.DENIED))
                    # The refusal shows the account list again: that is a view (USER-ADMIN-SCOPE section 7).
                    auth.store.append_audit(AuditEvent(now, AuditAction.VIEW, session.username))
                else:
                    auth.store.append_audit(AuditEvent(now, AuditAction.BETA_ROSTER_EXPORT, session.username))
                    return JSONResponse(
                        batch.model_dump(mode="json"),
                        headers={"Content-Disposition": 'attachment; filename="go2china-beta-enrollment.json"'},
                    )
            return beta_page(session, datetime.fromtimestamp(now, UTC), invalid_batch=True)

        return await to_thread(intake)

    @app.get("/admin/beta-users/{account_id}")
    def beta_user_360(account_id: str, request: Request) -> Response:
        with auth.store.locked():
            session = auth.require_session(session_token(request), roles=BETA_READ_ROLES)
            if not SIGNIN_ACCOUNT.fullmatch(account_id):
                raise HTTPException(400, "账号 ID 无效。")
            auth.store.append_audit(AuditEvent(auth.clock(), AuditAction.VIEW, session.username))
        live = signin_admin is not None
        matched = None
        if live:
            all_accounts = live_accounts(session)
            if all_accounts is None:
                live = False
            else:
                matched = next((item for item in all_accounts if item.account == account_id), None)
        usage = None
        if ops_metrics is not None and (matched is None or matched.state == "bound"):
            try:
                usage = ops_metrics.user_summary(session.username, account_id)
            except OpsMetricsUnavailable:
                usage = None
        return beta_user_pages.user_360_page(
            session, account_id, matched,
            live=live,
            metrics_configured=ops_metrics is not None,
            usage=usage,
            can_manage=session.role in BETA_MANAGE_ROLES,
        )

    async def change_account(
        request: Request, names: tuple[str, ...], action: Callable[[dict[str, str]], AccountAction],
    ) -> Response:
        fields = await read_form(request, origin, names)
        token = session_token(request)
        try:
            chosen = action(fields)
            # A mistyped confirmation is a rejected request, audited like any other refusal.
            password = fields.get("password", "") if fields.get("password") == fields.get("confirm", "") else ""
            await to_thread(auth.manage_account, token, fields["csrf"], chosen, fields["username"],
                            fields.get("role", ""), password)
        except InvalidAccount:
            return pages.accounts_page(*await to_thread(auth.inspect_accounts, token), rejected=True)
        try:
            return pages.accounts_page(*await to_thread(auth.inspect_accounts, token), saved=True)
        except AuthenticationRequired:
            # The administrator reset the own password: every session of the account just ended.
            response = RedirectResponse("/login", status_code=303)
            response.delete_cookie(SESSION_COOKIE, **COOKIE_POLICY)
            return response

    def listed_action(fields: dict[str, str]) -> AccountAction:
        try:
            chosen = AccountAction(fields["action"])
        except ValueError:
            raise HTTPException(400, "操作有误。") from None
        if chosen in (AccountAction.CREATE, AccountAction.RESET_PASSWORD):
            raise HTTPException(400, "操作有误。")
        return chosen

    @app.post("/admin/accounts")
    async def manage_account(request: Request) -> Response:
        return await change_account(request, ACCOUNT_FORM, listed_action)

    @app.post("/admin/accounts/create")
    async def create_account(request: Request) -> Response:
        return await change_account(request, ACCOUNT_CREATE_FORM, lambda _fields: AccountAction.CREATE)

    @app.post("/admin/accounts/password")
    async def reset_password(request: Request) -> Response:
        return await change_account(request, ACCOUNT_PASSWORD_FORM, lambda _fields: AccountAction.RESET_PASSWORD)

    @app.get("/admin/audit")
    def audit(request: Request) -> Response:
        filters = {name: request.query_params.get(name, "") for name in ("start", "end", "actor", "action", "result")}
        try:
            start = date.fromisoformat(filters["start"]) if filters["start"] else date.min
            end = date.fromisoformat(filters["end"]) if filters["end"] else date.max
            action = AuditAction(filters["action"]) if filters["action"] else None
            result = AuditResult(filters["result"]) if filters["result"] else None
        except ValueError:
            raise HTTPException(400, "审计筛选条件有误。") from None
        actor = filters["actor"]
        if start > end or (actor and not USERNAME.fullmatch(actor)):
            raise HTTPException(400, "审计筛选条件有误。")
        session, events = auth.inspect_audit(session_token(request))
        selected = tuple(event for event in events if (
            start <= datetime.fromtimestamp(event.timestamp, UTC).date() <= end
            and (not actor or event.actor == actor)
            and (action is None or event.action == action)
            and (result is None or event.result == result)
        ))
        return pages.audit_page(session, selected, filters)

    if not enable_demo:
        return app

    assert work_queue is not None and workspace is not None and ops is not None

    def queue_session(request: Request, *, touch: bool = True) -> Session:
        return auth.require_session(session_token(request), roles=QUEUE_READ_ROLES, touch=touch)

    def selected_item(reference: str) -> QueueItem:
        selected = work_queue.item(reference) if TOKEN.fullmatch(reference) else None
        if selected is None:
            raise HTTPException(404, "找不到该信号。")
        return selected

    def with_demo_case(item: QueueItem) -> QueueItem:
        case_id = workspace.case_for_signal(item.signal.signal_id)
        return replace(item, case_id=case_id) if case_id and item.case_id is None else item

    @app.get("/queue")
    def queue_view(request: Request) -> Response:
        with workspace.lock, auth.store.locked():
            session = queue_session(request)
            signal_type = request.query_params.get("type", "")
            status = request.query_params.get("status", "")
            if (signal_type and signal_type not in queue_pages.TYPE_LABELS) or (status and status not in queue_pages.STATUS_LABELS):
                raise HTTPException(400, "筛选条件有误。")
            reference = request.query_params.get("signal", "")
            selected = with_demo_case(selected_item(reference)) if reference else None
            items = tuple(with_demo_case(item) for item in work_queue.snapshot()
                          if (not signal_type or item.signal.signal_type == signal_type)
                          and (not status or item.status == status))
            alerts = work_queue.alerts()
            case_access = None
            if (selected and session.role in OPS_DEMO_ROLES and not workspace.failed
                    and selected.case_id == workspace.case_for_signal(selected.signal.signal_id)
                    and selected.case_id is not None):
                identifier = UUID(selected.case_id)
                if workspace.owned(identifier, session.username) is not None:
                    case_access = "owned"
                elif workspace.unclaimed(identifier) is not None:
                    case_access = "unclaimed"
            auth.store.append_audit(AuditEvent(auth.clock(), AuditAction.VIEW, session.username,
                                              selected.case_id if selected else None,
                                              signal_reference=selected.reference if selected else None))
        return queue_pages.queue_page(session, items, selected, signal_type=signal_type, status=status,
                                      alerts=alerts, case_access=case_access)

    @app.get("/queue/alerts")
    def queue_alerts(request: Request) -> Response:
        with auth.store.locked():
            queue_session(request, touch=False)
            pending, revision = work_queue.alerts()
        return JSONResponse({"pending": pending, "revision": revision})

    @app.post("/queue/review")
    async def add_review(request: Request) -> Response:
        fields = await read_form(request, origin, REVIEW_FORM)
        return await to_thread(record_review, session_token(request), fields)

    def record_review(token: str, fields: dict[str, str]) -> Response:
        with auth.store.locked():
            session = auth.require_session(token, roles=QUEUE_REVIEW_ROLES, csrf=fields["csrf"])
            item = selected_item(fields["signal"])
            timestamp = auth.clock()
            review = review_input(fields, session.username, timestamp)
            event = AuditEvent(timestamp, AuditAction.ANNOTATE, session.username, item.case_id,
                               AuditResult.SUCCESS if review else AuditResult.DENIED,
                               signal_reference=item.reference)
            if review is not None:
                work_queue.append_review(item, review)
            auth.store.append_audit(event)
            if review is None:
                items, alerts = work_queue.snapshot(), work_queue.alerts()
        if review is None:
            return queue_pages.queue_page(session, items, item, signal_type="", status="", alerts=alerts,
                                          invalid_review=True)
        return RedirectResponse(f"/queue?{urlencode({'signal': item.reference})}", status_code=303)

    @app.get("/queue/export")
    def queue_export(request: Request) -> Response:
        with auth.store.locked():
            session = auth.require_session(session_token(request), roles=QUEUE_REVIEW_ROLES)
            items = work_queue.snapshot()
            auth.store.append_audit(AuditEvent(auth.clock(), AuditAction.EXPORT, session.username))
        return JSONResponse(
            {"schema_version": "jt-workbench-review-export.v1",
             "samples": [evaluation_sample(item, item.reviews[-1]) for item in items if item.reviews]},
            headers={"Content-Disposition": 'attachment; filename="jt-review-samples.json"'},
        )

    def case_identifier(value: str) -> UUID:
        try:
            parsed = UUID(value)
        except ValueError:
            raise HTTPException(404, "找不到该案件。") from None
        if parsed.version != 4 or str(parsed) != value:
            raise HTTPException(404, "找不到该案件。")
        return parsed

    def case_session(token: str, csrf: str | None = None) -> Session:
        session = auth.require_session(token, roles=OPS_DEMO_ROLES, csrf=csrf)
        if workspace.failed:
            raise HTTPException(503, "演练案件暂不可用。")
        return session

    def owned_case(case_id: UUID, session: Session) -> CaseExecution:
        execution = workspace.owned(case_id, session.username)
        if execution is None:
            raise HTTPException(404, "找不到该案件。")
        return execution

    @app.get("/cases")
    def list_cases(request: Request) -> Response:
        with workspace.lock, auth.store.locked():
            session = case_session(session_token(request))
            entries = workspace.listing(session.username)
            auth.store.append_audit(AuditEvent(auth.clock(), AuditAction.VIEW, session.username))
        return case_pages.case_list(session, entries)

    @app.get("/cases/{case_id}")
    def show_case(request: Request, case_id: str) -> Response:
        with workspace.lock, auth.store.locked():
            session = case_session(session_token(request))
            identifier = case_identifier(case_id)
            execution = owned_case(identifier, session)
            auth.store.append_audit(AuditEvent(auth.clock(), AuditAction.VIEW, session.username, str(identifier)))
        return case_pages.case_detail(session, execution)

    @app.post("/cases/{case_id}/claim")
    async def claim_case(request: Request, case_id: str) -> Response:
        fields = await read_form(request, origin, ("csrf",))
        return await to_thread(record_claim, session_token(request), case_id, fields["csrf"])

    def record_claim(token: str, case_id: str, csrf: str) -> Response:
        with workspace.lock:
            with auth.store.locked():
                session = case_session(token, csrf)
                identifier = case_identifier(case_id)
                execution = workspace.unclaimed(identifier)
                if execution is None:
                    raise HTTPException(404, "找不到可认领的案件。")
                auth.store.append_audit(AuditEvent(
                    auth.clock(), AuditAction.DECIDE, session.username, str(identifier),
                    case_detail=CaseAuditDetail("claim", revision=execution.revision),
                ))
            workspace.assign(identifier, session.username)
        return RedirectResponse(f"/cases/{identifier}", status_code=303)

    @app.post("/cases/{case_id}/action")
    async def act_on_case(request: Request, case_id: str) -> Response:
        fields = await read_form(request, origin, CASE_FORM)
        return await to_thread(record_case_action, session_token(request), case_id, fields)

    def record_case_action(token: str, case_id: str, fields: dict[str, str]) -> Response:
        changed = False
        with workspace.lock:
            try:
                with auth.store.locked():
                    session = case_session(token, fields["csrf"])
                    identifier = case_identifier(case_id)
                    owned_case(identifier, session)
                    action, revision = fields["action"], fields["revision"]
                    if action not in ("advance", "confirm", "reject") or not CASE_REVISION.fullmatch(revision):
                        raise HTTPException(400, "案件操作有误。")
                    result = workspace.act(identifier, session.username, cast(StaffAction, action), int(revision))
                    changed = result.audit.outcome == "applied"
                    auth.store.append_audit(workbench_audit(result.audit))
            except Exception:
                # JT1's synthetic state is in-process. Never serve an applied but unaudited change.
                if changed:
                    workspace.failed = True
                raise
        if result.audit.reason is not None:
            return case_pages.case_detail(session, cast(CaseExecution, result.execution), reason=result.audit.reason)
        return RedirectResponse(f"/cases/{identifier}", status_code=303)

    def record_operations(token: str, csrf: str, detail: OperationsAuditDetail) -> None:
        with auth.store.locked():
            session = auth.require_session(token, roles=OPS_DEMO_ROLES, csrf=csrf)
            auth.store.append_audit(AuditEvent(auth.clock(), AuditAction.DECIDE, session.username,
                                              operations_detail=detail))

    @app.get("/operations")
    def list_requests(request: Request) -> Response:
        session = auth.require_session(session_token(request), roles=OPS_DEMO_ROLES)
        return operations_pages.request_list(session, ops.requests())

    @app.get("/operations/requests/{request_id}")
    def show_request(request: Request, request_id: str) -> Response:
        session = auth.require_session(session_token(request), roles=OPS_DEMO_ROLES)
        item = ops.request(request_id)
        if item is None:
            raise HTTPException(404, "找不到演示请求。")
        return operations_pages.request_detail(session, item)

    @app.get("/operations/leads")
    def list_leads(request: Request) -> Response:
        session = auth.require_session(session_token(request), roles=OPS_DEMO_ROLES)
        return operations_pages.lead_list(session, ops.leads())

    def apply_request(token: str, request_id: str, fields: dict[str, str]) -> Response:
        auth.require_session(token, roles=OPS_DEMO_ROLES, csrf=fields["csrf"], touch=False)
        if not CASE_REVISION.fullmatch(fields["seq"]):
            raise HTTPException(400, "演示请求版本有误。")
        try:
            ops.change_request(request_id, fields["target"], int(fields["seq"]), fields["evidence"], fields["amount"],
                               lambda detail: record_operations(token, fields["csrf"], detail))
        except OperationMissing:
            raise HTTPException(404, "找不到演示请求。") from None
        except OperationConflict:
            raise HTTPException(409, "演示状态已更新或不允许此操作。") from None
        except EvidenceRequired:
            raise HTTPException(400, "请填写演示凭据，并在报价时提供有效金额。") from None
        return RedirectResponse(f"/operations/requests/{request_id}", status_code=303)

    @app.post("/operations/requests/{request_id}")
    async def change_request(request: Request, request_id: str) -> Response:
        fields = await read_form(request, origin, REQUEST_FORM)
        return await to_thread(apply_request, session_token(request), request_id, fields)

    def apply_lead(token: str, client_request_id: str, fields: dict[str, str]) -> Response:
        auth.require_session(token, roles=OPS_DEMO_ROLES, csrf=fields["csrf"], touch=False)
        try:
            ops.change_lead(client_request_id, fields["target"],
                            lambda detail: record_operations(token, fields["csrf"], detail))
        except OperationMissing:
            raise HTTPException(404, "找不到演示线索。") from None
        except OperationConflict:
            raise HTTPException(409, "演示线索状态已更新或不允许此操作。") from None
        return RedirectResponse("/operations/leads", status_code=303)

    @app.post("/operations/leads/{client_request_id}")
    async def change_lead(request: Request, client_request_id: str) -> Response:
        fields = await read_form(request, origin, LEAD_FORM)
        return await to_thread(apply_lead, session_token(request), client_request_id, fields)

    return app
