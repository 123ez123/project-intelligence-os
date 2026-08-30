import logging

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.schemas import (
    HealthResponse,
    JobCreate,
    JobCreateResponse,
    JobRead,
    ReadyResponse,
)
from app.core.config import get_settings
from app.db.models import SystemJob
from app.db.session import get_session
from app.jobs.service import create_job


router = APIRouter()
logger = logging.getLogger(__name__)


@router.get("/health", response_model=HealthResponse, tags=["system"])
async def health() -> HealthResponse:
    settings = get_settings()
    return HealthResponse(status="ok", service=settings.app_name)


@router.get("/ready", response_model=ReadyResponse, tags=["system"])
async def ready(session: AsyncSession = Depends(get_session)) -> ReadyResponse:
    try:
        await session.execute(text("SELECT 1"))
    except Exception as exc:
        # 就绪检查必须返回失败，不能“吞错误后伪装健康”。
        # 对外不直接暴露数据库异常细节，完整信息留在服务日志中。
        logger.exception("Database readiness check failed")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={"code": "DATABASE_NOT_READY", "message": "Database is not ready"},
        ) from exc
    return ReadyResponse(status="ready", database="ok")


@router.post(
    "/api/v1/jobs",
    response_model=JobCreateResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["jobs"],
)
async def submit_job(
    payload: JobCreate, session: AsyncSession = Depends(get_session)
) -> JobCreateResponse:
    result = await create_job(
        session,
        job_type=payload.job_type,
        request_id=payload.request_id,
        dedupe_key=payload.dedupe_key,
        payload=payload.payload,
        max_retries=payload.max_retries,
        estimated_cost_cny=payload.estimated_cost_cny,
    )
    return JobCreateResponse(created=result.created, job=JobRead.model_validate(result.job))


@router.get("/api/v1/jobs/{job_id}", response_model=JobRead, tags=["jobs"])
async def get_job(job_id: str, session: AsyncSession = Depends(get_session)) -> JobRead:
    job = await session.scalar(select(SystemJob).where(SystemJob.id == job_id))
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found")
    return JobRead.model_validate(job)
