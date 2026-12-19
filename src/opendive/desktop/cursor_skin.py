"""Cursor skin loader for the overlay cursor window (v2.0).

Reads `assets-logo/opendive-cursor.cur` (or the copied `assets/` file in an
install) without changing it: picks the size closest to the DPI-scaled target,
scales the image and the hotspot from the .cur entry. The system cursor is
never replaced; only the overlay draws this skin.
"""

from __future__ import annotations

import io
import os
import struct
import sys
from dataclasses import dataclass
from pathlib import Path

from PIL import Image

CURSOR_FILENAME = "opendive-cursor.cur"
BASE_CURSOR_PX = 32  # Windows default cursor size at 100% scaling
MAX_CURSOR_PX = 128


@dataclass(frozen=True)
class CursorSkin:
    image: Image.Image
    hotspot: tuple[int, int]
    source_size: tuple[int, int]
    path: str


def _candidates() -> list[Path]:
    out: list[Path] = []
    env = os.environ.get("OPENDIVE_CURSOR_SKIN")
    if env:
        out.append(Path(env))
    here = Path(__file__).resolve()
    # Installed layout: <install>\assets\opendive-cursor.cur next to the launcher.
    out.append(here.parent / "assets" / CURSOR_FILENAME)
    out.append(Path(sys.executable).resolve().parent / "assets" / CURSOR_FILENAME)
    out.append(Path(sys.executable).resolve().parent.parent / "assets" / CURSOR_FILENAME)
    # Source checkout: <repo>/assets-logo/opendive-cursor.cur and <repo>/assets/.
    for parent in list(here.parents)[:4]:
        out.append(parent / "assets-logo" / CURSOR_FILENAME)
        out.append(parent / "assets" / CURSOR_FILENAME)
    out.append(Path.cwd() / "assets-logo" / CURSOR_FILENAME)
    return out


def find_skin() -> Path | None:
    for path in _candidates():
        try:
            if path.is_file():
                return path
        except OSError:
            continue
    return None


def read_cur_entries(data: bytes) -> list[dict]:
    """Return the CUR directory entries: size, hotspot and image bytes."""
    if len(data) < 6:
        return []
    _reserved, kind, count = struct.unpack_from("<HHH", data, 0)
    if kind != 2:
        return []
    entries: list[dict] = []
    for i in range(count):
        off = 6 + i * 16
        if off + 16 > len(data):
            break
        w, h, _colors, _res, hx, hy, size, image_off = struct.unpack_from("<BBBBHHII", data, off)
        w = w or 256
        h = h or 256
        blob = data[image_off:image_off + size]
        if not blob:
            continue
        entries.append({"width": w, "height": h, "hotspot": (hx, hy), "bytes": blob})
    return entries


def _entry_image(entry: dict) -> Image.Image | None:
    """Decode a CUR entry as an ICO single-image and return RGBA pixels."""
    w = entry["width"] if entry["width"] < 256 else 0
    h = entry["height"] if entry["height"] < 256 else 0
    blob = entry["bytes"]
    ico = struct.pack("<HHH", 0, 1, 1) + struct.pack("<BBBBHHII", w, h, 0, 0, 0, 0, len(blob), 22) + blob
    try:
        with Image.open(io.BytesIO(ico)) as im:
            return im.convert("RGBA")
    except Exception:
        return None


def load_cursor_skin(path: str | Path, target_px: int = BASE_CURSOR_PX) -> CursorSkin | None:
    """Load the .cur and scale it to `target_px`; hotspot scales with it."""
    try:
        data = Path(path).read_bytes()
    except OSError:
        return None
    entries = read_cur_entries(data)
    decoded: list[tuple[dict, Image.Image]] = []
    for entry in entries:
        img = _entry_image(entry)
        if img is not None and img.width > 0 and img.height > 0:
            decoded.append((entry, img))
    if not decoded:
        return None
    target_px = max(8, min(MAX_CURSOR_PX, int(target_px)))
    entry, image = min(decoded, key=lambda pair: (abs(pair[1].width - target_px), -pair[1].width))
    hx, hy = entry["hotspot"]
    src_w, src_h = image.size
    if (src_w, src_h) != (target_px, target_px):
        image = image.resize((target_px, target_px), Image.LANCZOS)
    hotspot = (int(round(hx * target_px / src_w)), int(round(hy * target_px / src_h)))
    return CursorSkin(image=image, hotspot=hotspot, source_size=(src_w, src_h), path=str(path))


def default_cursor_skin(target_px: int = BASE_CURSOR_PX) -> CursorSkin | None:
    path = find_skin()
    if path is None:
        return None
    return load_cursor_skin(path, target_px)


def skin_for_dpi(dpi: int = 96, path: str | Path | None = None) -> CursorSkin | None:
    """DPIs: 96→32 px, 144→48 px, 192→64 px; clamped to the 128 px max."""
    target = max(8, min(MAX_CURSOR_PX, int(round(BASE_CURSOR_PX * float(dpi) / 96.0))))
    resolved = Path(path) if path else find_skin()
    if resolved is None:
        return None
    return load_cursor_skin(resolved, target)
