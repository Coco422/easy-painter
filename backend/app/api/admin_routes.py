from __future__ import annotations

import logging
import secrets
from collections import Counter
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from redis import Redis
from sqlalchemy import desc, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from starlette.requests import Request

from app.core.auth import hash_password, require_admin
from app.core.config import Settings, get_settings
from app.db.session import get_db
from app.models.credit_transaction import CreditTransaction, CreditTransactionType
from app.models.gallery_like import GalleryLike
from app.models.generation_job import GenerationJob, JobStatus
from app.models.inspiration import Inspiration
from app.models.job_charge import JobCharge, JobChargeStatus
from app.models.media import MediaState
from app.services.community import withdraw_pending
from app.models.model_config import ModelConfig
from app.services.model_pricing import normalize_credit_cost_by_size
from app.models.outbox_event import OutboxEvent
from app.models.redemption_code import RedemptionCode
from app.models.upstream_provider import UpstreamProvider
from app.models.user import User
from app.schemas.auth import AdminCreateUserRequest, AdminUpdateUserRequest, UserResponse
from app.schemas.inspiration import (
    AdminInspirationItem,
    BatchCreateInspirationsRequest,
    BatchCreateInspirationsResponse,
    CreateInspirationResponse,
)
from app.schemas.pagination import PageResponse
from app.services.artworks import original_available, timestamp
from app.services.storage import MinioStorageService, StorageError
from app.services.billing import adjust_user_credits
from app.services.job_lifecycle import mark_generation_failed
from app.services.media_lifecycle import enqueue_deletion, enqueue_job_reference_cleanup
from app.services.health import collect_admin_health
from app.services.auth_sessions import as_utc
from app.services.redis_client import get_redis
from app.services.reference_images import ReferenceImageValidationError, validate_reference_image
from app.services.group_policy import resolve_user_policy
from app.api.user_group_routes import default_group_code, get_assignable_group
from app.api.media_routes import job_media_url

logger = logging.getLogger(__name__)
admin_router = APIRouter()


def _admin_user_response(user: User, db: Session) -> UserResponse:
    _, policy = resolve_user_policy(db, user)
    return UserResponse(
        id=user.id, username=user.username, email=user.email, display_name=user.display_name,
        is_public=user.is_public, credits=user.credits,
        group={
            "code": policy.code, "name": policy.name,
            "billing_multiplier_bps": policy.billing_multiplier_bps,
            "generated_retention_hours": policy.generated_retention_hours,
            "reference_retention_hours": policy.reference_retention_hours,
            "max_reference_images": policy.max_reference_images,
        },
        created_at=user.created_at,
    )


class AdminMetricItem(BaseModel):
    label: str
    total: int
    succeeded: int = 0
    failed: int = 0
    credits: int = 0


class AdminOverviewResponse(BaseModel):
    window: str
    total_jobs: int
    succeeded_jobs: int
    failed_jobs: int
    queued_jobs: int
    processing_jobs: int
    success_rate: float
    p50_seconds: float | None = None
    p95_seconds: float | None = None
    avg_generation_seconds: float | None = None
    avg_total_seconds: float | None = None
    generation_duration_samples: int = 0
    total_duration_samples: int = 0
    refunded_credits: int
    refund_count: int
    active_users: int
    top_errors: list[dict[str, int | str]]
    models: list[AdminMetricItem]
    providers: list[AdminMetricItem]


def _percentile(values: list[float], percentile: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    index = (len(ordered) - 1) * percentile
    lower = int(index)
    upper = min(lower + 1, len(ordered) - 1)
    fraction = index - lower
    return round(ordered[lower] + (ordered[upper] - ordered[lower]) * fraction, 2)


def _duration_seconds(start: datetime | None, end: datetime | None) -> float | None:
    if start is None or end is None:
        return None
    seconds = (as_utc(end) - as_utc(start)).total_seconds()
    return seconds if seconds >= 0 else None


@admin_router.get("/admin/overview", response_model=AdminOverviewResponse)
def admin_overview(
    window: str = Query("24h", pattern="^(24h|7d|30d)$"),
    db: Session = Depends(get_db),
    _: dict = Depends(require_admin),
) -> AdminOverviewResponse:
    duration = {"24h": timedelta(hours=24), "7d": timedelta(days=7), "30d": timedelta(days=30)}[window]
    since = datetime.now(timezone.utc) - duration
    jobs = db.scalars(
        select(GenerationJob)
        .where(GenerationJob.created_at >= since)
        .order_by(desc(GenerationJob.created_at))
        .limit(10_000)
    ).all()
    charges = db.scalars(
        select(JobCharge).where(JobCharge.job_id.in_([job.id for job in jobs]))
    ).all() if jobs else []
    charge_map = {charge.job_id: charge for charge in charges}

    succeeded = [job for job in jobs if job.status == JobStatus.SUCCEEDED]
    failed = [job for job in jobs if job.status == JobStatus.FAILED]
    terminal_count = len(succeeded) + len(failed)
    durations = [
        max(0.0, (job.finished_at - job.started_at).total_seconds())
        for job in jobs
        if job.started_at and job.finished_at
    ]
    generation_durations = [
        seconds for job in succeeded
        if _duration_seconds(job.created_at, job.started_at) is not None
        if (seconds := _duration_seconds(job.started_at, job.finished_at)) is not None
    ]
    total_durations = [
        seconds for job in succeeded
        if (seconds := _duration_seconds(job.created_at, job.finished_at)) is not None
    ]
    refunds = db.scalars(
        select(CreditTransaction).where(
            CreditTransaction.transaction_type == CreditTransactionType.JOB_REFUND,
            CreditTransaction.created_at >= since,
        )
    ).all()

    model_stats: dict[str, AdminMetricItem] = {}
    provider_stats: dict[str, AdminMetricItem] = {}
    for job in jobs:
        charge = charge_map.get(job.id)
        credits = charge.amount if charge and charge.status == JobChargeStatus.SETTLED else 0
        model_label = job.model_label_snapshot or job.model
        provider_label = job.provider_name_snapshot or "未记录渠道"
        for bucket, label in ((model_stats, model_label), (provider_stats, provider_label)):
            item = bucket.setdefault(label, AdminMetricItem(label=label, total=0))
            item.total += 1
            item.credits += credits
            if job.status == JobStatus.SUCCEEDED:
                item.succeeded += 1
            elif job.status == JobStatus.FAILED:
                item.failed += 1

    errors = Counter((job.error_message or "未知失败")[:160] for job in failed)
    return AdminOverviewResponse(
        window=window,
        total_jobs=len(jobs),
        succeeded_jobs=len(succeeded),
        failed_jobs=len(failed),
        queued_jobs=sum(job.status == JobStatus.QUEUED for job in jobs),
        processing_jobs=sum(job.status == JobStatus.PROCESSING for job in jobs),
        success_rate=round(len(succeeded) / terminal_count * 100, 2) if terminal_count else 0.0,
        p50_seconds=_percentile(durations, 0.5),
        p95_seconds=_percentile(durations, 0.95),
        avg_generation_seconds=round(sum(generation_durations) / len(generation_durations), 2) if generation_durations else None,
        avg_total_seconds=round(sum(total_durations) / len(total_durations), 2) if total_durations else None,
        generation_duration_samples=len(generation_durations),
        total_duration_samples=len(total_durations),
        refunded_credits=sum(transaction.amount for transaction in refunds),
        refund_count=len(refunds),
        active_users=len({job.user_id for job in jobs if job.user_id}),
        top_errors=[{"message": message, "count": count} for message, count in errors.most_common(5)],
        models=sorted(model_stats.values(), key=lambda item: item.total, reverse=True)[:10],
        providers=sorted(provider_stats.values(), key=lambda item: item.total, reverse=True)[:10],
    )


@admin_router.get("/admin/health")
def admin_health(
    db: Session = Depends(get_db),
    redis_client: Redis = Depends(get_redis),
    settings: Settings = Depends(get_settings),
    _: dict = Depends(require_admin),
) -> dict[str, Any]:
    return collect_admin_health(db=db, redis_client=redis_client, settings=settings)


class AdminJobItem(BaseModel):
    job_id: str
    status: str
    prompt: str
    revised_prompt: str | None = None
    model: str
    size: str = "auto"
    aspect_ratio: str = "auto"
    username: str | None = None
    error_message: str | None = None
    provider_job_meta: dict[str, Any] | None = None
    image_url: str | None = None
    media_state: str = "none"
    media_expires_at: datetime | None = None
    reference_image_filename: str | None = None
    model_label: str | None = None
    provider_name: str | None = None
    credit_cost: int = 0
    billing_status: str = "not_charged"
    refunded_at: str | None = None
    execution_claimed: bool = False
    lease_expires_at: str | None = None
    outbox_status: str | None = None
    outbox_attempts: int = 0
    outbox_published_at: str | None = None
    outbox_last_error: str | None = None
    created_at: str
    started_at: str | None = None
    finished_at: str | None = None


class AdminJobPage(BaseModel):
    items: list[AdminJobItem]
    total: int
    page: int
    page_size: int


@admin_router.get("/admin/jobs", response_model=AdminJobPage)
def admin_list_jobs(
    db: Session = Depends(get_db),
    _: dict = Depends(require_admin),
    status_filter: JobStatus | None = Query(None, alias="status"),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=100),
) -> AdminJobPage:
    stmt = select(GenerationJob).order_by(desc(GenerationJob.created_at), desc(GenerationJob.id))
    count_stmt = select(func.count()).select_from(GenerationJob)
    if status_filter:
        stmt = stmt.where(GenerationJob.status == status_filter)
        count_stmt = count_stmt.where(GenerationJob.status == status_filter)
    total = db.scalar(count_stmt) or 0
    stmt = stmt.offset((page - 1) * page_size).limit(page_size)
    jobs = db.scalars(stmt).all()
    user_ids = {job.user_id for job in jobs if job.user_id}
    user_map = {
        user.id: user.username
        for user in db.scalars(select(User).where(User.id.in_(user_ids))).all()
    } if user_ids else {}
    charge_map = {
        charge.job_id: charge
        for charge in db.scalars(select(JobCharge).where(JobCharge.job_id.in_([job.id for job in jobs]))).all()
    } if jobs else {}
    outbox_map: dict[str, OutboxEvent] = {}
    if jobs:
        events = db.scalars(
            select(OutboxEvent)
            .where(OutboxEvent.aggregate_id.in_([job.id for job in jobs]))
            .order_by(desc(OutboxEvent.created_at))
        ).all()
        for event in events:
            outbox_map.setdefault(event.aggregate_id, event)
    result = []
    for job in jobs:
        charge = charge_map.get(job.id)
        outbox = outbox_map.get(job.id)
        result.append(AdminJobItem(
            job_id=job.id,
            status=job.status.value,
            prompt=job.prompt,
            revised_prompt=job.revised_prompt,
            model=job.model,
            size=job.size or "auto",
            aspect_ratio=job.aspect_ratio or "auto",
            username=user_map.get(job.user_id),
            error_message=job.error_message,
            provider_job_meta=job.provider_job_meta,
            image_url=(
                job_media_url(job_id=job.id, user_id=job.user_id)
                if original_available(job)
                else None
            ),
            media_state=job.media_state.value,
            media_expires_at=timestamp(job.media_expires_at),
            reference_image_filename=job.reference_image_filename,
            model_label=job.model_label_snapshot,
            provider_name=job.provider_name_snapshot,
            credit_cost=charge.amount if charge else job.credit_cost_snapshot,
            billing_status=charge.status.value if charge else "not_charged",
            refunded_at=charge.refunded_at.isoformat() if charge and charge.refunded_at else None,
            execution_claimed=bool(job.execution_token),
            lease_expires_at=job.lease_expires_at.isoformat() if job.lease_expires_at else None,
            outbox_status=outbox.status.value if outbox else None,
            outbox_attempts=outbox.attempts if outbox else 0,
            outbox_published_at=outbox.published_at.isoformat() if outbox and outbox.published_at else None,
            outbox_last_error=outbox.last_error if outbox else None,
            created_at=job.created_at.isoformat() if job.created_at else "",
            started_at=job.started_at.isoformat() if job.started_at else None,
            finished_at=job.finished_at.isoformat() if job.finished_at else None,
        ))
    return AdminJobPage(items=result, total=total, page=page, page_size=page_size)


def _mark_job_deleted(db: Session, job: GenerationJob) -> None:
    job.deleted_at = datetime.now(timezone.utc)
    job.is_public = False
    if job.object_key and job.media_state == MediaState.AVAILABLE:
        job.media_state = MediaState.DELETE_PENDING
        enqueue_deletion(
            db,
            bucket_type="media",
            object_key=job.object_key,
            resource_type="generation_job",
            resource_id=job.id,
        )
    enqueue_job_reference_cleanup(db, job)


@admin_router.delete("/admin/jobs/{job_id}", status_code=status.HTTP_204_NO_CONTENT)
def admin_delete_job(
    job_id: str,
    db: Session = Depends(get_db),
    _: dict = Depends(require_admin),
) -> None:
    job = db.get(GenerationJob, job_id)
    if not job:
        raise HTTPException(status_code=404, detail="任务不存在。")
    if getattr(job, "status", None) in (JobStatus.QUEUED, JobStatus.PROCESSING):
        mark_generation_failed(
            db,
            job_id=job.id,
            message="管理员删除了尚未完成的任务，灵感丝线已自动退回。",
        )
        job = db.get(GenerationJob, job_id)
        if not job:
            return
    _mark_job_deleted(db, job)
    db.commit()


class BatchDeleteRequest(BaseModel):
    job_ids: list[str] = Field(max_length=200)


class BatchDeleteResponse(BaseModel):
    deleted: int
    failed: list[str]


@admin_router.post("/admin/jobs/batch-delete", response_model=BatchDeleteResponse)
def admin_batch_delete_jobs(
    body: BatchDeleteRequest,
    db: Session = Depends(get_db),
    _: dict = Depends(require_admin),
) -> BatchDeleteResponse:
    deleted = 0
    failed: list[str] = []
    for job_id in body.job_ids:
        job = db.get(GenerationJob, job_id)
        if not job:
            failed.append(job_id)
            continue
        if job.status in (JobStatus.QUEUED, JobStatus.PROCESSING):
            mark_generation_failed(
                db,
                job_id=job.id,
                message="管理员批量删除了尚未完成的任务，灵感丝线已自动退回。",
            )
            job = db.get(GenerationJob, job_id)
            if not job:
                failed.append(job_id)
                continue
        _mark_job_deleted(db, job)
        deleted += 1
    if deleted > 0:
        db.commit()
    return BatchDeleteResponse(deleted=deleted, failed=failed)


@admin_router.get("/admin/users", response_model=PageResponse[UserResponse])
def admin_list_users(
    db: Session = Depends(get_db),
    _: dict = Depends(require_admin),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=100),
    q: str | None = Query(None, max_length=200),
    group_code: str | None = Query(None, max_length=64),
) -> PageResponse[UserResponse]:
    filters = []
    if q:
        pattern = f"%{q.strip()}%"
        filters.append(or_(User.username.ilike(pattern), User.display_name.ilike(pattern), User.email.ilike(pattern)))
    if group_code:
        filters.append(User.group_code == group_code)
    total_stmt = select(func.count()).select_from(User)
    users_stmt = select(User)
    if filters:
        total_stmt = total_stmt.where(*filters)
        users_stmt = users_stmt.where(*filters)
    total = db.scalar(total_stmt) or 0
    users = db.scalars(
        users_stmt.order_by(desc(User.created_at), desc(User.id))
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return PageResponse[UserResponse](
        items=[_admin_user_response(user, db) for user in users],
        total=total,
        page=page,
        page_size=page_size,
    )


@admin_router.post("/admin/users", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
def admin_create_user(
    body: AdminCreateUserRequest,
    db: Session = Depends(get_db),
    _: dict = Depends(require_admin),
) -> UserResponse:
    existing = db.scalar(select(User).where(func.lower(User.username) == body.username))
    if existing:
        raise HTTPException(status_code=409, detail="用户名已存在。")
    normalized_email = str(body.email).strip().lower() if body.email else None
    if normalized_email and db.scalar(select(User).where(func.lower(User.email) == normalized_email)):
        raise HTTPException(status_code=409, detail="该邮箱已被使用。")
    assigned_group_code = body.group_code or default_group_code(db)
    get_assignable_group(db, assigned_group_code)
    user = User(
        username=body.username,
        email=normalized_email,
        password_hash=hash_password(body.password),
        display_name=body.display_name or body.username,
        group_code=assigned_group_code,
    )
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="用户名或邮箱已存在。") from None
    db.refresh(user)
    return _admin_user_response(user, db)


@admin_router.put("/admin/users/{user_id}", response_model=UserResponse)
def admin_update_user(
    user_id: str,
    body: AdminUpdateUserRequest,
    db: Session = Depends(get_db),
    _: dict = Depends(require_admin),
) -> UserResponse:
    user = db.scalar(select(User).where(User.id == user_id).with_for_update())
    if not user:
        raise HTTPException(status_code=404, detail="用户不存在。")
    if body.password is not None:
        user.password_hash = hash_password(body.password)
    if "email" in body.model_fields_set:
        normalized_email = str(body.email).strip().lower() if body.email else None
        if normalized_email:
            existing = db.scalar(
                select(User).where(func.lower(User.email) == normalized_email, User.id != user.id)
            )
            if existing:
                raise HTTPException(status_code=409, detail="该邮箱已被使用。")
        user.email = normalized_email
    if body.display_name is not None:
        user.display_name = body.display_name
    if body.is_public is not None:
        user.is_public = body.is_public
        if not body.is_public:
            withdraw_pending(db, user.id)
    if body.group_code is not None and body.group_code != user.group_code:
        get_assignable_group(db, body.group_code)
        user.group_code = body.group_code
    db.commit()
    db.refresh(user)
    return _admin_user_response(user, db)


@admin_router.delete("/admin/users/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
def admin_delete_user(
    user_id: str,
    db: Session = Depends(get_db),
    _: dict = Depends(require_admin),
) -> None:
    user = db.scalar(select(User).where(User.id == user_id).with_for_update().execution_options(populate_existing=True))
    if not user:
        raise HTTPException(status_code=404, detail="用户不存在。")
    from app.models.payment import RechargeOrder, CreditLot

    has_financial_history = any(
        (
            db.scalar(select(RechargeOrder.id).where(RechargeOrder.user_id == user.id).limit(1)),
            db.scalar(select(CreditLot.id).where(CreditLot.user_id == user.id).limit(1)),
            db.scalar(select(CreditTransaction.id).where(CreditTransaction.user_id == user.id).limit(1)),
            db.scalar(select(JobCharge.id).where(JobCharge.user_id == user.id).limit(1)),
            db.scalar(
                select(RedemptionCode.id)
                .where(
                    (RedemptionCode.created_by == user.id)
                    | (RedemptionCode.used_by == user.id)
                )
                .limit(1)
            ),
        )
    )
    if has_financial_history:
        raise HTTPException(status_code=409, detail="该用户已有账务记录，为保证流水完整性不能直接删除。")
    from app.api.canvas_routes import delete_owned_project
    from app.models.canvas import CanvasProject

    for project in db.scalars(select(CanvasProject).where(CanvasProject.user_id == user.id)).all():
        delete_owned_project(db, project)
    for like in db.scalars(select(GalleryLike).where(GalleryLike.user_id == user.id)).all():
        db.delete(like)
    db.delete(user)
    db.commit()


# ---- Provider schemas ----

class ProviderResponse(BaseModel):
    vision_model: str | None = None
    vision_protocol: str | None = None
    id: str
    name: str
    base_url: str
    api_key: str
    timeout_seconds: int
    default_size: str
    default_quality: str
    default_output_format: str
    default_output_compression: int
    default_background: str
    default_moderation: str


class CreateProviderRequest(BaseModel):
    name: str
    base_url: str
    api_key: str
    timeout_seconds: int = 700
    default_size: str = "auto"
    default_quality: str = "high"
    default_output_format: str = "jpeg"
    default_output_compression: int = 85
    default_background: str = "auto"
    default_moderation: str = "auto"


class UpdateProviderRequest(BaseModel):
    name: str | None = None
    base_url: str | None = None
    api_key: str | None = None
    timeout_seconds: int | None = None
    default_size: str | None = None
    default_quality: str | None = None
    default_output_format: str | None = None
    default_output_compression: int | None = None
    default_background: str | None = None
    default_moderation: str | None = None


def _provider_response(p: UpstreamProvider) -> ProviderResponse:
    settings = get_settings()
    vision = p.id == settings.vision_provider_id and bool(settings.vision_model)
    return ProviderResponse(
        vision_model=settings.vision_model if vision else None,
        vision_protocol=settings.vision_protocol if vision else None,
        id=p.id, name=p.name, base_url=p.base_url, api_key=p.api_key,
        timeout_seconds=p.timeout_seconds, default_size=p.default_size,
        default_quality=p.default_quality, default_output_format=p.default_output_format,
        default_output_compression=p.default_output_compression,
        default_background=p.default_background, default_moderation=p.default_moderation,
    )


# ---- Model schemas ----

class ModelResponse(BaseModel):
    id: str
    provider_id: str
    label: str
    enabled: bool
    supports_reference_image: bool
    max_reference_images: int = Field(default=5, ge=1)
    supported_sizes: list[str]
    sort_order: int
    credit_cost: int = 2
    credit_cost_by_size: dict[str, int] = Field(default_factory=dict)


class CreateModelRequest(BaseModel):
    id: str
    provider_id: str
    label: str
    enabled: bool = True
    supports_reference_image: bool = True
    max_reference_images: int = Field(default=5, ge=1)
    supported_sizes: list[str] = []
    sort_order: int = 0
    credit_cost: int = Field(default=2, ge=1)
    credit_cost_by_size: dict[str, int] = Field(default_factory=dict)


class UpdateModelRequest(BaseModel):
    provider_id: str | None = None
    label: str | None = None
    enabled: bool | None = None
    supports_reference_image: bool | None = None
    max_reference_images: int | None = Field(default=None, ge=1)
    supported_sizes: list[str] | None = None
    sort_order: int | None = None
    credit_cost: int | None = Field(default=None, ge=1)
    credit_cost_by_size: dict[str, int] | None = None


def _model_response(m: ModelConfig) -> ModelResponse:
    return ModelResponse(
        id=m.id, provider_id=m.provider_id, label=m.label,
        enabled=m.enabled, supports_reference_image=m.supports_reference_image,
        max_reference_images=m.max_reference_images if m.max_reference_images is not None else 5,
        supported_sizes=list(m.supported_sizes) if m.supported_sizes else [],
        sort_order=m.sort_order, credit_cost=m.credit_cost if m.credit_cost is not None else 2,
        credit_cost_by_size=normalize_credit_cost_by_size(m.credit_cost_by_size),
    )


# ---- Provider CRUD ----

@admin_router.get("/admin/providers", response_model=list[ProviderResponse])
def admin_list_providers(
    db: Session = Depends(get_db),
    _: dict = Depends(require_admin),
) -> list[ProviderResponse]:
    providers = db.scalars(select(UpstreamProvider).order_by(UpstreamProvider.created_at)).all()
    return [_provider_response(p) for p in providers]


@admin_router.post("/admin/providers", response_model=ProviderResponse, status_code=status.HTTP_201_CREATED)
def admin_create_provider(
    body: CreateProviderRequest,
    db: Session = Depends(get_db),
    _: dict = Depends(require_admin),
) -> ProviderResponse:
    provider = UpstreamProvider(
        name=body.name, base_url=body.base_url, api_key=body.api_key,
        timeout_seconds=body.timeout_seconds, default_size=body.default_size,
        default_quality=body.default_quality, default_output_format=body.default_output_format,
        default_output_compression=body.default_output_compression,
        default_background=body.default_background, default_moderation=body.default_moderation,
    )
    db.add(provider)
    db.commit()
    db.refresh(provider)
    return _provider_response(provider)


@admin_router.put("/admin/providers/{provider_id}", response_model=ProviderResponse)
def admin_update_provider(
    provider_id: str,
    body: UpdateProviderRequest,
    db: Session = Depends(get_db),
    _: dict = Depends(require_admin),
) -> ProviderResponse:
    provider = db.get(UpstreamProvider, provider_id)
    if not provider:
        raise HTTPException(status_code=404, detail="上游不存在。")
    for field in body.model_fields:
        value = getattr(body, field)
        if value is not None:
            setattr(provider, field, value)
    db.commit()
    db.refresh(provider)
    return _provider_response(provider)


@admin_router.delete("/admin/providers/{provider_id}", status_code=status.HTTP_204_NO_CONTENT)
def admin_delete_provider(
    provider_id: str,
    db: Session = Depends(get_db),
    _: dict = Depends(require_admin),
) -> None:
    provider = db.get(UpstreamProvider, provider_id)
    if not provider:
        raise HTTPException(status_code=404, detail="上游不存在。")
    if provider_id == get_settings().vision_provider_id:
        raise HTTPException(status_code=409, detail="该上游正在用于创作助手，请先迁移视觉渠道。")
    linked = db.scalar(select(ModelConfig).where(ModelConfig.provider_id == provider_id).limit(1))
    if linked:
        raise HTTPException(status_code=409, detail="该上游下还有关联的模型，请先删除或迁移模型。")
    db.delete(provider)
    db.commit()


# ---- Model CRUD ----

@admin_router.get("/admin/models", response_model=list[ModelResponse])
def admin_list_models(
    db: Session = Depends(get_db),
    _: dict = Depends(require_admin),
) -> list[ModelResponse]:
    models = db.scalars(select(ModelConfig).order_by(ModelConfig.sort_order, ModelConfig.id)).all()
    return [_model_response(m) for m in models]


@admin_router.post("/admin/models", response_model=ModelResponse, status_code=status.HTTP_201_CREATED)
def admin_create_model(
    body: CreateModelRequest,
    db: Session = Depends(get_db),
    _: dict = Depends(require_admin),
) -> ModelResponse:
    existing = db.get(ModelConfig, body.id)
    if existing:
        raise HTTPException(status_code=409, detail="模型 ID 已存在。")
    provider = db.get(UpstreamProvider, body.provider_id)
    if not provider:
        raise HTTPException(status_code=404, detail="关联的上游不存在。")
    model = ModelConfig(
        id=body.id, provider_id=body.provider_id, label=body.label,
        enabled=body.enabled, supports_reference_image=body.supports_reference_image,
        max_reference_images=body.max_reference_images,
        supported_sizes=body.supported_sizes, sort_order=body.sort_order,
        credit_cost=body.credit_cost,
        credit_cost_by_size=normalize_credit_cost_by_size(body.credit_cost_by_size),
    )
    db.add(model)
    db.commit()
    db.refresh(model)
    return _model_response(model)


@admin_router.put("/admin/models/{model_id:path}", response_model=ModelResponse)
def admin_update_model(
    model_id: str,
    body: UpdateModelRequest,
    db: Session = Depends(get_db),
    _: dict = Depends(require_admin),
) -> ModelResponse:
    model = db.get(ModelConfig, model_id)
    if not model:
        raise HTTPException(status_code=404, detail="模型不存在。")
    if body.provider_id is not None:
        provider = db.get(UpstreamProvider, body.provider_id)
        if not provider:
            raise HTTPException(status_code=404, detail="关联的上游不存在。")
    for field in type(body).model_fields:
        value = getattr(body, field)
        if value is not None:
            if field == "credit_cost_by_size":
                value = normalize_credit_cost_by_size(value)
            setattr(model, field, value)
    db.commit()
    db.refresh(model)
    return _model_response(model)


@admin_router.delete("/admin/models/{model_id:path}", status_code=status.HTTP_204_NO_CONTENT)
def admin_delete_model(
    model_id: str,
    db: Session = Depends(get_db),
    _: dict = Depends(require_admin),
) -> None:
    model = db.get(ModelConfig, model_id)
    if not model:
        raise HTTPException(status_code=404, detail="模型不存在。")
    db.delete(model)
    db.commit()


# ---- Billing admin endpoints ----


class GenerateCodesRequest(BaseModel):
    count: int = Field(ge=1, le=1000, default=10)
    credits: int = Field(ge=1, default=100)
    prefix: str = Field(default="EP", max_length=8)


class CodeItem(BaseModel):
    id: str
    code: str
    credits: int
    used_by: str | None = None
    used_at: str | None = None
    created_at: str


class GenerateCodesResponse(BaseModel):
    codes: list[str]


class AdjustCreditsRequest(BaseModel):
    amount: int
    reason: str = Field(default="", max_length=256)


class AdminCreditTransactionItem(BaseModel):
    id: str
    user_id: str
    username: str | None = None
    transaction_type: str
    job_id: str | None = None
    model_label: str | None = None
    billing_status: str | None = None
    related_transaction_id: str | None = None
    amount: int
    balance_after: int
    reason: str
    created_at: str


@admin_router.post("/admin/codes/generate", response_model=GenerateCodesResponse)
def admin_generate_codes(
    body: GenerateCodesRequest,
    db: Session = Depends(get_db),
    admin: dict = Depends(require_admin),
) -> GenerateCodesResponse:
    admin_user = db.scalar(select(User).limit(1))
    if not admin_user:
        raise HTTPException(status_code=500, detail="无可用管理员用户。")
    codes = []
    for _ in range(body.count):
        code_str = f"{body.prefix}-{secrets.token_urlsafe(8).upper()[:8]}"
        code = RedemptionCode(
            code=code_str,
            credits=body.credits,
            created_by=admin_user.id,
        )
        db.add(code)
        codes.append(code_str)
    db.commit()
    return GenerateCodesResponse(codes=codes)


@admin_router.get("/admin/codes", response_model=PageResponse[CodeItem])
def admin_list_codes(
    status_filter: str = Query("all", pattern="^(all|unused|used)$"),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=100),
    db: Session = Depends(get_db),
    _: dict = Depends(require_admin),
) -> PageResponse[CodeItem]:
    stmt = select(RedemptionCode)
    count_stmt = select(func.count()).select_from(RedemptionCode)
    if status_filter == "unused":
        stmt = stmt.where(RedemptionCode.used_by.is_(None))
        count_stmt = count_stmt.where(RedemptionCode.used_by.is_(None))
    elif status_filter == "used":
        stmt = stmt.where(RedemptionCode.used_by.is_not(None))
        count_stmt = count_stmt.where(RedemptionCode.used_by.is_not(None))
    total = db.scalar(count_stmt) or 0
    codes = db.scalars(
        stmt.order_by(desc(RedemptionCode.created_at), desc(RedemptionCode.id))
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return PageResponse[CodeItem](
        items=[
            CodeItem(
                id=c.id,
                code=c.code,
                credits=c.credits,
                used_by=c.used_by,
                used_at=c.used_at.isoformat() if c.used_at else None,
                created_at=c.created_at.isoformat() if c.created_at else "",
            )
            for c in codes
        ],
        total=total,
        page=page,
        page_size=page_size,
    )


@admin_router.post("/admin/users/{user_id}/credits")
def admin_adjust_credits(
    user_id: str,
    body: AdjustCreditsRequest,
    db: Session = Depends(get_db),
    _: dict = Depends(require_admin),
) -> dict:
    try:
        applied_amount, balance = adjust_user_credits(
            db,
            user_id=user_id,
            requested_amount=body.amount,
            reason=body.reason or "admin:adjust",
        )
    except LookupError:
        raise HTTPException(status_code=404, detail="用户不存在。")
    db.commit()
    return {"credits": balance, "requested_amount": body.amount, "applied_amount": applied_amount}


@admin_router.get("/admin/transactions", response_model=PageResponse[AdminCreditTransactionItem])
def admin_list_transactions(
    user_id: str | None = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
    _: dict = Depends(require_admin),
) -> PageResponse[AdminCreditTransactionItem]:
    stmt = select(CreditTransaction).order_by(desc(CreditTransaction.created_at), desc(CreditTransaction.id))
    count_stmt = select(func.count()).select_from(CreditTransaction)
    if user_id:
        stmt = stmt.where(CreditTransaction.user_id == user_id)
        count_stmt = count_stmt.where(CreditTransaction.user_id == user_id)
    total = db.scalar(count_stmt) or 0
    offset = (page - 1) * page_size
    stmt = stmt.offset(offset).limit(page_size)
    txns = db.scalars(stmt).all()

    user_ids = list({t.user_id for t in txns})
    users = db.scalars(select(User).where(User.id.in_(user_ids))).all() if user_ids else []
    username_map = {u.id: u.username for u in users}
    job_ids = [transaction.job_id for transaction in txns if transaction.job_id]
    charge_map = {
        charge.job_id: charge
        for charge in db.scalars(select(JobCharge).where(JobCharge.job_id.in_(job_ids))).all()
    } if job_ids else {}

    return PageResponse[AdminCreditTransactionItem](
        items=[
            AdminCreditTransactionItem(
                id=t.id,
                user_id=t.user_id,
                username=username_map.get(t.user_id),
                transaction_type=t.transaction_type.value,
                job_id=t.job_id,
                model_label=charge_map[t.job_id].model_label if t.job_id in charge_map else (t.details or {}).get("model_label"),
                billing_status=charge_map[t.job_id].status.value if t.job_id in charge_map else None,
                related_transaction_id=t.related_transaction_id,
                amount=t.amount,
                balance_after=t.balance_after,
                reason=t.reason,
                created_at=t.created_at.isoformat() if t.created_at else "",
            )
            for t in txns
        ],
        total=total,
        page=page,
        page_size=page_size,
    )


# ---- Inspiration admin endpoints ----

@admin_router.get("/admin/inspirations", response_model=PageResponse[AdminInspirationItem])
def admin_list_inspirations(
    db: Session = Depends(get_db),
    _: dict = Depends(require_admin),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=100),
    source: str | None = Query(None),
) -> PageResponse[AdminInspirationItem]:
    stmt = (
        select(Inspiration)
        .where(Inspiration.deleted_at.is_(None), Inspiration.media_state == MediaState.AVAILABLE)
        .order_by(desc(Inspiration.created_at), desc(Inspiration.id))
    )
    if source:
        stmt = stmt.where(Inspiration.source == source)
    total = db.scalar(select(func.count()).select_from(stmt.order_by(None).subquery())) or 0
    items = db.scalars(stmt.offset((page - 1) * page_size).limit(page_size)).all()
    return PageResponse[AdminInspirationItem](
        items=[AdminInspirationItem(
            id=item.id,
            title=item.title,
            description=item.description,
            prompt=item.prompt,
            image_url=f"/api/v1/inspirations/{item.id}/file" if item.image_object_key else item.image_url,
            thumbnail_url=f"/api/v1/artworks/inspiration/{item.id}/file?variant=thumbnail&v={item.thumbnail_hash}" if item.thumbnail_key else None,
            image_object_key=item.image_object_key,
            external_id=item.external_id,
            source=item.source,
            source_url=item.source_url,
            author_name=item.author_name,
            author_url=item.author_url,
            language=item.language or "zh",
            categories=item.categories if isinstance(item.categories, list) else None,
            is_featured=item.is_featured or False,
            like_count=item.like_count or 0,
            created_at=item.created_at,
            updated_at=item.updated_at,
        )
        for item in items],
        total=total,
        page=page,
        page_size=page_size,
    )


@admin_router.post("/admin/inspirations", response_model=CreateInspirationResponse, status_code=status.HTTP_201_CREATED)
async def admin_create_inspiration(
    request: Request,
    db: Session = Depends(get_db),
    _: dict = Depends(require_admin),
) -> CreateInspirationResponse:
    form = await request.form()

    title = form.get("title", "")
    description = form.get("description") or None
    prompt = form.get("prompt", "")
    external_id = form.get("external_id") or None
    source = form.get("source", "")
    source_url = form.get("source_url") or None
    author_name = form.get("author_name") or None
    author_url = form.get("author_url") or None
    language = form.get("language") or "zh"
    is_featured = form.get("is_featured", "").lower() in ("true", "1", "yes") if form.get("is_featured") else False

    # Parse categories from JSON string if present
    categories_raw = form.get("categories")
    categories = None
    if categories_raw:
        import json
        try:
            categories = json.loads(str(categories_raw))
        except (json.JSONDecodeError, TypeError):
            pass

    if not title or not prompt or not source:
        raise HTTPException(status_code=422, detail="title, prompt, source 为必填项。")

    # Dedup check
    if external_id:
        existing = db.scalar(
            select(Inspiration).where(
                Inspiration.source == source,
                Inspiration.external_id == external_id,
            )
        )
        if existing:
            raise HTTPException(status_code=409, detail="该灵感条目已存在（source + external_id 重复）。")

    import uuid
    inspiration_id = str(uuid.uuid4())
    image_url = ""
    image_object_key = None

    # Handle image upload
    upload = form.get("image")
    if hasattr(upload, "read"):
        image_bytes = await upload.read()
        if image_bytes:
            content_type = getattr(upload, "content_type", "image/jpeg") or "image/jpeg"
            try:
                validated_image = validate_reference_image(
                    filename=getattr(upload, "filename", None),
                    content_type=content_type,
                    image_bytes=image_bytes,
                )
            except ReferenceImageValidationError as exc:
                raise HTTPException(status_code=422, detail=str(exc)) from exc
            image_bytes = validated_image.image_bytes
            content_type = validated_image.content_type
            try:
                stored = MinioStorageService().upload_inspiration_image(
                    image_id=inspiration_id,
                    image_bytes=image_bytes,
                    content_type=content_type,
                )
                image_url = stored.public_url
                image_object_key = stored.object_key
            except Exception as exc:
                logger.warning("Failed to upload inspiration image: %s", exc)
                raise HTTPException(status_code=503, detail="图片上传失败。") from exc

    if not image_url:
        raise HTTPException(status_code=422, detail="永久社区内容必须上传图片文件。")

    inspiration = Inspiration(
        id=inspiration_id,
        title=title,
        description=description,
        prompt=prompt,
        image_url=image_url,
        image_object_key=image_object_key,
        external_id=external_id,
        source=source,
        source_url=source_url,
        author_name=author_name,
        author_url=author_url,
        language=language,
        categories=categories,
        is_featured=is_featured,
        media_state=MediaState.AVAILABLE,
        media_size_bytes=len(image_bytes),
        media_content_type=content_type,
    )
    db.add(inspiration)
    try:
        db.commit()
    except Exception:
        db.rollback()
        try:
            MinioStorageService().delete_object(image_object_key)
        except StorageError:
            try:
                enqueue_deletion(
                    db,
                    bucket_type="media",
                    object_key=image_object_key,
                    resource_type="orphan_inspiration_upload",
                    resource_id=inspiration_id,
                )
                db.commit()
            except Exception:
                db.rollback()
                logger.exception("Failed to track orphaned imported object %s", image_object_key)
        raise
    db.refresh(inspiration)

    return CreateInspirationResponse(id=inspiration.id, image_url=inspiration.image_url)


@admin_router.post("/admin/inspirations/batch", response_model=BatchCreateInspirationsResponse)
def admin_batch_create_inspirations(
    body: BatchCreateInspirationsRequest,
    db: Session = Depends(get_db),
    _: dict = Depends(require_admin),
) -> BatchCreateInspirationsResponse:
    raise HTTPException(
        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        detail="永久社区内容不再接受仅外链批量导入，请逐项上传图片或先运行外链迁移工具。",
    )


@admin_router.delete("/admin/inspirations/{inspiration_id}", status_code=status.HTTP_204_NO_CONTENT)
def admin_delete_inspiration(
    inspiration_id: str,
    db: Session = Depends(get_db),
    _: dict = Depends(require_admin),
) -> None:
    inspiration = db.get(Inspiration, inspiration_id)
    if not inspiration:
        raise HTTPException(status_code=404, detail="灵感不存在。")
    if inspiration.deleted_at is not None:
        return
    inspiration.deleted_at = datetime.now(timezone.utc)
    if inspiration.image_object_key:
        inspiration.media_state = MediaState.DELETE_PENDING
        enqueue_deletion(
            db,
            bucket_type="media",
            object_key=inspiration.image_object_key,
            resource_type="inspiration",
            resource_id=inspiration.id,
        )
    else:
        inspiration.media_state = MediaState.DELETED
    db.commit()
