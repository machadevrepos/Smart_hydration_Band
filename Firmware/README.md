# Smart Hydration Band Firmware

Zephyr firmware for the Smart Hydration Band prototype (Umbra). This first
stage brings up the MAX30101 optical sensor and computes heart rate, and counts
steps with the BMI270.

## Hardware

| Signal | Connection |
| --- | --- |
| MCU | BMD-350-A-R (nRF52832 module) |
| MAX30101 | I2C address `0x57` |
| I2C SDA | P0.26 |
| I2C SCL | P0.27 |
| MAX30101 INT | not connected (polling only) |
| BMI270 | I2C address `0x68`, built-in step counter polled once a second |
| BMI270 CSB | P0.23, driven high (no pull-up on the PCB) |
| BMI270 INT1, INT2 | P0.30, P0.31 (not used yet) |
| Haptic motor | P0.24, gate of low-side switch Q1 (on = high) |
| Status LED | WS2812 D4, data on P0.25 |
| Push button | SW2, P0.14 to GND (internal pull-up) |

The board target is `nrf52dk/nrf52832` with `boards/nrf52dk_nrf52832.overlay`.
The MAX30101 driver in nRF Connect SDK v3.3.1 (Zephyr 4.3) takes its sensor
settings from devicetree, so they are in the overlay: red and IR (multi-LED mode,
slots 1 and 2; red at 0 mA except during an SpO2 measurement), 100 Hz (400 Hz averaged 4 to 1 on the chip), 411 us pulse width (18-bit; the driver default is
69 us / 15-bit), IR LED current `0xC0` with a 62.5 pA/LSB ADC range. The
older Kconfig-based driver copied in `Docs/MAX30101` does not match this SDK.
A dedicated BMD-350 board definition can replace this later; the overlay keeps
the pin mapping explicit for now.

The BMD-350 has no 32.768 kHz crystal, so `prj.conf` selects the internal RC
low-frequency clock.

## Project layout

```text
Firmware/
├── boards/nrf52dk_nrf52832.overlay   PCB pin map and MAX30101 node
├── include/
│   ├── app_config.h                  reminder intervals, motor timing, tuning
│   ├── heart_rate.h                  PPG heart-rate estimator API
│   ├── step_counter.h                BMI270 step counter API
│   ├── status_led.h                  status LED API
│   ├── button.h                      push button API
│   ├── haptic.h                      motor pattern API
│   ├── band_mode.h                   Daily and Night modes, reminders
│   ├── ble_service.h                 BLE link to the app
│   ├── battery.h                     battery measurement API
│   ├── watchdog.h                    hardware watchdog API
│   ├── storage.h                     flash storage API
│   ├── wall_clock.h                  time of day API
│   ├── data_log.h                    steps and heart-rate log API
│   ├── spo2.h                        SpO2 spot check API
│   └── max30101.h                    sensor wrapper API
├── src/
│   ├── main.c                        initialization and FIFO polling loop
│   ├── max30101.c                    sensor setup via Zephyr, burst FIFO reads
│   ├── heart_rate.c                  band-pass + windowed autocorrelation HR
│   ├── step_counter.c                BMI270 firmware load and step counter
│   ├── status_led.c                  WS2812 colors
│   ├── button.c                      button polling and debounce
│   ├── haptic.c                      motor patterns in the background
│   ├── band_mode.c                   mode, LED color and reminder timing
│   ├── ble_service.c                 advertising, services, app commands
│   ├── battery.c                     battery voltage, smoothed percentage
│   ├── watchdog.c                    hardware watchdog, reset reason
│   ├── storage.c                     settings and NVS in flash
│   ├── wall_clock.c                  time of day from the app
│   ├── data_log.c                    steps and heart-rate log in flash
│   ├── daily_steps.c                 steps today, midnight to midnight, in flash
│   └── spo2.c                        SpO2 spot checks
├── tools/raw_analyze.py              analyses raw recordings (see "Raw recordings")
├── raw.conf                          extra settings for a raw recording build
└── prj.conf
```

`max30101.c` owns the sensor. The Zephyr driver configures it at boot from the
devicetree; after that the wrapper reads the FIFO itself: the write/read
pointers and overflow counter first, then exactly the samples the sensor
produced in one burst read (red then IR, 18 bits each): two transfers per drain
instead of one per sample through `sensor_sample_fetch()`.
The estimator relies on evenly spaced samples (10 ms each), so polling jitter
does not affect the BPM; a FIFO overflow resets the estimator. `heart_rate.c` owns the signal
algorithm and has no sensor dependency, so it can be reused by a later SpO2 or
PPG path. `main.c` only wires them together.

## Build and flash

From an nRF Connect SDK terminal:

```bash
west build -b nrf52dk/nrf52832
west flash
```

In VS Code with the nRF Connect extension, use **Add build configuration**,
select board `nrf52dk/nrf52832`, then Build and Flash. The overlay in `boards/`
is applied automatically.

### Preparing a unit for delivery

1. Built pristine (`-p always`) with no `-DAPP_RAW_STREAM` or
   `-DAPP_SPO2_BENCH_MODE`, and `APP_SPO2_BENCH_MODE` is `0` in
   `include/app_config.h`. The start-up output must show `SpO2: first check at
   02:00 once worn`, and no `SpO2 BENCH MODE` or `RAW STREAM` line.
2. `CONFIG_BT_DIS_FW_REV_STR` in `prj.conf` is raised from the last build that
   left the bench, and the start-up line shows that version.
3. Flash with a full erase, so no bench data, boot count or test settings go to
   the client: `west flash --erase`. The start-up log then shows `boot 1` and an
   empty data log.
4. The MAX30101 VDD check in "Hardware caveats" is done on that unit.
5. Battery millivolts on RTT agree with a multimeter (see "Low battery").
6. Switch it off with the power switch (SW1) for shipping.

Open the Segger RTT viewer (or the nRF Connect extension's RTT terminal) to see
the output. Logs are on RTT channel 0.

Skin contact is detected from the raw IR level (`APP_CONTACT_IR_MIN` in
`include/app_config.h`). The first reading comes about 11 s after contact
(1 s contact debounce, 8 s window, 2 s filter settling). The monitor shows one
line per second while the sensor is on the skin:

```text
Smart Hydration Band, firmware 1.2.0

  time    heart rate    steps   status
  -----   ----------   ------   ----------------------------
  00:01   --                0   no skin contact
  00:04   --                0   measuring, ready in 11 s
  00:15    83 bpm           0   signal good (85)
  00:30    84 bpm           0   signal fair (72)
  00:41    84 bpm           0   signal unsure (44), holding last value
  00:47   --                0   no clear pulse, keep still (31)
  00:52   --               12   no skin contact
```

- `signal` is the periodicity of the last 8 s (0-100): good is 80 and above,
  fair 65-79, weak 50-64. The first reading needs 60 (a marginal first lock
  can be on half the rate); after that, below 50 the last value is held for up
  to 15 s, then the line shows `no clear pulse` with the score. `settling` means
  the signal level is still decaying after placement.
- Off the skin the status is printed once, then when the step count changes or
  every 10 s.
- Warnings and errors (FIFO overflow, I2C failures) still appear as normal
  Zephyr log lines.

## Step counter

`src/step_counter.c` uses the step counter built into the BMI270: it loads
Bosch's firmware, enables the counter and reads the 32-bit count once a second.
It talks to the chip over I2C directly with `CONFIG_BMI270=n`, because Zephyr's
driver loads the firmware in 256-byte writes that the nRF52832's I2C cannot
send, and has no step-counter API. The firmware blob comes from the Zephyr tree
(`drivers/sensor/bosch/bmi270/bmi270_config_file.h`). If the BMI270 fails to
start, an error is logged, steps show `--` and heart rate keeps running.

The chip's count starts at 0 at power-up and only grows until the next
power-up; a watchdog reset keeps it (no-init RAM, like the mode). Every
10 s the main loop checks that the BMI270 still has its setup: a supply dip
resets it, which turns its accelerometer off and clears its firmware and count.
If that happened it is started again (about 0.5 s, which also restarts heart
rate, as after any FIFO overflow) and the count carries on from the total, so
the app never sees steps go backwards. A failed restart is retried after 5 min.
A read showing more steps than a wrist could take since the last one is ignored.

**Steps today** (`src/daily_steps.c`) is what the app is sent and the status
line shows: steps from local midnight to midnight. It is kept in flash
(`umbra/steps_day`, the day and the count), so power-off does not lose it, and
it starts again from 0 at local midnight. It is saved on its own low-priority
thread at most once a minute and only when it changed (nothing while the wrist
is still), at once at midnight, and before a low-battery switch-off; switching
the band off with SW1 loses at most the last minute. A watchdog reset keeps it
exactly.

The band has no battery-backed clock, so midnight needs the time from the app:
after a power-on, until the app sets it, the count carries on from the saved
one. When the app then sets the time, a saved count from an earlier day is
dropped and today starts from the steps counted since power-on (RTT:
`steps today: saved count was another day's`). So a band switched off at night
and on in the morning shows yesterday's count plus the morning's until the
phone connects, then the right count; the app writes the time first on every
connection. A band never connected after power-on does not reset at midnight.
At start-up RTT prints `steps today: N carried over`, and at midnight
`steps today: new day, N yesterday, from 0`. The data log keeps the steps of
every 5 min (1 min at night) for history and past days.

Wrist-specific tuning and use of the interrupt lines are not implemented, and
accuracy on the wrist is not yet measured.

## Modes, LED, button and haptics

The band works with no app or pairing:

| Mode | LED | Reminder |
| --- | --- | --- |
| Daily, at power-up | White | Double tap every 90 min (default) |
| Night | Green | Double tap every 35 min (default) |

The app can set the mode and both intervals over BLE (see BLE). The intervals it
sets, 15-240 minutes (the app offers 20, 30, 45 and 60), are saved in flash and
kept through power-off; writing 0 restores a default. The mode is not kept
through power-off: the band always powers up in Daily Mode, as specified.

**Quiet hours.** Daily Mode reminders due from 23:00 to 07:00 local time are
skipped (logged as `reminder skipped: quiet hours`); the schedule carries on, so
the first reminder after 07:00 comes at its normal time. Night Mode always buzzes,
since a night out runs through these hours. The band has no battery-backed clock,
so quiet hours need the time from the app: the app should write it on every
connection. After a power-on, until the app has written it, there are no quiet
hours and the band buzzes through the night. A watchdog reset keeps the time.
The app can change the window or turn it off (start equal to end); the setting
is kept in flash. The clock runs from the nRF52's internal oscillator, accurate
to about 45 s a day, so writing it on each connection keeps it close.

The reminders, LED, button and BLE do not depend on the sensors. If the
MAX30101 does not start at power-up, the error is logged, the status line shows
`heart-rate sensor unavailable`, no heart rate is sent, and everything else runs. If MAX30101 reads start failing
later (loose connection, I2C fault), heart rate pauses with the status
`heart-rate sensor not responding` and resumes, after contact is found again,
when reads recover; the main loop goes on serving the button and reminders
throughout. The first failure and the recovery are each logged once. If the
sensor keeps answering but makes no samples for 1 s (it reset itself, for example
on a supply dip, and lost its settings), the settings the driver wrote at
start-up, read back once then, are written again and sampling restarts; this
repeats every second until samples return, logged once.

A button press, or a mode change from the app, switches mode, gives one buzz and
restarts the interval. A new interval from the app restarts the wait if it is the
current mode's. Each press, app change and reminder prints a line over RTT. The
default intervals are at the top of `include/app_config.h`, in minutes, with the
motor timings just below them.

Motor patterns run on the system work queue because the main loop must keep
draining the sensor FIFO. Not implemented yet: skipping reminders off the wrist.

The WS2812 uses Zephyr's `worldsemi,ws2812-spi` driver on SPIM2: MOSI on P0.25,
SCK on P0.22 (unconnected, but the SPIM stalls without a clock pin). `APP_LED_LEVEL` in `include/app_config.h` sets the brightness.
Each press prints a line over RTT with its time, number and result. `data sent`
means the SPI transfer finished, not that an LED received it. On P0.25 each color
bit lasts 2 us: a 0 is a 250 ns high pulse and a 1 is 750 ns. At `APP_LED_LEVEL` 40
each update is a 48 us burst, in green-red-blue order, each channel sending
`00101000` when on. This has not yet been confirmed on the board.

## Watchdog

The nRF52832 hardware watchdog resets the band if it is not fed for 10 s.
`main()` starts it first and feeds it on every loop pass (about every 40 ms),
but only while the system work queue, which runs the motor patterns and the
Bluetooth host, has also checked in within the last 5 s. A hang in either one,
or a fatal error that halts the CPU, therefore ends in a reset with reminders
running, instead of a silent band. The watchdog pauses while a debugger halts
the CPU.

A reset that keeps RAM (watchdog, fatal error, software reset, debugger) resumes
the same mode on the same reminder schedule: `band_mode.c` keeps the mode and
the time to the next reminder in no-init RAM, each with its inverse as a check,
and the start-up line says `(resumed after reset)`. Without this a Night session
would silently drop to Daily after a reset, and a band that kept resetting would
never reach a reminder. The same reset also keeps the time of day, the step
count and the battery percentage shown in the app, so its numbers carry on
instead of jumping; heart rate locks again within about 11 s and SpO2 is measured
again on schedule. Power-on, brown-out and the power switch start fresh in Daily
Mode.

After every start the RTT output shows why the chip reset, for example
`last reset: power-on` or `last reset: watchdog`. Any `watchdog` in a soak test
means something hung and needs investigating.

## BLE

The band advertises as `Umbra`, with no pairing, and runs the same with no app
connected. It advertises every 100-150 ms for 30 s after start-up and after each
disconnect, so a waiting app reconnects at once, then every 1022.5 ms until a
phone connects, which uses about a tenth of the radio current. It asks the phone
for a 200-400 ms connection interval to save power; the phone may choose
differently.

| Service | Characteristic | UUID | Access | Value |
| --- | --- | --- | --- | --- |
| Heart Rate | Measurement | `0x2A37` | Notify | Standard: flags byte, then bpm. Sent with each reading |
| Battery | Battery Level | `0x2A19` | Read, notify | 0-100 %, on change |
| Device Information | Firmware Revision | `0x2A26` | Read | Firmware version string, for example `1.0.0` |
| Umbra `1ab10000-fde9-42a3-ab5b-82416f9bca6e` | Steps | `1ab10001-...` | Read, notify | 32-bit little endian, on change |
| | Mode | `1ab10002-...` | Read, write, notify | 1 byte: 0 Daily, 1 Night, on change. Write to switch |
| | Haptic | `1ab10003-...` | Write | 1 byte: 1 fires the double tap |
| | Intervals | `1ab10004-...` | Read, write | Daily then Night minutes, uint16 LE each, 15-240, 0 = default. Kept in flash |
| | Time | `1ab10005-...` | Read, write | UTC seconds uint32 LE, then local offset from UTC in minutes int16 LE. Write on every connection. Reads 0 UTC if not set |
| | Quiet hours | `1ab10006-...` | Read, write | Start then end, local minutes after midnight, uint16 LE each, 0-1439. Equal = off. Default 1380, 420. Kept in flash |
| | Log control | `1ab10007-...` | Read, write | Read: oldest seq, next seq (uint32 LE each), capacity uint16, record length uint8, format version uint8. Write: uint32 seq to send from, 0 = oldest |
| | Log data | `1ab10008-...` | Notify | Log records, 20 bytes each (format version 2), several per notification, then a 4-byte end marker |
| | SpO2 | `1ab10009-...` | Read, write, notify | Status, last valid SpO2 % and its quality, its UTC time, latest R x 1000 (10 bytes). Write 1 to measure now |

An app should subscribe, then read Battery, Steps and Mode once for their current
values. The Umbra characteristic UUIDs share the service UUID's other digits.
The full interface for the app developer, with the connection sequence, is in
[`BLE_INTERFACE.md`](BLE_INTERFACE.md).

**Data log.** Steps and heart rate are logged to flash all the time, whether or
not an app is connected, so nothing is lost while it is away. One 20-byte record
covers 5 min in Daily Mode and 1 min in Night Mode (a mode change closes the
period early): start time, steps, mean and peak heart rate, mode, and the SpO2
reading taken in that period, if any. The ring holds
1024 records, about 3.5 days of Daily use or 17 hours of Night use, and then
overwrites the oldest. Records carry a sequence number that only grows, so on
each connection the app writes the number after the last one it has to Log
control, receives the newer records on Log data, then the end marker. Records
made before the app set the time after a power-on are sent with UTC time if they
are from the current boot, otherwise with seconds since their boot (flag bit 0
clear). The period in progress is written before a low-battery switch-off; a
reset loses at most that period. Writes run on their own low-priority thread,
since an NVS sector erase can take longer than the sensor FIFO lasts. During a
transfer the band asks for a 15-30 ms connection interval, then 200-400 ms again.

Changing the flash layout moves the settings partition, so the first flash of a
version that changes it (1.0.0, then 1.1.0 for the larger SpO2 records; 1.2.0
keeps the 1.1.0 layout) should erase the chip (`west flash --erase`); stored intervals, quiet hours and the log
then start from scratch.

The battery percentage uses a typical LiPo curve and has not been calibrated.
Battery is measured every 10 s, but never while the motor runs or in the 2 s
after (`APP_BATTERY_MOTOR_SETTLE_MS`): the motor's current pulls the voltage down
by 6% or more. The percentage shown in the app then behaves like a phone's
(`src/battery.c`): readings are filtered (median of five, then a one-minute
average), and the shown value moves 1% at a time, down at most once a minute and
only after the battery has stayed lower for that whole minute. It goes up only
while charging, which the band recognises from the voltage staying 5% or more
above the shown value (at 100% when the shown value is within 5% of full) for two
minutes (the charger's status pin is not wired to the nRF52), and then at most 1%
every 100 s, about the rate the ~200 mA charger fills a 500 mAh cell. A watchdog reset keeps the shown value; otherwise the first
shown value is the median of five readings 20 ms apart, so one bad conversion at start-up cannot show for minutes. RTT prints
`battery 86% (3842 mV = 84%, filtered 3851 mV)`: shown, this reading and its own
percentage, the filtered voltage, and `charging` while charging. If the motor is
kept busy for a minute (an app buzzing nonstop), a reading is taken anyway for
the low-battery check below but not shown.

The curve shows 100% from 4.15 V, where a full cell rests off the charger, so a
charged band stays at 100% for a while, and 0% at 3.3 V, where it switches off.

**Low battery.** After six readings in a row (one minute) below 3.3 V (0%), the
band switches itself off: motor and LED off, MAX30101 and BMI270 shut
down, then nRF52 system off. A flat LiPo otherwise ends in brown-out resets and
erratic behavior. The LED going dark is the sign. Charge it, then press the
button (or cycle the power switch) to start again; if the battery is still
under 3.3 V it switches off again after a minute. Readings under 2.5 V are taken
as a measurement fault and ignored, so a broken divider cannot keep the band off.
The thresholds are in `include/app_config.h`. Because the battery reading is not
calibrated, compare the RTT millivolts with a multimeter before shipping.

When it's off this way, the WS2812 still draws its idle current (roughly 1 mA)
from the 3.3 V regulator, so the battery keeps draining slowly. For storage or
shipping, use the power switch (SW1), which disconnects the battery.

**Transition:** the current app reads only the Nordic UART Service, so that stays
until the app uses the services above. It sends a JSON line a second, only once
subscribed, and accepts text containing `trigger_haptic`:
`{"session_active":false,"heart_rate":84,"steps":120,"battery":78}`. Then remove
it from `src/ble_service.c` and drop `CONFIG_BT_NUS`.

`heart_rate` is in every line; `0` means there is no reading right now (off the
wrist, settling, sensor fault). The app must show that as "no reading" rather than
"0 bpm", and must not keep the last value. On the Heart Rate Service, no reading
means no notification, so an app using it should treat a few seconds without one
the same way.

Anyone nearby can connect, since the client's requirement is no pairing, so they
could also trigger a buzz. Haptic commands less than 2 s after the last one are
ignored (and logged), so an app cannot buzz the band nonstop. The GATT write
still succeeds, so the app sees no error.

## SpO2

SpO2 is measured in spot checks by `src/spo2.c`, the way wrist devices do it, since
continuous SpO2 at the wrist breaks down with any movement. It is a wellness
estimate, not a medical reading.

**When.** About 2 min after power-up, then every 30 min while the band is worn
(the client's sampling plan), 5 min after a failed attempt, and when the app
writes `1` to the SpO2 characteristic. A scheduled check, once due, waits for a
good moment: skin contact, the wrist still for 8 s (no axis moving more than
50 mg) and a heart-rate quality of 65 or more, the level every window needs
anyway. It then starts at once. On a fixed clock a check that caught a moving
wrist or a weak pulse was thrown out and not tried again for 5 min; this way it
waits, reading the accelerometer each pass, and measures the moment the wearer
is still, so far more checks succeed. RTT shows `SpO2: due, waiting for a still
wrist and a clear pulse` while it waits. A check the app asks for starts at
once. The intervals are in `include/app_config.h`.

**Bench mode** (`APP_SPO2_BENCH_MODE` in `include/app_config.h`) is for testing
and calibration: the first check starts as soon as the heart rate locks, and the
next follows 10 s after each one ends, so a seated session gives a reading about
every 45 s. The red LED is then lit most of the time. While it is on, the build
prints a warning and the band prints `SpO2 BENCH MODE` at start-up. **Set it to 0
before delivery.**

**Method.** It follows the open-source RF algorithm for the MAX3010x
(R. Fraczkiewicz, [MAX30102_by_RF](https://github.com/aromring/MAX30102_by_RF),
the usual replacement for Maxim's RD117 reference code), with an interim
calibration (see below), and three changes for a band worn loosely on the wrist rather
than a fingertip pressed on the sensor:

| | RF algorithm (fingertip) | This firmware (wrist) |
|---|---|---|
| DC | mean | mean |
| Pulse (AC) | RMS of the linearly detrended signal | 0.9-3 Hz band-pass (as heart rate), then a least-squares fit of red against IR |
| Signal check | red/IR Pearson correlation >= 0.8 | >= 0.70 per window, plus movement (accelerometer), level and perfusion checks |
| Pulse check | IR autocorrelation ratio >= 0.5 (the signal repeats at the pulse rate) | the same measure, from the heart-rate estimator: mean quality >= 65 over the window |
| Valid R | 0.02-1.84 | 0.02-1.84 |
| Result | one 4 s buffer | 4 s windows until six are good (at most twelve), pooled into one R |
| SpO2 from R | -45.060 R² + 30.354 R + 94.845 (RD117, MAX30102) | interim 102.8 - 15 R, not oximeter-checked (see "SpO2 calibration"); R 1.0 or more rejected |

Why the changes: a loose fit gives a smaller pulse and more noise, and the red
pulse is the weaker one. With RF's RMS ratio, red noise raises R, so readings
drift down (and fail the 0.8 check) as the fit loosens. The fit of red against
IR only counts the part of the red signal that moves with the IR pulse, so noise
does not bias R. Pooling the good windows of a measurement, each weighted by
the strength of its pulse, then averages out the extra noise that the lower
correlation threshold lets in.

The pulse check matters most for a loose fit. When the band shifts on the skin,
red and IR swing together and still correlate well (about 85%), but their ratio
is near 1, which reads as about 85% SpO2. The accelerometer barely notices (20-40
mg), while the heart rate shows "no clear pulse" (quality 20-50) at the same
time. A wrist test before this check gave 95%, then a failed attempt, then a
false 85% from exactly such windows; with the check those windows are rejected
and the measurement is retried instead.

**How, 30-55 s.** The red LED (off otherwise) is turned on and its current
adjusted so the red level sits near 120000 counts. After 2 s for the filters to
settle, 4 s windows are measured. In each, DC is the mean of each channel and

    R = (sum red x IR / sum IR²) x (IR DC / red DC)

on the band-passed signals, the ratio of ratios (red AC/DC) / (IR AC/DC) with the
red AC taken as the part that follows IR. A window is rejected for more than
100 mg of movement on any axis (BMI270), a DC level outside 20000-250000, a
perfusion index (AC/DC) under 20 ppm on either channel, a heart-rate quality
under 65 on average over the window (no clear pulse; `pulse too small` when the
IR pulse is also under 150 ppm), red and IR pulses that correlate under 0.70,
or R outside 0.02-1.84. A failed check is reported to the app as movement only
when most windows moved or had a normal-sized pulse without a clear rhythm (the
band shifting); mostly small or weak pulses report `pulse too weak`. Measuring
stops at six good windows, at twelve windows, or early when the wrist keeps
moving (fewer than two good of the first five, or four good no longer
reachable).

**Pulse-locked windows (the enclosure).** A window without a clear pulse is
still good if, at the heart rate being shown (from either heart-rate
estimate), the IR line stands 4 times above IR 0.5 Hz either side, red moves in
step with IR there (coherence 0.8), and that IR pulse is 40 ppm or more. Its R
is then red against IR in that one DFT bin, so movement and light reflected by
the enclosure, which swing red and IR together (R near 1) mostly at other
frequencies, drop out. A measurement with any such window pools all its windows
this way (`pooled at the heart rate` in the summary), and each window prints a
second line, `at the heart rate: R ..., IR ... ppm, ... x the noise, red/IR
...%`. A due check also starts on a live 16 s heart-rate reading, not only on
quality 65. On synthetic signals at the enclosure's level, R came within 0.05
(under 1% SpO2) of the truth from a 40 ppm pulse, but 0.13 high (about 2% low
SpO2) at 30 ppm, hence the 40 ppm floor. Check it on a raw recording and
against a fingertip oximeter in the enclosure (`lock_R` in
`tools/raw_analyze.py`).

**Red and IR in step (the fully fitted enclosure).** Closed up, the heart-rate
estimate found no rhythm at all, so no window passed the pulse check and no
heart rate was there to lock onto, yet the windows themselves were blood: in a
check on 1 Dec all five had red/IR correlation 96-99%, R 0.60-0.68 and IR
100-499 ppm, the bare board's R range. A window without a clear pulse is now
also good when red and IR correlate at 95% or more, the IR pulse is 40 ppm or
more, and R is 0.30-0.85, away from the R near 1 of the band moving on the
skin (`good, red and IR in step`). A measurement using such windows also needs
their pooled correlation at 95% and R up to 0.85; that check would have given
about 93%. The R cap means this path cannot report below about 90%: a lower
true SpO2 gives no reading from it rather than a wrong one. A due check that
has waited a minute without a pulse also starts on a still wrist alone.

With at least four good windows within 30% of their median R, those windows are
pooled into one fit of red against IR, giving the final R, and SpO2 comes from
the curve, shown as 80-100%, with a quality score (share of measured windows
used x pooled correlation, 0-100). A result under 80%, or a pooled R of 1.0 or
more, is treated as an unstable signal and retried rather than reported: at
rest it is far more likely a bad wrist signal than real. Otherwise no value is reported, and the result line
gives the reason (movement, weak pulse, unstable signal, off the wrist). Windows
rejected for no clear pulse count as movement in that reason, since on a quiet
accelerometer they mean the band is shifting on the skin.

RTT shows one line per window and the result. Each window also prints RF's RMS
ratio in brackets for comparison:

```text
  SpO2: measuring, keep still, red LED 51.0 mA (red level 105854, IR level 166421)
  SpO2 window 1: R 0.483 (RMS 0.493), PI red 102 ppm, IR 208 ppm, corr 98%, pulse 86, move 20 mg, DC red 105935 IR 166256, good
  ...
  SpO2 summary: 6 of 6 windows good, 6 pooled, R 0.515 (median 0.517, spread 14%), corr 97%
  01:00   SpO2 98% (quality 97, R 0.515)
```

**The wrist signal is the main risk.** The wrist pulse on this board is small
(IR 150-280 ppm of DC held firmly, less in a loose fit), and red is weaker. The
first thing to check on the board is the per-window `PI red` and `corr`: if most
windows are rejected at rest, the optics (LED current, band fit, light
shielding) limit SpO2 before the algorithm does. The thresholds are at the top
of `src/spo2.c`.

### SpO2 calibration

**The current calibration is an interim one, not checked against an oximeter.**
`A`, `B` and `C` in `include/app_config.h` give SpO2 = 102.8 - 15 R:

| R | 0.25 | 0.32 | 0.43 | 0.52 | 0.70 | 1.0 |
|---|---|---|---|---|---|---|
| SpO2 | 99% | 98% | 96% | 95% | 92% | 88% (rejected, see below) |

How it was set: on the prototype, seated at rest with a clean signal (red/IR
correlation 81-99%), the band read R 0.32-0.52 across sessions. The spread
comes from how the board sits on the wrist (pressure, light reaching the
detector without passing through skin), not from the wearer, whose SpO2 at rest
is normally 95-98%. No reference oximeter was available, so the line was set to
map that resting range onto 95-98%.

Its limits, which the client should be told:

- It is an estimate for a healthy wearer at rest, not a measurement traceable
  to a reference.
- Its slope is flatter than a real calibration (Maxim's is about 33% per unit
  of R in this range), so a real fall in oxygen shows as a smaller fall. A
  pooled R of 1.0 or more is rejected as an unstable signal whatever the curve
  says, since red and IR swinging by the same fraction is the signature of the
  band moving on the skin.
- The enclosure will change the optics, and with them R.

The published curves were tried first and both showed 100% at rest, because this
band reads R 0.32-0.45 in a good fit:

- Maxim's MAX30101 calibration (MAX32664 sensor-hub default),
  1.5958422 R² - 34.659664 R + 112.68987: 100% below R 0.37, so two sessions at R
  0.32-0.33 showed 100%.
- Maxim's RD117 curve (MAX30102 reference code, used by RF),
  -45.060 R² + 30.354 R + 94.845: peaks at R 0.34 and stays at 99-100% up to R
  0.47, so sessions at R 0.43 showed 100%.

Since then the same wearer read R 0.60-0.66 on the bare board (93-94%) and
0.34-0.76 in the fitted enclosure (91-98% from checks minutes apart), so the
line reads low for this wearer and the enclosure moves R further: it needs a
reference, not another guess. `tools/spo2_calibrate.py` does the fit: run
checks with a fingertip oximeter on the same arm, note its reading during each,
and give it the RTT log and the readings (its header explains). With 3-5 pairs
at rest it fits the offset C and keeps the slope; with 6 or more over 4% or
more, the line. It prints the `#define` lines and the error against the
oximeter, and warns when the band's R is too unsteady (over 2% RMS) to
calibrate.

**Reporting rules.** A check is reported only at quality 40 or more (share of
measured windows used, times the pooled red/IR correlation; every bare-board
check had 82 or more, while a fitted-enclosure 98% came from 4 of 12 windows,
quality 29). The SpO2 shown is the median R of the last three good checks
within 90 minutes, so one check that reads high or low does not swing the app
(RTT: `this check R ..., shown from the median of N checks`); a lasting change
shows once it is in two of the three.

Replace the interim line with a fit against a fingertip oximeter, done in the
enclosure. The quickest check is a one-point offset: wear a fingertip oximeter
on the same arm, take 3-4 readings side by side, and if the band reads
consistently higher or lower, change `C` by the average difference. A full
calibration:

1. Fix the MAX30101 VDD supply first (see Hardware caveats); calibration data
   taken with the sensor out of specification would have to be redone.
2. Wear the band and a fingertip pulse oximeter on the same arm, seated, still.
3. Ask for a measurement (write `1` to SpO2, or wait for the scheduled one) and
   note the R from the result line and the oximeter's reading.
4. Repeat for 5-10 people, a few sessions each, for 20 or more good pairs.
5. Fit SpO2 = A R² + B R + C (or a line, with A = 0) by least squares and put
   A, B and C in `app_config.h`.

Healthy people read 95-99%, so this calibrates the normal range well. Proving
accuracy at low saturations needs a clinical desaturation study, which is out of
scope.

## Heart-rate algorithm

No open-source MAX30101 algorithm is built for the wrist: Maxim's RD117
reference code (MAXREFDES117), the RF algorithm that improves on it, and
SparkFun's beat detector are tuned for IR on a fingertip,
and Maxim's wrist algorithm runs closed-source on the MAX32664 sensor hub. That
hub's documentation says its default wrist algorithm uses the green LED and
needs an accelerometer for motion. This firmware follows the same approach
without the motion part:

- **IR only.** Green is normally best on the wrist, but the MAX30101 green LED
  needs a 4.5-5.5 V LED supply and this board gives it 3.3 V (see Hardware
  caveats). A wrist recording showed a clear IR pulse and no usable green, and
  red is lit only during an SpO2 measurement, so green is off and red is at 0 mA
  the rest of the time to save power.
- **Band-pass 0.9-3 Hz**, decimate to 50 Hz. Chosen from a raw wrist recording
  (`Docs/Raw_logs.md`): the pulse is nearly a sine at 1.4 Hz with slow lines at
  0.2-0.7 Hz. Lower corners locked on half the rate; first-differencing, used
  earlier, boosted noise. The cost is a weaker signal below about 50 bpm.
- **Normalized autocorrelation of an 8 s window every second**, over 40-200
  bpm. The output rate is steady and does not depend on individual beats being
  found.
- **Measured sample rate.** The MAX30101 runs from its own oscillator; on the
  first board it ran about 5% fast (~105 Hz), which would read every heart rate
  5% low. `main.c` counts samples against the calibrated nRF clock over 10 s
  windows and passes the measured rate to the estimator.
- **Choosing the rate.** The shortest lag with a peak within 90% of the best
  one, or the peak closest to the last rate (within 20 bpm). A lower peak at a
  shorter lag is the second bump of each beat, not the rate, so the half lag
  is taken only if its peak reaches 80% of the chosen one. A different rate must
  persist for 5 s before it shows, or 10 s against a tracked peak, which also
  recovers from a wrong first lock. Then parabolic interpolation and the median
  of the last 3 estimates.
- **Artifact handling.** One-second segments over 2x the window's median level
  are zeroed (motion bursts), and a window whose oldest 2 s are over 2.5x its
  newest 2 s is rejected (the board settling after placement).

Synthetic check (pulse with dicrotic notch, beat-to-beat interval jitter and
amplitude variation, noise, 0.1 Hz and 0.27 Hz baseline drift): worst average
error under 2 bpm from 45 to 190 bpm, including drift 60x the pulse amplitude.
When the pulse is too weak it reports `--` rather than a wrong value. A 70 to
140 bpm ramp lags by about 5 bpm because of the window. This is not a wrist
accuracy result; validate against a chest strap or ECG. Arm movement is not
handled yet; that needs the BMI270.

**Weak-signal jumps.** With the 8 s quality under 65, an estimate more than
10 bpm from the shown rate is not taken: the shown rate is held as for poor
signal (up to 15 s). In the fitted enclosure an SpO2 check's red LED period
showed 86 bpm falling to 68-69 at quality 58 for 15 s, then back to 85-88.
A change of more than 25% also needs quality 75: a slow rhythm near 0.8 Hz
once won the autocorrelation at quality 60-65 and showed 91 bpm as 50 for 18 s.
Both compare against the last reading even after its hold has run out, for 30 s,
so a rejected rate cannot come back as a fresh first reading; then the band
shows no reading rather than the doubtful one.

**Weak-pulse fallback (the enclosure).** When the 8 s estimate finds no
rhythm, a 16 s spectral estimate is tried before reporting no reading: over
16 s a steady heartbeat gathers into one narrow line of the spectrum while
noise spreads over all of them, so a much weaker pulse can be found. The
signal is decimated again to 25 Hz, Hann-windowed, and the power of each
1/32 Hz bin from 0.81 to 3 Hz (49-180 bpm) taken with a Goertzel filter; a line
counts by its height over the median of the bins 5-14 away (a local floor, since
drift makes the floor slope). A new rate needs a line 20 times its floor for 5
seconds in a row within 6 bpm; within 30 s of a reading, the line within 10 bpm
of it needs 12 times its floor for 3 seconds. The status line then shows
`weak signal, 16 s estimate (q)` with the 8 s quality. On synthetic signals
matched to the enclosure's 8 s quality (about 0.25), with no pulse at all it
reported 0.1% of seconds; it found a 40 ppm pulse 43% of the time (87% once
following a rate) and 30 ppm 10% (43%), where the 8 s estimate managed about
20% and 3%. Synthetic noise is not the enclosure's: check it on a raw recording
(`tools/raw_analyze.py` shows `spec_bpm` and `snr`) before relying on it.

## Raw recordings

To see what the sensor actually picks up (the bare board against the enclosure,
a change to the window or strap, or movement), the band can send every sample
over RTT and `tools/raw_analyze.py` can measure it. It is a test build only.

1. Build and flash a recording build. `APP_SPO2_BENCH_MODE=1` keeps the red LED
   lit most of the time, so red and SpO2 are recorded too; leave it out to
   record heart rate only.

   ```bash
   west build -b nrf52dk/nrf52832 -p always -- -DAPP_RAW_STREAM=1 -DAPP_SPO2_BENCH_MODE=1
   west flash
   ```

   The start-up output shows `RAW STREAM` and `SpO2 BENCH MODE`, then a line
   `R,<number>,<ir>,<red>,<ax>,<ay>,<az>` per sample, 100 a second.
2. Save the RTT output to a file, either with J-Link RTT Viewer (Logging, then
   Start Terminal Logging) or from a terminal:

   ```bash
   JLinkRTTLogger.exe -Device NRF52832_XXAA -If SWD -Speed 4000 -RTTChannel 0 enclosure_still.log
   ```

3. Record each condition for about 2 minutes, one file each, the band on the
   wrist as it will be worn: sitting still, walking, normal arm movement; for
   the enclosure question, the bare board and the enclosure, both still.
4. Analyse each file:

   ```bash
   python tools/raw_analyze.py enclosure_still.log --csv enclosure_still.csv
   ```

   It prints, per 8 s window: the IR level and pulse size (`ir_ppm`, computed as
   the band does), the pulse quality and rate (`quality`: heart rate and SpO2
   need 65), the wrist's movement and its rhythm, and, with red lit, the SpO2
   ratio R and the red/IR correlation. The summary gives the medians, how many
   windows are usable, and how many windows found the movement's rhythm instead
   of the pulse. On the bare board at rest the pulse was 150-280 ppm with
   quality 76-89; in the enclosure on firmware 1.1.0 it was 25-35 ppm with
   quality 15-45.

Build pristine without the two options to go back to the normal firmware, and
check the delivery list above before a unit leaves.

## Tuning

- `APP_POLL_INTERVAL_MS` in `include/app_config.h` is how often the FIFO is
  drained (40 ms, about 4 samples). Keep it well under 320 ms, the time the
  32-sample FIFO takes to fill at 100 Hz.
- The sample rate is fixed at 100 Hz. `src/max30101.c` fails the build if the
  overlay's `acq-mode`, `led-slot`, `smp-sr`, `smp-ave` or `led-pw` change,
  because the heart-rate timing depends on them; update `MAX30101_SAMPLE_RATE_HZ` and `HR_SAMPLE_RATE_HZ`
  together if you change it.
- The IR LED current is the second byte of `led-pa` in the overlay, 0.2 mA per
  LSB. The raw level must stay below the 18-bit limit of 262143.
- Estimator constants (window, quality threshold, tracking range, hold time)
  are at the top of `src/heart_rate.c`.

## First board results

At rest, wrist (IR channel, led-pa 0x60, adc-rge 8192): locked 19 s after start, then 82-87
bpm continuously with quality 76-89 (IR dc ~172000, ac 40-70 counts). Finger:
74-82 bpm once settled, lower quality, one half-rate reading (46 bpm) during
settling that the first-lock threshold now rejects. Sensor sample rate measured
105.3-105.4 Hz. No reference device was recorded, so these show stability, not
accuracy.

A later session with the same settings gave no reading on the wrist in the
10 s measured, and 66-71 bpm on a finger with a jump to 138 (the rule above).
The wrist pulse is small (IR ac 40-70 counts on dc ~172000) and depends on
placement. IR current was then doubled, with no visible gain.

Replaying a 22 s raw wrist recording through the estimator: the previous
filter gave 2 live readings out of 14, the current one 14 out of 14, at 80-86
bpm around a 1.4 Hz (84 bpm) spectral peak. This is one short recording with
no reference device, used to choose the filter, so it is not an accuracy
result. Firmware with this filter has not yet run on the board.

## Hardware caveats

**Enclosure optics: delivery blocker for heart rate and SpO2.** Measured on
1.2.0 (on-chip averaging on), same wearer, wrist still, `Docs/bare_pcb.txt`
against `Docs/With_Enclosure.txt`:

| | Bare PCB | In the enclosure |
| --- | --- | --- |
| IR pulse (AC/DC) | 350-770 ppm | 25-185 ppm, mostly under 125 |
| IR level | 158-172k | 236-247k (94% of the 262k full scale) |
| Red current for the same red level | 41-50 mA | 28 mA |
| Heart-rate quality | 65-93, steady 98-107 bpm | mostly 5-55; short locks, held |
| SpO2 | 93-94% (6 of 6-7 windows good) | 0 of 5 windows in every attempt |
| R where red and IR matched | 0.55-0.70 (blood) | 0.85-1.28 (both moving together) |

More light reaches the photodiode in the enclosure but about six times less of
it has been through blood: LED light reflects off the enclosure (the window or
its inner surfaces) straight into the photodiode, and less couples into the
skin and back. No sensor setting makes that up: the IR range is nearly full,
the LED is near its maximum, and 4x averaging is the most the 411 us pulse
allows, together at most about 1.3x more pulse. Simply accepting weaker windows
would report the reflection and movement (R near 1, about 88% SpO2) as readings.

The firmware now digs deeper instead, without lowering the bar for what counts
as a pulse: heart rate falls back to a 16 s spectral estimate ("Weak-pulse
fallback" under Heart-rate algorithm), and SpO2 accepts pulse-locked windows,
red against IR at the heart rate only ("Pulse-locked windows" under SpO2). On
synthetic signals at the enclosure's level these gave heart rate several times
as often and SpO2 within about 1% from a 40 ppm pulse, but at 25-35 ppm
readings stay sparse and SpO2 reads about 2% low, and these are not yet
checked on the enclosure itself. They make the most of the signal; the
enclosure changes below are still what brings it back to the bare-PCB level.

**IR saturation.** In a later fit (`Docs/enclosure_recording.log`) the reflected
IR reached the ADC's full scale, 262143, and stayed there for minutes: no pulse
could be measured at all, and the heart-rate filter's decaying residue was
shown as 175 and 197 bpm with quality 100. Now a flat window gives no reading
(under 0.5 counts RMS, in both heart-rate estimates), and the main loop keeps IR
between 110k and 235k once a second: above (or clipped) it undoes a finer ADC
range, then lowers the IR LED by an eighth, down to 9.6 mA; below, it raises the
IR LED by an eighth up to its 51 mA maximum, then halves the ADC range from
16384 to 8192 nA (twice the counts for the same light). The status line shows
`IR near full scale, level lowered` and RTT a line per change; heart rate
restarts after each one.

**Too little light (fully fitted enclosure, 1 Dec).** Closed up, the reflection
was gone but so was most of the light: IR 84k at 38 mA, red only 86k at its
51 mA maximum, and the pulse 35-66 ppm overall and 12-32 ppm at the heart rate,
about 4 ADC counts. Heart rate locked only for moments and SpO2 never. The
auto-level now uses the headroom there was: up to 1.3x the IR light and twice
the ADC counts, so the pulse stands further above the sensor's own noise. The
skin-contact threshold (`APP_CONTACT_IR_MIN`, 50k at the devicetree settings)
scales with that gain, so a band taken off is still seen as off. This does not
make the pulse a larger share of the light; if readings stay sparse, the light
path (window thickness and clarity, the gap to the skin) is what limits them.

What the enclosure needs, in order of effect:

1. An opaque barrier between the LED and photodiode apertures through the full
   thickness of the window (two separate openings, or black ink or foam between
   them), so no light can travel inside the window from one to the other.
2. No air gap: the sensor face in contact with the window (or an optically
   clear pad), and the window as thin as practical, flush with or standing
   0.2-0.5 mm proud of the back so it presses on the skin.
3. Matte black inner surfaces around the sensor; nothing glossy near it.
4. A quick check before redesigning: an open hole over the sensor in one
   enclosure. If results come back to the bare-PCB numbers, the window is the
   cause.

A recording build (see "Raw recordings") gives the pulse size of each change
directly; aim for 300 ppm or more on IR at rest, and an IR level well below
the 250k where SpO2 rejects a window as out of range.

**Green LED supply.** The MAX30101 datasheet specifies VLED+ 3.1-5.0 V for the
red and IR LEDs but 4.5-5.5 V for the green LED. This board ties VLED+ to
+3.3 V, so the green LED cannot reach its programmed current: on the first
board green read ~16000 counts on a fingertip and ~6000 on the wrist with no
usable pulse, at the same setting that gives strong red/IR. Wrist products use
green, so the next PCB revision should feed VLED+ (pins 9-10) from a 5 V boost
converter (sized for LED pulses up to 50 mA, with local bulk capacitance).
Until then heart rate comes from IR.

**Sensor VDD: delivery blocker until checked on the unit.**

The MAX30101 has a 1.8 V analog supply (`VDD`, pin 11; 1.7-2.0 V, absolute
maximum 2.2 V) and a separate 3.1-5.0 V LED supply (`VLED+`, pins 9-10). The
KiCad schematic in `PCB/kicad_project` ties pin 11 to `+3.3V` together with pins
9-10, and its only regulator is the AP2112K-3.3: there is no 1.8 V rail. A
sensor run at 3.3 V on VDD is 1.1 V over its absolute maximum. It may work on the
bench and then drift or fail in use, and firmware cannot detect or correct it.

Before a unit ships:

1. Power the band from its battery, sensor fitted.
2. Measure pin 11 of the MAX30101 (or its VDD bypass capacitor) to GND.
3. 1.7-2.0 V: the unit is reworked and fine. Around 3.3 V: rework it first with
   a 1.8 V LDO (for example the AP2112K-1.8 or TLV70018, input from +3.3 V)
   feeding pin 11 only, with a 1 uF bypass capacitor at the pin, and VLED+ left
   on +3.3 V. Then repeat the check. A sensor that has already run at 3.3 V
   should be replaced.
4. Update the schematic and PCB so later units do not need the rework.

The firmware keeps the reminders running if the sensor fails (see Modes), but
heart rate is lost.

## Scope

Implemented: heart rate from IR at 1 Hz with a 16 s fallback for a weak pulse,
SpO2 spot checks (uncalibrated) with pulse-locked windows, IR LED auto-level,
BMI270 step counting with steps today (midnight to midnight, kept in flash),
Daily and Night modes with the LED, button and haptic reminders, app control
of mode, intervals and quiet hours, the flash data log with sync, BLE services
and haptic command, a smoothed battery level, RTT output and a raw recording
build with its analysis script.

Not implemented yet: SpO2 calibration, skin temperature, motion-artifact
handling for heart rate, power management.
