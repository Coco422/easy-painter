# Nano Banana 3 接入与计费

本站通过现有 ggwk1 渠道使用 `gemini-nano-banana-3-c`，前台名称为 **Nano Banana 3**。该型号位于渠道的「gpt-绘画4k专用」分组。必须使用生产环境实际拥有权限的 Key，不能根据本地旧 `.env` 的 `/v1/models` 列表推断全站或生产权限。

## 调用与能力

- 文生图和参考图编辑均调用 `/v1beta/models/{model}:generateContent`，使用现有渠道 Bearer 凭证。
- 参考图按用户选择顺序以 `inlineData` 传递，单次最多 5 张；仍受用户组参考图权益限制。
- 支持现有 1K、2K、4K 尺寸选项。像素尺寸转换成 Gemini 的 `imageSize` 档位及最接近的支持比例；`auto` 使用 1K 并让模型决定比例。实际像素尺寸由上游决定，不承诺与选项完全相等。
- Nano Banana 3 的绑定渠道原生处理 4K，不依赖 GPT Image 的专用尺寸路由。GPT Image 原有 4K 路由限制保留。
- 当前不开放 8K 型号，不扩展现有请求尺寸上限。未接入蒙版、透明背景、分层 SVG 或多轮会话。
- 只交付最终图片，跳过思考图片；检查 Base64、图片格式和文件完整性。成功 HTTP 响应中缺少有效图片，或读取超时结果未知时，不自动重复付费调用，任务进入原有失败退款流程。

## 价格口径

沿用已启用的 `gpt-image-2.5` 各尺寸加价比例，公式为：

```text
Nano 基础丝数 = 向上取整(GPT Image 2.5 基础丝数 × Nano 单张渠道成本 ÷ GPT Image 2.5 单张渠道成本)
实际扣丝 = 向上取整(Nano 基础丝数 × 用户组倍率)
```

渠道成本必须取同一分组、同一额度单位。渠道目录中的 `model_price=0` 不代表免费；优先解析 `billing_mode=tiered_expr` 中的固定单张价格。浮动/token 计费不能直接套用此换算。

2026-12-09 核对：同一分组倍率为 1，GPT Image 2.5 固定单张成本为 0.04，Nano Banana 3 `-c` 为 0.10（均为渠道标称额度，不是本站丝数）。当 GPT Image 2.5 基础价格为 6 / 10 / 15 丝时：

| 档位 | 普通组基础价 | VIP 九折，向上取整 |
|---|---:|---:|
| 1K / auto | 15 丝 | 14 丝 |
| 2K | 25 丝 | 23 丝 |
| 4K | 38 丝 | 35 丝 |

前端报价、MCP 报价和创建任务使用同一 `credit_cost_by_size` 与用户组倍率。每个新任务快照实际价格；历史任务不重新定价。已有预扣、成功结算、幂等重放和全额失败退款流程不变。

## 启用步骤

先发布包含本适配的正式版本，确保 API、worker、dispatcher 使用同一版本，再配置模型。生产代码发布遵循现有正式 tag 流程，不能通过临时修改运行中容器替代发布。

`scripts/configure-nano-banana.py` 复用现有 GPT Image 2.5 的渠道，实时读取 ggwk1 全站价格目录、验证该 Key 可见新模型，并根据数据库中的当前基础价计算丝数。默认只预览；只有 `--apply` 才新增/更新唯一的 Nano Banana 3 模型，不重新播种数据库，不改旧模型或用户组。

从仓库根目录运行本地配置预览（数据库连接须可用）：

```bash
cd backend
uv run python ../scripts/configure-nano-banana.py
uv run python ../scripts/configure-nano-banana.py --apply
```

在有 Compose 与配套脚本的部署目录，可通过容器执行：

```bash
docker compose exec -T api python - < scripts/configure-nano-banana.py
docker compose exec -T api python - --apply < scripts/configure-nano-banana.py
```

如果部署目录没有仓库脚本，先将本版本的配置脚本放入私有运维目录，再通过相同 stdin 方式执行。脚本不包含凭证，也不输出 API Key。

默认增量模式下，配置写入数据库后会保留。若开启 `SYNC_PUBLIC_MODELS_FROM_ENV=true`，须先在对应渠道的 `ADDITIONAL_UPSTREAMS_JSON.models` 中保留该型号及上述价格，否则配置脚本拒绝写入，避免重启后被同步禁用。

启用后核对普通组/VIP 的模型价格、1K 文生图、参考图编辑、4K 档位、重复提交不重复扣丝与失败退款。2026-12-09 已使用生产渠道凭证对本适配作独立上游联调：1K 文生图得到 1024×1024 JPEG；5 张参考图的 4K 档编辑得到 5440×3060 JPEG。这两次联调没有创建本站生产任务或启用生产模型，不代表整站上线验收。

渠道目录：[ggwk1 公开价格](https://www.ggwk1.online/api/pricing)。协议参考：[Google Nano Banana 3 开发指南](https://docs.cloud.google.com/gemini/platform/models/guides/gemini-nano-banana-3)。
