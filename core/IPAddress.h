#pragma once
#include <stdint.h>
#include <string.h>
#include "Printable.h"
#include "WString.h"

class IPAddress : public Printable {
 public:
  IPAddress() { b_[0] = b_[1] = b_[2] = b_[3] = 0; }
  IPAddress(uint8_t a, uint8_t b, uint8_t c, uint8_t d) { b_[0] = a; b_[1] = b; b_[2] = c; b_[3] = d; }
  IPAddress(uint32_t address) { memcpy(b_, &address, 4); }
  IPAddress(const uint8_t *address) { memcpy(b_, address, 4); }

  bool fromString(const char *address);
  bool fromString(const String &address) { return fromString(address.c_str()); }

  operator uint32_t() const { uint32_t v; memcpy(&v, b_, 4); return v; }
  bool operator==(const IPAddress &o) const { return memcmp(b_, o.b_, 4) == 0; }
  bool operator!=(const IPAddress &o) const { return !(*this == o); }
  uint8_t operator[](int index) const { return b_[index]; }
  uint8_t &operator[](int index) { return b_[index]; }
  IPAddress &operator=(uint32_t address) { memcpy(b_, &address, 4); return *this; }

  String toString() const;
  virtual size_t printTo(Print &p) const;

 private:
  uint8_t b_[4];
};

extern const IPAddress INADDR_NONE;
