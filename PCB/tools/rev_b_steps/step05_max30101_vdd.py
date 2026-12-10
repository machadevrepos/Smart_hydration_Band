"""Step 5: MAX30101 VDD from a 1.8 V regulator.

Rev A: VDD (pin 11) on +3.3V. The MAX30101 VDD is rated 1.7-2.0 V (absolute
maximum 2.2 V), so Rev A ran the sensor above its absolute maximum.
Rev B: U9 AP2112K-1.8 from +3.3V supplies a new +1V8 rail for VDD only.
VLED+ stays on +3.3V until step 6. The I2C pins tolerate the 3.3 V pull-ups
(MAX30101 SDA/SCL absolute maximum 6 V), so no level shifting is needed.
"""
from _common import load

s = load()

# Pin 11: drop the short wire to +3.3V, put +1V8 on the pin.
(px, py), _ = s.pin('U5', '11')
wires = s.items_at(px, py)
assert len(wires) == 1
end = [p for p in wires[0][2] if p != (px, py)][0]
pwr = s.symbols_at(*end)
assert len(pwr) == 1 and pwr[0].startswith('#PWR')
s.remove_span(wires[0][0], wires[0][1])
s.remove_symbol(pwr[0])
s.connect('U5', '11', '+1V8', power=True)

# Supplies section (step 6 adds the 5 V boost on its right half).
X0, Y0 = 87.63, 156.21
s.add_section('MAX30101 supplies (Rev B)', X0, Y0, X0 + 92.71, Y0 + 41.91)

reg = s.add_symbol(s.add_lib_symbol('Regulator_Linear', 'AP2112K-1.8'), s.next_ref('U'), 'AP2112K-1.8', 113.03, 180.34,
                   footprint='Package_TO_SOT_SMD:SOT-23-5', fields={'MPN': 'AP2112K-1.8TRG1', 'LCSC': 'C176944'},
                   text_at=((5.08, 7.62), (5.08, 10.16)))
vin, _ = s.pin(reg, '1')
en, _ = s.pin(reg, '3')
vout, _ = s.pin(reg, '5')
nc, _ = s.pin(reg, '4')
s.add_no_connect(*nc)
s.connect(reg, '2', 'GND', power=True)

cap = s.add_lib_symbol('Device', 'C')
xin, xout = 99.06, 132.08
cin = s.add_symbol(cap, s.next_ref('C'), '1uF', xin, 184.15,
                   footprint='Capacitor_SMD:C_0402_1005Metric', fields={'LCSC': 'C52923'})
cout = s.add_symbol(cap, s.next_ref('C'), '1uF', xout, 184.15,
                    footprint='Capacitor_SMD:C_0402_1005Metric', fields={'LCSC': 'C52923'})

# Input: +3.3V -> VIN, EN tied to VIN, input capacitor.
s.add_path(vin, (xin, vin[1]), s.pin(cin, '1')[0])
s.add_path(en, (en[0] - 2.54, en[1]), (en[0] - 2.54, vin[1]))
s.add_junction(en[0] - 2.54, vin[1])
s.add_junction(xin, vin[1])
s.add_power('+3.3V', xin, vin[1])
s.connect(cin, '2', 'GND', power=True)

# Output: VOUT -> +1V8, output capacitor.
s.add_path(vout, (xout, vout[1]), s.pin(cout, '1')[0])
s.add_junction(xout, vout[1])
s.add_power('+1V8', xout, vout[1])
s.connect(cout, '2', 'GND', power=True)

s.add_text('MAX30101 VDD is rated 1.7-2.0 V (abs. max 2.2 V).\\nPlace the +1V8 capacitor next to U5 pin 11.',
           X0 + 2.54, Y0 + 6.35)
s.save()
print('VDD on +1V8 from', reg)
