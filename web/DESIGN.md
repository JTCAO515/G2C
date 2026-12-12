# go2china.space design direction

Read this before changing the page. It exists so the site keeps looking like a real travel product, not a template.

## Subject

Foreign travellers in mainland China. The page sells one thing: a personal agent in your pocket (CJ Agent) and the tools in the app. Describe what the app actually does (#1839), including where travellers complete a booking. Mark the planned concierge service as unavailable, with no booking button or promise of human follow-up. Everything on the page should be about travelling in China; if a sentence would fit any other app's site, rewrite it.

References that informed this direction: Mindtrip (real photography, big plain headlines, solid colour story panels), Flighty (the product's real UI as the hero), Layla and Wanderlog (one clear call to action).

## Palette

| Token | Hex | Use |
|---|---|---|
| Paper | `#FFFFFF` | Page background |
| Stone | `#F3F2EF` | Alternate section background, form fields |
| Ink | `#1D1D1B` | Text, dark buttons |
| Muted | `#62605B` | Secondary text |
| Cinnabar | `#C41E24` | The CTA, CJ Agent, from the mascot's red |
| Jade | `#0D6450` | Trip links and helpful details, from the mascot's jade |
| Porcelain | `#1F3A68` | The privacy panel, after blue-and-white porcelain |
| Gold | `#E0B04E` | Small highlights on dark panels only |

Solid colours only: no gradients, glows, glass or blur.

## Type

- One family: **Onest** (self-hosted, Latin and Cyrillic, 400/500/600/700). Arabic uses **IBM Plex Sans Arabic**; Chinese uses the system font (PingFang SC, Microsoft YaHei, Noto Sans CJK).
- Headlines are bold and tight (letter-spacing about -0.025em); no italics, no coloured or italic accent word.
- Body 18px with 1.55 line height, lines under about 70 characters.
- Sentence case everywhere. No all-caps labels, no eyebrows above headings, no 01/02/03 markers.

## Layout and components

- The cover uses one real photograph of China at a time. Visitors choose a scene from the thumbnails. The phone chat sits over a separate street photograph in the product section.
- Story panels are flat colour blocks with a 28px radius; photos 18px; inputs 12px; buttons are pills.
- Tabular facts go in real tables or rows, not identical cards.
- No icon tiles, no pill badges above headlines, no feature-card grids.

## Motion

- The chat demo moves on its own because it shows the product (typing, deleting, sending). The photo wall swaps one photo at a time. The redaction demo and the scenario tabs were removed in #1839: the site does not show or promise a capability the product does not have yet.
- Use a different travel photograph at each location, with at least 2048 pixels on the long edge. The cover, the sign-in photographs and the iOS screenshot tour change only on request. Trip photos take visitors to an editable chat suggestion.
- No fade-up on scroll. Respect `prefers-reduced-motion`: show final states, stop the photo swaps.

## China access

- No third-party requests from the browser: fonts, images and scripts are served from go2china.space.
- The early access form posts to `/api/early-access` on the same domain; the server forwards it to Jotform.
- The Guangzhou business companion request form (#1777, off until the privacy policy is public) posts to `/api/service-request` on the same domain. Its submit button is ink, not cinnabar, keeping the header’s red account button distinct from the iPhone application further down the page.
