"""Well-known US frequencies, offered as one-tap buttons (ADR 0193). Pure data; imports nothing.

``receive_only`` is enforced, not advisory: every backend refuses to key up on one of those
frequencies (`backends.base.refuse_if_receive_only`). A tap must not leave Talk, a station ID or a
network link one key-up away from transmitting on a weather or marine channel.
"""

from __future__ import annotations

from dataclasses import dataclass

__all__ = ["COMMON_FREQUENCIES", "CommonFrequency", "receive_only_name", "tunable"]


@dataclass(frozen=True)
class CommonFrequency:
    name: str
    group: str
    frequency: int
    mode: str = "FM"
    receive_only: bool = True
    notes: str = ""


_WEATHER = "NOAA Weather Radio"
_HAM = "Amateur"
_BEACONS = "Beacons"
# Where 47 CFR 97.203(d) lets a beacon run unattended: 144.275-144.300, 222.05-222.06 and
# 432.300-432.400 MHz. Narrow FM, spaced so the whole signal stays inside. 50.06-50.08 MHz is left out on
# purpose: these radios key Morse as a tone on FM, which 97.305(c) does not allow below 50.1 MHz.
_TX_BEACONS = "Transmit beacons (US)"
_GMRS = "GMRS and FRS (receive only)"
_OTHER = "Other services"

_SAR_NOTE = "Search-and-rescue beacon (Cospas-Sarsat): half-second data bursts, about 50 s apart"
_FED_LOW = (163.4, 163.6, 163.8, 164.0, 164.85, 165.8, 166.425, 166.65, 167.2, 167.8)
_FED_SHARED = (163.1, 168.35, 408.4, 409.05)


def _federal(name: str, mhz: tuple[float, ...], notes: str) -> tuple[CommonFrequency, ...]:
    return tuple(
        CommonFrequency(f"{name} {n}", _BEACONS, round(f * 1e6), mode="NFM", notes=notes)
        for n, f in enumerate(mhz, 1)
    )


def _gmrs() -> tuple[CommonFrequency, ...]:
    """The 22 shared FRS/GMRS channels and the eight GMRS repeater inputs."""
    low, high, main = 462_562_500, 467_562_500, 462_550_000
    # Narrow where every FRS radio is narrow; wide on the channels GMRS repeaters use.
    out = [
        CommonFrequency(f"GMRS {n + 1 + 7 * bank}", _GMRS, base + 25_000 * n, mode="NFM")
        for bank, base in enumerate((low, high))
        for n in range(7)
    ]
    out += [
        CommonFrequency(
            f"GMRS {15 + n}", _GMRS, main + 25_000 * n,
            notes="Repeater output" + ("; travel channel" if n == 5 else ""),
        )
        for n in range(8)
    ]
    out += [
        CommonFrequency(
            f"GMRS {15 + n} input", _GMRS, main + 5_000_000 + 25_000 * n,
            notes="Repeater input: only stations near you are heard",
        )
        for n in range(8)
    ]
    return tuple(out)


COMMON_FREQUENCIES: tuple[CommonFrequency, ...] = (
    # The channel numbers printed on weather receivers, which are not in frequency order.
    CommonFrequency("WX1", _WEATHER, 162_550_000),
    CommonFrequency("WX2", _WEATHER, 162_400_000),
    CommonFrequency("WX3", _WEATHER, 162_475_000),
    CommonFrequency("WX4", _WEATHER, 162_425_000),
    CommonFrequency("WX5", _WEATHER, 162_450_000),
    CommonFrequency("WX6", _WEATHER, 162_500_000),
    CommonFrequency("WX7", _WEATHER, 162_525_000),
    CommonFrequency("6 m calling", _HAM, 52_525_000, receive_only=False),
    CommonFrequency("2 m calling", _HAM, 146_520_000, receive_only=False),
    CommonFrequency("1.25 m calling", _HAM, 223_500_000, receive_only=False),
    CommonFrequency("70 cm calling", _HAM, 446_000_000, receive_only=False),
    # Inside amateur bands, but voice does not belong on either.
    CommonFrequency("APRS", _HAM, 144_390_000, notes="Data bursts, not voice"),
    CommonFrequency("ISS downlink", _HAM, 145_800_000, notes="Heard only while the station is overhead"),
    CommonFrequency("2 m beacon 1", _TX_BEACONS, 144_280_000, mode="NFM", receive_only=False),
    CommonFrequency("2 m beacon 2", _TX_BEACONS, 144_285_000, mode="NFM", receive_only=False),
    CommonFrequency("2 m beacon 3", _TX_BEACONS, 144_290_000, mode="NFM", receive_only=False),
    CommonFrequency("2 m beacon 4", _TX_BEACONS, 144_295_000, mode="NFM", receive_only=False),
    CommonFrequency(
        "1.25 m beacon", _TX_BEACONS, 222_055_000, mode="NFM", receive_only=False,
        notes="Many UV-K5s will not transmit on this band, or do so poorly",
    ),
    CommonFrequency("70 cm beacon 1", _TX_BEACONS, 432_310_000, mode="NFM", receive_only=False),
    CommonFrequency("70 cm beacon 2", _TX_BEACONS, 432_330_000, mode="NFM", receive_only=False),
    CommonFrequency("70 cm beacon 3", _TX_BEACONS, 432_350_000, mode="NFM", receive_only=False),
    CommonFrequency("70 cm beacon 4", _TX_BEACONS, 432_370_000, mode="NFM", receive_only=False),
    CommonFrequency("70 cm beacon 5", _TX_BEACONS, 432_390_000, mode="NFM", receive_only=False),
    CommonFrequency("SAR B", _BEACONS, 406_025_000, mode="NFM", notes=_SAR_NOTE),
    CommonFrequency("SAR C", _BEACONS, 406_028_000, mode="NFM", notes=_SAR_NOTE),
    CommonFrequency("SAR F", _BEACONS, 406_037_000, mode="NFM", notes=_SAR_NOTE),
    CommonFrequency("SAR G", _BEACONS, 406_040_000, mode="NFM", notes=_SAR_NOTE),
    CommonFrequency("SAR 406.050", _BEACONS, 406_050_000, mode="NFM", notes=_SAR_NOTE),
    *_federal("Fed low-power", _FED_LOW, "Federal low-power channel; any use, not only beacons"),
    *_federal("Fed shared", _FED_SHARED, "Federal itinerant channel; any use, not only beacons"),
    *_gmrs(),
    CommonFrequency("Marine 16", _OTHER, 156_800_000, notes="Distress and calling"),
    CommonFrequency("MURS 4", _OTHER, 154_570_000, notes="Blue dot"),
    CommonFrequency("MURS 5", _OTHER, 154_600_000, notes="Green dot"),
)

#: How near counts as being on the channel. A signal this close still lands inside it, and a radio may
#: store a frequency as a rounded float.
_NEAR_HZ = 5_000

#: Satellites listen to all of this for distress beacons, so none of it may be transmitted on, listed
#: channel or not.
_DISTRESS_HZ = (406_000_000, 406_100_000)


def receive_only_name(hz: int | None) -> str | None:
    """The listed channel at ``hz`` if this server must not transmit there, else ``None``."""
    if hz is None:
        return None
    # The nearest, because the search-and-rescue channels are only 3 kHz apart.
    nearest = min(
        (c for c in COMMON_FREQUENCIES if c.receive_only), key=lambda c: abs(c.frequency - hz)
    )
    if abs(nearest.frequency - hz) < _NEAR_HZ:
        return nearest.name
    low, high = _DISTRESS_HZ
    return "The 406 MHz distress beacon band" if low - _NEAR_HZ < hz < high + _NEAR_HZ else None


def tunable(limits: tuple[int, int] | None) -> tuple[CommonFrequency, ...]:
    """The channels inside ``limits`` (lowest and highest Hz), or all of them when it is ``None``."""
    if limits is None:
        return COMMON_FREQUENCIES
    low, high = limits
    return tuple(c for c in COMMON_FREQUENCIES if low <= c.frequency <= high)
