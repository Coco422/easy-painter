import base64
from decimal import Decimal
from importlib.util import module_from_spec, spec_from_file_location
from io import BytesIO
import json
from pathlib import Path
from types import SimpleNamespace

import httpx
from PIL import Image
import pytest
from sqlalchemy import select

from app.api import routes
from app.core.config import Settings
from app.models.credit_transaction import CreditTransaction, CreditTransactionType
from app.models.generation_job import GenerationJob
from app.models.model_config import ModelConfig
from app.models.upstream_provider import UpstreamProvider
from app.models.user import User
from app.models.user_group import UserGroup
from app.services import model_service, tasks, upstream
from app.services.billing import refund_job_charge
from app.services.nano_banana import NANO_BANANA_3_MODEL_ID, NANO_BANANA_3_SIZES, scaled_nano_banana_prices
from app.services.upstream import ReferenceImageForUpstream, UpstreamImageClient, UpstreamServiceError
from test_group_pricing import AllowRateLimiter, make_session


def png_bytes():
    output = BytesIO()
    Image.new("RGB", (16, 16), "orange").save(output, format="PNG")
    return output.getvalue()


def image_response(image=None):
    return {"candidates": [{"content": {"parts": [{"inlineData": {
        "mimeType": "image/png", "data": base64.b64encode(image or png_bytes()).decode(),
    }}]}}]}


def install_transport(monkeypatch, handler):
    original = httpx.Client
    monkeypatch.setattr(upstream.httpx, "Client", lambda **kwargs: original(transport=httpx.MockTransport(handler), **kwargs))


@pytest.mark.parametrize(("size", "resolution", "ratio"), [
    ("auto", "1K", None), ("1024x1024", "1K", "1:1"),
    ("2048x1152", "2K", "16:9"), ("3840x2160", "4K", "16:9"),
    ("2160x3840", "4K", "9:16"), ("1024x1536", "1K", "2:3"),
])
def test_native_gemini_generation_and_reference_order(monkeypatch, size, resolution, ratio):
    captured = []
    refs = [ReferenceImageForUpstream(f"{i}.png", "image/png", bytes([i])) for i in range(5)]

    def handle(request):
        captured.append(request)
        return httpx.Response(200, json=image_response())

    install_transport(monkeypatch, handle)
    result = UpstreamImageClient({"base_url": "https://images.example.com/proxy/v1/", "api_key": "private-test-key"}).generate_image(
        prompt="海报标题写“春日”", model=NANO_BANANA_3_MODEL_ID, size=size, reference_images=refs,
    )
    assert result.image_bytes == png_bytes()
    assert result.content_type == "image/png"
    assert len(captured) == 1
    request = captured[0]
    assert str(request.url) == "https://images.example.com/proxy/v1beta/models/gemini-nano-banana-3-c:generateContent"
    assert request.headers["authorization"] == "Bearer private-test-key"
    payload = json.loads(request.content)
    parts = payload["contents"][0]["parts"]
    assert parts[0] == {"text": "海报标题写“春日”"}
    assert [base64.b64decode(p["inlineData"]["data"]) for p in parts[1:]] == [r.image_bytes for r in refs]
    config = payload["generationConfig"]["imageConfig"]
    assert config["imageSize"] == resolution
    assert config.get("aspectRatio") == ratio


def test_text_only_generation_ignores_thinking_images(monkeypatch):
    payload = image_response()
    payload["candidates"][0]["content"]["parts"].insert(0, {"thought": True, "inlineData": {"data": "invalid"}})
    install_transport(monkeypatch, lambda _: httpx.Response(200, json=payload))
    result = UpstreamImageClient({"base_url": "https://images.example.com/v1", "api_key": "key"}).generate_image(
        prompt="draw", model=NANO_BANANA_3_MODEL_ID,
    )
    assert result.image_bytes == png_bytes()


@pytest.mark.parametrize("payload", [
    {}, {"promptFeedback": {"blockReason": "SAFETY"}},
    {"candidates": [{"content": {"parts": [{"text": "unable to generate"}]}}]},
    {"candidates": [{"content": {"parts": [{"inlineData": {"data": "invalid!"}}]}}]},
    image_response(b"\x89PNG\r\n\x1a\ntruncated"), {"candidates": None}, [],
])
def test_billed_response_without_valid_image_does_not_retry_or_fail_over(monkeypatch, payload):
    install_transport(monkeypatch, lambda _: httpx.Response(200, json=payload))
    with pytest.raises(UpstreamServiceError) as error:
        UpstreamImageClient({"base_url": "https://images.example.com/v1", "api_key": "key"}).generate_image(
            prompt="draw", model=NANO_BANANA_3_MODEL_ID,
        )
    assert not error.value.retryable
    assert not error.value.failover_safe


@pytest.mark.parametrize("error_type", [httpx.ReadTimeout, httpx.ReadError, httpx.RemoteProtocolError])
def test_nano_unknown_outcome_does_not_pay_for_an_automatic_replay(monkeypatch, error_type):
    def handle(request):
        raise error_type("unknown outcome", request=request)
    install_transport(monkeypatch, handle)
    with pytest.raises(UpstreamServiceError) as error:
        UpstreamImageClient({"base_url": "https://images.example.com/v1", "api_key": "key"}).generate_image(
            prompt="draw", model=NANO_BANANA_3_MODEL_ID,
        )
    assert not error.value.retryable
    assert not error.value.failover_safe


def test_nano_prices_preserve_each_existing_size_markup():
    assert scaled_nano_banana_prices(
        {"credit_cost": 6, "credit_cost_by_size": {"1k": 6, "2k": 10, "4k": 15}},
        reference_cost=Decimal("0.04"), nano_cost=Decimal("0.10"),
    ) == {"1k": 15, "2k": 25, "4k": 38}


@pytest.mark.parametrize("cost", ["0", "-1", "NaN", "Infinity"])
def test_invalid_channel_cost_does_not_create_a_price(cost):
    with pytest.raises(ValueError):
        scaled_nano_banana_prices({"credit_cost": 6}, reference_cost=Decimal(cost), nano_cost=Decimal("0.1"))


def test_dynamic_billing_cannot_be_mistaken_for_free_or_fixed_price():
    with pytest.raises(ValueError, match="不是固定"):
        configure_module().fixed_cost({"billing_mode": "tiered_expr", "model_price": 0, "billing_expr": 'u("images") * 0.1'})
    with pytest.raises(ValueError, match="无法确定"):
        configure_module().fixed_cost({"quota_type": 0, "model_ratio": 37.5, "model_price": 0})


def test_nano_4k_uses_its_bound_provider_without_a_gpt_size_route(monkeypatch):
    calls = []
    monkeypatch.setattr(tasks, "load_size_route_providers_for_model", lambda *args: [])
    monkeypatch.setattr(tasks, "load_primary_upstream_model_id", lambda model: model)
    monkeypatch.setattr(tasks.UpstreamImageClient, "generate_image", lambda self, **kwargs: calls.append(kwargs) or "image")
    assert tasks._generate_with_failover(object(), job=SimpleNamespace(
        model=NANO_BANANA_3_MODEL_ID, size="3840x2160", prompt="draw", aspect_ratio="16:9",
    ), provider_config={}, reference_images=[]) == "image"
    assert calls[0]["model"] == NANO_BANANA_3_MODEL_ID
    assert calls[0]["size"] == "3840x2160"
    assert "3840x2160" in model_service._public_model_sizes(NANO_BANANA_3_MODEL_ID, [])
    assert model_service._public_model_sizes(NANO_BANANA_3_MODEL_ID, ["8192x8192"]) == ["auto"]


@pytest.mark.anyio
@pytest.mark.parametrize(("bps", "expected"), [(10000, 38), (9000, 35)])
async def test_nano_4k_reservation_idempotency_and_full_refund(monkeypatch, bps, expected):
    with make_session() as db:
        db.add(UserGroup(code="standard", name="用户组", billing_multiplier_bps=bps, generated_retention_hours=48,
                         reference_retention_hours=48, max_reference_images=5, is_default=True))
        user = User(id="nano-user", username="nano", password_hash="hash", group_code="standard", credits=100)
        db.add(user)
        db.add(CreditTransaction(user_id=user.id, amount=100, balance_after=100, reason="test:opening",
                                transaction_type=CreditTransactionType.OPENING_BALANCE, idempotency_key="nano:opening"))
        db.commit()
        monkeypatch.setattr(routes, "GenerationRateLimiter", AllowRateLimiter)
        monkeypatch.setattr(routes, "load_models_from_db", lambda _: [{
            "id": NANO_BANANA_3_MODEL_ID, "label": "Nano Banana 3", "enabled": True,
            "supports_reference_image": True, "supported_sizes": NANO_BANANA_3_SIZES,
            "credit_cost": 15, "credit_cost_by_size": {"1k": 15, "2k": 25, "4k": 38},
        }])
        from starlette.requests import Request
        def request():
            async def receive():
                return {"type": "http.request", "body": json.dumps({"prompt": "draw", "model": NANO_BANANA_3_MODEL_ID, "size": "3840x2160"}).encode(), "more_body": False}
            return Request({"type": "http", "method": "POST", "path": "/api/v1/jobs", "headers": [(b"content-type", b"application/json")]}, receive)
        for _ in range(2):
            response = await routes.create_job(request(), idempotency_key="nano-4k", db=db, redis_client=object(), settings=Settings(), current_user=user)
            assert response.credit_cost == expected
            assert response.balance_after == 100 - expected
        job = db.get(GenerationJob, response.job_id)
        assert job.base_credit_cost_snapshot == 38
        assert job.billing_multiplier_bps_snapshot == bps
        assert len(db.scalars(select(GenerationJob)).all()) == 1
        refund_job_charge(db, job_id=job.id, reason="test failure")
        db.commit()
        assert db.get(User, user.id).credits == 100


def configure_module():
    spec = spec_from_file_location("configure_nano", Path(__file__).resolve().parents[2] / "scripts/configure-nano-banana.py")
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("allowed", [True, False])
def test_configuration_preview_apply_and_key_permissions(allowed):
    module = configure_module()
    with make_session() as db:
        provider = UpstreamProvider(id="ggwk", name="ggwk1", base_url="https://www.ggwk1.online/v1", api_key="test-key")
        db.add(provider)
        db.add(ModelConfig(id="gpt-image-2.5", provider_id=provider.id, label="GPT", enabled=True, sort_order=1,
                           credit_cost=6, credit_cost_by_size={"1k": 6, "2k": 10, "4k": 15}))
        db.commit()
        group = "gpt-绘画4k专用"
        catalog = {"group_ratio": {group: 1}, "data": [
            {"model_name": "gpt-image-2.5", "quota_type": 1, "model_price": 0.04, "enable_groups": [group]},
            {"model_name": NANO_BANANA_3_MODEL_ID, "billing_mode": "tiered_expr", "billing_expr": 'tier("base", fixed(0.1))', "enable_groups": [group]},
        ]}
        def handle(request):
            if request.url.path == "/api/pricing":
                assert "authorization" not in request.headers
                return httpx.Response(200, json=catalog)
            return httpx.Response(200, json={"data": [{"id": NANO_BANANA_3_MODEL_ID}] if allowed else []})
        with httpx.Client(transport=httpx.MockTransport(handle)) as client:
            if not allowed:
                with pytest.raises(ValueError, match="分组权限"):
                    module.configure(db, apply=True, client=client)
                assert db.get(ModelConfig, NANO_BANANA_3_MODEL_ID) is None
                return
            preview = module.configure(db, apply=False, client=client)
            assert not preview["applied"]
            assert db.get(ModelConfig, NANO_BANANA_3_MODEL_ID) is None
            for _ in range(2):
                module.configure(db, apply=True, client=client)
            nano = db.get(ModelConfig, NANO_BANANA_3_MODEL_ID)
            assert nano.provider_id == provider.id
            assert nano.credit_cost_by_size == {"1k": 15, "2k": 25, "4k": 38}
            assert len(db.scalars(select(ModelConfig)).all()) == 2
