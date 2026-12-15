#pragma once
#include <stdint.h>
#include <stddef.h>
#include <string.h>
#include "WString.h"
#include "Printable.h"

class Print {
 public:
  virtual ~Print() {}
  virtual size_t write(uint8_t) = 0;
  virtual size_t write(const uint8_t *buffer, size_t size);
  size_t write(const char *str) { return str ? write((const uint8_t *)str, strlen(str)) : 0; }
  size_t write(const char *buffer, size_t size) { return write((const uint8_t *)buffer, size); }
  virtual int availableForWrite() { return 64; }
  virtual void flush() {}
  int getWriteError() { return write_error_; }
  void clearWriteError() { write_error_ = 0; }

  size_t print(const __FlashStringHelper *);
  size_t print(const String &);
  size_t print(const char[]);
  size_t print(char);
  size_t print(unsigned char, int = 10);
  size_t print(int, int = 10);
  size_t print(unsigned int, int = 10);
  size_t print(long, int = 10);
  size_t print(unsigned long, int = 10);
  size_t print(long long, int = 10);
  size_t print(unsigned long long, int = 10);
  size_t print(double, int = 2);
  size_t print(const Printable &);

  size_t println(const __FlashStringHelper *);
  size_t println(const String &s);
  size_t println(const char[]);
  size_t println(char);
  size_t println(unsigned char, int = 10);
  size_t println(int, int = 10);
  size_t println(unsigned int, int = 10);
  size_t println(long, int = 10);
  size_t println(unsigned long, int = 10);
  size_t println(long long, int = 10);
  size_t println(unsigned long long, int = 10);
  size_t println(double, int = 2);
  size_t println(const Printable &);
  size_t println(void);

  size_t printf(const char *format, ...) __attribute__((format(printf, 2, 3)));

 protected:
  void setWriteError(int err = 1) { write_error_ = err; }

 private:
  int write_error_ = 0;
  size_t printNumber(unsigned long long n, uint8_t base);
  size_t printSigned(long long n, int base, int bits);
  size_t printFloat(double number, uint8_t digits);
};
