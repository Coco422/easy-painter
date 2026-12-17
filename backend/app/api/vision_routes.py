from typing import Annotated

import httpx
from fastapi import APIRouter, Depends, File, Form, HTTPException, Response, UploadFile
from PIL import Image
from redis import Redis, RedisError
from sqlalchemy.orm import Session

from app.core.auth import require_current_user
from app.core.config import Settings, get_settings
from app.db.session import get_db
from app.models.upstream_provider import UpstreamProvider
from app.models.user import User
from app.services.rate_limit import GenerationRateLimiter
from app.services.redis_client import get_redis
from app.services.vision import Action, Suggestion, VisionRoute, image_url, material, parse_result

vision_router = APIRouter()


@vision_router.post("/vision", response_model=Suggestion)
def analyze(
    response: Response,
    action: Annotated[Action, Form()],
    prompt: Annotated[str, Form(max_length=20000)] = "",
    context: Annotated[str, Form(max_length=20000)] = "",
    images: Annotated[list[UploadFile] | None, File()] = None,
    user: User = Depends(require_current_user),
    db: Session = Depends(get_db),
    redis: Redis = Depends(get_redis),
    settings: Settings = Depends(get_settings),
) -> Suggestion:
    response.headers["Cache-Control"] = "no-store"
    files = images or []
    if len(files) > 10 or (action != "optimize" and len(files) != 1):
        raise HTTPException(422, "识图需选择一张图片，优化最多支持十张参考图。")
    if action == "optimize" and (not prompt.strip() or len(prompt) > settings.prompt_max_length):
        raise HTTPException(422, "请检查提示词是否为空或超过长度限制。")
    provider = db.get(UpstreamProvider, settings.vision_provider_id) if settings.vision_provider_id else None
    if not provider or not provider.api_key or not provider.base_url or not settings.vision_model:
        raise HTTPException(503, "创作助手尚未配置。")
    route = VisionRoute(provider.base_url, provider.api_key, settings.vision_model, settings.vision_protocol)
    try:
        if not GenerationRateLimiter(redis, 8, 60, "vision").check(str(user.id)).allowed:
            raise HTTPException(429, "使用较频繁，请稍后再试。")
    except RedisError:
        raise HTTPException(503, "创作助手暂不可用。") from None
    db.rollback()  # release the read transaction before decoding or waiting for inference
    urls = []
    for file in files:
        data = file.file.read(1_500_001)
        if len(data) > 1_500_000:
            raise HTTPException(413, "分析用图片过大。")
        try:
            urls.append(image_url(data))
        except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
            raise HTTPException(422, "图片无效或尺寸过大。") from None
    try:
        answer = route.complete(action, material(prompt, context, len(files)), urls)
        result = parse_result(action, answer, prompt, len(files))
    except (httpx.HTTPError, ValueError, TypeError, AttributeError, KeyError, IndexError, RecursionError):
        raise HTTPException(502, "分析未完成，请稍后重试，原内容已保留。") from None
    if len(result.prompt) > settings.prompt_max_length:
        raise HTTPException(422, "建议超出提示词长度，请精简后重试。")
    return result
