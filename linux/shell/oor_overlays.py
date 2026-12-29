# Out of Reach — © 2026 Syed Mohsin Ali (x-frisky). MIT licence, see LICENSE.
"""Spotlight search, Launchpad and Control Center."""
import ast, operator, os, threading, time
from oor_common import *

CSS = b"""
.oor-root { background: transparent; }
.oor-spot { background-color: rgba(40,32,34,0.96); border-radius: 22px; border: 1px solid rgba(255,255,255,0.22); padding: 10px; box-shadow: inset 0 1px rgba(255,255,255,0.12); }
.oor-spot entry { background: transparent; background-image: none; border: none; border-bottom: none; box-shadow: none; outline: none; color: #fff2f2; font-size: 21px; font-family: 'Ubuntu Sans'; padding: 6px 4px; caret-color: #ff1f35; }
.oor-spot entry image { color: #ff6b78; }
.oor-spot list, .oor-spot row { background: transparent; }
.oor-spot row { border-radius: 10px; padding: 5px 8px; color: #ffeef0; }
.oor-spot row:selected { background-color: #ff1f35; }
.oor-spot row:selected label { color: #fff; }
.oor-spot .sub { color: rgba(255,210,214,0.6); font-size: 11px; }
.oor-spot row:selected .sub { color: rgba(255,255,255,0.85); }
.oor-spot .title { font-size: 14px; }
.oor-spot .head { color: rgba(255,140,150,0.8); font-size: 10px; font-weight: bold; letter-spacing: 2px; padding: 6px 10px 2px 10px; }
.oor-spot separator { background-color: rgba(255,90,100,0.25); margin: 2px 6px; }

.oor-lp { background: transparent; }
.oor-lp entry { background-color: rgba(255,255,255,0.12); border: 1px solid rgba(255,255,255,0.18); border-radius: 10px; color: #fff; min-width: 260px; padding: 4px 10px; box-shadow: none; }
.oor-lp undershoot, .oor-lp overshoot, .oor-spot undershoot, .oor-spot overshoot { background: none; border: none; box-shadow: none; }
.oor-lp flowbox, .oor-lp flowboxchild, .oor-lp scrolledwindow, .oor-lp viewport { background: transparent; }
.oor-lp flowboxchild { border-radius: 18px; padding: 6px; }
.oor-lp flowboxchild:hover, .oor-lp flowboxchild:selected { background-color: rgba(255,255,255,0.12); }
.oor-lp button { background: transparent; border: none; box-shadow: none; }
.oor-lp label { color: #ffffff; text-shadow: 0 1px 3px rgba(0,0,0,0.6); font-size: 12px; }

.oor-cc { background: transparent; }
.oor-tile { background-color: rgba(36,28,30,0.985); border-radius: 18px; border: 1px solid rgba(255,255,255,0.20); padding: 10px; box-shadow: inset 0 1px rgba(255,255,255,0.10); }
.oor-tile calendar { background: transparent; color: #fff; border: none; }
.oor-tile calendar:selected { background-color: #ff1f35; border-radius: 50%; color: #fff; }
.oor-tile calendar.header, .oor-tile calendar.button { color: #fff; background: transparent; border: none; }
menu, .menu, .context-menu, .oor-menu { background-color: rgba(36,28,30,0.94); border-radius: 11px; border: 1px solid rgba(255,255,255,0.16); padding: 5px; }
menu menuitem, .oor-menu menuitem { padding: 4px 10px; border-radius: 6px; color: #f6eeee; min-height: 18px; }
menu menuitem:hover, .oor-menu menuitem:hover { background-color: #ff1f35; color: #fff; }
menu menuitem:hover label, .oor-menu menuitem:hover label { color: #fff; }
menu menuitem:disabled label { color: rgba(255,255,255,0.35); }
menu separator { background-color: rgba(255,255,255,0.12); margin: 4px 8px; min-height: 1px; }
menu .dim-label { color: rgba(255,255,255,0.45); }
.oor-tile label { color: #ffeef0; }
.oor-tile .sub { color: rgba(255,210,214,0.6); font-size: 10px; }
.oor-tile .head { font-weight: bold; font-size: 12px; }
.oor-round { background-color: rgba(255,255,255,0.16); border-radius: 999px; min-width: 32px; min-height: 32px; padding: 0; border: none; box-shadow: none; color: #fff; }
.oor-round:checked { background-color: #ff1f35; }
.oor-round image { color: #fff; }
.oor-tile button.oor-flat { background-color: rgba(255,255,255,0.08); border-radius: 12px; border: none; box-shadow: none; color: #fff; padding: 8px; }
.oor-tile button.oor-flat:hover { background-color: rgba(255,31,53,0.85); }
.oor-tile scale trough { background-color: rgba(255,255,255,0.14); min-height: 22px; border-radius: 11px; border: none; }
.oor-tile scale highlight { background-color: #ffffff; border-radius: 11px; min-height: 22px; }
.oor-tile scale slider { min-width: 22px; min-height: 22px; background: #ffffff; border-radius: 11px; box-shadow: 0 1px 3px rgba(0,0,0,0.5); border: none; margin: 0; }
"""


def install_css():
    p = Gtk.CssProvider()
    p.load_from_data(CSS)
    Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), p, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION + 1)


def label(txt, cls=None, xalign=0, ellipsize=True, maxw=None):
    l = Gtk.Label(label=txt, xalign=xalign)
    if ellipsize:
        l.set_ellipsize(Pango.EllipsizeMode.END)
    if maxw:
        l.set_max_width_chars(maxw)
    if cls:
        l.get_style_context().add_class(cls)
    return l


class Overlay(Gtk.Window):
    """Undecorated popup that takes focus and closes when it loses it."""

    def __init__(self, shell, title, fullscreen=False):
        super().__init__(type=Gtk.WindowType.TOPLEVEL)
        self.shell = shell
        self.set_title(title)
        self.set_decorated(False)
        self.set_skip_taskbar_hint(True)
        self.set_skip_pager_hint(True)
        self.set_keep_above(True)
        self.set_type_hint(Gdk.WindowTypeHint.DIALOG if not fullscreen else Gdk.WindowTypeHint.NORMAL)
        make_rgba(self)
        self.connect('draw', self._bg)
        self.connect('key-press-event', self._key)
        self.connect('focus-out-event', lambda *_: GLib.timeout_add(120, self._maybe_hide))
        self.connect('delete-event', lambda *_: (self.hide_overlay(), True)[1])
        self.connect('button-press-event', self._outside_click)
        self.add_events(Gdk.EventMask.BUTTON_PRESS_MASK)
        self._shown_at = 0
        self._grabbed = False
        self._fullscreen = fullscreen

    # click anywhere else = close (popover behaviour)
    def _grab(self):
        if self._fullscreen or not self.get_visible():
            return False
        w = self.get_window()
        if not w:
            return False
        seat = Gdk.Display.get_default().get_default_seat()
        st = seat.grab(w, Gdk.SeatCapabilities.ALL_POINTING, True, None, None, None, None)
        self._grabbed = st == Gdk.GrabStatus.SUCCESS
        return False

    def _ungrab(self):
        if self._grabbed:
            Gdk.Display.get_default().get_default_seat().ungrab()
            self._grabbed = False

    def _outside_click(self, _w, ev):
        x, y = self.get_position()
        w, h = self.get_size()
        if not (x <= ev.x_root < x + w and y <= ev.y_root < y + h):
            self.hide_overlay()
            return True
        return False

    def _bg(self, _w, cr):
        clear(cr)
        return False

    def _key(self, _w, ev):
        if ev.keyval == Gdk.KEY_Escape:
            self.hide_overlay()
            return True
        return False

    def _maybe_hide(self):
        if self.get_visible() and not self.is_active() and time.monotonic() - self._shown_at > 0.4:
            self.hide_overlay()
        return False

    def show_overlay(self):
        self._shown_at = time.monotonic()
        self.show_all()
        self.present_with_time(Gtk.get_current_event_time() or GLib.get_monotonic_time() // 1000)
        w = self.get_window()
        if w:
            w.focus(Gdk.CURRENT_TIME)
        GLib.timeout_add(120, self._grab)

    def hide_overlay(self):
        self._ungrab()
        self.hide()

    def toggle(self):
        if self.get_visible():
            self.hide_overlay()
        else:
            self.show_overlay()


# ------------------------------------------------------------------ Spotlight
_ops = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
        ast.Pow: operator.pow, ast.Mod: operator.mod, ast.FloorDiv: operator.floordiv, ast.USub: operator.neg,
        ast.UAdd: operator.pos}


def safe_calc(expr):
    expr = expr.replace('×', '*').replace('÷', '/').replace('^', '**').replace(',', '')
    if not expr or not any(c.isdigit() for c in expr) or not all(c in '0123456789.+-*/()% eE' for c in expr):
        return None
    if not any(op in expr for op in '+-*/%'):
        return None

    def ev(n):
        if isinstance(n, ast.Expression):
            return ev(n.body)
        if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)):
            return n.value
        if isinstance(n, ast.BinOp) and type(n.op) in _ops:
            l, r = ev(n.left), ev(n.right)
            if isinstance(n.op, ast.Pow) and abs(r) > 64:
                raise ValueError
            return _ops[type(n.op)](l, r)
        if isinstance(n, ast.UnaryOp) and type(n.op) in _ops:
            return _ops[type(n.op)](ev(n.operand))
        raise ValueError
    try:
        v = ev(ast.parse(expr, mode='eval'))
        if isinstance(v, float):
            v = round(v, 10)
            if v.is_integer():
                v = int(v)
        return v
    except Exception:
        return None


class FileIndex:
    SKIP = {'node_modules', '__pycache__', 'site-packages', '.git', 'venv', '.venv', 'snap', '.cache'}

    def __init__(self):
        self.files = []
        self._building = False
        GLib.timeout_add_seconds(25, lambda: (self.refresh(), False)[1])   # index files once login has settled
        GLib.timeout_add_seconds(600, self.refresh)

    def refresh(self):
        if not self._building:
            self._building = True
            threading.Thread(target=self._build, daemon=True).start()
        return True

    def _build(self):
        out = []
        base_depth = HOME.rstrip('/').count('/')
        try:
            for root, dirs, files in os.walk(HOME):
                depth = root.count('/') - base_depth
                dirs[:] = [d for d in dirs if not d.startswith('.') and d not in self.SKIP] if depth < 5 else []
                for n in dirs:
                    out.append((n.lower(), os.path.join(root, n), True))
                for n in files:
                    if not n.startswith('.'):
                        out.append((n.lower(), os.path.join(root, n), False))
                if len(out) > 80000:
                    break
        except Exception:
            pass
        self.files = out
        self._building = False

    def search(self, q, limit=5):
        q = q.lower()
        hits = []
        for name, path, isdir in self.files:
            if q in name:
                score = (0 if name.startswith(q) else 1, len(name))
                hits.append((score, path, isdir))
                if len(hits) > 400:
                    break
        hits.sort()
        return [(p, d) for _, p, d in hits[:limit]]


ACTIONS = [
    ('Lock Screen', 'system-lock-screen', ['xflock4'], 'lock'),
    ('Log Out / Restart / Shut Down…', 'system-shutdown', ['xfce4-session-logout'], 'logout restart shutdown power off reboot'),
    ('Take Screenshot', 'applets-screenshooter', ['xfce4-screenshooter'], 'screenshot capture'),
    ('Control Center', 'preferences-system', None, 'control center wifi bluetooth volume brightness'),
    ('Launchpad', 'view-app-grid', None, 'launchpad apps'),
    ('Empty Trash…', 'user-trash', None, 'empty trash'),
]


class Spotlight(Overlay):
    def __init__(self, shell):
        super().__init__(shell, 'Spotlight')
        self.files = FileIndex()
        geo, _ = primary_geometry()
        W = self.W = min(680, geo.width - 80)
        self.set_default_size(W, -1)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        box.set_size_request(W, -1)
        box.get_style_context().add_class('oor-spot')
        self.entry = Gtk.SearchEntry()
        self.entry.set_placeholder_text('Spotlight Search')
        self.entry.connect('changed', self._changed)
        self.entry.connect('activate', lambda *_: self._run(self.list.get_selected_row()))
        box.pack_start(self.entry, False, False, 0)
        self.sep = Gtk.Separator()
        box.pack_start(self.sep, False, False, 0)
        self.scroll = Gtk.ScrolledWindow()
        self.scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.scroll.set_max_content_height(440)
        self.scroll.set_propagate_natural_height(True)
        self.list = Gtk.ListBox()
        self.list.set_selection_mode(Gtk.SelectionMode.BROWSE)
        self.list.connect('row-activated', lambda _l, r: self._run(r))
        self.list.set_header_func(self._header)
        self.scroll.add(self.list)
        box.pack_start(self.scroll, False, False, 0)
        self.add(box)
        self.apps = []
        self._reload_apps()
        Gio.AppInfoMonitor.get().connect('changed', lambda *_: self._reload_apps())

    def _reload_apps(self):
        self.apps = [a for a in Gio.AppInfo.get_all() if a.should_show()]

    def _recenter(self):
        geo, _ = primary_geometry()
        self.move(geo.x + (geo.width - self.W) // 2, geo.y + int(geo.height * 0.2))

    def show_overlay(self, query=''):
        self.entry.set_text(query)
        self._changed(self.entry)
        self._recenter()
        super().show_overlay()
        self.entry.grab_focus()
        self.entry.set_position(-1)

    def toggle(self, query=''):
        if self.get_visible() and not query:
            self.hide_overlay()
        else:
            self.show_overlay(query)

    def _key(self, _w, ev):
        if ev.keyval in (Gdk.KEY_Down, Gdk.KEY_Up):
            rows = self.list.get_children()
            if rows:
                cur = self.list.get_selected_row()
                i = rows.index(cur) if cur in rows else -1
                i = max(0, min(len(rows) - 1, i + (1 if ev.keyval == Gdk.KEY_Down else -1)))
                self.list.select_row(rows[i])
                rows[i].grab_focus(); self.entry.grab_focus_without_selecting()
            return True
        return super()._key(_w, ev)

    def _header(self, row, before):
        if before is None or before.cat != row.cat:
            l = label(row.cat.upper(), 'head')
            row.set_header(l)
        else:
            row.set_header(None)

    def _row(self, cat, title, sub, icon, action):
        row = Gtk.ListBoxRow()
        row.cat, row.action = cat, action
        h = Gtk.Box(spacing=12)
        img = Gtk.Image()
        pb = load_icon(icon, 32)
        if pb:
            img.set_from_pixbuf(pb)
        h.pack_start(img, False, False, 0)
        v = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        v.pack_start(label(title, 'title'), False, False, 0)
        if sub:
            v.pack_start(label(sub, 'sub'), False, False, 0)
        v.set_valign(Gtk.Align.CENTER)
        h.pack_start(v, True, True, 0)
        row.add(h)
        return row

    def _changed(self, entry):
        q = entry.get_text().strip()
        for c in self.list.get_children():
            self.list.remove(c)
        rows = []
        if q:
            v = safe_calc(q)
            if v is not None:
                rows.append(self._row('Calculator', f'= {v}', 'Enter copies the result', 'accessories-calculator',
                                      ('copy', str(v))))
            ql = q.lower()
            scored = []
            for a in self.apps:
                name = (a.get_display_name() or '').lower()
                extra = ' '.join(filter(None, [a.get_description() or '', getattr(a, 'get_generic_name', lambda: '')() or '',
                                               ' '.join(a.get_keywords() or []) if hasattr(a, 'get_keywords') else '']))
                if name.startswith(ql):
                    s = 0
                elif any(w.startswith(ql) for w in name.split()):
                    s = 1
                elif ql in name:
                    s = 2
                elif ql in extra.lower():
                    s = 3
                else:
                    continue
                scored.append((s, len(name), a))
            scored.sort(key=lambda t: (t[0], t[1]))
            for _, _, a in scored[:7]:
                rows.append(self._row('Applications', a.get_display_name(), a.get_description() or '', a.get_icon(), ('app', a)))
            for title, icon, cmd, kw in ACTIONS:
                if ql in title.lower() or any(k.startswith(ql) for k in kw.split()):
                    rows.append(self._row('Actions', title, '', icon, ('action', title, cmd)))
            if len(ql) >= 2:
                for path, isdir in self.files.search(ql):
                    gicon = Gio.ThemedIcon.new('folder' if isdir else 'text-x-generic')
                    try:
                        gicon = Gio.File.new_for_path(path).query_info('standard::icon', 0, None).get_icon()
                    except Exception:
                        pass
                    rows.append(self._row('Files', os.path.basename(path), path.replace(HOME, '~', 1), gicon, ('file', path)))
            rows.append(self._row('Web', f'Search the web for “{q}”', 'DuckDuckGo', 'web-browser', ('web', q)))
        for r in rows:
            self.list.add(r)
        self.list.show_all()
        has = bool(rows)
        self.sep.set_visible(has)
        self.scroll.set_visible(has)
        if rows:
            self.list.select_row(rows[0])
        cats = len({r.cat for r in rows})
        self.scroll.set_min_content_height(min(440, len(rows) * 50 + cats * 26))
        self.resize(self.W, 1)

    def _run(self, row):
        if not row:
            return
        act = row.action
        kind = act[0]
        if kind == 'app':
            ctx = Gdk.Display.get_default().get_app_launch_context()
            try:
                act[1].launch([], ctx)
            except Exception:
                pass
        elif kind == 'copy':
            Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).set_text(act[1], -1)
        elif kind == 'file':
            spawn(['xdg-open', act[1]])
        elif kind == 'web':
            from urllib.parse import quote
            spawn(['xdg-open', 'https://duckduckgo.com/?q=' + quote(act[1])])
        elif kind == 'action':
            title, cmd = act[1], act[2]
            if cmd:
                spawn(cmd)
            elif title == 'Control Center':
                GLib.timeout_add(150, lambda: (self.shell.toggle('control'), False)[1])
            elif title == 'Launchpad':
                GLib.timeout_add(150, lambda: (self.shell.toggle('launchpad'), False)[1])
            elif title.startswith('Empty Trash') and getattr(self.shell, 'dock', None):
                GLib.timeout_add(150, lambda: (self.shell.dock._empty_trash(), False)[1])
        self.hide_overlay()


# ------------------------------------------------------------------ Launchpad
class Launchpad(Overlay):
    def __init__(self, shell):
        super().__init__(shell, 'Launchpad', fullscreen=True)
        geo, _ = primary_geometry()
        self.geo = geo
        self.move(geo.x, geo.y)
        self.set_default_size(geo.width, geo.height)
        self.bg = None
        self.fade = Spring(0, 240, 30)
        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18)
        root.get_style_context().add_class('oor-lp')
        root.set_margin_top(int(geo.height * 0.06))
        root.set_margin_bottom(int(geo.height * 0.08))
        self.search = Gtk.SearchEntry()
        self.search.set_placeholder_text('Search')
        self.search.set_halign(Gtk.Align.CENTER)
        self.search.connect('changed', lambda *_: self.flow.invalidate_filter())
        self.search.connect('activate', self._activate_first)
        root.pack_start(self.search, False, False, 0)
        sc = Gtk.ScrolledWindow()
        sc.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.flow = Gtk.FlowBox()
        self.flow.set_valign(Gtk.Align.START)
        self.flow.set_max_children_per_line(7)
        self.flow.set_min_children_per_line(4)
        self.flow.set_selection_mode(Gtk.SelectionMode.NONE)
        self.flow.set_homogeneous(True)
        self.flow.set_row_spacing(14)
        self.flow.set_column_spacing(14)
        self.flow.set_filter_func(self._filter)
        self.flow.connect('child-activated', lambda _f, c: self._launch(c.app))
        pad = max(40, int(geo.width * 0.12))
        self.flow.set_margin_start(pad)
        self.flow.set_margin_end(pad)
        sc.add(self.flow)
        root.pack_start(sc, True, True, 0)
        ev = Gtk.EventBox()
        ev.set_visible_window(False)
        ev.add(root)
        ev.connect('button-press-event', self._bg_click)
        self.add(ev)
        self._built = False
        GLib.timeout_add_seconds(12, lambda: (self._ensure_built(), False)[1])     # off the login critical path
        Gio.AppInfoMonitor.get().connect('changed', lambda *_: self._built and self._populate())
        self.connect('key-press-event', self._typed)

    def _ensure_built(self):
        if not self._built:
            self._built = True
            self._populate()

    def _populate(self):
        for c in self.flow.get_children():
            self.flow.remove(c)
        apps = sorted((a for a in Gio.AppInfo.get_all() if a.should_show()), key=lambda a: (a.get_display_name() or '').lower())
        size = 64 if self.geo.height < 900 else 80
        for a in apps:
            v = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
            img = Gtk.Image()
            pb = load_icon(a.get_icon(), size)
            if pb:
                img.set_from_pixbuf(pb)
            v.pack_start(img, False, False, 0)
            l = label(a.get_display_name(), xalign=0.5, maxw=14)
            v.pack_start(l, False, False, 0)
            child = Gtk.FlowBoxChild()
            child.app = a
            child.add(v)
            child.set_tooltip_text(a.get_description() or a.get_display_name())
            self.flow.add(child)
        self.flow.show_all()

    def _filter(self, child):
        q = self.search.get_text().strip().lower()
        return not q or q in (child.app.get_display_name() or '').lower()

    def _activate_first(self, *_):
        for c in self.flow.get_children():
            if c.get_child_visible() and self._filter(c):
                self._launch(c.app)
                return

    def _typed(self, _w, ev):
        if ev.keyval == Gdk.KEY_Escape:
            self.hide_overlay()
            return True
        if not self.search.has_focus() and ev.string and ev.string.isprintable():
            self.search.grab_focus()
            self.search.set_text(self.search.get_text() + ev.string)
            self.search.set_position(-1)
            return True
        return False

    def _bg_click(self, _w, ev):
        if ev.button == 1:
            self.hide_overlay()
        return False

    def _launch(self, app):
        try:
            app.launch([], Gdk.Display.get_default().get_app_launch_context())
        except Exception:
            pass
        self.hide_overlay()

    def _bg(self, _w, cr):
        clear(cr)
        if self.bg is None:
            p = os.path.join(SHARE, 'wallpaper-blur.jpg')
            try:
                self.bg = GdkPixbuf.Pixbuf.new_from_file_at_scale(p, self.geo.width, self.geo.height, False)
            except Exception:
                self.bg = False
        a = self.fade.v
        if self.bg:
            Gdk.cairo_set_source_pixbuf(cr, self.bg, 0, 0)
            cr.paint_with_alpha(a)
        cr.set_source_rgba(0.03, 0, 0.005, 0.45 * a)
        cr.paint()
        return False

    def show_overlay(self):
        self._ensure_built()
        self.search.set_text('')
        self.set_opacity(0)
        self.fade.snap(0)
        self.fade.set(1)
        super().show_overlay()
        self.search.grab_focus()
        self._last = time.monotonic()
        GLib.timeout_add(16, self._anim)

    def _anim(self):
        now = time.monotonic()
        dt, self._last = min(0.05, now - self._last), now
        more = self.fade.step(dt)
        self.set_opacity(max(0, min(1, self.fade.v)))
        self.queue_draw()
        if not more and self.fade.target == 0:
            Gtk.Window.hide(self)
            return False
        return more

    def hide_overlay(self):
        if not self.get_visible():
            return
        self.fade.set(0)
        self._last = time.monotonic()
        GLib.timeout_add(16, self._anim)


