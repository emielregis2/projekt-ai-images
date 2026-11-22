"""Generuje ikone programu (icon.ico + icon.png). Uruchom: python make_icon.py
Motyw: ciemny kafel z gradientem, w srodku "zdjecie" (zachod slonca nad gorami) w bialej ramce
i iskra AI w rogu. Rysowane w 1024 px i zmniejszane (gladkie krawedzie)."""
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

HERE = Path(__file__).resolve().parent
S = 1024


def hexc(h, a=255):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4)) + (a,)


def gradient(w, h, c1, c2, diagonal=True):
    c1, c2 = np.array(hexc(c1), float), np.array(hexc(c2), float)
    y, x = np.mgrid[0:h, 0:w]
    t = ((x / max(w - 1, 1) + y / max(h - 1, 1)) / 2) if diagonal else (y / max(h - 1, 1))
    arr = c1[None, None, :] * (1 - t[..., None]) + c2[None, None, :] * t[..., None]
    return Image.fromarray(arr.astype("uint8"), "RGBA")


def rounded_mask(box, r, size=(S, S)):
    m = Image.new("L", size, 0)
    ImageDraw.Draw(m).rounded_rectangle(box, r, fill=255)
    return m


def sparkle(draw, cx, cy, r, fill):
    """Czteroramienna gwiazdka (wklesle boki)."""
    k = r * 0.16
    pts = [(cx, cy - r), (cx + k, cy - k), (cx + r, cy), (cx + k, cy + k),
           (cx, cy + r), (cx - k, cy + k), (cx - r, cy), (cx - k, cy - k)]
    draw.polygon(pts, fill=fill)


# 1. tlo: ciemny kafel z gradientem
img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
bg = gradient(S, S, "#1e1b4b", "#6d28d9")
img.paste(bg, (0, 0), rounded_mask((24, 24, S - 24, S - 24), 220))

# 2. biala ramka zdjecia (lekko obrocona nie - prosta, czytelna w malych rozmiarach)
fx0, fy0, fx1, fy1 = 150, 200, 874, 824
frame = Image.new("RGBA", (S, S), (0, 0, 0, 0))
shadow = Image.new("RGBA", (S, S), (0, 0, 0, 0))
ImageDraw.Draw(shadow).rounded_rectangle((fx0 + 8, fy0 + 26, fx1 + 8, fy1 + 26), 64, fill=(0, 0, 0, 120))
img = Image.alpha_composite(img, shadow.filter(ImageFilter.GaussianBlur(26)))
ImageDraw.Draw(frame).rounded_rectangle((fx0, fy0, fx1, fy1), 64, fill=hexc("#f8fafc"))
img = Image.alpha_composite(img, frame)

# 3. wnetrze zdjecia: niebo (zachod slonca), slonce, gory
b = 34  # grubosc bialej ramki
ix0, iy0, ix1, iy1 = fx0 + b, fy0 + b, fx1 - b, fy1 - b
iw, ih = ix1 - ix0, iy1 - iy0
photo = gradient(iw, ih, "#f472b6", "#fbbf24", diagonal=False)  # rozowo-bursztynowe niebo
d = ImageDraw.Draw(photo)
sun_cx, sun_cy, sun_r = int(iw * 0.34), int(ih * 0.56), int(ih * 0.17)
glow = Image.new("RGBA", photo.size, (0, 0, 0, 0))
ImageDraw.Draw(glow).ellipse((sun_cx - sun_r * 2, sun_cy - sun_r * 2, sun_cx + sun_r * 2, sun_cy + sun_r * 2), fill=(255, 246, 200, 120))
photo = Image.alpha_composite(photo, glow.filter(ImageFilter.GaussianBlur(40)))
d = ImageDraw.Draw(photo)
d.ellipse((sun_cx - sun_r, sun_cy - sun_r, sun_cx + sun_r, sun_cy + sun_r), fill=hexc("#fff7d6"))
d.polygon([(0, ih), (0, int(ih * 0.70)), (int(iw * 0.26), int(ih * 0.46)), (int(iw * 0.46), int(ih * 0.68)),
           (int(iw * 0.66), int(ih * 0.38)), (iw, int(ih * 0.72)), (iw, ih)], fill=hexc("#4c1d95"))
d.polygon([(0, ih), (0, int(ih * 0.86)), (int(iw * 0.30), int(ih * 0.66)), (int(iw * 0.55), int(ih * 0.88)),
           (int(iw * 0.80), int(ih * 0.64)), (iw, int(ih * 0.84)), (iw, ih)], fill=hexc("#1e1b4b"))
pm = rounded_mask((0, 0, iw, ih), 34, (iw, ih))
img.paste(photo, (ix0, iy0), pm)

# 4. iskra AI w prawym gornym rogu (z poswiata)
gl = Image.new("RGBA", (S, S), (0, 0, 0, 0))
gd = ImageDraw.Draw(gl)
sparkle(gd, 790, 250, 205, (255, 255, 255, 255))
img = Image.alpha_composite(img, gl.filter(ImageFilter.GaussianBlur(22)))
sd = Image.new("RGBA", (S, S), (0, 0, 0, 0))
dd = ImageDraw.Draw(sd)
sparkle(dd, 790, 250, 170, hexc("#ffffff"))
sparkle(dd, 905, 420, 62, hexc("#fde68a"))
sparkle(dd, 640, 150, 48, hexc("#c4b5fd"))
img = Image.alpha_composite(img, sd)

# 5. zapis
sizes = [16, 24, 32, 48, 64, 128, 256]
img.resize((512, 512), Image.LANCZOS).save(HERE / "icon.png")
img.resize((256, 256), Image.LANCZOS).save(HERE / "icon.ico", format="ICO",
                                            sizes=[(s, s) for s in sizes])
print("zapisano:", HERE / "icon.ico", HERE / "icon.png")
