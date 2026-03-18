/*
 * midi-marimba – 25-channel MIDI trigger firmware
 * Target board : MakeBlock Mi Auriga (ATmega2560)
 * Framework    : Arduino (PlatformIO)
 *
 * Hardware wiring
 * ---------------
 * Channels 0-24 : piezo / trigger signals wired to analog pins A0-A15 and
 *                 then continued on the remaining available analog inputs.
 *                 For the Mi Auriga the 16 standard ATmega2560 analog inputs
 *                 (A0..A15) plus the additional analog-capable pins
 *                 (54..69 alias A0..A15 on Mega) are used.  Wire each Roland
 *                 V-drum output (tip of the TS jack) through a 1 MΩ resistor
 *                 to the corresponding analog pin and connect the sleeve to
 *                 GND.
 *
 * MIDI output  : Serial1 TX (pin 18) → 220 Ω resistor → MIDI OUT DIN-5 pin 4
 *                                     GND             → MIDI OUT DIN-5 pin 2
 *                Serial1 is configured at 31 250 baud (standard MIDI rate).
 *
 * Debug / monitor output : Serial (USB) at 115 200 baud
 *                          Read with PlatformIO monitor or the Flask web
 *                          server.  Each line is a CSV record:
 *                            NOTE_ON,<channel>,<note>,<velocity>
 *                            NOTE_OFF,<channel>,<note>,<velocity>
 *
 * Single-channel test mode
 * ------------------------
 * Define TEST_SINGLE_CHANNEL to compile a minimal build that only reads A0
 * (channel 0, Roland V-drum) and sends MIDI on channel 1 / note 60 (middle C).
 * Undefine it for the full 25-channel build.
 */

/*
 * SINGLE-CHANNEL TEST MODE (default)
 * -----------------------------------
 * Defined below so the firmware targets only A0 (Roland V-drum → MIDI note 60).
 * This is the recommended starting point as described in the problem statement.
 *
 * *** To enable all 25 channels, COMMENT OUT the line below. ***
 */
#define TEST_SINGLE_CHANNEL   // Remove this line for full 25-channel production mode

// ---------------------------------------------------------------------------
// Configuration
// ---------------------------------------------------------------------------

// Total number of trigger channels in full mode.
static const uint8_t NUM_CHANNELS = 25;

// Analog input pins for each channel (ATmega2560 / Mi Auriga).
// Only the first entry is used in TEST_SINGLE_CHANNEL mode.
static const uint8_t TRIGGER_PINS[NUM_CHANNELS] = {
    A0, A1, A2,  A3,  A4,  A5,  A6,  A7,
    A8, A9, A10, A11, A12, A13, A14, A15,
    // Pins A16-A24 map to digital pins 54-62 on the Mega which are also
    // analog-capable (ADC channels 16-24 on the ATmega2560 die).
    54, 55, 56, 57, 58, 59, 60, 61, 62
};

// MIDI notes assigned to each channel (2-octave chromatic scale, C4–C6).
static const uint8_t MIDI_NOTES[NUM_CHANNELS] = {
    60, 61, 62, 63, 64, 65, 66, 67,  // C4 – G#4
    68, 69, 70, 71, 72, 73, 74, 75,  // A4 – D#5
    76, 77, 78, 79, 80, 81, 82, 83, 84  // E5 – C6
};

// MIDI channel (1-based, 1–16).
static const uint8_t MIDI_CHANNEL = 1;

// ADC threshold above which a hit is detected (0–1023).
// Adjust to suit the sensitivity of the V-drum pads / piezo transducers.
static const int TRIGGER_THRESHOLD = 50;

// Minimum time (ms) between successive triggers on the same channel.
static const unsigned long DEBOUNCE_MS = 30;

// Duration (ms) of the generated MIDI note.
static const unsigned long NOTE_DURATION_MS = 100;

// Maximum ADC reading used to scale velocity (0–127).
static const int ADC_MAX = 512;

// ---------------------------------------------------------------------------
// State
// ---------------------------------------------------------------------------

struct ChannelState {
    bool        active;           // true while a note is being held
    unsigned long noteOnTime;     // millis() when note-on was sent
    unsigned long lastTriggerMs;  // millis() when last trigger fired
};

#ifdef TEST_SINGLE_CHANNEL
static const uint8_t ACTIVE_CHANNELS = 1;
#else
static const uint8_t ACTIVE_CHANNELS = NUM_CHANNELS;
#endif

static ChannelState channels[NUM_CHANNELS];

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------

/**
 * Send a raw 3-byte MIDI message on Serial1.
 *
 * @param status  Status byte (e.g. 0x90 for note-on channel 1).
 * @param data1   First data byte (note number 0–127).
 * @param data2   Second data byte (velocity 0–127).
 */
static void midiSend(uint8_t status, uint8_t data1, uint8_t data2) {
    Serial1.write(status);
    Serial1.write(data1 & 0x7F);
    Serial1.write(data2 & 0x7F);
}

/**
 * Send MIDI Note On and log the event to USB serial.
 */
static void noteOn(uint8_t channel, uint8_t note, uint8_t velocity) {
    midiSend(0x90 | ((channel - 1) & 0x0F), note, velocity);
    Serial.print(F("NOTE_ON,"));
    Serial.print(channel);
    Serial.print(',');
    Serial.print(note);
    Serial.print(',');
    Serial.println(velocity);
}

/**
 * Send MIDI Note Off and log the event to USB serial.
 */
static void noteOff(uint8_t channel, uint8_t note) {
    midiSend(0x80 | ((channel - 1) & 0x0F), note, 0);
    Serial.print(F("NOTE_OFF,"));
    Serial.print(channel);
    Serial.print(',');
    Serial.print(note);
    Serial.println(F(",0"));
}

/**
 * Map an ADC reading to a MIDI velocity value (1–127).
 */
static uint8_t adcToVelocity(int adcValue) {
    long v = map(constrain(adcValue, TRIGGER_THRESHOLD, ADC_MAX),
                 TRIGGER_THRESHOLD, ADC_MAX, 1, 127);
    return (uint8_t)v;
}

// ---------------------------------------------------------------------------
// Arduino entry points
// ---------------------------------------------------------------------------

void setup() {
    // USB serial – PlatformIO monitor / Flask web server
    Serial.begin(115200);
    while (!Serial) { /* wait for USB enumeration on Leonardo-class boards */ }

    // MIDI serial output
    Serial1.begin(31250);

    // Initialise channel state
    for (uint8_t i = 0; i < ACTIVE_CHANNELS; i++) {
        channels[i].active        = false;
        channels[i].noteOnTime    = 0;
        channels[i].lastTriggerMs = 0;
        // Set analog pins to input (default, but explicit for clarity)
        pinMode(TRIGGER_PINS[i], INPUT);
    }

#ifdef TEST_SINGLE_CHANNEL
    Serial.println(F("MIDI marimba – single-channel test mode (A0 / note 60)"));
#else
    Serial.print(F("MIDI marimba – 25-channel mode, channels 0-"));
    Serial.println(ACTIVE_CHANNELS - 1);
#endif
    Serial.println(F("Format: NOTE_ON|NOTE_OFF,midi_channel,note,velocity"));
}

void loop() {
    unsigned long now = millis();

    for (uint8_t i = 0; i < ACTIVE_CHANNELS; i++) {
        // ---- Release phase: send note-off after NOTE_DURATION_MS ----
        if (channels[i].active && (now - channels[i].noteOnTime >= NOTE_DURATION_MS)) {
            noteOff(MIDI_CHANNEL, MIDI_NOTES[i]);
            channels[i].active = false;
        }

        // ---- Trigger phase: check for a new hit ----
        if (!channels[i].active &&
            (now - channels[i].lastTriggerMs >= DEBOUNCE_MS)) {

            int raw = analogRead(TRIGGER_PINS[i]);
            if (raw >= TRIGGER_THRESHOLD) {
                uint8_t vel = adcToVelocity(raw);
                noteOn(MIDI_CHANNEL, MIDI_NOTES[i], vel);
                channels[i].active        = true;
                channels[i].noteOnTime    = now;
                channels[i].lastTriggerMs = now;
            }
        }
    }
}
