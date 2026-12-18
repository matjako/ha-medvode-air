# Changelog

## 1.0.1

- New: **Air quality index**, **PM2.5 level** and **PM10 level** sensors with the European Air Quality Index band (Good to Extremely poor) and an icon per band.
- New: **PM10 24-hour average** and **PM2.5 24-hour average** sensors, and a **PM10 daily limit exceeded** binary sensor (EU limit 50 µg/m³).
- Sensors keep their values through a failed poll, and become unavailable only once the newest value is more than 3 hours old. During a longer outage they now also become unavailable as they should.
- Sensor names are in English, and in Slovenian when Home Assistant is set to Slovenian. Existing entity IDs do not change.

## 1.0.0

First public release.

- Sensors for PM10, PM2.5, benzene, toluene, ethylbenzene, m,p-xylene, o-xylene, wind speed and wind direction.
- Downloads the last 7 days (configurable, up to 365) into the sensors' long-term statistics when the integration is added, each value stored for the hour it was measured.
- After setup, polls download only the current day, at 35 minutes past the hour, with up to two retries when the new hour is late.
- Hours missed while Home Assistant was offline are filled on the next start.
- Sensors become unavailable when their newest value is more than 3 hours old.
- UI configuration and options, optional YAML import, diagnostics.
- Ready for the Home Assistant Marketplace: brand icons, `hacs.json`, hassfest and HACS validation.

### Upgrading from the earlier `Medvode-Air-Quality` repository

Install this repository and remove the old one. The domain is still `medvode_air`, so your configuration, entities and history are kept. Older settings are migrated automatically:

- The *Date range (hours)* option becomes *History to download on setup (days)*.
- The separate `medvode_air:*` statistics of the old 3.0.0 are removed; the history now lives in the sensors' own statistics.
- Wind speed goes back to m/s, unless you picked a unit yourself.
