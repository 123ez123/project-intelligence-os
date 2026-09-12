from contextlib import asynccontextmanager
from collections.abc import AsyncIterator
from secrets import compare_digest

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.routes import router
from app.api.hermes import router as hermes_router
from app.core.config import get_settings
from app.db.session import SessionFactory
from app.jobs.service import recover_stale_jobs


settings = get_settings()


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    # 服务启动时只恢复超时 Job，不在这里自动建表；表结构由 Alembic 管理。
    async with SessionFactory() as session:
        await recover_stale_jobs(session)
    yield


app = FastAPI(
    title=settings.app_name,
    version="0.1.0",
    docs_url="/docs" if settings.is_development else None,
    redoc_url=None,
    lifespan=lifespan,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.web_origin],
    allow_credentials=False,
    allow_methods=["GET", "POST", "PATCH", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-Request-ID", "X-Hermes-Access-Token"],
)


@app.middleware("http")
async def enforce_single_user_api_boundary(request: Request, call_next):
    """保护工作台 API；Telegram webhook 继续使用自己的双重验签边界。"""

    path = request.url.path
    current_settings = get_settings()
    # Hermes 是本机聊天入口，不复用工作台的完整 Bearer Token。它只能访问
    # 自己的 GET 路由；缺少独立 Token 时即使在开发环境也必须失败关闭。
    if path.startswith("/api/v1/hermes/"):
        expected_hermes_token = current_settings.hermes_access_token
        provided_hermes_token = request.headers.get("X-Hermes-Access-Token", "")
        if not expected_hermes_token:
            return JSONResponse(
                status_code=503,
                content={
                    "detail": {
                        "code": "HERMES_API_NOT_CONFIGURED",
                        "message": "Hermes read-only API access is not configured",
                    }
                },
            )
        if not provided_hermes_token or not compare_digest(
            provided_hermes_token, expected_hermes_token
        ):
            return JSONResponse(
                status_code=401,
                content={"detail": {"code": "HERMES_API_AUTH_REQUIRED"}},
            )
        return await call_next(request)

    protected = path.startswith("/api/v1/") and path != "/api/v1/telegram/webhook"
    if not protected:
        return await call_next(request)

    expected = current_settings.api_access_token
    if not expected:
        if current_settings.is_development:
            return await call_next(request)
        return JSONResponse(
            status_code=503,
            content={
                "detail": {
                    "code": "API_AUTH_NOT_CONFIGURED",
                    "message": "Private API access is not configured",
                }
            },
        )

    authorization = request.headers.get("authorization", "")
    scheme, separator, provided = authorization.partition(" ")
    if not separator or scheme.lower() != "bearer":
        provided = ""
    if not provided or not compare_digest(provided, expected):
        return JSONResponse(
            status_code=401,
            headers={"WWW-Authenticate": "Bearer"},
            content={
                "detail": {
                    "code": "API_AUTH_REQUIRED",
                    "message": "Valid private API access is required",
                }
            },
        )
    return await call_next(request)


app.include_router(router)
app.include_router(hermes_router)
