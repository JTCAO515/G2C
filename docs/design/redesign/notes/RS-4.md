# RS-4 行程海报与分享渲染器

- `RDShare` 开启后，从「行程 → 离线与导出」打开一份路书，可在 PDF 旁生成海报。海报有插画、地图、纯字三种，本机渲染为 1080×1920 像素，预览后交给 iOS 分享面板。
- 自行决定：无城市封面使用 `surfaceSunken` 占位；无已核实的公开停靠点坐标时禁用地图款。固定画布放不下完整行程时列出剩余天数。输出使用城市、日期与已匹配的公开计划站点，省略未经核实的自填地点、用户行程标题、交通预订、住宿、地址和备注。
- `LioShareRenderer.render(_:pixels:colorScheme:)` 返回 `CGImage`。iOS 以 `LioSharedImage` 包装后交给 `LioShareSheet`。引用卡使用 `LioQuoteCardView(text:language:)` 与 `LioQuoteCardView.pixels`，聊天长按菜单由 RC-6 接线。
- 图片与二维码在内存中生成。二维码固定为 `https://go2china.space`。
