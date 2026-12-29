# Out of Reach — © 2026 Syed Mohsin Ali (x-frisky). MIT licence, see LICENSE.
"""macOS-style dock: magnification, running dots, bounce on launch, window cycling,
drop files on apps or the Trash, intelligent auto-hide."""
import math, os, time

from oor_common import *

gi.require_version('Wnck', '3.0')
gi.require_version('GdkX11', '3.0')
from gi.repository import Wnck, GdkX11

TRASH_DIR = os.path.join(HOME, '.local', 'share', 'Trash', 'files')


def _keys_for_app(info, weak=False):
    """Names a window class may match. Strong keys: desktop id and StartupWMClass. Weak keys: the
    program name, only for apps without their own window class (so a Chrome web-app shortcut,
    which runs google-chrome, never takes over Chrome's own windows)."""
    keys = set()
    did = (info.get_id() or '').lower()
    if did.endswith('.desktop'):
        did = did[:-8]
    if did:
        keys.add(did)
        keys.add(did.split('.')[-1])
    wm = info.get_string('StartupWMClass') if hasattr(info, 'get_string') else None
    if wm:
        keys.add(wm.lower())
    if not weak:
        return keys
    keys = set()
    ex = info.get_executable() or ''
    if ex and not wm and '--app-id' not in (info.get_commandline() or ''):
        keys.add(os.path.basename(ex).lower())
        keys.add(os.path.basename(ex).lower().replace('-stable', ''))
    return keys


class Item:
    def __init__(self, kind, key, name, icon, info=None):
        self.kind = kind            # app | launchpad | trash | sep
        self.key = key
        self.name = name
        self.icon = icon            # Gio.Icon / name / GdkPixbuf
        self.info = info
        self.windows = []
        self.pinned = False
        self.bounce_until = 0
        self.x = 0                  # drawn centre
        self.size = 0
        self._pb = {}

    def pixbuf(self, size):
        size = int(size)
        if isinstance(self.icon, GdkPixbuf.Pixbuf):
            k = ('pb', size)
            if k not in self._pb:
                self._pb = {k: self.icon.scale_simple(size, size, GdkPixbuf.InterpType.BILINEAR)}
            return self._pb[k]
        # cache icons at a few sizes to keep magnification cheap
        bucket = min((48, 64, 96, 128), key=lambda b: (b < size, abs(b - size)))
        if bucket not in self._pb:
            self._pb[bucket] = load_icon(self.icon, bucket)
        return self._pb[bucket]


def launchpad_icon(size=128):
    surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, size, size)
    cr = cairo.Context(surf)
    rrect(cr, size * 0.06, size * 0.06, size * 0.88, size * 0.88, size * 0.22)
    g = cairo.LinearGradient(0, 0, 0, size)
    g.add_color_stop_rgb(0, 1, 0.36, 0.42)
    g.add_color_stop_rgb(1, 0.62, 0.0, 0.08)
    cr.set_source(g); cr.fill()
    for r in range(3):
        for c in range(3):
            cr.set_source_rgba(1, 1, 1, 0.95)
            rrect(cr, size * (0.24 + c * 0.2), size * (0.24 + r * 0.2), size * 0.13, size * 0.13, size * 0.04)
            cr.fill()
    return Gdk.pixbuf_get_from_surface(surf, 0, 0, size, size)


class Dock(Gtk.Window):
    def __init__(self, shell):
        super().__init__(type=Gtk.WindowType.TOPLEVEL)
        self.shell = shell
        self.conf = shell.conf['dock']
        s = shell.scale
        self.B = self.conf.get('icon_size', 46) * s
        self.M = self.conf.get('magnify', 1.75)
        self.PAD = 6 * s
        self.set_title('outofreach-dock')
        self.set_decorated(False)
        self.set_resizable(False)
        self.set_skip_taskbar_hint(True)
        self.set_skip_pager_hint(True)
        self.set_accept_focus(False)
        self.set_type_hint(Gdk.WindowTypeHint.DOCK)
        self.set_keep_above(True)
        self.stick()
        make_rgba(self)
        geo, _ = primary_geometry()
        self.geo = geo
        self.WW = geo.width
        self.WH = int(self.B * self.M + 64 * s)
        self.set_default_size(self.WW, self.WH)
        self.set_size_request(self.WW, self.WH)
        self.add_events(Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.BUTTON_RELEASE_MASK |
                        Gdk.EventMask.POINTER_MOTION_MASK | Gdk.EventMask.LEAVE_NOTIFY_MASK |
                        Gdk.EventMask.ENTER_NOTIFY_MASK)
        self.connect('draw', self._draw)
        self.connect('motion-notify-event', self._motion)
        self.connect('leave-notify-event', self._leave)
        self.connect('button-press-event', self._press)
        self.connect('realize', lambda *_: self._shape())
        self.drag_dest_set(Gtk.DestDefaults.ALL, [Gtk.TargetEntry.new('text/uri-list', 0, 0)],
                           Gdk.DragAction.COPY | Gdk.DragAction.MOVE)
        self.connect('drag-motion', self._drag_motion)
        self.connect('drag-leave', lambda *_: self._leave(None, None))
        self.connect('drag-data-received', self._drop)

        self.mx = None
        self.hoverness = Spring(0, 220, 26)
        self.hide_off = Spring(0, 200, 24)
        self.hovered = None
        self._anim = None
        self._last = time.monotonic()
        self._pointer_inside = False
        self._index_apps()

        Wnck.set_client_type(Wnck.ClientType.PAGER)
        self.screen = Wnck.Screen.get_default()
        self.screen.force_update()
        for sig in ('window-opened', 'window-closed', 'active-window-changed', 'active-workspace-changed'):
            self.screen.connect(sig, lambda *a: self.rebuild())
        self.screen.connect('window-opened', lambda _s, w: w.connect('state-changed', self._state_changed))
        for w in self.screen.get_windows() or []:
            w.connect('state-changed', self._state_changed)
        self.add_events(Gdk.EventMask.SCROLL_MASK)
        self.connect('scroll-event', self._scroll)
        self.preview = DockPreview(self)
        self.rebuild()
        self.move(geo.x, geo.y + geo.height - self.WH)
        GLib.timeout_add(120, self._watch)
        GLib.timeout_add_seconds(3, self._trash_poll)

    # ------------------------------------------------------------ apps
    def _index_apps(self):
        self.app_index = {}
        apps = [i for i in Gio.AppInfo.get_all() if isinstance(i, Gio.DesktopAppInfo)]
        for info in apps:
            for k in _keys_for_app(info):
                self.app_index.setdefault(k, info)
        for info in apps:
            for k in _keys_for_app(info, weak=True):
                self.app_index.setdefault(k, info)

    def _app_for_window(self, w):
        for k in (w.get_class_group_name(), w.get_class_instance_name()):
            if k:
                k = k.lower()
                for cand in (k, k.replace(' ', '-'), k.split('.')[-1]):
                    if cand in self.app_index:
                        return self.app_index[cand]
        return None

    def rebuild(self):
        # many window events arrive at once (switching, opening, closing): rebuild once, shortly after
        if getattr(self, '_rebuild_src', None):
            return
        self._rebuild_src = GLib.timeout_add(60, self._rebuild_now)

    def _rebuild_now(self):
        self._rebuild_src = None
        try:
            self._do_rebuild()
        except Exception:
            pass
        return False

    def _do_rebuild(self):
        items = []
        pins = self.conf.get('pinned', [])
        by_id = {}
        for i, did in enumerate(pins):
            info = app_info(did)
            if not info:
                continue
            it = Item('app', info.get_id(), info.get_display_name(), info.get_icon(), info)
            it.pinned = True
            items.append(it)
            by_id[info.get_id()] = it
            if i == 0:
                lp = Item('launchpad', 'launchpad', 'Launchpad', launchpad_icon())
                items.append(lp)
        if not any(i.kind == 'launchpad' for i in items):
            items.insert(0, Item('launchpad', 'launchpad', 'Launchpad', launchpad_icon()))
        running = []
        ws = self.screen.get_active_workspace()
        for w in self.screen.get_windows_stacked() or []:
            if w.is_skip_tasklist() or w.get_window_type() not in (Wnck.WindowType.NORMAL, Wnck.WindowType.DIALOG):
                continue
            info = self._app_for_window(w)
            key = info.get_id() if info else 'wm:' + (w.get_class_group_name() or w.get_name())
            it = by_id.get(key)
            if not it:
                if info:
                    it = Item('app', key, info.get_display_name(), info.get_icon(), info)
                else:
                    it = Item('app', key, w.get_class_group_name() or w.get_name(), w.get_icon())
                by_id[key] = it
                running.append(it)
            it.windows.append(WinRef(w))
        # remember apps that were open, show the last 3 (not pinned, not running) like macOS
        recent = self.conf.setdefault('recent', [])
        old_running = {i.key for i in getattr(self, 'items', []) if i.windows and not i.pinned and i.info}
        now_running = {i.key for i in running}
        changed = False
        for k in old_running - now_running:
            if k in recent:
                recent.remove(k)
            recent.insert(0, k)
            changed = True
        del recent[3:]
        if changed:
            save_conf(self.shell.conf)
        rec_items = []
        for k in (recent if self.conf.get('show_recent', False) else []):
            if k in by_id or k in now_running:
                continue
            info = app_info(k)
            if info:
                ri = Item('app', info.get_id(), info.get_display_name(), info.get_icon(), info)
                ri.recent = True
                rec_items.append(ri)
        if running or rec_items:
            items.append(Item('sep', 'sep1', '', None))
            items.extend(running)
            items.extend(rec_items)
        items.append(Item('sep', 'sep2', '', None))
        self.trash = Item('trash', 'trash', 'Trash', self._trash_icon())
        items.append(self.trash)
        # keep bounce state and the already-loaded icons across rebuilds
        old = {i.key: i for i in getattr(self, 'items', [])}
        for it in items:
            if it.key in old:
                if not isinstance(it.icon, GdkPixbuf.Pixbuf) and old[it.key]._pb:
                    it._pb = old[it.key]._pb
                it.bounce_until = old[it.key].bounce_until
                if it.windows:
                    it.bounce_until = 0
        self.items = items
        self.queue_draw()
        self._shape()

    def _state_changed(self, w, changed, new):
        if new & (Wnck.WindowState.DEMANDS_ATTENTION | Wnck.WindowState.URGENT) and w != self.screen.get_active_window():
            for it in self.items:
                if w in it.windows:
                    it.bounce_until = time.monotonic() + 1.8     # an app that needs you bounces, like macOS
                    self._kick()
        self.queue_draw()

    def _scroll(self, _w, ev):
        it = self._item_at(ev.x, ev.y)
        if not it or len(it.windows) < 2:
            return False
        up = ev.direction == Gdk.ScrollDirection.UP or (ev.direction == Gdk.ScrollDirection.SMOOTH and ev.delta_y < 0)
        wins = it.windows
        act = self.screen.get_active_window()
        i = wins.index(act) if act in wins else -1
        self._raise(wins[(i + (-1 if up else 1)) % len(wins)], Gtk.get_current_event_time())
        return True

    def _trash_icon(self):
        try:
            full = bool(os.listdir(TRASH_DIR))
        except Exception:
            full = False
        self._trash_full = full
        return 'user-trash-full' if full else 'user-trash'

    def _trash_poll(self):
        try:
            full = bool(os.listdir(TRASH_DIR))
        except Exception:
            full = False
        if full != getattr(self, '_trash_full', None):
            self.rebuild()
        return True

    # ------------------------------------------------------------ layout
    def _layout(self, advance=False):
        """Returns per-item (centre_x, size) and the background rect, in window coords."""
        B, M, P = self.B, self.M, self.PAD
        base_w = [B * 0.32 if it.kind == 'sep' else B for it in self.items]
        total_base = sum(base_w) + P * (len(self.items) + 1)
        x0 = (self.WW - total_base) / 2
        centres, cx = [], x0 + P
        for bw in base_w:
            centres.append(cx + bw / 2)
            cx += bw + P
        hv = self.hoverness.v
        sizes = []
        for it, c in zip(self.items, centres):
            if it.kind == 'sep' or self.mx is None and hv < 0.01:
                sizes.append(B if it.kind != 'sep' else B * 0.32)
                continue
            mx = self.mx if self.mx is not None else c
            d = abs(mx - c) / (B * 2.4)
            f = (math.cos(min(1, d) * math.pi) + 1) / 2
            sizes.append(B * (1 + (M - 1) * f * hv))
        # ease every icon toward its target size -> buttery magnification
        if not hasattr(self, '_sz'):
            self._sz = {}
        smooth = []
        if advance:
            self._smoothing = False
        for it, sz in zip(self.items, sizes):
            cur = self._sz.get(it.key, sz)
            if advance:
                nxt = cur + (sz - cur) * 0.34
                if abs(nxt - sz) < 0.25:
                    nxt = sz
                else:
                    self._smoothing = True
                self._sz[it.key] = nxt
            else:
                nxt = cur
            smooth.append(nxt)
        sizes = smooth
        widths = [(B * 0.32 if it.kind == 'sep' else sz) for it, sz in zip(self.items, sizes)]
        total = sum(widths) + P * (len(self.items) + 1)
        x = (self.WW - total) / 2 + P
        out = []
        for it, wdt, sz in zip(self.items, widths, sizes):
            it.x = x + wdt / 2
            it.size = sz
            x += wdt + P
            out.append(it)
        bh = B + P * 2
        bg = ((self.WW - total) / 2, self.WH - bh - 6 * self.shell.scale, total, bh)
        return bg

    def _shape(self):
        win = self.get_window()
        if not win or not getattr(self, 'items', None):
            return
        bx, by, bw, bh = self._layout()
        top = by - (self.B * (self.M - 1) * self.hoverness.v) - (40 * self.shell.scale if self.hovered else 0) - 4
        top = max(0, top)
        reg = cairo.Region(cairo.RectangleInt(int(bx - 60), int(top), int(bw + 120), int(self.WH - top)))
        win.shape_combine_region(reg, 0, 0)
        self.input_shape_combine_region(reg)

    # ------------------------------------------------------------ animation
    def _kick(self):
        if not self._anim:
            self._last = time.monotonic()
            self._anim = GLib.timeout_add(16, self._frame)

    def _frame(self):
        now = time.monotonic()
        dt = min(0.05, now - self._last)
        self._last = now
        moving = self.hoverness.step(dt)
        if self.hide_off.step(dt):
            moving = True
        self.move(self.geo.x, int(self.geo.y + self.geo.height - self.WH + self.hide_off.v))
        self._layout(advance=True)
        bouncing = any(it.bounce_until > now for it in self.items) or getattr(self, '_smoothing', False)
        self._shape()
        self.queue_draw()
        if moving or bouncing:
            return True
        self._anim = None
        return False

    # ------------------------------------------------------------ autohide
    def _watch(self):
        mode = self.conf.get('autohide', 'intelligent')
        px, py = pointer()
        now0 = time.monotonic()
        if (px, py) == getattr(self, '_last_ptr', None) and now0 - getattr(self, '_ov_t', 0) < 0.35:
            return True
        self._last_ptr = (px, py)
        at_edge = py >= self.geo.y + self.geo.height - 3 and self.geo.x <= px < self.geo.x + self.geo.width
        bx, by, bw, bh = self._layout()
        dock_rect = (self.geo.x + bx, self.geo.y + self.geo.height - bh - 8, bw, bh + 8)
        inside = dock_rect[0] - 20 <= px <= dock_rect[0] + dock_rect[2] + 20 and py >= dock_rect[1] - self.B * (self.M - 1) - 10
        want_hidden = False
        if mode == 'always':
            want_hidden = True
        elif mode == 'intelligent':
            now0 = time.monotonic()
            if now0 - getattr(self, '_ov_t', 0) > 0.35:
                self._ov_t, self._ov = now0, self._overlapped(dock_rect)
            want_hidden = self._ov
        if at_edge or (inside and self.hide_off.target == 0) or self._pointer_inside:
            want_hidden = False
        target = (bh + 14) if want_hidden else 0
        if self.hide_off.target != target:
            self.hide_off.set(target)
            self._kick()
        return True

    def _overlapped(self, rect):
        rx, ry, rw, rh = rect
        ws = self.screen.get_active_workspace()
        for w in self.screen.get_windows() or []:
            if w.is_minimized() or w.is_skip_tasklist() or w.get_window_type() != Wnck.WindowType.NORMAL:
                continue
            if ws and not w.is_on_workspace(ws):
                continue
            x, y, ww, hh = w.get_geometry()
            if x < rx + rw and x + ww > rx and y < ry + rh and y + hh > ry:
                return True
        return False

    # ------------------------------------------------------------ input
    def _motion(self, _w, ev):
        self._pointer_inside = True
        self.mx = ev.x
        if self.hoverness.target != 1:
            self.hoverness.set(1)
        prev = self.hovered
        self.hovered = self._item_at(ev.x, ev.y)
        self._kick()
        if prev is not self.hovered:
            self._shape()
            self.preview.hover(self.hovered)
        return False

    def _leave(self, _w, ev):
        if ev is not None and ev.detail == Gdk.NotifyType.INFERIOR:
            return
        self._pointer_inside = False
        self.hoverness.set(0)
        self.hovered = None
        self._kick()
        self.preview.hover(None)

    def _item_at(self, x, y):
        for it in self.items:
            if it.kind == 'sep':
                continue
            half = it.size / 2 + self.PAD / 2
            if it.x - half <= x <= it.x + half and y >= self.WH - it.size - self.PAD * 2 - 10:
                return it
        return None

    def _press(self, _w, ev):
        it = self._item_at(ev.x, ev.y)
        ts = Gtk.get_current_event_time()
        if ev.button == 3:
            self._menu(it, ev)
            return True
        if ev.button == 2 and it and it.info:
            self._launch(it)
            return True
        if ev.button != 1 or not it:
            return False
        self.preview.hide_now()
        if ev.state & Gdk.ModifierType.SHIFT_MASK and it.info:
            self._launch(it)              # Shift+click = new window
            return True
        if it.kind == 'launchpad':
            self.shell.toggle('launchpad')
        elif it.kind == 'trash':
            spawn(['xdg-open', 'trash:///']) if not shutil.which('thunar') else spawn(['thunar', 'trash:///'])
        elif it.windows:
            self._activate(it, ts)
        elif it.info:
            self._launch(it)
        return True

    def _activate(self, it, ts):
        active = self.screen.get_active_window()
        wins = [w for w in it.windows]
        if active in wins:
            if len(wins) > 1:
                nxt = wins[(wins.index(active) + 1) % len(wins)]
                self._raise(nxt, ts)
            else:
                active.minimize()
        else:
            self._raise(wins[-1], ts)

    def _raise(self, w, ts):
        ws = w.get_workspace()
        if ws and ws != self.screen.get_active_workspace():
            ws.activate(ts)
        w.activate(ts)

    def _launch(self, it, files=None):
        try:
            ctx = Gdk.Display.get_default().get_app_launch_context()
            ctx.set_timestamp(Gtk.get_current_event_time())
            if files:
                it.info.launch_uris(files, ctx)
            else:
                it.info.launch([], ctx)
            it.bounce_until = time.monotonic() + 1.8
            self._kick()
        except Exception as e:
            spawn(['notify-send', 'Dock', f'Could not open {it.name}: {e}'])

    def _menu(self, it, ev):
        m = Gtk.Menu()

        def add(label, cb, sensitive=True):
            mi = Gtk.MenuItem(label=label)
            mi.set_sensitive(sensitive)
            mi.connect('activate', lambda *_: cb())
            m.append(mi)

        ts = Gtk.get_current_event_time()
        if it and it.kind == 'app':
            for w in it.windows:
                add(('● ' if w == self.screen.get_active_window() else '   ') + (w.get_name() or it.name)[:60],
                    (lambda w=w: self._raise(w, Gtk.get_current_event_time())))
            if it.windows:
                m.append(Gtk.SeparatorMenuItem())
            if it.info:
                add('New Window', lambda: self._launch(it))
            if it.info:
                if it.pinned:
                    add('Remove from Dock', lambda: self._unpin(it))
                    add('Move Left', lambda: self._move(it, -1))
                    add('Move Right', lambda: self._move(it, 1))
                else:
                    add('Keep in Dock', lambda: self._pin(it))
                if getattr(it, 'recent', False):
                    add('Remove from Recents', lambda: self._forget(it))
            if it.windows:
                m.append(Gtk.SeparatorMenuItem())
                add('Quit', lambda: [w.close(Gtk.get_current_event_time()) for w in list(it.windows)])
        elif it and it.kind == 'trash':
            add('Open', lambda: spawn(['thunar', 'trash:///']) if shutil.which('thunar') else spawn(['xdg-open', 'trash:///']))
            add('Empty Trash…', self._empty_trash, getattr(self, '_trash_full', False))
        elif it and it.kind == 'launchpad':
            add('Open Launchpad', lambda: self.shell.toggle('launchpad'))
        m.append(Gtk.SeparatorMenuItem())
        sub = Gtk.Menu()
        for mode, label in (('intelligent', 'Hide when a window touches it'), ('always', 'Always auto-hide'), ('never', 'Never hide')):
            mi = Gtk.CheckMenuItem(label=label)
            mi.set_active(self.conf.get('autohide') == mode)
            mi.connect('activate', lambda _m, md=mode: self._set_conf('autohide', md))
            sub.append(mi)
        rec = Gtk.CheckMenuItem(label='Show recent apps')
        rec.set_active(bool(self.conf.get('show_recent', False)))
        rec.connect('activate', lambda _m: self._set_conf('show_recent', not self.conf.get('show_recent', False)))
        sub.append(rec)
        prev = Gtk.CheckMenuItem(label='Window previews on hover')
        prev.set_active(bool(self.conf.get('previews', True)))
        prev.connect('activate', lambda _m: self._set_conf('previews', not self.conf.get('previews', True)))
        sub.append(prev)
        mag = Gtk.CheckMenuItem(label='Magnification')
        mag.set_active(self.M > 1.01)
        mag.connect('activate', lambda _m: self._set_conf('magnify', 1.0 if self.M > 1.01 else 1.75))
        sub.append(mag)
        top = Gtk.MenuItem(label='Dock Preferences')
        top.set_submenu(sub)
        m.append(top)
        m.show_all()
        m.popup_at_pointer(ev)
        self._menu_ref = m

    def _set_conf(self, k, v):
        self.conf[k] = v
        if k == 'magnify':
            self.M = v
        save_conf(self.shell.conf)
        self.rebuild()

    def _forget(self, it):
        rec = self.conf.setdefault('recent', [])
        if it.key in rec:
            rec.remove(it.key)
            save_conf(self.shell.conf)
            self.rebuild()

    def _pin(self, it):
        pins = self.conf.setdefault('pinned', [])
        if it.info and it.info.get_id() not in pins:
            pins.append(it.info.get_id())
            save_conf(self.shell.conf)
            self.rebuild()

    def _unpin(self, it):
        pins = self.conf.setdefault('pinned', [])
        if it.key in pins:
            pins.remove(it.key)
            save_conf(self.shell.conf)
            self.rebuild()

    def _move(self, it, d):
        pins = self.conf.setdefault('pinned', [])
        if it.key in pins:
            i = pins.index(it.key)
            j = max(0, min(len(pins) - 1, i + d))
            pins[i], pins[j] = pins[j], pins[i]
            save_conf(self.shell.conf)
            self.rebuild()

    def _empty_trash(self):
        dlg = Gtk.MessageDialog(None, 0, Gtk.MessageType.WARNING, Gtk.ButtonsType.OK_CANCEL,
                                'Empty the Trash?')
        dlg.format_secondary_text('Everything in the Trash will be deleted permanently. This cannot be undone.')
        if dlg.run() == Gtk.ResponseType.OK:
            spawn(['gio', 'trash', '--empty'])
            GLib.timeout_add(800, lambda: (self.rebuild(), False)[1])
        dlg.destroy()

    def _drag_motion(self, w, ctx, x, y, t):
        self._pointer_inside = True
        self.mx = x
        self.hoverness.set(1)
        self.hovered = self._item_at(x, y)
        self._kick()
        Gdk.drag_status(ctx, Gdk.DragAction.MOVE if self.hovered and self.hovered.kind == 'trash' else Gdk.DragAction.COPY, t)
        return True

    def _drop(self, w, ctx, x, y, data, info, t):
        it = self._item_at(x, y)
        uris = data.get_uris() or []
        if not it or not uris:
            return
        if it.kind == 'trash':
            for u in uris:
                try:
                    Gio.File.new_for_uri(u).trash(None)
                except Exception:
                    pass
            self.rebuild()
        elif it.info:
            self._launch(it, uris)

    # ------------------------------------------------------------ draw
    def _draw(self, _w, cr):
        clear(cr)
        if not getattr(self, 'items', None):
            return
        bx, by, bw, bh = self._layout()
        s = self.shell.scale
        liquid_glass(cr, bx, by, bw, bh, 20 * s)
        now = time.monotonic()
        base_y = by + bh - self.PAD
        for it in self.items:
            if it.kind == 'sep':
                cr.set_source_rgba(1, 1, 1, 0.35)
                cr.rectangle(it.x - 0.5, by + 10 * s, 1, bh - 20 * s)
                cr.fill()
                continue
            sz = it.size
            lift = 0
            if it.bounce_until > now:
                t = 1.8 - (it.bounce_until - now)
                lift = abs(math.sin(t * math.pi * 1.6)) * self.B * 0.5 * max(0, 1 - t / 1.8)
            pb = it.pixbuf(sz)
            ix, iy = it.x - sz / 2, base_y - sz - lift
            if pb:
                cr.save()
                cr.translate(ix, iy)
                sc = sz / pb.get_width()
                cr.scale(sc, sc)
                Gdk.cairo_set_source_pixbuf(cr, pb, 0, 0)
                cr.get_source().set_filter(cairo.FILTER_GOOD)
                cr.paint()
                cr.restore()
            if it.windows and any(w.needs_attention() for w in it.windows):
                cr.set_source_rgba(*RED, 1)
                cr.arc(ix + sz - 4 * s, iy + 5 * s, 5 * s, 0, 2 * math.pi); cr.fill()
                cr.set_source_rgba(1, 1, 1, 0.9); cr.set_line_width(1.2); cr.arc(ix + sz - 4 * s, iy + 5 * s, 5 * s, 0, 2 * math.pi); cr.stroke()
            if it.windows:
                active = self.screen.get_active_window() in it.windows
                all_min = all(w.is_minimized() for w in it.windows)
                cr.set_source_rgba(1, 1, 1, 0.95 if active else (0.35 if all_min else 0.7))
                cr.arc(it.x, by + bh - 3.2 * s, 2.2 * s, 0, 2 * math.pi)
                cr.fill()
        # tooltip
        it = self.hovered
        if it and self.hoverness.v > 0.6 and not self.preview.get_visible():
            tw, th = text_size(cr, it.name, 9.5 * s, 'Medium')
            pad = 9 * s
            tx = it.x - tw / 2 - pad
            ty = base_y - it.size - th - pad * 2 - 8 * s
            rrect(cr, tx, ty, tw + pad * 2, th + pad, 8 * s); cr.set_source_rgba(0.12, 0.09, 0.1, 0.88); cr.fill()
            rrect(cr, tx + 0.5, ty + 0.5, tw + pad * 2 - 1, th + pad - 1, 8 * s); cr.set_source_rgba(1, 1, 1, 0.22); cr.set_line_width(1); cr.stroke()
            text(cr, it.name, it.x, ty + pad / 2, 9.5 * s, TXT, 'Medium', 1, 'center')



class DockPreview(Gtk.Window):
    """Live thumbnails of an app's windows above its dock icon. Click = switch, x = close."""
    TW, TH = 176, 110

    def __init__(self, dock):
        super().__init__(type=Gtk.WindowType.POPUP)
        self.dock = dock
        make_rgba(self)
        self.add_events(Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.POINTER_MOTION_MASK |
                        Gdk.EventMask.ENTER_NOTIFY_MASK | Gdk.EventMask.LEAVE_NOTIFY_MASK)
        self.connect('draw', self._draw)
        self.connect('button-press-event', self._press)
        self.connect('motion-notify-event', self._motion)
        self.connect('enter-notify-event', lambda *_: setattr(self, '_inside', True))
        self.connect('leave-notify-event', self._leave)
        self.item = None
        self.thumbs = []
        self.mouse = (-1, -1)
        self._inside = False
        self._src = None

    def hover(self, it):
        if self._src:
            GLib.source_remove(self._src)
            self._src = None
        if it is not None and it.kind == 'app' and it.windows and self.dock.conf.get('previews', True):
            self._src = GLib.timeout_add(550, lambda: self._open(it))
        else:
            self._src = GLib.timeout_add(260, self._maybe_close)

    def hide_now(self):
        if self._src:
            GLib.source_remove(self._src)
            self._src = None
        self.hide()

    def _maybe_close(self):
        self._src = None
        if not self._inside:
            self.hide()
        return False

    def _leave(self, _w, ev):
        if ev.detail == Gdk.NotifyType.INFERIOR:
            return
        self._inside = False
        if self.dock.hovered is not self.item:
            GLib.timeout_add(220, self._maybe_close)

    def _capture(self, w):
        disp = Gdk.Display.get_default()
        disp.error_trap_push()                 # the window may close while we grab it: never crash on that
        try:
            fw = GdkX11.X11Window.foreign_new_for_display(disp, w.get_xid())
            pb = Gdk.pixbuf_get_from_window(fw, 0, 0, fw.get_width(), fw.get_height()) if fw else None
            if pb:
                sc = min(self.TW / pb.get_width(), (self.TH - 22) / pb.get_height())
                return pb.scale_simple(max(1, int(pb.get_width() * sc)), max(1, int(pb.get_height() * sc)), GdkPixbuf.InterpType.BILINEAR)
        except Exception:
            pass
        finally:
            disp.error_trap_pop_ignored()
        return None

    def _open(self, it):
        self._src = None
        if self.dock.hovered is not it:
            return False
        self.item = it
        self.thumbs = [(w, None if w.is_minimized() else self._capture(w)) for w in it.windows[:4] if w.live() is not None]
        if not self.thumbs:
            return False
        n = len(self.thumbs)
        W = n * (self.TW + 12) + 12
        H = self.TH + 24
        self.set_size_request(W, H)
        self.resize(W, H)
        geo = self.dock.geo
        x = geo.x + it.x - W / 2
        x = max(geo.x + 6, min(geo.x + geo.width - W - 6, x))
        y = geo.y + geo.height - self.dock.WH + self.dock.hide_off.v + (self.dock.WH - it.size - self.dock.PAD * 2 - 14) - H
        self.move(int(x), int(y))
        self.show_all()
        self.queue_draw()
        return False

    def _cell(self, i):
        return 12 + i * (self.TW + 12), 12

    def _draw(self, _w, cr):
        clear(cr)
        w, h = self.get_size()
        rrect(cr, 0.5, 0.5, w - 1, h - 1, 14)
        cr.set_source_rgba(0.13, 0.10, 0.11, 0.94); cr.fill()
        rrect(cr, 0.5, 0.5, w - 1, h - 1, 14)
        cr.set_source_rgba(1, 1, 1, 0.2); cr.set_line_width(1); cr.stroke()
        for i, (win, pb) in enumerate(self.thumbs):
            cx, cy = self._cell(i)
            hov = cx <= self.mouse[0] <= cx + self.TW and cy <= self.mouse[1] <= cy + self.TH
            if hov:
                rrect(cr, cx - 4, cy - 4, self.TW + 8, self.TH + 8, 10); cr.set_source_rgba(*RED, 0.85); cr.fill()
            if pb:
                px = cx + (self.TW - pb.get_width()) / 2
                Gdk.cairo_set_source_pixbuf(cr, pb, px, cy)
                cr.paint()
            else:
                rrect(cr, cx, cy, self.TW, self.TH - 22, 8); cr.set_source_rgba(1, 1, 1, 0.06); cr.fill()
                text(cr, 'minimised', cx + self.TW / 2, cy + (self.TH - 22) / 2 - 8, 9, TXT_DIM, 'Regular', 1, 'center')
            text(cr, win.get_name() or '', cx + 2, cy + self.TH - 18, 8.5, TXT, 'Medium', 1, width=self.TW - 24)
            if hov:
                bx, by = cx + self.TW - 8, cy + 6
                cr.set_source_rgba(0, 0, 0, 0.75); cr.arc(bx, by, 9, 0, 2 * math.pi); cr.fill()
                glyph(cr, 'x', bx, by, 7, (1, 1, 1), 1)
        return False

    def _motion(self, _w, ev):
        self.mouse = (ev.x, ev.y)
        self._inside = True
        self.queue_draw()

    def _press(self, _w, ev):
        for i, (win, pb) in enumerate(self.thumbs):
            cx, cy = self._cell(i)
            if math.hypot(ev.x - (cx + self.TW - 8), ev.y - (cy + 6)) < 10:
                win.close(Gtk.get_current_event_time())
                self.hide()
                return True
            if cx <= ev.x <= cx + self.TW and cy <= ev.y <= cy + self.TH:
                self.dock._raise(win, Gtk.get_current_event_time())
                self.hide()
                return True
        return False
