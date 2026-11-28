"""Automatic IP geolocation and Open-Meteo Turkish weather lookup."""

from __future__ import annotations

import logging
import re
import threading
import time
import urllib.parse
from dataclasses import dataclass

import httpx

logger = logging.getLogger("jarvis.location")

_CACHE_LOCK = threading.Lock()
_CACHED_LOC: tuple[float, "UserLocation"] | None = None
_LOC_TTL_SEC = 1800.0

_TR_FOLD = str.maketrans("çğıöşüâîûÇĞİÖŞÜÂÎÛ", "cgiosuaiucgiosuaiu")
_PROVINCE_MAP = {
    "kirklareli": "Kırklareli",
    "istanbul": "İstanbul",
    "izmir": "İzmir",
    "ankara": "Ankara",
    "canakkale": "Çanakkale",
    "eskisehir": "Eskişehir",
    "tekirdag": "Tekirdağ",
    "edirne": "Edirne",
    "mugla": "Muğla",
    "diyarbakir": "Diyarbakır",
    "sanliurfa": "Şanlıurfa",
    "agri": "Ağrı",
    "igdir": "Iğdır",
    "bursa": "Bursa",
    "antalya": "Antalya",
    "adana": "Adana",
    "konya": "Konya",
    "trabzon": "Trabzon",
    "samsun": "Samsun",
    "kocaeli": "Kocaeli",
    "sakarya": "Sakarya",
}
_NON_CITY_WORDS = {"burada", "suanda", "suan", "bugun", "yarin", "disarida", "disarda", "orada", "turkiye", "havada", "simdi"}
_WMO_TR = {
    0: "açık",
    1: "çoğunlukla açık",
    2: "parçalı bulutlu",
    3: "bulutlu",
    45: "sisli",
    48: "kırağılı sisli",
    51: "hafif çisenti",
    53: "çisenti",
    55: "yoğun çisenti",
    61: "hafif yağmurlu",
    63: "yağmurlu",
    65: "şiddetli yağmurlu",
    71: "hafif kar yağışlı",
    73: "kar yağışlı",
    75: "yoğun kar yağışlı",
    80: "hafif sağanak yağışlı",
    81: "sağanak yağışlı",
    82: "şiddetli sağanak yağışlı",
    95: "gök gürültülü fırtınalı",
    96: "dolulu fırtınalı",
    99: "şiddetli fırtınalı",
}


@dataclass(frozen=True)
class UserLocation:
    city: str
    region: str
    country: str
    lat: float
    lon: float


def normalize_tr_place(name: str) -> str:
    clean = re.sub(r"\s+", " ", str(name or "").strip())
    if not clean:
        return ""
    folded = clean.translate(_TR_FOLD).lower()
    return _PROVINCE_MAP.get(folded, clean)


def _fetch_geo_candidate(client: httpx.Client) -> UserLocation | None:
    try:
        r = client.get("https://ipwho.is/", timeout=2.8)
        if r.status_code == 200:
            d = r.json()
            if d.get("success", True) and d.get("latitude") is not None:
                city = normalize_tr_place(str(d.get("city") or d.get("region") or ""))
                return UserLocation(city, normalize_tr_place(str(d.get("region") or "")), str(d.get("country") or ""), float(d["latitude"]), float(d["longitude"]))
    except Exception as exc:
        logger.debug("ipwho.is skipped: %s", exc)
    try:
        r = client.get("http://ip-api.com/json/?fields=status,country,regionName,city,lat,lon&lang=tr", timeout=2.8)
        if r.status_code == 200:
            d = r.json()
            if d.get("status") == "success":
                city = normalize_tr_place(str(d.get("city") or d.get("regionName") or ""))
                return UserLocation(city, normalize_tr_place(str(d.get("regionName") or "")), str(d.get("country") or ""), float(d["lat"]), float(d["lon"]))
    except Exception as exc:
        logger.debug("ip-api skipped: %s", exc)
    try:
        r = client.get("https://ipinfo.io/json", timeout=2.8)
        if r.status_code == 200:
            d = r.json()
            loc_parts = str(d.get("loc") or "").split(",")
            if len(loc_parts) == 2:
                city = normalize_tr_place(str(d.get("city") or d.get("region") or ""))
                return UserLocation(city, normalize_tr_place(str(d.get("region") or "")), str(d.get("country") or ""), float(loc_parts[0]), float(loc_parts[1]))
    except Exception as exc:
        logger.debug("ipinfo.io skipped: %s", exc)
    return None


def detect_user_location(force: bool = False) -> UserLocation | None:
    global _CACHED_LOC
    now = time.monotonic()
    with _CACHE_LOCK:
        if not force and _CACHED_LOC and (now - _CACHED_LOC[0]) < _LOC_TTL_SEC:
            return _CACHED_LOC[1]
    with httpx.Client(headers={"User-Agent": "DionJarvis/0.16"}) as client:
        loc = _fetch_geo_candidate(client)
    if loc:
        with _CACHE_LOCK:
            _CACHED_LOC = (now, loc)
    return loc


def extract_explicit_city_from_transcript(user_transcript: str) -> str:
    folded = (user_transcript or "").translate(_TR_FOLD).lower()
    for key, proper in _PROVINCE_MAP.items():
        if re.search(rf"\b{re.escape(key)}(?:'?(?:da|de|ta|te|in|un|daki|deki))?\b", folded):
            return proper
    m = re.search(r"\b([a-zçğıöşü]{3,20})'?(?:da|de|ta|te|daki|deki|icin)\s+(?:hava|sicaklik|derece)\b", folded)
    if m and m.group(1) not in _NON_CITY_WORDS:
        return normalize_tr_place(m.group(1).capitalize())
    return ""


def _geocode_city(city: str) -> tuple[str, float, float] | None:
    try:
        r = httpx.get(
            "https://geocoding-api.open-meteo.com/v1/search",
            params={"name": city, "count": 1, "language": "tr"},
            timeout=3.0,
        )
        if r.status_code == 200:
            res = (r.json().get("results") or [])
            if res:
                item = res[0]
                return normalize_tr_place(str(item.get("name") or city)), float(item["latitude"]), float(item["longitude"])
    except Exception as exc:
        logger.debug("Open-Meteo geocode skipped: %s", exc)
    return None


def get_weather_report(user_transcript: str = "") -> str:
    explicit_city = extract_explicit_city_from_transcript(user_transcript)
    place_name, lat, lon = explicit_city, None, None
    if explicit_city:
        geo = _geocode_city(explicit_city)
        if geo:
            place_name, lat, lon = geo
    else:
        loc = detect_user_location()
        if loc:
            place_name, lat, lon = loc.city or loc.region, loc.lat, loc.lon

    if lat is not None and lon is not None:
        try:
            r = httpx.get(
                "https://api.open-meteo.com/v1/forecast",
                params={"latitude": lat, "longitude": lon, "current": "temperature_2m,apparent_temperature,relative_humidity_2m,weather_code,wind_speed_10m", "timezone": "auto"},
                timeout=3.5,
            )
            if r.status_code == 200:
                cur = r.json().get("current") or {}
                temp = cur.get("temperature_2m")
                feels = cur.get("apparent_temperature")
                code = int(cur.get("weather_code", 0) or 0)
                wind = cur.get("wind_speed_10m")
                desc = _WMO_TR.get(code, "değişken")
                wind_part = f", rüzgar {int(round(float(wind)))} km/s" if wind is not None else ""
                label = place_name or "Bulunduğun konum"
                return f"{label} için şu an hava {temp}°C (hissedilen {feels}°C), {desc}{wind_part}."
        except Exception as exc:
            logger.debug("Open-Meteo forecast skipped: %s", exc)

    if place_name:
        try:
            wt = httpx.get(f"https://wttr.in/{urllib.parse.quote(place_name)}?format=j1&lang=tr", headers={"User-Agent": "curl/8.0"}, timeout=4.0)
            if wt.status_code == 200:
                cur = (wt.json().get("current_condition") or [{}])[0]
                desc = (cur.get("lang_tr") or cur.get("weatherDesc") or [{}])[0].get("value", "")
                return f"{place_name} hava durumu: {cur.get('temp_C', '?')}°C (hissedilen {cur.get('FeelsLikeC', '?')}°C), {desc}."
        except Exception as exc:
            logger.debug("wttr fallback skipped: %s", exc)
    return "Anlık hava durumu servisine şu an ulaşılamadı."
