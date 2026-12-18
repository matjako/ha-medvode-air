from __future__ import annotations

from typing import Final

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import CONCENTRATION_MICROGRAMS_PER_CUBIC_METER, DEGREE, UnitOfSpeed

from . import aqi
from .const import DOMAIN
from .entity import MedvodeEntity

# Wind direction device/state classes were added in Home Assistant 2025.2;
# fall back to a plain measurement on older versions.
_WIND_DIRECTION_DEVICE_CLASS = getattr(SensorDeviceClass, "WIND_DIRECTION", None)
_WIND_DIRECTION_STATE_CLASS = (
    getattr(SensorStateClass, "MEASUREMENT_ANGLE", None)
    if _WIND_DIRECTION_DEVICE_CLASS is not None
    else None
)


def _concentration(key: str, device_class=None) -> SensorEntityDescription:
    return SensorEntityDescription(
        key=key,
        translation_key=key,
        native_unit_of_measurement=CONCENTRATION_MICROGRAMS_PER_CUBIC_METER,
        device_class=device_class,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1 if device_class else 2,
    )


# Measurements from the API. Their hourly values are also imported into
# long-term statistics (see recorder_import.py).
SENSOR_DESCRIPTIONS: Final[tuple[SensorEntityDescription, ...]] = (
    _concentration("pm10", SensorDeviceClass.PM10),
    _concentration("pm25", SensorDeviceClass.PM25),
    _concentration("benzen"),
    _concentration("toulen"),
    _concentration("etil_benzen"),
    _concentration("mp_ksilen"),
    _concentration("o_ksilen"),
    SensorEntityDescription(
        key="hitrost_vetra",
        translation_key="hitrost_vetra",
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
        native_unit_of_measurement=DEGREE,
        device_class=_WIND_DIRECTION_DEVICE_CLASS,
        state_class=_WIND_DIRECTION_STATE_CLASS,
        suggested_display_precision=0,
    ),
)

# European Air Quality Index bands: overall (worst of PM2.5 and PM10) and per
# pollutant, from the newest hourly values.
LEVEL_DESCRIPTIONS: Final[tuple[SensorEntityDescription, ...]] = tuple(
    SensorEntityDescription(
        key=key,
        translation_key=key,
        device_class=SensorDeviceClass.ENUM,
        options=list(aqi.LEVELS),
    )
    for key in ("eaqi", "pm25_level", "pm10_level")
)

# Rolling 24-hour means of the hourly values.
AVERAGE_DESCRIPTIONS: Final[tuple[SensorEntityDescription, ...]] = (
    SensorEntityDescription(
        key="pm10_24h",
        translation_key="pm10_24h",
        native_unit_of_measurement=CONCENTRATION_MICROGRAMS_PER_CUBIC_METER,
        device_class=SensorDeviceClass.PM10,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
    ),
    SensorEntityDescription(
        key="pm25_24h",
        translation_key="pm25_24h",
        native_unit_of_measurement=CONCENTRATION_MICROGRAMS_PER_CUBIC_METER,
        device_class=SensorDeviceClass.PM25,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
    ),
)


async def async_setup_entry(hass, entry, async_add_entities):
    coordinator = hass.data[DOMAIN][entry.entry_id]["coordinator"]

    async_add_entities(
        [
            *(MedvodeSensor(coordinator, entry.entry_id, d) for d in SENSOR_DESCRIPTIONS),
            *(MedvodeLevelSensor(coordinator, entry.entry_id, d) for d in LEVEL_DESCRIPTIONS),
            *(
                MedvodeAverageSensor(coordinator, entry.entry_id, d)
                for d in AVERAGE_DESCRIPTIONS
            ),
        ]
    )


class MedvodeSensor(MedvodeEntity, SensorEntity):
    """A single Medvode measurement (its newest hourly value)."""

    def _is_available(self) -> bool:
        latest = self.latest(self.entity_description.key)
        return latest is not None and self.is_fresh(latest[0])

    @property
    def native_value(self):
        latest = self.latest(self.entity_description.key)
        return latest[1] if latest else None

    @property
    def extra_state_attributes(self):
        latest = self.latest(self.entity_description.key)
        return {"last_update": latest[0].isoformat() if latest else None}


class MedvodeLevelSensor(MedvodeEntity, SensorEntity):
    """EAQI band of PM2.5, PM10, or the worst of both."""

    def _levels(self) -> dict[str, str | None]:
        return {p: aqi.level(p, self.fresh_value(p)) for p in ("pm25", "pm10")}

    def _is_available(self) -> bool:
        return self.native_value is not None

    @property
    def native_value(self) -> str | None:
        key = self.entity_description.key
        levels = self._levels()
        if key == "pm25_level":
            return levels["pm25"]
        if key == "pm10_level":
            return levels["pm10"]
        return aqi.worst(levels)[0]

    @property
    def extra_state_attributes(self):
        if self.entity_description.key != "eaqi":
            return None
        levels = self._levels()
        return {
            "dominant_pollutant": aqi.worst(levels)[1],
            "pm25_level": levels["pm25"],
            "pm10_level": levels["pm10"],
        }


class MedvodeAverageSensor(MedvodeEntity, SensorEntity):
    """Rolling 24-hour mean of PM10 or PM2.5."""

    @property
    def _pollutant(self) -> str:
        return self.entity_description.key.removesuffix("_24h")

    def _average(self):
        return aqi.rolling_average(self.rows, self._pollutant)

    def _is_available(self) -> bool:
        average, _hours, end = self._average()
        return average is not None and self.is_fresh(end)

    @property
    def native_value(self) -> float | None:
        average = self._average()[0]
        return round(average, 2) if average is not None else None

    @property
    def extra_state_attributes(self):
        _average, hours, end = self._average()
        return {"hours": hours, "last_update": end.isoformat() if end else None}
