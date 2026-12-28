# Out of Reach — © 2026 Syed Mohsin Ali (x-frisky). MIT licence, see LICENSE.
from PIL import Image, ImageDraw, ImageFilter
S = 256
def save(im, name): im.resize((64, 64), Image.LANCZOS).save('linux/icons/' + name)
# logo: red disc with two reaching arcs (menu-bar "apple" spot)
im = Image.new('RGBA', (S, S), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
d.ellipse((16, 16, S - 16, S - 16), fill=(255, 31, 53, 255))
d.arc((40, 70, 150, 230), 200, 330, fill=(20, 0, 4, 255), width=26)
d.arc((106, 26, 216, 186), 20, 150, fill=(20, 0, 4, 255), width=26)
save(im, 'oor-logo.png')
# control center: two toggle pills
im = Image.new('RGBA', (S, S), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
for y, on in ((52, True), (140, False)):
    d.rounded_rectangle((28, y, S - 28, y + 66), radius=33, outline=(255, 255, 255, 255), width=16)
    cx = S - 28 - 33 if on else 28 + 33
    d.ellipse((cx - 20, y + 13, cx + 20, y + 53), fill=(255, 255, 255, 255))
save(im, 'oor-control.png')
# spotlight: magnifier
im = Image.new('RGBA', (S, S), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
d.ellipse((40, 40, 168, 168), outline=(255, 255, 255, 255), width=22)
d.line((150, 150, 212, 212), fill=(255, 255, 255, 255), width=28)
save(im, 'oor-search.png')
# blurred wallpaper for Launchpad
w = Image.open('wallpaper/out-of-reach-4k.jpg').resize((1920, 1080), Image.LANCZOS)
w.filter(ImageFilter.GaussianBlur(38)).save('wallpaper/out-of-reach-blur.jpg', quality=88)
print('assets ok')
