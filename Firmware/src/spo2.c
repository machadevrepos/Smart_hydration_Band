#include <math.h>
#include <stdlib.h>

#include <zephyr/kernel.h>
#include <zephyr/logging/log.h>
#include <zephyr/sys/atomic.h>
#include <zephyr/sys/printk.h>

#include "app_config.h"
#include "max30101.h"
#include "spo2.h"
#include "step_counter.h"

LOG_MODULE_REGISTER(spo2, LOG_LEVEL_INF);

#if APP_SPO2_BENCH_MODE
#warning "SpO2 bench mode is on (APP_SPO2_BENCH_MODE in app_config.h): not for delivery"
#endif

#if MAX30101_SAMPLE_RATE_HZ != 100
#error "SpO2 timing and filter coefficients are for 100 Hz"
#endif

/* Timing, in samples at 100 Hz. */
#define SKIP_AFTER_LED_CHANGE 20  /* The level jumps when the red current changes. */
#define AGC_SAMPLES           100 /* Level measured to set the red current. */
#define AGC_MAX_ROUNDS        3
#define SETTLE_SAMPLES        200 /* Filters settle before the first window. */
#define WINDOW_SAMPLES        400 /* One 4 s window, several beats. */
/*
 * Windows are measured until TARGET_GOOD_WINDOWS are good (about 30 s on a
 * still, well-fitted wrist) or MAX_WINDOWS have been measured (about 55 s, for a
 * loose fit that rejects some). Fewer than MIN_GOOD_WINDOWS good gives no value.
 */
#define MAX_WINDOWS           12
#define TARGET_GOOD_WINDOWS   6
#define MIN_GOOD_WINDOWS      4
/* Give up early when this many windows are done and fewer than 2 were good. */
#define GIVE_UP_WINDOWS       5
/* A measurement that has not finished by then has lost its samples. */
#define TIMEOUT_MS            80000

/* Red LED current, 0.2 mA per step: start at ~19 mA, aim for this ADC level. */
#define RED_PA_START  0x60
#define RED_PA_MIN    0x08
#define RED_PA_MAX    0xFF
#define RED_TARGET_DC 120000.0f
/* Within this share of the target the current is left alone. */
#define AGC_TOLERANCE 0.15f

/* Usable DC range of the 18-bit ADC (full scale 262143). */
#define DC_MIN 20000.0f
#define DC_MAX 250000.0f

/*
 * Window acceptance. The method follows R. Fraczkiewicz's open-source
 * MAX30102 algorithm ("MAX30102_by_RF", the usual replacement for Maxim's
 * RD117 reference code): DC is the mean, the pulse is taken from the detrended
 * (here band-passed) signal, and red and IR must correlate (Pearson). RF asks
 * for 0.8 on a fingertip. A wrist in a loose enclosure correlates less, so a
 * window needs 0.70 here, and the result is not taken from any single window
 * but pooled over all good ones (see conclude()), which averages the noise
 * that a lower threshold lets in.
 *
 * The wrist pulse on this board is small (IR AC 150-280 ppm of DC at rest held
 * firmly, less when loose), so the perfusion floor is low.
 */
#define MIN_CORRELATION 0.70f    /* Red and IR pulses must move together. */
/*
 * RF's second check: the signal must repeat at the pulse rate (its normalized
 * autocorrelation peak, "min_autocorrelation_ratio" 0.5 in RF). The heart-rate
 * estimator already computes exactly that for the IR channel every second, as
 * its quality, so a window needs its mean quality at or above this. On the
 * wrist, 65 (the "fair" level) is used: a band shifting on the skin gives red
 * and IR swings that correlate well (R near 1, about 85%) while the heart rate
 * shows "no clear pulse" (quality 20-50); this check throws those windows out.
 */
#define MIN_PULSE_QUALITY 65
/*
 * A window with no clear pulse whose IR pulse is also smaller than this is
 * rejected as a pulse too small to measure, not as the band shifting: in the
 * enclosure, with the wrist still (9-26 mg), the IR pulse was 25-184 ppm and
 * every check was reported as "too much movement", the wrong advice. On the
 * bare board a window without a clear pulse while settling still had 430-770
 * ppm, and good windows have had 150 ppm and more. This only names the reason
 * for a rejection; it accepts nothing.
 */
#define SMALL_PULSE_PI    0.00015f /* AC/DC, 150 ppm. */
/*
 * Pulse-locked windows, for a pulse too weak for the checks above (the
 * enclosure). A window without a clear pulse is still good if, at the heart
 * rate being shown (from either heart-rate estimate), the IR line stands
 * NB_MIN_SNR above IR at NB_REF_HZ either side, red moves in step with IR
 * there (coherence NB_MIN_COHERENCE), and that IR pulse is NB_MIN_PI or more.
 * Its R is then taken at the heart rate only, red against IR in that one DFT
 * bin, so movement and light reflected by the enclosure, which swing red and
 * IR together (R near 1) mostly at other frequencies, drop out; a measurement
 * with any such window pools all windows this way.
 *
 * On synthetic signals with the enclosure's quality this gave R within 0.05 of
 * the truth (under 1% SpO2) from a 40 ppm pulse and up, but read 0.13 high
 * (about 2% low SpO2) at 30 ppm whatever the thresholds, hence the 40 ppm
 * floor. Check it on a raw recording from the enclosure, against a fingertip
 * oximeter, before relying on it.
 */
#define NB_MIN_SNR        4.0f
#define NB_MIN_COHERENCE  0.8f
#define NB_MIN_PI         0.00004f /* AC/DC, 40 ppm. */
#define NB_REF_HZ         0.5f
#define NB_BAND_LO_HZ     0.75f
#define NB_BAND_HI_HZ     3.2f
/*
 * Red-and-IR-in-step windows, for a pulse the heart-rate estimate cannot see as
 * a rhythm (the fully fitted enclosure, where it found none). A window without
 * a clear pulse is still good if red and IR move together almost exactly
 * (Pearson COR_MIN_CORRELATION), the IR pulse is NB_MIN_PI or more, and R is
 * within COR_RATIO_MIN-COR_RATIO_MAX: blood, not the band moving on the skin,
 * whose red and IR swing by the same fraction (R near 1). In the fitted
 * enclosure on 1 Dec, a check's five windows had corr 96-99%, R 0.60-0.68 and
 * IR 100-499 ppm, the bare board's R range (0.55-0.70), yet all were rejected
 * for no clear rhythm; these rules take them, giving about 93%.
 *
 * The cap at R 0.85 (about 90% on the interim curve) keeps movement out, so
 * this path cannot report below that: a lower true SpO2 gives no reading from
 * it, not a wrong one. A measurement using such windows also needs the pooled
 * red/IR correlation at COR_MIN_CORRELATION.
 */
#define COR_MIN_CORRELATION 0.95f
#define COR_RATIO_MIN       0.30f
#define COR_RATIO_MAX       0.85f
#define MIN_PERFUSION   0.00002f /* AC/DC, 20 ppm. */
#define MAX_MOTION_MG   100      /* Largest swing on any axis within a window. */
/* Valid R range, as in the RF algorithm (0.02-1.84). */
#define RATIO_MIN       0.02f
#define RATIO_MAX       1.84f
/*
 * Good windows further than this share from the median R are left out of the
 * pooled result (a window can pass the checks and still carry an artifact).
 * At least MIN_GOOD_WINDOWS must remain.
 */
#define AGREE_FRACTION  0.30f

/*
 * Reported range. At rest, a wrist reading under 80% is far more likely a bad
 * signal than real, and showing it would alarm the wearer, so such a result
 * counts as an unstable signal and is retried instead of reported.
 */
#define SPO2_MIN_PERCENT 80
#define SPO2_MAX_PERCENT 100
/*
 * A pooled R at or above this is treated as an unstable signal whatever the
 * calibration says. Red and IR swinging by the same fraction (R near 1) is the
 * signature of the band moving on the skin rather than of blood, and no
 * healthy wearer at rest reads it (this band: 0.32-0.52). The published curves
 * put R 1.0 at about 80%, so this keeps the same cut-off with the flatter
 * interim calibration, which would show it as 88%.
 */
#define RATIO_MAX_RESULT 1.0f

/*
 * A measurement is reported only at this quality or more (share of measured
 * windows used, times the pooled red/IR correlation). In the fitted enclosure
 * on 1 Dec, 98% came from 4 of 12 windows with red and IR often out of step
 * (quality 29), three minutes after a consistent 91% (quality 62); every
 * bare-board check had 82 or more.
 */
#define MIN_REPORT_QUALITY 40

/*
 * The SpO2 shown is the median R of the last RECENT_CHECKS good checks within
 * RECENT_MS, so one check that read high or low does not swing the app's value.
 * Each check's own R is still printed and pooled; the median needs no extra
 * light. A real, lasting change shows once it is in two of the three.
 */
#define RECENT_CHECKS 3
#define RECENT_MS     (90 * 60 * 1000)

/* Band-pass as in heart_rate.c: 2x high-pass 0.9 Hz, low-pass 3 Hz, at 100 Hz. */
struct biquad {
	float b0, b1, b2, a1, a2;
	float z1, z2;
};

static const float filter_coeffs[][5] = {
	{9.608026442e-01f, -1.921605288e+00f, 9.608026442e-01f, -1.920068265e+00f,
	 9.231423118e-01f},
	{9.608026442e-01f, -1.921605288e+00f, 9.608026442e-01f, -1.920068265e+00f,
	 9.231423118e-01f},
	{7.820208033e-03f, 1.564041607e-02f, 7.820208033e-03f, -1.734725769e+00f,
	 7.660066009e-01f},
};

#define NUM_SECTIONS ARRAY_SIZE(filter_coeffs)

struct channel_filter {
	struct biquad section[NUM_SECTIONS];
	float baseline;
};

enum state {
	STATE_IDLE,
	STATE_AGC,
	STATE_SETTLE,
	STATE_COLLECT,
};

/* Why a window was rejected, for the summary. */
enum reject {
	REJECT_NONE,
	REJECT_MOTION,
	REJECT_WEAK,
	REJECT_UNSTABLE,
	REJECT_NO_PULSE,
	REJECT_SMALL,
	REJECT_COUNT,
};

/* Main loop only. */
static bool sensor_ok;
static enum state state = STATE_IDLE;
static int64_t next_due_ms;
static int64_t started_ms;
static uint8_t red_pa;
static uint8_t last_good_pa = RED_PA_START;
static int agc_rounds;
static int sample_count;
static int window_index;
static uint32_t pending_events;
/*
 * Set when turning the red LED off failed (an I2C error). Retried every
 * RED_OFF_RETRY_MS while idle, so a lit LED cannot drain the battery until the
 * next measurement.
 */
#define RED_OFF_RETRY_MS 1000
static bool red_off_pending;
static int64_t red_off_retry_ms;

static struct channel_filter red_filter;
static struct channel_filter ir_filter;

/* Running sums for the AGC pass or the current window. */
static struct {
	double dc_red;
	double dc_ir;
	double red2;
	double ir2;
	double red_ir;
	bool accel_seen;
	int16_t accel_min[3];
	int16_t accel_max[3];
	/* Heart-rate quality over the window: sum and number of main loop passes. */
	int32_t pulse_quality_sum;
	int32_t pulse_quality_passes;
	/*
	 * Pulse-locked sums (see NB_* above): red and IR at the heart rate, and IR
	 * at the reference frequencies either side ([1] and [2]), as complex
	 * DFT terms, with the phase rotators that produce them.
	 */
	bool nb_on;
	bool nb_ref_ok[3];
	int nb_refs;
	double nb_red_re;
	double nb_red_im;
	double nb_ir_re[3];
	double nb_ir_im[3];
	float rot_c[3];
	float rot_s[3];
	float step_c[3];
	float step_s[3];
} acc;

/*
 * Each good window: its R, and its DC-normalized sums (red x IR, IR^2, red^2,
 * pulse parts only) so the windows can be pooled into one estimate: the
 * broadband ones, and the pulse-locked ones when the heart rate was known.
 */
static struct {
	float ratio;
	double sxy;
	double sxx;
	double syy;
	bool nb_valid;
	bool locked;
	bool correlated;
	double nxy;
	double nxx;
	double nyy;
} good[MAX_WINDOWS];

/* Heart rate in cycles per sample and the sample rate, from the last pass. */
static float pulse_cycles_now;
static float sample_hz_now = MAX30101_SAMPLE_RATE_HZ;
static int good_windows;
static int rejects[REJECT_COUNT];

/*
 * A scheduled check (not one the app asks for) starts only at a good moment:
 * the wrist still for STILL_MS, no axis moving more than STILL_MG from where it
 * was, and the heart-rate quality at MIN_PULSE_QUALITY or more, the level each
 * window needs anyway. Started on a fixed clock, a check on a moving wrist or a
 * weak pulse was thrown out window by window and then not tried again for
 * 5 min; started this way it begins the moment the wearer is still, so far more
 * checks succeed. Until then it stays due and is checked every pass. Without an
 * accelerometer (or with its reads failing) stillness is not judged.
 */
#define STILL_MS        8000
#define STILL_MG        50
/* A longer gap between acceleration readings starts the still time again. */
#define STILL_GAP_MS    500
/* Readings older than this mean there is no accelerometer to judge with. */
#define ACCEL_STALE_MS  5000

static int16_t still_ref[3];
static int64_t still_since_ms;
static int64_t last_accel_ms;
static bool accel_seen_ever;
static bool waiting_reported;
/*
 * When a due check began waiting. After NO_PULSE_WAIT_MS a still wrist alone is
 * enough to start: in the fitted enclosure the heart rate found no rhythm at
 * all, so a check would otherwise never start on its schedule, although its
 * windows can still be good on red and IR in step (COR_*).
 */
#define NO_PULSE_WAIT_MS (60 * 1000)
static int64_t waiting_since_ms;

/* The last good checks' R and when, newest at recent_idx - 1. Main loop only. */
static float recent_r[RECENT_CHECKS];
static int64_t recent_ms[RECENT_CHECKS];
static int recent_count;
static int recent_idx;

/* Shared with other threads. */
static atomic_t requested;
static struct k_spinlock result_lock;
static struct spo2_result result;

const char *spo2_status_name(enum spo2_status status)
{
	switch (status) {
	case SPO2_STATUS_OK:
		return "ok";
	case SPO2_STATUS_MEASURING:
		return "measuring";
	case SPO2_STATUS_NO_CONTACT:
		return "not on the skin";
	case SPO2_STATUS_MOTION:
		return "too much movement";
	case SPO2_STATUS_WEAK:
		return "pulse too weak";
	case SPO2_STATUS_UNSTABLE:
		return "unstable signal";
	case SPO2_STATUS_SENSOR:
		return "sensor unavailable";
	default:
		return "none";
	}
}

static void set_status(enum spo2_status status)
{
	k_spinlock_key_t key = k_spin_lock(&result_lock);

	result.status = status;
	k_spin_unlock(&result_lock, key);
}

void spo2_get_result(struct spo2_result *out)
{
	k_spinlock_key_t key = k_spin_lock(&result_lock);

	*out = result;
	k_spin_unlock(&result_lock, key);
}

void spo2_request(void)
{
	atomic_set(&requested, 1);
}

bool spo2_measuring(void)
{
	return state != STATE_IDLE;
}

bool spo2_wants_accel(void)
{
	return state != STATE_IDLE || (sensor_ok && k_uptime_get() >= next_due_ms);
}

/* Restart the still time whenever the wrist moves or readings were interrupted. */
static void track_stillness(const struct spo2_inputs *in, int64_t now)
{
	if (!in->accel_ok) {
		return;
	}

	bool moved = !accel_seen_ever || now - last_accel_ms > STILL_GAP_MS;

	for (int a = 0; a < 3 && !moved; a++) {
		int delta_mg = abs(in->accel[a] - still_ref[a]) * 1000 / STEP_COUNTER_ACCEL_PER_G;

		moved = delta_mg > STILL_MG;
	}

	if (moved) {
		for (int a = 0; a < 3; a++) {
			still_ref[a] = in->accel[a];
		}
		still_since_ms = now;
	}
	last_accel_ms = now;
	accel_seen_ever = true;
}

static bool good_moment(const struct spo2_inputs *in, int64_t now)
{
	bool still = !accel_seen_ever || now - last_accel_ms > ACCEL_STALE_MS ||
		     now - still_since_ms >= STILL_MS;

	/*
	 * A clear pulse, a live rate from the 16 s fallback to lock the windows
	 * onto, or a minute of waiting for either.
	 */
	bool waited = waiting_reported && now - waiting_since_ms >= NO_PULSE_WAIT_MS;

	return still && (in->pulse_quality >= MIN_PULSE_QUALITY || in->pulse_spectral || waited);
}

void spo2_init(bool ok)
{
	sensor_ok = ok;
	next_due_ms = k_uptime_get() + (int64_t)APP_SPO2_FIRST_S * 1000;
	set_status(ok ? SPO2_STATUS_NONE : SPO2_STATUS_SENSOR);
}

static void filter_reset(struct channel_filter *f, int32_t first)
{
	for (size_t i = 0; i < NUM_SECTIONS; i++) {
		f->section[i] = (struct biquad){
			.b0 = filter_coeffs[i][0],
			.b1 = filter_coeffs[i][1],
			.b2 = filter_coeffs[i][2],
			.a1 = filter_coeffs[i][3],
			.a2 = filter_coeffs[i][4],
		};
	}
	f->baseline = (float)first;
}

static float filter_step(struct channel_filter *f, int32_t x)
{
	float y = (float)x - f->baseline;

	for (size_t i = 0; i < NUM_SECTIONS; i++) {
		struct biquad *s = &f->section[i];
		float out = s->b0 * y + s->z1;

		s->z1 = s->b1 * y - s->a1 * out + s->z2;
		s->z2 = s->b2 * y - s->a2 * out;
		y = out;
	}
	return y;
}

static void clear_sums(void)
{
	acc.dc_red = 0.0;
	acc.dc_ir = 0.0;
	acc.red2 = 0.0;
	acc.ir2 = 0.0;
	acc.red_ir = 0.0;
	acc.accel_seen = false;
	acc.pulse_quality_sum = 0;
	acc.pulse_quality_passes = 0;
	acc.nb_on = false;
}

/*
 * At the start of a window: lock onto the heart rate shown now, if any, and
 * the reference frequencies NB_REF_HZ either side that lie in the pass band.
 */
static void nb_start(void)
{
	float hz[3];

	acc.nb_on = pulse_cycles_now > 0.0f;
	if (!acc.nb_on) {
		return;
	}

	hz[0] = pulse_cycles_now * sample_hz_now;
	hz[1] = hz[0] - NB_REF_HZ;
	hz[2] = hz[0] + NB_REF_HZ;
	acc.nb_refs = 0;
	acc.nb_red_re = 0.0;
	acc.nb_red_im = 0.0;

	for (int k = 0; k < 3; k++) {
		float w = 2.0f * 3.14159265f * hz[k] / sample_hz_now;

		acc.nb_ref_ok[k] = k == 0 || (hz[k] >= NB_BAND_LO_HZ && hz[k] <= NB_BAND_HI_HZ);
		if (k > 0 && acc.nb_ref_ok[k]) {
			acc.nb_refs++;
		}
		acc.nb_ir_re[k] = 0.0;
		acc.nb_ir_im[k] = 0.0;
		acc.rot_c[k] = 1.0f;
		acc.rot_s[k] = 0.0f;
		acc.step_c[k] = cosf(w);
		acc.step_s[k] = sinf(w);
	}
}

/* One sample's pulse parts into the pulse-locked sums, then advance the phases. */
static void nb_add(float red_ac, float ir_ac)
{
	if (!acc.nb_on) {
		return;
	}

	acc.nb_red_re += (double)red_ac * acc.rot_c[0];
	acc.nb_red_im -= (double)red_ac * acc.rot_s[0];

	for (int k = 0; k < 3; k++) {
		if (!acc.nb_ref_ok[k]) {
			continue;
		}

		float c = acc.rot_c[k];
		float s = acc.rot_s[k];

		acc.nb_ir_re[k] += (double)ir_ac * c;
		acc.nb_ir_im[k] -= (double)ir_ac * s;
		acc.rot_c[k] = c * acc.step_c[k] - s * acc.step_s[k];
		acc.rot_s[k] = s * acc.step_c[k] + c * acc.step_s[k];
	}
}

static int set_red(uint8_t pa)
{
	int ret = max30101_set_red_current(pa);

	if (ret == 0) {
		red_pa = pa;
	}
	return ret;
}

static void print_red_current(const char *what, float dc_red, float dc_ir)
{
	printk("  SpO2: %s, red LED %u.%u mA (red level %d, IR level %d)\n", what, red_pa / 5,
	       (red_pa * 2) % 10, (int)dc_red, (int)dc_ir);
}

static float median(float *v, int n)
{
	for (int i = 1; i < n; i++) {
		float x = v[i];
		int j = i;

		while (j > 0 && v[j - 1] > x) {
			v[j] = v[j - 1];
			j--;
		}
		v[j] = x;
	}
	return (n % 2) ? v[n / 2] : 0.5f * (v[n / 2 - 1] + v[n / 2]);
}

/*
 * SpO2 from R with the calibration curve in app_config.h (an interim line by
 * default), before the 80-100% limits.
 */
static float spo2_from_ratio(float r)
{
	/*
	 * SpO2 must fall as R rises. A quadratic only does that on one side of its
	 * turning point, so R is held at that point beyond it: below it for a
	 * downward curve such as RD117's (peak at R 0.34), above it for an upward
	 * one such as the default (turning point at R 10.9, never reached).
	 */
	if (APP_SPO2_CAL_A != 0.0f) {
		float turn = -APP_SPO2_CAL_B / (2.0f * APP_SPO2_CAL_A);

		r = APP_SPO2_CAL_A < 0.0f ? MAX(r, turn) : MIN(r, turn);
	}
	return (APP_SPO2_CAL_A * r + APP_SPO2_CAL_B) * r + APP_SPO2_CAL_C;
}

/*
 * Add a good check's R and return the median R of the recent good checks (see
 * RECENT_CHECKS), the R the shown SpO2 comes from.
 */
static float recent_median(float ratio, int64_t now)
{
	float use[RECENT_CHECKS];
	int n = 0;

	recent_r[recent_idx] = ratio;
	recent_ms[recent_idx] = now;
	recent_idx = (recent_idx + 1) % RECENT_CHECKS;
	if (recent_count < RECENT_CHECKS) {
		recent_count++;
	}

	for (int i = 0; i < recent_count; i++) {
		if (now - recent_ms[i] <= RECENT_MS) {
			use[n++] = recent_r[i];
		}
	}

	float med = median(use, n);

	if (n > 1) {
		printk("  SpO2: this check R %d.%03d, shown from the median of %d checks, R %d.%03d\n",
		       (int)ratio, (int)(ratio * 1000.0f) % 1000, n, (int)med,
		       (int)(med * 1000.0f) % 1000);
	}
	return med;
}

/* End the measurement: red LED off, result stored, next one scheduled. */
static void finish(enum spo2_status status, float ratio, uint8_t quality)
{
	int64_t now = k_uptime_get();

	/* Without a working sensor the LED was never lit. */
	if (sensor_ok && set_red(0) < 0) {
		red_off_pending = true;
		red_off_retry_ms = now + RED_OFF_RETRY_MS;
		LOG_WRN("Red LED did not turn off, retrying");
	}
	state = STATE_IDLE;

	k_spinlock_key_t key = k_spin_lock(&result_lock);

	result.status = status;
	result.ratio_milli = ratio > 0.0f ? (uint16_t)MIN(ratio * 1000.0f + 0.5f, 65535.0f) : 0;
	if (status == SPO2_STATUS_OK) {
		float shown_r = recent_median(ratio, now);
		float spo2 = CLAMP(spo2_from_ratio(shown_r), (float)SPO2_MIN_PERCENT,
				   (float)SPO2_MAX_PERCENT);

		result.percent = (uint8_t)(spo2 + 0.5f);
		result.quality = quality;
		result.uptime_ms = now;
	}
	k_spin_unlock(&result_lock, key);

	next_due_ms = now + (int64_t)(status == SPO2_STATUS_OK ? APP_SPO2_INTERVAL_S
							      : APP_SPO2_RETRY_S) *
				    1000;
	pending_events |= SPO2_EVENT_DONE;
}

/*
 * Judge one 4 s window and keep it if it is good.
 *
 * R is the ratio of ratios (red AC/DC) / (IR AC/DC). RF and Maxim take each AC
 * as the RMS (or peak-to-peak) of its own channel, so noise in the red channel,
 * which has the weaker pulse, adds to red AC and pushes R up and SpO2 down as
 * the fit gets looser. Here red AC is instead the part of the red pulse that
 * follows the IR pulse: the least-squares slope of red against IR,
 *
 *   R = (sum red*IR / sum IR^2) * (DC IR / DC red),
 *
 * which equals the RMS ratio for a clean signal (correlation 1) and is not
 * raised by red noise. The RMS-based R is printed too, for comparison.
 */
static void close_window(void)
{
	float n = (float)WINDOW_SAMPLES;
	float dc_red = (float)(acc.dc_red / n);
	float dc_ir = (float)(acc.dc_ir / n);
	float ac_red = sqrtf((float)(acc.red2 / n));
	float ac_ir = sqrtf((float)(acc.ir2 / n));
	float denom = sqrtf((float)(acc.red2 * acc.ir2));
	float corr = denom > 0.0f ? (float)(acc.red_ir / denom) : 0.0f;
	float pi_red = dc_red > 0.0f ? ac_red / dc_red : 0.0f;
	float pi_ir = dc_ir > 0.0f ? ac_ir / dc_ir : 0.0f;
	float ratio_rms = pi_ir > 0.0f ? pi_red / pi_ir : 0.0f;
	float ratio = (acc.ir2 > 0.0 && dc_red > 0.0f)
			      ? (float)(acc.red_ir / acc.ir2) * dc_ir / dc_red
			      : 0.0f;
	int motion_mg = -1;
	int pulse_quality = acc.pulse_quality_passes > 0
				    ? acc.pulse_quality_sum / acc.pulse_quality_passes
				    : 0;
	enum reject why = REJECT_NONE;

	/* Pulse-locked: red and IR at the heart rate, IR noise at the references. */
	bool nb_valid = acc.nb_on && acc.nb_refs > 0;
	double p_ir = acc.nb_ir_re[0] * acc.nb_ir_re[0] + acc.nb_ir_im[0] * acc.nb_ir_im[0];
	double p_red = acc.nb_red_re * acc.nb_red_re + acc.nb_red_im * acc.nb_red_im;
	double cross = acc.nb_red_re * acc.nb_ir_re[0] + acc.nb_red_im * acc.nb_ir_im[0];
	double p_noise = 0.0;
	float nb_snr = 0.0f;
	float nb_coh = 0.0f;
	float nb_ratio = 0.0f;
	float nb_pi = 0.0f;
	bool locked = false;
	bool correlated = false;

	if (nb_valid) {
		for (int k = 1; k < 3; k++) {
			if (acc.nb_ref_ok[k]) {
				p_noise += acc.nb_ir_re[k] * acc.nb_ir_re[k] +
					   acc.nb_ir_im[k] * acc.nb_ir_im[k];
			}
		}
		p_noise /= acc.nb_refs;
		nb_snr = p_noise > 0.0 ? (float)(p_ir / p_noise) : 0.0f;
		nb_coh = (p_ir > 0.0 && p_red > 0.0) ? (float)(cross / sqrt(p_ir * p_red)) : 0.0f;
		nb_ratio = (p_ir > 0.0 && dc_red > 0.0f) ? (float)(cross / p_ir) * dc_ir / dc_red
							  : 0.0f;
		/* A sine of amplitude A gives |X| = A n / 2, so its RMS is sqrt(2) |X| / n. */
		nb_pi = dc_ir > 0.0f ? sqrtf((float)(2.0 * p_ir)) / (n * dc_ir) : 0.0f;
	}

	if (acc.accel_seen) {
		int range = 0;

		for (int a = 0; a < 3; a++) {
			range = MAX(range, acc.accel_max[a] - acc.accel_min[a]);
		}
		motion_mg = range * 1000 / STEP_COUNTER_ACCEL_PER_G;
	}

	if (motion_mg > MAX_MOTION_MG) {
		why = REJECT_MOTION;
	} else if (dc_red < DC_MIN || dc_red > DC_MAX || dc_ir < DC_MIN || dc_ir > DC_MAX ||
		   pi_red < MIN_PERFUSION || pi_ir < MIN_PERFUSION) {
		why = REJECT_WEAK;
	} else if (pulse_quality < MIN_PULSE_QUALITY) {
		locked = nb_valid && nb_snr >= NB_MIN_SNR && nb_coh >= NB_MIN_COHERENCE &&
			 nb_pi >= NB_MIN_PI && nb_ratio >= RATIO_MIN && nb_ratio <= RATIO_MAX;
		correlated = !locked && corr >= COR_MIN_CORRELATION && pi_ir >= NB_MIN_PI &&
			     ratio >= COR_RATIO_MIN && ratio <= COR_RATIO_MAX;
		if (!locked && !correlated) {
			why = pi_ir < SMALL_PULSE_PI ? REJECT_SMALL : REJECT_NO_PULSE;
		}
	} else if (corr < MIN_CORRELATION || ratio < RATIO_MIN || ratio > RATIO_MAX) {
		why = REJECT_UNSTABLE;
	}

	/*
	 * Out of range only on a rejected window: bound it so the line stays readable
	 * (a negative R or a huge one from a near-flat IR window).
	 */
	ratio = CLAMP(ratio, 0.0f, 99.0f);
	ratio_rms = CLAMP(ratio_rms, 0.0f, 99.0f);
	corr = MAX(corr, 0.0f);

	/* One line per window: what calibration and threshold tuning need. */
	printk("  SpO2 window %d: R %d.%03d (RMS %d.%03d), PI red %d ppm, IR %d ppm, corr %d%%, "
	       "pulse %d, move %d mg, DC red %d IR %d, %s\n",
	       window_index + 1, (int)ratio, (int)(ratio * 1000.0f) % 1000, (int)ratio_rms,
	       (int)(ratio_rms * 1000.0f) % 1000, (int)(pi_red * 1e6f), (int)(pi_ir * 1e6f),
	       (int)(corr * 100.0f), pulse_quality, motion_mg, (int)dc_red, (int)dc_ir,
	       why == REJECT_NONE       ? (locked ? "good, pulse-locked"
					   : correlated ? "good, red and IR in step"
							: "good")
	       : why == REJECT_MOTION   ? "rejected: movement"
	       : why == REJECT_WEAK     ? "rejected: weak or out of range"
	       : why == REJECT_NO_PULSE ? "rejected: no clear pulse"
	       : why == REJECT_SMALL    ? "rejected: pulse too small"
					: "rejected: red and IR differ");
	if (nb_valid) {
		float r = CLAMP(nb_ratio, 0.0f, 99.0f);

		printk("    at the heart rate: R %d.%03d, IR %d ppm, %d x the noise, red/IR %d%%\n",
		       (int)r, (int)(r * 1000.0f) % 1000, (int)(nb_pi * 1e6f), (int)MIN(nb_snr, 9999.0f),
		       (int)(MAX(nb_coh, 0.0f) * 100.0f));
	}

	rejects[why]++;
	if (why == REJECT_NONE && good_windows < MAX_WINDOWS) {
		double norm_xy = (double)dc_red * dc_ir;
		double norm_xx = (double)dc_ir * dc_ir;
		double norm_yy = (double)dc_red * dc_red;

		good[good_windows].ratio = locked ? nb_ratio : ratio;
		good[good_windows].sxy = acc.red_ir / norm_xy;
		good[good_windows].sxx = acc.ir2 / norm_xx;
		good[good_windows].syy = acc.red2 / norm_yy;
		good[good_windows].nb_valid = nb_valid;
		good[good_windows].locked = locked;
		good[good_windows].correlated = correlated;
		good[good_windows].nxy = cross / norm_xy;
		good[good_windows].nxx = p_ir / norm_xx;
		good[good_windows].nyy = p_red / norm_yy;
		good_windows++;
	}
}

/*
 * After the last window: decide the result. The good windows near the median R
 * are pooled into one least-squares fit of red against IR, which weights each
 * window by the strength of its pulse and gives one R from 16-50 s of signal,
 * steadier than the median of separate 4 s estimates.
 */
static void conclude(void)
{
	if (good_windows < MIN_GOOD_WINDOWS) {
		enum spo2_status status = SPO2_STATUS_UNSTABLE;
		float sorted[MAX_WINDOWS];
		/*
		 * No clear pulse while the accelerometer is quiet, with a pulse of a
		 * normal size, is the band shifting on the skin: the same advice as
		 * movement (keep still, fit the band). A pulse too small to measure is
		 * a weak signal (fit, or the enclosure), whatever the movement.
		 */
		int moved = rejects[REJECT_MOTION] + rejects[REJECT_NO_PULSE];
		int weak = rejects[REJECT_WEAK] + rejects[REJECT_SMALL];

		if (moved > weak && moved >= rejects[REJECT_UNSTABLE]) {
			status = SPO2_STATUS_MOTION;
		} else if (weak >= rejects[REJECT_UNSTABLE]) {
			status = SPO2_STATUS_WEAK;
		}
		for (int i = 0; i < good_windows; i++) {
			sorted[i] = good[i].ratio;
		}
		printk("  SpO2 summary: %d of %d windows good (moved %d, no clear pulse %d, pulse too "
		       "small %d, weak %d, red/IR differ %d)\n",
		       good_windows, window_index, rejects[REJECT_MOTION], rejects[REJECT_NO_PULSE],
		       rejects[REJECT_SMALL], rejects[REJECT_WEAK], rejects[REJECT_UNSTABLE]);
		finish(status, good_windows > 0 ? median(sorted, good_windows) : 0.0f, 0);
		return;
	}

	float sorted[MAX_WINDOWS];

	for (int i = 0; i < good_windows; i++) {
		sorted[i] = good[i].ratio;
	}
	float r_med = median(sorted, good_windows);
	float spread = r_med > 0.0f ? (sorted[good_windows - 1] - sorted[0]) / r_med : 0.0f;
	double sxy = 0.0;
	double sxx = 0.0;
	double syy = 0.0;
	int agree = 0;
	/* With any pulse-locked window, every window is pooled at the heart rate. */
	bool use_nb = false;
	/* A pooled window taken only because red and IR were in step. */
	bool any_correlated = false;

	for (int i = 0; i < good_windows; i++) {
		use_nb = use_nb || good[i].locked;
	}

	for (int i = 0; i < good_windows; i++) {
		if (fabsf(good[i].ratio - r_med) > AGREE_FRACTION * r_med) {
			continue;
		}
		if (use_nb) {
			if (!good[i].nb_valid) {
				continue;
			}
			sxy += good[i].nxy;
			sxx += good[i].nxx;
			syy += good[i].nyy;
		} else {
			sxy += good[i].sxy;
			sxx += good[i].sxx;
			syy += good[i].syy;
		}
		any_correlated = any_correlated || good[i].correlated;
		agree++;
	}

	float r = sxx > 0.0 ? (float)(sxy / sxx) : 0.0f;
	float corr = (sxx > 0.0 && syy > 0.0) ? (float)(sxy / sqrt(sxx * syy)) : 0.0f;

	corr = MAX(corr, 0.0f);

	/* The whole measurement on one line, for calibration notes. */
	printk("  SpO2 summary: %d of %d windows good, %d pooled%s, R %d.%03d (median %d.%03d, "
	       "spread %d%%), corr %d%%\n",
	       good_windows, window_index, agree, use_nb ? " at the heart rate" : "", (int)r,
	       (int)(r * 1000.0f) % 1000, (int)r_med, (int)(r_med * 1000.0f) % 1000,
	       (int)(spread * 100.0f + 0.5f), (int)(corr * 100.0f));

	/* Windows taken on red and IR in step must stay so pooled, and away from R 1. */
	if (any_correlated && (corr < COR_MIN_CORRELATION || r > COR_RATIO_MAX)) {
		printk("  SpO2: red and IR not in step enough over the windows, not reported\n");
		finish(SPO2_STATUS_UNSTABLE, r, 0);
		return;
	}

	if (agree < MIN_GOOD_WINDOWS || r < RATIO_MIN || r > RATIO_MAX) {
		finish(SPO2_STATUS_UNSTABLE, r_med, 0);
		return;
	}

	if (r >= RATIO_MAX_RESULT || spo2_from_ratio(r) < SPO2_MIN_PERCENT) {
		printk("  SpO2 R %d.%03d is outside a resting reading (R under 1, SpO2 %d%% or more): "
		       "treated as an unstable signal\n",
		       (int)r, (int)(r * 1000.0f) % 1000, SPO2_MIN_PERCENT);
		finish(SPO2_STATUS_UNSTABLE, r, 0);
		return;
	}

	/* Share of measured windows that were used, times how well red and IR matched. */
	float quality = 100.0f * (float)agree / (float)window_index * corr;

	if (quality < MIN_REPORT_QUALITY) {
		printk("  SpO2 R %d.%03d from too few matching windows (quality %d), not reported\n",
		       (int)r, (int)(r * 1000.0f) % 1000, (int)quality);
		finish(SPO2_STATUS_UNSTABLE, r, 0);
		return;
	}

	finish(SPO2_STATUS_OK, r, (uint8_t)CLAMP(quality + 0.5f, 0.0f, 100.0f));
}

static void start(int64_t now)
{
	agc_rounds = 0;
	sample_count = 0;
	window_index = 0;
	good_windows = 0;
	for (size_t i = 0; i < ARRAY_SIZE(rejects); i++) {
		rejects[i] = 0;
	}
	clear_sums();
	started_ms = now;

	red_off_pending = false;
	if (set_red(last_good_pa) < 0) {
		finish(SPO2_STATUS_SENSOR, 0.0f, 0);
		return;
	}

	state = STATE_AGC;
	set_status(SPO2_STATUS_MEASURING);
	pending_events |= SPO2_EVENT_STARTED;
}

/* AGC pass done: set the red current for the target level, or move on. */
static void agc_done(void)
{
	float dc_red = (float)(acc.dc_red / AGC_SAMPLES);
	float dc_ir = (float)(acc.dc_ir / AGC_SAMPLES);
	float scale = dc_red > 1.0f ? RED_TARGET_DC / dc_red : 4.0f;
	bool close = fabsf(scale - 1.0f) <= AGC_TOLERANCE;

	if (!close && agc_rounds < AGC_MAX_ROUNDS) {
		uint8_t pa = (uint8_t)CLAMP((float)red_pa * scale + 0.5f, (float)RED_PA_MIN,
					    (float)RED_PA_MAX);

		agc_rounds++;
		if (pa != red_pa) {
			if (set_red(pa) < 0) {
				finish(SPO2_STATUS_SENSOR, 0.0f, 0);
				return;
			}
			sample_count = 0;
			clear_sums();
			return;
		}
	}

	/* Start the next measurement here, so it skips most of this adjustment. */
	last_good_pa = red_pa;
	print_red_current("measuring, keep still", dc_red, dc_ir);
	state = STATE_SETTLE;
	sample_count = 0;
}

void spo2_add_sample(const struct max30101_sample *s)
{
	switch (state) {
	case STATE_AGC:
		if (++sample_count <= SKIP_AFTER_LED_CHANGE) {
			return;
		}
		acc.dc_red += s->red;
		acc.dc_ir += s->ir;
		if (sample_count >= SKIP_AFTER_LED_CHANGE + AGC_SAMPLES) {
			agc_done();
		}
		return;

	case STATE_SETTLE:
		if (sample_count == 0) {
			filter_reset(&red_filter, s->red);
			filter_reset(&ir_filter, s->ir);
		}
		(void)filter_step(&red_filter, s->red);
		(void)filter_step(&ir_filter, s->ir);
		if (++sample_count >= SETTLE_SAMPLES) {
			state = STATE_COLLECT;
			sample_count = 0;
			clear_sums();
		}
		return;

	case STATE_COLLECT: {
		float red_ac = filter_step(&red_filter, s->red);
		float ir_ac = filter_step(&ir_filter, s->ir);

		if (sample_count == 0) {
			nb_start();
		}

		acc.dc_red += s->red;
		acc.dc_ir += s->ir;
		acc.red2 += (double)red_ac * red_ac;
		acc.ir2 += (double)ir_ac * ir_ac;
		acc.red_ir += (double)red_ac * ir_ac;
		nb_add(red_ac, ir_ac);

		if (++sample_count >= WINDOW_SAMPLES) {
			close_window();
			sample_count = 0;
			clear_sums();
			window_index++;
			/*
			 * Stop as soon as the result is settled: enough good windows, all
			 * windows done, or too many rejected to be worth going on (keeps
			 * the red LED from burning on a wrist that keeps moving).
			 */
			if (good_windows >= TARGET_GOOD_WINDOWS || window_index >= MAX_WINDOWS ||
			    good_windows + (MAX_WINDOWS - window_index) < MIN_GOOD_WINDOWS ||
			    (window_index >= GIVE_UP_WINDOWS && good_windows < 2)) {
				conclude();
			}
		}
		return;
	}

	default:
		return;
	}
}

/*
 * A break in the samples ends the measurement, but windows already judged good
 * are still good: with enough of them it concludes as if it had stopped there
 * (in Docs/enclosure_recording_3.log a check with 4 good windows was thrown
 * away when the band moved and the IR LED was raised). Otherwise it fails with
 * this status.
 */
static void end_on_break(enum spo2_status status)
{
	if (state == STATE_IDLE) {
		return;
	}
	if (state == STATE_COLLECT && good_windows >= MIN_GOOD_WINDOWS) {
		conclude();
		return;
	}
	finish(status, 0.0f, 0);
}

void spo2_sensor_gap(void)
{
	end_on_break(SPO2_STATUS_SENSOR);
}

void spo2_signal_changed(void)
{
	end_on_break(SPO2_STATUS_UNSTABLE);
}

/* Per main loop pass while collecting: heart-rate quality and the motion range. */
static void track_inputs(const struct spo2_inputs *in)
{
	if (state != STATE_COLLECT) {
		return;
	}

	acc.pulse_quality_sum += CLAMP(in->pulse_quality, 0, 100);
	acc.pulse_quality_passes++;

	if (!in->accel_ok) {
		return;
	}

	for (int a = 0; a < 3; a++) {
		if (!acc.accel_seen) {
			acc.accel_min[a] = in->accel[a];
			acc.accel_max[a] = in->accel[a];
		} else {
			acc.accel_min[a] = MIN(acc.accel_min[a], in->accel[a]);
			acc.accel_max[a] = MAX(acc.accel_max[a], in->accel[a]);
		}
	}
	acc.accel_seen = true;
}

uint32_t spo2_process(const struct spo2_inputs *in)
{
	int64_t now = k_uptime_get();
	uint32_t events;

	track_stillness(in, now);
	sample_hz_now = in->sample_hz > 0.0f ? in->sample_hz : (float)MAX30101_SAMPLE_RATE_HZ;
	pulse_cycles_now = in->pulse_bpm > 0 ? (float)in->pulse_bpm / 60.0f / sample_hz_now : 0.0f;

	if (red_off_pending && state == STATE_IDLE && now >= red_off_retry_ms) {
		if (set_red(0) == 0) {
			red_off_pending = false;
			LOG_INF("Red LED off");
		} else {
			red_off_retry_ms = now + RED_OFF_RETRY_MS;
		}
	}

	if (state == STATE_IDLE) {
		bool asked = atomic_set(&requested, 0) != 0;

		if (asked || now >= next_due_ms) {
			if (!sensor_ok) {
				if (asked) {
					finish(SPO2_STATUS_SENSOR, 0.0f, 0);
				}
				next_due_ms = now + (int64_t)APP_SPO2_INTERVAL_S * 1000;
			} else if (!in->contact) {
				/* Asked: answer at once. Scheduled: look again shortly. */
				if (asked) {
					finish(SPO2_STATUS_NO_CONTACT, 0.0f, 0);
				} else {
					next_due_ms = now + (int64_t)APP_SPO2_WAIT_S * 1000;
				}
				/* Off the wrist: the wait for a pulse starts again when it is back on. */
				waiting_reported = false;
			} else if (!asked && !good_moment(in, now)) {
				/* Stays due: starts on the first pass that is a good moment. */
				if (!waiting_reported) {
					waiting_reported = true;
					waiting_since_ms = now;
					printk("  SpO2: due, waiting for a still wrist and a clear pulse\n");
				}
			} else {
				waiting_reported = false;
				start(now);
			}
		}
	} else if (!in->contact) {
		finish(SPO2_STATUS_NO_CONTACT, 0.0f, 0);
	} else if (now - started_ms > TIMEOUT_MS) {
		finish(SPO2_STATUS_SENSOR, 0.0f, 0);
	} else {
		track_inputs(in);
	}

	events = pending_events;
	pending_events = 0;
	return events;
}
