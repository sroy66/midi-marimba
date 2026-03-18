# Python tests for the MIDI Marimba Flask web server
# Run with:  pytest web/tests/

import json
import sys
import os

# Allow importing the app module from the parent directory
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pytest

from app import app as flask_app, parse_line, note_name


# ---------------------------------------------------------------------------
# Unit tests – parse_line
# ---------------------------------------------------------------------------

class TestParseLine:
    def test_note_on(self):
        ev = parse_line("NOTE_ON,1,60,100")
        assert ev is not None
        assert ev["type"]      == "NOTE_ON"
        assert ev["channel"]   == 1
        assert ev["note"]      == 60
        assert ev["note_name"] == "C4"
        assert ev["velocity"]  == 100

    def test_note_off(self):
        ev = parse_line("NOTE_OFF,1,60,0")
        assert ev is not None
        assert ev["type"]     == "NOTE_OFF"
        assert ev["velocity"] == 0

    def test_note_on_sharp(self):
        ev = parse_line("NOTE_ON,1,61,64")
        assert ev is not None
        assert ev["note_name"] == "C#4"

    def test_whitespace_stripped(self):
        ev = parse_line("  NOTE_ON,1,72,80\r\n")
        assert ev is not None
        assert ev["note"] == 72

    def test_unknown_event_type_returns_none(self):
        assert parse_line("NOTE_BEND,1,60,64") is None

    def test_wrong_field_count_returns_none(self):
        assert parse_line("NOTE_ON,1,60")        is None
        assert parse_line("NOTE_ON,1,60,80,extra") is None

    def test_non_integer_field_returns_none(self):
        assert parse_line("NOTE_ON,one,60,80") is None

    def test_empty_string_returns_none(self):
        assert parse_line("") is None

    def test_info_line_returns_none(self):
        # The server handles INFO lines separately; parse_line ignores them
        assert parse_line("MIDI marimba – single-channel test mode") is None


# ---------------------------------------------------------------------------
# Unit tests – note_name
# ---------------------------------------------------------------------------

class TestNoteName:
    def test_middle_c(self):
        assert note_name(60) == "C4"

    def test_a4(self):
        assert note_name(69) == "A4"

    def test_c5(self):
        assert note_name(72) == "C5"

    def test_c6(self):
        assert note_name(84) == "C6"

    def test_sharp(self):
        assert note_name(61) == "C#4"


# ---------------------------------------------------------------------------
# Integration tests – Flask routes
# ---------------------------------------------------------------------------

@pytest.fixture
def client():
    flask_app.config["TESTING"] = True
    with flask_app.test_client() as c:
        yield c


class TestFlaskRoutes:
    def test_index_returns_200(self, client):
        resp = client.get("/")
        assert resp.status_code == 200
        assert b"MIDI Marimba" in resp.data

    def test_events_returns_json_list(self, client):
        resp = client.get("/events")
        assert resp.status_code == 200
        assert resp.content_type == "application/json"
        data = json.loads(resp.data)
        assert isinstance(data, list)

    def test_stream_returns_event_stream_content_type(self, client):
        # Open the SSE endpoint but only read the headers, then close
        resp = client.get("/stream")
        assert resp.status_code == 200
        assert "text/event-stream" in resp.content_type
