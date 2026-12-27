"""Hardware cumulative and daily energy counters for FoxESS KH10."""

from __future__ import annotations

from modbus_connection.model import gauge, uint32

from ..model import FoxessComponent


class FoxessKH10Energy(FoxessComponent):
    """Inverter hardware cumulative and daily energy registers (holding 32000..32023).

    Uses max_span = 6 with explicit 6-register ranges so every read covers two
    [uint32 total, uint16 today] groups, preventing 9-register reads from
    overflowing the FoxESS KH10 AUX UART FIFO and corrupting trailing registers.
    """

    register_space = "holding"
    register_ranges = (
        (32000, 32005),  # Solar + Battery charge (6 regs)
        (32006, 32011),  # Battery discharge + Grid export (6 regs)
        (32012, 32017),  # Grid import + Total yield (6 regs)
        (32018, 32023),  # Input energy + House load (6 regs)
    )
    max_gap = 0
    max_span = 6

    # Solar generation (kWh)
    solar_energy_total = uint32(32000, scale=0.1, unit="kWh")
    solar_energy_today = gauge(32002, 0.1, signed=False, unit="kWh")

    # Battery charge (kWh)
    battery_charge_energy_total = uint32(32003, scale=0.1, unit="kWh")
    battery_charge_energy_today = gauge(32005, 0.1, signed=False, unit="kWh")

    # Battery discharge (kWh)
    battery_discharge_energy_total = uint32(32006, scale=0.1, unit="kWh")
    battery_discharge_energy_today = gauge(32008, 0.1, signed=False, unit="kWh")

    # Grid feed-in / export (kWh)
    grid_export_energy_total = uint32(32009, scale=0.1, unit="kWh")
    grid_export_energy_today = gauge(32011, 0.1, signed=False, unit="kWh")

    # Grid consumption / import (kWh)
    grid_import_energy_total = uint32(32012, scale=0.1, unit="kWh")
    grid_import_energy_today = gauge(32014, 0.1, signed=False, unit="kWh")

    # Inverter yield (kWh)
    total_yield_total = uint32(32015, scale=0.1, unit="kWh")
    total_yield_today = gauge(32017, 0.1, signed=False, unit="kWh")

    # Inverter input energy (kWh)
    input_energy_total = uint32(32018, scale=0.1, unit="kWh")
    input_energy_today = gauge(32020, 0.1, signed=False, unit="kWh")

    # House load energy (kWh)
    load_energy_total = uint32(32021, scale=0.1, unit="kWh")
    load_energy_today = gauge(32023, 0.1, signed=False, unit="kWh")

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
