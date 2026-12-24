/* Local OTA config. NO credentials here, ever. Off until the setup wizard turns
 * it on (stopwatch_user_config.h). Trust, when on = stock public CA bundle + this
 * exact built-in hostname + strict manifest (SHA-256/size/board/strictly newer) +
 * your own app-signing key, verified by esp_ota_end(). */
#pragma once
#include "stopwatch_user_config.h"
#define SW_OTA_ENABLED SW_USER_OTA_ENABLED
#define SW_OTA_GATEWAY_HOST SW_USER_OTA_HOST
#define SW_OTA_GATEWAY_PORT 443u
#define SW_OTA_EXPECTED_BOARD "m5stack_stopwatch"
