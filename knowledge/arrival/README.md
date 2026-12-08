# 入境规则（唯一来源）

事实数据线维护；#1730（W5-2）。

- `arrival-rules.v1.json`：唯一数据源（免签政策、国家与过境免签、入境卡、官方兜底渠道）。`checked_at` 是实际重读官方来源的日期，`review_every_days` 是复核期限。
- `sync_copies.py`：把源文件逐字节写成两份副本：App 随包的 `ios/Modules/CJShell/Sources/CJLioUser/Resources/LioArrivalRules.v1.json`，以及香港后端读取的 `backend/fact/cj_fact/arrival_rules.v1.json`（随 `cj_fact` 包打进镜像，读取入口是 `cj_fact.arrival.load_rules`）。两份副本都不要手改。
- CI：`backend/fact/tests/test_arrival_rules.py` 比对三份文件逐字节一致，不一致时 `python` job 失败。

改规则：先重读官方来源（国家移民管理局、外交部领事服务网），再改本文件，在仓库根目录运行 `python3 -B knowledge/arrival/sync_copies.py`，把三个文件一起提交。改到 App 副本的 PR 受 `ios/**` 合并冻结约束，以 `coord/main-freeze.md` 为准。
免签政策 2026-12-31 之后：查不到官方延续公告时写成「以官方为准」并给官方链接，不推断延续与否（统筹 2026-11-26 按 JT 预授权决定）。
2026-12-01 外交部和国家移民管理局已公布单方面免签 49 国（含英国、加拿大）延期至 2028-12-31，本文件两项免签政策的 `valid_until` 据此改为 2028-12-31，出处为这两份原文（总控 2026-12-07 交 C7 办理）。

## 2026-12-08 补全国家表（C7，P0-3）

当天重读，来源与结果：

- 单方面免签 49 国：国家移民管理局 <https://www.nia.gov.cn/n741440/n741577/c1829757/content.html>（转中国领事服务网 12-01 名单）、外交部延期通知。智利原本就在名单内；驻智利使馆 12-02 通知是同一次延期，不是新增。
- 240 小时过境免签 57 国：国家移民管理局 <https://www.nia.gov.cn/n741440/n741577/c1731205/content.html>（2026-08-20 版）。
- 两份名单合计 65 国，全部收录。
- `otherwise`：单方面免签国家写 `visa_required`（通知原文写明不符合免签条件的仍需办签证）；只在过境名单里的国家写 `check_official`，不用过境名单推断旅游资格。美国沿用原有的 `visa_required`。
- 只在过境名单里的国家中，部分与中国另有普通护照互免协定（互免协定一览表，更新至 2026-02-25：阿尔巴尼亚、阿联酋、白俄罗斯、波黑、卡塔尔、塞尔维亚、新加坡）。互免协定不在本表范围，这些国家按 `check_official` 处理。
