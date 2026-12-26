"""Well-known frequencies, and never transmitting on the receive-only ones (ADR 0193)."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from radio_server.api import create_app
from radio_server.audio import CANONICAL_FORMAT, AudioFrame
from radio_server.backends import MockRadio, RadioUnavailable
from radio_server.backends.uvk5.vfo import VfoImage
from radio_server.frequencies import COMMON_FREQUENCIES, receive_only_name, tunable

from .test_radio_settings import _backend, _tuner
from .test_uvk5_memory_layout import SIMPLEX_2M, ClassicRadio

AUTH = {"Authorization": "Bearer secret"}
WX1 = 162_550_000
CLIP = AudioFrame(b"\0\0" * 960, CANONICAL_FORMAT)


def test_the_list_is_sound():
    assert len({c.name.casefold() for c in COMMON_FREQUENCIES}) == len(COMMON_FREQUENCIES)
    weather = sorted(c.frequency for c in COMMON_FREQUENCIES if c.name.startswith("WX"))
    assert weather == list(range(162_400_000, 162_550_001, 25_000))
    amateur = [(50e6, 54e6), (144e6, 148e6), (222e6, 225e6), (420e6, 450e6)]
    for channel in COMMON_FREQUENCIES:
        VfoImage(rx_hz=channel.frequency, tx_hz=channel.frequency).pack_eeprom()
        # Whatever may be transmitted on is an amateur frequency; everything else is receive-only.
        assert channel.receive_only or any(lo <= channel.frequency <= hi for lo, hi in amateur)


def test_only_what_the_radio_can_reach_is_offered():
    assert {c.name for c in tunable((400_000_000, 480_000_000)) if c.group != "Beacons"} == {
        "70 cm calling", "FRS 1", "GMRS 20"}
    assert "SAR B" not in {c.name for c in tunable((134_000_000, 174_000_000))}
    assert tunable(None) == COMMON_FREQUENCIES


def test_near_a_receive_only_channel_counts_as_on_it():
    assert receive_only_name(WX1 + 3) == receive_only_name(WX1 - 4_999) == "WX1"
    assert receive_only_name(146_520_000) is None and receive_only_name(None) is None


def test_the_distress_beacon_band_is_never_transmitted_on():
    assert receive_only_name(406_025_000) == "SAR B" and receive_only_name(406_028_000) == "SAR C"
    # All of it, not only the listed channels.
    for hz in range(406_000_000, 406_100_001, 1_000):
        assert receive_only_name(hz)
    assert receive_only_name(406_200_000) is None
    radio = MockRadio()
    radio.set_frequency(406_070_000)
    with pytest.raises(RadioUnavailable, match="distress"):
        radio.ptt(True)


# --- the transmitter -------------------------------------------------------------------------

def test_a_receive_only_channel_refuses_ptt_and_clips_but_never_an_unkey():
    radio = MockRadio()
    radio.set_frequency(WX1)
    for key in (lambda: radio.ptt(True), lambda: radio.transmit(CLIP)):
        with pytest.raises(RadioUnavailable, match="WX1.*receive-only"):
            key()
    radio.ptt(False)
    assert not radio.tx_log
    radio.set_frequency(146_520_000)
    radio.transmit(CLIP)
    # It is where the radio transmits that matters.
    radio.set_split(WX1)
    with pytest.raises(RadioUnavailable):
        radio.ptt(True)


def test_the_aioc_line_is_never_raised_on_a_receive_only_channel():
    radio, port = _backend(_tuner(ClassicRadio()))
    try:
        radio.set_frequency(WX1)
        radio._tuner.tx_ready_at = None
        with pytest.raises(RadioUnavailable, match="WX1"):
            radio.ptt(True)
        assert port.dtr is False
        radio.set_frequency(146_520_000)
        radio._tuner.tx_ready_at = None
        radio.ptt(True)
        assert port.dtr is True
    finally:
        radio.close()


def test_a_restarted_server_still_knows_the_radio_is_on_a_weather_channel():
    memory = ClassicRadio()
    _tuner(memory).apply(VfoImage(rx_hz=WX1, tx_hz=WX1))
    radio, port = _backend(_tuner(memory))
    try:
        assert radio.status().frequency is None
        with pytest.raises(RadioUnavailable, match="WX1"):
            radio.transmit(CLIP)
        assert port.dtr is False
    finally:
        radio.close()


def test_a_radio_switched_off_at_start_is_asked_again_before_the_first_key_up():
    memory = ClassicRadio()
    tuner = _tuner(memory)
    tuner.apply(VfoImage(rx_hz=WX1, tx_hz=WX1))
    real, tuner._tp = tuner._tp, _Silent()
    radio, port = _backend(tuner)
    try:
        tuner._tp = real
        with pytest.raises(RadioUnavailable, match="WX1"):
            radio.ptt(True)
        assert port.dtr is False
    finally:
        radio.close()


class _Silent:
    def request(self, *_a, **_kw):
        from radio_server.backends.uvk5.transport import Uvk5Timeout

        raise Uvk5Timeout("radio is off")


def test_reading_the_stored_channel_changes_nothing_and_does_not_guess():
    memory = ClassicRadio()
    tuner = _tuner(memory)
    tuner.apply(SIMPLEX_2M)
    before, resets = bytes(memory.mem), memory.resets
    assert tuner.stored_tx_hz() == SIMPLEX_2M.tx_hz
    assert bytes(memory.mem) == before and memory.resets == resets
    memory.mem[0x0E80] = 7  # VFO A moved to a saved memory, at the radio
    assert tuner.stored_tx_hz() is None


# --- the API ---------------------------------------------------------------------------------

def _client(radio) -> TestClient:
    return TestClient(create_app(radio, api_token="secret"), headers=AUTH)


def test_one_tap_tunes_and_transmitting_there_is_a_clear_503():
    radio = MockRadio()
    with _client(radio) as client:
        listed = client.get("/frequencies").json()["frequencies"]
        assert listed[0] == {
            "name": "WX1", "group": "NOAA Weather Radio", "frequency": WX1, "mode": "FM",
            "receive_only": True, "notes": "",
        }
        radio.set_frequency(145_000_000)
        radio.set_split(145_600_000)
        reply = client.post("/frequencies/apply", json={"name": "wx1"})
        assert reply.status_code == 200
        assert reply.json()["status"]["frequency"] == WX1
        assert reply.json()["status"]["tx_frequency"] is None
        refused = client.post("/ptt", json={"on": True})
        assert refused.status_code == 503 and "receive-only" in refused.json()["detail"]
        assert client.post("/frequencies/apply", json={"name": "nope"}).status_code == 404


def test_the_routes_need_the_token_and_a_radio_that_tunes():
    app = create_app(MockRadio(supports_cat=False), api_token="secret")
    client = TestClient(app)
    assert client.get("/frequencies").status_code == 401
    assert client.post("/frequencies/apply", json={"name": "WX1"}).status_code == 401
    assert client.post("/frequencies/apply", json={"name": "WX1"}, headers=AUTH).status_code == 501


def test_the_list_follows_the_radios_limits():
    radio = MockRadio()
    radio.tuning_range_hz = (134_000_000, 174_000_000)
    names = {c["name"] for c in _client(radio).get("/frequencies").json()["frequencies"]}
    assert "WX1" in names and "70 cm calling" not in names
