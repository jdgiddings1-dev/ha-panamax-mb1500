"""Constants for the Panamax MB1500 integration."""

from datetime import timedelta

DOMAIN = "panamax_mb1500"
SCAN_INTERVAL = timedelta(seconds=30)
# A single lost reply keeps the last value; after this long it is dropped.
STALE_AFTER = 150
# Seconds a power cycle keeps a bank off. The shortest one leaves time to confirm
# that the bank turned off; the longest is a guard against typing mistakes.
CYCLE_DELAY = 10
MIN_CYCLE_DELAY = 5
MAX_CYCLE_DELAY = 3600
BANKS = (1, 2, 3, 4)
CUTOFF_BANKS = (3, 4)
