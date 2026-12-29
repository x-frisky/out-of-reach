# Out of Reach — a macOS-style makeover for Linux Mint

*by Syed Mohsin Ali ([@x-frisky](https://github.com/x-frisky))*

A deep-red, macOS Tahoe/Golden Gate–style desktop for **Linux Mint (Xfce)**: a transparent menu bar
wrapped around a Dynamic Island notch, a magnifying dock, Spotlight, Launchpad, Control Center,
Mission Control, a Mac-style login/lock screen and a 4K "Out of Reach" wallpaper.
Everything lives in your home folder; nothing needs `sudo` except the optional login screen.

![Out of Reach desktop](docs/screenshots/desktop.png)

| Dynamic Island | Notch settings |
|---|---|
| ![Notch](docs/screenshots/notch.png) | ![Notch settings](docs/screenshots/notch-settings.png) |
| **Control Center** | **Spotlight** |
| ![Control Center](docs/screenshots/control-center.png) | ![Spotlight](docs/screenshots/spotlight.png) |
| **Launchpad** | **Mac login & lock screen** |
| ![Launchpad](docs/screenshots/launchpad.png) | ![Login screen](docs/screenshots/login.png) |

## Install — one click

1. Download and extract this repository (or the release zip).
2. Double-click **Out of Reach Setup** → **Install everything**.

Setup installs anything your computer is missing, backs up your current desktop, removes the Linux
panels and applies everything. Tick *Mac login & lock screen* to change that too (asks for your password).
Works on any screen size — everything scales itself.

## Restore — one click

Open **Out of Reach Setup** (it is in your app menu after installing) → **Restore everything**.

Full instructions, every feature and every shortcut: **[docs/MANUAL.md](docs/MANUAL.md)**.

<details><summary>Terminal instead</summary>

```bash
bash install-linux.sh                       # install
sudo bash login-screen-linux.sh             # optional Mac login screen
bash restore-linux.sh                       # restore
sudo bash login-screen-linux.sh --undo      # Mint's login screen back
```
</details>

## Which Linux does it work on?

| Desktop / distro | What works |
|---|---|
| **Linux Mint Xfce** (tested), Xubuntu, Debian / Fedora / Arch / openSUSE with **Xfce on X11** | Everything |
| **Linux Mint Cinnamon** | Everything; Cinnamon's own panel is set to auto-hide instead of removed |
| GNOME, KDE Plasma, MATE **on X11** | Theme, wallpaper, menu bar, notch, dock and widgets; that desktop's own panels/top bar stay |
| Any desktop on **Wayland** | Theme, wallpaper and login screen only — the shell needs an X11 (Xorg) session |

Setup installs missing parts with **apt, dnf, pacman or zypper**. The Mac login/lock screen needs
**LightDM** (Mint, Xubuntu, most Xfce spins); on GDM or SDDM it is skipped. Only Linux Mint Xfce has been
tested end to end; the others follow the same code paths but have not been tried on real machines.

## What you get

**Menu bar** — replaces the Xfce panel. Transparent over the desktop; when an app reaches the top it
hides so only the notch stays, and slides back (solid black, blended with the notch) when you push the
pointer to the top edge beside the notch.
- Logo menu: About This Computer, System Settings, App Store, Recent Items, Force Quit, Sleep,
  Restart, Shut Down, Lock Screen, Log Out
- Bold app name (Hide, Hide Others, Show All, Quit) · File / Edit / View (sent to the active app) ·
  Window (Minimize, Zoom, Fill, Center, halves and quarters) · Help
- Slide along the bar while a menu is open to switch menus
- Right side: tray apps, battery, sound, Bluetooth, Wi-Fi menu (join networks), Focus moon,
  Spotlight, Control Center, clock (calendar + weather)

**Dynamic Island** — customisable from its own Settings tab (idle look, hover, live activities, bounce, tabs)
- Idle: a small black notch with a camera dot. Opens when the pointer is over it, from any direction.
- Live: album art + visualizer, timer / Focus countdown, next reminder within 15 minutes
- HUD for volume and brightness · pop-ups for new song, charger, low battery, finished downloads,
  new screenshots, Bluetooth devices with battery, Low Power Mode, and orange/green dots when the
  microphone/camera is in use
- Click (or `Super+N`) for tabs: **Now Playing** (Spotify card, shuffle/repeat, seek, volume) ·
  **Shelf** (drag files in and out) · **Timer** + Focus 25/5 Pomodoro (turns on Do Not Disturb) ·
  **Reminders** (“call mom at 18:30”, “stretch in 20m”) · **Quick Notes** · **Clipboard** (memory only)

**Control Center** (`Super+C`) — Wi-Fi, Bluetooth, Focus, Keep Awake, Display (real backlight,
Night Shift), Sound (volume, output and input device), quick controls (Airplane Mode, Mic Off,
Night Shift, Timer, Mission Control, Calculator), Now Playing, screenshot / lock / settings / power.
Click a module's name to open its page. Every popup closes when you click elsewhere.

**Dock** — magnification, running dots, bounce on launch, window cycling, drop files on apps or the
Trash, hides when a window touches it.

**Desktop widgets** — clock, calendar, system rings and a **Spotify widget** with blurred album art,
big cover, seek bar and shuffle / previous / play / next / repeat.

**Also** — Spotlight (`Super+Space`: apps, files, calculator, web), Launchpad (tap `Super`, or `Super+A`),
Mission Control (`F3` / `Super+Up`), edge snapping, Low Power Mode below 20 %, hot corners,
traffic-light window buttons, red dark GTK/window theme, red-folder Papirus icons, desktop widgets
(clock, calendar, system rings).

**Shortcuts** — `Super` Launchpad · `Super+Space` Spotlight · `Super+C` Control Center ·
`Super+N` island · `Super+R` new reminder · `F3`/`Super+Up` Mission Control · `Super+H` hide ·
`Super+Q` close · `Super+L` lock · `Super+←/→` tile · `Ctrl+Alt+Esc` Force Quit ·
`Shift+Super+3/4` screenshots

**Stable** — the shell runs under a watchdog that restarts it within a second if it ever crashes
(log: `~/.cache/outofreach/shell.log`), and slow work (Spotify, Launchpad, file index, weather) is
started after login so the desktop appears straight away.

Settings: `~/.config/outofreach/shell.json` — see the [manual](docs/MANUAL.md#5-settings-configoutofreachshelljson).

## Requirements

An X11 session, Python 3 with GTK 3 + Wnck (`python3-gi`, `gir1.2-wnck-3.0`), PulseAudio or PipeWire
(`pactl`), NetworkManager (`nmcli`), BlueZ (`bluetoothctl`). Setup installs whatever is missing.

## Credits and licences

- GTK/xfwm4 theme is derived from **Mint-Y-Dark-Red** by the Linux Mint team (GPL-3.0).
- Icons build on **Papirus** (GPL-3.0) when installed; the cursor is **Bibata** (GPL-3.0) when installed.
- The wallpaper is based on the "Out of Reach" cover art; it belongs to its owner and is included for personal use only.
- Everything else in this repository: MIT.

---

**Out of Reach** — designed and made by **Syed Mohsin Ali** ([@x-frisky](https://github.com/x-frisky)).  
© 2026 Syed Mohsin Ali (x-frisky). Released under the [MIT licence](LICENSE): you can use and change it, but keep this copyright notice.
