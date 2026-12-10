# PCB Rev B Schematic Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A Rev B copy of the KiCad project with every fix from the design applied, one commit per fix.

**Architecture:** Rev A stays untouched in `PCB/kicad_project/`. Rev B lives in `PCB/kicad_project_rev_b/` (same file names, so symbol instance data stays valid). Fixes are scripted edits of `project1.kicad_sch` through a small helper module; each fix is a script under `PCB/tools/rev_b_steps/` so the change is reproducible and reviewable.

**Tech Stack:** KiCad 10 (`kicad-cli` 10.0.8 at `D:\Softwares\KiCAD\bin`), Python 3 standard library.

**Spec:** `Docs/superpowers/specs/2026-12-10-pcb-rev-b-schematic-design.md`

## Global Constraints

- Rev A files in `PCB/kicad_project/` are never modified.
- ERC on Rev B: no violation types beyond the Rev A baseline of 9 (7 missing-library, 2 BMI270 OSDO/SDO pin-type).
- Netlist diff per step shows only the connections that step describes.
- One commit per step; message states change, reason, layout impact, firmware impact, and the netlist diff summary.
- New parts: JLC part number recorded in an `LCSC` field.
- Coordinates on the 1.27 mm grid.

## Review Focus

- A new label placed off a pin end silently leaves the pin unconnected: the netlist diff must show every new pin on its intended net.
- A power symbol or label reused with the wrong name merges two nets (for example SYS into V_bat): the diff must show no unexpected merges.
- Removing a wire can split a net elsewhere: the diff must show no nets lost except the ones the step names.
- Symbol instances must carry `(project "project1" ...)` and unique references, or KiCad shows `?` references.
- The board file is not updated in this phase; "Update PCB from schematic" happens in the layout phase.

---

### Task 0: Project copy and tools

**Files:**
- Create: `PCB/kicad_project_rev_b/project1.{kicad_pro,kicad_sch,kicad_pcb,kicad_prl}` (copies)
- Create: `PCB/tools/sch_edit.py` (load/save, find symbol by reference, set property, add lib symbol from stock library, add symbol instance, add label/power symbol/no-connect at a pin, remove wires touching a point)
- Create: `PCB/tools/sch_check.py` (`erc` summary by type, `netlist` as {(ref,pin): net}, `diff` between two schematics printing added/removed/moved pins)
- Create: `PCB/REV_B_CHANGES.md`

- [ ] Copy the four project files; `sch_check.py diff` Rev A vs Rev B prints no differences; ERC prints the 9-violation baseline.
- [ ] Commit design, plan, copy, tools, change log.

### Tasks 1-13: one per design step

Each task: write `PCB/tools/rev_b_steps/stepNN_<name>.py` using `sch_edit`, run it, run `sch_check.py erc` and `diff` against the previous commit's schematic, check the diff matches the step's description in the design table, render the sheet to SVG and inspect the new area, add the entry to `REV_B_CHANGES.md`, commit.

| Task | Expected netlist diff |
|---|---|
| 1 SW1 | SW1.3 leaves GND (no connect) |
| 2 Charger | no connection change; U2 value/lib MCP73831-2-OT |
| 3 Charge LED | D3.A to VBUS via R4; D3.K to U2 STAT |
| 4 Power path | new SYS net: Schottky K, MOSFET S, SW1.2; V_bat keeps U2, MOSFET D, R10; MOSFET G on VBUS with pull-down |
| 5 1.8 V | U5.11 moves to +1V8 from new LDO |
| 6 5 V boost | U5.9/10 move to +5V from boost; EN pulled up |
| 7 BMI270 | U6.12 on +3.3V; U6.11 no connect; /CS loses U6 |
| 8 MAX30101 INT | U5.13 to P0.22 with pull-up |
| 9 Motor | TP7/D1.K move to VSW via series resistor |
| 10 Connectors | J3 replaces TP1/TP2, J4 replaces TP7/TP8 |
| 11 SWD | J5 replaces TP3-TP6 |
| 12 Status LED | D4 VDD/VCC to +5V; DIN from buffer output; buffer input LED_DATA |
| 13 Title block | none |
