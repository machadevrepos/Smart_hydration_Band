"""Step 8: MAX30101 interrupt to the processor.

Rev A left INT (U5 pin 13, open-drain, active low) unconnected, so the firmware
has to poll the sensor's FIFO over I2C.
Rev B: INT -> new net PPG_INT -> P0.12 (U8 pin 13), with R15 10k pull-up to +3.3V.
P0.12 is unused by the firmware and by the nRF52 DK board defaults
(P0.22 and P0.23 are avoided: the firmware still drives them).
"""
from _common import load

s = load()


def clear_nc(ref, num):
    (x, y), _ = s.pin(ref, num)
    nc = s.items_at(x, y, kinds=('no_connect',))
    assert len(nc) == 1
    s.remove_span(nc[0][0], nc[0][1])
    return x, y


# Sensor side: INT -> junction with the pull-up -> label going down.
x, y = clear_nc('U5', '13')
jx = 64.77
r = s.add_symbol(s.add_lib_symbol('Device', 'R'), s.next_ref('R'), '10k', jx, 72.39,
                 footprint='Resistor_SMD:R_0402_1005Metric', fields={'LCSC': 'C25744'})
s.add_path((x, y), (jx, y), (jx, y + 2.54))
s.add_path(s.pin(r, '2')[0], (jx, y))
s.add_junction(jx, y)
s.add_label('PPG_INT', jx, y + 2.54, 270)
s.connect(r, '1', '+3.3V', power=True, stub=0)

# Processor side: P0.12.
clear_nc('U8', '13')
s.connect('U8', '13', 'PPG_INT')
s.save()
print('U5 INT -> PPG_INT -> P0.12, pull-up', r)
