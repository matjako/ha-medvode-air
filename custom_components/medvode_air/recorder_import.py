"""Write Medvode hourly measurements into the sensors' own long-term statistics.

Each hourly value is imported into the statistics of its sensor entity
(e.g. ``sensor.medvode_air_quality_station_pm2_5``) for the hour it was
measured. The sensor's history graph and statistics cards then show the
downloaded history, including days before the integration was installed.
Hours the recorder already compiled from the sensor state are overwritten
with the measured value.
"""

from __future__ import annotations

import logging
from datetime import datetime

from homeassistant.components.recorder import get_instance
from homeassistant.components.recorder.models import StatisticData, StatisticMetaData
from homeassistant.components.recorder.statistics import (
    STATISTIC_UNIT_TO_UNIT_CONVERTER,
    async_import_statistics,
    get_metadata,
)
from homeassistant.components.sensor import SensorEntityDescription
from homeassistant.core import HomeAssistant

from .const import DOMAIN
from .sensor import SENSOR_DESCRIPTIONS

_LOGGER = logging.getLogger(__name__)

try:  # Home Assistant 2025.4+
    from homeassistant.components.recorder.models import StatisticMeanType
except ImportError:  # pragma: no cover - older Home Assistant
    StatisticMeanType = None

try:
    from homeassistant.components.sensor.const import UNIT_CONVERTERS
except ImportError:  # pragma: no cover - older Home Assistant
    UNIT_CONVERTERS = {}

_SUPPORTS_UNIT_CLASS = "unit_class" in getattr(StatisticMetaData, "__annotations__", {})

# Statistics written by version 3.0.0 under their own IDs; replaced by the
# sensors' own statistics and removed once.
LEGACY_STATISTIC_IDS = [f"{DOMAIN}:{d.key}" for d in SENSOR_DESCRIPTIONS]

DESCRIPTIONS = {d.key: d for d in SENSOR_DESCRIPTIONS}


def recorder_available(hass: HomeAssistant) -> bool:
    return "recorder" in hass.config.components


def _is_circular(description: SensorEntityDescription) -> bool:
    """Wind direction is an angle and must be averaged as one."""
    return description.key == "smer_vetra"


def _converter(description: SensorEntityDescription, unit: str | None):
    device_class = description.device_class
    if device_class and (conv := UNIT_CONVERTERS.get(device_class)) and unit in conv.VALID_UNITS:
        return conv
    return STATISTIC_UNIT_TO_UNIT_CONVERTER.get(unit)


def _target_unit(
    hass: HomeAssistant,
    entity_id: str,
    description: SensorEntityDescription,
    existing: StatisticMetaData | None,
) -> tuple[str | None, str | None]:
    """Unit (and unit class) the recorder uses for this entity's statistics."""
    if existing is not None:
        return existing.get("unit_of_measurement"), existing.get("unit_class")
    state = hass.states.get(entity_id)
    unit = (
        state.attributes.get("unit_of_measurement")
        if state is not None
        else description.native_unit_of_measurement
    )
    conv = _converter(description, unit)
    return unit, conv.UNIT_CLASS if conv else None


def _metadata(
    entity_id: str,
    description: SensorEntityDescription,
    unit: str | None,
    unit_class: str | None,
) -> StatisticMetaData:
    metadata: dict = {
        "has_sum": False,
        "name": None,
        "source": "recorder",
        "statistic_id": entity_id,
        "unit_of_measurement": unit,
    }
    if StatisticMeanType is not None:
        metadata["mean_type"] = (
            StatisticMeanType.CIRCULAR if _is_circular(description) else StatisticMeanType.ARITHMETIC
        )
    else:
        metadata["has_mean"] = True
    if _SUPPORTS_UNIT_CLASS:
        metadata["unit_class"] = unit_class
    return metadata  # type: ignore[return-value]


async def async_import_rows(
    hass: HomeAssistant, entity_ids: dict[str, str], rows: list[dict]
) -> None:
    """Import hourly rows into the sensors' statistics (existing hours are replaced)."""
    if not rows or not entity_ids:
        return

    existing = await get_instance(hass).async_add_executor_job(
        lambda: get_metadata(hass, statistic_ids=set(entity_ids.values()))
    )

    for key, entity_id in entity_ids.items():
        description = DESCRIPTIONS[key]
        meta = existing.get(entity_id)
        unit, unit_class = _target_unit(hass, entity_id, description, meta[1] if meta else None)

        native_unit = description.native_unit_of_measurement
        convert = None
        if unit != native_unit:
            conv = _converter(description, native_unit)
            if conv is None or unit not in conv.VALID_UNITS:
                _LOGGER.warning(
                    "Not importing %s statistics: cannot convert %s to %s",
                    entity_id, native_unit, unit,
                )
                continue
            convert = conv.converter_factory(native_unit, unit)

        circular = _is_circular(description)
        statistics: list[StatisticData] = []
        for row in rows:
            value = row.get(key)
            t: datetime = row["t"]
            if value is None or t.minute or t.second or t.microsecond:
                continue
            if convert:
                value = convert(value)
            if circular:
                statistics.append(StatisticData(start=t, mean=value))
            else:
                statistics.append(StatisticData(start=t, mean=value, min=value, max=value))

        if statistics:
            async_import_statistics(
                hass, _metadata(entity_id, description, unit, unit_class), statistics
            )


def async_clear_legacy_statistics(hass: HomeAssistant) -> None:
    """Remove the separate medvode_air:<key> statistics written by 3.0.0."""
    get_instance(hass).async_clear_statistics(LEGACY_STATISTIC_IDS)
