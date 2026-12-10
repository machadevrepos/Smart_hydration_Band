HEADER = 'Umbra Smart Hydration Wristband'
TITLE = 'Battery and Motor Connection Guide'
DATE = ('10', 'th', ' Dec 2026')

BLOCKS = [
    ('h', '1. Purpose'),
    ('p', 'The prototype was shipped with the battery disconnected and the vibration '
          'motor wires detached at the motor. This guide shows a repair technician '
          'where to connect the battery and the motor. Two connections are needed:'),
    ('b', 'Battery: solder the battery leads to the PCB at the two points shown in '
          'Figure 1, in place of the red and black wires fitted there now.'),
    ('b', 'Motor: the red and blue motor wires are already soldered to the PCB at TP7 '
          'and TP8. Solder their free ends to the motor terminals (Figure 2).'),

    ('h', '2. Battery Connection'),
    ('p', 'Important: the battery positive test pad (TP1) has been removed on this '
          'prototype. Battery positive connects to the middle terminal of the power '
          'switch SW1 instead. Do not use the TP1 position or the outer switch '
          'terminals.'),
    ('b', 'Remove the red and black wires currently soldered to the PCB.'),
    ('b', 'Battery red lead (+) to the middle terminal of SW1.'),
    ('b', 'Battery black lead (-) to pad TP2.'),
    ('b', 'Check polarity before switching on. Reversed polarity will damage the '
          'board.'),
    ('b', 'Insulate both joints so they cannot touch. The joint on the switch terminal '
          'is small; secure the lead so it is not pulled.'),
    ('img', 'figures/fig1_battery.png', 4.6),
    ('cap', 'Figure 1: Battery connection points on the PCB.'),

    ('h', '3. Motor Connection'),
    ('b', 'The red wire (TP7, +) and the blue wire (TP8, -) are already soldered to the '
          'PCB. Leave the PCB ends as they are.'),
    ('b', 'Remove the motor from the enclosure and place it with the black side facing '
          'up.'),
    ('b', 'Solder the red and blue wires to the motor terminals matching the colours in '
          'Figure 2.'),
    ('b', 'Insulate both joints and add strain relief (glue or tape) near the motor so '
          'the joints do not break when the band moves.'),
    ('img', 'figures/fig2_motor.png', 4.0),
    ('cap', 'Figure 2: Motor terminals, black side facing up.'),

    ('h', '4. Power Switch and Precautions'),
    ('b', 'Keep the power switch SW1 OFF (Figure 3) and the USB cable disconnected '
          'while working on the board.'),
    ('b', 'The battery is a single-cell 3.7 V LiPo. Avoid overheating it and do not '
          'short its leads.'),
    ('b', 'The board runs from the battery only; USB only charges the battery.'),
    ('img', 'figures/fig3_switch.png', 6.0),
    ('cap', 'Figure 3: Power switch SW1 in the OFF and ON positions.'),

    ('h', '5. Checking the Band'),
    ('b', 'Switch ON: the status LED turns solid white within a few seconds.'),
    ('b', 'Press the button once: the motor buzzes once and the LED turns green. This '
          'confirms the motor connection. Press again to return to white.'),
    ('b', 'No LED at switch-on: check the battery polarity and joints, and that the '
          'battery is charged.'),
    ('b', 'LED works but no buzz: check the motor joints.'),
    ('b', 'Before charging over USB, see section 2 of the PCB Issues document '
          'regarding the charger voltage.'),
]
