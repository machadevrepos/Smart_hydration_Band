// Content of the two delivery documents. Run: node content.js <outDir>
const { toDocx, toHtml } = require('./render');
const path = require('path');
const out = process.argv[2];
const C = (t) => ({ t, code: true });
const B = (t) => ({ t, b: true });
const HEX = 'Umbra_Band_FW_1.2.0.hex';
const FIG = { img: { file: 'board_back.png', w: 470, h: 358, caption: 'Figure 1. Back of the band PCB (the heart-rate sensor side), drawn to scale from the KiCad layout.' } };

const flashing = {
  title: 'Umbra Wristband: Firmware Source and Flashing Guide',
  subtitle: 'Firmware version 1.2.0  |  Board: Umbra prototype (BMD-350 / nRF52832)  |  10 December 2026',
  footer: 'Umbra firmware flashing guide, v1.2.0',
  blocks: [
    { h1: '1. What is in the firmware package' },
    { table: { widths: [3300, 6780], head: ['Item', 'What it is'], rows: [
      [[C('Firmware/')], 'Complete source code (Zephyr RTOS, nRF Connect SDK v3.3.1). Firmware/README.md describes the design, the build and the hardware notes.'],
      [[C(HEX)], 'Ready-to-flash image of version 1.2.0, the firmware on the delivered prototype. This is the only file needed to program a band.'],
      [[C('Firmware/BLE_INTERFACE.md')], 'The Bluetooth interface used by the phone app (services, values and the order of operations).'],
    ] } },
    { p: 'Programming a band needs no software build: you write the ready-made .hex file into the band with a small programming adapter, as described below. Building from source is only needed to change the firmware (section 8).' },

    { h1: '2. Choose a programmer' },
    { p: 'The band\'s processor (Nordic nRF52832) is programmed through its two-wire SWD debug port. Our bench uses a SEGGER J-Link, which works but is not needed. Either of these low-cost options does the same job:' },
    { table: { widths: [2200, 3940, 3940], head: ['', 'Option A (recommended): Nordic nRF52 DK', 'Option B (lowest cost): Raspberry Pi Debug Probe'], rows: [
      ['What it is', 'Nordic\'s nRF52832 development kit (PCA10040). It has a built-in J-Link programmer that can program an external board.', 'A small CMSIS-DAP programmer from Raspberry Pi.'],
      ['Approximate price', 'about US$40 to 60', 'about US$12 to 15'],
      ['Software', 'nRF Connect for Desktop, Programmer app (point-and-click, Windows, macOS, Linux)', 'pyOCD (free, command line, needs Python)'],
      ['Can power the band', 'Yes, at 3.0 V, for programming only', 'No: the band must run on its own battery'],
      ['Best for', 'Anyone; Nordic-supported tools; also shows the band\'s debug log', 'Someone comfortable typing a few commands'],
    ] } },
    { p: 'Both are sold by the usual distributors (Digi-Key, Mouser, Farnell; the Debug Probe also by Raspberry Pi resellers). Prices are a guide only.' },
    { p: 'You will also need: four thin wires (30 AWG wire-wrap wire or jumper wires with one end cut), a fine-tip soldering iron, or four spring-loaded test probes (pogo pins) held against the pads instead of soldering.' },

    { h1: '3. Where the programming pads are' },
    { p: 'The four SWD pads are on the back of the board (the side with the heart-rate sensor), in a line at the end away from the USB-C connector. The band has to be opened to reach them.' },
    FIG,
    { table: { widths: [1500, 2200, 6380], head: ['Pad', 'Signal', 'Notes'], rows: [
      ['TP3', '3.3V', 'The band\'s supply. The programmer senses (or supplies) the voltage here.'],
      ['TP5', 'SWDIO', 'Debug data.'],
      ['TP4', 'SWDCLK', 'Debug clock.'],
      ['TP6', 'GND', 'Ground. Always connect it.'],
    ] } },
    { note: { kind: 'info', title: 'Pad size', text: 'The pads are 1 mm round and about 2.2 mm apart, so a standard 2.54 mm header does not fit. Solder short wires to them, or press four pogo pins on by hand for the 10 to 20 seconds that programming takes. Keep wires under about 15 cm.' } },

    { h1: '4. Powering the band while programming' },
    { bullets: [
      [B('Battery fitted: '), 'switch the band on with its slide switch. This is the preferred way and works with both programmers.'],
      [B('No battery (as the prototype was shipped): '), 'use Option A and let the nRF52 DK supply 3.0 V to TP3 (see section 5). The Debug Probe cannot power the band.'],
    ] },
    { note: { kind: 'warn', title: 'Do not mix supplies', text: [
      'Never connect the DK\'s VDD pin to the band while the band is also running from its battery or USB. Use one power source at a time.',
      'Powered from the programmer, the vibration motor can make the band restart. That does not affect programming; judge the band\'s behaviour only on battery.',
    ] } },
    { note: { kind: 'warn', title: 'Programming erases the band', text: 'Each method below erases the whole chip first. The band\'s stored settings (reminder intervals, quiet hours) and its unsynced step and heart-rate history are lost. Open the app and let it sync before programming if that history matters.' } },

    { h1: '5. Option A: programming with the nRF52 DK' },
    { h2: '5.1 One-time setup' },
    { steps: [
      'Install nRF Connect for Desktop from nordicsemi.com, open it and install the Programmer app from its app list.',
      'Connect the DK to the computer with its USB cable (the connector marked for the interface MCU), and set the DK\'s power switch to ON. The DK should appear as a J-Link device.',
    ] },
    { h2: '5.2 Wiring' },
    { p: 'Use the DK\'s P20 "Debug out" header. P20 has no ground pin, so take GND from any pin marked GND on the DK\'s other headers.' },
    { table: { widths: [3800, 2600, 3680], head: ['nRF52 DK', 'Band pad', 'When'], rows: [
      ['P20 pin 4, SWD1_SWDIO', 'TP5 (SWDIO)', 'Always'],
      ['P20 pin 5, SWD1_SWDCLK', 'TP4 (SWDCLK)', 'Always'],
      ['P20 pin 3, SWD1_VTG', 'TP3 (3.3V)', 'Always: tells the DK to program the band, not its own chip'],
      ['Any GND pin', 'TP6 (GND)', 'Always'],
      ['P20 pin 2, VDD (3.0 V)', 'TP3 (3.3V)', 'Only if the band has no battery'],
    ] } },
    { p: 'With a battery fitted, VTG reads the band\'s own supply, so the band must be switched on. Without a battery, the VDD wire powers the band and the VTG wire on the same pad senses it.' },
    { h2: '5.3 Programming' },
    { steps: [
      'Power the band (section 4), then open the Programmer app and pick the DK from the device list at the top left.',
      'The app reads the target. The memory map should show an nRF52832 with 512 KB of flash.',
      [{ t: 'Click Add file and select ' }, C(HEX), { t: '.' }],
      'Click Erase & write and wait until the log says the write completed (about 10 to 20 seconds).',
      'Disconnect the wires, then switch the band off and on again (or reconnect its battery).',
    ] },
    { note: { kind: 'info', title: 'If the DK programmed itself instead', text: 'If the VTG pin does not see the band\'s voltage, the DK programs its own nRF52832. That does no harm, and the DK can be reprogrammed later. Check the VTG wire and the band\'s power, then repeat.' } },

    { h1: '6. Option B: programming with the Raspberry Pi Debug Probe' },
    { p: 'The Debug Probe cannot power the band, so the battery must be fitted and the band switched on.' },
    { h2: '6.1 One-time setup' },
    { steps: [
      'Install Python 3 from python.org (on Windows, tick "Add Python to PATH").',
      'Open a terminal (PowerShell on Windows) and install pyOCD:',
    ] },
    { code: ['pip install -U pyocd'] },
    { h2: '6.2 Wiring' },
    { p: 'Plug the cable with three loose 0.1-inch sockets into the probe\'s port marked D (debug).' },
    { table: { widths: [3400, 3000, 3680], head: ['Debug Probe, port D', 'Band pad', 'Note'], rows: [
      ['SC (orange wire)', 'TP4 (SWDCLK)', ''],
      ['SD (yellow wire)', 'TP5 (SWDIO)', ''],
      ['GND (black wire)', 'TP6 (GND)', ''],
      ['(none)', 'TP3 (3.3V)', 'Leave unconnected; the band runs on its battery'],
    ] } },
    { p: 'Check the wire colours against the labels printed on the probe.' },
    { h2: '6.3 Programming' },
    { p: 'Open a terminal in the folder holding the .hex file and run:' },
    { code: ['pyocd list', `pyocd flash -t nrf52832 --erase chip ${HEX}`] },
    { p: [{ t: 'The first command should list the probe. The second erases the band, writes the firmware and restarts the band. If the band does not restart, switch it off and on.' }] },
    { p: [{ t: 'If pyOCD reports the chip as locked or protected, unlock it with a mass erase, then run the flash command again:' }] },
    { code: ['pyocd erase -t nrf52832 --mass'] },

    { h1: '7. Checking that it worked' },
    { bullets: [
      'Within a few seconds of power-on the status LED shows solid white (Daily Mode).',
      'A short press of the button switches to Night Mode: one buzz and a green LED. Press again to return to Daily Mode.',
      'In the Umbra app, or a Bluetooth scanner such as nRF Connect for Mobile, the band appears as "Umbra". Its Device Information shows Firmware Revision 1.2.0.',
    ] },
    { p: 'With the nRF52 DK connected you can also read the band\'s start-up log: the Segger RTT viewer, or the RTT terminal of the nRF Connect extension for VS Code, shows "Smart Hydration Band, firmware 1.2.0" at power-on.' },

    { h1: '8. Building the firmware from source' },
    { p: 'Only needed to change the firmware. Use nRF Connect SDK v3.3.1, most easily through Visual Studio Code with Nordic\'s nRF Connect extension, which installs the SDK and toolchain.' },
    { steps: [
      [{ t: 'Open the ' }, C('Firmware'), { t: ' folder in VS Code.' }],
      [{ t: 'Add a build configuration for board ' }, C('nrf52dk/nrf52832'), { t: '. The board file in ' }, C('Firmware/boards/'), { t: ' is applied automatically and describes the band\'s pins.' }],
      [{ t: 'Build. The result is ' }, C('build/merged.hex'), { t: ', which is programmed exactly as in sections 5 and 6.' }],
    ] },
    { p: 'From an nRF Connect SDK terminal the same build is:' },
    { code: ['west build -b nrf52dk/nrf52832 -p always'] },
    { p: [{ t: 'Before releasing a new version, raise ' }, C('CONFIG_BT_DIS_FW_REV_STR'), { t: ' in ' }, C('prj.conf'), { t: ' and follow the checklist "Preparing a unit for delivery" in ' }, C('Firmware/README.md'), { t: ' (it makes sure no test modes are left on).' }] },

    { h1: '9. Recommendations for the next board revision' },
    { bullets: [
      [B('A standard programming connector. '), 'Replace the loose pads with a Tag-Connect TC2030 footprint (no parts to fit; the cable clips in) or a 1.27 mm 10-pin Cortex debug header, and include the reset line (P0.21). Ideally make it reachable without fully opening the enclosure.'],
      [B('Firmware updates over Bluetooth. '), 'Adding a bootloader (MCUboot) would let new firmware be installed from a phone with Nordic\'s free nRF Connect Device Manager app, with no programmer after the first factory programming. The nRF52832\'s 512 KB of flash is tight for this: today\'s image is about 206 KB and keeps 48 KB for settings and history, so two image slots would need a smaller history area or a smaller image. This is firmware work for the next phase.'],
    ] },
  ],
};

const SEV = { c: 'Critical', M: 'Major', m: 'Minor', i: 'Info' };
const issues = [
  { n: 1, sev: 'c', title: 'Power switch shorts the battery in the OFF position', status: 'Corrected by hand on the shipped prototype',
    find: 'SW1 is a changeover (SPDT) switch. Its common pin is on the battery (V_bat), its ON pin feeds the 3.3 V regulator, and its OFF pin is wired to GND. Switching the band off therefore connects the battery straight to ground.',
    impact: 'A dead short of the LiPo cell: heating, a damaged cell or a fire risk. On the shipped prototype this was corrected by hand; the KiCad files still show the original wiring.',
    fix: 'Leave the OFF pin of SW1 unconnected (or use an on/off SPST switch), so OFF simply disconnects the battery from the regulator.' },
  { n: 2, sev: 'c', title: 'Charger IC variant sets 4.50 V, a LiPo needs 4.20 V', status: 'To be checked on the fitted part',
    find: 'U2 is specified as MCP73831-5, the 4.50 V charge-voltage version of the charger. Standard LiPo cells must be charged to 4.20 V (MCP73831-2).',
    impact: 'If the -5 version is fitted, a standard LiPo is overcharged on USB, which shortens its life and is a safety risk. The fitted part must be confirmed against the BOM sent to JLC before the band is charged with a battery.',
    fix: 'Specify MCP73831T-2ACI/OT (4.20 V), or the variant that matches the chosen cell\'s rated charge voltage.' },
  { n: 3, sev: 'M', title: 'Charge current too high for the small cell', status: 'Present',
    find: 'The charge-current resistor R3 is 5 kOhm, which sets 200 mA (I = 1000 V / R_PROG).',
    impact: 'The cell that fits the band (about 35 x 6 x 6 mm) holds well under 200 mAh, so it would be charged well above its rated rate (usually 0.5 to 1C), which heats and ages it.',
    fix: 'Choose R3 for the chosen cell\'s rated charge current: for example 10 kOhm for 100 mA, 20 kOhm for 50 mA. Use a cell with its own protection circuit (PCM).' },
  { n: 4, sev: 'c', title: 'MAX30101 1.8 V supply connected to 3.3 V', status: 'Present',
    find: 'The heart-rate sensor\'s analog supply (VDD, pin 11; 1.7 to 2.0 V, absolute maximum 2.2 V) is tied to +3.3 V with the LED supply. The board has no 1.8 V rail.',
    impact: '3.3 V is 1.1 V above the absolute maximum. The sensor works on the bench but may drift, give unreliable readings or fail in use. Firmware cannot detect or correct this; if the sensor fails the reminders continue but heart rate and SpO2 are lost.',
    fix: 'Add a 1.8 V LDO (for example AP2112K-1.8 or TLV70018) from +3.3 V, feeding pin 11 only, with 1 uF at the pin. Keep VLED+ on its own supply (issue 5).' },
  { n: 5, sev: 'M', title: 'Green LED cannot run from 3.3 V', status: 'Present (firmware uses infrared instead)',
    find: 'The MAX30101 green LED needs 4.5 to 5.5 V on VLED+ (pins 9 and 10); red and IR need 3.1 to 5.0 V. VLED+ is on +3.3 V. On the first board green gave no usable pulse.',
    impact: 'Wrist wearables normally use green light for heart rate. This board uses infrared, which works at rest but gives a much smaller wrist pulse and is more affected by fit and movement.',
    fix: 'Feed VLED+ from a 5 V boost converter sized for LED pulses up to 50 mA, with local bulk capacitance.' },
  { n: 6, sev: 'M', title: 'Motor runs from the 3.3 V rail', status: 'Present',
    find: 'The vibration motor is switched by Q1 (BSS138) from +3.3 V, the same rail as the processor and sensors. It draws a peak of about 70 mA.',
    impact: 'Each buzz pulls the 3.3 V rail down. Powered from a programmer the band restarted at every buzz; on a nearly empty battery the same can happen. The BSS138 is specified for a 4.5 V gate drive and is only partly on at 3.3 V.',
    fix: 'Power the motor from the battery after the switch, add bulk capacitance (for example 22 to 47 uF) near the motor and the regulator, and use a MOSFET specified at a 2.5 V gate drive. Keep the flyback diode (D1).' },
  { n: 7, sev: 'M', title: 'Battery and motor wired straight to test pads', status: 'Present (both came loose in shipping)',
    find: 'There are no connectors: the battery is soldered to TP1 (V_bat) and TP2 (GND), and the motor to TP7 (+3.3 V) and TP8 (motor switch). The pads are 1 mm test points with no strain relief.',
    impact: 'Fine wires break off easily. On the delivered prototype the battery was not connected and the motor wires came off at the motor end.',
    fix: 'Use a small connector for the battery (for example a 1.0 mm JST SH) and either a connector or larger solder pads with a strain-relief slot or glue point for the motor.' },
  { n: 8, sev: 'm', title: 'Programming pads are hard to use', status: 'Present',
    find: 'SWD is on four 1 mm pads (TP3 to TP6) on the back, about 2.2 mm apart (not a standard pitch), with no reset line, and the band must be opened to reach them.',
    impact: 'Programming needs soldered wires or hand-held pogo pins, which is slow and unsuitable for production.',
    fix: 'Add a Tag-Connect TC2030 footprint or a 1.27 mm 10-pin debug header with RESET (P0.21), and plan Bluetooth firmware updates (see the flashing guide, section 9).' },
  { n: 9, sev: 'm', title: 'Status LED under-powered and always drawing current', status: 'Present',
    find: 'The WS2812 RGB LED (D4) is rated for 3.5 to 5.3 V and runs from 3.3 V. Its built-in controller draws about 1 mA even when the LED is dark.',
    impact: 'Colour and brightness can vary between parts and with temperature, and the idle current shortens battery life.',
    fix: 'Use an RGB LED driven directly from GPIOs through resistors, or put the WS2812 on a switched supply.' },
  { n: 10, sev: 'm', title: 'BMI270 interface-select pin floats', status: 'Present (firmware drives it high)',
    find: 'The BMI270 chooses I2C or SPI from its CSB pin (P0.23), which has no pull-up on the board.',
    impact: 'Until the firmware drives the pin, the sensor could start in the wrong interface mode.',
    fix: 'Add a 10 kOhm pull-up to 3.3 V, or tie CSB to 3.3 V if only I2C will be used.' },
  { n: 11, sev: 'm', title: 'Duplicate I2C pull-ups', status: 'Present',
    find: 'R6 and R8 are both on SCL, and R7 and R9 both on SDA (4.7 kOhm each, about 2.35 kOhm in parallel).',
    impact: 'Works, but wastes current while the bus is low and adds two parts.',
    fix: 'Fit one 4.7 kOhm pull-up per line.' },
  { n: 12, sev: 'm', title: 'Heart-rate sensor interrupt not connected', status: 'Present (firmware polls)',
    find: 'The MAX30101 INT pin (13) is not routed to the processor.',
    impact: 'The firmware has to poll the sensor, which keeps the processor awake more often than needed.',
    fix: 'Route INT to a free GPIO with a pull-up.' },
  { n: 13, sev: 'm', title: 'Large capacitor on the reset pin', status: 'Present',
    find: 'P0.21 (reset) has a 100 kOhm pull-up with a 10 uF capacitor (C8), a 1 second time constant.',
    impact: 'Slow, soft reset edge; a value of 100 nF or less is usual.',
    fix: 'Reduce C8 to 100 nF or remove it.' },
  { n: 14, sev: 'm', title: 'No ESD protection on USB-C', status: 'Present',
    find: 'VBUS and the CC lines go directly to the charger and resistors.',
    impact: 'A wearable is plugged in daily; static discharge at the connector can damage the charger.',
    fix: 'Add a TVS diode on VBUS (and on CC if space allows).' },
  { n: 15, sev: 'i', title: 'No 32.768 kHz crystal', status: 'Accepted for the prototype',
    find: 'The BMD-350 module has no low-frequency crystal, so the firmware uses the internal RC oscillator.',
    impact: 'The band\'s clock can drift by up to about 45 seconds a day. Acceptable because the app sets the time on every connection.',
    fix: 'Optional: add the 32.768 kHz crystal if the band must keep accurate time without the phone.' },
  { n: 16, sev: 'i', title: 'No skin-temperature sensor', status: 'Requirement not met by this board',
    find: 'The board has no temperature sensor, so the skin-temperature requirement cannot be met.',
    impact: 'Needs a hardware change if the requirement stays.',
    fix: 'Add a digital skin-temperature sensor on the I2C bus, in contact with the skin through the case back.' },
];

const issueBlocks = [];
for (const it of issues) {
  issueBlocks.push({ h2: `${it.n}. ${it.title}` });
  issueBlocks.push({ table: { widths: [1700, 8380], head: [`Severity: ${SEV[it.sev]}`, `Status: ${it.status}`], rows: [
    ['Finding', it.find], ['Impact', it.impact], ['Fix in next revision', it.fix]] } });
}

const pcbDoc = {
  title: 'Umbra Wristband: PCB Known Issues for the Next Revision',
  subtitle: 'Board as built (KiCad project1, last changed 9 October 2026)  |  10 December 2026',
  footer: 'Umbra PCB known issues',
  blocks: [
    { h1: 'Purpose' },
    { p: 'The production files are delivered exactly as the boards were built. This document lists the problems found in that design during bring-up, firmware development and testing, so that they can be corrected in the next PCB revision. No change has been made to the KiCad files. One problem (issue 1) was corrected by hand on the shipped prototype; all the others are present on it.' },
    { p: 'Severity: Critical means a safety risk or a part used outside its absolute ratings. Major means a function is limited or unreliable. Minor means it works but should be improved. Info records a design limit.' },
    { note: { kind: 'warn', title: 'Before a battery is charged in the band', text: 'Issues 1 to 3 concern the battery. Issue 1 is corrected on the shipped prototype only. Issue 2 must be checked on each board before a battery is charged over USB.' } },
    { h1: 'Summary' },
    { table: { widths: [600, 5000, 1300, 3180], head: ['#', 'Issue', 'Severity', 'Status on the shipped prototype'],
      rows: issues.map((it) => [String(it.n), it.title, SEV[it.sev], it.status]) } },
    { h1: 'Details' },
    ...issueBlocks,
    { h1: 'Related mechanical issue: enclosure sensor window' },
    { p: 'Not a PCB fault, but it limits heart rate and SpO2 more than any board setting. Measured on the same wearer at rest:' },
    { table: { widths: [3700, 3190, 3190], head: ['', 'Bare PCB on the wrist', 'In the enclosure'], rows: [
      ['IR pulse (share of the light)', '350 to 770 ppm', '25 to 185 ppm, mostly under 125'],
      ['Heart-rate signal quality', '65 to 93, steady readings', 'mostly 5 to 55, short locks'],
      ['SpO2', '93 to 94% (6 of 6 to 7 windows good)', 'no good windows'],
    ] } },
    { p: 'LED light reflects inside the window straight into the photodiode, and less of it passes through the skin. In order of effect, the next enclosure should have:' },
    { steps: [
      'An opaque barrier between the LED and photodiode openings through the full thickness of the window (two separate openings, or black ink or foam between them).',
      'No air gap: the sensor face against the window (or an optically clear pad), with a thin window flush with or 0.2 to 0.5 mm proud of the case back so it presses on the skin.',
      'Matte black inner surfaces around the sensor.',
    ] },
    { p: 'A quick check before redesigning: cut an open hole over the sensor in one enclosure. If readings return to the bare-PCB figures, the window is the cause.' },
  ],
};

(async () => {
  for (const [model, name] of [[flashing, 'Umbra_Firmware_Flashing_Guide'], [pcbDoc, 'Umbra_PCB_Known_Issues']]) {
    await toDocx(model, path.join(out, name + '.docx'), __dirname);
    toHtml(model, path.join(out, name + '.html'), __dirname);
    console.log('wrote', name);
  }
})();
