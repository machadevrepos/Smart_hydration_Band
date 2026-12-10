"""Step 7: BMI270 interface pins.

CSB (pin 12): Rev A ran it to P0.23 with no pull-up. The BMI270 picks I2C or
SPI from CSB at power-up, so until the firmware drove P0.23 high the interface
was undefined. Rev B ties CSB to +3.3V (VDDIO): I2C permanently. P0.23 is freed.

OSDO (pin 11): an output (OIS SPI data out), tied to GND in Rev A, which ERC
flagged as an output driving a power net. Rev B leaves it unconnected, as the
BMI270 I2C connection diagram does.
"""
from _common import load


def drop_wire_and_label(s, ref, num, label):
    (x, y), _ = s.pin(ref, num)
    w = s.items_at(x, y)
    assert len(w) == 1, (ref, num, w)
    end = [p for p in w[0][2] if p != (x, y)][0]
    labels = [(st, en) for st, en, _ in s.items_at(end[0], end[1], kinds=('label',))
              if s.s[st:en].lstrip().startswith('(label "%s"' % label)]
    assert len(labels) == 1, labels
    s.remove_span(*labels[0])
    s.remove_span(w[0][0], w[0][1])
    return x, y


s = load()

# CSB: off the CS net, onto +3.3V.
drop_wire_and_label(s, 'U6', '12', 'CS')
s.connect('U6', '12', '+3.3V', stub=7.62, power=True)

# P0.23 (U8 pin 35) is no longer used.
x, y = drop_wire_and_label(s, 'U8', '35', 'CS')
s.add_no_connect(x, y)

# OSDO: remove the GND symbol on the pin, leave it open.
(x, y), _ = s.pin('U6', '11')
gnd = [r for r in s.symbols_at(x, y) if r.startswith('#PWR')]
assert len(gnd) == 1
s.remove_symbol(gnd[0])
s.add_no_connect(x, y)
s.save()
print('CSB -> +3.3V, P0.23 free, OSDO open')
