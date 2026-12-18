from __future__ import annotations

import asyncio
import logging
import math
import re
from datetime import date, datetime, timedelta, timezone

import aiohttp
import voluptuous as vol

from homeassistant import config_entries
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers import config_validation as cv, entity_registry as er
from homeassistant.helpers.event import async_track_point_in_utc_time
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from . import recorder_import
from .const import (
    API_ENDPOINT,
    API_TIMEZONE,
    CONF_DATE_RANGE_HOURS,
    CONF_HISTORY_DAYS,
    CONF_SCAN_INTERVAL,
    DEFAULT_HISTORY_DAYS,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    MAX_CHUNK_DAYS,
    MAX_HISTORY_DAYS,
    MAX_RETRIES,
    MIN_HISTORY_DAYS,
    MIN_SCAN_INTERVAL,
    PLATFORMS,
    POLL_OFFSET,
    REQUEST_TIMEOUT,
    RETRY_DELAY,
)

_LOGGER = logging.getLogger(__name__)

MEASUREMENT_KEYS = (
    "pm10",
    "pm25",
    "benzen",
    "toulen",
    "etil_benzen",
    "mp_ksilen",
    "o_ksilen",
    "hitrost_vetra",
    "smer_vetra",
)

# Optional YAML (imported into a config entry). date_range_hours is the
# pre-1.0 option and is converted to history_days.
CONFIG_SCHEMA = vol.Schema(
    {
        DOMAIN: vol.Schema(
            {
                vol.Optional(CONF_SCAN_INTERVAL): cv.positive_int,
                vol.Optional(CONF_HISTORY_DAYS): cv.positive_int,
                vol.Optional(CONF_DATE_RANGE_HOURS): cv.positive_int,
            }
        )
    },
    extra=vol.ALLOW_EXTRA,
)

_MS_DATE_RE = re.compile(r"/Date\((-?\d+)([+\-]\d{4})?\)/")
_EPOCH = datetime(1970, 1, 1)


def history_days_from_hours(hours) -> int:
    """Convert the legacy date range (hours) to history days."""
    try:
        days = math.ceil(int(hours) / 24)
    except (TypeError, ValueError):
        return DEFAULT_HISTORY_DAYS
    return min(MAX_HISTORY_DAYS, max(DEFAULT_HISTORY_DAYS, days))


async def async_setup(hass: HomeAssistant, config: dict):
    """Set up the Medvode Air integration from YAML."""
    hass.data.setdefault(DOMAIN, {})

    if DOMAIN in config and not hass.config_entries.async_entries(DOMAIN):
        hass.async_create_task(
            hass.config_entries.flow.async_init(
                DOMAIN,
                context={"source": config_entries.SOURCE_IMPORT},
                data=config[DOMAIN],
            )
        )

    return True


async def async_migrate_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Migrate version 1 entries (date_range_hours) to version 2 (history_days)."""
    if entry.version == 1:

        def _migrate(values: dict) -> dict:
            values = dict(values)
            if CONF_DATE_RANGE_HOURS in values:
                values[CONF_HISTORY_DAYS] = history_days_from_hours(
                    values.pop(CONF_DATE_RANGE_HOURS)
                )
            return values

        data = _migrate(entry.data)
        data.setdefault(CONF_HISTORY_DAYS, DEFAULT_HISTORY_DAYS)
        hass.config_entries.async_update_entry(
            entry, data=data, options=_migrate(entry.options), version=2
        )
        _LOGGER.debug("Migrated Medvode Air config entry to version 2")

    if entry.version == 2:
        # 3.0.0 wrote separate medvode_air:<key> statistics; the history now
        # goes into the sensors' own statistics instead.
        if recorder_import.recorder_available(hass):
            recorder_import.async_clear_legacy_statistics(hass)
        # 3.0.0 let wind speed follow the unit system (km/h on metric).
        # Re-apply the suggested unit (m/s); a unit the user picked still wins.
        registry = er.async_get(hass)
        if entity_id := registry.async_get_entity_id(
            "sensor", DOMAIN, f"{entry.entry_id}_hitrost_vetra"
        ):
            private = dict(registry.async_get(entity_id).options.get("sensor.private", {}))
            private["refresh_initial_entity_options"] = True
            registry.async_update_entity_options(entity_id, "sensor.private", private)
        hass.config_entries.async_update_entry(entry, version=3)
        _LOGGER.debug("Migrated Medvode Air config entry to version 3")

    return entry.version <= 3


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry):
    """Set up Medvode Air from a config entry."""
    hass.data.setdefault(DOMAIN, {})
    settings = {**entry.data, **entry.options}

    coordinator = MedvodeDataUpdateCoordinator(
        hass,
        entry_id=entry.entry_id,
        scan_interval=max(
            MIN_SCAN_INTERVAL, int(settings.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL))
        ),
        history_days=min(
            MAX_HISTORY_DAYS,
            max(MIN_HISTORY_DAYS, int(settings.get(CONF_HISTORY_DAYS, DEFAULT_HISTORY_DAYS))),
        ),
        session=async_get_clientsession(hass),
    )

    await coordinator.async_load_store()
    await coordinator.async_config_entry_first_refresh()

    hass.data[DOMAIN][entry.entry_id] = {
        "coordinator": coordinator,
    }

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(async_update_listener))

    # The sensor entities exist now, so their statistics can be written.
    # Download the history in the background so setup is not delayed.
    coordinator.async_set_entity_ids()
    entry.async_on_unload(coordinator.async_stop_polling)
    if coordinator.needs_history or coordinator.has_gap:
        entry.async_create_background_task(
            hass, coordinator.async_refresh(), f"{DOMAIN} history download"
        )
    coordinator.async_start_polling()

    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry):
    """Unload a Medvode Air config entry."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        hass.data[DOMAIN].pop(entry.entry_id, None)
    return unload_ok


async def async_remove_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Forget the download state when the integration is removed."""
    await MedvodeDataUpdateCoordinator.store_for(hass, entry.entry_id).async_remove()


async def async_update_listener(hass: HomeAssistant, entry: ConfigEntry):
    """Handle options update."""
    await hass.config_entries.async_reload(entry.entry_id)


def next_poll_time(now: datetime, interval: int) -> datetime:
    """Next time that is POLL_OFFSET past the hour, stepping by ``interval``.

    With the default hourly interval this is hh:35 every hour; shorter
    intervals keep the same phase (e.g. 15 min -> :05, :20, :35, :50).
    """
    offset = POLL_OFFSET % interval
    ts = now.timestamp()
    steps = math.floor((ts - offset) / interval) + 1
    return datetime.fromtimestamp(steps * interval + offset, tz=timezone.utc)


class MedvodeDataUpdateCoordinator(DataUpdateCoordinator[list[dict]]):
    """Coordinator fetching Medvode Air measurements.

    Once after setup (and again if ``history_days`` is raised) it downloads
    the last ``history_days`` days and writes them into the sensors' own
    long-term statistics. After that each poll only downloads the current day
    (plus the previous day right after midnight) for the newest hourly values.
    Gaps while Home Assistant was offline are filled on the next start.
    """

    def __init__(
        self,
        hass: HomeAssistant,
        *,
        entry_id: str,
        scan_interval: int,
        history_days: int,
        session: aiohttp.ClientSession,
    ):
        # Polling is scheduled by async_start_polling (aligned to the hour),
        # not by DataUpdateCoordinator's fixed interval.
        super().__init__(hass, _LOGGER, name=DOMAIN, update_interval=None)
        self._entry_id = entry_id
        self._session = session
        self._scan_interval = scan_interval
        self._history_days = history_days
        self._tz = dt_util.get_time_zone(API_TIMEZONE)
        self._store = self.store_for(hass, entry_id)
        self._stored: dict = {}
        self._entity_ids: dict[str, str] = {}
        self._recent: dict[datetime, dict] = {}
        self._retries = 0
        self._unsub_poll: CALLBACK_TYPE | None = None
        self._update_lock = asyncio.Lock()

    @staticmethod
    def store_for(hass: HomeAssistant, entry_id: str) -> Store:
        return Store(hass, 1, f"{DOMAIN}.{entry_id}")

    async def async_load_store(self) -> None:
        self._stored = await self._store.async_load() or {}

    @callback
    def async_set_entity_ids(self) -> None:
        """Look up the sensor entity IDs whose statistics receive the history."""
        from .sensor import SENSOR_DESCRIPTIONS

        registry = er.async_get(self.hass)
        self._entity_ids = {
            d.key: entity_id
            for d in SENSOR_DESCRIPTIONS
            if (
                entity_id := registry.async_get_entity_id(
                    "sensor", DOMAIN, f"{self._entry_id}_{d.key}"
                )
            )
        }

    @property
    def _import_enabled(self) -> bool:
        return bool(self._entity_ids) and recorder_import.recorder_available(self.hass)

    @property
    def needs_history(self) -> bool:
        """True if the history download has not been done for the current settings."""
        return (
            self._import_enabled
            and self._history_days > 0
            and self._stored.get("history_days", 0) < self._history_days
        )

    @property
    def has_gap(self) -> bool:
        """True if hours before yesterday are missing since the last import."""
        if not self._import_enabled or not (last := self._stored.get("last_import")):
            return False
        today = self._local_date(dt_util.utcnow())
        return self._local_date(dt_util.parse_datetime(last)) < today - timedelta(days=1)

    # ------------------------------------------------------------ scheduling

    @callback
    def async_start_polling(self) -> None:
        self._schedule_poll(next_poll_time(dt_util.utcnow(), self._scan_interval))

    @callback
    def async_stop_polling(self) -> None:
        if self._unsub_poll:
            self._unsub_poll()
            self._unsub_poll = None

    @callback
    def _schedule_poll(self, when: datetime) -> None:
        self.async_stop_polling()
        self._unsub_poll = async_track_point_in_utc_time(self.hass, self._async_poll, when)

    async def _async_poll(self, now: datetime) -> None:
        self._unsub_poll = None
        try:
            await self.async_refresh()
            if not self.last_update_success:
                # DataUpdateCoordinator notifies entities only on the first
                # failure in a row. Notify on every failed poll so entities
                # re-check whether their (kept) values have become stale.
                self.async_update_listeners()
        finally:
            next_regular = next_poll_time(dt_util.utcnow(), self._scan_interval)
            if self._latest_hour_missing() and self._retries < MAX_RETRIES:
                self._retries += 1
                when = min(next_regular, dt_util.utcnow() + RETRY_DELAY)
                _LOGGER.debug("Latest hour not published yet, retrying at %s", when)
            else:
                self._retries = 0
                when = next_regular
            self._schedule_poll(when)

    def _latest_hour_missing(self) -> bool:
        """True if the hour that should be published by now is not in the data."""
        expected = (dt_util.utcnow() - timedelta(seconds=POLL_OFFSET)).replace(
            minute=0, second=0, microsecond=0
        ) - timedelta(hours=1)
        latest = self.data[-1]["t"] if self.data else None
        return latest is None or latest < expected

    # ------------------------------------------------------------- fetching

    def _local_date(self, t: datetime) -> date:
        return t.astimezone(self._tz).date()

    async def _async_update_data(self) -> list[dict]:
        # The background history download and a scheduled poll must not overlap.
        async with self._update_lock:
            return await self._async_update_locked()

    async def _async_update_locked(self) -> list[dict]:
        today = self._local_date(dt_util.utcnow())

        # Newest values: from the day of the newest known row (normally just
        # today; yesterday as well right after midnight or at startup).
        fetch_from = (
            self._local_date(max(self._recent)) if self._recent else today - timedelta(days=1)
        )

        history = self.needs_history
        if self._import_enabled and self._history_days > 0:
            if history:
                fetch_from = today - timedelta(days=self._history_days)
            elif last := self._stored.get("last_import"):
                # Fill hours missed while Home Assistant was not running.
                gap_from = self._local_date(dt_util.parse_datetime(last))
                fetch_from = min(
                    fetch_from, max(gap_from, today - timedelta(days=self._history_days))
                )

        rows = await self._async_fetch_range(fetch_from, today)

        if self._import_enabled and rows:
            try:
                await recorder_import.async_import_rows(self.hass, self._entity_ids, rows)
            except Exception:  # never let statistics break the sensors
                _LOGGER.exception("Failed to import Medvode statistics")
            else:
                if history:
                    _LOGGER.info(
                        "Imported %s hours of Medvode history (%s days)",
                        len(rows), self._history_days,
                    )
                    self._stored["history_days"] = self._history_days
                self._stored["last_import"] = rows[-1]["t"].isoformat()
                await self._store.async_save(self._stored)

        # Keep the last two local days for the sensors.
        self._recent.update({row["t"]: row for row in rows})
        keep_from = datetime.combine(today - timedelta(days=1), datetime.min.time(), self._tz)
        self._recent = {t: row for t, row in self._recent.items() if t >= keep_from}
        return [self._recent[t] for t in sorted(self._recent)]

    async def _async_fetch_range(self, first_day: date, last_day: date) -> list[dict]:
        fetched: list[dict] = []
        chunk_start = first_day
        while chunk_start <= last_day:
            chunk_end = min(chunk_start + timedelta(days=MAX_CHUNK_DAYS - 1), last_day)
            fetched.extend(await self._async_fetch_chunk(chunk_start, chunk_end))
            chunk_start = chunk_end + timedelta(days=1)
        parsed = self._parse_rows(fetched)
        return [parsed[t] for t in sorted(parsed)]

    async def _async_fetch_chunk(self, date_from: date, date_to: date) -> list[dict]:
        params = {
            "dateFrom": date_from.strftime("%d.%m.%Y"),
            "dateTo": date_to.strftime("%d.%m.%Y"),
        }
        _LOGGER.debug("Requesting Medvode data %s - %s", params["dateFrom"], params["dateTo"])

        try:
            async with self._session.get(
                API_ENDPOINT,
                params=params,
                timeout=aiohttp.ClientTimeout(total=REQUEST_TIMEOUT),
            ) as resp:
                if resp.status != 200:
                    raise UpdateFailed(f"HTTP {resp.status} from Medvode API")
                payload = await resp.json(content_type=None)
        except (aiohttp.ClientError, asyncio.TimeoutError) as err:
            raise UpdateFailed(f"Error communicating with Medvode API: {err}") from err
        except ValueError as err:
            raise UpdateFailed(f"Invalid JSON from Medvode API: {err}") from err

        if not isinstance(payload, dict) or payload.get("ok") is False:
            error = payload.get("error") if isinstance(payload, dict) else None
            raise UpdateFailed(error or "Invalid Medvode API response")

        rows = payload.get("rows") or []
        if not isinstance(rows, list):
            raise UpdateFailed("Invalid Medvode API response: rows is not a list")
        return rows

    def _parse_rows(self, rows: list[dict]) -> dict[datetime, dict]:
        parsed: dict[datetime, dict] = {}
        for row in rows:
            if not isinstance(row, dict):
                continue
            t = self._parse_timestamp(row.get("cas_meritve"))
            if t is None:
                continue
            parsed[t] = {"t": t, **{key: row.get(key) for key in MEASUREMENT_KEYS}}
        return parsed

    def _parse_timestamp(self, value) -> datetime | None:
        """Parse an API timestamp into an aware UTC datetime."""
        if value is None:
            return None

        match = _MS_DATE_RE.search(str(value))
        if match:
            ms = int(match.group(1))
            offset = match.group(2)
            if offset:
                # Explicit offset: same interpretation as the medvode.si chart.
                sign = -1 if offset[0] == "-" else 1
                offset_ms = sign * (int(offset[1:3]) * 60 + int(offset[3:5])) * 60000
                return datetime.fromtimestamp((ms - offset_ms) / 1000, tz=timezone.utc)
            # No offset: the clock value is local time encoded as if UTC.
            local = (_EPOCH + timedelta(milliseconds=ms)).replace(tzinfo=self._tz)
            return local.astimezone(timezone.utc)

        try:
            parsed = datetime.fromisoformat(str(value))
        except ValueError:
            return None
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=self._tz)
        return parsed.astimezone(timezone.utc)
