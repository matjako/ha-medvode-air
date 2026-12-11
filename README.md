# Medvode Air Quality for Home Assistant

[![Validate](https://github.com/matjako/ha-medvode-air/actions/workflows/validate.yaml/badge.svg)](https://github.com/matjako/ha-medvode-air/actions/workflows/validate.yaml)
[![hassfest](https://github.com/matjako/ha-medvode-air/actions/workflows/hassfest.yaml/badge.svg)](https://github.com/matjako/ha-medvode-air/actions/workflows/hassfest.yaml)
[![Tests](https://github.com/matjako/ha-medvode-air/actions/workflows/tests.yaml/badge.svg)](https://github.com/matjako/ha-medvode-air/actions/workflows/tests.yaml)

Brings the air quality measurements of the Municipality of Medvode (Slovenia) into Home Assistant: particulate matter (PM10, PM2.5), BTX gases (benzene, toluene, ethylbenzene, xylenes) and wind.

> **Slovensko:** Integracija za Home Assistant, ki prikazuje meritve kakovosti zraka Občine Medvode (PM10, PM2,5, BTX in veter) kot senzorje, skupaj z urno zgodovino.

This is a community project. It is not made by or affiliated with the Municipality of Medvode. The data comes from the public measurements published on [medvode.si](https://medvode.si/objava/1148339).

## Features

- **Sensors** for PM10, PM2.5, benzene, toluene, ethylbenzene, m,p-xylene, o-xylene, wind speed and wind direction, grouped under one device.
- **History from day one**: when you add the integration it downloads the last days of hourly measurements (7 by default) into the sensors' history, so graphs start filled instead of empty.
- **Accurate hourly statistics**: every hourly value is stored for the hour it was measured, so graphs match the municipality's website hour for hour.
- **Light on the municipality's server**: after setup each poll downloads only the current day. Polls run at 35 minutes past the hour, shortly after new values are published, and retry twice if the new hour is late.
- **Fills gaps**: hours missed while Home Assistant was offline are downloaded on the next start.
- **Honest values**: a sensor becomes unavailable when its newest value is more than 3 hours old, so a stalled station is never shown as current.
- Set up in the UI, with diagnostics for bug reports.

## Installation

### Marketplace (Home Assistant 2026.11 and newer)

[![Open your Home Assistant instance and open this repository in the Marketplace.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=matjako&repository=ha-medvode-air&category=integration)

1. Click the button above, or open **Marketplace** in Home Assistant and search for **Medvode Air Quality**.
2. Install it. No restart is needed for a first install.
3. Add the integration (see [Configuration](#configuration)).

On Home Assistant before 2026.11 the same button opens HACS.

### Manual

1. Download the [latest release](https://github.com/matjako/ha-medvode-air/releases/latest).
2. Copy `custom_components/medvode_air/` into the `custom_components/` folder of your Home Assistant configuration.
3. Restart Home Assistant.

## Configuration

[![Open your Home Assistant instance and start setting up Medvode Air Quality.](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=medvode_air)

Go to **Settings → Devices & services → Add integration** and pick **Medvode Air Quality**.

| Option | Default | What it does |
| --- | --- | --- |
| Scan interval (seconds) | 3600 | How often to poll, at least 300. Polls are aligned to 35 minutes past the hour, so 900 polls at :05, :20, :35 and :50. |
| History to download on setup (days) | 7 | Days of hourly values downloaded into the sensors' history when the integration is added, and again if you raise the value. 0 turns it off. Maximum 365. |

Both can be changed later with **Configure** on the integration, without a restart.

## Sensors

| Sensor | Unit | Notes |
| --- | --- | --- |
| PM10 | µg/m³ | device class `pm10` |
| PM2.5 | µg/m³ | device class `pm25` |
| Benzen (benzene) | µg/m³ | |
| Toluen (toluene) | µg/m³ | |
| Etilbenzen (ethylbenzene) | µg/m³ | |
| M&P Ksilen (m,p-xylene) | µg/m³ | |
| O Ksilen (o-xylene) | µg/m³ | |
| Hitrost vetra (wind speed) | m/s | stays in m/s on metric systems; change it in the entity settings if you prefer |
| Smer vetra (wind direction) | ° | averaged as an angle in statistics |

Every sensor has a `last_update` attribute with the time of the measurement it shows.

## History and statistics

The downloaded hourly values are written into each sensor's own long-term statistics, for the hour they were measured. Use a **Statistic graph** card to see them, including the days before you installed the integration. The history graph shows them for periods where the sensor has no recorded states of its own. This needs the `recorder` integration, which Home Assistant enables by default.

## How the data is read

The integration reads `https://medvode.si/MedvodeAir/historic`, the same source as the charts on the municipality's website. Each value is the average of the hour that starts at its timestamp. The API sends timestamps without a timezone; they are read as Slovenian local time.

## Troubleshooting

- **Sensors are unavailable**: the station has not published a value for more than 3 hours, or the website is unreachable. Check **Settings → System → Logs**.
- **A bug?** Download the diagnostics (integration menu → **Download diagnostics**) and attach them to an [issue](https://github.com/matjako/ha-medvode-air/issues).

## Development

```sh
pip install -r requirements_test.txt
pytest
```

Tests use [pytest-homeassistant](https://contributors.home-assistant.io/marketplace/guides/testing/) and a recorded API response in `tests/fixtures/`.

## License

[MIT](LICENSE)
