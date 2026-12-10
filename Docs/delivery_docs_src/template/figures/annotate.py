"""Annotate the connection-guide photos. Coordinates are in original-photo pixels.

Reads the photos from source/ and writes fig1-3 next to this script.
"""
import math
import os
from PIL import Image, ImageDraw, ImageFont

S = 2  # drawing scale for crisp labels
HERE = os.path.dirname(os.path.abspath(__file__))
MEDIA = os.path.join(HERE, 'source') + os.sep
BOLD = 'C:/Windows/Fonts/arialbd.ttf'
REG = 'C:/Windows/Fonts/arial.ttf'
RED, BLACK, BLUE, GREY, AMBER = (200, 30, 30), (25, 25, 25), (20, 80, 200), (60, 60, 60), (245, 165, 0)


def font(path, px):
    return ImageFont.truetype(path, int(px * S))


def P(p):
    return (p[0] * S, p[1] * S)


def ring(d, c, r, col):
    x, y = P(c); r *= S
    d.ellipse([x - r - 3, y - r - 3, x + r + 3, y + r + 3], outline='white', width=int(4 * S) + 4)
    d.ellipse([x - r, y - r, x + r, y + r], outline=col, width=int(3 * S))


def leader(d, a, b, col, head=True):
    a, b = P(a), P(b)
    d.line([a, b], fill='white', width=int(5 * S))
    d.line([a, b], fill=col, width=int(2.5 * S))
    if head:
        ang = math.atan2(b[1] - a[1], b[0] - a[0]); L = 11 * S; w = 0.45
        pts = [b, (b[0] - L * math.cos(ang - w), b[1] - L * math.sin(ang - w)),
               (b[0] - L * math.cos(ang + w), b[1] - L * math.sin(ang + w))]
        d.polygon(pts, fill=col)


def callout(d, box, title, sub, col, size=22):
    x0, y0, x1, y1 = [v * S for v in box]
    d.rounded_rectangle([x0, y0, x1, y1], radius=8 * S, fill='white', outline=col, width=int(2.5 * S))
    ft, fs = font(BOLD, size), font(REG, size * 0.85)
    cx = (x0 + x1) / 2
    h1 = ft.getbbox(title)[3]; h2 = fs.getbbox(sub)[3] if sub else 0
    gap = 6 * S if sub else 0
    top = (y0 + y1) / 2 - (h1 + gap + h2) / 2
    d.text((cx, top), title, font=ft, fill=col, anchor='mt')
    if sub:
        d.text((cx, top + h1 + gap), sub, font=fs, fill=GREY, anchor='mt')


def canvas(w, h):
    im = Image.new('RGB', (w * S, h * S), 'white')
    return im, ImageDraw.Draw(im)


def paste(im, src, crop, at, scale=1.0):
    s = Image.open(MEDIA + src).convert('RGB').crop(crop)
    s = s.resize((int(s.width * scale * S), int(s.height * scale * S)), Image.LANCZOS)
    im.paste(s, P(at))


# Figure 1: battery joints. Photo crop (170,0)-(847,600), white band of 130 px above.
C, BAND = (170, 0, 847, 600), 130
im, d = canvas(C[2] - C[0], C[3] + BAND)
paste(im, 'image1.png', C, (0, BAND))
m = lambda x, y: (x - C[0], y + BAND)
ring(d, m(485, 90), 15, RED)
ring(d, m(586, 81), 13, BLACK)
callout(d, (10, 12, 320, 108), 'BATTERY +  (RED LEAD)', 'Middle terminal of switch SW1', RED)
callout(d, (345, 12, 667, 108), 'BATTERY -  (BLACK LEAD)', 'Pad TP2', BLACK)
leader(d, (200, 108), (m(485, 90)[0] - 12, m(485, 90)[1] - 13), RED)
leader(d, (470, 108), (m(586, 81)[0] - 4, m(586, 81)[1] - 15), BLACK)
im.save(os.path.join(HERE, 'fig1_battery.png'), optimize=True)

# Figure 2: motor terminals. Full photo, white band of 80 px below.
W, H = 764, 770
im, d = canvas(W, H + 80)
paste(im, 'image2.png', (0, 4, W, H + 4), (0, 0))
m2 = lambda x, y: (x, y - 4)
ring(d, m2(204, 513), 13, RED)
ring(d, m2(234, 508), 13, BLUE)
callout(d, (6, 300, 186, 395), 'RED WIRE', 'from TP7 (+)', RED, 21)
callout(d, (262, 215, 472, 310), 'BLUE WIRE', 'from TP8 (-)', BLUE, 21)
leader(d, (150, 395), m2(198, 500), RED)
leader(d, (300, 310), m2(240, 495), BLUE)
callout(d, (85, H + 10, 345, H + 70), 'FRONT: black side up', 'Connect here', BLACK, 20)
callout(d, (420, H + 10, 680, H + 70), 'BACK: white side', 'Faces down', GREY, 20)
im.save(os.path.join(HERE, 'fig2_motor.png'), optimize=True)

# Figure 3: switch OFF / ON side by side, same height, labels in a band above.
A, B = (85, 20, 475, 285), (90, 15, 415, 235)
PH, BAND, GAP = 300, 90, 20
sa, sb = PH / (A[3] - A[1]), PH / (B[3] - B[1])
wa, wb = int((A[2] - A[0]) * sa), int((B[2] - B[0]) * sb)
im, d = canvas(wa + GAP + wb, PH + BAND)
paste(im, 'image3.png', A, (0, BAND), sa)
paste(im, 'image4.png', B, (wa + GAP, BAND), sb)
ka = ((331 - A[0]) * sa, (45 - A[1]) * sa + BAND)
kb = (wa + GAP + (307 - B[0]) * sb, (42 - B[1]) * sb + BAND)
for k, t, col, sub in ((ka, 'OFF', RED, 'Slider towards the LED'),
                       (kb, 'ON', (0, 130, 60), 'Slider towards USB-C')):
    ring(d, k, 14, AMBER)
    callout(d, (k[0] - 120, 6, k[0] + 120, 74), 'SWITCH ' + t, sub, col, 21)
    leader(d, (k[0], 74), (k[0], k[1] - 17), col)
im.save(os.path.join(HERE, 'fig3_switch.png'), optimize=True)

for f in ('fig1_battery.png', 'fig2_motor.png', 'fig3_switch.png'):
    print(f, Image.open(os.path.join(HERE, f)).size)
