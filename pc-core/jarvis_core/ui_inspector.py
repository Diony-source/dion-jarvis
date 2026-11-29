"""In-process Windows UIAutomation tree inspector, fast tab scanner & monitor locator."""

from __future__ import annotations

import logging
import time
from typing import Any

import mss
import uiautomation as auto

logger = logging.getLogger("jarvis.ui_inspector")

_INTERACTIVE_TYPES = {
    "ButtonControl": "Button",
    "ListItemControl": "ListItem",
    "TreeItemControl": "TreeItem",
    "TabItemControl": "Tab",
    "EditControl": "Input",
    "SliderControl": "Slider",
    "ComboBoxControl": "ComboBox",
    "MenuItemControl": "MenuItem",
    "CheckBoxControl": "CheckBox",
    "RadioButtonControl": "Radio",
    "HyperlinkControl": "Link",
}
_SECONDARY_TYPES = {"TextControl": "Text", "CustomControl": "Item", "ImageControl": "Icon"}
_BROWSER_TITLE_KEYS = ("brave", "chrome", "edge", "firefox", "opera", "vivaldi", "youtube")


def get_monitor_index_for_point(x: int, y: int) -> int:
    try:
        with mss.MSS() as sct:
            for idx, mon in enumerate(sct.monitors[1:], start=1):
                if mon["left"] <= x < mon["left"] + mon["width"] and mon["top"] <= y < mon["top"] + mon["height"]:
                    return idx
    except Exception as exc:
        logger.debug("Monitor index lookup skipped: %s", exc)
    return 1


def _read_control_value(ctrl: Any) -> str:
    try:
        vp = ctrl.GetPattern(auto.PatternId.ValuePattern)
        if vp:
            return str(vp.Value or "").strip()[:40]
    except Exception as exc:
        logger.debug("ValuePattern read skipped: %s", exc)
    try:
        rv = ctrl.GetPattern(auto.PatternId.RangeValuePattern)
        if rv and rv.Maximum > rv.Minimum:
            pct = int(round((rv.Value - rv.Minimum) * 100.0 / (rv.Maximum - rv.Minimum)))
            return f"{pct}% ({int(rv.Value)}/{int(rv.Maximum)})"
    except Exception as exc:
        logger.debug("RangeValuePattern read skipped: %s", exc)
    return ""


def inspect_window_elements(
    hwnd: int | None = None,
    max_items: int = 45,
    time_budget: float = 0.35,
) -> list[dict[str, Any]]:
    """Inspects interactive UI controls in the target (or foreground) window in <350ms."""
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
                if depth > 8:
                    continue
                ctype = getattr(ctrl, "ControlTypeName", "") or ""
                short_role = _INTERACTIVE_TYPES.get(ctype) or _SECONDARY_TYPES.get(ctype)
                name = str(getattr(ctrl, "Name", "") or "").strip()
                is_primary = ctype in _INTERACTIVE_TYPES

                if short_role and (is_primary or (name and depth >= 3)):
                    try:
                        rect = ctrl.BoundingRectangle
                        w, h = int(rect.width()), int(rect.height())
                        if 12 <= w <= 1900 and 10 <= h <= 700 and rect.right > 0 and rect.bottom > 0:
                            cx = int(rect.left + w // 2)
                            cy = int(rect.top + h // 2)
                            val = _read_control_value(ctrl) if is_primary else ""
                            label = name[:70]
                            if is_primary or label:
                                bucket = (cx // 14, cy // 14, label[:16].lower())
                                if bucket not in seen_buckets:
                                    seen_buckets.add(bucket)
                                    results.append({
                                        "id": len(results) + 1,
                                        "role": short_role,
                                        "name": label or short_role,
                                        "value": val,
                                        "x": cx,
                                        "y": cy,
                                        "rect": (int(rect.left), int(rect.top), w, h),
                                        "monitor": get_monitor_index_for_point(cx, cy),
                                    })
                    except Exception as exc:
                        logger.debug("Control rect skipped: %s", exc)

                if depth < 8 and time.monotonic() < deadline:
                    try:
                        children = ctrl.GetChildren()
                        for ch in children[:45]:
                            stack.append((ch, depth + 1))
                    except Exception as exc:
                        logger.debug("GetChildren skipped: %s", exc)
    except Exception as exc:
        logger.debug("UIAutomation inspect skipped: %s", exc)
    return results


def format_elements_for_prompt(elements: list[dict[str, Any]], limit: int = 35) -> str:
    if not elements:
        return "-"
    parts: list[str] = []
    for el in elements[:limit]:
        val = f" [{el['value']}]" if el.get("value") else ""
        parts.append(f"[{el['id']}] {el['role']} \"{el['name'][:42]}\"{val} (Ekran {el['monitor']})")
    return " | ".join(parts)


def list_browser_tabs_fast(time_budget: float = 0.25) -> list[str]:
    """Lists open browser TabItem titles in-process via UIA COM without spawning PowerShell."""
    tabs: list[str] = []
    seen: set[str] = set()
    deadline = time.monotonic() + max(0.08, time_budget)
    try:
        with auto.UIAutomationInitializerInThread():
            desktop = auto.GetRootControl()
            for win in desktop.GetChildren():
                if time.monotonic() >= deadline:
                    break
                wname = str(getattr(win, "Name", "") or "")
                low = wname.lower()
                if not any(k in low for k in _BROWSER_TITLE_KEYS):
                    continue
                queue: list[tuple[Any, int]] = [(win, 0)]
                while queue and len(tabs) < 25 and time.monotonic() < deadline:
                    node, depth = queue.pop(0)
                    ctype = getattr(node, "ControlTypeName", "") or ""
                    if ctype == "TabItemControl":
                        title = str(getattr(node, "Name", "") or "").strip()
                        if title and title not in seen:
                            seen.add(title)
                            tabs.append(title)
                        continue
                    if depth < 5:
                        try:
                            for ch in node.GetChildren()[:32]:
                                queue.append((ch, depth + 1))
                        except Exception as exc:
                            logger.debug("Tab child scan skipped: %s", exc)
    except Exception as exc:
        logger.debug("Fast browser tab scan skipped: %s", exc)
    return tabs
