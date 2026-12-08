# Go2China 外测管理页（Vercel）

## 创建部署

在独立 Vercel 项目中连接 G2C 仓库。Root Directory 选 `vercel-beta-admin`，Framework 选 Other，Build Command 留空。输出目录 `public` 及安全响应头已在 `vercel.json` 中配置。这组静态文件仅包含页面外壳。

绑定专用的 `*.go2china.space` 子域，例如 `beta-admin.go2china.space`。管理员通过 `jtadmin.go2china.space` 登录。浏览器使用现有员工会话直接向香港域读取账号列表，录入表单也直接提交到香港域。

## 接通香港工作台

按 [香港工作台流程](../deploy/hk/jt-workbench/README.md#接入外测用户页1883) 发布相同版本的后台和只读快照目录。确认 Vercel 域名后，在香港工作台的 `/srv/g2c-beta/jt-workbench/images.env` 加一行 `JT_WORKBENCH_BETA_FRONTEND_ORIGIN=https://beta-admin.go2china.space`（实际批准的域名，结尾不加斜杠），快照目录 `beta-read` 已存在时 `install.sh` 会自动叠加 `compose.external-beta.yaml`，以后重装也保留这一行。

香港工作台只接受配置的页面来源，并在读取和录入时分别检查管理员角色。录入仍校验员工会话的 CSRF 令牌。环境变量为空时，Vercel 读取入口返回 404，原工作台入口独立可用。`.vercel.app` 预览可检查静态页面，正式员工会话采用同站域名。

## 验收与回滚

上线验收依次检查：新域名由 Vercel 服务、未登录或普通员工无法读取、管理员可读一小时内的快照（过期或时间超前的不显示账号）、非批准来源被拒绝、带有效 CSRF 的名单下载从香港返回。Vercel 域名不接收录入表单。回滚外部入口时撤下对应 Vercel 部署或清除工作台的 `JT_WORKBENCH_BETA_FRONTEND_ORIGIN`，保留现有工作台。
