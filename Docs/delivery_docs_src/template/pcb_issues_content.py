HEADER = 'Umbra Smart Hydration Wristband'
TITLE = 'PCB Issues in the Current Revision'
DATE = ('10', 'th', ' Dec 2026')

BLOCKS = [
    ('h', '1. Purpose'),
    ('p', 'This document lists the issues found in the current PCB revision during '
          'bring-up and testing. The production files are shared as built. These issues '
          'are present in the current iteration and are to be corrected in the next '
          'revision.'),

    ('h', '2. Power and Battery'),
    ('b', 'Battery short circuit: the power switch (SW1) connects the battery directly to '
          'GND in the OFF position. This was corrected by hand on the delivered prototype '
          'only; the design files still have the original wiring.'),
    ('b', 'USB cannot power the board: VBUS from the USB-C connector feeds only the '
          'battery charger (U2). The board runs from the battery alone and does not '
          'operate from USB without a battery.'),
    ('b', 'Charge status LED: the LED (D3) is driven from the charger status pin to GND, '
          'so it stays off while a connected battery is charging and gives no charge '
          'indication.'),
    ('b', 'Charger variant: the charger is specified as MCP73831-5, which charges to '
          '4.50 V. A standard LiPo cell requires 4.20 V (MCP73831-2). The fitted part '
          'must be confirmed before charging a battery.'),
    ('b', 'Charge current: R3 (5 kOhm) sets 200 mA, which is too high for the small cell '
          'that fits the band.'),

    ('h', '3. Biometric Sensor (MAX30101)'),
    ('p', 'The MAX30101 supplies are not connected according to the sensor datasheet:'),
    ('b', 'VLED+ (pins 9 and 10) is connected to 3.3 V. It should be 5 V. The green LED '
          'needs 4.5 to 5.5 V and cannot be used, so heart rate currently runs on the '
          'infrared LED.'),
    ('b', 'VDD (pin 11) is connected to 3.3 V. It should be 1.8 V (absolute maximum '
          '2.2 V). The sensor works but is operating outside its rating, which risks '
          'unreliable readings or failure over time.'),

    ('h', '4. Motion Sensor (BMI270)'),
    ('b', 'The interface select pin (CSB, P0.23) has no pull-up. The I2C/SPI selection '
          'is undefined until the firmware drives the pin high at start-up.'),

    ('h', '5. Other Observations'),
    ('b', 'The vibration motor runs from the 3.3 V rail, so each vibration pulls the '
          'supply down and can reset the board on a low battery.'),
    ('b', 'The battery and motor are soldered directly to 1 mm test pads with no '
          'connectors or strain relief; the wires came loose during shipping.'),
    ('b', 'The programming (SWD) pads are 1 mm pads at a non-standard pitch on the back '
          'of the board, which makes programming difficult.'),
    ('b', 'The status LED (WS2812) is rated from 3.5 V but is supplied with 3.3 V.'),
]
