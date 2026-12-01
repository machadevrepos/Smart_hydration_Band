#include <zephyr/kernel.h>
#include <zephyr/logging/log.h>
#include <zephyr/sys/poweroff.h>
#include <zephyr/sys/printk.h>

#include "app_config.h"
#include "band_mode.h"
#include "battery.h"
#include "ble_service.h"
#include "button.h"
#include "daily_steps.h"
#include "data_log.h"
#include "haptic.h"
#include "heart_rate.h"
#include "max30101.h"
#include "spo2.h"
#include "status_led.h"
#include "step_counter.h"
#include "storage.h"
#include "wall_clock.h"
#include "watchdog.h"

LOG_MODULE_REGISTER(main, LOG_LEVEL_INF);

BUILD_ASSERT(HR_SAMPLE_RATE_HZ == MAX30101_SAMPLE_RATE_HZ,
	     "Heart-rate timing must match the sensor sample rate");

/*
 * The MAX30101 sample clock is its own oscillator and can be several percent
 * off 100 Hz (about +5% on the first board), which would scale every bpm by
 * the same error. Count samples against the nRF clock (calibrated LF clock)
 * and pass the measured rate to the estimator.
 */
#define RATE_PERIOD_MS 10000
#define RATE_MIN_HZ 80.0f
#define RATE_MAX_HZ 120.0f

/* Set once, in prj.conf, and also reported over BLE by the Device Information Service. */
#define FIRMWARE_VERSION CONFIG_BT_DIS_FW_REV_STR

/* Heart-rate status is printed once a second. */
#define STATUS_PERIOD_MS 1000
#define BATTERY_PERIOD_MS 10000
/*
 * A battery reading put off because the motor ran is tried again this soon,
 * but taken anyway once put off this long, so a band buzzed nonstop still gets
 * its low-battery check.
 */
#define BATTERY_RETRY_MS     500
#define BATTERY_DEFER_MAX_MS 60000
/* While off the skin, repeat the status only this often. */
#define NO_CONTACT_REPEAT_MS 10000
/* How often the BMI270 is checked for a reset that lost its setup. */
#define STEP_CHECK_PERIOD_MS 10000

/* Quality thresholds for the status wording (the estimator rejects below 50). */
#define QUALITY_GOOD 80
#define QUALITY_FAIR 65

/*
 * Skin contact from the raw IR level: ~160000-195000 on wrist and finger,
 * ~1500-3000 off the skin (see APP_CONTACT_IR_MIN). Contact must hold for 1 s before
 * measuring (lets the placement transient pass); 0.1 s below the threshold
 * ends it. Either change restarts the estimator, because the step in the
 * signal would otherwise sit in its 8 s window and can look periodic.
 */
/*
 * No sample for this long while reads succeed means the MAX30101 stopped
 * sampling (it makes one every 10 ms), so its settings are written back.
 */
#define SENSOR_STALL_MS 1000

#define CONTACT_ON_SAMPLES 100
#define CONTACT_OFF_SAMPLES 10

/* IR LED auto-level, see ir_level_check(). */
#define IR_LEVEL_HIGH 235000
#define IR_LEVEL_LOW  110000
#define IR_CLIPPED    (MAX30101_FULL_SCALE - 100)
#define IR_PA_MIN     0x30 /* 9.6 mA */
#define IR_PA_MAX     0xFF /* 51 mA, the most the LED takes */
/* The finest ADC range the auto-level uses (the devicetree range is 16384 nA). */
#define IR_RANGE_MIN  8192
#define IR_CHECK_MS   1000
/* The status line says the IR LED was lowered for this long after it was. */
#define IR_SHOW_MS    3000

struct contact {
	bool on;
	int count;
};

/*
 * Returns true when the contact state changes. ir_min is APP_CONTACT_IR_MIN
 * scaled by the IR auto-level's gain (update_contact_threshold()).
 */
static bool contact_update(struct contact *c, int32_t ir, int32_t ir_min)
{
	bool above = ir >= ir_min;

	if (above == c->on) {
		c->count = 0;
		return false;
	}

	if (++c->count < (above ? CONTACT_ON_SAMPLES : CONTACT_OFF_SAMPLES)) {
		return false;
	}

	c->on = above;
	c->count = 0;
	return true;
}

/* What the status line shows, refreshed from the estimator once a second. */
struct hr_status {
	/* False if the MAX30101 did not start: no heart rate, the rest runs. */
	bool sensor_ok;
	/* Consecutive failed FIFO reads; heart rate is paused while non-zero. */
	uint32_t read_errors;
	/* When the FIFO last gave a sample, to notice a sensor that stopped. */
	int64_t last_sample_ms;
	bool stall_reported;
	int64_t contact_since_ms;
	bool have_estimate;
	struct hr_estimate hr;
	int64_t last_no_contact_ms;
	bool steps_ok;
	/* Steps since power-up (the step counter's total), for the data log's periods. */
	uint32_t steps;
	/* Steps today, local midnight to midnight: what the app is sent and the status line shows. */
	uint32_t steps_today;
	uint32_t printed_steps;
	bool battery_ok;
	bool have_battery;
	/* Consecutive readings below APP_BATTERY_OFF_MV. */
	int low_battery_readings;
	/* The gauge's percentage, the one shown in the app. */
	uint8_t battery_percent;
	/* When the due reading was first put off for the motor, 0 if it is not. */
	int64_t battery_deferred_ms;
	/* IR LED auto-level (see IR_LEVEL_HIGH): current setting and this second's samples. */
	uint8_t ir_pa;
	uint8_t ir_pa_default;
	uint16_t ir_range;
	uint16_t ir_range_default;
	/* The skin-contact threshold at the current IR gain. */
	int32_t contact_ir_min;
	int64_t ir_sum;
	int ir_count;
	bool ir_clipped;
	int64_t ir_check_ms;
	/* When the IR LED was last lowered for a clipped or near-full signal, 0 if never. */
	int64_t ir_lowered_ms;
};

/*
 * Static: logging is deferred, so these must outlive the printk() call. Only
 * main() writes them.
 */
static char rate_text[12];
static char steps_text[12];
static char status_text[48];

static const char *quality_word(int quality)
{
	if (quality >= QUALITY_GOOD) {
		return "good";
	}
	if (quality >= QUALITY_FAIR) {
		return "fair";
	}
	return "weak";
}

static const char *mode_led_name(enum band_mode mode)
{
	return mode == BAND_MODE_NIGHT ? "green" : "white";
}

static void handle_button_press(uint32_t press)
{
	unsigned int secs = (unsigned int)(k_uptime_get() / 1000);
	int led_ret = band_mode_toggle();
	enum band_mode mode = band_mode_get();
	uint32_t interval = band_mode_interval_s();

	printk("  %02u:%02u   button press %u: %s Mode, LED %s%s, buzz, next reminder in %u:%02u\n",
	       secs / 60, secs % 60, press, band_mode_name(mode), mode_led_name(mode),
	       led_ret == 0 ? "" : " FAILED", interval / 60, interval % 60);
}

/* One line per thing band_mode_process() did. */
static void print_mode_events(uint32_t events)
{
	unsigned int secs = (unsigned int)(k_uptime_get() / 1000);
	enum band_mode mode = band_mode_get();
	uint32_t next_s = band_mode_next_reminder_s();

	if (events & BAND_EVENT_MODE_FROM_APP) {
		printk("  %02u:%02u   app: %s Mode, LED %s, buzz\n", secs / 60, secs % 60,
		       band_mode_name(mode), mode_led_name(mode));
	}
	if (events & BAND_EVENT_INTERVALS) {
		struct band_intervals iv;

		band_mode_get_intervals(&iv);
		printk("  %02u:%02u   app: intervals Daily %u min, Night %u min%s\n", secs / 60,
		       secs % 60, iv.daily_min, iv.night_min,
		       (events & BAND_EVENT_SAVE_FAILED) ? ", NOT SAVED to flash" : ", saved");
	}
	if (events & BAND_EVENT_QUIET_HOURS) {
		struct band_quiet_hours q;

		band_mode_get_quiet_hours(&q);
		printk("  %02u:%02u   app: quiet hours %02u:%02u-%02u:%02u%s%s\n", secs / 60,
		       secs % 60, q.start_min / 60, q.start_min % 60, q.end_min / 60,
		       q.end_min % 60, q.start_min == q.end_min ? " (off)" : "",
		       (events & BAND_EVENT_SAVE_FAILED) ? ", NOT SAVED to flash" : ", saved");
	}
	if (events & BAND_EVENT_REMINDER) {
		printk("  %02u:%02u   reminder: double tap (%s Mode)\n", secs / 60, secs % 60,
		       band_mode_name(mode));
	}
	if (events & BAND_EVENT_QUIET_SKIPPED) {
		printk("  %02u:%02u   reminder skipped: quiet hours (Daily Mode)\n", secs / 60,
		       secs % 60);
	}

	printk("  %02u:%02u   next reminder in %u:%02u\n", secs / 60, secs % 60, next_s / 60,
	       next_s % 60);
}

/*
 * Switch the band off on a flat battery, with everything that would keep
 * drawing current quiet first. A button press wakes it (a fresh start in Daily
 * Mode); if the battery is still flat it switches off again a minute later.
 * Does not return.
 */
static void power_off_low_battery(int32_t millivolts)
{
	unsigned int secs = (unsigned int)(k_uptime_get() / 1000);

	printk("  %02u:%02u   battery %d mV: switching off, charge it then press the button\n",
	       secs / 60, secs % 60, millivolts);

	/* Keep the steps and heart rate of the period in progress, and the steps today. */
	data_log_flush();
	daily_steps_flush();

	haptic_stop();
	(void)status_led_set(STATUS_LED_OFF);
	(void)max30101_shutdown();
	(void)step_counter_shutdown();
	if (button_enable_wake() < 0) {
		printk("  button wake unavailable: use the power switch to restart\n");
	}

	sys_poweroff();
}

static void check_low_battery(struct hr_status *st, int32_t millivolts)
{
	if (millivolts < APP_BATTERY_VALID_MV) {
		/* Not a battery that could still run the band: a measurement fault. */
		st->low_battery_readings = 0;
		return;
	}

	if (millivolts >= APP_BATTERY_OFF_MV) {
		st->low_battery_readings = 0;
		return;
	}

	if (++st->low_battery_readings >= APP_BATTERY_OFF_READINGS) {
		power_off_low_battery(millivolts);
	}
}

/*
 * The first shown percentage would come from one reading, and one bad reading
 * then shows for minutes, since the gauge moves 1% at a time: after a reset in
 * Docs/enclosure_recording.log the first was 3277 mV (0%) against about 4.0 V
 * from then on. So the first is the median of BATTERY_FIRST_READS readings,
 * BATTERY_FIRST_GAP_MS apart (80 ms, well inside the sensor FIFO's 320 ms).
 */
#define BATTERY_FIRST_READS  5
#define BATTERY_FIRST_GAP_MS 20

static int32_t first_battery_mv(int32_t first)
{
	int32_t mv[BATTERY_FIRST_READS];
	int n = 0;

	mv[n++] = first;
	for (int i = 1; i < BATTERY_FIRST_READS; i++) {
		uint8_t percent;
		int32_t reading;

		k_msleep(BATTERY_FIRST_GAP_MS);
		if (battery_read(&percent, &reading) == 0) {
			mv[n++] = reading;
		}
	}

	for (int i = 1; i < n; i++) {
		int32_t x = mv[i];
		int j = i;

		while (j > 0 && mv[j - 1] > x) {
			mv[j] = mv[j - 1];
			j--;
		}
		mv[j] = x;
	}

	return mv[n / 2];
}

/*
 * Measure the battery and update the shown percentage. The motor's current pulls
 * the voltage down by several percent while it runs, so a reading waits until
 * it has been off for APP_BATTERY_MOTOR_SETTLE_MS.
 *
 * Returns false if the reading was put off for the motor: try again soon.
 */
static bool update_battery(struct hr_status *st)
{
	int64_t now = k_uptime_get();
	unsigned int secs = (unsigned int)(now / 1000);
	uint8_t curve_percent;
	uint8_t shown;
	int32_t millivolts;
	int ret;

	if (!st->battery_ok) {
		return true;
	}

	bool motor_busy = !haptic_idle_for(APP_BATTERY_MOTOR_SETTLE_MS);

	if (motor_busy) {
		if (st->battery_deferred_ms == 0) {
			st->battery_deferred_ms = now;
		}
		if (now - st->battery_deferred_ms < BATTERY_DEFER_MAX_MS) {
			return false;
		}
	}
	st->battery_deferred_ms = 0;

	ret = battery_read(&curve_percent, &millivolts);
	if (ret < 0) {
		printk("  %02u:%02u   battery read FAILED (%d)\n", secs / 60, secs % 60, ret);
		return true;
	}

	if (motor_busy) {
		/*
		 * Taken anyway with the motor in use: good enough to catch a flat
		 * battery, but too low for the gauge, which would never come back up.
		 */
		printk("  %02u:%02u   battery %d mV with the motor in use, not shown\n", secs / 60,
		       secs % 60, millivolts);
		check_low_battery(st, millivolts);
		return true;
	}

	if (!battery_gauge_known()) {
		millivolts = first_battery_mv(millivolts);
	}

	shown = battery_gauge_update(millivolts);
	/* Shown, then this reading (and its own percentage), then the filtered voltage. */
	printk("  %02u:%02u   battery %u%% (%d mV = %u%%, filtered %d mV%s)\n", secs / 60,
	       secs % 60, shown, millivolts, curve_percent, battery_gauge_filtered_mv(),
	       battery_gauge_charging() ? ", charging" : "");

	st->have_battery = true;
	st->battery_percent = shown;

	check_low_battery(st, millivolts);
	return true;
}

/*
 * Send the reading the status line just showed, and add it to the flash log.
 * A reading needs skin contact.
 */
static void publish_telemetry(const struct contact *contact, const struct hr_status *st)
{
	struct spo2_result res;
	uint8_t spo2 = 0;

	/*
	 * A spot check stays current through one missed check (a failed attempt,
	 * movement or a weak signal) plus a margin, and only while the band is worn:
	 * off the wrist, SpO2 goes to 0 with the heart
	 * rate, so the app never shows a live SpO2 on a band lying on the table. Put
	 * back on, a reading that is still current shows again.
	 */
	spo2_get_result(&res);
	if (contact->on && res.uptime_ms != 0 &&
	    k_uptime_get() - res.uptime_ms <= (int64_t)(2 * APP_SPO2_INTERVAL_S + 5 * 60) * 1000) {
		spo2 = res.percent;
	}

	data_log_add_second(contact->on && st->have_estimate ? st->hr.bpm : 0, st->steps_ok,
			    st->steps, band_mode_get() == BAND_MODE_NIGHT);

	struct ble_telemetry telemetry = {
		.heart_rate = contact->on && st->have_estimate ? st->hr.bpm : 0,
		.steps_valid = st->steps_ok,
		.steps = st->steps_today,
		.night_mode = band_mode_get() == BAND_MODE_NIGHT,
		.battery_valid = st->have_battery,
		.battery_percent = st->battery_percent,
		.spo2 = spo2,
	};

	ble_service_publish(&telemetry);
}

static void print_header(void)
{
	printk("\n"
	       "Smart Hydration Band, firmware " FIRMWARE_VERSION "\n"
	       /* Shows at a glance whether the board runs the build just made. */
	       "built " __DATE__ " " __TIME__ ", SpO2 method: RF + pulse check\n"
	       "\n"
	       "  time    heart rate    steps   status\n"
	       "  -----   ----------   ------   ----------------------------\n");
}

/* Heart-rate columns for the current state. */
static void format_rate(const struct contact *contact, const struct hr_status *st, int64_t now)
{
	const struct hr_estimate *hr = &st->hr;

	snprintk(rate_text, sizeof(rate_text), "--");

	if (!st->sensor_ok) {
		snprintk(status_text, sizeof(status_text), "heart-rate sensor unavailable");
	} else if (st->read_errors != 0) {
		snprintk(status_text, sizeof(status_text), "heart-rate sensor not responding");
	} else if (st->ir_lowered_ms != 0 && now - st->ir_lowered_ms < IR_SHOW_MS) {
		snprintk(status_text, sizeof(status_text), "IR near full scale, level lowered");
	} else if (!contact->on) {
		snprintk(status_text, sizeof(status_text), "no skin contact");
	} else if (!st->have_estimate) {
		int waited = (int)((now - st->contact_since_ms) / 1000);
		int left = HR_FIRST_ESTIMATE_S - waited;

		snprintk(status_text, sizeof(status_text), "measuring, ready in %d s",
			 left > 1 ? left : 1);
	} else if (hr->bpm == 0 && hr->settling) {
		snprintk(status_text, sizeof(status_text), "settling, keep still (%d)",
			 hr->quality);
	} else if (hr->bpm == 0) {
		snprintk(status_text, sizeof(status_text), "no clear pulse, keep still (%d)",
			 hr->quality);
	} else {
		snprintk(rate_text, sizeof(rate_text), "%3d bpm", hr->bpm);
		if (hr->held) {
			snprintk(status_text, sizeof(status_text),
				 "signal unsure (%d), holding last value", hr->quality);
		} else if (hr->spectral) {
			snprintk(status_text, sizeof(status_text), "weak signal, 16 s estimate (%d)",
				 hr->quality);
		} else {
			snprintk(status_text, sizeof(status_text), "signal %s (%d)",
				 quality_word(hr->quality), hr->quality);
		}
	}
}

/* One line: "  mm:ss   <rate>   <steps>   <status>". */
static void print_status(const struct contact *contact, struct hr_status *st)
{
	int64_t now = k_uptime_get();
	unsigned int secs = (unsigned int)(now / 1000);
	unsigned int min = secs / 60;
	unsigned int sec = secs % 60;

	if (st->steps_ok) {
		uint32_t steps;

		if (step_counter_read(&steps) == 0) {
			st->steps = steps;
		} else {
			LOG_WRN("BMI270 step read failed");
		}
		/* Every second, read or not: it also notices midnight. */
		st->steps_today = daily_steps_update(st->steps);
	}

	if (!contact->on) {
		/*
		 * Off the skin, report once on removal, then only when the step
		 * count changes or every NO_CONTACT_REPEAT_MS.
		 */
		if (st->last_no_contact_ms != 0 && st->steps == st->printed_steps &&
		    now - st->last_no_contact_ms < NO_CONTACT_REPEAT_MS) {
			return;
		}
		st->last_no_contact_ms = now;
	} else {
		st->last_no_contact_ms = 0;
	}

	format_rate(contact, st, now);
	if (st->steps_ok) {
		snprintk(steps_text, sizeof(steps_text), "%u", st->steps_today);
	} else {
		snprintk(steps_text, sizeof(steps_text), "--");
	}
	st->printed_steps = st->steps;

	printk("  %02u:%02u   %-10s   %6s   %s\n", min, sec, rate_text, steps_text, status_text);
}

struct rate_meter {
	int64_t start_ms;
	uint32_t samples;
	float hz;
};

static void rate_meter_restart(struct rate_meter *m)
{
	m->start_ms = k_uptime_get();
	m->samples = 0;
}

static void rate_meter_update(struct rate_meter *m, int count)
{
	int64_t elapsed = k_uptime_get() - m->start_ms;

	m->samples += count;
	if (elapsed < RATE_PERIOD_MS) {
		return;
	}

	float hz = (float)m->samples * 1000.0f / (float)elapsed;

	if (hz > RATE_MIN_HZ && hz < RATE_MAX_HZ) {
		/* Smooth so one late poll does not move the rate. */
		m->hz = m->hz == 0.0f ? hz : 0.7f * m->hz + 0.3f * hz;
		heart_rate_set_sample_rate(m->hz);
	} else {
		LOG_WRN("Implausible MAX30101 sample rate %d Hz", (int)hz);
	}

	rate_meter_restart(m);
}

/*
 * IR LED auto-level. In the enclosure, LED light reflected by the enclosure
 * pushed IR to the ADC's full scale (262143) and kept it there, leaving no
 * pulse at all (Docs/enclosure_recording.log; 236-247k in an earlier fit). Once
 * a second, on the skin: if any IR sample was clipped, or the mean is above
 * IR_LEVEL_HIGH, a finer ADC range is undone first, then the IR current drops by
 * an eighth, down to IR_PA_MIN. Below IR_LEVEL_LOW the current rises by an
 * eighth up to IR_PA_MAX, then the ADC range halves to IR_RANGE_MIN (twice the
 * counts for the same light). The fully fitted enclosure gave only 84k at the
 * devicetree 38 mA with a 4-count pulse (RTT log of 1 Dec, fitted), so a weak
 * signal gets all the light and ADC resolution there is; 2 x IR_LEVEL_LOW is
 * under IR_LEVEL_HIGH, so a range step cannot flip straight back. The skin-
 * contact threshold scales with the gain (update_contact_threshold()). More
 * light raises the pulse with it, so its share of the level is kept, but the
 * pulse stands further above the sensor's own noise. Each change restarts heart rate and ends an SpO2
 * measurement in progress, like any break in the signal; with the wide band
 * between the two limits that happens only while finding the level.
 * The limits are with the other timings at the top of this file.
 */

/*
 * Skin contact is judged on the raw IR level, which scales with the LED current
 * and the ADC range. The threshold follows them, so a band taken off after the
 * level was raised for a weak signal is still seen as off the wrist.
 */
static void update_contact_threshold(struct hr_status *st)
{
	float gain = (float)st->ir_pa / (float)st->ir_pa_default *
		     (float)st->ir_range_default / (float)st->ir_range;

	st->contact_ir_min = (int32_t)((float)APP_CONTACT_IR_MIN * gain);
}

/* Once a second: change the IR LED current and ADC range to keep IR in its band. */
static void ir_level_check(struct hr_status *st, struct contact *contact)
{
	int64_t now = k_uptime_get();

	if (now - st->ir_check_ms < IR_CHECK_MS || st->ir_count == 0) {
		return;
	}

	int32_t mean = (int32_t)(st->ir_sum / st->ir_count);
	bool clipped = st->ir_clipped;
	uint8_t pa = st->ir_pa;

	st->ir_check_ms = now;
	st->ir_sum = 0;
	st->ir_count = 0;
	st->ir_clipped = false;

	if (!contact->on && !clipped) {
		return;
	}

	uint16_t range = st->ir_range;

	if (clipped || mean > IR_LEVEL_HIGH) {
		/* Too much light: undo a finer range first, then lower the current. */
		if (range < st->ir_range_default) {
			range = (uint16_t)(range * 2);
		} else {
			pa = (uint8_t)MAX(pa - pa / 8, IR_PA_MIN);
		}
	} else if (mean < IR_LEVEL_LOW) {
		/* Too little: raise the current to its maximum, then use a finer range. */
		if (pa < IR_PA_MAX) {
			pa = (uint8_t)MIN(pa + pa / 8 + 1, IR_PA_MAX);
		} else if (range > IR_RANGE_MIN) {
			range = (uint16_t)(range / 2);
		}
	}

	if (pa == st->ir_pa && range == st->ir_range) {
		return;
	}

	int ret = pa != st->ir_pa ? max30101_set_ir_current(pa) : 0;

	if (ret == 0 && range != st->ir_range) {
		ret = max30101_set_adc_range(range);
	}

	unsigned int secs = (unsigned int)(now / 1000);

	if (ret < 0) {
		LOG_WRN("IR level not changed (%d)", ret);
		return;
	}

	printk("  %02u:%02u   IR LED %u.%u mA, ADC range %u nA (IR level %d%s), heart rate "
	       "restarts\n",
	       secs / 60, secs % 60, pa / 5, (pa * 2) % 10, range, (int)mean,
	       clipped ? ", clipped" : "");
	if (pa < st->ir_pa || range > st->ir_range) {
		st->ir_lowered_ms = now;
	}
	st->ir_pa = pa;
	st->ir_range = range;
	update_contact_threshold(st);

	/* A step in the light level: the estimators start again, as after any gap. */
	heart_rate_init();
	st->have_estimate = false;
	st->contact_since_ms = now;
	spo2_signal_changed();
}

#if APP_RAW_STREAM
#warning "APP_RAW_STREAM is on (include/app_config.h): a recording build, not for delivery"

/* Running sample number, so samples RTT dropped show as a jump. */
static uint32_t raw_sample_number;

/* A break in the sample stream: the next samples are not evenly spaced with these. */
static void raw_gap(void)
{
	printk("R,GAP\n");
}

/*
 * One line per sample: R,<number>,<ir>,<red>,<ax>,<ay>,<az>. The acceleration
 * is read once per FIFO drain (every APP_POLL_INTERVAL_MS) and repeated on that
 * drain's samples; its fields are empty if the BMI270 is not working.
 */
static void raw_samples(const struct max30101_sample *samples, int count,
			const struct hr_status *st)
{
	int16_t accel[3];
	bool accel_ok = st->steps_ok && step_counter_read_accel(accel) == 0;

	for (int i = 0; i < count; i++) {
		if (accel_ok) {
			printk("R,%u,%d,%d,%d,%d,%d\n", (unsigned int)raw_sample_number,
			       (int)samples[i].ir, (int)samples[i].red, accel[0], accel[1],
			       accel[2]);
		} else {
			printk("R,%u,%d,%d,,,\n", (unsigned int)raw_sample_number,
			       (int)samples[i].ir, (int)samples[i].red);
		}
		raw_sample_number++;
	}
}
#else
static inline void raw_gap(void)
{
}

static inline void raw_samples(const struct max30101_sample *samples, int count,
			       const struct hr_status *st)
{
	ARG_UNUSED(samples);
	ARG_UNUSED(count);
	ARG_UNUSED(st);
}
#endif

/*
 * Drain the MAX30101 FIFO and feed the estimator. A failed read only pauses
 * heart rate: it must never keep the main loop from the button and reminders.
 */
static void poll_heart_rate(struct max30101_sample *samples, int max, struct rate_meter *rate,
			    struct contact *contact, struct hr_status *st)
{
	bool lost = false;
	int count = max30101_read_fifo(samples, max, &lost);

	if (count < 0) {
		/* Logged once per failure run, since the loop retries every poll. */
		if (st->read_errors == 0) {
			LOG_WRN("MAX30101 read failed (%d), heart rate paused", count);
		}
		st->read_errors++;
		spo2_sensor_gap();
		raw_gap();

		/*
		 * No samples, so no reading: drop it rather than send a stale one.
		 * Contact must be found again, which also restarts the estimator.
		 */
		contact->on = false;
		contact->count = 0;
		st->have_estimate = false;
		return;
	}

	if (st->read_errors != 0) {
		LOG_INF("MAX30101 reads recovered after %u failures", st->read_errors);
		st->read_errors = 0;
		st->last_sample_ms = k_uptime_get();
		rate_meter_restart(rate);
		raw_gap();
		/* Samples from before the gap are not evenly spaced with the rest. */
		return;
	}

	if (count > 0) {
		st->last_sample_ms = k_uptime_get();
		st->stall_reported = false;
	} else if (k_uptime_get() - st->last_sample_ms > SENSOR_STALL_MS) {
		/*
		 * Answering but not sampling: the sensor reset itself (a supply dip
		 * clears its settings). Write them back, retrying each period.
		 */
		int ret = max30101_restore();

		if (!st->stall_reported) {
			st->stall_reported = true;
			LOG_WRN("MAX30101 stopped sampling, settings restored (%d)", ret);
		}
		spo2_sensor_gap();
		raw_gap();
		/* The restore wrote back the devicetree IR current and ADC range. */
		st->ir_pa = st->ir_pa_default;
		st->ir_range = st->ir_range_default;
		update_contact_threshold(st);
		st->last_sample_ms = k_uptime_get();
		contact->on = false;
		contact->count = 0;
		st->have_estimate = false;
		rate_meter_restart(rate);
		return;
	}

	/* The estimator assumes evenly spaced samples, so a gap invalidates it. */
	if (lost) {
		LOG_WRN("MAX30101 FIFO overflow, samples lost");
		spo2_sensor_gap();
		raw_gap();
		heart_rate_init();
		st->have_estimate = false;
		st->contact_since_ms = k_uptime_get();
		rate_meter_restart(rate);
	} else {
		rate_meter_update(rate, count);
	}

	raw_samples(samples, count, st);

	for (int i = 0; i < count; i++) {
		struct hr_estimate hr;

		if (contact_update(contact, samples[i].ir, st->contact_ir_min)) {
			heart_rate_init();
			st->have_estimate = false;
			st->contact_since_ms = k_uptime_get();
		}

		if (contact->on && heart_rate_process(samples[i].ir, &hr)) {
			st->hr = hr;
			st->have_estimate = true;
		}

		if (spo2_measuring()) {
			spo2_add_sample(&samples[i]);
		}

		st->ir_sum += samples[i].ir;
		st->ir_count++;
		if (samples[i].ir >= IR_CLIPPED) {
			st->ir_clipped = true;
		}
	}

	ir_level_check(st, contact);
}

/*
 * Run the SpO2 schedule for this loop pass and print what happened. The
 * acceleration is read only while SpO2 wants it: during a measurement, and while
 * a due check waits for a still wrist.
 */
static void run_spo2(const struct contact *contact, const struct hr_status *st, float sample_hz)
{
	bool reading = st->have_estimate && st->hr.bpm > 0;
	struct spo2_inputs in = {
		.contact = st->sensor_ok && st->read_errors == 0 && contact->on,
		.pulse_quality = (st->have_estimate && !st->hr.settling) ? st->hr.quality : 0,
		/* A held value is still the rate of moments ago, close enough to lock onto. */
		.pulse_bpm = reading ? st->hr.bpm : 0,
		.pulse_spectral = reading && st->hr.spectral && !st->hr.held,
		.sample_hz = sample_hz > 0.0f ? sample_hz : (float)MAX30101_SAMPLE_RATE_HZ,
	};
	unsigned int secs = (unsigned int)(k_uptime_get() / 1000);
	struct spo2_result res;
	uint32_t events;

	if (spo2_wants_accel() && st->steps_ok) {
		in.accel_ok = step_counter_read_accel(in.accel) == 0;
	}

	events = spo2_process(&in);
	if (events == 0) {
		return;
	}

	spo2_get_result(&res);
	if (events & SPO2_EVENT_STARTED) {
		printk("  %02u:%02u   SpO2: starting\n", secs / 60, secs % 60);
	}
	if (events & SPO2_EVENT_DONE) {
		if (res.status == SPO2_STATUS_OK) {
			data_log_note_spo2(res.percent, res.quality);
			printk("  %02u:%02u   SpO2 %u%% (quality %u, R %u.%03u)\n", secs / 60,
			       secs % 60, res.percent, res.quality, res.ratio_milli / 1000,
			       res.ratio_milli % 1000);
		} else {
			printk("  %02u:%02u   SpO2 not measured: %s (R %u.%03u), retry in %d s\n",
			       secs / 60, secs % 60, spo2_status_name(res.status),
			       res.ratio_milli / 1000, res.ratio_milli % 1000, APP_SPO2_RETRY_S);
		}
	}
}

int main(void)
{
	static struct max30101_sample samples[MAX30101_FIFO_DEPTH];
	struct rate_meter rate = {.hz = 0.0f};
	struct contact contact = {.on = false};
	struct hr_status status = {0};
	int led_ret;
	bool button_ok;
	uint32_t button_presses = 0;
	int64_t next_status_ms = STATUS_PERIOD_MS;
	int64_t next_battery_ms = 0;
	int64_t next_step_check_ms = STEP_CHECK_PERIOD_MS;
	int wdt_ret;
	bool mode_restored;
	bool clock_known;
	int ret;

	/* First, so a hang anywhere from here on resets the band. */
	wdt_ret = watchdog_init();

	/*
	 * Each of these is optional: the rest of the band runs if one fails.
	 * Above all, the reminders must keep firing without any sensor.
	 */
	ret = max30101_init();
	status.sensor_ok = ret == 0;
	if (ret < 0) {
		LOG_ERR("MAX30101 unavailable, no heart rate (%d)", ret);
	}
	spo2_init(status.sensor_ok);

	ret = haptic_init();
	if (ret < 0) {
		LOG_ERR("Haptic motor unavailable (%d)", ret);
	}

	/* The time of day, kept through a watchdog reset; needed for quiet hours. */
	clock_known = wall_clock_init(watchdog_reset_kept_ram());

	/* Before band_mode_init(), which loads the app's intervals from it. */
	ret = storage_init();
	if (ret < 0) {
		LOG_ERR("Flash storage unavailable, using defaults (%d)", ret);
	}

	/* Show the mode as soon as possible; resume it after a watchdog reset. */
	led_ret = band_mode_init(watchdog_reset_kept_ram(), &mode_restored);

	/* Steps and heart rate in flash, for the app to fetch when it connects. */
	ret = data_log_init();
	if (ret < 0) {
		LOG_ERR("Data log unavailable, nothing is stored while disconnected (%d)", ret);
	}

	ret = button_init();
	button_ok = ret == 0;
	if (ret < 0) {
		LOG_ERR("Button unavailable (%d)", ret);
	}

	/*
	 * Heart rate still runs if the BMI270 fails; steps then show "--". After a
	 * watchdog reset the count carries on from before it.
	 */
	ret = step_counter_init(watchdog_reset_kept_ram());
	status.steps_ok = ret == 0;
	if (ret < 0) {
		LOG_ERR("Step counter unavailable (%d)", ret);
	} else {
		/* Steps today from flash (or kept through the reset); after storage_init(). */
		daily_steps_init(watchdog_reset_kept_ram());
	}

	ret = battery_init();
	status.battery_ok = ret == 0;
	if (ret < 0) {
		LOG_ERR("Battery measurement unavailable (%d)", ret);
	}
	/* After a watchdog reset, carry on from the percentage the app was shown. */
	(void)battery_gauge_init(watchdog_reset_kept_ram());

	ret = ble_service_init();
	if (ret < 0) {
		LOG_ERR("Bluetooth unavailable (%d)", ret);
	}

	/* Loading the BMI270 outlasts the FIFO, so start from an empty one. */
	if (status.sensor_ok) {
		bool ignored;

		(void)max30101_read_fifo(samples, ARRAY_SIZE(samples), &ignored);
	}

	heart_rate_init();
	print_header();

	printk("  last reset: %s\n", watchdog_reset_cause());
	if (APP_RAW_STREAM) {
		/* Firmware/tools/raw_analyze.py reads the R lines. */
		printk("  RAW STREAM: R,sample,ir,red,ax,ay,az at %d Hz, accel %d per g, "
		       "not for delivery\n",
		       MAX30101_SAMPLE_RATE_HZ, STEP_COUNTER_ACCEL_PER_G);
	}
	if (APP_SPO2_BENCH_MODE) {
		printk("  SpO2 BENCH MODE: measuring back to back, not for delivery\n");
	} else {
		/* So a quiet first two minutes is not taken for a fault. */
		printk("  SpO2: first check at %02d:%02d once worn, then every %d min\n",
		       APP_SPO2_FIRST_S / 60, APP_SPO2_FIRST_S % 60, APP_SPO2_INTERVAL_S / 60);
	}
	printk("  time of day: %s\n", clock_known ? "kept through the reset"
						 : "not set, no quiet hours until the app sets it");
	if (wdt_ret < 0) {
		LOG_ERR("Watchdog unavailable, a hang will not reset the band (%d)", wdt_ret);
	}

	{
		uint32_t next_s = band_mode_next_reminder_s();
		enum band_mode mode = band_mode_get();

		printk("  %s Mode%s, LED %s%s, next reminder in %u:%02u\n", band_mode_name(mode),
		       mode_restored ? " (resumed after reset)" : "", mode_led_name(mode),
		       led_ret == 0 ? "" : " FAILED", next_s / 60, next_s % 60);
	}
	rate_meter_restart(&rate);
	status.last_sample_ms = k_uptime_get();
	status.ir_pa_default = max30101_ir_current_default();
	status.ir_pa = status.ir_pa_default;
	status.ir_range_default = max30101_adc_range_default();
	status.ir_range = status.ir_range_default;
	update_contact_threshold(&status);
	status.ir_check_ms = k_uptime_get();

	for (;;) {
		if (status.sensor_ok) {
			poll_heart_rate(samples, ARRAY_SIZE(samples), &rate, &contact, &status);
		}

		run_spo2(&contact, &status, rate.hz);

		if (button_ok && button_pressed()) {
			button_presses++;
			handle_button_press(button_presses);
		}

		uint32_t events = band_mode_process();

		if (events != 0) {
			print_mode_events(events);
		}

		/* A BMI270 reset (supply dip) would otherwise stop the steps until a power cycle. */
		if (status.steps_ok && k_uptime_get() >= next_step_check_ms) {
			next_step_check_ms = k_uptime_get() + STEP_CHECK_PERIOD_MS;
			ret = step_counter_check();
			if (ret > 0) {
				unsigned int secs = (unsigned int)(k_uptime_get() / 1000);

				printk("  %02u:%02u   step counter restarted after a reset, count kept\n",
				       secs / 60, secs % 60);
			}
		}

		if (k_uptime_get() >= next_battery_ms) {
			bool taken = update_battery(&status);

			next_battery_ms =
				k_uptime_get() + (taken ? BATTERY_PERIOD_MS : BATTERY_RETRY_MS);
		}

		/* Fixed 1 s cadence, independent of FIFO bursts and the sensor clock. */
		if (k_uptime_get() >= next_status_ms) {
			next_status_ms += STATUS_PERIOD_MS;
			print_status(&contact, &status);
			publish_telemetry(&contact, &status);
		}

		wall_clock_keep();
		watchdog_feed();
		k_sleep(K_MSEC(APP_POLL_INTERVAL_MS));
	}

	return 0;
}
