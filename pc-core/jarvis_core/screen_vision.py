"""Active-cursor monitor capture with reticle annotation and pixel mapping."""

from __future__ import annotations

import ctypes
import io
from dataclasses import dataclass

import mss
from PIL import Image, ImageDraw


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
    except Exception:
        return 0, 0


def find_monitor_for_point(monitors: list[dict], x: int, y: int) -> dict:
    for mon in monitors[1:]:
        if mon["left"] <= x < mon["left"] + mon["width"] and mon["top"] <= y < mon["top"] + mon["height"]:
            return mon
    return monitors[1] if len(monitors) > 1 else monitors[0]


def _encode_monitor_img(sct: mss.MSS, mon: dict, cx: int, cy: int, max_width: int) -> tuple[bytes, MonitorRect]:
    shot = sct.grab(mon)
    img = Image.frombytes("RGB", shot.size, shot.rgb)
    rect = MonitorRect(int(mon["left"]), int(mon["top"]), int(mon["width"]), int(mon["height"]))
    if rect.left <= cx < rect.left + rect.width and rect.top <= cy < rect.top + rect.height:
        rel_x = max(0, min(img.width - 1, cx - rect.left))
        rel_y = max(0, min(img.height - 1, cy - rect.top))
        draw = ImageDraw.Draw(img)
        draw.ellipse((rel_x - 16, rel_y - 16, rel_x + 16, rel_y + 16), outline=(56, 189, 248), width=3)
        draw.ellipse((rel_x - 4, rel_y - 4, rel_x + 4, rel_y + 4), fill=(34, 211, 238))
    if img.width > max_width:
        ratio = max_width / float(img.width)
        img = img.resize((max_width, max(1, int(img.height * ratio))), Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=78, optimize=True)
    return buf.getvalue(), rect


def capture_cursor_monitor(max_width: int = 1536) -> tuple[bytes | None, MonitorRect | None]:
    """Captures the monitor under the mouse cursor and draws a subtle cyan reticle."""
    try:
        cx, cy = get_cursor_position()
        with mss.MSS() as sct:
            mon = find_monitor_for_point(sct.monitors, cx, cy)
            return _encode_monitor_img(sct, mon, cx, cy, max_width)
    except Exception as exc:
        print(f"Screen capture skipped: {exc}")
        return None, None


def capture_all_monitors(max_width: int = 1366) -> list[tuple[int, bytes, MonitorRect]]:
    """Captures every active Windows monitor so dual-screen apps are all visible to the agent."""
    try:
        cx, cy = get_cursor_position()
        results: list[tuple[int, bytes, MonitorRect]] = []
        with mss.MSS() as sct:
            for idx, mon in enumerate(sct.monitors[1:], start=1):
                jpeg, rect = _encode_monitor_img(sct, mon, cx, cy, max_width)
                results.append((idx, jpeg, rect))
        return results
    except Exception as exc:
        print(f"Multi-monitor capture skipped: {exc}")
        return []


def capture_monitor_by_index(monitor_idx: int = 1, max_width: int = 1152, quality: int = 72) -> tuple[bytes | None, MonitorRect | None]:
    """Captures a single specific monitor (1-based index) to minimize vision token usage or for screen peek."""
    try:
        cx, cy = get_cursor_position()
        with mss.MSS() as sct:
            monitors = sct.monitors[1:] or sct.monitors
            idx = max(0, min(len(monitors) - 1, int(monitor_idx) - 1))
            shot = sct.grab(monitors[idx])
            img = Image.frombytes("RGB", shot.size, shot.rgb)
            mon = monitors[idx]
            rect = MonitorRect(int(mon["left"]), int(mon["top"]), int(mon["width"]), int(mon["height"]))
            if rect.left <= cx < rect.left + rect.width and rect.top <= cy < rect.top + rect.height:
                rel_x = max(0, min(img.width - 1, cx - rect.left))
                rel_y = max(0, min(img.height - 1, cy - rect.top))
                ImageDraw.Draw(img).ellipse((rel_x - 10, rel_y - 10, rel_x + 10, rel_y + 10), outline=(56, 189, 248), width=2)
            if img.width > max_width:
                ratio = max_width / float(img.width)
                img = img.resize((max_width, max(1, int(img.height * ratio))), Image.Resampling.LANCZOS)
            buf = io.BytesIO()
            img.save(buf, format="JPEG", quality=quality, optimize=True)
            return buf.getvalue(), rect
    except Exception as exc:
        print(f"Single-monitor capture skipped: {exc}")
        return None, None
