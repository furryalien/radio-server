"""The memory tuner on the classic UV-K5, and its refusal of radios it does not know (ADR 0188)."""

from __future__ import annotations

import struct

import pytest

from radio_server.backends.uvk5 import frames as f
from radio_server.backends.uvk5.tuner import EepromTuner, TuneError
from radio_server.backends.uvk5.vfo import (
    CLASSIC_LAYOUT,
    V3_LAYOUT,
    VfoImage,
    attr_addr,
    freq_channel,
    layout_for_version,
    vfo_addr,
)

from .test_uvk5_tuner import FakeEepromRadio

SIMPLEX_2M = VfoImage(146_520_000, 146_520_000)
REPEATER_2M = VfoImage(146_940_000, 146_340_000, ctcss_tenths=1000)
REPEATER_70CM = VfoImage(442_100_000, 447_100_000, ctcss_tenths=1072)
STEPS = (250, 500, 625, 1000, 1250, 2500, 833, 1)     # frequencies.c, gStepFrequencyTable


def _round_to_step(freq: int, step: int) -> int:
    """`FREQUENCY_RoundToStep`, line for line (the 8.33 kHz case is never stored)."""
    if step == 1:
        return freq
    if step >= 1000:
        step //= 2
    return (freq + (step + 1) // 2) // step * step


class ClassicRadio(FakeEepromRadio):
    """An 8 KB chip whose addresses WRAP, as the real one's do. No firmware bounds check is modelled,
    so a write to a V3 address damages this radio exactly as it would an unguarded one."""

    def __init__(self, version=b"F4HWN v4.3", **kw):
        super().__init__(size=0x2000, version=version, **kw)
        for channel in range(200):                      # a full set of saved channels and names
            self.mem[channel * 16:channel * 16 + 16] = bytes([channel]) * 16
            self.mem[0x0F50 + channel * 16:0x0F50 + channel * 16 + 16] = b"NAME".ljust(16, b"\0")
        self.mem[0x0E80:0x0E88] = bytes([7, 7, 205, 9, 9, 205, 0xAA, 0xBB])
        self.mem[0x0F40:0x0F48] = bytes([0, 0xFF, 0xFF, 0xFF, 0xFF, 1, 0, 0xFB])

    def request(self, msg, match, timeout=None, *, wire_timeout=None):
        if isinstance(msg, (f.EepromRead, f.EepromWrite)) and msg.offset >= 0x2000:
            raise AssertionError(f"touched {msg.offset:#06x}, which wraps on this chip")
        return super().request(msg, match, timeout)

    def boots_onto(self) -> list[tuple[int, int, int]]:
        """(rx, offset, tx-type/code word) per VFO, the way `RADIO_ConfigureChannel` loads them."""
        out = []
        for vfo in (0, 1):
            channel = self.mem[0x0E80 + vfo * 3]
            assert 200 <= channel <= 206
            base = 0x0C80 + (channel - 200) * 32 + vfo * 16
            rx, offset = struct.unpack("<II", self.mem[base:base + 8])
            step = STEPS[self.mem[base + 14]]
            assert self.mem[base + 12] != 0xFF           # would load as TX_LOCK
            out.append((_round_to_step(rx, step) * 10, _round_to_step(offset, step) * 10,
                        self.mem[base + 9]))
        return out


def _tuner(radio):
    return EepromTuner(radio, sleep=lambda _s: None)


@pytest.mark.parametrize("image", [SIMPLEX_2M, REPEATER_2M, REPEATER_70CM])
def test_a_classic_radio_boots_onto_the_exact_channel(image):
    radio = ClassicRadio()
    _tuner(radio).apply(image)
    assert radio.resets == 1
    assert radio.boots_onto() == [(image.rx_hz, image.offset_hz, image.ctcss_index)] * 2


def test_a_classic_tune_changes_only_the_band_vfo_and_the_selection():
    radio = ClassicRadio()
    before = bytes(radio.mem)
    _tuner(radio).apply(SIMPLEX_2M)
    changed = {i for i, (a, b) in enumerate(zip(before, radio.mem, strict=True)) if a != b}
    band3 = set(range(0x0CC0, 0x0CE0))
    assert changed <= band3 | {0x0D60 + 202} | {0x0E80, 0x0E82, 0x0E83, 0x0E85}
    # The memory channel each VFO returns to, and the bytes past the indices, are the operator's.
    assert (radio.mem[0x0E81], radio.mem[0x0E84]) == (7, 9)
    assert bytes(radio.mem[0x0E86:0x0E88]) == b"\xAA\xBB"


def test_a_programmed_attribute_keeps_its_compander_and_scan_lists():
    radio = ClassicRadio()
    radio.mem[0x0D60 + 202] = 0xEA
    _tuner(radio).apply(SIMPLEX_2M)
    assert radio.mem[0x0D60 + 202] == 0xEA


@pytest.mark.parametrize("version", [
    b"2.01.26", b"k5_2.01.32", b"7.00.07", b"EGZUMER v0.22", b"F4HWN v3.9", b"F4HWN v6.0", b"",
    b"xF4HWN v4.3",
])
def test_an_unknown_firmware_is_refused_before_anything_is_read_or_written(version):
    radio = ClassicRadio(version=version)
    before = bytes(radio.mem)
    with pytest.raises(TuneError, match="does not know where"):
        _tuner(radio).apply(SIMPLEX_2M)
    assert bytes(radio.mem) == before and radio.writes == [] and radio.resets == 0


def test_the_layout_follows_the_radio_when_it_is_swapped():
    """The handshake decides every time: one server, a different radio on the cable."""
    radio = ClassicRadio()
    tuner = _tuner(radio)
    tuner.apply(SIMPLEX_2M)
    radio.version = b"2.01.26"
    with pytest.raises(TuneError):
        tuner.apply(REPEATER_2M)


def test_350_mhz_is_refused_while_the_radio_would_substitute_433():
    radio = ClassicRadio()
    image = VfoImage(380_000_000, 380_000_000)
    radio.mem[0x0F45] = 0
    with pytest.raises(TuneError, match="350"):
        _tuner(radio).apply(image)
    assert radio.writes == []
    radio.mem[0x0F45] = 1
    _tuner(radio).apply(image)
    assert radio.boots_onto()[0][0] == 380_000_000


@pytest.mark.parametrize("rx_hz", [
    146_520_000, 145_145_000, 146_512_500, 446_006_250, 147_555_000, 118_008_330, 441_002_500,
])
@pytest.mark.parametrize("offset", [0, 600_000, 5_000_000])
def test_the_stored_step_never_moves_the_channel(rx_hz, offset):
    """A 12.5 kHz step, stored for every channel until now, puts 146.520 on 146.51875."""
    image = VfoImage(rx_hz, rx_hz + offset)
    record = image.pack_eeprom()
    rx, off = struct.unpack("<II", record[:8])
    step = STEPS[record[14]]
    assert (_round_to_step(rx, step), _round_to_step(off, step)) == (rx, off)
    assert _round_to_step(14_652_000, 1250) == 14_651_875      # the bug, as arithmetic


def test_the_version_picks_the_layout():
    assert layout_for_version("F4HWN v4.3") is CLASSIC_LAYOUT
    assert layout_for_version("F4HWN v5.7.0") is V3_LAYOUT


def test_the_v3_layout_is_the_one_already_proven():
    for band in range(7):
        assert V3_LAYOUT.channel(band) == freq_channel(band)
        assert V3_LAYOUT.attr_addr(band) == attr_addr(freq_channel(band))
        for vfo in (0, 1):
            assert V3_LAYOUT.vfo_addr(band, vfo) == vfo_addr(band, vfo)
