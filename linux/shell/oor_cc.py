# Out of Reach — © 2026 Syed Mohsin Ali (x-frisky). MIT licence, see LICENSE.
"""Control Center (macOS 26/27 style). Click a module to open its page:
Wi-Fi (networks, join, disconnect), Bluetooth (devices, connect, scan), Display (real backlight,
Night Shift), Sound (volume, output + input device). Toggle circles switch things on/off."""
import time
from oor_common import *
from oor_overlays import Overlay, label
import oor_net as net

CSS = b"""
.cc-root { background: transparent; }
.cc-page { background-color: rgba(34,27,29,0.97); border-radius: 22px; border: 1px solid rgba(255,255,255,0.20); padding: 12px; }
.cc-row { background: transparent; border: none; box-shadow: none; padding: 4px 6px; border-radius: 10px; color: #fff; }
.cc-row:hover { background-color: rgba(255,255,255,0.10); }
.cc-row label { color: #fff; }
.cc-row .sub, .cc-page .sub { color: rgba(255,255,255,0.55); font-size: 10px; }
.cc-title { font-weight: bold; font-size: 14px; color: #fff; }
.cc-back { background: rgba(255,255,255,0.12); border: none; box-shadow: none; border-radius: 999px; min-width: 26px; min-height: 26px; padding: 0; color: #fff; }
.cc-back:hover { background: rgba(255,255,255,0.22); }
.cc-page switch { background-color: rgba(255,255,255,0.22); border: none; border-radius: 999px; }
.cc-page switch:checked { background-color: #ff1f35; }
.cc-page switch slider { background: #fff; border-radius: 999px; border: none; box-shadow: 0 1px 2px rgba(0,0,0,0.4); min-width: 20px; min-height: 20px; }
.cc-page list, .cc-page row { background: transparent; }
.cc-page row { border-radius: 10px; padding: 3px 4px; }
.cc-page row:hover { background-color: rgba(255,255,255,0.10); }
.cc-dot { background-color: rgba(255,255,255,0.16); border-radius: 999px; min-width: 26px; min-height: 26px; }
.cc-dot.on { background-color: #ff1f35; }
.cc-link { background: transparent; border: none; box-shadow: none; color: rgba(255,255,255,0.85); padding: 6px 4px; }
.cc-link:hover { color: #fff; background-color: rgba(255,255,255,0.08); border-radius: 8px; }
.cc-sep { background-color: rgba(255,255,255,0.12); min-height: 1px; margin: 4px 0; }
"""


def icon(name, size=Gtk.IconSize.BUTTON):
    return Gtk.Image.new_from_icon_name(name, size)


class ControlCenter(Overlay):
    W = 320

    def __init__(self, shell):
        super().__init__(shell, 'Control Center')
        p = Gtk.CssProvider()
        p.load_from_data(CSS)
        Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), p, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION + 2)
        self.night = False
        self._updating = False
        self.stack = Gtk.Stack()
        self.stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        self.stack.set_transition_duration(140)
        self.stack.set_vhomogeneous(False)
        self.stack.set_hhomogeneous(True)
        self.stack.set_interpolate_size(True)
        self.stack.add_named(self._main_page(), 'main')
        self.stack.add_named(self._wifi_page(), 'wifi')
        self.stack.add_named(self._bt_page(), 'bt')
        self.stack.add_named(self._display_page(), 'display')
        self.stack.add_named(self._sound_page(), 'sound')
        self.stack.connect('notify::visible-child-name', lambda *_: GLib.idle_add(self._fit))
        self.add(self.stack)
        self._bright_pending = None
        self._bright_busy = False

    # ------------------------------------------------------------ building blocks
    def _tile(self):
        b = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        b.get_style_context().add_class('oor-tile')
        return b

    def _toggle_row(self, parent, icon_name, title, on_toggle, on_open=None):
        """Circle = on/off. Text (and chevron) = open the module's page."""
        h = Gtk.Box(spacing=10)
        t = Gtk.ToggleButton()
        t.set_image(icon(icon_name))
        t.get_style_context().add_class('oor-round')
        t.set_valign(Gtk.Align.CENTER)
        t.connect('toggled', lambda b: None if self._updating else on_toggle(b.get_active()))
        h.pack_start(t, False, False, 0)
        btn = Gtk.Button()
        btn.get_style_context().add_class('cc-row')
        v = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        v.pack_start(label(title, 'head'), False, False, 0)
        sub = label('', 'sub')
        v.pack_start(sub, False, False, 0)
        inner = Gtk.Box(spacing=4)
        inner.pack_start(v, True, True, 0)
        if on_open:
            inner.pack_end(label('›', 'sub'), False, False, 0)
            btn.connect('clicked', lambda *_: on_open())
        else:
            btn.connect('clicked', lambda *_: t.set_active(not t.get_active()))
        btn.add(inner)
        h.pack_start(btn, True, True, 0)
        parent.pack_start(h, False, False, 0)
        return t, sub

    def _page(self, title, switch_cb=None):
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        page.get_style_context().add_class('cc-page')
        page.set_size_request(self.W, -1)
        head = Gtk.Box(spacing=8)
        back = Gtk.Button(label='‹')
        back.get_style_context().add_class('cc-back')
        back.connect('clicked', lambda *_: self.go('main'))
        head.pack_start(back, False, False, 0)
        t = label(title, 'cc-title')
        head.pack_start(t, True, True, 0)
        sw = None
        if switch_cb:
            sw = Gtk.Switch()
            sw.set_valign(Gtk.Align.CENTER)
            sw.connect('state-set', lambda s, st: (None if self._updating else switch_cb(st), False)[1])
            head.pack_end(sw, False, False, 0)
        page.pack_start(head, False, False, 0)
        return page, sw

    def _sep(self, box):
        s = Gtk.Box()
        s.get_style_context().add_class('cc-sep')
        box.pack_start(s, False, False, 0)

    def _link(self, box, text, cb):
        b = Gtk.Button(label=text)
        b.get_style_context().add_class('cc-link')
        b.get_child().set_xalign(0)
        b.connect('clicked', lambda *_: (self.hide_overlay(), GLib.timeout_add(200, lambda: (cb(), False)[1])))
        box.pack_start(b, False, False, 0)

    def _list(self, box, height=230):
        sc = Gtk.ScrolledWindow()
        sc.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        sc.set_max_content_height(height)
        sc.set_propagate_natural_height(True)
        lb = Gtk.ListBox()
        lb.set_selection_mode(Gtk.SelectionMode.NONE)
        lb.set_activate_on_single_click(True)
        sc.add(lb)
        box.pack_start(sc, False, False, 0)
        return lb

    def _clear(self, lb):
        for c in lb.get_children():
            lb.remove(c)

    def _list_row(self, lb, icon_name, title, sub='', on=False, cb=None, right=''):
        row = Gtk.ListBoxRow()
        h = Gtk.Box(spacing=10)
        dot = Gtk.Box()
        dot.get_style_context().add_class('cc-dot')
        if on:
            dot.get_style_context().add_class('on')
        dot.set_size_request(26, 26)
        dot.set_valign(Gtk.Align.CENTER)
        dot.set_halign(Gtk.Align.START)
        img = icon(icon_name, Gtk.IconSize.MENU)
        img.set_size_request(26, 26)
        dot.pack_start(img, False, False, 0)
        h.pack_start(dot, False, False, 0)
        v = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        v.set_valign(Gtk.Align.CENTER)
        v.pack_start(label(title), False, False, 0)
        if sub:
            v.pack_start(label(sub, 'sub'), False, False, 0)
        h.pack_start(v, True, True, 0)
        if right:
            h.pack_end(label(right, 'sub'), False, False, 0)
        row.add(h)
        row.cb = cb
        lb.add(row)
        if not getattr(lb, '_wired', False):
            lb.connect('row-activated', lambda _l, r: r.cb and r.cb())
            lb._wired = True
        return row

    # ------------------------------------------------------------ main page
    def _main_page(self):
        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        root.get_style_context().add_class('oor-cc')
        root.set_size_request(self.W, -1)
        grid = Gtk.Grid(column_spacing=10, row_spacing=10, column_homogeneous=True)
        conn = self._tile()
        self.wifi_btn, self.wifi_sub = self._toggle_row(conn, 'network-wireless-symbolic', 'Wi-Fi', self._wifi_toggle, lambda: self.go('wifi'))
        self.bt_btn, self.bt_sub = self._toggle_row(conn, 'bluetooth-active-symbolic', 'Bluetooth', self._bt_toggle, lambda: self.go('bt'))
        grid.attach(conn, 0, 0, 1, 2)
        f = self._tile()
        self.dnd_btn, self.dnd_sub = self._toggle_row(f, 'notifications-disabled-symbolic', 'Focus', self._dnd_toggle)
        grid.attach(f, 1, 0, 1, 1)
        k = self._tile()
        self.awake_btn, self.awake_sub = self._toggle_row(k, 'weather-clear-symbolic', 'Keep Awake', self._awake_toggle)
        grid.attach(k, 1, 1, 1, 1)
        root.pack_start(grid, False, False, 0)
        self.bright = self._slider_tile(root, 'Display', 'display-brightness-symbolic', self._bright_set, lambda: self.go('display'))
        self.vol = self._slider_tile(root, 'Sound', 'audio-volume-high-symbolic', self._vol_set, lambda: self.go('sound'))
        # quick controls (macOS 26/27 lets you add these to Control Center)
        q = self._tile()
        g = Gtk.Grid(column_spacing=6, row_spacing=8, column_homogeneous=True)
        self.quick = {}
        items = [('airplane', 'airplane-mode-symbolic', 'Airplane', True, self._airplane),
                 ('mic', 'microphone-sensitivity-muted-symbolic', 'Mic Off', True, self._mic),
                 ('night', 'weather-clear-night-symbolic', 'Night Shift', True, self._night_toggle),
                 ('timer', 'alarm-symbolic', 'Timer', False, lambda: self._island_tab('timer')),
                 ('mission', 'view-grid-symbolic', 'Mission', False, lambda: (self.hide_overlay(), GLib.timeout_add(250, lambda: (self.shell.toggle('mission'), False)[1]))),
                 ('calc', 'accessories-calculator-symbolic', 'Calculator', False, lambda: (self.hide_overlay(), spawn(['gnome-calculator']) if shutil.which('gnome-calculator') else self.shell.toggle('spotlight')))]
        for i, (key, ic, name, toggle, cb) in enumerate(items):
            v = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
            b = Gtk.ToggleButton() if toggle else Gtk.Button()
            b.set_image(icon(ic))
            b.get_style_context().add_class('oor-round')
            b.set_halign(Gtk.Align.CENTER)
            if toggle:
                b.connect('toggled', lambda bb, c=cb: None if self._updating else c(bb.get_active()))
            else:
                b.connect('clicked', lambda bb, c=cb: c())
            v.pack_start(b, False, False, 0)
            l = label(name, 'sub', xalign=0.5)
            v.pack_start(l, False, False, 0)
            g.attach(v, i % 3, i // 3, 1, 1)
            self.quick[key] = b
        q.pack_start(g, False, False, 0)
        root.pack_start(q, False, False, 0)
        # now playing
        np = self._tile()
        nh = Gtk.Box(spacing=10)
        self.np_art = Gtk.Image()
        nh.pack_start(self.np_art, False, False, 0)
        nvb = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.np_title = label('Not Playing', 'head')
        self.np_artist = label('', 'sub')
        nvb.pack_start(self.np_title, False, False, 0)
        nvb.pack_start(self.np_artist, False, False, 0)
        nvb.set_valign(Gtk.Align.CENTER)
        nh.pack_start(nvb, True, True, 0)
        for ic, cmd in (('media-skip-backward-symbolic', 'Previous'), ('media-playback-start-symbolic', 'PlayPause'),
                        ('media-skip-forward-symbolic', 'Next')):
            b = Gtk.Button.new_from_icon_name(ic, Gtk.IconSize.BUTTON)
            b.get_style_context().add_class('oor-round')
            b.set_valign(Gtk.Align.CENTER)
            b.connect('clicked', lambda _b, c=cmd: (self.shell.media.cmd(c), GLib.timeout_add(400, lambda: (self.refresh(), False)[1])))
            nh.pack_start(b, False, False, 0)
            if cmd == 'PlayPause':
                self.np_play = b
        np.pack_start(nh, False, False, 0)
        root.pack_start(np, False, False, 0)
        act = self._tile()
        ah = Gtk.Box(spacing=8, homogeneous=True)
        for ic, tip, cmd in (('applets-screenshooter-symbolic', 'Screenshot', ['xfce4-screenshooter', '-r']),
                             ('system-lock-screen-symbolic', 'Lock Screen', ['xflock4']),
                             ('preferences-system-symbolic', 'System Settings', ['xfce4-settings-manager']),
                             ('system-shutdown-symbolic', 'Power', ['xfce4-session-logout'])):
            b = Gtk.Button.new_from_icon_name(ic, Gtk.IconSize.LARGE_TOOLBAR)
            b.set_tooltip_text(tip)
            b.get_style_context().add_class('oor-flat')
            b.connect('clicked', lambda _b, c=cmd: (self.hide_overlay(), GLib.timeout_add(300, lambda: (spawn(c), False)[1])))
            ah.pack_start(b, True, True, 0)
        act.pack_start(ah, False, False, 0)
        self.batt = label('', 'sub', xalign=0.5)
        act.pack_start(self.batt, False, False, 0)
        root.pack_start(act, False, False, 0)
        return root

    def _slider_tile(self, root, name, icon_name, cb, open_cb):
        t = self._tile()
        hb = Gtk.Button()
        hb.get_style_context().add_class('cc-row')
        hh = Gtk.Box()
        hh.pack_start(label(name, 'head'), True, True, 0)
        hh.pack_end(label('›', 'sub'), False, False, 0)
        hb.add(hh)
        hb.connect('clicked', lambda *_: open_cb())
        t.pack_start(hb, False, False, 0)
        h = Gtk.Box(spacing=8)
        h.pack_start(icon(icon_name, Gtk.IconSize.MENU), False, False, 0)
        sc = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 100, 1)
        sc.set_draw_value(False)
        sc.connect('value-changed', lambda s: None if self._updating else cb(s.get_value() / 100))
        h.pack_start(sc, True, True, 0)
        t.pack_start(h, False, False, 0)
        root.pack_start(t, False, False, 0)
        return sc

    # ------------------------------------------------------------ pages
    def _wifi_page(self):
        page, self.wifi_switch = self._page('Wi-Fi', self._wifi_toggle)
        self.wifi_status = label('', 'sub')
        page.pack_start(self.wifi_status, False, False, 0)
        self.wifi_list = self._list(page)
        self._sep(page)
        self._link(page, 'Disconnect', lambda: net.bg(net.wifi_disconnect))
        self._link(page, 'Other Network…', lambda: spawn(['nm-connection-editor', '--create', '--type=802-11-wireless']))
        self._link(page, 'Wi-Fi Settings…', lambda: spawn(['nm-connection-editor']))
        return page

    def _bt_page(self):
        page, self.bt_switch = self._page('Bluetooth', self._bt_toggle)
        self.bt_status = label('', 'sub')
        page.pack_start(self.bt_status, False, False, 0)
        self.bt_list = self._list(page)
        self._sep(page)
        sb = Gtk.Button(label='Scan for Devices')
        sb.get_style_context().add_class('cc-link')
        sb.get_child().set_xalign(0)
        sb.connect('clicked', lambda *_: self._bt_scan())
        page.pack_start(sb, False, False, 0)
        self._link(page, 'Bluetooth Settings…', lambda: spawn(['blueman-manager']))
        return page

    def _display_page(self):
        page, _ = self._page('Display')
        h = Gtk.Box(spacing=8)
        h.pack_start(icon('display-brightness-symbolic', Gtk.IconSize.MENU), False, False, 0)
        self.bright2 = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 100, 1)
        self.bright2.set_draw_value(False)
        self.bright2.connect('value-changed', lambda s: None if self._updating else self._bright_set(s.get_value() / 100))
        h.pack_start(self.bright2, True, True, 0)
        t = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        t.get_style_context().add_class('oor-tile')
        t.pack_start(h, False, False, 0)
        page.pack_start(t, False, False, 0)
        self.night_list = self._list(page, 120)
        self._sep(page)
        self._link(page, 'Displays Settings…', lambda: spawn(['xfce4-display-settings']))
        return page

    def _sound_page(self):
        page, _ = self._page('Sound')
        h = Gtk.Box(spacing=8)
        h.pack_start(icon('audio-volume-high-symbolic', Gtk.IconSize.MENU), False, False, 0)
        self.vol2 = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 100, 1)
        self.vol2.set_draw_value(False)
        self.vol2.connect('value-changed', lambda s: None if self._updating else self._vol_set(s.get_value() / 100))
        h.pack_start(self.vol2, True, True, 0)
        t = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        t.get_style_context().add_class('oor-tile')
        t.pack_start(h, False, False, 0)
        page.pack_start(t, False, False, 0)
        page.pack_start(label('Output', 'sub'), False, False, 0)
        self.out_list = self._list(page, 140)
        page.pack_start(label('Input', 'sub'), False, False, 0)
        self.in_list = self._list(page, 110)
        self._sep(page)
        self._link(page, 'Sound Settings…', lambda: spawn(['pavucontrol']) if shutil.which('pavucontrol') else spawn(['xfce4-settings-manager']))
        return page

    def go(self, name):
        self.stack.set_visible_child_name(name)
        getattr(self, '_fill_' + name, lambda: None)()

    def _fit(self):
        child = self.stack.get_visible_child()
        if child:
            self.set_size_request(self.W, -1)
            _, nat = child.get_preferred_height_for_width(self.W)
            self.stack.set_size_request(self.W, nat)
            self.resize(self.W, nat)
        GLib.timeout_add(60, self._place)
        return False

    def _place(self):
        geo, wa = primary_geometry()
        w, h = self.get_size()
        self.move(geo.x + geo.width - w - 8, geo.y + int(28 * self.shell.scale) + 6)
        return False

    # ------------------------------------------------------------ fill pages
    def _fill_wifi(self, rescan=False):
        self.wifi_status.set_text('Searching for networks…')
        net.bg(lambda: (net.wifi_enabled(), net.wifi_networks(rescan)), done=self._show_wifi)

    def _show_wifi(self, res):
        on, nets = res
        self._updating = True
        self.wifi_switch.set_active(on)
        self._updating = False
        self._clear(self.wifi_list)
        if not on:
            self.wifi_status.set_text('Wi-Fi is off')
        else:
            cur = [n for n in nets if n[0]]
            self.wifi_status.set_text(f'Connected to {cur[0][1]}' if cur else 'Not connected')
            known = [n for n in nets if n[4] and not n[0]]
            other = [n for n in nets if not n[4] and not n[0]]
            for n in cur:
                self._list_row(self.wifi_list, 'network-wireless-signal-excellent-symbolic', n[1], 'Connected', True,
                               None, ('🔒 ' if n[3] else '') + self._bars(n[2]))
            for n in known + other:
                sub = ('Known network' if n[4] else ('Secured' if n[3] else 'Open'))
                self._list_row(self.wifi_list, 'network-wireless-symbolic', n[1], sub, False,
                               (lambda n=n: (self.wifi_status.set_text(f'Joining {n[1]}…'),
                                             net.join_wifi(n[1], n[3], n[4], after=lambda: (self._fill_wifi(), self.shell.bar and self.shell.bar._wifi_poll())))),
                               ('🔒 ' if n[3] else '') + self._bars(n[2]))
        self.wifi_list.show_all()
        self._fit()

    def _bars(self, sig):
        return '▂▄▆█'[:max(1, min(4, (sig + 24) // 25))]

    def _fill_bt(self):
        self.bt_status.set_text('Loading devices…')
        net.bg(lambda: (net.bt_powered(), net.bt_devices()), done=self._show_bt)

    def _show_bt(self, res):
        on, devs = res
        self._updating = True
        self.bt_switch.set_active(on)
        self._updating = False
        self._clear(self.bt_list)
        if not on:
            self.bt_status.set_text('Bluetooth is off')
        else:
            self.bt_status.set_text('Devices' if devs else 'No devices yet — click Scan for Devices')
            for mac, name, conn, paired, ic in devs:
                sub = 'Connected' if conn else ('Not connected' if paired else 'New device · click to pair')
                self._list_row(self.bt_list, ic + '-symbolic' if Gtk.IconTheme.get_default().has_icon(ic + '-symbolic') else 'bluetooth-symbolic',
                               name, sub, conn,
                               (lambda m=mac, c=conn, p=paired, nm=name: (self.bt_status.set_text(('Disconnecting ' if c else 'Connecting ') + nm + '…'),
                                                                          net.bg(net.bt_toggle_device, m, c, p, done=lambda _: self._fill_bt()))))
        self.bt_list.show_all()
        self._fit()

    def _bt_scan(self):
        self.bt_status.set_text('Scanning for 8 seconds…')
        net.bg(net.bt_scan, 8, done=lambda _: self._fill_bt())

    def _fill_display(self):
        self._updating = True
        self.bright2.set_value((self.shell.brightness.level or 1) * 100)
        self._updating = False
        self._clear(self.night_list)
        self._list_row(self.night_list, 'weather-clear-night-symbolic', 'Night Shift', 'On' if self.night else 'Warmer colours at night', self.night,
                       lambda: (self._night_toggle(not self.night), self._fill_display()))
        self.night_list.show_all()
        self._fit()

    def _fill_sound(self):
        self._updating = True
        self.vol2.set_value(0 if self.shell.volume.muted else self.shell.volume.level * 100)
        self._updating = False
        net.bg(lambda: (net.sinks('sinks'), net.sinks('sources')), done=self._show_sound)

    def _show_sound(self, res):
        outs, ins = res
        for lb, items, kind, ic in ((self.out_list, outs, 'sinks', 'audio-speakers-symbolic'), (self.in_list, ins, 'sources', 'audio-input-microphone-symbolic')):
            self._clear(lb)
            for name, desc, default in items:
                self._list_row(lb, ic, desc, '', default, (lambda n=name, k=kind: net.bg(net.set_default, k, n, done=lambda _: self._fill_sound())))
            lb.show_all()
        self._fit()

    # ------------------------------------------------------------ main state
    def refresh(self):
        self._updating = True
        sh = self.shell
        self.vol.set_value(0 if sh.volume.muted else sh.volume.level * 100)
        self.bright.set_value((sh.brightness.level or 1) * 100)
        b = sh.battery
        self.batt.set_text(f'Battery {round(b.level * 100)}%{" · charging" if b.charging else ""}' if b.level is not None else '')
        m = sh.media
        self.np_title.set_text(m.title if m.active else 'Not Playing')
        self.np_artist.set_text(m.artist if m.active else '')
        pb = m.art.scale_simple(44, 44, GdkPixbuf.InterpType.BILINEAR) if m.art else load_icon('audio-x-generic', 44)
        self.np_art.set_from_pixbuf(pb)
        self.np_play.set_image(icon('media-playback-pause-symbolic' if m.status == 'Playing' else 'media-playback-start-symbolic'))
        dnd = run(['xfconf-query', '-c', 'xfce4-notifyd', '-p', '/do-not-disturb']).strip() == 'true'
        self.dnd_btn.set_active(dnd)
        self.dnd_sub.set_text('On' if dnd else 'Off')
        awake = run(['xfconf-query', '-c', 'xfce4-power-manager', '-p', '/xfce4-power-manager/presentation-mode']).strip() == 'true'
        self.awake_btn.set_active(awake)
        self.awake_sub.set_text('On' if awake else 'Off')
        self.quick['mic'].set_active('yes' in run(['pactl', 'get-source-mute', '@DEFAULT_SOURCE@']))
        self.quick['night'].set_active(self.night)
        self._updating = False
        net.bg(lambda: (net.wifi_enabled(), net.bt_powered(), self._ssid()), done=self._apply_net)

    def _ssid(self):
        for line in run(['nmcli', '-t', '-f', 'NAME,TYPE', 'connection', 'show', '--active']).splitlines():
            if ':802-11-wireless' in line:
                return line.rsplit(':', 1)[0]
        return ''

    def _apply_net(self, res):
        wifi, bt, ssid = res
        self._updating = True
        self.wifi_btn.set_active(wifi)
        self.wifi_sub.set_text(ssid if wifi and ssid else ('On' if wifi else 'Off'))
        self.bt_btn.set_active(bt)
        self.bt_sub.set_text('On' if bt else 'Off')
        bt_blocked = 'Soft blocked: yes' in run(['rfkill', 'list', 'bluetooth'])
        self.quick['airplane'].set_active((not wifi) and (bt_blocked or not bt))
        self._updating = False

    def _wifi_toggle(self, on):
        net.bg(net.wifi_set, on, done=lambda _: (self.refresh(), self.stack.get_visible_child_name() == 'wifi' and self._fill_wifi(),
                                                  self.shell.bar and self.shell.bar._wifi_poll()))

    def _bt_toggle(self, on):
        net.bg(net.bt_set, on, done=lambda _: (self.refresh(), self.stack.get_visible_child_name() == 'bt' and self._fill_bt()))

    def _dnd_toggle(self, on):
        v = 'true' if on else 'false'
        if subprocess.call(['xfconf-query', '-c', 'xfce4-notifyd', '-p', '/do-not-disturb', '-s', v], stderr=subprocess.DEVNULL) != 0:
            spawn(['xfconf-query', '-c', 'xfce4-notifyd', '-p', '/do-not-disturb', '-n', '-t', 'bool', '-s', v])
        self.dnd_sub.set_text('On' if on else 'Off')

    def _awake_toggle(self, on):
        v = 'true' if on else 'false'
        p = '/xfce4-power-manager/presentation-mode'
        if subprocess.call(['xfconf-query', '-c', 'xfce4-power-manager', '-p', p, '-s', v], stderr=subprocess.DEVNULL) != 0:
            spawn(['xfconf-query', '-c', 'xfce4-power-manager', '-p', p, '-n', '-t', 'bool', '-s', v])
        self.awake_sub.set_text('On' if on else 'Off')

    def _island_tab(self, tab):
        self.hide_overlay()
        isl = self.shell.island
        if isl:
            isl.tab = tab
            isl.opened = True
            isl.hover = False
            isl._retarget()

    def _airplane(self, on):
        if on:
            self._airplane_prev = (net.wifi_enabled(), net.bt_powered())
            net.bg(lambda: (run(['nmcli', 'radio', 'all', 'off'], timeout=8), run(['rfkill', 'block', 'bluetooth'])),
                   done=lambda _: self.refresh())
        else:
            wifi, bt = getattr(self, '_airplane_prev', (True, False))
            net.bg(lambda: (run(['rfkill', 'unblock', 'all']), run(['nmcli', 'radio', 'wifi', 'on' if wifi else 'off'], timeout=8),
                            bt and net.bt_set(True)), done=lambda _: self.refresh())

    def _mic(self, muted):
        spawn(['pactl', 'set-source-mute', '@DEFAULT_SOURCE@', '1' if muted else '0'])

    def _night_toggle(self, on):
        self.night = on
        for line in run(['xrandr', '--current']).splitlines():
            if ' connected' in line:
                spawn(['xrandr', '--output', line.split()[0], '--gamma', '1.0:0.80:0.62' if on else '1.0:1.0:1.0'])

    def touched(self):
        return time.monotonic() - getattr(self, '_touch', 0) < 2.0

    def _vol_set(self, f):
        self._touch = time.monotonic()
        self.shell.volume.set(f)
        if self.shell.volume.muted and f > 0:
            self.shell.volume.toggle_mute()

    def _bright_set(self, f):
        self._touch = time.monotonic()
        self.shell.brightness.set(f)
        # keep both brightness sliders in step without fighting the one being dragged
        self._updating = True
        for sc in (self.bright, self.bright2):
            if abs(sc.get_value() - f * 100) > 0.6:
                sc.set_value(f * 100)
        self._updating = False

    def show_overlay(self):
        self.stack.set_visible_child_name('main')
        self.refresh()
        self.show_all()
        self._place()
        super().show_overlay()
        self._fit()
