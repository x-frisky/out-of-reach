#!/usr/bin/env bash
# Out of Reach — © 2026 Syed Mohsin Ali (x-frisky). MIT licence, see LICENSE.
# OUT OF REACH — complete macOS-style makeover for Linux (best on Linux Mint Xfce).
#   top menu bar · Dynamic Island · magnifying dock · Spotlight · Launchpad · Control Center
#   traffic-light windows · red dark theme · 4K wallpaper · desktop widgets · hot corners
# No sudo needed: everything goes into your home folder.
# Undo any time:  bash restore-linux.sh   (or "Out of Reach — Restore" in the app menu)
set -u
HERE="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"
NAME="OutOfReach"
CONF="$HOME/.config/outofreach"
BACKUP="$CONF/backup"
SHARE="$HOME/.local/share/outofreach"
WALLDIR="$HOME/Pictures/OutOfReach"
WALL="$WALLDIR/out-of-reach-4k.jpg"
ICON_NAME="Papirus-Dark-Red"
CURSOR="Bibata-Modern-Classic"
UI_FONT="Ubuntu Sans 10"
TITLE_FONT="Ubuntu Sans Bold 10"
DE="${XDG_CURRENT_DESKTOP:-unknown}"
OOR="python3 '$SHARE/shell/oor.py'"
XFCONF_DIR="$HOME/.config/xfce4/xfconf/xfce-perchannel-xml"

say()  { printf '\033[1;31m▌\033[0m %s\n' "$*"; }
have() { command -v "$1" >/dev/null 2>&1; }

[ -f "$HERE/wallpaper/out-of-reach-4k.jpg" ] || {
  echo "Can't find the pack files next to this script. Extract the whole zip first, then run it again."
  exit 1
}

say "Out of Reach — installing on ${DE}"
mkdir -p "$BACKUP" "$SHARE" "$WALLDIR" "$HOME/.themes" "$HOME/.icons" "$HOME/.config/autostart" "$HOME/.local/share/applications"

# ------------------------------------------------------------------ backup (first install only)
if [ ! -f "$BACKUP/.done" ]; then
  say "Backing up your current desktop to $BACKUP"
  if [ -d "$HOME/.config/xfce4" ]; then
    tar -C "$HOME/.config" -czf "$BACKUP/xfce4-snapshot.tar.gz" xfce4 2>/dev/null
  fi
  if have gsettings; then
    : > "$BACKUP/gsettings.txt"
    for kv in \
      "org.cinnamon.desktop.interface gtk-theme" "org.cinnamon.desktop.interface icon-theme" \
      "org.cinnamon.desktop.interface cursor-theme" "org.cinnamon.desktop.wm.preferences theme" \
      "org.cinnamon.desktop.wm.preferences button-layout" \
      "org.cinnamon.theme name" "org.cinnamon.desktop.background picture-uri" "org.cinnamon panels-autohide" \
      "org.gnome.desktop.interface gtk-theme" "org.gnome.desktop.interface icon-theme" \
      "org.gnome.desktop.interface cursor-theme" "org.gnome.desktop.interface color-scheme" \
      "org.gnome.desktop.wm.preferences button-layout" \
      "org.gnome.desktop.background picture-uri" "org.gnome.desktop.background picture-uri-dark" \
      "org.mate.interface gtk-theme" "org.mate.interface icon-theme" "org.mate.background picture-filename" \
      "org.mate.Marco.general theme" "org.blueman.general plugin-list" \
      "org.gnome.nm-applet disable-connected-notifications" "org.gnome.nm-applet disable-disconnected-notifications"; do
      set -- $kv
      v="$(gsettings get "$1" "$2" 2>/dev/null)" && printf '%s\t%s\t%s\n' "$1" "$2" "$v" >> "$BACKUP/gsettings.txt"
    done
  fi
  [ -e "$HOME/.config/gtk-4.0/gtk.css" ] && cp -a "$HOME/.config/gtk-4.0/gtk.css" "$BACKUP/gtk4-gtk.css"
  touch "$BACKUP/.done"
fi

# ------------------------------------------------------------------ files
say "Copying wallpaper, theme, icons and the shell"
cp -f "$HERE/wallpaper/out-of-reach-4k.jpg" "$HERE/wallpaper/out-of-reach-4k.png" "$WALLDIR/" 2>/dev/null
cp -f "$HERE/wallpaper/out-of-reach-blur.jpg" "$SHARE/wallpaper-blur.jpg"
rm -rf "$HOME/.themes/$NAME"
cp -r "$HERE/linux/themes/$NAME" "$HOME/.themes/$NAME"
rm -rf "$SHARE/shell" "$SHARE/icons"
cp -r "$HERE/linux/shell" "$SHARE/shell"
cp -r "$HERE/linux/icons" "$SHARE/icons"
chmod +x "$SHARE/shell/oor.py" "$SHARE/shell/oor-session.sh"
cp -f "$HERE/restore-linux.sh" "$HERE/README.md" "$HERE/outofreach-setup.py" "$SHARE/"
mkdir -p "$SHARE/wallpaper"; cp -f "$HERE/wallpaper/out-of-reach-4k.jpg" "$SHARE/wallpaper/"
# old v1 widget runner
rm -f "$SHARE/outofreach_widgets.py" "$HOME/.config/autostart/outofreach-widgets.desktop" "$HOME/.local/share/applications/outofreach-widgets.desktop"

# avatar for the login / lock screen (macOS-style initial), only if you don't have one
if [ ! -f "$HOME/.face" ]; then
  python3 "$HERE/linux/greeter/make_avatar.py" "$USER" "$HOME/.face" 2>/dev/null || cp -f "$HERE/linux/icons/oor-logo.png" "$HOME/.face"
fi
mkdir -p "$SHARE/greeter"; cp -f "$HERE/linux/greeter/greeter.css" "$SHARE/greeter/"; cp -f "$HERE/login-screen-linux.sh" "$SHARE/"

mkdir -p "$HOME/.config/gtk-4.0"
ln -sf "$HOME/.themes/$NAME/gtk-4.0/gtk.css" "$HOME/.config/gtk-4.0/gtk.css"
[ -d "$HOME/.themes/$NAME/gtk-4.0/assets" ] && ln -sfn "$HOME/.themes/$NAME/gtk-4.0/assets" "$HOME/.config/gtk-4.0/assets"

# ------------------------------------------------------------------ icons: Papirus-Dark with red folders
PAP=""
for d in /usr/share/icons/Papirus "$HOME/.local/share/icons/Papirus" "$HOME/.icons/Papirus"; do [ -d "$d" ] && PAP="$d" && break; done
if [ -n "$PAP" ]; then
  say "Building red-folder icon theme ($ICON_NAME)"
  IT="$HOME/.icons/$ICON_NAME"; rm -rf "$IT"; mkdir -p "$IT"
  dirs=""
  for sizedir in "$PAP"/*x*; do
    sz="$(basename "$sizedir")"; [ -d "$sizedir/places" ] || continue
    case "$sz" in *@2x) continue;; esac
    mkdir -p "$IT/$sz/places"
    for f in "$sizedir"/places/folder-red*.svg; do
      [ -e "$f" ] || continue
      b="$(basename "$f")"; ln -sf "$f" "$IT/$sz/places/folder${b#folder-red}"
    done
    for pair in home:user-home desktop:user-desktop; do
      src="$sizedir/places/folder-red-${pair%%:*}.svg"; [ -e "$src" ] && ln -sf "$src" "$IT/$sz/places/${pair#*:}.svg"
    done
    dirs="$dirs$sz/places,"
    printf '[%s/places]\nContext=Places\nSize=%s\nType=Fixed\n\n' "$sz" "${sz%%x*}" >> "$IT/.dirs"
  done
  { printf '[Icon Theme]\nName=%s\nComment=Papirus-Dark with Out of Reach red folders\nInherits=Papirus-Dark,Papirus,hicolor\nDirectories=%s\n\n' "$ICON_NAME" "${dirs%,}"; cat "$IT/.dirs"; } > "$IT/index.theme"
  rm -f "$IT/.dirs"
  have gtk-update-icon-cache && gtk-update-icon-cache -f -q "$IT" 2>/dev/null
else
  ICON_NAME="Adwaita"
  for c in Mint-Y-Red Yaru-red-dark Papirus-Dark; do [ -d "/usr/share/icons/$c" ] && ICON_NAME="$c" && break; done
fi
[ -d "/usr/share/icons/$CURSOR" ] || [ -d "$HOME/.icons/$CURSOR" ] || CURSOR="$(xfconf-query -c xsettings -p /Gtk/CursorThemeName 2>/dev/null || echo default)"
fc-list | grep -q "Ubuntu Sans" || { UI_FONT="Sans 10"; TITLE_FONT="Sans Bold 10"; }

# ------------------------------------------------------------------ launchers used by the menu bar / shortcuts
mk_desktop() { # file name exec icon [nodisplay]
  cat > "$1" <<EOF
[Desktop Entry]
Type=Application
Name=$2
Exec=$3
Icon=$4
Categories=Utility;
${5:+NoDisplay=true}
EOF
}
APPS="$HOME/.local/share/applications"
mk_desktop "$APPS/oor-spotlight.desktop" "Spotlight Search" "$OOR spotlight" "$SHARE/icons/oor-search.png"
mk_desktop "$APPS/oor-launchpad.desktop" "Launchpad" "$OOR launchpad" "view-app-grid"
mk_desktop "$APPS/oor-control.desktop" "Control Center" "$OOR control" "$SHARE/icons/oor-control.png"
mk_desktop "$APPS/oor-shell.desktop" "Out of Reach Shell (restart)" "$OOR reload" "$SHARE/icons/oor-logo.png"
cat > "$APPS/outofreach-setup.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=Out of Reach Setup
Comment=Install or restore the macOS-style makeover in one click
Exec=python3 '$SHARE/outofreach-setup.py'
Icon=$SHARE/icons/oor-logo.png
Categories=Settings;DesktopSettings;
EOF
rm -f "$APPS/outofreach-restore.desktop"

# ------------------------------------------------------------------ Xfce
xset_() { # channel prop type value
  xfconf-query -c "$1" -p "$2" -s "$4" 2>/dev/null || xfconf-query -c "$1" -p "$2" -n -t "$3" -s "$4"
}

xfce_panel() {
  say "Building the macOS-style menu bar"
  local P=/panels/panel-1 PD="$HOME/.config/xfce4/panel"
  xfconf-query -c xfce4-panel -p /panels -a -t int -s 1 2>/dev/null || xfconf-query -c xfce4-panel -p /panels -n -a -t int -s 1
  # plugins (ids 501+ so the old ones stay untouched for restore)
  local ids=(501 502 503 504 505 506 507 508 509 510 511)
  local names=(whiskermenu separator separator systray xapp-status-plugin notification-plugin power-manager-plugin pulseaudio launcher launcher clock)
  plug_ok() {
    for f in /usr/lib/*/xfce4/panel/plugins/lib$1.so /usr/lib/xfce4/panel/plugins/lib$1.so /usr/lib64/xfce4/panel/plugins/lib$1.so; do
      [ -e "$f" ] && return 0
    done
    return 1
  }
  for i in "${!ids[@]}"; do
    if ! plug_ok "${names[$i]}"; then ids[$i]=""; continue; fi
    xset_ xfce4-panel "/plugins/plugin-${ids[$i]}" string "${names[$i]}"
  done
  # whisker = logo menu
  xset_ xfce4-panel /plugins/plugin-501/button-icon string "$SHARE/icons/oor-logo.png"
  xset_ xfce4-panel /plugins/plugin-501/show-button-title bool false
  xset_ xfce4-panel /plugins/plugin-502/style uint 0
  xset_ xfce4-panel /plugins/plugin-502/expand bool false
  xset_ xfce4-panel /plugins/plugin-503/style uint 0
  xset_ xfce4-panel /plugins/plugin-503/expand bool true
  xset_ xfce4-panel /plugins/plugin-504/icon-size int 16
  xset_ xfce4-panel /plugins/plugin-504/square-icons bool true
  xset_ xfce4-panel /plugins/plugin-508/show-notifications bool false   # the island shows volume instead
  # launchers: spotlight + control center
  for pair in 509:oor-spotlight 510:oor-control; do
    id="${pair%%:*}"; f="${pair#*:}"
    mkdir -p "$PD/launcher-$id"
    cp -f "$APPS/$f.desktop" "$PD/launcher-$id/$f.desktop"
    xfconf-query -c xfce4-panel -p "/plugins/plugin-$id/items" -r 2>/dev/null
    xfconf-query -c xfce4-panel -p "/plugins/plugin-$id/items" -n -a -t string -s "$f.desktop"
    xset_ xfce4-panel "/plugins/plugin-$id/show-label" bool false
  done
  # clock: "Mon 28 Dec  21:54"
  xset_ xfce4-panel /plugins/plugin-511/mode uint 2
  xset_ xfce4-panel /plugins/plugin-511/digital-layout uint 3
  xset_ xfce4-panel /plugins/plugin-511/digital-time-format string '%a %d %b   %H:%M'
  xset_ xfce4-panel /plugins/plugin-511/digital-time-font string 'Ubuntu Sans Medium 10'
  local args=()
  for i in "${ids[@]}"; do [ -n "$i" ] && args+=(-t int -s "$i"); done
  xfconf-query -c xfce4-panel -p "$P/plugin-ids" -r 2>/dev/null
  xfconf-query -c xfce4-panel -p "$P/plugin-ids" -n -a "${args[@]}"
  # the bar itself: top, thin, translucent
  xset_ xfce4-panel "$P/position" string 'p=6;x=0;y=0'
  xset_ xfce4-panel "$P/position-locked" bool true
  xset_ xfce4-panel "$P/size" uint 28
  xset_ xfce4-panel "$P/icon-size" uint 16
  xset_ xfce4-panel "$P/mode" uint 0
  xset_ xfce4-panel "$P/nrows" uint 1
  xset_ xfce4-panel "$P/autohide-behavior" uint 0
  xset_ xfce4-panel "$P/enable-struts" bool true
  xfconf-query -c xfce4-panel -p "$P/length" -s 100 2>/dev/null || xfconf-query -c xfce4-panel -p "$P/length" -n -t double -s 100
  xset_ xfce4-panel "$P/background-style" uint 1
  xfconf-query -c xfce4-panel -p "$P/background-rgba" -r 2>/dev/null
  xfconf-query -c xfce4-panel -p "$P/background-rgba" -n -t double -s 0.03 -t double -s 0.004 -t double -s 0.01 -t double -s 0.62
  xset_ xfce4-panel /panels/dark-mode bool true
  xfce4-panel -r >/dev/null 2>&1 &
}

apply_xfce() {
  say "Applying theme, traffic-light windows and wallpaper (Xfce)"
  xset_ xsettings /Net/ThemeName string "$NAME"
  xset_ xsettings /Net/IconThemeName string "$ICON_NAME"
  xset_ xsettings /Gtk/CursorThemeName string "$CURSOR"
  xset_ xsettings /Gtk/FontName string "$UI_FONT"
  xset_ xsettings /Gtk/DecorationLayout string 'close,minimize,maximize:'
  xset_ xfwm4 /general/theme string "$NAME"
  xset_ xfwm4 /general/title_font string "$TITLE_FONT"
  xset_ xfwm4 /general/button_layout string 'CHM|'
  xset_ xfwm4 /general/title_alignment string center
  xset_ xfwm4 /general/use_compositing bool true
  xset_ xfwm4 /general/show_dock_shadow bool false
  xset_ xfwm4 /general/frame_opacity int 100
  xset_ xfwm4 /general/placement_mode string center
  # wallpaper on every monitor/workspace + no desktop icons
  for p in $(xfconf-query -c xfce4-desktop -l | grep 'last-image$'); do
    xfconf-query -c xfce4-desktop -p "$p" -s "$WALL"
    xset_ xfce4-desktop "${p%last-image}image-style" int 5
  done
  if have xrandr; then
    for mon in $(xrandr --listmonitors 2>/dev/null | awk 'NR>1{print $NF}'); do
      for ws in 0 1 2 3; do
        b="/backdrop/screen0/monitor$mon/workspace$ws"
        xset_ xfce4-desktop "$b/last-image" string "$WALL"
        xset_ xfce4-desktop "$b/image-style" int 5
      done
    done
  fi
  xset_ xfce4-desktop /desktop-icons/style int 0
  # notifications: rounded glass, top-right
  xset_ xfce4-notifyd /theme string "$NAME"
  xset_ xfce4-notifyd /notify-location uint 2
  # terminal colours
  if xfconf-query -c xfce4-terminal -l >/dev/null 2>&1; then
    xset_ xfce4-terminal /color-foreground string "#f5dfe1"
    xset_ xfce4-terminal /color-background string "#0c0304"
    xset_ xfce4-terminal /color-cursor string "#ff1f35"
    xset_ xfce4-terminal /color-bold string "#ffffff"
    xset_ xfce4-terminal /color-selection string "#ffffff"
    xset_ xfce4-terminal /color-selection-background string "#c4001a"
    xset_ xfce4-terminal /color-palette string "#1a0809;#ff1f35;#ff7a86;#ffb86b;#d6525f;#ff4d8d;#ff8f8f;#e9cfd2;#4a1d21;#ff4d5e;#ffa3ab;#ffd1a1;#ff6b78;#ff79a8;#ffb3b3;#ffffff"
    xset_ xfce4-terminal /color-use-theme bool false
  fi
  # macOS-like shortcuts
  say "Shortcuts: Super+Space Spotlight · Super / Super+A Launchpad · Super+C Control Center · Shift+Super+3/4 screenshots"
  K=xfce4-keyboard-shortcuts
  xset_ $K '/commands/custom/<Super>space' string "$OOR spotlight"
  xset_ $K '/commands/custom/<Super>a' string "$OOR launchpad"
  xset_ $K '/commands/custom/<Super>c' string "$OOR control"
  xset_ $K '/commands/custom/<Super>n' string "$OOR island"
  xset_ $K '/commands/custom/<Shift><Super>numbersign' string 'xfce4-screenshooter -f'
  xset_ $K '/commands/custom/<Shift><Super>3' string 'xfce4-screenshooter -f'
  xset_ $K '/commands/custom/<Shift><Super>4' string 'xfce4-screenshooter -r'
  xset_ $K '/commands/custom/<Shift><Super>dollar' string 'xfce4-screenshooter -r'
  xset_ $K '/commands/custom/Super_L' string "$OOR super"   # tap = Launchpad; Super+key = only that shortcut
  xset_ $K '/commands/custom/<Super>l' string 'xflock4'
  xset_ $K '/commands/custom/<Primary><Alt>Escape' string "$OOR forcequit"
  xset_ $K '/commands/custom/XF86AudioRaiseVolume' string "$OOR volume up"
  xset_ $K '/commands/custom/XF86AudioLowerVolume' string "$OOR volume down"
  xset_ $K '/commands/custom/XF86AudioMute' string "$OOR volume mute"
  xset_ $K '/commands/custom/XF86AudioPlay' string "$OOR media play"
  xset_ $K '/commands/custom/XF86AudioNext' string "$OOR media next"
  xset_ $K '/commands/custom/XF86AudioPrev' string "$OOR media prev"
  xset_ $K '/xfwm4/custom/<Super>h' string hide_window_key
  xset_ $K '/xfwm4/custom/<Super>q' string close_window_key
  xset_ $K '/xfwm4/custom/<Super>Tab' string cycle_windows_key
  xset_ $K '/xfwm4/custom/<Super>Left' string tile_left_key
  xset_ $K '/xfwm4/custom/<Super>Right' string tile_right_key
  xfconf-query -c $K -p '/xfwm4/custom/<Super>Up' -r 2>/dev/null
  xset_ $K '/commands/custom/<Super>Up' string "$OOR mission"
  xset_ $K '/commands/custom/F3' string "$OOR mission"
  xset_ $K '/commands/custom/<Super>r' string "$OOR remind"
  xset_ xfwm4 /general/tile_on_move bool true
  xset_ xfwm4 /general/snap_to_border bool true
  # the Xfce panel is replaced by the Out of Reach menu bar + dock (the shell closes it at login;
  # restore-linux.sh brings it back exactly as it was)
}

apply_cinnamon() {
  say "Applying to Cinnamon"
  gsettings set org.cinnamon.desktop.interface gtk-theme "$NAME"
  gsettings set org.cinnamon.desktop.interface icon-theme "$ICON_NAME"
  gsettings set org.cinnamon.desktop.interface cursor-theme "$CURSOR"
  gsettings set org.cinnamon.desktop.wm.preferences theme "$NAME"
  gsettings set org.cinnamon.desktop.wm.preferences button-layout 'close,minimize,maximize:'
  [ -d "$HOME/.themes/$NAME/cinnamon" ] && gsettings set org.cinnamon.theme name "$NAME"
  gsettings set org.cinnamon.desktop.background picture-uri "file://$WALL"
  gsettings set org.cinnamon.desktop.background picture-options zoom
  gsettings set org.nemo.desktop show-desktop-icons false 2>/dev/null
  # Cinnamon's panel is part of the desktop itself: hide it so the Out of Reach menu bar and dock take over
  ids=$(gsettings get org.cinnamon panels-enabled 2>/dev/null | grep -oE "'[0-9]+" | tr -d "'")
  if [ -n "$ids" ]; then
    val="["; for i in $ids; do val="$val'$i:true',"; done; val="${val%,}]"
    gsettings set org.cinnamon panels-autohide "$val" 2>/dev/null
  fi
}

apply_gnome() {
  say "Applying GNOME/GTK settings"
  gsettings set org.gnome.desktop.interface gtk-theme "$NAME" 2>/dev/null
  gsettings set org.gnome.desktop.interface color-scheme prefer-dark 2>/dev/null
  gsettings set org.gnome.desktop.interface icon-theme "$ICON_NAME" 2>/dev/null
  gsettings set org.gnome.desktop.interface cursor-theme "$CURSOR" 2>/dev/null
  gsettings set org.gnome.desktop.wm.preferences button-layout 'close,minimize,maximize:' 2>/dev/null
  gsettings set org.gnome.desktop.background picture-uri "file://$WALL" 2>/dev/null
  gsettings set org.gnome.desktop.background picture-uri-dark "file://$WALL" 2>/dev/null
  gsettings set org.gnome.desktop.background picture-options zoom 2>/dev/null
}

apply_mate() {
  say "Applying to MATE"
  gsettings set org.mate.interface gtk-theme "$NAME"
  gsettings set org.mate.interface icon-theme "$ICON_NAME"
  gsettings set org.mate.Marco.general theme "$NAME"
  gsettings set org.mate.background picture-filename "$WALL"
}

apply_kde() {
  say "Applying to KDE Plasma (wallpaper + shell; Plasma keeps its own styles)"
  have plasma-apply-wallpaperimage && plasma-apply-wallpaperimage "$WALL"
  have plasma-apply-colorscheme && plasma-apply-colorscheme BreezeDark >/dev/null 2>&1
}

case "${DE,,}" in
  *xfce*)     apply_xfce ;;
  *cinnamon*) apply_cinnamon; apply_gnome ;;
  *mate*)     apply_mate ;;
  *kde*|*plasma*) apply_kde ;;
  *gnome*|*unity*|*budgie*|*pantheon*) apply_gnome ;;
  *)          have xfconf-query && apply_xfce; have gsettings && apply_gnome ;;
esac
have gsettings && gsettings set org.gnome.desktop.interface color-scheme prefer-dark 2>/dev/null

# ------------------------------------------------------------------ one place for alerts: the notch
# Bluetooth, Wi-Fi and power changes are shown in the notch, so silence the duplicate system pop-ups.
if have gsettings; then
  if gsettings list-keys org.blueman.general >/dev/null 2>&1; then
    cur="$(gsettings get org.blueman.general plugin-list)"
    case "$cur" in *ConnectionNotifier*) ;; *)
      new="$(printf '%s' "$cur" | sed -e "s/^@as \[\]$/['!ConnectionNotifier']/;t" -e "s/^\[\]$/['!ConnectionNotifier']/;t" -e "s/^\[\(.\+\)\]$/[\1, '!ConnectionNotifier']/")"
      gsettings set org.blueman.general plugin-list "$new" 2>/dev/null ;;
    esac
  fi
  gsettings set org.gnome.nm-applet disable-connected-notifications true 2>/dev/null
  gsettings set org.gnome.nm-applet disable-disconnected-notifications true 2>/dev/null
fi
have xfconf-query && xset_ xfce4-power-manager /xfce4-power-manager/general-notification bool false

# ------------------------------------------------------------------ the shell (island, dock, spotlight, ...)
if python3 -c "import gi; gi.require_version('Gtk','3.0'); gi.require_version('Wnck','3.0'); gi.require_version('PangoCairo','1.0')" 2>/dev/null; then
  say "Starting the shell (Dynamic Island, dock, Spotlight, Launchpad, Control Center, widgets)"
  cat > "$HOME/.config/autostart/outofreach-shell.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=Out of Reach shell
Comment=Dynamic Island, dock, Spotlight, Launchpad, Control Center and widgets
Exec=sh -c "sleep 1; exec '$SHARE/shell/oor-session.sh'"
Icon=$SHARE/icons/oor-logo.png
X-GNOME-Autostart-enabled=true
Hidden=false
EOF
  pkill -f "oor-session[.]sh" 2>/dev/null; pkill -f "oor[.]py" 2>/dev/null; sleep 0.8
  setsid -f "$SHARE/shell/oor-session.sh" >/dev/null 2>&1 < /dev/null
else
  say "The shell needs python3-gi and gir1.2-wnck-3.0 (sudo apt install python3-gi gir1.2-wnck-3.0) — skipped"
fi

say "Done. Undo any time: bash $SHARE/restore-linux.sh"
say "Mac login + lock screen (asks for your password once):  sudo bash $SHARE/login-screen-linux.sh"
have notify-send && notify-send -i "$SHARE/icons/oor-logo.png" "Out of Reach" "Makeover applied. Try Super+Space, Super+A, or hover the island." 2>/dev/null || true
