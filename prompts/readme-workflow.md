Create one local 4-stage pipeline diagram for the Xplico README in native light and dark variants.

## Image Specifications

- Type: Infographic
- Layout: 4-stage pipeline (three top stages linked by file pills over one full-width independent audit bar)
- Style: stripe-editorial-native-dark-light (matches xplico-hero-light.png and xplico-hero-dark.png)
- Aspect Ratio: 16:9 (1920 x 1080)
- Language: English
- Renderer: local HTML rendered offline via build_slot3_workflow.py (Playwright light/dark) and exported to RGB JPEG (quality 95, 4:4:4)

## Color Palette (Xplico native light and dark)

- Light canvas: #FFFFFF, card: #F6F8FA, hairline: #E3E8EE / #CBD5E1, ink: #0A2540
- Dark canvas: #0D1117, card: #0E1320, hairline: #1F2738 / #2A3348, ink: #ECEFF4
- Semantic slab tones: SLAB_TONES (light) and SLAB_TONES_DARK (dark) from src/xplico/styles.py (lavender, sky, amber, mint)

## On-image text (key labels):

- Title: How Xplico works
- Subtitle: Capture once. Your agent writes the storyboard; Xplico checks and renders; an independent reviewer audits before handoff.
- Stage 1: 1. Capture (Pull request / git diff -> map.json; Files & hunks, Symbols & call graph, Writes map.json locally)
- Stage 2: 2. Write storyboard (map.json + diff -> board.json; Cited file:line quotes, Checked claims, Scene beats & review questions)
- Stage 3: 3. Check & render (board check · OCR & ink gates; video.mp4, page.html, infographic.png)
- Stage 4: 4. Independent audit ($ xplico audit <OUT_DIR>; claims, omissions, links, graphics, motion; status: "passed")
- Loop pill: if changes_requested
- Handoff pill: outputs + review-request.json

## Layout & Visual Elements

- Adaptive HTML source snapshot stored at docs/media/readme/workflow.html with prefers-color-scheme light and dark CSS variables.
- Three rounded stage cards with 2.5D isometric vector icons above a full-width green-accented independent audit bar.
- Connectors show map.json, board.json, outputs + review-request.json, and the changes_requested loop.
