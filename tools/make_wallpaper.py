# Out of Reach — © 2026 Syed Mohsin Ali (x-frisky). MIT licence, see LICENSE.
# Rebuilds "Out of Reach" at a true 3840x2160:
#  - background is re-synthesised (smooth, no compression blocks)
#  - hand silhouettes are traced into a mask and re-rendered with crisp, anti-aliased edges
#  - interior shading + red rim light are taken from the original, then grained
from PIL import Image, ImageFilter, ImageChops, ImageDraw, ImageOps
W, H = 3840, 2160
src = Image.open('tools/source.png').convert('RGB')
band = src.crop((0, 78, 640, 438))                       # 16:9 band, 640x360
R = band.split()[0]
# 1. background estimate: dilate the bright red over the dark hands (small scale = fast)
small = R.resize((160, 90), Image.BILINEAR)
bg_small = small.filter(ImageFilter.MaxFilter(15)).filter(ImageFilter.MaxFilter(9)).filter(ImageFilter.GaussianBlur(6))
bg = bg_small.resize((640, 360), Image.BICUBIC).filter(ImageFilter.GaussianBlur(4))
# 2. hand mask = where red is much darker than the local background
def hand_mask_from(r_img, bg_img):
    # mask value ~255 inside hands, 0 in background; soft ramp around ratio 0.45..0.75
    out = Image.new('L', r_img.size)
    rp, bp, op = r_img.load(), bg_img.load(), out.load()
    for y in range(r_img.height):
        for x in range(r_img.width):
            q = rp[x, y] / max(bp[x, y], 1)
            v = (0.86 - q) / 0.16
            op[x, y] = int(255 * min(1, max(0, v)))
    return out
mask = hand_mask_from(R, bg)
mask = mask.filter(ImageFilter.MedianFilter(3)).filter(ImageFilter.MaxFilter(3)).filter(ImageFilter.MinFilter(3))
# 3. upscale mask with smooth contours, then re-sharpen the edge to a ~2px AA ramp at 4K
m4 = mask.resize((W, H), Image.BICUBIC).filter(ImageFilter.GaussianBlur(10))
m4 = m4.point(lambda v: 0 if v < 118 else 255 if v > 138 else int((v - 118) * 255 / 20))
# 4. background at 4K: smooth gradient, a little redder, with a soft glow between the fingertips
bg4 = bg.resize((W, H), Image.BICUBIC).filter(ImageFilter.GaussianBlur(30))
bgR = bg4.point(lambda v: min(255, int(v * 1.10 + 8)))
bgG = bg4.point(lambda v: int(v * 0.03))
bgB = bg4.point(lambda v: int(v * 0.10 + 2))
back = Image.merge('RGB', (bgR, bgG, bgB))
glow = Image.new('L', (W, H), 0)
gx, gy = int(318 * 6), int((205 - 78) * 6)
ImageDraw.Draw(glow).ellipse((gx - 600, gy - 600, gx + 600, gy + 600), fill=110)
glow = glow.filter(ImageFilter.GaussianBlur(300))
back = Image.composite(ImageChops.screen(back, Image.new('RGB', (W, H), (255, 50, 60))), back, glow)
# 5. hands: original shading, upscaled smoothly and darkened/reddened
mid = band.resize((1280, 720), Image.LANCZOS)
mid = Image.merge('RGB', [c.filter(ImageFilter.MinFilter(5)) for c in mid.split()])   # push dark interior to the edge
hands = mid.resize((W, H), Image.BICUBIC).filter(ImageFilter.GaussianBlur(6))
hr, hg, hb = hands.split()
hands = Image.merge('RGB', (hr.point(lambda v: int(v * 0.95)), hg.point(lambda v: int(v * 0.35)), hb.point(lambda v: int(v * 0.45))))
# rim light: thin band just inside the silhouette edge picks up red light
inner = m4.filter(ImageFilter.MinFilter(9)).filter(ImageFilter.GaussianBlur(10))
rim = ImageChops.subtract(m4, inner).filter(ImageFilter.GaussianBlur(3))
rimcol = Image.new('RGB', (W, H), (200, 10, 28))
hands = Image.composite(ImageChops.screen(hands, rimcol), hands, rim.point(lambda v: int(v * 0.40)))
img = Image.composite(hands, back, m4)
# 6. vignette + fine grain
vig = Image.new('L', (W, H), 0)
ImageDraw.Draw(vig).ellipse((W * 0.02, -H * 0.15, W * 0.98, H * 1.15), fill=255)
vig = vig.filter(ImageFilter.GaussianBlur(420))
img = Image.composite(img, Image.blend(Image.new('RGB', (W, H), (14, 0, 2)), img, 0.30), vig)
n = Image.effect_noise((W, H), 10).convert('L')
img = Image.blend(img, ImageChops.overlay(img, Image.merge('RGB', (n, n, n))), 0.12)
img.save('wallpaper/out-of-reach-4k.png', optimize=True)
img.save('wallpaper/out-of-reach-4k.jpg', quality=96, subsampling=0)
img.resize((960, 540), Image.LANCZOS).save('tools/preview.png')
img.crop((1500, 500, 2500, 1100)).save('tools/crop.png')
img.resize((1366, 768), Image.LANCZOS).crop((680, 0, 1366, 420)).save('tools/crop2.png')
m4.resize((480, 270)).save('tools/mask.png')
print('ok')
