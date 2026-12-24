"""The radio's own menu settings that the server may read and change (ADR 0189). Pure; no I/O.

Addresses, ranges, units and fallbacks mirror F4HWN v4.x for the classic UV-K5/K6: ``settings.c``
(``SETTINGS_InitEEPROM``) for where each lives and what an out-of-range byte means, ``app/menu.c`` and
``ui/menu.c`` for its limits and wording. The V3 keeps them elsewhere and is not covered.

**Left out on purpose.** VOX: with it on, audio arriving from the server would key the radio by itself,
outside every key-up check and the transmitter time-out. The transmit band lock: it decides where the
radio may transmit, which is not a thing to change from a browser. Dual watch: its stored value also names the main VFO,
so it can contradict the radio, and a tune from the server puts both VFOs on one channel anyway.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass

__all__ = ["RadioSetting", "CLASSIC_SETTINGS", "SETTINGS_BLOCKS", "decode", "describe",
           "encode", "validate"]


@dataclass(frozen=True)
class RadioSetting:
    key: str
    group: str
    label: str
    description: str
    address: int
    #: ``(stored value, what the radio's menu calls it)``, in menu order.
    options: tuple[tuple[int, str], ...]
    #: What the firmware uses when the stored value is not one of the options.
    default: int
    shift: int = 0
    mask: int = 0xFF

    def read(self, byte: int) -> int:
        value = (byte >> self.shift) & self.mask
        return value if value in dict(self.options) else self.default

    def write(self, byte: int, value: int) -> int:
        """``byte`` with only this setting's bits replaced."""
        return (byte & ~(self.mask << self.shift) & 0xFF) | (value << self.shift)


def _span(seconds: int) -> str:
    minutes, rest = divmod(seconds, 60)
    return f"{minutes} min {rest} s" if minutes and rest else f"{minutes} min" if minutes else f"{rest} s"


_OFF_ON = ((0, "Off"), (1, "On"))

CLASSIC_SETTINGS: tuple[RadioSetting, ...] = (
    RadioSetting("squelch", "Receive", "Squelch",
                 "How strong a signal must be before the radio opens. 0 is always open, which the "
                 "server hears as constant static.",
                 0x0E71, tuple((n, "0 (always open)" if n == 0 else str(n)) for n in range(10)), 1),
    RadioSetting("tail_tone", "Receive", "Squelch tail elimination",
                 "Mute the burst of noise at the end of a transmission.",
                 0x0E7E, _OFF_ON, 0, mask=1),
    RadioSetting("battery_save", "Receive", "Battery save",
                 "Sleep between checks for a signal. Higher saves more and can clip the start of a call.",
                 0x0E7B, ((0, "Off"), *((n, f"1:{n}") for n in range(1, 6))), 4),
    RadioSetting("tx_timeout", "Transmit", "Radio's transmit time-out",
                 "The radio stops transmitting after this long. Separate from the server's own limit.",
                 0x0E72, tuple((n, _span((n + 1) * 5)) for n in range(5, 180)), 11),
    RadioSetting("mic_gain", "Transmit", "Mic gain",
                 "Transmit audio level, including audio from the server.",
                 0x0E77, ((0, "+1.5 dB"), (1, "+4 dB"), (2, "+8 dB"), (3, "+12 dB"), (4, "+15.5 dB")), 4),
    RadioSetting("roger", "Transmit", "Roger beep",
                 "A sound sent at the end of each transmission.",
                 0x0EA9, ((0, "Off"), (1, "Roger"), (2, "MDC")), 0),
    RadioSetting("repeater_tail", "Transmit", "Repeater tail elimination",
                 "Extra time at the end of a transmission to hide a repeater's squelch tail.",
                 0x0EAA, ((0, "Off"), *((n, f"{n * 100} ms") for n in range(1, 11))), 0),
    RadioSetting("backlight", "Screen and keys", "Backlight",
                 "How long the screen stays lit.",
                 0x0E7D, ((0, "Off"), *((n, _span(n * 5)) for n in range(1, 61)), (61, "Always on")), 12),
    RadioSetting("brightness", "Screen and keys", "Brightness",
                 "Screen brightness while lit.",
                 0x0E78, tuple((n, str(n)) for n in range(11)), 10, mask=0x0F),
    RadioSetting("beep", "Screen and keys", "Key beep",
                 "Beep when a key is pressed.", 0x0E90, _OFF_ON, 1, mask=1),
    RadioSetting("auto_lock", "Screen and keys", "Automatic keypad lock",
                 "Lock the keypad after this long without a key press.",
                 0x0E96, ((0, "Off"), *((n, _span(n * 15)) for n in range(1, 41))), 0),
)

#: The 8-byte blocks those settings live in: what is read, and the most that is ever written.
SETTINGS_BLOCKS: tuple[int, ...] = tuple(sorted({s.address & ~7 for s in CLASSIC_SETTINGS}))

_BY_KEY = {s.key: s for s in CLASSIC_SETTINGS}


def validate(values: Mapping[str, int]) -> None:
    """Raise ``ValueError`` naming the first problem. Runs before the radio is touched."""
    if not values:
        raise ValueError("no settings to change")
    for key, value in values.items():
        setting = _BY_KEY.get(key)
        if setting is None:
            raise ValueError(f"{key!r} is not a radio setting this server can change")
        if isinstance(value, bool) or not isinstance(value, int) or value not in dict(setting.options):
            raise ValueError(f"{key}: {value!r} is not one of the radio's choices")


def decode(byte_at: Callable[[int], int]) -> dict[str, int]:
    return {s.key: s.read(byte_at(s.address)) for s in CLASSIC_SETTINGS}


def encode(blocks: Mapping[int, bytes], values: Mapping[str, int]) -> dict[int, bytes]:
    """The blocks that must be rewritten to hold ``values``, every other bit unchanged."""
    new = {base: bytearray(data) for base, data in blocks.items()}
    for key, value in values.items():
        s = _BY_KEY[key]
        block = new[s.address & ~7]
        block[s.address & 7] = s.write(block[s.address & 7], value)
    return {base: bytes(data) for base, data in new.items() if bytes(data) != blocks[base]}


def describe(values: Mapping[str, int]) -> list[dict]:
    """The settings as the API serves them: enough to draw a form, with no table in the client."""
    return [
        {
            "key": s.key, "group": s.group, "label": s.label, "description": s.description,
            "value": values[s.key], "options": [{"value": v, "label": t} for v, t in s.options],
        }
        for s in CLASSIC_SETTINGS
    ]
