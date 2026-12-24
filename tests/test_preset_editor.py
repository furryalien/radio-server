"""Editing the channel list over the API: live, whole, and never able to break the next start (ADR 0190)."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from radio_server.api import create_app
from radio_server.backends import MockRadio
from radio_server.config import load_presets
from radio_server.presets import preset_table, resolve_presets

AUTH = {"Authorization": "Bearer secret"}
REPEATER = {"name": "Hill", "frequency": 441_825_000, "tx_frequency": 446_825_000, "tx_tone": 103.5,
            "notes": "Node 1"}


@pytest.fixture
def config(tmp_path):
    path = tmp_path / "radio.toml"
    path.write_text(
        '# mine\n[station]\ncallsign = "N0CALL"  # keep\n\n'
        '[[presets]] # club machine\nname = "Old"\nfrequency = 146520000\n'
    )
    return path


@pytest.fixture
def client(config):
    app = create_app(MockRadio(), api_token="secret", config_path=config,
                     presets=resolve_presets(load_presets(config)))
    return TestClient(app)


def _put(client, presets):
    return client.put("/settings/presets", headers=AUTH, json={"presets": presets})


def test_a_saved_repeater_can_be_applied_without_a_restart(client, config):
    assert _put(client, [REPEATER]).status_code == 200
    listed = client.get("/presets", headers=AUTH).json()["presets"]
    assert [(p["name"], p["offset"], p["notes"]) for p in listed] == [("Hill", 5_000_000, "Node 1")]
    status = client.post("/presets/apply", headers=AUTH, json={"name": "Hill"}).json()["status"]
    assert (status["frequency"], status["tx_frequency"], status["tone"]) == (441_825_000, 446_825_000, 103.5)
    assert client.post("/presets/apply", headers=AUTH, json={"name": "Old"}).status_code == 404
    assert load_presets(config) == [REPEATER]         # and defaults are not written out


def test_what_the_editor_reads_can_be_saved_straight_back(client, config):
    everything = {**REPEATER, "rx_tone": 100.0, "mode": "NFM", "modulation": "AM", "power": "low"}
    _put(client, [everything])
    before = config.read_bytes()
    body = client.get("/settings/presets", headers=AUTH).json()
    assert _put(client, body["presets"]).json() == body
    assert config.read_bytes() == before
    assert load_presets(config) == [everything]


def test_the_rest_of_the_file_and_an_entrys_comment_survive(client, config):
    _put(client, [{"name": "Old", "frequency": 146_550_000}, REPEATER])
    text = config.read_text()
    assert "# mine" in text and "# keep" in text and "[[presets]] # club machine" in text


def test_an_empty_list_clears_the_file_and_the_card(client, config):
    assert _put(client, []).status_code == 200
    assert load_presets(config) in (None, [])
    assert client.get("/presets", headers=AUTH).json() == {"presets": []}
    assert _put(client, [REPEATER]).status_code == 200


@pytest.mark.parametrize("bad, says", [
    ([{**REPEATER}, {**REPEATER, "name": "HILL"}], "collides"),
    ([{**REPEATER, "tx_tone": 103.4}], "CTCSS"),
    ([{**REPEATER, "frequency": "441825000"}], "integer"),
    ([{**REPEATER, "tx_frequency": 441_825_000}], "simplex"),
    ([{**REPEATER, "notes": "x" * 201}], "notes"),
    ([{**REPEATER, "notes": 5}], "notes"),
    ([{**REPEATER, "nope": 1}], "unknown field"),
])
def test_a_bad_list_is_refused_whole(client, config, bad, says):
    before = config.read_bytes()
    response = _put(client, bad)
    assert response.status_code == 400 and says in response.json()["detail"]
    assert config.read_bytes() == before
    assert [p["name"] for p in client.get("/presets", headers=AUTH).json()["presets"]] == ["Old"]


def test_channels_added_to_the_file_since_startup_are_offered_for_editing(client, config):
    config.write_text(config.read_text() + '\n[[presets]]\nname = "Imported"\nfrequency = 145000000\n')
    names = [p["name"] for p in client.get("/settings/presets", headers=AUTH).json()["presets"]]
    assert names == ["Old", "Imported"]


def test_the_editor_needs_the_token(client):
    assert client.get("/settings/presets").status_code == 401
    assert client.put("/settings/presets", json={"presets": []}).status_code == 401


def test_a_table_round_trips():
    presets = resolve_presets([REPEATER, {"name": "S", "frequency": 145_590_000}])
    assert resolve_presets([preset_table(p) for p in presets]) == presets
