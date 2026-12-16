# ME-PROFILE.1：账号的设置资料

构建 101，Refs #1883。实现 `backend/cj_api/me_profile.py`，存储迁移 `0072_traveler_profile`，机器可读形状见同目录 `me-profile-schema.1.json` 与 `me-profile-examples.1.json`。

服务端开关 `CJ_ME_PROFILE`：默认 `off`，只有 `on` 注册路由，否则两条路由都是 404。最低年龄 `CJ_ME_PROFILE_MIN_AGE`：13–120，缺省或非法为 18（隐私政策第 9 节）。

## 打开开关的前提

香港把 `CJ_ME_PROFILE` 设为 `on` 之前，三条都要成立：

1. 迁移 0072 已在香港。
2. 写明这些字段（含可能涉及健康、宗教、同行人的勾选项）的隐私政策已发布。
3. 旅客手上的 App 构建在「我的」里能查看和删除这些字段。设置步骤的同意文案承诺可随时删除，入口没上线就不能开始收集。

## 通用

- `Authorization: Bearer <session token>`，与 Lio 路由同一套鉴权。账号只从令牌取，请求里没有任何账号或 scope 字段。
- 不接受 query string。响应一律 `Cache-Control: no-store`。
- 客户端把 404 当作功能未开放：不出设置步骤、不显示 profile，不重试。

## GET /v4/me/profile

200，response 形状。所有键总是存在；从没写过时标量为 `null`、数组为 `[]`。时间为 UTC，毫秒精度，`+00:00`。读取不创建任何行。响应就是该账号 profile 的全部存储内容。

## PUT /v4/me/profile

`Content-Type: application/octet-stream`（与其他 Lio 写入同一读法），正文为 JSON，不超过 4096 字节，request 形状。成功返回 200 与写后的全量 response。

部分更新：只改请求里出现的键。

- `preferred_name`：去首尾空白后 1–30 个码点，不许控制字符；`null` 删除。
- `birth_year_month`：`YYYY-MM`，1900-01 到当月；`null` 删除。
- `help_with`：整组替换；`[]` 清空。
- `needs`：整组替换；`[]` 全部删除。新增任何一项必须同时带 `consent_text_version`，服务端按数据库时间记 `consented_at`；保留的项留原时间与版本；删掉的项连同意记录一起删。
- `needs_other`：去首尾空白后 1–60 个码点；`null` 删除。只能与 `needs` 里的 `other` 共存：去掉 `other` 时自动清除。改成新文字要带 `consent_text_version`，并给 `other` 重新记时间。
- 值没有变化时不写，`updated_at` 不动。

## 错误

响应体 `{"failure": "<code>"}`。任何错误都不写入任何字段，同一请求里合法的字段也不写。

| 状态 | `failure` | 含义 |
|---|---|---|
| 400 | `invalid` | 字段或格式不对、未知键、重复键、带 query |
| 400 | `consent_required` | 新增 needs 项或改 `needs_other` 没带 `consent_text_version` |
| 401 | `unavailable` | 没带 Bearer |
| 403 | `unavailable` | 令牌不被接受、账号被挡、已注销或身份已变 |
| 404 | — | 开关关着 |
| 413 | `unavailable` | 正文超过 4096 字节 |
| 415 | `unavailable` | Content-Type 不对 |
| 422 | `under_min_age` | 不满最低年龄；响应体另有 `min_age` |
| 503 | `unavailable` | 暂时不可用，可重试 |

年龄按 UTC 当前年月算：`(今年 − 出生年) × 12 + (本月 − 出生月) > min_age × 12` 才算满。只知道年月，所以生日当月算未满。

## 删除与导出

注销账号时随 `cj_message_scope` 级联删除，不需要新的清理步骤。仓库目前没有整账号的导出接口；以后做导出时，profile 部分即 GET 的响应。
