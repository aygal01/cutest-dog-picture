#!/usr/bin/env python3
"""Cutest Dog Picture Showdown — make.fun entry.

Renders one 1024x1024 PNG of a cute golden-retriever puppy wearing a
slightly-too-big chunky knitted scarf, head tilted, watching a butterfly.
Pure standard library: a tiny software rasterizer (ellipses, polygons,
capsules, radial glows) plus a hand-rolled PNG encoder, so the program
runs anywhere with just python3 — no network, no fonts, no Pillow.

Output: $MAKEFUN_OUTPUT_DIR/entry.png (default /output/entry.png).
Deterministic: fixed seed, fixed palette, fixed zlib settings.
"""

import math
import os
import random
import struct
import zlib

W = 1024
H = 1024

# ---------------------------------------------------------------- canvas

class Canvas:
    def __init__(self, w, h):
        self.w = w
        self.h = h
        self.px = bytearray(w * h * 3)

    def blend(self, x, y, color, alpha):
        """Blend one pixel. color is (r, g, b); alpha 0..1."""
        if alpha <= 0.0 or x < 0 or y < 0 or x >= self.w or y >= self.h:
            return
        i = (y * self.w + x) * 3
        if alpha >= 1.0:
            self.px[i] = color[0]
            self.px[i + 1] = color[1]
            self.px[i + 2] = color[2]
            return
        inv = 1.0 - alpha
        self.px[i] = int(self.px[i] * inv + color[0] * alpha + 0.5)
        self.px[i + 1] = int(self.px[i + 1] * inv + color[1] * alpha + 0.5)
        self.px[i + 2] = int(self.px[i + 2] * inv + color[2] * alpha + 0.5)

    def fill_vertical_gradient(self, stops):
        """stops: list of (y_fraction, (r, g, b)) sorted by y."""
        for y in range(self.h):
            t = y / (self.h - 1)
            for k in range(len(stops) - 1):
                y0, c0 = stops[k]
                y1, c1 = stops[k + 1]
                if y0 <= t <= y1:
                    f = 0.0 if y1 == y0 else (t - y0) / (y1 - y0)
                    r = int(c0[0] + (c1[0] - c0[0]) * f + 0.5)
                    g = int(c0[1] + (c1[1] - c0[1]) * f + 0.5)
                    b = int(c0[2] + (c1[2] - c0[2]) * f + 0.5)
                    break
            else:
                r, g, b = stops[-1][1]
            base = y * self.w * 3
            row = bytes((r, g, b)) * self.w
            self.px[base:base + self.w * 3] = row

    def ellipse(self, cx, cy, rx, ry, color, alpha=1.0, rot=0.0, soft=None):
        """Filled ellipse with a soft anti-aliased edge. rot in degrees.

        The edge transition is ~1.5 px wide and the bounding box covers
        it, so the visible shape is the ellipse itself, not its box.
        """
        a = math.radians(rot)
        ca, sa = math.cos(a), math.sin(a)
        if soft is None:
            soft = max(rx, ry) / 1.5
        m = int(max(rx, ry) / soft) + 3
        x0 = max(0, int(cx - rx - m))
        x1 = min(self.w - 1, int(cx + rx + m))
        y0 = max(0, int(cy - ry - m))
        y1 = min(self.h - 1, int(cy + ry + m))
        for y in range(y0, y1 + 1):
            dy = y - cy
            for x in range(x0, x1 + 1):
                dx = x - cx
                # rotate point back into ellipse space
                lx = dx * ca + dy * sa
                ly = -dx * sa + dy * ca
                d = math.sqrt((lx / rx) ** 2 + (ly / ry) ** 2)
                cov = 1.0 - (d - 1.0) * soft
                if cov <= 0.0:
                    continue
                if cov > 1.0:
                    cov = 1.0
                self.blend(x, y, color, alpha * cov)

    def glow(self, cx, cy, rx, ry, color, alpha=1.0, rot=0.0):
        """Soft radial glow: full strength at centre, fading to 0 at edge."""
        a = math.radians(rot)
        ca, sa = math.cos(a), math.sin(a)
        x0 = max(0, int(cx - rx - 2))
        x1 = min(self.w - 1, int(cx + rx + 2))
        y0 = max(0, int(cy - ry - 2))
        y1 = min(self.h - 1, int(cy + ry + 2))
        for y in range(y0, y1 + 1):
            dy = y - cy
            for x in range(x0, x1 + 1):
                dx = x - cx
                lx = dx * ca + dy * sa
                ly = -dx * sa + dy * ca
                d2 = (lx / rx) ** 2 + (ly / ry) ** 2
                if d2 >= 1.0:
                    continue
                fall = (1.0 - d2) ** 1.6
                self.blend(x, y, color, alpha * fall)

    def capsule(self, x0, y0, x1, y1, width, color, alpha=1.0):
        """Thick round-capped line segment."""
        r = width / 2.0
        dx, dy = x1 - x0, y1 - y0
        length = math.hypot(dx, dy)
        if length < 1e-6:
            self.ellipse(x0, y0, r, r, color, alpha)
            return
        ux, uy = dx / length, dy / length
        px, py = -uy, ux
        bx0 = max(0, int(min(x0, x1) - r - 2))
        bx1 = min(self.w - 1, int(max(x0, x1) + r + 2))
        by0 = max(0, int(min(y0, y1) - r - 2))
        by1 = min(self.h - 1, int(max(y0, y1) + r + 2))
        for y in range(by0, by1 + 1):
            for x in range(bx0, bx1 + 1):
                # distance from point to segment
                vx, vy = x - x0, y - y0
                t = vx * ux + vy * uy
                t = 0.0 if t < 0.0 else (length if t > length else t)
                cx, cy = x0 + ux * t, y0 + uy * t
                d = math.hypot(x - cx, y - cy)
                cov = 1.0 - (d - r) * 1.5
                if cov <= 0.0:
                    continue
                if cov > 1.0:
                    cov = 1.0
                self.blend(x, y, color, alpha * cov)

    def polygon(self, points, color, alpha=1.0, soft=1.5):
        """Filled polygon with a soft edge (point-in-polygon + edge distance)."""
        xs = [p[0] for p in points]
        ys = [p[1] for p in points]
        x0 = max(0, int(min(xs) - 3))
        x1 = min(self.w - 1, int(max(xs) + 3))
        y0 = max(0, int(min(ys) - 3))
        y1 = min(self.h - 1, int(max(ys) + 3))
        n = len(points)
        edges = [(points[i], points[(i + 1) % n]) for i in range(n)]
        for y in range(y0, y1 + 1):
            for x in range(x0, x1 + 1):
                inside = False
                j = n - 1
                for i in range(n):
                    xi, yi = points[i]
                    xj, yj = points[j]
                    if ((yi > y) != (yj > y)) and (
                        x < (xj - xi) * (y - yi) / (yj - yi) + xi
                    ):
                        inside = not inside
                    j = i
                if not inside:
                    continue
                # distance to nearest edge for the soft rim
                md = 1e9
                for (ax, ay), (bx, by) in edges:
                    vx, vy = bx - ax, by - ay
                    ll = vx * vx + vy * vy
                    t = 0.0 if ll == 0 else ((x - ax) * vx + (y - ay) * vy) / ll
                    t = 0.0 if t < 0.0 else (1.0 if t > 1.0 else t)
                    d = math.hypot(x - (ax + vx * t), y - (ay + vy * t))
                    if d < md:
                        md = d
                cov = 1.0 - (0.75 - md) * soft if md < 0.75 else 1.0
                if cov <= 0.0:
                    continue
                if cov > 1.0:
                    cov = 1.0
                self.blend(x, y, color, alpha * cov)


# ---------------------------------------------------------------- PNG

def _png_chunk(kind, data):
    chunk = struct.pack(">I", len(data)) + kind + data
    crc = zlib.crc32(kind + data) & 0xFFFFFFFF
    return chunk + struct.pack(">I", crc)


def save_png(canvas, path):
    w, h = canvas.w, canvas.h
    ihdr = struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)
    raw = bytearray()
    stride = w * 3
    for y in range(h):
        raw.append(0)  # filter: none
        raw += canvas.px[y * stride:(y + 1) * stride]
    png = (
        b"\x89PNG\r\n\x1a\n"
        + _png_chunk(b"IHDR", ihdr)
        + _png_chunk(b"IDAT", zlib.compress(bytes(raw), 9))
        + _png_chunk(b"IEND", b"")
    )
    with open(path, "wb") as f:
        f.write(png)
    return len(png)


# ---------------------------------------------------------------- palette

CREAM = (250, 238, 214)
PEACH_TOP = (247, 214, 164)
PEACH_BOT = (240, 196, 138)
FUR = (232, 169, 79)
FUR_LIGHT = (244, 196, 124)
FUR_DARK = (196, 128, 46)
EAR_DARK = (178, 110, 38)
MUZZLE = (250, 228, 192)
NOSE = (43, 29, 22)
EYE = (36, 24, 17)
TONGUE = (232, 122, 138)
MOUTH = (90, 46, 40)
SCARF = (217, 95, 67)
SCARF_DARK = (178, 68, 47)
SCARF_CREAM = (244, 228, 198)
BLUSH = (240, 150, 130)


# ---------------------------------------------------------------- helpers

def rot_point(px, py, angle_deg, cx, cy):
    """Rotate (px, py) around (cx, cy) by angle_deg degrees."""
    a = math.radians(angle_deg)
    ca, sa = math.cos(a), math.sin(a)
    dx, dy = px - cx, py - cy
    return (cx + dx * ca - dy * sa, cy + dx * sa + dy * ca)


def draw_background(c):
    c.fill_vertical_gradient([
        (0.0, PEACH_TOP),
        (0.45, (250, 226, 182)),
        (1.0, PEACH_BOT),
    ])
    rng = random.Random(20261201)
    # soft bokeh dots, deterministic
    bokeh = [
        (150, 170, 46, (255, 244, 220), 0.20),
        (880, 130, 60, (255, 244, 220), 0.16),
        (940, 420, 34, (246, 178, 107), 0.20),
        (80, 520, 40, (255, 244, 220), 0.14),
        (120, 850, 55, (246, 178, 107), 0.16),
        (920, 830, 44, (255, 244, 220), 0.14),
        (700, 90, 28, (246, 178, 107), 0.18),
        (300, 60, 24, (255, 244, 220), 0.18),
        (60, 300, 26, (246, 178, 107), 0.14),
        (980, 640, 30, (255, 244, 220), 0.12),
    ]
    for (x, y, r, col, a) in bokeh:
        c.glow(x, y, r, r, col, a)
    # warm glow behind the puppy's head
    c.glow(512, 480, 430, 400, (255, 246, 224), 0.55)
    # gentle vignette: darken the corners a touch
    for (x, y, r, a) in [
        (0, 0, 320, 0.10), (1024, 0, 320, 0.10),
        (0, 1024, 340, 0.12), (1024, 1024, 340, 0.12),
    ]:
        c.glow(x, y, r, r, (150, 90, 40), a)


def draw_ears(c, tilt):
    """Floppy ears, drawn behind the head."""
    # left ear (viewer's left), hanging down beside the head
    c.ellipse(268, 520, 92, 215, EAR_DARK, 1.0, rot=18)
    c.ellipse(268, 520, 72, 190, FUR_DARK, 1.0, rot=18)
    c.ellipse(288, 540, 46, 150, (206, 142, 60), 1.0, rot=18)
    # right ear
    c.ellipse(756, 520, 92, 215, EAR_DARK, 1.0, rot=-18)
    c.ellipse(756, 520, 72, 190, FUR_DARK, 1.0, rot=-18)
    c.ellipse(736, 540, 46, 150, (206, 142, 60), 1.0, rot=-18)


def draw_head(c, tilt):
    """Head, muzzle, forehead tuft."""
    hx, hy = 512, 470
    # main head — a wide soft ellipse, slightly tilted
    c.ellipse(hx, hy, 296, 282, FUR, 1.0, rot=tilt)
    # lighter top-of-head light
    c.ellipse(hx - 18, hy - 120, 210, 130, FUR_LIGHT, 0.38, rot=tilt)
    # cheek puffs, left and right
    c.ellipse(330, 560, 128, 118, FUR, 1.0, rot=tilt)
    c.ellipse(694, 560, 128, 118, FUR, 1.0, rot=tilt)
    # forehead tuft: three little spikes of lighter fur
    for (tx, ty, tr) in [(470, 218, -18), (512, 200, 0), (554, 218, 18)]:
        x, y = rot_point(tx, ty, tilt, hx, hy)
        c.ellipse(x, y, 34, 52, FUR_LIGHT, 1.0, rot=tr + tilt)
    # muzzle — cream patch low on the face
    mx, my = rot_point(512, 585, tilt, hx, hy)
    c.ellipse(mx, my, 158, 108, MUZZLE, 1.0, rot=tilt)
    # chin shadow under the muzzle
    c.ellipse(mx, my + 92, 90, 34, (226, 186, 130), 0.5, rot=tilt)


def draw_eye(c, ex, ey, tilt):
    """One big glossy puppy eye with catchlights."""
    # soft socket shadow
    c.ellipse(ex, ey - 6, 62, 58, (214, 148, 66), 0.55, rot=tilt)
    # eyeball: deep warm brown, almost black
    c.ellipse(ex, ey, 52, 56, EYE, 1.0, rot=tilt)
    # iris glow: warm brown ring inside
    c.ellipse(ex, ey + 2, 40, 44, (84, 52, 26), 1.0, rot=tilt)
    # pupil
    c.ellipse(ex, ey + 2, 24, 27, (16, 10, 7), 1.0, rot=tilt)
    # big main catchlight — the sparkle that sells the cuteness
    c.ellipse(ex - 16, ey - 18, 13, 15, (255, 255, 255), 0.95, rot=tilt)
    # small secondary catchlight
    c.ellipse(ex + 16, ey + 14, 6, 7, (255, 250, 235), 0.85, rot=tilt)
    # upper lid line, darker fur above the eye
    c.capsule(ex - 48, ey - 46, ex + 48, ey - 46, 10, FUR_DARK, 0.55)
    # happy lower lid crease
    c.capsule(ex - 34, ey + 52, ex + 34, ey + 52, 7, (196, 128, 46), 0.35)


def draw_face(c, tilt):
    hx, hy = 512, 470
    # eyes — big, high on the face, looking slightly up
    le = rot_point(408, 428, tilt, hx, hy)
    re = rot_point(616, 428, tilt, hx, hy)
    draw_eye(c, le[0], le[1], tilt)
    draw_eye(c, re[0], re[1], tilt)
    # eyebrows: two soft light arcs that lift the expression
    for (bx, by) in [(408, 352), (616, 352)]:
        x, y = rot_point(bx, by, tilt, hx, hy)
        c.capsule(x - 34, y + 8, x, y - 6, 12, FUR_LIGHT, 0.8)
        c.capsule(x, y - 6, x + 34, y + 8, 12, FUR_LIGHT, 0.8)
    # nose — big soft dark nose, slightly tilted with the head
    nx, ny = rot_point(512, 512, tilt, hx, hy)
    c.ellipse(nx, ny, 64, 44, NOSE, 1.0, rot=tilt)
    c.ellipse(nx - 14, ny - 12, 20, 12, (120, 90, 80), 0.7, rot=tilt)
    c.ellipse(nx - 26, ny - 16, 9, 6, (255, 255, 255), 0.9, rot=tilt)
    # nose bridge highlight, short and soft
    c.capsule(nx, ny - 22, nx, ny - 8, 7, (244, 196, 124), 0.3)
    # philtrum line down from the nose
    c.capsule(nx, ny + 40, nx, ny + 66, 6, (150, 100, 60), 0.6)
    # open happy mouth + tongue — wide flat smile, tongue lolling out
    mx, my = rot_point(512, 610, tilt, hx, hy)
    c.ellipse(mx, my, 88, 46, MOUTH, 1.0, rot=tilt)
    # tongue lolling out of the mouth
    tx, ty = rot_point(512, 632, tilt, hx, hy)
    c.ellipse(tx, ty, 48, 36, TONGUE, 1.0, rot=tilt)
    c.ellipse(tx, ty - 6, 38, 26, (240, 146, 160), 1.0, rot=tilt)
    # tongue centre line
    c.capsule(tx, ty - 26, tx, ty + 22, 5, (196, 96, 112), 0.7)
    # smile creases at the mouth corners
    for sx in (-82, 82):
        x, y = rot_point(512 + sx, 606, tilt, hx, hy)
        c.capsule(x, y - 6, x + (10 if sx < 0 else -10), y + 14, 6,
                  (150, 100, 60), 0.55)
    # blush on both cheeks
    for (bx, by) in [(352, 540), (672, 540)]:
        x, y = rot_point(bx, by, tilt, hx, hy)
        c.glow(x, y, 52, 36, BLUSH, 0.38, rot=tilt)


def draw_scarf(c):
    """Chunky knitted scarf, slightly too big, wrapped round the neck."""
    # neck fur peeking above the scarf
    c.ellipse(512, 800, 240, 90, FUR, 1.0)
    c.ellipse(512, 812, 200, 70, FUR_LIGHT, 0.5)
    # main band across the lower frame
    c.ellipse(512, 872, 330, 66, SCARF_DARK, 1.0)
    c.ellipse(512, 866, 330, 60, SCARF, 1.0)
    # knit ribs: vertical darker stripes along the band (kept inside it)
    for x in range(210, 816, 34):
        c.capsule(x, 838, x, 894, 10, SCARF_DARK, 0.45)
    # cream accent stripes
    for x in (300, 512, 724):
        c.capsule(x, 838, x, 894, 12, SCARF_CREAM, 0.55)
    # stitch dots between ribs
    rng = random.Random(7)
    for x in range(226, 800, 34):
        for y in (852, 872, 890):
            c.ellipse(x, y + rng.randint(-2, 2), 4, 4, SCARF_DARK, 0.5)
    # knot on the puppy's left side
    c.ellipse(692, 862, 54, 46, SCARF_DARK, 1.0)
    c.ellipse(692, 860, 46, 40, SCARF, 1.0)
    c.ellipse(692, 860, 26, 20, (232, 118, 92), 0.8)
    # hanging tail, draping down to the bottom edge
    c.ellipse(730, 936, 50, 84, SCARF_DARK, 1.0)
    c.ellipse(730, 932, 44, 78, SCARF, 1.0)
    for x in range(694, 768, 28):
        c.capsule(x, 880, x, 994, 9, SCARF_DARK, 0.4)
    c.capsule(730, 882, 730, 990, 11, SCARF_CREAM, 0.5)
    # fringe at the tail's end
    for i, x in enumerate(range(694, 768, 17)):
        c.capsule(x, 998, x + (4 if i % 2 else -4), 1024, 7, SCARF, 0.95)


def draw_butterfly(c):
    """A small soft butterfly the puppy is watching, upper right."""
    bx, by = 812, 196
    # wings — upper pair bigger, lower pair smaller
    c.ellipse(bx - 26, by - 18, 30, 22, (242, 160, 61), 0.95, rot=-28)
    c.ellipse(bx + 26, by - 18, 30, 22, (242, 160, 61), 0.95, rot=28)
    c.ellipse(bx - 20, by + 14, 20, 15, (232, 138, 50), 0.95, rot=-18)
    c.ellipse(bx + 20, by + 14, 20, 15, (232, 138, 50), 0.95, rot=18)
    # wing spots
    c.ellipse(bx - 26, by - 18, 12, 9, (255, 226, 160), 0.8, rot=-28)
    c.ellipse(bx + 26, by - 18, 12, 9, (255, 226, 160), 0.8, rot=28)
    # body + antennae
    c.ellipse(bx, by, 7, 20, (70, 44, 26), 1.0)
    c.capsule(bx - 2, by - 18, bx - 14, by - 34, 4, (70, 44, 26), 0.9)
    c.capsule(bx + 2, by - 18, bx + 14, by - 34, 4, (70, 44, 26), 0.9)
    # soft motion shimmer behind it
    c.glow(bx, by, 58, 48, (255, 244, 210), 0.25)


def draw_fur_strokes(c, tilt):
    """Deterministic wispy fur strokes along the head and ear edges."""
    rng = random.Random(99)
    hx, hy = 512, 470
    strokes = []
    # strokes fanning off the head outline, top and sides
    for ang in range(-160, 161, 12):
        a = math.radians(ang)
        x = hx + math.cos(a) * 292
        y = hy + math.sin(a) * 278
        strokes.append((x, y, ang))
    for (x, y, ang) in strokes:
        if rng.random() < 0.45:
            continue
        x, y = rot_point(x, y, tilt, hx, hy)
        a = math.radians(ang + tilt + rng.uniform(-14, 14))
        ln = rng.uniform(14, 30)
        x2 = x + math.cos(a) * ln
        y2 = y + math.sin(a) * ln
        col = FUR_LIGHT if rng.random() < 0.6 else FUR_DARK
        c.capsule(x, y, x2, y2, rng.uniform(4, 7), col, 0.55)
    # a few cheek wisps
    for (x, y, dx, dy) in [
        (330, 640, -26, 12), (694, 640, 26, 12),
        (360, 668, -20, 16), (664, 668, 20, 16),
    ]:
        x, y = rot_point(x, y, tilt, hx, hy)
        c.capsule(x, y, x + dx, y + dy, 6, FUR_DARK, 0.4)


def render():
    c = Canvas(W, H)
    tilt = -6.0  # head tilted, listening to the butterfly
    draw_background(c)
    draw_butterfly(c)
    draw_ears(c, tilt)
    draw_head(c, tilt)
    draw_face(c, tilt)
    draw_fur_strokes(c, tilt)
    draw_scarf(c)
    # final warm light wash, top-left
    c.glow(300, 180, 420, 320, (255, 240, 200), 0.14)
    return c


def main():
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR") or "/output"
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, "entry.png")
    canvas = render()
    size = save_png(canvas, path)
    print(f"wrote {path} ({canvas.w}x{canvas.h}, {size} bytes)")


if __name__ == "__main__":
    main()
