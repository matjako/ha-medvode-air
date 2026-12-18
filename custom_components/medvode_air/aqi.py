"""European Air Quality Index (EAQI) bands and rolling averages."""

from __future__ import annotations

from datetime import datetime, timedelta

# Band names, best to worst. Used as the states of the enum sensors.
LEVELS: tuple[str, ...] = (
    "good",
    "fair",
    "moderate",
    "poor",
    "very_poor",
    "extremely_poor",
)

# Lower bound of each band in µg/m³ (EEA's 2024 revision of the EAQI,
# aligned with the WHO 2021 guidelines), in the order of LEVELS.
THRESHOLDS: dict[str, tuple[float, ...]] = {
    "pm25": (0, 5, 15, 50, 90, 140),
    "pm10": (0, 15, 45, 120, 195, 270),
}

# EU daily limit value for PM10 (Directive 2008/50/EC), in µg/m³.
PM10_DAILY_LIMIT = 50

# An average needs at least 75% of the hours (EU data capture rule).
MIN_HOURS_FOR_AVERAGE = 18


def level(pollutant: str, value: float | None) -> str | None:
    """Band of a concentration, or None when there is no value."""
    if value is None:
        return None
    band = LEVELS[0]
    for name, lower in zip(LEVELS, THRESHOLDS[pollutant]):
        if value >= lower:
            band = name
    return band


def worst(levels: dict[str, str | None]) -> tuple[str | None, str | None]:
    """The worst band among pollutants, and the pollutant that sets it."""
    known = {p: lvl for p, lvl in levels.items() if lvl is not None}
    if not known:
        return None, None
    pollutant = max(known, key=lambda p: LEVELS.index(known[p]))
    return known[pollutant], pollutant


def rolling_average(
    rows: list[dict], key: str, hours: int = 24
) -> tuple[float | None, int, datetime | None]:
    """Mean of ``key`` over the ``hours`` ending at the newest value.

    Returns (average, number of hours used, start of the newest hour). The
    average is None when fewer than MIN_HOURS_FOR_AVERAGE hours have values.
    """
    values = [(row["t"], row[key]) for row in rows if row.get(key) is not None]
    if not values:
        return None, 0, None
    end = values[-1][0]
    window = [v for t, v in values if t > end - timedelta(hours=hours)]
    if len(window) < MIN_HOURS_FOR_AVERAGE * hours / 24:
        return None, len(window), end
    return sum(window) / len(window), len(window), end
