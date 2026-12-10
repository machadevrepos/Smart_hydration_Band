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

### 4. USB can power the board (D5, Q2, R14; new net SYS)

- **Change:** load-sharing power path (Microchip AN1149). VBUS feeds a new SYS
  net through Schottky D5 (B5819W, LCSC C8598). The battery feeds SYS through
  P-MOSFET Q2 (AO3401A, LCSC C15127: drain on V_bat, source on SYS, gate on VBUS).
  R14 (100k) pulls VBUS and the gate low when USB is unplugged. SW1 now switches
  SYS instead of V_bat.
- **Why:** Rev A connected VBUS only to the charger, so the board could not run
  from USB, and would not start from USB with a flat battery.
- **How it works:** on USB, Q2 is off, the board runs from VBUS (about 4.7 V) and
  the charger charges the battery undisturbed. Without USB, R14 holds the gate
  low, Q2 turns on and the battery feeds SYS with only Q2's small drop.
  Charging still works with SW1 OFF.
- **Layout impact:** three new parts (SOD-123, SOT-23, 0402); SW1 common now on
  SYS; the regulator input sees up to about 4.7 V on USB (AP2112 allows 6 V).
- **Firmware impact:** none. The battery monitor still measures V_bat.

### 5. MAX30101 VDD on 1.8 V (U9, C9, C10; new rail +1V8)

- **Change:** U5 pin 11 (VDD) moved from +3.3V to a new +1V8 rail from U9
  AP2112K-1.8 (AP2112K-1.8TRG1, LCSC C176944), with 1 uF in and out (C9, C10,
  LCSC C52923). EN tied to VIN.
- **Why:** MAX30101 VDD is rated 1.7-2.0 V with a 2.2 V absolute maximum; Rev A
  ran it at 3.3 V. The I2C lines stay on the 3.3 V pull-ups (MAX30101 SDA/SCL are
  rated to 6 V), so no level shifting is needed.
- **Layout impact:** one SOT-23-5 and two 0402 caps; C10 close to U5 pin 11.
- **Firmware impact:** none.

### 6. MAX30101 VLED+ on 5 V (U10, L1, C11, C12; new rails VSW, +5V)

- **Change:** U5 pins 9 and 10 (VLED+) moved from +3.3V to a new +5V rail from
  U10 TPS613222A boost (TPS613222ADBVR, LCSC C2071163: fixed 5.0 V, 6.5 uA idle,
  no enable pin), L1 2.2 uH (Sunlord WPN201610H2R2MT, LCSC C97005), 10 uF in and
  out (C11, C12, LCSC C19702). The boost runs from the switched rail, now
  labelled VSW (SW1 pin 1, regulator input; same net as Rev A, newly named).
- **Why:** VLED+ on 3.3 V cannot drive the green LED (it needs about 5 V) and
  leaves the red/IR LEDs at the bottom of their range.
- **Also:** the step 5 box is narrowed and renamed "1.8 V rail: MAX30101 VDD";
  the 5 V rail has its own box below the processor block. A PWR_FLAG on the boost
  SW node tells ERC the inductor drives it.
- **Layout impact:** SOT-23-5, a 2016 inductor and two 0603 caps; keep the
  SW/L1 loop short. L1 footprint is the Murata DFE201610P land pattern (same
  2.0 x 1.6 mm body); confirm against the Sunlord datasheet in layout.
- **Firmware impact:** none for now; green-LED heart rate becomes possible.

### 7. BMI270 fixed to I2C; OSDO left open (U6)

- **Change:** U6 pin 12 (CSB) moved from P0.23 to +3.3V; P0.23 (U8 pin 35) is now
  a no-connect. U6 pin 11 (OSDO) disconnected from GND (no-connect).
- **Why:** the BMI270 chooses I2C or SPI from CSB at power-up. Rev A had CSB on
  a GPIO with no pull-up, so the interface was undefined until the firmware drove
  P0.23 high. OSDO is an output (OIS SPI data) and should not be tied to GND.
- **ERC:** the OSDO output-to-GND conflict is gone (8 violations, down from 9).
  The remaining BMI270 warning is SDO on GND, which is intended (I2C address 0x68).
- **Layout impact:** CSB to 3.3 V instead of a GPIO trace; OSDO pad unconnected.
- **Firmware impact:** the CSB GPIO in the board overlay (P0.23) can be removed
  in a later firmware update; leaving it does no harm on Rev B.

### 8. MAX30101 interrupt to the processor (R15; new net PPG_INT)

- **Change:** U5 pin 13 (INT, open-drain, active low) connected to P0.12
  (U8 pin 13) through new net PPG_INT, with R15 10k pull-up to +3.3V
  (LCSC C25744).
- **Why:** Rev A left INT unconnected, so the firmware can only poll the sensor
  FIFO. With INT wired, the firmware can sleep until samples are ready.
- **Pin choice:** P0.12 is unused by the firmware and by the nRF52 DK board
  defaults. P0.22 and P0.23 were avoided: the current firmware still drives them
  (WS2812 SPI clock and the old BMI270 CSB).
- **Layout impact:** one 0402 resistor and one trace to the module.
- **Firmware impact:** none required; using the interrupt is an optional update.

### 9. Vibration motor supplied from VSW through R16

- **Change:** motor+ (TP7) and the flyback diode D1 cathode moved from +3.3V to
  VSW through new R16 18 ohm 0805 (Yageo RC0805FR-0718RL, LCSC C137583).
- **Why:** on Rev A every buzz loaded the processor's 3.3 V rail. VSW is the
  battery side of the regulator. The firmware switches the motor fully on (no
  PWM) and VSW reaches 4.2 V on battery and about 4.7 V on USB, while the coin
  motor is rated about 3 V; R16 keeps it near its rating (about 75 mA).
- **Trade-off:** the buzz is somewhat weaker on a nearly empty battery.
  If the firmware later uses PWM scaled by battery voltage, R16 can be 0 ohm.
- **Layout impact:** one 0805 resistor; the motor current no longer flows
  through U3.
- **Firmware impact:** none.

### 10. Battery and motor on JST SH connectors (J3, J4)

- **Change:** test points TP1/TP2 (battery) and TP7/TP8 (motor) replaced by
  J3 "Battery" and J4 "Motor": JST SH 1.0 mm 2-pin right-angle
  (SM02B-SRSS-TB, LCSC C160402). Pin 1 is + on both (J3: V_bat/GND;
  J4: motor+/motor-).
- **Why:** on Rev A the battery and motor were soldered to bare pads. The joints
  break easily (the shipped unit lost its TP1 pad) and swapping a battery or
  motor needs a soldering iron.
- **Layout impact:** two connectors about 3 x 4.3 mm plus mounting tabs at the
  board edge; route them to the enclosure's battery and motor positions.
- **Assembly impact:** the battery and motor need JST SH plugs, wired with + on
  pin 1. Many off-the-shelf LiPo cells use the opposite order: check before
  plugging in.
- **Firmware impact:** none.

### 11. SWD programming header (J5)

- **Change:** test points TP3-TP6 replaced by J5 "SWD", a 1x4 2.54 mm footprint
  in the same order: pin 1 +3.3V, 2 SWDCLK, 3 SWDIO, 4 GND. Not fitted at
  assembly (DNP).
- **Why:** the Rev A pads are small and need fine probes or soldered wires.
  A 2.54 mm row takes a standard pogo clip or a hand-soldered header, so any
  low-cost SWD probe (nRF52 DK, Raspberry Pi Debug Probe) can program the board.
- **Layout impact:** four 2.54 mm pads in a row (about 10 x 2.5 mm), reachable
  with the enclosure open.
- **Documentation impact:** the flashing guide's connection table changes from
  TP3-TP6 to J5 pins 1-4 (same signals, same order).
- **Firmware impact:** none.

### 12. Status LED on 5 V with a data level shifter (U11, C13; new net LED_DIN)

- **Change:** D4 (WS2812) VDD/VCC moved from +3.3V to +5V. Its DIN now comes from
  U11 74AHCT1G125 (SN74AHCT1G125DBVR, LCSC C7484), powered from +5V with OE tied
  to GND, input LED_DATA (P0.25), output new net LED_DIN. C13 100 nF 0402
  (LCSC C1525) decouples U11.
- **Why:** the WS2812 is rated 3.5-5.3 V; on 3.3 V it is out of spec and its blue
  and green channels can be dim or unstable. At 5 V its data input needs
  0.7 x VDD = 3.5 V, which 3.3 V logic cannot reach; the AHCT input switches at
  TTL levels (2.0 V), so it reads the processor's 3.3 V signal correctly.
- **Power note:** the WS2812 draws about 0.5-1 mA even when dark, as on Rev A, now
  through the boost. Full white is about 60 mA from +5V; the TPS613222A covers it.
- **Layout impact:** one SOT-23-5 and one 0402 next to D4; D4 needs a +5V trace.
- **Firmware impact:** none (same pin, same timing; U11 is non-inverting).

### 13. Title block: Revision B

- **Change:** the schematic gets a title block (Rev A had none): "Umbra Smart
  Hydration Band - Main Board", rev B, 2026-12-10, with a pointer to this file
  and the open R3 item.
- **Netlist:** no connection changes.

## Rev B schematic: final state

- ERC: 8 violations, one fewer than Rev A (the BMI270 OSDO conflict is gone).
  The rest are as in Rev A: 6 library/footprint links missing on this PC,
  1 C_Small library mismatch, and BMI270 SDO on GND (intended, I2C address 0x68).
- New parts: U9 AP2112K-1.8, U10 TPS613222A, U11 74AHCT1G125, Q2 AO3401A,
  D5 B5819W, L1 2.2 uH, J3/J4 JST SH, J5 SWD (DNP), R14-R16, C9-C13.
- Removed: TP1-TP8.
- Still open: R3 (charge current) once the battery is chosen.
- Next: PCB layout. The Rev B .kicad_pcb is still the Rev A layout; update it
  from the schematic (Tools > Update PCB from Schematic) and expect the board
  to grow.
