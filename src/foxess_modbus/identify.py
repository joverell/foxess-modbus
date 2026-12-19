"""Inverter model identification and factory helpers."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from modbus_connection import ModbusUnit
    from modbus_connection.model import Device


_SERIAL_PREFIXES: tuple[tuple[str, str], ...] = (
    ("60KB", "KH"),
    ("60KA", "KH"),
    ("60HB", "H1"),
    ("60HA", "H1"),
    ("60AB", "H1"),  # AC1 / AIO-H1
    ("60AA", "H1"),
    ("60HD", "H3_SMART"),  # H3 Smart (Gen2 three-phase, 39xxx/46xxx/49xxx map)
    ("60PB", "H3"),
    ("60PA", "H3"),
    ("60TB", "H3_PRO"),  # H3-Pro (6 strings)
    ("60TA", "H3_PRO"),
)

_MODEL_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"^KH", re.IGNORECASE), "KH"),
    (re.compile(r"^(?:H1|AC1|AIO-H1|P1)", re.IGNORECASE), "H1"),
    (re.compile(r"^(?:H3[-_ ]?PRO|P3[-_ ]?PRO)", re.IGNORECASE), "H3_PRO"),
    (
        re.compile(
            r"^(?:H3[-_ ]?SMART|H3-[\d.]+-(?:SMART|M)\b|P3-[\d.]+-SH|SK-HWR-[\d.]+ SMART|I-X[\d.]+|1K5-HI-\d+)",
            re.IGNORECASE,
        ),
        "H3_SMART",
    ),
    (re.compile(r"^(?:H3|AC3|AIO-H3|P3)", re.IGNORECASE), "H3"),
)


def _identify_model_or_none(identifier: str) -> str | None:
    """Identify inverter model family from serial number or model name, or return None."""
    cleaned = identifier.strip().upper()
    if not cleaned:
        return None

    # 1. Check serial prefix
    for prefix, family in _SERIAL_PREFIXES:
        if cleaned.startswith(prefix):
            return family

    # 2. Check model regex
    for pattern, family in _MODEL_PATTERNS:
        if pattern.search(cleaned):
            return family

    return None


def identify_model(identifier: str) -> str:
    """Identify inverter model family ('KH', 'H1', 'H3', 'H3_SMART', 'H3_PRO') from serial or model.

    Returns the identified family string, or 'KH' by default if unknown.
    """
    return _identify_model_or_none(identifier) or "KH"


def create_inverter(
    unit: ModbusUnit,
    *,
    serial_number: str | None = None,
    model: str | None = None,
) -> Device:
    """Instantiate the appropriate FoxESS inverter device for the given unit and model/serial."""
    # Lazy imports to avoid circular dependencies
    from .h1 import FoxessH1Inverter
    from .h3 import FoxessH3Inverter
    from .h3_pro import FoxessH3ProInverter
    from .h3_smart import FoxessH3SmartInverter
    from .kh10 import FoxessKH10Inverter

    family: str | None = None
    if model:
        family = _identify_model_or_none(model)
    if family is None and serial_number:
        family = _identify_model_or_none(serial_number)
    if family is None:
        family = "KH"

    if family == "H1":
        return FoxessH1Inverter(unit, serial_number=serial_number, model=model or "H1")
    if family == "H3_PRO":
        return FoxessH3ProInverter(unit, serial_number=serial_number, model=model or "H3-Pro")
    if family == "H3_SMART":
        return FoxessH3SmartInverter(unit, serial_number=serial_number, model=model or "H3-Smart")
    if family == "H3":
        return FoxessH3Inverter(unit, serial_number=serial_number, model=model or "H3")

    # Default to KH
    return FoxessKH10Inverter(unit, serial_number=serial_number, model=model or "KH10")


MODEL_FAMILY_TO_NAME: dict[str, str] = {
    "KH": "KH Series (KH7 - KH10.5)",
    "H3_SMART": "H3 Smart Series (H3-Smart / P3-SH)",
    "H3": "H3 Series (H3 / AC3)",
    "H3_PRO": "H3-Pro Series (15kW - 30kW)",
    "H1": "H1 / AC1 Series",
}


def _decode_foxess_ascii(words: list[int]) -> str:
    """Decode FoxESS ASCII registers handling both 1-char and 2-char per register formats."""
    if not words:
        return ""
    if (words[0] & 0xFF00) != 0:
        chars: list[int] = []
        for w in words:
            chars.append((w >> 8) & 0xFF)
            chars.append(w & 0xFF)
    else:
        chars = [w & 0xFF for w in words]

    out: list[str] = []
    for ch in chars:
        if 0x20 <= ch < 0x7F:
            out.append(chr(ch))
        else:
            break
    return "".join(out).strip()


async def async_detect_inverter(unit: ModbusUnit) -> tuple[str, str | None]:
    """Detect inverter model and serial number over Modbus.

    Returns (model_name, serial_number).
    """
    model_family: str | None = None
    serial_number: str | None = None

    # Read model name from holding registers 30000..30014 in safe <= 8 register chunks
    model_str = ""
    try:
        model_words_1 = list(await unit.read_holding_registers(30000, 8))
        model_words_2 = list(await unit.read_holding_registers(30008, 7))
        model_str = _decode_foxess_ascii(model_words_1 + model_words_2)
    except Exception:
        model_str = ""

    # Read serial number from holding registers 30016..30023
    try:
        serial_words = list(await unit.read_holding_registers(30016, 8))
        serial_str = _decode_foxess_ascii(serial_words)
        if serial_str and len(serial_str) >= 6:
            serial_number = serial_str
    except Exception:
        pass

    # Prefer explicit model string match first, then serial prefix match
    if model_str:
        model_family = _identify_model_or_none(model_str)
    if model_family is None and serial_number:
        model_family = _identify_model_or_none(serial_number)

    # Fallback register probes when model/serial did not match any known pattern
    if model_family is None:
        try:
            # 49203 is the work mode register unique to H3 Smart / H3-Pro
            await unit.read_holding_registers(49203, 1)
            model_family = "H3_SMART"
        except Exception:
            try:
                await unit.read_holding_registers(39070, 2)
                model_family = "KH"
            except Exception:
                try:
                    await unit.read_holding_registers(11000, 2)
                    model_family = "H1"
                except Exception:
                    model_family = "KH"

    model_name = MODEL_FAMILY_TO_NAME.get(model_family, "KH Series (KH7 - KH10.5)")
    return model_name, serial_number
