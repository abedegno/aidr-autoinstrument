"""GET /v1/logs and /v1/logs/stats — interaction log query endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Request

router = APIRouter()


@router.get("/v1/logs")
async def get_logs(
    request: Request,
    limit: int = 50,
    detector: str | None = None,
    action: str | None = None,
) -> list[dict]:
    log = request.app.state.interaction_log
    events = log.get_recent(limit=limit)

    # Optional client-side filtering (simpler than SQL for POC)
    if detector:
        events = [
            e
            for e in events
            if isinstance(e.get("detectors_json"), dict)
            and detector in e["detectors_json"]
            and e["detectors_json"][detector].get("detected")
        ]

    if action:
        if action == "blocked":
            events = [e for e in events if e.get("blocked")]
        elif action == "transformed":
            events = [e for e in events if e.get("transformed")]
        elif action == "clean":
            events = [
                e for e in events if not e.get("blocked") and not e.get("transformed")
            ]

    return events


@router.get("/v1/logs/stats")
async def get_stats(request: Request) -> dict:
    log = request.app.state.interaction_log
    return log.get_stats()
