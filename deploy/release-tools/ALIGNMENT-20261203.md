# 发布脚本与仓库对齐（2026-12-03，#1950 / #2243）

#1950 把发布工具搬进仓库以后，发布线一直在状态目录 `~/.local/share/g2c/b-server-smoke-20261118/` 里的副本上改。这份文档记录本次把那些改动并回 `deploy/release-tools/` 的情况。第十五步起统一用仓库版，经 `rel.sh` 调用。

状态目录只读取，没有修改、删除或移动任何文件。

## 方法

- **三方合并**。基准是 #1950 的逐字复制提交（`511f7cb0a`、`2e5321c8f`），当前仓库版是 HEAD（`7c355eb1`），当前状态目录版是第三方。用 `git merge-file` 合并。只有状态目录自复制以来改过的部分才移植；仓库侧的改动（#1950 路径重构、#1715 和 #2121 的日备钉）原样保留。
- **路径写法保持仓库约定**：
  - 互相 `runpy` 的 `.py` 工具用 `CODE`；
  - 策略、证据、gate、令牌、日志、标记文件用 `STATE`。
- **代码之间的 sha256 互钉不移植**。#1950 已经去掉这类钉，改由 PR 审查和干净检出来保证，见 README。涉及：`QUICK_SHA`、`LOGIN_SHA`、`EXPECTED_RUNNER`、`EXPECTED_OPERATOR` 以及对应的 assert。另外，状态目录里这些钉值只是因为 `s-build52-quick.py` 改了才跟着更新的。
- **数据钉全部保留**，包括策略文件哈希、安装脚本的 OLD 和 NEW。

## 一、从状态目录移植进仓库的改动

| 文件 | 状态目录 mtime | 状态版 sha256 | 改了什么 | 来源与审查 |
|---|---|---|---|---|
| `s54-release-verify.py` | 12-03 12:10 | a9def83f | 策略指针从 `policy-e0bea843-dfc8a8d8-20261127.json`（c449d041）改为 `STATE / 'policy-374b9977-fdb71b5d-20261203.json'`，哈希钉 `1ac40fb981567cb7284652310cd6d5538eaebf274e1e702f1d929db1e4ea0bde`。中间经过的 f0e0-d567（42b4a79c，第七步）不再需要。 | 第十三步 ABI 轮换，原因是 #2309 改了 `authorization_budget.py`。Opus 5.5 medium 红线审查 `Review: APPROVE 1ac40fb9 4287efcf a9def83f`。见 s-ops-reviews「第十三步」、s-step63-release.md 第 2 条。 |
| `make-abi-policy.py` | 12-02 01:00 | a0f55313 | `PREVIOUS` 改为 `STATE / 'policy-f0e02651-d56739b8-20261201.json'`，`PREVIOUS_SHA` 改为 `42b4a79c…`。原值是 47c8-e0be（94f78d0a）。 | 第七步（61→62）ABI 换代后改指新策略。见 lane-server-archive「12-02 01:00 第七步准备」：「make-abi-policy.py 的 PREVIOUS 已改指新策略」。第十三步用这个版本（a0f55313）生成了 1ac40fb9（s-ops-reviews「第十三步」）。没有找到这两行改动的单独审查哈希。 |
| `s-build52-quick.py` | 12-02 12:06 | db11e7c1 | 主机端 PROGRAM 的 readback：api 仍要求 `[source,image,true,healthy]`；worker 接受 `[…,true]`、`[…,true,starting]`、`[…,true,healthy]` 三种。 | #2238 给 worker 加了 healthcheck，第十二步（R=-70）时这里在主机上静默 exit 2。见 lane-server-archive「第十二步收尾」。原件是状态目录的 `.bak-20261202-quickworker`。**没有找到审查记录。** |
| `s-build53-batch-smoke.py` | 12-02 12:06 | 97f52487 | 两处都按上面的方式放宽 worker 健康字段：一是 CONFIG_READBACK 的 `assert actual==…`，二是读取 `-readback.stdout` 后的断言（拆成 api 和 worker 两条）。 | 第十一步（R=-68）batch 冒烟被这里卡住，第十二步又发现 CONFIG_READBACK 也有同样问题。见 lane-server-archive「第十一步上线」「第十二步收尾」。原件是 `.bak-20261202-workerhealth` 和 `-configreadback`。**没有找到审查记录。** |
| `s-build53-batch-smoke-late.py` | 12-02 10:20 | dd2d2ee2 | readback 断言按同样方式放宽。 | 同上，第十一步。原件是 `.bak-20261202-workerhealth`。**没有找到审查记录。** |
| `step-release-program.py` | 12-02 01:06 | 679de31b | 换成 62 版：<br>• `SOURCE=9c2deba0`、`OLD=f0e02651`、`OLD_OPERATOR=a35eb88c`、`FROM,TARGET=61,62`；<br>• `EXTENSION_ROW`/`EXTENSION`：快照排除延期期新行，用 `IS NOT TRUE`，并加行数守恒；<br>• `EXPECT`：用新 operator 只读算出预期的 created 和 profiles，preflight 跑一次，apply 前再跑一次；<br>• QUALIFY 加 `verify_applied`；<br>• 升级后校验 created 和 profiles 都严格相等。 | 第七步（61→62，0062 Demo 延期期）。Opus medium 首轮 REQUEST CHANGES（`NOT(NULL)`），修后 APPROVE 占位版 e31221ef；填入 SOURCE 后得到 679de31b，Haiku 增量核对 OK。见 s-ops-reviews「step-release-program.py 62 版」、s-step62-tonight.md。 |

`step-release-program.py` 是干净的三方合并：62 版的内容和仓库里 #1715、#2121 的日备钉逻辑没有重叠，两部分都保留。`test_release_tools_backup_pin.py` 通过。

## 二、从状态目录搬进仓库的新脚本

| 文件 | 状态目录 mtime | 状态版 sha256 | 为什么搬 | 改写 |
|---|---|---|---|---|
| `s63-tripfacts-smoke.py` | 12-03 12:14 | d5e5f1f6 | 第十三步上线后的 `CJ_LIO_TRIP_FACTS` 冒烟，第十四步执行单第 7 步要复跑。lane-server-archive「发布脚本与仓库对齐」写明要先进仓库再用。 | `HERE` 拆成 `CODE`（s-build52-quick.py）和 `STATE`（gate、verdict、restore、intent），并删掉 `EXPECTED_OPERATOR` 代码钉（仓库版 quick 不再导出这个值；s55 在 #1950 也是这样删的）。审查：Haiku 三轮，**OK d5e5f1f6**（s-ops-reviews「第十三步」）。 |
| `s60-lio-smoke.py` | 12-02 06:57 | c43b80c7 | 冒烟链 readback → batch → drain → quick-restore → s55 → s60 的最后一环。第十三、十四步执行单里的「@88 plan3、plan3plain」就是跑它。s63 也是从它派生的。lane-server-archive 写着「等写行程也通过后再进仓库」：第十二步 plan3 和 plan3plain 都已 trip_saved=true。 | 改写方式同 s63。**没有找到单独的审查记录**，本 PR 的审查会覆盖它。 |
| `install-reviewed-abi-20261203-step63.py` | 12-03 12:10 | 4287efcf | 当前现役策略 1ac40fb9 的安装脚本，也是下次 ABI 换代要照抄的模板。README「ABI 策略换代」第 2 步要用它。仓库里原来只有 step60 版。 | `DIR` 拆成 `CODE`（hk-operator.py）和 `STATE`（策略输入）。OLD 和 NEW 两个钉保留。审查：Opus `APPROVE 1ac40fb9 4287efcf a9def83f`。 |
| `c-session-reissue-20261203.py` | 12-03 16:09 | ed268a23 | s-step64-release.md 点名的 C 令牌重签脚本（JT 11-26 长期授权）。下次重签要从它派生。 | `HERE` 改为 `STATE`：令牌、`.expired`、`.new`、attempt 标记和 fsync 的目录。它不调用别的工具，所以不需要 `CODE`。审查：Opus medium `Review: APPROVE ed268a23…`（s-step64-release.md）。 |

这四个文件都不含令牌、邀请码或主机数据。主机地址和 `hk-operator.py` 里的一样，仓库里原来就有。

## 三、仓库版更新，保留仓库写法（状态目录内容没有覆盖仓库）

- `step-release-program.py`：#1715（ad0c9665）和 #2121 review（c72c113d）加的 `backup.image` 钉前移、`backup_idle()`、`pinned_versions!=TARGET`、从 ROOT 读回 pin 并拒绝空选择。状态目录版没有这些（`grep -c backup_pin` 为 0）。
- `hk-operator.py`：状态目录版写死 `本机用户主目录下` 的 worktree 和私钥路径，复制提交里改成了 `Path.home()`。仓库版（#1950）改为 `Path.cwd()` 加 `G2C_RELEASE_SSH_KEY`。这是路径重构，不是内容差异。
- `s55-smoke.py`、`s-build52-quick-restore.py`、`s-build53-batch-smoke.py`：状态目录里的 `assert sha256(…)==EXPECTED_OPERATOR`、`EXPECTED_RUNNER`、`QUICK_SHA`、`LOGIN_SHA` 是 #1950 有意去掉的代码互钉。s55 的那行在复制时就有，不是后来加的。`quick-restore` 在状态目录里唯一的变化就是钉值（e312b0c0 → db11e7c1），所以仓库版不动。
- `rel.sh`、`step-gate.sh`、`step-ledger.sh`、`README.md`：只在仓库里有（#1950、#2318、#2325）。
- #2325 的 `SUPPLIER_SKIP` 和 `HOLD` 在 `deploy/hk/server_smoke.py`，不在本目录，本次不涉及。

## 四、拿不准、没有改的地方（需要审查或后续处理）

1. **`make-abi-policy.py` 的 `PREVIOUS`**：状态目录版指向 42b4a79c（f0e0-d567），但第十三步已经把 1ac40fb9（374b-fdb7）装成现役。C3 在本 PR 里直接改指 `policy-374b9977-fdb71b5d-20261203.json` / `1ac40fb9…`，与 `s54-release-verify.py` 一致。7c355eb1 的 ABI 四个文件与 fdb71b5d 相同，所以第十四步之后用它给第十五步出新策略时，前置断言成立。生成的策略仍要单独送审。
2. **`step-release-program.py` 合并版没有整体审过**：62 版（679de31b）和 #1715 版分别审过，合在一起的版本要在本 PR 里一并审。另外，62 版专用的 `EXTENSION` 检查要求「升级前延期期行数为 0」。第七步以后这些行已经存在，所以**下一次 schema 升级不能直接沿用**，必须重新填写 SOURCE、OLD、FROM、TARGET，并重新处理 EXTENSION 一段。
3. **worker 健康字段放宽**（quick、batch、late 三个文件，12-02）：状态目录里没有审查记录，只有 lane 日志。本 PR 按红线走，Opus medium 会覆盖它。
4. **`c-session-reissue-20261203.py`**：`LIVE_IMAGE_ID` 钉在第十三步的 app（02dd20dc…），日期后缀是 20261203，而且是一次性的（attempt 标记写在 STATE）。下次重签要派生新文件，换现役镜像和日期，然后送审。不能直接重跑这个文件。
5. **没有搬的状态目录脚本**：
   - `install-reviewed-abi-20261202-step62.py`：已被 step63 版取代。
   - `c-session-reissue-20261126.py`：已被 20261203 版取代。
   - `s55-smoke-r1.py`、`s60-extra-smoke.py`、`first59-*.py`、`s54`～`s62` 的一次性诊断脚本、`authenticated-release-transport*.py`、`b-2026112x-*.py`：这次的执行单里都没有用到。
   - 各种 `*.bak*`。
6. **`coord/notes/s-step6x-scripts/` 下的 shell 脚本**：例如 `s-common-flag.sh`、`s-step64-post.sh`、`s-backup-image-follow.sh`、`s-step6x-gate.sh`。它们不在状态目录里，不属于这次 17 个文件的范围，本次不搬。仓库里的 `step-gate.sh` 和 `step-ledger.sh` 仍是模板。

## 五、本地只读对照（规范化后，仓库新版和状态目录版之间只剩路径重构）

**规范化规则**：
- 去掉 `import os`、`# Private state …` 注释行和 `STATE = Path(os.environ…)` 定义行；
- `CODE`、`STATE`、`HERE`、`support`、`DIR` 统一换成 `BASE`；
- `BASE / x` 统一写成 `BASE/x`。

规范化之后，计算「状态目录版 → 仓库新版」的剩余差异，再和「复制基准 2e5321c8f → 原 HEAD」的剩余差异（也就是 #1950 重构加上仓库侧更新）比较。

| 文件 | 剩余行数 | 结论 |
|---|---|---|
| build52-quick-translation-worker.py | 0 | 相同 |
| build52-quick-translation.py | 10 | 与 #1950 重构的剩余差异相同 |
| hk-operator.py | 7 | 只有 WORKTREE 和 SSH 私钥路径不同（见第三节）。复制基准用 `Path.home()`，状态版写死本机用户主目录，所以行文本不同，但都属于路径重构 |
| install-reviewed-abi-20261127-step60.py | 0 | 相同 |
| make-abi-policy.py | 0 | 相同 |
| prepare-release-20261119.py | 2 | 与 #1950 重构相同 |
| s-build52-drain.py | 4 | 与 #1950 重构相同 |
| s-build52-pre-cutover-preflight.py | 3 | 与 #1950 重构相同 |
| s-build52-quick-restore.py | 4 | 只有被去掉的代码钉。和 #1950 重构相比，只差钉值（db11e7c1 对 e312b0c0） |
| s-build52-quick.py | 3 | 与 #1950 重构相同 |
| s-build53-batch-smoke-late.py | 5 | 与 #1950 重构相同 |
| s-build53-batch-smoke.py | 5 | 只有被去掉的代码钉（QUICK_SHA 值不同，其余相同） |
| s-build53-batch-stage.py | 4 | 与 #1950 重构相同 |
| s54-release-relay.py | 2 | 与 #1950 重构相同 |
| s54-release-transport.py | 15 | 与 #1950 重构相同 |
| s54-release-verify.py | 0 | 相同 |
| s55-smoke.py | 1 | 与 #1950 重构相同（被去掉的 EXPECTED_OPERATOR 钉） |
| smoke-run-latency.py | 0 | 相同 |
| step-release-program.py | 36 | 与「基准 → 原 HEAD」相同，也就是 #1715 和 #2121 的日备钉逻辑 |
| weekly-run-metadata.py | 0 | 相同 |
| s63-tripfacts-smoke.py（新） | 1 | 被去掉的 EXPECTED_OPERATOR 钉 |
| s60-lio-smoke.py（新） | 1 | 被去掉的 EXPECTED_OPERATOR 钉 |
| install-reviewed-abi-20261203-step63.py（新） | 0 | 相同 |
| c-session-reissue-20261203.py（新） | 1 | 去掉了没用到的目录定义（只用 STATE） |

**其他检查**：
- 每个改过或新增的 `.py` 都能用 `ast.parse` 解析；
- s60、s63、c-session、install 内嵌的主机端 PROGRAM 也都能解析；
- `rel.sh`、`step-gate.sh`、`step-ledger.sh` 都通过 `bash -n`。
