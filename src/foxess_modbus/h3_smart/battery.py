"""Battery component for FoxESS H3 Smart / H3-Pro."""

from __future__ import annotations

from modbus_connection.model import gauge, int32, integer

from ..model import FoxessComponent


class FoxessH3SmartBattery(FoxessComponent):
    """High-voltage battery telemetry for FoxESS H3 Smart / H3-Pro.

    Registers 37609..37612 are read individually because H3 Smart firmware requires
    single-register reads in the 37609..37620 range.
    """

    register_space = "holding"
    register_ranges = (
        (37609, 37609),
        (37610, 37610),
        (37611, 37611),
        (37612, 37612),
        (39237, 39238),
    )
    max_gap = 0
    max_span = 2

    voltage = gauge(37609, 0.1, signed=False, unit="V")
    current = gauge(37610, 0.1, signed=True, unit="A")
    temperature = gauge(37611, 0.1, signed=True, unit="°C")
    soc = integer(37612, signed=False, unit="%")
    power = int32(39237, unit="W")

    @property
    def charge_power(self) -> float:
        """Battery charging power in Watts (positive when charging)."""
        if self.power is None:
            return 0.0
        return float(abs(self.power)) if self.power < 0 else 0.0

    @property
    def discharge_power(self) -> float:
        """Battery discharging power in Watts (positive when discharging)."""
        if self.power is None:
            return 0.0
        return float(self.power) if self.power > 0 else 0.0
