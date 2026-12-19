"""Unit tests for FoxESS H3 Smart three-phase hybrid inverter (60HD / 39xxx-49xxx map)."""

import pytest
from modbus_connection.mock import MockModbusConnection

from foxess_modbus import (
    FoxessH3SmartInverter,
    InverterState,
    WorkMode,
    create_inverter,
    identify_model,
)
from foxess_modbus.identify import async_detect_inverter


def _encode_1char(text: str, length: int) -> dict[int, int]:
    """Encode ASCII string as 1 character per register (low byte)."""
    return {i: (ord(text[i]) if i < len(text) else 0) for i in range(length)}


def _encode_2char(text: str, length: int) -> dict[int, int]:
    """Encode ASCII string as 2 characters per register (big-endian)."""
    padded = text.ljust(length * 2, "\x00")
    return {
        i: (ord(padded[2 * i]) << 8) | ord(padded[2 * i + 1])
        for i in range(length)
    }


@pytest.fixture
def h3_smart_unit():
    """Create a mock unit with representative FoxESS H3 Smart holding registers."""
    conn = MockModbusConnection()
    unit = conn.for_unit(247)

    unit.holding.update({
        # Firmware versions (hex)
        36001: 0x0153,  # Master 1.53
        36002: 0x0102,  # Slave 1.02
        36003: 0x0125,  # Manager 1.25

        # Battery (37609..37612 read individually) + BMS (37617..37632)
        37609: 4050,   # Voltage: 405.0 V
        37610: 100,    # Current: 10.0 A (discharging)
        37611: 245,    # Temp: 24.5 C
        37612: 82,     # SoC: 82%
        37617: 260,    # Cell temp high: 26.0 C
        37618: 230,    # Cell temp low: 23.0 C
        37619: 3320,   # Cell mV high: 3320 mV
        37620: 3305,   # Cell mV low: 3305 mV
        37624: 99,     # SoH: 99%
        37632: 1250,   # kWh remaining: 12.50 kWh

        # Grid CT meter total power: +2500.0 W export (raw 25000 * 0.1 W)
        38814: 0, 38815: 25000,

        # Inverter status (39063 bit2 = On Grid, 39065 = 0) & temp (39141)
        39063: 0x0004,
        39064: 0x0000,
        39065: 0x0000,
        39141: 425,    # 42.5 C

        # PV strings (4 strings)
        39070: 5200, 39071: 800,  # PV1: 520.0 V, 8.00 A
        39072: 5100, 39073: 750,  # PV2: 510.0 V, 7.50 A
        39074: 5000, 39075: 700,  # PV3: 500.0 V, 7.00 A
        39076: 4950, 39077: 650,  # PV4: 495.0 V, 6.50 A
        39279: 0, 39280: 4160,    # PV1 Power: 4160 W
        39281: 0, 39282: 3825,    # PV2 Power: 3825 W
        39283: 0, 39284: 3500,    # PV3 Power: 3500 W
        39285: 0, 39286: 3217,    # PV4 Power: 3217 W

        # Three-phase grid voltages, currents (0.001 A), inverter power, freq
        39123: 2350, 39124: 2360, 39125: 2345,  # V R/S/T
        39126: 0, 39127: 15000,  # Current R: 15.000 A
        39128: 0, 39129: 14500,  # Current S: 14.500 A
        39130: 0, 39131: 14800,  # Current T: 14.800 A
        39134: 0, 39135: 10500,  # Total inverter AC power: 10500 W
        39139: 5000,             # Frequency: 50.00 Hz

        # EPS telemetry
        39201: 2300, 39202: 2305, 39203: 2295,
        39212: 0, 39213: 300,
        39214: 0, 39215: 250,
        39216: 0, 39217: 200,

        # House load power: 3500 W
        39225: 0, 39226: 3500,

        # Battery power: +4050 W discharging
        39237: 0, 39238: 4050,

        # Per-phase inverter active power
        39248: 0, 39249: 3500,
        39250: 0, 39251: 3500,
        39252: 0, 39253: 3500,

        # Hardware energy counters (39601..39632, scale 0.1 kWh)
        39601: 0, 39602: 12345,  # Solar total: 1234.5 kWh
        39603: 0, 39604: 456,    # Solar today: 45.6 kWh
        39605: 0, 39606: 5000,   # Battery charge total: 500.0 kWh
        39607: 0, 39608: 120,    # Battery charge today: 12.0 kWh
        39609: 0, 39610: 4800,   # Battery discharge total: 480.0 kWh
        39611: 0, 39612: 110,    # Battery discharge today: 11.0 kWh
        39613: 0, 39614: 8000,   # Grid export total: 800.0 kWh
        39615: 0, 39616: 250,    # Grid export today: 25.0 kWh
        39617: 0, 39618: 3000,   # Grid import total: 300.0 kWh
        39619: 0, 39620: 50,     # Grid import today: 5.0 kWh
        39621: 0, 39622: 11500,  # Yield total: 1150.0 kWh
        39623: 0, 39624: 410,    # Yield today: 41.0 kWh
        39625: 0, 39626: 1000,   # Input energy total: 100.0 kWh
        39627: 0, 39628: 10,     # Input energy today: 1.0 kWh
        39629: 0, 39630: 7000,   # Load total: 700.0 kWh
        39631: 0, 39632: 180,    # Load today: 18.0 kWh

        # Control registers
        46501: 0, 46502: 15000,  # Import limit: 15000 W
        46607: 300,              # Max charge current: 30.0 A
        46608: 300,              # Max discharge current: 30.0 A
        46609: 15,               # Min SoC: 15%
        46610: 100,              # Max SoC: 100%
        46611: 20,               # Min SoC on grid: 20%
        46616: 0, 46617: 10000,  # Export limit: 10000 W
        49203: 1,                # Work Mode: 1 = Self Use
        46001: 0, 46002: 0, 46003: 0, 46004: 0,
    })
    return unit


@pytest.mark.asyncio
async def test_h3_smart_telemetry_and_settings(h3_smart_unit):
    """Verify full telemetry and settings polling on FoxESS H3 Smart."""
    inverter = FoxessH3SmartInverter(h3_smart_unit, serial_number="60HD15012345678")
    assert inverter.model == "H3-Smart"

    report = await inverter.async_update()
    assert report.complete
    assert {"pv", "battery", "bms", "energy", "grid", "inverter", "control", "versions"} <= report.updated

    # PV
    assert inverter.pv.pv1_voltage == pytest.approx(520.0)
    assert inverter.pv.pv1_current == pytest.approx(8.0)
    assert inverter.pv.pv_power_total == pytest.approx(4160 + 3825 + 3500 + 3217)

    # Grid & CT meter
    assert inverter.grid.voltage_r == pytest.approx(235.0)
    assert inverter.grid.current_r == pytest.approx(15.0)
    assert inverter.grid.frequency == pytest.approx(50.0)
    assert inverter.grid.ct_meter_power == pytest.approx(2500.0)
    assert inverter.grid.grid_export_power == pytest.approx(2500.0)
    assert inverter.grid.grid_import_power == pytest.approx(0.0)
    assert inverter.grid.load_power == 3500
    assert inverter.grid.eps_power_total == pytest.approx(750.0)

    # Battery & BMS
    assert inverter.battery.voltage == pytest.approx(405.0)
    assert inverter.battery.soc == 82
    assert inverter.battery.power == 4050
    assert inverter.battery.discharge_power == pytest.approx(4050.0)
    assert inverter.battery.charge_power == pytest.approx(0.0)
    assert inverter.bms.battery_soh == 99
    assert inverter.bms.bms_kwh_remaining == pytest.approx(12.50)

    # Energy
    assert inverter.energy.solar_energy_total == pytest.approx(1234.5)
    assert inverter.energy.battery_throughput == pytest.approx(980.0)

    # Inverter state & firmware versions
    assert inverter.inverter.state == InverterState.ON_GRID
    assert inverter.inverter.inverter_temp == pytest.approx(42.5)
    assert inverter.inverter.master_version == 0x0153

    # Control
    assert inverter.control.work_mode == WorkMode.SELF_USE
    assert inverter.control.min_soc == 15
    assert inverter.control.export_power_limit == 10000
    assert inverter.control.import_power_limit == 15000


@pytest.mark.asyncio
async def test_h3_smart_control_writes(h3_smart_unit):
    """Verify work mode mapping (49203) and remote force charge/discharge (46001..46004)."""
    inverter = FoxessH3SmartInverter(h3_smart_unit, serial_number="60HD15012345678")
    await inverter.async_update_settings()

    await inverter.async_set_work_mode(WorkMode.FEED_IN_FIRST)
    assert h3_smart_unit.holding[49203] == 2

    await inverter.async_set_work_mode(WorkMode.BACK_UP)
    assert h3_smart_unit.holding[49203] == 3

    await inverter.async_set_force_charge(power_w=5000, max_soc=100, timeout_sec=1800)
    assert h3_smart_unit.holding[46001] == 1
    assert h3_smart_unit.holding[46002] == 1800
    # -5000 as 32-bit two's complement: 0xFFFF_EC78
    assert h3_smart_unit.holding[46003] == 0xFFFF
    assert h3_smart_unit.holding[46004] == (-5000) & 0xFFFF

    await inverter.async_clear_overrides()
    assert h3_smart_unit.holding[46001] == 0
    assert h3_smart_unit.holding[49203] == 1


@pytest.mark.asyncio
async def test_h3_smart_autodetect_variants():
    """Verify async_detect_inverter detects H3 Smart from 1-char, 2-char, serial, and 49203 probe."""
    # 1. 1-char per register model string + 60HD serial
    conn1 = MockModbusConnection()
    unit1 = conn1.for_unit(247)
    for offset, val in _encode_1char("H3-15.0-Smart", 15).items():
        unit1.holding[30000 + offset] = val
    for offset, val in _encode_2char("60HD15012345678", 8).items():
        unit1.holding[30016 + offset] = val
    model_name, serial = await async_detect_inverter(unit1)
    assert model_name == "H3 Smart Series (H3-Smart / P3-SH)"
    assert serial == "60HD15012345678"

    # 2. Unknown/empty model string + 60HD serial
    conn2 = MockModbusConnection()
    unit2 = conn2.for_unit(247)
    for offset, val in _encode_2char("60HD15098765432", 8).items():
        unit2.holding[30016 + offset] = val
    model_name2, serial2 = await async_detect_inverter(unit2)
    assert model_name2 == "H3 Smart Series (H3-Smart / P3-SH)"
    assert serial2 == "60HD15098765432"

    # 3. No 30000 registers, falls back to 49203 probe
    conn3 = MockModbusConnection()
    unit3 = conn3.for_unit(247)
    unit3.holding[49203] = 1
    model_name3, serial3 = await async_detect_inverter(unit3)
    assert model_name3 == "H3 Smart Series (H3-Smart / P3-SH)"
    assert serial3 is None


def test_h3_smart_identification_and_factory(h3_smart_unit):
    """Verify H3 Smart serial prefixes, model patterns, and factory instantiation."""
    assert identify_model("60HD15012345678") == "H3_SMART"
    assert identify_model("H3-15.0-Smart") == "H3_SMART"
    assert identify_model("H3-10.0-M") == "H3_SMART"
    assert identify_model("P3-8.0-SH") == "H3_SMART"
    assert identify_model("H3 Smart Series (H3-Smart / P3-SH)") == "H3_SMART"

    inv = create_inverter(h3_smart_unit, serial_number="60HD15012345678")
    assert isinstance(inv, FoxessH3SmartInverter)

    inv_explicit = create_inverter(h3_smart_unit, model="H3 Smart Series (H3-Smart / P3-SH)")
    assert isinstance(inv_explicit, FoxessH3SmartInverter)
