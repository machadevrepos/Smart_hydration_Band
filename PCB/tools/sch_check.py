"""Check a schematic step: ERC summary, netlist diff, sheet render.

  python sch_check.py erc    <sch>
  python sch_check.py diff   <old.kicad_sch | git:REV> <new.kicad_sch>
  python sch_check.py render <sch> <out.png>
"""
import collections
import os
import re
import subprocess
import sys
import tempfile

CLI = os.environ.get('KICAD_CLI', 'D:/Softwares/KiCAD/bin/kicad-cli.exe')
CHROME = os.environ.get('CHROME', 'C:/Program Files/Google/Chrome/Application/chrome.exe')
BASELINE = {'lib_symbol_issues': 4, 'footprint_link_issues': 2, 'lib_symbol_mismatch': 1, 'pin_to_pin': 2}


def run(*args):
    return subprocess.run([CLI, *args], capture_output=True, text=True)


def erc(sch):
    out = os.path.join(tempfile.mkdtemp(), 'erc.rpt')
    run('sch', 'erc', '--severity-all', '--format', 'report', '-o', out, sch)
    txt = open(out, encoding='utf8').read()
    items = re.findall(r'^\[(\w+)\]: (.*?)\n((?:    .*\n)*)', txt, re.M)
    counts = collections.Counter(k for k, _, _ in items)
    return counts, items


def netlist(sch):
    """{(ref, pin): net} with KiCad's names; unconnected pins map to ''."""
    out = os.path.join(tempfile.mkdtemp(), 'n.net')
    r = run('sch', 'export', 'netlist', '--format', 'kicadsexpr', '-o', out, sch)
    if r.returncode:
        sys.exit(r.stderr)
    s = re.sub(r'\s+', ' ', open(out, encoding='utf8').read())
    pins = {}
    for blk in s.split('(net (code')[1:]:
        name = re.search(r'\(name "([^"]*)"', blk).group(1)
        if name.startswith('unconnected-'):
            name = ''
        for ref, pin in re.findall(r'\(node \(ref "([^"]+)"\) \(pin "([^"]+)"\)', blk):
            pins[(ref, pin)] = name
    return pins


def from_git(rev, path):
    data = subprocess.run(['git', 'show', '%s:%s' % (rev, path)], capture_output=True, check=True).stdout
    tmp = os.path.join(tempfile.mkdtemp(), 'project1.kicad_sch')
    open(tmp, 'wb').write(data)
    return tmp


def diff(old, new):
    a, b = netlist(old), netlist(new)
    lines = []
    for key in sorted(set(a) | set(b)):
        x, y = a.get(key), b.get(key)
        if x != y:
            fmt = lambda v: '(absent)' if v is None else (v or '(no connect)')
            lines.append('%s.%s: %s -> %s' % (key[0], key[1], fmt(x), fmt(y)))
    return lines


def render(sch, png):
    d = tempfile.mkdtemp()
    run('sch', 'export', 'svg', '--exclude-drawing-sheet', '-o', d, sch)
    svg = os.path.join(d, os.path.splitext(os.path.basename(sch))[0] + '.svg')
    html = os.path.join(d, 'v.html')
    open(html, 'w').write('<html><body style="margin:0;background:#fff"><img src="%s" style="width:3300px"></body></html>'
                          % os.path.basename(svg))
    subprocess.run([CHROME, '--headless=new', '--disable-gpu', '--window-size=3300,2340',
                    '--screenshot=' + os.path.abspath(png), 'file:///' + html.replace('\\', '/')], capture_output=True)


if __name__ == '__main__':
    cmd = sys.argv[1]
    if cmd == 'erc':
        counts, items = erc(sys.argv[2])
        print('ERC: %d violations' % sum(counts.values()))
        extra = False
        for k, n in sorted(counts.items()):
            base = BASELINE.get(k, 0)
            flag = '' if n <= base else '   <-- %d above Rev A baseline' % (n - base)
            extra |= n > base
            print('  %-24s %d%s' % (k, n, flag))
        for k, msg, where in items:
            if counts[k] > BASELINE.get(k, 0):
                print('    [%s] %s\n%s' % (k, msg, where.rstrip()))
        sys.exit(1 if extra else 0)
    elif cmd == 'diff':
        old = sys.argv[2]
        if old.startswith('git:'):
            old = from_git(old[4:], os.path.relpath(sys.argv[3], subprocess.run(
                ['git', 'rev-parse', '--show-toplevel'], capture_output=True, text=True).stdout.strip()).replace('\\', '/'))
        lines = diff(old, sys.argv[3])
        print('\n'.join(lines) if lines else 'No connection changes.')
    elif cmd == 'render':
        render(sys.argv[2], sys.argv[3])
