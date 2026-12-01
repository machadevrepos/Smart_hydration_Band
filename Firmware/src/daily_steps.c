#include <zephyr/kernel.h>
#include <zephyr/linker/section_tags.h>
#include <zephyr/logging/log.h>
#include <zephyr/sys/printk.h>

#include "daily_steps.h"
#include "storage.h"
#include "wall_clock.h"

LOG_MODULE_REGISTER(daily_steps, LOG_LEVEL_INF);

/*
 * Today's steps are the steps of `day` counted before this boot (or before the
 * day began in this boot), offset, plus the step counter's growth since
 * day_start:
 *
 *   steps today = offset + (total - day_start)
 *
 * After a power-on the saved {day, steps} gives offset, and day_start is 0 (the
 * step counter starts at 0). The day is only a guess until the app sets the
 * time: when it does, a saved day other than today means the saved steps are
 * an earlier day's, and today is what was counted since power-on. Once the
 * time is known, local midnight starts a new day from 0.
 *
 * Saved to flash ("umbra/steps_day") on its own low-priority thread, at most
 * once a SAVE_PERIOD_MS and only when the count or day changed, at once at
 * midnight, and before a low-battery switch-off. Turning the band off with its
 * switch loses at most the last minute.
 */

#define STORAGE_KEY    "steps_day"
#define SAVE_PERIOD_MS (60 * 1000)
/* Settings saves go deeper than the data log's raw NVS writes (1024 there). */
#define SAVER_STACK    1536
#define SAVER_PRIO     10

/* What is saved. day is the local day number (wall_clock_local_day()), 0 if not known. */
struct saved_count {
	uint32_t day;
	uint32_t steps;
};

/* Main loop only. Nothing is saved before init (a band without a step counter). */
static bool started;
static uint32_t day;
static bool day_confirmed;
static uint32_t offset;
static uint32_t day_start;
static uint32_t today_steps;
static struct saved_count last_saved;
static int64_t last_save_ms;

/* The count waiting for the saver thread. */
static struct k_spinlock pending_lock;
static struct saved_count pending;
static K_SEM_DEFINE(save_sem, 0, 1);

/*
 * The state kept in RAM that start-up does not clear, so a watchdog reset
 * carries on exactly (the step counter's total is kept the same way).
 */
struct kept_state {
	uint32_t magic;
	uint32_t day;
	uint32_t offset;
	uint32_t day_start;
	uint32_t confirmed;
	uint32_t check;
};

#define KEPT_MAGIC 0xda170001U

static __noinit struct kept_state kept;

static uint32_t kept_check(const struct kept_state *k)
{
	return ~(k->day ^ k->offset ^ k->day_start ^ k->confirmed);
}

static void keep(void)
{
	kept.magic = 0U;
	kept.day = day;
	kept.offset = offset;
	kept.day_start = day_start;
	kept.confirmed = day_confirmed ? 1U : 0U;
	kept.check = kept_check(&kept);
	kept.magic = KEPT_MAGIC;
}

static void saver_thread(void *p1, void *p2, void *p3)
{
	ARG_UNUSED(p1);
	ARG_UNUSED(p2);
	ARG_UNUSED(p3);

	for (;;) {
		struct saved_count copy;

		(void)k_sem_take(&save_sem, K_FOREVER);

		k_spinlock_key_t key = k_spin_lock(&pending_lock);

		copy = pending;
		k_spin_unlock(&pending_lock, key);

		int ret = storage_save(STORAGE_KEY, &copy, sizeof(copy));

		if (ret < 0) {
			LOG_WRN("Steps today not saved (%d)", ret);
		}
	}
}

K_THREAD_DEFINE(daily_steps_saver, SAVER_STACK, saver_thread, NULL, NULL, NULL, SAVER_PRIO, 0,
		0);

static void request_save(int64_t now)
{
	k_spinlock_key_t key = k_spin_lock(&pending_lock);

	pending.day = day;
	pending.steps = today_steps;
	k_spin_unlock(&pending_lock, key);

	last_saved.day = day;
	last_saved.steps = today_steps;
	last_save_ms = now;
	k_sem_give(&save_sem);
}

void daily_steps_init(bool try_restore)
{
	if (try_restore && kept.magic == KEPT_MAGIC && kept.check == kept_check(&kept)) {
		day = kept.day;
		offset = kept.offset;
		day_start = kept.day_start;
		day_confirmed = kept.confirmed != 0U;
	} else {
		struct saved_count saved;

		if (storage_load(STORAGE_KEY, &saved, sizeof(saved)) == 0) {
			day = saved.day;
			offset = saved.steps;
		} else {
			day = 0U;
			offset = 0U;
		}
		day_start = 0U;
		day_confirmed = false;
	}

	started = true;
	today_steps = offset;
	last_saved.day = day;
	last_saved.steps = offset;
	last_save_ms = k_uptime_get();
	keep();

	printk("  steps today: %u carried over%s\n", offset,
	       day_confirmed ? "" : ", day checked when the app sets the time");
}

uint32_t daily_steps_update(uint32_t total)
{
	int64_t now = k_uptime_get();
	uint32_t today;
	bool save_now = false;

	if (!started) {
		return total;
	}

	/* The total only grows; anything else would make the count jump. */
	if (total < day_start) {
		day_start = total;
	}

	if (wall_clock_local_day(&today)) {
		if (!day_confirmed) {
			day_confirmed = true;
			if (day != 0U && day != today) {
				/* The saved steps are an earlier day's: today began with this boot. */
				printk("  steps today: saved count was another day's, now %u\n", total);
				offset = 0U;
				day_start = 0U;
				save_now = true;
			}
			day = today;
		} else if (today != day) {
			/* Local midnight (or the app moved the clock to another day). */
			printk("  steps today: new day, %u yesterday, from 0\n", today_steps);
			day = today;
			offset = 0U;
			day_start = total;
			save_now = true;
		}
	}

	today_steps = offset + (total - day_start);
	keep();

	if (save_now || ((today_steps != last_saved.steps || day != last_saved.day) &&
			 now - last_save_ms >= SAVE_PERIOD_MS)) {
		request_save(now);
	}

	return today_steps;
}

void daily_steps_flush(void)
{
	struct saved_count copy = {.day = day, .steps = today_steps};

	if (!started) {
		return;
	}
	if (storage_save(STORAGE_KEY, &copy, sizeof(copy)) < 0) {
		LOG_WRN("Steps today not saved before power-off");
	}
}
