# Out of Reach — User Manual

## 0. Which Linux does it work on?

| Desktop / distro | What works |
|---|---|
| **Linux Mint Xfce** (tested), Xubuntu, Debian / Fedora / Arch / openSUSE with **Xfce on X11** | Everything |
| **Linux Mint Cinnamon** | Everything; Cinnamon's own panel is set to auto-hide instead of removed |
| GNOME, KDE Plasma, MATE **on X11** | Theme, wallpaper, menu bar, notch, dock and widgets; that desktop's own panels/top bar stay |
| Any desktop on **Wayland** | Theme, wallpaper and login screen only — the shell needs an X11 (Xorg) session |

Setup installs missing parts with **apt, dnf, pacman or zypper**. The Mac login/lock screen needs
**LightDM** (Mint, Xubuntu, most Xfce spins); on GDM or SDDM it is skipped. Only Linux Mint Xfce has been
tested end to end; the others follow the same code paths but have not been tried on real machines.

## 1. Install (one click)

1. Download the repository (green **Code → Download ZIP** on GitHub, or the release zip) and extract it.
2. Double-click **Out of Reach Setup** (`Out of Reach Setup.desktop`). If your file manager asks, choose
   **Trust and launch**.
3. Leave *"Also make the login & lock screen look like a Mac"* ticked if you want that, and
   *"Install Spotify"* if you want the Spotify widget to always have Spotify running. Then click
   **Install everything**.
4. If the computer is missing anything (for example `gir1.2-wnck-3.0` or `python3-pil`), Setup installs
   it first — your system asks for your password once in its own window.

That's it. The installer:
- backs up your whole current desktop (Xfce settings, panels, shortcuts, GTK 4 settings, gsettings)
- removes the Linux panels (Xfce panel is closed at every login; Cinnamon's panel is set to auto-hide)
- hides the desktop icons, applies the theme, icons, cursor, fonts, wallpaper and terminal colours
- starts the shell (menu bar, notch, dock, widgets…) and adds it to autostart
- adds **Out of Reach Setup** to your app menu so you can restore later

From a terminal instead: `bash install-linux.sh` and optionally `sudo bash login-screen-linux.sh`.

![Login screen](screenshots/login.png)

## 2. Restore (one click)

Open **Out of Reach Setup** from the app menu (or the folder) and click **Restore everything**.
Your exact previous panel, theme, wallpaper, desktop icons and shortcuts come back. With the login-screen
box ticked it also puts Mint's original login screen back (asks for your password).

From a terminal: `bash ~/.local/share/outofreach/restore-linux.sh` and
`sudo bash ~/.local/share/outofreach/login-screen-linux.sh --undo`.

## 2b. Settings (in the Setup app)

Open **Out of Reach Setup** → **Settings** tab. Change the size of everything, 12/24-hour clock, tagline,
menu bar hiding, the notch (idle look, hover, live activities, bounce, red glow, weather), the dock (icon
size, magnification, hiding, previews, recent apps), which desktop widgets show, hot corners and the
Spotify background option. Press **Apply** — the shell reloads with your choices. **Reset to defaults**
keeps your pinned dock apps.

## 3. Using it

### Menu bar
- Over the desktop it is transparent. When an app reaches the top of the screen it hides, so only the
  notch stays. Push the pointer to the very top edge (left or right of the notch) to bring it back.
- **Logo menu**: About This Computer, System Settings, App Store, Recent Items, Force Quit, Sleep,
  Restart, Shut Down, Lock Screen, Log Out.
- **App name** (bold): Hide, Hide Others, Show All, Quit. **File / Edit / View** send the usual shortcuts
  to the app you were using. **Window**: Minimize, Zoom, Fill, Center, halves and quarters.
- With a menu open, slide sideways along the bar to open the next menu.
- Right side: tray icons (left-click / right-click work as usual), battery, sound, Bluetooth, Wi-Fi menu,
  Focus moon (when Do Not Disturb is on), Spotlight, Control Center, clock (click for the calendar).

### The notch (Dynamic Island)

![Notch](screenshots/notch.png)

- Hover from any direction to peek; click (or `Super+N`) to open.
- Tabs: **Now Playing** (Spotify card, seek bar, shuffle/repeat, volume) · **Shelf** (drag files onto
  the notch, drag them out into any app) · **Timer** and **Focus 25/5** · **Reminders** · **Quick Notes**
  · **Clipboard** (last 15 copies, memory only).
- It also shows: volume/brightness changes, new songs, charging, low battery, finished downloads, new
  screenshots, Bluetooth devices with battery, Low Power Mode, and orange/green dots when the
  microphone/camera is in use.
- Scroll on the notch to change the volume.
- **Customise it** in its own **Settings tab** (gear icon): idle look (*Camera*, *Time & battery*,
  *Minimal*), open on hover, live activities, bouncy animation, red glow, weather, and which tabs are shown.
  Changes apply instantly. It moves with a springy Dynamic-Island bounce and glows red when
  something pops up.

### Bluetooth devices
While a Bluetooth device is connected, the idle notch shows its icon and battery (the real value the
device reports). The notch's **Devices** tab shows the name, battery ring and when it last reported,
the **sound modes** your headset supports (Music, Music HQ, Calls…), **Use for sound** and **Disconnect**.
Connect / disconnect / low-battery pop-ups appear instantly — only in the notch, not twice.
Noise cancelling (ANC) and EQ use each maker's private protocol, so they stay in the maker's own app.

### Reminders
Type naturally: `call mom at 18:30`, `stretch in 20m`, `tea in 1h`, `pay rent tomorrow 9:00`.
`Super+R` opens the reminder box. A reminder that is less than 15 minutes away counts down in the notch.

### Control Center (`Super+C` or the toggle icon)

![Control Center](screenshots/control-center.png)

Click a module's **name** to open its page; click the **circle** to switch it on or off.
- Wi-Fi: networks, join (asks for the password of new networks), Disconnect, settings
- Bluetooth: devices, connect/disconnect, Scan for Devices (pairs new ones)
- Display: real screen brightness, Night Shift · Sound: volume, output and microphone device
- Quick controls: Airplane Mode, Mic Off, Night Shift, Timer, Mission Control, Calculator
- Focus (Do Not Disturb), Keep Awake, Now Playing, Screenshot, Lock, Settings, Power
Every popup closes when you click anywhere else, or press `Esc`.

### Dock
Magnifies smoothly under the pointer, shows a dot for running apps (dim = minimised), bounces while an
app opens, and bounces with a red badge when an app needs your attention. Hover a running app for **live
window previews** (click one to switch, ✕ to close it). Scroll on an icon to cycle its windows,
Shift+click for a new window. *Show recent apps* (off by default) is in Dock Preferences. Click a running app to switch to it or
cycle its windows; click again to minimise. Right-click for windows, New Window, Keep in Dock,
Move Left/Right, Quit and Dock Preferences. Drop files on an app to open them with it, or on the Trash.
It hides when a window touches it — push the pointer to the bottom edge to bring it back.

### Spotlight, Launchpad, Mission Control

![Spotlight](screenshots/spotlight.png)

- **Spotlight** `Super+Space`: apps, files in your home folder, calculator (`Enter` copies the result),
  actions (Lock, Log Out…), web search.
- **Launchpad**: tap `Super` on its own (or `Super+A`, the grid icon in the dock, the bottom-left corner).
- **Mission Control** `F3` or `Super+Up`: every window on this workspace with live thumbnails.

### Spotify
With Spotify installed (Setup can install it from Flathub), the shell starts it hidden at every login
and quietly restarts it if it quits, so the desktop widget and the notch always have it. Sign in the
first time it opens; Spotify remembers you after that. Turn this off with `"spotify": {"keep_running": false}`.

### Spotify always on the desktop
The desktop widget always shows a player: while Spotify runs it is live; when Spotify is closed it shows
your **last song, paused**, with its cover and position. Press play (or next / previous) and Spotify starts
quietly in the background and continues. If Spotify is closed it is brought back hidden and **paused**
within a few seconds — it never starts playing by itself.
The notch keeps its own main screen (clock, week, Spotify card with **Resume**) and only switches to the
player while music plays, or for five minutes after you pause.

### Desktop widgets
Clock, calendar, system rings (CPU, RAM, disk, battery) and the **Spotify widget** (theme glass card,
big cover, seek bar, **Spotify's own volume** — drag or scroll — and shuffle / previous / play / next /
repeat; "Open Spotify" when nothing plays). The notch's Now Playing tab has the same volume slider. Right-click any widget for options.

### Keyboard shortcuts
| Keys | Action |
|---|---|
| `Super` (tap) / `Super+A` | Launchpad |
| `Super+Space` | Spotlight |
| `Super+C` | Control Center |
| `Super+N` | Open the notch |
| `Super+R` | New reminder |
| `F3` / `Super+Up` | Mission Control |
| `Super+H` / `Super+Q` | Hide / close window |
| `Super+Tab` | Switch windows |
| `Super+←` / `Super+→` | Tile left / right |
| `Super+L` | Lock screen |
| `Ctrl+Alt+Esc` | Force Quit |
| `Shift+Super+3` / `Shift+Super+4` | Screenshot full / area |
| Volume and media keys | shown in the notch |

## 4. Any screen size

Everything sizes itself from your main screen (`"scale": "auto"`): 1366×768 is 1.0, 1920×1080 ≈ 1.4,
2560×1440 ≈ 1.9, 4K is capped at 2.2. To force a size, set `"scale": 1.25` in
`~/.config/outofreach/shell.json` and choose **Reload shell** (right-click any widget).

## 5. Settings (`~/.config/outofreach/shell.json`)

| Key | Meaning |
|---|---|
| `scale` | `"auto"` or a number |
| `clock_24h` | `false` = 12-hour clock (default), `true` = 24-hour |
| `dock.icon_size`, `dock.magnify` | dock icon size (px at scale 1.0) and zoom factor |
| `dock.autohide` | `intelligent`, `always`, `never` |
| `dock.pinned` | list of `.desktop` ids |
| `dock.show_recent`, `dock.previews` | recent apps section, window previews on hover |
| `menubar.autohide` | `smart`, `always`, `never` |
| `menubar.tray_hidden` | tray apps to hide (Control Center already covers Wi-Fi/Bluetooth) |
| `notch.weather`, `notch.weather_city` | weather in the notch (wttr.in) |
| `notch.idle_style` | `camera`, `info` (time & battery), `minimal` |
| `notch.hover_open`, `notch.live`, `notch.bounce`, `notch.glow` | open on hover, live activities, bouncy animation, red glow |
| `notch.tabs` | which tabs show: `media`, `shelf`, `timer`, `remind`, `notes`, `clip` |
| `widgets.enabled` | any of `clock`, `calendar`, `system`, `spotify` |
| `spotify.keep_running` | keep Spotify running hidden in the background (`true`/`false`) |
| `hot_corners` | `launchpad`, `desktop`, `mission`, `spotlight`, `control`, `lock` or `""` |

## 6. Troubleshooting

- **The notch, dock or menu bar vanished** — this should no longer stay that way: the shell runs under a
  small watchdog (`oor-session.sh`) that restarts it within about a second if it ever crashes. If it crashes
  four times in two minutes, the normal Xfce panel comes back so you are never left with an empty screen.
  Details are in `~/.cache/outofreach/shell.log`.
- **Something looks stuck** — right-click a widget → *Reload shell*, or run
  `python3 ~/.local/share/outofreach/shell/oor.py reload`.
- **The login screen is wrong** — press `Ctrl+Alt+F2`, log in, run
  `sudo bash ~/.local/share/outofreach/login-screen-linux.sh --undo`, then `Ctrl+Alt+F7`.
- **Brightness slider does nothing** — your laptop's backlight needs `xfce4-power-manager`
  (installed on Mint by default).
- **Tray icon missing** — some apps only re-add their icon after they restart.

## 7. Rebuilding the assets (developers)

`tools/make_wallpaper.py` (4K wallpaper from the 640 px cover), `tools/make_gtk_theme.py`
(recolours Mint-Y-Dark-Red, adds traffic lights and the notification theme), `tools/make_assets.py`
(menu-bar icons, blurred Launchpad wallpaper). Run them from the repository root; `make_wallpaper.py` expects the original 640 px cover at `tools/source.png`.

---

**Out of Reach** — designed and made by **Syed Mohsin Ali** ([@x-frisky](https://github.com/x-frisky)).  
© 2026 Syed Mohsin Ali (x-frisky). Released under the [MIT licence](../LICENSE): you can use and change it, but keep this copyright notice.
