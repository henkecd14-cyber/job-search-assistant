"""Compose the 1920 hero screenshot inside a macOS-style window on a dark gradient.
No marketing CTAs or buttons — title + caption only.
"""
from pathlib import Path
from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

SRC = Path("/workspace/job-assistant/ui-screenshots/mockup_hero_1920x1080.png")
OUT = Path("/workspace/job-assistant/ui-screenshots/mockup_hero_framed.png")
TITLE = "AI Job Search Command Center"
CAPTION = "Live local build: 431 scanned, 128 passing, 41 high-fit"
FONT_B = "/home/box/.local/share/fonts/Inter-Bold.ttf"
FONT_R = "/home/box/.local/share/fonts/Inter-Regular.ttf"

W_SHOT, H_SHOT = 1920, 1080
CHROME = 40
RADIUS = 12
PAD_X, PAD_TOP, PAD_BOT = 120, 132, 120
# canvas
CW = W_SHOT + PAD_X * 2
CH = PAD_TOP + CHROME + H_SHOT + PAD_BOT


def gradient_bg(w, h):
    img = Image.new("RGB", (w, h))
    px = img.load()
    # subtle dark gradient: deep near-black to slightly lifted slate
    for y in range(h):
        t = y / max(h - 1, 1)
        # top #0B0E14 → mid #12141C → bottom #0E1016, with a faint cool shift
        if t < 0.5:
            u = t * 2
            r = int(11 + (18 - 11) * u)
            g = int(14 + (20 - 14) * u)
            b = int(20 + (28 - 20) * u)
        else:
            u = (t - 0.5) * 2
            r = int(18 + (14 - 18) * u)
            g = int(20 + (16 - 20) * u)
            b = int(28 + (22 - 28) * u)
        for x in range(w):
            # very slight radial lift toward the window
            cx, cy = w / 2, (PAD_TOP + CHROME + H_SHOT / 2)
            dx, dy = (x - cx) / w, (y - cy) / h
            lift = max(0, 1 - (dx * dx * 4 + dy * dy * 3)) * 8
            px[x, y] = (min(255, r + int(lift)), min(255, g + int(lift)), min(255, b + int(lift * 1.1)))
    return img


def round_corners(im, radius):
    mask = Image.new("L", im.size, 0)
    d = ImageDraw.Draw(mask)
    d.rounded_rectangle((0, 0, im.width, im.height), radius=radius, fill=255)
    out = im.convert("RGBA")
    out.putalpha(mask)
    return out


def main():
    shot = Image.open(SRC).convert("RGB")
    if shot.size != (W_SHOT, H_SHOT):
        shot = shot.resize((W_SHOT, H_SHOT), Image.Resampling.LANCZOS)

    canvas = gradient_bg(CW, CH).convert("RGBA")
    win_w, win_h = W_SHOT, H_SHOT + CHROME
    wx, wy = PAD_X, PAD_TOP

    # drop shadow
    shadow = Image.new("RGBA", (CW, CH), (0, 0, 0, 0))
    sd = ImageDraw.Draw(shadow)
    sd.rounded_rectangle((wx, wy + 10, wx + win_w, wy + win_h + 18), radius=RADIUS + 2, fill=(0, 0, 0, 160))
    canvas = Image.alpha_composite(canvas, shadow.filter(ImageFilter.GaussianBlur(28)))

    # window (chrome + shot) as one rounded surface
    window = Image.new("RGBA", (win_w, win_h), (20, 21, 24, 255))
    d = ImageDraw.Draw(window)
    # title bar
    d.rectangle((0, 0, win_w, CHROME), fill=(22, 24, 28, 255))
    d.line((0, CHROME - 1, win_w, CHROME - 1), fill=(38, 40, 46, 255))
    # traffic lights
    colors = [(255, 95, 86), (255, 189, 46), (39, 201, 63)]
    lx = 16
    for c in colors:
        d.ellipse((lx, (CHROME - 12) // 2, lx + 12, (CHROME - 12) // 2 + 12), fill=c)
        lx += 20
    window.paste(shot, (0, CHROME))
    window = round_corners(window, RADIUS)
    canvas.paste(window, (wx, wy), window)

    # hairline around the window
    overlay = Image.new("RGBA", (CW, CH), (0, 0, 0, 0))
    od = ImageDraw.Draw(overlay)
    od.rounded_rectangle((wx, wy, wx + win_w - 1, wy + win_h - 1), radius=RADIUS, outline=(255, 255, 255, 28), width=1)
    canvas = Image.alpha_composite(canvas, overlay)

    draw = ImageDraw.Draw(canvas)
    title_font = ImageFont.truetype(FONT_B, 40)
    cap_font = ImageFont.truetype(FONT_R, 20)

    # title — centered above the window
    tb = draw.textbbox((0, 0), TITLE, font=title_font)
    tw = tb[2] - tb[0]
    tx = (CW - tw) // 2
    ty = 44
    draw.text((tx, ty), TITLE, font=title_font, fill=(248, 250, 252, 255))

    # caption — centered below
    cb = draw.textbbox((0, 0), CAPTION, font=cap_font)
    cw = cb[2] - cb[0]
    cx = (CW - cw) // 2
    cy = wy + win_h + 28
    draw.text((cx, cy), CAPTION, font=cap_font, fill=(203, 213, 225, 255))  # secondary #CBD5E1

    canvas.convert("RGB").save(OUT, "PNG", optimize=True)
    print("wrote", OUT, canvas.size)


if __name__ == "__main__":
    main()
