"""Step 12: WS2812 status LED on the 5 V rail, data through a level shifter.

Rev A: D4 (WS2812, rated 3.5-5.3 V) on +3.3V, below its supply rating; colours
were dim and the blue channel unreliable.
Rev B: D4 VDD/VCC on +5V (the step 6 boost). At 5 V the WS2812 data input needs
0.7 x VDD = 3.5 V, above the 3.3 V logic level, so U11 74AHCT1G125 (TTL input
thresholds, powered from +5V) buffers LED_DATA into a new net LED_DIN.
"""
from _common import load

s = load()

# D4 supply: the +3.3V symbol inside the RGB Status LED box becomes +5V.
box = (107.3, 108.6, 157.5, 139.1)
pwr = [r for r in s.refs() if r.startswith('#PWR')
       and s.placement(r)[0] == 'power:+3.3V'
       and box[0] < s.placement(r)[1] < box[2] and box[1] < s.placement(r)[2] < box[3]]
assert len(pwr) == 1, pwr
_, px, py, prot, _ = s.placement(pwr[0])
s.remove_symbol(pwr[0])
s.add_power('+5V', px, py, prot)

# D4 data input: the LED_DATA label on DIN's wire becomes LED_DIN.
(dx, dy), _ = s.pin('D4', '2')
w = s.items_at(dx, dy)
assert len(w) == 1
end = [p for p in w[0][2] if p != (dx, dy)][0]
lbl = [(a, b) for a, b, _ in s.items_at(end[0], end[1], kinds=('label',))
       if s.s[a:b].lstrip().startswith('(label "LED_DATA"')]
assert len(lbl) == 1
a, b = lbl[0]
s.s = s.s[:a] + s.s[a:b].replace('(label "LED_DATA"', '(label "LED_DIN"', 1) + s.s[b:]

# Level shifter in its own box to the right of the LED, data flowing top to bottom.
s.add_section('LED data level shifter (Rev B)', 160.02, 93.98, 200.66, 149.86)
X, Y = 177.8, 124.46
u = s.add_symbol(s.add_lib_symbol('74xGxx', '74AHCT1G125'), s.next_ref('U'), '74AHCT1G125', X, Y, rot=270,
                 footprint='Package_TO_SOT_SMD:SOT-23-5',
                 fields={'MPN': 'SN74AHCT1G125DBVR', 'LCSC': 'C7484'},
                 text_at=((-16.51, 3.81), (-16.51, 6.35)))
s.connect(u, '2', 'LED_DATA', stub=0)
s.connect(u, '4', 'LED_DIN', stub=0)
s.connect(u, '5', '+5V', power=True)
s.connect(u, '1', 'GND', power=True)   # OE is active low: always enabled
s.connect(u, '3', 'GND', power=True)
c = s.add_symbol(s.add_lib_symbol('Device', 'C'), s.next_ref('C'), '100nF', 196.85, 133.35,
                 footprint='Capacitor_SMD:C_0402_1005Metric', fields={'LCSC': 'C1525'}, text_at=((-7.62, -1.27), (-7.62, 1.27)))
s.connect(c, '1', '+5V', power=True)
s.connect(c, '2', 'GND', power=True)
s.add_text('WS2812 DIN needs\\n0.7 x VDD = 3.5 V.\\nAHCT input takes\\n3.3 V logic.', 181.61, 101.6)
s.save()
print('D4 on +5V, data via', u, 'decoupling', c)
