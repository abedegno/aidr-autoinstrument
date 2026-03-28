"""GET /dashboard — serves the single-page security dashboard."""

from __future__ import annotations

import os

from fastapi import APIRouter
from fastapi.responses import FileResponse

router = APIRouter()


@router.get("/dashboard")
async def dashboard() -> FileResponse:
    html_path = os.path.join(
        os.path.dirname(__file__), "..", "static", "dashboard.html"
    )
    return FileResponse(html_path, media_type="text/html")
