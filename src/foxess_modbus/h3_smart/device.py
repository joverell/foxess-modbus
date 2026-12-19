"""FoxESS H3 Smart Three-Phase Hybrid Inverter Device."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Iterable
from typing import TYPE_CHECKING

from ..const import WorkMode
from ..model import FoxessDevice, Raw, UpdateReport
from .battery import FoxessH3SmartBattery
from .bms import FoxessH3SmartBMS
from .control import H3_SMART_WORK_MODE_TO_RAW, FoxessH3SmartControl
from .energy import FoxessH3SmartEnergy
from .grid import FoxessH3SmartGrid
from .inverter import FoxessH3SmartFirmwareVersion, FoxessH3SmartInverterState
from .pv import FoxessH3SmartPV

if TYPE_CHECKING:
    from modbus_connection import ModbusUnit

_LOGGER = logging.getLogger(__name__)


def _encode_int32_words(value: int) -> list[int]:
    """Encode a signed 32-bit integer as big-endian [high_word, low_word]."""
    unsigned = value & 0xFFFFFFFF
    return [(unsigned >> 16) & 0xFFFF, unsigned & 0xFFFF]


class FoxessH3SmartInverter(FoxessDevice):
    """FoxESS H3 Smart Three-Phase Hybrid Inverter reached through a ModbusUnit.

    Supports the 36xxx / 37xxx / 38xxx / 39xxx / 46xxx / 49xxx register map used by
    H3 Smart (60HD serial prefix, H3-*-Smart, H3-*-M, P3-*-SH) models.
    """

    def __init__(
        self,
        unit: ModbusUnit,
        *,
        serial_number: str | None = None,
        model: str = "H3-Smart",
    ) -> None:
        """Initialise inverter components."""
        super().__init__(unit)
        self.serial_number = serial_number
        self.model = model

        # Sub-system components
        self.pv = FoxessH3SmartPV(unit)
        self.battery = FoxessH3SmartBattery(unit)
        self.bms = FoxessH3SmartBMS(unit)
        self.energy = FoxessH3SmartEnergy(unit)
        self.grid = FoxessH3SmartGrid(unit)
        self.versions = FoxessH3SmartFirmwareVersion(unit)
        self.inverter = FoxessH3SmartInverterState(unit, self.versions)
        self.control = FoxessH3SmartControl(unit)

        self._readings: tuple[str, ...] = ("pv", "battery", "bms", "energy", "grid", "inverter")
        self._settings: tuple[str, ...] = ("control", "versions")

    async def _async_setup(self) -> None:
        """Perform initial setup or validation if needed."""
        pass

    async def async_update_readings(self) -> UpdateReport:
        """Poll fast telemetry: PV, battery, BMS, energy, grid, and inverter state."""
        await self.async_ensure_setup()
        return await self.async_poll(self._readings)

    async def async_update_settings(self) -> UpdateReport:
        """Poll slower configuration registers: work modes, SoC limits, and firmware versions."""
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
        if isinstance(mode, WorkMode):
            raw_val = H3_SMART_WORK_MODE_TO_RAW[mode]
        else:
            try:
                raw_val = H3_SMART_WORK_MODE_TO_RAW[WorkMode(mode)]
            except ValueError:
                raw_val = int(mode)
        await self.control.write("raw_work_mode", raw_val)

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
            raise ValueError(
                f"Min SOC on grid must be between 10 and 100, got {min_soc_on_grid}"
            )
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
        timeout_sec: int = 3600,
    ) -> None:
        """Command the inverter to force charge the battery at a target power (W)."""
        power_w = abs(power_w)
        if max_soc is not None and self.control.max_soc != max_soc:
            await self.control.write("max_soc", max_soc)
            await asyncio.sleep(0.5)
        backup_raw = H3_SMART_WORK_MODE_TO_RAW[WorkMode.BACK_UP]
        if self.control.raw_work_mode != backup_raw:
            await self.control.write("raw_work_mode", backup_raw)
            await asyncio.sleep(0.5)
        # H3 Smart / H3-Pro remote control: 46001=enable, 46002=timeout, 46003..46004=int32 power
        await self.modbus_unit.write_register(46002, timeout_sec)
        await asyncio.sleep(0.35)
        try:
            await self.modbus_unit.write_register(46001, 1)
        except Exception as err:
            _LOGGER.debug("Register 46001 remote_enable write framing note: %s", err)
        await asyncio.sleep(0.5)
        try:
            await self.modbus_unit.write_registers(46003, _encode_int32_words(-power_w))
        except Exception as err:
            _LOGGER.debug("Register 46003..46004 write framing note: %s", err)
        self.control.remote_enable = 1
        self.control.remote_timeout = timeout_sec
        self.control.remote_active_power = -power_w

    async def async_set_force_discharge(
        self,
        power_w: int,
        min_soc: int = 10,
        timeout_sec: int = 3600,
    ) -> None:
        """Command the inverter to force export from the battery at a target power (W)."""
        power_w = abs(power_w)
        if min_soc is not None and self.control.min_soc != min_soc:
            await self.control.write("min_soc", min_soc)
            await asyncio.sleep(0.5)
        feed_in_raw = H3_SMART_WORK_MODE_TO_RAW[WorkMode.FEED_IN_FIRST]
        if self.control.raw_work_mode != feed_in_raw:
            await self.control.write("raw_work_mode", feed_in_raw)
            await asyncio.sleep(0.5)
        await self.modbus_unit.write_register(46002, timeout_sec)
        await asyncio.sleep(0.35)
        try:
            await self.modbus_unit.write_register(46001, 1)
        except Exception as err:
            _LOGGER.debug("Register 46001 remote_enable write framing note: %s", err)
        await asyncio.sleep(0.5)
        try:
            await self.modbus_unit.write_registers(46003, _encode_int32_words(power_w))
        except Exception as err:
            _LOGGER.debug("Register 46003..46004 write framing note: %s", err)
        self.control.remote_enable = 1
        self.control.remote_timeout = timeout_sec
        self.control.remote_active_power = power_w

    async def async_clear_overrides(self) -> None:
        """Cancel remote active power override and revert to standard Self-Use operation."""
        try:
            await self.modbus_unit.write_register(46001, 0)
        except Exception as err:
            _LOGGER.debug("Register 46001 clear framing note: %s", err)
        await asyncio.sleep(0.35)
        self.control.remote_enable = 0
        self.control.remote_timeout = 0
        self.control.remote_active_power = 0
        await self.control.write("raw_work_mode", H3_SMART_WORK_MODE_TO_RAW[WorkMode.SELF_USE])
