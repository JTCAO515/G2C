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

响应体 `{"failure": "<code>"}`，任何错误都不写入。

| 状态 | `failure` | 含义 |
|---|---|---|
| 400 | `invalid` | 值不在列表里、缺键、多键、重复键、版本不对、带 query |
| 401 | `unavailable` | 没带 Bearer |
| 403 | `unavailable` | 令牌不被接受、账号被挡、已注销或身份已变 |
| 404 | — | 开关关着 |
| 413 | `unavailable` | 正文超过 256 字节 |
| 415 | `unavailable` | Content-Type 不对 |
| 503 | `unavailable` | 暂时不可用，可重试 |

`GET /v4/me/profile` 不含这一项。注销账号时随行级联删除。
