# Run after the app links (validate_config.cmake): a dev StopWatch build's
# signed binary carries the repository's public dev key, and USB-flashing
# it breaks the OTA trust chain. Take it out of the flashable name so
# idf.py flash / flasher_args.json find nothing; the unsigned image stays
# for own-key signing, and tools/stopwatch_ota_guard.py gates the flash.
if(EXISTS "${SIGNED_BIN}")
    file(RENAME "${SIGNED_BIN}" "${SIGNED_BIN}.dev-signed-NOT-FLASHABLE")
    message(STATUS "StopWatch dev build: signed binary renamed to ${SIGNED_BIN}.dev-signed-NOT-FLASHABLE (dev key; sign the unsigned image with the own key, flash through tools/stopwatch_ota_guard.py)")
endif()
