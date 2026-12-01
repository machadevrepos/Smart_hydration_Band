#ifndef DAILY_STEPS_H
#define DAILY_STEPS_H

#include <stdbool.h>
#include <stdint.h>

/*
 * Steps today: from local midnight to local midnight, the count the app shows.
 * Kept in flash through power-off, and reset at midnight. The band has no
 * battery-backed clock, so midnight is known only once the app has set the time
 * since power-on; until then the count carries on from the saved one.
 */

/*
 * Load the saved count. With try_restore (only after a reset that kept RAM)
 * the exact state from before the reset is resumed if a valid copy was kept.
 * Call after storage_init() and step_counter_init().
 */
void daily_steps_init(bool try_restore);

/*
 * Once a second, with the step counter's total since power-up (which only
 * grows). Handles midnight and saves to flash when due.
 *
 * Returns the steps taken today.
 */
uint32_t daily_steps_update(uint32_t total_steps);

/* Save the count now and wait for it. Before powering off. Does nothing before init. */
void daily_steps_flush(void);

#endif /* DAILY_STEPS_H */
