"""Windows Desktop entrypoint: launches FastAPI Core + Floating JARVIS Sphere."""

from __future__ import annotations

import asyncio
import logging
import os
import subprocess
import sys
import threading
from pathlib import Path

import uvicorn
from PyQt6.QtWidgets import QApplication

from jarvis_core import server
from jarvis_core.audio_io import auto_pick_live_mic, probe_mic_rms
from jarvis_core.hotkey_poller import HotkeyPoller
from jarvis_core.orb_widget import JarvisOrbWindow
from jarvis_core.reticle_overlay import ReticleOverlay


def _free_stale_port(port: int) -> None:
    try:
        cmd = (
            f"$p = (Get-NetTCPConnection -LocalPort {port} -State Listen -ErrorAction SilentlyContinue | "
            "Select-Object -ExpandProperty OwningProcess -First 1); "
            f"if ($p -and $p -ne {os.getpid()}) {{ Stop-Process -Id $p -Force -ErrorAction SilentlyContinue }}"
        )
        subprocess.run(["powershell", "-NoProfile", "-Command", cmd], timeout=4, check=False)
    except (OSError, subprocess.SubprocessError):
        pass


def _redirect_console_if_hidden() -> None:
    if sys.stdout is None or sys.stderr is None:
        data_dir = Path(__file__).resolve().parent.parent / "data"
        data_dir.mkdir(parents=True, exist_ok=True)
        log_file = open(data_dir / "jarvis.log", "a", encoding="utf-8", buffering=1)
        if sys.stdout is None:
            sys.stdout = log_file
        if sys.stderr is None:
            sys.stderr = log_file
    if not logging.getLogger().handlers:
        logging.basicConfig(
            level=logging.INFO,
            format="%(asctime)s %(levelname)s %(name)s: %(message)s",
            stream=sys.stderr,
            force=False,
        )


def main() -> int:
    _redirect_console_if_hidden()
    port = server.config_store.config.port
    _free_stale_port(port)

    cfg_now = server.config_store.config
    if cfg_now.input_device is None or probe_mic_rms(cfg_now.input_device) < 0.0018:
        detected = auto_pick_live_mic(None)
        if detected is not None and probe_mic_rms(detected) >= 0.003:
            server.config_store.update(input_device=detected)

    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)

    reticle = ReticleOverlay()
    orb_ref: list[JarvisOrbWindow] = []

    def run_text_async(text: str) -> None:
        loop = server.voice_engine._loop
        if not loop:
            return
        def _worker() -> None:
            fut = asyncio.run_coroutine_threadsafe(server.router.handle(text, "pc-orb"), loop)
            res = fut.result(timeout=45.0)
            if orb_ref:
                orb_ref[0].ui_event_signal.emit({
                    "phase": "speaking",
                    "transcript": text,
                    "reply": res.get("reply", ""),
                    "pending": res.get("pending"),
                })
            server.voice_engine.speak_async(str(res.get("reply", "")))
        threading.Thread(target=_worker, daemon=True).start()

    def resolve_pending(action_id: str, confirm: bool) -> None:
        reply = server.executor.confirm_pending(action_id) if confirm else server.executor.cancel_pending()
        server.memory_db.log_conversation("pc-orb", "Onay" if confirm else "İptal", reply)
        if orb_ref:
            orb_ref[0].ui_event_signal.emit({"reply": reply, "pending": None})
        server.voice_engine.speak_async(reply)

    def toggle_wake(enable: bool) -> None:
        loop = server.voice_engine._loop
        if enable and loop:
            ok, _ = server.voice_engine.start(loop)
            server.config_store.update(pc_voice_enabled=ok)
        else:
            server.voice_engine.stop()
            server.config_store.update(pc_voice_enabled=False)

    def select_mic(idx: int) -> None:
        server.config_store.update(input_device=idx)
        if server.voice_engine.running and server.voice_engine._loop:
            server.voice_engine.stop()
            server.voice_engine.start(server.voice_engine._loop)

    callbacks = {
        "get_config": lambda: server.config_store.config,
        "set_size": lambda k: (server.config_store.update(orb_size=k), orb.apply_size(k)),
        "toggle_vision": lambda on: server.config_store.update(screen_vision_enabled=on),
        "is_wake_running": lambda: server.voice_engine.running,
        "toggle_wake": toggle_wake,
        "set_wake_mode": lambda m: server.config_store.update(wake_mode=m),
        "set_pause_seconds": lambda s: server.config_store.update(speech_pause_seconds=s),
        "select_mic": select_mic,
        "select_speaker": lambda idx: server.config_store.update(output_device=idx),
        "test_voice": lambda: server.voice_engine.speak_async(f"Merhaba {server.config_store.config.user_name}, ses ve ekran sistemim hazır."),
        "run_text": run_text_async,
        "resolve_pending": resolve_pending,
        "show_reticle": lambda x, y, txt: reticle.show_at(x, y, txt),
        "quit_app": app.quit,
    }

    orb = JarvisOrbWindow(callbacks)
    orb_ref.append(orb)
    orb.apply_size(server.config_store.config.orb_size)
    screen_geo = app.primaryScreen().availableGeometry()
    orb.move(screen_geo.right() - orb.width() - 28, screen_geo.bottom() - orb.height() - 28)
    orb.show()

    server.ui_event_hook = lambda payload: orb.ui_event_signal.emit(payload)

    uv_config = uvicorn.Config(server.app, host="0.0.0.0", port=port, log_level="warning")
    uv_server = uvicorn.Server(uv_config)
    threading.Thread(target=uv_server.run, daemon=True).start()

    hotkeys = HotkeyPoller(
        on_ptt_press=server.voice_engine.start_ptt,
        on_ptt_release=server.voice_engine.stop_ptt_and_process,
        on_toggle_text=orb.toggle_quick_input,
    )
    hotkeys.start()

    exit_code = app.exec()
    hotkeys.stop()
    uv_server.should_exit = True
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
