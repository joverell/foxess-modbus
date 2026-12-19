"""Hardware cumulative and daily energy counters for FoxESS H3 Smart / H3-Pro."""

from __future__ import annotations

from modbus_connection.model import uint32

from ..model import FoxessComponent


class FoxessH3SmartEnergy(FoxessComponent):
    """Inverter hardware cumulative and daily energy registers (holding 39601..39632)."""

    register_space = "holding"
    max_gap = 0
    max_span = 8

    # Solar generation (kWh)
    solar_energy_total = uint32(39601, scale=0.1, unit="kWh")
    solar_energy_today = uint32(39603, scale=0.1, unit="kWh")

    # Battery charge (kWh)
    battery_charge_energy_total = uint32(39605, scale=0.1, unit="kWh")
    battery_charge_energy_today = uint32(39607, scale=0.1, unit="kWh")

    # Battery discharge (kWh)
    battery_discharge_energy_total = uint32(39609, scale=0.1, unit="kWh")
    battery_discharge_energy_today = uint32(39611, scale=0.1, unit="kWh")

    # Grid feed-in / export (kWh)
    grid_export_energy_total = uint32(39613, scale=0.1, unit="kWh")
    grid_export_energy_today = uint32(39615, scale=0.1, unit="kWh")

    # Grid consumption / import (kWh)
    grid_import_energy_total = uint32(39617, scale=0.1, unit="kWh")
    grid_import_energy_today = uint32(39619, scale=0.1, unit="kWh")

    # Inverter yield (kWh)
    total_yield_total = uint32(39621, scale=0.1, unit="kWh")
    total_yield_today = uint32(39623, scale=0.1, unit="kWh")

    # Inverter input energy (kWh)
    input_energy_total = uint32(39625, scale=0.1, unit="kWh")
    input_energy_today = uint32(39627, scale=0.1, unit="kWh")

    # House load energy (kWh)
    load_energy_total = uint32(39629, scale=0.1, unit="kWh")
    load_energy_today = uint32(39631, scale=0.1, unit="kWh")

    @property
    def battery_throughput(self) -> float | None:
        """Total battery throughput (charge + discharge) in kWh."""
        if (
            self.battery_charge_energy_total is not None
            and self.battery_discharge_energy_total is not None
        ):
            return round(
                self.battery_charge_energy_total + self.battery_discharge_energy_total, 3
            )
        return None
