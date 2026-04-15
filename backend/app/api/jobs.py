from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload

from app.database import get_db
from app.models.action_log import ActionLog
from app.models.job import WarmupJob
from app.models.user import User
from app.schemas.job import (
    JobDetailResponse,
    JobResponse,
    build_job_detail_response,
    build_job_response,
)
from app.services.debug_artifacts import list_job_artifacts
from app.services.auth import get_current_user

router = APIRouter(prefix="/api/jobs", tags=["jobs"])


@router.get("")
async def list_jobs(
    status: str | None = Query(None),
    account_id: UUID | None = Query(None),
    date_from: datetime | None = Query(None),
    date_to: datetime | None = Query(None),
    page: int = Query(1, ge=1),
    per_page: int = Query(20, ge=1, le=100),
    _user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    stmt = select(WarmupJob).options(joinedload(WarmupJob.account))

    if status:
        stmt = stmt.where(WarmupJob.status == status)
    if account_id:
        stmt = stmt.where(WarmupJob.account_id == account_id)
    if date_from:
        stmt = stmt.where(WarmupJob.scheduled_at >= date_from)
    if date_to:
        stmt = stmt.where(WarmupJob.scheduled_at <= date_to)

    # Count total
    count_stmt = select(func.count()).select_from(stmt.subquery())
    total = await db.scalar(count_stmt) or 0

    # Paginate
    stmt = stmt.order_by(WarmupJob.scheduled_at.desc())
    stmt = stmt.offset((page - 1) * per_page).limit(per_page)

    result = await db.execute(stmt)
    jobs = result.scalars().unique().all()

    items = [
        build_job_response(job).model_dump(mode="json")
        for job in jobs
    ]

    return {
        "items": items,
        "total": total,
        "page": page,
        "per_page": per_page,
        "pages": max(1, (total + per_page - 1) // per_page),
    }

# Keep literal routes like /upcoming above the dynamic /{job_id} route so
# future router edits cannot accidentally treat "upcoming" as a job identifier.
@router.get("/upcoming", response_model=list[JobResponse])
@router.get("/upcoming/", response_model=list[JobResponse], include_in_schema=False)
async def list_upcoming_jobs(
    limit: int = Query(50, ge=1, le=200),
    account_id: UUID | None = Query(None),
    _user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[JobResponse]:
    now = datetime.now(timezone.utc)
    stmt = (
        select(WarmupJob)
        .options(joinedload(WarmupJob.account))
        .where(WarmupJob.scheduled_at >= now)
        .order_by(WarmupJob.scheduled_at.asc())
        .limit(limit)
    )
    if account_id:
        stmt = stmt.where(WarmupJob.account_id == account_id)

    result = await db.execute(stmt)
    jobs = result.scalars().unique().all()
    return [build_job_response(job) for job in jobs]


@router.get("/{job_id}", response_model=JobDetailResponse)
@router.get("/{job_id}/", response_model=JobDetailResponse, include_in_schema=False)
async def get_job_detail(
    job_id: UUID,
    _user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> JobDetailResponse:
    result = await db.execute(
        select(WarmupJob)
        .options(joinedload(WarmupJob.account))
        .where(WarmupJob.id == job_id)
    )
    job = result.scalars().unique().first()
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")

    action_log_result = await db.execute(
        select(ActionLog)
        .where(ActionLog.job_id == job_id)
        .order_by(ActionLog.executed_at.asc())
    )
    action_logs = action_log_result.scalars().all()
    return build_job_detail_response(job, action_logs=action_logs)


@router.get("/{job_id}/artifacts/{artifact_id}")
async def get_job_artifact(
    job_id: UUID,
    artifact_id: str,
    _user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> FileResponse:
    result = await db.execute(
        select(WarmupJob).where(WarmupJob.id == job_id)
    )
    job = result.scalars().first()
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")

    action_log_result = await db.execute(
        select(ActionLog)
        .where(ActionLog.job_id == job_id)
        .order_by(ActionLog.executed_at.asc())
    )
    action_logs = action_log_result.scalars().all()
    artifact = next(
        (
            item
            for item in list_job_artifacts(job.id, action_logs)
            if item["id"] == artifact_id
        ),
        None,
    )
    if artifact is None or not artifact["path"]:
        raise HTTPException(status_code=404, detail="Artifact not found")

    return FileResponse(
        artifact["path"],
        media_type=artifact["content_type"],
        filename=f"{artifact_id}",
    )
