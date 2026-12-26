#!/usr/bin/env python3
"""Eight Arms, One Ramen Pot.

A flat-illustration renderer written with only the Python standard library.
The scene is drawn on a 2048x2048 canvas (2x supersampling) with scanline
shape fills, then box-downsampled to 1024x1024 and encoded as a PNG by a
small hand-written encoder (zlib + struct).
"""

import math
import os
import struct
import zlib

S = 2                 # supersampling factor
W = 1024 * S          # internal canvas is 2048x2048
H = 1024 * S

# ---------------------------------------------------------------- palette
INK      = (43, 26, 32)
TEAL_TOP = (24, 74, 84)
TEAL_BOT = (13, 38, 52)
INDIGO   = (35, 48, 92)
INDIGO_D = (26, 36, 72)
CREAM    = (252, 240, 214)
PAPER    = (255, 248, 230)
AMBER    = (255, 183, 77)
LANTERN  = (255, 166, 66)
LANTERN2 = (255, 205, 110)
RED      = (203, 52, 44)
RED_D    = (156, 38, 36)
CORAL    = (238, 101, 62)
CORAL_D  = (178, 62, 38)
CORAL_L  = (255, 140, 92)
CHEEK    = (255, 138, 128)
WOOD     = (146, 90, 52)
WOOD_L   = (186, 124, 72)
WOOD_D   = (104, 62, 38)
STEEL    = (74, 84, 96)
STEEL_D  = (48, 56, 68)
BROTH    = (244, 164, 60)
BROTH_L  = (255, 196, 96)
NOODLE   = (255, 222, 138)
GREEN    = (84, 176, 92)
GREEN_D  = (52, 138, 72)
STEAM    = (226, 240, 238)
WHITE    = (255, 255, 255)


def lerp(a, b, t):
    return tuple(int(a[i] + (b[i] - a[i]) * t + 0.5) for i in range(3))


class Canvas:
    """RGB framebuffer with scanline fills; coords are in 1024-space."""

    def __init__(self):
        self.buf = bytearray(W * H * 3)

    # -- low level row span -------------------------------------------------
    def _span(self, y, x0, x1, color, alpha=255):
        if y < 0 or y >= H:
            return
        x0 = max(0, x0)
        x1 = min(W - 1, x1)
        if x1 < x0:
            return
        base = y * W * 3
        if alpha >= 255:
            self.buf[base + x0 * 3: base + (x1 + 1) * 3] = \
                bytes(color) * (x1 - x0 + 1)
        else:
            ia = 255 - alpha
            r, g, b = color
            buf = self.buf
            for x in range(x0, x1 + 1):
                i = base + x * 3
                buf[i]     = (r * alpha + buf[i] * ia) // 255
                buf[i + 1] = (g * alpha + buf[i + 1] * ia) // 255
                buf[i + 2] = (b * alpha + buf[i + 2] * ia) // 255

    # -- shapes -------------------------------------------------------------
    def rect(self, x, y, w, h, color, alpha=255):
        x0, y0 = int(x * S), int(y * S)
        x1, y1 = int((x + w) * S) - 1, int((y + h) * S) - 1
        for yy in range(y0, y1 + 1):
            self._span(yy, x0, x1, color, alpha)

    def ellipse(self, cx, cy, rx, ry, color, alpha=255):
        cx, cy, rx, ry = cx * S, cy * S, rx * S, ry * S
        y0, y1 = int(cy - ry), int(cy + ry)
        for yy in range(y0, y1 + 1):
            t = (yy - cy) / ry
            if abs(t) > 1:
                continue
            dx = rx * math.sqrt(1 - t * t)
            self._span(yy, int(cx - dx), int(cx + dx), color, alpha)

    def circle(self, cx, cy, r, color, alpha=255):
        self.ellipse(cx, cy, r, r, color, alpha)

    def poly(self, pts, color, alpha=255):
        pts = [(x * S, y * S) for x, y in pts]
        ys = [p[1] for p in pts]
        for yy in range(int(min(ys)), int(max(ys)) + 1):
            nodes = []
            n = len(pts)
            for i in range(n):
                x1, y1 = pts[i]
                x2, y2 = pts[(i + 1) % n]
                if (y1 <= yy < y2) or (y2 <= yy < y1):
                    nodes.append(x1 + (yy - y1) * (x2 - x1) / (y2 - y1))
            nodes.sort()
            for i in range(0, len(nodes) - 1, 2):
                self._span(yy, int(nodes[i]), int(nodes[i + 1]), color, alpha)

    def line(self, x1, y1, x2, y2, width, color, alpha=255):
        dist = math.hypot(x2 - x1, y2 - y1)
        steps = max(1, int(dist / max(2.0, width * 0.32)))
        r = width / 2
        for i in range(steps + 1):
            t = i / steps
            self.circle(x1 + (x2 - x1) * t, y1 + (y2 - y1) * t, r, color, alpha)

    def path(self, pts, width, color, alpha=255):
        for i in range(len(pts) - 1):
            self.line(pts[i][0], pts[i][1], pts[i + 1][0], pts[i + 1][1],
                      width, color, alpha)

    def arc(self, cx, cy, r, a1, a2, width, color, alpha=255):
        steps = max(4, int(abs(a2 - a1) * r / 6))
        pts = [(cx + r * math.cos(a1 + (a2 - a1) * i / steps),
                cy + r * math.sin(a1 + (a2 - a1) * i / steps))
               for i in range(steps + 1)]
        self.path(pts, width, color, alpha)

    def glow(self, cx, cy, r, color, peak=110):
        """Radial-falloff warm light, blended per pixel."""
        cx, cy, r = cx * S, cy * S, r * S
        buf = self.buf
        cr, cg, cb = color
        for yy in range(int(cy - r), int(cy + r) + 1):
            if yy < 0 or yy >= H:
                continue
            dy = (yy - cy) / r
            span = r * math.sqrt(max(0.0, 1 - dy * dy))
            base = yy * W * 3
            for xx in range(max(0, int(cx - span)), min(W, int(cx + span))):
                dx = (xx - cx) / r
                d2 = dx * dx + dy * dy
                if d2 >= 1:
                    continue
                a = int(peak * (1 - d2) ** 1.6)
                if a <= 0:
                    continue
                ia = 255 - a
                i = base + xx * 3
                buf[i]     = (cr * a + buf[i] * ia) // 255
                buf[i + 1] = (cg * a + buf[i + 1] * ia) // 255
                buf[i + 2] = (cb * a + buf[i + 2] * ia) // 255


# ---------------------------------------------------------------- helpers
def steam(c, x, y, height=110, width=11, drift=14):
    pts = []
    for i in range(13):
        t = i / 12
        pts.append((x + math.sin(t * math.pi * 2.2) * drift * (0.4 + t),
                    y - height * t))
    c.path(pts, width * 0.82, STEAM, alpha=105)
    c.path(pts, width * 0.36, WHITE, alpha=135)


def sparkle(c, x, y, r, color=AMBER):
    c.poly([(x, y - r), (x + r * 0.28, y - r * 0.28), (x + r, y),
            (x + r * 0.28, y + r * 0.28), (x, y + r),
            (x - r * 0.28, y + r * 0.28), (x - r, y),
            (x - r * 0.28, y - r * 0.28)], color)


def bowl(c, cx, cy, rx, body=RED, toppings=True):
    """Ramen bowl: rim centre at (cx, cy), half-width rx."""
    ry = rx * 0.30
    depth = rx * 0.78
    c.ellipse(cx, cy + depth + 8, rx * 0.92, 12, INK, alpha=70)  # shadow
    pts = [(cx - rx, cy)]
    for i in range(1, 17):
        a = math.pi + math.pi * i / 16
        pts.append((cx + rx * math.cos(a), cy + depth * -math.sin(a) * 0 + depth * abs(math.sin(a))))
    pts.append((cx + rx, cy))
    c.poly(pts, body)
    c.poly([(cx - rx * 0.34, cy + depth * 0.94), (cx + rx * 0.34, cy + depth * 0.94),
            (cx + rx * 0.28, cy + depth + 12), (cx - rx * 0.28, cy + depth + 12)],
           RED_D if body == RED else INDIGO_D)
    # decorative stripe + dots on the body
    c.arc(cx, cy - depth * 0.55, rx * 0.86, math.pi * 0.18, math.pi * 0.82,
          7, CREAM, alpha=200)
    c.ellipse(cx, cy, rx, ry, CREAM)
    c.ellipse(cx, cy, rx * 0.90, ry * 0.82, BROTH)
    c.ellipse(cx - rx * 0.25, cy - ry * 0.25, rx * 0.45, ry * 0.38, BROTH_L,
              alpha=160)
    if toppings:
        # noodle swirls
        for k in range(3):
            c.arc(cx - rx * 0.35 + k * rx * 0.3, cy + (k % 2) * 6 - 3,
                  rx * 0.20, 0.2, math.pi * 1.5, 6, NOODLE)
        # egg half
        c.ellipse(cx + rx * 0.48, cy - ry * 0.2, rx * 0.20, ry * 0.55, WHITE)
        c.circle(cx + rx * 0.48, cy - ry * 0.2, rx * 0.10, AMBER)
        # narutomaki
        c.circle(cx - rx * 0.58, cy + ry * 0.25, rx * 0.14, WHITE)
        c.circle(cx - rx * 0.58, cy + ry * 0.25, rx * 0.07, CHEEK)
        # chashu slice
        c.ellipse(cx + rx * 0.05, cy + ry * 0.42, rx * 0.24, ry * 0.5,
                  (196, 128, 84))
        c.ellipse(cx + rx * 0.05, cy + ry * 0.42, rx * 0.13, ry * 0.28,
                  (232, 178, 128))
        # green onions
        for dx, dy in [(-0.2, -0.4), (0.22, -0.55), (-0.42, 0.45),
                       (0.68, 0.35), (-0.05, 0.05)]:
            c.circle(cx + rx * dx, cy + ry * dy, 5.5, GREEN)
            c.circle(cx + rx * dx, cy + ry * dy, 2.4, GREEN_D)


def arm(c, pts, suckers=True):
    """One octopus arm: dark outline, coral fill, highlight, sucker dots."""
    c.path(pts, 56, CORAL_D)
    c.path(pts, 45, CORAL)
    hi = [(x - 7, y - 9) for x, y in pts]
    c.path(hi, 15, CORAL_L, alpha=170)
    if suckers:
        for i in range(len(pts) - 1):
            x1, y1 = pts[i]
            x2, y2 = pts[i + 1]
            seg = math.hypot(x2 - x1, y2 - y1)
            n = int(seg // 34)
            for k in range(1, n + 1):
                t = k / (n + 1)
                x, y = x1 + (x2 - x1) * t, y1 + (y2 - y1) * t
                c.circle(x + 9, y + 12, 7, CREAM, alpha=225)
                c.circle(x + 9, y + 12, 3.2, CORAL_D, alpha=160)
    c.circle(pts[-1][0], pts[-1][1], 24, CORAL_D)
    c.circle(pts[-1][0], pts[-1][1], 19, CORAL)


def lantern(c, cx, cy, r=52):
    c.line(cx, 0, cx, cy - r - 6, 5, INK)
    c.glow(cx, cy, r * 3.1, AMBER, peak=95)
    c.ellipse(cx, cy, r, r * 0.86, LANTERN)
    c.ellipse(cx, cy, r * 0.72, r * 0.80, LANTERN2)
    for f in (-0.55, -0.28, 0.0, 0.28, 0.55):
        c.arc(cx, cy, r * 0.98, math.pi * (0.5 + f) - 0.5,
              math.pi * (0.5 + f) + 0.5, 3.5, (214, 116, 40), alpha=150)
    c.rect(cx - 16, cy - r * 0.86 - 9, 32, 12, INK)
    c.rect(cx - 16, cy + r * 0.86 - 3, 32, 12, INK)
    c.line(cx, cy + r * 0.86 + 9, cx, cy + r * 0.86 + 34, 4, RED)
    c.circle(cx, cy + r * 0.86 + 40, 6, RED)


LETTERS = {
    "R": [((0, 0), (0, 1)), ((0, 0), (0.72, 0)), ((0.72, 0), (0.72, 0.46)),
          ((0, 0.46), (0.72, 0.46)), ((0.34, 0.46), (0.78, 1))],
    "A": [((0, 1), (0.42, 0)), ((0.42, 0), (0.84, 1)), ((0.18, 0.62), (0.66, 0.62))],
    "M": [((0, 1), (0, 0)), ((0, 0), (0.42, 0.55)), ((0.42, 0.55), (0.84, 0)),
          ((0.84, 0), (0.84, 1))],
    "E": [((0.78, 0), (0, 0)), ((0, 0), (0, 1)), ((0, 0.5), (0.62, 0.5)),
          ((0, 1), (0.78, 1))],
    "N": [((0, 1), (0, 0)), ((0, 0), (0.84, 1)), ((0.84, 1), (0.84, 0))],
}


def word(c, text, x, y, size, color):
    for ch in text:
        for (ax, ay), (bx, by) in LETTERS[ch]:
            c.line(x + ax * size, y + ay * size, x + bx * size, y + by * size,
                   size * 0.16, color)
        x += size * 1.12


# ---------------------------------------------------------------- scene
def draw(c):
    # ---- background wall: vertical teal gradient + panel seams
    for yy in range(1024):
        c.rect(0, yy, 1024, 1, lerp(TEAL_TOP, TEAL_BOT, yy / 1023))
    for x in range(128, 1024, 128):
        c.line(x, 110, x, 800, 3, (10, 30, 40), alpha=90)
    c.glow(512, 430, 470, AMBER, peak=62)          # warm room light

    # ---- back shelves with jars and stacked bowls
    for sx in (36, 724):
        c.rect(sx, 238, 264, 14, WOOD_D)
        c.rect(sx, 238, 264, 5, WOOD_L)
        jar_cols = [(214, 120, 70), (96, 160, 140), (220, 180, 90), (170, 90, 110)]
        for i in range(4):
            jx = sx + 34 + i * 62
            c.rect(jx - 20, 188, 40, 50, jar_cols[i])
            c.ellipse(jx, 188, 20, 7, jar_cols[i])
            c.rect(jx - 14, 176, 28, 12, WOOD_D)
            c.rect(jx - 20, 206, 40, 8, CREAM, alpha=170)
    # menu board, left wall
    c.rect(44, 300, 128, 168, (52, 40, 34))
    c.rect(52, 308, 112, 152, (70, 54, 42))
    for i in range(5):
        yy = 330 + i * 27
        c.line(66, yy, 118, yy, 6, CREAM, alpha=210)
        c.circle(146, yy, 6, AMBER)
    # menu board, right wall
    c.rect(852, 300, 128, 168, (52, 40, 34))
    c.rect(860, 308, 112, 152, (70, 54, 42))
    for i in range(5):
        yy = 330 + i * 27
        c.line(874, yy, 926, yy, 6, CREAM, alpha=210)
        c.circle(954, yy, 6, AMBER)

    lantern(c, 108, 168, 50)
    lantern(c, 916, 168, 50)

    # ---- counter (behind the octopus body, arms will cross over it)
    c.poly([(0, 792), (1024, 792), (1024, 842), (0, 842)], WOOD_L)
    c.rect(0, 792, 1024, 8, (214, 158, 96))
    c.rect(0, 842, 1024, 182, WOOD)
    for x in range(0, 1024, 146):
        c.line(x, 842, x, 1024, 5, WOOD_D, alpha=160)
    c.rect(0, 842, 1024, 10, WOOD_D)
    # red banner strip on the counter front with cream crests
    c.rect(0, 884, 1024, 62, RED_D)
    for x in range(64, 1024, 128):
        c.circle(x, 915, 21, CREAM)
        c.circle(x, 915, 12, RED)
        c.circle(x, 915, 5, CREAM)

    # ---- octopus body + apron
    c.ellipse(512, 622, 178, 172, CORAL_D)
    c.ellipse(512, 614, 168, 164, CORAL)
    c.poly([(428, 552), (596, 552), (642, 800), (382, 800)], PAPER)
    c.poly([(428, 552), (596, 552), (642, 800), (382, 800)], INK, alpha=0)
    c.line(428, 552, 382, 800, 6, (214, 196, 168))
    c.line(596, 552, 642, 800, 6, (214, 196, 168))
    c.line(452, 552, 470, 478, 13, PAPER)          # apron straps
    c.line(572, 552, 554, 478, 13, PAPER)
    c.rect(466, 688, 92, 64, (244, 232, 204))      # pocket
    c.line(466, 688, 558, 688, 5, (214, 196, 168))
    c.line(532, 692, 548, 648, 9, WOOD_D)          # spoon tucked in pocket
    c.ellipse(550, 642, 13, 17, WOOD_L)
    c.circle(512, 622, 27, RED)                    # apron crest
    c.circle(512, 622, 16, CREAM)
    c.circle(512, 622, 7, RED)

    # ---- head
    c.ellipse(512, 372, 192, 172, CORAL_D)
    c.ellipse(512, 364, 182, 164, CORAL)
    c.ellipse(448, 286, 96, 62, CORAL_L, alpha=120)   # head sheen
    for dx, dy, r in [(-128, -38, 13), (-148, 26, 10), (132, -52, 11),
                      (150, 14, 9), (-96, -96, 9), (104, -104, 8)]:
        c.circle(512 + dx, 372 + dy, r, CORAL_L, alpha=150)   # spots

    # ---- EIGHT ARMS, each with its job -------------------------------
    # 1. sprinkling green onions over the stock pot (upper left)
    arm(c, [(392, 512), (292, 462), (222, 452)])
    # 2. holding up the order ticket (mid left)
    arm(c, [(368, 582), (252, 568), (162, 548)])
    # 3. stirring the big stock pot (lower left)
    arm(c, [(386, 656), (292, 672), (238, 640)])
    # 4. lifting noodles high with chopsticks (front left)
    arm(c, [(424, 716), (372, 618), (322, 516)])
    # 5. wiping sweat with a towel (upper right, to the forehead)
    arm(c, [(632, 512), (712, 398), (662, 292)])
    # 6. pouring from the teapot (mid right)
    arm(c, [(656, 580), (758, 486), (796, 398)])
    # 7. serving a finished bowl toward the customer (front right)
    arm(c, [(656, 656), (756, 652), (812, 624)])
    # 8. tossing the noodle strainer (lower right)
    arm(c, [(624, 734), (736, 772), (818, 744)])

    # ---- job props ----------------------------------------------------
    # (1) small dish of green onions + falling sprinkle
    c.ellipse(212, 446, 46, 15, INDIGO)
    c.ellipse(212, 442, 40, 12, CREAM)
    for dx, dy in [(-24, -4), (-8, -8), (8, -6), (24, -3), (0, 0), (-16, 2), (16, 2)]:
        c.circle(212 + dx, 442 + dy, 6, GREEN)
    for i in range(14):
        x = 178 + (i * 37) % 72
        y = 478 + (i * 53) % 150
        c.circle(x, y, 4.5, GREEN)
        c.circle(x, y, 2, GREEN_D)

    # (2) order ticket
    c.poly([(66, 472), (156, 458), (168, 552), (78, 568)], PAPER)
    c.poly([(66, 472), (156, 458), (168, 552), (78, 568)], INK, alpha=0)
    for i in range(4):
        yy = 492 + i * 18
        c.line(84, yy, 140 - (i % 2) * 22, yy - 3, 6, (120, 110, 100))
    c.circle(140, 532, 13, RED, alpha=220)
    c.circle(140, 532, 7, PAPER)

    # (3) big steaming stock pot + ladle
    c.ellipse(192, 784, 112, 15, INK, alpha=80)
    c.poly([(88, 676), (296, 676), (282, 778), (102, 778)], STEEL)
    c.poly([(88, 676), (150, 676), (142, 778), (102, 778)], STEEL_D)
    c.arc(84, 714, 26, math.pi * 0.5, math.pi * 1.5, 11, STEEL_D)
    c.arc(300, 714, 26, -math.pi * 0.5, math.pi * 0.5, 11, STEEL_D)
    c.ellipse(192, 676, 104, 30, STEEL_D)
    c.ellipse(192, 674, 94, 25, BROTH)
    c.ellipse(160, 668, 46, 13, BROTH_L, alpha=170)
    for dx, dy in [(-50, 2), (-14, -8), (26, 4), (58, -4), (4, 10)]:
        c.circle(192 + dx, 674 + dy, 6, GREEN)
    c.line(238, 640, 198, 672, 11, WOOD_D)         # ladle handle
    c.ellipse(194, 678, 24, 11, WOOD)
    steam(c, 150, 644, 118, 12)
    steam(c, 232, 640, 138, 10, drift=18)

    # (4) chopsticks lifting a curtain of noodles into the counter bowl
    bowl(c, 348, 806, 92, body=INDIGO)
    for i in range(7):
        x0 = 292 + i * 13
        pts = [(x0 + math.sin(t * 7 + i * 1.7) * 10, 558 + t * 234)
               for t in (j / 14 for j in range(15))]
        c.path(pts, 8, NOODLE)
        c.path([(x - 2, y) for x, y in pts], 2.5, (232, 184, 96))
    # chopsticks: hand grips the top ends, tips pinch the noodle curtain
    c.line(306, 492, 298, 566, 15, INK)
    c.line(340, 494, 356, 562, 15, INK)
    c.line(306, 492, 298, 566, 9, WOOD_L)
    c.line(340, 494, 356, 562, 9, WOOD_L)
    c.circle(322, 516, 21, CORAL_D)
    c.circle(322, 516, 16, CORAL)
    steam(c, 300, 790, 90, 9)
    steam(c, 396, 786, 104, 9, drift=16)

    # (5) sweat drops (the towel itself is drawn over the headband, below)
    for x, y, r in [(716, 238, 9), (742, 286, 7), (700, 196, 7), (306, 250, 8),
                    (282, 302, 6)]:
        c.poly([(x, y - r * 1.7), (x + r, y + r * 0.6), (x, y + r * 1.2),
                (x - r, y + r * 0.6)], (140, 205, 235))

    # (6) teapot pouring into a small cup on a stand
    c.rect(700, 548, 92, 10, WOOD_D)
    c.rect(738, 558, 14, 44, WOOD_D)
    bowl(c, 746, 512, 48, body=INDIGO, toppings=False)
    pts = [(750 - math.sin(t * math.pi) * 10, 406 + t * 94)
           for t in (j / 10 for j in range(11))]
    c.path(pts, 8, (255, 214, 150), alpha=230)
    c.path([(x - 2, y) for x, y in pts], 3, WHITE, alpha=200)
    c.ellipse(826, 372, 58, 46, INDIGO)
    c.ellipse(812, 356, 34, 26, (74, 96, 150), alpha=200)
    c.poly([(776, 352), (738, 392), (754, 404), (788, 378)], INDIGO)   # spout
    c.arc(884, 372, 30, -math.pi * 0.55, math.pi * 0.55, 11, INDIGO_D)  # handle
    c.ellipse(826, 330, 26, 10, INDIGO_D)
    c.circle(826, 322, 9, WOOD_D)
    c.circle(826, 374, 15, CREAM)
    c.circle(826, 374, 8, RED)
    c.circle(796, 398, 20, CORAL_D)
    c.circle(796, 398, 15, CORAL)
    steam(c, 746, 492, 62, 8)

    # (7) the served bowl, held out big toward the viewer
    bowl(c, 838, 592, 104, body=RED)
    c.circle(812, 624, 20, CORAL_D)
    c.circle(812, 624, 15, CORAL)
    steam(c, 800, 548, 104, 11)
    steam(c, 876, 544, 122, 10, drift=17)
    c.arc(838, 640, 128, math.pi * 0.08, math.pi * 0.42, 7, AMBER, alpha=200)

    # (8) noodle strainer being tossed, noodles flying
    c.line(818, 744, 866, 722, 15, INK)
    c.line(818, 744, 866, 722, 9, WOOD_L)
    c.ellipse(920, 708, 74, 50, STEEL_D)
    c.ellipse(920, 704, 66, 43, (150, 162, 176))
    c.ellipse(920, 700, 56, 35, (104, 116, 130))
    for i in range(4):
        c.arc(920, 702, 16 + i * 13, math.pi * 0.05, math.pi * 0.95, 3,
              STEEL_D, alpha=170)
    # a mound of noodles caught mid-toss above the basket
    c.ellipse(920, 676, 52, 24, NOODLE)
    for k in range(3):
        pts = [(878 + j * 10, 664 + k * 11 + math.sin(j * 1.6 + k) * 4)
               for j in range(9)]
        c.path(pts, 5, (232, 184, 96))
    for i in range(5):
        x0 = 888 + i * 16
        pts = [(x0 + math.sin(t * 5 + i * 2.1) * 7, 664 - t * 30)
               for t in (j / 6 for j in range(7))]
        c.path(pts, 7, NOODLE)
    c.arc(920, 708, 98, math.pi * 1.08, math.pi * 1.62, 7, AMBER, alpha=210)
    c.arc(920, 708, 114, math.pi * 1.18, math.pi * 1.55, 6, AMBER, alpha=150)
    for x, y in [(838, 652), (986, 640), (958, 612)]:
        c.circle(x, y, 6, BROTH_L)
    c.circle(818, 744, 20, CORAL_D)
    c.circle(818, 744, 15, CORAL)

    # ---- counter bowls + props in front
    bowl(c, 512, 824, 84, body=RED)
    steam(c, 482, 794, 84, 9)
    steam(c, 544, 790, 96, 9, drift=15)
    bowl(c, 678, 836, 66, body=INDIGO)
    steam(c, 678, 810, 72, 8)
    # service bell, clear of the bowls
    c.ellipse(776, 852, 34, 10, INK, alpha=70)
    c.ellipse(776, 840, 30, 22, (240, 196, 84))
    c.ellipse(764, 832, 14, 9, (255, 230, 160))
    c.circle(776, 816, 7, WOOD_D)
    c.rect(744, 850, 64, 8, WOOD_D)
    # chopstick jar at the far left + soy bottle at the far right
    c.poly([(26, 776), (74, 776), (69, 844), (31, 844)], INDIGO)
    for i, tilt in enumerate((-14, -5, 4, 12)):
        c.line(38 + i * 8, 782, 38 + i * 8 + tilt, 712, 7, WOOD_L)
    c.rect(934, 776, 34, 66, (70, 44, 40))
    c.rect(944, 756, 14, 22, (70, 44, 40))
    c.rect(940, 748, 22, 10, RED)
    c.rect(934, 796, 34, 26, CREAM)

    # ---- face: focused, glancing sideways at the pot
    c.ellipse(448, 416, 34, 40, WHITE)
    c.ellipse(576, 416, 34, 40, WHITE)
    c.circle(436, 422, 17, INK)
    c.circle(564, 422, 17, INK)
    c.circle(430, 414, 6, WHITE)
    c.circle(558, 414, 6, WHITE)
    c.line(404, 362, 486, 388, 15, INK)            # angled brows
    c.line(620, 362, 538, 388, 15, INK)
    c.ellipse(512, 492, 17, 13, (146, 48, 40))     # small pursed mouth
    c.ellipse(512, 488, 10, 6, (196, 84, 70))
    c.ellipse(398, 478, 34, 20, CHEEK, alpha=190)
    c.ellipse(626, 478, 34, 20, CHEEK, alpha=190)
    c.arc(512, 452, 26, math.pi * 0.15, math.pi * 0.85, 5, CORAL_D, alpha=140)

    # ---- hachimaki headband with red disc + fluttering tails
    c.poly([(352, 300), (268, 258), (292, 330), (348, 344)], PAPER)
    c.poly([(350, 344), (262, 344), (306, 396), (356, 366)], (240, 230, 208))
    c.poly([(338, 272), (686, 272), (674, 338), (350, 338)], INK)
    c.poly([(342, 278), (682, 278), (671, 332), (353, 332)], PAPER)
    c.circle(512, 305, 25, RED)
    c.circle(512, 305, 25, RED)
    c.line(353, 332, 671, 332, 5, (214, 196, 168))
    # towel pressed to the forehead by arm 5, tail draping down the cheek
    c.poly([(596, 222), (704, 242), (694, 332), (592, 308)], INK)
    c.poly([(600, 228), (698, 247), (688, 326), (596, 303)], PAPER)
    c.poly([(664, 322), (706, 330), (700, 430), (660, 414)], INK)
    c.poly([(668, 326), (701, 333), (695, 424), (664, 409)], PAPER)
    c.line(608, 254, 690, 268, 8, (168, 205, 228))
    c.line(604, 280, 687, 294, 8, (168, 205, 228))
    c.line(668, 392, 696, 398, 7, (168, 205, 228))
    c.circle(662, 292, 21, CORAL_D)
    c.circle(662, 292, 16, CORAL)

    # ---- noren curtain + RAMEN sign across the top
    for i in range(6):
        x = i * 171
        c.rect(x + 4, 0, 163, 104, INDIGO if i % 2 == 0 else INDIGO_D)
        c.circle(x + 85, 52, 27, CREAM, alpha=235)
        c.circle(x + 85, 52, 16, INDIGO if i % 2 == 0 else INDIGO_D)
        c.circle(x + 85, 52, 7, CREAM)
    c.rect(0, 100, 1024, 8, WOOD_D)
    c.rect(372, 14, 280, 82, WOOD_D)
    c.rect(380, 22, 264, 66, (122, 76, 44))
    word(c, "RAMEN", 402, 34, 42, CREAM)

    # ---- energy: sparkles + motion ticks
    for x, y, r in [(128, 612, 15), (700, 210, 13), (958, 520, 14),
                    (252, 196, 11), (620, 700, 11), (404, 168, 10)]:
        sparkle(c, x, y, r)
    c.arc(192, 700, 138, math.pi * 1.12, math.pi * 1.5, 7, AMBER, alpha=180)
    c.arc(326, 540, 74, math.pi * 0.9, math.pi * 1.35, 6, AMBER, alpha=170)
    # final warm wash so the whole counter glows like lamplight
    c.glow(512, 520, 560, AMBER, peak=30)
    c.glow(512, 830, 430, AMBER, peak=26)


# ---------------------------------------------------------------- output
def downsample(buf):
    """Box-average the 2048x2048 buffer down to 1024x1024."""
    out = bytearray(1024 * 1024 * 3)
    row = W * 3
    for y in range(1024):
        r0 = (2 * y) * row
        r1 = r0 + row
        o = y * 1024 * 3
        for x in range(1024):
            i = x * 6
            j = o + x * 3
            out[j]     = (buf[r0 + i]     + buf[r0 + i + 3] +
                          buf[r1 + i]     + buf[r1 + i + 3] + 2) >> 2
            out[j + 1] = (buf[r0 + i + 1] + buf[r0 + i + 4] +
                          buf[r1 + i + 1] + buf[r1 + i + 4] + 2) >> 2
            out[j + 2] = (buf[r0 + i + 2] + buf[r0 + i + 5] +
                          buf[r1 + i + 2] + buf[r1 + i + 5] + 2) >> 2
    return out


def encode_png(rgb):
    raw = bytearray()
    stride = 1024 * 3
    for y in range(1024):
        raw.append(0)
        raw += rgb[y * stride:(y + 1) * stride]

    def chunk(tag, data):
        return (struct.pack(">I", len(data)) + tag + data +
                struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))

    ihdr = struct.pack(">IIBBBBB", 1024, 1024, 8, 2, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) +
            chunk(b"IDAT", zlib.compress(bytes(raw), 9)) +
            chunk(b"IEND", b""))


def main():
    canvas = Canvas()
    draw(canvas)
    png = encode_png(downsample(canvas.buf))
    if os.path.isdir("/output") and os.access("/output", os.W_OK):
        target = "/output/entry.png"
    else:
        target = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                              "entry.png")
    with open(target, "wb") as fh:
        fh.write(png)


if __name__ == "__main__":
    main()
