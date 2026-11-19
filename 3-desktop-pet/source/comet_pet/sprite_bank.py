"""Sprite loader and cache for Comet the Desktop Fox."""

from __future__ import annotations

from pathlib import Path
from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon, QImage, QPixmap, QTransform


SPRITE_NAMES = (
    "idle_1",
    "idle_blink",
    "walk_1",
    "walk_2",
    "walk_3",
    "grabbed",
    "thrown",
    "happy_pet",
    "sleep_1",
    "sleep_2",
    "eat_1",
    "eat_2",
    "react_link",
    "react_number",
    "react_code",
    "react_longtext",
)


def get_assets_dir() -> Path:
    return Path(__file__).resolve().parent.parent / "assets"


class SpriteBank:
    """Loads 256x256 transparent RGBA sprites and caches both facing directions."""

    def __init__(self, display_size: int = 136) -> None:
        self.display_size = display_size
        self.assets_dir = get_assets_dir()
        self.sprites_dir = self.assets_dir / "sprites"
        self._right: dict[str, QPixmap] = {}
        self._left: dict[str, QPixmap] = {}
        self._load_all()

    def _load_all(self) -> None:
        flip = QTransform().scale(-1.0, 1.0)
        for name in SPRITE_NAMES:
            path = self.sprites_dir / f"{name}.png"
            if not path.is_file():
                raise FileNotFoundError(f"Missing required sprite: {path}")
            img = QImage(str(path))
            if img.isNull():
                raise RuntimeError(f"Failed to decode sprite: {path}")
            pm = QPixmap.fromImage(img)
            self._right[name] = pm
            self._left[name] = pm.transformed(flip, Qt.TransformationMode.SmoothTransformation)

    def get(self, pose: str, facing_right: bool = True) -> QPixmap:
        bank = self._right if facing_right else self._left
        return bank.get(pose, bank["idle_1"])

    def load_icon(self) -> QIcon:
        ico = self.assets_dir / "icon.ico"
        if ico.is_file():
            return QIcon(str(ico))
        png = self.assets_dir / "icon.png"
        if png.is_file():
            return QIcon(str(png))
        return QIcon(self._right["idle_1"])
