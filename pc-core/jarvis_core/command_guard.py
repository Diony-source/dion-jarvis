"""3-Tier CommandGuard protecting Windows system files while allowing power control."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

SafetyTier = Literal["BLOCKED", "SAFE", "CONFIRM"]


@dataclass(frozen=True)
class SafetyDecision:
    tier: SafetyTier
    reason: str


class CommandGuard:
    """Enforces System32/Windows protection and Tier-2 confirmation gates."""

    _BLOCKED_PATTERNS = [
        (r"\\windows\\|system32|syswow64|winsxs|\\boot\\|\\efi\\", "Windows sistem klasörlerine erişim kesinlikle engelli."),
        (r"program\s+files", "Program Files dizinine yıkıcı işlem engelli."),
        (r"\bformat(\.com)?\s+[a-z]:", "Disk formatlama komutu kesinlikle engelli."),
        (r"\b(diskpart|bcdedit|vssadmin|cipher\s+/w)\b", "Sistem/disk kurtarma araçları engelli."),
        (r"\breg\s+(delete|add|import)\s+hklm", "HKLM kayıt defteri değişikliği engelli."),
        (r"\b(net\s+user|net\s+localgroup)\b", "Sistem kullanıcı/yetki değişikliği engelli."),
        (r"\b(takeown|icacls)\b", "Sistem dosya sahipliği/ACL değişikliği engelli."),
        (r"\b(iwr|irm|curl|wget)\b.*\|\s*(iex|invoke-expression|bash|sh)", "İnternetten doğrudan script çalıştırma engelli."),
        (r"(remove-item|del|erase|rd|rmdir)\b.*[a-z]:\\?(\s|\*|$)", "Sürücü kök dizini silme engelli."),
        (r"stop-computer\s+-force|shutdown\s+/p", "Onaysız zorla kapatma engelli; normal kapatma komutu kullanın."),
    ]

    _DESTRUCTIVE_VERBS = re.compile(
        r"\b(remove-item|del|erase|rd|rmdir|mv|move-item|rename-item|set-content|clear-content|shutdown|restart-computer|stop-computer|taskkill)\b",
        re.IGNORECASE,
    )

    @classmethod
    def evaluate_shell(cls, command: str) -> SafetyDecision:
        cleaned = command.strip()
        if not cleaned:
            return SafetyDecision("BLOCKED", "Boş komut çalıştırılamaz.")

        for pattern, reason in cls._BLOCKED_PATTERNS:
            if re.search(pattern, cleaned, re.IGNORECASE):
                return SafetyDecision("BLOCKED", reason)

        return SafetyDecision(
            "CONFIRM",
            "PowerShell komutu çalıştırmadan önce açık onayınız gerekiyor.",
        )

    @classmethod
    def evaluate_path(cls, raw_path: str, write_or_delete: bool = False) -> SafetyDecision:
        try:
            resolved = str(Path(os.path.expandvars(raw_path)).expanduser().resolve())
        except (OSError, RuntimeError, ValueError):
            return SafetyDecision("BLOCKED", "Geçersiz dosya yolu.")

        lowered = resolved.lower()
        protected_prefixes = [
            "c:\\windows",
            "c:\\program files",
            "c:\\program files (x86)",
            "c:\\programdata\\microsoft",
            "c:\\recovery",
            "c:\\$recycle.bin",
        ]
        if any(lowered == p or lowered.startswith(p + "\\") for p in protected_prefixes):
            return SafetyDecision("BLOCKED", "Korunan Windows sistem yolu üzerinde işlem engelli.")

        if len(lowered) <= 3 and lowered.endswith("\\"):
            return SafetyDecision("BLOCKED", "Sürücü kök dizini üzerinde işlem engelli.")

        if write_or_delete:
            return SafetyDecision("CONFIRM", "Dosya silme veya değiştirme için onay gerekiyor.")
        return SafetyDecision("SAFE", "Kullanıcı alanında salt-okunur erişim güvenli.")

    @classmethod
    def is_destructive_shell(cls, command: str) -> bool:
        return bool(cls._DESTRUCTIVE_VERBS.search(command))
