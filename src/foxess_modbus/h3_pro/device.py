"""FoxESS H3-Pro Inverter Device."""

from __future__ import annotations

from typing import TYPE_CHECKING

from ..h3_smart.device import FoxessH3SmartInverter
from .pv import FoxessH3ProPV

if TYPE_CHECKING:
    from modbus_connection import ModbusUnit


class FoxessH3ProInverter(FoxessH3SmartInverter):
    """FoxESS H3-Pro Commercial Three-Phase Hybrid Inverter (up to 6 PV strings).

    Shares the 36xxx / 37xxx / 38xxx / 39xxx / 46xxx / 49xxx register map with
    H3 Smart, extending PV telemetry to 6 strings (3 MPPT trackers).
    """

    def __init__(
        self,
        unit: ModbusUnit,
        *,
        serial_number: str | None = None,
        model: str = "H3-Pro",
    ) -> None:
        """Initialise H3-Pro inverter components."""
        super().__init__(unit, serial_number=serial_number, model=model)
        self.pv = FoxessH3ProPV(unit)
