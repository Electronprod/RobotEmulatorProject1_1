// Serial (USB CDC on the Feather M0) -> the emulator's serial monitor.
#pragma once
#include "Stream.h"

class EmuSerial : public Stream {
 public:
  explicit EmuSerial(int port) : port_(port) {}
  void begin(unsigned long baud) { (void)baud; }
  void begin(unsigned long baud, uint16_t config) { (void)baud; (void)config; }
  void end() {}
  int available() override;
  int peek() override;
  int read() override;
  void flush() override;
  size_t write(uint8_t c) override;
  size_t write(const uint8_t *buffer, size_t size) override;
  using Print::write;
  operator bool() { return true; }
  uint32_t baud() { return 115200; }

 private:
  int port_;
};

extern EmuSerial Serial;   // SerialUSB
extern EmuSerial Serial1;  // hardware UART on pins 0/1
#define SerialUSB Serial
