#ifndef MAX30101_H
#define MAX30101_H

#include <stdbool.h>
#include <stdint.h>

/* Effective sample rate: smp-sr divided by smp-ave in the devicetree. */
#define MAX30101_SAMPLE_RATE_HZ 100

/* The MAX30101 FIFO holds 32 samples. */
#define MAX30101_FIFO_DEPTH 32

/* Largest 18-bit sample: the ADC is saturated (411 us pulse width). */
#define MAX30101_FULL_SCALE 262143

/*
 * Initialize the MAX30101 sensor.
 *
 * Returns 0 on success, negative errno on failure.
 */
int max30101_init(void);

/* One FIFO sample: both LED slots, taken in the same 10 ms period. */
struct max30101_sample {
	int32_t ir;
	/* Ambient-cancelled level only; the red LED is off unless measuring SpO2. */
	int32_t red;
};

/*
 * Read every new sample from the sensor FIFO, oldest first.
 *
 * Only samples the sensor has actually produced are returned, so consecutive
 * samples are exactly 1/MAX30101_SAMPLE_RATE_HZ apart unless *lost is
 * non-zero. *lost is set when the FIFO overflowed since the previous call;
 * samples were dropped and the caller should treat the stream as broken.
 *
 * Returns the number of samples stored (0..max), or negative errno.
 */
int max30101_read_fifo(struct max30101_sample *samples, int max, bool *lost);

/*
 * Set the red LED current, 0.2 mA per step (0 = off). Only the SpO2
 * measurement lights it; heart rate uses IR.
 *
 * Returns 0 on success, negative errno on failure.
 */
int max30101_set_red_current(uint8_t pa);

/*
 * Set the IR LED current, 0.2 mA per step. Heart rate runs on IR; the main
 * loop lowers it when the IR level nears full scale (see main.c).
 *
 * Returns 0 on success, negative errno on failure.
 */
int max30101_set_ir_current(uint8_t pa);

/* The IR LED current set in the devicetree (led-pa[1]), also restored after a sensor reset. */
uint8_t max30101_ir_current_default(void);

/*
 * Set the ADC full-scale range in nA: 2048, 4096, 8192 or 16384. Half the range
 * doubles every sample (red and IR) for the same light. Used by the main loop's
 * IR auto-level when the light is weak.
 *
 * Returns 0 on success, -EINVAL for another value, or another negative errno.
 */
int max30101_set_adc_range(uint16_t full_scale_na);

/* The ADC range set in the devicetree (adc-rge), also restored after a sensor reset. */
uint16_t max30101_adc_range_default(void);

/*
 * Write back the settings the driver configured at start-up, empty the FIFO and
 * restart sampling. For a sensor that reset on its own and stopped sampling.
 *
 * Returns 0 on success, -ENODATA if the settings could not be saved at start-up,
 * or another negative errno.
 */
int max30101_restore(void);

/*
 * Put the sensor in its shutdown mode before the band powers off. Works over
 * I2C even if the Zephyr driver did not start.
 *
 * Returns 0 on success, negative errno on failure.
 */
int max30101_shutdown(void);

#endif /* MAX30101_H */
