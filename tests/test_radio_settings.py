"""The radio's own settings: read, change, and never at the cost of a transmission (ADR 0189)."""

from __future__ import annotations

import threading

import pytest
from fastapi.testclient import TestClient

from radio_server.api import create_app
from radio_server.backends import MockRadio
from radio_server.backends.base import Capability, RadioBusy, UnsupportedCapability
from radio_server.backends.uvk5 import radio_settings as rs
from radio_server.backends.uvk5.tuner import EepromTuner, TuneError

from .test_uvk5_memory_layout import SIMPLEX_2M, ClassicRadio

AUTH = {"Authorization": "Bearer secret"}
#: 0x0E70-0x0E97 and 0x0EA8-0x0EAF from a real F4HWN v4.3 radio.
REAL = {
    0x0E70: "00000b00000001040a00000400030011",
    0x0E90: "0003000400010002",
    0x0EA8: "0000000000ffffff",
}


def _radio(**kw) -> ClassicRadio:
    radio = ClassicRadio(**kw)
    for base, data in REAL.items():
        raw = bytes.fromhex(data)
        radio.mem[base:base + len(raw)] = raw
    return radio


def _tuner(radio) -> EepromTuner:
    return EepromTuner(radio, sleep=lambda _s: None)


def test_a_real_radios_memory_decodes_to_its_menu():
    assert _tuner(_radio()).read_settings() == {
        "squelch": 0, "tail_tone": 0, "battery_save": 4, "tx_timeout": 11, "mic_gain": 4,
        "roger": 0, "repeater_tail": 0, "backlight": 3, "brightness": 10, "beep": 0, "auto_lock": 0,
    }


def test_a_read_writes_nothing_does_not_restart_and_reports_the_lockout():
    radio = _radio()
    tuner = _tuner(radio)
    tuner.read_settings()
    assert radio.writes == [] and radio.resets == 0 and tuner.tx_ready_at is not None


def test_erased_memory_reads_as_the_firmwares_defaults():
    values = rs.decode(lambda _address: 0xFF)
    assert (values["squelch"], values["tx_timeout"], values["mic_gain"]) == (1, 11, 4)


@pytest.mark.parametrize("setting", rs.CLASSIC_SETTINGS, ids=lambda s: s.key)
def test_every_choice_round_trips_and_touches_only_its_own_bits(setting):
    for value, _label in setting.options:
        for byte in (0x00, 0xFF, 0xA5):
            new = setting.write(byte, value)
            assert setting.read(new) == value
            assert (new ^ byte) & ~(setting.mask << setting.shift) & 0xFF == 0


def test_a_save_changes_exactly_those_bytes_and_restarts_once():
    radio = _radio()
    radio.mem[0x0E90] = 0b0000_0110          # beep off, sharing its byte with a key assignment
    before = bytes(radio.mem)
    after = _tuner(radio).write_settings({"squelch": 3, "beep": 1})
    changed = {i: b for i, (a, b) in enumerate(zip(before, radio.mem, strict=True)) if a != b}
    assert changed == {0x0E71: 3, 0x0E90: 0b0000_0111}
    assert radio.resets == 1 and (after["squelch"], after["beep"]) == (3, 1)


def test_saving_what_is_already_there_does_not_restart():
    radio = _radio()
    _tuner(radio).write_settings({"squelch": 0})
    assert radio.writes == [] and radio.resets == 0


def test_a_write_that_does_not_stick_is_reported_and_not_restarted():
    radio = _radio()
    original = radio.request

    def drops_writes(msg, match, timeout=None, *, wire_timeout=None):
        keep = bytes(radio.mem)
        reply = original(msg, match, timeout, wire_timeout=wire_timeout)
        radio.mem[:] = keep
        return reply

    radio.request = drops_writes
    with pytest.raises(TuneError, match="did not store"):
        _tuner(radio).write_settings({"squelch": 3})
    assert radio.resets == 0


@pytest.mark.parametrize("values", [
    {}, {"squelch": 10}, {"squelch": -1}, {"squelch": True}, {"vox": 1}, {"tx_timeout": 4},
])
def test_a_bad_value_is_refused_before_the_radio_is_contacted(values):
    radio = _radio()
    with pytest.raises(ValueError):
        _tuner(radio).write_settings(values)
    assert radio.hellos == 0


def test_a_v3_is_refused_and_stops_advertising():
    radio = ClassicRadio(version=b"F4HWN v5.7.0")
    tuner = _tuner(radio)
    assert Capability.RADIO_SETTINGS in tuner.capabilities()
    with pytest.raises(UnsupportedCapability):
        tuner.write_settings({"squelch": 3})
    assert Capability.RADIO_SETTINGS not in tuner.capabilities()
    assert radio.writes == []


# --- one user of the radio at a time ---------------------------------------------------------

def _backend(tuner):
    from .test_aioc_baofeng import make_backend

    radio = make_backend(ptt_line="dtr", tuner=tuner)
    return radio, radio._serial


class _SlowTuner:
    """Parks inside the operation until told to finish."""

    def __init__(self):
        self.inside, self.finish = threading.Event(), threading.Event()

    def capabilities(self):
        return frozenset({Capability.RADIO_SETTINGS})

    def read_settings(self):
        self.inside.set()
        assert self.finish.wait(5)
        return rs.decode(lambda _a: 0xFF)

    def apply(self, _image):
        raise AssertionError("retuned while the settings were in use")


def test_ptt_and_tuning_are_refused_and_a_clip_waits_while_settings_are_in_use():
    from radio_server.backends import AudioFrame

    tuner = _SlowTuner()
    radio, serial = _backend(tuner)
    reader = threading.Thread(target=radio.radio_settings)
    reader.start()
    assert tuner.inside.wait(5)

    with pytest.raises(RadioBusy):
        radio.ptt(True)
    with pytest.raises(RadioBusy):
        radio.radio_settings()
    radio._pending = SIMPLEX_2M
    with pytest.raises(RadioBusy):
        radio.commit_tuning()
    radio._pending = None

    clip = threading.Thread(target=radio.transmit, args=(AudioFrame(b"\0\0" * 960),))
    clip.start()
    clip.join(0.2)
    assert clip.is_alive() and serial.dtr is False      # waiting, not keyed and not dropped
    tuner.finish.set()
    reader.join(5)
    clip.join(5)
    assert not clip.is_alive()
    radio.close()


def test_settings_are_refused_while_transmitting():
    radio, _serial = _backend(_SlowTuner())
    radio.ptt(True)
    try:
        with pytest.raises(RadioBusy):
            radio.radio_settings()
    finally:
        radio.ptt(False)
        radio.close()


# --- the API ---------------------------------------------------------------------------------

def _client(radio) -> TestClient:
    return TestClient(create_app(radio, api_token="secret"))


def _values(response) -> dict:
    assert response.status_code == 200, response.text
    return {s["key"]: s["value"] for s in response.json()["settings"]}


def test_the_route_reads_and_changes_settings():
    client = _client(MockRadio())
    assert _values(client.get("/radio/settings", headers=AUTH))["squelch"] == 1
    changed = client.patch("/radio/settings", headers=AUTH, json={"values": {"squelch": 4}})
    assert _values(changed)["squelch"] == 4
    assert _values(client.get("/radio/settings", headers=AUTH))["squelch"] == 4


@pytest.mark.parametrize("values", [{}, {"squelch": 99}, {"squelch": "3"}, {"squelch": True}, {"nope": 1}])
def test_the_route_refuses_bad_values(values):
    client = _client(MockRadio())
    assert client.patch("/radio/settings", headers=AUTH, json={"values": values}).status_code == 422


def test_the_route_needs_the_token_and_the_capability():
    assert _client(MockRadio()).get("/radio/settings").status_code == 401
    response = _client(MockRadio(supports_cat=False)).get("/radio/settings", headers=AUTH)
    assert response.status_code == 501
    assert response.json()["detail"]["capability"] == "radio_settings"


def test_the_route_is_refused_on_the_air():
    app = create_app(MockRadio(), api_token="secret")
    client = TestClient(app)
    app.state.arbiter.acquire_tx()
    assert client.get("/radio/settings", headers=AUTH).status_code == 409
    body = {"values": {"squelch": 4}}
    assert client.patch("/radio/settings", headers=AUTH, json=body).status_code == 409
