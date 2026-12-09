#!/usr/bin/env python3
"""Preview/apply Nano Banana 3 on an existing ggwk1 provider, without reseeding."""
from __future__ import annotations

import argparse
from decimal import Decimal
import json
from pathlib import Path
import re
import sys
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

import httpx
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import get_settings
from app.db.session import SessionLocal
from app.models.model_config import ModelConfig
from app.models.upstream_provider import UpstreamProvider
from app.services.nano_banana import NANO_BANANA_3_MODEL_ID, NANO_BANANA_3_SIZES, scaled_nano_banana_prices


def fixed_cost(item: dict) -> Decimal:
    if item.get("billing_mode") == "tiered_expr":
        match = re.fullmatch(r'tier\("base",\s*fixed\((\d+(?:\.\d+)?)\)\)', item.get("billing_expr", ""))
        if not match:
            raise ValueError("渠道不是固定单张计费，不能自动套用现有加价比例。")
        return Decimal(match.group(1))
    if item.get("quota_type") == 1:
        return Decimal(str(item["model_price"]))
    raise ValueError("无法确定渠道固定单张成本。")


def configure(db, *, apply: bool, client: httpx.Client, reference_id: str = "gpt-image-2.5") -> dict:
    reference = db.get(ModelConfig, reference_id)
    if reference is None or not reference.enabled:
        raise ValueError("需先配置并启用作为定价基准的 GPT Image 2.5。")
    provider = db.get(UpstreamProvider, reference.provider_id)
    if provider is None:
        raise ValueError("基准模型的上游渠道不存在。")
    origin = urlsplit(provider.base_url)
    if origin.hostname not in {"ggwk1.online", "www.ggwk1.online"} or origin.scheme != "https":
        raise ValueError("此配置命令仅用于现有 HTTPS ggwk1 渠道。")
    catalog_response = client.get(f"{origin.scheme}://{origin.netloc}/api/pricing")
    catalog_response.raise_for_status()
    catalog = catalog_response.json()
    by_id = {item["model_name"]: item for item in catalog["data"]}
    nano = by_id[NANO_BANANA_3_MODEL_ID]
    baseline = by_id[reference_id]
    group = "gpt-绘画4k专用"
    if any(group not in item["enable_groups"] for item in [nano, baseline]):
        raise ValueError("新旧模型不在同一已核对的渠道分组，不能自动换算。")
    available = client.get(provider.base_url.rstrip("/") + "/models", headers={"Authorization": f"Bearer {provider.api_key}"})
    available.raise_for_status()
    if NANO_BANANA_3_MODEL_ID not in {item["id"] for item in available.json()["data"]}:
        raise ValueError("当前生产渠道 Key 尚未开放 Nano Banana 3，请核对分组权限。")
    ratio = Decimal(str(catalog["group_ratio"][group]))
    nano_cost, reference_cost = fixed_cost(nano) * ratio, fixed_cost(baseline) * ratio
    prices = scaled_nano_banana_prices(
        {"credit_cost": reference.credit_cost, "credit_cost_by_size": reference.credit_cost_by_size},
        reference_cost=reference_cost, nano_cost=nano_cost,
    )
    model = db.get(ModelConfig, NANO_BANANA_3_MODEL_ID)
    if model is not None and model.provider_id != provider.id:
        raise ValueError("Nano Banana 3 已绑定其他渠道，请先人工核对。")
    result = {
        "applied": apply, "id": NANO_BANANA_3_MODEL_ID, "provider": provider.name,
        "reference_model": reference_id, "reference_upstream_cost": str(reference_cost),
        "nano_upstream_cost": str(nano_cost), "credit_cost_by_size": prices,
        "max_reference_images": 5, "supported_sizes": NANO_BANANA_3_SIZES,
    }
    if apply:
        settings = get_settings()
        if settings.sync_public_models_from_env and not any(
            configured["name"] == provider.name
            and configured["base_url"].rstrip("/") == provider.base_url.rstrip("/")
            and any(item["id"] == NANO_BANANA_3_MODEL_ID and item.get("enabled", True)
                    and not item.get("fallback_for") for item in configured["models"])
            for configured in settings.additional_upstreams
        ):
            raise ValueError("环境模型同步已开启，请先将新模型加入对应渠道的环境清单，避免重启后被禁用。")
        # Lock the pricing baseline so concurrent admin edits cannot silently
        # change the markup between the quote and this configuration commit.
        db.refresh(reference, with_for_update=True)
        if reference.provider_id != provider.id:
            raise ValueError("基准模型的渠道刚刚发生变更，请重新预览。")
        current_prices = scaled_nano_banana_prices(
            {"credit_cost": reference.credit_cost, "credit_cost_by_size": reference.credit_cost_by_size},
            reference_cost=reference_cost, nano_cost=nano_cost,
        )
        if current_prices != prices:
            raise ValueError("定价基准刚刚发生变更，请重新预览。")
        model = db.scalar(select(ModelConfig).where(ModelConfig.id == NANO_BANANA_3_MODEL_ID)
                          .with_for_update().execution_options(populate_existing=True))
        if model is not None and model.provider_id != provider.id:
            raise ValueError("Nano Banana 3 已绑定其他渠道，请先人工核对。")
        if model is None:
            model = ModelConfig(id=NANO_BANANA_3_MODEL_ID, provider_id=provider.id)
            model.sort_order = max((row.sort_order for row in db.scalars(select(ModelConfig))), default=0) + 1
            db.add(model)
        model.label = "Nano Banana 3"
        model.enabled = True
        model.supports_reference_image = True
        model.max_reference_images = 5
        model.supported_sizes = list(NANO_BANANA_3_SIZES)
        model.credit_cost = prices["1k"]
        model.credit_cost_by_size = prices
        db.commit()
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="写入/更新唯一的 Nano Banana 3 模型；默认只预览")
    args = parser.parse_args()
    try:
        with SessionLocal() as db, httpx.Client(timeout=30, follow_redirects=False) as client:
            print(json.dumps(configure(db, apply=args.apply, client=client), ensure_ascii=False))
        return 0
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
    except (KeyError, TypeError, httpx.HTTPError, SQLAlchemyError):
        print("渠道目录或权限核对失败，未更新模型；请稍后重新预览。", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
