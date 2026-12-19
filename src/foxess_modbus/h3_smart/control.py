"""Control and configuration component for FoxESS H3 Smart / H3-Pro."""

from __future__ import annotations

from typing import Any

from modbus_connection.model import gauge, int32, integer

from ..const import WorkMode
from ..model import FoxessComponent

# H3 Smart / H3-Pro register 49203 uses 1-based work mode values
H3_SMART_WORK_MODE_TO_RAW: dict[WorkMode, int] = {
    WorkMode.SELF_USE: 1,
    WorkMode.FEED_IN_FIRST: 2,
    WorkMode.BACK_UP: 3,
}
H3_SMART_RAW_TO_WORK_MODE: dict[int, WorkMode] = {
    v: k for k, v in H3_SMART_WORK_MODE_TO_RAW.items()
}


class FoxessH3SmartControl(FoxessComponent):
    """Writable configuration, work modes, and power limits for FoxESS H3 Smart / H3-Pro."""

    register_space = "holding"
    register_ranges = (
        (46501, 46502),
        (46607, 46611),
        (46616, 46617),
        (49203, 49203),
    )
    max_gap = 0
    max_span = 8

    import_power_limit = int32(46501, writable=True, unit="W")
    max_charge_current = gauge(46607, 0.1, signed=False, writable=True, unit="A")
    max_discharge_current = gauge(46608, 0.1, signed=False, writable=True, unit="A")
    min_soc = integer(46609, writable=True, unit="%")
    max_soc = integer(46610, writable=True, unit="%")
    min_soc_on_grid = integer(46611, writable=True, unit="%")
    export_power_limit = int32(46616, writable=True, unit="W")
    raw_work_mode = integer(49203, writable=True)

    def __init__(self, unit: Any) -> None:
        """Initialise H3 Smart control component with remote override state tracking."""
        super().__init__(unit)
        self.remote_enable: int = 0
        self.remote_timeout: int = 0
        self.remote_active_power: int = 0

    @property
    def work_mode(self) -> WorkMode | int | None:
        """Active work mode mapped from 49203 (1=Self Use, 2=Feed-in First, 3=Back-up)."""
        if self.raw_work_mode is None:
            return None
        return H3_SMART_RAW_TO_WORK_MODE.get(self.raw_work_mode, self.raw_work_mode)
