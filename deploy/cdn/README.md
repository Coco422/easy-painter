# CDN 配置

## 压缩与缓存

生产边缘由 DokiDoki CDN 管理。启用内容压缩，优先 Brotli、兼容 Gzip，覆盖 JS/CSS/HTML/JSON/SVG；源站 Nginx 同时提供 Gzip。缓存启用源站 `Cache-Control: max-age` 控制，保留完整协议、域名、路径及查询参数作为缓存键，不忽略 `variant` 或 `v`。

缓存规则按顺序匹配，两个公开文件例外必须位于 `/api/*` 排除条件之前：

1. 公开文件通配符 `/api/v1/artworks/inspiration/*` 与 `/api/v1/inspirations/*/file*`：仅缓存 GET 的成功响应，遵循源站公共缓存有效期，分别创建独立条件。
2. `/api/*`：不缓存，包括私有作品、参考图、鉴权和管理接口。
3. `/assets/*`：遵循源站一年有效期；`/favicon.png` 与 `/apple-touch-icon.png`：七天。
4. HTML 与其他未列出的路径：不缓存，页面入口遵循源站 `no-cache`；关闭系统默认缓存条件，避免隐式扩展范围。

公开图片条件允许 `If-None-Match` 回源；新鲜 CDN 缓存可能直接返回 200 和图片内容，HEAD 请求绕过图片缓存，可用于核对源站 304。

缓存条件必须跳过 `private`、`no-cache`、`no-store` 和带 `Set-Cookie` 的响应，只缓存 HTTP 200。保留既有域名迁移及访问防护规则。验证时使用 GET 检查 `Content-Encoding`、`Cache-Control`、`ETag`、`X-Cache` 与 `Age`，重复请求同一完整 URL 确认命中，并以不同 `variant`/`v` 检查缓存隔离。私有请求及 HTML 应为 BYPASS；鉴权成功的私有图片还应保留 `Vary: Authorization`。

未版本化图标更新后，应精确刷新两个站点域名的图标 URL，避免旧节点缓存保留旧文件及旧响应头。

边缘回退时停用新增公开图片与图标条件、恢复原缓存选项及压缩开关；应用回退固定此前验证过的正式版本 tag。边缘缓存不会即时撤销已经缓存的公开图片，撤下公开内容后如需立即失效，应对对应完整 URL 执行刷新。

## 域名迁移提示页

`domain-migration.js` 包含独立 HTML 模板和 GoEdge 请求匹配逻辑。部署时在私有运维副本中替换 `migrationConfig`，真实主机名不写入仓库。

可将生成的 HTML 配置为 CDN 的静态页面响应（HTTP 200），无需运行服务端边缘脚本。客户端在 5 秒后通过 `location.replace` 前往新站，保留路径、查询参数和片段；导出链接保留在旧源并取消倒计时。页面没有应用 bundle、登录表单或 API 请求，使用 `no-referrer` 避免新站防盗链误拦截。

静态响应的匹配条件必须为 **AND**：

- 主机名为本次迁移的旧域名。
- 请求方法为 GET 或 HEAD。
- 路径不匹配 `^/(api|assets|media|canvas)(/|$)`。
- URI 不属于明确返回站内画布的登录恢复请求。

先在停用的独立分组中配置并核对条件；开启后验证旧登录页、新站、旧画布、API 和实际倒计时。停用重叠的立即跳转规则。回退时停用迁移分组并恢复原跳转规则，不删除旧域名绑定、证书或存储。

如果直接使用 GoEdge 边缘脚本，需要等待平台审核后才能生效；静态响应已启用时应保持脚本停用。只启用当前迁移所需的自定义规则，不引入额外全局规则。

验证命令：

```bash
cd frontend
node --experimental-strip-types --test tests/domain-migration.test.mjs
```
