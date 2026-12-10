# PCB Rev B: schematic changes

Rev A (as built and shipped): `PCB/kicad_project/`
Rev B (this list): `PCB/kicad_project_rev_b/`

Each entry is one commit on branch `pcb/rev-b`. The script that made the change is
in `PCB/tools/rev_b_steps/`, and the commit message holds the full netlist
difference. Check any step with:

```
python PCB/tools/sch_check.py diff git:<commit>~1 PCB/kicad_project_rev_b/project1.kicad_sch
python PCB/tools/sch_check.py erc PCB/kicad_project_rev_b/project1.kicad_sch
```

The board file (`project1.kicad_pcb`) is still the Rev A layout. It is updated from
the schematic in the layout phase.

## Open items

- **R3 (charge current) must be set** once the battery is chosen:
  charge current = 1000 V / R3, aim for 0.5 to 1 times the cell capacity.
  It is still 5k (200 mA) from Rev A.

## Changes
