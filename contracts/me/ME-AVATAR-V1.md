# ME-AVATAR.1：账号选的预设头像

构建 101，Refs #3378。实现 `backend/cj_api/me_profile.py`（与设置资料同一张表、同一行），存储迁移 `0075_traveler_avatar`。

服务端开关 `CJ_ME_AVATAR`：默认 `off`，只有 `on` 注册路由，否则两条路由都是 404。与 `CJ_ME_PROFILE` 互相独立。

## 打开开关的前提

1. 迁移 0075 已在香港。
2. 写明头像这一项的隐私政策已发布。
3. 旅客手上的 App 构建在「我的」里能换和去掉头像。

## 接口

- `GET /v4/me/avatar`
- `PUT /v4/me/avatar`，`Content-Type: application/octet-stream`，正文为 JSON，不超过 256 字节，恰好两个键：`{"version":"ME-AVATAR.1","avatar_id":"koi"}`。

两条成功时都返回 200 与 `{"version":"ME-AVATAR.1","avatar_id":<值>}`，响应一律 `Cache-Control: no-store`。读取不创建任何行。

`avatar_id` 只能是 `panda`、`monkey`、`koi`、`crane`、`lantern`、`xiaolongbao`、`train`、`teapot`、`dragon`、`rabbit`、`cat`、`yak`、`tiger`、`deer`、`camel`、`swallow` 之一，或 `null`（没有头像）。`PUT` 带 `null` 即去掉。客户端遇到自己不认识的值按没有头像显示。

鉴权与 `/v4/me/profile` 相同：账号只从令牌取。不接受 query string。

## 错误

响应体 `{"failure": "<code>"}`，请求校验或准入在写入前失败时不写入。PUT 在事务内提交前复核身份，拒绝或身份改变会中止事务。提交后仍要复核身份，拒绝时不返回头像。

| 状态 | `failure` | 含义 |
|---|---|---|
| 400 | `invalid` | 值不在列表里、缺键、多键、重复键、版本不对、带 query |
| 401 | `unavailable` | 没带 Bearer |
| 403 | `unavailable` | 令牌不被接受、账号被挡、已注销或身份已变 |
| 404 | — | 开关关着 |
| 413 | `unavailable` | 正文超过 256 字节 |
| 415 | `unavailable` | Content-Type 不对 |
| 503 | `unavailable` | 暂时不可用，PUT 结果可能未知 |

`GET /v4/me/profile` 不含头像。仅设置头像时，资料的 `updated_at` 仍为 `null`。更换或移除头像不改变已有资料时间。实际修改资料时才更新时间，包括清空最后一项。注销账号时随行级联删除。

## PUT 没有可信回执时

PUT 只有收到符合本版本、原账号和本次选择的 200 才能确认成功。403 也可能来自提交后的身份检查，503、断线、超时或回执不匹配时也不能推断已回滚。不得自动重发 PUT 或用反向写入补偿。失去准入时先停止，不能借另一账号读回。

恢复原环境和原账号的准入后，可重新 GET 当前头像。发出和接收时都要检查会话，并丢弃早于后续操作的结果。只用已验证的原始编号或显式 null 对照目标值，未知编号按空头像展示的兼容规则不能证明移除成功。读回失败或值不符时不能声称原操作成功。即使相符也只能确认当前状态，不能证明是哪次 PUT 生效。本版本没有按动作号查询历史回执的接口。需要再改时由旅客基于当前值重新选择。
