"""Private HTML backup status page. Token-gated, not indexed, rate-limited."""
from __future__ import annotations

import logging
import time
from collections import defaultdict, deque

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse

from app.core.config import get_settings
from app.core.errors import error_payload
from app.services.erp import backups as store
from app.services.erp.common import Forbidden

logger = logging.getLogger("madweb.backup_status")
router = APIRouter()

COOKIE = "backup_status"
WINDOW_SECONDS = 600
LIMIT = 20
_hits: dict[str, deque[float]] = defaultdict(deque)

PAGE = """<!doctype html>
<html lang="en"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex,nofollow,noarchive">
<title>Backup status</title>
<style>
body{{margin:0;font:16px/1.4 Arial,sans-serif;background:#eef1f5;color:#181818}}
main{{max-width:640px;margin:0 auto;padding:20px}}
h1{{font-size:1.3rem}}
.card{{background:#fff;border-radius:10px;padding:16px;margin:12px 0;box-shadow:0 1px 5px #0001}}
.row{{display:flex;justify-content:space-between;gap:12px;padding:8px 0;border-bottom:1px solid #eee}}
.row:last-child{{border:0}}
.ok{{color:#1f6b40;font-weight:bold}}.fail{{color:#9b2335;font-weight:bold}}
input{{width:100%;padding:10px;border:1px solid #bbb;border-radius:5px;box-sizing:border-box}}
button{{margin-top:12px;border:0;background:#ffca00;color:#181818;font-weight:bold;padding:11px 15px;border-radius:6px}}
.err{{color:#a33;font-weight:bold}}
</style></head><body><main>
<h1>CRM backup status</h1>
{body}
</main></body></html>
"""


def _ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for", "")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def _rate_ok(ip: str) -> bool:
    now = time.time()
    queue = _hits[ip]
    while queue and now - queue[0] > WINDOW_SECONDS:
        queue.popleft()
    if len(queue) >= LIMIT:
        return False
    queue.append(now)
    return True


def _cookie_value() -> str:
    import hashlib
    import hmac

    settings = get_settings()
    token = (settings.backup_status_token or "").encode()
    return hmac.new(settings.jwt_secret.encode(), token, hashlib.sha256).hexdigest()


def _authorized(request: Request) -> bool:
    settings = get_settings()
    header = request.headers.get("x-backup-status-token")
    query = request.query_params.get("token")
    form_cookie = request.cookies.get(COOKIE)
    try:
        if header:
            store.require_status_token(header, settings)
            return True
        if query:
            store.require_status_token(query, settings)
            return True
        if form_cookie and form_cookie == _cookie_value():
            store.require_status_token(settings.backup_status_token, settings)
            return True
    except Forbidden:
        return False
    return False


def _log(request: Request, result: str) -> None:
    logger.info("backup-status ip=%s path=%s result=%s", _ip(request), request.url.path, result)


@router.get("/backup-status", response_class=HTMLResponse)
def backup_status_page(request: Request):
    if not _rate_ok(_ip(request)):
        _log(request, "rate_limited")
        return HTMLResponse(PAGE.format(body="<p class='err'>Too many attempts. Try later.</p>"), status_code=429)
    settings = get_settings()
    if not (settings.backup_status_token and len(settings.backup_status_token) >= 32):
        _log(request, "unconfigured")
        return HTMLResponse(PAGE.format(body="<p class='err'>Backup status is not enabled on this host.</p>"), status_code=404)
    if not _authorized(request):
        _log(request, "login_form")
        body = """<div class="card"><p>Enter the backup status token.</p>
        <form method="post" action="/backup-status">
        <input type="password" name="token" autocomplete="current-password" required>
        <button type="submit">View status</button></form></div>"""
        return HTMLResponse(PAGE.format(body=body), headers={"X-Robots-Tag": "noindex, nofollow, noarchive"})
    data = store.public_summary(settings)
    _log(request, "ok")
    failures = "".join(
        f"<div class='row'><span>{item.get('timestamp') or '-'}</span><span class='fail'>{item.get('filename') or ''}</span></div>"
        for item in data["recent_failures"]
    ) or "<p>No recent failures.</p>"
    status_cls = "ok" if data["system_status"] in {"OK", "IDLE"} else "fail"
    body = f"""
    <div class="card">
      <div class="row"><span>System</span><span class="{status_cls}">{data['system_status']}</span></div>
      <div class="row"><span>Last backup</span><span>{data['last_backup_at'] or '—'}</span></div>
      <div class="row"><span>Last status</span><span>{data['last_backup_status'] or '—'}</span></div>
      <div class="row"><span>Last success</span><span>{data['last_successful_at'] or '—'}</span></div>
      <div class="row"><span>Next scheduled</span><span>{data['next_scheduled_at']}</span></div>
      <div class="row"><span>Total backups</span><span>{data['total_count']}</span></div>
      <div class="row"><span>Failures</span><span>{data['failed_count']}</span></div>
    </div>
    <div class="card"><h2>Recent failures</h2>{failures}</div>
    """
    return HTMLResponse(PAGE.format(body=body), headers={"X-Robots-Tag": "noindex, nofollow, noarchive"})


@router.post("/backup-status")
async def backup_status_login(request: Request):
    if not _rate_ok(_ip(request)):
        _log(request, "rate_limited")
        return HTMLResponse(PAGE.format(body="<p class='err'>Too many attempts. Try later.</p>"), status_code=429)
    form = await request.form()
    token = str(form.get("token") or "")
    try:
        store.require_status_token(token)
    except Forbidden:
        _log(request, "denied")
        return HTMLResponse(PAGE.format(body="<p class='err'>Invalid token.</p>"), status_code=403)
    _log(request, "login_ok")
    response = RedirectResponse("/backup-status", status_code=303)
    secure = request.url.scheme == "https" or request.headers.get("x-forwarded-proto") == "https"
    response.set_cookie(
        COOKIE,
        _cookie_value(),
        httponly=True,
        samesite="lax",
        secure=secure,
        path="/backup-status",
        max_age=12 * 3600,
    )
    return response


@router.get("/api/v2/backup-status/public")
def backup_status_public_json(request: Request):
    if not _rate_ok(_ip(request)):
        _log(request, "rate_limited")
        return JSONResponse(status_code=429, content=error_payload("RATE_LIMITED", "Too many attempts."))
    header = request.headers.get("x-backup-status-token") or request.query_params.get("token")
    try:
        store.require_status_token(header)
    except Forbidden as exc:
        _log(request, "denied")
        return JSONResponse(status_code=403, content=error_payload("FORBIDDEN", str(exc)))
    _log(request, "ok")
    return store.public_summary()
