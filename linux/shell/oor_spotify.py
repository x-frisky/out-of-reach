"""Spotify desktop widget: blurred album-art glass card, big cover, live progress, controls.
Works with the Spotify app or the Spotify web player in a browser (any MPRIS player as fallback)."""
import math, time
from oor_common import *

GREEN = (0.11, 0.84, 0.38)


def blurred(pb, w, h):
    """Cheap, good-looking blur: shrink hard, scale back up smoothly."""
    try:
        small = pb.scale_simple(12, 12, GdkPixbuf.InterpType.BILINEAR)
        return small.scale_simple(int(w), int(h), GdkPixbuf.InterpType.BILINEAR)
    except Exception:
        return None


class SpotifyWidget(Gtk.Window):
    name = 'spotify'
    BW, BH = 400, 168

    def __init__(self, shell):
        super().__init__(type=Gtk.WindowType.TOPLEVEL)
        self.shell = shell
        self.s = shell.scale
        self.W, self.H = int(self.BW * self.s), int(self.BH * self.s)
        self.set_title('outofreach-spotify')
        self.set_decorated(False)
        self.set_resizable(False)
        self.set_skip_taskbar_hint(True)
        self.set_skip_pager_hint(True)
        self.set_accept_focus(False)
        self.set_type_hint(Gdk.WindowTypeHint.DESKTOP)
        self.set_keep_below(True)
        self.stick()
        make_rgba(self)
        self.set_default_size(self.W, self.H)
        self.set_size_request(self.W, self.H)
        self.add_events(Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.POINTER_MOTION_MASK | Gdk.EventMask.LEAVE_NOTIFY_MASK)
        self.connect('draw', self._draw)
        self.connect('button-press-event', self._press)
        self.connect('motion-notify-event', lambda _w, e: (setattr(self, 'mouse', (e.x / self.s, e.y / self.s)), self.queue_draw()))
        self.connect('leave-notify-event', lambda *_: (setattr(self, 'mouse', (-1, -1)), self.queue_draw()))
        self.mouse = (-1, -1)
        self.hot = []
        self._bg_for = None
        self._bg = None
        self.wave = 0.0
        self._anim = None
        GLib.timeout_add(1000, self._tick)

    def place(self, x, y):
        self.move(int(x), int(y))

    def _tick(self):
        m = self.shell.media
        playing = m.active and m.status == 'Playing'
        if playing and not self._anim:
            self._anim = GLib.timeout_add(66, self._bars)       # 15 fps visualizer only while playing
        self.queue_draw()
        return True

    def _bars(self):
        m = self.shell.media
        if not (m.active and m.status == 'Playing'):
            self._anim = None
            self.queue_draw()
            return False
        self.wave += 0.45
        self.queue_draw()
        return True

    def _btn(self, cr, kind, cx, cy, r, cb, big=False, on=None):
        hov = math.hypot(self.mouse[0] - cx, self.mouse[1] - cy) < r * 1.5
        if big:
            cr.set_source_rgba(1, 1, 1, 1 if not hov else 0.92)
            cr.arc(cx, cy, r * 1.5, 0, 2 * math.pi); cr.fill()
            glyph(cr, kind, cx + (1.5 if kind == 'play' else 0), cy, r * 0.95, (0, 0, 0), 1)
        else:
            if hov:
                cr.set_source_rgba(1, 1, 1, 0.14); cr.arc(cx, cy, r * 1.4, 0, 2 * math.pi); cr.fill()
            col = GREEN if on else (1, 1, 1)
            glyph(cr, kind, cx, cy, r, col, 1 if on is None or on else 0.6)
        self.hot.append((cx - r * 1.5, cy - r * 1.5, r * 3, r * 3, cb))

    def _draw(self, _w, cr):
        clear(cr)
        cr.scale(self.s, self.s)
        self.hot = []
        W, H = self.BW, self.BH
        m = self.shell.media
        sp = m.active
        # background: blurred cover (or deep green/red gradient) under glass
        cr.save()
        rrect(cr, 0.5, 0.5, W - 1, H - 1, 24)
        cr.clip()
        if sp and m.art is not None:
            if self._bg_for is not m.art:
                self._bg_for, self._bg = m.art, blurred(m.art, W, H)
            if self._bg:
                Gdk.cairo_set_source_pixbuf(cr, self._bg, 0, 0)
                cr.paint()
        else:
            g = cairo.LinearGradient(0, 0, W, H)
            g.add_color_stop_rgb(0, 0.05, 0.20, 0.11)
            g.add_color_stop_rgb(1, 0.10, 0.02, 0.04)
            cr.set_source(g)
            cr.paint()
        g = cairo.LinearGradient(0, 0, 0, H)
        g.add_color_stop_rgba(0, 0, 0, 0, 0.25)
        g.add_color_stop_rgba(1, 0, 0, 0, 0.62)
        cr.set_source(g)
        cr.paint()
        cr.restore()
        rrect(cr, 0.5, 0.5, W - 1, H - 1, 24)
        cr.set_source_rgba(1, 1, 1, 0.28); cr.set_line_width(1.2); cr.stroke()
        # header
        glyph(cr, 'spotify', W - 26, 24, 9, GREEN, 1)
        if not sp:
            glyph(cr, 'spotify', 62, H / 2, 34, GREEN, 1)
            text(cr, 'Spotify', 112, 38, 20, (1, 1, 1), 'Bold')
            text(cr, 'Nothing playing right now', 112, 68, 10, (1, 1, 1), 'Regular', 0.7)
            app = app_info('spotify.desktop') or app_info('com.spotify.Client.desktop') or app_info('spotify_spotify.desktop')
            bx, by, bw, bh = 112, 98, 150, 34
            hov = bx <= self.mouse[0] <= bx + bw and by <= self.mouse[1] <= by + bh
            rrect(cr, bx, by, bw, bh, 17); cr.set_source_rgba(*GREEN, 1 if not hov else 0.85); cr.fill()
            text(cr, 'Open Spotify' if app else 'Open Web Player', bx + bw / 2, by + 8, 10.5, (0, 0, 0), 'Bold', 1, 'center')

            def go():
                if app:
                    app.launch([], Gdk.Display.get_default().get_app_launch_context())
                else:
                    spawn(['xdg-open', 'https://open.spotify.com'])
            self.hot.append((bx, by, bw, bh, go))
            return
        # cover with shadow
        A = 120
        ax, ay = 22, (H - A) / 2
        for i, al in ((8, 0.10), (4, 0.15)):
            rrect(cr, ax - i / 2, ay + i / 2, A + i, A + i, 16); cr.set_source_rgba(0, 0, 0, al); cr.fill()
        art_square(cr, m.art, ax, ay, A, 14)
        self.hot.append((ax, ay, A, A, m.raise_player))
        tx = ax + A + 18
        tw = W - tx - 22
        badge = 'SPOTIFY' if m.is_spotify else (m.player.split('.')[-1].upper() if m.player else '')
        text(cr, badge, tx, 16, 7.5, GREEN if m.is_spotify else (1, 1, 1), 'Bold', 0.9, spacing=2)
        text(cr, m.title, tx, 30, 13.5, (1, 1, 1), 'Bold', 1, width=tw - 10)
        text(cr, m.artist or m.album, tx, 52, 10, (1, 1, 1), 'Regular', 0.75, width=tw - 40)
        # live bars
        if m.status == 'Playing':
            for i in range(4):
                amp = 0.3 + 0.7 * abs(math.sin(self.wave * (0.8 + i * 0.4) + i))
                bh = 4 + 10 * amp
                rrect(cr, W - 40 + i * 5, 62 - bh, 3, bh, 1.5); cr.set_source_rgba(*GREEN, 1); cr.fill()
        # progress
        pos, ln = m.live_position(), m.length
        frac = pos / ln if ln else 0
        py = 82
        rrect(cr, tx, py, tw, 4, 2); cr.set_source_rgba(1, 1, 1, 0.22); cr.fill()
        rrect(cr, tx, py, max(4, tw * frac), 4, 2); cr.set_source_rgba(1, 1, 1, 0.95); cr.fill()
        if ln:
            cr.set_source_rgba(1, 1, 1, 1); cr.arc(tx + tw * frac, py + 2, 5, 0, 2 * math.pi); cr.fill()
        self.hot.append((tx, py - 8, tw, 20, lambda: None))     # placeholder, replaced in _press for seeking
        self._seek = (tx, py, tw)
        fmt = lambda v: f'{int(v // 60)}:{int(v % 60):02d}'
        text(cr, fmt(pos), tx, py + 9, 8, (1, 1, 1), 'Regular', 0.7)
        if ln:
            text(cr, '-' + fmt(max(0, ln - pos)), tx + tw, py + 9, 8, (1, 1, 1), 'Regular', 0.7, 'right')
        # controls
        cy = 138
        cx = tx + tw / 2
        self._btn(cr, 'shuffle', cx - 84, cy, 7, m.toggle_shuffle, on=bool(getattr(m, 'shuffle', False)))
        self._btn(cr, 'prev', cx - 44, cy, 9, lambda: m.cmd('Previous'))
        self._btn(cr, 'pause' if m.status == 'Playing' else 'play', cx, cy, 10, lambda: m.cmd('PlayPause'), big=True)
        self._btn(cr, 'next', cx + 44, cy, 9, lambda: m.cmd('Next'))
        self._btn(cr, 'repeat', cx + 84, cy, 7, m.cycle_loop, on=(getattr(m, 'loop', 'None') or 'None') != 'None')

    def _press(self, _w, ev):
        if ev.button == 3:
            self.shell.context_menu(ev, self)
            return True
        x, y = ev.x / self.s, ev.y / self.s
        seek = getattr(self, '_seek', None)
        if seek and seek[0] <= x <= seek[0] + seek[2] and seek[1] - 8 <= y <= seek[1] + 12:
            self.shell.media.seek_to((x - seek[0]) / seek[2])
            self.queue_draw()
            return True
        for hx, hy, hw, hh, cb in reversed(self.hot):
            if hx <= x <= hx + hw and hy <= y <= hy + hh:
                cb()
                GLib.timeout_add(300, lambda: (self.queue_draw(), False)[1])
                return True
        return False
