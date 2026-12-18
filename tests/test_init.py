"""Tests for the Medvode Air Quality integration."""

from datetime import datetime, timezone, timedelta

import pytest
from homeassistant.components.recorder import get_instance
from homeassistant.components.recorder.statistics import get_metadata, statistics_during_period
from homeassistant.core import HomeAssistant
from pytest_homeassistant.common import (
    MockConfigEntry,
    async_fire_time_changed,
    load_json_object_fixture,
)
from pytest_homeassistant.components.recorder.common import async_wait_recording_done

from homeassistant.helpers import entity_registry as er

from custom_components.medvode_air import aqi, next_poll_time
from custom_components.medvode_air.const import API_ENDPOINT, DOMAIN

# Real API response for 9-10 Dec 2026 (39 hourly rows).
PAYLOAD = load_json_object_fixture("historic.json")
NOW = datetime(2026, 12, 10, 14, 28, tzinfo=timezone.utc)
DATA = {"scan_interval": 3600, "history_days": 7}


def queries(aioclient_mock):
    return [(c[1].query["dateFrom"], c[1].query["dateTo"]) for c in aioclient_mock.mock_calls]


async def _setup(hass, aioclient_mock, data=DATA, version=3, options=None):
    aioclient_mock.get(API_ENDPOINT, json=PAYLOAD)
    entry = MockConfigEntry(domain=DOMAIN, data=data, options=options or {}, version=version)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    return entry


async def _tick(hass, freezer, to):
    freezer.move_to(to)
    async_fire_time_changed(hass, to)
    await hass.async_block_till_done(wait_background_tasks=True)


def eid(hass, key, domain="sensor"):
    """Entity ID of a Medvode entity by its key (entity IDs depend on the names)."""
    (entry,) = hass.config_entries.async_entries(DOMAIN)
    return er.async_get(hass).async_get_entity_id(domain, DOMAIN, f"{entry.entry_id}_{key}")


def state(hass, key, domain="sensor"):
    return hass.states.get(eid(hass, key, domain))


def pm25(hass):
    return state(hass, "pm25")


def test_next_poll_time():
    assert next_poll_time(datetime(2026, 12, 10, 14, 28, tzinfo=timezone.utc), 3600) == datetime(2026, 12, 10, 14, 35, tzinfo=timezone.utc)
    assert next_poll_time(datetime(2026, 12, 10, 14, 35, tzinfo=timezone.utc), 3600) == datetime(2026, 12, 10, 15, 35, tzinfo=timezone.utc)
    assert next_poll_time(datetime(2026, 12, 10, 14, 36, tzinfo=timezone.utc), 900) == datetime(2026, 12, 10, 14, 50, tzinfo=timezone.utc)


async def test_without_recorder(hass: HomeAssistant, aioclient_mock, freezer):
    freezer.move_to(NOW)
    await _setup(hass, aioclient_mock)
    # no recorder -> no backfill, only yesterday + today
    assert queries(aioclient_mock) == [("09.12.2026", "10.12.2026")]
    s = pm25(hass)
    assert s.state == "46.4585" and s.attributes["last_update"] == "2026-12-10T13:00:00+00:00"
    # 9 measurements, 3 EAQI bands, 2 averages + the PM10 limit
    assert len(hass.states.async_all("sensor")) == 14
    assert len(hass.states.async_all("binary_sensor")) == 1
    # nothing happens before :35
    await _tick(hass, freezer, NOW + timedelta(minutes=6))
    assert aioclient_mock.call_count == 1
    await _tick(hass, freezer, datetime(2026, 12, 10, 14, 35, 1, tzinfo=timezone.utc))
    assert aioclient_mock.call_count == 2  # hour present -> no retry
    await _tick(hass, freezer, datetime(2026, 12, 10, 14, 50, 1, tzinfo=timezone.utc))
    assert aioclient_mock.call_count == 2
    # 15:35: the 14:00 UTC hour is missing (mock data unchanged) -> retries at 15:45, 15:55, then 16:35
    for minute, expected in ((35, 3), (45, 4), (55, 5)):
        await _tick(hass, freezer, datetime(2026, 12, 10, 15, minute, 1, tzinfo=timezone.utc))
        assert aioclient_mock.call_count == expected, minute
    await _tick(hass, freezer, datetime(2026, 12, 10, 16, 5, 1, tzinfo=timezone.utc))
    assert aioclient_mock.call_count == 5
    await _tick(hass, freezer, datetime(2026, 12, 10, 16, 35, 1, tzinfo=timezone.utc))
    assert aioclient_mock.call_count == 6
    # 13:00 UTC is > 3 h old now -> unavailable
    assert pm25(hass).state == "unavailable"


async def _stats(hass, ids, start, units=None):
    await async_wait_recording_done(hass)
    return await get_instance(hass).async_add_executor_job(
        statistics_during_period, hass, start, None, set(ids), "hour", units, {"mean", "min", "max"},
    )


async def test_history_download(recorder_mock, hass: HomeAssistant, aioclient_mock, freezer):
    freezer.move_to(NOW)
    entry = await _setup(hass, aioclient_mock)
    PM25, WIND, DIR = eid(hass, "pm25"), eid(hass, "hitrost_vetra"), eid(hass, "smer_vetra")
    # setup: newest values, then the 7-day history in the background
    assert queries(aioclient_mock) == [("09.12.2026", "10.12.2026"), ("03.12.2026", "10.12.2026")]

    stats = await _stats(hass, [PM25, WIND, DIR], NOW - timedelta(days=10))
    pm = stats[PM25]
    first = datetime.fromtimestamp(pm[0]["start"], timezone.utc)
    last = datetime.fromtimestamp(pm[-1]["start"], timezone.utc)
    assert len(pm) == 39
    assert first == datetime(2026, 12, 8, 23, tzinfo=timezone.utc)  # 9 Dec 00:00 local
    assert last == datetime(2026, 12, 10, 13, tzinfo=timezone.utc)
    assert pm[-1]["mean"] == pytest.approx(46.4585)
    # wind speed stays in m/s (raw API value 0.476 m/s for this hour)
    assert hass.states.get(WIND).attributes["unit_of_measurement"] == "m/s"
    assert hass.states.get(WIND).state == "0.476"
    assert stats[WIND][-1]["mean"] == pytest.approx(0.476)
    meta = await get_instance(hass).async_add_executor_job(lambda: get_metadata(hass, statistic_ids={PM25, WIND, DIR}))
    assert meta[WIND][1]["unit_of_measurement"] == "m/s"
    from homeassistant.const import CONCENTRATION_MICROGRAMS_PER_CUBIC_METER as UGM3
    assert meta[PM25][1]["unit_of_measurement"] == UGM3

    # next poll: only today
    aioclient_mock.clear_requests()
    aioclient_mock.get(API_ENDPOINT, json=PAYLOAD)
    await _tick(hass, freezer, datetime(2026, 12, 10, 14, 35, 1, tzinfo=timezone.utc))
    assert queries(aioclient_mock) == [("10.12.2026", "10.12.2026")]

    # restart 3 days later: no full history again, only the gap since the last import
    await hass.config_entries.async_unload(entry.entry_id)
    aioclient_mock.clear_requests()
    aioclient_mock.get(API_ENDPOINT, json=PAYLOAD)
    freezer.move_to(NOW + timedelta(days=3))
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert queries(aioclient_mock) == [("12.12.2026", "13.12.2026"), ("10.12.2026", "13.12.2026")]

    # raising history_days downloads the longer history once
    aioclient_mock.clear_requests()
    aioclient_mock.get(API_ENDPOINT, json=PAYLOAD)
    hass.config_entries.async_update_entry(entry, options={"scan_interval": 3600, "history_days": 40})
    await hass.async_block_till_done(wait_background_tasks=True)
    assert ("03.11.2026", "02.12.2026") in queries(aioclient_mock)


async def test_migration_v2_clears_legacy(recorder_mock, hass, aioclient_mock, freezer):
    from homeassistant.components.recorder.statistics import async_add_external_statistics
    from homeassistant.components.recorder.models import StatisticMeanType
    freezer.move_to(NOW)
    async_add_external_statistics(hass, {
        "mean_type": StatisticMeanType.ARITHMETIC, "has_sum": False, "name": "Medvode PM2.5",
        "source": DOMAIN, "statistic_id": "medvode_air:pm25", "unit_of_measurement": "µg/m³", "unit_class": None,
    }, [{"start": datetime(2026, 12, 10, 10, tzinfo=timezone.utc), "mean": 1.0}])
    assert (await _stats(hass, ["medvode_air:pm25"], NOW - timedelta(days=1)))["medvode_air:pm25"]
    from homeassistant.helpers import entity_registry as er
    entry = MockConfigEntry(domain=DOMAIN, data=DATA, version=2)
    entry.add_to_hass(hass)
    reg = er.async_get(hass)
    ent = reg.async_get_or_create("sensor", DOMAIN, f"{entry.entry_id}_hitrost_vetra", config_entry=entry)
    reg.async_update_entity_options(ent.entity_id, "sensor.private", {"suggested_unit_of_measurement": "km/h"})
    aioclient_mock.get(API_ENDPOINT, json=PAYLOAD)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert entry.version == 3
    assert hass.states.get(ent.entity_id).attributes["unit_of_measurement"] == "m/s"
    assert hass.states.get(ent.entity_id).state == "0.476"
    assert "medvode_air:pm25" not in await _stats(hass, ["medvode_air:pm25"], NOW - timedelta(days=1))


async def test_migration_v1(hass, aioclient_mock, freezer):
    freezer.move_to(NOW)
    entry = await _setup(
        hass, aioclient_mock, data={"scan_interval": 3600, "date_range_hours": 24 * 20},
        version=1, options={"date_range_hours": 24},
    )
    assert entry.version == 3
    assert entry.data == {"scan_interval": 3600, "history_days": 20}
    assert entry.options == {"history_days": 7}


async def test_options_flow(hass, aioclient_mock, freezer):
    freezer.move_to(NOW)
    entry = await _setup(hass, aioclient_mock)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] == "form"
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"scan_interval": 900, "history_days": 30}
    )
    assert result["type"] == "create_entry"
    await hass.async_block_till_done(wait_background_tasks=True)
    assert entry.options == {"scan_interval": 900, "history_days": 30}


async def test_user_flow(hass, aioclient_mock, freezer):
    freezer.move_to(NOW)
    aioclient_mock.get(API_ENDPOINT, json=PAYLOAD)
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"scan_interval": 3600, "history_days": 3})
    assert result["type"] == "create_entry" and result["data"] == {"scan_interval": 3600, "history_days": 3}
    await hass.async_block_till_done(wait_background_tasks=True)


async def test_api_error(hass, aioclient_mock, freezer):
    freezer.move_to(NOW)
    aioclient_mock.get(API_ENDPOINT, status=500)
    entry = MockConfigEntry(domain=DOMAIN, data=DATA, version=3)
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    assert entry.state.name == "SETUP_RETRY"


async def test_english_names(hass, aioclient_mock, freezer):
    freezer.move_to(NOW)
    await _setup(hass, aioclient_mock)
    assert eid(hass, "hitrost_vetra") == "sensor.medvode_air_quality_station_wind_speed"
    assert state(hass, "hitrost_vetra").attributes["friendly_name"] == (
        "Medvode Air Quality Station Wind speed"
    )
    assert state(hass, "benzen").attributes["friendly_name"].endswith("Benzene")
    assert state(hass, "pm10_limit_exceeded", "binary_sensor").attributes[
        "friendly_name"
    ].endswith("PM10 daily limit exceeded")


async def test_air_quality_sensors(hass, aioclient_mock, freezer):
    freezer.move_to(NOW)
    await _setup(hass, aioclient_mock)
    # newest hour: PM10 48.69 and PM2.5 46.46 -> both "moderate"
    assert state(hass, "pm10_level").state == "moderate"
    assert state(hass, "pm25_level").state == "moderate"
    index = state(hass, "eaqi")
    assert index.state == "moderate"
    assert index.attributes["options"] == list(aqi.LEVELS)
    assert index.attributes["pm10_level"] == "moderate"
    # 24-hour means of the last 24 hourly values of the fixture
    pm10_avg = state(hass, "pm10_24h")
    assert float(pm10_avg.state) == pytest.approx(58.88, abs=0.01)
    assert pm10_avg.attributes["hours"] == 24
    assert float(state(hass, "pm25_24h").state) == pytest.approx(57.61, abs=0.01)
    # 58.9 > 50 -> EU daily limit exceeded
    limit = state(hass, "pm10_limit_exceeded", "binary_sensor")
    assert limit.state == "on"
    assert limit.attributes["limit"] == 50


def test_eaqi_bands():
    assert aqi.level("pm25", 0) == "good"
    assert aqi.level("pm25", 4.99) == "good"
    assert aqi.level("pm25", 5) == "fair"
    assert aqi.level("pm25", 50) == "poor"
    assert aqi.level("pm25", 140) == "extremely_poor"
    assert aqi.level("pm10", 44.9) == "fair"
    assert aqi.level("pm10", 270) == "extremely_poor"
    assert aqi.level("pm10", None) is None
    assert aqi.worst({"pm25": "fair", "pm10": "poor"}) == ("poor", "pm10")
    assert aqi.worst({"pm25": None, "pm10": None}) == (None, None)


def test_rolling_average_needs_enough_hours():
    start = datetime(2026, 12, 10, tzinfo=timezone.utc)
    rows = [{"t": start + timedelta(hours=h), "pm10": 10.0} for h in range(17)]
    assert aqi.rolling_average(rows, "pm10")[0] is None  # 17 < 18 hours
    rows.append({"t": start + timedelta(hours=17), "pm10": 28.0})
    average, hours, _end = aqi.rolling_average(rows, "pm10")
    assert hours == 18 and average == pytest.approx(11.0)


async def test_short_outage_keeps_values(hass, aioclient_mock, freezer):
    freezer.move_to(NOW)
    await _setup(hass, aioclient_mock)
    # the next poll fails: values stay, they are only 1.5 h old
    aioclient_mock.clear_requests()
    aioclient_mock.get(API_ENDPOINT, status=500)
    await _tick(hass, freezer, datetime(2026, 12, 10, 14, 35, 1, tzinfo=timezone.utc))
    assert aioclient_mock.call_count == 1
    assert pm25(hass).state == "46.4585"
    assert state(hass, "eaqi").state == "moderate"
    assert state(hass, "pm10_limit_exceeded", "binary_sensor").state == "on"
    # still failing 3 hours after the newest measurement -> unavailable
    # (polls at 15:35, retries at 15:45 and 15:55, then 16:35)
    for hour, minute in ((15, 35), (15, 45), (15, 55), (16, 35)):
        await _tick(hass, freezer, datetime(2026, 12, 10, hour, minute, 1, tzinfo=timezone.utc))
        if hour == 15:
            assert pm25(hass).state == "46.4585"  # 2h35m old: still shown
    assert pm25(hass).state == "unavailable"
    assert state(hass, "eaqi").state == "unavailable"
    assert state(hass, "pm10_24h").state == "unavailable"
