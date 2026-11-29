"""Fast native Windows OCR screen locator with own-window masking & column-aware word matching."""

from __future__ import annotations

import asyncio
import concurrent.futures
import ctypes
import io
import logging
import os
import re
from ctypes import wintypes
from difflib import SequenceMatcher
from typing import Any

import mss
from PIL import Image, ImageDraw, ImageOps

logger = logging.getLogger("jarvis.screen_ocr")

_USER32 = getattr(ctypes, "windll", None) and ctypes.windll.user32
_TR_MAP = str.maketrans("çğıöşüâîûÇĞİÖŞÜÂÎÛ", "cgiosuaiucgiosuaiu")


def _fold(text: str) -> str:
    return re.sub(r"[^a-z0-9\s]", " ", (text or "").strip().translate(_TR_MAP).lower()).strip()


def _own_window_rects() -> list[tuple[int, int, int, int]]:
    if not _USER32:
        return []
    own_pid = os.getpid()
    rects: list[tuple[int, int, int, int]] = []

    @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    def _cb(hwnd: int, _lp: int) -> bool:
        if not _USER32.IsWindowVisible(hwnd):
            return True
        pid = ctypes.c_ulong()
        _USER32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if int(pid.value) != own_pid:
            return True
        rect = wintypes.RECT()
        if _USER32.GetWindowRect(hwnd, ctypes.byref(rect)) and rect.right > rect.left and rect.bottom > rect.top:
            rects.append((int(rect.left), int(rect.top), int(rect.right), int(rect.bottom)))
        return True

    try:
        _USER32.EnumWindows(_cb, 0)
    except Exception as exc:
        logger.debug("Own window enum skipped: %s", exc)
    return rects


def _mask_own_windows(img: Image.Image, origin_x: int, origin_y: int) -> Image.Image:
    rects = _own_window_rects()
    if not rects:
        return img
    work = img.copy()
    draw = ImageDraw.Draw(work)
    w, h = work.size
    for l, t, r, b in rects:
        x1, y1 = max(0, l - origin_x), max(0, t - origin_y)
        x2, y2 = min(w, r - origin_x), min(h, b - origin_y)
        if x2 > x1 and y2 > y1:
            draw.rectangle((x1, y1, x2, y2), fill=(12, 12, 12))
    return work


def _get_monitor_idx(x: int, y: int) -> int:
    try:
        with mss.MSS() as sct:
            for idx, mon in enumerate(sct.monitors[1:], start=1):
                if mon["left"] <= x < mon["left"] + mon["width"] and mon["top"] <= y < mon["top"] + mon["height"]:
                    return idx
    except Exception as exc:
        logger.debug("OCR monitor lookup skipped: %s", exc)
    return 1


def capture_window_or_monitor(hwnd: int | None = None) -> tuple[Image.Image | None, int, int]:
    try:
        with mss.MSS() as sct:
            vmon = sct.monitors[0]
            vx1, vy1 = int(vmon["left"]), int(vmon["top"])
            vx2, vy2 = vx1 + int(vmon["width"]), vy1 + int(vmon["height"])
            region: dict[str, int] | None = None
            if hwnd and _USER32 and _USER32.IsWindowVisible(hwnd) and not _USER32.IsIconic(hwnd):
                rect = wintypes.RECT()
                if _USER32.GetWindowRect(hwnd, ctypes.byref(rect)):
                    x1, y1 = max(vx1, int(rect.left)), max(vy1, int(rect.top))
                    x2, y2 = min(vx2, int(rect.right)), min(vy2, int(rect.bottom))
                    if x2 - x1 >= 220 and y2 - y1 >= 140:
                        region = {"left": x1, "top": y1, "width": x2 - x1, "height": y2 - y1}
            if region is None:
                pt = wintypes.POINT()
                if _USER32:
                    _USER32.GetCursorPos(ctypes.byref(pt))
                mon = next((m for m in sct.monitors[1:] if m["left"] <= pt.x < m["left"] + m["width"] and m["top"] <= pt.y < m["top"] + m["height"]), sct.monitors[1] if len(sct.monitors) > 1 else vmon)
                region = {"left": int(mon["left"]), "top": int(mon["top"]), "width": int(mon["width"]), "height": int(mon["height"])}
            shot = sct.grab(region)
            return Image.frombytes("RGB", shot.size, shot.rgb), region["left"], region["top"]
    except Exception as exc:
        logger.debug("Capture window/monitor skipped: %s", exc)
        return None, 0, 0


async def _recognize_pil(img: Image.Image, lang_tag: str = "tr") -> list[Any]:
    from winsdk.windows.globalization import Language
    from winsdk.windows.graphics.imaging import BitmapDecoder
    from winsdk.windows.media.ocr import OcrEngine
    from winsdk.windows.storage.streams import DataWriter, InMemoryRandomAccessStream

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    stream = InMemoryRandomAccessStream()
    writer = DataWriter(stream)
    writer.write_bytes(buf.getvalue())
    await writer.store_async()
    await writer.flush_async()
    stream.seek(0)
    bmp = await (await BitmapDecoder.create_async(stream)).get_software_bitmap_async()
    eng = OcrEngine.try_create_from_language(Language(lang_tag)) or OcrEngine.try_create_from_user_profile_languages() or OcrEngine.try_create_from_language(Language("en-US"))
    if eng is None:
        return []
    return list((await eng.recognize_async(bmp)).lines)


def _score_phrase(q: str, cand: str) -> float:
    if not q or not cand:
        return 0.0
    if cand == q:
        return 1.0
    if q in cand:
        return 0.94
    return SequenceMatcher(None, q, cand).ratio()


def _extract_matches_from_lines(lines: list[Any], query: str, scale: float, origin_x: int, origin_y: int, min_score: float) -> list[dict[str, Any]]:
    q = _fold(query)
    q_words = q.split()
    if not q_words:
        return []
    hits: list[dict[str, Any]] = []
    for ln in lines:
        ws = list(getattr(ln, "words", []) or [])
        if not ws:
            continue
        clusters, cur = [], [ws[0]]
        for w in ws[1:]:
            prev = cur[-1]
            if w.bounding_rect.x - (prev.bounding_rect.x + prev.bounding_rect.width) > 32.0 * scale:
                clusters.append(cur)
                cur = [w]
            else:
                cur.append(w)
        clusters.append(cur)
        for cl in clusters:
            n = len(cl)
            wins = {n, len(q_words), max(1, len(q_words) - 1), min(n, len(q_words) + 1)}
            for win in wins:
                if win <= 0 or win > n:
                    continue
                for i in range(n - win + 1):
                    sub = cl[i : i + win]
                    raw_txt = " ".join(w.text for w in sub)
                    sc = _score_phrase(q, _fold(raw_txt))
                    if sc >= min_score:
                        x1 = min(w.bounding_rect.x for w in sub) / scale
                        y1 = min(w.bounding_rect.y for w in sub) / scale
                        x2 = max(w.bounding_rect.x + w.bounding_rect.width for w in sub) / scale
                        y2 = max(w.bounding_rect.y + w.bounding_rect.height for w in sub) / scale
                        rx, ry = origin_x + int(x1), origin_y + int(y1)
                        rw, rh = max(4, int(x2 - x1)), max(4, int(y2 - y1))
                        cx, cy = rx + rw // 2, ry + rh // 2
                        hits.append({"id": 0, "role": "OCRText", "name": raw_txt[:70], "value": "", "x": cx, "y": cy, "rect": (rx, ry, rw, rh), "monitor": _get_monitor_idx(cx, cy), "score": sc})
    return hits


async def _ocr_image_coro(img: Image.Image, query: str, origin_x: int, origin_y: int, min_score: float) -> list[dict[str, Any]]:
    ow, oh = img.size
    scale = 2.5 if ow <= 1280 else (1.8 if ow <= 1920 else 1.2)
    sz = (max(1, int(ow * scale)), max(1, int(oh * scale)))
    gray = ImageOps.autocontrast(img.convert("L")).resize(sz, Image.Resampling.LANCZOS)
    hits = _extract_matches_from_lines(await _recognize_pil(gray, "tr"), query, scale, origin_x, origin_y, min_score)
    if not hits or max(h["score"] for h in hits) < 0.82:
        rgba = img.convert("RGBA").resize(sz, Image.Resampling.LANCZOS)
        hits.extend(_extract_matches_from_lines(await _recognize_pil(rgba, "en-US"), query, scale, origin_x, origin_y, min_score))
    if not hits:
        return []
    best_sc = max(h["score"] for h in hits)
    norm_h = [h for h in hits if h["rect"][3] < 32 and h["score"] >= best_sc - 0.06]
    pool = norm_h or [h for h in hits if h["score"] >= best_sc - 0.04]
    pool.sort(key=lambda h: (h["x"], -h["score"]))
    return pool


def ocr_image_matches(img: Image.Image, query: str, origin_x: int = 0, origin_y: int = 0, min_score: float = 0.68) -> list[dict[str, Any]]:
    try:
        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
            return pool.submit(lambda: asyncio.run(_ocr_image_coro(img, query, origin_x, origin_y, min_score))).result(timeout=2.5)
    except Exception as exc:
        logger.debug("OCR matching skipped: %s", exc)
        return []


def find_text_on_screen_ocr(query: str, hwnd: int | None = None, min_score: float = 0.68) -> dict[str, Any] | None:
    if not query.strip():
        return None
    img, ox, oy = capture_window_or_monitor(hwnd)
    if img is None:
        return None
    masked = _mask_own_windows(img, ox, oy)
    matches = ocr_image_matches(masked, query, origin_x=ox, origin_y=oy, min_score=min_score)
    return matches[0] if matches else None
