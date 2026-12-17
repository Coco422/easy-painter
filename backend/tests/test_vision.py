import io
import json
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image

from app.api.vision_routes import vision_router
from app.core.auth import require_current_user
from app.core.config import get_settings
from app.db.session import get_db
from app.services.redis_client import get_redis
from app.services.vision import VisionRoute, material, parse_result


@pytest.fixture()
def vision(monkeypatch):
    app = FastAPI()
    app.include_router(vision_router)
    provider = SimpleNamespace(base_url="https://example.invalid/v1", api_key="test-secret")
    config = SimpleNamespace(vision_provider_id="one", vision_model="example", vision_protocol="chat", prompt_max_length=4000)
    calls = []
    def complete(self, action, text, images):
        calls.append((action, json.loads(text), images))
        if action == "style":
            return json.dumps(dict(name="版画", description="冷暖分明", colors=["#ff0099"] * 7))
        return json.dumps({"prompt": "保留图一的船" if images else "一艘白船"})
    monkeypatch.setattr(VisionRoute, "complete", complete)
    app.dependency_overrides[get_settings] = lambda: config
    app.dependency_overrides[get_db] = lambda: SimpleNamespace(get=lambda _cls, key: provider if key == "one" else None, rollback=lambda: None)
    app.dependency_overrides[get_redis] = lambda: SimpleNamespace(incr=lambda _: 2)
    app.dependency_overrides[require_current_user] = lambda: SimpleNamespace(id="me")
    return app, TestClient(app), config, calls


def png():
    data = io.BytesIO()
    Image.new("RGB", (16, 20), "red").save(data, "PNG")
    return ("images", ("test.png", data.getvalue(), "image/png"))


def test_access_and_throttle(vision):
    app, client, config, calls = vision
    data = dict(action="optimize", prompt="白船")
    app.dependency_overrides[get_redis] = lambda: SimpleNamespace(incr=lambda _: 9)
    assert client.post("/vision", data=data).status_code == 429
    config.vision_provider_id = ""
    assert client.post("/vision", data=data).status_code == 503
    del app.dependency_overrides[require_current_user]
    assert client.post("/vision", data=data).status_code == 401
    assert not calls


def test_optimizer_and_extraction(vision):
    _, client, _, calls = vision
    data = dict(action="optimize", prompt="白船", context="先后顺序")
    result = client.post("/vision", data=data)
    assert result.json()["prompt"] == "一艘白船"
    assert result.headers["cache-control"] == "no-store"
    assert client.post("/vision", data=data, files=[png(), png()]).status_code == 200
    assert calls[-1][1]["参考图"] == ["图一", "图二"]
    assert all(s.startswith("data:image/jpeg;base64,") for s in calls[-1][2])
    for action in ("style", "reverse"):
        result = client.post("/vision", data=dict(action=action), files=[png()])
        assert result.status_code == 200
        assert len(result.json()["colors"]) == (7 if action == "style" else 0)
        assert "test-secret" not in result.text


def test_bad_input_no_upstream(vision):
    _, client, _, calls = vision
    assert client.post("/vision", data=dict(action="optimize")).status_code == 422
    assert client.post("/vision", data=dict(action="reverse"), files=[png(), png()]).status_code == 422
    assert client.post("/vision", data=dict(action="style"), files={"images": ("a", b"bad", "image/png")}).status_code == 422
    assert client.post("/vision", data=dict(action="style"), files={"images": ("a", bytes(1500001))}).status_code == 413
    assert not calls


def test_malformed_reply_is_private(vision, monkeypatch):
    _, client, _, _ = vision
    monkeypatch.setattr(VisionRoute, "complete", lambda *args: "test-secret")
    result = client.post("/vision", data=dict(action="optimize", prompt="白船"))
    assert result.status_code == 502 and "test-secret" not in result.text


def test_optimizer_guards():
    for original in ('图一的船', '标题「新年」', '标题含2026'):
        result = parse_result("optimize", '{"prompt":"请参考图二"}', original, 1)
        assert result.question and result.prompt == original
    assert parse_result("optimize", '{"prompt":"改写"}', '请保留「标题」', 0).question
    assert parse_result("optimize", '{"question":"哪条船？"}', '船', 0).prompt == "船"
    with pytest.raises(ValueError):
        parse_result("style", '{"colors":["red"]}', "", 1)


def test_adapter_and_billing_boundary():
    route = VisionRoute("https://example.invalid", "", "model", "chat")
    data = route.request("reverse", material("", "", 1), ["one"])
    assert data["messages"][1]["content"][1]["image_url"]["url"] == "one"
    other = VisionRoute(route.url, "", route.model, "responses").request("style", "", ["two"])
    assert other["input"][0]["content"][1]["image_url"] == "two" and not other["store"]
    with pytest.raises(ValueError):
        VisionRoute(route.url, "", route.model, "chat", credit_cost=1).request("optimize", "hello", [])


def test_style_node_sync_preserves_quality_and_rejects_missing_asset():
    from app.schemas.canvas import Node, Run
    base = dict(id="style", type="style", title="测试", x=0, y=0, width=280, height=210,
                text="纸张肌理", colors=["#ffaacc"] * 7)
    assert Node(**base).model_dump(exclude_none=True) == base
    with pytest.raises(ValueError):
        Node(**base, enhanced=True)
    assert Node(**base, enhanced=True, assetId="a"*64).enhanced
    assert Node(id="gen", type="generation", title="生成", x=0, y=0, width=360, height=420, quality="high").quality == "high"
    assert Run(id="r", nodeId="n", sourceId="s", prompt="船", model="model", size="auto",
               referenceIds=[], uploadedIds=[], status="queued", quality="default").quality == "default"
