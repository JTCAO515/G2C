# perf/ — 本地压测台（P1）

在本机用 **香港同一套 compose 和镜像** 起一个 api + worker + PostgreSQL 的副本，模型、高德、天气换成假服务，
用虚拟用户压它。**不连香港、不调真实模型和高德、不花钱。** 压测产物在 `perf/out/`（已 gitignore），用完即删。

## 和香港一致、不一致的地方

一致（原样跑，没有改一行产品代码）：
- 镜像由 `deploy/Dockerfile` 构建；容器内命令就是 `python -B -m deploy.hk.entrypoint api|worker|migrate`。
- 基础 compose 是 `deploy/hk/compose.yaml` + `deploy/hk/compose.local-pg.yaml`（只读根、`cap_drop ALL`、`mem_limit 768m`、
  `user 10001`、healthcheck、日志驱动都沿用）；`perf/compose.override.yaml` 只改宿主路径和 PG 镜像。
- PG17 走固定的 `/run/g2c-pg` Unix 套接字，`listen_addresses=''`，应用用 `cj_m1_runtime` 角色（`SupabaseTestDatabase` local_socket 模式）。
- 部署门禁（release.json、demo-schema52…62 标记、b2.json）、每请求 `ready()`、每事务 `runtime_transaction`、
  授权账本 SQLite + adoption.json、Demo 账号经 `demo_accounts.manage` 配置，全部走真实代码。
- 模型走真实的 asyncio+h11 原始 TLS 线（`_m4_wire`），高德走真实的 `_connect`/`_read_response`。
  假服务用 Docker 网络别名顶替 `dashscope.aliyuncs.com`、`restapi.amap.com`，镜像里多信任一张压测专用 CA（`Dockerfile.rig`）。

不一致（读数时要记住）：
- 宿主是 Apple Silicon，镜像是 `linux/arm64`；香港是 amd64。绝对数字不可直接比，**看相对关系和饱和点**。
- Docker Desktop 的磁盘和 fsync 与 ECS 云盘不同；授权账本每次外呼都 fsync，这一项在香港上可能更慢或更快。
- 没有 Caddy（TLS 边缘）；压测客户端在同一个 compose 网络里。
- worker 容器里加了 `sitecustomize.py`（`RIG_LIFT_LIMITS=1`），**只抬高授权账本的全局额度**
  （模型约 9987 次、高德 place 1200/route 600/weather 200 次、¥ 上限）。否则压测几分钟就撞额度，量不出别的东西。
  账本的加锁、fsync、anchor 重写、逐次准入仍是原样。
- 配额：Demo 每人每天 400 问，压测每人每轮远低于它。
- Lio 的模型调用是严格结构化解析。假模型按请求里的 JSON schema 生成最小合法实例，并补上城市和天数的原文引用；
  行程规划场景走「讨论预览」路径（intent=plan），**不含完整的行程卡生成与保存**。需要时再扩。
- 假服务延迟默认：模型首包 700ms（对数正态）、20 块 × 30ms；高德 140ms；天气 180ms。基线出来后按 `coord/perf-baseline.md` 校准。

## 用法

```sh
# 1. 一次性：CA 和镜像
. scripts/env.sh && uv sync --locked --group dev
.venv/bin/python perf/gen_ca.py
docker build --platform=linux/arm64 -f deploy/Dockerfile -t g2c-perf-base:local .
docker build --platform=linux/arm64 -f perf/Dockerfile.rig --build-arg BASE=g2c-perf-base:local -t g2c-perf:rig perf/.rig/ca

# 2. 之后改了代码想复测：用任意检出重建镜像（同一个 deploy/Dockerfile）
sh perf/build.sh /path/to/checkout

# 3. 一轮：重置栈、灌 256 个 Demo 账号、采样、压测（约 4 分钟）
sh perf/matrix.sh u50 50                       # 50 个用户，默认混合
RIG_POOL=8 RIG_WORKERS=4 sh perf/matrix.sh u50-tuned 50
RIG_EXTRA="CJ_SOME_SWITCH=1" sh perf/matrix.sh u50-fix 50

# 4. 看结果
python3 perf/report.py
sh perf/run.sh down                            # 用完删栈和卷
```

可调旋钮：`RIG_DUR` / `RIG_WARM`（压测秒数，默认 120/20）、`RIG_BUDGET_RO=:ro`（故障注入：worker 的账本目录只读，所有 run 抛 OSError）、`RIG_POOL`（`CJ_BETA_DB_POOL_SIZE`）、`RIG_WORKERS`（`CJ_WORKER_SCOPE_CONCURRENCY`）、`RIG_EXTRA`（候选修复的开关）、
`RIG_API_CPUS` / `RIG_WORKER_CPUS` / `RIG_API_MEM` / `RIG_WORKER_MEM`；
假服务延迟和错误率运行时可调：`--fakes-config '{"model":{"first_ms":1500,"error":0.05},"amap":{"ms":400}}'`（`matrix.sh` 的额外参数会传给 loadgen）。

## 场景

虚拟用户闭环：发一条消息 → 每 2 秒轮询 `/v1/lio/timeline`（App 的 `LioTimelineService` 同样 2 秒）→ 完成后「想」一会儿再发下一条，
并读一次 timeline（打开 App 的读路径）；另有每秒一次 `/health/ready`。默认混合：普通问答 50%、行程规划 20%、地点工具 20%、天气工具 10%。
每个场景记录提交延迟、首个可见文字、完成时间、错误原因；采样器记录容器 CPU/内存、PG 会话数、待处理 run 数、锁等待。

压测 CA 有效期 60 天，过期后删掉 `perf/.rig/ca` 重新 `gen_ca.py` 并重建镜像。

## 2026-12-02 新增
- `RIG_HK2CPU=1`：把 api、worker、PG 绑到同 2 个 CPU（模拟香港 2 vCPU 整机，不给单容器设 CPU 配额），假服务和压测客户端放在别的核上。
- `RIG_PG_MAXCONN`：压测 PG 的 `max_connections`（默认 100）。
- `perf/rig/site/sitecustomize.py` 的 what-if 开关（只在压测镜像里）：`RIG_WHATIF_CACHE_VERSIONS`、`RIG_WHATIF_PEAK`、`RIG_WHATIF_POOL`、`RIG_WHATIF_MAX_CONC`，用来在写代码前估算一个修法的收益。
- 假模型：用户说「prefer quieter …」时，记忆提取会返回一条长期偏好候选，用来测试带记忆标签的时间线。`perf/rig/timeline_equiv.py` 用于比较开关开、关两种情况下时间线 JSON 是否逐字相同。
