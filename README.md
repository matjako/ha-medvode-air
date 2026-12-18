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
- **European Air Quality Index**: the EAQI band (Good to Extremely poor) for PM2.5, PM10 and overall, with an icon per band, ready for tile cards and automations.
- **24-hour averages and the EU limit**: rolling 24-hour means of PM10 and PM2.5, and an on/off sensor for the EU daily PM10 limit.
- **Honest values**: a sensor becomes unavailable when its newest value is more than 3 hours old, so a stalled station is never shown as current. A single failed poll does not hide values that are still recent.
- **English and Slovenian**: names follow the language of your Home Assistant.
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

### Measurements

| Sensor | Unit | Notes |
| --- | --- | --- |
| PM10 | µg/m³ | device class `pm10` |
| PM2.5 | µg/m³ | device class `pm25` |
| Benzene | µg/m³ | |
| Toluene | µg/m³ | |
| Ethylbenzene | µg/m³ | |
| m,p-Xylene | µg/m³ | |
| o-Xylene | µg/m³ | |
| Wind speed | m/s | stays in m/s on metric systems; change it in the entity settings if you prefer |
| Wind direction | ° | averaged as an angle in statistics |

Each shows the newest hourly value, with a `last_update` attribute for the time it was measured.

### Air quality

| Sensor | What it shows |
| --- | --- |
| Air quality index | The worse of the PM2.5 and PM10 bands. Attributes: `dominant_pollutant`, `pm25_level`, `pm10_level`. |
| PM2.5 level, PM10 level | The [European Air Quality Index](https://airindex.eea.europa.eu/AQI) band of the newest hourly value. |
| PM10 24-hour average, PM2.5 24-hour average | Mean of the last 24 hourly values; needs at least 18 of them. |
| PM10 daily limit exceeded | On while the 24-hour PM10 average is above the EU daily limit of 50 µg/m³. The legal limit is for the calendar-day mean; this shows it as it happens. |

The bands use the EEA's 2024 thresholds, in µg/m³:

| Band | PM2.5 | PM10 |
| --- | --- | --- |
| Good | 0–5 | 0–15 |
| Fair | 5–15 | 15–45 |
| Moderate | 15–50 | 45–120 |
| Poor | 50–90 | 120–195 |
| Very poor | 90–140 | 195–270 |
| Extremely poor | 140+ | 270+ |

An automation example:

```yaml
triggers:
  - trigger: state
    entity_id: sensor.medvode_air_quality_station_air_quality_index
    to: [poor, very_poor, extremely_poor]
actions:
  - action: notify.notify
    data:
      message: "Air quality in Medvode is {{ trigger.to_state.state | replace('_', ' ') }}. Close the windows."
```

Entity IDs are made from the names when the integration is first added. If you installed an earlier version, your entity IDs stay as they were.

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
