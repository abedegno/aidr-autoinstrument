"""POST /v1/guard_chat_completions — main guard evaluation endpoint."""

from __future__ import annotations

import asyncio
import time
import uuid

from fastapi import APIRouter, Request

from app.models import GuardRequest, GuardResponse, GuardResult
from app.utils import now_iso as _now_iso

router = APIRouter()


@router.post("/v1/guard_chat_completions", response_model=GuardResponse)
async def guard_chat_completions(body: GuardRequest, request: Request) -> GuardResponse:
    engine = request.app.state.scanner_engine
    vault_mgr = request.app.state.vault_manager
    log = request.app.state.interaction_log
    policy = request.app.state.policy

    messages = body.guard_input.get("messages", [])
    event_type = body.event_type
    all_text = " ".join(m.get("content", "") for m in messages)

    # Create per-request vault
    vault_id, vault = vault_mgr.create_vault()

    # Run full scan in thread pool (LLM Guard models are synchronous)
    t0 = time.monotonic()
    scan_result = await asyncio.to_thread(
        engine.scan, all_text, event_type, vault_id, vault
    )
    latency_ms = (time.monotonic() - t0) * 1000

    # Build guard_output when text was transformed
    guard_output: dict | None = None
    fpe_context: str | None = None

    if scan_result.transformed:
        # Re-scan each message individually so per-message content is correct
        # while reusing the same vault for consistent unredact
        transformed_msgs: list[dict] = []
        for msg in messages:
            content = msg.get("content", "")
            if content.strip():
                msg_result = await asyncio.to_thread(
                    engine.scan_single, content, vault_id, vault
                )
                transformed_msgs.append(
                    {
                        "role": msg.get("role", "user"),
                        "content": msg_result.guard_output_text or content,
                    }
                )
            else:
                transformed_msgs.append(
                    {"role": msg.get("role", "user"), "content": content}
                )

        guard_output = {"messages": transformed_msgs}
        fpe_context = vault_mgr.encode_fpe_context(vault_id)

    # Build response
    now = _now_iso()
    request_id = f"prq_lite_{uuid.uuid4().hex[:16]}"
    summary = " ".join(scan_result.summary_parts) or "No threats detected."

    response = GuardResponse(
        request_id=request_id,
        request_time=now,
        response_time=now,
        status="Success",
        summary=summary,
        result=GuardResult(
            blocked=scan_result.blocked,
            transformed=scan_result.transformed,
            guard_output=guard_output,
            policy=policy.name,
            detectors=scan_result.detectors,
            access_rules={},
            fpe_context=fpe_context,
        ),
    )

    # Log interaction asynchronously
    await asyncio.to_thread(
        log.log_event,
        request_id=request_id,
        timestamp=now,
        event_type=event_type,
        policy=policy.name,
        blocked=scan_result.blocked,
        transformed=scan_result.transformed,
        latency_ms=latency_ms,
        summary=summary,
        input_messages=messages,
        output_messages=guard_output.get("messages") if guard_output else None,
        detectors_json=scan_result.detectors,
        app_id=body.app_id,
        user_id=body.user_id,
        llm_provider=body.llm_provider,
        model=body.model,
        source_ip=body.source_ip,
    )

    return response
