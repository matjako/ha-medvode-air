from __future__ import annotations

from datetime import datetime
from typing import Any, Final

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import CONCENTRATION_MICROGRAMS_PER_CUBIC_METER, DEGREE, UnitOfSpeed
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import dt as dt_util

from .const import DOMAIN, STALE_AFTER

# Wind direction device/state classes were added in Home Assistant 2025.2;
# fall back to a plain measurement on older versions.
_WIND_DIRECTION_DEVICE_CLASS = getattr(SensorDeviceClass, "WIND_DIRECTION", None)
_WIND_DIRECTION_STATE_CLASS = (
    getattr(SensorStateClass, "MEASUREMENT_ANGLE", None)
    if _WIND_DIRECTION_DEVICE_CLASS is not None
    else None
)


def _concentration(key: str, name: str, device_class=None) -> SensorEntityDescription:
    return SensorEntityDescription(
        key=key,
        translation_key=key,
        name=name,
        native_unit_of_measurement=CONCENTRATION_MICROGRAMS_PER_CUBIC_METER,
        device_class=device_class,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1 if device_class else 2,
    )


SENSOR_DESCRIPTIONS: Final[tuple[SensorEntityDescription, ...]] = (
    _concentration("pm10", "PM10", SensorDeviceClass.PM10),
    _concentration("pm25", "PM2.5", SensorDeviceClass.PM25),
    _concentration("benzen", "Benzen"),
    _concentration("toulen", "Toluen"),
    _concentration("etil_benzen", "Etilbenzen"),
    _concentration("mp_ksilen", "M&P Ksilen"),
    _concentration("o_ksilen", "O Ksilen"),
    SensorEntityDescription(
        key="hitrost_vetra",
        translation_key="hitrost_vetra",
        name="Hitrost vetra",
        native_unit_of_measurement=UnitOfSpeed.METERS_PER_SECOND,
        # Keep m/s instead of the unit system's default (km/h on metric).
        suggested_unit_of_measurement=UnitOfSpeed.METERS_PER_SECOND,
        device_class=SensorDeviceClass.WIND_SPEED,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
    ),
    SensorEntityDescription(
        key="smer_vetra",
        translation_key="smer_vetra",
        name="Smer vetra",
        native_unit_of_measurement=DEGREE,
        device_class=_WIND_DIRECTION_DEVICE_CLASS,
        state_class=_WIND_DIRECTION_STATE_CLASS,
        suggested_display_precision=0,
    ),
)


async def async_setup_entry(hass, entry, async_add_entities):
    coordinator = hass.data[DOMAIN][entry.entry_id]["coordinator"]

    async_add_entities(
        MedvodeSensor(coordinator, entry.entry_id, description)
        for description in SENSOR_DESCRIPTIONS
    )


class MedvodeSensor(CoordinatorEntity, SensorEntity):
    """Representation of a single Medvode measurement."""

    _attr_has_entity_name = True

    def __init__(self, coordinator, entry_id, description: SensorEntityDescription):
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

    def _latest(self) -> tuple[datetime, Any] | None:
        """Return (timestamp, value) of the newest non-null value for this sensor."""
        for row in reversed(self.coordinator.data or []):
            value = row.get(self.entity_description.key)
            if value is not None:
                return row["t"], value
        return None

    @property
    def available(self) -> bool:
        if not super().available:
            return False
        latest = self._latest()
        return latest is not None and dt_util.utcnow() - latest[0] <= STALE_AFTER

    @property
    def native_value(self):
        latest = self._latest()
        return latest[1] if latest else None

    @property
    def extra_state_attributes(self):
        latest = self._latest()
        return {"last_update": latest[0].isoformat() if latest else None}
