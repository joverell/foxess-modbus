"""Grid, EPS, and CT meter telemetry component for FoxESS H3 Smart / H3-Pro."""

from __future__ import annotations

from modbus_connection.model import gauge, int32

from ..model import FoxessComponent


class FoxessH3SmartGrid(FoxessComponent):
    """Three-phase grid, EPS, load, and CT meter measurements for FoxESS H3 Smart / H3-Pro.

    Uses the 38xxx / 39xxx holding register map shared by H3 Smart and H3-Pro models.
    register_ranges keeps every read within <= 8 registers and avoids unmapped gaps.
    """

    register_space = "holding"
    register_ranges = (
        (38814, 38815),  # Grid CT meter total power (0.1 W, signed)
        (39123, 39131),  # Phase R/S/T voltage (16-bit) & current (32-bit) -> split by max_span
        (39134, 39135),  # Total inverter AC power (32-bit, W)
        (39139, 39139),  # Grid frequency (0.01 Hz)
        (39201, 39203),  # EPS phase R/S/T voltage (0.1 V)
        (39212, 39217),  # EPS phase R/S/T power (32-bit, W)
        (39225, 39226),  # Total house load power (32-bit, W)
        (39248, 39253),  # Phase R/S/T inverter active power (32-bit, W)
    )
    max_gap = 0
    max_span = 8

    # CT meter power (positive = export to grid, negative = import from grid)
    ct_meter_power = int32(38814, scale=0.1, unit="W")

    # Three-phase voltages (V)
    voltage_r = gauge(39123, 0.1, signed=False, unit="V")
    voltage_s = gauge(39124, 0.1, signed=False, unit="V")
    voltage_t = gauge(39125, 0.1, signed=False, unit="V")

    # Three-phase currents (32-bit signed, 0.001 A)
    current_r = int32(39126, scale=0.001, unit="A")
    current_s = int32(39128, scale=0.001, unit="A")
    current_t = int32(39130, scale=0.001, unit="A")

    # Total inverter AC output power (W) and grid frequency (Hz)
    inverter_power = int32(39134, unit="W")
    frequency = gauge(39139, 0.01, signed=False, unit="Hz")

    # Three-phase EPS telemetry
    eps_voltage_r = gauge(39201, 0.1, signed=False, unit="V")
    eps_voltage_s = gauge(39202, 0.1, signed=False, unit="V")
    eps_voltage_t = gauge(39203, 0.1, signed=False, unit="V")
    eps_power_r = int32(39212, unit="W")
    eps_power_s = int32(39214, unit="W")
    eps_power_t = int32(39216, unit="W")

    # Total house load power (W)
    load_power = int32(39225, unit="W")

    # Three-phase inverter active power (W)
    power_r = int32(39248, unit="W")
    power_s = int32(39250, unit="W")
    power_t = int32(39252, unit="W")

    @property
    def eps_power_total(self) -> float:
        """Sum of EPS power across all 3 phases in Watts."""
        phases = (self.eps_power_r, self.eps_power_s, self.eps_power_t)
        return float(sum(p for p in phases if p is not None))

    @property
    def grid_power_total(self) -> float:
        """Sum of inverter AC power across all 3 phases in Watts."""
        if self.inverter_power is not None:
            return float(self.inverter_power)
        phases = (self.power_r, self.power_s, self.power_t)
        return float(sum(p for p in phases if p is not None))

    @property
    def grid_import_power(self) -> float:
        """Instantaneous power imported from the grid in Watts."""
        if self.ct_meter_power is not None and self.ct_meter_power < 0:
            return float(abs(self.ct_meter_power))
        return 0.0

    @property
    def grid_export_power(self) -> float:
        """Instantaneous power exported to the grid in Watts."""
        if self.ct_meter_power is not None and self.ct_meter_power > 0:
            return float(self.ct_meter_power)
        return 0.0
