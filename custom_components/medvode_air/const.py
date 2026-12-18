from datetime import timedelta

DOMAIN = "medvode_air"
NAME = "Medvode Air Quality"
API_ENDPOINT = "https://medvode.si/MedvodeAir/historic"

# The API encodes timestamps as /Date(ms)/ without an offset, but the clock
# value is local Slovenian time (dateFrom/dateTo day boundaries line up with
# 00:00-23:00 of the encoded time). Both request dates and parsed timestamps
# are therefore handled in this zone. Each row is the average of the hour that
# starts at its timestamp.
API_TIMEZONE = "Europe/Ljubljana"

CONF_SCAN_INTERVAL = "scan_interval"
CONF_HISTORY_DAYS = "history_days"
# Legacy option (config entry version 1 / YAML), migrated to CONF_HISTORY_DAYS.
CONF_DATE_RANGE_HOURS = "date_range_hours"

DEFAULT_SCAN_INTERVAL = 3600  # seconds
MIN_SCAN_INTERVAL = 300

DEFAULT_HISTORY_DAYS = 7
MIN_HISTORY_DAYS = 0
MAX_HISTORY_DAYS = 365

# New hourly values are published within ~30 minutes after the hour ends, so
# polls are aligned to this many seconds past the hour (in multiples of the
# scan interval).
POLL_OFFSET = 35 * 60
# If a poll does not yet contain the previous hour, retry this soon, this often.
RETRY_DELAY = timedelta(minutes=10)
MAX_RETRIES = 2

MAX_CHUNK_DAYS = 30
REQUEST_TIMEOUT = 30  # seconds

# A sensor becomes unavailable when its newest value is older than this.
STALE_AFTER = timedelta(hours=3)

PLATFORMS = ["binary_sensor", "sensor"]
