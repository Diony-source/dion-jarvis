"""Active-cursor monitor capture with SoM badges, coordinate ruler, zoom crop & pixel mapping."""

from __future__ import annotations

import ctypes
import io
import logging
from dataclasses import dataclass
from typing import Any

import mss
from PIL import Image, ImageDraw

logger = logging.getLogger("jarvis.vision")


@dataclass(frozen=True)
class MonitorRect:
    left: int
    top: int
    width: int
    height: int

    def map_normalized_point(self, norm_x: float, norm_y: float) -> tuple[int, int]:
        clamped_x = max(0.0, min(1000.0, float(norm_x))) / 1000.0
        clamped_y = max(0.0, min(1000.0, float(norm_y))) / 1000.0
        px = self.left + int(round(clamped_x * self.width))
        py = self.top + int(round(clamped_y * self.height))
        return px, py


def get_cursor_position() -> tuple[int, int]:
    class _Point(ctypes.Structure):
        _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]

    pt = _Point()
    try:
        ctypes.windll.user32.GetCursorPos(ctypes.byref(pt))
        return int(pt.x), int(pt.y)
    except Exception as exc:
        logger.debug("Cursor pos fallback: %s", exc)
        return 0, 0


def find_monitor_for_point(monitors: list[dict], x: int, y: int) -> dict:
    for mon in monitors[1:]:
        if mon["left"] <= x < mon["left"] + mon["width"] and mon["top"] <= y < mon["top"] + mon["height"]:
            return mon
    return monitors[1] if len(monitors) > 1 else monitors[0]


def _draw_ruler_and_cursor(img: Image.Image, rect: MonitorRect, cx: int, cy: int) -> None:
    draw = ImageDraw.Draw(img)
    w, h = img.size
    draw.rectangle((0, 0, w, 16), fill=(10, 14, 22))
    draw.rectangle((0, 0, 26, h), fill=(10, 14, 22))
    for step in range(100, 1000, 100):
        px, py = int(step * w / 1000), int(step * h / 1000)
        draw.line((px, 0, px, 16), fill=(56, 189, 248), width=1)
        draw.text((min(w - 24, px + 2), 2), str(step), fill=(226, 232, 240))
        draw.line((0, py, 26, py), fill=(56, 189, 248), width=1)
        draw.text((2, min(h - 12, py + 1)), str(step), fill=(226, 232, 240))
    if rect.left <= cx < rect.left + rect.width and rect.top <= cy < rect.top + rect.height:
        nx = int(round((cx - rect.left) * 1000.0 / max(1, rect.width)))
        ny = int(round((cy - rect.top) * 1000.0 / max(1, rect.height)))
        rx = max(0, min(w - 1, int(nx * w / 1000)))
        ry = max(0, min(h - 1, int(ny * h / 1000)))
        draw.ellipse((rx - 14, ry - 14, rx + 14, ry + 14), outline=(56, 189, 248), width=3)
        draw.ellipse((rx - 4, ry - 4, rx + 4, ry + 4), fill=(34, 211, 238))
        draw.rectangle((min(w - 92, rx + 12), max(18, ry - 12), min(w - 2, rx + 90), max(32, ry + 4)), fill=(10, 14, 22))
        draw.text((min(w - 89, rx + 15), max(19, ry - 10)), f"M[{nx},{ny}]", fill=(56, 189, 248))


def annotate_som_boxes(jpeg_bytes: bytes, rect: MonitorRect, elements: list[dict[str, Any]]) -> bytes:
    """Draws Set-of-Mark numbered badges [id] on matching monitor elements for zero-guess clicking."""
    if not jpeg_bytes or not elements:
        return jpeg_bytes
    try:
        img = Image.open(io.BytesIO(jpeg_bytes)).convert("RGB")
        draw = ImageDraw.Draw(img)
        w, h = img.size
        sx = w / float(max(1, rect.width))
        sy = h / float(max(1, rect.height))
        for el in elements:
            ex, ey = int(el["x"]), int(el["y"])
            if not (rect.left <= ex < rect.left + rect.width and rect.top <= ey < rect.top + rect.height):
                continue
            rl, rt, rw, rh = el["rect"]
            x1 = max(2, min(w - 4, int((rl - rect.left) * sx)))
            y1 = max(18, min(h - 4, int((rt - rect.top) * sy)))
            x2 = max(x1 + 6, min(w - 2, int((rl + rw - rect.left) * sx)))
            y2 = max(y1 + 6, min(h - 2, int((rt + rh - rect.top) * sy)))
            draw.rectangle((x1, y1, x2, y2), outline=(245, 158, 11), width=2)
            tag = str(el["id"])
            bw = 8 + len(tag) * 7
            draw.rectangle((x1, max(18, y1 - 13), min(w - 2, x1 + bw), max(30, y1)), fill=(245, 158, 11))
            draw.text((x1 + 3, max(19, y1 - 12)), tag, fill=(10, 14, 22))
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=80, optimize=True)
        return buf.getvalue()
    except Exception as exc:
        logger.debug("SoM annotation skipped: %s", exc)
        return jpeg_bytes


def _encode_monitor_img(sct: mss.MSS, mon: dict, cx: int, cy: int, max_width: int, annotate: bool = True) -> tuple[bytes, MonitorRect]:
    shot = sct.grab(mon)
    img = Image.frombytes("RGB", shot.size, shot.rgb)
    rect = MonitorRect(int(mon["left"]), int(mon["top"]), int(mon["width"]), int(mon["height"]))
    if img.width > max_width:
        ratio = max_width / float(img.width)
        img = img.resize((max_width, max(1, int(img.height * ratio))), Image.Resampling.LANCZOS)
    if annotate:
        _draw_ruler_and_cursor(img, rect, cx, cy)
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=78, optimize=True)
    return buf.getvalue(), rect


def capture_cursor_monitor(max_width: int = 1536) -> tuple[bytes | None, MonitorRect | None]:
    try:
        cx, cy = get_cursor_position()
        with mss.MSS() as sct:
            return _encode_monitor_img(sct, find_monitor_for_point(sct.monitors, cx, cy), cx, cy, max_width)
    except Exception as exc:
        logger.debug("Screen capture skipped: %s", exc)
        return None, None


def capture_all_monitors(max_width: int = 1366) -> list[tuple[int, bytes, MonitorRect]]:
    try:
        cx, cy = get_cursor_position()
        results: list[tuple[int, bytes, MonitorRect]] = []
        with mss.MSS() as sct:
            for idx, mon in enumerate(sct.monitors[1:], start=1):
                jpeg, rect = _encode_monitor_img(sct, mon, cx, cy, max_width)
                results.append((idx, jpeg, rect))
        return results
    except Exception as exc:
        logger.debug("Multi-monitor capture skipped: %s", exc)
        return []


def capture_monitor_by_index(monitor_idx: int = 1, max_width: int = 1152, quality: int = 72, annotate: bool = True) -> tuple[bytes | None, MonitorRect | None]:
    try:
        cx, cy = get_cursor_position()
        with mss.MSS() as sct:
            monitors = sct.monitors[1:] or sct.monitors
            mon = monitors[max(0, min(len(monitors) - 1, int(monitor_idx) - 1))]
            jpeg, rect = _encode_monitor_img(sct, mon, cx, cy, max_width, annotate=annotate)
            return jpeg, rect
    except Exception as exc:
        logger.debug("Single-monitor capture skipped: %s", exc)
        return None, None


def capture_crop_zoom(monitor_idx: int, x_norm: float, y_norm: float, zoom: float = 2.6) -> tuple[bytes | None, MonitorRect | None]:
    """Captures a zoomed native-res region around (x_norm, y_norm) with its own 0..1000 sub-rect."""
    try:
        cx, cy = get_cursor_position()
        with mss.MSS() as sct:
            monitors = sct.monitors[1:] or sct.monitors
            mon = monitors[max(0, min(len(monitors) - 1, int(monitor_idx) - 1))]
            shot = sct.grab(mon)
            img = Image.frombytes("RGB", shot.size, shot.rgb)
            mw, mh = img.size
            cw = max(240, int(mw / max(1.5, zoom)))
            ch = max(180, int(mh / max(1.5, zoom)))
            px = int(max(0.0, min(1000.0, x_norm)) / 1000.0 * mw)
            py = int(max(0.0, min(1000.0, y_norm)) / 1000.0 * mh)
            x1 = max(0, min(mw - cw, px - cw // 2))
            y1 = max(0, min(mh - ch, py - ch // 2))
            crop = img.crop((x1, y1, x1 + cw, y1 + ch))
            sub_rect = MonitorRect(int(mon["left"]) + x1, int(mon["top"]) + y1, cw, ch)
            _draw_ruler_and_cursor(crop, sub_rect, cx, cy)
            buf = io.BytesIO()
            crop.save(buf, format="JPEG", quality=85, optimize=True)
            return buf.getvalue(), sub_rect
    except Exception as exc:
        logger.debug("Crop zoom capture skipped: %s", exc)
        return None, None
