# R1 image sources

Artwork briefs and naming are specified in [#2138](https://github.com/JTCAO515/G2C/issues/2138). Each row in `assets.v1.json` records the source prompt, tool and generation date. The catalog uses universal @3x images.

| ID | Date | Tool and source |
|---|---|---|
| `fixture.ra1.placeholder` | 2026-12-01 | Solid swatch made with Pillow and pillow-heif for [RA-1](https://github.com/JTCAO515/G2C/issues/2167). Used by the asset checks. |

## RA-2 city covers and ideas

The 24 illustrations were generated on 2026-12-01 with ChatGPT's built-in image generation. The entries use style A and the individual briefs in [#2138 §§1–3](https://github.com/JTCAO515/G2C/issues/2138). The release artwork contains the picture only. The text used in the review gallery comes from the specification and the bundled bilingual hooks.

Output: universal @3x HEIC, sRGB, quality 80. The conversion crops to the specified aspect and scales within the per-image limits.

## RA-3 options and how-to illustrations

The 12 option illustrations and 41 individual how-to panels were generated on 2026-12-01 with ChatGPT's built-in image generation, following style A and B and the subjects in [#2138 §§1, 4, 6](https://github.com/JTCAO515/G2C/issues/2138). Multi-panel sets were generated together, then separated into square image files. Panels that added an extra ink color, a logo-like symbol, visible faces or code-like detail were regenerated.

Output: universal @3x HEIC, sRGB, quality 80. `LioHowTo.v1.json` contains the separate bilingual text based on the specification. The wording for taking the printed slip is noted in the RA-3 record.

## RA-4 Lio eyes and stickers

The 16 transparent 1024 × 1024 PNGs were created with ChatGPT's built-in image generation on 2026-12-01. The prompts and names are specified in [#2138 §5](https://github.com/JTCAO515/G2C/issues/2138). The bundled files match [the original attachments](https://github.com/JTCAO515/G2C/issues/2170#issuecomment-7311223201) byte for byte. [JT approved 01–16](https://github.com/JTCAO515/G2C/issues/2170#issuecomment-7338770010) on 2026-12-02 and authorized the bundle budget exception for those exact originals. The checker pins the approval and each PNG's SHA-256.

## R1 素材声明

### 字体

- 上游：Adobe Source Han Serif SC Heavy 2.003。Copyright 2017–2022 Adobe。
- 随包文件：`Fonts/LioTravelSerifSC-Heavy.otf`，2,513,176 字节。修改版使用 Lio Travel Serif SC 名称，遵守 Adobe 对 Source 的保留字体名条款。
- 许可：SIL Open Font License 1.1。完整的上游版权声明和许可随包保存在 [Fonts/OFL.txt](Fonts/OFL.txt)。
- 上游文件 SHA-256：`d033af54f96530476faed924ab5d5e9e6ef0833495670fd57bab9a7758398048`。
- 子集文件 SHA-256：`5b369475592e14c95fc4e13685b92224be2fddd9dc4bde2172ab0f8eec4e2b67`。

#### 复现子集

从仓库根目录执行。子集保留 3,885 个 Unicode 字符，包括 GB2312 一级字、R1 规格和素材清单汉字、现有热门路线与行程预览汉字、常用标点和可打印 ASCII。

```sh
font_work=$(mktemp -d)
python3 -m venv "$font_work/venv"
"$font_work/venv/bin/python" -m pip install fonttools==4.63.0
curl -fL 'https://raw.githubusercontent.com/adobe-fonts/source-han-serif/2.003R/OTF/SimplifiedChinese/SourceHanSerifSC-Heavy.otf' \
  -o "$font_work/SourceHanSerifSC-Heavy.otf"
printf '%s  %s\n' 'd033af54f96530476faed924ab5d5e9e6ef0833495670fd57bab9a7758398048' \
  "$font_work/SourceHanSerifSC-Heavy.otf" | shasum -a 256 -c -
"$font_work/venv/bin/python" - "$font_work/characters.txt" <<'PY'
import re
import subprocess
import sys
from pathlib import Path

# The source inputs are fixed to the R0-1 tree used for this subset.
source = "e571441402a591d3d7c1d9daba219680765176f2"
base = "ios/Modules/CJShell/Sources/CJLioUser"
inputs = [
    "docs/design/redesign/assets.md",
    "docs/design/redesign/spec.md",
    f"{base}/LioRoadbookTemplates.swift",
    f"{base}/LioRoadbookPreview.swift",
    f"{base}/LioTripHomePreview.swift",
]
level_one = {
    bytes((row, column)).decode("gb2312")
    for row in range(0xB0, 0xD8)
    for column in range(0xA1, 0xFF if row < 0xD7 else 0xFA)
}
assert len(level_one) == 3755
text = "\n".join(subprocess.check_output(["git", "show", f"{source}:{path}"], encoding="utf-8")
                 for path in inputs)
names = set(re.findall(r"[\u3400-\u4DBF\u4E00-\u9FFF\U00020000-\U0003134F]", text))
punctuation = "，。！？；：、（）【】《》〈〉「」『』〔〕…—–·‘’“”"
ascii_printable = {chr(code) for code in range(0x20, 0x7F)}
characters = level_one | names | set(punctuation) | ascii_printable
Path(sys.argv[1]).write_text(",".join(f"U+{ord(character):04X}" for character in sorted(characters)),
                            encoding="ascii")
print(f"{len(characters)} Unicode scalars")
PY
PYTHONHASHSEED=0 "$font_work/venv/bin/pyftsubset" "$font_work/SourceHanSerifSC-Heavy.otf" \
  --unicodes-file="$font_work/characters.txt" \
  --no-ignore-missing-unicodes --no-recalc-timestamp \
  '--name-IDs=*' '--name-languages=*' --name-legacy \
  --output-file="$font_work/subset.otf"
PYTHONHASHSEED=0 "$font_work/venv/bin/python" - "$font_work/subset.otf" "$font_work/LioTravelSerifSC-Heavy.otf" <<'PY'
import sys
from fontTools.ttLib import TTFont

postscript = "LioTravelSerifSC-Heavy"
family = "Lio Travel Serif SC"
full = f"{family} Heavy"
names = {
    1: family, 2: "Heavy", 3: f"{postscript};2.003",
    4: full, 6: postscript, 16: family, 17: "Heavy", 18: full,
    20: postscript, 21: family, 22: "Heavy", 25: "LioTravelSerifSC",
}
with TTFont(sys.argv[1], recalcTimestamp=False) as font:
    for record in font["name"].names:
        if record.nameID in names:
            record.string = names[record.nameID]
    cff = font["CFF "].cff
    top = cff.topDictIndex[0]
    cff.fontNames[0] = postscript
    top.FullName = full
    top.FamilyName = family
    if hasattr(top, "FDArray"):
        for index, dictionary in enumerate(top.FDArray):
            dictionary.FontName = f"{postscript}-{index}"
    font.save(sys.argv[2])
PY
shasum -a 256 "$font_work/LioTravelSerifSC-Heavy.otf"
```
