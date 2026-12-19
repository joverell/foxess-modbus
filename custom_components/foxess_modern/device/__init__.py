"""FoxESS Modbus device library."""

from .const import InverterState, WorkMode
from .h1.device import FoxessH1Inverter
from .h3.device import FoxessH3Inverter
from .h3_pro.device import FoxessH3ProInverter
from .h3_smart.device import FoxessH3SmartInverter
from .identify import create_inverter, identify_model
from .kh10.device import FoxessKH10Inverter

FoxessKHInverter = FoxessKH10Inverter

__all__ = [
    "FoxessH1Inverter",
    "FoxessH3Inverter",
    "FoxessH3ProInverter",
    "FoxessH3SmartInverter",
    "FoxessKH10Inverter",
    "FoxessKHInverter",
    "InverterState",
    "WorkMode",
    "create_inverter",
    "identify_model",
]
