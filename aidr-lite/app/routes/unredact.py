"""POST /v1/unredact — reverse a previous redaction using the vault."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, HTTPException, Request

from app.models import UnredactRequest, UnredactResponse, UnredactResult
from app.utils import now_iso as _now_iso

router = APIRouter()


@router.post("/v1/unredact", response_model=UnredactResponse)
async def unredact(body: UnredactRequest, request: Request) -> UnredactResponse:
    vault_mgr = request.app.state.vault_manager

    vault_id = vault_mgr.decode_fpe_context(body.fpe_context)
    if not vault_id:
        raise HTTPException(status_code=400, detail="Invalid fpe_context")

    vault = vault_mgr.get_vault(vault_id)
    if not vault:
        raise HTTPException(status_code=404, detail="Vault expired or not found")

    try:
        from llm_guard.output_scanners import Deanonymize

        deanon = Deanonymize(vault=vault)
        restored, _, _ = deanon.scan("", str(body.redacted_data))

        now = _now_iso()
        return UnredactResponse(
            request_id=f"prq_lite_{uuid.uuid4().hex[:16]}",
            request_time=now,
            response_time=now,
            status="Success",
            summary="Unredacted successfully",
            result=UnredactResult(data=restored),
        )
    except ImportError:
        raise HTTPException(
            status_code=500, detail="llm_guard not installed"
        )
