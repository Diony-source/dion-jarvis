"""Pre-seeded & self-learning procedural skill library with negative feedback adaptation."""

from __future__ import annotations

import re
import time
from typing import Any

from jarvis_core.memory_db import MemoryDb

_TR_FOLD = str.maketrans("çğıöşüâîûÇĞİÖŞÜÂÎÛ", "cgiosuaiucgiosuaiu")

_STARTER_SKILLS: tuple[tuple[str, str, str, str], ...] = (
    (
        "spotify_direct_play",
        "Spotify",
        "spotify sarki cal ac dinlet parca muzik search track",
        "Spotify şarkı çalma: `play_spotify` aracını kullan. Araç Türkçe okunuşları ('my gazolin'->'my gasoline') düzeltir, Spotify penceresini açar ve alttaki çalma çubuğuna DEĞİL arama sonuçlarındaki gerçek şarkı satırına çift tıklayıp pencere başlığının yeni şarkıya değiştiğini doğrular.",
    ),
    (
        "spotify_playlist_play",
        "Spotify",
        "spotify klasor liste listemden calmalistesi playlist neon",
        "Spotify liste/klasörden şarkı açma: `play_spotify` aracına TAM cümleyi geçir; araç 'Kitaplığın' veya aramadan listeyi açıp Ctrl+F ile liste içinde şarkıyı filtreler ve çift tıklayarak pencere başlığını doğrular.",
    ),
    (
        "discord_dm",
        "Discord",
        "discord mesaj at yolla kisi dm yaz",
        "Discord DM: `send_discord_message` kullan (Odakla -> Esc -> Ctrl+K -> kişi adını yaz -> Enter -> mesajı yaz -> Enter).",
    ),
    (
        "whatsapp_active_chat",
        "WhatsApp",
        "whatsapp sohbet mesaj yaz ekranda acik konusma",
        "WhatsApp mesaj yazma: Açık pencereyi bul, alt ortadaki mesaj giriş kutusuna `click_screen` ile tıkla ve ardından `type_text` (press_enter:true) çalıştır.",
    ),
    (
        "browser_tabs_semantic",
        "Browser",
        "sekme tab youtube durdur kapat gec sessiz video",
        "Tarayıcı sekmesi: `Açık Tarayıcı Sekmeleri`nden doğru başlığı bulup `browser_tab` (`pause_video` / `close_tab` / `switch`, `return_to_previous:true`) çalıştır.",
    ),
    (
        "universal_gui_explore",
        "Desktop",
        "pencere uygulama buton tikla form dosya menü",
        "Bilinmeyen masaüstü uygulaması: `focus_window` ile öne getir -> sadece o monitörün görüntüsünü incele -> hedef kontrolü `click_screen` + `type_text` / `press_hotkey` ile tamamla -> sonucu `need_reobserve` ile doğrula.",
    ),
)

_NEGATIVE_CUES = (
    "yapamadin",
    "acmadin",
    "acmadi",
    "calmadi",
    "calamadin",
    "yanlis sarki",
    "sadece baslatti",
    "onceki sarki",
    "olmadi",
    "calismadi",
    "yine ayni",
)


def _ensure_table(memory_db: MemoryDb) -> None:
    with memory_db._lock, memory_db._conn:
        memory_db._conn.execute(
            """
            CREATE TABLE IF NOT EXISTS learned_skills (
                skill_id TEXT PRIMARY KEY,
                app_name TEXT NOT NULL,
                trigger_keywords TEXT NOT NULL,
                playbook TEXT NOT NULL,
                avoid_notes TEXT NOT NULL DEFAULT '',
                success_count INTEGER NOT NULL DEFAULT 1,
                fail_count INTEGER NOT NULL DEFAULT 0,
                updated_at INTEGER NOT NULL
            )
            """
        )


def ensure_starter_skills(memory_db: MemoryDb) -> None:
    _ensure_table(memory_db)
    now = int(time.time())
    with memory_db._lock, memory_db._conn:
        for sid, app, kws, playbook in _STARTER_SKILLS:
            memory_db._conn.execute(
                """
                INSERT OR IGNORE INTO learned_skills(skill_id, app_name, trigger_keywords, playbook, avoid_notes, success_count, fail_count, updated_at)
                VALUES (?, ?, ?, ?, '', 1, 0, ?)
                """,
                (sid, app, kws, playbook, now),
            )


def list_skills(memory_db: MemoryDb, limit: int = 20) -> list[dict[str, Any]]:
    _ensure_table(memory_db)
    with memory_db._lock:
        rows = memory_db._conn.execute(
            "SELECT skill_id, app_name, trigger_keywords, playbook, avoid_notes, success_count, fail_count, updated_at "
            "FROM learned_skills ORDER BY updated_at DESC LIMIT ?",
            (limit,),
        ).fetchall()
        return [dict(r) for r in rows]


def get_relevant_skills_prompt(memory_db: MemoryDb, query: str, open_wins: list[dict[str, Any]] | None = None) -> str:
    ensure_starter_skills(memory_db)
    folded = f"{query} {' '.join(str(w.get('process', '')) for w in (open_wins or [])[:6])}".translate(_TR_FOLD).lower()
    words = set(re.findall(r"[a-z0-9]{3,}", folded))
    scored: list[tuple[int, dict[str, Any]]] = []
    for sk in list_skills(memory_db, limit=30):
        kw_set = set(re.findall(r"[a-z0-9]{2,}", f"{sk['app_name']} {sk['trigger_keywords']}".lower()))
        overlap = len(words & kw_set)
        if sk["app_name"].lower() in folded:
            overlap += 2
        if overlap > 0:
            scored.append((overlap + min(3, int(sk["success_count"])), sk))
    scored.sort(key=lambda x: x[0], reverse=True)
    top = [sk for _, sk in scored[:2]]
    if not top:
        return ""
    lines = ["Öğrenilmiş Beceriler & Hata Dersleri:"]
    for sk in top:
        avoid = f" (DİKKAT/KAÇIN: {sk['avoid_notes']})" if sk.get("avoid_notes") else ""
        lines.append(f"- [{sk['app_name']}] {sk['playbook']}{avoid}")
    return "\n".join(lines)


def record_trajectory(
    memory_db: MemoryDb,
    app_name: str,
    query: str,
    step_tools: list[str],
    succeeded: bool,
    avoid_note: str = "",
) -> None:
    _ensure_table(memory_db)
    if not step_tools:
        return
    clean_app = re.sub(r"[^a-z0-9_]+", "_", app_name.translate(_TR_FOLD).lower()).strip("_") or "app"
    keywords = " ".join(re.findall(r"[a-z0-9]{3,}", query.translate(_TR_FOLD).lower())[:6])
    sig = "_".join(step_tools[:4])
    skill_id = f"learned_{clean_app}_{abs(hash(sig)) % 10000}"
    playbook = f"Sorgu '{query[:45]}' için öğrenilen akış: {' -> '.join(step_tools[:5])}"
    now = int(time.time())
    with memory_db._lock, memory_db._conn:
        row = memory_db._conn.execute("SELECT success_count, fail_count, avoid_notes FROM learned_skills WHERE skill_id = ?", (skill_id,)).fetchone()
        if row:
            succ = int(row["success_count"]) + (1 if succeeded else 0)
            fail = int(row["fail_count"]) + (0 if succeeded else 1)
            prev_avoid = str(row["avoid_notes"] or "")
            new_avoid = f"{prev_avoid}; {avoid_note}".strip("; ")[:200] if avoid_note and avoid_note not in prev_avoid else prev_avoid
            memory_db._conn.execute(
                "UPDATE learned_skills SET success_count=?, fail_count=?, avoid_notes=?, updated_at=? WHERE skill_id=?",
                (succ, fail, new_avoid, now, skill_id),
            )
        else:
            memory_db._conn.execute(
                """
                INSERT INTO learned_skills(skill_id, app_name, trigger_keywords, playbook, avoid_notes, success_count, fail_count, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (skill_id, app_name, keywords or clean_app, playbook, avoid_note[:200], 1 if succeeded else 0, 0 if succeeded else 1, now),
            )


def apply_user_feedback_if_negative(memory_db: MemoryDb, user_text: str) -> str | None:
    ensure_starter_skills(memory_db)
    folded = (user_text or "").translate(_TR_FOLD).lower()
    if not any(cue in folded for cue in _NEGATIVE_CUES):
        return None
    target_id = "spotify_direct_play"
    if "klasor" in folded or "liste" in folded:
        target_id = "spotify_playlist_play"
    elif "discord" in folded:
        target_id = "discord_dm"
    elif "sekme" in folded or "youtube" in folded:
        target_id = "browser_tabs_semantic"
    lesson = f"Kullanıcı düzeltmesi: '{user_text.strip()[:90]}'"
    now = int(time.time())
    with memory_db._lock, memory_db._conn:
        row = memory_db._conn.execute("SELECT avoid_notes, fail_count FROM learned_skills WHERE skill_id = ?", (target_id,)).fetchone()
        if row:
            memory_db._conn.execute(
                "UPDATE learned_skills SET avoid_notes=?, fail_count=?, updated_at=? WHERE skill_id=?",
                (lesson, int(row["fail_count"]) + 1, now, target_id),
            )
    return lesson
