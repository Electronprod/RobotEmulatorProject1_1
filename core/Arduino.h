// Arduino API for the PC-side robot emulator (mimics an Adafruit Feather M0).
// Sketches are compiled with the host g++ against this header instead of the
// real SAMD core, and talk to the Python simulator through shared memory.
#pragma once

#include <stdint.h>
#include <stddef.h>
#include <stdlib.h>
#include <string.h>
#include <stdio.h>
#include <stdarg.h>
#include <math.h>
#include <ctype.h>

#ifdef __cplusplus
#include <cstdlib>
#include <cmath>
#include <algorithm>
#include <string>
using std::abs;
#endif

// ---- board identity -------------------------------------------------------
#define ROBOT_EMULATOR 1
#ifndef ARDUINO
#define ARDUINO 10819
#endif
#define ARDUINO_ARCH_SAMD
#define ARDUINO_SAMD_FEATHER_M0
#define ADAFRUIT_FEATHER_M0
#ifndef F_CPU
#define F_CPU 48000000L
#endif

// ---- basic types / constants ---------------------------------------------
typedef uint8_t byte;
typedef bool boolean;
typedef uint16_t word;

#define HIGH 0x1
#define LOW  0x0

#define INPUT           0x0
#define OUTPUT          0x1
#define INPUT_PULLUP    0x2
#define INPUT_PULLDOWN  0x3

#define CHANGE  2
#define FALLING 3
#define RISING  4

#define LSBFIRST 0
#define MSBFIRST 1

#define DEC 10
#define HEX 16
#define OCT 8
#define BIN 2

#define PI         3.1415926535897932384626433832795
#define HALF_PI    1.5707963267948966192313216916398
#define TWO_PI     6.283185307179586476925286766559
#define DEG_TO_RAD 0.017453292519943295769236907684886
#define RAD_TO_DEG 57.295779513082320876798154814105
#define EULER      2.718281828459045235360287471352

#define AR_DEFAULT  0
#define AR_INTERNAL 1
#define AR_EXTERNAL 2
#define DEFAULT     AR_DEFAULT

// ---- Feather M0 pin numbers ----------------------------------------------
#define PIN_A0 (14ul)
#define PIN_A1 (15ul)
#define PIN_A2 (16ul)
#define PIN_A3 (17ul)
#define PIN_A4 (18ul)
#define PIN_A5 (19ul)
static const uint8_t A0 = PIN_A0;
static const uint8_t A1 = PIN_A1;
static const uint8_t A2 = PIN_A2;
static const uint8_t A3 = PIN_A3;
static const uint8_t A4 = PIN_A4;
static const uint8_t A5 = PIN_A5;
#define PIN_LED_13   (13u)
#define PIN_LED      PIN_LED_13
#define LED_BUILTIN  PIN_LED_13
#define PIN_WIRE_SDA (20u)
#define PIN_WIRE_SCL (21u)
static const uint8_t SDA = PIN_WIRE_SDA;
static const uint8_t SCL = PIN_WIRE_SCL;
static const uint8_t MISO = 22;
static const uint8_t MOSI = 23;
static const uint8_t SCK  = 24;
static const uint8_t SS   = PIN_A2;
#define NUM_DIGITAL_PINS 20
#define NUM_ANALOG_INPUTS 6
#define digitalPinToInterrupt(p) (p)
#define NOT_AN_INTERRUPT (-1)

// ---- math helpers (SAMD core style) ---------------------------------------
#ifdef __cplusplus
template <class T, class L>
inline auto min(const T &a, const L &b) -> decltype((b < a) ? b : a) { return (b < a) ? b : a; }
template <class T, class L>
inline auto max(const T &a, const L &b) -> decltype((b < a) ? b : a) { return (a < b) ? b : a; }
#else
#define min(a, b) ((a) < (b) ? (a) : (b))
#define max(a, b) ((a) > (b) ? (a) : (b))
#endif
#define constrain(amt, low, high) ((amt) < (low) ? (low) : ((amt) > (high) ? (high) : (amt)))
#define radians(deg) ((deg) * DEG_TO_RAD)
#define degrees(rad) ((rad) * RAD_TO_DEG)
#define sq(x) ((x) * (x))

#define lowByte(w)  ((uint8_t)((w) & 0xff))
#define highByte(w) ((uint8_t)((w) >> 8))
#define bitRead(value, bit)  (((value) >> (bit)) & 0x01)
#define bitSet(value, bit)   ((value) |= (1UL << (bit)))
#define bitClear(value, bit) ((value) &= ~(1UL << (bit)))
#define bitToggle(value, bit) ((value) ^= (1UL << (bit)))
#define bitWrite(value, bit, bitvalue) ((bitvalue) ? bitSet(value, bit) : bitClear(value, bit))
#define bit(b) (1UL << (b))

#define interrupts()   emu_interrupts(1)
#define noInterrupts() emu_interrupts(0)
#define clockCyclesPerMicrosecond() (F_CPU / 1000000L)

// ---- PROGMEM / F() --------------------------------------------------------
#define PROGMEM
#define PGM_P const char *
#define PSTR(s) (s)
#define pgm_read_byte(addr)  (*(const uint8_t *)(addr))
#define pgm_read_word(addr)  (*(const uint16_t *)(addr))
#define pgm_read_dword(addr) (*(const uint32_t *)(addr))
#define pgm_read_float(addr) (*(const float *)(addr))
#define pgm_read_ptr(addr)   (*(void *const *)(addr))
#define memcpy_P  memcpy
#define strcpy_P  strcpy
#define strncpy_P strncpy
#define strlen_P  strlen
#define strcmp_P  strcmp
#define sprintf_P sprintf
#define snprintf_P snprintf

#ifdef __cplusplus
class __FlashStringHelper;
#define F(string_literal) (reinterpret_cast<const __FlashStringHelper *>(string_literal))
#endif

// ---- core API ---------------------------------------------------------------
#ifdef __cplusplus
extern "C" {
#endif
void pinMode(uint32_t pin, uint32_t mode);
void digitalWrite(uint32_t pin, uint32_t val);
int digitalRead(uint32_t pin);
int analogRead(uint32_t pin);
void analogWrite(uint32_t pin, uint32_t value);
void analogReadResolution(int res);
void analogWriteResolution(int res);
void analogReference(uint8_t mode);

unsigned long millis(void);
unsigned long micros(void);
void delay(unsigned long ms);
void delayMicroseconds(unsigned int us);
void yield(void);

unsigned long pulseIn(uint32_t pin, uint32_t state, unsigned long timeout);
unsigned long pulseInLong(uint32_t pin, uint32_t state, unsigned long timeout);

void attachInterrupt(uint32_t pin, void (*callback)(void), uint32_t mode);
void detachInterrupt(uint32_t pin);
void emu_interrupts(int enable);

void tone(uint32_t pin, uint32_t frequency, unsigned long duration);
void noTone(uint32_t pin);

uint8_t shiftIn(uint32_t dataPin, uint32_t clockPin, uint32_t bitOrder);
void shiftOut(uint32_t dataPin, uint32_t clockPin, uint32_t bitOrder, uint8_t val);

// itoa/ltoa/ultoa come from the MinGW C runtime (<stdlib.h>) on Windows.
#ifndef _WIN32
char *itoa(int value, char *str, int base);
char *ltoa(long value, char *str, int base);
char *ultoa(unsigned long value, char *str, int base);
#endif
char *utoa(unsigned value, char *str, int base);
char *dtostrf(double val, signed char width, unsigned char prec, char *sout);

void setup(void);
void loop(void);
#ifdef __cplusplus
}

// default-argument versions
unsigned long pulseIn(uint32_t pin, uint32_t state);
unsigned long pulseInLong(uint32_t pin, uint32_t state);
void tone(uint32_t pin, uint32_t frequency);

long random(long howbig);
long random(long howsmall, long howbig);
void randomSeed(unsigned long seed);
long map(long x, long in_min, long in_max, long out_min, long out_max);

uint16_t makeWord(uint16_t w);
uint16_t makeWord(uint8_t h, uint8_t l);
#define word(...) makeWord(__VA_ARGS__)

#include "WCharacter.h"
#include "WString.h"
#include "Printable.h"
#include "Print.h"
#include "Stream.h"
#include "IPAddress.h"
#include "EmuSerial.h"
#endif
