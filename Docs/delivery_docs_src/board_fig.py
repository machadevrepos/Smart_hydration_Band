"""Draw the back of the Umbra PCB (as seen when looking at the back) from the KiCad file.

Usage: python board_fig.py <project1.kicad_pcb> <out.html>
Writes an HTML page holding one SVG, sized for a headless-Chrome screenshot.
"""
import re
import sys

pcb = open(sys.argv[1], encoding="utf8").read()


def fp(ref):
    i = pcb.find('"Reference" "%s"' % ref)
    a = pcb.rfind('\n\t(footprint "', 0, i)
    m = re.search(r'\(layer "([^"]+)"\)\s*\(uuid[^)]*\)\s*\(at ([\d\.\-]+) ([\d\.\-]+)', pcb[a:a + 400])
    return m.group(1), float(m.group(2)), float(m.group(3))


r = re.search(r'\(gr_rect\s*\(start ([\d\.]+) ([\d\.]+)\)\s*\(end ([\d\.]+) ([\d\.]+)\)', pcb)
x0, y0, x1, y1 = map(float, r.groups())
S = 16.0          # px per mm
ML, MT = 250, 40  # margins for labels
W = int((x1 - x0) * S) + ML + 250
H = int((y1 - y0) * S) + MT + 70


def X(x):  # mirrored: looking at the back
    return ML + (x1 - (x - x0) - x0) * S


def Y(y):
    return MT + (y - y0) * S


out = []
add = out.append
add(f'<rect x="{X(x1):.1f}" y="{Y(y0):.1f}" width="{(x1-x0)*S:.1f}" height="{(y1-y0)*S:.1f}" rx="10" fill="#2f6b3a" stroke="#1b3d21" stroke-width="2"/>')

# Landmarks
_, ux, uy = fp("U5")
add(f'<rect x="{X(ux)-1.65*S:.1f}" y="{Y(uy)-2.8*S:.1f}" width="{3.3*S:.1f}" height="{5.6*S:.1f}" fill="#222" stroke="#999"/>')
add(f'<text x="{X(ux):.1f}" y="{Y(uy)+4.3*S:.1f}" class="lm" fill="#fff" style="fill:#fff" text-anchor="middle">heart-rate sensor</text>')
_, jx, jy = fp("J2")
add(f'<rect x="{X(jx)-4.5*S:.1f}" y="{Y(y1)-1.2*S:.1f}" width="{9*S:.1f}" height="{1.6*S:.1f}" fill="none" stroke="#ddd" stroke-dasharray="4 3"/>')
add(f'<text x="{X(jx):.1f}" y="{Y(y1)+1.9*S:.1f}" class="lm" text-anchor="middle">USB-C (other side, this edge)</text>')
add(f'<text x="{X((x0+x1)/2):.1f}" y="{MT-14}" class="lm" text-anchor="middle">far end from USB-C</text>')

# SWD pads, labels to the left
swd = [("TP3", "3.3V", "#d33"), ("TP5", "SWDIO", "#e7a000"), ("TP4", "SWDCLK", "#2a7de1"), ("TP6", "GND", "#111")]
for n, (ref, name, col) in enumerate(swd):
    _, px, py = fp(ref)
    cx, cy = X(px), Y(py)
    ly = MT + 30 + n * 44
    add(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{0.5*S+2:.1f}" fill="#d8b24a" stroke="{col}" stroke-width="3"/>')
    add(f'<polyline points="{cx-0.5*S-2:.1f},{cy:.1f} {ML-30},{ly} {ML-40},{ly}" fill="none" stroke="{col}" stroke-width="1.6"/>')
    add(f'<text x="{ML-46}" y="{ly+5}" class="lab" text-anchor="end" fill="{col}">{ref}  {name}</text>')
add(f'<text x="8" y="{MT+8}" class="hd">Programming pads (SWD)</text>')

# Motor pads, labels to the right
for n, (ref, name) in enumerate([("TP7", "motor + (3.3V)"), ("TP8", "motor - (switched)")]):
    _, px, py = fp(ref)
    cx, cy = X(px), Y(py)
    lx = X(x0) + 30
    ly = Y(py)
    add(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{0.5*S+2:.1f}" fill="#d8b24a" stroke="#7a3fb0" stroke-width="3"/>')
    add(f'<line x1="{cx+0.5*S+2:.1f}" y1="{cy:.1f}" x2="{lx}" y2="{ly:.1f}" stroke="#7a3fb0" stroke-width="1.6"/>')
    add(f'<text x="{lx+6}" y="{ly+5:.1f}" class="lab" fill="#7a3fb0">{ref}  {name}</text>')

svg = f'''<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">
<style>.lab{{font:600 15px Arial}} .hd{{font:700 15px Arial;fill:#333}} .lm{{font:13px Arial;fill:#555}}</style>
<rect width="{W}" height="{H}" fill="#fff"/>
{chr(10).join(out)}
<text x="{W/2}" y="{H-12}" text-anchor="middle" class="lm">Back of the board (sensor side), drawn to scale from the KiCad layout. Board 20.7 x 32.7 mm, pads 1 mm.</text>
</svg>'''
open(sys.argv[2], "w", encoding="utf8").write(
    f'<!DOCTYPE html><html><body style="margin:0">{svg}</body></html>')
print(W, H)
