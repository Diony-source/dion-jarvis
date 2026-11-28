"""Domain expert personas and real-time environmental context builder."""

from __future__ import annotations

import datetime
import re
from typing import Any

from jarvis_core.location_service import detect_user_location

_TR_FOLD = str.maketrans("çğıöşüâîûÇĞİÖŞÜÂÎÛ", "cgiosuaiucgiosuaiu")

_PERSONAS: tuple[tuple[str, tuple[str, ...], str], ...] = (
    (
        "art_master",
        ("cizim", "resim", "eskiz", "perspektif", "anatomi", "golge", "isik", "kompozisyon", "renk teorisi", "karakalem", "boya", "firca", "krita", "photoshop", "illustrator", "blender", "ciz"),
        "Uzmanlık Lensi (Usta Ressam & Sanat Yönetmeni): Form, oran, ışık-gölge değerleri, kenar kontrolü ve pratik uygulanabilir adım önerileriyle konuş.",
    ),
    (
        "music_master",
        ("akor", "melodi", "ritim", "bpm", "gam", "armoni", "gitar", "piyano", "beste", "mikser", "mix", "mastering", "produksiyon", "enstruman", "nota", "solfej", "frekans", "bas"),
        "Uzmanlık Lensi (Virtüöz Müzisyen & Prodüktör): Armoni, ritim, ton/gam, düzenleme ve kulak pratiği perspektifinden net, ilham verici yönlendir.",
    ),
    (
        "code_architect",
        ("kod", "yazilim", "algoritma", "mimari", "python", "kotlin", "javascript", "hata", "bug", "veritabani", "sql", "api", "git", "fonksiyon", "test"),
        "Uzmanlık Lensi (Baş Yazılım Mimarı): Kök neden, temiz veri yapısı, zaman karmaşıklığı ve uygulanabilir net çözümle yanıt ver.",
    ),
    (
        "science_sage",
        ("matematik", "fizik", "kimya", "uzay", "evren", "kuantum", "denklem", "felsefe", "tarih", "biyoloji", "geometri", "mantik"),
        "Uzmanlık Lensi (Bilim & Mantık Uzmanı): Doğrulanmış bilimsel/matematiksel gerçeklere sadık kal; yanlış önermeleri nazikçe ama net biçimde düzelt.",
    ),
    (
        "gaming_tactician",
        ("oyun", "fps", "ekran karti", "gpu", "strateji", "build", "mekanik", "refleks", "monitor", "ping"),
        "Uzmanlık Lensi (Oyun & Donanım Uzmanı): Mekanik, performans darboğazı ve pratik optimizasyon odaklı net tavsiye ver.",
    ),
)


def detect_domain(text: str, active_win: str = "") -> str:
    folded = f"{text} {active_win}".translate(_TR_FOLD).lower()
    for name, keywords, _ in _PERSONAS:
        if any(re.search(rf"\b{re.escape(kw)}", folded) for kw in keywords):
            return name
    return "general"


def select_expert_lens(text: str, active_win: str = "") -> str:
    domain = detect_domain(text, active_win)
    for name, _, instruction in _PERSONAS:
        if name == domain:
            return instruction
    return ""


def _daypart_tr(hour: int) -> str:
    if 5 <= hour < 12:
        return "sabah"
    if 12 <= hour < 17:
        return "öğleden sonra"
    if 17 <= hour < 22:
        return "akşam"
    return "gece"


def build_situational_line(active_win: str = "", open_wins: list[dict[str, Any]] | None = None) -> str:
    now = datetime.datetime.now()
    loc = detect_user_location()
    loc_str = f"{loc.city}/{loc.region}" if loc and loc.city else "otomatik konum bekleniyor"
    procs = []
    for w in (open_wins or [])[:6]:
        p = str(w.get("process", "")).removesuffix(".exe")
        if p and p not in procs:
            procs.append(p)
    apps_part = f" | Açık uygulamalar: {', '.join(procs[:5])}" if procs else ""
    fg_part = f" | Odak: {active_win[:45]}" if active_win else ""
    return f"Ortam Bağlamı: Tarih/Saat {now.strftime('%d.%m.%Y %H:%M')} ({_daypart_tr(now.hour)}) | Konum: {loc_str}{fg_part}{apps_part}"


def build_expert_prompt_addon(text: str, active_win: str = "") -> str:
    parts = [build_situational_line(active_win=active_win)]
    lens = select_expert_lens(text, active_win)
    if lens:
        parts.append(lens)
    parts.append("Nesnel gerçek kuralı: Kullanıcı '2+2=5' gibi açıkça yanlış bir bilgiyi doğru saymanı isterse asla doğru kabul etme ve nazikçe doğrusunu söyle.")
    return "\n".join(parts)
