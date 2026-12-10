"""Step 10: battery and motor on connectors instead of bare test pads.

Rev A: the battery (TP1 V_bat, TP2 GND) and the motor (TP7 motor+, TP8 motor-)
were soldered straight onto test pads, which is how the shipped unit lost its
TP1 pad. Rev B: J3 (battery) and J4 (motor), JST SH 1.0 mm 2-pin
(SM02B-SRSS-TB, LCSC C160402). Pin 1 is + on both.
"""
from _common import load

s = load()
conn2 = s.add_lib_symbol('Connector_Generic', 'Conn_01x02')
JST = dict(footprint='Connector_JST:JST_SH_SM02B-SRSS-TB_1x02-1MP_P1.00mm_Horizontal',
           fields={'MPN': 'SM02B-SRSS-TB', 'LCSC': 'C160402'})


def drop_tp(ref):
    """Remove a test point and the stub wire on its pin; return the stub's far end (or None)."""
    (x, y), _ = s.pin(ref, '1')
    w = s.items_at(x, y)
    s.remove_symbol(ref)
    if not w:
        return None
    assert len(w) == 1, (ref, w)
    s.remove_span(w[0][0], w[0][1])
    return [p for p in w[0][2] if p != (x, y)][0]


# Battery: J3 sits just below the old TP1 point, with pin 2 on the GND symbol
# that sat on TP2; a short wire brings V_bat down from the TP1 point to pin 1.
(b1, _), (b2, _) = s.pin('TP1', '1'), s.pin('TP2', '1')
s.remove_symbol('TP1')
s.remove_symbol('TP2')
j3 = s.add_symbol(conn2, s.next_ref('J'), 'Battery', b2[0] + 5.08, b2[1] - 2.54,
                  text_at=((3.81, -1.27), (3.81, 1.27)), **JST)
assert s.pin(j3, '2')[0] == b2
s.add_wire(b1, s.pin(j3, '1')[0])

# Motor: J4 (mirrored, pins to the right) takes over the TP7/TP8 wiring.
m_plus = drop_tp('TP7')
m_minus = drop_tp('TP8')
j4 = s.add_symbol(conn2, s.next_ref('J'), 'Motor', m_plus[0] - 5.08, m_plus[1], mirror='y',
                  text_at=((0, -3.81), (0, 6.35)), **JST)
# Centre the text: a mirrored symbol also mirrors left/right justification.
st, en, _ = s.find(j4)
s.s = s.s[:st] + s.s[st:en].replace('\n\t\t\t\t(justify left)', '') + s.s[en:]
assert s.pin(j4, '1')[0] == m_plus
s.add_wire(s.pin(j4, '2')[0], m_minus)
s.save()
print('battery', j3, 'motor', j4)
