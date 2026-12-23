# -*- coding: utf-8 -*-
"""Quantum Proxy tek seferlik görsel varlık üreticisi (yalnızca bu araç Pillow kullanır)."""

import math
from pathlib import Path
from PIL import Image, ImageDraw, ImageFilter

ROOT_DIR = Path(__file__).resolve().parent.parent
ASSETS_DIR = ROOT_DIR / "assets"
SOURCE_PATH = ASSETS_DIR / "logo_kaynak.png"

BG_R, BG_G, BG_B = 13.0, 17.0, 26.0
LOGO_SIZES = (32, 40, 64, 128, 256, 512)
ICO_SIZES = [(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]


def _smoothstep(edge0: float, edge1: float, val: float) -> float:
    t = max(0.0, min(1.0, (val - edge0) / max(1e-6, edge1 - edge0)))
    return t * t * (3.0 - 2.0 * t)


def remove_dark_background(src: Image.Image) -> Image.Image:
    """Koyu lacivert zemini koyu hale bırakmadan saydam alfa kanalına dönüştürür."""
    work = src.convert("RGB").resize((1024, 1024), Image.Resampling.LANCZOS)
    w, h = work.size
    px = work.load()
    out = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    opx = out.load()

    for y in range(h):
        for x in range(w):
            r, g, b = px[x, y]
            dist = math.sqrt((r - BG_R) ** 2 + (g - BG_G) ** 2 + (b - BG_B) ** 2)
            sat = max(r, g, b) - min(r, g, b)
            metric = dist + sat * 0.35
            alpha_f = _smoothstep(26.0, 72.0, metric)
            a = int(round(alpha_f * 255))
            if a <= 3:
                continue
            if alpha_f < 0.99:
                # Kenar parlamalarını koyu arka plandan ayır (koyu hale önlenir)
                inv = 1.0 / max(0.28, alpha_f)
                nr = max(0, min(255, int(round((r - BG_R * (1.0 - alpha_f)) * inv))))
                ng = max(0, min(255, int(round((g - BG_G * (1.0 - alpha_f)) * inv))))
                nb = max(0, min(255, int(round((b - BG_B * (1.0 - alpha_f)) * inv))))
                opx[x, y] = (nr, ng, nb, a)
            else:
                opx[x, y] = (r, g, b, 255)

    # Yalnızca belirgin (alpha >= 60) piksellere göre sıkı merkezleme yap
    alpha_mask = out.getchannel("A").point(lambda v: 255 if v >= 60 else 0)
    bbox = alpha_mask.getbbox()
    if bbox:
        pad_crop = 16
        x0 = max(0, bbox[0] - pad_crop)
        y0 = max(0, bbox[1] - pad_crop)
        x1 = min(w, bbox[2] + pad_crop)
        y1 = min(h, bbox[3] + pad_crop)
        cropped = out.crop((x0, y0, x1, y1))
        side = max(cropped.width, cropped.height)
        pad = int(round(side * 0.06))
        canvas_side = side + pad * 2
        centered = Image.new("RGBA", (canvas_side, canvas_side), (0, 0, 0, 0))
        ox = (canvas_side - cropped.width) // 2
        oy = (canvas_side - cropped.height) // 2
        centered.paste(cropped, (ox, oy), cropped)
        return centered
    return out


def generate_logos(clean_rgba: Image.Image):
    """Saydam PNG boyutlarını (32..512) ve çok boyutlu uygulama.ico dosyasını üretir."""
    for sz in LOGO_SIZES:
        resized = clean_rgba.resize((sz, sz), Image.Resampling.LANCZOS)
        resized.save(ASSETS_DIR / f"logo_{sz}.png", format="PNG", optimize=True)

    ico_base = clean_rgba.resize((256, 256), Image.Resampling.LANCZOS)
    ico_base.save(ASSETS_DIR / "uygulama.ico", format="ICO", sizes=ICO_SIZES)

    # Web ön yüzü için saydam logoları web/assets/ klasörüne de kopyala
    web_assets = ROOT_DIR / "web" / "assets"
    web_assets.mkdir(parents=True, exist_ok=True)
    for sz in (64, 256):
        (web_assets / f"logo_{sz}.png").write_bytes((ASSETS_DIR / f"logo_{sz}.png").read_bytes())


def generate_splash_frames(clean_rgba: Image.Image):
    """Splash açılış/nefes alma/çekilme animasyonu için önceden hesaplı hafif kareler üretir."""
    frames_dir = ASSETS_DIR / "splash_frames"
    frames_dir.mkdir(parents=True, exist_ok=True)
    # 6 giriş karesi (216 px -> 256 px, alfa 0.15 -> 1.0)
    for i in range(6):
        t = i / 5.0
        sz = int(round(216 + 40 * t))
        alpha_scale = 0.15 + 0.85 * t
        im = clean_rgba.resize((sz, sz), Image.Resampling.LANCZOS)
        a = im.getchannel("A").point(lambda v, s=alpha_scale: int(v * s))
        im.putalpha(a)
        im.save(frames_dir / f"intro_{i}.png", format="PNG", optimize=True)

    # 6 nefes alma karesi (248 px <-> 262 px)
    for i in range(6):
        phase = (math.sin(2.0 * math.pi * i / 6.0) + 1.0) / 2.0
        sz = int(round(248 + 14 * phase))
        im = clean_rgba.resize((sz, sz), Image.Resampling.LANCZOS)
        im.save(frames_dir / f"breath_{i}.png", format="PNG", optimize=True)

    # 5 çıkış karesi (256 px -> 284 px, alfa 0.85 -> 0.08)
    for i in range(5):
        t = (i + 1) / 5.0
        sz = int(round(256 + 28 * t))
        alpha_scale = max(0.06, 1.0 - t * 0.92)
        im = clean_rgba.resize((sz, sz), Image.Resampling.LANCZOS)
        a = im.getchannel("A").point(lambda v, s=alpha_scale: int(v * s))
        im.putalpha(a)
        im.save(frames_dir / f"outro_{i}.png", format="PNG", optimize=True)


def generate_splash_background(width: int = 760, height: int = 460):
    """Logo renklerinde (cyan, mavi, mor) bulanık aurora açılış arka planı üretir."""
    base = Image.new("RGBA", (width, height), (10, 16, 25, 255))
    draw_bg = ImageDraw.Draw(base)
    for y in range(height):
        t = y / max(1, height - 1)
        r = int(10 + (14 - 10) * t)
        g = int(16 + (20 - 16) * t)
        b = int(25 + (36 - 25) * t)
        draw_bg.line([(0, y), (width, y)], fill=(r, g, b, 255))

    glow = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    dg = ImageDraw.Draw(glow)
    dg.ellipse((-110, -130, 390, 290), fill=(53, 186, 219, 138))
    dg.ellipse((170, -100, 610, 260), fill=(47, 107, 224, 120))
    dg.ellipse((390, 50, 880, 480), fill=(123, 91, 224, 132))
    dg.ellipse((230, 70, 530, 340), fill=(28, 74, 159, 100))
    dg.ellipse((-90, 240, 320, 540), fill=(96, 71, 182, 90))

    glow = glow.filter(ImageFilter.GaussianBlur(radius=72))
    merged = Image.alpha_composite(base, glow)

    border_layer = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    db = ImageDraw.Draw(border_layer)
    db.rectangle((0, 0, width - 1, height - 1), outline=(120, 150, 255, 62), width=1)
    merged = Image.alpha_composite(merged, border_layer)
    merged.save(ASSETS_DIR / "splash_arka.png", format="PNG", optimize=True)


def generate_mist_layers(width: int = 760, height: int = 460):
    """Açılış animasyonunda sağa-sola çekilen alfa kanallı buğu katmanlarını ve solma karelerini üretir."""
    m1 = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    d1 = ImageDraw.Draw(m1)
    d1.ellipse((-140, -60, 440, 340), fill=(53, 186, 219, 105))
    d1.ellipse((-60, 140, 420, 490), fill=(28, 74, 159, 115))
    d1.ellipse((110, 40, 500, 360), fill=(140, 210, 245, 58))
    m1 = m1.filter(ImageFilter.GaussianBlur(radius=54))
    m1.save(ASSETS_DIR / "sis_1.png", format="PNG", optimize=True)

    m2 = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    d2 = ImageDraw.Draw(m2)
    d2.ellipse((320, -50, 900, 350), fill=(123, 91, 224, 108))
    d2.ellipse((240, 130, 820, 500), fill=(96, 71, 182, 115))
    d2.ellipse((260, 40, 620, 340), fill=(165, 145, 255, 54))
    m2 = m2.filter(ImageFilter.GaussianBlur(radius=54))
    m2.save(ASSETS_DIR / "sis_2.png", format="PNG", optimize=True)

    frames_dir = ASSETS_DIR / "splash_frames"
    frames_dir.mkdir(parents=True, exist_ok=True)
    for idx, scale in enumerate((0.72, 0.45, 0.22)):
        for name, img in (("sis_1", m1), ("sis_2", m2)):
            faded = img.copy()
            faded.putalpha(img.getchannel("A").point(lambda v, s=scale: int(v * s)))
            faded.save(frames_dir / f"{name}_f{idx}.png", format="PNG", optimize=True)


def main():
    ASSETS_DIR.mkdir(parents=True, exist_ok=True)
    if not SOURCE_PATH.exists():
        raise FileNotFoundError(f"Kaynak logo bulunamadı: {SOURCE_PATH}")
    src = Image.open(SOURCE_PATH)
    clean_rgba = remove_dark_background(src)
    generate_logos(clean_rgba)
    generate_splash_frames(clean_rgba)
    generate_splash_background()
    generate_mist_layers()
    print(f"Quantum Proxy varlıkları üretildi -> {ASSETS_DIR}")


if __name__ == "__main__":
    main()
