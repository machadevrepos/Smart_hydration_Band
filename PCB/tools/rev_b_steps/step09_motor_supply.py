"""Step 9: vibration motor supplied from VSW through a series resistor.

Rev A: motor+ (TP7) and the flyback diode D1 on +3.3V. Each buzz pulled the
processor's regulated rail down and could reset the board on a low battery.
Rev B: motor+ on VSW (the switched system rail, before the 3.3 V regulator)
through R16. The firmware switches the motor fully on (no PWM), and VSW is
3.0-4.2 V on battery and about 4.7 V on USB while the coin motor is rated about
3 V; R16 (18 ohm, about 75 mA motor current) holds it near its rating.
If the firmware later drives P0.24 with PWM scaled by battery voltage,
R16 can become 0 ohm.
"""
from _common import load

s = load()

(dx, dy), _ = s.pin('D1', '1')
wires = s.items_at(dx, dy)
assert len(wires) == 1
node = [p for p in wires[0][2] if p != (dx, dy)][0]
pwr = [r for r in s.symbols_at(*node) if r.startswith('#PWR')]
assert len(pwr) == 1
s.remove_symbol(pwr[0])

r = s.add_symbol(s.add_lib_symbol('Device', 'R'), s.next_ref('R'), '18', node[0], node[1] - 5.08,
                 footprint='Resistor_SMD:R_0805_2012Metric',
                 fields={'MPN': 'RC0805FR-0718RL', 'LCSC': 'C137583'},
                 text_at=((-6.35, -1.27), (-6.35, 1.27)))
bottom, _ = s.pin(r, '2')
top, _ = s.pin(r, '1')
s.add_wire(bottom, node)
s.add_path(top, (top[0] + 5.08, top[1]))
s.add_label('VSW', top[0] + 5.08, top[1], 0)
s.save()
print('motor+ via', r, 'from VSW')
