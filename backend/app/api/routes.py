from __future__ import annotations

import hashlib
import json
import logging
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Annotated
from uuid import uuid4

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response, status
from pydantic import ValidationError
from redis import Redis
from sqlalchemy import desc, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from starlette.datastructures import UploadFile as StarletteUploadFile

from app.core.auth import get_current_user_optional, require_current_user
from app.core.config import Settings, get_settings
from app.db.session import get_db
from app.models.gallery_like import GalleryLike
from app.models.artwork import Favorite
from app.models.generation_job import GenerationJob, JobStatus
from app.models.job_charge import JobCharge
from app.models.media import MediaState
from app.models.model_config import ModelConfig
from app.models.outbox_event import OutboxEvent
from app.models.reference_image import ReferenceImage
from app.models.upstream_provider import UpstreamProvider
from app.models.user import User
from app.schemas.job import (
    CreateJobRequest,
    CreateJobResponse,
    GalleryItem,
    GalleryPageResponse,
    HealthResponse,
    JobDetailResponse,
    PublicGenerationStatsResponse,
    PublicMetaResponse,
    TogglePublicRequest,
)
from app.schemas.user_group import UserGroupPolicyResponse
from app.services.model_service import (
    apply_public_model_size_capabilities,
    has_configured_size_route_for_model,
    load_models_from_db,
)
from app.services.billing import InsufficientCreditsError, reserve_job_credits
from app.services.group_policy import (
    STANDARD_POLICY,
    UserGroupPolicy,
    calculate_effective_credit_cost,
    get_default_group,
    policy_from_group,
    resolve_user_policy,
)
from app.services.model_pricing import (
    base_credit_cost_for_size,
    effective_credit_cost_map,
    normalize_credit_cost_by_size,
    size_pricing_tier,
)
from app.services.job_lifecycle import mark_generation_failed
from app.services.nano_banana import is_nano_banana_3
from app.services.media_lifecycle import enqueue_deletion
from app.api.media_routes import job_media_url
from app.services.health import collect_core_health
from app.services.rate_limit import GenerationRateLimiter
from app.services.reference_images import ReferenceImagePayload, ReferenceImageValidationError, validate_reference_image
from app.services.redis_client import get_redis
from app.services.release_updates import ReleaseLookupError, fetch_latest_release
from app.services.storage import MinioStorageService, StorageError
from app.services.artworks import resolve_asset, media_url, timestamp, available_job_clause, artwork_items


logger = logging.getLogger(__name__)
router = APIRouter()
LIVE_JOB_STATUSES = (JobStatus.QUEUED, JobStatus.PROCESSING)
IDEMPOTENCY_KEY_PATTERN = re.compile(r"^[A-Za-z0-9._:-]{1,128}$")


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _is_expired(value: datetime | None, *, now: datetime | None = None) -> bool:
    if value is None:
        return False
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value <= (now or utcnow())


def _job_has_available_media(job: GenerationJob, *, now: datetime | None = None) -> bool:
    return bool(
        job.status == JobStatus.SUCCEEDED
        and job.deleted_at is None
        and job.media_state == MediaState.AVAILABLE
        and job.object_key
        and not _is_expired(job.media_expires_at, now=now)
    )


def _job_is_publicly_visible(job: GenerationJob, owner: User | None) -> bool:
    return bool(_job_has_available_media(job) and job.is_public and (owner is None or owner.is_public))


def _job_image_url(job: GenerationJob, viewer_user_id: str | None) -> str | None:
    if not _job_has_available_media(job):
        return None
    capability_subject = None if job.is_public else viewer_user_id
    if capability_subject is None and not job.is_public:
        return None
    return job_media_url(job_id=job.id, user_id=capability_subject)


def _cleanup_or_track_reference(db: Session, object_key: str, *, resource_id: str) -> None:
    try:
        MinioStorageService().delete_reference_image(object_key)
    except StorageError:
        db.rollback()
        enqueue_deletion(
            db,
            bucket_type="reference",
            object_key=object_key,
            resource_type="orphan_job_reference",
            resource_id=resource_id,
        )
        db.commit()


def _load_models(db: Session, settings: Settings) -> list[dict[str, str | bool | int | list[str]]]:
    try:
        return load_models_from_db(db)
    except Exception:
        logger.exception("Failed to load model configs from database; falling back to settings.")
    return apply_public_model_size_capabilities(settings.public_models, settings)


def _models_for_policy(
    models: list[dict[str, str | bool | int | list[str]]],
    policy: UserGroupPolicy,
) -> list[dict[str, str | bool | int | list[str]]]:
    personalized: list[dict[str, str | bool | int | list[str]]] = []
    for item in models:
        model = dict(item)
        raw_base_cost = model.get("credit_cost", 2)
        base_cost = raw_base_cost if isinstance(raw_base_cost, int) and raw_base_cost >= 0 else 2
        model["base_credit_cost"] = base_cost
        model["credit_cost"] = calculate_effective_credit_cost(
            base_cost,
            policy.billing_multiplier_bps,
        )
        base_map = model.get("credit_cost_by_size", {})
        base_map = normalize_credit_cost_by_size(base_map)
        model["base_credit_cost_by_size"] = dict(base_map)
        model["credit_cost_by_size"] = effective_credit_cost_map(
            {"credit_cost_by_size": base_map},
            policy.billing_multiplier_bps,
            calculate_effective_credit_cost,
        )
        personalized.append(model)
    return personalized


def _policy_response(policy: UserGroupPolicy) -> UserGroupPolicyResponse:
    return UserGroupPolicyResponse(
        code=policy.code,
        name=policy.name,
        billing_multiplier_bps=policy.billing_multiplier_bps,
        generated_retention_hours=policy.generated_retention_hours,
        reference_retention_hours=policy.reference_retention_hours,
        max_reference_images=policy.max_reference_images,
    )


@dataclass(slots=True)
class ParsedCreateJobPayload:
    request: CreateJobRequest
    reference_image: ReferenceImagePayload | None = None


@router.get("/meta/public", response_model=PublicMetaResponse)
def get_public_meta(
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    current_user: User | None = Depends(get_current_user_optional),
) -> PublicMetaResponse:
    if current_user:
        _, policy = resolve_user_policy(db, current_user)
    else:
        default_group = get_default_group(db)
        policy = policy_from_group(default_group) if default_group else STANDARD_POLICY
    return PublicMetaResponse(
        site_name=settings.site_name,
        registration_enabled=settings.registration_enabled,
        email_delivery_enabled=settings.smtp_configured,
        vision_enabled=bool(settings.vision_provider_id and settings.vision_model),
        prompt_max_length=settings.prompt_max_length,
        polling_interval_ms=settings.polling_interval_ms,
        example_prompts=settings.example_prompts,
        models=_models_for_policy(_load_models(db, settings), policy),
        viewer_group=_policy_response(policy),
    )


@router.get("/stats/public", response_model=PublicGenerationStatsResponse)
def get_public_generation_stats(
    response: Response,
    db: Session = Depends(get_db),
) -> PublicGenerationStatsResponse:
    # Count successful deliveries across all users, including deleted/expired media.
    # A batch creates one job per image, so each succeeded job contributes one image.
    day_start = utcnow().astimezone(timezone(timedelta(hours=8))).replace(
        hour=0, minute=0, second=0, microsecond=0,
    ).astimezone(timezone.utc)
    today_images, total_images = db.execute(
        select(
            func.count().filter(
                GenerationJob.finished_at >= day_start,
                GenerationJob.finished_at < day_start + timedelta(days=1),
            ),
            func.count(),
        )
        .select_from(GenerationJob)
        .where(GenerationJob.status == JobStatus.SUCCEEDED)
    ).one()
    response.headers["Cache-Control"] = "public, max-age=30"
    return PublicGenerationStatsResponse(today_images=today_images, total_images=total_images)


@router.get("/meta/releases/latest")
def get_latest_release(
    response: Response,
    redis_client: Redis = Depends(get_redis),
    settings: Settings = Depends(get_settings),
) -> dict[str, object]:
    try:
        result = fetch_latest_release(redis_client, settings)
    except ReleaseLookupError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="暂时无法获取版本信息。",
        ) from exc
    response.headers["Cache-Control"] = "public, max-age=300, stale-if-error=3600"
    response.headers["X-Release-Cache"] = result.cache_state
    return result.payload


@router.post("/jobs", response_model=CreateJobResponse, status_code=status.HTTP_202_ACCEPTED)
async def create_job(
    request: Request,
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
    db: Session = Depends(get_db),
    redis_client: Redis = Depends(get_redis),
    settings: Settings = Depends(get_settings),
    current_user: User = Depends(require_current_user),
) -> CreateJobResponse:
    parsed_payload = await _parse_create_job_payload(request)
    return create_generation_job(parsed_payload, idempotency_key, db, redis_client, settings, current_user)


def create_generation_job(
    parsed_payload: ParsedCreateJobPayload,
    idempotency_key: str | None,
    db: Session,
    redis_client: Redis,
    settings: Settings,
    current_user: User,
    *,
    agent_context: tuple[str, str, str, int] | None = None,
) -> CreateJobResponse:
    # Browser and MCP submissions share one job, charge and outbox transaction.
    agent_grant = None
    if agent_context:
        from app.services.agent_auth import grant_for_update
        agent_grant, current_user = grant_for_update(db, agent_context[0], user_id=current_user.id)
    payload = parsed_payload.request
    prompt = payload.prompt.strip()
    if idempotency_key is not None and not IDEMPOTENCY_KEY_PATTERN.fullmatch(idempotency_key):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Idempotency-Key 只能包含字母、数字、点、下划线、冒号或连字符，且最长 128 字符。",
        )
    effective_idempotency_key = idempotency_key or str(uuid4())
    request_fingerprint = _job_request_fingerprint(parsed_payload, prompt)

    if idempotency_key is not None:
        existing_job = db.scalar(
            select(GenerationJob).where(
                GenerationJob.user_id == current_user.id,
                GenerationJob.idempotency_key == effective_idempotency_key,
            )
        )
        if existing_job:
            if existing_job.request_fingerprint != request_fingerprint:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="该 Idempotency-Key 已用于不同的生成参数。",
                )
            return _build_create_job_response(
                db=db,
                job=existing_job,
                balance=db.scalar(select(User.credits).where(User.id == current_user.id)) or 0,
                settings=settings,
            )

    if not prompt:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="提示词不能为空。")
    if len(prompt) > settings.prompt_max_length:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"提示词不能超过 {settings.prompt_max_length} 个字符。",
        )

    enabled_models = {item["id"]: item for item in _load_models(db, settings) if item["enabled"]}
    model_config = enabled_models.get(payload.model)
    if not model_config:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="当前模型不可用。")
    if (parsed_payload.reference_image or payload.ordered_reference_ids) and not model_config.get("supports_reference_image", True):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="当前模型不支持参考图，请切换到支持参考图的模型。",
        )
    supported_sizes = model_config.get("supported_sizes", [])
    if isinstance(supported_sizes, list) and supported_sizes and payload.size not in supported_sizes:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="当前模型不支持该尺寸，请切换尺寸或模型。",
        )
    needs_4k_route = size_pricing_tier(payload.size) == "4k" and not is_nano_banana_3(payload.model)
    if needs_4k_route and not has_configured_size_route_for_model(
        payload.model, "4k", size=payload.size, settings=settings,
    ):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="当前模型尚未配置 4K 专用渠道，请选择 1K 或 2K 尺寸。",
        )

    reference_ids = payload.ordered_reference_ids
    reference_count = len(reference_ids) + int(parsed_payload.reference_image is not None)
    if reference_count > int(model_config.get("max_reference_images", 5)):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"当前模型单次最多支持 {model_config.get('max_reference_images', 5)} 张参考图。",
        )
    current_user, group_policy = resolve_user_policy(db, current_user, lock_user=True)
    staged_reference_images = []
    if (parsed_payload.reference_image or payload.ordered_reference_ids) and group_policy.max_reference_images == 0:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="当前用户组未开放参考图功能。",
        )
    for reference_id in reference_ids:
        staged_reference_image = db.scalar(
            select(ReferenceImage).where(
                ReferenceImage.id == reference_id,
                ReferenceImage.user_id == current_user.id,
                ReferenceImage.media_state == MediaState.AVAILABLE,
                or_(
                    ReferenceImage.media_expires_at.is_(None),
                    ReferenceImage.media_expires_at > utcnow(),
                ),
            ).with_for_update()
        )
        if not staged_reference_image:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="参考图不存在或已删除。",
            )
        staged_reference_images.append(staged_reference_image)

    base_credit_cost = base_credit_cost_for_size(model_config, payload.size)
    credit_cost = calculate_effective_credit_cost(
        base_credit_cost,
        group_policy.billing_multiplier_bps,
    )
    if agent_grant is not None:
        from app.services.agent_auth import check_budget
        check_budget(db, agent_grant, credit_cost, agent_context[3])
    model_row = db.get(ModelConfig, payload.model)
    provider_row = db.get(UpstreamProvider, model_row.provider_id) if model_row else None

    job = GenerationJob(
        prompt=prompt,
        model=payload.model,
        size=payload.size,
        quality=payload.quality,
        aspect_ratio=payload.aspect_ratio or "auto",
        status=JobStatus.QUEUED,
        user_id=current_user.id,
        model_label_snapshot=str(model_config.get("label") or payload.model),
        provider_id_snapshot=provider_row.id if provider_row else None,
        provider_name_snapshot=provider_row.name if provider_row else None,
        credit_cost_snapshot=credit_cost,
        group_code_snapshot=group_policy.code,
        group_name_snapshot=group_policy.name,
        base_credit_cost_snapshot=base_credit_cost,
        billing_multiplier_bps_snapshot=group_policy.billing_multiplier_bps,
        generated_retention_hours_snapshot=group_policy.generated_retention_hours,
        idempotency_key=effective_idempotency_key,
        request_fingerprint=request_fingerprint,
    )
    db.add(job)
    copied_reference_keys: list[str] = []
    try:
        # Flush the idempotency row before any side effects. Concurrent replays
        # block on the unique key and never consume rate-limit quota or copy an
        # object twice.
        db.flush()
        limiter = GenerationRateLimiter(
            redis_client=redis_client,
            limit=settings.generation_abuse_burst_limit,
            window_seconds=1,
            namespace="generation_abuse",
        )
        rate_limit_result = limiter.check(f"user:{current_user.id}")
        if not rate_limit_result.allowed:
            db.rollback()
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="检测到短时间内大量生成请求，请稍后重试。",
                headers={"Retry-After": "1"},
            )
        if parsed_payload.reference_image:
            try:
                copied_reference_key = MinioStorageService().upload_reference_image(
                    job_id=job.id,
                    image_bytes=parsed_payload.reference_image.image_bytes,
                    content_type=parsed_payload.reference_image.content_type,
                    filename=parsed_payload.reference_image.filename,
                )
            except StorageError:
                db.rollback()
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail="参考图保存失败，请稍后重试。",
                ) from None
            copied_reference_keys.append(copied_reference_key)
            job.reference_image_key = copied_reference_key
            job.reference_image_content_type = parsed_payload.reference_image.content_type
            job.reference_image_filename = parsed_payload.reference_image.filename
        elif staged_reference_images:
            references = []
            for index, staged_reference_image in enumerate(staged_reference_images):
                try:
                    # Separate object paths preserve even identical filenames and order.
                    copy_job_id = job.id if len(staged_reference_images) == 1 else f"{job.id}/{index + 1}"
                    copied_reference_key = MinioStorageService().copy_reference_image_to_job(
                        staged_reference_image.object_key,
                        job_id=copy_job_id,
                        filename=staged_reference_image.filename,
                        content_type=staged_reference_image.content_type,
                    )
                except StorageError:
                    raise HTTPException(
                        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                        detail="参考图保存失败，请稍后重试。",
                    ) from None
                copied_reference_keys.append(copied_reference_key)
                references.append({
                    "object_key": copied_reference_key,
                    "content_type": staged_reference_image.content_type,
                    "filename": staged_reference_image.filename,
                })
                staged_reference_image.used_count = (staged_reference_image.used_count or 0) + 1
                staged_reference_image.last_used_at = utcnow()
            job.reference_images = references
            # Keep legacy single-image metadata readable for existing admin views.
            job.reference_image_key = references[0]["object_key"]
            job.reference_image_content_type = references[0]["content_type"]
            job.reference_image_filename = references[0]["filename"]
        _, balance_after = reserve_job_credits(
            db,
            job=job,
            user_id=current_user.id,
            amount=credit_cost,
            model_label=job.model_label_snapshot or job.model,
            provider_name=job.provider_name_snapshot,
            group_code=group_policy.code,
            group_name=group_policy.name,
            base_credit_cost=base_credit_cost,
            billing_multiplier_bps=group_policy.billing_multiplier_bps,
        )
        if agent_context:
            from app.models.agent import AgentUsage
            db.add(AgentUsage(job_id=job.id, grant_id=agent_context[0], request_key=agent_context[1],
                              request_digest=agent_context[2], created_at=utcnow()))
        db.add(
            OutboxEvent(
                event_type="generation.job.created",
                aggregate_id=job.id,
                payload={"job_id": job.id},
            )
        )
        db.commit()
    except IntegrityError:
        db.rollback()
        for copied_reference_key in copied_reference_keys:
            _cleanup_or_track_reference(db, copied_reference_key, resource_id=job.id)
        existing_job = db.scalar(
            select(GenerationJob).where(
                GenerationJob.user_id == current_user.id,
                GenerationJob.idempotency_key == effective_idempotency_key,
            )
        )
        if existing_job and existing_job.request_fingerprint == request_fingerprint:
            return _build_create_job_response(
                db=db,
                job=existing_job,
                balance=db.scalar(select(User.credits).where(User.id == current_user.id)) or 0,
                settings=settings,
            )
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="该请求已被其他操作占用。") from None
    except InsufficientCreditsError as exc:
        db.rollback()
        for copied_reference_key in copied_reference_keys:
            _cleanup_or_track_reference(db, copied_reference_key, resource_id=job.id)
        raise HTTPException(
            status_code=status.HTTP_402_PAYMENT_REQUIRED,
            detail={
                "message": "灵感丝线不足，请前往个人中心兑换。",
                "required": exc.required,
                "balance": exc.balance,
            },
        ) from None
    except HTTPException:
        db.rollback()
        for copied_reference_key in copied_reference_keys:
            _cleanup_or_track_reference(db, copied_reference_key, resource_id=job.id)
        raise
    except Exception:
        db.rollback()
        for copied_reference_key in copied_reference_keys:
            _cleanup_or_track_reference(db, copied_reference_key, resource_id=job.id)
        raise

    return _build_create_job_response(
        db=db,
        job=job,
        balance=balance_after,
        settings=settings,
    )


def _job_request_fingerprint(parsed_payload: ParsedCreateJobPayload, prompt: str) -> str:
    payload = parsed_payload.request
    reference_ids = payload.ordered_reference_ids
    reference_value = reference_ids if len(reference_ids) > 1 else (reference_ids[0] if reference_ids else None)
    if parsed_payload.reference_image:
        reference_value = hashlib.sha256(parsed_payload.reference_image.image_bytes).hexdigest()
    canonical_data = {
            "prompt": prompt,
            "model": payload.model,
            "size": payload.size,
            "aspect_ratio": payload.aspect_ratio or "auto",
            "reference": reference_value,
    }
    if payload.quality is not None:
        canonical_data["quality"] = payload.quality
    canonical = json.dumps(
        canonical_data,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _build_create_job_response(
    *,
    db: Session,
    job: GenerationJob,
    balance: int,
    settings: Settings,
) -> CreateJobResponse:
    charge = db.scalar(select(JobCharge).where(JobCharge.job_id == job.id))
    return CreateJobResponse(
        job_id=job.id,
        status=job.status.value,
        poll_url=f"{settings.api_v1_prefix}/jobs/{job.id}",
        credit_cost=charge.amount if charge else job.credit_cost_snapshot,
        base_credit_cost=job.base_credit_cost_snapshot,
        billing_multiplier_bps=job.billing_multiplier_bps_snapshot,
        group_code=job.group_code_snapshot,
        group_name=job.group_name_snapshot,
        balance_after=balance,
        billing_status=charge.status.value if charge else "not_charged",
    )


async def _parse_create_job_payload(request: Request) -> ParsedCreateJobPayload:
    content_type = request.headers.get("content-type", "")
    if content_type.startswith("multipart/form-data"):
        form = await request.form()
        raw_payload = {
            "prompt": form.get("prompt"),
            "model": form.get("model"),
            "size": form.get("size") or None,
            "quality": form.get("quality") or None,
            "aspect_ratio": form.get("aspect_ratio") or "auto",
        }
        try:
            payload = CreateJobRequest.model_validate(raw_payload)
        except ValidationError as exc:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=exc.errors(include_context=False)) from exc

        if len(form.getlist("reference_image")) > 1:
            raise HTTPException(status_code=422, detail="多张参考图请先预上传，再通过 reference_image_ids 提交。")
        upload = form.get("reference_image")
        reference_image = None
        if isinstance(upload, StarletteUploadFile):
            image_bytes = await upload.read()
            try:
                reference_image = validate_reference_image(
                    filename=upload.filename,
                    content_type=upload.content_type,
                    image_bytes=image_bytes,
                )
            except ReferenceImageValidationError as exc:
                raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)) from exc
        return ParsedCreateJobPayload(request=payload, reference_image=reference_image)

    try:
        payload = CreateJobRequest.model_validate(await request.json())
    except ValidationError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=exc.errors(include_context=False)) from exc
    return ParsedCreateJobPayload(request=payload)


@router.get("/jobs/active", response_model=list[JobDetailResponse])
def list_active_jobs(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_current_user),
) -> list[JobDetailResponse]:
    stmt = (
        select(GenerationJob)
        .where(GenerationJob.user_id == current_user.id)
        .where(GenerationJob.status.in_(LIVE_JOB_STATUSES))
        .order_by(desc(GenerationJob.created_at))
    )
    jobs = db.scalars(stmt).all()
    return [_build_job_detail_response(db, job, viewer_user_id=current_user.id) for job in jobs]


@router.get("/jobs/{job_id}", response_model=JobDetailResponse)
def get_job(
    job_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_current_user),
) -> JobDetailResponse:
    job = db.get(GenerationJob, job_id)
    if not job or job.user_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="任务不存在。")
    return _build_job_detail_response(db, job, viewer_user_id=current_user.id)


def _build_job_detail_response(
    db: Session,
    job: GenerationJob,
    *,
    viewer_user_id: str | None = None,
) -> JobDetailResponse:
    charge = db.scalar(select(JobCharge).where(JobCharge.job_id == job.id))
    asset = resolve_asset(db, 'job', job.id, viewer_user_id)
    return JobDetailResponse(
        job_id=job.id,
        status=job.status.value,
        image_url=media_url('job', job.id, asset) if asset else None,
        thumbnail_url=media_url('job', job.id, asset, 'thumbnail') if asset and asset.thumbnail_key else None,
        retention_kind='permanent' if asset and asset is not job else 'temporary',
        prompt=job.prompt,
        revised_prompt=job.revised_prompt,
        model=job.model,
        model_label=job.model_label_snapshot,
        provider_name=job.provider_name_snapshot,
        size=job.size,
        quality=job.quality,
        aspect_ratio=job.aspect_ratio,
        error_message=job.error_message,
        credit_cost=charge.amount if charge else job.credit_cost_snapshot,
        base_credit_cost=job.base_credit_cost_snapshot,
        billing_multiplier_bps=job.billing_multiplier_bps_snapshot,
        group_code=job.group_code_snapshot,
        group_name=job.group_name_snapshot,
        billing_status=charge.status.value if charge else "not_charged",
        refunded_at=charge.refunded_at if charge else None,
        created_at=job.created_at,
        finished_at=job.finished_at,
        media_state='available' if asset else job.media_state.value,
        media_expires_at=timestamp(job.media_expires_at) if asset is job or not asset else None,
    )


@router.delete("/jobs/{job_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_job(
    job_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_current_user),
) -> None:
    job = db.get(GenerationJob, job_id)
    if not job or job.user_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="任务不存在。")
    if job.status in LIVE_JOB_STATUSES:
        mark_generation_failed(
            db,
            job_id=job.id,
            message="用户删除了尚未完成的任务，灵感丝线已自动退回。",
        )
        job = db.get(GenerationJob, job_id)
        if not job:
            return
    job.deleted_at = utcnow()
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
    db.commit()


@router.put("/jobs/{job_id}/public")
def toggle_job_public(
    job_id: str,
    body: TogglePublicRequest = TogglePublicRequest(),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_current_user),
) -> dict[str, bool]:
    job = db.get(GenerationJob, job_id)
    if not job or job.user_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="任务不存在。")
    if not job.is_public:
        if not resolve_asset(db, 'job', job_id, current_user.id):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="只能公开仍在保留期内的已完成作品。",
            )
        # Publishing: accept tags and prompt visibility setting
        job.is_public = True
        job.tags = body.tags
        job.is_prompt_public = body.is_prompt_public
    else:
        # Unpublishing: just toggle off, clear tags
        job.is_public = False
    db.commit()
    return {"is_public": job.is_public}


@router.get("/tags/popular")
def get_popular_tags(
    db: Session = Depends(get_db),
    limit: int = Query(20, ge=1, le=50),
) -> list[str]:
    jobs = db.scalars(
        select(GenerationJob.tags)
        .outerjoin(User, GenerationJob.user_id == User.id)
        .where(GenerationJob.is_public.is_(True))
        .where(or_(GenerationJob.user_id.is_(None), User.is_public.is_(True)))
        .where(GenerationJob.deleted_at.is_(None))
        .where(GenerationJob.media_state == MediaState.AVAILABLE)
        .where(GenerationJob.object_key.is_not(None), GenerationJob.finished_at.is_not(None))
        .where(or_(GenerationJob.media_expires_at.is_(None), GenerationJob.media_expires_at > utcnow()))
        .where(GenerationJob.tags.isnot(None))
        .limit(1000)
    ).all()
    tag_counts: dict[str, int] = {}
    for tags in jobs:
        if not isinstance(tags, list):
            continue
        for tag in tags:
            if isinstance(tag, str) and tag.strip():
                tag_counts[tag.strip()] = tag_counts.get(tag.strip(), 0) + 1
    sorted_tags = sorted(tag_counts, key=lambda t: tag_counts[t], reverse=True)
    return sorted_tags[:limit]


@router.put("/jobs/{job_id}/favorite")
def toggle_job_favorite(
    job_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_current_user),
) -> dict[str, bool]:
    job = db.scalar(select(GenerationJob).where(GenerationJob.id == job_id).with_for_update())
    if not job or job.user_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="任务不存在。")
    favorite = db.scalar(select(Favorite).where(Favorite.user_id == current_user.id, Favorite.job_id == job_id))
    if favorite:
        db.delete(favorite)
    else:
        if not resolve_asset(db, 'job', job_id, current_user.id):
            raise HTTPException(409, '图片已过期，不能新增收藏。')
        db.add(Favorite(user_id=current_user.id, job_id=job_id))
    job.is_favorite = favorite is None
    db.commit()
    return {"is_favorite": job.is_favorite}


@router.post("/gallery/{job_id}/like")
def like_gallery_item(
    job_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_current_user),
) -> dict[str, int]:
    job = db.get(GenerationJob, job_id)
    owner = db.get(User, job.user_id) if job and job.user_id else None
    if not job or not _job_is_publicly_visible(job, owner):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="作品不存在。")
    existing = db.scalar(
        select(GalleryLike).where(
            GalleryLike.job_id == job_id, GalleryLike.user_id == current_user.id
        )
    )
    if not existing:
        db.add(GalleryLike(job_id=job_id, user_id=current_user.id))
        db.commit()
    count = _get_like_count(db, job_id)
    return {"like_count": count}


@router.delete("/gallery/{job_id}/like", status_code=status.HTTP_204_NO_CONTENT)
def unlike_gallery_item(
    job_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_current_user),
) -> None:
    job = db.get(GenerationJob, job_id)
    owner = db.get(User, job.user_id) if job and job.user_id else None
    if not job or not _job_is_publicly_visible(job, owner):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="作品不存在。")
    existing = db.scalar(
        select(GalleryLike).where(
            GalleryLike.job_id == job_id, GalleryLike.user_id == current_user.id
        )
    )
    if existing:
        db.delete(existing)
        db.commit()


@router.get("/gallery", response_model=GalleryPageResponse)
def get_gallery(
    db: Session = Depends(get_db),
    current_user: User | None = Depends(get_current_user_optional),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    q: str | None = Query(None, max_length=200),
    from_date: str | None = Query(None),
    to_date: str | None = Query(None),
) -> GalleryPageResponse:
    if not current_user:
        return GalleryPageResponse(items=[], total=0, page=page, page_size=page_size)

    base = (
        select(GenerationJob)
        .where(GenerationJob.status == JobStatus.SUCCEEDED)
        .where(GenerationJob.user_id == current_user.id)
        .where(GenerationJob.deleted_at.is_(None))
        .where(available_job_clause())
    )
    if q:
        base = base.where(GenerationJob.prompt.ilike(f"%{q}%"))
    if from_date:
        try:
            base = base.where(GenerationJob.finished_at >= datetime.fromisoformat(from_date))
        except ValueError:
            pass
    if to_date:
        try:
            dt = datetime.fromisoformat(to_date)
            if dt.hour == 0 and dt.minute == 0 and dt.second == 0:
                dt = dt.replace(hour=23, minute=59, second=59)
            base = base.where(GenerationJob.finished_at <= dt)
        except ValueError:
            pass

    total = db.scalar(select(func.count()).select_from(base.subquery())) or 0
    stmt = (
        base.order_by(desc(GenerationJob.finished_at), desc(GenerationJob.id))
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    jobs = [j for j in db.scalars(stmt).all() if j.finished_at]
    items = _build_gallery_items(db, jobs, current_user.id)
    return GalleryPageResponse(items=items, total=total, page=page, page_size=page_size)


@router.get("/gallery/public", response_model=GalleryPageResponse)
def get_public_gallery(
    db: Session = Depends(get_db),
    current_user: User | None = Depends(get_current_user_optional),
    sort: str = Query("recent", pattern="^(recent|liked)$"),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
) -> GalleryPageResponse:
    stmt = (
        select(GenerationJob)
        .outerjoin(User, GenerationJob.user_id == User.id)
        .where(GenerationJob.status == JobStatus.SUCCEEDED)
        .where(GenerationJob.is_public.is_(True))
        .where(or_(GenerationJob.user_id.is_(None), User.is_public.is_(True)))
        .where(GenerationJob.deleted_at.is_(None))
        .where(available_job_clause(), GenerationJob.finished_at.is_not(None))
    )
    total = db.scalar(select(func.count()).select_from(stmt.order_by(None).subquery())) or 0
    if sort == "liked":
        like_count_sub = (
            select(GalleryLike.job_id, func.count().label("cnt"))
            .group_by(GalleryLike.job_id)
            .subquery()
        )
        stmt = stmt.outerjoin(like_count_sub, GenerationJob.id == like_count_sub.c.job_id)
        stmt = stmt.order_by(desc(like_count_sub.c.cnt), desc(GenerationJob.finished_at), desc(GenerationJob.id))
    else:
        stmt = stmt.order_by(desc(GenerationJob.finished_at), desc(GenerationJob.id))
    stmt = stmt.offset((page - 1) * page_size).limit(page_size)
    jobs = [j for j in db.scalars(stmt).all() if j.finished_at]
    return GalleryPageResponse(
        items=_build_gallery_items(db, jobs, current_user.id if current_user else None),
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get("/gallery/{username}", response_model=GalleryPageResponse)
def get_user_gallery(
    username: str,
    db: Session = Depends(get_db),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
) -> GalleryPageResponse:
    user = db.scalar(select(User).where(User.username == username))
    if not user or not user.is_public:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="该用户不存在或未公开画廊。")
    base = (
        select(GenerationJob)
        .where(GenerationJob.status == JobStatus.SUCCEEDED)
        .where(GenerationJob.user_id == user.id)
        .where(GenerationJob.is_public.is_(True))
        .where(GenerationJob.deleted_at.is_(None))
        .where(available_job_clause(), GenerationJob.finished_at.is_not(None))
    )
    total = db.scalar(select(func.count()).select_from(base.subquery())) or 0
    stmt = base.order_by(desc(GenerationJob.finished_at), desc(GenerationJob.id)).offset((page - 1) * page_size).limit(page_size)
    jobs = [j for j in db.scalars(stmt).all() if j.finished_at]
    return GalleryPageResponse(
        items=_build_gallery_items(db, jobs, None),
        total=total,
        page=page,
        page_size=page_size,
    )


def _get_like_count(db: Session, job_id: str) -> int:
    return db.scalar(
        select(func.count()).select_from(GalleryLike).where(GalleryLike.job_id == job_id)
    ) or 0


def _batch_like_counts(db: Session, job_ids: list[str]) -> dict[str, int]:
    if not job_ids:
        return {}
    rows = db.execute(
        select(GalleryLike.job_id, func.count()).where(GalleryLike.job_id.in_(job_ids)).group_by(GalleryLike.job_id)
    ).all()
    return {job_id: count for job_id, count in rows}


def _batch_user_likes(db: Session, job_ids: list[str], user_id: str | None) -> set[str]:
    if not user_id or not job_ids:
        return set()
    rows = db.scalars(
        select(GalleryLike.job_id).where(
            GalleryLike.job_id.in_(job_ids), GalleryLike.user_id == user_id
        )
    ).all()
    return set(rows)


def _batch_usernames(db: Session, user_ids: list[str]) -> dict[str, str]:
    if not user_ids:
        return {}
    users = db.scalars(select(User).where(User.id.in_(user_ids))).all()
    return {u.id: u.username for u in users}


def _build_gallery_items(db: Session, jobs: list[GenerationJob], viewer_user_id: str | None) -> list[GalleryItem]:
    job_ids = [j.id for j in jobs]
    like_counts = _batch_like_counts(db, job_ids)
    liked_job_ids = _batch_user_likes(db, job_ids, viewer_user_id)
    artworks = artwork_items(db, [('job', j.id) for j in jobs], viewer_user_id)
    return [GalleryItem(
        job_id=job.id,
        # Old clients use <img> without an Authorization header. Keep the
        # scoped capability for originals; independent community copies are public.
        image_url=(f"/api/v1/inspirations/{item['inspiration_id']}/file" if item['retention_kind'] == 'permanent'
                   else _job_image_url(job, viewer_user_id)) or '',
        prompt=item['prompt'], revised_prompt=item['revised_prompt'], model=job.model,
        size=job.size, aspect_ratio=job.aspect_ratio, finished_at=job.finished_at,
        username=item['username'], is_public=job.is_public, is_prompt_public=item['is_prompt_public'],
        is_favorite=item['is_favorite'], tags=job.tags,
        like_count=like_counts.get(job.id, 0), liked_by_me=job.id in liked_job_ids,
        media_expires_at=item['media_expires_at'],
    ) for job, item in zip(jobs, artworks)]


@router.get("/health/live", response_model=HealthResponse)
def health_live() -> HealthResponse:
    return HealthResponse(status="ok")


@router.get("/health/ready", response_model=HealthResponse)
def health_ready(
    response: Response,
    db: Session = Depends(get_db),
    redis_client: Redis = Depends(get_redis),
    settings: Settings = Depends(get_settings),
) -> HealthResponse:
    components = collect_core_health(db=db, redis_client=redis_client, settings=settings)
    if any(component.get("status") != "ok" for component in components.values()):
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return HealthResponse(status="degraded", components=components)
    return HealthResponse(status="ok", components=components)


@router.get("/healthz", response_model=HealthResponse)
def healthz(
    response: Response,
    db: Session = Depends(get_db),
    redis_client: Redis = Depends(get_redis),
    settings: Settings = Depends(get_settings),
) -> HealthResponse:
    return health_ready(response=response, db=db, redis_client=redis_client, settings=settings)
