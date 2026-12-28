#!/usr/bin/env python3
# Out of Reach — © 2026 Syed Mohsin Ali (x-frisky). MIT licence, see LICENSE.
"""
OUT OF REACH — desktop widget suite for Linux (GTK3 + cairo, no extra installs).

Widgets
  notch    top-centre pill: time + now playing; hover to expand, click controls
  clock    big thin clock, day and date
  calendar month view, today highlighted
  system   CPU / RAM / DISK / BATTERY rings + network speed + uptime
  music    now-playing card with progress bar and controls (any MPRIS player:
           Spotify, Firefox/Chrome, VLC, Rhythmbox, ...)

Usage
  outofreach_widgets.py                 start every widget
  outofreach_widgets.py --only clock,notch
  outofreach_widgets.py --scale 1.3     make everything bigger
Right-click any widget for Hide / Reload / Quit.
Config: ~/.config/outofreach/widgets.json (written on first run).
"""
import argparse, calendar, json, math, os, subprocess, sys, threading, time, urllib.request
from datetime import datetime

import gi
gi.require_version('Gtk', '3.0')
gi.require_version('Gdk', '3.0')
gi.require_version('PangoCairo', '1.0')
gi.require_version('GdkPixbuf', '2.0')
from gi.repository import Gtk, Gdk, GLib, Gio, Pango, PangoCairo, GdkPixbuf
import cairo

# ---------------------------------------------------------------- palette
RED = (1.0, 0.12, 0.21)
RED_DIM = (0.55, 0.02, 0.08)
WHITE = (1.0, 1.0, 1.0)
TXT = (1.0, 0.93, 0.93)
TXT_DIM = (1.0, 0.75, 0.77)
GLASS = (0.04, 0.008, 0.015)
FONT = 'Ubuntu Sans'

CONF_DIR = os.path.expanduser('~/.config/outofreach')
CONF = os.path.join(CONF_DIR, 'widgets.json')
DEFAULTS = {
    'enabled': ['notch', 'clock', 'calendar', 'system', 'music'],
    'scale': 1.0,
    'tagline': 'out of reach',
    'glass_alpha': 0.42,
    'clock_24h': False,
    'top_offset': 84,   # room for a row of desktop icons above the clock (set 0 if you hide icons)
}


def load_conf():
    conf = dict(DEFAULTS)
    try:
        with open(CONF) as f:
            conf.update(json.load(f))
    except Exception:
        try:
            os.makedirs(CONF_DIR, exist_ok=True)
            with open(CONF, 'w') as f:
                json.dump(DEFAULTS, f, indent=2)
        except Exception:
            pass
    return conf


# ---------------------------------------------------------------- drawing helpers
def rrect(cr, x, y, w, h, r):
    r = min(r, w / 2, h / 2)
    cr.new_sub_path()
    cr.arc(x + w - r, y + r, r, -math.pi / 2, 0)
    cr.arc(x + w - r, y + h - r, r, 0, math.pi / 2)
    cr.arc(x + r, y + h - r, r, math.pi / 2, math.pi)
    cr.arc(x + r, y + r, r, math.pi, 1.5 * math.pi)
    cr.close_path()


def text(cr, s, x, y, size, color=TXT, weight='Regular', alpha=1.0, align='left',
         spacing=0, width=None, font=FONT):
    lay = PangoCairo.create_layout(cr)
    lay.set_font_description(Pango.FontDescription(f'{font} {weight} {size}'))
    if spacing:
        attrs = Pango.AttrList()
        attrs.insert(Pango.attr_letter_spacing_new(int(spacing * Pango.SCALE)))
        lay.set_attributes(attrs)
    if width:
        lay.set_width(int(width * Pango.SCALE))
        lay.set_ellipsize(Pango.EllipsizeMode.END)
    lay.set_text(s, -1)
    w, h = lay.get_pixel_size()
    if align == 'center':
        x -= w / 2
    elif align == 'right':
        x -= w
    cr.set_source_rgba(*color, alpha)
    cr.move_to(x, y)
    PangoCairo.show_layout(cr, lay)
    return w, h


def glass(cr, x, y, w, h, r, alpha, border=True):
    """Same Liquid Glass as the dock (imported lazily so this file still runs on its own)."""
    try:
        from oor_common import liquid_glass
        liquid_glass(cr, x, y, w, h, r + 4)
    except Exception:
        rrect(cr, x, y, w, h, r)
        cr.set_source_rgba(1, 1, 1, 0.16)
        cr.fill()


# ---------------------------------------------------------------- system data
class Sys:
    def __init__(self):
        self._cpu = None
        self._net = None
        self.cpu = self.ram = self.disk = 0.0
        self.bat = None
        self.charging = False
        self.temp = None
        self.down = self.up = 0.0
        self.update()

    @staticmethod
    def _cpu_times():
        with open('/proc/stat') as f:
            v = list(map(int, f.readline().split()[1:]))
        idle = v[3] + (v[4] if len(v) > 4 else 0)
        return idle, sum(v)

    def update(self):
        try:
            idle, total = self._cpu_times()
            if self._cpu:
                di, dt = idle - self._cpu[0], total - self._cpu[1]
                self.cpu = max(0.0, min(1.0, 1 - di / dt)) if dt else 0
            self._cpu = (idle, total)
        except Exception:
            pass
        try:
            m = {}
            with open('/proc/meminfo') as f:
                for line in f:
                    k, v = line.split(':')
                    m[k] = int(v.split()[0])
            self.ram = 1 - m['MemAvailable'] / m['MemTotal']
            self.ram_used = (m['MemTotal'] - m['MemAvailable']) / 1048576
        except Exception:
            self.ram_used = 0
        try:
            st = os.statvfs('/')
            self.disk = 1 - st.f_bavail / st.f_blocks
            self.disk_free = st.f_bavail * st.f_frsize / 1e9
        except Exception:
            self.disk_free = 0
        self.bat = None
        try:
            for d in sorted(os.listdir('/sys/class/power_supply')):
                p = os.path.join('/sys/class/power_supply', d)
                if os.path.exists(os.path.join(p, 'capacity')):
                    self.bat = int(open(os.path.join(p, 'capacity')).read()) / 100
                    self.charging = open(os.path.join(p, 'status')).read().strip() in ('Charging', 'Full')
                    break
        except Exception:
            pass
        self.temp = None
        try:
            best = 0
            for z in os.listdir('/sys/class/thermal'):
                if z.startswith('thermal_zone'):
                    t = int(open(f'/sys/class/thermal/{z}/temp').read()) / 1000
                    best = max(best, t)
            self.temp = best or None
        except Exception:
            pass
        try:
            rx = tx = 0
            with open('/proc/net/dev') as f:
                for line in f.readlines()[2:]:
                    name, data = line.split(':', 1)
                    if name.strip() == 'lo':
                        continue
                    v = data.split()
                    rx += int(v[0]); tx += int(v[8])
            now = time.monotonic()
            if self._net:
                dt = now - self._net[2]
                self.down = (rx - self._net[0]) / dt
                self.up = (tx - self._net[1]) / dt
            self._net = (rx, tx, now)
        except Exception:
            pass
        try:
            self.uptime = float(open('/proc/uptime').read().split()[0])
        except Exception:
            self.uptime = 0


def human_rate(b):
    for unit in ('B', 'KB', 'MB', 'GB'):
        if b < 1024:
            return f'{b:.0f} {unit}/s' if unit == 'B' else f'{b:.1f} {unit}/s'
        b /= 1024
    return f'{b:.1f} TB/s'


# ---------------------------------------------------------------- MPRIS media
class Media:
    """Watches MPRIS players over D-Bus; picks the one that is playing."""

    def __init__(self, on_change):
        self.on_change = on_change
        self.bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        self.player = None
        self.title = self.artist = self.album = ''
        self.status = 'Stopped'
        self.length = 0
        self.position = 0
        self.art = None
        self._art_url = None
        self._pos_stamp = time.monotonic()
        self.poll()

    def _call(self, name, iface, method, args=None, timeout=300):
        return self.bus.call_sync(name, '/org/mpris/MediaPlayer2', iface, method, args,
                                  None, Gio.DBusCallFlags.NONE, timeout, None)

    def _get(self, name, prop):
        try:
            r = self._call(name, 'org.freedesktop.DBus.Properties', 'Get',
                           GLib.Variant('(ss)', ('org.mpris.MediaPlayer2.Player', prop)))
            return r.unpack()[0]
        except Exception:
            return None

    def players(self):
        try:
            r = self.bus.call_sync('org.freedesktop.DBus', '/org/freedesktop/DBus', 'org.freedesktop.DBus',
                                   'ListNames', None, None, Gio.DBusCallFlags.NONE, 500, None)
            return [n for n in r.unpack()[0] if n.startswith('org.mpris.MediaPlayer2.')]
        except Exception:
            return []

    def poll(self):
        names = self.players()
        chosen, status = None, 'Stopped'
        for n in names:
            s = self._get(n, 'PlaybackStatus') or 'Stopped'
            if s == 'Playing':
                chosen, status = n, s
                break
            if s == 'Paused' and not chosen:
                chosen, status = n, s
        if not chosen and names:
            chosen = names[0]
        self.player = chosen
        old = (self.title, self.artist, self.status)
        if chosen:
            md = self._get(chosen, 'Metadata') or {}
            self.title = str(md.get('xesam:title', '') or '')
            a = md.get('xesam:artist', '')
            self.artist = ', '.join(a) if isinstance(a, list) else str(a or '')
            self.album = str(md.get('xesam:album', '') or '')
            self.length = int(md.get('mpris:length', 0) or 0) / 1e6
            self.status = status
            pos = self._get(chosen, 'Position')
            self.position = (pos or 0) / 1e6
            self._pos_stamp = time.monotonic()
            url = md.get('mpris:artUrl', '')
            if url and url != self._art_url:
                self._art_url = url
                threading.Thread(target=self._load_art, args=(url,), daemon=True).start()
            elif not url:
                self.art, self._art_url = None, None
        else:
            self.title = self.artist = self.album = ''
            self.status = 'Stopped'
            self.art = None
            self._art_url = None
        if old != (self.title, self.artist, self.status):
            self.on_change()
        return True

    def live_position(self):
        if self.status == 'Playing':
            return min(self.length or 1e9, self.position + time.monotonic() - self._pos_stamp)
        return self.position

    def _load_art(self, url):
        try:
            if url.startswith('file://'):
                data = Gio.File.new_for_uri(url).load_contents(None)[1]
            elif url.startswith(('http://', 'https://')):
                with urllib.request.urlopen(url, timeout=6) as r:
                    data = r.read(4_000_000)
            else:
                return
            loader = GdkPixbuf.PixbufLoader()
            loader.write(data); loader.close()
            pb = loader.get_pixbuf()
            GLib.idle_add(self._set_art, pb, url)
        except Exception:
            pass

    def _set_art(self, pb, url):
        if url == self._art_url:
            self.art = pb
            self.on_change()
        return False

    def cmd(self, method):
        if self.player:
            try:
                self._call(self.player, 'org.mpris.MediaPlayer2.Player', method)
            except Exception:
                pass
            GLib.timeout_add(250, lambda: (self.poll(), False)[1])

    @property
    def active(self):
        return bool(self.player and (self.title or self.status == 'Playing'))


# ---------------------------------------------------------------- base widget window
class Widget(Gtk.Window):
    name = 'widget'
    below = True

    def __init__(self, app, w, h):
        super().__init__(type=Gtk.WindowType.TOPLEVEL)
        self.app = app
        self.s = app.scale
        self.W, self.H = int(w * self.s), int(h * self.s)
        self.set_title(f'outofreach-{self.name}')
        self.set_decorated(False)
        self.set_resizable(False)
        self.set_skip_taskbar_hint(True)
        self.set_skip_pager_hint(True)
        self.set_accept_focus(False)
        self.set_focus_on_map(False)
        self.stick()
        self.set_type_hint(Gdk.WindowTypeHint.DOCK if not self.below else Gdk.WindowTypeHint.DESKTOP)
        if self.below:
            self.set_keep_below(True)
        else:
            self.set_keep_above(True)
        vis = self.get_screen().get_rgba_visual()
        if vis:
            self.set_visual(vis)
        self.set_app_paintable(True)
        self.set_default_size(self.W, self.H)
        self.set_size_request(self.W, self.H)
        self.add_events(Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.ENTER_NOTIFY_MASK |
                        Gdk.EventMask.LEAVE_NOTIFY_MASK | Gdk.EventMask.POINTER_MOTION_MASK)
        self.connect('draw', self._draw)
        self.connect('button-press-event', self._press)
        self.hot = []  # (x, y, w, h, callback)

    def place(self, x, y):
        self.move(int(x), int(y))

    def _draw(self, _w, cr):
        cr.set_operator(cairo.OPERATOR_SOURCE)
        cr.set_source_rgba(0, 0, 0, 0)
        cr.paint()
        cr.set_operator(cairo.OPERATOR_OVER)
        cr.scale(self.s, self.s)
        self.hot = []
        self.paint(cr)
        return False

    def paint(self, cr):
        pass

    def _press(self, _w, ev):
        if ev.button == 3:
            self.app.menu(self, ev)
            return True
        if ev.button == 1:
            x, y = ev.x / self.s, ev.y / self.s
            for hx, hy, hw, hh, cb in self.hot:
                if hx <= x <= hx + hw and hy <= y <= hy + hh:
                    cb()
                    return True
        return False


# ---------------------------------------------------------------- media control glyphs
def glyph(cr, kind, cx, cy, r, color=TXT, alpha=1.0):
    cr.set_source_rgba(*color, alpha)
    if kind == 'play':
        cr.move_to(cx - r * 0.45, cy - r * 0.6); cr.line_to(cx + r * 0.6, cy); cr.line_to(cx - r * 0.45, cy + r * 0.6)
        cr.close_path(); cr.fill()
    elif kind == 'pause':
        w = r * 0.28
        cr.rectangle(cx - r * 0.45, cy - r * 0.55, w, r * 1.1); cr.rectangle(cx + r * 0.17, cy - r * 0.55, w, r * 1.1); cr.fill()
    elif kind in ('next', 'prev'):
        d = 1 if kind == 'next' else -1
        cr.move_to(cx - d * r * 0.55, cy - r * 0.5); cr.line_to(cx + d * r * 0.25, cy); cr.line_to(cx - d * r * 0.55, cy + r * 0.5)
        cr.close_path(); cr.fill()
        cr.rectangle(cx + d * r * 0.3 - (r * 0.18 if d < 0 else 0), cy - r * 0.5, r * 0.18, r)
        cr.fill()


def art_square(cr, pb, x, y, size, radius):
    cr.save()
    rrect(cr, x, y, size, size, radius)
    cr.clip()
    if pb:
        sc = size / min(pb.get_width(), pb.get_height())
        cr.translate(x, y)
        cr.scale(sc, sc)
        Gdk.cairo_set_source_pixbuf(cr, pb, 0, 0)
        cr.paint()
    else:
        g = cairo.LinearGradient(x, y, x + size, y + size)
        g.add_color_stop_rgb(0, *RED)
        g.add_color_stop_rgb(1, *RED_DIM)
        cr.set_source(g)
        cr.paint()
        cr.set_source_rgba(0, 0, 0, 0.35)
        cr.arc(x + size / 2, y + size / 2, size * 0.28, 0, 2 * math.pi); cr.fill()
        cr.set_source_rgba(*RED, 1)
        cr.arc(x + size / 2, y + size / 2, size * 0.07, 0, 2 * math.pi); cr.fill()
    cr.restore()


# ---------------------------------------------------------------- notch
class Notch(Widget):
    name = 'notch'
    below = False
    MINW, MINH, MAXW, MAXH = 190, 34, 430, 118

    def __init__(self, app):
        super().__init__(app, self.MAXW, self.MAXH + 8)
        self.t = 0.0          # 0 collapsed -> 1 expanded
        self.target = 0.0
        self.wave = 0.0
        self.connect('enter-notify-event', lambda *a: self._hover(True))
        self.connect('leave-notify-event', self._leave)
        GLib.timeout_add(16, self._anim)
        self.realize_shape = True
        self.connect('size-allocate', lambda *a: self._shape())

    def _leave(self, _w, ev):
        if ev.detail != Gdk.NotifyType.INFERIOR:
            self._hover(False)

    def _hover(self, on):
        self.target = 1.0 if on else 0.0

    def _anim(self):
        changed = abs(self.target - self.t) > 0.001
        self.t += (self.target - self.t) * 0.2
        self.wave += 0.12
        sec = int(time.time())
        tick = sec != getattr(self, '_sec', None)
        self._sec = sec
        if changed or tick or self.app.media.status == 'Playing':
            self._shape()
            self.queue_draw()
        return True

    def _dims(self):
        e = 1 - (1 - self.t) ** 3
        w = self.MINW + (self.MAXW - self.MINW) * e
        h = self.MINH + (self.MAXH - self.MINH) * e
        if not self.app.media.active:
            w = self.MINW + (300 - self.MINW) * e
            h = self.MINH + (70 - self.MINH) * e
        return w, h

    def _shape(self):
        # Only the pill takes pointer input; the rest of the window is click-through.
        w, h = self._dims()
        x = (self.MAXW - w) / 2
        reg = cairo.Region(cairo.RectangleInt(int(x * self.s), 0, int(w * self.s) + 1, int(h * self.s) + 1))
        if self.get_window():
            self.input_shape_combine_region(reg)

    def paint(self, cr):
        m = self.app.media
        w, h = self._dims()
        x = (self.MAXW - w) / 2
        y = 0
        r = 17 + 7 * self.t
        # shadow glow
        cr.save()
        rrect(cr, x, y - r, w, h + r, r)
        cr.set_source_rgba(0.01, 0, 0.003, 0.93)
        cr.fill_preserve()
        cr.set_line_width(1.2)
        cr.set_source_rgba(*RED, 0.35 + 0.35 * self.t)
        cr.stroke()
        cr.restore()
        now = datetime.now()
        from oor_common import hm as _hm
        hm = _hm(now, self.app.conf, ampm=False)
        a = 1 - min(1, self.t * 2.2)  # collapsed content alpha
        if a > 0.01:
            text(cr, hm, x + 18, 7, 11, TXT, 'SemiBold', a)
            if m.active:
                # tiny equalizer
                for i in range(4):
                    amp = (math.sin(self.wave + i * 1.3) + 1) / 2 if m.status == 'Playing' else 0.2
                    bh = 4 + 12 * amp
                    cr.set_source_rgba(*RED, a)
                    rrect(cr, x + w - 40 + i * 6, 17 - bh / 2, 3.5, bh, 1.5)
                    cr.fill()
            else:
                cr.set_source_rgba(*RED, a)
                cr.arc(x + w - 22, 17, 4, 0, 2 * math.pi); cr.fill()
        b = max(0.0, (self.t - 0.45) / 0.55)
        if b <= 0.01:
            return
        if not m.active:
            text(cr, now.strftime('%A, %d %B'), x + w / 2, 14, 10.5, TXT, 'SemiBold', b, 'center')
            text(cr, self.app.conf.get('tagline', 'out of reach').upper(), x + w / 2, 36, 8, RED, 'Bold', b, 'center', spacing=4)
            return
        art_square(cr, m.art, x + 16, 14, 56, 12)
        text(cr, m.title or 'Unknown', x + 84, 14, 11.5, TXT, 'Bold', b, width=w - 190)
        text(cr, m.artist or m.player.split('.')[-1], x + 84, 33, 9.5, TXT_DIM, 'Regular', b, width=w - 190)
        # controls
        cx = x + w - 92
        for i, (k, cb) in enumerate((('prev', 'Previous'), ('pause' if m.status == 'Playing' else 'play', 'PlayPause'), ('next', 'Next'))):
            gx = cx + i * 32
            if i == 1:
                cr.set_source_rgba(*RED, b)
                cr.arc(gx, 34, 13, 0, 2 * math.pi); cr.fill()
            glyph(cr, k, gx, 34, 9, TXT, b)
            self.hot.append((gx - 14, 20, 28, 28, (lambda c=cb: m.cmd(c))))
        # progress
        px, pw, py = x + 84, w - 100, 82
        pos, ln = m.live_position(), m.length
        frac = pos / ln if ln else 0
        rrect(cr, px, py, pw, 4, 2); cr.set_source_rgba(*TXT, 0.15 * b); cr.fill()
        rrect(cr, px, py, max(4, pw * frac), 4, 2); cr.set_source_rgba(*RED, b); cr.fill()
        fmt = lambda s: f'{int(s // 60)}:{int(s % 60):02d}'
        text(cr, fmt(pos), px, py + 8, 7.5, TXT_DIM, 'Regular', b)
        if ln:
            text(cr, fmt(ln), px + pw, py + 8, 7.5, TXT_DIM, 'Regular', b, 'right')


# ---------------------------------------------------------------- clock
class Clock(Widget):
    name = 'clock'

    def __init__(self, app):
        super().__init__(app, 470, 230)
        GLib.timeout_add_seconds(1, lambda: (self.queue_draw(), True)[1])

    def paint(self, cr):
        now = datetime.now()
        from oor_common import hm as _hm
        twelve = not self.app.conf.get('clock_24h', False)
        hm = _hm(now, self.app.conf, ampm=False)
        # glow
        cr.save()
        for i, al in ((6, 0.05), (3, 0.08)):
            text(cr, hm, 4 - i / 2, 0 - i / 2, 92, RED, 'Thin', al)
        cr.restore()
        w, _ = text(cr, hm, 4, 0, 92, TXT, 'Thin')
        if twelve:
            text(cr, now.strftime('%p'), 12 + w, 30, 18, RED, 'Regular')     # AM / PM
            text(cr, now.strftime('%S'), 12 + w, 56, 12, RED, 'Light', 0.7)
        else:
            text(cr, now.strftime('%S'), 10 + w, 34, 18, RED, 'Light')
        text(cr, now.strftime('%A').upper(), 10, 140, 17, (1, 1, 1), 'Bold', 0.92, spacing=9)
        text(cr, now.strftime('%d %B %Y').upper(), 10, 168, 11, TXT_DIM, 'Regular', spacing=5)
        cr.set_source_rgba(1, 1, 1, 0.8)
        cr.rectangle(10, 198, 46, 2); cr.fill()
        text(cr, self.app.conf.get('tagline', 'out of reach'), 66, 191, 9.5, TXT_DIM, 'Light Italic', 0.85, spacing=2)


# ---------------------------------------------------------------- calendar
class Calendar(Widget):
    name = 'calendar'

    def __init__(self, app):
        super().__init__(app, 250, 230)
        GLib.timeout_add_seconds(60, lambda: (self.queue_draw(), True)[1])

    def paint(self, cr):
        a = self.app.conf.get('glass_alpha', 0.42)
        glass(cr, 0.5, 0.5, 249, 229, 18, a)
        now = datetime.now()
        text(cr, now.strftime('%B').upper(), 18, 14, 10.5, TXT, 'Bold', spacing=4)
        text(cr, str(now.year), 232, 14, 10.5, (1, 1, 1), 'Regular', 0.7, align='right')
        days = 'MTWTFSS'
        cw = 31
        for i, d in enumerate(days):
            text(cr, d, 22 + i * cw + 6, 42, 8, (1, 1, 1), 'Bold', 0.55 if i >= 5 else 0.8, 'center')
        weeks = calendar.Calendar(0).monthdayscalendar(now.year, now.month)
        for r, wk in enumerate(weeks):
            for c, d in enumerate(wk):
                if not d:
                    continue
                cx, cy = 22 + c * cw + 6, 66 + r * 26
                if d == now.day:
                    cr.set_source_rgba(*RED, 1)
                    cr.arc(cx, cy + 8, 11, 0, 2 * math.pi); cr.fill()
                    text(cr, str(d), cx, cy, 9.5, (1, 1, 1), 'Bold', 1, 'center')
                else:
                    text(cr, str(d), cx, cy, 9.5, TXT, 'Regular', 0.55 if c >= 5 else 0.85, 'center')


# ---------------------------------------------------------------- system rings
class System(Widget):
    name = 'system'

    def __init__(self, app):
        super().__init__(app, 380, 170)
        self.sys = app.sys
        self.vals = {}
        GLib.timeout_add(2000, self._tick)
        self._ease_src = GLib.timeout_add(33, self._ease)

    def _tick(self):
        self.sys.update()
        # animate the rings only for a moment after new numbers arrive, then sleep
        if not getattr(self, '_ease_src', None):
            self._ease_src = GLib.timeout_add(33, self._ease)
        return True

    def _ease(self):
        s = self.sys
        tgt = {'CPU': s.cpu, 'RAM': s.ram, 'DISK': s.disk,
               'BAT' if s.bat is not None else 'TEMP': (s.bat if s.bat is not None else min(1, (s.temp or 0) / 100))}
        moved = False
        for k, v in tgt.items():
            cur = self.vals.get(k, 0)
            if abs(cur - v) > 0.04:
                self.vals[k] = cur + (v - cur) * 0.5
                moved = True
            else:
                self.vals[k] = v
        self.vals = {k: self.vals[k] for k in tgt}
        self.queue_draw()
        if not moved:
            self._ease_src = None
            return False
        return True

    def paint(self, cr):
        a = self.app.conf.get('glass_alpha', 0.42)
        glass(cr, 0.5, 0.5, 379, 169, 20, a)
        s = self.sys
        for i, (k, v) in enumerate(self.vals.items()):
            cx, cy, r = 52 + i * 92, 62, 32
            cr.set_line_width(5)
            cr.set_line_cap(cairo.LINE_CAP_ROUND)
            cr.new_path()
            cr.set_source_rgba(*TXT, 0.09)
            cr.arc(cx, cy, r, 0, 2 * math.pi); cr.stroke()
            g = cairo.LinearGradient(cx - r, cy - r, cx + r, cy + r)
            g.add_color_stop_rgb(0, 1, 0.35, 0.42)
            g.add_color_stop_rgb(1, *RED)
            cr.set_source(g)
            st = -math.pi / 2
            cr.new_path()
            cr.arc(cx, cy, r, st, st + 2 * math.pi * max(0.005, v)); cr.stroke()
            if k == 'TEMP':
                label = f'{(s.temp or 0):.0f}°'
            else:
                label = f'{v * 100:.0f}'
            text(cr, label, cx, cy - 13, 14, TXT, 'Light', 1, 'center')
            sub = k + (' ⚡' if k == 'BAT' and s.charging else '')
            text(cr, sub, cx, cy + 44, 7.5, (1, 1, 1), 'Bold', 0.8, 'center', spacing=3)
        cr.set_source_rgba(1, 1, 1, 0.2)
        cr.rectangle(20, 128, 340, 1); cr.fill()
        up = int(s.uptime)
        upt = f'{up // 86400}d {up % 86400 // 3600}h {up % 3600 // 60}m' if up >= 86400 else f'{up // 3600}h {up % 3600 // 60}m'
        text(cr, f'↓ {human_rate(s.down)}', 22, 138, 8.5, TXT_DIM, 'Regular')
        text(cr, f'↑ {human_rate(s.up)}', 130, 138, 8.5, TXT_DIM, 'Regular')
        text(cr, f'UP {upt}', 358, 138, 8.5, TXT_DIM, 'Regular', align='right')


# ---------------------------------------------------------------- music card
class Music(Widget):
    name = 'music'

    def __init__(self, app):
        super().__init__(app, 380, 120)
        GLib.timeout_add(500, lambda: (self.queue_draw(), True)[1])

    def paint(self, cr):
        m = self.app.media
        a = self.app.conf.get('glass_alpha', 0.42)
        glass(cr, 0.5, 0.5, 379, 119, 20, a)
        art_square(cr, m.art, 14, 14, 92, 14)
        if not m.active:
            text(cr, 'NOTHING PLAYING', 122, 28, 10, RED, 'Bold', spacing=3)
            text(cr, 'Play something in Spotify, a browser,', 122, 50, 8.5, TXT_DIM)
            text(cr, 'VLC or Rhythmbox — it shows up here.', 122, 66, 8.5, TXT_DIM)
            return
        text(cr, 'NOW PLAYING' if m.status == 'Playing' else 'PAUSED', 122, 14, 7.5, RED, 'Bold', spacing=3)
        text(cr, m.title or 'Unknown', 122, 30, 12.5, TXT, 'Bold', width=240)
        text(cr, m.artist or m.album, 122, 52, 9.5, TXT_DIM, width=240)
        px, pw, py = 122, 240, 78
        pos, ln = m.live_position(), m.length
        frac = pos / ln if ln else 0
        rrect(cr, px, py, pw, 3, 1.5); cr.set_source_rgba(*TXT, 0.15); cr.fill()
        rrect(cr, px, py, max(3, pw * frac), 3, 1.5); cr.set_source_rgba(*RED, 1); cr.fill()
        cr.set_source_rgba(1, 1, 1, 1); cr.arc(px + pw * frac, py + 1.5, 4, 0, 2 * math.pi); cr.fill()
        for i, (k, cb) in enumerate((('prev', 'Previous'), ('pause' if m.status == 'Playing' else 'play', 'PlayPause'), ('next', 'Next'))):
            gx = 210 + i * 40
            if i == 1:
                cr.set_source_rgba(*RED, 1); cr.arc(gx, 100, 12, 0, 2 * math.pi); cr.fill()
            glyph(cr, k, gx, 100, 8)
            self.hot.append((gx - 14, 86, 28, 28, (lambda c=cb: m.cmd(c))))


# ---------------------------------------------------------------- app
class App:
    CLASSES = {'notch': Notch, 'clock': Clock, 'calendar': Calendar, 'system': System, 'music': Music}

    def __init__(self, only=None, scale=None):
        self.conf = load_conf()
        self.scale = scale or float(self.conf.get('scale', 1.0))
        self.sys = Sys()
        self.wins = {}
        self.media = Media(self._media_changed)
        GLib.timeout_add(1000, self.media.poll)
        enabled = only or self.conf.get('enabled', DEFAULTS['enabled'])
        for n in enabled:
            if n in self.CLASSES:
                self.wins[n] = self.CLASSES[n](self)
        self.layout()
        for w in self.wins.values():
            w.show_all()
        scr = Gdk.Screen.get_default()
        scr.connect('size-changed', lambda *a: self.layout())
        scr.connect('monitors-changed', lambda *a: self.layout())

    def _media_changed(self):
        for n in ('notch', 'music'):
            if n in self.wins:
                self.wins[n].queue_draw()

    def layout(self):
        disp = Gdk.Display.get_default()
        mon = disp.get_primary_monitor() or disp.get_monitor(0)
        geo = mon.get_geometry()
        wa = mon.get_workarea()
        s = self.scale
        X, Y, W, H = wa.x, wa.y, wa.width, wa.height
        pad = int(36 * s)
        top = int(self.conf.get('top_offset', 84) * s)
        for n, w in self.wins.items():
            if n == 'notch':
                w.place(geo.x + (geo.width - w.W) / 2, geo.y)
            elif n == 'clock':
                w.place(X + pad, Y + top + int(18 * s))
            elif n == 'calendar':
                w.place(X + pad, Y + top + int(18 * s) + int(236 * s))
            elif n == 'system':
                w.place(X + W - w.W - pad, Y + H - w.H - pad)
            elif n == 'music':
                sy = self.wins.get('system')
                off = (sy.H + int(16 * s)) if sy else 0
                w.place(X + W - w.W - pad, Y + H - w.H - pad - off)
        return False

    def menu(self, win, ev):
        m = Gtk.Menu()
        for label, cb in ((f'Hide {win.name}', lambda *_: win.hide()),
                          ('Reload widgets', lambda *_: self.reload()),
                          ('Edit settings…', lambda *_: subprocess.Popen(['xdg-open', CONF])),
                          ('Quit widgets', lambda *_: Gtk.main_quit())):
            it = Gtk.MenuItem(label=label)
            it.connect('activate', cb)
            m.append(it)
        m.show_all()
        m.popup_at_pointer(ev)
        win._menu = m

    def reload(self):
        os.execv(sys.executable, [sys.executable] + sys.argv)


def main():
    ap = argparse.ArgumentParser(description='Out of Reach desktop widgets')
    ap.add_argument('--only', help='comma list: notch,clock,calendar,system,music')
    ap.add_argument('--scale', type=float)
    a = ap.parse_args()
    # single instance
    lock = os.path.join(GLib.get_user_runtime_dir(), 'outofreach-widgets.pid')
    try:
        old = int(open(lock).read())
        if old != os.getpid() and os.path.exists(f'/proc/{old}') and 'outofreach' in open(f'/proc/{old}/cmdline').read():
            os.kill(old, 15)
            time.sleep(0.4)
    except Exception:
        pass
    open(lock, 'w').write(str(os.getpid()))
    App(a.only.split(',') if a.only else None, a.scale)
    GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, 15, Gtk.main_quit)
    GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, 2, Gtk.main_quit)
    Gtk.main()


if __name__ == '__main__':
    main()


# use the shell's cached text renderer when available (much faster than building fonts per call)
try:
    from oor_common import text as _fast_text
    text = _fast_text
except Exception:
    pass
