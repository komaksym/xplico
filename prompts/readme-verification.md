Create one local visual icon-tile contrast diagram (Option C) for the Xplico README in native light and dark variants.

## Image Specifications

- Type: Infographic
- Layout: bento-grid (two equal panels with 2x2 bespoke vector icon tiles)
- Style: stripe-editorial-native-dark-light (matches xplico-hero-light.png and xplico-hero-dark.png)
- Aspect Ratio: 16:9 (1920 x 1080)
- Language: English
- Renderer: local HTML rendered offline via build_slot4_optC.py (Playwright light/dark) and exported to RGB JPEG (quality 95, 4:4:4)

## Color Palette (Xplico native light and dark)

- Light canvas: #FFFFFF, panel: #F6F8FA, hairline: #D8DEE4 / #C3CDD8, ink: #0A2540
- Dark canvas: #0D1117, panel: #121823, hairline: #212B3D / #2E3A51, ink: #E6EDF3
- Semantic slab tones: mint (#059669 / #34D399) for Xplico checks, amber (#D97706 / #FBBF24) for You judge

## On-image text (29 words):

- Title: Checked or judged?
- Panel 1 label: Xplico checks
- Panel 1 badge: AUTOMATED
- Panel 1 item: Cited lines
- Panel 1 item: Exact quotes
- Panel 1 item: Symbols & counts
- Panel 1 item: OCR & audio
- Panel 2 label: You judge
- Panel 2 badge: HUMAN AUDIT
- Panel 2 item: Prose truth
- Panel 2 item: Missing context
- Panel 2 item: Link targets
- Panel 2 item: Arrows & pacing

## Layout & Visual Elements

- Adaptive HTML source snapshot stored at docs/media/readme/verification.html with prefers-color-scheme light and dark CSS variables.
- Heavy sans title above two flat, gradient-free bento panels: mint-accented automated checks on the left, amber-accented human audit on the right.
- Each panel contains a 2x2 grid of bespoke SVG mini-illustrations paired with short labels sized for 390px mobile legibility.
