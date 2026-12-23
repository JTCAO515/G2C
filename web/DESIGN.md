# go2china.space design direction (Website 2.0)

Aligned with App 2.0 visual language: warm ivory canvas, restrained rose/plum ambient glows, deep plum primary actions, frosted light glass surfaces, Lio the lion-dance mascot, and neo-Chinese watercolor spot illustrations.

## Subject & honest boundaries

International travellers visiting mainland China. The brand is **Go2China** and the AI travel adviser is **Lio** (never use internal codenames such as CJ Agent). Describe clearly what Go2China prepares and where bookings/payments actually happen (DiDi, 12306, Trip.com, Amap). Do not leave negative placeholders for unlaunched services.

## Palette

| Token | Hex | Use |
|---|---|---|
| Warm ivory | `#FAF7F5` | Page background |
| Surface | `#FFFFFF` | Elevated cards |
| Soft plum tint | `#F4EEF3` | Segmented tab tracks, tool icon wells |
| Deep plum | `#463549` / `#573652` | Headings, primary CTA buttons |
| Muted plum | `#625565` | Secondary text (WCAG AA+) |
| Cinnabar accent | `#C23F3C` | Restrained badges and dots |
| Verified jade | `#1E7A56` | Verified/reason checkmarks |

## Type & China direct access

- Self-hosted **Onest** (Latin + Cyrillic) and **IBM Plex Sans Arabic** (`assets/fonts/`). Japanese, Korean and Chinese use high-quality system sans stacks with explicit `:lang(ja)` / `:lang(ko)` rules.
- **Zero third-party requests**: no Google Fonts, no external CDNs, no analytics/tracking scripts.
- All hero and interactive workbench copy is rendered as static SSR HTML via Astro (`output: 'static'`) so both search engines and AI answer engines can read full content without executing JavaScript.
