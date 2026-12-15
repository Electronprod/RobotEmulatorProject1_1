// Shared-memory block between the compiled sketch (this C++ side) and the
// Python simulator. The layout MUST match SHM_FIELDS in emulator/sim_link.py.
#pragma once
#include <stdint.h>

#define EMU_NUM_PINS 64
#define EMU_MAGIC    0x524F4245u  // "ROBE"
#define EMU_VERSION  1

// pin_mode values
#define EMU_MODE_UNSET        (-1)
#define EMU_MODE_INPUT          0
#define EMU_MODE_OUTPUT         1
#define EMU_MODE_INPUT_PULLUP   2
#define EMU_MODE_INPUT_PULLDOWN 3

struct EmuShm {
  uint32_t magic;
  uint32_t version;
  // ---- written by the simulator ----
  volatile int32_t paused;                    // 1 = freeze sketch time
  volatile int32_t quit;                      // 1 = sketch must exit
  volatile int32_t in_driven[EMU_NUM_PINS];   // 1 = simulator drives this input pin
  volatile int32_t in_digital[EMU_NUM_PINS];  // digital level seen by digitalRead
  volatile int32_t in_analog[EMU_NUM_PINS];   // 10-bit value seen by analogRead
  volatile int32_t in_pulse_us[EMU_NUM_PINS]; // pulse length seen by pulseIn (0 = none)
  // ---- written by the sketch ----
  volatile int32_t pin_mode[EMU_NUM_PINS];    // EMU_MODE_*
  volatile float   out_level[EMU_NUM_PINS];   // 0..1 (digital 0/1 or PWM duty)
  volatile int32_t servo_us[EMU_NUM_PINS];    // Servo pulse width, 0 = detached
  volatile uint32_t sketch_ms;                // millis() of the sketch
  volatile uint32_t loop_count;               // number of loop() calls
  volatile int32_t  state;                    // 0 boot, 1 setup(), 2 loop()
};
