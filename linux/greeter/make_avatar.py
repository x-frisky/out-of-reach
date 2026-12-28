# Out of Reach — © 2026 Syed Mohsin Ali (x-frisky). MIT licence, see LICENSE.
import sys
from PIL import Image, ImageDraw, ImageFont, ImageFilter
S = 512
name = sys.argv[1] if len(sys.argv) > 1 else 'U'
out = sys.argv[2] if len(sys.argv) > 2 else 'avatar.png'
im = Image.new('RGBA', (S, S), (0, 0, 0, 0))
g = Image.new('RGBA', (S, S))
d = ImageDraw.Draw(g)
for y in range(S):  # vertical gradient like macOS default avatars
    t = y / S
    d.line((0, y, S, y), fill=(int(255 - 70 * t), int(80 - 70 * t), int(95 - 70 * t), 255))
mask = Image.new('L', (S, S), 0)
ImageDraw.Draw(mask).ellipse((0, 0, S - 1, S - 1), fill=255)
im.paste(g, (0, 0), mask)
try:
    f = ImageFont.truetype('/usr/share/fonts/truetype/ubuntu/UbuntuSans[wdth,wght].ttf', 250)
    try:
        f.set_variation_by_axes([100, 500])
    except Exception:
        pass
except Exception:
    f = ImageFont.load_default()
ch = name[:1].upper()
dd = ImageDraw.Draw(im)
bb = dd.textbbox((0, 0), ch, font=f)
dd.text(((S - (bb[2] - bb[0])) / 2 - bb[0], (S - (bb[3] - bb[1])) / 2 - bb[1]), ch, font=f, fill=(255, 255, 255, 240))
im.save(out)
