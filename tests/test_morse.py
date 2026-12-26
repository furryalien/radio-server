"""A Morse message, and a beacon that repeats it (ADR 0194)."""

from __future__ import annotations

import asyncio
import contextlib
import threading
import time

import pytest
from fastapi.testclient import TestClient

from radio_server.api import create_app
from radio_server.audio import AudioFrame
from radio_server.backends import MockRadio
from radio_server.beacon import Beacon, MorseError, compose_message
from radio_server.eventlog import EventLog
from radio_server.api.events import Event
from radio_server.services import StreamingId, StubId
from radio_server.services.cw import MORSE

AUTH = {"Authorization": "Bearer secret"}
HOUR = 3600.0


def _compose(text, limit_s=60.0):
    return compose_message(text, "AE9S", wpm=20, tone_hz=600, limit_s=limit_s)


# --- the message -----------------------------------------------------------------------------

@pytest.mark.parametrize("text, sent", [
    ("ae9s  ok", "AE9S OK"),
    ("AE9S/P OK", "AE9S/P OK"),
    ("test", "TEST DE AE9S"),
    ("AE9SX", "AE9SX DE AE9S"),  # somebody else's call sign is not ours
])
def test_every_message_carries_the_callsign(text, sent):
    assert _compose(text)[0] == sent


@pytest.mark.parametrize("text, why", [
    ("  ", "empty"), ("50% ñ", "no Morse code for % Ñ"), ("0" * 100, "limit is 60 s"),
])
def test_what_cannot_be_sent_is_refused(text, why):
    with pytest.raises(ValueError, match=why):
        _compose(text)


def test_a_station_id_does_not_gain_the_message_punctuation():
    assert "?" not in MORSE and _compose("QRL?")[1].samples


# --- the beacon, on a clock that only moves when it sleeps ------------------------------------

class Rig:
    def __init__(self):
        self.now = 0.0
        self.sent: list[float] = []
        self.states: list[dict] = []
        self.where = 146_520_000
        self.busy = self.scanning = self.used = False
        self.listening = 0
        self.fault: Exception | None = None
        self.beacon = Beacon(
            key=self.key, channel=lambda: self.where, in_use=lambda: self.used,
            scanning=lambda: self.scanning, hearing=self.hearing, on_change=self.states.append,
            sleep=self.sleep, monotonic=lambda: self.now, clock=lambda: self.now,
        )
        self.until = 0.0

    async def sleep(self, seconds):
        if self.now + seconds > self.until:
            await asyncio.Event().wait()  # the end of the test's time
        self.now += seconds
        await asyncio.sleep(0)

    async def key(self, _frame):
        if self.fault:
            raise self.fault
        self.sent.append(self.now)

    @contextlib.asynccontextmanager
    async def hearing(self):
        self.listening += 1
        try:
            yield lambda: self.busy
        finally:
            self.listening -= 1

    async def begin(self, every_s=HOUR, wait=True):
        await self.beacon.start("AE9S OK", AudioFrame(b""), every_s=every_s, wait_for_clear=wait)


def drive(scenario, until=2.5 * HOUR, **begin):
    async def main():
        rig = Rig()
        rig.until = until
        await rig.begin(**begin)
        scenario(rig)
        for _ in range(12_000):
            await asyncio.sleep(0)
        await rig.beacon.stop()
        return rig
    return asyncio.run(main())


def test_it_sends_at_once_then_on_the_interval():
    rig = drive(lambda r: None)
    assert rig.sent == [0.0, HOUR + 2, 2 * HOUR + 2]  # two quiet seconds first, and no drift
    assert rig.listening == 0
    assert any(s["next_at"] == 2 * HOUR for s in rig.states)
    assert rig.beacon.state()["phase"] == "stopped"


def test_a_message_without_an_interval_is_sent_once():
    rig = drive(lambda r: None, every_s=None)
    assert rig.sent == [0.0] and rig.beacon.state()["phase"] == "sent"


@pytest.mark.parametrize("change, why", [
    ({"where": 145_460_000}, "another channel"),
    ({"scanning": True}, "scanning"),
    ({"busy": True}, "stayed busy"),
    ({"used": True}, "stayed busy"),
])
def test_a_repeat_is_skipped_and_says_why(change, why):
    rig = drive(lambda r: r.__dict__.update(change))
    assert rig.sent == [0.0]
    assert sum(s["phase"] == "skipped" and why in s["problem"] for s in rig.states) == 2
    assert rig.listening == 0


def test_without_the_wait_only_another_talker_holds_it_back():
    assert len(drive(lambda r: setattr(r, "busy", True), wait=False).sent) == 3
    assert len(drive(lambda r: setattr(r, "used", True), wait=False).sent) == 1


def test_a_failed_repeat_is_reported_and_tried_again():
    rig = drive(lambda r: setattr(r, "fault", OSError("radio is off")))
    assert sum(s["phase"] == "failed" and s["problem"] == "radio is off" for s in rig.states) == 2


def test_a_first_send_that_fails_starts_nothing():
    async def main():
        rig = Rig()
        rig.fault = OSError("radio is off")
        with pytest.raises(OSError):
            await rig.begin()
        assert rig.beacon._task is None and rig.beacon.state()["phase"] == "failed"
        for flag in ("scanning", "used"):
            setattr(rig, flag, True)
            with pytest.raises(MorseError):
                await rig.begin()
            setattr(rig, flag, False)
        rig.fault = None
        await rig.begin()
        with pytest.raises(MorseError, match="already running"):
            await rig.begin()
        await rig.beacon.stop()
    asyncio.run(main())


# --- over HTTP -------------------------------------------------------------------------------

@pytest.fixture
def radio():
    r = MockRadio()
    r.set_frequency(146_520_000)
    return r


@pytest.fixture
def client(radio):
    app = create_app(radio, api_token="secret", station_id=StreamingId(StubId(), "AE9S"))
    with TestClient(app, headers=AUTH) as c:
        yield c


def _fast(client):
    async def sleep(_s):
        await asyncio.sleep(0)
    client.app.state.beacon._sleep = sleep


def test_the_default_is_the_callsign_and_ok_sent_whole(client, radio):
    _fast(client)
    assert client.get("/morse").json()["default_text"] == "AE9S OK"
    body = client.post("/morse", json={}).json()
    assert (body["phase"], body["text"]) == ("sent", "AE9S OK")
    pcm = b"".join(f.samples for f in radio.tx_log)
    whole = _compose("AE9S OK")[1].samples
    assert pcm.startswith(whole) and not any(pcm[len(whole):]) and len(pcm) > len(whole)
    assert radio.status().transmitting is False
    assert not client.app.state.tx_slot.occupied and not client.app.state.arbiter.transmitting


def test_stop_and_ptt_off_both_end_a_message_in_the_air(client, radio):
    for path, body in (("/morse/stop", None), ("/ptt", {"on": False})):
        radio.tx_log.clear()
        reply = {}
        sender = threading.Thread(
            target=lambda: reply.update(client.post("/morse", json={"every_hours": 1}).json())
        )
        sender.start()
        deadline = time.monotonic() + 5
        while not radio.tx_log and time.monotonic() < deadline:
            time.sleep(0.01)
        assert client.get("/status").json()["slots"]["tx"]["holder"] == "morse"
        assert client.post("/transmit", content=b"").status_code == 422  # still answering
        assert client.post(path, json=body).status_code == 200
        sender.join(5)
        assert reply["phase"] == "stopped" and reply["every_hours"] is None
        assert radio.status().transmitting is False
        assert not client.app.state.tx_slot.occupied
        assert len(radio.tx_log) < 20  # the whole message is about 50 steps


def test_refusals(client, radio):
    _fast(client)
    assert client.post("/morse", json={"text": "~"}).status_code == 422
    for hours in (0, 0.1, 25):
        assert client.post("/morse", json={"every_hours": hours}).status_code == 422
    client.app.state.tx_slot.try_acquire("browser")
    assert client.post("/morse", json={}).status_code == 409
    client.app.state.tx_slot.release()
    radio.set_frequency(162_550_000)
    refused = client.post("/morse", json={"every_hours": 1})
    assert refused.status_code == 503 and "WX1" in refused.json()["detail"]
    assert client.get("/morse").json()["every_hours"] is None
    assert not client.app.state.tx_slot.occupied and not radio.tx_log
    assert client.post("/morse/stop").status_code == 200
    assert TestClient(client.app).post("/morse", json={}).status_code == 401


def test_without_a_callsign_nothing_is_sent():
    radio = MockRadio()
    with TestClient(create_app(radio, api_token="secret"), headers=AUTH) as c:
        assert c.get("/morse").json()["default_text"] is None
        assert c.post("/morse", json={"text": "HI"}).status_code == 409
    assert not radio.tx_log


def test_a_beacon_ends_with_the_server(radio):
    app = create_app(radio, api_token="secret", station_id=StreamingId(StubId(), "AE9S"))
    with TestClient(app, headers=AUTH) as c:
        # Real time: a message is a few seconds.
        assert c.post("/morse", json={"text": "AE9S", "every_hours": 24}).json()["every_hours"] == 24
        assert c.get("/morse").json()["phase"] == "scheduled"
    assert app.state.beacon._task is None


def test_the_ledger_keeps_what_went_out_and_what_did_not():
    class Sink:
        records: list = []
        def write(self, record): self.records.append(record)
        def close(self): pass
    log = EventLog(Sink(), clock=lambda: 1.0)
    for phase, problem in (("scheduled", None), ("sent", None), ("skipped", "busy")):
        log.handle(Event(type="morse", data={"phase": phase, "text": "AE9S OK", "problem": problem}))
    assert Sink.records == [
        {"ts": 1.0, "type": "morse_sent", "text": "AE9S OK"},
        {"ts": 1.0, "type": "morse_skipped", "text": "AE9S OK", "reason": "busy"},
    ]
