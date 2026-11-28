"""<50ms offline Windows System.Speech Grammar spotter for 'jarvis', 'hey jarvis', and 'stop'."""

from __future__ import annotations

import base64
import logging
import subprocess
import threading

import numpy as np

from jarvis_core.audio_io import pcm16_to_wav_bytes

logger = logging.getLogger("jarvis.spotter")

_PS_WORKER_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Speech
$rec = New-Object System.Speech.Recognition.SpeechRecognitionEngine([System.Globalization.CultureInfo]::GetCultureInfo('en-US'))
$choices = New-Object System.Speech.Recognition.Choices
$choices.Add('jarvis')
$choices.Add('hey jarvis')
$choices.Add('stop')
$gb = New-Object System.Speech.Recognition.GrammarBuilder($choices)
$gb.Culture = [System.Globalization.CultureInfo]::GetCultureInfo('en-US')
$wg = New-Object System.Speech.Recognition.Grammar($gb)
$wg.Name = 'wake'
$dg = New-Object System.Speech.Recognition.DictationGrammar('grammar:dictation#pronunciation')
$dg.Name = 'sink'
$rec.LoadGrammar($wg)
$rec.LoadGrammar($dg)
[Console]::Out.WriteLine('READY')
[Console]::Out.Flush()
while ($true) {
    $line = [Console]::In.ReadLine()
    if ($null -eq $line -or $line -eq 'EXIT') { break }
    if ([string]::IsNullOrWhiteSpace($line)) { continue }
    try {
        $bytes = [Convert]::FromBase64String($line)
        $ms = New-Object System.IO.MemoryStream(,$bytes)
        $rec.SetInputToWaveStream($ms)
        $res = $rec.Recognize()
        $ms.Dispose()
        if ($null -ne $res) {
            $g = $res.Grammar.Name
            $t = ($res.Text -replace '[\r\n|]', ' ').Trim()
            $c = $res.Confidence.ToString([System.Globalization.CultureInfo]::InvariantCulture)
            [Console]::Out.WriteLine("$g|$t|$c")
        } else {
            [Console]::Out.WriteLine('none||0.0')
        }
    } catch {
        [Console]::Out.WriteLine('err||0.0')
    }
    [Console]::Out.Flush()
}
"""


class OfflineSpotter:
    """Runs persistent hidden System.Speech grammar spotter returning hits in ~40ms offline."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._proc: subprocess.Popen[str] | None = None
        self._disabled = False

    def _ensure_started(self) -> bool:
        if self._disabled:
            return False
        if self._proc is not None and self._proc.poll() is None:
            return True
        try:
            encoded = base64.b64encode(_PS_WORKER_SCRIPT.encode("utf-16-le")).decode("ascii")
            self._proc = subprocess.Popen(
                ["powershell", "-NoProfile", "-EncodedCommand", encoded],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                text=True,
                encoding="utf-8",
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            ready = self._proc.stdout.readline().strip() if self._proc.stdout else ""
            if ready == "READY":
                return True
            self._disabled = True
            self.close()
        except Exception as exc:
            logger.debug("OfflineSpotter unavailable: %s", exc)
            self._disabled = True
        return False

    def spot_wav(self, pcm_16k: np.ndarray) -> tuple[bool, str, float]:
        if len(pcm_16k) < 2400:
            return False, "", 0.0
        wav_b64 = base64.b64encode(pcm16_to_wav_bytes(pcm_16k, 16000)).decode("ascii")
        with self._lock:
            if not self._ensure_started() or self._proc is None or not self._proc.stdin or not self._proc.stdout:
                return False, "", 0.0
            try:
                self._proc.stdin.write(wav_b64 + "\n")
                self._proc.stdin.flush()
                line = self._proc.stdout.readline().strip()
                parts = line.split("|")
                if len(parts) == 3 and parts[0] == "wake":
                    return True, parts[1].strip().lower(), float(parts[2])
            except Exception as exc:
                logger.debug("OfflineSpotter read skipped: %s", exc)
                self.close()
        return False, "", 0.0

    def close(self) -> None:
        proc = self._proc
        self._proc = None
        if proc is not None and proc.poll() is None:
            try:
                proc.kill()
            except OSError:
                pass
