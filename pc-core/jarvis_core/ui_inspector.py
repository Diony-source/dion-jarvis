"""In-process Windows UIA inspector, rich states, fuzzy UI text matching & depth-10 tab scanner."""

from __future__ import annotations

import ctypes
import logging
import re
import time
from difflib import SequenceMatcher
from typing import Any

import mss
import uiautomation as auto

logger = logging.getLogger("jarvis.ui_inspector")

_INTERACTIVE_TYPES = {
    "ButtonControl": "Button", "ListItemControl": "ListItem", "TreeItemControl": "TreeItem",
    "TabItemControl": "Tab", "EditControl": "Input", "SliderControl": "Slider",
    "ComboBoxControl": "ComboBox", "MenuItemControl": "MenuItem", "CheckBoxControl": "CheckBox",
    "RadioButtonControl": "Radio", "HyperlinkControl": "Link",
}
_SECONDARY_TYPES = {"TextControl": "Text", "CustomControl": "Item", "ImageControl": "Icon"}
_BROWSER_TITLE_KEYS = ("brave", "chrome", "edge", "firefox", "opera", "vivaldi", "youtube")
_BROWSER_CLASSES = ("Chrome_WidgetWin_1", "MozillaWindowClass")
_NON_BROWSER_TITLES = ("spotify", "discord", "visual studio code", "antigravity", "slack", "obsidian")
_NOISY_CHROME = {"simge durumuna küçült", "ekranı kapla", "önceki boyut", "kapat", "sistem", "minimize", "maximize", "close"}
_TOGGLE_LABELS = {0: "Durum:Kapalı", 1: "Durum:Açık", 2: "Durum:Karışık/Özel"}
_EXPAND_LABELS = {0: "Klasör:Kapalı", 1: "Klasör:Açık"}
_TR_MAP = str.maketrans("çğıöşüâîûÇĞİÖŞÜÂÎÛ", "cgiosuaiucgiosuaiu")


def _fold_text(text: str) -> str:
    return re.sub(r"[^a-z0-9\s]", " ", text.strip().translate(_TR_MAP).lower()).strip()


def get_monitor_index_for_point(x: int, y: int) -> int:
    try:
        with mss.MSS() as sct:
            for idx, mon in enumerate(sct.monitors[1:], start=1):
                if mon["left"] <= x < mon["left"] + mon["width"] and mon["top"] <= y < mon["top"] + mon["height"]:
                    return idx
    except Exception as exc:
        logger.debug("Monitor index lookup skipped: %s", exc)
    return 1


def _read_control_state(ctrl: Any, name: str = "") -> str:
    parts: list[str] = []
    for pid, attr, labels in (
        (auto.PatternId.TogglePattern, "ToggleState", _TOGGLE_LABELS),
        (auto.PatternId.ExpandCollapsePattern, "ExpandCollapseState", _EXPAND_LABELS),
    ):
        try:
            pat = ctrl.GetPattern(pid)
            if pat is not None and int(getattr(pat, attr)) in labels:
                parts.append(labels[int(getattr(pat, attr))])
        except Exception as exc:
            logger.debug("Pattern %s skipped: %s", attr, exc)
    try:
        sp = ctrl.GetPattern(auto.PatternId.SelectionItemPattern)
        if sp and bool(sp.IsSelected):
            parts.append("Seçili")
    except Exception as exc:
        logger.debug("SelectionItemPattern skipped: %s", exc)
    try:
        vp = ctrl.GetPattern(auto.PatternId.ValuePattern)
        if vp and str(vp.Value or "").strip():
            parts.append(str(vp.Value).strip()[:35])
    except Exception as exc:
        logger.debug("ValuePattern skipped: %s", exc)
    try:
        rv = ctrl.GetPattern(auto.PatternId.RangeValuePattern)
        if rv and rv.Maximum > rv.Minimum:
            pct = int(round((rv.Value - rv.Minimum) * 100.0 / (rv.Maximum - rv.Minimum)))
            parts.append(f"{pct}% ({int(rv.Value)}/{int(rv.Maximum)})")
    except Exception as exc:
        logger.debug("RangeValuePattern skipped: %s", exc)
    for attr in ("HelpText", "ItemStatus"):
        try:
            hint = str(getattr(ctrl, attr, "") or "").strip()
            if hint and hint.lower() != name.strip().lower() and hint[:30] not in " | ".join(parts):
                parts.append(f"İpucu:{hint[:45]}")
        except Exception as exc:
            logger.debug("Attr %s skipped: %s", attr, exc)
    return " | ".join(parts)[:90]


def inspect_window_elements(
    hwnd: int | None = None, max_items: int = 75, time_budget: float = 0.42, include_chrome: bool = False, max_depth: int = 14,
) -> list[dict[str, Any]]:
    """Inspects interactive UI controls + rich states in the target (or foreground) window."""
    results: list[dict[str, Any]] = []
    seen_buckets: set[tuple[int, int, str]] = set()
    deadline = time.monotonic() + max(0.08, time_budget)
    try:
        with auto.UIAutomationInitializerInThread():
            root = auto.ControlFromHandle(hwnd) if hwnd else auto.GetForegroundControl()
            if not root:
                return []
            stack: list[tuple[Any, int]] = [(root, 0)]
            while stack and len(results) < max_items and time.monotonic() < deadline:
                ctrl, depth = stack.pop(0)
                if depth > max_depth:
                    continue
                ctype = getattr(ctrl, "ControlTypeName", "") or ""
                short_role = _INTERACTIVE_TYPES.get(ctype) or _SECONDARY_TYPES.get(ctype)
                name = str(getattr(ctrl, "Name", "") or "").strip()
                is_primary = ctype in _INTERACTIVE_TYPES
                if short_role and (is_primary or (name and depth >= 3)) and (include_chrome or name.lower() not in _NOISY_CHROME):
                    try:
                        rect = ctrl.BoundingRectangle
                        w, h = int(rect.width()), int(rect.height())
                        if 12 <= w <= 1900 and 10 <= h <= 700 and rect.right > 0 and rect.bottom > 0:
                            cx, cy = int(rect.left + w // 2), int(rect.top + h // 2)
                            val = _read_control_state(ctrl, name) if is_primary else ""
                            label = name[:70]
                            if is_primary or label:
                                bucket = (cx // 14, cy // 14, label[:16].lower())
                                if bucket not in seen_buckets:
                                    seen_buckets.add(bucket)
                                    results.append({
                                        "id": len(results) + 1, "role": short_role, "name": label or short_role,
                                        "value": val, "x": cx, "y": cy,
                                        "rect": (int(rect.left), int(rect.top), w, h),
                                        "monitor": get_monitor_index_for_point(cx, cy),
                                    })
                    except Exception as exc:
                        logger.debug("Control rect skipped: %s", exc)
                if depth < max_depth and time.monotonic() < deadline:
                    try:
                        for ch in ctrl.GetChildren()[:45]:
                            stack.append((ch, depth + 1))
                    except Exception as exc:
                        logger.debug("GetChildren skipped: %s", exc)
    except Exception as exc:
        logger.debug("UIAutomation inspect skipped: %s", exc)
    return results


def score_ui_text_match(query: str, candidate_name: str) -> float:
    q = _fold_text(query)
    c = _fold_text(candidate_name)
    if not q or not c:
        return 0.0
    if q == c:
        return 1.0
    if q in c:
        return 0.92
    q_words = q.split()
    c_words = c.split()
    best = SequenceMatcher(None, q, c).ratio()
    if c_words and q_words:
        win = len(q_words)
        for i in range(max(1, len(c_words) - win + 1)):
            sub = " ".join(c_words[i : i + win])
            best = max(best, SequenceMatcher(None, q, sub).ratio())
        best = max(best, SequenceMatcher(None, q.replace(" ", ""), c[: len(q) + 6].replace(" ", "")).ratio())
    return best


def find_best_ui_element_by_text(
    query: str, hwnd: int | None = None, elements: list[dict[str, Any]] | None = None, min_score: float = 0.62, use_ocr: bool = True,
) -> dict[str, Any] | None:
    pool = elements if elements is not None else inspect_window_elements(hwnd=hwnd, max_items=240, time_budget=0.45, max_depth=16)
    scored = [(score_ui_text_match(query, str(el.get("name") or "")), el) for el in pool if el.get("name") and el.get("name") != el.get("role")]
    scored = [(sc, el) for sc, el in scored if sc >= min_score]
    best_score, best_el = (0.0, None)
    if scored:
        max_sc = max(sc for sc, _ in scored)
        top = [(sc, el) for sc, el in scored if sc >= max_sc - 0.04]
        top.sort(key=lambda pair: (int(pair[1]["x"]), -pair[0]))
        best_score, best_el = top[0]
    if use_ocr and (best_el is None or best_score < 0.80):
        from jarvis_core.screen_ocr import find_text_on_screen_ocr

        ocr_hit = find_text_on_screen_ocr(query, hwnd=hwnd, min_score=max(0.66, min_score))
        if ocr_hit and (best_el is None or float(ocr_hit.get("score", 0.0)) > best_score):
            return ocr_hit
    return best_el


def inspect_hovered_tooltip(x: int, y: int) -> str:
    user32 = getattr(ctypes, "windll", None) and ctypes.windll.user32
    if user32:
        user32.SetCursorPos(int(x), int(y))
    time.sleep(0.42)
    notes: list[str] = []
    try:
        with auto.UIAutomationInitializerInThread():
            ctrl = auto.ControlFromPoint(int(x), int(y))
            if ctrl:
                cname = str(getattr(ctrl, "Name", "") or "").strip()
                cstate = _read_control_state(ctrl, cname)
                notes.append(f"Öğe: '{cname[:60]}'" + (f" [{cstate}]" if cstate else ""))
            for ch in auto.GetRootControl().GetChildren()[:25]:
                if getattr(ch, "ControlTypeName", "") == "ToolTipControl":
                    tname = str(getattr(ch, "Name", "") or "").strip()
                    if tname:
                        notes.append(f"Tooltip: '{tname[:70]}'")
    except Exception as exc:
        logger.debug("Tooltip probe skipped: %s", exc)
    return " | ".join(notes) or "İpucu veya durum metni okunamadı."


def format_elements_for_prompt(elements: list[dict[str, Any]], limit: int = 50) -> str:
    if not elements:
        return "-"
    parts: list[str] = []
    for el in elements[:limit]:
        val = f" [{el['value']}]" if el.get("value") else ""
        parts.append(f"[{el['id']}] {el['role']} \"{el['name'][:42]}\"{val} (Ekran {el['monitor']})")
    return " | ".join(parts)


def list_browser_tabs_fast(time_budget: float = 0.45) -> list[str]:
    tabs: list[str] = []
    seen: set[str] = set()
    deadline = time.monotonic() + max(0.10, time_budget)
    try:
        with auto.UIAutomationInitializerInThread():
            for win in auto.GetRootControl().GetChildren():
                if time.monotonic() >= deadline:
                    break
                wname, cname = str(getattr(win, "Name", "") or ""), str(getattr(win, "ClassName", "") or "")
                low = wname.lower()
                if any(skip in low for skip in _NON_BROWSER_TITLES):
                    continue
                if cname not in _BROWSER_CLASSES and not any(k in low for k in _BROWSER_TITLE_KEYS):
                    continue
                queue: list[tuple[Any, int]] = [(win, 0)]
                while queue and len(tabs) < 28 and time.monotonic() < deadline:
                    node, depth = queue.pop(0)
                    if getattr(node, "ControlTypeName", "") == "TabItemControl":
                        title = str(getattr(node, "Name", "") or "").strip()
                        if title and title not in seen:
                            seen.add(title)
                            tabs.append(title)
                        continue
                    if depth < 10:
                        try:
                            for ch in node.GetChildren()[:45]:
                                queue.append((ch, depth + 1))
                        except Exception as exc:
                            logger.debug("Tab child scan skipped: %s", exc)
    except Exception as exc:
        logger.debug("Fast browser tab scan skipped: %s", exc)
    return tabs
