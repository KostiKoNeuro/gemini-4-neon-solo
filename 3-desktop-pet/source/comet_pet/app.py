"""Main application controller for Comet — Your Windows 11 Desktop Fox."""

from __future__ import annotations

import argparse
import ctypes
import sys
import time
from typing import Optional

from PySide6.QtCore import QObject, QTimer, Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QApplication

from . import __app_name__, __version__
from .clipboard_brain import ClipboardBrain
from .overlay_window import OverlayWindow
from .particles import ParticleSystem
from .pet_window import PetState, PetWindow
from .sounds import SoundEffects
from .sprite_bank import SpriteBank
from .tray import PetTray
from .win32_helper import get_clipboard_sequence_number


class CometApp(QObject):
    """Coordinates Comet's pet window, click-through overlay, system tray, and clipboard brain."""

    def __init__(
        self,
        qt_app: QApplication,
        idle_sleep_seconds: float = 60.0,
        sound_enabled: bool = True,
    ) -> None:
        super().__init__()
        self.qt_app = qt_app
        self.qt_app.setQuitOnLastWindowClosed(False)
        self.qt_app.setApplicationName(__app_name__)
        self.qt_app.setApplicationVersion(__version__)

        self.sprites = SpriteBank(display_size=PetWindow.SPRITE_DRAW_SIZE)
        self.icon = self.sprites.load_icon()
        self.qt_app.setWindowIcon(self.icon)

        self.particles = ParticleSystem()
        self.sounds = SoundEffects(enabled=sound_enabled)
        self.brain = ClipboardBrain()
        self.clipboard_enabled = True

        self.overlay = OverlayWindow(self.particles)
        self.pet = PetWindow(
            sprites=self.sprites,
            overlay=self.overlay,
            particles=self.particles,
            sounds=self.sounds,
            idle_sleep_seconds=idle_sleep_seconds,
        )
        self.tray = PetTray(self.icon, parent=self)

        # Wire signals
        self.tray.feed_requested.connect(self.pet.feed)
        self.tray.sleep_toggle_requested.connect(self._toggle_sleep)
        self.tray.call_home_requested.connect(self.pet.snap_to_primary_taskbar)
        self.tray.sound_toggled.connect(self._set_sound_enabled)
        self.tray.clipboard_toggled.connect(self._set_clipboard_enabled)
        self.tray.exit_requested.connect(self.shutdown)

        self.pet.state_changed.connect(self._on_state_changed)
        self.pet.context_menu_requested.connect(self.tray.popup_at)

        # Clipboard monitoring via Win32 sequence counter + Qt signal
        # (zero lock contention, works reliably even when Comet never accepts focus)
        self._last_clip_seq = get_clipboard_sequence_number()
        self._last_clip_text: Optional[str] = None
        self._last_clip_time: float = 0.0
        self._clip_read_pending = False
        self._clip_timer = QTimer(self)
        self._clip_timer.setInterval(220)
        self._clip_timer.timeout.connect(self._poll_clipboard)
        self._clip_timer.start()

        cb = QGuiApplication.clipboard()
        if cb is not None:
            cb.dataChanged.connect(self._on_qt_clipboard_changed)

    def start(self, show_greeting: bool = True) -> None:
        self.pet.show()
        self.overlay.show()
        # Ensure overlay floats cleanly above pet (still 100% click-through!)
        self.overlay.ensure_above_taskbar()
        if show_greeting:
            QTimer.singleShot(
                400,
                lambda: self.overlay.show_bubble(
                    "Hi! I'm Comet. Copy something or toss me!",
                    kind="info",
                    duration_s=3.8,
                ),
            )

    def _toggle_sleep(self) -> None:
        if self.pet.state == PetState.SLEEP:
            self.pet.wake_up(reason="manual")
        else:
            self.pet.put_to_sleep(manual=True)

    def _set_sound_enabled(self, enabled: bool) -> None:
        self.sounds.enabled = enabled

    def _set_clipboard_enabled(self, enabled: bool) -> None:
        self.clipboard_enabled = enabled
        self._last_clip_seq = get_clipboard_sequence_number()

    def _on_state_changed(self, state_name: str) -> None:
        self.tray.update_state(state_name, snacks=self.pet.snacks_eaten)

    def _on_qt_clipboard_changed(self) -> None:
        self._last_clip_seq = get_clipboard_sequence_number()
        if self.clipboard_enabled:
            self._schedule_clipboard_read()

    def _poll_clipboard(self) -> None:
        seq = get_clipboard_sequence_number()
        if seq == self._last_clip_seq:
            return
        self._last_clip_seq = seq
        if self.clipboard_enabled:
            self._schedule_clipboard_read()

    def _schedule_clipboard_read(self) -> None:
        if self._clip_read_pending:
            return
        self._clip_read_pending = True
        # Wait 40ms so the source app (Chrome/VS Code/Excel) finishes releasing the OS clipboard
        QTimer.singleShot(40, lambda: self._read_clipboard_with_retry(retries_left=1))

    def _read_clipboard_with_retry(self, retries_left: int = 0) -> None:
        self._clip_read_pending = False
        if not self.clipboard_enabled:
            return
        cb = QGuiApplication.clipboard()
        if cb is None:
            return
        try:
            text = cb.text()
        except Exception:
            text = ""

        if not text:
            if retries_left > 0:
                self._clip_read_pending = True
                QTimer.singleShot(80, lambda: self._read_clipboard_with_retry(retries_left - 1))
            return

        self.handle_clipboard_text(text)

    def handle_clipboard_text(self, text: str) -> None:
        """Analyze clipboard text and trigger Comet's reaction if applicable."""
        now = time.perf_counter()
        if not text:
            return
        if text == self._last_clip_text and (now - self._last_clip_time) < 1.5:
            return
        self._last_clip_text = text
        self._last_clip_time = now

        reaction = self.brain.analyze(text)
        if reaction is not None:
            self.pet.react_to_clipboard(reaction)

    def shutdown(self) -> None:
        self._clip_timer.stop()
        self.tray.cleanup()
        self.overlay.close()
        self.pet.close()
        self.qt_app.quit()


def _acquire_single_instance_mutex(name: str = "Global\\CometDesktopFox_SingleInstance_v1"):
    """Best-effort single-instance guard so Store users don't spawn duplicate foxes."""
    try:
        mutex = ctypes.windll.kernel32.CreateMutexW(None, False, name)
        err = ctypes.windll.kernel32.GetLastError()
        if err == 183:  # ERROR_ALREADY_EXISTS
            return None
        return mutex
    except Exception:
        return True


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Comet — Your Windows 11 Desktop Fox")
    parser.add_argument(
        "--idle-timeout",
        type=float,
        default=60.0,
        help="Seconds of inactivity before Comet falls asleep (default: 60).",
    )
    parser.add_argument(
        "--mute",
        action="store_true",
        help="Start with sound effects muted.",
    )
    parser.add_argument(
        "--allow-multiple",
        action="store_true",
        help="Allow running multiple instances simultaneously.",
    )
    args = parser.parse_args(argv)

    mutex = True if args.allow_multiple else _acquire_single_instance_mutex()
    if mutex is None:
        print("Comet is already running in your system tray.")
        return 0

    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )
    qt_app = QApplication(sys.argv)
    controller = CometApp(
        qt_app=qt_app,
        idle_sleep_seconds=args.idle_timeout,
        sound_enabled=not args.mute,
    )
    controller.start(show_greeting=True)
    return qt_app.exec()
