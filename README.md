# MetaClean — Photo & Video Metadata, AI Label & Watermark Remover

Web tool single-file (`index.html`, tanpa library/CDN eksternal) untuk melihat dan
membersihkan metadata foto & video langsung di browser. **100% client-side** —
file tidak pernah di-upload ke server mana pun.

## Fitur

- **Upload drag & drop / klik, batch banyak file**
  - Foto: JPG, PNG, WebP, HEIC (tergantung dukungan decode browser)
  - Video: MP4, MOV, M4V, WebM, MKV
- **Metadata viewer** — EXIF (kamera/HP, GPS, tanggal, software), XMP, IPTC,
  ICC profile, dan deteksi AI label: C2PA Content Credentials (JUMBF),
  IPTC DigitalSourceType (`trainedAlgorithmicMedia`), parameter generasi AI
  (prompt/seed/model). Badge merah jika AI label terdeteksi.
- **Pembersihan foto lossless tanpa re-encode** (kualitas asli utuh):
  - JPEG: hapus APP1 (EXIF/XMP), APP2 (ICC), APP11 (JUMBF/C2PA), APP13 (IPTC), COM
  - PNG: hapus chunk `tEXt`, `iTXt`, `zTXt`, `eXIf`, `iCCP`, `caBX` (C2PA), `tIME`
  - WebP: hapus chunk `EXIF`, `XMP `, `ICCP`, `C2PA`/`JUMB` + perbaiki flag VP8X
  - Mode alternatif redraw via canvas (re-encode, slider kualitas JPEG)
- **Pembersihan video MP4/MOV lossless tanpa re-encode**: hapus box metadata
  (`udta`, `meta`, `uuid` termasuk C2PA, `©too`, `XMP_`) dan hitung ulang
  offset chunk `stco`/`co64` agar video tetap bisa diputar.
  Mode fallback re-encode via canvas + MediaRecorder (WebM/MKV & watermark video).
- **Watermark remover (watermark terlihat)**: seleksi area → blur/pixelate,
  heal/clone brush, crop, undo/redo, zoom (foto); seleksi area blur/pixelate
  saat re-encode (video).
- **Verifikasi hasil**: scan ulang file hasil, status bersih/sisa metadata,
  perbandingan ukuran sebelum–sesudah, download per file / semua.
  Nama hasil: `nama-asli_cleaned.ext`.

## Cara pakai

Buka `index.html` di browser (atau URL deploy), jatuhkan file ke area drop,
periksa metadata yang terdeteksi, pilih mode pembersihan, klik bersihkan,
lalu download hasilnya. Tidak perlu install, tidak perlu akun.

## Catatan jujur — batas kemampuan

- **Watermark tak terlihat tidak bisa dihapus.** SynthID dan teknologi
  steganografi piksel sejenis tertanam di gambarnya, bukan di metadata —
  tool ini tidak menghapusnya.
- **Menghapus metadata/C2PA tidak menjamin bebas label AI di platform.**
  TikTok/YouTube/Meta juga memakai deteksi internal di luar metadata;
  kewajiban melabeli konten AI realistis menurut aturan platform dan hukum
  yang berlaku tetap ada. Tool ini untuk privasi (GPS/EXIF) dan kebersihan
  file, bukan jaminan menghindari label.
- Video lossless hanya untuk struktur ISO-BMFF (MP4/MOV/M4V). WebM/MKV
  memakai mode re-encode. File sangat besar dibatasi memori browser.

## Uji

Logika binary diuji di Node (`tests/run-tests.js`, DOM di-stub):
file Flow asli ber-C2PA (box `uuid` 6.236 byte) → uuid/C2PA hilang, ukuran
berkurang tepat 6.236 byte, ffprobe valid, durasi sama, decode penuh OK;
JPEG/PNG/WebP sintetis bermetadata (EXIF GPS, XMP, C2PA, prompt/seed) →
metadata hilang, gambar tetap valid. Lihat `tests/TEST-LOG.txt`.
