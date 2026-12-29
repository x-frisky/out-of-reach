#!/bin/bash
# Out of Reach — © 2026 Syed Mohsin Ali (x-frisky). MIT licence, see LICENSE.
# Watchdog for the shell (menu bar, notch, dock, widgets).
#  - restarts it within a second if it ever crashes
#  - "reload" (exit 75) restarts it immediately; "quit"/Restore (exit 0) stops for good
#  - if it crashes 4 times within 2 minutes, brings the normal Xfce panel back so you are never left
#    with an empty screen, and tells you
DIR="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"
LOGDIR="$HOME/.cache/outofreach"; LOG="$LOGDIR/shell.log"
mkdir -p "$LOGDIR"
# only one watchdog at a time
exec 9>"$LOGDIR/session.lock"
flock -n 9 || exit 0
crashes=()
while true; do
  if [ -f "$LOG" ] && [ "$(stat -c%s "$LOG")" -gt 2000000 ]; then mv -f "$LOG" "$LOG.1"; fi
  echo "=== $(date '+%F %T') starting shell" >> "$LOG"
  OOR_SUPERVISED=1 python3 "$DIR/oor.py" >> "$LOG" 2>&1 < /dev/null
  code=$?
  echo "=== $(date '+%F %T') shell exited with code $code" >> "$LOG"
  case $code in
    0) exit 0 ;;                 # asked to quit
    75) continue ;;              # reload
  esac
  now=$(date +%s); keep=()
  for t in "${crashes[@]}" "$now"; do [ $((now - t)) -lt 120 ] && keep+=("$t"); done
  crashes=("${keep[@]}")
  if [ "${#crashes[@]}" -ge 4 ]; then
    echo "=== too many crashes: restoring the Xfce panel" >> "$LOG"
    command -v xfce4-panel >/dev/null && setsid -f xfce4-panel >/dev/null 2>&1
    command -v notify-send >/dev/null && notify-send -i dialog-warning "Out of Reach" \
      "The shell stopped several times, so your normal panel is back. Log: ~/.cache/outofreach/shell.log"
    exit 1
  fi
  sleep 1
done
