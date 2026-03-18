# midi-marimba

A 25-channel MIDI trigger built on the **MakeBlock Mi Auriga** board (ATmega2560 / mBot Ranger) paired with a **Python Flask** web interface for real-time monitoring.

## Hardware

| Part | Details |
|------|---------|
| MCU board | MakeBlock Mi Auriga (ATmega2560) |
| Trigger inputs | Roland V-drum (or piezo transducers) connected to analog pins A0–A15 + A16–A24 |
| MIDI output | Serial1 TX (pin 18) → 220 Ω resistor → DIN-5 MIDI connector |
| Debug / monitor | USB Serial (Serial, 115 200 baud) – read via PlatformIO monitor or the Flask server |

## Project structure

```
midi-marimba/
├── platformio.ini          PlatformIO project config (Mi Auriga / ATmega2560)
├── src/
│   └── main.cpp            Arduino firmware – 25-channel MIDI trigger
├── web/
│   ├── app.py              Flask server – reads serial, serves dashboard
│   ├── requirements.txt    Python dependencies
│   ├── templates/
│   │   └── index.html      Browser dashboard (piano visualiser + event log)
│   └── tests/
│       └── test_app.py     pytest unit & integration tests
└── .gitignore
```

## Firmware

### Quick-start (single-channel test with Roland V-drum)

The firmware ships with `TEST_SINGLE_CHANNEL` defined in `src/main.cpp`.  
In this mode **only A0** is read (channel 0, MIDI note 60 – middle C).  
This is ideal for verifying one V-drum pad before wiring all 25 channels.

```cpp
// src/main.cpp – near the top
#define TEST_SINGLE_CHANNEL   // Comment out for full 25-channel mode
```

### Full 25-channel mode

Remove (or comment out) the `TEST_SINGLE_CHANNEL` define.  
The 25 analog inputs map to MIDI notes **60–84 (C4–C6)**:

| Channel | Pin | MIDI note |
|---------|-----|-----------|
| 0 | A0 | 60 – C4 |
| 1 | A1 | 61 – C#4 |
| … | … | … |
| 24 | A24 (pin 62) | 84 – C6 |

### Build & flash

```bash
# Install PlatformIO CLI if needed
pip install platformio

# Build
pio run -e mi_auriga

# Upload
pio run -e mi_auriga -t upload

# Monitor serial output
pio device monitor --baud 115200
```

Serial output format (one CSV line per event):
```
NOTE_ON,<midi_channel>,<note>,<velocity>
NOTE_OFF,<midi_channel>,<note>,<velocity>
```

## Flask web server

### Install

```bash
cd web
pip install -r requirements.txt
```

### Run

```bash
python app.py                          # auto-detect port, serve on :5000
python app.py --port /dev/ttyUSB0      # specify serial port
python app.py --port COM3 --web-port 8080   # Windows
```

Open **http://localhost:5000** to see the live dashboard:

* **Piano visualiser** – keys light up green on NOTE_ON
* **Event log** – scrolling list of all MIDI events with timestamp, note name, and velocity
* **Statistics panel** – total notes triggered, last note/velocity/channel

The serial port can also be set via the `MIDI_SERIAL_PORT` environment variable.

### Tests

```bash
cd web
pip install pytest
pytest tests/
```
