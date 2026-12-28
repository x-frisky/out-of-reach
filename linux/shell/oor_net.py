# Out of Reach — © 2026 Syed Mohsin Ali (x-frisky). MIT licence, see LICENSE.
"""Wi-Fi (NetworkManager), Bluetooth (bluez) and sound-device (PulseAudio/PipeWire) helpers
shared by the menu bar and Control Center. Everything blocking runs in threads."""
import re, subprocess, threading
from oor_common import *

TOAST = None      # set by the shell: shows messages in the notch instead of system notifications


def tell(title, sub=''):
    if TOAST:
        TOAST(title, sub)
    else:
        spawn(['notify-send', '-i', 'network-wireless', title, sub])


def bg(fn, *args, done=None):
    def work():
        r = fn(*args)
        if done:
            GLib.idle_add(lambda: (done(r), False)[1])
    threading.Thread(target=work, daemon=True).start()


# ------------------------------------------------------------------ Wi-Fi
def wifi_enabled():
    return run(['nmcli', 'radio', 'wifi']).strip() == 'enabled'


def wifi_set(on):
    run(['nmcli', 'radio', 'wifi', 'on' if on else 'off'], timeout=8)


def wifi_networks(rescan=False):
    """[(in_use, ssid, signal, secured, known)] strongest first, current first."""
    known = set()
    for line in run(['nmcli', '-t', '-f', 'NAME,TYPE', 'connection', 'show']).splitlines():
        name, _, typ = line.rpartition(':')
        if typ == '802-11-wireless':
            known.add(name.replace('\\:', ':'))
    out = run(['nmcli', '-t', '-f', 'IN-USE,SSID,SIGNAL,SECURITY', 'dev', 'wifi', 'list', '--rescan', 'yes' if rescan else 'auto'],
              timeout=15)
    nets, seen = [], set()
    for line in out.splitlines():
        p = re.split(r'(?<!\\):', line)
        if len(p) < 4 or not p[1] or p[1] in seen:
            continue
        ssid = p[1].replace('\\:', ':')
        seen.add(p[1])
        sec = p[3] not in ('', '--')
        nets.append((p[0] == '*', ssid, int(p[2] or 0), sec, ssid in known))
    nets.sort(key=lambda n: (not n[0], not n[4], -n[2]))
    return nets


def wifi_connect(ssid, password=None):
    if password is None:
        r = subprocess.run(['nmcli', 'connection', 'up', 'id', ssid], capture_output=True, text=True, timeout=40)
        if r.returncode == 0:
            return True, ''
    cmd = ['nmcli', 'dev', 'wifi', 'connect', ssid] + (['password', password] if password else [])
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=45)
    return r.returncode == 0, (r.stderr or r.stdout).strip()


def wifi_disconnect():
    for line in run(['nmcli', '-t', '-f', 'DEVICE,TYPE,STATE', 'dev']).splitlines():
        d, t, s = (line.split(':') + ['', '', ''])[:3]
        if t == 'wifi' and s == 'connected':
            run(['nmcli', 'dev', 'disconnect', d], timeout=10)


def ask_wifi_password(ssid, on_ok):
    d = Gtk.Dialog(title='Wi-Fi')
    d.set_keep_above(True)
    d.set_position(Gtk.WindowPosition.CENTER)
    d.add_button('Cancel', Gtk.ResponseType.CANCEL)
    d.add_button('Join', Gtk.ResponseType.OK)
    box = d.get_content_area()
    box.set_spacing(10)
    for m in (box.set_margin_start, box.set_margin_end, box.set_margin_top):
        m(18)
    img = Gtk.Image.new_from_icon_name('network-wireless', Gtk.IconSize.DIALOG)
    box.add(img)
    l = Gtk.Label()
    l.set_markup(f'<b>The Wi-Fi network “{GLib.markup_escape_text(ssid)}” requires a password.</b>')
    box.add(l)
    e = Gtk.Entry()
    e.set_visibility(False)
    e.set_placeholder_text('Password')
    e.set_activates_default(True)
    box.add(e)
    show = Gtk.CheckButton(label='Show password')
    show.connect('toggled', lambda c: e.set_visibility(c.get_active()))
    box.add(show)
    d.set_default_response(Gtk.ResponseType.OK)
    d.show_all()
    if d.run() == Gtk.ResponseType.OK and e.get_text():
        on_ok(e.get_text())
    d.destroy()


def join_wifi(ssid, secured, known, after=None):
    """Join a network; prompt for a password when it is new and secured."""
    def finished(res):
        ok, err = res
        if not ok and secured and ('Secrets' in err or 'password' in err.lower() or not known):
            ask_wifi_password(ssid, lambda pw: bg(wifi_connect, ssid, pw, done=finished2))
        elif not ok:
            tell(f'Could not join “{ssid}”', 'Wi-Fi')
        if after:
            after()

    def finished2(res):
        if not res[0]:
            tell(f'Could not join “{ssid}”', 'wrong password?')
        if after:
            after()
    if secured and not known:
        ask_wifi_password(ssid, lambda pw: bg(wifi_connect, ssid, pw, done=finished2))
    else:
        bg(wifi_connect, ssid, None, done=finished)


# ------------------------------------------------------------------ Bluetooth
def bt_powered():
    return 'Powered: yes' in run(['bluetoothctl', 'show'], timeout=3)


def bt_set(on):
    if on:
        run(['rfkill', 'unblock', 'bluetooth'])
    run(['bluetoothctl', 'power', 'on' if on else 'off'], timeout=6)


def bt_devices():
    """[(mac, name, connected, paired, icon)]"""
    devs = []
    paired = set(l.split()[1] for l in run(['bluetoothctl', 'devices', 'Paired'], timeout=3).splitlines() if l.startswith('Device'))
    for line in run(['bluetoothctl', 'devices'], timeout=3).splitlines():
        p = line.split(' ', 2)
        if len(p) < 3 or p[0] != 'Device':
            continue
        mac, name = p[1], p[2]
        info = run(['bluetoothctl', 'info', mac], timeout=3)
        icon = (re.search(r'Icon: (\S+)', info) or [None, 'bluetooth'])[1]
        devs.append((mac, name, 'Connected: yes' in info, mac in paired or 'Paired: yes' in info, icon))
    devs.sort(key=lambda d: (not d[2], not d[3], d[1].lower()))
    return devs


def bt_toggle_device(mac, connected, paired):
    if connected:
        run(['bluetoothctl', 'disconnect', mac], timeout=10)
    else:
        if not paired:
            run(['bluetoothctl', 'pair', mac], timeout=25)
            run(['bluetoothctl', 'trust', mac], timeout=5)
        run(['bluetoothctl', 'connect', mac], timeout=20)


def bt_scan(seconds=8):
    run(['bluetoothctl', '--timeout', str(seconds), 'scan', 'on'], timeout=seconds + 4)


# ------------------------------------------------------------------ sound devices
def sinks(kind='sinks'):
    """[(name, description, is_default)] for outputs ('sinks') or inputs ('sources')."""
    default = run(['pactl', 'get-default-sink' if kind == 'sinks' else 'get-default-source']).strip()
    out, cur = [], {}
    for line in run(['pactl', 'list', kind]).splitlines():
        line = line.strip()
        if line.startswith('Name:'):
            cur = {'name': line.split(':', 1)[1].strip()}
        elif line.startswith('Description:') and cur:
            cur['desc'] = line.split(':', 1)[1].strip()
            if not cur['name'].endswith('.monitor'):
                out.append((cur['name'], cur['desc'], cur['name'] == default))
    return out


def set_default(kind, name):
    run(['pactl', 'set-default-sink' if kind == 'sinks' else 'set-default-source', name])
