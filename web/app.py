"""
Flask web server for the MIDI marimba Arduino monitor.

Reads CSV log lines sent by the Arduino over USB serial and surfaces them as:
  * A REST endpoint  GET /events    (last N events as JSON)
  * A server-sent events stream  GET /stream   (real-time push to the browser)
  * A simple dashboard            GET /          (HTML page)

Serial line format produced by the Arduino firmware:
    NOTE_ON,<midi_channel>,<note>,<velocity>
    NOTE_OFF,<midi_channel>,<note>,<velocity>

Usage
-----
    pip install -r requirements.txt
    python app.py [--port /dev/ttyUSB0] [--baud 115200] [--web-port 5000]

The serial port defaults to the value of the MIDI_SERIAL_PORT environment
variable, or '/dev/ttyUSB0' if not set.  On Windows use e.g. 'COM3'.
"""

import argparse
import collections
import json
import os
import threading
import time

import serial
import serial.tools.list_ports
from flask import Flask, Response, jsonify, render_template, stream_with_context

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

NOTE_NAMES = ["C", "C#", "D", "D#", "E", "F",
              "F#", "G", "G#", "A", "A#", "B"]

MAX_HISTORY = 200          # Maximum number of events kept in memory

# ---------------------------------------------------------------------------
# Shared state (protected by a threading.Lock)
# ---------------------------------------------------------------------------

event_lock   = threading.Lock()
event_history: collections.deque = collections.deque(maxlen=MAX_HISTORY)
event_subscribers: list = []   # list of queue.Queue objects (one per SSE client)

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def note_name(midi_note: int) -> str:
    """Return the human-readable note name, e.g. 'C4', 'F#5'."""
    octave = (midi_note // 12) - 1
    name   = NOTE_NAMES[midi_note % 12]
    return f"{name}{octave}"


def parse_line(line: str) -> dict | None:
    """
    Parse a single log line from the Arduino.

    Returns a dict with keys: type, channel, note, note_name, velocity, ts
    or None if the line cannot be parsed.
    """
    line = line.strip()
    if not line:
        return None

    parts = line.split(",")
    if len(parts) != 4:
        return None
    event_type, channel, note, velocity = parts

    if event_type not in ("NOTE_ON", "NOTE_OFF"):
        return None

    try:
        channel  = int(channel)
        note     = int(note)
        velocity = int(velocity)
    except ValueError:
        return None

    return {
        "type":      event_type,
        "channel":   channel,
        "note":      note,
        "note_name": note_name(note),
        "velocity":  velocity,
        "ts":        time.strftime("%H:%M:%S"),
    }


def broadcast(event: dict) -> None:
    """Push a new event to all connected SSE clients."""
    payload = "data: " + json.dumps(event) + "\n\n"
    with event_lock:
        dead = []
        for q in event_subscribers:
            try:
                q.put_nowait(payload)
            except Exception:
                dead.append(q)
        for q in dead:
            event_subscribers.remove(q)

# ---------------------------------------------------------------------------
# Serial reader thread
# ---------------------------------------------------------------------------

def serial_reader(port: str, baud: int) -> None:
    """
    Background thread that opens the serial port and reads lines produced by
    the Arduino firmware, then stores and broadcasts each parsed MIDI event.
    Reconnects automatically if the port is temporarily unavailable.
    """
    while True:
        try:
            with serial.Serial(port, baud, timeout=1) as ser:
                print(f"[serial] Connected to {port} at {baud} baud")
                while True:
                    raw = ser.readline()
                    if not raw:
                        continue
                    try:
                        line = raw.decode("utf-8", errors="replace")
                    except Exception:
                        continue

                    event = parse_line(line)
                    if event:
                        with event_lock:
                            event_history.append(event)
                        broadcast(event)
                    else:
                        # Relay non-MIDI lines as informational messages so the
                        # browser console / debug panel can show them.
                        info_line = line.strip()
                        if info_line:
                            info_event = {
                                "type": "INFO",
                                "message": info_line,
                                "ts": time.strftime("%H:%M:%S"),
                            }
                            with event_lock:
                                event_history.append(info_event)
                            broadcast(info_event)

        except serial.SerialException as exc:
            print(f"[serial] {exc} – retrying in 3 s …")
            time.sleep(3)
        except Exception as exc:
            print(f"[serial] Unexpected error: {exc} – retrying in 3 s …")
            time.sleep(3)

# ---------------------------------------------------------------------------
# Flask application
# ---------------------------------------------------------------------------

app = Flask(__name__)


@app.route("/")
def index():
    """Render the monitoring dashboard."""
    return render_template("index.html")


@app.route("/events")
def events():
    """Return the recent event history as a JSON array (newest first)."""
    with event_lock:
        history = list(reversed(event_history))
    return jsonify(history)


@app.route("/stream")
def stream():
    """Server-sent events endpoint – push each new MIDI event to the client."""
    import queue

    q: queue.Queue = queue.Queue(maxsize=100)

    with event_lock:
        event_subscribers.append(q)

    def generate():
        try:
            # Send a heartbeat comment every 15 s to keep the connection alive.
            while True:
                try:
                    msg = q.get(timeout=15)
                    yield msg
                except queue.Empty:
                    yield ": heartbeat\n\n"
        finally:
            with event_lock:
                if q in event_subscribers:
                    event_subscribers.remove(q)

    return Response(
        stream_with_context(generate()),
        mimetype="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )

# ---------------------------------------------------------------------------
# CLI entry point
# ---------------------------------------------------------------------------

def detect_port() -> str:
    """Return the first available USB-serial port, or the default fallback."""
    env_port = os.environ.get("MIDI_SERIAL_PORT")
    if env_port:
        return env_port

    ports = list(serial.tools.list_ports.comports())
    for p in ports:
        desc = (p.description or "").lower()
        if any(k in desc for k in ("usb", "arduino", "ch340", "cp210", "ft232")):
            return p.device

    # Fallback – works on most Linux systems with an Arduino plugged in.
    return "/dev/ttyUSB0"


def main() -> None:
    parser = argparse.ArgumentParser(
        description="MIDI Marimba – Arduino serial monitor & Flask dashboard"
    )
    parser.add_argument(
        "--port",
        default=detect_port(),
        help="Serial port connected to the Arduino (default: auto-detect)",
    )
    parser.add_argument(
        "--baud",
        type=int,
        default=115200,
        help="Serial baud rate (default: 115200)",
    )
    parser.add_argument(
        "--web-port",
        type=int,
        default=5000,
        help="TCP port for the Flask web server (default: 5000)",
    )
    parser.add_argument(
        "--debug",
        action="store_true",
        help="Run Flask in debug mode (auto-reload, verbose errors)",
    )
    args = parser.parse_args()

    print(f"[midi-marimba] Serial port : {args.port}")
    print(f"[midi-marimba] Baud rate   : {args.baud}")
    print(f"[midi-marimba] Web port    : {args.web_port}")

    # Start serial reader in a daemon thread so it is killed with the process.
    t = threading.Thread(
        target=serial_reader,
        args=(args.port, args.baud),
        daemon=True,
    )
    t.start()

    app.run(host="0.0.0.0", port=args.web_port, debug=args.debug, threaded=True)


if __name__ == "__main__":
    main()
