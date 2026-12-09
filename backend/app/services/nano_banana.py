from __future__ import annotations

from decimal import Decimal, ROUND_CEILING
from typing import Any

from app.services.model_pricing import base_credit_cost_for_size


NANO_BANANA_3_MODEL_ID = "gemini-nano-banana-3-c"
NANO_BANANA_3_SIZES = [
    "auto", "1024x1024", "1280x720", "720x1280", "1536x1024", "1024x1536",
    "1792x1024", "1024x1792", "2048x2048", "2048x1152", "1152x2048",
    "3840x2160", "2160x3840",
]


def is_nano_banana_3(model_id: str) -> bool:
    return model_id in {"gemini-nano-banana-3", NANO_BANANA_3_MODEL_ID}


def scaled_nano_banana_prices(
    reference_model: dict[str, Any], *, reference_cost: Decimal, nano_cost: Decimal,
) -> dict[str, int]:
    """Preserve each resolution's existing markup, rounding credits up once.

    Both costs must use the same provider group and currency. User-group
    discounts remain in the ordinary billing path, not in these base prices.
    """
    if not reference_cost.is_finite() or not nano_cost.is_finite() or reference_cost <= 0 or nano_cost <= 0:
        raise ValueError("渠道成本必须是大于零的有限数值。")
    return {
        tier: int((Decimal(base_credit_cost_for_size(reference_model, size)) * nano_cost / reference_cost)
                  .to_integral_value(rounding=ROUND_CEILING))
        for tier, size in [("1k", "1024x1024"), ("2k", "2048x2048"), ("4k", "3840x2160")]
    }
