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


def _fold(text: str) -> str:
    return re.sub(r"[^a-z0-9\s]", " ", (text or "").strip().translate(_TR_FOLD).replace("\u0307", "").lower()).strip()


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
    queries = ["(Siz)", "Siz"] if is_self else [rec]

    send_vk_chord([0x1B])
    time.sleep(0.08)
    send_vk_chord([0x11, 0x46])
    time.sleep(0.28)
    send_vk_chord([0x11, 0x41])
    send_vk_chord([0x08])
    type_unicode_text(queries[0], press_enter=False)
    time.sleep(0.65)

    img, ox, oy = capture_window_or_monitor(hwnd)
    if img is None:
        return False, "WhatsApp penceresi görüntüsü alınamadı."

    sb_x1, sb_y1 = 0, min(img.height - 20, 95)
    sb_x2, sb_y2 = max(140, int(img.width * 0.42)), img.height
    sidebar_crop = img.crop((sb_x1, sb_y1, sb_x2, sb_y2))

    hit = None
    for q in queries:
        hits = ocr_image_matches(sidebar_crop, q, origin_x=ox + sb_x1, origin_y=oy + sb_y1, min_score=0.60)
        if hits:
            hit = hits[0]
            break
    if not hit:
        send_vk_chord([0x1B])
        return False, f"WhatsApp sol listesinde '{rec or '(Siz)'}' sohbeti bulunamadı."

    perform_screen_action("click", int(hit["x"]), int(hit["y"]), context_text=f"WhatsApp {rec}")
    time.sleep(0.45)

    img2, ox2, oy2 = capture_window_or_monitor(hwnd)
    if img2 is not None:
        hx1, hy2 = max(140, int(img2.width * 0.34)), min(img2.height, 135)
        header_crop = img2.crop((hx1, 0, img2.width, hy2))
        hdr_ok = any(ocr_image_matches(header_crop, q, origin_x=ox2 + hx1, origin_y=oy2, min_score=0.58) for q in queries)
        if not hdr_ok:
            return False, f"WhatsApp'ta '{rec or '(Siz)'}' sohbet başlığı doğrulanamadığı için mesaj gönderilmedi."

    _click_message_input(hwnd, (rl, rt, rw, rh))
    type_unicode_text(msg, press_enter=True)
    target_lbl = "kendin (Siz)" if is_self else rec
    return True, f"WhatsApp'ta '{target_lbl}' sohbetine '{msg}' mesajı gönderildi."
