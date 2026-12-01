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
