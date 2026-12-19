"""Battery Management System (BMS) detailed telemetry for FoxESS H3 Smart / H3-Pro."""

from __future__ import annotations

from modbus_connection.model import gauge, integer

from ..model import FoxessComponent


class FoxessH3SmartBMS(FoxessComponent):
    """Detailed BMS telemetry registers on FoxESS H3 Smart / H3-Pro (holding 37617..37632).

    Each register is read individually (max_span = 1) because H3 Smart firmware requires
    individual reads across 37609..37620 and 37632..37636.
    """

    register_space = "holding"
    max_gap = 0
    max_span = 1

    bms_cell_temp_high = gauge(37617, 0.1, signed=True, unit="°C")
    bms_cell_temp_low = gauge(37618, 0.1, signed=True, unit="°C")
    bms_cell_mv_high = integer(37619, signed=False, unit="mV")
    bms_cell_mv_low = integer(37620, signed=False, unit="mV")
    battery_soh = integer(37624, signed=False, unit="%")
    bms_kwh_remaining = gauge(37632, 0.01, signed=False, unit="kWh")
