"""The safety and security bounds of ADR 0187. Each test fails against the code before it."""

from __future__ import annotations

import asyncio
import json
import os
import stat
import threading

import pytest
from fastapi.testclient import TestClient

from radio_server import __main__ as entrypoint
from radio_server.api import create_app
from radio_server.api.app import build_app
from radio_server.api.events import Event, EventHub
from radio_server.api.hardening import MAX_BODY_BYTES
from radio_server.auth import AuthGate, Session, SessionState
from radio_server.auth.fixed import FixedCodeVerifier
from radio_server.auth.session import LOGIN_LOCKOUT_SECONDS, MAX_LOGIN_FAILURES, OutcomeKind
from radio_server.backends import MockRadio
from radio_server.config import SETTINGS, load_settings, resolve_settings
from radio_server.config import _atomic
from radio_server.config._atomic import write_text_atomic
from radio_server.config.save import render_example
from radio_server.config.secrets import load_secrets, save_secret
from radio_server.config.spec import _HOST_ONLY_KEYS, BY_KEY
from radio_server.dstar import dsrp
from radio_server.dstar.client import UdpGatewayClient

from .conftest import make_secrets, make_settings

TOKEN = "s3cret-token"
AUTH = {"Authorization": f"Bearer {TOKEN}"}
READY = {"rate": 48000, "width": 2, "channels": 1}


@pytest.fixture
def client(tmp_path):
    app = create_app(
        MockRadio(),
        api_token=TOKEN,
        settings=make_settings({}),
        config_path=tmp_path / "radio.toml",
        secrets=make_secrets(api_token=TOKEN),
        secrets_path=tmp_path / "radio-secrets.toml",
    )
    return TestClient(app, raise_server_exceptions=False)


# --- numbers that disarm a safety limit ------------------------------------------------------

_FLOAT_KEYS = [s.key for s in SETTINGS if isinstance(s.default, float)]


@pytest.mark.parametrize("value", [float("nan"), float("inf"), "nan", "inf"])
@pytest.mark.parametrize("key", [*_FLOAT_KEYS, "uvk5.tone"])
def test_no_float_setting_accepts_a_non_finite_value(key, value):
    with pytest.raises(RuntimeError, match=key):
        resolve_settings({key: value})


def test_an_integer_setting_rejects_infinity_cleanly():
    with pytest.raises(RuntimeError, match="audio|baofeng"):
        resolve_settings({"baofeng.blocksize": float("inf")})


def test_nan_cannot_be_patched_into_the_transmitter_timeout(client, tmp_path):
    resp = client.patch(
        "/settings",
        headers={**AUTH, "Content-Type": "application/json"},
        content='{"values": {"tx.tot": NaN}}',
    )
    assert resp.status_code == 400
    assert not (tmp_path / "radio.toml").exists()


@pytest.mark.parametrize("port", [0, -1, 65536])
def test_an_unbindable_port_is_refused(port):
    with pytest.raises(RuntimeError, match="server.port"):
        resolve_settings({"server.port": port})


# --- the settings API is not a shell ---------------------------------------------------------


def test_host_only_settings_are_shown_but_cannot_be_patched(client, tmp_path):
    entries = {s["key"]: s for s in client.get("/settings", headers=AUTH).json()["settings"]}
    assert {k for k, s in entries.items() if not s["editable"]} == _HOST_ONLY_KEYS
    for key in _HOST_ONLY_KEYS:
        assert BY_KEY[key].host_only
        resp = client.patch("/settings", headers=AUTH, json={"values": {key: "/tmp/x"}})
        assert resp.status_code == 400 and key in resp.json()["detail"]
    assert not (tmp_path / "radio.toml").exists()


def test_saving_another_setting_keeps_a_host_only_value(client, tmp_path):
    client.app.state.settings = resolve_settings({"server.restart_command": "my-restart"})
    resp = client.patch("/settings", headers=AUTH, json={"values": {"station.cw_wpm": 25}})
    assert resp.status_code == 200
    assert load_settings(tmp_path / "radio.toml").get("server.restart_command") == "my-restart"


def test_an_empty_restart_command_disables_the_button():
    assert resolve_settings({"server.restart_command": ""}).get("server.restart_command") == ""


def test_a_list_is_not_stringified_into_a_setting(client):
    resp = client.patch("/settings", headers=AUTH, json={"values": {"tts.voice": ["a"]}})
    assert resp.status_code == 400


def test_concurrent_saves_do_not_lose_each_other(client, tmp_path):
    values = {
        "station.cw_wpm": 25, "tx.tot": 90, "scan.dwell": 7, "audio.vad_hang": 1,
        "controller.poll": 0.25, "mumble.tx_hang": 1.5,
    }
    statuses = []

    def save(key, value):
        resp = client.patch("/settings", headers=AUTH, json={"values": {key: value}})
        statuses.append(resp.status_code)

    # Entered, the client serves every thread from one event loop, as uvicorn does.
    with client:
        threads = [threading.Thread(target=save, args=item) for item in values.items()]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
    assert statuses == [200] * len(values)
    saved = load_settings(tmp_path / "radio.toml")
    assert {k: saved.get(k) for k in values} == values


def test_a_save_does_not_declare_radios_the_operator_never_configured(client, tmp_path):
    before = client.get("/radio/backends", headers=AUTH).json()
    resp = client.patch("/settings", headers=AUTH, json={"values": {"station.cw_wpm": 25}})
    assert resp.status_code == 200
    after = client.get("/radio/backends", headers=AUTH)
    assert after.status_code == 200 and after.json() == before
    saved = (tmp_path / "radio.toml").read_text()
    assert not any(f"[{name}]" in saved for name in ("baofeng", "kv4p", "uvk5"))


def test_a_half_configured_radio_is_refused_not_silently_dropped(client, tmp_path):
    resp = client.patch("/settings", headers=AUTH, json={"values": {"uvk5.tot": 60}})
    assert resp.status_code == 400 and "uvk5.serial_port" in resp.json()["detail"]
    assert not (tmp_path / "radio.toml").exists()
    resp = client.patch("/settings", headers=AUTH, json={"values": {"kv4p.squelch": 3}})
    assert resp.status_code == 200
    assert load_settings(tmp_path / "radio.toml").get("kv4p.squelch") == 3


def test_a_fresh_install_from_the_shipped_example_boots_and_saves(tmp_path):
    cfg = tmp_path / "radio.toml"
    cfg.write_text(render_example())
    app = build_app(
        load_settings(cfg), make_secrets(api_token=TOKEN),
        config_path=cfg, secrets_path=tmp_path / "radio-secrets.toml",
    )
    client = TestClient(app)
    listed = client.get("/radio/backends", headers=AUTH)
    assert listed.status_code == 200
    assert "uvk5" not in {b["name"] for b in listed.json()["backends"]}
    resp = client.patch("/settings", headers=AUTH, json={"values": {"station.cw_wpm": 25}})
    assert resp.status_code == 200
    assert load_settings(cfg).get("station.cw_wpm") == 25


def test_the_selected_radio_still_fails_loud_when_incomplete():
    settings = resolve_settings({"server.backend": "uvk5", "uvk5.tot": 60})
    with pytest.raises(RuntimeError, match="uvk5"):
        build_app(settings, make_secrets(api_token=TOKEN))


def test_completing_a_half_written_block_keeps_its_other_values(client, tmp_path):
    client.app.state.settings = resolve_settings({"uvk5.tot": 60})
    resp = client.patch("/settings", headers=AUTH, json={
        "values": {"uvk5.serial_port": "/dev/ttyACM0", "uvk5.frequency": 146_520_000}
    })
    assert resp.status_code == 200
    assert load_settings(tmp_path / "radio.toml").get("uvk5.tot") == 60


# --- credentials -----------------------------------------------------------------------------


def test_a_non_ascii_token_is_a_401_not_a_500(client):
    assert client.get("/status", headers={"Authorization": b"Bearer \xe9"}).status_code == 401


@pytest.mark.parametrize("token", ["short", "has a space in it", "line\nbreak-in-token", "tökentökentöken"])
def test_an_unusable_or_guessable_api_token_is_refused(client, tmp_path, token):
    resp = client.post(
        "/settings/secrets/api-token/rotate", headers=AUTH, json={"token": token}
    )
    assert resp.status_code == 400
    assert not (tmp_path / "radio-secrets.toml").exists()


def test_a_fixed_code_must_be_keyable_digits(client):
    resp = client.post(
        "/settings/secrets/fixed-code", headers=AUTH, json={"code": "１２３４５６"}
    )
    assert resp.status_code == 400


def _gate():
    return AuthGate(FixedCodeVerifier("123456"), dispatch=lambda d, s: d), Session()


def test_repeated_wrong_codes_suspend_logins_then_recover():
    gate, session = _gate()
    for i in range(MAX_LOGIN_FAILURES):
        gate.on_dtmf("000000", session, now=100.0 + i)
    locked = 100.0 + MAX_LOGIN_FAILURES - 1
    assert gate.on_dtmf("123456", session, now=locked + 1).kind is OutcomeKind.REJECTED
    after = locked + LOGIN_LOCKOUT_SECONDS
    assert gate.on_dtmf("123456", session, now=after).kind is OutcomeKind.ACCEPTED


def test_short_entries_never_lock_an_operator_out():
    gate, session = _gate()
    for _ in range(MAX_LOGIN_FAILURES * 3):
        gate.on_dtmf("2", session, now=100.0)
    assert gate.on_dtmf("123456", session, now=100.0).kind is OutcomeKind.ACCEPTED


def test_a_lockout_blocks_neither_the_web_operator_nor_a_stepped_back_clock():
    gate, session = _gate()
    for _ in range(MAX_LOGIN_FAILURES):
        gate.on_dtmf("000000", session, now=100.0)
    assert gate.on_dtmf("123456", session, now=50.0).kind is OutcomeKind.ACCEPTED
    session.state = SessionState.UNAUTHENTICATED
    for _ in range(MAX_LOGIN_FAILURES):
        gate.on_dtmf("000000", session, now=100.0)
    assert gate.open(session, now=100.0) is True


# --- files that must survive a crash ---------------------------------------------------------


def test_a_failed_write_leaves_the_old_secrets_intact(tmp_path, monkeypatch):
    path = tmp_path / "radio-secrets.toml"
    save_secret(path, "totp_secret", "JBSWY3DPEHPK3PXP")

    def disk_full(fd):
        raise OSError("No space left on device")

    monkeypatch.setattr(_atomic.os, "fsync", disk_full)
    with pytest.raises(OSError):
        save_secret(path, "api_token", "x" * 32)
    assert load_secrets(path, env={}).totp_secret == "JBSWY3DPEHPK3PXP"
    assert os.listdir(tmp_path) == [path.name]


def test_an_atomic_write_keeps_mode_and_symlink(tmp_path):
    real, link = tmp_path / "real.toml", tmp_path / "radio.toml"
    real.write_text("a")
    real.chmod(0o640)
    link.symlink_to(real)
    write_text_atomic(link, "b")
    assert link.is_symlink() and real.read_text() == "b"
    assert stat.S_IMODE(real.stat().st_mode) == 0o640


def test_a_read_only_directory_falls_back_to_writing_in_place(tmp_path, monkeypatch):
    path = tmp_path / "radio.toml"
    path.write_text("a longer old value")

    def denied(**_kw):
        raise PermissionError

    monkeypatch.setattr(_atomic.tempfile, "mkstemp", denied)
    write_text_atomic(path, "new")
    assert path.read_text() == "new"


def test_starting_without_a_token_says_where_it_looked(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("RADIO_API_TOKEN", raising=False)
    with pytest.raises(SystemExit, match="no API token") as stopped:
        entrypoint.main([])
    assert str(tmp_path / "radio-secrets.toml") in str(stopped.value)


# --- HTTP surface ----------------------------------------------------------------------------


def test_an_oversized_body_is_refused_without_a_token(client):
    assert client.post("/frequency", content=b"x" * (MAX_BODY_BYTES + 1)).status_code == 413


def test_a_chunked_oversized_body_is_refused_too(client):
    chunks = (b"x" * 65536 for _ in range(MAX_BODY_BYTES // 65536 + 2))
    assert client.post("/frequency", content=chunks).status_code == 413


def test_every_response_carries_the_security_headers(client):
    for resp in (client.get("/status", headers=AUTH), client.get("/status"), client.get("/nope")):
        assert resp.headers["X-Frame-Options"] == "DENY"
        assert "frame-ancestors 'none'" in resp.headers["Content-Security-Policy"]
        assert resp.headers["Cache-Control"] == "no-store"


def test_the_schema_needs_the_token_and_the_cdn_docs_are_gone(client):
    assert client.get("/openapi.json").status_code == 401
    assert "/status" in client.get("/openapi.json", headers=AUTH).json()["paths"]
    assert client.get("/docs").status_code == client.get("/redoc").status_code == 404


@pytest.mark.parametrize("body", [b"", b"\x00", b"\x00" * 3])
def test_a_misframed_clip_never_reaches_the_radio(client, body):
    assert client.post("/transmit", headers=AUTH, content=body).status_code == 422
    assert client.app.state.radio.tx_log == []


def test_a_clip_longer_than_the_transmitter_timeout_is_refused(client):
    client.app.state.radio.tot = 1.0
    resp = client.post("/transmit", headers=AUTH, content=b"\0" * (48000 * 2 + 2))
    assert resp.status_code == 413 and client.app.state.radio.tx_log == []


@pytest.mark.parametrize("scan", [
    {"start_hz": 1, "stop_hz": 10**12, "step_hz": 1},
    {"frequencies": [146_520_000] * 10_001},
    {"frequencies": []},
    {"frequencies": [-1]},
])
def test_an_absurd_scan_is_a_422(client, scan):
    assert client.post("/scan", headers=AUTH, json=scan).status_code == 422


def test_a_non_positive_frequency_is_a_422(client):
    assert client.post("/frequency", headers=AUTH, json={"hz": -5}).status_code == 422


@pytest.mark.parametrize("send", [
    lambda ws: ws.send_text("{not json"),
    lambda ws: ws.send_text("5"),
    lambda ws: ws.send_bytes(b"\0\0"),
])
def test_a_garbled_talk_handshake_closes_1003(client, send):
    with client.websocket_connect(f"/audio/tx?token={TOKEN}") as ws:
        send(ws)
        assert ws.receive()["code"] == 1003


def test_text_in_the_audio_stream_closes_1003_and_frees_the_slot(client):
    with client.websocket_connect(f"/audio/tx?token={TOKEN}") as ws:
        ws.send_text(json.dumps(READY))
        assert ws.receive_json()["status"] == "ready"
        ws.send_text("hello")
        assert ws.receive()["code"] == 1003
    assert not client.app.state.tx_slot.occupied


# --- events from worker threads --------------------------------------------------------------


def test_an_event_published_from_a_thread_wakes_the_subscriber():
    async def scenario():
        hub = EventHub()
        queue = hub.subscribe()
        # Nothing else is scheduled on this loop, so only a thread-safe hand-off can wake it.
        threading.Timer(0.05, hub.publish, (Event(type="ptt"),)).start()
        started = asyncio.get_running_loop().time()
        event = await asyncio.wait_for(queue.get(), timeout=5)
        return event, asyncio.get_running_loop().time() - started

    event, waited = asyncio.run(scenario())
    assert event.type == "ptt" and waited < 2


# --- D-STAR ----------------------------------------------------------------------------------


def test_dsrp_is_accepted_only_from_the_gateway():
    client = UdpGatewayClient(gateway_host="127.0.0.1")
    assert client._from_gateway(("127.0.0.1", 20010))
    assert not client._from_gateway(("192.0.2.7", 20010))


def test_a_foreign_packet_is_dropped_by_the_reader():
    got, client = [], None
    packet = dsrp.build_data_packet(dsrp.build_dv_frame(bytes(9)), 1, 0)

    class Sock:
        def recvfrom(self, _size):
            client._stop.set()
            return packet, ("192.0.2.7", 20010)

        def sendto(self, *_a):
            pass

    client = UdpGatewayClient(gateway_host="127.0.0.1")
    client.on_data = got.append
    client._sock = Sock()
    client._run()
    assert got == [] and not client.status().registered
