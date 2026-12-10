"""Step 3: charge LED lights while charging.

Rev A: STAT -> D3 -> R4 -> GND. STAT is low while charging and high when done,
so the LED only lit once charging had finished, and never while a battery charged.
Rev B: VBUS -> R4 -> D3 -> STAT. STAT sinks the LED current while charging
(about 2.5 mA); the LED is off when charging is complete or USB is unplugged.
"""
import re

from _common import load

s = load()
a_before = s.pin('D3', '2')[0]
k_before = s.pin('D3', '1')[0]

# Flip D3 in place: cathode up to STAT, anode down to R4.
st, en, _ = s.find('D3')
blk = s.s[st:en]
x, y, r = re.search(r'\n\t\t\(at ([-\d.]+) ([-\d.]+) ([-\d.]+)\)', blk).groups()
blk = blk.replace('\n\t\t(at %s %s %s)' % (x, y, r), '\n\t\t(at %s %s %s)' % (x, y, int((float(r) + 180) % 360)), 1)
s.s = s.s[:st] + blk + s.s[en:]
assert s.pin('D3', '1')[0] == a_before and s.pin('D3', '2')[0] == k_before

# R4's free end moves from GND to VBUS.
(gx, gy), _ = s.pin('R4', '2')
gnd = [r for r in s.symbols_at(gx, gy) if r.startswith('#PWR')]
assert len(gnd) == 1, gnd
s.remove_symbol(gnd[0])
s.add_power('VBUS', gx, gy, 180)
s.save()
print('D3 flipped; R4 pin 2: GND -> VBUS')
