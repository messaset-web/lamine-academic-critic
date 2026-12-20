"""Password-gated private preview for the literary community UI."""
from __future__ import annotations

import base64
import binascii
import hmac
import os
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, PlainTextResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles

ROOT = Path(__file__).resolve().parent.parent
DEMO_DIR = ROOT / "community-demo"
USERNAME = os.getenv("PREVIEW_USERNAME", "preview")
PASSWORD = os.getenv("PREVIEW_PASSWORD", "")

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

@app.middleware("http")
async def require_preview_credentials(request: Request, call_next):
    if request.url.path == "/healthz":
        return PlainTextResponse("ok")
    if not PASSWORD:
        return PlainTextResponse("Preview credentials are not configured.", status_code=503)
    header = request.headers.get("authorization", "")
    supplied_user = supplied_password = ""
    if header.startswith("Basic "):
        try:
            decoded = base64.b64decode(header[6:], validate=True).decode("utf-8")
            supplied_user, supplied_password = decoded.split(":", 1)
        except (binascii.Error, UnicodeDecodeError, ValueError):
            pass
    user_ok = hmac.compare_digest(supplied_user.encode(), USERNAME.encode())
    pass_ok = hmac.compare_digest(supplied_password.encode(), PASSWORD.encode())
    if not (user_ok and pass_ok):
        return Response(
            status_code=401,
            headers={
                "WWW-Authenticate": 'Basic realm="Literary Community Private Preview", charset="UTF-8"',
                "Cache-Control": "no-store",
                "X-Content-Type-Options": "nosniff",
                "X-Frame-Options": "DENY",
                "Referrer-Policy": "no-referrer",
            },
        )
    response = await call_next(request)
    response.headers["Cache-Control"] = "private, no-store, max-age=0"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    return response

@app.get("/healthz")
def healthz():
    return {"status": "ok"}

@app.get("/", include_in_schema=False)
def community_home():
    # The private preview must open the real API-backed experience, never the
    # browser-local mock feed.
    return RedirectResponse(url="/index.html?mode=api", status_code=307)


app.mount("/", StaticFiles(directory=str(DEMO_DIR), html=True), name="community-preview")
