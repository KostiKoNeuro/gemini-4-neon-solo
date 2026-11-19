"""100% click-through floating overlay window for Comet's speech bubbles, particles,
and soft taskbar contact shadow. Never intercepts mouse input and never steals focus.
"""

from __future__ import annotations

import math
from typing import Optional
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetrics,
    QPainter,
    QPainterPath,
    QPen,
    QGuiApplication,
)
from PySide6.QtWidgets import QWidget

from .particles import ParticleSystem
from .win32_helper import (
    apply_overlay_window_styles,
    ensure_topmost,
    is_windows_dark_mode,
)


CATEGORY_ACCENTS = {
    "link": QColor("#38BDF8"),
    "number": QColor("#FBBF24"),
    "code": QColor("#34D399"),
    "long_text": QColor("#F472B6"),
    "feed": QColor("#FB923C"),
    "pet": QColor("#FB7185"),
    "sleep": QColor("#818CF8"),
    "info": QColor("#60A5FA"),
}


class OverlayWindow(QWidget):
    """Transparent click-through window layered with Comet for shadows, particles, and speech bubbles."""

    OVERLAY_W = 460
    OVERLAY_H = 340

    def __init__(self, particles: ParticleSystem) -> None:
        super().__init__(None)
        self.particles = particles
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowDoesNotAcceptFocus
            | Qt.WindowType.WindowTransparentForInput
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.resize(self.OVERLAY_W, self.OVERLAY_H)

        self._dark_mode = is_windows_dark_mode()
        self._theme_check_acc = 0.0

        # Pet anchor in global screen coords
        self._pet_cx: float = 500.0
        self._pet_bottom_y: float = 1032.0
        self._pet_head_y: float = 920.0
        self._floor_y: float = 1032.0
        self._shadow_scale: float = 1.0
        self._show_shadow: bool = True

        # Active speech bubble state
        self._bubble_text: str = ""
        self._bubble_kind: str = "info"
        self._bubble_age: float = 0.0
        self._bubble_duration: float = 0.0

    def showEvent(self, event) -> None:
        super().showEvent(event)
        apply_overlay_window_styles(int(self.winId()))

    def ensure_above_taskbar(self) -> None:
        ensure_topmost(int(self.winId()))

    def show_bubble(self, text: str, kind: str = "info", duration_s: float = 4.5) -> None:
        self._bubble_text = text
        self._bubble_kind = kind
        self._bubble_age = 0.0
        self._bubble_duration = duration_s
        self.update()

    def clear_bubble(self) -> None:
        self._bubble_text = ""
        self._bubble_duration = 0.0
        self.update()

    @property
    def current_bubble_text(self) -> str:
        return self._bubble_text if self._bubble_duration > 0 else ""

    def sync_to_pet(
        self,
        pet_cx: float,
        pet_bottom_y: float,
        pet_head_y: float,
        floor_y: float,
        shadow_width_factor: float,
        dt: float,
    ) -> None:
        self._pet_cx = pet_cx
        self._pet_bottom_y = pet_bottom_y
        self._pet_head_y = pet_head_y
        self._floor_y = floor_y

        height_above_floor = max(0.0, floor_y - pet_bottom_y)
        self._shadow_scale = max(0.0, 1.0 - height_above_floor / 420.0) * shadow_width_factor
        self._show_shadow = self._shadow_scale > 0.05

        if self._bubble_duration > 0.0:
            self._bubble_age += dt
            if self._bubble_age >= self._bubble_duration:
                self._bubble_text = ""
                self._bubble_duration = 0.0

        self._theme_check_acc += dt
        if self._theme_check_acc >= 4.0:
            self._theme_check_acc = 0.0
            self._dark_mode = is_windows_dark_mode()

        # Position overlay centered horizontally around pet, extending upward for bubbles & particles
        # Clamp within current screen horizontally so speech bubble never clips off-screen
        screen = QGuiApplication.screenAt(QPointF(pet_cx, pet_bottom_y).toPoint())
        if screen is None:
            screen = QGuiApplication.primaryScreen()
        sgeom = screen.geometry()

        desired_x = int(round(pet_cx - self.OVERLAY_W / 2))
        clamped_x = max(sgeom.left(), min(desired_x, sgeom.right() - self.OVERLAY_W + 1))
        desired_y = int(round(max(pet_bottom_y, floor_y) - self.OVERLAY_H + 28))
        clamped_y = max(sgeom.top(), min(desired_y, sgeom.bottom() - self.OVERLAY_H + 1))

        if self.x() != clamped_x or self.y() != clamped_y:
            self.move(clamped_x, clamped_y)
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)

        ox = float(self.x())
        oy = float(self.y())

        # 1. Subtle soft contact shadow right under the paws on the taskbar bezel (click-through!)
        if self._show_shadow:
            sx = self._pet_cx - ox
            sy = self._floor_y - oy + 4.5
            rx = 36.0 * self._shadow_scale
            ry = 5.5 * self._shadow_scale
            alpha = int(66 * min(1.0, self._shadow_scale))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(10, 12, 22, alpha))
            painter.drawEllipse(QPointF(sx, sy), rx, ry)
            painter.setBrush(QColor(10, 12, 22, int(alpha * 0.50)))
            painter.drawEllipse(QPointF(sx, sy), rx * 1.24, ry * 1.25)

        # 2. Particles
        self.particles.paint(painter, ox, oy)

        # 3. Speech bubble
        if self._bubble_text and self._bubble_duration > 0.0:
            self._paint_bubble(painter, ox, oy)

        painter.end()

    def _paint_bubble(self, painter: QPainter, ox: float, oy: float) -> None:
        t_in = min(1.0, self._bubble_age / 0.22)
        t_out = max(0.0, min(1.0, (self._bubble_duration - self._bubble_age) / 0.35))
        opacity = t_in * t_out
        if opacity <= 0.01:
            return

        # Pop-in overshoot spring
        if t_in < 1.0:
            scale = 0.78 + 0.22 * (1.0 + 1.2 * math.sin(t_in * math.pi) * (1.0 - t_in))
        else:
            scale = 1.0

        font = QFont("Segoe UI", 10)
        font.setWeight(QFont.Weight.DemiBold)
        painter.setFont(font)
        fm = QFontMetrics(font)

        max_text_w = 248
        text_rect = fm.boundingRect(
            0,
            0,
            max_text_w,
            120,
            Qt.TextFlag.TextWordWrap | Qt.AlignmentFlag.AlignLeft,
            self._bubble_text,
        )
        pad_x = 15
        pad_y = 10
        accent_w = 4
        bw = max(92, text_rect.width() + pad_x * 2 + accent_w + 6)
        bh = max(36, text_rect.height() + pad_y * 2)

        pet_lx = self._pet_cx - ox
        anchor_y = self._pet_head_y - oy - 14.0

        bx = pet_lx - bw / 2.0
        bx = max(12.0, min(bx, self.OVERLAY_W - bw - 12.0))
        by = anchor_y - bh - 10.0
        by = max(10.0, min(by, self.OVERLAY_H - bh - 26.0))

        # Tail tip tracks Comet's head even when bubble is edge-clamped
        tail_x = max(bx + 18.0, min(pet_lx, bx + bw - 18.0))
        tail_y = by + bh

        painter.save()
        painter.setOpacity(opacity)
        pivot = QPointF(tail_x, tail_y + 8.0)
        painter.translate(pivot)
        painter.scale(scale, scale)
        painter.translate(-pivot)

        accent = CATEGORY_ACCENTS.get(self._bubble_kind, CATEGORY_ACCENTS["info"])

        if self._dark_mode:
            bg_col = QColor(24, 28, 44, 240)
            border_col = QColor(255, 255, 255, 42)
            text_col = QColor("#F8FAFC")
            shadow_col = QColor(0, 0, 0, 95)
        else:
            bg_col = QColor(255, 253, 249, 246)
            border_col = QColor(30, 38, 66, 38)
            text_col = QColor("#1E2438")
            shadow_col = QColor(20, 26, 44, 48)

        # Build unified rounded-rect + pointer tail path
        rect = QRectF(bx, by, bw, bh)
        path = QPainterPath()
        path.addRoundedRect(rect, 13.0, 13.0)

        tail = QPainterPath()
        tail.moveTo(tail_x - 8.0, tail_y - 1.0)
        tail.lineTo(tail_x, tail_y + 9.0)
        tail.lineTo(tail_x + 8.0, tail_y - 1.0)
        tail.closeSubpath()
        unified = path.united(tail)

        # Soft drop shadow
        painter.save()
        painter.translate(0.0, 3.0)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(shadow_col)
        painter.drawPath(unified)
        painter.restore()

        # Bubble body
        painter.setPen(QPen(border_col, 1.25))
        painter.setBrush(bg_col)
        painter.drawPath(unified)

        # Left accent pill stripe inside bubble
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(accent)
        painter.drawRoundedRect(
            QRectF(bx + 7.0, by + 8.0, accent_w, bh - 16.0),
            2.0,
            2.0,
        )

        # Crisp text
        painter.setPen(text_col)
        draw_rect = QRectF(
            bx + pad_x + accent_w + 3.0,
            by + pad_y - 1.0,
            bw - pad_x * 2 - accent_w - 3.0,
            bh - pad_y * 2 + 4.0,
        )
        painter.drawText(
            draw_rect,
            Qt.TextFlag.TextWordWrap | Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            self._bubble_text,
        )

        painter.restore()
