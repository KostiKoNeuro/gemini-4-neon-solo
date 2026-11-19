"""Lightweight 60 FPS visual particles for Comet's emotions, snacking, sleeping, and comet trail."""

from __future__ import annotations

import math
import random
from dataclasses import dataclass
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen


@dataclass
class Particle:
    x: float
    y: float
    vx: float
    vy: float
    age: float
    life: float
    kind: str       # "star" | "heart" | "crumb" | "dust" | "sweat" | "text" | "page"
    color: QColor
    size: float
    text: str = ""
    rot: float = 0.0
    vrot: float = 0.0
    gravity: float = 0.0
    sway_amp: float = 0.0
    sway_freq: float = 0.0
    phase: float = 0.0


class ParticleSystem:
    """Manages floating visual particles drawn in the click-through overlay."""

    def __init__(self) -> None:
        self.particles: list[Particle] = []

    def update(self, dt: float) -> None:
        alive: list[Particle] = []
        for p in self.particles:
            p.age += dt
            if p.age >= p.life:
                continue
            p.vy += p.gravity * dt
            p.x += p.vx * dt
            p.y += p.vy * dt
            if p.sway_amp:
                p.x += math.sin(p.age * p.sway_freq + p.phase) * p.sway_amp * dt
            p.rot += p.vrot * dt
            alive.append(p)
        self.particles = alive

    def spawn_zzz(self, x: float, y: float) -> None:
        glyph = random.choice(["Z", "z", "z"])
        self.particles.append(
            Particle(
                x=x + random.uniform(6, 16),
                y=y + random.uniform(-6, 2),
                vx=random.uniform(18, 30),
                vy=random.uniform(-34, -22),
                age=0.0,
                life=random.uniform(2.0, 2.7),
                kind="text",
                color=QColor("#9BB8FF"),
                size=random.uniform(13, 19),
                text=glyph,
                sway_amp=12.0,
                sway_freq=2.6,
                phase=random.uniform(0, 6.28),
            )
        )

    def spawn_hearts(self, x: float, y: float, count: int = 4) -> None:
        colors = [QColor("#FF6B8B"), QColor("#FF8FA3"), QColor("#FFB347")]
        for _ in range(count):
            self.particles.append(
                Particle(
                    x=x + random.uniform(-24, 24),
                    y=y + random.uniform(-14, 8),
                    vx=random.uniform(-26, 26),
                    vy=random.uniform(-75, -42),
                    age=0.0,
                    life=random.uniform(0.9, 1.45),
                    kind="heart",
                    color=random.choice(colors),
                    size=random.uniform(9, 14),
                    sway_amp=18.0,
                    sway_freq=4.5,
                    phase=random.uniform(0, 6.28),
                )
            )

    def spawn_crumbs(self, x: float, y: float, count: int = 5) -> None:
        colors = [QColor("#F4B956"), QColor("#E29837"), QColor("#FFD88A")]
        for _ in range(count):
            self.particles.append(
                Particle(
                    x=x + random.uniform(-10, 14),
                    y=y + random.uniform(-8, 6),
                    vx=random.uniform(-70, 70),
                    vy=random.uniform(-110, -45),
                    age=0.0,
                    life=random.uniform(0.55, 0.9),
                    kind="crumb",
                    color=random.choice(colors),
                    size=random.uniform(3.5, 6.0),
                    gravity=340.0,
                    rot=random.uniform(0, 360),
                    vrot=random.uniform(-240, 240),
                )
            )

    def spawn_dust(self, x: float, y: float, count: int = 6) -> None:
        for _ in range(count):
            self.particles.append(
                Particle(
                    x=x + random.uniform(-26, 26),
                    y=y + random.uniform(-4, 4),
                    vx=random.uniform(-85, 85),
                    vy=random.uniform(-45, -12),
                    age=0.0,
                    life=random.uniform(0.35, 0.65),
                    kind="dust",
                    color=QColor("#E8DFD5"),
                    size=random.uniform(5.0, 10.0),
                    gravity=40.0,
                )
            )

    def spawn_comet_trail(self, x: float, y: float) -> None:
        colors = [QColor("#52E5FF"), QColor("#FFD166"), QColor("#FF924C"), QColor("#FFF3C4")]
        self.particles.append(
            Particle(
                x=x + random.uniform(-12, 12),
                y=y + random.uniform(-12, 12),
                vx=random.uniform(-35, 35),
                vy=random.uniform(-35, 35),
                age=0.0,
                life=random.uniform(0.35, 0.65),
                kind="star",
                color=random.choice(colors),
                size=random.uniform(6, 12),
                rot=random.uniform(0, 90),
                vrot=random.uniform(-180, 180),
            )
        )

    def spawn_reaction_burst(self, kind: str, x: float, y: float) -> None:
        # Burst outward to the left and right sides so particles frame Comet cleanly around the speech bubble
        def side_x_vx(spread_min: float = 24.0, spread_max: float = 48.0, speed_min: float = 40.0, speed_max: float = 95.0):
            side = -1.0 if random.random() < 0.5 else 1.0
            return x + side * random.uniform(spread_min, spread_max), side * random.uniform(speed_min, speed_max)

        if kind == "link":
            for _ in range(8):
                px, vx = side_x_vx(26, 52, 42, 95)
                self.particles.append(
                    Particle(
                        x=px,
                        y=y + random.uniform(-14, 24),
                        vx=vx,
                        vy=random.uniform(-62, -18),
                        age=0.0,
                        life=random.uniform(0.85, 1.35),
                        kind="star",
                        color=random.choice([QColor("#4CE0FF"), QColor("#FFD166"), QColor("#FFFFFF")]),
                        size=random.uniform(8, 14),
                        vrot=random.uniform(-120, 120),
                    )
                )
        elif kind == "number":
            glyphs = ["?", "#", "+", "π", "%", "÷", "×"]
            for _ in range(6):
                px, vx = side_x_vx(28, 56, 38, 88)
                self.particles.append(
                    Particle(
                        x=px,
                        y=y + random.uniform(-10, 26),
                        vx=vx,
                        vy=random.uniform(-55, -18),
                        age=0.0,
                        life=random.uniform(1.0, 1.55),
                        kind="text",
                        color=random.choice([QColor("#FFB830"), QColor("#52E5FF"), QColor("#FF7A59")]),
                        size=random.uniform(13, 17),
                        text=random.choice(glyphs),
                        sway_amp=14.0,
                        sway_freq=3.6,
                        phase=random.uniform(0, 6.28),
                    )
                )
        elif kind == "code":
            glyphs = ["{ }", "</>", "=>", ";", "01", "()"]
            for _ in range(6):
                px, vx = side_x_vx(30, 58, 42, 92)
                self.particles.append(
                    Particle(
                        x=px,
                        y=y + random.uniform(-10, 26),
                        vx=vx,
                        vy=random.uniform(-58, -20),
                        age=0.0,
                        life=random.uniform(1.0, 1.6),
                        kind="text",
                        color=random.choice([QColor("#38BDF8"), QColor("#34D399"), QColor("#A78BFA")]),
                        size=random.uniform(12, 15),
                        text=random.choice(glyphs),
                        sway_amp=12.0,
                        sway_freq=3.2,
                        phase=random.uniform(0, 6.28),
                    )
                )
        elif kind == "long_text":
            for _ in range(4):
                px, vx = side_x_vx(26, 52, 48, 95)
                self.particles.append(
                    Particle(
                        x=px,
                        y=y + random.uniform(-4, 22),
                        vx=vx,
                        vy=random.uniform(-85, -38),
                        age=0.0,
                        life=random.uniform(0.8, 1.25),
                        kind="sweat",
                        color=QColor("#60B6FF"),
                        size=random.uniform(7, 11),
                        gravity=210.0,
                    )
                )
            for _ in range(4):
                px, vx = side_x_vx(30, 60, 45, 92)
                self.particles.append(
                    Particle(
                        x=px,
                        y=y + random.uniform(-10, 16),
                        vx=vx,
                        vy=random.uniform(-68, -24),
                        age=0.0,
                        life=random.uniform(1.0, 1.5),
                        kind="page",
                        color=QColor("#FFF8EE"),
                        size=random.uniform(9, 13),
                        rot=random.uniform(-30, 30),
                        vrot=random.uniform(-140, 140),
                        gravity=65.0,
                    )
                )

    def paint(self, painter: QPainter, origin_x: float, origin_y: float) -> None:
        if not self.particles:
            return
        painter.save()
        for p in self.particles:
            t = p.age / p.life
            # Smooth fade in quickly and fade out cleanly
            alpha = min(1.0, t * 5.0) * max(0.0, 1.0 - (t ** 1.6))
            if alpha <= 0.02:
                continue
            lx = p.x - origin_x
            ly = p.y - origin_y

            col = QColor(p.color)
            col.setAlphaF(alpha)

            painter.save()
            painter.translate(lx, ly)
            if p.rot:
                painter.rotate(p.rot)

            if p.kind == "star":
                self._draw_star(painter, p.size * (1.0 - 0.35 * t), col)
            elif p.kind == "heart":
                self._draw_heart(painter, p.size * (0.85 + 0.25 * math.sin(t * math.pi)), col)
            elif p.kind == "crumb":
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(col)
                r = p.size * 0.5
                painter.drawRoundedRect(QRectF(-r, -r * 0.8, p.size, p.size * 0.8), 1.5, 1.5)
            elif p.kind == "dust":
                painter.setPen(Qt.PenStyle.NoPen)
                col.setAlphaF(alpha * 0.55)
                painter.setBrush(col)
                rad = p.size * (0.6 + 0.8 * t)
                painter.drawEllipse(QPointF(0, 0), rad, rad * 0.72)
            elif p.kind == "sweat":
                self._draw_drop(painter, p.size, col)
            elif p.kind == "page":
                self._draw_page(painter, p.size, col, alpha)
            elif p.kind == "text":
                font = QFont("Segoe UI", max(8, int(p.size)), QFont.Weight.Bold)
                painter.setFont(font)
                # Subtle dark halo so glyphs read clearly on light AND dark wallpapers
                halo = QColor(20, 24, 38, int(alpha * 190))
                painter.setPen(halo)
                for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                    painter.drawText(QPointF(dx - 8, dy + 6), p.text)
                painter.setPen(col)
                painter.drawText(QPointF(-8, 6), p.text)

            painter.restore()
        painter.restore()

    @staticmethod
    def _draw_star(painter: QPainter, size: float, col: QColor) -> None:
        r = size * 0.55
        inner = r * 0.28
        path = QPainterPath()
        pts = [
            (0, -r),
            (inner, -inner),
            (r, 0),
            (inner, inner),
            (0, r),
            (-inner, inner),
            (-r, 0),
            (-inner, -inner),
        ]
        path.moveTo(*pts[0])
        for px, py in pts[1:]:
            path.lineTo(px, py)
        path.closeSubpath()
        painter.setPen(QPen(QColor(30, 36, 58, int(col.alpha() * 0.65)), 1.0))
        painter.setBrush(col)
        painter.drawPath(path)

    @staticmethod
    def _draw_heart(painter: QPainter, size: float, col: QColor) -> None:
        s = size * 0.5
        path = QPainterPath()
        path.moveTo(0, s * 0.7)
        path.cubicTo(-s * 1.2, -s * 0.1, -s * 0.9, -s * 1.05, 0, -s * 0.35)
        path.cubicTo(s * 0.9, -s * 1.05, s * 1.2, -s * 0.1, 0, s * 0.7)
        painter.setPen(QPen(QColor(60, 20, 32, int(col.alpha() * 0.55)), 1.0))
        painter.setBrush(col)
        painter.drawPath(path)

    @staticmethod
    def _draw_drop(painter: QPainter, size: float, col: QColor) -> None:
        s = size * 0.5
        path = QPainterPath()
        path.moveTo(0, -s * 1.15)
        path.cubicTo(s * 0.95, s * 0.15, s * 0.8, s * 1.05, 0, s * 1.05)
        path.cubicTo(-s * 0.8, s * 1.05, -s * 0.95, s * 0.15, 0, -s * 1.15)
        painter.setPen(QPen(QColor(25, 45, 78, int(col.alpha() * 0.6)), 1.0))
        painter.setBrush(col)
        painter.drawPath(path)

    @staticmethod
    def _draw_page(painter: QPainter, size: float, col: QColor, alpha: float) -> None:
        w, h = size * 0.8, size * 1.0
        painter.setPen(QPen(QColor(60, 52, 46, int(alpha * 200)), 1.1))
        painter.setBrush(col)
        painter.drawRoundedRect(QRectF(-w / 2, -h / 2, w, h), 1.5, 1.5)
        line_col = QColor(140, 128, 118, int(alpha * 180))
        painter.setPen(QPen(line_col, 1.0))
        painter.drawLine(QPointF(-w * 0.25, -h * 0.15), QPointF(w * 0.25, -h * 0.15))
        painter.drawLine(QPointF(-w * 0.25, h * 0.12), QPointF(w * 0.2, h * 0.12))
