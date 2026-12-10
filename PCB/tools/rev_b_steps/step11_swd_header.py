"""Step 11: SWD programming header instead of four 1 mm test pads.

Rev A: TP3 (+3.3V), TP4 (SWDCLK), TP5 (SWDIO), TP6 (GND), small pads that need
fine probes or soldered wires to program the board.
Rev B: J5, a 1x4 2.54 mm footprint in the same order. Not fitted at assembly
(DNP): program through a 2.54 mm pogo clip or a header soldered by hand, with
any low-cost SWD probe.
"""
from _common import load

s = load()
conn4 = s.add_lib_symbol('Connector_Generic', 'Conn_01x04')

far = []
for tp in ('TP3', 'TP4', 'TP5', 'TP6'):
    (x, y), _ = s.pin(tp, '1')
    w = s.items_at(x, y)
    assert len(w) == 1, (tp, w)
    far.append([p for p in w[0][2] if p != (x, y)][0])
    s.remove_span(w[0][0], w[0][1])
    s.remove_symbol(tp)

X, Y = 139.7, far[1][1]
j5 = s.add_symbol(conn4, s.next_ref('J'), 'SWD', X, Y, mirror='y',
                  footprint='Connector_PinHeader_2.54mm:PinHeader_1x04_P2.54mm_Vertical',
                  text_at=((0, -8.89), (0, -6.35)))
st, en, _ = s.find(j5)
blk = s.s[st:en].replace('\n\t\t\t\t(justify left)', '').replace('(dnp no)', '(dnp yes)', 1)
s.s = s.s[:st] + blk + s.s[en:]
for n, end in zip('1234', far):
    p, _ = s.pin(j5, n)
    assert p[1] == end[1], (n, p, end)
    s.add_wire(p, end)
s.add_text('J5 not fitted:\\nuse a 2.54 mm pogo clip\\nor solder a header.', 137.16, 83.82)
s.save()
print('SWD header', j5)
