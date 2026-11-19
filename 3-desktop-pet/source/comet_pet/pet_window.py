"""Main transparent desktop pet window, physics engine, and behavior state machine
for Comet the Desktop Fox.
"""

from __future__ import annotations

import math
import random
import time
from collections import deque
from enum import Enum, auto
from typing import Callable, Optional

from PySide6.QtCore import QPoint, QPointF, QRect, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QGuiApplication, QMouseEvent, QPainter, QScreen
from PySide6.QtWidgets import QWidget

from .clipboard_brain import ClipboardReaction
from .overlay_window import OverlayWindow
from .particles import ParticleSystem
from .sounds import SoundEffects
from .sprite_bank import SpriteBank
from .win32_helper import (
    apply_pet_window_styles,
    ensure_topmost,
    get_system_idle_seconds,
    handle_no_activate_native_event,
)


class PetState(Enum):
    IDLE = auto()
    WALK = auto()
    GRABBED = auto()
    THROWN = auto()
    SLEEP = auto()
    EAT = auto()
    PETTED = auto()
    REACT = auto()


class PetWindow(QWidget):
    """Frameless, topmost, never-focus-stealing, per-pixel click-through desktop pet."""

    state_changed = Signal(str)
    context_menu_requested = Signal(QPoint)

    WIN_SIZE = 148          # Logical window size (clean padding for squash/stretch & tilt)
    SPRITE_DRAW_SIZE = 132  # Rendered fox size inside window
    BASELINE_RATIO = 246.0 / 256.0  # Matches normalized sprite paw baseline

    GRAVITY = 2150.0        # px/s^2
    AIR_DRAG = 0.992
    WALL_BOUNCE = 0.62
    FLOOR_BOUNCE = 0.42
    MAX_THROW_SPEED = 1850.0

    def __init__(
        self,
        sprites: SpriteBank,
        overlay: OverlayWindow,
        particles: ParticleSystem,
        sounds: SoundEffects,
        idle_sleep_seconds: float = 60.0,
    ) -> None:
        super().__init__(None)
        self.sprites = sprites
        self.overlay = overlay
        self.particles = particles
        self.sounds = sounds
        self.idle_sleep_seconds = max(1.0, float(idle_sleep_seconds))

        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setFixedSize(self.WIN_SIZE, self.WIN_SIZE)
        self.setCursor(Qt.CursorShape.OpenHandCursor)

        # Physics coordinates: (self.px, self.py) = top-left of PetWindow in global desktop coords
        self.px: float = 300.0
        self.py: float = 800.0
        self.vx: float = 0.0
        self.vy: float = 0.0

        # State machine
        self.state: PetState = PetState.IDLE
        self.facing_right: bool = True
        self.current_pose: str = "idle_1"
        self.manual_sleep: bool = False
        self.snacks_eaten: int = 0

        # Timers & animation accumulators
        self._state_timer: float = 0.0
        self._state_duration: float = 2.0
        self._walk_speed: float = 95.0
        self._walk_frame_acc: float = 0.0
        self._walk_idx: int = 0
        self._blink_timer: float = random.uniform(2.5, 5.0)
        self._blinking: bool = False
        self._breath_t: float = 0.0
        self._zzz_acc: float = 0.0
        self._crumb_acc: float = 0.0
        self._trail_acc: float = 0.0
        self._topmost_acc: float = 0.0
        self._wake_active_acc: float = 0.0
        self._last_activity_anchor: float = time.perf_counter()  # Prevents instant sleep on launch/wake

        # Squash-and-stretch + tilt spring
        self._scale_x: float = 1.0
        self._scale_y: float = 1.0
        self._angle_deg: float = 0.0
        self._dangle_angle: float = 0.0
        self._dangle_vel: float = 0.0

        # Drag / toss tracking
        self._drag_offset = QPointF(0.0, 0.0)
        self._press_global = QPointF(0.0, 0.0)
        self._press_time: float = 0.0
        self._drag_moved_max: float = 0.0
        self._drag_samples: deque[tuple[float, float, float]] = deque(maxlen=10)
        self._last_drag_x: float = 0.0
        self._was_big_throw: bool = False

        # Clipboard reaction state
        self._reaction_pose: str = "react_link"

        # Place on primary taskbar
        self.snap_to_primary_taskbar(announce=False)

        # 60 FPS main simulation timer
        self._last_tick = time.perf_counter()
        self._timer = QTimer(self)
        self._timer.setInterval(16)
        self._timer.timeout.connect(self._tick)
        self._timer.start()

    # --- Win32 non-activating hooks ---

    def showEvent(self, event) -> None:
        super().showEvent(event)
        apply_pet_window_styles(int(self.winId()))

    def nativeEvent(self, eventType, message):
        handled, result = handle_no_activate_native_event(message)
        if handled:
            return True, result
        return super().nativeEvent(eventType, message)

    # --- Geometry & Screen / Taskbar helpers ---

    def _current_screen(self) -> QScreen:
        cx = int(self.px + self.WIN_SIZE / 2)
        cy = int(self.py + self.WIN_SIZE / 2)
        screen = QGuiApplication.screenAt(QPoint(cx, cy))
        if screen is not None:
            return screen
        return QGuiApplication.primaryScreen()

    def _virtual_bounds(self) -> QRect:
        screens = QGuiApplication.screens()
        if not screens:
            return QRect(0, 0, 1920, 1080)
        rect = QRect(screens[0].geometry())
        for s in screens[1:]:
            rect = rect.united(s.geometry())
        return rect

    def _floor_y_for_screen(self, screen: QScreen) -> float:
        """Top edge of the taskbar on `screen` (paws rest naturally right on top of taskbar)."""
        avail = screen.availableGeometry()
        return float(avail.bottom() + 1)

    def _window_y_for_floor(self, floor_y: float) -> float:
        # Sprite bottom padding inside window:
        # sprite top offset = (WIN_SIZE - SPRITE_DRAW_SIZE) / 2
        # paws inside sprite = SPRITE_DRAW_SIZE * BASELINE_RATIO
        top_margin = (self.WIN_SIZE - self.SPRITE_DRAW_SIZE) / 2.0
        paws_offset_in_win = top_margin + self.SPRITE_DRAW_SIZE * self.BASELINE_RATIO
        # Rest paws 3px onto the taskbar top bezel so Comet visibly stands ON the taskbar
        return floor_y - paws_offset_in_win + 3.0

    def _pet_feet_y(self) -> float:
        top_margin = (self.WIN_SIZE - self.SPRITE_DRAW_SIZE) / 2.0
        return self.py + top_margin + self.SPRITE_DRAW_SIZE * self.BASELINE_RATIO - 3.0

    def _pet_center_x(self) -> float:
        return self.px + self.WIN_SIZE / 2.0

    def _pet_head_y(self) -> float:
        if self.state == PetState.SLEEP or self.current_pose == "react_longtext":
            return self.py + self.WIN_SIZE * 0.44
        return self.py + self.WIN_SIZE * 0.16

    def snap_to_primary_taskbar(self, announce: bool = True) -> None:
        screen = QGuiApplication.primaryScreen()
        avail = screen.availableGeometry()
        floor_y = self._floor_y_for_screen(screen)
        self.px = float(avail.left() + int(avail.width() * 0.68) - self.WIN_SIZE // 2)
        self.py = self._window_y_for_floor(floor_y)
        self.vx = 0.0
        self.vy = 0.0
        self._angle_deg = 0.0
        self.move(int(round(self.px)), int(round(self.py)))
        if announce:
            self.manual_sleep = False
            self._enter_state(PetState.PETTED, duration=2.2)
            self._trigger_squash(1.16, 0.86)
            self.particles.spawn_hearts(self._pet_center_x(), self._pet_head_y() + 10, count=3)
            self.overlay.show_bubble("Reporting for taskbar duty!", kind="info", duration_s=2.8)
            self.sounds.play("chirp")

    # --- External actions (Tray / Clipboard) ---

    def feed(self) -> None:
        """Feed Comet a crispy golden fish biscuit from the tray."""
        self.manual_sleep = False
        self._last_activity_anchor = time.perf_counter()
        # Ensure Comet is grounded on taskbar if currently mid-air
        if self.state in (PetState.THROWN, PetState.GRABBED):
            floor_y = self._floor_y_for_screen(self._current_screen())
            self.py = self._window_y_for_floor(floor_y)
            self.vx = 0.0
            self.vy = 0.0
        self.snacks_eaten += 1
        self._crumb_acc = 0.0
        self._enter_state(PetState.EAT, duration=3.6)
        self._trigger_squash(1.14, 0.88)
        self.sounds.play("munch")
        self.overlay.show_bubble(
            random.choice([
                "Ooh, a crispy fish biscuit! Nom nom!",
                "Snack time! Best human ever!",
                "Munch munch... 10/10 pastry!",
                "Cronch! Fueling up my tail wag!",
            ]),
            kind="feed",
            duration_s=3.4,
        )

    def put_to_sleep(self, manual: bool = True) -> None:
        """Curl Comet up to sleep on the taskbar."""
        self.manual_sleep = manual
        if self.state == PetState.SLEEP:
            return
        floor_y = self._floor_y_for_screen(self._current_screen())
        self.py = self._window_y_for_floor(floor_y)
        self.vx = 0.0
        self.vy = 0.0
        self._angle_deg = 0.0
        self._zzz_acc = 0.6
        self._enter_state(PetState.SLEEP, duration=999999.0)
        self._trigger_squash(1.15, 0.85)
        self.sounds.play("sleep")
        if manual:
            self.overlay.show_bubble(
                random.choice([
                    "Nighty night... *curls into donut*",
                    "Power-saving fox mode engaged...",
                    "Five more minutes on the taskbar...",
                ]),
                kind="sleep",
                duration_s=2.6,
            )
        else:
            self.overlay.show_bubble(
                random.choice([
                    "*yawn* Everything's so quiet... nap time...",
                    "Nobody moved... curling up for a quick snooze...",
                ]),
                kind="sleep",
                duration_s=2.8,
            )

    def wake_up(self, reason: str = "manual") -> None:
        """Wake Comet up refreshed."""
        self.manual_sleep = False
        self._last_activity_anchor = time.perf_counter()
        if self.state != PetState.SLEEP:
            return
        self._enter_state(PetState.PETTED if reason == "manual" else PetState.IDLE, duration=2.0)
        self._trigger_squash(0.88, 1.16)
        self.sounds.play("chirp")
        if reason == "manual":
            self.overlay.show_bubble(
                random.choice([
                    "*big stretch* I'm awake! What'd I miss?",
                    "Good morning! Ready to inspect clipboards!",
                ]),
                kind="info",
                duration_s=2.8,
            )
        elif reason == "activity":
            self.overlay.show_bubble(
                random.choice([
                    "*yawn* Oh, you're back!",
                    "Ears up! Back in action!",
                ]),
                kind="info",
                duration_s=2.4,
            )

    def react_to_clipboard(self, reaction: ClipboardReaction) -> None:
        """Trigger a funny animated reaction to copied link, number, code, or long text."""
        if self.state == PetState.GRABBED:
            return
        self.manual_sleep = False
        self._last_activity_anchor = time.perf_counter()

        # Ground gently if mid-air so the reaction reads cleanly
        if self.state == PetState.THROWN:
            floor_y = self._floor_y_for_screen(self._current_screen())
            self.py = self._window_y_for_floor(floor_y)
            self.vx = 0.0
            self.vy = 0.0

        self._reaction_pose = reaction.pose
        self._angle_deg = 0.0
        self._enter_state(PetState.REACT, duration=reaction.duration_s)
        self._trigger_squash(0.86, 1.18)
        self.sounds.play("react")
        self.particles.spawn_reaction_burst(
            reaction.particle_kind,
            self._pet_center_x(),
            self._pet_head_y() + 14.0,
        )
        self.overlay.show_bubble(
            reaction.message,
            kind=reaction.category,
            duration_s=reaction.duration_s,
        )

    # --- Internal state transitions ---

    def _enter_state(self, new_state: PetState, duration: float = 3.0) -> None:
        self.state = new_state
        self._state_timer = 0.0
        self._state_duration = duration
        if new_state == PetState.WALK:
            self._walk_speed = random.uniform(86.0, 118.0)
            self._walk_frame_acc = 0.0
        elif new_state == PetState.IDLE:
            self.vx = 0.0
            self.vy = 0.0
            self._angle_deg = 0.0
        elif new_state == PetState.GRABBED:
            self.vx = 0.0
            self.vy = 0.0
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
        else:
            self.setCursor(Qt.CursorShape.OpenHandCursor)

        self.state_changed.emit(new_state.name.lower())

    def _trigger_squash(self, sx: float, sy: float) -> None:
        self._scale_x = sx
        self._scale_y = sy

    # --- Mouse interactions (grab, toss, gentle pet, right-click menu) ---

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.RightButton:
            self.context_menu_requested.emit(event.globalPosition().toPoint())
            event.accept()
            return

        if event.button() == Qt.MouseButton.LeftButton:
            self.manual_sleep = False
            self._last_activity_anchor = time.perf_counter()
            gpos = event.globalPosition()
            self._press_global = QPointF(gpos)
            self._press_time = time.perf_counter()
            self._drag_moved_max = 0.0
            # Hold gently by the upper scruff area for adorable dangling alignment
            self._drag_offset = QPointF(gpos.x() - self.px, gpos.y() - self.py)
            self._last_drag_x = gpos.x()
            self._dangle_angle = 0.0
            self._dangle_vel = 0.0
            self._drag_samples.clear()
            self._drag_samples.append((self._press_time, gpos.x(), gpos.y()))

            self._enter_state(PetState.GRABBED, duration=999999.0)
            self._trigger_squash(0.88, 1.14)
            self.sounds.play("grab")
            self.grabMouse()
            event.accept()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self.state != PetState.GRABBED:
            return
        gpos = event.globalPosition()
        now = time.perf_counter()

        dx_from_press = gpos.x() - self._press_global.x()
        dy_from_press = gpos.y() - self._press_global.y()
        dist = math.hypot(dx_from_press, dy_from_press)
        if dist > self._drag_moved_max:
            self._drag_moved_max = dist

        # Pendulum impulse from cursor horizontal movement
        step_dx = gpos.x() - self._last_drag_x
        self._last_drag_x = gpos.x()
        self._dangle_vel += max(-30.0, min(30.0, -step_dx * 1.45))

        # Gently slide hold point toward upper scruff once dragging starts
        target_ox = self.WIN_SIZE * 0.50
        target_oy = self.WIN_SIZE * 0.24
        self._drag_offset = QPointF(
            self._drag_offset.x() + (target_ox - self._drag_offset.x()) * 0.22,
            self._drag_offset.y() + (target_oy - self._drag_offset.y()) * 0.22,
        )

        self.px = gpos.x() - self._drag_offset.x()
        self.py = gpos.y() - self._drag_offset.y()

        if abs(step_dx) > 1.5:
            self.facing_right = step_dx > 0

        self._drag_samples.append((now, gpos.x(), gpos.y()))
        self.move(int(round(self.px)), int(round(self.py)))
        event.accept()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() != Qt.MouseButton.LeftButton or self.state != PetState.GRABBED:
            return
        self.releaseMouse()
        now = time.perf_counter()
        held_s = now - self._press_time

        # Gentle quick tap on Comet = pet!
        if self._drag_moved_max < 7.0 and held_s < 0.28:
            floor_y = self._floor_y_for_screen(self._current_screen())
            self.py = self._window_y_for_floor(floor_y)
            self._angle_deg = 0.0
            self._enter_state(PetState.PETTED, duration=2.2)
            self._trigger_squash(1.16, 0.86)
            self.sounds.play("chirp")
            self.particles.spawn_hearts(self._pet_center_x(), self._pet_head_y() + 10.0, count=5)
            self.overlay.show_bubble(
                random.choice([
                    "Hehe, right behind the ears!",
                    "Mrrp! Needed that pet!",
                    "*happy fox noises*",
                    "Certified good desktop fox!",
                ]),
                kind="pet",
                duration_s=2.4,
            )
            event.accept()
            return

        # Compute flick / toss velocity from recent ~85ms sample window
        vx, vy = 0.0, 0.0
        if len(self._drag_samples) >= 2:
            t_end, x_end, y_end = self._drag_samples[-1]
            chosen = self._drag_samples[0]
            for sample in reversed(self._drag_samples):
                if t_end - sample[0] >= 0.035:
                    chosen = sample
                    break
            dt = max(0.012, t_end - chosen[0])
            if now - t_end < 0.12:
                vx = (x_end - chosen[1]) / dt
                vy = (y_end - chosen[2]) / dt

        speed = math.hypot(vx, vy)
        if speed > self.MAX_THROW_SPEED:
            ratio = self.MAX_THROW_SPEED / speed
            vx *= ratio
            vy *= ratio

        self.vx = vx
        self.vy = vy
        if abs(vx) > 25.0:
            self.facing_right = vx > 0

        self._was_big_throw = speed > 420.0
        self._trail_acc = 0.0
        self._enter_state(PetState.THROWN, duration=20.0)
        if self._was_big_throw:
            self.overlay.show_bubble(
                random.choice([
                    "Wheeeee!!",
                    "To the cloud!!",
                    "Comet liftoff!",
                    "Whoa—watch the ears!",
                ]),
                kind="info",
                duration_s=1.8,
            )
        event.accept()

    # --- 60 FPS main simulation tick ---

    def _tick(self) -> None:
        now = time.perf_counter()
        dt = min(0.05, max(0.001, now - self._last_tick))
        self._last_tick = now

        self._state_timer += dt
        self._breath_t += dt

        # Spring squash/stretch smoothly back to (1.0, 1.0)
        spring = min(1.0, dt * 13.0)
        self._scale_x += (1.0 - self._scale_x) * spring
        self._scale_y += (1.0 - self._scale_y) * spring

        # Periodic gentle topmost assertion (keeps Comet visibly above Windows 11 taskbar)
        self._topmost_acc += dt
        if self._topmost_acc >= 1.25:
            self._topmost_acc = 0.0
            ensure_topmost(int(self.winId()))
            self.overlay.ensure_above_taskbar()

        # Check system idle -> auto-sleep after 60s of touching nothing
        self._update_idle_sleep(dt, now)

        # Update active state behavior
        if self.state == PetState.IDLE:
            self._update_idle(dt)
        elif self.state == PetState.WALK:
            self._update_walk(dt)
        elif self.state == PetState.GRABBED:
            self._update_grabbed(dt)
        elif self.state == PetState.THROWN:
            self._update_thrown(dt)
        elif self.state == PetState.SLEEP:
            self._update_sleep(dt)
        elif self.state == PetState.EAT:
            self._update_eat(dt)
        elif self.state == PetState.PETTED:
            self._update_petted(dt)
        elif self.state == PetState.REACT:
            self._update_react(dt)

        # Update particles & click-through overlay
        self.particles.update(dt)
        screen = self._current_screen()
        floor_y = self._floor_y_for_screen(screen)
        shadow_factor = 1.15 if self.state == PetState.SLEEP or self.current_pose == "react_longtext" else 1.0
        self.overlay.sync_to_pet(
            pet_cx=self._pet_center_x(),
            pet_bottom_y=self._pet_feet_y(),
            pet_head_y=self._pet_head_y(),
            floor_y=floor_y,
            shadow_width_factor=shadow_factor,
            dt=dt,
        )

        self.move(int(round(self.px)), int(round(self.py)))
        self.update()

    def _update_idle_sleep(self, dt: float, now: float) -> None:
        sys_idle = get_system_idle_seconds()
        effective_idle = min(sys_idle, max(0.0, now - self._last_activity_anchor))

        if self.state in (PetState.IDLE, PetState.WALK):
            if effective_idle >= self.idle_sleep_seconds:
                self.put_to_sleep(manual=False)
        elif self.state == PetState.SLEEP and not self.manual_sleep:
            # Auto-slept due to inactivity -> wake softly when the user comes back
            if sys_idle < 0.8 and self._state_timer > 1.5:
                self._wake_active_acc += dt
                if self._wake_active_acc >= 0.25:
                    self._wake_active_acc = 0.0
                    self.wake_up(reason="activity")
            else:
                self._wake_active_acc = 0.0

    def _update_idle(self, dt: float) -> None:
        screen = self._current_screen()
        floor_y = self._floor_y_for_screen(screen)
        self.py = self._window_y_for_floor(floor_y)
        self._angle_deg *= max(0.0, 1.0 - dt * 12.0)

        # Natural blinking
        self._blink_timer -= dt
        if self._blink_timer <= 0.0:
            if not self._blinking:
                self._blinking = True
                self._blink_timer = 0.14
            else:
                self._blinking = False
                self._blink_timer = random.uniform(2.6, 5.2)

        self.current_pose = "idle_blink" if self._blinking else "idle_1"

        if self._state_timer >= self._state_duration:
            avail = screen.availableGeometry()
            # Choose direction biased away from edges
            margin = 140
            if self.px < avail.left() + margin:
                self.facing_right = True
            elif self.px + self.WIN_SIZE > avail.right() - margin:
                self.facing_right = False
            elif random.random() < 0.55:
                self.facing_right = not self.facing_right

            self._enter_state(PetState.WALK, duration=random.uniform(2.2, 5.8))

    def _update_walk(self, dt: float) -> None:
        screen = self._current_screen()
        avail = screen.availableGeometry()
        floor_y = self._floor_y_for_screen(screen)

        direction = 1.0 if self.facing_right else -1.0
        self.px += direction * self._walk_speed * dt

        # Stay cleanly along the current monitor's taskbar
        min_x = float(avail.left() + 12)
        max_x = float(avail.right() - self.WIN_SIZE - 12)
        if self.px <= min_x:
            self.px = min_x
            self.facing_right = True
        elif self.px >= max_x:
            self.px = max_x
            self.facing_right = False

        # Walk animation cycle (walk_1 -> walk_2 -> walk_3 -> walk_2)
        cycle = ("walk_1", "walk_2", "walk_3", "walk_2")
        self._walk_frame_acc += dt * (self._walk_speed / 12.0)
        self._walk_idx = int(self._walk_frame_acc) % len(cycle)
        self.current_pose = cycle[self._walk_idx]

        # Gentle bouncy trot gait
        bob = abs(math.sin(self._walk_frame_acc * math.pi * 0.5)) * 4.2
        self.py = self._window_y_for_floor(floor_y) - bob
        self._angle_deg = math.sin(self._walk_frame_acc * math.pi * 0.5) * 2.4 * direction

        if self._state_timer >= self._state_duration:
            self._enter_state(PetState.IDLE, duration=random.uniform(1.6, 4.0))

    def _update_grabbed(self, dt: float) -> None:
        self.current_pose = "grabbed"
        # Damped pendulum physics while dangling from cursor
        stiffness = 78.0
        damping = 7.5
        acc = -stiffness * self._dangle_angle - damping * self._dangle_vel
        self._dangle_vel += acc * dt
        self._dangle_angle += self._dangle_vel * dt
        self._dangle_angle = max(-34.0, min(34.0, self._dangle_angle))
        self._angle_deg = self._dangle_angle

    def _update_thrown(self, dt: float) -> None:
        self.current_pose = "thrown"
        self.vy += self.GRAVITY * dt
        self.vx *= self.AIR_DRAG
        self.px += self.vx * dt
        self.py += self.vy * dt

        speed = math.hypot(self.vx, self.vy)

        # Comet star trail when soaring!
        if speed > 360.0:
            self._trail_acc += dt
            if self._trail_acc >= 0.032:
                self._trail_acc = 0.0
                tail_x = self._pet_center_x() - (22.0 if self.facing_right else -22.0)
                self.particles.spawn_comet_trail(tail_x, self.py + self.WIN_SIZE * 0.52)

        # Tilt subtly along velocity vector
        target_angle = max(-28.0, min(28.0, self.vy * 0.025 * (1.0 if self.facing_right else -1.0)))
        self._angle_deg += (target_angle - self._angle_deg) * min(1.0, dt * 10.0)

        # Bounce off outer virtual desktop walls & ceiling
        vbounds = self._virtual_bounds()
        min_x = float(vbounds.left())
        max_x = float(vbounds.right() - self.WIN_SIZE)
        min_y = float(vbounds.top())

        bounced_wall = False
        if self.px < min_x:
            self.px = min_x
            self.vx = abs(self.vx) * self.WALL_BOUNCE
            self.facing_right = True
            bounced_wall = True
        elif self.px > max_x:
            self.px = max_x
            self.vx = -abs(self.vx) * self.WALL_BOUNCE
            self.facing_right = False
            bounced_wall = True

        if self.py < min_y:
            self.py = min_y
            self.vy = abs(self.vy) * self.WALL_BOUNCE
            bounced_wall = True

        if bounced_wall:
            self._trigger_squash(0.80, 1.22)
            self.sounds.play("bounce")
            self.particles.spawn_dust(self._pet_center_x(), self.py + self.WIN_SIZE * 0.5, count=4)

        # Check landing on current monitor's taskbar floor
        screen = self._current_screen()
        floor_y = self._floor_y_for_screen(screen)
        land_y = self._window_y_for_floor(floor_y)

        if self.py >= land_y:
            self.py = land_y
            impact_vy = abs(self.vy)
            if impact_vy > 270.0:
                # Bouncy cartoon rebound!
                self.vy = -impact_vy * self.FLOOR_BOUNCE
                self.vx *= 0.72
                self._trigger_squash(1.26, 0.76)
                self.sounds.play("bounce")
                self.particles.spawn_dust(self._pet_center_x(), floor_y, count=7)
            else:
                # Settle neatly on the taskbar!
                self.vx = 0.0
                self.vy = 0.0
                self._angle_deg = 0.0
                self._trigger_squash(1.16, 0.86)
                self.particles.spawn_dust(self._pet_center_x(), floor_y, count=5)
                if self._was_big_throw:
                    self._was_big_throw = False
                    self._enter_state(PetState.PETTED, duration=1.6)
                    self.overlay.show_bubble(
                        random.choice([
                            "10/10 landing! Judges agree!",
                            "My tail is still catching up!",
                            "Again! Again!",
                            "Nailed the taskbar dismount!",
                        ]),
                        kind="info",
                        duration_s=2.4,
                    )
                else:
                    self._enter_state(PetState.IDLE, duration=random.uniform(1.4, 3.0))

    def _update_sleep(self, dt: float) -> None:
        screen = self._current_screen()
        floor_y = self._floor_y_for_screen(screen)
        self.py = self._window_y_for_floor(floor_y)
        self._angle_deg = 0.0

        # Alternate softly between sleep_1 & sleep_2 for gentle breathing motion
        self.current_pose = "sleep_1" if int(self._state_timer / 1.45) % 2 == 0 else "sleep_2"

        self._zzz_acc += dt
        if self._zzz_acc >= 1.25:
            self._zzz_acc = 0.0
            nose_x = self._pet_center_x() + (18.0 if self.facing_right else -18.0)
            self.particles.spawn_zzz(nose_x, self._pet_head_y() + 6.0)

    def _update_eat(self, dt: float) -> None:
        screen = self._current_screen()
        floor_y = self._floor_y_for_screen(screen)
        self.py = self._window_y_for_floor(floor_y)
        self._angle_deg = math.sin(self._state_timer * 9.0) * 1.6

        # Chomp enthusiastically between eat_1 and eat_2
        self.current_pose = "eat_1" if int(self._state_timer * 3.8) % 2 == 0 else "eat_2"

        self._crumb_acc += dt
        if self._crumb_acc >= 0.45:
            self._crumb_acc = 0.0
            mouth_x = self._pet_center_x() + (14.0 if self.facing_right else -14.0)
            self.particles.spawn_crumbs(mouth_x, self.py + self.WIN_SIZE * 0.48, count=4)
            if self._state_timer < self._state_duration - 0.6:
                self.sounds.play("munch")

        if self._state_timer >= self._state_duration:
            self._enter_state(PetState.PETTED, duration=1.8)
            self._trigger_squash(1.12, 0.90)
            self.sounds.play("chirp")
            self.particles.spawn_hearts(self._pet_center_x(), self._pet_head_y() + 12.0, count=5)

    def _update_petted(self, dt: float) -> None:
        screen = self._current_screen()
        floor_y = self._floor_y_for_screen(screen)
        self.py = self._window_y_for_floor(floor_y)
        self.current_pose = "happy_pet"
        self._angle_deg = math.sin(self._state_timer * 7.0) * 2.0

        if self._state_timer >= self._state_duration:
            self._enter_state(PetState.IDLE, duration=random.uniform(1.6, 3.2))

    def _update_react(self, dt: float) -> None:
        screen = self._current_screen()
        floor_y = self._floor_y_for_screen(screen)
        self.py = self._window_y_for_floor(floor_y)
        self.current_pose = self._reaction_pose

        if self._reaction_pose == "react_longtext":
            # Comical tiny overwhelmed tremble for the first second!
            shake = math.sin(self._state_timer * 36.0) * max(0.0, 1.0 - self._state_timer / 1.4) * 2.2
            self._angle_deg = shake
        elif self._reaction_pose == "react_link":
            self._angle_deg = math.sin(self._state_timer * 4.0) * 2.0
        else:
            self._angle_deg = 0.0

        if self._state_timer >= self._state_duration:
            self._enter_state(PetState.IDLE, duration=random.uniform(1.5, 3.2))

    # --- Rendering ---

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

        pm = self.sprites.get(self.current_pose, self.facing_right)

        # Subtle organic breathing scale when resting/idling/sleeping
        breath_sx, breath_sy = 1.0, 1.0
        if self.state == PetState.SLEEP:
            b = math.sin(self._breath_t * 2.1) * 0.028
            breath_sx = 1.0 + b
            breath_sy = 1.0 - b * 0.85
        elif self.state in (PetState.IDLE, PetState.PETTED):
            b = math.sin(self._breath_t * 3.0) * 0.014
            breath_sx = 1.0 - b * 0.6
            breath_sy = 1.0 + b

        sx = self._scale_x * breath_sx
        sy = self._scale_y * breath_sy

        # Anchor scale/rotation around paws for grounded states, center for mid-air states
        if self.state in (PetState.GRABBED, PetState.THROWN):
            pivot = QPointF(self.WIN_SIZE * 0.5, self.WIN_SIZE * (0.24 if self.state == PetState.GRABBED else 0.5))
        else:
            top_margin = (self.WIN_SIZE - self.SPRITE_DRAW_SIZE) / 2.0
            pivot = QPointF(self.WIN_SIZE * 0.5, top_margin + self.SPRITE_DRAW_SIZE * self.BASELINE_RATIO)

        painter.save()
        painter.translate(pivot)
        if abs(self._angle_deg) > 0.05:
            painter.rotate(self._angle_deg)
        painter.scale(sx, sy)
        painter.translate(-pivot)

        margin = (self.WIN_SIZE - self.SPRITE_DRAW_SIZE) / 2.0
        target = QRectF(margin, margin, self.SPRITE_DRAW_SIZE, self.SPRITE_DRAW_SIZE)
        painter.drawPixmap(target, pm, QRectF(pm.rect()))
        painter.restore()
        painter.end()
