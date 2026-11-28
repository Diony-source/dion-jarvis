"""Live real-location weather and Turkish web/news/Wikipedia lookup."""

from __future__ import annotations

import logging
import urllib.parse
import xml.etree.ElementTree as ET

import httpx

from jarvis_core.location_service import get_weather_report

logger = logging.getLogger("jarvis.weblookup")
_HEADERS = {"User-Agent": "DionJarvis/0.16 (https://github.com/Diony-source/dion-jarvis)"}


def live_web_lookup(query: str, user_transcript: str = "") -> str:
    q = query.strip()
    combined = f"{q} {user_transcript}".translate(str.maketrans("çğıöşüÇĞİÖŞÜ", "cgiosuCGIOSU")).lower()
    if any(k in combined for k in ("hava", "derece", "sicaklik", "yagmur", "kar", "ruzgar")):
        return get_weather_report(user_transcript or q)

    snippets: list[str] = []
    try:
        rss = httpx.get(
            f"https://news.google.com/rss/search?q={urllib.parse.quote(q)}&hl=tr&gl=TR&ceid=TR:tr",
            headers=_HEADERS,
            timeout=4.5,
        )
        if rss.status_code == 200:
            root = ET.fromstring(rss.text)
            for item in root.findall(".//item/title")[:3]:
                if item.text:
                    snippets.append(item.text.strip())
    except Exception as exc:
        logger.debug("Google News RSS skipped: %s", exc)

    try:
        wiki_resp = httpx.get(
            "https://tr.wikipedia.org/w/api.php",
            params={"action": "opensearch", "search": q, "limit": 2, "namespace": 0, "format": "json"},
            headers=_HEADERS,
            timeout=3.5,
        )
        if wiki_resp.status_code == 200:
            wiki = wiki_resp.json()
            if isinstance(wiki, list) and len(wiki) >= 3 and wiki[1]:
                snippets.append(f"Wikipedia: {wiki[1][0]}")
    except Exception as exc:
        logger.debug("Wikipedia lookup skipped: %s", exc)

    return " | ".join(snippets) if snippets else f"'{q}' için canlı web özeti alınamadı."
