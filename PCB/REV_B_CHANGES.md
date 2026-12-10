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

### 1. Power switch no longer shorts the battery (SW1)

- **Change:** SW1 pin 3 disconnected from GND (no-connect).
- **Why:** in the OFF position SW1 joined its common pin (battery +) to pin 3,
  which was GND: a dead short across the battery. Rev A units were fixed by hand.
- **Layout impact:** remove the GND connection to SW1 pin 3.
- **Firmware impact:** none.

### 2. Charger regulates to 4.20 V (U2)

- **Change:** U2 MCP73831-5-OT (4.50 V) replaced by MCP73831-2-OT (4.20 V),
  MCP73831T-2ACI/OT, LCSC C424093. Same SOT-23-5 package and pinout.
- **Why:** a single-cell LiPo must be charged to 4.20 V; 4.50 V overcharges it.
- **Layout impact:** none (part swap).
- **Firmware impact:** none. Battery percentage is unaffected (it is read from
  the cell voltage).
- **Open:** R3 still 5k (200 mA); set it when the battery is chosen.

### 3. Charge LED lights while charging (D3, R4)

- **Change:** D3 reversed and R4 moved from GND to VBUS:
  VBUS -> R4 (1k) -> D3 -> U2 STAT.
- **Why:** STAT is low while charging and high when complete. Rev A drove the LED
  from STAT to GND, so it lit only after charging finished, and stayed dark while
  a battery was charging. STAT now sinks the LED current (about 2.5 mA) while
  charging; the LED is off when charging is complete or USB is unplugged.
- **Layout impact:** D3 rotated; R4's far end on VBUS instead of GND.
- **Firmware impact:** none.
