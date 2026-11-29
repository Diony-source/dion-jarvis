"""Frameless glowing LED particle JARVIS Orb with caption pill, quick bar & menu."""

from __future__ import annotations

import webbrowser
from typing import Any, Callable

from PyQt6.QtCore import QPoint, Qt, QTimer, pyqtSignal
from PyQt6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from jarvis_core.audio_io import list_input_devices, list_output_devices
from jarvis_core.orb_canvas import OrbCanvas


class JarvisOrbWindow(QWidget):
    """Floating desktop JARVIS Sphere with caption pill, quick bar, and tray-like menu."""

    ui_event_signal = pyqtSignal(dict)

    SIZE_MAP = {"normal": 112, "small": 84, "mini": 58}

    def __init__(self, callbacks: dict[str, Callable[..., Any]]) -> None:
        super().__init__()
        self.cb = callbacks
        self._drag_pos: QPoint | None = None
        self._pending_id: str | None = None

        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)

        root = QHBoxLayout(self)
        root.setContentsMargins(6, 6, 6, 6)
        root.setSpacing(10)

        self.orb = OrbCanvas(self)
        root.addWidget(self.orb, alignment=Qt.AlignmentFlag.AlignTop)

        self.panel = QWidget(self)
        self.panel.setStyleSheet(
            "QWidget#jarvisPill { background: rgba(13, 19, 28, 228); border: 1px solid rgba(56, 189, 248, 120); border-radius: 14px; }"
        )
        self.panel.setObjectName("jarvisPill")
        panel_lay = QVBoxLayout(self.panel)
        panel_lay.setContentsMargins(12, 9, 12, 9)
        panel_lay.setSpacing(6)

        self.status_lbl = QLabel("Hazır • Ctrl+Alt basılı tut konuş", self.panel)
        self.status_lbl.setStyleSheet("color: #38BDF8; font-size: 11px; font-weight: 700; background: transparent;")
        self.reply_lbl = QLabel("Ekranı görür, notları PC'ye kaydeder ve telefonunu yönetir.", self.panel)
        self.reply_lbl.setWordWrap(True)
        self.reply_lbl.setMaximumWidth(290)
        self.reply_lbl.setStyleSheet("color: #F1F5F9; font-size: 12px; background: transparent;")
        panel_lay.addWidget(self.status_lbl)
        panel_lay.addWidget(self.reply_lbl)

        self.confirm_row = QWidget(self.panel)
        crow = QHBoxLayout(self.confirm_row)
        crow.setContentsMargins(0, 2, 0, 0)
        self.btn_confirm = QPushButton("ONAYLA")
        self.btn_cancel = QPushButton("İPTAL")
        self.btn_confirm.setStyleSheet("background:#22C55E; color:#0A0E14; border-radius:6px; padding:4px 10px; font-weight:700;")
        self.btn_cancel.setStyleSheet("background:#FB7185; color:#0A0E14; border-radius:6px; padding:4px 10px; font-weight:700;")
        self.btn_confirm.clicked.connect(lambda: self._resolve_pending(True))
        self.btn_cancel.clicked.connect(lambda: self._resolve_pending(False))
        crow.addWidget(self.btn_confirm)
        crow.addWidget(self.btn_cancel)
        self.confirm_row.hide()
        panel_lay.addWidget(self.confirm_row)

        self.quick_input = QLineEdit(self.panel)
        self.quick_input.setPlaceholderText("Yaz ve Enter'a bas (Ctrl+Shift kapatır)...")
        self.quick_input.setStyleSheet(
            "background:#0A0E14; color:#F1F5F9; border:1px solid #243244; border-radius:8px; padding:6px 8px; font-size:12px;"
        )
        self.quick_input.returnPressed.connect(self._submit_quick_text)
        self.quick_input.hide()
        panel_lay.addWidget(self.quick_input)

        root.addWidget(self.panel, alignment=Qt.AlignmentFlag.AlignVCenter)
        self.ui_event_signal.connect(self._apply_ui_event)

        self._anim = QTimer(self)
        self._anim.timeout.connect(self.orb.step_animation)
        self._anim.start(16)

    def apply_size(self, size_key: str) -> None:
        self.orb.set_diameter(self.SIZE_MAP.get(size_key, 112))
        self.adjustSize()

    def toggle_quick_input(self) -> None:
        visible = not self.quick_input.isVisible()
        self.quick_input.setVisible(visible)
        if visible:
            self.activateWindow()
            self.quick_input.setFocus()
        self.adjustSize()

    def _submit_quick_text(self) -> None:
        txt = self.quick_input.text().strip()
        if not txt:
            return
        self.quick_input.clear()
        self.cb["run_text"](txt)

    def _resolve_pending(self, confirm: bool) -> None:
        pid = self._pending_id
        self.confirm_row.hide()
        self._pending_id = None
        if pid:
            self.cb["resolve_pending"](pid, confirm)

    def _apply_ui_event(self, ev: dict[str, Any]) -> None:
        if "phase" in ev:
            self.orb.phase = str(ev["phase"])
        if "mic_level" in ev:
            self.orb.mic_level = float(ev["mic_level"])
        if "speak_level" in ev:
            self.orb.speak_level = float(ev["speak_level"])
        if "status" in ev:
            self.status_lbl.setText(str(ev["status"]))
        if "reply" in ev and ev["reply"]:
            tr = f"\"{ev['transcript']}\" → " if ev.get("transcript") else ""
            self.reply_lbl.setText(f"{tr}{ev['reply']}")
        elif ev.get("transcript"):
            detail = str(ev.get("step_detail") or "İşleniyor...")
            self.reply_lbl.setText(f"\"{ev['transcript']}\" → {detail}")
        elif ev.get("phase") == "listening":
            self.reply_lbl.setText("Seni dinliyorum...")
        pending = ev.get("pending")
        if pending:
            self._pending_id = pending.get("action_id")
            self.confirm_row.show()
        elif "pending" in ev:
            self._pending_id = None
            self.confirm_row.hide()
        if ev.get("point_px"):
            px, py = ev["point_px"]
            self.cb["show_reticle"](px, py, str(ev.get("reply", "")))
        self.adjustSize()

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_pos = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
        elif event.button() == Qt.MouseButton.RightButton:
            self._open_context_menu(event.globalPosition().toPoint())

    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self.toggle_quick_input()

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._drag_pos and (event.buttons() & Qt.MouseButton.LeftButton):
            self.move(event.globalPosition().toPoint() - self._drag_pos)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        self._drag_pos = None

    def _open_context_menu(self, pos: QPoint) -> None:
        cfg = self.cb["get_config"]()
        menu = QMenu(self)
        menu.setStyleSheet("QMenu { background:#131B26; color:#F1F5F9; border:1px solid #243244; } QMenu::item:selected { background:#1A2535; }")

        size_menu = menu.addMenu("Küre Boyutu")
        for label, key in (("Normal", "normal"), ("Küçük", "small"), ("Mini", "mini")):
            act = size_menu.addAction(label)
            act.setCheckable(True)
            act.setChecked(cfg.orb_size == key)
            act.triggered.connect(lambda _=False, k=key: self.cb["set_size"](k))

        vis_act = menu.addAction("Ekran Görüşü (Ekranı Gör)")
        vis_act.setCheckable(True)
        vis_act.setChecked(cfg.screen_vision_enabled)
        vis_act.triggered.connect(lambda checked: self.cb["toggle_vision"](checked))

        wake_act = menu.addAction('Eller Serbest "Jarvis" (Her zaman dinle)')
        wake_act.setCheckable(True)
        wake_act.setChecked(self.cb["is_wake_running"]())
        wake_act.triggered.connect(lambda checked: self.cb["toggle_wake"](checked))

        mode_menu = menu.addMenu("Uyandırma Kelimesi")
        for label, key in (('Sadece "Jarvis" (Varsayılan)', "jarvis"), ('Sadece "Hey Jarvis"', "hey_jarvis"), ('Her İkisi ("Jarvis" + "Hey Jarvis")', "both")):
            act = mode_menu.addAction(label)
            act.setCheckable(True)
            act.setChecked(cfg.wake_mode == key)
            act.triggered.connect(lambda _=False, k=key: self.cb["set_wake_mode"](k))

        pause_menu = menu.addMenu("Konuşma Es Bekleme Süresi")
        for label, sec in (("2.5 saniye", 2.5), ("3.4 saniye (Önerilen)", 3.4), ("5.0 saniye", 5.0)):
            act = pause_menu.addAction(label)
            act.setCheckable(True)
            act.setChecked(abs(cfg.speech_pause_seconds - sec) < 0.25)
            act.triggered.connect(lambda _=False, s=sec: self.cb["set_pause_seconds"](s))

        mic_menu = menu.addMenu("Mikrofon Seç")
        for dev in list_input_devices():
            act = mic_menu.addAction(f"[{dev['index']}] {dev['name']}")
            act.setCheckable(True)
            act.setChecked(cfg.input_device == dev["index"])
            act.triggered.connect(lambda _=False, idx=dev["index"]: self.cb["select_mic"](idx))

        spk_menu = menu.addMenu("Hoparlör / Kulaklık Seç")
        for dev in list_output_devices():
            act = spk_menu.addAction(f"[{dev['index']}] {dev['name']}")
            act.setCheckable(True)
            act.setChecked(cfg.output_device == dev["index"])
            act.triggered.connect(lambda _=False, idx=dev["index"]: self.cb["select_speaker"](idx))

        menu.addSeparator()
        jid = cfg.jarvis_id if "-" in cfg.jarvis_id or len(cfg.jarvis_id) != 9 else f"{cfg.jarvis_id[:3]}-{cfg.jarvis_id[3:6]}-{cfg.jarvis_id[6:9]}"
        menu.addAction(f"Telefon Eşleştir: ID {jid} • Şifre {cfg.pair_pin}").triggered.connect(lambda: self._copy_pair_info(jid, cfg.pair_pin))
        menu.addAction("Sesi Test Et").triggered.connect(self.cb["test_voice"])
        menu.addAction("Web Kontrol Panelini Aç").triggered.connect(lambda: webbrowser.open(f"http://127.0.0.1:{cfg.port}"))
        menu.addAction("Kapat").triggered.connect(self.cb["quit_app"])
        menu.exec(pos)

    def _copy_pair_info(self, jid: str, pin: str) -> None:
        from PyQt6.QtWidgets import QApplication
        cb = QApplication.clipboard()
        if cb:
            cb.setText(f"Jarvis ID: {jid} | Şifre: {pin}")
        self.reply_lbl.setText(f"Kopyalandı → ID: {jid} • Şifre: {pin}")
        self.adjustSize()
