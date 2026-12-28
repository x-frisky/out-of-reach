# Out of Reach — © 2026 Syed Mohsin Ali (x-frisky). MIT licence, see LICENSE.
"""Tray host for the menu bar: StatusNotifierItem (KDE/AppIndicator, Electron apps) + XApp status icons
(Linux Mint apps like Update Manager, nm-applet). Lets tray icons live in our menu bar once the
Xfce panel is gone."""
import os, time
from oor_common import *

WATCHER_XML = """
<node><interface name="org.kde.StatusNotifierWatcher">
  <method name="RegisterStatusNotifierItem"><arg type="s" direction="in"/></method>
  <method name="RegisterStatusNotifierHost"><arg type="s" direction="in"/></method>
  <property name="RegisteredStatusNotifierItems" type="as" access="read"/>
  <property name="IsStatusNotifierHostRegistered" type="b" access="read"/>
  <property name="ProtocolVersion" type="i" access="read"/>
  <signal name="StatusNotifierItemRegistered"><arg type="s"/></signal>
  <signal name="StatusNotifierItemUnregistered"><arg type="s"/></signal>
  <signal name="StatusNotifierHostRegistered"/>
</interface></node>"""


class TrayItem:
    def __init__(self, kind, bus, path):
        self.kind, self.bus, self.path = kind, bus, path
        self.key = f'{kind}:{bus}{path}'
        self.name = ''
        self.icon_name = ''
        self.pixbuf = None
        self.tooltip = ''
        self.label = ''
        self.visible = True
        self.menu_path = None
        self.item_is_menu = False
        self.theme_path = ''


def pixmap_to_pixbuf(pixmaps, size=18):
    try:
        best = None
        for w, h, data in pixmaps:
            if w <= 0 or h <= 0:
                continue
            if best is None or abs(w - size * 2) < abs(best[0] - size * 2):
                best = (w, h, bytes(data))
        if not best:
            return None
        w, h, d = best
        out = bytearray(len(d))
        out[0::4], out[1::4], out[2::4], out[3::4] = d[1::4], d[2::4], d[3::4], d[0::4]   # ARGB -> RGBA
        pb = GdkPixbuf.Pixbuf.new_from_bytes(GLib.Bytes.new(bytes(out)), GdkPixbuf.Colorspace.RGB, True, 8, w, h, w * 4)
        return pb.scale_simple(size, size, GdkPixbuf.InterpType.BILINEAR)
    except Exception:
        return None


class Tray:
    def __init__(self, on_change, hidden=()):
        self.on_change = on_change
        self.hidden = [h.lower() for h in hidden]
        self.items = {}
        self.bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        self._sni_registered = []
        # 1. StatusNotifierWatcher (we become it if nobody else is)
        self._node = Gio.DBusNodeInfo.new_for_xml(WATCHER_XML)
        Gio.bus_own_name_on_connection(self.bus, 'org.kde.StatusNotifierWatcher',
                                       Gio.BusNameOwnerFlags.ALLOW_REPLACEMENT | Gio.BusNameOwnerFlags.REPLACE,
                                       self._watcher_acquired, self._watcher_lost)
        # 2. XApp status icon monitor: tells Mint apps "someone is showing icons"
        Gio.bus_own_name_on_connection(self.bus, 'org.x.StatusIconMonitor.oor_shell_0', Gio.BusNameOwnerFlags.NONE, None, None)
        self.bus.signal_subscribe('org.freedesktop.DBus', 'org.freedesktop.DBus', 'NameOwnerChanged',
                                  '/org/freedesktop/DBus', None, Gio.DBusSignalFlags.NONE, self._owner_changed)
        self.bus.signal_subscribe(None, 'org.freedesktop.DBus.Properties', 'PropertiesChanged', None, 'org.x.StatusIcon',
                                  Gio.DBusSignalFlags.NONE, self._xapp_props)
        for sig in ('NewIcon', 'NewToolTip', 'NewStatus', 'NewTitle', 'NewAttentionIcon'):
            self.bus.signal_subscribe(None, 'org.kde.StatusNotifierItem', sig, None, None,
                                      Gio.DBusSignalFlags.NONE, self._sni_signal)
        GLib.timeout_add(600, self._scan_xapp)
        GLib.timeout_add_seconds(5, self._scan_xapp_periodic)

    # ---------------------------------------------------------------- watcher
    def _watcher_acquired(self, conn, name):
        self._reg_id = conn.register_object('/StatusNotifierWatcher', self._node.interfaces[0],
                                            self._watcher_call, self._watcher_get, None)
        conn.emit_signal(None, '/StatusNotifierWatcher', 'org.kde.StatusNotifierWatcher', 'StatusNotifierHostRegistered', None)

    def _watcher_lost(self, conn, name):
        # someone else (the Xfce panel) is the watcher: just read its items
        try:
            r = self.bus.call_sync('org.kde.StatusNotifierWatcher', '/StatusNotifierWatcher', 'org.freedesktop.DBus.Properties',
                                   'Get', GLib.Variant('(ss)', ('org.kde.StatusNotifierWatcher', 'RegisteredStatusNotifierItems')),
                                   None, Gio.DBusCallFlags.NONE, 800, None)
            for s in r.unpack()[0]:
                bus, _, path = s.partition('/')
                self._add_sni(bus, '/' + path if path else '/StatusNotifierItem')
        except Exception:
            pass

    def _watcher_call(self, conn, sender, path, iface, method, params, inv):
        if method == 'RegisterStatusNotifierItem':
            svc = params.unpack()[0]
            if svc.startswith('/'):
                bus, p = sender, svc
            else:
                bus, p = svc, '/StatusNotifierItem'
            full = bus + p
            if full not in self._sni_registered:
                self._sni_registered.append(full)
            self._add_sni(bus, p)
            conn.emit_signal(None, '/StatusNotifierWatcher', 'org.kde.StatusNotifierWatcher',
                             'StatusNotifierItemRegistered', GLib.Variant('(s)', (full,)))
        inv.return_value(None)

    def _watcher_get(self, conn, sender, path, iface, prop):
        if prop == 'RegisteredStatusNotifierItems':
            return GLib.Variant('as', self._sni_registered)
        if prop == 'IsStatusNotifierHostRegistered':
            return GLib.Variant('b', True)
        return GLib.Variant('i', 0)

    def _owner_changed(self, conn, sender, path, iface, sig, params):
        name, old, new = params.unpack()
        if not new:
            gone = [k for k, it in self.items.items() if it.bus == name or (name.startswith('org.x.StatusIcon') and it.bus == name)]
            for k in gone:
                del self.items[k]
            self._sni_registered = [s for s in self._sni_registered if not s.startswith(name + '/')]
            if gone:
                self.on_change()
        elif name.startswith('org.x.StatusIcon.'):
            GLib.timeout_add(400, lambda: (self._load_xapp(name), False)[1])

    # ---------------------------------------------------------------- SNI items
    def _add_sni(self, bus, path):
        it = TrayItem('sni', bus, path)
        self.items[it.key] = it
        self._refresh_sni(it)

    def _sni_signal(self, conn, sender, path, iface, sig, params):
        for it in self.items.values():
            if it.kind == 'sni' and it.path == path:
                self._refresh_sni(it)

    def _refresh_sni(self, it):
        def done(conn, res):
            try:
                props = conn.call_finish(res).unpack()[0]
            except Exception:
                return
            it.name = props.get('Id', '') or props.get('Title', '')
            it.tooltip = props.get('Title', '')
            tt = props.get('ToolTip')
            if tt and len(tt) >= 3 and tt[2]:
                it.tooltip = tt[2]
            it.icon_name = props.get('IconName', '')
            it.theme_path = props.get('IconThemePath', '') or ''
            it.pixbuf = None if it.icon_name else pixmap_to_pixbuf(props.get('IconPixmap', []) or [])
            it.menu_path = props.get('Menu')
            it.item_is_menu = bool(props.get('ItemIsMenu', False))
            it.visible = props.get('Status', 'Active') != 'Passive'
            self.on_change()
        self.bus.call(it.bus, it.path, 'org.freedesktop.DBus.Properties', 'GetAll',
                      GLib.Variant('(s)', ('org.kde.StatusNotifierItem',)), None, Gio.DBusCallFlags.NONE, 1500, None, done)

    # ---------------------------------------------------------------- XApp items
    def _scan_xapp(self):
        try:
            r = self.bus.call_sync('org.freedesktop.DBus', '/org/freedesktop/DBus', 'org.freedesktop.DBus', 'ListNames',
                                   None, None, Gio.DBusCallFlags.NONE, 800, None)
            for n in r.unpack()[0]:
                if n.startswith('org.x.StatusIcon.'):
                    self._load_xapp(n)
        except Exception:
            pass
        return False

    def _scan_xapp_periodic(self):
        self._scan_xapp()
        return True

    def _load_xapp(self, name):
        try:
            r = self.bus.call_sync(name, '/org/x/StatusIcon', 'org.freedesktop.DBus.ObjectManager', 'GetManagedObjects',
                                   None, None, Gio.DBusCallFlags.NONE, 800, None)
        except Exception:
            return
        for path, ifaces in r.unpack()[0].items():
            props = ifaces.get('org.x.StatusIcon')
            if props is None:
                continue
            key = f'xapp:{name}{path}'
            it = self.items.get(key) or TrayItem('xapp', name, path)
            self._apply_xapp(it, props)
            self.items[key] = it
        self.on_change()

    def _apply_xapp(self, it, props):
        it.name = props.get('Name', it.name)
        it.icon_name = props.get('IconName', it.icon_name)
        it.tooltip = props.get('TooltipText', it.tooltip)
        it.label = props.get('Label', it.label)
        it.visible = props.get('Visible', it.visible)
        it.pixbuf = None

    def _xapp_props(self, conn, sender, path, iface, sig, params):
        _, changed, _ = params.unpack()
        for it in self.items.values():
            if it.kind == 'xapp' and it.path == path and (it.bus == sender or True):
                if it.bus == sender or self._owner_of(it.bus) == sender:
                    self._apply_xapp(it, changed)
                    self.on_change()

    def _owner_of(self, name):
        try:
            return self.bus.call_sync('org.freedesktop.DBus', '/org/freedesktop/DBus', 'org.freedesktop.DBus', 'GetNameOwner',
                                      GLib.Variant('(s)', (name,)), None, Gio.DBusCallFlags.NONE, 300, None).unpack()[0]
        except Exception:
            return None

    # ---------------------------------------------------------------- public
    def visible_items(self):
        out = []
        for it in self.items.values():
            if not it.visible:
                continue
            ident = (it.name + ' ' + it.bus + ' ' + it.icon_name).lower()
            if any(h in ident for h in self.hidden):
                continue
            out.append(it)
        out.sort(key=lambda i: i.key)
        return out

    def icon(self, it, size):
        if it.pixbuf:
            return it.pixbuf
        name = it.icon_name
        if name and os.path.isabs(name) and os.path.exists(name):
            try:
                it.pixbuf = GdkPixbuf.Pixbuf.new_from_file_at_size(name, size, size)
                return it.pixbuf
            except Exception:
                pass
        if it.theme_path and name:
            for ext in ('.png', '.svg'):
                p = os.path.join(it.theme_path, name + ext)
                if os.path.exists(p):
                    try:
                        it.pixbuf = GdkPixbuf.Pixbuf.new_from_file_at_size(p, size, size)
                        return it.pixbuf
                    except Exception:
                        pass
        it.pixbuf = load_icon(name or 'image-missing', size)
        return it.pixbuf

    def click(self, it, button, x, y, widget_for_menu=None, event=None):
        t = Gtk.get_current_event_time()
        if it.kind == 'xapp':
            for m in ('ButtonPress', 'ButtonRelease'):
                self.bus.call(it.bus, it.path, 'org.x.StatusIcon', m,
                              GLib.Variant('(iiuui)', (int(x), int(y), button, t, 2)), None, Gio.DBusCallFlags.NONE, 1000, None, None)
            return
        if button == 1 and not it.item_is_menu:
            self.bus.call(it.bus, it.path, 'org.kde.StatusNotifierItem', 'Activate', GLib.Variant('(ii)', (int(x), int(y))),
                          None, Gio.DBusCallFlags.NONE, 1000, None, None)
            return
        if it.menu_path:
            menu = self.dbus_menu(it.bus, it.menu_path)
            if menu:
                menu.popup_at_pointer(event)
                self._menu_ref = menu
        else:
            self.bus.call(it.bus, it.path, 'org.kde.StatusNotifierItem', 'ContextMenu', GLib.Variant('(ii)', (int(x), int(y))),
                          None, Gio.DBusCallFlags.NONE, 1000, None, None)

    def dbus_menu(self, bus, path):
        try:
            self.bus.call_sync(bus, path, 'com.canonical.dbusmenu', 'AboutToShow', GLib.Variant('(i)', (0,)),
                               None, Gio.DBusCallFlags.NONE, 500, None)
        except Exception:
            pass
        try:
            r = self.bus.call_sync(bus, path, 'com.canonical.dbusmenu', 'GetLayout', GLib.Variant('(iias)', (0, -1, [])),
                                   None, Gio.DBusCallFlags.NONE, 1500, None)
        except Exception:
            return None
        _, layout = r.unpack()

        def build(node):
            m = Gtk.Menu()
            for child in node[2]:
                cid, props, kids = child
                if not props.get('visible', True):
                    continue
                if props.get('type') == 'separator':
                    m.append(Gtk.SeparatorMenuItem())
                    continue
                lbl = (props.get('label') or '').replace('_', '')
                if props.get('toggle-type') in ('checkmark', 'radio'):
                    mi = Gtk.CheckMenuItem(label=lbl)
                    mi.set_active(props.get('toggle-state', 0) == 1)
                else:
                    mi = Gtk.MenuItem(label=lbl)
                mi.set_sensitive(props.get('enabled', True))
                if kids:
                    mi.set_submenu(build(child))
                else:
                    mi.connect('activate', lambda _m, i=cid: self.bus.call(
                        bus, path, 'com.canonical.dbusmenu', 'Event',
                        GLib.Variant('(isvu)', (i, 'clicked', GLib.Variant('i', 0), Gtk.get_current_event_time())),
                        None, Gio.DBusCallFlags.NONE, 1000, None, None))
                m.append(mi)
            m.show_all()
            return m
        return build(layout)
