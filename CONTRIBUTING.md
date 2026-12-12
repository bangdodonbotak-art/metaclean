# Contributing to MetaClean

Thanks for helping make MetaClean better! 🧹

## Ways to contribute

- 🐛 **Report a bug** — especially metadata containers MetaClean misses or
  files it corrupts. Use the bug report template.
- 💡 **Suggest a feature** — new formats, new metadata types, UX ideas.
- 🔧 **Send a pull request** — fixes, new format support, docs, translations.

> ⚠️ **Privacy first:** never attach private photos/videos to issues or PRs.
> Describe the file *structure* instead (container type, box/chunk/segment
> names, sizes), or generate a synthetic sample. MetaClean exists to protect
> privacy — let's practice it here too.

## Development setup

No build step and no dependencies for the core. You need Python 3.10+;
Node 20+ only for the web-edition syntax check.

```bash
git clone https://github.com/bangdodonbotak-art/metaclean.git
cd metaclean

# Run the core tests (synthetic files, generated in-memory)
python3 tests/test_core.py

# Try the CLI
python3 metaclean.py scan some-photo.jpg
python3 metaclean.py clean some-video.mp4

# Web edition: just open index.html in a browser
```

Optional extras for the desktop GUI's watermark editor / video re-encode:
`pip install pillow opencv-python` (plus Tkinter, `python3-tk` on Linux).

## Project layout

| Path | What it is |
|---|---|
| `index.html` | Web edition — single file, zero dependencies |
| `metaclean.py` | Desktop GUI + terminal CLI (stdlib-only core) |
| `install.sh` | One-line terminal installer |
| `tests/test_core.py` | Self-contained synthetic tests (run in CI) |
| `tests/` | Extra local test assets & logs |

The binary parsing/stripping logic exists in both `index.html` (JS) and
`metaclean.py` (Python) — **keep them in sync** when you change one.

## Making changes

1. Fork the repo and create a branch: `git checkout -b fix/short-description`
2. Make your change. For new metadata containers/formats, add a synthetic
   case to `tests/test_core.py` (plant it → assert detection → assert
   stripping → assert clean re-scan).
3. Run the tests: `python3 tests/test_core.py` — all checks must pass.
4. If you touched `index.html`, syntax-check the script:
   extract the `<script>` block and run `node --check` on it (CI does this too).
5. Commit with a clear, imperative message, e.g.
   `Strip XMP_ box from MP4 lossless cleaner`.
6. Open a pull request and fill in the template. CI must be green.

## Guidelines

- **Lossless first.** Cleaning must never re-encode or alter image/video data
  unless the user explicitly picks a re-encode mode.
- **No uploads, ever.** No network calls, analytics, or external resources in
  either edition. The web edition must stay a single self-contained file.
- **Honest UI.** Don't claim invisible watermarks (SynthID etc.) can be
  removed, and don't promise freedom from platform AI labels.
- **No new hard dependencies** for the core scanner/cleaners — Python stdlib
  and vanilla JS only. Optional extras must degrade gracefully.
- Keep CLI exit codes stable: `scan` 0/2/1, `clean` 0/1 (see README).

## License

By contributing, you agree that your contributions are licensed under the
[MIT License](LICENSE).
