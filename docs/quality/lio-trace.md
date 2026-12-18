# Lio 每轮追踪（E-1，#2646）

构建 100 [#2639](https://github.com/JTCAO515/G2C/issues/2639) 的 E-1。目标：每一轮 Lio（旧链路和构建 100 的新链路）送给模型的完整输入、模型输出、工具调用和结果、代码侧检查结果，都能按 RUN 回看，供错误分析（E-4 [#2649](https://github.com/JTCAO515/G2C/issues/2649)）使用。JT 定：追踪和评分工具自托管，真实对话先去标识。

## 1. 选型：自建一张表，不部署第三方追踪平台

2026-12-09 读过三家 LICENSE 原文和自托管文档：

| 方案 | 许可证（原文） | 自托管需要的资源 | 结论 |
|---|---|---|---|
| Langfuse | 仓库根 LICENSE：`ee/`、`web/src/ee/`、`worker/src/ee/` 目录外为 MIT（Copyright ClickHouse, Inc.），`ee/` 内为商业许可 | 7 个服务：web、worker、PostgreSQL、ClickHouse、Redis/Valkey、S3 兼容存储（MinIO）等；官方建议单机至少 4 核、16 GiB 内存、100 GiB 磁盘 | 许可可用，但要在香港新增 ClickHouse、Redis、对象存储，超出现有 ECS 规格，属新增云资源和费用 |
| Arize Phoenix | Elastic License 2.0（不是 OSI 开源；禁止作为托管服务提供给第三方） | 单容器，SQLite 或 PostgreSQL ≥ 14；遥测与外部资源默认开启，需 `PHOENIX_TELEMETRY_ENABLED=false` 等关掉；官方未给资源数字 | 许可对内部使用可行，但默认外联；要再开一个对外端口和登录面 |
| Opik（Comet） | Apache-2.0 | MySQL、Redis、ClickHouse、ZooKeeper、MinIO 加后端和前端；docker compose 只用于本地，生产要 Kubernetes；未给资源数字 | 组件最多，香港单机放不下 |

结论：在现有香港 PostgreSQL 里加一张表（迁移 0069），写入、打码、清理、查看全部在本仓库代码里，不新增服务、端口、云资源或费用，不外联。字段按 OpenTelemetry GenAI 的常见划分（输入、输出、工具、耗时、状态）组织，日后如果改用上述平台，可以用 `export` 子命令导出的 JSON 行回灌。

## 2. 记录什么

表 `cj_lio_turn_trace`，一次调用一行：

- `kind`：`model`、`tool`、`memory`（计量出口的三类调用），`check`（代码侧检查，例如事实核对），`note`（上下文说明、决定）。
- `name`：计量出口的 registration id（如 `model.answer`、`tool.lio_poi2.1`），或 `record()` 传入的名字。
- `chain`：`old`（现有 Lio 链路）或 `new`（构建 100 新链路，见第 6 节）。
- `input`：送出的完整请求 JSON（系统提示词、消息、工具清单、参数），打码后存。
- `output`：流式输出拼接后的文本（JSON 则存为 JSON），打码后存。
- `status`：`ok`、`closed`（调用方提前关流）、`error:<异常类名>`，检查可用 `pass`、`fail`。
- 模型调用的 token 数：`input_tokens`、`output_tokens`、`cached_tokens`（输入里命中缓存的部分）、`reasoning_tokens`（输出里的思考部分）。不知道时为空。P4 和 M3P5 会用到这几列。
- `started_at`、`duration_ms`、`attempt_id`（与计量账本对应）、`meta`（输入字节数、输入 SHA-256、输出字符数、块数、首块毫秒、各类打码计数、是否截断）。
- `run_id`、`conversation_id`、`message_id`，外键指向该 RUN 的 `cj_message_receipt`。

接入点：`cj_usage.registered_exit.RegisteredExit`。旧链路所有模型、工具、记忆外呼都经过它，所以旧链路不用改任何调用方，也不碰 c0 快照里的文件。请求路径只复制引用、放进有界队列；打码和写库在后台线程 `g2c-lio-trace` 完成。队列满则丢弃并记 `LIO_TRACE_DROPPED`；写失败记 `LIO_TRACE_WRITE_FAILED`，整批失败会逐行重试，一行坏不拖累同批。追踪出任何错都不影响旅客拿到的回答。所有日志只有代码和计数，不含内容。

## 3. 打码规则（`cj_trace.redact`，版本 `lio-trace-redact.1`，写在每行 `redaction` 列）

写库前打码，表里从不落原文：

1. 按键名整值替换（键名不分 snake_case、camelCase、kebab-case，例如 `phoneNumber`、`date-of-birth`）：邮箱、电话（含 tel、wechat、whatsapp）、证件（护照、身份证、签证号等）、生日、住址键（home_address、street_address、residential_address）、健康（过敏、病情、用药、行动不便、饮食限制、safety_critical 等）、行程私密键（同行人、儿童年龄、travel_info 等）。值换成 `[email]`、`[phone]`、`[id]`、`[birth]`、`[address]`、`[health]`、`[trip_private]`。
2. 坐标保留 2 位小数（约 1 公里）。范围包括：坐标键（lat、lng、lon、latitude、longitude，数值或数字字符串），值为两个数的 location、coordinates、center、position，以及文本里的经纬度对（“经度,纬度”或“纬度, 经度”都算）。
3. 文本内：密钥（`sk-…`、`Bearer …`）→ `[secret]`；邮箱 → `[email]`；带标签的证件号、18 位身份证号、护照形号码（1–2 个字母加 6–9 位数字，不分大小写）→ `[id]`；经纬度对保留 2 位小数；过 Luhn 校验的 13–19 位数字串（银行卡）→ `[card]`；其余 8–15 位数字串 → `[phone]`，16–19 位 → `[number]`（日期、年份区间、营业时间区间除外；紧贴中文的数字也会识别）。
4. 含健康词的整句 → `[health]`。这条故意放得宽，“wheelchair accessible”“孕妇免票”这类公开信息也会被打掉。有人说出自己信什么（“I am Muslim”“我们全家都是穆斯林”），或说自己守宗教饮食（“only eat halal”“keep kosher”“只吃清真”），整句 → `[religion]`。回民街、清真寺、天主教堂、犹太难民纪念馆这些地名，以及“礼拜天”，都不打码。
5. 新链路的安全画像（`safety_profile`：清真、忌口、过敏、行动与出行限制）整块打码；`halal`、`diet_allergy`、`mobility` 三项约束检查只要有命中码，整条检查记录打码。系统提示词里的约束文字仍只按上面的整句规则处理。

所有正则都有长度上限，再恶意、再长的输入（例如一兆个空格）也只花线性时间，不会卡住写线程。NUL 字符会被去掉。

已知识别不到：人名、自由文本里的住址、不足 8 位的本地电话号码、列表之外的健康或宗教说法。所以追踪仍按个人数据管理（第 4 节），只开给受邀测试账号。

## 4. 存放、保留与删除

- 位置：香港现有 PostgreSQL，与业务表同库，不出境、不出机器。
- 保留：30 天。`created_at`、`expires_at` 由数据库触发器写入，写入方不能指定；worker 的追踪线程每小时清空一次过期行的内容（`input`、`output`、`meta`，开关关着也清；编号、名称、状态、耗时、token 数随 RUN receipt 保留，账号删除时级联删除），不占 worker 主循环。写入队列最多 1024 条或 64 MiB，满了就丢弃新行。查看只显示未过期且未清空的行。镜像恢复会重新打戳，过期时间最多顺延恢复耗时。
- 删除账号：账号清理删除 RUN 的 receipt 时，追踪行随外键级联删除，不需要新的清理钩子（PG 测试用清理角色验证过）。
- 删除单条记忆时，[删除服务](../../backend/memory_withdrawal/cj_memory_withdrawal/erasure_service.py)在首次冻结删除的同一事务中调用 `cj_trace.erase_scope(cur)`，清空当前账号全部追踪行的 `input`、`output` 和 `meta`。删除前已开始的 RUN 不能再补写旧内容。按 [#3298 的决定](https://github.com/JTCAO515/G2C/issues/3298#issuecomment-7791981752)，清空后的行和计量元数据保留到账号注销。
- 构建 101 没有清空全部对话历史的服务端操作。该路径的事务接入与 PG 验收仍由 [#2731](https://github.com/JTCAO515/G2C/issues/2731) 跟进。该票关闭前只允许对 JT 的测试账号启用追踪。
- 运行时角色 `cj_m1_runtime` 只能为当前绑定的账号插入（退役账号拒绝），只能读 `id`、`scope`、`expires_at`、`erased_at` 四列，读不到内容列；它没有 DELETE，唯一能做的改动是把本账号或已过期行的内容清空（触发器拒绝其他任何改动，清空时间由数据库写入）；任何角色都不能 TRUNCATE。

## 5. 开关（只在 worker.env，默认关）

- `CJ_LIO_TRACE`：`1` 开，缺省或 `0` 关，其他值视为关并记 `LIO_TRACE_SWITCH_INVALID`。
- `CJ_LIO_TRACE_SUBJECTS_JSON`：要追踪的账号 subject 的 JSON 数组；恰为 `all` 表示全部账号。缺省或空表示谁也不追踪。

代码每次调用都读进程环境变量；香港改 worker.env 后，要重启 worker 才生效。建议先只开 JT 的测试账号。

## 6. 构建 100 新链路怎么接（M 线）

- 新链路的模型、工具、记忆调用只要走计量出口，就会自动记录，不用写代码。registration id 以 `model.harness.`、`tool.harness.`、`memory.harness.` 开头的记为 `chain='new'`；其他前缀可以在启动时调 `cj_trace.declare_new_chain('<前缀>.')` 声明。
- 不经过计量出口的检查或说明，一行接入：

  ```python
  cj_trace.record(binding, 'check', 'harness.facts', input=claims, output=verdict,
                  status='pass' if verdict.ok else 'fail')
  ```

  `binding` 是该 RUN 的 `cj_run.core.Binding`；名字以 `harness.` 开头即记为新链路。开关关着时这一行什么都不做，也不会抛异常。
- token 数：在计量出口那次调用上调 `cj_trace.attach_usage(call, input_tokens=…, output_tokens=…, cached_tokens=…, reasoning_tokens=…)`（`call` 是 `_PreparedCall.trace`，没被追踪时为 None，调用不做任何事），或者在 `record(..., usage={...})` 里传入。从供应商返回里读出这些数（含缓存命中）由 M 的接线 #2687 负责，E-1 只提供列和写入口。

## 7. 查看（只读）

```bash
python -m cj_trace.view --conninfo-json PATH runs --hours 24
```

香港由 C9 在 worker 镜像里跑：`python -B -m deploy.hk.lio_trace runs --hours 24`，还有 `run <run_id> [--html FILE]`、`conversation <id> [--html FILE]`、`export --hours 24`。连接用 operator（集群超级用户，与 `memory_sensitive_count` 相同），在 READ ONLY 事务里读；看不到全部账号的角色会被拒绝，避免把“读到 0 行”误当成“没有追踪”。账号只显示 SHA-256(scope) 的前 12 位。

## 8. #2646 关闭条件

- [L0] 选型：本文第 1 节，已读三家 LICENSE 原文并写明资源。
- [L1] 本地落库可按 RUN 回看：`backend/trace/tests/trace_pg.py`（`scripts/pg_suites.py lio_turn_trace`）用真实 runtime 连接写入，并用查看命令读出 RUN、会话和 HTML。
- [L1] 写入时打码、注销账号时级联删除，见上述 PG 测试及 `backend/trace/tests/test_redact.py`。删除单条记忆时清空追踪内容的 [PG 验证记录](https://github.com/JTCAO515/G2C/issues/2731#issuecomment-7776986018)仅覆盖该操作。清空历史仍未验收，见第 4 节。
- [L2 → #32] 香港部署后，用 JT 测试账号开开关问一轮，C9 用 `runs` 和 `run` 读回，去敏摘要贴回 #2646。
