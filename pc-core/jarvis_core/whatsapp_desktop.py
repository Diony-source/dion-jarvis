"""Native Windows WhatsApp Desktop messenger with left-sidebar OCR selection & header verification."""

from __future__ import annotations

import logging
import re
import time
from typing import Any

from jarvis_core.app_launcher import launch_installed_app
from jarvis_core.input_driver import send_vk_chord, type_unicode_text
from jarvis_core.screen_actor import perform_screen_action
from jarvis_core.screen_ocr import capture_window_or_monitor, ocr_image_matches
from jarvis_core.ui_inspector import find_best_ui_element_by_text
from jarvis_core.win_automation import _bring_to_front, list_open_windows

logger = logging.getLogger("jarvis.whatsapp")

_TR_FOLD = str.maketrans("çğıöşüâîûÇĞİÖŞÜÂÎÛ", "cgiosuaiucgiosuaiu")
_OPEN_CUES = ("acik", "aktif", "active", "current", "bu sohbet", "buraya")
_SELF_CUES = ("kendim", "kendime", "bana", "siz", "notum")
_IGNORE_LABELS = {"sohbetler", "kisiler", "sonuc bulunamadi", "mesajlar"}


def _fold(text: str) -> str:
    return re.sub(r"[^a-z0-9\s]", " ", (text or "").strip().translate(_TR_FOLD).replace("\u0307", "").lower()).strip()


def _dedupe(items: list[str]) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for item in items:
        clean = item.strip()
        key = _fold(clean)
        if clean and key and key not in seen:
            seen.add(key)
            out.append(clean)
    return out


def _build_contact_queries(rec: str, is_self: bool) -> tuple[list[str], list[str]]:
    if is_self:
        return ["(Siz)", "Siz"], ["(Siz)", "Siz"]
    words = [w for w in rec.split() if w]
    search_candidates = [rec]
    if len(words) >= 3:
        search_candidates.append(" ".join(words[:2]))
    if len(words) >= 2 and len(words[0]) >= 3:
        search_candidates.append(words[0])
    verify_candidates = list(search_candidates)
    verify_filtered = [v for v in _dedupe(verify_candidates) if len(_fold(v)) >= 3]
    return _dedupe(search_candidates), (verify_filtered or _dedupe(search_candidates))


def _chat_list_top_y(img: Any, sb_x2: int) -> int:
    """Compute top Y coordinate strictly below WhatsApp search box and filter chips."""
    chip_band = img.crop((0, min(img.height - 10, 45), sb_x2, min(img.height, 250)))
    for chip in ("Okunmamış", "Tümü"):
        matches = ocr_image_matches(chip_band, chip, origin_x=0, origin_y=45, min_score=0.65)
        if matches:
            return min(img.height - 30, max(195, int(matches[0]["y"]) + 42))
    return min(img.height - 30, 195)


def _find_whatsapp_window(wait_sec: float = 3.5) -> dict[str, Any] | None:
    deadline = time.monotonic() + wait_sec
    while time.monotonic() < deadline:
        for w in list_open_windows():
            if "whatsapp" in w.get("title", "").lower() or "whatsapp" in w.get("process", "").lower():
                return w
        time.sleep(0.4)
    return None


def _click_message_input(hwnd: int, rect: tuple[int, int, int, int]) -> None:
    rl, rt, rw, rh = rect
    el = find_best_ui_element_by_text("Bir mesaj yazın", hwnd=hwnd, min_score=0.65, use_ocr=False)
    if el:
        perform_screen_action("click", int(el["x"]), int(el["y"]), context_text="WhatsApp mesaj girişi")
    else:
        perform_screen_action("click", int(rl + rw * 0.62), int(rt + rh - 48), context_text="WhatsApp mesaj girişi")
    time.sleep(0.18)


def _verify_chat_header(hwnd: int, verify_terms: list[str]) -> bool:
    img2, ox2, oy2 = capture_window_or_monitor(hwnd)
    if img2 is None:
        return True
    hx1 = max(140, int(img2.width * 0.34))
    hx2 = max(hx1 + 80, int(img2.width * 0.82))
    hy1 = min(max(0, img2.height - 20), 24)
    hy2 = min(img2.height, 130)
    if hx2 <= hx1 or hy2 <= hy1:
        return False
    header_crop = img2.crop((hx1, hy1, hx2, hy2))
    return any(ocr_image_matches(header_crop, vt, origin_x=ox2 + hx1, origin_y=oy2 + hy1, min_score=0.56) for vt in verify_terms)


def _find_sidebar_hit(hwnd: int, verify_terms: list[str]) -> dict[str, Any] | None:
    img, ox, oy = capture_window_or_monitor(hwnd)
    if img is None:
        return None
    sb_x2 = max(160, int(img.width * 0.42))
    sb_y1 = _chat_list_top_y(img, sb_x2)
    sidebar_crop = img.crop((0, sb_y1, sb_x2, img.height))
    for vt in verify_terms:
        hits = ocr_image_matches(sidebar_crop, vt, origin_x=ox, origin_y=oy + sb_y1, min_score=0.58)
        filtered = [h for h in hits if _fold(str(h.get("name", ""))) not in _IGNORE_LABELS]
        if filtered:
            return filtered[0]
    return None


def send_whatsapp_desktop_message(recipient: str, message: str) -> tuple[bool, str]:
    msg = message.strip()
    if not msg:
        return False, "WhatsApp için gönderilecek mesaj metni boş."

    launch_installed_app("WhatsApp")
    win = _find_whatsapp_window(wait_sec=3.5)
    if not win:
        return False, "WhatsApp masaüstü penceresi açılamadı."

    hwnd = int(win["hwnd"])
    _bring_to_front(hwnd)
    time.sleep(0.35)
    rl, rt, rw, rh = win["rect"]
    rec = recipient.strip()
    folded_rec = _fold(rec)

    if (not folded_rec) or any(cue in folded_rec for cue in _OPEN_CUES):
        _click_message_input(hwnd, (rl, rt, rw, rh))
        type_unicode_text(msg, press_enter=True)
        return True, f"WhatsApp'ta açık sohbete '{msg}' yazıldı."

    is_self = any(cue in folded_rec for cue in _SELF_CUES)
    search_terms, verify_terms = _build_contact_queries(rec, is_self)

    hit = None
    for q_search in search_terms:
        send_vk_chord([0x1B])
        time.sleep(0.08)
        send_vk_chord([0x11, 0x46])
        time.sleep(0.28)
        send_vk_chord([0x11, 0x41])
        send_vk_chord([0x08])
        type_unicode_text(q_search, press_enter=False)
        time.sleep(0.65)
        hit = _find_sidebar_hit(hwnd, verify_terms)
        if hit:
            break

    if not hit:
        send_vk_chord([0x1B])
        return False, f"WhatsApp sol listesinde '{rec or '(Siz)'}' sohbeti bulunamadı."

    perform_screen_action("click", int(hit["x"]), int(hit["y"]), context_text=f"WhatsApp {rec}")
    time.sleep(0.50)

    if not _verify_chat_header(hwnd, verify_terms):
        send_vk_chord([0x28])
        time.sleep(0.12)
        send_vk_chord([0x0D])
        time.sleep(0.48)
        if not _verify_chat_header(hwnd, verify_terms):
            return False, f"WhatsApp'ta '{rec or '(Siz)'}' sohbet başlığı doğrulanamadığı için mesaj gönderilmedi."

    _click_message_input(hwnd, (rl, rt, rw, rh))
    type_unicode_text(msg, press_enter=True)
    target_lbl = "kendin (Siz)" if is_self else rec
    return True, f"WhatsApp'ta '{target_lbl}' sohbetine '{msg}' mesajı gönderildi."
