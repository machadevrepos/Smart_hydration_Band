# PCB Rev B: schematic fixes

## Intent

The Rev A board shipped to the client works only after hand fixes and with known
design faults (see `Delivery/Umbra_PCB_Issues_Current_Revision.docx`). Rev B fixes
those faults, plus the assembly and service problems found while shipping the
prototype, in the schematic first. The PCB layout follows as a separate phase.

Every fix is one commit, so the history records what changed, why, and what it
means for the new board. `PCB/REV_B_CHANGES.md` keeps the same record in one
readable list.

## Goals

- Fix every fault in the PCB issues document.
- Fix the extras: battery and motor connectors, a usable programming header,
  motor supply, status LED supply, BMI270 OSDO, MAX30101 interrupt.
- Keep the firmware working unchanged where possible; any firmware impact is
  stated in the step that causes it.

## Non-goals

- PCB layout, board outline, enclosure changes (next phase; each step notes its
  layout impact).
- New features beyond the issue list.
- Changing the processor module, sensors or the 3.3 V system rail.

## Anti-goals

- A step that changes connections it does not describe.
- New parts that JLC cannot assemble.
- A schematic that passes ERC only because warnings were suppressed.

## Approaches considered

- **A. Fix in place (chosen).** Keep MCP73831 and AP2112; add a Schottky + P-MOSFET
  load-sharing path, a 5 V boost for VLED, a 1.8 V LDO for VDD. Closest to the
  working prototype; no firmware change for the power design.
- B. Charger with integrated power path (MCP73871 / BQ24072). Fewer discrete
  parts, larger QFN, status pins change, JLC stock less certain.
- C. nPM1100 PMIC. Cleanest on paper, but the system rail drops to 3.0 V: too
  large a change for this revision.

## Power architecture (Rev B)

```
VBUS --+-- MCP73831-2 (charger) --> V_bat --[P-MOSFET]--+
       |                                                 +--> SYS --SW1--> VSW
       +--------------[Schottky]------------------------+
VSW --> AP2112K-3.3 --> +3.3V --> 1.8 V LDO --> MAX30101 VDD
VSW --> 5 V boost --> MAX30101 VLED+
```

- On USB the board runs from VBUS through the Schottky and the battery charges;
  without USB the P-MOSFET connects the battery to SYS.
- SW1 switches SYS to VSW using two pins only; its third pin is not connected.
  Charging still works with the switch OFF.

## Steps (one commit each)

| # | Change | Layout impact | Firmware impact |
|---|---|---|---|
| 0 | Branch, this design, change log, verification script | none | none |
| 1 | SW1 third pin no longer tied to GND | remove one trace | none |
| 2 | Charger MCP73831-2 (4.20 V). R3 unchanged until the cell is chosen | value change | none |
| 3 | Charge LED lit while charging (LED from VBUS into STAT) | re-route D3 | none |
| 4 | USB power path: Schottky + P-MOSFET + gate pull-down; SYS and VSW nets | 3 new parts | none |
| 5 | MAX30101 VDD from a 1.8 V LDO | 1 LDO + 2 caps | none |
| 6 | MAX30101 VLED+ from a 5 V boost (EN pulled up, optional GPIO) | boost + inductor + caps | none (GPIO optional) |
| 7 | BMI270 CSB tied to +3.3 V; OSDO left open | trace changes | P0.23 no longer used |
| 8 | MAX30101 INT to a free GPIO with pull-up | 1 resistor, 1 trace | optional use |
| 9 | Motor supply from VSW through a series resistor (about 18 ohm) | 1 resistor | none |
| 10 | Battery and motor on JST SH 1.0 mm 2-pin connectors | 2 connectors replace 4 pads | none |
| 11 | SWD on a 1x4 2.54 mm pad row (3.3 V, SWDIO, SWCLK, GND) | replaces 4 pads | flashing guide pinout |
| 12 | WS2812 powered from the 5 V rail; data through a 74AHCT1G125 buffer | 1 buffer + cap | none |
| 13 | Title block revision B, final ERC | none | none |

## How each step is made and checked

- The schematic file is edited directly. New symbols come from KiCad's stock
  libraries and are embedded in the schematic. New circuitry connects with net
  labels and sits in a clear area of the sheet with a short note.
- After every step: `kicad-cli sch erc` must show no violations beyond the Rev A
  baseline (9, mostly missing project libraries on this PC), and a netlist
  comparison against the previous step must show only the connections the step
  describes. The comparison output goes in the commit message.
- KiCad must be closed while a step is edited; the user reviews each step in
  KiCad afterwards.
- Every new part gets a JLC part number with stock checked at the time.

## Decisions

1. **Charge current:** the battery is not chosen yet. Step 2 changes only the
   charger variant; R3 (charge current = 1000 V / R3, aim for 0.5-1 C) is set once
   the cell's capacity is known. Until then R3 stays 5k (200 mA) and is flagged in
   the change log as must-set.
2. **Motor (builder's call, user asked for the best option):** on VSW the motor
   sees 3.0-4.2 V on battery and about 4.7 V on USB, while it is rated about 3 V and
   switched fully on. A series resistor (about 18 ohm, final value from the
   motor's rated current) keeps it near its rating with no firmware change. If the
   firmware later drives P0.24 with PWM scaled by battery voltage, the resistor
   becomes 0 ohm.
3. **Status LED (builder's call, best with minimal change):** WS2812 VDD from the
   5 V boost rail, data through a single 74AHCT1G125 buffer (5 V supply, accepts
   3.3 V input). In spec at every battery level; one extra part. The boost must
   then be sized for the LED (up to about 60 mA) plus the MAX30101 LED pulses.

## Left to the builder

- Exact part numbers for the Schottky, P-MOSFET, 1.8 V LDO and 5 V boost,
  chosen for low quiescent current, small packages and JLC stock.
- Net label names (SYS, VSW, +1V8, +5V_LED) and sheet placement.
- Choice of free GPIOs (P0.22 / P0.19 are unused).
