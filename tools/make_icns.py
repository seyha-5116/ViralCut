"""Redraw the ViralCut icon at 1024 px (Mac-style padding) and save assets/icon.icns."""
import sys
from PIL import Image, ImageDraw, ImageFilter

S = 4  # supersample
N = 1024 * S
def T(x, y):  # 256-space -> 1024-space (Mac icon grid: 824 px tile with 100 px margin)
    k = 824 / 235
    return (100 + (x - 10) * k) * S, (100 + (y - 10) * k) * S

img = Image.new("RGBA", (N, N), (0, 0, 0, 0))
# soft drop shadow
sh = Image.new("RGBA", (N, N), (0, 0, 0, 0))
ImageDraw.Draw(sh).rounded_rectangle([100 * S, 112 * S, 924 * S, 936 * S], radius=185 * S, fill=(0, 0, 0, 110))
img.alpha_composite(sh.filter(ImageFilter.GaussianBlur(14 * S)))
# gradient tile
grad = Image.new("RGBA", (N, N))
top, bot = (252, 56, 54), (240, 150, 22)
gd = ImageDraw.Draw(grad)
for y in range(N):
    t = min(1, max(0, (y / S - 100) / 824))
    gd.line([(0, y), (N, y)], fill=tuple(round(a + (b - a) * t) for a, b in zip(top, bot)) + (255,))
mask = Image.new("L", (N, N), 0)
ImageDraw.Draw(mask).rounded_rectangle([100 * S, 100 * S, 924 * S, 924 * S], radius=185 * S, fill=255)
img.paste(grad, (0, 0), mask)
d = ImageDraw.Draw(img)
# phone outline
x0, y0 = T(80, 41); x1, y1 = T(176, 215)
d.rounded_rectangle([x0, y0, x1, y1], radius=40 * S, outline=(255, 255, 255, 255), width=round(30 * S))
# bolt with dark outline + small shadow
bolt = [(159, 82), (94, 148), (124, 148), (104, 204), (166, 126), (136, 126), (159, 82)]
pts = [T(x, y) for x, y in bolt]
shadow = Image.new("RGBA", (N, N), (0, 0, 0, 0))
ImageDraw.Draw(shadow).polygon([(x + 10 * S, y + 12 * S) for x, y in pts], fill=(90, 30, 10, 120))
img.alpha_composite(shadow.filter(ImageFilter.GaussianBlur(6 * S)))
d = ImageDraw.Draw(img)
d.polygon(pts, fill=(255, 212, 0, 255))
d.line(pts, fill=(60, 25, 12, 255), width=round(14 * S), joint="curve")
big = img.resize((1024, 1024), Image.LANCZOS)
big.save(sys.argv[1] + ".png")
big.save(sys.argv[1], format="ICNS", sizes=[(16, 16), (32, 32), (64, 64), (128, 128), (256, 256), (512, 512), (1024, 1024)])
print("saved", sys.argv[1])
