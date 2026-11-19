# Comet — Your Windows 11 Desktop Fox

**Comet** is a playful, 100% offline Windows 11 desktop companion who lives on top of all your windows, trots along your taskbar, reacts to what you copy, and never gets in your way.

## Features

- **Walks along the taskbar** — Trots naturally along your Windows 11 taskbar with smooth animations, organic blinking, and multi-monitor support.
- **Grab, pet, & toss** — Quick-click to pet Comet, or grab and fling Comet across the screen with gravity, comet-star trails, wall bounces, and squash-and-stretch taskbar landings.
- **Auto-sleep after 1 minute** — Curls into a cozy fox donut with floating `Zzz` if you touch nothing for 60 seconds, and wakes gently when you come back.
- **Funny clipboard reactions** — Notices when you copy a **link**, a **number**, **code**, or **long text**, and reacts with dedicated poses, particle effects, and witty quips (100% locally, never echoing sensitive text).
- **System Tray controls** — Right-click the tray icon (or Comet directly) to **Feed**, **Put to sleep** / **Wake up**, call Comet back to the taskbar, toggle subtle sound effects or clipboard reactions, or **Exit**.
- **Click-through & zero focus theft** — Pixels next to Comet pass mouse clicks directly to whatever window is underneath, and clicking or dragging Comet never steals keyboard focus from your active app.
- **100% Offline** — Zero network calls and zero external services at runtime.

## Run

```powershell
python pet.py
```

Optional flags:

- `python pet.py --mute` — Start with sound effects muted
- `python pet.py --idle-timeout 60` — Customize inactivity sleep timeout in seconds (default: `60`)
