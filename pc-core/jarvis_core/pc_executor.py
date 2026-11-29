"""Executes Tier-1 safe PC commands and manages Tier-2 pending confirmations."""

from __future__ import annotations

import os
import subprocess
import uuid
import webbrowser
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Callable

import psutil

from jarvis_core.app_launcher import launch_installed_app
from jarvis_core.command_guard import CommandGuard


@dataclass
class PendingPcAction:
    action_id: str
    summary: str
    kind: str
    payload: str


class PcExecutor:
    """Runs safe local Windows actions and gates destructive/shell actions."""

    APP_MAP: dict[str, str] = {
        "chrome": "chrome.exe",
        "tarayici": "msedge.exe",
        "edge": "msedge.exe",
        "spotify": "spotify.exe",
        "discord": "Update.exe --processStart Discord.exe",
        "vscode": "code",
        "vs code": "code",
        "not defteri": "notepad.exe",
        "notepad": "notepad.exe",
        "hesap makinesi": "calc.exe",
        "dosya gezgini": "explorer.exe",
        "terminal": "wt.exe",
    }

    def __init__(self) -> None:
        self.pending_action: PendingPcAction | None = None

    def system_status(self) -> str:
        now = datetime.now().strftime("%H:%M")
        cpu = psutil.cpu_percent(interval=0.1)
        mem = psutil.virtual_memory().percent
        return f"Saat {now}. İşlemci kullanımı yüzde {int(cpu)}, bellek yüzde {int(mem)}."

    def open_new_tab(self, url: str = "https://www.google.com") -> str:
        target = url.strip() or "https://www.google.com"
        if not target.startswith(("http://", "https://")):
            target = f"https://{target}"
        webbrowser.open_new_tab(target)
        return f"{target} yeni sekmede açılıyor."

    def open_app_or_url(self, target: str) -> str:
        clean = target.strip()
        lower = clean.lower()
        if lower.startswith("http://") or lower.startswith("https://") or "." in lower and " " not in lower:
            url = clean if lower.startswith("http") else f"https://{clean}"
            webbrowser.open_new_tab(url)
            return f"{clean} tarayıcıda yeni sekmede açılıyor."

        if "youtube" in lower:
            webbrowser.open_new_tab("https://www.youtube.com")
            return "YouTube yeni sekmede açılıyor."

        ok, msg = launch_installed_app(clean)
        if ok:
            return msg

        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        for key, exe in self.APP_MAP.items():
            if key in lower:
                try:
                    subprocess.Popen(exe.split(), shell=False, creationflags=flags)
                    return f"{key.capitalize()} açılıyor."
                except OSError:
                    continue
        return msg

    def search_user_files(self, query: str) -> str:
        q = query.strip().lower()
        if not q:
            return "Hangi dosyayı aramamı istersin?"
        home = Path.home()
        roots = [home / "Desktop", home / "Documents", home / "Downloads"]
        matches: list[str] = []
        for root in roots:
            if not root.exists():
                continue
            for item in root.rglob("*"):
                if q in item.name.lower():
                    matches.append(str(item))
                    if len(matches) >= 5:
                        break
            if len(matches) >= 5:
                break
        if not matches:
            return f"Masaüstü, Belgeler ve İndirilenler içinde '{query}' ile eşleşen dosya bulamadım."
        names = ", ".join(Path(m).name for m in matches)
        return f"Şu dosyaları buldum: {names}."

    def adjust_volume(self, direction: str) -> str:
        key_code = {"up": 175, "down": 174, "mute": 173}.get(direction, 175)
        ps_cmd = f"(New-Object -ComObject WScript.Shell).SendKeys([char]{key_code})"
        try:
            subprocess.run(["powershell", "-NoProfile", "-Command", ps_cmd], timeout=4, check=False)
            return {"up": "PC sesini yükselttim.", "down": "PC sesini kıstım.", "mute": "PC sesini susturdum."}[direction]
        except (OSError, subprocess.SubprocessError):
            return "PC ses seviyesi değiştirilemedi."

    def queue_shutdown(self, delay_minutes: int) -> PendingPcAction:
        secs = max(60, delay_minutes * 60)
        action = PendingPcAction(
            action_id=uuid.uuid4().hex[:8],
            summary=f"Bilgisayarı {delay_minutes} dakika sonra kapat",
            kind="shutdown",
            payload=str(secs),
        )
        self.pending_action = action
        return action

    def queue_shell_command(self, cmd: str) -> tuple[bool, str, PendingPcAction | None]:
        decision = CommandGuard.evaluate_shell(cmd)
        if decision.tier == "BLOCKED":
            return False, f"Güvenlik Kalkanı Engeli: {decision.reason}", None
        action = PendingPcAction(
            action_id=uuid.uuid4().hex[:8],
            summary=f"PowerShell komutu çalıştır: {cmd}",
            kind="shell",
            payload=cmd,
        )
        self.pending_action = action
        return True, f"Onay gerekiyor: {action.summary}. Onaylıyor musun?", action

    def confirm_pending(self, action_id: str | None = None) -> str:
        pending = self.pending_action
        if pending is None:
            return "Onay bekleyen bir PC işlemi yok."
        if action_id and pending.action_id != action_id:
            return "İstenen onay kimliği artık geçerli değil."
        self.pending_action = None

        if pending.kind == "shutdown":
            secs = int(pending.payload)
            subprocess.run(["shutdown", "/s", "/t", str(secs)], check=False)
            return f"Onaylandı. Bilgisayar {secs // 60} dakika sonra kapanacak."

        if pending.kind == "shell":
            decision = CommandGuard.evaluate_shell(pending.payload)
            if decision.tier == "BLOCKED":
                return f"Engellendi: {decision.reason}"
            try:
                proc = subprocess.run(
                    ["powershell", "-NoProfile", "-Command", pending.payload],
                    capture_output=True,
                    text=True,
                    timeout=15,
                    check=False,
                )
                out = (proc.stdout or proc.stderr or "Komut tamamlandı.").strip()
                return out[:300]
            except subprocess.TimeoutExpired:
                return "Komut 15 saniye içinde tamamlanmadığı için durduruldu."
        return "Bilinmeyen işlem türü."

    def cancel_pending(self) -> str:
        if self.pending_action is None:
            return "İptal edilecek bekleyen işlem yok."
        summary = self.pending_action.summary
        self.pending_action = None
        return f"İptal edildi: {summary}"
