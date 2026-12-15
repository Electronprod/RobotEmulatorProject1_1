// Small library implementations that need access to the shared memory.
#include "Servo.h"
#include "emu_platform.h"

uint8_t Servo::attach(int pin, int min, int max) {
  if (pin < 0 || pin >= EMU_NUM_PINS) return 0;
  pin_ = pin;
  min_ = min;
  max_ = max;
  pinMode(pin, OUTPUT);
  plat_shm()->servo_us[pin] = us_;
  return 1;
}

void Servo::detach() {
  if (pin_ >= 0) plat_shm()->servo_us[pin_] = 0;
  pin_ = -1;
}

void Servo::write(int value) {
  if (value < MIN_PULSE_WIDTH) {  // treat as degrees
    value = constrain(value, 0, 180);
    value = (int)map(value, 0, 180, min_, max_);
  }
  writeMicroseconds(value);
}

void Servo::writeMicroseconds(int value) {
  us_ = constrain(value, min_, max_);
  if (pin_ >= 0) plat_shm()->servo_us[pin_] = us_;
}
