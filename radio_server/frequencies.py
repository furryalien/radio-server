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
_OTHER = "Other services"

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
    CommonFrequency("Marine 16", _OTHER, 156_800_000, notes="Distress and calling"),
    CommonFrequency("MURS 4", _OTHER, 154_570_000, notes="Blue dot"),
    CommonFrequency("MURS 5", _OTHER, 154_600_000, notes="Green dot"),
    CommonFrequency("FRS 1", _OTHER, 462_562_500, mode="NFM"),
    CommonFrequency("GMRS 20", _OTHER, 462_675_000, notes="Travel channel"),
)

#: How near counts as being on the channel. A signal this close still lands inside it, and a radio may
#: store a frequency as a rounded float.
_NEAR_HZ = 5_000


def receive_only_name(hz: int | None) -> str | None:
    """The listed channel at ``hz`` if this server must not transmit there, else ``None``."""
    if hz is None:
        return None
    return next(
        (c.name for c in COMMON_FREQUENCIES if c.receive_only and abs(c.frequency - hz) < _NEAR_HZ),
        None,
    )


def tunable(limits: tuple[int, int] | None) -> tuple[CommonFrequency, ...]:
    """The channels inside ``limits`` (lowest and highest Hz), or all of them when it is ``None``."""
    if limits is None:
        return COMMON_FREQUENCIES
    low, high = limits
    return tuple(c for c in COMMON_FREQUENCIES if low <= c.frequency <= high)
