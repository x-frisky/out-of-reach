# Out of Reach — © 2026 Syed Mohsin Ali (x-frisky). MIT licence, see LICENSE.
"""Dynamic Island for the top of the screen.

idle      tiny black pill that merges into the menu bar
live      music playing -> album art + visualizer; timer running -> countdown
hud       volume / brightness changes replace the system OSD
toast     new track, charger plugged / unplugged, low battery, timer finished
peek      hover: now playing with controls, or date / weather / battery
open      click: tabs for Now Playing, File Shelf (drag files in and out) and Timer
"""
import json, math, os, re, subprocess, threading, time, calendar
from datetime import datetime, timedelta
from urllib.parse import unquote, urlparse

from oor_common import *

SHELF_FILE = os.path.join(CONF_DIR, 'shelf.json')
EAR = 0          # size of the inverted top corners
GLOW = 12        # soft red halo around the notch
TASK_LIVE = 8    # seconds a new download/install is shown as a live activity before moving to the Activity tab


class Island(Gtk.Window):
    MAXW, MAXH = 540, 200

    def __init__(self, shell):
        super().__init__(type=Gtk.WindowType.TOPLEVEL)
        self.shell = shell
        self.s = shell.scale
        self.set_title('outofreach-island')
        self.set_decorated(False)
        self.set_resizable(False)
        self.set_skip_taskbar_hint(True)
        self.set_skip_pager_hint(True)
        self.set_accept_focus(False)
        self.set_focus_on_map(False)
        self.set_type_hint(Gdk.WindowTypeHint.DOCK)
        self.set_keep_above(True)
        self.stick()
        make_rgba(self)
        self.WW = int((self.MAXW + 2 * EAR + 4 + 2 * GLOW) * self.s)
        self.WH = int((self.MAXH + 4 + GLOW) * self.s)
        self.set_default_size(self.WW, self.WH)
        self.set_size_request(self.WW, self.WH)
        self.add_events(Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.BUTTON_RELEASE_MASK |
                        Gdk.EventMask.ENTER_NOTIFY_MASK | Gdk.EventMask.LEAVE_NOTIFY_MASK |
                        Gdk.EventMask.POINTER_MOTION_MASK | Gdk.EventMask.SCROLL_MASK)
        self.connect('draw', self._draw)
        self.connect('button-press-event', self._press)
        self.connect('button-release-event', self._release)
        self.connect('motion-notify-event', self._motion)
        self.connect('enter-notify-event', self._enter)
        self.connect('leave-notify-event', self._leave)
        self.connect('scroll-event', self._scroll)
        self.connect('realize', lambda *_: self._apply_shape())
        # drag & drop shelf
        self.drag_dest_set(Gtk.DestDefaults.ALL, [Gtk.TargetEntry.new('text/uri-list', 0, 0)],
                           Gdk.DragAction.COPY | Gdk.DragAction.MOVE | Gdk.DragAction.LINK)
        self.connect('drag-motion', self._drag_motion)
        self.connect('drag-leave', lambda *_: self._schedule_close(900))
        self.connect('drag-data-received', self._drop)
        self.connect('drag-data-get', self._drag_get)
        self.connect('drag-end', lambda *_: setattr(self, '_dragging', None))

        nc = shell.conf.get('notch', {})
        k, d = (300, 17) if nc.get('bounce', True) else (260, 26)     # under-damped = Dynamic-Island bounce
        self.w = Spring(124, k, d); self.h = Spring(22, k, d); self.r = Spring(9, k, d)
        self._glow_t = 0
        self.content = Spring(1.0, 180, 24)
        self.mode = 'idle'
        self.tab = 'media'
        self.hover = False
        self.opened = False
        self.toast = None            # dict(kind, until, ...)
        self.hud = None              # dict(kind, until)
        self.hot = []
        self.shelf = self._load_shelf()
        self._press_item = None
        self._dragging = None
        self._close_src = None
        self._hover_src = None
        self._anim_src = None
        self._last = time.monotonic()
        self.wave = 0.0
        self.timer_end = None        # monotonic deadline
        self.timer_left = 0          # seconds remaining when paused
        self.timer_total = 300
        self._hover_xy = (0, 0)
        # privacy indicators, file pop-ups, clipboard history
        self.mic_on = self.cam_on = False
        self.mic_apps = []
        self.clips = []
        self._file_seen = set()
        self._monitors = []
        self.place()
        GLib.timeout_add(1000, self._tick)
        GLib.timeout_add_seconds(3, self._privacy_poll)
        GLib.timeout_add(60, self._pointer_poll)
        self._in_since = None
        self._out_since = None
        self.pomo = None              # {'phase': 'work'|'break', 'n': cycles done}
        self._watch_folders()
        self._clip = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
        self._clip.connect('owner-change', self._clip_changed)
        self._retarget()

    # ------------------------------------------------------------ smart hover: open from any direction
    def _pointer_poll(self):
        px, py = pointer()
        # nothing to decide while the pointer is still and no hover/close timer is running
        if (px, py) == getattr(self, '_last_ptr', None) and self._in_since is None and self._out_since is None:
            return True
        self._last_ptr = (px, py)
        wx, wy = self.get_position()
        x, y, w, h = self._box()
        s = self.s
        inside = (wx + (x - EAR) * s) <= px <= (wx + (x + w + EAR) * s) and wy <= py <= (wy + (h + 2) * s)
        now = time.monotonic()
        if inside:
            self._out_since = None
            self._kbd_open = False         # the pointer has visited: normal hover rules from now on
            if self._close_src:
                GLib.source_remove(self._close_src); self._close_src = None
            if not self.hover and not self.opened and self.nconf('hover_open', True):
                if self._in_since is None:
                    self._in_since = now
                elif now - self._in_since > 0.09:
                    self.hover = True
                    self._retarget()
                    w_ = self.get_window()
                    if w_:
                        w_.raise_()
        else:
            self._in_since = None
            if (self.hover or self.opened) and not self._dragging and not getattr(self.shell, '_popup_open', False) \
                    and not getattr(self, '_kbd_open', False):
                if self._out_since is None:
                    self._out_since = now
                elif now - self._out_since > (0.45 if self.opened else 0.18):
                    self._out_since = None
                    self.hover = False
                    self.opened = False
                    self._retarget()
        return True

    # ------------------------------------------------------------ smart: mic / camera in use (macOS dots)
    def _privacy_poll(self):
        def work():
            apps = []
            for block in run(['pactl', 'list', 'source-outputs']).split('Source Output #')[1:]:
                m = re.search(r'application\.name = "([^"]+)"', block)
                if 'corked: yes' in block.lower():
                    continue
                apps.append(m.group(1) if m else 'An app')
            cam = False
            try:
                me = os.getuid()
                for pid in os.listdir('/proc'):
                    if not pid.isdigit():
                        continue
                    try:
                        if os.stat('/proc/' + pid).st_uid != me:
                            continue
                        for fd in os.listdir(f'/proc/{pid}/fd'):
                            if os.readlink(f'/proc/{pid}/fd/{fd}').startswith('/dev/video'):
                                cam = True
                                break
                    except Exception:
                        continue
                    if cam:
                        break
            except Exception:
                pass
            GLib.idle_add(self._privacy_set, apps, cam)
            GLib.idle_add(self._tasks_set, self._scan_downloads(), self._scan_installs())
        threading.Thread(target=work, daemon=True).start()
        return True

    def _scan_tasks_soon(self):
        if getattr(self, '_scan_pending', None):
            return
        def go():
            self._scan_pending = None
            threading.Thread(target=lambda: GLib.idle_add(self._tasks_set, self._scan_downloads(), self._scan_installs()),
                             daemon=True).start()
            return False
        self._scan_pending = GLib.timeout_add(200, go)

    # ------------------------------------------------------------ live activities: downloads + installs
    def _scan_downloads(self):
        d = GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_DOWNLOAD)
        best = None
        try:
            now = time.time()
            for e in os.scandir(d):
                if e.name.endswith(('.crdownload', '.part', '.download', '.partial')):
                    st = e.stat()
                    if now - st.st_mtime < 15 and (best is None or st.st_size > best[1]):
                        name = e.name
                        for suf in ('.crdownload', '.part', '.download', '.partial'):
                            name = name[:-len(suf)] if name.endswith(suf) else name
                        if name.startswith('Unconfirmed') or not name:
                            name = 'file'
                        best = (name, st.st_size)
        except Exception:
            pass
        return best

    def _scan_installs(self):
        try:
            for pid in os.listdir('/proc'):
                if not pid.isdigit():
                    continue
                try:
                    cmd = open(f'/proc/{pid}/cmdline', 'rb').read().split(b'\0')
                except Exception:
                    continue
                words = [c.decode('utf-8', 'replace') for c in cmd if c]
                if len(words) < 2:
                    continue
                exe = os.path.basename(words[0])
                if exe in ('flatpak', 'apt', 'apt-get', 'snap') and words[1] in ('install', 'update', 'upgrade', 'remove', 'dist-upgrade'):
                    what = next((w for w in words[2:] if not w.startswith('-') and w not in ('flathub', 'y')), '')
                    if what.count('.') >= 2:                 # flatpak ids: com.spotify.Client -> Spotify
                        parts = what.split('.')
                        what = (parts[1] if parts[-1].lower() in ('client', 'app', 'desktop', 'application') else parts[-1]).title()
                    return (words[1], what or ('updates' if words[1] != 'install' else 'software'))
                if exe == 'mintinstall' or (exe.startswith('python') and any('mintupdate' in w and 'install' in w for w in words)):
                    return ('install', 'software')
        except Exception:
            pass
        return None

    def _tasks_set(self, dl, inst):
        now = time.monotonic()
        if dl:
            prev = getattr(self, '_dl', None)
            speed = 0
            if prev and prev[0] == dl[0] and now > prev[2]:
                speed = max(0, (dl[1] - prev[1]) / (now - prev[2]))
                speed = 0.6 * speed + 0.4 * prev[3]
            self._dl = (dl[0], dl[1], now, speed)
        else:
            self._dl = None
        self._inst = inst
        # registry: new tasks show live for a few seconds, then live in the Activity tab
        if not hasattr(self, 'tasks'):
            self.tasks, self.done = {}, []
        cur = {}
        if getattr(self, '_dl', None):
            cur['dl:' + self._dl[0]] = ('download', self._dl[0])
        if inst:
            cur[f'inst:{inst[0]}:{inst[1]}'] = ('install', f'{inst[1]}', inst[0])
        for k, v in cur.items():
            if k not in self.tasks:
                self.tasks[k] = {'kind': v[0], 'label': v[1], 'verb': v[2] if len(v) > 2 else 'download', 'start': now}
        for k in [k for k in self.tasks if k not in cur]:
            t = self.tasks.pop(k)
            self.done.insert(0, (t, time.time()))
            del self.done[4:]
            if t['kind'] == 'install':
                self._task_finished(t)
        self._retarget()
        if self.mode == 'live' or self.tasks:
            self.queue_draw()
        return False

    def _fresh_task(self):
        now = time.monotonic()
        fresh = [t for t in getattr(self, 'tasks', {}).values() if now - t['start'] < TASK_LIVE]
        if any(t['kind'] == 'download' for t in fresh):
            return 'dl'
        if fresh:
            return 'inst'
        return None

    def _task_finished(self, t):
        verb = {'install': 'installed', 'update': 'updated', 'upgrade': 'upgraded', 'remove': 'removed',
                'dist-upgrade': 'upgraded'}.get(t.get('verb'), 'finished')
        app = None
        if verb == 'installed':
            q = t['label'].lower()
            for info in Gio.AppInfo.get_all():
                if info.should_show() and q in (info.get_display_name() or '').lower():
                    app = info
                    break
        self.show_toast({'kind': 'taskdone', 'title': f'{t["label"]} {verb}', 'app': app}, 6)


    def _privacy_set(self, apps, cam):
        mic = bool(apps)
        if (mic and not self.mic_on) or (cam and not self.cam_on):
            self.mic_apps = apps
            self.toast = {'kind': 'privacy', 'until': time.monotonic() + 3.0, 'mic': mic, 'cam': cam,
                          'who': ', '.join(sorted(set(apps)))[:40] if apps else ''}
        changed = (mic, cam) != (self.mic_on, self.cam_on)
        self.mic_on, self.cam_on = mic, cam
        self._retarget()
        if changed:
            self.queue_draw()
        return False

    def _privacy_dots(self, cr, x, w, h, a):
        dx = x + w - 14
        if self.cam_on:
            cr.set_source_rgba(0.19, 0.84, 0.35, a); cr.arc(dx, h / 2, 3.2, 0, 2 * math.pi); cr.fill(); dx -= 10
        if self.mic_on:
            cr.set_source_rgba(1.0, 0.62, 0.04, a); cr.arc(dx, h / 2, 3.2, 0, 2 * math.pi); cr.fill()

    # ------------------------------------------------------------ smart: finished downloads + new screenshots
    def _watch_folders(self):
        dirs = []
        for name in (GLib.UserDirectory.DIRECTORY_DOWNLOAD, GLib.UserDirectory.DIRECTORY_PICTURES):
            d = GLib.get_user_special_dir(name)
            if d:
                dirs.append(d)
                if name == GLib.UserDirectory.DIRECTORY_PICTURES:
                    dirs.append(os.path.join(d, 'Screenshots'))
        for d in dirs:
            if os.path.isdir(d):
                try:
                    mon = Gio.File.new_for_path(d).monitor_directory(Gio.FileMonitorFlags.WATCH_MOVES, None)
                    mon.connect('changed', self._dir_changed)
                    self._monitors.append(mon)
                except Exception:
                    pass

    PARTIAL = ('.part', '.crdownload', '.tmp', '.download', '.partial', '~')

    def _dir_changed(self, mon, f, other, ev):
        if ev in (Gio.FileMonitorEvent.MOVED_IN, Gio.FileMonitorEvent.RENAMED) and other is not None and ev == Gio.FileMonitorEvent.RENAMED:
            f = other
        if ev not in (Gio.FileMonitorEvent.CHANGES_DONE_HINT, Gio.FileMonitorEvent.MOVED_IN, Gio.FileMonitorEvent.RENAMED,
                      Gio.FileMonitorEvent.CREATED, Gio.FileMonitorEvent.CHANGED):
            return
        if ev in (Gio.FileMonitorEvent.CREATED, Gio.FileMonitorEvent.CHANGED) and not (f.get_path() or '').endswith(self.PARTIAL):
            return
        path = f.get_path()
        if path and path.endswith(self.PARTIAL) and ev in (Gio.FileMonitorEvent.CREATED, Gio.FileMonitorEvent.CHANGES_DONE_HINT,
                                                         Gio.FileMonitorEvent.CHANGED):
            self._scan_tasks_soon()           # a download just started: show it right away
            return
        if not path or os.path.basename(path).startswith('.') or path.endswith(self.PARTIAL) or path in self._file_seen:
            return
        GLib.timeout_add(1200, lambda: (self._file_ready(path), False)[1])

    def _file_ready(self, path):
        if path in self._file_seen or not os.path.isfile(path) or path.endswith(self.PARTIAL):
            return
        if time.time() - os.path.getmtime(path) > 30:
            return
        self._file_seen.add(path)
        name = os.path.basename(path)
        shot = name.lower().startswith(('screenshot', 'screen shot'))
        thumb = None
        try:
            if name.lower().endswith(('.png', '.jpg', '.jpeg', '.webp', '.gif')):
                thumb = GdkPixbuf.Pixbuf.new_from_file_at_size(path, 80, 80)
        except Exception:
            pass
        uri = Gio.File.new_for_path(path).get_uri()
        if uri not in self.shelf:
            self.shelf.append(uri)
            self.shelf = self.shelf[-12:]
            self._save_shelf()
        self.toast = {'kind': 'file', 'until': time.monotonic() + 4.0, 'name': name, 'path': path,
                      'thumb': thumb, 'shot': shot}
        self._retarget()

    # ------------------------------------------------------------ smart: clipboard history (memory only)
    def _clip_changed(self, clip, ev):
        clip.request_text(self._clip_text)

    def _clip_text(self, clip, txt):
        if not txt or not txt.strip() or len(txt) > 20000:
            return
        if txt in self.clips:
            self.clips.remove(txt)
        self.clips.insert(0, txt)
        del self.clips[15:]

    def nconf(self, key, default=None):
        return self.shell.conf.get('notch', {}).get(key, default)

    def set_nconf(self, key, value):
        self.shell.conf.setdefault('notch', {})[key] = value
        save_conf(self.shell.conf)
        if key == 'glow':
            self._apply_shape()
        if key == 'bounce':
            k, d = (300, 17) if value else (260, 26)
            for sp in (self.w, self.h, self.r):
                sp.k, sp.d = k, d
        self._retarget()
        self.queue_draw()

    # ------------------------------------------------------------ geometry
    def place(self):
        geo, _ = primary_geometry()
        self.move(geo.x + (geo.width - self.WW) // 2, geo.y)

    def _box(self):
        w, h = self.w.v, self.h.v
        x = (self.MAXW + 2 * EAR + 4 + 2 * GLOW - w) / 2
        return x, 0, w, h

    def _apply_shape(self):
        win = self.get_window()
        if not win:
            return
        x, y, w, h = self._box()
        s = self.s
        g = GLOW if self.nconf('glow', True) else 0
        vis = cairo.Region(cairo.RectangleInt(int((x - EAR - g) * s), 0, int((w + 2 * EAR + 2 * g) * s) + 2, int((h + g) * s) + 2))
        win.shape_combine_region(vis, 0, 0)
        # the halo is only light: clicks/hover still use the notch itself
        self.input_shape_combine_region(cairo.Region(cairo.RectangleInt(int((x - EAR) * s), 0, int((w + 2 * EAR) * s) + 2, int(h * s) + 2)))

    # ------------------------------------------------------------ state machine
    def _target(self):
        m = self.shell.media
        if self.opened:
            return 'open', 520, 196, 30
        if self.hover:
            return 'peek', 430, 96, 26
        now = time.monotonic()
        if self.hud and self.hud['until'] > now:
            return 'hud', 330, 38, 19
        if self.toast and self.toast['until'] > now:
            if self.toast.get('kind') == 'file':
                return 'toast', 400, 70, 28
            return 'toast', 380, 58, 26
        if not self.nconf('live', True):
            return self._idle_target()
        if self.timer_end:
            return 'live', 290 if self.pomo else 270, 28, 10
        ft = self._fresh_task()
        if ft == 'dl' and getattr(self, '_dl', None):
            return 'live', 330, 30, 12
        if ft == 'inst' and getattr(self, '_inst', None):
            return 'live', 300, 28, 11
        if self.mic_on or self.cam_on:
            return 'live', 250, 26, 11
        nr = self.shell.reminders.next() if getattr(self.shell, 'reminders', None) else None
        if nr and 0 < nr['when'] - time.time() <= 15 * 60:
            return 'live', 300, 28, 10
        if m.active and m.status == 'Playing':
            return 'live', 290, 28, 10
        return self._idle_target()

    def _bt_devices(self):
        bb = getattr(self.shell, 'btbatt', None)
        return list(bb.connected.items()) if bb and bb.connected else []

    def _idle_target(self):
        style = self.nconf('idle_style', 'camera')
        extra = (26 if (self.mic_on or self.cam_on) else 0) + (24 if getattr(self, 'tasks', None) else 0) + \
            (46 if self._bt_devices() else 0)
        if style == 'info':
            return 'idle', 206 + extra, 22, 9
        if style == 'minimal':
            return 'idle', 96 + extra, 18, 8
        return 'idle', 124 + extra, 22, 9

    def _retarget(self):
        mode, w, h, r = self._target()
        changed = mode != self.mode or (w, h, r) != (self.w.target, self.h.target, self.r.target)
        if mode != self.mode:
            self.mode = mode
            self.content.snap(0.0)
            self.content.set(1.0)
        self.w.set(w); self.h.set(h); self.r.set(r)
        if changed:
            self._animate()

    def _animate(self):
        if not self._anim_src:
            self._last = time.monotonic()
            self._anim_src = GLib.timeout_add(16, self._frame)

    def _frame(self):
        now = time.monotonic()
        dt = min(0.05, now - self._last)
        self._last = now
        moving = False
        for sp in (self.w, self.h, self.r, self.content):
            moving |= sp.step(dt)
        self.wave += dt * 7
        self._apply_shape()
        self.queue_draw()
        continuous = (self.mode == 'live' and self._fresh_task()) or \
            (self.mode in ('live', 'peek', 'open') and self.shell.media.status == 'Playing') or \
            (self.toast and self.toast.get('kind') == 'timerdone' and self.toast['until'] > now)
        if moving:
            return True
        slow = (self.mode == 'live' and self._fresh_task() and self.shell.media.status != 'Playing')
        if slow:
            # spinners / progress sweeps: a plain repaint 8x a second, no spring/shape work
            self._anim_src = None
            if not getattr(self, '_slow_src', None):
                self._slow_src = GLib.timeout_add(125, self._slow_tick)
            return False
        if continuous:
            return True
        self._anim_src = None
        return False

    def _slow_tick(self):
        if self.mode == 'live' and self._fresh_task() and not self._anim_src:
            self.queue_draw()
            return True
        self._slow_src = None
        return False

    def _tick(self):
        now = time.monotonic()
        if self.timer_end and now >= self.timer_end and self.pomo:
            if self.pomo['phase'] == 'work':
                self.pomo['n'] += 1
                self.pomo['phase'] = 'break'
                self._dnd(False)
                self.timer_start(15 * 60 if self.pomo['n'] % 4 == 0 else 5 * 60)
                self.toast = {'kind': 'pomo', 'until': now + 4, 'text': 'Break time', 'sub': f'{self.pomo["n"]} focus session{"s" if self.pomo["n"] != 1 else ""} done'}
            else:
                self.pomo['phase'] = 'work'
                self._dnd(True)
                self.timer_start(25 * 60)
                self.toast = {'kind': 'pomo', 'until': now + 4, 'text': 'Back to focus', 'sub': 'Do Not Disturb is on'}

        elif self.timer_end and now >= self.timer_end:
            self.timer_end = None
            self.timer_left = 0
            self.notify('timerdone')

            if shutil.which('canberra-gtk-play'):
                spawn(['canberra-gtk-play', '-i', 'complete'])
        if (self.hud and self.hud['until'] <= now) or (self.toast and self.toast['until'] <= now):
            if self.hud and self.hud['until'] <= now:
                self.hud = None
            if self.toast and self.toast['until'] <= now:
                self.toast = None
        self._retarget()
        if self.mode != 'idle' or getattr(self, 'tasks', None):   # idle notch is static unless something runs
            self.queue_draw()
        return True

    # ------------------------------------------------------------ events from services
    def notify(self, kind):
        now = time.monotonic()
        if kind in ('volume', 'brightness'):
            self.hud = {'kind': kind, 'until': now + 1.6}
        elif kind == 'track':
            m = self.shell.media
            if m.active and m.status == 'Playing' and not self.opened:
                self.toast = {'kind': 'track', 'until': now + 3.0}
        elif kind.startswith('wifi:'):
            ssid = kind[5:]
            self.toast = {'kind': 'wifi', 'ssid': ssid, 'until': now + 3.0}
            self._glow_t = now
        elif kind in ('plugged', 'unplugged', 'lowbattery', 'timerdone', 'lowpower-on', 'lowpower-off'):
            self.toast = {'kind': kind, 'until': now + (6.0 if kind == 'timerdone' else 3.0)}
            self._glow_t = now
        self._retarget()
        self.queue_draw()

    # ------------------------------------------------------------ input
    def _enter(self, _w, ev):
        if self._close_src:
            GLib.source_remove(self._close_src); self._close_src = None
        if not self.hover and not self._hover_src:
            self._hover_src = GLib.timeout_add(110, self._do_hover)

    def _do_hover(self):
        self._hover_src = None
        self.hover = True
        self._retarget()
        return False

    def _leave(self, _w, ev):
        if ev.detail == Gdk.NotifyType.INFERIOR or self._dragging:
            return
        if self._hover_src:
            GLib.source_remove(self._hover_src); self._hover_src = None
        self._schedule_close(450 if self.opened else 160)

    def _schedule_close(self, ms):
        if self._close_src:
            GLib.source_remove(self._close_src)
        self._close_src = GLib.timeout_add(ms, self._close)

    def _close(self):
        self._close_src = None
        self.hover = False
        self.opened = False
        self._retarget()
        return False

    def _motion(self, _w, ev):
        self._hover_xy = (ev.x / self.s, ev.y / self.s)
        if self._press_item is not None and (ev.state & Gdk.ModifierType.BUTTON1_MASK):
            px, py = self._press_xy
            if abs(ev.x - px) + abs(ev.y - py) > 8 and not self._dragging:
                self._dragging = self._press_item
                tl = Gtk.TargetList.new([Gtk.TargetEntry.new('text/uri-list', 0, 0)])
                ctx = self.drag_begin_with_coordinates(tl, Gdk.DragAction.COPY | Gdk.DragAction.MOVE, 1, ev, -1, -1)
                pb = load_icon(self._icon_for(self._dragging), 48)
                if ctx and pb:
                    Gtk.drag_set_icon_pixbuf(ctx, pb, 24, 24)
                self._press_item = None
        if self.mode in ('open', 'peek'):
            self.queue_draw()

    def _hit(self, ev):
        x, y = ev.x / self.s, ev.y / self.s
        for hx, hy, hw, hh, cb, *extra in reversed(self.hot):
            if hx <= x <= hx + hw and hy <= y <= hy + hh:
                return cb, extra, x, y
        return None, None, x, y

    def _press(self, _w, ev):
        if ev.button == 3:
            self.shell.context_menu(ev)
            return True
        if ev.button != 1:
            return False
        cb, extra, x, y = self._hit(ev)
        self._press_xy = (ev.x, ev.y)
        if extra and extra[0] == 'shelf':
            self._press_item = extra[1]
            self._press_cb = cb
            return True
        if cb:
            cb(x, y)
            self.queue_draw()
            return True
        if not self.opened:
            self.opened = True
            self._retarget()
        return True

    def _release(self, _w, ev):
        if self._press_item is not None and not self._dragging:
            self._press_cb(0, 0)
        self._press_item = None
        return True

    def _scroll(self, _w, ev):
        # scroll on the island = volume (like a media key)
        d = 0
        if ev.direction == Gdk.ScrollDirection.UP:
            d = 0.05
        elif ev.direction == Gdk.ScrollDirection.DOWN:
            d = -0.05
        elif ev.direction == Gdk.ScrollDirection.SMOOTH:
            d = -ev.delta_y * 0.05
        if d:
            v = self.shell.volume
            v.set(v.level + d)
            self.notify('volume')
        return True

    # ------------------------------------------------------------ shelf
    def _load_shelf(self):
        try:
            items = json.load(open(SHELF_FILE))
            return [u for u in items if Gio.File.new_for_uri(u).query_exists(None)]
        except Exception:
            return []

    def _save_shelf(self):
        try:
            os.makedirs(CONF_DIR, exist_ok=True)
            json.dump(self.shelf, open(SHELF_FILE, 'w'))
        except Exception:
            pass

    def _drag_motion(self, w, ctx, x, y, t):
        if not self.opened or self.tab != 'shelf':
            self.opened = True
            self.tab = 'shelf'
            self._retarget()
        if self._close_src:
            GLib.source_remove(self._close_src); self._close_src = None
        Gdk.drag_status(ctx, Gdk.DragAction.COPY, t)
        return True

    def _drop(self, w, ctx, x, y, data, info, t):
        for u in data.get_uris() or []:
            if self._dragging and u == self._dragging:
                continue
            if u not in self.shelf:
                self.shelf.append(u)
        self.shelf = self.shelf[-12:]
        self._save_shelf()
        self.queue_draw()

    def _drag_get(self, w, ctx, data, info, t):
        if self._dragging:
            data.set_uris([self._dragging])

    def _icon_for(self, uri):
        try:
            f = Gio.File.new_for_uri(uri)
            inf = f.query_info('standard::icon', Gio.FileQueryInfoFlags.NONE, None)
            return inf.get_icon()
        except Exception:
            return 'text-x-generic'

    # ------------------------------------------------------------ timer
    def timer_start(self, secs=None):
        if secs:
            self.timer_total = secs
            self.timer_left = secs
        if not self.timer_left:
            self.timer_left = self.timer_total
        self.timer_end = time.monotonic() + self.timer_left

    def timer_pause(self):
        if self.timer_end:
            self.timer_left = max(0, self.timer_end - time.monotonic())
            self.timer_end = None

    def timer_reset(self):
        self.timer_end = None
        self.timer_left = 0
        if self.pomo:
            self.pomo = None
            self._dnd(False)

    def pomo_start(self):
        self.pomo = {'phase': 'work', 'n': 0}
        self._dnd(True)
        self.timer_start(25 * 60)
        self._retarget()

    def _dnd(self, on):
        v = 'true' if on else 'false'
        if subprocess.call(['xfconf-query', '-c', 'xfce4-notifyd', '-p', '/do-not-disturb', '-s', v], stderr=subprocess.DEVNULL) != 0:
            spawn(['xfconf-query', '-c', 'xfce4-notifyd', '-p', '/do-not-disturb', '-n', '-t', 'bool', '-s', v])

    def timer_remaining(self):
        if self.timer_end:
            return max(0, self.timer_end - time.monotonic())
        return self.timer_left or self.timer_total

    # ------------------------------------------------------------ drawing
    def _draw(self, _w, cr):
        clear(cr)
        cr.scale(self.s, self.s)
        self.hot = []
        x, y, w, h = self._box()
        r = self.r.v
        tint = self.shell.media.tint if self.shell.media.active else RED
        # red halo: soft when idle, bright when hovered / open
        if self.nconf('glow', True):
            strength = 1.0 if (self.hover or self.opened) else 0.62
            for i in range(GLOW, 0, -1):
                t = 1 - i / GLOW
                rrect(cr, x - i, y - r - i, w + 2 * i, h + r + 2 * i, r + i)
                cr.set_source_rgba(*RED_HI, 0.085 * strength * (0.25 + t * t))
                cr.fill()
        # body
        rrect(cr, x, y - r, w, h + r, r)
        cr.set_source_rgba(0, 0, 0, 1)
        cr.fill()
        if self.nconf('glow', True):
            # glowing rim
            rim = cairo.LinearGradient(0, 0, 0, h)
            hot = self.hover or self.opened
            rim.add_color_stop_rgba(0, *RED, 0.0)
            rim.add_color_stop_rgba(0.55, *RED, 0.35 if not hot else 0.7)
            rim.add_color_stop_rgba(1, *RED_HI, 0.75 if not hot else 1.0)
            rrect(cr, x + 0.6, y - r, w - 1.2, h + r - 0.6, r)
            cr.set_source(rim)
            cr.set_line_width(1.4 if not hot else 1.8)
            cr.stroke()
        # subtle inner glow on bigger states
        big = max(0, min(1, (h - 34) / 60))
        if big > 0:
            g = cairo.LinearGradient(0, h - 40, 0, h)
            g.add_color_stop_rgba(0, *tint, 0)
            g.add_color_stop_rgba(1, *tint, 0.10 * big)
            rrect(cr, x, y - r, w, h + r, r)
            cr.set_source(g)
            cr.fill()
        ga = 1 - (time.monotonic() - self._glow_t) / 1.4
        if ga > 0:
            rrect(cr, x + 1, y - r, w - 2, h + r - 1, r)
            cr.set_source_rgba(*RED_HI, 0.9 * ga * (0.6 + 0.4 * math.sin(time.time() * 10)))
            cr.set_line_width(2.2)
            cr.stroke()
            self._animate()
        a = max(0.0, min(1.0, self.content.v))
        # only draw content once the shape is close to its target size
        sizeok = 1 - min(1, abs(self.w.v - self.w.target) / 60 + abs(self.h.v - self.h.target) / 30)
        a *= max(0.0, sizeok)
        if a <= 0.02:
            return
        cr.save()
        rrect(cr, x, y, w, h, r)
        cr.clip()
        getattr(self, 'draw_' + self.mode)(cr, x, y, w, h, a, tint)
        cr.restore()

    def _bars(self, cr, x, y, n, height, color, a, playing=True):
        for i in range(n):
            if playing:
                amp = 0.25 + 0.75 * abs(math.sin(self.wave * (0.9 + i * 0.37) + i * 1.7)) * \
                    (0.6 + 0.4 * abs(math.sin(self.wave * 0.31 + i)))
            else:
                amp = 0.18
            bh = max(2.5, height * amp)
            rrect(cr, x + i * 5, y + (height - bh) / 2, 3, bh, 1.5)
            cr.set_source_rgba(*color, a)
            cr.fill()

    def draw_idle(self, cr, x, y, w, h, a, tint):
        if self.nconf('idle_style', 'camera') == 'info':
            now = datetime.now()
            text(cr, hm(now, self.shell.conf, ampm=False), x + 14, (h - 15) / 2, 9, TXT, 'Bold', a)
            b = self.shell.battery
            if b.level is not None:
                bx = x + w - 44 - (26 if (self.mic_on or self.cam_on) else 0)
                text(cr, f'{round(b.level * 100)}', bx, (h - 15) / 2, 9, GREEN if b.charging else TXT, 'Bold', a, 'right')
                rrect(cr, bx + 4, h / 2 - 4, 18, 8, 2.5); cr.set_source_rgba(1, 1, 1, 0.45 * a); cr.set_line_width(1); cr.stroke()
                rrect(cr, bx + 5.5, h / 2 - 2.5, max(1.5, 15 * b.level), 5, 1.5)
                cr.set_source_rgba(*(GREEN if b.charging else (1, 1, 1)), a); cr.fill()
        devs = self._bt_devices()
        if devs:
            # connected Bluetooth device: headset/BT icon + battery, like AirPods on a Mac
            _, (name, batt, icon) = devs[0]
            dx = x + w - 52 - (26 if (self.mic_on or self.cam_on) else 0)
            glyph(cr, 'headset' if 'audio' in (icon or '') or 'head' in (icon or '') else 'bt', dx + 7, h / 2, 6.5, TXT, a)
            if batt is not None:
                col = RED if batt <= 15 else (GREEN if batt > 50 else (1.0, 0.8, 0.1))
                text(cr, f'{batt}%', dx + 16, (h - 14) / 2, 8.5, col, 'Bold', a)
        if getattr(self, 'tasks', None):
            # background activity: a small red ring that steps round once a second
            rx = x + 16
            cr.set_line_width(1.8)
            cr.new_path(); cr.set_source_rgba(1, 1, 1, 0.15 * a); cr.arc(rx, h / 2, 5, 0, 2 * math.pi); cr.stroke()
            st = (int(time.time()) % 8) * math.pi / 4
            cr.new_path(); cr.set_source_rgba(*RED_HI, a); cr.arc(rx, h / 2, 5, st, st + math.pi * 0.6); cr.stroke()
        # the camera, like the real notch
        cr.set_source_rgba(0.07, 0.07, 0.11, a)
        cr.arc(x + w / 2, h / 2, 2.8, 0, 2 * math.pi)
        cr.fill()
        cr.set_source_rgba(0.16, 0.18, 0.32, a * 0.8)
        cr.arc(x + w / 2 - 0.8, h / 2 - 0.8, 1.2, 0, 2 * math.pi)
        cr.fill()
        self._privacy_dots(cr, x, w, h, a)

    def _spinner(self, cr, cx, cy, r, a):
        t = time.time() * 6
        for i in range(8):
            ang = i * math.pi / 4
            al = ((i - t) % 8) / 8
            cr.set_source_rgba(*RED_HI, a * (0.25 + 0.75 * al))
            cr.set_line_width(1.6); cr.set_line_cap(cairo.LINE_CAP_ROUND)
            cr.move_to(cx + math.cos(ang) * r * 0.45, cy + math.sin(ang) * r * 0.45)
            cr.line_to(cx + math.cos(ang) * r, cy + math.sin(ang) * r)
            cr.stroke()

    def draw_live(self, cr, x, y, w, h, a, tint):
        m = self.shell.media
        if not self.timer_end:
            dl = getattr(self, '_dl', None) if self._fresh_task() == 'dl' else None
            if dl:
                name, size, _, speed = dl
                glyph(cr, 'down', x + 20, h / 2, 7, RED_HI, a)
                text(cr, name, x + 34, (h - 15) / 2, 9, TXT, 'Bold', a, width=w - 170)
                mb = size / 1e6
                sp = f'{speed / 1e6:.1f} MB/s' if speed > 1e5 else (f'{speed / 1e3:.0f} KB/s' if speed else '')
                text(cr, f'{mb:.0f} MB  {sp}', x + w - 16, (h - 15) / 2, 9, RED_HI, 'Bold', a, 'right')
                # indeterminate progress sweep along the bottom
                ph = (time.time() * 0.5) % 1
                rrect(cr, x + 16, h - 4, w - 32, 2, 1); cr.set_source_rgba(1, 1, 1, 0.12 * a); cr.fill()
                rrect(cr, x + 16 + (w - 32) * ph * 0.7, h - 4, (w - 32) * 0.3, 2, 1); cr.set_source_rgba(*RED, a); cr.fill()
                return
            inst = getattr(self, '_inst', None) if self._fresh_task() == 'inst' else None
            if inst:
                verb, what = inst
                self._spinner(cr, x + 20, h / 2, 6.5, a)
                label = {'install': 'Installing', 'update': 'Updating', 'upgrade': 'Upgrading', 'remove': 'Removing',
                         'dist-upgrade': 'Upgrading'}.get(verb, 'Working')
                text(cr, f'{label} {what}', x + 36, (h - 15) / 2, 9, TXT, 'Bold', a, width=w - 60)
                return
            if (self.mic_on or self.cam_on) and not (m.active and m.status == 'Playing'):
                col = (0.19, 0.84, 0.35) if self.cam_on else (1.0, 0.62, 0.04)
                cr.set_source_rgba(*col, a); cr.arc(x + 20, h / 2, 4, 0, 2 * math.pi); cr.fill()
                what = 'Camera' if self.cam_on else 'Mic'
                who = ', '.join(sorted(set(self.mic_apps)))[:24] if self.mic_apps else ''
                text(cr, f'{what}{" · " + who if who else ""}', x + 32, (h - 15) / 2, 9, TXT, 'Bold', a, width=w - 50)
                return
        nr = self.shell.reminders.next() if getattr(self.shell, 'reminders', None) else None
        if not self.timer_end and nr and 0 < nr['when'] - time.time() <= 15 * 60 and not (m.active and m.status == 'Playing'):
            glyph(cr, 'bell', x + 22, h / 2, 7, RED_HI, a)
            text(cr, nr['title'], x + 36, (h - 16) / 2, 9.5, TXT, 'Bold', a, width=w - 120)
            left = int(nr['when'] - time.time())
            text(cr, f'in {left // 60 + 1} min', x + w - 16, (h - 16) / 2, 9.5, RED_HI, 'Bold', a, 'right')
            return
        if self.timer_end and self.pomo:
            rem = self.timer_remaining()
            lab = 'Focus' if self.pomo['phase'] == 'work' else 'Break'
            col = RED_HI if self.pomo['phase'] == 'work' else GREEN
            text(cr, lab, x + 18, (h - 16) / 2, 9.5, col, 'Bold', a)
            text(cr, f'{int(rem // 60)}:{int(rem % 60):02d}', x + w - 16, (h - 17) / 2, 10.5, col, 'Bold', a, 'right')
            self._privacy_dots(cr, x - 60, w, h, a)
            return
        if m.active and m.status == 'Playing':
            art_square(cr, m.art, x + 12, (h - 18) / 2, 18, 5)
        if self.timer_end:
            rem = self.timer_remaining()
            glyph(cr, 'timer', x + w - (92 if m.active and m.status == 'Playing' else 70), h / 2, 8, RED, a)
            text(cr, f'{int(rem // 60)}:{int(rem % 60):02d}', x + w - 16, (h - 17) / 2, 10.5, RED_HI, 'Bold', a, 'right')
            if m.active and m.status == 'Playing':
                self._bars(cr, x + w - 140, (h - 16) / 2, 5, 16, tint, a)
        else:
            self._bars(cr, x + w - 40 - (20 if (self.mic_on or self.cam_on) else 0), (h - 14) / 2, 5, 14, tint, a)
        self._privacy_dots(cr, x, w, h, a)

    def draw_hud(self, cr, x, y, w, h, a, tint):
        kind = self.hud['kind'] if self.hud else 'volume'
        if kind == 'volume':
            v = self.shell.volume
            lvl, icon = (0 if v.muted else v.level), ('mute' if v.muted or v.level == 0 else 'speaker')
        else:
            lvl, icon = (self.shell.brightness.level or 0), 'sun'
        glyph(cr, icon, x + 26, h / 2, 9, TXT, a)
        bx, bw = x + 48, w - 110
        rrect(cr, bx, h / 2 - 3, bw, 6, 3); cr.set_source_rgba(1, 1, 1, 0.16 * a); cr.fill()
        rrect(cr, bx, h / 2 - 3, max(6, bw * min(1, lvl)), 6, 3); cr.set_source_rgba(*RED, a); cr.fill()
        text(cr, f'{round(lvl * 100)}%', x + w - 20, (h - 16) / 2, 10, TXT, 'Bold', a, 'right')

    def draw_toast(self, cr, x, y, w, h, a, tint):
        k = self.toast['kind'] if self.toast else ''
        b = self.shell.battery
        if k == 'track':
            m = self.shell.media
            art_square(cr, m.art, x + 14, 10, 38, 10)
            text(cr, m.title, x + 62, 10, 11, TXT, 'Bold', a, width=w - 130)
            text(cr, m.artist, x + 62, 29, 9.5, TXT_DIM, 'Regular', a, width=w - 130)
            self._bars(cr, x + w - 44, 20, 5, 18, tint, a)
        elif k in ('plugged', 'unplugged', 'lowbattery'):
            col = GREEN if k == 'plugged' else (RED if k == 'lowbattery' else TXT)
            label = {'plugged': 'Charging', 'unplugged': 'On battery', 'lowbattery': 'Battery low'}[k]
            glyph(cr, 'bolt', x + 30, h / 2, 13, col, a)
            text(cr, label, x + 54, (h - 20) / 2, 12, TXT, 'Bold', a)
            lvl = b.level or 0
            bx, by = x + w - 86, h / 2 - 9
            rrect(cr, bx, by, 44, 18, 5); cr.set_source_rgba(1, 1, 1, 0.35 * a); cr.set_line_width(1.4); cr.stroke()
            rrect(cr, bx + 46, by + 5, 3, 8, 1.5); cr.fill()
            rrect(cr, bx + 3, by + 3, max(3, 38 * lvl), 12, 3); cr.set_source_rgba(*col, a); cr.fill()
            text(cr, f'{round(lvl * 100)}%', x + w - 92, (h - 18) / 2, 10.5, col, 'Bold', a, 'right')
        elif k in ('lowpower-on', 'lowpower-off'):
            on = k == 'lowpower-on'
            col = (1.0, 0.8, 0.1) if on else GREEN
            glyph(cr, 'bolt', x + 30, h / 2, 13, col, a)
            text(cr, 'Low Power Mode ' + ('on' if on else 'off'), x + 54, 10, 11.5, TXT, 'Bold', a)
            text(cr, 'screen dimmed to save battery' if on else 'brightness restored', x + 54, 30, 9.5, TXT_DIM, 'Regular', a)
        elif k == 'reminder':
            glyph(cr, 'bell', x + 30, h / 2, 12, RED_HI, a * (0.6 + 0.4 * abs(math.sin(time.time() * 6))))
            text(cr, self.toast.get('title', 'Reminder'), x + 56, 10, 11.5, TXT, 'Bold', a, width=w - 160)
            text(cr, 'Reminder', x + 56, 30, 9.5, TXT_DIM, 'Regular', a)
            bx = x + w - 84
            rrect(cr, bx, 15, 66, 28, 14); cr.set_source_rgba(*RED, a); cr.fill()
            text(cr, 'Done', bx + 33, 21, 10, (1, 1, 1), 'Bold', a, 'center')
            self.hot.append((bx, 15, 66, 28, lambda *_: self._dismiss_toast()))
        elif k in ('bt-connected', 'bt-disconnected', 'bt-low'):
            name, batt, icon = self.toast.get('dev', ('Device', None, 'bluetooth'))
            pb = load_icon(icon if Gtk.IconTheme.get_default().has_icon(icon) else 'bluetooth', 32)
            if pb:
                Gdk.cairo_set_source_pixbuf(cr, pb, x + 16, (h - 32) / 2); cr.paint_with_alpha(a)
            text(cr, name, x + 58, 10, 11.5, TXT, 'Bold', a, width=w - 170)
            sub = {'bt-connected': 'Connected', 'bt-disconnected': 'Disconnected', 'bt-low': 'Battery low'}[k]
            text(cr, sub, x + 58, 30, 9.5, TXT_DIM, 'Regular', a)
            if batt is not None:
                col = RED if batt <= 15 else (GREEN if batt > 50 else (1.0, 0.8, 0.1))
                cx_, cy_ = x + w - 38, h / 2
                cr.set_line_width(3.5); cr.new_path(); cr.set_source_rgba(1, 1, 1, 0.15 * a); cr.arc(cx_, cy_, 15, 0, 2 * math.pi); cr.stroke()
                cr.new_path(); cr.set_source_rgba(*col, a); cr.arc(cx_, cy_, 15, -math.pi / 2, -math.pi / 2 + 2 * math.pi * batt / 100); cr.stroke()
                text(cr, f'{batt}', cx_, cy_ - 8, 9, TXT, 'Bold', a, 'center')
        elif k == 'wifi':
            ssid = self.toast.get('ssid', '')
            cx_, cy_ = x + 30, h / 2 + 7
            cr.set_line_cap(cairo.LINE_CAP_ROUND)
            for i, rr in enumerate((16, 11, 6)):
                cr.set_source_rgba(*(RED_HI if ssid else MUTED), a); cr.set_line_width(2.4)
                cr.new_path(); cr.arc(cx_, cy_, rr, math.radians(225), math.radians(315)); cr.stroke()
            cr.arc(cx_, cy_, 2, 0, 2 * math.pi); cr.fill()
            text(cr, f'Connected to {ssid}' if ssid else 'Wi-Fi disconnected', x + 56, 10, 11.5, TXT, 'Bold', a, width=w - 80)
            text(cr, 'Wi-Fi', x + 56, 30, 9.5, TXT_DIM, 'Regular', a)
        elif k == 'taskdone':
            cr.set_source_rgba(*GREEN, a); cr.arc(x + 30, h / 2, 11, 0, 2 * math.pi); cr.fill()
            cr.set_source_rgba(0, 0, 0, a); cr.set_line_width(2.2); cr.set_line_cap(cairo.LINE_CAP_ROUND)
            cr.move_to(x + 25, h / 2); cr.line_to(x + 29, h / 2 + 4); cr.line_to(x + 36, h / 2 - 4); cr.stroke()
            text(cr, self.toast.get('title', 'Done'), x + 52, 10, 11.5, TXT, 'Bold', a, width=w - 150)
            text(cr, 'finished in the background', x + 52, 30, 9.5, TXT_DIM, 'Regular', a)
            app = self.toast.get('app')
            if app:
                bx = x + w - 84
                rrect(cr, bx, 15, 66, 28, 14); cr.set_source_rgba(*RED, a); cr.fill()
                text(cr, 'Open', bx + 33, 21, 10, (1, 1, 1), 'Bold', a, 'center')
                self.hot.append((bx, 15, 66, 28, lambda *_, ap=app: (ap.launch([], Gdk.Display.get_default().get_app_launch_context()), self._dismiss_toast())))
        elif k == 'pomo':
            glyph(cr, 'timer', x + 30, h / 2, 13, RED_HI, a)
            text(cr, self.toast.get('text', ''), x + 56, 10, 11.5, TXT, 'Bold', a)
            text(cr, self.toast.get('sub', ''), x + 56, 30, 9.5, TXT_DIM, 'Regular', a)
        elif k == 'privacy':
            t = self.toast
            if t.get('cam'):
                cr.set_source_rgba(0.19, 0.84, 0.35, a); cr.arc(x + 30, h / 2, 7, 0, 2 * math.pi); cr.fill()
            if t.get('mic'):
                cr.set_source_rgba(1.0, 0.62, 0.04, a); cr.arc(x + (44 if t.get('cam') else 30), h / 2, 7, 0, 2 * math.pi); cr.fill()
            what = 'Camera and microphone' if t.get('cam') and t.get('mic') else ('Camera' if t.get('cam') else 'Microphone')
            text(cr, f'{what} in use', x + 62, 10, 11.5, TXT, 'Bold', a)
            text(cr, t.get('who') or 'An app is using it', x + 62, 30, 9.5, TXT_DIM, 'Regular', a, width=w - 90)
        elif k == 'file':
            t = self.toast
            if t.get('thumb'):
                pb = t['thumb']
                cr.save(); rrect(cr, x + 14, 10, 50, 50, 10); cr.clip()
                sc = 50 / min(pb.get_width(), pb.get_height())
                cr.translate(x + 14, 10); cr.scale(sc, sc); Gdk.cairo_set_source_pixbuf(cr, pb, 0, 0); cr.paint(); cr.restore()
            else:
                glyph(cr, 'down', x + 39, 35, 16, RED_HI, a)
            title = 'Screenshot saved' if t.get('shot') else 'Download finished'
            text(cr, title, x + 76, 12, 11.5, TXT, 'Bold', a)
            text(cr, t.get('name', ''), x + 76, 32, 9.5, TXT_DIM, 'Regular', a, width=w - 170)
            text(cr, 'added to Shelf', x + 76, 48, 8, MUTED, 'Regular', a)
            bx = x + w - 84
            rrect(cr, bx, 21, 66, 28, 14); cr.set_source_rgba(1, 1, 1, 0.14 * a); cr.fill()
            text(cr, 'Open', bx + 33, 27, 10, TXT, 'Bold', a, 'center')
            self.hot.append((bx, 21, 66, 28, lambda *_, p=t.get('path'): (spawn(['xdg-open', p]), self._dismiss_toast())))
        elif k == 'timerdone':
            p = 0.5 + 0.5 * math.sin(time.time() * 8)
            glyph(cr, 'timer', x + 30, h / 2, 13, RED, a * (0.5 + 0.5 * p))
            text(cr, 'Timer finished', x + 54, (h - 20) / 2, 12, TXT, 'Bold', a)
            self.hot.append((x + w - 86, h / 2 - 14, 70, 28, lambda *_: self._dismiss_toast()))
            rrect(cr, x + w - 86, h / 2 - 14, 70, 28, 14); cr.set_source_rgba(*RED, a); cr.fill()
            text(cr, 'Stop', x + w - 51, h / 2 - 9, 10, (1, 1, 1), 'Bold', a, 'center')

    def show_toast(self, d, secs=3.5):
        d['until'] = time.monotonic() + secs
        self.toast = d
        self._glow_t = time.monotonic()
        self._retarget()

    def _dismiss_toast(self):
        self.toast = None
        self._retarget()

    def _controls(self, cr, cx, cy, gap, r, a, big=False):
        m = self.shell.media
        for i, (k, cb) in enumerate((('prev', 'Previous'), ('pause' if m.status == 'Playing' else 'play', 'PlayPause'), ('next', 'Next'))):
            gx = cx + (i - 1) * gap
            hovered = abs(self._hover_xy[0] - gx) < gap / 2 and abs(self._hover_xy[1] - cy) < r * 1.6
            if hovered:
                cr.set_source_rgba(1, 1, 1, 0.12 * a)
                cr.arc(gx, cy, r * 1.55, 0, 2 * math.pi); cr.fill()
            glyph(cr, k, gx, cy, r * (1.25 if i == 1 else 1), TXT, a)
            self.hot.append((gx - gap / 2, cy - r * 1.6, gap, r * 3.2, (lambda *_ , c=cb: m.cmd(c))))

    def _progress(self, cr, x, y, w, a, tint, times=True):
        m = self.shell.media
        pos, ln = m.live_position(), m.length
        frac = pos / ln if ln else 0
        rrect(cr, x, y, w, 4, 2); cr.set_source_rgba(1, 1, 1, 0.16 * a); cr.fill()
        rrect(cr, x, y, max(4, w * frac), 4, 2); cr.set_source_rgba(*tint, a); cr.fill()
        self.hot.append((x, y - 7, w, 18, lambda px, py: m.seek_to(max(0, min(1, (px - x) / w)))))
        if times:
            fmt = lambda s: f'{int(s // 60)}:{int(s % 60):02d}'
            text(cr, fmt(pos), x, y + 8, 8, MUTED, 'Regular', a)
            if ln:
                text(cr, '-' + fmt(max(0, ln - pos)), x + w, y + 8, 8, MUTED, 'Regular', a, 'right')

    def _info_line(self, cr, x, y, a, align='left', right=None):
        """weather · battery line"""
        parts = []
        wt = self.shell.weather
        if wt and wt.temp and self.nconf('weather', True):
            parts.append(f'{wt.icon} {wt.temp}')
        b = self.shell.battery
        if b.level is not None:
            parts.append(f'{"⚡" if b.charging else "▮"} {round(b.level * 100)}%')
        s = '   '.join(parts)
        text(cr, s, right if right else x, y, 9, TXT_DIM, 'Regular', a, align)

    def draw_peek(self, cr, x, y, w, h, a, tint):
        m = self.shell.media
        if self.now_playing():
            art_square(cr, m.art, x + 18, 16, 64, 14)
            text(cr, m.title, x + 96, 18, 11.5, TXT, 'Bold', a, width=w - 230)
            text(cr, m.artist or m.album, x + 96, 38, 9.5, TXT_DIM, 'Regular', a, width=w - 230)
            self._bars(cr, x + w - 44, 18, 5, 16, tint, a, m.status == 'Playing')
            self._progress(cr, x + 96, 66, w - 230, a, tint, times=False)
            self._controls(cr, x + w - 72, 62, 30, 8, a)
        else:
            now = datetime.now()
            text(cr, hm(now, self.shell.conf), x + 24, 14, 26, RED_HI, 'Light', a)
            text(cr, now.strftime('%A, %d %B'), x + 24, 58, 10, RED_HI, 'Regular', 0.8 * a)
            self._info_line(cr, x, 22, a, 'right', right=x + w - 24)
            text(cr, 'click to open · drop files to shelve', x + w - 24, 58, 8.5, MUTED, 'Regular', a, 'right')

    def draw_open(self, cr, x, y, w, h, a, tint):
        # tabs
        icons = {'media': 'music', 'shelf': 'tray', 'timer': 'timer', 'remind': 'bell', 'notes': 'note', 'clip': 'clip'}
        tabs = [(t, icons[t]) for t in self.nconf('tabs', list(icons)) if t in icons] + [('settings', 'gear')]
        if self._bt_devices():
            tabs.insert(1 if tabs and tabs[0][0] == 'media' else 0, ('devices', 'bt'))
        if getattr(self, 'tasks', None) or getattr(self, 'done', None):
            tabs.insert(0, ('tasks', 'down'))
        if self.tab not in [t for t, _ in tabs]:
            self.tab = tabs[0][0]
        for i, (name, ic) in enumerate(tabs):
            tx = x + 22 + i * 38
            if self.tab == name:
                rrect(cr, tx - 4, 10, 34, 26, 13); cr.set_source_rgba(*RED, 0.9 * a); cr.fill()
            glyph(cr, ic, tx + 13, 23, 8, TXT, a)
            if name == 'shelf' and self.shelf:
                cr.set_source_rgba(*RED_HI, a); cr.arc(tx + 25, 14, 4, 0, 2 * math.pi); cr.fill()
            self.hot.append((tx - 4, 10, 34, 26, (lambda *_, n=name: setattr(self, 'tab', n))))
        self._info_line(cr, x, 16, a, 'right', right=x + w - 24)
        getattr(self, 'tab_' + self.tab)(cr, x, 44, w, h - 44, a, tint)

    def _spotify_card(self, cr, x, y, w, a):
        """Media tab when nothing plays: a themed Spotify card that opens (or wakes) the Spotify app."""
        app = app_info('com.spotify.Client.desktop') or app_info('spotify.desktop') or app_info('spotify_spotify.desktop')
        cx, cy, cw, ch = x + w - 262, y + 52, 240, 64
        rrect(cr, cx, cy, cw, ch, 18); cr.set_source_rgba(1, 1, 1, 0.07 * a); cr.fill()
        rrect(cr, cx + 0.5, cy + 0.5, cw - 1, ch - 1, 18); cr.set_source_rgba(1, 1, 1, 0.14 * a); cr.set_line_width(1); cr.stroke()
        art_square(cr, None, cx + 10, cy + 10, 44, 10)
        glyph(cr, 'spotify', cx + cw - 18, cy + 16, 6, (1, 1, 1), 0.8 * a)
        text(cr, 'SPOTIFY', cx + 64, cy + 11, 7, (1, 1, 1), 'Bold', 0.7 * a, spacing=2)
        last = self.shell.media.last() if app else {}
        if last.get('title'):
            lart = getattr(self.shell.media, '_last_art', None)
            if lart:
                art_square(cr, lart, cx + 10, cy + 10, 44, 10)
            text(cr, last['title'], cx + 64, cy + 24, 11, TXT, 'Bold', a, width=cw - 168)
            text(cr, last.get('artist', ''), cx + 64, cy + 42, 8.5, MUTED, 'Regular', a, width=cw - 168)
        else:
            text(cr, 'Ready to play' if app else 'Spotify Web', cx + 64, cy + 24, 11, TXT, 'Bold', a)
        bx, by, bw, bh = cx + cw - 92, cy + 34, 80, 22
        hov = bx <= self._hover_xy[0] <= bx + bw and by <= self._hover_xy[1] <= by + bh
        rrect(cr, bx, by, bw, bh, 11); cr.set_source_rgba(*RED, (0.85 if hov else 1) * a); cr.fill()
        resume = bool(app and self.shell.media.last().get('title'))
        text(cr, 'Resume' if resume else 'Open', bx + bw / 2, by + 4, 9, (1, 1, 1), 'Bold', a, 'center')

        def go(*_):
            k = getattr(self.shell, 'spotify', None)
            if k and k.info and resume:
                k.resume('Play')             # plays your last song, Spotify stays in the background
            elif k and k.info:
                k.show()
            elif app:
                app.launch([], Gdk.Display.get_default().get_app_launch_context())
            else:
                spawn(['xdg-open', 'https://open.spotify.com'])
        self.hot.append((cx, cy, cw, ch, go))

    def now_playing(self):
        """The notch shows the player while music plays (and 5 min after a pause); otherwise its main screen."""
        m = self.shell.media
        return m.active and (m.status == 'Playing' or time.monotonic() - getattr(m, 'last_playing_t', -1e9) < 300)

    def tab_media(self, cr, x, y, w, h, a, tint):
        m = self.shell.media
        if not self.now_playing():
            self._spotify_card(cr, x, y + 14, w, a)
            now = datetime.now()
            tw_, _ = text(cr, hm(now, self.shell.conf, ampm=False), x + 24, y + 6, 40, RED_HI, 'Thin', a)
            if not self.shell.conf.get('clock_24h', False):
                text(cr, now.strftime('%p'), x + 30 + tw_, y + 14, 12, RED_HI, 'Regular', a)
            text(cr, now.strftime('%A, %d %B %Y'), x + 26, y + 64, 10, RED_HI, 'Regular', 0.8 * a)
            text(cr, self.shell.conf.get('tagline', '').upper(), x + 26, y + 84, 8, RED, 'Bold', a, spacing=4)
            # week strip
            start = now - timedelta(days=now.weekday())
            for i in range(7):
                d = start + timedelta(days=i)
                cx = x + w - 250 + i * 34
                today = d.date() == now.date()
                if today:
                    rrect(cr, cx - 15, y + 8, 30, 54, 15); cr.set_source_rgba(*RED, a); cr.fill()
                text(cr, d.strftime('%a')[0], cx, y + 14, 8.5, TXT if today else MUTED, 'Bold', a, 'center')
                text(cr, str(d.day), cx, y + 34, 11, TXT if today else TXT_DIM, 'Bold' if today else 'Regular', a, 'center')
            return
        art_square(cr, m.art, x + 22, y + 4, 112, 18)
        text(cr, m.title, x + 152, y + 8, 14, TXT, 'Bold', a, width=w - 200)
        text(cr, m.artist, x + 152, y + 32, 10.5, TXT_DIM, 'Regular', a, width=w - 200)
        text(cr, m.album, x + 152, y + 50, 8.5, MUTED, 'Regular', a, width=w - 200)
        self._bars(cr, x + w - 46, y + 10, 5, 18, tint, a, m.status == 'Playing')
        self._progress(cr, x + 152, y + 74, w - 180, a, tint)
        self._controls(cr, x + 152 + (w - 180) / 2, y + 116, 46, 10, a)
        if m.is_spotify:
            glyph(cr, 'spotify', x + 152 + 8, y + 116, 8, (1, 1, 1), 0.85 * a)
            self.hot.append((x + 150, y + 106, 20, 20, lambda *_: m.raise_player()))
        for gx, kind, on, cb in ((x + 152 + 34, 'shuffle', bool(getattr(m, 'shuffle', False)), m.toggle_shuffle),
                                 (x + 152 + 58, 'repeat', (getattr(m, 'loop', 'None') or 'None') != 'None', m.cycle_loop)):
            if getattr(m, kind if kind == 'shuffle' else 'loop', None) is None:
                continue
            glyph(cr, kind, gx, y + 116, 7, RED_HI if on else MUTED, a)
            self.hot.append((gx - 10, y + 106, 20, 20, lambda *_, c=cb: c()))
        # volume: the player's own volume (Spotify's slider), falls back to system volume
        av = m.app_volume()
        vx, vw, vy = x + w - 112, 80, y + 114
        if av is not None:
            lvl, setter = av, (lambda f: m.set_app_volume(f))
        else:
            v = self.shell.volume
            lvl, setter = (0 if v.muted else v.level), (lambda f: v.set(f))
        glyph(cr, 'mute' if lvl == 0 else 'speaker', vx - 12, vy + 2, 6, MUTED, a)
        rrect(cr, vx, vy, vw, 4, 2); cr.set_source_rgba(1, 1, 1, 0.16 * a); cr.fill()
        rrect(cr, vx, vy, max(4, vw * min(1, lvl)), 4, 2); cr.set_source_rgba(*RED_HI, a); cr.fill()
        cr.set_source_rgba(1, 1, 1, a); cr.arc(vx + vw * min(1, lvl), vy + 2, 4, 0, 2 * math.pi); cr.fill()
        self.hot.append((vx - 4, vy - 9, vw + 8, 22, lambda px, py: (setter(max(0, min(1, (px - vx) / vw))), self.queue_draw())))

    def tab_shelf(self, cr, x, y, w, h, a, tint):
        if not self.shelf:
            rrect(cr, x + 22, y + 6, w - 44, h - 20, 18)
            cr.set_dash([6, 5]); cr.set_line_width(1.4); cr.set_source_rgba(*RED, 0.7 * a); cr.stroke(); cr.set_dash([])
            glyph(cr, 'tray', x + w / 2, y + h / 2 - 14, 14, TXT_DIM, a)
            text(cr, 'Drop files here to keep them handy', x + w / 2, y + h / 2 + 6, 10, TXT_DIM, 'Regular', a, 'center')
            text(cr, 'drag them back out into any app or folder', x + w / 2, y + h / 2 + 24, 8.5, MUTED, 'Regular', a, 'center')
            return
        n = len(self.shelf)
        cell = 76
        cols = min(n, int((w - 40) // cell))
        x0 = x + 22
        for i, uri in enumerate(self.shelf[-cols:]):
            cx = x0 + i * cell
            hovered = cx <= self._hover_xy[0] <= cx + cell - 6 and y <= self._hover_xy[1] <= y + 110
            if hovered:
                rrect(cr, cx, y + 2, cell - 6, 108, 14); cr.set_source_rgba(1, 1, 1, 0.08 * a); cr.fill()
            pb = load_icon(self._icon_for(uri), 48)
            if pb:
                Gdk.cairo_set_source_pixbuf(cr, pb, cx + (cell - 6 - 48) / 2, y + 12)
                cr.paint_with_alpha(a)
            name = unquote(os.path.basename(urlparse(uri).path)) or uri
            text(cr, name, cx + 4, y + 66, 8, TXT, 'Regular', a, width=cell - 14)
            self.hot.append((cx, y + 2, cell - 6, 108, (lambda *_, u=uri: spawn(['xdg-open', u])), 'shelf', uri))
            if hovered:
                bx, by = cx + cell - 18, y + 8
                cr.set_source_rgba(*RED, a); cr.arc(bx, by, 8, 0, 2 * math.pi); cr.fill()
                glyph(cr, 'x', bx, by, 7, (1, 1, 1), a)
                self.hot.append((bx - 9, by - 9, 18, 18, (lambda *_, u=uri: self._remove(u))))
        text(cr, f'{n} item{"s" if n != 1 else ""} · drag out to copy · click to open', x + 22, y + h - 18, 8, MUTED, 'Regular', a)
        cw, _ = text_size(cr, 'Clear', 8.5, 'Bold')
        bx = x + w - 30 - cw
        text(cr, 'Clear', bx, y + h - 19, 8.5, RED_HI, 'Bold', a)
        self.hot.append((bx - 6, y + h - 24, cw + 12, 20, lambda *_: self._clear()))

    def _remove(self, u):
        if u in self.shelf:
            self.shelf.remove(u)
            self._save_shelf()

    def _clear(self):
        self.shelf = []
        self._save_shelf()

    def tab_remind(self, cr, x, y, w, h, a, tint):
        rs = self.shell.reminders.upcoming()[:4]
        bx = x + w - 150
        rrect(cr, bx, y + 4, 128, 28, 14); cr.set_source_rgba(*RED, a); cr.fill()
        text(cr, '+ New Reminder', bx + 64, y + 10, 9.5, (1, 1, 1), 'Bold', a, 'center')
        self.hot.append((bx, y + 4, 128, 28, lambda *_: self.shell.new_reminder()))
        text(cr, 'Reminders', x + 24, y + 8, 12, TXT, 'Bold', a)
        if not rs:
            text(cr, 'Nothing scheduled. Try “stretch in 20m” or “call mom at 18:30”.', x + 24, y + 50, 9.5, TXT_DIM, 'Regular', a, width=w - 48)
            return
        for i, r in enumerate(rs):
            ry = y + 40 + i * 26
            when = datetime.fromtimestamp(r['when'])
            day = 'Today' if when.date() == datetime.now().date() else ('Tomorrow' if when.date() == (datetime.now() + timedelta(days=1)).date() else when.strftime('%a %d %b'))
            cr.set_source_rgba(*RED_HI, a); cr.arc(x + 30, ry + 9, 4, 0, 2 * math.pi); cr.fill()
            text(cr, r['title'], x + 42, ry, 10, TXT, 'Regular', a, width=w - 220)
            text(cr, f'{day} {hm(when, self.shell.conf)}', x + w - 60, ry + 1, 9, MUTED, 'Regular', a, 'right')
            cr.set_source_rgba(1, 1, 1, 0.12 * a); cr.arc(x + w - 36, ry + 9, 8, 0, 2 * math.pi); cr.fill()
            glyph(cr, 'x', x + w - 36, ry + 9, 6, TXT_DIM, a)
            self.hot.append((x + w - 46, ry - 1, 20, 20, (lambda *_, rr=r: self.shell.reminders.remove(rr))))

    def tab_notes(self, cr, x, y, w, h, a, tint):
        from oor_smart import load_notes
        txt = load_notes().strip()
        rrect(cr, x + 22, y + 2, w - 44, h - 14, 14); cr.set_source_rgba(1, 0.92, 0.55, 0.10 * a); cr.fill()
        if txt:
            for i, line in enumerate(txt.splitlines()[:5]):
                text(cr, line, x + 36, y + 12 + i * 19, 10, TXT, 'Bold' if i == 0 else 'Regular', a, width=w - 80)
        else:
            text(cr, 'Quick Notes — click to start writing', x + w / 2, y + h / 2 - 16, 10.5, TXT_DIM, 'Regular', a, 'center')
            text(cr, 'saved automatically', x + w / 2, y + h / 2 + 4, 8.5, MUTED, 'Regular', a, 'center')
        self.hot.append((x + 22, y + 2, w - 44, h - 14, lambda *_: self.shell.open_notes()))

    MODE_LABELS = {'a2dp-sink': 'Music', 'a2dp-sink-sbc_xq': 'Music HQ', 'a2dp-sink-aac': 'Music AAC',
                   'a2dp-sink-aptx': 'aptX', 'a2dp-sink-aptx_hd': 'aptX HD', 'a2dp-sink-ldac': 'LDAC',
                   'headset-head-unit-msbc': 'Calls', 'headset-head-unit': 'Calls', 'headset-head-unit-cvsd': 'Calls basic'}

    def _bt_modes(self, mac):
        """[(profile, label, active)] from PipeWire/PulseAudio for this headset, cached for 3 s."""
        now = time.monotonic()
        cache = getattr(self, '_mode_cache', {})
        if mac in cache and now - cache[mac][0] < 3:
            return cache[mac][1]
        out = []
        try:
            card = 'bluez_card.' + mac.replace(':', '_')
            for c in json.loads(run(['pactl', '--format=json', 'list', 'cards']) or '[]'):
                if c.get('name') == card:
                    act = c.get('active_profile')
                    seen = set()
                    for prof, info in c.get('profiles', {}).items():
                        lab = self.MODE_LABELS.get(prof)
                        if not lab or not info.get('available', True) or lab in seen:
                            continue
                        if prof == 'headset-head-unit' and 'headset-head-unit-msbc' in c['profiles']:
                            continue
                        seen.add(lab)
                        out.append((prof, lab, prof == act))
        except Exception:
            pass
        order = ['Music', 'Music HQ', 'Music AAC', 'aptX', 'aptX HD', 'LDAC', 'Calls', 'Calls basic']
        out.sort(key=lambda m: order.index(m[1]) if m[1] in order else 99)
        cache[mac] = (now, out)
        self._mode_cache = cache
        return out

    def _set_bt_mode(self, mac, prof):
        spawn(['pactl', 'set-card-profile', 'bluez_card.' + mac.replace(':', '_'), prof])
        self._mode_cache = {}
        GLib.timeout_add(600, lambda: (self.queue_draw(), False)[1])

    def _batt_age(self, mac):
        try:
            out = run(['upower', '-i', '/org/freedesktop/UPower/devices/headset_dev_' + mac.replace(':', '_')])
            m = re.search(r'\((\d+) seconds? ago\)', out)
            if m:
                sec = int(m.group(1))
                return 'just now' if sec < 60 else f'{sec // 60} min ago'
        except Exception:
            pass
        return ''

    def tab_devices(self, cr, x, y, w, h, a, tint):
        """Connected Bluetooth device, laid out in rows:
        icon · name · status ............ battery ring
        sound modes
        Use for sound · Disconnect ......... Bluetooth Settings"""
        devs = self._bt_devices()
        if not devs:
            text(cr, 'No Bluetooth devices connected', x + w / 2, y + h / 2 - 8, 10.5, TXT_DIM, 'Regular', a, 'center')
            return
        if not hasattr(self, 'dev_index'):
            self.dev_index = 0
        self.dev_index %= len(devs)
        mac, (name, batt, icon) = devs[self.dev_index]
        L = x + 22                    # left edge
        R = x + w - 22                # right edge
        # row 1 ------------------------------------------------------------
        pb = load_icon(icon if Gtk.IconTheme.get_default().has_icon(icon or '') else 'bluetooth', 40)
        if pb:
            Gdk.cairo_set_source_pixbuf(cr, pb, L, y + 2); cr.paint_with_alpha(a)
        tx = L + 52
        ring_r = 18
        rcx, rcy = R - ring_r - 2, y + 22
        text_w = (rcx - ring_r - 14) - tx
        text(cr, name, tx, y + 2, 12, TXT, 'Bold', a, width=text_w)
        upd = self._batt_age(mac)
        text(cr, 'Connected', tx, y + 22, 8.5, GREEN, 'Bold', a)
        if upd:
            text(cr, f'battery updated {upd}', tx + 66, y + 22, 8.5, MUTED, 'Regular', a, width=text_w - 66)
        cr.set_line_width(3.5); cr.new_path(); cr.set_source_rgba(1, 1, 1, 0.12 * a); cr.arc(rcx, rcy, ring_r, 0, 2 * math.pi); cr.stroke()
        if batt is not None:
            col = RED if batt <= 15 else (GREEN if batt > 50 else (1.0, 0.8, 0.1))
            cr.new_path(); cr.set_source_rgba(*col, a)
            cr.arc(rcx, rcy, ring_r, -math.pi / 2, -math.pi / 2 + 2 * math.pi * batt / 100); cr.stroke()
            text(cr, f'{batt}', rcx, rcy - 8, 9.5, TXT, 'Bold', a, 'center')
        else:
            text(cr, '—', rcx, rcy - 8, 9.5, MUTED, 'Bold', a, 'center')
        # row 2: sound modes ----------------------------------------------------
        my = y + 50
        text(cr, 'MODE', L, my + 5, 7, MUTED, 'Bold', a, spacing=2)
        mx = L + 52
        for prof, label, active in self._bt_modes(mac):
            tw_, _ = text_size(cr, label, 8.5, 'Bold')
            pw = tw_ + 20
            if mx + pw > R:
                break
            rrect(cr, mx, my, pw, 22, 11)
            cr.set_source_rgba(*(RED if active else (1, 1, 1)), (0.95 if active else 0.08) * a); cr.fill()
            text(cr, label, mx + pw / 2, my + 4, 8.5, (1, 1, 1), 'Bold', a if active else 0.75 * a, 'center')
            self.hot.append((mx, my, pw, 22, (lambda *_, m_=mac, p_=prof: self._set_bt_mode(m_, p_))))
            mx += pw + 6
        # row 3: actions ---------------------------------------------------------
        by = y + 82
        default_sink = getattr(self, '_sink_cache', (0, ''))
        if time.monotonic() - default_sink[0] > 3:
            self._sink_cache = default_sink = (time.monotonic(), run(['pactl', 'get-default-sink']).strip())
        sink_id = 'bluez_output.' + mac.replace(':', '_')
        is_out = sink_id in default_sink[1]
        bx = L + 52
        lab = 'Sound output ✓' if is_out else 'Use for sound'
        tw_, _ = text_size(cr, lab, 8.5, 'Bold')
        bw = tw_ + 24
        rrect(cr, bx, by, bw, 26, 13); cr.set_source_rgba(*(RED if is_out else (1, 1, 1)), (1 if is_out else 0.09) * a); cr.fill()
        text(cr, lab, bx + bw / 2, by + 6, 8.5, (1, 1, 1), 'Bold', a, 'center')

        def use(*_, sid=sink_id):
            for line in run(['pactl', 'list', 'short', 'sinks']).splitlines():
                p_ = line.split('\t')
                if len(p_) > 1 and p_[1].startswith(sid):
                    spawn(['pactl', 'set-default-sink', p_[1]])
            self._sink_cache = (0, '')
        self.hot.append((bx, by, bw, 26, use))
        bx2 = bx + bw + 8
        tw2, _ = text_size(cr, 'Disconnect', 8.5, 'Bold')
        bw2 = tw2 + 24
        rrect(cr, bx2, by, bw2, 26, 13); cr.set_source_rgba(1, 1, 1, 0.09 * a); cr.fill()
        text(cr, 'Disconnect', bx2 + bw2 / 2, by + 6, 8.5, TXT, 'Bold', a, 'center')
        self.hot.append((bx2, by, bw2, 26, lambda *_, m_=mac: (spawn(['bluetoothctl', 'disconnect', m_]),
                                                               GLib.timeout_add(1500, lambda: (self.shell.btbatt.refresh(), False)[1]))))
        sw, _ = text_size(cr, 'Bluetooth Settings…', 8.5, 'Bold')
        text(cr, 'Bluetooth Settings…', R, by + 6, 8.5, RED_HI, 'Bold', a, 'right')
        self.hot.append((R - sw - 4, by, sw + 8, 26, lambda *_: spawn(['blueman-manager'])))
        # more than one device: small switcher
        if len(devs) > 1:
            text(cr, f'{self.dev_index + 1} / {len(devs)} devices  ›', R, y + h - 18, 8, MUTED, 'Bold', a, 'right')
            self.hot.append((R - 120, y + h - 22, 120, 20, lambda *_: setattr(self, 'dev_index', self.dev_index + 1)))
        else:
            text(cr, 'Noise cancelling (ANC) and EQ are set in the headphone maker\'s app', L, y + h - 18, 8, MUTED, 'Regular', a)

    def tab_tasks(self, cr, x, y, w, h, a, tint):
        """Activity: downloads and installs running in the background, and what just finished."""
        text(cr, 'Activity', x + 24, y + 4, 12, TXT, 'Bold', a)
        ry = y + 30
        now_m = time.monotonic()
        for t in list(getattr(self, 'tasks', {}).values())[:3]:
            el = int(now_m - t['start'])
            if t['kind'] == 'download':
                glyph(cr, 'down', x + 32, ry + 9, 7, RED_HI, a)
                dl = getattr(self, '_dl', None)
                extra = f'{dl[1] / 1e6:.0f} MB · {dl[3] / 1e3:.0f} KB/s' if dl else ''
                title = f'Downloading {t["label"]}'
            else:
                self._spinner(cr, x + 32, ry + 9, 6, a)
                verb = {'install': 'Installing', 'update': 'Updating', 'upgrade': 'Upgrading', 'remove': 'Removing'}.get(t.get('verb'), 'Working on')
                title, extra = f'{verb} {t["label"]}', ''
            text(cr, title, x + 48, ry, 10, TXT, 'Bold', a, width=w - 230)
            text(cr, (extra + '   ' if extra else '') + (f'{el // 60}m {el % 60:02d}s' if el >= 60 else f'{el}s'),
                 x + w - 24, ry + 1, 9, MUTED, 'Regular', a, 'right')
            ry += 26
        if not getattr(self, 'tasks', None):
            text(cr, 'Nothing running right now', x + 48, ry, 10, TXT_DIM, 'Regular', a)
            ry += 26
        if getattr(self, 'done', None):
            text(cr, 'FINISHED', x + 24, ry + 4, 7.5, MUTED, 'Bold', a, spacing=2)
            ry += 20
            for t, when in self.done[:2]:
                cr.set_source_rgba(*GREEN, a); cr.arc(x + 32, ry + 8, 4, 0, 2 * math.pi); cr.fill()
                ago = int(time.time() - when)
                text(cr, t['label'], x + 48, ry, 9.5, TXT_DIM, 'Regular', a, width=w - 200)
                text(cr, f'{ago // 60} min ago' if ago >= 60 else 'just now', x + w - 24, ry, 8.5, MUTED, 'Regular', a, 'right')
                ry += 20

    def tab_settings(self, cr, x, y, w, h, a, tint):
        """Customise the notch right inside it."""
        def pill(px, py, label, on, cb, wdt=None):
            tw, _ = text_size(cr, label, 8.5, 'Bold')
            pw = wdt or tw + 22
            rrect(cr, px, py, pw, 22, 11)
            cr.set_source_rgba(*(RED if on else (1, 1, 1)), (0.95 if on else 0.08) * a); cr.fill()
            text(cr, label, px + pw / 2, py + 4, 8.5, (1, 1, 1), 'Bold', a if on else 0.75 * a, 'center')
            self.hot.append((px, py, pw, 22, lambda *_: cb()))
            return pw
        rows_x = x + 24
        text(cr, 'Idle look', rows_x, y + 6, 9, TXT_DIM, 'Regular', a)
        px = rows_x + 92
        for style, lab in (('camera', 'Camera'), ('info', 'Time & battery'), ('minimal', 'Minimal')):
            px += pill(px, y + 2, lab, self.nconf('idle_style', 'camera') == style,
                       (lambda st=style: self.set_nconf('idle_style', st))) + 6
        text(cr, 'Behaviour', rows_x, y + 36, 9, TXT_DIM, 'Regular', a)
        px = rows_x + 92
        for key, lab in (('hover_open', 'Hover'), ('live', 'Live'), ('bounce', 'Bounce'), ('glow', 'Red glow'), ('weather', 'Weather')):
            on = self.nconf(key, True)
            px += pill(px, y + 32, lab, on, (lambda k=key, v=on: self.set_nconf(k, not v))) + 6
        text(cr, 'Tabs', rows_x, y + 66, 9, TXT_DIM, 'Regular', a)
        px = rows_x + 92
        cur = list(self.nconf('tabs', ['media', 'shelf', 'timer', 'remind', 'notes', 'clip']))
        for t, lab in (('media', 'Music'), ('shelf', 'Shelf'), ('timer', 'Timer'), ('remind', 'Reminders'), ('notes', 'Notes'), ('clip', 'Clipboard')):
            def flip(t=t):
                tabs = list(self.nconf('tabs', ['media', 'shelf', 'timer', 'remind', 'notes', 'clip']))
                if t in tabs and len(tabs) > 1:
                    tabs.remove(t)
                elif t not in tabs:
                    order = ['media', 'shelf', 'timer', 'remind', 'notes', 'clip']
                    tabs = [o for o in order if o in tabs or o == t]
                self.set_nconf('tabs', tabs)
            px += pill(px, y + 62, lab, t in cur, flip) + 5
        text(cr, 'Changes apply instantly · more in the Setup app', rows_x, y + h - 20, 8, MUTED, 'Regular', a)
        text(cr, 'Out of Reach © 2026 Syed Mohsin Ali', x + w - 24, y + h - 20, 8, RED_HI, 'Bold', a, 'right')

    def tab_clip(self, cr, x, y, w, h, a, tint):
        if not self.clips:
            glyph(cr, 'clip', x + w / 2, y + h / 2 - 14, 14, TXT_DIM, a)
            text(cr, 'Copy some text and it shows up here', x + w / 2, y + h / 2 + 6, 10, TXT_DIM, 'Regular', a, 'center')
            text(cr, 'kept in memory only, never saved to disk', x + w / 2, y + h / 2 + 24, 8.5, MUTED, 'Regular', a, 'center')
            return
        rows = self.clips[:5]
        rh = (h - 22) / 5
        for i, txt in enumerate(rows):
            ry = y + 2 + i * rh
            hovered = ry <= self._hover_xy[1] < ry + rh and x + 18 <= self._hover_xy[0] <= x + w - 18
            if hovered:
                rrect(cr, x + 18, ry, w - 36, rh - 3, 8); cr.set_source_rgba(1, 1, 1, 0.10 * a); cr.fill()
            one = ' '.join(txt.split())
            text(cr, one, x + 28, ry + (rh - 18) / 2, 9.5, TXT if i else (1, 1, 1), 'Bold' if i == 0 else 'Regular', a, width=w - 120)
            text(cr, 'current' if i == 0 else 'copy', x + w - 28, ry + (rh - 16) / 2, 8, RED_HI if i == 0 else MUTED, 'Bold', a, 'right')
            self.hot.append((x + 18, ry, w - 36, rh - 3, (lambda *_, t=txt: self._clip.set_text(t, -1))))
        text(cr, f'{len(self.clips)} recent · click one to copy it again', x + 22, y + h - 18, 8, MUTED, 'Regular', a)

    def tab_timer(self, cr, x, y, w, h, a, tint):
        rem = self.timer_remaining()
        running = bool(self.timer_end)
        frac = rem / self.timer_total if self.timer_total else 0
        cx, cy, rr = x + 82, y + 64, 50
        cr.set_line_width(6); cr.set_line_cap(cairo.LINE_CAP_ROUND)
        cr.new_path(); cr.set_source_rgba(1, 1, 1, 0.1 * a); cr.arc(cx, cy, rr, 0, 2 * math.pi); cr.stroke()
        cr.new_path(); cr.set_source_rgba(*RED, a)
        cr.arc(cx, cy, rr, -math.pi / 2, -math.pi / 2 + 2 * math.pi * max(0.001, frac)); cr.stroke()
        text(cr, f'{int(rem // 60):02d}:{int(rem % 60):02d}', cx, cy - 15, 17, TXT, 'Light', a, 'center')
        # presets
        for i, mins in enumerate((1, 5, 10, 15, 25, 45)):
            bx, by = x + 168 + (i % 3) * 62, y + 10 + (i // 3) * 40
            rrect(cr, bx, by, 54, 30, 15); cr.set_source_rgba(1, 1, 1, 0.09 * a); cr.fill()
            text(cr, f'{mins} min', bx + 27, by + 7, 9, TXT, 'Regular', a, 'center')
            self.hot.append((bx, by, 54, 30, (lambda *_, s=mins * 60: (self.timer_start(s), self._retarget()))))
        # controls
        bx = x + w - 120
        rrect(cr, bx, y + 14, 96, 34, 17); cr.set_source_rgba(*RED, a); cr.fill()
        text(cr, 'Pause' if running else 'Start', bx + 48, y + 22, 10.5, (1, 1, 1), 'Bold', a, 'center')
        self.hot.append((bx, y + 14, 96, 34, lambda *_: ((self.timer_pause() if self.timer_end else self.timer_start()), self._retarget())))
        rrect(cr, bx, y + 58, 96, 34, 17); cr.set_source_rgba(1, 1, 1, 0.09 * a); cr.fill()
        text(cr, 'Reset', bx + 48, y + 66, 10.5, TXT, 'Regular', a, 'center')
        self.hot.append((bx, y + 58, 96, 34, lambda *_: (self.timer_reset(), self._retarget())))
        fx = x + 168
        rrect(cr, fx, y + 92, 178, 30, 15); cr.set_source_rgba(*(RED if self.pomo else (1, 1, 1)), (0.9 if self.pomo else 0.09) * a); cr.fill()
        lab = (('Focus' if self.pomo['phase'] == 'work' else 'Break') + f' · session {self.pomo["n"] + 1}') if self.pomo else 'Focus 25 / 5  (Pomodoro)'
        text(cr, lab, fx + 89, y + 99, 9.5, (1, 1, 1), 'Bold', a, 'center')
        self.hot.append((fx, y + 92, 178, 30, lambda *_: (self.timer_reset() if self.pomo else self.pomo_start(), self._retarget())))
