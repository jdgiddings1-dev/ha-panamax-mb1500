"""Constants for the Panamax MB1500 integration."""

from datetime import timedelta

DOMAIN = "panamax_mb1500"
SCAN_INTERVAL = timedelta(seconds=30)
# A single lost reply keeps the last value; after this long it is dropped.
STALE_AFTER = 150
CYCLE_DELAY = 10
BANKS = (1, 2, 3, 4)
