"""Step 6: MAX30101 VLED+ from a 5 V boost converter.

Rev A: VLED+ (pins 9, 10) on +3.3V. The green LED needs about 4.5-5 V on VLED+,
so only the red/IR LEDs could be used, and those near the bottom of their range.
Rev B: U10 TPS613222A (fixed 5.0 V, 6.5 uA quiescent, no enable pin) boosts VSW
(the switched system rail, 3.0-4.7 V) to a new +5V rail for VLED+.
L1 2.2 uH, 10 uF in and out. The existing switched net is named VSW here.
"""
from _common import load

s = load()

# Name the switched rail (SW1 pin 1 -> regulator input) so it can be reused.
(x, y), _ = s.pin('SW1', '1')
w = s.items_at(x, y)
assert len(w) == 1
end = [p for p in w[0][2] if p != (x, y)][0]
s.add_label('VSW', end[0], end[1], 0)

# VLED+ (pins 9 and 10 share one point with a +3.3V symbol on it).
(vx, vy), _ = s.pin('U5', '9')
assert s.pin('U5', '10')[0] == (vx, vy)
old = [r for r in s.symbols_at(vx, vy) if r.startswith('#PWR')]
assert len(old) == 1
rot = s.placement(old[0])[3]
s.remove_symbol(old[0])
s.add_power('+5V', vx, vy, rot)

# Step 5's box held only the 1.8 V regulator: narrow it and name it for its rail.
import re
blk = re.search(r'\n\t\(rectangle\n\t\t\(start 87.63 156.21\)\n\t\t\(end ([-\d.]+) ([-\d.]+)\)', s.s)
s.s = s.s.replace(blk.group(0), blk.group(0).replace('(end %s ' % blk.group(1), '(end 146.05 '), 1)
s.s = s.s.replace('(text "MAX30101 supplies (Rev B)"\n\t\t(exclude_from_sim no)\n\t\t(at 133.985 ',
                  '(text "1.8 V rail: MAX30101 VDD (Rev B)"\n\t\t(exclude_from_sim no)\n\t\t(at 116.84 ', 1)
assert '1.8 V rail: MAX30101 VDD' in s.s

# 5 V rail in its own section, below the processor block.
X0, Y0 = 203.2, 121.92
s.add_section('5 V rail: MAX30101 VLED+ (Rev B)', X0, Y0, 284.48, 170.18)
cap = s.add_lib_symbol('Device', 'C')
u = s.add_symbol(s.add_lib_symbol('Regulator_Switching', 'TPS613222ADBV'), s.next_ref('U'), 'TPS613222A', 243.84, 147.32,
                 footprint='Package_TO_SOT_SMD:SOT-23-5', fields={'MPN': 'TPS613222ADBVR', 'LCSC': 'C2071163'},
                 text_at=((-6.35, -8.89), (-6.35, -6.35)))
sw, _ = s.pin(u, '1')
vout, _ = s.pin(u, '4')
for nc in ('3', '5'):
    s.add_no_connect(*s.pin(u, nc)[0])
s.connect(u, '2', 'GND', power=True)

l1 = s.add_symbol(s.add_lib_symbol('Device', 'L'), s.next_ref('L'), '2.2uH', sw[0] - 7.62, sw[1], rot=90,
                  footprint='Inductor_SMD:L_Murata_DFE201610P', fields={'MPN': 'WPN201610H2R2MT', 'LCSC': 'C97005'},
                  text_at=((-2.54, -2.54), (-2.54, 3.81)))
a, _ = s.pin(l1, '1')
b, _ = s.pin(l1, '2')
mid = (b[0] + 1.27, b[1])
s.add_path(b, mid, sw)
s.add_symbol(s.add_lib_symbol('power', 'PWR_FLAG'), s.next_ref('#FLG0'), 'PWR_FLAG', mid[0], mid[1])

cx_in = a[0] - 5.08
cin = s.add_symbol(cap, s.next_ref('C'), '10uF', cx_in, a[1] + 6.35,
                   footprint='Capacitor_SMD:C_0603_1608Metric', fields={'LCSC': 'C19702'})
s.add_path(a, (cx_in, a[1]), s.pin(cin, '1')[0])
s.add_label('VSW', cx_in, a[1], 180)
s.connect(cin, '2', 'GND', power=True)

cx = vout[0] + 7.62
cout = s.add_symbol(cap, s.next_ref('C'), '10uF', cx, vout[1] + 6.35,
                    footprint='Capacitor_SMD:C_0603_1608Metric', fields={'LCSC': 'C19702'})
s.add_path(vout, (cx, vout[1]), s.pin(cout, '1')[0])
s.add_power('+5V', cx, vout[1])
s.connect(cout, '2', 'GND', power=True)

s.add_text('TPS613222A: fixed 5.0 V, 6.5 uA idle, no enable (always on).\n'
           'Feeds MAX30101 VLED+ (the green LED needs about 5 V).', X0 + 2.54, 162.56)
s.save()
print('VLED+ on +5V from', u, l1, cin, cout)
