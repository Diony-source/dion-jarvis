"""Live keyless weather (wttr.in) and Turkish web/news lookup."""

from __future__ import annotations

import logging
import re
import urllib.parse
import xml.etree.ElementTree as ET

import httpx

logger = logging.getLogger("jarvis.weblookup")


def _extract_city(query: str) -> str:
    m = re.search(r"(?i)\b(istanbul|ankara|izmir|bursa|antalya|adana|konya|eskisehir|gaziantep|mersin|trabzon|samsun)\b", query.translate(str.maketrans("çğıöşüÇĞİÖŞÜ", "cgiosuCGIOSU")))
    return m.group(1) if m else ""


def live_web_lookup(query: str) -> str:
    q = query.strip()
    low = q.translate(str.maketrans("çğıöşüÇĞİÖŞÜ", "cgiosuCGIOSU")).lower()
    if any(k in low for k in ("hava", "derece", "sicaklik", "yagmur")):
        city = _extract_city(q)
        url = f"https://wttr.in/{urllib.parse.quote(city)}?format=j1&lang=tr" if city else "https://wttr.in/?format=j1&lang=tr"
        try:
            resp = httpx.get(url, headers={"User-Agent": "curl/8.0"}, timeout=4.5)
            if resp.status_code == 200:
                data = resp.json()
                cur = (data.get("current_condition") or [{}])[0]
                area = ((data.get("nearest_area") or [{}])[0].get("areaName") or [{}])[0].get("value", city or "Bulunduğun konum")
                desc = (cur.get("lang_tr") or cur.get("weatherDesc") or [{}])[0].get("value", "")
                temp = cur.get("temp_C", "?")
                feels = cur.get("FeelsLikeC", "?")
                return f"{area} hava durumu: {temp}°C (hissedilen {feels}°C), {desc}."
        except Exception as exc:
            logger.debug("Weather lookup skipped: %s", exc)

    snippets: list[str] = []
    try:
        rss = httpx.get(
            f"https://news.google.com/rss/search?q={urllib.parse.quote(q)}&hl=tr&gl=TR&ceid=TR:tr",
            headers={"User-Agent": "Mozilla/5.0"},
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
        wiki = httpx.get(
            "https://tr.wikipedia.org/w/api.php",
            params={"action": "opensearch", "search": q, "limit": 2, "namespace": 0, "format": "json"},
            timeout=3.5,
        ).json()
        if isinstance(wiki, list) and len(wiki) >= 3 and wiki[1]:
            snippets.append(f"Wikipedia: {wiki[1][0]}")
    except Exception as exc:
        logger.debug("Wikipedia lookup skipped: %s", exc)

    return " | ".join(snippets) if snippets else f"'{q}' için canlı web özeti alınamadı."
