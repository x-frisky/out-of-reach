#!/usr/bin/env bash
# Out of Reach — © 2026 Syed Mohsin Ali (x-frisky). MIT licence, see LICENSE.
# OUT OF REACH — put your previous Linux desktop back exactly as it was.
set -u
CONF="$HOME/.config/outofreach"
BACKUP="$CONF/backup"
have() { command -v "$1" >/dev/null 2>&1; }
echo "Restoring your previous desktop…"

pkill -f "oor-session[.]sh" 2>/dev/null
pkill -f "oor[.]py" 2>/dev/null
pkill -f "outofreach_[w]idgets[.]py" 2>/dev/null
rm -f "$HOME/.config/autostart/outofreach-shell.desktop" "$HOME/.config/autostart/outofreach-widgets.desktop"
for f in oor-spotlight oor-launchpad oor-control oor-shell outofreach-restore outofreach-widgets outofreach-setup; do
  rm -f "$HOME/.local/share/applications/$f.desktop"
done
# undo software brightness / night shift
if have xrandr; then
  for o in $(xrandr --current | awk '/ connected/{print $1}'); do xrandr --output "$o" --brightness 1 --gamma 1:1:1 2>/dev/null; done
fi

if [ ! -d "$BACKUP" ]; then
  echo "No backup found in $BACKUP — removed the shell only."; exit 0
fi

if [ -f "$BACKUP/xfce4-snapshot.tar.gz" ]; then
  echo "  restoring Xfce settings, panel and shortcuts"
  pgrep -x xfce4-panel >/dev/null && timeout 5 xfce4-panel --quit 2>/dev/null; pkill -x xfce4-panel 2>/dev/null
  pkill -x xfconfd 2>/dev/null; sleep 0.5
  rm -rf "$HOME/.config/xfce4/xfconf/xfce-perchannel-xml" "$HOME/.config/xfce4/panel"
  tar -C "$HOME/.config" -xzf "$BACKUP/xfce4-snapshot.tar.gz"
  sleep 0.3
  setsid -f xfce4-panel >/dev/null 2>&1
  setsid -f xfsettingsd --replace >/dev/null 2>&1
  setsid -f xfwm4 --replace >/dev/null 2>&1
  xfdesktop --reload >/dev/null 2>&1 || setsid -f xfdesktop >/dev/null 2>&1
fi

if have gsettings && [ -f "$BACKUP/gsettings.txt" ]; then
  while IFS=$'\t' read -r schema key val; do
    gsettings set "$schema" "$key" "$val" 2>/dev/null
  done < "$BACKUP/gsettings.txt"
fi

rm -f "$HOME/.config/gtk-4.0/gtk.css" "$HOME/.config/gtk-4.0/assets"
[ -f "$BACKUP/gtk4-gtk.css" ] && cp -a "$BACKUP/gtk4-gtk.css" "$HOME/.config/gtk-4.0/gtk.css"

# theme + icons stay in ~/.themes/OutOfReach and ~/.icons/Papirus-Dark-Red so you can re-pick them later
rm -rf "$BACKUP"
echo "Done. Your previous theme, panel, wallpaper, desktop icons and shortcuts are back."
have notify-send && notify-send "Out of Reach" "Previous desktop restored." 2>/dev/null || true
