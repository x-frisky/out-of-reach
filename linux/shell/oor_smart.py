# Out of Reach — © 2026 Syed Mohsin Ali (x-frisky). MIT licence, see LICENSE.
"""Smart features: reminders + quick notes (island tabs), Bluetooth device battery pop-ups,
Mission Control, snap preview, smart battery saver."""
import json, math, os, re, threading, time
from datetime import datetime, timedelta
from oor_common import *
from oor_overlays import Overlay, label

gi.require_version('Wnck', '3.0')
gi.require_version('GdkX11', '3.0')
from gi.repository import Wnck, GdkX11

REMIND = os.path.join(CONF_DIR, 'reminders.json')
NOTES = os.path.join(CONF_DIR, 'notes.txt')


# ------------------------------------------------------------------ reminders
def parse_when(text):
    """'call mom at 18:30', 'standup in 20m', 'tea in 1h', 'pay rent tomorrow 9:00' -> (title, datetime)"""
    now = datetime.now()
    t = text.strip()
    m = re.search(r'\bin\s+(\d+)\s*(m|min|mins|minutes|h|hr|hrs|hours)\b', t, re.I)
    if m:
        n = int(m.group(1))
        when = now + (timedelta(hours=n) if m.group(2).lower().startswith('h') else timedelta(minutes=n))
        return (t[:m.start()] + t[m.end():]).strip(' ,-') or 'Reminder', when
    m = re.search(r'\b(?:(tomorrow)\s+)?(?:at\s+)?(\d{1,2})(?::(\d{2}))?\s*(am|pm)?\b(?!\s*(m|min|h))', t, re.I)
    if m and (m.group(3) or m.group(4) or ' at ' in f' {t.lower()} ' or m.group(1)):
        h, mi = int(m.group(2)), int(m.group(3) or 0)
        if m.group(4):
            h = h % 12 + (12 if m.group(4).lower() == 'pm' else 0)
        if h < 24 and mi < 60:
            when = now.replace(hour=h, minute=mi, second=0, microsecond=0)
            if m.group(1) or when <= now:
                when += timedelta(days=1)
            title = (t[:m.start()] + t[m.end():]).replace(' at ', ' ').strip(' ,-') or 'Reminder'
            return title, when
    return t or 'Reminder', now + timedelta(minutes=30)


class Reminders:
    def __init__(self, on_due):
        self.on_due = on_due
        try:
            self.items = json.load(open(REMIND))
        except Exception:
            self.items = []
        GLib.timeout_add_seconds(5, self._check)

    def save(self):
        os.makedirs(CONF_DIR, exist_ok=True)
        json.dump(self.items, open(REMIND, 'w'), indent=1)

    def add(self, text):
        title, when = parse_when(text)
        self.items.append({'title': title, 'when': when.timestamp(), 'done': False})
        self.items.sort(key=lambda r: r['when'])
        self.save()
        return title, when

    def remove(self, r):
        if r in self.items:
            self.items.remove(r)
            self.save()

    def upcoming(self):
        return [r for r in self.items if not r['done']]

    def next(self):
        up = self.upcoming()
        return up[0] if up else None

    def _check(self):
        now = time.time()
        for r in self.items:
            if not r['done'] and r['when'] <= now:
                r['done'] = True
                self.save()
                self.on_due(r)
        # forget finished reminders after a day
        self.items = [r for r in self.items if not (r['done'] and now - r['when'] > 86400)]
        return True


class TextPopup(Overlay):
    """Small glass editor that drops out of the island (used for new reminders and quick notes)."""

    def __init__(self, shell, title, multiline, on_done, placeholder=''):
        super().__init__(shell, title)
        self.on_done = on_done
        self.multiline = multiline
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        box.get_style_context().add_class('oor-tile')
        box.set_size_request(420, -1)
        box.pack_start(label(title, 'head'), False, False, 0)
        if multiline:
            sc = Gtk.ScrolledWindow()
            sc.set_size_request(-1, 180)
            self.view = Gtk.TextView()
            self.view.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
            self.view.get_style_context().add_class('oor-note')
            sc.add(self.view)
            box.pack_start(sc, True, True, 0)
            box.pack_start(label('Saves automatically · Esc to close', 'sub'), False, False, 0)
            self.view.get_buffer().connect('changed', lambda b: self._autosave())
        else:
            self.entry = Gtk.Entry()
            self.entry.set_placeholder_text(placeholder)
            self.entry.connect('activate', lambda *_: self._finish())
            box.pack_start(self.entry, False, False, 0)
            box.pack_start(label('Examples: “call mom at 18:30”, “stretch in 20m”, “pay rent tomorrow 9:00”', 'sub'), False, False, 0)
        self.add(box)

    def _autosave(self):
        b = self.view.get_buffer()
        self.on_done(b.get_text(b.get_start_iter(), b.get_end_iter(), True))

    def _finish(self):
        t = self.entry.get_text().strip()
        if t:
            self.on_done(t)
        self.hide_overlay()

    def show_overlay(self):
        self.shell._popup_open = True
        super().show_overlay()

    def hide_overlay(self):
        self.shell._popup_open = False
        super().hide_overlay()

    def open(self, initial=''):
        geo, _ = primary_geometry()
        if self.multiline:
            self.view.get_buffer().set_text(initial)
        else:
            self.entry.set_text('')
        self.show_all()
        w, h = self.get_size()
        self.move(geo.x + (geo.width - 420) // 2, geo.y + 208)
        self.show_overlay()
        (self.view if self.multiline else self.entry).grab_focus()


def load_notes():
    try:
        return open(NOTES).read()
    except Exception:
        return ''


def save_notes(t):
    os.makedirs(CONF_DIR, exist_ok=True)
    open(NOTES, 'w').write(t)


# ------------------------------------------------------------------ Bluetooth device battery
class BTBattery:
    """Pops up 'AirPods 82%'-style when a Bluetooth device connects."""

    def __init__(self, on_event):
        self.on_event = on_event
        self.connected = {}
        self._first = True
        self._pending = None
        # real time: BlueZ tells us the moment a device connects, disconnects or its battery changes
        try:
            self.sysbus = Gio.bus_get_sync(Gio.BusType.SYSTEM, None)
            for iface in ('org.freedesktop.DBus.Properties', 'org.freedesktop.DBus.ObjectManager'):
                self.sysbus.signal_subscribe('org.bluez', iface, None, None, None, Gio.DBusSignalFlags.NONE,
                                             lambda *a: self._soon())
        except Exception:
            self.sysbus = None
        GLib.timeout_add(800, lambda: (self._poll(), False)[1])
        GLib.timeout_add_seconds(30, self._poll)            # slow safety net only

    def _soon(self):
        if self._pending is None:
            self._pending = GLib.timeout_add(120, self._fire)

    def _fire(self):
        self._pending = None
        self._poll()
        return False

    def _poll(self):
        if self.sysbus:
            self.sysbus.call('org.bluez', '/', 'org.freedesktop.DBus.ObjectManager', 'GetManagedObjects', None, None,
                             Gio.DBusCallFlags.NONE, 1500, None, self._got)
        else:
            threading.Thread(target=self._work, daemon=True).start()
        return True

    def _got(self, bus, res):
        try:
            objs = bus.call_finish(res).unpack()[0]
        except Exception:
            threading.Thread(target=self._work, daemon=True).start()
            return
        now = {}
        for path, ifaces in objs.items():
            dev = ifaces.get('org.bluez.Device1')
            if not dev or not dev.get('Connected'):
                continue
            batt = ifaces.get('org.bluez.Battery1', {}).get('Percentage')
            now[dev.get('Address', path)] = (dev.get('Alias') or dev.get('Name') or 'Bluetooth device',
                                             int(batt) if batt is not None else None, dev.get('Icon', 'bluetooth'))
        self._apply(now)

    def _work(self):
        out = run(['bluetoothctl', 'devices', 'Connected'], timeout=3)
        now = {}
        for line in out.splitlines():
            p = line.split(' ', 2)
            if len(p) == 3 and p[0] == 'Device':
                info = run(['bluetoothctl', 'info', p[1]], timeout=3)
                m = re.search(r'Battery Percentage: 0x[0-9a-fA-F]+ \((\d+)\)', info)
                icon = (re.search(r'Icon: (\S+)', info) or [None, 'bluetooth'])[1]
                now[p[1]] = (p[2], int(m.group(1)) if m else None, icon)
        GLib.idle_add(self._apply, now)

    def refresh(self):
        self._poll()
        return False

    def _apply(self, now):
        if not self._first:
            for mac, d in now.items():
                if mac not in self.connected:
                    self.on_event('bt-connected', d)
            for mac, d in self.connected.items():
                if mac not in now:
                    self.on_event('bt-disconnected', d)
            for mac, d in now.items():
                old = self.connected.get(mac)
                if old and d[1] is not None and old[1] is not None and d[1] <= 15 < old[1]:
                    self.on_event('bt-low', d)
        self._first = False
        changed = set(now) != set(self.connected) or any(now[k][1] != self.connected.get(k, (0, None))[1] for k in now)
        self.connected = now
        if changed:
            self.on_event('bt-update', None)
        return False


# ------------------------------------------------------------------ Mission Control
class MissionControl(Overlay):
    """All windows on the current workspace, tiled with live thumbnails. Click one to go there."""

    def __init__(self, shell):
        super().__init__(shell, 'Mission Control', fullscreen=True)
        geo, _ = primary_geometry()
        self.geo = geo
        self.set_default_size(geo.width, geo.height)
        self.move(geo.x, geo.y)
        self.add_events(Gdk.EventMask.POINTER_MOTION_MASK | Gdk.EventMask.BUTTON_PRESS_MASK)
        self.connect('motion-notify-event', self._motion)
        self.connect('button-press-event', self._click)
        self.screen = Wnck.Screen.get_default()
        self.tiles = []
        self.hover = None
        self.t = Spring(0, 240, 28)
        self.bg = None

    def _bg(self, _w, cr):
        clear(cr)
        a = max(0, min(1, self.t.v))
        if self.bg is None:
            try:
                self.bg = GdkPixbuf.Pixbuf.new_from_file_at_scale(os.path.join(SHARE, 'wallpaper-blur.jpg'), self.geo.width, self.geo.height, False)
            except Exception:
                self.bg = False
        if self.bg:
            Gdk.cairo_set_source_pixbuf(cr, self.bg, 0, 0)
            cr.paint_with_alpha(a)
        cr.set_source_rgba(0, 0, 0, 0.35 * a)
        cr.paint()
        for i, (w, pb, (x, y, tw, th), (ox, oy, ow, oh)) in enumerate(self.tiles):
            # fly from the window's real position to its tile
            fx, fy = ox + (x - ox) * a, oy + (y - oy) * a
            fw, fh = ow + (tw - ow) * a, oh + (th - oh) * a
            cr.save()
            rrect(cr, fx, fy, fw, fh, 10)
            cr.clip()
            if pb:
                cr.translate(fx, fy)
                cr.scale(fw / pb.get_width(), fh / pb.get_height())
                Gdk.cairo_set_source_pixbuf(cr, pb, 0, 0)
                cr.get_source().set_filter(cairo.FILTER_GOOD)
                cr.paint()
            else:
                cr.set_source_rgba(0.2, 0.15, 0.16, 1)
                cr.paint()
            cr.restore()
            if self.hover == i:
                rrect(cr, fx - 3, fy - 3, fw + 6, fh + 6, 12)
                cr.set_source_rgba(1, 1, 1, 0.9 * a)
                cr.set_line_width(3)
                cr.stroke()
            ic = w.get_icon()
            if ic and a > 0.6:
                Gdk.cairo_set_source_pixbuf(cr, ic, fx + fw / 2 - ic.get_width() / 2, fy + fh - ic.get_height() / 2)
                cr.paint_with_alpha(a)
            if a > 0.6:
                text(cr, w.get_name() or '', fx + fw / 2, fy + fh + 18, 10, (1, 1, 1), 'Medium', a, 'center', width=fw)
        if not self.tiles and a > 0.5:
            text(cr, 'No open windows', self.geo.width / 2, self.geo.height / 2 - 10, 16, (1, 1, 1), 'Light', a, 'center')
        return False

    def _capture(self, w):
        disp = Gdk.Display.get_default()
        disp.error_trap_push()                 # never crash if the window closes mid-capture
        try:
            fw = GdkX11.X11Window.foreign_new_for_display(disp, w.get_xid())
            if not fw:
                return None
            ww, wh = fw.get_width(), fw.get_height()
            return Gdk.pixbuf_get_from_window(fw, 0, 0, ww, wh)
        except Exception:
            return None
        finally:
            disp.error_trap_pop_ignored()

    def _layout(self, wins):
        G = self.geo
        n = len(wins)
        if not n:
            return []
        cols = math.ceil(math.sqrt(n * G.width / G.height * 0.75))
        rows = math.ceil(n / cols)
        pad = 34
        top = 70
        cw = (G.width - pad * (cols + 1)) / cols
        ch = (G.height - top - pad * (rows + 1) - 30 * rows) / rows
        out = []
        for i, w in enumerate(wins):
            r, c = divmod(i, cols)
            x, y, ww, wh = w.get_client_window_geometry()
            sc = min(cw / max(1, ww), ch / max(1, wh), 1.0)
            tw, th = ww * sc, wh * sc
            in_row = min(cols, n - r * cols)
            row_off = (cols - in_row) * (cw + pad) / 2
            tx = pad + row_off + c * (cw + pad) + (cw - tw) / 2
            ty = top + pad + r * (ch + pad + 30) + (ch - th) / 2
            out.append((tx, ty, tw, th))
        return out

    def show_overlay(self):
        self.screen.force_update()
        ws = self.screen.get_active_workspace()
        me = os.getpid()
        wins = [w for w in self.screen.get_windows_stacked() or []
                if w.get_window_type() == Wnck.WindowType.NORMAL and not w.is_skip_tasklist()
                and not w.is_minimized() and w.get_pid() != me and (not ws or w.is_on_workspace(ws))]
        rects = self._layout(wins)
        self.tiles = []
        for w, rect in zip(wins, rects):
            x, y, ww, wh = w.get_client_window_geometry()
            self.tiles.append((WinRef(w), self._capture(w), rect, (x - self.geo.x, y - self.geo.y, ww, wh)))
        self.hover = None
        self.t.snap(0)
        self.t.set(1)
        self.fullscreen()
        super().show_overlay()
        self._last = time.monotonic()
        GLib.timeout_add(16, self._anim)

    def _anim(self):
        now = time.monotonic()
        dt, self._last = min(0.05, now - self._last), now
        more = self.t.step(dt)
        self.queue_draw()
        if not more and self.t.target == 0:
            Gtk.Window.hide(self)
            return False
        return more

    def hide_overlay(self, then=None):
        if not self.get_visible():
            return
        self._then = then
        self.t.set(0)
        self._last = time.monotonic()
        GLib.timeout_add(16, self._anim)
        if then:
            GLib.timeout_add(260, lambda: (then(), False)[1])

    def _hit(self, x, y):
        for i, (w, pb, (tx, ty, tw, th), _) in enumerate(self.tiles):
            if tx <= x <= tx + tw and ty <= y <= ty + th:
                return i
        return None

    def _motion(self, _w, ev):
        h = self._hit(ev.x, ev.y)
        if h != self.hover:
            self.hover = h
            self.queue_draw()

    def _click(self, _w, ev):
        i = self._hit(ev.x, ev.y)
        if i is None:
            self.hide_overlay()
        else:
            w = self.tiles[i][0]
            self.hide_overlay(lambda: w.activate(GdkX11.x11_get_server_time(self.get_window()) if self.get_window() else 0))
        return True

    def _key(self, _w, ev):
        if ev.keyval in (Gdk.KEY_Escape, Gdk.KEY_Up):
            self.hide_overlay()
            return True
        return False


# ------------------------------------------------------------------ snap preview
class SnapPreview(Gtk.Window):
    """While you drag a window to a screen edge/corner, shows where it will snap (xfwm4 does the snap)."""

    def __init__(self, shell):
        super().__init__(type=Gtk.WindowType.POPUP)
        self.shell = shell
        make_rgba(self)
        self.set_accept_focus(False)
        self.connect('draw', self._draw)
        self.input_shape_combine_region(cairo.Region())
        self.screen = Wnck.Screen.get_default()
        self.zone = None
        self._drag_win = None
        self._start_geo = None
        GLib.timeout_add(45, self._poll)

    def _draw(self, _w, cr):
        clear(cr)
        w, h = self.get_size()
        rrect(cr, 6, 6, w - 12, h - 12, 14)
        cr.set_source_rgba(1, 1, 1, 0.16)
        cr.fill_preserve()
        cr.set_source_rgba(1, 1, 1, 0.65)
        cr.set_line_width(2)
        cr.stroke()
        return False

    def _poll(self):
        disp = Gdk.Display.get_default()
        dev = disp.get_default_seat().get_pointer()
        root = Gdk.get_default_root_window()
        _, px, py, mask = root.get_device_position(dev)
        held = bool(mask & Gdk.ModifierType.BUTTON1_MASK)
        act = self.screen.get_active_window()
        zone = None
        if held and act and act.get_window_type() == Wnck.WindowType.NORMAL and act.get_pid() != os.getpid():
            g = act.get_geometry()
            if self._drag_win is not act:
                self._drag_win, self._start_geo = act, g
            moved = (g[0], g[1]) != (self._start_geo[0], self._start_geo[1])
            if moved:
                zone = self._zone(px, py)
        else:
            self._drag_win = None
        if zone != self.zone:
            self.zone = zone
            if zone:
                x, y, w, h = zone
                self.move(int(x), int(y))
                self.resize(int(w), int(h))
                self.show_all()
            else:
                self.hide()
        return True

    def _zone(self, px, py):
        geo, wa = primary_geometry()
        E = 6
        L, R = px <= geo.x + E, px >= geo.x + geo.width - E - 1
        T, B = py <= geo.y + E, py >= geo.y + geo.height - E - 1
        x, y, W, H = wa.x, wa.y, wa.width, wa.height
        if T and L: return (x, y, W / 2, H / 2)
        if T and R: return (x + W / 2, y, W / 2, H / 2)
        if B and L: return (x, y + H / 2, W / 2, H / 2)
        if B and R: return (x + W / 2, y + H / 2, W / 2, H / 2)
        if L: return (x, y, W / 2, H)
        if R: return (x + W / 2, y, W / 2, H)
        if T: return (x, y, W, H)
        return None


# ------------------------------------------------------------------ smart battery saver (Low Power Mode)
class BatterySaver:
    def __init__(self, shell):
        self.shell = shell
        self.active = False
        self._saved_brightness = None
        GLib.timeout_add_seconds(10, self._check)

    def _check(self):
        b = self.shell.battery
        if b.level is None:
            return True
        want = (not b.charging) and b.level <= 0.20
        if want and not self.active:
            self.active = True
            br = self.shell.brightness
            if br.level:
                self._saved_brightness = br.level
                br.set(max(0.25, br.level * 0.6))
            self.shell.event('lowpower-on')
        elif self.active and not want:
            self.active = False
            if self._saved_brightness:
                self.shell.brightness.set(self._saved_brightness)
                self._saved_brightness = None
            self.shell.event('lowpower-off')
        return True


# ------------------------------------------------------------------ keep Spotify running (hidden)
class SpotifyKeeper:
    """Starts Spotify hidden at login and brings it back (hidden) if it quits, so the widget and the
    notch always have it. Spotify keeps you signed in by itself: you log in once, the first time."""

    def __init__(self, shell, keep=True):
        self.shell = shell
        self.keep = keep          # False: never start Spotify by itself, but Play/Next on the widget still start it
        self.info = self._find()
        self.hide_until = 0
        self.restarts = []
        self.screen = Wnck.Screen.get_default()
        self.screen.connect('window-opened', self._opened)
        GLib.timeout_add_seconds(30, self._ensure)        # after login has settled
        GLib.timeout_add_seconds(5, self._watch)
        shell.media.keeper = self

    @staticmethod
    def _find():
        for did in ('com.spotify.Client.desktop', 'spotify.desktop', 'spotify_spotify.desktop'):
            info = app_info(did)
            if info:
                return info
        return None

    def running(self):
        # exact process name (a path or command line that merely mentions "spotify" must not count)
        return bool(run(['pgrep', '-x', 'spotify']).strip()) or any('spotify' in n.lower() for n in self.shell.media.players())

    def _ensure(self):
        if not self.info or not self.keep:
            return False
        if not self.running():
            self.start(hidden=True)
        return False

    def _watch(self):
        if not self.info:
            self.info = self._find()            # picks Spotify up as soon as it is installed
            if self.info and self.keep:
                self.start(hidden=False)        # first start visible so you can sign in
            return True
        self._note_signed_in()
        if self.keep and not self.running():
            now = time.time()
            self.restarts = [t for t in self.restarts if now - t < 600]
            if len(self.restarts) < 3:          # don't fight you if you really want it closed
                self.restarts.append(now)
                self.start(hidden=True)
        return True

    def _note_signed_in(self):
        """Spotify's window title says 'Spotify Premium' / 'Spotify Free' (or the song) once you are signed in."""
        flag = os.path.join(CONF_DIR, 'spotify-signed-in')
        if os.path.exists(flag):
            return
        for w in self.screen.get_windows() or []:
            if 'spotify' in (w.get_class_group_name() or '').lower() and (w.get_name() or 'Spotify').strip() != 'Spotify':
                try:
                    open(flag, 'w').write('1')
                except Exception:
                    pass
                return

    def start(self, hidden=True, quiet=True):
        try:
            if hidden:
                self.hide_until = time.time() + 40
            if quiet:
                # a background restart must never start the music by itself
                self.quiet_until = time.time() + 30
                GLib.timeout_add(700, self._hush)
            self.info.launch([], Gdk.Display.get_default().get_app_launch_context())
        except Exception:
            pass

    def _hush(self):
        if time.time() > getattr(self, 'quiet_until', 0):
            return False
        m = self.shell.media
        name = next((n for n in m.players() if 'spotify' in n.lower()), None)
        if name and m._get(name, 'PlaybackStatus') == 'Playing':
            try:
                m._call(name, 'org.mpris.MediaPlayer2.Player', 'Pause')
            except Exception:
                pass
        return True

    def resume(self, cmd='Play'):
        """Start Spotify hidden if needed, then send the command as soon as its player is up."""
        if not self.info:
            return
        self.quiet_until = 0                     # you asked for it: let it play
        if not self.running():
            self.start(hidden=True, quiet=False)
        deadline = time.time() + 25

        def try_send():
            m = self.shell.media
            name = next((n for n in m.players() if 'spotify' in n.lower()), None)
            if name:
                try:
                    m._call(name, 'org.mpris.MediaPlayer2.Player', cmd)
                    GLib.timeout_add(400, lambda: (m.poll(), False)[1])
                    return False
                except Exception:
                    pass
            return time.time() < deadline
        GLib.timeout_add(500, try_send)

    def show(self):
        self.hide_until = 0
        if self.running():
            self.shell.media.raise_player()
            for w in self.screen.get_windows() or []:
                if 'spotify' in (w.get_class_group_name() or '').lower():
                    w.activate(GdkX11.x11_get_server_time(Gdk.get_default_root_window()))
        else:
            self.start(hidden=False)

    def _opened(self, screen, w):
        if time.time() < self.hide_until and 'spotify' in ((w.get_class_group_name() or '') + (w.get_name() or '')).lower():
            # first window of a background start: tuck it away (the first-ever start stays visible so you can sign in)
            if os.path.exists(os.path.join(CONF_DIR, 'spotify-signed-in')):
                ref = WinRef(w)
                GLib.timeout_add(1200, lambda: (ref.minimize(), False)[1])
            self.hide_until = 0
