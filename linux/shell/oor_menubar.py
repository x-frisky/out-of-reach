# Out of Reach — © 2026 Syed Mohsin Ali (x-frisky). MIT licence, see LICENSE.
"""macOS (Tahoe) style menu bar: transparent, wraps around the island/notch.

left   logo menu · bold app name · File · Edit · View · Window · Help   (real actions)
right  tray icons · battery · Wi-Fi · Spotlight · Control Center · clock
Menus slide from one title to the next while open, like on a Mac.
"""
import ctypes, os, platform, socket, subprocess, time
from datetime import datetime
from urllib.parse import unquote, urlparse

from oor_common import *

gi.require_version('Wnck', '3.0')
gi.require_version('GdkX11', '3.0')
from gi.repository import Wnck, GdkX11

BAR_H = 28
from oor_overlays import Overlay


# ------------------------------------------------------------------ synthetic keys (XTest) for File/Edit/View
class Keys:
    def __init__(self):
        try:
            self.x = ctypes.cdll.LoadLibrary('libX11.so.6')
            self.t = ctypes.cdll.LoadLibrary('libXtst.so.6')
            self.x.XOpenDisplay.restype = ctypes.c_void_p
            self.x.XKeysymToKeycode.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
            self.x.XStringToKeysym.restype = ctypes.c_ulong
            self.t.XTestFakeKeyEvent.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_int, ctypes.c_ulong]
            self.x.XFlush.argtypes = [ctypes.c_void_p]
            self.d = self.x.XOpenDisplay(None)
        except Exception:
            self.d = None

    def send(self, combo):
        """combo like 'ctrl+shift+z' or 'F11'."""
        if not self.d:
            return
        names = {'ctrl': 'Control_L', 'shift': 'Shift_L', 'alt': 'Alt_L', 'super': 'Super_L', 'plus': 'equal',
                 'minus': 'minus', '0': '0'}
        parts = [names.get(p, p) for p in combo.split('+')]
        codes = [self.x.XKeysymToKeycode(self.d, self.x.XStringToKeysym(p.encode())) for p in parts]
        for c in codes:
            self.t.XTestFakeKeyEvent(self.d, c, 1, 0)
        for c in reversed(codes):
            self.t.XTestFakeKeyEvent(self.d, c, 0, 0)
        self.x.XFlush(self.d)


TERMINALS = ('terminal', 'tilix', 'konsole', 'kitty', 'alacritty', 'terminator', 'xterm', 'wezterm', 'guake')


class MenuBar(Gtk.Window):
    def __init__(self, shell):
        super().__init__(type=Gtk.WindowType.TOPLEVEL)
        self.shell = shell
        self.s = shell.scale
        self.H = int(BAR_H * self.s)
        self.set_title('outofreach-menubar')
        self.set_decorated(False)
        self.set_resizable(False)
        self.set_skip_taskbar_hint(True)
        self.set_skip_pager_hint(True)
        self.set_accept_focus(False)
        self.set_type_hint(Gdk.WindowTypeHint.DOCK)
        self.stick()
        make_rgba(self)
        geo, _ = primary_geometry()
        self.geo = geo
        self.set_default_size(geo.width, self.H)
        self.set_size_request(geo.width, self.H)
        self.move(geo.x, geo.y)
        self.add_events(Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.POINTER_MOTION_MASK |
                        Gdk.EventMask.LEAVE_NOTIFY_MASK | Gdk.EventMask.SCROLL_MASK)
        self.connect('draw', self._draw)
        self.connect('button-press-event', self._press)
        self.add_events(Gdk.EventMask.BUTTON_RELEASE_MASK)
        self.connect('button-release-event', self._release)
        self.connect('motion-notify-event', self._motion)
        self.connect('leave-notify-event', lambda *_: (setattr(self, 'hover', None), self.queue_draw()))
        mbconf = shell.conf.get('menubar', {})
        self.mode = mbconf.get('autohide', 'smart')      # smart | always | never
        if self.mode == 'never':
            self.connect('realize', self._set_strut)
        self.reveal = Spring(1.0, 300, 30)
        self.solid = False
        self._anim = None
        self._last = time.monotonic()
        self._away_since = None
        self.connect('realize', lambda *_: self._shape())
        self.keys = Keys()
        self.items = []         # (id, x, w, kind, payload)
        self.hover = None
        self.open_id = None
        self._menu = None
        self.app_name = 'Files'
        self.app_info = None
        self.target_win = None
        Wnck.set_client_type(Wnck.ClientType.PAGER)
        self.screen = Wnck.Screen.get_default()
        self.screen.force_update()
        self.screen.connect('active-window-changed', lambda *_: self._active_changed())
        from oor_tray import Tray
        self.tray = Tray(lambda: GLib.idle_add(self.queue_draw) and None,
                         hidden=shell.conf.get('menubar', {}).get('tray_hidden', ['nm-applet', 'nm_applet', 'blueman']))
        self.wifi = {'on': True, 'ssid': '', 'signal': 0}
        GLib.timeout_add_seconds(1, self._tick)
        GLib.timeout_add(90, self._watch)
        GLib.timeout_add_seconds(15, self._wifi_poll)
        # real time: NetworkManager signals connection changes immediately
        try:
            sb = self._sysbus = Gio.bus_get_sync(Gio.BusType.SYSTEM, None)   # keep a reference or the listener dies
            sb.signal_subscribe('org.freedesktop.NetworkManager', None, 'StateChanged', None, None,
                                Gio.DBusSignalFlags.NONE, lambda *a: self._wifi_soon())
            sb.signal_subscribe('org.freedesktop.NetworkManager', 'org.freedesktop.DBus.Properties', 'PropertiesChanged',
                                '/org/freedesktop/NetworkManager', None, Gio.DBusSignalFlags.NONE, lambda *a: self._wifi_soon())
        except Exception:
            pass
        self._wifi_poll()
        self._active_changed()

    # ------------------------------------------------------------ struts (windows don't go under the bar)
    def _set_strut(self, *_):
        try:
            xid = self.get_window().get_xid()
            g = self.geo
            vals = f'0,0,{self.H},0,0,0,0,0,{g.x},{g.x + g.width - 1},0,0'
            subprocess.Popen(['xprop', '-id', str(xid), '-f', '_NET_WM_STRUT_PARTIAL', '32c', '-set', '_NET_WM_STRUT_PARTIAL', vals])
            subprocess.Popen(['xprop', '-id', str(xid), '-f', '_NET_WM_STRUT', '32c', '-set', '_NET_WM_STRUT', f'0,0,{self.H},0'])
        except Exception:
            pass

    # ------------------------------------------------------------ state
    def _tick(self):
        self.queue_draw()
        return True

    def _wifi_poll(self):
        def work():
            on = run(['nmcli', 'radio', 'wifi']).strip() == 'enabled'
            ssid, sig = '', 0
            for line in run(['nmcli', '-t', '-f', 'NAME,TYPE', 'connection', 'show', '--active']).splitlines():
                if line.endswith(':802-11-wireless'):
                    ssid = line.rsplit(':', 1)[0].replace('\\:', ':')
            if ssid:
                for line in run(['nmcli', '-t', '-f', 'ACTIVE,SIGNAL', 'dev', 'wifi', 'list', '--rescan', 'no'], timeout=3).splitlines():
                    if line.startswith('yes:'):
                        sig = int(line.split(':')[-1] or 0)
            self._bt_on = 'Powered: yes' in run(['bluetoothctl', 'show'], timeout=3)
            wired = any(':ethernet:connected' in l for l in run(['nmcli', '-t', '-f', 'DEVICE,TYPE,STATE', 'dev']).splitlines())
            GLib.idle_add(self._wifi_set, on, ssid, sig, wired)
        threading.Thread(target=work, daemon=True).start()
        return True

    def _wifi_soon(self):
        # NetworkManager signals before the change is complete: look now and again shortly after
        if not getattr(self, '_wifi_pending', None):
            self._wifi_pending = GLib.timeout_add(250, self._wifi_fire)
            GLib.timeout_add(1200, lambda: (self._wifi_poll(), False)[1])
            GLib.timeout_add(3000, lambda: (self._wifi_poll(), False)[1])

    def _wifi_fire(self):
        self._wifi_pending = None
        self._wifi_poll()
        return False

    def _wifi_set(self, on, ssid, sig, wired):
        prev = getattr(self, 'wifi', {}).get('ssid') if getattr(self, '_wifi_seen', False) else ssid
        self._wifi_seen = True
        if ssid != prev:
            self.shell.event('wifi:' + ssid)        # notch pop-up instead of the network applet's notification
        self.wifi = {'on': on, 'ssid': ssid, 'signal': sig, 'wired': wired}
        self.queue_draw()
        return False

    def _active_changed(self):
        w = self.screen.get_active_window()
        if w is not None and w.get_pid() == os.getpid():
            return          # one of our own popups (Spotlight, Control Center…) — keep the app name
        if w is None or w.get_window_type() == Wnck.WindowType.DESKTOP or (w.get_name() or '').startswith('outofreach'):
            self.app_name, self.app_info, self.target_win = 'Files', None, None
            fm = app_info('thunar.desktop') or app_info('nemo.desktop') or app_info('org.gnome.Nautilus.desktop')
            self.app_info = fm
        else:
            self.target_win = WinRef(w)
            info = None
            dock = getattr(self.shell, 'dock', None)
            if dock:
                info = dock._app_for_window(w)
            self.app_info = info
            name = info.get_name() if info else (w.get_class_group_name() or w.get_name() or 'App')
            for pre in ('Xfce ', 'GNOME ', 'Google '):
                if name.startswith(pre) and len(name) > len(pre) + 2:
                    name = name[len(pre):]
            self.app_name = name.replace(' File Manager', '').replace(' Web Browser', '')
        self.queue_draw()

    # ------------------------------------------------------------ layout
    def _layout(self, cr):
        s = self.s
        items = []
        x = 14 * s
        # logo
        items.append(('logo', x, 26 * s, 'menu', self.menu_logo))
        x += 26 * s + 8 * s
        tw, _ = text_size(cr, self.app_name, 10.5 * s, 'Bold')
        items.append(('app', x, tw + 18 * s, 'menu', self.menu_app))
        x += tw + 18 * s
        island_w = 196 * s
        limit = (self.geo.width - island_w) / 2 - 8 * s
        for name, fn in (('File', self.menu_file), ('Edit', self.menu_edit), ('View', self.menu_view),
                         ('Window', self.menu_window), ('Help', self.menu_help)):
            w, _ = text_size(cr, name, 10.5 * s)
            if x + w + 18 * s > limit:
                break
            items.append((name, x, w + 18 * s, 'menu', fn))
            x += w + 18 * s
        # right side, laid out from the right edge
        rx = self.geo.width - 12 * s
        now = datetime.now()
        clock = now.strftime('%a %d %b  ') + hm(now, self.shell.conf)
        cw, _ = text_size(cr, clock, 10.5 * s, 'Medium')
        rx -= cw + 16 * s
        items.append(('clock', rx, cw + 16 * s, 'clock', None))
        idents = ['control', 'spotlight', 'wifi', 'bluetooth', 'sound', 'battery']
        if self._dnd_on():
            idents.insert(1, 'focus')
        for ident in idents:
            w = (44 if ident == 'battery' else 28) * s
            if ident == 'battery' and self.shell.battery.level is None:
                continue
            rx -= w
            items.append((ident, rx, w, ident, None))
        rlimit = (self.geo.width + island_w) / 2 + 8 * s
        for it in reversed(self.tray.visible_items()):
            w = 26 * s
            if rx - w < rlimit:
                break
            rx -= w
            items.append(('tray:' + it.key, rx, w, 'tray', it))
        self.items = items
        return items

    # ------------------------------------------------------------ smart auto-hide
    def _covered(self):
        """True when a normal window on this workspace reaches the top of the screen."""
        ws = self.screen.get_active_workspace()
        me = os.getpid()
        for w in self.screen.get_windows() or []:
            if w.is_minimized() or w.get_window_type() != Wnck.WindowType.NORMAL or w.get_pid() == me:
                continue
            if ws and not w.is_on_workspace(ws):
                continue
            x, y, ww, hh = w.get_geometry()
            if y < self.geo.y + self.H + 2 and x < self.geo.x + self.geo.width and x + ww > self.geo.x:
                return True
        return False

    def _watch(self):
        px, py = pointer()
        now0 = time.monotonic()
        if now0 - getattr(self, '_cov_t', 0) > 0.35:
            self._cov_t, self._cov = now0, self._covered()
        key = (px, py, self._cov, self._menu is None, self.reveal.target)
        if key == getattr(self, '_last_key', None) and self._away_since is None:
            return True
        self._last_key = key
        on_screen = self.geo.x <= px < self.geo.x + self.geo.width
        isl = getattr(self.shell, 'island', None)
        half = ((isl.w.v / 2 + 18) if isl else 110) * self.s
        cx = self.geo.x + self.geo.width / 2
        over_notch = abs(px - cx) < half and py < self.geo.y + self.H + 4
        at_edge = on_screen and py <= self.geo.y + 1 and not over_notch
        in_bar = on_screen and py < self.geo.y + self.H + 2
        now0 = time.monotonic()
        if now0 - getattr(self, '_cov_t', 0) > 0.35:
            self._cov_t, self._cov = now0, self._covered()
        covered = self._cov
        if self.mode == 'never':
            want = 1
        elif self._menu is not None or at_edge:
            want = 1
        elif in_bar and self.reveal.target == 1 and not over_notch:
            want = 1
        elif self.mode == 'smart' and not covered:
            want = 1
        else:
            want = 0
        # small grace period before hiding so the bar does not flicker
        now = time.monotonic()
        if want == 0 and self.reveal.target == 1:
            if self._away_since is None:
                self._away_since = now
                want = 1
            elif now - self._away_since < 0.45:
                want = 1
        else:
            self._away_since = None
        solid = covered and self.mode != 'never'
        if solid != self.solid:
            self.solid = solid
            self.queue_draw()
        if self.reveal.target != want:
            self.reveal.set(want)
            if not self._anim:
                self._last = time.monotonic()
                self._anim = GLib.timeout_add(16, self._frame)
        return True

    def _frame(self):
        now = time.monotonic()
        dt, self._last = min(0.05, now - self._last), now
        more = self.reveal.step(dt)
        self._shape()
        self.queue_draw()
        if not more:
            self._anim = None
        return more

    def _shape(self):
        win = self.get_window()
        if not win:
            return
        if self.reveal.v > 0.5:
            reg = cairo.Region(cairo.RectangleInt(0, 0, self.geo.width, self.H))
        else:
            reg = cairo.Region()
        self.input_shape_combine_region(reg)

    # ------------------------------------------------------------ drawing
    def _draw(self, _w, cr):
        clear(cr)
        v = max(0.0, min(1.0, self.reveal.v))
        if v < 0.01:
            return
        cr.push_group()
        self._draw_bar(cr)
        cr.pop_group_to_source()
        cr.paint_with_alpha(v)

    def _draw_bar(self, cr):
        s = self.s
        cr.save()
        cr.translate(0, -(1 - max(0.0, min(1.0, self.reveal.v))) * self.H * 0.7)
        if self.solid:
            # over an app: solid black, so the bar and the notch read as one piece of hardware
            cr.set_source_rgba(0, 0, 0, 1)
            cr.paint()
        else:
            # over the desktop: Tahoe's transparent bar, with a whisper of shade for legibility
            g = cairo.LinearGradient(0, 0, 0, self.H)
            g.add_color_stop_rgba(0, 0, 0, 0, 0.30)
            g.add_color_stop_rgba(1, 0, 0, 0, 0.0)
            cr.set_source(g)
            cr.paint()
        self._draw_items(cr)
        cr.restore()

    def _draw_items(self, cr):
        s = self.s
        items = self._layout(cr)
        for ident, x, w, kind, payload in items:
            active = ident == self.open_id or (ident == self.hover and kind != 'menu') or (ident == self.hover and self.open_id)
            if active or ident == self.open_id:
                rrect(cr, x, 3 * s, w, self.H - 6 * s, 6 * s)
                cr.set_source_rgba(1, 1, 1, 0.22)
                cr.fill()
            ty = (self.H - 15 * s) / 2
            if ident == 'logo':
                self._logo(cr, x + w / 2, self.H / 2, 8 * s)
            elif ident == 'app':
                self._shadow_text(cr, self.app_name, x + 9 * s, ty, 10.5 * s, 'Bold')
            elif kind == 'menu':
                self._shadow_text(cr, ident, x + 9 * s, ty, 10.5 * s, 'Regular')
            elif ident == 'clock':
                now = datetime.now()
                clock = now.strftime('%a %d %b  ') + hm(now, self.shell.conf)
                self._shadow_text(cr, clock, x + 8 * s, ty, 10.5 * s, 'Medium')
            elif ident == 'control':
                self._cc_glyph(cr, x + w / 2, self.H / 2, 7 * s)
            elif ident == 'spotlight':
                cr.set_line_width(1.6 * s); cr.set_source_rgba(1, 1, 1, 1)
                cr.new_path(); cr.arc(x + w / 2 - 1.5 * s, self.H / 2 - 1.5 * s, 4.6 * s, 0, 2 * math.pi); cr.stroke()
                cr.move_to(x + w / 2 + 2 * s, self.H / 2 + 2 * s); cr.line_to(x + w / 2 + 5.5 * s, self.H / 2 + 5.5 * s); cr.stroke()
            elif ident == 'wifi':
                self._wifi_glyph(cr, x + w / 2, self.H / 2 + 4 * s, 9 * s)
            elif ident == 'battery':
                self._battery_glyph(cr, x + 6 * s, self.H / 2, s)
            elif ident == 'sound':
                v = self.shell.volume
                glyph(cr, 'mute' if v.muted or v.level == 0 else 'speaker', x + w / 2, self.H / 2, 7 * s, (1, 1, 1), 1)
            elif ident == 'bluetooth':
                self._bt_glyph(cr, x + w / 2, self.H / 2, 6.5 * s)
            elif ident == 'focus':
                cr.set_source_rgba(1, 1, 1, 1); cr.new_path()
                cr.arc(x + w / 2, self.H / 2, 6 * s, 0, 2 * math.pi); cr.fill()
                cr.set_operator(cairo.OPERATOR_CLEAR); cr.arc(x + w / 2 + 3 * s, self.H / 2 - 2.5 * s, 5 * s, 0, 2 * math.pi); cr.fill()
                cr.set_operator(cairo.OPERATOR_OVER)
            elif kind == 'tray':
                pb = self.tray.icon(payload, int(16 * s))
                if pb:
                    sz = 16 * s
                    cr.save()
                    cr.translate(x + (w - sz) / 2, (self.H - sz) / 2)
                    cr.scale(sz / pb.get_width(), sz / pb.get_height())
                    Gdk.cairo_set_source_pixbuf(cr, pb, 0, 0)
                    cr.paint()
                    cr.restore()

    def _shadow_text(self, cr, s, x, y, size, weight):
        text(cr, s, x, y + 0.8, size, (0, 0, 0), weight, 0.35)
        text(cr, s, x, y, size, (1, 1, 1), weight, 1)

    def _logo(self, cr, cx, cy, r):
        cr.new_path()
        cr.set_source_rgba(1, 1, 1, 1)
        cr.arc(cx, cy, r, 0, 2 * math.pi)
        cr.fill()
        cr.set_source_rgba(0.75, 0.0, 0.1, 1)
        cr.set_line_width(r * 0.34)
        cr.new_path(); cr.arc(cx - r * 0.28, cy + r * 0.32, r * 0.52, math.radians(200), math.radians(330)); cr.stroke()
        cr.new_path(); cr.arc(cx + r * 0.28, cy - r * 0.32, r * 0.52, math.radians(20), math.radians(150)); cr.stroke()

    def _cc_glyph(self, cr, cx, cy, r):
        cr.set_source_rgba(1, 1, 1, 1)
        cr.set_line_width(1.4 * self.s)
        for dy, knob in ((-0.45, 1), (0.45, -1)):
            rrect(cr, cx - r, cy + dy * r - r * 0.32, 2 * r, r * 0.64, r * 0.32); cr.stroke()
            cr.arc(cx + knob * r * 0.62, cy + dy * r, r * 0.22, 0, 2 * math.pi); cr.fill()

    def _dnd_on(self):
        return run_cached(['xfconf-query', '-c', 'xfce4-notifyd', '-p', '/do-not-disturb'],
                          done=self.queue_draw).strip() == 'true'

    def _bt_glyph(self, cr, cx, cy, r):
        cr.set_source_rgba(1, 1, 1, 1 if getattr(self, '_bt_on', True) else 0.45)
        cr.set_line_width(1.5 * self.s); cr.set_line_join(cairo.LINE_JOIN_ROUND); cr.new_path()
        cr.move_to(cx - r * 0.55, cy - r * 0.5); cr.line_to(cx + r * 0.5, cy + r * 0.45); cr.line_to(cx, cy + r * 0.95)
        cr.line_to(cx, cy - r * 0.95); cr.line_to(cx + r * 0.5, cy - r * 0.45); cr.line_to(cx - r * 0.55, cy + r * 0.5)
        cr.stroke()

    def _wifi_glyph(self, cr, cx, cy, r):
        wf = self.wifi
        if wf.get('wired') and not wf.get('ssid'):
            cr.set_source_rgba(1, 1, 1, 1)
            for dx in (-0.5, 0, 0.5):
                cr.rectangle(cx + dx * r - 1.2 * self.s, cy - r * 0.9, 2.4 * self.s, r * 0.8); cr.fill()
            return
        bars = 0 if not wf['on'] or not wf['ssid'] else (3 if wf['signal'] > 66 else 2 if wf['signal'] > 33 else 1)
        cr.set_line_cap(cairo.LINE_CAP_ROUND)
        for i, k in enumerate((1.0, 0.66, 0.33)):
            lit = (3 - i) <= bars
            cr.set_source_rgba(1, 1, 1, 1 if lit else 0.35)
            cr.set_line_width(1.8 * self.s)
            cr.new_path()
            cr.arc(cx, cy, r * k, math.radians(225), math.radians(315))
            cr.stroke()
        cr.set_source_rgba(1, 1, 1, 1 if bars else 0.35)
        cr.new_path(); cr.arc(cx, cy - 0.5, 1.6 * self.s, 0, 2 * math.pi); cr.fill()

    def _battery_glyph(self, cr, x, cy, s):
        b = self.shell.battery
        lvl = b.level or 0
        w, h = 24 * s, 11.5 * s
        rrect(cr, x, cy - h / 2, w, h, 3.2 * s)
        cr.set_source_rgba(1, 1, 1, 0.45); cr.set_line_width(1.1 * s); cr.stroke()
        rrect(cr, x + w + 1.2 * s, cy - 2 * s, 1.6 * s, 4 * s, 0.8 * s); cr.fill()
        col = (1, 1, 1) if lvl > 0.2 or b.charging else (1, 0.23, 0.19)
        if b.charging:
            col = GREEN if lvl < 1 else (1, 1, 1)
        rrect(cr, x + 2 * s, cy - h / 2 + 2 * s, max(2 * s, (w - 4 * s) * lvl), h - 4 * s, 1.8 * s)
        cr.set_source_rgba(*col, 1); cr.fill()
        if b.charging:
            glyph(cr, 'bolt', x + w / 2, cy, 5 * s, (0, 0, 0), 0.85)

    # ------------------------------------------------------------ input
    def _item_at(self, x):
        for it in self.items:
            if it[1] <= x <= it[1] + it[2]:
                return it
        return None

    def _motion(self, _w, ev):
        it = self._item_at(ev.x)
        h = it[0] if it else None
        if h != self.hover:
            self.hover = h
            self.queue_draw()
        return False

    def open_by_name(self, name):
        cr = cairo.Context(cairo.ImageSurface(cairo.FORMAT_ARGB32, 1, 1))
        self._layout(cr)
        for it in self.items:
            if it[0].lower() == name.lower():
                if it[3] == 'menu':
                    self._open_menu(it, None)
                elif it[3] in ('wifi', 'battery'):
                    self._open_menu(it, None, self.menu_wifi() if it[3] == 'wifi' else self.menu_battery())
                return

    def _press(self, _w, ev):
        it = self._item_at(ev.x)
        if not it:
            return True
        ident, x, w, kind, payload = it
        if kind == 'menu':
            self._open_menu(it, ev)
        elif kind == 'clock':
            self.shell.toggle('calendar')
        elif kind == 'control':
            self.shell.toggle('control')
        elif kind == 'spotlight':
            self.shell.toggle('spotlight')
        elif kind == 'wifi':
            self._open_menu(it, ev, self.menu_wifi())
        elif kind in ('sound', 'bluetooth'):
            self.shell.toggle('control')
            if self.shell.cc.get_visible():
                self.shell.cc.go('sound' if kind == 'sound' else 'bt')
        elif kind == 'focus':
            spawn(['xfconf-query', '-c', 'xfce4-notifyd', '-p', '/do-not-disturb', '-s', 'false'])
            GLib.timeout_add(300, lambda: (run_cached_reset(['xfconf-query', '-c', 'xfce4-notifyd', '-p', '/do-not-disturb']), False)[1])
        elif kind == 'battery':
            self._open_menu(it, ev, self.menu_battery())
        elif kind == 'tray':
            self._tray_press = (payload, ev.button)
        return True

    def _release(self, _w, ev):
        tp = getattr(self, '_tray_press', None)
        self._tray_press = None
        it = self._item_at(ev.x)
        if tp and it and it[3] == 'tray' and it[4] is tp[0]:
            x, w = it[1], it[2]
            evc = ev.copy()
            GLib.timeout_add(30, lambda: (self.tray.click(tp[0], tp[1], self.geo.x + x + w / 2, self.geo.y + self.H, event=evc), False)[1])
        return True

    def _open_menu(self, it, ev, menu=None):
        ident, x, w, kind, fn = it
        if self._menu:
            self._menu.cancel()
        self._remember_target()
        m = menu if menu is not None else fn()
        m.get_style_context().add_class('oor-menu')
        self._menu = m
        self.open_id = ident
        m.connect('deactivate', self._menu_closed)
        rect = Gdk.Rectangle()
        rect.x, rect.y, rect.width, rect.height = int(x), 0, int(w), self.H
        m.show_all()
        m.popup_at_rect(self.get_window(), rect, Gdk.Gravity.SOUTH_WEST, Gdk.Gravity.NORTH_WEST, ev)
        self.queue_draw()
        GLib.timeout_add(60, self._slide_watch)

    def _menu_closed(self, *_):
        self.open_id = None
        self._menu = None
        self.queue_draw()

    def _slide_watch(self):
        """While a menu is open, moving along the bar opens the neighbouring menu (macOS behaviour)."""
        if not self._menu:
            return False
        px, py = pointer()
        if self.geo.y <= py < self.geo.y + self.H:
            it = self._item_at(px - self.geo.x)
            if it and it[0] != self.open_id and it[3] in ('menu',):
                ev = Gdk.Event.new(Gdk.EventType.BUTTON_PRESS)
                self._menu.cancel()
                GLib.timeout_add(10, lambda: (self._open_menu(it, None), False)[1])
                return False
        return True

    # ------------------------------------------------------------ actions
    def _remember_target(self):
        w = self.screen.get_active_window()
        if w and w.get_pid() == os.getpid():
            return
        if w and w.get_window_type() != Wnck.WindowType.DESKTOP and not (w.get_name() or '').startswith('outofreach'):
            self.target_win = WinRef(w)

    def _is_terminal(self):
        w = self.target_win
        c = ((w.get_class_group_name() or '') if w else '').lower()
        return any(t in c for t in TERMINALS)

    def _key(self, combo, term_combo=None):
        def go():
            w = self.target_win
            if w:
                w.activate(GdkX11.x11_get_server_time(self.get_window()))
            GLib.timeout_add(140, lambda: (self.keys.send(term_combo if term_combo and self._is_terminal() else combo), False)[1])
            return False
        GLib.timeout_add(60, go)

    def _item(self, menu, label, cb=None, accel='', sensitive=True):
        mi = Gtk.MenuItem()
        box = Gtk.Box(spacing=24)
        l = Gtk.Label(label=label, xalign=0)
        box.pack_start(l, True, True, 0)
        if accel:
            a = Gtk.Label(label=accel, xalign=1)
            a.get_style_context().add_class('dim-label')
            box.pack_end(a, False, False, 0)
        mi.add(box)
        mi.set_sensitive(sensitive and cb is not None)
        if cb:
            mi.connect('activate', lambda *_: cb())
        menu.append(mi)
        return mi

    def _sep(self, menu):
        menu.append(Gtk.SeparatorMenuItem())

    def _sub(self, menu, label):
        mi = Gtk.MenuItem(label=label)
        sub = Gtk.Menu()
        mi.set_submenu(sub)
        menu.append(mi)
        return sub

    def _app_windows(self):
        w = self.target_win
        if not w:
            return []
        app = w.get_application()
        cls = w.get_class_group_name()
        return [WinRef(x) for x in self.screen.get_windows() or []
                if x.get_window_type() == Wnck.WindowType.NORMAL and x.get_class_group_name() == cls]

    # ---- logo menu
    def menu_logo(self):
        m = Gtk.Menu()
        self._item(m, 'About This Computer', self.about_dialog)
        self._sep(m)
        self._item(m, 'System Settings…', lambda: spawn(['xfce4-settings-manager']))
        if shutil.which('mintinstall'):
            self._item(m, 'App Store…', lambda: spawn(['mintinstall']))
        rec = self._sub(m, 'Recent Items')
        for path in self._recent()[:10]:
            self._item(rec, os.path.basename(path), (lambda p=path: spawn(['xdg-open', p])))
        if not rec.get_children():
            self._item(rec, 'No recent items')
        self._sep(m)
        self._item(m, 'Force Quit…', self.force_quit_dialog, 'Ctrl+Alt+Esc')
        self._sep(m)
        self._item(m, 'Sleep', lambda: spawn(['systemctl', 'suspend']))
        self._item(m, 'Restart…', lambda: self._confirm('restart', 'Are you sure you want to restart your computer now?', ['xfce4-session-logout', '--reboot', '--fast']))
        self._item(m, 'Shut Down…', lambda: self._confirm('shut down', 'Are you sure you want to shut down your computer now?', ['xfce4-session-logout', '--halt', '--fast']))
        self._sep(m)
        self._item(m, 'Lock Screen', lambda: spawn(['xflock4']), 'Super+L')
        user = os.environ.get('USER', '')
        self._item(m, f'Log Out {user}…', lambda: self._confirm('log out', 'Are you sure you want to quit all applications and log out now?', ['xfce4-session-logout', '--logout', '--fast']))
        return m

    def _recent(self):
        p = os.path.join(HOME, '.local', 'share', 'recently-used.xbel')
        out = []
        try:
            import xml.etree.ElementTree as ET
            root = ET.parse(p).getroot()
            bms = sorted(root.findall('bookmark'), key=lambda b: b.get('modified', ''), reverse=True)
            for b in bms:
                href = b.get('href', '')
                if href.startswith('file://'):
                    path = unquote(urlparse(href).path)
                    if os.path.exists(path):
                        out.append(path)
        except Exception:
            pass
        return out

    def _confirm(self, verb, msg, cmd):
        d = Gtk.MessageDialog(None, 0, Gtk.MessageType.QUESTION, Gtk.ButtonsType.NONE, msg)
        d.format_secondary_text('Unsaved work in open apps may be lost.')
        d.add_button('Cancel', Gtk.ResponseType.CANCEL)
        d.add_button(verb.title(), Gtk.ResponseType.OK)
        d.set_default_response(Gtk.ResponseType.CANCEL)
        d.set_keep_above(True)
        if d.run() == Gtk.ResponseType.OK:
            spawn(cmd)
        d.destroy()

    def about_dialog(self):
        win = Gtk.Window(title='About This Computer')
        win.set_resizable(False)
        win.set_keep_above(True)
        win.set_position(Gtk.WindowPosition.CENTER)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        box.set_margin_top(22); box.set_margin_bottom(22); box.set_margin_start(40); box.set_margin_end(40)
        img = Gtk.Image()
        pb = load_icon(os.path.join(SHARE, 'icons', 'oor-logo.png'), 96)
        if pb:
            img.set_from_pixbuf(pb)
        box.pack_start(img, False, False, 6)
        osname = 'Linux'
        try:
            for line in open('/etc/os-release'):
                if line.startswith('PRETTY_NAME='):
                    osname = line.split('=', 1)[1].strip().strip('"')
        except Exception:
            pass
        title = Gtk.Label()
        title.set_markup(f'<span size="x-large" weight="bold">{GLib.markup_escape_text(socket.gethostname())}</span>')
        box.pack_start(title, False, False, 0)
        cpu = ''
        try:
            for line in open('/proc/cpuinfo'):
                if line.startswith('model name'):
                    cpu = ' '.join(line.split(':', 1)[1].split())
                    break
        except Exception:
            pass
        mem = 0
        try:
            mem = int(open('/proc/meminfo').readline().split()[1]) / 1048576
        except Exception:
            pass
        gpu = ''
        for line in run(['lspci']).splitlines():
            if 'VGA' in line or '3D controller' in line:
                gpu = line.split(':', 2)[-1].strip()
                break
        st = os.statvfs('/')
        disk = f'{st.f_bavail * st.f_frsize / 1e9:.0f} GB available of {st.f_blocks * st.f_frsize / 1e9:.0f} GB'
        geo = self.geo
        rows = [('Chip', cpu), ('Graphics', gpu), ('Memory', f'{mem:.0f} GB'), ('Display', f'{geo.width} × {geo.height}'),
                ('Storage', disk), ('System', f'{osname} · kernel {platform.release()}'),
                ('Desktop', 'Out of Reach · © 2026 Syed Mohsin Ali (x-frisky)')]
        grid = Gtk.Grid(column_spacing=14, row_spacing=6)
        grid.set_margin_top(14)
        for i, (k, v) in enumerate(rows):
            a = Gtk.Label(label=k, xalign=1); a.get_style_context().add_class('dim-label')
            b = Gtk.Label(label=v, xalign=0); b.set_selectable(True); b.set_max_width_chars(46); b.set_line_wrap(True)
            grid.attach(a, 0, i, 1, 1); grid.attach(b, 1, i, 1, 1)
        box.pack_start(grid, False, False, 0)
        btn = Gtk.Button(label='More Info…')
        btn.connect('clicked', lambda *_: spawn(['mintreport']) if shutil.which('mintreport') else spawn(['xfce4-taskmanager']))
        btn.set_halign(Gtk.Align.CENTER)
        btn.set_margin_top(14)
        box.pack_start(btn, False, False, 0)
        win.add(box)
        win.show_all()

    def force_quit_dialog(self):
        win = Gtk.Window(title='Force Quit Applications')
        win.set_keep_above(True)
        win.set_position(Gtk.WindowPosition.CENTER)
        win.set_default_size(380, 320)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        box.set_margin_top(14); box.set_margin_bottom(14); box.set_margin_start(14); box.set_margin_end(14)
        box.pack_start(Gtk.Label(label='If an app doesn’t respond for a while, select its name and click Force Quit.',
                                 wrap=True, xalign=0), False, False, 0)
        store = Gtk.ListStore(GdkPixbuf.Pixbuf, str, int)
        seen = set()
        for w in self.screen.get_windows() or []:
            if w.get_window_type() != Wnck.WindowType.NORMAL or w.is_skip_tasklist():
                continue
            pid = w.get_pid()
            if not pid or pid in seen:
                continue
            seen.add(pid)
            store.append([w.get_mini_icon(), w.get_class_group_name() or w.get_name(), pid])
        tv = Gtk.TreeView(model=store)
        tv.set_headers_visible(False)
        tv.append_column(Gtk.TreeViewColumn('', Gtk.CellRendererPixbuf(), pixbuf=0))
        tv.append_column(Gtk.TreeViewColumn('', Gtk.CellRendererText(), text=1))
        sc = Gtk.ScrolledWindow(); sc.add(tv)
        box.pack_start(sc, True, True, 0)
        btn = Gtk.Button(label='Force Quit')
        btn.get_style_context().add_class('destructive-action')
        btn.set_halign(Gtk.Align.END)

        def kill(*_):
            mdl, it = tv.get_selection().get_selected()
            if not it:
                return
            name, pid = mdl[it][1], mdl[it][2]
            d = Gtk.MessageDialog(win, 0, Gtk.MessageType.WARNING, Gtk.ButtonsType.OK_CANCEL, f'Do you want to force quit “{name}”?')
            d.format_secondary_text('You will lose any unsaved changes.')
            if d.run() == Gtk.ResponseType.OK:
                try:
                    os.kill(pid, 9)
                except Exception:
                    pass
                mdl.remove(it)
            d.destroy()
        btn.connect('clicked', kill)
        box.pack_start(btn, False, False, 0)
        win.add(box)
        win.show_all()

    # ---- app menu
    def menu_app(self):
        m = Gtk.Menu()
        n = self.app_name
        info = self.app_info
        self._item(m, f'About {n}', (lambda: self._about_app()) if info else None)
        self._sep(m)
        self._item(m, f'Hide {n}', lambda: [w.minimize() for w in self._app_windows()], 'Ctrl+H' if False else '')
        self._item(m, 'Hide Others', self._hide_others)
        self._item(m, 'Show All', lambda: [w.unminimize(Gtk.get_current_event_time()) for w in self.screen.get_windows() or [] if w.is_minimized()])
        self._sep(m)
        self._item(m, f'Quit {n}', (lambda: [w.close(Gtk.get_current_event_time()) for w in self._app_windows()]) if self.target_win else None, 'Ctrl+Q')
        return m

    def _hide_others(self):
        mine = set(self._app_windows())
        for w in self.screen.get_windows() or []:
            if w.get_window_type() == Wnck.WindowType.NORMAL and w not in mine:
                w.minimize()

    def _about_app(self):
        info = self.app_info
        d = Gtk.AboutDialog()
        d.set_program_name(info.get_display_name())
        d.set_comments(info.get_description() or '')
        pb = load_icon(info.get_icon(), 96)
        if pb:
            d.set_logo(pb)
        d.set_keep_above(True)
        d.run()
        d.destroy()

    # ---- File / Edit / View
    def menu_file(self):
        m = Gtk.Menu()
        k = self._key
        self._item(m, 'New Window', lambda: k('ctrl+n', 'ctrl+shift+n'), 'Ctrl+N')
        self._item(m, 'New Tab', lambda: k('ctrl+t', 'ctrl+shift+t'), 'Ctrl+T')
        self._item(m, 'Open…', lambda: k('ctrl+o'), 'Ctrl+O')
        self._sep(m)
        self._item(m, 'Close Window', lambda: k('ctrl+w', 'ctrl+shift+w'), 'Ctrl+W')
        self._item(m, 'Save', lambda: k('ctrl+s'), 'Ctrl+S')
        self._item(m, 'Save As…', lambda: k('ctrl+shift+s'), 'Shift+Ctrl+S')
        self._sep(m)
        self._item(m, 'Print…', lambda: k('ctrl+p'), 'Ctrl+P')
        return m

    def menu_edit(self):
        m = Gtk.Menu()
        k = self._key
        self._item(m, 'Undo', lambda: k('ctrl+z'), 'Ctrl+Z')
        self._item(m, 'Redo', lambda: k('ctrl+shift+z'), 'Shift+Ctrl+Z')
        self._sep(m)
        self._item(m, 'Cut', lambda: k('ctrl+x', 'ctrl+shift+x'), 'Ctrl+X')
        self._item(m, 'Copy', lambda: k('ctrl+c', 'ctrl+shift+c'), 'Ctrl+C')
        self._item(m, 'Paste', lambda: k('ctrl+v', 'ctrl+shift+v'), 'Ctrl+V')
        self._item(m, 'Select All', lambda: k('ctrl+a', 'ctrl+shift+a'), 'Ctrl+A')
        self._sep(m)
        self._item(m, 'Find…', lambda: k('ctrl+f', 'ctrl+shift+f'), 'Ctrl+F')
        self._item(m, 'Emoji & Symbols', lambda: spawn(['gucharmap']) if shutil.which('gucharmap') else self.shell.toggle('spotlight'))
        return m

    def menu_view(self):
        m = Gtk.Menu()
        k = self._key
        self._item(m, 'Zoom In', lambda: k('ctrl+plus', 'ctrl+plus'), 'Ctrl++')
        self._item(m, 'Zoom Out', lambda: k('ctrl+minus'), 'Ctrl+−')
        self._item(m, 'Actual Size', lambda: k('ctrl+0'), 'Ctrl+0')
        self._sep(m)
        self._item(m, 'Reload', lambda: k('F5'), 'F5')
        self._item(m, 'Enter Full Screen', lambda: k('F11'), 'F11')
        return m

    # ---- Window
    def menu_window(self):
        m = Gtk.Menu()
        w = self.target_win
        t = lambda: Gtk.get_current_event_time()
        self._item(m, 'Minimize', (lambda: w.minimize()) if w else None, 'Super+H')
        self._item(m, 'Zoom', (lambda: w.unmaximize() if w.is_maximized() else w.maximize()) if w else None)
        self._item(m, 'Fill', (lambda: w.maximize()) if w else None)
        self._item(m, 'Center', (lambda: self._place(w, 'center')) if w else None)
        sub = self._sub(m, 'Move & Resize')
        for label, how in (('Left', 'left'), ('Right', 'right'), ('Top', 'top'), ('Bottom', 'bottom'),
                           ('Top Left', 'tl'), ('Top Right', 'tr'), ('Bottom Left', 'bl'), ('Bottom Right', 'br'),
                           ('Return to Previous Size', 'restore')):
            self._item(sub, label, (lambda h=how: self._place(w, h)) if w else None)
        self._sep(m)
        self._item(m, 'Bring All to Front', lambda: [x.activate(t()) for x in self._app_windows()])
        wins = self._app_windows()
        if wins:
            self._sep(m)
            for x in wins:
                self._item(m, ('✓ ' if x == w else '   ') + (x.get_name() or '')[:60], (lambda x=x: x.activate(t())))
        return m

    def _place(self, w, how):
        _, wa = primary_geometry()
        x, y, W, H = wa.x, wa.y, wa.width, wa.height
        if not hasattr(self, '_prev_geo'):
            self._prev_geo = {}
        if how == 'restore':
            prev = self._prev_geo.get(w.get_xid())
            if prev:
                w.set_geometry(Wnck.WindowGravity.STATIC, Wnck.WindowMoveResizeMask.X | Wnck.WindowMoveResizeMask.Y |
                               Wnck.WindowMoveResizeMask.WIDTH | Wnck.WindowMoveResizeMask.HEIGHT, *prev)
            return
        if w.is_maximized():
            w.unmaximize()
        self._prev_geo[w.get_xid()] = w.get_geometry()
        gx, gy, gw, gh = w.get_geometry()
        table = {
            'left': (x, y, W // 2, H), 'right': (x + W // 2, y, W - W // 2, H),
            'top': (x, y, W, H // 2), 'bottom': (x, y + H // 2, W, H - H // 2),
            'tl': (x, y, W // 2, H // 2), 'tr': (x + W // 2, y, W - W // 2, H // 2),
            'bl': (x, y + H // 2, W // 2, H - H // 2), 'br': (x + W // 2, y + H // 2, W - W // 2, H - H // 2),
            'center': (x + (W - gw) // 2, y + (H - gh) // 2, gw, gh),
        }
        g = table[how]
        w.set_geometry(Wnck.WindowGravity.NORTHWEST, Wnck.WindowMoveResizeMask.X | Wnck.WindowMoveResizeMask.Y |
                       Wnck.WindowMoveResizeMask.WIDTH | Wnck.WindowMoveResizeMask.HEIGHT, *g)

    # ---- Help
    def menu_help(self):
        m = Gtk.Menu()
        self._item(m, 'Search', lambda: self.shell.toggle('spotlight'), 'Super+Space')
        self._sep(m)
        self._item(m, 'Keyboard Shortcuts', self.shortcuts_dialog)
        readme = os.path.join(SHARE, 'README.md')
        self._item(m, 'Out of Reach Help', (lambda: spawn(['xdg-open', readme])) if os.path.exists(readme) else None)
        return m

    def shortcuts_dialog(self):
        rows = [('Super+Space', 'Spotlight'), ('Super+A', 'Launchpad'), ('Super+C', 'Control Center'), ('Super+N', 'Open the island'),
                ('Super+Tab / Alt+Tab', 'Switch apps'), ('Super+H', 'Minimize window'), ('Super+Q', 'Quit app'),
                ('Super+L', 'Lock screen'), ('Shift+Super+3', 'Screenshot (full)'), ('Shift+Super+4', 'Screenshot (area)'),
                ('Ctrl+Alt+Esc', 'Force Quit'), ('Super+←/→', 'Tile left / right')]
        d = Gtk.MessageDialog(None, 0, Gtk.MessageType.INFO, Gtk.ButtonsType.CLOSE, 'Keyboard Shortcuts')
        d.format_secondary_markup('\n'.join(f'<b>{GLib.markup_escape_text(k)}</b>    {GLib.markup_escape_text(v)}' for k, v in rows))
        d.set_keep_above(True)
        d.run()
        d.destroy()

    # ---- status menus
    def menu_wifi(self):
        m = Gtk.Menu()
        wf = self.wifi
        head = Gtk.CheckMenuItem(label='Wi-Fi')
        head.set_active(wf['on'])
        head.connect('toggled', lambda c: (spawn(['nmcli', 'radio', 'wifi', 'on' if c.get_active() else 'off']),
                                           GLib.timeout_add(2000, lambda: (self._wifi_poll(), False)[1])))
        m.append(head)
        if wf['on']:
            self._sep(m)
            nets = []
            for line in run(['nmcli', '-t', '-f', 'IN-USE,SSID,SIGNAL,SECURITY', 'dev', 'wifi', 'list'], timeout=5).splitlines():
                p = line.split(':')
                if len(p) >= 4 and p[1] and p[1] not in [n[1] for n in nets]:
                    nets.append((p[0] == '*', p[1], int(p[2] or 0), p[3]))
            nets.sort(key=lambda n: (not n[0], -n[2]))
            if nets and nets[0][0]:
                self._item(m, f'✓  {nets[0][1]}', lambda: None).set_sensitive(True)
                self._sep(m)
            hdr = Gtk.MenuItem(label='Other Networks'); hdr.set_sensitive(False); m.append(hdr)
            for cur, ssid, sig, sec in nets[:12]:
                if cur:
                    continue
                bars = '▂▄▆█'[:max(1, (sig + 24) // 25)]
                lock = ' 🔒' if sec and sec != '--' else ''
                self._item(m, f'{ssid}{lock}   {bars}', (lambda s=ssid, secured=bool(lock): self._connect(s, secured)))
        self._item(m, 'Network Preferences in Control Center…', lambda: (self.shell.toggle('control'), self.shell.cc.go('wifi')))
        self._sep(m)
        self._item(m, 'Wi-Fi Settings…', lambda: spawn(['nm-connection-editor']))
        return m

    def _connect(self, ssid, secured):
        import oor_net
        known = any(n[1] == ssid and n[4] for n in oor_net.wifi_networks())
        oor_net.join_wifi(ssid, secured, known, after=self._wifi_poll)
        return

    def _connect_old(self, ssid, secured):
        def attempt(pw=None):
            cmd = ['nmcli', 'dev', 'wifi', 'connect', ssid] + (['password', pw] if pw else [])
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=40)
            GLib.idle_add(done, r.returncode == 0, pw)

        def done(ok, pw):
            if not ok and secured and pw is None:
                ask()
            elif not ok:
                import oor_net
                oor_net.tell(f'Could not join “{ssid}”', 'Wi-Fi')
            self._wifi_poll()
            return False

        def ask():
            d = Gtk.Dialog(title='Wi-Fi')
            d.set_keep_above(True)
            d.add_button('Cancel', Gtk.ResponseType.CANCEL)
            d.add_button('Join', Gtk.ResponseType.OK)
            box = d.get_content_area(); box.set_spacing(8); box.set_margin_start(16); box.set_margin_end(16); box.set_margin_top(12)
            box.add(Gtk.Label(label=f'The Wi-Fi network “{ssid}” requires a password.', xalign=0))
            e = Gtk.Entry(); e.set_visibility(False); e.set_activates_default(True)
            box.add(e)
            d.set_default_response(Gtk.ResponseType.OK)
            d.show_all()
            if d.run() == Gtk.ResponseType.OK and e.get_text():
                threading.Thread(target=attempt, args=(e.get_text(),), daemon=True).start()
            d.destroy()
        threading.Thread(target=attempt, daemon=True).start()

    def menu_battery(self):
        m = Gtk.Menu()
        b = self.shell.battery
        hdr = Gtk.MenuItem(label=f'Battery  {round((b.level or 0) * 100)}%'); hdr.set_sensitive(False); m.append(hdr)
        src = Gtk.MenuItem(label='Power Source: ' + ('Power Adapter' if b.charging else 'Battery')); src.set_sensitive(False); m.append(src)
        self._sep(m)
        self._item(m, 'Battery Settings…', lambda: spawn(['xfce4-power-manager-settings']))
        return m


class CalendarPopover(Overlay):
    """Clock click: date, month calendar, weather — like Notification Center's calendar widget."""
    H_BAR = BAR_H

    def __init__(self, shell):
        super().__init__(shell, 'Calendar')
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        box.get_style_context().add_class('oor-tile')
        box.set_size_request(300, -1)
        self.big = Gtk.Label(xalign=0)
        self.sub = Gtk.Label(xalign=0)
        self.sub.get_style_context().add_class('sub')
        box.pack_start(self.big, False, False, 0)
        box.pack_start(self.sub, False, False, 0)
        self.cal = Gtk.Calendar()
        box.pack_start(self.cal, False, False, 0)
        self.add(box)
        self._shown = 0

    def toggle(self):
        if self.get_visible():
            self.hide_overlay()
            return
        now = datetime.now()
        self.big.set_markup(f'<span size="xx-large" weight="light">{hm(now, self.shell.conf)}</span>  '
                            f'<span weight="bold">{now.strftime("%A")}</span>')
        wt = self.shell.weather
        extra = f'   ·   {wt.icon} {wt.temp}  {wt.desc}' if wt and wt.temp else ''
        self.sub.set_text(now.strftime('%d %B %Y') + extra)
        self.cal.select_month(now.month - 1, now.year)
        self.cal.select_day(now.day)
        self.show_all()
        geo, wa = primary_geometry()
        w, h = self.get_size()
        self.move(geo.x + geo.width - w - 10, geo.y + self.H_BAR + 6)
        self.show_overlay()
