# Out of Reach — © 2026 Syed Mohsin Ali (x-frisky). MIT licence, see LICENSE.
"""Login/lock background: wallpaper + round avatar centred above where the name and
password field sit (lightdm-gtk-greeter puts the login box at 50%, 60%)."""
import sys
from PIL import Image, ImageDraw, ImageFilter
wall, avatar, out = sys.argv[1:4]
W, H = 1920, 1080
im = Image.open(wall).convert('RGB')
r = max(W / im.width, H / im.height)
im = im.resize((int(im.width * r + 0.5), int(im.height * r + 0.5)), Image.LANCZOS)
im = im.crop(((im.width - W) // 2, (im.height - H) // 2, (im.width - W) // 2 + W, (im.height - H) // 2 + H))
# soft darkening in the middle so white text reads well
shade = Image.new('L', (W, H), 0)
ImageDraw.Draw(shade).ellipse((W * 0.30, H * 0.30, W * 0.70, H * 0.85), fill=120)
shade = shade.filter(ImageFilter.GaussianBlur(160))
im = Image.composite(Image.new('RGB', (W, H), (0, 0, 0)), im, shade)
try:
    av = Image.open(avatar).convert('RGBA')
    D = int(H * 0.105)
    av = av.resize((D, D), Image.LANCZOS)
    mask = Image.new('L', (D * 4, D * 4), 0)
    ImageDraw.Draw(mask).ellipse((0, 0, D * 4 - 1, D * 4 - 1), fill=255)
    mask = mask.resize((D, D), Image.LANCZOS)
    a = av.split()[3]
    from PIL import ImageChops
    mask = ImageChops.multiply(mask, a)
    cx, cy = W // 2, int(H * 0.47)
    # shadow
    sh = Image.new('L', (W, H), 0)
    ImageDraw.Draw(sh).ellipse((cx - D // 2 - 6, cy - D // 2 + 2, cx + D // 2 + 6, cy + D // 2 + 14), fill=110)
    sh = sh.filter(ImageFilter.GaussianBlur(14))
    im = Image.composite(Image.new('RGB', (W, H), (0, 0, 0)), im, sh)
    im.paste(av.convert('RGB'), (cx - D // 2, cy - D // 2), mask)
except Exception as e:
    print('avatar skipped:', e)
im.save(out, quality=94)
