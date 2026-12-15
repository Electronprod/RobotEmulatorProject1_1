// I2C stub: no devices are attached to the emulated bus, so every
// transmission is NACKed (endTransmission() returns 2) and reads get nothing.
#pragma once
#include <Arduino.h>

class TwoWire : public Stream {
 public:
  void begin() {}
  void begin(uint8_t address) { (void)address; }
  void end() {}
  void setClock(uint32_t) {}
  void beginTransmission(uint8_t address) { (void)address; }
  void beginTransmission(int address) { (void)address; }
  uint8_t endTransmission(bool stopBit = true) { (void)stopBit; return 2; }
  uint8_t requestFrom(uint8_t address, size_t quantity, bool stopBit = true) {
    (void)address; (void)quantity; (void)stopBit;
    return 0;
  }
  uint8_t requestFrom(int address, int quantity) { return requestFrom((uint8_t)address, (size_t)quantity); }
  uint8_t requestFrom(int address, int quantity, int stopBit) {
    return requestFrom((uint8_t)address, (size_t)quantity, stopBit != 0);
  }
  size_t write(uint8_t) override { return 1; }
  size_t write(const uint8_t *, size_t n) override { return n; }
  using Print::write;
  int available() override { return 0; }
  int read() override { return -1; }
  int peek() override { return -1; }
  void flush() override {}
  void onReceive(void (*)(int)) {}
  void onRequest(void (*)(void)) {}
};

static TwoWire Wire;
