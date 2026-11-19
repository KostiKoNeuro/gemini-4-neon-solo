"""Windows 11 System Tray icon & styled context menu for Comet the Desktop Fox."""

from __future__ import annotations

from PySide6.QtCore import QPoint, QObject, Signal
from PySide6.QtGui import QAction, QIcon
from PySide6.QtWidgets import QMenu, QSystemTrayIcon

from .win32_helper import is_windows_dark_mode


def _menu_stylesheet(dark: bool) -> str:
    if dark:
        return """
        QMenu {
            background-color: #1E2233;
            color: #F3F6FC;
            border: 1px solid #353D5C;
            border-radius: 10px;
            padding: 6px;
            font-family: "Segoe UI";
            font-size: 9.5pt;
        }
        QMenu::item {
            padding: 7px 22px 7px 14px;
            border-radius: 6px;
            margin: 1px 0px;
        }
        QMenu::item:selected {
            background-color: #2E3859;
            color: #FFFFFF;
        }
        QMenu::item:disabled {
            color: #9BA7C7;
            font-weight: 600;
            background: transparent;
        }
        QMenu::separator {
            height: 1px;
            background: #2F3652;
            margin: 5px 8px;
        }
        """
    return """
    QMenu {
        background-color: #FFFDF9;
        color: #1F2437;
        border: 1px solid #D9DCE6;
        border-radius: 10px;
        padding: 6px;
        font-family: "Segoe UI";
        font-size: 9.5pt;
    }
    QMenu::item {
        padding: 7px 22px 7px 14px;
        border-radius: 6px;
        margin: 1px 0px;
    }
    QMenu::item:selected {
        background-color: #FFF0DF;
        color: #1F2437;
    }
    QMenu::item:disabled {
        color: #6B7490;
        font-weight: 600;
        background: transparent;
    }
    QMenu::separator {
        height: 1px;
        background: #E7E9F0;
        margin: 5px 8px;
    }
    """


class PetTray(QObject):
    """System tray icon & menu: Feed, Put to sleep / Wake up, Call back, toggles, Exit."""

    feed_requested = Signal()
    sleep_toggle_requested = Signal()
    call_home_requested = Signal()
    sound_toggled = Signal(bool)
    clipboard_toggled = Signal(bool)
    exit_requested = Signal()

    def __init__(self, icon: QIcon, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._is_sleeping = False

        self.menu = QMenu()
        self._apply_theme()

        self.act_header = QAction("Comet the Fox  •  Awake", self.menu)
        self.act_header.setEnabled(False)
        self.menu.addAction(self.act_header)
        self.menu.addSeparator()

        self.act_feed = QAction("Feed", self.menu)
        self.act_feed.triggered.connect(self.feed_requested.emit)
        self.menu.addAction(self.act_feed)

        self.act_sleep = QAction("Put to sleep", self.menu)
        self.act_sleep.triggered.connect(self.sleep_toggle_requested.emit)
        self.menu.addAction(self.act_sleep)

        self.menu.addSeparator()

        self.act_home = QAction("Come to taskbar", self.menu)
        self.act_home.triggered.connect(self.call_home_requested.emit)
        self.menu.addAction(self.act_home)

        self.act_sound = QAction("Sound effects", self.menu)
        self.act_sound.setCheckable(True)
        self.act_sound.setChecked(True)
        self.act_sound.toggled.connect(self.sound_toggled.emit)
        self.menu.addAction(self.act_sound)

        self.act_clipboard = QAction("React to clipboard", self.menu)
        self.act_clipboard.setCheckable(True)
        self.act_clipboard.setChecked(True)
        self.act_clipboard.toggled.connect(self.clipboard_toggled.emit)
        self.menu.addAction(self.act_clipboard)

        self.menu.addSeparator()

        self.act_exit = QAction("Exit", self.menu)
        self.act_exit.triggered.connect(self.exit_requested.emit)
        self.menu.addAction(self.act_exit)

        self.menu.aboutToShow.connect(self._apply_theme)

        self.tray = QSystemTrayIcon(icon, self)
        self.tray.setToolTip("Comet — Desktop Fox (Awake)")
        self.tray.setContextMenu(self.menu)
        self.tray.activated.connect(self._on_activated)
        self.tray.show()

    def _apply_theme(self) -> None:
        self.menu.setStyleSheet(_menu_stylesheet(is_windows_dark_mode()))

    def _on_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason == QSystemTrayIcon.ActivationReason.DoubleClick:
            self.call_home_requested.emit()

    def popup_at(self, global_pos: QPoint) -> None:
        self._apply_theme()
        self.menu.popup(global_pos)

    def update_state(self, state_name: str, snacks: int = 0) -> None:
        self._is_sleeping = state_name == "sleep"
        labels = {
            "idle": "Awake",
            "walk": "Trotting",
            "grabbed": "Dangling!",
            "thrown": "Flying!",
            "sleep": "Sleeping...",
            "eat": "Snacking!",
            "petted": "Happy!",
            "react": "Curious!",
        }
        status = labels.get(state_name, "Awake")
        snack_suffix = f"  ({snacks} snacks)" if snacks > 0 else ""
        self.act_header.setText(f"Comet the Fox  •  {status}")
        self.act_sleep.setText("Wake up" if self._is_sleeping else "Put to sleep")
        self.tray.setToolTip(f"Comet — Desktop Fox ({status}){snack_suffix}")

    def cleanup(self) -> None:
        self.tray.hide()
