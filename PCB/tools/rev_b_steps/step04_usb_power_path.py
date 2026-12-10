"""Step 4: USB can power the board (load-sharing power path).

Rev A: VBUS fed only the charger; the board ran from the battery alone.
Rev B (Microchip AN1149 load sharing):
  VBUS --D5 (Schottky)--> SYS
  V_bat --Q2 (P-MOSFET, drain on battery, source on SYS)--> SYS
  Q2 gate on VBUS, R14 pulls VBUS/gate low when USB is unplugged.
On USB, Q2 is off and the board runs from VBUS while the battery charges.
Without USB, Q2 turns on and the battery feeds SYS. SW1 now switches SYS.
"""
from _common import load

s = load()

# SW1 common moves from V_bat to the new SYS net.
(sx, sy), _ = s.pin('SW1', '2')
wires = s.items_at(sx, sy)
assert len(wires) == 1, wires
(jx, jy) = [p for p in wires[0][2] if p != (sx, sy)][0]
s.remove_span(wires[0][0], wires[0][1])
for st, en, _ in s.items_at(jx, jy, kinds=('junction',)):
    s.remove_span(st, en)  # only the wire to the left and TP1 meet here now
s.connect('SW1', '2', 'SYS')

# New section with the power path.
X0, Y0 = 13.97, 156.21
s.add_section('USB power path (Rev B)', X0, Y0, X0 + 71.12, Y0 + 41.91)

d5 = s.add_symbol(s.add_lib_symbol('Device', 'D_Schottky'), 'D5', 'B5819W', 53.34, 175.26,
                  footprint='Diode_SMD:D_SOD-123', fields={'MPN': 'B5819W SL', 'LCSC': 'C8598'})
s.connect(d5, '2', 'VBUS', power=True)
s.connect(d5, '1', 'SYS')

q2 = s.add_symbol(s.add_lib_symbol('Transistor_FET', 'AO3401A'), s.next_ref('Q'), 'AO3401A', 33.02, 187.96,
                  rot=270, footprint='Package_TO_SOT_SMD:SOT-23', fields={'MPN': 'AO3401A', 'LCSC': 'C15127'},
                  text_at=((5.08, -6.35), (5.08, -3.81)))
s.connect(q2, '3', 'V_bat')
s.connect(q2, '2', 'SYS')
s.connect(q2, '1', 'VBUS', power=True)

r = s.add_symbol(s.add_lib_symbol('Device', 'R'), s.next_ref('R'), '100k', 73.66, 182.88,
                 footprint='Resistor_SMD:R_0402_1005Metric', fields={'LCSC': 'C25741'})
s.connect(r, '1', 'VBUS', power=True)
s.connect(r, '2', 'GND', power=True)

s.add_text('On USB: D5 feeds SYS, Q2 is off, the battery charges.\\n'
           'On battery: %s holds the gate low, Q2 connects V_bat to SYS.\\n'
           'SW1 switches SYS to the regulator.' % r, X0 + 2.54, Y0 + 6.35)
s.save()
print('power path:', d5, q2, r)
