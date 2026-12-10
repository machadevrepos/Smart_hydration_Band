"""Step 13: title block for Revision B (Rev A had none)."""
from _common import load

s = load()
assert '(title_block' not in s.s
anchor = '\n\t(paper "A4")'
tb = ('\n\t(title_block\n\t\t(title "Umbra Smart Hydration Band - Main Board")\n\t\t(date "2026-12-10")'
      '\n\t\t(rev "B")\n\t\t(comment 1 "Rev B: fixes from the Rev A prototype; see PCB/REV_B_CHANGES.md")'
      '\n\t\t(comment 2 "Open item: set R3 (charge current) when the battery is chosen")\n\t)')
assert s.s.count(anchor) == 1
s.s = s.s.replace(anchor, anchor + tb, 1)
s.save()
print('title block: Rev B')
