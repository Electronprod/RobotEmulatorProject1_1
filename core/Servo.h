// Servo: the pulse width is published to the simulator (shown in the pin table).
#pragma once
#include <Arduino.h>

#define MIN_PULSE_WIDTH 544
#define MAX_PULSE_WIDTH 2400
#define DEFAULT_PULSE_WIDTH 1500

class Servo {
 public:
  Servo() : pin_(-1), us_(DEFAULT_PULSE_WIDTH), min_(MIN_PULSE_WIDTH), max_(MAX_PULSE_WIDTH) {}
  uint8_t attach(int pin) { return attach(pin, MIN_PULSE_WIDTH, MAX_PULSE_WIDTH); }
  uint8_t attach(int pin, int min, int max);
  void detach();
  void write(int value);
  void writeMicroseconds(int value);
  int read() { return (int)map(us_, min_, max_, 0, 180); }
  int readMicroseconds() { return us_; }
  bool attached() { return pin_ >= 0; }

 private:
  int pin_, us_, min_, max_;
};
