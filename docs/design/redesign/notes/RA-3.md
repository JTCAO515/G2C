# RA-3 探索选项与分步图解 · #2169

12 张探索选项插图按 `option.*` ID 读取。12 套图解共 41 格。每套有中英标题，每格有中英说明以及对应的图册名称。说明文字取自 #2138 §6，另存 `LioHowTo.v1.json`，图里只保留示意画面。

自行决定先按套生成同一线宽的整组图，再裁成单格。错用花色、有标识或不符合主体的候选重出。尺寸与压缩沿用 RA-2。为符合文件大小上限，12 张选项图实际为 196–218 像素见方，41 格图解为 327–451 像素见方。图解 JSON 在 SwiftPM 中单独登记。手机付款、点单的画面使用抽象几何色块，自行决定将出示付款码第 3 步的英文改为 `Take the printed slip`。原文中的 `receipt` 会触发现有文案扫描，中文仍为「拿小票」。

用 `uv run --project tooling/redesign --locked python -B -m tooling.redesign.check_howto` 复验双语字段、每套步数和图片引用。PR 附选项和各套分步对照。#2148 的界面接入和真机上的 44pt 小图、分页顺序及读屏转 #2139。

```json
[{"id":"metro","title_zh":"怎么坐地铁","title_en":"Taking the metro",
  "steps":[{"asset":"RDHowToMetro1","text_zh":"进站先过安检","text_en":"Bags go through security first"}]}]
```

上例只展示第一步。每套完整记录含 3–4 步。
