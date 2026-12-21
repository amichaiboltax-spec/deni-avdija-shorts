"""Step 3: build the 9:16 video (procedural cartoon scenes + synced captions + voice-over).

Look follows the viral-explainer-shorts style bible: a deadpan round-headed mascot with a thick
outline, detailed backgrounds, one light source per scene, blue-violet shadows, warm light,
1-3 word captions at ~70% height, slow camera moves and short dissolves between scenes.
If a scene has `image_path` (e.g. an AI-generated still), it is used as the background instead.
"""
from __future__ import annotations

import math
import random
import subprocess
import urllib.request
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont, features

import config
from pipeline import tts

W, H, FPS = config.WIDTH, config.HEIGHT, config.FPS
OVER = 1.10  # backgrounds are drawn 10% larger so the camera can move
BW, BH = int(W * OVER), int(H * OVER)
OUTLINE = (20, 18, 28)
SHADOW = (58, 75, 133)       # #3a4b85 blue-violet shadow
WARM = (226, 153, 72)        # #e29948
ACCENT = (245, 141, 50)      # #f58d32 - the ball, our "key object" colour
TEAL = (24, 169, 166)
JERSEY = (200, 16, 46)
RAQM = features.check("raqm")
DISSOLVE = int(0.3 * FPS)
GAP = 0.08  # seconds of air between scenes

PALETTES = {  # (top, bottom, light colour)
    "hook": ((7, 15, 98), (49, 50, 143), WARM),
    "scoreboard": ((15, 19, 48), (41, 23, 48), (120, 200, 255)),
    "stat": ((80, 35, 109), (49, 50, 143), WARM),
    "moment": ((16, 45, 142), (80, 35, 109), WARM),
    "quote": ((41, 23, 48), (80, 35, 109), (255, 229, 192)),
    "comparison": ((45, 134, 239), (130, 190, 250), (255, 244, 214)),
    "cta": ((214, 132, 98), (209, 87, 136), (255, 214, 150)),
}


# ---------------------------------------------------------------- fonts & text
def ensure_font() -> Path:
    if not config.FONT_PATH.exists():
        config.FONT_PATH.parent.mkdir(parents=True, exist_ok=True)
        urllib.request.urlretrieve(config.FONT_URL, config.FONT_PATH)
    return config.FONT_PATH


_font_cache: dict = {}


def font(size: int, weight: str = "Black") -> ImageFont.FreeTypeFont:
    key = (size, weight)
    if key not in _font_cache:
        f = ImageFont.truetype(str(ensure_font()), size,
                               layout_engine=ImageFont.Layout.RAQM if RAQM else ImageFont.Layout.BASIC)
        try:
            f.set_variation_by_name(weight)
        except Exception:
            pass
        _font_cache[key] = f
    return _font_cache[key]


def shape(text: str) -> str:
    if RAQM:
        return text
    from bidi import get_display  # fallback bidi when Pillow lacks libraqm
    return get_display(text)


def wrap(text: str, f, max_w: int) -> list[str]:
    words, lines, cur = text.split(), [], ""
    d = ImageDraw.Draw(Image.new("L", (1, 1)))
    for w in words:
        test = f"{cur} {w}".strip()
        if d.textlength(shape(test), font=f) <= max_w or not cur:
            cur = test
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def draw_text(img: Image.Image, center: tuple[int, int], text: str, size: int, fill=(255, 255, 255),
              stroke=OUTLINE, stroke_w: int = 0, max_w: int | None = None, shadow: bool = True,
              weight: str = "Black", line_gap: float = 1.12) -> None:
    if not text:
        return
    f = font(size, weight)
    lines = wrap(text, f, max_w or int(W * 0.86))
    d = ImageDraw.Draw(img)
    lh = int(size * line_gap)
    y = center[1] - lh * len(lines) // 2
    for line in lines:
        s = shape(line)
        kw = {"direction": "rtl"} if RAQM else {}
        if shadow:
            d.text((center[0] + 6, y + 8), s, font=f, fill=(*SHADOW, 200) if img.mode == "RGBA" else SHADOW,
                   anchor="mt", stroke_width=stroke_w, stroke_fill=SHADOW, **kw)
        d.text((center[0], y), s, font=f, fill=fill, anchor="mt", stroke_width=stroke_w,
               stroke_fill=stroke, **kw)
        y += lh


# ---------------------------------------------------------------- backgrounds
def vgrad(w: int, h: int, top, bottom) -> Image.Image:
    g = Image.new("RGB", (1, 256))
    for y in range(256):
        t = y / 255
        g.putpixel((0, y), tuple(int(top[i] * (1 - t) + bottom[i] * t) for i in range(3)))
    return g.resize((w, h), Image.BILINEAR)


def radial(w: int, h: int, cx: float, cy: float, r: float, color, strength: float) -> Image.Image:
    """Soft light pool as RGBA, drawn at quarter size then upscaled."""
    qw, qh = w // 4, h // 4
    m = Image.new("L", (qw, qh), 0)
    d = ImageDraw.Draw(m)
    steps = 24
    for i in range(steps, 0, -1):
        rr = r / 4 * i / steps
        a = int(255 * strength * (1 - i / steps) ** 1.6)
        d.ellipse((cx / 4 - rr, cy / 4 - rr, cx / 4 + rr, cy / 4 + rr), fill=a)
    m = m.filter(ImageFilter.GaussianBlur(6)).resize((w, h), Image.BILINEAR)
    layer = Image.new("RGBA", (w, h), (*color, 0))
    layer.putalpha(m)
    return layer


def arena_floor(img: Image.Image, horizon: int, day: bool) -> None:
    d = ImageDraw.Draw(img)
    w, h = img.size
    light, dark = ((209, 174, 137), (144, 84, 47)) if day else ((176, 120, 82), (96, 56, 40))
    for y in range(horizon, h):
        t = (y - horizon) / (h - horizon)
        c = tuple(int(dark[i] * (1 - t) + light[i] * t) for i in range(3))
        d.line([(0, y), (w, y)], fill=c)
    vx = w // 2
    for i in range(-14, 15):  # floor planks in one-point perspective
        d.line([(vx + i * 12, horizon), (vx + i * 170, h)], fill=(*[int(v * 0.8) for v in dark],), width=3)
    for k in range(1, 9):
        y = horizon + int((h - horizon) * (k / 9) ** 1.8)
        d.line([(0, y), (w, y)], fill=tuple(int(v * 0.85) for v in light), width=2)
    # painted court lines
    d.arc((vx - 520, horizon + 120, vx + 520, horizon + 620), 0, 180, fill=(245, 240, 230), width=8)
    # crowd silhouettes + bleachers
    rnd = random.Random(7)
    for row in range(5):
        y0 = horizon - 70 - row * 70
        for x in range(-20, w + 40, 46):
            hh = rnd.randint(26, 40)
            col = (24 + row * 6, 22 + row * 5, 60 + row * 10)
            d.ellipse((x, y0 - hh, x + 34, y0 - hh + 34), fill=col)
            d.rounded_rectangle((x - 6, y0 - hh + 28, x + 40, y0 + 10), 14, fill=col)


def background(kind: str, seed: int) -> Image.Image:
    top, bottom, light = PALETTES.get(kind, PALETTES["moment"])
    img = vgrad(BW, BH, top, bottom)
    day = kind == "comparison"
    horizon = int(BH * 0.62)
    if kind == "comparison":
        d = ImageDraw.Draw(img)
        rnd = random.Random(seed)
        for _ in range(5):  # clouds
            x, y = rnd.randint(0, BW), rnd.randint(80, 600)
            for k in range(4):
                d.ellipse((x + k * 60, y - (k % 2) * 30, x + k * 60 + 160, y + 110), fill=(250, 250, 255))
    arena_floor(img, horizon, day)
    img = img.convert("RGBA")
    img.alpha_composite(radial(BW, BH, BW * 0.5, BH * 0.18, BH * 0.85, light, 0.55))   # one light source
    img.alpha_composite(radial(BW, BH, BW * 0.5, BH * 0.72, BW * 0.75, light, 0.35))   # light pool on floor
    vign = Image.new("L", (BW // 4, BH // 4), 0)
    ImageDraw.Draw(vign).rectangle((0, 0, BW // 4, BH // 4), outline=255, width=40)
    vign = vign.filter(ImageFilter.GaussianBlur(40)).resize((BW, BH))
    dark = Image.new("RGBA", (BW, BH), (15, 19, 48, 0))
    dark.putalpha(vign.point(lambda v: int(v * 0.75)))
    img.alpha_composite(dark)
    if kind in ("hook", "moment", "scoreboard"):  # floating light motes
        d = ImageDraw.Draw(img)
        rnd = random.Random(seed)
        for _ in range(60):
            x, y, r = rnd.randint(0, BW), rnd.randint(0, horizon), rnd.randint(2, 6)
            d.ellipse((x - r, y - r, x + r, y + r), fill=(*light, rnd.randint(60, 160)))
    return img


def cover(path: str) -> Image.Image:
    im = Image.open(path).convert("RGBA")
    s = max(BW / im.width, BH / im.height)
    im = im.resize((int(im.width * s) + 1, int(im.height * s) + 1), Image.LANCZOS)
    x, y = (im.width - BW) // 2, (im.height - BH) // 2
    return im.crop((x, y, x + BW, y + BH))


# ---------------------------------------------------------------- mascot
def mascot(face: str = "deadpan", pose: str = "stand", scale: float = 1.0) -> Image.Image:
    """Our own character: big round white head, red bean body, stick limbs, orange ball."""
    S = 2  # draw at 2x for smooth outlines
    w, h = int(520 * scale) * S, int(860 * scale) * S
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    u = w / 520
    ow = int(9 * u)
    cx = w // 2
    # contact shadow
    d.ellipse((cx - 170 * u, h - 60 * u, cx + 170 * u, h - 10 * u), fill=(*SHADOW, 150))
    # legs
    for dx in (-55, 55):
        d.line([(cx + dx * u, 640 * u), (cx + dx * u, 800 * u)], fill=OUTLINE, width=int(14 * u))
        d.line([(cx + dx * u, 800 * u), (cx + (dx + (30 if dx > 0 else -30)) * u, 812 * u)], fill=OUTLINE, width=int(14 * u))
    # body (capsule) with soft shading
    body = (cx - 120 * u, 360 * u, cx + 120 * u, 680 * u)
    d.rounded_rectangle(body, radius=int(110 * u), fill=JERSEY, outline=OUTLINE, width=ow)
    d.rounded_rectangle((cx - 85 * u, 390 * u, cx - 40 * u, 520 * u), radius=int(22 * u), fill=(235, 70, 90))
    d.rectangle((cx - 120 * u + ow, 600 * u, cx + 120 * u - ow, 620 * u), fill=(25, 20, 30))
    draw_num = font(int(110 * u))
    d.text((cx, 470 * u), config.PLAYER_JERSEY, font=draw_num, fill=(255, 255, 255), anchor="mm",
           stroke_width=int(5 * u), stroke_fill=OUTLINE)
    # arms + ball
    if pose == "dunk":
        d.line([(cx + 100 * u, 420 * u), (cx + 190 * u, 180 * u)], fill=OUTLINE, width=int(14 * u))
        d.line([(cx - 100 * u, 420 * u), (cx - 190 * u, 520 * u)], fill=OUTLINE, width=int(14 * u))
        ball = (cx + 140 * u, 60 * u, cx + 270 * u, 190 * u)
        hand = (cx - 215 * u, 495 * u, cx - 165 * u, 545 * u)
    else:
        d.line([(cx + 100 * u, 420 * u), (cx + 200 * u, 560 * u)], fill=OUTLINE, width=int(14 * u))
        d.line([(cx - 100 * u, 420 * u), (cx - 190 * u, 560 * u)], fill=OUTLINE, width=int(14 * u))
        ball = (cx + 160 * u, 500 * u, cx + 300 * u, 640 * u)
        hand = (cx - 215 * u, 535 * u, cx - 165 * u, 585 * u)
    d.ellipse(hand, fill=(255, 255, 255), outline=OUTLINE, width=ow)
    d.ellipse(ball, fill=ACCENT, outline=OUTLINE, width=ow)
    bx, by = (ball[0] + ball[2]) / 2, (ball[1] + ball[3]) / 2
    br = (ball[2] - ball[0]) / 2
    d.line([(ball[0], by), (ball[2], by)], fill=OUTLINE, width=int(5 * u))
    d.line([(bx, ball[1]), (bx, ball[3])], fill=OUTLINE, width=int(5 * u))
    d.arc((bx - br * 1.6, ball[1], bx - br * 0.2, ball[3]), -60, 60, fill=OUTLINE, width=int(5 * u))
    d.arc((bx + br * 0.2, ball[1], bx + br * 1.6, ball[3]), 120, 240, fill=OUTLINE, width=int(5 * u))
    # head: lavender -> white gradient inside a thick outline
    hr = 190 * u
    hc = (cx, 205 * u)
    head = Image.new("RGBA", (int(hr * 2), int(hr * 2)), (0, 0, 0, 0))
    grad = vgrad(int(hr * 2), int(hr * 2), (255, 255, 255), (196, 188, 226)).convert("RGBA")
    mask = Image.new("L", head.size, 0)
    ImageDraw.Draw(mask).ellipse((0, 0, hr * 2 - 1, hr * 2 - 1), fill=255)
    head.paste(grad, (0, 0), mask)
    im.alpha_composite(head, (int(hc[0] - hr), int(hc[1] - hr)))
    d.ellipse((hc[0] - hr, hc[1] - hr, hc[0] + hr, hc[1] + hr), outline=OUTLINE, width=int(11 * u))
    d.ellipse((hc[0] - 120 * u, hc[1] - 150 * u, hc[0] - 40 * u, hc[1] - 100 * u), fill=(255, 255, 255, 200))
    # headband (identity prop)
    d.arc((hc[0] - hr, hc[1] - hr, hc[0] + hr, hc[1] + hr), 200, 340, fill=TEAL, width=int(26 * u))
    # face
    ex, ey, es = 62 * u, hc[1] + 10 * u, 30 * u
    lw = int(9 * u)
    for side in (-1, 1):
        x = hc[0] + side * ex
        if face == "shock":
            d.ellipse((x - es, ey - es, x + es, ey + es), fill=(255, 255, 255), outline=OUTLINE, width=lw)
            d.ellipse((x - 8 * u, ey - 8 * u, x + 8 * u, ey + 8 * u), fill=OUTLINE)
        elif face == "smile":
            d.arc((x - es, ey - es, x + es, ey + es * 0.6), 200, 340, fill=OUTLINE, width=lw)
        elif face == "angry":
            d.ellipse((x - 12 * u, ey - 6 * u, x + 12 * u, ey + 18 * u), fill=OUTLINE)
            d.line([(x - side * es, ey - es), (x + side * es, ey - es * 0.3)], fill=OUTLINE, width=lw)
        else:  # deadpan / smirk: half-closed lids
            d.chord((x - es, ey - es * 0.6, x + es, ey + es * 1.2), 0, 180, fill=OUTLINE)
            d.line([(x - es * 1.1, ey + es * 0.3), (x + es * 1.1, ey + es * 0.3)], fill=OUTLINE, width=lw)
    my = hc[1] + 95 * u
    if face == "shock":
        d.ellipse((hc[0] - 24 * u, my - 20 * u, hc[0] + 24 * u, my + 30 * u), fill=OUTLINE)
    elif face in ("smile",):
        d.arc((hc[0] - 50 * u, my - 40 * u, hc[0] + 50 * u, my + 20 * u), 20, 160, fill=OUTLINE, width=lw)
    elif face == "smirk":
        d.line([(hc[0] - 40 * u, my), (hc[0] + 25 * u, my - 4 * u), (hc[0] + 48 * u, my - 22 * u)], fill=OUTLINE, width=lw)
    elif face == "angry":
        d.rectangle((hc[0] - 48 * u, my - 10 * u, hc[0] + 48 * u, my + 18 * u), fill=(255, 255, 255), outline=OUTLINE, width=lw)
        for k in range(-2, 3):
            d.line([(hc[0] + k * 19 * u, my - 10 * u), (hc[0] + k * 19 * u, my + 18 * u)], fill=OUTLINE, width=int(4 * u))
    else:
        d.line([(hc[0] - 34 * u, my), (hc[0] + 34 * u, my)], fill=OUTLINE, width=lw)
    if face in ("shock", "angry"):  # blue sweat drop
        d.polygon([(hc[0] + hr * 0.75, hc[1] - hr * 0.5), (hc[0] + hr * 0.65, hc[1] - hr * 0.2),
                   (hc[0] + hr * 0.85, hc[1] - hr * 0.2)], fill=(90, 170, 255), outline=OUTLINE)
    return im.resize((w // S, h // S), Image.LANCZOS)


def hoop(img: Image.Image, x: int, y: int, s: float = 1.0) -> None:
    d = ImageDraw.Draw(img)
    d.rectangle((x - 230 * s, y - 330 * s, x + 230 * s, y - 40 * s), fill=(245, 245, 250), outline=OUTLINE, width=10)
    d.rectangle((x - 90 * s, y - 200 * s, x + 90 * s, y - 70 * s), outline=(200, 16, 46), width=9)
    d.line([(x, y - 40 * s), (x, y + 900 * s)], fill=OUTLINE, width=int(26 * s))
    d.ellipse((x - 110 * s, y - 50 * s, x + 110 * s, y - 5 * s), outline=ACCENT, width=14)
    for k in range(-4, 5):
        d.line([(x + k * 25 * s, y - 20 * s), (x + k * 14 * s, y + 120 * s)], fill=(250, 250, 250), width=4)


# ---------------------------------------------------------------- scene composition
def panel(img, box, fill=(15, 19, 48, 215), outline=(255, 255, 255), r=36):
    ImageDraw.Draw(img).rounded_rectangle(box, r, fill=fill, outline=outline, width=8)


OX, OY = (BW - W) // 2, (BH - H) // 2  # frame origin inside the oversized background


def F(x: float, y: float) -> tuple[int, int]:
    """Frame coordinates (0..W, 0..H) -> background coordinates. Keep content in y 0.11H..0.62H."""
    return int(OX + x), int(OY + y)


def compose(scene: dict, game: dict | None, idx: int) -> tuple[Image.Image, Image.Image | None, tuple[int, int]]:
    kind = scene.get("visual_type", "moment")
    sign = scene.get("on_screen_text", "")
    if scene.get("image_path"):
        base = cover(scene["image_path"])
        draw_text(base, F(W / 2, H * 0.14), sign, 92, stroke_w=8)
        return base, None, (0, 0)
    base = background(kind, idx)
    cx = W / 2
    big = str(scene.get("big_number") or "")
    face = scene.get("face") or "deadpan"
    m_scale, pose = 0.62, "stand"
    m_pos = F(cx - 160, H * 0.36)  # mascot occupies ~0.36H..0.64H, captions sit at 0.70H
    if kind == "hook":
        if big:
            base.alpha_composite(radial(BW, BH, *F(cx, H * 0.25), 460, ACCENT, 0.6))
            draw_text(base, F(cx, H * 0.245), big, 300, fill=(255, 236, 200), stroke_w=14)
        draw_text(base, F(cx, H * 0.11), sign, 92, stroke_w=9)
        m_scale, m_pos = 0.7, F(cx - 180, H * 0.33)
    elif kind == "scoreboard" and not (game or {}).get("team"):
        kind = "stat"
    if kind == "scoreboard":
        panel(base, (*F(110, H * 0.12), *F(W - 110, H * 0.33)), fill=(10, 10, 20, 235), outline=(120, 200, 255))
        t, o = (game or {}).get("team", {}), (game or {}).get("opponent", {})
        if t:
            for team, x in ((t, W * 0.70), (o, W * 0.30)):
                draw_text(base, F(x, H * 0.145), team.get("abbr", ""), 84, fill=(120, 200, 255), shadow=False)
                draw_text(base, F(x, H * 0.245), str(team.get("score", "")), 200,
                          fill=(255, 214, 90) if team.get("winner") else (230, 230, 240), shadow=False)
        draw_text(base, F(cx, H * 0.355), sign or big, 84, stroke_w=9)
        m_pos = F(cx - 160, H * 0.40)
        m_scale = 0.55
    if kind == "stat":
        panel(base, (*F(120, H * 0.11), *F(W - 120, H * 0.36)))
        draw_text(base, F(cx, H * 0.18), big, 260, fill=(255, 214, 90), shadow=False, stroke_w=10)
        draw_text(base, F(cx, H * 0.29), sign, 88, stroke_w=8, max_w=W - 300)
        m_scale, m_pos = 0.55, F(cx - 145, H * 0.40)
    elif kind == "moment":
        hoop(base, *F(W * 0.70, H * 0.30), 0.8)
        pose, face = "dunk", face if face != "deadpan" else "smirk"
        m_scale, m_pos = 0.7, F(W * 0.12, H * 0.25)
        draw_text(base, F(cx, H * 0.11), sign, 92, stroke_w=9)
        if big:
            draw_text(base, F(W * 0.25, H * 0.17), big, 180, fill=(255, 214, 90), stroke_w=10)
    elif kind == "quote":
        panel(base, (*F(90, H * 0.11), *F(W - 90, H * 0.37)), fill=(255, 244, 230, 240), outline=OUTLINE)
        x1, y1 = F(cx - 40, H * 0.37)
        ImageDraw.Draw(base).polygon([(x1 - 80, y1 - 4), (x1 + 20, y1 - 4), (x1 - 140, y1 + 90)],
                                     fill=(255, 244, 230, 240), outline=OUTLINE)
        draw_text(base, F(cx, H * 0.15), "”", 180, fill=ACCENT, shadow=False)
        draw_text(base, F(cx, H * 0.27), sign, 80, fill=OUTLINE, shadow=False, max_w=W - 260)
        m_scale, m_pos = 0.55, F(cx - 250, H * 0.41)
    elif kind == "comparison":
        panel(base, (*F(140, H * 0.11), *F(W - 140, H * 0.34)), fill=(255, 255, 255, 230), outline=OUTLINE)
        draw_text(base, F(cx, H * 0.15), "זה כמו...", 76, fill=TEAL, shadow=False)
        draw_text(base, F(cx, H * 0.25), sign, 86, fill=OUTLINE, shadow=False, max_w=W - 320)
        face = face if face != "deadpan" else "smirk"
        m_scale, m_pos = 0.58, F(cx - 150, H * 0.39)
    elif kind == "cta":
        x, y = F(cx, H * 0.27)
        ImageDraw.Draw(base).rounded_rectangle((x - 320, y - 100, x + 320, y + 100), 100,
                                               fill=(220, 30, 40), outline=OUTLINE, width=10)
        draw_text(base, (x, y), "הירשמו", 116, shadow=False)
        draw_text(base, F(cx, H * 0.13), sign, 96, stroke_w=9)
        face = "smile" if face == "deadpan" else face
        m_pos = F(cx - 160, H * 0.37)
    m = mascot(face, pose, m_scale)
    return base, m, m_pos


def caption_chunks(words: list, offset: float) -> list[tuple[float, float, str]]:
    """Group word timings into 1-3 word captions."""
    chunks, cur, start = [], [], None
    for i, (a, b, t) in enumerate(words):
        if not cur:
            start = a
        cur.append(t)
        end_punct = t[-1:] in ".,!?…:;"
        if len(cur) == 3 or end_punct or (len(cur) == 2 and len(" ".join(cur)) > 14) or i == len(words) - 1:
            nxt = words[i + 1][0] if i + 1 < len(words) else b + 0.25
            chunks.append((offset + start, offset + max(b, nxt - 0.02), " ".join(cur).strip(".,;:")))
            cur = []
    return chunks


def caption_image(text: str) -> Image.Image:
    im = Image.new("RGBA", (W, 300), (0, 0, 0, 0))
    size = 112
    while size > 64 and ImageDraw.Draw(im).textlength(shape(text), font=font(size)) > W - 200:
        size -= 6
    tw = ImageDraw.Draw(im).textlength(shape(text), font=font(size))
    pw = min(W - 60, tw + 120)
    ImageDraw.Draw(im).rounded_rectangle((W / 2 - pw / 2, 70, W / 2 + pw / 2, 250), 60, fill=(15, 19, 48, 150))
    draw_text(im, (W // 2, 160), text, size, fill=(255, 255, 255), stroke=OUTLINE, stroke_w=12,
              max_w=W - 120, shadow=True)
    ImageDraw.Draw(im).rounded_rectangle((W // 2 - 70, 262, W // 2 + 70, 276), 7, fill=TEAL)
    return im


# ---------------------------------------------------------------- main entry
def render(short: dict, out_dir: Path, music: Path | None = None) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    audio_dir = out_dir / "audio"
    audio_dir.mkdir(exist_ok=True)
    game = short.get("game")
    scenes = short["scenes"]

    # 1) voice-over per scene, real durations drive the timeline
    t = 0.0
    timeline = []
    for i, sc in enumerate(scenes):
        a = tts.synthesize(sc["voiceover"], audio_dir / f"scene_{i:02d}.mp3")
        # trim the voice's leading/trailing silence using word timings -> tighter pacing
        a["trim_start"] = max(0.0, a["words"][0][0] - 0.04) if a["words"] else 0.0
        a["trim_end"] = min(a["duration"], a["words"][-1][1] + 0.12) if a["words"] else a["duration"]
        a["words"] = [(x - a["trim_start"], y - a["trim_start"], w) for x, y, w in a["words"]]
        dur = a["trim_end"] - a["trim_start"] + GAP + (0.7 if i == len(scenes) - 1 else 0)
        nframes = max(int(round(dur * FPS)), 2)
        timeline.append({"scene": sc, "audio": a, "start": t, "frames": nframes})
        sc["start"], sc["end"] = round(t, 2), round(t + nframes / FPS, 2)
        t += nframes / FPS
    total = t

    # 2) narration track, sample-accurate to the frame grid
    sr = 48000
    pcm = bytearray()
    for item in timeline:
        raw = subprocess.run(["ffmpeg", "-v", "error", "-i", item["audio"]["path"], "-f", "s16le", "-ac", "1",
                              "-ar", str(sr), "-"], capture_output=True, check=True).stdout
        a = item["audio"]
        raw = raw[int(a["trim_start"] * sr) * 2:int(a["trim_end"] * sr) * 2]
        need = int(item["frames"] / FPS * sr) * 2
        pcm += raw[:need] + b"\0" * max(0, need - len(raw))
    narration = audio_dir / "narration.raw"
    narration.write_bytes(bytes(pcm))

    # 3) frames -> silent video
    silent = out_dir / "video_silent.mp4"
    enc = subprocess.Popen(["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
                            "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
                            "-pix_fmt", "yuv420p", str(silent)], stdin=subprocess.PIPE)
    prev_last = None
    thumb = None
    for i, item in enumerate(timeline):
        sc = item["scene"]
        base, m, m_pos = compose(sc, game, i)
        chunks = caption_chunks(item["audio"]["words"], 0.0)
        cap_imgs = [(a, b, caption_image(txt)) for a, b, txt in chunks]
        cam = sc.get("camera") or "push_in"
        n = item["frames"]
        frame = None
        for f in range(n):
            p = f / max(n - 1, 1)
            ease = p * p * (3 - 2 * p)
            z = {"push_in": 1.0 + 0.07 * ease, "pull_out": 1.07 - 0.07 * ease}.get(cam, 1.03)
            cw, ch = W / z, H / z
            cw, ch = min(cw, BW), min(ch, BH)
            pan = {"pan_left": -1, "pan_right": 1}.get(cam, 0) * (BW - cw) / 2 * (ease * 2 - 1)
            x0 = (BW - cw) / 2 + pan
            y0 = (BH - ch) / 2
            box = (int(x0), int(y0), int(x0 + cw), int(y0 + ch))
            fr = base.crop(box)
            if m is not None:
                bob = int(10 * math.sin(2 * math.pi * (item["start"] + f / FPS) * 1.4))
                fr.paste(m, (m_pos[0] - box[0], m_pos[1] - box[1] + bob), m)
            fr = fr.resize((W, H), Image.BILINEAR)
            ts = f / FPS
            for a, b, cimg in cap_imgs:
                if a <= ts < b:
                    fr.alpha_composite(cimg, (0, int(H * 0.70) - 150))
                    break
            rgb = fr.convert("RGB")
            if i == 0 and f == min(10, n - 1):
                thumb = rgb.copy()
            if prev_last is not None and f < DISSOLVE:
                rgb = Image.blend(prev_last, rgb, (f + 1) / (DISSOLVE + 1))
            enc.stdin.write(rgb.tobytes())
            frame = rgb
        prev_last = frame
    enc.stdin.close()
    if enc.wait() != 0:
        raise RuntimeError("ffmpeg video encode failed")

    # 4) mux voice-over (+ optional ducked music), loudness -14 LUFS
    video = out_dir / "short.mp4"
    cmd = ["ffmpeg", "-y", "-v", "error", "-i", str(silent), "-f", "s16le", "-ar", str(sr), "-ac", "1",
           "-i", str(narration)]
    music = music or next(iter(sorted(config.MUSIC_DIR.glob("*.mp3"))), None)
    if music:
        cmd += ["-stream_loop", "-1", "-i", str(music), "-filter_complex",
                f"[2:a]volume={config.MUSIC_VOLUME_DB}dB[m];[1:a][m]amix=inputs=2:duration=first:normalize=0,"
                "loudnorm=I=-14:TP=-1.5:LRA=11[a]", "-map", "0:v", "-map", "[a]"]
    else:
        cmd += ["-af", "loudnorm=I=-14:TP=-1.5:LRA=11", "-map", "0:v", "-map", "1:a"]
    cmd += ["-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-shortest",
            "-movflags", "+faststart", str(video)]
    subprocess.run(cmd, check=True)
    silent.unlink(missing_ok=True)
    narration.unlink(missing_ok=True)

    thumb_path = out_dir / "thumbnail.jpg"
    if thumb is not None:
        tb = thumb.copy().convert("RGBA")
        draw_text(tb, (W // 2, int(H * 0.72)), short.get("thumbnail_text", ""), 140, fill=(255, 214, 90), stroke_w=14)
        tb.convert("RGB").save(thumb_path, quality=90)
    return {"video": str(video), "thumbnail": str(thumb_path), "duration": round(total, 2)}
