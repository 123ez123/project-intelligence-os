from datetime import datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.core.enums import JobStatus, JobType


class JobCreate(BaseModel):
    job_type: JobType
    request_id: str = Field(min_length=1, max_length=200)
    dedupe_key: str = Field(min_length=1, max_length=500)
    payload: dict[str, Any] = Field(default_factory=dict)
    max_retries: int = Field(default=2, ge=0, le=10)
    estimated_cost_cny: Decimal = Field(default=Decimal("0"), ge=0)


class JobRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    job_type: JobType
    status: JobStatus
    request_id: str
    dedupe_key: str
    retry_count: int
    max_retries: int
    estimated_cost_cny: Decimal
    actual_cost_cny: Decimal | None
    created_at: datetime
    started_at: datetime | None
    completed_at: datetime | None
    error_code: str | None
    error_message: str | None


class JobCreateResponse(BaseModel):
    created: bool
    job: JobRead


class HealthResponse(BaseModel):
    status: str
    service: str


class ReadyResponse(BaseModel):
    status: str
    database: str

