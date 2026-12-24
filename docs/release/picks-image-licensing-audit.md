# Lio's Picks 图片资产版权 / 来源清查清单（Issue `#3646`）

- **审计日期**：`2026-12-25`（基于 `origin/main` `ae462e9af`）
- **关联议题**：`#3646`（M5 缺口 [P1]：陌生海外新用户冷启动 / Onboarding、空态异常引导与 Lio's Picks 正版图片资产）、`#1987`（地点示意图清单）、`#2392`（Lio's Picks 内容审校）、`#3541`（沪京试点包）
- **诚信声明**：本文件仅记录仓库中**已实测核对**的元数据、文件数量与来源声明；**不伪造任何图片文件，不将未经法律/人工复核的条目标记为“已核实可商用”**。所有标为“待 JT 确认/补齐”的事项必须由 JT 或指定法务/审校角色完成签字后再关闭 `#3646`。

---

## 1. 审计总览

| 数据集 / 路径 | 用途 | 总条目 / 文件数 | 记录来源 / 许可 | 仓库内二进制 | 当前状态 |
|---|---|---:|---|---|---|
| `ios/Modules/CJShell/Sources/CJLioUser/Resources/LioPlaces.v1.json` (`g2c-places-app.1`) | App 端 14 城地点基础库 | **474** | 仅存文件名字段 `thumb`（199 条非空，275 条为 `null`） | 无图片二进制 | 基线已冻结 |
| `knowledge/places/images/manifest.v1.json` (`g2c-place-images.1`) | 景点 AI 示意插画清单（`1600×1200` 原图 + `512×512` 缩略图） | **199** | `license: "ai-generated"`，模型：`OpenAI ImageGen（内置工具，版本未披露）`，标注：`示意图 / Illustration` | **0**（原 PNG 按 `knowledge/places/README.md` 存放在仓库外） | **待复核**：商用条款确认、原图 SHA-256 核验与人工去水印/人脸抽查 |
| `android/app/src/main/assets/tf105h/PlaceThumbs/*.jpg` | Android 端随包缩略图（提交 `c7cb22871` 合入） | **199** `.jpg` | 与 `manifest.v1.json` 的 199 个 `id` **1:1 精确匹配**（0 缺口、0 孤儿） | **199** `.jpg` | **待复核**：PNG → JPG 转码记录与仓库外原 PNG 哈希溯源 |
| `ios/Modules/CJShell/Sources/CJLioUser/Resources/PlaceThumbs/` | iOS 端随包缩略图（`LioPlaceThumbnailResolver.bundled` 查找路径） | **0** | 代码按 `.png` 文件名查找；无文件时优雅降级为 `LioPicksEditorialPalette.gradient` | **0** | **缺口待决**：需决定随包格式（HEIC/JPG/PNG）或受签远端分发 |
| `ios/Modules/CJShell/Sources/CJLioUser/Resources/LioSignInPhotos.xcassets` + `LioSignInAPhotos.swift` | 登录页照片墙（**非 Picks 卡片资产**） | **42** | CC BY 2.0 (18)、CC BY-SA 2.0 (13)、CC0 1.0 (9)、CC BY-SA 4.0 (1)、CC BY-SA 3.0 (1)；对应 `web/assets/sights/CREDITS.md` | **42** imageset | **严禁混用于 Picks**（`LioPicksPresentation.swift:8` 明确禁止替代） |
| `ios/Modules/CJShell/Sources/CJLioUser/Resources/Redesign/RedesignAssets.xcassets` + `NOTICE.md` | R1 城市封面/点子/操作步骤插画及 Lio 贴纸（**非 Picks 场所图**） | 按 `assets.v1.json` 管理 | ChatGPT 内置文生图（`2026-12-01`）；Lio 贴纸 01–16 由 JT 于 `2026-12-02` 批准（`#2170`） | 已随包 | 与 Picks 场所版权清单独立管理 |

### 1.1 `manifest.v1.json` 生成批次明细

- 生成日期分布：`2026-11-27`（**111** 条）、`2026-11-28`（**45** 条）、`2026-12-02`（**43** 条），合计 **199** 条。
- 许可字段：`ai-generated`（199/199）。
- 强制标注字段：`label_zh = "示意图"`、`label_en = "Illustration"`（199/199）。
- 孤儿条目检查：`manifest.v1.json` 中不在 `LioPlaces.v1.json` 里的 ID 数量 = **0**。

---

## 2. 按品类与城市覆盖缺口（基于 `LioPlaces.v1.json` 474 条）

### 2.1 按品类统计

| 品类 | 库内总数 | `manifest.v1.json` 已登记 | 缺失图片数 | 覆盖率 | 备注 |
|---|---:|---:|---:|---:|---|
| `attraction`（景点） | 251 | 199 | **52** | 79.3% | 缺口集中在京、沪、苏 3 城（见 2.2） |
| `food`（餐饮） | 45 | 0 | **45** | 0.0% | 沪京候选亦为 0 图 |
| `hotel`（酒店） | 39 | 0 | **39** | 0.0% | 沪京候选亦为 0 图 |
| `shopping`（购物） | 55 | 0 | **55** | 0.0% | 尚未生成示意插画或采购正版图 |
| `hub`（机场/火车站枢纽） | 84 | 0 | **84** | 0.0% | 需确认是否保持纯图标/文字卡片，无需配图 |
| **合计** | **474** | **199** | **275** | **42.0%** | **iOS 实际随包 0 张，Android 随包 199 张 `.jpg`** |

### 2.2 14 城完整明细

| 城市 | 总数 | 景点（有图 / 缺失） | 餐饮 | 酒店 | 购物 | 枢纽 | 缺图合计 |
|---|---:|---:|---:|---:|---:|---:|---:|
| `beijing` | 66 | 38（13 / **25**） | 8 | 3 | 7 | 10 | **53** |
| `chengdu` | 48 | 28（28 / 0） | 5 | 5 | 4 | 6 | 20 |
| `chongqing` | 47 | 27（27 / 0） | 2 | 6 | 5 | 7 | 20 |
| `guangzhou` | 55 | 30（30 / 0） | 6 | 5 | 7 | 7 | 25 |
| `guilin` | 12 | 4（4 / 0） | 2 | 1 | 0 | 5 | 8 |
| `hangzhou` | 19 | 8（8 / 0） | 2 | 1 | 2 | 6 | 11 |
| `kunming` | 16 | 7（7 / 0） | 2 | 0 | 3 | 4 | 9 |
| `nanjing` | 21 | 12（12 / 0） | 1 | 1 | 3 | 4 | 9 |
| `qingdao` | 23 | 12（12 / 0） | 2 | 0 | 2 | 7 | 11 |
| `shanghai` | 44 | 29（4 / **25**） | 1 | 2 | 5 | 7 | **40** |
| `shenzhen` | 57 | 27（27 / 0） | 6 | 6 | 10 | 8 | 30 |
| `suzhou` | 23 | 12（10 / **2**） | 1 | 1 | 3 | 6 | 13 |
| `xiamen` | 14 | 7（7 / 0） | 1 | 1 | 2 | 3 | 7 |
| `xian` | 29 | 10（10 / 0） | 6 | 7 | 2 | 4 | 19 |
| **合计** | **474** | **251（199 / 52）** | **45** | **39** | **55** | **84** | **275** |

### 2.3 缺失图片的 52 个景点 ID 清单（待补齐）

- **北京（25）**：`pl_bj_aolinpike`, `pl_bj_badachu`, `pl_bj_beihai`, `pl_bj_beijing_qiche`, `pl_bj_chaoyang_gongyuan`, `pl_bj_dajuesi`, `pl_bj_haiyangguan`, `pl_bj_huanghuacheng`, `pl_bj_kongmiao_guozijian`, `pl_bj_longtan`, `pl_bj_mingchengqiang`, `pl_bj_nanhai_elu`, `pl_bj_qianmen`, `pl_bj_simatai`, `pl_bj_taoranting`, `pl_bj_tiantan`, `pl_bj_yiheyuan`, `pl_bj_yuanboyuan`, `pl_bj_yuanlin_bowuguan`, `pl_bj_yuanmingyuan`, `pl_bj_yuyuantan`, `pl_bj_zhongshan_gongyuan`, `pl_bj_zhongyang_dianshita`, `pl_bj_zhoukoudian`, `pl_bj_zizhuyuan`
- **上海（25）**：`pl_sh_boli_bowuguan`, `pl_sh_changfeng_gongyuan`, `pl_sh_chengshi_guihua`, `pl_sh_chenshan`, `pl_sh_dangdai_yishu`, `pl_sh_dianying_bowuguan`, `pl_sh_dongfang_mingzhu`, `pl_sh_dongwuyuan`, `pl_sh_fengjing`, `pl_sh_gongqing_senlin`, `pl_sh_haiyang_shuizuguan`, `pl_sh_hanghai_bowuguan`, `pl_sh_long_meishuguan`, `pl_sh_luxun_gongyuan`, `pl_sh_moganshan_chuangyi`, `pl_sh_pudong_meishuguan`, `pl_sh_qibao`, `pl_sh_shanghai_guanfu`, `pl_sh_shanghai_keji`, `pl_sh_shanghai_lishi`, `pl_sh_shanghai_qiche`, `pl_sh_sheshan_tianwen`, `pl_sh_tianzifang`, `pl_sh_waitan`, `pl_sh_youzheng_bowuguan`
- **苏州（2）**：`pl_su_huanxiu`, `pl_su_keyuan`

---

## 3. 版权合规与待办清单（Pending JT — 严禁提前勾掉）

1. **AI 生成资产商用权与 App Store 披露复核（待 JT）**
   - 核对 199 条 `OpenAI ImageGen` 生成插画在生成当日所属账号服务条款下的商业分发权限（注意 `manifest.v1.json` 中模型版本记录为「版本未披露」）。
   - 确认 App Store / Google Play 提审信息与 UI 中均持续保留清晰的「示意图 / Illustration」标识（7 语种文案由 `LioPicksCopy.illustration(_:)` 提供）。
2. **仓库外原图归档与哈希复验（待 JT / 发布运维）**
   - 从仓库外受控存储取回 C2 原始 PNG 目录，运行 `check_images.py --files <dir> --release` 核验 `1600×1200` / `512×512` 尺寸与 SHA-256；补充核对 Android 随包 199 张 `.jpg` 的转码脚本与原 PNG 对应关系。
3. **人工视觉安全抽查签字（待 JT / 审校）**
   - 脚本无法自动识别图像内容；需人工确认 199 张插画中**无水印、无品牌 Logo、无清晰可读文字、无可识别真人肖像**。
4. **iOS 随包图片策略拍板（待 JT）**
   - 当前 iOS `LioPlaceThumbnailResolver` 仅查找 `.png`，且 `Resources/` 下 0 张缩略图；需在以下方案间二选一：
     - **方案 A**：将核验通过的 199 张缩略图转码为受控体积的 HEIC/JPG 随包放入 `PlaceThumbs/` 并更新解析器扩展名与体积预算；
     - **方案 B**：保持安装包轻量，由受签名的远端内容清单按需缓存下载（需保留断网时的 `LioPicksEditorialPalette.gradient` 降级）。
5. **缺图补齐优先级（待 JT）**
   - **P0**：先补齐北京（25）、上海（25）、苏州（2）合计 **52** 个缺失景点；
   - **P1**：沪京试点优先酒店/餐饮（参考 `knowledge/places/picks/PILOT-SH-BJ.md`）及全量 **45 餐饮 / 39 酒店 / 55 购物**；
   - **明确排除决策**：确认 **84 个交通枢纽（hub）** 是否保持纯图标卡片、不配图。
6. **严禁替代红线**
   - 严禁把 `LioSignInPhotos.xcassets`（含 CC BY / CC BY-SA 署名义务与同人/场景错配风险）或 `MetroTile-*` 借用到 Lio's Picks 卡片；严禁从大众点评、携程、Tripadvisor 或社交媒体抓取无授权实拍图。

---

## 4. 可复现只读审计命令

```bash
# 1. 校验 manifest.v1.json 元数据规范性（加 --files <C2目录> --release 可核验仓库外原图）
python3 -B knowledge/places/images/check_images.py check

# 2. 校验沪京试点 Picks overlay 与候选缺口清单（需 backend/strict_json 与含 cryptography 的 Python 环境）
PYTHONPATH=backend/strict_json python3 -B scripts/picks_pilot_pack.py validate
PYTHONPATH=backend/strict_json python3 -B scripts/picks_pilot_pack.py check-candidates

# 3. 复核 LioPlaces / manifest / Android PlaceThumbs / iOS Resources 数量一致性（只读）
python3 -B - <<'PY'
import collections, json, pathlib
places = json.loads(pathlib.Path("ios/Modules/CJShell/Sources/CJLioUser/Resources/LioPlaces.v1.json").read_text())["places"]
manifest = json.loads(pathlib.Path("knowledge/places/images/manifest.v1.json").read_text())["images"]
m_ids = {m["id"] for m in manifest}
p_ids = {p["id"] for p in places}
android_stems = {f.stem for f in pathlib.Path("android/app/src/main/assets/tf105h/PlaceThumbs").iterdir() if f.is_file()}
ios_thumbs = list(pathlib.Path("ios/Modules/CJShell/Sources/CJLioUser/Resources").rglob("*_thumb*"))
print("places:", len(places), "by_cat:", dict(collections.Counter(p["category"] for p in places)))
print("manifest:", len(manifest), "orphans:", len(m_ids - p_ids))
print("android_exact_match:", android_stems == {i + "_thumb" for i in m_ids})
print("ios_bundled_thumbs:", len(ios_thumbs))
print("missing_by_cat:", dict(collections.Counter(p["category"] for p in places if p["id"] not in m_ids)))
PY
```
