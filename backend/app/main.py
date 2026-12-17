from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Response
from fastapi.middleware.cors import CORSMiddleware
from redis import Redis
from sqlalchemy.orm import Session

from app.api import admin_router, announcement_router, auth_router, community_admin_router, inspiration_router, media_router, reference_router, router, user_group_router, user_router
from app.api.agent_routes import agent_router, oauth_router
from app.api.agent_content_routes import content_router
from app.services.mcp_server import build_mcp_server
from app.api.artwork_routes import artwork_router
from app.api.artwork_media_routes import artwork_media_router
from app.api.canvas_routes import canvas_router
from app.api.vision_routes import vision_router
from app.api.payment_routes import payment_router, admin_payment_router
from app.core.config import Settings, get_settings
from app.core.logging import configure_logging
from app.db.init_db import init_db
from app.db.session import get_db
from app.services.health import collect_core_health
from app.services.redis_client import get_redis


configure_logging()
settings = get_settings()
mcp_server, mcp_app = build_mcp_server()


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    async with mcp_server.session_manager.run():
        yield


app = FastAPI(
    title=settings.app_name,
    lifespan=lifespan,
    docs_url=None if settings.app_env == "production" else "/docs",
    redoc_url=None if settings.app_env == "production" else "/redoc",
    openapi_url=None if settings.app_env == "production" else "/openapi.json",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins,
    allow_credentials=False,
    allow_methods=["GET", "POST", "PUT", "DELETE"],
    allow_headers=["*"],
)

app.include_router(artwork_router, prefix=settings.api_v1_prefix)
app.include_router(artwork_media_router, prefix=settings.api_v1_prefix)
app.include_router(canvas_router, prefix=settings.api_v1_prefix)
app.include_router(vision_router, prefix=settings.api_v1_prefix)
app.include_router(payment_router, prefix=settings.api_v1_prefix)
app.include_router(admin_payment_router, prefix=settings.api_v1_prefix)
app.include_router(router, prefix=settings.api_v1_prefix)
app.include_router(auth_router, prefix=settings.api_v1_prefix)
app.include_router(user_router, prefix=settings.api_v1_prefix)
app.include_router(admin_router, prefix=settings.api_v1_prefix)
app.include_router(community_admin_router, prefix=settings.api_v1_prefix)
app.include_router(user_group_router, prefix=settings.api_v1_prefix)
app.include_router(announcement_router, prefix=settings.api_v1_prefix)
app.include_router(inspiration_router, prefix=settings.api_v1_prefix)
app.include_router(media_router, prefix=settings.api_v1_prefix)
app.include_router(reference_router, prefix=settings.api_v1_prefix)


@app.get("/api/healthz")
def legacy_healthz(
    response: Response,
    db: Session = Depends(get_db),
    redis_client: Redis = Depends(get_redis),
    settings: Settings = Depends(get_settings),
) -> dict[str, object]:
    components = collect_core_health(db=db, redis_client=redis_client, settings=settings)
    if any(component.get("status") != "ok" for component in components.values()):
        response.status_code = 503
        return {"status": "degraded", "components": components}
    return {"status": "ok", "components": components}

app.include_router(agent_router, prefix=f"{settings.api_v1_prefix}/agent")
app.include_router(oauth_router)
app.include_router(content_router)
# Registered after concrete /api routes, so browser APIs keep their own auth.
app.mount("/api", mcp_app)
