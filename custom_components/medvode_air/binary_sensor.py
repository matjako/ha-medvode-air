"""Binary sensors for Medvode Air Quality."""

from __future__ import annotations

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
    BinarySensorEntityDescription,
)

from . import aqi
from .const import DOMAIN
from .entity import MedvodeEntity

PM10_LIMIT = BinarySensorEntityDescription(
    key="pm10_limit_exceeded",
    translation_key="pm10_limit_exceeded",
    device_class=BinarySensorDeviceClass.PROBLEM,
)


async def async_setup_entry(hass, entry, async_add_entities):
    coordinator = hass.data[DOMAIN][entry.entry_id]["coordinator"]
    async_add_entities([MedvodePm10LimitSensor(coordinator, entry.entry_id, PM10_LIMIT)])


class MedvodePm10LimitSensor(MedvodeEntity, BinarySensorEntity):
    """On while the rolling 24-hour PM10 mean is above the EU daily limit.

    The legal limit applies to the calendar-day mean; the rolling mean shows
    the same thing as it happens.
    """

    def _average(self):
        return aqi.rolling_average(self.rows, "pm10")

    def _is_available(self) -> bool:
        average, _hours, end = self._average()
        return average is not None and self.is_fresh(end)

    @property
    def is_on(self) -> bool | None:
        average = self._average()[0]
        return average > aqi.PM10_DAILY_LIMIT if average is not None else None

    @property
    def extra_state_attributes(self):
        average, hours, _end = self._average()
        return {
            "limit": aqi.PM10_DAILY_LIMIT,
            "average_24h": round(average, 2) if average is not None else None,
            "hours": hours,
        }
