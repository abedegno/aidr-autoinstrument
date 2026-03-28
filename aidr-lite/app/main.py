"""AIDR Lite — FastAPI application entry point."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from typing import AsyncIterator

from fastapi import FastAPI

from app.config import Settings, load_policy
from app.interaction_log import InteractionLog
from app.scanner_engine import ScannerEngine
from app.vault_manager import VaultManager


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Application lifespan: startup and shutdown logic."""
    settings = Settings.from_env()

    logging.basicConfig(
        level=getattr(logging, settings.LOG_LEVEL.upper(), logging.INFO)
    )

    policy = load_policy(settings.POLICY_FILE)
    app.state.policy = policy
    app.state.vault_manager = VaultManager()
    app.state.interaction_log = InteractionLog(settings.DB_PATH)

    logging.info("Loading LLM Guard scanners...")
    app.state.scanner_engine = ScannerEngine(policy)
    logging.info("AIDR Lite ready (policy=%s)", policy.name)

    yield
    # Shutdown cleanup (if needed in the future)


def create_app() -> FastAPI:
    """Build and configure the AIDR Lite FastAPI application."""

    app = FastAPI(
        title="AIDR Lite",
        description="Open-source AIDR-compatible API server powered by LLM Guard",
        version="0.1.0",
        docs_url="/docs",
        lifespan=lifespan,
    )

    @app.get("/health")
    async def health() -> dict:
        return {
            "status": "ok",
            "policy": (
                app.state.policy.name
                if hasattr(app.state, "policy")
                else "loading"
            ),
        }

    from app.routes import dashboard, guard, logs, unredact

    app.include_router(guard.router)
    app.include_router(unredact.router)
    app.include_router(logs.router)
    app.include_router(dashboard.router)

    return app


app = create_app()
