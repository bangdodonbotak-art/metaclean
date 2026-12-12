# Changelog

All notable changes to MetaClean are documented here.
The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added

- **Neon demo GIF + social preview**: README demo GIF re-captured with the
  neon blue cyberpunk UI; `docs/social-preview.png` (also the site's
  og:image) replaced with the new neon banner.

- **Showcase README header**: neon blue cyberpunk banner (`docs/banner.png`,
  1280x640) at the top of the README with matching neon badges — the repo
  page now matches the website theme. SEO copy, FAQ and honest limitations
  unchanged.


### Changed

- **Mobile header tidy-up + glowing footer wordmark**: on phones the
  header is now one clean row (brand left, GitHub + motion icon buttons
  right) with the "100% local in browser" pill centred on its own row
  below — nothing clipped or stacked unevenly. The outline METACLEAN
  watermark behind the hero text was removed. The footer METACLEAN
  wordmark is now a lit neon-blue sign: gradient fill with layered glow,
  a slow light sweep and a breathing pulse (static glow when motion is
  off or reduced).

- **Neon blue cyberpunk theme + truly dynamic background**: the whole web
  edition moved from emerald/ink to deep blue-black with electric neon
  blue/cyan and restrained magenta pops (hero gradient, marquee dots,
  nebula pockets). The background is now visibly alive: a faster,
  higher-contrast WebGL nebula shader (light curtains, pointer glow,
  centre shade for text contrast) over an animated CSS aurora-blob
  fallback, so phones without WebGL still get a moving background.
  Fixed the root cause of the previously invisible background — the
  opaque `body` background was painting over the negative z-index
  ambient layers. Motion gate, Pause/Resume toggle (static frame when
  off) and `prefers-reduced-motion` all respected; AI-label status is
  neon pink-red, VERIFIED CLEAN is neon cyan. Tool logic and SEO
  unchanged. (OG/social preview image still shows the old emerald UI.)
- **Centered hero + dynamic text, Awwwards-grade art direction**: hero is
  now center-aligned with a much larger headline, masked line-reveal word
  cascade, italic gradient accent, giant outline METACLEAN watermark,
  bracket micro-labels, and a scrolling metadata-vocabulary marquee. All
  remaining page text (guide, FAQ, panel labels, transparency notice,
  footer) scroll-reveals with spring fade/rise; editorial section counters
  and hairlines structure the guide; magnetic buttons, fill-sweep/shine
  hovers, animated link underlines, marching-ants dropzone border, film
  grain, giant footer wordmark, and the aurora shader now reacts to the
  pointer. Motion gate, Pause/Resume toggle and `prefers-reduced-motion`
  respected; content always stays in the DOM (opacity/transform only).
- **English demo assets**: README demo GIF replaced with the new-UI English
  demo; English portrait demo video (male voiceover) added to the v1.0.0
  release assets.
- **Web edition premium redesign** (still one HTML file, zero dependencies):
  WebGL aurora shader background with GPU/reduced-motion gates and a
  Pause/Resume motion toggle, Framer-style spring motion (staggered reveal,
  card/badge/toast/modal choreography), hero section, GitHub star link in
  header + footer, inline SVG favicon. All UI strings now English for a
  global audience. Tool logic unchanged.


## [1.0.0] - 2026-12-12

### Added

- **Web edition** (`index.html`, single file, zero dependencies, 100%
  client-side): drag & drop batch upload, deep metadata inspector with
  AI-label detection (C2PA JUMBF/`caBX`/UUID, IPTC DigitalSourceType, AI
  prompt/seed parameters), lossless photo cleaning (JPEG/PNG/WebP binary
  segment/chunk stripping), lossless MP4/MOV cleaning with stco/co64 offset
  recalculation, visible-watermark remover (blur/pixelate/heal/crop),
  post-clean re-scan verification. Live at
  https://metaclean-metadata-remover.vercel.app
- **Desktop edition** (`metaclean.py`, Tkinter GUI): same scanner/cleaners
  offline; core uses only the Python standard library, Pillow/OpenCV optional
  for the watermark editor and video re-encode.
- **Terminal CLI**: `metaclean scan <file...>` (exit 0 = no AI label,
  2 = AI label detected, 1 = error), `metaclean clean <file...> [-o DIR]`
  writing `<name>_cleaned.<ext>`, `metaclean --version` / `--help`.
  Runs headlessly — no Tkinter or display required. No arguments launches
  the GUI.
- **One-line installer** (`install.sh`): POSIX sh, no sudo, installs the
  `metaclean` command to `~/.local/bin`, idempotent, local-clone mode
  supported.
- **CI** (GitHub Actions): Python 3.12 + Node 20 on push/PR — synthetic
  core tests (`tests/test_core.py`), syntax checks for `metaclean.py`,
  `install.sh`, and the web edition's JavaScript.
- MIT license, contributing guide, issue/PR templates.

### Verified

- Real Google Flow video with a 6,236-byte C2PA manifest: UUID box stripped
  exactly (−6,236 bytes), ffprobe-valid, identical duration, full decode OK.
- Synthetic JPEG/PNG/WebP with planted EXIF GPS/XMP/C2PA/AI parameters:
  detected, stripped, re-scan clean.

[Unreleased]: https://github.com/bangdodonbotak-art/metaclean/compare/v1.0.0...HEAD
[1.0.0]: https://github.com/bangdodonbotak-art/metaclean/releases/tag/v1.0.0
