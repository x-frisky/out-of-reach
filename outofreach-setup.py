#!/usr/bin/env python3
"""Out of Reach Setup — one-click install / restore for the macOS-style Linux Mint makeover."""
import os, subprocess, sys, threading

import gi
gi.require_version('Gtk', '3.0')
gi.require_version('GdkPixbuf', '2.0')
from gi.repository import Gtk, GLib, GdkPixbuf, Pango

HERE = os.path.dirname(os.path.abspath(__file__))
HOME = os.path.expanduser('~')
INSTALLED = os.path.join(HOME, '.local', 'share', 'outofreach')

CSS = b"""
window { background-color: #120607; }
.hero-title { font-size: 26px; font-weight: 300; color: #ffffff; }
.hero-sub { color: rgba(255,230,232,0.75); }
.big { font-size: 15px; font-weight: bold; padding: 12px 18px; border-radius: 14px; border: none; box-shadow: none; }
.install { background-image: none; background-color: #ff1f35; color: #fff; }
.install:hover { background-color: #ff4d5e; }
.restore { background-image: none; background-color: rgba(255,255,255,0.10); color: #fff; }
.restore:hover { background-color: rgba(255,255,255,0.18); }
.log { font-family: monospace; font-size: 10px; background-color: #0b0304; color: #f5dfe1; }
.log text { background-color: #0b0304; color: #f5dfe1; }
.status { color: rgba(255,255,255,0.8); }
checkbutton label { color: #fff; }
"""


# what the shell needs, and its package name on each family of distros
NEEDS = [  # (how to check, {package manager: package})
    ("import gi; gi.require_version('Wnck', '3.0')",
     {'apt': 'gir1.2-wnck-3.0', 'dnf': 'libwnck3', 'pacman': 'libwnck3', 'zypper': 'typelib-1_0-Wnck-3_0'}),
    ("import gi; gi.require_version('Gtk', '3.0')",
     {'apt': 'gir1.2-gtk-3.0', 'dnf': 'gtk3', 'pacman': 'gtk3', 'zypper': 'typelib-1_0-Gtk-3_0'}),
    ("import gi", {'apt': 'python3-gi', 'dnf': 'python3-gobject', 'pacman': 'python-gobject', 'zypper': 'python3-gobject'}),
    ('import PIL', {'apt': 'python3-pil', 'dnf': 'python3-pillow', 'pacman': 'python-pillow', 'zypper': 'python3-Pillow'}),
]
TOOLS = [
    ('xprop', {'apt': 'x11-utils', 'dnf': 'xprop', 'pacman': 'xorg-xprop', 'zypper': 'xprop'}),
    ('wmctrl', {'apt': 'wmctrl', 'dnf': 'wmctrl', 'pacman': 'wmctrl', 'zypper': 'wmctrl'}),
    ('pactl', {'apt': 'pulseaudio-utils', 'dnf': 'pulseaudio-utils', 'pacman': 'libpulse', 'zypper': 'pulseaudio-utils'}),
    ('nmcli', {'apt': 'network-manager', 'dnf': 'NetworkManager', 'pacman': 'networkmanager', 'zypper': 'NetworkManager'}),
    ('bluetoothctl', {'apt': 'bluez', 'dnf': 'bluez', 'pacman': 'bluez-utils', 'zypper': 'bluez'}),
]
XTST = {'apt': 'libxtst6', 'dnf': 'libXtst', 'pacman': 'libxtst', 'zypper': 'libXtst6'}


def package_manager():
    import shutil as sh
    for pm, exe in (('apt', 'apt-get'), ('dnf', 'dnf'), ('pacman', 'pacman'), ('zypper', 'zypper')):
        if sh.which(exe):
            return pm
    return None


def install_command(pm, pkgs):
    return {'apt': ['apt-get', 'install', '-y'], 'dnf': ['dnf', 'install', '-y'],
            'pacman': ['pacman', '-S', '--needed', '--noconfirm'], 'zypper': ['zypper', '--non-interactive', 'install']}[pm] + pkgs


def missing_packages():
    import shutil as sh, glob
    pm = package_manager() or 'apt'
    miss = []
    for code, pk in NEEDS:
        if subprocess.run([sys.executable, '-c', code], capture_output=True).returncode != 0:
            miss.append(pk[pm])
    for tool, pk in TOOLS:
        if not sh.which(tool):
            miss.append(pk[pm])
    if not glob.glob('/usr/lib*/libXtst.so.6') and not glob.glob('/usr/lib/*/libXtst.so.6'):
        miss.append(XTST[pm])
    return list(dict.fromkeys(miss))


def session_warning():
    if os.environ.get('XDG_SESSION_TYPE', '').lower() == 'wayland':
        return ('You are in a Wayland session. The theme, wallpaper and login screen work, but the menu bar, '
                'notch, dock and widgets need an X11 (Xorg) session — log out and pick "Xorg" / "X11" at login.')
    de = os.environ.get('XDG_CURRENT_DESKTOP', '').lower()
    if 'xfce' not in de and 'cinnamon' not in de:
        return (f'Best on Xfce (Linux Mint Xfce, Xubuntu, Debian/Fedora Xfce). On "{de or "this desktop"}" '
                'the theme and shell work, but the desktop\'s own panels may stay visible.')
    return ''


def find(name):
    for d in (HERE, INSTALLED):
        p = os.path.join(d, name)
        if os.path.exists(p):
            return p
    return None


class Setup(Gtk.Window):
    def __init__(self):
        super().__init__(title='Out of Reach Setup')
        self.set_default_size(620, 560)
        self.set_position(Gtk.WindowPosition.CENTER)
        prov = Gtk.CssProvider()
        prov.load_from_data(CSS)
        Gtk.StyleContext.add_provider_for_screen(self.get_screen(), prov, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        box.set_margin_start(22); box.set_margin_end(22); box.set_margin_top(18); box.set_margin_bottom(18)
        wall = find('wallpaper/out-of-reach-4k.jpg') or os.path.join(HOME, 'Pictures', 'OutOfReach', 'out-of-reach-4k.jpg')
        if os.path.exists(wall):
            try:
                pb = GdkPixbuf.Pixbuf.new_from_file_at_scale(wall, 576, 220, True)
                box.pack_start(Gtk.Image.new_from_pixbuf(pb), False, False, 0)
            except Exception:
                pass
        t = Gtk.Label(label='Out of Reach', xalign=0)
        t.get_style_context().add_class('hero-title')
        box.pack_start(t, False, False, 0)
        sub = Gtk.Label(label='macOS-style makeover for Linux Mint — menu bar & notch, dock, Spotlight, Launchpad, '
                              'Control Center, Mission Control, Mac login screen, red theme and 4K wallpaper.', xalign=0)
        sub.set_line_wrap(True)
        sub.get_style_context().add_class('hero-sub')
        box.pack_start(sub, False, False, 0)
        self.login = Gtk.CheckButton(label='Also make the login & lock screen look like a Mac (asks for your password)')
        self.login.set_active(True)
        box.pack_start(self.login, False, False, 0)
        self.spot = Gtk.CheckButton(label='Install Spotify and keep it running in the background (Flathub, sign in once)')
        have_spotify = any(os.path.exists(p) for p in ('/var/lib/flatpak/exports/share/applications/com.spotify.Client.desktop',
                                                        os.path.join(HOME, '.local/share/flatpak/exports/share/applications/com.spotify.Client.desktop'),
                                                        '/usr/share/applications/spotify.desktop'))
        self.spot.set_active(not have_spotify and os.path.exists('/usr/bin/flatpak'))
        self.spot.set_sensitive(not have_spotify and os.path.exists('/usr/bin/flatpak'))
        if have_spotify:
            self.spot.set_label('Spotify is installed — it will stay running in the background')
        box.pack_start(self.spot, False, False, 0)
        row = Gtk.Box(spacing=12, homogeneous=True)
        self.bi = Gtk.Button(label='Install everything')
        self.bi.get_style_context().add_class('big'); self.bi.get_style_context().add_class('install')
        self.bi.connect('clicked', lambda *_: self.run_job('install'))
        self.br = Gtk.Button(label='Restore everything')
        self.br.get_style_context().add_class('big'); self.br.get_style_context().add_class('restore')
        self.br.connect('clicked', lambda *_: self.run_job('restore'))
        row.pack_start(self.bi, True, True, 0)
        row.pack_start(self.br, True, True, 0)
        box.pack_start(row, False, False, 0)
        warn = session_warning()
        if warn:
            wl = Gtk.Label(label='⚠ ' + warn, xalign=0)
            wl.set_line_wrap(True)
            wl.get_style_context().add_class('hero-sub')
            box.pack_start(wl, False, False, 0)
        self.status = Gtk.Label(label='Your current desktop is backed up before anything changes.', xalign=0)
        self.status.get_style_context().add_class('status')
        self.status.set_ellipsize(Pango.EllipsizeMode.END)
        box.pack_start(self.status, False, False, 0)
        self.spin = Gtk.ProgressBar()
        box.pack_start(self.spin, False, False, 0)
        sc = Gtk.ScrolledWindow()
        sc.set_vexpand(True)
        self.log = Gtk.TextView()
        self.log.set_editable(False)
        self.log.set_cursor_visible(False)
        self.log.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        self.log.get_style_context().add_class('log')
        sc.add(self.log)
        box.pack_start(sc, True, True, 0)
        self.add(box)
        self.connect('destroy', Gtk.main_quit)
        self._pulse = None

    def append(self, text):
        buf = self.log.get_buffer()
        buf.insert(buf.get_end_iter(), text)
        self.log.scroll_to_iter(buf.get_end_iter(), 0, False, 0, 0)
        return False

    def busy(self, on, msg=''):
        self.bi.set_sensitive(not on)
        self.br.set_sensitive(not on)
        if msg:
            self.status.set_text(msg)
        if on and not self._pulse:
            self._pulse = GLib.timeout_add(90, lambda: (self.spin.pulse(), True)[1])
        elif not on and self._pulse:
            GLib.source_remove(self._pulse)
            self._pulse = None
            self.spin.set_fraction(1.0)
        return False

    def run_job(self, kind):
        self.log.get_buffer().set_text('')
        self.spin.set_fraction(0)
        steps = []
        if kind == 'install':
            inst = find('install-linux.sh')
            if not inst:
                self.append('install-linux.sh not found next to this app.\n')
                return
            miss = missing_packages()
            pm = package_manager()
            if miss and pm:
                steps.append((f'Installing what this computer is missing ({", ".join(miss)}) — enter your password…',
                              ['pkexec'] + install_command(pm, miss)))
            elif miss:
                self.append(f'Please install these with your package manager first: {" ".join(miss)}\n')
            steps.append(('Installing the makeover…', ['bash', inst]))
            if self.spot.get_active() and self.spot.get_sensitive():
                steps.append(('Installing Spotify from Flathub (large download, may take a while)…',
                              ['flatpak', 'install', '-y', '--noninteractive', 'flathub', 'com.spotify.Client']))
            if self.login.get_active():
                ls = find('login-screen-linux.sh')
                if ls:
                    steps.append(('Mac login screen — enter your password in the system window…', ['pkexec', 'bash', ls]))
            done = 'Done. Enjoy — tap Super for Launchpad, Super+Space for Spotlight, hover the notch.'
        else:
            rs = find('restore-linux.sh')
            if not rs:
                self.append('restore-linux.sh not found.\n')
                return
            steps.append(('Restoring your previous desktop…', ['bash', rs]))
            if self.login.get_active() and os.path.exists('/etc/lightdm/lightdm.conf.d/90-outofreach.conf'):
                ls = find('login-screen-linux.sh')
                if ls:
                    steps.append(('Restoring Mint\'s login screen — enter your password…', ['pkexec', 'bash', ls, '--undo']))
            done = 'Restored. Your previous desktop is back.'
        self.busy(True, steps[0][0])
        threading.Thread(target=self._work, args=(steps, done), daemon=True).start()

    def _work(self, steps, done):
        ok = True
        for msg, cmd in steps:
            GLib.idle_add(self.busy, True, msg)
            GLib.idle_add(self.append, f'\n▌ {msg}\n')
            try:
                env = dict(os.environ, TERM='dumb')
                p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=env,
                                     cwd=os.path.dirname(cmd[-1]) if os.path.exists(cmd[-1]) else HERE)
                for line in p.stdout:
                    GLib.idle_add(self.append, line.replace('\x1b[1;31m', '').replace('\x1b[0m', ''))
                p.wait()
                if p.returncode != 0:
                    ok = False
                    GLib.idle_add(self.append, f'(step ended with code {p.returncode})\n')
                    if cmd[0] == 'pkexec' and p.returncode in (126, 127):
                        GLib.idle_add(self.append, 'Password was cancelled — the login screen was left unchanged.\n')
            except Exception as e:
                ok = False
                GLib.idle_add(self.append, f'{e}\n')
        GLib.idle_add(self.busy, False, done if ok else 'Finished with a warning — see the log above.')


if __name__ == '__main__':
    Setup().show_all()
    Gtk.main()
