#!/usr/bin/env python3
"""
MetaClean — Photo & Video Metadata, AI Label & Watermark Remover (Desktop Python Edition)
100% local offline processing. No external network calls or cloud uploads.

Features:
1. Batch Drag-and-Drop / File Selection for Photos (JPG, PNG, WebP, HEIC) & Videos (MP4, MOV, M4V, WebM, MKV).
2. Deep Binary Metadata & AI Label Inspector:
   - EXIF (Camera Make/Model, GPS Coordinates, DateTime, Software, UserComment)
   - XMP, IPTC, ICC Profile
   - AI Labels: C2PA Content Credentials (JUMBF/UUID/caBX), IPTC DigitalSourceType (trainedAlgorithmicMedia),
     and AI generation parameters (prompts, seeds, models in PNG tEXt/iTXt & EXIF UserComment).
3. Lossless Photo Cleaning (No Re-encode):
   - JPEG: Strips APP1 (EXIF/XMP), APP2 (ICC), APP11 (JUMBF/C2PA), APP13 (IPTC), COM.
   - PNG: Strips tEXt, iTXt, zTXt, eXIf, iCCP, caBX (C2PA), tIME.
   - WebP: Strips EXIF, "XMP ", ICCP, C2PA/JUMB from RIFF and updates VP8X flags.
   - Alternative Canvas/Pillow Re-encode mode with adjustable JPEG quality.
4. Video Cleaning:
   - Lossless ISO-BMFF (MP4/MOV/M4V): Parses box hierarchy, removes moov/udta, moov/meta, uuid (C2PA),
     trak/udta, ©too tags, and recalculates stco/co64 chunk offsets so playback remains intact.
   - Fallback Re-encode mode via OpenCV / FFmpeg subprocess (if available).
5. Visible Watermark Remover:
   - Interactive Tkinter Canvas editor for Photos (Box Blur, Box Pixelate, Heal/Clone Brush, Crop, Undo/Redo, Zoom).
   - Video watermark region selector (applied during video re-encoding).
6. Post-Clean Re-Scan Verification & Batch Export (`<original>_cleaned.<ext>`).

Optional dependencies for enhanced decoding/re-encoding:
- Pillow (`pip install pillow`) for image rendering, Canvas re-encode, and visual watermark editing.
- opencv-python (`pip install opencv-python`) or `ffmpeg` CLI for video thumbnails and re-encoding.
(Core lossless binary metadata inspection & stripping for JPEG, PNG, WebP, and MP4/MOV works with Python Standard Library alone!)

Usage:
  metaclean                      Launch the desktop GUI (needs Tkinter + display)
  metaclean scan <file...>       Inspect metadata & AI labels in the terminal
  metaclean clean <file...>      Strip metadata losslessly -> <name>_cleaned.<ext>
  metaclean --help               Full CLI help
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import traceback
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

__version__ = "1.0.0"

# Tkinter is only needed for the GUI. The CLI (scan/clean) must run on
# headless machines without Tkinter or a display, so import it lazily and
# fall back to stub base classes that let the GUI class definitions load.
try:
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk

    HAS_TK = True
except ImportError:  # pragma: no cover - exercised on headless installs
    HAS_TK = False

    class _TkStub:
        """Placeholder base class so GUI classes can be defined headlessly."""

    class _TkModuleStub:
        Tk = _TkStub
        Toplevel = _TkStub

    tk = _TkModuleStub()  # type: ignore[assignment]
    filedialog = messagebox = ttk = None  # type: ignore[assignment]

# Optional Pillow support for visual preview, re-encode, and watermark editing
try:
    from PIL import Image, ImageDraw, ImageFilter, ImageTk
    HAS_PIL = True
except ImportError:
    HAS_PIL = False

# Optional OpenCV support for video frame extraction & re-encoding
try:
    import cv2
    import numpy as np
    HAS_CV2 = True
except ImportError:
    HAS_CV2 = False


# ==============================================================================
# 1. CONSTANTS & BINARY HELPERS
# ==============================================================================
MAX_SAFE_BYTES = int(1.5 * 1024 * 1024 * 1024)  # 1.5 GB safety guard
C2PA_UUID_HEX = "d8fec3d61b0e483c92975828877ec481"

AI_KEYWORDS = [
    "trainedalgorithmicmedia",
    "algorithmicmedia",
    "compositewithtrainedalgorithmicmedia",
    "c2pa",
    "jumbf",
    "stable diffusion",
    "negative prompt:",
    "steps:",
    "sampler:",
    "cfg scale:",
    "midjourney",
    "dall-e",
    "firefly",
    "imagen",
    "comfyui",
    "automatic1111",
    "novelai",
    "sora",
    "runway gen",
    "kling ai",
    "pika labs",
]


def format_bytes(size: int) -> str:
    """Format byte count into human-readable string."""
    if size < 0:
        return "0 B"
    if size < 1024:
        return f"{size} B"
    val = float(size)
    for unit in ("KB", "MB", "GB", "TB"):
        val /= 1024.0
        if val < 1024.0 or unit == "TB":
            return f"{val:.1f} {unit}" if val >= 100 else f"{val:.2f} {unit}"
    return f"{size} B"


def read_ascii(buf: bytes, offset: int, length: int) -> str:
    """Safely extract printable ASCII characters from a byte buffer."""
    slice_bytes = buf[offset : offset + length]
    return "".join(chr(b) if 32 <= b <= 126 else "." for b in slice_bytes)


def decode_utf8_safe(buf: bytes) -> str:
    """Safely decode UTF-8 bytes without raising UnicodeDecodeError."""
    return buf.decode("utf-8", errors="replace")


def check_ai_keywords(text: str) -> bool:
    """Check whether a metadata string contains AI provenance or prompt signatures."""
    if not text:
        return False
    lower = text.lower()
    return any(kw in lower for kw in AI_KEYWORDS)


def build_clean_filename(original_path: str, forced_ext: Optional[str] = None) -> str:
    """Generate `<original_name>_cleaned.<ext>` filename."""
    p = Path(original_path)
    ext = forced_ext if forced_ext else p.suffix.lstrip(".").lower()
    if not ext:
        ext = "bin"
    return f"{p.stem}_cleaned.{ext}"


# ==============================================================================
# 2. DATA MODELS
# ==============================================================================
@dataclass
class MetaEntry:
    category: str
    tag: str
    value: str
    is_ai: bool = False


@dataclass
class ScanReport:
    entries: List[MetaEntry] = field(default_factory=list)
    ai_findings: List[str] = field(default_factory=list)

    @property
    def has_ai_label(self) -> bool:
        return len(self.ai_findings) > 0


@dataclass
class FileInfo:
    kind: str  # "image" | "video" | "unknown"
    fmt: str   # "jpeg" | "png" | "webp" | "heic" | "mp4" | "mov" | "webm" | "mkv" | "unknown"
    ext: str
    brand: str = ""


@dataclass
class FileItem:
    item_id: str
    filepath: str
    name: str
    orig_size: int
    info: FileInfo
    initial_meta: ScanReport
    status: str = "waiting"  # waiting | processing | done | error
    status_msg: str = "Waiting to clean"
    progress: int = 0
    # Watermark edits
    edited_pil_image: Any = None  # PIL.Image if edited
    has_image_wm_edit: bool = False
    video_wm_regions: List[Dict[str, Any]] = field(default_factory=list)
    # Output results
    output_path: Optional[str] = None
    cleaned_bytes: Optional[bytes] = None
    cleaned_size: Optional[int] = None
    cleaned_filename: Optional[str] = None
    removed_list: List[str] = field(default_factory=list)
    verify_is_clean: Optional[bool] = None
    verify_remaining: List[MetaEntry] = field(default_factory=list)


# ==============================================================================
# 3. FORMAT DETECTION (MAGIC BYTES)
# ==============================================================================
def detect_format(data: bytes, filename: str) -> FileInfo:
    """Detect media container/image format via binary magic bytes."""
    ext = Path(filename).suffix.lstrip(".").lower()
    if len(data) < 12:
        return FileInfo("unknown", "unknown", ext)

    # JPEG: FF D8 FF
    if data[0:3] == b"\xff\xd8\xff":
        return FileInfo("image", "jpeg", "jpeg" if ext == "jpeg" else "jpg")

    # PNG: 89 50 4E 47 0D 0A 1A 0A
    if data[0:8] == b"\x89PNG\r\n\x1a\n":
        return FileInfo("image", "png", "png")

    # WebP: RIFF .... WEBP
    if data[0:4] == b"RIFF" and data[8:12] == b"WEBP":
        return FileInfo("image", "webp", "webp")

    # ISO-BMFF: .... ftyp
    if data[4:8] == b"ftyp":
        brand = read_ascii(data, 8, 4).lower()
        heic_brands = {"heic", "heix", "hevc", "hevx", "heim", "heis", "mif1", "msf1"}
        if brand in heic_brands or ext in {"heic", "heif"}:
            return FileInfo("image", "heic", ext or "heic", brand)
        if brand == "qt  " or ext == "mov":
            return FileInfo("video", "mov", "mov", brand)
        return FileInfo("video", "mp4", "m4v" if ext == "m4v" else "mp4", brand)

    # Matroska / WebM: 1A 45 DF A3
    if data[0:4] == b"\x1a\x45\xdf\xa3":
        head = decode_utf8_safe(data[:64]).lower()
        is_webm = "webm" in head or ext == "webm"
        return FileInfo("video", "webm" if is_webm else "mkv", "webm" if is_webm else "mkv")

    return FileInfo("unknown", "unknown", ext)


# ==============================================================================
# 4. EXIF TIFF IFD PARSER
# ==============================================================================
def parse_exif_tiff(tiff_bytes: bytes, entries: List[MetaEntry], ai_findings: List[str]) -> None:
    """Parse TIFF IFD structures embedded inside EXIF payloads."""
    if len(tiff_bytes) < 8:
        return
    endian_mark = tiff_bytes[0:2]
    if endian_mark == b"II":
        endian = "<"
    elif endian_mark == b"MM":
        endian = ">"
    else:
        return

    magic = struct.unpack_from(f"{endian}H", tiff_bytes, 2)[0]
    if magic != 42:
        return

    tag_names = {
        0x010F: "Camera Make",
        0x0110: "Camera Model",
        0x0112: "Orientation",
        0x0131: "Software",
        0x0132: "DateTime",
        0x013B: "Artist / Creator",
        0x8298: "Copyright",
        0x8769: "ExifIFDPointer",
        0x8825: "GPSInfoIFDPointer",
        0x9003: "DateTimeOriginal",
        0x9004: "DateTimeDigitized",
        0x9286: "UserComment",
        0xA430: "CameraOwnerName",
        0xA431: "BodySerialNumber",
        0xA434: "LensModel",
    }
    gps_tags = {
        0x0001: "GPSLatitudeRef",
        0x0002: "GPSLatitude",
        0x0003: "GPSLongitudeRef",
        0x0004: "GPSLongitude",
        0x0005: "GPSAltitudeRef",
        0x0006: "GPSAltitude",
    }
    type_sizes = {1: 1, 2: 1, 3: 2, 4: 4, 5: 8, 7: 1, 9: 4, 10: 8}
    visited = set()
    gps_raw: Dict[int, Any] = {}

    def read_rational(off: int, signed: bool = False) -> float:
        if off + 8 > len(tiff_bytes):
            return 0.0
        fmt = f"{endian}ii" if signed else f"{endian}II"
        num, den = struct.unpack_from(fmt, tiff_bytes, off)
        return 0.0 if den == 0 else float(num) / float(den)

    def read_ifd(ifd_offset: int, is_gps: bool = False) -> None:
        if ifd_offset <= 0 or ifd_offset + 2 > len(tiff_bytes) or ifd_offset in visited:
            return
        visited.add(ifd_offset)
        count = struct.unpack_from(f"{endian}H", tiff_bytes, ifd_offset)[0]

        for i in range(count):
            entry_off = ifd_offset + 2 + i * 12
            if entry_off + 12 > len(tiff_bytes):
                break
            tag, ftype, num_vals = struct.unpack_from(f"{endian}HHI", tiff_bytes, entry_off)
            unit_size = type_sizes.get(ftype, 1)
            total_bytes = num_vals * unit_size
            val_offset = (
                entry_off + 8
                if total_bytes <= 4
                else struct.unpack_from(f"{endian}I", tiff_bytes, entry_off + 8)[0]
            )
            if val_offset + total_bytes > len(tiff_bytes):
                continue

            if not is_gps and tag == 0x8769:
                ptr = struct.unpack_from(f"{endian}I", tiff_bytes, entry_off + 8)[0]
                read_ifd(ptr, False)
                continue
            if not is_gps and tag == 0x8825:
                ptr = struct.unpack_from(f"{endian}I", tiff_bytes, entry_off + 8)[0]
                read_ifd(ptr, True)
                continue

            tag_name = gps_tags.get(tag, f"GPS_0x{tag:04X}") if is_gps else tag_names.get(tag)
            val_str = ""

            if ftype == 2:
                val_str = decode_utf8_safe(tiff_bytes[val_offset : val_offset + total_bytes]).rstrip("\x00").strip()
            elif ftype == 3 and num_vals == 1:
                val_str = str(struct.unpack_from(f"{endian}H", tiff_bytes, val_offset)[0])
            elif ftype == 4 and num_vals == 1:
                val_str = str(struct.unpack_from(f"{endian}I", tiff_bytes, val_offset)[0])
            elif ftype in (5, 10) and num_vals >= 1:
                vals = [read_rational(val_offset + k * 8, ftype == 10) for k in range(min(num_vals, 4))]
                if is_gps and tag in (0x0002, 0x0004) and len(vals) >= 3:
                    gps_raw[tag] = vals
                val_str = ", ".join(f"{int(v)}" if v.is_integer() else f"{v:.5f}" for v in vals)
            elif tag == 0x9286 and ftype == 7:
                raw_comment = tiff_bytes[val_offset : val_offset + min(total_bytes, 4096)]
                prefix = raw_comment[:8]
                body = raw_comment[8:]
                if prefix.startswith(b"UNICODE"):
                    enc = "utf-16le" if endian == "<" else "utf-16be"
                    val_str = body.decode(enc, errors="replace").rstrip("\x00").strip()
                else:
                    val_str = decode_utf8_safe(body).rstrip("\x00").strip()

            if is_gps and tag in (0x0001, 0x0003):
                gps_raw[tag] = val_str

            if tag_name and val_str:
                is_ai_tag = (tag == 0x9286) and check_ai_keywords(val_str)
                disp = val_str if len(val_str) <= 320 else val_str[:320] + "…"
                entries.append(MetaEntry("GPS" if is_gps else "EXIF", tag_name, disp, is_ai_tag))
                if is_ai_tag:
                    ai_findings.append(f"EXIF UserComment contains AI generation parameters: {val_str[:120]}...")

    first_ifd = struct.unpack_from(f"{endian}I", tiff_bytes, 4)[0]
    read_ifd(first_ifd, False)

    if 0x0002 in gps_raw and 0x0004 in gps_raw:
        lat_d, lat_m, lat_s = gps_raw[0x0002][:3]
        lon_d, lon_m, lon_s = gps_raw[0x0004][:3]
        lat = lat_d + lat_m / 60.0 + lat_s / 3600.0
        lon = lon_d + lon_m / 60.0 + lon_s / 3600.0
        if gps_raw.get(0x0001) == "S":
            lat = -lat
        if gps_raw.get(0x0003) == "W":
            lon = -lon
        entries.append(MetaEntry("GPS", "Decimal Coordinates", f"{lat:.6f}, {lon:.6f}", False))


# ==============================================================================
# 5. METADATA & AI LABEL SCANNERS (JPEG, PNG, WEBP, MP4/MOV/HEIC, WEBM/MKV)
# ==============================================================================
def inspect_xml_or_text(category: str, label: str, text: str, entries: List[MetaEntry], ai_findings: List[str]) -> None:
    """Inspect XMP/IPTC/Text payloads for IPTC DigitalSourceType, CreatorTool, and AI markers."""
    clean = text.replace("\x00", "").strip()
    if not clean:
        return

    dst_match = re.search(r"DigitalSourceType[^>]*>([^<]+)<", clean, re.I) or re.search(
        r'DigitalSourceType=["\']([^"\']+)["\']', clean, re.I
    )
    if dst_match:
        dst_val = dst_match.group(1).strip()
        is_ai_src = bool(re.search(r"algorithmic|trained|synthetic|ai", dst_val, re.I))
        entries.append(MetaEntry("IPTC / XMP", "DigitalSourceType", dst_val, is_ai_src))
        if is_ai_src:
            ai_findings.append(f"IPTC DigitalSourceType detected: {dst_val}")

    tool_match = re.search(r"CreatorTool[^>]*>([^<]+)<", clean, re.I) or re.search(
        r'CreatorTool=["\']([^"\']+)["\']', clean, re.I
    )
    if tool_match:
        tool_val = tool_match.group(1).strip()
        is_ai_tool = check_ai_keywords(tool_val)
        entries.append(MetaEntry("XMP", "CreatorTool", tool_val, is_ai_tool))
        if is_ai_tool:
            ai_findings.append(f"XMP CreatorTool indicates AI: {tool_val}")

    ai_detected = check_ai_keywords(clean)
    if ai_detected and not dst_match:
        ai_findings.append(f"{category} ({label}) contains AI markers/parameters.")

    disp = clean if len(clean) <= 360 else clean[:360] + "…"
    entries.append(MetaEntry(category, label, disp, ai_detected))


def scan_metadata(data: bytes, info: FileInfo) -> ScanReport:
    """Scan a binary media buffer and return all detected metadata & AI labels."""
    entries: List[MetaEntry] = []
    ai_findings: List[str] = []

    try:
        if info.fmt == "jpeg":
            _scan_jpeg(data, entries, ai_findings)
        elif info.fmt == "png":
            _scan_png(data, entries, ai_findings)
        elif info.fmt == "webp":
            _scan_webp(data, entries, ai_findings)
        elif info.fmt in ("mp4", "mov", "heic"):
            _scan_isobmff(data, entries, ai_findings)
        elif info.fmt in ("webm", "mkv"):
            _scan_matroska(data, entries, ai_findings)
    except Exception as exc:
        entries.append(MetaEntry("Parser", "Warning", f"Partial parse warning: {exc}", False))

    # Deduplicate AI findings preserving order
    unique_ai = list(dict.fromkeys(ai_findings))
    return ScanReport(entries=entries, ai_findings=unique_ai)


def _scan_jpeg(data: bytes, entries: List[MetaEntry], ai_findings: List[str]) -> None:
    pos = 2
    n = len(data)
    while pos + 4 <= n:
        if data[pos] != 0xFF:
            pos += 1
            continue
        marker = data[pos + 1]
        if marker in (0xD9, 0xDA):  # EOI or SOS
            break
        if marker == 0x01 or (0xD0 <= marker <= 0xD7):
            pos += 2
            continue
        seg_len = (data[pos + 2] << 8) | data[pos + 3]
        if seg_len < 2 or pos + 2 + seg_len > n:
            break
        payload = data[pos + 4 : pos + 2 + seg_len]

        if marker == 0xE1:  # APP1
            if payload[:6] == b"Exif\x00\x00":
                entries.append(MetaEntry("EXIF", "APP1 EXIF Segment", f"{len(payload)} bytes", False))
                parse_exif_tiff(payload[6:], entries, ai_findings)
            else:
                txt = decode_utf8_safe(payload)
                if "ns.adobe.com/xap" in txt or "xmpmeta" in txt:
                    inspect_xml_or_text("XMP", "APP1 XMP Segment", txt, entries, ai_findings)
                else:
                    entries.append(MetaEntry("APP1", "APP1 Data", f"{len(payload)} bytes", False))
        elif marker == 0xE2:  # APP2
            is_icc = payload.startswith(b"ICC_PROFILE")
            entries.append(
                MetaEntry("ICC", "ICC Color Profile (APP2)" if is_icc else "APP2 Segment", f"{len(payload)} bytes", False)
            )
        elif marker == 0xEB:  # APP11 (JUMBF / C2PA)
            txt = decode_utf8_safe(payload).lower()
            is_c2pa = ("c2pa" in txt) or ("jumb" in txt)
            entries.append(
                MetaEntry(
                    "C2PA / JUMBF",
                    "APP11 Segment (JUMBF)",
                    f"C2PA Content Credentials ({len(payload)} bytes)" if is_c2pa else f"{len(payload)} bytes",
                    is_c2pa,
                )
            )
            if is_c2pa:
                ai_findings.append("C2PA Content Credentials (APP11/JUMBF) detected in JPEG.")
        elif marker == 0xED:  # APP13 (IPTC)
            txt = decode_utf8_safe(payload)
            inspect_xml_or_text("IPTC", "APP13 Segment (IPTC/IRB)", txt, entries, ai_findings)
        elif marker == 0xFE:  # COM
            comment = decode_utf8_safe(payload).strip()
            is_ai = check_ai_keywords(comment)
            entries.append(MetaEntry("COM", "JPEG Comment", comment or f"{len(payload)} bytes", is_ai))
            if is_ai:
                ai_findings.append(f"JPEG Comment contains AI info: {comment[:100]}")

        pos += 2 + seg_len


def _scan_png(data: bytes, entries: List[MetaEntry], ai_findings: List[str]) -> None:
    pos = 8
    n = len(data)
    meta_chunks = {"tEXt", "iTXt", "zTXt", "eXIf", "iCCP", "caBX", "tIME"}

    while pos + 12 <= n:
        length = struct.unpack_from(">I", data, pos)[0]
        ctype = read_ascii(data, pos + 4, 4)
        if pos + 12 + length > n:
            break
        cdata = data[pos + 8 : pos + 8 + length]

        if ctype in meta_chunks:
            if ctype == "eXIf":
                entries.append(MetaEntry("EXIF", "eXIf Chunk", f"{length} bytes", False))
                parse_exif_tiff(cdata, entries, ai_findings)
            elif ctype == "caBX":
                entries.append(MetaEntry("C2PA", "caBX Chunk (C2PA)", f"C2PA Content Credentials ({length} bytes)", True))
                ai_findings.append("C2PA Content Credentials (caBX chunk) detected in PNG.")
            elif ctype == "iCCP":
                null_idx = cdata.find(b"\x00")
                prof_name = read_ascii(cdata, 0, null_idx) if null_idx > 0 else "ICC Profile"
                entries.append(MetaEntry("ICC", "iCCP Chunk", f"{prof_name} ({length} bytes)", False))
            elif ctype == "tIME" and len(cdata) >= 7:
                yr = (cdata[0] << 8) | cdata[1]
                entries.append(
                    MetaEntry(
                        "PNG",
                        "tIME Chunk",
                        f"{yr:04d}-{cdata[2]:02d}-{cdata[3]:02d} {cdata[4]:02d}:{cdata[5]:02d} UTC",
                        False,
                    )
                )
            elif ctype in ("tEXt", "iTXt", "zTXt"):
                null_idx = cdata.find(b"\x00")
                keyword = read_ascii(cdata, 0, null_idx) if null_idx > 0 else ctype
                raw_val = decode_utf8_safe(cdata[null_idx + 1 :]) if null_idx >= 0 else decode_utf8_safe(cdata)
                clean_val = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", raw_val).strip()

                ai_keys = {"parameters", "prompt", "negative_prompt", "workflow", "generation_data", "c2pa", "xml:com.adobe.xmp"}
                is_ai = (keyword.lower() in ai_keys) or check_ai_keywords(f"{keyword} {clean_val}")

                if keyword == "XML:com.adobe.xmp":
                    inspect_xml_or_text("XMP", f"PNG {ctype} ({keyword})", clean_val, entries, ai_findings)
                else:
                    disp = (
                        (clean_val[:360] + "…" if len(clean_val) > 360 else clean_val)
                        if clean_val
                        else f"(compressed, {length} bytes)"
                    )
                    entries.append(MetaEntry(f"PNG {ctype}", keyword, disp, is_ai))
                    if is_ai:
                        ai_findings.append(f"PNG {ctype} [{keyword}] contains AI generation parameters/markers.")

        if ctype == "IEND":
            break
        pos += 12 + length


def _scan_webp(data: bytes, entries: List[MetaEntry], ai_findings: List[str]) -> None:
    pos = 12
    n = len(data)
    while pos + 8 <= n:
        fourcc = read_ascii(data, pos, 4)
        size = struct.unpack_from("<I", data, pos + 4)[0]
        padded = size + (size % 2)
        if pos + 8 + size > n:
            break
        payload = data[pos + 8 : pos + 8 + size]

        if fourcc == "EXIF":
            entries.append(MetaEntry("EXIF", "EXIF Chunk", f"{size} bytes", False))
            start = 6 if payload[:6] == b"Exif\x00\x00" else 0
            parse_exif_tiff(payload[start:], entries, ai_findings)
        elif fourcc == "XMP ":
            inspect_xml_or_text("XMP", "XMP  Chunk", decode_utf8_safe(payload), entries, ai_findings)
        elif fourcc == "ICCP":
            entries.append(MetaEntry("ICC", "ICCP Chunk", f"{size} bytes", False))
        elif fourcc in ("C2PA", "JUMB"):
            entries.append(MetaEntry("C2PA", f"{fourcc} Chunk", f"C2PA Content Credentials ({size} bytes)", True))
            ai_findings.append(f"C2PA Content Credentials ({fourcc} chunk) detected in WebP.")

        pos += 8 + padded


def _scan_isobmff(data: bytes, entries: List[MetaEntry], ai_findings: List[str]) -> None:
    n = len(data)

    def walk(start: int, end: int, path: str) -> None:
        pos = start
        while pos + 8 <= end:
            size = struct.unpack_from(">I", data, pos)[0]
            btype = read_ascii(data, pos + 4, 4)
            hlen = 8
            if size == 1:
                if pos + 16 > end:
                    break
                size = struct.unpack_from(">Q", data, pos + 8)[0]
                hlen = 16
            elif size == 0:
                size = end - pos
            if size < hlen or pos + size > end:
                break

            bstart = pos + hlen
            bend = pos + size
            cpath = f"{path}/{btype}" if path else btype

            if btype == "uuid":
                uuid_hex = data[bstart : bstart + 16].hex()
                raw_txt = decode_utf8_safe(data[bstart + 16 : min(bend, bstart + 4096)])
                is_c2pa = (uuid_hex == C2PA_UUID_HEX) or ("c2pa" in raw_txt.lower()) or ("jumb" in raw_txt.lower())
                is_xmp = "ns.adobe.com/xap" in raw_txt
                entries.append(
                    MetaEntry(
                        "C2PA" if is_c2pa else ("XMP" if is_xmp else "UUID Box"),
                        f"{cpath} ({uuid_hex})",
                        f"C2PA Content Credentials ({size} bytes)" if is_c2pa else ("Embedded XMP Packet" if is_xmp else f"{size} bytes"),
                        is_c2pa or check_ai_keywords(raw_txt),
                    )
                )
                if is_c2pa:
                    ai_findings.append(f"C2PA Content Credentials (UUID box {uuid_hex}) detected.")
                elif is_xmp:
                    inspect_xml_or_text("XMP", cpath, raw_txt, entries, ai_findings)
            elif btype in ("udta", "meta"):
                sample = decode_utf8_safe(data[bstart : min(bend, bstart + 8192)])
                is_ai = check_ai_keywords(sample)
                entries.append(MetaEntry("Container Meta", f"Box {cpath}", f"{size} bytes", is_ai))
                if is_ai:
                    ai_findings.append(f"Box {cpath} contains AI markers/software.")
                sub_start = bstart + 4 if btype == "meta" else bstart
                if sub_start + 8 <= bend:
                    walk(sub_start, bend, cpath)
            elif btype in ("\xa9too", "cprt", "\xa9day", "\xa9mak", "\xa9mod"):
                txt = re.sub(r"[\x00-\x1f]", " ", decode_utf8_safe(data[bstart:bend])).strip()
                is_ai = check_ai_keywords(txt)
                entries.append(MetaEntry("QuickTime Tag", cpath, txt or f"{size} bytes", is_ai))
                if is_ai:
                    ai_findings.append(f"Tag {cpath} indicates AI: {txt}")
            elif btype in ("moov", "trak", "mdia", "minf", "stbl", "ilst", "edts"):
                walk(bstart, bend, cpath)

            pos += size

    walk(0, n, "")


def _scan_matroska(data: bytes, entries: List[MetaEntry], ai_findings: List[str]) -> None:
    head = decode_utf8_safe(data[: min(len(data), 65536)])
    tail = decode_utf8_safe(data[max(0, len(data) - 65536) :]) if len(data) > 65536 else ""
    combined = head + "\n" + tail
    for app in ("Lavf", "HandBrake", "mkvmerge", "Google", "Chrome", "FFmpeg", "Sora", "Runway", "Kling"):
        if app in combined:
            is_ai = app in ("Sora", "Runway", "Kling")
            entries.append(MetaEntry("Matroska / WebM", "Muxing/Writing App", f'Detected "{app}" signature', is_ai))
            if is_ai:
                ai_findings.append(f"WebM/MKV contains AI generator signature: {app}")
    if not entries:
        entries.append(
            MetaEntry("Matroska / WebM", "Container Info", "EBML header detected (use Re-encode mode to strip all tags).", False)
        )


# ==============================================================================
# 6. LOSSLESS BINARY CLEANERS (JPEG, PNG, WEBP, MP4/MOV/M4V)
# ==============================================================================
def clean_jpeg_lossless(data: bytes) -> Tuple[bytes, List[str]]:
    """Strip APP1, APP2, APP11, APP13, and COM markers from JPEG without re-encoding."""
    out_parts = [data[:2]]  # SOI FF D8
    removed: List[str] = []
    pos = 2
    n = len(data)

    strip_markers = {
        0xE1: "APP1 (EXIF/XMP)",
        0xE2: "APP2 (ICC Profile)",
        0xEB: "APP11 (C2PA/JUMBF)",
        0xED: "APP13 (IPTC)",
        0xFE: "COM (Comment)",
    }

    while pos + 2 <= n:
        if data[pos] != 0xFF:
            out_parts.append(data[pos:])
            break
        marker = data[pos + 1]
        if marker in (0xDA, 0xD9):  # SOS or EOI -> copy intact until EOF
            out_parts.append(data[pos:])
            break
        if marker == 0x01 or (0xD0 <= marker <= 0xD7):
            out_parts.append(data[pos : pos + 2])
            pos += 2
            continue
        if pos + 4 > n:
            raise ValueError("Truncated or corrupted JPEG segment header.")
        seg_len = (data[pos + 2] << 8) | data[pos + 3]
        if seg_len < 2 or pos + 2 + seg_len > n:
            raise ValueError("Invalid JPEG segment length (corrupted file).")

        if marker in strip_markers:
            removed.append(strip_markers[marker])
        else:
            out_parts.append(data[pos : pos + 2 + seg_len])
        pos += 2 + seg_len

    return b"".join(out_parts), list(dict.fromkeys(removed))


def clean_png_lossless(data: bytes) -> Tuple[bytes, List[str]]:
    """Strip tEXt, iTXt, zTXt, eXIf, iCCP, caBX, and tIME chunks from PNG without re-encoding."""
    out_parts = [data[:8]]
    removed: List[str] = []
    strip_chunks = {"tEXt", "iTXt", "zTXt", "eXIf", "iCCP", "caBX", "tIME"}
    pos = 8
    n = len(data)

    while pos + 12 <= n:
        length = struct.unpack_from(">I", data, pos)[0]
        ctype = read_ascii(data, pos + 4, 4)
        total_len = 12 + length
        if pos + total_len > n:
            raise ValueError(f'PNG chunk "{ctype}" is truncated or corrupted.')

        if ctype in strip_chunks:
            removed.append(f"{ctype} Chunk")
        else:
            out_parts.append(data[pos : pos + total_len])

        pos += total_len
        if ctype == "IEND":
            break

    return b"".join(out_parts), list(dict.fromkeys(removed))


def clean_webp_lossless(data: bytes) -> Tuple[bytes, List[str]]:
    """Strip EXIF, 'XMP ', ICCP, C2PA, and JUMB chunks from WebP RIFF and clear VP8X metadata flags."""
    kept_chunks: List[bytes] = []
    removed: List[str] = []
    strip_fourcc = {"EXIF", "XMP ", "ICCP", "C2PA", "JUMB"}
    pos = 12
    n = len(data)

    while pos + 8 <= n:
        fourcc = read_ascii(data, pos, 4)
        size = struct.unpack_from("<I", data, pos + 4)[0]
        padded = size + (size % 2)
        if pos + 8 + size > n:
            raise ValueError(f'WebP chunk "{fourcc}" is corrupted or truncated.')

        if fourcc in strip_fourcc:
            removed.append(f"{fourcc.strip()} Chunk")
        else:
            chunk = bytearray(data[pos : min(n, pos + 8 + padded)])
            if fourcc == "VP8X" and len(chunk) >= 12:
                chunk[8] &= ~(0x20 | 0x08 | 0x04)  # Clear ICC, EXIF, XMP bits
            kept_chunks.append(bytes(chunk))
        pos += 8 + padded

    body = b"".join(kept_chunks)
    header = b"RIFF" + struct.pack("<I", 4 + len(body)) + b"WEBP"
    return header + body, list(dict.fromkeys(removed))


def clean_isobmff_lossless(data: bytes) -> Tuple[bytes, List[str]]:
    """
    Parse MP4/MOV/M4V box hierarchy, strip metadata boxes (udta, meta, uuid/C2PA, ©too, XMP_),
    and recalculate stco/co64 chunk offsets so video playback remains completely intact.
    """
    removed: List[str] = []
    container_boxes = {"moov", "trak", "mdia", "minf", "stbl", "edts", "dinf"}

    def parse_tree(start: int, end: int, parent_path: str = "") -> List[Dict[str, Any]]:
        nodes = []
        pos = start
        while pos + 8 <= end:
            size = struct.unpack_from(">I", data, pos)[0]
            btype = read_ascii(data, pos + 4, 4)
            hlen = 8
            if size == 1:
                if pos + 16 > end:
                    raise ValueError("Corrupted 64-bit MP4/MOV box.")
                size = struct.unpack_from(">Q", data, pos + 8)[0]
                hlen = 16
            elif size == 0:
                size = end - pos
            if size < hlen or pos + size > end:
                raise ValueError(f'Invalid box structure "{btype}" or truncated file.')

            path = f"{parent_path}/{btype}" if parent_path else btype
            node: Dict[str, Any] = {
                "type": btype,
                "path": path,
                "orig_start": pos,
                "orig_size": size,
                "header_len": hlen,
                "children": None,
                "raw": None,
            }
            if btype in container_boxes:
                node["children"] = parse_tree(pos + hlen, pos + size, path)
            else:
                node["raw"] = bytearray(data[pos : pos + size])
            nodes.append(node)
            pos += size
        return nodes

    tree = parse_tree(0, len(data))

    def filter_boxes(nodes: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        kept = []
        for node in nodes:
            if node["type"] in ("udta", "meta", "uuid", "\xa9too", "XMP_"):
                removed.append(f"Box {node['path']}")
                continue
            if node["children"] is not None:
                node["children"] = filter_boxes(node["children"])
            kept.append(node)
        return kept

    filtered_tree = filter_boxes(tree)

    def compute_size(node: Dict[str, Any]) -> int:
        if node["children"] is None:
            node["new_size"] = len(node["raw"])
            return node["new_size"]
        child_sum = sum(compute_size(c) for c in node["children"])
        node["new_size"] = 8 + child_sum
        return node["new_size"]

    cursor = 0
    mdat_shifts: List[Tuple[int, int, int]] = []
    stco_nodes: List[Dict[str, Any]] = []

    def assign_offsets(nodes: List[Dict[str, Any]]) -> None:
        nonlocal cursor
        for node in nodes:
            node["new_start"] = cursor
            if node["type"] == "mdat":
                mdat_shifts.append(
                    (node["orig_start"], node["orig_start"] + node["orig_size"], node["new_start"] - node["orig_start"])
                )
            if node["type"] in ("stco", "co64"):
                stco_nodes.append(node)

            if node["children"] is not None:
                cursor += 8
                assign_offsets(node["children"])
            else:
                cursor += node["new_size"]

    for root_node in filtered_tree:
        compute_size(root_node)
    assign_offsets(filtered_tree)

    def map_offset(old_off: int) -> int:
        for orig_s, orig_e, delta in mdat_shifts:
            if orig_s <= old_off <= orig_e:
                return old_off + delta
        mdat_orig = next((n for n in tree if n["type"] == "mdat"), None)
        mdat_new = next((n for n in filtered_tree if n["type"] == "mdat"), None)
        if mdat_orig and mdat_new and old_off >= mdat_orig["orig_start"]:
            return old_off + (mdat_new["new_start"] - mdat_orig["orig_start"])
        return old_off

    for box in stco_nodes:
        buf: bytearray = box["raw"]
        hlen = box["header_len"]
        if hlen + 8 > len(buf):
            continue
        entry_count = struct.unpack_from(">I", buf, hlen + 4)[0]
        if box["type"] == "stco":
            for i in range(entry_count):
                off_pos = hlen + 8 + i * 4
                if off_pos + 4 > len(buf):
                    break
                old_off = struct.unpack_from(">I", buf, off_pos)[0]
                struct.pack_into(">I", buf, off_pos, map_offset(old_off) & 0xFFFFFFFF)
        elif box["type"] == "co64":
            for i in range(entry_count):
                off_pos = hlen + 8 + i * 8
                if off_pos + 8 > len(buf):
                    break
                old_off = struct.unpack_from(">Q", buf, off_pos)[0]
                struct.pack_into(">Q", buf, off_pos, map_offset(old_off))

    out_chunks: List[bytes] = []

    def serialize(nodes: List[Dict[str, Any]]) -> None:
        for node in nodes:
            if node["children"] is not None:
                out_chunks.append(struct.pack(">I", node["new_size"]) + node["type"].encode("latin1"))
                serialize(node["children"])
            else:
                out_chunks.append(bytes(node["raw"]))

    serialize(filtered_tree)
    return b"".join(out_chunks), list(dict.fromkeys(removed))


# ==============================================================================
# 7. VIDEO RE-ENCODE FALLBACK (OPENCV / FFMPEG) & WATERMARK BLUR/PIXELATE
# ==============================================================================
def apply_pil_region_filter(img: "Image.Image", x: int, y: int, w: int, h: int, mode: str, strength: int) -> None:
    """Apply box blur or pixelate to a rectangular region on a PIL Image in-place."""
    cw, ch = img.size
    sx = max(0, min(cw - 1, int(x)))
    sy = max(0, min(ch - 1, int(y)))
    sw = max(1, min(cw - sx, int(w)))
    sh = max(1, min(ch - sy, int(h)))
    if sw <= 1 or sh <= 1:
        return

    crop = img.crop((sx, sy, sx + sw, sy + sh))
    if mode == "pixelate":
        block = max(4, int(strength * 0.9))
        small_w = max(1, sw // block)
        small_h = max(1, sh // block)
        pixelated = crop.resize((small_w, small_h), Image.Resampling.BILINEAR).resize(
            (sw, sh), Image.Resampling.NEAREST
        )
        img.paste(pixelated, (sx, sy))
    else:
        blurred = crop.filter(ImageFilter.GaussianBlur(radius=max(4, strength // 2)))
        img.paste(blurred, (sx, sy))


def reencode_video_local(
    item: FileItem,
    max_height: int,
    bitrate: int,
    progress_cb: Callable[[int], None],
) -> Tuple[bytes, str, List[str]]:
    """Re-encode video locally using OpenCV (and optional FFmpeg muxing) to strip all container metadata."""
    if not HAS_CV2:
        raise RuntimeError(
            "Video re-encoding requires 'opencv-python' (pip install opencv-python). "
            "For MP4/MOV/M4V, please use Lossless Container Box mode instead."
        )

    cap = cv2.VideoCapture(item.filepath)
    if not cap.isOpened():
        raise RuntimeError("Failed to open video file for decoding.")

    orig_w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)) or 1280
    orig_h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)) or 720
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) or 0

    w, h = orig_w, orig_h
    if h > max_height:
        w = int(round((w * max_height) / h))
        h = max_height
    w = w if w % 2 == 0 else w - 1
    h = h if h % 2 == 0 else h - 1

    tmp_dir = tempfile.mkdtemp(prefix="metaclean_")
    raw_video_path = os.path.join(tmp_dir, "video_only.mp4")
    final_video_path = os.path.join(tmp_dir, "final.mp4")

    try:
        fourcc = cv2.VideoWriter_fourcc(*"mp4v")
        writer = cv2.VideoWriter(raw_video_path, fourcc, fps, (w, h))
        if not writer.isOpened():
            raise RuntimeError("OpenCV VideoWriter failed to initialize MP4 encoder.")

        frame_idx = 0
        while True:
            ret, frame = cap.read()
            if not ret:
                break
            if (frame.shape[1], frame.shape[0]) != (w, h):
                frame = cv2.resize(frame, (w, h), interpolation=cv2.INTER_AREA)

            # Apply visual watermark blur/pixelate boxes
            for reg in item.video_wm_regions:
                rx = max(0, int(reg["nx"] * w))
                ry = max(0, int(reg["ny"] * h))
                rw = max(4, min(w - rx, int(reg["nw"] * w)))
                rh = max(4, min(h - ry, int(reg["nh"] * h)))
                roi = frame[ry : ry + rh, rx : rx + rw]
                if roi.size > 0:
                    strength = max(5, int(reg.get("strength", 20)))
                    if reg.get("mode") == "pixelate":
                        blk = max(4, int(strength * 0.9))
                        sw_b = max(1, rw // blk)
                        sh_b = max(1, rh // blk)
                        small = cv2.resize(roi, (sw_b, sh_b), interpolation=cv2.INTER_LINEAR)
                        frame[ry : ry + rh, rx : rx + rw] = cv2.resize(
                            small, (rw, rh), interpolation=cv2.INTER_NEAREST
                        )
                    else:
                        k = strength * 2 + 1
                        frame[ry : ry + rh, rx : rx + rw] = cv2.GaussianBlur(roi, (k, k), 0)

            writer.write(frame)
            frame_idx += 1
            if total_frames > 0 and frame_idx % 10 == 0:
                progress_cb(min(90, int((frame_idx / total_frames) * 90)))

        cap.release()
        writer.release()

        # If system ffmpeg CLI is installed, remux with audio stripped of metadata (`-map_metadata -1`)
        ffmpeg_bin = shutil.which("ffmpeg")
        if ffmpeg_bin:
            cmd = [
                ffmpeg_bin,
                "-y",
                "-i",
                raw_video_path,
                "-i",
                item.filepath,
                "-map",
                "0:v:0",
                "-map",
                "1:a?",
                "-c:v",
                "libx264",
                "-b:v",
                str(bitrate),
                "-c:a",
                "aac",
                "-map_metadata",
                "-1",
                "-fflags",
                "+bitexact",
                final_video_path,
            ]
            proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            chosen_path = final_video_path if proc.returncode == 0 and os.path.exists(final_video_path) else raw_video_path
        else:
            chosen_path = raw_video_path

        with open(chosen_path, "rb") as f:
            out_bytes = f.read()

        removed = ["All Container Metadata Boxes, C2PA UUIDs & Encoder Tags (Re-encoded)"]
        if item.video_wm_regions:
            removed.append(f"{len(item.video_wm_regions)} Visual Watermark Region(s) Blurred/Pixelated")
        return out_bytes, "mp4", removed
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


# ==============================================================================
# 8. INTERACTIVE WATERMARK EDITOR DIALOG (TKINTER)
# ==============================================================================
class WatermarkEditorDialog(tk.Toplevel):
    """Modal editor for visible watermark removal (Blur, Pixelate, Heal/Clone Brush, Crop)."""

    def __init__(self, parent: tk.Tk, item: FileItem, on_saved: Callable[[], None]):
        super().__init__(parent)
        self.title(f"Visual Watermark Remover — {item.name}")
        self.configure(bg="#090d16")
        self.geometry("1040x760")
        self.transient(parent)
        self.grab_set()

        self.item = item
        self.on_saved = on_saved
        self.tool = tk.StringVar(value="blur")
        self.strength = tk.IntVar(value=20)
        self.zoom = 1.0

        self.is_video = item.info.kind == "video"
        self.history: List["Image.Image"] = []
        self.redo_stack: List["Image.Image"] = []
        self.video_regions: List[Dict[str, Any]] = [dict(r) for r in item.video_wm_regions]

        self.clone_source: Optional[Tuple[float, float]] = None
        self.clone_offset: Optional[Tuple[float, float]] = None
        self.picking_sample = False

        self.start_x = 0.0
        self.start_y = 0.0
        self.drag_rect_id: Optional[int] = None
        self.tk_img: Optional["ImageTk.PhotoImage"] = None

        self.base_image = self._load_initial_image()
        if self.base_image is None:
            self.destroy()
            return

        self.current_image = self.base_image.copy()
        if not self.is_video:
            self.history.append(self.current_image.copy())

        self._build_ui()
        self._redraw_canvas()

    def _load_initial_image(self) -> Optional["Image.Image"]:
        if not HAS_PIL:
            messagebox.showerror(
                "Pillow Required",
                "Visual watermark editing requires Pillow (`pip install pillow`).",
                parent=self,
            )
            return None

        if self.is_video:
            if not HAS_CV2:
                messagebox.showerror(
                    "OpenCV Required",
                    "Video watermark frame preview requires OpenCV (`pip install opencv-python`).",
                    parent=self,
                )
                return None
            cap = cv2.VideoCapture(self.item.filepath)
            total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) or 0
            if total > 10:
                cap.set(cv2.CAP_PROP_POS_FRAMES, min(30, total // 6))
            ret, frame = cap.read()
            cap.release()
            if not ret:
                messagebox.showerror("Video Error", "Unable to extract preview frame from video.", parent=self)
                return None
            rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            return Image.fromarray(rgb)
        else:
            if self.item.edited_pil_image is not None:
                return self.item.edited_pil_image.copy()
            try:
                return Image.open(self.item.filepath).convert("RGB")
            except Exception as exc:
                messagebox.showerror("Image Error", f"Cannot decode image: {exc}", parent=self)
                return None

    def _build_ui(self) -> None:
        # Toolbar
        tb = tk.Frame(self, bg="#111827", pady=8, padx=12)
        tb.pack(fill=tk.X)

        tools = [("Box Blur", "blur"), ("Box Pixelate", "pixelate")]
        if not self.is_video:
            tools.extend([("Heal / Clone Brush", "heal"), ("Crop Area", "crop")])

        for text, val in tools:
            rb = tk.Radiobutton(
                tb,
                text=text,
                variable=self.tool,
                value=val,
                indicatoron=False,
                bg="#1e293b",
                fg="#f8fafc",
                selectcolor="#10b981",
                activebackground="#059669",
                padx=10,
                pady=4,
                relief=tk.FLAT,
                command=self._on_tool_change,
            )
            rb.pack(side=tk.LEFT, padx=4)

        tk.Label(tb, text="Strength/Size:", bg="#111827", fg="#94a3b8").pack(side=tk.LEFT, padx=(14, 4))
        tk.Scale(
            tb,
            from_=6,
            to=45,
            orient=tk.HORIZONTAL,
            variable=self.strength,
            bg="#111827",
            fg="#f8fafc",
            highlightthickness=0,
            length=110,
        ).pack(side=tk.LEFT)

        # Right side controls (Zoom, Undo, Redo, Reset)
        tk.Button(tb, text="Reset", bg="#1e293b", fg="#f8fafc", relief=tk.FLAT, padx=8, command=self._reset).pack(
            side=tk.RIGHT, padx=3
        )
        self.btn_redo = tk.Button(
            tb, text="Redo", bg="#1e293b", fg="#f8fafc", relief=tk.FLAT, padx=8, command=self._redo
        )
        self.btn_redo.pack(side=tk.RIGHT, padx=3)
        self.btn_undo = tk.Button(
            tb, text="Undo", bg="#1e293b", fg="#f8fafc", relief=tk.FLAT, padx=8, command=self._undo
        )
        self.btn_undo.pack(side=tk.RIGHT, padx=3)
        tk.Button(
            tb, text="+", bg="#1e293b", fg="#f8fafc", relief=tk.FLAT, width=3, command=lambda: self._set_zoom(0.25)
        ).pack(side=tk.RIGHT, padx=2)
        self.lbl_zoom = tk.Label(tb, text="100%", bg="#111827", fg="#94a3b8", width=6)
        self.lbl_zoom.pack(side=tk.RIGHT)
        tk.Button(
            tb, text="-", bg="#1e293b", fg="#f8fafc", relief=tk.FLAT, width=3, command=lambda: self._set_zoom(-0.25)
        ).pack(side=tk.RIGHT, padx=2)

        # Scrollable Canvas Area
        canvas_frame = tk.Frame(self, bg="#05080f")
        canvas_frame.pack(fill=tk.BOTH, expand=True, padx=12, pady=8)

        self.canvas = tk.Canvas(canvas_frame, bg="#05080f", highlightthickness=0, cursor="crosshair")
        hbar = tk.Scrollbar(canvas_frame, orient=tk.HORIZONTAL, command=self.canvas.xview)
        vbar = tk.Scrollbar(canvas_frame, orient=tk.VERTICAL, command=self.canvas.yview)
        self.canvas.configure(xscrollcommand=hbar.set, yscrollcommand=vbar.set)

        hbar.pack(side=tk.BOTTOM, fill=tk.X)
        vbar.pack(side=tk.RIGHT, fill=tk.Y)
        self.canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        self.canvas.bind("<ButtonPress-1>", self._on_mouse_down)
        self.canvas.bind("<B1-Motion>", self._on_mouse_drag)
        self.canvas.bind("<ButtonRelease-1>", self._on_mouse_up)
        self.canvas.bind("<Alt-Button-1>", self._on_alt_pick)

        # Footer Bar
        ft = tk.Frame(self, bg="#111827", pady=10, padx=12)
        ft.pack(fill=tk.X)

        help_txt = (
            "Drag a box over the watermark area on the preview frame. Regions will be blurred/pixelated on clean."
            if self.is_video
            else "Drag a box to Blur/Pixelate/Crop. For Heal Brush: Alt+Click (or click Pick Sample) on a clean area, then brush."
        )
        self.lbl_help = tk.Label(ft, text=help_txt, bg="#111827", fg="#94a3b8", font=("TkDefaultFont", 9))
        self.lbl_help.pack(side=tk.LEFT)

        tk.Button(
            ft, text="Save Changes", bg="#10b981", fg="#042f2e", font=("TkDefaultFont", 9, "bold"),
            relief=tk.FLAT, padx=14, pady=5, command=self._save_and_close
        ).pack(side=tk.RIGHT, padx=4)

        self.btn_pick = tk.Button(
            ft, text="Pick Clone Sample", bg="#1e293b", fg="#f8fafc", relief=tk.FLAT, padx=10, pady=5,
            command=self._enable_pick_sample
        )

    def _on_tool_change(self) -> None:
        if self.tool.get() == "heal" and not self.is_video:
            self.btn_pick.pack(side=tk.RIGHT, padx=6)
        else:
            self.btn_pick.pack_forget()

    def _enable_pick_sample(self) -> None:
        self.picking_sample = True
        self.lbl_help.config(text="Click on a clean background area of the photo to set the clone source...")

    def _set_zoom(self, delta: float) -> None:
        self.zoom = max(0.25, min(3.0, round(self.zoom + delta, 2)))
        self.lbl_zoom.config(text=f"{int(self.zoom * 100)}%")
        self._redraw_canvas()

    def _effective_scale(self) -> float:
        w, h = self.current_image.size
        fit = min(1.0, 920.0 / max(1, w), 560.0 / max(1, h))
        return fit * self.zoom

    def _to_image_coords(self, cx: float, cy: float) -> Tuple[float, float]:
        scale = self._effective_scale()
        return cx / scale, cy / scale

    def _redraw_canvas(self) -> None:
        if self.is_video:
            preview = self.base_image.copy()
            w, h = preview.size
            draw = ImageDraw.Draw(preview)
            for reg in self.video_regions:
                rx = int(reg["nx"] * w)
                ry = int(reg["ny"] * h)
                rw = int(reg["nw"] * w)
                rh = int(reg["nh"] * h)
                apply_pil_region_filter(preview, rx, ry, rw, rh, reg["mode"], reg["strength"])
                draw.rectangle([rx, ry, rx + rw, ry + rh], outline="#10b981", width=3)
            self.current_image = preview

        scale = self._effective_scale()
        disp_w = max(1, int(self.current_image.width * scale))
        disp_h = max(1, int(self.current_image.height * scale))
        resized = self.current_image.resize((disp_w, disp_h), Image.Resampling.BILINEAR)
        self.tk_img = ImageTk.PhotoImage(resized)

        self.canvas.delete("all")
        self.canvas.create_image(0, 0, anchor=tk.NW, image=self.tk_img)
        self.canvas.config(scrollregion=(0, 0, disp_w, disp_h))
        self._update_undo_buttons()

    def _update_undo_buttons(self) -> None:
        if self.is_video:
            self.btn_undo.config(state=tk.NORMAL if self.video_regions else tk.DISABLED)
            self.btn_redo.config(state=tk.DISABLED)
        else:
            self.btn_undo.config(state=tk.NORMAL if len(self.history) > 1 else tk.DISABLED)
            self.btn_redo.config(state=tk.NORMAL if self.redo_stack else tk.DISABLED)

    def _on_alt_pick(self, event: tk.Event) -> None:
        ix, iy = self._to_image_coords(self.canvas.canvasx(event.x), self.canvas.canvasy(event.y))
        self.clone_source = (ix, iy)
        self.picking_sample = False
        self.lbl_help.config(text=f"Clone source set at ({int(ix)}, {int(iy)}). Brush over the watermark.")

    def _on_mouse_down(self, event: tk.Event) -> None:
        cx, cy = self.canvas.canvasx(event.x), self.canvas.canvasy(event.y)
        ix, iy = self._to_image_coords(cx, cy)

        if not self.is_video and self.tool.get() == "heal":
            if self.picking_sample:
                self.clone_source = (ix, iy)
                self.picking_sample = False
                self.lbl_help.config(text=f"Clone source set at ({int(ix)}, {int(iy)}). Brush over the watermark.")
                return
            if self.clone_source is None:
                messagebox.showinfo(
                    "Set Sample Point",
                    "Hold Alt + Click (or click 'Pick Clone Sample') on a clean area first.",
                    parent=self,
                )
                return
            self.clone_offset = (self.clone_source[0] - ix, self.clone_source[1] - iy)
            self._apply_heal_stamp(ix, iy)
            self._redraw_canvas()
            return

        self.start_x = cx
        self.start_y = cy
        self.drag_rect_id = self.canvas.create_rectangle(
            cx, cy, cx, cy, outline="#f59e0b", width=2, dash=(6, 4)
        )

    def _on_mouse_drag(self, event: tk.Event) -> None:
        cx, cy = self.canvas.canvasx(event.x), self.canvas.canvasy(event.y)
        if not self.is_video and self.tool.get() == "heal" and self.clone_offset is not None:
            ix, iy = self._to_image_coords(cx, cy)
            self._apply_heal_stamp(ix, iy)
            self._redraw_canvas()
            return

        if self.drag_rect_id is not None:
            self.canvas.coords(self.drag_rect_id, self.start_x, self.start_y, cx, cy)

    def _on_mouse_up(self, event: tk.Event) -> None:
        cx, cy = self.canvas.canvasx(event.x), self.canvas.canvasy(event.y)
        if not self.is_video and self.tool.get() == "heal" and self.clone_offset is not None:
            self.clone_offset = None
            self._push_history()
            return

        if self.drag_rect_id is not None:
            self.canvas.delete(self.drag_rect_id)
            self.drag_rect_id = None

        ix1, iy1 = self._to_image_coords(min(self.start_x, cx), min(self.start_y, cy))
        ix2, iy2 = self._to_image_coords(max(self.start_x, cx), max(self.start_y, cy))
        rx = max(0, int(ix1))
        ry = max(0, int(iy1))
        rw = min(self.current_image.width - rx, int(ix2 - ix1))
        rh = min(self.current_image.height - ry, int(iy2 - iy1))

        if rw < 5 or rh < 5:
            return

        if self.is_video:
            self.video_regions.append(
                {
                    "nx": rx / float(self.base_image.width),
                    "ny": ry / float(self.base_image.height),
                    "nw": rw / float(self.base_image.width),
                    "nh": rh / float(self.base_image.height),
                    "mode": "pixelate" if self.tool.get() == "pixelate" else "blur",
                    "strength": self.strength.get(),
                }
            )
            self._redraw_canvas()
        else:
            mode = self.tool.get()
            if mode == "crop":
                self.current_image = self.current_image.crop((rx, ry, rx + rw, ry + rh))
            else:
                apply_pil_region_filter(self.current_image, rx, ry, rw, rh, mode, self.strength.get())
            self._push_history()
            self._redraw_canvas()

    def _apply_heal_stamp(self, tx: float, ty: float) -> None:
        if self.clone_offset is None:
            return
        r = max(6, self.strength.get())
        sx = int(tx + self.clone_offset[0] - r)
        sy = int(ty + self.clone_offset[1] - r)
        dx = int(tx - r)
        dy = int(ty - r)
        d = r * 2

        w, h = self.current_image.size
        if sx < 0 or sy < 0 or sx + d > w or sy + d > h or dx < 0 or dy < 0 or dx + d > w or dy + d > h:
            return

        patch = self.current_image.crop((sx, sy, sx + d, sy + d))
        mask = Image.new("L", (d, d), 0)
        draw = ImageDraw.Draw(mask)
        draw.ellipse((0, 0, d, d), fill=255)
        mask = mask.filter(ImageFilter.GaussianBlur(radius=max(2, r // 3)))
        self.current_image.paste(patch, (dx, dy), mask)

    def _push_history(self) -> None:
        self.history.append(self.current_image.copy())
        if len(self.history) > 20:
            self.history.pop(0)
        self.redo_stack.clear()
        self._update_undo_buttons()

    def _undo(self) -> None:
        if self.is_video:
            if self.video_regions:
                self.video_regions.pop()
                self._redraw_canvas()
            return
        if len(self.history) > 1:
            self.redo_stack.append(self.history.pop())
            self.current_image = self.history[-1].copy()
            self._redraw_canvas()

    def _redo(self) -> None:
        if not self.is_video and self.redo_stack:
            nxt = self.redo_stack.pop()
            self.history.append(nxt)
            self.current_image = nxt.copy()
            self._redraw_canvas()

    def _reset(self) -> None:
        if self.is_video:
            self.video_regions.clear()
            self._redraw_canvas()
        else:
            self.current_image = self.base_image.copy()
            self.history = [self.current_image.copy()]
            self.redo_stack.clear()
            self._redraw_canvas()

    def _save_and_close(self) -> None:
        if self.is_video:
            self.item.video_wm_regions = self.video_regions
            self.item.status = "waiting"
            self.item.status_msg = (
                f"{len(self.video_regions)} watermark region(s) marked (will re-encode on clean)"
                if self.video_regions
                else "Waiting to clean"
            )
        else:
            self.item.edited_pil_image = self.current_image.copy()
            self.item.has_image_wm_edit = True
            self.item.status = "waiting"
            self.item.status_msg = "Watermark edited — ready to clean"
        self.on_saved()
        self.destroy()


# ==============================================================================
# 9. MAIN DESKTOP APPLICATION GUI (TKINTER DARK THEME + EMERALD ACCENT)
# ==============================================================================
class MetaCleanApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("MetaClean — Photo & Video Metadata, AI Label & Watermark Remover")
        self.geometry("1200x820")
        self.minsize(960, 660)
        self.configure(bg="#090d16")

        self.items: List[FileItem] = []
        self.selected_item_id: Optional[str] = None
        self.is_processing = False

        self.photo_mode = tk.StringVar(value="lossless")
        self.jpeg_quality = tk.IntVar(value=94)
        self.video_mode = tk.StringVar(value="lossless")
        self.video_res = tk.StringVar(value="orig")
        self.video_bitrate = tk.IntVar(value=5000000)

        self._configure_styles()
        self._build_layout()

    def _configure_styles(self) -> None:
        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure("Treeview", background="#111827", foreground="#f8fafc", fieldbackground="#111827", rowheight=26, borderwidth=0)
        style.configure("Treeview.Heading", background="#1e293b", foreground="#94a3b8", font=("TkDefaultFont", 9, "bold"), relief="flat")
        style.map("Treeview", background=[("selected", "#065f46")], foreground=[("selected", "#ffffff")])

    def _build_layout(self) -> None:
        # Header
        hdr = tk.Frame(self, bg="#111827", padx=20, pady=12)
        hdr.pack(fill=tk.X)
        tk.Label(
            hdr, text="MetaClean", bg="#111827", fg="#10b981", font=("TkDefaultFont", 16, "bold")
        ).pack(side=tk.LEFT)
        tk.Label(
            hdr,
            text="  Photo & Video Metadata, AI Label & Watermark Remover",
            bg="#111827",
            fg="#f8fafc",
            font=("TkDefaultFont", 11),
        ).pack(side=tk.LEFT, pady=(3, 0))
        tk.Label(
            hdr,
            text="100% local offline — files are never uploaded",
            bg="#064e3b",
            fg="#6ee7b7",
            padx=10,
            pady=4,
            font=("TkDefaultFont", 9, "bold"),
        ).pack(side=tk.RIGHT)

        # Transparency Notice Banner
        banner = tk.Frame(self, bg="#451a03", padx=16, pady=8)
        banner.pack(fill=tk.X, padx=16, pady=(10, 6))
        tk.Label(
            banner,
            text=(
                "Transparency Notice: Removes binary metadata (EXIF, XMP, IPTC, ICC, C2PA Content Credentials, AI prompts) "
                "and obscures/crops visible watermarks. Invisible pixel-level watermarks (e.g., SynthID) CANNOT be removed, "
                "and stripping metadata does not guarantee exemption from platform AI labeling."
            ),
            bg="#451a03",
            fg="#fcd34d",
            wraplength=1120,
            justify=tk.LEFT,
            font=("TkDefaultFont", 9),
        ).pack(fill=tk.X)

        # Top Controls & Settings Bar
        ctrl = tk.Frame(self, bg="#111827", padx=16, pady=12)
        ctrl.pack(fill=tk.X, padx=16, pady=6)

        # Left: Add Files & Settings
        left_ctrl = tk.Frame(ctrl, bg="#111827")
        left_ctrl.pack(side=tk.LEFT, fill=tk.X, expand=True)

        btn_row = tk.Frame(left_ctrl, bg="#111827")
        btn_row.pack(fill=tk.X)

        tk.Button(
            btn_row,
            text="+ Add Photos / Videos (Batch)",
            bg="#10b981",
            fg="#042f2e",
            font=("TkDefaultFont", 10, "bold"),
            relief=tk.FLAT,
            padx=14,
            pady=6,
            command=self._prompt_add_files,
        ).pack(side=tk.LEFT, padx=(0, 8))

        self.btn_clean_all = tk.Button(
            btn_row,
            text="Clean All",
            bg="#1e293b",
            fg="#f8fafc",
            font=("TkDefaultFont", 9, "bold"),
            relief=tk.FLAT,
            padx=12,
            pady=6,
            state=tk.DISABLED,
            command=self._clean_all_async,
        )
        self.btn_clean_all.pack(side=tk.LEFT, padx=4)

        self.btn_export_all = tk.Button(
            btn_row,
            text="Save All Cleaned Files...",
            bg="#1e293b",
            fg="#10b981",
            font=("TkDefaultFont", 9, "bold"),
            relief=tk.FLAT,
            padx=12,
            pady=6,
            state=tk.DISABLED,
            command=self._save_all_cleaned,
        )
        self.btn_export_all.pack(side=tk.LEFT, padx=4)

        self.btn_clear = tk.Button(
            btn_row,
            text="Clear List",
            bg="#450a0a",
            fg="#fca5a5",
            font=("TkDefaultFont", 9),
            relief=tk.FLAT,
            padx=10,
            pady=6,
            state=tk.DISABLED,
            command=self._clear_all,
        )
        self.btn_clear.pack(side=tk.LEFT, padx=4)

        # Settings row
        opt_row = tk.Frame(left_ctrl, bg="#111827")
        opt_row.pack(fill=tk.X, pady=(10, 0))

        tk.Label(opt_row, text="Photo Mode:", bg="#111827", fg="#94a3b8", font=("TkDefaultFont", 9)).pack(side=tk.LEFT)
        pm_menu = ttk.Combobox(
            opt_row,
            textvariable=self.photo_mode,
            values=["lossless", "canvas"],
            state="readonly",
            width=10,
        )
        pm_menu.pack(side=tk.LEFT, padx=(4, 10))

        tk.Label(opt_row, text="JPEG Quality:", bg="#111827", fg="#94a3b8", font=("TkDefaultFont", 9)).pack(side=tk.LEFT)
        tk.Spinbox(
            opt_row, from_=50, to=100, textvariable=self.jpeg_quality, width=4, bg="#1e293b", fg="#f8fafc"
        ).pack(side=tk.LEFT, padx=(4, 14))

        tk.Label(opt_row, text="Video Mode:", bg="#111827", fg="#94a3b8", font=("TkDefaultFont", 9)).pack(side=tk.LEFT)
        vm_menu = ttk.Combobox(
            opt_row,
            textvariable=self.video_mode,
            values=["lossless", "reencode"],
            state="readonly",
            width=10,
        )
        vm_menu.pack(side=tk.LEFT, padx=(4, 10))

        tk.Label(opt_row, text="Max Res:", bg="#111827", fg="#94a3b8", font=("TkDefaultFont", 9)).pack(side=tk.LEFT)
        ttk.Combobox(
            opt_row,
            textvariable=self.video_res,
            values=["orig", "1080", "720"],
            state="readonly",
            width=6,
        ).pack(side=tk.LEFT, padx=(4, 10))

        self.lbl_summary = tk.Label(
            opt_row, text="No files loaded.", bg="#111827", fg="#94a3b8", font=("TkDefaultFont", 9, "bold")
        )
        self.lbl_summary.pack(side=tk.RIGHT)

        # Split Pane: Upper File Queue Table + Lower Metadata & Verification Inspector
        paned = tk.PanedWindow(self, orient=tk.VERTICAL, bg="#090d16", sashwidth=6, sashrelief=tk.FLAT)
        paned.pack(fill=tk.BOTH, expand=True, padx=16, pady=(4, 12))

        # Upper: File Queue Frame
        q_frame = tk.Frame(paned, bg="#111827")
        q_cols = ("name", "type", "size", "ai_status", "meta_count", "status")
        self.tree_files = ttk.Treeview(q_frame, columns=q_cols, show="headings", selectmode="browse")
        self.tree_files.heading("name", text="File Name")
        self.tree_files.heading("type", text="Format")
        self.tree_files.heading("size", text="Size (Before -> After)")
        self.tree_files.heading("ai_status", text="AI Label Detection")
        self.tree_files.heading("meta_count", text="Metadata Items")
        self.tree_files.heading("status", text="Processing Status")

        self.tree_files.column("name", width=260)
        self.tree_files.column("type", width=75, anchor=tk.CENTER)
        self.tree_files.column("size", width=165, anchor=tk.CENTER)
        self.tree_files.column("ai_status", width=175, anchor=tk.CENTER)
        self.tree_files.column("meta_count", width=110, anchor=tk.CENTER)
        self.tree_files.column("status", width=320)

        q_scroll = ttk.Scrollbar(q_frame, orient=tk.VERTICAL, command=self.tree_files.yview)
        self.tree_files.configure(yscrollcommand=q_scroll.set)
        self.tree_files.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        q_scroll.pack(side=tk.RIGHT, fill=tk.Y)
        self.tree_files.bind("<<TreeviewSelect>>", self._on_file_select)

        paned.add(q_frame, height=250)

        # Lower: Per-File Actions & Metadata Viewer
        d_frame = tk.Frame(paned, bg="#111827", padx=12, pady=10)

        act_bar = tk.Frame(d_frame, bg="#111827")
        act_bar.pack(fill=tk.X, pady=(0, 8))

        self.lbl_selected_title = tk.Label(
            act_bar,
            text="Select a file above to inspect metadata or edit visual watermarks",
            bg="#111827",
            fg="#f8fafc",
            font=("TkDefaultFont", 10, "bold"),
        )
        self.lbl_selected_title.pack(side=tk.LEFT)

        self.btn_remove_item = tk.Button(
            act_bar, text="Remove File", bg="#450a0a", fg="#fca5a5", relief=tk.FLAT, padx=10, pady=4,
            state=tk.DISABLED, command=self._remove_selected_item
        )
        self.btn_remove_item.pack(side=tk.RIGHT, padx=3)

        self.btn_save_one = tk.Button(
            act_bar, text="Save Cleaned File", bg="#064e3b", fg="#6ee7b7", font=("TkDefaultFont", 9, "bold"),
            relief=tk.FLAT, padx=10, pady=4, state=tk.DISABLED, command=self._save_selected_item
        )
        self.btn_save_one.pack(side=tk.RIGHT, padx=3)

        self.btn_clean_one = tk.Button(
            act_bar, text="Clean Selected", bg="#10b981", fg="#042f2e", font=("TkDefaultFont", 9, "bold"),
            relief=tk.FLAT, padx=10, pady=4, state=tk.DISABLED, command=self._clean_selected_async
        )
        self.btn_clean_one.pack(side=tk.RIGHT, padx=3)

        self.btn_edit_wm = tk.Button(
            act_bar, text="Remove Watermark...", bg="#1e293b", fg="#d8b4fe", font=("TkDefaultFont", 9, "bold"),
            relief=tk.FLAT, padx=10, pady=4, state=tk.DISABLED, command=self._open_wm_for_selected
        )
        self.btn_edit_wm.pack(side=tk.RIGHT, padx=3)

        # AI Findings & Verification Summary Box
        self.txt_summary = tk.Text(
            d_frame, height=4, bg="#090d16", fg="#cbd5e1", relief=tk.FLAT, padx=10, pady=6, font=("TkDefaultFont", 9)
        )
        self.txt_summary.pack(fill=tk.X, pady=(0, 8))
        self.txt_summary.insert(tk.END, "Metadata & verification summary will appear here.")
        self.txt_summary.config(state=tk.DISABLED)

        # Metadata Table
        m_frame = tk.Frame(d_frame, bg="#111827")
        m_frame.pack(fill=tk.BOTH, expand=True)

        m_cols = ("category", "tag", "value")
        self.tree_meta = ttk.Treeview(m_frame, columns=m_cols, show="headings")
        self.tree_meta.heading("category", text="Category")
        self.tree_meta.heading("tag", text="Tag / Field")
        self.tree_meta.heading("value", text="Detected Value")

        self.tree_meta.column("category", width=140)
        self.tree_meta.column("tag", width=220)
        self.tree_meta.column("value", width=720)
        self.tree_meta.tag_configure("ai_row", background="#450a0a", foreground="#fecaca")

        m_scroll = ttk.Scrollbar(m_frame, orient=tk.VERTICAL, command=self.tree_meta.yview)
        self.tree_meta.configure(yscrollcommand=m_scroll.set)
        self.tree_meta.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        m_scroll.pack(side=tk.RIGHT, fill=tk.Y)

        paned.add(d_frame, height=380)

    # --------------------------------------------------------------------------
    # File Ingestion & Selection
    # --------------------------------------------------------------------------
    def _prompt_add_files(self) -> None:
        paths = filedialog.askopenfilenames(
            title="Select Photos or Videos",
            filetypes=[
                (
                    "Supported Media",
                    "*.jpg *.jpeg *.png *.webp *.heic *.heif *.mp4 *.mov *.m4v *.webm *.mkv",
                ),
                ("Images", "*.jpg *.jpeg *.png *.webp *.heic *.heif"),
                ("Videos", "*.mp4 *.mov *.m4v *.webm *.mkv"),
                ("All Files", "*.*"),
            ],
        )
        if paths:
            self._ingest_files(list(paths))

    def _ingest_files(self, paths: List[str]) -> None:
        for fp in paths:
            try:
                size = os.path.getsize(fp)
                if size == 0:
                    messagebox.showwarning("Empty File", f'"{os.path.basename(fp)}" is 0 bytes and was skipped.')
                    continue
                if size > MAX_SAFE_BYTES:
                    messagebox.showwarning(
                        "File Too Large",
                        f'"{os.path.basename(fp)}" ({format_bytes(size)}) exceeds the 1.5 GB safe memory limit.',
                    )
                    continue

                with open(fp, "rb") as f:
                    data = f.read()

                info = detect_format(data, fp)
                if info.kind == "unknown":
                    messagebox.showwarning("Unsupported Format", f'Unsupported file format: "{os.path.basename(fp)}".')
                    continue

                report = scan_metadata(data, info)
                status_msg = "Waiting to clean"
                if info.fmt == "heic" and not HAS_PIL:
                    status_msg = "HEIC detected — install Pillow/heif plugin to decode HEIC."

                item = FileItem(
                    item_id=f"item_{len(self.items)}_{os.path.basename(fp)}_{id(fp)}",
                    filepath=fp,
                    name=os.path.basename(fp),
                    orig_size=size,
                    info=info,
                    initial_meta=report,
                    status_msg=status_msg,
                )
                self.items.append(item)
            except Exception as exc:
                messagebox.showerror("Read Error", f'Failed to read "{fp}": {exc}')

        self._refresh_file_tree()
        if self.items and not self.selected_item_id:
            first_id = self.items[0].item_id
            self.tree_files.selection_set(first_id)
            self._on_file_select()

    def _get_selected_item(self) -> Optional[FileItem]:
        if not self.selected_item_id:
            return None
        return next((i for i in self.items if i.item_id == self.selected_item_id), None)

    def _on_file_select(self, _event: Any = None) -> None:
        sel = self.tree_files.selection()
        self.selected_item_id = sel[0] if sel else None
        self._refresh_detail_pane()

    # --------------------------------------------------------------------------
    # Cleaning Execution (Background Thread)
    # --------------------------------------------------------------------------
    def _clean_selected_async(self) -> None:
        item = self._get_selected_item()
        if item and not self.is_processing:
            self._run_clean_worker([item])

    def _clean_all_async(self) -> None:
        targets = [i for i in self.items if i.status != "done"]
        if targets and not self.is_processing:
            self._run_clean_worker(targets)

    def _run_clean_worker(self, targets: List[FileItem]) -> None:
        self.is_processing = True
        self._refresh_global_buttons()

        def worker() -> None:
            for item in targets:
                self._clean_one_item(item)
            self.after(0, self._on_batch_finished)

        threading.Thread(target=worker, daemon=True).start()

    def _on_batch_finished(self) -> None:
        self.is_processing = False
        self._refresh_file_tree()
        self._refresh_detail_pane()

    def _clean_one_item(self, item: FileItem) -> None:
        item.status = "processing"
        item.status_msg = "Cleaning metadata..."
        self.after(0, self._refresh_file_tree)

        try:
            with open(item.filepath, "rb") as f:
                raw_bytes = f.read()

            out_bytes: bytes
            out_ext: str
            removed: List[str]

            if item.info.kind == "image":
                use_canvas = (
                    self.photo_mode.get() == "canvas"
                    or item.has_image_wm_edit
                    or item.info.fmt == "heic"
                )
                if use_canvas:
                    if not HAS_PIL:
                        raise RuntimeError("Canvas re-encode / watermark edit requires Pillow (`pip install pillow`).")
                    img = item.edited_pil_image.copy() if item.edited_pil_image is not None else Image.open(item.filepath)
                    if img.mode in ("RGBA", "P") and item.info.fmt != "png":
                        img = img.convert("RGB")

                    import io

                    buf = io.BytesIO()
                    if item.info.fmt == "png":
                        img.save(buf, format="PNG")
                        out_ext = "png"
                    elif item.info.fmt == "webp":
                        img.save(buf, format="WEBP", quality=self.jpeg_quality.get())
                        out_ext = "webp"
                    else:
                        img.convert("RGB").save(buf, format="JPEG", quality=self.jpeg_quality.get())
                        out_ext = "jpg"

                    out_bytes = buf.getvalue()
                    removed = ["All EXIF, XMP, IPTC, ICC, C2PA & Thumbnails (Canvas Redraw)"]
                    if item.has_image_wm_edit:
                        removed.append("Visual Watermark Edited")
                else:
                    if item.info.fmt == "jpeg":
                        out_bytes, removed = clean_jpeg_lossless(raw_bytes)
                    elif item.info.fmt == "png":
                        out_bytes, removed = clean_png_lossless(raw_bytes)
                    elif item.info.fmt == "webp":
                        out_bytes, removed = clean_webp_lossless(raw_bytes)
                    else:
                        raise RuntimeError("Unsupported photo format for lossless stripping.")
                    out_ext = item.info.ext
                    if not removed:
                        removed = ["No external metadata segments found (already clean)"]

            elif item.info.kind == "video":
                force_reencode = (
                    self.video_mode.get() == "reencode"
                    or len(item.video_wm_regions) > 0
                    or item.info.fmt in ("webm", "mkv")
                )
                if not force_reencode and item.info.fmt in ("mp4", "mov"):
                    item.status_msg = "Removing metadata boxes & recalculating stco/co64 offsets..."
                    self.after(0, self._refresh_file_tree)
                    out_bytes, removed = clean_isobmff_lossless(raw_bytes)
                    out_ext = item.info.ext
                    if not removed:
                        removed = ["No metadata boxes found"]
                else:
                    max_h = 99999 if self.video_res.get() == "orig" else int(self.video_res.get())

                    def prog_cb(pct: int) -> None:
                        item.status_msg = f"Re-encoding video... {pct}%"
                        self.after(0, self._refresh_file_tree)

                    out_bytes, out_ext, removed = reencode_video_local(
                        item, max_h, self.video_bitrate.get(), prog_cb
                    )
            else:
                raise RuntimeError("Unsupported file type.")

            # Re-scan cleaned bytes to verify zero remaining metadata / AI labels
            out_info = detect_format(out_bytes, f"cleaned.{out_ext}")
            rescan = scan_metadata(out_bytes, out_info)

            item.cleaned_bytes = out_bytes
            item.cleaned_size = len(out_bytes)
            item.cleaned_filename = build_clean_filename(item.filepath, out_ext)
            item.removed_list = removed
            item.verify_is_clean = (len(rescan.entries) == 0) and (not rescan.has_ai_label)
            item.verify_remaining = rescan.entries
            item.status = "done"
            item.status_msg = (
                "Completed & verified CLEAN"
                if item.verify_is_clean
                else f"Completed ({len(rescan.entries)} standard container tag(s) remaining)"
            )
        except Exception as exc:
            item.status = "error"
            item.status_msg = f"Failed: {exc}"
            traceback.print_exc()

        self.after(0, lambda: (self._refresh_file_tree(), self._refresh_detail_pane()))

    # --------------------------------------------------------------------------
    # Saving / Exporting Cleaned Files
    # --------------------------------------------------------------------------
    def _save_selected_item(self) -> None:
        item = self._get_selected_item()
        if not item or item.cleaned_bytes is None or not item.cleaned_filename:
            return
        save_path = filedialog.asksaveasfilename(
            title="Save Cleaned File",
            initialdir=os.path.dirname(item.filepath),
            initialfile=item.cleaned_filename,
        )
        if save_path:
            with open(save_path, "wb") as f:
                f.write(item.cleaned_bytes)
            messagebox.showinfo("Saved", f"Cleaned file saved to:\n{save_path}")

    def _save_all_cleaned(self) -> None:
        ready = [i for i in self.items if i.status == "done" and i.cleaned_bytes is not None]
        if not ready:
            return
        out_dir = filedialog.askdirectory(title="Select Destination Folder for All Cleaned Files")
        if not out_dir:
            return
        saved_count = 0
        for item in ready:
            dest = os.path.join(out_dir, item.cleaned_filename or build_clean_filename(item.filepath))
            with open(dest, "wb") as f:
                f.write(item.cleaned_bytes)  # type: ignore[arg-type]
            saved_count += 1
        messagebox.showinfo("Batch Export Complete", f"Successfully saved {saved_count} cleaned file(s) to:\n{out_dir}")

    # --------------------------------------------------------------------------
    # Watermark Editor & Item Removal
    # --------------------------------------------------------------------------
    def _open_wm_for_selected(self) -> None:
        item = self._get_selected_item()
        if item and not self.is_processing:
            WatermarkEditorDialog(self, item, on_saved=lambda: (self._refresh_file_tree(), self._refresh_detail_pane()))

    def _remove_selected_item(self) -> None:
        item = self._get_selected_item()
        if not item or self.is_processing:
            return
        self.items = [i for i in self.items if i.item_id != item.item_id]
        self.selected_item_id = self.items[0].item_id if self.items else None
        self._refresh_file_tree()
        if self.selected_item_id:
            self.tree_files.selection_set(self.selected_item_id)
        self._refresh_detail_pane()

    def _clear_all(self) -> None:
        if self.is_processing:
            return
        self.items.clear()
        self.selected_item_id = None
        self._refresh_file_tree()
        self._refresh_detail_pane()

    # --------------------------------------------------------------------------
    # UI Refresh Helpers
    # --------------------------------------------------------------------------
    def _refresh_global_buttons(self) -> None:
        total = len(self.items)
        cleaned = sum(1 for i in self.items if i.status == "done")
        ai_count = sum(1 for i in self.items if i.initial_meta.has_ai_label)

        if total == 0:
            self.lbl_summary.config(text="No files loaded.")
        else:
            ai_txt = f" | {ai_count} AI label(s) detected" if ai_count else ""
            self.lbl_summary.config(text=f"{total} file(s) | {cleaned} cleaned{ai_txt}")

        self.btn_clean_all.config(state=tk.NORMAL if (total > 0 and not self.is_processing) else tk.DISABLED)
        self.btn_export_all.config(state=tk.NORMAL if cleaned > 0 else tk.DISABLED)
        self.btn_clear.config(state=tk.NORMAL if (total > 0 and not self.is_processing) else tk.DISABLED)

    def _refresh_file_tree(self) -> None:
        self._refresh_global_buttons()
        existing = set(self.tree_files.get_children())
        wanted = {i.item_id for i in self.items}

        for old_id in existing - wanted:
            self.tree_files.delete(old_id)

        for item in self.items:
            size_str = (
                f"{format_bytes(item.orig_size)} -> {format_bytes(item.cleaned_size)}"
                if item.cleaned_size is not None
                else format_bytes(item.orig_size)
            )
            ai_str = "AI LABEL DETECTED" if item.initial_meta.has_ai_label else "CLEAN (No AI Label)"
            if item.verify_is_clean is True:
                ai_str += " -> VERIFIED CLEAN"

            vals = (
                item.name,
                item.info.ext.upper(),
                size_str,
                ai_str,
                str(len(item.initial_meta.entries)),
                item.status_msg,
            )
            if self.tree_files.exists(item.item_id):
                self.tree_files.item(item.item_id, values=vals)
            else:
                self.tree_files.insert("", tk.END, iid=item.item_id, values=vals)

    def _refresh_detail_pane(self) -> None:
        item = self._get_selected_item()
        self.tree_meta.delete(*self.tree_meta.get_children())

        self.txt_summary.config(state=tk.NORMAL)
        self.txt_summary.delete("1.0", tk.END)

        if not item:
            self.lbl_selected_title.config(text="Select a file above to inspect metadata or edit visual watermarks")
            self.txt_summary.insert(tk.END, "No file selected.")
            self.txt_summary.config(state=tk.DISABLED)
            for b in (self.btn_edit_wm, self.btn_clean_one, self.btn_save_one, self.btn_remove_item):
                b.config(state=tk.DISABLED)
            return

        self.lbl_selected_title.config(text=f"Inspector: {item.name}")
        self.btn_edit_wm.config(state=tk.NORMAL if not self.is_processing else tk.DISABLED)
        self.btn_clean_one.config(state=tk.NORMAL if not self.is_processing else tk.DISABLED)
        self.btn_save_one.config(state=tk.NORMAL if (item.status == "done" and item.cleaned_bytes) else tk.DISABLED)
        self.btn_remove_item.config(state=tk.NORMAL if not self.is_processing else tk.DISABLED)

        lines: List[str] = []
        if item.initial_meta.has_ai_label:
            lines.append("[!] AI LABEL / PROVENANCE DETECTED:")
            for f in item.initial_meta.ai_findings:
                lines.append(f"    • {f}")
        else:
            lines.append("[OK] No C2PA, IPTC DigitalSourceType AI, or AI generation prompts detected.")

        if item.status == "done":
            lines.append("")
            lines.append(f"Output File: {item.cleaned_filename} ({format_bytes(item.cleaned_size or 0)})")
            lines.append("Removed Metadata / Segments: " + ", ".join(item.removed_list))
            lines.append(
                "Post-Clean Re-Scan Verification: "
                + ("VERIFIED CLEAN (0 metadata items remaining)" if item.verify_is_clean else f"{len(item.verify_remaining)} tag(s) remaining")
            )

        self.txt_summary.insert(tk.END, "\n".join(lines))
        self.txt_summary.config(state=tk.DISABLED)

        if not item.initial_meta.entries:
            self.tree_meta.insert("", tk.END, values=("—", "None", "No EXIF, XMP, IPTC, ICC, or C2PA metadata detected."))
        else:
            for entry in item.initial_meta.entries:
                tags = ("ai_row",) if entry.is_ai else ()
                self.tree_meta.insert("", tk.END, values=(entry.category, entry.tag, entry.value), tags=tags)


# ==============================================================================
# 9. COMMAND-LINE INTERFACE
# ==============================================================================
# Exit codes:
#   scan   0 = no AI label found · 2 = AI label detected · 1 = error
#   clean  0 = every file cleaned · 1 = at least one file failed
#   (no args) launches the GUI; 1 with a clear message if Tkinter/display
#   is unavailable.

# Formats the CLI can clean losslessly (binary stripping, no re-encode).
_CLI_CLEANERS: Dict[str, Callable[[bytes], Tuple[bytes, List[str]]]] = {
    "jpeg": clean_jpeg_lossless,
    "png": clean_png_lossless,
    "webp": clean_webp_lossless,
    "mp4": clean_isobmff_lossless,
    "mov": clean_isobmff_lossless,
}


def _cli_load(path_str: str) -> Tuple[Path, bytes, FileInfo]:
    """Read a file and detect its format. Raises ValueError with a clear
    message on any problem (never a traceback for expected failures)."""
    path = Path(path_str)
    if not path.is_file():
        raise ValueError(f"file not found: {path_str}")
    size = path.stat().st_size
    if size > MAX_SAFE_BYTES:
        raise ValueError(
            f"{path_str}: file too large ({format_bytes(size)} > "
            f"{format_bytes(MAX_SAFE_BYTES)} safety limit)"
        )
    try:
        data = path.read_bytes()
    except OSError as exc:
        raise ValueError(f"{path_str}: cannot read file ({exc.strerror or exc})")
    return path, data, detect_format(data, path.name)


def _cli_print_report(report: ScanReport) -> None:
    if report.entries:
        for entry in report.entries:
            mark = " [AI]" if entry.is_ai else ""
            print(f"  {entry.category} · {entry.tag}: {entry.value}{mark}")
    else:
        print("  (no metadata entries detected)")
    if report.ai_findings:
        print("  AI LABEL FINDINGS:")
        for finding in report.ai_findings:
            print(f"    ⚠ {finding}")


def cmd_scan(paths: List[str]) -> int:
    """Inspect files and print detected metadata + AI findings."""
    exit_code = 0
    for path_str in paths:
        try:
            path, data, info = _cli_load(path_str)
        except ValueError as exc:
            print(f"error: {exc}", file=sys.stderr)
            exit_code = 1
            continue
        print(f"{path}  [{info.kind}/{info.fmt}, {format_bytes(len(data))}]")
        if info.fmt == "unknown":
            print("  unsupported format (expected JPG/PNG/WebP/HEIC/MP4/MOV/WebM/MKV)")
            exit_code = 1
            continue
        report = scan_metadata(data, info)
        _cli_print_report(report)
        if report.has_ai_label:
            print("  → AI label detected")
            if exit_code == 0:
                exit_code = 2
        else:
            print("  → no AI label detected")
    return exit_code


def cmd_clean(paths: List[str], out_dir: Optional[str]) -> int:
    """Strip metadata losslessly, writing <name>_cleaned.<ext> per file."""
    exit_code = 0
    out_path = Path(out_dir) if out_dir else None
    if out_path is not None:
        try:
            out_path.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            print(f"error: cannot create output directory {out_dir} ({exc})", file=sys.stderr)
            return 1
    for path_str in paths:
        try:
            path, data, info = _cli_load(path_str)
        except ValueError as exc:
            print(f"error: {exc}", file=sys.stderr)
            exit_code = 1
            continue
        cleaner = _CLI_CLEANERS.get(info.fmt)
        if cleaner is None:
            print(
                f"error: {path}: lossless CLI cleaning supports JPG/PNG/WebP/MP4/MOV; "
                f"'{info.fmt}' needs the GUI/web re-encode mode",
                file=sys.stderr,
            )
            exit_code = 1
            continue
        try:
            cleaned, removed = cleaner(data)
        except Exception as exc:  # corrupt container etc. — report, don't crash
            print(f"error: {path}: cleaning failed ({exc})", file=sys.stderr)
            exit_code = 1
            continue
        dest_dir = out_path if out_path is not None else path.parent
        dest = dest_dir / build_clean_filename(path.name, info.ext)
        try:
            dest.write_bytes(cleaned)
        except OSError as exc:
            print(f"error: {dest}: cannot write file ({exc.strerror or exc})", file=sys.stderr)
            exit_code = 1
            continue
        verify = scan_metadata(cleaned, detect_format(cleaned, dest.name))
        print(f"{path} → {dest}")
        print(
            f"  {format_bytes(len(data))} → {format_bytes(len(cleaned))} "
            f"({len(cleaned) - len(data):+,} bytes)"
        )
        print(f"  removed: {', '.join(removed) if removed else '(nothing to remove)'}")
        if verify.has_ai_label:
            print(f"  re-scan: ⚠ {len(verify.ai_findings)} AI finding(s) remain")
            for finding in verify.ai_findings:
                print(f"    ⚠ {finding}")
        elif verify.entries:
            print(f"  re-scan: no AI label; {len(verify.entries)} metadata entr(ies) remain")
        else:
            print("  re-scan: ✓ clean (no metadata, no AI label)")
    return exit_code


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="metaclean",
        description=(
            "MetaClean — inspect and losslessly strip photo/video metadata "
            "(EXIF, GPS, XMP, IPTC, C2PA AI labels). 100% local, no uploads. "
            "Run without arguments to launch the desktop GUI."
        ),
        epilog=(
            "exit codes: scan → 0 no AI label, 2 AI label detected, 1 error; "
            "clean → 0 all files cleaned, 1 at least one failure.\n"
            "examples:\n"
            "  metaclean scan photo.jpg video.mp4\n"
            "  metaclean clean photo.jpg -o cleaned/\n"
            "  metaclean            # launch GUI"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--version", action="version", version=f"metaclean {__version__}")
    sub = parser.add_subparsers(dest="command", metavar="<command>")

    p_scan = sub.add_parser(
        "scan",
        help="inspect metadata & AI labels (read-only)",
        description="Print detected metadata and AI-label findings for each file.",
    )
    p_scan.add_argument("files", nargs="+", metavar="FILE", help="photo/video file(s) to inspect")

    p_clean = sub.add_parser(
        "clean",
        help="strip metadata losslessly (no re-encode)",
        description=(
            "Remove metadata containers directly from the binary structure "
            "(JPG/PNG/WebP/MP4/MOV) and write <name>_cleaned.<ext>. "
            "Original files are never modified."
        ),
    )
    p_clean.add_argument("files", nargs="+", metavar="FILE", help="photo/video file(s) to clean")
    p_clean.add_argument(
        "-o",
        "--output-dir",
        metavar="DIR",
        default=None,
        help="write cleaned files into DIR (default: same folder as each input)",
    )
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "scan":
        return cmd_scan(args.files)
    if args.command == "clean":
        return cmd_clean(args.files, args.output_dir)
    # No subcommand → desktop GUI (original behaviour).
    if not HAS_TK:
        print(
            "error: the MetaClean GUI needs Tkinter, which is not installed.\n"
            "Install it (e.g. `sudo apt install python3-tk`) or use the CLI:\n"
            "  metaclean scan <file...>   ·   metaclean clean <file...>",
            file=sys.stderr,
        )
        return 1
    try:
        app = MetaCleanApp()
    except Exception as exc:  # no display, etc.
        print(
            f"error: could not open the GUI ({exc}).\n"
            "Use the CLI instead:  metaclean scan <file...>  ·  metaclean clean <file...>",
            file=sys.stderr,
        )
        return 1
    app.mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main())