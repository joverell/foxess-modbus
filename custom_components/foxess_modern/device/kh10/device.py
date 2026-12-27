"""FoxESS KH10 Inverter Device."""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Iterable
from typing import TYPE_CHECKING

from ..const import WorkMode
from ..model import FoxessDevice, Raw, UpdateReport
from .battery import FoxessKH10Battery
from .bms import FoxessKH10BMS
from .control import FoxessKH10Control
from .energy import FoxessKH10Energy
from .grid import FoxessKH10Grid
from .inverter import FoxessKH10FirmwareVersion, FoxessKH10InverterState
from .pv import FoxessKH10PV

if TYPE_CHECKING:
    from modbus_connection import ModbusUnit

_LOGGER = logging.getLogger(__name__)
DEFAULT_REMOTE_TIMEOUT_SEC = 600
REMOTE_HEARTBEAT_INTERVAL_SEC = 30.0


class FoxessKH10Inverter(FoxessDevice):
    """FoxESS KH10 Hybrid Inverter reached through a ModbusUnit.

    Provides high-level async methods for telemetry polling and inverter control.
    """

    def __init__(
        self,
        unit: ModbusUnit,
        *,
        serial_number: str | None = None,
        model: str = "KH10",
    ) -> None:
        """Initialize inverter components."""
        super().__init__(unit)
        self.serial_number = serial_number
        self.model = model

        # Sub-system components
        self.pv = FoxessKH10PV(unit)
        self.battery = FoxessKH10Battery(unit)
        self.bms = FoxessKH10BMS(unit)
        self.energy = FoxessKH10Energy(unit)
        self.grid = FoxessKH10Grid(unit)
        self.versions = FoxessKH10FirmwareVersion(unit)
        self.inverter = FoxessKH10InverterState(unit, self.versions)
        self.control = FoxessKH10Control(unit)

        self._readings: tuple[str, ...] = ("pv", "battery", "bms", "energy", "grid", "inverter")
        self._settings: tuple[str, ...] = ("control", "versions")
        self._last_remote_heartbeat: float = 0.0

    async def _async_setup(self) -> None:
        """Perform initial setup or validation if needed."""
        # Setup can be extended if dynamic model identification is desired.
        pass

    async def async_update_readings(self) -> UpdateReport:
        """Poll fast telemetry: PV generation, battery status, grid flow, and inverter state."""
        await self.async_ensure_setup()
        return await self.async_poll(self._readings)

    async def async_update_settings(self) -> UpdateReport:
        """Poll slower configuration registers: work modes, SOC limits, and power parameters."""
        await self.async_ensure_setup()
        return await self.async_poll(self._settings)

    async def async_update(self) -> UpdateReport:
        """Refresh all readings and settings in a single poll."""
        await self.async_ensure_setup()
        return await self.async_poll([*self._readings, *self._settings])

    async def async_read_raw(self, names: Iterable[str] | None = None) -> Raw:
        """Read sub-system registers undecoded for diagnostics."""
        target = [*self._readings, *self._settings] if names is None else names
        return await super().async_read_raw(target)

    async def async_set_work_mode(self, mode: WorkMode | int) -> None:
        """Set the inverter work mode (Self Use, Feed-in First, Back-up)."""
        val = int(mode)
        await self.control.write("raw_work_mode", val)

    async def async_set_min_soc(self, min_soc: int) -> None:
        """Set the minimum battery state-of-charge percentage."""
        if not 10 <= min_soc <= 100:
            raise ValueError(f"Min SOC must be between 10 and 100, got {min_soc}")
        await self.control.write("min_soc", min_soc)

    async def async_set_max_soc(self, max_soc: int) -> None:
        """Set the maximum battery state-of-charge percentage."""
        if not 10 <= max_soc <= 100:
            raise ValueError(f"Max SOC must be between 10 and 100, got {max_soc}")
        await self.control.write("max_soc", max_soc)

    async def async_set_min_soc_on_grid(self, min_soc_on_grid: int) -> None:
        """Set the minimum battery state-of-charge percentage when grid is connected."""
        if not 10 <= min_soc_on_grid <= 100:
            raise ValueError(f"Min SOC on grid must be between 10 and 100, got {min_soc_on_grid}")
        await self.control.write("min_soc_on_grid", min_soc_on_grid)

    async def async_set_max_charge_current(self, current: float) -> None:
        """Set maximum battery charge current in Amperes."""
        if not 0.0 <= current <= 50.0:
            raise ValueError(f"Max charge current must be between 0 and 50A, got {current}")
        await self.control.write("max_charge_current", current)

    async def async_set_max_discharge_current(self, current: float) -> None:
        """Set maximum battery discharge current in Amperes."""
        if not 0.0 <= current <= 50.0:
            raise ValueError(f"Max discharge current must be between 0 and 50A, got {current}")
        await self.control.write("max_discharge_current", current)

    async def async_set_export_power_limit(self, power_w: int) -> None:
        """Set maximum export power limit in Watts."""
        if not 0 <= power_w <= 99999:
            raise ValueError(f"Export power limit must be between 0 and 99999W, got {power_w}")
        await self.control.write("export_power_limit", power_w)

    async def async_set_import_power_limit(self, power_w: int) -> None:
        """Set maximum import power limit in Watts."""
        if not 0 <= power_w <= 99999:
            raise ValueError(f"Import power limit must be between 0 and 99999W, got {power_w}")
        await self.control.write("import_power_limit", power_w)

    async def async_set_force_charge(
        self,
        power_w: int,
        max_soc: int = 100,
        timeout_sec: int = DEFAULT_REMOTE_TIMEOUT_SEC,
    ) -> None:
        """Command the inverter to force charge the battery at a target power (W)."""
        power_w = abs(power_w)
        if max_soc is not None and self.control.max_soc != max_soc:
            await self.control.write("max_soc", max_soc)
            await asyncio.sleep(0.5)
        if self.control.raw_work_mode != int(WorkMode.BACK_UP):
            await self.control.write("raw_work_mode", int(WorkMode.BACK_UP))
            await asyncio.sleep(0.5)
        # 44000..44002 are written via write_register (FC6)
        await self.modbus_unit.write_register(44001, timeout_sec)
        await asyncio.sleep(0.35)
        try:
            await self.modbus_unit.write_register(44000, 1)
        except Exception as err:
            _LOGGER.debug("Register 44000 remote_enable write framing note: %s", err)
        await asyncio.sleep(0.35)
        try:
            await self.modbus_unit.write_register(44001, timeout_sec)
        except Exception as err:
            _LOGGER.debug("Register 44001 remote_timeout refresh note: %s", err)
        await asyncio.sleep(0.35)
        try:
            await self.modbus_unit.write_register(44002, (-power_w) & 0xFFFF)
        except Exception as err:
            _LOGGER.debug("Register 44002 write framing note: %s", err)
        self.control.remote_enable = 1
        self.control.remote_timeout = timeout_sec
        self.control.remote_active_power = -power_w
        self._last_remote_heartbeat = time.monotonic()

    async def async_set_force_discharge(
        self,
        power_w: int,
        min_soc: int = 10,
        timeout_sec: int = DEFAULT_REMOTE_TIMEOUT_SEC,
    ) -> None:
        """Command the inverter to force export from the battery at a target power (W)."""
        power_w = abs(power_w)
        if min_soc is not None and self.control.min_soc != min_soc:
            await self.control.write("min_soc", min_soc)
            await asyncio.sleep(0.5)
        if self.control.raw_work_mode != int(WorkMode.FEED_IN_FIRST):
            await self.control.write("raw_work_mode", int(WorkMode.FEED_IN_FIRST))
            await asyncio.sleep(0.5)
        # 44000..44002 are written via write_register (FC6)
        await self.modbus_unit.write_register(44001, timeout_sec)
        await asyncio.sleep(0.35)
        try:
            await self.modbus_unit.write_register(44000, 1)
        except Exception as err:
            _LOGGER.debug("Register 44000 remote_enable write framing note: %s", err)
        await asyncio.sleep(0.35)
        try:
            await self.modbus_unit.write_register(44001, timeout_sec)
        except Exception as err:
            _LOGGER.debug("Register 44001 remote_timeout refresh note: %s", err)
        await asyncio.sleep(0.35)
        try:
            await self.modbus_unit.write_register(44002, power_w & 0xFFFF)
        except Exception as err:
            _LOGGER.debug("Register 44002 write framing note: %s", err)
        self.control.remote_enable = 1
        self.control.remote_timeout = timeout_sec
        self.control.remote_active_power = power_w
        self._last_remote_heartbeat = time.monotonic()

    async def async_refresh_remote_heartbeat(self) -> None:
        """Refresh KH10 remote-control timeout while Force Charge/Discharge is active.

        Called on the fast poll cycle by FoxessDataUpdateCoordinator. Refreshes
        every ~30s so the inverter's default remote timeout cannot expire
        mid-session, while still failing safe if HA stops polling.
        """
        if getattr(self.control, "remote_enable", 0) != 1:
            return
        now = time.monotonic()
        if now - self._last_remote_heartbeat < REMOTE_HEARTBEAT_INTERVAL_SEC:
            return
        timeout_sec = int(getattr(self.control, "remote_timeout", 0) or DEFAULT_REMOTE_TIMEOUT_SEC)
        power_w = int(getattr(self.control, "remote_active_power", 0) or 0)
        try:
            await self.modbus_unit.write_register(44001, timeout_sec)
            await asyncio.sleep(0.35)
            await self.modbus_unit.write_register(44000, 1)
            await asyncio.sleep(0.35)
            await self.modbus_unit.write_register(44001, timeout_sec)
            await asyncio.sleep(0.35)
            await self.modbus_unit.write_register(44002, power_w & 0xFFFF)
            self._last_remote_heartbeat = time.monotonic()
        except Exception as err:
            _LOGGER.warning("Failed to refresh FoxESS KH10 remote heartbeat: %s", err)

    async def async_clear_overrides(self) -> None:
        """Cancel remote active power override and revert to standard Self-Use operation."""
        try:
            await self.modbus_unit.write_register(44000, 0)
        except Exception as err:
            _LOGGER.debug("Register 44000 clear framing note: %s", err)
        await asyncio.sleep(0.35)
        self.control.remote_enable = 0
        self.control.remote_timeout = 0
        self.control.remote_active_power = 0
        self._last_remote_heartbeat = 0.0
        await self.control.write("raw_work_mode", int(WorkMode.SELF_USE))
