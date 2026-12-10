# Umbra Smart Hydration Band: Firmware

Firmware for the Umbra smart hydration wristband, version 1.2.0. It runs on the
BMD-350 module (Nordic nRF52832) under Zephyr RTOS (nRF Connect SDK v3.3.1).

## Features

- Water reminders that work stand-alone, with no app or pairing: Daily Mode
  (white LED, every 90 min) and Night Mode (green LED, every 35 min), switched
  with the button or from the app.
- Quiet hours for Daily Mode (23:00 to 07:00 by default).
- Heart rate from the MAX30101 infrared channel, once a second while worn.
- SpO2 spot checks every 30 minutes while worn, or on request from the app.
- Step counting with the BMI270, including steps today (midnight to midnight).
- Battery level with phone-style smoothing, and automatic switch-off on a flat
  battery.
- Steps, heart rate and SpO2 logged to flash and synced to the app on
  reconnection.
- Bluetooth Low Energy: standard Heart Rate, Battery and Device Information
  services plus the Umbra service for mode, intervals, time, quiet hours, log
  sync, SpO2 and haptic commands.
- Hardware watchdog, with mode, schedule, time and step count kept through a
  reset.

## Hardware

| Function | Part | Connection |
| --- | --- | --- |
| MCU and radio | BMD-350-A-R (nRF52832) | |
| Optical sensor | MAX30101 | I2C `0x57`, interrupt not connected (polled) |
| Motion sensor | BMI270 | I2C `0x68`; CSB on P0.23, driven high for I2C |
| I2C bus | | SDA P0.26, SCL P0.27, 400 kHz |
| Haptic motor | via Q1 (BSS138) | P0.24, active high |
| Status LED | WS2812 | data on P0.25 (SPIM2 MOSI) |
| Button | SW2 to GND | P0.14, internal pull-up |
| Battery voltage | divider R10/R11 | P0.28 (AIN4) |
| Debug | SWD, RTT logging | test pads TP3 to TP6 |

The board is built as `nrf52dk/nrf52832` with the pin map and sensor settings
in `boards/nrf52dk_nrf52832.overlay`. The BMD-350 has no 32.768 kHz crystal, so
`prj.conf` selects the internal RC low-frequency clock.

## Project layout

```text
Firmware/
├── CMakeLists.txt
├── prj.conf                         Kconfig: BLE, storage, logging, version
├── boards/
│   └── nrf52dk_nrf52832.overlay     pin map, MAX30101 and LED configuration
├── include/
│   ├── app_config.h                 user-adjustable settings (see below)
│   └── *.h                          one header per module
├── src/
│   ├── main.c                       start-up and main loop
│   ├── band_mode.c                  modes, LED colour, reminder schedule
│   ├── haptic.c                     motor patterns
│   ├── button.c                     button debounce
│   ├── status_led.c                 WS2812 colours
│   ├── max30101.c                   MAX30101 FIFO reads
│   ├── heart_rate.c                 heart-rate estimator
│   ├── spo2.c                       SpO2 spot checks
│   ├── step_counter.c               BMI270 set-up and step counter
│   ├── daily_steps.c                steps today, kept in flash
│   ├── battery.c                    battery voltage and percentage
│   ├── ble_service.c                advertising and GATT services
│   ├── data_log.c                   flash log of steps, heart rate, SpO2
│   ├── storage.c                    settings in flash (NVS)
│   ├── wall_clock.c                 time of day set by the app
│   └── watchdog.c                   hardware watchdog, reset reason
└── docs/
    ├── BLE_INTERFACE.md             Bluetooth interface for the app developer
    └── DESIGN.md                    design notes and algorithms
```

## Building

Install the nRF Connect SDK v3.3.1, most easily through Visual Studio Code with
Nordic's nRF Connect extension. Then either open this folder in VS Code, add a
build configuration for board `nrf52dk/nrf52832` and build, or from an nRF
Connect SDK terminal:

```bash
west build -b nrf52dk/nrf52832 -p always
```

The image to program is `build/merged.hex`.

## Flashing

Any SWD programmer that supports the nRF52832 works: a SEGGER J-Link, a Nordic
development kit (nRF52 DK) used as a programmer, or a CMSIS-DAP probe with
pyOCD. Connect SWDIO, SWDCLK, GND and the 3.3 V sense line to test pads TP5,
TP4, TP6 and TP3 on the back of the board. With a J-Link or a DK:

```bash
west flash --erase
```

`--erase` clears the whole chip, including stored settings and the data log.
It is required when the flash layout changes between versions. The separate
flashing guide delivered with the firmware gives step-by-step instructions for
low-cost programmers.

## Configuration

User-adjustable settings are in `include/app_config.h`:

| Setting | Default | Meaning |
| --- | --- | --- |
| `APP_DAILY_REMINDER_MIN` | 90 | Daily Mode reminder interval, minutes |
| `APP_NIGHT_REMINDER_MIN` | 35 | Night Mode reminder interval, minutes |
| `APP_QUIET_START_MIN`, `APP_QUIET_END_MIN` | 23:00, 07:00 | Daily Mode quiet hours |
| `APP_HAPTIC_*` | 200/200/300 ms | Reminder and button vibration timing |
| `APP_SPO2_FIRST_S`, `APP_SPO2_INTERVAL_S`, `APP_SPO2_RETRY_S` | 2 min, 30 min, 5 min | SpO2 schedule |
| `APP_SPO2_CAL_A/B/C` | 0, -15, 102.8 | SpO2 calibration (interim) |
| `APP_BATTERY_OFF_MV` | 3300 | Switch-off voltage |
| `APP_LED_LEVEL` | 40 | Status LED brightness, 0-255 |

The app can change the reminder intervals and quiet hours at run time; its
values are kept in flash. Algorithm constants are at the top of
`src/heart_rate.c` and `src/spo2.c`; see `docs/DESIGN.md` before changing
them.

The firmware version is set once, in `prj.conf`
(`CONFIG_BT_DIS_FW_REV_STR`). It is printed at start-up and reported over
Bluetooth.

## Debug output

Logs go over SEGGER RTT, channel 0 (J-Link RTT Viewer, or the RTT terminal of
the nRF Connect extension). At start-up the band prints its firmware version,
the reason for the last reset and the SpO2 schedule; then one status line per
second while worn:

```text
Smart Hydration Band, firmware 1.2.0

  time    heart rate    steps   status
  -----   ----------   ------   ----------------------------
  00:01   --                0   no skin contact
  00:04   --                0   measuring, ready in 11 s
  00:15    83 bpm           0   signal good (85)
  00:41    84 bpm           0   signal unsure (44), holding last value
```

## Release procedure

1. Raise `CONFIG_BT_DIS_FW_REV_STR` in `prj.conf`.
2. Build pristine: `west build -b nrf52dk/nrf52832 -p always`.
3. Program each unit with a full erase (`west flash --erase`). The start-up log
   shows the new version, `boot 1` and an empty data log.
4. Check the battery millivolts on RTT against a multimeter.
5. Switch the band off with the power switch for shipping.

## Known limitations

- SpO2 uses an interim calibration that has not been checked against a
  reference oximeter. Readings are a wellness estimate (see
  `docs/DESIGN.md`).
- Heart rate uses the infrared LED, because the green LED needs a higher LED
  supply than this board provides. Arm movement is not compensated.
- The band has no battery-backed clock: quiet hours and the start of a new day
  need the time from the app after each power-on.
- No skin-temperature sensor on this board.
- Hardware issues for the next board revision are listed in the separate PCB
  known-issues document.
