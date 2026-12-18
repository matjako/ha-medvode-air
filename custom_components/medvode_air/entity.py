"""Base entity for Medvode Air Quality."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import EntityDescription
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import dt as dt_util

from .const import DOMAIN, STALE_AFTER


class MedvodeEntity(CoordinatorEntity):
    """Entity grouped under the Medvode station device.

    An entity stays available while its newest measurement is at most
    STALE_AFTER old, also when a single poll fails (the coordinator keeps the
    last data). It becomes unavailable only once the data is really stale.
    """

    _attr_has_entity_name = True

    def __init__(self, coordinator, entry_id: str, description: EntityDescription) -> None:
        super().__init__(coordinator)
        self.entity_description = description
        self._attr_unique_id = f"{entry_id}_{description.key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry_id)},
            name="Medvode Air Quality Station",
            manufacturer="Municipality of Medvode",
            model="Air Quality Monitor",
            configuration_url="https://medvode.si/objava/1148339",
        )

    @property
    def rows(self) -> list[dict]:
        return self.coordinator.data or []

    def latest(self, key: str) -> tuple[datetime, Any] | None:
        """(timestamp, value) of the newest non-null value of ``key``."""
        for row in reversed(self.rows):
            value = row.get(key)
            if value is not None:
                return row["t"], value
        return None

    @staticmethod
    def is_fresh(t: datetime | None) -> bool:
        return t is not None and dt_util.utcnow() - t <= STALE_AFTER

    def fresh_value(self, key: str) -> Any:
        """Newest value of ``key`` if it is not stale, else None."""
        latest = self.latest(key)
        return latest[1] if latest and self.is_fresh(latest[0]) else None

    @property
    def available(self) -> bool:
        # Deliberately not super().available: a failed poll keeps the last
        # values on screen until they are stale.
        return self._is_available()

    def _is_available(self) -> bool:
        return True
