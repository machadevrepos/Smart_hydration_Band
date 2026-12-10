"""Small helpers for scripted edits of a single-sheet KiCad 10 schematic.

Edits are made on the file text so a step changes only what it touches.
Coordinates are sheet millimetres; keep them on the 1.27 mm grid.
"""
import math
import os
import re
import uuid as _uuid

STOCK = os.environ.get('KICAD_SYMBOLS', 'D:/Softwares/KiCAD/share/kicad/symbols')


def uid():
    return str(_uuid.uuid4())


def block_end(s, i):
    """Index just past the S-expression that starts with '(' at s[i]."""
    depth, j, n = 0, i, len(s)
    while j < n:
        c = s[j]
        if c == '"':
            j += 1
            while s[j] != '"':
                j += 2 if s[j] == '\\' else 1
        elif c == '(':
            depth += 1
        elif c == ')':
            depth -= 1
            if depth == 0:
                return j + 1
        j += 1
    raise ValueError('unbalanced expression at %d' % i)


def fmt(v):
    v = round(v, 4)
    return str(int(v)) if v == int(v) else ('%.4f' % v).rstrip('0').rstrip('.')


def reindent(block, delta):
    """Shift every line after the first by delta tabs."""
    lines = block.split('\n')
    return '\n'.join([lines[0]] + ['\t' * delta + ln for ln in lines[1:]])


class Schematic:
    def __init__(self, path):
        self.path = path
        self.s = open(path, encoding='utf8').read()
        self.root = re.search(r'\(uuid "([^"]+)"\)', self.s).group(1)
        self.project = re.search(r'\(project "([^"]+)"', self.s).group(1)

    def save(self):
        with open(self.path, 'w', encoding='utf8', newline='\n') as f:
            f.write(self.s)

    # ---------- lookup ----------
    def _lib_span(self):
        i = self.s.index('\n\t(lib_symbols') + 1
        return i, block_end(self.s, i)

    def lib_symbol(self, lib_id):
        a, b = self._lib_span()
        i = self.s.find('\n\t\t(symbol "%s"' % lib_id, a, b)
        if i < 0:
            return None
        return self.s[i + 1:block_end(self.s, i + 1)]

    def instances(self):
        """Yield (start, end, lib_id, ref) of placed symbols."""
        a, b = self._lib_span()
        for m in re.finditer(r'\n\t\(symbol\n\t\t\(lib_id "([^"]+)"', self.s):
            st = m.start() + 1
            en = block_end(self.s, st)
            ref = re.search(r'\(property "Reference" "([^"]+)"', self.s[st:en]).group(1)
            yield st, en, m.group(1), ref

    def find(self, ref):
        for st, en, lib, r in self.instances():
            if r == ref:
                return st, en, lib
        raise KeyError(ref)

    def refs(self):
        return [r for *_, r in self.instances()]

    def next_ref(self, prefix):
        nums = [int(m.group(1)) for r in self.refs() for m in [re.fullmatch(re.escape(prefix) + r'(\d+)', r)] if m]
        return '%s%d' % (prefix, max(nums + [0]) + 1)

    def placement(self, ref):
        st, en, lib = self.find(ref)
        blk = self.s[st:en]
        x, y, rot = map(float, re.search(r'\n\t\t\(at ([-\d.]+) ([-\d.]+) ([-\d.]+)\)', blk).groups())
        mir = re.search(r'\n\t\t\(mirror ([xy])\)', blk)
        return lib, x, y, rot, mir.group(1) if mir else None

    def lib_pins(self, lib_id):
        """{number: (x, y, angle)} in library coordinates (y up)."""
        blk = self.lib_symbol(lib_id)
        pins = {}
        for m in re.finditer(r'\(pin \w+ \w+\s*\(at ([-\d.]+) ([-\d.]+) ([-\d.]+)\).*?\(number "([^"]+)"', blk, re.S):
            pins.setdefault(m.group(4), (float(m.group(1)), float(m.group(2)), float(m.group(3))))
        return pins

    def pin(self, ref, num):
        """Sheet position of a pin's connection point and its outward direction (dx, dy)."""
        lib, X, Y, rot, mir = self.placement(ref)
        px, py, ang = self.lib_pins(lib)[num]
        ox, oy = -math.cos(math.radians(ang)), -math.sin(math.radians(ang))  # outward, lib coords
        if mir == 'x':
            py, oy = -py, -oy
        elif mir == 'y':
            px, ox = -px, -ox
        r = math.radians(rot)
        c, s_ = round(math.cos(r)), round(math.sin(r))
        rx, ry = px * c - py * s_, px * s_ + py * c
        dx, dy = ox * c - oy * s_, ox * s_ + oy * c
        return (round(X + rx, 4), round(Y - ry, 4)), (round(dx), round(-dy))

    # ---------- library ----------
    def _stock(self, lib, name):
        s = open(os.path.join(STOCK, lib + '.kicad_sym'), encoding='utf8').read()
        i = s.find('\n\t(symbol "%s"' % name)
        if i < 0:
            raise KeyError('%s:%s' % (lib, name))
        return s, s[i + 1:block_end(s, i + 1)]

    def add_lib_symbol(self, lib, name):
        """Embed a stock symbol as lib_id 'lib:name' (flattening 'extends')."""
        lib_id = '%s:%s' % (lib, name)
        if self.lib_symbol(lib_id):
            return lib_id
        _, blk = self._stock(lib, name)
        ext = re.search(r'\n\t\t\(extends "([^"]+)"\)', blk)
        if ext:
            parent = ext.group(1)
            _, pblk = self._stock(lib, parent)
            props = ''.join(re.findall(r'\n\t\t\(property .*?\n\t\t\)', blk, re.S))
            body = re.sub(r'\n\t\t\(property .*?\n\t\t\)', '', pblk, flags=re.S)
            k = body.index('\n\t\t(symbol "')
            body = body[:k] + props + body[k:]
            body = body.replace('(symbol "%s_' % parent, '(symbol "%s_' % name)
            blk = body.replace('(symbol "%s"' % parent, '(symbol "%s"' % name, 1)
        blk = '\t' + reindent(blk.replace('(symbol "%s"' % name, '(symbol "%s"' % lib_id, 1), 1)
        a, b = self._lib_span()
        self.s = self.s[:b - 3] + '\n' + blk + self.s[b - 3:]
        return lib_id

    # ---------- placing ----------
    def _prop(self, name, value, x, y, hide, t='\t\t', justify=None, angle=0):
        h = '\n%s\t(hide yes)' % t if hide else ''
        j = '\n{t}\t\t(justify %s)'.format(t=t) % justify if justify else ''
        return ('\n{t}(property "{n}" "{v}"\n{t}\t(at {x} {y} {a}){h}\n{t}\t(show_name no)\n{t}\t(do_not_autoplace no)'
                '\n{t}\t(effects\n{t}\t\t(font\n{t}\t\t\t(size 1.27 1.27)\n{t}\t\t){j}\n{t}\t)\n{t})').format(
            t=t, n=name, v=value, x=fmt(x), y=fmt(y), h=h, j=j, a=fmt(angle))

    def lib_field_offset(self, lib_id, name, rot):
        """Sheet offset of a library field (Reference/Value) for a symbol rotated by rot."""
        blk = self.lib_symbol(lib_id)
        m = re.search(r'\(property "%s" "[^"]*"\s*\(at ([-\d.]+) ([-\d.]+)' % name, blk)
        px, py = (float(m.group(1)), float(m.group(2))) if m else (0.0, 3.81 if name == 'Reference' else -3.81)
        r = math.radians(rot)
        c, s_ = round(math.cos(r)), round(math.sin(r))
        return px * c - py * s_, -(px * s_ + py * c)

    def add_symbol(self, lib_id, ref, value, x, y, rot=0, footprint='', fields=None, in_bom=True, text_at=None, mirror=None):
        """text_at=((ref_dx, ref_dy), (val_dx, val_dy)) places reference/value text by hand (left-justified)."""
        pins = self.lib_pins(lib_id)
        rx, ry = self.lib_field_offset(lib_id, 'Reference', rot)
        vx, vy = self.lib_field_offset(lib_id, 'Value', rot)
        just = None
        if len(pins) == 2 and not ref.startswith('#'):
            r = math.radians(rot)
            xs = {round(px * round(math.cos(r)) - py * round(math.sin(r)), 3) for px, py, _ in pins.values()}
            if len(xs) == 1:  # vertical two-pin part: text to the right, as in Rev A
                rx, ry, vx, vy, just = 2.54, -1.27, 2.54, 1.27, 'left'
        if text_at:
            (rx, ry), (vx, vy), just = text_at[0], text_at[1], 'left'
        fa = 0 if ref.startswith('#') else (360 - rot) % 360  # keep text horizontal on rotated parts
        props = self._prop('Reference', ref, x + rx, y + ry, ref.startswith('#'), justify=just, angle=fa)
        props += self._prop('Value', value, x + vx, y + vy, ref.startswith('#FLG'), justify=just, angle=fa)
        props += self._prop('Footprint', footprint, x, y, True)
        props += self._prop('Datasheet', '', x, y, True)
        for k, v in (fields or {}).items():
            props += self._prop(k, v, x, y, True)
        pin_txt = ''.join('\n\t\t(pin "%s"\n\t\t\t(uuid "%s")\n\t\t)' % (n, uid()) for n in pins)
        yn = 'yes' if in_bom else 'no'
        blk = ('\n\t(symbol\n\t\t(lib_id "{lib}")\n\t\t(at {x} {y} {r}){mir}\n\t\t(unit 1)\n\t\t(body_style 1)\n\t\t(exclude_from_sim no)'
               '\n\t\t(in_bom {yn})\n\t\t(on_board {yn})\n\t\t(in_pos_files {yn})\n\t\t(dnp no)\n\t\t(fields_autoplaced yes)\n\t\t(uuid "{u}"){props}{pins}'
               '\n\t\t(instances\n\t\t\t(project "{p}"\n\t\t\t\t(path "/{root}"\n\t\t\t\t\t(reference "{ref}")\n\t\t\t\t\t(unit 1)\n\t\t\t\t)\n\t\t\t)\n\t\t)\n\t)\n'
               ).format(lib=lib_id, x=fmt(x), y=fmt(y), r=fmt(rot), yn=yn, u=uid(), props=props, pins=pin_txt,
                        p=self.project, root=self.root, ref=ref,
                        mir='\n\t\t(mirror %s)' % mirror if mirror else '')
        self._append(blk)
        return ref

    def _append(self, blk):
        i = self.s.rindex('\n\t(sheet_instances')
        self.s = self.s[:i] + '\n' + blk.strip('\n') + '\n' + self.s[i:]

    def add_power(self, name, x, y, rot=0):
        lib_id = self.add_lib_symbol('power', name)
        return self.add_symbol(lib_id, self._next_pwr(), name, x, y, rot, in_bom=False)

    def _next_pwr(self):
        nums = [int(r[4:]) for r in self.refs() if re.fullmatch(r'#PWR\d+', r)]
        return '#PWR%03d' % (max(nums + [0]) + 1)

    def add_wire(self, a, b):
        self._append(('\t(wire\n\t\t(pts\n\t\t\t(xy {} {}) (xy {} {})\n\t\t)\n\t\t(stroke\n\t\t\t(width 0)\n\t\t\t(type default)'
                      '\n\t\t)\n\t\t(uuid "{}")\n\t)').format(fmt(a[0]), fmt(a[1]), fmt(b[0]), fmt(b[1]), uid()))

    def add_label(self, name, x, y, angle=0):
        just = {0: 'left bottom', 90: 'left bottom', 180: 'right bottom', 270: 'right bottom'}[angle % 360]
        self._append(('\t(label "{n}"\n\t\t(at {x} {y} {a})\n\t\t(effects\n\t\t\t(font\n\t\t\t\t(size 1.27 1.27)\n\t\t\t)'
                      '\n\t\t\t(justify {j})\n\t\t)\n\t\t(uuid "{u}")\n\t)').format(n=name, x=fmt(x), y=fmt(y), a=angle, j=just, u=uid()))

    def add_junction(self, x, y):
        self._append('\t(junction\n\t\t(at {} {})\n\t\t(diameter 0)\n\t\t(color 0 0 0 0)\n\t\t(uuid "{}")\n\t)'.format(
            fmt(x), fmt(y), uid()))

    def add_path(self, *pts):
        """Wires through a list of points."""
        for a, b in zip(pts, pts[1:]):
            self.add_wire(a, b)

    def add_no_connect(self, x, y):
        self._append('\t(no_connect\n\t\t(at {} {})\n\t\t(uuid "{}")\n\t)'.format(fmt(x), fmt(y), uid()))

    def add_text(self, text, x, y, size=1.27, bold=False):
        b = '\n\t\t\t\t(thickness 0.254)\n\t\t\t\t(bold yes)' if bold else ''
        self._append(('\t(text "{t}"\n\t\t(exclude_from_sim no)\n\t\t(at {x} {y} 0)\n\t\t(effects\n\t\t\t(font\n\t\t\t\t(size {s} {s}){b}'
                      '\n\t\t\t)\n\t\t\t(justify left top)\n\t\t)\n\t\t(uuid "{u}")\n\t)').format(
            t=text.replace('"', '\\"').replace('\n', '\\n'), x=fmt(x), y=fmt(y), s=fmt(size), b=b, u=uid()))

    def add_section(self, title, x1, y1, x2, y2):
        """Section box with a bold italic title, in the Rev A style."""
        self._append(('\t(rectangle\n\t\t(start {} {})\n\t\t(end {} {})\n\t\t(stroke\n\t\t\t(width 0)\n\t\t\t(type default)\n\t\t)'
                      '\n\t\t(fill\n\t\t\t(type none)\n\t\t)\n\t\t(uuid "{}")\n\t)').format(fmt(x1), fmt(y1), fmt(x2), fmt(y2), uid()))
        self._append(('\t(text "{t}"\n\t\t(exclude_from_sim no)\n\t\t(at {x} {y} 0)\n\t\t(effects\n\t\t\t(font\n\t\t\t\t(size 1.524 1.524)'
                      '\n\t\t\t\t(thickness 0.254)\n\t\t\t\t(bold yes)\n\t\t\t\t(italic yes)\n\t\t\t)\n\t\t)\n\t\t(uuid "{u}")\n\t)').format(
            t=title, x=fmt((x1 + x2) / 2), y=fmt(y1 + 3.81), u=uid()))

    def connect(self, ref, num, net, stub=2.54, power=False):
        """Wire stub out of a pin, ending in a net label (or a power symbol)."""
        (x, y), (dx, dy) = self.pin(ref, num)
        ex, ey = round(x + dx * stub, 4), round(y + dy * stub, 4)
        if stub:
            self.add_wire((x, y), (ex, ey))
        if power:
            # Upright symbols; flip only when the stub points into the symbol's body.
            if net == 'GND':
                rot = 180 if (dx, dy) == (0, -1) else 0
            else:
                rot = 180 if (dx, dy) == (0, 1) else 0
            self.add_power(net, ex, ey, rot)
        else:
            ang = {(1, 0): 0, (0, -1): 90, (-1, 0): 180, (0, 1): 270}[(dx, dy)]
            self.add_label(net, ex, ey, ang)

    # ---------- removing ----------
    def items_at(self, x, y, kinds=('wire',)):
        """Top-level wires (or other kinds) with a point at (x, y)."""
        out = []
        for k in kinds:
            for m in re.finditer(r'\n\t\(%s[\n ]' % k, self.s):
                st = m.start() + 1
                en = block_end(self.s, st)
                pts = [(float(a), float(b)) for a, b in re.findall(r'\((?:xy|at) ([-\d.]+) ([-\d.]+)', self.s[st:en])[:2]]
                if any(abs(px - x) < 1e-3 and abs(py - y) < 1e-3 for px, py in pts):
                    out.append((st, en, pts))
        return out

    def symbols_at(self, x, y):
        """References of placed symbols whose anchor is at (x, y) (power symbols sit on their pin)."""
        out = []
        for st, en, lib, ref in self.instances():
            X, Y = map(float, re.search(r'\n\t\t\(at ([-\d.]+) ([-\d.]+)', self.s[st:en]).groups())
            if abs(X - x) < 1e-3 and abs(Y - y) < 1e-3:
                out.append(ref)
        return out

    def remove_span(self, st, en):
        while self.s[en:en + 1] == '\n':
            en += 1
        self.s = self.s[:st] + self.s[en:]

    def remove_symbol(self, ref):
        st, en, _ = self.find(ref)
        self.remove_span(st, en)

    def set_property(self, ref, name, value):
        st, en, _ = self.find(ref)
        blk = self.s[st:en]
        new, n = re.subn(r'(\(property "%s" )"[^"]*"' % re.escape(name), r'\1"%s"' % value.replace('\\', r'\\'), blk, count=1)
        if not n:
            x, y = re.search(r'\n\t\t\(at ([-\d.]+) ([-\d.]+)', blk).groups()
            i = blk.index('\n\t\t(pin ')
            new = blk[:i] + self._prop(name, value, float(x), float(y), True) + blk[i:]
        self.s = self.s[:st] + new + self.s[en:]

    def set_lib_id(self, ref, lib_id):
        st, en, _ = self.find(ref)
        blk = re.sub(r'\(lib_id "[^"]+"\)', '(lib_id "%s")' % lib_id, self.s[st:en], count=1)
        self.s = self.s[:st] + blk + self.s[en:]

    def drop_unused_lib_symbols(self):
        used = {lib for _a, _b, lib, _r in self.instances()}
        a, b = self._lib_span()
        for m in list(re.finditer(r'\n\t\t\(symbol "([^"]+)"', self.s[a:b]))[::-1]:
            if m.group(1) not in used:
                st = a + m.start()
                self.s = self.s[:st] + self.s[block_end(self.s, st + 3):]
