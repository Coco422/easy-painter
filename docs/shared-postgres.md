# 共享 PostgreSQL 维护与上线检查

## 事实来源与适用范围

生产拓扑依据 2026-12-10 的仓库外交接文件 `painter-handoff.md`，并经同日生产 Compose、数据库 ready 与应用 readiness 核验。实际地址、部署路径、账号、网络及凭证保留在受保护的服务器配置和私有运维文档中。

- 交接报告：生产数据库由项目内 PostgreSQL 16 迁入独立共享 PostgreSQL 17，原业务数据库和项目专属账号保留；账号已取消超级用户、建库和建角色权限。
- API、worker、dispatcher 与 Flyway 均连接共享数据库；连接信息仅在生产配置中。交接时应用仍固定正式版本 `v0.25.0`，此次基础设施迁移没有发布应用版本。
- 服务器 `compose.yml` 已移除旧 `postgres` 服务。`compose.shared-postgres.yml`、`compose.sh` 和 `database.sh` 由服务器维护，仓库尚未提供这些文件；日常 Compose 操作统一通过服务器的 `./compose.sh`。
- 旧 PostgreSQL 16 容器与数据目录仅是迁移时刻副本，restart policy 为 `no`；不要启动、当作当前恢复点或向其中恢复共享库数据。

## 源码支持与部署门禁

仓库脚本按生产 `.env` 的 `EASY_PAINTER_DATABASE_MODE` 选择路径：未设置或为空时默认为 `standalone`，`external` 启用共享数据库支持；未知或重复的模式值直接失败，不执行 `.env` 中的 shell 内容。`.env.example` 保持独立数据库默认值，不应覆盖生产 `.env`。

| 入口 | 独立数据库模式 | 外部数据库模式 |
| --- | --- | --- |
| `deploy/compose.yml` | 默认包含 PostgreSQL 16 | 必须叠加服务器 `compose.shared-postgres.yml`，用 `!reset` 移除本地库与迁移依赖 |
| `scripts/deploy-production.sh` | 使用 Compose 内的 `pg_dump` / `pg_restore` | 使用服务器 `database.sh ready/dump/verify`；所有新旧 Compose 调用均叠加同一覆盖文件 |
| `scripts/backup-production.sh` | 原异机入口、数据库与 RustFS 策略保留 | 自动读取远端模式，数据库经 helper，存储健康检查经 `compose.sh`，另存覆盖文件和两个 helper |
| `scripts/production-config.py` | 安全读取模式 | 校验渲染后的新旧 Compose 及现有数据库网络，不输出配置或凭证 |
| `.github/workflows/container-images.yml` | CI、镜像、Release 与正式 tag 部署门禁保留 | bundle 另包含校验器，服务器覆盖文件与 helper 不由 bundle 提供或替换 |

生产服务器需要 Python 3.10+ 标准库及支持 `!reset` 和 `config --format json` 的 Docker Compose。停服前校验候选配置：无本地 `postgres` 服务或其他 PostgreSQL 镜像服务；API、worker、dispatcher 与 Flyway 的目标库及项目凭证一致且不变；只有这四个服务接入原项目唯一外部数据库网络，网络必须已存在且为 internal。不会通过应用发布创建共享实例、数据库、账号或跨项目网络。

校验、外部数据库 ready、镜像拉取、数据库导出与完整归档验证均在停服前完成。拉取后还以候选迁移镜像运行只读的 `flyway info`，验证实际项目凭证与网络连通性，不以具有维护权限的 helper 检测代替应用连接验证。旧配置、覆盖文件和 helper 写入权限受限的部署快照；覆盖文件与 helper 若在预检期间变化，也在停服前退出。之后才排空 worker、替换应用基础 Compose、执行 Flyway 并检查 API/worker/nginx readiness。服务器文件保留原样，失败不会自动降级 schema。

**发布边界：** 本地源码适配与模拟验证不代表生产已经更新。`v0.25.0` 的旧脚本仍不支持共享库，不要重跑它或绕过备份门禁；须先合入适配代码，按流程发布包含适配的新正式 tag，再验证生产 CD。CI 和镜像构建成功也不代表生产验收完成。

## 临时维护与备份

以下是已授权维护时的服务器操作参考。先进入私有运维文档指定的部署目录：

```bash
./compose.sh ps
./database.sh ready
umask 077
PAINTER_DUMP_PATH=/path/to/protected/easy-painter.dump
./database.sh dump > "$PAINTER_DUMP_PATH"
./database.sh verify < "$PAINTER_DUMP_PATH"
```

`verify` 从 stdin 完整验证归档；不要将目录清单或仅生成校验和视为完整归档验证。导出包含业务数据，输出路径须受保护。数据库访问由服务器 helper 隔离，不把共享数据库管理员密码加入应用配置或 GitHub Secrets。

交接报告共享数据库已有独立 timer 执行每日同机备份；该备份不包含 RustFS，不能替代异机完整备份，也不能据此认定原异机任务迁库后仍成功。RustFS 继续使用原硬链接增量策略，Redis 不恢复。适配后的异机入口会保存生产 `.env`、Compose、服务器覆盖文件与两个 helper；是否已在原备份环境安装新版入口并成功运行，仍需另行核验。

共享 PostgreSQL 恢复应按服务器侧数据库基础设施手册，在隔离的兼容 PostgreSQL 17 环境制定并验证流程；仓库独立 PostgreSQL 16 的恢复命令不适用于当前生产。不要向共享实例执行集群级覆盖或影响其他项目。

## 本地验证与待上线项

```bash
bash -n scripts/deploy-production.sh
bash -n scripts/backup-production.sh
python3 -m unittest discover -s scripts/tests -v
```

测试使用合成配置、fake Docker/SSH 和临时目录；备份回归运行真实 rsync，验证硬链接、保留策略与失败时不更新 `latest`。Compose 预检另用真实 CLI 合并合成覆盖文件，不连接 Docker daemon 或生产数据库。CI 同样运行这些检查；无真实 PostgreSQL 17 归档恢复演练时，不能声称灾难恢复已验收。

- 源码已覆盖：独立模式、外部模式、缺少覆盖文件/helper、外部库或网络不可用、备份与迁移失败、覆盖文件保留，以及候选库连接/网络错误。
- 原异机入口更新需将同一版本的 `backup-production.sh` 与 `production-config.py` 放在同一目录，保留原私有环境参数与 timer；无需把管理员密码加入 Secrets 或备份机环境。
- 上线顺序：合入、发布包含适配的新正式 tag、生产 CD 验收、原异机入口安装与成功快照核验。实际进度以私有部署和备份记录为准；隔离 PostgreSQL 17 恢复演练仍须单独验收。

发布与恢复的一般流程见 [自动部署](continuous-deployment.md) 和 [备份与灾难恢复](backup-and-disaster-recovery.md)；共享数据库环境须优先遵守本页限制。
