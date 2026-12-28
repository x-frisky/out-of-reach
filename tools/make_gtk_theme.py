# Out of Reach — © 2026 Syed Mohsin Ali (x-frisky). MIT licence, see LICENSE.
# Builds the "OutOfReach" GTK2/3/4 + xfwm4 theme by recolouring Mint-Y-Dark-Red (GPL-3).
import os, re, shutil
from PIL import Image
SRC = '/usr/share/themes/Mint-Y-Dark-Red'
DST = 'linux/themes/OutOfReach'
shutil.rmtree(DST, ignore_errors=True)
shutil.copytree(SRC, DST, symlinks=False)
MAP = {
    'e82127': 'ff1f35', 'ec1b22': 'ff2a3c', 'c21419': 'c4001a', 'f04a50': 'ff4d5e',
    'f4797e': 'ff7a86', 'f49093': 'ff95a0',
    '202023': '120607', '2e2e33': '1d0a0c', '222226': '150708', '2c2c31': '1f0b0d',
    '18181b': '0b0304', '333339': '27100f', '333338': '27100f', '3f3f46': '3b1517',
    '252528': '170809', '28282c': '1a090a', '303034': '210c0e', '1c1c1f': '0f0405',
}
pat = re.compile('#(' + '|'.join(MAP) + r')\b', re.I)
for root, _, files in os.walk(DST):
    for f in files:
        p = os.path.join(root, f)
        if f.endswith(('.css', '.rc', 'gtkrc', 'themerc', '.svg', '.theme', '.xml')):
            s = open(p, encoding='utf-8', errors='surrogateescape').read()
            s = pat.sub(lambda m: '#' + MAP[m.group(1).lower()], s)
            s = s.replace('Mint-Y-Dark-Red', 'OutOfReach')
            open(p, 'w', encoding='utf-8', errors='surrogateescape').write(s)
# extra polish appended to GTK3/4
EXTRA = '''
/* ---- Out of Reach extras ---- */
selection, *:selected, entry selection { background-color: #ff1f35; color: #ffffff; }
headerbar, .titlebar { background-color: #0d0405; border-bottom: 1px solid #3b1517; }
scrollbar slider { background-color: rgba(255,31,53,0.55); border-radius: 8px; min-width: 6px; min-height: 6px; }
scrollbar slider:hover { background-color: #ff1f35; }
button:checked, button.suggested-action { background-color: #c4001a; color: #fff; border-color: #ff1f35; }
progressbar progress, scale highlight, levelbar block.filled { background-color: #ff1f35; }
tooltip, tooltip.background { background-color: rgba(12,3,4,0.95); border: 1px solid #ff1f35; border-radius: 8px; }
'''
for sub in ('gtk-3.0/gtk.css', 'gtk-3.0/gtk-dark.css', 'gtk-4.0/gtk.css', 'gtk-4.0/gtk-dark.css'):
    p = os.path.join(DST, sub)
    if os.path.exists(p):
        open(p, 'a').write(EXTRA)
# recolour neutral greys in xfwm4 + openbox pngs into red-tinted black
def tint(img):
    img = img.convert('RGBA'); px = img.load()
    for y in range(img.height):
        for x in range(img.width):
            r, g, b, a = px[x, y]
            if a and max(r, g, b) - min(r, g, b) < 14 and max(r, g, b) < 120:
                v = (r + g + b) / 3
                px[x, y] = (min(255, int(v * 0.95 + 4)), int(v * 0.38), int(v * 0.42), a)
    return img
for d in ('xfwm4',):
    for f in os.listdir(os.path.join(DST, d)):
        if f.endswith('.png'):
            p = os.path.join(DST, d, f); tint(Image.open(p)).save(p)
idx = os.path.join(DST, 'index.theme')
s = open(idx).read()
s = re.sub(r'Name=.*', 'Name=OutOfReach', s); s = re.sub(r'Comment=.*', 'Comment=Out of Reach - deep red dark theme (based on Mint-Y-Dark-Red, GPL-3)', s)
open(idx, 'w').write(s)
print('theme built')

# ---------------------------------------------------------------- macOS-style additions
from PIL import ImageDraw
XF = os.path.join(DST, 'xfwm4')
title_bg = Image.open(os.path.join(XF, 'title-1-active.png')).convert('RGBA').getpixel((0, 18))
title_bg_in = Image.open(os.path.join(XF, 'title-1-inactive.png')).convert('RGBA').getpixel((0, 18))
COLORS = {'close': (255, 95, 87), 'hide': (254, 188, 46), 'maximize': (40, 200, 64), 'maximize-toggled': (40, 200, 64)}
def button(kind, state):
    S = 4  # supersample
    W, H = 26, 36
    im = Image.new('RGBA', (W * S, H * S), (0, 0, 0, 0))
    bg = title_bg if state != 'inactive' else title_bg_in
    ImageDraw.Draw(im).rectangle((0, 0, W * S, H * S), fill=bg)
    d = ImageDraw.Draw(im)
    cx, cy, r = W * S / 2, H * S / 2, 6.5 * S
    col = COLORS[kind] if state != 'inactive' else (90, 70, 72)
    if state == 'pressed':
        col = tuple(int(c * 0.75) for c in col)
    d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=col + (255,), outline=tuple(int(c * 0.8) for c in col) + (255,), width=S)
    if state in ('prelight', 'pressed'):
        g = (90, 20, 15, 230) if kind == 'close' else (110, 70, 0, 230) if kind == 'hide' else (0, 90, 20, 230)
        w = int(1.4 * S)
        k = 3.0 * S
        if kind == 'close':
            d.line((cx - k, cy - k, cx + k, cy + k), fill=g, width=w); d.line((cx - k, cy + k, cx + k, cy - k), fill=g, width=w)
        elif kind == 'hide':
            d.line((cx - k - S, cy, cx + k + S, cy), fill=g, width=w)
        else:
            d.polygon([(cx - k, cy + k * 0.2), (cx - k, cy - k), (cx + k * 0.2, cy - k)], fill=g)
            d.polygon([(cx + k, cy - k * 0.2), (cx + k, cy + k), (cx - k * 0.2, cy + k)], fill=g)
    return im.resize((W, H), Image.LANCZOS)
for kind in COLORS:
    for state in ('active', 'inactive', 'prelight', 'pressed'):
        button(kind, state).save(os.path.join(XF, f'{kind}-{state}.png'))
rc = open(os.path.join(XF, 'themerc')).read()
rc = re.sub(r'button_offset=\d+', 'button_offset=8', rc)
rc = re.sub(r'button_spacing=\d+', 'button_spacing=1', rc)
rc += '\ntitle_horizontal_offset=0\n'
open(os.path.join(XF, 'themerc'), 'w').write(rc)

CSD = '''
/* ---- traffic lights for apps that draw their own title bar ---- */
headerbar button.titlebutton, .titlebar button.titlebutton {
  min-width: 13px; min-height: 13px; padding: 0; margin: 0 3px; border-radius: 50%;
  border: none; box-shadow: none; background-image: none; color: transparent; -gtk-icon-shadow: none;
}
headerbar button.titlebutton image, .titlebar button.titlebutton image { opacity: 0; -gtk-icon-transform: scale(0.65); }
headerbar button.titlebutton:hover image, .titlebar button.titlebutton:hover image { opacity: 0.75; color: rgba(0,0,0,0.75); }
headerbar button.titlebutton.close, .titlebar button.titlebutton.close { background-color: #ff5f57; }
headerbar button.titlebutton.minimize, .titlebar button.titlebutton.minimize { background-color: #febc2e; }
headerbar button.titlebutton.maximize, .titlebar button.titlebutton.maximize { background-color: #28c840; }
headerbar:backdrop button.titlebutton, .titlebar:backdrop button.titlebutton { background-color: #5a4648; }
/* softer, rounder mac-like surfaces */
menu, .menu, .context-menu, popover.background { border-radius: 10px; }
menuitem:hover { background-color: #ff1f35; border-radius: 6px; }
'''
for sub in ('gtk-3.0/gtk.css', 'gtk-3.0/gtk-dark.css'):
    open(os.path.join(DST, sub), 'a').write(CSD)

NOTIFY = '''
#XfceNotifyWindow { background-color: rgba(22,6,9,0.94); border-radius: 16px; border: 1px solid rgba(255,90,100,0.30); padding: 10px; }
#XfceNotifyWindow label, #XfceNotifyWindow #summary, #XfceNotifyWindow #body { color: #ffeef0; }
#XfceNotifyWindow #summary { font-weight: bold; }
#XfceNotifyWindow #body { color: rgba(255,225,228,0.8); }
#XfceNotifyWindow progressbar progress { background-color: #ff1f35; border-radius: 4px; }
#XfceNotifyWindow progressbar trough { background-color: rgba(255,255,255,0.12); border-radius: 4px; }
#XfceNotifyWindow button { background: rgba(255,255,255,0.10); color: #fff; border: none; border-radius: 10px; box-shadow: none; }
#XfceNotifyWindow button:hover { background: #ff1f35; }
'''
os.makedirs(os.path.join(DST, 'xfce-notify-4.0'), exist_ok=True)
open(os.path.join(DST, 'xfce-notify-4.0', 'gtk.css'), 'w').write(NOTIFY)
print('mac additions done')
