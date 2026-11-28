"""Browser tab discovery (Windows UIAutomation) and semantic tab switching/video control."""

from __future__ import annotations

import logging
import subprocess
import time

from jarvis_core.input_driver import send_vk_chord, type_unicode_text
from jarvis_core.screen_actor import get_active_window_title

logger = logging.getLogger("jarvis.tabs")
_BROWSERS = ("brave.exe", "chrome.exe", "msedge.exe", "opera.exe", "vivaldi.exe", "firefox.exe")


def list_open_browser_tabs() -> list[str]:
    ps_script = (
        "[Console]::OutputEncoding = [System.Text.Encoding]::UTF8; "
        "Add-Type -AssemblyName UIAutomationClient; Add-Type -AssemblyName UIAutomationTypes; "
        "$r=[System.Windows.Automation.AutomationElement]::RootElement; "
        "$wc=New-Object System.Windows.Automation.PropertyCondition([System.Windows.Automation.AutomationElement]::ControlTypeProperty,[System.Windows.Automation.ControlType]::Window); "
        "$tc=New-Object System.Windows.Automation.PropertyCondition([System.Windows.Automation.AutomationElement]::ControlTypeProperty,[System.Windows.Automation.ControlType]::TabItem); "
        "foreach($w in $r.FindAll([System.Windows.Automation.TreeScope]::Children,$wc)){ "
        "if($w.Current.Name -match 'Brave|Chrome|Edge|Opera|Firefox|YouTube'){ "
        "foreach($t in $w.FindAll([System.Windows.Automation.TreeScope]::Descendants,$tc)){ if($t.Current.Name){ Write-Output $t.Current.Name } } } }"
    )
    try:
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-Command", ps_script],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=1.8,
            check=False,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if proc.returncode == 0 and proc.stdout:
            return [line.strip() for line in proc.stdout.splitlines() if line.strip()][:25]
    except Exception as exc:
        logger.debug("UIAutomation tab scan skipped: %s", exc)
    return []


def control_browser_tab(tab_query: str, action: str = "switch", return_to_previous: bool = False) -> str:
    from jarvis_core.win_automation import _bring_to_front, _fold_tr, list_open_windows

    wins = list_open_windows()
    browser_wins = [w for w in wins if w["process"].lower() in _BROWSERS]
    if not browser_wins:
        return "Açık bir tarayıcı penceresi bulunamadı."

    prev_title = get_active_window_title()
    q_fold = _fold_tr(tab_query)
    target = next((w for w in browser_wins if q_fold and q_fold in _fold_tr(w["title"])), browser_wins[0])
    _bring_to_front(target["hwnd"])
    time.sleep(0.26)

    act = action.strip().lower()
    if act == "open_tab_search":
        send_vk_chord([0x11, 0x10, 0x41])
        time.sleep(0.40)
        return "Tarayıcı sekme arama listesi açıldı."

    if q_fold and q_fold not in _fold_tr(target["title"]):
        send_vk_chord([0x11, 0x10, 0x41])
        time.sleep(0.38)
        type_unicode_text(tab_query.strip(), press_enter=False)
        time.sleep(0.45)
        send_vk_chord([0x0D])
        time.sleep(0.42)

    if act in ("pause_video", "play_video", "toggle_video"):
        send_vk_chord([0x1B])
        time.sleep(0.08)
        send_vk_chord([0x4B])
    elif act == "mute_tab":
        send_vk_chord([0x4D])
    elif act == "close_tab":
        send_vk_chord([0x11, 0x57])

    active = get_active_window_title() or target["title"]
    if return_to_previous and prev_title and act in ("pause_video", "play_video", "mute_tab") and _fold_tr(prev_title) != _fold_tr(active):
        send_vk_chord([0x11, 0x10, 0x41])
        time.sleep(0.35)
        type_unicode_text(prev_title.split(" - ")[0][:28], press_enter=False)
        time.sleep(0.40)
        send_vk_chord([0x0D])

    if act in ("pause_video", "play_video", "toggle_video"):
        return f"'{active}' sekmesindeki video kontrol edildi."
    if act == "close_tab":
        return f"'{tab_query or active}' sekmesi kapatıldı."
    if act == "mute_tab":
        return f"'{active}' sekmesinin sesi değiştirildi."
    return f"'{active}' sekmesine geçildi."
