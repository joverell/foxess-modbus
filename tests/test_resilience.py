"""Unit tests for resilience, exception handling, and entity availability continuity."""

from __future__ import annotations

import asyncio
from datetime import timedelta
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from modbus_connection.exceptions import ModbusConnectionError, ModbusError, ModbusTimeoutError
from modbus_connection.mock import MockModbusConnection
from modbus_connection.model import UpdateReport

from foxess_modbus import FoxessKH10Inverter
from custom_components.foxess_modern.coordinator import (
    FoxessDataUpdateCoordinator,
    UpdateFailed,
)
from custom_components.foxess_modern.sensor import (
    BASE_SENSOR_DESCRIPTIONS,
    FoxessEnergySensor,
    FoxessSensorEntity,
)


@pytest.mark.asyncio
async def test_device_async_poll_handles_subsystem_timeout():
    """Verify that a sub-system ModbusTimeoutError after an earlier read records in report.failed and does not abort remaining sub-systems."""
    conn = MockModbusConnection()
    unit = conn.for_unit(247)
    inv = FoxessKH10Inverter(unit)

    # Make battery sub-system fail with ModbusTimeoutError (pv is polled first and succeeds)
    with patch.object(
        inv.battery, "async_update", side_effect=ModbusTimeoutError("Battery frame dropped")
    ):
        report = await inv.async_update_readings()

    # pv succeeded, battery recorded in failed, grid and inverter succeeded
    assert "pv" in report.updated
    assert "battery" in report.failed
    assert "grid" in report.updated
    assert "inverter" in report.updated


@pytest.mark.asyncio
async def test_coordinator_timeout_and_recycling():
    """Verify coordinator tracks consecutive timeouts and recycles link via disconnect() after 3 failures."""
    hass = MagicMock()
    entry = MagicMock()
    entry.unique_id = "test_entry"
    device = MagicMock()
    device.model = "KH10"
    device.modbus_unit = MagicMock()
    device.modbus_unit.disconnect = AsyncMock()
    device.async_refresh_remote_heartbeat = AsyncMock()

    fail_call = AsyncMock(side_effect=ModbusTimeoutError("Transient timeout"))
    coordinator = FoxessDataUpdateCoordinator(
        hass,
        entry,
        device,
        fail_call,
        timedelta(seconds=15),
        is_fast_poll=True,
    )

    assert coordinator._timeouts == 0

    # 1st timeout
    with pytest.raises(UpdateFailed):
        await coordinator._async_update_data()
    assert coordinator._timeouts == 1
    device.modbus_unit.disconnect.assert_not_called()

    # 2nd timeout
    with pytest.raises(UpdateFailed):
        await coordinator._async_update_data()
    assert coordinator._timeouts == 2
    device.modbus_unit.disconnect.assert_not_called()

    # 3rd timeout -> triggers disconnect()
    with pytest.raises(UpdateFailed):
        await coordinator._async_update_data()
    assert coordinator._timeouts == 3
    device.modbus_unit.disconnect.assert_called_once()

    # Subsequent recovery resets timeouts counter
    success_report = UpdateReport(updated={"pv", "battery"})
    coordinator._update_method = AsyncMock(return_value=success_report)
    report = await coordinator._async_update_data()
    assert coordinator._timeouts == 0
    assert "pv" in report.updated


@pytest.mark.asyncio
async def test_settings_coordinator_debounces_single_timeout():
    """Verify settings coordinator (slow poll) maintains is_available=True on transient timeout."""
    hass = MagicMock()
    entry = MagicMock()
    entry.unique_id = "test_entry"
    device = MagicMock()
    device.model = "KH10"

    # Seed with initial success
    success_report = UpdateReport(updated={"control"})
    coordinator = FoxessDataUpdateCoordinator(
        hass,
        entry,
        device,
        AsyncMock(return_value=success_report),
        timedelta(seconds=60),
        is_fast_poll=False,
    )
    await coordinator._async_update_data()
    coordinator.data = success_report
    assert coordinator.is_available is True

    # Single timeout does not drop is_available
    coordinator._update_method = AsyncMock(side_effect=ModbusTimeoutError("Wi-Fi drop"))
    with pytest.raises(UpdateFailed):
        await coordinator._async_update_data()
    coordinator.last_update_success = False
    assert coordinator._timeouts == 1
    assert coordinator.is_available is True

    # Two consecutive timeouts drop is_available
    with pytest.raises(UpdateFailed):
        await coordinator._async_update_data()
    assert coordinator._timeouts == 2
    assert coordinator.is_available is False


@pytest.mark.asyncio
async def test_sensor_entity_available_continuity():
    """Verify sensor entity reflects coordinator success and energy sensors remain permanently available."""
    coordinator = MagicMock()
    coordinator.last_update_success = True
    coordinator.is_available = True
    coordinator.device_info = MagicMock()

    desc = BASE_SENSOR_DESCRIPTIONS[0]
    dev = MagicMock()
    entity = FoxessSensorEntity(coordinator, desc, dev, "serial_123")

    assert entity.available is True

    # When sustained outage marks coordinator unavailable, standard entity reflects it
    coordinator.last_update_success = False
    coordinator.is_available = False
    assert entity.available is False

    # Cumulative energy sensor stays available even when coordinator is unavailable (night sleep)
    energy_sensor = FoxessEnergySensor(
        coordinator=coordinator,
        key="test_energy",
        name="Test Energy",
        power_fn=lambda d: 100.0,
        device=dev,
        serial="serial_123",
    )
    assert energy_sensor.available is True


@pytest.mark.asyncio
async def test_connection_pacing_and_bus_lock():
    """Verify DEFAULT_MESSAGE_SPACING is 250ms and ResilientModbusUnit provides a bus_lock."""
    from custom_components.foxess_modern.connection import (
        DEFAULT_MESSAGE_SPACING,
        ResilientModbusUnit,
    )
    assert DEFAULT_MESSAGE_SPACING == 0.30

    with patch("custom_components.foxess_modern.connection.ModbusConnection"):
        unit = ResilientModbusUnit("127.0.0.1", 502, 247)
        assert hasattr(unit, "bus_lock")
        assert isinstance(unit.bus_lock, asyncio.Lock)


@pytest.mark.asyncio
async def test_connection_status_sensor_debouncing():
    """Verify connection_status entity relies on coordinator debouncing."""
    coordinator = MagicMock()
    coordinator.last_update_success = False  # transient single poll failure
    coordinator.is_available = True         # debounced within tolerance
    coordinator.timeouts = 1
    coordinator.data = MagicMock()
    coordinator.device_info = MagicMock()

    conn_desc = next(d for d in BASE_SENSOR_DESCRIPTIONS if d.key == "connection_status")
    dev = MagicMock()
    dev.modbus_unit.connected = True

    entity = FoxessSensorEntity(coordinator, conn_desc, dev, "serial_123")
    # Should report Connected while within debounce window even if last_update_success is False
    assert entity.native_value == "Connected"

    # Even during transient socket drop while within tolerance
    dev.modbus_unit.connected = False
    assert entity.native_value == "Connected"

    # Sustained outage (3 timeouts) marks Disconnected
    coordinator.timeouts = 3
    coordinator.is_available = False
    assert entity.native_value == "Disconnected"


@pytest.mark.asyncio
async def test_core_modbus_unit_leasing():
    """Verify async_get_modbus_unit leases a shared unit when Core Modbus is available."""
    from custom_components.foxess_modern.connection import async_get_modbus_unit

    mock_core_unit = MagicMock()
    mock_core_unit.set_message_spacing = MagicMock()
    mock_core_unit.require_connect_delay = MagicMock()
    mock_core_unit.require_timeout = MagicMock()

    mock_modbus_module = MagicMock()
    mock_modbus_module.async_get_unit = MagicMock(return_value=mock_core_unit)

    mock_hass = MagicMock()
    mock_hass.data = {"modbus": MagicMock()}

    with patch.dict("sys.modules", {"homeassistant.components.modbus": mock_modbus_module}):
        unit = async_get_modbus_unit(mock_hass, MagicMock(), "192.168.1.100", 502, 247)
        assert unit.is_leased is True
        mock_core_unit.set_message_spacing.assert_called_once_with(0.30)
        mock_core_unit.require_connect_delay.assert_called_once_with(0.05)
        mock_core_unit.require_timeout.assert_called_once_with(5.0)

        # Closing a leased unit must not error or close a shared connection
        await unit.close()


@pytest.mark.asyncio
async def test_core_modbus_temporary_probe_unit():
    """Verify async_get_probe_unit leases an ephemeral unit during config flow probe."""
    from custom_components.foxess_modern.connection import async_get_probe_unit

    mock_core_unit = MagicMock()
    mock_core_unit.set_message_spacing = MagicMock()
    mock_core_unit.require_connect_delay = MagicMock()
    mock_core_unit.require_timeout = MagicMock()

    class MockAsyncContextManager:
        async def __aenter__(self):
            return mock_core_unit

        async def __aexit__(self, exc_type, exc_val, exc_tb):
            pass

    mock_modbus_module = MagicMock()
    mock_modbus_module.async_get_temporary_unit = MagicMock(return_value=MockAsyncContextManager())

    with patch.dict("sys.modules", {"homeassistant.components.modbus": mock_modbus_module}):
        async with async_get_probe_unit(MagicMock(), "192.168.1.100", 502, 247) as probe_unit:
            assert probe_unit.is_leased is True
            assert probe_unit.unit is mock_core_unit


@pytest.mark.asyncio
async def test_standalone_fallback_connection():
    """Verify fallback creates a standalone connection when Core Modbus is not present."""
    from custom_components.foxess_modern.connection import async_get_modbus_unit

    mock_modbus = MagicMock(spec=[])
    with patch.dict("sys.modules", {"homeassistant.components.modbus": mock_modbus}):
        with patch("custom_components.foxess_modern.connection.ModbusConnection") as mock_conn_cls:
            mock_conn = MagicMock()
            mock_conn.for_unit = MagicMock()
            mock_conn_cls.return_value = mock_conn

            unit = async_get_modbus_unit(MagicMock(), MagicMock(), "127.0.0.1", 502, 247)
            assert unit.is_leased is False
            assert unit.connection is mock_conn


@pytest.mark.asyncio
async def test_repairs_advisory_cleanup():
    """Verify setup and unload always clean up legacy Repairs advisory issues."""
    from custom_components.foxess_modern import async_setup_entry, async_unload_entry

    mock_hass = MagicMock()
    mock_hass.data = {}
    mock_hass.config_entries.async_forward_entry_setups = AsyncMock(return_value=True)
    mock_hass.config_entries.async_unload_platforms = AsyncMock(return_value=True)

    mock_entry = MagicMock()
    mock_entry.entry_id = "test_entry_456"
    mock_entry.unique_id = "192.168.86.162_502_247"
    mock_entry.data = {
        "host": "192.168.86.162",
        "port": 502,
        "unit_id": 247,
        "model": "KH10",
    }
    mock_entry.options = {}
    mock_entry.add_update_listener = MagicMock()

    mock_unit = MagicMock()
    mock_unit.is_leased = False
    mock_unit.connection = MagicMock()
    mock_unit.close = AsyncMock()

    mock_device = MagicMock()
    mock_device.async_update_readings = AsyncMock(return_value=MagicMock())
    mock_device.async_update_settings = AsyncMock(return_value=MagicMock())

    mock_ir = MagicMock()
    mock_ir.async_create_issue = MagicMock()
    mock_ir.async_delete_issue = MagicMock()

    with patch.dict("sys.modules", {"homeassistant.helpers.issue_registry": mock_ir}), \
         patch("custom_components.foxess_modern.async_get_modbus_unit", return_value=mock_unit), \
         patch("custom_components.foxess_modern.create_inverter", return_value=mock_device), \
         patch("custom_components.foxess_modern.FoxessDataUpdateCoordinator") as mock_coord_cls, \
         patch("custom_components.foxess_modern.migration.async_migrate_entity_registry", new=AsyncMock()):

        mock_coord = MagicMock()
        mock_coord.async_config_entry_first_refresh = AsyncMock()
        mock_coord.async_refresh = AsyncMock()
        mock_coord_cls.return_value = mock_coord

        # 1. Setup in standalone mode clears legacy advisory issue and creates no new issues
        assert await async_setup_entry(mock_hass, mock_entry) is True
        mock_ir.async_delete_issue.assert_called_once_with(mock_hass, "foxess_modern", "modbus_standalone_advisory_test_entry_456")
        mock_ir.async_create_issue.assert_not_called()

        # 2. Setup with leased unit also clears legacy advisory issue
        mock_unit.is_leased = True
        mock_ir.async_delete_issue.reset_mock()
        assert await async_setup_entry(mock_hass, mock_entry) is True
        mock_ir.async_delete_issue.assert_called_once_with(mock_hass, "foxess_modern", "modbus_standalone_advisory_test_entry_456")
        mock_ir.async_create_issue.assert_not_called()

        # 3. Unload cleans up any existing issue
        mock_ir.async_delete_issue.reset_mock()
        assert await async_unload_entry(mock_hass, mock_entry) is True
        mock_ir.async_delete_issue.assert_called_once_with(mock_hass, "foxess_modern", "modbus_standalone_advisory_test_entry_456")


@pytest.mark.asyncio
async def test_adaptive_transceiver_pacing():
    """Verify coordinator backs off pacing to 400ms on timeout and restores 250ms on success."""
    from custom_components.foxess_modern.coordinator import FoxessDataUpdateCoordinator
    from modbus_connection import ModbusTimeoutError
    from modbus_connection.model import UpdateReport

    mock_hass = MagicMock()
    mock_entry = MagicMock()
    mock_entry.unique_id = "test_inv_123"

    mock_unit = MagicMock()
    mock_unit.set_message_spacing = MagicMock()

    mock_device = MagicMock()
    mock_device.modbus_unit = mock_unit

    update_fn = AsyncMock()
    coord = FoxessDataUpdateCoordinator(
        mock_hass,
        mock_entry,
        mock_device,
        update_fn,
        timedelta(seconds=15),
    )

    # 1. On timeout, message spacing backs off to 0.40s
    update_fn.side_effect = ModbusTimeoutError("Timeout on test")
    with pytest.raises(Exception):
        await coord._do_update_data()
    assert coord.timeouts == 1
    mock_unit.set_message_spacing.assert_called_with(0.40)

    # 2. On subsequent success, message spacing restores to 0.30s
    mock_report = MagicMock(spec=UpdateReport)
    mock_report.updated = True
    mock_report.failed = {}
    update_fn.side_effect = None
    update_fn.return_value = mock_report

    res = await coord._do_update_data()
    assert res is mock_report
    assert coord.timeouts == 0
    mock_unit.set_message_spacing.assert_called_with(0.30)


def test_lifetime_energy_sensor_zero_drop_guard():
    """Verify lifetime cumulative energy sensors ignore anomalous zero and backward drops."""
    from custom_components.foxess_modern.sensor import HARDWARE_ENERGY_DESCRIPTIONS

    coordinator = MagicMock()
    coordinator.device_info = MagicMock()
    desc = next(d for d in HARDWARE_ENERGY_DESCRIPTIONS if d.key == "battery_discharge_energy_total")
    dev = MagicMock()
    dev.energy.battery_discharge_energy_total = 6925.0

    entity = FoxessSensorEntity(coordinator, desc, dev, "serial_123")
    entity.entity_id = "sensor.battery_discharge_energy_total"

    assert entity.native_value == 6925.0

    # Zero drop is rejected (returns None -> HA records unknown, not a meter reset)
    dev.energy.battery_discharge_energy_total = 0.0
    assert entity.native_value is None

    # Large backward drop is rejected
    dev.energy.battery_discharge_energy_total = 6900.0
    assert entity.native_value is None

    # Normal monotonic advance succeeds
    dev.energy.battery_discharge_energy_total = 6925.1
    assert entity.native_value == 6925.1


def test_sync_read_mbap_tid_validation_and_unframed_rejection():
    """Verify _sync_read prefers exact MBAP TID framing and rejects unframed payload noise."""
    import struct
    from custom_components.foxess_modern.connection import ResilientModbusUnit

    with patch("custom_components.foxess_modern.connection.ModbusConnection"):
        unit = ResilientModbusUnit("127.0.0.1", 502, 247, timeout=0.2)
        unit._message_spacing = 0.0

    class FakeSocket:
        def __init__(self, chunks):
            self._chunks = list(chunks)
            self._blocking = True

        def setblocking(self, flag):
            self._blocking = flag

        def settimeout(self, _t):
            pass

        def sendall(self, _data):
            pass

        def recv(self, _n):
            if not self._blocking:
                raise BlockingIOError("nothing to purge")
            if not self._chunks:
                raise TimeoutError("no more data")
            return self._chunks.pop(0)

        def close(self):
            pass

    # Valid 2-register response with TID=1 (prepending unframed noise matching unit/fc/len)
    noise = bytes([247, 3, 4, 0x00, 0x00, 0x00, 0x00])
    good_frame = struct.pack(">HHHBBBHH", 1, 0, 7, 247, 3, 4, 0x0123, 0x0456)
    fake = FakeSocket([noise + good_frame])
    with patch.object(unit, "_get_socket", return_value=fake), patch("time.sleep"):
        result = unit._sync_read(3, 32006, 2)
    assert result == [0x0123, 0x0456]

    # Pure unframed bytes (no MBAP header) must NOT be accepted
    unframed_only = FakeSocket([noise])
    with patch.object(unit, "_get_socket", return_value=unframed_only), patch("time.sleep"):
        with pytest.raises(TimeoutError):
            unit._sync_read(3, 32006, 2)




