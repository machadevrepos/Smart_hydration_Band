# Umbra Smart Hydration Band: Firmware Design Notes

This document describes how the firmware works and why the main algorithms
are built the way they are. `README.md` covers building, flashing and
configuration; `BLE_INTERFACE.md` specifies the Bluetooth interface.

## 1. Architecture

`main.c` initialises every module, then runs one loop every
`APP_POLL_INTERVAL_MS` (40 ms). Each pass it:

- drains the MAX30101 FIFO and feeds the heart-rate and SpO2 estimators;
- polls the button and runs the reminder schedule (`band_mode.c`);
- reads the step counter once a second and checks the BMI270 every 10 s;
- measures the battery every 10 s;
- updates the BLE values and the flash log;
- feeds the watchdog.

Work that can block runs elsewhere so the loop never misses the 320 ms the
sensor FIFO holds:

| Work | Where |
| --- | --- |
| Motor patterns | system work queue (`haptic.c`) |
| Bluetooth host | system work queue |
| Flash log writes | own low-priority thread (`data_log.c`) |
| Steps-today saves | own low-priority thread (`daily_steps.c`) |

Values written by the app arrive on the Bluetooth thread and are handed to
the main loop under a lock, so all mode and schedule changes happen in one
place.

The reminders, LED, button and BLE do not depend on the sensors. If the
MAX30101 or BMI270 fails at start-up, or stops answering later, the error is
logged and everything else keeps running; heart rate or steps resume when the
sensor recovers. If the MAX30101 resets itself (for example on a supply dip)
and stops producing samples, its configuration is written again.

## 2. Modes and reminders

| Mode | LED | Reminder |
| --- | --- | --- |
| Daily (at power-up) | White | Double tap every 90 min |
| Night | Green | Double tap every 35 min |

A button press or a mode change from the app switches mode, gives one buzz and
restarts the interval. Intervals set by the app (15 to 240 minutes) are kept
in flash; writing 0 restores the default. The band always powers up in Daily
Mode.

**Quiet hours.** Daily Mode reminders due between 23:00 and 07:00 local time
are skipped; the schedule carries on, so the first reminder after the window
comes at its normal time. Night Mode always buzzes. Quiet hours need the time
of day from the app (section 8). The window can be changed or switched off
from the app and is kept in flash.

**Haptic command.** Any phone can connect (no pairing, as specified), so a
command to buzz is accepted at most once every 2 seconds.

## 3. Heart rate

No open-source MAX30101 algorithm is built for the wrist: the common ones
(Maxim RD117, R. Fraczkiewicz's "RF" algorithm, SparkFun's beat detector) are
tuned for a fingertip, and Maxim's wrist algorithm runs closed-source on the
MAX32664 sensor hub. `heart_rate.c` takes the same approach as wrist devices
without the motion compensation.

- **Infrared LED.** Green is usual at the wrist, but the MAX30101 green LED
  needs a 4.5-5.5 V LED supply and this board provides 3.3 V. IR runs
  continuously; red is lit only during SpO2 checks.
- **Sampling.** 100 samples per second, each the on-chip average of four LED
  pulses at 400 Hz, 18-bit, 411 us pulse width.
- **Measured sample rate.** The MAX30101 runs from its own oscillator, which
  can be several percent off 100 Hz. `main.c` counts samples against the nRF
  clock over 10 s and passes the measured rate to the estimator, so readings
  are not scaled by the sensor's clock error.
- **Filtering.** Band-pass 0.9-3 Hz, then decimation to 50 Hz.
- **Estimate.** Every second, the normalized autocorrelation of the last 8 s
  over lags for 40-200 bpm. The autocorrelation peak (0-1) is the signal
  quality; below 0.5 no new reading is made. The output rate does not depend on
  detecting individual beats.
- **Choosing the rate.** The shortest lag with a peak within 90% of the best,
  or the peak closest to the last rate (within 20 bpm). A different rate must
  persist for 5 s before it shows. On a weak signal (quality under 0.65) a
  jump of more than 10 bpm is not taken, and any change of more than 25% needs
  quality 0.75. The result is the median of the last three estimates.
- **Artifacts.** One-second segments louder than twice the window's median are
  zeroed (motion bursts), and a window whose level is still decaying (the band
  settling after placement) is rejected. A flat or clipped window gives no
  reading.
- **Holding.** Through poor signal the last value is held for up to 15 s, then
  "no reading" (0) is reported. The app must show 0 as "no reading".
- **Weak-pulse fallback.** When the 8 s estimate finds no rhythm, a 16 s
  spectral estimate is tried: a steady heartbeat gathers into one narrow line of
  the spectrum over 16 s, so a much weaker pulse can be found. A Goertzel filter
  measures each 1/32 Hz bin from 0.81 to 3 Hz; a line must stand well above its
  local noise floor for several seconds in a row.
- **IR auto-level.** Once a second the IR LED current and ADC range are
  adjusted to keep the IR level between 110k and 235k counts, so the signal
  neither clips nor sinks into the sensor noise. The skin-contact threshold
  scales with the same gain.

The first reading comes about 11 s after the band is put on (1 s contact
debounce, 8 s window, 2 s filter settling).

Accuracy has not been measured against a reference device (chest strap or
ECG), and arm movement is not compensated.

## 4. SpO2

SpO2 is measured in spot checks (`spo2.c`), as wrist devices do, since
continuous SpO2 at the wrist breaks down with movement. It is a wellness
estimate, not a medical measurement.

### 4.1 Schedule

About 2 minutes after power-up, then every 30 minutes while worn, 5 minutes
after a failed attempt, and on request from the app. A scheduled check, once
due, waits for a good moment: skin contact, the wrist still for 8 s (no axis
moving more than 50 mg) and a heart-rate quality of 65 or more. A check
requested by the app starts at once.

### 4.2 Measurement

The red LED is turned on and its current adjusted so the red level sits near
120000 counts. After 2 s of filter settling, 4 s windows are measured until six
are good, or twelve have been measured. For each window:

    R = (sum(red x IR) / sum(IR^2)) x (IR DC / red DC)

on the band-passed signals: the ratio of ratios (red AC/DC) / (IR AC/DC), with
the red AC taken as the part that follows IR, so red noise does not bias R.

A window is rejected for more than 100 mg of movement, a DC level outside
20000-250000, a perfusion index under 20 ppm, a heart-rate quality under 65
(no clear pulse), red and IR correlating under 0.70, or R outside 0.02-1.84.
Two further rules accept windows whose pulse is too weak for the quality
check:

- **Pulse-locked windows:** R is taken from the single DFT bin at the heart
  rate, where red and IR must be coherent and the IR pulse at least 40 ppm.
  Movement and reflected light, which swing red and IR together at other
  frequencies, drop out.
- **Red and IR in step:** red and IR correlate at 0.95 or more, the IR pulse is
  at least 40 ppm, and R is 0.30-0.85, away from the R near 1 that the band
  moving on the skin produces.

With at least four good windows within 30% of their median R, the windows are
pooled into one fit and SpO2 is read from the calibration curve. A result is
reported only at quality 40 or more (share of windows used times the pooled
correlation). A result under 80%, or a pooled R of 1.0 or more, is treated as
an unstable signal and retried rather than reported. The value shown in the
app is the median of the last three good checks within 90 minutes.

The method follows the open-source RF algorithm for the MAX3010x
(R. Fraczkiewicz, MAX30102_by_RF), adapted for the wrist: a lower per-window
correlation threshold, a pulse-quality check from the heart-rate estimator,
and pooling over several windows.

### 4.3 Calibration

The current calibration is **interim and has not been checked against a
reference oximeter**: SpO2 = 102.8 - 15 R (`APP_SPO2_CAL_*` in
`include/app_config.h`).

| R | 0.25 | 0.32 | 0.43 | 0.52 | 0.70 | 1.0 |
| --- | --- | --- | --- | --- | --- | --- |
| SpO2 | 99% | 98% | 96% | 95% | 92% | rejected |

It maps the R range this band reads at rest on healthy wearers onto the normal
95-98%. Its slope is flatter than a true calibration, so a real fall in oxygen
shows as a smaller fall. The published Maxim curves read 100% at rest on this
band. The enclosure changes the optics and therefore R, so calibration must be
done with the band in its final enclosure.

To calibrate:

1. Correct the MAX30101 supply (section 9) first; data taken with the sensor
   out of specification would have to be redone.
2. Wear the band and a reference fingertip oximeter on the same arm, seated
   and still.
3. Request a measurement from the app and note the R printed on RTT
   (`SpO2 summary: ... R 0.xxx`) and the oximeter reading.
4. Collect 20 or more pairs over several people and sessions.
5. Fit SpO2 = A R^2 + B R + C (or a line, A = 0) by least squares and set
   `APP_SPO2_CAL_A`, `_B` and `_C`.

A quick one-point check: if the band reads consistently higher or lower than
the oximeter over 3-4 readings, adjust `C` by the average difference.

## 5. Steps

`step_counter.c` uses the step counter built into the BMI270: it loads Bosch's
configuration file, enables the counter and reads the count once a second.
It drives the chip over I2C directly (`CONFIG_BMI270=n`) because Zephyr's
driver loads the configuration in 256-byte writes the nRF52832's I2C cannot
send, and has no step-counter API. The configuration file is taken from the
Zephyr tree (`drivers/sensor/bosch/bmi270`).

A supply dip can reset the BMI270 and clear its count. Every 10 s the firmware
checks that the chip still has its configuration and, if not, restarts it and
carries the count on from the running total, so the app never sees steps go
backwards.

**Steps today** (`daily_steps.c`) counts from local midnight to midnight. It is
kept in flash, saved at most once a minute when it changed, at midnight and
before a low-battery switch-off. Midnight needs the time from the app; until
the app sets it after a power-on, the count carries on from the saved value.

## 6. Battery

The battery voltage is read every 10 s through the R10/R11 divider on P0.28,
but never while the motor runs or in the 2 s after, because the motor current
pulls the voltage down. The percentage comes from a typical LiPo curve (100%
from 4.15 V, 0% at 3.3 V) and behaves like a phone's: readings are filtered
(median of five, then a one-minute average), and the shown value moves 1% at a
time, down at most once a minute. It rises only while charging, which is
recognised from the voltage staying well above the shown value for two minutes
(the charger status pin is not connected).

**Low battery.** After one minute below 3.3 V the band switches itself off:
motor and LED off, sensors shut down, then nRF52 system off. A button press
starts it again after charging. Readings below 2.5 V are treated as a
measurement fault and ignored. The status LED controller still draws about
1 mA in this state, so use the power switch for storage and shipping.

The battery reading has not been calibrated; compare the RTT millivolts with a
multimeter.

## 7. Data log

Steps, heart rate and SpO2 are logged to flash continuously (`data_log.c`),
whether or not an app is connected. One 20-byte record covers 5 minutes in
Daily Mode and 1 minute in Night Mode (a mode change closes the period early):
start time, steps, mean and peak heart rate, mode, and any SpO2 reading. The
ring holds 1024 records, about 3.5 days of Daily use, then overwrites the
oldest. Records carry a sequence number that only increases; on each
connection the app asks for everything after the last record it has. The
period in progress is saved before a low-battery switch-off. Writes run on
their own thread, since an NVS sector erase can take longer than the sensor
FIFO lasts.

Settings and the log share a 48 KB NVS partition. Changing the flash layout
moves it, so a version that changes the layout must be programmed with a full
chip erase.

## 8. Time of day

The band has no battery-backed clock. The app writes UTC time and the local
offset on every connection; the clock then runs from the nRF52's internal RC
oscillator, accurate to about 45 s a day. Until the app sets the time after a
power-on there are no quiet hours, and log records are stamped with the time
since boot, converted to real time once the time is known.

## 9. Reliability

- **Watchdog.** The nRF52832 hardware watchdog resets the band if it is not fed
  for 10 s. The main loop feeds it only while the system work queue has also
  checked in within 5 s, so a hang in either ends in a reset. It pauses while a
  debugger halts the CPU.
- **State kept through a reset.** A reset that keeps RAM (watchdog, fault,
  software reset) resumes the same mode on the same reminder schedule, with the
  time of day, step count and battery percentage. Each kept value is stored
  with its bitwise inverse so it can be told from random RAM after power-on.
  Power-on and brown-out start fresh in Daily Mode.
- **Reset reason.** Printed on RTT at every start, for example
  `last reset: watchdog`.
- **Advertising recovery.** If advertising cannot restart after a disconnection,
  it is retried every 5 s.

## 10. Hardware notes

- **MAX30101 analog supply.** The sensor's VDD (pin 11) is specified at
  1.7-2.0 V, absolute maximum 2.2 V. On this board it is connected to 3.3 V.
  The next board revision should add a 1.8 V regulator for that pin.
- **Green LED.** Needs 4.5-5.5 V on VLED+; the board supplies 3.3 V, so the
  firmware uses infrared for heart rate.
- **Enclosure optics.** Light reflecting inside the sensor window into the
  photodiode reduces the pulse signal considerably. An opaque barrier between
  the LED and photodiode openings, no air gap between the sensor and the
  window, and matte black surfaces around the sensor are recommended.
- **BMI270 CSB.** Has no pull-up on the board; the firmware drives P0.23 high
  at start-up to select I2C.
- **Status LED.** The WS2812 is rated from 3.5 V and runs from 3.3 V. It is
  driven through SPIM2 (MOSI on P0.25; SCK on P0.22, not connected, as the
  SPIM needs a clock pin).
