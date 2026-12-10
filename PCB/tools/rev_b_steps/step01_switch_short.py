"""Step 1: SW1 no longer shorts the battery to GND in the OFF position.

Rev A: SW1 common (pin 2) = V_bat, pin 1 = regulator input, pin 3 = GND.
Sliding to OFF connected the battery straight to GND.
Rev B: pin 3 is left unconnected; OFF simply opens the circuit.
"""
from _common import load

s = load()
(x, y), _ = s.pin('SW1', '3')
gnd = [r for r in s.symbols_at(x, y) if r.startswith('#PWR')]
assert len(gnd) == 1, gnd
s.remove_symbol(gnd[0])
assert not s.items_at(x, y), 'wire still on SW1 pin 3'
s.add_no_connect(x, y)
s.save()
print('removed', gnd[0], 'from SW1 pin 3; added no-connect')
