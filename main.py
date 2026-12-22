#!/usr/bin/env python3
"""Corgi Astronaut Slurping Ramen in Zero Gravity.

Pure Python 3.13 stdlib. Renders a 1024x1024 scene at 2x supersampling
with a tiny scanline rasterizer, downsamples, and writes a PNG to
/output/entry.png (falling back to ./entry.png outside the sandbox).
"""
import math
import os
import random
import struct
import zlib

W = H = 1024
SS = 2
RW, RH = W * SS, H * SS
buf = bytearray(RW * RH * 3)


def C(hexs):
    return (int(hexs[1:3], 16), int(hexs[3:5], 16), int(hexs[5:7], 16))


def blend_span(y, x0, x1, col, alpha=1.0):
    if y < 0 or y >= RH:
        return
    x0 = max(0, int(x0)); x1 = min(RW - 1, int(x1))
    if x1 < x0:
        return
    base = (y * RW + x0) * 3
    n = x1 - x0 + 1
    if alpha >= 0.999:
        buf[base:base + n * 3] = bytes(col) * n
    else:
        r, g, b = col
        ia = 1.0 - alpha
        for i in range(base, base + n * 3, 3):
            buf[i] = int(buf[i] * ia + r * alpha)
            buf[i + 1] = int(buf[i + 1] * ia + g * alpha)
            buf[i + 2] = int(buf[i + 2] * ia + b * alpha)


def clip_span(y, x0, x1, clip):
    """Intersect span with optional circular clip (cx,cy,r) in canvas units."""
    if clip is None:
        return x0, x1
    cx, cy, r = clip[0] * SS, clip[1] * SS, clip[2] * SS
    dy = y - cy
    if abs(dy) > r:
        return 1, 0
    dx = math.sqrt(r * r - dy * dy)
    return max(x0, cx - dx), min(x1, cx + dx)


def ellipse(cx, cy, rx, ry, col, alpha=1.0, clip=None):
    cx, cy, rx, ry = cx * SS, cy * SS, rx * SS, ry * SS
    for y in range(int(cy - ry), int(cy + ry) + 1):
        t = (y - cy) / ry
        if abs(t) > 1:
            continue
        dx = rx * math.sqrt(1 - t * t)
        x0, x1 = clip_span(y, cx - dx, cx + dx, clip)
        blend_span(y, x0, x1, col, alpha)


def rot_ellipse(cx, cy, rx, ry, deg, col, alpha=1.0, clip=None):
    """Rotated ellipse via per-row quadratic solve."""
    a = math.radians(deg)
    ca, sa = math.cos(a), math.sin(a)
    cx, cy, rx, ry = cx * SS, cy * SS, rx * SS, ry * SS
    ext = math.sqrt((rx * ca) ** 2 + (ry * sa) ** 2)
    exty = math.sqrt((rx * sa) ** 2 + (ry * ca) ** 2)
    # (x' /rx)^2+(y'/ry)^2<=1 with x'=dx*ca+dy*sa, y'=-dx*sa+dy*ca
    A = (ca / rx) ** 2 + (sa / ry) ** 2
    for y in range(int(cy - exty), int(cy + exty) + 1):
        dy = y - cy
        B = 2 * dy * (ca * sa / rx ** 2 - sa * ca / ry ** 2)
        Cc = (dy * sa / rx) ** 2 + (dy * ca / ry) ** 2 - 1
        disc = B * B - 4 * A * Cc
        if disc < 0:
            continue
        sq = math.sqrt(disc)
        x0 = cx + (-B - sq) / (2 * A)
        x1 = cx + (-B + sq) / (2 * A)
        x0, x1 = clip_span(y, x0, x1, clip)
        blend_span(y, x0, x1, col, alpha)


def polygon(pts, col, alpha=1.0, clip=None):
    pts = [(x * SS, y * SS) for x, y in pts]
    ys = [p[1] for p in pts]
    for y in range(int(min(ys)), int(max(ys)) + 1):
        xs = []
        n = len(pts)
        for i in range(n):
            x1, y1 = pts[i]; x2, y2 = pts[(i + 1) % n]
            if (y1 <= y < y2) or (y2 <= y < y1):
                xs.append(x1 + (y - y1) * (x2 - x1) / (y2 - y1))
        xs.sort()
        for i in range(0, len(xs) - 1, 2):
            x0, x1 = clip_span(y, xs[i], xs[i + 1], clip)
            blend_span(y, x0, x1, col, alpha)


def capsule(x1, y1, x2, y2, r, col, alpha=1.0, clip=None):
    """Thick line segment with round caps."""
    x1, y1, x2, y2, r = x1 * SS, y1 * SS, x2 * SS, y2 * SS, r * SS
    dx, dy = x2 - x1, y2 - y1
    L2 = dx * dx + dy * dy or 1.0
    for y in range(int(min(y1, y2) - r), int(max(y1, y2) + r) + 1):
        # solve |p - proj|^2 <= r^2 along the row: sample candidate spans
        # distance from row point (x,y) to segment; use ternary-free approach:
        # check spans from both endpoint circles and the strip.
        spans = []
        for ex, ey in ((x1, y1), (x2, y2)):
            ddy = y - ey
            if abs(ddy) <= r:
                ddx = math.sqrt(r * r - ddy * ddy)
                spans.append((ex - ddx, ex + ddx))
        # strip: points whose projection t in [0,1] and perp distance <= r
        # perp distance = |(x-x1)*dy-(y-y1)*dx|/L ; t=((x-x1)*dx+(y-y1)*dy)/L2
        L = math.sqrt(L2)
        if abs(dy) > 1e-9:
            xa = x1 + ((y - y1) * dx - r * L) / dy
            xb = x1 + ((y - y1) * dx + r * L) / dy
            lo, hi = min(xa, xb), max(xa, xb)
            # clamp by t in [0,1]
            if abs(dx) > 1e-9:
                ta = x1 + (0 * L2 - (y - y1) * dy) / dx
                tb = x1 + (L2 - (y - y1) * dy) / dx
                tlo, thi = min(ta, tb), max(ta, tb)
                lo, hi = max(lo, tlo), min(hi, thi)
            if hi >= lo:
                spans.append((lo, hi))
        elif abs(y - y1) <= r:
            spans.append((min(x1, x2), max(x1, x2)))
        for a, b in spans:
            a, b = clip_span(y, a, b, clip)
            blend_span(y, a, b, col, alpha)


def polyline(pts, r, col, alpha=1.0, clip=None):
    for i in range(len(pts) - 1):
        capsule(pts[i][0], pts[i][1], pts[i + 1][0], pts[i + 1][1], r, col, alpha, clip)
    for x, y in pts:
        ellipse(x, y, r, r, col, alpha, clip)


def bezier(p0, p1, p2, p3, r, col, alpha=1.0, clip=None, steps=60):
    prev = None
    for i in range(steps + 1):
        t = i / steps
        mt = 1 - t
        x = mt**3 * p0[0] + 3 * mt * mt * t * p1[0] + 3 * mt * t * t * p2[0] + t**3 * p3[0]
        y = mt**3 * p0[1] + 3 * mt * mt * t * p1[1] + 3 * mt * t * t * p2[1] + t**3 * p3[1]
        if prev:
            capsule(prev[0], prev[1], x, y, r, col, alpha, clip)
        prev = (x, y)


def arc(cx, cy, r, a0, a1, width, col, alpha=1.0, ry=None):
    ry = r if ry is None else ry
    steps = max(24, int(abs(a1 - a0) * 2))
    prev = None
    for i in range(steps + 1):
        a = math.radians(a0 + (a1 - a0) * i / steps)
        p = (cx + r * math.cos(a), cy + ry * math.sin(a))
        if prev:
            capsule(prev[0], prev[1], p[0], p[1], width / 2, col, alpha)
        prev = p


def ring(cx, cy, r, width, col, alpha=1.0, ry=None):
    arc(cx, cy, r, 0, 360, width, col, alpha, ry)


def sparkle(cx, cy, s, col, alpha=0.95):
    polygon([(cx, cy - s), (cx + s * 0.22, cy - s * 0.22), (cx + s, cy),
             (cx + s * 0.22, cy + s * 0.22), (cx, cy + s),
             (cx - s * 0.22, cy + s * 0.22), (cx - s, cy),
             (cx - s * 0.22, cy - s * 0.22)], col, alpha)


# ---- tiny stroke font (for the cup label) --------------------------------
FONT = {
    'R': [(0, 1), (0, 0), (0.7, 0), (0.85, 0.25), (0.7, 0.5), (0, 0.5), (0.55, 0.5), (0.9, 1)],
    'A': [(0, 1), (0.45, 0), (0.9, 1), (0.68, 0.62), (0.22, 0.62)],
    'M': [(0, 1), (0, 0), (0.45, 0.55), (0.9, 0), (0.9, 1)],
    'E': [(0.85, 0), (0, 0), (0, 0.5), (0.7, 0.5), (0, 0.5), (0, 1), (0.85, 1)],
    'N': [(0, 1), (0, 0), (0.9, 1), (0.9, 0)],
    '!': [(0.45, 0), (0.45, 0.7)],
}


def text(s, x, y, size, col, width=3.2):
    cx = x
    for ch in s:
        if ch in FONT:
            pts = [(cx + px * size * 0.72, y + py * size) for px, py in FONT[ch]]
            polyline(pts, width / 2, col)
            if ch == '!':
                ellipse(cx + 0.45 * size * 0.72, y + size * 0.95, width * 0.75, width * 0.75, col)
        cx += size * 0.86


# ---- palette --------------------------------------------------------------
NAVY = C('#14213d'); NAVY2 = C('#274b73'); WALL = C('#1d3355')
SPACE = C('#070d24'); SPACE2 = C('#122452')
METAL = C('#8fa8bf'); METAL_D = C('#5b7189'); METAL_L = C('#c9d8e6')
EARTH = C('#2f7fd0'); EARTH_D = C('#1c5da8'); LAND = C('#4cb06a'); LAND2 = C('#79c98a')
ORANGE = C('#e88b3a'); ORANGE_D = C('#c96a24'); ORANGE_L = C('#f6a95c')
CREAM = C('#fff4e0'); WHITE = C('#ffffff'); SUIT = C('#f2f5f8'); SUIT_SH = C('#c9d4df')
PINK = C('#f49ac1'); PINK_D = C('#e56ba0'); TONGUE = C('#f27d9d')
DARK = C('#2b2118'); NOODLE = C('#ffd968'); NOODLE_D = C('#eda93c')
BROTH = C('#e07840'); RED = C('#d93b3b'); RED_D = C('#a82626')
CYAN = C('#bfe9ff'); GOLD = C('#ffc93c'); BROWN = C('#8a5a33')


def background():
    for y in range(RH):
        t = y / RH
        col = tuple(int(NAVY2[i] + (NAVY[i] - NAVY2[i]) * t) for i in range(3))
        blend_span(y, 0, RW - 1, col)
    # wall panels + rivets
    for x in (70, 954):
        capsule(x, 0, x, 1024, 3, C('#0f1c33'), 0.55)
    for y in (84, 940):
        capsule(0, y, 1024, y, 3, C('#0f1c33'), 0.45)
    rng = random.Random(7)
    for x in range(46, 1024, 122):
        for y in (46, 978):
            ellipse(x, y, 7, 7, METAL_D)
            ellipse(x - 2, y - 2, 2.6, 2.6, METAL_L)
    for _ in range(46):  # faint wall stars / dust
        x, y = rng.uniform(0, 1024), rng.uniform(0, 1024)
        ellipse(x, y, rng.uniform(1, 2.6), rng.uniform(1, 2.6), CYAN, 0.35)


def porthole():
    cx, cy, r = 528, 402, 372
    # outer ring
    ellipse(cx, cy, r + 26, r + 26, METAL_D)
    ellipse(cx, cy, r + 14, r + 14, METAL)
    ellipse(cx - 6, cy - 8, r + 6, r + 6, METAL_L, 0.55)
    ellipse(cx, cy, r, r, SPACE)
    clip = (cx, cy, r)
    # space gradient glow
    ellipse(cx, cy - 170, r, 250, SPACE2, 0.85, clip)
    ellipse(760, 190, 150, 90, C('#274b8f'), 0.5, clip)
    ellipse(300, 250, 130, 80, C('#3b2a6e'), 0.45, clip)
    rng = random.Random(42)
    for _ in range(150):
        a = rng.uniform(0, 2 * math.pi); d = r * math.sqrt(rng.uniform(0, 1))
        x, y = cx + d * math.cos(a), cy + d * math.sin(a)
        s = rng.uniform(1.2, 3.4)
        ellipse(x, y, s, s, WHITE, rng.uniform(0.5, 1.0), clip)
    for x, y, s in [(250, 190, 15), (820, 300, 12), (700, 120, 10), (330, 620, 11)]:
        sparkle(x, y, s, CYAN, 0.9)
    # Earth rising at the bottom of the window
    ex, ey, er = 528, 748, 384
    ellipse(ex, ey, er + 16, er + 16, C('#7fd0ff'), 0.55, clip)
    ellipse(ex, ey, er, er, EARTH, 1.0, clip)
    ellipse(ex - 90, ey - 120, er * 0.82, er * 0.8, C('#4da3e8'), 0.8, clip)
    eclip = clip
    for (x, y, rx, ry, deg, col) in [
            (340, 545, 105, 52, -18, LAND), (420, 600, 80, 64, 24, LAND2),
            (680, 530, 120, 48, 12, LAND), (750, 610, 74, 58, -24, LAND2),
            (545, 660, 95, 44, 6, LAND), (300, 665, 60, 40, 30, LAND2)]:
        rot_ellipse(x, y, rx, ry, deg, col, 1.0, eclip)
    for (x, y, rx, ry) in [(385, 495, 90, 20), (640, 480, 110, 22), (520, 585, 130, 24),
                           (720, 575, 80, 18), (330, 615, 75, 17)]:
        ellipse(x, y, rx, ry, WHITE, 0.88, eclip)
        ellipse(x + 24, y - 12, rx * 0.55, ry * 0.9, WHITE, 0.88, eclip)
    arc(ex, ey, er - 4, 195, 345, 7, C('#aee6ff'), 0.9)
    # Earth itself, hanging in the upper window where everyone can see it
    px, py, pr = 738, 205, 96
    ellipse(px, py, pr + 9, pr + 9, C('#7fd0ff'), 0.5, clip)
    ellipse(px, py, pr, pr, EARTH, 1.0, clip)
    ellipse(px - 26, py - 30, pr * 0.78, pr * 0.74, C('#4da3e8'), 0.85, clip)
    pclip = (px, py, pr)
    rot_ellipse(px - 34, py - 28, 44, 26, -20, LAND, 1.0, pclip)
    rot_ellipse(px + 30, py + 18, 48, 30, 18, LAND2, 1.0, pclip)
    rot_ellipse(px - 8, py + 52, 34, 20, -8, LAND, 1.0, pclip)
    rot_ellipse(px + 52, py - 44, 28, 18, 30, LAND2, 1.0, pclip)
    for (x, y, rx, ry) in [(px - 30, py - 52, 44, 11), (px + 22, py - 6, 52, 12),
                           (px - 16, py + 34, 48, 11)]:
        ellipse(x, y, rx, ry, WHITE, 0.9, pclip)
    ellipse(px + 44, py + 40, pr * 0.72, pr * 0.7, C('#0b2c5c'), 0.35, pclip)
    arc(px, py, pr - 3, 140, 320, 5, C('#aee6ff'), 0.9)
    # glass sheen
    polygon([(300, 700), (520, 90), (640, 90), (430, 700)], WHITE, 0.07, clip)
    polygon([(470, 720), (680, 110), (725, 110), (520, 720)], WHITE, 0.06, clip)
    # ring bolts
    for i in range(12):
        a = math.radians(i * 30 + 15)
        x, y = cx + (r + 13) * math.cos(a), cy + (r + 13) * math.sin(a)
        ellipse(x, y, 9, 9, METAL_D)
        ellipse(x - 3, y - 3, 3.2, 3.2, METAL_L)
    ring(cx, cy, r + 1, 5, C('#3d5269'))


def droplet(x, y, s, col=BROTH):
    ellipse(x, y, s, s * 1.12, col)
    ellipse(x - s * 0.35, y - s * 0.42, s * 0.34, s * 0.28, WHITE, 0.85)


def onion_ring(x, y, s):
    ring(x, y, s, s * 0.62, C('#57b84e'))
    ring(x, y, s * 0.55, s * 0.3, C('#a8e29a'))


def floating_bits():
    # stray noodle loops drifting away
    for (cx, cy, r, a0) in [(150, 300, 42, 20), (880, 210, 36, 140), (905, 800, 46, 300),
                            (120, 760, 34, 80)]:
        pts = []
        for i in range(41):
            t = i / 40
            a = math.radians(a0 + t * 330)
            rr = r * (1 - 0.45 * t)
            pts.append((cx + rr * math.cos(a), cy + rr * math.sin(a) * 0.82))
        polyline(pts, 5.2, NOODLE_D)
        polyline([(x, y - 2.4) for x, y in pts], 3.4, NOODLE)
    for x, y, s in [(205, 470, 13), (855, 420, 15), (790, 845, 12), (180, 880, 14),
                    (925, 560, 10), (95, 560, 11)]:
        droplet(x, y, s)
    for x, y, s in [(255, 180, 13), (835, 660, 12), (140, 655, 11), (700, 880, 12)]:
        onion_ring(x, y, s)
    # a runaway narutomaki
    ellipse(872, 118, 30, 30, WHITE)
    ring(872, 118, 30, 5, PINK_D)
    pts = []
    for i in range(31):
        t = i / 30; a = t * 4.6 * math.pi; rr = 3 + 17 * t
        pts.append((872 + rr * math.cos(a), 118 + rr * math.sin(a)))
    polyline(pts, 4.6, PINK)
    # dog-bone biscuit, also escaping
    bx, by = 128, 150
    capsule(bx - 34, by + 22, bx + 34, by - 22, 13, C('#d9a05b'))
    for dx, dy in [(-42, 14), (-30, 34), (30, -34), (42, -14)]:
        ellipse(bx + dx, by + dy, 16, 16, C('#d9a05b'))
        ellipse(bx + dx - 4, by + dy - 5, 6, 6, C('#eec084'))


def corgi():
    # backpack
    rot_ellipse(618, 640, 74, 118, 14, C('#dfe8f0'))
    rot_ellipse(618, 640, 74, 118, 14, SUIT_SH, 0.0)
    capsule(585, 545, 640, 720, 10, ORANGE)
    ellipse(636, 575, 17, 17, RED); ellipse(648, 640, 14, 14, GOLD)
    ellipse(655, 700, 12, 12, C('#37b6a2'))
    # hose from backpack to chest
    bezier((600, 560), (700, 600), (640, 720), (545, 725), 11, METAL_D)
    bezier((600, 560), (700, 600), (640, 720), (545, 725), 6.5, METAL_L)

    # legs kicking in opposite directions (zero-G!)
    capsule(385, 770, 300, 875, 52, SUIT_SH)          # left leg
    capsule(385, 765, 305, 862, 46, SUIT)
    capsule(300, 875, 262, 905, 40, ORANGE)           # boot
    ellipse(252, 912, 46, 34, ORANGE_D)
    ellipse(240, 900, 30, 20, ORANGE_L)
    capsule(505, 780, 600, 860, 52, SUIT_SH)          # right leg
    capsule(500, 775, 592, 848, 46, SUIT)
    capsule(600, 860, 648, 845, 40, ORANGE)
    ellipse(662, 840, 46, 34, ORANGE_D)
    ellipse(650, 828, 30, 20, ORANGE_L)
    # paw pads on boots
    for x, y in [(238, 918), (668, 846)]:
        ellipse(x, y, 13, 10, PINK_D)
        for dx in (-18, 0, 18):
            ellipse(x + dx, y - 15, 6.5, 8, PINK_D)

    # fluffy tail nub poking out of the suit
    ellipse(250, 730, 52, 44, CREAM)
    ellipse(232, 712, 34, 28, WHITE)
    ellipse(214, 728, 22, 18, ORANGE_L)

    # body suit
    rot_ellipse(445, 665, 188, 172, -8, SUIT_SH)
    rot_ellipse(438, 655, 182, 166, -8, SUIT)
    rot_ellipse(400, 610, 130, 105, -18, WHITE, 0.85)
    rot_ellipse(560, 690, 70, 120, -14, SUIT_SH, 0.55)
    # belly panel + belt
    rot_ellipse(440, 715, 118, 92, -6, C('#e8f0f6'))
    capsule(292, 778, 590, 742, 17, ORANGE)
    capsule(292, 771, 590, 735, 6, ORANGE_L)
    ellipse(445, 762, 26, 22, GOLD); ellipse(445, 762, 15, 12, C('#e0a51f'))
    # chest control pack
    polygon([(372, 648), (512, 636), (518, 722), (380, 734)], C('#d7e3ee'))
    polygon([(372, 648), (512, 636), (518, 722), (380, 734)], SUIT_SH, 0.0)
    for (x, y, col) in [(404, 686, RED), (444, 682, GOLD), (484, 678, C('#37b6a2'))]:
        ellipse(x, y, 13, 13, col); ellipse(x - 4, y - 4, 4.5, 4.5, WHITE, 0.9)
    capsule(396, 702, 500, 694, 6, METAL_D)
    capsule(398, 716, 472, 709, 6, METAL)
    # mission patch: paw print
    ellipse(322, 668, 32, 32, C('#274b73'))
    ring(322, 668, 32, 5, GOLD)
    ellipse(322, 678, 13, 10.5, CREAM)
    for dx, dy in [(-16, -8), (-5.5, -15), (5.5, -15), (16, -8)]:
        ellipse(322 + dx, 668 + dy, 6, 7.5, CREAM)
    # suit stripes
    capsule(300, 600, 330, 700, 12, ORANGE, 0.9)

    # left arm waving
    capsule(300, 610, 205, 545, 47, SUIT_SH)
    capsule(298, 602, 212, 540, 41, SUIT)
    capsule(232, 562, 205, 540, 43, ORANGE)
    ellipse(188, 528, 42, 40, CREAM)                  # paw
    for dx, dy in [(-26, -22), (0, -34), (26, -22)]:
        ellipse(188 + dx, 528 + dy, 15, 17, CREAM)
    ellipse(188, 538, 15, 12, PINK_D)
    for dx in (-20, 0, 20):
        ellipse(188 + dx, 516, 7, 9, PINK_D)

    # ears (inside the helmet, very important, very tall)
    for (cx, deg, flip) in [(298, -16, -1), (578, 16, 1)]:
        polygon([(cx - 62, 330), (cx + flip * 6, 168), (cx + 66, 318)], ORANGE_D)
        polygon([(cx - 50, 322), (cx + flip * 4, 188), (cx + 54, 312)], ORANGE)
        polygon([(cx - 30, 314), (cx + flip * 2, 222), (cx + 34, 306)], PINK)
        polygon([(cx - 16, 308), (cx + flip * 1, 248), (cx + 20, 302)], C('#f8c8da'))

    # head
    ellipse(438, 428, 202, 178, ORANGE_D)
    ellipse(438, 420, 196, 172, ORANGE)
    ellipse(400, 360, 140, 95, ORANGE_L, 0.75)
    # white blaze + muzzle
    polygon([(398, 268), (478, 268), (492, 430), (384, 430)], CREAM)
    ellipse(438, 512, 128, 88, CREAM)
    ellipse(352, 492, 62, 56, CREAM)
    ellipse(524, 492, 62, 56, CREAM)
    ellipse(438, 478, 86, 58, WHITE)
    # cheek fluff
    for (x, y) in [(258, 470), (618, 470)]:
        polygon([(x, y - 40), (x + (44 if x < 438 else -44), y + 6), (x, y + 52)], CREAM)
    # blush
    ellipse(318, 478, 34, 19, PINK, 0.75)
    ellipse(558, 478, 34, 19, PINK, 0.75)
    # eyes, glancing hungrily at the noodles (to the right)
    for cx in (362, 514):
        ellipse(cx, 408, 30, 38, DARK)
        ellipse(cx + 11, 392, 11, 14, WHITE)
        ellipse(cx - 8, 424, 6, 7, WHITE, 0.85)
    # raised happy brows
    arc(362, 372, 34, 205, 320, 9, ORANGE_D)
    arc(514, 372, 34, 220, 335, 9, ORANGE_D)
    # nose
    ellipse(438, 472, 34, 24, DARK)
    ellipse(426, 462, 12, 8, WHITE, 0.85)
    # open slurping mouth + tongue
    ellipse(452, 532, 52, 40, C('#7a2e35'))
    ellipse(452, 548, 38, 26, TONGUE)
    capsule(452, 532, 452, 566, 4, PINK_D, 0.7)
    polygon([(416, 504), (446, 504), (431, 528)], WHITE)   # fang
    arc(452, 524, 54, 15, 165, 8, DARK, 0.0)
    capsule(438, 494, 446, 508, 5, DARK, 0.65)


def ramen_cup_and_noodles():
    # chopsticks (behind paw, tips in the noodle bundle)
    capsule(588, 462, 824, 376, 8.5, BROWN)
    capsule(596, 488, 828, 406, 8.5, C('#a06a3c'))
    capsule(588, 462, 824, 376, 3.0, C('#c68d52'))
    # noodle bundle lifted by chopsticks, strands to the mouth
    for k in range(7):
        off = (k - 3) * 13
        wig = 26 * math.sin(k * 2.1)
        bezier((458 + off * 0.55, 524 + abs(off) * 0.45),
               (545 + off * 0.7, 452 + off * 1.5 + wig),
               (665 + off * 0.5, 535 - off * 1.2 - wig),
               (766 + off * 0.85, 406 + off * 0.75),
               4.6, NOODLE_D)
        bezier((458 + off * 0.55, 521 + abs(off) * 0.45),
               (545 + off * 0.7, 449 + off * 1.5 + wig),
               (665 + off * 0.5, 532 - off * 1.2 - wig),
               (766 + off * 0.85, 403 + off * 0.75),
               2.9, NOODLE)
    # dangling strands from the bundle, defying gravity sideways
    for k in range(5):
        x = 735 + k * 17
        bezier((x, 420), (x + 26, 478), (x - 30, 520), (x + 8, 572), 5.2, NOODLE_D)
        bezier((x, 418), (x + 26, 476), (x - 30, 518), (x + 8, 570), 3.3, NOODLE)
    ellipse(772, 410, 46, 30, NOODLE)
    ellipse(758, 398, 34, 20, C('#ffe89a'))

    # the cup, floating and tilted, broth trying to escape as a blob
    cx, cy = 782, 648
    polygon([(cx - 118, cy - 66), (cx + 118, cy - 66), (cx + 88, cy + 118),
             (cx - 88, cy + 118)], RED_D)
    polygon([(cx - 112, cy - 66), (cx + 112, cy - 66), (cx + 84, cy + 112),
             (cx - 84, cy + 112)], RED)
    polygon([(cx - 112, cy - 66), (cx - 30, cy - 66), (cx - 40, cy + 112),
             (cx - 84, cy + 112)], C('#e85555'))
    # wavy stripe
    pts = [(cx - 104 + i * 13, cy + 58 + 9 * math.sin(i * 1.25)) for i in range(17)]
    polyline(pts, 7, GOLD)
    # label
    ellipse(cx, cy + 2, 62, 46, CREAM)
    ring(cx, cy + 2, 62, 5, GOLD, ry=46)
    text('RAMEN', cx - 52, cy - 22, 30, RED_D, 4.4)
    ellipse(cx, cy + 34, 11, 8.5, ORANGE_D)
    for dx, dy in [(-15, -6), (-5, -12), (5, -12), (15, -6)]:
        ellipse(cx + dx, cy + 34 + dy, 5, 6.5, ORANGE_D)
    # rim + broth surface
    ellipse(cx, cy - 66, 122, 34, C('#f7e8c8'))
    ellipse(cx, cy - 68, 112, 29, BROTH)
    ellipse(cx - 26, cy - 74, 66, 19, C('#eda05c'))
    # noodle mound in the cup
    for k in range(6):
        x = cx - 62 + k * 24
        arc(x, cy - 78, 17, 180, 360, 7, NOODLE_D)
        arc(x, cy - 80, 17, 180, 360, 4.4, NOODLE)
    # egg half + narutomaki + onions in the cup
    ellipse(cx + 58, cy - 84, 30, 22, WHITE)
    ellipse(cx + 58, cy - 86, 15, 12, GOLD)
    ellipse(cx - 66, cy - 88, 24, 20, WHITE)
    pts = []
    for i in range(26):
        t = i / 25; a = t * 4.2 * math.pi; rr = 2 + 13 * t
        pts.append((cx - 66 + rr * math.cos(a), cy - 88 + rr * math.sin(a) * 0.82))
    polyline(pts, 4, PINK)
    for x, y in [(cx - 8, cy - 92), (cx + 26, cy - 78), (cx - 38, cy - 74)]:
        onion_ring(x, y, 8.5)
    # escaping broth blob + droplets above the cup
    ellipse(cx - 96, cy - 128, 30, 25, BROTH)
    ellipse(cx - 108, cy - 140, 11, 8, WHITE, 0.8)
    droplet(cx - 140, cy - 96, 12)
    droplet(cx + 118, cy - 120, 11)
    # steam curls (they still try)
    for x in (cx - 40, cx + 34):
        bezier((x, cy - 112), (x - 22, cy - 150), (x + 22, cy - 178), (x - 6, cy - 214),
               6, WHITE, 0.4)

    # right arm + paw gripping the chopsticks (drawn over them)
    capsule(560, 620, 648, 512, 47, SUIT_SH)
    capsule(556, 612, 642, 508, 41, SUIT)
    capsule(618, 540, 648, 512, 42, ORANGE)
    ellipse(656, 498, 40, 38, CREAM)
    for dx, dy in [(-24, -20), (2, -30), (26, -16)]:
        ellipse(656 + dx, 498 + dy, 14, 16, CREAM)
    ellipse(656, 508, 14, 11, PINK_D)


def helmet_and_finish():
    # glass dome
    ring(438, 402, 262, 13, CYAN, 0.85)
    ring(438, 402, 262, 5, WHITE, 0.95)
    arc(438, 402, 232, 132, 188, 9, WHITE, 0.38)
    arc(438, 402, 246, 118, 152, 8, WHITE, 0.65)
    arc(438, 402, 238, -38, 6, 10, WHITE, 0.35)
    ellipse(268, 268, 34, 18, WHITE, 0.55)
    # neck ring
    ellipse(438, 630, 146, 30, METAL_D)
    ellipse(438, 624, 146, 30, METAL)
    ellipse(438, 619, 130, 24, METAL_L)
    for x in range(330, 551, 44):
        ellipse(x, 630, 7, 7, METAL_D)
        ellipse(x - 2.5, 627, 2.8, 2.8, WHITE)
    # foreground sparkles + droplets
    for x, y, s in [(150, 430, 17), (905, 330, 15), (700, 150, 13), (250, 905, 14)]:
        sparkle(x, y, s, GOLD, 0.95)
    droplet(655, 300, 11)
    droplet(215, 610, 10)
    # soft vignette corners
    for (x, y) in [(0, 0), (1024, 0), (0, 1024), (1024, 1024)]:
        ellipse(x, y, 330, 330, C('#050a18'), 0.20)


def render():
    background()
    porthole()
    floating_bits()
    corgi()
    ramen_cup_and_noodles()
    helmet_and_finish()
    # downsample 2x -> 1024
    out = bytearray(W * H * 3)
    for y in range(H):
        r0 = (2 * y) * RW * 3
        r1 = (2 * y + 1) * RW * 3
        o = y * W * 3
        for x in range(W):
            i0 = r0 + 6 * x; i1 = r1 + 6 * x; j = o + 3 * x
            out[j] = (buf[i0] + buf[i0 + 3] + buf[i1] + buf[i1 + 3]) >> 2
            out[j + 1] = (buf[i0 + 1] + buf[i0 + 4] + buf[i1 + 1] + buf[i1 + 4]) >> 2
            out[j + 2] = (buf[i0 + 2] + buf[i0 + 5] + buf[i1 + 2] + buf[i1 + 5]) >> 2
    return bytes(out)


def write_png(path, pixels):
    def chunk(tag, data):
        c = struct.pack('>I', len(data)) + tag + data
        return c + struct.pack('>I', zlib.crc32(tag + data) & 0xffffffff)
    raw = b''.join(b'\x00' + pixels[y * W * 3:(y + 1) * W * 3] for y in range(H))
    png = (b'\x89PNG\r\n\x1a\n'
           + chunk(b'IHDR', struct.pack('>IIBBBBB', W, H, 8, 2, 0, 0, 0))
           + chunk(b'IDAT', zlib.compress(raw, 9))
           + chunk(b'IEND', b''))
    with open(path, 'wb') as f:
        f.write(png)
    return len(png)


def main():
    pixels = render()
    out_dir = (os.environ.get('MAKEFUN_OUTPUT_DIR')
               or ('/output' if os.path.isdir('/output') else '.'))
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, 'entry.png')
    size = write_png(path, pixels)
    print(f'wrote {path}: {W}x{H}, {size} bytes')


if __name__ == '__main__':
    main()
