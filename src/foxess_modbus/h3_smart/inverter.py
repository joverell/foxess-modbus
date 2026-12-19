"""Inverter health, status, and firmware version components for FoxESS H3 Smart / H3-Pro."""

from __future__ import annotations

from typing import Any

from modbus_connection.model import gauge, integer

from ..const import InverterState
from ..model import FoxessComponent


class FoxessH3SmartFirmwareVersion(FoxessComponent):
    """Firmware version registers on FoxESS H3 Smart / H3-Pro (holding 36001..36003).

    Polled on the slower settings cycle (60s) to keep the fast telemetry loop lean.
    """

    register_space = "holding"
    version_is_hex: bool = True

    master_version = integer(36001, signed=False)
    slave_version = integer(36002, signed=False)
    manager_version = integer(36003, signed=False)


class FoxessH3SmartInverterState(FoxessComponent):
    """Inverter status and temperature telemetry for FoxESS H3 Smart / H3-Pro.

    Status bits follow the FoxESS Gen2 / H3 Smart protocol:
    - 39063 (status1): Bit 0 = Standby, Bit 2 = On Grid, Bit 6 = Fault
    - 39065 (status3): Bit 0 = Off Grid / EPS
    """

    register_space = "holding"
    register_ranges = (
        (39063, 39065),
        (39141, 39141),
    )
    max_gap = 0
    max_span = 4
    version_is_hex: bool = True

    status1 = integer(39063, signed=False)
    status3 = integer(39065, signed=False)
    inverter_temp = gauge(39141, 0.1, signed=True, unit="°C")

    def __init__(
        self, unit: Any, versions: FoxessH3SmartFirmwareVersion | None = None
    ) -> None:
        """Initialise inverter state component."""
        super().__init__(unit)
        self._versions = versions

    @property
    def master_version(self) -> int | None:
        """Master firmware version."""
        return self._versions.master_version if self._versions else None

    @property
    def slave_version(self) -> int | None:
        """Slave firmware version."""
        return self._versions.slave_version if self._versions else None

    @property
    def manager_version(self) -> int | None:
        """Manager firmware version."""
        return self._versions.manager_version if self._versions else None

    @property
    def state(self) -> InverterState | None:
        """Inverter operational state decoded from status1 and status3 bitmasks."""
        if self.status1 is None or self.status3 is None:
            return None
        if (self.status1 & 0x40) > 0:
            return InverterState.FAULT
        if (self.status3 & 0x01) > 0:
            return InverterState.OFF_GRID
        if (self.status1 & 0x04) > 0:
            return InverterState.ON_GRID
        if (self.status1 & 0x01) > 0:
            return InverterState.STANDBY
        return InverterState.UNKNOWN
