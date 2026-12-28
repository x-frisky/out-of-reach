#!/usr/bin/env bash
# Out of Reach — © 2026 Syed Mohsin Ali (x-frisky). MIT licence, see LICENSE.
# OUT OF REACH — macOS-style login + lock screen (Linux Mint / LightDM).
# On Mint the lock screen IS the login screen (light-locker), so this changes both.
# Needs administrator rights:      sudo bash login-screen-linux.sh
# Undo (back to Mint's greeter):   sudo bash login-screen-linux.sh --undo
set -eu
HERE="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"
if [ -n "${PKEXEC_UID:-}" ]; then USER_NAME="$(id -nu "$PKEXEC_UID")"
else USER_NAME="${SUDO_USER:-$(logname 2>/dev/null || echo "$USER")}"; fi
USER_HOME="$(getent passwd "$USER_NAME" | cut -d: -f6)"
BG_DIR=/usr/share/backgrounds/outofreach
THEME_DST=/usr/share/themes/OutOfReach-Greeter
CONF_SEAT=/etc/lightdm/lightdm.conf.d/90-outofreach.conf
CONF_GREETER=/etc/lightdm/lightdm-gtk-greeter.conf.d/zz-outofreach.conf   # must sort after Mint's 99_linuxmint.conf

[ "$(id -u)" = 0 ] || { echo "Run me with sudo:  sudo bash $0"; exit 1; }

if [ "${1:-}" = "--undo" ]; then
  rm -f "$CONF_SEAT" "$CONF_GREETER" /etc/lightdm/lightdm-gtk-greeter.conf.d/90-outofreach.conf
  echo "Login screen is back to Mint's default. It applies at the next lock/login."
  exit 0
fi

# the pack can be run from the zip folder or from the installed copy
THEME_SRC="$HERE/linux/themes/OutOfReach"; [ -d "$THEME_SRC" ] || THEME_SRC="$USER_HOME/.themes/OutOfReach"
GDIR="$HERE/linux/greeter"; [ -d "$GDIR" ] || GDIR="$HERE/greeter"
CSS="$GDIR/greeter.css"
WALL="$HERE/wallpaper/out-of-reach-4k.jpg"; [ -f "$WALL" ] || WALL="$USER_HOME/Pictures/OutOfReach/out-of-reach-4k.jpg"
for f in "$THEME_SRC" "$CSS" "$WALL"; do [ -e "$f" ] || { echo "Missing $f — run install-linux.sh first."; exit 1; }; done

if ! command -v lightdm >/dev/null 2>&1; then
  echo "This computer does not use LightDM (it probably uses GDM or SDDM), so the Mac login screen is skipped."
  echo "Everything else from Out of Reach works normally."
  exit 0
fi
echo "▌ Installing lightdm-gtk-greeter (your current greeter stays installed as a fallback)"
if [ ! -e /usr/sbin/lightdm-gtk-greeter ] && [ ! -e /usr/bin/lightdm-gtk-greeter ]; then
  if command -v apt-get >/dev/null; then apt-get install -y lightdm-gtk-greeter
  elif command -v dnf >/dev/null; then dnf install -y lightdm-gtk
  elif command -v pacman >/dev/null; then pacman -S --needed --noconfirm lightdm-gtk-greeter
  elif command -v zypper >/dev/null; then zypper --non-interactive install lightdm-gtk-greeter
  else echo "Install lightdm-gtk-greeter with your package manager, then run this again."; exit 1; fi
fi

echo "▌ Copying wallpaper, theme and avatar where the login screen can read them"
mkdir -p "$BG_DIR"
cp -f "$WALL" "$BG_DIR/out-of-reach-4k.jpg"
rm -rf "$THEME_DST"
cp -r "$THEME_SRC" "$THEME_DST"
sed -i 's/^Name=.*/Name=OutOfReach-Greeter/' "$THEME_DST/index.theme"
for f in gtk.css gtk-dark.css; do [ -f "$THEME_DST/gtk-3.0/$f" ] && cat "$CSS" >> "$THEME_DST/gtk-3.0/$f"; done
chmod -R a+rX "$THEME_DST" "$BG_DIR"

AV="$USER_HOME/.face"
BG="$BG_DIR/out-of-reach-4k.jpg"
# macOS look: avatar drawn into the background above the name + password field
if [ -f "$AV" ] && python3 "$GDIR/make_lockscreen.py" "$WALL" "$AV" "$BG_DIR/lockscreen.jpg" >/dev/null 2>&1; then
  BG="$BG_DIR/lockscreen.jpg"; HIDE_IMG=true
else
  HIDE_IMG=false
fi
if [ -f "$AV" ]; then
  cp -f "$AV" "$BG_DIR/avatar-$USER_NAME.png"
  mkdir -p /var/lib/AccountsService/icons /var/lib/AccountsService/users
  cp -f "$AV" "/var/lib/AccountsService/icons/$USER_NAME"
  U="/var/lib/AccountsService/users/$USER_NAME"
  touch "$U"
  grep -q '^\[User\]' "$U" || printf '[User]\n' >> "$U"
  if grep -q '^Icon=' "$U"; then sed -i "s|^Icon=.*|Icon=/var/lib/AccountsService/icons/$USER_NAME|" "$U"
  else sed -i "/^\[User\]/a Icon=/var/lib/AccountsService/icons/$USER_NAME" "$U"; fi
fi

ICONS=Papirus-Dark; [ -d /usr/share/icons/Papirus-Dark ] || ICONS=Adwaita
CURSOR=Bibata-Modern-Classic; [ -d /usr/share/icons/$CURSOR ] || CURSOR=DMZ-White
mkdir -p "$(dirname "$CONF_GREETER")" "$(dirname "$CONF_SEAT")"
rm -f /etc/lightdm/lightdm-gtk-greeter.conf.d/90-outofreach.conf
cat > "$CONF_GREETER" <<CONF
[greeter]
background=$BG
user-background=false
theme-name=OutOfReach-Greeter
icon-theme-name=$ICONS
cursor-theme-name=$CURSOR
font-name=Ubuntu Sans 11
xft-antialias=true
xft-hintstyle=hintslight
xft-rgba=rgb
indicators=~spacer;~clock;~spacer;~a11y;~power
clock-format=%A %d %B    %I:%M %p
position=50%,center 60%,center
panel-position=top
round-user-image=true
hide-user-image=$HIDE_IMG
highlight-logged-user=false
default-user-image=$BG_DIR/avatar-$USER_NAME.png
screensaver-timeout=60
CONF
cat > "$CONF_SEAT" <<CONF
[Seat:*]
greeter-session=lightdm-gtk-greeter
CONF
echo
echo "Done. Lock the screen (Super+L) to see it. Your password works exactly as before."
echo "If anything looks wrong:  sudo bash $0 --undo"
