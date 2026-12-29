# Out of Reach — © 2026 Syed Mohsin Ali (x-frisky). MIT licence, see LICENSE.
"""Shared bits for the Out of Reach shell: palette, drawing, config, system + media services."""
import json, math, os, re, shutil, subprocess, threading, time, urllib.request

import gi
gi.require_version('Gtk', '3.0')
gi.require_version('Gdk', '3.0')
gi.require_version('PangoCairo', '1.0')
gi.require_version('GdkPixbuf', '2.0')
from gi.repository import Gtk, Gdk, GLib, Gio, Pango, PangoCairo, GdkPixbuf
import cairo

# ------------------------------------------------------------------ palette
RED = (1.0, 0.12, 0.21)
RED_HI = (1.0, 0.36, 0.43)
RED_DIM = (0.55, 0.02, 0.08)
TXT = (1.0, 0.95, 0.95)
TXT_DIM = (1.0, 0.76, 0.78)
MUTED = (0.62, 0.52, 0.53)
GLASS = (0.06, 0.012, 0.02)
INK = (0.0, 0.0, 0.0)
GREEN = (0.19, 0.84, 0.35)
FONT = 'Ubuntu Sans'

HOME = os.path.expanduser('~')
CONF_DIR = os.path.join(HOME, '.config', 'outofreach')
CONF = os.path.join(CONF_DIR, 'shell.json')
SHARE = os.path.join(HOME, '.local', 'share', 'outofreach')

DEFAULTS = {
    'scale': 'auto',          # 'auto' sizes everything from the screen; or a number like 1.25
    'tagline': 'out of reach',
    'clock_24h': False,       # 12-hour clock everywhere (set true for 24-hour)
    'dock': {
        'enabled': True,
        'icon_size': 36,
        'magnify': 1.55,
        'autohide': 'intelligent',      # intelligent | always | never
        'pinned': [],                    # filled with what is installed on first run
    },
    'notch': {'enabled': True, 'weather': True, 'weather_city': '',
              'idle_style': 'camera',        # camera | info | minimal
              'hover_open': True, 'live': True, 'bounce': True, 'glow': True,
              'tabs': ['media', 'shelf', 'timer', 'remind', 'notes', 'clip']},
    'widgets': {'enabled': ['clock', 'calendar', 'system', 'spotify']},
    'spotify': {'keep_running': True},
    'menubar': {'enabled': True, 'hide_linux_panel': True, 'tray_hidden': ['nm-applet', 'nm_applet', 'blueman']},
    'hot_corners': {'bottom-left': 'launchpad', 'bottom-right': 'desktop', 'top-left': '', 'top-right': ''},
}

PIN_CANDIDATES = [
    ['thunar', 'nemo', 'org.gnome.Nautilus', 'caja', 'pcmanfm'],
    ['google-chrome', 'com.google.Chrome', 'firefox', 'brave-browser', 'chromium', 'org.mozilla.firefox'],
    ['com.anthropic.Claude', 'claude-desktop'],
    ['code', 'com.microsoft.VSCode', 'codium'],
    ['xfce4-terminal', 'org.gnome.Terminal', 'gnome-terminal', 'mate-terminal', 'org.gnome.Console'],
    ['spotify', 'com.spotify.Client', 'org.gnome.Rhythmbox3', 'rhythmbox', 'vlc'],
    ['libreoffice-writer'],
    ['sticky', 'org.x.sticky', 'xpad'],
    ['xfce-settings-manager', 'cinnamon-settings', 'org.gnome.Settings', 'gnome-control-center'],
]


def auto_scale():
    """Scale every element from the primary screen (designed on 1366x768 = 1.0)."""
    try:
        disp = Gdk.Display.get_default()
        mon = disp.get_primary_monitor() or disp.get_monitor(0)
        g = mon.get_geometry()
        sc = min(g.height / 768, g.width / 1366)
        return round(max(0.85, min(2.2, sc)), 2)
    except Exception:
        return 1.0


def resolve_scale(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return auto_scale()


def hm(dt, conf=None, ampm=True):
    """Time of day in the user's format: '11:59 PM' (12-hour, default) or '23:59'."""
    if conf is not None and conf.get('clock_24h', False):
        return dt.strftime('%H:%M')
    t = dt.strftime('%I:%M').lstrip('0') or '12:00'
    return f'{t} {dt.strftime("%p")}' if ampm else t


class WinRef:
    """A safe handle to a window: stores only its X id and looks the live Wnck window up on every use.
    Keeping real Wnck.Window objects after the window closes makes libwnck crash (seen as SIGSEGV in
    g_object_unref), which took the whole shell down. A closed window simply does nothing here."""
    __slots__ = ('xid',)
    _DEFAULTS = {'is_minimized': False, 'needs_attention': False, 'is_maximized': False, 'get_name': '',
                 'get_class_group_name': '', 'get_pid': 0, 'get_geometry': (0, 0, 0, 0),
                 'get_client_window_geometry': (0, 0, 0, 0)}

    def __init__(self, w):
        self.xid = w.get_xid() if hasattr(w, 'get_xid') else int(w)

    def live(self):
        try:
            gi.require_version('Wnck', '3.0')
            from gi.repository import Wnck
            for w in Wnck.Screen.get_default().get_windows() or []:
                if w.get_xid() == self.xid:
                    return w
        except Exception:
            pass
        return None

    def get_xid(self):
        return self.xid

    def __getattr__(self, name):
        w = self.live()
        if w is None:
            default = WinRef._DEFAULTS.get(name)
            return lambda *a, **k: default
        return getattr(w, name)

    def __eq__(self, other):
        if other is None:
            return False
        try:
            return self.xid == other.get_xid()
        except Exception:
            return False

    def __hash__(self):
        return hash(self.xid)


def app_info(did):
    try:
        return Gio.DesktopAppInfo.new(did)
    except TypeError:
        return None


def deep_update(a, b):
    for k, v in b.items():
        if isinstance(v, dict) and isinstance(a.get(k), dict):
            deep_update(a[k], v)
        else:
            a[k] = v
    return a


def load_conf():
    conf = json.loads(json.dumps(DEFAULTS))
    try:
        with open(CONF) as f:
            deep_update(conf, json.load(f))
    except Exception:
        pass
    if not conf['dock']['pinned']:
        pins = []
        for group in PIN_CANDIDATES:
            for did in group:
                if app_info(did + '.desktop'):
                    pins.append(did + '.desktop')
                    break
        conf['dock']['pinned'] = pins
        save_conf(conf)
    return conf


def save_conf(conf):
    try:
        os.makedirs(CONF_DIR, exist_ok=True)
        tmp = CONF + '.tmp'
        with open(tmp, 'w') as f:
            json.dump(conf, f, indent=2)
        os.replace(tmp, CONF)
    except Exception:
        pass


def run(cmd, timeout=3):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout).stdout
    except Exception:
        return ''


_ASYNC = {}


def run_cached(cmd, ttl=3, timeout=3, done=None):
    """Like run(), but never blocks the UI: returns the last known output at once and refreshes it in a
    thread when older than ttl seconds; done() is called on the main loop when the output changed."""
    key = tuple(cmd)
    now = time.monotonic()
    ent = _ASYNC.get(key)
    if ent is None or (now - ent[0] > ttl and not ent[2]):
        old = ent[1] if ent else ''
        _ASYNC[key] = [now, old, True]

        def work():
            out = run(cmd, timeout)
            _ASYNC[key] = [time.monotonic(), out, False]
            if done and out != old:
                GLib.idle_add(lambda: (done(), False)[1])
        threading.Thread(target=work, daemon=True).start()
    return _ASYNC[key][1]


def run_cached_reset(cmd):
    ent = _ASYNC.get(tuple(cmd))
    if ent and not ent[2]:
        ent[0] = 0


def spawn(cmd):
    try:
        subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    except Exception:
        pass


# ------------------------------------------------------------------ drawing
def rrect(cr, x, y, w, h, r):
    r = max(0, min(r, w / 2, h / 2))
    cr.new_sub_path()
    cr.arc(x + w - r, y + r, r, -math.pi / 2, 0)
    cr.arc(x + w - r, y + h - r, r, 0, math.pi / 2)
    cr.arc(x + r, y + h - r, r, math.pi / 2, math.pi)
    cr.arc(x + r, y + r, r, math.pi, 1.5 * math.pi)
    cr.close_path()


def notch_path(cr, x, y, w, h, r, top_r=8):
    """Rounded bottom corners + small inverted 'ears' on top like a hardware notch."""
    r = max(0, min(r, w / 2, h / 2))
    t = top_r
    cr.new_path()
    cr.move_to(x - t, y)
    cr.arc_negative(x - t, y + t, t, -math.pi / 2, 0)
    cr.line_to(x, y + h - r)
    cr.arc_negative(x + r, y + h - r, r, math.pi, math.pi / 2)
    cr.line_to(x + w - r, y + h)
    cr.arc_negative(x + w - r, y + h - r, r, math.pi / 2, 0)
    cr.line_to(x + w, y + t)
    cr.arc_negative(x + w + t, y + t, t, math.pi, 1.5 * math.pi)
    cr.close_path()


_layout_cache = {}


def text(cr, s, x, y, size, color=TXT, weight='Regular', alpha=1.0, align='left',
         spacing=0, width=None, font=FONT):
    lay = PangoCairo.create_layout(cr)
    key = (font, weight, size)
    fd = _layout_cache.get(key)
    if fd is None:
        fd = _layout_cache[key] = Pango.FontDescription(f'{font} {weight} {size}')
    lay.set_font_description(fd)
    if spacing:
        attrs = Pango.AttrList()
        attrs.insert(Pango.attr_letter_spacing_new(int(spacing * Pango.SCALE)))
        lay.set_attributes(attrs)
    if width:
        lay.set_width(int(max(1, width) * Pango.SCALE))
        lay.set_ellipsize(Pango.EllipsizeMode.END)
    lay.set_text(s or '', -1)
    w, h = lay.get_pixel_size()
    if align == 'center':
        x -= w / 2
    elif align == 'right':
        x -= w
    cr.set_source_rgba(*color, alpha)
    cr.move_to(x, y)
    PangoCairo.show_layout(cr, lay)
    return w, h


def text_size(cr, s, size, weight='Regular', font=FONT):
    lay = PangoCairo.create_layout(cr)
    lay.set_font_description(Pango.FontDescription(f'{font} {weight} {size}'))
    lay.set_text(s or '', -1)
    return lay.get_pixel_size()


def glass(cr, x, y, w, h, r, alpha=0.55, border=0.35):
    rrect(cr, x, y, w, h, r)
    g = cairo.LinearGradient(x, y, x, y + h)
    g.add_color_stop_rgba(0, GLASS[0] + 0.06, GLASS[1] + 0.01, GLASS[2] + 0.015, alpha + 0.08)
    g.add_color_stop_rgba(1, *GLASS, alpha)
    cr.set_source(g)
    cr.fill_preserve()
    if border:
        cr.set_line_width(1)
        bg = cairo.LinearGradient(x, y, x, y + h)
        bg.add_color_stop_rgba(0, 1, 0.8, 0.82, border * 0.6)
        bg.add_color_stop_rgba(0.4, *RED, border * 0.25)
        bg.add_color_stop_rgba(1, *RED, border * 0.6)
        cr.set_source(bg)
        cr.stroke()
    cr.new_path()


def liquid_glass(cr, x, y, w, h, r, tint=0.16):
    """macOS Tahoe 'Liquid Glass': clear body, bright specular rim, soft inner highlight."""
    # soft drop shadow
    for i, a in ((6, 0.05), (3, 0.07)):
        rrect(cr, x - i / 2, y - i / 3, w + i, h + i, r + i / 2)
        cr.set_source_rgba(0, 0, 0, a); cr.fill()
    rrect(cr, x, y, w, h, r)
    g = cairo.LinearGradient(x, y, x, y + h)
    g.add_color_stop_rgba(0, 1, 1, 1, tint + 0.10)
    g.add_color_stop_rgba(0.5, 1, 0.95, 0.96, tint)
    g.add_color_stop_rgba(1, 1, 0.9, 0.92, tint + 0.04)
    cr.set_source(g); cr.fill()
    # dark veil so icons stay readable on a bright red wallpaper
    rrect(cr, x, y, w, h, r); cr.set_source_rgba(0.08, 0.0, 0.02, 0.18); cr.fill()
    # specular rim
    rrect(cr, x + 0.5, y + 0.5, w - 1, h - 1, r)
    rim = cairo.LinearGradient(x, y, x + w * 0.35, y + h)
    rim.add_color_stop_rgba(0, 1, 1, 1, 0.75)
    rim.add_color_stop_rgba(0.45, 1, 1, 1, 0.18)
    rim.add_color_stop_rgba(1, 1, 1, 1, 0.45)
    cr.set_source(rim); cr.set_line_width(1.2); cr.stroke()
    # inner top sheen
    rrect(cr, x + 3, y + 2, w - 6, h * 0.42, max(1, r - 3))
    sh = cairo.LinearGradient(x, y, x, y + h * 0.42)
    sh.add_color_stop_rgba(0, 1, 1, 1, 0.16)
    sh.add_color_stop_rgba(1, 1, 1, 1, 0.0)
    cr.set_source(sh); cr.fill()


def glyph(cr, kind, cx, cy, r, color=TXT, alpha=1.0):
    cr.new_path()
    cr.set_source_rgba(*color, alpha)
    if kind == 'play':
        cr.move_to(cx - r * 0.42, cy - r * 0.62); cr.line_to(cx + r * 0.62, cy); cr.line_to(cx - r * 0.42, cy + r * 0.62)
        cr.close_path(); cr.fill()
    elif kind == 'pause':
        w = r * 0.3
        rrect(cr, cx - r * 0.48, cy - r * 0.58, w, r * 1.16, w / 3); rrect(cr, cx + r * 0.18, cy - r * 0.58, w, r * 1.16, w / 3); cr.fill()
    elif kind in ('next', 'prev'):
        d = 1 if kind == 'next' else -1
        for off in (-0.45, 0.2):
            ox = cx + d * off * r
            cr.move_to(ox - d * r * 0.4, cy - r * 0.48); cr.line_to(ox + d * r * 0.3, cy); cr.line_to(ox - d * r * 0.4, cy + r * 0.48)
            cr.close_path(); cr.fill()
    elif kind == 'speaker':
        cr.move_to(cx - r * 0.7, cy - r * 0.25); cr.line_to(cx - r * 0.35, cy - r * 0.25); cr.line_to(cx + r * 0.05, cy - r * 0.6)
        cr.line_to(cx + r * 0.05, cy + r * 0.6); cr.line_to(cx - r * 0.35, cy + r * 0.25); cr.line_to(cx - r * 0.7, cy + r * 0.25)
        cr.close_path(); cr.fill()
        cr.set_line_width(max(1.2, r * 0.13)); cr.set_line_cap(cairo.LINE_CAP_ROUND)
        for k in (0.35, 0.65):
            cr.new_path(); cr.arc(cx + r * 0.05, cy, r * k + r * 0.15, -0.8, 0.8); cr.stroke()
    elif kind == 'mute':
        glyph(cr, 'speaker', cx - r * 0.12, cy, r * 0.9, color, alpha)
        cr.set_source_rgba(*RED, alpha); cr.set_line_width(max(1.5, r * 0.16))
        cr.move_to(cx - r * 0.8, cy - r * 0.8); cr.line_to(cx + r * 0.8, cy + r * 0.8); cr.stroke()
    elif kind == 'sun':
        cr.arc(cx, cy, r * 0.32, 0, 2 * math.pi); cr.fill()
        cr.set_line_width(max(1.2, r * 0.13)); cr.set_line_cap(cairo.LINE_CAP_ROUND)
        for i in range(8):
            a = i * math.pi / 4
            cr.move_to(cx + math.cos(a) * r * 0.52, cy + math.sin(a) * r * 0.52)
            cr.line_to(cx + math.cos(a) * r * 0.78, cy + math.sin(a) * r * 0.78)
        cr.stroke()
    elif kind == 'bolt':
        cr.move_to(cx + r * 0.15, cy - r * 0.8); cr.line_to(cx - r * 0.45, cy + r * 0.1); cr.line_to(cx - r * 0.02, cy + r * 0.1)
        cr.line_to(cx - r * 0.18, cy + r * 0.8); cr.line_to(cx + r * 0.45, cy - r * 0.12); cr.line_to(cx + r * 0.02, cy - r * 0.12)
        cr.close_path(); cr.fill()
    elif kind == 'timer':
        cr.set_line_width(max(1.3, r * 0.14))
        cr.arc(cx, cy + r * 0.08, r * 0.7, 0, 2 * math.pi); cr.stroke()
        cr.move_to(cx, cy + r * 0.08); cr.line_to(cx, cy - r * 0.35); cr.stroke()
        cr.move_to(cx - r * 0.25, cy - r * 0.85); cr.line_to(cx + r * 0.25, cy - r * 0.85); cr.stroke()
    elif kind == 'tray':
        cr.set_line_width(max(1.3, r * 0.14)); cr.set_line_join(cairo.LINE_JOIN_ROUND)
        cr.move_to(cx - r * 0.75, cy); cr.line_to(cx - r * 0.75, cy + r * 0.6); cr.line_to(cx + r * 0.75, cy + r * 0.6); cr.line_to(cx + r * 0.75, cy); cr.stroke()
        cr.move_to(cx, cy - r * 0.75); cr.line_to(cx, cy + r * 0.2); cr.stroke()
        cr.move_to(cx - r * 0.3, cy - r * 0.1); cr.line_to(cx, cy + r * 0.2); cr.line_to(cx + r * 0.3, cy - r * 0.1); cr.stroke()
    elif kind == 'music':
        cr.set_line_width(max(1.3, r * 0.14))
        cr.move_to(cx - r * 0.2, cy + r * 0.45); cr.line_to(cx - r * 0.2, cy - r * 0.6); cr.line_to(cx + r * 0.55, cy - r * 0.75); cr.line_to(cx + r * 0.55, cy + r * 0.3); cr.stroke()
        cr.arc(cx - r * 0.42, cy + r * 0.48, r * 0.24, 0, 2 * math.pi); cr.fill()
        cr.arc(cx + r * 0.33, cy + r * 0.33, r * 0.24, 0, 2 * math.pi); cr.fill()
    elif kind == 'cal':
        cr.set_line_width(max(1.3, r * 0.14))
        rrect(cr, cx - r * 0.7, cy - r * 0.55, r * 1.4, r * 1.3, r * 0.2); cr.stroke()
        cr.move_to(cx - r * 0.7, cy - r * 0.15); cr.line_to(cx + r * 0.7, cy - r * 0.15); cr.stroke()
    elif kind == 'clip':
        cr.set_line_width(max(1.3, r * 0.14)); cr.set_line_join(cairo.LINE_JOIN_ROUND)
        rrect(cr, cx - r * 0.6, cy - r * 0.6, r * 1.2, r * 1.45, r * 0.18); cr.stroke()
        rrect(cr, cx - r * 0.3, cy - r * 0.82, r * 0.6, r * 0.38, r * 0.1); cr.fill()
        for k in (-0.1, 0.25):
            cr.move_to(cx - r * 0.3, cy + k * r); cr.line_to(cx + r * 0.3, cy + k * r)
        cr.stroke()
    elif kind == 'down':
        cr.set_line_width(max(1.4, r * 0.16)); cr.set_line_cap(cairo.LINE_CAP_ROUND)
        cr.arc(cx, cy, r * 0.8, 0, 2 * math.pi); cr.stroke()
        cr.move_to(cx, cy - r * 0.4); cr.line_to(cx, cy + r * 0.35); cr.stroke()
        cr.move_to(cx - r * 0.3, cy + r * 0.05); cr.line_to(cx, cy + r * 0.35); cr.line_to(cx + r * 0.3, cy + r * 0.05); cr.stroke()
    elif kind == 'note':
        cr.set_line_width(max(1.3, r * 0.14))
        rrect(cr, cx - r * 0.65, cy - r * 0.75, r * 1.3, r * 1.5, r * 0.2); cr.stroke()
        for k in (-0.35, 0.0, 0.35):
            cr.move_to(cx - r * 0.35, cy + k * r); cr.line_to(cx + r * 0.35, cy + k * r)
        cr.stroke()
    elif kind == 'bell':
        cr.set_line_width(max(1.3, r * 0.14))
        cr.move_to(cx - r * 0.6, cy + r * 0.4); cr.curve_to(cx - r * 0.5, cy - r * 0.9, cx + r * 0.5, cy - r * 0.9, cx + r * 0.6, cy + r * 0.4)
        cr.close_path(); cr.stroke()
        cr.arc(cx, cy + r * 0.6, r * 0.16, 0, 2 * math.pi); cr.fill()
    elif kind == 'spotify':
        cr.arc(cx, cy, r, 0, 2 * math.pi); cr.fill()
        cr.set_source_rgba(0, 0, 0, alpha); cr.set_line_cap(cairo.LINE_CAP_ROUND)
        for k, wdt in ((-0.32, 0.17), (0.02, 0.14), (0.33, 0.11)):
            cr.set_line_width(r * wdt)
            cr.new_path(); cr.arc(cx + r * 0.05, cy + r * (k + 0.9), r * (0.85 - k * 0.3), math.radians(240), math.radians(300)); cr.stroke()
    elif kind == 'shuffle':
        cr.set_line_width(max(1.3, r * 0.14)); cr.set_line_cap(cairo.LINE_CAP_ROUND)
        cr.move_to(cx - r * 0.7, cy - r * 0.4); cr.line_to(cx + r * 0.6, cy + r * 0.4)
        cr.move_to(cx - r * 0.7, cy + r * 0.4); cr.line_to(cx + r * 0.6, cy - r * 0.4); cr.stroke()
    elif kind == 'repeat':
        cr.set_line_width(max(1.3, r * 0.14))
        rrect(cr, cx - r * 0.7, cy - r * 0.45, r * 1.4, r * 0.9, r * 0.35); cr.stroke()
    elif kind == 'bt':
        cr.set_line_width(max(1.3, r * 0.15)); cr.set_line_join(cairo.LINE_JOIN_ROUND); cr.new_path()
        cr.move_to(cx - r * 0.5, cy - r * 0.45); cr.line_to(cx + r * 0.45, cy + r * 0.4); cr.line_to(cx, cy + r * 0.85)
        cr.line_to(cx, cy - r * 0.85); cr.line_to(cx + r * 0.45, cy - r * 0.4); cr.line_to(cx - r * 0.5, cy + r * 0.45)
        cr.stroke()
    elif kind == 'headset':
        cr.set_line_width(max(1.4, r * 0.16)); cr.new_path()
        cr.arc(cx, cy + r * 0.1, r * 0.7, math.pi, 2 * math.pi); cr.stroke()
        rrect(cr, cx - r * 0.85, cy + r * 0.05, r * 0.38, r * 0.7, r * 0.15); cr.fill()
        rrect(cr, cx + r * 0.47, cy + r * 0.05, r * 0.38, r * 0.7, r * 0.15); cr.fill()
    elif kind == 'gear':
        cr.set_line_width(max(1.3, r * 0.15))
        for i in range(8):
            ang = i * math.pi / 4
            cr.move_to(cx + math.cos(ang) * r * 0.55, cy + math.sin(ang) * r * 0.55)
            cr.line_to(cx + math.cos(ang) * r * 0.85, cy + math.sin(ang) * r * 0.85)
        cr.stroke()
        cr.new_path(); cr.arc(cx, cy, r * 0.5, 0, 2 * math.pi); cr.stroke()
        cr.new_path(); cr.arc(cx, cy, r * 0.18, 0, 2 * math.pi); cr.fill()
    elif kind == 'x':
        cr.set_line_width(max(1.3, r * 0.18)); cr.set_line_cap(cairo.LINE_CAP_ROUND)
        cr.move_to(cx - r * 0.45, cy - r * 0.45); cr.line_to(cx + r * 0.45, cy + r * 0.45)
        cr.move_to(cx + r * 0.45, cy - r * 0.45); cr.line_to(cx - r * 0.45, cy + r * 0.45); cr.stroke()


def art_square(cr, pb, x, y, size, radius):
    cr.save()
    rrect(cr, x, y, size, size, radius)
    cr.clip()
    if pb:
        sc = size / min(pb.get_width(), pb.get_height())
        cr.translate(x + (size - pb.get_width() * sc) / 2, y + (size - pb.get_height() * sc) / 2)
        cr.scale(sc, sc)
        Gdk.cairo_set_source_pixbuf(cr, pb, 0, 0)
        cr.paint()
    else:
        g = cairo.LinearGradient(x, y, x + size, y + size)
        g.add_color_stop_rgb(0, *RED_HI)
        g.add_color_stop_rgb(1, *RED_DIM)
        cr.set_source(g)
        cr.paint()
        glyph(cr, 'music', x + size / 2, y + size / 2, size * 0.32, (1, 1, 1), 0.9)
    cr.restore()


def dominant_color(pb):
    """Average colour of a pixbuf, nudged to be vivid (used to tint the island)."""
    try:
        small = pb.scale_simple(8, 8, GdkPixbuf.InterpType.BILINEAR)
        px = small.get_pixels()
        n = small.get_n_channels(); rs = small.get_rowstride()
        r = g = b = c = 0
        for y in range(8):
            for x in range(8):
                i = y * rs + x * n
                r += px[i]; g += px[i + 1]; b += px[i + 2]; c += 1
        r, g, b = r / c / 255, g / c / 255, b / c / 255
        m = max(r, g, b, 0.01)
        return (min(1, r / m), min(1, g / m * 0.9), min(1, b / m * 0.9))
    except Exception:
        return RED


def load_icon(name_or_gicon, size):
    theme = Gtk.IconTheme.get_default()
    try:
        if isinstance(name_or_gicon, Gio.Icon):
            info = theme.lookup_by_gicon(name_or_gicon, size, Gtk.IconLookupFlags.FORCE_SIZE)
        else:
            if name_or_gicon and os.path.isabs(name_or_gicon) and os.path.exists(name_or_gicon):
                return GdkPixbuf.Pixbuf.new_from_file_at_size(name_or_gicon, size, size)
            info = theme.lookup_icon(name_or_gicon or 'application-x-executable', size, Gtk.IconLookupFlags.FORCE_SIZE)
        if info:
            return info.load_icon()
    except Exception:
        pass
    try:
        return theme.load_icon('application-x-executable', size, Gtk.IconLookupFlags.FORCE_SIZE)
    except Exception:
        return None


def make_rgba(win):
    vis = win.get_screen().get_rgba_visual()
    if vis:
        win.set_visual(vis)
    win.set_app_paintable(True)


def clear(cr):
    cr.set_operator(cairo.OPERATOR_SOURCE)
    cr.set_source_rgba(0, 0, 0, 0)
    cr.paint()
    cr.set_operator(cairo.OPERATOR_OVER)


class Spring:
    """Critically-damped-ish spring used for every animation."""

    def __init__(self, value, k=260.0, d=26.0):
        self.v = self.target = value
        self.vel = 0.0
        self.k, self.d = k, d

    def set(self, t):
        self.target = t

    def snap(self, t):
        self.v = self.target = t
        self.vel = 0

    def step(self, dt):
        f = -self.k * (self.v - self.target) - self.d * self.vel
        self.vel += f * dt
        self.v += self.vel * dt
        if abs(self.v - self.target) < 0.05 and abs(self.vel) < 0.05:
            self.v, self.vel = self.target, 0.0
            return False
        return True


_ptr = [0.0, 0, 0]


def pointer():
    """Pointer position shared by every poller (one X round-trip per 50 ms instead of one each)."""
    now = time.monotonic()
    if now - _ptr[0] > 0.05:
        _, x, y = Gdk.Display.get_default().get_default_seat().get_pointer().get_position()
        _ptr[:] = [now, x, y]
    return _ptr[1], _ptr[2]


_geo_cache = [0.0, None]


def primary_geometry():
    now = time.monotonic()
    if _geo_cache[1] is not None and now - _geo_cache[0] < 2.0:
        return _geo_cache[1]
    _geo_cache[:] = [now, _primary_geometry()]
    return _geo_cache[1]


def _primary_geometry():
    disp = Gdk.Display.get_default()
    mon = disp.get_primary_monitor() or disp.get_monitor(0)
    return mon.get_geometry(), mon.get_workarea()


# ------------------------------------------------------------------ system services
class Volume:
    def __init__(self, on_change):
        self.on_change = on_change
        self.level, self.muted = self._read()
        self._proc = None
        if shutil.which('pactl'):
            threading.Thread(target=self._watch, daemon=True).start()

    def _read(self):
        out = run(['pactl', 'get-sink-volume', '@DEFAULT_SINK@'])
        m = re.search(r'(\d+)%', out)
        lvl = int(m.group(1)) / 100 if m else 0.5
        muted = 'yes' in run(['pactl', 'get-sink-mute', '@DEFAULT_SINK@'])
        return lvl, muted

    def _watch(self):
        while True:
            try:
                self._proc = subprocess.Popen(['pactl', 'subscribe'], stdout=subprocess.PIPE, text=True)
                last = 0
                for line in self._proc.stdout:
                    if 'source-output' in line and ('new' in line or 'remove' in line):
                        GLib.idle_add(self.on_change, 'mic-event')
                        continue
                    if "on sink" in line and 'change' in line:
                        now = time.monotonic()
                        if now - last < 0.04:
                            continue
                        last = now
                        lvl, mu = self._read()
                        if (round(lvl, 2), mu) != (round(self.level, 2), self.muted):
                            self.level, self.muted = lvl, mu
                            GLib.idle_add(self.on_change, 'volume')
            except Exception:
                pass
            time.sleep(3)

    def set(self, frac):
        frac = max(0, min(1.0, frac))
        spawn(['pactl', 'set-sink-volume', '@DEFAULT_SINK@', f'{int(frac * 100)}%'])
        self.level = frac

    def toggle_mute(self):
        spawn(['pactl', 'set-sink-mute', '@DEFAULT_SINK@', 'toggle'])


class Brightness:
    """Reads the hardware backlight (readable without root); sets via xrandr fallback."""

    def __init__(self, on_change):
        self.on_change = on_change
        self.dev = None
        for d in sorted(os.listdir('/sys/class/backlight')) if os.path.isdir('/sys/class/backlight') else []:
            self.dev = os.path.join('/sys/class/backlight', d)
            break
        self.level = self._read()
        self.soft = 1.0
        GLib.timeout_add(500, self._poll)

    def _read(self):
        try:
            cur = int(open(os.path.join(self.dev, 'actual_brightness')).read())
            mx = int(open(os.path.join(self.dev, 'max_brightness')).read())
            return cur / mx
        except Exception:
            return None

    def _poll(self):
        # while we are setting it ourselves the hardware lags behind: don't report stale values
        if getattr(self, '_busy', False) or time.monotonic() - getattr(self, '_set_at', 0) < 1.5:
            return True
        v = self._read()
        if v is not None and self.level is not None and abs(v - self.level) > 0.004:
            self.level = v
            self.on_change('brightness')
        elif self.level is None:
            self.level = v
        return True

    def set(self, frac):
        """Real backlight via xfce4-power-manager's helper (polkit allows the active user, no password).
        Calls are coalesced so dragging the slider stays smooth."""
        frac = max(0.03, min(1.0, frac))
        self.level = frac
        self._want = frac
        self._set_at = time.monotonic()
        if getattr(self, '_busy', False):
            return
        self._busy = True
        threading.Thread(target=self._apply_loop, daemon=True).start()

    def _apply_loop(self):
        helper = shutil.which('xfpm-power-backlight-helper') or '/usr/sbin/xfpm-power-backlight-helper'
        try:
            mx = int(open(os.path.join(self.dev, 'max_brightness')).read()) if self.dev else 0
        except Exception:
            mx = 0
        while True:
            want = self._want
            if mx and os.path.exists(helper):
                subprocess.run(['pkexec', helper, '--set-brightness', str(max(1, int(round(mx * want))))],
                               capture_output=True, timeout=10)
            if self._want == want:
                break
        self._set_at = time.monotonic()
        self._busy = False


class Battery:
    def __init__(self, on_change):
        self.on_change = on_change
        self.path = None
        if os.path.isdir('/sys/class/power_supply'):
            for d in sorted(os.listdir('/sys/class/power_supply')):
                p = os.path.join('/sys/class/power_supply', d)
                if os.path.exists(os.path.join(p, 'capacity')):
                    self.path = p
                    break
        self.level, self.charging = self._read()
        self._low_warned = False
        GLib.timeout_add_seconds(5, self._poll)
        # real time: UPower signals the instant the charger is plugged in or out
        try:
            bus = Gio.bus_get_sync(Gio.BusType.SYSTEM, None)
            bus.signal_subscribe('org.freedesktop.UPower', 'org.freedesktop.DBus.Properties', 'PropertiesChanged', None, None,
                                 Gio.DBusSignalFlags.NONE, lambda *a: GLib.timeout_add(60, lambda: (self._poll(), False)[1]))
        except Exception:
            pass

    def _read(self):
        if not self.path:
            return None, False
        try:
            lvl = int(open(os.path.join(self.path, 'capacity')).read()) / 100
            st = open(os.path.join(self.path, 'status')).read().strip()
            return lvl, st in ('Charging', 'Full')
        except Exception:
            return None, False

    def _poll(self):
        lvl, ch = self._read()
        if ch != self.charging:
            self.charging = ch
            self.level = lvl
            self.on_change('plugged' if ch else 'unplugged')
        else:
            self.level = lvl
        if lvl is not None and not ch and lvl <= 0.15 and not self._low_warned:
            self._low_warned = True
            self.on_change('lowbattery')
        if ch:
            self._low_warned = False
        return True


class Media:
    """MPRIS watcher (Spotify, browsers, VLC, Rhythmbox, ...)."""

    def __init__(self, on_change):
        self.on_change = on_change
        self.bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        self.player = None
        self.title = self.artist = self.album = ''
        self.status = 'Stopped'
        self.length = 0
        self.position = 0
        self.trackid = None
        self.art = None
        self.tint = RED
        self._art_url = None
        self._stamp = time.monotonic()
        self.poll()
        GLib.timeout_add(1500, self.poll)

    def _call(self, name, iface, method, args=None, timeout=400):
        return self.bus.call_sync(name, '/org/mpris/MediaPlayer2', iface, method, args, None,
                                  Gio.DBusCallFlags.NONE, timeout, None)

    def _get(self, name, prop):
        try:
            return self._call(name, 'org.freedesktop.DBus.Properties', 'Get',
                              GLib.Variant('(ss)', ('org.mpris.MediaPlayer2.Player', prop))).unpack()[0]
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
        """Runs in a worker thread: a slow or frozen player can never freeze the desktop."""
        if getattr(self, '_polling', False):
            return True
        self._polling = True

        def work():
            try:
                self._poll_body()
            except Exception:
                pass
            finally:
                self._polling = False
        threading.Thread(target=work, daemon=True).start()
        return True

    def _poll_body(self):
        names = self.players()
        chosen, status = None, 'Stopped'
        for n in names:
            s = self._get(n, 'PlaybackStatus') or 'Stopped'
            if s == 'Playing':
                chosen, status = n, s
                break
            if s == 'Paused' and not chosen:
                chosen, status = n, s
        old = (self.title, self.artist, self.status)
        self.player = chosen
        if chosen:
            md = self._get(chosen, 'Metadata') or {}
            self.title = str(md.get('xesam:title', '') or '')
            a = md.get('xesam:artist', '')
            self.artist = ', '.join(a) if isinstance(a, list) else str(a or '')
            self.album = str(md.get('xesam:album', '') or '')
            self.length = int(md.get('mpris:length', 0) or 0) / 1e6
            self.trackid = md.get('mpris:trackid')
            self.url = str(md.get('xesam:url', '') or '')
            self.shuffle = self._get(chosen, 'Shuffle')
            self.loop = self._get(chosen, 'LoopStatus')
            self.status = status
            self.position = (self._get(chosen, 'Position') or 0) / 1e6
            self._stamp = time.monotonic()
            url = md.get('mpris:artUrl', '')
            if url and url != self._art_url:
                self._art_url = url
                threading.Thread(target=self._load_art, args=(url,), daemon=True).start()
            elif not url and self._art_url:
                self.art, self._art_url, self.tint = None, None, RED
        else:
            self.title = self.artist = self.album = ''
            self.status = 'Stopped'
            self.art, self._art_url, self.tint = None, None, RED
        new = (self.title, self.artist, self.status)
        if self.status == 'Playing':
            self.last_playing_t = time.monotonic()
        if self.active and self.is_spotify:
            self._remember()
        if old != new:
            kind = 'track' if new[0] and (old[0], old[1]) != (new[0], new[1]) else 'media'
            GLib.idle_add(lambda k=kind: (self.on_change(k), False)[1])
        return True

    def live_position(self):
        if self.status == 'Playing':
            return min(self.length or 1e9, self.position + time.monotonic() - self._stamp)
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
            loader.write(data)
            loader.close()
            pb = loader.get_pixbuf()
            GLib.idle_add(self._set_art, pb, url)
        except Exception:
            pass

    def _set_art(self, pb, url):
        if url == self._art_url:
            self.art = pb
            self._art_ready = url
            self.tint = dominant_color(pb)
            if self.active and self.is_spotify:
                self._save_art()
            self.on_change('art')
        return False

    def _save_art(self):
        # only the cover that really belongs to the current song (it loads a moment after the title changes)
        if self.art is None or getattr(self, '_art_ready', None) != self._art_url:
            return
        if getattr(self, '_art_saved_for', None) == self._art_url:
            return
        try:
            os.makedirs(os.path.dirname(self.LAST_ART), exist_ok=True)
            self.art.savev(self.LAST_ART, 'png', [], [])
            self._art_saved_for = self._art_url
            self._last_art = self.art
        except Exception:
            pass

    def cmd(self, method):
        if self.player:
            try:
                self._call(self.player, 'org.mpris.MediaPlayer2.Player', method)
            except Exception:
                pass
            GLib.timeout_add(200, lambda: (self.poll(), False)[1])

    def seek_to(self, frac):
        if not (self.player and self.length):
            return
        target = frac * self.length
        try:
            if self.trackid:
                self._call(self.player, 'org.mpris.MediaPlayer2.Player', 'SetPosition',
                           GLib.Variant('(ox)', (self.trackid, int(target * 1e6))))
            else:
                raise ValueError
        except Exception:
            try:
                self._call(self.player, 'org.mpris.MediaPlayer2.Player', 'Seek',
                           GLib.Variant('(x)', (int((target - self.live_position()) * 1e6),)))
            except Exception:
                pass
        self.position, self._stamp = target, time.monotonic()

    @property
    def active(self):
        return bool(self.player and self.title)

    LAST = os.path.join(HOME, '.cache', 'outofreach', 'last-track.json')
    LAST_ART = os.path.join(HOME, '.cache', 'outofreach', 'last-art.png')

    def _remember(self):
        now = time.monotonic()
        d = {'title': self.title, 'artist': self.artist, 'album': self.album, 'length': self.length,
             'position': self.live_position(), 'shuffle': bool(getattr(self, 'shuffle', False)),
             'loop': getattr(self, 'loop', None) or 'None', 'player': self.player or ''}
        same = getattr(self, '_last', None) and self._last.get('title') == d['title']
        if same and now - getattr(self, '_last_save', 0) < 10:
            self._last.update(d)
            return
        self._last, self._last_save = d, now
        try:
            os.makedirs(os.path.dirname(self.LAST), exist_ok=True)
            with open(self.LAST + '.tmp', 'w') as fh:
                json.dump(d, fh)
            os.replace(self.LAST + '.tmp', self.LAST)
        except Exception:
            pass
        GLib.idle_add(lambda: (self._save_art(), False)[1])

    def last(self):
        if getattr(self, '_last', None) is None:
            try:
                self._last = json.load(open(self.LAST))
            except Exception:
                self._last = {}
        if getattr(self, '_last_art', None) is None and os.path.exists(self.LAST_ART):
            try:
                self._last_art = GdkPixbuf.Pixbuf.new_from_file(self.LAST_ART)
            except Exception:
                self._last_art = False
        return self._last

    def view(self):
        """What the widgets should show: the live player, or the last Spotify track (paused) if Spotify is closed."""
        if self.active:
            return self
        d = self.last()
        if d.get('title'):
            return LastTrack(self, d, getattr(self, '_last_art', None) or None)
        return self

    @property
    def is_spotify(self):
        return bool(self.player and ('spotify' in self.player.lower() or 'open.spotify.com' in getattr(self, 'url', '')))

    def set_prop(self, prop, value):
        if not self.player:
            return
        try:
            self._call(self.player, 'org.freedesktop.DBus.Properties', 'Set',
                       GLib.Variant('(ssv)', ('org.mpris.MediaPlayer2.Player', prop, value)))
        except Exception:
            pass
        GLib.timeout_add(250, lambda: (self.poll(), False)[1])

    def toggle_shuffle(self):
        self.set_prop('Shuffle', GLib.Variant('b', not bool(getattr(self, 'shuffle', False))))

    def cycle_loop(self):
        nxt = {'None': 'Playlist', 'Playlist': 'Track', 'Track': 'None'}.get(getattr(self, 'loop', None) or 'None', 'None')
        self.set_prop('LoopStatus', GLib.Variant('s', nxt))

    # ---- the player's own volume (its PulseAudio/PipeWire stream), like Spotify's volume slider
    def _stream(self):
        now = time.monotonic()
        if now - getattr(self, '_stream_t', 0) < 1.5:
            return getattr(self, '_stream_c', None)
        self._stream_t = now
        key = (self.player or '').lower().replace('org.mpris.mediaplayer2.', '').split('.')[0]
        aliases = {'chromium': ('chrom', 'google'), 'chrome': ('chrom', 'google'), 'firefox': ('firefox',), 'spotify': ('spotify',)}
        keys = aliases.get(key, (key,)) if key else ()
        found = None
        try:
            for si in json.loads(run(['pactl', '--format=json', 'list', 'sink-inputs']) or '[]'):
                pr = si.get('properties', {})
                ident = (pr.get('application.name', '') + ' ' + pr.get('application.process.binary', '') + ' ' +
                         pr.get('application.id', '')).lower()
                if keys and any(k in ident for k in keys):
                    vols = [v.get('value_percent', '100%') for v in si.get('volume', {}).values()]
                    pct = max(int(str(v).rstrip('%') or 0) for v in vols) if vols else 100
                    found = (si['index'], pct / 100, si.get('mute', False))
                    break
        except Exception:
            found = None
        self._stream_c = found
        return found

    def app_volume(self):
        st = self._stream()
        if st:
            return st[1]
        v = self._get(self.player, 'Volume') if self.player else None
        return float(v) if isinstance(v, (int, float)) else None

    def set_app_volume(self, frac):
        frac = max(0.0, min(1.0, frac))
        st = self._stream()
        if st:
            spawn(['pactl', 'set-sink-input-volume', str(st[0]), f'{int(frac * 100)}%'])
            self._stream_c = (st[0], frac, st[2])
            self._stream_t = time.monotonic()
        else:
            self.set_prop('Volume', GLib.Variant('d', frac))

    def raise_player(self):
        if self.player:
            try:
                self._call(self.player, 'org.mpris.MediaPlayer2', 'Raise')
            except Exception:
                pass


class LastTrack:
    """Stand-in for the player while Spotify is closed: shows the last song, paused. Any control
    starts Spotify in the background and passes the command on once it is ready."""

    def __init__(self, media, d, art):
        self.media, self.d = media, d
        self.title, self.artist, self.album = d.get('title', ''), d.get('artist', ''), d.get('album', '')
        self.length, self.position = d.get('length', 0), d.get('position', 0)
        self.shuffle, self.loop = d.get('shuffle', False), d.get('loop', 'None')
        self.art = art
        self.status = 'Paused'
        self.player = d.get('player') or 'org.mpris.MediaPlayer2.spotify'
        self.active = True
        self.is_spotify = True
        self.tint = dominant_color(art) if art else RED
        self.url = ''

    def live_position(self):
        return self.position

    def _resume(self, cmd):
        keeper = getattr(self.media, 'keeper', None)
        if keeper:
            keeper.resume(cmd)

    def cmd(self, method):
        self._resume('Play' if method == 'PlayPause' else method)

    def toggle_shuffle(self):
        self._resume('Play')

    def cycle_loop(self):
        self._resume('Play')

    def seek_to(self, frac):
        self._resume('Play')

    def raise_player(self):
        keeper = getattr(self.media, 'keeper', None)
        if keeper:
            keeper.show()

    def app_volume(self):
        return None

    def set_app_volume(self, frac):
        pass


class Weather:
    """Tiny wttr.in client (no key). Refreshes every 30 min."""

    def __init__(self, city, on_change):
        self.city, self.on_change = city, on_change
        self.temp = self.desc = None
        self.icon = ''
        GLib.timeout_add_seconds(20, self._kick)
        GLib.timeout_add_seconds(1800, self._kick)

    def _kick(self):
        threading.Thread(target=self._fetch, daemon=True).start()
        return True

    def _fetch(self):
        try:
            url = 'https://wttr.in/' + urllib.request.quote(self.city or '') + '?format=%t|%C|%c'
            req = urllib.request.Request(url, headers={'User-Agent': 'curl/8'})
            with urllib.request.urlopen(req, timeout=8) as r:
                t, d, c = r.read(200).decode('utf-8', 'replace').strip().split('|')[:3]
            GLib.idle_add(self._set, t.replace('+', ''), d, c.strip())
        except Exception:
            pass

    def _set(self, t, d, c):
        self.temp, self.desc, self.icon = t, d, c
        self.on_change('weather')
        return False
