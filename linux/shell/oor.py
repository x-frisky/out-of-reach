#!/usr/bin/env python3
# Out of Reach — © 2026 Syed Mohsin Ali (x-frisky). MIT licence, see LICENSE.
"""OUT OF REACH shell — one process for the Dynamic Island, dock, Spotlight, Launchpad,
Control Center, hot corners and desktop widgets.

  oor.py               start (or do nothing if already running)
  oor.py spotlight     toggle Spotlight         (Super+Space)
  oor.py launchpad     toggle Launchpad         (Super+A / F4 / dock)
  oor.py control       toggle Control Center    (menu bar switch icon / Super+C)
  oor.py island [tab]  open/close the island (media | shelf | timer)   (Super+N)
  oor.py reload        restart the shell
  oor.py quit          stop everything
"""
import os, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from oor_common import *

APP_ID = 'io.outofreach.Shell'


class Shell(Gtk.Application):
    def __init__(self):
        super().__init__(application_id=APP_ID, flags=Gio.ApplicationFlags.HANDLES_COMMAND_LINE)
        self.started = False

    # services call this for anything the island should react to
    def event(self, kind):
        if kind == 'mic-event':
            if getattr(self, 'island', None):
                GLib.timeout_add(150, lambda: (self.island._privacy_poll(), False)[1])
            return False
        cc = getattr(self, 'cc', None)
        cc_open = bool(cc and cc.get_visible())
        # changes made from Control Center's own sliders don't need the island HUD (macOS does the same)
        if getattr(self, 'island', None) and not (cc_open and kind in ('volume', 'brightness')):
            self.island.notify(kind)
        if cc_open and kind in ('volume', 'brightness', 'track', 'media', 'art') and not cc.touched():
            cc.refresh()
        return False

    # ---- Super tapped on its own = Launchpad; Super+anything = only that shortcut
    def super_tap(self):
        import ctypes
        if not hasattr(self, '_x11'):
            try:
                x = ctypes.cdll.LoadLibrary('libX11.so.6')
                x.XOpenDisplay.restype = ctypes.c_void_p
                x.XQueryKeymap.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
                x.XKeysymToKeycode.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
                x.XStringToKeysym.restype = ctypes.c_ulong
                d = x.XOpenDisplay(None)
                supers = {x.XKeysymToKeycode(d, x.XStringToKeysym(k)) for k in (b'Super_L', b'Super_R')}
                self._x11 = (x, d, supers)
            except Exception:
                self._x11 = None
        self._super_started = time.monotonic()
        self._super_other = False
        GLib.timeout_add(25, self._super_watch)

    def _super_watch(self):
        if not self._x11:
            self.toggle('launchpad')
            return False
        x, d, supers = self._x11
        buf = ctypes_buf = (__import__('ctypes').create_string_buffer(32))
        x.XQueryKeymap(d, buf)
        down = [i * 8 + b for i, byte in enumerate(buf.raw) for b in range(8) if byte & (1 << b)]
        super_down = any(k in supers for k in down)
        if any(k not in supers for k in down):
            self._super_other = True
        # another shortcut (Super+R, Super+Space…) arrived around the same time, or another key is down
        if self._super_other or getattr(self, '_last_cmd_t', 0) > self._super_started - 1.0:
            return False
        if super_down and time.monotonic() - self._super_started < 3:
            return True                       # still held: wait for release
        if time.monotonic() - self._super_started < 1.5:
            GLib.timeout_add(120, self._super_fire)   # tiny grace period for a late Super+key command
        return False

    def _super_fire(self):
        if getattr(self, '_last_cmd_t', 0) <= self._super_started - 1.0:
            self.toggle('launchpad')
        return False

    def do_command_line(self, cl):
        args = cl.get_arguments()[1:]
        cmd = args[0] if args else 'start'
        if cmd != 'super':
            self._last_cmd_t = time.monotonic()
        if not self.started:
            installed = os.path.exists(os.path.expanduser('~/.config/autostart/outofreach-shell.desktop'))
            if cmd not in ('start', 'reload') and not installed:
                return 0          # uninstalled/restored: a stray shortcut must not bring the shell back
            sess = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'oor-session.sh')
            if not os.environ.get('OOR_SUPERVISED') and installed and os.path.exists(sess):
                spawn(['setsid', '-f', sess])   # always run under the watchdog
                return 0
            self.startup_shell()
        if cmd == 'spotlight' and len(args) > 1:
            self.toggle(cmd, ' '.join(args[1:]))
        elif cmd == 'profile':
            self._profile(float(args[1]) if len(args) > 1 else 10)
        elif cmd == 'super':
            self.super_tap()
        elif cmd == 'remind':
            self.new_reminder() if len(args) < 2 else self._add_reminder(' '.join(args[1:]))
        elif cmd == 'notes':
            self.open_notes()
        elif cmd in ('spotlight', 'launchpad', 'control', 'calendar', 'mission'):
            self.toggle(cmd)
        elif cmd == 'menu' and self.bar:
            if len(args) > 1 and args[1] == 'close':
                if self.bar._menu:
                    self.bar._menu.cancel()
            else:
                self.bar.open_by_name(args[1] if len(args) > 1 else 'logo')
        elif cmd == 'forcequit' and self.bar:
            self.bar.force_quit_dialog()
        elif cmd == 'about' and self.bar:
            self.bar.about_dialog()
        elif cmd == 'media' and len(args) > 1:
            self.media.cmd({'play': 'PlayPause', 'playpause': 'PlayPause', 'next': 'Next', 'prev': 'Previous',
                            'previous': 'Previous', 'stop': 'Stop'}.get(args[1].lower(), 'PlayPause'))
        elif cmd == 'volume' and len(args) > 1:
            a = args[1]
            if a == 'mute':
                self.volume.toggle_mute()
            else:
                self.volume.set(self.volume.level + (0.05 if a == 'up' else -0.05))
            self.event('volume')
        elif cmd == 'island' and self.island:
            self.island.opened = not self.island.opened
            self.island._kbd_open = self.island.opened     # opened from the keyboard: stay until dismissed
            self.island.hover = False
            if len(args) > 1:
                self.island.tab = args[1]
            self.island._retarget()
        elif cmd == 'quit':
            self.quit()
        elif cmd == 'reload':
            self.reload()
        return 0

    def startup_shell(self):
        self.started = True
        self.hold()
        self.conf = load_conf()
        self.scale = resolve_scale(self.conf.get('scale', 'auto'))
        from oor_overlays import install_css, Spotlight, Launchpad
        from oor_cc import ControlCenter
        install_css()
        self.volume = Volume(self.event)
        self.brightness = Brightness(self.event)
        self.battery = Battery(self.event)
        self.media = Media(self.event)
        self.weather = Weather(self.conf['notch'].get('weather_city', ''), self.event) if self.conf['notch'].get('weather', True) else None
        self.island = self.dock = self.bar = None
        mb = self.conf.get('menubar', {})
        if mb.get('enabled', True) and mb.get('hide_linux_panel', True) and shutil.which('xfce4-panel'):
            if run(['pgrep', '-x', 'xfce4-panel']).strip():
                spawn(['timeout', '5', 'xfce4-panel', '--quit'])     # don't wait for it
        if self.conf['notch'].get('enabled', True):
            from oor_notch import Island
            self.island = Island(self)
            self.island.show_all()
        if self.conf['dock'].get('enabled', True):
            from oor_dock import Dock
            self.dock = Dock(self)
            self.dock.show_all()
        if mb.get('enabled', True):
            from oor_menubar import MenuBar, CalendarPopover
            self.bar = MenuBar(self)
            self.bar.show_all()
            self.calendar = CalendarPopover(self)
            if self.island:
                self.island.present()
        import oor_smart as SM
        self.reminders = SM.Reminders(self._reminder_due)
        self.notes_popup = SM.TextPopup(self, 'Quick Notes', True, SM.save_notes)
        self.remind_popup = SM.TextPopup(self, 'New Reminder', False, self._add_reminder, 'What, and when?')
        self.btbatt = SM.BTBattery(self._bt_event)
        import oor_net
        oor_net.TOAST = lambda title, sub='': self.island.show_toast({'kind': 'pomo', 'text': title, 'sub': sub}, 4) if self.island else None
        self.mission = SM.MissionControl(self)
        self.snap = None   # xfwm4 tile_on_move gives live edge snapping
        self.saver = SM.BatterySaver(self)
        self.spotify = SM.SpotifyKeeper(self) if self.conf.get('spotify', {}).get('keep_running', True) else None
        self.spot = Spotlight(self)
        self.lp = Launchpad(self)
        self.cc = ControlCenter(self)
        self._widgets()
        self._corner = None
        GLib.timeout_add(200, self._hot_corners)
        scr = Gdk.Screen.get_default()
        scr.connect('size-changed', lambda *_: self.reload())

    def _widgets(self):
        import oor_widgets as W
        self.sys = W.Sys()
        self.wins = {}
        from oor_spotify import SpotifyWidget
        cls = {'clock': W.Clock, 'calendar': W.Calendar, 'system': W.System, 'music': W.Music, 'spotify': SpotifyWidget}
        for n in self.conf['widgets'].get('enabled', []):
            if n in cls:
                self.wins[n] = cls[n](self)
        geo, wa = primary_geometry()
        s = self.scale
        pad = int(40 * s)
        dock_h = int((self.conf['dock'].get('icon_size', 44) + 30) * s) if self.dock else 0
        for n, w in self.wins.items():
            if n == 'clock':
                w.place(wa.x + pad, wa.y + int(28 * s))
            elif n == 'calendar':
                w.place(wa.x + pad, wa.y + int(28 * s) + int(236 * s))
            elif n == 'system':
                w.place(wa.x + wa.width - w.W - pad, wa.y + wa.height - w.H - pad - dock_h)
            elif n in ('music', 'spotify'):
                sysw = self.wins.get('system')
                above = (sysw.H + int(16 * s)) if sysw else 0
                w.place(wa.x + wa.width - w.W - pad, wa.y + wa.height - w.H - pad - dock_h - above)
            w.show_all()

    # ---- smart features glue
    def _reminder_due(self, r):
        if self.island:
            self.island.show_toast({'kind': 'reminder', 'title': r['title']}, 8)
        if shutil.which('canberra-gtk-play'):
            spawn(['canberra-gtk-play', '-i', 'bell'])

    def _add_reminder(self, text):
        title, when = self.reminders.add(text)
        if self.island:
            self.island.show_toast({'kind': 'pomo', 'text': f'Reminder set: {title}', 'sub': when.strftime('%A ') + hm(when, self.conf)}, 3)

    def new_reminder(self):
        self.remind_popup.open()

    def open_notes(self):
        from oor_smart import load_notes
        self.notes_popup.open(load_notes())

    def _bt_event(self, kind, dev):
        if not self.island:
            return
        if kind == 'bt-update':
            self.island._retarget()
            self.island.queue_draw()
        else:
            self.island.show_toast({'kind': kind, 'dev': dev}, 4)

    def menu(self, win, ev):          # right-click on a desktop widget
        self.context_menu(ev, win)

    def context_menu(self, ev, win=None):
        m = Gtk.Menu()
        items = [('Spotlight Search', lambda: self.toggle('spotlight')),
                 ('Launchpad', lambda: self.toggle('launchpad')),
                 ('Control Center', lambda: self.toggle('control'))]
        if win is not None:
            items.append((f'Hide this widget', win.hide))
        items += [('Edit settings…', lambda: spawn(['xdg-open', CONF])),
                  ('Reload shell', self.reload),
                  ('Quit shell', self.quit)]
        for label, cb in items:
            mi = Gtk.MenuItem(label=label)
            mi.connect('activate', lambda _m, c=cb: c())
            m.append(mi)
        m.show_all()
        m.popup_at_pointer(ev)
        self._menu_ref = m

    def toggle(self, what, query=''):
        overlays = {'spotlight': self.spot, 'launchpad': self.lp, 'control': self.cc, 'mission': self.mission}
        if getattr(self, 'calendar', None):
            overlays['calendar'] = self.calendar
        target = overlays.get(what)
        if target is None:
            return
        for o in overlays.values():
            if o is not target and o.get_visible():
                o.hide_overlay()
        if query:
            target.toggle(query)
        else:
            target.toggle()

    def _hot_corners(self):
        hc = self.conf.get('hot_corners', {})
        if not any(hc.values()):
            return True
        x, y = pointer()
        if (x, y) == getattr(self, '_hc_last', None) and not self._corner:
            return True
        self._hc_last = (x, y)
        geo, _ = primary_geometry()
        c = None
        L, R, T, B = x <= geo.x + 1, x >= geo.x + geo.width - 2, y <= geo.y + 1, y >= geo.y + geo.height - 2
        if T and L: c = 'top-left'
        elif T and R: c = 'top-right'
        elif B and L: c = 'bottom-left'
        elif B and R: c = 'bottom-right'
        now = time.monotonic()
        if c != (self._corner or (None,))[0]:
            self._corner = (c, now, False) if c else None
        elif c and not self._corner[2] and now - self._corner[1] > 0.35:
            self._corner = (c, self._corner[1], True)
            action = hc.get(c)
            if action in ('spotlight', 'launchpad', 'control', 'mission'):
                self.toggle(action)
            elif action == 'desktop':
                spawn(['wmctrl', '-k', 'off' if 'ON' in run(['wmctrl', '-m']) else 'on'])
            elif action == 'lock':
                spawn(['xflock4'])
        return True

    def _profile(self, secs):
        """Sampling profiler (debug): writes the hottest code paths to /tmp/oor-profile.txt"""
        import threading, traceback, collections
        main = threading.main_thread().ident

        def sample():
            c = collections.Counter()
            end = time.time() + secs
            n = 0
            while time.time() < end:
                f = sys._current_frames().get(main)
                if f:
                    st = traceback.extract_stack(f)[-4:]
                    c[' <- '.join(f'{os.path.basename(x.filename)}:{x.name}' for x in reversed(st))] += 1
                n += 1
                time.sleep(0.005)
            with open('/tmp/oor-profile.txt', 'w') as fh:
                fh.write(f'{n} samples\n')
                for k, v in c.most_common(25):
                    fh.write(f'{v * 100 / n:5.1f}%  {k}\n')
        threading.Thread(target=sample, daemon=True).start()
        draws = collections.Counter()
        ids = []
        for w in Gtk.Window.list_toplevels():
            ids.append((w, w.connect('draw', lambda ww, cr: (draws.update([ww.get_title() or type(ww).__name__]), False)[1])))

        def report():
            for w, i in ids:
                try:
                    w.disconnect(i)
                except Exception:
                    pass
            with open('/tmp/oor-draws.txt', 'w') as fh:
                for k, v in draws.most_common():
                    fh.write(f'{v / secs:6.1f}/s  {k}\n')
            return False
        GLib.timeout_add(int(secs * 1000), report)

    def reload(self):
        if os.environ.get('OOR_SUPERVISED'):
            self.exit_code = 75          # the watchdog restarts us straight away
        else:
            sess = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'oor-session.sh')
            spawn(['sh', '-c', 'sleep 1.2; exec setsid -f "$0"', sess] if os.path.exists(sess) else
                  ['sh', '-c', 'sleep 1.2; exec "$0" "$1"', sys.executable, os.path.abspath(__file__)])
        self.quit()


def main():
    # quit/reload with no running instance should be no-ops
    app = Shell()
    GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, 15, app.quit)
    app.exit_code = 0
    app.run(sys.argv)
    sys.exit(getattr(app, 'exit_code', 0))


if __name__ == '__main__':
    main()
