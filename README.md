<div align="center">

<img src="docs/banner.png" alt="MetaClean — remove metadata from photos and videos free in your browser, EXIF GPS C2PA AI label remover, neon blue cyberpunk banner" width="100%">

# 🧹 MetaClean

### Free Metadata Remover — Remove Metadata from Photos & Videos (EXIF, GPS, C2PA AI Labels & Watermarks)

**See exactly what your files are leaking — then strip it. Losslessly.**

EXIF · GPS · XMP · IPTC · ICC · **C2PA Content Credentials** · AI generation parameters

[![Live Demo](https://img.shields.io/badge/🚀_Live-Demo-00d4ff?style=for-the-badge)](https://metaclean-metadata-remover.vercel.app)
[![Free](https://img.shields.io/badge/Free-No_Limits_No_Sign--Up-00d4ff?style=for-the-badge)](#-faq)
[![Tests](https://github.com/bangdodonbotak-art/metaclean/actions/workflows/test.yml/badge.svg)](https://github.com/bangdodonbotak-art/metaclean/actions/workflows/test.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-ff2ea6?style=for-the-badge)](LICENSE)
[![100% Client-Side](https://img.shields.io/badge/100%25-Client--Side-0891b2?style=for-the-badge)](#-privacy-by-design)
[![No Upload](https://img.shields.io/badge/No_Upload-No_Account-0e7490?style=for-the-badge)](#-privacy-by-design)
[![Single File](https://img.shields.io/badge/Single_File-Zero_Dependencies-155e75?style=for-the-badge)](#-install)

**[▶ Try it live](https://metaclean-metadata-remover.vercel.app)** — no install, no account, files never leave your device.

<img src="docs/screenshot.png" alt="MetaClean metadata remover web app — remove metadata, EXIF, GPS geotag and C2PA AI labels from photos and videos in your browser, no uploads" width="860">

### 🎬 Demo — C2PA label detected, then gone in one click

<img src="docs/demo.gif" alt="MetaClean demo: C2PA AI label detected in video metadata, then removed with one click" width="300">

</div>

---

## 🤔 Why MetaClean?

Every photo and video carries hidden baggage:

- 📍 **GPS coordinates** of where you live, work, and travel
- 📱 **Device fingerprints** — phone/camera model, software versions, timestamps
- 🤖 **AI labels** — C2PA Content Credentials, IPTC `trainedAlgorithmicMedia`, and even the **prompt & seed** used to generate the image
- ✏️ **Editing history** — XMP trails from every app that touched the file

Most "metadata removers" make you **upload your private files to their server** and charge a subscription for it. MetaClean does the opposite: everything runs **locally in your browser** (or offline on your desktop), the cleaning is **lossless** — no re-encoding, original quality untouched — and it's **free and open source**.

MetaClean is a **metadata remover**, **metadata cleaner**, **metadata viewer** and **metadata stripper** in one: inspect **photo metadata**, **video metadata**, **image metadata** and any **file metadata** with the built-in **EXIF viewer**, adjust with **metadata editor** / **EXIF editor** controls, then **strip metadata**, **clean metadata**, **delete metadata** or **erase metadata** entirely — **remove EXIF**, **remove GPS** and **geotag** / **geolocation** data with the **EXIF remover**, **GPS remover** and **geotag remover**, **remove C2PA** content credentials with the **C2PA remover**, and scrub visible marks with the **watermark remover**. A free online **metadata remover** for **privacy** — free with no file limits and no sign-up: XMP, IPTC and AI label data included, files never uploaded.

## ✨ Features

- 🔍 **Deep metadata inspector** — EXIF, GPS, XMP, IPTC, ICC, plus dedicated **AI-label detection**: C2PA (JUMBF / `caBX` / UUID box), IPTC DigitalSourceType, and AI prompts/seeds/models hiding in PNG chunks & EXIF UserComment. Red badge when an AI label is found.
- 🖼️ **Lossless photo cleaning** — metadata segments/chunks are cut directly from the binary structure. Zero quality loss.
- 🎬 **Lossless video cleaning** — MP4/MOV metadata boxes (`udta`, `meta`, `uuid`/C2PA, `©too`) removed with **stco/co64 chunk-offset recalculation**, so the video keeps playing perfectly. No re-encode.
- 💧 **Visible watermark remover** — select a region → blur / pixelate, heal/clone brush, crop, undo/redo, zoom (photos); region blur during re-encode (videos).
- 📦 **Batch processing** — drag & drop many files at once, clean all, download all.
- ✅ **Post-clean verification** — every result is re-scanned and reported clean (or what's left), with before/after file sizes.
- ⌨️ **Terminal CLI** — `metaclean scan` / `metaclean clean` for scripting and batch jobs, headless-friendly (no GUI/display needed), meaningful exit codes.
- 🔒 **100% client-side** — no server, no upload, no account, no tracking. Works offline.

## 📁 Supported formats

| Type | Formats | Lossless cleaning |
|---|---|---|
| Photos | JPG · PNG · WebP · HEIC* | ✅ binary segment/chunk stripping |
| Videos | MP4 · MOV · M4V | ✅ container box stripping + offset recalculation |
| Videos | WebM · MKV | 🔄 re-encode mode (metadata dropped entirely) |

<sub>*HEIC depends on browser decode support. Desktop edition handles the same core formats offline.</sub>

## ⚙️ How it works

MetaClean parses the **binary structure** of each file and removes only the metadata containers — the image/video data itself is never touched:

- **JPEG** — strips `APP1` (EXIF/XMP), `APP2` (ICC), `APP11` (JUMBF/C2PA), `APP13` (IPTC), `COM`
- **PNG** — strips `tEXt`, `iTXt`, `zTXt`, `eXIf`, `iCCP`, `caBX` (C2PA), `tIME`
- **WebP** — strips `EXIF`, `XMP `, `ICCP`, `C2PA`/`JUMB` RIFF chunks + fixes VP8X flags
- **MP4/MOV** — strips `moov/udta`, `moov/meta`, `uuid` (C2PA), `trak/udta`, `©too`, then **recalculates `stco`/`co64` chunk offsets** so playback stays intact

A canvas re-encode mode is also available when you want *everything* gone, at the cost of re-compression.

## 📥 Install

### Terminal (CLI + desktop, one command)

```bash
curl -fsSL https://raw.githubusercontent.com/bangdodonbotak-art/metaclean/main/install.sh | sh
```

Installs the `metaclean` command into `~/.local/bin` — no sudo, no dependencies
(Python 3 standard library only), re-running updates in place.


### From source (git clone)

```bash
git clone https://github.com/bangdodonbotak-art/metaclean.git
cd metaclean
./install.sh          # installs the `metaclean` command to ~/.local/bin
# …or just run it in place:
python3 metaclean.py --help
```

### Web edition (zero install)

Just open the **[live demo](https://metaclean-metadata-remover.vercel.app)**, or download `index.html` and open it in any modern browser. That's it — one file, zero dependencies, works offline.

## ⌨️ CLI usage

```bash
# Inspect metadata & AI labels (read-only)
metaclean scan photo.jpg video.mp4

# Strip metadata losslessly → photo_cleaned.jpg, video_cleaned.mp4
metaclean clean photo.jpg video.mp4

# Write cleaned files to a folder
metaclean clean *.jpg -o cleaned/

metaclean --version
metaclean            # no arguments → desktop GUI (needs Tkinter + display)
```

Example:

```console
$ metaclean scan video.mp4
video.mp4  [video/mp4, 5.84 MB]
  C2PA · uuid (d8fec3d61b0e483c92975828877ec481): C2PA Content Credentials (6236 bytes) [AI]
  AI LABEL FINDINGS:
    ⚠ C2PA Content Credentials (UUID box d8fec3d61b0e483c92975828877ec481) detected.
  → AI label detected

$ metaclean clean video.mp4
video.mp4 → video_cleaned.mp4
  5.84 MB → 5.84 MB (-6,236 bytes)
  removed: Box uuid
  re-scan: ✓ clean (no metadata, no AI label)
```

**Exit codes** (script-friendly): `scan` → `0` no AI label, `2` AI label detected,
`1` error · `clean` → `0` all files cleaned, `1` at least one failure.
Original files are never modified. The CLI cleans JPG/PNG/WebP/MP4/MOV
losslessly; WebM/MKV/HEIC use the GUI/web re-encode mode.

**Desktop GUI:** `metaclean` with no arguments (requires Tkinter —
`python3-tk` on Linux). Optional extras for the visual watermark editor and
video re-encode: `pip install pillow opencv-python`.

## 🔒 Privacy by design

- Files are processed **in your browser's memory** (web) or **on your machine** (desktop)
- No uploads, no analytics, no accounts, no cookies
- The web edition is a **single HTML file** with zero external requests — audit it yourself, or just disconnect from the internet and keep using it

## ⚠️ Honest limitations

MetaClean is a privacy and file-hygiene tool, and it doesn't pretend to be more:

- **Invisible watermarks cannot be removed.** SynthID and similar pixel-level steganography live *in the image itself*, not in metadata — no metadata tool can strip them.
- **Removing metadata/C2PA does not guarantee freedom from AI labels.** TikTok, YouTube, and Meta also run internal content detection beyond file metadata. Your obligation to label realistic AI-generated content under platform rules and applicable law remains yours.
- Lossless video cleaning covers ISO-BMFF (MP4/MOV/M4V); WebM/MKV use re-encode mode. Very large files are bounded by browser memory.

## 🧪 Tested, not just claimed

The binary logic is verified against real files (see `tests/`):

- 🎬 A real Google Flow video carrying a **6,236-byte C2PA manifest** → UUID box stripped, file shrank by **exactly 6,236 bytes**, ffprobe-valid, identical duration, full decode OK
- 🖼️ Synthetic JPEG/PNG/WebP planted with EXIF GPS, XMP, C2PA, and AI prompt/seed → all detected, all removed, re-scan clean, images still valid
- 🌐 Desktop + mobile (375px) browser check: **0 console errors**, no horizontal overflow
- 🤖 CI on every push/PR: `tests/test_core.py` generates synthetic JPEG/PNG/WebP/MP4 with planted EXIF/XMP/C2PA and asserts detection → stripping → clean re-scan, plus CLI exit-code smoke tests

## ❓ FAQ

### How do I remove metadata from a video?

Open [MetaClean](https://metaclean-metadata-remover.vercel.app/) in your browser, drop in the video, and review the metadata it finds — including C2PA Content Credentials. Then click Clean and download the cleaned copy. Cleaning is lossless — the video is not re-encoded, so quality stays the same. Keep in mind that removing C2PA data does not guarantee a platform won't apply an AI label: TikTok, YouTube, and Meta also run their own internal detection.

### How do I remove metadata from a photo without uploading it?

MetaClean runs 100% client-side in your browser, so your photo is never uploaded to a server. Select the image, check the EXIF data and GPS location it contains, remove what you don't want to share, and save the cleaned file locally. The desktop Python and CLI editions work fully offline too.

### Does removing metadata remove the AI label on TikTok or YouTube?

Not necessarily. Removing metadata and C2PA Content Credentials removes those embedded signals, but TikTok, YouTube, and Meta also use internal detection that keeps working after cleaning. There is no guarantee of avoiding an AI label, and realistic AI-generated content may still need to be labelled under platform rules and applicable law.

### Can MetaClean remove SynthID or invisible watermarks?

No. MetaClean cannot remove SynthID or other invisible watermarks — those are embedded in the pixels or audio itself, not in file metadata, so a metadata cleaner can't reach them. MetaClean cleans embedded metadata (EXIF, GPS, XMP, IPTC, C2PA, AI generation parameters) and can help remove visible watermarks.

### Is MetaClean really free, and does it upload my files?

Yes. MetaClean is a free metadata remover with no file limits, no sign-up and no watermark on your downloads — and no, it does not upload your files. The web edition processes everything locally in your browser, so your photos and videos never leave your device. The desktop Python app and CLI are free too and run entirely offline.

### Does removing metadata reduce photo or video quality?

No. Metadata removal in MetaClean is lossless: embedded EXIF, GPS, XMP, IPTC, and C2PA data is stripped from the file structure without re-encoding, so image and video quality is unchanged.

### Which formats are supported?

Photos: JPG, PNG, WebP, HEIC. Videos: MP4, MOV, M4V (lossless), WebM and MKV (re-encode mode). Drop a file in and MetaClean shows the metadata it can inspect and clean for that format.

### What is the difference between a metadata viewer, editor and remover?

A metadata viewer (or EXIF viewer) only shows the file metadata embedded in a photo or video. A metadata editor lets you change individual tags. A metadata remover — also called a metadata stripper or metadata cleaner — deletes the embedded data entirely. MetaClean combines all three: inspect photo metadata, video metadata and image metadata first, choose what to keep, then strip metadata losslessly in one click.

### How do I delete a geotag and erase metadata from a file permanently?

Drop the file into MetaClean and check the inspector for GPS coordinates and other geolocation tags. Click Clean and MetaClean will delete metadata containers — EXIF, XMP, IPTC and C2PA — directly from the file structure, then re-scan the result to verify it is clean. To erase metadata permanently, replace your original with the cleaned copy; the removed geotag and device data cannot be recovered from the cleaned file.

## 🗺️ Roadmap

- [ ] HEIC lossless box stripping in the web edition
- [ ] Matroska (MKV/WebM) lossless tag stripping
- [x] Terminal CLI (`metaclean scan` / `metaclean clean`) + one-line installer
- [ ] Bahasa Indonesia UI toggle
- [ ] Drag-and-drop folder support

## 🤝 Contributing

Issues and pull requests are welcome — see [CONTRIBUTING.md](CONTRIBUTING.md). If you find a metadata container MetaClean misses, open an issue with a sample file structure (please strip your private data first!) — or send a PR with a test case in `tests/`.

## 📄 License

[MIT](LICENSE) — free to use, modify, and share.

---

<div align="center">

**If MetaClean saved your privacy (or your subscription money), consider giving it a ⭐**

*Built for creators who'd rather clean their files locally than upload them to a stranger's server.*

</div>
