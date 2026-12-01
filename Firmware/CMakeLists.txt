cmake_minimum_required(VERSION 3.20.0)

# Raw recording build (README, "Raw recordings"): add -- -DAPP_RAW_STREAM=1 to
# west build. It switches APP_RAW_STREAM on and adds raw.conf for the larger
# log and RTT buffers. Off by default; build pristine (-p always) to go back.
if(APP_RAW_STREAM)
  list(APPEND EXTRA_CONF_FILE ${CMAKE_CURRENT_LIST_DIR}/raw.conf)
endif()

find_package(Zephyr REQUIRED HINTS $ENV{ZEPHYR_BASE})
project(smart_hydration_band)

if(APP_RAW_STREAM)
  target_compile_definitions(app PRIVATE APP_RAW_STREAM=1)
endif()
# Test builds only: -DAPP_SPO2_BENCH_MODE=1 (include/app_config.h).
if(APP_SPO2_BENCH_MODE)
  target_compile_definitions(app PRIVATE APP_SPO2_BENCH_MODE=1)
endif()

target_include_directories(app PRIVATE
  include
  # Bosch's BMI270 firmware blob, used by src/step_counter.c.
  ${ZEPHYR_BASE}/drivers/sensor/bosch/bmi270
)

target_sources(app PRIVATE
  src/main.c
  src/max30101.c
  src/heart_rate.c
  src/step_counter.c
  src/status_led.c
  src/button.c
  src/haptic.c
  src/band_mode.c
  src/ble_service.c
  src/battery.c
  src/watchdog.c
  src/storage.c
  src/wall_clock.c
  src/data_log.c
  src/spo2.c
  src/daily_steps.c
)
