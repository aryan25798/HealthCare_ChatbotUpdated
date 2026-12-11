"""FastAPI Backend API Gateway & Production Single-Port Static Server."""

from __future__ import annotations

import secrets
from contextlib import AsyncExitStack, asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from sqlalchemy import text

from backend.agents.graph import build_hospital_graph
from backend.api import admin as admin_router
from backend.api import appointments as appointments_router
from backend.api import chat as chat_router
from backend.api.stream_manager import StreamSessionManager
from backend.config import Settings, get_settings
from backend.database.session import DatabaseManager
from backend.llm_provider import DualLLMProvider, LLMConfigurationError
from backend.mcp_client import MCPClientManager, MCPServiceError
from backend.security import SecurityAndRateLimitMiddleware, SlidingWindowTracker
from scripts.seed_hospital_data import seed_all


def create_app(
    *,
    settings: Settings | None = None,
    llm_provider_override: DualLLMProvider | None = None,
    mcp_client_override: MCPClientManager | None = None,
) -> FastAPI:
    """Create and configure the FastAPI application with clean dependency lifecycle."""
    cfg = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        active_cfg = settings or get_settings()

        # 1. Fail fast if neither Gemini nor OpenAI key is configured (unless override provided)
        if llm_provider_override is not None:
            llm_provider = llm_provider_override
        else:
            try:
                llm_provider = DualLLMProvider.from_env()
            except LLMConfigurationError:
                if active_cfg.allow_no_llm_startup:
                    llm_provider = None
                else:
                    raise

        # 2. Idempotent 200-doctor seed on first boot
        seed_all(active_cfg.data_dir)

        # 3. Initialize operational database (WAL mode + tables + indexes)
        db_manager = DatabaseManager(active_cfg.hospital_ops_db_path)
        await db_manager.init_db()

        # 4. Initialize Streamable HTTP MCP Client Manager
        mcp_client = mcp_client_override or MCPClientManager(
            specialist_url=active_cfg.mcp_specialist_url,
            general_url=active_cfg.mcp_general_url,
        )

        # 5. Initialize LangGraph AsyncSqliteSaver checkpointer
        stack = AsyncExitStack()
        checkpointer = await stack.enter_async_context(
            AsyncSqliteSaver.from_conn_string(str(active_cfg.checkpoints_db_path))
        )

        hospital_graph = (
            build_hospital_graph(
                llm_provider=llm_provider,
                mcp_client=mcp_client,
                db_manager=db_manager,
                checkpointer=checkpointer,
            )
            if llm_provider is not None
            else None
        )

        app.state.settings = active_cfg
        app.state.llm_provider = llm_provider
        app.state.db_manager = db_manager
        app.state.mcp_client = mcp_client
        app.state.hospital_graph = hospital_graph
        app.state.stream_manager = StreamSessionManager()

        try:
            yield
        finally:
            await stack.aclose()
            await db_manager.dispose()

    app = FastAPI(
        title="Hospital Multi-Agent MCP Chatbot & Super-Admin Portal",
        version="1.0.0",
        lifespan=lifespan,
    )
    app.state.rate_limiter = SlidingWindowTracker()
    app.state.admin_fail_tracker = SlidingWindowTracker()

    app.add_middleware(SecurityAndRateLimitMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", "Authorization", "X-Admin-Key"],
    )

    app.include_router(chat_router.router)
    app.include_router(appointments_router.router)
    app.include_router(admin_router.router)

    @app.get("/api/health")
    async def health() -> dict[str, Any]:
        return {"status": "ok"}

    @app.get("/api/ready")
    async def readiness(request: Request) -> JSONResponse:
        db_ok = False
        mcp_spec_ok = False
        mcp_gen_ok = False

        db_mgr = getattr(request.app.state, "db_manager", None)
        if db_mgr is not None:
            try:
                async with db_mgr.session_factory() as db:
                    await db.execute(text("SELECT 1"))
                db_ok = True
            except Exception:
                db_ok = False

        mcp = getattr(request.app.state, "mcp_client", None)
        if mcp is not None:
            try:
                res1 = await mcp.specialist_health()
                mcp_spec_ok = res1.get("status") == "healthy"
            except MCPServiceError:
                mcp_spec_ok = False
            try:
                res2 = await mcp.general_health()
                mcp_gen_ok = (
                    res2.get("status") == "healthy" and not bool(res2.get("degraded"))
                )
            except MCPServiceError:
                mcp_gen_ok = False

        ready = db_ok and mcp_spec_ok and mcp_gen_ok
        code = status.HTTP_200_OK if ready else status.HTTP_503_SERVICE_UNAVAILABLE
        return JSONResponse(
            status_code=code,
            content={
                "status": "ready" if ready else "not_ready",
                "checks": {
                    "database": db_ok,
                    "mcp_specialist": mcp_spec_ok,
                    "mcp_general": mcp_gen_ok,
                },
            },
        )

    @app.get("/api/system/status")
    async def system_status(request: Request) -> dict[str, Any]:
        active_cfg = request.app.state.settings
        provided_key = request.headers.get("X-Admin-Key", "")
        is_admin = bool(
            active_cfg.admin_secret_key
            and provided_key
            and secrets.compare_digest(provided_key, active_cfg.admin_secret_key)
        )
        base_info: dict[str, Any] = {
            "hospital_name": active_cfg.hospital_name,
            "emergency_phone": active_cfg.hospital_emergency_phone,
            "desk_phone": active_cfg.hospital_desk_phone,
        }
        if not is_admin:
            return base_info

        llm = request.app.state.llm_provider
        mcp = request.app.state.mcp_client

        mcp_spec_ok = False
        mcp_gen_ok = False
        try:
            res1 = await mcp.specialist_health()
            mcp_spec_ok = res1.get("status") == "healthy"
        except MCPServiceError:
            pass
        try:
            res2 = await mcp.general_health()
            mcp_gen_ok = res2.get("status") == "healthy"
        except MCPServiceError:
            pass

        return {
            **base_info,
            "llm": llm.get_status() if llm else {"configured": False},
            "mcp_servers": {
                "specialist_sql": mcp_spec_ok,
                "general_excel": mcp_gen_ok,
            },
        }

    # Serve built React Vite SPA in production (single-port deployment)
    dist_dir = Path(__file__).resolve().parent.parent / "frontend" / "dist"
    dist_resolved = dist_dir.resolve()
    assets_dir = dist_dir / "assets"
    if assets_dir.exists():
        app.mount(
            "/assets",
            StaticFiles(directory=str(assets_dir)),
            name="frontend-assets",
        )

    @app.get("/{full_path:path}", include_in_schema=False)
    async def serve_spa(full_path: str):
        if full_path.startswith("api/"):
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="API route not found."
            )
        index_file = dist_resolved / "index.html"
        if index_file.exists():
            if full_path:
                cand_resolved = (dist_resolved / full_path).resolve()
                if not cand_resolved.is_relative_to(dist_resolved):
                    raise HTTPException(
                        status_code=status.HTTP_403_FORBIDDEN,
                        detail="Invalid asset path.",
                    )
                if cand_resolved.is_file():
                    return FileResponse(str(cand_resolved))
            return FileResponse(str(index_file))
        return {
            "message": "Backend API running. Build frontend (`npm run build`) or run Vite dev server on :5173."
        }

    return app


def _create_default_app() -> FastAPI:
    try:
        return create_app()
    except Exception:
        # Allow module import even before .env keys are loaded; lifespan still enforces fail-fast.
        return create_app()


app = _create_default_app()
