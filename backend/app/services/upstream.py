from __future__ import annotations

import base64
import logging
from dataclasses import dataclass
from io import BytesIO
from typing import Any
from urllib.parse import quote

import httpx
from PIL import Image

from app.services.model_pricing import size_pricing_tier
from app.services.nano_banana import is_nano_banana_3


logger = logging.getLogger(__name__)


class UpstreamServiceError(RuntimeError):
    def __init__(self, user_message: str, *, retryable: bool, failover_safe: bool = False) -> None:
        super().__init__(user_message)
        self.user_message = user_message
        self.retryable = retryable
        # Read timeouts and malformed successful responses can hide an already
        # completed billable request. The client only fails over immediately when
        # it receives an unsuccessful HTTP response or a pre-connect failure.
        self.failover_safe = failover_safe


@dataclass(slots=True)
class GeneratedImageResult:
    image_bytes: bytes
    content_type: str
    revised_prompt: str | None
    provider_meta: dict[str, int | str | None]


@dataclass(slots=True)
class ReferenceImageForUpstream:
    filename: str
    content_type: str
    image_bytes: bytes


class UpstreamImageClient:
    def __init__(self, provider_config: dict[str, Any]) -> None:
        self.config = provider_config

    def generate_image(
        self,
        prompt: str,
        model: str,
        size: str | None = None,
        aspect_ratio: str | None = None,
        quality: str | None = None,
        reference_image: ReferenceImageForUpstream | None = None,
        reference_images: list[ReferenceImageForUpstream] | None = None,
    ) -> GeneratedImageResult:
        base_url = self.config.get("base_url", "")
        api_key = self.config.get("api_key", "")
        if not base_url or not api_key:
            raise UpstreamServiceError("生成服务尚未配置完成。", retryable=False)

        request_payload = self._generation_payload(prompt=prompt, model=model, size=size, aspect_ratio=aspect_ratio, quality=quality)
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        }
        endpoint = f"{base_url.rstrip('/')}/images/generations"
        request_kwargs: dict[str, Any] = {"json": request_payload, "headers": headers}
        if reference_image and reference_images:
            raise ValueError("Pass either reference_image or reference_images, not both.")
        images = reference_images or ([reference_image] if reference_image else [])
        is_gemini = is_nano_banana_3(model)
        if is_gemini:
            api_root = base_url.rstrip("/").removesuffix("/v1")
            endpoint = f"{api_root}/v1beta/models/{quote(model, safe='')}:generateContent"
            request_kwargs = {
                "headers": headers,
                "json": self._gemini_payload(
                    prompt=prompt, size=str(request_payload["size"]), images=images,
                ),
            }
        elif images:
            field_name = "image[]" if self._is_doubao_seedream(model) and len(images) > 1 else "image"
            files = [(field_name, (item.filename, BytesIO(item.image_bytes), item.content_type)) for item in images]
            endpoint = f"{base_url.rstrip('/')}/images/edits"
            request_kwargs = {
                "data": {
                    key: self._form_value(value)
                    for key, value in self._edit_payload(request_payload, model=model, quality=quality).items()
                },
                "headers": {"Authorization": headers["Authorization"]},
                "files": files if len(files) > 1 else dict(files),
            }

        timeout = self.config.get("timeout_seconds", 700)

        try:
            with httpx.Client(timeout=timeout) as client:
                response = client.post(endpoint, **request_kwargs)
        except httpx.TimeoutException as exc:
            raise UpstreamServiceError(
                "生成服务响应超时，请稍后再试。",
                retryable=not is_gemini or isinstance(exc, httpx.ConnectTimeout),
                failover_safe=isinstance(exc, httpx.ConnectTimeout),
            ) from exc
        except httpx.HTTPError as exc:
            raise UpstreamServiceError(
                "生成服务暂时不可用，请稍后再试。",
                retryable=not is_gemini or isinstance(exc, httpx.ConnectError),
                failover_safe=isinstance(exc, httpx.ConnectError),
            ) from exc

        if response.status_code == 429:
            # OpenAI-compatible upstreams report an exhausted or cooling-down image
            # quota as 429 (chatgpt2api returns "no available image quota"). Retrying
            # inside the task lease cannot clear that, so fail fast and refund.
            logger.warning(
                "Upstream image generation exhausted its quota with 429 for model=%s: %s",
                model,
                self._error_snippet(response),
            )
            raise UpstreamServiceError("生成服务当前额度不足，请稍后再试。", retryable=False, failover_safe=True)
        if response.status_code in (401, 403):
            # Wrong/revoked key, or a model the upstream account is not allowed to use.
            logger.error(
                "Upstream image generation was rejected with %s for model=%s; check the provider API key and model permission: %s",
                response.status_code,
                model,
                self._error_snippet(response),
            )
            raise UpstreamServiceError("生成服务配置异常，请联系管理员。", retryable=False, failover_safe=True)
        if response.status_code >= 500:
            logger.warning(
                "Upstream image generation failed with %s for model=%s size=%s: %s",
                response.status_code,
                model,
                request_payload["size"],
                self._error_snippet(response),
            )
            raise UpstreamServiceError("生成服务暂时不可用，请稍后再试。", retryable=True, failover_safe=True)
        if response.status_code >= 400:
            logger.warning(
                "Upstream image generation rejected request with %s for model=%s size=%s: %s",
                response.status_code,
                model,
                request_payload["size"],
                self._error_snippet(response),
            )
            raise UpstreamServiceError("生成请求未能完成，请稍后调整提示词再试。", retryable=False, failover_safe=True)

        if is_gemini:
            return self._gemini_result(response, model=model, size=str(request_payload["size"]))

        try:
            response_payload = response.json()
            image_data = response_payload["data"][0]
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            raise UpstreamServiceError("生成服务返回了无法识别的数据。", retryable=True) from exc

        revised_prompt = image_data.get("revised_prompt")
        created = response_payload.get("created")

        if image_data.get("b64_json"):
            image_bytes = base64.b64decode(image_data["b64_json"])
            content_type = self._content_type_for_bytes(image_bytes)
            source_type = "b64_json"
        elif image_data.get("url"):
            image_bytes, content_type = self._download_image(image_data["url"])
            source_type = "url"
        else:
            raise UpstreamServiceError("生成服务未返回图像数据。", retryable=True)

        logger.info(
            "Upstream image generation succeeded model=%s size=%s source=%s bytes=%s.",
            model,
            request_payload["size"],
            source_type,
            len(image_bytes),
        )

        return GeneratedImageResult(
            image_bytes=image_bytes,
            content_type=content_type,
            revised_prompt=revised_prompt,
            provider_meta={
                "created": created,
                "model": model,
                "size": request_payload["size"],
            },
        )

    @staticmethod
    def _gemini_payload(
        *, prompt: str, size: str, images: list[ReferenceImageForUpstream],
    ) -> dict[str, Any]:
        parts: list[dict[str, Any]] = [{"text": prompt}]
        parts.extend({
            "inlineData": {
                "mimeType": image.content_type,
                "data": base64.b64encode(image.image_bytes).decode("ascii"),
            },
        } for image in images)
        image_config = {"imageSize": size_pricing_tier(size).upper()}
        if size != "auto":
            width, height = (int(value) for value in size.split("x"))
            ratios = ["1:1", "2:3", "3:2", "3:4", "4:3", "4:5", "5:4", "9:16", "16:9", "21:9"]
            image_config["aspectRatio"] = min(
                ratios, key=lambda ratio: abs(width / height - int(ratio.split(":")[0]) / int(ratio.split(":")[1])),
            )
        return {
            "contents": [{"role": "user", "parts": parts}],
            "generationConfig": {"responseModalities": ["TEXT", "IMAGE"], "imageConfig": image_config},
        }

    def _gemini_result(self, response: httpx.Response, *, model: str, size: str) -> GeneratedImageResult:
        # A successful HTTP response may already be billed. Missing/invalid image
        # data must fail and refund, rather than automatically paying for a replay.
        try:
            payload = response.json()
            for candidate in payload.get("candidates", []):
                for part in candidate.get("content", {}).get("parts", []):
                    if part.get("thought"):
                        continue
                    inline = part.get("inlineData") or part.get("inline_data")
                    if not inline:
                        continue
                    image_bytes = base64.b64decode(inline["data"], validate=True)
                    content_type = self._content_type_for_bytes(image_bytes)
                    if content_type == "application/octet-stream":
                        raise ValueError("Unsupported image data")
                    with Image.open(BytesIO(image_bytes)) as image:
                        image.verify()
                    return GeneratedImageResult(
                        image_bytes=image_bytes,
                        content_type=content_type,
                        revised_prompt=None,
                        provider_meta={"model": model, "size": size, "source_type": "gemini_inline_data"},
                    )
        except (ValueError, KeyError, TypeError, AttributeError, OSError, SyntaxError, Image.DecompressionBombError) as exc:
            raise UpstreamServiceError("生成服务返回了无法识别的图像数据，请调整后重试。", retryable=False) from exc
        raise UpstreamServiceError("生成服务未返回图像，请调整提示词或参考图后重试。", retryable=False)

    def _generation_payload(
        self,
        *,
        prompt: str,
        model: str,
        size: str | None,
        aspect_ratio: str | None,
        quality: str | None = None,
    ) -> dict[str, int | str | bool]:
        payload: dict[str, int | str | bool] = {
            "model": model,
            "prompt": prompt,
            "n": 1,
            "size": self._resolve_size(size=size, aspect_ratio=aspect_ratio),
            "quality": quality or self.config.get("default_quality", "high"),
            "output_format": self.config.get("default_output_format", "jpeg"),
            "output_compression": self.config.get("default_output_compression", 85),
            "background": self.config.get("default_background", "auto"),
            "moderation": self.config.get("default_moderation", "auto"),
            "stream": False,
            "partial_images": 0,
        }
        if self._is_doubao_seedream(model):
            payload["watermark"] = False
        return payload

    def _edit_payload(self, request_payload: dict[str, int | str | bool], *, model: str, quality: str | None = None) -> dict[str, int | str | bool]:
        if not self._is_doubao_seedream(model):
            return request_payload

        payload = {
            "model": request_payload["model"],
            "prompt": request_payload["prompt"],
            "size": request_payload["size"],
            "watermark": False,
        }
        if quality == "high":
            payload["quality"] = "high"
        return payload

    @staticmethod
    def _is_doubao_seedream(model: str) -> bool:
        return model.startswith("doubao-seedream-")

    def _resolve_size(self, *, size: str | None, aspect_ratio: str | None = None) -> str:
        if size and size != "auto":
            return size
        if aspect_ratio and aspect_ratio != "auto":
            return self._size_for_aspect_ratio(aspect_ratio)
        if size:
            return size
        return self._size_for_aspect_ratio(aspect_ratio or "auto")

    def _size_for_aspect_ratio(self, aspect_ratio: str) -> str:
        if aspect_ratio == "auto":
            return "auto"

        sizes = {
            "1:1": "1024x1024",
            "3:4": "1024x1536",
            "9:16": "1024x1792",
            "4:3": "1536x1024",
            "16:9": "1792x1024",
        }
        return sizes.get(aspect_ratio, self.config.get("default_size", "auto"))

    @staticmethod
    def _form_value(value: object) -> str:
        if isinstance(value, bool):
            return str(value).lower()
        return str(value)

    @staticmethod
    def _error_snippet(response: httpx.Response) -> str:
        """Single-line upstream error body for logs; upstreams often hide the cause there."""
        try:
            text = response.text
        except Exception:  # pragma: no cover - defensive for malformed responses
            return ""
        return " ".join(str(text).split())[:300]

    def _download_image(self, image_url: str) -> tuple[bytes, str]:
        timeout = self.config.get("timeout_seconds", 700)
        try:
            with httpx.Client(timeout=timeout) as client:
                response = client.get(image_url)
                response.raise_for_status()
        except httpx.TimeoutException as exc:
            raise UpstreamServiceError("生成服务响应超时，请稍后再试。", retryable=True) from exc
        except httpx.HTTPError as exc:
            raise UpstreamServiceError("生成图像下载失败，请稍后再试。", retryable=True) from exc

        return response.content, response.headers.get("content-type", "image/jpeg")

    @staticmethod
    def _content_type_for_bytes(image_bytes: bytes) -> str:
        if image_bytes.startswith(b"\x89PNG\r\n\x1a\n"):
            return "image/png"
        if image_bytes.startswith(b"\xff\xd8\xff"):
            return "image/jpeg"
        if image_bytes.startswith(b"RIFF") and image_bytes[8:12] == b"WEBP":
            return "image/webp"
        return "application/octet-stream"

    @staticmethod
    def _content_type_for_format(output_format: str) -> str:
        normalized = output_format.lower()
        if normalized == "png":
            return "image/png"
        if normalized == "webp":
            return "image/webp"
        return "image/jpeg"
