"""Step 2: charger regulates to 4.20 V (MCP73831-2) instead of 4.50 V (MCP73831-5).

A standard single-cell LiPo is charged to 4.20 V; the -5 variant would overcharge it.
Same package and pinout, so no connection changes. R3 (charge current) is set later,
once the battery is chosen.
"""
from _common import load

s = load()
old = s.placement('U2')[0]
new = s.add_lib_symbol('Battery_Management', 'MCP73831-2-OT')
assert s.lib_pins(old) == s.lib_pins(new), 'pinout differs'
s.set_lib_id('U2', new)
s.set_property('U2', 'Value', 'MCP73831-2-OT')
s.set_property('U2', 'Description', 'Li-ion/LiPo charger, 4.20 V regulation, SOT-23-5')
s.set_property('U2', 'Datasheet', 'http://ww1.microchip.com/downloads/en/DeviceDoc/20001984g.pdf')
s.set_property('U2', 'MPN', 'MCP73831T-2ACI/OT')
s.set_property('U2', 'LCSC', 'C424093')
s.drop_unused_lib_symbols()
s.save()
print('U2 ->', new)
