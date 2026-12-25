# Lio's Picks 图片资产版权 / 来源清查清单（Issue `#3646`）

- **最近更新**：`2026-12-26`（`feat/picks-images-474-complete`，基于 `main @ 997f53326`；初版审计 `2026-12-25`）
- **关联议题**：`#3646`（M5 缺口 [P1]：陌生海外新用户冷启动 / Onboarding、空态异常引导与 Lio's Picks 正版图片资产）、`#1987`（地点示意图清单）、`#2392`（Lio's Picks 内容审校）、`#3541`（沪京试点包）
- **诚信声明**：本文件仅记录仓库中**已实测核对**的元数据、文件数量、字节数、哈希与来源声明；**不伪造任何图片文件，不将未经法律/人工复核的条目标记为“已核实可商用”**。所有标为“待 JT 确认/补齐”的事项必须由 JT 或指定法务/审校角色完成签字后再关闭 `#3646`。

---

## 1. 审计总览（474/474 全量接入完成）

| 数据集 / 路径 | 用途 | 总条目 / 文件数 | 记录来源 / 许可 | 仓库内二进制 | 当前状态 |
|---|---|---:|---|---|---|
| `ios/Modules/CJShell/Sources/CJLioUser/Resources/LioPlaces.v1.json` (`g2c-places-app.1`) | App 端 14 城地点基础库（SHA-256 `7308b34ee6d3605841141ccaf73a48642c86b0fb1ec807d62b3ccf988ce4c159`） | **474** | `thumb` 字段 **474/474** 非空（保持 `<id>_thumb.png` 清单契约，其余 18 个字段与 5 语种 sidecar 不变） | 无图片二进制 | 已由 `validate.py --write` 同步 |
| `knowledge/places/images/manifest.v1.json` (`g2c-place-images.1`) | 全量地点 AI 示意插画清单（`1600×1200` 原图 + `512×512` 缩略图） | **474**（既有 199 + Codex 新增 275） | `license: "ai-generated"`，模型：`OpenAI ImageGen（内置工具，版本未披露）`，标注：`示意图 / Illustration`，逐条保存完整英文提示词与原 PNG SHA-256 | **0**（`raw/` 大 PNG 严禁入库，留在仓库外） | **覆盖 474/474（100%）**；0 孤儿、0 重复；待补商用条款与人工抽查签字 |
| `ios/Modules/CJShell/Sources/CJLioUser/Resources/PlaceThumbs/*.jpg` | iOS 端随包离线缩略图（`CJLioUser` 资源目录，`.copy("Resources/PlaceThumbs")`，**不打进 `G2CWidgets.appex`**） | **474** `.jpg` | 与 `manifest.v1.json` 474 个 `id` **1:1 精确匹配**；总计 **22,773,562 字节**（约 21.72 MiB）；`LioPlaceThumbnailResolver` 严格校验 `.png` 清单名后映射同名 `.jpg` | **474** `.jpg` | 已接入并通过 `swift test` 全量离线读图校验 |
| `android/app/src/main/assets/tf105h/PlaceThumbs/*.jpg` | Android 端随包离线缩略图（与 iOS 目录 474 个文件逐字节一致） | **474** `.jpg` | 既有 199 张（`384×384` baseline JPEG，8,884,939 字节）+ Codex 新增 275 张（`512×512` sRGB quality 82 无元数据 JPEG，13,888,623 字节） | **474** `.jpg` | 已接入；`tf105h/LioPlaces.v1.json` 335 条核心地点 `thumb` 已同步 |
| `ios/Modules/CJShell/Sources/CJLioUser/Resources/LioSignInPhotos.xcassets` + `LioSignInAPhotos.swift` | 登录页照片墙（**非 Picks 卡片资产**） | **42** | CC BY 2.0 (18)、CC BY-SA 2.0 (13)、CC0 1.0 (9)、CC BY-SA 4.0 (1)、CC BY-SA 3.0 (1)；对应 `web/assets/sights/CREDITS.md` | **42** imageset | **严禁混用于 Picks**（`LioPicksPresentation.swift` 明确禁止替代） |
| `ios/Modules/CJShell/Sources/CJLioUser/Resources/Redesign/RedesignAssets.xcassets` + `NOTICE.md` | R1 城市封面/点子/操作步骤插画及 Lio 贴纸（**非 Picks 场所图**） | 按 `assets.v1.json` 管理 | ChatGPT 内置文生图（`2026-12-01`）；Lio 贴纸 01–16 由 JT 于 `2026-12-02` 批准（`#2170`） | 已随包 | 与 Picks 场所版权清单独立管理 |

### 1.1 `manifest.v1.json` 生成批次明细

- 既有批次（199 条，景点，`2026-11-27`: **111**，`2026-11-28`: **45**，`2026-12-02`: **43**）；随包 `.jpg` 为 `384×384` baseline JPEG，本次完整保留未重画、未放大。
- Codex 新增批次（275 条，`2026-12-26`）：
  - Batch 1 景点：**52** 条（北京 25、上海 25、苏州 2）
  - Batch 2 非景点核心：**139** 条（餐饮 45、酒店 39、购物 55）
  - Batch 3 交通枢纽：**84** 条
  - 新增随包 `.jpg` 规格：`512×512` sRGB quality 82 无元数据 JPEG（含 baseline `0xFFC0` 与 progressive `0xFFC2`），合计 **13,888,623 字节**，全部 275/275 通过 `thumbs_jpg.sha256` 校验。
- 许可字段：`ai-generated`（474/474）。
- 强制标注字段：`label_zh = "示意图"`、`label_en = "Illustration"`（474/474）。
- 孤儿与重复检查：`manifest.v1.json` 中不在 `LioPlaces.v1.json` 里的 ID = **0**；重复 ID = **0**。
- 原 PNG 实测校验范围：本工作区用 `check_images.py check --manifest .../patch.v1.json --files .../raw` 实测校验了新增 **275 对**原 PNG（1600×1200 + 512×512）；既有 **199 对**原 PNG 未在本次交付目录中，故本轮未重新校验其仓库外原图文件。

### 1.2 JT D2 随包策略结论

- 按 `#3646` 交接与 JT D2 方向，两端统一采用**随包 `.jpg` 离线读图**方案（原方案 A）：
  - 清单 `manifest.v1.json` 与 `LioPlaces.v1.json` 继续保留 `<id>_thumb.png` 命名与原 PNG SHA-256 契约；
  - iOS 与 Android 两端 `PlaceThumbs/` 目录统一随包携带全部 **474 张 `<id>_thumb.jpg`**，逐字节一致；
  - iOS `LioPlaceThumbnailResolver` 严格拒绝路径遍历、符号链接逃逸与非法文件名，并将 `<stem>.png` 安全映射到随包 `<stem>.jpg`（不做 `.png` 回退，缺图/空文件安全返回 `nil` 触发渐变降级态）；
  - `G2CWidgets.appex` 仅依赖 `CJLioLiveActivity`，不包含 `PlaceThumbs/` 资源目录。
- 注：本文件仅如实记录本分支已核验的代码与交付数据；GitHub `#3646` 议题上当前无文字评论，如需留存 JT 对 D2、商用条款及人工视觉抽查的正式签字意见，请在合并/关闭 `#3646` 前由总控或 JT 在议题中补签。

---

## 2. 按品类与城市覆盖（基于 `LioPlaces.v1.json` 474 条）

### 2.1 按品类统计

| 品类 | 库内总数 | `manifest.v1.json` 已登记 | iOS / Android 随包 `.jpg` | 缺失数 | 覆盖率 |
|---|---:|---:|---:|---:|---:|
| `attraction`（景点） | 251 | 251 | 251 | **0** | **100.0%** |
| `food`（餐饮） | 45 | 45 | 45 | **0** | **100.0%** |
| `hotel`（酒店） | 39 | 39 | 39 | **0** | **100.0%** |
| `shopping`（购物） | 55 | 55 | 55 | **0** | **100.0%** |
| `hub`（机场/火车站枢纽） | 84 | 84 | 84 | **0** | **100.0%** |
| **合计** | **474** | **474** | **474** | **0** | **100.0%** |

### 2.2 14 城完整明细

| 城市 | 总数 | 景点 | 餐饮 | 酒店 | 购物 | 枢纽 | 缺图合计 |
|---|---:|---:|---:|---:|---:|---:|---:|
| `beijing` | 66 | 38 | 8 | 3 | 7 | 10 | **0** |
| `chengdu` | 48 | 28 | 5 | 5 | 4 | 6 | **0** |
| `chongqing` | 47 | 27 | 2 | 6 | 5 | 7 | **0** |
| `guangzhou` | 55 | 30 | 6 | 5 | 7 | 7 | **0** |
| `guilin` | 12 | 4 | 2 | 1 | 0 | 5 | **0** |
| `hangzhou` | 19 | 8 | 2 | 1 | 2 | 6 | **0** |
| `kunming` | 16 | 7 | 2 | 0 | 3 | 4 | **0** |
| `nanjing` | 21 | 12 | 1 | 1 | 3 | 4 | **0** |
| `qingdao` | 23 | 12 | 2 | 0 | 2 | 7 | **0** |
| `shanghai` | 44 | 29 | 1 | 2 | 5 | 7 | **0** |
| `shenzhen` | 57 | 27 | 6 | 6 | 10 | 8 | **0** |
| `suzhou` | 23 | 12 | 1 | 1 | 3 | 6 | **0** |
| `xiamen` | 14 | 7 | 1 | 1 | 2 | 3 | **0** |
| `xian` | 29 | 10 | 6 | 7 | 2 | 4 | **0** |
| **合计** | **474** | **251** | **45** | **39** | **55** | **84** | **0** |

---

## 3. 版权合规与剩余待办清单（Pending JT — 严禁提前勾掉）

1. **已完成（本次 PR）**
   - `manifest.v1.json` 合并至 **474/474**（100% 覆盖、0 孤儿、0 重复），新增 275 对原 PNG 通过 `check_images.py --files`，全量通过 `check_images.py --release`。
   - 两端统一随包 **474 张 `<id>_thumb.jpg`**（iOS `Resources/PlaceThumbs/` 与 Android `assets/tf105h/PlaceThumbs/` 逐字节一致），`LioPlaceThumbnailResolver` 对齐 `.jpg` 安全映射与降级态，Android `tf105h/LioPlaces.v1.json`（335 条核心地点）已同步。
   - iOS UI 标注通过 `LioPicksCopy.illustration(_:)` 覆盖全部 7 语种；Android HK 探针当前仅支持中/英双语，标注为 `"示意图" / "Illustration"`。
2. **AI 生成资产商用权与 App Store / Google Play 披露复核（待 JT 正式签字）**
   - 核对 474 条 `OpenAI ImageGen` 生成插画在生成当日所属账号服务条款下的商业分发权限（清单中模型版本记录为「版本未披露」）。
   - 确认商店提审信息与 UI 中持续保留清晰的「示意图 / Illustration」标识。
3. **既有 199 对仓库外原 PNG 归档与哈希复验（待 JT / 发布运维）**
   - 如需全量 474 对原 PNG 复验，将既有 199 对与新增 275 对汇齐到仓库外临时目录后执行 `check_images.py check --files <dir> --release`，并归档旧 199 张 `384×384` `.jpg` 的转码溯源记录。
4. **人工视觉安全抽查签字（待 JT / 审校）**
   - 脚本无法自动识别图像内容；需人工抽查/复核 474 张插画中**无水印、无品牌 Logo、无清晰可读文字、无可识别真人肖像**。
5. **`#3646` 其他验收项（本 PR 不关闭 `#3646`）**
   - 首次价值展示与定位/通知权限请求时机优化、断网/限流/模型降级友好引导与可恢复空态仍需在 `#3646` 全部验收完成后再关闭议题。
6. **严禁替代红线**
   - 严禁把 `LioSignInPhotos.xcassets`（含 CC BY / CC BY-SA 署名义务与场景错配风险）或 `MetroTile-*` 借用到 Lio's Picks 卡片；严禁从第三方平台抓取无授权实拍图。

---

## 4. 可复现校验命令

```bash
# 1. 校验新增 275 对原 PNG 与合并后 474/474 发布覆盖率
python3 -B knowledge/places/images/check_images.py check --manifest /Users/jtsm5p/Antigravity/codex-place-images-275/.work/patch.v1.json --files /Users/jtsm5p/Antigravity/codex-place-images-275/raw
python3 -B knowledge/places/images/check_images.py check --release

# 2. 校验地点库、生成副本与沪京试点包
python3 -B knowledge/places/validate.py
PYTHONPATH=backend/strict_json python3 -B scripts/picks_pilot_pack.py validate
PYTHONPATH=backend/strict_json python3 -B scripts/picks_pilot_pack.py check-candidates

# 3. 复核 LioPlaces / manifest / iOS 与 Android PlaceThumbs 474/474 逐字节一致
python3 -B - <<'PY'
import collections, json, pathlib
places = json.loads(pathlib.Path("ios/Modules/CJShell/Sources/CJLioUser/Resources/LioPlaces.v1.json").read_text())["places"]
manifest = json.loads(pathlib.Path("knowledge/places/images/manifest.v1.json").read_text())["images"]
m_ids = {m["id"] for m in manifest}
p_ids = {p["id"] for p in places}
ios_dir = pathlib.Path("ios/Modules/CJShell/Sources/CJLioUser/Resources/PlaceThumbs")
and_dir = pathlib.Path("android/app/src/main/assets/tf105h/PlaceThumbs")
ios_files = {f.name: f.read_bytes() for f in ios_dir.iterdir() if f.is_file()}
and_files = {f.name: f.read_bytes() for f in and_dir.iterdir() if f.is_file()}
expected = {i + "_thumb.jpg" for i in m_ids}
print("places:", len(places), "manifest:", len(manifest), "orphans:", len(m_ids - p_ids), "missing:", len(p_ids - m_ids))
print("ios_exact:", set(ios_files) == expected, "android_exact:", set(and_files) == expected, "byte_identical:", ios_files == and_files)
print("by_cat:", dict(collections.Counter(p["category"] for p in places)))
PY
```
