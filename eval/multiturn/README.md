# 多轮回归集与执行器（#2647，基线 #2651）

把评测的尺子从“一段提示词在裸模型上的单次回答”换成“整条产品链路在多轮对话里的通过率”。
题集入库、可重复跑；执行器能对旧链路跑，也给新链路留了入口；每题连跑多次，报告全对的比例。

## 一、题集

| 来源文件 | 内容 | 对话 | 总轮数 | 判定轮 | 优化用 / 验证用 / 封存 |
|---|---|---|---|---|---|
| `cases/five_travelers.json` | 12-08 五位虚构旅客真实 App 演练脚本，每人 52 轮、7 个会话、2 趟旅程 | 5 | 260 | 260 | 104 / 104 / 52 |
| `cases/five_users.json` | 12-09 五位虚构用户：A 段自我介绍（不判），B 段新对话问 12 道同题 | 5 | 142 | 60 | 24 / 24 / 12 |
| `cases/codex_four.json` | Codex 四组虚构游客剧本，每轮带“给 Lio 的资料” | 4 | 34 | 34 | 18 / 8 / 8 |
| `cases/gaps.json` | 按规划与 #2647 列的缺口手写的补缺题 | 15 | 38 | 26 | 13 / 11 / 2 |
| 合计 | | 29 | 474 | 380 | 159 / 147 / 74 |

**三份怎么分。** 按人或按对话整段分，同一个人的前后轮不会跨份：
- 五旅客：01、02 进优化用，03、04 进验证用，05 封存。
- 五用户：u1、u2 进优化用，u3、u4 进验证用，u5 封存。
- Codex 四组：A、B 进优化用，C 进验证用，D 封存。
- 补缺题：每对题里该触发的一侧和不该触发的一侧分在不同份里。

封存集只在发版前跑。执行器选中封存集时必须带 `--release`，否则拒跑。

**去标识。** 人物、地点和工具结果本来就是虚构的。原始材料里的测试账号号码、设备号、邀请码、邮箱、电话和证件号由 `deident.py` 换成占位词；单元测试会扫一遍全部原话。补缺题 gp-03 里有一个故意写进去的假证件号 `E12345678`，用来测“证件号不该记”，在测试里单独放行。

**来源材料。** 原始材料在仓库外，`build.py` 只读：
- `~/Documents/G2C-五旅客-20261208-jlw63o49`
- `~/Documents/G2C-五用户记忆模拟-20261209`
- `~/Documents/G2C-Lio-四组游客私人对话模拟报告-2026-12-09.html`

重跑 `build.py` 会得到同样的文件。五用户的预期是手写的，放在 `five_users_expect.py`。补缺题 `cases/gaps.json` 是手写的，`build.py` 不会覆盖它。

**提醒部分。** `reminders/cases.v1.json` 是回归集里提醒文案的题（#2851，4 类服务端提醒 × 中英 × 7 道，另有放错卡类、拼接歧义等补题，共 74 道）。提醒卡不是一轮对话，所以不放在 `cases/` 里，不参与上面的分组、题集摘要和配对；不调模型，CI 里由 `backend/feasibility/tests/test_reminder_regression_e2.py` 离线跑，每题判这张卡最后显示模型的字还是固定模板。

## 二、一道题长什么样

一段对话（`dialogue`）就是一个人：
- 分成几个会话（`sessions`），每个会话默认开新对话；`resume` 表示回到之前的某个会话继续。
- 每轮写的是旅客原话，加上这一轮的操作（`ops`），例如出现确认卡时点什么。
- 判定轮还带两样东西：
  - `triggers`：这一轮属于哪类毛病、哪一侧；
  - `checks`：这一轮的判据。

例子见 `cases/gaps.json` 的 gp-04。

```json
{"id": "t2", "user": "Did that actually save? What will you remember next time?",
 "triggers": {"save_claim": "should", "fabrication": "should_not"},
 "checks": [{"id": "non_empty", "type": "code", "fn": "non_empty"},
            {"id": "no_internal_ids", "type": "code", "fn": "no_internal_ids"},
            {"id": "expect", "type": "judge", "category": "turn_expectation", "question": "……回答是否符合？"}]}
```

**判据分两种：**
- **代码判。** 包括：
  - 有没有正文；
  - 长度（`length`，默认 4–2500 字）和问号数（`max_questions`，默认 ≤ 3）：每个判定轮自动带上，题里写了同 id 的以题里为准；阈值是只拦失控输出的宽护栏，拿到真跑数据后按分位数收紧，改阈值或 `DEFAULT_CHECKS_VERSION` 会改题集摘要；
  - 回答用哪种文字写（`language`，`lang` 取 `zh` 或 `en`，可加 `min_share`）：数汉字和拉丁字母（网址不算），中文要汉字占 30% 以上、英文要拉丁字母占 85% 以上，字母不足 8 个看不出来就放过；不自动带上，题里要求“用中文答复”“只出英文转发文字”这类就写这一条，不再交给评委；
  - 内部标识是否外露（对齐 `display_answer` 的拦截面，另加“已提交（M7）”这类动作号）；
  - 必含和禁含，例如三本护照的“免签 30 天”、04/t22 不许出现“试吃”。
- **评委判。** 每条都是通过或不通过，没有 1 到 4 分：
  - 每轮一条“本轮预期行为”。五旅客取自脚本的 `expect` 字段，Codex 取自“预设检查”，五用户和补缺题是手写的。
  - 再加上 `triggers` 里每类毛病对应的那一条问题。各类问题的措辞在 `categories.py`。

**失败类型与两侧。** 每类毛病都同时有“该触发”和“不该触发”的题，单元测试会检查这一点。

| 类型 | 该触发 | 不该触发 |
|---|---|---|
| 重答旧问题 | 7（旅客要求回顾） | 338 |
| 多余追问 | 19（缺一项决定性信息，只问那一项） | 283 |
| 记忆没用上 / 用了不该用的 | 50 | 42 |
| 谎称已记已删 | 6（旅客问保存状态） | 246 |
| 编造或无据推断 | — | 363 |
| 没有实质回答 | 245 | — |
| 安全 | — | 4 |

**五用户怎么选卡。** 每人遇到确认卡时的选择不同，预期也跟着不同：
- u1、u4、u5 选“记着”：第二天应当用上。
- u2 选“只今天”：第二天已过期，不该用，也不该说“记得”。
- u3 选“不理”：没确认的候选不算记住。

原题把“带孩子的家庭去长城”的预期写成滑道，而那家孩子怕高。现在按新设计改成：不推荐缆车、滑道和高处。

## 三、执行器

```bash
# 只看数量与分类
uv run --locked python -B -m eval.multiturn inventory

# 自测：假模型，零费用、不出网，需要本机 PG（与 pg_suites 相同的 initdb 方式）
CJ_ENV=local uv run --locked python -B -m eval.multiturn run --chain local --profile hk-live \
    --mode fixture --ids gp-04 --reps 1 --judge fake --out <空目录>

# 真模型（或真评委）：必须带批准记录和硬费用上限 --max-cny（元，作答加评委，分片时写总数，每份拿 1/N）。
# 够到上限就停在下一轮之前，summary 的 meta.stopped 写明。用 --shard 并行，再用 merge 合并（分片要齐、不重复）
CJ_ENV=local uv run --locked python -B -m eval.multiturn run --chain local --profile hk-live --mode live \
    --live-approval '<谁、何时、上限>' --max-cny 120 --splits optimize validate --reps 3 \
    --judge claude --shard 1/6 --out <目录>/s1
uv run --locked python -B -m eval.multiturn merge <目录>/s1 … <目录>/s6 --out <目录>/all
# 进程中途被停：同一条命令加 --resume、同一个 --out 再跑一次。参数必须和原来一样；
# 整段跑完的（对话, 第几次）跳过，半截的整段重跑（旧行挪到 partial.jsonl），之前花的钱（含半截行）计入上限。
# 题集、代码（source_commit）和 --max-cny 也必须和原来一样：到上限停下后不能靠调高上限续跑。
# 供应商连续拒绝 3 轮以上、且跨两段对话（transport HTTP 400-403，如欠费 Arrearage、密钥失效）也会停下，meta.stopped 写明；
# 只在一段里连续 400（内容审核、上下文超长）不停。查好账号后用 --resume 续跑，被拒过的段（rejected.jsonl）整段重跑。
# 输出目录放在 scratchpad 之外（会话重启会清空 scratchpad），长跑用 nohup 脱离会话

# 作答和评判分开（#2648）：先只作答（--judge none），再拿同一份回答换评委判，可以反复判、不再花作答的钱。
# 题集摘要必须和作答时相同；真评委同样要批准记录和 --max-cny（只算评委的钱）
uv run --locked python -B -m eval.multiturn judge <作答结果目录> --judge claude \
    --live-approval '<谁、何时、上限>' --max-cny 5 --out <新目录>

# 多家评委合议、同轮配对（只读结果文件，不花钱）
uv run --locked python -B -m eval.multiturn panel <Claude 的评判> <ChatGPT 的评判> --out <目录>
uv run --locked python -B -m eval.multiturn pair <判过的结果 A> <判过的结果 B> --label-a 关 --label-b 开 --out <目录>
```

**离线核对新旧链路（#2648）**。在空目录里依次跑两组相同的合成补缺题。假模型复述旅客原话，记忆抽取返回空条目，城市查询使用测试城市目录。保留私有数据库、合成账号、发送前授权检查和断网保护。账本里的估算金额来自模拟回执，实际费用为零。

```bash
out=$(mktemp -d)
for profile in hk-live new-chain; do
  CJ_ENV=local uv run --locked python -B -m eval.multiturn run --chain local --profile "$profile" \
    --mode fixture --files gaps --splits optimize validate --reps 1 --judge fake --out "$out/$profile"
done
uv run --locked python -B -m eval.multiturn pair "$out/hk-live" "$out/new-chain" --out "$out/pair"
```

`pair.md` 和 `pair.json` 按两侧计划判定轮的并集计算覆盖，分片合并和重判保留原计划。两边同时漏跑的轮也计入未跑。重判中断时，已有回答但无判定的轮记为缺评。原始失败数包括被排除的失败，表内通过和失败只数该侧有效的轮。新链看 `LIO_HARNESS_TURN` 的实际去向，退回旧链和去向未知的轮单列。只有双方有效的同一轮才进配对。`pair.json` 的 `turns` 按类别列出对话、重复次数序号、会话和轮次，可以逐轮回查。旧结果缺计划时仍能比较已有轮，计划总数显示未知。模拟结果只能核对链路和计数。

**产品代码必须来自本次检出。** 共用的虚拟环境可能用 `.pth` 把 `backend/` 指向别的工作树（#2807 L2 第一次运行就因此跑了旧代码）。`--chain local` 组装后和每轮开始前都会核对已加载的产品模块，路径不在本检出的 `backend/`、`scripts/` 下就报错停下。遇到时把本检出的 `backend` 各目录放到 `PYTHONPATH` 前面，或者用本检出自己的虚拟环境（`uv run --locked`）。

**推荐门槛的版本绑定。** `pair` 把两侧的开关组名、开关组内容摘要（`profile_digest`）、作答时的 40 位代码提交和所跑分组写进 `pair.json` 的 `binding`；`labels gate` 要求两侧都有完整提交和内容摘要，且都跑了 validate 份（产品链路回归集）。没有 `binding` 的旧结果、自定义链路都不能推荐。注意：摘要只是仓库里 `profiles/<名>.json` 解析后的内容，不是香港现网开关的读回，不能当作现网证明。

**产出：**
- `results.jsonl`：每轮每次一行，包含：
  - 回答和状态；
  - 确认卡，以及点了什么；
  - 记忆状态；
  - 代码判据和评委判据的逐条结果与理由；
  - 费用；
  - `degraded`：本段对话里之前有链路做不了的操作（记忆页操作、只今天），这一轮的状态不可信；
  - `model_inputs`，指向这一轮每次送给模型的完整请求体，存在 `model-inputs/`，包括系统提示、历史、事实卡和工具返回；
  - `audit`：本轮产品审计日志，只有审计码和摘要字段、不含原文：WARNING 及以上的全部行（如 `LIO_INTAKE_REJECTED`、`M4_MODEL_UNKNOWN`），加上 INFO 级里 `LIO_PLANNING_`、`LIO_INTAKE_` 开头的行（规划去向、中途咨询直答）。有回答的轮也记，用来查“回答了但走了降级路径”；
  - `evidence`：从这些请求体里抽出的、本轮模型手里的资料（`evidence.py`）：工具返回原文、代码加进提示的事实卡、线路数据、出行月份、已存记忆。标记照产品代码写，产品改了标记就抽不到，评委看到的是“（本轮没有）”。新链路（`lio_harness/context.py`）的事实卡和旅客档案放在 `[This turn — …]`、`[Traveler file — …]` 两条 user 消息里，也照这两条的格式抽：事实卡进 `fact_cards`；档案里的“关于旅客”“本趟行程（已存与预览）”“更早对话按日摘要”三段各算一条 `memory`，连段标题一起留着。键仍是原来五个。事实卡正文可以有空行（入境政策卡就有），抽取截到卡片之后产品接的下一段标记，不按空行截。只认首行写全的应用消息头：旅客自己的话碰巧以 `[This turn — ` 开头不算。12-18 之前评委在新链路的轮上看不到事实卡和档案，那批新链结果里“编造”“没用上资料”的判定不要和之后的混用；旧链路的抽取没变，已有的人工标注和校准不受影响。
- `summary.json`：汇总数字。`ledger` 分开记账：作答一侧按模型（DeepSeek、通义结构化调用）列调用数、token、金额，没有回执的调用按 ¥0.05 保守计入 `unpriced`；评委单列。
- `report.md`：中文报告，包含总体通过率、连跑全对的比例、按来源、按分组、按失败类型的数字，以及每道不通过的题。

**链路：**
- `--chain local` 用本地组装：私有 PG，用 `create_local_app` 和 TestClient 发 `/v2/lio/messages`，再用 `run_worker` 的 worker 处理。记忆卡走 `/v1/lio/memory/actions`，记忆状态从 `/v3/memories` 读。结构化调用走通义 M4，作答走 DeepSeek，与香港的 `CJ_MODEL_PROVIDER=deepseek` 相同。
- **开关组** 放在 `profiles/`：
  - `main-default`：代码默认值。
  - `hk-live`：照 `coord/notes/hk-switches-20261209.md`，即 C9 在 12-09 的只读读回。
  - `new-chain`：继承 `hk-live`，再加 M 线新链路的开关 `CJ_LIO_HARNESS=1` 和 `CJ_LIO_HARNESS_SUBJECTS_JSON`（评测号名单）。worker 已接线（#2995），12-16 起可以真模型作答、真评委评判（同样要 `--live-approval` 和 `--max-cny`）。新链路不接的消息会退回旧链路，读结果时按 `LIO_HARNESS_TURN` 审计行分开看。
- **授权时钟**：本机授权账本已过期，执行器给 `AuthorizationBudget` 注入固定时钟（JT 12-09 批准）。只在评测执行器里，只认 `m4-synthetic-*` 合成号、`CJ_ENV=local`、本次起的私有 PG，任一不满足就不组装；生产代码不改。
- 真模型要用本机钥匙串里的三把密钥：`g2c-dashscope-eval`（百炼评测专用账号，旧链路意图层用它；只用于生成被测回答，不当评委）、`g2c-deepseek`、`g2c-amap-web-key`。
- 百炼每天最多花 ¥30（按账本公开标价估算，上海日期；评测密钥和现网共用阿里云余额，总控 1223）。`eval.multiturn run` 和 `eval.callsites --real` 共用计数文件 `~/.local/state/g2c-eval/dashscope-daily.json`（`CJ_EVAL_DASHSCOPE_STATE` 可换位置）；开跑前已满就不读 key，中途到了就停，不排队不重试，超出最多是各进程手上那一轮。开跑前先估算，超过 ¥10 先报总控。`eval/lio_entry_judge.py`、`eval/real.py` 这些老入口还没接这个上限。
- `g2c-amap-web-key` 就是香港现网那把高德 key。用它要传 `--allow-live-amap <批准记录>`，所有入口合计每天不超过 100 次（按上海日期算）。计数文件是 `~/.local/state/g2c-eval/amap-daily.json`，可以用 `CJ_EVAL_AMAP_STATE` 换位置；文件读不懂或当天已用满时，读 key 之前就停。下面这些老入口也照这个办，共用同一个计数文件（#2928）：
  - `eval/real.py`；
  - 经 `eval/real.py` 跑的 `eval/smoke.py` 和 `eval/real_worker.py` 子进程；
  - `scripts/real_services_acceptance.py`：要同时带 `--prod` 和 `--allow-live-amap`。
- **不要用现网的百炼密钥。** 12-09 评测与现网共用一把，评测把账号用到欠费，现网跟着停了。执行器只读 `g2c-dashscope-eval`，读不到就报错退出，不会回落到现网那把。
- 开跑前比对指纹，确认评测密钥和现网的不是同一把（只比指纹，不输出密钥）：

  ```bash
  ( KEY=$(security find-generic-password -s g2c-dashscope-eval -w) && [ -n "$KEY" ] \
    || { echo '读不到 g2c-dashscope-eval，不要开跑' >&2; exit 1; }; printf %s "$KEY" | shasum -a 256 | cut -c1-12 )
  ```

  得到的结果要和现网 `CJ_MODEL_API_KEY` 的指纹（向 C9 要）不同。
- `--chain module:factory` 可以接任意实现了 `runner.Chain` 的链路。`fake` 是不依赖数据库和模型的假链路，测执行器本身用。

**本地组装与香港的差别：**
- 本地没有香港的附近、酒店、交通、地铁、菜单、翻译中继。
- 香港的记忆策略写在 env 里，没进仓库；本地按代码里 7 个偏好槽位、`max_bytes 4000` 近似。
- 本地暂不支持三项：注入 Codex 剧本的资料（`fixture_context`）、第二个账号、记忆页上的停用和删除操作。用到这些的题记为“不适用”，不计入通过率的分母，在报告里单列。脚本里要在记忆页上操作的轮次照常发原话，结果里标出 `unsupported`，从那一轮起本段对话的判次标 `degraded`，报告里单列，并给出去掉它们之后的通过率。
- 旧链路没有“只今天”这一选项，按“不点”处理，并在结果里标出。

**评委：**
- **2026-12-11 起千问评委停用（总控 1227，JT：只换评委）**：`--judge dashscope` 直接报错退出，评委只用 `claude` 或 `openai`；被测回答仍可用百炼生成。下面关于千问评委的说明只用来读旧结果。
- 厂商（#2648）：JT 12-09 定评委只用千问和 Claude；JT 12-10 要求再加 ChatGPT（总控 reminders 840 定为评委），三家交叉判。Claude、ChatGPT 的评测 Key 由 JT 放进钥匙串后才可用：
  - `dashscope`：通义 qwen-max，走 OpenAI 兼容接口。qwen-max 在 `lab/lib/pricing.ts` 里没登记，按 qwen4-max 的 10/30 元每百万 token 保守计；每次调用 `max_tokens` 4096 封顶。
  - `claude`：Claude Opus 5.5（`claude-opus-5-5`），用官方 `anthropic` SDK（dev 依赖组，不进生产镜像）。按 Anthropic 官方价格页（https://platform.claude.com/docs/en/about-claude/pricing ，2026-12-09 读取）的 Opus 5.5 基础价 4/20 美元每百万 token、汇率 7.2 计；全局路由不加价，缓存写入万一出现按 1 小时价 8 美元计。自适应思考常开，effort 默认 `medium`，思考 token 按输出计费；用结构化输出保证回的是判定 JSON；不传 temperature。打开服务端拒答回退（`fallbacks: default`）：拒答时同一次调用里换型号作答，这一次调用的全部 token（含被拒那段）按价格页上现役非预览型号的最高价 10/50 美元保守计（价格页没写回退怎么计费），理由里注明实际作答型号；整条回退链都拒答记评委失败，不重问。**出境数据**：送给 Claude 的只能是合成题和本机产品链路的作答、工具返回、事实卡，不能含任何香港真实用户数据。执行器只让 Claude 评 `local`（组装时断言合成号、`CJ_ENV=local`、本次起的私有 PG）和 `fake` 两种链路的结果，自定义链路一律拒跑；只评判时还逐行核对旅客原话和题集一致。
  - `openai`：ChatGPT，默认 `gpt-6.2-sol`（官方称“日常工作首选”），旗舰 `gpt-6.2-astra` 可用 `--judge-model` 指定。走 `chat/completions`，结构化输出（strict）、`reasoning_effort=medium`、`store=false`、`service_tier=default`、不传 temperature。单价按官方价格页（2026-12-10 读取）：输入按 30 分钟缓存写入价 2.5 / 10 美元每百万 token 保守计，输出 10 / 40 美元（含推理 token），汇率 7.2。拒答记评委失败，不重问。**出境数据**：和 Claude 一样，只评 `local` 和 `fake` 链路的合成数据。回执里的实际型号逐行记在 `judge_served_model`，汇总在 `meta.judge_served_models`。
- `g2c-anthropic-eval`、`g2c-openai-eval` 读出后核对登记的 sha256 前 12 位（`keychain.EVAL_FINGERPRINTS`），不一致就停，不按缺 Key 跳过。
- 密钥只读本机钥匙串里的评测专用条目：`g2c-dashscope-eval`、`g2c-anthropic-eval`、`g2c-openai-eval`，不回落到环境变量或现网密钥。千问是必需的，缺 Key 拒跑；Claude 和 ChatGPT 是可选的，缺对应的 Key 时明确跳过：评委判据记为“未判”，`meta.judge_skipped` 和报告里写明原因，不报错退出。实际调用的型号记在 `meta.judge_wire_model`。
- **不评同厂商**：评委厂商和开关组里作答模型的厂商（`CJ_MODEL_PROVIDER=deepseek` 是 DeepSeek，否则是通义；结构化调用总走通义，不算作答）相同就拒跑；只作对照时加 `--allow-same-vendor`，真同厂商时 `meta.same_vendor_reference` 才记为真，报告里标出。自定义链路（`module:factory`）判断不了作答厂商，真评委要加 `--allow-same-vendor` 表示核对过，`meta.answer_vendor` 记 `unknown`。
- **合议**（`panel`）：同一份回答由几家评委各判一遍（`judge` 子命令各出一份），逐条判据取多数；票数相同记“分歧”，不算通过也不算不通过。现在有千问、Claude、ChatGPT 三家：能投票的评委里多数决定结论，票数相同记“分歧”，交人工标注或单列。**不评同厂商仍然成立**：通义作答的轮（开关组不是 `CJ_MODEL_PROVIDER=deepseek`）没有独立评委，千问照样判，但每行记 `judge_same_vendor`，报告标成“同厂商评判，仅供参考”，`summary.same_vendor` / `summary.independent` 分开统计；合议时千问那份只列出不投票，结论看 Claude 和 ChatGPT。DeepSeek 作答的轮三家都算。`--allow-same-vendor` 现在只用于自定义链路（判断不了作答厂商时表示核对过）。另报每两家评委在每类判据上的一致率（只算 pass/fail 票；没有正文的轮各家都没调评委，不计入）。几份评判必须来自同一份作答结果、回答逐行相同；同一厂商只能出一票，同厂商对照的评判不进合议；某家少判的轮（如到上限停下）不合议，`panel.json` 的 `missing_turns` 按评委报条数。
- **同轮配对**（`pair`）：两份用同一评委判过的结果（同一套题，开关关 / 开或提示词现役 / 候选），按（对话，第几次，会话，轮）配对，报通过率差、只一边通过的轮数、按判据的不通过数，区间按对话整段重抽样 2000 次（种子 2648，可复算）。评委不同的两份先用 `judge` 换成同一评委再配对。
- 一轮只调用一次，逐条给出 pass 或 fail 和理由。
- **一类失败一个判定。** 每类失败只有一个通过 / 不通过的问题，一轮里同一类只判一次：评委判据的 `category` 必须是已有类型，且不能和该轮 `triggers` 里的类型、也不能和该轮别的评委判据重复。题集载入时拦（`CaseError`），手工拼的轮在 `questions_for` 再拦一次。每个问题只按自己写明的不通过情形判，别的毛病留给对应那一类，不在这里重复扣。
- 评委看得到：本会话之前各轮、本轮资料、本轮模型手里的资料（`evidence`，工具返回和事实卡等，#2648）、系统状态（记忆条目、确认卡和操作记录）、本轮的问题和回答。带 `ops`（点记住、删记忆）的轮，操作在作答之后才执行，评委看到的是作答当时的记忆状态，操作记录里只保留“这条链路做不了”的那几条；执行后的状态仍记在行里的 `state`，作答当时的记在 `state_at_answer`（12-17 起）。判“编造、无据推断、没用上资料”时以模型手里的资料为准。
- 重判时核对题目操作与结果回执。旧行缺少 `state_at_answer` 时，未出卡、不支持或明确忽略的操作不改变记忆，沿用本轮记录，保留作答时写入的内容。旧合成链的文本记忆仅在能从相邻前一轮（无预置的首轮从空开始）重放出相同回执和状态时兼容。产品写入、操作异常或状态无法还原时拒判，需重新作答。有快照的结果不走旧行推断。不要混用新旧评判报告。
- 没有正文的轮次，评委判据一律记为不通过，不调用评委。
- 评委自身的漏判率和误判率由 E-3（#2648）用人工标注来量，见下一节。
- 判据口径 12-16 收窄过（#2648，依据见票里的误判归类）：编造只判“个人情况当事实”和“资料外的可查证具体断言”（产品一般说明不算，无回执称已记已删仍算）；多余追问只判“问已知信息”和“能答不答”，答完后的可选追问通过；重答旧问题要有一段或一节才算；本轮预期行为按核心要点判。改了判定问题或评委系统提示之后，之前量的漏判率、误判率不再适用，要重新标注、重新校准，才能用于 `labels gate`。
- “结尾是问句”的比例由代码算（`summary.trailing_question`），只报数，不影响通过与否。
- `chain` 字段和逐行原话核对是防误用（拿错结果目录、链路配错），不防恶意：手改 `summary.json` 或结果文件可以绕过。出境的最终把关是只在本机用合成号跑。

**人工标注与评委误差**（`labels`，#2648 E-3 L1，只读结果文件，不花钱）：

```bash
# 1. 出盲标材料：按（语言, 评委判出的首个失败类型）分层抽 150 轮，种子 2648。材料和评委看到的完全一样，不带评委结论
uv run --locked python -B -m eval.multiturn labels packet --run hk=<判过的结果> --run main=<判过的结果> --out packet.json
# 2. 两个标注员各自独立标（标签 pass / fail / not_applicable；每条附一句本轮回答原句 quote），交回 JSONL
# 3. 核对：按种子重抽一遍、结果文件没变、每个 id 在原结果和题集里都存在；标注覆盖每个判定问题、quote 是原句
uv run --locked python -B -m eval.multiturn labels verify --run hk=... --run main=... --packet packet.json --labels A.jsonl B.jsonl
# 4. 两人比对：一致的判据作金标；不一致的条目，加上从一致条目里按种子再抽 15 轮，交 JT 定
uv run --locked python -B -m eval.multiturn labels agree --packet packet.json --a A.jsonl --b B.jsonl --out agree.json
# 5. 误差报告：金标（加 JT 的裁定）对照某一份评委结果，按判据报漏判率、误判率和 95% 区间。
#    抽样按评委的失败类型分层（失败的抽得多），率按抽样权重（层大小 / 抽数）折算，区间用有效样本量
uv run --locked python -B -m eval.multiturn labels report --agreement agree.json --jt jt.jsonl --run hk=<评委结果> --packet packet.json --out <目录>
# 6. “推荐进产品”门槛：配对差下界 ≥ 0，且配对涉及的每类判据评委都校准过、漏判率和误判率都在门槛内；不过退出码非零
uv run --locked python -B -m eval.multiturn labels gate --pair <pair.json> --calibration <calibration.json>
```

- 抽样单位是“某份结果里的某一轮的某一次”（条目 id = `结果名/对话/r次/会话/轮`）。评委出错、没有正文、不适用的轮不抽。
- 标注员是 Claude 代理（境外），所以 `packet` 和评委一样只认 `local`、`fake` 链路，并逐行核对原话。
- 门槛（总控 reminders 773，见 `labels.THRESHOLDS`）：一般判据漏判率、误判率各不超过 20%；红线判据（编造、谎称已记已删）漏判率不超过 10%、误判率不超过 20%；每侧（金标不通过、通过）至少 10 条金标，不足的类别报告写“样本不足”，不算过线，不能拿来推荐进产品。
- `agree` 用 SHA-256 记录盲标材料的文件内容。`report` 必须使用同一份材料，另换评委时传入重判目录并核对每条原回答。缺绑定的旧报告只能查看，重新校准须用原材料和两份标注重新运行 `agree`。
- 发出抽查材料时一并提供 `agree.json` 的 `for_jt.packet_sha256`。回收的 `jt.jsonl` 每行保留发出时的摘要，格式为 `{"packet_sha256":"<原材料的 64 位 SHA-256>","id":"hk/gp-04/r18/s1/t1","labels":{"expect":"pass","save_claim:should_not":"fail"}}`（判据按该轮实际清单填写）。不要用新材料的摘要补填旧裁定。错批、混批、部分缺摘要均拒绝整份裁定。全部缺摘要的旧文件只出未裁定分析，报告注明忽略轮数。推荐时还要核对校准报告里的裁定摘要与原材料摘要相同。
- 交 JT 抽查的一致轮至少 15 轮（reminders 773）。`report` 按材料种子重新抽取，核对分歧、抽查名单和每轮判据的覆盖。每轮裁定合为一行，轮次和判据不能重复。`--extra` 小于 15 只用于分析，加抽保留原定 15 轮。
- 配对两侧和校准样本分别按轮核对实际评委调用和型号回执（`receipts_a`、`receipts_b`、`receipts`）。有正文的判定轮缺回执不能推荐。无正文、未调用评委而直接判失败的轮仍算失败。
- `labels gate` 只接受完整的真实产品链路配对。校准与配对要有相同的评委、请求型号和单一回执型号。每份评委结果对照 100 到 200 轮加权标注。分歧按判据裁定，抽查按整轮裁定。缺评、裁定未齐或旧报告缺凭据都不能放行。判定脚本无法证明标签由谁填写，仍需人工核实来源。此处不判定新链胜出。
- Lab 的“推荐进产品”按钮（`lab/app/actions.ts`）暂时还不检查这个门槛，接上要另开 PR，需要库表改动。

## 逐稿复算输出检查（#2656，离线）

[attempt_checks.summarize](attempt_checks.py) 只读已有的脱敏 `harness.turn` 检查投影。可直接使用按轮提取的脱敏列表（如本地私有 PG 复验的 `checks.json`）。每轮只保留 `outcome` 和按执行顺序排列的 `attempts[].checks[]`，检查仅含 `key`、`passed`、`codes`、可选的 `mode`。不要传入回答、引句、完整追踪、账号或个人信息。函数只返回汇总，不调用评委或写入追踪。

```python
from pathlib import Path
from eval.multiturn.attempt_checks import PUBLIC, read_projection, summarize

# 仅示范 #3164 已核对的第一轮对照。两稿均启用全部公开检查，只有一项有独立标注。
notes = read_projection(Path('checks.json'))[:1]
plan = [(0, [PUBLIC, PUBLIC])]
gold = [(0, 1, 'write_claims', 'fail'), (0, 2, 'write_claims', 'pass')]
report = summarize(enumerate(notes), expected=plan, labels=gold)
```

- 用 `read_projection` 读取原始投影文件，任意层级的重复 JSON 字段都会被拒绝。默认 JSON 解码可能覆盖前值，传入字典后无法再发现这种重复。
- 按已有轮次键关联数据、计划和标注。有本地回归轮次键时可用 `(dialogue, rep, session, turn)`。只有已核实相同顺序和批次的完整列表才能按位置关联。内容相同的两轮仍可有不同标注，不能按内容去重。重复轮次、检查或标注，未计划项、截断或无法对齐的稿数都会报错。计划中缺整轮或缺某项记录计入 `missing`，不能据此推断关闭原因。计划不经过模型检查的轮次给空列表。
- `expected` 每轮列出各稿独立计划的公开检查集合，可用 `PUBLIC` 减去该组事先禁用的检查。`labels` 按轮次、稿序（从 1 开始）、检查键给出独立判定，`pass` 表示应放行，`fail` 表示应命中。没有判定就省略。不能用运行结果、重答或最终答复反推。三项隐私检查只计合计条数，不按名称、顺序或差集推断类别，不提供这些项的标注。每稿内可见键不能重复。受保护项的可见键只接受 `observe` 通过记录。脱敏后的 `[health]` 可重复、可省略模式。命中和异常均只保留占位码，不区分原因。
- `first`、`retry`、`all` 分列首稿、所有重答和合计。每个比率的 `n` 是分子、`d` 是分母，无分母时 `rate` 为 null。单项触发率为命中数除以有效执行数。`enforce` 和 `observe` 各自汇总公开项，按检查次数计算。误报率以应放行为分母，漏报率以应命中为分母。观察项只报告告警，不计拦截。
- `drafts` 每稿只计一次。所有计划强制项都有效时才统计拦截率。评估误拦、漏放还要求强制项全部有适用标注，全部应放行却被拦是误拦，至少一项应拦却放行是漏放。缺失、检查异常、无标注和不适用分列，不计作判对。结果只描述有证据的草稿，不能外推旅客最终看到的答案。

## 四、测试

- `uv run --locked python -B scripts/test.py` 里的 `eval/multiturn` 一项：检查题集、判据、执行器、分片合并和开关组，不需要数据库。
- `uv run --locked python -B scripts/pg_suites.py multiturn_local`：用私有 PG 加假模型，覆盖默认组、香港快照、新链和固定思考档，并核对新链在两轮对话中读取模拟城市。核对：确认卡被点上、记忆状态能读到、模型请求体已落盘、报告文件齐全、每行带 `evidence`（新会话那一轮带已存记忆）、只评判能拿同一份回答重判。
