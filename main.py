#!/usr/bin/env python3
"""Wordless picture-book scene, drawn procedurally with the stdlib only.

A tiny hamster in a climbing harness hauls a giant croissant across a cozy
kitchen counter toward its tiny arched doorway -- a doorway the croissant
plainly will never fit through. No letters, captions or lettering anywhere.
Writes a deterministic 1024x1024 PNG to /output/entry.png.
"""
import math
import os
import struct
import zlib

W = 1024
SS = 2                      # supersample factor, box-downsampled at the end
S = W * SS
px = bytearray(S * S * 3)


def blend(i, col, a):
    if a >= 1.0:
        px[i:i + 3] = bytes(col)
    elif a > 0.0:
        px[i] = int(px[i] * (1 - a) + col[0] * a)
        px[i + 1] = int(px[i + 1] * (1 - a) + col[1] * a)
        px[i + 2] = int(px[i + 2] * (1 - a) + col[2] * a)


def dot(x, y, col, a=1.0):
    xi, yi = int(x * SS), int(y * SS)
    if 0 <= xi < S and 0 <= yi < S:
        blend((yi * S + xi) * 3, col, a)


def rect(x0, y0, x1, y1, col, a=1.0):
    xa, xb = max(0, int(x0 * SS)), min(S, int(x1 * SS))
    ya, yb = max(0, int(y0 * SS)), min(S, int(y1 * SS))
    row = bytes(col) * (xb - xa)
    for yi in range(ya, yb):
        i = (yi * S + xa) * 3
        if a >= 1.0:
            px[i:i + len(row)] = row
        else:
            for xi in range(xa, xb):
                blend((yi * S + xi) * 3, col, a)


def vgrad(y0, y1, top, bot, x0=0, x1=W):
    for y in range(int(y0), int(y1)):
        t = (y - y0) / max(1.0, y1 - y0)
        col = tuple(int(top[k] + (bot[k] - top[k]) * t) for k in range(3))
        rect(x0, y, x1, y + 1, col)


def ellipse(cx, cy, rx, ry, col, a=1.0, rot=0.0):
    ca, sa = math.cos(rot), math.sin(rot)
    ext = math.sqrt((rx * ca) ** 2 + (ry * sa) ** 2) + 2
    exty = math.sqrt((rx * sa) ** 2 + (ry * ca) ** 2) + 2
    xa, xb = int((cx - ext) * SS), int((cx + ext) * SS)
    ya, yb = int((cy - exty) * SS), int((cy + exty) * SS)
    for yi in range(max(0, ya), min(S, yb)):
        y = yi / SS - cy
        # solve the rotated-ellipse row span analytically
        # (u/rx)^2+(v/ry)^2<=1 with u=x*ca+y*sa, v=-x*sa+y*ca
        A = (ca / rx) ** 2 + (sa / ry) ** 2
        B = 2 * y * (ca * sa / rx ** 2 - sa * ca / ry ** 2)
        C = (y * sa / rx) ** 2 + (y * ca / ry) ** 2 - 1
        disc = B * B - 4 * A * C
        if disc < 0:
            continue
        root = math.sqrt(disc)
        lo = cx + (-B - root) / (2 * A)
        hi = cx + (-B + root) / (2 * A)
        xa2, xb2 = max(0, int(lo * SS)), min(S, int(hi * SS))
        if a >= 1.0:
            i = (yi * S + xa2) * 3
            px[i:i + (xb2 - xa2) * 3] = bytes(col) * (xb2 - xa2)
        else:
            for xi in range(xa2, xb2):
                blend((yi * S + xi) * 3, col, a)


def poly(points, col, a=1.0):
    ys = [p[1] for p in points]
    ya, yb = int(min(ys) * SS), int(max(ys) * SS)
    n = len(points)
    for yi in range(max(0, ya), min(S, yb)):
        y = yi / SS
        nodes = []
        for k in range(n):
            x1, y1 = points[k]
            x2, y2 = points[(k + 1) % n]
            if (y1 <= y < y2) or (y2 <= y < y1):
                nodes.append(x1 + (y - y1) / (y2 - y1) * (x2 - x1))
        nodes.sort()
        for k in range(0, len(nodes) - 1, 2):
            xa = max(0, int(nodes[k] * SS))
            xb = min(S, int(nodes[k + 1] * SS))
            if a >= 1.0:
                i = (yi * S + xa) * 3
                px[i:i + (xb - xa) * 3] = bytes(col) * (xb - xa)
            else:
                for xi in range(xa, xb):
                    blend((yi * S + xi) * 3, col, a)


def disc(cx, cy, r, col, a=1.0):
    ellipse(cx, cy, r, r, col, a)


def line(x1, y1, x2, y2, width, col, a=1.0):
    dist = math.hypot(x2 - x1, y2 - y1)
    steps = max(2, int(dist * SS / max(1.0, width * SS * 0.35)))
    for k in range(steps + 1):
        t = k / steps
        disc(x1 + (x2 - x1) * t, y1 + (y2 - y1) * t, width / 2, col, a)


def curve(points, width, col, a=1.0):
    for k in range(len(points) - 1):
        line(points[k][0], points[k][1], points[k + 1][0],
             points[k + 1][1], width, col, a)


def bez(p0, p1, p2, p3, n=48):
    out = []
    for k in range(n + 1):
        t = k / n
        u = 1 - t
        out.append((u ** 3 * p0[0] + 3 * u * u * t * p1[0] +
                    3 * u * t * t * p2[0] + t ** 3 * p3[0],
                    u ** 3 * p0[1] + 3 * u * u * t * p1[1] +
                    3 * u * t * t * p2[1] + t ** 3 * p3[1]))
    return out


def arc(cx, cy, rx, ry, a0, a1, width, col, alpha=1.0, rot=0.0):
    steps = max(8, int(abs(a1 - a0) * max(rx, ry) / 3))
    prev = None
    ca, sa = math.cos(rot), math.sin(rot)
    for k in range(steps + 1):
        t = a0 + (a1 - a0) * k / steps
        ex, ey = rx * math.cos(t), ry * math.sin(t)
        p = (cx + ex * ca - ey * sa, cy + ex * sa + ey * ca)
        if prev:
            line(prev[0], prev[1], p[0], p[1], width, col, alpha)
        prev = p


def rrect(x0, y0, x1, y1, r, col, a=1.0):
    rect(x0 + r, y0, x1 - r, y1, col, a)
    rect(x0, y0 + r, x1, y1 - r, col, a)
    for cx, cy in ((x0 + r, y0 + r), (x1 - r, y0 + r),
                   (x0 + r, y1 - r), (x1 - r, y1 - r)):
        disc(cx, cy, r, col, a)


# palette
INK = (74, 44, 28)
CREAM = (252, 240, 214)
WALL_T, WALL_B = (250, 231, 196), (238, 205, 158)
TILE = (214, 226, 205)
TILE_LN = (190, 205, 182)
WOOD_T, WOOD_B = (196, 138, 84), (150, 94, 52)
WOOD_D = (122, 72, 38)
TEAL = (38, 122, 118)
TEAL_D = (24, 88, 86)
RED = (205, 64, 52)
GOLD = (232, 158, 62)
GOLD_L = (250, 196, 104)
GOLD_D = (186, 104, 34)
CRUST = (160, 82, 26)
FUR = (238, 164, 92)
FUR_D = (205, 122, 60)
BELLY = (255, 243, 222)
PINK = (244, 166, 156)


def background():
    vgrad(0, 724, WALL_T, WALL_B)
    # soft window light wash from upper left
    for k in range(7):
        ellipse(210, 210, 520 - k * 52, 430 - k * 42,
                (255, 244, 205), 0.07)
    # backsplash tiles
    rect(0, 470, W, 724, TILE)
    for y in range(470, 725, 64):
        rect(0, y, W, y + 4, TILE_LN)
    for row, y in enumerate(range(470, 724, 64)):
        off = 64 if row % 2 else 0
        for x in range(off, W, 128):
            rect(x, y, x + 4, y + 64, TILE_LN)


def window():
    # arched window, upper left, warm morning panes
    rrect(66, 58, 356, 392, 26, (146, 96, 58))
    rrect(84, 76, 338, 374, 18, (255, 226, 160))
    vgrad(76, 374, (255, 238, 190), (250, 205, 140), 84, 338)
    disc(150, 150, 42, (255, 250, 220), 0.9)
    disc(150, 150, 66, (255, 244, 195), 0.45)
    # distant rooftops / hills silhouette, no lettering of course
    poly([(84, 330), (150, 282), (214, 322), (272, 286), (338, 326),
          (338, 374), (84, 374)], (233, 178, 120), 0.75)
    rect(203, 76, 219, 374, (146, 96, 58))
    rect(84, 214, 338, 230, (146, 96, 58))
    rrect(52, 384, 372, 410, 10, (166, 110, 66))
    # tiny potted herb on the sill
    poly([(282, 386), (330, 386), (322, 348), (290, 348)], (190, 92, 58))
    for dx, dy, r in ((-16, -26, 17), (2, -40, 20), (20, -24, 16), (0, -18, 15)):
        disc(306 + dx, 348 + dy, r, (92, 150, 84))
    disc(300, 316, 7, (120, 178, 104))


def shelf_and_jar():
    # small shelf upper right with one jam jar -- kept sparse on purpose
    rrect(742, 150, 972, 172, 8, (166, 110, 66))
    rect(770, 172, 786, 202, (140, 90, 52))
    rect(916, 172, 932, 202, (140, 90, 52))
    # jam jar
    rrect(806, 78, 884, 152, 14, (196, 52, 62))
    rrect(800, 62, 890, 86, 10, TEAL)
    ellipse(828, 112, 13, 30, (255, 210, 205), 0.55)
    disc(858, 126, 12, (168, 36, 50))
    disc(838, 136, 10, (168, 36, 50))
    # little bowl
    poly([(902, 118), (962, 118), (946, 150), (918, 150)], (96, 150, 158))
    ellipse(932, 118, 30, 8, (126, 180, 186))


def counter():
    # counter top in shallow perspective, then its front face
    poly([(0, 724), (W, 724), (W, 896), (0, 896)], WOOD_T)
    vgrad(724, 896, (214, 156, 96), (172, 112, 62))
    for k, y in enumerate((762, 812, 862)):
        curve(bez((0, y), (340, y - 8), (700, y + 8), (W, y - 4), 40),
              4, WOOD_D, 0.35)
    for x, y, ln in ((120, 790, 150), (560, 838, 190), (820, 778, 130),
                     (300, 872, 160)):
        curve(bez((x, y), (x + ln * 0.4, y - 5), (x + ln * 0.7, y + 5),
                  (x + ln, y), 24), 3, WOOD_D, 0.28)
    rect(0, 896, W, W, WOOD_B)
    vgrad(896, W, (158, 100, 56), (116, 68, 36))
    rect(0, 892, W, 902, (226, 172, 110))
    # drawer fronts on the face (plain shapes, no handles-as-letters)
    for x0 in (70, 392, 714):
        rrect(x0, 928, x0 + 250, 1002, 12, (140, 86, 46))
        rrect(x0 + 8, 936, x0 + 242, 994, 9, (152, 96, 52))
        disc(x0 + 125, 965, 11, (226, 188, 120))


def doorway():
    # the hamster's tiny arched home in the backsplash, far left:
    # warm light inside, and obviously far too small for the croissant
    cx, base, w, h = 104, 724, 116, 188
    # glow spilling onto the counter
    poly([(cx - w / 2, base), (cx + w / 2, base), (cx + 118, 806),
          (cx - 30, 806)], (255, 224, 150), 0.4)
    # frame, then warm interior (arch top + straight sides, same tone)
    ellipse(cx, base - h + w / 2, w / 2 + 13, w / 2 + 13, TEAL_D)
    rect(cx - w / 2 - 13, base - h + w / 2, cx + w / 2 + 13, base, TEAL_D)
    ellipse(cx, base - h + w / 2, w / 2, w / 2, (255, 218, 144))
    rect(cx - w / 2, base - h + w / 2, cx + w / 2, base, (255, 218, 144))
    ellipse(cx, base - h + w / 2 + 26, w / 2 - 16, w / 2 + 34,
            (255, 232, 178), 0.8)
    rect(cx - w / 2 + 16, base - 92, cx + w / 2 - 16, base,
         (255, 232, 178), 0.55)
    # warm glow deep inside the home
    disc(cx + 18, base - h + 78, 30, (255, 244, 200), 0.55)
    # door swung open against the wall
    poly([(cx - w / 2 - 4, base - h + 34), (cx - w / 2 - 52, base - h + 58),
          (cx - w / 2 - 52, base), (cx - w / 2 - 4, base)], TEAL)
    disc(cx - w / 2 - 16, base - 74, 6, (240, 200, 110))
    # a teeny round rug / welcome mat
    ellipse(cx + 6, base + 13, 56, 12, (178, 74, 62), 0.9)
    ellipse(cx + 6, base + 13, 38, 8, (206, 106, 84), 0.9)
    # tiny wall lamp dot above the door
    disc(cx, base - h - 26, 10, (255, 226, 150))
    disc(cx, base - h - 26, 20, (255, 226, 150), 0.35)


def croissant():
    # parchment sheet under the pastry, sliding with it like a sled
    ellipse(690, 788, 322, 38, (90, 52, 30), 0.30)          # contact shadow
    poly([(400, 724), (954, 716), (980, 768), (424, 788)],
         (248, 236, 205))
    curve(bez((424, 788), (640, 776), (860, 776), (980, 768), 30),
          5, (214, 198, 168), 0.8)
    # curled parchment corner at the trailing edge
    poly([(954, 716), (980, 768), (938, 762), (932, 732)], (255, 250, 236))
    ellipse(692, 742, 270, 28, (120, 76, 40), 0.20)   # shadow under the arch

    # body: ONE smooth crescent silhouette from a parametric profile --
    # fat middle, horns tapering to points that curl down-in, sitting on
    # the parchment. Rolled segments are shaded bands inside the silhouette.
    def profile(t):
        # spine arcs far more than the pastry is thick: a true crescent,
        # horns down on the counter, fat belly lifted by the drag
        x = 692 + 300 * t
        spine = 682 - 122 * (1 - t * t) + 22 * t
        half = 166 * (1 - 0.80 * abs(t) ** 1.9)
        half *= 1 + 0.03 * math.cos(t * 9.0)       # gentle roll bulges
        return x, spine, half

    def silhouette(scale=1.0, dy=0.0):
        top, bot = [], []
        for k in range(61):
            t = -1 + k / 30
            x, spine, half = profile(t)
            cx, cy = 692, 620
            top.append((cx + (x - cx) * scale,
                        cy + (spine - half - cy) * scale + dy))
            bot.append((cx + (x - cx) * scale,
                        cy + (spine + half * 0.88 - cy) * scale + dy))
        # pointed horn tips extending past the profile ends, curling down
        lt = (692 + (366 - 692) * scale, 620 + (684 - 620) * scale + dy)
        rt = (692 + (1012 - 692) * scale, 620 + (728 - 620) * scale + dy)
        return [lt] + top + [rt] + bot[::-1]

    poly(silhouette(1.022, 6), INK)                 # clean dark outline
    poly(silhouette(), GOLD)

    def boundary(t):
        # curved seam between two rolls, bulging toward the right horn
        x, spine, half = profile(t)
        pts = []
        for k in range(21):
            s = -1 + k / 10
            pts.append((x + 30 * (1 - s * s) * (1 - abs(t) * 0.4),
                        spine + s * half * (0.86 if s > 0 else 0.98)))
        return pts

    # alternating roll bands, clipped by construction to the silhouette
    bounds = [-1.0, -0.70, -0.42, -0.15, 0.13, 0.41, 0.69, 1.0]
    band_cols = [(226, 148, 56), GOLD, (236, 162, 68), GOLD,
                 (236, 162, 68), GOLD, (226, 148, 56)]
    for i in range(len(bounds) - 1):
        t0, t1 = bounds[i], bounds[i + 1]
        top = []
        bot = []
        for k in range(13):
            t = t0 + (t1 - t0) * k / 12
            x, spine, half = profile(t)
            top.append((x, spine - half))
            bot.append((x, spine + half * 0.88))
        shape = top + boundary(t1)[::-1][1:-1] + bot[::-1] + \
            boundary(t0)[1:-1]
        poly(shape, band_cols[i])
    # baked shading strips that follow the profile: pale top, dark belly
    top_strip, bot_strip = [], []
    for k in range(61):
        t = -1 + k / 30
        x, spine, half = profile(t)
        top_strip.append((x, spine - half))
        bot_strip.append((x, spine + half * 0.88))
    poly(top_strip + [(x, y + 52 - 30 * abs((x - 692) / 306))
                      for x, y in top_strip[::-1]], GOLD_L, 0.55)
    poly(bot_strip + [(x, y - 58 + 34 * abs((x - 692) / 306))
                      for x, y in bot_strip[::-1]], GOLD_D, 0.45)
    # seams between rolls + a pale flake line beside each
    for t in bounds[1:-1]:
        curve(boundary(t), 7, CRUST, 0.38)
        curve([(x - 11, y) for x, y in boundary(t)], 4,
              (255, 220, 152), 0.45)
    # rolled lobes over the base: each roll bulges, catches light on top,
    # shades underneath, and grooves where it meets the next roll
    lobes = []
    for k in range(9):
        t = -0.8 + k * 0.2
        x, spine, half = profile(t)
        lobes.append((t, x, spine + 6, 94 * (1 - 0.28 * abs(t)),
                      half * 1.0))
    for t, x, y, rx, ry in sorted(lobes, key=lambda s: -abs(s[0])):
        ellipse(x, y + 6, rx + 5, ry + 5, INK, 0.85, rot=-0.45 * t)
    for t, x, y, rx, ry in sorted(lobes, key=lambda s: -abs(s[0])):
        base = GOLD if abs(t) < 0.45 else (226, 148, 56)
        ellipse(x, y, rx, ry, base, 1.0, rot=-0.45 * t)
        ellipse(x, y + ry * 0.52, rx * 0.82, ry * 0.48, GOLD_D, 0.34,
                rot=-0.45 * t)
        ellipse(x - rx * 0.14, y - ry * 0.54, rx * 0.62, ry * 0.36,
                GOLD_L, 0.65, rot=-0.45 * t)
        ellipse(x - rx * 0.26, y - ry * 0.70, rx * 0.36, ry * 0.16,
                (255, 224, 154), 0.7, rot=-0.45 * t)
        arc(x, y, rx * 0.97, ry * 0.97, -1.15, 1.15, 7, CRUST, 0.42,
            rot=-0.45 * t)
        arc(x - 9, y, rx * 0.84, ry * 0.86, -1.0, 1.0, 4,
            (255, 220, 152), 0.5, rot=-0.45 * t)
    # toasted speckles inside the silhouette (deterministic)
    seed = 1234567
    def rnd():
        nonlocal seed
        seed = (seed * 1103515245 + 12345) % (1 << 31)
        return seed / (1 << 31)
    for _ in range(42):
        t = rnd() * 1.8 - 0.9
        x, spine, half = profile(t)
        y = spine + (rnd() * 1.5 - 0.75) * half
        disc(x + (rnd() * 30 - 15), y, 2 + rnd() * 4, CRUST, 0.16)
    # flaky layer strokes along the fat middle's top
    for t in (-0.28, 0.0, 0.28):
        x, spine, half = profile(t)
        arc(x, spine - half * 0.18, 58, half * 0.62, -2.35, -1.4, 5,
            (255, 228, 164), 0.6)


def rope_and_harness():
    # taut rope: croissant left tip -> hamster harness, with a slight sag
    # beaten flat by the strain; drawn in two passes for an outline feel
    # double rope, bar-taut from the harness to a knot on the left horn tip
    for dy in (-8, 8):
        pts = bez((392, 680), (364, 668 + dy), (346, 656 + dy),
                  (326, 648 + dy // 2), 30)
        curve([(x, y + 3) for x, y in pts], 11, INK, 0.9)
        curve(pts, 7, (196, 150, 96))
        curve([(x, y - 2) for x, y in pts[::2]], 3, (232, 196, 140))
    # knot where the rope grips the horn
    disc(390, 680, 13, (176, 128, 76))
    disc(390, 680, 6, (214, 170, 110))


def hamster():
    # ground shadow + skid marks trailing from braced feet
    ellipse(272, 812, 118, 20, (90, 52, 30), 0.32)
    for dy in (0, 14):
        curve(bez((238, 800 + dy), (300, 806 + dy), (360, 800 + dy),
                  (430, 808 + dy), 30), 6, (110, 66, 36), 0.45)
    # tail stub
    disc(352, 742, 20, BELLY)
    arc(352, 742, 20, 20, -0.6, 1.8, 5, INK, 0.55)
    # far legs (darker), braced back
    line(306, 756, 344, 798, 30, FUR_D)
    ellipse(356, 802, 30, 13, FUR_D, 1.0, rot=0.15)
    line(252, 762, 218, 800, 30, FUR_D)
    ellipse(206, 804, 30, 13, FUR_D, 1.0, rot=-0.1)
    # body leaning hard toward the door (left), big round rump to the right
    ellipse(292, 706, 86, 78, INK, 1.0, rot=0.5)
    ellipse(290, 702, 82, 74, FUR, 1.0, rot=0.5)
    ellipse(316, 726, 58, 52, FUR_D, 0.55, rot=0.5)      # rump shade
    ellipse(252, 730, 52, 46, BELLY, 0.95, rot=0.5)      # belly
    # back stripe
    arc(292, 700, 70, 62, -2.5, -0.7, 16, FUR_D, 0.8, rot=0.5)
    # head, low and forward, cheek pouch puffed with effort
    ellipse(206, 648, 66, 60, INK)
    ellipse(204, 644, 62, 56, FUR)
    ellipse(168, 672, 40, 34, BELLY)                     # muzzle/cheek
    ellipse(196, 684, 34, 26, BELLY, 0.9)
    disc(158, 696, 17, PINK, 0.65)                       # flushed cheek
    # ears swept back, poking up clear of the headband
    ellipse(254, 584, 25, 30, INK, 1.0, rot=0.6)
    ellipse(252, 582, 21, 26, FUR, 1.0, rot=0.6)
    ellipse(254, 586, 11, 15, PINK, 1.0, rot=0.6)
    ellipse(208, 578, 22, 27, INK, 1.0, rot=0.35)
    ellipse(206, 576, 18, 23, FUR_D, 1.0, rot=0.35)
    ellipse(208, 580, 9, 12, PINK, 1.0, rot=0.35)
    # red headband high on the forehead, knot tails flying behind
    poly([(150, 610), (170, 592), (254, 588), (266, 606),
          (248, 616), (166, 622)], RED)
    poly([(170, 598), (252, 594), (258, 602), (176, 608)], (236, 110, 92))
    poly([(264, 612), (322, 590), (332, 608), (278, 634)], RED)
    poly([(268, 630), (324, 634), (328, 652), (276, 648)], (178, 48, 42))
    disc(266, 622, 11, (178, 48, 42))
    # squeezed-shut eye, slanted brow, gritted teeth: the strain read
    curve(bez((158, 652), (172, 644), (186, 644), (198, 654), 16), 7, INK)
    line(152, 634, 196, 644, 9, INK)
    disc(144, 666, 10, (214, 96, 92))                    # nose
    disc(141, 663, 3, (255, 205, 198))
    rrect(148, 686, 190, 712, 7, (255, 255, 250))        # gritted teeth
    rect(167, 686, 171, 712, INK)
    rect(148, 697, 190, 701, INK)
    arc(169, 699, 23, 15, 0.15, 2.9, 5, INK, 0.85)
    # whiskers swept back by effort
    for dy, bend in ((-8, -14), (2, -6), (12, 4)):
        curve(bez((152, 672 + dy), (112, 664 + dy + bend),
                  (84, 668 + dy + bend), (58, 660 + dy + bend), 20),
              4, (255, 250, 238), 0.9)
    # near arm reaching back, paw gripping the rope at the harness point
    line(262, 702, 320, 654, 28, FUR)
    disc(326, 648, 17, BELLY)
    for a in (-0.7, -0.2, 0.3):
        line(326, 648, 326 + 16 * math.cos(a - 1.2),
             648 + 16 * math.sin(a - 1.2), 6, BELLY)
    # harness strap across the body, rope tied straight into it
    arc(292, 704, 78, 70, -1.9, 0.9, 15, TEAL, 1.0, rot=0.5)
    arc(292, 704, 78, 70, -1.9, 0.9, 5, (84, 178, 170), 1.0, rot=0.5)
    disc(330, 646, 10, (176, 128, 76))
    # near legs driving into the counter
    line(272, 764, 238, 802, 32, FUR)
    ellipse(224, 806, 34, 14, BELLY, 1.0, rot=-0.08)
    for dx in (-18, -4, 10):
        line(206 + dx, 812, 198 + dx, 818, 5, INK, 0.6)
    line(322, 758, 356, 796, 32, FUR)
    ellipse(368, 800, 32, 14, BELLY, 1.0, rot=0.12)
    # sweat drops flying off
    for x, y, r, rot in ((150, 552, 13, -0.6), (212, 528, 16, -0.2),
                         (300, 544, 12, 0.4)):
        poly([(x, y - r * 1.7), (x - r * 0.75, y + r * 0.5),
              (x + r * 0.75, y + r * 0.5)], (120, 196, 228))
        disc(x, y + r * 0.35, r * 0.78, (120, 196, 228))
        disc(x - r * 0.3, y + r * 0.1, r * 0.28, (225, 246, 255))
    # motion ticks at the driving foot
    for x, y in ((196, 778), (188, 806), (210, 752)):
        line(x, y, x - 30, y + 4, 7, INK, 0.5)


def crumbs_and_extras():
    # crumb trail from the croissant back along the drag path
    seed = 987654
    def rnd():
        nonlocal seed
        seed = (seed * 1103515245 + 12345) % (1 << 31)
        return seed / (1 << 31)
    for k in range(46):
        t = rnd()
        x = 400 + t * 560
        y = 822 + rnd() * 46 - t * 6
        r = 3 + rnd() * 8
        disc(x, y, r, GOLD_D if rnd() > 0.4 else GOLD_L, 0.9)
    # drag streaks in the parchment's wake
    for dy in (0, 22):
        curve(bez((430, 838 + dy), (620, 830 + dy), (820, 838 + dy),
                  (972, 830 + dy), 30), 5, (110, 66, 36), 0.22)
    # one crumb nearly as big as the hamster's paw, bouncing free
    poly([(448, 748), (474, 732), (492, 748), (484, 770), (458, 774),
          (444, 762)], GOLD_D)
    poly([(452, 748), (472, 738), (484, 750), (466, 760), (452, 758)], GOLD_L)
    disc(466, 756, 4, CRUST, 0.6)
    disc(478, 762, 3, CRUST, 0.6)
    arc(468, 786, 28, 9, 0.2, 2.9, 5, INK, 0.4)
    # warm light pool under the window side
    ellipse(300, 800, 330, 60, (255, 232, 175), 0.16)


def main():
    background()
    window()
    shelf_and_jar()
    counter()
    doorway()
    croissant()
    crumbs_and_extras()
    rope_and_harness()
    hamster()
    # barely-there vignette, corners only
    for k in range(10):
        arc(W / 2, W / 2, 790 - k * 7, 790 - k * 7, 0, math.tau, 16,
            (92, 54, 30), 0.012)
    # box downsample SSxSS -> 1024x1024
    out = bytearray(W * W * 3)
    for y in range(W):
        for x in range(W):
            r = g = b = 0
            for dy in range(SS):
                base = ((y * SS + dy) * S + x * SS) * 3
                for dx in range(SS):
                    i = base + dx * 3
                    r += px[i]; g += px[i + 1]; b += px[i + 2]
            j = (y * W + x) * 3
            n = SS * SS
            out[j], out[j + 1], out[j + 2] = r // n, g // n, b // n
    raw = bytearray()
    stride = W * 3
    for y in range(W):
        raw.append(0)
        raw += out[y * stride:(y + 1) * stride]
    def chunk(tag, data):
        c = struct.pack(">I", len(data)) + tag + data
        return c + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
    png = (b"\x89PNG\r\n\x1a\n" +
           chunk(b"IHDR", struct.pack(">IIBBBBB", W, W, 8, 2, 0, 0, 0)) +
           chunk(b"IDAT", zlib.compress(bytes(raw), 9)) +
           chunk(b"IEND", b""))
    path = "/output/entry.png"
    try:
        os.makedirs("/output", exist_ok=True)
        with open(path, "wb") as fh:
            fh.write(png)
    except OSError:
        with open("entry.png", "wb") as fh:
            fh.write(png)


if __name__ == "__main__":
    main()
